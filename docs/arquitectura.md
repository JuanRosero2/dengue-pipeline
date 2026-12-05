# Arquitectura y decisiones de diseño

## Flujo

```mermaid
flowchart TB
  subgraph Extraer["Extraer (Python · src/dengue_pipeline/extract)"]
    A["bulletin.py<br/>pdfplumber"]
    S["sivigila.py<br/>polars"]
    I["ideam.py<br/>API SoQL"]
  end
  subgraph Bodega["Bodega DuckDB (data/dengue.duckdb)"]
    B[("bronze<br/>tal como llega")]
    P[("silver<br/>limpio y con llaves")]
    O[("gold<br/>listo para usar")]
  end
  A --> B
  S --> B
  I --> B
  B -- "sql/silver/*.sql" --> P
  P -- "sql/gold/*.sql" --> O
  O --> E["data/gold/*.parquet"]
  O -- "quality.py" --> V{"¿verificaciones<br/>en verde?"}
  V -- no --> X["código de salida 1"]
```

### Flujo detallado de datos

De las fuentes externas al producto, con las piezas nuevas del proyecto (historia 2007,
ONI, nowcast, hospitales por sede y gate de retos):

```mermaid
flowchart TD
  subgraph FUENTES["1. Fuentes externas"]
    F1["BES/INS PDF 2026<br/>47 semanas"]
    F2["SIVIGILA microdatos<br/>2007-2025 (.xlsx)"]
    F3["SIVIGILA agregado<br/>wns8-p38i 2022-2024"]
    F4["IDEAM Socrata<br/>lluvia / temp / humedad"]
    F5["Open-Meteo diario<br/>106 municipios"]
    F6["NOAA ONI<br/>El Nino"]
    F7["DANE<br/>DIVIPOLA / MGN / poblacion"]
    F8["SISPRO/REPS<br/>sedes + camas"]
    F9["OSM geocoding"]
    F10["Google News RSS"]
  end

  subgraph BRONZE["2. Bronze: crudo como llega (texto)"]
    B1["bronze.dengue_bulletin<br/>+ bulletin_extraction_audit"]
    B2["microdatos_agregados<br/>casos_municipio_mes<br/>hospitalizados_sede_mes<br/>hospitalizados_sede_origen_anio"]
    B3["bronze.ideam_daily_*<br/>precip / temp / humedad"]
    B4["bronze.climate_daily<br/>+ climate_priority"]
    B5["bronze.enso_monthly"]
    B6["bronze.divipola* / mgn_*<br/>dane_population / sispro_facilities<br/>osm_geocoding / aliases"]
    B7["bronze.bulletins_current<br/>+ bulletin_entity_aliases"]
  end

  subgraph SILVER["3. Silver: tipado, codigos y reglas"]
    S1["sivigila_cases / definition_flags<br/>weekly_cases / weekly_onset_cases"]
    S2["bulletin_cumulative_cases<br/>bulletin_weekly_cases"]
    S3["climate_daily<br/>climate_priority_municipalities"]
    S4["ideam_daily_precipitation/temp/hum<br/>quality flags + weekly aggregates<br/>aliases + coverage"]
    S5["enso_monthly"]
    S6["divipola / municipalities<br/>population_projections<br/>health_facilities"]
    S7["bulletins_current<br/>entidad -> codigo"]
  end

  subgraph GOLD["4. Gold: tablas listas"]
    G1["weekly_dengue_signal<br/>(serie semanal del piloto)"]
    G2["municipality_monthly_cases 2016-2025<br/>municipality_monthly_cases_history 2007-2025"]
    G3["municipality_monthly_climate<br/>municipality_monthly_ideam"]
    G4["municipalities / municipality_population<br/>health_facilities / municipality_capacity"]
    G5["facility_monthly_hospitalizations<br/>facility_catchment / facility_catchment_area<br/>municipality_hospital_split"]
    G6["bulletin_2026_entities<br/>entity_week_cases<br/>(measure + geography_basis + cases_nowcast)"]
    G7["reporting_delay_curve / bulletin_nowcast<br/>case_definition_comparison<br/>rainfall_case_lag / upgd_case_summary<br/>municipality/entity_week_cases"]
  end

  subgraph MODEL["5. Modelos y evaluacion"]
    M1["forecast_monthly<br/>baselines T08 (delay 0/1)"]
    M2["models_monthly<br/>Poisson / LightGBM / Tweedie (opcional)<br/>+ feature importance"]
    M3["forecast_entities<br/>Poisson / LightGBM / ensamble / Chronos<br/>eval A (2024-25) y B (2026)<br/>entity_scores / entity_forecast / shares"]
    M4["facility_forecast<br/>entidad -> municipio -> hospitalizacion -> sede"]
    M5["model_eval<br/>MAE / WAPE / MASE / sesgo<br/>bandas / alertas"]
  end

  subgraph PRODUCT["6. Producto web"]
    P1["data.js / period.js"]
    P2["forecast.js / bulletin.js"]
    P3["catchment.js / nearby.js"]
    P4["news.js"]
    P5["index.html<br/>mapa / fichas / reportes"]
  end

  Q["quality.run_checks<br/>+ scripts/gate.py (10 retos)"]

  F1 --> B1 --> S2 --> G6
  F1 --> B7 --> S7 --> G6
  F2 -->|aggregate-sivigila| B2 --> S1
  F3 --> B2
  F4 --> B3 --> S4
  F5 --> B4 --> S3
  F6 --> B5 --> S5
  F7 --> B6 --> S6
  F8 --> B6
  F9 --> B6

  S1 --> G2
  S1 --> G7
  S2 --> G6
  S2 --> G7
  S3 --> G3
  S4 --> G3
  S4 --> G7
  S5 --> M2
  S5 --> M3
  S6 --> G1
  S6 --> G4
  S6 --> G5
  G1 --> M1
  G2 --> M1
  G2 --> M2
  G3 --> M2
  G2 --> M3
  G6 --> M3
  M1 --> M2
  M2 --> M3
  M3 --> M4

  M1 --> P1
  M2 --> P1
  M3 --> P2
  M4 --> P2
  G5 --> P3
  F10 --> P4

  B1 -. auditoria .-> Q
  S1 -.-> Q
  G1 -.-> Q
  G5 -.-> Q
  G6 -.-> Q
  Q -.-> P5
  P1 --> P5
  P2 --> P5
  P3 --> P5
  P4 --> P5
```

