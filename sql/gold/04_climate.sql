-- Gold monthly climate (task T04): one row per priority municipality and calendar month.
-- Exported to data/gold/municipality_monthly_climate.*; see docs/diccionario_de_datos.md.
-- Rain is summed (never averaged across days); temperature and humidity are averaged.
-- A month with any missing day keeps NULL aggregates instead of a partial sum.

CREATE OR REPLACE TABLE gold.municipality_monthly_climate AS
WITH monthly AS (
    SELECT
        municipality_code,
        date_trunc('month', observation_date) AS month_start,
        count(*) AS days_in_data,
        count(precipitation_mm) AS rain_days_observed,
        count(mean_temperature_c) AS temperature_days_observed,
        count(relative_humidity_pct) AS humidity_days_observed,
        sum(precipitation_mm) AS precipitation_sum,
        avg(mean_temperature_c) AS temperature_avg,
        avg(relative_humidity_pct) AS humidity_avg,
        count(*) FILTER (WHERE precipitation_mm >= 1) AS rainy_days_count,
        any_value(grid_elevation_m) AS grid_elevation_m
    FROM silver.climate_daily
    GROUP BY municipality_code, date_trunc('month', observation_date)
)

SELECT
    m.municipality_code,
    cast(year(m.month_start) AS INTEGER) AS year,  -- noqa: RF04
    cast(month(m.month_start) AS INTEGER) AS month,  -- noqa: RF04
    cast(m.month_start AS DATE) AS month_start,
    p.priority_rank,
    m.days_in_data,
    cast(day(last_day(m.month_start)) AS INTEGER) AS days_in_month,
    CASE
        WHEN m.rain_days_observed = day(last_day(m.month_start))
            THEN cast(m.precipitation_sum AS DOUBLE)
    END AS precipitation_mm,
    CASE
        WHEN m.rain_days_observed = day(last_day(m.month_start)) THEN m.rainy_days_count
    END AS rainy_days,
    CASE
        WHEN m.temperature_days_observed = day(last_day(m.month_start))
            THEN round(m.temperature_avg, 2)
    END AS mean_temperature_c,
    CASE
        WHEN m.humidity_days_observed = day(last_day(m.month_start))
            THEN round(m.humidity_avg, 2)
    END AS relative_humidity_pct,
    m.grid_elevation_m,
    'Open-Meteo (reanálisis, punto DIVIPOLA)' AS climate_source
FROM monthly AS m
LEFT JOIN silver.climate_priority_municipalities AS p
    ON m.municipality_code = p.municipality_code
ORDER BY m.municipality_code, m.month_start;
