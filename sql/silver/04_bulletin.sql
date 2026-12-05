-- Silver INS bulletin: cumulative yearly cases by territorial entity.
-- Derive weekly counts from the cumulative series and keep revision flags.

CREATE OR REPLACE TABLE silver.bulletin_cumulative_cases AS
SELECT
    b.bulletin_year AS epi_year,
    b.bulletin_week AS epi_week,
    b.territorial_entity AS bulletin_entity,
    coalesce(e.territorial_entity, b.territorial_entity) AS territorial_entity,
    b.total_cases AS cumulative_cases,
    b.warning_signs_pct,
    b.severe_pct,
    b.expected_cases,
    b.observed_cases,
    b.raw_variation,
    b.filename,
    e.territorial_entity IS NOT NULL AS in_reference
FROM bronze.dengue_bulletin AS b
LEFT JOIN silver.territorial_entities AS e
    ON normalize_name(b.territorial_entity) = e.entity_normalized
WHERE NOT b.is_total;

CREATE OR REPLACE TABLE silver.bulletin_weekly_cases AS
WITH ordered AS (
    SELECT
        *,
        lag(cumulative_cases) OVER (
            PARTITION BY bulletin_entity, epi_year ORDER BY epi_week
        ) AS previous_cumulative
    FROM silver.bulletin_cumulative_cases
)

SELECT
    territorial_entity,
    bulletin_entity,
    epi_year,
    epi_week,
    cumulative_cases,
    previous_cumulative,
    cumulative_cases - previous_cumulative AS weekly_cases_raw,
    CASE
        WHEN previous_cumulative IS NULL THEN NULL
        WHEN cumulative_cases - previous_cumulative < 0 THEN 0
        ELSE cumulative_cases - previous_cumulative
    END AS weekly_cases,
    previous_cumulative IS NULL AS is_first_week,
    previous_cumulative IS NOT NULL
    AND cumulative_cases - previous_cumulative < 0 AS is_negative_revision,
    filename
FROM ordered;
