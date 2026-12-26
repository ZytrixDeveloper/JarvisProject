"""Turns "design me a red sports car" into a detailed 3D model for the 3D Lab.

Three ways to get there:
1. A ready-made adjustable model from models3d.py when the request is one of those (car, house, robot...).
   The request sets its values (colour, size, extras). This also works without the AI.
2. Anything else: the AI lists the parts. It only gives one wheel or one leg; copies and mirroring are
   done here, and then the usual mistakes of small AI models are repaired (floating or buried parts...).
3. Changing a model: "make it blue and longer" edits the values, or runs small edit steps on the parts.

Units are metres, Y is up, the model stands on the ground (y = 0). A part's rotation is in degrees and is
applied like three.js does it (Euler order XYZ).
"""
import base64
import copy
import datetime as dt
import json
import logging
import math
import re
from pathlib import Path

from .models3d import TEMPLATES

log = logging.getLogger("jarvis.designer")

SHAPES = ("box", "cylinder", "cone", "sphere", "torus", "capsule", "wedge", "prism", "pyramid", "dome", "tube",
          "extrude", "lathe")
MATERIALS = ("metal", "chrome", "paint", "plastic", "glass", "rubber", "wood", "fabric", "stone", "brick", "carbon",
             "gold", "grass", "emissive")
MAX_PARTS = 400

COLOURS = {  # English and Slovak/Czech word stems -> hex
    "#d3202b": "red červen cerven", "#1f5fd6": "blue modr", "#1f9d4d": "green zelen", "#f2c230": "yellow žlt zlt žlut",
    "#f07a1a": "orange oranž oranz", "#7b3fd1": "purple violet fialov", "#ef6fae": "pink ružov ruzov růžov",
    "#15181d": "black čiern ciern čern cern", "#f1f3f5": "white biel bíl bil", "#8b949e": "grey gray siv šed sed",
    "#c3cad1": "silver striebor stříbr", "#d4a017": "gold zlat", "#7a4a26": "brown hned hněd", "#18b7c9": "cyan turquoise teal tyrkys",
}


# ---------------------------------------------------------------- vectors and rotations

def _matrix(rotation):
    a, b, c = (math.radians(v) for v in rotation)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    return [[cb * cc, -cb * sc, sb],
            [ca * sc + sa * sb * cc, ca * cc - sa * sb * sc, -sa * cb],
            [sa * sc - ca * sb * cc, sa * cc + ca * sb * sc, ca * cb]]


def _euler(m):
    b = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) < 0.99999:
        a, c = math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])
    else:
        a, c = math.atan2(m[2][1], m[1][1]), 0.0
    return [round(math.degrees(v), 3) + 0.0 for v in (a, b, c)]


def _apply(m, v):
    return [sum(m[r][k] * v[k] for k in range(3)) for r in range(3)]


def _mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def _local_bounds(part):
    """(min, max) corner of the part before it is moved and turned."""
    shape, (a, b, c) = part["shape"], part["size"]
    if shape == "extrude":
        xs, ys = [p[0] for p in part["points"]], [p[1] for p in part["points"]]
        return [min(xs), min(ys), -c / 2], [max(xs), max(ys), c / 2]
    if shape == "lathe":
        r, ys = max(p[0] for p in part["points"]), [p[1] for p in part["points"]]
        return [-r, min(ys), -r], [r, max(ys), r]
    if shape in ("box", "wedge", "prism", "pyramid"):
        half = [a / 2, b / 2, c / 2]
    elif shape == "sphere":
        half = [a, b, c]
    elif shape == "torus":
        half = [a + b, a + b, b]
    elif shape == "cylinder":
        r = max(a, c)
        half = [r, b / 2, r]
    elif shape == "dome":
        half = [a, b / 2, c]
    else:  # cone, capsule, tube
        half = [a, b / 2, a]
    return [-h for h in half], half


def bounds(part):
    """World-space bounding box (min, max) of a finished part."""
    lo, hi = _local_bounds(part)
    m, scale = _matrix(part["rotation"]), part.get("scale", [1, 1, 1])
    pts = [_apply(m, [(lo, hi)[i >> k & 1][k] * scale[k] for k in range(3)]) for i in range(8)]
    return ([min(p[k] for p in pts) + part["position"][k] for k in range(3)],
            [max(p[k] for p in pts) + part["position"][k] for k in range(3)])


