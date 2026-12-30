import streamlit as st

from app import charts
from app.components import badge, heading, insight, metrics, number, pct, plot, table
from app.data_loader import load

heading("04   /   Evidência do modelo", "Auditoria e SHAP",
        "Compare discriminação, calibração e estabilidade. Os diagnósticos por segmento "
        "e as explicações usam o alvo de 15 minutos no teste de 2025.")
summary = load("model_metrics")
performance, segments, drift, shap = st.tabs(["Modelos e calibração", "Erro por grupo", "Drift trimestral", "SHAP"])
with performance:
    a, b = st.columns(2)
    target = a.radio("Atraso na chegada", ["target_delay_15", "target_delay_60"],
                     format_func=lambda x: f"Acima de {x[-2:]} min", horizontal=True)
    split = b.radio("Período", ["test_2025", "val_2024"],
                    format_func=lambda x: "Teste 2025" if x == "test_2025" else "Validação 2024", horizontal=True)
    if split == "val_2024":
        st.info("O ano completo é descritivo. O primeiro semestre ajustou a calibração e o segundo selecionou o método.")
    data = load("model_comparison")
    data = data[(data.target == target) & (data.split == split)].copy()
    data["modelo"] = data.model_name.map(charts.MODELS)
    table(data, {"modelo": "Modelo", "pr_auc": "PR-AUC", "roc_auc": "ROC-AUC", "brier_score": "Brier",
                 "ece": "ECE", "log_loss": "Log loss", "mean_pred_prob": "Risco médio",
                 "actual_positive_rate": "Fração observada"}, "modelos")
    st.caption("PR-AUC e ROC-AUC maiores indicam melhor discriminação. Menor Brier, ECE e log loss é melhor.")
    if target == "target_delay_15" and split == "test_2025":
        by_name = data.set_index("model_name")
        raw, cal = by_name.loc["lightgbm_raw"], by_name.loc["lightgbm_calibrated"]
        insight("O que mudou após Platt?",
                f"Brier passou de {number(raw.brier_score, 5)} para {number(cal.brier_score, 5)}. "
                f"ECE passou de {number(raw.ece, 5)} para {number(cal.ece, 5)}. "
                "A escolha foi feita em 2024 e mantida durante o teste.")
    bins = load("calibration_curves")
    st.subheader("Calibração por faixa de risco")
    plot(charts.reliability(bins[(bins.target == target) & (bins.split == split)]))
    st.caption("Pontos acima da diagonal indicam que o modelo subestimou a frequência de atrasos.")
with segments:
    level = st.radio("Comparar por", ["Hub", "Companhia"], horizontal=True)
    name, code = ("hub", "origin_icao") if level == "Hub" else ("airline", "airline_icao")
    errors = load(f"error_by_{name}_2025")
    measures = {"brier_score": "Brier", "pr_auc": "PR-AUC", "ece": "ECE", "roc_auc": "ROC-AUC"}
    metric = st.selectbox("Métrica de comparação", list(measures), format_func=measures.get)
    plot(charts.segment_comparison(errors, code, metric))
    errors["modelo"] = errors.model_name.map(charts.MODELS)
    table(errors, {code: level, "modelo": "Modelo", "n_flights": "Voos", **measures,
                   "actual_positive_rate": "Fração observada"}, "segmentos")
with drift:
    data = load("drift_quarterly_2025").sort_values("quarter")
    st.write("O PSI compara a distribuição do risco com os quantis de 2024. "
             "A partir de 0,10, o alerta é moderado. A partir de 0,25, é crítico.")
    for col, (_, r) in zip(st.columns(4), data.iterrows()):
        with col:
            st.metric(f"PSI · {int(r.quarter)}º trimestre", number(r.psi, 4))
            badge(r.alert)
    data["period"] = data.quarter.map(lambda q: f"{q}º tri")
    plot(charts.series(data, "period", {"actual_rate": "Atrasos observados", "mean_pred_prob": "Risco médio previsto"}))
    table(data, {"period": "Trimestre", "n_flights": "Voos", "pr_auc": "PR-AUC", "roc_auc": "ROC-AUC",
                 "brier_score": "Brier", "ece": "ECE", "psi": "PSI", "alert": "Alerta"}, "drift")
    with st.expander("PSI das cinco variáveis numéricas de maior ganho no treino"):
        import pandas as pd

        st.dataframe(pd.DataFrame(summary["feature_psi"]), use_container_width=True)
with shap:
    data = load("shap_global_importance")
    groups = {"A": "Estrutura", "B": "Programação", "C": "Operação recente", "D": "Clima", "E": "Histórico"}
    group = st.selectbox("Bloco de variáveis", ["Todos", *groups], format_func=lambda x: groups.get(x, x))
    if group != "Todos":
        data = data[data.feature_group == group]
    st.subheader("Maiores contribuições médias absolutas")
    plot(charts.bars(data.nlargest(15, "mean_abs_shap"), "feature", "mean_abs_shap", False))
    st.caption(f"Amostra estratificada de {number(summary['shap']['sample_size'])} voos. "
               "SHAP explica o LightGBM bruto na escala log-odds. Importância não implica causalidade.")
    st.subheader("Como o modelo avaliou um voo?")
    cases = load("shap_local_examples").set_index("case")
    labels = {"TP": "Alerta correto", "TN": "Pontual sem alerta",
              "FP": "Alerta falso", "FN": "Atraso sem alerta"}
    case = st.radio("Exemplo de 2025", list(labels), format_func=labels.get, horizontal=True)
    r = cases.loc[case]
    st.write(f"**{r.origin_icao} → {r.dest_icao}** · {r.airline_icao} · "
             f"{r.scheduled_dep:%d/%m/%Y %H:%M} · {r.dep_wave}")
    metrics(("Risco calibrado", pct(r.pred_prob_calibrated)), ("Limiar congelado", pct(r.threshold)),
            ("Resultado", "Atraso >15 min" if r.target_delay_15 else "Até 15 min"))
    contributions = charts.local_contributions(r)
    plot(charts.bars(contributions, "feature", "shap", False, diverging=True))
    st.caption("Oito principais contribuições. Laranja eleva a pontuação bruta e verde a reduz. "
               "A soma parcial não corresponde à probabilidade calibrada.")
    table(contributions, {"feature": "Variável", "valor": "Valor no voo", "shap": "SHAP"}, "explicacao")
