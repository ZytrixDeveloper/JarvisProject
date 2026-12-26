"""J.A.R.V.I.S. desktop assistant: start here (python jarvis.py, or the built Jarvis.exe)."""
import ctypes
import logging
import logging.handlers
import sys

from jarvis_core.config import LOG_FILE


def self_test(report: str):
    """Jarvis.exe --selftest file.json: load every part without showing or changing anything (used before publishing)."""
    import importlib
    import json
    import subprocess

    from jarvis_core.config import APP_VERSION, BUNDLED_AI, Settings, resource_path
    out = {"version": APP_VERSION, "tools": 0, "errors": []}

    def check(name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - everything goes into the report
            out["errors"].append(f"{name}: {type(e).__name__}: {e}")

    for name in ("app", "voice", "faster_whisper", "openwakeword.model", "edge_tts", "miniaudio", "cv2", "pycaw.pycaw", "pyautogui", "pyperclip",
                 "keyboard", "send2trash", "mss", "ddgs", "pystray", "webview", "screen_brightness_control", "pygrabber.dshow_graph", "pyttsx3",
                 "winrt.windows.media.control"):
        check(name, lambda n=name: importlib.import_module(f"jarvis_core.{n}" if n in ("app", "voice") else n))

    def tools():
        from jarvis_core import designer
        from jarvis_core.tools import Toolbox
        out["tools"] = len(Toolbox(Settings(), None).schemas())
        designer.from_template("car", {})

    def pages():
        for page in ("index.html", "hud.js", "hud.css", "lab.html", "lab.js", "lab.css", "news.html"):
            if not resource_path(f"ui/{page}").is_file():
                raise FileNotFoundError(page)

    check("tools", tools)
    check("pages", pages)
    exe = BUNDLED_AI / "engine" / "llama-server.exe"
    if exe.is_file():  # it is added by the installer, so not there right after building
        check("engine", lambda: subprocess.run([str(exe), "--version"], check=True, timeout=30, capture_output=True, creationflags=0x08000000))
    with open(report, "w", encoding="utf-8") as f:
        json.dump(out, f)


def main():
    if "--selftest" in sys.argv[:-1]:
        import os
        self_test(sys.argv[sys.argv.index("--selftest") + 1])
        os._exit(0)  # don't wait for background threads
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=2, encoding="utf-8")]
        + ([logging.StreamHandler()] if sys.stderr else []),
    )
    # Only one Jarvis at a time.
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\JarvisHUDSingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS: show the running Jarvis instead
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, "J.A.R.V.I.S.")
        if hwnd:
            user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)  # SW_RESTORE / SW_SHOW
            user32.SetForegroundWindow(hwnd)
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.Assistant")

    from jarvis_core.app import JarvisApp
    # --no-voice: no mic/speech.  --test: no mic/speech and no account lock (for development).
    test = "--test" in sys.argv
    app = JarvisApp(quiet=test or "--no-voice" in sys.argv, require_account=not test)
    app.background = "--background" in sys.argv  # started with Windows: stay in the tray
    if "--say" in sys.argv[:-1]:  # run one command after startup, e.g. --say "system status"
        app.autorun = sys.argv[sys.argv.index("--say") + 1]
    app.run()


if __name__ == "__main__":
    main()
