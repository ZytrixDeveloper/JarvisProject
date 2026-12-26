"""Builds Jarvis.exe and the installers.
Usage (from app/):  .venv\\Scripts\\python tools\\build.py            Jarvis-Setup.exe           small: for GitHub and updates
                    .venv\\Scripts\\python tools\\build.py --complete Jarvis-Setup-Complete.exe  everything inside, about 4 GB
                    ... --installer-only                            skip building the app again
"""
import os
import re
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
CONFIG = APP / "jarvis_core" / "config.py"
PYINSTALLER = [
    "--noconfirm", "--clean", "--windowed", "--name", "Jarvis", "--icon", "assets/jarvis.ico",
    "--version-file", "assets/version_info.txt", "--add-data", "ui;ui",
    *(a for name in ("faster_whisper", "ctranslate2", "openwakeword", "onnxruntime", "webview", "sounddevice", "winrt", "screen_brightness_control")
      for a in ("--collect-all", name)),
    *(a for name in ("pystray", "pycaw", "comtypes", "pygrabber") for a in ("--collect-submodules", name)),
    "--collect-data", "edge_tts", "--hidden-import", "wave", "--exclude-module", "tkinter", "jarvis.py"]


def version() -> str:
    return re.search(r'APP_VERSION = "([^"]+)"', CONFIG.read_text("utf-8")).group(1)


def run(args, log_name: str, cwd=APP):
    """Run a program with its output going to a log file; raises with the last lines if it fails."""
    log = ROOT / log_name
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        code = subprocess.run([str(a) for a in args], cwd=cwd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              creationflags=0x08000000).returncode
    if code:
        tail = "\n".join(log.read_text("utf-8", "replace").strip().splitlines()[-8:])
        raise RuntimeError(f"{Path(str(args[0])).name} failed, see {log_name}:\n{tail}")


def build_app():
    run([sys.executable, "assets/make_assets.py"], "dist-assets.log")
    run([sys.executable, "-m", "PyInstaller", *PYINSTALLER], "dist-build.log")


def iscc() -> Path:
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles(x86)", "")):
        exe = Path(base) / ("Programs" if "Local" in base else "") / "Inno Setup 6" / "ISCC.exe"
        if exe.is_file():
            return exe
    raise RuntimeError("Inno Setup 6 is missing. Install it from jrsoftware.org.")


def build_installer(complete=False, test="", out: Path | None = None) -> Path:
    out = out or ROOT / "dist"
    name = f"Jarvis-Setup{'-Complete' if complete else ''}{'-test' if test else ''}.exe"
    args = [iscc(), f"/DAppVersion={version()}", f"/O{out}"] + (["/DFull"] if complete else []) + ([f"/DTest={test}"] if test else [])
    run([*args, ROOT / "installer" / "jarvis.iss"], "dist-iscc.log", cwd=ROOT)
    return out / name


def main():
    complete = "--complete" in sys.argv
    if "--installer-only" not in sys.argv:
        print("building the app...")
        build_app()
    print("building the installer...")
    path = build_installer(complete)
    print(f"done: {path} ({path.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
