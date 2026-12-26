"""The "Publish update" window. Start it with "Publish Update.bat" in the project folder.

One click: run the tests, set the new version, build Jarvis and the installer, start the built Jarvis once to see that
it works, save everything in Git, and publish it on GitHub. From then on the website offers the new version and every
installed Jarvis asks for the update (or insists on it, if you tick "Everyone must update").

Nothing goes public before the very last step. If something fails earlier, the version number is set back.
`--rehearse` does everything except saving in Git and publishing."""
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build  # noqa: E402
from build import APP, CONFIG, ROOT  # noqa: E402
from jarvis_core.config import GITHUB_REPO  # noqa: E402
from jarvis_core.updater import MINIMUM  # noqa: E402

NOTES, WEB_CONFIG = ROOT / "installer" / "release-notes.md", ROOT / "website" / "assets" / "config.js"
ASSET = "Jarvis-Setup.exe"
STEPS = [("check", "Check that everything is ready"), ("tests", "Run all tests"), ("build", "Build Jarvis"), ("installer", "Build the installer"),
         ("start", "Start the new Jarvis once"), ("git", "Save the code"), ("upload", "Upload to GitHub"), ("live", "Publish and check")]


def tool(name: str, fallback) -> str:
    import shutil
    found = shutil.which(name) or next((str(p) for p in fallback if p.is_file()), "")
    if not found:
        raise RuntimeError(f"{name} is missing on this PC.")
    return found


def git(*args) -> str:
    exe = tool("git", [Path(r"C:\Program Files\Git\cmd\git.exe")])
    return _output([exe, *args])


def gh(*args) -> str:
    packages = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    return _output([tool("gh", packages.glob("GitHub.cli_*/bin/gh.exe")), *args])


