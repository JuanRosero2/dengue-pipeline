"use strict";
/* Report charts. The person picks the data and says what to see; a model (Gemini through our
   server in proxy/, or Ollama on this computer) only chooses which charts to draw and their
   shape. Every figure is drawn by this code from data.js, so the model cannot change or invent
   numbers. */
const Charts = (() => {
  const AI = {url:"http://localhost:11434/api/generate", model:"gemma3:4b"};
  /* address of the published server (proxy/README.md); empty: only Ollama is used.
     The Gemini key stays in that server, never here. */
  const PROXY_URL = "https://denguemonitor-ia.vercel.app/api/plan";
  const TYPES = {columnas:"columnas", linea:"línea", barras:"barras horizontales", dona:"dona (torta)"};
  const MONTHS = ["ene","feb","mar","abr","may","jun","jul","ago","sep","oct","nov","dic"];
  const AGES = ["Menores de 5","5 a 14 años","15 a 44 años","45 a 64 años","65 o más"];
  const GREEN = "#045351", BLUE = "#1F7FAE", DARK = "#0A3F78", SOFT = "#AEDFC2", INK = "#102A43", MUTED = "#52677A";
  const RAMP = ["#9FD0C2","#57B6A9","#1F7FAE","#0B5CAD","#0A3F78"];

  const year = () => DATA.dataUntil.slice(0, 4);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const count = v => v < 0 ? "menos de 5" : Math.round(v).toLocaleString("es-CO");
  const percent = v => `${Math.round(v * 100)} %`;
  const item = (label, v, text, more) => ({label, v:Math.max(v, 0), text, ...more});
  /* the months of the selected period; a month without any record is left out, never 0 */
  const monthly = h => {
    const s = Report.site(h);
    return s.months.map((ym, i) => [ym, s.values[i]]).filter(([, v]) => v != null)
      .map(([ym, v]) => item(s.mode === "fc" ? Period.short(ym) + "*" : MONTHS[+ym.slice(5) - 1], v, count(v), s.mode === "fc" ? {estimate:true, low:v, high:v} : undefined));
  };
  /* sex, age and laboratory exist for one year: shown for it and, as a labelled reference,
     for forecast months */
  const profiled = (h, rows) => Report.site(h).profile ? rows : [];
  const profileTitle = (text, h) => { const s = Report.site(h); return !s.profile ? `${text}: sin detalle de ${s.year}` : s.mode === "fc" ? `${text}, ${s.profile} (referencia)` : `${text}, ${s.profile}`; };

  /* data a person can pick. types[0] is the default shape; rows() is empty when there is
     not enough information. "dona" is only offered for parts of a whole. */
  const DATASETS = {
    months: {name:"Casos por mes", types:["columnas","linea"], title:h => Report.site(h).monthlyTitle, rows:monthly},
    forecast: {name:"Pronóstico de los próximos meses", types:["columnas","linea"],
      title:h => Report.site(h).mode === "fc" ? `Pronóstico desde ${Period.name(Period.get())} (* con rango del 80 %)` : `Sin pronóstico: ${Period.name(Period.get())} es un periodo pasado`,
      /* the same forecast the map shows (period.js): the selected month and the two after it */
      rows:h => {
        const all = Period.F.forecastMonths, from = all.indexOf(Period.get());
        return from < 0 ? [] : all.slice(from, from + 3).map(ym => {
          const v = Period.hospital(h, ym), [low, high] = Period.range(v, ym) || [v, v];
          return item(Period.short(ym) + "*", v, count(v), {low, high, estimate:true});
        });
      }},
    sex: {name:"Sexo", types:["dona","barras","columnas"], title:h => profileTitle("Casos por sexo", h),
      rows:h => profiled(h, h.female == null ? [] : [item("Mujeres", h.female, percent(h.female)), item("Hombres", 1 - h.female, percent(1 - h.female))])},
    ages: {name:"Edad", types:["barras","columnas","dona"], title:h => profileTitle("Casos por edad", h),
      rows:h => profiled(h, h.ages ? h.ages.map((v, i) => item(AGES[i], v, count(v), {hidden:v < 0})) : [])},
    severity: {name:"Gravedad y hospitalización", types:["barras","columnas"], max:null,
      title:h => Report.site(h).mode === "hosp" ? `Hospitalizados y dengue grave, ${Report.site(h).year} (personas)` : profileTitle("Gravedad (% de sus casos)", h),
      rows:h => {
        const s = Report.site(h);
        if (s.mode === "hosp") return s.history ? [item("Hospitalizados", s.history[0], count(s.history[0])), item("Dengue grave", s.history[1], count(s.history[1]))] : [];
        return profiled(h, [["Hospitalizados", h.admitted], ["Dengue grave", h.severe], ["Confirmados por laboratorio", h.lab]]
          .filter(r => r[1] != null).map(([l, v]) => item(l, v, percent(v), {share:true})));
      }},
    origin: {name:"Municipio de procedencia", types:["barras","columnas"], title:h => Report.site(h).originsTitle,
      rows:(h, name) => Report.site(h).origins.map(([c, v]) => item(name(c).replace(/ \(.*/, ""), v, count(v)))},
    hospitals: {name:"Comparación con otros hospitales del municipio", types:["barras","columnas"],
      title:h => `${Report.site(h).mode === "fc" ? "Casos esperados" : Report.site(h).mode === "hosp" ? "Hospitalizados" : "Casos notificados"} en ${Period.name(Period.get())}: hospitales del municipio (resaltado: el suyo)`,
      rows:h => {
        const mode = Report.site(h).mode, ym = Period.get();
        const value = x => mode === "hosp" ? window.HOSPITAL_HISTORY?.[x.id]?.[ym]?.[0] ?? null : Period.hospital(x, ym);
        const all = DATA.hospitals.filter(x => x.town === h.town && value(x) != null).sort((a, b) => value(b) - value(a));
        const top = all.slice(0, 7);
        if (!top.includes(h) && value(h) != null) top.push(h);
        return top.map(x => item(x.n, value(x), count(value(x)), {mine:x === h}));
      }}
  };

  /* ---------- drawing: self-contained SVG, so the same chart works on screen and in the PDF ---------- */
  const W = 600;
  const cut = (s, n) => s.length > n ? s.slice(0, n - 1) + "…" : s;
  const txt = (x, y, s, extra = "") => `<text x="${x}" y="${y}" fill="${INK}" ${extra}>${esc(s)}</text>`;
  const svg = (height, body, label) => `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${height}" viewBox="0 0 ${W} ${height}" font-family="sans-serif" font-size="11" role="img" aria-label="${esc(label)}">${body}</svg>`;
  const fillOf = r => r.estimate ? SOFT : r.mine ? DARK : BLUE;

  function upright(rows, max, line){
    const base = 160, step = W / rows.length, y = v => base - v / max * 135;
    const at = i => i * step + step / 2;
    const marks = rows.map((r, i) => {
      const x = at(i), w = Math.min(step * .62, 90);
      const dashed = r.estimate ? ` stroke="${DARK}" stroke-width="1.5" stroke-dasharray="4 2"` : "";
      const mark = line ? `<circle cx="${x}" cy="${y(r.v)}" r="4" fill="${r.estimate ? SOFT : BLUE}" stroke="${DARK}"/>`
        : `<rect x="${x - w / 2}" y="${y(r.v)}" width="${w}" height="${base - y(r.v)}" rx="3" fill="${fillOf(r)}"${dashed}/>`;
      const range = r.estimate ? `<path stroke="${DARK}" stroke-width="1.5" fill="none" d="M${x} ${y(r.low)}V${y(r.high)}M${x - 5} ${y(r.high)}h10M${x - 5} ${y(r.low)}h10"/>` : "";
      return `<g><title>${esc(r.label)}: ${esc(r.text)}</title>${mark}${range}` +
        txt(r.estimate ? x + 14 : x, y(r.v) - 6, r.text === "menos de 5" && step < 80 ? "<5" : r.text, 'text-anchor="middle"') +
        txt(x, base + 16, cut(r.label, Math.floor(step / 6)), 'text-anchor="middle"') + "</g>";
    });
    let joins = "";
    if (line) for (let i = 1; i < rows.length; i++)
      joins += `<line x1="${at(i - 1)}" y1="${y(rows[i - 1].v)}" x2="${at(i)}" y2="${y(rows[i].v)}" stroke="${BLUE}" stroke-width="2"${rows[i].estimate ? ' stroke-dasharray="5 3"' : ""}/>`;
    return [182, `<line x1="0" x2="${W}" y1="${base}" y2="${base}" stroke="#D6E4EE"/>` + joins + marks.join("")];
  }
  function sideways(rows, max){
    const body = rows.map((r, i) => {
      const y = i * 24 + 4, w = r.v / max * 270;
      return `<g><title>${esc(r.label)}: ${esc(r.text)}</title>` + txt(0, y + 11, cut(r.label, 40), r.mine ? 'font-weight="700"' : "") +
        `<rect x="245" y="${y}" width="${w}" height="14" rx="3" fill="${fillOf(r)}"/>` + txt(251 + w, y + 11, r.text) + "</g>";
    });
    return [rows.length * 24 + 8, body.join("")];
  }
  function donut(rows){
    const total = rows.reduce((s, r) => s + r.v, 0) || 1, colors = rows.length === 2 ? ["#0B5CAD", "#57B6A9"] : RAMP;
    let turn = -Math.PI / 2;
    const point = (a, r) => `${90 + r * Math.cos(a)} ${85 + r * Math.sin(a)}`;
    const parts = rows.map((r, i) => {
      const from = turn, size = Math.min(r.v / total, .9999) * Math.PI * 2;
      turn += r.v / total * Math.PI * 2;
      const slice = size ? `<path fill="${colors[i]}" stroke="#fff" stroke-width="2" d="M${point(from, 75)}A75 75 0 ${size > Math.PI ? 1 : 0} 1 ${point(from + size, 75)}L${point(from + size, 42)}A42 42 0 ${size > Math.PI ? 1 : 0} 0 ${point(from, 42)}Z"/>` : "";
      const y = 40 + i * 24;
      return `<g><title>${esc(r.label)}: ${esc(r.text)}</title>${slice}<rect x="200" y="${y - 10}" width="12" height="12" rx="3" fill="${colors[i]}"/>` +
        txt(220, y, `${r.label}: ${r.text}`, 'font-size="13"') + "</g>";
    });
    return [170, parts.join("")];
  }

  /* shapes that are honest for these rows */
  function allowed(key, rows){
    return DATASETS[key].types.filter(t => t !== "dona" || (!rows.some(r => r.hidden) && rows.some(r => r.v > 0)));
  }
  function draw(spec, h, name){
    const set = DATASETS[spec.data], rows = set.rows(h, name), title = set.title(h);
    if (!rows.length) return {title, svg:svg(24, `<text x="0" y="16" fill="${MUTED}">Sin datos de este hospital para ${esc(Period.name(Period.get()))}.</text>`, title)};
    const types = allowed(spec.data, rows), type = types.includes(spec.type) ? spec.type : types[0];
    const max = rows.some(r => r.share) ? 1 : Math.max(1, ...rows.map(r => Math.max(r.v, r.high || 0)));
    const [height, body] = type === "dona" ? donut(rows) : type === "barras" ? sideways(rows, max) : upright(rows, max, type === "linea");
    return {title, svg:svg(height, body, title)};
  }

  /* any rows (item()) drawn as a chart: used by "Gráficas según etiqueta" */
  function plot(rows, type, title, fixedMax){
    if (!rows.length) return {title, svg:svg(24, `<text x="0" y="16" fill="${MUTED}">Sin datos suficientes para esta etiqueta.</text>`, title)};
    const ok = type !== "dona" || (!rows.some(r => r.hidden) && rows.some(r => r.v > 0));
    const shape = ok ? type : "barras", max = fixedMax || Math.max(1, ...rows.map(r => Math.max(r.v, r.high || 0)));
    const [height, body] = shape === "dona" ? donut(rows) : shape === "barras" ? sideways(rows, max) : upright(rows, max, shape === "linea");
    return {title, svg:svg(height, body, title)};
  }

  /* ---------- AI: from the selected data and the request to a list of charts ---------- */
  /* Gemini first when its server is set; Ollama if that fails. Answers {charts, by}. */
  async function plan(keys, request){
    if (PROXY_URL) try {
      const reply = await fetch(PROXY_URL, {method:"POST", signal:AbortSignal.timeout(20000),
        headers:{"Content-Type":"application/json"}, body:JSON.stringify({data:keys, request:request.slice(0, 200)})});
      if (!reply.ok) throw new Error("respuesta " + reply.status);
      const answer = await reply.json();
      return {charts:tidy(answer.charts, keys), by:`Gemini (${answer.model})`};
    } catch (error) { console.warn("Gemini:", error.message); }
    return {charts:await local(keys, request), by:`la IA local (${AI.model})`};
  }
  async function local(keys, request){
    const list = keys.map(k => `- ${k}: ${DATASETS[k].name}. Formas posibles: ${DATASETS[k].types.map(t => `${t} (${TYPES[t]})`).join(", ")}.`).join("\n");
    const prompt = "Eres un asistente que elige las gráficas de un informe de dengue para un hospital.\n" +
      `Datos disponibles:\n${list}\n\nPedido de la persona: "${request || "las gráficas más claras para un director"}"\n\n` +
      "Responde con las gráficas a dibujar, en orden de importancia. Usa la forma que la persona pida si es posible. " +
      "Si pide solo algunos datos, incluye solo esos; si no, incluye una gráfica por cada dato disponible.";
    const format = {type:"object", required:["charts"], properties:{charts:{type:"array", items:{type:"object", required:["data","type"],
      properties:{data:{type:"string", enum:keys}, type:{type:"string", enum:Object.keys(TYPES)}}}}}};
    const reply = await fetch(AI.url, {method:"POST", signal:AbortSignal.timeout(90000),
      body:JSON.stringify({model:AI.model, prompt, format, stream:false, think:false, options:{temperature:0, num_predict:400}})});
    if (!reply.ok) throw new Error("respuesta " + reply.status);
    return tidy(JSON.parse((await reply.json()).response).charts, keys);
  }
  /* keep only selected data, valid shapes and no repeats */
  function tidy(charts, keys){
    const seen = new Set(), out = [];
    for (const c of charts || []){
      if (!keys.includes(c.data)) continue;
      const type = DATASETS[c.data].types.includes(c.type) ? c.type : DATASETS[c.data].types[0];
      if (!seen.has(c.data + type)){ seen.add(c.data + type); out.push({data:c.data, type}); }
    }
    if (!out.length) throw new Error("respuesta vacía");
    return out.slice(0, 8);
  }
  const defaults = keys => keys.map(k => ({data:k, type:DATASETS[k].types[0]}));

  /* ---------- PDF: A4 pages painted on a canvas and wrapped as images, with no libraries ---------- */
  const PAGE = {w:1240, h:1754, margin:90};
  const load = source => new Promise((ok, fail) => {
    const image = new Image();
    image.onload = () => ok(image);
    image.onerror = fail;
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(source);
  });
  /* formal layout: letterhead with the logo on every page, footer with page numbers */
  const NAVY = "#022143", GREY = "#5B6B7C", FONT = "Arial, Helvetica, sans-serif";
  async function sheet(footer){
    const out = [], width = PAGE.w - PAGE.margin * 2, M = PAGE.margin, R = PAGE.w - M;
    const logo = await new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = window.LOGO.full; });
    const today = new Date().toLocaleDateString("es-CO", {day:"numeric", month:"long", year:"numeric"});
    let ctx, y;
    const page = () => {
      const canvas = document.createElement("canvas");
      canvas.width = PAGE.w; canvas.height = PAGE.h;
      ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, PAGE.w, PAGE.h);
      ctx.drawImage(logo, M, 40, 64 * logo.width / logo.height, 64);
      ctx.textAlign = "left"; ctx.fillStyle = GREY; ctx.font = `15px ${FONT}`; ctx.fillText("SISTEMA DE ANTICIPACIÓN DE CASOS DE DENGUE · COLOMBIA", M, 122);
      ctx.textAlign = "right"; ctx.fillStyle = NAVY; ctx.font = `700 17px ${FONT}`; ctx.fillText("INFORME TÉCNICO INSTITUCIONAL", R, 76);
      ctx.fillStyle = GREY; ctx.font = `15px ${FONT}`; ctx.fillText(`Emisión: ${today}`, R, 100);
      ctx.textAlign = "left";
      ctx.fillStyle = NAVY; ctx.fillRect(M, 136, width, 4);
      ctx.fillStyle = GREEN; ctx.fillRect(M, 145, width, 1.5);
      out.push(canvas); y = 176;
    };
    const room = height => { if (y + height > PAGE.h - PAGE.margin - 20) page(); };
    const write = (line, size, bold, color) => {
      const font = `${bold ? "700 " : ""}${size}px ${FONT}`;
      let row = "";
      const flush = () => { room(size * 1.5); ctx.font = font; ctx.fillStyle = color; ctx.fillText(row, PAGE.margin, y + size); y += size * 1.5; };
      ctx.font = font;
      for (const word of line.split(" ")){
        if (row && ctx.measureText(row + " " + word).width > width){ flush(); row = word; ctx.font = font; }
        else row = row ? row + " " + word : word;
      }
      flush();
    };
    page();
    /* signature block, then every page's footer once the page count is known */
    const finish = () => {
      room(150);
      y += 60;
      [["Elaborado por", "DengueMonitor (generación automática)"], ["Revisado por", "Nombre y cargo"], ["Aprobado por", "Nombre, cargo y firma"]].forEach(([a, b], i) => {
        const x = M + i * (width / 3);
        ctx.fillStyle = INK; ctx.fillRect(x, y, width / 3 - 30, 1.5);
        ctx.font = `700 18px ${FONT}`; ctx.fillText(a, x, y + 28);
        ctx.font = `17px ${FONT}`; ctx.fillStyle = GREY; ctx.fillText(b, x, y + 52);
      });
      out.forEach((canvas, i) => {
        const g = canvas.getContext("2d"), base = PAGE.h - 56;
        g.fillStyle = "#C9D3DE"; g.fillRect(M, base - 26, width, 1.5);
        g.font = `14px ${FONT}`; g.fillStyle = GREY; g.textAlign = "left";
        g.fillText(footer, M, base);
        g.textAlign = "right"; g.fillText(`Página ${i + 1} de ${out.length}`, R, base);
        g.textAlign = "left";
      });
      return out;
    };
    return {width, room, write, finish, get ctx(){ return ctx; }, get y(){ return y; }, set y(v){ y = v; }, break:page};
  }
  const FOOTER = "DengueMonitor · Documento de apoyo a la decisión. No reemplaza el criterio clínico ni epidemiológico.";
  async function pages(text, figures){
    const s = await sheet(FOOTER), {width, room, write} = s;
    const [head, ...sections] = text.split("\n\n");
    head.split("\n").forEach((line, i) => write(line, i ? 24 : 30, i < 2, i ? INK : NAVY));
    s.y += 24;
    for (const f of figures){
      const image = await load(f.svg), height = image.height * width / image.width;
      room(height + 60);
      write(f.title, 24, true, INK);
      s.ctx.drawImage(image, PAGE.margin, s.y + 8, width, height);
      s.y += height + 36;
    }
    for (const section of sections){
      room(110);
      section.split("\n").forEach(line => write(line, 22, line === line.toUpperCase(), line === line.toUpperCase() ? NAVY : INK));
      s.y += 20;
    }
    return s.finish();
  }

  /* The formal report (period.js) drawn straight to PDF, without the print dialog. It reads the
     report as shown, so both always say the same. */
  async function documentPages(doc, code, css){
    const s = await sheet(`DengueMonitor · ${code} · Documento de apoyo a la decisión`), M = PAGE.margin, width = s.width;
    const clean = el => el.textContent.replace(/\s+/g, " ").trim();
    const wrap = (text, w) => {
      const rows = [];
      let row = "";
      for (const word of text.split(" ")){
        if (row && s.ctx.measureText(row + " " + word).width > w){ rows.push(row); row = word; }
        else row = row ? row + " " + word : word;
      }
      return rows.concat(row);
    };
    const table = el => {
      const all = [...el.rows].map(r => [...r.cells].map(clean));
      if (!all.length) return;
      const head = el.tHead ? all.shift() : null, columns = (head || all[0]).length, size = columns > 4 ? 15 : 17;
      /* wider columns for longer texts, within limits */
      const weight = Array.from({length:columns}, (_, i) => Math.min(40, Math.max(9, ...[head || [], ...all].map(r => (r[i] || "").length))));
      const total = weight.reduce((a, b) => a + b, 0), widths = weight.map(w => w / total * width);
      const row = (cells, header, shade) => {
        const font = `${header ? "700 " : ""}${size}px ${FONT}`;
        s.ctx.font = font;
        const parts = cells.map((c, i) => wrap(c, widths[i] - 12));
        const height = Math.max(...parts.map(p => p.length)) * size * 1.35 + 8;
        if (s.y + height > PAGE.h - M - 20){ s.break(); if (head && !header) row(head, true); }
        const ctx = s.ctx;
        ctx.font = font;
        if (header || shade){ ctx.fillStyle = header ? NAVY : "#F6F8FA"; ctx.fillRect(M, s.y, width, height); }
        ctx.fillStyle = header ? "#fff" : INK;
        let x = M;
        parts.forEach((lines, i) => { lines.forEach((l, n) => ctx.fillText(l, x + 6, s.y + 4 + size + n * size * 1.35)); x += widths[i]; });
        ctx.fillStyle = "#DCE3EA";
        ctx.fillRect(M, s.y + height - 1, width, 1);
        s.y += height;
      };
      s.room(90);
      if (head) row(head, true);
      all.forEach((r, i) => row(r, false, i % 2));
      s.y += 14;
    };
    const figure = async el => {
      const svg = el.querySelector("svg");
      if (!svg) return;
      const copy = svg.cloneNode(true), [, , w, h] = copy.getAttribute("viewBox").split(/\s+/).map(Number);
      copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
      copy.setAttribute("width", w);
      copy.setAttribute("height", h);
      const style = el.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "style");
      style.textContent = css + " text{font-family:Arial,sans-serif}";
      copy.prepend(style);
      const image = await load(new XMLSerializer().serializeToString(copy)), height = width * h / w;
      s.room(height + 90);
      const title = el.querySelector("figcaption");
      if (title) s.write(clean(title), 20, true, INK);
      s.ctx.drawImage(image, M, s.y + 6, width, height);
      s.y += height + 14;
      const legend = [...el.querySelectorAll(".tslegend span")].map(clean);
      if (legend.length) s.write(`Línea continua: ${legend[0].toLowerCase()}. Línea discontinua: ${legend[1].toLowerCase()}. Franja: ${legend[2].toLowerCase()}. Línea punteada: ${legend[3]}.`, 15, false, GREY);
      s.y += 14;
    };
    const walk = async el => {
      if (el.matches(".toolbar,.letterhead,.rule,.sign,script,style")) return;
      if (el.matches("table")) return table(el);
      if (el.matches("figure")) return figure(el);
      if (el.matches("h1")) return s.write(clean(el), 26, true, NAVY);
      if (el.matches("h2")){ s.room(120); s.y += 18; return s.write(clean(el).toUpperCase(), 21, true, NAVY); }
      if (el.matches("h3")){ s.room(120); return s.write(clean(el), 19, true, INK); }
      if (el.matches("li")) return s.write("• " + clean(el), 18, false, INK);
      if (el.matches("p,.notice")){ s.write(clean(el), el.matches(".note") ? 15 : 18, false, el.matches(".note") ? GREY : INK); s.y += 8; return; }
      for (const child of el.children) await walk(child);
    };
    for (const child of doc.body.children) await walk(child);
    return s.finish();
  }
  function wrapPdf(canvases){
    const encoder = new TextEncoder(), chunks = [], offsets = [];
    let size = 0;
    const push = data => { const bytes = typeof data === "string" ? encoder.encode(data) : data; chunks.push(bytes); size += bytes.length; };
    const object = (id, head, stream) => {
      offsets[id] = size;
      push(`${id} 0 obj\n${head}\n`);
      if (stream){ push("stream\n"); push(stream); push("\nendstream\n"); }
      push("endobj\n");
    };
    push("%PDF-1.4\n");
    const first = i => 3 + i * 3;
    object(1, "<< /Type /Catalog /Pages 2 0 R >>");
    object(2, `<< /Type /Pages /Count ${canvases.length} /Kids [${canvases.map((_, i) => `${first(i)} 0 R`).join(" ")}] >>`);
    canvases.forEach((canvas, i) => {
      const id = first(i), jpeg = Uint8Array.from(atob(canvas.toDataURL("image/jpeg", .92).split(",")[1]), c => c.charCodeAt(0));
      const paint = "q 595 0 0 842 0 0 cm /P Do Q";
      object(id, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /P ${id + 2} 0 R >> >> /Contents ${id + 1} 0 R >>`);
      object(id + 1, `<< /Length ${paint.length} >>`, paint);
      object(id + 2, `<< /Type /XObject /Subtype /Image /Width ${canvas.width} /Height ${canvas.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>`, jpeg);
    });
    const total = first(canvases.length), start = size;
    push(`xref\n0 ${total}\n0000000000 65535 f \n`);
    for (let id = 1; id < total; id++) push(String(offsets[id]).padStart(10, "0") + " 00000 n \n");
    push(`trailer\n<< /Size ${total} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`);
    return new Blob(chunks, {type:"application/pdf"});
  }
  const pdf = async (text, figures) => wrapPdf(await pages(text, figures));
  const documentPdf = async (doc, code, css) => wrapPdf(await documentPages(doc, code, css));

  return {DATASETS, TYPES, model:AI.model, online:Boolean(PROXY_URL), draw, plot, item, plan, defaults, pdf, documentPdf};
})();
