/* Server in front of the Gemini API. It keeps the key (GEMINI_API_KEY) out of the page and only
   does one thing: from the names of the selected data and the person's request, choose which
   charts to draw. The prompt is built here, so it cannot be used as a general chat, and no
   figures or patient data go through it. */

export const TYPES = {columnas:"columnas", linea:"línea", barras:"barras horizontales", dona:"dona (torta)"};
/* same names and shapes as DATASETS in web/demo/charts.js (a test compares them) */
export const DATASETS = {
  months: {name:"Casos por mes", types:["columnas","linea"]},
  forecast: {name:"Pronóstico de los próximos meses", types:["columnas","linea"]},
  sex: {name:"Sexo", types:["dona","barras","columnas"]},
  ages: {name:"Edad", types:["barras","columnas","dona"]},
  severity: {name:"Gravedad y hospitalización", types:["barras","columnas"]},
  origin: {name:"Municipio de procedencia", types:["barras","columnas"]},
  hospitals: {name:"Comparación con otros hospitales del municipio", types:["barras","columnas"]}
};
const MODEL = "gemini-4-hydrogen";
/* used when the first one is overloaded or slow, which happens on the free quota */
const BACKUP = "gemini-3.5-flash-lite";
const ORIGINS = ["https://juanrosero2.github.io", "http://127.0.0.1:8000", "http://localhost:8000"];
export const MAX_REQUEST = 200;
/* best effort: each server instance counts on its own. Without billing on the key,
   Google's free quota is the hard limit. */
const PER_MINUTE = 20;
let calls = [];

export function prompt(keys, request){
  const list = keys.map(k => `- ${k}: ${DATASETS[k].name}. Formas posibles: ${DATASETS[k].types.map(t => `${t} (${TYPES[t]})`).join(", ")}.`).join("\n");
  return "Eres un asistente que elige las gráficas de un informe de dengue para un hospital.\n" +
    `Datos disponibles:\n${list}\n\nPedido de la persona: "${request || "las gráficas más claras para un director"}"\n\n` +
    "Responde con las gráficas a dibujar, en orden de importancia. Usa la forma que la persona pida si es posible. " +
    "Si pide solo algunos datos, incluye solo esos; si no, incluye una gráfica por cada dato disponible.";
}

export function body(request){
  try {
    const raw = request.body;
    return typeof raw === "string" ? JSON.parse(raw) : raw || {};
  }
  catch { return {}; }
}

/* common checks of every route. check(input) gives the Gemini prompt, schema and how to read
   its answer, or null for an invalid input */
export async function serve(request, response, check){
  const send = (status, data) => {
    response.statusCode = status;
    response.setHeader("Content-Type", "application/json; charset=utf-8");
    response.end(JSON.stringify(data));
  };
  const origin = request.headers.origin;
  response.setHeader("Vary", "Origin");
  if (!ORIGINS.includes(origin)) return send(403, {error:"origin not allowed"});
  response.setHeader("Access-Control-Allow-Origin", origin);
  response.setHeader("Access-Control-Allow-Headers", "Content-Type");
  response.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  if (request.method === "OPTIONS"){ response.statusCode = 204; return response.end(); }
  if (request.method !== "POST") return send(405, {error:"use POST"});

  const task = check(body(request));
  if (!task) return send(400, {error:"invalid input"});
  const key = process.env.GEMINI_API_KEY;
  if (!key) return send(503, {error:"GEMINI_API_KEY is not set"});
  const now = Date.now();
  calls = calls.filter(t => now - t < 60000);
  if (calls.length >= PER_MINUTE) return send(429, {error:"too many requests"});
  calls.push(now);

  for (const model of new Set([process.env.GEMINI_MODEL || MODEL, BACKUP])) try {
    const reply = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
      method:"POST", signal:AbortSignal.timeout(8000),
      headers:{"Content-Type":"application/json", "x-goog-api-key":key},
      body:JSON.stringify({contents:[{parts:[{text:task.prompt}]}],
        /* a simple choice: the lowest thinking level the models share keeps it fast */
        generationConfig:{thinkingConfig:{thinkingLevel:"LOW"},
          responseFormat:{text:{mimeType:"APPLICATION_JSON", schema:task.schema}}}})});
    if (!reply.ok) throw new Error(`answered ${reply.status}: ${(await reply.text()).slice(0, 500)}`);
    const parts = (await reply.json()).candidates?.[0]?.content?.parts || [];
    const answer = task.read(JSON.parse(parts.filter(p => !p.thought).map(p => p.text || "").join("")));
    return send(200, {...answer, model});
  } catch (error) {
    console.error("Gemini", model, error.message);
  }
  return send(502, {error:"Gemini did not answer"});
}

export default function handler(request, response){
  return serve(request, response, ({data, request:asked = ""}) => {
    const keys = Array.isArray(data) ? [...new Set(data)].filter(k => Object.hasOwn(DATASETS, k)) : [];
    if (!keys.length || typeof asked !== "string" || asked.length > MAX_REQUEST) return null;
    const schema = {type:"object", required:["charts"], properties:{charts:{type:"array", items:{type:"object", required:["data","type"],
      properties:{data:{type:"string", enum:keys}, type:{type:"string", enum:Object.keys(TYPES)}}}}}};
    return {prompt:prompt(keys, asked.trim()), schema, read:out => {
      if (!Array.isArray(out.charts)) throw new Error("no charts in the answer");
      return {charts:out.charts};
    }};
  });
}
