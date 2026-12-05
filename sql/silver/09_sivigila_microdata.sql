-- Silver SIVIGILA microdata counts (task T01), aggregated locally from INS microdata.

CREATE OR REPLACE TABLE silver.microdata_municipality_month AS
SELECT
    dane_code(cod_mun_o, 5) AS municipality_code,
    cast(mes_inicio_sintomas AS DATE) AS month_start,
    cod_eve AS event_code,
    cast(casos AS INTEGER) AS cases,
    cast(hospitalizados AS INTEGER) AS hospitalized,
    -- Department 01 holds cases imported from abroad (ISO country codes).
    starts_with(dane_code(cod_mun_o, 5), '01') AS is_foreign
FROM bronze.microdata_municipality_month;

CREATE OR REPLACE TABLE silver.microdata_facility_month AS
SELECT
    codigo_sede AS facility_id,
    cast(mes_hospitalizacion AS DATE) AS month_start,
    cod_eve AS event_code,
    cast(hospitalizados AS INTEGER) AS hospitalized
FROM bronze.microdata_facility_month;
