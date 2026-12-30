"""Figuras executivas a partir dos Parquets agregados da Fase 2."""

from pathlib import Path

import duckdb
import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter
import numpy as np
from statsmodels.stats.proportion import proportion_confint

from src import config as cfg
from src.ingestion.common import parquet, records

FILES = ("01_otp_mensal_e_companhias.png", "02_top15_hubs_pontualidade.png",
         "03_efeito_cascata_horario.png", "04_impacto_clima_hubs.png",
         "05_rotas_cronicas_vs_instaveis.png")
INK, BLUE, RED, GREEN, PURPLE = "#193247", "#0072B2", "#C64A08", "#008565", "#875592"
STYLE = {"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": "#BCCAD2",
         "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
         "axes.grid": True, "grid.alpha": .18, "legend.frameon": False,
         "axes.titleweight": "bold", "axes.titlepad": 14, "axes.titlecolor": INK}


def canvas(title: str, height: float = 6) -> Figure:
    fig = Figure(figsize=(14, height), layout="constrained")
    fig.suptitle(title, fontsize=18, fontweight="bold", x=.02, ha="left")
    fig.supxlabel("Fonte • ANAC VRA & Open-Meteo, 2022–2025", fontsize=9, color="#48647A")
    return fig


def monthly(months: list, airlines: list) -> Figure:
    fig = canvas("Atrasos e cancelamentos na malha doméstica")
    ax, rank = fig.subplots(1, 2, width_ratios=[1.65, 1])
    x = np.arange(len(months))
    for field, label, color in (("delay_15_rate", "Atraso >15 min", BLUE),
                                ("cancel_rate", "Cancelamento", RED)):
        ax.plot(x, [r[field] for r in months], color=color, lw=2.4, label=label)
    ax.set_xticks(x[::6], [r["year_month"] for r in months[::6]], rotation=35)
    ax.set(title="Evolução mensal", xlabel="Mês da partida prevista", ylabel="Taxa", ylim=(0, None))
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.legend()
    labels = [f"{r['airline_icao']}  ·  {r['total_flights']:,}" for r in airlines]
    rank.barh(labels, [r["delay_15_rate"] for r in airlines], color=BLUE, height=.55)
    rank.set(title="Companhia e total de voos", xlabel="Atraso >15 min")
    rank.xaxis.set_major_formatter(PercentFormatter(1))
    return fig


def hubs(rows: list) -> Figure:
    fig = canvas("Pontualidade e cancelamentos nos 15 hubs de origem", 7.5)
    ax = fig.subplots()
    y = np.arange(len(rows))
    for key, label, color, marker in (("delay_15_rate", ">15 min", BLUE, "o"),
                                       ("delay_60_rate", ">60 min", RED, "s"),
                                       ("cancel_rate", "Cancelado", GREEN, "^")):
        ax.scatter([r[key] for r in rows], y, label=label, color=color, marker=marker, s=62)
    ax.set_yticks(y, [r["origin_icao"] for r in rows])
    ax.set(xlabel="Taxa de atraso entre chegadas válidas ou cancelamento entre todos os voos",
           ylabel="Origem", xlim=(0, None))
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.legend(loc="upper center", ncol=3, bbox_to_anchor=(.5, 1.09))
    return fig


def cascade(hours: list, waves: list) -> Figure:
    fig = canvas("Como a pontualidade varia ao longo do dia?", 7)
    ax, heat = fig.subplots(1, 2)
    right = ax.twinx()
    right.grid(False)
    for axis, field, label, color in ((ax, "delay_15_rate", "Atraso >15 min", BLUE),
                                       (right, "p90_delay_arr_min", "P90 (min)", RED)):
        axis.plot([r["dep_hour"] for r in hours], [r[field] for r in hours], lw=2.4,
                  color=color, marker="o" if axis is ax else "s", ms=4)
        axis.set_ylabel(label, color=color)
        axis.tick_params(axis="y", colors=color)
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set(title="Malha nacional", xlabel="Hora prevista da partida", xlim=(-.3, 23.3))
    ax.set_xticks([*range(0, 23, 2), 23])
    ax.axvspan(5.5, 9.5, color=GREEN, alpha=.10)
    codes = sorted({r["origin_icao"] for r in waves})
    names = sorted({r["wave"] for r in waves})
    grid = np.full((len(codes), len(names)), np.nan)
    for row in waves:
        grid[codes.index(row["origin_icao"]), names.index(row["wave"])] = row["delta_delay_15_pp"]
    bound = max(1., float(np.nanmax(np.abs(grid))))
    heat.grid(False)
    image = heat.imshow(grid, aspect="auto", cmap="PuOr_r", vmin=-bound, vmax=bound)
    heat.set_xticks(range(len(names)), [s[:5] for s in names], rotation=30)
    heat.set_yticks(range(len(codes)), codes)
    heat.set(title="Atraso >15 min contra 06–09h do próprio hub", xlabel="Onda operacional (h)")
    fig.colorbar(image, ax=heat, label="Diferença (p.p.)", shrink=.75)
    return fig


