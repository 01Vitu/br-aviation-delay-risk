"""Testes locais com dados sintéticos, sem dependência da rede ou de data/."""

import csv
import hashlib
import json
from datetime import datetime, timedelta

import duckdb
import httpx
import pytest

from src import config as cfg
from src.contracts import OPEN_METEO_HOURLY_VARS
from src.ingestion import download_anac as download
from src.ingestion import audit_quality, common
from src.ingestion.build_vra_parquet import build_vra_parquet
from src.ingestion.fetch_weather import fetch_weather, hours_in_year, weather_rows
from src.ingestion.select_hubs import airports, rank_hubs, select_hubs


@pytest.mark.parametrize("delimiter,encoding", [(";", "latin-1"), (",", "utf-8-sig")])
def test_vra(tmp_path, monkeypatch, delimiter, encoding):
    for key, value in {
        "INTERIM_DIR": tmp_path, "VRA_DIR": tmp_path / "vra",
        "VRA_STATS": tmp_path / "stats.json", "RAW_DIR": tmp_path,
        "MONTHS": ((2022, 1),), "YEARS": (2022,),
    }.items():
        monkeypatch.setattr(cfg, key, value)
    path = cfg.vra_csv(2022, 1)
    path.parent.mkdir(parents=True)
    header = ["ICAO Empresa Aérea", " Número do Voo ", "Codigo DI", "Código Tipo Linha",
              "ICAO Origem", "ICAO Aeródromo Destino", "Partida Prevista", "Partida Real",
              "Chegada Prevista", "Chegada Real", "Situação do Voo"]
    base = ["abc", "001", " 0 ", " n ", "sbsp", "sbrj", "01/01/2022 12:00",
            "01/01/2022 12:05:30", "2022-01-01 13:00:00", "2022-01-01T13:30:00", "realizado"]
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.writer(stream, delimiter=delimiter)
        writer.writerow(header)
        writer.writerow(base)
        for changes in (
            {9: "2022-01-01T13:31:00"}, {7: "", 9: ""},
            {1: "002", 10: " canceládo "},
            {1: "003", 7: "01/01/2022 09:59", 9: "02/01/2022 13:01"},
            {1: "004", 7: "01/01/2022 10:00", 9: "02/01/2022 13:00"},
            {1: "005", 6: "", 9: ""}, {3: "I"}, {2: "1"},
        ):
            writer.writerow([changes.get(i, v) for i, v in enumerate(base)])
    build_vra_parquet()
    with duckdb.connect() as db:
        rows = common.records(db, f"""
            SELECT * FROM {common.parquet(cfg.VRA_DIR / 'year=2022' / 'part-0.parquet')}
            ORDER BY flight_number
        """)
    assert len({r["flight_key"] for r in rows}) == len(rows) == 5
    first, cancelled, bad, limits, missing = rows
    assert first["flight_number"] == "001"
    assert first["scheduled_dep"] == datetime(2022, 1, 1, 12)
    assert (first["delay_dep_min"], first["delay_arr_min"]) == (5.5, 31)
    assert cancelled["is_cancelled"]
    assert cancelled["delay_dep_min"] is None and cancelled["delay_arr_min"] is None
    for side, invalid, valid in (("dep", -121, -120), ("arr", 1441, 1440)):
        assert bad[f"delay_{side}_min"] == invalid
        assert not bad[f"is_valid_delay_{side}"]
        assert bad[f"delay_{side}_min_clean"] is None
        assert limits[f"is_valid_delay_{side}"]
        assert limits[f"delay_{side}_min_clean"] == valid
        assert missing[f"delay_{side}_min"] is None
    assert missing["used_file_month"] and (missing["year"], missing["month"]) == (2022, 1)
    stats = json.loads(cfg.VRA_STATS.read_text("utf-8"))
    year = stats["annual"][0]
    assert [year[k] for k in ("raw_rows", "domestic", "filtered", "duplicates_removed")] == [9, 8, 7, 2]
    assert sum(r["n"] for r in stats["distributions"]["di_code"]) == 9


def test_airports(tmp_path):
    path = tmp_path / "airports.csv"
    path.write_text(
        "Atualizado em: ontem\nCIAD;Código OACI;Nome;Município;UF;LatGeoPoint;LonGeoPoint;Latitude;Longitude\n"
        "SP001;SBSP;A;São Paulo;SP;-23,62;-46.65;;\n"
        "SP002;SBGR;B;Guarulhos;SP;;;23° 26' 08\" S;46° 28' 23\" W\n"
        "SP003;SXYZ;C;X;SP;90;0;;\n", encoding="latin-1")
    a, b = list(airports(path))
    assert a == ("SBSP", "A", "São Paulo", "SP", -23.62, -46.65)
    assert b[4:] == pytest.approx((-23.43555556, -46.47305556))


