-- Gold monthly cases (tasks T01-T02): one row per catalog municipality and month,
-- 2016-01 to 2025-12, from the INS microdata aggregated by symptom-onset month.
-- Exported to data/gold/municipality_monthly_cases.*; see docs/diccionario_de_datos.md.
-- Closed years: a municipality-month without cases is a real 0, not missing.
-- January 2016 lacks onsets on Jan 1-2 (epidemiological year 2015, not downloaded).

CREATE OR REPLACE TABLE gold.municipality_monthly_cases AS
WITH months AS (
    SELECT cast(
        unnest(generate_series(DATE '2016-01-01', DATE '2025-12-01', INTERVAL 1 MONTH))
        AS DATE
    ) AS month_start
),

counts AS (
    SELECT
        municipality_code,
        month_start,
        sum(cases) FILTER (WHERE event_code = '210') AS dengue,
        sum(cases) FILTER (WHERE event_code = '220') AS severe,
        sum(hospitalized) AS hospitalized
    FROM silver.microdata_municipality_month
    GROUP BY municipality_code, month_start
)

SELECT
    m.municipality_code,
    m.department_code,
    cast(year(mo.month_start) AS INTEGER) AS year,  -- noqa: RF04
    cast(month(mo.month_start) AS INTEGER) AS month,  -- noqa: RF04
    mo.month_start,
    coalesce(c.dengue, 0) AS dengue_cases,
    coalesce(c.severe, 0) AS severe_dengue_cases,
    coalesce(c.dengue, 0) + coalesce(c.severe, 0) AS total_cases,
    coalesce(c.hospitalized, 0) AS hospitalized_cases,
    p.population_total AS population,
    round(
        (coalesce(c.dengue, 0) + coalesce(c.severe, 0)) * 100000.0 / p.population_total, 2
    ) AS incidence_per_100k,
    'SIVIGILA microdatos (mes de inicio de síntomas, ocurrencia)' AS case_source
FROM silver.national_municipalities AS m
CROSS JOIN months AS mo
LEFT JOIN counts AS c
    ON m.municipality_code = c.municipality_code AND mo.month_start = c.month_start
LEFT JOIN gold.municipality_population AS p
    ON m.municipality_code = p.municipality_code AND year(mo.month_start) = p.year
ORDER BY m.municipality_code, mo.month_start;
