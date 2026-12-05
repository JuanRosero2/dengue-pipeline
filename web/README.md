# Demo del mapa (DengueReady)

Abre `web/demo/index.html` en el navegador. El modo 3D carga `three.js` desde internet.

Usa datos reales: casos de SIVIGILA (hasta diciembre de 2025), hospitales y camas de REPS y
límites del DANE (`data/reference/geografia/`). La carpeta se llama `demo` porque es un prototipo.

`geo.js` es generado. Para rehacerlo: `python web/demo/prepare_geo.py`.

## Datos de la demo

`data.js` tiene solo totales (por municipio y por institución que notificó). Se genera con:

```bash
uv run --extra ml python -m dengue_pipeline.stacking --cases <sivigila.parquet> --test-start 2022-01 --climate --out <backtest.csv>
uv run --extra ml python -m dengue_pipeline.report_data --cases <sivigila.parquet> --backtest <backtest.csv>
```

Los conteos de 1 a 4 se ocultan y los hospitales con menos de 20 casos no muestran porcentajes.
`report.js` es el asistente de reportes: arma el texto en el navegador, sin enviar datos.

## Situación 2026

`bulletin.js` resume `data/gold/bulletin_2026_entities.parquet` (boletines del INS). Se genera con
`uv run python -m dengue_pipeline.bulletin_web`. Es por departamento o distrito y no entra en el
pronóstico.

## Área de alcance de cada hospital

`catchment.js` trae, para cada hospital, los municipios de su área (los que suman el 80 % de
sus hospitalizados en 2023-2025, o un área estimada por distancia y camas) y, para cada
municipio, a qué hospitales van sus pacientes. Sale de las tablas oro
`facility_catchment_area` y `municipality_hospital_split`, así que no necesita los microdatos:

```bash
uv run dengue-pipeline run
uv run python -m dengue_pipeline.catchment_web
```

Al elegir un hospital, el mapa pinta su área y dice si es "según pacientes registrados" o
"estimado". Los porcentajes con menos de 5 pacientes se muestran como "menos de 5". El modo
3D todavía no dibuja el área.

**Casos esperados por hospital.** La página los calcula con ese reparto: casos esperados de
cada municipio (de `data.js`) × la parte de sus pacientes hospitalizados que suele atender
cada sede. Los pesos suman 1 por municipio, así que la suma de los hospitales es igual a la
de los municipios. `report_data.py` usa el mismo reparto al regenerar `data.js`.

`catchment.js` también agrega las sedes con camas que reciben pacientes en el reparto pero no
notificaron casos el último año (por ejemplo, el hospital de Urrao): aparecen en el mapa con
sus casos esperados, sin el detalle de casos notificados.

## Noticias

`news.js` guarda titular, medio, fecha y enlace de los últimos 90 días, sobre dengue y sobre clima
(lluvias, inundaciones, sequía, calor, fenómeno del Niño), tomados del RSS público de
Google Noticias (uso personal y no comercial). Para actualizarlo (unos 3 minutos):

```bash
uv run python -m dengue_pipeline.news
```

Cada titular se asigna a un municipio o departamento por el nombre escrito en el título, así que
puede haber errores. Las noticias no cambian el pronóstico.

## IA del reporte

La persona marca los datos y escribe qué quiere ver; un modelo local ([Ollama](https://ollama.com)
con `gemma3:4b`, `ollama pull gemma3:4b`) elige qué gráficas dibujar y su forma. Las cifras las
dibuja `charts.js` desde `data.js`: el modelo no las recibe ni las escribe. Si Ollama no está (por
ejemplo en una página publicada), se dibujan las gráficas estándar de los datos marcados.

El PDF se crea en el navegador, sin librerías ni envío de datos; sus páginas son imágenes.
