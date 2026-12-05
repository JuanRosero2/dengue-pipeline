# Demo del mapa (DengueMonitor)

Abre `web/demo/index.html` en el navegador. El mapa carga Leaflet y las teselas de OpenStreetMap desde internet.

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
`report.js` es el asistente de reportes: arma el texto en el navegador. Solo las gráficas pueden
pedirse a una IA externa (ver "IA del reporte").

## Situación 2026

`bulletin.js` resume `data/gold/bulletin_2026_entities.parquet` (boletines del INS). Se genera con
`uv run python -m dengue_pipeline.bulletin_web`. La tarjeta muestra el acumulado del año por departamento
o distrito.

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
"estimado". Los porcentajes con menos de 5 pacientes se muestran como "menos de 5". Si el mapa
centró una sede, "Ver área de alcance en el mapa" vuelve a pintar el área.

**Casos esperados por hospital.** La página los calcula con ese reparto: casos esperados de
cada municipio (de `data.js`) × la parte de sus pacientes hospitalizados que suele atender
cada sede. Los pesos suman 1 por municipio, así que la suma de los hospitales es igual a la
de los municipios. `report_data.py` usa el mismo reparto al regenerar `data.js`.

`catchment.js` también agrega las sedes con camas que reciben pacientes en el reparto pero no
notificaron casos el último año (por ejemplo, el hospital de Urrao): aparecen en el mapa con
sus casos esperados, sin el detalle de casos notificados.

## Solo Colombia en el mapa

`outline.js` es el borde del país (DANE MGN 2025): lo escribe `prepare_geo.py` con las líneas
que pertenecen a un solo departamento. El mapa tapa todo lo de fuera y no deja salir de Colombia.

## Clínicas cercanas

En la ficha de un hospital, `nearby.js` lista hasta 5 sedes **con pacientes de dengue
registrados** dentro del radio elegido (10, 20 o 30 km; 20 por defecto). Si no hay ninguna,
muestra solo la más cercana. Aparte lista hasta 3 sedes sin pacientes registrados. Las
distancias son en línea recta y no indican cupo. Sin ubicación exacta se usa el punto de
referencia del municipio que traen los datos (o, si falta, un punto interior de su territorio)
y se marca con ≈; en el mismo municipio no se mide.

**Mapa limpio.** El botón «Ver distancias en el mapa» dibuja solo las sedes con coordenadas
exactas: sin líneas, sin etiquetas permanentes y sin círculos punteados. Las distancias se leen
en la lista de la ficha. Si la clínica elegida no tiene ubicación exacta, no se marca en el mapa
y la vista no se mueve. Las sedes aproximadas solo aparecen en la lista.

## Noticias

`news.js` guarda titular, medio, fecha y enlace de los últimos 90 días, sobre dengue y sobre clima
(lluvias, inundaciones, sequía, calor, fenómeno del Niño), tomados del RSS público de
Google Noticias (uso personal y no comercial). Para actualizarlo (unos 3 minutos):

```bash
uv run python -m dengue_pipeline.news
```

Cada titular se asigna a un municipio o departamento por el nombre escrito en el título, así que
puede haber errores. Las noticias no cambian el pronóstico.

## Preguntas sobre las cifras

El cuadro "Pregúntale a los datos" (encima del mapa) usa `ask.js`. La IA no responde con cifras:
convierte la pregunta en una consulta (nivel, mes, año, cuántos, departamento o municipio) y la
página la calcula con los mismos datos del mapa. Solo se envía la pregunta, a Gemini, por
`proxy/api/ask.js`. Si no responde, la interpreta un lector sencillo en el navegador y la
respuesta lo dice. Sin dato se dice "no hay datos"; los conteos de 1 a 4 salen como
"menos de 5", y una suma que los incluye como "al menos".

## Que todo siga la fecha

La ficha de un hospital muestra las cifras del mes elegido: en meses observados (2016-2025),
hospitalizados y dengue grave por fecha de hospitalización (`hospital_history.js`, que escribe
`prepare_hospital_history.py`; de 1 a 4 sale "menos de 5"); en meses de pronóstico, lo esperado.
El perfil por edad y origen solo existe para 2025 y lo dice. El clima termina en el año elegido
y el boletín 2026 no aparece al consultar años anteriores.

## ¿Habría acertado?

Al elegir un mes pasado (desde 2019), la página compara lo observado con lo que el modelo
habría pronosticado 1, 2 y 3 meses antes, entrenado solo con lo anterior (`hindcast.js`, que
escribe `uv run python -m dengue_pipeline.hindcast`). Solo país y departamento. No es una prueba
a ciegas: el tipo de modelo y sus ajustes se eligieron con datos posteriores.

## IA del reporte

