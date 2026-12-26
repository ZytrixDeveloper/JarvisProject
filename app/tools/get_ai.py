"""Puts together vendor/ai: the AI engine and every model that the all-in-one installer contains.
Usage: python tools/get_ai.py     (downloads what's missing, about 4 GB in total, and checks every file)

  vendor/ai/engine         llama.cpp server (Vulkan: works on NVIDIA, AMD and Intel graphics, or the processor)
  vendor/ai/llm            Qwen3.5 4B: language model + vision part
  vendor/ai/whisper-small  speech recognition
  vendor/ai/wakeword       "Hey Jarvis"
"""
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from jarvis_core.engine import HF, MODELS  # noqa: E402

VENDOR, AI = ROOT / "vendor", ROOT / "vendor" / "ai"
ENGINE_BUILD = "b13721"
ENGINE_ZIP = (f"llama-{ENGINE_BUILD}-bin-win-vulkan-x64.zip", "3f70ff3e095674ff18579206c09eaf1a19f662b59fdea535fca6d7a589bdc2f5")
ENGINE_FILES = ("llama-server.exe", "llama-server-impl.dll", "llama-common.dll", "llama.dll", "mtmd.dll", "ggml.dll",
                "ggml-base.dll", "ggml-vulkan.dll", "libomp.dll")  # and every ggml-cpu-*.dll
WHISPER = ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", {
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "config.json": "", "tokenizer.json": "", "vocabulary.txt": ""})
WAKE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
WAKE_FILES = ("hey_jarvis_v0.1.onnx", "melspectrogram.onnx", "embedding_model.onnx")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, path: Path, sha: str = ""):
    if path.exists() and (not sha or sha256(path) == sha):
        return
    print("downloading", path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis build"}), timeout=60) as r, open(part, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    if sha and sha256(part) != sha:
        part.unlink()
        sys.exit(f"{path.name}: wrong checksum, not using it")
    part.replace(path)


def main():
    name, sha = ENGINE_ZIP
    fetch(f"https://github.com/ggml-org/llama.cpp/releases/download/{ENGINE_BUILD}/{name}", VENDOR / name, sha)
    engine = AI / "engine"
    engine.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(VENDOR / name) as z:
        for info in z.infolist():
            file = Path(info.filename).name
            if file in ENGINE_FILES or file.startswith("ggml-cpu-"):
                (engine / file).write_bytes(z.read(info))
            elif file.upper().startswith("LICENSE"):
                (engine / "LICENSE-llama.cpp.txt").write_bytes(z.read(info))
    for dll in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):  # not every Windows has them
        shutil.copy(Path(r"C:\Windows\System32") / dll, engine / dll)
    spec = MODELS["qwen3.5-4b"]
    for file, _, sha in spec["files"]:
        fetch(HF.format(repo=spec["repo"], rev=spec["rev"], file=file), AI / "llm" / file, sha)
    repo, rev, files = WHISPER
    for file, sha in files.items():
        fetch(HF.format(repo=repo, rev=rev, file=file), AI / "whisper-small" / file, sha)
    for file in WAKE_FILES:
        fetch(WAKE + file, AI / "wakeword" / file)
    size = sum(f.stat().st_size for f in AI.rglob("*") if f.is_file())
    print(f"vendor/ai is complete: {size / 1e9:.2f} GB")


if __name__ == "__main__":
    main()
