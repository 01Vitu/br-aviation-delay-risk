"""Auditoria de artefatos locais e relatórios reproduzíveis."""

import json
from typing import Any

import duckdb

from src import config as cfg
from src.contracts import OPEN_METEO_HOURLY_VARS, VRA_ALIASES
from .common import DB, parquet, records, write_json, write_text
from .fetch_weather import hours_in_year
from .select_hubs import rank_hubs

JSON_REPORT = cfg.REPORTS_DIR / "data_quality_report.json"
MD_REPORT = cfg.REPORTS_DIR / "data_quality_report.md"


def weather_metrics(db: DB) -> dict:
    nulls = ", ".join(f"count(*) - count({v}) AS null_{v}" for v in OPEN_METEO_HOURLY_VARS)
    expected = sum(map(hours_in_year, cfg.YEARS))
    db.execute(f"CREATE VIEW weather AS SELECT * FROM {parquet(cfg.WEATHER_FILE)}")
    coverage = records(db, f"""
        SELECT icao_code, {expected} AS expected_hours, count(*) AS hours,
               count(DISTINCT weather_timestamp) AS distinct_hours,
               count(*) FILTER (WHERE weather_timestamp IS NULL
                   OR weather_timestamp <> date_trunc('hour', weather_timestamp)
                   OR year IS DISTINCT FROM year(weather_timestamp)
                   OR year NOT BETWEEN {cfg.START_YEAR} AND {cfg.END_YEAR}) AS invalid_hours,
               min(weather_timestamp)::VARCHAR AS first_hour,
               max(weather_timestamp)::VARCHAR AS last_hour, {nulls}
        FROM weather GROUP BY icao_code ORDER BY icao_code
    """)
    join = records(db, """
        SELECT count(*) AS flights, count(w.weather_timestamp) AS matched
        FROM flights f JOIN hubs h ON h.icao_code = f.origin_icao
        LEFT JOIN (SELECT DISTINCT icao_code, weather_timestamp FROM weather) w
        ON w.icao_code = f.origin_icao AND w.weather_timestamp = date_trunc('hour', f.scheduled_dep)
    """)[0]
    join["coverage"] = join["matched"] / join["flights"] if join["flights"] else 0
    return {"hourly": coverage, "join": join}


def collect(include_weather: bool = True) -> dict:
    stats = json.loads(cfg.VRA_STATS.read_text("utf-8"))
    files = [cfg.vra_csv(y, m) for y, m in cfg.MONTHS]
    stats["raw_files_present"] = sum(p.is_file() and p.stat().st_size > 0 for p in files)
    stats["file_count"] = len(stats["files"])
    stats["filters"] = {"line_type_code": list(cfg.DOMESTIC_LINE_TYPE_CODES),
                        "di_code": list(cfg.REGULAR_DI_CODES)}
    stats["review_values"] = {}
    for field, distribution in stats["distributions"].items():
        accepted = stats["filters"].get(field, ["REALIZADO", "CANCELADO"])
        stats["review_values"][field] = sorted({
            str(row["observed"]) for row in distribution if row["observed"] not in accepted
        })
    with duckdb.connect() as db:
        source = parquet(cfg.VRA_DIR / "year=*" / "*.parquet")
        db.execute(f"CREATE VIEW flights AS SELECT * FROM {source}")
        db.execute(f"CREATE VIEW hubs AS SELECT * FROM {parquet(cfg.HUBS_FILE)}")
        stats["months"] = [r["ym"] for r in records(db, """
            SELECT DISTINCT year * 100 + month AS ym FROM flights ORDER BY ym
        """)]
        stats["duplicates_final"] = db.execute(
            "SELECT count(*) - count(DISTINCT flight_key) FROM flights"
        ).fetchone()[0]
        rates = ", ".join(f"avg(({name} IS NULL)::INT) AS {name}" for name in VRA_ALIASES)
        stats["null_rates"] = records(db, f"SELECT {rates} FROM flights")[0]
        limits = f"BETWEEN {cfg.MIN_DELAY_MIN} AND {cfg.MAX_DELAY_MIN}"
        stats["delays"] = records(db, f"""
            SELECT year, count(*) AS rows_found,
                   count(*) FILTER (WHERE delay_dep_min NOT {limits}) AS invalid_dep,
                   count(*) FILTER (WHERE delay_arr_min NOT {limits}) AS invalid_arr
            FROM flights GROUP BY year ORDER BY year
        """)
        stats["hubs"] = records(db, "SELECT * FROM hubs ORDER BY hub_rank")
        stats["ranking_matches_train"] = stats["hubs"] == rank_hubs(
            db, "flights", parquet(cfg.AIRPORTS_FILE)
        )
        stats["weather"] = weather_metrics(db) if include_weather else None
    return stats


