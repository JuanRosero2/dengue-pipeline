# Evaluación de modelos · DengueReady

Este documento reúne las métricas de todos los métodos de pronóstico, evaluados sobre los
**mismos municipios, meses y horizontes**. Cada modelo nuevo (T09-T11) debe compararse con
las líneas base de la tarea T08.

## Tarea T08 · Líneas base mensuales

**Cómo reproducir:** `uv run dengue-pipeline run` y después
`uv run python -m dengue_pipeline.forecast_monthly` (rezago 0) y
`uv run python -m dengue_pipeline.forecast_monthly --delay 1`. Los pronósticos quedan en
`data/gold/forecasts/baselines_monthly_delay{0,1}.parquet`.

### Diseño

| Elemento | Decisión |
|---|---|
| Series | `total_cases` y `hospitalized_cases` de `gold.municipality_monthly_cases` (mes de inicio de síntomas) |
| Municipios | Los 106 prioritarios con clima (T04), para comparar después con modelos que usan clima |
| Periodo de prueba | Enero de 2024 a diciembre de 2025: un año epidémico y uno posepidémico |
| Validación | Origen móvil cronológico: el pronóstico del mes *t* a horizonte *h* solo ve los meses hasta *t − h* (y *t − h − 1* con rezago 1). Mínimo 24 meses de historia. Nunca una partición aleatoria |
| Horizontes | 1, 2 y 3 meses |
| Rezago de publicación | 0 meses (optimista: datos consolidados) y 1 mes (más realista: las notificaciones llegan hasta 3 meses tarde) |
| Métricas | MAE y RMSE en casos por municipio y mes; WAPE = suma de errores absolutos ÷ suma de casos reales |
| Meses pico | El valor real supera el percentil 90 del municipio **antes de 2024** (sin usar el periodo de prueba) |

| Línea base | Qué hace |
|---|---|
| Persistencia | Repite el último mes publicado |
| Promedio móvil 3 | Promedia los últimos 3 meses publicados |
| Estacional ingenuo | Repite el mismo mes del año anterior |
| Promedio estacional | Promedia el mismo mes de todos los años anteriores (desde 2016) |

### Resultados

### Rezago de publicación: 0 meses


**Casos — MAE (WAPE) por horizonte**

| Línea base | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Persistencia | 35,6 (30 %) | 62,1 (52 %) | 83,5 (69 %) |
| Promedio móvil 3 | 57,7 (48 %) | 79,5 (66 %) | 97,2 (81 %) |
| Estacional ingenuo | 154,8 (128 %) | 154,8 (128 %) | 154,8 (128 %) |
| Promedio estacional | 96,5 (80 %) | 96,5 (80 %) | 96,5 (80 %) |

**Hospitalizados — MAE (WAPE) por horizonte**

| Línea base | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Persistencia | 13,0 (32 %) | 21,3 (52 %) | 28,2 (69 %) |
| Promedio móvil 3 | 19,6 (48 %) | 26,7 (65 %) | 32,4 (79 %) |
| Estacional ingenuo | 52,3 (127 %) | 52,3 (127 %) | 52,3 (127 %) |
| Promedio estacional | 32,0 (78 %) | 32,0 (78 %) | 32,0 (78 %) |

**Casos, horizonte 1 — WAPE por año y por régimen**

| Línea base | 2024 | 2025 | Meses normales | Meses pico |
|---|---|---|---|---|
| Persistencia | 28 % | 35 % | 37 % | 27 % |
| Promedio móvil 3 | 46 % | 54 % | 64 % | 43 % |
| Estacional ingenuo | 85 % | 260 % | 251 % | 88 % |
| Promedio estacional | 80 % | 81 % | 72 % | 83 % |

Cada celda resume 2 544 pronósticos (106 municipios × 24 meses).

### Rezago de publicación: 1 mes


**Casos — MAE (WAPE) por horizonte**

| Línea base | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Persistencia | 62,1 (52 %) | 83,5 (69 %) | 100,5 (83 %) |
| Promedio móvil 3 | 79,5 (66 %) | 97,2 (81 %) | 111,4 (93 %) |
| Estacional ingenuo | 154,8 (128 %) | 154,8 (128 %) | 154,8 (128 %) |
| Promedio estacional | 96,5 (80 %) | 96,5 (80 %) | 96,5 (80 %) |

