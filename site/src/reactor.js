/* The arc reactor of the first section. It has five layers; scrolling pulls them apart and lights them one by one. */
import * as THREE from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const canvas = document.getElementById("reactor"), hero = document.getElementById("hero");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const TAU = Math.PI * 2, CYAN = 0x29d3ff;
const mix = (a, b, t) => a + (b - a) * t, clamp = (v) => Math.min(1, Math.max(0, v)), smooth = (t) => { t = clamp(t); return t * t * (3 - 2 * t); };

const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: false, powerPreference: "high-performance" });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 0.1, 60);
{ // soft lamps for the metal to reflect
  const room = new THREE.Scene();
  room.add(new THREE.Mesh(new THREE.SphereGeometry(20, 24, 12), new THREE.MeshBasicMaterial({ color: 0x0c2431, side: THREE.BackSide })));
  for (const [x, y, z, w, h, power, color] of [[0, 14, 5, 14, 5, 4, 0xe6f7ff], [14, 2, 6, 4, 14, 2.4, 0x9fe4ff], [-13, -2, 8, 4, 12, 1.6, 0x4fc3ff], [0, -12, -6, 16, 3, 1.2, 0x2ba6d8]]) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m);
  }
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(room, 0.03).texture;
}
const lamp = new THREE.PointLight(0x7fe3ff, 7, 14); scene.add(lamp);
function backdrop(x, y) {  // the glow effect needs an opaque picture, so the page's gradient is drawn here too
  const c = Object.assign(document.createElement("canvas"), { width: 512, height: 288 }), d = c.getContext("2d");
  d.fillStyle = "#03090f"; d.fillRect(0, 0, 512, 288);
  const g = d.createRadialGradient(512 * x, 288 * y, 0, 512 * x, 288 * y, 330);
  g.addColorStop(0, "#0f4766"); g.addColorStop(0.4, "#082a3f"); g.addColorStop(0.75, "#041420"); g.addColorStop(1, "#03090f");
  d.fillStyle = g; d.fillRect(0, 0, 512, 288);
  scene.background?.dispose?.();
  scene.background = new THREE.CanvasTexture(c); scene.background.colorSpace = THREE.SRGBColorSpace;
}

/* ---------- parts */
const layer = (z) => { const g = new THREE.Group(); g.userData = { z, glow: [], lit: 0 }; reactor.add(g); return g; };
const reactor = new THREE.Group(); scene.add(reactor);
const steel = (color = 0x6f8794, rough = 0.32) => new THREE.MeshStandardMaterial({ color, metalness: 1, roughness: rough });
const dark = () => steel(0x1c2a34, 0.45);
function glow(g, power = 1.5, color = CYAN) {
  const m = new THREE.MeshStandardMaterial({ color: 0x02141d, emissive: color, emissiveIntensity: power, roughness: 0.5 });
  g.userData.glow.push([m, power]); return m;
}
function block(r0, r1, a0, a1, depth, bevel = 0.012) {
  const s = new THREE.Shape(), n = 24;
  for (let i = 0; i <= n; i++) { const a = mix(a0, a1, i / n); s[i ? "lineTo" : "moveTo"](Math.cos(a) * r1, Math.sin(a) * r1); }
  for (let i = n; i >= 0; i--) { const a = mix(a0, a1, i / n); s.lineTo(Math.cos(a) * r0, Math.sin(a) * r0); }
  return new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: bevel > 0, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: 1 }).translate(0, 0, -depth / 2);
}
const add = (g, geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); g.add(m); return m; };
const ringOf = (n, fn) => { for (let i = 0; i < n; i++) fn((i / n) * TAU, i); };

