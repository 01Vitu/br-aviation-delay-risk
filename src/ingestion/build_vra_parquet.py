"""Normalização mensal e deduplicação global do VRA."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from src import config as cfg
from src.contracts import VRA_ALIASES, VRA_OPTIONAL
from .common import DB, csv_rows, export, literal, normalize, records, write_json

TIMES = ("scheduled_dep", "actual_dep", "scheduled_arr", "actual_arr")
FORMATS = "['%d/%m/%Y %H:%M','%d/%m/%Y %H:%M:%S','%Y-%m-%d %H:%M:%S','%Y-%m-%dT%H:%M:%S']"


def transcribe(path: Path, temp: Path) -> list[str]:
    aliases = {key: [normalize(s) for s in (key, *names)] for key, names in VRA_ALIASES.items()}
    rows = csv_rows(path, set(aliases["flight_number"]))
    header = next(rows)
    indices: dict[str, int | None] = {}
    for key, options in aliases.items():
        indices[key] = next((header.index(o) for o in options if o in header), None)
        if indices[key] is None and key not in VRA_OPTIONAL:
            raise ValueError(f"{path}: campo ausente {key}, cabeçalho {header}")
    with temp.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["source_row", *indices])
        count = 0
        for count, row in enumerate(rows, 1):
            if any(header[len(row):]) or any(row[len(header):]):
                raise ValueError(f"{path}: quantidade de campos inválida no registro {count}")
            writer.writerow([count, *(row[i].strip() if i is not None else ""
                                      for i in indices.values())])
        if not count:
            raise ValueError(f"{path}: sem registros")
    return [name for i, name in enumerate(header) if name and i not in indices.values()]


def load_month(db: DB, path: Path, temp: Path, year: int, month: int) -> dict:
    extra = transcribe(path, temp)
    fields = []
    for name in VRA_ALIASES:
        expr = f"upper(trim({name}))"
        if name in TIMES:
            expr = f"try_strptime({name}, {FORMATS})"
        elif name == "flight_status":
            expr = f"strip_accents({expr})"
        fields.append(f"{expr} AS {name}")
    errors = ", ".join(f"({col} IS NOT NULL AND try_strptime({col}, {FORMATS}) IS NULL)"
                       f"::INT AS bad_{col}" for col in TIMES)
    columns = dict.fromkeys(("source_row", *VRA_ALIASES), "VARCHAR")
    db.execute(f"""
        CREATE OR REPLACE TEMP TABLE batch AS
        SELECT {year * 100 + month} AS source_month, source_row::INT AS source_row,
               {', '.join(fields)}, {errors}
        FROM read_csv({literal(temp)}, header=true, columns={columns}, delim=',',
                      quote='"', escape='"', auto_detect=false, parallel=false)
    """)
    db.execute("CREATE TABLE IF NOT EXISTS raw_vra AS SELECT * FROM batch LIMIT 0")
    db.execute("INSERT INTO raw_vra SELECT * FROM batch")
    return {"file": path.name, "extra_headers": extra,
            "rows": db.execute("SELECT count(*) FROM batch").fetchone()[0]}


def in_codes(column: str, codes: tuple[str, ...]) -> str:
    return f"{column} IN ({','.join(map(literal, codes))})"


def prepare(db: DB) -> dict:
    line = in_codes("line_type_code", cfg.DOMESTIC_LINE_TYPE_CODES)
    regular = in_codes("di_code", cfg.REGULAR_DI_CODES)
    db.execute(f"""
        CREATE VIEW classified AS
        SELECT *, coalesce(year(scheduled_dep), source_month // 100)::INT AS year,
               coalesce(month(scheduled_dep), source_month % 100)::INT AS month,
               scheduled_dep IS NULL AS used_file_month,
               coalesce(flight_status = 'CANCELADO', false) AS is_cancelled,
               {line} AS line_ok, {regular} AS di_ok
        FROM raw_vra
    """)
    bad = ", ".join(f"sum(bad_{c}) AS bad_{c}" for c in TIMES)
    annual = records(db, f"""
        SELECT year, count(*) AS raw_rows, count(*) FILTER (WHERE line_ok) AS domestic,
               count(*) FILTER (WHERE line_ok AND di_ok) AS filtered,
               count(*) FILTER (WHERE used_file_month) AS fallback_rows, {bad}
        FROM classified GROUP BY year ORDER BY year
    """)
    distributions = {}
    for column in ("line_type_code", "di_code", "flight_status"):
        distributions[column] = records(db, f"""
            SELECT year, {column} AS observed, count(*) AS n
            FROM classified GROUP BY year, {column} ORDER BY year, {column}
        """)
    db.execute("""
        CREATE VIEW eligible AS
        SELECT * EXCLUDE (line_ok, di_ok, bad_scheduled_dep, bad_actual_dep,
                          bad_scheduled_arr, bad_actual_arr),
               sha256(to_json([airline_icao, flight_number, origin_icao, dest_icao,
                               scheduled_dep::VARCHAR, di_code, line_type_code])) AS flight_key,
               CASE WHEN NOT is_cancelled THEN epoch(actual_dep - scheduled_dep)/60 END AS delay_dep_min,
               CASE WHEN NOT is_cancelled THEN epoch(actual_arr - scheduled_arr)/60 END AS delay_arr_min
        FROM classified WHERE line_ok AND di_ok
    """)
    return {"annual": annual, "distributions": distributions}


def deduplicate(db: DB) -> None:
    score = " + ".join(f"({col} IS NOT NULL)::INT" for col in TIMES)
    flags = ", ".join(
        f"coalesce(delay_{side}_min BETWEEN {cfg.MIN_DELAY_MIN} AND {cfg.MAX_DELAY_MIN},"
        f" false) AS is_valid_delay_{side}" for side in ("dep", "arr")
    )
    db.execute(f"""
        CREATE TABLE unique_vra AS
        WITH ranked AS (
            SELECT *, {flags}
            FROM eligible
            WHERE year BETWEEN {cfg.START_YEAR} AND {cfg.END_YEAR}
            QUALIFY row_number() OVER (
                PARTITION BY flight_key
                ORDER BY ({score}) DESC, source_month DESC, source_row DESC
            ) = 1
        )
        SELECT *, CASE WHEN is_valid_delay_dep THEN delay_dep_min END AS delay_dep_min_clean,
                  CASE WHEN is_valid_delay_arr THEN delay_arr_min END AS delay_arr_min_clean
        FROM ranked
    """)


def build_vra_parquet() -> None:
    cfg.INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cfg.INTERIM_DIR) as directory:
        work = Path(directory)
        with duckdb.connect(str(work / "vra.db")) as db:
            db.execute("SET threads=4")
            files = [load_month(db, cfg.vra_csv(y, m), work / "batch.csv", y, m)
                     for y, m in cfg.MONTHS]
            stats = prepare(db)
            deduplicate(db)
            for row in stats["annual"]:
                year = row["year"]
                row["outside_period"] = year not in cfg.YEARS
                row["final_rows"] = db.execute(
                    "SELECT count(*) FROM unique_vra WHERE year = ?", [year]
                ).fetchone()[0]
                row["duplicates_removed"] = (
                    0 if row["outside_period"] else row["filtered"] - row["final_rows"]
                )
            for year in cfg.YEARS:
                export(db, f"SELECT * FROM unique_vra WHERE year = {year}",
                       cfg.VRA_DIR / f"year={year}" / "part-0.parquet")
            write_json(cfg.VRA_STATS, {"files": files, **stats})
