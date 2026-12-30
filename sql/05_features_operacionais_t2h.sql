-- Horários civis locais. O identificador inteiro só existe durante a construção.
CREATE TEMP TABLE ops AS
SELECT row_number() OVER () AS fid, flight_key, origin_icao, dest_icao, airline_icao,
       scheduled_dep, scheduled_arr, actual_dep, actual_arr,
       CASE WHEN NOT is_cancelled AND is_valid_delay_dep
                 AND delay_dep_min BETWEEN getvariable('lo') AND getvariable('hi')
            THEN delay_dep_min END AS dep,
       CASE WHEN NOT is_cancelled AND is_valid_delay_arr
                 AND delay_arr_min BETWEEN getvariable('lo') AND getvariable('hi')
            THEN delay_arr_min END AS arr,
       CASE WHEN hour(scheduled_dep) < 6 THEN '00-05 Madrugada'
            WHEN hour(scheduled_dep) < 10 THEN '06-09 Primeira Onda'
            WHEN hour(scheduled_dep) < 14 THEN '10-13 Manhã/Almoço'
            WHEN hour(scheduled_dep) < 18 THEN '14-17 Tarde'
            WHEN hour(scheduled_dep) < 22 THEN '18-21 Noite/Pico'
            WHEN scheduled_dep IS NOT NULL THEN '22-23 Fechamento' END AS dep_wave
FROM vra;

CREATE TEMP TABLE cohort AS
SELECT fid, origin_icao, dest_icao, airline_icao, dep_wave, scheduled_dep::DATE AS d,
       scheduled_dep - getvariable('cutoff_hours') * INTERVAL '1 hour' AS cutoff_ts
FROM ops WHERE arr IS NOT NULL AND scheduled_dep IS NOT NULL AND scheduled_arr IS NOT NULL
AND origin_icao IN (SELECT icao_code FROM dim_hubs_top15);

-- B. As duas pontas da malha programada participam, mesmo em voos cancelados.
CREATE TEMP TABLE schedule_counts AS
WITH timeline AS (
    SELECT fid, origin_icao AS airport, airline_icao, scheduled_dep AS ts, true AS outbound
    FROM ops WHERE scheduled_dep IS NOT NULL
    UNION ALL
    SELECT fid, dest_icao, airline_icao, scheduled_arr, false
    FROM ops WHERE scheduled_arr IS NOT NULL
), totals AS (
    SELECT fid, outbound, count(*) FILTER (WHERE outbound) OVER airport_window AS deps,
           count(*) FILTER (WHERE NOT outbound) OVER airport_window AS arrs,
           count(*) FILTER (WHERE outbound) OVER carrier_window AS carrier_deps
    FROM timeline
    WINDOW airport_window AS (PARTITION BY airport ORDER BY ts
               RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND INTERVAL '1 hour' FOLLOWING),
           carrier_window AS (PARTITION BY airport, airline_icao ORDER BY ts
               RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND INTERVAL '1 hour' FOLLOWING)
)
SELECT fid, max(deps) FILTER (WHERE outbound) - 1 AS origin_sched_deps_pm1h,
       max(arrs) FILTER (WHERE outbound) AS origin_arrs,
       max(carrier_deps) FILTER (WHERE outbound) - 1 AS origin_airline_sched_deps_pm1h,
       max(arrs) FILTER (WHERE NOT outbound) - 1 AS dest_sched_arrs_pm1h,
       max(deps) FILTER (WHERE NOT outbound) AS dest_deps
FROM totals GROUP BY fid;

