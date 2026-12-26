"""The 3D model generator."""
import json
import tempfile
import unittest
from pathlib import Path

from jarvis_core import designer as d


def no_ai(*_):
    raise ConnectionError("no AI")


def loose_parts(parts):
    """Names of parts that touch neither the rest of the model nor the ground."""
    lo, hi = d.model_bounds(parts)
    gap = 0.02 * max(hi[k] - lo[k] for k in range(3))
    boxes = [d.bounds(p) for p in parts]
    seen = {i for i, b in enumerate(boxes) if b[0][1] <= gap}
    todo = list(seen)
    while todo:
        a = boxes[todo.pop()]
        for j, b in enumerate(boxes):
            if j not in seen and all(a[0][k] - gap <= b[1][k] and b[0][k] - gap <= a[1][k] for k in range(3)):
                seen.add(j)
                todo.append(j)
    return [parts[i]["name"] for i in range(len(parts)) if i not in seen]


class TemplateTest(unittest.TestCase):
    def test_every_model_at_every_extreme(self):
        for name, t in d.TEMPLATES.items():
            tries = [{}]
            for key, s in t["params"].items():
                values = {"num": lambda: [s["min"], s["max"]], "choice": lambda: s["options"], "bool": lambda: [True, False], "color": lambda: ["#00ff00"]}[s["type"]]()
                tries += [{key: v} for v in values]
            for values in tries:
                with self.subTest(model=name, **values):
                    m = d.from_template(name, values)
                    self.assertTrue(10 <= len(m["parts"]) < d.MAX_PARTS, len(m["parts"]))
                    self.assertEqual(loose_parts(m["parts"]), [])
                    self.assertAlmostEqual(d.model_bounds(m["parts"])[0][1], 0, 3)
                    self.assertEqual({p["group"] for p in m["parts"]} - {g for s in m["steps"] for g in s["groups"]}, set())
                    json.dumps(m, allow_nan=False)

    def test_requests_without_the_ai(self):
        for text, name, expected in (
                ("a blue sports car with a spoiler", "car", {"color": "#1f5fd6", "style": "sports", "spoiler": True}),
                ("SUV without racing stripes", "car", {"style": "suv", "stripes": False}),
                ("design me a racing drone with 6 arms", "drone", {"arms": 6}),
                ("modern house with 3 floors without garage", "house", {"floors": 3, "roof": "flat", "garage": False}),
                ("green robot with orange eyes and a jetpack", "robot", {"color": "#1f9d4d", "eyes": "#f07a1a", "pack": True}),
                ("navrhni mi modrý dom", "house", {"walls": "#1f5fd6"}), ("zelené auto", "car", {"color": "#1f9d4d"}),
                ("gaming chair", "chair", {"kind": "office"}), ("round table", "table", {"top": "round"}),
                ("katana with a glowing purple blade", "sword", {"style": "katana", "glow": True, "color": "#7b3fd1"}),
                ("yellow castle with six towers", "castle", {"color": "#f2c230", "towers": 6})):
            with self.subTest(text):
                m = d.design(text, no_ai)
                self.assertEqual(m["template"], name)
                self.assertEqual({k: m["params"][k] for k in expected}, expected)

    def test_what_is_not_a_ready_made_model(self):
        self.assertEqual(d.match_template("a garage for my car"), "house")
        for text in ("a coffee mug", "a lamp for my table", "a cargo box", "carpet"):
            self.assertIsNone(d.match_template(text), text)
        with self.assertRaises(ConnectionError):
            d.design("a coffee mug", no_ai)

    def test_the_ai_can_say_the_model_does_not_fit(self):
        part = {"name": "Body", "shape": "box", "size": [1, 1, 1], "position": [0, .5, 0]}
        answers = iter([{"fits": False, "settings": {}}, {"title": "Banana car", "parts": [part], "steps": []}])
        self.assertEqual(d.design("a car shaped like a banana", lambda *a: next(answers))["title"], "Banana car")
        m = d.design("a car like my grandpa had", lambda *a: {"fits": True, "settings": {"style": "sedan", "length": 999, "junk": 1}})
        self.assertEqual((m["params"]["style"], m["params"]["length"]), ("sedan", 5.6))

    def test_changes(self):
        car = d.from_template("car", {})
        new = d.design("make it blue and longer", no_ai, car)
        self.assertEqual((new["params"]["color"], new["params"]["length"]), ("#1f5fd6", 5.6))
        self.assertEqual(d.design("remove the spoiler", no_ai, d.from_template("car", {"spoiler": True}))["params"]["spoiler"], False)
        edits = {"edits": [{"do": "recolor", "target": "roof", "color": "#000000"}, {"do": "remove", "target": "Wheels"},
                           {"do": "resize", "target": "Body", "factor": [1, 2, 1]}, {"do": "move", "target": "nothing like this", "offset": [1, 1, 1]},
                           {"do": "add", "target": "", "part": {"name": "Flag", "shape": "box", "size": [.1, .1, .1], "position": [0, 2, 0]}}]}
        out = d.design("custom", lambda *a: edits, {**car, "edited": True})
        names = [p["name"] for p in out["parts"]]
        self.assertIn("Flag", names)
        self.assertFalse([p for p in out["parts"] if p["group"] == "Wheels"])
        self.assertEqual({p["color"] for p in out["parts"] if p["name"] == "Roof"}, {"#000000"})
        with self.assertRaises(ValueError):
            d.design("custom", lambda *a: {"edits": []}, {**car, "edited": True})


