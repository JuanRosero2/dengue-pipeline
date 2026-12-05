# 🦟 DengueMonitor

**Cuántos casos de dengue se esperan en Colombia, dónde, y qué hospitales los recibirían.**

Hackathon Loka × WIE ICESI 2026 · Reto "Innovando contra el dengue"

**Demo en línea:** <https://juanrosero2.github.io/dengue-pipeline/>  
**Presentación y video:** [docs/presentacion/](docs/presentacion/)

## El problema

Las secretarías de salud y los hospitales se enteran del aumento de dengue cuando ya está
pasando. La información para anticiparlo es pública, pero está repartida en boletines en
PDF, microdatos que solo cubren años cerrados y servicios de clima y de capacidad
hospitalaria que nadie cruza.

**Para quién:** epidemiólogos de secretarías de salud y responsables de planeación en
clínicas y hospitales.

## Qué hace

* **Mapa de Colombia** por departamento, municipio y sede hospitalaria (1 819 sedes con camas).
* **Casos observados** de 2016 a noviembre de 2026 y **pronóstico** de diciembre de 2026 a
  noviembre de 2027, cada mes con su rango del 80 % y una etiqueta de confianza.
* **Hospitalizaciones esperadas** y, por hospital, de qué municipios llegan sus pacientes.
* **Reportes** formales por país, departamento, municipio, ciudad u hospital, para descargar
  en PDF o imprimir.
