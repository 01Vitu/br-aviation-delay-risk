-- A Fase 1 contém temperatura e umidade relativa. Magnus estima o ponto de orvalho em °C.
CREATE TEMP VIEW weather_flights AS
WITH humidity AS (
    SELECT *, CASE WHEN relative_humidity_2m BETWEEN 0.000001 AND 100
        THEN ln(relative_humidity_2m / 100) + 17.62 * temperature_2m / (243.12 + temperature_2m)
        END AS gamma_rh
    FROM weather_hourly
), dew AS (
    SELECT *, 243.12 * gamma_rh / (17.62 - gamma_rh) AS dew_point_2m FROM humidity
), paired AS (
    SELECT b.origin_icao, b.arr, b.is_cancelled, b.outlier_arr,
           w.weather_timestamp IS NOT NULL AS matched, w.precipitation, w.wind_gusts_10m,
           w.temperature_2m - w.dew_point_2m AS dew_point_spread
    FROM base b JOIN dim_hubs_top15 h ON h.icao_code = b.origin_icao
    LEFT JOIN dew w ON w.icao_code = b.origin_icao
        AND w.weather_timestamp = date_trunc('hour', b.scheduled_dep)
)
SELECT *, dew_point_spread <= 2 AS fog_risk_flag,
       CASE WHEN precipitation = 0 THEN 'Sem chuva'
            WHEN precipitation > 0 AND precipitation <= 2 THEN 'Fraca (0.1–2 mm)'
            WHEN precipitation > 2 AND precipitation <= 10 THEN 'Moderada (2–10 mm)'
            WHEN precipitation > 10 THEN 'Forte (>10 mm)' ELSE 'Sem registro' END AS rain_bucket,
       CASE WHEN wind_gusts_10m < 25 THEN '<25 km/h'
            WHEN wind_gusts_10m < 40 THEN '25–40 km/h'
            WHEN wind_gusts_10m <= 55 THEN '40–55 km/h'
            WHEN wind_gusts_10m > 55 THEN '>55 km/h' ELSE 'Sem registro' END AS wind_gust_bucket,
       CASE WHEN precipitation IS NULL OR wind_gusts_10m IS NULL OR dew_point_spread IS NULL
            THEN 'Sem registro' ELSE 'Com registro' END AS weather_condition_flag
FROM paired;

-- name: weather_join_audit
CREATE TEMP TABLE weather_join_audit AS
WITH audit AS (
    SELECT metrics(arr, is_cancelled, outlier_arr) AS k,
           count(*) FILTER (WHERE matched) AS matched_flights,
           count(*) FILTER (WHERE NOT matched) AS unmatched_flights,
           count(*) FILTER (WHERE weather_condition_flag = 'Sem registro') AS missing_weather,
           avg(matched::INT) AS coverage
    FROM weather_flights
)
SELECT * EXCLUDE (k), k.* FROM audit;

-- Um voo contribui uma vez por dimensão. As faixas de cada dimensão são exclusivas.
CREATE TEMP MACRO fog_label(flag) AS
    CASE WHEN flag THEN 'Risco' WHEN NOT flag THEN 'Normal' ELSE 'Sem registro' END;

-- name: weather_impact_overall
CREATE TEMP TABLE weather_impact_overall AS
WITH grouped AS (
    SELECT CASE WHEN grouping(rain_bucket) = 0 THEN 'rain_bucket'
                WHEN grouping(wind_gust_bucket) = 0 THEN 'wind_gust_bucket'
                ELSE 'fog_risk_flag' END AS dimension,
           coalesce(rain_bucket, wind_gust_bucket, fog_label(fog_risk_flag)) AS category,
           metrics(arr, is_cancelled, outlier_arr) AS k
    FROM weather_flights
    GROUP BY GROUPING SETS ((rain_bucket), (wind_gust_bucket), (fog_risk_flag))
), compared AS (
    SELECT dimension, category, k.*,
           max(k.delay_15_rate) FILTER (WHERE category IN ('Sem chuva','<25 km/h','Normal'))
               OVER (PARTITION BY dimension) AS baseline_rate
    FROM grouped
)
SELECT *, delay_15_rate / nullif(baseline_rate, 0) AS risk_ratio,
       100 * (delay_15_rate - baseline_rate) AS delta_delay_15_pp FROM compared;

-- name: weather_impact_by_hub
CREATE TEMP TABLE weather_impact_by_hub AS
WITH flags AS (
    SELECT *, precipitation > 0 AS wet, wind_gusts_10m >= 40 AS gust
    FROM weather_flights
), grouped AS (
    SELECT origin_icao, CASE WHEN grouping(wet) = 0 THEN 'rain'
                             WHEN grouping(gust) = 0 THEN 'gust'
                             ELSE 'fog' END AS dimension,
           coalesce(wet, gust, fog_risk_flag) AS exposed,
           metrics(arr, is_cancelled, outlier_arr) AS k
    FROM flags GROUP BY GROUPING SETS ((origin_icao, wet), (origin_icao, gust),
                                        (origin_icao, fog_risk_flag))
), compared AS (
    SELECT origin_icao, dimension, exposed, k.*,
           max(k.delay_15_rate) FILTER (WHERE NOT exposed)
               OVER (PARTITION BY origin_icao, dimension) AS baseline_rate
    FROM grouped
)
SELECT *, 100 * (delay_15_rate - baseline_rate) AS delta_delay_15_pp FROM compared;
