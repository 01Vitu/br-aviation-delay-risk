"""Execução em memória e reconciliação dos arquivos efetivamente publicados."""

import csv
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from src import config as cfg
from src.ingestion.common import DB, csv_rows, export, literal, parquet, records, write_json

SCRIPTS = ("01_kpis_pontualidade.sql", "02_efeito_cascata_horario.sql",
           "03_impacto_clima_hubs.sql", "04_rotas_cronicas_vs_instaveis.sql")
MARKER = re.compile(r"^-- name: ([a-z_0-9]+)$", re.M)
CHECKS = ("kpi_overview", "kpi_monthly", "kpi_by_airline", "kpi_by_origin", "kpi_by_route")


def script(name: str) -> str:
    return (cfg.SQL_DIR / name).read_text(encoding="utf-8")


def restore_airlines(db: DB, *, include_operations: bool = False) -> None:
    """Recupera a sigla quando a Fase 1 escolheu 'Empresa Aérea' antes da sigla."""
    if not db.execute("""SELECT count(*) FROM vra
        WHERE NOT regexp_full_match(airline_icao, '[A-Z0-9]{3}')""").fetchone()[0]:
        return
    with TemporaryDirectory() as tmp:
        mapping = Path(tmp) / "codes.csv"
        with mapping.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            for year, month in cfg.MONTHS:
                rows = csv_rows(cfg.vra_csv(year, month), {"siglaicaoempresaaerea", "icaoempresaaerea"})
                header = next(rows)
                index = next(i for i, name in enumerate(header)
                             if name in ("siglaicaoempresaaerea", "icaoempresaaerea"))
                writer.writerows((year*100 + month, n, row[index].strip().upper())
                                 for n, row in enumerate(rows, 1))
        extra = ("v.scheduled_arr, v.actual_dep, v.actual_arr, v.is_valid_delay_dep, "
                 "v.delay_dep_min, " if include_operations else "")
        db.execute(f"""
            CREATE TEMP TABLE corrected AS
            SELECT v.year, v.month, v.scheduled_dep, v.flight_key, v.origin_icao, v.dest_icao,
                   v.is_cancelled, v.is_valid_delay_arr, v.delay_arr_min, v.delay_arr_min_clean,
                   {extra}c.code AS airline_icao
            FROM vra v LEFT JOIN read_csv({literal(mapping)}, header=false, auto_detect=false,
                delim=',', columns={{'source_month':'INTEGER','source_row':'INTEGER','code':'VARCHAR'}}) c
            USING (source_month, source_row)
        """)
    if db.execute("""SELECT count(*) FROM corrected WHERE airline_icao IS NULL OR
                     NOT regexp_full_match(airline_icao, '[A-Z0-9]{3}')""").fetchone()[0]:
        raise ValueError("Há voos sem sigla ICAO válida após o cruzamento com os CSVs locais")
    db.execute("CREATE OR REPLACE VIEW vra AS SELECT * FROM corrected")


def register(db: DB, *, correct_codes: bool = True) -> None:
    db.execute(f"SET TimeZone = {literal(cfg.TIMEZONE)}")
    sources = {
        "vra": cfg.VRA_DIR / "year=*" / "*.parquet",
        "dim_airports": cfg.AIRPORTS_FILE, "dim_hubs_top15": cfg.HUBS_FILE,
        "weather_hourly": cfg.WEATHER_FILE,
        "dim_calendar": cfg.ANALYTICS_DIR / "dim_calendar_br.parquet",
    }
    for name, path in sources.items():
        db.execute(f"CREATE VIEW {name} AS SELECT * FROM {parquet(path)}")
    if correct_codes:
        restore_airlines(db)


def setup_analysis_views(db: DB) -> None:
    """Reutiliza as mesmas definições por voo na inferência independente."""
    for filename in SCRIPTS[:3]:
        db.execute(script(filename).split("-- name:", 1)[0])


def execute_sql(db: DB, directory: Path) -> None:
    db.execute(f"SET VARIABLE min_route_valid = {cfg.MIN_ROUTE_VALID}")
    for filename in SCRIPTS:
        sql = script(filename)
        db.execute(sql)
        for name in MARKER.findall(sql):
            export(db, f"SELECT * FROM {name}", directory / f"{name}.parquet")


def reconcile(db: DB, directory: Path, source_vra: str = "vra") -> dict:
    expected = records(db, f"""
        SELECT count(*) AS total_flights,
               count(*) FILTER (WHERE NOT is_cancelled AND is_valid_delay_arr
                                 AND delay_arr_min_clean IS NOT NULL) AS valid_arr_flights,
               count(*) FILTER (WHERE is_cancelled) AS cancelled_flights FROM {source_vra}
    """)[0]
    totals = {}
    for name in CHECKS:
        condition = "WHERE scope = 'ALL'" if name == "kpi_overview" else ""
        sums = ", ".join(f"sum({field}) AS {field}" for field in expected)
        source = parquet(directory / f"{name}.parquet")
        totals[name] = records(db, f"SELECT {sums} FROM {source} {condition}")[0]
    weather = records(db, f"""SELECT total_flights, matched_flights, unmatched_flights, coverage
        FROM {parquet(directory / 'weather_join_audit.parquet')}""")[0]
    hubs = db.execute(f"""SELECT count(*) FROM {source_vra}
                         WHERE origin_icao IN (SELECT icao_code FROM dim_hubs_top15)""").fetchone()[0]
    errors = [name for name, counts in totals.items() if counts != expected]
    if (not hubs or weather["total_flights"] != hubs
            or weather["matched_flights"] + weather["unmatched_flights"] != hubs
            or weather["coverage"] != weather["matched_flights"] / hubs
            or not 0.999 <= weather["coverage"] <= 1):
        errors.append("weather_join_audit")
    return dict(vra=expected, totals=totals, weather=weather, errors=errors)


def run_sql_analytics(db: DB) -> None:
    execute_sql(db, cfg.ANALYTICS_DIR)
    raw = parquet(cfg.VRA_DIR / "year=*" / "*.parquet")
    summary = reconcile(db, cfg.ANALYTICS_DIR, raw)
    write_json(cfg.REPORTS_DIR / "phase2_reconciliation.json", summary)
    if summary["errors"]:
        raise ValueError(f"Divergência na reconciliação de {summary['errors']}")
