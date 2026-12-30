"""Contrato e materialização da matriz T−2h."""

from pathlib import Path

import duckdb

from src import config as cfg
from src.analytics.run_sql_analytics import restore_airlines
from src.contracts import PRIMARY_TARGET, SECONDARY_TARGET, validate_no_forbidden_features
from src.ingestion.common import DB, export, literal, parquet, write_json

SPLITS = {
    "train": ("train_2022_2023.parquet", cfg.TRAIN_YEARS),
    "val": ("val_2024.parquet", cfg.VALIDATION_YEARS),
    "test": ("test_2025.parquet", cfg.TEST_YEARS),
}
METADATA = ["flight_key", "year", "month", "quarter", "scheduled_dep"]
TARGETS = [PRIMARY_TARGET.name, SECONDARY_TARGET.name]
CATEGORIES = "origin_icao dest_icao airline_icao dep_wave calendar_segment".split()
GROUPS = {
    "A": CATEGORIES + """
        dest_is_top15_hub scheduled_flight_duration_min dep_hour arr_hour iso_dow
        is_weekend is_national_holiday is_holiday_eve is_post_holiday is_carnaval_window
        is_corpus_christi dep_hour_sin dep_hour_cos day_of_year_sin day_of_year_cos
        iso_dow_sin iso_dow_cos""".split(),
    "B": """origin_sched_deps_pm1h origin_sched_arrs_pm1h origin_sched_total_pm1h
        origin_airline_sched_deps_pm1h dest_sched_arrs_pm1h dest_sched_deps_pm1h""".split(),
    "C": """origin_recent_dep_count_5h_2h origin_recent_dep_delay15_rate_5h_2h
        origin_recent_dep_delay_mean_5h_2h origin_recent_arr_count_5h_2h
        origin_recent_arr_delay15_rate_5h_2h origin_recent_arr_delay_mean_5h_2h
        origin_airline_recent_dep_count_5h_2h origin_airline_recent_dep_delay15_rate_5h_2h""".split(),
    "D": """orig_temperature_2m orig_precipitation orig_wind_speed_10m orig_wind_gusts_10m
        orig_cloud_cover orig_pressure_msl orig_weather_code orig_dew_point_spread
        orig_is_rain orig_is_heavy_rain orig_is_strong_gust orig_is_fog_risk
        orig_fog_morning_interaction orig_precip_prev_3h_sum dest_has_weather dest_precipitation
        dest_wind_gusts_10m dest_dew_point_spread dest_is_heavy_rain dest_is_strong_gust""".split(),
    "E": """global_past90d_delay15_rate global_past90d_delay60_rate prior_origin_30d_delay15_rate
        prior_origin_90d_delay15_rate prior_origin_wave_90d_delay15_rate prior_route_90d_delay15_rate
        prior_route_90d_count prior_airline_30d_delay15_rate prior_airline_90d_delay15_rate
        prior_airline_origin_90d_delay15_rate prior_origin_wave_90d_delay60_rate""".split(),
}
WEATHER_NOTE = (
    "Última hora histórica estritamente anterior ao corte na origem e no destino. "
    "A aproximação não comprova disponibilidade em tempo real. A fonte não registra a publicação. "
    "Magnus usa 17,62 e 243,12 °C. Pressão ao nível do mar e código meteorológico "
    "não constam da fonte e permanecem nulos."
)


def schema() -> dict:
    features = [name for group in GROUPS.values() for name in group]
    validate_no_forbidden_features(features)
    if set(features).intersection(METADATA) or len(features) != len(set(features)):
        raise ValueError("Metadado ou campo repetido na matriz")
    return dict(metadata_columns=METADATA, target_columns=TARGETS, categorical_features=CATEGORIES,
                numeric_features=[f for f in features if f not in CATEGORIES],
                all_feature_columns=features, feature_groups=GROUPS, smoothing_m=cfg.SMOOTHING_M,
                cutoff_hours=cfg.CUTOFF_HOURS, prior_lag_days=cfg.PRIOR_LAG_DAYS,
                weather_policy=WEATHER_NOTE, unavailable_features=["orig_pressure_msl", "orig_weather_code"])


def validate_columns(db: DB, relation: str) -> dict[str, str]:
    fields = {r[0]: r[1] for r in db.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()}
    expected = METADATA + TARGETS + schema()["all_feature_columns"]
    validate_no_forbidden_features(name for name in fields if name not in TARGETS)
    if list(fields) != expected or any(fields[t] != "TINYINT" for t in TARGETS):
        raise ValueError(f"Schema incompatível com a matriz T−2h: {fields}")
    return fields


def register_inputs(db: DB, *, audit_only: bool = False) -> None:
    db.execute(f"SET TimeZone = {literal(cfg.TIMEZONE)}")
    sources = {"vra": cfg.VRA_DIR / "year=*" / "*.parquet", "dim_hubs_top15": cfg.HUBS_FILE}
    if not audit_only:
        sources.update(weather_hourly=cfg.WEATHER_FILE,
                       dim_calendar=cfg.ANALYTICS_DIR / "dim_calendar_br.parquet")
    for name, path in sources.items():
        db.execute(f"CREATE VIEW {name} AS SELECT * FROM {parquet(path)}")
    if not audit_only:
        restore_airlines(db, include_operations=True)


def execute_features(db: DB) -> None:
    """Recebe uma sessão com as quatro relações, inclusive tabelas sintéticas."""
    values = dict(lo=cfg.MIN_DELAY_MIN, hi=cfg.MAX_DELAY_MIN, t15=cfg.DELAY_15_MIN,
                  t60=cfg.DELAY_60_MIN, cutoff_hours=cfg.CUTOFF_HOURS,
                  smoothing=cfg.SMOOTHING_M, start_year=cfg.START_YEAR)
    if cfg.PRIOR_LAG_DAYS != 2 or cfg.SMOOTHING_M <= 0:
        raise ValueError("O SQL requer D−2 e suavização positiva")
    for name, value in values.items():
        db.execute(f"SET VARIABLE {name} = {value}")
    db.execute((cfg.SQL_DIR / "05_features_operacionais_t2h.sql").read_text("utf-8"))
    validate_columns(db, "model_matrix")


def materialize(db: DB, directory: Path) -> None:
    execute_features(db)
    for name, years in SPLITS.values():
        period = ",".join(map(str, years))
        export(db, f"SELECT * FROM model_matrix WHERE year IN ({period})", directory / name)
    write_json(directory / "feature_schema.json", schema())


def build_features() -> None:
    with duckdb.connect() as db:
        db.execute("SET threads=4")
        db.execute("SET preserve_insertion_order=false")
        register_inputs(db)
        materialize(db, cfg.MODELING_DIR)
