/* J.A.R.V.I.S. 3D Lab. Designs come from Python (designer.py) as plain parts; this file draws and edits them.
   The model is scaled so its longest side is always 4 units: light, shadows and camera fit a mug and a castle alike. */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { GTAOPass } from "three/addons/postprocessing/GTAOPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { mergeGeometries, toCreasedNormals } from "three/addons/utils/BufferGeometryUtils.js";

const $ = (id) => document.getElementById(id);
const RAD = Math.PI / 180, VIEW = 4;
let api = null, design = null, selected = null, exploded = false, blueprint = false, step = -1, playing = 0, unit = 1;
let templates = [];
const meshes = [];

/* ------------------------------------------------------------------ stage */
const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
$("view").append(renderer.domElement);

const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0x06131d, 14, 40);
{ // what shiny surfaces reflect: a dark photo studio with a few soft lights
  const studio = new THREE.Scene();
  studio.add(new THREE.Mesh(new THREE.SphereGeometry(30, 32, 16), new THREE.MeshBasicMaterial({ color: 0x4a5c68, side: THREE.BackSide })));
  const lamp = (w, h, x, y, z, power, color = 0xffffff) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); studio.add(m);
  };
  lamp(16, 7, 0, 18, 3, 2.6); lamp(6, 12, 17, 7, 9, 1.8, 0xfff0dd); lamp(6, 12, -17, 6, -6, 1.5, 0x9fdcff); lamp(20, 2, 0, 5, -19, 1.6, 0xbfe9ff);
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(studio, 0.02).texture;
}
scene.environmentIntensity = 0.85;
const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 120);
camera.position.set(6, 3.6, 7);

const key = new THREE.DirectionalLight(0xfff4e6, 2.3);
key.position.set(4.5, 8, 5.5);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
Object.assign(key.shadow.camera, { left: -4.6, right: 4.6, top: 4.6, bottom: -4.6, near: 1, far: 22 });
key.shadow.bias = -0.0004;
key.shadow.normalBias = 0.018;
key.shadow.radius = 5;
const rim = new THREE.DirectionalLight(0x6fd6ff, 0.45);
rim.position.set(-6, 4, -7);
scene.add(key, rim, new THREE.HemisphereLight(0xbfe6ff, 0x16242c, 0.45));

