"""Everything Jarvis can do on the PC.

Every method marked with @tool becomes a function the AI can call. Its docstring
and type hints are turned into the JSON schema the model sees, so keep them short
and clear. Risky tools ask the user through ctx.confirm() before doing anything.
"""
import ctypes
import datetime as dt
import difflib
import fnmatch
import inspect
import io
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser
import winreg
from ctypes import wintypes
from pathlib import Path

import psutil
import requests

from . import designer, safety, screen, spotify
from .config import MEMORY_FILE, REMINDERS_FILE, SCREENSHOT_DIR
from .reminders import Reminders, write_json

log = logging.getLogger("jarvis.tools")

NO_WINDOW = 0x08000000
user32 = ctypes.windll.user32
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis/0.3"}
MAX_RESULT = 3000  # characters of a tool result the AI gets to see


class ToolError(Exception):
    """A failure the model should hear about in plain words."""


def tool(**enums):
    def mark(fn):
        fn._is_tool = True
        fn._enums = enums
        return fn
    return mark


# ---------------------------------------------------------------- schema helpers

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _schema(fn) -> dict:
    doc = inspect.getdoc(fn) or ""
    summary, _, args_doc = doc.partition("Args:")
    arg_help = {}
    for line in args_doc.splitlines():
        m = re.match(r"\s*(\w+):\s*(.+)", line)
        if m:
            arg_help[m.group(1)] = m.group(2).strip()
    props, required = {}, []
    for p in inspect.signature(fn).parameters.values():
        prop = {"type": _JSON_TYPES.get(p.annotation, "string"), "description": arg_help.get(p.name, "")}
        if p.name in fn._enums:
            prop["enum"] = fn._enums[p.name]
        props[p.name] = prop
        if p.default is inspect.Parameter.empty:
            required.append(p.name)
    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": " ".join(summary.split()),
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


def _coerce(value, annotation):
    if annotation is int:
        return int(float(value))
    if annotation is float:
        return float(value)
    if annotation is bool:
        return value if isinstance(value, bool) else str(value).lower() in ("true", "1", "yes")
    return value if isinstance(value, str) else json.dumps(value) if isinstance(value, (dict, list)) else str(value)


# ---------------------------------------------------------------- windows helpers

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WM_CLOSE = 0x0010


def _is_cloaked(hwnd) -> bool:
    cloaked = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    except OSError:
        return False
    return bool(cloaked.value)


def visible_windows():
    """[(hwnd, title, pid)] of real, visible top-level windows."""
    out = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not _is_cloaked(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if buf.value not in ("Program Manager", "Windows Input Experience"):
                    out.append((hwnd, buf.value, pid.value))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _proc_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name().lower().removesuffix(".exe")
    except (psutil.Error, OSError):
        return ""


def bring_to_front(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)  # tap Alt so Windows allows the focus change
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)


class FocusTracker(threading.Thread):
    """Remembers the last window the user used that isn't Jarvis, so typing goes there."""

    def __init__(self):
        super().__init__(daemon=True)
        self.last = None

    def run(self):
        me = os.getpid()
        while True:
            hwnd = user32.GetForegroundWindow()
            if hwnd:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value != me:
                    self.last = hwnd
            time.sleep(0.4)

    def restore(self):
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid() and self.last and user32.IsWindow(self.last):
            if user32.IsIconic(self.last):
                user32.ShowWindow(self.last, 9)  # SW_RESTORE
            user32.SetForegroundWindow(self.last)
            time.sleep(0.3)


_SHELL_FOLDERS = {
    "desktop": "Desktop",
    "documents": "Personal",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "My Pictures",
    "music": "My Music",
    "videos": "My Video",
}


def known_folder(name: str) -> Path:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            value, _ = winreg.QueryValueEx(key, _SHELL_FOLDERS[name])
            return Path(os.path.expandvars(value))
    except OSError:
        return Path.home() / name.capitalize()


def resolve_path(raw: str) -> Path:
    """Turn 'desktop/notes.txt', '~/x', '%USERPROFILE%\\y' or 'notes.txt' into a real path."""
    text = os.path.expandvars(os.path.expanduser(raw.strip().strip('"').strip("'")))
    if not text:
        raise ToolError("No path was given.")
    if text.replace("/", "\\").startswith("\\\\"):  # \\server\share: just touching it sends the login to that server
        raise ToolError("I don't open network addresses. Map it as a drive letter first.")
    path = Path(text)
    if path.is_absolute():
        return path
    first = path.parts[0].lower() if path.parts else ""
    if first in _SHELL_FOLDERS:
        return known_folder(first).joinpath(*path.parts[1:])
    return known_folder("desktop") / path


def designs_folder() -> Path:
    return known_folder("documents") / "Jarvis Designs"


def _check_writable(path: Path):
    if safety.is_system_path(path):
        raise ToolError(f"{path} is a system location, I won't change it.")


def _check_safe_target(path: Path):
    p = path.resolve()
    home = Path.home().resolve()
    if len(p.parts) <= 2 or p == home or p == home / "AppData":
        raise ToolError(f"{p} is too important to touch.")
    if any(p == known_folder(k).resolve() for k in _SHELL_FOLDERS):
        raise ToolError(f"{p} is a main user folder, I won't move or delete it.")
    _check_writable(p)


# ---------------------------------------------------------------- app name tables

APP_ALIASES = {
    "chrome": "google chrome", "edge": "microsoft edge", "vscode": "visual studio code",
    "vs code": "visual studio code", "code": "visual studio code", "files": "file explorer",
    "explorer": "file explorer", "cmd": "command prompt", "calc": "calculator",
    "word": "word", "excel": "excel", "powerpoint": "powerpoint",
}

PROCESS_NAMES = {
    "google chrome": ["chrome"], "chrome": ["chrome"], "microsoft edge": ["msedge"], "edge": ["msedge"],
    "firefox": ["firefox"], "word": ["winword"], "excel": ["excel"], "powerpoint": ["powerpnt"],
    "visual studio code": ["code"], "vs code": ["code"], "vscode": ["code"], "teams": ["ms-teams", "teams"],
    "spotify": ["spotify"], "discord": ["discord"], "steam": ["steam", "steamwebhelper"],
    "file explorer": ["explorer"], "explorer": ["explorer"], "notepad": ["notepad"],
    "calculator": ["calculatorapp"], "settings": ["systemsettings"], "task manager": ["taskmgr"],
    "obs": ["obs64"], "obs studio": ["obs64"], "roblox": ["robloxplayerbeta"], "whatsapp": ["whatsapp", "whatsapp.root"], "telegram": ["telegram"],
}

# Built-in Windows apps by AppID, so they are found whatever language Windows is in.
BUILTIN_APP_IDS = {
    "calculator": "microsoft.windowscalculator", "notepad": "microsoft.windowsnotepad",
    "paint": "microsoft.paint", "camera": "microsoft.windowscamera", "photos": "microsoft.windows.photos",
    "clock": "microsoft.windowsalarms", "alarms": "microsoft.windowsalarms",
    "snipping tool": "microsoft.screensketch", "terminal": "microsoft.windowsterminal",
    "control panel": "microsoft.windows.controlpanel", "microsoft store": "microsoft.windowsstore",
    "store": "microsoft.windowsstore", "file explorer": "microsoft.windows.explorer",
    "xbox": "microsoft.gamingapp", "edge": "msedge", "microsoft edge": "msedge",
}
EXE_FALLBACK = {
    "task manager": "taskmgr.exe", "command prompt": "cmd.exe", "powershell": "powershell.exe",
    "file explorer": "explorer.exe", "notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe",
}

