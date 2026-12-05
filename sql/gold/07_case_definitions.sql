-- Gold case-definition comparison (RETO #3).

CREATE OR REPLACE TABLE gold.case_definition_comparison AS
SELECT
    territorial_entity,
    epi_year,
    epi_week,
    'notification' AS week_basis,
    'probable_confirmed' AS definition,
    cases
FROM silver.sivigila_weekly_cases
UNION ALL
SELECT
    territorial_entity,
    epi_year,
    epi_week,
    'notification' AS week_basis,
    'confirmed_only' AS definition,
    cases_confirmed
FROM silver.sivigila_weekly_cases
UNION ALL
SELECT
    territorial_entity,
    epi_year,
    epi_week,
    'symptom_onset' AS week_basis,
    'probable_confirmed' AS definition,
    cases
FROM silver.sivigila_weekly_onset_cases
UNION ALL
SELECT
    territorial_entity,
    epi_year,
    epi_week,
    'symptom_onset' AS week_basis,
    'confirmed_only' AS definition,
    cases_confirmed
FROM silver.sivigila_weekly_onset_cases
ORDER BY territorial_entity, epi_year, epi_week, week_basis, definition;
