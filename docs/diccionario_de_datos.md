# Diccionario de datos · `gold.weekly_dengue_signal`

Una fila por **entidad territorial** y **semana epidemiológica**. Se exporta a
`data/gold/weekly_dengue_signal.parquet` (y `.csv`; el CSV se genera al correr el pipeline
y no está versionado). Las columnas van en el mismo orden que en la tabla.

**Llave:** `territorial_entity` + `epi_year` + `epi_week` (única, verificada en cada ejecución).

| Columna | Tipo | Descripción |
|---|---|---|
| `territorial_entity` | texto | Como la reporta el INS: departamento o distrito (Santiago de Cali, Barranquilla y Buenaventura van aparte de su departamento) |
| `entity_type` | texto | `departamento` o `distrito` |
| `department_code` | texto | Código DIVIPOLA del departamento, 2 dígitos (`08`, `76`) |
| `epi_year` | entero | Año **epidemiológico** (puede diferir del calendario en los bordes del año) |
| `epi_week` | entero | Semana epidemiológica, 1 a 52 o 53 (domingo a sábado) |
| `week_start` | fecha | Domingo en que empieza la semana |
| `bulletin_cumulative_cases` | entero | Casos **acumulados en el año** hasta esa semana, según el Boletín Epidemiológico Semanal. Solo las semanas con boletín cargado |
| `mean_precipitation_mm` | decimal (`DOUBLE`, 2 decimales) | Lluvia total de la semana por estación, promediada entre las estaciones de la entidad (mm) |
| `stations_with_data` | entero | Estaciones del IDEAM con al menos un día de dato esa semana |
| `suspicious_days` | entero | Días-estación marcados como sospechosos (más de 144 lecturas o más de 300 mm) |
| `sivigila_cases` | entero | Casos de dengue (eventos 210 y 220) notificados esa semana según SIVIGILA, sin descartados. Solo años cerrados; vacío en el año en curso |
| `sivigila_severe_cases` | entero | Solo dengue grave (evento 220) |
| `case_source` | texto | `sivigila`, `bulletin` o vacío: de dónde salen los casos de esa fila |

## Valores ausentes

Con los datos del piloto (750 filas):

* `mean_precipitation_mm`, `stations_with_data` y `suspicious_days` quedan vacíos (`NULL`)
  cuando ninguna estación de la entidad reportó esa semana: 164 filas. Nunca valen 0
  estaciones; el mínimo es 1.
* `sivigila_cases` y `sivigila_severe_cases` valen `0` (no vacío) en las semanas de años
  cerrados sin casos, y quedan vacíos en todo el año en curso (las 225 filas de 2026).
* `bulletin_cumulative_cases` solo tiene valor en 10 filas: 5 entidades × las semanas 26 y 27
  de 2026.
* `case_source` es `sivigila` en 525 filas, `bulletin` en 10 y vacío en 215: las semanas de
  2026 sin boletín cargado no tienen ninguna fuente de casos.

## Advertencias

