# Auditoria da matriz T−2h

Verificações atendidas.

## Funil de voos

VRA 3048793 → Top 15 2272069 → sem cancelamento 2222456 → chegada válida 2221850 → horários completos 2221850 → partições 2221850.

| Partição | Linhas | Início | Fim | >15 min | >60 min | Duração inválida |
|---|---:|---|---|---:|---:|---:|
| train | 1079443 | 2022-01-01 00:05:00 | 2023-12-31 23:55:00 | 16.238% | 2.576% | 0 |
| val | 555798 | 2024-01-01 00:30:00 | 2024-12-31 23:55:00 | 16.509% | 3.045% | 0 |
| test | 586609 | 2025-01-01 00:20:00 | 2025-12-31 23:55:00 | 14.509% | 2.667% | 0 |

## Integridade

- duplicate_keys — 0
- temporal_overlaps — 0
- forbidden_columns — 0
- nonfinite_rows — 0
- source_mismatches — 0
- count_difference — 0

## Valores ausentes

Última hora histórica estritamente anterior ao corte na origem e no destino. A aproximação não comprova disponibilidade em tempo real. A fonte não registra a publicação. Magnus usa 17,62 e 243,12 °C. Pressão ao nível do mar e código meteorológico não constam da fonte e permanecem nulos.

Os dias 1 e 2 de janeiro de 2022 não têm histórico elegível até D−2. Sem eventos recentes, as contagens são zero e as médias e taxas ficam nulas. Durações previstas fora de (0, 720] minutos são nulas. Destinos fora dos hubs não têm observações climáticas. No início da série podem faltar horas anteriores ao corte e o acumulado exige três observações completas.

| Feature | Treino | Validação | Teste |
|---|---:|---:|---:|
| origin_icao | 0.0000% | 0.0000% | 0.0000% |
| dest_icao | 0.0000% | 0.0000% | 0.0000% |
| airline_icao | 0.0000% | 0.0000% | 0.0000% |
| dep_wave | 0.0000% | 0.0000% | 0.0000% |
| calendar_segment | 0.0000% | 0.0000% | 0.0000% |
| dest_is_top15_hub | 0.0000% | 0.0000% | 0.0000% |
| scheduled_flight_duration_min | 0.0000% | 0.0000% | 0.0000% |
| dep_hour | 0.0000% | 0.0000% | 0.0000% |
| arr_hour | 0.0000% | 0.0000% | 0.0000% |
| iso_dow | 0.0000% | 0.0000% | 0.0000% |
| is_weekend | 0.0000% | 0.0000% | 0.0000% |
| is_national_holiday | 0.0000% | 0.0000% | 0.0000% |
| is_holiday_eve | 0.0000% | 0.0000% | 0.0000% |
| is_post_holiday | 0.0000% | 0.0000% | 0.0000% |
| is_carnaval_window | 0.0000% | 0.0000% | 0.0000% |
| is_corpus_christi | 0.0000% | 0.0000% | 0.0000% |
| dep_hour_sin | 0.0000% | 0.0000% | 0.0000% |
| dep_hour_cos | 0.0000% | 0.0000% | 0.0000% |
| day_of_year_sin | 0.0000% | 0.0000% | 0.0000% |
| day_of_year_cos | 0.0000% | 0.0000% | 0.0000% |
| iso_dow_sin | 0.0000% | 0.0000% | 0.0000% |
| iso_dow_cos | 0.0000% | 0.0000% | 0.0000% |
| origin_sched_deps_pm1h | 0.0000% | 0.0000% | 0.0000% |
| origin_sched_arrs_pm1h | 0.0000% | 0.0000% | 0.0000% |
| origin_sched_total_pm1h | 0.0000% | 0.0000% | 0.0000% |
| origin_airline_sched_deps_pm1h | 0.0000% | 0.0000% | 0.0000% |
| dest_sched_arrs_pm1h | 0.0000% | 0.0000% | 0.0000% |
| dest_sched_deps_pm1h | 0.0000% | 0.0000% | 0.0000% |
| origin_recent_dep_count_5h_2h | 0.0000% | 0.0000% | 0.0000% |
| origin_recent_dep_delay15_rate_5h_2h | 8.6018% | 7.1398% | 7.6189% |
| origin_recent_dep_delay_mean_5h_2h | 8.6018% | 7.1398% | 7.6189% |
| origin_recent_arr_count_5h_2h | 0.0000% | 0.0000% | 0.0000% |
| origin_recent_arr_delay15_rate_5h_2h | 8.1465% | 7.0740% | 7.4010% |
| origin_recent_arr_delay_mean_5h_2h | 8.1465% | 7.0740% | 7.4010% |
| origin_airline_recent_dep_count_5h_2h | 0.0000% | 0.0000% | 0.0000% |
| origin_airline_recent_dep_delay15_rate_5h_2h | 15.4095% | 14.3311% | 15.4295% |
| orig_temperature_2m | 0.0003% | 0.0000% | 0.0000% |
| orig_precipitation | 0.0003% | 0.0000% | 0.0000% |
| orig_wind_speed_10m | 0.0003% | 0.0000% | 0.0000% |
| orig_wind_gusts_10m | 0.0003% | 0.0000% | 0.0000% |
| orig_cloud_cover | 0.0003% | 0.0000% | 0.0000% |
| orig_pressure_msl | 100.0000% | 100.0000% | 100.0000% |
| orig_weather_code | 100.0000% | 100.0000% | 100.0000% |
| orig_dew_point_spread | 0.0003% | 0.0000% | 0.0000% |
| orig_is_rain | 0.0003% | 0.0000% | 0.0000% |
| orig_is_heavy_rain | 0.0003% | 0.0000% | 0.0000% |
| orig_is_strong_gust | 0.0003% | 0.0000% | 0.0000% |
| orig_is_fog_risk | 0.0003% | 0.0000% | 0.0000% |
| orig_fog_morning_interaction | 0.0000% | 0.0000% | 0.0000% |
| orig_precip_prev_3h_sum | 0.0019% | 0.0000% | 0.0000% |
| dest_has_weather | 0.0000% | 0.0000% | 0.0000% |
| dest_precipitation | 30.1066% | 31.6977% | 28.5920% |
| dest_wind_gusts_10m | 30.1066% | 31.6977% | 28.5920% |
| dest_dew_point_spread | 30.1066% | 31.6977% | 28.5920% |
| dest_is_heavy_rain | 30.1066% | 31.6977% | 28.5920% |
| dest_is_strong_gust | 30.1066% | 31.6977% | 28.5920% |
| global_past90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| global_past90d_delay60_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_origin_30d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_origin_90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_origin_wave_90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_route_90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_route_90d_count | 0.0000% | 0.0000% | 0.0000% |
| prior_airline_30d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_airline_90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_airline_origin_90d_delay15_rate | 0.2313% | 0.0000% | 0.0000% |
| prior_origin_wave_90d_delay60_rate | 0.2313% | 0.0000% | 0.0000% |
