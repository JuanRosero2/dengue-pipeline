# Pitch DengueMonitor · 6 minutos + 4 de preguntas

## Cómo usarlo

- **Presentador 1** explica (minutos 0 a 3). **Presentador 2** narra el video (minutos 3 a 6). Si son tres, el tercero maneja el computador y contesta preguntas de datos.
- Ritmo tranquilo: unas 115 palabras por minuto. El texto ya deja aire para respirar y para alguna muletilla.
- Lo que va **[entre corchetes y en cursiva]** se salta si van tarde.
- **Muletillas:** "eh", "este", "o sea", "básicamente", "digamos", "¿sí?". Cada una cuesta cerca de un segundo; veinte son una diapositiva menos. En vez de rellenar, callen un momento.
- No lean la pantalla: la diapositiva muestra la cifra, ustedes dicen qué significa.

### Computador

Abrir `presentacion.pptx` y presentar con F5. El video va dentro del archivo y debe arrancar solo en la diapositiva 6; si no arranca, hagan clic sobre él. No avancen de diapositiva hasta que termine. El guion está también en las notas del orador.

Respaldo: `presentacion.html` (con `demo-denguemonitor.mp4` en la misma carpeta; `f`, flechas y espacio) o `presentacion.pdf` con el video abierto aparte.

---

## Parte 1 · Lo que no se ve (0:00 a 3:00)

### Diapositiva 1 · Portada (0:00 a 0:20)

> Cuando un hospital se entera de un pico de dengue, los pacientes ya están en urgencias.
> Somos DengueMonitor: decimos cuántos casos se esperan en Colombia, dónde, y qué hospitales los recibirían.

### Diapositiva 2 · El problema (0:20 a 0:55)

> La información para anticiparse es pública, pero está suelta. Los casos de este año salen en un boletín en PDF; el detalle llega al cerrar el año; las camas y el clima están en otros lados.
> Pensamos en el epidemiólogo de una secretaría y en quien planea una clínica, con una pregunta concreta: ¿dónde refuerzo personal, insumos y camas el próximo mes?

### Diapositiva 3 · Los datos (0:55 a 1:40)

> Juntamos más de un millón de registros de casos, de 2016 a 2025, con los once boletines de 2026 y las 1.819 sedes con camas del país.
> Guardamos todo tal como llega, lo limpiamos con los códigos del DANE y armamos las tablas del modelo y la página.
> Resolvimos tres problemas. El boletín cambia de formato, así que cada tabla se revisa contra su total. La ubicación que declaran los hospitales no es confiable, así que usamos las coordenadas. Y cuando falta un dato decimos "sin dato", nunca cero.
> *[Contra la cifra oficial, nuestra diferencia es de 0,48 por ciento.]*

### Diapositiva 4 · El modelo (1:40 a 2:30)

> Hoy lo más usado es mirar el último dato y suponer que se repite. Esa es la vara que nos pusimos.
> Probamos Poisson, LightGBM, la mezcla de los dos y Chronos-2, un modelo grande de series de tiempo, usando solo lo que se sabía en cada fecha.
> Ganó el más sencillo: Poisson con el clima de los meses anteriores. En 2024 y 2025 se equivocó cerca de una cuarta parte menos que repetir el último mes.
> Y lo decimos claro: en 2026 la ventaja es pequeña, de uno a dos puntos.
> *[Otros modelos salieron mejor en 2026, pero no cambiamos: habría sido elegir mirando el examen.]*

### Diapositiva 5 · Dónde falla (2:30 a 2:55)

> Dónde puede fallar: se queda corto en los brotes; a cuatro meses o más solo da el orden de magnitud; la cifra por municipio y hospital es un reparto de la del departamento; y las camas son las instaladas, no las libres.

### Diapositiva 6 · Paso al video (2:55 a 3:00)

> Así se ve funcionando.

**Pasar a la diapositiva 6: el video arranca.**

---

## Parte 2 · El video narrado (3:00 a 6:00)

La columna "Video" es el reloj del video. Los rótulos en pantalla marcan cada tramo: si se adelantan, esperen al rótulo.

