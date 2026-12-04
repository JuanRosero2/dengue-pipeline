# Datasets descargados

Esta carpeta reúne las fuentes crudas y descargas grandes que alimentan el pipeline
nacional. Los archivos descargados **no se versionan** en Git: solo este documento se
mantiene en el repositorio. La regla está en `.gitignore`.

Las copias pequeñas del piloto que usa el taller siguen en `data/raw/` y `data/reference/`
para que los tests y el notebook funcionen sin descargar nada.

## Tabla de datasets

| Dataset | Fuente | Link de descarga | Archivo local | Formato | Cobertura | Estado |
|---|---|---|---|---|---|---|
| Boletín Epidemiológico Semanal (BES) | INS | <https://www.ins.gov.co/buscador-eventos/Paginas/Vista-Boletin-Epidemilogico.aspx> | `datasets/boletines/` | PDF | Semanas de 2026 | Pendiente de descarga |
| SIVIGILA · Dengue (210) | INS | <https://portalsivigila.ins.gov.co/> | `datasets/sivigila/` | XLSX / Parquet | 2007–2025 | Pendiente de descarga |
| SIVIGILA · Dengue grave (220) | INS | <https://portalsivigila.ins.gov.co/> | `datasets/sivigila/` | XLSX / Parquet | 2007–2025 | Pendiente de descarga |
| Lluvia IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/s54a-sgyg.json> | `datasets/ideam/precipitacion/` | Parquet | Nacional | Pendiente de descarga |
| Temperatura IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/sbwg-7ju4.json> | `datasets/ideam/temperatura/` | Parquet | Nacional | Pendiente de descarga |
| Humedad IDEAM | datos.gov.co | <https://www.datos.gov.co/resource/uext-mhny.json> | `datasets/ideam/humedad/` | Parquet | Nacional | Pendiente de descarga |
| Clima histórico (lluvia, temperatura, humedad) | Open-Meteo (ERA5) | <https://archive-api.open-meteo.com/v1/archive> | `datasets/open_meteo/` | Parquet | Nacional | Pendiente de descarga |
| DIVIPOLA | DANE | <https://www.datos.gov.co/resource/gdxc-w37w.json> | `datasets/referencias/` | CSV | Nacional | Pendiente de descarga |
| Límites departamentales y municipales | DANE · Geoportal | <https://geoportal.dane.gov.co/mparcgis/rest/services/Divipola/Serv_DIVIPOLA_MGN_2025/FeatureServer> | `datasets/geo/` | GeoJSON | Nacional | Pendiente de descarga |
| Proyecciones de población | DANE | <https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/proyecciones-de-poblacion> | `datasets/poblacion/` | CSV / XLSX | Nacional | Pendiente de descarga |
| Hospitales y capacidad instalada | REPS · MinSalud | <https://www.datos.gov.co/Salud-y-Protecci-n-Social/Relaci-n-de-IPS-p-blicas-y-privadas-seg-n-el-nivel/s2ru-bqt6> | `datasets/futuro_hospitales/` | CSV / XLSX | Pendiente | Por recibir del equipo |

## Descripciones

### Boletín Epidemiológico Semanal (BES)

PDF semanal del INS con las tablas de casos notificados por entidad territorial. La tabla
de dengue cambia de número, página y lado de la página entre semanas. Se descarga con dos
patrones de URL conocidos y se valida cada boletín contra su fila `Total`.

- **Uso en el pipeline:** casos acumulados del año en curso y señal esperado/observado.
- **Trampas:** números partidos por el PDF, formato colombiano (`9 504`, `30,3`), distritos
  reportados aparte de su departamento y acumulados que pueden bajar por reclasificación.

### SIVIGILA · microdatos de dengue y dengue grave

Un registro por caso notificado. El portal publica años cerrados. Los archivos nacionales
se descargan desde la API de SharePoint del portal y se guardan como XLSX; después se
preparan a Parquet para no repetir la descarga.

- **Columnas relevantes:** `cod_eve`, `semana`, `ano`, `cod_dpto_o`, `cod_mun_o`,
  `cod_dpto_r`, `cod_mun_r`, `cod_dpto_n`, `cod_mun_n`, `fec_not`, `ini_sin`, `tip_cas`,
  `ajuste`, `pac_hos`, `con_fin`, `cod_pre`, `cod_sub`, `nom_upgd`.
- **Uso en el pipeline:** casos por municipio y semana, definiciones de caso, nowcast y
  análisis de rezagos.
- **Trampas:** fechas como texto en español, códigos que pierden ceros, ajustes 6 y D,
  registros repetidos y varios años con formatos distintos.
- **IPS/UPGD:** `cod_pre` y `nom_upgd` identifican la institución que notificó, no
  necesariamente el hospital donde se atendió el paciente. Para coordenadas y capacidad
  hay que cruzar con REPS.

### IDEAM · lluvia, temperatura y humedad

Series de estaciones automáticas publicadas en datos.gov.co. Se consultan con SoQL y se
agregan en el servidor por estación y día; nunca se descargan las más de 165 millones de
filas crudas.

- **Lluvia:** suma diaria por estación (`s54a-sgyg`).
- **Temperatura:** promedio diario por estación (`sbwg-7ju4`).
- **Humedad:** promedio diario por estación (`uext-mhny`).
- **Trampas:** departamentos con distinta capitalización desde 2026, estaciones con más de
  144 lecturas diarias, valores imposibles, meses sin datos y nombres de municipio que no
  coinciden con DIVIPOLA.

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

- **Trampas:** coordenadas con coma decimal y municipios homónimos en departamentos
  distintos.

### Límites departamentales y municipales

Geometrías del Marco Geoestadístico Nacional del DANE. Se usarán para el mapa interactivo
del equipo de producto, no para el procesamiento de casos.

- **Uso previsto:** capas base para departamentos y municipios.
- **Formato:** GeoJSON descargado desde el FeatureServer del DANE.

### Proyecciones de población

Población por municipio y año publicada por el DANE. Servirá para calcular tasas y
denominadores del modelo; el pipeline de retos solo deja la referencia descargada.

### Hospitales y capacidad instalada

Aún no forma parte de este repositorio. Cuando el equipo entregue los datos de REPS o de
capacidad instalada, se guardarán en `datasets/futuro_hospitales/` y se unirán por
`municipality_code` usando el contrato de `docs/esquema_datos.md`.

- **Fuente prevista:** REPS (Socrata `s2ru-bqt6` o `fa2g-cdft`) y datos georreferenciados
  de sedes.
- **Nota:** el pipeline no inventará coordenadas ni capacidad; si faltan, quedarán vacías
  y documentadas.

## Regenerar las descargas

Cada descarga tendrá un comando en la CLI (`dengue-pipeline download-...`) y un objetivo en
el `Makefile`. Al actualizar un dataset, actualiza también esta tabla y la descripción
correspondiente.
