-- Silver IDEAM temperature and humidity, plus municipality-week climate.

CREATE OR REPLACE TABLE silver.ideam_daily_temperature AS
WITH base AS (
    SELECT
        nombreestacion AS station_name,
        trim(codigoestacion) AS station_code,
        normalize_name(departamento) AS department_normalized,
        normalize_name(municipio) AS municipality_normalized,
        cast(substr(fecha, 1, 10) AS DATE) AS observation_date,
        try_cast(temperatura_c AS DOUBLE) AS mean_temperature_c,
        cast(n_lecturas AS INTEGER) AS reading_count
    FROM bronze.ideam_daily_temperature
)

SELECT
    b.*,
    d.municipality_code,
    d.department_code
FROM base AS b
LEFT JOIN silver.ideam_municipality_aliases AS a
    ON
        b.department_normalized = a.department_normalized
        AND b.municipality_normalized = a.ideam_municipality_normalized
LEFT JOIN silver.divipola AS d
    ON
        b.department_normalized = d.department_normalized
        AND coalesce(a.divipola_municipality_normalized, b.municipality_normalized)
        = d.municipality_normalized;

CREATE OR REPLACE TABLE silver.ideam_daily_humidity AS
WITH base AS (
    SELECT
        nombreestacion AS station_name,
        trim(codigoestacion) AS station_code,
        normalize_name(departamento) AS department_normalized,
        normalize_name(municipio) AS municipality_normalized,
        cast(substr(fecha, 1, 10) AS DATE) AS observation_date,
        try_cast(humedad_pct AS DOUBLE) AS relative_humidity_pct,
        cast(n_lecturas AS INTEGER) AS reading_count
    FROM bronze.ideam_daily_humidity
)

SELECT
    b.*,
    d.municipality_code,
    d.department_code
FROM base AS b
LEFT JOIN silver.ideam_municipality_aliases AS a
    ON
        b.department_normalized = a.department_normalized
        AND b.municipality_normalized = a.ideam_municipality_normalized
LEFT JOIN silver.divipola AS d
    ON
        b.department_normalized = d.department_normalized
        AND coalesce(a.divipola_municipality_normalized, b.municipality_normalized)
        = d.municipality_normalized;

CREATE OR REPLACE TABLE silver.ideam_weekly_temperature AS
SELECT
    municipality_code,
    epi_year(observation_date) AS epi_year,
    epi_week(observation_date) AS epi_week,
    round(avg(mean_temperature_c), 2) AS mean_temperature_c,
    count(DISTINCT station_code) AS stations_with_data
FROM silver.ideam_daily_temperature
WHERE municipality_code IS NOT NULL
GROUP BY municipality_code, epi_year(observation_date), epi_week(observation_date);

CREATE OR REPLACE TABLE silver.ideam_weekly_humidity AS
SELECT
    municipality_code,
    epi_year(observation_date) AS epi_year,
    epi_week(observation_date) AS epi_week,
    round(avg(relative_humidity_pct), 2) AS relative_humidity_pct,
    count(DISTINCT station_code) AS stations_with_data
FROM silver.ideam_daily_humidity
WHERE municipality_code IS NOT NULL
GROUP BY municipality_code, epi_year(observation_date), epi_week(observation_date);

CREATE OR REPLACE TABLE silver.ideam_weekly_precipitation_municipality AS
WITH per_station AS (
    SELECT
        municipality_code,
        station_code,
        epi_year(observation_date) AS epi_year,
        epi_week(observation_date) AS epi_week,
        sum(precipitation_mm) AS precipitation_mm,
        sum(precipitation_mm) FILTER (WHERE NOT suspicious_reading) AS clean_precipitation_mm
    FROM silver.ideam_daily_precipitation
    WHERE municipality_code IS NOT NULL
    GROUP BY municipality_code, station_code, epi_year(observation_date), epi_week(observation_date)
)

SELECT
    municipality_code,
    epi_year,
    epi_week,
    round(avg(precipitation_mm), 2) AS mean_precipitation_mm,
    round(avg(clean_precipitation_mm), 2) AS mean_precipitation_mm_clean,
    count(DISTINCT station_code) AS stations_with_data
FROM per_station
GROUP BY municipality_code, epi_year, epi_week;
