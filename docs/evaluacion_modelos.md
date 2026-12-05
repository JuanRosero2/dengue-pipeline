# Evaluación de modelos · DengueMonitor

> **Qué está vigente.** La web usa lo descrito en "Actualización: clima de 2026, ajuste de
> hiperparámetros, ensamble y Chronos-2" y su reparto a municipios. La última sección prueba
> variables nuevas que **no** pasaron a la web. Las secciones anteriores (líneas base
> y modelos por municipio, contraste enero-marzo y primera versión por departamento) son el
> historial de cómo se llegó allí: sus cifras y su "selección para el producto" ya no describen
> la web.

Este documento reúne las métricas de todos los métodos de pronóstico, evaluados sobre los
**mismos municipios, meses y horizontes**. Cada modelo nuevo (T09-T11) debe compararse con
las líneas base de la tarea T08.

## Reproducir la referencia (baseline)

La foto de referencia con la que se comparan todas las mejoras queda en
`data/gold/forecasts/baseline/` (`entity_summary.json`, `entity_scores.parquet`,
`entity_scores_by_entity.parquet`). Se congela una vez y no se sobrescribe.

```bash
uv run dengue-pipeline run              # reconstruye el almacén desde los datos versionados
uv run python -m dengue_pipeline.forecast_monthly          # líneas base T08 (rezago 0)
uv run python -m dengue_pipeline.forecast_monthly --delay 1
uv run python -m dengue_pipeline.models_monthly            # Poisson y LightGBM T10
uv run python -m dengue_pipeline.forecast_entities         # modelo del producto (requiere --extra ml)
```

El arnés `dengue_pipeline.model_eval` resume cualquier backtest con la misma tabla
(`entity, month_start, horizon, model, actual, predicted`): MAE, RMSE, WAPE, sesgo, MASE y
cobertura por horizonte, año, régimen epidémico, tamaño de entidad y entidad. `MASE` es el
MAE del modelo dividido por el de la persistencia en las mismas filas; por debajo de 1 supera
a repetir el último mes. Un municipio es *pico* cuando su valor real supera el percentil 90
de su propia historia **antes** del periodo evaluado.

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


## Pronóstico desde diciembre de 2026 por departamento y distrito (decisión B)

**Por qué.** Los microdatos municipales terminan en diciembre de 2025. En 2026 solo hay
boletines semanales del INS por entidad territorial (32 departamentos sin sus distritos y 5
distritos). Con la historia municipal, el próximo mes que se puede pronosticar es enero de
2026, que ya pasó. Por eso el producto pronostica desde el boletín de noviembre de 2026 por
entidad y reparte cada cifra entre sus municipios.

**Cómo reproducir** (requiere `--extra ml`): `uv run dengue-pipeline run`, después
`uv run python -m dengue_pipeline.forecast_entities` y
`uv run python -m dengue_pipeline.forecast_web`. Archivos en `data/gold/forecasts/`:
`entity_scores.parquet` (métricas), `entity_forecast.parquet` (pronóstico),
`municipal_shares.parquet` (reparto) y `entity_summary.json`.

### Diseño

| Elemento | Decisión |
|---|---|
| Serie | Casos por entidad y mes: 2016-2025 de los microdatos (mes de inicio de síntomas) y enero-noviembre de 2026 de los boletines (casos entre cortes de fin de mes, escalados a los días del mes porque los periodos duran 4 o 5 semanas; una corrección negativa cuenta como 0) |
| Modelos | Poisson y LightGBM con las variables y los hiperparámetros de la tarea T10, **sin clima** (no hay clima de 2026 por entidad), y las cuatro líneas base |
| Horizontes | 1, 2, 3, 4, 5, 6, 9 y 12 meses; estrategia directa, un modelo por horizonte, reentrenado en cada origen |
| Evaluación A | Objetivos de enero de 2024 a diciembre de 2025, solo con microdatos (37 entidades × 24 meses) |
| Evaluación B | Objetivos de 2026: historia más boletines, que es exactamente como se hace el pronóstico. Mide además la mezcla de inicio de síntomas con notificaciones |
| Elección | El modelo con menor WAPE en **A**. B no se usa para elegir: es la prueba externa |
| Estado | **Disponible**: supera a la mejor línea base en A y en B, con WAPE ≤ 50 %. **Con advertencia**: la supera en A, pero no en B o erra más del 50 % (solo orden de magnitud). **No disponible**: no supera la línea base en A |
| Rango del 80 % | Percentiles 10 y 90 de real ÷ pronóstico del modelo elegido en A y B. Con solo A, en 2026 cubría entre el 57 y el 76 % de los valores reales |

