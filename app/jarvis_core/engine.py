"""Jarvis's own AI engine: llama.cpp's llama-server, running hidden in the background.

The all-in-one installer puts the engine and the models into <install folder>/ai. If a model is missing
(small installer), it is downloaded once and checked.

The server listens on 127.0.0.1 only, on a random port and with a random key, so neither web pages nor
other programs can use it. Windows ends it together with Jarvis, whatever happens to Jarvis.
"""
import base64
import ctypes
import hashlib
import json
import logging
import os
import secrets
import socket
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

import requests

from .config import BUNDLED_AI, DATA_DIR, MODELS_DIR

log = logging.getLogger("jarvis.engine")

SLEEP_AFTER_S = 15 * 60  # unused for this long: give the graphics memory back (games!). Waking up takes seconds.
HF = "https://huggingface.co/{repo}/resolve/{rev}/{file}"
# (file, bytes, sha256). A fixed revision: what was tested is what everybody gets.
MODELS = {
    "qwen3.5-4b": {
        "repo": "ggml-org/Qwen3.5-4B-GGUF", "rev": "8d43d974efc48399cb58957ad49c8b26bf5a109c",
        "files": [
            ("Qwen3.5-4B-Q4_K_M.gguf", 3032091584, "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14"),
            ("mmproj-Qwen3.5-4B-Q8_0.gguf", 366894560, "5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654")]},
}


class EngineError(Exception):
    """Something the user should hear about in plain words."""


# ---------------------------------------------------------------- model files

def _find(name: str, size: int) -> Path | None:
    for folder in (BUNDLED_AI / "llm", MODELS_DIR / "llm"):
        path = folder / name
        if path.is_file() and path.stat().st_size == size:
            return path
    return None


def model_files(model: str) -> list[Path] | None:
    """[language model, vision part], or None if something is missing."""
    paths = [_find(name, size) for name, size, _ in MODELS[model]["files"]]
    return paths if all(paths) else None


