"use strict";
/* Report assistant: the person picks sections and the text is built from the precomputed
   figures in data.js. Charts and the PDF live in charts.js. */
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

  /* current-year bulletin: district if the town is one, otherwise its whole department */
  function situation(town){
    const b = window.BULLETIN;
    if (!b) return null;
    if (!town) return {...b.country, level:"country", b};
    if (b.districts[town]) return {...b.districts[town], level:"district", b};
    const dept = b.departments[town.slice(0, 2)];
    return dept ? {...dept, level:"department", b} : null;
  }
  const signed = v => v == null ? "sin dato" : (v > 0 ? "+" : "") + v.toLocaleString("es-CO");

  /* What exists about a site for the selected month. Every view of a site reads this, so all of
     them follow the date. Hospitalizations and their origin: 2016-2025. Notified cases and their
     profile (ages, sex, laboratory): only the last year of microdata. */
  function site(h, ym = Period.get()){
    const kind = Period.kind(ym), y = ym.slice(0, 4), last = year();
    const history = window.HOSPITAL_HISTORY?.[h.id] || {};
    const monthsOf = a => Array.from({length:12}, (_, i) => `${a}-${String(i + 1).padStart(2, "0")}`);
    const profileNote = `Sexo, edad, laboratorio y casos notificados por sede solo existen para ${last}`;
    const base = {kind, ym, year:y, when:Period.name(ym), history:history[y] || null, month:history[ym] || null};
    if (kind === "fc"){
      const months = Period.F.forecastMonths;
      const origins = [];
      for (const [code, s] of Object.entries(window.CATCHMENT?.split || {})){
        const w = s.w.find(([id]) => id === h.id)?.[1], v = w ? Period.muni(code, ym) : null;
        if (v != null) origins.push([code, v * w]);
      }
      return {...base, mode:"fc", months, values:months.map(m => Period.hospital(h, m)),
        monthlyTitle:`Casos esperados por mes (pronóstico, ${Period.short(months[0])} a ${Period.short(months[months.length - 1])})`,
        origins:origins.sort((a, b) => b[1] - a[1]).slice(0, 5), originsTitle:`Casos esperados por municipio de origen, ${Period.name(ym)}`,
        profile:last, profileNote:`${profileNote}: se muestran como referencia, no son de ${Period.name(ym)}.`};
    }
    if (kind === "obs" && y === last && h.monthly){
      return {...base, mode:"cases", months:monthsOf(y), values:h.monthly, monthlyTitle:`Casos notificados por mes, ${y}`,
        origins:h.origins, originsTitle:`De dónde vienen sus casos notificados en ${y}`, profile:last, profileNote:""};
    }
    if (kind === "obs"){
      const months = monthsOf(y);
      return {...base, mode:"hosp", months, values:months.map(m => history[m]?.[0] || null),
        monthlyTitle:`Hospitalizados con dengue por mes, ${y}`,
        origins:window.HOSPITAL_ORIGINS?.[h.id]?.[y] || [], originsTitle:`De dónde venían sus hospitalizados en ${y}`,
        profile:null, profileNote:`${profileNote}: no hay detalle de ${y}.`};
    }
    return {...base, mode:"none", months:[], values:[], monthlyTitle:"Casos por mes", origins:[], originsTitle:"De dónde vienen",
      profile:null, profileNote:`En ${Period.name(ym)} no hay datos por hospital: los boletines de 2026 solo llegan hasta departamento.`};
  }
  const count = v => v == null ? "sin dato" : num(v);

  const SECTIONS = {
    load: ["Carga del periodo", h => { const s = site(h); return [
      s.mode === "fc" ? `Casos esperados en ${s.when}: ${count(Period.hospital(h, s.ym))}.` :
      s.mode === "cases" ? `Casos de dengue notificados en ${s.when}: ${count(h.monthly[+s.ym.slice(5) - 1])}; en todo ${s.year}: ${num(h.cases)}.` :
      s.mode === "hosp" ? `Hospitalizados con dengue en ${s.when}: ${s.month ? num(s.month[0]) : "sin registros"}; en todo ${s.year}: ${s.history ? num(s.history[0]) : "sin registros"}.` :
      s.profileNote,
      `Camas instaladas según REPS (2023): ${h.beds}. No indica camas libres.`,
      ...(s.year >= "2026" && situation(h.town) ? [(b => `En ${b.b.year}, ${b.level === "district" ? "el distrito" : "su departamento"} lleva ${b.cases.toLocaleString("es-CO")} casos (boletín INS, semana ${b.b.week}; preliminar, no es del hospital).`)(situation(h.town))] : [])]; }],
    severity: ["Gravedad", h => { const s = site(h); return s.profile ? [
      ...(s.profileNote ? [s.profileNote] : []),
      `Casos hospitalizados en ${s.profile}: ${pct(h.admitted)}.`,
      `Casos de dengue grave en ${s.profile}: ${pct(h.severe)}.`,
      `Confirmados por laboratorio en ${s.profile}: ${pct(h.lab)}.`,
      `Días entre inicio de síntomas y notificación en ${s.profile} (mediana): ${h.delay == null ? "sin dato (pocos casos)" : h.delay}.`] :
      [...(s.mode === "hosp" && s.history ? [`Hospitalizados con dengue grave en ${s.year}: ${num(s.history[1])} de ${num(s.history[0])}.`] : []), s.profileNote]; }],
    people: ["Pacientes por edad y sexo", h => { const s = site(h); return !s.profile ? [s.profileNote] : [
      ...(s.profileNote ? [s.profileNote] : []),
      ...(h.ages ? [...h.ages.map((v, i) => `${AGES[i]} (${s.profile}): ${num(v)}.`), `Mujeres (${s.profile}): ${pct(h.female)}.`] : ["Sin detalle: pocos casos."])]; }],
    origin: ["De dónde vienen", (h, name) => { const s = site(h);
      return s.origins.length ? [`${s.originsTitle}:`, ...s.origins.map(([code, v]) => `${name(code)}: ${num(v)}.`)] : [s.mode === "none" ? s.profileNote : `Sin registros de origen para ${s.year}.`]; }],
    outlook: ["Pronóstico", h => {
      const s = site(h), all = Period.F.forecastMonths;
      if (s.mode !== "fc") return [`${Period.Name(s.ym)} es un periodo pasado: no se incluye pronóstico.`];
      return all.slice(all.indexOf(s.ym), all.indexOf(s.ym) + 3).map(ym => {
        const v = Period.hospital(h, ym), r = Period.range(v, ym), info = Period.info(ym);
        return `${Period.Name(ym)} (${info.status}): ${num(v)} casos esperados${r ? `, entre ${num(r[0])} y ${num(r[1])}` : ""}.`;
      });
    }],
    news: ["Noticias recientes", h => {
      const {items, scope} = newsFor(h.town), weather = climateFor(h.town);
      if (!items.length && !weather.length) return ["No se encontraron titulares recientes."];
      const line = n => `${day(n.d)}, ${n.o}: ${n.t}`;
      return [`Titulares descargados el ${day(NEWS.updated)}. No cambian el pronóstico; verifique cada fuente.`,
        ...(items.length ? [`Dengue en ${scope === "town" ? "su municipio" : "su departamento"}:`, ...items.slice(0, 3).map(line)] : []),
        ...(weather.length ? ["Clima que puede influir en el dengue (departamento o país):", ...weather.map(line)] : [])];
    }],
    trust: ["Qué tan confiable es", () => {
      const ym = Period.get(), all = Period.F.forecastMonths;
      if (Period.kind(ym) !== "fc") return [`${Period.Name(ym)} son datos observados: no llevan error de pronóstico.`];
      return all.slice(all.indexOf(ym), all.indexOf(ym) + 3).map(m => {
        const i = Period.info(m);
        return `${Period.Name(m)} (a ${i.h} ${i.h === 1 ? "mes" : "meses"}): error histórico de ${pct(i.wape_a)} en 2024-2025 y ${pct(i.wape_b)} en 2026; ${i.status}.`;
      });
    }]
  };
  const NOTE = () => `Fuente: SIVIGILA (INS) hasta ${monthName(DATA.dataUntil)} y boletines del INS hasta ${monthName(Period.F.observedUntil)}. Las cifras corresponden a la institución que notificó cada caso, no necesariamente donde se atendió. ` +
    "Los pronósticos son estimaciones y no reemplazan el criterio del equipo de salud.";

  function build(h, chosen, name){
    const parts = [`REPORTE DE DENGUE\n${h.n}\n${name(h.town)}\nPeriodo: ${Period.name(Period.get())}`];
    for (const key of chosen) parts.push(`${SECTIONS[key][0].toUpperCase()}\n` + SECTIONS[key][1](h, name).map(l => "- " + l).join("\n"));
    parts.push(NOTE());
    return parts.join("\n\n");
  }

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

  let current = 0;
  function open(h, name){
    const box = document.getElementById("report"), find = q => box.querySelector(q);
    const text = find("pre"), status = find(".status"), generate = find("[data-generate]"), request = find("[data-request]");
    const sections = menu(find("[data-sections]"), "Texto del reporte", SECTIONS, ["load","severity","outlook","news"]);
    const data = menu(find("[data-data]"), "Datos para las gráficas",
      Object.fromEntries(Object.entries(Charts.DATASETS).map(([k, v]) => [k, [v.name]])), ["forecast","sex","ages"]);
    const opened = ++current;
    let specs = [], figures = [];
    const refresh = () => {
      sections.count();
      data.count();
      text.textContent = build(h, sections.chosen(), name);
    };
    const paint = () => {
      figures = specs.map(spec => Charts.draw(spec, h, name));
      find(".charts").innerHTML = figures.map((f, i) =>
        `<figure><figcaption>${f.title}<button class="btn" data-remove="${i}" aria-label="Quitar gráfica">✕</button></figcaption>${f.svg}</figure>`).join("");
    };
    find(".charts").onclick = e => {
      const index = e.target.dataset.remove;
      if (index === undefined) return;
      specs.splice(+index, 1);
      paint();
    };
    request.value = "";
    generate.disabled = false;
    status.textContent = "Elija los datos, escriba qué quiere ver y pulse Generar gráficas." +
      (Charts.online ? " Su frase se envía a Gemini (Google): no escriba datos personales." : "");
    generate.onclick = async () => {
      const keys = data.chosen();
      if (!keys.length){ status.textContent = "Marque al menos un dato para las gráficas."; return; }
      find("[data-data]").open = false;
      generate.disabled = true;
      status.textContent = "La IA está armando las gráficas…";
      let next, message;
      try {
        const answer = await Charts.plan(keys, request.value.trim());
        next = answer.charts;
        message = `Gráficas elegidas por ${answer.by}. Solo usa los datos marcados; las cifras las dibuja el programa.`;
      } catch {
        next = Charts.defaults(keys);
        message = `La IA no está disponible (${Charts.online ? "ni Gemini ni " : "requiere "}Ollama con ${Charts.model}). Se dibujaron las gráficas estándar de los datos marcados.`;
      }
      if (opened !== current) return;
      specs = next;
      paint();
      status.textContent = message;
      generate.disabled = false;
    };
    request.onkeydown = e => { if (e.key === "Enter"){ e.preventDefault(); generate.click(); } };
    find(".options").onchange = e => { if (e.target.type === "checkbox") refresh(); };
    specs = [];
    paint();
    refresh();
    const copy = find("[data-copy]"), download = find("[data-pdf]");
    copy.textContent = "Copiar texto";
    copy.onclick = () => navigator.clipboard?.writeText(text.textContent)
      .then(() => { copy.textContent = "Copiado"; }, () => { copy.textContent = "No se pudo copiar"; });
    download.disabled = false;
    download.onclick = async () => {
      download.disabled = true;
      try {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(await Charts.pdf(text.textContent, figures));
        link.download = `reporte-dengue-${h.id}.pdf`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 10000);
        status.textContent = `PDF descargado: ${link.download}`;
      } catch {
        status.textContent = "No se pudo crear el PDF. Use Imprimir.";
      }
      download.disabled = false;
    };
    find("[data-print]").onclick = () => print();
    find("[data-close]").onclick = () => box.close();
    /* a click on the dark area around the report closes it too. The press must also start
       outside, so selecting text and releasing there does not close it */
    const outside = e => {
      const r = box.getBoundingClientRect();
      return e.target === box && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
    };
    let pressedOutside = false;
    box.onpointerdown = e => { pressedOutside = outside(e); };
    box.onclick = e => { if (pressedOutside && outside(e)) box.close(); };
    box.showModal();
  }
  return {open, build, site, bounds80, range, monthName, num, pct, newsFor, climateFor, situation, signed, day, AGES, TREND};
})();