def model_bounds(parts):
    boxes = [bounds(p) for p in parts]
    return [min(b[0][k] for b in boxes) for k in range(3)], [max(b[1][k] for b in boxes) for k in range(3)]


# ---------------------------------------------------------------- cleaning up what came in

def _numbers(value, default, limit=200.0):
    try:
        out = [float(v) for v in list(value)[:3]]
    except (TypeError, ValueError):
        return list(default)
    out = [v if math.isfinite(v) else d for v, d in zip(out, default)]
    out += default[len(out):]
    return [max(-limit, min(limit, v)) for v in out]


def _points(value):
    out = []
    for p in value if isinstance(value, list) else []:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            out.append([round(max(-200.0, min(200.0, x)), 4), round(max(-200.0, min(200.0, y)), 4)])
    return out[:200]


def colour(value, default="#9fb4c4") -> str:
    text = str(value or "").strip().lower()
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        return text
    if re.fullmatch(r"#[0-9a-f]{3}", text):
        return "#" + "".join(c * 2 for c in text[1:])
    return find_colour(text) or default


def find_colour(text: str):
    """The first colour word in a sentence, as hex, or None."""
    best = None
    for value, stems in COLOURS.items():
        for stem in stems.split():
            m = re.search(rf"(?<!\w){re.escape(stem)}", text.lower())
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), value)
    return best[1] if best else None


