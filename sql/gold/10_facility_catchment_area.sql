-- Gold catchment AREA of each hospital (plan "camino A"), built on gold.facility_catchment
-- (T07): the municipalities that add up to 80% of a site's hospitalized patients, sorted
-- from most to fewest and including the one that crosses 80%. Exported to
-- data/gold/facility_catchment_area.*; see docs/diccionario_de_datos.md.
--
-- Decisions:
-- * Hospitalization years 2023-2025: sites open, close and change, so 2016-2025 together
--   would describe a network that no longer exists.
-- * Municipality of occurrence, the basis of the forecasts. Imported cases and unknown
--   municipalities (origin_in_catalog false) are left out.
-- * Only sites with installed beds in REPS: the ones the map can place.
-- * enough_data: at least 20 hospitalized patients in the window; below that, the map says
--   "sin datos suficientes" instead of drawing an area.

CREATE OR REPLACE TABLE gold.facility_catchment_area AS
WITH recent AS (
    SELECT
        c.facility_id,
        c.origin_municipality_code,
        any_value(c.origin_municipality_name) AS origin_municipality_name,
        cast(sum(c.hospitalized) AS INTEGER) AS hospitalized
    FROM gold.facility_catchment AS c
    WHERE
        c.origin_basis = 'ocurrencia'
        AND c.year BETWEEN 2023 AND 2025
        AND c.origin_in_catalog
        AND c.in_reps_with_beds
    GROUP BY c.facility_id, c.origin_municipality_code
),

ranked AS (
    SELECT
        facility_id,
        origin_municipality_code,
        origin_municipality_name,
        hospitalized,
        cast(sum(hospitalized) OVER (PARTITION BY facility_id) AS INTEGER)
            AS facility_hospitalized,
        cast(
            sum(hospitalized) OVER (
                PARTITION BY facility_id
                ORDER BY hospitalized DESC, origin_municipality_code ASC
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS INTEGER
        ) AS cumulative_hospitalized,
        cast(
            row_number() OVER (
                PARTITION BY facility_id
                ORDER BY hospitalized DESC, origin_municipality_code ASC
            ) AS INTEGER
        ) AS origin_rank
    FROM recent
    WHERE hospitalized > 0
)

SELECT
    r.facility_id,
    f.facility_name,
    f.municipality_code AS facility_municipality_code,
    f.care_level,
    f.registered_beds,
    f.latitude,
    f.longitude,
    r.origin_municipality_code,
    r.origin_municipality_name,
    r.origin_rank,
    r.hospitalized,
    r.facility_hospitalized,
    round(r.hospitalized / r.facility_hospitalized, 4) AS share_of_facility,
    round(r.cumulative_hospitalized / r.facility_hospitalized, 4) AS cumulative_share,
    -- Integer comparison, so the 80% cut does not depend on floating point.
    (r.cumulative_hospitalized - r.hospitalized) < 0.8 * r.facility_hospitalized
        AS in_catchment,
    r.facility_hospitalized >= 20 AS enough_data,
    r.hospitalized < 5 AS small_count
FROM ranked AS r
INNER JOIN gold.health_facilities AS f
    ON r.facility_id = f.facility_id
ORDER BY r.facility_id ASC, r.origin_rank ASC;
