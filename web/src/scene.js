// The 3D map. One unit is 12 km; +x is east and -z is north. Every column and ring shares one height
// scale, so the state total and the regions can be compared directly.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { gw } from "./dom.js";

const UNITS_PER_MW = 0.44 / 1000;
const THEMES = {
  light: { land: 0xffffff, side: 0xcfd3d8, county: 0xe3e6e9, edge: 0x8d96a0, ink: 0x55657a, cap: 0x93a2b4, model: 0x257de0,
    ercot: 0xf47230, muted: 0x98a1ab, floor: 0xdde1e6, sun: 2.4, sky: 2.0, band: 0.3 },
  dark: { land: 0x1b222b, side: 0x0c1015, county: 0x2b3440, edge: 0x64707e, ink: 0xc9d3de, cap: 0xf4f8fc, model: 0x338ced,
    ercot: 0xe76624, muted: 0x6d7885, floor: 0x232b35, sun: 1.7, sky: 1.0, band: 0.42 },
};
/** Longitude and latitude to map units. Must match scripts/build_web_map.py. */
const place = (lon, lat) => [(lon + 99.3) * (111.2 / 12) * Math.cos((31.2 * Math.PI) / 180), (lat - 31.2) * (111.2 / 12)];
const REGIONS = {
  COAST: ["Houston", -95.55, 29.85], EAST: ["East", -95.0, 32.1], FWEST: ["Far West", -102.6, 31.5],
  NCENT: ["Dallas–Fort Worth", -97.1, 32.6], NORTH: ["North", -99.7, 33.9], SCENT: ["Austin–San Antonio", -98.1, 29.9],
  SOUTH: ["South", -98.4, 27.2], WEST: ["West", -100.3, 31.9],
};
const CITIES = {
  Houston: [-95.37, 29.76], Dallas: [-96.8, 32.78], Austin: [-97.74, 30.27], "San Antonio": [-98.49, 29.42],
  Midland: [-102.08, 31.99], Amarillo: [-101.83, 35.22], "Corpus Christi": [-97.4, 27.8],
};
const STATE = place(-94.3, 27.2), STATE_RADIUS = 4.4; // in the Gulf, clear of the map
const VIEWS = {
  texas: { target: [6, 6, 4], from: [16, 112, 140] },
  state: { target: [STATE[0] - 4, 19, -STATE[1]], from: [STATE[0] + 16, 46, -STATE[1] + 82] },
  total: { target: [STATE[0] - 14, 17, -STATE[1] - 8], from: [STATE[0] + 62, 60, -STATE[1] + 66] },
  weather: { target: [10, 4, 2], from: [4, 112, 152] },
};
const spot = ([x, y], height = 0) => new THREE.Vector3(x, height, -y);

