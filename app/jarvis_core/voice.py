"""Ears and mouth: "Hey Jarvis" wake word, speech-to-text and the Jarvis voice."""
import asyncio
import logging
import os
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd

from .config import BUNDLED_AI, MODELS_DIR
from .languages import LANGUAGES, detect, settle, understand_yes_no, voices, windows_language

log = logging.getLogger("jarvis.voice")

RATE = 16000
FRAME = 1280            # 80 ms, the chunk size openWakeWord expects
END_SILENCE_FRAMES = 11  # ~0.9 s of quiet ends a command

HALLUCINATIONS = {"", "you", "thank you", "thank you.", "thanks for watching!", "thanks for watching.", "bye.", "."}
VOICES = [
    ("en-GB-RyanNeural", "Ryan (British, Jarvis-like)"),
    ("en-GB-ThomasNeural", "Thomas (British)"),
    ("en-GB-OliverNeural", "Oliver (British)"),
    ("en-GB-SoniaNeural", "Sonia (British, female)"),
    ("en-US-AndrewNeural", "Andrew (American)"),
    ("en-US-GuyNeural", "Guy (American)"),
    ("en-US-AriaNeural", "Aria (American, female)"),
]

# The user can pick one of the 72 languages, or let Jarvis follow the language he hears.
LANGUAGE_CHOICES = [("auto", "Automatic (the language you speak)")] + [(code, entry[0]) for code, entry in LANGUAGES.items()]


def _rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


def clean_for_speech(text: str) -> str:
    text = re.sub(r"https?://(?:www\.)?([\w-]+(?:\.[\w-]+)+)\S*", r"\1", text)      # only the site's name
    text = re.sub(r"\b[A-Za-z]:[\\/](?:[^\\/:*?\"<>|\n]+[\\/])*([^\\/:*?\"<>|\n]+)", r"\1", text)  # only the file's name
    text = re.sub(r"\b(?:[A-Z]\.){2,}(?=\s|$|[,!?])", lambda m: m.group().replace(".", "").capitalize() if len(m.group()) > 8
                  else m.group().replace(".", ""), text)                               # J.A.R.V.I.S. -> Jarvis
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+", "", text)  # emojis would be read out by name
    text = re.sub(r"[*_#`>|\[\]{}\"“”„]+", "", text)
    text = re.sub(r"\s+[–—-]\s+", ", ", text)                                          # a dash is a short pause
    return re.sub(r"\s+", " ", text).strip()


