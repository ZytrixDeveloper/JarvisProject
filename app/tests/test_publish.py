"""The "Publish update" tool, with Git, GitHub and the build replaced."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis_core import config, updater

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import publish  # noqa: E402


class PublishTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.config, self.web, self.notes = self.dir / "config.py", self.dir / "config.js", self.dir / "notes.md"
        self.config.write_text('X = 1\nAPP_VERSION = "0.3.0"\n')
        self.web.write_text('VERSION: "0.3.0",\n')
        self.notes.write_text("old notes\n")
        self.setup_exe = self.dir / "Jarvis-Setup.exe"
        self.setup_exe.write_bytes(b"MZ setup")
        engine = self.dir / "vendor/ai/engine"
        engine.mkdir(parents=True)
        (engine / "llama-server.exe").write_bytes(b"")
        self.log, self.shown, self.body = [], [], ""
        self.online = {"tagName": "v0.3.0", "body": "x"}
        self.behind = "0"

        def git(*a):
            self.log.append(("git", *a))
            return {"branch": "main", "rev-list": self.behind, "status": " M x", "rev-parse": "c" * 40}.get(a[0], "")

        def gh(*a):
            self.log.append(("gh", *a[:3]))
            if a[:2] == ("release", "create"):
                self.assertIn("--draft", a)
                self.body = Path(a[a.index("--notes-file") + 1]).read_text("utf-8")
            return ""

        for name, value in (("CONFIG", self.config), ("WEB_CONFIG", self.web), ("NOTES", self.notes), ("ROOT", self.dir), ("git", git), ("gh", gh),
                            ("self_test", lambda v: "ok"), ("wait_until_live", lambda v, s: "live")):
            self.patch(publish, name, value)
        for name, value in (("run", lambda *a, **k: None), ("build_app", lambda: self.log.append(("build",))), ("build_installer", lambda: self.setup_exe), ("iscc", lambda: None)):
            self.patch(publish.build, name, value)
        self.p = publish.Publisher(lambda *a: self.shown.append(a))
        self.p.latest = lambda: self.online

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)

    def public(self):
        return [c for c in self.log if c[0] == "gh" or c[:2] in (("git", "push"), ("git", "commit"))]

    def test_publishes_in_the_right_order(self):
        self.assertIn("v0.3.1", self.p.publish("0.3.1", "- New things", False))
        self.assertEqual([c[:3] for c in self.public()], [("git", "commit", "-m"), ("git", "push", "origin"), ("gh", "release", "create"), ("gh", "release", "edit")])
        self.assertLess(self.log.index(("build",)), self.log.index(("git", "add", "-A")))
        self.assertIn('"0.3.1"', self.config.read_text())
        self.assertIn('"0.3.1"', self.web.read_text())
        self.assertFalse(any("--force" in c or "-f" in c for c in self.log))
        self.assertEqual({s for s, state, _ in self.shown if state == "ok"}, {s for s, _ in publish.STEPS})

    def test_a_failed_build_changes_nothing(self):
        self.patch(publish.build, "build_app", mock.Mock(side_effect=RuntimeError("PyInstaller failed")))
        with self.assertRaises(RuntimeError):
            self.p.publish("0.3.1", "- New", False)
        self.assertEqual(self.public(), [])
        self.assertIn('"0.3.0"', self.config.read_text())
        self.assertEqual(self.notes.read_text(), "old notes\n")
        self.assertEqual(self.shown[-1][:2], ("build", "fail"))

    def test_broken_app_is_never_published(self):
        self.patch(publish, "self_test", mock.Mock(side_effect=RuntimeError("didn't start")))
        with self.assertRaises(RuntimeError):
            self.p.publish("0.3.1", "- New", False)
        self.assertEqual(self.public(), [])

    def test_refuses_bad_input(self):
        for version, notes in (("0.3", "x"), ("0.3.0", "x"), ("0.2.9", "x"), ("0.3.1", "  "), ("0.3.1; rm", "x")):
            with self.assertRaises(RuntimeError, msg=version):
                self.p.publish(version, notes, False)
        self.behind = "2"
        with self.assertRaisesRegex(RuntimeError, "newer code"):
            self.p.publish("0.3.1", "x", False)
        self.assertEqual(self.public(), [])

    def test_rehearsal_leaves_no_trace(self):
        self.p.rehearse = True
        self.assertEqual(self.p.publish("0.4.0", "- New", True), "")
        self.assertEqual(self.public(), [])
        self.assertIn('"0.3.0"', self.config.read_text())

    def test_required_updates(self):
        def offered(body, current):
            rel = {"tag_name": "v9.0.0", "body": body, "assets": [{"name": "Jarvis-Setup.exe", "browser_download_url": "u", "size": 1, "digest": "sha256:0"}]}
            with mock.patch.object(updater.requests, "get", return_value=mock.Mock(status_code=200, json=lambda: rel)), mock.patch.object(updater, "APP_VERSION", current):
                return updater.check()
        self.p.publish("0.3.1", "- Security fix", True)
        info = offered(self.body, "0.3.0")
        self.assertEqual((info["required"], info["notes"]), (True, "- Security fix"))
        self.assertFalse(offered(self.body, "0.3.1")["required"])
        # An optional update afterwards still insists for people who skipped the required one.
        self.online = {"tagName": "v0.3.1", "body": self.body}
        self.p.publish("0.3.2", "- Small things", False)
        self.assertTrue(offered(self.body, "0.3.0")["required"])
        self.assertFalse(offered(self.body, "0.3.1")["required"])
        self.assertFalse(offered("no marker", "0.1.0")["required"])

    def test_the_real_version_lines_are_found(self):
        self.assertRegex((publish.build.APP / "jarvis_core/config.py").read_text("utf-8"), rf'(?m)^APP_VERSION = "{config.APP_VERSION}"$')
        self.assertIn(f'VERSION: "{config.APP_VERSION}"', (publish.build.APP.parent / "website/assets/config.js").read_text("utf-8"))
        self.assertEqual(publish.suggest("0.3.9"), "0.3.10")


if __name__ == "__main__":
    unittest.main()
