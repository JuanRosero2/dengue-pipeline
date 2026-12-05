# Datasets descargados

> Inventario de las descargas grandes del equipo. Lo que usa el producto y de dónde sale está en
> [`docs/fuentes.md`](../docs/fuentes.md).

Esta carpeta reúne las fuentes crudas y descargas grandes que alimentan el pipeline
nacional. Los archivos descargados **no se versionan** en Git: solo este documento se
mantiene en el repositorio. La regla está en `.gitignore`.

Las copias pequeñas del piloto que usa el taller siguen en `data/raw/` y `data/reference/`
para que los tests y el notebook funcionen sin descargar nada.

## Tabla de datasets

| Dataset | Fuente | Link de descarga | Archivo local | Formato | Cobertura | Estado |
|---|---|---|---|---|---|---|
| Boletín Epidemiológico Semanal (BES) | INS | <https://www.ins.gov.co/buscador-eventos/Paginas/Vista-Boletin-Epidemilogico.aspx> | `datasets/boletines/` | PDF | Semanas de 2026 | Descargado (11 boletines de 2026) |
| SIVIGILA · Dengue (210) | INS | <https://portalsivigila.ins.gov.co/> | `datasets/sivigila/Datos_AAAA_210.xlsx` | XLSX | 2007–2025 | Descargado |
| SIVIGILA · Dengue grave (220) | INS | <https://portalsivigila.ins.gov.co/> | `datasets/sivigila/Datos_AAAA_220.xlsx` | XLSX | 2007–2025 | Descargado |
| SIVIGILA nacional preparado | INS | API Microdatos | `datasets/sivigila/sivigila_dengue_nacional.parquet` | Parquet | 2007–2025 | Generado |
| Lluvia IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/s54a-sgyg.json> | `datasets/ideam/precipitacion/precipitacion_nacional.parquet` | Parquet | Nacional, 2024–2025 | Descargado |
| Temperatura IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/sbwg-7ju4.json> | `datasets/ideam/temperatura/temperatura_nacional.parquet` | Parquet | Nacional, 2024–2025 | Descargado |
| Humedad IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/uext-mhny.json> | `datasets/ideam/humedad/humedad_nacional.parquet` | Parquet | Nacional, 2024–2025 | Descargado |
| Clima histórico (lluvia, temperatura, humedad) | Open-Meteo (ERA5) | <https://archive-api.open-meteo.com/v1/archive> | `datasets/open_meteo/` | Parquet | Nacional | Descargado para 106 municipios (en `data/raw/clima/`) |
| DIVIPOLA | DANE | <https://www.datos.gov.co/resource/gdxc-w37w.json> | `datasets/referencias/divipola_nacional.csv` | CSV | 1.122 municipios | Descargado |
| Entidades territoriales | DANE + INS | derivado de DIVIPOLA | `datasets/referencias/entidades_territoriales_nacional.csv` | CSV | 33 departamentos + 6 distritos | Generado |
| Alias IDEAM → DIVIPOLA | IDEAM + DANE | derivado | `datasets/referencias/alias_municipios_ideam_nacional.csv` | CSV | Inicial | Generado |
| Límites departamentales | DANE MGN 2018 | <https://raw.githubusercontent.com/caticoa3/colombia_mapa/master/co_2018_MGN_DPTO_POLITICO.geojson> | `datasets/geo/departamentos.geojson` | GeoJSON | 33 departamentos | Descargado |
| Límites municipales | DANE MGN 2018 | <https://raw.githubusercontent.com/caticoa3/colombia_mapa/master/co_2018_MGN_MPIO_POLITICO.geojson> | `datasets/geo/municipios.geojson` | GeoJSON | Municipios | Descargado |
| Proyecciones de población | DANE | <https://www.dane.gov.co/files/censo2018/proyecciones-de-poblacion/Municipal/PPED-AreaMun-2018-2042_VP.xlsx> | `datasets/poblacion/proyecciones_poblacion_municipal_2018_2042.xlsx` | XLSX | Municipal, 2018–2042 | Descargado |
| Hospitales y capacidad instalada | REPS · SISPRO (MinSalud) | <https://sig.sispro.gov.co/arcgis_msp/rest/services/Visor/ConsultasSISPRO/MapServer/2> | `data/reference/hospitales/` | CSV | 1.819 sedes con camas, corte 2023 | Descargado |