-- C. A linha de consulta não contém um evento. Eventos no corte ficam de fora.
-- Usamos minutos em ponto fixo para que a soma não dependa da ordem dos pares.
CREATE TEMP TABLE recent AS
WITH timeline AS (
    SELECT NULL::BIGINT AS query_id, origin_icao AS airport, airline_icao, actual_dep AS ts,
           dep::DECIMAL(18,9) AS departure, NULL::DECIMAL(18,9) AS arrival
    FROM ops WHERE dep IS NOT NULL AND actual_dep IS NOT NULL
    UNION ALL
    SELECT NULL, dest_icao, airline_icao, actual_arr, NULL, arr::DECIMAL(18,9)
    FROM ops WHERE arr IS NOT NULL AND actual_arr IS NOT NULL
    UNION ALL
    SELECT fid, origin_icao, airline_icao, cutoff_ts, NULL, NULL FROM cohort
), measured AS (
    SELECT query_id AS fid,
           count(departure) OVER hub AS nd, count(arrival) OVER hub AS na,
           count(departure) OVER carrier AS nc,
           count(*) FILTER (WHERE departure > getvariable('t15')) OVER hub AS ld,
           count(*) FILTER (WHERE arrival > getvariable('t15')) OVER hub AS la,
           count(*) FILTER (WHERE departure > getvariable('t15')) OVER carrier AS lc,
           sum(departure) OVER hub AS sd, sum(arrival) OVER hub AS sa
    FROM timeline
    WINDOW hub AS (PARTITION BY airport ORDER BY ts RANGE BETWEEN
               INTERVAL '3 hours' PRECEDING AND INTERVAL '1 microsecond' PRECEDING),
           carrier AS (PARTITION BY airport, airline_icao ORDER BY ts RANGE BETWEEN
               INTERVAL '3 hours' PRECEDING AND INTERVAL '1 microsecond' PRECEDING)
    QUALIFY query_id IS NOT NULL
), self_events AS (
    -- Proteção adicional para horários incoerentes e voos circulares.
    SELECT fid, CASE WHEN actual_dep >= cutoff_ts - INTERVAL '3 hours' AND actual_dep < cutoff_ts
                     THEN dep::DECIMAL(18,9) END AS own_dep,
           CASE WHEN o.origin_icao = o.dest_icao AND actual_arr >= cutoff_ts - INTERVAL '3 hours'
                     AND actual_arr < cutoff_ts THEN arr::DECIMAL(18,9) END AS own_arr
    FROM ops o JOIN cohort USING (fid)
), adjusted AS (
    SELECT *, nd - (own_dep IS NOT NULL)::INT AS dn, na - (own_arr IS NOT NULL)::INT AS arr_n,
           nc - (own_dep IS NOT NULL)::INT AS cn,
           coalesce((own_dep > getvariable('t15'))::INT, 0) AS dl,
           coalesce((own_arr > getvariable('t15'))::INT, 0) AS al
    FROM measured JOIN self_events USING (fid)
)
SELECT fid, dn AS origin_recent_dep_count_5h_2h,
       (ld-dl)/nullif(dn,0) AS origin_recent_dep_delay15_rate_5h_2h,
       (sd-coalesce(own_dep,0))/nullif(dn,0) AS origin_recent_dep_delay_mean_5h_2h,
       arr_n AS origin_recent_arr_count_5h_2h,
       (la-al)/nullif(arr_n,0) AS origin_recent_arr_delay15_rate_5h_2h,
       (sa-coalesce(own_arr,0))/nullif(arr_n,0) AS origin_recent_arr_delay_mean_5h_2h,
       cn AS origin_airline_recent_dep_count_5h_2h,
       (lc-dl)/nullif(cn,0) AS origin_airline_recent_dep_delay15_rate_5h_2h
FROM adjusted;

-- E. Um marcador de peso zero assegura consulta inclusive em dias sem chegadas.
-- O histórico usa a malha nacional, limitado às chegadas já realizadas.
CREATE TEMP TABLE priors AS
WITH events AS (
    SELECT actual_arr::DATE AS d, origin_icao, dest_icao, airline_icao, dep_wave, arr
    FROM ops WHERE arr IS NOT NULL AND actual_arr IS NOT NULL
        AND actual_arr >= make_date(getvariable('start_year'), 1, 1)
        -- Uma chegada inconsistente anterior a D−1 não pode formar o próprio histórico.
        AND (scheduled_dep IS NULL OR actual_arr::DATE >= scheduled_dep::DATE - 1)
    UNION ALL
    SELECT d, origin_icao, dest_icao, airline_icao, dep_wave, NULL FROM cohort
), daily AS (
    SELECT d, grouping_id(origin_icao, dest_icao, airline_icao, dep_wave) AS level_id,
           origin_icao, dest_icao, airline_icao, dep_wave,
           count(arr) AS n, count(*) FILTER (WHERE arr > getvariable('t15')) AS n15,
           count(*) FILTER (WHERE arr > getvariable('t60')) AS n60
    FROM events GROUP BY GROUPING SETS (
        (d), (d, origin_icao), (d, origin_icao, dep_wave), (d, origin_icao, dest_icao),
        (d, airline_icao), (d, origin_icao, airline_icao))
)
SELECT *, coalesce(sum(n) OVER w30,0)::BIGINT AS c30,
       coalesce(sum(n15) OVER w30,0)::BIGINT AS a30,
       coalesce(sum(n) OVER w90,0)::BIGINT AS c90,
       coalesce(sum(n15) OVER w90,0)::BIGINT AS a90,
       coalesce(sum(n60) OVER w90,0)::BIGINT AS b90