La persona marca los datos y escribe qué quiere ver; la IA elige qué gráficas dibujar y su
forma. Las cifras las dibuja `charts.js` desde `data.js`: el modelo no las recibe ni las escribe.

1. Gemini, a través del servidor de [`proxy/`](../proxy/README.md), que guarda la clave
   (`PROXY_URL` en `charts.js`); sirve también en el celular. A Google le llegan los nombres de
   los datos marcados y la frase escrita.
2. Si falla, un modelo local ([Ollama](https://ollama.com) con `gemma3:4b`,
   `ollama pull gemma3:4b`).
3. Si tampoco está, las gráficas estándar de los datos marcados.

El PDF se crea en el navegador, sin librerías ni envío de datos; sus páginas son imágenes.

## Periodo, pronóstico y reportes

`forecast.js` alimenta el selector de mes y año, los indicadores, la gráfica de predicciones,
el clima y los reportes. Mapa, paneles y reportes leen los mismos valores (`period.js`), así
que la suma de los municipios es igual a la del departamento y la de los hospitales.

```bash
uv run dengue-pipeline run
uv run python -m dengue_pipeline.climate_2026                     # clima 2026 (internet, una vez)
uv run --extra ml python -m dengue_pipeline.forecast_entities   # evalúa y pronostica
uv run python -m dengue_pipeline.forecast_web                    # escribe forecast.js
```

- **2016-2025:** casos observados por municipio.
- **Enero a noviembre de 2026:** casos de los boletines del INS, solo por departamento y país.
- **Diciembre de 2026 a noviembre de 2027:** pronóstico, con su horizonte, modelo, rango y
  estado ("disponible" o "con advertencia"). Los meses sin evaluar no se ofrecen.

**Reportes.** La sección "Generar reporte" (abajo, enlace "Reportes" del menú) tiene su
propio alcance (Colombia, por departamento, por municipio o por ciudad: Bogotá, capitales
de departamento y los distritos de Buenaventura, Barrancabermeja, Tumaco, Turbo y Mompox),
lugar y periodo, sin mover el mapa; "Usar el lugar y periodo del mapa" los copia. El
reporte es un informe técnico formal: membrete con el logo, código de documento (por
ejemplo `DM-CIUD-CALI-202612`), tabla de identificación, secciones numeradas, bloque de
firmas y pie con número de página. Se abre en una pestaña con "Descargar PDF" (descarga directa; sus páginas son imágenes), "Imprimir" y "Volver"
(si el navegador bloquea la pestaña, se descarga como HTML); la tabla principal también se
descarga en CSV. El reporte de hospital sigue en su ficha, y el PDF del asistente con IA usa
el mismo membrete.

**Gráficas según etiqueta.** Debajo de "Generar reporte", para el mismo lugar y periodo:
mes (últimos 12 con dato), año, subdivisión territorial, incidencia por 100.000 hab.,
hospitales, sexo, edad, gravedad y lluvia. Las cifras se calculan en la página con los datos
cargados; sexo, edad y gravedad suman los casos de 2025 notificados por las sedes con camas
del territorio (los grupos con menos de 5 casos en una sede no se suman). Las gráficas
agregadas entran al reporte en "Gráficas complementarias".

**Mapa de hospitales.** El mapa usa Leaflet con teselas de OpenStreetMap (calles y barrios
al acercar) y un pin azul con cruz anclado por la punta en las coordenadas de la sede; los
pines cercanos se agrupan con su número y un grupo en un mismo edificio se abre en abanico.
Solo tienen pin las sedes con ubicación `precisa`: las que REPS deja en el centro del
municipio, en un punto compartido por muchas clínicas o con coordenadas redondeadas a
minutos de arco (`punto genérico`) quedan en el listado con "Ubicación exacta pendiente".

**Gestos del mapa (como un mapa de Google insertado en una página).** La rueda del mouse
y un dedo desplazan la página aunque pasen sobre el mapa. Para hacer zoom se usa
**Ctrl + rueda** (⌘ en Mac) o el pellizco del trackpad; en pantallas táctiles, **dos dedos**
mueven el mapa y pellizcar hace zoom. Arrastrar con el mouse, los clics y
los botones + / − funcionan como siempre. Si se usa el gesto equivocado, el mapa muestra un
aviso de un segundo y medio.

## Agregar funciones o bloques

Antes de tocar la interfaz, lee [`docs/guia_interfaz.md`](../docs/guia_interfaz.md). En
resumen: los bloques bajo el mapa se agregan solo con `Panel.title`, `Panel.tile` o
`Panel.wide`; las medidas salen de las variables de `:root`; nada se pliega; y las cifras
salen de `period.js`. `uv run pytest tests/test_web_layout.py` comprueba estas reglas en
5 anchos de pantalla.
