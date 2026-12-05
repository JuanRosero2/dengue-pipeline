# Fuentes de datos

Todas son públicas y oficiales. Aquí está lo que trae cada una, cómo se obtuvo la copia
del repositorio y las trampas que **ya encontramos** (con evidencia).

## 1. Boletín Epidemiológico Semanal (BES) · INS

* **Qué es:** el reporte oficial semanal del año en curso, en PDF.
* **Dónde:** <https://www.ins.gov.co/buscador-eventos/Paginas/Vista-Boletin-Epidemilogico.aspx>
* **En el repo:** `data/raw/boletines/extracto_bes_2026_s26.pdf` y `..._s27.pdf`: extractos
  de 6-7 páginas (la sección de dengue) de los boletines de las semanas 26 y 27 de 2026.
  Se recortaron para que el repositorio pese poco; el código funciona igual con el PDF
  completo porque busca la tabla por su título.
* **Tabla usada:** *"Casos notificados de dengue por entidad territorial de procedencia y
  clasificación"*. Columnas: entidad territorial, casos totales (acumulados en el año),
  % con signos de alarma, % grave, esperado y observado en las últimas cuatro semanas.

| Trampa | Evidencia |
|---|---|
| La tabla cambia de número y de página | Semana 26: Tabla 17, página 28. Semana 27: Tabla 23, página 33 |
| La página tiene dos columnas y la tabla cambia de lado | Semana 26: izquierda. Semana 27: derecha |
| `crop()` deja colar letras de la otra columna | `Putumayo 318 24,8 1,3 48 66 e`: se pierden 733 casos (4 filas) |
| Números en formato colombiano | `9 504`, `30,3` |
| Números partidos por el PDF | `Meta 9 504 30,3 0,9 2 139 20 79` (2139 y 2079) |
| Los distritos van aparte de su departamento | "Valle del Cauca" no incluye a Santiago de Cali ni a Buenaventura |
| El acumulado puede bajar | Putumayo: 318 (sem. 26) → 309 (sem. 27) |
| El formato puede variar entre semanas | En el piloto solo se verificaron las semanas 26 y 27 (la serie completa de 2026 está en la sección 11). Valida cada boletín contra su fila *Total* antes de confiar en él |

## 2. SIVIGILA · microdatos (INS)

