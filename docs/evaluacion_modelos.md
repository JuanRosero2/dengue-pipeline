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
