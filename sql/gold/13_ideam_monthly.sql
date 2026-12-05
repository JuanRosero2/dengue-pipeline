-- Gold monthly IDEAM climate (reto #8): rain is summed, temperature and humidity averaged.
-- Separate from gold.municipality_monthly_climate (Open-Meteo), which the models and the
-- product snapshot use. Only non-suspicious readings enter the monthly figures.

CREATE OR REPLACE TABLE gold.municipality_monthly_ideam AS
WITH rain AS (
    SELECT
        municipality_code,
        cast(date_trunc('month', observation_date) AS DATE) AS month_start,
        sum(precipitation_mm) FILTER (WHERE NOT suspicious_reading) AS precipitation_mm,
        count(*) FILTER (WHERE NOT suspicious_reading) AS precipitation_days
    FROM silver.ideam_daily_precipitation
    WHERE municipality_code IS NOT NULL
    GROUP BY municipality_code, date_trunc('month', observation_date)
),

temperature AS (
    SELECT
        municipality_code,
        cast(date_trunc('month', observation_date) AS DATE) AS month_start,
        avg(mean_temperature_c) AS mean_temperature_c,
        count(mean_temperature_c) AS temperature_days
    FROM silver.ideam_daily_temperature
    WHERE municipality_code IS NOT NULL
    GROUP BY municipality_code, date_trunc('month', observation_date)
),

humidity AS (
    SELECT
        municipality_code,
        cast(date_trunc('month', observation_date) AS DATE) AS month_start,
        avg(relative_humidity_pct) AS relative_humidity_pct,
        count(relative_humidity_pct) AS humidity_days
    FROM silver.ideam_daily_humidity
    WHERE municipality_code IS NOT NULL
    GROUP BY municipality_code, date_trunc('month', observation_date)
),

keys AS (
    SELECT
        municipality_code,
        month_start
    FROM rain
    UNION
    SELECT
        municipality_code,
        month_start
    FROM temperature
    UNION
    SELECT
        municipality_code,
        month_start
    FROM humidity
)

SELECT
    k.municipality_code,
    k.month_start,
    round(r.precipitation_mm, 2) AS precipitation_mm,
    cast(r.precipitation_days AS INTEGER) AS precipitation_days,
    round(t.mean_temperature_c, 2) AS mean_temperature_c,
    cast(t.temperature_days AS INTEGER) AS temperature_days,
    round(h.relative_humidity_pct, 2) AS relative_humidity_pct,
    cast(h.humidity_days AS INTEGER) AS humidity_days,
    'IDEAM' AS climate_source
FROM keys AS k
LEFT JOIN rain AS r
    ON
        k.municipality_code = r.municipality_code
        AND k.month_start = r.month_start
LEFT JOIN temperature AS t
    ON
        k.municipality_code = t.municipality_code
        AND k.month_start = t.month_start
LEFT JOIN humidity AS h
    ON
        k.municipality_code = h.municipality_code
        AND k.month_start = h.month_start
ORDER BY k.municipality_code, k.month_start;
