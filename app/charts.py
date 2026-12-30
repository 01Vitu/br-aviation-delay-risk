"""Gráficos Plotly independentes do estado de navegação."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

NAVY, TEAL, ORANGE, BLUE, PURPLE = "#193247", "#00796F", "#BF5225", "#0072B2", "#805386"
COLORS = (BLUE, ORANGE, TEAL, PURPLE, NAVY)
MODELS = {"business_baseline": "Origem e onda", "logistic_regression": "Logística",
          "lightgbm_raw": "LightGBM bruto", "lightgbm_calibrated": "LightGBM calibrado"}


def style(fig, height=350):
    fig.update_layout(template="plotly_white", height=height, separators=",.",
                      margin=dict(t=12, b=42, l=12, r=24), font=dict(color=NAVY, size=13),
                      legend=dict(orientation="h", y=-.23, x=0), hoverlabel=dict(bgcolor="white"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(automargin=True, showgrid=False, zeroline=False)
    fig.update_yaxes(automargin=True, gridcolor="#E1EAF0", zeroline=False)
    return fig


def series(df, x, measures, percent=True, height=350):
    fig = go.Figure()
    ordered = df.sort_values(x)
    for i, (field, label) in enumerate(measures.items()):
        fig.add_scatter(x=ordered[x], y=ordered[field], name=label, mode="lines+markers",
                        line=dict(color=COLORS[i % len(COLORS)], width=2.6),
                        marker=dict(size=5, symbol=["circle", "diamond", "square"][i % 3]),
                        hovertemplate=("%{y:.2%}" if percent else "%{y:.4f}")+"<extra>%{fullData.name}</extra>")
    fig.update_layout(hovermode="x unified", showlegend=len(measures) > 1)
    fig.update_yaxes(tickformat=".1%" if percent else ".3f", rangemode="tozero")
    return style(fig, height)


def bars(df, label, measure, percent=True, *, diverging=False, height=None):
    data = df.dropna(subset=[measure]).sort_values(measure)
    colors = np.where(data[measure] < 0, TEAL, ORANGE) if diverging else BLUE
    fmt = ".2%" if percent else ".4f"
    fig = go.Figure(go.Bar(y=data[label], x=data[measure], orientation="h",
                           marker_color=colors, texttemplate="%{x:"+fmt+"}", textposition="auto",
                           hovertemplate="%{y} · %{x:"+fmt+"}<extra></extra>"))
    fig.update_xaxes(tickformat=".0%" if percent else ".3~f")
    fig.update_yaxes(type="category")
    return style(fig, height or max(230, 31*len(data)+70))


def routes(frame):
    fig = go.Figure()
    names = {"Cronica e Instavel": ("Crônica e instável", ORANGE),
             "Cronica (Mediana Alta)": ("Mediana alta", PURPLE),
             "Instavel (Cauda Longa)": ("Cauda longa", BLUE),
             "Estavel/Pontual": ("Estável", TEAL)}
    for key, group in frame.groupby("quadrant"):
        name, color = names[key]
        fig.add_scatter(x=group.median_delay_arr_min, y=group.p90_delay_arr_min,
                        text=group.origin_icao+" → "+group.dest_icao,
                        customdata=group[["valid_arr_flights", "delay_15_rate"]].to_numpy(),
                        mode="markers", name=name, marker=dict(size=9, opacity=.72, color=color),
                        hovertemplate=("%{text}<br>Mediana %{x:.1f} min · P90 %{y:.1f} min"
                                       "<br>%{customdata[0]:,.0f} chegadas · %{customdata[1]:.2%} com atraso"
                                       "<extra></extra>"))
    if not frame.empty:
        fig.add_vline(x=frame.median_cut.iloc[0], line_dash="dot", line_color=NAVY)
        fig.add_hline(y=frame.p90_cut.iloc[0], line_dash="dot", line_color=NAVY)
    fig.update_xaxes(title="Mediana do atraso (min)")
    fig.update_yaxes(title="P90 do atraso (min)")
    return style(fig, 470)


def heatmap(df, measure):
    matrix = df.pivot(index="origin_icao", columns="wave", values=measure).sort_index(axis=1)
    fig = go.Figure(go.Heatmap(z=matrix.to_numpy(), x=[s[:5]+"h" for s in matrix.columns],
                               y=matrix.index, zmid=0, xgap=2, ygap=2,
                               colorscale=[TEAL, "#F4F8FA", ORANGE], texttemplate="%{z:+.1f}",
                               hovertemplate="%{y} · %{x}<br>%{z:+.2f}<extra></extra>"))
    return style(fig, 515)


def reliability(bins):
    fig = go.Figure()
    fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(dash="dot", color=NAVY),
                    name="Referência ideal", hoverinfo="skip")
    for i, (key, name) in enumerate(MODELS.items()):
        part = bins[(bins.model_name == key) & (bins["count"] > 0)].sort_values("bin_idx")
        if part.empty:
            continue
        fig.add_scatter(x=part.mean_pred, y=part.fraction_pos, customdata=part["count"], name=name,
                        mode="lines+markers", line_color=COLORS[i],
                        hovertemplate="Previsto %{x:.2%}<br>Observado %{y:.2%}<br>%{customdata:,} voos")
    fig.update_xaxes(title="Risco médio previsto", tickformat=".0%")
    fig.update_yaxes(title="Frequência observada", tickformat=".0%")
    return style(fig, 430)


def cost_curve(frame, selected, never):
    pivot = frame.pivot(index="threshold", columns="model_name", values="avg_cost_per_flight").reset_index()
    fig = series(pivot, "threshold", {k: MODELS[k] for k in MODELS if k in pivot}, False, 420)
    fig.add_vline(x=selected, line_dash="dot", line_color=NAVY)
    fig.add_hline(y=never, line_dash="dash", line_color=TEAL, annotation_text="Nunca alertar")
    fig.update_xaxes(title="Limiar exploratório", tickformat=".0%")
    fig.update_yaxes(title="Custo médio por voo")
    return fig


def segment_comparison(errors, code, measure):
    fig = go.Figure()
    for key, color in (("business_baseline", NAVY), ("lightgbm_calibrated", BLUE)):
        group = errors[errors.model_name == key].sort_values(code)
        fig.add_bar(x=group[code], y=group[measure], name=MODELS[key], marker_color=color,
                    customdata=group.n_flights,
                    hovertemplate="%{x} · %{y:.4f}<br>%{customdata:,} voos")
    fig.update_layout(barmode="group")
    return style(fig, 410)


def local_contributions(row):
    return pd.DataFrame([dict(feature=row[f"feature_{i}"], valor=row[f"value_{i}"],
                              shap=row[f"shap_{i}"]) for i in range(1, 9)])