## Descripciones

### Boletín Epidemiológico Semanal (BES)

PDF semanal del INS con las tablas de casos notificados por entidad territorial. La tabla
de dengue cambia de número, página y lado de la página entre semanas. Se descarga con dos
patrones de URL conocidos y se valida cada boletín contra su fila `Total`.

- **Uso en el pipeline:** casos acumulados del año en curso y señal esperado/observado.
- **Estado:** descargados con `uv run dengue-pipeline download-bulletins`; ver
  `docs/fuentes.md`, sección 11.
- **Trampas:** números partidos por el PDF, formato colombiano (`9 504`, `30,3`), distritos
  reportados aparte de su departamento y acumulados que pueden bajar por reclasificación.

### SIVIGILA · microdatos de dengue y dengue grave

Un registro por caso notificado. El portal publica años cerrados. Los archivos nacionales
se descargan desde la API de SharePoint del portal y se guardan como XLSX; después se
preparan a Parquet para no repetir la descarga.

- **Descarga actual:** 38 archivos (eventos 210 y 220, años 2007–2025), 1.071,7 MB.
- **Parquet preparado:** 1.751.099 filas y 30 columnas, 32,0 MB.
- **Columnas relevantes:** `cod_eve`, `semana`, `ano`, `cod_dpto_o`, `cod_mun_o`,
  `cod_dpto_r`, `cod_mun_r`, `cod_dpto_n`, `cod_mun_n`, `fec_not`, `ini_sin`, `tip_cas`,
  `ajuste`, `pac_hos`, `con_fin`, `cod_pre`, `cod_sub`, `nombre_upgd`.
- **Uso en el pipeline:** casos por municipio y semana, definiciones de caso, nowcast y
  análisis de rezagos.
- **Trampas:** fechas como texto en español, códigos que pierden ceros, ajustes 6 y D,
  registros repetidos, nombres de columna con mayúsculas mezcladas y varios años con
  formatos distintos.
- **IPS/UPGD:** `cod_pre`, `cod_sub` y `nombre_upgd` identifican la institución que
  notificó, no necesariamente el hospital donde se atendió el paciente. Para coordenadas y
  capacidad hay que cruzar con REPS.
- **Privacidad:** los XLSX crudos pueden traer identificadores personales. No se versionan
  ni se publican; el Parquet preparado conserva solo las columnas analíticas útiles.

Comandos:

```bash
uv run dengue-pipeline --scope national download-sivigila --start-year 2007 --end-year 2025
uv run dengue-pipeline --scope national prepare-sivigila
```

La descarga omite archivos ya presentes. El preparado excluye su propia salida y escribe
las partes mensuales/por archivo en un directorio temporal antes de unir el Parquet final.

### IDEAM · lluvia, temperatura y humedad

Series de estaciones automáticas publicadas en datos.gov.co. Se consultan con SoQL y se
agregan en el servidor por estación y día; nunca se descargan las más de 165 millones de
filas crudas.

- **Lluvia:** suma diaria por estación (`s54a-sgyg`), 196.735 filas.
- **Temperatura:** promedio diario por estación (`sbwg-7ju4`), 130.312 filas.
- **Humedad:** promedio diario por estación (`uext-mhny`), 132.157 filas.
- **Cobertura actual:** 2024-01-01 a 2025-12-31, todos los departamentos. El comando
  acepta otros rangos; la caché mensual permite reanudar sin repetir meses.
- **Caché:** `datasets/ideam/<variable>/_cache/AAAA-MM-DD_AAAA-MM-DD.parquet`. También está
  ignorada por Git.
- **Trampas:** departamentos con distinta capitalización desde 2026, estaciones con más de
  144 lecturas diarias, valores imposibles, meses sin datos y nombres de municipio que no
  coinciden con DIVIPOLA.
- **Agregación:** la lluvia se suma; temperatura y humedad se promedian. No se deben sumar
  temperatura ni humedad.
