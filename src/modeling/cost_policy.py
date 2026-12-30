"""Custos normalizados. Uma ação custa A mesmo quando o voo atrasa."""

from itertools import product

import numpy as np
import pandas as pd

from src import config as cfg

BASE = "business_baseline"
LINEAR = "logistic_regression"
RAW = "lightgbm_raw"
CAL = "lightgbm_calibrated"
MODELS = (BASE, LINEAR, RAW, CAL)
T15, T60 = "target_delay_15", "target_delay_60"
SELECTION = np.arange(5, 81) / 100
SENSITIVITY = np.arange(50, 801, 25) / 1000


def scenario(alert=cfg.DEFAULT_ALERT_COST, missed=cfg.DEFAULT_MISSED_DELAY_COST,
             effectiveness=cfg.DEFAULT_MITIGATION_EFFECTIVENESS):
    if alert <= 0 or missed <= 0 or not 0 < effectiveness <= 1:
        raise ValueError("Custos e efetividade inválidos")
    return dict(alert_cost=alert, missed_delay_cost=missed, mitigation_effectiveness=effectiveness,
                tn=0., fp=alert, fn=missed, tp=alert+(1-effectiveness)*missed,
                bayes_threshold=alert/(effectiveness*missed))


def counts(y, p, thresholds):
    """Uma ordenação para toda a grade. O alerta inclui a igualdade."""
    y, p = np.asarray(y, dtype=int), np.asarray(p, dtype=float)
    order = np.argsort(p)
    cumulative = np.r_[0, np.cumsum(y[order])]
    idx = np.searchsorted(p[order], thresholds, side="left")
    return len(y)-idx, cumulative[-1]-cumulative[idx], cumulative[-1]


def costs(alerts, tp, positives, matrix):
    return (alerts-tp)*matrix["fp"] + (positives-tp)*matrix["fn"] + tp*matrix["tp"]


def choose_threshold(y, p, matrix=None):
    matrix = matrix or scenario()
    curve = costs(*counts(y, p, SELECTION), matrix)
    ties = np.flatnonzero(np.isclose(curve, curve.min(), rtol=0, atol=1e-9))
    best = ties[np.argmin(abs(SELECTION[ties] - matrix["bayes_threshold"]))]
    return float(SELECTION[best])


def evaluate_policy(y, scores, thresholds, matrix):
    y = np.asarray(y)
    results = {}
    for name in ("never_alert", "always_alert", *MODELS):
        cutoff = thresholds.get(name)
        action = (np.asarray(scores[name]) >= cutoff if cutoff is not None
                  else np.full(len(y), name == "always_alert"))
        tp, n, positives = int(y[action].sum()), int(action.sum()), int(y.sum())
        total = costs(n, tp, positives, matrix)
        results[name] = dict(threshold=cutoff, alert_rate=n/len(y), precision=tp/n if n else 0.,
                             recall=tp/positives if positives else 0.,
                             f1=2*tp/(n+positives) if n+positives else 0.,
                             total_cost=total, avg_cost_per_flight=total/len(y))
    for row in results.values():
        for label, ref in (("never_alert", "never_alert"), ("baseline", BASE)):
            reference = results[ref]["total_cost"]
            row[f"savings_vs_{label}_pct"] = 100*(1-row["total_cost"]/reference) if reference else None
    return results


def run_cost(data_dir, frozen):
    test = pd.read_parquet(data_dir / "predictions_test_2025.parquet")
    matrix = frozen["matrix"]
    policy = evaluate_policy(test[T15], test, frozen["thresholds"][T15], matrix)
    rows = []
    for name in (CAL, BASE):
        alerts, hits, positives = counts(test[T15], test[name], SENSITIVITY)
        for ratio, effect in product((3., 5., 8., 10.), (.4, .6, .8)):
            a = matrix["alert_cost"]
            total = costs(alerts, hits, positives, scenario(a, a*ratio, effect))
            rows.append(pd.DataFrame(dict(model_name=name, cost_ratio=ratio,
                        mitigation_effectiveness=effect, threshold=SENSITIVITY,
                        alert_rate=alerts/len(test), total_cost=total,
                        avg_cost_per_flight=total/len(test))))
    pd.concat(rows, ignore_index=True).to_parquet(data_dir / "cost_policy_grid.parquet", index=False)
    return policy
