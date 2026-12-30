-- Horários locais. Nulos de chegada e extremos físicos têm tratamentos distintos.
CREATE TEMP VIEW base AS
SELECT year, month, scheduled_dep, airline_icao, origin_icao, dest_icao, flight_key,
       is_cancelled,
       CASE WHEN NOT is_cancelled AND is_valid_delay_arr THEN delay_arr_min_clean END AS arr,
       NOT is_cancelled AND delay_arr_min IS NOT NULL AND NOT is_valid_delay_arr AS outlier_arr
FROM vra;

-- A taxa de extremos usa apenas chegadas com atraso mensurável.
CREATE TEMP MACRO metrics(x, cancelled, extreme) AS struct_pack(
    total_flights := count(*),
    valid_arr_flights := count(x),
    cancelled_flights := count(*) FILTER (WHERE cancelled),
    invalid_delay_arr_count := count(*) FILTER (WHERE extreme),
    outlier_delay_rate := count(*) FILTER (WHERE extreme) /
        nullif(count(x) + count(*) FILTER (WHERE extreme), 0),
    cancel_rate := avg(cancelled::INT),
    delayed_15 := count(*) FILTER (WHERE x > 15),
    delayed_60 := count(*) FILTER (WHERE x > 60),
    otp_15_rate := avg((x <= 15)::INT),
    otp_60_rate := avg((x <= 60)::INT),
    delay_15_rate := avg((x > 15)::INT),
    delay_60_rate := avg((x > 60)::INT),
    median_delay_arr_min := median(x),
    p90_delay_arr_min := quantile_cont(x, 0.90),
    mean_delay_arr_min := avg(x)
);

-- name: kpi_overview
CREATE TEMP TABLE kpi_overview AS
WITH grouped AS (
    SELECT CASE WHEN grouping(year) = 1 THEN 'ALL' ELSE 'YEAR' END AS scope,
           year, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM base GROUP BY GROUPING SETS ((), (year))
)
SELECT scope, year, k.* FROM grouped;

-- name: kpi_monthly
CREATE TEMP TABLE kpi_monthly AS
WITH grouped AS (
    SELECT year, month, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM base GROUP BY year, month
)
SELECT year, month, strftime(make_date(year, month, 1), '%Y-%m') AS year_month, k.*
FROM grouped ORDER BY year, month;

-- name: kpi_by_airline
CREATE TEMP TABLE kpi_by_airline AS
WITH grouped AS (
    SELECT airline_icao, count(DISTINCT year) AS year_count,
           metrics(arr, is_cancelled, outlier_arr) AS k
    FROM base GROUP BY airline_icao
)
SELECT airline_icao, year_count, k.*, k.total_flights / sum(k.total_flights) OVER () AS share_flights
FROM grouped;

-- name: kpi_by_origin
CREATE TEMP TABLE kpi_by_origin AS
WITH grouped AS (
    SELECT origin_icao, metrics(arr, is_cancelled, outlier_arr) AS k
    FROM base GROUP BY origin_icao
)
SELECT origin_icao, airport_name, municipality, uf, h.icao_code IS NOT NULL AS is_top15_hub,
       dense_rank() OVER (ORDER BY k.total_flights DESC) AS volume_rank, k.*
FROM grouped LEFT JOIN dim_airports a ON a.icao_code = origin_icao
LEFT JOIN (SELECT icao_code FROM dim_hubs_top15) h ON h.icao_code = origin_icao;

-- name: kpi_by_route
CREATE TEMP TABLE kpi_by_route AS
WITH grouped AS (
    SELECT origin_icao, dest_icao, metrics(arr, is_cancelled, outlier_arr) AS k,
           quantile_cont(arr, 0.95) AS p95_delay_arr_min,
           quantile_cont(arr, 0.75) - quantile_cont(arr, 0.25) AS iqr_delay_arr_min
    FROM base GROUP BY origin_icao, dest_icao
)
SELECT origin_icao, dest_icao, a.uf AS origin_uf, a.municipality AS origin_municipality,
       b.uf AS dest_uf, b.municipality AS dest_municipality, h.icao_code IS NOT NULL AS is_top15_origin,
       k.*, p95_delay_arr_min, iqr_delay_arr_min
FROM grouped LEFT JOIN dim_airports a ON a.icao_code = origin_icao
LEFT JOIN dim_airports b ON b.icao_code = dest_icao
LEFT JOIN dim_hubs_top15 h ON h.icao_code = origin_icao;