function radial(stops, size = 512) {
  const c = Object.assign(document.createElement("canvas"), { width: size, height: size }), x = c.getContext("2d");
  const g = x.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  stops.forEach(([at, color]) => g.addColorStop(at, color));
  x.fillStyle = g; x.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
scene.background = new THREE.Color(0x06131d);
const floor = new THREE.Mesh(new THREE.CircleGeometry(15, 96), new THREE.MeshBasicMaterial({
  map: radial([[0, "#3b5160"], [0.22, "#263a47"], [0.55, "#10212c"], [1, "#06131d"]]), fog: false }));
floor.rotation.x = -Math.PI / 2; floor.position.y = -0.006;
const shadow = new THREE.Mesh(new THREE.CircleGeometry(15, 48), new THREE.ShadowMaterial({ opacity: 0.55, color: 0x01060a }));
shadow.rotation.x = -Math.PI / 2; shadow.position.y = -0.003; shadow.receiveShadow = true;
const grid = new THREE.GridHelper(16, 32, 0x2c7e98, 0x1d4557);
grid.material.transparent = true; grid.material.opacity = 0.35; grid.material.depthWrite = false;
const root = new THREE.Group();
scene.add(floor, shadow, grid, root);

const orbit = new OrbitControls(camera, renderer.domElement);
Object.assign(orbit, { enableDamping: true, dampingFactor: 0.08, autoRotate: true, autoRotateSpeed: 0.7, minDistance: 1, maxDistance: 26, maxPolarAngle: Math.PI * 0.94 });
const gizmo = new TransformControls(camera, renderer.domElement);
gizmo.setSize(0.8);
const gizmoView = gizmo.getHelper();
scene.add(gizmoView);

const target = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, target);
composer.addPass(new RenderPass(scene, camera));
const ao = new GTAOPass(scene, camera, 4, 4);
ao.updateGtaoMaterial({ radius: 0.28, distanceExponent: 1.4, thickness: 1, scale: 1.15, samples: 12, screenSpaceRadius: false });
composer.addPass(ao);
const bloom = new UnrealBloomPass(new THREE.Vector2(4, 4), 0.24, 0.5, 1.25);
composer.addPass(bloom);
composer.addPass(new OutputPass());
function resize() {
  renderer.setSize(innerWidth, innerHeight);
  composer.setPixelRatio(renderer.getPixelRatio());
  composer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener("resize", resize);
resize();

/* ------------------------------------------------------------------ materials */
function noise(size, paint) {
  const c = Object.assign(document.createElement("canvas"), { width: size, height: size }), x = c.getContext("2d");
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  x.fillStyle = "#fff"; x.fillRect(0, 0, size, size);
  paint(x, size, rnd);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return t;
}
const speckle = (n, lo, hi, r) => (x, s, rnd) => {
  for (let i = 0; i < n; i++) { const v = lo + (hi - lo) * rnd() | 0; x.fillStyle = `rgba(${v},${v},${v},.5)`; x.fillRect(rnd() * s, rnd() * s, 1 + rnd() * r, 1 + rnd() * r); }
};
const makeTexture = {
  wood: () => noise(512, (x, s, rnd) => {
    for (let i = 0; i < 150; i++) {
      const y = rnd() * s, v = 120 + rnd() * 110 | 0, w = 0.6 + rnd() * 3, wave = 2 + rnd() * 7;
      x.strokeStyle = `rgba(${v},${v - 12},${v - 26},${0.16 + rnd() * 0.3})`; x.lineWidth = w; x.beginPath();
      for (let k = 0; k <= 16; k++) x.lineTo(k * s / 16, y + Math.sin(k / 16 * Math.PI * 2 + i) * wave);
      x.stroke();
    }
  }),
  brick: () => noise(512, (x, s, rnd) => {
    x.fillStyle = "#8f8b86"; x.fillRect(0, 0, s, s);
    const h = s / 8, w = s / 4;
    for (let r = 0; r < 8; r++) for (let c = -1; c < 4; c++) { const v = 196 + rnd() * 58 | 0; x.fillStyle = `rgb(${v},${v - 6},${v - 10})`; x.fillRect(c * w + (r % 2) * w / 2 + 3, r * h + 3, w - 6, h - 6); }
    speckle(1500, 110, 255, 2)(x, s, rnd);
  }),
  stone: () => noise(512, speckle(9000, 175, 255, 5)),
  fabric: () => noise(256, (x, s) => { for (let i = 0; i < s; i += 4) for (let j = 0; j < s; j += 4) { x.fillStyle = (i + j) % 8 ? "#c9c9c9" : "#fff"; x.fillRect(i, j, 3, 3); } }),
  carbon: () => noise(128, (x, s) => { const q = s / 4; for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { const g = x.createLinearGradient(i * q, j * q, (i + (i + j) % 2) * q, (j + 1 - (i + j) % 2) * q); g.addColorStop(0, "#777"); g.addColorStop(.5, "#fff"); g.addColorStop(1, "#777"); x.fillStyle = g; x.fillRect(i * q, j * q, q, q); } }),
  grass: () => noise(512, speckle(16000, 95, 255, 4)),
};
const textures = {};
// [settings, texture tile in metres, smallest tile as a share of the model]
const MATS = {
  metal: [{ metalness: 0.85, roughness: 0.42 }],
  chrome: [{ metalness: 1, roughness: 0.14 }],
  gold: [{ metalness: 1, roughness: 0.2 }],
  paint: [{ metalness: 0.15, roughness: 0.42, clearcoat: 1, clearcoatRoughness: 0.07 }],
  plastic: [{ metalness: 0, roughness: 0.42, clearcoat: 0.25, clearcoatRoughness: 0.3 }],
  glass: [{ metalness: 0, roughness: 0.04, transparent: true, opacity: 0.62, clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.1, depthWrite: false }],
  rubber: [{ metalness: 0, roughness: 0.88 }],
  wood: [{ metalness: 0, roughness: 0.58, bumpScale: 0.6 }, 0.6, 0.1],
  fabric: [{ metalness: 0, roughness: 0.96, sheen: 0.6, sheenRoughness: 0.6, bumpScale: 0.8 }, 0.08, 0.05],
  stone: [{ metalness: 0, roughness: 0.92, bumpScale: 1 }, 1.4, 0.12],
  brick: [{ metalness: 0, roughness: 0.9, bumpScale: 2 }, 1.0, 0.075],
  carbon: [{ metalness: 0.45, roughness: 0.42, clearcoat: 1, clearcoatRoughness: 0.12 }, 0.03, 0.03],
  grass: [{ metalness: 0, roughness: 1, bumpScale: 3 }, 2, 0.12],
  emissive: [{ metalness: 0, roughness: 0.4 }],
};
const isGlow = (p) => p.material === "emissive";

function material(p) {
  const kind = MATS[p.material] ? p.material : "plastic";
  const m = new THREE.MeshPhysicalMaterial({ color: p.color, ...MATS[kind][0] });
  if (kind === "emissive") { m.emissive = new THREE.Color(p.color); m.emissiveIntensity = 2.1; }
  if (makeTexture[kind]) { m.map = textures[kind] ??= makeTexture[kind](); if (MATS[kind][0].bumpScale) m.bumpMap = m.map; }
  if (["lathe", "tube", "dome"].includes(p.shape)) m.side = THREE.DoubleSide;
  return m;
}

/* ------------------------------------------------------------------ shapes */
function bevelled(points, depth, round, holes) {
  const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2(x, y)));
  for (const h of holes || []) shape.holes.push(new THREE.Path(h.map(([x, y]) => new THREE.Vector2(x, y))));
  const xs = points.map((q) => q[0]), ys = points.map((q) => q[1]);
  const small = Math.min(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), depth);
  const r = Math.min(round ?? small * 0.08, depth * 0.45, small * 0.45);
  const g = new THREE.ExtrudeGeometry(shape, r > 1e-5
    ? { depth: depth - 2 * r, bevelEnabled: true, bevelThickness: r, bevelSize: r, bevelOffset: -r, bevelSegments: 3, curveSegments: 1 }
    : { depth, bevelEnabled: false, curveSegments: 1 });
  g.translate(0, 0, r > 1e-5 ? r - depth / 2 : -depth / 2);
  return toCreasedNormals(g, 32 * RAD);
}
const turnedShape = (points, segments = 56) => toCreasedNormals(new THREE.LatheGeometry(points.map(([r, y]) => new THREE.Vector2(Math.max(0, r), y)), segments), 38 * RAD);