const ears = layer(0.2), eyes = layer(0.34), brain = layer(0), hands = layer(-0.06), voice = layer(-0.3);
{ // ears: a crown of fine ticks and four little microphones
  add(ears, new THREE.TorusGeometry(1.7, 0.016, 10, 160), glow(ears, 1.9));
  add(ears, new THREE.TorusGeometry(1.52, 0.03, 12, 160), steel());
  const ticks = new THREE.InstancedMesh(new THREE.BoxGeometry(0.1, 0.014, 0.03), glow(ears, 1.1), 120), o = new THREE.Object3D();
  ringOf(120, (a, i) => { const long = i % 10 === 0; o.position.set(Math.cos(a) * (long ? 1.6 : 1.62), Math.sin(a) * (long ? 1.6 : 1.62), 0); o.rotation.z = a; o.scale.set(long ? 1.5 : 0.7, long ? 1.8 : 1, 1); o.updateMatrix(); ticks.setMatrixAt(i, o.matrix); });
  ears.add(ticks);
  ringOf(4, (a) => { a += Math.PI / 4; const x = Math.cos(a) * 1.52, y = Math.sin(a) * 1.52; add(ears, new THREE.SphereGeometry(0.085, 24, 16), dark(), x, y, 0.03); add(ears, new THREE.TorusGeometry(0.085, 0.012, 8, 32), glow(ears, 1.8), x, y, 0.05); });
}
const iris = new THREE.Group();
{ // eyes: a lens with an iris
  add(eyes, new THREE.TorusGeometry(0.62, 0.05, 16, 100), steel(0x8ea6b3, 0.2));
  add(eyes, new THREE.TorusGeometry(0.53, 0.01, 8, 100), glow(eyes, 2.1));
  const lens = add(eyes, new THREE.SphereGeometry(1.1, 48, 24, 0, TAU, 0, 0.56).rotateX(Math.PI / 2).translate(0, 0, -0.93), new THREE.MeshPhysicalMaterial({ color: 0x9fe6ff, transparent: true, opacity: 0.14, roughness: 0.12, metalness: 0, envMapIntensity: 0.7, depthWrite: false }));
  lens.renderOrder = 3;
  ringOf(8, (a) => { const blade = new THREE.Mesh(block(0.3, 0.56, -0.36, 0.36, 0.008, 0), new THREE.MeshStandardMaterial({ color: 0x29404e, metalness: 1, roughness: 0.35, transparent: true, opacity: 0.85 })); const arm = new THREE.Group(); arm.rotation.z = a; blade.rotation.x = 0.16; arm.add(blade); iris.add(arm); });
  eyes.add(iris);
}
const core = new THREE.Group();
{ // brain: ten coils around a glowing core
  add(brain, block(0.6, 1.22, 0, TAU - 0.0001, 0.16), dark());
  add(brain, new THREE.TorusGeometry(1.22, 0.03, 12, 140), steel());
  add(brain, new THREE.TorusGeometry(0.6, 0.022, 12, 100), glow(brain, 1.4));
  ringOf(10, (a) => {
    add(brain, block(0.72, 1.1, a - 0.2, a + 0.2, 0.2), glow(brain, 0.72));
    add(brain, block(0.68, 1.15, a - 0.235, a - 0.2, 0.25), steel(0xb07a3c, 0.3)); add(brain, block(0.68, 1.15, a + 0.2, a + 0.235, 0.25), steel(0xb07a3c, 0.3));
  });
  core.add(new THREE.Mesh(new THREE.IcosahedronGeometry(0.27, 3), glow(brain, 1.9, 0xbff2ff)));
  core.add(new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(0.43, 1)), new THREE.LineBasicMaterial({ color: 0x8be9ff, transparent: true, opacity: 0.75 })));
  brain.add(core);
}
const claws = new THREE.Group();
{ // hands: three clamps that hold everything
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * TAU + 0.3;
    claws.add(new THREE.Mesh(block(1.3, 1.44, a - 0.72, a + 0.72, 0.12), steel(0x5d7683)));
    claws.add(new THREE.Mesh(block(1.345, 1.395, a - 0.5, a + 0.5, 0.15), glow(hands, 1.6)));
    for (const e of [-0.72, 0.72]) claws.add(new THREE.Mesh(block(1.16, 1.5, a + e - 0.07, a + e + 0.07, 0.2), dark()));
  }
  hands.add(claws);
}
{ // voice: a speaker
  add(voice, block(0.3, 1.46, 0, TAU - 0.0001, 0.07), dark());
  for (let i = 0; i < 6; i++) add(voice, new THREE.TorusGeometry(0.42 + i * 0.19, 0.018, 8, 120), glow(voice, 1.2), 0, 0, 0.055);
  add(voice, new THREE.CircleGeometry(0.31, 48), steel(0x33495a, 0.3), 0, 0, 0.02);
  const holes = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.018, 0.018, 0.02, 10).rotateX(Math.PI / 2), glow(voice, 0.9), 60), o = new THREE.Object3D();
  ringOf(60, (a, i) => { const r = 0.515 + (i % 5) * 0.19; o.position.set(Math.cos(a) * r, Math.sin(a) * r, 0.05); o.updateMatrix(); holes.setMatrixAt(i, o.matrix); });
  voice.add(holes);
}
const speaker = voice.children.filter((m) => m.geometry.type === "TorusGeometry");
const order = [ears, eyes, brain, hands, voice], APART = [2.35, 1.2, 0, -1.15, -2.3];

