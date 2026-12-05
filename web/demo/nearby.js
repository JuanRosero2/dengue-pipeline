"use strict";
/* Other clinics a hospital with no room left could send a dengue patient to.
   Distances are straight lines, not travel by road, and say nothing about free beds. */
const Nearby = (() => {
  const RADII = [10, 20, 30], RADIUS = 20, MAX = 5, MAX_ESTIMATED = 3;
  /* haversine, with [lon, lat] points */
  function km(a, b){
    const rad = x => x * Math.PI / 180;
    const h = Math.sin(rad(b[1] - a[1]) / 2) ** 2 +
      Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(rad(b[0] - a[0]) / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  }
  /* near: up to MAX sites with registered dengue patients inside the radius, closest first;
     when none is inside, only the closest one (fallback). estimated: sites without any
     registered dengue patient (registered === false) that are inside the radius, or closer
     than the fallback. sameTown: sites of the same municipality whose distance cannot be
     measured, because one of the two has no exact location. unused sites are never listed. */
  function find(origin, sites, radius = RADIUS){
    const measured = [], sameTown = [];
    for (const site of sites){
      if (site.id === origin.id || site.unused || !site.p) continue;
      const approx = Boolean(origin.approx || site.approx);
      if (approx && site.town === origin.town) sameTown.push(site);
      else measured.push({site, km:km(origin.p, site.p), approx});
    }
    measured.sort((a, b) => a.km - b.km || (b.site.beds || 0) - (a.site.beds || 0));
    sameTown.sort((a, b) => (a.registered === false) - (b.registered === false) || (b.beds || 0) - (a.beds || 0));
    const proven = measured.filter(x => x.site.registered !== false);
    const inside = proven.filter(x => x.km <= radius);
    const near = inside.length ? inside.slice(0, MAX) : proven.slice(0, 1);
    const reach = inside.length || !near.length ? radius : Math.max(radius, near[0].km);
    const estimated = measured.filter(x => x.site.registered === false && x.km <= reach).slice(0, MAX_ESTIMATED);
    return {radius, near, estimated, sameTown:sameTown.slice(0, MAX), fallback:!inside.length && near.length > 0, total:inside.length};
  }
  const text = x => `${x.approx ? "≈ " : ""}${x.km.toLocaleString("es-CO", {maximumFractionDigits:x.km < 10 ? 1 : 0})} km`;
  return {RADII, RADIUS, MAX, km, find, text};
})();
if (typeof module !== "undefined") module.exports = Nearby;