class Voice:
    def __init__(self, settings, on_command, emit):
        self.settings = settings
        self.on_command = on_command
        self.emit = emit
        self.mic_on = True
        self.wake_ready = False
        self.stt_ready = False
        self._q = queue.Queue(maxsize=250)
        self._stream = None
        self._wake = None
        self._stt = None
        self._noise = 250.0
        self._silent_voices = set()  # didn't answer today: use the next one of that language
        self._trigger = threading.Event()
        self._busy = threading.Event()
        self._speaking = threading.Event()
        self._stop_speech = threading.Event()
        self._speak_lock = threading.Lock()
        self._answer_req = None
        self.on_wake = None          # called when woken (wake word, clap, hotkey): e.g. show the HUD
        self.last_lang = "en"        # language detected in the last spoken command
        self._mic_error = ""
        self._claps = []             # timestamps of recent clap-like sound spikes
        self._prev_level = 0.0

    # ------------------------------------------------------------ loading

    def start_mic(self):
        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                      blocksize=FRAME, callback=self._on_audio)
        self._stream.start()
        threading.Thread(target=self._loop, name="voice-loop", daemon=True).start()

    def load_wake_word(self):
        import openwakeword.utils as owu
        from openwakeword.model import Model
        folder = BUNDLED_AI / "wakeword"
        if not folder.is_dir():
            folder = MODELS_DIR / "wakeword"
            folder.mkdir(parents=True, exist_ok=True)

        def find(pattern):
            return next(iter(sorted(folder.glob(pattern))), None)

        if not (find("hey_jarvis*.onnx") and find("melspectrogram*.onnx") and find("embedding_model*.onnx")):
            owu.download_models(model_names=["hey_jarvis"], target_directory=str(folder))
        self._wake = Model(wakeword_models=[str(find("hey_jarvis*.onnx"))], inference_framework="onnx",
                           melspec_model_path=str(find("melspectrogram*.onnx")),
                           embedding_model_path=str(find("embedding_model*.onnx")))
        self.wake_ready = True

    def load_speech_to_text(self):
        from faster_whisper import WhisperModel
        name = self.settings["whisper_model"]
        bundled = BUNDLED_AI / f"whisper-{name}"
        self._stt = WhisperModel(str(bundled) if (bundled / "model.bin").is_file() else name, device="cpu", compute_type="int8",
                                 download_root=str(MODELS_DIR / "whisper"),
                                 cpu_threads=max(2, (os.cpu_count() or 4) // 2))
        self.stt_ready = True

    # ------------------------------------------------------------ public controls

    def trigger(self):
        """Start listening now (mic button / hotkey). Interrupts Jarvis if he is talking."""
        if self._stream is None:
            self.emit("notice", {"text": "No microphone is available."})
            return
        if not self.mic_on:
            self.emit("notice", {"text": "The microphone is muted. Turn it back on first."})
            return
        if self._speaking.is_set():
            self.stop_speaking()
        self._trigger.set()

    def busy(self, value: bool):
        (self._busy.set if value else self._busy.clear)()

    def set_mic(self, on: bool):
        self.mic_on = on
        self._trigger.clear()
        self.emit("mic", {"on": on})

    def ask_yes_no(self, timeout: float = 20):
        """Listen for a spoken yes/no. Returns True, False or None (no clear answer)."""
        if not (self.stt_ready and self.mic_on and self._stream):
            return None
        lang = self.reply_lang()
        req = {"done": threading.Event(), "text": None, "lang": lang}
        self._answer_req = req
        req["done"].wait(timeout)
        self._answer_req = None
        return understand_yes_no(req["text"] or "", lang)

    def cancel_question(self):
        """The question was answered with a button: stop listening for a spoken answer."""
        self._answer_req = None

    def reply_lang(self) -> str:
        lang = self.settings["language"]
        return self.last_lang if lang == "auto" else lang

    # ------------------------------------------------------------ microphone loop

    def _on_audio(self, indata, frames, t, status):
        try:
            self._q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass

    def _drain(self):
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

    def _loop(self):
        silent_for = 0
        while True:
            try:
                frame = self._q.get(timeout=1)
                silent_for = 0
            except queue.Empty:
                silent_for += 1
                if silent_for % 5 == 0:  # no sound data at all: the microphone was unplugged or switched
                    self._reopen_mic()
                continue
            try:
                self._on_frame(frame)
            except Exception:  # noqa: BLE001 - one bad recording must not leave Jarvis deaf
                log.exception("voice loop error")
                self._busy.clear()
                self.emit("state", {"state": "idle"})

    def _reopen_mic(self):
        try:
            if self._stream:
                self._stream.close()
            if not self._speaking.is_set():  # refresh the device list, but never cut off speech
                sd._terminate()
                sd._initialize()
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                          blocksize=FRAME, callback=self._on_audio)
            self._stream.start()
            if self._mic_error:
                self.emit("notice", {"text": "The microphone is working again."})
            self._mic_error = ""
        except Exception as e:  # noqa: BLE001 - still no microphone, try again in 5 s
            if not self._mic_error:
                log.warning("microphone lost: %s", e)
                self.emit("notice", {"text": "I can't hear you: the microphone is gone."})
            self._mic_error = str(e) or "gone"

    def _on_frame(self, frame):
        if self._speaking.is_set() or not self.mic_on:
            return
        req = self._answer_req
        if req and not req["done"].is_set():
            audio = self._record(wait_s=6, max_s=6)
            req["text"] = self.transcribe(audio, req["lang"]) if audio is not None else ""
            req["done"].set()
            return
        if self._trigger.is_set():
            self._trigger.clear()
            self._command()
            return
        if self._wake is None or self._busy.is_set():
            return
        level = _rms(frame)
        scores = self._wake.predict(frame)
        threshold = min(0.9, max(0.2, 1.0 - float(self.settings["wake_sensitivity"])))
        if scores and max(scores.values()) >= threshold:
            self._wake.reset()
            self._command()
        elif self.settings["clap_to_wake"] and self._double_clap(level) and not self._gaming():
            self._command()
        else:
            self._noise = 0.97 * self._noise + 0.03 * min(level, 3000)

    def _gaming(self) -> bool:
        """Games are loud (gunshots, explosions): no clap wake-ups while one is fullscreen."""
        from .overlay import fullscreen_app_active
        return bool(self.settings["game_mode"]) and fullscreen_app_active()

    def _double_clap(self, level: float) -> bool:
        """Two short, sharp sound spikes 0.15-0.9 s apart."""
        now = time.time()
        spike = level > max(self._noise * 10, 3500) and level > self._prev_level * 4
        self._prev_level = level
        if not spike:
            return False
        self._claps = [t for t in self._claps if now - t < 0.9] + [now]
        if len(self._claps) >= 2 and now - self._claps[-2] > 0.15:
            self._claps.clear()
            return True
        return False

    def _record(self, wait_s: float = 5, max_s: float = 14):
        """Record until the speaker pauses. None if nobody spoke."""
        chunks, started, quiet, n = [], False, 0, 0
        threshold = max(self._noise * 2.5, 380)
        start = time.time()
        while True:
            try:
                frame = self._q.get(timeout=1)
            except queue.Empty:
                if time.time() - start > max_s:
                    break
                continue
            chunks.append(frame)
            level = _rms(frame)
            n += 1
            if n % 2 == 0:
                self.emit("level", {"v": round(min(1.0, level / 4000), 3)})
            if level > threshold:
                started, quiet = True, 0
            elif started:
                quiet += 1
            elapsed = time.time() - start
            if started and quiet >= END_SILENCE_FRAMES:
                break
            if not started and elapsed > wait_s:
                return None
            if elapsed > max_s:
                break
        return np.concatenate(chunks) if chunks else None

    def _command(self):
        if not self.stt_ready:
            self.emit("notice", {"text": "Speech recognition is still loading."})
            return
        self._busy.set()
        handed_off = False
        try:
            if self.on_wake:
                self.on_wake()
            self._chime()
            self.emit("state", {"state": "listening"})
            audio = self._record()
            if audio is None:
                self.emit("state", {"state": "idle"})
                return
            self.emit("state", {"state": "transcribing"})
            text = self.transcribe(audio)
            text = re.sub(r"^\W*(hey|hi|okay|ok)?[\s,]*jarvis\W*", "", text, flags=re.I).strip()
            if text.lower() in HALLUCINATIONS:
                self.emit("state", {"state": "idle"})
                return
            handed_off = True
            threading.Thread(target=self.on_command, args=(text, "voice"), daemon=True).start()
        finally:
            if not handed_off:
                self._busy.clear()

    def transcribe(self, audio: np.ndarray, lang: str = "") -> str:
        samples = audio.astype(np.float32) / 32768.0
        lang = lang or self.settings["language"]
        english_only = self.settings["whisper_model"].endswith(".en")
        segments, info = self._stt.transcribe(
            samples, language="en" if english_only else (None if lang == "auto" else lang),
            beam_size=1, vad_filter=True, condition_on_previous_text=False, without_timestamps=True,
            initial_prompt="Jarvis.")
        text = " ".join(s.text.strip() for s in segments).strip()
        if info.language and (info.language_probability or 0) > 0.5:
            self.last_lang = settle(info.language, text, windows_language())
        return text

    def current_voice(self, lang: str = "") -> str:
        lang = lang or self.reply_lang()
        return self.settings["voice"] if lang == "en" else voices(lang)[0]

    def voice_for(self, sentence: str) -> str:
        """The voice for a sentence he is about to say. Usually the user's language, but "how do you say
        good morning in Japanese?" needs a Japanese one."""
        own_words = re.sub(r"(?<!\w)'[^']+'(?!\w)", " ", sentence)  # an English song title doesn't make it an English sentence
        return self.current_voice(detect(own_words, self.reply_lang()))

    def stream(self) -> "SpeechStream":
        """Speak sentences as they arrive: the next sentence is synthesised while one plays."""
        return SpeechStream(self)

    # ------------------------------------------------------------ speaking

    def _chime(self):
        t = np.linspace(0, 0.09, int(24000 * 0.09), endpoint=False)
        fade = np.minimum(1, np.minimum(t, t[::-1]) * 60)
        tone = np.concatenate([np.sin(2 * np.pi * 880 * t), np.sin(2 * np.pi * 1320 * t)])
        try:
            sd.play((np.tile(fade, 2) * tone * 0.18).astype(np.float32), 24000)
        except sd.PortAudioError:  # no speakers: listening still works
            log.warning("no audio output for the chime")

    def stop_speaking(self):
        self._stop_speech.set()
        sd.stop()

    def speak(self, text: str, lang: str = ""):
        """Say something. lang="en" for Jarvis's own fixed English sentences."""
        text = clean_for_speech(text)
        if not text or not self.settings["voice_enabled"]:
            return
        with self._speak_lock:
            self._speaking.set()
            self._stop_speech.clear()
            try:
                try:
                    pcm, rate = self._neural_voice(text, self.current_voice(lang))
                except Exception:  # noqa: BLE001 - no internet etc. -> offline Windows voice
                    log.exception("edge-tts failed, using Windows voice")
                    pcm = None
                if pcm is not None:
                    self.emit("speak", {"env": _envelope(pcm, rate), "dur": round(len(pcm) / rate, 2)})
                    sd.play(pcm, rate)
                    self._wait_for_sound(len(pcm) / rate)
                else:
                    self.emit("speak", {"env": [], "dur": round(len(text) / 14, 2)})
                    self._windows_voice(text)
            except Exception:  # noqa: BLE001 - no speakers etc.: the text is still on screen
                log.warning("couldn't speak", exc_info=True)
            finally:
                self.emit("speak_end", {})
                time.sleep(0.15)
                self._drain()
                if self._wake is not None:
                    self._wake.reset()
                self._speaking.clear()

    def _wait_for_sound(self, seconds):
        """Until the sound has really been played, so the next sentence follows without a gap."""
        end = time.time() + seconds + 1
        while time.time() < end and sd.get_stream().active and not self._stop_speech.is_set():
            time.sleep(0.02)
        sd.stop()

    def _neural_voice(self, text: str, voice: str = ""):
        import edge_tts
        import miniaudio

        async def fetch(name):
            comm = edge_tts.Communicate(text, name, rate=self.settings["voice_rate"])
            data = bytearray()
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    data.extend(chunk["data"])
            return bytes(data)

        voice = voice or self.current_voice()
        lang = next((code for code in LANGUAGES if voice in voices(code)), "en")
        names = [v for v in dict.fromkeys([voice, *voices(lang)]) if v not in self._silent_voices] or [voice]
        mp3 = b""
        for name in (names[0], *names):  # now and then the service answers with silence: try again, then another voice
            try:
                mp3 = asyncio.run(fetch(name))
            except edge_tts.exceptions.NoAudioReceived:
                mp3 = b""
            if mp3:
                break
        else:
            raise RuntimeError(f"no voice answered for {lang}")
        if name != names[0]:
            log.info("voice %s is silent, using %s", names[0], name)
            self._silent_voices.add(names[0])
        decoded = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16,
                                   nchannels=1, sample_rate=24000)
        return _trim_silence(np.frombuffer(decoded.samples, dtype=np.int16), 24000), 24000

    def _windows_voice(self, text: str):
        import comtypes
        import pyttsx3
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        engine = pyttsx3.init()
        for v in engine.getProperty("voices"):
            if "GB" in (v.id or "") or "George" in (v.name or ""):
                engine.setProperty("voice", v.id)
                break
        engine.say(text)
        engine.runAndWait()
        engine.stop()