### Resultados: WAPE por horizonte (%)

**A, historia 2024-2025**

| Modelo | 1 | 2 | 3 | 4 | 5 | 6 | 9 | 12 |
|---|---|---|---|---|---|---|---|---|
| **Poisson** | **17,5** | **33,1** | **46,1** | **54,0** | **59,6** | **64,0** | **71,6** | **70,8** |
| LightGBM | 20,8 | 37,1 | 51,5 | 60,3 | 67,7 | 72,1 | 73,0 | 75,2 |
| Persistencia | 23,2 | 42,0 | 57,0 | 69,9 | 80,8 | 89,8 | 106,1 | 111,8 |
| Promedio móvil 3 | 39,2 | 54,7 | 67,9 | 78,9 | 88,0 | 95,4 | 107,2 | 113,7 |
| Promedio estacional | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 |
| Estacional ingenuo | 111,8 | 111,8 | 111,8 | 111,8 | 111,8 | 111,8 | 111,8 | 111,8 |

**B, 2026 con boletines**

| Modelo | 1 | 2 | 3 | 4 | 5 | 6 | 9 | 12 |
|---|---|---|---|---|---|---|---|---|
| **Poisson** | 29,9 | 40,8 | 47,7 | 50,9 | 54,6 | 56,7 | 59,7 | 63,7 |
| LightGBM | **28,4** | **37,1** | **45,3** | **50,5** | 54,7 | 55,2 | 59,4 | 65,9 |
| Persistencia | 29,4 | 41,4 | 49,8 | 54,5 | 59,0 | 59,2 | 66,5 | 74,8 |
| Promedio móvil 3 | 37,4 | 46,0 | 52,3 | 55,0 | 57,3 | 58,9 | 67,3 | 79,6 |
| Promedio estacional | 79,0 | 79,0 | 79,0 | 79,0 | 79,0 | 79,0 | 79,0 | 79,0 |
| Estacional ingenuo | 74,8 | 74,8 | 74,8 | 74,8 | 74,8 | 74,8 | 74,8 | 74,8 |

**Poisson, otras métricas.** MAE y RMSE en casos por entidad y mes. El sesgo es la suma de
(pronóstico − real) ÷ casos reales. El MASE es el MAE ÷ el MAE de la persistencia en las
mismas filas (menor que 1: mejor que repetir el último mes).

| Evaluación | Horizonte | MAE | RMSE | Sesgo | MASE |
|---|---|---|---|---|---|
| A | 1 | 83,1 | 170,3 | −1,1 % | 0,76 |
| A | 3 | 218,2 | 521,6 | −14,0 % | 0,81 |
| A | 6 | 303,4 | 732,9 | −24,6 % | 0,71 |
| A | 12 | 335,3 | 819,3 | −47,0 % | 0,63 |
| B | 1 | 85,9 | 143,8 | −6,1 % | 1,02 |
| B | 2 | 117,1 | 211,9 | −6,0 % | 0,99 |
| B | 3 | 136,8 | 232,5 | −5,4 % | 0,96 |

### Estado de cada mes en la primera versión (reemplazado por la sección siguiente)

