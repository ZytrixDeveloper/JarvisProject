"""The AI loop, voice answers, settings, updates and the confirmation flow."""
import hashlib
import json
import queue
import shutil
import threading
import time
import unittest
from unittest import mock

import numpy as np

from jarvis_core import account, app as app_mod, brain, config, engine, tools, updater, phrases
from jarvis_core.brain import Brain, SentenceSplitter, parse_project
from jarvis_core.config import SETTINGS_FILE, Settings
from jarvis_core import languages
from jarvis_core.voice import SpeechStream, Voice, understand_yes_no

from .fake_engine import FakeEngine
from .test_tools import Ctx

ORIGINAL_MODELS = engine.MODELS


class BrainTest(unittest.TestCase):
    def brain(self, *replies, **kw):
        self.ai = FakeEngine(*replies, **kw)
        self.addCleanup(self.ai.close)
        settings = Settings()
        self.ctx, self.events = Ctx(), []
        self.box = tools.Toolbox(settings, self.ctx)
        b = Brain(settings, self.box, lambda k, d=None: self.events.append((k, d)))
        b.engine.url = self.ai.url
        return b

    def test_plain_answer_is_streamed(self):
        b, got = self.brain("Good evening, sir. All is well."), []
        self.assertEqual(b.ask("hi", got.append), "Good evening, sir. All is well.")
        self.assertGreater(len(got), 3)

    def test_tool_call_then_answer(self):
        b, got = self.brain({"tool": "list_reminders"}, "Nothing planned, sir."), []
        self.assertEqual(b.ask("any reminders?", got.append), "Nothing planned, sir.")
        self.assertEqual("".join(got), "Nothing planned, sir.")  # choices are never spoken
        self.assertEqual([d["state"] for k, d in self.events if k == "tool"], ["run", "ok"])
        choose, again, answer = self.ai.requests
        self.assertIn("response_format", choose)
        self.assertIn("still not done", again["messages"][-1]["content"])
        self.assertNotIn("response_format", answer)
        self.assertIn("There are no reminders", answer["messages"][-1]["content"])
        self.assertNotIn("Now answer", json.dumps(b.history))  # instructions aren't remembered

    def test_simple_requests_skip_the_second_check(self):
        b = self.brain({"tool": "list_reminders", "then": "answer"}, "None, sir.")
        self.assertEqual(b.ask("any reminders?"), "None, sir.")
        self.assertEqual(len(self.ai.requests), 2)
        b = self.brain({"tool": "forget", "args": {"about": ""}, "then": "answer"}, "What should I forget?")  # it fails: he may try again
        b.ask("forget it")
        self.assertEqual(len(self.ai.requests), 3)

    def test_every_tool_can_be_chosen_and_nothing_else(self):
        b = self.brain("hi")
        b.ask("x")
        options = self.ai.requests[0]["response_format"]["json_schema"]["schema"]["anyOf"]
        self.assertEqual({o["properties"]["tool"]["const"] for o in options}, {*self.box._tools, brain.NOTHING})
        self.assertEqual(options[0]["additionalProperties"], False)
        for name in self.box._tools:
            self.assertIn(f"- {name}(", self.ai.requests[0]["messages"][0]["content"])

    def test_several_things_in_one_request(self):
        b = self.brain({"tool": "forget", "args": {"about": "a"}}, {"tool": "forget", "args": {"about": "b"}}, "Both done.")
        with mock.patch.object(self.box, "run", return_value="ok") as run:
            self.assertEqual(b.ask("forget a and b"), "Both done.")
        self.assertEqual([c.args[1]["about"] for c in run.call_args_list], ["a", "b"])

    def test_same_tool_call_runs_once(self):
        b = self.brain({"tool": "list_reminders"}, {"tool": "list_reminders"}, "Done.")
        with mock.patch.object(self.box, "run", wraps=self.box.run) as run:
            self.assertEqual(b.ask("x"), "Done.")
        self.assertEqual(run.call_count, 1)

    def test_endless_tool_calls_stop(self):
        b = self.brain(*[{"tool": "forget", "args": {"about": f"x{i}"}} for i in range(brain.MAX_TOOL_ROUNDS)], "Enough, sir.")
        self.assertEqual(b.ask("x"), "Enough, sir.")
        self.assertEqual(len(self.ai.requests), brain.MAX_TOOL_ROUNDS + 1)

    def test_long_file_fits_into_one_tool_call(self):
        b = self.brain("ok")
        b.ask("x")
        self.assertGreaterEqual(self.ai.requests[0]["max_tokens"], 1000)

    def test_cut_off_tool_call_is_reported_not_run(self):
        b = self.brain("CUT OFF", "That was too long, sir.")
        with mock.patch.object(self.box, "run") as run:
            self.assertEqual(b.ask("write a book"), "That was too long, sir.")
        run.assert_not_called()
        self.assertIn("too long", self.ai.requests[1]["messages"][-1]["content"])

    def test_answers_in_the_users_language(self):
        self.assertEqual(set(languages.ENGLISH_NAMES), set(languages.LANGUAGES))
        b = self.brain("Dobrý deň, pane.")
        b.ask("Ahoj", lang="sk")
        self.assertIn("in Slovak", self.ai.requests[-1]["messages"][-1]["content"])

    def test_cancel(self):
        b, got = self.brain("word " * 200, delay=0.02), []
        threading.Timer(0.3, b.cancel).start()
        started = time.time()
        self.assertEqual(b.ask("tell me a story", got.append), "Stopped.")
        self.assertLess(time.time() - started, 2)
        self.ai.replies.append("Yes, sir?")
        self.assertEqual(b.ask("hello?"), "Yes, sir?")

    def test_engine_crash_is_retried_unnoticed(self):
        b, real, crashes = self.brain({"tool": "list_reminders", "then": "answer"}, "None, sir."), None, [1, 0, 1, 0]
        real = b.engine.stream

        def stream(*a, **k):
            if crashes.pop(0):
                raise engine.requests.exceptions.ChunkedEncodingError("gone")
            yield from real(*a, **k)
        b.engine.stream = stream
        got = []
        self.assertEqual(b.ask("any reminders?", got.append), "None, sir.")
        self.assertEqual("".join(got), "None, sir.")

    def test_offline_message_and_clean_history(self):
        b = self.brain()
        b.engine.url = "http://127.0.0.1:9"
        self.assertIn("neural core", b.ask("hi"))
        self.assertEqual(b.history, [])

    def test_long_conversation_keeps_fitting(self):
        b = self.brain()
        for i in range(30):
            b.history += [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": "{}"}, {"role": "user", "tool": True, "content": "y" * 3000}, {"role": "assistant", "content": "a"}]
        b.ask("latest question")
        messages = self.ai.requests[-1]["messages"]
        self.assertEqual((messages[0]["role"], messages[1]["role"]), ("system", "user"))
        self.assertIn("latest question", messages[-1]["content"])
        self.assertTrue(messages[1]["content"].startswith(("q", "[Now")))  # never starts with a tool result
        self.assertLess(len(json.dumps(messages, ensure_ascii=False)) / 3 + brain.MAX_CHOICE_TOKENS, b.settings["context_size"] * 1.25)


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
            self.assertEqual(req["response_format"]["json_schema"]["schema"]["type"], "object")
            leg = {"name": "Leg", "group": "Legs", "shape": "cylinder", "size": [.03, .4, .03], "position": [.2, .2, .2], "rotation": [0, 0, 0], "color": "#222222", "material": "metal", "mirror": "xz"}
            top = {**leg, "name": "Seat", "group": "Seat", "shape": "box", "size": [.5, .05, .5], "position": [0, .425, 0], "mirror": None}
            return {"title": "Mushroom stand", "parts": [leg, top], "steps": [{"text": "Join", "groups": ["Legs"]}]}
        d = self.brain(answer).design("a mushroom stand")
        self.assertEqual((d["title"], len(d["parts"])), ("Mushroom stand", 5))

    def test_vision_sends_the_picture(self):
        b = self.brain("A cat.")
        self.assertEqual(b.vision("what?", b"\xff\xd8abc"), "A cat.")
        self.assertTrue(self.ai.requests[0]["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,/9"))


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.engine = engine.Engine(Settings())
        self.data = b"model" * 1000
        spec = {"m": {"repo": "r", "rev": "v", "files": [("a.gguf", len(self.data), hashlib.sha256(self.data).hexdigest())]}}
        p = mock.patch.object(engine, "MODELS", spec)
        p.start()
        self.addCleanup(p.stop)
        self.folder = config.MODELS_DIR / "llm"
        self.addCleanup(shutil.rmtree, self.folder, True)

    def serve(self, data, resume=True):
        def get(url, headers=None, **kw):
            start = int((headers or {}).get("Range", "bytes=0-")[6:-1]) if resume else 0
            r = mock.MagicMock(status_code=206 if start else 200)
            r.__enter__.return_value = r
            r.iter_content = lambda n: [data[start:]]
            return r
        return mock.patch.object(engine.requests, "get", side_effect=get)

    def test_download_check_and_resume(self):
        self.assertIsNone(engine.model_files("m"))
        self.folder.mkdir(parents=True)
        (self.folder / "a.gguf.part").write_bytes(self.data[:1234])  # interrupted last time
        seen = []
        with self.serve(self.data) as get:
            engine.download_model("m", lambda d, t: seen.append((d, t)))
            self.assertEqual(get.call_args.kwargs["headers"], {"Range": "bytes=1234-"})
        self.assertEqual(seen[-1], (5000, 5000))
        self.assertEqual(engine.model_files("m")[0].read_bytes(), self.data)

    def test_damaged_download_is_thrown_away(self):
        with self.serve(b"X" * 5000), self.assertRaises(engine.EngineError):
            engine.download_model("m", lambda *a: None)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_missing_engine_is_explained(self):
        with mock.patch.object(engine, "BUNDLED_AI", config.DATA_DIR / "nothing"), self.assertRaisesRegex(engine.EngineError, "antivirus"):
            self.engine.start()

    def test_falls_back_to_the_processor(self):
        tries = []
        exe = config.DATA_DIR / "ai" / "engine" / "llama-server.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"")
        with mock.patch.object(engine, "BUNDLED_AI", config.DATA_DIR / "ai"), mock.patch.object(engine, "model_files", return_value=[exe, exe]), \
                mock.patch.object(self.engine, "_launch", side_effect=lambda *a: tries.append(self.engine.on_cpu) or self.engine.on_cpu):
            self.engine.start()
        self.assertEqual(tries, [False, True])

    def test_real_models_are_pinned(self):
        with mock.patch.object(engine, "MODELS", ORIGINAL_MODELS):
            self.assertEqual(set(engine.MODELS), set(config.CHOICES["model"]))
            for spec in engine.MODELS.values():
                self.assertEqual(len(spec["rev"]), 40)
                self.assertTrue(all(len(sha) == 64 and size > 1e8 for _, size, sha in spec["files"]))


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
                ("Áno, ale nie teraz", "sk", False), ("nothing", "en", None), ("", "en", None), ("はい。", "ja", True), ("いいえ", "ja", False), ("好的", "zh", True), ("不好", "zh", False),
                ("ใช่", "th", True), ("ไม่ใช่", "th", False), ("네", "ko", True), ("نعم", "ar", True), ("لا", "ar", False), ("Evet, tamam", "tr", True), ("हाँ", "hi", True), ("नहीं", "hi", False)):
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

    def test_written_language_is_recognised(self):
        for text, known, expected in (("Aké je dnes počasie?", "en", "sk"), ("Otvor mi prosím Chrome", "en", "sk"), ("Wie ist das Wetter heute?", "en", "de"),
                                      ("What is the weather?", "sk", "en"), ("Open Chrome", "sk", "sk"), ("ok", "de", "de"), ("こんにちは", "en", "ja"), ("你好", "en", "zh"),
                                      ("안녕하세요", "en", "ko"), ("Привет", "en", "ru"), ("Привіт, як справи?", "en", "uk"), ("مرحبا", "en", "ar"), ("Hello", "ja", "en"),
                                      ("¿Qué tiempo hace hoy?", "en", "es"), ("Quel temps fait il", "en", "fr"), ("Hôm nay trời nhiều mây, độ ẩm cao", "en", "vi"), ("Zavri poznámkový blok", "en", "sk"), ("Zavri poznámkový blok", "sk", "sk"), ("Добар дан", "sr", "sr")):
            self.assertEqual(languages.detect(text, known), expected, text)

    def test_ready_answers(self):
        say = phrases.ready_answer
        self.assertIn("'Perfect'", say("media_control", "Now playing: 'Perfect' by Ed Sheeran.", "sk", "sir"))
        for tool, result in (("open_app", "Opened Discord."), ("open_app", "Discord was already open, so I brought it to the front."),
                             ("play_spotify", "Now playing in Spotify: 'It's Time' by Imagine Dragons (from: my mix)."), ("share_screen", "Stopped looking at the screen."),
                             ("open_app", "Error: Windows or the antivirus program refused this. x")):
            for lang in ("en", "sk", "cs"):
                for _ in range(6):
                    text = say(tool, result, lang, "sir")
                    self.assertRegex(text, r"^[^{}]+[.!]$")
                    self.assertNotIn("from:", text)
                    self.assertNotIn("sir" if lang != "en" else "pane", text)
            self.assertNotRegex(say(tool, result, "en", ""), r"[{}]|, \.")
            self.assertEqual(say(tool, result, "de", "sir"), "")
        self.assertEqual(say("get_weather", "Sunny", "en", "sir"), "")
        self.assertEqual({k for p in phrases._PHRASES.values() for k in p}, {r[2] for r in phrases._RESULTS})

    def test_short_typed_commands(self):
        for text, usual, home, expected in (("otvor discord", "en", "sk", "sk"), ("ďalšia pesnička", "en", "sk", "sk"), ("open discord", "en", "sk", "en"),
                                            ("spotify", "en", "sk", "en"), ("open the café", "en", "sk", "en"), ("otvor discord", "en", "en", "en"),
                                            ("discord", "sk", "sk", "sk"), ("öffne discord", "en", "sk", "de")):
            self.assertEqual(languages.typed(text, usual, home), expected, text)

    def test_neighbouring_languages(self):
        for heard, text, home, expected in (("cs", "Dobrý deň, ako vám pomožem.", "en", "sk"), ("cs", "Otvor Chrome", "sk", "sk"), ("sk", "Jak se máš? Děkuji", "sk", "cs"),
                                            ("cs", "Chrome", "en", "cs"), ("de", "Hallo", "sk", "de"), ("ja", "はい", "sk", "ja"), ("ru", "Привіт, як справи?", "en", "uk"), ("uk", "Добрий день, чим можу допомогти?", "sk", "uk"),
                                            ("da", "Hei, hvordan kan jeg hjelpe?", "en", "no"), ("da", "Hej, hvad er det?", "en", "da")):
            self.assertEqual(languages.settle(heard, text, home), expected, text)
        self.assertRegex(languages.windows_language(), "^[a-z]{2}$")

    def test_language_table(self):
        self.assertGreaterEqual(len(languages.LANGUAGES), 72)
        for code, (name, greeting, names) in languages.LANGUAGES.items():
            self.assertGreaterEqual(len(names.split()), 2, code)  # always a backup voice
            self.assertTrue(name and greeting)
        self.assertFalse(set(languages.YES) ^ set(languages.NO))
        for lang, words in languages.YES.items():  # no word may mean both
            def terms(text):
                singles, *phrases = text.split("|")
                return {*singles.split(), *phrases}
            both = terms(words) & terms(languages.NO[lang])
            self.assertFalse(both, lang)

    def test_silent_voice_is_replaced(self):
        import edge_tts
        v, asked = self.voice(), []

        class Fake:
            def __init__(self, text, name, rate):
                self.name = name
                asked.append(name)

            async def stream(self):
                if "Ostap" in self.name:
                    raise edge_tts.exceptions.NoAudioReceived("silent")
                yield {"type": "audio", "data": b"mp3"}
        with mock.patch.object(edge_tts, "Communicate", Fake), mock.patch("miniaudio.decode", return_value=mock.Mock(samples=np.zeros(4, np.int16).tobytes())):
            v._neural_voice("Привіт", v.current_voice("uk"))
            self.assertEqual(asked, ["uk-UA-OstapNeural", "uk-UA-OstapNeural", "uk-UA-PolinaNeural"])
            asked.clear()
            v._neural_voice("Привіт", v.current_voice("uk"))  # remembered
            self.assertEqual(asked, ["uk-UA-PolinaNeural"])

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
        SETTINGS_FILE.write_text(json.dumps({"device_id": "abc", "whisper_model": "", "model": "qwen3-vl:4b-instruct", "ollama_host": "http://x", "camera_index": "x", "clap_to_wake": "no", "language": "sk", "junk": 1}))
        s = Settings()
        self.assertEqual((s["whisper_model"], s["model"], s["camera_index"], s["clap_to_wake"], s["language"], s["device_id"]),
                         ("small", "qwen3.5-4b", 0, True, "sk", "abc"))
        s.update({"whisper_model": "", "home_city": "Košice"})
        self.assertEqual((s["whisper_model"], Settings()["home_city"]), ("small", "Košice"))

    def test_every_dropdown_offers_the_default(self):
        page = (config.resource_path("ui/index.html")).read_text("utf-8")
        self.assertIn(f'value="{config.DEFAULTS["whisper_model"]}"', page)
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
        ai = FakeEngine({"tool": "set_timer", "args": {"minutes": 3, "label": "tea"}}, "Three minutes, sir.")
        self.addCleanup(ai.close)
        self.a.brain.engine.url = ai.url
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
        self.a.brain.engine.url = "http://127.0.0.1:9"
        self.assertIn("isn't running", lab.redesign("a coffee mug")["error"])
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
