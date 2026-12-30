"""Explicações em log-odds do LightGBM anterior à calibração."""

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedShuffleSplit

from src import config as cfg
from src.contracts import validate_no_forbidden_features
from .cost_policy import CAL, T15
from .train_evaluate import tree_frame


def positive_values(values, n_rows, n_features):
    if isinstance(values, list):
        values = values[-1]
    values = np.asarray(values)
    if values.ndim == 3:
        values = values[:, :, -1]
    if values.shape != (n_rows, n_features) or not np.isfinite(values).all():
        raise ValueError(f"Formato ou valores SHAP inválidos: {values.shape}")
    return values


def representative_cases(pred, threshold):
    positive = pred[T15].eq(1)
    alert = pred[CAL].ge(threshold)
    cases = {}
    for label, mask in (("TP", positive & alert), ("TN", ~positive & ~alert),
                        ("FP", ~positive & alert), ("FN", positive & ~alert)):
        scores = pred.loc[mask, CAL]
        if scores.empty:
            raise ValueError(f"Sem caso {label} no limiar congelado {threshold:.2f}")
        cases[label] = scores.idxmax() if label in ("TP", "FP") else scores.idxmin()
    return cases


def explain(bundle, test, pred, spec, threshold, directory):
    import shap

    validate_no_forbidden_features(bundle.columns)
    groups = {name: key for key, names in spec["feature_groups"].items() for name in names}
    size = min(len(test), cfg.SHAP_SAMPLE_SIZE)
    if size < len(test):
        strata = test.quarter * 2 + test[T15]
        splitter = StratifiedShuffleSplit(n_splits=1, test_size=size, random_state=cfg.RANDOM_SEED)
        _, sample = next(splitter.split(test, strata))
    else:
        sample = np.arange(size)
    cases = representative_cases(pred, threshold)
    # Os quatro casos extras não alteram a importância média da amostra.
    selected = test.iloc[np.r_[sample, list(cases.values())]]
    x = tree_frame(selected, bundle.columns, bundle.vocab)
    # O caminho nativo de TreeSHAP recebe os mesmos códigos do treino.
    # Categorias desconhecidas seguem o ramo de valores ausentes do LightGBM.
    for field in bundle.vocab:
        codes = x[field].cat.codes
        x[field] = codes.where(codes >= 0, np.nan)
    explainer = shap.TreeExplainer(bundle.booster, feature_perturbation="tree_path_dependent")
    values = positive_values(explainer.shap_values(x.to_numpy(dtype=float)), *x.shape)
    population = values[:size]
    importance = pd.DataFrame(dict(feature=bundle.columns, mean_abs_shap=np.abs(population).mean(0),
                                   mean_shap=population.mean(0), shap_std=population.std(0),
                                   feature_group=[groups[f] for f in bundle.columns]))
    importance = importance.sort_values("mean_abs_shap", ascending=False, kind="stable")
    importance.to_parquet(directory / "shap_global_importance.parquet", index=False)
    metadata = ["flight_key", "origin_icao", "dest_icao", "airline_icao", "dep_wave",
                "scheduled_dep", T15]
    rows = []
    for (label, idx), contributions in zip(cases.items(), values[size:], strict=True):
        record = test.loc[idx, metadata].to_dict()
        record.update(case=label, pred_prob_calibrated=float(pred.at[idx, CAL]), threshold=threshold)
        for rank, pos in enumerate(np.argsort(-np.abs(contributions), kind="stable")[:8], 1):
            name = bundle.columns[pos]
            value = test.at[idx, name]
            record[f"feature_{rank}"] = name
            record[f"value_{rank}"] = None if pd.isna(value) else str(value)
            record[f"shap_{rank}"] = float(contributions[pos])
        rows.append(record)
    pd.DataFrame(rows).to_parquet(directory / "shap_local_examples.parquet", index=False)
    return dict(sample_size=size, scale="raw_log_odds", top_features=importance.head(15).to_dict("records"),
                local_cases=list(cases))
