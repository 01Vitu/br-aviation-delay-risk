"""Ajuste em 2022–23, calibração e política em 2024, avaliação congelada em 2025."""

import json
from dataclasses import dataclass

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src import config as cfg
from src.contracts import validate_no_forbidden_features
from .cost_policy import BASE, CAL, LINEAR, MODELS, RAW, T15, T60, choose_threshold, scenario

FILES = {"train": "train_2022_2023.parquet", "val_2024": "val_2024.parquet",
         "test_2025": "test_2025.parquet"}
YEARS = {"train": cfg.TRAIN_YEARS, "val_2024": cfg.VALIDATION_YEARS, "test_2025": cfg.TEST_YEARS}
LADDER = {T15: MODELS, T60: (BASE, CAL)}
GRID = [(31, 100, .08, .85), (63, 200, .06, .85),
        (31, 300, .05, 1.), (63, 400, .08, .75)]
SEED = cfg.RANDOM_SEED


def probability_column(target, model):
    return model if target == T15 else model + "_60"


def contract(directory):
    spec = json.loads((directory / "feature_schema.json").read_text("utf-8"))
    fields = spec["all_feature_columns"]
    validate_no_forbidden_features(fields)
    cats, nums = map(set, (spec["categorical_features"], spec["numeric_features"]))
    forbidden = set(spec["metadata_columns"] + spec["target_columns"]) | {
        "year", "month", "quarter", "flight_key", "scheduled_dep"}
    if (set(fields) != cats | nums or cats & nums or len(fields) != len(set(fields))
            or forbidden.intersection(fields) or spec["target_columns"] != [T15, T60]):
        raise ValueError("Contrato de colunas incompatível")
    spec["active"] = [f for f in fields if f not in spec["unavailable_features"]]
    spec["numbers"] = [f for f in spec["active"] if f in nums]
    return spec


def load_split(directory, split, spec):
    cols = spec["metadata_columns"] + [T15, T60] + spec["active"]
    df = pd.read_parquet(directory / FILES[split], columns=cols).reset_index(drop=True)
    dates = df.scheduled_dep.dt
    if (set(df.year) != set(YEARS[split]) or not (df.year == dates.year).all()
            or not (df.month == dates.month).all() or not (df.quarter == dates.quarter).all()
            or df.flight_key.isna().any() or df.flight_key.duplicated().any()
            or not df[[T15, T60]].isin([0, 1]).all().all()):
        raise ValueError(f"Partição inválida em {split}")
    for name in spec["categorical_features"]:
        df[name] = df[name].astype(object).where(df[name].notna(), np.nan)
    return df.astype(dict.fromkeys(spec["numbers"], "float32"))


class OriginWaveRateBaseline:
    keys = ["origin_icao", "dep_wave"]

    def __init__(self, m=cfg.SMOOTHING_M):
        self.m = m

    def fit(self, x, y):
        self.global_rate_ = float(np.mean(y))
        grouped = x[self.keys].assign(event=np.asarray(y)).groupby(self.keys, observed=True)
        table = grouped.event.agg(["sum", "count"])
        self.rates_ = (table["sum"] + self.m*self.global_rate_) / (table["count"]+self.m)
        return self

    def predict_proba(self, x):
        index = pd.MultiIndex.from_frame(x[self.keys])
        p = self.rates_.reindex(index).fillna(self.global_rate_).to_numpy()
        return np.column_stack([1-p, p])


def reliability(y, p, bins=cfg.CALIBRATION_N_BINS):
    y, p = np.asarray(y), np.asarray(p, dtype=float)
    if not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("Probabilidades fora de [0,1]")
    idx = np.minimum((p*bins).astype(int), bins-1)
    count = np.bincount(idx, minlength=bins)
    sums = np.bincount(idx, weights=p, minlength=bins)
    hits = np.bincount(idx, weights=y, minlength=bins)
    rows = [dict(bin_idx=i, count=int(n), mean_pred=float(sums[i]/n) if n else None,
                 fraction_pos=float(hits[i]/n) if n else None) for i, n in enumerate(count)]
    return float(np.abs(sums-hits).sum()/len(p)), rows


def ece(y, p):
    return reliability(y, p)[0]