def climate(rows: list) -> Figure:
    fig = canvas("Atrasos acima de 15 minutos por condição meteorológica nos hubs", 6.5)
    axes = fig.subplots(1, 3, sharey=True, width_ratios=[4, 4, 2])
    order = [
        ("rain_bucket", "Chuva (mm)", ["Sem chuva", "Fraca (0.1–2 mm)", "Moderada (2–10 mm)", "Forte (>10 mm)"]),
        ("wind_gust_bucket", "Rajadas (km/h)", ["<25 km/h", "25–40 km/h", "40–55 km/h", ">55 km/h"]),
        ("fog_risk_flag", "Neblina estimada", ["Normal", "Risco"]),
    ]
    for ax, (field, title, categories) in zip(axes, order):
        for i, category in enumerate(categories):
            row = next((r for r in rows if r["dimension"] == field and r["category"] == category), None)
            if not row or not row["valid_arr_flights"]:
                continue
            rate = row["delay_15_rate"]
            lo, hi = proportion_confint(row["delayed_15"], row["valid_arr_flights"], method="wilson")
            ax.bar(i, rate, color=BLUE if i == 0 else GREEN, width=.7)
            ax.errorbar(i, rate, yerr=[[max(0, rate-lo)], [max(0, hi-rate)]],
                        fmt="none", ecolor=INK, capsize=5)
        ax.set_xticks(range(len(categories)), categories, rotation=35, ha="right")
        ax.set_title(title)
    axes[0].set_ylabel("Taxa de atraso • IC 95% de Wilson")
    axes[0].yaxis.set_major_formatter(PercentFormatter(1))
    return fig


def routes(rows: list) -> Figure:
    fig = canvas("Rotas com atraso recorrente e rotas com cauda longa", 7)
    ax, key = fig.subplots(1, 2, width_ratios=[3, 1])
    key.axis("off")
    x0, y0 = rows[0]["median_cut"], rows[0]["p90_cut"]
    ax.axvline(x0, color=INK, ls="--", lw=1)
    ax.axhline(y0, color=INK, ls="--", lw=1)
    for label, color, marker in (
        ("Cronica e Instavel", RED, "D"), ("Cronica (Mediana Alta)", PURPLE, "s"),
        ("Instavel (Cauda Longa)", BLUE, "^"), ("Estavel/Pontual", GREEN, "o"),
    ):
        points = [r for r in rows if r["quadrant"] == label]
        ax.scatter([r["median_delay_arr_min"] for r in points],
                   [r["p90_delay_arr_min"] for r in points], c=color, marker=marker,
                   label=label, alpha=.65, s=30)
    key.legend(*ax.get_legend_handles_labels(), loc="upper left")
    ax.set(xlabel="Mediana do atraso na chegada (min)", ylabel="P90 do atraso na chegada (min)")
    # Identificação em coluna lateral, sem sobrepor os rótulos na nuvem.
    xy = np.array([[r["median_delay_arr_min"], r["p90_delay_arr_min"]] for r in rows])
    distance = np.linalg.norm((xy - [x0, y0]) / np.maximum(xy.std(axis=0), 1), axis=1)
    key.text(.04, .65, "Mais distantes dos cortes", weight="bold")
    for i, idx in enumerate(np.argsort(-distance, kind="stable")[:5]):
        r = rows[idx]
        annotation = ax.annotate(
            f"{r['origin_icao']} → {r['dest_icao']}", xy[idx],
            xytext=(.05, .55-i*.105), textcoords=key.transAxes, weight="bold",
            arrowprops={"arrowstyle": "-", "color": INK, "lw": .8, "alpha": .6})
        annotation.set_in_layout(False)
    return fig


def make_figures(directory: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db, mpl.rc_context(STYLE):
        def read(name: str, clause: str = "") -> list:
            return records(db, f"SELECT * FROM {parquet(directory / (name + '.parquet'))} {clause}")

        figures = [
            monthly(read("kpi_monthly", "ORDER BY year_month"),
                    read("kpi_by_airline", f"WHERE valid_arr_flights >= {cfg.MIN_AIRLINE_VALID} "
                         "ORDER BY delay_15_rate, airline_icao")),
            hubs(read("kpi_by_origin", "WHERE is_top15_hub ORDER BY delay_15_rate, origin_icao")),
            cascade(read("cascade_by_hour", "ORDER BY dep_hour"),
                    read("cascade_top15_hubs", "WHERE grain = 'wave'")),
            climate(read("weather_impact_overall")),
            routes(read("routes_chronic_vs_unstable", "ORDER BY origin_icao, dest_icao")),
        ]
        for fig, name in zip(figures, FILES, strict=True):
            fig.savefig(output / name, dpi=155, facecolor="white")
