"use strict";
/* 3D view of the current map level. Needs the global THREE (r128).
   Map3D.show({areas, hospitals, frame, link}) draws:
     areas:     {rings, p, height (0-5), color, label, priority, dy (label offset in px), tip, pick}
     hospitals: {p, size, reach, selected, tip, pick}
     frame:     [minLon, minLat, maxLon, maxLat]                                      */
const Map3D = (() => {
  let renderer, scene, camera, host, labelBox, onTip, ready = false;
  let items = [], names = [], span = 1, center = [0, 0];
  let angle = 0, tilt = 0.85, distance = 1.5;
  const ray = () => new THREE.Raycaster();

  function init(container, tooltip){
    if (typeof THREE === "undefined") return false;
    if (ready) return true;
    try { renderer = new THREE.WebGLRenderer({antialias:true, alpha:true, preserveDrawingBuffer:true}); }
    catch (error) { return false; }
    host = container; onTip = tooltip;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.domElement.style.cssText = "display:block;width:100%;height:100%;touch-action:pan-x pan-y;cursor:grab";
    labelBox = document.createElement("div");
    labelBox.style.cssText = "position:absolute;inset:0;overflow:hidden;pointer-events:none";
    host.append(renderer.domElement, labelBox);
    camera = new THREE.PerspectiveCamera(40, 1, 0.01, 50);
    bind(renderer.domElement);
    addEventListener("resize", render);
    ready = true;
    return true;
  }

  function bind(canvas){
    let start = null, moved = false;
    /* cooperative gestures (see index.html): one finger and the plain wheel scroll the page;
       mouse drag or two fingers turn the view, Ctrl/Cmd + wheel or a pinch zooms */
    canvas.addEventListener("pointerdown", e => {
      start = {x:e.clientX, y:e.clientY, angle, tilt, touch:e.pointerType === "touch"}; moved = false;
      if (!start.touch) canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener("pointermove", e => {
      if (start && !start.touch){
        const dx = e.clientX - start.x, dy = e.clientY - start.y;
        if (Math.hypot(dx, dy) > 5) moved = true;
        if (moved){ angle = start.angle - dx * 0.008; tilt = clampTilt(start.tilt - dy * 0.006); onTip(e, null); render(); return; }
      }
      const hit = find(e);
      canvas.style.cursor = hit ? "pointer" : "grab";
      onTip(e, hit ? hit.tip : null);
    });
    canvas.addEventListener("pointerup", e => { if (start && !moved){ const hit = find(e); if (hit) hit.pick(); } start = null; });
    canvas.addEventListener("pointerleave", e => onTip(e, null));
    canvas.addEventListener("pointercancel", () => { start = null; });
    canvas.addEventListener("wheel", e => {
      if (!(e.ctrlKey || e.metaKey)){ window.mapHint?.("wheel"); return; }
      e.preventDefault(); zoom(e.deltaY < 0 ? 0.85 : 1.18);
    }, {passive:false});
    let pair = null;
    const center = t => ({x:(t[0].clientX + t[1].clientX) / 2, y:(t[0].clientY + t[1].clientY) / 2});
    const gap = t => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY) || 1;
    canvas.addEventListener("touchstart", e => { if (e.touches.length >= 2){ e.preventDefault(); moved = true; pair = {c:center(e.touches), d:gap(e.touches)}; } }, {passive:false});
    canvas.addEventListener("touchmove", e => {
      if (e.touches.length < 2){ if (!pair) window.mapHint?.("touch"); return; }
      e.preventDefault();
      const c = center(e.touches), d = gap(e.touches);
      if (pair){
        angle -= (c.x - pair.c.x) * 0.008; tilt = clampTilt(tilt - (c.y - pair.c.y) * 0.006);
        zoom(pair.d / d);
        render();
      }
      pair = {c, d};
    }, {passive:false});
    canvas.addEventListener("touchend", e => { if (e.touches.length < 2) pair = null; });
  }
  const clampTilt = t => Math.min(1.45, Math.max(0.25, t));

  function find(e){
    const box = renderer.domElement.getBoundingClientRect();
    const point = new THREE.Vector2((e.clientX - box.left) / box.width * 2 - 1, -(e.clientY - box.top) / box.height * 2 + 1);
    const caster = ray();
    caster.setFromCamera(point, camera);
    const hit = caster.intersectObjects(items, true)[0];
    let node = hit && hit.object;
    while (node && !node.userData.pick) node = node.parent;
    return node && node.userData;
  }

  const local = ([lon, lat]) => [(lon - center[0]) / span, (lat - center[1]) / span];

  function crossTexture(background){
    const c = document.createElement("canvas");
    c.width = 512; c.height = 128;
    const g = c.getContext("2d");
    g.fillStyle = background; g.fillRect(0, 0, 512, 128);
    g.fillStyle = "#fff";
    for (let i = 0; i < 4; i++){
      const x = 64 + i * 128;
      g.fillRect(x - 12, 26, 24, 76); g.fillRect(x - 38, 52, 76, 24);
    }
    return new THREE.CanvasTexture(c);
  }

  function hospital(h){
    const group = new THREE.Group();
    const blue = h.selected ? "#0b2e63" : "#1f6fe0";
    const r = h.size / span, height = r * 2.2;
    const body = new THREE.Mesh(
      new THREE.CylinderGeometry(r, r, height, 40),
      [new THREE.MeshLambertMaterial({map:crossTexture(blue)}), new THREE.MeshLambertMaterial({color:blue}), new THREE.MeshLambertMaterial({color:blue})]);
    body.position.y = height / 2;
    body.rotation.y = Math.PI / 4;  // one of the four crosses faces the camera
    const white = new THREE.MeshBasicMaterial({color:0xffffff});
    for (const [w, d] of [[r * 1.2, r * 0.36], [r * 0.36, r * 1.2]]){
      const bar = new THREE.Mesh(new THREE.BoxGeometry(w, r * 0.08, d), white);
      bar.position.y = height + r * 0.04;
      group.add(bar);
    }
    group.add(body);
    const [x, y] = local(h.p);
    group.position.set(x, 0.021, -y);
    group.userData = {tip:h.tip, pick:h.pick};
    return group;
  }

  function reach(h){
    const disc = new THREE.Mesh(
      new THREE.CircleGeometry(h.reach / span, 64),
      new THREE.MeshBasicMaterial({color:0x2f7ef0, transparent:true, opacity:h.selected ? 0.38 : 0.16, depthWrite:false}));
    const [x, y] = local(h.p);
    disc.rotation.x = -Math.PI / 2;
    disc.position.set(x, h.selected ? 0.023 : 0.022, -y);
    return disc;
  }

  function area(a){
    const shapes = a.rings.map(ring => new THREE.Shape(ring.map(p => new THREE.Vector2(...local(p)))));
    const depth = 0.02 + a.height * 0.018;
    const geometry = new THREE.ExtrudeGeometry(shapes, {depth, bevelEnabled:false});
    geometry.rotateX(-Math.PI / 2);
    const top = new THREE.Color(a.color);
    const mesh = new THREE.Mesh(geometry, [
      new THREE.MeshLambertMaterial({color:top}),
      new THREE.MeshLambertMaterial({color:top.clone().multiplyScalar(0.62)})]);
    mesh.userData = {tip:a.tip, pick:a.pick};
    const edges = new THREE.Group();
    for (const ring of a.rings){
      const points = ring.concat([ring[0]]).map(p => { const [x, y] = local(p); return new THREE.Vector3(x, depth + 0.0008, -y); });
      edges.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({color:0x8b919c})));
    }
    return {mesh, edges, depth};
  }

  function dispose(){
    if (!scene) return;
    scene.traverse(o => {
      o.geometry?.dispose();
      for (const m of [].concat(o.material || [])){ m.map?.dispose(); m.dispose(); }
    });
  }

  function show(spec){
    const [x0, y0, x1, y1] = spec.frame;
    center = [(x0 + x1) / 2, (y0 + y1) / 2];
    span = Math.max(x1 - x0, y1 - y0) || 1;
    dispose();
    scene = new THREE.Scene();
    scene.add(new THREE.AmbientLight(0xffffff, 0.66));
    const sun = new THREE.DirectionalLight(0xffffff, 0.36);
    sun.position.set(-1, 2, 1);
    scene.add(sun);
    items = []; names = []; labelBox.innerHTML = "";
    for (const a of spec.areas){
      const {mesh, edges, depth} = area(a);
      scene.add(mesh, edges);
      if (a.pick) items.push(mesh);
      if (a.label) addName(a.label, a.p, depth, a.priority ? Infinity : a.rings[0].length, a.dy || 0);
    }
    if (spec.link){
      const points = spec.link.map(p => { const [x, y] = local(p); return new THREE.Vector3(x, 0.024, -y); });
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineDashedMaterial({color:0x10141a, dashSize:0.015, gapSize:0.01}));
      line.computeLineDistances();
      scene.add(line);
    }
    for (const h of spec.hospitals){
      scene.add(reach(h));
      const group = hospital(h);
      scene.add(group);
      items.push(group);
    }
    angle = 0; tilt = 0.85; distance = 1.5;
    render();
  }

  function addName(text, p, depth, weight, dy){
    const node = document.createElement("span");
    node.textContent = text;
    node.style.cssText = "position:absolute;transform:translate(-50%,-100%);white-space:nowrap;font:600 11px system-ui,sans-serif;color:var(--ink);text-shadow:0 0 3px var(--surface),0 0 3px var(--surface),0 0 3px var(--surface)";
    labelBox.appendChild(node);
    const [x, y] = local(p);
    names.push({node, weight, dy, at:new THREE.Vector3(x, depth + 0.004, -y)});
    names.sort((a, b) => b.weight - a.weight);
  }

  function render(){
    if (!ready || !scene || !host.clientWidth) return;
    const w = host.clientWidth, h = host.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    const d = distance * Math.max(1, 1.1 / camera.aspect);
    camera.position.set(Math.sin(angle) * Math.cos(tilt) * d, Math.sin(tilt) * d, Math.cos(angle) * Math.cos(tilt) * d);
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
    const used = [];
    for (const name of names){
      const v = name.at.clone().project(camera);
      const x = (v.x + 1) / 2 * w, y = (1 - v.y) / 2 * h + name.dy, half = name.node.textContent.length * 3.2;
      const box = [x - half, y - 14, x + half, y];
      const hidden = x < 0 || x > w || y < 0 || y > h || used.some(u => box[0] < u[2] && box[2] > u[0] && box[1] < u[3] && box[3] > u[1]);
      name.node.style.display = hidden ? "none" : "";
      if (hidden) continue;
      used.push(box);
      name.node.style.left = x + "px"; name.node.style.top = y + "px";
    }
  }

  function zoom(factor){ distance = Math.min(3, Math.max(0.25, distance * factor)); render(); }
  function turn(radians){ angle += radians; render(); }
  function reset(){ angle = 0; tilt = 0.85; distance = 1.5; render(); }

  return {init, show, zoom, turn, reset, render};
})();