def metrics(y, p):
    y, p = np.asarray(y), np.asarray(p, dtype=float)
    both = np.unique(y).size == 2
    return dict(n_flights=len(y), actual_positive_rate=float(y.mean()), mean_pred_prob=float(p.mean()),
                pr_auc=float(average_precision_score(y, p)) if y.any() else None,
                roc_auc=float(roc_auc_score(y, p)) if both else None,
                brier_score=float(brier_score_loss(y, p)), log_loss=float(log_loss(y, p, labels=[0, 1])),
                ece=ece(y, p))


def distribution(values, cuts):
    x = np.asarray(values, dtype=float)
    valid = np.isfinite(x)
    counts = np.bincount(np.searchsorted(cuts, x[valid], side="right"), minlength=len(cuts)+1)
    return (np.r_[counts, (~valid).sum()]/len(x)).clip(1e-6)


def psi_reference(values):
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    if not len(finite):
        return dict(cuts=[], shares=distribution(values, []).tolist())
    cuts = np.unique(np.quantile(finite, np.arange(1, cfg.PSI_N_BINS)/cfg.PSI_N_BINS))
    # Um ponto de massa no mínimo (p.ex. indicador raro) precisa de faixa própria.
    if cuts[0] == finite.min():
        cuts[0] = np.nextafter(cuts[0], np.inf)
    return dict(cuts=cuts.tolist(), shares=distribution(values, cuts).tolist())


def psi(reference, values):
    if not isinstance(reference, dict):
        reference = psi_reference(reference)
    p = np.asarray(reference["shares"])
    q = distribution(values, reference["cuts"])
    return float(((q-p)*np.log(q/p)).sum())


def linear_model(spec, c):
    numeric = Pipeline([("median", SimpleImputer(strategy="median")), ("scale", StandardScaler())])
    categorical = Pipeline([("missing", SimpleImputer(strategy="constant", fill_value="MISSING")),
                            ("encode", OneHotEncoder(handle_unknown="ignore", dtype=np.float32))])
    pre = ColumnTransformer([("numbers", numeric, spec["numbers"]),
                             ("categories", categorical, spec["categorical_features"])],
                            sparse_threshold=1.)
    return Pipeline([("transform", pre),
                     ("logit", LogisticRegression(C=c, max_iter=1000, random_state=SEED))])


def vocabulary(x, spec):
    return {name: sorted(x[name].dropna().unique().tolist()) for name in spec["categorical_features"]}


def tree_frame(x, columns, vocab):
    result = x[columns].copy(deep=False)
    for field, levels in vocab.items():
        result[field] = pd.Categorical(x[field], categories=levels)
    return result


def tree(params, iterations):
    return lgb.LGBMClassifier(**params, n_estimators=iterations, random_state=SEED, n_jobs=4,
                              verbosity=-1, subsample=.85, subsample_freq=1,
                              deterministic=True, force_col_wise=True, importance_type="gain")


def select_parameters(train, spec, iterations=450):
    internal = train.scheduled_dep >= pd.Timestamp("2023-10-01")
    fit, hold = train.loc[~internal], train.loc[internal]
    if fit.empty or hold.empty:
        raise ValueError("Treino requer ambos os períodos internos de ajuste e validação")
    trials = []
    for c in (.1, 1.):
        model = linear_model(spec, c).fit(fit[spec["active"]], fit[T15])
        prob = model.predict_proba(hold[spec["active"]])[:, 1]
        trials.append(dict(C=c, brier=float(brier_score_loss(hold[T15], prob))))
        del model
    chosen = {LINEAR: min(trials, key=lambda r: r["brier"]), "linear_trials": trials}
    vocab = vocabulary(fit, spec)
    x = tree_frame(fit, spec["active"], vocab)
    z = tree_frame(hold, spec["active"], vocab)
    for target in LADDER:
        trials = []
        for leaves, minimum, lr, fraction in (GRID if target == T15 else GRID[:2]):
            params = dict(num_leaves=leaves, min_child_samples=minimum, learning_rate=lr,
                          colsample_bytree=fraction)
            fitted = tree(params, iterations).fit(
                x, fit[target], eval_set=[(z, hold[target])], eval_metric="binary_logloss",
                callbacks=[lgb.early_stopping(30, verbose=False)])
            trials.append(dict(params=params, best_iteration=int(fitted.best_iteration_ or iterations),
                               log_loss=float(fitted.best_score_["valid_0"]["binary_logloss"])))
        chosen[target] = dict(best=min(trials, key=lambda r: r["log_loss"]), trials=trials)
    return chosen


def logit(p):
    v = np.clip(np.asarray(p), 1e-7, 1-1e-7)
    return np.log(v/(1-v)).reshape(-1, 1)