const dust = (() => {
  const n = 420, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { const r = 2 + Math.random() * 6, a = Math.random() * TAU; pos.set([Math.cos(a) * r, (Math.random() - 0.5) * 8, Math.sin(a) * r - 1], i * 3); }
  const p = new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(pos, 3)), new THREE.PointsMaterial({ color: 0x8be9ff, size: 0.022, transparent: true, opacity: 0.5, depthWrite: false }));
  scene.add(p); return p;
})();

/* ---------- drawing */
const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 }));
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(4, 4), 0.42, 0.6, 0.75); composer.addPass(bloom); composer.addPass(new OutputPass());
let ratio = Math.min(devicePixelRatio, 1.75), wide = true;
function resize() {
  const w = canvas.clientWidth, h = canvas.clientHeight; if (!w || !h) return;
  wide = w > 900; backdrop(wide ? 0.68 : 0.5, wide ? 0.48 : 0.32); renderer.setPixelRatio(ratio); renderer.setSize(w, h, false); composer.setPixelRatio(ratio); composer.setSize(w, h);
  camera.aspect = w / h; camera.updateProjectionMatrix();
}
const pointer = { x: 0, y: 0, sx: 0, sy: 0 };
addEventListener("pointermove", (e) => { if (e.pointerType === "mouse") { pointer.x = e.clientX / innerWidth - 0.5; pointer.y = e.clientY / innerHeight - 0.5; } }, { passive: true });

