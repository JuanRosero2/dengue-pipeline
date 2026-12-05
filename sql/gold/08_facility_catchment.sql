-- Gold catchment of each site (task T07, input for T12): hospitalized dengue cases notified
-- by a site, by the municipality the patient came from, per year (2016-2025) and for the
-- whole period. Exported to data/gold/facility_catchment.*; see docs/diccionario_de_datos.md.
--
-- * share_of_facility: of the site's hospitalized patients, the share from that origin.
-- * share_of_origin: of the origin municipality's hospitalized patients (notified by any
--   site), the share that this site notified. This is the historical split that turns a
--   municipal forecast into expected patients per site.
-- The notifying site usually admitted the patient, but transfers happen. Counts below 5
-- are kept and flagged (small_count) so a public view can hide them.

CREATE OR REPLACE TABLE gold.facility_catchment AS
WITH yearly AS (
    SELECT
        facility_id,
        cast(year AS VARCHAR) AS period,
        year,
        origin_basis,
        origin_municipality_code,
        sum(hospitalized) AS hospitalized
    FROM silver.microdata_facility_origin
    WHERE year BETWEEN 2016 AND 2025
    GROUP BY ALL
),

periods AS (
    SELECT * FROM yearly
    UNION ALL
    SELECT
        facility_id,
        '2016-2025' AS period,
        NULL AS year,  -- noqa: RF04
        origin_basis,
        origin_municipality_code,
        sum(hospitalized) AS hospitalized
    FROM yearly
    GROUP BY ALL
)

SELECT
    p.facility_id,
    f.facility_name,
    f.provider_name,
    coalesce(f.municipality_code, left(p.facility_id, 5)) AS facility_municipality_code,
    f.registered_beds,
    f.facility_id IS NOT NULL AS in_reps_with_beds,
    p.period,
    p.year,
    p.origin_basis,
    p.origin_municipality_code,
    m.municipality_name AS origin_municipality_name,
    m.municipality_code IS NOT NULL AS origin_in_catalog,
    p.origin_municipality_code = coalesce(f.municipality_code, left(p.facility_id, 5))
        AS same_municipality,
    p.hospitalized,
    round(
        p.hospitalized / sum(p.hospitalized) OVER (
            PARTITION BY p.facility_id, p.period, p.origin_basis
        ),
        4
    ) AS share_of_facility,
    round(
        p.hospitalized / sum(p.hospitalized) OVER (
            PARTITION BY p.origin_municipality_code, p.period, p.origin_basis
        ),
        4
    ) AS share_of_origin,
    p.hospitalized < 5 AS small_count
FROM periods AS p
LEFT JOIN gold.health_facilities AS f ON p.facility_id = f.facility_id
LEFT JOIN silver.national_municipalities AS m
    ON p.origin_municipality_code = m.municipality_code
ORDER BY
    p.facility_id ASC, p.period ASC, p.origin_basis ASC, p.hospitalized DESC,
    p.origin_municipality_code ASC;
