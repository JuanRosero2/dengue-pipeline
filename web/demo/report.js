"use strict";
/* Report assistant: the person picks sections and the text is built from the precomputed
   figures in data.js. No figure is calculated or invented while writing, and nothing
   leaves the browser. */
const Report = (() => {
  const MONTH_NAMES = ["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"];
  const monthName = ym => `${MONTH_NAMES[+ym.slice(5) - 1]} ${ym.slice(0, 4)}`;
  const num = v => v < 0 || (v > 0 && v < 5) ? "menos de 5" : Math.round(v).toLocaleString("es-CO");
  const pct = v => v == null ? "sin dato (pocos casos)" : `${Math.round(v * 100)} %`;
  const AGES = ["menores de 5 años","5 a 14 años","15 a 44 años","45 a 64 años","65 años o más"];
  const TREND = {sube:["▲","Sube"], estable:["●","Estable"], baja:["▼","Baja"], pocos:["–","Pocos casos"]};
  /* 80 % range from past errors; horizon is 0 (one month) or 1 (two months) */
  function range(v, horizon){
    const q = DATA.quality[horizon + 1];
    const at = e => Math.max(0, Math.expm1(Math.log1p(v) + e));
    return `entre ${num(at(q.low))} y ${num(at(q.high))}`;
  }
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

  function open(h, name){
    const box = document.getElementById("report");
    const text = box.querySelector("pre"), options = box.querySelector(".options");
    options.innerHTML = Object.entries(SECTIONS).map(([key, [title]]) =>
      `<label><input type="checkbox" value="${key}" ${["load","severity","outlook"].includes(key) ? "checked" : ""}> ${title}</label>`).join("");
    const refresh = () => { text.textContent = build(h, [...options.querySelectorAll("input:checked")].map(i => i.value), name); };
    options.onchange = refresh;
    refresh();
    box.querySelector("[data-copy]").onclick = e => navigator.clipboard?.writeText(text.textContent)
      .then(() => { e.target.textContent = "Copiado"; }, () => { e.target.textContent = "No se pudo copiar"; });
    box.querySelector("[data-copy]").textContent = "Copiar texto";
    box.querySelector("[data-print]").onclick = () => print();
    box.querySelector("[data-close]").onclick = () => box.close();
    box.showModal();
  }
  return {open, build, range, monthName, num, pct, AGES, TREND};
})();