export function createScene({ canvas, labels, map, reducedMotion, obstacles }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 1, 2000);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: !reducedMotion, dampingFactor: 0.08, maxPolarAngle: 1.45, minDistance: 40, maxDistance: 330 });
  const sky = new THREE.HemisphereLight(0xffffff, 0xb8c0c8, 2), sun = new THREE.DirectionalLight(0xffffff, 2);
  sun.position.set(-60, 120, 70);
  scene.add(sky, sun);

  let colors = THEMES.light;
  const paint = []; // [material, color name], repainted when the theme changes
  const painted = (material, name) => { paint.push([material, name]); return material; };
  const basic = (name, options = {}) => painted(new THREE.MeshBasicMaterial(options), name);
  const solid = (name, options = {}) => painted(new THREE.MeshStandardMaterial({ roughness: 0.7, ...options }), name);

  // --- Land ---
  const shape = (ring) => new THREE.Shape(ring.map(([x, y]) => new THREE.Vector2(x, y)));
  function lines(paths, name, width, height) {
    const points = paths.flatMap((p) => p.slice(1).flatMap((to, i) => [...spot(p[i], height), ...spot(to, height)]));
    const mesh = new LineSegments2(new LineSegmentsGeometry().setPositions(points), painted(new LineMaterial({ linewidth: width }), name));
    scene.add(mesh);
    return mesh;
  }
  const slab = new THREE.Mesh(new THREE.ExtrudeGeometry(map.state.map(shape), { depth: 2, bevelEnabled: false }), [basic("land"), solid("side")]);
  slab.rotation.x = -Math.PI / 2;
  slab.position.y = -2.05;
  scene.add(slab);
  lines(map.counties, "county", 1, 0.03);
  lines(map.state, "edge", 1.8, 0.05);

  // --- Columns ---
  const unit = new THREE.CylinderGeometry(1, 1, 1, 48).translate(0, 0.5, 0);
  const shell = new THREE.CylinderGeometry(1, 1, 1, 64, 1, true).translate(0, 0.5, 0);
  function column(position, radius) {
    const side = solid("ink"), top = solid("cap");
    const mesh = new THREE.Mesh(unit, [side, top, side]);
    const foot = new THREE.Mesh(new THREE.CircleGeometry(radius * 1.5, 48), basic("floor"));
    foot.rotation.x = -Math.PI / 2;
    foot.position.copy(spot(position, 0.08));
    mesh.position.copy(spot(position, 0.1));
    mesh.scale.set(radius, 0.001, radius);
    scene.add(foot, mesh);
    return { mesh, foot, position, radius, height: 0, goal: 0 };
  }
  function ring(name, radius, thickness) {
    const mesh = new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 12, 96), basic(name));
    mesh.rotation.x = Math.PI / 2;
    mesh.position.copy(spot(STATE));
    scene.add(mesh);
    return mesh;
  }
  const regions = Object.fromEntries(Object.entries(REGIONS).map(([key, [, lon, lat]]) => [key, column(place(lon, lat), 2.1)]));
  const state = column(STATE, STATE_RADIUS);
  const forecast = ring("model", STATE_RADIUS + 1.3, 0.26), ercot = ring("ercot", STATE_RADIUS + 2.2, 0.17);
  const band = new THREE.Mesh(shell, basic("model", { transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  band.position.copy(spot(STATE));
  scene.add(band);

  // --- Weather cities, and the arcs that carry their forecasts to the model ---
  const time = { value: 0 };
  const weather = new THREE.Group();
  const hub = spot(STATE, 34);
  for (const [lon, lat] of Object.values(CITIES)) {
    const from = spot(place(lon, lat), 0.3), middle = from.clone().lerp(hub, 0.5).setY(40);
    const curve = new THREE.QuadraticBezierCurve3(from, middle, hub);
    const material = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { time, color: { value: new THREE.Color() } },
      vertexShader: "varying float along; void main() { along = uv.x; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: `uniform float time; uniform vec3 color; varying float along;
        void main() { float wave = fract(along * 2.0 - time * 0.5);
          gl_FragColor = vec4(color, 0.25 + 0.75 * smoothstep(0.5, 0.95, wave) * (1.0 - smoothstep(0.95, 1.0, wave)));
          #include <colorspace_fragment>
        }` });
    paint.push([{ color: material.uniforms.color.value }, "model"]);
    const pin = new THREE.Mesh(new THREE.SphereGeometry(0.9, 20, 14), basic("model"));
    pin.position.copy(from).setY(0.9);
    weather.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 60, 0.22, 8), material), pin);
  }
  const model = new THREE.Mesh(new THREE.IcosahedronGeometry(3.2, 1), solid("model", { flatShading: true }));
  model.position.copy(hub);
  weather.add(model);
  scene.add(weather);

  // --- Labels are HTML, so they stay sharp ---
  const tags = [];
  function tag(kind, position, height, priority, text) {
    const el = document.createElement("span");
    el.className = `tag tag-${kind} is-hidden`;
    if (text) el.textContent = text;
    labels.append(el);
    const item = { el, position: spot(position, height), priority, width: 0, shown: false, text };
    tags.push(item);
    return item;
  }
  const regionTags = Object.fromEntries(Object.entries(REGIONS).map(([key]) => [key, tag("box", regions[key].position, 0, 5)]));
  const stateTag = tag("box", STATE, 0, 9);
  stateTag.el.classList.add("tag-state");
  const cityTags = Object.entries(CITIES).map(([name, at]) => tag("city", place(...at), 2.4, 6, name));
  const modelTag = tag("box", STATE, 38.5, 9);
  function write(item, name, text) {
    if (item.text === name + text) return;
    if (item.text?.length !== (name + text).length) item.width = 0;
    item.text = name + text;
    item.el.replaceChildren(Object.assign(document.createElement("b"), { textContent: name }), Object.assign(document.createElement("span"), { textContent: text }));
  }

  let size = { width: 1, height: 1 }, tour = false; // the walkthrough has no panels, so the map can move over
  function resize() {
    const box = canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    size = { width: box.width, height: box.height };
    renderer.setSize(box.width, box.height, false);
    camera.aspect = box.width / box.height;
    // Center the map in the space the panels leave free.
    const wide = box.width > 760;
    camera.setViewOffset(box.width, box.height, ...(tour ? (wide ? [-box.width * 0.15, 20] : [-10, box.height * 0.22]) : wide ? [120, 82] : [-12, 100]), box.width, box.height);
    for (const t of tags) t.width = 0;
  }
  new ResizeObserver(resize).observe(canvas.parentElement);

  const projected = new THREE.Vector3();
  let blocked = [], frames = 0;
  function placeLabels() {
    if (frames++ % 20 === 0) blocked = obstacles();
    const placed = [...blocked];
    for (const t of [...tags].sort((a, b) => b.priority - a.priority)) {
      projected.copy(t.position).project(camera);
      const x = ((projected.x + 1) / 2) * size.width, y = ((1 - projected.y) / 2) * size.height;
      if (!t.width) [t.width, t.height] = [t.el.offsetWidth, t.el.offsetHeight];
      let visible = false, shift = 0;
      if (!t.hidden && t.text) for (shift of [0, t.width * 0.3, -t.width * 0.3]) {
        const box = [x + shift - t.width / 2 - 3, y - t.height - 4, x + shift + t.width / 2 + 3, y];
        visible = box[0] > 0 && box[2] < size.width && box[1] > 0 && box[3] < size.height
          && !placed.some((p) => box[0] < p[2] && box[2] > p[0] && box[1] < p[3] && box[3] > p[1]);
        if (visible) { placed.push(box); break; }
      }
      if (visible !== t.shown) { t.el.classList.toggle("is-hidden", !visible); t.shown = visible; }
      t.el.style.transform = `translate(${(x + shift).toFixed(1)}px, ${(y - 4).toFixed(1)}px) translate(-50%, -100%)`;
    }
  }

  // --- Camera ---
  let flight = null;
  function fly(name, instant) {
    const { target, from } = VIEWS[name];
    const back = Math.max(1, (["state", "total"].includes(name) ? 0.8 : 1.65) / camera.aspect); // tall phone screens need more distance
    const end = { target: new THREE.Vector3(...target) };
    end.from = new THREE.Vector3(...from).sub(end.target).multiplyScalar(back).add(end.target);
    if (instant || reducedMotion) { controls.target.copy(end.target); camera.position.copy(end.from); flight = null; }
    else flight = { t: 0, start: { target: controls.target.clone(), from: camera.position.clone() }, end };
  }
  controls.addEventListener("start", () => { flight = null; });

  // --- What the map shows now ---
  const show = { actual: true, forecast: true, ercot: true, band: true, weather: false, regions: true };
  let values = null;
  const goals = { forecast: 0, ercot: 0, low: 0, high: 0 }, now = { ...goals };
  const lift = (mw) => (mw ?? 0) * UNITS_PER_MW;
  function settle(seconds) {
    const k = reducedMotion ? 1 : 1 - Math.exp(-seconds * 9);
    for (const c of [state, ...Object.values(regions)]) {
      c.height += (c.goal - c.height) * k;
      c.mesh.scale.y = Math.max(c.height, 0.001);
      c.mesh.visible = c.height > 0.02;
    }
    for (const key of Object.keys(goals)) now[key] += (goals[key] - now[key]) * k;
    forecast.position.y = now.forecast;
    ercot.position.y = now.ercot;
    band.position.y = now.low;
    band.scale.set(STATE_RADIUS + 1.3, Math.max(now.high - now.low, 0.01), STATE_RADIUS + 1.3);
    for (const [key, t] of Object.entries(regionTags)) t.position.y = regions[key].height + 0.8;
    stateTag.position.y = Math.max(state.height, now.high, now.forecast) + 1.6;
  }
  function apply() {
    if (!values) return;
    const { actual, zones } = values;
    state.goal = show.actual ? lift(actual) : 0;
    for (const [key, c] of Object.entries(regions)) {
      const v = show.regions && zones ? zones[key] : null;
      c.goal = lift(v);
      c.foot.visible = show.regions;
      regionTags[key].hidden = v === null || v === undefined;
      if (v) write(regionTags[key], REGIONS[key][0], `${gw(v)} GW`);
    }
    for (const key of Object.keys(goals)) goals[key] = lift(values[key]);
    forecast.visible = show.forecast && values.forecast !== null;
    band.visible = show.band && values.low !== null;
    ercot.visible = show.ercot && values.ercot !== null;
    weather.visible = show.weather;
    for (const t of [modelTag, ...cityTags]) t.hidden = !show.weather;
    write(modelTag, "The model", "Makes tomorrow's forecast");
    state.foot.visible = !show.weather;
    const main = show.actual && actual !== null ? `Used ${gw(actual)} GW` : show.forecast && values.forecast !== null ? `Forecast ${gw(values.forecast)} GW`
      : show.ercot && values.ercot !== null ? `ERCOT says ${gw(values.ercot)} GW` : "";
    stateTag.hidden = !main;
    if (main) write(stateTag, "All of ERCOT", main);
  }

  let running = false, last = 0, before = () => {};
  function frame(t) {
    if (!running) return;
    requestAnimationFrame(frame);
    const seconds = Math.min((t - last) / 1000, 0.1);
    last = t;
    before(seconds);
    if (!reducedMotion) time.value += seconds;
    if (flight) {
      flight.t = Math.min(flight.t + seconds / 1.4, 1);
      const ease = 1 - (1 - flight.t) ** 4;
      controls.target.lerpVectors(flight.start.target, flight.end.target, ease);
      camera.position.lerpVectors(flight.start.from, flight.end.from, ease);
      if (flight.t === 1) flight = null;
    }
    settle(seconds);
    controls.update();
    renderer.render(scene, camera);
    placeLabels();
  }
  resize();
  return {
    /** One moment in MW: { actual, forecast, low, high, ercot, zones }. */
    set(next) { values = next; apply(); },
    layers(next) { Object.assign(show, { actual: true, forecast: true, ercot: true, band: true, weather: false, regions: true }, next); apply(); },
    theme(name) {
      colors = THEMES[name];
      for (const [material, key] of paint) material.color.set(colors[key]);
      sky.intensity = colors.sky;
      sun.intensity = colors.sun;
      band.material.opacity = colors.band;
    },
    view(name, inTour = false, instant = false) { tour = inTour; resize(); fly(name, instant); },
    onFrame(fn) { before = fn; },
    start() { if (!running) { running = true; resize(); last = performance.now(); requestAnimationFrame(frame); } },
    stop() { running = false; },
  };
}