SETTINGS_PAGES = {
    "settings": "ms-settings:", "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth", "display": "ms-settings:display", "sound": "ms-settings:sound",
    "windows update": "ms-settings:windowsupdate", "update": "ms-settings:windowsupdate",
    "apps": "ms-settings:appsfeatures", "battery": "ms-settings:batterysaver", "privacy": "ms-settings:privacy",
    "night light": "ms-settings:nightlight", "background": "ms-settings:personalization-background",
}

# Never closed, whatever the user says (closing these breaks Windows or Jarvis itself).
CRITICAL_PROCESSES = {
    "system", "csrss", "wininit", "winlogon", "services", "lsass", "smss", "svchost", "dwm",
    "fontdrvhost", "sihost", "ctfmon", "searchhost", "startmenuexperiencehost",
    "shellexperiencehost", "runtimebroker", "audiodg", "llama-server", "msedgewebview2",
}

# A browser tab called "Discord" is not the Discord app, and a folder called "Steam" is not Steam.
NOT_BY_TITLE = {"chrome", "msedge", "firefox", "opera", "opera_gx", "brave", "vivaldi", "explorer"}

WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


def _best_match(query: str, names: list[str]):
    """Index of the name that best matches query, or None."""
    q = query.lower().strip()
    lowered = [n.lower() for n in names]
    if q in lowered:
        return lowered.index(q)
    for test in (lambda n: n.startswith(q), lambda n: q in n,
                 lambda n: all(w in n for w in q.split())):
        hits = [i for i, n in enumerate(lowered) if test(n)]
        if hits:
            return min(hits, key=lambda i: len(lowered[i]))
    close = difflib.get_close_matches(q, lowered, n=1, cutoff=0.75)
    return lowered.index(close[0]) if close else None


def _launch(app_id: str):
    """Open an entry of the Start menu, like a click on it. Asks Windows to do it: starting explorer.exe from
    here is something antivirus programs refuse ("Access is denied")."""
    if re.match(r"(https?|steam)://", app_id):
        os.startfile(app_id)
    else:
        os.startfile(f"shell:AppsFolder\\{app_id}")


def _apps_from_shell() -> list[tuple[str, str]]:
    import comtypes
    import comtypes.client
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    items = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
    apps = [(i.Name, i.Path) for i in (items.Item(n) for n in range(items.Count))]
    if not apps:
        raise OSError("the app list is empty")
    return [a for a in apps if a[0] and a[1]]


