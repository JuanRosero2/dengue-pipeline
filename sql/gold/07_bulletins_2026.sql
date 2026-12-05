-- Gold current-year INS bulletins (task T03): cumulative dengue cases in 2026 by
-- territorial entity at each month-end bulletin, for the map's "situación actual".
-- Exported to data/gold/bulletin_2026_entities.*; see docs/diccionario_de_datos.md.
-- Bulletins count notifications (not symptom onsets) and are preliminary: cumulative
-- values can go down when cases are reclassified.

CREATE OR REPLACE TABLE gold.bulletin_2026_entities AS
SELECT
    bulletin_year,
    file_week,
    bulletin_week,
    file_week <> bulletin_week AS week_label_mismatch,
    cast(first_epi_week_start(bulletin_year) + 7 * file_week - 1 AS DATE) AS cutoff_date,
    territorial_entity,
    entity_code,
    entity_type,
    cumulative_cases,
    cumulative_cases - lag(cumulative_cases) OVER (
        PARTITION BY coalesce(entity_code, entity_type) ORDER BY file_week
    ) AS cases_since_previous_cutoff,
    warning_signs_pct,
    severe_pct,
    expected_cases,
    observed_cases,
    CASE
        WHEN expected_cases > 0 THEN round(observed_cases * 1.0 / expected_cases, 3)
    END AS observed_over_expected
FROM silver.bulletins_current
ORDER BY file_week, entity_type, territorial_entity;
