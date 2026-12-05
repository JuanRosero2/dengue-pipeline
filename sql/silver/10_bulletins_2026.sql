-- Silver INS bulletins of the current year (task T03): cumulative dengue cases by the
-- territorial entity of the bulletin. Department rows exclude their districts (the
-- Valle del Cauca row excludes Cali and Buenaventura).

CREATE OR REPLACE TABLE silver.bulletin_entity_aliases AS
SELECT
    normalize_name(nombre_boletin) AS entity_key,
    nullif(trim(codigo), '') AS entity_code,
    tipo AS entity_type
FROM bronze.bulletin_entity_aliases;

CREATE OR REPLACE TABLE silver.bulletins_current AS
WITH rows AS (
    SELECT
        cast(bulletin_year AS INTEGER) AS bulletin_year,
        cast(bulletin_week AS INTEGER) AS bulletin_week,
        cast(file_week AS INTEGER) AS file_week,
        territorial_entity,
        -- "Santiago de Cali D. E.", "Archipiélago de San Andrés y" -> plain name.
        normalize_name(
            regexp_replace(territorial_entity, '\s+(D\.\s*[ET]\.|y)$', '')
        ) AS entity_key,
        cast(total_cases AS INTEGER) AS cumulative_cases,
        cast(warning_signs_pct AS DOUBLE) AS warning_signs_pct,
        cast(severe_pct AS DOUBLE) AS severe_pct,
        try_cast(expected_cases AS INTEGER) AS expected_cases,
        try_cast(observed_cases AS INTEGER) AS observed_cases
    FROM bronze.bulletins_current
),

departments AS (
    SELECT DISTINCT
        department_code,
        normalize_name(department_name) AS entity_key
    FROM silver.national_municipalities
)

SELECT
    r.*,
    coalesce(a.entity_code, d.department_code) AS entity_code,
    coalesce(a.entity_type, CASE WHEN d.department_code IS NOT NULL THEN 'departamento' END)
        AS entity_type
FROM rows AS r
LEFT JOIN silver.bulletin_entity_aliases AS a ON r.entity_key = a.entity_key
LEFT JOIN departments AS d ON r.entity_key = d.entity_key;
