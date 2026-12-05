-- Silver SIVIGILA weekly aggregate (task T02): notified dengue cases by municipality of
-- occurrence and epidemiological week of symptom onset (datos.gov.co wns8-p38i, INS).
-- Since T01 it validates the microdata-based monthly table (2022-2024).

CREATE OR REPLACE TABLE silver.sivigila_aggregate_weekly AS
WITH typed AS (
    SELECT
        dane_code(cod_dpto_o, 2) AS department_code,
        -- Antioquia and Atlántico arrive without the leading zero ('5001' -> '05001').
        municipality_code(cod_dpto_o, cod_mun_o) AS municipality_code,
        clean_code(cod_eve) AS event_code,
        cast(ano AS INTEGER) AS epi_year,
        cast(semana AS INTEGER) AS epi_week,
        cast(conteo AS INTEGER) AS cases
    FROM bronze.sivigila_aggregate
)

SELECT
    t.*,
    first_epi_week_start(t.epi_year) + 7 * (t.epi_week - 1) AS week_start,
    -- A week belongs to the month that contains its Wednesday (same rule as epi years).
    cast(
        date_trunc('month', first_epi_week_start(t.epi_year) + 7 * (t.epi_week - 1) + 3)
        AS DATE
    ) AS assigned_month,
    -- Department 01 holds cases imported from abroad (ISO country codes: 862 Venezuela).
    t.department_code = '01' AS is_foreign,
    m.municipality_code IS NOT NULL AS in_catalog
FROM typed AS t
LEFT JOIN silver.national_municipalities AS m
    ON t.municipality_code = m.municipality_code;
