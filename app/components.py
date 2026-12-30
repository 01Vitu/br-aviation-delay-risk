"""Componentes de apresentação do painel."""

import pandas as pd
import streamlit as st


def number(value, digits=0):
    if pd.isna(value):
        return "—"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def pct(value, digits=2):
    return number(value*100, digits)+"%" if pd.notna(value) else "—"


def theme():
    st.html("""
    <style>
    .block-container {max-width: 1440px; padding-top: 4rem; padding-bottom: 3rem}
    [data-testid="stMetric"] {border:1px solid #D9E5EB; border-top:3px solid #00796F;
        padding: .9rem 1rem; border-radius: .65rem; background: #FBFDFE;}
    [data-testid="stMetricValue"] {font-size:clamp(1.35rem,2.2vw,2rem); font-weight:650}
    h1,h2,h3 {letter-spacing:-.035em}
    .kicker {font-size:.78rem; font-weight:700; color:#00796F; letter-spacing:.12em;
             text-transform:uppercase; margin-top:.65rem}
    .brief {background:#EDF6F5; border-left:4px solid #00796F; padding:1rem 1.2rem;
            border-radius:0 .6rem .6rem 0; line-height:1.6; color:#193247}
    @media(max-width:700px){.block-container{padding:4rem 1rem 2rem}}
    </style>""")


def heading(section, title, subtitle):
    st.html(f'<div class="kicker">{section}</div>')
    st.title(title)
    st.write(subtitle)


def metrics(*items):
    for col, (label, value) in zip(st.columns(len(items)), items):
        col.metric(label, value)


def insight(title, body):
    from html import escape

    st.html(f'<div class="brief"><strong>{escape(title)}</strong><br>{escape(body)}</div>')


def badge(status):
    color = {"Estável": "green", "Moderado": "orange", "Crítico": "red"}.get(status, "blue")
    st.badge(status, color=color)


def plot(fig):
    st.plotly_chart(fig, use_container_width=True, theme=None,
                    config={"displaylogo": False, "responsive": True, "scrollZoom": False})


def table(df, labels, filename):
    display = df[list(labels)].rename(columns=labels)
    st.dataframe(display, hide_index=True, use_container_width=True)
    st.download_button("Baixar tabela CSV", display.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       file_name=filename+".csv", mime="text/csv", key="csv_"+filename)


def footer():
    st.divider()
    st.caption("Fontes • ANAC VRA e Aeródromos Públicos · Open-Meteo | 2022–2025 · Horário de Brasília")
    st.caption("Atraso na chegada acima de 15 ou 60 minutos entre voos com atraso válido. "
               "Cancelamentos usam o total de voos programados.")
