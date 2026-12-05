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
  /* only the month name: the kind of figure (observed, forecast) is shown next to the selector */
  const monthOptions = y => NAMES.map((n, i) => {
    const ym = `${y}-${String(i + 1).padStart(2, "0")}`;
    return kind(ym) === "none" ? "" : `<option value="${ym}">${n.replace(/^./, c => c.toUpperCase())}</option>`;
  }).join("");
  const years = () => [...new Set(F.timeline.filter(m => kind(m) !== "none").map(m => m.slice(0, 4)))];
  /* a separate year + month pair (report section) that does not move the page's period */
  function picker(yearBox, monthBox, start = current){
    let value = start;
    yearBox.innerHTML = years().map(y => `<option value="${y}">${y}</option>`).join("");
    const show = () => { yearBox.value = value.slice(0, 4); monthBox.innerHTML = monthOptions(yearBox.value); monthBox.value = value; };
    yearBox.onchange = () => {
      const options = F.timeline.filter(m => m.startsWith(yearBox.value) && kind(m) !== "none"), same = `${yearBox.value}${value.slice(4)}`;
      value = options.includes(same) ? same : options[0];
      show();
    };
    monthBox.onchange = () => { value = monthBox.value; };
    show();
    return {get:() => value, set:ym => { if (kind(ym) !== "none"){ value = ym; show(); } }};
  }
  function selector(yearBox, monthBox, chip, statusLine){
    yearBox.innerHTML = years().map(y => `<option value="${y}">${y}</option>`).join("");
    const fill = () => {
      const y = yearBox.value;
      monthBox.innerHTML = monthOptions(y);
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
  function chart(getter, {title, months = 48, wide = false, at = current} = {}){
    const end = F.timeline.length - 1;
    let start = Math.max(0, end - months - F.forecastMonths.length), stop = F.timeline.length;
    /* a date older than the usual window moves it, so the selected month is always drawn */
    const chosen = ti(at);
    if (chosen >= 0 && chosen < start){ start = Math.max(0, chosen - months / 2); stop = start + months; }
    const pts = F.timeline.slice(start, stop).map(ym => ({ym, k:kind(ym), v:getter(ym)}));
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
    const xt = pts.map((p, i) => p.ym.endsWith("-01") || i === pts.length - 1 ? `<text class="ax" x="${x(i)}" y="${H - B + 16}" text-anchor="${i === pts.length - 1 ? "end" : "middle"}">${short(p.ym)}</text>` : "").join("");
    const sel = pts.findIndex(p => p.ym === at);
    const marker = sel >= 0 ? `<line class="sel" x1="${x(sel)}" x2="${x(sel)}" y1="${T}" y2="${H - B}"/>${pts[sel].v != null ? `<circle class="dot" cx="${x(sel)}" cy="${vy(pts[sel].v)}" r="4.5"/>` : ""}` : "";
    const dots = fcPts.map(([p, i]) => `<circle class="fcdot" cx="${x(i)}" cy="${vy(p.v)}" r="3"><title>${Name(p.ym)}: ${number(p.v)} (pronóstico)</title></circle>`).join("");
    const gap = pts.some(p => p.k === "obs26" && p.v == null) ? `<text class="ax" x="${x(pts.findIndex(p => p.k === "obs26")) + 4}" y="${T + 12}">2026: sin dato municipal</text>` : "";
    return `<figure class="ts"><figcaption>${esc(title || "Casos por mes")}</figcaption>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title || "Casos por mes")}: observados y pronóstico">${grid}${band}${obsLine}${fcD ? `<path class="ln fc" d="${fcD}"/>` : ""}${dots}${marker}${gap}${xt}</svg>
      <div class="tslegend small muted"><span><i class="k obs"></i>Observado</span><span><i class="k fc"></i>Pronóstico</span><span><i class="k band"></i>Rango del 80 %</span><span><i class="k sel"></i>${Name(at)}</span></div></figure>`;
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
  /* spec: {ym, level, title, place, value, population, hospitalizations, chartHtml, extras[{title, svg}],
            summary[], tables:[{title, header[], rows[][], note}], sections:[{title, lines[]}]}
     A formal technical document: letterhead, identification table, numbered sections,
     signature block and page footer. Printed or saved as PDF from the browser. */
  function report(spec){
    const ym = spec.ym || current;
    const file = `DengueMonitor_${slug(spec.fileName || spec.title)}_${ym}`;
    const k = kind(ym), r = k === "fc" ? range(spec.value, ym) : null, h = info(ym);
    const incidence = spec.value != null && spec.value >= 0 && spec.population ? spec.value * 1e5 / spec.population : null;
    const now = new Date();
    const stamp = `${now.toLocaleDateString("es-CO", {day:"numeric", month:"long", year:"numeric"})}, ${now.toLocaleTimeString("es-CO", {hour:"2-digit", minute:"2-digit"})}`;
    const code = `DM-${slug(spec.level || "GEN").toUpperCase().slice(0, 4)}-${slug(spec.fileName || spec.title).toUpperCase().slice(0, 14)}-${ym.replace("-", "")}`;
    const status = k === "fc" ? `${h.status === "disponible" ? "Pronóstico confiable" : "Pronóstico con advertencia"} (a ${h.h} ${h.h === 1 ? "mes" : "meses"})` : label(ym);
    let n = 0;
    const section = (t, body) => `<section><h2><span>${++n}.</span> ${esc(t)}</h2>${body}</section>`;
    const list = lines => `<ul>${lines.map(l => `<li>${esc(l)}</li>`).join("")}</ul>`;
    const table = t => `<h3>${esc(t.title)}</h3><table class="data"><thead><tr>${t.header.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${t.rows.map(row => `<tr>${row.map(c => `<td>${c == null ? "sin dato" : esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>${t.note ? `<p class="note">${esc(t.note)}</p>` : ""}`;
    const ident = [
      ["Territorio", spec.title.replace(/^Reporte [^:]*: ?/, "") || "Colombia"], ["Nivel del reporte", spec.level || ""],
      ["Ubicación", spec.place || "Colombia"], ["Periodo analizado", Name(ym)],
      ["Tipo de dato", label(ym)], ["Estado", status],
      ["Población (DANE 2025)", spec.population ? spec.population.toLocaleString("es-CO") + " hab." : "no aplica"], ["Fecha de emisión", stamp]];
    const indicators = [
      [k === "fc" ? "Casos esperados" : "Casos observados", number(spec.value), k === "fc" ? "Cifra central del pronóstico." : "Casos notificados en el periodo."],
      ["Rango del 80 %", r ? `${number(r[0])} a ${number(r[1])}` : "no aplica", r ? "Intervalo construido con los errores históricos del modelo." : "Solo para meses pronosticados."],
      ["Incidencia por 100.000 hab.", incidence == null ? "sin dato" : incidence.toLocaleString("es-CO", {maximumFractionDigits:1}), "Sobre la proyección de población DANE 2025."],
      [k === "fc" ? "Hospitalizaciones estimadas" : "Hospitalizaciones", spec.hospitalizations == null ? "sin dato" : number(spec.hospitalizations), "Casos × tasa de hospitalización 2023-2025."]];
    const figures = (spec.extras || []).map(f => `<figure class="extra"><figcaption>${esc(f.title)}</figcaption>${f.svg}</figure>`).join("");
    const html = `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>${file}</title><style>
      @page{size:A4;margin:18mm 16mm 20mm;
        @bottom-left{content:"DengueMonitor · ${code} · Documento de apoyo a la decisión";font:7.5pt Arial,sans-serif;color:#5B6B7C}
        @bottom-right{content:"Página " counter(page) " de " counter(pages);font:7.5pt Arial,sans-serif;color:#5B6B7C}}
      *{box-sizing:border-box} body{font:10pt/1.5 Arial,"Helvetica Neue",sans-serif;color:#1B2733;margin:0 auto;max-width:800px;padding:20px 22px;background:#fff}
      .letterhead{display:grid;grid-template-columns:1fr auto;gap:16px;align-items:center;padding-bottom:10px;border-bottom:2.5px solid #022143}
      .brand{display:flex;flex-direction:column;gap:4px} .brand img{height:54px;width:auto;align-self:flex-start}
      .brand small{display:block;font-size:8.5pt;color:#5B6B7C;letter-spacing:.4px;text-transform:uppercase}
      .docbox{border:1px solid #022143;font-size:8pt;min-width:210px} .docbox div{display:flex;justify-content:space-between;gap:10px;padding:3px 8px;border-top:1px solid #C9D3DE} .docbox div:first-child{border-top:0;background:#022143;color:#fff;font-weight:700;justify-content:center;letter-spacing:.6px}
      .rule{height:3px;border-bottom:1px solid #045351;margin-bottom:14px}
      .title{text-align:center;margin:12px 0 14px} .title h1{font-size:14pt;letter-spacing:.8px;text-transform:uppercase;color:#022143;margin:0} .title p{margin:3px 0 0;font-size:10.5pt;color:#33475B}
      table{width:100%;border-collapse:collapse} .ident td{border:1px solid #C9D3DE;padding:4px 8px;font-size:9pt;vertical-align:top} .ident td:nth-child(odd){background:#EEF2F6;font-weight:700;color:#022143;width:20%}
      h2{font-size:11pt;text-transform:uppercase;letter-spacing:.5px;color:#022143;border-bottom:1px solid #C9D3DE;padding-bottom:3px;margin:20px 0 8px;break-after:avoid} h2 span{color:#045351}
      h3{font-size:10pt;color:#1B2733;margin:12px 0 5px;break-after:avoid}
      .data{font-size:8.8pt;break-inside:auto} .data th{background:#022143;color:#fff;text-align:left;padding:4px 6px;font-weight:600} .data td{border-bottom:1px solid #DCE3EA;padding:3px 6px} .data tr:nth-child(even) td{background:#F6F8FA} tr{break-inside:avoid}
      .ind td{border:1px solid #C9D3DE;padding:5px 8px;font-size:9pt} .ind td:nth-child(2){font-size:12pt;font-weight:700;color:#022143;white-space:nowrap;width:22%} .ind td:first-child{font-weight:700;width:28%} .ind td:last-child{color:#5B6B7C;font-size:8.5pt}
      ul{margin:4px 0 0 18px;padding:0} li{margin:2px 0} .note{font-size:8.3pt;color:#5B6B7C;margin:4px 0}
      .notice{border-left:4px solid #045351;background:#F1F8F4;padding:7px 10px;font-size:8.5pt;margin:10px 0}
      figure{margin:8px 0;break-inside:avoid;border:1px solid #DCE3EA;padding:8px} figcaption{font-weight:700;font-size:9pt;color:#022143;margin-bottom:4px} figure svg{width:100%;height:auto}
      ${CHART_CSS}
      .sign{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:26px;break-inside:avoid} .sign div{border-top:1px solid #1B2733;padding-top:4px;font-size:8.5pt;color:#33475B} .sign b{display:block;color:#1B2733}
      .toolbar{position:sticky;top:0;background:#fff;padding:8px 0;display:flex;gap:8px;border-bottom:1px solid #C9D3DE;margin-bottom:14px;z-index:2}
      .toolbar button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid #C9D3DE;background:#fff;cursor:pointer} .toolbar .go{background:#022143;color:#fff;border-color:#022143}
      @media print{.toolbar{display:none} body{padding:0;max-width:none}}
    </style></head><body>
      <div class="toolbar"><button class="go" id="pdf" hidden>Descargar PDF</button><button onclick="print()">Imprimir</button><button id="csv" hidden>Descargar tabla (CSV)</button><span style="flex:1"></span><button id="back" hidden>Volver</button></div>
      <div class="letterhead">
        <div class="brand"><img src="${LOGO}" alt="DengueMonitor"><small>Sistema de anticipación de casos de dengue · Colombia</small></div>
        <div class="docbox"><div>INFORME TÉCNICO EPIDEMIOLÓGICO</div><div><span>Código</span><b>${code}</b></div><div><span>Versión</span><b>1.0</b></div><div><span>Emisión</span><b>${now.toLocaleDateString("es-CO")}</b></div></div>
      </div>
      <div class="rule"></div>
      <div class="title"><h1>Informe de situación y pronóstico de dengue</h1><p>${esc(spec.title)}${spec.place ? ` · ${esc(spec.place)}` : ""}</p></div>
      <table class="ident"><tbody>${[0, 2, 4, 6].map(i => `<tr><td>${esc(ident[i][0])}</td><td>${esc(ident[i][1])}</td><td>${esc(ident[i + 1][0])}</td><td>${esc(ident[i + 1][1])}</td></tr>`).join("")}</tbody></table>
      ${section("Resumen ejecutivo", list(spec.summary))}
      ${section("Indicadores clave", `<table class="ind"><tbody>${indicators.map(([a, b, c]) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td><td>${esc(c)}</td></tr>`).join("")}</tbody></table><p class="note">${esc(note(ym))}</p>`)}
      ${spec.chartHtml ? section("Evolución mensual", spec.chartHtml) : ""}
      ${(spec.tables || []).length ? section("Detalle territorial e institucional", spec.tables.map(table).join("")) : ""}
      ${figures ? section("Gráficas complementarias", figures) : ""}
      ${(spec.sections || []).map(s => section(s.title, list(s.lines))).join("")}
      ${section("Metodología", list(METHOD_LINES))}
      ${section("Limitaciones", list(LIMITS))}
      ${section("Fuentes", list(SOURCES))}
      <div class="notice"><b>Uso del documento.</b> Informe de apoyo a la toma de decisiones en salud pública, generado automáticamente a partir de datos agregados y anonimizados. No contiene datos personales ni historias clínicas, y no reemplaza el criterio clínico ni epidemiológico del equipo de salud.</div>
      <div class="sign"><div><b>Elaborado por</b>DengueMonitor (generación automática)</div><div><b>Revisado por</b>Nombre y cargo</div><div><b>Aprobado por</b>Nombre, cargo y firma</div></div>
    </body></html>`;
    const w = window.open("", "_blank");
    if (!w){ download(`${file}.html`, html, "text/html"); return false; }
    w.document.write(html);
    w.document.close();
    const first = (spec.tables || [])[0];
    /* these buttons need this page, so they stay hidden in a downloaded copy of the report */
    const button = id => { const b = w.document.getElementById(id); b.hidden = false; return b; };
    const pdfButton = button("pdf");
    pdfButton.onclick = async () => {
      pdfButton.disabled = true;
      pdfButton.textContent = "Creando PDF…";
      try {
        const a = w.document.createElement("a");
        a.href = URL.createObjectURL(await Charts.documentPdf(w.document, code, CHART_CSS));
        a.download = `${file}.pdf`;
        w.document.body.append(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 10000);
        pdfButton.textContent = "Descargar PDF";
      } catch (error) {
        console.error(error);
        pdfButton.textContent = "No se pudo: use Imprimir";
      }
      pdfButton.disabled = false;
    };
    /* close() inside the page would call document.close(); this goes back to the map */
    button("back").onclick = () => { window.focus(); w.close(); };
    button("csv").onclick = () => first
      ? download(`${file}.csv`, csv(first.rows, first.header), "text/csv;charset=utf-8")
      : w.alert("Este reporte no tiene tabla para exportar.");
    return true;
  }
  /* DengueMonitor logo (logo.js, a data URL so it also shows in the new window and the PDF) */
  const LOGO = window.LOGO?.full || "";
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
          hospitalizationRate, population, range, number, pct, selector, picker, chart, report, CHART_CSS, LOGO, F};
})();