- **Sensores:** un mismo día-estación puede resumir varios sensores; la consulta agrega
  todos los valores del dataset para esa estación y fecha.

Comandos:

```bash
uv run dengue-pipeline --scope national download-ideam --variable all \
  --start-date 2024-01-01 --end-date 2025-12-31 --workers 3
```

### Open-Meteo · clima histórico (lluvia, temperatura y humedad)

API abierta basada en reanálisis (ERA5 / ERA5-Land) que entrega series diarias continuas por
coordenadas (`latitude`, `longitude`) para lluvia, temperatura y humedad. Se consulta en
`<https://archive-api.open-meteo.com/v1/archive>` (documentación en
`<https://open-meteo.com/en/docs/historical-weather-api>`).

- **Variables principales:** `precipitation_sum`, `temperature_2m_mean` (`_max`/`_min`) y
  `relative_humidity_2m_mean`.
- **Uso en el pipeline:** serie climática continua por municipio para el modelo mensual y para
  contrastar o cubrir huecos y lecturas sospechosas del IDEAM.
- **Trampas:** requiere coordenadas por municipio (DIVIPOLA / centroides), el endpoint
  histórico tiene un rezago de ~5 días (para días recientes usar `/v1/forecast` con
  `past_days`) y hay que respetar los límites de peticiones al consultar los 1 100+
  municipios.

### DIVIPOLA

Códigos oficiales de departamentos y municipios del DANE. Se usa para completar códigos de
dos y cinco dígitos, normalizar nombres y unir con las coordenadas de las estaciones.

- **Descarga actual:** 1.122 municipios.
- **Trampas:** coordenadas con coma decimal y municipios homónimos en departamentos
  distintos.

### Entidades territoriales y alias

`entidades_territoriales_nacional.csv` contiene 33 departamentos (incluye Bogotá D.C.) y 6
distritos: Barranquilla, Bogotá, Cartagena de Indias, Santa Marta, Santiago de Cali y
Buenaventura. El boletín del INS reporta 37 entidades y no lista Bogotá por separado en la
tabla usada por el piloto; esa diferencia queda documentada para el emparejamiento.

`alias_municipios_ideam_nacional.csv` arranca con los alias conocidos (Cali, Buga,
Cartagena, Santa Marta, Bogotá). Se ampliará cuando el pipeline de IDEAM reporte estaciones
sin municipio.

### Límites departamentales y municipales

Geometrías del Marco Geoestadístico Nacional del DANE, obtenidas del repositorio
`caticoa3/colombia_mapa`, que las simplifica y convierte a GeoJSON. Se usarán para el mapa
interactivo del equipo de producto, no para el procesamiento de casos.

- **Uso previsto:** capas base para departamentos y municipios.
- **Limitación:** geometría simplificada y basada en MGN 2018. Sirve para colorear mapas,
  no para medir áreas ni resolver puntos dentro de polígonos con precisión.

### Proyecciones de población

Población municipal por área publicada por el DANE para 2018–2042, en XLSX. Servirá para
calcular tasas y denominadores del modelo; el pipeline de retos solo deja la referencia
descargada.

- **Uso previsto:** denominadores por municipio y año.
- **Limitación:** es una proyección, no un conteo observado; usar la fila de área `Total`
  salvo que el modelo pida otra desagregación.

### Hospitales y capacidad instalada

Aún no forma parte de este repositorio. Cuando el equipo entregue los datos de REPS o de
capacidad instalada, se guardarán en `datasets/futuro_hospitales/` y se unirán por
`municipality_code` usando el contrato de `docs/esquema_datos.md`.

- **Fuente prevista:** REPS (Socrata `s2ru-bqt6` o `fa2g-cdft`) y datos georreferenciados
  de sedes.
- **Nota:** el pipeline no inventará coordenadas ni capacidad; si faltan, quedarán vacías
  y documentadas.

## Regenerar las descargas

Cada descarga tiene un comando en la CLI y un objetivo en el `Makefile`:

```bash
make download-divipola-national
make download-geo-national
make download-population-national
make download-sivigila-national
make prepare-sivigila-national
make download-ideam-national
```

Al actualizar un dataset, actualiza también esta tabla y la descripción correspondiente.
