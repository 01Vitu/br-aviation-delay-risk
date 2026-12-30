"""Cache anual e grade horária histórica da Open-Meteo."""

import csv
import json
import math
import time
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import httpx

from src import config as cfg
from src.contracts import OPEN_METEO_HOURLY_VARS as VARIABLES
from .common import export, get, literal, parquet, records, write_text


def hours_in_year(year: int) -> int:
    return (datetime(year + 1, 1, 1) - datetime(year, 1, 1)).days * 24


def weather_rows(payload: dict, code: str, year: int) -> list[tuple]:
    if payload.get("timezone") != cfg.TIMEZONE:
        raise ValueError(f"{code} {year}: fuso inesperado")
    hourly = payload.get("hourly", {})
    for name in ("time", *VARIABLES):
        if not isinstance(hourly.get(name), list) or len(hourly[name]) != hours_in_year(year):
            raise ValueError(f"{code} {year}: série incompleta em {name}")
    rows = []
    start = datetime(year, 1, 1)
    for index, stamp in enumerate(hourly["time"]):
        expected = start + timedelta(hours=index)
        if datetime.fromisoformat(stamp) != expected:
            raise ValueError(f"{code}: esperado {expected}, recebido {stamp}")
        values = [hourly[name][index] for name in VARIABLES]
        if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v))
               for v in values):
            raise ValueError(f"{code} {stamp}: medição inválida")
        rows.append((code, expected, year, *values))
    return rows


def fetch_weather(force: bool = False) -> None:
    cfg.INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    with (duckdb.connect() as db, httpx.Client(timeout=120, follow_redirects=True) as client,
          TemporaryDirectory(dir=cfg.INTERIM_DIR) as work):
        hubs = records(db, f"SELECT * FROM {parquet(cfg.HUBS_FILE)} ORDER BY hub_rank")
        if len(hubs) != cfg.TOP_N_HUBS or len({h["icao_code"] for h in hubs}) != len(hubs):
            raise ValueError("Dimensão de hubs inválida")
        temp = Path(work) / "weather.csv"
        with temp.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            for hub in hubs:
                code = hub["icao_code"]
                for year in cfg.YEARS:
                    cache = cfg.RAW_DIR / "weather" / f"{code}_{year}.json"
                    refresh = force or not cache.exists()
                    if refresh:
                        params = {
                            "latitude": hub["latitude"], "longitude": hub["longitude"],
                            "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
                            "hourly": ",".join(VARIABLES), "timezone": cfg.TIMEZONE,
                        }
                        time.sleep(1)
                        content = get(client, cfg.WEATHER_URL, lambda r: r.read().decode("utf-8"),
                                      params=params)
                    else:
                        content = cache.read_text("utf-8")
                    rows = weather_rows(json.loads(content), code, year)
                    if refresh:
                        write_text(cache, content)
                    writer.writerows(rows)
        columns = {"icao_code": "VARCHAR", "weather_timestamp": "TIMESTAMP", "year": "INTEGER",
                   **dict.fromkeys(VARIABLES, "DOUBLE")}
        export(db, f"""SELECT * FROM read_csv({literal(temp)}, header=false, delim=',',
                       columns={columns}, auto_detect=false)""", cfg.WEATHER_FILE)
