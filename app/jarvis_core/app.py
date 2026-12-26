"""Wires everything together: HUD window, brain, voice, tools, account and tray."""
import base64
import ctypes
import datetime as dt
import json
import logging
import os
import queue
import secrets
import sys
import threading
import time
import winreg

import webview

from . import tools as tools_mod
from . import designer, live, screen, updater
from .live import MediaWatcher
from .account import Account
from .brain import Brain, SentenceSplitter, clean_reply
from .config import APP_NAME, APP_VERSION, DATA_DIR, FROZEN, Settings, resource_path
from ctypes import wintypes

from .overlay import Overlay, active_work_area, fullscreen_app_active
from .tools import Toolbox
from .languages import typed, windows_language
from .voice import LANGUAGE_CHOICES, VOICES, Voice

log = logging.getLogger("jarvis.app")
user32 = ctypes.windll.user32
WINDOW_TITLE = "J.A.R.V.I.S."

# What the glowing screen overlay says while a tool runs.
TOOL_CAPTIONS = {
    "open_app": "Opening {name}", "close_app": "Closing {name}", "list_open_windows": "Scanning open windows",
    "open_website": "Opening {url}", "google_search": "Searching Google: {query}",
    "search_web": "Searching the web: {query}", "play_youtube": "Playing {query} on YouTube",
    "get_news": "Opening the News Hub", "read_clipboard": "Reading your clipboard",
    "system_status": "Running diagnostics", "get_weather": "Checking the weather", "volume": "Adjusting volume",
    "media_control": "Controlling media playback", "set_brightness": "Adjusting brightness",
    "power": "Power control: {action}", "set_timer": "Setting a timer", "set_reminder": "Setting a reminder",
    "remember": "Saving to memory", "forget": "Updating memory", "type_text": "Typing for you",
    "press_keys": "Pressing {keys}", "find_files": "Searching your files: {name}", "open_path": "Opening {path}",
    "read_file": "Reading {path}", "write_file": "Writing {path}", "create_folder": "Creating folder {path}",
    "move_file": "Moving {source}", "delete_file": "Moving {path} to the Recycle Bin",
    "run_command": "Running a command", "look_at_screen": "Analysing your screen",
    "share_screen": "Screen sharing: {action}", "play_spotify": "Playing {query} in Spotify",
    "look_through_camera": "Scanning through the camera", "take_screenshot": "Taking a screenshot",
    "design_3d": "Designing {project} in the 3D Lab",
    "list_reminders": "Checking your reminders", "cancel_reminder": "Cancelling a reminder", "build_project": "Building {request}",
    "now_playing": "Checking what's playing", "call_status": "Checking your calls",
}


def tool_caption(name, args) -> str:
    template = TOOL_CAPTIONS.get(name, "Working")
    try:
        text = template.format(**{k: str(v)[:40] for k, v in (args or {}).items()})
    except (KeyError, IndexError):
        text = template.split(" {")[0].split(":")[0]
    return f"JARVIS  ·  {text}"


class LabApi:
    """Functions the 3D Lab window's JavaScript can call."""

    def __init__(self, app):
        self._app = app

    def get_design(self):
        return self._app.lab_design

    def templates(self):
        """The ready-made models with their adjustable values. These work without the AI."""
        return designer.catalogue()

    def from_template(self, name, params):
        self._app.lab_design = designer.from_template(name, params or {})
        return self._app.lab_design

    def redesign(self, prompt, current=None):
        """New design from a description, or a changed version when `current` is given."""
        try:
            design = self._app.brain.design(str(prompt), current)
        except Exception as e:  # noqa: BLE001 - shown in the Lab window
            log.exception("design failed")
            offline = not self._app.brain.engine.running()
            return {"error": "The AI isn't running right now. The ready-made models still work."
                    if offline else f"That didn't work: {str(e)[:120]}. Try describing it differently."}
        self._app.lab_design = design
        return design

    def save(self, design):
        path = designer.save_design(design, tools_mod.designs_folder())
        self._app.lab_design = design
        return str(path)

    def list_designs(self):
        return designer.list_designs(tools_mod.designs_folder())

    def load_design(self, file):
        self._app.lab_design = designer.load_design(tools_mod.designs_folder(), str(file))
        return self._app.lab_design

    def export(self, title, kind, data_b64):
        """Save a GLB (Blender, Roblox), STL (3D printing) or PNG made by the Lab."""
        return str(designer.save_export(tools_mod.designs_folder(), title, kind, data_b64))

    def open_folder(self):
        folder = tools_mod.designs_folder()
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def toggle_maximize(self):
        window = self._app.lab_window
        if window is not None:
            (window.restore if self._app.lab_big else window.maximize)()
            self._app.lab_big = not self._app.lab_big

    def close(self):
        self._app.close_lab()


