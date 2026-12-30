"""Gate da execução completa. O teste de 2025 não serve para retreino."""

import json

import joblib
import numpy as np
import pandas as pd
import pytest

from src import config as cfg
from src.contracts import validate_no_forbidden_features
from src.modeling.cost_policy import BASE, CAL, MODELS, T15, T60, choose_threshold, evaluate_policy
from src.modeling.run_phase4 import report
from src.modeling.train_evaluate import FILES as INPUTS
from src.modeling.train_evaluate import LADDER, contract, metrics, probability_column
from src.visualization.make_model_figures import FILES

pytestmark = pytest.mark.phase4_gate
DATA = cfg.PHASE4_DATA_DIR


def read(name):
    path = DATA / f"{name}.parquet"
    assert path.is_file() and path.stat().st_size
    table = pd.read_parquet(path)
    assert not table.empty
    return table


@pytest.fixture(scope="module")
def results():
    data = json.loads(cfg.MODEL_METRICS.read_text("utf-8"))
    assert data["shap"] and data["cost_policy"]
    assert cfg.MODELING_REPORT.read_text("utf-8") == report(data)
    return data


@pytest.fixture(scope="module")
def predictions():
    return {split: read(f"predictions_{split}") for split in ("val_2024", "test_2025")}


def test_models_and_temporal_policy(results, predictions):
    frozen = results["protocol"]
    assert joblib.load(cfg.PHASE4_MODELS_DIR / "protocol.joblib") == frozen
    assert frozen["threshold_split"] == "val_2024_h2"
    val = predictions["val_2024"]
    h2 = val[val.month >= 7]
    for target, names in LADDER.items():
        bundle = joblib.load(cfg.PHASE4_MODELS_DIR / f"{target}.joblib")
        assert bundle.target == target and bundle.columns == contract(DATA)["active"]
        validate_no_forbidden_features(bundle.columns)
        assert bundle.booster.n_estimators == frozen["selection"][target]["best"]["best_iteration"]
        calibration = frozen["calibration"][target]
        scores = calibration["candidates"]
        assert set(scores) == {"raw", "platt", "isotonic"}
        assert calibration["winner"] == min(scores, key=lambda k: (scores[k]["brier_score"], scores[k]["ece"]))
        for name in names:
            threshold = choose_threshold(h2[target], h2[probability_column(target, name)], frozen["matrix"])
            assert threshold == frozen["thresholds"][target][name]


def test_probabilities_and_metrics(results, predictions):
    comparison = read("model_comparison")
    bins = read("calibration_curves")
    assert len(comparison) == len(results["comparison"]) == 12
    assert len(bins) == 12*cfg.CALIBRATION_N_BINS
    for split, frame in predictions.items():
        source = pd.read_parquet(DATA / INPUTS[split], columns=["flight_key", T15, T60])
        assert frame.flight_key.is_unique
        pd.testing.assert_frame_equal(source.reset_index(drop=True), frame[source.columns].reset_index(drop=True))
        for target, names in LADDER.items():
            for name in names:
                p = frame[probability_column(target, name)]
                assert np.isfinite(p).all() and p.between(0, 1).all()
                curve = bins[(bins.split == split) & (bins.target == target) & (bins.model_name == name)]
                assert curve["count"].sum() == len(frame)
                assert set(curve.bin_idx) == set(range(cfg.CALIBRATION_N_BINS))
                row = comparison[(comparison.split == split) & (comparison.target == target)
                                 & (comparison.model_name == name)]
                assert len(row) == 1
                for key, value in metrics(frame[target], p).items():
                    assert row.iloc[0][key] == pytest.approx(value)


def test_primary_performance_and_cost(results, predictions):
    test = predictions["test_2025"]
    base, model = [metrics(test[T15], test[k]) for k in (BASE, CAL)]
    assert model["pr_auc"] > base["pr_auc"]
    assert model["brier_score"] < base["brier_score"]
    frozen = results["protocol"]
    policy = evaluate_policy(test[T15], test, frozen["thresholds"][T15], frozen["matrix"])
    assert policy == results["cost_policy"]
    assert policy[CAL]["avg_cost_per_flight"] < policy[BASE]["avg_cost_per_flight"]


def test_dashboard_artifacts(results, predictions):
    n = len(predictions["test_2025"])
    for name in ("hub", "airline"):
        errors = read(f"error_by_{name}_2025")
        assert errors.groupby("model_name").n_flights.sum().to_dict() == {BASE: n, CAL: n}
    drift = read("drift_quarterly_2025")
    assert sorted(drift.quarter) == [1, 2, 3, 4] and drift.n_flights.sum() == n
    assert np.isfinite(drift.psi).all() and (drift.psi >= 0).all()
    assert set(results["feature_psi"]) == {"Q1", "Q2", "Q3", "Q4"}
    for values in results["feature_psi"].values():
        assert len(values) == 5 and np.isfinite(list(values.values())).all()
    scenarios = read("simulator_scenarios")
    assert scenarios.n_flights.sum() == n
    assert (scenarios.p10_pred_prob <= scenarios.p90_pred_prob).all()
    assert scenarios.mean_pred_prob.between(0, 1).all()
    grid = read("cost_policy_grid")
    assert len(grid) == 2*4*3*31
    assert not grid.duplicated(["model_name", "cost_ratio", "mitigation_effectiveness", "threshold"]).any()
    assert set(grid.cost_ratio) == {3, 5, 8, 10} and set(grid.mitigation_effectiveness) == {.4, .6, .8}
    assert np.isfinite(grid.avg_cost_per_flight).all()


def test_shap_and_figures(results, predictions):
    global_table = read("shap_global_importance")
    local = read("shap_local_examples")
    assert results["shap"]["sample_size"] == cfg.SHAP_SAMPLE_SIZE
    assert global_table.feature.is_unique and set(global_table.feature) == set(contract(DATA)["active"])
    validate_no_forbidden_features(global_table.feature)
    validate_no_forbidden_features(global_table.columns)
    validate_no_forbidden_features(local.columns.drop(T15))
    assert global_table.mean_abs_shap.is_monotonic_decreasing
    assert np.isfinite(global_table[["mean_abs_shap", "mean_shap", "shap_std"]]).all().all()
    assert sorted(local["case"]) == ["FN", "FP", "TN", "TP"]
    assert local.flight_key.is_unique
    pred = predictions["test_2025"].set_index("flight_key")
    for _, row in local.iterrows():
        p = pred.loc[row.flight_key, CAL]
        assert row.pred_prob_calibrated == p and row[T15] == pred.loc[row.flight_key, T15]
        alert = p >= results["protocol"]["thresholds"][T15][CAL]
        assert row["case"] == ("T" if alert == bool(row[T15]) else "F") + ("P" if alert else "N")
        names = [row[f"feature_{i}"] for i in range(1, 9)]
        validate_no_forbidden_features(names)
        assert len(set(names)) == 8 and set(names) <= set(global_table.feature)
        assert np.isfinite([row[f"shap_{i}"] for i in range(1, 9)]).all()
    for filename in FILES:
        path = cfg.FIGURES_DIR / filename
        assert path.stat().st_size > 10240
        assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