* `sivigila_cases` y `bulletin_cumulative_cases` **no son comparables directamente**:
  uno es semanal y el otro acumulado (ver `RETOS.md` #2).
* La lluvia incluye días sospechosos: están contados, no excluidos (ver `RETOS.md` #6).
* Si `data/raw/sivigila/ORIGEN.txt` dice `SINTETICO`, `sivigila_cases` no es real.

## Tablas intermedias (capa plata)

| Tabla | Grano |
|---|---|
| `silver.divipola` | Municipio (código de 5 dígitos, nombre normalizado, coordenadas) |
| `silver.territorial_entities` | Entidad territorial del piloto |
| `silver.municipality_entity` | Municipio → entidad territorial (resuelve los distritos) |
| `silver.sivigila_cases` | Caso individual con códigos y fechas limpias |
| `silver.sivigila_weekly_cases` | Entidad × semana |
| `silver.ideam_municipality_aliases` | Nombre de municipio como lo escribe el IDEAM → código DIVIPOLA |
| `silver.ideam_daily_precipitation` | Estación × día, con código DIVIPOLA y bandera `suspicious_reading` |
| `silver.ideam_weekly_precipitation` | Entidad × semana |
| `silver.bulletin_cumulative_cases` | Entidad del boletín × semana del boletín |

## Geografía nacional (tarea T05)

Independiente de `gold.weekly_dengue_signal`. Se exporta a `data/gold/` (el Parquet está
versionado; el CSV se genera al correr el pipeline). Origen: `docs/fuentes.md`, sección 6.

### `gold.municipalities`

Una fila por entidad del catálogo DIVIPOLA (1 122). **Llave:** `municipality_code`.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipality_code` | texto | Código DIVIPOLA de 5 dígitos, con ceros a la izquierda (`05001`). Coincide con `MPIO_CDPMP` del GeoJSON |
| `municipality_name` | texto | Nombre oficial, como lo publica el DANE (`SANTIAGO DE CALI`) |
| `department_code` | texto | Código del departamento, 2 dígitos (`11` es Bogotá D.C.) |
| `department_name` | texto | Nombre del departamento según DIVIPOLA |
| `territory_type` | texto | `Municipio`, `Área no municipalizada` o `Isla` |
| `latitude`, `longitude` | decimal | Punto de referencia del DANE (WGS84). No representa todo el territorio |
| `has_boundary` | booleano | Tiene polígono en `mgn2025_municipios.geojson` (hoy: todos) |
| `boundary_version_year` | entero | Año de versión del polígono en el MGN (2024 o 2025) |
| `population_2025` | entero | Población total proyectada para 2025 (serie PPED 2018-2042) |

### `gold.municipality_population`

Una fila por municipio del catálogo y año, de 2005 a 2042 (42 623 filas).
**Llave:** `municipality_code` + `year`.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipality_code` | texto | Código DIVIPOLA de 5 dígitos |
| `year` | entero | Año calendario de la proyección |
| `population_total` | entero | Población total proyectada. `NULL` si el municipio no existía ese año |
| `population_urban` | entero | Cabecera municipal |
| `population_rural` | entero | Centros poblados y rural disperso |
| `urban_share` | decimal | `population_urban / population_total`, 4 decimales |
| `projection_series` | texto | `DANE PPED 2018-2042 (CNPV 2018)` o `DANE 2005-2017 (serie anterior)` |

Valores ausentes: 17 filas con `population_total` vacío (municipios aún no creados, ver
`docs/fuentes.md`). Los años que no aparecen en los archivos del DANE no tienen fila (por
ejemplo, 27493 en 2005-2017).

### Archivos para el mapa

`data/reference/geografia/mgn2025_municipios.geojson` y `mgn2025_departamentos.geojson`:
`FeatureCollection` en WGS84 (EPSG:4326), ordenadas por código. Propiedades: `MPIO_CDPMP`,
`DPTO_CCDGO`, `MPIO_CNMBRE`, `MPIO_TIPO`, `MPIO_NANO` (municipios) y `DPTO_CCDGO`,
`DPTO_CNMBRE`, `DPTO_NANO` (departamentos). Se unen a las tablas por código, nunca por
nombre. **Formato provisional hasta que T13 defina el contrato del mapa.**

### Tablas intermedias (capa plata)

| Tabla | Grano |
|---|---|
| `silver.national_municipalities` | Municipio del catálogo nacional, tipado y con coordenadas decimales |
| `silver.mgn_municipalities` | Polígono municipal (atributos y si tiene geometría) |
| `silver.mgn_departments` | Polígono departamental |
| `silver.population_projections` | Municipio × año × área (`total`, `urban`, `rural`), con la serie de origen |

## Hospitales (tarea T06)

Fuente: REPS vía SISPRO, corte 2023 (`docs/fuentes.md`, sección 7). Se exporta a
`data/gold/health_facilities.*` y `data/gold/municipality_capacity.*`.

### `gold.health_facilities`

Una fila por sede con camas instaladas (1 819). **Llave:** `facility_id`.

| Columna | Tipo | Descripción |
|---|---|---|
| `facility_id` | texto | Código de habilitación de la sede (12 dígitos) |
| `provider_id` | texto | Código del prestador (10 dígitos); un prestador puede tener varias sedes |
| `provider_name`, `facility_name` | texto | Nombre del prestador y de la sede, como en REPS |
| `municipality_code`, `municipality_name`, `department_code` | texto | Ubicación DIVIPOLA (se une con `gold.municipalities`) |
| `ownership_type` | texto | `pública`, `privada` o `mixta` |
| `care_level` | texto | Nivel de atención `I`, `II` o `III`; vacío en 824 sedes |
| `site_type` | texto | `principal` o `sede` |
| `is_ese` | booleano | Empresa Social del Estado |
| `zone_type` | texto | `urbana` o `rural` |
| `address` | texto | Dirección registrada |
| `registered_beds` | entero | **Camas instaladas** en REPS. No son camas disponibles ni operativas |
| `registered_rooms`, `registered_ambulances` | entero | Salas y ambulancias registradas |
| `latitude`, `longitude` | decimal | Coordenadas WGS84 |
| `location_method` | texto | Método declarado por la fuente (puede estar vacío) |
| `location_quality` | texto | `precisa`, `centro del municipio`, `lejos del municipio`, `punto genérico` o `sin coordenadas`, calculado comparando con el punto DIVIPOLA. `punto genérico`: coordenada que comparten 5 o más sedes de al menos 3 prestadores (punto de referencia de la ciudad) o redondeada a minutos de arco en ambos ejes (valor de nomenclátor, no de dirección). En el mapa, solo `precisa` ubica la sede misma; las demás aparecen en el listado como «Ubicación exacta pendiente» |
| `reps_date` | fecha | Fecha de corte del registro |

### `gold.municipality_capacity`

Una fila por municipio del catálogo (1 122). `facilities_with_beds` y `registered_beds`
valen 0 cuando REPS no registra sedes con camas (261 municipios): es un conteo real, no
un dato faltante. `beds_per_10k_2025` divide las camas instaladas por la población 2025.

## Clima mensual (tarea T04)

### `gold.municipality_monthly_climate`

Una fila por municipio prioritario y mes calendario, de 2016-01 a 2025-12 (120 meses por
municipio). **Llave:** `municipality_code` + `month_start`. Origen: `docs/fuentes.md`, sección 8.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipality_code` | texto | Código DIVIPOLA de 5 dígitos |
| `year`, `month` | entero | Año y mes calendario (no semanas epidemiológicas) |
| `month_start` | fecha | Primer día del mes |
| `priority_rank` | entero | Puesto del municipio por casos de dengue 2022-2024 (1 = más casos) |
| `days_in_data`, `days_in_month` | entero | Días con registro y días del mes |
| `precipitation_mm` | decimal | Lluvia **acumulada** del mes (mm). Vacía si falta algún día |
| `rainy_days` | entero | Días con al menos 1 mm |
| `mean_temperature_c` | decimal | Promedio de la temperatura media diaria (°C) |
| `relative_humidity_pct` | decimal | Promedio de la humedad relativa media diaria (%) |
| `grid_elevation_m` | decimal | Altura de la celda de reanálisis usada (m) |
| `climate_source` | texto | `Open-Meteo (reanálisis, punto DIVIPOLA)` |

Los municipios que no están entre los prioritarios no tienen filas: en el producto deben
mostrarse como "sin datos climáticos", nunca con ceros.

## Casos y hospitalizaciones mensuales (tareas T01 y T02)

### `gold.municipality_monthly_cases`

Una fila por municipio del catálogo (1 122) y mes, de 2016-01 a 2025-12 (120 meses),
construida con los microdatos del INS. **Llave:** `municipality_code` + `month_start`.
Origen: `docs/fuentes.md`, sección 10.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipality_code`, `department_code` | texto | Códigos DIVIPOLA (municipio de **ocurrencia**) |
| `year`, `month`, `month_start` | entero / fecha | Mes calendario de **inicio de síntomas** |
| `dengue_cases` | entero | Casos de dengue (evento 210) |
| `severe_dengue_cases` | entero | Casos de dengue grave (evento 220) |
| `total_cases` | entero | Suma de ambos eventos |
| `hospitalized_cases` | entero | Casos marcados como hospitalizados (`pac_hos = 1`), en el mes de inicio de síntomas |
| `population` | entero | Población DANE del año (T05); vacía si el municipio no existía |
| `incidence_per_100k` | decimal | `total_cases` por 100 000 habitantes |
| `case_source` | texto | `SIVIGILA microdatos (mes de inicio de síntomas, ocurrencia)` |

En años cerrados, 0 casos es un conteo real. No son pacientes por hospital.

### `gold.facility_monthly_hospitalizations`

Una fila por sede notificadora y mes de hospitalización con al menos un hospitalizado
(65 218 filas, 3 066 sedes, 432 336 hospitalizados, 2016-2025).
**Llave:** `facility_id` + `month_start`.

| Columna | Tipo | Descripción |
|---|---|---|
| `facility_id` | texto | Código de 12 dígitos (`cod_pre` + `cod_sub`), igual a `gold.health_facilities.facility_id` |
| `month_start`, `year`, `month` | fecha / entero | Mes de la fecha de hospitalización (`fec_hos`) |
| `dengue_hospitalized`, `severe_dengue_hospitalized`, `total_hospitalized` | entero | Hospitalizados notificados por la sede |
| `facility_name`, `provider_name`, `registered_beds` | texto / entero | Datos REPS de la sede, si está entre las sedes con camas |
| `municipality_code` | texto | Municipio de la sede (REPS o los 5 primeros dígitos del código) |
| `in_reps_with_beds` | booleano | La sede está en `gold.health_facilities` (88,5 % de los hospitalizados) |

Un mes sin fila significa que la sede no notificó hospitalizados ese mes. Son
**hospitalizaciones notificadas por la sede**, no ingresos confirmados ni camas ocupadas.

## Situación 2026 (tarea T03)

### `gold.bulletin_2026_entities`

Una fila por entidad territorial del boletín (32 departamentos, 5 distritos, "Exterior" y el
total nacional) y boletín de fin de mes de 2026 (11 cortes, semanas 4 a 47).
**Llave:** `file_week` + `entity_code` (el total y "Exterior" no tienen código).

| Columna | Tipo | Descripción |
|---|---|---|
| `bulletin_year` | entero | 2026 |
| `file_week` | entero | Semana epidemiológica del boletín (nombre del archivo) |
| `bulletin_week` | entero | Semana impresa en el título de la tabla de dengue |
| `week_label_mismatch` | booleano | Las dos semanas difieren (archivo 16 = "semana 15") |
| `cutoff_date` | fecha | Sábado en que termina `file_week` |
| `territorial_entity` | texto | Nombre como lo imprime el boletín |
| `entity_code` | texto | DIVIPOLA: 2 dígitos para departamentos, 5 para distritos (`76001` Cali) |
| `entity_type` | texto | `departamento`, `distrito`, `exterior` o `total` |
| `cumulative_cases` | entero | Casos notificados acumulados en 2026 hasta el corte |
| `cases_since_previous_cutoff` | entero | Diferencia con el corte anterior de la misma entidad; puede ser negativa por reclasificaciones |
| `warning_signs_pct`, `severe_pct` | decimal | Porcentaje de dengue con signos de alarma y de dengue grave |

Los departamentos **no incluyen** sus distritos: para el total del Valle del Cauca hay que
sumar Valle, Cali y Buenaventura.


### `gold.facility_catchment` (área de influencia, tarea T07)

De dónde vienen los hospitalizados por dengue que notificó cada sede: una fila por sede,
periodo (cada año 2016-2025 y el total `2016-2025`), base de origen (`ocurrencia` o
`residencia`) y municipio de origen. **Llave:** `facility_id` + `period` + `origin_basis` +
`origin_municipality_code`.

| Columna | Tipo | Descripción |
|---|---|---|
| `facility_id` | texto | Sede notificadora (12 dígitos), igual a `gold.health_facilities.facility_id` |
| `facility_name`, `provider_name`, `registered_beds` | texto / entero | Datos REPS, si la sede tiene camas |
| `facility_municipality_code` | texto | Municipio de la sede |
| `in_reps_with_beds` | booleano | La sede está entre las 1 819 sedes con camas |
| `period`, `year` | texto / entero | Año de hospitalización, o `2016-2025` (con `year` vacío) |
| `origin_basis` | texto | `ocurrencia` (donde se infectó, la base de los pronósticos) o `residencia` |
| `origin_municipality_code`, `origin_municipality_name` | texto | Municipio de origen del paciente |
| `origin_in_catalog` | booleano | Falso para casos importados (`01…`) o municipios desconocidos (`…000`) |
| `same_municipality` | booleano | El paciente era del mismo municipio de la sede |
| `hospitalized` | entero | Hospitalizados notificados por la sede con ese origen |
| `share_of_facility` | decimal | Parte de los hospitalizados de la sede que vienen de ese origen |
| `share_of_origin` | decimal | Parte de los hospitalizados del municipio de origen que notificó esta sede: **la proporción histórica para repartir un pronóstico municipal entre hospitales (T12)** |
| `small_count` | booleano | Menos de 5 hospitalizados: ocultar en vistas públicas |

Es la sede que **notificó**; casi siempre es la que internó al paciente, pero puede haber
remisiones. Las participaciones suman 1 por sede y por municipio de origen (control de
calidad "Área de influencia por hospital").

### `gold.facility_catchment_area` (área del 80 %, camino A)

El área de alcance de cada hospital: los municipios que suman el **80 %** de sus
hospitalizados, ordenados de más a menos e incluyendo el que cruza el 80 %. Sale de
`gold.facility_catchment` con estas decisiones:

* **Años de hospitalización 2023-2025.** Las sedes abren, cierran y cambian; sumar desde
  2016 describiría una red que ya no existe.
* **Municipio de ocurrencia**, la misma base de los pronósticos. Se excluyen los casos
  importados y los municipios desconocidos.
* **Solo sedes con camas** (`gold.health_facilities`), las que el mapa puede ubicar.

Una fila por sede con camas y municipio del que recibió hospitalizados (10 328 filas, 1 237
sedes; 745 con datos suficientes). **Llave:** `facility_id` + `origin_municipality_code`.

| Columna | Tipo | Descripción |
|---|---|---|
| `facility_id`, `facility_name`, `facility_municipality_code`, `care_level`, `registered_beds` | texto / entero | Datos REPS de la sede |
| `latitude`, `longitude` | decimal | Ubicación de la sede (ver `location_quality` en `gold.health_facilities`) |
| `origin_municipality_code`, `origin_municipality_name` | texto | Municipio de ocurrencia de los pacientes |
| `origin_rank` | entero | Puesto del municipio en la sede (1 = el que más pacientes envía; en empate, el menor código) |
| `hospitalized` | entero | Hospitalizados de ese municipio notificados por la sede, 2023-2025 |
| `facility_hospitalized` | entero | Total de hospitalizados de la sede, 2023-2025 |
| `share_of_facility`, `cumulative_share` | decimal | Parte de los pacientes de la sede, sola y acumulada en orden de `origin_rank` |
| `in_catchment` | booleano | El municipio está dentro del área del 80 % |
| `enough_data` | booleano | La sede tiene al menos 20 hospitalizados; si no, el mapa dice "sin datos suficientes" |
| `small_count` | booleano | Menos de 5 hospitalizados: ocultar en vistas públicas |

En pantalla: "Según pacientes registrados". Ejemplo: el área de la Clínica Infantil Club Noel
(Cali) es Cali, Candelaria y Jamundí (3 958 de 4 725 hospitalizados). En 416 de los 745
hospitales con datos suficientes, el área es solo su propio municipio. El control de calidad
"Área del 80 % por hospital" verifica que cada área llegue al 80 % y no incluya municipios de
más.

### `gold.municipality_hospital_split` (reparto municipio → hospital, caminos A y B)

A qué hospitales van los pacientes de cada municipio. Sirve para pasar del pronóstico
municipal a pacientes por hospital: pacientes esperados del hospital *h* = Σ casos esperados
del municipio *m* × `weight`(*m*, *h*). **Todos** los municipios del catálogo tienen reparto
y sus pesos suman 1, así que ningún paciente se cuenta dos veces ni se pierde (control de
calidad crítico "Reparto municipio -> hospital").

* **`según pacientes registrados` (camino A):** municipios con al menos 10 hospitalizados en
  sedes con camas en 2023-2025 (706 municipios). El peso es la parte de esos pacientes que
  notificó cada sede. Con varios hospitales en la misma ciudad decide la historia real, no
  la distancia.
* **`estimado` (camino B):** el resto (416 municipios). Los 3 hospitales con camas más
  cercanos en línea recta, con peso proporcional a camas ÷ (km + 5)². Los 5 km evitan que
  un hospital en el mismo punto se lleve todo. Las sedes sin coordenadas o lejos de su
  municipio usan el punto del municipio.

**Llave:** `municipality_code` + `facility_id`.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipality_code`, `municipality_name`, `department_code` | texto | Municipio de los pacientes |
| `facility_id`, `facility_name`, `facility_municipality_code`, `registered_beds` | texto / entero | Sede con camas |
| `method` | texto | `según pacientes registrados` o `estimado` |
| `hospitalized`, `municipality_hospitalized` | entero | Solo camino A: pacientes del municipio en la sede y en todas las sedes con camas |
| `distance_km` | decimal | Distancia en línea recta del municipio a la sede (no es la ruta) |
| `weight` | decimal | Parte de los pacientes del municipio que va a la sede; suma 1 por municipio |
| `facility_rank` | entero | 1 = la sede que más pacientes recibe |

El reparto usa todas las sedes con camas de REPS. Algunas no notificaron casos en 2025 y por
eso no aparecen como hospital en el mapa; la web lo indica.

## Ubicación de sedes con OpenStreetMap

`data/reference/hospitales/geocodificacion_osm.csv` (versionado; se crea con
`uv run python -m dengue_pipeline.extract.geocode`, requiere internet). Cubre las sedes
con camas que REPS ubica en el centro de su municipio, lejos de él o sin coordenadas.

Para cada una se busca en Nominatim (OpenStreetMap), primero por nombre y luego por
dirección. Solo se acepta un resultado de calle, edificio o lugar con nombre
(`place_rank` ≥ 26) **que caiga dentro del polígono MGN 2025 de su propio municipio**.
Cuando se acepta, `silver.health_facilities` usa ese punto, y `location_method` dice
`OpenStreetMap (Nominatim)`. Las demás sedes conservan su punto de REPS y el mapa las marca
como "ubicación aproximada".

| Columna | Descripción |
|---|---|
| `facility_id`, `municipality_code` | Sede y su municipio |
| `status` | `ubicada`, `fuera del municipio` (OSM la ubicó en otro municipio: se descarta) o `sin resultado` |
| `latitude`, `longitude` | Punto aceptado (WGS84), vacío si no se ubicó |
| `query`, `osm_name` | Consulta usada y nombre que devolvió OpenStreetMap |
| `geocoded_at` | Fecha de la consulta |

Licencia de los puntos: ODbL, © colaboradores de OpenStreetMap.

## Pronóstico por departamento y distrito (`data/gold/forecasts/`)

Lo genera `dengue_pipeline.forecast_entities`; ver `docs/evaluacion_modelos.md`.

| Archivo | Contenido |
|---|---|
| `entity_bulletin_months.parquet` | `entity`, `month_start`, `cases`: casos de 2026 por entidad y mes, tomados de los boletines y escalados a los días del mes |
| `entity_scores.parquet` | MAE, RMSE, WAPE, sesgo y MASE por evaluación (A: 2024-2025; B: 2026), horizonte y modelo |
| `entity_forecast.parquet` | Pronóstico por entidad y mes objetivo, con horizonte, modelo, razones del rango del 80 % (`low_ratio`, `high_ratio`) y estado |
| `municipal_shares.parquet` | Parte de cada municipio en los casos de su entidad (2023-2025) y su tasa de hospitalización |
| `entity_summary.json` | Resumen por horizonte (modelo elegido, errores, línea base, cobertura del rango) y error del reparto municipal |

Una **entidad** es un departamento sin sus distritos, o un distrito (Barranquilla,
Cartagena, Santa Marta, Cali, Buenaventura). En la web, cada departamento suma sus
distritos.

### Clima de 2026 y error por entidad

| Archivo | Contenido |
|---|---|
| `data/raw/clima/openmeteo_diario_2026.parquet` | Clima diario de Open-Meteo (lluvia, temperatura y humedad) del 1 de enero al 30 de noviembre de 2026 en los 106 municipios prioritarios, con las mismas columnas que `openmeteo_diario.parquet`. Lo crea `dengue_pipeline.climate_2026`; su manifiesto es `manifiesto_2026.json`. No entra a `gold.municipality_monthly_climate` (2016-2025): solo lo usa el pronóstico por entidad |
| `data/gold/forecasts/entity_scores_by_entity.parquet` | WAPE del modelo elegido para cada horizonte, por entidad y evaluación (A o B), con los casos reales del periodo |

`entity_scores.parquet` incluye además `wape_peak` (WAPE en los meses epidémicos: valor real
por encima del percentil 90 de la entidad antes del periodo evaluado) y `peak_forecasts`.

`municipal_shares.parquet` también tiene:

- `share_historical`: la parte de 2023-2025.
- `share_source`: de dónde sale `share`. Puede ser `boletín INS 2026`,
  `histórico 2023-2025 (ajustado)` (lo que queda del departamento, repartido por historia) o
  `histórico 2023-2025`.

`data/raw/boletines_2026/municipios_boletin_2026.csv` es la tabla municipal de los boletines
de 2026 (ver `docs/fuentes.md`, sección 12). Se versiona porque es una tabla pública,
pequeña y agregada; los PDF de los que sale quedan en `datasets/boletines/`, que no se sube.