class NewsApi:
    """Functions the News Hub window's JavaScript can call."""

    def __init__(self, app):
        self._app = app

    def initial_topic(self):
        return self._app.news_topic

    def load(self, topic=""):
        return tools_mod.fetch_news(topic or "", 18)

    def live_video(self, channel_id):
        return tools_mod.live_video_id(str(channel_id))

    def open_url(self, url):
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            import webbrowser
            webbrowser.open(url)

    def close(self):
        self._app.close_news_hub()


class Api:
    """Functions the HUD's JavaScript can call (window.pywebview.api.*)."""

    def __init__(self, app):
        self._app = app

    def ready(self):
        a = self._app
        a.ui_ready.set()
        # Show what Windows really does, not what was asked for (antivirus programs can block it).
        a.settings.update({"start_with_windows": autostart_enabled()})
        return {"version": APP_VERSION, "micOn": a.voice.mic_on, "user": a.account.user, "accountConfigured": a.account.configured,
                "settings": a.settings.public(), "voices": VOICES, "languages": LANGUAGE_CHOICES,
                "hotkey": a.settings["hotkey"], "installed": FROZEN}

    def send_text(self, text):
        text = (text or "").strip()
        if text:
            threading.Thread(target=self._app.handle_command, args=(text, "text"), daemon=True).start()

    def mic(self):
        self._app.listen()

    def set_mic(self, on):
        self._app.voice.set_mic(bool(on))

    def stop_speaking(self):
        self._app.cancel()

    def confirm_answer(self, cid, yes):
        self._app.answer_confirm(cid, bool(yes))

    def new_conversation(self):
        self._app.brain.reset()

    def link_account(self):
        self._app.account.start_link(self._app.on_linked)

    def sign_out(self):
        self._app.account.sign_out()
        self._app.emit("account", {"user": None, "required": self._app.account.configured})

    def save_settings(self, values):
        warning = self._app.save_settings(values or {})
        return {"settings": self._app.settings.public(), "warning": warning}

    def open_data_folder(self):
        os.startfile(DATA_DIR)

    def open_url(self, url):
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            import webbrowser
            webbrowser.open(url)

    def refresh_news(self, topic=""):
        threading.Thread(target=self._app.load_news, args=(topic or "",), daemon=True).start()

    def open_news_hub(self):
        self._app.open_news_hub("")

    def check_updates(self):
        threading.Thread(target=self._app.check_updates, args=(True,), daemon=True).start()

    def list_cameras(self):
        return tools_mod.list_cameras()

    def media(self, action):
        if action in ("play_pause", "next", "previous"):
            threading.Thread(target=self._app.media_control, args=(action,), daemon=True).start()

    def camera_live(self, on):
        cam = self._app.toolbox.camera
        if on:
            self._app.toolbox.share.stop()
        cam.start() if on else cam.stop()

    def share_targets(self):
        return self._app.toolbox.share_targets()

    def share_screen(self, target):
        """target = an id from share_targets, or "" to stop. Returns an error text or ""."""
        try:
            self._app.toolbox.start_share(target) if target else self._app.toolbox.share.stop()
        except (tools_mod.ToolError, ValueError, IndexError) as e:
            return str(e)
        return ""

    def open_lab(self):
        self._app.open_lab(self._app.lab_design)

    def uninstall(self):
        return self._app.uninstall()

    def install_update(self):
        threading.Thread(target=self._app.install_update, daemon=True).start()

    def minimize(self):
        self._app.window.minimize()

    def toggle_maximize(self):
        self._app.set_fullscreen(not self._app.fullscreen)

    def close(self):
        self._app.hide_to_tray()

    def quit(self):
        self._app.quit()


