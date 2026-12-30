"""Auditoria independente dos Parquets publicados e do recorte original."""

import json
from pathlib import Path

import duckdb

from src import config as cfg
from src.contracts import FORBIDDEN_MODEL_FEATURES
from src.ingestion.common import DB, parquet, records, write_json, write_text
from .features import SPLITS, WEATHER_NOTE, register_inputs, schema, validate_columns


def split_metrics(db: DB, source: str, contract: dict) -> dict:
    features = contract["all_feature_columns"]
    missing = ", ".join(f"count(*) - count({col}) AS {col}" for col in features)
    nonfinite = " OR ".join(f"({col} IS NOT NULL AND NOT isfinite({col}))"
                            for col in contract["numeric_features"])
    row = records(db, f"""
        SELECT count(*) AS n, min(scheduled_dep)::VARCHAR AS min_dep,
               max(scheduled_dep)::VARCHAR AS max_dep, list(DISTINCT year ORDER BY year) AS years,
               avg(target_delay_15) AS prevalence_15, avg(target_delay_60) AS prevalence_60,
               count(*) FILTER (WHERE scheduled_flight_duration_min IS NULL) AS invalid_duration,
               count(*) FILTER (WHERE {nonfinite}) AS nonfinite_rows,
               count(*) FILTER (WHERE target_delay_15 IS NULL OR target_delay_60 IS NULL
                   OR target_delay_15 NOT IN (0,1) OR target_delay_60 NOT IN (0,1)
                   OR target_delay_60 > target_delay_15) AS invalid_targets,
               count(*) FILTER (WHERE scheduled_dep IS NULL OR year IS DISTINCT FROM year(scheduled_dep)
                   OR month IS DISTINCT FROM month(scheduled_dep)
                   OR quarter IS DISTINCT FROM quarter(scheduled_dep)) AS invalid_dates,
               count(*) FILTER (WHERE origin_icao IS NULL OR origin_icao NOT IN
                   (SELECT icao_code FROM dim_hubs_top15)) AS outside_hubs,
               count(*) FILTER (WHERE scheduled_dep >= DATE '{cfg.START_YEAR}-01-03'
                   AND (global_past90d_delay15_rate IS NULL OR global_past90d_delay60_rate IS NULL))
                   AS missing_global_after_start,
               {missing}
        FROM {source}
    """)[0]
    if not row["n"]:
        raise ValueError(f"Partição vazia em {source}")
    row["null_rates"] = {col: row.pop(col)/row["n"] for col in features}
    return row


