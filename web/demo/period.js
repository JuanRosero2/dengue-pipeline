"use strict";
/* Selected period, the value of every level for it, the time-series chart and the territorial
   reports. Everything reads forecast.js (FORECAST) and catchment.js (CATCHMENT), so the map,
   panels, charts and reports always show the same numbers for the same month. */
const Period = (() => {
  const F = window.FORECAST;
  const NAMES = ["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"];
  const name = ym => `${NAMES[+ym.slice(5) - 1]} de ${ym.slice(0, 4)}`;
  const Name = ym => name(ym).replace(/^./, c => c.toUpperCase());
  const short = ym => `${NAMES[+ym.slice(5) - 1].slice(0, 3)} ${ym.slice(2, 4)}`;
  const ti = ym => F.timeline.indexOf(ym);
  const fi = ym => F.forecastMonths.indexOf(ym);
  const fmt = v => Math.round(v).toLocaleString("es-CO");
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  /* obs: municipal microdata (onset month); obs26: 2026 bulletins (department and country
     only, notifications); fc: forecast; none: no data for that month */
  function kind(ym){
    if (fi(ym) >= 0) return "fc";
    if (ym <= F.microdataUntil) return "obs";
    if (ym <= F.observedUntil) return "obs26";
    return "none";
  }
  const info = ym => F.horizons[ym] || null;
  /* readable name of each evaluated model */
  const MODEL_NAMES = {poisson:"regresión de Poisson", lightgbm:"LightGBM", ensamble:"ensamble (Poisson + LightGBM)", chronos2:"Chronos-2"};
  const SHORT = {poisson:"Poisson", lightgbm:"LightGBM", ensamble:"Ensamble", chronos2:"Chronos-2"};
  const modelShort = m => m.endsWith("_clima") ? `${SHORT[m.slice(0, -6)] || m} + clima` : SHORT[m] || m;
  const modelName = m => m.endsWith("_clima") ? `${MODEL_NAMES[m.slice(0, -6)] || m} con clima` : MODEL_NAMES[m] || m;
  let current = F.forecastMonths[0];
  const listeners = [];
  const get = () => current;
  function set(ym){
    if (kind(ym) === "none") return;
    current = ym;
    listeners.forEach(f => f(ym));
  }
  const onChange = f => listeners.push(f);

  /* ---------- values: null means "no data for this level and month", never 0 ---------- */
  function muni(code, ym = current){
    const s = F.muni[code], k = kind(ym);
    if (!s) return null;
    if (k === "fc") return s.f[fi(ym)];
    if (k === "obs") return s.o[ti(ym)] ?? null;
    return null;
  }
  function dept(code, ym = current){
    const s = F.dept[code], k = kind(ym);
    if (!s) return null;
    if (k === "fc") return s.f[fi(ym)];
    if (k === "obs" || k === "obs26") return s.o[ti(ym)] ?? null;
    return null;
  }
  function nation(ym = current){
    const k = kind(ym);
    if (k === "fc") return F.nation.f[fi(ym)];
    if (k === "obs" || k === "obs26") return F.nation.o[ti(ym)] ?? null;
    return null;
  }
  /* a hospital: its share of each municipality's forecast (catchment.js); in 2025 the cases
     it notified (data.js); no hospital data for other observed months */
  const weights = new Map();
  for (const [code, s] of Object.entries(window.CATCHMENT?.split || {}))
    for (const [id, w] of s.w){
      if (!weights.has(id)) weights.set(id, []);
      weights.get(id).push([code, w]);
    }
  function hospital(h, ym = current){
    const k = kind(ym);
    if (k === "fc") return (weights.get(h.id) || []).reduce((s, [c, w]) => s + (muni(c, ym) ?? 0) * w, 0);
    if (k === "obs" && h.monthly && ym.slice(0, 4) === DATA.dataUntil.slice(0, 4)) return h.monthly[+ym.slice(5) - 1];
    return null;
  }
  const hospitalizationRate = code => F.muni[code]?.hr ?? null;
  const population = code => F.muni[code]?.pop ?? null;
  function range(v, ym = current){
    const h = info(ym);
    return h && v != null && v >= 0 ? [v * h.low_ratio, v * h.high_ratio] : null;
  }
  const number = v => v == null ? "sin dato" : v < 0 || (v > 0 && v < 5) ? "menos de 5" : fmt(v);
  function label(ym = current){
    const k = kind(ym), h = info(ym);
    if (k === "fc") return `Pronóstico a ${h.h} ${h.h === 1 ? "mes" : "meses"}`;
    if (k === "obs") return "Observado (SIVIGILA)";
    if (k === "obs26") return "Observado 2026 (boletines INS)";
    return "Sin datos";
  }
  /* what can be said about a month, in plain words */
  function note(ym = current){
    const k = kind(ym), h = info(ym);
    if (k === "fc"){
      const warn = h.status === "disponible" ? "" : " Error alto: úselo como orden de magnitud, no como cifra exacta.";
      return `Pronóstico generado el ${day(F.generated)} con los boletines del INS hasta ${name(F.origin)}. ` +
        `Modelo: ${modelName(h.model)}, elegido para este horizonte; por departamento y distrito; cada municipio recibe su parte histórica (2023-2025). ` +
        `Error histórico a este horizonte: ${pct(h.wape_a)} en 2024-2025 y ${pct(h.wape_b)} en 2026. Rango del 80 %.${warn}`;
    }
    if (k === "obs") return "Casos reales por mes de inicio de síntomas (microdatos SIVIGILA del INS). Los conteos de 1 a 4 se muestran como \"menos de 5\".";
    if (k === "obs26") return `Casos notificados en los boletines semanales del INS (hasta ${name(F.observedUntil)}). En 2026 solo hay cifras por departamento y distrito: no hay dato por municipio ni por hospital.`;
    return "No hay datos para este mes.";
  }
  const pct = v => v == null ? "sin dato" : `${Math.round(v * 100)} %`;
  const day = iso => `${+iso.slice(8)} de ${NAMES[+iso.slice(5, 7) - 1]} de ${iso.slice(0, 4)}`;

  /* ---------- selector: year and month, with only the months that have data ---------- */
  function selector(yearBox, monthBox, chip, statusLine){
    const years = [...new Set(F.timeline.map(m => m.slice(0, 4)))];
    yearBox.innerHTML = years.map(y => `<option value="${y}">${y}</option>`).join("");
    const fill = () => {
      const y = yearBox.value;
      monthBox.innerHTML = NAMES.map((n, i) => {
        const ym = `${y}-${String(i + 1).padStart(2, "0")}`, k = kind(ym), h = info(ym);
        const tag = k === "fc" ? (h.status === "disponible" ? " · pronóstico" : " · pronóstico con advertencia") : k === "obs26" ? " · solo departamento" : k === "none" ? " · sin datos" : "";
        return `<option value="${ym}" ${k === "none" ? "disabled" : ""}>${n.replace(/^./, c => c.toUpperCase())}${tag}</option>`;
      }).join("");
    };
    const show = () => {
      yearBox.value = current.slice(0, 4);
      fill();
      monthBox.value = current;
      const k = kind(current), h = info(current);
      chip.className = "chip " + (k === "fc" ? (h.status === "disponible" ? "fc" : "warn") : "obs");
      chip.textContent = label(current) + (k === "fc" && h.status !== "disponible" ? " · con advertencia" : "");
      statusLine.textContent = note(current);
    };
    yearBox.onchange = () => {
      const y = yearBox.value;
      const options = F.timeline.filter(m => m.startsWith(y) && kind(m) !== "none");
      /* keep the same month when the new year has it, otherwise the closest one */
      const same = `${y}${current.slice(4)}`;
      set(options.includes(same) ? same : options[0]);
    };
    monthBox.onchange = () => set(monthBox.value);
    onChange(show);
    show();
  }

  /* ---------- time-series chart: observed (solid), forecast (dashed) with its 80 % band ---- */
  function chart(getter, {title, months = 48, wide = false} = {}){
    const end = F.timeline.length - 1, start = Math.max(0, end - months - F.forecastMonths.length);
    const pts = F.timeline.slice(start).map(ym => ({ym, k:kind(ym), v:getter(ym)}));
    /* wide: a full-width panoramic version for the page; the report keeps 640 x 230 */
    const W = wide ? 1100 : 640, H = wide ? 260 : 230, L = 52, R = 12, T = 14, B = 40;
    const vals = pts.flatMap(p => { const r = p.k === "fc" ? range(p.v, p.ym) : null; return [p.v, r?.[1]]; }).filter(v => v != null && v >= 0);
    if (!vals.length) return `<p class="small muted">Sin datos para graficar en este nivel.</p>`;
    const max = Math.max(...vals) * 1.08 || 1;
    const x = i => L + i * (W - L - R) / Math.max(1, pts.length - 1), y = v => T + (H - T - B) * (1 - Math.max(v, 0) / max);
    const vy = v => y(v < 0 ? 2 : v);   /* "menos de 5" drawn near 2 */
    const line = (sel, cls) => {
      let d = "", pen = false;
      pts.forEach((p, i) => {
        if (!sel(p) || p.v == null){ pen = false; return; }
        d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + vy(p.v).toFixed(1); pen = true;
      });
      return d ? `<path class="${cls}" d="${d}"/>` : "";
    };
    const obsLine = line(p => p.k === "obs" || p.k === "obs26", "ln obs");
    /* forecast line starts at the last observed point so the two connect */
    const lastObs = pts.map((p, i) => [p, i]).filter(([p]) => (p.k === "obs" || p.k === "obs26") && p.v != null).pop();
    const fcPts = pts.map((p, i) => [p, i]).filter(([p]) => p.k === "fc" && p.v != null);
    const fcD = (lastObs && lastObs[1] === fcPts[0]?.[1] - 1 ? [lastObs, ...fcPts] : fcPts).map(([p, i], j) => (j ? "L" : "M") + x(i).toFixed(1) + " " + vy(p.v).toFixed(1)).join("");
    const band = fcPts.length ? `<path class="band" d="${fcPts.map(([p, i], j) => (j ? "L" : "M") + x(i).toFixed(1) + " " + y(range(p.v, p.ym)[1]).toFixed(1)).join("")}${fcPts.slice().reverse().map(([p, i]) => "L" + x(i).toFixed(1) + " " + y(range(p.v, p.ym)[0]).toFixed(1)).join("")}Z"/>` : "";
    const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => max * f);
    const grid = ticks.map(t => `<line class="gr" x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/><text class="ax" x="${L - 6}" y="${y(t) + 4}" text-anchor="end">${fmt(t)}</text>`).join("");
    const xt = pts.map((p, i) => p.ym.endsWith("-01") || i === pts.length - 1 ? `<text class="ax" x="${x(i)}" y="${H - B + 16}" text-anchor="middle">${short(p.ym)}</text>` : "").join("");
    const sel = pts.findIndex(p => p.ym === current);
    const marker = sel >= 0 ? `<line class="sel" x1="${x(sel)}" x2="${x(sel)}" y1="${T}" y2="${H - B}"/>${pts[sel].v != null ? `<circle class="dot" cx="${x(sel)}" cy="${vy(pts[sel].v)}" r="4.5"/>` : ""}` : "";
    const dots = fcPts.map(([p, i]) => `<circle class="fcdot" cx="${x(i)}" cy="${vy(p.v)}" r="3"><title>${Name(p.ym)}: ${number(p.v)} (pronóstico)</title></circle>`).join("");
    const gap = pts.some(p => p.k === "obs26" && p.v == null) ? `<text class="ax" x="${x(pts.findIndex(p => p.k === "obs26")) + 4}" y="${T + 12}">2026: sin dato municipal</text>` : "";
    return `<figure class="ts"><figcaption>${esc(title || "Casos por mes")}</figcaption>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title || "Casos por mes")}: observados y pronóstico">${grid}${band}${obsLine}${fcD ? `<path class="ln fc" d="${fcD}"/>` : ""}${dots}${marker}${gap}${xt}</svg>
      <div class="tslegend small muted"><span><i class="k obs"></i>Observado</span><span><i class="k fc"></i>Pronóstico</span><span><i class="k band"></i>Rango del 80 %</span><span><i class="k sel"></i>${Name(current)}</span></div></figure>`;
  }

  /* ---------- territorial reports: Colombia, department, municipality, hospital ---------- */
  const slug = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "");
  function csv(rows, header){
    const cell = v => v == null ? "" : typeof v === "number" ? String(Math.round(v * 10) / 10) : `"${String(v).replace(/"/g, '""')}"`;
    return "﻿" + [header, ...rows].map(r => r.map(cell).join(";")).join("\r\n");
  }
  function download(name, text, type){
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], {type}));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }
  /* spec: {level, title, place, value, population, hospitalizations, chartHtml, summary[],
            tables:[{title, header[], rows[][], note}], sections:[{title, lines[]}]} */
  function report(spec){
    const file = `DengueReady_${slug(spec.fileName || spec.title)}_${current}`;
    const k = kind(current), r = k === "fc" ? range(spec.value) : null, h = info(current);
    const incidence = spec.value != null && spec.value >= 0 && spec.population ? spec.value * 1e5 / spec.population : null;
    const kpi = (v, t) => `<div class="kpi"><b>${v}</b><span>${t}</span></div>`;
    const table = t => `<h2>${esc(t.title)}</h2><table><thead><tr>${t.header.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${t.rows.map(row => `<tr>${row.map(c => `<td>${c == null ? "sin dato" : esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>${t.note ? `<p class="note">${esc(t.note)}</p>` : ""}`;
    const now = new Date();
    const stamp = `${now.toLocaleDateString("es-CO", {day:"numeric", month:"long", year:"numeric"})}, ${now.toLocaleTimeString("es-CO", {hour:"2-digit", minute:"2-digit"})}`;
    const html = `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>${file}</title><style>
      @page{size:A4;margin:16mm 14mm 18mm;@bottom-right{content:"Página " counter(page) " de " counter(pages);font:9pt sans-serif;color:#52677A}@bottom-left{content:"DengueReady · ${esc(spec.title)} · ${Name(current)}";font:9pt sans-serif;color:#52677A}}
      body{font:11pt/1.45 'IBM Plex Sans',system-ui,sans-serif;color:#102A43;margin:0 auto;max-width:820px;padding:18px}
      header{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #1B7F5A;padding-bottom:10px;margin-bottom:14px}
      .brand{display:flex;gap:8px;align-items:center;font-weight:700;font-size:18pt;color:#0B5CAD} .brand svg{width:36px;height:34px}
      h1{font-size:17pt;margin:4px 0 2px;color:#0B5CAD} h2{font-size:12.5pt;margin:18px 0 6px;color:#0B5CAD;break-after:avoid} .meta{font-size:9.5pt;color:#52677A;text-align:right}
      .kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:10px 0} .kpi{border:1px solid #D6E4EE;border-radius:8px;padding:8px} .kpi b{display:block;font-size:15pt} .kpi span{font-size:9pt;color:#52677A}
      table{width:100%;border-collapse:collapse;font-size:9.5pt;break-inside:auto} th,td{border-bottom:1px solid #D6E4EE;padding:4px 6px;text-align:left} th{background:#F5F9FC} tr{break-inside:avoid}
      .note{font-size:9pt;color:#52677A;margin:4px 0} .badge{display:inline-block;border-radius:99px;padding:2px 10px;font-size:9pt;font-weight:600;background:#EAF6EF;color:#14573F} .badge.warn{background:#FFF3E6;color:#B4400F}
      ul{margin:4px 0 0 18px;padding:0} li{margin:2px 0}
      figure{margin:6px 0;break-inside:avoid} figcaption{font-weight:600;font-size:10pt} svg.chart{width:100%;height:auto}
      ${CHART_CSS}
      .toolbar{position:sticky;top:0;background:#fff;padding:8px 0;display:flex;gap:8px;border-bottom:1px solid #D6E4EE;margin-bottom:10px}
      .toolbar button{font:inherit;padding:6px 12px;border-radius:8px;border:1px solid #D6E4EE;background:#fff;cursor:pointer} .toolbar .go{background:#1B7F5A;color:#fff;border-color:#1B7F5A}
      @media print{.toolbar{display:none} body{padding:0}}
    </style></head><body>
      <div class="toolbar"><button class="go" onclick="print()">Guardar como PDF o imprimir</button><button id="csv">Descargar tabla (CSV)</button><span style="flex:1"></span><button onclick="close()">Cerrar</button></div>
      <header><div><div class="brand">${LOGO}<span>DengueReady</span></div><h1>${esc(spec.title)}</h1><div>${esc(spec.place || "")}</div></div>
        <div class="meta">Periodo: <b>${Name(current)}</b><br>${esc(label(current))}${k === "fc" ? `<br><span class="badge ${h.status === "disponible" ? "" : "warn"}">${esc(h.status)}</span>` : ""}<br>Generado: ${stamp}</div></header>
      <h2>Resumen ejecutivo</h2><ul>${spec.summary.map(l => `<li>${esc(l)}</li>`).join("")}</ul>
      <div class="kpis">${kpi(number(spec.value), k === "fc" ? "casos esperados" : "casos observados")}${kpi(r ? `${number(r[0])} a ${number(r[1])}` : "–", "rango del 80 %")}${kpi(incidence == null ? "sin dato" : incidence.toLocaleString("es-CO", {maximumFractionDigits:1}), "casos por 100.000 hab. (población 2025)")}${kpi(spec.hospitalizations == null ? "sin dato" : number(spec.hospitalizations), k === "fc" ? "hospitalizaciones estimadas" : "hospitalizaciones")}</div>
      <p class="note">${esc(note(current))}</p>
      ${spec.chartHtml || ""}
      ${(spec.tables || []).map(table).join("")}
      ${(spec.sections || []).map(s => `<h2>${esc(s.title)}</h2><ul>${s.lines.map(l => `<li>${esc(l)}</li>`).join("")}</ul>`).join("")}
      <h2>Metodología</h2><ul>${METHOD_LINES.map(l => `<li>${esc(l)}</li>`).join("")}</ul>
      <h2>Limitaciones</h2><ul>${LIMITS.map(l => `<li>${esc(l)}</li>`).join("")}</ul>
      <h2>Fuentes</h2><ul>${SOURCES.map(l => `<li>${esc(l)}</li>`).join("")}</ul>
    </body></html>`;
    const w = window.open("", "_blank");
    if (!w){ download(`${file}.html`, html, "text/html"); return; }
    w.document.write(html);
    w.document.close();
    const first = (spec.tables || [])[0];
    w.document.getElementById("csv").onclick = () => first
      ? download(`${file}.csv`, csv(first.rows, first.header), "text/csv;charset=utf-8")
      : w.alert("Este reporte no tiene tabla para exportar.");
  }
  const LOGO = '<svg viewBox="0 0 64 60" aria-hidden="true"><path d="M18 26V50A14 5.5 0 0 0 46 50V26z" fill="#1F6FE0"/><ellipse cx="32" cy="26" rx="14" ry="5.5" fill="#4B92F5"/><path d="M29 32h6v6h6v6h-6v6h-6v-6h-6v-6h6z" fill="#fff"/><path d="M14 18Q32 6 50 18" fill="none" stroke="#1B7F5A" stroke-width="3.5" stroke-linecap="round"/><path d="M7 11Q32-6 57 11" fill="none" stroke="#4CB88A" stroke-width="3.5" stroke-linecap="round"/></svg>';
  const CHART_CSS = ".ts svg{width:100%;height:auto}.ln{fill:none;stroke-width:2.2;stroke-linejoin:round}.ln.obs{stroke:#0B5CAD}.ln.fc{stroke:#B4400F;stroke-dasharray:6 4}.band{fill:#B4400F;opacity:.14}.gr{stroke:#D6E4EE}.ax{font-size:10px;fill:#52677A}.sel{stroke:#102A43;stroke-dasharray:2 3}.dot{fill:#102A43}.fcdot{fill:#B4400F}.tslegend{display:flex;gap:14px;flex-wrap:wrap}.tslegend i{display:inline-block;width:18px;height:0;border-top:3px solid;margin-right:5px;vertical-align:3px}.k.obs{border-color:#0B5CAD}.k.fc{border-color:#B4400F;border-top-style:dashed}.k.band{border-top:10px solid rgba(180,64,15,.32);vertical-align:-1px}.k.sel{border-color:#102A43;border-top-style:dotted}";
  const METHOD_LINES = [
    "Meses observados 2016-2025: casos reales por municipio y mes de inicio de síntomas (microdatos SIVIGILA, eventos 210 y 220).",
    "2026: cifras de los boletines epidemiológicos semanales del INS por departamento y distrito (casos notificados entre cortes de fin de mes, ajustados a los días del mes).",
    "Pronóstico por departamento y distrito: para cada horizonte se eligió, con la evaluación 2024-2025, el mejor entre regresión de Poisson, LightGBM, su ensamble (con y sin clima rezagado) y Chronos-2. Cada municipio recibe su parte de 2023-2025.",
    "Cada horizonte se evaluó por separado frente a las líneas base (persistencia, promedios y referencias estacionales), con validación cronológica: nunca se usa información posterior a la fecha del pronóstico.",
    "Pacientes por hospital: casos esperados de cada municipio × la parte de sus pacientes hospitalizados que atendió cada sede en 2023-2025 (o, con pocos datos, por distancia y camas). Los pesos suman 1: no se duplican pacientes.",
    "Hospitalizaciones estimadas: casos esperados × la tasa de hospitalización del municipio en 2023-2025. Es una estimación, no una predicción clínica.",
  ];
  const LIMITS = [
    "El pronóstico por municipio reparte la cifra departamental según la historia: en 2025 ese reparto erró un 51 % (WAPE) aun conociendo el total real.",
    "Los boletines cuentan notificaciones y los microdatos inicios de síntomas: el pronóstico mezcla ambas fuentes.",
    "Los meses marcados \"con advertencia\" tienen un error histórico mayor al 50 % o no superan a la referencia más simple: sirven para el orden de magnitud.",
    "Las cifras por hospital son de la institución que notificó el caso; puede haber remisiones. Las camas son las instaladas en REPS, no las disponibles.",
    "No hay datos de 2026 por municipio ni por hospital.",
  ];
  const SOURCES = [
    "Instituto Nacional de Salud: microdatos SIVIGILA 2016-2025 y Boletín Epidemiológico Semanal 2026.",
    "DANE: DIVIPOLA, Marco Geoestadístico Nacional 2025 y proyecciones de población.",
    "Ministerio de Salud: REPS (sedes con camas, corte 2023) vía SISPRO; ubicaciones corregidas con OpenStreetMap (© colaboradores de OpenStreetMap, ODbL).",
    "Open-Meteo: clima histórico de 106 municipios prioritarios.",
  ];
  return {get, set, onChange, kind, info, label, modelName, modelShort, note, name, Name, short, muni, dept, nation, hospital,
          hospitalizationRate, population, range, number, pct, selector, chart, report, CHART_CSS, F};
})();
