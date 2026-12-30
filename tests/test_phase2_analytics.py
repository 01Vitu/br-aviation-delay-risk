"""Cenários locais sem leitura de dados reais."""

from datetime import date, timedelta

import duckdb
import numpy as np
import pytest

from src import config as cfg
from src.analytics.calendar_br import build_calendar, describe, easter
from src.analytics.run_sql_analytics import execute_sql, reconcile, restore_airlines
from src.analytics.stats_tests import adjust, contrast, executive, infer, mann_whitney
from src.ingestion.common import parquet
from src.visualization.make_figures import FILES, make_figures


@pytest.mark.parametrize("year,month,day", [(2022, 4, 17), (2023, 4, 9), (2024, 3, 31), (2025, 4, 20)])
def test_calendar(year, month, day):
    sunday = date(year, month, day)
    assert easter(year) == sunday
    assert describe(sunday - timedelta(days=2))["holiday_name"] == "Sexta-feira Santa"
    assert describe(date(year, 11, 20))["is_national_holiday"] == (year >= 2024)
    assert describe(date(year, 12, 31))["is_holiday_eve"]
    assert describe(date(year, 1, 2))["is_post_holiday"]
    for offset in (-48, -47, 60):
        d = describe(sunday + timedelta(days=offset))
        assert d["is_carnaval_window"] == (offset < 0)
        assert d["is_corpus_christi"] == (offset == 60)
        assert not d["is_national_holiday"]


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    directory = tmp_path_factory.mktemp("phase2")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cfg, "ANALYTICS_DIR", directory)
        build_calendar()
    with duckdb.connect() as db:
        db.execute(f"CREATE VIEW dim_calendar AS SELECT * FROM {parquet(directory / 'dim_calendar_br.parquet')}")
        db.execute("""
            CREATE TABLE dim_airports AS
            SELECT 'SBA' || i::VARCHAR AS icao_code, 'Terminal' AS airport_name,
                   'Cidade' AS municipality, 'SP' AS uf FROM range(4) t(i);
            CREATE VIEW dim_hubs_top15 AS SELECT icao_code FROM dim_airports;
            CREATE TABLE vra AS
            WITH schedule AS (
                SELECT i, j, d, d + CASE WHEN j < 160 THEN interval '6 hours 15 minutes'
                                         ELSE interval '18 hours 30 minutes' END AS scheduled_dep,
                       CASE WHEN j = 200 THEN 900 WHEN j = 201 THEN 1441
                            WHEN j < 160 THEN (i % 2)*20
                            WHEN i < 2 THEN 40 ELSE 90 END::DOUBLE AS minutes
                FROM range(4) a(i), range(202) b(j),
                     (VALUES (date '2024-12-24'), (date '2024-12-25'), (date '2024-12-27')) dates(d)
            )
            SELECT 2024 AS year, 12 AS month, scheduled_dep, 'A' || (i%2)::VARCHAR AS airline_icao,
                   'SBA' || i::VARCHAR AS origin_icao, 'SBZZ' AS dest_icao,
                   row_number() OVER () AS flight_key, j = 200 AS is_cancelled,
                   minutes AS delay_arr_min, j <> 201 AS is_valid_delay_arr,
                   CASE WHEN j <> 201 THEN minutes END AS delay_arr_min_clean
            FROM schedule;
            CREATE TABLE weather_hourly AS
            SELECT DISTINCT origin_icao AS icao_code, date_trunc('hour',scheduled_dep) AS weather_timestamp,
                   25.0::DOUBLE AS temperature_2m,
                   CASE WHEN origin_icao IN ('SBA1','SBA3') THEN 99 ELSE 50 END AS relative_humidity_2m,
                   CASE origin_icao WHEN 'SBA0' THEN 0 WHEN 'SBA1' THEN 2
                        WHEN 'SBA2' THEN 10 ELSE 11 END AS precipitation,
                   CASE origin_icao WHEN 'SBA0' THEN 24 WHEN 'SBA1' THEN 25
                        WHEN 'SBA2' THEN 40 ELSE 56 END AS wind_gusts_10m
            FROM vra;
        """)
        execute_sql(db, directory)
        yield db, directory


