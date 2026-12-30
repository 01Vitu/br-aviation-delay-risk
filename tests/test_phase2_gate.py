"""Valida os Parquets e relatórios da execução real."""

import json
import math

import duckdb
import pytest

from src import config as cfg
from src.analytics.run_sql_analytics import reconcile, register
from src.analytics.stats_tests import executive
from src.ingestion.common import parquet
from src.visualization.make_figures import FILES

pytestmark = pytest.mark.phase2_gate
TABLES = (
    "dim_calendar_br", "kpi_overview", "kpi_monthly", "kpi_by_airline", "kpi_by_origin",
    "kpi_by_route", "cascade_by_hour", "cascade_by_wave", "cascade_top15_hubs",
    "kpi_by_calendar_segment", "weather_impact_overall", "weather_impact_by_hub",
    "weather_join_audit", "routes_chronic_vs_unstable",
)


@pytest.fixture(scope="module")
def db():
    with duckdb.connect() as connection:
        register(connection, correct_codes=False)
        yield connection


@pytest.mark.parametrize("name", TABLES)
def test_output(db, name):
    path = cfg.ANALYTICS_DIR / f"{name}.parquet"
    assert path.is_file() and path.stat().st_size
    source = parquet(path)
    size = db.execute(f"SELECT count(*) FROM {source}").fetchone()[0]
    assert size > 0
    if name == "dim_calendar_br":
        assert size == 1461
        assert db.execute(f"SELECT count(DISTINCT date) FROM {source}").fetchone()[0] == size
        return
    if name == "kpi_monthly":
        assert size == 48
    if name == "cascade_by_hour":
        assert size == 24
    columns = db.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
    invalid = ["total_flights <= 0", "valid_arr_flights + cancelled_flights > total_flights"]
    for col, dtype, *_ in columns:
        if dtype in ("DOUBLE", "FLOAT"):
            invalid.append(f"({col} IS NOT NULL AND NOT isfinite({col}))")
        if col.endswith("_rate") or col in ("share_flights", "coverage"):
            invalid.append(f"{col} NOT BETWEEN 0 AND 1")
    if name != "weather_join_audit":
        invalid.extend(["cancel_rate IS NULL",
                        "valid_arr_flights > 0 AND (delay_15_rate IS NULL OR delay_60_rate IS NULL "
                        "OR median_delay_arr_min IS NULL OR p90_delay_arr_min IS NULL)",
                        "abs(otp_15_rate + delay_15_rate - 1) > 1e-10",
                        "abs(otp_60_rate + delay_60_rate - 1) > 1e-10"])
    assert db.execute(f"SELECT count(*) FROM {source} WHERE " + " OR ".join(invalid)).fetchone()[0] == 0


def test_reconciliation(db):
    results = reconcile(db, cfg.ANALYTICS_DIR)
    assert results["errors"] == []
    assert results["weather"]["coverage"] >= .999
    path = cfg.REPORTS_DIR / "phase2_reconciliation.json"
    assert json.loads(path.read_text("utf-8")) == results


def test_inference_reports():
    data = json.loads((cfg.REPORTS_DIR / "phase2_stats_summary.json").read_text("utf-8"))
    assert data["seed"] == cfg.RANDOM_SEED and data["correction"] == "Holm"
    assert len(data["airlines"]) >= 2
    assert all(row["n"] >= 10_000 for row in data["airlines"])
    assert set(data["tests"]) == {
        "H1_rate", "H1_minutes", "H2_rate", "H2_minutes", "H3_rain", "H3_gust", "H3_fog",
        "H4_eve_15", "H4_eve_60", "H4_holiday_15", "H4_holiday_60",
    }
    for key, row in data["tests"].items():
        assert 0 <= row["p_raw"] <= row["p_adj_holm"] <= 1
        if key.endswith("minutes"):
            assert all(0 < n <= 200_000 for n in row["n_tested"])
        else:
            assert 0 <= row["cramers_v"] <= 1
            if key != "H2_rate":
                assert all(math.isfinite(x) for x in row["ci95_pp"])
                assert row["ci95_pp"][0] <= row["delta_pp"] <= row["ci95_pp"][1]
    summary = (cfg.REPORTS_DIR / "phase2_executive_summary.md").read_text("utf-8")
    assert summary == executive(data) and "Fase 4" in summary


@pytest.mark.parametrize("name", FILES)
def test_figure(name):
    path = cfg.FIGURES_DIR / name
    assert path.stat().st_size > 10 * 1024
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
