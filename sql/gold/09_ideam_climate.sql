-- Gold municipality-week climate from IDEAM (rain, temperature, humidity).

CREATE OR REPLACE TABLE gold.municipality_weekly_ideam_climate AS
SELECT
    p.municipality_code,
    p.epi_year,
    p.epi_week,
    p.mean_precipitation_mm,
    p.mean_precipitation_mm_clean,
    p.stations_with_data AS precipitation_stations,
    t.mean_temperature_c,
    t.stations_with_data AS temperature_stations,
    h.relative_humidity_pct,
    h.stations_with_data AS humidity_stations,
    'IDEAM' AS climate_source
FROM silver.ideam_weekly_precipitation_municipality AS p
LEFT JOIN silver.ideam_weekly_temperature AS t
    ON
        p.municipality_code = t.municipality_code
        AND p.epi_year = t.epi_year
        AND p.epi_week = t.epi_week
LEFT JOIN silver.ideam_weekly_humidity AS h
    ON
        p.municipality_code = h.municipality_code
        AND p.epi_year = h.epi_year
        AND p.epi_week = h.epi_week
ORDER BY p.municipality_code, p.epi_year, p.epi_week;