class SpeechStream:
    """Pipelined speech: add() sentences while the reply streams in, play() speaks them in order."""

    def __init__(self, voice: Voice):
        self.v = voice
        self.texts = queue.Queue()
        self.audio = queue.Queue(maxsize=4)
        threading.Thread(target=self._synthesise, daemon=True).start()

    def add(self, text: str):
        text = clean_for_speech(text)
        if text and self.v.settings["voice_enabled"]:
            self.texts.put(text)

    def finish(self):
        self.texts.put(None)

    def _synthesise(self):
        while (text := self.texts.get()) is not None:
            if self.v._stop_speech.is_set():
                continue
            try:
                self.audio.put((text, self.v._neural_voice(text, self.v.voice_for(text))))
            except Exception:  # noqa: BLE001 - offline -> Windows voice
                log.warning("edge-tts failed, using Windows voice", exc_info=True)
                self.audio.put((text, None))
        self.audio.put(None)

    def play(self):
        """Blocks until everything added before finish() has been spoken (or Esc stopped it)."""
        v = self.v
        v._stop_speech.clear()
        while (item := self.audio.get()) is not None:
            if v._stop_speech.is_set():
                continue
            text, pcm = item
            with v._speak_lock:  # held per sentence only, so confirmations can still speak
                v._speaking.set()
                try:
                    if pcm is None:
                        v.emit("speak", {"env": [], "dur": round(len(text) / 14, 2)})
                        v._windows_voice(text)
                    else:
                        samples, rate = pcm
                        v.emit("speak", {"env": _envelope(samples, rate), "dur": round(len(samples) / rate, 2)})
                        sd.play(samples, rate)
                        v._wait_for_sound(len(samples) / rate)
                except Exception:  # noqa: BLE001 - no speakers: skip the sound, keep going
                    log.warning("couldn't play speech", exc_info=True)
                finally:
                    v._speaking.clear()
        v.emit("speak_end", {})
        time.sleep(0.15)
        v._drain()
        if v._wake is not None:
            v._wake.reset()


def _trim_silence(pcm: np.ndarray, rate: int, keep_s: float = 0.16) -> np.ndarray:
    """The voices come with up to a second of silence at the end, which made him pause oddly between sentences."""
    loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > 250)
    if not len(loud):
        return pcm
    return pcm[max(0, loud[0] - int(rate * 0.04)):loud[-1] + int(rate * keep_s)]


def _envelope(pcm: np.ndarray, rate: int, step_s: float = 0.05) -> list:
    step = int(rate * step_s)
    n = max(1, len(pcm) // step)
    frames = pcm[: n * step].astype(np.float32).reshape(n, step)
    env = np.sqrt((frames ** 2).mean(axis=1))
    peak = float(env.max()) or 1.0
    return [round(float(v / peak), 2) for v in env]