def collect(db: DB, directory: Path) -> dict:
    contract = json.loads((directory / "feature_schema.json").read_text("utf-8"))
    if contract != schema():
        raise ValueError("feature_schema.json diverge do contrato da Fase 3")
    valid = f"is_valid_delay_arr AND delay_arr_min BETWEEN {cfg.MIN_DELAY_MIN} AND {cfg.MAX_DELAY_MIN}"
    eligible = f"in_hubs AND NOT is_cancelled AND {valid} AND scheduled_dep IS NOT NULL AND scheduled_arr IS NOT NULL"
    db.execute("""CREATE OR REPLACE TEMP VIEW population AS
        SELECT *, origin_icao IN (SELECT icao_code FROM dim_hubs_top15) AS in_hubs FROM vra""")
    funnel = records(db, f"""
        SELECT count(*) AS total_vra, count(*) FILTER (WHERE in_hubs) AS top15,
               count(*) FILTER (WHERE in_hubs AND NOT is_cancelled) AS operated,
               count(*) FILTER (WHERE in_hubs AND NOT is_cancelled AND {valid}) AS valid_arr,
               count(*) FILTER (WHERE {eligible}) AS eligible
        FROM population
    """)[0]
    splits, sources, errors = {}, [], []
    reference = None
    previous = None
    overlaps = 0
    for key, (filename, years) in SPLITS.items():
        source = parquet(directory / filename)
        fields = validate_columns(db, source)
        if reference is not None and fields != reference:
            errors.append(f"{key} com tipos divergentes")
        reference = fields
        sources.append(f"SELECT flight_key, scheduled_dep, origin_icao, target_delay_15, "
                       f"target_delay_60 FROM {source}")
        row = splits[key] = split_metrics(db, source, contract)
        if row["years"] != list(years):
            errors.append(f"{key} com anos incorretos")
        if previous and row["min_dep"] and previous >= row["min_dep"]:
            overlaps += 1
        previous = row["max_dep"]
        for check in ("nonfinite_rows", "invalid_targets", "invalid_dates", "outside_hubs",
                      "missing_global_after_start"):
            if row[check]:
                errors.append(f"{key} com falha em {check}")
    funnel["split_rows"] = sum(r["n"] for r in splits.values())
    union = " UNION ALL ".join(sources)
    duplicates = db.execute(f"""
        SELECT count(*) - count(DISTINCT flight_key) FROM ({union})
    """).fetchone()[0]
    mismatches = db.execute(f"""
        WITH expected AS (SELECT flight_key, scheduled_dep, origin_icao, delay_arr_min
                          FROM population WHERE {eligible})
        SELECT count(*) FROM expected e FULL JOIN ({union}) m USING (flight_key)
        WHERE e.flight_key IS NULL OR m.flight_key IS NULL
           OR e.scheduled_dep IS DISTINCT FROM m.scheduled_dep
           OR e.origin_icao IS DISTINCT FROM m.origin_icao
           OR m.target_delay_15 IS DISTINCT FROM (e.delay_arr_min > {cfg.DELAY_15_MIN})::TINYINT
           OR m.target_delay_60 IS DISTINCT FROM (e.delay_arr_min > {cfg.DELAY_60_MIN})::TINYINT
    """).fetchone()[0]
    # validate_columns já bloqueia aliases proibidos em cada arquivo.
    forbidden = (set(reference) - set(contract["target_columns"])) & FORBIDDEN_MODEL_FEATURES
    checks = dict(duplicate_keys=duplicates, temporal_overlaps=overlaps, forbidden_columns=len(forbidden),
                  nonfinite_rows=sum(r["nonfinite_rows"] for r in splits.values()),
                  source_mismatches=mismatches, count_difference=abs(funnel["eligible"]-funnel["split_rows"]))
    errors.extend(name for name, count in checks.items() if count)
    return dict(funnel=funnel, splits=splits, checks=checks, errors=errors,
                feature_counts={k: len(v) for k, v in contract["feature_groups"].items()},
                weather_policy=WEATHER_NOTE)


def markdown(data: dict) -> str:
    f, splits = data["funnel"], data["splits"]
    lines = [
        "# Auditoria da matriz T−2h", "",
        "Falhas — " + ", ".join(data["errors"]) if data["errors"] else "Verificações atendidas.",
        "", "## Funil de voos", "",
        f"VRA {f['total_vra']} → Top 15 {f['top15']} → sem cancelamento {f['operated']} → "
        f"chegada válida {f['valid_arr']} → horários completos {f['eligible']} → "
        f"partições {f['split_rows']}.", "",
        "| Partição | Linhas | Início | Fim | >15 min | >60 min | Duração inválida |",
        "|---|---:|---|---|---:|---:|---:|",
    ]
    for name, r in splits.items():
        lines.append(f"| {name} | {r['n']} | {r['min_dep']} | {r['max_dep']} | "
                     f"{r['prevalence_15']:.3%} | {r['prevalence_60']:.3%} | {r['invalid_duration']} |")
    lines.extend(["", "## Integridade", ""])
    for key, value in data["checks"].items():
        lines.append(f"- {key} — {value}")
    lines.extend([
        "", "## Valores ausentes", "", data["weather_policy"], "",
        "Os dias 1 e 2 de janeiro de 2022 não têm histórico elegível até D−2. "
        "Sem eventos recentes, as contagens são zero e as médias e taxas ficam nulas. "
        "Durações previstas fora de (0, 720] minutos são nulas. Destinos fora dos hubs "
        "não têm observações climáticas. No início da série podem faltar horas anteriores "
        "ao corte e o acumulado exige três observações completas.", "",
        "| Feature | Treino | Validação | Teste |", "|---|---:|---:|---:|",
    ])
    for col in splits["train"]["null_rates"]:
        rates = " | ".join(f"{splits[key]['null_rates'][col]:.4%}" for key in SPLITS)
        lines.append(f"| {col} | {rates} |")
    return "\n".join(lines) + "\n"


def audit_features() -> None:
    with duckdb.connect() as db:
        register_inputs(db, audit_only=True)
        data = collect(db, cfg.MODELING_DIR)
    write_json(cfg.REPORTS_DIR / "phase3_feature_audit.json", data)
    write_text(cfg.REPORTS_DIR / "phase3_feature_audit.md", markdown(data))
    if data["errors"]:
        raise ValueError(", ".join(data["errors"]))