FROM daily
WINDOW w30 AS (PARTITION BY level_id, origin_icao, dest_icao, airline_icao, dep_wave
               ORDER BY d RANGE BETWEEN INTERVAL '31 days' PRECEDING AND INTERVAL '2 days' PRECEDING),
       w90 AS (PARTITION BY level_id, origin_icao, dest_icao, airline_icao, dep_wave
               ORDER BY d RANGE BETWEEN INTERVAL '91 days' PRECEDING AND INTERVAL '2 days' PRECEDING);

CREATE TEMP MACRO smooth_rate(events_n, sample_n, past_rate) AS
    ((events_n + getvariable('smoothing') * past_rate) / (sample_n + getvariable('smoothing')));

-- Bits de grouping_id na ordem origem, destino, companhia, onda.
CREATE TEMP TABLE history AS
WITH g AS (
    SELECT d, a90/nullif(c90,0) AS global_past90d_delay15_rate,
           b90/nullif(c90,0) AS global_past90d_delay60_rate FROM priors WHERE level_id = 15
)
SELECT q.fid, global_past90d_delay15_rate, global_past90d_delay60_rate,
       smooth_rate(o.a30,o.c30,global_past90d_delay15_rate) AS prior_origin_30d_delay15_rate,
       smooth_rate(o.a90,o.c90,global_past90d_delay15_rate) AS prior_origin_90d_delay15_rate,
       smooth_rate(w.a90,w.c90,global_past90d_delay15_rate) AS prior_origin_wave_90d_delay15_rate,
       smooth_rate(r.a90,r.c90,global_past90d_delay15_rate) AS prior_route_90d_delay15_rate,
       r.c90 AS prior_route_90d_count,
       smooth_rate(a.a30,a.c30,global_past90d_delay15_rate) AS prior_airline_30d_delay15_rate,
       smooth_rate(a.a90,a.c90,global_past90d_delay15_rate) AS prior_airline_90d_delay15_rate,
       smooth_rate(ao.a90,ao.c90,global_past90d_delay15_rate) AS prior_airline_origin_90d_delay15_rate,
       smooth_rate(w.b90,w.c90,global_past90d_delay60_rate) AS prior_origin_wave_90d_delay60_rate
FROM cohort q JOIN g ON g.d=q.d
JOIN priors o ON o.level_id=7 AND o.d=q.d AND o.origin_icao=q.origin_icao
JOIN priors w ON w.level_id=6 AND w.d=q.d AND w.origin_icao=q.origin_icao AND w.dep_wave=q.dep_wave
JOIN priors r ON r.level_id=3 AND r.d=q.d AND r.origin_icao=q.origin_icao
    AND r.dest_icao IS NOT DISTINCT FROM q.dest_icao
JOIN priors a ON a.level_id=13 AND a.d=q.d AND a.airline_icao IS NOT DISTINCT FROM q.airline_icao
JOIN priors ao ON ao.level_id=5 AND ao.d=q.d AND ao.origin_icao=q.origin_icao
    AND ao.airline_icao IS NOT DISTINCT FROM q.airline_icao;

DROP TABLE priors;

-- D. Magnus da Fase 2. H é a última observação local estritamente anterior
-- ao corte. As três horas precedentes devem estar completas.
CREATE TEMP TABLE meteo AS
WITH humidity AS (
    SELECT *, CASE WHEN relative_humidity_2m BETWEEN 0.000001 AND 100
        THEN ln(relative_humidity_2m / 100) + 17.62 * temperature_2m / (243.12 + temperature_2m)
        END AS gamma_rh
    FROM weather_hourly WHERE icao_code IN (SELECT icao_code FROM dim_hubs_top15)
)
SELECT *, temperature_2m - 243.12 * gamma_rh / (17.62 - gamma_rh) AS dew_point_spread,
       CASE WHEN count(precipitation) OVER wet = 3 THEN sum(precipitation) OVER wet END AS rain3
FROM humidity
WINDOW wet AS (PARTITION BY icao_code ORDER BY weather_timestamp
               RANGE BETWEEN INTERVAL '3 hours' PRECEDING AND INTERVAL '1 hour' PRECEDING);

