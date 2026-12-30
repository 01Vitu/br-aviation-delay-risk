import streamlit as st

from app import charts
from app.components import heading, metrics, number, pct, plot, table
from app.data_loader import load

heading("01   /   Malha doméstica", "Panorama nacional",
        "Acompanhe a pontualidade mensal e compare os perfis das operações regulares de passageiros.")
overview = load("kpi_overview")
period = st.radio("Período da série nacional", ["2022–2025", *sorted(overview.year.dropna().astype(int))],
                  horizontal=True)
months = load("kpi_monthly")
if period == "2022–2025":
    row = overview[overview.scope == "ALL"].iloc[0]
else:
    row = overview[overview.year == period].iloc[0]
    months = months[months.year == period]
metrics(("Voos", number(row.total_flights)), ("Atraso >15 min", pct(row.delay_15_rate)),
        ("Atraso >60 min", pct(row.delay_60_rate)), ("Cancelamentos", pct(row.cancel_rate)))
fig = charts.series(months, "year_month", {"delay_15_rate": "Atraso >15 min",
                                         "delay_60_rate": "Atraso >60 min", "cancel_rate": "Cancelamento"})
fig.update_xaxes(type="date", tickformat="%m/%Y")
plot(fig)
st.divider()
st.subheader("Comparações no período completo de 2022 a 2025")
st.caption("O filtro de ano se aplica apenas à série nacional. Os rankings e as rotas agregam os quatro anos.")
company, hub, routes = st.tabs(["Companhias", "Aeroportos", "Rotas"])
fields = {"delay_15_rate": "Atraso >15 min", "delay_60_rate": "Atraso >60 min", "cancel_rate": "Cancelamentos"}
volume = {"total_flights": "Voos", "valid_arr_flights": "Chegadas válidas"}
for tab, dataset, key, name in ((company, "kpi_by_airline", "airline_icao", "Companhia"),
                                 (hub, "kpi_by_origin", "origin_icao", "Origem")):
    with tab:
        data = load(dataset)
        a, b = st.columns(2)
        field = a.selectbox("Indicador", list(fields), format_func=fields.get, key=key)
        extras = {}
        if key == "airline_icao":
            minimum = b.number_input("Mínimo de chegadas válidas", min_value=1, value=10000)
            data = data[data.valid_arr_flights >= minimum]
        else:
            hubs_only = b.checkbox("Somente os 15 hubs de treino", value=True)
            if hubs_only:
                data = data[data.is_top15_hub]
            extras = {"municipality": "Município", "uf": "Estado"}
        if data.empty:
            st.info("Nenhum grupo atende a esse volume mínimo.")
        else:
            if len(data) > 20:
                st.caption("O gráfico mostra os 20 maiores volumes. A tabela inclui todo o recorte.")
            plot(charts.bars(data.nlargest(20, "total_flights"), key, field))
            table(data.sort_values(field), {key: name, **extras, **volume, **fields}, dataset)
with routes:
    data = load("routes_chronic_vs_unstable")
    st.write("A mediana mostra o atraso típico. O P90 indica o limite abaixo do qual ficam "
             "90% das chegadas. As linhas pontilhadas separam os perfis pelas medianas nacionais das rotas.")
    col1, col2 = st.columns(2)
    origin = col1.selectbox("Origem da rota", ["Todas", *sorted(data.origin_icao.dropna().unique())])
    minimum = col2.number_input("Mínimo de chegadas por rota", min_value=200, value=200, step=100)
    if origin != "Todas":
        data = data[data.origin_icao == origin]
    data = data[data.valid_arr_flights >= minimum]
    if data.empty:
        st.info("Nenhuma rota elegível nesse recorte.")
    else:
        plot(charts.routes(data))
        table(data.sort_values("p90_delay_arr_min", ascending=False),
              {"origin_icao": "Origem", "dest_icao": "Destino", "quadrant": "Perfil", **volume,
               "median_delay_arr_min": "Mediana (min)", "p90_delay_arr_min": "P90 (min)", **fields}, "rotas")
st.caption("Na tabela e no CSV, taxas são frações entre 0 e 1.")
