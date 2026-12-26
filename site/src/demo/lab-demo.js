/* The 3D Lab without the app: ready models come as files; every change runs the app's own Python
   (designer.py) in the browser through Pyodide, loaded only when somebody starts to play. */
(() => {
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
  const get = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(url); return r; });
  const store = { all: () => { try { return JSON.parse(localStorage.getItem("jarvis-lab") || "{}"); } catch { return {}; } } };
  const note = (text) => { const t = document.getElementById("toast"); t.textContent = text; t.classList.add("show"); };
  let python = null, ready = false;

  function startPython() {
    return python ??= (async () => {
      await new Promise((ok, no) => document.head.append(Object.assign(document.createElement("script"), { src: PYODIDE + "pyodide.js", onload: ok, onerror: no })));
      const py = await window.loadPyodide({ indexURL: PYODIDE });
      py.FS.mkdir("/home/pyodide/jarvis_core");
      py.FS.writeFile("/home/pyodide/jarvis_core/__init__.py", "");
      for (const f of ["designer.py", "models3d.py"]) py.FS.writeFile(`/home/pyodide/jarvis_core/${f}`, await (await get(`jarvis_core/${f}`)).text());
      py.runPython(`
import json
from jarvis_core import designer
def no_ai(*_):
    raise ConnectionError("no AI")
def call(name, args):
    a = json.loads(args)
    if name == "from_template":
        return json.dumps(designer.from_template(*a))
    return json.dumps(designer.design(a[0], no_ai, a[1]))
`);
      ready = true;
      const call = py.globals.get("call");
      return (name, ...args) => JSON.parse(call(name, JSON.stringify(args)));
    })().catch((e) => { python = null; throw e; });
  }
  async function compute(name, ...args) {
    if (!ready) note("Warming up the model builder, one moment...");
    const call = await startPython();
    document.getElementById("toast").classList.remove("show");
    return call(name, ...args);
  }
  function download(name, blob) {
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: name });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    return `your downloads: ${name}`;
  }
  const slug = (t) => (t || "design").replace(/[^\w\- ]/g, "").trim().replace(/ /g, "_") || "design";
  const model = async (name) => (await get(`models/${name}.json`)).json();

  const api = {
    templates: async () => (await get("models/catalogue.json")).json(),
    get_design: async () => model(new URLSearchParams(location.search).get("model")?.replace(/[^a-z]/g, "") || "car"),
    from_template: async (name, params) => Object.keys(params || {}).length ? compute("from_template", name, params) : model(name),
    redesign: async (text, current = null) => {
      try { return await compute("design", text, current); }
      catch (e) {
        return { error: /no AI/.test(e.message) ? "This demo has no AI, so it only knows the 13 models in the list. Try: blue SUV with a spoiler. The app can design anything."
          : "The model builder couldn't start. Please check your connection." };
      }
    },
    save: async (d) => { const all = store.all(); all[Date.now()] = d; try { localStorage.setItem("jarvis-lab", JSON.stringify(all)); } catch { return "nowhere: this browser doesn't allow it"; } return "this browser"; },
    list_designs: async () => Object.entries(store.all()).reverse().map(([k, d]) => ({ file: k, name: d.title, date: new Date(+k).toLocaleDateString() })),
    load_design: async (k) => store.all()[k],
    export: async (title, kind, b64) => download(`${slug(title)}.${kind}`, new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))])),
    open_folder: async () => note("Your files are in your browser's downloads."),
    toggle_maximize: async () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.(),
    close: async () => { if (document.fullscreenElement) document.exitFullscreen(); },
  };
  window.pywebview = { api };
  addEventListener("message", async (e) => {
    if (e.origin !== location.origin || !e.data.lab || !/^[a-z]+$/.test(e.data.lab)) return;
    for (let i = 0; i < 100 && !window.lab; i++) await new Promise((r) => setTimeout(r, 100));
    try { window.lab?.load(await model(e.data.lab)); } catch { /* unknown model: keep the current one */ }
  });
  // Get Python ready as soon as somebody touches the Lab, so the first slider already feels instant.
  addEventListener("pointerdown", () => startPython().catch(() => {}), { once: true });
  addEventListener("DOMContentLoaded", () => { document.getElementById("close").style.display = "none"; });
  // Inside the website, scrolling belongs to the page: zoom only after a click into the Lab, and on
  // phones an up/down swipe scrolls while a sideways swipe turns the model.
  const zoom = (on) => { const s = window.lab?.state(); if (s) s.orbit.enableZoom = on; };
  if (parent !== window) {
    const t = setInterval(() => { if (!window.lab) return; clearInterval(t); zoom(false); document.querySelector("#view canvas").style.touchAction = "pan-y"; }, 100);
    addEventListener("pointerdown", (e) => zoom(e.pointerType === "mouse"));
    document.addEventListener("pointerleave", () => zoom(false)); addEventListener("blur", () => zoom(false));
  }
  addEventListener("load", () => parent !== window && parent.postMessage({ ready: "lab" }, location.origin));
})();
