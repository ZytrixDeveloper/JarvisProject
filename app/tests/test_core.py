"""The AI loop, voice answers, settings, updates and the confirmation flow."""
import json
import queue
import threading
import time
import unittest
from unittest import mock

import numpy as np

from jarvis_core import account, app as app_mod, brain, config, tools, updater
from jarvis_core.brain import Brain, SentenceSplitter, parse_project
from jarvis_core.config import SETTINGS_FILE, Settings
from jarvis_core.voice import SpeechStream, Voice, understand_yes_no

from .fake_ollama import FakeOllama
from .test_tools import Ctx


class BrainTest(unittest.TestCase):
    def brain(self, *replies, **kw):
        self.ai = FakeOllama(*replies, **kw)
        self.addCleanup(self.ai.close)
        settings = Settings()
        settings._user["ollama_host"] = self.ai.url
        self.ctx, self.events = Ctx(), []
        self.box = tools.Toolbox(settings, self.ctx)
        return Brain(settings, self.box, lambda k, d=None: self.events.append((k, d)))

    def test_plain_answer_is_streamed(self):
        b, got = self.brain("Good evening, sir. All is well."), []
        self.assertEqual(b.ask("hi", got.append), "Good evening, sir. All is well.")
        self.assertGreater(len(got), 3)

    def test_tool_call_then_answer(self):
        b, got = self.brain(["Let me check.", {"tool": "list_reminders"}], "Nothing planned, sir."), []
        self.assertEqual(b.ask("any reminders?", got.append), "Nothing planned, sir.")
        self.assertIn("Let me check. Nothing", "".join(got))
        self.assertEqual([d["state"] for k, d in self.events if k == "tool"], ["run", "ok"])
        self.assertEqual([m["role"] for m in self.ai.requests[1]["messages"]][-3:], ["user", "assistant", "tool"])

    def test_same_tool_call_runs_once(self):
        b = self.brain([{"tool": "list_reminders"}, {"tool": "list_reminders"}], "Done.")
        with mock.patch.object(self.box, "run", wraps=self.box.run) as run:
            b.ask("x")
        self.assertEqual(run.call_count, 1)

    def test_endless_tool_calls_stop(self):
        b = self.brain(*[{"tool": "forget", "args": {"about": f"x{i}"}} for i in range(20)])
        self.assertIn("more steps", b.ask("x"))
        self.assertEqual(len(self.ai.requests), brain.MAX_TOOL_ROUNDS)

    def test_long_file_fits_into_one_tool_call(self):
        self.assertGreaterEqual(brain.MAX_REPLY_TOKENS, 1000)
        b = self.brain("ok")
        b.ask("x")
        self.assertEqual(self.ai.requests[0]["options"]["num_predict"], brain.MAX_REPLY_TOKENS)

    def test_cancel(self):
        b, got = self.brain("word " * 200, delay=0.02), []
        threading.Timer(0.3, b.cancel).start()
        started = time.time()
        self.assertEqual(b.ask("tell me a story", got.append), "Stopped.")
        self.assertLess(time.time() - started, 2)
        self.ai.replies.append("Yes, sir?")
        self.assertEqual(b.ask("hello?"), "Yes, sir?")

    def test_offline_message_and_clean_history(self):
        b = self.brain()
        b.client = brain.ollama.Client(host="http://127.0.0.1:9")
        self.assertIn("Ollama", b.ask("hi"))
        self.assertEqual(b.history, [])

    def test_long_conversation_keeps_fitting(self):
        b = self.brain()
        for i in range(30):
            b.history += [{"role": "user", "content": f"q{i}"}, {"role": "tool", "tool_name": "x", "content": "y" * 3000}, {"role": "assistant", "content": "a"}]
        b.ask("latest question")
        messages = self.ai.requests[-1]["messages"]
        self.assertEqual((messages[0]["role"], messages[1]["role"]), ("system", "user"))
        self.assertIn("latest question", messages[-1]["content"])
        total = len(json.dumps(messages)) + len(json.dumps(self.ai.requests[-1]["tools"]))
        self.assertLess(total / 3 + brain.MAX_REPLY_TOKENS, b.settings["context_size"] * 1.25)

    def test_build_project_finishes_cut_off_and_forgotten_files(self):
        page = '<link rel="stylesheet" href="style.css"><script src="https://cdn.x/y.js"></script><script src="script.js"></script>'
        first = f"PROJECT: snake game\n=== FILE: index.html ===\n{page}\n=== END FILE ===\n=== FILE: script.js ===\nfunction pl"
        b = self.brain(first, "=== FILE: script.js ===\nplay()\n=== END FILE ===", "=== FILE: style.css ===\nbody{}\n=== END FILE ===")
        name, files = b.build_project("snake")
        self.assertEqual((name, dict(files)["script.js"], sorted(dict(files))), ("snake-game", "play()\n", ["index.html", "script.js", "style.css"]))
        b = self.brain(first, "sorry", "sorry")
        with self.assertRaisesRegex(ValueError, "didn't finish"):
            b.build_project("snake")

    def test_parse_project_refuses_paths_outside(self):
        files, missing = parse_project("=== FILE: ../x.txt ===\na\n=== END FILE ===\n=== FILE: C:/x ===\na\n=== END FILE ===\n=== FILE: ok/a.py ===\n```python\nx=1\n```\n=== END FILE ===")
        self.assertEqual((files, missing), ({"ok/a.py": "x=1\n"}, []))

    def test_design_with_the_ai(self):
        def answer(req):
            self.assertEqual(req["format"]["type"], "object")
            leg = {"name": "Leg", "group": "Legs", "shape": "cylinder", "size": [.03, .4, .03], "position": [.2, .2, .2], "rotation": [0, 0, 0], "color": "#222222", "material": "metal", "mirror": "xz"}
            top = {**leg, "name": "Seat", "group": "Seat", "shape": "box", "size": [.5, .05, .5], "position": [0, .425, 0], "mirror": None}
            return {"title": "Mushroom stand", "parts": [leg, top], "steps": [{"text": "Join", "groups": ["Legs"]}]}
        d = self.brain(answer).design("a mushroom stand")
        self.assertEqual((d["title"], len(d["parts"])), ("Mushroom stand", 5))

    def test_vision_sends_the_picture(self):
        b = self.brain("A cat.")
        self.assertEqual(b.vision("what?", b"\xff\xd8abc"), "A cat.")
        self.assertTrue(self.ai.requests[0]["messages"][0]["images"][0])