def _output(args) -> str:
    r = subprocess.run([str(a) for a in args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"}, creationflags=0x08000000)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-600:] or f"{Path(str(args[0])).name} failed")
    return r.stdout.strip()


def number(version: str) -> tuple:
    return tuple(int(n) for n in version.split("."))


def suggest(version: str) -> str:
    a, b, c = number(version)
    return f"{a}.{b}.{c + 1}"


def write_versions(version: str):
    for path, pattern in ((CONFIG, r'(APP_VERSION = ")[^"]+'), (WEB_CONFIG, r'(VERSION: ")[^"]+')):
        text = path.read_bytes().decode("utf-8")
        new, n = re.subn(pattern, rf"\g<1>{version}", text)
        if n != 1:
            raise RuntimeError(f"can't find the version in {path.name}")
        path.write_bytes(new.encode("utf-8"))


class Publisher:
    def __init__(self, show, rehearse=False):
        self.show = show  # show(step, state, detail)
        self.rehearse = rehearse

    def latest(self) -> dict:
        try:
            return json.loads(gh("release", "view", "-R", GITHUB_REPO, "--json", "tagName,body"))
        except RuntimeError as e:
            if "not found" in str(e).lower():
                return {"tagName": "v0.0.0", "body": ""}
            raise

    def state(self) -> dict:
        """What the window shows at the start."""
        here = build.version()
        try:
            online, problem = self.latest()["tagName"].lstrip("v"), ""
        except Exception as e:  # noqa: BLE001 - shown in the window
            online, problem = "", f"GitHub can't be reached: {str(e)[:160]}"
        notes = NOTES.read_text("utf-8") if NOTES.exists() else ""
        return {"here": here, "online": online, "problem": problem, "rehearse": self.rehearse, "steps": STEPS,
                "next": here if online and number(here) > number(online) else suggest(online or here),
                "notes": MINIMUM.sub("\n", notes).strip() if not online or number(here) > number(online) else ""}

    def publish(self, version: str, notes: str, required: bool) -> str:
        """Returns the address of the release. Raises with a readable message."""
        version, notes = version.strip().lstrip("v"), notes.replace("\r\n", "\n").strip()
        before = {p: p.read_bytes() for p in (CONFIG, WEB_CONFIG, NOTES)}
        step, committed = "check", False
        try:
            self.show(step, "run", "")
            if not re.fullmatch(r"\d+\.\d+\.\d+", version):
                raise RuntimeError("The version needs three numbers, like 0.3.1.")
            if not notes:
                raise RuntimeError("Write at least one line about what's new. Users see it in the update window.")
            old = self.latest()
            if number(version) <= number(old["tagName"].lstrip("v")):
                raise RuntimeError(f"Version {old['tagName']} is already online, so the new one has to be higher.")
            build.iscc()
            if not (ROOT / "vendor" / "ai" / "engine" / "llama-server.exe").is_file():
                raise RuntimeError("The AI engine is missing in vendor/ai. Run tools/get_ai.py first.")
            branch = git("branch", "--show-current")
            if not branch:
                raise RuntimeError("Git isn't on a branch right now.")
            git("fetch", "origin", "main")
            if git("rev-list", "--count", "HEAD..origin/main") != "0":
                raise RuntimeError("GitHub has newer code than this PC. Bring it here first (git pull), then publish.")
            # Remember the oldest version that may skip updates, also when this update is optional.
            minimum = version if required else (MINIMUM.search(old.get("body") or "") or [None, ""])[1]
            self.show(step, "ok", f"{old['tagName'].lstrip('v')} is online now")

            step = "tests"
            self.show(step, "run", "")
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                jobs = [pool.submit(build.run, [sys.executable, "-B", "-m", "unittest", f"tests.{t}"], f"dist-{t}.log") for t in ("test_tools", "test_core", "test_designer", "test_publish")]
                for job in jobs:
                    job.result()
            self.show(step, "ok", "All passed")

            step = "build"
            self.show(step, "run", "Takes about two minutes")
            write_versions(version)
            NOTES.write_text(notes + "\n", "utf-8")
            build.build_app()
            self.show(step, "ok", "")
            step = "installer"
            self.show(step, "run", "Takes about a minute")
            setup = build.build_installer()
            size = setup.stat().st_size
            if size > 1_950_000_000:
                raise RuntimeError("The installer is too big for GitHub (2 GB).")
            self.show(step, "ok", f"{size / 1e6:.0f} MB")
            step = "start"
            self.show(step, "run", "")
            self.show(step, "ok", self_test(version))
            sha = hashlib.sha256(setup.read_bytes()).hexdigest()
            if self.rehearse:
                for name in ("git", "upload", "live"):
                    self.show(name, "skip", "Not in a rehearsal")
                return ""

            step = "git"
            self.show(step, "run", "")
            git("add", "-A")
            if git("status", "--porcelain"):
                git("commit", "-m", f"Jarvis v{version}")
            committed = True
            git("push", "origin", "HEAD:refs/heads/main")  # never forced: GitHub refuses if it doesn't fit
            commit = git("rev-parse", "HEAD")
            self.show(step, "ok", commit[:7])
            step = "upload"
            self.show(step, "run", f"{size / 1e6:.0f} MB")
            body = notes + (f"\n\n<!-- minimum: {minimum} -->\n" if minimum else "\n")
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "notes.md"
                file.write_text(body, "utf-8")
                # As a draft first, so nobody is offered an update that is still uploading.
                gh("release", "create", f"v{version}", setup, "--draft", "--target", commit, "--title", f"Jarvis v{version}", "--notes-file", file, "-R", GITHUB_REPO)
            self.show(step, "ok", "")
            step = "live"
            self.show(step, "run", "")
            gh("release", "edit", f"v{version}", "--draft=false", "--latest", "-R", GITHUB_REPO)
            self.show(step, "ok", wait_until_live(version, sha))
            return f"https://github.com/{GITHUB_REPO}/releases/tag/v{version}"
        except Exception as e:
            if not committed:
                for path, data in before.items():
                    path.write_bytes(data)
            self.show(step, "fail", str(e)[:700])
            raise
        finally:
            if self.rehearse:
                for path, data in before.items():
                    path.write_bytes(data)


def self_test(version: str) -> str:
    """Start the freshly built Jarvis.exe with --selftest: it loads all its parts and reports back."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = Path(tmp) / "report.json"
        subprocess.run([str(APP / "dist" / "Jarvis" / "Jarvis.exe"), "--selftest", str(report)], timeout=120, env={**os.environ, "APPDATA": tmp})
        if not report.exists():
            raise RuntimeError("The new Jarvis.exe didn't start. Your antivirus may have blocked it.")
        result = json.loads(report.read_text("utf-8"))
    if result["errors"]:
        raise RuntimeError("The new Jarvis.exe has a problem: " + "; ".join(result["errors"])[:400])
    if result["version"] != version:
        raise RuntimeError(f"The new Jarvis.exe says it is version {result['version']}.")
    return f"Works, {result['tools']} tools"


def wait_until_live(version: str, sha: str) -> str:
    """Look at it like an installed Jarvis does: is this version offered, with the right file?"""
    for _ in range(20):
        r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest", timeout=15, headers={"User-Agent": "Jarvis"})
        if r.ok and r.json()["tag_name"] == f"v{version}":
            asset = next((a for a in r.json()["assets"] if a["name"] == ASSET), {})
            if asset.get("digest") == f"sha256:{sha}":
                return "Online. The website and every Jarvis see it now"
            if asset.get("digest"):
                raise RuntimeError("The file on GitHub is different from the one on this PC. Delete the release and publish again.")
        time.sleep(3)
    raise RuntimeError("It was published, but GitHub doesn't show it yet. Look at the releases page in a few minutes.")


class Api:
    def __init__(self, rehearse):
        self.window = None
        self._publisher = Publisher(self._show, rehearse)
        self._busy = threading.Lock()

    def _show(self, step, state, detail):
        self.window.evaluate_js(f"step({json.dumps(step)},{json.dumps(state)},{json.dumps(detail)})")

    def state(self):
        return self._publisher.state()

    def publish(self, version, notes, required):
        if not self._busy.acquire(blocking=False):
            return

        def work():
            try:
                url = self._publisher.publish(version, notes, bool(required))
                self.window.evaluate_js(f"finished(true,{json.dumps(url)})")
            except Exception:  # noqa: BLE001 - already shown at its step
                self.window.evaluate_js("finished(false,'')")
            finally:
                self._busy.release()
        threading.Thread(target=work, daemon=True).start()

    def open(self, url):
        import webbrowser
        if str(url).startswith("https://"):
            webbrowser.open(url)


def main():
    if "--rehearse-now" in sys.argv:  # without a window
        p = Publisher(lambda *a: print(*a, flush=True), rehearse=True)
        s = p.state()
        print({k: v for k, v in s.items() if k not in ("steps", "notes")})
        p.publish(s["next"], s["notes"] or "Rehearsal", False)
        return
    import webview
    api = Api("--rehearse" in sys.argv)
    api.window = webview.create_window("Publish Jarvis", str(Path(__file__).with_name("publish.html")), js_api=api, width=880, height=760,
                                       min_size=(680, 600), background_color="#03090f")
    webview.start(private_mode=True)


if __name__ == "__main__":
    main()
