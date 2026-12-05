"use strict";
/* Questions in plain words about the case figures. Gemini (through the proxy) or, when it does
   not answer, a small local reader only turn the question into a query; every figure is then
   computed here from the data of the page, so the AI cannot invent one. */
const Ask = (() => {
  const MONTHS = ["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"];
  const LEVELS = ["pais", "departamento", "municipio", "hospital"];
  const PLURAL = {departamento:"departamentos", municipio:"municipios", hospital:"hospitales"};
  const MAX_TOP = 10;
  const plain = s => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9ñ]+/g, " ").trim();

  /* keeps only valid values, whatever produced the query */
  function clean(q){
    const int = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi ? v : 0;
    return {ok:q?.ok !== false, level:LEVELS.includes(q?.level) ? q.level : "departamento",
      metric:q?.metric === "tasa" ? "tasa" : "casos", order:q?.order === "menos" ? "menos" : "mas",
      top:int(q?.top, 1, MAX_TOP) || 5, month:int(q?.month, 1, 12), year:int(q?.year, 2000, 2100),
      department:String(q?.department || "").slice(0, 60), municipality:String(q?.municipality || "").slice(0, 60)};
  }

  /* the longest place name that appears as whole words in the question */
  function findName(text, names){
    let best = "";
    for (const name of names){
      const p = plain(name).replace(/ d c$/, "");
      if (p.length > plain(best).length && ` ${text} `.includes(` ${p} `)) best = name;
    }
    return best;
  }

  /* local reader, used when Gemini is not available */
  function read(question, places){
    const t = plain(question), has = re => re.test(t);
    const next = has(/(proximo|siguiente|otro) mes|mes que viene/);   /* the first forecast month */
    const month = next ? 12 : MONTHS.findIndex(m => ` ${t} `.includes(` ${m} `)) + 1;
    const year = next ? 2026 : Number((t.match(/\b20\d\d\b/) || [0])[0]);
    let department = findName(t, places.departments), municipality = findName(t, places.municipalities);
    if (department && municipality && plain(department) === plain(municipality)){
      if (has(/\b(municipio|ciudad) de\b/)) department = ""; else municipality = "";
    }
    let level = has(/hospital(es)?\b|clinica/) ? "hospital" : has(/municipio|ciudad|pueblo/) ? "municipio" :
      has(/departamento/) ? "departamento" : municipality ? "municipio" :
      has(/\b(colombia|pais)\b/) && !has(/\b(mas|menos|mayor|menor|top|donde)\b/) ? "pais" : "departamento";
    if (level === "departamento" && !has(/\b(mas|menos|mayor|menor|top|donde)\b/) && !department) level = "pais";
    const asked = t.match(/\btop (\d{1,2})\b|\b(?:los|las) (\d{1,2})\b|\b(\d{1,2}) (?:municipios|departamentos|hospitales|ciudades|clinicas)\b/);
    const top = asked ? Math.min(Number(asked[1] || asked[2] || asked[3]), MAX_TOP) :
      has(/\b(municipios|departamentos|hospitales|ciudades|clinicas)\b/) ? 5 : 1;
    return clean({ok:has(/caso|dengue|municipio|departamento|hospital|clinica|ciudad|cuant|incidencia|tasa/),
      level, metric:has(/tasa|incidencia|100 000|100000|habitante/) ? "tasa" : "casos",
      order:has(/\b(menos|menor)\b/) ? "menos" : "mas", top, month, year, department, municipality});
  }

  /* months that answer the query and what they are. data: see Ask.init in index.html */
  function period(q, data){
    const usable = ym => {
      const k = data.kind(ym);
      if (k === "none") return false;
      if (q.level === "municipio") return k !== "obs26";
      if (q.level === "hospital") return k === "fc" || (k === "obs" && ym.startsWith(data.hospitalYear));
      return true;
    };
    const ym = (y, m) => `${y}-${String(m).padStart(2, "0")}`;
    const selected = data.selected();
    if (q.month){
      const years = q.year ? [q.year] : [Number(selected.slice(0, 4)), ...data.years.slice().reverse()];
      const year = years.find(y => usable(ym(y, q.month)));
      return year ? {months:[ym(year, q.month)]} : {months:[], asked:`${MONTHS[q.month - 1]}${q.year ? " de " + q.year : ""}`};
    }
    if (q.year){
      const all = MONTHS.map((_, i) => ym(q.year, i + 1)).filter(usable);
      const seen = all.filter(m => data.kind(m) !== "fc");
      return {months:seen.length ? seen : all, year:q.year, asked:String(q.year)};
    }
    return usable(selected) ? {months:[selected]} : {months:[], asked:data.name(selected)};
  }

  /* sum of the months; hidden counts the ones published only as "menos de 5" (-1) */
  function total(item, level, months, data){
    let sum = 0, hidden = 0, known = 0;
    for (const m of months){
      const v = data.value(level, item, m);
      if (v == null) continue;
      known++;
      if (v < 0) hidden++; else sum += v;
    }
    return known ? {sum, hidden} : null;
  }

  function figure(t, item, q){
    const fmt = v => Math.round(v).toLocaleString("es-CO");
    if (q.metric === "tasa") return `${(t.sum * 1e5 / item.pop).toLocaleString("es-CO", {maximumFractionDigits:1})} por 100.000 hab.`;
    if (t.hidden) return t.sum ? `al menos ${fmt(t.sum)}` : "menos de 5";
    if (t.sum > 0 && t.sum < 5) return "menos de 5";
    return `${fmt(t.sum)} ${Math.round(t.sum) === 1 ? "caso" : "casos"}`;
  }

  /* answer in words and rows; every number comes from data.value */
  function run(raw, data){
    const q = clean(raw);
    if (!q.ok) return {error:"Solo puedo responder preguntas sobre las cifras de dengue de esta página. Por ejemplo: «municipio con más casos en marzo de 2024»."};
    if (q.level === "hospital" && q.metric === "tasa") q.metric = "casos";
    const same = (a, b) => plain(a).replace(/ d c$/, "") === plain(b).replace(/ d c$/, "");
    let dept = null, town = null;
    if (q.department){
      dept = data.items("departamento").find(d => same(d.name, q.department));
      if (!dept) return {error:`No encontré el departamento «${q.department}».`};
    }
    if (q.municipality){
      const found = data.items("municipio").filter(m => same(m.name, q.municipality) && (!dept || m.dept === dept.id));
      if (!found.length) return {error:`No encontré el municipio «${q.municipality}».`};
      /* several towns share a name: the one with more people, said in its own row */
      town = found.sort((a, b) => (b.pop || 0) - (a.pop || 0))[0];
    }
    const p = period(q, data);
    if (!p.months.length){
      const why = q.level === "municipio" ? " Por municipio hay datos observados de 2016 a 2025 y pronóstico desde diciembre de 2026." :
        q.level === "hospital" ? ` Por hospital hay datos de ${data.hospitalYear} y pronóstico desde diciembre de 2026.` : "";
      return {error:`No hay datos para ${p.asked}.${why}`};
    }
    let items = data.items(q.level);
    let single = false;
    if (q.level === "municipio" && town){ items = [town]; single = true; }
    else if (q.level === "departamento" && dept){ items = [dept]; single = true; }
    else if (q.level === "pais") single = true;
    else if (town) items = items.filter(i => i.town === town.id);
    else if (dept) items = items.filter(i => i.dept === dept.id);
    let rows = [];
    for (const item of items){
      const t = total(item, q.level, p.months, data);
      if (!t || (q.metric === "tasa" && !item.pop)) continue;
      const known = t.sum + t.hidden * 2.5;   /* only to order: a hidden count is 1 to 4 */
      rows.push({item, t, key:q.metric === "tasa" ? known * 1e5 / item.pop : known});
    }
    if (!rows.length) return {error:"No hay datos para ese lugar y periodo."};
    rows.sort((a, b) => (q.order === "menos" ? a.key - b.key : b.key - a.key) || a.item.name.localeCompare(b.item.name, "es"));
    const ties = q.order === "menos" && !single ? rows.filter(r => r.key === rows[0].key).length : 0;
    rows = rows.slice(0, single ? 1 : q.top);

    const kinds = new Set(p.months.map(data.kind));
    const when = p.months.length === 1 ? data.name(p.months[0]) :
      p.months.length === 12 ? String(p.year) : `${p.year} (${p.months.length} meses con dato: ${p.months.map(m => MONTHS[+m.slice(5) - 1].slice(0, 3)).join(", ")})`;
    const source = kinds.has("fc") ? "Pronóstico, no es un dato observado." :
      kinds.has("obs26") ? "Casos notificados en los boletines del INS (preliminares)." :
      q.level === "hospital" ? "Casos notificados por la sede." : "Casos observados (SIVIGILA).";
    const notes = [source];
    if (p.months.some(m => data.warns(m))) notes.push("Error alto a ese plazo: solo sirve como orden de magnitud.");
    if (q.level === "municipio" && kinds.has("fc")) notes.push("La cifra municipal es un reparto de la del departamento.");
    if (q.level === "hospital" && kinds.has("fc")) notes.push("La cifra por hospital es un reparto estimado.");
    if (ties > rows.length) notes.push(`Hay ${ties} ${PLURAL[q.level]} empatados con la cifra más baja; se muestran los primeros por nombre.`);
    const where = q.level === "pais" ? "Colombia" : single ? "" :
      town ? ` en ${town.name}` : dept ? ` en ${dept.name}` : " de Colombia";
    const what = q.metric === "tasa" ? "incidencia" : "casos";
    const title = single ? `${q.level === "pais" ? "Colombia" : rows[0].item.name}, ${when}` :
      `${rows.length === 1 ? q.level[0].toUpperCase() + q.level.slice(1) : PLURAL[q.level][0].toUpperCase() + PLURAL[q.level].slice(1)} con ${q.order === "menos" ? "menos" : "más"} ${what}${where}, ${when}`;
    return {title, notes, month:p.months.length === 1 ? p.months[0] : null, level:q.level,
      rows:rows.map(r => ({id:r.item.id, name:r.item.name, where:r.item.where || "", value:figure(r.t, r.item, q)}))};
  }

  /* ---------- server: only the question is sent ---------- */
  const PUBLISHED = "https://denguemonitor-ia.vercel.app/api/ask";
  const LOCAL = "http://127.0.0.1:8787/api/ask";   /* proxy/dev.js, when trying on this computer */
  async function interpret(question, places){
    const here = typeof location !== "undefined" && ["127.0.0.1", "localhost"].includes(location.hostname);
    for (const url of here ? [LOCAL, PUBLISHED] : [PUBLISHED]) try {
      const reply = await fetch(url, {method:"POST", signal:AbortSignal.timeout(20000),
        headers:{"Content-Type":"application/json"}, body:JSON.stringify({question})});
      if (!reply.ok) throw new Error("server " + reply.status);
      const {query, model} = await reply.json();
      return {query:clean(query), by:`Pregunta interpretada por Gemini (${model}).`};
    }
    catch { /* try the next one */ }
    return {query:read(question, places), by:"Gemini no respondió: la pregunta se interpretó con el lector local."};
  }

  return {read, run, clean, interpret, MAX_QUESTION:200};
})();
if (typeof module !== "undefined") module.exports = Ask;