class SentenceTest(unittest.TestCase):
    def test_sentences(self):
        out = []
        s = SentenceSplitter(out.append)
        for part in ("It is 3.5 deg", "rees. Bring a", " coat! Bye"):
            s.feed(part)
        s.flush()
        self.assertEqual(out, ["It is 3.5 degrees.", "Bring a coat!", "Bye"])


class VoiceTest(unittest.TestCase):
    def voice(self):
        self.events = []
        v = Voice(Settings(), lambda *a: None, lambda k, d=None: self.events.append((k, d)))
        v.stt_ready, v._stream = True, mock.Mock()
        return v

    def test_yes_and_no_in_many_languages(self):
        for text, lang, expected in (
                ("Yes, do it.", "en", True), ("No.", "en", False), ("I'm not sure", "en", False), ("Don't do it", "en", False), ("hmm", "en", None),
                ("Áno.", "sk", True), ("Nie!", "sk", False), ("No jasné.", "sk", True), ("No...", "sk", None), ("Hej, urob to", "sk", True), ("yes", "sk", True),
                ("Jo, jasně", "cs", True), ("Ne.", "cs", False), ("Ja, klar.", "de", True), ("Nein!", "de", False), ("Tak", "pl", True),
                ("Oui", "fr", True), ("Non", "fr", False), ("Sí, claro", "es", True), ("Igen", "hu", True), ("Так", "uk", True), ("Нет", "ru", False),
                ("Áno, ale nie teraz", "sk", False), ("nothing", "en", None), ("", "en", None)):
            self.assertIs(understand_yes_no(text, lang), expected, (text, lang))

    def test_spoken_answer_uses_the_language_of_the_command(self):
        v, langs = self.voice(), []
        v.last_lang = "sk"
        v._record = lambda **k: np.zeros(1600, np.int16)
        v.transcribe = lambda audio, lang="": langs.append(lang) or "áno"
        threading.Timer(0.1, lambda: v._on_frame(np.zeros(1280, np.int16))).start()
        self.assertIs(v.ask_yes_no(timeout=3), True)
        self.assertEqual(langs, ["sk"])

    def test_one_bad_recording_does_not_make_jarvis_deaf(self):
        v = self.voice()
        calls = []

        def on_frame(frame):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("bad audio")
        v._on_frame = on_frame
        threading.Thread(target=v._loop, daemon=True).start()
        for _ in range(2):
            v._q.put(np.zeros(1280, np.int16))
        time.sleep(0.3)
        self.assertEqual(len(calls), 2)

    def test_muted_or_missing_microphone_says_so(self):
        v = self.voice()
        v.set_mic(False)
        v.trigger()
        self.assertFalse(v._trigger.is_set())
        self.assertIn("muted", self.events[-1][1]["text"])
        v.set_mic(True)
        v._stream = None
        v.trigger()
        self.assertIn("No microphone", self.events[-1][1]["text"])

    def test_speech_ends_even_without_speakers(self):
        v = self.voice()
        v._neural_voice = lambda text, voice="": (np.zeros(100, np.int16), 24000)
        with mock.patch("jarvis_core.voice.sd.play", side_effect=RuntimeError("no device")):
            s = SpeechStream(v)
            for i in range(8):
                s.add(f"Sentence {i}.")
            s.finish()
            t = threading.Thread(target=s.play, daemon=True)
            t.start()
            t.join(5)
            self.assertFalse(t.is_alive())
            v.speak("hello")
        self.assertFalse(v._speaking.is_set())

    def test_english_phrases_use_an_english_voice(self):
        v, voices = self.voice(), []
        v.last_lang = "sk"
        v._neural_voice = lambda text, voice="": voices.append(voice) or (np.zeros(10, np.int16), 24000)
        with mock.patch("jarvis_core.voice.sd"):
            v.speak("Shall I proceed?", lang="en")
            v.speak("Ahoj")
        self.assertEqual(voices, ["en-GB-RyanNeural", "sk-SK-LukasNeural"])