function rawGeometry(p) {
  const [a, b, c] = p.size;
  switch (p.shape) {
    case "cylinder": {
      const e = Math.min(a, c, b) * 0.1;
      return turnedShape([[0, -b / 2], [c - e, -b / 2], [c, -b / 2 + e], [a, b / 2 - e], [a - e, b / 2], [0, b / 2]]);
    }
    case "cone": return toCreasedNormals(new THREE.ConeGeometry(a, b, 56), 50 * RAD);
    case "sphere": return new THREE.SphereGeometry(1, 48, 32).scale(a, b, c);
    case "dome": return mergeGeometries([new THREE.SphereGeometry(1, 48, 20, 0, Math.PI * 2, 0, Math.PI / 2), new THREE.CircleGeometry(1, 48).rotateX(Math.PI / 2)]).scale(a, b, c).translate(0, -b / 2, 0);
    case "torus": return new THREE.TorusGeometry(a, b, 18, 80, p.arc ? p.arc * RAD : Math.PI * 2);
    case "capsule": return new THREE.CapsuleGeometry(a, Math.max(0.0005, b - 2 * a), 10, 28);
    case "tube": return turnedShape([[c, -b / 2], [a, -b / 2], [a, b / 2], [c, b / 2], [c, -b / 2]]);
    case "wedge": { const g = bevelled([[-c / 2, -b / 2], [c / 2, -b / 2], [-c / 2, b / 2]], a, p.round); g.rotateY(-Math.PI / 2); return p.flip ? g.rotateY(Math.PI) : g; }
    case "prism": return bevelled([[-c / 2, -b / 2], [c / 2, -b / 2], [0, b / 2]], a, p.round).rotateY(-Math.PI / 2);
    case "pyramid": { const g = new THREE.ConeGeometry(Math.SQRT1_2, 1, 4).toNonIndexed().rotateY(Math.PI / 4).scale(a, b, c); g.computeVertexNormals(); return g; }
    case "extrude": return bevelled(p.points, c, p.round, p.holes);
    case "lathe": return turnedShape(p.points, 64);
    default: {
      const r = Math.min(p.round ?? Math.min(a, b, c) * 0.09, Math.min(a, b, c) * 0.49);
      return r > 1e-5 ? new RoundedBoxGeometry(a, b, c, 3, r) : new THREE.BoxGeometry(a, b, c);
    }
  }
}

function boxUv(g, tile) {  // texture coordinates in real size, projected from the side each face looks at
  if (g.index) g = g.toNonIndexed();
  const pos = g.attributes.position, nor = g.attributes.normal, uv = new Float32Array(pos.count * 2);
  g.computeBoundingBox();
  const s = g.boundingBox.getSize(new THREE.Vector3()), along = s.x >= s.y && s.x >= s.z ? 0 : s.y >= s.z ? 1 : 2;  // the grain follows the longest side
  for (let i = 0; i < pos.count; i += 3) {
    const n = [0, 0, 0];
    for (let k = 0; k < 3; k++) { n[0] += Math.abs(nor.getX(i + k)); n[1] += Math.abs(nor.getY(i + k)); n[2] += Math.abs(nor.getZ(i + k)); }
    const drop = n.indexOf(Math.max(...n));
    let [u, v] = [[2, 1], [0, 2], [0, 1]][drop];
    if (tile.grain && v === along) [u, v] = [v, u];
    for (let k = 0; k < 3; k++) { const q = [pos.getX(i + k), pos.getY(i + k), pos.getZ(i + k)]; uv[(i + k) * 2] = q[u] / tile.size; uv[(i + k) * 2 + 1] = q[v] / tile.size; }
  }
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  return g;
}

const cache = new Map();
function geometry(p) {
  const mat = MATS[p.material], modelSize = VIEW / unit;
  const tile = mat?.[1] ? { size: Math.max(mat[1], modelSize * mat[2]), grain: p.material === "wood" } : null;
  const id = JSON.stringify([p.shape, p.size, p.points, p.holes, p.round, p.arc, p.flip, tile]);
  let g = cache.get(id);
  if (!g) {
    if (cache.size > 900) { cache.forEach((old) => old.dispose()); cache.clear(); }
    g = rawGeometry(p);
    if (tile) g = boxUv(g, tile);
    g.computeBoundingBox();
    cache.set(id, g);
  }
  return g;
}

function makeMesh(p) {
  const mesh = new THREE.Mesh(geometry(p), material(p));
  mesh.position.fromArray(p.position);
  mesh.rotation.set(...p.rotation.map((v) => v * RAD));
  mesh.scale.fromArray(p.scale || [1, 1, 1]);
  mesh.castShadow = p.material !== "glass" && !isGlow(p);
  mesh.receiveShadow = !isGlow(p);
  mesh.name = p.name;
  mesh.userData = { part: p, offset: new THREE.Vector3(), goal: new THREE.Vector3() };
  return mesh;
}

/* ------------------------------------------------------------------ showing a design */
function clearModel() {
  gizmo.detach(); selected = null; stopPlay();
  for (const m of meshes) { root.remove(m); m.material.dispose(); m.userData.lines?.material.dispose(); }
  meshes.length = 0;
}

function modelBox() {  // in metres, where the parts really belong (not exploded or flying in)
  const box = new THREE.Box3(), one = new THREE.Box3(), mat = new THREE.Matrix4();
  for (const m of meshes) {
    const p = m.userData.part;
    if (p.hidden) continue;
    mat.compose(new THREE.Vector3().fromArray(p.position), m.quaternion, m.scale);
    box.union(one.copy(m.geometry.boundingBox).applyMatrix4(mat));
  }
  return box;
}

