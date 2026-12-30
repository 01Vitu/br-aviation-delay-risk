import streamlit as st

from app import charts
from app.components import heading, insight, number, pct, plot, table
from app.data_loader import load

heading("02   /   Operação", "Efeito cascata e clima",
        "Explore associações com atrasos acima de 15 minutos. As diferenças observadas "
        "também refletem a composição de rotas, horários e companhias.")
tests = load("phase2_stats_summary")["tests"]
waves, weather, calendar = st.tabs(["Ondas de partida", "Clima nos hubs", "Calendário nacional"])
with waves:
    data = load("cascade_by_wave")
    period = st.selectbox("Período das ondas nacionais", ["2022–2025", *sorted(data.year.dropna().astype(int))])
    part = data[data.scope == "ALL"] if period == "2022–2025" else data[data.year == period]
    plot(charts.series(part, "wave", {"delay_15_rate": "Atraso >15 min", "delay_60_rate": "Atraso >60 min"}))
    st.subheader("Mudança em relação às 06–09h de cada hub • 2022–2025")
    fields = {"delta_delay_15_pp": "Taxa de atraso (p.p.)", "delta_median_delay_arr_min": "Mediana (min)"}
    field = st.radio("Diferença por onda", list(fields), format_func=fields.get, horizontal=True)
    hubs = load("cascade_top15_hubs")
    plot(charts.heatmap(hubs[hubs.grain == "wave"], field))
    st.caption("Laranja indica aumento. Verde indica redução frente à primeira onda do mesmo aeroporto.")
with weather:
    st.subheader("Condições na hora da partida prevista • 2022–2025")
    dimensions = {"Chuva": ("rain_bucket", "rain", "H3_rain", "chuva acima de 10 mm e tempo seco"),
                  "Rajadas": ("wind_gust_bucket", "gust", "H3_gust", "rajadas acima de 40 e abaixo de 25 km/h"),
                  "Risco de neblina": ("fog_risk_flag", "fog", "H3_fog", "diferença até 2 °C e acima de 2 °C")}
    choice = st.radio("Condição", list(dimensions), horizontal=True)
    overall, by_hub, test, label = dimensions[choice]
    sample = tests[test]
    lo, hi = sample["ci95_pp"]
    insight(f"{number(sample['delta_pp'], 2)} p.p. de diferença",
            f"Comparação entre {label}. IC de 95% de {number(lo, 2)} a {number(hi, 2)} p.p.")
    national = load("weather_impact_overall")
    plot(charts.bars(national[national.dimension == overall], "category", "delay_15_rate"))
    st.subheader("Variação por hub (p.p.)")
    st.caption("Por aeroporto, o contraste usa chuva positiva contra zero, rajada ≥40 contra <40 km/h "
               "ou risco de neblina contra condição normal. O risco usa temperatura menos ponto de orvalho estimado.")
    data = load("weather_impact_by_hub")
    plot(charts.bars(data[(data.dimension == by_hub) & data.exposed.eq(True)], "origin_icao",
                     "delta_delay_15_pp", False, diverging=True))
with calendar:
    frame = load("kpi_by_calendar_segment")
    labels = {"calendar_segment": "Tipo de dia", "iso_dow": "Dia da semana"}
    key = st.radio("Agrupamento", list(labels), format_func=labels.get, horizontal=True)
    # Razão das somas preserva o denominador de cada segmento.
    part = frame.groupby(key)[["valid_arr_flights", "delayed_15", "delayed_60"]].sum().reset_index()
    if key == "iso_dow":
        part[key] = part[key].map(dict(enumerate(["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"], 1)))
    for minutes in (15, 60):
        part[f"rate_{minutes}"] = part[f"delayed_{minutes}"]/part.valid_arr_flights.replace(0, float("nan"))
    plot(charts.bars(part, key, "rate_15"))
    table(part, {key: labels[key], "valid_arr_flights": "Chegadas válidas",
                 "rate_15": "Fração >15 min", "rate_60": "Fração >60 min"}, "calendario")
    holiday, regular = tests["H4_holiday_15"]["rates"]
    st.caption(f"Brasil, 2022–2025 • Feriados {pct(holiday)} e dias úteis comuns {pct(regular)}. "
               "Carnaval e Corpus Christi têm classificação própria.")
