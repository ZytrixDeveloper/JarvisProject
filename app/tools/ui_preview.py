"""Dev helper: open the HUD, News Hub and 3D Lab in a normal browser with a fake Python side.
Usage: python tools/ui_preview.py [port]  ->  http://127.0.0.1:5601/index.html (or news.html, lab.html)

Every call the page makes is recorded in window.calls, and window.fake holds the canned answers."""
import ast
import http.server
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis_core.config import APP_VERSION, DEFAULTS  # noqa: E402
from jarvis_core.languages import LANGUAGES  # noqa: E402


def voice_lists():
    """VOICES and LANGUAGES without importing the audio libraries."""
    tree = ast.parse((ROOT / "jarvis_core" / "voice.py").read_text("utf-8"))
    ns = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
          if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "VOICES"}
    return ns["VOICES"], [("auto", "Automatic (the language you speak)")] + [(code, entry[0]) for code, entry in LANGUAGES.items()]


MOCK = """
window.calls = [];
window.fake = {
  ready: () => (__READY__),
  save_settings: (v) => { Object.assign(fake.settings, v); return { settings: fake.settings, warning: "" }; },
  settings: __SETTINGS__,
  list_cameras: () => ["Integrated Webcam", "OBS Virtual Camera"],
  share_targets: () => [{ id: "m1", name: "Whole screen" }, { id: "w1", name: "Deluxe Donations - Roblox Studio" }, { id: "w2", name: "A very long window title that doesn't fit into the panel at all - Google Chrome" }],
  share_screen: () => "",
  initial_topic: () => "",
  load: (t) => Array.from({ length: 6 }, (_, i) => ({ title: `${t || "Top"} headline ${i + 1}`, source: "BBC News", domain: "", url: "https://example.com/" + i, age: "5 min ago" })),
  live_video: () => null,
  get_design: () => null,
  ...Object.fromEntries(["templates", "from_template", "redesign"].map((n) => [n, async (...a) =>
    (await fetch("/designer/" + n, { method: "POST", body: JSON.stringify(a) })).json()])),
  list_designs: () => [{ name: "Red car", file: "car.json", date: "26.12.2026 12:00" }],
  load_design: () => fake.from_template("car", {}),
  export: (title, kind, data) => { fake.exported = [title, kind, data.length]; return `C:/Users/you/Documents/Jarvis Designs/x.${kind}`; },
  save: () => "C:/Users/you/Documents/Jarvis Designs/design.json",
  uninstall: () => "Uninstall only works in the installed Jarvis.",
};
window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => {
  window.calls.push([name, ...args]);
  const f = window.fake[name];
  return JSON.parse(JSON.stringify((typeof f === "function" ? await f(...args) : f) ?? null));
} }) };
"""


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "ui"), **kwargs)

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        """The 3D Lab gets real designs; only the AI is missing."""
        from jarvis_core import designer, models3d
        importlib.reload(models3d)  # edits show up after a page refresh
        importlib.reload(designer)

        def no_ai(*_):
            raise ConnectionError("no AI in the preview")

        args = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name = self.path.rpartition("/")[2]
        try:
            out = {"templates": designer.catalogue, "from_template": designer.from_template,
                   "redesign": lambda text, current=None: designer.design(text, no_ai, current)}[name](*args)
        except Exception as e:  # noqa: BLE001
            out = {"error": str(e)}
        body = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        name = self.path.split("?")[0].lstrip("/") or "index.html"
        page = ROOT / "ui" / name
        if not name.endswith(".html") or "/" in name or not page.exists():
            return super().do_GET()
        voices, languages = voice_lists()
        settings = {k: v for k, v in DEFAULTS.items() if k != "device_id"}
        ready = {"version": APP_VERSION, "user": None, "accountConfigured": False, "settings": settings,
                 "voices": voices, "languages": languages, "hotkey": "ctrl+alt+j", "installed": False, "micOn": True}
        mock = MOCK.replace("__READY__", json.dumps(ready)).replace("__SETTINGS__", json.dumps(settings))
        body = page.read_text("utf-8").replace("<head>", f"<head><script>{mock}</script>", 1).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5601
    print(f"http://127.0.0.1:{port}/index.html")
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