function show(d, { reframe = true, fly = true, record = true } = {}) {
  if (!d?.parts) return;
  const keep = selected?.userData.part.name;
  clearModel();
  design = d;
  step = -1;
  if (reframe) setExploded(false);
  const spots = d.parts.flatMap((p) => p.position), low = Math.min(...spots), high = Math.max(...spots);
  if (reframe) unit = VIEW / Math.max(0.01, high - low);  // rough size for the textures, exact one below
  d.parts.forEach((p) => { const m = makeMesh(p); root.add(m); meshes.push(m); });
  if (reframe) fitScale();
  const groups = [...new Set(d.parts.map((p) => p.group))];
  if (fly) meshes.forEach((m) => { m.userData.fly = performance.now() + Math.min(1100, groups.indexOf(m.userData.part.group) * 130); });
  if (exploded) setExploded(true);
  if (reframe) look("iso", false);
  if (keep && !reframe) select(meshes.find((m) => m.userData.part.name === keep) || null); else select(null);
  applyBlueprint();
  $("name").value = d.title || "";
  renderList(); renderTune(); renderPlan(); renderDims();
  document.querySelectorAll("#models button").forEach((b) => b.classList.toggle("on", b.dataset.name === d.template && !d.edited));
  if (record) commit();
}

function fitScale() {
  const box = modelBox();
  if (box.isEmpty()) return;
  const s = box.getSize(new THREE.Vector3());
  unit = VIEW / Math.max(s.x, s.y * 1.15, s.z, 0.01);
  root.scale.setScalar(unit);
}

const VIEWS = { iso: [1, 0.55, 0.95], front: [1, 0.06, 0], side: [0, 0.06, 1], top: [0.001, 1, 0] };
let glide = null;
function look(view, smooth = true) {
  const box = modelBox();
  if (box.isEmpty()) return;
  const c = box.getCenter(new THREE.Vector3()).multiplyScalar(unit), s = box.getSize(new THREE.Vector3()).multiplyScalar(unit);
  const radius = s.length() / 2, side = innerWidth > 1000 ? (innerWidth - 580) / innerWidth : 0.9;
  const fov = camera.fov * RAD / 2, dist = Math.max(radius / Math.sin(fov) * 0.86, radius / Math.sin(Math.atan(Math.tan(fov) * camera.aspect * side)) * 0.92);
  const to = c.clone().add(new THREE.Vector3(...VIEWS[view]).normalize().multiplyScalar(dist));
  if (smooth) glide = { t: 0, from: camera.position.clone(), to, tf: orbit.target.clone(), tt: c };
  else { camera.position.copy(to); orbit.target.copy(c); glide = null; }
  if (view !== "iso") setSpin(false);
}
document.querySelectorAll("#cube button").forEach((b) => b.onclick = () => look(b.dataset.view));

function renderDims() {
  const box = modelBox();
  if (box.isEmpty()) { $("dims").textContent = "No model yet"; return; }
  const s = box.getSize(new THREE.Vector3()), f = (v) => v >= 1 ? `${v.toFixed(2)} m` : `${(v * 100).toFixed(1)} cm`;
  $("dims").textContent = `Length ${f(s.x)} · Width ${f(s.z)} · Height ${f(s.y)}`;
}

/* ------------------------------------------------------------------ history */
const history = []; let at = -1;
function commit() {
  if (!design) return;
  design.parts = meshes.map((m) => m.userData.part);
  const now = JSON.stringify(design);
  if (history[at] === now) return;
  history.splice(at + 1); history.push(now);
  if (history.length > 80) history.shift();
  at = history.length - 1;
  buttons();
}
function edited() {
  if (design) design.edited = true;
  commit(); renderDims();
}
function travel(by) {
  if (!history[at + by]) return;
  at += by;
  const same = design?.title === JSON.parse(history[at]).title;
  show(JSON.parse(history[at]), { reframe: !same, fly: false, record: false });
  buttons();
}
function buttons() { $("undo").disabled = at <= 0; $("redo").disabled = at >= history.length - 1; }
$("undo").onclick = () => travel(-1);
$("redo").onclick = () => travel(1);

/* ------------------------------------------------------------------ selecting and editing */
const lineMat = () => new THREE.LineBasicMaterial({ color: 0x5fe0ff, transparent: true, opacity: 0.95 });
function outline(m, on) {
  if (on && !m.userData.lines) {
    m.userData.lines = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry, 28), lineMat());
    m.add(m.userData.lines);
  } else if (!on && m.userData.lines) {
    m.remove(m.userData.lines); m.userData.lines.geometry.dispose(); m.userData.lines.material.dispose(); delete m.userData.lines;
  }
}

function select(m) {
  if (selected && selected !== m && !blueprint) outline(selected, false);
  selected = m || null;
  if (selected) { outline(selected, true); gizmo.attach(selected); setSpin(false); } else gizmo.detach();
  $("partBox").hidden = !selected;
  if (selected) fillPart();
  document.querySelectorAll("#list .row[data-i]").forEach((r) => r.classList.toggle("sel", !!selected && r.dataset.i.split(",").includes(String(meshes.indexOf(selected)))));
}