def download_model(model: str, on_progress):
    """Fetch what's missing. Continues a download that was interrupted. on_progress(done_bytes, total_bytes)."""
    spec, folder = MODELS[model], MODELS_DIR / "llm"
    folder.mkdir(parents=True, exist_ok=True)
    todo = [f for f in spec["files"] if not _find(f[0], f[1])]
    total, done = sum(f[1] for f in todo), 0
    for name, size, sha in todo:
        part = folder / (name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        if have < size:
            headers = {"Range": f"bytes={have}-"} if have else {}
            with requests.get(HF.format(repo=spec["repo"], rev=spec["rev"], file=name), headers=headers, stream=True, timeout=60) as r:
                r.raise_for_status()
                if have and r.status_code != 206:  # the server starts over
                    have = 0
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        on_progress(done + have, total)
        digest = hashlib.sha256()
        with open(part, "rb") as f:
            while chunk := f.read(1 << 22):
                digest.update(chunk)
        if digest.hexdigest() != sha:
            part.unlink()
            raise EngineError("The AI model arrived damaged, so I deleted it. Please try again.")
        part.replace(folder / name)
        done += size


# ---------------------------------------------------------------- tie the server's life to ours

class _Limits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("Basic", _Limits), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kill_with_me(process: subprocess.Popen):
    """Put the server into a job that Windows closes when Jarvis ends, even after a crash. A leftover server
    would keep gigabytes of memory and lock its files during updates. Returns the job, which must stay referenced."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, info = k.CreateJobObjectW(None, None), _ExtendedLimits()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (job and k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and k.AssignProcessToJobObject(job, int(process._handle))):
        log.warning("couldn't tie the AI engine to Jarvis (error %s)", ctypes.get_last_error())
    return job


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- the engine

class Engine:
    def __init__(self, settings):
        self.settings = settings
        self.url = ""  # http://127.0.0.1:port once it runs (tests point this at a stand-in)
        self.key = secrets.token_hex(16)
        self.on_cpu = False  # True after the graphics card turned out not to work
        self._process = self._job = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------ starting and stopping

    @property
    def model(self) -> str:
        return self.settings["model"]

    def running(self) -> bool:
        if not self.url or (self._process and self._process.poll() is not None):
            return False
        try:
            return requests.get(self.url + "/health", timeout=3).status_code == 200
        except requests.RequestException:
            return False

    def start(self):
        """Start the server and wait until the model is loaded. Raises EngineError."""
        with self._lock:
            if self.running():
                return
            self.stop()
            exe = BUNDLED_AI / "engine" / "llama-server.exe"
            if not exe.is_file():
                raise EngineError("My AI engine is missing. Your antivirus may have removed it; please install Jarvis again.")
            files = model_files(self.model)
            if not files:
                raise EngineError("My AI model isn't downloaded yet.")
            if not self.on_cpu and self._launch(exe, files):
                return
            self.on_cpu = True  # a broken graphics driver must not make Jarvis useless, only slower
            log.warning("the AI engine didn't start on the graphics card, using the processor")
            if not self._launch(exe, files):
                raise EngineError("My AI engine couldn't start. The details are in engine.log in the data folder.")

    def _launch(self, exe: Path, files: list[Path]) -> bool:
        port = _free_port()
        args = [str(exe), "-m", str(files[0]), "--mmproj", str(files[1]), "--host", "127.0.0.1", "--port", str(port),
                "-c", str(self.settings["context_size"]), "-np", "1",
                # Small portions: Windows resets a graphics driver that is busy with one job for more than 2 seconds.
                "-ub", "256", "-b", "512", "--cache-ram", "512", "--offline", "--no-ui", "--no-slots",
                "--sleep-idle-seconds", str(SLEEP_AFTER_S), "--log-file", str(DATA_DIR / "engine.log")]
        if self.on_cpu:
            args += ["--device", "none", "--no-mmproj-offload"]
        engine_log = DATA_DIR / "engine.log"
        if engine_log.exists():
            engine_log.replace(DATA_DIR / "engine-previous.log")  # after a crash, that's the interesting one
        # The key goes through the environment: a command line can be read by every program.
        env = {**os.environ, "LLAMA_API_KEY": self.key}
        self._process = subprocess.Popen(args, cwd=exe.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self._job = _kill_with_me(self._process)
        self.url = f"http://127.0.0.1:{port}"
        deadline, started = time.time() + 240, time.time()
        while time.time() < deadline and self._process.poll() is None:
            if self.running():
                log.info("AI engine ready after %.1f s (%s, %s)", time.time() - started, self.model, "processor" if self.on_cpu else "auto")
                return True
            time.sleep(0.25)
        log.warning("AI engine stopped with code %s", self._process.poll())
        self.stop()
        return False

    def stop(self):
        with self._lock:
            process, self._process = self._process, None
            if process:
                self.url = ""
                process.kill()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    log.warning("the AI engine is slow to stop")
            if self._job:
                ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(self._job))
                self._job = None

    # ------------------------------------------------------------ talking to the model

    def _post(self, body: dict, stream: bool):
        """One request. If the server died in the meantime (driver crash, killed), start it again once."""
        for attempt in (1, 2):
            if not self.url or (self._process and self._process.poll() is not None):
                self.start()
            try:
                r = requests.post(self.url + "/v1/chat/completions", json=body, stream=stream, timeout=(10, 600),
                                  headers={"Authorization": f"Bearer {self.key}"})
            except requests.ConnectionError:
                if attempt == 2 or not self._process:
                    raise
                time.sleep(0.5)
                continue
            if r.status_code != 200:
                try:
                    message = r.json()["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    message = f"HTTP {r.status_code}"
                raise EngineError(message)
            r.encoding = "utf-8"
            return r

    @staticmethod
    def _body(messages, schema, max_tokens, temperature) -> dict:
        body = {"messages": to_openai(messages), "max_tokens": max_tokens, "cache_prompt": True, "temperature": temperature,
                "top_p": 0.8, "top_k": 20, "chat_template_kwargs": {"enable_thinking": False}}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        else:
            body["repeat_penalty"] = 1.05  # small models can get stuck repeating a word, above all in smaller languages
        return body

    def text(self, messages, schema=None, max_tokens=1000, temperature=0.6) -> str:
        """A complete answer. With a schema, the engine can only write JSON that fits it."""
        with self._post(self._body(messages, schema, max_tokens, temperature), stream=False) as r:
            return r.json()["choices"][0]["message"].get("content") or ""

    def stream(self, messages, schema=None, max_tokens=1000, temperature=0.6):
        """Yields the answer piece by piece. Closing the generator hangs up, which makes the server stop too."""
        with self._post({**self._body(messages, schema, max_tokens, temperature), "stream": True}, stream=True) as r:
            for line in r.iter_lines():
                if not line.startswith(b"data: ") or line == b"data: [DONE]":
                    continue
                event = json.loads(line[6:])
                if "error" in event:
                    raise EngineError(str(event["error"].get("message", event["error"])))
                for choice in event.get("choices", []):
                    piece = (choice.get("delta") or {}).get("content")
                    if piece:
                        yield piece


def to_openai(messages: list) -> list:
    """Pictures (JPEG bytes in "images") become data URLs, everything else stays as it is."""
    out = []
    for m in messages:
        content = m["content"]
        if m.get("images"):
            content = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}} for i in m["images"]]
            content.append({"type": "text", "text": m["content"]})
        out.append({"role": m["role"], "content": content})
    return out