**Hospitalizados — MAE (WAPE) por horizonte**

| Línea base | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Persistencia | 21,3 (52 %) | 28,2 (69 %) | 33,8 (82 %) |
| Promedio móvil 3 | 26,7 (65 %) | 32,4 (79 %) | 37,1 (90 %) |
| Estacional ingenuo | 52,3 (127 %) | 52,3 (127 %) | 52,3 (127 %) |
| Promedio estacional | 32,0 (78 %) | 32,0 (78 %) | 32,0 (78 %) |

### Dónde falla cada línea base

* **Persistencia** es la mejor a 1 mes (WAPE 30 % en casos, 32 % en hospitalizados), pero su
  error crece rápido con el horizonte (69 % a 3 meses) y **siempre llega tarde**: solo ve un
  aumento cuando ya ocurrió. Con 1 mes de rezago de publicación su error a 1 mes sube al 52 %.
* **Promedio móvil 3** suaviza el ruido pero reacciona aún más tarde a los cambios: peor que
  la persistencia en todos los horizontes.
* **Estacional ingenuo** falla en las dos direcciones: en 2024 subestima la epidemia porque
  copia 2023 (WAPE 85 %), y en 2025 la sobreestima porque copia la epidemia de 2024 (WAPE
  260 %). El dengue no repite el año anterior.
* **Promedio estacional** es estable (≈80 %) y no depende del horizonte, así que a 3 meses
  con rezago (83 % vs. 80 %) ya iguala o supera a la persistencia. Pero ignora por
  completo si el año es epidémico.

### Qué tienen que superar los modelos (T09-T11)

* **A 1 mes:** la persistencia (WAPE 30 % en casos sin rezago; 52 % con rezago de 1 mes).
* **A 2-3 meses:** la mejor entre persistencia y promedio estacional (69-80 %).
* **En meses pico**, que es cuando un hospital necesita prepararse: la persistencia (27 %).

La anticipación útil para un hospital está en 2-3 meses. Ahí las líneas base ya fallan
mucho, y es donde un modelo con historia reciente, estacionalidad y clima rezagado tiene
espacio para mejorar.

### Limitaciones

* Los microdatos están consolidados: en tiempo real el último mes está incompleto. Por eso
  se reporta también el rezago de 1 mes.
* Solo 2 años de prueba, uno de ellos excepcional (2024 tuvo 2,4 veces los casos de 2023: 312 826 frente a 128 597).
* Los municipios fueron elegidos por tener muchos casos en 2022-2024 (T04): los resultados
  valen para ellos, no para todo el país.
* El WAPE agrega todos los municipios: lo dominan los más grandes. El error por municipio
  está en los archivos de pronósticos.


## Tarea T10 · Regresión de Poisson y LightGBM

**Cómo reproducir** (requiere `uv sync --locked --extra ml`): `uv run dengue-pipeline run`
y después `uv run python -m dengue_pipeline.models_monthly` y
`uv run python -m dengue_pipeline.models_monthly --delay 1`. Pronósticos en
`data/gold/forecasts/models_monthly_delay{0,1}.parquet` e importancia de variables de LightGBM
en `feature_importance_delay{0,1}.parquet`.

### Diseño (sin fuga de información)

| Elemento | Decisión |
|---|---|
| Filas evaluadas | Exactamente las mismas de las líneas base (T08): 15 264 por rezago (106 municipios × 24 meses × 3 horizontes × 2 series) |
| Estrategia | Directa: un modelo por horizonte. El pronóstico del mes *t* a horizonte *h* solo usa información hasta *t − h* (*t − h − 1* con rezago) |
| Reentrenamiento | En cada mes de origen, solo con filas cuyo mes objetivo ya se había observado. Una prueba verifica que cambiar los datos posteriores al origen no cambia las variables |
| Variables de historia | Casos de los 3 últimos meses, promedios de 3, 6 y 12 meses, mismo mes del año anterior y promedio de ese mes en años previos, crecimiento reciente (todo en log), mes del año (seno y coseno) y log de la población |
| Variables de clima | Lluvia, temperatura y humedad del mes de origen y de los 2 anteriores, lluvia acumulada y temperatura media de esos 3 meses. **Nunca el clima del mes pronosticado** |
| Modelos | Regresión de Poisson (scikit-learn, con imputación y estandarización) y LightGBM con objetivo Poisson. Un solo modelo para todos los municipios |
| Hiperparámetros | Fijados antes de evaluar (Poisson α = 0,001; LightGBM 300 árboles, tasa 0,05, 15 hojas). No se ajustaron con el periodo de prueba |
| Ablación | Cada modelo se corrió también **sin clima** para medir su aporte |

