# Servidor intermedio para la IA (Gemini)

La página es pública, así que la clave de Gemini no puede estar en ella. Este servidor la
guarda y hace una sola cosa: con los nombres de los datos marcados y la frase que escribe la
persona, pide a Gemini qué gráficas dibujar. No recibe cifras ni datos de pacientes.

En la capa gratuita, Google puede usar lo que se le envía para mejorar sus productos. No se
deben escribir datos personales en la frase.

## Probar en este computador

1. Crear una clave en <https://aistudio.google.com/apikey>, sin activar facturación.
2. Guardarla en `proxy/.env` (git ignora ese archivo): `GEMINI_API_KEY=la-clave`
3. Desde la raíz del repositorio: `node --env-file=proxy/.env proxy/dev.js`
4. En `web/demo/charts.js`, poner `const PROXY_URL = "http://127.0.0.1:8787/api/plan";`

## Publicar en Vercel

1. Crear un proyecto en Vercel con `proxy/` como carpeta raíz.
2. En el proyecto, añadir la variable de entorno `GEMINI_API_KEY`.
3. Poner la dirección publicada (`https://…vercel.app/api/plan`) en `PROXY_URL`.

`GEMINI_MODEL` es opcional (por defecto `gemini-3.5-flash-lite`).

## Límites

- Solo acepta peticiones desde la página publicada y desde `localhost:8000`. Esto evita que
  otra web lo use desde un navegador, no que alguien lo llame con un programa.
- Admite 20 peticiones por minuto en cada instancia y frases de hasta 200 caracteres.
- El tope real es la cuota gratuita de la clave: sin facturación activa no genera costos.