| Mes | Horizonte | Estado | Por qué |
|---|---|---|---|
| Diciembre de 2026 | 1 | Con advertencia | En 2026 la persistencia (29,4 %) fue un poco mejor que Poisson (29,9 %) |
| Enero de 2027 | 2 | **Disponible** | Supera a la línea base en A (33 % frente a 42 %) y en B (41 % frente a 41,4 %) |
| Febrero de 2027 | 3 | **Disponible** | 46 % frente a 57 % en A y 48 % frente a 50 % en B |
| Marzo, abril y mayo de 2027 | 4 a 6 | Con advertencia | Error del 51 al 64 %: solo da el orden de magnitud |
| Agosto y noviembre de 2027 | 9 y 12 | Con advertencia | Error del 60 al 72 %; apenas supera al promedio estacional en A |

Junio, julio, septiembre y octubre de 2027 no se evaluaron y la web no los ofrece.

### Reparto a municipios

Cada municipio recibe su parte de los casos de su entidad en 2023-2025. Para medir ese
reparto aislado, se repartieron los casos **reales** de cada entidad en 2025 con las partes
de 2022-2024: el WAPE municipal fue del **51 %**. Es error que se suma al del pronóstico
por entidad, y la web lo dice.

### Conclusiones y dónde falla

- **Los modelos superan a las líneas base en todos los horizontes de la evaluación A.** En
  2026 la ventaja es pequeña: a 1 mes, repetir el último boletín es igual de bueno.
- **En 2026 LightGBM fue mejor que Poisson a 1-3 meses**, pero no se cambió el modelo:
  elegir con B sería elegir con los datos de prueba. Lo siguiente sería un ensamble de los
  dos, elegido con A.
- **Subestima los brotes.** El sesgo es negativo en todos los horizontes y crece con ellos
  (−47 % a 12 meses en A): el modelo no anticipa la magnitud de un año epidémico.
- **El cambio de fuente pesa:** a 1 mes el error pasa del 17,5 % (A) al 29,9 % (B), en
  parte por comparar notificaciones con inicios de síntomas y por las correcciones de los
  boletines. Por ejemplo, Cali registró 40 casos en octubre de 2026, probablemente por una
  corrección, y luego 200: el modelo lee eso como un crecimiento fuerte.
- **Rango del 80 %:** cubrió 83 % (A) y 72 % (B) a 2 meses. En 2026 es más estrecho de lo
  que debería.
- **Clima, ajuste, ensamble y Chronos-2:** se agregaron después; ver la sección siguiente.
  Las tablas de arriba son la primera versión, sin ellos.

### Antes y después

| | Antes (web anterior) | Ahora |
|---|---|---|
| Meses mostrados | Enero y febrero de 2026, ya pasados al momento de la entrega | Diciembre de 2026 a noviembre de 2027, con su estado; además todos los meses observados de 2016 a 2026 |
| Modelo de la web | Stacking por mes de notificación, sin relación con la evaluación documentada | El mismo modelo evaluado aquí, con las métricas que muestra la web |
| Incertidumbre | Rango de 2022-2025 sin revisar en el año en curso | Rango calibrado con 2024-2026 y su cobertura publicada |
| Horizontes | 1 y 2 meses | 1 a 6, 9 y 12 meses, cada uno con su estado |


## Actualización: clima de 2026, ajuste de hiperparámetros, ensamble y Chronos-2

**Cómo reproducir.** `uv run python -m dengue_pipeline.climate_2026` (clima de enero a
noviembre de 2026; requiere internet) y luego `forecast_entities` y `forecast_web` como
arriba. Chronos-2 (`amazon/chronos-2`, 478 MB, licencia Apache 2.0) se descarga una vez a la
caché de HuggingFace; si no está, la evaluación sigue sin él.