### Resultados

#### Rezago de publicación: 0 meses


**Casos — WAPE por horizonte (MAE entre paréntesis)**

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima | 24,4 % (29,3) | 41,9 % (50,4) | 54,9 % (66,1) |
| Poisson sin clima | 25,1 % (30,2) | 43,7 % (52,6) | 57,1 % (68,8) |
| LightGBM con clima | 27,0 % (32,6) | 43,5 % (52,4) | 57,1 % (68,7) |
| LightGBM sin clima | 26,5 % (31,9) | 45,1 % (54,4) | 58,9 % (70,9) |
| Persistencia (línea base) | 29,5 % (35,6) | 51,6 % (62,1) | 69,3 % (83,5) |
| Promedio estacional (línea base) | 80,1 % (96,5) | 80,1 % (96,5) | 80,1 % (96,5) |
| Promedio móvil 3 (línea base) | 47,9 % (57,7) | 66,0 % (79,5) | 80,7 % (97,2) |
| Estacional ingenuo (línea base) | 128,5 % (154,8) | 128,5 % (154,8) | 128,5 % (154,8) |

**Hospitalizados — WAPE por horizonte (MAE entre paréntesis)**

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima | 27,5 % (11,3) | 43,2 % (17,7) | 55,0 % (22,6) |
| Poisson sin clima | 28,6 % (11,7) | 46,0 % (18,9) | 58,3 % (23,9) |
| LightGBM con clima | 30,0 % (12,3) | 44,7 % (18,4) | 58,2 % (23,9) |
| LightGBM sin clima | 30,4 % (12,5) | 47,2 % (19,4) | 61,2 % (25,1) |
| Persistencia (línea base) | 31,6 % (13,0) | 51,9 % (21,3) | 68,6 % (28,2) |
| Promedio estacional (línea base) | 77,8 % (32,0) | 77,8 % (32,0) | 77,8 % (32,0) |
| Promedio móvil 3 (línea base) | 47,7 % (19,6) | 64,9 % (26,7) | 78,9 % (32,4) |
| Estacional ingenuo (línea base) | 127,3 % (52,3) | 127,3 % (52,3) | 127,3 % (52,3) |

**Casos a 3 meses — WAPE por año y régimen**

| Método | 2024 | 2025 | Meses normales | Meses pico |
|---|---|---|---|---|
| Poisson con clima | 52,6 % | 62,1 % | 60,2 % | 53,2 % |
| Poisson sin clima | 55,1 % | 63,4 % | 67,8 % | 53,6 % |
| LightGBM con clima | 56,6 % | 58,4 % | 62,7 % | 55,2 % |
| LightGBM sin clima | 57,5 % | 63,0 % | 70,7 % | 55,0 % |
| Persistencia (línea base) | 66,8 % | 76,9 % | 97,7 % | 59,9 % |
| Promedio estacional (línea base) | 79,8 % | 80,9 % | 71,9 % | 82,8 % |
| Promedio móvil 3 (línea base) | 76,9 % | 92,3 % | 124,4 % | 66,1 % |
| Estacional ingenuo (línea base) | 85,2 % | 260,3 % | 250,8 % | 87,7 % |

#### Rezago de publicación: 1 mes


**Casos — WAPE por horizonte (MAE entre paréntesis)**

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima | 41,9 % (50,4) | 54,9 % (66,1) | 63,4 % (76,4) |
| Poisson sin clima | 43,7 % (52,6) | 57,1 % (68,8) | 65,2 % (78,6) |
| LightGBM con clima | 43,5 % (52,4) | 57,1 % (68,7) | 64,0 % (77,1) |
| LightGBM sin clima | 45,1 % (54,4) | 58,9 % (70,9) | 68,3 % (82,2) |
| Persistencia (línea base) | 51,6 % (62,1) | 69,3 % (83,5) | 83,5 % (100,5) |
| Promedio estacional (línea base) | 80,1 % (96,5) | 80,1 % (96,5) | 80,1 % (96,5) |
| Promedio móvil 3 (línea base) | 66,0 % (79,5) | 80,7 % (97,2) | 92,5 % (111,4) |
| Estacional ingenuo (línea base) | 128,5 % (154,8) | 128,5 % (154,8) | 128,5 % (154,8) |

