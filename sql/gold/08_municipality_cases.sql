-- Gold municipality-week cases and UPGD summaries (RETO #2, T01, T02).

CREATE OR REPLACE TABLE gold.municipality_week_cases AS
WITH valid AS (
    SELECT *
    FROM silver.sivigila_definition_flags
    WHERE is_dengue_event AND NOT is_discarded
)

SELECT
    'occurrence' AS geography_basis,
    department_code,
    municipality_code,
    epi_year,
    epi_week,
    count(*) AS cases,
    count(*) FILTER (WHERE is_confirmed) AS confirmed_cases,
    count(*) FILTER (WHERE event_code = '220') AS severe_cases,
    count(*) FILTER (WHERE hospitalization = '1') AS hospitalized
FROM valid
WHERE municipality_code IS NOT NULL
GROUP BY department_code, municipality_code, epi_year, epi_week

UNION ALL

SELECT
    'residence' AS geography_basis,
    residence_department_code AS department_code,
    residence_municipality_code AS municipality_code,
    epi_year,
    epi_week,
    count(*) AS cases,
    count(*) FILTER (WHERE is_confirmed) AS confirmed_cases,
    count(*) FILTER (WHERE event_code = '220') AS severe_cases,
    count(*) FILTER (WHERE hospitalization = '1') AS hospitalized
FROM valid
WHERE residence_municipality_code IS NOT NULL
GROUP BY residence_department_code, residence_municipality_code, epi_year, epi_week

UNION ALL

SELECT
    'notification' AS geography_basis,
    notification_department_code AS department_code,
    notification_municipality_code AS municipality_code,
    epi_year,
    epi_week,
    count(*) AS cases,
    count(*) FILTER (WHERE is_confirmed) AS confirmed_cases,
    count(*) FILTER (WHERE event_code = '220') AS severe_cases,
    count(*) FILTER (WHERE hospitalization = '1') AS hospitalized
FROM valid
WHERE notification_municipality_code IS NOT NULL
GROUP BY notification_department_code, notification_municipality_code, epi_year, epi_week
ORDER BY geography_basis, department_code, municipality_code, epi_year, epi_week;

CREATE OR REPLACE TABLE gold.upgd_case_summary AS
WITH valid AS (
    SELECT *
    FROM silver.sivigila_definition_flags
    WHERE is_dengue_event AND NOT is_discarded
)

SELECT
    coalesce(notification_department_code, department_code) AS department_code,
    coalesce(notification_municipality_code, municipality_code) AS municipality_code,
    provider_code,
    provider_subcode,
    upgd_name,
    epi_year,
    epi_week,
    count(*) AS cases,
    count(*) FILTER (WHERE is_confirmed) AS confirmed_cases,
    count(*) FILTER (WHERE event_code = '220') AS severe_cases,
    count(*) FILTER (WHERE hospitalization = '1') AS hospitalized
FROM valid
WHERE provider_code IS NOT NULL
GROUP BY
    coalesce(notification_department_code, department_code),
    coalesce(notification_municipality_code, municipality_code),
    provider_code,
    provider_subcode,
    upgd_name,
    epi_year,
    epi_week
ORDER BY municipality_code, provider_code, epi_year, epi_week;
