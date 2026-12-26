"""Settings, paths and constants shared by every part of Jarvis."""
import json
import os
import platform
import sys
import threading
import uuid
from pathlib import Path

APP_NAME = "Jarvis"
APP_VERSION = "0.3.0"

# Filled in once the website + Supabase project exist. These are public values
# (the publishable/anon key is meant to ship inside apps; data is protected by RLS).
SUPABASE_URL = "https://cgiqqbibzmmqoquvyzlh.supabase.co"
SUPABASE_KEY = "sb_publishable_jX5Dk3I4xHFm2mPeeyWOJg_Ud83QuK9"
WEBSITE_URL = "https://zytrixdeveloper.github.io/JarvisProject"
GITHUB_REPO = "ZytrixDeveloper/JarvisProject"  # updates come from this repo's GitHub Releases

DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "Jarvis"
MODELS_DIR = DATA_DIR / "models"  # models downloaded later, e.g. the bigger AI
FROZEN = getattr(sys, "frozen", False)
# The AI engine and models that come with Jarvis: next to Jarvis.exe, or vendor/ai when running from source.
BUNDLED_AI = Path(sys.executable).parent / "ai" if FROZEN else Path(__file__).resolve().parents[2] / "vendor" / "ai"
SETTINGS_FILE = DATA_DIR / "settings.json"
SESSION_FILE = DATA_DIR / "session.bin"
MEMORY_FILE = DATA_DIR / "memory.json"
REMINDERS_FILE = DATA_DIR / "reminders.json"
LOG_FILE = DATA_DIR / "jarvis.log"
SCREENSHOT_DIR = Path.home() / "Pictures" / "Jarvis"

for _d in (DATA_DIR, MODELS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

def resource_path(rel: str) -> Path:
    """Path to a bundled file, both when running from source and from the EXE."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


DEFAULTS = {
    "address_as": "sir",
    "model": "qwen3.5-4b",
    "context_size": 8192,
    "voice": "en-GB-RyanNeural",
    "voice_rate": "+4%",
    "voice_enabled": True,
    "wake_sensitivity": 0.5,
    "whisper_model": "small",
    "language": "auto",
    "camera_index": 0,
    "show_orb": True,
    "game_mode": True,
    "quiet_in_calls": True,
    "orb_position": [],
    "hotkey": "ctrl+alt+j",
    "protected_apps": ["whatsapp"],
    "ask_before_risky": True,
    "show_overlay": True,
    "clap_to_wake": True,
    "show_on_wake": True,
    "home_city": "",
    "start_with_windows": False,
    "device_id": "",
}


# Settings that only work with certain values. Anything else (e.g. the empty speech model that
# old versions could save) falls back to the default.
CHOICES = {
    "model": ("qwen3.5-4b",),
    "whisper_model": ("base", "small", "medium", "base.en", "small.en", "medium.en"),
}


def _valid(key, value) -> bool:
    if key not in DEFAULTS or (key in CHOICES and value not in CHOICES[key]):
        return False
    default = DEFAULTS[key]
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(default, bool) and isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float))
    if key in ("voice", "language", "address_as", "hotkey"):
        return isinstance(value, str) and bool(value.strip())
    return isinstance(value, type(default))


class Settings:
    """JSON-backed settings, safe to use from several threads.

    Only values the user changed are written to disk, so improved defaults in
    new versions still reach existing installs.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._user = {}
        if SETTINGS_FILE.exists():
            try:
                self._user = {k: v for k, v in json.loads(SETTINGS_FILE.read_text("utf-8-sig")).items()
                              if _valid(k, v) and v != DEFAULTS[k]}
            except (OSError, ValueError, AttributeError):
                pass
        if not self._user.get("device_id"):
            self._user["device_id"] = uuid.uuid4().hex
            self.save()

    def __getitem__(self, key):
        with self._lock:
            return self._user.get(key, DEFAULTS.get(key))

    def update(self, values: dict):
        with self._lock:
            for k, v in values.items():
                if k == "device_id" or not _valid(k, v):
                    continue
                if v == DEFAULTS[k]:
                    self._user.pop(k, None)
                else:
                    self._user[k] = v
        self.save()

    def public(self) -> dict:
        with self._lock:
            return {k: self._user.get(k, d) for k, d in DEFAULTS.items() if k != "device_id"}

    def save(self):
        with self._lock:
            tmp = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")  # never leave a half-written file
            tmp.write_text(json.dumps(self._user, indent=2), "utf-8")
            tmp.replace(SETTINGS_FILE)


def device_name() -> str:
    return platform.node() or "Windows PC"
