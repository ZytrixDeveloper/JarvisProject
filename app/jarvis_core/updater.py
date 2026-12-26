"""Self-update: looks for a newer Jarvis-Setup.exe on GitHub Releases and installs it."""
import hashlib
import logging
import os
import re
import subprocess
import tempfile

import requests

from .config import APP_VERSION, GITHUB_REPO

log = logging.getLogger("jarvis.updater")
LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ASSET = "Jarvis-Setup.exe"


# Written into the release notes by tools/publish.py: versions older than this have to update.
MINIMUM = re.compile(r"\s*<!--\s*minimum:\s*v?([\d.]+)\s*-->\s*")


def _version(text: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def check():
    """Info about a newer release, or None if Jarvis is up to date."""
    r = requests.get(LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "Jarvis"}, timeout=10)
    if r.status_code == 404:  # no published release yet
        return None
    r.raise_for_status()
    rel = r.json()
    if rel.get("draft") or rel.get("prerelease") or _version(rel["tag_name"]) <= _version(APP_VERSION):
        return None
    asset = next((a for a in rel.get("assets", []) if a["name"] == ASSET), None)
    if asset is None:
        return None
    body = rel.get("body") or ""
    minimum = MINIMUM.search(body)
    return {"version": rel["tag_name"].lstrip("v"), "current": APP_VERSION, "notes": MINIMUM.sub("\n", body).strip()[:2000],
            "required": bool(minimum) and _version(APP_VERSION) < _version(minimum.group(1)),
            "url": asset["browser_download_url"], "size": asset["size"], "digest": asset.get("digest") or ""}


def download(info: dict, on_progress) -> str:
    if not info["digest"].startswith("sha256:"):  # GitHub publishes one for every release file
        raise RuntimeError("This update has no checksum, so it can't be verified. Please download it from the website.")
    path = os.path.join(tempfile.gettempdir(), f"Jarvis-Setup-{info['version']}.exe")
    sha, done = hashlib.sha256(), 0
    with requests.get(info["url"], stream=True, timeout=30, headers={"User-Agent": "Jarvis"}) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                on_progress(done, info["size"] or done)
    if sha.hexdigest() != info["digest"].split(":", 1)[1]:
        os.remove(path)
        raise RuntimeError("The downloaded update failed its integrity check, so it was deleted.")
    return path


UPDATE_LOG = os.path.join(tempfile.gettempdir(), "Jarvis-Update.log")


def install(path: str):
    """Run the installer quietly; it closes Jarvis, updates the files and starts Jarvis again.
    Its log goes to %TEMP%\\Jarvis-Update.log."""
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                      "/FORCECLOSEAPPLICATIONS", f"/LOG={UPDATE_LOG}"], close_fds=True)
