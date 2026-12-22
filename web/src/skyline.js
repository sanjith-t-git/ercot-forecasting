// Typical price for every hour of the day, year by year, as a block of 3D bars. Drawn only when something changes.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { dollars, h, hourName } from "./dom.js";

const THEMES = { light: { bar: 0xb9c1ca, low: 0x2c3642, floor: 0xeef0f3, sky: 2.1, sun: 2.2 }, dark: { bar: 0x5a6675, low: 0xf4f8fc, floor: 0x222a34, sky: 1.3, sun: 1.8 } };
const STEP = 1.5, ROW = 2.5, HEIGHT = 0.15;

export function skyline(host) {
  const canvas = h("canvas", { role: "img", "aria-label": "Typical price by hour and year. The cheapest hour of each year is listed below." });
  const labels = h("div", { class: "labels" }), tip = h("div", { class: "map-tip", hidden: true });
  host.append(canvas, labels);
  labels.append(tip);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 1, 400);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableZoom: false, enablePan: false, maxPolarAngle: 1.35, minPolarAngle: 0.5, minAzimuthAngle: -1.1, maxAzimuthAngle: 1.1 });
  controls.target.set(0, 2, 0);
  canvas.style.touchAction = "pan-y";
  const sky = new THREE.HemisphereLight(0xffffff, 0xaab2bc), sun = new THREE.DirectionalLight(0xffffff);
  sun.position.set(-20, 40, 25);
  scene.add(sky, sun);
  const geometry = new THREE.BoxGeometry(1.16, 1, 1.5).translate(0, 0.5, 0);
  const material = new THREE.MeshStandardMaterial({ roughness: 0.75 });
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(24 * STEP + 1.5, 8 * ROW + 1), new THREE.MeshBasicMaterial());
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.02;
  scene.add(floor);
  let bars = null, years = [], table = {}, colors = THEMES.light, tags = [], size = [1, 1];
  const X = (hour) => (hour - 11.5) * STEP, Z = (row) => (row - (years.length - 1) / 2) * ROW;
  const label = (text, x, z, kind = "") => { const el = h("span", { class: `tag tag-axis ${kind}` }, text); labels.append(el); tags.push([el, new THREE.Vector3(x, 0, z)]); };

  function tint() {
    if (!bars) return;
    const color = new THREE.Color();
    years.forEach((y, row) => {
      const cheapest = table[y].indexOf(Math.min(...table[y]));
      for (let i = 0; i < 24; i++) bars.setColorAt(row * 24 + i, color.set(i === cheapest ? colors.low : colors.bar));
    });
    bars.instanceColor.needsUpdate = true;
  }
  const p = new THREE.Vector3();
  function draw() {
    renderer.render(scene, camera);
    for (const [el, at] of tags) {
      p.copy(at).project(camera);
      el.style.transform = `translate(${((p.x + 1) / 2) * size[0]}px, ${((1 - p.y) / 2) * size[1]}px) translate(-50%, -50%)`;
    }
  }
  function resize() {
    size = [host.clientWidth, host.clientHeight];
    if (!size[0]) return;
    renderer.setSize(...size, false);
    camera.aspect = size[0] / size[1];
    camera.updateProjectionMatrix();
    const direction = camera.position.clone().sub(controls.target);
    if (direction.length() < 1) direction.set(-15, 40, 34);
    camera.position.copy(controls.target).add(direction.setLength(Math.max(74, 98 / camera.aspect)));
    controls.update();
    draw();
  }
  camera.position.set(-15, 44, 34);
  controls.addEventListener("change", draw);
  new ResizeObserver(resize).observe(host);

  const ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
  canvas.addEventListener("pointermove", (e) => {
    if (!bars) return;
    const box = canvas.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
    ray.setFromCamera(pointer.set((x / box.width) * 2 - 1, 1 - (y / box.height) * 2), camera);
    const id = ray.intersectObject(bars)[0]?.instanceId;
    tip.hidden = id === undefined;
    if (id === undefined) return;
    const year = years[Math.floor(id / 24)], hour = id % 24;
    tip.textContent = `${year}, ${hourName(hour)}: ${dollars(table[year][hour])}`;
    tip.style.transform = `translate(${Math.min(x + 12, box.width - tip.offsetWidth - 4)}px, ${y + 12}px)`;
  });
  canvas.addEventListener("pointerleave", () => { tip.hidden = true; });

  return {
    set(next) {
      table = next;
      years = Object.keys(table);
      for (const [el] of tags) el.remove();
      tags = [];
      if (bars) { scene.remove(bars); bars.dispose(); }
      bars = new THREE.InstancedMesh(geometry, material, years.length * 24);
      const matrix = new THREE.Matrix4();
      years.forEach((y, row) => {
        table[y].forEach((price, i) => bars.setMatrixAt(row * 24 + i, matrix.makeScale(1, Math.max(price * HEIGHT, 0.02), 1).setPosition(X(i), 0, Z(row))));
        label(y, X(-2), Z(row));
      });
      for (const i of [0, 3, 6, 9, 12, 15, 18, 21]) label(hourName(i), X(i), Z(years.length - 1) + 2.6);
      bars.computeBoundingSphere();
      scene.add(bars);
      tint();
      resize();
    },
    theme(name) {
      colors = THEMES[name];
      floor.material.color.set(colors.floor);
      sky.intensity = colors.sky;
      sun.intensity = colors.sun;
      tint();
      draw();
    },
  };
}