def _apps_from_powershell() -> list[tuple[str, str]]:
    cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
           "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, encoding="utf-8",
                             errors="replace", timeout=30, creationflags=NO_WINDOW)
        data = json.loads(out.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    data = [data] if isinstance(data, dict) else data
    return [(a["Name"], a["AppID"]) for a in data if a.get("Name")]


# ---------------------------------------------------------------- the toolbox

class Toolbox:
    def __init__(self, settings, ctx):
        self.settings = settings
        self.ctx = ctx
        self.focus = FocusTracker()
        self.focus.start()
        self.spotify = spotify.Spotify(lambda: [(h, t, _proc_name(p)) for h, t, p in visible_windows()], ctx)
        self.share = screen.ScreenFeed(getattr(ctx, "screen_frame", None), ctx.hide_hud, ctx.show_hud)
        self.camera = CameraFeed(settings, getattr(ctx, "camera_frame", None))
        self._apps = None
        self._apps_lock = threading.Lock()
        self.reminders = Reminders(REMINDERS_FILE, self._reminder_due)
        self._tools = {name: getattr(self, name) for name in dir(self)
                       if getattr(getattr(self, name), "_is_tool", False)}

    def schemas(self) -> list:
        return [_schema(fn) for fn in self._tools.values()]

    def run(self, name: str, args: dict) -> str:
        fn = self._tools.get(name)
        if fn is None:
            return f"Error: there is no tool called {name}."
        params = inspect.signature(fn).parameters
        try:
            clean = {k: _coerce(v, params[k].annotation) for k, v in (args or {}).items() if k in params}
            result = fn(**clean)
        except (ToolError, spotify.SpotifyError) as e:
            return f"Error: {e}"
        except PermissionError:
            log.exception("tool %s was refused", name)
            return ("Error: Windows or the antivirus program refused this. The user can allow Jarvis in the antivirus program, "
                    "or do this step by hand.")
        except Exception as e:  # noqa: BLE001 - any failure is reported back to the model
            log.exception("tool %s failed", name)
            return f"Error: {type(e).__name__}: {e}"
        text = str(result)
        if len(text) > MAX_RESULT:
            return f"{text[:MAX_RESULT]}\n[Cut off here: this is only the first part of {len(text)} characters. Tell the user.]"
        return text

    def _protected(self, *names: str) -> str | None:
        for keyword in self.settings["protected_apps"]:
            k = keyword.lower().strip()
            if k and any(k in n.lower() for n in names if n):
                return keyword
        return None

    # ------------------------------------------------------------ apps & windows

    def _start_apps(self, refresh=False):
        """[(name, AppID)] of everything in the Start menu. Asks Windows directly (under a second);
        PowerShell is only the backup because it's slow and some antivirus programs block it."""
        with self._apps_lock:
            if self._apps is None or refresh:
                try:
                    self._apps = _apps_from_shell()
                except Exception:  # noqa: BLE001 - COM trouble
                    log.warning("app list via the shell failed, trying PowerShell", exc_info=True)
                    self._apps = _apps_from_powershell()
            return self._apps

    def _installed_app(self, query: str):
        """(name, AppID) of the installed app that best matches, or None."""
        apps = self._start_apps()
        builtin = BUILTIN_APP_IDS.get(query)
        hit = next((a for a in apps if builtin and builtin in a[1].lower()), None)
        if hit is None:
            i = _best_match(query, [a[0] for a in apps])
            hit = apps[i] if i is not None else None
        return hit

    def _app_windows(self, query: str, app_name: str = ""):
        """[(hwnd, title, process)] of the windows that belong to an app. The process decides; the window
        title only counts for apps whose process has another name (Windows' own Settings, Calculator...)."""
        known, key, me = PROCESS_NAMES.get(query), re.sub(r"[\s.]+", "", query), os.getpid()
        rows = [(h, t, p) for h, t, p in ((h, t, _proc_name(pid)) for h, t, pid in visible_windows() if pid != me)
                if p not in CRITICAL_PROCESSES]

        def same_process(proc):
            if known:
                return proc in known
            return proc == key or (len(key) >= 4 and key in proc) or (len(proc) >= 4 and key.startswith(proc))

        hits = [r for r in rows if same_process(r[2])]
        if hits or not query:
            return hits
        names = [n for n in dict.fromkeys((query, app_name.lower())) if n]
        return [r for r in rows if r[2] not in NOT_BY_TITLE
                and any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", r[1].lower()) for n in names)]

    @tool()
    def open_app(self, name: str) -> str:
        """Open an installed application, game or Windows settings page by name.

        Args:
            name: app name as the user said it, e.g. "chrome", "spotify", "bluetooth settings"
        """
        q = name.lower().strip().removesuffix(" app")
        page = q.removesuffix(" settings").strip()
        if q.endswith("settings") and page in SETTINGS_PAGES or q == "settings":
            os.startfile(SETTINGS_PAGES.get(page, "ms-settings:"))
            return f"Opened {name}."
        q = APP_ALIASES.get(q, q)
        hit = self._installed_app(q)
        if hit is None and q not in EXE_FALLBACK:  # maybe it was installed a moment ago
            self._start_apps(refresh=True)
            hit = self._installed_app(q)
        if hit:
            app_name, app_id = hit
            existing = self._app_windows(q, app_name)
            if existing and app_id.lower() != "microsoft.windows.explorer":
                bring_to_front(existing[0][0])  # don't stack up copies: switch to the one that's open
                return f"{app_name} was already open, so I brought it to the front."
            _launch(app_id)
            return f"Opened {app_name}."
        exe = shutil.which(EXE_FALLBACK.get(q, q)) or shutil.which(q + ".exe")
        if exe:
            os.startfile(exe)  # like a double-click: console programs get a visible window
            return f"Started {name}."
        guesses = difflib.get_close_matches(q, [a[0].lower() for a in self._start_apps()], n=3, cutoff=0.4)
        raise ToolError(f"No app called '{name}' found." + (f" Similar: {', '.join(guesses)}." if guesses else ""))

    @tool()
    def close_app(self, name: str) -> str:
        """Close an application's windows (politely, so it can still ask to save work).

        Args:
            name: app or window name, e.g. "chrome", "notepad", "spotify"
        """
        q = name.lower().strip()
        q = APP_ALIASES.get(q, q)
        if not q:
            raise ToolError("Which app should I close?")
        installed = self._installed_app(q)  # its name in the language Windows runs in, e.g. "Kalkulačka"
        windows = self._app_windows(q, installed[0] if installed else "")
        targets = PROCESS_NAMES.get(q, [re.sub(r"[\s.]+", "", q)])
        running = {p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"]
                   and p.info["name"].lower().removesuffix(".exe") in targets}
        guard = self._protected(q, *running, *(w[1] for w in windows), *(w[2] for w in windows))
        if guard:
            raise ToolError(f"{guard} is on the protected list, so I will not close it.")
        if windows:
            for hwnd, _, _ in windows:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            left, deadline = [w[0] for w in windows], time.time() + 3
            while left and time.time() < deadline:
                time.sleep(0.1)
                left = [h for h in left if user32.IsWindow(h) and user32.IsWindowVisible(h)]
            if left:
                raise ToolError(f"I asked {name} to close, but it is still open. It may be asking to save something.")
            return f"Closed {name} ({len(windows)} window{'s' if len(windows) > 1 else ''})."
        running = {r for r in running if r.lower().removesuffix(".exe") not in CRITICAL_PROCESSES | {"explorer"}}
        if running:
            if not self.ctx.confirm(f"{name} is only running in the background. Force it to quit?"):
                return "The user cancelled."
            failed = [exe for exe in running if subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True,
                                                               creationflags=NO_WINDOW).returncode]
            if failed:
                raise ToolError(f"Windows wouldn't let me close {', '.join(failed)}.")
            return f"Closed {name}."
        raise ToolError(f"'{name}' doesn't seem to be open as an app. If it's a browser tab, I can't close just that tab.")

    @tool()
    def list_open_windows(self) -> str:
        """List the windows/apps that are currently open."""
        me = os.getpid()
        rows = [f"{title} [{_proc_name(pid)}]" for _, title, pid in visible_windows() if pid != me]
        return "\n".join(rows[:30]) or "No open windows."

    # ------------------------------------------------------------ web

    @tool()
    def open_website(self, url: str) -> str:
        """Open a website in the default browser.

        Args:
            url: full URL or a site name like "youtube.com" or "netflix"
        """
        u = url.strip()
        scheme = re.match(r"^([a-z][a-z0-9+.\-]*):(?!\d)", u, re.I)
        if scheme and scheme.group(1).lower() not in ("http", "https"):  # file:, ms-settings:, C:\... can start programs
            raise ToolError("I only open normal http and https websites.")
        if not scheme:
            local = re.match(r"^(localhost|127\.0\.0\.1)(?=[:/]|$)", u, re.I)
            if "." not in u and " " not in u and not local:
                u = f"www.{u}.com"
            u = ("http://" if local else "https://") + u  # programs on this PC rarely have a certificate
        webbrowser.open(u)
        return f"Opened {u}."

    @tool()
    def google_search(self, query: str) -> str:
        """Open a Google search in the browser so the user can look at the results.

        Args:
            query: what to search for
        """
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(query))
        return f"Opened Google results for '{query}'."

    @tool()
    def search_web(self, query: str) -> str:
        """Search the internet and return results as text for you to read and answer from.
        Use for news, facts you are unsure about, prices, scores, anything recent.

        Args:
            query: search query
        """
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        results = DDGS().text(query, max_results=5) or []
        if not results:
            raise ToolError("No results found.")
        return "\n".join(f"{i}. {r.get('title')}: {r.get('body')} ({r.get('href')})"
                         for i, r in enumerate(results, 1))

    @tool()
    def get_news(self, topic: str = "", count: int = 5) -> str:
        """Get the latest news headlines (optionally about a topic) and open the holographic News Hub window.

        Args:
            topic: e.g. "technology", "football", "Slovakia"; empty for top world news
            count: how many headlines (1-10)
        """
        items = fetch_news(topic, max(1, min(10, count)))
        if not items:
            raise ToolError("I couldn't get any news right now.")
        self.ctx.show_news(topic, items)
        return "\n".join(f"- {n['title']} ({n['source']}, {n['age']})" for n in items)

    # ------------------------------------------------------------ memory & reminders

    def memory_facts(self) -> list[str]:
        try:
            facts = json.loads(MEMORY_FILE.read_text("utf-8"))
            return [str(f) for f in facts] if isinstance(facts, list) else []
        except (OSError, ValueError):
            return []

    def _save_memory(self, facts: list[str]):
        write_json(MEMORY_FILE, facts[-60:])

    @tool()
    def remember(self, fact: str) -> str:
        """Save a fact about the user to long-term memory (name, likes, birthday, friends, habits...).
        Use it whenever the user tells you something personal worth keeping.

        Args:
            fact: one short sentence, e.g. "Favourite game is Roblox"
        """
        facts = [f for f in self.memory_facts() if f.lower() != fact.lower()]
        self._save_memory(facts + [fact.strip()])
        return f"Remembered: {fact}"

    @tool()
    def forget(self, about: str) -> str:
        """Delete remembered facts that mention a keyword.

        Args:
            about: keyword, e.g. "birthday"
        """
        if not about.strip():
            raise ToolError("Say what I should forget.")
        facts = self.memory_facts()
        keep = [f for f in facts if about.lower() not in f.lower()]
        self._save_memory(keep)
        return f"Forgot {len(facts) - len(keep)} fact(s) about {about}."

    @tool()
    def set_reminder(self, time: str, message: str) -> str:
        """Remind the user at a clock time (today, or tomorrow if that time has passed).

        Args:
            time: e.g. "18:30", "6pm", "7:15 am"
            message: what to remind about
        """
        m = re.match(r"^\s*(?:at\s+)?(\d{1,2})(?:[:.](\d{2}))?\s*([ap]\.?m\.?)?\s*$", time.lower())
        if not m:
            raise ToolError(f"I couldn't understand the time '{time}'. Use something like 18:30.")
        hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if ampm:
            if not 1 <= hour <= 12:
                raise ToolError(f"'{time}' isn't a valid time.")
            hour = hour % 12 + (12 if ampm.startswith("p") else 0)
        if hour > 23 or minute > 59:
            raise ToolError(f"'{time}' isn't a valid time.")
        now = dt.datetime.now()
        when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when <= now:
            when += dt.timedelta(days=1)
        self.reminders.add(when.timestamp(), message, "reminder")
        return f"Reminder set for {when:%H:%M}{' tomorrow' if when.date() > now.date() else ''}: {message}"

    def _reminder_due(self, item: dict, late: bool):
        who = self.settings["address_as"].capitalize()
        if item["kind"] == "timer":
            text = f"{who}, your {item['text']} is done."
        else:
            text = f"{who}, a reminder: {item['text']}"
        if late:
            text += f" That was for {dt.datetime.fromtimestamp(item['when']):%H:%M}, while I was offline."
        self.ctx.announce(text)

    @tool()
    def list_reminders(self) -> str:
        """List the reminders and timers that are still waiting."""
        now, rows = dt.datetime.now(), []
        for item in self.reminders.all():
            when = dt.datetime.fromtimestamp(item["when"])
            rows.append(f"- {when:%H:%M}{'' if when.date() == now.date() else when.strftime(' on %A')}: {item['text']}")
        return "\n".join(rows) or "There are no reminders or timers."

    @tool()
    def cancel_reminder(self, about: str) -> str:
        """Cancel waiting reminders or timers.

        Args:
            about: a word from the reminder, e.g. "stretch" or "timer"; "all" cancels everything
        """
        if not about.strip():
            raise ToolError("Say which reminder to cancel.")
        gone = self.reminders.cancel(about)
        if not gone:
            raise ToolError(f"There is no reminder or timer about '{about}'.")
        return f"Cancelled: {', '.join(i['text'] for i in gone)}."

    @tool()
    def read_clipboard(self) -> str:
        """Read the text the user has copied (Ctrl+C), e.g. to summarise, translate or explain it."""
        import pyperclip
        text = pyperclip.paste()
        if not text.strip():
            raise ToolError("The clipboard is empty or doesn't contain text.")
        return text

    @tool()
    def play_spotify(self, query: str = "") -> str:
        """Play music in the Spotify app: a song, artist, album, or one of the user's own playlists by name.

        Args:
            query: what to play, e.g. "Blinding Lights The Weeknd", "chill playlist", "liked songs". Empty = continue the music
        """
        return self.spotify.play(query)

    @tool()
    def play_youtube(self, query: str) -> str:
        """Find a video or song on YouTube and play it in the browser.

        Args:
            query: song or video to play
        """
        search = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
        try:
            # The cookie answers YouTube's EU consent page ("reject"), otherwise no videos are listed.
            html = requests.get(search, headers={**HTTP_HEADERS, "Cookie": "SOCS=CAI"}, timeout=8).text
            m = re.search(r'"videoId":"([\w-]{11})"', html)
        except requests.RequestException:
            m = None
        webbrowser.open(f"https://www.youtube.com/watch?v={m.group(1)}" if m else search)
        return f"Playing '{query}' on YouTube." if m else f"Opened YouTube search for '{query}'."

    # ------------------------------------------------------------ system

    @tool()
    def system_status(self) -> str:
        """Get CPU, memory, disk, battery and uptime of this PC."""
        s = stats()
        parts = [f"CPU {s['cpu']}%", f"RAM {s['ram']}% of {s['ram_total']} GB", f"disk C: {s['disk']}% full"]
        if s["battery"] is not None:
            parts.append(f"battery {s['battery']}% ({'charging' if s['plugged'] else 'on battery'})")
        if s.get("gpu") is not None:
            parts.append(f"GPU {s['gpu']}%, VRAM {s['vram']}")
        parts.append(f"uptime {s['uptime']}")
        parts.append(f"{user32.GetSystemMetrics(80)} monitor(s)")  # SM_CMONITORS
        return ", ".join(parts)

    @tool()
    def get_weather(self, city: str = "") -> str:
        """Current weather and today's forecast.

        Args:
            city: only a city the user actually named; leave EMPTY to use the user's own location (never guess one)
        """
        city = city.strip() or self.settings["home_city"]
        lat = lon = None
        label = city or "your location"
        try:
            lat, lon, label = self._locate(city)
        except (requests.RequestException, KeyError, ValueError) as e:
            log.warning("geocoding failed: %s", e)
        if lat is not None:
            try:
                return self._open_meteo(lat, lon, label)
            except (requests.RequestException, KeyError, ValueError) as e:
                log.warning("open-meteo failed (%s), trying wttr.in", e)
        where = f"{lat},{lon}" if lat is not None else city
        w = requests.get(f"https://wttr.in/{urllib.parse.quote(where)}", params={"format": "j1"},
                         headers=HTTP_HEADERS, timeout=10).json()
        c, d = w["current_condition"][0], w["weather"][0]
        return (f"{label}: {c['weatherDesc'][0]['value'].strip().lower()}, {c['temp_C']}°C "
                f"(feels {c['FeelsLikeC']}°C), humidity {c['humidity']}%, wind {c['windspeedKmph']} km/h. "
                f"Today {d['mintempC']}–{d['maxtempC']}°C.")

    def _locate(self, city: str):
        if not city:
            ip = requests.get("https://ipwho.is/", timeout=8).json()
            return ip["latitude"], ip["longitude"], ip.get("city", "your location")
        geo = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                           params={"name": city, "count": 1}, timeout=8)
        geo.raise_for_status()
        results = geo.json().get("results")
        if not results:
            raise ToolError(f"I couldn't find a place called {city}.")
        return results[0]["latitude"], results[0]["longitude"], results[0]["name"]

    def _open_meteo(self, lat: float, lon: float, label: str) -> str:
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 1,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        })
        r.raise_for_status()
        c, d = r.json()["current"], r.json()["daily"]
        return (f"{label}: {WEATHER_CODES.get(c['weather_code'], 'unknown')}, {c['temperature_2m']}°C "
                f"(feels {c['apparent_temperature']}°C), humidity {c['relative_humidity_2m']}%, "
                f"wind {c['wind_speed_10m']} km/h. Today {d['temperature_2m_min'][0]}–{d['temperature_2m_max'][0]}°C, "
                f"rain chance {d['precipitation_probability_max'][0]}%.")

    def _endpoint_volume(self):
        from comtypes import CLSCTX_ALL, CoInitialize
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        try:
            CoInitialize()
        except OSError:
            pass
        speakers = AudioUtilities.GetSpeakers()
        vol = getattr(speakers, "EndpointVolume", None)
        if vol is None:
            iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol = ctypes.cast(iface, ctypes.POINTER(IAudioEndpointVolume))
        return vol

    @tool(action=["set", "up", "down", "mute", "unmute"])
    def volume(self, action: str, amount: int = 10) -> str:
        """Change the PC's sound volume.

        Args:
            action: set, up, down, mute or unmute
            amount: for set: the level 0-100; for up/down: how many percent to change
        """
        try:
            vol = self._endpoint_volume()
            now = round(vol.GetMasterVolumeLevelScalar() * 100)
            if action in ("mute", "unmute"):
                vol.SetMute(1 if action == "mute" else 0, None)
                return f"Sound {action}d."
            target = amount if action == "set" else now + (amount if action == "up" else -amount)
            target = max(0, min(100, target))
            vol.SetMute(0, None)
            vol.SetMasterVolumeLevelScalar(target / 100, None)
            return f"Volume set to {target}%."
        except Exception:  # noqa: BLE001 - fall back to media keys if the audio API fails
            log.exception("pycaw failed, using media keys")
            import pyautogui
            key = {"up": "volumeup", "down": "volumedown", "mute": "volumemute", "unmute": "volumemute"}.get(action)
            if key is None:
                raise ToolError("I can only nudge the volume up or down right now.")
            pyautogui.press(key, presses=1 if "mute" in action else max(1, amount // 2))
            return f"Volume {action}."

    @tool(action=["play", "pause", "next", "previous", "stop"])
    def media_control(self, action: str) -> str:
        """Continue, pause or skip the music or video that is on (Spotify, YouTube, etc.). To play something new use play_spotify or play_youtube.

        Args:
            action: play (continue), pause, next, previous or stop
        """
        media = getattr(self.ctx, "media", None)
        before = media.read() if media else None
        if before is None and action == "play":
            raise ToolError("Nothing is paused that I could continue. Use play_spotify to start music.")
        if before and before["ad"] and action in ("next", "previous"):
            return "Spotify is playing an advertisement (free account), it can't be skipped. The music continues right after it."
        if not self.ctx.media_control(action):  # talk to the player directly; media keys as fallback
            if before and before["app"] == "Spotify" and action in ("next", "previous"):
                raise ToolError("Spotify refused to skip. The free version only allows a few skips an hour.")
            if before and before["playing"] == (action == "play"):
                return f"It is already {'playing' if action == 'play' else 'paused'}."
            import pyautogui
            pyautogui.press({"play": "playpause", "pause": "playpause", "next": "nexttrack",
                             "previous": "prevtrack", "stop": "stop"}[action])
        if not media or action in ("pause", "stop"):
            return {"pause": "Paused.", "stop": "Stopped."}.get(action, f"Done: {action}.")
        for _ in range(8):  # say what is really on now
            time.sleep(0.3)
            now = media.read()
            if now and (action == "play" and now["playing"] or before and now["title"] != before["title"]):
                break
        return f"Now playing: '{now['title']}'" + (f" by {now['artist']}." if now["artist"] else ".") if now else "Done."

    @tool()
    def now_playing(self) -> str:
        """What song or video is playing right now, in which app (Spotify, YouTube, ...), and its progress."""
        info = self.ctx.now_playing()
        if not info:
            return "Nothing is playing right now."
        pos, dur = int(info.get("position") or 0), int(info.get("duration") or 0)
        progress = f", {pos // 60}:{pos % 60:02d} of {dur // 60}:{dur % 60:02d}" if dur else ""
        state = "playing" if info["playing"] else "paused"
        by = f" by {info['artist']}" if info.get("artist") else ""
        return f"{state.capitalize()} in {info['app']}: '{info['title']}'{by}{progress}."

    @tool()
    def call_status(self) -> str:
        """Whether the user is in a call right now and in which app (WhatsApp, Discord, Teams, Zoom, Meet...)."""
        info = self.ctx.call_info()
        if not info.get("in_call"):
            return "No call in progress."
        return f"In a call on {info['app']} ({info['detail']}). The contact's name is only known if the app shows it in its window title."

    @tool()
    def set_brightness(self, level: int) -> str:
        """Set the screen brightness.

        Args:
            level: 0 to 100
        """
        import screen_brightness_control as sbc
        level = max(0, min(100, level))
        sbc.set_brightness(level)
        return f"Brightness set to {level}%."

    @tool(action=["lock", "sleep", "shutdown", "restart", "cancel"])
    def power(self, action: str) -> str:
        """Lock, sleep, shut down or restart the PC, or cancel a pending shutdown.

        Args:
            action: lock, sleep, shutdown, restart or cancel
        """
        if action == "lock":
            user32.LockWorkStation()
            return "PC locked."
        if action == "cancel":
            subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=NO_WINDOW)
            return "Pending shutdown cancelled."
        if not self.ctx.confirm(f"{action.capitalize()} the PC?"):
            return "The user cancelled."
        if action == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=NO_WINDOW)
            return "Going to sleep."
        flag = "/s" if action == "shutdown" else "/r"
        subprocess.run(["shutdown", flag, "/t", "30"], capture_output=True, creationflags=NO_WINDOW)
        return f"{action.capitalize()} in 30 seconds. Say 'cancel shutdown' to stop it."

    @tool()
    def set_timer(self, minutes: float, label: str = "") -> str:
        """Start a countdown timer; Jarvis announces when it's done.

        Args:
            minutes: length in minutes (0.5 = 30 seconds)
            label: what the timer is for, e.g. "pizza"
        """
        if not 0 < minutes <= 7 * 24 * 60:
            raise ToolError("A timer needs a length above zero and up to a week.")
        what = re.sub(r"\s*timer$", "", label.strip(), flags=re.I)
        self.reminders.add(time.time() + minutes * 60, f"{what} timer".strip(), "timer")
        return f"Timer set for {minutes:g} minute(s)."

    # ------------------------------------------------------------ keyboard

    def _target_window(self) -> tuple[str, str]:
        """(process, title) of the window that gets the keys."""
        self.focus.restore()
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        buf = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(hwnd, buf, 300)
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        proc = _proc_name(pid.value)
        return ("run dialog" if proc == "explorer" and cls.value == "#32770" else proc), buf.value

    def _check_typing_target(self, question: str):
        """Typing into a terminal, the Start menu or the Run box can start programs, so ask first."""
        proc, _ = self._target_window()
        if proc in safety.COMMAND_WINDOWS or proc == "run dialog":
            if not self.ctx.confirm(question):
                raise ToolError("The user cancelled.")
            self.focus.restore()

    @tool()
    def type_text(self, text: str) -> str:
        """Type text into the app the user is using (where the cursor is).

        Args:
            text: the exact text to type
        """
        import pyautogui
        import pyperclip
        self._check_typing_target(f"Type this into a command window?\n{text}")
        try:
            old = pyperclip.paste()
        except pyperclip.PyperclipException:
            old = None
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.3)
        if old:
            pyperclip.copy(old)
        return f"Typed {len(text)} characters."

    @tool()
    def press_keys(self, keys: str) -> str:
        """Press a key or keyboard shortcut in the app the user is using.

        Args:
            keys: e.g. "enter", "ctrl+s", "alt+tab", "win+d", "ctrl+shift+esc"
        """
        import pyautogui
        names = {"win": "winleft", "windows": "winleft", "control": "ctrl", "escape": "esc", "return": "enter"}
        combo = [names.get(k.strip().lower(), k.strip().lower()) for k in keys.split("+") if k.strip()]
        unknown = [k for k in combo if k not in pyautogui.KEYBOARD_KEYS]
        if unknown or not combo:
            raise ToolError(f"I don't know the key '{' '.join(unknown) or keys}'.")
        pressed = set(combo)
        proc, title = self._target_window()
        if {"alt", "f4"} <= pressed or ("ctrl" in pressed and pressed & {"w", "q", "f4"}):
            guard = self._protected(proc, title)
            if guard:
                raise ToolError(f"{guard} is on the protected list, so I will not close it.")
        if pressed & {"winleft", "winright"} and pressed & {"r", "x"}:
            if not self.ctx.confirm(f"Press {keys}? It opens a Windows menu that can run commands."):
                return "The user cancelled."
            self.focus.restore()
        elif "enter" in pressed:
            self._check_typing_target("Press Enter in a command window?")
        pyautogui.hotkey(*combo)
        return f"Pressed {keys}."

    # ------------------------------------------------------------ files

    @tool()
    def find_files(self, name: str, folder: str = "") -> str:
        """Search the user's folders (Desktop, Documents, Downloads, Pictures, Music, Videos) for files.

        Args:
            name: part of the file name, or a pattern like "*.pdf"
            folder: optional folder to search instead, e.g. "downloads"
        """
        roots = [resolve_path(folder)] if folder else [known_folder(k) for k in _SHELL_FOLDERS]
        pattern = name.lower()
        wildcard = any(c in pattern for c in "*?")
        skip = {"node_modules", ".git", ".venv", "__pycache__", "appdata", "$recycle.bin"}
        found, deadline = [], time.time() + 6
        for root in dict.fromkeys(roots):
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d.lower() not in skip and not d.startswith(".")]
                for f in filenames + dirnames:
                    fl = f.lower()
                    if fnmatch.fnmatch(fl, pattern) if wildcard else pattern in fl:
                        found.append(os.path.join(dirpath, f))
                if len(found) >= 20 or time.time() > deadline:
                    break
            if len(found) >= 20 or time.time() > deadline:
                break
        return "\n".join(found[:20]) if found else f"No files matching '{name}' found."

    @tool()
    def open_path(self, path: str) -> str:
        """Open a file with its default program, or open a folder in File Explorer.

        Args:
            path: full path, or e.g. "downloads", "desktop/report.pdf"
        """
        p = resolve_path(path)
        if not p.exists():
            raise ToolError(f"{p} does not exist.")
        if p.is_file() and safety.runs_code(p) and not self.ctx.confirm(f"Run {p.name}? It is a program, not a document.\n{p}"):
            return "The user cancelled."
        os.startfile(p)
        return f"Opened {p}."

    @tool()
    def read_file(self, path: str) -> str:
        """Read a text file (notes, code, txt, csv...) so you can summarise or answer about it.

        Args:
            path: path to the file
        """
        p = resolve_path(path)
        if not p.is_file():
            raise ToolError(f"{p} is not a file.")
        with p.open("rb") as f:
            data = f.read(2_000_000)
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return data.decode("utf-16", errors="replace")
        if b"\0" in data[:4000] or data[:5] == b"%PDF-":
            raise ToolError(f"{p.name} isn't a plain text file, so I can't read it. I can open it for you instead.")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:  # older Windows files; cp1250 covers Slovak and Czech
            return data.decode("cp1250", errors="replace")

    @tool()
    def write_file(self, path: str, content: str) -> str:
        """Create a text file with the given content. Relative paths go on the Desktop.

        Args:
            path: e.g. "shopping list.txt" or "documents/notes.md"
            content: the text to put in the file
        """
        p = resolve_path(path)
        _check_writable(p)
        if p.is_dir():
            raise ToolError(f"{p} is a folder.")
        if (safety.runs_code(p) or safety.in_startup(p)) and not self.ctx.confirm(
                f"Create {p.name}? Files like this can run as a program.\n{p}\n\n{content[:600]}"):
            return "The user cancelled."
        if p.exists() and not self.ctx.confirm(f"Overwrite the existing file {p.name}?"):
            return "The user cancelled."
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, "utf-8")
        return f"Saved {p}."

    @tool()
    def create_folder(self, path: str) -> str:
        """Create a folder. Relative paths go on the Desktop.

        Args:
            path: e.g. "school projects" or "documents/invoices"
        """
        p = resolve_path(path)
        _check_writable(p)
        p.mkdir(parents=True, exist_ok=True)
        return f"Created folder {p}."

    @tool()
    def move_file(self, source: str, destination: str) -> str:
        """Move or rename a file or folder.

        Args:
            source: what to move
            destination: new folder, new full path, or just a new name to rename it in place
        """
        src, dst = resolve_path(source), resolve_path(destination)
        bare = destination.strip().strip("\"'")
        if len(Path(bare).parts) == 1 and bare.lower() not in _SHELL_FOLDERS and not dst.is_dir():
            dst = src.with_name(bare)  # "rename notes.txt to ideas.txt" stays in the same folder
        if not src.exists():
            raise ToolError(f"{src} does not exist.")
        _check_safe_target(src)
        _check_writable(dst)
        final = dst / src.name if dst.is_dir() else dst
        if final.exists() and final.resolve() != src.resolve():
            raise ToolError(f"{final} already exists, so I didn't move anything.")
        program = " It can run as a program." if safety.runs_code(final) or safety.in_startup(final) else ""
        if not self.ctx.confirm(f"Move {src.name} to {final}?{program}"):
            return "The user cancelled."
        final.parent.mkdir(parents=True, exist_ok=True)
        moved = shutil.move(str(src), str(dst))
        return f"Moved to {moved}."

    @tool()
    def delete_file(self, path: str) -> str:
        """Delete a file or folder by sending it to the Recycle Bin.

        Args:
            path: what to delete
        """
        from send2trash import send2trash
        p = resolve_path(path)
        if not p.exists():
            raise ToolError(f"{p} does not exist.")
        _check_safe_target(p)
        if not self.ctx.confirm(f"Send {p} to the Recycle Bin?"):
            return "The user cancelled."
        send2trash(str(p))
        return f"Moved {p.name} to the Recycle Bin."

    @tool()
    def run_command(self, command: str, as_admin: bool = False) -> str:
        """Run a PowerShell command and return its output. Only when no other tool can do the job.

        Args:
            command: the PowerShell command
            as_admin: true only if the command needs administrator rights (Windows will show its UAC prompt)
        """
        if safety.is_dangerous(command):
            raise ToolError("That command could damage the system, so it's blocked.")
        if not self.ctx.confirm(f"Run this command{' as administrator' if as_admin else ''}?\n{command}"):
            return "The user cancelled."
        if as_admin:
            return self._run_elevated(command)
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                             capture_output=True, encoding="utf-8", errors="replace", timeout=90,
                             creationflags=NO_WINDOW)
        text = (out.stdout + ("\n" + out.stderr if out.stderr else "")).strip()
        return f"exit code {out.returncode}\n{text[:2500] or '(no output)'}"

    def _run_elevated(self, command: str) -> str:
        """Run via an elevated PowerShell. Windows asks the user (UAC) every time."""
        import base64
        import tempfile
        out_file = os.path.join(tempfile.gettempdir(), f"jarvis_admin_{os.getpid()}.txt")
        script = f"$ErrorActionPreference='Continue'; & {{ {command} }} *> '{out_file}'"
        encoded = base64.b64encode(script.encode("utf-16-le")).decode()
        launcher = ("Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                    f"-ArgumentList '-NoProfile','-EncodedCommand','{encoded}'")
        res = subprocess.run(["powershell", "-NoProfile", "-Command", launcher], capture_output=True,
                             encoding="utf-8", errors="replace", timeout=300, creationflags=NO_WINDOW)
        if res.returncode != 0:
            return "The administrator prompt was declined, so nothing was run."
        try:
            text = Path(out_file).read_text("utf-16", errors="replace").strip()
        except (OSError, UnicodeError):
            text = ""
        finally:
            Path(out_file).unlink(missing_ok=True)
        return f"Ran as administrator.\n{text[:2500] or '(no output)'}"

    @tool()
    def build_project(self, request: str) -> str:
        """Write a complete small software project as real files (website, web game, Python script, tool)
        in Documents/Jarvis Projects and open it.

        Args:
            request: what to build, including every detail the user gave (purpose, style, features)
        """
        name, files = self.ctx.build_code(request)
        folder = known_folder("documents") / "Jarvis Projects" / f"{name}_{dt.datetime.now():%Y%m%d_%H%M%S}"
        for rel, content in files:
            target = (folder / rel).resolve()
            if folder.resolve() not in target.parents:
                continue  # never write outside the project folder
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, "utf-8")
        entry = folder / "index.html"
        os.startfile(entry if entry.exists() else folder)
        return (f"Built '{name}' with {len(files)} files ({', '.join(f for f, _ in files)}) in {folder} "
                f"and opened {'it in the browser' if entry.exists() else 'the folder'}.")

    @tool()
    def design_3d(self, project: str) -> str:
        """Design a detailed 3D model plus a step-by-step build plan for a physical object or project
        (car, house, robot, drone, desk, rocket...) and open it in the 3D Lab, where the user can edit the parts.

        Args:
            project: what to design, including every detail the user gave (size, colour, style)
        """
        design = self.ctx.design(project)
        path = designer.save_design(design, designs_folder())
        self.ctx.open_lab(design)
        return (f"Opened '{design['title']}' in the 3D Lab: {len(design['parts'])} parts, "
                f"{len(design['steps'])} build steps. Saved to {path}.")

    # ------------------------------------------------------------ vision

    def _active_monitor(self, monitors) -> int:
        """Index (1..n) of the monitor showing the window the user last used."""
        rect = wintypes.RECT()
        if self.focus.last and user32.GetWindowRect(self.focus.last, ctypes.byref(rect)):
            cx, cy = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
            for i, m in enumerate(monitors[1:], 1):
                if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                    return i
        return 1

    def _grab_screen(self, monitor: int = -1):
        hidden = self.ctx.hide_hud()
        try:
            mons = screen.monitors()  # [0] = all monitors together, [1..n] = each monitor
            index = self._active_monitor(mons) if monitor < 0 else monitor if monitor < len(mons) else 0
            return screen.grab_area(mons[index])
        finally:
            if hidden:
                self.ctx.show_hud()

    def _find_window(self, name: str):
        """(hwnd, title) of the open window the user means, by app name first, then by window title."""
        q = name.lower().strip().removesuffix(" window").removesuffix(" app").strip()
        q = APP_ALIASES.get(q, q)
        rows = self._app_windows(q)
        if not rows:
            me = os.getpid()
            others = [(h, t, _proc_name(p)) for h, t, p in visible_windows() if p != me]
            i = _best_match(q, [t for _, t, _ in others]) if q else None
            rows = [others[i]] if i is not None else []
        if not rows:
            raise ToolError(f"There is no open window called '{name}'.")
        rows.sort(key=lambda r: r[0] != self.focus.last)  # several: the one used last
        return rows[0][:2]

    def _named_window(self, question: str) -> str:
        """The open app a question is about ("what's wrong in Roblox Studio?"), in case the model didn't fill it in."""
        q, me = question.lower(), os.getpid()
        for _, title, pid in visible_windows():
            app = re.split(r"\s[-–—|]\s", title)[-1].strip()
            if pid != me and len(app) > 4 and re.search(rf"(?<!\w){re.escape(app.lower())}(?!\w)", q):
                return app
        return ""

    def _grab_window(self, hwnd, title):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: back on the screen, without taking the keyboard
            time.sleep(0.6)
        image = screen.grab_window(hwnd)
        if image is None:  # some games only show themselves on the real screen
            bring_to_front(hwnd)
            time.sleep(0.6)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            full = screen.monitors()[0]
            left, top = max(rect.left, full["left"]), max(rect.top, full["top"])
            width = min(rect.right, full["left"] + full["width"]) - left
            height = min(rect.bottom, full["top"] + full["height"]) - top
            if width < 2 or height < 2:
                raise ToolError(f"I can't get a picture of '{title}'.")
            hidden = self.ctx.hide_hud()
            try:
                image = screen.grab_area({"left": left, "top": top, "width": width, "height": height})
            finally:
                if hidden:
                    self.ctx.show_hud()
        return image

    def share_targets(self) -> list[dict]:
        """What can be shared: every monitor and every open window."""
        mons = screen.monitors()[1:]
        me = os.getpid()
        return ([{"id": f"m{i}", "name": "Whole screen" if len(mons) == 1 else f"Monitor {i}"} for i in range(1, len(mons) + 1)]
                + [{"id": f"w{h}", "name": t} for h, t, p in visible_windows() if p != me and _proc_name(p) not in CRITICAL_PROCESSES
                   and "overlay" not in t.lower()][:20])

    def start_share(self, target: str) -> str:
        """target = an id from share_targets."""
        kind, number = target[0], int(target[1:])
        if kind == "m":
            name = "the whole screen" if len(screen.monitors()) == 2 else f"monitor {number}"

            def grab():
                mons = screen.monitors()
                return screen.grab_area(mons[number]) if number < len(mons) else None
        else:
            name = next((t for h, t, _ in visible_windows() if h == number), "")
            if not name:
                raise ToolError("That window was just closed.")
            if user32.IsIconic(number):
                user32.ShowWindow(number, 4)  # SW_SHOWNOACTIVATE: a minimised window has no picture

            def grab():
                return screen.grab_window(number)
        self.camera.stop()
        self.share.start(name, grab)
        return name

    @tool(action=["start", "stop"])
    def share_screen(self, action: str, window: str = "") -> str:
        """Start or stop a live screen share: Jarvis keeps seeing the screen or one window until it is stopped.

        Args:
            action: start or stop
            window: app or window name to share, e.g. "Roblox Studio". Empty = the whole monitor
        """
        if action == "stop":
            return "Stopped looking at the screen." if self.share.stop() else "No screen was being shared."
        if window.strip():
            target = f"w{self._find_window(window)[0]}"
        else:
            target = f"m{self._active_monitor(screen.monitors())}"
        return f"I can now see {self.start_share(target)} live. The user can ask about it any time."

    @tool()
    def look_at_screen(self, window: str = "", question: str = "Describe what is on the screen.", monitor: int = -1) -> str:
        """Look at the user's screen or at one open window and answer a question about it (read errors, describe, help).

        Args:
            window: app, game or window to look at if the user names one, e.g. "Roblox Studio", "Chrome". Empty = the screen
            question: what to find out from the picture
            monitor: -1 = the monitor the user is working on (default), 0 = all monitors, 1/2/3 = that monitor
        """
        shared = self.share.target
        window = window.strip() or self._named_window(question)
        if window:
            hwnd, title = self._find_window(window)
            image, what = self._grab_window(hwnd, title), f"the window \"{title}\""
        elif shared and monitor < 0 and (image := shared[1]()):
            what = shared[0]
        else:
            image, what = self._grab_screen(monitor), "the whole screen"
            front = next((t for h, t, _ in visible_windows() if h == self.focus.last), "")
            if front and monitor < 0:
                what += f", the user is working in \"{front}\""
        picture = screen.jpeg(image, max_side=1600)
        if not shared:
            self.ctx.capture("screen", screen.jpeg(image, 900))
        return f"[{what}] " + self.ctx.vision(f"This picture shows {what}. {question}", picture)

    @tool()
    def look_through_camera(self, question: str = "Describe what you see.") -> str:
        """Look through the webcam and answer a question (identify objects, read text, describe the user).

        Args:
            question: what to find out from the camera image
        """
        import cv2
        from PIL import Image
        frame = self.camera.latest_frame()  # reuse the live view if it's running
        if frame is None:
            cam = cv2.VideoCapture(int(self.settings["camera_index"]), cv2.CAP_DSHOW)
            try:
                if not cam.isOpened():
                    raise ToolError("That camera isn't available. Pick another one in Settings.")
                cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                for _ in range(12):  # let auto-exposure settle
                    ok, f = cam.read()
                    if ok:
                        frame = f
                if frame is None:
                    raise ToolError("The camera didn't return an image.")
            finally:
                cam.release()
        jpeg = screen.jpeg(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        self.ctx.capture("camera", jpeg)
        return self.ctx.vision(question, jpeg)

    @tool()
    def take_screenshot(self, monitor: int = 0) -> str:
        """Save a screenshot to Pictures/Jarvis.

        Args:
            monitor: 0 = all monitors (default), 1/2/3 = that monitor, -1 = the one the user is working on
        """
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        path = SCREENSHOT_DIR / f"screenshot_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
        image = self._grab_screen(monitor)
        image.save(path)
        self.ctx.capture("screen", screen.jpeg(image, 640))
        return f"Screenshot saved to {path}."


# ---------------------------------------------------------------- cameras

def list_cameras() -> list[str]:
    """Camera names in the same order OpenCV's DirectShow indexes them."""
    try:
        from pygrabber.dshow_graph import FilterGraph
        return FilterGraph().get_input_devices()
    except Exception:  # noqa: BLE001
        log.warning("camera list failed", exc_info=True)
        return []


class CameraFeed:
    """Live camera view for the HUD. While it runs, scans reuse its newest frame."""

    def __init__(self, settings, on_frame):
        self.settings = settings
        self.on_frame = on_frame
        self._stop = threading.Event()
        self._thread = None
        self._latest = None
        self._lock = threading.Lock()

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self._stop.is_set() and self._thread:  # still shutting down (e.g. switching cameras)
            self._thread.join(timeout=5)
        if not self.running:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def latest_frame(self):
        with self._lock:
            return None if self._latest is None or not self.running else self._latest.copy()

    def _run(self):
        import base64
        import cv2
        cam = cv2.VideoCapture(int(self.settings["camera_index"]), cv2.CAP_DSHOW)
        try:
            if not cam.isOpened():
                if self.on_frame:
                    self.on_frame(None)
                return
            cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            last, failures = 0.0, 0
            while not self._stop.is_set():
                ok, frame = cam.read()
                if not ok:
                    failures += 1
                    if failures > 60:  # unplugged or taken by another app
                        if self.on_frame:
                            self.on_frame(None)
                        return
                    time.sleep(0.05)
                    continue
                failures = 0
                with self._lock:
                    self._latest = frame
                if self.on_frame and time.time() - last > 0.12:  # ~8 fps preview
                    last = time.time()
                    small = cv2.resize(frame, (480, int(480 * frame.shape[0] / frame.shape[1])))
                    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ok:
                        self.on_frame(base64.b64encode(buf.tobytes()).decode())
        finally:
            cam.release()
            with self._lock:
                self._latest = None


# ---------------------------------------------------------------- news

_live_cache = {}


def live_video_id(channel_id: str):
    """Video ID of a YouTube channel's current live stream (cached 20 min), or None."""
    hit = _live_cache.get(channel_id)
    if hit and time.time() - hit[0] < (1200 if hit[1] else 60):  # "not live" is checked again soon
        return hit[1]
    try:
        # SOCS=CAI is YouTube's "rejected non-essential cookies" answer; without it EU users get a consent page.
        html = requests.get(f"https://www.youtube.com/channel/{channel_id}/live", timeout=12,
                            headers={**HTTP_HEADERS, "Cookie": "SOCS=CAI", "Accept-Language": "en-US,en;q=0.9"}).text
    except requests.RequestException:
        return None
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', html)
    vid = m.group(1) if m and '"isLive":true' in html else None
    _live_cache[channel_id] = (time.time(), vid)
    return vid


def _age(published: str) -> str:
    from email.utils import parsedate_to_datetime
    try:
        delta = dt.datetime.now(dt.timezone.utc) - parsedate_to_datetime(published)
    except (TypeError, ValueError):
        return "recently"
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(1, minutes)} min ago"
    if minutes < 1440:
        return f"{minutes // 60} h ago"
    days = minutes // 1440
    return f"{days} day{'s' if days > 1 else ''} ago"


