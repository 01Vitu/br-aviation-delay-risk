"""Dimensão de aeródromos e ranking restrito ao treino."""

import re
from collections.abc import Iterator
from pathlib import Path

import duckdb

from src import config as cfg
from .common import DB, csv_rows, export, parquet, records


def coordinate(value: str, latitude: bool) -> float | None:
    value = value.strip().upper().replace(",", ".")
    try:
        number = float(value)
    except ValueError:
        match = re.fullmatch(
            r"""(\d{1,3})[°º\s]+(\d{1,2})['’′\s]+(\d{1,2}(?:\.\d+)?)["″”'\s]*([NSWEO])""",
            value,
        )
        if not match:
            return None
        degrees, minutes, seconds, direction = match.groups()
        if direction not in ("NS" if latitude else "WEO"):
            return None
        if int(minutes) >= 60 or float(seconds) >= 60:
            return None
        number = int(degrees) + int(minutes) / 60 + float(seconds) / 3600
        if direction in "SWO":
            number = -number
    low, high = (-35, 6) if latitude else (-75, -32)
    return number if low <= number <= high else None


def airports(path: Path) -> Iterator[tuple]:
    codes = ("codigooaci", "oaci", "codigoicao", "icao", "ciad")
    rows = csv_rows(path, set(codes))
    header = next(rows)
    lat = ("latgeopoint", "latitudedecimal", "latitude", "lat")
    lon = ("longeopoint", "longgeopoint", "longitudedecimal", "longitude", "lon")
    if not set(lat).intersection(header) or not set(lon).intersection(header):
        raise ValueError(f"Coordenadas ausentes em {header}")

    def values(row: list[str], names: tuple[str, ...]) -> Iterator[str]:
        for name in names:
            if name in header:
                i = header.index(name)
                if i < len(row) and row[i].strip():
                    yield row[i].strip()

    for row in rows:
        code = next((s.upper() for s in values(row, codes)
                     if re.fullmatch("[a-zA-Z]{4}", s)), None)
        if not code:
            continue
        coords = []
        for names, is_lat in ((lat, True), (lon, False)):
            coords.append(next((n for s in values(row, names)
                                if (n := coordinate(s, is_lat)) is not None), None))
        if None not in coords:
            yield (code, next(values(row, ("nome", "nomedoaerodromo", "nomeaerodromo")), None),
                   next(values(row, ("municipio", "municipioatendido", "cidade")), None),
                   next(values(row, ("uf", "ufatendida", "estado")), None), *coords)


def rank_hubs(db: DB, flights: str, dimension: str) -> list[dict]:
    years = ",".join(map(str, cfg.HUB_SELECTION_YEARS))
    result = records(db, f"""
        WITH totals AS (
            SELECT origin_icao, count(*) AS train_departures_2022_2023
            FROM {flights}
            WHERE year IN ({years}) AND origin_icao LIKE 'S%'
              AND NOT is_cancelled AND actual_dep IS NOT NULL
            GROUP BY origin_icao
        )
        SELECT row_number() OVER (
                   ORDER BY train_departures_2022_2023 DESC, origin_icao
               ) AS hub_rank, a.*, train_departures_2022_2023
        FROM totals JOIN {dimension} a ON origin_icao = icao_code
        ORDER BY hub_rank LIMIT {cfg.TOP_N_HUBS}
    """)
    if len({r["icao_code"] for r in result}) != cfg.TOP_N_HUBS:
        raise ValueError(f"Menos de {cfg.TOP_N_HUBS} origens válidas no treino")
    for row in result:
        if row["latitude"] is None or row["longitude"] is None:
            raise ValueError(f"Coordenadas ausentes em {row['icao_code']}")
    return result


def select_hubs() -> None:
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE airports (
            icao_code VARCHAR, airport_name VARCHAR, municipality VARCHAR, uf VARCHAR,
            latitude DOUBLE, longitude DOUBLE)""")
        rows = list(airports(cfg.AIRPORTS_CSV))
        if not rows:
            raise ValueError("Nenhum aeródromo válido")
        db.executemany("INSERT INTO airports VALUES (?, ?, ?, ?, ?, ?)", rows)
        export(db, """
            SELECT * FROM airports QUALIFY row_number() OVER (
                PARTITION BY icao_code ORDER BY airport_name, municipality, uf, latitude, longitude
            ) = 1 ORDER BY icao_code
        """, cfg.AIRPORTS_FILE)
        flights = parquet(cfg.VRA_DIR / "year=*" / "*.parquet")
        hubs = rank_hubs(db, flights, parquet(cfg.AIRPORTS_FILE))
        db.execute("""CREATE TABLE hubs AS SELECT 0::BIGINT AS hub_rank, *,
                      0::BIGINT AS train_departures_2022_2023 FROM airports LIMIT 0""")
        db.executemany("INSERT INTO hubs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       [list(hub.values()) for hub in hubs])
        export(db, "SELECT * FROM hubs ORDER BY hub_rank", cfg.HUBS_FILE)