| Elemento | Decisión |
|---|---|
| Clima | Lluvia, temperatura y humedad del mes de origen y los dos anteriores, más la lluvia acumulada y la temperatura media de 3 meses. Por entidad: el promedio de sus municipios prioritarios (106 en total), solo con meses completos. **Nunca el clima del mes pronosticado.** Las entidades sin municipios prioritarios lo imputan |
| Ajuste | Poisson: α ∈ {0,0001; 0,001; 0,01; 0,1}. LightGBM: (hojas, árboles) ∈ {(7, 200); (15, 300); (31, 400)}. Se eligieron con objetivos de **2022-2023** (horizontes 1, 3 y 6), antes de la evaluación A. Elegidos: α = 0,1 (casi no cambia nada: 45,39 % frente a 45,41 %) y LightGBM con 31 hojas y 400 árboles (46,1 % frente a 46,9 %) |
| Ensamble | Promedio de Poisson y LightGBM, con y sin clima |
| Chronos-2 | Sin entrenamiento con nuestros datos: en cada origen ve solo los meses hasta ese origen y pronostica 12 meses (mediana). Una prueba con un modelo espía verifica que nunca ve meses posteriores |
| Elección | Igual que antes: el menor WAPE en **A**. B no elige |
| Meses epidémicos | Meses cuyo valor real supera el percentil 90 de la entidad **antes** del periodo evaluado |

### WAPE por horizonte (%)

**A, historia 2024-2025**

| Modelo | 1 | 2 | 3 | 4 | 5 | 6 | 9 | 12 |
|---|---|---|---|---|---|---|---|---|
| **Poisson con clima** | **16,9** | **30,9** | **43,5** | **51,4** | **57,9** | **62,0** | 70,0 | 71,8 |
| Poisson | 17,6 | 33,2 | 46,2 | 54,0 | 59,7 | 64,1 | 71,7 | **70,8** |
| Ensamble con clima | 17,9 | 32,8 | 45,3 | 53,5 | 59,2 | 62,7 | **67,9** | 72,3 |
| Ensamble | 17,9 | 34,4 | 48,3 | 56,1 | 61,4 | 65,6 | 70,2 | 72,0 |
| LightGBM con clima | 21,4 | 37,3 | 49,7 | 58,5 | 64,7 | 68,6 | 72,1 | 77,3 |
| LightGBM | 21,0 | 37,6 | 52,4 | 60,9 | 67,0 | 72,2 | 73,9 | 76,3 |
| Chronos-2 | 20,2 | 34,5 | 47,3 | 57,5 | 65,8 | 70,5 | 79,9 | 84,3 |
| Persistencia | 23,2 | 42,0 | 57,0 | 69,9 | 80,8 | 89,8 | 106,1 | 111,8 |
| Promedio estacional | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 | 72,4 |

**B, 2026 con boletines**

| Modelo | 1 | 2 | 3 | 4 | 5 | 6 | 9 | 12 |
|---|---|---|---|---|---|---|---|---|
| Poisson con clima | 28,7 | 39,4 | 47,7 | 50,8 | 53,6 | 56,4 | 59,8 | 64,8 |
| Poisson | 30,4 | 42,0 | 48,9 | 52,1 | 55,3 | 57,0 | 59,7 | 63,9 |
| Ensamble con clima | 26,8 | 36,3 | 42,2 | 46,5 | 49,5 | 52,0 | 57,3 | 63,3 |
| LightGBM con clima | **26,1** | **35,6** | 42,3 | 47,2 | 49,7 | 52,7 | 59,7 | 64,9 |
| Chronos-2 | 28,6 | 37,3 | 44,9 | 48,2 | 52,1 | 52,1 | **54,6** | **60,8** |
| Persistencia | 29,4 | 41,4 | 49,8 | 54,5 | 59,0 | 59,2 | 66,5 | 74,8 |
| Promedio móvil 3 | 37,4 | 46,0 | 52,3 | 55,0 | 57,3 | 58,9 | 67,3 | 79,6 |