CREATE TEMP TABLE climate AS
SELECT q.fid, m.temperature_2m AS orig_temperature_2m, m.precipitation AS orig_precipitation,
       m.wind_speed_10m AS orig_wind_speed_10m, m.wind_gusts_10m AS orig_wind_gusts_10m,
       m.cloud_cover AS orig_cloud_cover,
       NULL::DOUBLE AS orig_pressure_msl, NULL::INTEGER AS orig_weather_code,
       m.dew_point_spread AS orig_dew_point_spread,
       (m.precipitation >= 0.1)::TINYINT AS orig_is_rain,
       (m.precipitation > 10)::TINYINT AS orig_is_heavy_rain,
       (m.wind_gusts_10m > 40)::TINYINT AS orig_is_strong_gust,
       (m.dew_point_spread <= 2)::TINYINT AS orig_is_fog_risk,
       CASE WHEN m.dew_point_spread <= 2 AND
            hour(q.cutoff_ts + getvariable('cutoff_hours') * INTERVAL '1 hour') BETWEEN 4 AND 9
            THEN 1 ELSE 0 END::TINYINT AS orig_fog_morning_interaction,
       m.rain3 AS orig_precip_prev_3h_sum,
       (z.weather_timestamp IS NOT NULL)::TINYINT AS dest_has_weather,
       z.precipitation AS dest_precipitation, z.wind_gusts_10m AS dest_wind_gusts_10m,
       z.dew_point_spread AS dest_dew_point_spread,
       (z.precipitation > 10)::TINYINT AS dest_is_heavy_rain,
       (z.wind_gusts_10m > 40)::TINYINT AS dest_is_strong_gust
FROM cohort q
ASOF LEFT JOIN meteo m ON q.origin_icao=m.icao_code AND q.cutoff_ts > m.weather_timestamp
ASOF LEFT JOIN meteo z ON q.dest_icao=z.icao_code AND q.cutoff_ts > z.weather_timestamp;

DROP TABLE meteo;

-- A. Apenas os metadados, os dois alvos e os cinco blocos autorizados saem da sessão.
CREATE TEMP TABLE model_matrix AS
WITH details AS (
    SELECT o.*, epoch(scheduled_arr-scheduled_dep)/60 AS minutes_planned,
           coalesce((o.origin_icao=o.dest_icao AND
               abs(epoch(scheduled_arr-scheduled_dep)) <= 3600)::INT,0) AS same_airport,
           2*pi()*hour(scheduled_dep)/24 AS hr_angle,
           2*pi()*(dayofyear(scheduled_dep)-1) /
              dayofyear(make_date(year(scheduled_dep),12,31)) AS day_angle
    FROM ops o JOIN (SELECT fid FROM cohort) q USING (fid)
)
SELECT f.flight_key, year(f.scheduled_dep)::INT AS year, month(f.scheduled_dep)::INT AS month,
       quarter(f.scheduled_dep)::INT AS quarter, f.scheduled_dep,
       (f.arr > getvariable('t15'))::TINYINT AS target_delay_15,
       (f.arr > getvariable('t60'))::TINYINT AS target_delay_60,
       f.origin_icao, f.dest_icao, f.airline_icao, f.dep_wave, c.calendar_segment,
       (h.icao_code IS NOT NULL)::TINYINT AS dest_is_top15_hub,
       CASE WHEN minutes_planned > 0 AND minutes_planned <= 720
            THEN minutes_planned END AS scheduled_flight_duration_min,
       hour(f.scheduled_dep) AS dep_hour, hour(f.scheduled_arr) AS arr_hour, c.iso_dow,
       c.is_weekend::TINYINT AS is_weekend, c.is_national_holiday::TINYINT AS is_national_holiday,
       c.is_holiday_eve::TINYINT AS is_holiday_eve, c.is_post_holiday::TINYINT AS is_post_holiday,
       c.is_carnaval_window::TINYINT AS is_carnaval_window, c.is_corpus_christi::TINYINT AS is_corpus_christi,
       sin(hr_angle) AS dep_hour_sin, cos(hr_angle) AS dep_hour_cos,
       sin(day_angle) AS day_of_year_sin, cos(day_angle) AS day_of_year_cos,
       sin(2*pi()*(c.iso_dow-1)/7) AS iso_dow_sin, cos(2*pi()*(c.iso_dow-1)/7) AS iso_dow_cos,
       b.origin_sched_deps_pm1h, b.origin_arrs-same_airport AS origin_sched_arrs_pm1h,
       b.origin_sched_deps_pm1h+b.origin_arrs-same_airport AS origin_sched_total_pm1h,
       b.origin_airline_sched_deps_pm1h, b.dest_sched_arrs_pm1h,
       b.dest_deps-same_airport AS dest_sched_deps_pm1h,
       r.* EXCLUDE (fid), w.* EXCLUDE (fid), p.* EXCLUDE (fid)
FROM details f JOIN schedule_counts b USING (fid)
JOIN recent r USING (fid) JOIN climate w USING (fid) JOIN history p USING (fid)
LEFT JOIN dim_calendar c ON c.date=f.scheduled_dep::DATE
LEFT JOIN dim_hubs_top15 h ON h.icao_code=f.dest_icao;