class SettingsTest(unittest.TestCase):
    def tearDown(self):
        SETTINGS_FILE.unlink(missing_ok=True)

    def test_broken_values_from_old_versions_are_healed(self):
        SETTINGS_FILE.write_text(json.dumps({"device_id": "abc", "whisper_model": "", "model": "", "camera_index": "x", "clap_to_wake": "no", "language": "sk", "junk": 1}))
        s = Settings()
        self.assertEqual((s["whisper_model"], s["model"], s["camera_index"], s["clap_to_wake"], s["language"], s["device_id"]),
                         ("small", "qwen3-vl:4b-instruct", 0, True, "sk", "abc"))
        s.update({"whisper_model": "", "home_city": "Košice"})
        self.assertEqual((s["whisper_model"], Settings()["home_city"]), ("small", "Košice"))

    def test_every_dropdown_offers_the_default(self):
        page = (config.resource_path("ui/index.html")).read_text("utf-8")
        for key in ("model", "whisper_model"):
            self.assertIn(f'value="{config.DEFAULTS[key]}"', page)
        for value in config.CHOICES["whisper_model"]:
            self.assertIn(f'<option value="{value}">', page)


class AppTest(unittest.TestCase):
    """The controller with everything around it replaced: no window, tray, sound or overlay."""

    def setUp(self):
        for name, value in (("Overlay", mock.Mock()), ("autostart_enabled", lambda: False), ("fullscreen_app_active", lambda: False)):
            p = mock.patch.object(app_mod, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.a = app_mod.JarvisApp(require_account=False)
        self.a.hud_shown = lambda: True
        self.spoken = []
        self.a.voice.speak = lambda text, lang="": self.spoken.append(text)

    def events(self):
        out = []
        while True:
            try:
                out.append(self.a._events.get_nowait())
            except queue.Empty:
                return out

    def answer_when_asked(self, yes):
        def wait():
            while not self.a._confirm:
                time.sleep(0.01)
            time.sleep(0.05)
            self.a.answer_confirm(self.a._confirm[0], yes)
        threading.Thread(target=wait, daemon=True).start()

    def test_confirm_with_buttons_and_voice(self):
        for yes in (True, False):
            self.answer_when_asked(yes)
            self.assertIs(self.a.confirm("Delete it?\nC:\\x"), yes)
        self.assertEqual(self.spoken[0], "Delete it? Shall I proceed, sir?")
        self.assertIn("confirm_timer", [e["type"] for e in self.events()])
        self.a.voice.ask_yes_no = lambda timeout: True
        self.a.voice.stt_ready = True
        self.assertTrue(self.a.confirm("Again?"))

    def test_confirm_in_a_call_is_silent_and_deaf(self):
        self.a.call = {"in_call": True, "app": "Discord"}
        self.a.voice.ask_yes_no = lambda timeout: self.fail("must not listen to the call")
        self.answer_when_asked(True)
        self.assertTrue(self.a.confirm("Delete it?"))
        self.assertEqual(self.spoken, [])
        self.assertIs([e for e in self.events() if e["type"] == "confirm"][0]["voice"], False)

    def test_escape_counts_as_no(self):
        threading.Timer(0.1, self.a.cancel).start()
        self.assertFalse(self.a.confirm("Delete it?"))

    def test_whole_conversation(self):
        ai = FakeOllama([{"tool": "set_timer", "args": {"minutes": 3, "label": "tea"}}], "Three minutes, sir.")
        self.addCleanup(ai.close)
        self.a.brain.client = brain.ollama.Client(host=ai.url)
        said = []
        self.a.voice._neural_voice = lambda text, voice="": said.append(text) or (np.zeros(10, np.int16), 24000)
        with mock.patch("jarvis_core.voice.sd"):
            self.a.handle_command("tea timer")
        kinds = [e["type"] for e in self.events()]
        for kind in ("heard", "tool", "reply_delta", "reply", "speak_end"):
            self.assertIn(kind, kinds)
        self.assertEqual(said, ["Three minutes, sir."])
        self.assertFalse(self.a._busy.locked())
        self.assertIn("tea timer", self.a.toolbox.run("list_reminders", {}))
        self.a.toolbox.reminders.cancel("all")

    def test_blocked_autostart_is_reported_and_switched_back(self):
        with mock.patch.object(app_mod, "set_autostart", side_effect=PermissionError):
            res = app_mod.Api(self.a).save_settings({"start_with_windows": True, "whisper_model": ""})
        self.assertIn("antivirus", res["warning"])
        self.assertIs(res["settings"]["start_with_windows"], False)
        self.assertEqual(res["settings"]["whisper_model"], "small")

    def test_hiding_stops_the_camera(self):
        cam = self.a.toolbox.camera = mock.Mock(running=True)
        self.a.tray, self.a.window = mock.Mock(), mock.Mock()
        self.a.hide_to_tray()
        self.a.hide_to_tray()
        cam.stop.assert_called()
        self.assertEqual(self.a.tray.notify.call_count, 1)

    def test_lab_api(self):
        lab = app_mod.LabApi(self.a)
        self.assertGreaterEqual(len(lab.templates()), 13)
        self.assertEqual(lab.from_template("car", {"length": 99})["params"]["length"], 5.6)
        self.a.brain.client = brain.ollama.Client(host="http://127.0.0.1:9")
        self.assertIn("Ollama", lab.redesign("a coffee mug")["error"])
        self.assertEqual(lab.redesign("a red car")["title"], "Sports car")

    def test_every_page_call_exists_in_python(self):
        import re
        for page, api in (("hud.js", app_mod.Api), ("lab.js", app_mod.LabApi), ("lab.html", app_mod.LabApi), ("news.html", app_mod.NewsApi)):
            for name in set(re.findall(r"\bapi\??\.(\w+)\(", config.resource_path(f"ui/{page}").read_text("utf-8"))):
                self.assertTrue(callable(getattr(api, name, None)), f"{page} calls api.{name}")

    def test_every_tool_has_a_label_and_caption(self):
        hud = config.resource_path("ui/hud.js").read_text("utf-8")
        for name in self.a.toolbox._tools:
            self.assertIn(f"{name}:", hud)
            self.assertIn(name, app_mod.TOOL_CAPTIONS)


class UpdateAndAccountTest(unittest.TestCase):
    def test_updates(self):
        def release(tag, digest="sha256:00", **kw):
            data = {"tag_name": tag, "assets": [{"name": "Jarvis-Setup.exe", "browser_download_url": "u", "size": 1, "digest": digest}], **kw}
            return mock.Mock(status_code=200, json=lambda: data)
        with mock.patch.object(updater.requests, "get") as get:
            for tag, new in (("v99.0.0", True), (f"v{config.APP_VERSION}", False), ("v0.0.1", False)):
                get.return_value = release(tag)
                self.assertEqual(updater.check() is not None, new, tag)
            get.return_value = release("v99.0.0", prerelease=True)
            self.assertIsNone(updater.check())
        info = {"version": "99", "url": "u", "size": 3, "digest": ""}
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            updater.download(info, lambda *a: None)
        body = mock.MagicMock()
        body.__enter__.return_value.iter_content = lambda n: [b"abc"]
        with mock.patch.object(updater.requests, "get", return_value=body), self.assertRaisesRegex(RuntimeError, "integrity"):
            updater.download({**info, "digest": "sha256:123"}, lambda *a: None)

    def test_link_finishes_even_if_the_check_in_fails(self):
        a, done = account.Account(Settings()), []
        with mock.patch.object(a, "_touch_device", side_effect=account.requests.ConnectionError):
            a._finish_link(done.append, {"name": "M"})
        self.assertEqual(done, [{"name": "M"}])

    def test_an_old_link_attempt_does_not_stop_a_new_one(self):
        a, old, new = account.Account(Settings()), mock.Mock(), mock.Mock()
        a._server = new
        a._stop_server(old)
        self.assertIs(a._server, new)
        a._stop_server(new)
        self.assertIsNone(a._server)

    def test_saved_login_is_encrypted(self):
        a = account.Account(Settings())
        a.session = {"access_token": "SECRET-TOKEN", "refresh_token": "r", "user": {"id": 1}}
        a._save()
        self.assertNotIn(b"SECRET-TOKEN", config.SESSION_FILE.read_bytes())
        self.assertEqual(account.Account(Settings()).session["access_token"], "SECRET-TOKEN")
        a.session = None
        a._save()
        self.assertFalse(config.SESSION_FILE.exists())


if __name__ == "__main__":
    unittest.main()
