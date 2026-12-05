# Pitch DengueMonitor · 6 minutos + 4 de preguntas

## Cómo usarlo

- **Presentador 1** explica las diapositivas 1 a 5 (0:00 a 3:00). **Presentador 2** narra el video (3:00 a 6:00).
- Abrir `DengueMonitor-final.pptx` y presentar con F5. El guion también está en las notas del orador.
- En la diapositiva 5, clic en **▶ Ver demo**. Si no reproduce: abrir `demo-denguemonitor.mp4` (está en la misma carpeta).
- Al terminar el video, pasar a la diapositiva 6 y dejarla durante las preguntas.
- El video no tiene sonido: la voz es de Presentador 2.

---

## Parte 1 · Diapositivas (0:00 a 3:00)

### 1 · El paciente (0:00 a 0:25)

> Imaginemos que tenemos dengue. Llegamos a urgencias y escuchamos esa frase. El mes pasado, esta clínica de Cali atendió a 20 pacientes con dengue. Este mes llegaron 200. Faltan insumos y el equipo ya no da abasto.

Es un escenario hipotético. Si pueden, digan "en este escenario, una clínica de Cali", para que nadie crea que son datos de una clínica real.

### 2 · La decisión (0:25 a 0:55)

> Volvamos un mes atrás. La coordinadora todavía puede tomar estas tres decisiones. Para ella creamos DengueMonitor. Estimamos los casos de dengue en su territorio y usamos el historial de la sede para orientar su preparación. El equipo gana tiempo y el paciente puede llegar a una clínica mejor preparada.

### 3 · La evidencia (0:55 a 1:30)

> Estas dos cifras deben coincidir. El formato del boletín cambia y una fila puede perderse al extraerla. Por eso nuestro código suma los territorios y verifica el resultado contra el total publicado. Después integramos el historial de casos, el clima y los registros hospitalarios.

### 4 · La prueba (1:30 a 2:20)

> Nuestra referencia fue sencilla: suponer que el próximo mes se repetirá el último dato. Comparamos varios métodos y elegimos Poisson con clima. En el primer período redujo el error en 6,3 puntos. En 2026, que reservamos para probarlo, la ventaja fue menor: 0,7 puntos.

### 5 · La clínica (2:20 a 3:00)

> La coordinadora elige un mes y consulta el escenario para su clínica. El modelo puede subestimar un brote, así que ella contrasta esta cifra con sus camas libres, los turnos y el inventario. Veamos qué información tendría hoy una coordinadora de urgencias en Cali.

**Clic en ▶ Ver demo.**

---

## Parte 2 · El video narrado (3:00 a 6:00)

La columna "Video" es el reloj del video. Los rótulos en pantalla marcan cada tramo: si se adelantan, esperen al rótulo.