class RepairTest(unittest.TestCase):
    def test_garbage_from_a_small_model(self):
        m = d.finish({"parts": [
            {"name": "Body", "shape": "blob", "size": ["1", None], "position": [0, -3, 0], "color": "red", "material": "unobtainium"},
            {"name": "Lamp", "shape": "sphere", "size": [.1], "position": [0, 9, 0]}, "nonsense", None,
            {"name": "Bad", "shape": "extrude", "points": [[0, 0]], "size": [float("nan"), 1e99, -1], "position": "x"}]}, "Thing", repair=True)
        self.assertEqual(len(m["parts"]), 3)
        self.assertEqual(loose_parts(m["parts"]), [])
        self.assertEqual((m["parts"][0]["shape"], m["parts"][0]["color"], m["parts"][0]["material"]), ("box", "#d3202b", "plastic"))
        with self.assertRaises(ValueError):
            d.finish({"parts": []}, "x", True)

    def test_stacked_wheels_are_spread(self):
        wheel = {"shape": "cylinder", "size": [.3, .2, .3], "position": [0, .3, 0], "rotation": [90, 0, 0]}
        m = d.finish({"parts": [{"name": "Body", "shape": "box", "size": [4, 1, 2], "position": [0, .8, 0]},
                                *({**wheel, "name": n} for n in ("Front left wheel", "Front right wheel", "Rear left wheel", "Rear right wheel"))]}, "Car", True)
        self.assertEqual(len({tuple(p["position"]) for p in m["parts"]}), 5)

    def test_copies(self):
        one = {"name": "P", "shape": "box", "size": [.1, .1, .1], "position": [1, .05, 1]}
        self.assertEqual(len(d.expand([{**one, "mirror": "xz"}])), 4)
        self.assertEqual(len(d.expand([{**one, "around": 8}])), 8)
        self.assertEqual([p["position"][0] for p in d.expand([{**one, "row": 3, "step": [.5, 0, 0]}])], [1, 1.5, 2])
        self.assertEqual(len(d.expand([{**one, "around": 999, "row": 999, "step": [1, 0, 0]}])), d.MAX_PARTS)

    def test_turning_matches_the_rotation_order_of_the_viewer(self):
        for rot in ([10, 20, 30], [90, 0, 45], [0, 90, 0], [-170, 80, 5]):
            m = d._matrix(rot)
            back = d._matrix(d._euler(m))
            for r in range(3):
                for c in range(3):
                    self.assertAlmostEqual(m[r][c], back[r][c], 4)


class FileTest(unittest.TestCase):
    def test_save_list_load_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "designs"
            self.assertEqual(d.list_designs(folder), [])
            path = d.save_design(d.from_template("drone", {"arms": 6}), folder)
            self.assertEqual(d.list_designs(folder)[0]["name"], "Hexacopter")
            again = d.load_design(folder, path.name)
            self.assertEqual((again["template"], again["params"]["arms"]), ("drone", 6))
            (Path(tmp) / "secret.json").write_text("{}")
            with self.assertRaises(OSError):
                d.load_design(folder, "../secret.json")
            self.assertEqual(d.save_export(folder, "My: car?", "glb", "Z2xURg==").read_bytes(), b"glTF")
            with self.assertRaises(ValueError):
                d.save_export(folder, "x", "exe", "")

    def test_designs_from_old_versions_still_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = {"title": "Table", "parts": [{"name": "Top", "shape": "box", "size": [1, .1, 1], "position": [0, 1, 0], "rotation": [0, 0, 0], "color": "#aaaaaa", "material": "wood"}],
                   "steps": ["Cut the top"], "prompt": "table"}
            (Path(tmp) / "old.json").write_text(json.dumps(old))
            self.assertEqual(d.load_design(Path(tmp), "old.json")["steps"], [{"text": "Cut the top", "groups": []}])


if __name__ == "__main__":
    unittest.main()