**A, solo meses epidémicos (WAPE %)**

| Modelo | 1 | 2 | 3 | 6 | 12 |
|---|---|---|---|---|---|
| Poisson con clima | **16,2** | **30,1** | **42,3** | **59,6** | 73,4 |
| Poisson | 16,7 | 31,5 | 43,3 | 60,0 | **72,2** |
| Chronos-2 | 20,8 | 35,4 | 47,2 | 68,7 | 76,7 |
| Persistencia | 22,2 | 38,9 | 50,3 | 73,3 | 78,3 |

### Estado de cada mes (versión final, corte de noviembre de 2026)

| Mes | Horizonte | Modelo elegido | Error A | Error B (mejor línea base) | Estado |
|---|---|---|---|---|---|
| Diciembre de 2026 | 1 | Poisson con clima | 16,9 % | 28,7 % (29,4 %) | **Disponible** |
| Enero de 2027 | 2 | Poisson con clima | 30,9 % | 39,4 % (41,4 %) | **Disponible** |
| Febrero de 2027 | 3 | Poisson con clima | 43,5 % | 47,7 % (49,8 %) | **Disponible** |
| Marzo, abril y mayo de 2027 | 4 a 6 | Poisson con clima | 51 a 62 % | 51 a 56 % | Con advertencia (error mayor al 50 %) |
| Agosto de 2027 | 9 | Ensamble con clima | 67,9 % | 57,3 % | Con advertencia |
| Noviembre de 2027 | 12 | Poisson | 70,8 % | 63,9 % | Con advertencia |

El rango del 80 % cubrió en 2026 entre el 68 % (1 mes) y el 83 % (9 meses) de los valores
reales.

### Conclusiones de la actualización

- **El clima rezagado sí aporta por entidad:** Poisson con clima mejora a Poisson en todos los
  horizontes de 1 a 9 meses, en A y en B. Diciembre de 2026 pasa a "disponible" porque ahora
  supera a la persistencia también en 2026.
- **El ajuste de hiperparámetros casi no cambia nada:** Poisson es insensible a α y LightGBM
  gana menos de un punto. La mejora viene del clima, no del ajuste.
- **LightGBM con clima y Chronos-2 fueron los mejores en 2026,** pero peores en 2024-2025.
  2026 es un año de brote y con otra fuente de datos (boletines). Elegirlos por B sería
  elegir con los datos de prueba. Para la próxima versión: elegir con una ventana que
  incluya 2026 una vez cerrado el año.
- **Chronos-2, sin entrenar con nuestros datos, es competitivo a corto plazo,** pero se
  degrada a largo plazo en la historia: 84 % a 12 meses, peor que el promedio estacional.
- **Sigue subestimando los brotes** (sesgo negativo). En meses epidémicos el error es
  parecido al general, no peor.
- **El error de cada horizonte por departamento y distrito** está en
  `data/gold/forecasts/entity_scores_by_entity.parquet`.

### Antes y después (versión final)

| | Web anterior | Primera versión (B) | Versión final |
|---|---|---|---|
| Error a 1 mes en 2026 | No medido | 29,9 % (peor que la persistencia) | **28,7 %** (mejor que la persistencia) |
| Error a 2 meses en 2026 | No medido | 40,8 % | **39,4 %** |
| Meses "disponibles" | 0 (mostraba meses ya pasados) | 2 | **3** (diciembre, enero y febrero) |
| Modelos comparados | Stacking sin documentar | Poisson, LightGBM y 4 líneas base | Además: con clima, ensamble y Chronos-2, con hiperparámetros ajustados antes de evaluar |

## Reparto a municipios con la tabla municipal de los boletines de 2026