| Video | Rótulo en pantalla | Qué decir |
|---|---|---|
| 0:00 a 0:14 | DengueMonitor | "Esta es la herramienta. Para diciembre se esperan en Colombia unos 21.500 casos, con un rango. Y debajo, el mapa." |
| 0:14 a 0:28 | El mes que quieras | "Se puede cambiar el mes. Cuando el plazo es largo, la página advierte que la cifra solo sirve como orden de magnitud. No lo escondemos." |
| 0:28 a 0:41 | Pregúntale a los datos | "También se puede preguntar con palabras: municipio con más casos en marzo de 2024. Cali. La cifra la calcula la página, así que la inteligencia artificial no la puede inventar." |
| 0:41 a 1:01 | Del país al municipio | "Bajamos de nivel: Valle del Cauca y luego Cali. Aparecen las sedes y, debajo, a qué hospitales van sus pacientes, las noticias y el clima." |
| 1:01 a 1:13 | Hospital por hospital | "Llegamos a un hospital, Fundación Valle del Lili: para diciembre, 59 casos esperados, entre 32 y 96." |
| 1:13 a 1:27 | Si no hay cupo | "Si no hay cupo, vemos las clínicas con camas más cercanas y su distancia en línea recta. No sabemos si tienen cama libre: hay que llamar antes de remitir." |
| 1:27 a 1:51 | Todo sigue la fecha | "Todo lo de la sede cambia con la fecha. En diciembre de 2023 vemos lo que de verdad pasó: hospitalizados mes a mes y de dónde venían. Volvemos a diciembre de 2026 y vemos lo esperado. Cuando un dato solo existe para 2025, la página lo dice." |
| 1:51 a 2:12 | Reporte institucional | "Para llevarlo a una reunión: un informe formal del hospital, con resumen, indicadores, evolución y limitaciones. Se descarga en PDF o se imprime." |
| 2:12 a 2:27 | ¿Habría acertado? | "¿Habría acertado? Para diciembre de 2023, el modelo habría dicho unos 16.400 casos y ocurrieron 19.200. Repetir el último dato daba 14.900. No es una prueba a ciegas, pero muestra cuánto se equivoca." |
| 2:27 a 2:43 | Predicciones · Clima | "Aquí la historia observada, lo que viene y su rango. Y la lluvia y la temperatura del municipio." |
| 2:43 a 2:53 | Reportes y gráficas | "Los reportes y las gráficas usan el mismo lugar y la misma fecha que el mapa." |
| 2:53 a 3:00 | Cierre | "Está en línea para que lo prueben." |

### Diapositiva 6 · Cierre

> Si anticipamos el dengue, ganamos tiempo para salvar vidas. Gracias.

---

## Preguntas probables (4 minutos)

Respondan en dos frases. Si no saben algo, díganlo. Hay dos diapositivas de respaldo: modelo y reproducción.

**¿Por qué no usaron redes neuronales?**
Probamos Chronos-2, un modelo grande ya entrenado. En 2024-2025 tuvo 20,2 % de error contra 16,9 % de Poisson con clima.

**Si LightGBM fue mejor en 2026, ¿por qué no lo usan?**
Elegimos con 2024-2025 y dejamos 2026 como prueba. Cambiar ahora sería elegir con los datos del examen.

**¿Usan El Niño?**
Lo probamos: bajaba un poco el error histórico, pero con El Niño de este año, más fuerte que todo lo visto al entrenar, el pronóstico dejaba de ser creíble. Por eso no está en la web.

**¿El "¿Habría acertado?" prueba que el modelo funciona?**
No es una prueba a ciegas: el tipo de modelo se eligió con datos posteriores. En cada fecha sí se entrena solo con los meses anteriores.

**¿Cómo saben cuántos pacientes irán a un hospital?**
El registro dice qué institución notificó a cada hospitalizado. Usamos esa proporción de 2023-2025; puede haber remisiones.

**¿Qué tan bueno es el dato por municipio?**
Es lo más débil: repartir la cifra del departamento erró un 51 % en la prueba. Sirve para priorizar, no como cifra exacta.

**¿Por qué diciembre sube tanto frente a diciembre de 2025?**
Porque 2026 ya viene alto en los boletines del INS. El modelo espera unos 21.500 casos, con un rango amplio.

**¿Hay datos personales?**
No en la página ni en el repositorio: solo conteos agregados, y de 1 a 4 se muestra "menos de 5".

**¿Qué hace la IA?**
Interpreta la pregunta y elige gráficas; las cifras salen de la página. Se envía a Google solo lo que se escribe y los nombres de los datos marcados.

**En el video dice "Gemini no respondió".**
El video se grabó sin conexión a Gemini: un lector local interpretó la pregunta. Con conexión la interpreta Gemini y la cifra es la misma.

**¿Cómo se actualiza?**
Con comandos del repositorio cuando sale un boletín nuevo. Hoy no corre solo.

---

## Ensayo (15 minutos)

1. Una pasada completa con cronómetro, sin parar.
2. Una segunda pasada con el video, para que Presentador 2 aprenda los tiempos.
3. Ronda rápida: otra persona del equipo lanza tres preguntas.