def clean_part(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    shape = str(raw.get("shape", "box")).lower()
    shape = shape if shape in SHAPES else "box"
    points = _points(raw.get("points"))
    if shape == "extrude" and len(points) < 3 or shape == "lathe" and len(points) < 2:
        shape = "box" if shape == "extrude" else "cylinder"
    size = _numbers(raw.get("size"), [0.5, 0.5, 0.5])
    if shape in ("cylinder", "cone", "sphere", "capsule", "tube", "dome"):  # a missing second radius = the first one
        size[2] = size[2] or size[0]
    size = [max(0.001, abs(v)) for v in size]
    if shape == "tube":
        size[2] = min(size[2], size[0] * 0.95)
    material = str(raw.get("material", "plastic")).lower()
    name = re.sub(r"[_\s]+", " ", str(raw.get("name") or shape)).strip()[:50]
    part = {"name": name, "shape": shape, "size": [round(v, 4) for v in size],
            "position": [round(v, 4) for v in _numbers(raw.get("position"), [0.0, 0.0, 0.0])],
            "rotation": [round(v, 3) for v in _numbers(raw.get("rotation"), [0.0, 0.0, 0.0], 3600)],
            "color": colour(raw.get("color")), "material": material if material in MATERIALS else "plastic",
            "group": str(raw.get("group") or name).strip()[:40]}
    if shape in ("extrude", "lathe"):
        part["points"] = points
        holes = [h for h in (_points(h) for h in raw.get("holes") or []) if len(h) >= 3] if shape == "extrude" else []
        if holes:
            part["holes"] = holes[:12]
    for key in ("round", "arc"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0:
            part[key] = round(float(value), 4)
    if raw.get("flip"):
        part["flip"] = True
    if raw.get("scale"):
        part["scale"] = [min(100.0, max(0.01, abs(v))) for v in _numbers(raw["scale"], [1.0, 1.0, 1.0])]
    if raw.get("hidden"):
        part["hidden"] = True
    return part


def mirrored(part: dict, axis: str) -> dict:
    """The same part on the other side of the model. axis = "x" (left/right) or "z" (front/back)."""
    p = copy.deepcopy(part)
    rx, ry, rz = p["rotation"]
    if axis == "x":
        p["position"][0] *= -1
        p["rotation"] = [rx, -ry, -rz]
        if p["shape"] == "extrude":
            p["points"] = [[-x, y] for x, y in p["points"]]
            if "holes" in p:
                p["holes"] = [[[-x, y] for x, y in h] for h in p["holes"]]
    else:
        p["position"][2] *= -1
        p["rotation"] = [-rx, -ry, rz]
        if p["shape"] == "wedge":
            p["flip"] = not p.get("flip", False)
    p["rotation"] = [v + 0.0 for v in p["rotation"]]
    return p


def turned(part: dict, degrees: float) -> dict:
    """The same part turned around the model's vertical centre line."""
    p, m = copy.deepcopy(part), _matrix([0, degrees, 0])
    p["position"] = [round(v, 4) for v in _apply(m, p["position"])]
    p["rotation"] = _euler(_mul(m, _matrix(p["rotation"])))
    return p


def expand(raw_parts: list) -> list[dict]:
    """Carry out the copy instructions: mirror, around, row + step."""
    out = []
    for raw in raw_parts:
        part = clean_part(raw)
        if part is None:
            continue
        copies = [part]
        try:
            row = max(1, min(40, int(raw.get("row") or 1)))
            around = max(1, min(36, int(raw.get("around") or 1)))
        except (TypeError, ValueError):
            row = around = 1
        if row > 1:
            step = _numbers(raw.get("step"), [0.0, 0.0, 0.0])
            if any(step):
                copies = []
                for i in range(row):
                    c = copy.deepcopy(part)
                    c["position"] = [round(v + s * i, 4) for v, s in zip(part["position"], step)]
                    copies.append(c)
        if around > 1:
            copies = [turned(c, 360 / around * i) for c in copies for i in range(around)]
        for axis in ("x", "z"):
            if axis in str(raw.get("mirror") or "").lower():
                k = 0 if axis == "x" else 2
                copies += [mirrored(c, axis) for c in copies if abs(c["position"][k]) > 0.001]
        out += copies
        if len(out) >= MAX_PARTS:
            break
    return out[:MAX_PARTS]


# ---------------------------------------------------------------- repairing

def stand_on_ground(parts: list):
    """Centre the model and put its lowest point on y = 0."""
    lo, hi = model_bounds(parts)
    shift = [-(lo[0] + hi[0]) / 2, -lo[1], -(lo[2] + hi[2]) / 2]
    for p in parts:
        p["position"] = [round(v + s, 4) + 0.0 for v, s in zip(p["position"], shift)]


def spread_stacked(parts: list):
    """"Left wheel" and "right wheel" on the very same spot: move them to where their names say."""
    base = max(parts, key=lambda p: (lambda b: (b[1][0] - b[0][0]) * (b[1][2] - b[0][2]))(bounds(p)))
    lo, hi = bounds(base)
    spots = {}
    for p in parts:
        spots.setdefault(tuple(round(v, 2) for v in p["position"]), []).append(p)
    for same in spots.values():
        if len(same) < 2:
            continue
        for p in same:
            name = p["name"].lower()
            plo, phi = bounds(p)
            for k, low, high in ((0, r"\bleft\b", r"\bright\b"), (2, r"\b(back|rear)\b", r"\bfront\b")):
                half = (phi[k] - plo[k]) / 2
                if re.search(low, name):
                    p["position"][k] = lo[k] + half
                elif re.search(high, name):
                    p["position"][k] = hi[k] - half


def attach_floating(parts: list):
    """Pull parts that hang in the air until they touch the rest of the model."""
    if len(parts) < 2:
        return
    lo, hi = model_bounds(parts)
    gap_ok = 0.02 * max(hi[k] - lo[k] for k in range(3))
    boxes = [bounds(p) for p in parts]

    def gap(a, b):
        return [max(0.0, b[0][k] - a[1][k], a[0][k] - b[1][k]) for k in range(3)]

    groups = []  # sets of parts that touch each other
    for i in range(len(parts)):
        touching = [g for g in groups if any(max(gap(boxes[i], boxes[j])) <= gap_ok for j in g)]
        merged = {i}.union(*touching)
        groups = [g for g in groups if g not in touching] + [merged]

    def volume(g):
        return sum(math.prod(max(0.01, boxes[i][1][k] - boxes[i][0][k]) for k in range(3)) for i in g)

    groups.sort(key=volume, reverse=True)
    main = set(groups[0])
    for g in groups[1:]:
        i, j = min(((i, j) for i in g for j in main), key=lambda ij: sum(v * v for v in gap(boxes[ij[0]], boxes[ij[1]])))
        move = []
        for k in range(3):
            if boxes[j][0][k] > boxes[i][1][k]:
                move.append(boxes[j][0][k] - boxes[i][1][k] + gap_ok / 4)
            elif boxes[i][0][k] > boxes[j][1][k]:
                move.append(boxes[j][1][k] - boxes[i][0][k] - gap_ok / 4)
            else:
                move.append(0.0)
        for n in g:
            parts[n]["position"] = [round(v + m, 4) for v, m in zip(parts[n]["position"], move)]
            boxes[n] = bounds(parts[n])
        main |= g


def clean_steps(raw, parts) -> list[dict]:
    """[{"text": ..., "groups": [...]}]; older designs have plain sentences."""
    known = {p["group"].lower(): p["group"] for p in parts}
    steps = []
    for s in raw if isinstance(raw, list) else []:
        text = str(s.get("text", "") if isinstance(s, dict) else s).strip()[:240]
        groups = s.get("groups") if isinstance(s, dict) else None
        if text:
            steps.append({"text": text, "groups": [known[str(g).lower()] for g in groups or [] if str(g).lower() in known]})
    return steps[:20]


def finish(data: dict, title: str, repair: bool) -> dict:
    parts = expand(data.get("parts") if isinstance(data.get("parts"), list) else [])
    if not parts:
        raise ValueError("the model has no parts")
    if repair:
        spread_stacked(parts)
        attach_floating(parts)
    stand_on_ground(parts)
    return {"title": str(data.get("title") or title).strip()[:80] or "Design", "parts": parts,
            "steps": clean_steps(data.get("steps"), parts)}


# ---------------------------------------------------------------- ready-made models

def catalogue() -> list[dict]:
    return [{"name": name, "label": t["label"], "params": t["params"]} for name, t in TEMPLATES.items()]


def clean_params(name: str, values: dict) -> dict:
    out = {}
    for key, spec in TEMPLATES[name]["params"].items():
        value, kind = (values or {}).get(key, spec["default"]), spec["type"]
        if kind == "num":
            try:
                value = float(value)
                value = value if math.isfinite(value) else spec["default"]
            except (TypeError, ValueError):
                value = spec["default"]
            value = max(spec["min"], min(spec["max"], value))
            out[key] = int(round(value)) if spec["step"] >= 1 else round(value, 3)
        elif kind == "color":
            out[key] = colour(value, spec["default"])
        elif kind == "choice":
            out[key] = value if value in spec["options"] else spec["default"]
        else:
            out[key] = value if isinstance(value, bool) else str(value).lower() in ("true", "1", "yes")
    return out


def from_template(name: str, values: dict | None = None, prompt: str = "") -> dict:
    if name not in TEMPLATES:
        raise ValueError(f"there is no ready-made model called {name}")
    params = clean_params(name, values or {})
    data = TEMPLATES[name]["build"](**params)
    design = finish(data, TEMPLATES[name]["label"], repair=False)
    return {**design, "template": name, "params": params, "prompt": prompt}


def match_template(text: str):
    """The ready-made model a request is about ("a red sports car" -> "car"), or None."""
    best = None
    for name, t in TEMPLATES.items():
        for m in re.finditer(rf"(?<!\w)(?:{t['words']})(?!\w)", text.lower()):
            # "a garage for my car" is a garage: what comes after for/with/in isn't the subject
            aside = bool(re.search(r"\b(for|with|in|on|of|from|like|near|pre|na|so|do|s|v)\b(\s+\w+){0,3}\s*$", text.lower()[:m.start()]))
            key = (aside, m.start(), -len(m.group()))
            if best is None or key < best[0]:
                best = (key, name)
    return best[1] if best and not best[0][0] else None


_NOT = r"\b(no|not|without|remove|bez|žiadn\w*|off)\b(\s+\w+){0,2}\s*$"
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                 "dva": 2, "dve": 2, "tri": 3, "štyri": 4, "päť": 5, "šesť": 6, "osem": 8}


def params_from_text(name: str, text: str, current: dict | None = None) -> dict:
    """What can be read from the request without the AI: colours, options, extras and counts."""
    low, out, values = text.lower(), {}, dict(current or {})
    specs = TEMPLATES[name]["params"]
    main_colour = True
    for key, spec in specs.items():
        label = spec["label"].lower()
        words = "|".join(w for w in (re.escape(label), re.escape(key.replace("_", " ")), spec.get("words")) if w)
        if spec["type"] == "color":
            m = re.search(rf"([^\W\d_]+)\s+(?:{words})(?!\w)|(?<!\w)(?:{words})\s+(?:in|to|into)?\s*([^\W\d_]+)", low)
            named = find_colour(m.group(1) or m.group(2) or "") if m else None
            if named:
                out[key] = named
                low = low[:m.start()] + low[m.end():]
        elif spec["type"] == "bool":
            m = re.search(rf"(?<!\w)(?:{words})", low)
            if m:
                out[key] = not re.search(_NOT, low[:m.start()])
        elif spec["type"] == "choice":
            for option in spec["options"]:
                other = spec["synonyms"].get(option)
                if re.search(rf"(?<!\w)(?:{re.escape(option)}{'|' + other if other else ''})(?!\w)", low):
                    out[key] = option
        else:
            m = re.search(rf"(\d+(?:[.,]\d+)?|{'|'.join(_NUMBER_WORDS)})[\s-]*(?:m|metres?|meters?)?[\s-]*(?:{words})(?!\w)"
                          rf"|(?<!\w)(?:{words})\s*(?:of|to|=|:)?\s*(\d+(?:[.,]\d+)?)", low)
            if m:
                raw = m.group(1) or m.group(2)
                out[key] = _NUMBER_WORDS.get(raw) or float(raw.replace(",", "."))
            for pattern, factor in ((spec.get("more"), 1.25), (spec.get("less"), 0.8)):
                if pattern and re.search(rf"\b({pattern})\b", low):
                    out[key] = values.get(key, spec["default"]) * factor
    for key, spec in specs.items():  # a colour without a name next to it means the main colour
        if spec["type"] == "color" and main_colour:
            main_colour = False
            if key not in out and find_colour(low):
                out[key] = find_colour(low)
    return out


def _left_over(name: str, text: str) -> list[str]:
    """Words of a request that params_from_text can't have understood."""
    low = text.lower()
    low = re.sub(rf"(?<!\w)(?:{TEMPLATES[name]['words']})(?!\w)", " ", low)
    for key, spec in TEMPLATES[name]["params"].items():
        for known in [spec["label"].lower(), key.replace("_", " "), spec.get("words"), *spec.get("options", ()), *spec.get("synonyms", {}).values(),
                      spec.get("more"), spec.get("less")]:
            if known:
                low = re.sub(rf"(?<!\w)(?:{known})(?!\w)", " ", low)
    for stems in COLOURS.values():
        for stem in stems.split():
            low = re.sub(rf"(?<!\w){stem}\w*", " ", low)
    filler = ("a an the me my i we please jarvis design make build create draw show model 3d of with and in to it is its want "
              "need new cool nice simple big small some for one two three four five six seven eight no without navrhni urob "
              "mi vytvor sprav pekn a s so na do je color colour coloured colored change metres meters m").split()
    return [w for w in re.findall(r"[^\W\d_]+", low) if w not in filler]


# ---------------------------------------------------------------- talking to the AI

PARAMS_PROMPT = """The user wants this 3D model: {request}
There is an adjustable model of a {label}. Its settings and current values:
{settings}
Answer with JSON. "fits" is true if an ordinary {label} with other settings gives the user what they want, false if they want
something clearly different. "settings" holds only the settings the request changes."""

DESIGN_PROMPT = """You are a 3D modeller. Design a detailed, realistic model of: {request}

Units are metres, Y is up, the ground is y=0, the front faces +X. Position is the CENTRE of a part, so a part of height h that
stands on the ground has y = h/2. Rotation is in degrees.
Shapes and their size:
- box: width(x), height(y), depth(z). "round" = edge rounding in metres
- cylinder: top radius, height, bottom radius. It stands upright; rotation [90,0,0] lays it along z (wheels), [0,0,90] along x
- cone: radius, height, radius. sphere: radius x, y, z. dome (half a ball): radius, height, radius. capsule: radius, total height, radius
- torus (ring, faces z): ring radius, thickness radius, 0. tube (hollow pipe): outer radius, height, inner radius
- wedge (ramp, high at the back -z), prism (gable roof, ridge along x), pyramid: width, height, depth
- extrude: a flat outline given in "points" [[x,y],...] in metres, made thick along z: size [0,0,thickness]. Best for car sides, wings, blades
- lathe: "points" [[radius,y],...] from bottom to top, spun around y. Best for bottles, vases, rockets, lamps
Copies: give only ONE of parts that repeat. "mirror": "x", "z" or "xz" adds the mirrored ones (one wheel + "xz" = 4 wheels).
"around": 8 adds copies in a circle around the centre. "row": 5 with "step": [0.4,0,0] adds copies in a line.
Materials: {materials}.

First think of the main sections of the real object and its true dimensions. Then list 12 to 40 parts: big shapes first, then the
details that make it recognisable (handles, windows, lights, trims, buttons, feet). Every part must touch another part. Use
realistic colours, 3 to 5 in total. "group" is the section a part belongs to. End with 4 to 8 short build steps, each naming its groups.

Example, a desk lamp: {{"title":"Desk lamp","parts":[
{{"name":"Base","group":"Base","shape":"cylinder","size":[0.1,0.02,0.11],"position":[0,0.01,0],"rotation":[0,0,0],"color":"#20242a","material":"metal"}},
{{"name":"Lower arm","group":"Arm","shape":"capsule","size":[0.01,0.32,0.01],"position":[-0.05,0.17,0],"rotation":[0,0,18],"color":"#c3cad1","material":"chrome"}},
{{"name":"Upper arm","group":"Arm","shape":"capsule","size":[0.01,0.3,0.01],"position":[0.01,0.41,0],"rotation":[0,0,-48],"color":"#c3cad1","material":"chrome"}},
{{"name":"Shade","group":"Head","shape":"lathe","size":[1,1,1],"points":[[0.09,-0.06],[0.05,0.03],[0.02,0.06]],"position":[0.13,0.49,0],"rotation":[0,0,20],"color":"#d3202b","material":"paint"}},
{{"name":"Bulb","group":"Head","shape":"sphere","size":[0.03,0.03,0.03],"position":[0.14,0.45,0],"rotation":[0,0,0],"color":"#fff1c4","material":"emissive"}}],
"steps":[{{"text":"Place the heavy base","groups":["Base"]}},{{"text":"Fix both arms","groups":["Arm"]}},{{"text":"Mount the shade and the bulb","groups":["Head"]}}]}}"""

EDIT_PROMPT = """This is a 3D model called "{title}". Its parts (name | group | shape | size | position | colour):
{parts}

The user wants this change: {request}
Answer with JSON: a list of edits. "target" is a part name, a group name, or "all".
- recolor: "color" as #rrggbb, optional "material" ({materials})
- resize: "factor" [x,y,z], e.g. [1.5,1,1] makes it 50% wider
- move: "offset" [x,y,z] in metres (y is up, +x is the front)
- remove
- add: "part" with name, group, shape, size, position, rotation, color, material
Do only what the user asked."""

_VEC = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
_PART_SCHEMA = {"type": "object", "required": ["name", "group", "shape", "size", "position", "rotation", "color", "material"],
                "properties": {
                    "name": {"type": "string"}, "group": {"type": "string"}, "shape": {"type": "string", "enum": list(SHAPES)},
                    "size": _VEC, "position": _VEC, "rotation": _VEC, "color": {"type": "string"},
                    "material": {"type": "string", "enum": list(MATERIALS)}, "round": {"type": "number"},
                    "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
                    "mirror": {"type": "string", "enum": ["x", "z", "xz"]}, "around": {"type": "integer"},
                    "row": {"type": "integer"}, "step": _VEC}}
DESIGN_SCHEMA = {"type": "object", "required": ["title", "parts", "steps"], "properties": {
    "title": {"type": "string"}, "parts": {"type": "array", "minItems": 6, "items": _PART_SCHEMA},
    "steps": {"type": "array", "items": {"type": "object", "required": ["text", "groups"], "properties": {
        "text": {"type": "string"}, "groups": {"type": "array", "items": {"type": "string"}}}}}}}
EDIT_SCHEMA = {"type": "object", "required": ["edits"], "properties": {"edits": {"type": "array", "items": {
    "type": "object", "required": ["do", "target"], "properties": {
        "do": {"type": "string", "enum": ["recolor", "resize", "move", "remove", "add"]}, "target": {"type": "string"},
        "color": {"type": "string"}, "material": {"type": "string", "enum": list(MATERIALS)}, "factor": _VEC, "offset": _VEC,
        "part": _PART_SCHEMA}}}}}


def _params_schema(name: str) -> dict:
    props = {}
    for key, spec in TEMPLATES[name]["params"].items():
        props[key] = {"num": {"type": "number"}, "bool": {"type": "boolean"}, "color": {"type": "string"},
                      "choice": {"type": "string", "enum": list(spec.get("options", []))}}[spec["type"]]
    return {"type": "object", "required": ["fits", "settings"],
            "properties": {"fits": {"type": "boolean"}, "settings": {"type": "object", "properties": props}}}


def _ask_params(name, request, ask, current):
    lines = []
    for key, spec in TEMPLATES[name]["params"].items():
        kind = {"num": lambda s: f"number {s['min']}-{s['max']}", "bool": lambda s: "true/false",
                "color": lambda s: "#rrggbb", "choice": lambda s: " or ".join(s["options"])}[spec["type"]](spec)
        lines.append(f"- {key}: {spec['label']} ({kind}), now {current.get(key, spec['default'])}")
    prompt = PARAMS_PROMPT.format(request=request, label=TEMPLATES[name]["label"].lower(), settings="\n".join(lines))
    answer = ask(prompt, _params_schema(name), 400)
    settings = answer.get("settings") if isinstance(answer.get("settings"), dict) else {}
    return answer.get("fits", True) is not False, settings


def design(request: str, ask, current: dict | None = None) -> dict:
    """ask(prompt, schema, max_tokens) -> dict is the AI. It may raise when the AI isn't available."""
    request = request.strip()
    if not request:
        raise ValueError("describe what to design")
    if current and current.get("parts"):
        return change(request, ask, current)
    name = match_template(request)
    if name:
        values, fits = params_from_text(name, request), True
        if _left_over(name, request):  # there is more to it than the plain settings: let the AI read it
            try:
                fits, extra = _ask_params(name, request, ask, {})
                values = {**extra, **values}
            except Exception:  # noqa: BLE001 - AI not available: the ready-made model is still a good answer
                log.warning("couldn't ask the AI about the settings", exc_info=True)
        if fits:
            return from_template(name, values, request)
    data = ask(DESIGN_PROMPT.format(request=request, materials=", ".join(MATERIALS)), DESIGN_SCHEMA, 5000)
    return {**finish(data, request, repair=True), "prompt": request}


def change(request: str, ask, current: dict) -> dict:
    name = current.get("template")
    if name in TEMPLATES and not current.get("edited"):
        before = clean_params(name, current.get("params") or {})
        values = params_from_text(name, request, before)
        fits = True
        if not values or _left_over(name, request):
            try:
                fits, extra = _ask_params(name, request, ask, before)
                values = {**extra, **values}
            except Exception:  # noqa: BLE001
                if not values:
                    raise
        if fits and clean_params(name, {**before, **values}) != before:
            return from_template(name, {**before, **values}, current.get("prompt", ""))
    design_ = finish({**current, "parts": current["parts"]}, current.get("title", "Design"), repair=False)
    rows, seen = [], set()
    for p in design_["parts"]:
        if p["name"] not in seen:
            seen.add(p["name"])
            rows.append(f"{p['name']} | {p['group']} | {p['shape']} | {p['size']} | {p['position']} | {p['color']}")
    answer = ask(EDIT_PROMPT.format(title=design_["title"], parts="\n".join(rows[:70]), request=request,
                                    materials=", ".join(MATERIALS)), EDIT_SCHEMA, 2500)
    if not apply_edits(design_, answer.get("edits")):
        raise ValueError("I couldn't work out what to change")
    stand_on_ground(design_["parts"])
    return {**design_, "template": name, "params": current.get("params"), "prompt": current.get("prompt", ""), "edited": True}


def apply_edits(design_: dict, edits) -> int:
    """Carry out the AI's edit steps. Returns how many did something."""
    done, parts = 0, design_["parts"]
    for e in edits if isinstance(edits, list) else []:
        if not isinstance(e, dict):
            continue
        what, target = e.get("do"), str(e.get("target", "")).lower().strip()
        if what == "add":
            new = expand([e.get("part")])
            parts += new
            done += bool(new)
            continue
        hit = parts if target in ("all", "everything", "") and what != "remove" else \
            [p for p in parts if target in (p["name"].lower(), p["group"].lower())] or \
            [p for p in parts if target and (target in p["name"].lower() or target in p["group"].lower())]
        if not hit:
            continue
        if what == "recolor":
            for p in hit:
                p["color"] = colour(e.get("color"), p["color"])
                p["material"] = e["material"] if e.get("material") in MATERIALS else p["material"]
        elif what == "move":
            offset = _numbers(e.get("offset"), [0.0, 0.0, 0.0])
            for p in hit:
                p["position"] = [round(v + o, 4) for v, o in zip(p["position"], offset)]
        elif what == "resize":
            factor = [min(10.0, max(0.1, abs(f) or 1.0)) for f in _numbers(e.get("factor"), [1.0, 1.0, 1.0])]
            lo, hi = model_bounds(hit)
            anchor = [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]  # grow from the middle of the bottom
            for p in hit:
                m = _matrix(p["rotation"])
                local = [sum(abs(m[r][k]) * factor[r] for r in range(3)) / sum(abs(m[r][k]) for r in range(3)) for k in range(3)]
                p["scale"] = [round(s * f, 4) for s, f in zip(p.get("scale", [1, 1, 1]), local)]
                p["position"] = [round(a + (v - a) * f, 4) for v, a, f in zip(p["position"], anchor, factor)]
        elif what == "remove" and len(hit) < len(parts):
            parts[:] = [p for p in parts if not any(p is h for h in hit)]
        else:
            continue
        done += 1
    del parts[MAX_PARTS:]
    return done


# ---------------------------------------------------------------- files

def _slug(title: str) -> str:
    return re.sub(r"[^\w\- ]", "", str(title)).strip().replace(" ", "_")[:40] or "design"


def _stamp() -> str:
    return f"{dt.datetime.now():%Y%m%d_%H%M%S}"


def save_design(design_: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_slug(design_.get('title', ''))}_{_stamp()}.json"
    path.write_text(json.dumps(design_, indent=1, ensure_ascii=False), "utf-8")
    return path


def list_designs(folder: Path) -> list[dict]:
    files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.is_dir() else []
    return [{"file": p.name, "name": re.sub(r"_\d{8}_\d{6}$", "", p.stem).replace("_", " "),
             "date": f"{dt.datetime.fromtimestamp(p.stat().st_mtime):%d.%m.%Y %H:%M}"} for p in files[:100]]


def load_design(folder: Path, file: str) -> dict:
    data = json.loads((folder / Path(file).name).read_text("utf-8"))  # .name: never outside the folder
    out = finish(data, "Design", repair=False)
    for key in ("template", "params", "prompt", "edited"):
        if key in data:
            out[key] = data[key]
    return out


def save_export(folder: Path, title: str, kind: str, data_b64: str) -> Path:
    if kind not in ("glb", "stl", "png"):
        raise ValueError("unknown file type")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_slug(title)}_{_stamp()}.{kind}"
    path.write_bytes(base64.b64decode(data_b64))
    return path