const baseSize = (m) => m.geometry.boundingBox.getSize(new THREE.Vector3());
function fillPart() {
  const p = selected.userData.part, b = baseSize(selected);
  $("pName").value = p.name; $("pColor").value = p.color; $("pMat").value = p.material;
  const values = { position: p.position, rotation: p.rotation, size: [b.x * selected.scale.x, b.y * selected.scale.y, b.z * selected.scale.z] };
  document.querySelectorAll(".xyz").forEach((row) => row.querySelectorAll("input").forEach((input, k) => {
    if (input !== document.activeElement) input.value = +values[row.dataset.v][k].toFixed(row.dataset.v === "rotation" ? 1 : 3);
  }));
}
document.querySelectorAll(".xyz").forEach((row) => row.querySelectorAll("input").forEach((input, k) => {
  input.oninput = () => {
    const v = parseFloat(input.value), p = selected?.userData.part;
    if (!p || !Number.isFinite(v)) return;
    if (row.dataset.v === "position") p.position[k] = v;
    else if (row.dataset.v === "rotation") { p.rotation[k] = v; selected.rotation.set(...p.rotation.map((r) => r * RAD)); }
    else if (v > 0) { p.scale = p.scale || [1, 1, 1]; p.scale[k] = Math.min(100, Math.max(0.01, v / Math.max(1e-6, baseSize(selected).getComponent(k)))); selected.scale.fromArray(p.scale); }
  };
  input.onchange = () => { edited(); if (selected) fillPart(); };
}));

function fromGizmo() {  // the gizmo moved the mesh: store it in the part, without the exploded-view offset
  if (!selected) return;
  const p = selected.userData.part;
  p.position = selected.position.clone().sub(selected.userData.offset).toArray().map((v) => +v.toFixed(4));
  p.rotation = [selected.rotation.x, selected.rotation.y, selected.rotation.z].map((v) => +(v / RAD).toFixed(2));
  const s = selected.scale.toArray().map((v) => +Math.min(100, Math.max(0.01, Math.abs(v))).toFixed(4));
  if (p.scale || s.some((v) => v !== 1)) p.scale = s;
  fillPart();
}
gizmo.addEventListener("objectChange", fromGizmo);
gizmo.addEventListener("dragging-changed", (e) => { orbit.enabled = !e.value; if (!e.value) edited(); });

const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(); let down = null;
renderer.domElement.addEventListener("pointerdown", (e) => { down = gizmo.axis ? null : [e.clientX, e.clientY]; glide = null; });
renderer.domElement.addEventListener("pointerup", (e) => {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  mouse.set((e.clientX / innerWidth) * 2 - 1, -(e.clientY / innerHeight) * 2 + 1);
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects(meshes.filter((m) => m.visible), false)[0];
  select(hit ? hit.object : null);
  if (hit) tab("parts");
});

function addPart(p) {
  if (!design) { design = { title: "My design", parts: [], steps: [] }; $("name").value = design.title; }
  const m = makeMesh(p);
  root.add(m); meshes.push(m);
  if (meshes.length === 1) { fitScale(); look("iso", false); }
  if (blueprint) applyBlueprint();
  edited(); renderList(); renderPlan(); select(m);
  return m;
}
function removePart(m) {
  if (!m) return;
  select(null); outline(m, false);
  root.remove(m); m.material.dispose(); meshes.splice(meshes.indexOf(m), 1);
  edited(); renderList();
}
const clone = (o) => JSON.parse(JSON.stringify(o));
function duplicate() {
  if (!selected) return;
  const p = clone(selected.userData.part), s = baseSize(selected);
  p.name = p.name.replace(/( copy)?$/, " copy"); p.position[0] += s.x * selected.scale.x * 1.05;
  addPart(p);
}
function mirror() {  // to the other side of the model (left/right)
  if (!selected) return;
  const p = clone(selected.userData.part);
  p.name = p.name.replace(/( mirrored)?$/, " mirrored");
  p.position[2] = -p.position[2]; p.rotation = [-p.rotation[0], -p.rotation[1], p.rotation[2]];
  if (p.shape === "wedge") p.flip = !p.flip;
  if (Math.abs(p.position[2]) < 1e-4) { toast("This part is in the middle, so there is no other side."); return; }
  addPart(p);
}
$("dup").onclick = duplicate; $("mirror").onclick = mirror; $("del").onclick = () => removePart(selected);
$("pName").onchange = (e) => { if (selected) { selected.userData.part.name = e.target.value.trim() || "Part"; edited(); renderList(); } };
$("pColor").oninput = (e) => {
  if (!selected) return;
  selected.userData.part.color = e.target.value;
  selected.material.color.set(e.target.value);
  if (isGlow(selected.userData.part)) selected.material.emissive.set(e.target.value);
};
$("pColor").onchange = () => { edited(); renderList(); };
$("pMat").onchange = (e) => {
  if (!selected) return;
  const m = selected, p = m.userData.part;
  p.material = e.target.value;
  m.material.dispose(); m.material = material(p); m.geometry = geometry(p);
  m.castShadow = p.material !== "glass" && !isGlow(p); m.receiveShadow = !isGlow(p);
  if (blueprint) applyBlueprint();
  edited();
};
$("name").onchange = (e) => { if (design) { design.title = e.target.value.trim() || "Design"; design.renamed = true; commit(); } };

/* ------------------------------------------------------------------ panels */
function tab(name) {
  document.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $("library").hidden = name !== "library"; $("parts").hidden = name !== "parts";
}
document.querySelectorAll("[data-tab]").forEach((b) => b.onclick = () => { tab(b.dataset.tab); if (b.dataset.tab === "library") renderSaved(); });

