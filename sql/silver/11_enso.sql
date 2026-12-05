-- Silver El Niño index (ONI, NOAA CPC): one value per centre month.

CREATE OR REPLACE TABLE silver.enso_monthly AS
SELECT
    cast(month_start AS DATE) AS month_start,
    season,
    try_cast(oni_total_c AS DOUBLE) AS oni_total_c,
    try_cast(oni_anom_c AS DOUBLE) AS oni_anom_c
FROM bronze.enso_monthly;
