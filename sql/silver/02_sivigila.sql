-- Silver SIVIGILA: typed cases with complete DANE codes and case-definition flags.

CREATE OR REPLACE TABLE silver.sivigila_cases AS
SELECT
    dane_code(cod_dpto_o, 2) AS department_code,
    municipality_code(cod_dpto_o, cod_mun_o) AS municipality_code,
    dane_code(cod_dpto_n, 2) AS notification_department_code,
    municipality_code(cod_dpto_n, cod_mun_n) AS notification_municipality_code,
    dane_code(cod_dpto_r, 2) AS residence_department_code,
    municipality_code(cod_dpto_r, cod_mun_r) AS residence_municipality_code,
    cast(ano AS INTEGER) AS epi_year,
    cast(semana AS INTEGER) AS epi_week,
    epi_year(parse_date_text(ini_sin)) AS onset_epi_year,
    epi_week(parse_date_text(ini_sin)) AS onset_epi_week,
    clean_code(cod_eve) AS event_code,
    upper(clean_code(coalesce(ajuste, '0'))) AS adjustment,
    clean_code(tip_cas) AS case_type,
    clean_code(pac_hos) AS hospitalization,
    clean_code(con_fin) AS final_condition,
    clean_code(cod_pre) AS provider_code,
    clean_code(cod_sub) AS provider_subcode,
    nombre_upgd AS upgd_name,
    parse_date_text(fec_not) AS notification_date,
    parse_date_text(ini_sin) AS symptom_onset_date
FROM bronze.sivigila;

-- Definition flags used by RETO #3. Probable + confirmed is the pipeline default.
CREATE OR REPLACE TABLE silver.sivigila_definition_flags AS
SELECT
    *,
    event_code IN ('210', '220') AS is_dengue_event,
    adjustment IN ('6', 'D') AS is_discarded,
    case_type = '2' AS is_probable,
    case_type IN ('3', '4', '5') OR adjustment IN ('3', '4', '5') AS is_confirmed
FROM silver.sivigila_cases;

CREATE OR REPLACE TABLE silver.sivigila_weekly_cases AS
WITH flagged AS (
    SELECT
        me.territorial_entity,
        c.*
    FROM silver.sivigila_definition_flags AS c
    INNER JOIN silver.municipality_entity AS me
        ON c.municipality_code = me.municipality_code
)

SELECT
    territorial_entity,
    epi_year,
    epi_week,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded) AS cases,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded AND is_confirmed)
        AS cases_confirmed,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded AND is_probable)
        AS cases_probable,
    count(*) FILTER (WHERE event_code = '220' AND NOT is_discarded) AS severe_cases,
    count(*) FILTER (
        WHERE is_dengue_event AND NOT is_discarded AND hospitalization = '1'
    ) AS hospitalized
FROM flagged
GROUP BY territorial_entity, epi_year, epi_week;

CREATE OR REPLACE TABLE silver.sivigila_weekly_onset_cases AS
WITH flagged AS (
    SELECT
        me.territorial_entity,
        c.*
    FROM silver.sivigila_definition_flags AS c
    INNER JOIN silver.municipality_entity AS me
        ON c.municipality_code = me.municipality_code
)

SELECT
    territorial_entity,
    onset_epi_year AS epi_year,
    onset_epi_week AS epi_week,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded) AS cases,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded AND is_confirmed)
        AS cases_confirmed,
    count(*) FILTER (WHERE is_dengue_event AND NOT is_discarded AND is_probable)
        AS cases_probable
FROM flagged
WHERE onset_epi_year IS NOT NULL AND onset_epi_week IS NOT NULL
GROUP BY territorial_entity, onset_epi_year, onset_epi_week;