| Video | Rótulo en pantalla | Qué decir |
|---|---|---|
| 0:00 a 0:14 | DengueMonitor | "Esta es la página publicada. Arriba, lo que se espera para Colombia en diciembre: cerca de 21.500 casos, con un rango. Y el mapa, solo de Colombia." |
| 0:14 a 0:34 | El mes que quieras | "Se puede cambiar el mes. Cada pronóstico trae su etiqueta: aquí, a tres meses, disponible. Si me voy más lejos, la página misma advierte que solo sirve como orden de magnitud. No escondemos eso." |
| 0:34 a 0:58 | Del país al municipio | "Bajamos de nivel. Escribo Valle del Cauca, y luego Cali. Aparecen las sedes en el mapa y, debajo, a qué hospitales van los pacientes de la ciudad, las noticias de dengue y el clima que puede influir. *[Las noticias dan contexto; no cambian el pronóstico.]*" |
| 0:58 a 1:30 | Hospital por hospital | "Y llegamos a un hospital: Fundación Valle del Lili. Cuántos casos se le esperan, entre qué valores, cuántas hospitalizaciones. Eso sale de dónde se atendieron antes los pacientes de cada municipio. Más abajo, de qué municipios le llegan. Y con un botón, esa área se pinta en el mapa." |
| 1:30 a 1:56 | Asistente con IA | "Si necesito gráficas, las pido como hablo: torta por sexo, edades en barras y el pronóstico en línea. *(esperar a que aparezcan)* La inteligencia artificial solo elige qué dibujar. Las cifras las pone nuestro programa, así que no las puede inventar. A la IA no se le envían datos de pacientes." |
| 1:56 a 2:19 | Reporte institucional | "Para llevarlo a una reunión: un informe formal del hospital, con resumen, indicadores, evolución, método y limitaciones. Se descarga en PDF o se imprime, y con Volver regreso al mapa." |
| 2:19 a 2:39 | Predicciones y Clima | "Aquí la historia observada, lo que viene y el rango, mes por mes, con el error de cada uno a la vista. Y la lluvia y la temperatura del municipio." |
| 2:39 a 2:52 | Reportes y método | "Los mismos reportes se sacan para el país, un departamento, un municipio o una ciudad. Y las fuentes están en la propia página." |
| 2:52 a 3:00 | Cierre | "DengueMonitor: saber un mes antes dónde reforzar. Está en línea para que lo prueben. Gracias." |

Al terminar, pasar a la diapositiva 7 y dejarla durante las preguntas.

---

## Preguntas probables (4 minutos)

Respondan en dos frases. Si no saben algo, díganlo.

**¿Por qué no usaron redes neuronales?**
Probamos Chronos-2, un modelo grande ya entrenado. En la evaluación de elección salió peor que Poisson, y a doce meses peor que el promedio del mismo mes.

**Si LightGBM fue mejor en 2026, ¿por qué no lo usan?**
Elegimos con 2024-2025 y dejamos 2026 como prueba. Cambiar ahora sería elegir con los datos del examen; lo volveremos a evaluar cuando cierre 2026.

**¿Usan El Niño?**
Lo probamos: bajaba un poco el error histórico, pero con El Niño de este año, más fuerte que todo lo visto al entrenar, el pronóstico a futuro dejaba de ser creíble. Por eso no lo pusimos en la web.

**¿Cuánto aporta de verdad frente a repetir el último mes?**
En 2024-2025, a un mes: 16,9 % de error contra 23,2 %. En 2026: 28,7 % contra 29,4 %, casi igual. La ventaja crece algo a dos y tres meses.

**¿Cómo saben cuántos pacientes irán a un hospital?**
El registro de casos dice qué institución notificó a cada hospitalizado. Usamos esa proporción de 2023-2025. Notificar casi siempre coincide con internar, pero hay remisiones.

**¿Por qué diciembre sube tanto frente a diciembre de 2025?**
Porque 2026 ya viene alto: en los boletines, noviembre va en unos 18.000 casos contra 7.300 en noviembre de 2025. El modelo espera unos 21.500 en diciembre, con un rango amplio.

**¿Qué tan bueno es el dato por municipio?**
Es lo más débil: repartir la cifra del departamento según la historia erró un 51 % en la prueba. Sirve para priorizar, no como cifra exacta.

**¿Hay datos personales?**
No en la página ni en el repositorio: solo conteos agregados, y de 1 a 4 se muestra "menos de 5".

**¿Qué hace la IA y qué se envía?**
Elige las gráficas. A Google le llegan los nombres de los datos marcados y la frase escrita. En la capa gratuita puede usar eso para mejorar sus productos, por eso la página pide no escribir datos personales.

**¿Ya existe algo así?**
Sí hay alertas tempranas, por ejemplo Dengue.IA en Cali. Lo nuestro cubre el país y baja hasta pacientes esperados por hospital. No afirmamos ser los únicos.

**¿Cómo se actualiza?**
Con unos comandos del repositorio cuando sale un boletín nuevo. Hoy no corre solo: programarlo es un siguiente paso.

---

## Ensayo (15 minutos)

1. Una pasada completa con cronómetro, sin parar.
2. Si pasan de 6:00, quiten las frases entre corchetes.
3. Una segunda pasada con el video, para que Presentador 2 aprenda los tiempos.
4. Ronda rápida: otro del equipo lanza tres preguntas de la lista.