**Hospitalizados — WAPE por horizonte (MAE entre paréntesis)**

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima | 43,2 % (17,7) | 55,0 % (22,6) | 62,9 % (25,8) |
| Poisson sin clima | 46,0 % (18,9) | 58,3 % (23,9) | 66,0 % (27,1) |
| LightGBM con clima | 44,7 % (18,4) | 58,2 % (23,9) | 64,9 % (26,7) |
| LightGBM sin clima | 47,2 % (19,4) | 61,2 % (25,1) | 69,4 % (28,5) |
| Persistencia (línea base) | 51,9 % (21,3) | 68,6 % (28,2) | 82,5 % (33,8) |
| Promedio estacional (línea base) | 77,8 % (32,0) | 77,8 % (32,0) | 77,8 % (32,0) |
| Promedio móvil 3 (línea base) | 64,9 % (26,7) | 78,9 % (32,4) | 90,4 % (37,1) |
| Estacional ingenuo (línea base) | 127,3 % (52,3) | 127,3 % (52,3) | 127,3 % (52,3) |

### Conclusiones

* **Poisson con clima es el mejor método en todos los horizontes, en las dos series y con
  los dos rezagos.** A 3 meses reduce el error un **21 %** frente a la mejor línea base:
  casos 54,9 % vs. 69,3 % (sin rezago) y 63,4 % vs. 80,1 % (con rezago de 1 mes);
  hospitalizados 55,0 % vs. 68,6 %.
* **No depende de unas pocas ciudades:** Poisson con clima tiene menor error medio que la
  persistencia en el 84-89 % de los 106 municipios, según el horizonte y la serie.
* **El clima aporta, pero poco:** baja el error de Poisson entre 0,7 y 3,3 puntos y lo
  mejora en el 64-76 % de los municipios. La historia reciente de casos pesa mucho más: en
  LightGBM a 3 meses, los casos del último mes concentran el 56 % de la importancia y la
  primera variable climática (temperatura de hace 2 meses) apenas el 1,6 %.
* **El modelo complejo no gana:** LightGBM es peor que Poisson en casi todas las celdas.
  Con 106 municipios y ocho años de historia, un modelo lineal en escala logarítmica
  generaliza mejor. Se elige el más simple que funciona.

### Dónde falla

* **Al arrancar una epidemia excepcional.** Sumando los 106 municipios, a 3 meses Poisson
  pronosticó unos 10 200 casos para marzo de 2024 y hubo 24 092; la persistencia (14 155)
  se acercó más. Ningún método anticipó la magnitud del inicio de 2024: el modelo aprende
  del pasado y 2024 no tenía precedente en la serie.
* **El error crece con el horizonte** (24 % a 1 mes, 55 % a 3 meses): a 3 meses el
  pronóstico sirve para dimensionar el orden de magnitud y la tendencia, no el número exacto.
* **Meses normales:** con pocos casos, el error relativo es alto para todos los métodos
  (60 % para Poisson a 3 meses).

### Selección para el producto (T11)

**Regresión de Poisson con clima**, con estas advertencias en la interfaz:
error esperado de ≈25 % a 1 mes y ≈55-63 % a 3 meses; tendencia a subestimar el arranque de
epidemias excepcionales; válido solo para los 106 municipios con clima.


## Pronóstico enero-marzo 2026 y contraste con el INS

**Cómo reproducir** (requiere `--extra ml`): `uv run python -m dengue_pipeline.forecast_2026`.
Archivos: `data/gold/forecasts/forecast_2026_q1.parquet` (pronóstico por municipio, mes y
serie, con rango del 80 %) y `forecast_2026_vs_bulletins.parquet` (contraste).

