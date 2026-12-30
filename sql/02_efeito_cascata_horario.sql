-- A referência é calculada sobre voos, sem tirar a média das taxas horárias.
CREATE TEMP VIEW timed AS
SELECT *, hour(scheduled_dep) AS dep_hour,
       CASE WHEN hour(scheduled_dep) < 6 THEN '00-05 Madrugada'
            WHEN hour(scheduled_dep) < 10 THEN '06-09 Primeira Onda'
            WHEN hour(scheduled_dep) < 14 THEN '10-13 Manhã/Almoço'
            WHEN hour(scheduled_dep) < 18 THEN '14-17 Tarde'
            WHEN hour(scheduled_dep) < 22 THEN '18-21 Noite/Pico'
            ELSE '22-23 Fechamento' END AS wave
FROM base WHERE scheduled_dep IS NOT NULL;

-- name: cascade_by_wave
CREATE TEMP TABLE cascade_by_wave AS
WITH grouped AS (
    SELECT year, wave, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM timed GROUP BY GROUPING SETS ((wave), (year, wave))
)
SELECT CASE WHEN year IS NULL THEN 'ALL' ELSE 'YEAR' END AS scope, year, wave, k.*
FROM grouped;

-- name: cascade_by_hour
CREATE TEMP TABLE cascade_by_hour AS
WITH grouped AS (
    SELECT dep_hour, wave, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM timed GROUP BY dep_hour, wave
), first_wave AS (
    SELECT delay_15_rate AS ref_rate FROM cascade_by_wave
    WHERE scope = 'ALL' AND wave = '06-09 Primeira Onda'
)
SELECT dep_hour, wave, k.*, 100 * (k.delay_15_rate - ref_rate) AS delta_delay_15_pp
FROM grouped LEFT JOIN first_wave ON true ORDER BY dep_hour;

-- name: cascade_top15_hubs
CREATE TEMP TABLE cascade_top15_hubs AS
WITH grouped AS (
    SELECT origin_icao, wave, dep_hour, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM timed JOIN dim_hubs_top15 h ON h.icao_code = origin_icao
    GROUP BY GROUPING SETS ((origin_icao, wave), (origin_icao, dep_hour))
), expanded AS (
    SELECT origin_icao, wave, dep_hour, k.* FROM grouped
)
SELECT *, CASE WHEN dep_hour IS NULL THEN 'wave' ELSE 'hour' END AS grain,
       100 * (delay_15_rate - max(delay_15_rate) FILTER (WHERE wave = '06-09 Primeira Onda')
           OVER (PARTITION BY origin_icao)) AS delta_delay_15_pp,
       median_delay_arr_min - max(median_delay_arr_min) FILTER (WHERE wave = '06-09 Primeira Onda')
           OVER (PARTITION BY origin_icao) AS delta_median_delay_arr_min
FROM expanded;

-- name: kpi_by_calendar_segment
CREATE TEMP TABLE kpi_by_calendar_segment AS
WITH grouped AS (
    SELECT iso_dow, is_weekend, is_national_holiday, is_holiday_eve, is_post_holiday,
           is_carnaval_window, is_corpus_christi, calendar_segment,
           metrics(arr, is_cancelled, outlier_arr) AS k
    FROM base LEFT JOIN dim_calendar c ON c.date = scheduled_dep::DATE
    GROUP BY iso_dow, is_weekend, is_national_holiday, is_holiday_eve, is_post_holiday,
             is_carnaval_window, is_corpus_christi, calendar_segment
)
SELECT * EXCLUDE (k), k.* FROM grouped;