def fit_calibrator(method, p, y):
    if method == "platt":
        return LogisticRegression(C=1e6, random_state=SEED, max_iter=1000).fit(logit(p), y)
    if method == "isotonic":
        return IsotonicRegression(out_of_bounds="clip").fit(p, y)
    if method != "raw":
        raise ValueError(method)
    return None


def calibrate(model, p):
    if model is None:
        return p
    if isinstance(model, IsotonicRegression):
        return model.predict(p)
    return model.predict_proba(logit(p))[:, 1]


@dataclass
class FrozenModel:
    target: str
    columns: list
    vocab: dict
    baseline: OriginWaveRateBaseline
    booster: lgb.LGBMClassifier
    linear: Pipeline | None
    calibrator: object = None

    def scores(self, frame):
        x = frame[self.columns]
        p = self.booster.predict_proba(tree_frame(x, self.columns, self.vocab))[:, 1]
        result = {BASE: self.baseline.predict_proba(x)[:, 1], CAL: calibrate(self.calibrator, p)}
        if self.linear is not None:
            result[LINEAR] = self.linear.predict_proba(x)[:, 1]
        result[RAW] = p
        return result


def predictions(frame):
    return frame[["flight_key", "quarter", "month", "origin_icao", "airline_icao",
                  "dep_wave", T15, T60]].copy()


def freeze(train, val, spec, models_dir, iterations):
    """A única função de seleção só recebe os dois períodos anteriores ao teste."""
    validate_no_forbidden_features(spec["all_feature_columns"])
    if (train.scheduled_dep.dt.year.max() > 2023 or not val.scheduled_dep.dt.year.eq(2024).all()):
        raise ValueError("Período indevido para ajuste")
    selection = select_parameters(train, spec, iterations)
    h1 = val.month.to_numpy() <= 6
    h2 = ~h1
    x, vocab = train[spec["active"]], vocabulary(train, spec)
    reference = predictions(val)
    matrix = scenario()
    frozen = dict(selection=selection, thresholds={}, calibration={}, matrix=matrix, seed=SEED,
                  threshold_split="val_2024_h2", fit_end="2023-09-30", features=spec["active"],
                  congestion_cuts=np.quantile(train.origin_sched_total_pm1h, [1/3, 2/3]).tolist())
    bundles = {}
    models_dir.mkdir(parents=True, exist_ok=True)
    for target, names in LADDER.items():
        print(f"Reajuste em 2022–2023 e calibração de {target}", flush=True)
        best = selection[target]["best"]
        linear = None
        if target == T15:
            linear = linear_model(spec, selection[LINEAR]["C"]).fit(x, train[target])
        booster = tree(best["params"], best["best_iteration"]).fit(
            tree_frame(x, spec["active"], vocab), train[target])
        baseline = OriginWaveRateBaseline(cfg.SMOOTHING_M).fit(x, train[target])
        bundle = FrozenModel(target, spec["active"], vocab, baseline, booster, linear)
        scores = bundle.scores(val)
        p, y = scores[RAW], val[target].to_numpy()
        candidates, methods = {}, {}
        for method in ("raw", "platt", "isotonic"):
            methods[method] = fit_calibrator(method, p[h1], y[h1])
            candidates[method] = metrics(y[h2], calibrate(methods[method], p[h2]))
        winner = min(candidates, key=lambda k: (candidates[k]["brier_score"], candidates[k]["ece"]))
        scores[CAL] = calibrate(methods[winner], p)
        frozen["thresholds"][target] = {
            name: choose_threshold(y[h2], scores[name][h2], matrix) for name in names
        }
        frozen["calibration"][target] = dict(
            winner=winner, fit="val_2024_h1", selection="val_2024_h2", candidates=candidates,
            h2_metrics={name: metrics(y[h2], scores[name][h2]) for name in names},
            refit="val_2024" if winner != "raw" else "identity")
        # Validação preserva as probabilidades usadas para selecionar a política.
        for name in names:
            reference[probability_column(target, name)] = scores[name]
        bundle.calibrator = fit_calibrator(winner, p, y)
        if target == T15:
            gains = pd.Series(booster.feature_importances_, index=bundle.columns)
            top = gains.loc[spec["numbers"]].sort_values(ascending=False, kind="stable").head(5)
            frozen["psi"] = {name: psi_reference(val[name]) for name in top.index}
            # Mesma escala do modelo final para comparar distribuições de scores.
            frozen["psi"]["score"] = psi_reference(calibrate(bundle.calibrator, p))
        joblib.dump(bundle, models_dir / f"{target}.joblib")
        bundles[target] = bundle
    joblib.dump(frozen, models_dir / "protocol.joblib")
    return bundles, frozen, reference