function el(tagName, props = {}, ...kids) { const e = Object.assign(document.createElement(tagName), props); e.append(...kids); return e; }
const EYE = '<svg viewBox="0 0 24 24"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
function eye(list) {
  const hidden = list.every((m) => m.userData.part.hidden);
  const b = el("button", { className: "eye" + (hidden ? " off" : ""), innerHTML: EYE, title: hidden ? "Show" : "Hide" });
  b.onclick = (e) => { e.stopPropagation(); list.forEach((m) => { if (hidden) delete m.userData.part.hidden; else m.userData.part.hidden = true; }); if (list.includes(selected)) select(null); commit(); renderList(); };
  return b;
}
const open = new Set();
function renderList() {
  const groups = new Map();
  meshes.forEach((m) => { const g = m.userData.part.group; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(m); });
  $("list").replaceChildren(...[...groups].map(([name, list]) => {
    const swatch = (m) => el("i", { style: `background:${m.userData.part.color}` });
    const byName = new Map();
    list.forEach((m) => { const n = m.userData.part.name; if (!byName.has(n)) byName.set(n, []); byName.get(n).push(m); });
    const rows = [...byName].map(([n, same]) => {
      const r = el("div", { className: "row" + (same.includes(selected) ? " sel" : "") }, swatch(same[0]), el("span", { textContent: n }), el("small", { textContent: same.length > 1 ? `×${same.length}` : "" }), eye(same));
      r.dataset.i = same.map((m) => meshes.indexOf(m)).join(",");
      r.onclick = () => select(same[(same.indexOf(selected) + 1) % same.length]);  // click again for the next copy
      return r;
    });
    const kids = el("div", { className: "kids", hidden: !open.has(name) }, ...rows);
    const head = el("div", { className: "row" }, swatch(list[0]), el("span", { textContent: name }), el("small", { textContent: list.length }), eye(list));
    head.onclick = () => { kids.hidden = !kids.hidden; if (kids.hidden) open.delete(name); else open.add(name); };
    return el("div", { className: "group" }, head, kids);
  }));
  $("count").textContent = meshes.length || "";
}

let tuneTimer = 0, tuneRun = 0;
function renderTune() {
  const t = templates.find((x) => x.name === design?.template);
  $("tuneBox").hidden = !t || !design.params;
  if (!t || !design.params || $("tune").contains(document.activeElement) && $("tune").dataset.for === t.name) return;
  $("tune").dataset.for = t.name;
  $("tune").replaceChildren(...Object.entries(t.params).map(([k, s]) => {
    const value = design.params[k], id = `t_${k}`, field = el("div", { className: "field" }, el("label", { htmlFor: id, textContent: s.label }));
    let input;
    if (s.type === "num") {
      const out = el("output", { textContent: value });
      input = el("input", { type: "range", min: s.min, max: s.max, step: s.step }); input.value = value;
      input.addEventListener("input", () => { out.textContent = input.value; });
      field.append(out);
    } else if (s.type === "color") { input = el("input", { type: "color" }); input.value = value; }
    else if (s.type === "bool") input = el("input", { type: "checkbox", checked: value });
    else { input = el("select", {}, ...s.options.map((o) => new Option(o[0].toUpperCase() + o.slice(1), o))); input.value = value; }
    input.id = id;
    input.addEventListener("input", () => {
      const v = s.type === "bool" ? input.checked : s.type === "num" ? parseFloat(input.value) : input.value;
      if (design.edited) toast("Your own edits were replaced. Undo brings them back.");
      design.params = { ...design.params, [k]: v };
      clearTimeout(tuneTimer);
      tuneTimer = setTimeout(retune, 60);
    });
    field.append(input);
    return field;
  }));
}
async function retune() {
  const run = ++tuneRun, name = design.template, title = design.title, params = design.params;
  const d = await api.from_template(name, params);
  if (run !== tuneRun || design.template !== name) return;  // a newer value is already on its way
  if (design.renamed) Object.assign(d, { title, renamed: true });
  show(d, { reframe: false, fly: false });
  fitScale(); renderDims();
}

function renderPlan() {
  const steps = (design?.steps || []).map((s) => typeof s === "string" ? { text: s, groups: [] } : s);
  $("planBox").hidden = !steps.length;
  $("play").hidden = !steps.some((s) => s.groups.length);
  $("steps").replaceChildren(...steps.map((s, i) => {
    const b = el("button", { className: i < step ? "done" : i === step ? "now" : "" }, el("span", { textContent: s.text }));
    b.onclick = () => { stopPlay(); goStep(step === i ? -1 : i); };
    return el("li", {}, b);
  }));
}
function goStep(i) {  // show the model as it looks after step i (-1 = finished)
  const before = new Set(meshes.filter(built)); step = i;
  meshes.forEach((m) => { if (built(m) && !before.has(m)) m.userData.fly = performance.now() + Math.random() * 250; });
  if (selected && !built(selected)) select(null);
  renderPlan();
}
function built(m) {
  if (step < 0) return true;
  const steps = design.steps, g = m.userData.part.group, when = steps.findIndex((s) => s.groups?.includes(g));
  return when === -1 || when <= step;
}
function stopPlay() { clearTimeout(playing); playing = 0; $("play").textContent = "Play"; }
$("play").onclick = () => {
  if (playing) { stopPlay(); goStep(-1); return; }
  select(null); setExploded(false); step = -0.5; goStep(0); $("play").textContent = "Stop";
  const next = () => { if (step + 1 < design.steps.length) { goStep(step + 1); playing = setTimeout(next, 1700); } else { stopPlay(); goStep(-1); } };
  playing = setTimeout(next, 1700);
};

