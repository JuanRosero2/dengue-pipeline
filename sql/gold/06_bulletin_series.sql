-- Gold bulletin audit and continuous entity-week case series (RETOS #1, #4, #5).

CREATE OR REPLACE TABLE gold.bulletin_extraction_audit AS
SELECT
    filename,
    page,
    bulletin_year,
    bulletin_week,
    reported_total,
    entity_sum,
    totals_match,
    error
FROM bronze.bulletin_extraction_audit;

CREATE OR REPLACE TABLE gold.entity_week_cases AS
SELECT
    territorial_entity,
    epi_year,
    epi_week,
    weekly_cases AS cases,
    weekly_cases_raw AS cases_raw,
    'bulletin' AS case_source,
    'notification' AS measure,
    'occurrence' AS geography_basis,
    is_first_week,
    is_negative_revision,
    NULL::INTEGER AS cases_nowcast
FROM silver.bulletin_weekly_cases
WHERE territorial_entity IS NOT NULL

UNION ALL

SELECT
    territorial_entity,
    epi_year,
    epi_week,
    cases,
    cases AS cases_raw,
    'sivigila' AS case_source,
    'onset' AS measure,
    'occurrence' AS geography_basis,
    FALSE AS is_first_week,
    FALSE AS is_negative_revision,
    NULL::INTEGER AS cases_nowcast
FROM silver.sivigila_weekly_cases
ORDER BY territorial_entity, epi_year, epi_week;
