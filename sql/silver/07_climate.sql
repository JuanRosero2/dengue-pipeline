-- Silver climate (task T04): Open-Meteo daily values per priority municipality.

CREATE OR REPLACE TABLE silver.climate_daily AS
SELECT
    dane_code(municipality_code, 5) AS municipality_code,
    cast(date AS DATE) AS observation_date,
    try_cast(temperature_2m_mean AS DOUBLE) AS mean_temperature_c,
    try_cast(precipitation_sum AS DECIMAL(10, 2)) AS precipitation_mm,
    try_cast(relative_humidity_2m_mean AS DOUBLE) AS relative_humidity_pct,
    try_cast(grid_elevation AS DOUBLE) AS grid_elevation_m
FROM bronze.climate_daily;

CREATE OR REPLACE TABLE silver.climate_priority_municipalities AS
SELECT
    dane_code(cod_mun_o, 5) AS municipality_code,
    cast(rango AS INTEGER) AS priority_rank,
    cast(casos AS INTEGER) AS cases_2022_2024
FROM bronze.climate_priority;
