"""Gate de publicação usando somente app/data e o código do painel."""

import pandas as pd
import pyarrow.parquet as pq
import pytest
from streamlit.testing.v1 import AppTest

from app.catalog import CATALOG, LIMIT, validate_bundle
from app.data_loader import ROOT, load

pytestmark = pytest.mark.phase5_gate
APP_DIR = ROOT.parent  # ROOT aponta para app/data em caminho absoluto.


def test_bundle_integrity():
    info = validate_bundle(ROOT)
    assert info["total_bytes"] < LIMIT
    assert len(info["files"]) == len(CATALOG)
    for key, meta in info["files"].items():
        if key.endswith(".parquet"):
            assert pq.read_metadata(ROOT/key).num_rows == meta["rows"] > 0
    for name in CATALOG:
        value = load(name)
        if isinstance(value, pd.DataFrame):
            assert not value.empty
        else:
            assert value


def test_consistency():
    national = load("kpi_overview").query("scope == 'ALL'").iloc[0]
    monthly = load("kpi_monthly")
    assert monthly.year_month.nunique() == len(monthly) == 48
    assert monthly.total_flights.sum() == national.total_flights == load("phase3_feature_audit")["funnel"]["total_vra"]
    scenarios = load("simulator_scenarios")
    assert set(scenarios.origin_icao) == set(load("dim_hubs_top15").icao_code)
    assert scenarios.n_flights.sum() == load("phase3_feature_audit")["splits"]["test"]["n"]
    assert not scenarios.duplicated(["origin_icao", "dep_wave", "weather_regime", "congestion_regime"]).any()
    assert (scenarios.p10_pred_prob <= scenarios.p90_pred_prob).all()
    assert set(load("shap_local_examples")["case"]) == {"TP", "TN", "FP", "FN"}
    assert set(load("drift_quarterly_2025").quarter) == {1, 2, 3, 4}
    cost = load("cost_policy_grid")
    assert not cost.duplicated(["model_name", "cost_ratio", "mitigation_effectiveness", "threshold"]).any()
    assert set(cost.model_name) == {"lightgbm_calibrated", "business_baseline"}


@pytest.mark.parametrize(
    "script",
    [APP_DIR / "Home.py", *sorted((APP_DIR / "pages").glob("*.py"))],
    ids=lambda p: p.stem,
)
def test_render(script):
    screen = AppTest.from_file(str(script), default_timeout=45).run()
    assert not screen.exception and not screen.error
    assert screen.title
    if script.stem.startswith("3_"):
        screen.selectbox[0].select("SBSP").run()
        assert not screen.exception and not screen.error
    if script.stem.startswith("4_"):
        screen.radio[0].set_value("target_delay_60").run()
        assert not screen.exception and not screen.error
