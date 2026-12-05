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

-- Where each site's hospitalized patients come from (task T07), in long format: one row
-- per site, hospitalization year, origin basis (occurrence or residence) and origin.
CREATE OR REPLACE TABLE silver.microdata_facility_origin AS
SELECT
    o.codigo_sede AS facility_id,
    cast(o.anio_hospitalizacion AS INTEGER) AS year,  -- noqa: RF04
    basis.origin_basis,
    CASE basis.origin_basis
        WHEN 'ocurrencia' THEN dane_code(o.cod_mun_o, 5)
        ELSE dane_code(o.cod_mun_r, 5)
    END AS origin_municipality_code,
    o.cod_eve AS event_code,
    cast(o.hospitalizados AS INTEGER) AS hospitalized
FROM bronze.microdata_facility_origin AS o
CROSS JOIN (VALUES ('ocurrencia'), ('residencia')) AS basis (origin_basis);