def test_kpis_and_reconciliation(dataset):
    db, directory = dataset
    result = reconcile(db, directory)
    assert result["errors"] == []
    assert result["vra"] == dict(total_flights=2424, valid_arr_flights=2400, cancelled_flights=12)
    row = db.execute("""SELECT invalid_delay_arr_count, cancel_rate, median_delay_arr_min,
                             p90_delay_arr_min, delay_15_rate, delay_60_rate
                      FROM kpi_overview WHERE scope='ALL'""").fetchone()
    assert row == pytest.approx((12, 12/2424, 20, 45, .6, .1))
    assert db.execute("SELECT sum(share_flights) FROM kpi_by_airline").fetchone()[0] == pytest.approx(1)
    assert db.execute("SELECT count(DISTINCT quadrant) FROM routes_chronic_vs_unstable").fetchone()[0] == 4


def test_waves_and_weather(dataset):
    db, _ = dataset
    assert db.execute("SELECT delta_delay_15_pp FROM cascade_by_hour WHERE dep_hour=18").fetchone() == (50,)
    assert db.execute("""SELECT delta_delay_15_pp, delta_median_delay_arr_min
        FROM cascade_top15_hubs WHERE origin_icao='SBA0' AND wave LIKE '18%'""").fetchone() == (100, 40)
    assert db.execute("""SELECT DISTINCT rain_bucket, wind_gust_bucket, fog_risk_flag
        FROM weather_flights WHERE origin_icao='SBA2'""").fetchone() == (
        "Moderada (2–10 mm)", "40–55 km/h", False)
    assert db.execute("""SELECT DISTINCT rain_bucket, wind_gust_bucket, fog_risk_flag
        FROM weather_flights WHERE origin_icao='SBA3'""").fetchone() == (
        "Forte (>10 mm)", ">55 km/h", True)
    assert db.execute("""SELECT risk_ratio, delta_delay_15_pp FROM weather_impact_overall
                         WHERE category='Forte (>10 mm)'""").fetchone() == pytest.approx((5, 80))


def test_effect_sizes():
    rate = contrast(40, 100, 20, 100)
    assert rate["odds_ratio"] == pytest.approx(8/3)
    assert 0 < rate["cramers_v"] < 1
    assert rate["ci95_pp"][0] < 20 < rate["ci95_pp"][1]
    minutes = mann_whitney(np.arange(10, 20), np.arange(10), np.random.default_rng(42))
    assert minutes["rank_biserial"] == 1
    assert minutes["ci95_min"][0] <= 10 <= minutes["ci95_min"][1]
    adjust({"a": rate, "b": minutes})
    for test in (rate, minutes):
        assert 0 <= test["p_raw"] <= test["p_adj_holm"] <= 1


def test_restore_airlines(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "MONTHS", ((2024, 1),))
    monkeypatch.setattr(cfg, "RAW_DIR", tmp_path)
    path = cfg.vra_csv(2024, 1)
    path.parent.mkdir(parents=True)
    path.write_text("Sigla ICAO Empresa Aérea;Empresa Aérea\nXYZ;Outra\nABC;Nome longo\n",
                    encoding="utf-8-sig")
    with duckdb.connect() as db:
        db.execute("""CREATE VIEW vra AS SELECT 202401 AS source_month, 2 AS source_row,
            'NOME LONGO' AS airline_icao, 2024 AS year, 1 AS month, NULL AS scheduled_dep,
            1 AS flight_key, 'SBGR' AS origin_icao, 'SBSP' AS dest_icao, false AS is_cancelled,
            true AS is_valid_delay_arr, 5 AS delay_arr_min, 5 AS delay_arr_min_clean""")
        restore_airlines(db)
        assert db.execute("SELECT airline_icao FROM vra").fetchone() == ("ABC",)


def test_inference(dataset, monkeypatch):
    db, _ = dataset
    monkeypatch.setattr(cfg, "MIN_AIRLINE_VALID", 100)
    data = infer(db)
    assert len(data["tests"]) == 11
    assert data["tests"]["H1_minutes"]["n_tested"] == [480, 1920]
    assert data["tests"]["H3_gust"]["totals"] == [600, 600]
    assert "Fase 4" in executive(data)


def test_figures(dataset, tmp_path, monkeypatch):
    _, directory = dataset
    monkeypatch.setattr(cfg, "MIN_AIRLINE_VALID", 100)
    make_figures(directory, tmp_path)
    for name in FILES:
        assert (tmp_path / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