const cam = { yaw: 0, pitch: 0, far: 9, x: 0, y: 0, open: 0, focus: 0 };
let time = 0, last = 0, born = performance.now();
function frame(now, dt) {
  const p = still.matches ? 0 : window.heroProgress || 0, at = still.matches ? -1 : window.heroLayer ?? -1, soft = still.matches ? 1 : 1 - Math.exp(-dt / 170);
  time += dt / 1000;
  const open = smooth((p - 0.03) / 0.12) * (1 - smooth((p - 0.93) / 0.06)), start = still.matches ? 1 : smooth((now - born) / 1700);
  cam.open += (open - cam.open) * soft; cam.focus += ((at < 0 ? 0 : APART[at]) - cam.focus) * soft * 0.7;
  pointer.sx += (pointer.x - pointer.sx) * soft * 0.4; pointer.sy += (pointer.y - pointer.sy) * soft * 0.4;

  // From straight ahead to a three-quarter view, where the layers stand side by side.
  const yaw = mix(-0.28, wide ? -0.98 : -0.9, cam.open) + pointer.sx * 0.4, pitch = mix(0.12, 0.2, cam.open) + pointer.sy * 0.25;
  const far = mix(wide ? 8.6 : Math.max(8.6, 7.4 / camera.aspect), wide ? 13.2 : Math.max(13, 11.4 / camera.aspect), cam.open) + (1 - start) * 5;
  camera.position.set(Math.sin(yaw) * Math.cos(pitch) * far, Math.sin(pitch) * far, Math.cos(yaw) * Math.cos(pitch) * far);
  camera.lookAt(0, 0, 0);
  const seen = Math.tan((camera.fov * Math.PI) / 360) * far;
  // Shift the picture instead of the model: it keeps its perspective and stays clear of the text.
  const dx = wide ? mix(0.36, 0.34, cam.open) : 0, dy = wide ? 0.03 : 0.36;
  camera.setViewOffset(canvas.clientWidth, canvas.clientHeight, -dx * canvas.clientWidth / 2, dy * canvas.clientHeight / 2 * (wide ? -1 : 1), canvas.clientWidth, canvas.clientHeight);

  order.forEach((g, i) => {
    const u = g.userData, on = at === i;
    u.lit += ((on ? 1 : 0) - u.lit) * soft;
    g.position.z = mix(u.z, APART[i], cam.open);
    g.scale.setScalar((1 + 0.13 * u.lit) * mix(0.6, 1, start));
    const level = mix(1, mix(0.25, 1.5, u.lit), at < 0 ? 0 : cam.open) * start;
    for (const [m, power] of u.glow) m.emissiveIntensity += (power * level - m.emissiveIntensity) * soft;
  });
  ears.rotation.z = time * 0.09; claws.rotation.z = -time * 0.16 - cam.open * 0.6 - hands.userData.lit * Math.sin(time * 2.4) * 0.12;
  core.rotation.set(time * 0.5, time * 0.7, 0); core.scale.setScalar(1 + 0.05 * Math.sin(time * 2.2) + 0.12 * brain.userData.lit);
  const look = 0.5 + 0.5 * Math.sin(time * 1.3) * eyes.userData.lit; iris.children.forEach((arm) => { arm.children[0].position.x = 0.07 * look; }); iris.rotation.z = time * 0.12 + look * 0.5;
  speaker.forEach((m, i) => { m.position.z = 0.055 + voice.userData.lit * 0.09 * Math.sin(time * 6 - i * 0.9); });
  reactor.rotation.z = (1 - start) * -1.1; dust.rotation.y = time * 0.02; dust.position.y = p * 3;
  lamp.position.set(0, 0, mix(1.2, cam.focus + 0.8, cam.open));
  composer.render();
}
let running = false, slow = 0;
function loop(now) {
  if (!running) return;
  const dt = Math.min(80, now - last); last = now; frame(now, dt);
  slow = dt > 34 ? slow + 1 : Math.max(0, slow - 0.4);
  if (slow > 50 && ratio > 0.8) { slow = 0; ratio = Math.max(0.75, ratio * 0.72); resize(); }  // weak graphics: fewer pixels, same animation
  requestAnimationFrame(loop);
}
const run = (on) => { on = on && !document.hidden && !still.matches; if (on === running) return; running = on; if (on) { last = performance.now(); requestAnimationFrame(loop); } };
let visible = true;
new IntersectionObserver(([e]) => { visible = e.isIntersecting; run(visible); }).observe(hero);
document.addEventListener("visibilitychange", () => run(visible));
new ResizeObserver(() => { resize(); if (!running) frame(performance.now(), 1000); }).observe(canvas);
canvas.addEventListener("webglcontextlost", () => document.documentElement.classList.remove("has3d"));
resize(); born = performance.now(); frame(born, 16);
document.documentElement.classList.add("has3d");
run(true);
still.addEventListener("change", () => { run(visible); if (still.matches) frame(performance.now(), 1000); });