El modelo seleccionado (Poisson con clima) se entrenó con todos los meses hasta **diciembre
de 2025**, el último año cerrado de los microdatos, y pronosticó enero, febrero y marzo de
2026 para los 106 municipios. Esos meses ya ocurrieron, así que se contrastan con los
boletines oficiales del INS (T03) en lugar de solo presentarlos.

* **Rango del 80 %:** cuantiles 10 y 90 de la razón real / pronóstico que tuvo el mismo
  modelo en el backtest 2024-2025, por horizonte. Es una calibración de errores pasados, no
  una garantía estadística.
* **Comparación:** el boletín cuenta **notificaciones** y el pronóstico **inicios de
  síntomas**. Los 5 distritos son un solo municipio cada uno y se comparan uno a uno; el país
  solo de forma aproximada.
* Hospitalizados pronosticados (106 municipios): enero ≈ 2 019, febrero ≈ 1 992, marzo ≈ 1 979. El boletín no publica
  hospitalizados por entidad, así que no se pueden contrastar.

### Distritos (comparación uno a uno)

| Distrito | Mes | INS (notificados) | Pronóstico | Rango 80 % | Persistencia (dic. 2025) |
|---|---|---|---|---|---|
| Barranquilla | Enero | 544 | 566 | 278 – 1029 | 534 |
| Barranquilla | Febrero | 357 | 532 | 203 – 1290 | 534 |
| Barranquilla | Marzo | 360 | 434 | 127 – 1361 | 534 |
| Cartagena | Enero | 913 | 900 | 442 – 1634 | 945 |
| Cartagena | Febrero | 598 | 770 | 294 – 1865 | 945 |
| Cartagena | Marzo | 467 | 615 | 180 – 1931 | 945 |
| Santa Marta | Enero | 502 | 656 | 322 – 1190 | 633 |
| Santa Marta | Febrero | 382 | 556 | 212 – 1346 | 633 |
| Santa Marta | Marzo | 321 | 459 | 134 – 1439 | 633 |
| Cali | Enero | 139 | 171 | 84 – 310 | 145 |
| Cali | Febrero | 149 | 236 | 90 – 572 | 145 |
| Cali | Marzo | 128 | 298 | 87 – 935 | 145 |
| Buenaventura | Enero | 7 | 9 | 4 – 16 | 7 |
| Buenaventura | Febrero | 16 | 10 | 4 – 25 | 7 |
| Buenaventura | Marzo | 6 | 14 | 4 – 44 | 7 |

**Error (WAPE) en los 5 distritos:**

| Horizonte | Poisson con clima | Persistencia |
|---|---|---|
| 1 mes (enero) | 10,6 % | 8,5 % |
| 2 meses (febrero) | 40,8 % | 52,5 % |
| 3 meses (marzo) | 42,0 % | 76,6 % |
| **Total** | **28,1 %** | 39,9 % |

* **A 1 mes la persistencia es un poco mejor; a 2 y 3 meses el modelo es mucho mejor**
  (42 % contra 77 % en marzo): el mismo patrón del backtest 2024-2025.
* **Los 15 valores reales cayeron dentro del rango del 80 %**, pero los rangos son anchos
  (Cali en marzo: 87 a 935): el resultado indica que el rango es honesto, no que el
  pronóstico sea preciso.
* El modelo **sobreestimó** a Santa Marta y a Cali en febrero y marzo: los casos bajaron más
  rápido de lo que la historia sugería. Cartagena en enero: 900 pronosticados, 913 reportados.
* Son solo 15 comparaciones (5 distritos × 3 meses): sirve como verificación externa, no
  como evaluación principal (esa es el backtest de T10).

### Nacional (aproximado)

| Mes | INS Colombia | INS × 63,5 % | Pronóstico 106 municipios | Rango 80 % |
|---|---|---|---|---|
| Enero | 9 383 | 5 961 | 5 390 | 2 645 – 9 787 |
| Febrero | 8 889 | 5 647 | 5 327 | 2 031 – 12 909 |
| Marzo | 9 403 | 5 973 | 5 231 | 1 534 – 16 412 |

El pronóstico cubre solo los 106 municipios prioritarios. Si mantuvieran su peso de 2025
(63,5 % de los casos del país), el boletín implicaría las cifras de la tercera columna: el
pronóstico queda entre 5 % y 12 % por debajo. Ese peso es un supuesto, no una medición de 2026.