def compare_frames(frames, directory):
    rows, bins = [], []
    for split, frame in frames.items():
        frame.to_parquet(directory / f"predictions_{split}.parquet", index=False)
        for target, names in LADDER.items():
            for name in names:
                p = frame[probability_column(target, name)]
                labels = dict(target=target, model_name=name, split=split)
                rows.append({**labels, **metrics(frame[target], p)})
                bins.extend({**labels, **row} for row in reliability(frame[target], p)[1])
    pd.DataFrame(rows).to_parquet(directory / "model_comparison.parquet", index=False)
    pd.DataFrame(bins).to_parquet(directory / "calibration_curves.parquet", index=False)
    return rows, bins


def audit_test(test, pred, frozen, directory):
    segments = {}
    for column, level in (("origin_icao", "hub"), ("airline_icao", "airline")):
        rows = []
        for key, frame in pred.groupby(column, observed=True, dropna=False):
            for model in (BASE, CAL):
                rows.append({column: key, "model_name": model, **metrics(frame[T15], frame[model])})
        pd.DataFrame(rows).to_parquet(directory / f"error_by_{level}_2025.parquet", index=False)
        segments[level] = rows
    drift, feature_psi = [], {}
    for quarter, frame in pred.groupby("quarter", sort=True):
        score = psi(frozen["psi"]["score"], frame[CAL])
        level = "Estável" if score < .10 else "Moderado" if score < .25 else "Crítico"
        drift.append(dict(quarter=int(quarter), psi=score, alert=level, actual_rate=float(frame[T15].mean()),
                          **metrics(frame[T15], frame[CAL])))
        feature_psi[f"Q{quarter}"] = {
            field: psi(ref, test.loc[frame.index, field])
            for field, ref in frozen["psi"].items() if field != "score"
        }
    pd.DataFrame(drift).to_parquet(directory / "drift_quarterly_2025.parquet", index=False)
    data = pred[["origin_icao", "dep_wave", CAL, T15]].copy()
    data["weather_regime"] = np.select(
        [(test.orig_is_heavy_rain == 1) | (test.orig_is_strong_gust == 1), test.orig_is_rain == 1,
         test.orig_is_rain.isna() | test.orig_is_strong_gust.isna()],
        ["Chuva Forte / Rajada", "Chuva Fraca/Moderada", "Sem registro"], default="Seco/Normal")
    index = np.searchsorted(frozen["congestion_cuts"], test.origin_sched_total_pm1h)
    data["congestion_regime"] = np.array(["Baixo", "Médio", "Alto"])[index]
    group = data.groupby(["origin_icao", "dep_wave", "weather_regime", "congestion_regime"],
                         observed=True, dropna=False)
    scenarios = group.agg(n_flights=(CAL, "size"), mean_pred_prob=(CAL, "mean"),
                          actual_delay15_rate=(T15, "mean"))
    for q in (10, 90):
        scenarios[f"p{q}_pred_prob"] = group[CAL].quantile(q/100)
    scenarios.reset_index().to_parquet(directory / "simulator_scenarios.parquet", index=False)
    return drift, feature_psi, segments


def train_evaluate(directory, models_dir, iterations=450):
    spec = contract(directory)
    train = load_split(directory, "train", spec)
    val = load_split(directory, "val_2024", spec)
    bundles, frozen, reference = freeze(train, val, spec, models_dir, iterations)
    del train, val
    # Nenhum acesso à partição de teste ocorre antes da persistência dos dois modelos.
    test = load_split(directory, "test_2025", spec)
    pred = predictions(test)
    for target, bundle in bundles.items():
        scores = bundle.scores(test)
        for name in LADDER[target]:
            pred[probability_column(target, name)] = scores[name]
    rows, bins = compare_frames({"val_2024": reference, "test_2025": pred}, directory)
    drift, feature_psi, segments = audit_test(test, pred, frozen, directory)
    result = dict(protocol=frozen, comparison=rows, calibration_curves=bins, segments=segments,
                  quarterly_drift=drift, feature_psi=feature_psi)
    return result, bundles[T15], test, pred, spec
