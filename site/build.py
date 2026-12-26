"""Builds the Netlify website into site/dist.  Run: app/.venv/Scripts/python site/build.py

The two live demos are the app's real pages (app/ui) with a small stand-in for Python in front,
so the website always shows the same HUD and 3D Lab as the app. The 3D Lab demo runs the real
model generator (designer.py) in the visitor's browser through Pyodide."""
import json
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUT = SITE / "dist"
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "tools"))
sys.dont_write_bytecode = True

from jarvis_core import designer  # noqa: E402
from jarvis_core.config import APP_VERSION, DEFAULTS  # noqa: E402
from ui_preview import voice_lists  # noqa: E402

# The first look of each model in the demo: a bit more special than the defaults.
FIRST_LOOK = {"rocket": {"pad": True, "flame": True, "boosters": 2}, "boat": {"sail": True}, "chair": {"kind": "office"},
              "robot": {"pack": True}, "sword": {"glow": True}}


def page(source: str, target: str, scripts: str):
    html = (ROOT / "app" / "ui" / source).read_text("utf-8")
    html = html.replace("<head>", f'<head>\n<meta name="robots" content="noindex">\n{scripts}', 1)
    (OUT / "demo" / target).write_text(html, "utf-8")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(SITE / "src", OUT)
    demo = OUT / "demo"
    for name in ("hud.css", "hud.js", "lab.css", "lab.js"):
        shutil.copy(ROOT / "app" / "ui" / name, demo / name)
    voices, languages = voice_lists()
    settings = {k: v for k, v in DEFAULTS.items() if k not in ("device_id", "ollama_host")}
    ready = {"version": APP_VERSION, "user": None, "accountConfigured": False, "settings": settings, "voices": voices,
             "languages": languages, "hotkey": settings["hotkey"], "installed": True, "micOn": True}
    page("index.html", "hud.html", f"<script>window.READY = {json.dumps(ready)}</script>\n"
         '<script src="hud-demo.js"></script>\n<link rel="stylesheet" href="demo.css">')
    page("lab.html", "lab.html", '<script src="lab-demo.js"></script>\n')
    lab = demo / "lab.html"  # after lab.css, so it wins
    lab.write_text(lab.read_text("utf-8").replace("</head>", '<link rel="stylesheet" href="demo.css">\n</head>', 1), "utf-8")

    py = demo / "jarvis_core"
    py.mkdir()
    for name in ("designer.py", "models3d.py"):
        shutil.copy(ROOT / "app" / "jarvis_core" / name, py / name)
    models = demo / "models"
    models.mkdir()
    (models / "catalogue.json").write_text(json.dumps(designer.catalogue(), separators=(",", ":")), "utf-8")
    for name in designer.TEMPLATES:
        d = designer.from_template(name, FIRST_LOOK.get(name, {}))
        (models / f"{name}.json").write_text(json.dumps(d, separators=(",", ":")), "utf-8")
    index = OUT / "index.html"
    index.write_text(index.read_text("utf-8").replace("{{VERSION}}", APP_VERSION), "utf-8")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"site/dist: {sum(1 for f in OUT.rglob('*') if f.is_file())} files, {size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
