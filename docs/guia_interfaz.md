# Guía de interfaz de DengueMonitor

Reglas para agregar funciones o bloques a la web (`web/demo/`) sin perder lo que ya
funciona: que se vea bien de 360 a 1440 px, sin huecos, sin scroll horizontal y con las
mismas cifras en todas partes. `tests/test_web_layout.py` revisa casi todas estas reglas
automáticamente.

## 1. Estructura de la página

De arriba abajo, en `index.html`:

1. **Barra superior:** logo de DengueMonitor, secciones (con "Reportes") y selector de periodo.
2. **Encabezado:** título y nota del periodo.
3. **`#summary`:** fila de indicadores del lugar elegido.
4. **`main`:** el mapa a todo el ancho y, debajo, **`#side`**: los detalles del lugar en
   baldosas.
5. **`#series`:** gráfica de predicciones y tabla de confianza, una debajo de la otra.
6. **`#climate`:** clima.
7. **`#reports`** y **`#labels`:** "Generar reporte" (Colombia, departamento, municipio
   o ciudad, con su propio periodo) y "Gráficas según la etiqueta que elijas".
8. **`#method`:** metodología.

El mapa es solo 2D (Leaflet con calles de OpenStreetMap): la vista 3D se quitó.

Cada sección nueva es un `<section class="wrap" id="...">` con tarjetas `.card` adentro.
Si debe aparecer en la barra, se agrega un botón `data-go="<id>"` en `.navsec`.

## Marca

- El nombre es **DengueMonitor** (antes DengueReady; no usar el nombre viejo).
- Logo: `web/demo/assets/denguemonitor-logo.png` (completo), `denguemonitor-icon.png` (solo
  el monitor) y `favicon.png`. Para el reporte y el PDF se usa `window.LOGO` de `logo.js`
  (se regenera con `uv run python web/demo/prepare_logo.py`). No redibujar el logo.
- Colores del logo: azul marino `#022143` y verde azulado `#045351`.

## 2. Cómo agregar un bloque bajo el mapa

**Solo con `Panel`.** Nunca con `appendChild` ni `innerHTML` sobre `#side`.

```js
Panel.title(`<div class="card"><h2>Nombre del lugar</h2>…</div>`); // primero, a todo el ancho
Panel.tile(`<div class="card"><h3>Mi indicador</h3>…</div>`);      // la mayoría de los bloques
Panel.wide(miGraficaAncha);                                        // botones, gráficas anchas, textos largos
```

- **`Panel.tile`** va a la rejilla de baldosas. La rejilla calcula sola cuántas columnas
  usar (tantas como baldosas, de al menos `--tile-min`) y rellena los huecos. Por eso **no
  hay que poner anchos ni columnas a mano**.
- **`Panel.wide`** es para lo que necesita todo el ancho. Úsalo poco: cada bloque ancho corta
  la fila de baldosas.
- `Panel.tile(null)` no hace nada, así que se puede llamar con un bloque opcional
  (`Panel.tile(splitCard(m))`).
- **El contenido debe ser una tarjeta `.card`**, o contener una, para heredar el radio, el
  borde y el relleno comunes.

## 3. Medidas: siempre las variables

En `:root` están `--gap` (espacio entre bloques), `--radius`, `--pad`, `--tile-min` y
`--page` (ancho máximo).

- Un bloque nuevo **usa esas variables**, no números propios.
- Para cambiar el espaciado de todo el sitio, se cambia la variable.
- **Prohibido:** anchos fijos en píxeles (`width:600px`). En celular se salen de la pantalla.
- Las tablas anchas van dentro de `<div class="tablewrap">`: así se desplazan dentro de su
  tarjeta y no ensanchan la página.

## 4. Reglas de experiencia de usuario

| Regla | Por qué | Cómo se revisa |
|---|---|---|
| **Nada se pliega ni se despliega** (sin `<details>`, "ver más" ni acordeones) | Decisión del equipo: todo a la vista | Prueba estática |
| **El mapa no captura el scroll:** la rueda sola y un dedo desplazan la página; Ctrl + rueda o dos dedos mueven el mapa | Que nadie quede atrapado en el mapa | Prueba estática y en Chrome |
| **El mapa explica su gesto según el dispositivo**: una indicación fija en su esquina (`#mapguide`) dice "Ctrl + rueda para acercar · arrastra para mover" (⌘ en Mac) con mouse o trackpad, y "Usa dos dedos para mover o acercar el mapa" en pantalla táctil; al usar el gesto equivocado aparece además un aviso en el centro (`mapHint`) | Que la persona sepa cómo usar el mapa en su computador o celular | Prueba en Chrome |
| **Sin scroll horizontal** de 360 a 1440 px | Celulares | Prueba en Chrome |
| **Filas de baldosas completas** | Sin huecos entre bloques | Prueba en Chrome |
| **Botones de al menos 44 px en pantallas táctiles** (`@media (pointer:coarse)`) | El dedo | Revisión manual |
| **Textos de la interfaz en español**, sin tecnicismos; el código en inglés | `AGENTS.md` | Revisión |
| **Cada control con nombre accesible** (`aria-label` o `<label>`) | Lectores de pantalla | Revisión |

## Overlay de clínicas cercanas

- En el mapa solo se dibujan sedes con **coordenadas exactas**; las aproximadas quedan en la
  lista de la ficha (nunca en el centro del municipio).
- Sin líneas, sin etiquetas permanentes y sin círculos punteados: las distancias se leen en la
  ficha.
- Si la clínica elegida no tiene ubicación exacta, **no se mueve la vista** ni se marca un pin
  falso.
- El overlay se activa solo con el botón «Ver distancias en el mapa».

## 5. Las mismas cifras en todas partes

- Todo valor de casos sale de **`period.js`**: `Period.muni`, `Period.dept`,
  `Period.nation` y `Period.hospital`. Así un bloque nuevo, el mapa, los indicadores y los
  reportes muestran lo mismo para el mismo mes.
- **Un dato que falta es `null` y se muestra "sin dato", nunca 0.** Los conteos de 1 a 4 se
  muestran como "menos de 5" (`Period.number`).
- Si un bloque nuevo debe salir en los reportes, se agrega en `openReport()` con los mismos
  valores.

## 6. Cómo comprobar un cambio

```bash
uv run pytest tests/test_web_layout.py -q
```

- **Pruebas estáticas** (siempre corren): bloques fuera de `Panel`, elementos plegables, un
  mapa que capture el scroll y medidas fuera de las variables.
- **Prueba en Chrome sin pantalla** (marcada `slow`; se salta si no hay Chrome ni Chromium).
  Abre la página en 360, 390, 768, 1024 y 1440 px y la recorre en 6 situaciones (Colombia,
  Valle, Cali, un hospital, un mes observado y un mes de 2026). Revisa:
  - desborde horizontal;
  - filas de baldosas completas;
  - que los bloques se hayan agregado con `Panel`;
  - que Valle sea la suma de sus municipios;
  - los 4 reportes;
  - los gestos del mapa;
  - errores de JavaScript.
- **Si una regla falla,** la prueba dice el ancho, la situación y el problema. Por ejemplo:
  `390 px · Cali: la página mide 466 px en una pantalla de 375`.

Antes de presentar, conviene una revisión a mano en un **celular real**: el teclado, el
gesto de dos dedos y el zoom no se simulan del todo.
