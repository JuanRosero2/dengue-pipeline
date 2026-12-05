# Servidor intermedio para la IA (Gemini)

La página es pública, así que la clave de Gemini no puede estar en ella. Este servidor la
guarda y hace una sola cosa: con los nombres de los datos marcados y la frase que escribe la
persona, pide a Gemini qué gráficas dibujar. No recibe cifras ni datos de pacientes.

Tiene una segunda ruta, `api/ask.js`, para el cuadro "Pregúntale a los datos": recibe solo la
pregunta y devuelve la consulta que la página calcula con sus datos.

En la capa gratuita, Google puede usar lo que se le envía para mejorar sus productos. No se
deben escribir datos personales en la frase.

## Probar en este computador

1. Crear una clave en <https://aistudio.google.com/apikey>, sin activar facturación.
2. Guardarla en `proxy/.env` (git ignora ese archivo): `GEMINI_API_KEY=la-clave`
3. Desde la raíz del repositorio: `node --env-file=proxy/.env proxy/dev.js`
4. En `web/demo/charts.js`, poner temporalmente
   `const PROXY_URL = "http://127.0.0.1:8787/api/plan";` (el cuadro de preguntas no lo necesita:
   en `localhost` usa solo el servidor local y, si no está, el publicado).

## Publicar en Vercel

Desde la carpeta `proxy/`:

```bash
npx vercel login
npx vercel deploy --prod                          # crea el proyecto
npx vercel env add GEMINI_API_KEY production      # pide la clave
npx vercel deploy --prod                          # vuelve a publicar con la clave
```

La página usa `https://denguemonitor-ia.vercel.app/api/plan` (`PROXY_URL` en `charts.js`).
`.vercelignore` impide que `.env` se suba.

`GEMINI_MODEL` es opcional (por defecto `gemini-4-hydrogen`). Si no responde en 8 segundos o falla, se usa
`gemini-3.5-flash-lite`.

## Límites

- Solo acepta peticiones desde la página publicada y desde `localhost:8000`. Esto evita que
  otra web lo use desde un navegador, no que alguien lo llame con un programa.
- Admite 20 peticiones por minuto en cada instancia y frases de hasta 200 caracteres.
- El tope real es la cuota gratuita de la clave: sin facturación activa no genera costos.
