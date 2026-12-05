-- Silver health facilities (task T06): SISPRO/REPS sites with installed beds.
-- Coded values follow the layer domains saved in data/reference/hospitales/manifiesto.json.

-- Sites REPS placed at the town centre take the OpenStreetMap point when one was found
-- inside their own municipality (bronze.osm_geocoding, see extract/geocode.py).
CREATE OR REPLACE TABLE silver.health_facilities AS
WITH osm AS (
    SELECT
        trim(facility_id) AS facility_id,
        try_cast(latitude AS DOUBLE) AS latitude,
        try_cast(longitude AS DOUBLE) AS longitude
    FROM bronze.osm_geocoding
    WHERE status = 'ubicada'
)

SELECT
    trim(s.codigohabilitacion) AS facility_id,
    trim(s.codigoprestador) AS provider_id,
    trim(s.nombreprestador) AS provider_name,
    trim(s.nombre) AS facility_name,
    dane_code(s.codigodepartamento, 2) AS department_code,
    dane_code(s.codigomunicipio, 5) AS municipality_code,
    CASE s.naturalezajuridica
        WHEN '1' THEN 'pública'
        WHEN '2' THEN 'privada'
        WHEN '3' THEN 'mixta'
    END AS ownership_type,
    CASE s.nivelatencion
        WHEN '1' THEN 'I'
        WHEN '2' THEN 'II'
        WHEN '3' THEN 'III'
    END AS care_level,
    CASE s.tiposede
        WHEN '1' THEN 'principal'
        WHEN '2' THEN 'sede'
    END AS site_type,
    s.ese = '1' AS is_ese,
    s.indicadorhabilitacion = '1' AS is_enabled,
    CASE s.tipozona
        WHEN '1' THEN 'urbana'
        WHEN '2' THEN 'rural'
    END AS zone_type,
    trim(s.direccion) AS address,
    CASE
        WHEN o.facility_id IS NOT NULL THEN 'OpenStreetMap (Nominatim)'
        WHEN s.metodoubicacion = '1' THEN 'dirección (automática)'
        WHEN s.metodoubicacion = '2' THEN 'dirección (manual)'
        WHEN s.metodoubicacion = '3' THEN 'sitio de interés'
        WHEN s.metodoubicacion = '4' THEN 'centro del municipio'
    END AS location_method,
    coalesce(o.latitude, try_cast(s.coordy AS DOUBLE)) AS latitude,
    coalesce(o.longitude, try_cast(s.coordx AS DOUBLE)) AS longitude,
    try_cast(s.camas AS INTEGER) AS registered_beds,
    try_cast(s.salas AS INTEGER) AS registered_rooms,
    try_cast(s.ambulancias AS INTEGER) AS registered_ambulances,
    -- FechaREPS is epoch milliseconds (UTC midnight of the REPS cut).
    cast(make_timestamp(try_cast(s.fechareps AS BIGINT) * 1000) AS DATE) AS reps_date
FROM bronze.sispro_facilities AS s
LEFT JOIN osm AS o
    ON trim(s.codigohabilitacion) = o.facility_id;