const SHAPES = { box: [.5, .5, .5], cylinder: [.25, .5, .25], sphere: [.25, .25, .25], cone: [.25, .5, .25], torus: [.25, .06, 0], capsule: [.12, .5, .12], wedge: [.5, .3, .5], pyramid: [.5, .5, .5] };
$("adds").append(...Object.entries(SHAPES).map(([shape, size]) => {
  const b = el("button", { textContent: shape[0].toUpperCase() + shape.slice(1) });
  b.onclick = () => {
    const k = meshes.length ? VIEW / unit * 0.35 : 1, box = modelBox(), s = size.map((v) => +(v * k).toFixed(4));
    const h = shape === "sphere" ? s[1] : shape === "torus" ? s[0] + s[1] : s[1] / 2;
    addPart({ name: `New ${shape}`, group: "My parts", shape, size: s, position: [0, +((box.isEmpty() ? 0 : box.max.y) + h).toFixed(4), 0], rotation: [0, 0, 0], color: "#29d3ff", material: "plastic" });
  };
  return b;
}));
$("pMat").append(...Object.keys(MATS).map((m) => new Option(m === "emissive" ? "Glowing" : m[0].toUpperCase() + m.slice(1), m)));

/* ------------------------------------------------------------------ view buttons */
document.querySelectorAll("[data-mode]").forEach((b) => b.onclick = () => setMode(b.dataset.mode));
function setMode(mode) { gizmo.setMode(mode); document.querySelectorAll("[data-mode]").forEach((x) => x.classList.toggle("on", x.dataset.mode === mode)); }
$("snap").onclick = () => {
  const on = $("snap").classList.toggle("on"), grain = 10 ** Math.floor(Math.log10(VIEW / unit / 20));
  gizmo.setTranslationSnap(on ? grain : null); gizmo.setRotationSnap(on ? 15 * RAD : null); gizmo.setScaleSnap(on ? 0.1 : null);
  toast(on ? `Snapping to ${grain} m and 15°` : "Free movement");
};
function setSpin(on) { orbit.autoRotate = on; $("spin").classList.toggle("on", on); }
$("spin").onclick = () => setSpin(!orbit.autoRotate);

function setExploded(on) {
  exploded = on; $("explode").classList.toggle("on", on);
  const middle = modelBox().getCenter(new THREE.Vector3()), groups = new Map(), v = new THREE.Vector3();
  meshes.forEach((m) => { const g = m.userData.part.group, e = groups.get(g) || { sum: new THREE.Vector3(), n: 0 }; e.sum.add(v.fromArray(m.userData.part.position)); e.n++; groups.set(g, e); });
  meshes.forEach((m) => {
    m.userData.goal.set(0, 0, 0);
    if (!on) return;
    const g = groups.get(m.userData.part.group), c = g.sum.clone().divideScalar(g.n);
    m.userData.goal.copy(c).sub(middle).multiplyScalar(0.75).add(v.fromArray(m.userData.part.position).sub(c).multiplyScalar(0.45));
    m.userData.goal.y = Math.max(m.userData.goal.y, -m.userData.part.position[1] * 0.4);
  });
}
$("explode").onclick = () => setExploded(!exploded);

function applyBlueprint() {
  $("blueprint").classList.toggle("on", blueprint);
  bloom.enabled = !blueprint; ao.enabled = !blueprint && !slow;
  for (const m of meshes) {
    const old = m.userData.solid;
    if (blueprint) {
      if (!old) { m.userData.solid = m.material; m.material = new THREE.MeshBasicMaterial({ color: 0x0b4a66, transparent: true, opacity: 0.14, depthWrite: false }); }
      m.castShadow = false;
    } else if (old) { m.material.dispose(); m.material = old; delete m.userData.solid; m.castShadow = m.userData.part.material !== "glass" && !isGlow(m.userData.part); }
    outline(m, blueprint || m === selected);
    if (blueprint) { m.userData.lines.material.opacity = 0.6; }
  }
}
$("blueprint").onclick = () => { blueprint = !blueprint; applyBlueprint(); };

/* ------------------------------------------------------------------ files */
let toastTimer = 0;
function toast(text) { $("toast").textContent = text; $("toast").classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3600); }

async function save() {
  if (!meshes.length) { toast("There is nothing to save yet."); return; }
  commit();
  try { toast(`Saved to ${await api.save(design)}`); renderSaved(); } catch (e) { toast("Saving failed."); }
}
$("save").onclick = save;
$("openFolder").onclick = () => { $("exportMenu").hidden = true; api.open_folder(); };
$("exportBtn").onclick = (e) => { e.stopPropagation(); $("exportMenu").hidden = !$("exportMenu").hidden; };
addEventListener("click", (e) => { if (!e.target.closest(".menu")) $("exportMenu").hidden = true; });

const base64 = (blob) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.onerror = no; r.readAsDataURL(blob); });
function plainModel() {  // real size, nothing but the visible parts
  const out = new THREE.Group(); out.name = design.title || "Design";
  const groups = new Map();
  for (const m of meshes) {
    const p = m.userData.part;
    if (p.hidden) continue;
    const c = new THREE.Mesh(m.geometry, m.userData.solid || m.material);
    c.name = p.name; c.position.fromArray(p.position); c.rotation.copy(m.rotation); c.scale.copy(m.scale);
    if (!groups.has(p.group)) { const g = new THREE.Group(); g.name = p.group; groups.set(p.group, g); out.add(g); }
    groups.get(p.group).add(c);
  }
  return out;
}
async function exportAs(kind) {
  $("exportMenu").hidden = true;
  if (!meshes.length) { toast("There is nothing to export yet."); return; }
  toast("Exporting...");
  let blob;
  if (kind === "png") {
    gizmoView.visible = false; if (selected && !blueprint) outline(selected, false);
    composer.render();
    blob = await new Promise((ok) => renderer.domElement.toBlob(ok, "image/png"));
    gizmoView.visible = true; if (selected) outline(selected, true);
  } else if (kind === "glb") {
    const { GLTFExporter } = await import("three/addons/exporters/GLTFExporter.js");
    blob = new Blob([await new GLTFExporter().parseAsync(plainModel(), { binary: true })]);
  } else {
    const { STLExporter } = await import("three/addons/exporters/STLExporter.js");
    const model = plainModel(), size = modelBox().getSize(new THREE.Vector3());
    model.scale.setScalar(100 / Math.max(size.x, size.y, size.z)); model.rotation.x = Math.PI / 2;  // printers: millimetres, Z is up
    model.updateMatrixWorld(true);
    blob = new Blob([new STLExporter().parse(model, { binary: true })]);
  }
  return blob;
}
document.querySelectorAll("[data-export]").forEach((b) => b.onclick = async () => {
  try {
    const blob = await exportAs(b.dataset.export);
    if (blob) toast(`Saved to ${await api.export(design.title, b.dataset.export, await base64(blob))}`);
  } catch (e) { console.error(e); toast("Export failed."); }
});

