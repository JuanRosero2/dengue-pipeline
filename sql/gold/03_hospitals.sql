-- Gold health facilities (task T06). Exported to data/gold/ as health_facilities.* and
-- municipality_capacity.*; see docs/diccionario_de_datos.md.
-- Registered beds are installed capacity in REPS, not operating or available beds.

-- A coordinate shared by five or more sites of at least three providers is a city
-- reference point, not an address: Barranquilla puts 36 different clinics on one point,
-- Cartagena 26, Santa Marta 10 and Cali 6. A point rounded to whole arc-minutes in both
-- axes (e.g. 7.28333, -75.01667 = 7°17', 75°01') is a gazetteer value, not an address:
-- Anorí's hospital lands 25 km from town. OpenStreetMap results are never generic.
CREATE OR REPLACE TABLE gold.health_facilities AS
WITH shared_points AS (
    SELECT
        round(latitude, 5) AS lat5,
        round(longitude, 5) AS lon5
    FROM silver.health_facilities
    WHERE latitude IS NOT NULL AND location_method IS DISTINCT FROM 'OpenStreetMap (Nominatim)'
    GROUP BY ALL
    HAVING count(*) >= 5 AND count(DISTINCT provider_id) >= 3
)

SELECT
    f.facility_id,
    f.provider_id,
    f.provider_name,
    f.facility_name,
    f.municipality_code,
    m.municipality_name,
    f.department_code,
    f.ownership_type,
    f.care_level,
    f.site_type,
    f.is_ese,
    f.zone_type,
    f.address,
    f.registered_beds,
    f.registered_rooms,
    f.registered_ambulances,
    f.latitude,
    f.longitude,
    f.location_method,
    -- Judged from the coordinates, not the source label: 223 sites labelled as geocoded
    -- by address sit on the municipal reference point, and sites without a method
    -- (e.g. Fundación Valle del Lili) are correctly placed.
    CASE
        WHEN f.latitude IS NULL OR f.longitude IS NULL THEN 'sin coordenadas'
        WHEN
            f.location_method = 'centro del municipio'
            OR (abs(f.latitude - m.latitude) < 0.002 AND abs(f.longitude - m.longitude) < 0.002)
            THEN 'centro del municipio'
        WHEN
            abs(f.latitude - m.latitude) > 0.5 OR abs(f.longitude - m.longitude) > 0.5
            THEN 'lejos del municipio'
        WHEN
            sp.lat5 IS NOT NULL
            OR (
                abs(f.latitude * 60 - round(f.latitude * 60)) < 0.002
                AND abs(f.longitude * 60 - round(f.longitude * 60)) < 0.002
                AND f.location_method IS DISTINCT FROM 'OpenStreetMap (Nominatim)'
            )
            THEN 'punto genérico'
        ELSE 'precisa'
    END AS location_quality,
    f.reps_date
FROM silver.health_facilities AS f
LEFT JOIN silver.national_municipalities AS m
    ON f.municipality_code = m.municipality_code
LEFT JOIN shared_points AS sp
    ON round(f.latitude, 5) = sp.lat5 AND round(f.longitude, 5) = sp.lon5
ORDER BY f.facility_id;

-- Installed beds per municipality, for every catalog municipality (0 sites -> 0 beds is a
-- real REPS count, not a missing value). Rates use the 2025 DANE projection.
CREATE OR REPLACE TABLE gold.municipality_capacity AS
SELECT
    m.municipality_code,
    count(f.facility_id) AS facilities_with_beds,
    coalesce(sum(f.registered_beds), 0) AS registered_beds,
    m.population_2025,
    round(coalesce(sum(f.registered_beds), 0) * 10000.0 / m.population_2025, 2)
        AS beds_per_10k_2025,
    max(f.reps_date) AS reps_date
FROM gold.municipalities AS m
LEFT JOIN gold.health_facilities AS f
    ON m.municipality_code = f.municipality_code
GROUP BY m.municipality_code, m.population_2025
ORDER BY m.municipality_code;
