"""Testes sem rede ou artefatos reais."""

import json

import joblib
import numpy as np
import pandas as pd
import pytest

from src import config as cfg
from src.modeling import train_evaluate as training
from src.modeling.cost_policy import (
    BASE, CAL, MODELS, T15, T60, choose_threshold, evaluate_policy, run_cost, scenario,
)
from src.modeling.explainability import explain, positive_values
from src.modeling.run_phase4 import report
from src.modeling.train_evaluate import OriginWaveRateBaseline, contract, ece, psi
from src.visualization.make_model_figures import FILES, make_model_figures


def test_baseline():
    x = pd.DataFrame({"origin_icao": ["AAA", "AAA", "BBB"], "dep_wave": ["am"]*3})
    fitted = OriginWaveRateBaseline().fit(x, np.array([0, 0, 1]))
    assert fitted.predict_proba(x)[0, 1] == pytest.approx(10/32)
    assert fitted.predict_proba(x.assign(dep_wave="pm"))[:, 1] == pytest.approx([1/3]*3)


def test_ece_and_psi():
    assert ece([0, 1, 1, 0], [0, 1, 1, 0]) == 0
    assert ece([0, 0, 1, 1], [.25, .25, .75, .75]) == pytest.approx(.25)
    ref = np.linspace(0, 1, 1000)
    assert psi(ref, ref) == 0
    assert psi(ref, ref + 1) > .25
    assert psi([0., 1., np.nan], [0., 1., np.nan]) == 0


def test_cost_and_bayes_limit():
    # Em cada centésimo de probabilidade, a frequência é exatamente o score.
    p = np.repeat(np.arange(101)/100, 100)
    y = (np.tile(np.arange(100), 101) < np.repeat(np.arange(101), 100)).astype(int)
    matrix = scenario()
    assert [matrix[k] for k in ("tn", "fp", "fn", "tp")] == pytest.approx([0, 1, 5, 3])
    assert choose_threshold(y, p) == pytest.approx(matrix["bayes_threshold"], abs=.01)
    policies = evaluate_policy(y, dict.fromkeys(MODELS, p), dict.fromkeys(MODELS, .33), matrix)
    assert policies[CAL]["total_cost"] < policies["never_alert"]["total_cost"]


def test_shap_binary_formats():
    data = np.ones((4, 5))
    for values in (data, [-data, data], np.stack([-data, data], axis=-1)):
        np.testing.assert_array_equal(positive_values(values, 4, 5), data)


def synthetic(directory):
    rng = np.random.default_rng(cfg.RANDOM_SEED)
    cats = ["origin_icao", "dest_icao", "airline_icao", "dep_wave", "calendar_segment"]
    nums = ["orig_is_rain", "orig_is_heavy_rain", "orig_is_strong_gust",
            "origin_sched_total_pm1h", "dep_hour", "prior_route_90d_count"]
    spec = dict(all_feature_columns=cats+nums, numeric_features=nums, categorical_features=cats,
                feature_groups={"A": cats+["dep_hour"], "B": [nums[3]], "D": nums[:3], "E": nums[-1:]},
                unavailable_features=[], target_columns=[T15, T60],
                metadata_columns=["flight_key", "year", "month", "quarter", "scheduled_dep"])
    (directory / "feature_schema.json").write_text(json.dumps(spec), encoding="utf-8")
    for split, years in training.YEARS.items():
        dates = pd.date_range(f"{years[0]}-01-01", f"{years[-1]+1}-01-01", freq="6h", inclusive="left")
        n = len(dates)
        signal = rng.integers(0, 2, n)
        draw = rng.random(n)
        df = pd.DataFrame(dict(flight_key=[f"{split}-{i}" for i in range(n)], year=dates.year,
            month=dates.month, quarter=dates.quarter, scheduled_dep=dates,
            origin_icao=rng.choice(["SBGR", "SBSP"], n), dest_icao="SBRJ",
            airline_icao="XYZ" if split == "test_2025" else "ABC",
            dep_wave=np.where(dates.hour < 12, "am", "pm"), calendar_segment="regular",
            orig_is_rain=signal, orig_is_heavy_rain=signal * rng.integers(0, 2, n),
            orig_is_strong_gust=rng.integers(0, 2, n), origin_sched_total_pm1h=rng.integers(1, 100, n),
            dep_hour=dates.hour, prior_route_90d_count=rng.integers(0, 50, n),
            target_delay_15=(draw < .10 + .65*signal).astype("int8"),
            target_delay_60=(draw < .03 + .25*signal).astype("int8")))
        df.to_parquet(directory / training.FILES[split], index=False)
    return spec


def test_contract_guard(tmp_path):
    spec = synthetic(tmp_path)
    spec["all_feature_columns"].append("actual_arr")
    (tmp_path / "feature_schema.json").write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="proibidas"):
        contract(tmp_path)


def test_pipeline_frozen_before_test(tmp_path, monkeypatch):
    synthetic(tmp_path)
    models = tmp_path / "models"
    monkeypatch.setattr(training, "GRID", [(7, 20, .15, 1.)])
    monkeypatch.setattr(cfg, "SHAP_SAMPLE_SIZE", 160)
    original = training.load_split

    def guarded(directory, split, spec):
        if split == "test_2025":
            for name in (T15, T60, "protocol"):
                assert (models / f"{name}.joblib").is_file()
        return original(directory, split, spec)

    monkeypatch.setattr(training, "load_split", guarded)
    result, bundle, test, pred, spec = training.train_evaluate(tmp_path, models, iterations=35)
    protocol = result["protocol"]
    assert (joblib.load(models / "protocol.joblib")) == protocol
    assert bundle.vocab["airline_icao"] == ["ABC"]
    result["cost_policy"] = run_cost(tmp_path, protocol)
    result["shap"] = explain(bundle, test, pred, spec, protocol["thresholds"][T15][CAL], tmp_path)
    assert result["shap"]["local_cases"] == ["TP", "TN", "FP", "FN"]
    assert "Pergunta 5" in report(result)
    json.dumps(result, allow_nan=False)
    make_model_figures(tmp_path, tmp_path, result)
    assert all((tmp_path / name).stat().st_size > 10240 for name in FILES)
    changed = test.copy()
    changed[T15] = 1-test[T60]
    changed[T60] = 1-test[T15]
    changed.to_parquet(tmp_path / training.FILES["test_2025"], index=False)
    again, other, _, second, _ = training.train_evaluate(tmp_path, models, iterations=35)
    assert not pred[T15].equals(second[T15])
    assert protocol == again["protocol"]
    for name in (*MODELS, BASE+"_60", CAL+"_60"):
        np.testing.assert_array_equal(pred[name], second[name])
    grid = np.linspace(.001, .999, 100)
    np.testing.assert_array_equal(training.calibrate(bundle.calibrator, grid),
                                  training.calibrate(other.calibrator, grid))