def gate_errors(data: dict) -> list[str]:
    errors = []
    expected_files = sorted(cfg.vra_csv(y, m).name for y, m in cfg.MONTHS)
    if (data["raw_files_present"] != len(expected_files)
            or sorted(f["file"] for f in data["files"]) != expected_files
            or any(f["rows"] <= 0 for f in data["files"])):
        errors.append("Inventário VRA incompleto")
    if data["months"] != [100 * y + m for y, m in cfg.MONTHS]:
        errors.append("Meses ausentes ou fora do período")
    if data["duplicates_final"]:
        errors.append("Chaves duplicadas ou nulas")
    if any(r["filtered"] != r["duplicates_removed"] + r["final_rows"]
           for r in data["annual"] if not r["outside_period"]):
        errors.append("Deduplicação incompatível com o total filtrado")
    actual = {row["year"]: row["rows_found"] for row in data["delays"]}
    if actual != {r["year"]: r["final_rows"] for r in data["annual"] if not r["outside_period"]}:
        errors.append("Contagens anuais divergentes")
    if sum(f["rows"] for f in data["files"]) != sum(r["raw_rows"] for r in data["annual"]):
        errors.append("Contagem bruta divergente")
    hubs = data["hubs"]
    codes = {r["icao_code"] for r in hubs}
    if (not data["ranking_matches_train"] or len(hubs) != cfg.TOP_N_HUBS
            or len(codes) != cfg.TOP_N_HUBS or any(
                r["latitude"] is None or r["longitude"] is None
                or not -35 <= r["latitude"] <= 6 or not -75 <= r["longitude"] <= -32
                for r in hubs)):
        errors.append("Ranking ou coordenadas inválidas")
    weather = data["weather"]
    if weather is None:
        errors.append("Clima pendente")
    else:
        if ({r["icao_code"] for r in weather["hourly"]} != codes or any(
                r["hours"] != r["expected_hours"] or r["distinct_hours"] != r["hours"]
                or r["invalid_hours"] for r in weather["hourly"])):
            errors.append("Grade horária incompleta, duplicada ou inválida")
        if weather["join"]["coverage"] < 0.999:
            errors.append("Cobertura voo × clima abaixo de 99,9%")
    return errors


def table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "Sem registros."
    def line(values: Any) -> str:
        return "| " + " | ".join(str(v).replace("|", r"\|") if v is not None else "NULO"
                                for v in values) + " |"
    return "\n".join([line(rows[0]), line(["---"] * len(rows[0])),
                      *(line(row.values()) for row in rows)])


def markdown(data: dict) -> str:
    status = ", ".join(gate_errors(data)) or "Critérios de qualidade atendidos"
    parts = [
        "# Qualidade dos dados de aviação", status,
        f"VRA ingeridos **{data['file_count']}/{len(cfg.MONTHS)}**. "
        f"Arquivos brutos presentes **{data['raw_files_present']}**. "
        f"Duplicatas finais **{data['duplicates_final']}**.",
        "## Filtros e deduplicação",
        f"Contagens por ano de partida prevista. Na ausência da data, usa-se o mês do arquivo "
        f"(fallback_rows). domestic aplica tipo {', '.join(data['filters']['line_type_code'])} "
        f"e filtered acrescenta DI {', '.join(data['filters']['di_code'])}. "
        "As colunas bad indicam falhas de conversão. Anos externos ficam fora da saída.",
        table(data["annual"]),
        f"## Atrasos fora de [{cfg.MIN_DELAY_MIN}, {cfg.MAX_DELAY_MIN}] minutos",
        table(data["delays"]), "## Taxas de nulos após deduplicação",
        table([{"campo": k, "nulos": f"{v:.4%}" if v is not None else "—"}
               for k, v in data["null_rates"].items()]),
        "## Distribuições antes dos filtros",
    ]
    for key, rows in data["distributions"].items():
        review = ", ".join(data["review_values"][key]) or "nenhum"
        parts.extend([f"### {key}", f"Valores fora do recorte ou para revisão — {review}", table(rows)])
    extras = sorted({name for f in data["files"] for name in f["extra_headers"]})
    parts.extend(["Cabeçalhos adicionais — " + (", ".join(extras) or "nenhum"),
                  "## Hubs por decolagens em 2022–2023", table(data["hubs"])])
    if data["weather"]:
        join = data["weather"]["join"]
        parts.extend(["## Clima horário por origem",
                      f"Cobertura **{join['coverage']:.4%}** "
                      f"({join['matched']} de {join['flights']} voos pela hora prevista). "
                      "As colunas null indicam contagens de medições ausentes.",
                      table(data["weather"]["hourly"])])
    return "\n\n".join(parts) + "\n"


def audit_quality(include_weather: bool = True) -> None:
    data = collect(include_weather)
    write_json(JSON_REPORT, data)
    write_text(MD_REPORT, markdown(data))
    errors = gate_errors(data)
    if errors and not (not include_weather and errors == ["Clima pendente"]):
        raise ValueError(", ".join(errors))