**Cómo leerlo.**

- **Bronze** guarda los datos sin transformar (CSV/Parquet/XLSX cargados como texto).
- **Silver** tipa, rellena códigos DIVIPOLA, resuelve alias, define qué es un caso y calcula
  series semanales/mensuales y banderas de calidad de lluvia.
- **Gold** es lo consumible: casos, clima, población, hospitales, área de influencia, reparto
  municipio → hospital, boletines 2026 y series continuas con `measure`/`geography_basis` y
  nowcast.
- **Modelos** comparan baselines vs Poisson/LightGBM/Tweedie/ensamble, eligen con A y verifican
  con B; de ahí salen `entity_forecast`, `municipal_shares` y `facility_forecast`.
- **Producto** exporta todo a `web/demo/*.js`; todas las cifras pasan por `period.js`.
- **Calidad/gate** corre sobre el almacén y verifica los 10 retos (`make gate`).

## Decisiones

### DuckDB como base de datos

| Alternativa | Por qué no, para este caso |
|---|---|
| SQLite | Pensada para aplicaciones (OLTP), no para análisis; no lee Parquet/Excel con SQL |
| PostgreSQL | Necesita servidor o Docker; no corre en un notebook en la nube |
| Solo pandas/polars | El reto pide una base de datos; SQL es lo más transferible |
| BigQuery / Snowflake | Cuentas en la nube y no son open source |
| Spark | Hecho para clusters; estos datos caben en un portátil |

DuckDB es un solo archivo, sin servidor, rápido para análisis, lee CSV, Parquet y JSON
directamente y consulta DataFrames de Python por nombre. Limitación: un solo proceso
escribe a la vez. Para una hackathon da igual.

### marimo en vez de Jupyter / Colab

* **Reactivo:** cambiar una celda vuelve a ejecutar las que dependen de ella. No hay
  "estado escondido" ni resultados viejos en pantalla: ideal para enseñar.
* **Archivos `.py`:** se versionan con git como cualquier código, pasan por `ruff` y se
  pueden ejecutar como script (así los prueban los tests).
* **Interactivo sin esfuerzo:** botones, deslizadores, interruptores, PDF embebido.
* **Se puede correr en la nube** con molab, en local con `uv` o en Codespaces.

### Transformaciones en archivos `.sql`

Se pueden leer, revisar y *lintear* (sqlfluff) como cualquier código, y el orden se
controla con el prefijo numérico (`01_`, `02_`…). Es la misma idea de dbt, sin agregar
otra herramienta al taller.

### Bronce = texto

Los CSV se cargan con `all_varchar = true`. Si la librería adivina tipos, `08` se vuelve
`8` y se pierde información. Los tipos se deciden en plata, explícitamente.

### Banderas, no filtros

Los datos dudosos (lluvia imposible, lecturas duplicadas) se **marcan** en plata
(`suspicious_reading`) en vez de borrarse. Borrar es una decisión de análisis y debe quedar
visible y documentada.

### Validar contra el propio documento

Cada boletín se valida contra su fila *Total*. Si la suma de las entidades no coincide,
se perdió una fila al extraer. Es la prueba más barata y efectiva para un PDF.

### Determinismo

La lluvia se convierte a `DECIMAL` (no `DOUBLE`) antes de agregarse: las sumas en
paralelo con `DOUBLE` pueden variar en el último decimal entre ejecuciones, y una tabla
oro que cambia sin que cambien los datos rompe la reproducibilidad.

### Una sola fuente de verdad para el notebook

`notebooks/workshop_facilitator.py` tiene las soluciones; `notebooks/workshop.py` se genera
con `scripts/generate_student_notebook.py`. Una prueba y un hook de pre-commit
verifican que estén sincronizados.

## A dónde crecer

Herramientas que **no** se usan en el piloto para no saturar el taller, pero que
resuelven problemas reales cuando el proyecto crece:

| Necesidad | Herramienta |
|---|---|
| Organizar y documentar muchas transformaciones SQL | [dbt](https://www.getdbt.com/) o [SQLMesh](https://sqlmesh.com/) |
| Correr el pipeline cada semana, con reintentos y alertas | [Dagster](https://dagster.io/), [Prefect](https://www.prefect.io/), [Airflow](https://airflow.apache.org/) |
| Validar esquemas y reglas de calidad | [Pandera](https://pandera.readthedocs.io/), [Great Expectations](https://greatexpectations.io/) |
| Tablas difíciles en PDF | [Camelot](https://camelot-py.readthedocs.io/), `pdfplumber.extract_words()` |
| Cruzar estaciones con municipios por coordenadas | Extensión `spatial` de DuckDB |
| Publicar un tablero | [Streamlit](https://streamlit.io/), o el mismo notebook con `marimo run` |