class JarvisApp:
    def __init__(self, quiet=False, require_account=True):
        self.quiet = quiet  # --no-voice: no microphone, no speaking (for testing)
        self.settings = Settings()
        self.window = None
        self.news_window = None
        self.news_topic = ""
        self.tray = None
        self.lab_window = None
        self.lab_design = None
        self.lab_big = False
        self._hud = None
        self.fullscreen = False
        self._events = queue.Queue()
        self._tray_hint_shown = False
        self.ui_ready = threading.Event()
        self._busy = threading.Lock()
        self._confirm = None
        self._hud_hidden, self._hud_lock = 0, threading.Lock()
        self.toolbox = Toolbox(self.settings, self)
        self.brain = Brain(self.settings, self.toolbox, self.emit)
        self.background = False  # --background: start hidden in the tray (used by "start with Windows")
        self.voice = Voice(self.settings, self.handle_command, self.emit)
        self.voice.on_wake = self._on_wake
        if quiet:
            self.voice.speak = lambda text: None
        self.overlay = Overlay(self.settings, on_open=self.show_window, on_listen=self.listen,
                               hud_visible=self.hud_shown)
        self.account = Account(self.settings)
        self.account.enabled = require_account
        self.media = MediaWatcher(lambda info: self.emit("now_playing", info or {"none": True}))
        self.call = {"in_call": False}

    def silent_now(self) -> bool:
        """In a call (and the setting is on): reply on screen only, never talk into the call."""
        return bool(self.settings["quiet_in_calls"] and self.call.get("in_call"))

    def _calls_loop(self):
        while True:
            try:
                me = os.getpid()
                windows = [(h, t, tools_mod._proc_name(pid)) for h, t, pid in tools_mod.visible_windows() if pid != me]
                status = live.call_status(windows)
            except Exception:  # noqa: BLE001
                log.debug("call check failed", exc_info=True)
                status = {"in_call": False}
            if status != self.call:
                self.call = status
                self.emit("call", status)
            time.sleep(3)

    def hud_shown(self) -> bool:
        """Cheap check (called 30x a second by the orb): is the HUD on screen and not minimised?"""
        if not self._hud or not user32.IsWindow(self._hud):
            self._hud = user32.FindWindowW(None, WINDOW_TITLE)
        return bool(self._hud) and bool(user32.IsWindowVisible(self._hud)) and not user32.IsIconic(self._hud)

    # ------------------------------------------------------------ events to the HUD

    def emit(self, kind, data=None):
        if kind == "tool" and data and data.get("state") == "run" and self.settings["show_overlay"]:
            self.overlay.show(tool_caption(data["name"], data.get("args")))
        elif kind == "state" and data:
            self.overlay.set_state(data["state"])
        self._events.put({"type": kind, **(data or {})})

    def _pump(self):
        self.ui_ready.wait(30)  # the HUD calls api.ready() once its JavaScript is listening
        while True:
            evt = self._events.get()
            if self.window is None:
                continue
            try:
                self.window.evaluate_js(f"window.hud && window.hud.on({json.dumps(evt)})")
            except Exception:  # noqa: BLE001 - window may be closing
                log.debug("evaluate_js failed", exc_info=True)

    def _stats_loop(self):
        while True:
            try:
                self.emit("stats", tools_mod.stats())
            except Exception:  # noqa: BLE001 - a sensor hiccup must not freeze the gauges for good
                log.debug("stats failed", exc_info=True)
            time.sleep(2)

    def load_news(self, topic=""):
        items = tools_mod.fetch_news(topic, 8)
        if items:
            self.show_news(topic, items, open_hub=False)

    def _news_loop(self):
        while True:
            try:
                self.load_news()
            except Exception:  # noqa: BLE001 - offline etc., try again later
                log.warning("news refresh failed", exc_info=True)
            self.load_weather()
            time.sleep(15 * 60)

    def load_weather(self):
        try:
            self.emit("weather", {"text": self.toolbox.get_weather("")})
        except Exception as e:  # noqa: BLE001
            log.warning("weather refresh failed", exc_info=True)
            if isinstance(e, tools_mod.ToolError):  # e.g. a misspelled home city
                self.emit("weather", {"text": str(e)})

    # ------------------------------------------------------------ the main command path

    def listen(self):
        """Mic button, hotkey, orb or tray: listen now, dropping whatever Jarvis was busy with."""
        if self._confirm:  # already waiting for a yes or no
            return
        if self._busy.locked():
            self.cancel()
        self.voice.trigger()

    def cancel(self):
        """Esc: stop talking, stop thinking, and count an open question as "no"."""
        self.voice.stop_speaking()
        if self._busy.locked():
            self.brain.cancel()
        if self._confirm:
            self.answer_confirm(self._confirm[0], False)

    def handle_command(self, text, source="text"):
        if self.account.configured and not self.account.user:
            self.emit("notice", {"text": "Link your account first."})
            self.voice.busy(False)
            return
        if not self._busy.acquire(timeout=3 if source == "voice" else 0.2):  # a cancelled request needs a moment
            self.emit("notice", {"text": "Still working on the last request."})
            return
        stream = None
        try:
            self.voice.busy(True)
            if source == "text":  # what he hears is recognised by the ears, what you type here
                self.voice.last_lang = typed(text, self.voice.last_lang, windows_language())
            self.emit("heard", {"text": text, "source": source})
            self.emit("state", {"state": "thinking"})
            # Speak while the reply is still streaming in: sentence 1 plays while sentence 2 is made.
            silent = self.quiet or self.silent_now()
            if self.silent_now():
                self.emit("notice", {"text": f"You're in a call on {self.call['app']}, so I'll reply silently."})
            stream = None if silent else self.voice.stream()
            player = threading.Thread(target=stream.play, daemon=True) if stream else None
            if player:
                player.start()
            splitter = SentenceSplitter(stream.add) if stream else None
            streamed = []

            def on_delta(delta):
                streamed.append(delta)
                self.emit("reply_delta", {"text": delta})
                if splitter:
                    splitter.feed(delta)

            reply = self.brain.ask(text, on_delta=on_delta, lang=self.voice.reply_lang())
            self.emit("reply", {"text": reply})
            if stream:
                splitter.flush()
                if reply != "Stopped." and reply not in clean_reply("".join(streamed)):
                    stream.add(reply)  # error messages etc. arrive without streaming
                stream.finish()
                stream = None
                self.emit("state", {"state": "speaking"})
                player.join(timeout=180)
        except Exception:  # noqa: BLE001 - never let one bad request kill the app
            log.exception("command failed")
            self.emit("reply", {"text": "Something went wrong on my side. The details are in the log."})
        finally:
            if stream:  # something went wrong half-way: let the speech threads end
                stream.finish()
            self.overlay.hide()
            self.emit("state", {"state": "idle"})
            self.voice.busy(False)
            self._busy.release()

    # ------------------------------------------------------------ ctx used by tools

    def confirm(self, question: str) -> bool:
        if not self.settings["ask_before_risky"]:
            return True
        cid = secrets.token_hex(4)
        done, result = threading.Event(), {"yes": False}
        self._confirm = (cid, done, result)
        silent = self.quiet or self.silent_now()  # in a call: never talk into it, and never take
        if not self.hud_shown() and not (self.settings["game_mode"] and fullscreen_app_active()):
            self.show_window()                    # a "yes" that was meant for the caller
        self.emit("confirm", {"id": cid, "text": question, "timeout": 0 if not silent else 40, "voice": not silent})
        self.emit("state", {"state": "confirm"})
        if self.settings["show_overlay"]:
            self.overlay.show("JARVIS  ·  Waiting for your confirmation")
        if not silent:
            self.voice.speak(f"{question.splitlines()[0]} Shall I proceed, {self.settings['address_as']}?", lang="en")
            self.emit("confirm_timer", {"id": cid, "timeout": 25})  # the countdown starts when he has finished asking

        def by_voice():
            deadline = time.time() + 22
            while not done.is_set() and time.time() < deadline:
                answer = self.voice.ask_yes_no(timeout=deadline - time.time())
                if done.is_set():
                    return
                if answer is not None:
                    result["yes"] = answer
                    done.set()
                elif not self.voice.mic_on or not self.voice.stt_ready:
                    return

        if not silent and not done.is_set():
            threading.Thread(target=by_voice, daemon=True).start()
        done.wait(40 if silent else 25)
        done.set()
        self.voice.cancel_question()
        self._confirm = None
        self.emit("confirm_done", {"id": cid, "yes": result["yes"]})
        self.emit("state", {"state": "thinking"})
        return result["yes"]

    def answer_confirm(self, cid, yes):
        if self._confirm and self._confirm[0] == cid:
            self._confirm[2]["yes"] = yes
            self._confirm[1].set()

    def announce(self, text):
        self.emit("reply", {"text": text, "announce": True})
        if self.silent_now() or self.quiet:
            self.emit("notice", {"text": text})
            return
        threading.Thread(target=self.voice.speak, args=(text, "en"), daemon=True).start()

    def media_control(self, action, app="") -> bool:
        return self.media.control(action, app)

    def now_playing(self):
        return self.media.current

    def call_info(self):
        return self.call

    def camera_frame(self, img):
        self.emit("camera_frame", {"img": img} if img else {"error": "That camera isn't available."})

    def screen_frame(self, frame):
        self.emit("screen_frame", frame)

    def build_code(self, request):
        return self.brain.build_project(request)

    def design(self, project):
        self.emit("state", {"state": "scanning"})
        try:
            return self.brain.design(project)
        finally:
            self.emit("state", {"state": "thinking"})

    def open_lab(self, design):
        self.lab_design = design
        if self.lab_window is not None:
            try:
                self.lab_window.show()
                self.lab_window.restore()
                self.lab_window.evaluate_js(f"window.lab && lab.load({json.dumps(design)})")
                return
            except Exception:  # noqa: BLE001 - window was closed
                self.lab_window = None
        self.lab_big = False
        self.lab_window = webview.create_window(
            "J.A.R.V.I.S. 3D Lab", str(resource_path("ui/lab.html")), js_api=LabApi(self),
            width=1360, height=840, min_size=(900, 600), frameless=True, easy_drag=False,
            background_color="#02070c")
        self.lab_window.events.closed += lambda: setattr(self, "lab_window", None)

    def close_lab(self):
        if self.lab_window is not None:
            window, self.lab_window = self.lab_window, None
            window.destroy()

    def show_news(self, topic, items, open_hub=True):
        self.emit("news", {"topic": topic, "items": items})
        if open_hub:
            self.open_news_hub(topic)

    def open_news_hub(self, topic=""):
        self.news_topic = topic
        if self.news_window is not None:
            try:
                self.news_window.show()
                self.news_window.restore()
                self.news_window.evaluate_js(f"window.newsHub && newsHub.show({json.dumps(topic)})")
                return
            except Exception:  # noqa: BLE001 - window was closed behind our back
                self.news_window = None
        self.news_window = webview.create_window(
            "J.A.R.V.I.S. News Hub", str(resource_path("ui/news.html")), js_api=NewsApi(self),
            width=1040, height=700, min_size=(620, 480), frameless=True, easy_drag=False,
            background_color="#02070c")
        self.news_window.events.closed += lambda: setattr(self, "news_window", None)

    def close_news_hub(self):
        if self.news_window is not None:
            window, self.news_window = self.news_window, None
            window.destroy()

    def capture(self, kind, jpeg):
        self.emit("capture", {"kind": kind, "img": base64.b64encode(jpeg).decode()})

    def vision(self, question, jpeg):
        self.emit("state", {"state": "scanning"})
        try:
            return self.brain.vision(question, jpeg)
        finally:
            self.emit("state", {"state": "thinking"})

    def _hud_hwnd(self):
        me = os.getpid()
        for hwnd, title, pid in tools_mod.visible_windows():
            if pid == me and title == WINDOW_TITLE:
                return hwnd
        return None

    def hide_hud(self) -> bool:
        """Leave the HUD out of screen pictures. It stays visible to the user. Can be nested (live share + one look)."""
        with self._hud_lock:
            hwnd = self._hud_hwnd()
            if not hwnd:
                return False
            self._hud_hidden += 1
            if self._hud_hidden == 1:
                if not screen.invisible(hwnd, True):
                    log.info("the HUD can't be left out of pictures on this PC")
                time.sleep(0.12)  # until Windows has drawn the screen without it
            return True

    def show_hud(self):
        with self._hud_lock:
            self._hud_hidden = max(0, self._hud_hidden - 1)
            hwnd = self._hud_hwnd()
            if not self._hud_hidden and hwnd:
                screen.invisible(hwnd, False)

    # ------------------------------------------------------------ updates

    def check_updates(self, manual=False):
        try:
            self.update_info = updater.check()
        except Exception:  # noqa: BLE001 - offline / GitHub hiccup
            log.warning("update check failed", exc_info=True)
            if manual:
                self.emit("notice", {"text": "Couldn't reach the update server."})
            return
        if self.update_info:
            self.emit("update", self.update_info)
        elif manual:
            self.emit("notice", {"text": f"Jarvis v{APP_VERSION} is up to date."})

    def _update_loop(self):
        time.sleep(20)
        while True:
            self.check_updates()
            time.sleep(6 * 3600)

    def install_update(self):
        info = getattr(self, "update_info", None)
        if not info:
            return
        if not FROZEN:
            self.emit("update_progress", {"error": "Updates install from the installed app. Running from source: use git pull."})
            return
        try:
            path = updater.download(info, lambda done, total: self.emit(
                "update_progress", {"pct": done * 100 // max(total, 1)}))
            self.emit("update_progress", {"pct": 100, "installing": True})
            updater.install(path)
            time.sleep(1.5)
            self.quit()
        except Exception as e:  # noqa: BLE001
            log.exception("update failed")
            self.emit("update_progress", {"error": str(e)[:200]})

    # ------------------------------------------------------------ account

    def on_linked(self, user):
        self.account.keep_alive()
        self.emit("account", {"user": user, "required": True})
        self.announce(f"Account linked. Welcome, {user['name']}.")

    # ------------------------------------------------------------ settings

    def save_settings(self, values) -> str:
        """Returns a warning for the user, or ""."""
        warning, before = "", self.settings.public()
        allowed = {"address_as", "voice", "voice_rate", "voice_enabled", "wake_sensitivity",
                   "protected_apps", "ask_before_risky", "home_city", "start_with_windows", "whisper_model",
                   "show_overlay", "clap_to_wake", "show_on_wake", "language", "camera_index", "show_orb",
                   "game_mode", "quiet_in_calls"}
        if "camera_index" in values:
            values["camera_index"] = int(values["camera_index"] or 0)
        clean = {k: v for k, v in values.items() if k in allowed}
        if isinstance(clean.get("protected_apps"), str):
            clean["protected_apps"] = [p.strip() for p in clean["protected_apps"].split(",") if p.strip()]
        if "wake_sensitivity" in clean:
            clean["wake_sensitivity"] = max(0.1, min(0.8, float(clean["wake_sensitivity"])))
        self.settings.update(clean)
        if "start_with_windows" in clean:
            try:
                set_autostart(bool(clean["start_with_windows"]))
            except OSError:  # antivirus programs often block new apps from adding startup entries
                log.warning("autostart change blocked", exc_info=True)
                self.settings.update({"start_with_windows": autostart_enabled()})
                warning = "Windows or your antivirus blocked 'Start with Windows'. Allow Jarvis there, then try again."
        now = self.settings.public()
        if now["camera_index"] != before["camera_index"] and self.toolbox.camera.running:
            self.toolbox.camera.stop()  # switch the live view to the new camera
            threading.Thread(target=self.toolbox.camera.start, daemon=True).start()
        if now["home_city"] != before["home_city"]:
            threading.Thread(target=self.load_weather, daemon=True).start()
        return warning

    def _locate(self):
        """Approximate location from the IP address, so Jarvis knows your city and time zone."""
        import requests
        try:
            ip = requests.get("https://ipwho.is/", timeout=8).json()
            if ip.get("city"):
                tz = (ip.get("timezone") or {}).get("id", "")
                self.brain.location = f"The user is in or near {ip['city']}, {ip.get('country', '')} (time zone {tz})."
                self.account.location = {"country": ip.get("country"), "lat": round(float(ip["latitude"])),
                                         "lon": round(float(ip["longitude"]))}
        except Exception:  # noqa: BLE001 - offline
            log.warning("location lookup failed", exc_info=True)

    # ------------------------------------------------------------ startup

    def _step(self, key, label, status, detail=""):
        self.emit("boot", {"key": key, "label": label, "status": status, "detail": detail})

    def boot(self):
        threading.Thread(target=self._pump, daemon=True).start()
        if self.ui_ready.wait(20) and not self.background:
            self.set_fullscreen(True)
        time.sleep(0.4)
        self._step("core", "Core systems", "ok", f"v{APP_VERSION}")

        if self.account.configured:
            self._step("account", "Account link", "run")
            user, msg = self.account.restore()
            if user:
                self._step("account", "Account link", "ok", user["email"] + (" (offline)" if msg == "offline" else ""))
                self.account.keep_alive()
            else:
                self._step("account", "Account link", "warn", f"Sign in required: {msg}")
            self.emit("account", {"user": user, "required": True})
        else:
            self._step("account", "Account link", "warn", "Website login not configured yet")

        # Live panels first, so the HUD is alive while the AI model is still loading onto the GPU.
        threading.Thread(target=self._stats_loop, daemon=True).start()
        threading.Thread(target=self._news_loop, daemon=True).start()
        threading.Thread(target=self._update_loop, daemon=True).start()
        threading.Thread(target=self._locate, daemon=True).start()
        threading.Thread(target=self._calls_loop, daemon=True).start()
        self.media.start()
        self._register_hotkey()
        self.toolbox.reminders.start()
        threading.Thread(target=self._preload_apps, daemon=True).start()

        self._boot_model()
        threading.Thread(target=self._boot_voice, daemon=True).start()

    def _preload_apps(self):
        try:
            self.toolbox._start_apps()  # so the first "open ..." is instant
        except Exception:  # noqa: BLE001
            log.warning("app list failed", exc_info=True)

    def _boot_model(self):
        label = "Neural core"
        try:
            if not self.brain.has_model():
                self._step("model", label, "run", "Downloading my AI, only this once...")
                last = [0.0]

                def progress(done, total):
                    if time.time() - last[0] > 0.5:
                        last[0] = time.time()
                        self._step("model", label, "run", f"Downloading my AI, only this once: {done * 100 // total}% "
                                                          f"({done / 1e9:.1f} of {total / 1e9:.1f} GB)")

                self.brain.download_model(progress)
            self._step("model", label, "run", "Waking up. The very first start takes about a minute...")
            self.brain.warm_up()
            self._step("model", label, "ok", "Runs on the processor (slower): no suitable graphics card" if self.brain.engine.on_cpu else "Ready")
        except OSError as e:  # no internet, disk full
            log.exception("model setup failed")
            self._step("model", label, "fail", f"Couldn't get my AI: {e}"[:160])
        except Exception as e:  # noqa: BLE001
            log.exception("model setup failed")
            self._step("model", label, "fail", str(e)[:160])

    def _boot_voice(self):
        if self.quiet:
            self._step("mic", "Microphone", "warn", "Disabled (--no-voice test mode)")
            self._finish_boot()
            return
        try:
            self.voice.start_mic()
            self._step("mic", "Microphone", "ok")
        except Exception as e:  # noqa: BLE001
            log.exception("mic failed")
            self._step("mic", "Microphone", "fail", f"No microphone: {e}"[:120])
            self._finish_boot()
            return
        self._step("stt", "Speech recognition", "run", "Loading (first start downloads ~0.5 GB)...")
        try:
            self.voice.load_speech_to_text()
            self._step("stt", "Speech recognition", "ok", self.settings["whisper_model"])
        except Exception as e:  # noqa: BLE001
            log.exception("stt failed")
            self._step("stt", "Speech recognition", "fail", str(e)[:120])
        self._step("wake", 'Wake word "Hey Jarvis"', "run")
        try:
            self.voice.load_wake_word()
            self._step("wake", 'Wake word "Hey Jarvis"', "ok")
        except Exception as e:  # noqa: BLE001
            log.exception("wake word failed")
            self._step("wake", 'Wake word "Hey Jarvis"', "fail", str(e)[:120])
        self._finish_boot()

    def _finish_boot(self):
        self.emit("ready", {})
        hour = dt.datetime.now().hour
        part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        name = self.account.user["name"] if self.account.user else self.settings["address_as"]
        if self.account.configured and not self.account.user:
            if self.background:
                self.show_window()  # can't work until linked, so don't hide in the tray
            self.announce(f"Good {part}. Please link your account to activate me.")
        elif not self.background:  # started with Windows: stay quiet in the tray
            self.announce(f"Good {part}, {name}. All systems are online.")
        if getattr(self, "autorun", None):
            threading.Thread(target=self.handle_command, args=(self.autorun, "text"), daemon=True).start()

    def _register_hotkey(self):
        try:
            import keyboard
            keyboard.add_hotkey(self.settings["hotkey"], lambda: threading.Thread(target=self.listen, daemon=True).start())
        except Exception:  # noqa: BLE001
            log.exception("hotkey registration failed")

    # ------------------------------------------------------------ tray & window

    def _start_tray(self):
        try:
            import pystray
            from .icon import reactor_icon
            menu = pystray.Menu(
                pystray.MenuItem("Show Jarvis", lambda: self.show_window(), default=True),
                pystray.MenuItem("Listen", lambda: self.listen()),
                pystray.MenuItem("Microphone on", lambda: self.voice.set_mic(not self.voice.mic_on),
                                 checked=lambda item: self.voice.mic_on),
                pystray.MenuItem("Quit", lambda: self.quit()),
            )
            self.tray = pystray.Icon("jarvis", reactor_icon(64), "J.A.R.V.I.S.", menu)
            self.tray.run_detached()
        except Exception:  # noqa: BLE001
            log.exception("tray failed")
            self.tray = None

    def show_window(self):
        """Bring the HUD back (from tray, orb or minimised) without shrinking it out of fullscreen."""
        if not self.window:
            return
        self.window.show()
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            if self.fullscreen:
                self.set_fullscreen(True)
            tools_mod.bring_to_front(hwnd)

    def set_fullscreen(self, on: bool):
        """Fill the monitor's work area (taskbar stays visible) or go back to a normal window.
        Done by hand: the built-in maximise of a borderless window leaves a 25 px gap."""
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return
        old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels
        try:
            if user32.IsZoomed(hwnd):
                user32.ShowWindow(hwnd, 9)
            left, top, right, bottom = active_work_area(hwnd)
            if on:
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                if not self.fullscreen:
                    self._normal_rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
                x, y, w, h = left, top, right - left, bottom - top
            else:
                w, h = min(1240, right - left), min(780, bottom - top)
                x, y, w, h = getattr(self, "_normal_rect", None) or (
                    left + (right - left - w) // 2, top + (bottom - top - h) // 2, w, h)
            user32.SetWindowPos(hwnd, None, x, y, w, h, 0x0004 | 0x0010)  # NOZORDER | NOACTIVATE
            self.fullscreen = on
            log.info("HUD %s at %s", "fullscreen" if on else "windowed", (x, y, w, h))
        finally:
            user32.SetThreadDpiAwarenessContext(old)

    def _on_wake(self):
        """Woken by "Hey Jarvis", a double clap or the hotkey: bring the HUD up if it was hidden."""
        self.brain.warm_up_async()  # load the AI into the GPU while you're still talking
        gaming = self.settings["game_mode"] and fullscreen_app_active()
        if self.settings["show_on_wake"] and not gaming and not self.hud_shown():
            self.show_window()

    def hide_to_tray(self):
        if self.tray:
            if self.toolbox.camera.running:  # never keep filming when nobody can see the live view
                self.toolbox.camera.stop()
                self.emit("camera_off", {})
            self.window.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.notify("Still running. Say \"Hey Jarvis\" or use the tray icon.", "J.A.R.V.I.S.")
        else:
            self.quit()

    def quit(self):
        # Hard stop after 2 s whatever happens: a half-closed Jarvis keeps its files locked,
        # which breaks updates and uninstalls.
        threading.Timer(2.0, lambda: os._exit(0)).start()
        self.voice.stop_speaking()
        self.toolbox.camera.stop()
        self.brain.engine.stop()
        try:
            if self.tray:
                self.tray.stop()
        finally:
            if self.window:
                self.window.destroy()
            os._exit(0)

    @staticmethod
    def tray_possible() -> bool:
        try:
            import pystray  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def run(self):
        self.window = webview.create_window(
            WINDOW_TITLE, str(resource_path("ui/index.html")), js_api=Api(self),
            width=1240, height=780, min_size=(760, 520), frameless=True, easy_drag=False,
            background_color="#03070d", hidden=self.background and self.tray_possible())
        self._start_tray()
        # http_server: pages are served from 127.0.0.1, which YouTube live embeds need (file:// is refused)
        # private_mode: no disk cache, so an updated Jarvis never shows a stale copy of its own HUD files.
        webview.start(self.boot, private_mode=True, http_server=True)

    # ------------------------------------------------------------ uninstall

    def uninstall(self):
        """Remove Jarvis completely: device link, app files, settings, memory, speech models."""
        unins = os.path.join(os.path.dirname(sys.executable), "unins000.exe")
        if not FROZEN or not os.path.exists(unins):
            return "Uninstall only works in the installed Jarvis (this copy runs from source code)."
        try:
            self.account.sign_out()
        except Exception:  # noqa: BLE001 - offline: uninstall anyway
            log.warning("sign-out during uninstall failed", exc_info=True)
        import subprocess
        subprocess.Popen([unins, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], close_fds=True)
        threading.Timer(1.0, self.quit).start()
        return "ok"


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool):
    if enabled == autostart_enabled():
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if FROZEN:
                cmd = f'"{sys.executable}" --background'
            else:
                pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
                cmd = f'"{pyw}" "{os.path.abspath(sys.argv[0])}" --background'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