def fetch_news(topic: str = "", count: int = 8) -> list[dict]:
    """Headlines from Google News RSS (BBC as backup). No API key needed."""
    import xml.etree.ElementTree as ET
    base = "https://news.google.com/rss"
    url = (f"{base}/search?q={urllib.parse.quote_plus(topic)}&hl=en-US&gl=US&ceid=US:en" if topic
           else f"{base}?hl=en-US&gl=US&ceid=US:en")
    sources = [url] + ([] if topic else ["https://feeds.bbci.co.uk/news/world/rss.xml"])
    for src in sources:
        try:
            root = ET.fromstring(requests.get(src, headers=HTTP_HEADERS, timeout=10).content)
        except (requests.RequestException, ET.ParseError):
            log.warning("news source failed: %s", src, exc_info=True)
            continue
        items = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            src_el = item.find("source")
            source = (src_el.text or "").strip() if src_el is not None else ""
            if source and title.endswith(f" - {source}"):
                title = title[: -len(source) - 3]
            src_url = src_el.get("url", "") if src_el is not None else "https://www.bbc.co.uk"
            items.append({"title": title, "source": source or "BBC News",
                          "domain": urllib.parse.urlparse(src_url).netloc,
                          "url": item.findtext("link") or "", "age": _age(item.findtext("pubDate") or "")})
            if len(items) >= count:
                break
        if items:
            return items
    return []