* **Qué es:** un registro por caso notificado, desde 2007. **Solo años cerrados.**
* **Dónde:** portal SIVIGILA → *Buscador de microdatos* (<https://portalsivigila.ins.gov.co/>).
  Se descarga a mano por evento y año. Pasos: [`data/raw/sivigila/LEEME.md`](../data/raw/sivigila/LEEME.md).
* **En el repo:** `data/raw/sivigila/sivigila_dengue_piloto.csv`: microdatos **reales** del
  INS para Valle del Cauca y Atlántico, dengue (210) y dengue grave (220), años 2024 y 2025
  (112 908 casos). Se prepararon con `dengue-pipeline prepare-sivigila` a partir de 4
  archivos nacionales (`Datos_AAAA_EEE.xlsx`). `ORIGEN.txt` dice `INS`; si dijera
  `SINTETICO`, serían números inventados.
* **Columnas que usa el piloto** (el archivo real trae unas 74):

| Columna | Significado |
|---|---|
| `cod_eve` | Evento: 210 dengue, 220 dengue grave, 580 mortalidad por dengue |
| `semana`, `ano` | Semana y año epidemiológicos |
| `cod_dpto_o`, `cod_mun_o` | Departamento y municipio de **ocurrencia** (también hay `_r` de residencia y `_n` de notificación) |
| `fec_not`, `ini_sin` | Fecha de notificación e inicio de síntomas |
| `tip_cas` | Clasificación inicial del caso |
| `ajuste` | Seguimiento y clasificación final (6 = descartado, D = error de digitación; verifícalo en el diccionario del INS) |
| `pac_hos`, `con_fin` | Hospitalizado, condición final |

| Trampa | Evidencia |
|---|---|
| Fechas guardadas como texto en español | `2/12/2024 12:00:00 a. m.` (día/mes/año). `CAST(... AS DATE)` lanza un error de conversión; `TRY_CAST(... AS DATE)` devuelve `NULL`. La macro `parse_date_text()` las convierte |
| Los códigos pueden perder los ceros | Las descargas del INS traen `08` y `001`, pero Excel puede quitarlos o convertirlos en decimales (`8.0`): la macro `dane_code()` limpia y rellena |
| Casos descartados | Las descargas de 2024 y 2025 traen `ajuste` 0, 3, 5 y 7 (ninguno 6 ni D); el piloto filtra 6 y D por seguridad |

Referencia útil: el paquete de R [`sivirep`](https://github.com/epiverse-trace/sivirep)
documenta las columnas de los microdatos.

## 3. IDEAM · precipitación (datos.gov.co)

* **Qué es:** lecturas de lluvia de estaciones automáticas, cada 10 minutos.
* **Dónde:** <https://www.datos.gov.co/resource/s54a-sgyg.json> (API Socrata, consultas SoQL).
  Temperatura: `sbwg-7ju4`. Humedad: `uext-mhny`. Series históricas validadas: portal
  DHIME del IDEAM.
* **Tamaño:** más de **165 millones de filas**. No se descarga completo: se pide la
  suma diaria por estación (`GROUP BY` en el servidor) mes a mes.
* **En el repo:** `data/raw/ideam/precipitacion_diaria_piloto.parquet`: 17 698
  días-estación, Valle del Cauca y Atlántico, del 1 de enero de 2024 al 13 de noviembre
  de 2026 (descargado el 14 de noviembre de 2026). Para actualizarlo:
  `uv run dengue-pipeline download-ideam`.

| Trampa | Evidencia |
|---|---|
| El nombre del departamento cambió en 2026 | `VALLE DEL CAUCA` → `Valle Del Cauca`, `ATLANTICO` → `Atlantico` |
| No trae código DIVIPOLA; los nombres no coinciden con el DANE | IDEAM `CALI` vs DANE `SANTIAGO DE CALI`; `BUGA` vs `GUADALAJARA DE BUGA` |
| Mismo nombre en dos departamentos | `CANDELARIA` existe en Valle (76130) y Atlántico (08141) |
| Lecturas duplicadas | Días con hasta 16 416 lecturas en una estación (lo normal: 144) |
| Valores imposibles | 825,8 mm en un día en Juan de Acosta (Atlántico), 2026-05-10 |
| Huecos de cobertura | Enero-agosto de 2024: solo 6-8 estaciones en el piloto; desde 2025: 20-29 |
| Datos crudos sin validar | El propio IDEAM advierte que son instantáneos y sin validación |

## 4. DIVIPOLA · DANE (datos.gov.co)

* **Qué es:** códigos oficiales de departamentos y municipios.
* **Dónde:** <https://www.datos.gov.co/resource/gdxc-w37w.json>
* **En el repo:** `data/reference/divipola_piloto.csv`: los 65 municipios del Valle y del Atlántico.
* **Trampa:** las coordenadas vienen con coma decimal (`-74,815546`).

## 5. Referencias propias del piloto

* `data/reference/entidades_territoriales_piloto.csv`: las 5 entidades del piloto y qué
  municipios son distritos.
* `data/reference/alias_municipios_ideam.csv`: nombres del IDEAM que no coinciden con DIVIPOLA.

## 6. Geografía nacional · DANE (tarea T05)

Base territorial del producto: catálogo, polígonos para el mapa y población. Todo se
descarga con un comando (requiere internet, unos 35 s) y queda versionado en
`data/reference/geografia/`, así que el pipeline sigue funcionando sin conexión:

```bash
uv run dengue-pipeline download-geography
uv run dengue-pipeline run
```

`manifiesto.json` registra, para cada archivo, la URL, la fecha de extracción, el número de
filas y su SHA-256 (una prueba verifica que los archivos no cambien sin actualizarlo).

| Archivo | Fuente | Contenido |
|---|---|---|
| `divipola_nacional.csv` | DIVIPOLA, [`gdxc-w37w`](https://www.datos.gov.co/resource/gdxc-w37w.json) | 1 122 entidades de 33 departamentos (incluye Bogotá D.C.): 1 103 municipios, 18 áreas no municipalizadas y 1 isla. Campos y valores originales |
| `mgn2025_municipios.geojson` | [MGN 2025, capa 317](https://portalgis.dane.gov.co/mparcgis/rest/services/Divipola/Serv_DIVIPOLA_MGN_2025/FeatureServer/317) | 1 122 polígonos municipales en WGS84 (EPSG:4326), simplificados a 0,001° (≈110 m), 4,7 MB |
| `mgn2025_departamentos.geojson` | [MGN 2025, capa 319](https://portalgis.dane.gov.co/mparcgis/rest/services/Divipola/Serv_DIVIPOLA_MGN_2025/FeatureServer/319) | 33 polígonos departamentales, simplificados a 0,002° |
| `poblacion_municipal_dane.parquet` | [Proyecciones de población del DANE](https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/proyecciones-de-poblacion) | Filas de los Excel `PPED-AreaMun-2018-2042_VP.xlsx` (actualizado el 30 de julio de 2025) y `DCD-area-proypoblacion-Mun-2005-2017_VP.xlsx`, con sus columnas originales y `archivo_fuente` |

| Trampa | Evidencia y solución |
|---|---|
| El servicio de polígonos no pagina | `resultOffset` devuelve error 400. Se piden los polígonos **departamento por departamento** (máximo 2 000 por consulta) |
| Los polígonos completos pesan demasiado | Solo el Valle pesa 7 MB sin simplificar. `maxAllowableOffset` en el servidor lo deja en 146 KB sin perder ningún polígono |
| El encabezado del Excel cambia de fila | Fila 6 en un archivo y fila 7 en el otro: se busca por las etiquetas `DP, DPNOM, MPIO, DPMP, AÑO` |
| Las columnas cambian de orden y de nombre | 2018-2042: `MPIO, DPMP, …, TOTAL`; 2005-2017: `DPMP, MPIO, …, Población`. Se leen por nombre, no por posición. `MPIO` es el código y `DPMP` el nombre en ambos |
| Dos series de proyección distintas | 2018-2042 se basa en el censo 2018; 2005-2017 es la serie anterior. Hay un salto entre 2017 y 2018 (Cali: 2 205 615 → 2 227 649). `projection_series` dice de cuál sale cada año |
| **Población 0 en años en que el municipio no existía** | Nuevo Belén de Bajirá (27493, creado en 2022) vale 0 de 2018 a 2023; Norosí, Guachené, San José de Uré y Tuchín valen 0 en 2005-2007. Un total de 0 se convierte en `NULL` para no dividir tasas por cero (17 filas) |
| Un código del DANE que ya no está en el catálogo | Mapiripana (94663, Guainía) aparece en las proyecciones pero no en DIVIPOLA ni en el MGN 2025. Se excluye y el control de calidad lo reporta |
| Un municipio nuevo sin la serie anterior | Nuevo Belén de Bajirá no aparece en el archivo 2005-2017: sin población en 2016 y 2017 |
| Coordenadas con coma decimal | Igual que el DIVIPOLA del piloto (`-74,815546`) |

Verificado: DIVIPOLA y MGN 2025 coinciden uno a uno (1 122 códigos, sin huérfanos), y en las
42 661 combinaciones municipio × año la cabecera más el área rural suman exactamente el total.

## 7. Hospitales y capacidad instalada · REPS vía SISPRO (tarea T06)

* **Qué es:** el Registro Especial de Prestadores de Servicios de Salud (REPS) del Ministerio
  de Salud, publicado por SISPRO en un servicio ArcGIS: sedes con coordenadas y capacidad
  instalada (camas, salas, ambulancias).
* **Dónde:** <https://sig.sispro.gov.co/arcgis_msp/rest/services/Visor/ConsultasSISPRO/MapServer/2>
* **En el repo:** `data/reference/hospitales/sispro_sedes_con_camas.csv`: las **1 819 sedes
  con camas instaladas** (79 336 camas, 861 municipios), con los campos originales.
  `manifiesto.json` guarda la URL, la fecha de extracción, el SHA-256 y los dominios
  oficiales de cada código (nivel de atención, naturaleza, método de ubicación…).
  Para actualizar: `uv run dengue-pipeline download-hospitals` (≈1 minuto).

**Criterio de inclusión: sedes con `Camas > 0`.** Es la capacidad con la que DengueMonitor
planifica, es verificable y deja fuera a los profesionales independientes (personas
naturales). No se guardan teléfonos, correos, NIT ni barrios.

| Trampa | Evidencia y solución |
|---|---|
| Máximo 1 500 filas por consulta | Se piden primero los IDs y luego lotes de 200 (con 500 la URL es demasiado larga: error 404) |
| Nombres de campo calificados y repetidos | `SIGMPS.DBO.Prestador.OBJECTID` y `SIGMPS.DBO.%Municipios.OBJECTID` se llaman igual al acortarlos: se conserva el de la tabla propia |
| `ClaseDePrestador` casi vacío | Vacío en 10 047 de 12 250 sedes: no sirve para separar IPS. Por eso el criterio es tener camas |
| Servicios sin código de sede | La tabla de servicios (urgencias, internación) solo enlaza 17 695 de 198 254 filas con una sede: **no se puede saber de forma confiable qué sede tiene urgencias** |
| La etiqueta de ubicación no es confiable | 223 sedes "geocodificadas por dirección" caen exactamente en el punto de referencia del municipio, y las 346 sin método (como la Fundación Valle del Lili) están bien ubicadas. `location_quality` se calcula con las coordenadas: 1 353 precisas, 424 en el centro del municipio y 42 a más de 0,5° de él (revisar) |
| `NivelAtencion` incompleto | Vacío en 824 de las 1 819 sedes con camas |
| Corte del registro | `FechaREPS` entre marzo y agosto de **2023**: la capacidad puede haber cambiado |
| Camas instaladas ≠ disponibles | REPS no informa ocupación ni camas operativas; tampoco el tipo de cama en esta capa (la capa por conceptos devuelve un solo concepto por sede) |

## 8. Clima mensual · Open-Meteo (tarea T04)

* **Qué es:** clima diario de reanálisis ([Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api),
  licencia CC BY 4.0) en el punto de referencia DIVIPOLA de cada municipio:
  temperatura media, precipitación y humedad relativa media, 2016-2025. El clima de enero a
  noviembre de 2026 se descarga aparte (`python -m dengue_pipeline.climate_2026`) y queda en
  `openmeteo_diario_2026.parquet`.
* **En el repo:** `data/raw/clima/openmeteo_diario.parquet` (valores diarios originales,
  con la celda de la rejilla usada) y `municipios_prioritarios.csv`. `manifiesto.json`
  registra la regla de selección, las URLs y los SHA-256. Para actualizar:
  `uv run dengue-pipeline download-climate` (la descarga se reanuda si se interrumpe).
* **Granularidad:** decisión del equipo, **municipio × mes** (`gold.municipality_monthly_climate`).

**Alcance: los 106 municipios con más casos de dengue (eventos 210 y 220) en 2022-2024**
según el agregado oficial de SIVIGILA (`wns8-p38i`), que concentran cerca del 71 % de los
casos del país (50 municipios: 58 %; 100: 70 %; 200: 83 %; 500: 97 %). El objetivo eran
120; la descarga se cerró en 106 al alcanzar el límite por hora de Open-Meteo. Para
ampliar: `uv run dengue-pipeline download-climate --limit 120` (reanuda desde la caché).
El resto del país queda sin clima y así se muestra.

| Trampa | Evidencia y decisión |
|---|---|
| **NASA POWER sesga la temperatura en los Andes** | Su rejilla de 0,5° pone a Cali a 2 112 m y a Neiva a 1 403 m: en 2023 da 16,6 °C para Cali y 20,6 °C para Neiva, frente a 21,8 °C y 27,9 °C de Open-Meteo, cuyas celdas están a 1 009 m y 456 m. Se descartó |
| Cupo gratuito de Open-Meteo | Cuenta 2 semanas × 10 variables por ubicación como 1 llamada (5 000 por hora, 10 000 por día). Diez años de 3 variables ≈ 78 llamadas por municipio: no alcanza para 1 122. La descarga pausa 9 s entre municipios y espera si recibe un error 429 |
| Reanálisis ≠ estación | Son valores de modelo en una celda (~10 km), no mediciones. La precipitación de Cali sale alta (≈3 000 mm en 2023) frente a lo esperable para la ciudad: sirve para variaciones y rezagos, no como lluvia exacta |
| Selección por casos | Elegir municipios por sus casos de 2022-2024 sesga hacia lugares con dengue: los modelos deben reportarse para estos municipios, no para todo el país |
| Agregación | La lluvia se **suma** por mes; la temperatura y la humedad se **promedian**. Un mes con algún día faltante queda vacío, nunca con una suma parcial |
| Clima futuro | Para evaluar modelos solo se puede usar el clima de meses anteriores al pronóstico (rezagos) |

## 9. Agregado oficial SIVIGILA (validación, tarea T02)

* **Qué es:** casos notificados de dengue (210) y dengue grave (220) por municipio de
  **ocurrencia** y **semana epidemiológica de inicio de síntomas**, publicados por el INS en
  datos.gov.co ([`wns8-p38i`](https://www.datos.gov.co/resource/wns8-p38i.json)),
  2022-2024 (60 764 filas semanales). Comando: `uv run dengue-pipeline download-sivigila-aggregate`.
* **Uso actual:** desde T01, la tabla mensual se construye con los microdatos (sección 10) y
  el agregado sirve para **validarla**: por municipio y año la diferencia es de 2 413 de
  506 720 casos (**0,48 %**), explicada por la diferencia entre año calendario y año
  epidemiológico en los bordes.
* **Corrección:** una primera versión de esta documentación decía "semana de
  notificación". Los microdatos muestran que `ano`/`semana` son los del **inicio de
  síntomas** (coinciden con `ini_sin` en el 100 % de las filas de 2023 y con `fec_not` solo
  en el 40 %). El comentario de `sql/silver/02_sivigila.sql` del piloto ("reported week")
  tiene el mismo error.
* **Trampas:** códigos sin cero inicial (`5001`, `8001`); "departamento" `01` = casos
  importados con códigos ISO de país (`01862` Venezuela); códigos fuera del catálogo.

## 10. Microdatos SIVIGILA 2007-2025 (tarea T01)

* **Qué es:** un registro por caso notificado de dengue (210) y dengue grave (220), del
  portal de microdatos del INS. Se descargan con el comando de la rama de Matatrolls
  (`uv run dengue-pipeline --scope national download-sivigila --start-year 2007`): 38
  archivos, **más de 1 700 000 registros**, 69 columnas iguales en todos los años.
* **Historia para entrenar:** `gold.municipality_monthly_cases_history` cubre **2007-2025**
  (255 816 filas municipio × mes), separada de `gold.municipality_monthly_cases` (2016-2025,
  la del producto y sus pruebas). Enero de 2007 no incluye inicios del 31 de diciembre de
  2006 (año epidemiológico 2006, no descargado).
* **Privacidad:** los microdatos **no salen de `datasets/sivigila/`** (ignorado por Git).
  `uv run dengue-pipeline aggregate-sivigila` publica solo conteos en
  `data/raw/sivigila/microdatos_agregados/`, con un manifiesto que resume cada archivo
  (filas, descartados, hospitalizados, fechas faltantes):
  * `casos_municipio_mes.parquet`: municipio de ocurrencia × **mes de inicio de síntomas**
    × evento → casos y hospitalizados (63 584 filas).
  * `hospitalizados_sede_mes.parquet`: sede notificadora (`cod_pre` + `cod_sub`, el mismo
    código de 12 dígitos del REPS) × **mes de hospitalización** (`fec_hos`) × evento (70 516 filas).
  * `hospitalizados_sede_origen_anio.parquet`: sede notificadora × año de hospitalización ×
    municipio de **ocurrencia** × municipio de **residencia** × evento (59 061 filas): de
    dónde vienen los pacientes de cada hospital (área de influencia, T07).

| Hallazgo | Evidencia y decisión |
|---|---|
| Hospitalización disponible | `pac_hos = 1` en 432 336 casos (≈41 %); `fec_hos` completa en el 100 % de los hospitalizados |
| La sede notificadora es un hospital del REPS | El **88,5 %** de los hospitalizados fue notificado por una de las 1 819 sedes con camas (T06); 3 066 sedes notificaron al menos uno |
| Notificar no es internar | La sede que notifica casi siempre es la que interna, pero hay remisiones: la tabla se llama "hospitalizados notificados por la sede" |
| Archivos por año de inicio de síntomas | Cada archivo trae notificaciones hasta marzo del año siguiente: el año queda completo. Enero de 2016 no incluye los inicios del 1 y 2 de enero (año epidemiológico 2015, no descargado) |
| Ajustes | Solo hay ajustes 0, 3, 5 y 7: ningún caso descartado (6) ni error de digitación (D) en 2016-2025 |
| Municipios desconocidos | 1 639 casos (0,16 %) con municipio no identificado (`05000`, `00000`, …) y 2 828 importados: se excluyen y se reportan |
| Proporción de hospitalizados variable | Entre 30 % (2016) y 54 % (2022): cambia con las epidemias y la clasificación, no es una tasa fija |
| Sin identificador de paciente | No se pueden detectar notificaciones repetidas de la misma persona |
| Pacientes que viajan | El 71 % de los hospitalizados fue notificado por una sede de su mismo municipio de ocurrencia; el resto viajó, sobre todo a las capitales (Jamundí 2024: 24,6 % Hospital Piloto Jamundí, 14,8 % Valle del Lili, 11,7 % Club Noel) |
| Conteos pequeños | En el área de influencia, el 75 % de las combinaciones sede × origen × año tiene menos de 5 hospitalizados (solo el 5,6 % de los pacientes). Se conservan y se marcan con `small_count` para que una vista pública pueda ocultarlos |

## 11. Boletines Epidemiológicos Semanales 2026 (tarea T03)

* **Qué es:** la tabla *"Casos notificados de dengue por entidad territorial de procedencia
  y clasificación"* de los boletines del INS del año en curso: casos **acumulados** en 2026
  por departamento y distrito, con el porcentaje de dengue con signos de alarma y grave.
* **Por qué:** los microdatos llegan solo a 2025 (año cerrado). Los boletines son la única
  fuente oficial de 2026 y permiten mostrar la situación actual y contrastar pronósticos.
* **Descarga:** la página del INS carga los PDF desde una biblioteca pública de SharePoint
  (lista `46C5247C-687B-46E8-ABE8-6E38E644CEB9`); se consulta la misma API anónima que usa la
  página, sin adivinar nombres de archivo. `uv run dengue-pipeline download-bulletins` baja
  el boletín de fin de cada mes y el más reciente (11 boletines, semanas 4 a 47) a
  `datasets/boletines/` (ignorado por Git).
* **En el repo:** `uv run dengue-pipeline extract-bulletins` guarda solo las tablas extraídas
  en `data/raw/boletines_2026/dengue_entidades_2026.csv` (429 filas), con un manifiesto que
  registra cada PDF (semana, página, total, SHA-256) y si sus entidades suman el total.
  Las 11 tablas suman exactamente su fila de total.

| Corte | Fin de enero | Fin de febrero | Fin de junio | 28 de noviembre |
|---|---|---|---|---|
| Casos acumulados de dengue en Colombia | 9 383 | 18 272 | 54 438 | 114 715 |

| Trampa | Evidencia y solución |
|---|---|
| El formato cambia durante el año | "semana 04 **del** 2026" (no "de"), decimales con punto (`30.2`), números sin separador de miles (`14988`), número de página pegado a una fila (`22 La Guajira …`). El extractor acepta los cuatro casos sin cambiar los valores de los boletines del taller (sus pruebas siguen pasando) |
| La fila de total cambia de nombre | "Total" o "Colombia": ambos se reconocen como total |
| Filas partidas | "Archipiélago de San Andrés y" / "7 14,3 0,0 0 7" / "Providencia" (semana 12): se une la etiqueta con sus números |
| Nombres que cambian entre boletines | Cali aparece como "Cali", "Santiago de Cali" y "Santiago de Cali D. E.". `data/reference/entidades_boletin_ins.csv` lista solo los distritos, San Andrés, "Exterior" y el total; los departamentos se unen con DIVIPOLA por nombre normalizado |
| Distritos aparte | La fila de un departamento excluye sus distritos (Valle del Cauca sin Cali ni Buenaventura). Bogotá no aparece como entidad |
| Semana mal rotulada | El archivo de la semana 16 titula su tabla "semana 15": se guardan las dos (`file_week`, `bulletin_week`) y se marca `week_label_mismatch` |
| Acumulados que bajan | 14 bajas pequeñas por reclasificación (por ejemplo, Caldas −8 en la semana 8): se reportan, no se corrigen |
| No es comparable sin cuidado con los microdatos | El boletín cuenta **notificaciones** acumuladas y es preliminar; la serie mensual cuenta **inicios de síntomas** en años cerrados |

## 12. Municipios con dengue en 2026 · tabla municipal de los boletines

* **Búsqueda (5 de diciembre de 2026):** no existen microdatos de 2026 (el portal SIVIGILA
  solo publica años cerrados: 2025 sí, 2026 vacío) y `wns8-p38i` llega a 2024. No hay un
  archivo nacional de 2026 por municipio y semana. Algunos municipios publican sus propios
  datos (Tuluá tiene registros de 2026 en datos.gov.co), pero no cubren el país.
* **Fuente usada:** la tabla *"Municipios por encima de lo esperado según canal endémico de
  dengue con población mayor a 100 000 habitantes en riesgo"* de cada boletín de 2026: casos
  acumulados en 2026, incidencia por 100 000 habitantes en riesgo y dos conteos más.
* **Comando:** `uv run dengue-pipeline extract-bulletin-municipalities` lee los boletines de
  `datasets/boletines/` y escribe `datasets/sivigila_2026/municipios_boletin_2026.csv` (local),
  con su auditoría y un `LEEME.md`: 184 filas, 37 municipios, 11 boletines. La copia que usa el
  pronóstico está versionada en `data/raw/boletines_2026/municipios_boletin_2026.csv`.

| Trampa | Evidencia y solución |
|---|---|
| Departamento en otra línea | El nombre del departamento aparece aparte, incluso en medio de su grupo ("Riohacha…" / "La Guajira" / "Maicao…"). El municipio se identifica por nombre contra DIVIPOLA |
| Nombres repetidos | Armenia (Quindío y Antioquia), Sabanalarga (Atlántico, Antioquia, Casanare): se elige el municipio de más de 100 000 habitantes, el criterio de la propia tabla |
| Números ambiguos | "1 511 955 711" puede leerse de varias formas. Se elige la lectura cuya población implícita (casos ÷ incidencia × 100 000) se acerca a la del DANE sin superarla. Resultado: entre 0,85 y 1,10 en las 184 filas, estable por municipio |
| Número de página pegado | "Santander Barrancabermeja 148.6 319 90 77 29" (página 29): se descarta |
| Columnas que cambian | Semanas 4-12: "esperado" y "observado"; desde la 16: casos del periodo anterior y del último (4 semanas cada uno). `tipo_columnas` lo indica |
| Tabla parcial | Solo municipios con más de 100 000 habitantes en riesgo **y** por encima de lo esperado esa semana: un municipio ausente no tiene 0 casos |
| No encaja en `wns8-p38i` | Es acumulado de notificación, sin separar los eventos 210 y 220: forzarlo a ese esquema obligaría a inventar el evento y la semana |

## 13. Índice El Niño (ONI) · NOAA CPC

* **Qué es:** el Oceanic Niño Index, media móvil de 3 meses de la anomalía de la región Niño
  3.4. Se publica por temporadas solapadas (DJF, JFM, …), cada una centrada en un mes.
* **Dónde:** <https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt>. Comando:
  `uv run dengue-pipeline download-oni`.
* **En el repo:** `data/raw/clima/oni_mensual.csv` (1950 a hoy) y `oni_manifiesto.json` con
  URL, fecha, rango y SHA-256. Termina en `silver.enso_monthly`.
* **Uso:** predictor **rezagado** (el estado del clima se conoce con antelación, no es un
  resultado de dengue). Años de El Niño fuerte coinciden con epidemias grandes en Colombia
  (2010, 2013, 2024); no se usa el ONI del mes pronosticado como si fuera observado.
* **Trampa:** la etiqueta de temporada es el mes central (`DJF 2024` = enero de 2024). Si se
  leyera como el año de inicio se desplazaría un mes toda la serie.
