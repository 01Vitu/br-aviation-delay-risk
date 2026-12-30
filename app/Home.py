"""Ponto de entrada do painel, inclusive para o Streamlit Community Cloud."""

import sys
from pathlib import Path

import streamlit as st

project = str(Path(__file__).resolve().parents[1])
if project not in sys.path:
    sys.path.insert(0, project)

from app import charts
from app.catalog import VERSION
from app.components import badge, footer, heading, insight, metrics, number, pct, plot, theme
from app.data_loader import load, verify


def overview():
    heading("Brasil   /   2022–2025", "Pontualidade aérea",
            "Da malha doméstica ao risco de atraso duas horas antes da partida.")
    national = load("kpi_overview").query("scope == 'ALL'").iloc[0]
    metrics(("Voos programados", number(national.total_flights)),
            ("Chegadas até 15 min", pct(national.otp_15_rate)),
            ("Atraso acima de 60 min", pct(national.delay_60_rate)),
            ("Cancelamentos", pct(national.cancel_rate)))
    left, right = st.columns([1.55, 1])
    tests = load("phase2_stats_summary")["tests"]
    model = load("model_metrics")
    policy = model["cost_policy"]["lightgbm_calibrated"]
    with left:
        st.subheader("Atraso por hora de partida")
        fig = charts.series(load("cascade_by_hour"), "dep_hour", {"delay_15_rate": "Atraso >15 min"})
        fig.update_xaxes(dtick=2, ticksuffix="h")
        plot(fig)
        a, b = tests["H1_rate"]["rates"]
        insight("Atrasos foram mais frequentes à noite do que na primeira onda",
                f"Entre 18h e 21h, {pct(a)} das chegadas atrasaram mais de 15 minutos, "
                f"contra {pct(b)} na primeira onda, das 06h às 09h.")
    with right:
        st.subheader("Alertas preventivos")
        with st.container(border=True):
            badge("Teste de 2025 • 15 hubs")
            st.markdown(f"## {number(policy['savings_vs_baseline_pct'], 2)}% de economia simulada")
            st.write(f"Com limiar de {pct(policy['threshold'], 0)}, a política alertou "
                     f"{pct(policy['alert_rate'])} dos voos e identificou "
                     f"{pct(policy['recall'])} dos atrasos acima de 15 minutos.")
            st.caption("Comparação com a regra histórica por origem e onda. A economia depende "
                       "dos custos e da efetividade assumidos.")
            st.page_link(pages[3], label="Explorar os cenários", icon=":material/tune:")
    st.subheader("Explore os resultados")
    descriptions = ["Compare companhias e investigue rotas com atrasos extremos.",
                    "Encontre diferenças por horário, calendário e condição meteorológica.",
                    "Consulte cenários históricos e varie o custo da decisão.",
                    "Examine calibração, estabilidade e explicações de voos individuais."]
    for i, col in enumerate(st.columns(2)):
        for j in (i, i+2):
            with col.container(border=True):
                st.page_link(pages[j+1])
                st.caption(descriptions[j])
    with st.expander("Cobertura e qualidade dos dados"):
        quality, audit = load("data_quality_report"), load("phase3_feature_audit")
        metrics(("Meses VRA", number(quality["file_count"])),
                ("Duplicatas finais", number(quality["duplicates_final"])),
                ("Clima pareado na análise", pct(quality["weather"]["join"]["coverage"])),
                ("Voos na modelagem", number(audit["funnel"]["eligible"])))
        st.write(audit["weather_policy"])


st.set_page_config(page_title="Pontualidade aérea | Brasil", page_icon="✈️", layout="wide")
theme()
pages = [
    st.Page(overview, title="Resumo executivo", icon=":material/home:", default=True),
    st.Page("pages/1_Panorama_Nacional.py", title="Panorama nacional", icon=":material/public:"),
    st.Page("pages/2_Efeito_Cascata_e_Clima.py", title="Efeito cascata e clima", icon=":material/thunderstorm:"),
    st.Page("pages/3_Simulador_Risco_e_Custo.py", title="Simulador de risco e custo", icon=":material/tune:"),
    st.Page("pages/4_Auditoria_e_SHAP.py", title="Auditoria e SHAP", icon=":material/analytics:"),
]
current = st.navigation({"Malha doméstica": pages[:3], "Risco nos hubs": pages[3:]})
try:
    info = verify()
except (OSError, ValueError, KeyError, TypeError) as error:
    st.error(f"Pacote de dados indisponível. {error}")
    st.code("python -m src.export_app_bundle")
    st.stop()
with st.sidebar:
    st.divider()
    st.caption(f"BRASIL   /   VERSÃO {VERSION}")
    if info:
        st.caption(f"Pacote de {number(info['total_mb'], 2)} MB · {info['created_utc'][:10]}")
    else:
        st.warning("Modo local com agregados pré-computados")
current.run()
footer()
