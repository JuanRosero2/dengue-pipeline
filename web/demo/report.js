"use strict";
/* Report assistant: the person picks sections and the text is built from the precomputed
   figures in data.js and charts are drawn from the same figures. The optional AI (a model
   running on this computer) only writes preparation suggestions, never figures. */
const Report = (() => {
  const MONTH_NAMES = ["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"];
  const monthName = ym => `${MONTH_NAMES[+ym.slice(5) - 1]} ${ym.slice(0, 4)}`;
  const num = v => v < 0 || (v > 0 && v < 5) ? "menos de 5" : Math.round(v).toLocaleString("es-CO");
  const pct = v => v == null ? "sin dato (pocos casos)" : `${Math.round(v * 100)} %`;
  const AGES = ["menores de 5 años","5 a 14 años","15 a 44 años","45 a 64 años","65 años o más"];
  const TREND = {sube:["▲","Sube"], estable:["●","Estable"], baja:["▼","Baja"], pocos:["–","Pocos casos"]};
  /* 80 % range from past errors; horizon is 0 (one month) or 1 (two months) */
  function bounds80(v, horizon){
    const q = DATA.quality[horizon + 1];
    return [q.low, q.high].map(e => Math.max(0, Math.expm1(Math.log1p(v) + e)));
  }
  function range(v, horizon){
    const [low, high] = bounds80(v, horizon);
    return `entre ${num(low)} y ${num(high)}`;
  }
  /* recent headlines that name the town; if none, the ones that name its department */
  function newsFor(town){
    const news = window.NEWS;
    if (!news) return {items:[], scope:"none"};
    if (news.towns[town]) return {items:news.towns[town], scope:"town"};
    const dept = news.departments[town.slice(0, 2)];
    return dept ? {items:dept, scope:"department"} : {items:[], scope:"none"};
  }
  /* climate headlines of the department first, then national ones */
  function climateFor(town){
    const climate = window.NEWS?.climate;
    if (!climate) return [];
    const local = (climate.departments[town.slice(0, 2)] || []).slice(0, 2);
    const seen = new Set(local.map(n => n.u));
    return local.concat(climate.national.filter(n => !seen.has(n.u))).slice(0, 4);
  }
  const day = iso => `${+iso.slice(8)} ${MONTH_NAMES[+iso.slice(5, 7) - 1].slice(0, 3)} ${iso.slice(0, 4)}`;
  const year = () => DATA.dataUntil.slice(0, 4);

  const SECTIONS = {
    load: ["Carga actual", h => [
      `Casos de dengue notificados en ${year()}: ${num(h.cases)}.`,
      `Camas instaladas según REPS (2023): ${h.beds}. No indica camas libres.`]],
    severity: ["Gravedad", h => [
      `Casos hospitalizados: ${pct(h.admitted)}.`,
      `Casos de dengue grave: ${pct(h.severe)}.`,
      `Confirmados por laboratorio: ${pct(h.lab)}.`,
      `Días entre inicio de síntomas y notificación (mediana): ${h.delay == null ? "sin dato (pocos casos)" : h.delay}.`]],
    people: ["Pacientes por edad y sexo", h => h.ages ? [
      ...h.ages.map((v, i) => `${AGES[i]}: ${num(v)}.`), `Mujeres: ${pct(h.female)}.`] : ["Sin detalle: pocos casos."]],
    origin: ["De dónde vienen", (h, name) => h.origins.map(([code, v]) => `${name(code)}: ${num(v)} casos.`)],
    outlook: ["Pronóstico y tendencia", h => [
      `Tendencia: ${TREND[h.trend][1].toLowerCase()}.`,
      ...h.next.map((v, i) => `${monthName(DATA.months[i])} (estimado): ${num(v)} casos, ${range(v, i)}.`)]],
    news: ["Noticias recientes", h => {
      const {items, scope} = newsFor(h.town), weather = climateFor(h.town);
      if (!items.length && !weather.length) return ["No se encontraron titulares recientes."];
      const line = n => `${day(n.d)}, ${n.o}: ${n.t}`;
      return [`Titulares descargados el ${day(NEWS.updated)}. No cambian el pronóstico; verifique cada fuente.`,
        ...(items.length ? [`Dengue en ${scope === "town" ? "su municipio" : "su departamento"}:`, ...items.slice(0, 3).map(line)] : []),
        ...(weather.length ? ["Clima que puede influir en el dengue (departamento o país):", ...weather.map(line)] : [])];
    }],
    trust: ["Qué tan confiable es", () => [1, 2].map(k => {
      const q = DATA.quality[k], c = q.chosen;
      return `A ${k} mes${k > 1 ? "es" : ""}: error de ${pct(c.relative_error)} sobre el volumen de casos; ` +
        `detectó ${pct(c.detected)} de los brotes y ${pct(c.false_alarms)} de sus alertas fueron falsas (por municipio, 2022-2025).`;
    })]
  };
  const NOTE = () => `Fuente: SIVIGILA (INS) hasta ${monthName(DATA.dataUntil)}. Las cifras corresponden a la institución que notificó cada caso, no necesariamente donde se atendió. ` +
    "Los pronósticos son estimaciones y no reemplazan el criterio del equipo de salud.";

  function build(h, chosen, name){
    const parts = [`REPORTE DE DENGUE\n${h.n}\n${name(h.town)}`];
    for (const key of chosen) parts.push(`${SECTIONS[key][0].toUpperCase()}\n` + SECTIONS[key][1](h, name).map(l => "- " + l).join("\n"));
    parts.push(NOTE());
    return parts.join("\n\n");
  }

  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const shown = v => v < 0 ? "<5" : Math.round(v).toLocaleString("es-CO");
  const figure = (title, body) => `<figure><figcaption>${title}</figcaption>${body}</figure>`;

  /* observed months as solid columns; estimates outlined, with their 80 % range */
  function monthChart(h, forecast){
    const short = ym => `${MONTH_NAMES[+ym.slice(5) - 1].slice(0, 3)}`;
    const points = h.monthly.map((v, i) => {
      const ym = `${year()}-${String(i + 1).padStart(2, "0")}`;
      return {label:short(ym), v, tip:`${monthName(ym)}: ${num(v)} casos notificados`};
    });
    if (forecast) h.next.forEach((v, i) => {
      const [low, high] = bounds80(v, i);
      points.push({label:short(DATA.months[i]) + "*", v, low, high, tip:`${monthName(DATA.months[i])}: ${num(v)} casos estimados, ${range(v, i)}`});
    });
    const max = Math.max(1, ...points.map(p => Math.max(p.v, p.high || 0)));
    const width = 600, base = 150, step = width / points.length, y = v => base - Math.max(v, 0) / max * 128;
    const marks = points.map((p, i) => {
      const x = i * step + step / 2, w = step * .62, estimate = p.low != null;
      const column = `<rect x="${x - w / 2}" y="${y(p.v)}" width="${w}" height="${base - y(p.v)}" rx="3" class="${estimate ? "estimate" : "observed"}"/>`;
      const whisker = estimate ? `<path class="whisker" d="M${x} ${y(p.low)}V${y(p.high)}M${x - 5} ${y(p.high)}h10M${x - 5} ${y(p.low)}h10"/>` : "";
      return `<g><title>${esc(p.tip)}</title>${column}${whisker}<text x="${estimate ? x + 13 : x}" y="${y(p.v) - 4}">${shown(p.v)}</text><text x="${x}" y="${base + 16}" class="axis">${p.label}</text></g>`;
    }).join("");
    return figure(`Casos por mes, ${year()}${forecast ? " y estimación (* con rango del 80 %)" : ""}`,
      `<svg viewBox="0 0 ${width} ${base + 22}" role="img" aria-label="Casos de dengue por mes">${marks}</svg>`);
  }
  function barList(title, rows, max){
    const top = max || Math.max(1, ...rows.map(r => r[1]));
    return figure(title, rows.map(([label, v, text]) =>
      `<div class="hbar" title="${esc(label)}: ${esc(text)}"><span>${esc(label)}</span><i><b style="width:${Math.max(v, 0) / top * 100}%"></b></i><em>${esc(text)}</em></div>`).join(""));
  }
  /* each chart is chosen on its own; one without enough cases says so instead of vanishing */
  const missing = title => figure(title, '<p class="small muted">Sin detalle: pocos casos.</p>');
  const CHARTS = {
    months: ["Casos por mes y estimación", h => monthChart(h, true)],
    sex: ["Por sexo", h => h.female == null ? missing("Casos por sexo") :
      barList(`Casos por sexo, ${year()}`, [["Mujeres", h.female], ["Hombres", 1 - h.female]].map(([l, v]) => [l, v, pct(v)]), 1)],
    ages: ["Por edad", h => h.ages ? barList(`Casos por edad, ${year()}`, h.ages.map((v, i) => [AGES[i], v, shown(v)])) : missing("Casos por edad")],
    severity: ["Gravedad", h => {
      const shares = [["Hospitalizados", h.admitted], ["Dengue grave", h.severe], ["Confirmados por laboratorio", h.lab]].filter(r => r[1] != null);
      return shares.length ? barList("Gravedad (% de sus casos)", shares.map(([l, v]) => [l, v, pct(v)]), 1) : missing("Gravedad");
    }],
    origin: ["Procedencia", (h, name) => barList("De dónde vienen sus casos", h.origins.map(([c, v]) => [name(c), v, shown(v)]))]
  };
  /* drop-down list of check boxes; the summary shows how many are marked */
  function menu(box, title, entries, marked){
    box.innerHTML = `<summary></summary><div>${Object.entries(entries).map(([key, [label]]) =>
      `<label><input type="checkbox" value="${key}" ${marked.includes(key) ? "checked" : ""}> ${label}</label>`).join("")}</div>`;
    box.open = false;
    const chosen = () => [...box.querySelectorAll("input:checked")].map(i => i.value);
    const count = () => { box.querySelector("summary").textContent = `${title} (${chosen().length} de ${Object.keys(entries).length})`; };
    count();
    return {chosen, count};
  }

  /* Local model (Ollama). It never receives or writes figures: replies with digits are refused. */
  const AI = {url:"http://localhost:11434/api/generate", model:"gemma3:4b"};
  const TREND_WORDS = {sube:"al alza", estable:"estable", baja:"a la baja", pocos:"de muy pocos casos"};
  async function suggest(h){
    const prompt = `Eres asistente de gestión hospitalaria. Un hospital espera un comportamiento ${TREND_WORDS[h.trend]} en sus casos de dengue. ` +
      "Escribe exactamente 3 sugerencias administrativas de preparación (personal, insumos, comunicación, seguimiento), una por línea, empezando con '- '. " +
      "Máximo 20 palabras cada una. Prohibido: números, diagnósticos, tratamientos, medicamentos, afirmar causas o decir que habrá un brote. Solo las 3 líneas, en español.";
    const reply = await fetch(AI.url, {method:"POST", signal:AbortSignal.timeout(90000),
      body:JSON.stringify({model:AI.model, prompt, stream:false, think:false, options:{temperature:.2, num_predict:200}})});
    if (!reply.ok) throw new Error("respuesta " + reply.status);
    const lines = (await reply.json()).response.split("\n").map(l => l.trim()).filter(l => l.startsWith("- ")).slice(0, 3);
    if (!lines.length || lines.some(l => /\d/.test(l))) throw new Error("texto no válido");
    return `SUGERENCIAS DE PREPARACIÓN (redactadas por IA local ${AI.model}; revíselas, no son criterio médico)\n${lines.join("\n")}`;
  }

  let current = 0;
  function open(h, name){
    const box = document.getElementById("report");
    const text = box.querySelector("pre"), options = box.querySelector(".options");
    const sections = menu(box.querySelector("[data-sections]"), "Texto del reporte", SECTIONS, ["load","severity","outlook","news"]);
    const graphs = menu(box.querySelector("[data-graphs]"), "Gráficas", CHARTS, ["months","sex","ages"]);
    const opened = ++current, ai = box.querySelector("[data-ai]"), status = box.querySelector(".status");
    let extra = "";
    const refresh = () => {
      sections.count();
      graphs.count();
      box.querySelector(".charts").innerHTML = graphs.chosen().map(key => CHARTS[key][1](h, name)).join("");
      text.textContent = build(h, sections.chosen(), name) + (extra && "\n\n" + extra);
    };
    ai.disabled = false;
    status.textContent = "";
    ai.onclick = async () => {
      ai.disabled = true;
      status.textContent = "La IA local está escribiendo…";
      try {
        const answer = await suggest(h);
        if (opened !== current) return;
        extra = answer;
        status.textContent = "Sugerencias agregadas al final del texto.";
        refresh();
      } catch {
        if (opened !== current) return;
        status.textContent = `No se pudo usar la IA: requiere Ollama con ${AI.model} en este equipo.`;
      }
      ai.disabled = false;
    };
    options.onchange = refresh;
    refresh();
    box.querySelector("[data-copy]").onclick = e => navigator.clipboard?.writeText(text.textContent)
      .then(() => { e.target.textContent = "Copiado"; }, () => { e.target.textContent = "No se pudo copiar"; });
    box.querySelector("[data-copy]").textContent = "Copiar texto";
    box.querySelector("[data-print]").onclick = () => print();
    box.querySelector("[data-close]").onclick = () => box.close();
    box.showModal();
  }
  return {open, build, range, monthName, num, pct, newsFor, climateFor, day, AGES, TREND};
})();