**Fuente.** Cada boletín de 2026 trae la tabla *"Municipios por encima de lo esperado según
canal endémico de dengue con población mayor a 100 000 habitantes en riesgo"*: casos
acumulados en 2026 por municipio. La extrae `dengue-pipeline extract-bulletin-municipalities`
(Felipe) y queda versionada en `data/raw/boletines_2026/municipios_boletin_2026.csv`: 184
filas, 37 municipios y 11 boletines.

**Cómo se usa.**

- **Municipio listado:** su peso de 2026 = sus casos acumulados en el último boletín que lo
  lista ÷ los casos acumulados de su departamento (sin distritos) en ese mismo boletín. Así
  quedan 34 municipios; los 3 distritos listados son su propia entidad.
- **Resto del departamento:** se reparte lo que queda entre los demás municipios según su
  peso de 2023-2025. Los pesos siguen sumando 1 por entidad.
- **Un municipio que no aparece no tiene 0 casos.** Solo significa que no estaba por encima
  de lo esperado, y conserva su peso histórico ajustado.

**Qué tan equivocado estaba el reparto histórico.** Con el peso de 2023-2025, los casos de
2026 de esos 34 municipios se habrían estimado con un **WAPE del 31 %** y un sesgo del
**−12 %** (subestimados). Ejemplos de cambio de peso:

- Cartago dentro del Valle sin sus distritos: de 6 % a 42 %.
- Villavicencio en el Meta: de 49 % a 70 %.
- Bucaramanga en Santander: de 32 % a 39 %.

**Límites.** La tabla es parcial: solo municipios grandes, y solo cuando estaban por encima de
lo esperado. Además cuenta notificaciones y no inicio de síntomas. Por eso corrige el reparto
de esos municipios, pero no permite un pronóstico municipal propio.

## Actualización: historia 2007-2025, ONI y variables nuevas

**Qué cambió (fase 1-2).**

- **Más historia:** los microdatos se agregaron desde **2007** (antes 2016). La tabla del
  producto sigue en 2016-2025; el entrenamiento dispone de
  `gold.municipality_monthly_cases_history` (2007-2025).
- **El Niño (ONI):** `silver.enso_monthly` (NOAA, 1950-hoy) se usa como predictor rezagado
  (`oni_lag0..2`, `oni_mean3`). Se conoce con antelación, nunca se usa el ONI del mes
  pronosticado como si fuera observado.
- **Variables de historia:** se agregaron lags 3 y 6, crecimiento a 3 meses, relación
  media móvil 3 / 12, el segundo armónico del mes y el **nivel de la entidad** (media de sus
  meses hasta el origen, como intercepto jerárquico aproximado). Todas se calculan solo con
  meses hasta el origen (pruebas de no-fuga actualizadas).
- **Evaluación:** el arnés `dengue_pipeline.model_eval` resume MAE, RMSE, WAPE, sesgo, MASE y
  cobertura por horizonte, año, régimen, tamaño y entidad; incluye bandas empíricas y métricas
  de alerta (precisión/recall).

**Resultados (T10, mismos municipios, meses y horizontes que las tablas de arriba).**

Casos, WAPE % (MAE entre paréntesis), rezago 0:

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima (nuevo) | **22,8 %** | **38,3 %** | **50,3 %** |
| Poisson con clima (anterior) | 24,4 % | 41,9 % | 54,9 % |
| LightGBM con clima (nuevo) | 25,1 % | 39,2 % | 50,0 % |
| LightGBM con clima (anterior) | 27,0 % | 43,5 % | 57,1 % |
| Persistencia (línea base) | 29,5 % | 51,6 % | 69,3 % |

Casos, WAPE %, rezago de 1 mes:

| Método | 1 mes | 2 meses | 3 meses |
|---|---|---|---|
| Poisson con clima (nuevo) | **38,3 %** | **50,3 %** | **58,2 %** |
| Poisson con clima (anterior) | 41,9 % | 54,9 % | 63,4 % |
| LightGBM con clima (nuevo) | 39,2 % | 50,0 % | 58,7 % |
| LightGBM con clima (anterior) | 43,5 % | 57,1 % | 64,0 % |

