import streamlit as st

from app import charts
from app.components import heading, insight, metrics, number, pct, plot, table
from app.data_loader import load

heading("03   /   Decisão operacional", "Simulador de risco e custo",
        "Teste de 2025 • Atraso na chegada acima de 15 minutos. Explore grupos de voos "
        "observados e compare políticas de alerta no conjunto completo.")
model = load("model_metrics")
policy = model["cost_policy"]["lightgbm_calibrated"]
matrix = model["protocol"]["matrix"]
scenarios = load("simulator_scenarios")
hubs = load("dim_hubs_top15").set_index("icao_code").municipality.to_dict()
st.subheader("Risco por cenário")
st.caption("Os filtros encadeados oferecem apenas combinações observadas. "
           "As estimativas descrevem grupos históricos, sem previsão individual em tempo real.")
controls = st.columns(2)
for i, (field, label) in enumerate([("origin_icao", "Aeroporto de origem"), ("dep_wave", "Onda de partida"),
                                    ("weather_regime", "Clima na origem"), ("congestion_regime", "Congestionamento")]):
    options = sorted(scenarios[field].dropna().unique())
    if field == "weather_regime":
        options.sort(key=lambda x: x != "Seco/Normal")
    if field == "congestion_regime":
        options = [x for x in ("Baixo", "Médio", "Alto") if x in options]
    selected = controls[i % 2].selectbox(label, options,
        format_func=(lambda x: f"{x} · {hubs[x].title()}") if field == "origin_icao" else str)
    scenarios = scenarios[scenarios[field] == selected]
row = scenarios.iloc[0]
metrics(("Voos no grupo", number(row.n_flights)), ("Risco médio previsto", pct(row.mean_pred_prob)),
        ("Atrasos observados", pct(row.actual_delay15_rate)),
        ("P10 a P90 do risco", f"{pct(row.p10_pred_prob, 1)} – {pct(row.p90_pred_prob, 1)}"))
st.caption("P10 e P90 descrevem a dispersão das probabilidades individuais. Grupos pequenos "
           "podem variar muito. O alerta foi aplicado a cada voo, sem usar a média do grupo.")
with st.expander("Como os cenários foram definidos"):
    low, high = model["protocol"]["congestion_cuts"]
    st.write(f"Os tercis do treino separam o total de movimentos programados em ±1 hora "
             f"nos cortes de {number(low, 1)} e {number(high, 1)}. Chuva acima de 10 mm ou rajada "
             "acima de 40 km/h caracteriza a faixa mais intensa.")
    st.write(load("feature_schema")["weather_policy"])
st.divider()
st.subheader("Política congelada • todos os voos do teste")
metrics(("Limiar de 2024", pct(policy["threshold"], 0)), ("Voos com alerta", pct(policy["alert_rate"])),
        ("Precisão", pct(policy["precision"])), ("Recall", pct(policy["recall"])))
insight(f"{number(policy['savings_vs_baseline_pct'], 2)}% de economia simulada",
        f"Custo médio de {number(policy['avg_cost_per_flight'], 4)} por voo frente a "
        f"{number(model['cost_policy']['business_baseline']['avg_cost_per_flight'], 4)} "
        "pela regra de origem e onda. A efetividade da ação é uma hipótese.")
st.subheader("Sensibilidade da política")
st.caption("A grade usa todos os voos de teste e independe dos filtros de cenário acima. "
           "A exploração de 2025 não altera o limiar escolhido em 2024.")
grid = load("cost_policy_grid")
a, b, c = st.columns(3)
ratios = sorted(grid.cost_ratio.unique())
effects = sorted(grid.mitigation_effectiveness.unique())
base_ratio = matrix["missed_delay_cost"]/matrix["alert_cost"]
ratio = a.selectbox("Custo do atraso / alerta", ratios, index=ratios.index(base_ratio) if base_ratio in ratios else 0,
                    format_func=lambda x: f"{x:g} para 1")
base_effect = matrix["mitigation_effectiveness"]
effect = b.selectbox("Efetividade da ação", effects, index=effects.index(base_effect) if base_effect in effects else 0,
                     format_func=lambda x: pct(x, 0))
part = grid[(grid.cost_ratio == ratio) & (grid.mitigation_effectiveness == effect)]
limits = sorted(part.threshold.unique().tolist())
limit = c.select_slider("Limiar exploratório", limits, value=min(limits, key=lambda x: abs(x-policy["threshold"])),
                        format_func=lambda x: pct(x, 1))
at_limit = part[part.threshold == limit].set_index("model_name")
cal = at_limit.loc["lightgbm_calibrated"]
baseline = at_limit.loc["business_baseline"]
test = next(r for r in model["comparison"] if r["split"] == "test_2025"
            and r["target"] == "target_delay_15" and r["model_name"] == "lightgbm_calibrated")
never = test["actual_positive_rate"] * ratio * matrix["alert_cost"]
metrics(("Custo LightGBM", number(cal.avg_cost_per_flight, 4)),
        ("Custo origem e onda", number(baseline.avg_cost_per_flight, 4)),
        ("Nunca alertar", number(never, 4)), ("Limiar teórico", pct(1/(ratio*effect))))
plot(charts.cost_curve(part, limit, never))
st.caption(f"Com limiar de {pct(limit, 1)}, o LightGBM alertaria {pct(cal.alert_rate)} dos voos. "
           "O limiar teórico assume probabilidades bem calibradas. A grade tem passos de 2,5 p.p.")
with st.expander("Consultar a grade de sensibilidade selecionada"):
    table(part, {"model_name": "Modelo", "threshold": "Limiar", "alert_rate": "Fração alertada",
                 "avg_cost_per_flight": "Custo médio", "total_cost": "Custo total"}, "custos")
