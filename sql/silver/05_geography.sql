-- Silver national geography (task T05): DIVIPOLA catalog, MGN 2025 boundaries and
-- DANE municipal population projections. Independent of the pilot tables above.
-- Source column names (AÑO, TOTAL, Población) are quoted because they are not ASCII or
-- are reserved words.

CREATE OR REPLACE TABLE silver.national_municipalities AS
SELECT
    dane_code(cod_dpto, 2) AS department_code,
    dpto AS department_name,
    dane_code(cod_mpio, 5) AS municipality_code,
    nom_mpio AS municipality_name,
    tipo_municipio AS territory_type,
    normalize_name(nom_mpio) AS municipality_normalized,
    -- Source coordinates use decimal commas, for example "-74,815546".
    try_cast(replace(latitud, ',', '.') AS DOUBLE) AS latitude,
    try_cast(replace(longitud, ',', '.') AS DOUBLE) AS longitude
FROM bronze.divipola_national;

CREATE OR REPLACE TABLE silver.mgn_municipalities AS
SELECT
    dane_code(mpio_cdpmp, 5) AS municipality_code,
    dane_code(dpto_ccdgo, 2) AS department_code,
    mpio_cnmbre AS municipality_name,
    mpio_tipo AS territory_type,
    try_cast(mpio_nano AS INTEGER) AS boundary_version_year,
    has_geometry = 'true' AS has_geometry
FROM bronze.mgn_municipalities;

CREATE OR REPLACE TABLE silver.mgn_departments AS
SELECT
    dane_code(dpto_ccdgo, 2) AS department_code,
    dpto_cnmbre AS department_name,
    try_cast(dpto_nano AS INTEGER) AS boundary_version_year,
    has_geometry = 'true' AS has_geometry
FROM bronze.mgn_departments;

-- One row per municipality, year and area. The 2018-2042 file names the value column
-- TOTAL and the 2005-2017 file names it "Población"; only one is filled per row.
CREATE OR REPLACE TABLE silver.population_projections AS
SELECT
    dane_code(mpio, 5) AS municipality_code,
    dane_code(dp, 2) AS department_code,
    cast("AÑO" AS INTEGER) AS year,  -- noqa: RF04, RF06
    CASE "ÁREA GEOGRÁFICA"
        WHEN 'Total' THEN 'total'
        WHEN 'Cabecera Municipal' THEN 'urban'
        WHEN 'Centros Poblados y Rural Disperso' THEN 'rural'
    END AS area,
    try_cast(coalesce("TOTAL", "Población") AS BIGINT) AS population,  -- noqa: RF06
    CASE
        WHEN archivo_fuente LIKE 'PPED-%' THEN 'DANE PPED 2018-2042 (CNPV 2018)'
        ELSE 'DANE 2005-2017 (serie anterior)'
    END AS projection_series
FROM bronze.dane_population;
