# Calidad de la lluvia IDEAM

Este documento explica qué se marca, qué se excluye de la versión limpia y por qué.
La regla general es: **no borrar datos crudos**. Todo se conserva en
`silver.ideam_daily_precipitation`; las decisiones se expresan con banderas y con una
segunda columna agregada.

## Evidencia

Con la descarga nacional 2024-2025 usada en esta rama:

- 196.735 días-estación y 631 estaciones.
- 44.642 días-estación con más de 144 lecturas (22,7 %).
- 1.377 días-estación con lluvia negativa o mayor a 300 mm.
- Máximo de lecturas en un día: 5.756 (`GUAYABETAL POLLO OLIMPICO`, Cundinamarca).
- Máxima lluvia diaria: 4.507,546 mm (`CERTEGUI`, Chocó, 2024-10-24).
- En el piloto original ya se había observado un caso de 825,8 mm en Juan de Acosta,
  Atlántico, y días con 16.416 lecturas.

Estos valores no son lluvia real: son el resultado de lecturas repetidas, sensores
duplicados o valores instantáneos sin validar. El IDEAM advierte que las lecturas
automáticas son instantáneas y no están validadas.

## Banderas

Cada fila diaria recibe:

| Bandera | Regla | Significado |
|---|---|---|
| `duplicate_readings` | `n_lecturas > 144` | Más de una lectura cada 10 minutos; suele indicar duplicados o varios sensores. |
| `impossible_value` | `precipitacion_mm < 0` o `> 300` | Valor fuera del rango físicamente plausible para un día. |
| `suspicious_reading` | cualquiera de las anteriores | Fila que no entra en la versión limpia. |
| `quality_flag` | `ok`, `duplicate`, `impossible` | Etiqueta legible para el producto. |

Además, `silver.ideam_station_month_coverage` marca `month_without_data` cuando una
estación tiene menos del 66 % de los días del mes.

## Versión limpia

`silver.ideam_weekly_precipitation` calcula dos promedios:

- `mean_precipitation_mm`: promedio de todas las estaciones y días, sin filtrar.
- `mean_precipitation_mm_clean`: promedio usando solo días no sospechosos.

La versión limpia **no interpola** meses sin datos ni reemplaza estaciones faltantes.
Si una estación no tiene días válidos en la semana, su aporte queda por fuera del
promedio limpio. El número de estaciones y días usados queda visible en
`stations_with_data`, `clean_station_days` y `suspicious_days`.

## Por qué no se eliminan del todo

- Una lectura repetida puede ser un sensor legítimo con mayor frecuencia; el producto
  debe poder auditar el crudo.
- Un valor extremo puede ser una lluvia real intensa mal medida; descartarlo sin
  evidencia sesga los eventos extremos.
- El equipo de modelos puede elegir la columna cruda o la limpia y justificar su
  decisión.

## Comparación con estaciones vecinas

Para un día y municipio se comparan las estaciones disponibles. Un valor aislado muy
superior al de las estaciones vecinas se considera sospechoso; si varias estaciones de
la zona reportan lluvia alta, el evento es más creíble. Esta comparación se documenta
en el análisis, pero no se aplica como filtro automático en el pipeline para no borrar
eventos extremos reales.

## Limitaciones

- La descarga nacional actual cubre 2024-2025; la caché mensual permite ampliar el
  rango sin repetir meses.
- La lluvia es una suma diaria de lecturas de 10 minutos; no es un dato validado por
  el IDEAM.
- Un día con más de 144 lecturas no siempre es duplicado: puede haber varios sensores.
- Los meses sin datos no se corrigen; se reportan como faltantes.
