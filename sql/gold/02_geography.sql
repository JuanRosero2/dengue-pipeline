-- Gold national geography (task T05). Exported to data/gold/ as municipalities.* and
-- municipality_population.*; see docs/diccionario_de_datos.md.

-- Map catalog: one row per DIVIPOLA municipality, with its MGN 2025 polygon status.
CREATE OR REPLACE TABLE gold.municipalities AS
SELECT
    m.municipality_code,
    m.municipality_name,
    m.department_code,
    m.department_name,
    m.territory_type,
    m.latitude,
    m.longitude,
    coalesce(b.has_geometry, FALSE) AS has_boundary,
    b.boundary_version_year,
    p.population AS population_2025
FROM silver.national_municipalities AS m
LEFT JOIN silver.mgn_municipalities AS b
    ON m.municipality_code = b.municipality_code
LEFT JOIN silver.population_projections AS p
    ON
        m.municipality_code = p.municipality_code
        AND p.year = 2025
        AND p.area = 'total'
ORDER BY m.municipality_code;

-- Yearly population for rates per 100,000 inhabitants. Only catalog municipalities are
-- kept. DANE writes 0 for every area in years before a municipality existed (e.g. Nuevo
-- Belén de Bajirá, 27493, created in 2022, is 0 in 2018-2023): a total of 0 means "not
-- projected", so the whole row becomes NULL. A year absent from the files has no row.
CREATE OR REPLACE TABLE gold.municipality_population AS
WITH wide AS (
    SELECT
        p.municipality_code,
        p.year,
        max(p.population) FILTER (WHERE p.area = 'total') AS total,
        max(p.population) FILTER (WHERE p.area = 'urban') AS urban,
        max(p.population) FILTER (WHERE p.area = 'rural') AS rural,
        any_value(p.projection_series) AS projection_series
    FROM silver.population_projections AS p
    INNER JOIN silver.national_municipalities AS m
        ON p.municipality_code = m.municipality_code
    GROUP BY p.municipality_code, p.year
)

SELECT
    municipality_code,
    year,
    nullif(total, 0) AS population_total,
    CASE WHEN total > 0 THEN urban END AS population_urban,
    CASE WHEN total > 0 THEN rural END AS population_rural,
    round(urban / nullif(total, 0), 4) AS urban_share,
    projection_series
FROM wide
ORDER BY municipality_code, year;
