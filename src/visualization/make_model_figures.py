"""Figuras regeneráveis a partir das previsões e métricas persistidas."""

import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve

from src.modeling.cost_policy import BASE, CAL, LINEAR, RAW, MODELS, T15, SENSITIVITY, costs, counts

FILES = ("06_model_comparison_and_calibration.png", "07_shap_and_drift_2025.png",
         "08_cost_policy_savings.png")
INK, BLUE, RED, GREEN, PURPLE = "#193247", "#0072B2", "#C64A08", "#008565", "#875592"
COLORS = {BASE: INK, LINEAR: PURPLE, RAW: RED, CAL: BLUE}
LABELS = {BASE: "Origem e onda", LINEAR: "Logística", RAW: "LightGBM", CAL: "LightGBM calibrado"}
STYLE = {"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": "#BCCAD2",
         "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
         "axes.grid": True, "grid.alpha": .18, "legend.frameon": False,
         "axes.titleweight": "bold", "axes.titlepad": 12, "axes.titlecolor": INK}


def canvas(title, note):
    fig = Figure(figsize=(15, 7), layout="constrained")
    fig.suptitle(title, x=.02, ha="left", fontsize=17, weight="bold")
    fig.supxlabel(f"ANAC VRA & Open-Meteo • Top 15 hubs • 2025   |   {note}", fontsize=9, color=INK)
    return fig


def comparison(pred, bins, results):
    fig = canvas("Atraso acima de 15 minutos • discriminação e calibração",
                 "PR-AUC calculada por precisão média. Bins vazios foram omitidos.")
    left, right = fig.subplots(1, 2)
    rows = {r["model_name"]: r for r in results["comparison"]
            if r["target"] == T15 and r["split"] == "test_2025"}
    right.plot([0, 1], [0, 1], ls=":", color=INK, lw=1.2)
    left.axhline(pred[T15].mean(), ls=":", color=INK, alpha=.55)
    for name in MODELS:
        precision, recall, _ = precision_recall_curve(pred[T15], pred[name])
        row = rows[name]
        line = dict(color=COLORS[name], linewidth=2, linestyle="--" if name == RAW else "-")
        left.step(recall, precision, where="post", **line,
                  label=f"{LABELS[name]}  ·  PR-AUC {row['pr_auc']:.3f}")
        subset = bins[(bins.target == T15) & (bins.split == "test_2025")
                      & (bins.model_name == name) & (bins["count"] > 0)]
        right.plot(subset.mean_pred, subset.fraction_pos, marker="o", ms=4, **line,
                   label=f"{LABELS[name]}  ·  Brier {row['brier_score']:.4f}   ECE {row['ece']:.4f}")
    left.set(title="Precisão e cobertura dos atrasos", xlabel="Recall", ylabel="Precisão")
    right.set(title="Probabilidade prevista e frequência observada", xlabel="Probabilidade média",
              ylabel="Proporção observada")
    for axis in (left, right):
        axis.set(xlim=(0, 1), ylim=(0, 1))
        axis.xaxis.set_major_formatter(PercentFormatter(1))
        axis.yaxis.set_major_formatter(PercentFormatter(1))
        axis.legend(loc="upper center", bbox_to_anchor=(.5, -.13), fontsize=9)
    return fig


def stability(results):
    fig = canvas("Fatores de risco e estabilidade trimestral",
                 "SHAP em log-odds do modelo bruto. O PSI usa os quantis de 2024.")
    left, right = fig.subplots(1, 2)
    if results["shap"]:
        top = results["shap"]["top_features"][::-1]
        colors = dict(zip("ABCDE", [BLUE, INK, RED, GREEN, PURPLE]))
        left.barh([r["feature"] for r in top], [r["mean_abs_shap"] for r in top],
                  color=[colors[r["feature_group"]] for r in top], height=.65)
        for group, label in zip("ABCDE", ["Estrutura", "Malha", "Operação", "Clima", "Histórico"]):
            left.plot([], [], marker="s", ls="", color=colors[group], label=label)
        left.set(title="15 maiores contribuições médias", xlabel="Média de |SHAP|")
        left.legend(loc="upper center", bbox_to_anchor=(.5, -.12), ncol=3, fontsize=9)
    else:
        left.axis("off")
        left.text(.5, .5, "SHAP omitido nesta execução", ha="center")
    drift = pd.DataFrame(results["quarterly_drift"])
    for field, label, color, marker in (("pr_auc", "PR-AUC", BLUE, "o"),
                                         ("brier_score", "Brier", RED, "s"), ("psi", "PSI", GREEN, "^")):
        right.plot(drift.quarter, drift[field], color=color, marker=marker, lw=2.4, label=label)
    right.set_xticks([1, 2, 3, 4], ["Q1", "Q2", "Q3", "Q4"])
    right.set(title="LightGBM calibrado", xlabel="Trimestre de 2025", ylabel="Valor da métrica",
              ylim=(0, None))
    right.legend(loc="upper center", bbox_to_anchor=(.5, -.12), ncol=3)
    return fig


def savings(pred, results):
    fig = canvas("Custo médio por voo em diferentes limiares de alerta",
                 "Os marcadores indicam decisões congeladas no segundo semestre de 2024.")
    axis = fig.subplots()
    matrix = results["protocol"]["matrix"]
    policy = results["cost_policy"]
    axis.axhline(policy["never_alert"]["avg_cost_per_flight"], color=RED, ls="--", label="Nunca alertar")
    for name in (BASE, CAL):
        y = costs(*counts(pred[T15], pred[name], SENSITIVITY), matrix)/len(pred)
        threshold = policy[name]["threshold"]
        axis.plot(SENSITIVITY, y, lw=2.5, color=COLORS[name],
                  label=f"{LABELS[name]}  ·  limiar {threshold:.2f}")
        axis.scatter(threshold, policy[name]["avg_cost_per_flight"], color=COLORS[name], s=90, zorder=4)
    axis.axvline(matrix["bayes_threshold"], color=GREEN, ls=":", label="Limiar de Bayes")
    axis.set(xlabel="Probabilidade mínima para alertar", ylabel="Custo normalizado por voo")
    axis.xaxis.set_major_formatter(PercentFormatter(1))
    axis.legend(loc="upper center", ncol=2, bbox_to_anchor=(.5, -.12))
    return fig


def make_model_figures(directory, output, results):
    output.mkdir(parents=True, exist_ok=True)
    pred = pd.read_parquet(directory / "predictions_test_2025.parquet")
    bins = pd.read_parquet(directory / "calibration_curves.parquet")
    with mpl.rc_context(STYLE):
        figures = [comparison(pred, bins, results), stability(results), savings(pred, results)]
        for fig, filename in zip(figures, FILES, strict=True):
            fig.savefig(output / filename, dpi=150, facecolor="white")