async function renderSaved() {
  const files = (await api.list_designs()) || [];
  $("saved").replaceChildren(...(files.length ? files.map((f) => {
    const b = el("button", { title: f.name }, el("span", { textContent: f.name }), el("small", { textContent: (f.date || "").slice(0, 10) }));
    b.onclick = async () => { try { show(await api.load_design(f.file)); } catch (e) { toast("That file couldn't be opened."); } };
    return b;
  }) : [el("p", { className: "empty", textContent: "Designs you save appear here." })]));
}

let designing = false;
async function ask(change) {
  const text = $("prompt").value.trim();
  if (designing) return;
  if (!text) { $("prompt").focus(); return; }
  if (change && !meshes.length) change = false;
  designing = true; $("loading").hidden = false; $("go").disabled = $("change").disabled = true;
  try {
    if (change) commit();
    const d = await api.redesign(text, change ? design : null);
    if (!d || d.error) toast(d?.error || "That didn't work. Try describing it differently.");
    else { show(d, { reframe: !change, fly: !change }); if (change) { fitScale(); renderDims(); } $("prompt").value = ""; }
  } catch (e) { console.error(e); toast("That didn't work. Try describing it differently."); }
  designing = false; $("loading").hidden = true; $("go").disabled = $("change").disabled = false;
}
$("go").onclick = () => ask(false); $("change").onclick = () => ask(true);
$("prompt").addEventListener("keydown", (e) => { if (e.key === "Enter") ask(e.shiftKey); });

addEventListener("keydown", (e) => {
  const typing = /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) && !["range", "checkbox", "color"].includes(e.target.type), k = e.key.toLowerCase();
  if (e.ctrlKey && k === "s") { e.preventDefault(); save(); return; }
  if (typing) return;
  if (e.ctrlKey && k === "z") { e.preventDefault(); travel(e.shiftKey ? 1 : -1); }
  else if (e.ctrlKey && k === "y") { e.preventDefault(); travel(1); }
  else if (e.ctrlKey && k === "d") { e.preventDefault(); duplicate(); }
  else if (e.ctrlKey) return;
  else if (k === "w") setMode("translate"); else if (k === "e") setMode("rotate"); else if (k === "r") setMode("scale");
  else if (k === "f") look("iso");
  else if (k === "delete" || k === "backspace") removePart(selected);
  else if (k === "escape") select(null);
});

/* ------------------------------------------------------------------ frame loop */
let slow = false, last = performance.now(), slowFrames = 0;
renderer.setAnimationLoop(() => {
  const now = performance.now(), dt = Math.min(100, now - last); last = now;
  // Weak or busy graphics card (a game is running): drop the most expensive effect.
  if (!slow && !document.hidden) { slowFrames = dt > 45 ? slowFrames + 1 : Math.max(0, slowFrames - 0.5); if (slowFrames > 45) { slow = true; ao.enabled = false; renderer.setPixelRatio(1); resize(); } }
  const follow = 1 - Math.exp(-dt / 110);
  for (const m of meshes) {
    const u = m.userData;
    m.visible = !u.part.hidden && built(m) && !(u.fly > now);
    if (m === selected && gizmo.dragging) continue;
    u.offset.lerp(u.goal, follow);
    m.position.fromArray(u.part.position).add(u.offset);
    if (u.fly) {
      const t = (now - u.fly) / 620;
      if (t >= 1) delete u.fly; else if (t > 0) m.position.y += (0.9 / unit) * (1 - t) ** 3;
    }
  }
  if (glide) {
    glide.t = Math.min(1, glide.t + dt / 500);
    const k = 1 - (1 - glide.t) ** 3;
    camera.position.lerpVectors(glide.from, glide.to, k); orbit.target.lerpVectors(glide.tf, glide.tt, k);
    if (glide.t >= 1) glide = null;
  }
  orbit.update(dt / 1000);
  composer.render();
});

/* ------------------------------------------------------------------ start */
window.lab = { load: (d) => show(d), state: () => ({ design, meshes, unit, selected, exploded, slow, camera, orbit, history }), select, exportAs };
buttons();
async function init() {
  api = window.pywebview.api;
  templates = (await api.templates()) || [];
  $("models").replaceChildren(...templates.map((t) => {
    const b = el("button", { textContent: t.label }); b.dataset.name = t.name;
    b.onclick = async () => show(await api.from_template(t.name, {}));
    return b;
  }));
  renderSaved();
  show((await api.get_design()) || (templates.length ? await api.from_template("car", {}) : null));
}
if (window.pywebview?.api) init(); else addEventListener("pywebviewready", init);
