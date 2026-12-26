"""Timers and reminders that survive a restart of Jarvis (and the PC going to sleep)."""
import json
import logging
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger("jarvis.reminders")
LATE_S = 120  # later than this = the user missed it (Jarvis was closed or the PC slept)


def write_json(path: Path, data):
    """Write to a temporary file first, so a crash can never leave a half-written file behind."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
    tmp.replace(path)


class Reminders:
    def __init__(self, path: Path, on_due):
        self.path = path
        self.on_due = on_due  # on_due(item, late: bool)
        self._lock = threading.Lock()
        self._started = False
        try:
            items = json.loads(path.read_text("utf-8"))
            self._items = [i for i in items if isinstance(i, dict) and "when" in i and "text" in i]
        except (OSError, ValueError, TypeError):
            self._items = []

    def add(self, when: float, text: str, kind: str) -> dict:
        item = {"id": uuid.uuid4().hex[:8], "when": when, "text": text, "kind": kind}
        with self._lock:
            self._items.append(item)
            write_json(self.path, self._items)
        return item

    def all(self) -> list[dict]:
        with self._lock:
            return sorted(self._items, key=lambda i: i["when"])

    def cancel(self, about: str) -> list[dict]:
        """Remove the ones whose text or kind contains `about` ("all" removes everything)."""
        word = about.lower().strip()
        with self._lock:
            gone = [i for i in self._items if word in ("all", "everything") or word in f"{i['text']} {i['kind']}".lower()]
            self._items = [i for i in self._items if i not in gone]
            write_json(self.path, self._items)
        return gone

    def check(self, now: float | None = None):
        now = time.time() if now is None else now
        with self._lock:
            due = [i for i in self._items if i["when"] <= now]
            if due:
                self._items = [i for i in self._items if i not in due]
                write_json(self.path, self._items)
        for item in sorted(due, key=lambda i: i["when"]):
            try:
                self.on_due(item, now - item["when"] > LATE_S)
            except Exception:  # noqa: BLE001 - one bad reminder must not stop the others
                log.exception("reminder failed")

    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._loop, name="reminders", daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.check()
            except Exception:  # noqa: BLE001 - e.g. disk full
                log.exception("reminder check failed")
            time.sleep(1)
