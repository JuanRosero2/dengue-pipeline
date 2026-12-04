-- Silver health facilities (task T06): SISPRO/REPS sites with installed beds.
-- Coded values follow the layer domains saved in data/reference/hospitales/manifiesto.json.

CREATE OR REPLACE TABLE silver.health_facilities AS
SELECT
    trim(codigohabilitacion) AS facility_id,
    trim(codigoprestador) AS provider_id,
    trim(nombreprestador) AS provider_name,
    trim(nombre) AS facility_name,
    dane_code(codigodepartamento, 2) AS department_code,
    dane_code(codigomunicipio, 5) AS municipality_code,
    CASE naturalezajuridica
        WHEN '1' THEN 'pública'
        WHEN '2' THEN 'privada'
        WHEN '3' THEN 'mixta'
    END AS ownership_type,
    CASE nivelatencion
        WHEN '1' THEN 'I'
        WHEN '2' THEN 'II'
        WHEN '3' THEN 'III'
    END AS care_level,
    CASE tiposede
        WHEN '1' THEN 'principal'
        WHEN '2' THEN 'sede'
    END AS site_type,
    ese = '1' AS is_ese,
    indicadorhabilitacion = '1' AS is_enabled,
    CASE tipozona
        WHEN '1' THEN 'urbana'
        WHEN '2' THEN 'rural'
    END AS zone_type,
    trim(direccion) AS address,
    CASE metodoubicacion
        WHEN '1' THEN 'dirección (automática)'
        WHEN '2' THEN 'dirección (manual)'
        WHEN '3' THEN 'sitio de interés'
        WHEN '4' THEN 'centro del municipio'
    END AS location_method,
    try_cast(coordy AS DOUBLE) AS latitude,
    try_cast(coordx AS DOUBLE) AS longitude,
    try_cast(camas AS INTEGER) AS registered_beds,
    try_cast(salas AS INTEGER) AS registered_rooms,
    try_cast(ambulancias AS INTEGER) AS registered_ambulances,
    -- FechaREPS is epoch milliseconds (UTC midnight of the REPS cut).
    cast(make_timestamp(try_cast(fechareps AS BIGINT) * 1000) AS DATE) AS reps_date
FROM bronze.sispro_facilities;