def test_only_train_departures():
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE airports AS
            SELECT 'SBA' || chr(65 + i::INT) AS icao_code, -20 AS latitude, -50 AS longitude
            FROM range(16) t(i)""")
        db.execute("""CREATE TABLE flights AS
            SELECT icao_code AS origin_icao, y AS year, false AS is_cancelled,
                   timestamp '2022-01-01' AS actual_dep
            FROM airports CROSS JOIN (VALUES (2022), (2023)) t(y)
            WHERE icao_code <> 'SBAP' OR y = 2022""")
        db.execute("""INSERT INTO flights
            SELECT 'SBAP', 2024 + i % 2, false, timestamp '2024-01-01' FROM range(2000) t(i)
            UNION ALL SELECT 'SBAP', 2022, true, NULL FROM range(100)""")
        hubs = rank_hubs(db, "flights", "airports")
        assert [r["icao_code"] for r in hubs] == ["SBA" + c for c in "ABCDEFGHIJKLMNO"]
        assert all(r["train_departures_2022_2023"] == 2 for r in hubs)
        db.execute("DELETE FROM airports WHERE icao_code IN ('SBAA','SBAB')")
        with pytest.raises(ValueError, match="Menos"):
            rank_hubs(db, "flights", "airports")


def test_weather_continuity():
    assert sum(hours_in_year(y) for y in cfg.YEARS) == 35064
    n = 8784
    hourly = {v: [None] * n for v in OPEN_METEO_HOURLY_VARS}
    hourly["time"] = [(datetime(2024, 1, 1) + timedelta(hours=i)).isoformat(timespec="minutes")
                      for i in range(n)]
    payload = {"timezone": cfg.TIMEZONE, "hourly": hourly}
    rows = weather_rows(payload, "SBSP", 2024)
    assert len(rows) == n
    assert rows[-1][:3] == ("SBSP", datetime(2024, 12, 31, 23), 2024)
    hourly["time"][20] = hourly["time"][21]
    with pytest.raises(ValueError, match="esperado"):
        weather_rows(payload, "SBSP", 2024)
    hourly["time"].pop()
    with pytest.raises(ValueError, match="incompleta"):
        weather_rows(payload, "SBSP", 2024)


def test_download_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(cfg, "RAW_DIR", tmp_path)
    monkeypatch.setattr(cfg, "MONTHS", ((2022, 1),))
    monkeypatch.setattr(cfg, "AIRPORTS_CSV", tmp_path / "airports.csv")
    monkeypatch.setattr(common.time, "sleep", lambda _: None)
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(429)
        if request.url.path.endswith("VRA_2022_01.csv"):
            return httpx.Response(404)
        if request.url.path.endswith("/"):
            return httpx.Response(200, text='<a href="VRA_202201.csv">link</a>')
        return httpx.Response(200, content=b"abc")

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    download.download_anac()
    download.download_anac()
    assert len(calls) == 5
    path = cfg.vra_csv(2022, 1)
    manifest = json.loads((tmp_path / "anac_manifest.json").read_text("utf-8"))
    entry = manifest[path.relative_to(tmp_path).as_posix()]
    assert entry["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert entry["url"].endswith("VRA_202201.csv")
    path.write_bytes(b"xyz")
    download.download_anac()
    assert path.read_bytes() == b"abc" and len(calls) == 8


def test_cached_pipeline_and_reports(tmp_path, monkeypatch):
    for name, value in {
        "RAW_DIR": tmp_path, "INTERIM_DIR": tmp_path, "VRA_DIR": tmp_path / "clean",
        "VRA_STATS": tmp_path / "stats.json", "HUBS_FILE": tmp_path / "hubs.parquet",
        "AIRPORTS_CSV": tmp_path / "airports.csv", "AIRPORTS_FILE": tmp_path / "airports.parquet",
        "WEATHER_FILE": tmp_path / "weather.parquet", "TOP_N_HUBS": 1,
        "YEARS": (2022,), "START_YEAR": 2022, "END_YEAR": 2022, "MONTHS": ((2022, 1),),
    }.items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(audit_quality, "JSON_REPORT", tmp_path / "report.json")
    monkeypatch.setattr(audit_quality, "MD_REPORT", tmp_path / "report.md")
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("Acesso à rede"))
    cfg.AIRPORTS_CSV.write_text(
        "OACI;Nome;Municipio;UF;Latitude;Longitude\nSBSP;A;SP;SP;-23;-46\n", encoding="utf-8")
    path = cfg.vra_csv(2022, 1)
    path.parent.mkdir(parents=True)
    path.write_text(
        "airline_icao;flight_number;di_code;line_type_code;origin_icao;dest_icao;"
        "scheduled_dep;actual_dep;scheduled_arr;actual_arr;flight_status\n"
        "ABC;123;0;N;SBSP;SBRJ;01/01/2022 12:15;01/01/2022 12:20;"
        "01/01/2022 13:15;01/01/2022 13:30;REALIZADO\n", encoding="utf-8")
    hourly = {name: [1.0] * 8760 for name in OPEN_METEO_HOURLY_VARS}
    hourly["time"] = [(datetime(2022, 1, 1) + timedelta(hours=i)).isoformat()
                      for i in range(8760)]
    common.write_json(tmp_path / "weather" / "SBSP_2022.json",
                      {"timezone": cfg.TIMEZONE, "hourly": hourly})
    build_vra_parquet()
    select_hubs()
    fetch_weather()
    audit_quality.audit_quality()
    report = json.loads(audit_quality.JSON_REPORT.read_text("utf-8"))
    assert report["weather"]["join"] == {"flights": 1, "matched": 1, "coverage": 1.0}
    assert audit_quality.MD_REPORT.read_text("utf-8") == audit_quality.markdown(report)
