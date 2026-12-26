/* Page behaviour: scroll progress, live demos, release info. The 3D reactor lives in reactor.js. */
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const still = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (v, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));

/* ---------- scroll */
const top_ = $("#top"), hero = $("#hero"), layers = $$(".layers li"), intro = $(".intro"), lines = $$(".lines li"), shots = $(".shots"), bye = $(".bye");
let lastY = scrollY;
function onScroll() {
  const vh = innerHeight, y = scrollY;
  top_.classList.toggle("solid", y > 60);
  top_.classList.toggle("away", y > lastY && y > vh * 0.6);
  if (Math.abs(y - lastY) > 4) lastY = y;
  if (!still.matches) {
    const p = clamp(-hero.getBoundingClientRect().top / (hero.offsetHeight - vh));
    window.heroProgress = p;
    hero.style.setProperty("--p", p.toFixed(4));
    const gone = clamp(p / 0.09);
    intro.style.opacity = 1 - gone;
    intro.style.translate = `0 ${-60 * gone}px`;
    intro.style.visibility = gone >= 1 ? "hidden" : "";
    const at = p < 0.13 || p > 0.955 ? -1 : Math.min(4, Math.floor((p - 0.13) / 0.165));
    window.heroLayer = at;
    layers.forEach((li, i) => { li.classList.toggle("on", i === at); li.classList.toggle("past", at >= 0 ? i < at : p > 0.5); });
  }
  let best = null, near = Infinity;
  for (const li of lines) { const r = li.getBoundingClientRect(), d = Math.abs(r.top + r.height / 2 - vh * 0.5); if (d < near) { near = d; best = li; } }
  for (const li of lines) li.classList.toggle("on", li === best && near < vh * 0.5);
  const s = shots.getBoundingClientRect();
  shots.style.setProperty("--turn", still.matches ? 1 : clamp((vh - s.top) / (vh * 0.75)).toFixed(3));
  const b = bye.getBoundingClientRect();
  bye.style.setProperty("--in", still.matches ? 1 : clamp((vh - b.top) / (vh * 0.42)).toFixed(3));
}
let queued = false;
const queue = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; onScroll(); }); } };
addEventListener("scroll", queue, { passive: true }); addEventListener("resize", queue); onScroll();
$$(".split ul").forEach((ul) => $$("li", ul).forEach((li, i) => li.style.setProperty("--i", i)));
new IntersectionObserver((es, o) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("seen"); o.disconnect(); } }), { threshold: 0.15 }).observe($(".split"));

/* ---------- live demos: loaded when they come near, scaled to fit */
const frames = {};
function mount(id, ideal) {
  const box = $(id), f = { box, ready: false, waiting: [] };
  const fit = () => {
    if (!f.frame) return;
    const w = box.clientWidth, h = box.clientHeight, width = w < 700 ? Math.max(w, 390) : Math.max(w, ideal), k = w / width;
    Object.assign(f.frame.style, { width: `${width}px`, height: `${h / k}px`, transform: `scale(${k})` });
  };
  f.load = () => {
    if (f.frame) return;
    f.frame = Object.assign(document.createElement("iframe"), { src: box.dataset.src, title: box.dataset.title });
    f.frame.allow = "fullscreen; autoplay";
    box.append(f.frame); fit();
  };
  f.send = (msg) => { f.load(); if (f.ready) f.frame.contentWindow.postMessage(msg, location.origin); else f.waiting.push(msg); };
  new ResizeObserver(fit).observe(box);
  new IntersectionObserver((es, o) => { if (es.some((e) => e.isIntersecting)) { f.load(); o.disconnect(); } }, { rootMargin: "700px" }).observe(box);
  return f;
}
frames.hud = mount("#hud", 1280); frames.lab = mount("#labframe", 1200);
new IntersectionObserver((es, o) => { if (es.some((e) => e.isIntersecting)) { frames.hud.send({ start: true }); o.disconnect(); } }, { threshold: 0.35 }).observe($("#hud"));
addEventListener("message", (e) => {
  if (e.origin !== location.origin) return;
  const f = frames[e.data.ready];
  if (f) { f.ready = true; f.box.classList.add("live"); f.waiting.splice(0).forEach((m) => f.frame.contentWindow.postMessage(m, location.origin)); }
  if (e.data.done) $$(".says .on").forEach((b) => b.classList.remove("on"));
  if (e.data.lab) pick(e.data.lab, true);
});
const keepInView = (el) => { const r = el.getBoundingClientRect(); if (r.bottom > innerHeight + 80) scrollTo({ top: scrollY + r.top - Math.max(90, (innerHeight - r.height) / 2), behavior: still.matches ? "auto" : "smooth" }); };
$$("[data-say]").forEach((b) => b.onclick = () => { $$("[data-say]").forEach((x) => x.classList.toggle("on", x === b)); frames.hud.send({ say: b.dataset.say }); keepInView($("#hud")); });
function pick(name, quiet) { $$("[data-lab]").forEach((x) => x.classList.toggle("on", x.dataset.lab === name)); frames.lab.send({ lab: name }); if (!quiet) keepInView($("#labframe")); }
$$("[data-lab]").forEach((b) => b.onclick = () => pick(b.dataset.lab));
$("[data-lab=car]").classList.add("on");
$("#sound").onclick = (e) => { const on = e.target.getAttribute("aria-pressed") !== "true"; e.target.setAttribute("aria-pressed", on); e.target.textContent = on ? "Voice on" : "Voice off"; frames.hud.send({ sound: on }); };
if (!window.speechSynthesis) $("#sound").remove();

/* ---------- which version do the download buttons really give you? */
const older = (a, b) => { const [x, y] = [a, b].map((v) => v.replace(/^v/, "").split(".").map(Number)); for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0); return false; };
fetch("https://api.github.com/repos/ZytrixDeveloper/JarvisProject/releases/latest").then((r) => r.ok ? r.json() : Promise.reject()).then((rel) => {
  const file = rel.assets?.find((a) => a.name === "Jarvis-Setup.exe"), mb = file ? `, ${Math.round(file.size / 1e6)} MB` : "";
  let text = `Version ${rel.tag_name.replace(/^v/, "")} for Windows 10 and 11${mb}.`;
  if (older(rel.tag_name, window.SITE_VERSION)) text += ` The new 3D Lab, installer and built-in AI shown here come with ${window.SITE_VERSION}. Jarvis offers the update as soon as it is out.`;
  $$("[data-before]").forEach((el) => { el.hidden = !older(rel.tag_name, el.dataset.before); });  // steps that only old versions need
  $$("[data-release]").forEach((el) => { el.textContent = text; });
}).catch(() => {});
