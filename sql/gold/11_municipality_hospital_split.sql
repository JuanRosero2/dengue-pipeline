-- Gold split of each municipality's patients among hospitals (plan section 5, input for
-- "pacientes esperados por hospital" = expected cases of each municipality x weight).
-- Every catalog municipality gets weights that add up to 1, so a patient is never counted
-- twice nor lost, and hospitals, municipalities and departments add up.
-- Exported to data/gold/municipality_hospital_split.*; see docs/diccionario_de_datos.md.
--
-- * Camino A, 'según pacientes registrados': municipalities with at least 10 hospitalized
--   patients notified by sites with beds in 2023-2025 (occurrence). Weight = the share of
--   those patients each site notified. This also settles cities with several hospitals:
--   the real history decides, not distance.
-- * Camino B, 'estimado': every other municipality. The 3 nearest sites with beds, weight
--   proportional to beds / (km + 5)^2 (a gravity model: bigger and closer sites draw more
--   patients; +5 km keeps a site inside the town from taking everything). Distance is a
--   straight line from the municipality's reference point, not the road.
-- Sites whose coordinates are missing or far from their municipality use the
-- municipality's reference point.

CREATE OR REPLACE TABLE gold.municipality_hospital_split AS
WITH registered AS (
    SELECT
        c.origin_municipality_code AS municipality_code,
        c.facility_id,
        cast(sum(c.hospitalized) AS INTEGER) AS hospitalized
    FROM gold.facility_catchment AS c
    WHERE
        c.origin_basis = 'ocurrencia'
        AND c.year BETWEEN 2023 AND 2025
        AND c.origin_in_catalog
        AND c.in_reps_with_beds
    GROUP BY c.origin_municipality_code, c.facility_id
    HAVING sum(c.hospitalized) > 0
),

registered_totals AS (
    SELECT
        municipality_code,
        cast(sum(hospitalized) AS INTEGER) AS municipality_hospitalized
    FROM registered
    GROUP BY municipality_code
    HAVING sum(hospitalized) >= 10
),

sites AS (
    SELECT
        f.facility_id,
        f.registered_beds,
        CASE
            WHEN f.location_quality IN ('precisa', 'centro del municipio', 'punto genérico')
                THEN f.latitude
            ELSE m.latitude
        END AS latitude,
        CASE
            WHEN f.location_quality IN ('precisa', 'centro del municipio', 'punto genérico')
                THEN f.longitude
            ELSE m.longitude
        END AS longitude
    FROM gold.health_facilities AS f
    INNER JOIN gold.municipalities AS m
        ON f.municipality_code = m.municipality_code
    WHERE f.registered_beds > 0
),

distances AS (
    SELECT
        m.municipality_code,
        s.facility_id,
        s.registered_beds,
        distance_km(m.latitude, m.longitude, s.latitude, s.longitude) AS distance_km
    FROM gold.municipalities AS m
    CROSS JOIN sites AS s
),

method_a AS (
    SELECT
        r.municipality_code,
        r.facility_id,
        'según pacientes registrados' AS method,  -- noqa: RF04
        r.hospitalized,
        t.municipality_hospitalized,
        r.hospitalized / t.municipality_hospitalized AS raw_weight
    FROM registered AS r
    INNER JOIN registered_totals AS t
        ON r.municipality_code = t.municipality_code
),

nearest AS (
    SELECT
        d.municipality_code,
        d.facility_id,
        -- DECIMAL so the normalizing sum does not depend on the order of addition.
        cast(d.registered_beds / pow(d.distance_km + 5, 2) AS DECIMAL(18, 9)) AS score
    FROM distances AS d
    WHERE d.municipality_code NOT IN (SELECT t.municipality_code FROM registered_totals AS t)
    QUALIFY
        row_number() OVER (
            PARTITION BY d.municipality_code ORDER BY d.distance_km ASC, d.facility_id ASC
        ) <= 3
),

method_b AS (
    SELECT
        municipality_code,
        facility_id,
        'estimado' AS method,  -- noqa: RF04
        cast(NULL AS INTEGER) AS hospitalized,
        cast(NULL AS INTEGER) AS municipality_hospitalized,
        score / sum(score) OVER (PARTITION BY municipality_code) AS raw_weight
    FROM nearest
),

combined AS (
    SELECT * FROM method_a
    UNION ALL
    SELECT * FROM method_b
)

SELECT
    c.municipality_code,
    m.municipality_name,
    m.department_code,
    c.facility_id,
    f.facility_name,
    f.municipality_code AS facility_municipality_code,
    f.registered_beds,
    c.method,
    c.hospitalized,
    c.municipality_hospitalized,
    round(d.distance_km, 1) AS distance_km,
    -- Not rounded: rounding 40 weights in a big city breaks the sum of 1.
    c.raw_weight AS weight,
    cast(
        row_number() OVER (
            PARTITION BY c.municipality_code ORDER BY c.raw_weight DESC, c.facility_id ASC
        ) AS INTEGER
    ) AS facility_rank
FROM combined AS c
INNER JOIN gold.municipalities AS m
    ON c.municipality_code = m.municipality_code
INNER JOIN gold.health_facilities AS f
    ON c.facility_id = f.facility_id
INNER JOIN distances AS d
    ON
        c.municipality_code = d.municipality_code
        AND c.facility_id = d.facility_id
ORDER BY c.municipality_code ASC, facility_rank ASC;