Hospitalizados, WAPE %, rezago 0: Poisson con clima **26,2 % / 40,4 % / 52,0 %** (antes
27,5 % / 43,2 % / 55,0 %); LightGBM con clima 27,2 % / 40,6 % / 53,2 % (antes
30,0 % / 44,7 % / 58,2 %).

**Lectura.** Las variables nuevas mejoran a Poisson entre 1,3 y 4,0 puntos de WAPE en casos y
entre 1,1 y 3,2 en hospitalizados, en los dos rezagos. LightGBM mejora aún más y ahora empata
o supera a Poisson a 2-3 meses en casos; el ensamble y el ajuste de pesos quedan como
siguiente paso. El clima y el ONI ayudan, pero la historia reciente de casos sigue pesando
más. Persisten dos fallos conocidos: se subestima el arranque de epidemias excepcionales y el
error crece con el horizonte.

**Piezas listas para la siguiente comparación (sin ejecutar aún el backtest pesado).**

- `dengue_pipeline.learned_ensemble`: pesos no negativos por horizonte ajustados fuera de
  tiempo (NNLS), en lugar de la media simple.
- `models_monthly.OPTIONAL_MODELS`: candidato LightGBM con objetivo Tweedie para colas
  pesadas; se compara con `backtest_models(..., factories=OPTIONAL_MODELS)` sin tocar los
  modelos del producto.
- `dengue_pipeline.facility_forecast`: reparto entidad → municipio → hospitalización → sede,
  conservando totales y dejando nulo (no cero) cuando falta una participación. Comando:
  `uv run dengue-pipeline forecast-facilities`.
- Clima extendido: `download-climate --extended` solicita temperatura mín/máx, punto de rocío,
  ET0, humedad del suelo y horas de lluvia (requiere cuota de Open-Meteo).

**Gate de retos.** `make gate` verifica los 10 retos. Al cierre de esta fase pasan 8 de 10;
quedan pendientes la extracción de todas las semanas de 2026 (reto 4) y la temperatura y
humedad nacionales del IDEAM (reto 8), que dependen de descargas pesadas. No se marca como
cumplido nada que no tenga datos reales detrás.

## Las variables nuevas en el modelo de la web: probadas y no adoptadas

La sección anterior mide las variables nuevas en la tabla de municipios (T10). También se
probaron, el 5 de diciembre de 2026, en el modelo que usa la web (departamento y distrito),
sin Chronos-2.

| WAPE %, Poisson elegido | 1 mes | 2 meses | 3 meses | 6 meses |
|---|---|---|---|---|
| 2024-2025, anterior (el de la web) | 16,9 | 30,9 | 43,5 | 62,0 |
| 2024-2025, variables nuevas | 16,3 | 28,8 | 39,7 | 55,9 |
| 2026, anterior (el de la web) | 28,7 | 39,4 | 47,7 | 56,4 |
| 2026, variables nuevas | 27,8 | 39,4 | 47,4 | 57,7 |

Las pruebas históricas mejoran un poco, pero **el pronóstico a futuro no es creíble**: el país
pasaría de 18.022 casos en noviembre de 2026 a unos 34.500 en diciembre y a unos 600 en
noviembre de 2027. La causa es el índice El Niño: en octubre de 2026 vale 2,73, por encima del
máximo visto al entrenar (2,5), y la regresión de Poisson extrapola. Al quitar solo el ONI,
diciembre baja a unos 21.400.

**Decisión:** el modelo de la web conserva sus variables anteriores
(`PRODUCT_COUNT_FEATURES` en `forecast_entities.py`). Las variables nuevas siguen disponibles
en la tabla de municipios. Para adoptarlas habría que evaluarlas sin ONI, o limitar el ONI al
rango de entrenamiento, y revisar el pronóstico además del error histórico.
