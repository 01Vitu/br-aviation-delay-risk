-- Uma observação por rota elegível. O executor define o mínimo de 200 chegadas válidas.
-- name: routes_chronic_vs_unstable
CREATE TEMP TABLE routes_chronic_vs_unstable AS
WITH cuts AS (
    SELECT *, p90_delay_arr_min - median_delay_arr_min AS tail_spread_p90_p50,
           quantile_cont(median_delay_arr_min, 0.5) OVER () AS median_cut,
           quantile_cont(p90_delay_arr_min, 0.5) OVER () AS p90_cut
    FROM kpi_by_route WHERE valid_arr_flights >= getvariable('min_route_valid')
)
SELECT *, CASE WHEN median_delay_arr_min >= median_cut AND p90_delay_arr_min >= p90_cut
                    THEN 'Cronica e Instavel'
               WHEN median_delay_arr_min >= median_cut THEN 'Cronica (Mediana Alta)'
               WHEN p90_delay_arr_min >= p90_cut THEN 'Instavel (Cauda Longa)'
               ELSE 'Estavel/Pontual' END AS quadrant
FROM cuts;
