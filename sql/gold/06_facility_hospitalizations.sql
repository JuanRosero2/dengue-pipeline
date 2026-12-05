-- Gold hospitalizations by reporting site (task T01, input for T07 and T12): dengue cases
-- marked as hospitalized (pac_hos = 1), by the site that notified them and the month of
-- hospitalization (fec_hos), 2016-01 to 2025-12. The notifying site usually admitted the
-- patient, but transfers happen: these are hospitalizations notified by the site, not
-- confirmed admissions.

CREATE OR REPLACE TABLE gold.facility_monthly_hospitalizations AS
SELECT
    h.facility_id,
    h.month_start,
    cast(year(h.month_start) AS INTEGER) AS year,  -- noqa: RF04
    cast(month(h.month_start) AS INTEGER) AS month,  -- noqa: RF04
    sum(h.hospitalized) FILTER (WHERE h.event_code = '210') AS dengue_hospitalized,
    sum(h.hospitalized) FILTER (WHERE h.event_code = '220') AS severe_dengue_hospitalized,
    sum(h.hospitalized) AS total_hospitalized,
    f.facility_name,
    f.provider_name,
    -- The first five digits of a REPS code are the site's DIVIPOLA municipality.
    coalesce(f.municipality_code, left(h.facility_id, 5)) AS municipality_code,
    f.registered_beds,
    f.facility_id IS NOT NULL AS in_reps_with_beds
FROM silver.microdata_facility_month AS h
LEFT JOIN gold.health_facilities AS f
    ON h.facility_id = f.facility_id
WHERE h.month_start BETWEEN DATE '2016-01-01' AND DATE '2025-12-01'
GROUP BY ALL
ORDER BY h.facility_id, h.month_start;
