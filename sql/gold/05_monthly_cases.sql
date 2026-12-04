-- Gold monthly cases (task T02): one row per catalog municipality and month, 2022-2024.
-- Exported to data/gold/municipality_monthly_cases.*; see docs/diccionario_de_datos.md.
-- Closed years: a municipality-month without notifications is a real 0, not missing.

CREATE OR REPLACE TABLE gold.municipality_monthly_cases AS
WITH months AS (
    SELECT DISTINCT assigned_month AS month_start
    FROM silver.sivigila_aggregate_weekly
),

weeks_per_month AS (
    SELECT
        assigned_month AS month_start,
        count(DISTINCT epi_year * 100 + epi_week) AS epi_weeks
    FROM silver.sivigila_aggregate_weekly
    GROUP BY assigned_month
),

cases AS (
    SELECT
        municipality_code,
        assigned_month AS month_start,
        sum(cases) FILTER (WHERE event_code = '210') AS dengue,
        sum(cases) FILTER (WHERE event_code = '220') AS severe
    FROM silver.sivigila_aggregate_weekly
    WHERE in_catalog
    GROUP BY municipality_code, assigned_month
)

SELECT
    m.municipality_code,
    m.department_code,
    cast(year(mo.month_start) AS INTEGER) AS year,  -- noqa: RF04
    cast(month(mo.month_start) AS INTEGER) AS month,  -- noqa: RF04
    mo.month_start,
    w.epi_weeks,
    coalesce(c.dengue, 0) AS dengue_cases,
    coalesce(c.severe, 0) AS severe_dengue_cases,
    coalesce(c.dengue, 0) + coalesce(c.severe, 0) AS total_cases,
    p.population_total AS population,
    round(
        (coalesce(c.dengue, 0) + coalesce(c.severe, 0)) * 100000.0 / p.population_total, 2
    ) AS incidence_per_100k,
    'SIVIGILA agregado (semana de notificación, ocurrencia)' AS case_source
FROM silver.national_municipalities AS m
CROSS JOIN months AS mo
INNER JOIN weeks_per_month AS w
    ON mo.month_start = w.month_start
LEFT JOIN cases AS c
    ON m.municipality_code = c.municipality_code AND mo.month_start = c.month_start
LEFT JOIN gold.municipality_population AS p
    ON m.municipality_code = p.municipality_code AND year(mo.month_start) = p.year
ORDER BY m.municipality_code, mo.month_start;