# ---------------------------------------------------------------- live stats for the HUD

_cpu = {"t": 0.0, "value": 0.0}
_cpu_lock = threading.Lock()


def _cpu_percent() -> float:
    """CPU load since the last measurement. Asking twice in a row gives 0% on Windows, so the HUD's
    and the AI's questions share one value that is at most a second old."""
    with _cpu_lock:
        if time.time() - _cpu["t"] > 1:
            fresh = time.time() - _cpu["t"] > 10  # nothing recent to compare with: measure now
            _cpu["value"] = psutil.cpu_percent(interval=0.3 if fresh else None)
            _cpu["t"] = time.time()
        return _cpu["value"]


_gpu_cache = {"t": 0.0, "value": (None, None)}


def _gpu():
    if time.time() - _gpu_cache["t"] > 3:
        _gpu_cache["t"] = time.time()
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                 timeout=3, creationflags=NO_WINDOW).stdout.split("\n")[0].split(",")
            used, total = float(out[1]) / 1024, float(out[2]) / 1024
            _gpu_cache["value"] = (int(out[0]), f"{used:.1f}/{total:.0f} GB")
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            _gpu_cache["value"] = (None, None)
    return _gpu_cache["value"]


def stats() -> dict:
    vm = psutil.virtual_memory()
    bat = psutil.sensors_battery()
    up = int(time.time() - psutil.boot_time())
    gpu, vram = _gpu()
    return {
        "cpu": round(_cpu_percent()),
        "ram": round(vm.percent),
        "ram_total": round(vm.total / 1024 ** 3),
        "disk": round(psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").percent),
        "battery": round(bat.percent) if bat else None,
        "plugged": bool(bat.power_plugged) if bat else None,
        "gpu": gpu,
        "vram": vram,
        "uptime": f"{up // 3600}h {up % 3600 // 60}m",
    }