* **Pregúntale a los datos:** encima del mapa se escribe una pregunta ("municipio con más casos
  en marzo de 2024"). Gemini solo la convierte en un filtro; las cifras las calcula la página.
* **¿Habría acertado?:** al elegir un mes pasado (desde 2019) se ve lo que el modelo habría
  pronosticado 1 a 3 meses antes frente a lo que ocurrió, por país o departamento.
* **Clínicas cercanas:** en la ficha de un hospital, hasta 5 sedes con pacientes de dengue
  registrados, con su distancia en línea recta dibujada en el mapa. No indica si tienen cupo.
* **Asistente de gráficas por hospital:** la persona escribe qué quiere ver y la IA elige las
  gráficas; las cifras las pone el programa.
* **Contexto:** casos 2026 de los boletines del INS y titulares recientes de dengue y clima.
  Las noticias **no** cambian el pronóstico.

## ¿Funciona mejor que lo que existe?

Lo más usado hoy es mirar el último dato y suponer que se repite (*persistencia*). Medimos
ambos con la misma regla: el error porcentual (WAPE, **menor es mejor**) por departamento y
distrito, usando en cada fecha solo lo que ya se conocía.

| Anticipación | 2024-2025: DengueMonitor | 2024-2025: persistencia | 2026: DengueMonitor | 2026: persistencia |
|---|---|---|---|---|
| 1 mes | **16,9 %** | 23,2 % | **28,7 %** | 29,4 % |
| 2 meses | **30,9 %** | 42,0 % | **39,4 %** | 41,4 % |
| 3 meses | **43,5 %** | 57,0 % | **47,7 %** | 49,8 % |

En 2024-2025 el error baja cerca de una cuarta parte. **En 2026 la ventaja es pequeña**
(entre 0,7 y 2,1 puntos) y así lo decimos.

### Dónde falla

* **Subestima los brotes:** en promedio pronostica de menos, y más cuanto más lejos.
* **A 4 meses o más solo da el orden de magnitud** (error mayor al 50 %): la página lo marca
  "con advertencia".
* **El dato por municipio y por hospital es un reparto**, no un pronóstico propio: se toma la
  cifra del departamento o distrito y se divide según la historia. El reparto agrega error.
* **Los boletines de 2026 cuentan notificaciones y son preliminares**; la historia cuenta
  inicio de síntomas.
* **Camas instaladas no son camas libres.** No se conoce la ocupación.
* Algunas sedes no tienen ubicación exacta y no se dibujan en el mapa.

Detalle completo: [evaluación de modelos](docs/evaluacion_modelos.md).

## Método

Comparamos **regresión de Poisson, LightGBM, un ensamble de ambos y Chronos-2** (modelo
fundacional de series de tiempo), con y sin clima rezagado, contra cuatro líneas base. Un
modelo por horizonte, separación por tiempo y sin usar el clima del mes pronosticado. El
modelo se elige con 2024-2025; 2026 queda como prueba externa. Para los meses de 1 a 6 se
usa **Poisson con clima**: tuvo el menor error en la evaluación de elección y es el más
sencillo de explicar.

## Cómo ejecutarlo

### Solo ver la aplicación

Necesitas [Python 3](https://www.python.org/downloads/) e internet (el mapa de calles se
carga en línea).

| Sistema | Qué hacer |
|---|---|
| Windows | Doble clic en `iniciar.bat` |
| Linux o macOS | `./iniciar.sh` |
| A mano | `python -m http.server 8000 --bind 127.0.0.1 --directory web/demo` y abrir <http://127.0.0.1:8000> |

Las gráficas elegidas por IA usan Gemini a través de un [servidor intermedio](proxy/README.md)
que guarda la clave; necesita internet. Si Gemini no responde se intenta con
[Ollama](https://ollama.com) (`gemma3:4b`) en el mismo computador, y si tampoco está se dibujan
las gráficas estándar. La IA solo elige qué dibujar: nunca escribe ni calcula las cifras. A
Google le llegan los nombres de los datos marcados y la frase escrita.

### Reproducir los datos y el pronóstico

Con [uv](https://docs.astral.sh/uv/):

```bash
uv sync --locked --extra ml
uv run dengue-pipeline run                                  # bronce → plata → oro, sin internet
uv run python -m dengue_pipeline.climate_2026               # clima 2026 (internet)
uv run --extra ml python -m dengue_pipeline.forecast_entities
uv run python -m dengue_pipeline.forecast_web               # escribe web/demo/forecast.js
uv run pytest -m "not network"                              # pruebas
```

## Datos

| Fuente | Para qué | Periodo |
|---|---|---|
| SIVIGILA, microdatos (INS) | Casos y hospitalizados por municipio, mes y sede | 2016-2025 |
| Boletín Epidemiológico Semanal (INS) | Situación y casos del año en curso | 2026 |
| REPS vía SISPRO (MinSalud) | Sedes, camas instaladas y coordenadas | corte 2023 |
| DANE: DIVIPOLA, MGN y proyecciones | Códigos, límites y población | 2025 |
| Open-Meteo (CC BY 4.0) | Clima en 106 municipios prioritarios | 2016-2026 |
| IDEAM (datos.gov.co) | Lluvia, con revisión de calidad | piloto |
| OpenStreetMap | Mapa de calles y ubicación de algunas sedes | actual |
| Google News RSS | Titulares con enlace a su fuente | últimos 90 días |

Los microdatos individuales **no** están en el repositorio: solo conteos agregados.
Detalle: [fuentes](docs/fuentes.md) y [diccionario de datos](docs/diccionario_de_datos.md).

### Calidad: problemas encontrados y cómo se resolvieron

* El boletín cambia de formato durante el año. Cada tabla se valida contra su fila de total:
  las 11 de 2026 suman exactamente.
* La etiqueta de ubicación de REPS no es confiable: la precisión se calcula con las
  coordenadas.
* El agregado oficial se usa para validar los microdatos: diferencia de 0,48 %.
* Lluvia del IDEAM con lecturas repetidas e imposibles: se marcan sin borrar el dato crudo
  ([detalle](docs/calidad_lluvia.md)).
* Un dato que falta es "sin dato", nunca 0. Los conteos de 1 a 4 se muestran como
  "menos de 5".

## Cómo está organizado

```text
src/dengue_pipeline/   extracción, calidad, modelos y archivos para la web
sql/                   transformaciones: silver y gold
data/                  datos crudos agregados, referencias y tablas oro
web/demo/              la aplicación (HTML, JavaScript y SVG; las cifras no necesitan servidor)
proxy/                 servidor mínimo que guarda la clave de Gemini
tests/                 pruebas automáticas
docs/                  fuentes, arquitectura, evaluación y guías
```

El flujo es bronce → plata → oro sobre DuckDB. Ver [arquitectura](docs/arquitectura.md).
Pruebas y revisiones (ruff, sqlfluff, mypy estricto, pytest) corren en GitHub Actions.

El proyecto parte del [taller de ingeniería de datos](docs/taller.md) de la hackathon.

## Equipo

Sebastián Cosme · Juan David Rosero Gómez · Felipe Rivas · Seraph (Matatrolls)

## Licencia

Código bajo licencia [MIT](LICENSE). Los datos pertenecen a sus fuentes.

> DengueMonitor es un prototipo de apoyo a la planeación. No es un sistema oficial de
> vigilancia ni reemplaza el criterio clínico o epidemiológico.
