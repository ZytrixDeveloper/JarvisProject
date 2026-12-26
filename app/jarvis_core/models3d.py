"""The ready-made, adjustable models of the 3D Lab.

Each template has: label, words (regex alternatives that mean this object, English | Slovak/Czech), params (the
sliders in the Lab) and build(**params) -> {"title", "parts", "steps"}. The front of a model faces +X.
See designer.py for what the shapes and sizes mean.
"""
import math

DARK, STEEL, LIGHT = "#15181d", "#c3cad1", "#eef6ff"


def num(label, default, low, high, step=0.05, words="", more="", less=""):
    return {"label": label, "type": "num", "default": default, "min": low, "max": high, "step": step,
            "words": words, "more": more, "less": less}


def col(label, default, words=""):
    return {"label": label, "type": "color", "default": default, "words": words}


def yes_no(label, default, words=""):
    return {"label": label, "type": "bool", "default": default, "words": words}


def pick(label, default, *options, **synonyms):
    """synonyms: option="regex|of|other|words that mean it"."""
    return {"label": label, "type": "choice", "default": default, "options": [default, *options], "synonyms": synonyms}


def shade(hex_colour, factor):
    """Darker (< 1) or lighter (> 1) version of a colour."""
    rgb = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    rgb = [v * factor if factor <= 1 else v + (255 - v) * (factor - 1) for v in rgb]
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def smooth(points, rounds=2):
    """Round off the corners of an open line (Chaikin); the ends stay where they are."""
    for _ in range(rounds):
        out = [points[0]]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            out += [[ax * .75 + bx * .25, ay * .75 + by * .25], [ax * .25 + bx * .75, ay * .25 + by * .75]]
        points = out + [points[-1]]
    return points


class Kit:
    """Collects parts. `group` applies to everything added until it is changed."""

    def __init__(self):
        self.parts, self.group = [], ""

    def add(self, name, shape, size, at, color, material="paint", rot=(0, 0, 0), **extra):
        self.parts.append({"name": name, "group": self.group, "shape": shape, "size": list(size), "position": list(at),
                           "rotation": list(rot), "color": color, "material": material, **extra})

    def box(self, name, w, h, d, at, color, material="paint", rot=(0, 0, 0), **extra):
        self.add(name, "box", (w, h, d), at, color, material, rot, **extra)

    def rod(self, name, r, length, at, color, material="metal", rot=(0, 0, 0), r2=None, **extra):
        self.add(name, "cylinder", (r, length, r if r2 is None else r2), at, color, material, rot, **extra)

    def ball(self, name, r, at, color, material="paint", **extra):
        self.add(name, "sphere", r if isinstance(r, (tuple, list)) else (r, r, r), at, color, material, **extra)

    def plate(self, name, points, thickness, at, color, material="paint", rot=(0, 0, 0), **extra):
        self.add(name, "extrude", (1, 1, thickness), at, color, material, rot, points=points, **extra)

    def spin(self, name, points, at, color, material="paint", rot=(0, 0, 0), **extra):
        self.add(name, "lathe", (1, 1, 1), at, color, material, rot, points=points, **extra)

    def beam(self, name, a, b, r, color, material="metal", shape="cylinder", **extra):
        """A rod from point a to point b."""
        d = [b[k] - a[k] for k in range(3)]
        length = math.sqrt(sum(v * v for v in d)) or 0.001
        # turn +Y onto d with an XYZ rotation: first around z, then around x
        rz = -math.asin(max(-1, min(1, d[0] / length)))
        rx = math.atan2(d[2], d[1])
        self.add(name, shape, (r, length, r), [(a[k] + b[k]) / 2 for k in range(3)], color, material,
                 (math.degrees(rx), 0, math.degrees(rz)), **extra)

    def done(self, title, *steps):
        return {"title": title, "parts": self.parts, "steps": [{"text": t, "groups": list(g)} for t, *g in steps]}


# ================================================================ vehicles

def car(style, length, color, rims, spoiler, stripes):
    k = Kit()
    height, wheel, ground = {"sports": (1.2, .34, .13), "sedan": (1.45, .335, .17), "suv": (1.72, .4, .25)}[style]
    width, half = 1.86, length / 2
    belt = max(ground + (height - ground) * .57, wheel * 2.14 + .13)  # the bonnet has to clear the front wheels
    front_x, rear_x, arch = half - length * .195, -half + length * .205, wheel * 1.14

    def arch_line(cx):
        dip = math.asin((wheel - ground) / arch)
        angles = [math.pi + dip - i * (math.pi + 2 * dip) / 16 for i in range(17)]
        return [[cx + arch * math.cos(a), wheel + arch * math.sin(a)] for a in angles]

    # cabin line: rear of the glass, rear roof, front roof, windscreen base
    glass = {"sports": (-.36, -.13, .04, .22), "sedan": (-.33, -.2, .05, .2), "suv": (-.46, -.41, .05, .19)}[style]
    r_low, r_top, f_top, f_low = (v * length for v in glass)
    nose = belt - .11
    tail = belt - (.02 if style == "sports" else .05)

    k.group = "Body"
    top = smooth([[half - .1, ground], [half - .01, ground + .1], [half, ground + .3], [half - .05, nose - .06],
                  [half - .3, nose + .04], [f_low + .25, belt - .03], [f_low, belt], [r_low, belt + .01],
                  [-half + .25, tail + .02], [-half + .03, tail - .03], [-half, ground + .35], [-half + .06, ground + .06],
                  [-half + .14, ground]])
    k.plate("Body shell", arch_line(rear_x) + arch_line(front_x) + top, width - .1, (0, 0, 0), color, round=.05)
    k.box("Floor", length * .9, .05, width - .5, (0, ground + .02, 0), DARK, "plastic")
    k.box("Side skirt", front_x - rear_x - arch * 2 + .04, .09, .05, ((front_x + rear_x) / 2, ground + .06, width / 2 - .04),
          DARK, "plastic", mirror="z")
    k.box("Bonnet line", half - f_low - .5, .008, .012, ((half + f_low) / 2 - .05, (nose + belt) / 2 + .035, .5), shade(color, .55),
          rot=(0, 0, math.degrees(math.atan2(nose - belt + .07, half - f_low - .55))), mirror="z")
    for i, x in enumerate((f_low - .16, (f_low + r_low) / 2 + .04)):
        k.box(f"Door gap {i + 1}", .012, belt - ground - .2, .012, (x, (belt + ground) / 2 + .04, width / 2 - .05), shade(color, .35), mirror="z")
        k.box(f"Door handle {i + 1}", .16, .028, .03, (x - .3, belt - .1, width / 2 - .035), STEEL, "chrome", mirror="z")
    if stripes:
        k.box("Racing stripe front", half - f_low - .42, .008, .16, ((half + f_low) / 2 - .02, (nose + belt) / 2 + .045, .15), LIGHT,
              rot=(0, 0, math.degrees(math.atan2(nose - belt + .07, half - f_low - .55))), mirror="z")
        k.box("Racing stripe roof", f_top - r_top, .008, .16, ((f_top + r_top) / 2, height + .006, .15), LIGHT, mirror="z")

    k.group = "Interior"
    for x, label in ((f_low - .72, "Front"), (r_low + .62 if style != "sports" else None, "Rear")):
        if x is None:
            continue
        k.box(f"{label} seat", .48, .14, .46, (x, ground + .3, .36), "#2a2f37", "fabric", round=.05, mirror="z")
        k.box(f"{label} seat back", .13, .56, .44, (x - .25, ground + .58, .36), "#2a2f37", "fabric", rot=(0, 0, 12), round=.05, mirror="z")
    k.box("Dashboard", .3, .2, width * .72, (f_low - .2, belt - .1, 0), "#1c2026", "plastic", round=.05)
    k.add("Steering wheel", "torus", (.16, .017, 0), (f_low - .42, belt - .03, .36), "#0c0e11", "rubber", (0, 90, 0))

    k.group = "Cabin"
    outline = [[r_low, belt - .03], [r_top, height - .03], [f_top, height - .03], [f_low, belt - .03]]
    cabin = smooth([outline[0], [r_top - .02, height - .05], outline[2], outline[3]], 0)
    k.plate("Windows", cabin, width * .74, (0, 0, 0), "#0d1a24", "glass")
    mid, rail = (f_top + r_top) / 2 + .02, .055

    def at_height(p, q, y):  # x on the line p-q at height y
        return p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1])
    low, high = belt + .02, height - .075
    holes = [[[mid + .035, low], [mid + .035, high], [at_height(outline[2], outline[3], high) - rail, high],
              [at_height(outline[2], outline[3], low) - rail * 1.5, low]],
             [[mid - .035, low], [mid - .035, high], [at_height(outline[1], outline[0], high) + rail, high],
              [at_height(outline[1], outline[0], low) + rail * 1.5, low]]]
    k.plate("Window frame", outline, .05, (0, 0, width * .37), color, holes=holes, round=.008, mirror="z")
    k.box("Roof", f_top - r_top + .08, .05, width * .78, ((f_top + r_top) / 2, height - .02, 0), color, round=.024)
    k.box("Mirror", .1, .1, .17, (f_low - .14, belt + .07, width / 2 + .03), color, round=.04, mirror="z")
    k.box("Mirror arm", .05, .09, .2, (f_low - .14, belt + .015, width / 2 - .07), DARK, "plastic", mirror="z")
    if style == "suv":
        k.rod("Roof rail", .018, f_top - r_top - .1, ((f_top + r_top) / 2, height + .05, width * .33), STEEL, "chrome", (0, 0, 90), mirror="z")

    k.group = "Lights and trim"
    k.box("Headlight", .1, .085, .38, (half - .075, nose - .07, .62), "#f4fbff", "emissive", rot=(0, 14, 0), round=.03, mirror="z")
    k.box("Fog light", .05, .04, .2, (half - .02, ground + .17, .6), "#f4fbff", "emissive", mirror="z")
    k.box("Grille", .05, .16, .78, (half - .022, ground + .27, 0), "#0b0d10", "carbon", round=.02)
    for i in range(3):
        k.box(f"Grille bar {i + 1}", .02, .012, .74, (half + .004, ground + .22 + i * .05, 0), STEEL, "chrome")
    k.box("Front splitter", .22, .03, width - .25, (half - .1, ground + .01, 0), DARK, "carbon")
    k.box("Tail light", .06, .07, .5, (-half + .03, tail - .12, .52), "#ff2233", "emissive", round=.02, mirror="z")
    k.box("Number plate", .015, .11, .5, (-half - .004, ground + .38, 0), "#f3f5f7", "plastic")
    k.box("Rear diffuser", .2, .1, width - .5, (-half + .12, ground + .04, 0), DARK, "carbon")
    k.add("Exhaust", "tube", (.05, .16, .04), (-half + .03, ground + .08, .5), STEEL, "chrome", (0, 0, 90), mirror="z")
    if spoiler:
        k.group = "Spoiler"
        k.box("Spoiler wing", .3, .03, width - .2, (-half + .16, belt + .24, 0), color, rot=(0, 0, 6), round=.012)
        k.box("Spoiler end plate", .32, .14, .02, (-half + .16, belt + .22, width / 2 - .1), DARK, "carbon", mirror="z")
        k.box("Spoiler stand", .07, .26, .03, (-half + .2, belt + .11, .45), DARK, "metal", rot=(0, 0, -10), mirror="z")

    k.group = "Wheels"
    z = width / 2 - .13
    tyre = [[wheel * .66, -.12], [wheel * .92, -.12], [wheel * .985, -.1], [wheel, -.06], [wheel, .06], [wheel * .985, .1],
            [wheel * .92, .12], [wheel * .66, .12]]
    for x, label in ((front_x, "Front"), (rear_x, "Rear")):
        k.spin(f"{label} tyre", tyre, (x, wheel, z), "#14161a", "rubber", (90, 0, 0), mirror="z")
        k.add(f"{label} rim", "tube", (wheel * .7, .2, wheel * .62), (x, wheel, z), rims, "metal", (90, 0, 0), mirror="z")
        k.rod(f"{label} brake disc", wheel * .5, .03, (x, wheel, z - .02), "#7d858d", "metal", (90, 0, 0), mirror="z")
        k.box(f"{label} brake caliper", .07, .16, .07, (x + wheel * .4, wheel + .05, z), "#d3202b", round=.015, mirror="z")
        k.rod(f"{label} hub", wheel * .15, .06, (x, wheel, z + .08), rims, "chrome", (90, 0, 0), mirror="z")
        for i in range(5):
            a = i * 72 + 90
            r = wheel * .38
            k.box(f"{label} spoke {i + 1}", wheel * .56, .055, .035, (x + r * math.cos(math.radians(a)), wheel + r * math.sin(math.radians(a)), z + .075),
                  rims, "metal", (0, 0, a), round=.012, mirror="z")
    steps = [("Weld the floor and the body shell together", "Body"), ("Bolt on the four wheels with discs and calipers", "Wheels"),
             ("Fit the seats, dashboard and steering wheel", "Interior"), ("Set in the roof frame and the windows", "Cabin"),
             ("Connect the lights, grille and exhaust", "Lights and trim")]
    if spoiler:
        steps.append(("Screw the spoiler onto the boot", "Spoiler"))
    return k.done(f"{ {'sports': 'Sports car', 'sedan': 'Sedan', 'suv': 'SUV'}[style]}", *steps)


def drone(arms, size, color, lights, camera, guards):
    k, reach = Kit(), size / 2
    prop, y = min(.127, reach * math.sin(math.pi / arms) * .93), .075
    k.group = "Frame"
    hexagon = [[.085 * math.cos(math.radians(a)) * (1.35 if a % 180 == 0 else 1), .06 * math.sin(math.radians(a))] for a in range(0, 360, 30)]
    k.plate("Bottom plate", hexagon, .005, (0, y - .012, 0), DARK, "carbon", (90, 0, 0))
    k.plate("Top plate", hexagon, .004, (0, y + .035, 0), DARK, "carbon", (90, 0, 0))
    for i in range(4):
        k.rod(f"Standoff {i + 1}", .004, .045, ((.055, -.055)[i % 2], y + .012, (.036, -.036)[i // 2]), color, "metal")
    k.box("Flight controller", .045, .012, .045, (0, y + .004, 0), "#1e7a46", "plastic")
    k.box("Processor", .014, .005, .014, (0, y + .012, 0), "#101317", "plastic")
    k.group = "Shell"
    k.add("Canopy", "dome", (.1, .045, .052), (0, y + .058, 0), color)
    k.add("Canopy stripe", "torus", (.04, .003, 0), (0, y + .05, 0), LIGHT, "emissive", (90, 0, 0), scale=[1.7, 1.02, 1])
    k.group = "Battery"
    k.box("Battery", .11, .03, .042, (-.005, y - .032, 0), "#2b3038", "plastic", round=.005)
    k.box("Battery label", .06, .031, .043, (-.005, y - .032, 0), color, "plastic")
    k.box("Battery strap", .014, .036, .048, (.035, y - .032, 0), "#d3202b", "fabric", round=.002)
    for i in range(arms):
        a = 360 / arms * (i + .5)
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        x, z, n = reach * c, -reach * s, i + 1
        k.group = "Arms"
        k.box(f"Arm {n}", reach - .03, .012, .024, ((reach + .03) / 2 * c, y - .004, -(reach + .03) / 2 * s), DARK, "carbon", (0, a, 0), round=.003)
        k.box(f"Speed controller {n}", .035, .007, .017, (reach * .55 * c, y + .006, -reach * .55 * s), color, "plastic", (0, a, 0))
        k.rod(f"Motor mount {n}", .021, .01, (x, y - .002, z), DARK, "carbon")
        k.add(f"Landing foot {n}", "capsule", (.006, y - .004, .006), (x, (y - .004) / 2, z), DARK, "rubber")
        k.group = "Motors"
        k.rod(f"Motor {n}", .015, .02, (x, y + .013, z), STEEL, "metal")
        k.rod(f"Motor bell {n}", .017, .012, (x, y + .025, z), color, "metal")
        k.rod(f"Shaft {n}", .003, .018, (x, y + .038, z), STEEL, "chrome")
        if lights:
            k.rod(f"Light {n}", .009, .004, (x, y - .009, z), "#ff3344" if c < 0 else "#4dff9d", "emissive")
        k.group = "Propellers"
        k.rod(f"Propeller hub {n}", .008, .008, (x, y + .044, z), color, "plastic")
        blade = [[.004, -.004], [prop * .35, -.012], [prop * .85, -.008], [prop, -.002], [prop * .97, .004], [prop * .4, .009], [.004, .004]]
        for b in range(3):
            k.plate(f"Blade {n}.{b + 1}", blade, .0018, (x, y + .045, z), shade(color, 1.25), "plastic",
                    _lying(120 * b + i * 37, 12), round=0)
        if guards:
            k.group = "Guards"
            k.add(f"Propeller guard {n}", "torus", (prop + .008, .003, 0), (x, y + .036, z), DARK, "plastic", (90, 0, 0))
            k.box(f"Guard strut {n}", prop, .003, .005, (x + (prop + .005) / 2 * c, y + .03, z - (prop + .005) / 2 * s), DARK, "plastic", (0, a, 0))
    if camera:
        k.group = "Camera"
        k.box("Camera mount", .02, .03, .036, (.098, y + .004, 0), DARK, "carbon", rot=(0, 0, 20), round=.003)
        k.box("Camera", .028, .028, .028, (.118, y + .01, 0), "#23272e", "plastic", rot=(0, 0, 20), round=.005)
        k.rod("Lens", .01, .014, (.137, y + .017, 0), "#0a2740", "glass", (0, 0, -70))
        k.add("Lens ring", "tube", (.012, .008, .009), (.133, y + .0155, 0), STEEL, "chrome", (0, 0, -70))
    k.group = "Radio"
    k.beam("Antenna", (-.085, y + .03, .01), (-.125, y + .11, .03), .0018, DARK, "rubber", mirror="z")
    k.ball("Antenna tip", .005, (-.125, y + .112, .03), color, "plastic", mirror="z")
    steps = [("Screw the frame plates together with the standoffs", "Frame"), (f"Attach the {arms} arms and speed controllers", "Arms"),
             ("Mount one motor on each arm", "Motors"), ("Strap in the battery under the frame", "Battery"),
             ("Fit the antennas" + (" and the camera" if camera else ""), "Radio", "Camera"), ("Click on the shell", "Shell"),
             ("Put on the propellers last" + (", then the guards" if guards else ""), "Propellers", "Guards")]
    return k.done({4: "Quadcopter", 6: "Hexacopter", 8: "Octocopter"}.get(arms, f"{arms}-arm drone"), *steps)


def _lying(turn, pitch):
    """Rotation for a flat outline: lay it down, pitch it along its length, then turn it around y."""
    from .designer import _euler, _matrix, _mul
    return _euler(_mul(_matrix([0, turn, 0]), _matrix([-90 + pitch, 0, 0])))


def rocket(height, color, fins, boosters, flame, pad):
    k, r = Kit(), height * .055
    base = height * .1
    body_top = height * .74
    k.group = "Tanks"
    k.spin("Lower stage", [[r * .96, 0], [r, .02 * height], [r, .36 * height]], (0, base, 0), LIGHT)
    k.spin("Upper stage", [[r, 0], [r, .27 * height], [r * .985, .28 * height]], (0, base + .37 * height, 0), LIGHT)
    k.rod("Stage ring", r * 1.03, height * .014, (0, base + .365 * height, 0), DARK, "carbon")
    for i, y in enumerate((.08, .3, .6)):
        k.add(f"Painted band {i + 1}", "tube", (r * 1.012, height * (.05 if i else .1), r * .98), (0, base + y * height, 0), color)
    k.box("Cable duct", r * .16, height * .5, r * .2, (r * 1.02, base + .3 * height, 0), "#d5dade", "metal")
    k.group = "Capsule"
    nose_h = height - body_top
    k.spin("Nose cone", [[r * math.sin(t * math.pi / 2) ** .62 if t < 1 else r, nose_h * .86 * (1 - t)] for t in [1 - i / 14 for i in range(15)]],
           (0, body_top, 0), color)
    k.rod("Nose needle", r * .05, nose_h * .2, (0, body_top + nose_h * .9, 0), STEEL, "chrome", r2=r * .1)
    for i in range(3):
        a = math.radians(-50 + 50 * i)
        x, z = r * .98 * math.cos(a), -r * .98 * math.sin(a)
        rot = (0, math.degrees(a), 90)
        y = base + .55 * height
        k.group = "Windows"
        from .designer import _euler, _matrix, _mul
        rot = _euler(_mul(_matrix([0, math.degrees(a), 0]), _matrix([0, 0, 90])))
        k.add(f"Window frame {i + 1}", "tube", (r * .27, r * .12, r * .2), (x, y, z), STEEL, "chrome", rot)
        k.rod(f"Window {i + 1}", r * .21, r * .08, (x, y, z), "#0f3a5a", "glass", rot)
    k.group = "Engine"
    k.rod("Engine block", r * .8, height * .03, (0, base - height * .012, 0), DARK, "metal", r2=r * .6)
    bell = [[r * .22, 0], [r * .27, -.018 * height], [r * .4, -.045 * height], [r * .5, -.075 * height]]
    k.spin("Main nozzle", bell, (0, base - height * .022, 0), "#6b727a", "metal")
    for i in range(4):
        a = math.radians(45 + 90 * i)
        k.spin(f"Small nozzle {i + 1}", [[p[0] * .42, p[1] * .55] for p in bell], (r * .62 * math.cos(a), base - height * .022, r * .62 * math.sin(a)), "#6b727a", "metal")
    k.group = "Fins"
    fin = [[r * .9, .17 * height], [r * 2.5, .02 * height], [r * 2.6, -.075 * height], [r * 2.3, -.07 * height], [r * .9, 0]]
    k.plate("Fin", fin, r * .13, (0, base, 0), color, round=r * .04, around=fins)
    k.plate("Fin edge", [[r * 2.46, .03 * height], [r * 2.62, .015 * height], [r * 2.7, -.08 * height], [r * 2.5, -.08 * height]], r * .16, (0, base, 0), DARK, "carbon", around=fins)
    if boosters:
        k.group = "Boosters"
        off, br, turn = r * 1.62, r * .5, 180 / fins
        booster = {"around": boosters}
        c, s = math.cos(math.radians(turn)), -math.sin(math.radians(turn))
        k.rod("Booster", br, height * .34, (off * c, base + .19 * height, off * s), LIGHT, "paint", **booster)
        k.add("Booster nose", "cone", (br, height * .08, br), (off * c, base + .4 * height, off * s), color, **booster)
        k.rod("Booster nozzle", br * .55, height * .03, (off * c, base + .008 * height, off * s), "#6b727a", "metal", r2=br * .85, **booster)
        k.box("Booster clamp", r * .8, r * .16, r * .24, (r * 1.15 * c, base + .3 * height, r * 1.15 * s), DARK, "metal", (0, turn, 0), **booster)
    if flame:
        k.group = "Flame"
        for name, w, h, c_ in (("Outer flame", .46, .2, "#ff7a1a"), ("Inner flame", .26, .14, "#fff0b0")):
            k.spin(name, [[.002, -h * height], [r * w * .55, -h * height * .55], [r * w, -h * height * .15], [r * w * .8, 0]], (0, base - .09 * height, 0), c_, "emissive")
    if pad:
        k.group = "Launch pad"
        low = base - .1 * height - (.2 * height if flame else 0)
        k.rod("Pad", r * 5, height * .03, (0, low - .015 * height, 0), "#59616a", "stone")
        k.add("Pad ring", "torus", (r * 4.2, r * .07, 0), (0, low, 0), "#f2c230", "emissive", (90, 0, 0))
        tx, th = -r * 4.1, height * .82
        for i in range(4):
            k.rod(f"Tower post {i + 1}", r * .09, th, (tx + r * (.5, -.5)[i % 2], low + th / 2, r * (.5, -.5)[i // 2]), "#d3202b", "metal")
        for i in range(9):
            y = low + th * (i + .5) / 9
            k.box(f"Tower deck {i + 1}", r * 1.1, r * .06, r * 1.1, (tx, y, 0), "#aab2ba", "metal")
            k.beam(f"Tower brace {i + 1}", (tx - r * .5, y - th / 18, r * .5), (tx + r * .5, y + th / 18, r * .5), r * .04, "#d3202b", mirror="z")
        k.box("Tower arm", r * 2.7, r * .22, r * .3, (tx + r * 1.8, low + th * .8, 0), "#aab2ba", "metal")
    steps = [("Assemble the engine with its nozzles", "Engine"), ("Stack the two fuel stages on top", "Tanks"), (f"Attach the {fins} fins", "Fins")]
    steps += [(f"Clamp on the {boosters} boosters", "Boosters")] if boosters else []
    steps += [("Install the windows", "Windows"), ("Lower the nose cone into place", "Capsule")]
    steps += [("Roll it out to the launch pad", "Launch pad")] if pad else []
    steps += [("Ignition", "Flame")] if flame else []
    return k.done("Rocket", *steps)


def airplane(length, span, color, engines, gear):
    k, r = Kit(), length * .058
    cy = r + (length * .085 if gear else 0)
    half = length / 2
    k.group = "Fuselage"
    profile = [[.004, -half], [r * .3, -half * .96], [r * .62, -half * .78], [r * .9, -half * .5], [r, -half * .3], [r, half * .62],
               [r * .93, half * .76], [r * .72, half * .88], [r * .42, half * .96], [.004, half]]
    k.spin("Fuselage", smooth(profile, 2), (0, cy, 0), LIGHT, rot=(0, 0, -90))
    k.box("Belly stripe", length * .6, r * .1, r * .03, (length * .02, cy - r * .28, r * .965), color, mirror="z")
    n = max(6, int(length * .62 / (r * .42)))
    for i in range(n):
        k.box(f"Window {i + 1}", r * .15, r * .2, r * .03, (half * .56 - i * length * .5 / n, cy + r * .22, r * .972), "#12344d", "glass", round=r * .05, mirror="z")
    k.box("Door", r * .42, r * .95, r * .03, (half * .64, cy + r * .02, r * .985), "#dde3e8", "paint", round=r * .06, mirror="z")
    k.box("Cockpit window", r * .34, r * .3, r * .5, (half * .855, cy + r * .5, r * .28), "#0d2233", "glass", rot=(0, 38, -28), round=r * .05, mirror="z")
    k.group = "Wings"
    root, tip, sweep = length * .21, length * .075, span * .16
    wing = [[root * .5, 0], [-sweep * .75 + tip * .5, span / 2 - r * .5], [-sweep * .75 - tip * .5, span / 2 - r * .5], [-root * .5, span * .13], [-root * .55, 0]]
    k.plate("Wing", wing, r * .17, (length * .03, cy - r * .5, r * .5), "#dfe5ea", "metal", (90 - 4, 0, 0), round=r * .05, mirror="z")
    k.box("Winglet", tip * .8, r * .9, r * .07, (length * .03 - sweep * .77, cy - r * .5 + (span / 2) * math.sin(math.radians(4)) + r * .4, span / 2 - r * .06), color, rot=(8, 0, 18), round=r * .02, mirror="z")
    k.group = "Tail"
    fin = [[length * .1, 0], [-length * .02, length * .16], [-length * .075, length * .16], [-length * .055, 0]]
    k.plate("Tail fin", fin, r * .13, (-half * .82, cy + r * .5, 0), color, round=r * .04)
    stab = [[length * .05, 0], [-length * .035, span * .19], [-length * .075, span * .19], [-length * .045, 0]]
    k.plate("Tailplane", stab, r * .1, (-half * .84, cy + r * .28, 0), "#dfe5ea", "metal", (88, 0, 0), round=r * .03, mirror="z")
    k.group = "Engines"
    for i in range(engines // 2):
        z = span * (.17 + .15 * i)
        x = length * .03 + root * .42 - z * sweep * 1.5 / span
        y = cy - r * .5 + z * math.sin(math.radians(4)) - r * .5
        er = r * .4
        k.spin(f"Engine {i + 1}", [[er * .5, -er * 2], [er * .8, -er * 1.2], [er, 0], [er, er * 1.1], [er * .9, er * 1.35]], (x, y, z), color, rot=(0, 0, -90), mirror="z")
        k.add(f"Engine lip {i + 1}", "torus", (er * .9, er * .09, 0), (x + er * 1.33, y, z), STEEL, "chrome", (0, 90, 0), mirror="z")
        k.rod(f"Fan {i + 1}", er * .84, er * .1, (x + er * 1.25, y, z), "#20252b", "metal", (0, 0, 90), mirror="z")
        k.add(f"Fan cone {i + 1}", "cone", (er * .24, er * .4, er * .24), (x + er * 1.45, y, z), STEEL, "chrome", (0, 0, -90), mirror="z")
        k.box(f"Pylon {i + 1}", er * 2.2, r * .4, r * .1, (x - er * .3, y + r * .33, z), "#dfe5ea", "metal", mirror="z")
    if gear:
        k.group = "Landing gear"
        wr = length * .02
        for x, z, name, opts in ((half * .68, 0, "Nose", {}), (-length * .03, r * .95, "Main", {"mirror": "z"})):
            top = cy - r * .8
            k.rod(f"{name} strut", wr * .25, top - wr, (x, (top + wr) / 2 + wr * .3, z), STEEL, "chrome", **opts)
            for side in (-1, 1):
                k.rod(f"{name} wheel {'A' if side < 0 else 'B'}", wr, wr * .7, (x, wr, z + side * wr * .75), "#14161a", "rubber", (90, 0, 0), **opts)
    k.group = "Lights"
    k.ball("Wing light", r * .06, (length * .03 - sweep * .7, cy - r * .5 + span / 2 * math.sin(math.radians(4)), span / 2 - r * .1), "#4dff9d", "emissive")
    k.ball("Wing light left", r * .06, (length * .03 - sweep * .7, cy - r * .5 + span / 2 * math.sin(math.radians(4)), -span / 2 + r * .1), "#ff3344", "emissive")
    k.ball("Beacon", r * .08, (0, cy + r, 0), "#ff3344", "emissive")
    return k.done("Airliner", ("Join the fuselage sections", "Fuselage"), ("Attach both wings", "Wings"), ("Mount the tail fin and tailplane", "Tail"),
                  (f"Hang the {engines // 2 * 2} engines under the wings", "Engines"), ("Fit the landing gear and lights", "Landing gear", "Lights"))


def spaceship(length, color, glow, wings, guns):
    k, h = Kit(), length / 2
    y = length * .13
    k.group = "Hull"
    side = smooth([[h, 0], [h * .55, length * .045], [h * .1, length * .075], [-h * .7, length * .085], [-h * .95, length * .05],
                   [-h * .95, -length * .035], [-h * .5, -length * .055], [h * .4, -length * .035], [h, 0]], 2)
    k.plate("Hull", side, length * .13, (0, y, 0), "#aeb8c2", "metal", round=length * .014)
    nose = [[h * .72, 0], [h * .3, length * .11], [-h * .8, length * .13], [-h * .92, length * .09], [-h * .92, 0]]
    k.plate("Side armour", nose, length * .035, (0, y, length * .02), color, rot=(90, 0, 0), round=length * .01, mirror="z")
    k.box("Spine", length * .5, length * .025, length * .05, (-h * .4, y + length * .085, 0), DARK, "carbon", round=length * .006)
    for i in range(5):
        k.box(f"Panel line {i + 1}", length * .004, length * .037, length * .2, (h * .3 - i * length * .13, y, 0), DARK, "metal")
        k.box(f"Vent {i + 1}", length * .012, length * .012, length * .034, (-h * .15 - i * length * .045, y + length * .1, 0), glow, "emissive")
    k.group = "Cockpit"
    k.add("Canopy", "sphere", (length * .13, length * .05, length * .045), (h * .22, y + length * .06, 0), "#0d2a3d", "glass")
    k.box("Pilot seat", length * .03, length * .055, length * .035, (h * .16, y + length * .065, 0), "#d3202b", "fabric", round=length * .006)
    k.add("Canopy frame", "torus", (length * .046, length * .004, 0), (h * .22, y + length * .06, 0), DARK, "metal", (0, 90, 0))
    k.group = "Wings"
    wing = [[h * .12, 0], [-h * .55, length * .36], [-h * .78, length * .38], [-h * .8, length * .3], [-h * .72, 0]]
    tilts = (12, -14) if wings == 4 else (3,)
    for i, tilt in enumerate(tilts):
        rise = math.sin(math.radians(tilt))
        k.plate(f"Wing {i + 1}", wing, length * .018, (0, y + rise * length * .05, length * .08), "#8f9aa5", "metal", (90 - tilt, 0, 0), round=length * .005, mirror="z")
        k.plate(f"Wing paint {i + 1}", [[p[0] * .94 - h * .03, p[1] * .55 + length * .12] for p in wing[:4]] + [[-h * .74, length * .12]], length * .022,
                (0, y + rise * length * .05, length * .08), color, "paint", (90 - tilt, 0, 0), round=length * .004, mirror="z")
        ex, ey, ez = -h * .66, y + rise * length * .43, length * (.08 + .38 * math.cos(math.radians(tilt)))
        k.group = "Wing tips"
        k.box(f"Wing tip {i + 1}", length * .2, length * .03, length * .02, (ex + length * .02, ey, ez), DARK, "carbon", round=length * .006, mirror="z")
        k.box(f"Tip light {i + 1}", length * .08, length * .008, length * .024, (ex + length * .03, ey, ez), glow, "emissive", mirror="z")
        if guns:
            k.group = "Cannons"
            k.rod(f"Cannon {i + 1}", length * .008, length * .26, (ex + length * .22, ey, ez), STEEL, "metal", (0, 0, 90), mirror="z")
            k.add(f"Muzzle {i + 1}", "tube", (length * .012, length * .03, length * .007), (ex + length * .345, ey, ez), "#d3202b", "metal", (0, 0, 90), mirror="z")
        k.group = "Wings"
    k.group = "Engines"
    er = length * .052
    for name, ez, ey in (("Main engine", length * .115, y + length * .012),):
        k.spin(name, [[er * .8, -er * 1.6], [er * 1.05, -er * .8], [er * 1.05, er * 1.6], [er * .6, er * 3]], (-h * .82, ey, ez), "#59626c", "metal", (0, 0, -90), mirror="z")
        k.add(f"{name} ring", "torus", (er * .86, er * .14, 0), (-h * .82 - er * 1.6, ey, ez), STEEL, "chrome", (0, 90, 0), mirror="z")
        k.rod(f"{name} glow", er * .78, er * .2, (-h * .82 - er * 1.58, ey, ez), glow, "emissive", (0, 0, 90), mirror="z")
        k.add(f"{name} plume", "cone", (er * .6, er * 3.4, er * .6), (-h * .82 - er * 3.2, ey, ez), glow, "emissive", (0, 0, 90), mirror="z")
    k.box("Stabiliser", length * .12, length * .12, length * .012, (-h * .72, y + length * .14, length * .07), color, rot=(-18, 0, 24), round=length * .004, mirror="z")
    k.group = "Landing gear"
    for x, z, opts in ((h * .45, 0, {}), (-h * .5, length * .12, {"mirror": "z"})):
        k.rod("Gear leg", length * .008, y * .8, (x, y * .44, z), STEEL, "chrome", **opts)
        k.box("Gear foot", length * .05, length * .012, length * .035, (x, length * .006, z), DARK, "metal", round=length * .003, **opts)
    steps = [("Build the hull and its armour", "Hull"), ("Install the engines", "Engines"), (f"Attach the {wings} wings and their tips", "Wings", "Wing tips")]
    steps += [("Arm the cannons", "Cannons")] if guns else []
    return k.done("Star fighter", *steps, ("Fit the cockpit", "Cockpit"), ("Fold out the landing gear", "Landing gear"))


def boat(length, color, cabin, sail):
    k, h, w = Kit(), length / 2, length * .16

    def deck(scale_l, scale_w):  # boat outline from above, bow at +x
        half = [[h * scale_l, 0], [h * .72 * scale_l, w * .5 * scale_w], [h * .3 * scale_l, w * .9 * scale_w], [-h * .3 * scale_l, w * scale_w], [-h * .95 * scale_l, w * .85 * scale_w]]
        half = smooth(half, 2)
        return half + [[x, -z] for x, z in reversed(half)][:-1]
    k.group = "Hull"
    layers = 14
    for i in range(layers):
        t = i / (layers - 1)
        c = "#7a1f22" if t < .35 else LIGHT if .35 <= t < .5 else color
        k.plate(f"Hull layer {i + 1}", deck(.8 + .2 * t ** .7, .35 + .65 * t ** .55), length * .0105, (-h * .06 * (1 - t), length * (.012 + .12 * t), 0), c, rot=(-90, 0, 0), round=length * .001)
    top = length * .138
    k.box("Keel", length * .5, length * .035, length * .012, (-h * .1, -length * .012, 0), "#7a1f22", round=length * .004)
    k.group = "Deck"
    k.plate("Deck", deck(.955, .93), length * .006, (0, top + length * .001, 0), "#a9713d", "wood", (-90, 0, 0))
    for i in range(7):
        x = h * .62 - i * length * .22 * .95
        z = w * (.62 if i == 0 else .86 if i in (1, 6) else .92)
        if x > -h * .95:
            k.rod(f"Rail post {i + 1}", length * .003, length * .06, (x, top + length * .03, z), STEEL, "chrome", mirror="z")
    k.beam("Rail front", (h * .62, top + length * .06, w * .62), (h * .62 - length * .209, top + length * .06, w * .86), length * .003, STEEL, "chrome", mirror="z")
    k.beam("Rail side", (h * .62 - length * .209, top + length * .06, w * .86), (-h * .9, top + length * .06, w * .87), length * .003, STEEL, "chrome", mirror="z")
    if cabin:
        k.group = "Cabin"
        base = top + length * .004
        front = [[length * .16, 0], [length * .07, length * .075], [-length * .17, length * .075], [-length * .19, 0]]
        k.plate("Cabin", front, w * 1.15, (-length * .02, base, 0), LIGHT, round=length * .006)
        k.plate("Cabin windows", [[length * .115, length * .026], [length * .07, length * .062], [-length * .14, length * .062], [-length * .14, length * .026]], w * 1.17, (-length * .02, base, 0), "#0d2233", "glass")
        k.box("Windscreen", length * .004, length * .055, w * .95, (length * .0975, base + length * .043, 0), "#0d2233", "glass", (0, 0, 50.2))
        k.box("Cabin roof", length * .28, length * .008, w * 1.3, (-length * .065, base + length * .08, 0), color, round=length * .003)
        k.rod("Radar mast", length * .004, length * .05, (-length * .1, base + length * .105, 0), STEEL, "metal")
        k.box("Radar", length * .01, length * .01, length * .07, (-length * .1, base + length * .133, 0), LIGHT, "plastic", round=length * .003)
    if sail:
        k.group = "Sails"
        m = length * .95
        mx = length * .12
        k.rod("Mast", length * .006, m, (mx, top + m / 2, 0), "#d9dee3", "metal", r2=length * .009)
        k.rod("Boom", length * .005, length * .44, (mx - length * .22, top + length * .13, 0), "#d9dee3", "metal", (0, 0, 90))
        k.plate("Main sail", smooth([[0, length * .02], [-length * .42, length * .02], [-length * .27, m * .45], [-length * .01, m * .84]], 1), length * .003, (mx - length * .01, top + length * .12, 0), "#fbfaf4", "fabric")
        k.plate("Front sail", smooth([[length * .015, 0], [length * .33, -length * .06], [length * .02, m * .72]], 1), length * .003, (mx, top + length * .1, 0), color, "fabric")
        k.beam("Front stay", (h * .95, top, 0), (mx, top + m * .97, 0), length * .0015, STEEL)
    else:
        k.group = "Engine"
        k.box("Outboard engine", length * .045, length * .075, length * .05, (-h * .98, top + length * .03, 0), DARK, "plastic", round=length * .012)
        k.box("Engine shaft", length * .02, length * .12, length * .015, (-h * .99, top - length * .06, 0), DARK, "metal")
        k.plate("Propeller", [[-length * .025, -length * .004], [length * .025, -length * .004], [length * .025, length * .004], [-length * .025, length * .004]], length * .004, (-h * 1.02, top - length * .11, 0), STEEL, "chrome", (0, 90, 30))
    steps = [("Build up the hull from the keel", "Hull"), ("Lay the wooden deck and mount the railing", "Deck")]
    steps += [("Set the cabin on the deck", "Cabin")] if cabin else []
    steps += [("Raise the mast and hoist the sails", "Sails")] if sail else [("Hang the engine at the back", "Engine")]
    return k.done("Sailing boat" if sail else "Motor boat", *steps)


# ================================================================ buildings

def house(floors, width, depth, roof, walls, roof_color, garage, chimney, garden):
    k, storey, t = Kit(), 2.8, .25
    top = .3 + floors * storey
    w2, d2 = width / 2, depth / 2  # the front with the door faces +z here and is turned to +x at the end
    k.group = "Foundation"
    k.box("Foundation", width + .4, .3, depth + .4, (0, .15, 0), "#8d9298", "stone")
    k.box("Floor", width - .1, .05, depth - .1, (0, .32, 0), "#b98a57", "wood")
    k.group = "Walls"
    cols = max(2, round(width / 2.6))
    spots = [-w2 + width * (i + .5) / cols for i in range(cols)]
    door = min(range(cols), key=lambda i: abs(spots[i]))
    for f in range(floors):
        y = .3 + f * storey
        for side, z in (("Front", d2 - t / 2), ("Back", -d2 + t / 2)):
            holes = []
            for i, x in enumerate(spots):
                if side == "Front" and f == 0 and i == door:
                    holes.append([[x - .52, .0], [x - .52, 2.15], [x + .52, 2.15], [x + .52, .0]])
                else:
                    holes.append([[x - .6, .9], [x - .6, 2.2], [x + .6, 2.2], [x + .6, .9]])
            k.plate(f"{side} wall {f + 1}", [[-w2, -.0], [w2, -.0], [w2, storey], [-w2, storey]], t, (0, y, z), walls, "stone", holes=holes, round=0)
        k.plate(f"Side wall {f + 1}", [[-d2 + t, 0], [d2 - t, 0], [d2 - t, storey], [-d2 + t, storey]], t, (w2 - t / 2, y, 0), walls, "stone", (0, 90, 0),
                holes=[[[-.6, .9], [-.6, 2.2], [.6, 2.2], [.6, .9]]], round=0, mirror="x")
        if f:
            k.box(f"Ceiling {f}", width - .1, .15, depth - .1, (0, y, 0), "#d9d4ca", "wood")
            k.box(f"Floor band {f}", width + .06, .14, depth + .06, (0, y, 0), shade(walls, .8), "stone")
    k.group = "Windows"
    for f in range(floors):
        y = .3 + f * storey + 1.55
        for side, z, sign in (("front", d2, 1), ("back", -d2, -1)):
            for i, x in enumerate(spots):
                if side == "front" and f == 0 and i == door:
                    continue
                _window(k, f"Window {side} {f + 1}.{i + 1}", (x, y, z), sign)
        k.box(f"Side window glass {f + 1}", .05, 1.3, 1.2, (w2 - t / 2, y, 0), "#1b3a4d", "glass", mirror="x")
        outer, hole = _ring(.64, .69)
        k.plate(f"Side window frame {f + 1}", outer, .1, (w2 - .02, y, 0), "#ffffff", "plastic", (0, 90, 0), holes=hole, round=0, mirror="x")
        k.box(f"Side window sill {f + 1}", .22, .05, 1.45, (w2 + .06, y - .7, 0), "#e8eaec", "stone", mirror="x")
    k.group = "Door"
    x = spots[door]
    k.box("Front door", 1.0, 2.1, .08, (x, 1.36, d2 - .1), roof_color, "wood", round=.01)
    for i in range(2):
        k.box(f"Door panel {i + 1}", .7, .7, .03, (x, .95 + i * .85, d2 - .06), shade(roof_color, .75), "wood", round=.01)
    k.ball("Door knob", .04, (x + .38, 1.3, d2 - .02), "#d4a017", "gold")
    k.box("Doorstep", 1.6, .15, .9, (x, .225, d2 + .45), "#9aa0a6", "stone")
    k.box("Lower step", 1.9, .15, 1.2, (x, .075, d2 + .6), "#8d9298", "stone")
    k.box("Porch roof", 1.8, .1, 1.1, (x, 2.75, d2 + .5), roof_color, "stone", rot=(8, 0, 0), round=.02)
    k.rod("Porch post", .05, 2.35, (x - .8, 1.47, d2 + .85), "#ffffff", "wood")
    k.rod("Porch post right", .05, 2.35, (x + .8, 1.47, d2 + .85), "#ffffff", "wood")
    k.ball("Porch lamp", .08, (x + .75, 2.3, d2 + .06), "#ffe9b0", "emissive")
    k.group = "Roof"
    if roof == "gable":
        rise = depth * .36
        slope = math.hypot(d2 + .5, rise * (d2 + .5) / d2)
        angle = math.degrees(math.atan2(rise, d2))
        k.plate("Gable", [[-d2, 0], [d2, 0], [0, rise]], t, (w2 - t / 2, top, 0), walls, "stone", (0, 90, 0), round=0, mirror="x")
        a = math.radians(angle)
        k.box("Roof side", width + .8, .16, slope, (0, top + rise - slope / 2 * math.sin(a) + .08 * math.cos(a), slope / 2 * math.cos(a) + .08 * math.sin(a)), roof_color, "brick", (angle, 0, 0), round=.02, mirror="z")
        k.rod("Roof ridge", .11, width + .84, (0, top + rise + .1, 0), shade(roof_color, .75), "stone", (0, 0, 90))
        k.rod("Gutter", .07, width + .8, (0, top - .5 * rise / d2 + .02, d2 + .5), "#e8eaec", "metal", (0, 0, 90), mirror="z")
        k.rod("Drain pipe", .045, top - .3, (w2 + .02, top / 2 + .1, d2 + .08), "#e8eaec", "metal", mirror="z")
        k.add("Attic window", "tube", (.38, .12, .3), (w2, top + rise * .42, 0), "#ffffff", "plastic", (0, 0, 90), mirror="x")
        k.rod("Attic glass", .31, .06, (w2, top + rise * .42, 0), "#1b3a4d", "glass", (0, 0, 90), mirror="x")
    else:
        rise = .5
        k.box("Roof slab", width + .7, .28, depth + .7, (0, top + .14, 0), "#e8eaec", "stone", round=.02)
        k.box("Roof edge", width + .74, .1, depth + .74, (0, top + .3, 0), roof_color, "metal")
        for i in range(max(2, int(width / 2.2))):
            k.box(f"Solar panel {i + 1}", 1.6, .05, 1.0, (-w2 + 1.4 + i * 2.0, top + .62, -.2), "#14305c", "glass", rot=(28, 0, 0), round=.01)
            k.box(f"Solar stand {i + 1}", 1.4, .5, .05, (-w2 + 1.4 + i * 2.0, top + .5, -.5), STEEL, "metal")
    if chimney:
        cy = top + rise * .75
        k.box("Chimney", .7, 1.9, .7, (-width * .28, cy + .3, -depth * .14), "#9c4a36", "brick")
        k.box("Chimney cap", .86, .12, .86, (-width * .28, cy + 1.28, -depth * .14), "#6d7278", "stone")
        k.rod("Chimney pot", .15, .35, (-width * .28, cy + 1.5, -depth * .14), "#b5613f", "stone", r2=.19)
    if garage:
        k.group = "Garage"
        gx = w2 + 1.7
        gd = min(depth, 6)
        gz = d2 - gd / 2
        k.box("Garage", 3.4, 2.7, gd, (gx + .02, 1.55, gz), shade(walls, .93), "stone")
        k.box("Garage roof", 3.8, .2, gd + .4, (gx + .1, 3.0, gz), roof_color, "stone", round=.02)
        for i in range(5):
            k.box(f"Garage door panel {i + 1}", 2.7, .42, .08, (gx, .55 + i * .45, gz + gd / 2 + .02), "#e3e6e9", "metal", round=.02)
        k.box("Driveway", 3.0, .06, 4.0, (gx, .03, gz + gd / 2 + 2.1), "#70767c", "stone")
    if garden:
        k.group = "Garden"
        lot_x, lot_z = width + (12 if garage else 7), depth + 10
        cx = 2 if garage else 0
        k.box("Lawn", lot_x, .1, lot_z, (cx, -.05, 1.5), "#4c8f3c", "grass", round=.02)
        for i in range(5):
            k.box(f"Path stone {i + 1}", 1.1, .06, .55, (x + (.06, -.05)[i % 2], .02, d2 + 1.65 + i * .75), "#a7adb3", "stone", round=.03)
        for i, (tx, tz, s) in enumerate(((-w2 - 2.2, d2 + 2.5, 1), (-w2 - 2.0, -d2 - 1.2, 1.25), (cx + lot_x / 2 - 1.3, -d2 - 1.4, 1.1))):
            k.rod(f"Tree trunk {i + 1}", .13 * s, 1.7 * s, (tx, .85 * s, tz), "#6b4a2f", "wood", r2=.2 * s)
            for j, (dx, dy, dz, r) in enumerate(((0, 2.5, 0, .95), (.55, 2.1, .2, .65), (-.5, 2.2, -.25, .7), (.1, 2.15, .6, .6))):
                k.ball(f"Leaves {i + 1}.{j + 1}", r * s, (tx + dx * s, dy * s, tz + dz * s), ("#3f7f35", "#4f9440")[j % 2], "grass")
        for i in range(4):
            bx = -w2 + .7 + i * (width - 1.4) / 3
            if abs(bx - x) > 1.2:
                k.ball(f"Bush {i + 1}", (.5, .42, .42), (bx, .35, d2 + .75), "#3f7f35", "grass")
        fence = cx - lot_x / 2 + .15
        k.box("Fence post", .08, .9, .08, (fence, .45, 1.5 - lot_z / 2 + .2), "#f1f3f5", "wood", row=max(2, int(lot_z // 1.2)), step=[0, 0, 1.2])
        k.box("Fence rail", .05, .1, lot_z - .5, (fence, .7, 1.4), "#f1f3f5", "wood")
        k.box("Fence rail low", .05, .1, lot_z - .5, (fence, .35, 1.4), "#f1f3f5", "wood")
    from .designer import turned
    k.parts = [p for raw in k.parts for p in _turn(raw, turned)]
    steps = [("Pour the foundation and lay the floor", "Foundation"), (f"Raise the walls of {floors} floor{'s' if floors > 1 else ''}", "Walls"),
             ("Set the roof on top", "Roof"), ("Install the windows", "Windows"), ("Hang the front door and build the porch", "Door")]
    steps += [("Add the garage and driveway", "Garage")] if garage else []
    steps += [("Plant the garden", "Garden")] if garden else []
    return k.done(f"{'Family' if roof == 'gable' else 'Modern'} house", *steps)


def _turn(raw, turned):
    """Carry out the copies first (they are meant in the house's own directions), then turn front +z to +x."""
    from .designer import expand
    return [turned(p, 90) for p in expand([raw])]


def _ring(hw, hh, border=.08):
    """Outline and hole of a rectangular frame."""
    outer = [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]]
    a, b = hw - border, hh - border
    return outer, [[[-a, -b], [a, -b], [a, b], [-a, b]]]


def _window(k, name, at, sign):
    x, y, z = at
    outer, hole = _ring(.64, .69)
    k.box(f"{name} glass", 1.2, 1.3, .05, (x, y, z - sign * .125), "#1b3a4d", "glass")
    k.plate(f"{name} frame", outer, .1, (x, y, z - sign * .02), "#ffffff", "plastic", holes=hole, round=0)
    k.box(f"{name} bar", .05, 1.3, .07, (x, y, z - sign * .03), "#ffffff", "plastic")
    k.box(f"{name} sill", 1.45, .05, .22, (x, y - .7, z + sign * .06), "#e8eaec", "stone")


def castle(towers, size, color, roof_color, flags, moat):
    k = Kit()
    r = size / 2  # distance of the towers from the middle
    wall_h, wall_t, tr = size * .2, size * .045, size * .085
    k.group = "Ground"
    if moat:
        k.rod("Moat", r * 1.62, .12, (0, -.1, 0), "#1d5f86", "glass")
        k.rod("Island", r * 1.3, .3, (0, -.05, 0), "#5b8a45", "grass", r2=r * 1.36)
        k.rod("Outer bank", r * 1.9, .1, (0, -.21, 0), "#5b8a45", "grass")
    else:
        k.rod("Hill", r * 1.35, .3, (0, -.05, 0), "#5b8a45", "grass", r2=r * 1.6)
    corners = [(r * math.cos(2 * math.pi * (i + .5) / towers), -r * math.sin(2 * math.pi * (i + .5) / towers)) for i in range(towers)]
    for i, (x, z) in enumerate(corners):
        nx, nz = corners[(i + 1) % towers]
        gate = i == towers - 1  # the wall that faces +x
        length, a = math.hypot(nx - x, nz - z), math.degrees(math.atan2(-(nz - z), nx - x))
        mx, mz = (x + nx) / 2, (z + nz) / 2
        k.group = "Walls"
        out = 1 / math.hypot(mx, mz)
        if gate:
            gw, gh = length * .13, wall_h * .62
            arch = [[-gw, 0]] + [[gw * math.cos(t), gh + gw * math.sin(t) * .8] for t in [math.pi - j * math.pi / 10 for j in range(11)]] + [[gw, 0]]
            outline = [[-length / 2, 0], [-gw, 0], *arch[1:-1], [gw, 0], [length / 2, 0], [length / 2, wall_h], [-length / 2, wall_h]]
            k.plate("Gate wall", outline, wall_t, (mx, .1, mz), color, "brick", (0, a, 0), round=0)
            k.group = "Gate"
            k.plate("Gate", arch, wall_t * .3, (mx, .1, mz), "#6b4626", "wood", (0, a, 0), round=0)
            for j in range(5):
                k.box(f"Gate iron {j + 1}", gw * .06, gh * .98, wall_t * .4, (mx, .1 + gh * .5, mz - gw * (-.7 + j * .35)), "#2a2e33", "metal", rot=(0, a, 0))
            k.box("Drawbridge", r * .62, .1, gw * 2.3, (mx + r * .31 + wall_t / 2, .12, mz), "#7a5330", "wood", round=.02)
            for side in (-1, 1):
                k.beam(f"Chain {'A' if side < 0 else 'B'}", (mx + wall_t / 2, wall_h * .85, mz + side * gw * 1.1), (mx + r * .56, .2, mz + side * gw * 1.1), size * .003, "#8b949e")
                k.rod(f"Gate tower {'A' if side < 0 else 'B'}", tr * .62, wall_h * 1.4, (mx + wall_t * .4, wall_h * .7, mz + side * gw * 2), color, "brick")
                k.add(f"Gate tower roof {'A' if side < 0 else 'B'}", "cone", (tr * .8, wall_h * .55, 0), (mx + wall_t * .4, wall_h * 1.67, mz + side * gw * 2), roof_color, "stone")
                k.ball(f"Torch {'A' if side < 0 else 'B'}", size * .008, (mx + wall_t * .7, wall_h * .55, mz + side * gw * 1.25), "#ffb347", "emissive")
            k.group = "Walls"
        else:
            k.box(f"Wall {i + 1}", length, wall_h, wall_t, (mx, wall_h / 2 + .1, mz), color, "brick", (0, a, 0), round=0)
        n = max(3, int(length / (size * .055)))
        for j in range(n):
            f = (j + .5) / n - .5
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            k.box(f"Battlement {i + 1}.{j + 1}", length / n * .55, size * .03, wall_t * .4, (mx + f * length * c + mx * out * wall_t * .3, wall_h + .1 + size * .015, mz - f * length * s + mz * out * wall_t * .3), color, "brick", (0, a, 0), round=0)
        k.group = "Towers"
        th = wall_h * 1.55
        k.rod(f"Tower {i + 1}", tr, th, (x, th / 2, z), color, "brick", r2=tr * 1.12)
        k.add(f"Tower crown {i + 1}", "tube", (tr * 1.18, size * .035, tr * .9), (x, th + size * .012, z), shade(color, .85), "brick")
        k.add(f"Tower roof {i + 1}", "cone", (tr * 1.25, wall_h * .95, 0), (x, th + size * .03 + wall_h * .475, z), roof_color, "stone")
        for j in range(2):
            d = math.hypot(x, z)
            k.box(f"Tower window {i + 1}.{j + 1}", tr * .25, tr * .7, tr * .25, (x + x / d * tr * .98, th * (.45 + .3 * j), z + z / d * tr * .98), "#ffd98a", "emissive", (0, math.degrees(math.atan2(-z, x)), 0), round=.02)
        if flags:
            _flag(k, f"{i + 1}", (x, th + size * .03 + wall_h * .92, z), size * .07, roof_color)
    k.group = "Keep"
    kw, kh = size * .3, wall_h * 2.1
    k.box("Keep", kw, kh, kw, (-r * .12, kh / 2 + .1, 0), shade(color, 1.12), "brick", round=0)
    k.box("Keep crown", kw * 1.1, size * .03, kw * 1.1, (-r * .12, kh + .1, 0), shade(color, .85), "brick", round=0)
    for ox in (-1, 1):
        for oz in (-1, 1):
            n = f"{ox}{oz}".replace("-1", "A").replace("1", "B")
            px, pz = -r * .12 + ox * kw * .5, oz * kw * .5
            k.rod(f"Keep turret {n}", kw * .13, kh * 1.18, (px, kh * .59 + .1, pz), color, "brick")
            k.add(f"Keep turret roof {n}", "cone", (kw * .18, wall_h * .5, 0), (px, kh * 1.18 + wall_h * .25 + .1, pz), roof_color, "stone")
    k.add("Keep roof", "pyramid", (kw * .95, wall_h * .7, kw * .95), (-r * .12, kh + wall_h * .35 + size * .015 + .1, 0), roof_color, "stone")
    for j in range(3):
        for i in range(2):
            k.box(f"Keep window {j + 1}.{i + 1}", .06 * kw, kh * .1, kw * .08, (-r * .12 + kw * .5, kh * (.35 + .2 * j), kw * (-.18 + .36 * i)), "#ffd98a", "emissive", round=.02)
    k.box("Keep door", .06 * kw, kh * .2, kw * .22, (-r * .12 + kw * .5, kh * .1 + .1, 0), "#6b4626", "wood", round=.02)
    if flags:
        _flag(k, "keep", (-r * .12, kh + wall_h * .68 + .1, 0), size * .12, roof_color)
    return k.done("Castle", ("Dig the ground works" + (" and flood the moat" if moat else ""), "Ground"), (f"Raise the {towers} corner towers", "Towers"),
                  ("Connect them with the walls and battlements", "Walls"), ("Build the gate with its drawbridge", "Gate"), ("Finish the keep in the middle", "Keep"),
                  *([("Hoist the flags", "Flags")] if flags else []))


def _flag(k, name, at, height, color):
    before, k.group = k.group, "Flags"
    x, y, z = at
    k.rod(f"Flag pole {name}", height * .025, height, (x, y + height / 2, z), "#8a6a45", "wood")
    k.plate(f"Flag {name}", [[0, 0], [height * .6, height * .17], [0, height * .34]], height * .02, (x, y + height * .62, z), color, "fabric", round=0)
    k.group = before


# ================================================================ characters and things

def robot(height, color, eyes, build, pack):
    k, u = Kit(), height / 1.8  # drawn 1.8 m tall
    b = {"normal": 1.0, "slim": .84, "heavy": 1.24}[build]
    dark = "#2a2f37"

    def p(*v):
        return [n * u for n in v]
    k.group = "Torso"
    k.add("Chest", "box", p(.27 * b, .36, .46 * b), p(0, 1.24, 0), color, round=.07 * u)
    k.add("Chest plate", "box", p(.06, .24, .34 * b), p(.125 * b, 1.27, 0), shade(color, 1.25), round=.025 * u)
    k.add("Power core", "cylinder", p(.055, .03, .055), p(.165 * b, 1.27, 0), eyes, "emissive", (0, 0, 90))
    k.add("Core ring", "torus", p(.062, .011, 0), p(.165 * b, 1.27, 0), STEEL, "chrome", (0, 90, 0))
    k.add("Collar", "cylinder", p(.1, .05, .14), p(0, 1.44, 0), dark, "metal")
    k.add("Waist", "cylinder", p(.1 * b, .14, .085 * b), p(0, 1.01, 0), dark, "rubber")
    for i in range(3):
        k.add(f"Waist ring {i + 1}", "torus", p(.1 * b, .011, 0), p(0, .96 + i * .045, 0), "#4a525c", "metal", (90, 0, 0))
    k.add("Hips", "box", p(.2 * b, .14, .32 * b), p(0, .89, 0), color, round=.045 * u)
    k.add("Belt", "box", p(.21 * b, .03, .33 * b), p(0, .945, 0), dark, "metal", round=.01 * u)
    k.group = "Head"
    k.add("Neck", "cylinder", p(.045, .08, .05), p(0, 1.49, 0), "#4a525c", "metal")
    k.add("Head", "box", p(.2, .21, .2), p(.005, 1.63, 0), color, round=.065 * u)
    k.add("Visor", "box", p(.05, .075, .17), p(.09, 1.645, 0), "#0b0f14", "glass", round=.022 * u)
    k.add("Eye", "sphere", p(.012, .018, .024), p(.115, 1.647, .042), eyes, "emissive", mirror="z")
    k.add("Jaw", "box", p(.04, .035, .1), p(.092, 1.565, 0), dark, "metal", round=.01 * u)
    k.add("Ear", "cylinder", p(.038, .03, .038), p(0, 1.64, .108), dark, "metal", (90, 0, 0), mirror="z")
    k.add("Ear light", "cylinder", p(.018, .008, .018), p(0, 1.64, .126), eyes, "emissive", (90, 0, 0), mirror="z")
    k.add("Antenna", "cylinder", p(.004, .1, .006), p(-.02, 1.72, .11), STEEL, "chrome")
    k.add("Antenna tip", "sphere", p(.011, .011, .011), p(-.02, 1.775, .11), eyes, "emissive")
    k.group = "Arms"
    s = .3 * b
    k.add("Shoulder", "sphere", p(.085, .085, .08), p(0, 1.35, s), color, mirror="z")
    k.add("Shoulder joint", "cylinder", p(.045, .1, .045), p(0, 1.34, s - .07), dark, "metal", (90, 0, 0), mirror="z")
    k.add("Upper arm", "capsule", p(.042, .27, .042), p(0, 1.19, s + .015), "#4a525c", "metal", (-4, 0, 0), mirror="z")
    k.add("Elbow", "cylinder", p(.045, .09, .045), p(0, 1.06, s + .025), dark, "metal", (90, 0, 0), mirror="z")
    k.add("Forearm", "cylinder", p(.045, .25, .062), p(.03, .94, s + .03), color, "paint", (0, 0, 14), mirror="z")
    k.add("Wrist", "torus", p(.042, .01, 0), p(.06, .815, s + .03), eyes, "emissive", (90, 0, 0), mirror="z")
    k.add("Palm", "box", p(.045, .08, .075), p(.07, .765, s + .03), dark, "metal", round=.012 * u, mirror="z")
    for i in range(3):
        k.add(f"Finger {i + 1}", "capsule", p(.0105, .085, .0105), p(.08, .7, s + .005 + i * .025), "#4a525c", "metal", (0, 0, 10), mirror="z")
    k.add("Thumb", "capsule", p(.0105, .065, .0105), p(.105, .755, s - .005), "#4a525c", "metal", (0, 0, 40), mirror="z")
    k.group = "Legs"
    z = .095 * b
    k.add("Hip joint", "sphere", p(.06, .06, .06), p(0, .84, z), dark, "metal", mirror="z")
    k.add("Thigh", "cylinder", p(.075 * b, .32, .055 * b), p(0, .665, z), color, "paint", mirror="z")
    k.add("Knee", "cylinder", p(.055, .12, .055), p(0, .485, z), dark, "metal", (90, 0, 0), mirror="z")
    k.add("Knee cap", "box", p(.035, .1, .08), p(.055, .49, z), shade(color, 1.25), round=.015 * u, mirror="z")
    k.add("Shin", "cylinder", p(.055 * b, .33, .078 * b), p(0, .3, z), color, "paint", mirror="z")
    k.add("Shin light", "box", p(.012, .16, .014), p(.068 * b, .31, z), eyes, "emissive", mirror="z")
    k.add("Piston", "cylinder", p(.012, .24, .012), p(-.075 * b, .32, z), STEEL, "chrome", mirror="z")
    k.add("Ankle", "sphere", p(.045, .045, .045), p(0, .115, z), dark, "metal", mirror="z")
    k.add("Foot", "box", p(.27, .075, .12 * b), p(.045, .045, z), color, round=.03 * u, mirror="z")
    k.add("Sole", "box", p(.28, .02, .125 * b), p(.045, .01, z), "#14161a", "rubber", round=.006 * u, mirror="z")
    if pack:
        k.group = "Jetpack"
        k.add("Jetpack frame", "box", p(.08, .3, .24), p(-.16 * b, 1.25, 0), dark, "metal", round=.02 * u)
        k.add("Jet tank", "capsule", p(.062, .38, .062), p(-.2 * b, 1.24, .085), STEEL, "metal", mirror="z")
        k.add("Jet nozzle", "cylinder", p(.03, .07, .055), p(-.2 * b, 1.02, .085), dark, "metal", mirror="z")
        k.add("Jet flame", "cone", p(.04, .16, 0), p(-.2 * b, .91, .085), eyes, "emissive", (180, 0, 0), mirror="z")
    return k.done("Robot", ("Assemble the feet, shins and thighs", "Legs"), ("Mount the torso with its power core", "Torso"), ("Attach the arms and hands", "Arms"),
                  ("Connect the head and switch on the eyes", "Head"), *([("Strap on the jetpack", "Jetpack")] if pack else []))


def table(length, width, height, top, wood, color):
    k, t = Kit(), .04
    y = height - t
    k.group = "Top"
    if top == "round":
        k.rod("Table top", length / 2, t, (0, y + t / 2, 0), wood, "wood")
        k.group = "Base"
        k.spin("Pillar", smooth([[.05, 0], [.075, y * .12], [.045, y * .45], [.06, y * .85], [.13, y]], 2), (0, 0, 0), color, "wood")
        k.beam("Foot", (.03, .16, 0), (length * .33, .025, 0), .028, color, "wood", around=4)
        k.ball("Foot pad", (.045, .025, .045), (length * .33, .025, 0), DARK, "rubber", around=4)
        return k.done("Round table", ("Turn the pillar and fix the four feet", "Base"), ("Screw the round top onto the pillar", "Top"))
    planks = max(3, round(width / .16))
    for i in range(planks):
        k.box(f"Plank {i + 1}", length, t, width / planks - .003, (0, y + t / 2, -width / 2 + width / planks * (i + .5)), shade(wood, (.94, 1.06, 1.0)[i % 3]), "wood", round=.004)
    lx, lz = length / 2 - .09, width / 2 - .08
    k.group = "Frame"
    k.box("Long rail", length - .22, .08, .022, (0, y - .045, lz), color, "wood", round=.004, mirror="z")
    k.box("Short rail", .022, .08, width - .2, (lx, y - .045, 0), color, "wood", round=.004, mirror="x")
    k.group = "Legs"
    k.add("Leg", "cylinder", (.036, y, .022), (lx, y / 2, lz), color, "wood", mirror="xz")
    k.rod("Leg cap", .024, .015, (lx, .0075, lz), DARK, "rubber", mirror="xz")
    for x in (-1, 1):
        k.box(f"Bracket {'A' if x < 0 else 'B'}", .07, .07, .004, (x * (lx - .03), y - .05, lz - .02), STEEL, "metal", mirror="z")
    return k.done("Wooden table", ("Glue the planks into one top", "Top"), ("Build the frame of four rails", "Frame"), ("Bolt on the legs", "Legs"))


def chair(kind, height, color, wood):
    k = Kit()
    if kind == "office":
        k.group = "Base"
        k.beam("Star leg", (.03, .1, 0), (.3, .075, 0), .022, DARK, "plastic", shape="capsule", around=5)
        k.rod("Wheel fork", .012, .04, (.3, .06, 0), STEEL, "metal", around=5)
        k.rod("Wheel", .03, .022, (.3, .03, .016), "#14161a", "rubber", (90, 0, 0), around=5)
        k.rod("Wheel inner", .03, .022, (.3, .03, -.016), "#14161a", "rubber", (90, 0, 0), around=5)
        k.rod("Gas lift", .028, height - .18, (0, (height + .06) / 2, 0), DARK, "plastic")
        k.rod("Piston", .016, .14, (0, height - .1, 0), STEEL, "chrome")
        k.group = "Seat"
        k.box("Seat plate", .3, .03, .3, (0, height - .055, 0), DARK, "metal", round=.01)
        k.box("Seat cushion", .5, .1, .5, (.02, height, 0), color, "fabric", round=.045)
        k.box("Seat side", .44, .085, .07, (.02, height + .025, .235), shade(color, .6), "fabric", round=.03, mirror="z")
        k.box("Tilt lever", .02, .015, .2, (.05, height - .06, .24), STEEL, "metal")
        k.group = "Backrest"
        k.beam("Back support", (-.18, height - .05, 0), (-.29, height + .25, 0), .025, DARK, "metal")
        k.box("Backrest", .09, .66, .46, (-.29, height + .42, 0), color, "fabric", (0, 0, 9), round=.042)
        k.box("Backrest side", .1, .46, .07, (-.255, height + .36, .22), shade(color, .6), "fabric", (0, 0, 9), round=.03, mirror="z")
        k.box("Lumbar pillow", .07, .14, .3, (-.215, height + .2, 0), DARK, "fabric", (0, 0, 9), round=.03)
        k.box("Headrest", .08, .17, .28, (-.335, height + .83, 0), DARK, "fabric", (0, 0, 9), round=.035)
        k.group = "Armrests"
        k.box("Armrest post", .05, .24, .025, (-.03, height + .08, .3), DARK, "plastic", round=.01, mirror="z")
        k.box("Armrest pad", .25, .03, .08, (0, height + .21, .3), "#23272e", "rubber", round=.013, mirror="z")
        return k.done("Gaming chair", ("Fit the wheels into the star base", "Base"), ("Set the seat on the gas lift", "Seat"), ("Bolt on the backrest", "Backrest"), ("Screw on the armrests", "Armrests"))
    k.group = "Legs"
    k.beam("Front leg", (.21, 0, .21), (.19, height - .02, .19), .019, wood, "wood", mirror="z")
    k.beam("Back leg", (-.23, 0, .2), (-.19, height, .19), .019, wood, "wood", mirror="z")
    k.rod("Side bar", .011, .4, (0, height * .42, .2), wood, "wood", (0, 0, 90), mirror="z")
    k.rod("Cross bar", .011, .4, (0, height * .42, 0), wood, "wood", (90, 0, 0))
    k.group = "Seat"
    k.box("Seat", .45, .03, .44, (0, height, 0), wood, "wood", round=.012)
    k.box("Cushion", .41, .045, .4, (0, height + .032, 0), color, "fabric", round=.021)
    k.group = "Backrest"
    k.beam("Back post", (-.2, height, .18), (-.28, height + .48, .18), .016, wood, "wood", mirror="z")
    k.box("Top rail", .025, .09, .42, (-.283, height + .46, 0), wood, "wood", (0, 0, 9.5), round=.01)
    for i in range(5):
        z = -.12 + i * .06
        k.beam(f"Slat {i + 1}", (-.205, height, z), (-.276, height + .43, z), .008, wood, "wood")
    return k.done("Wooden chair", ("Join the legs with the bars", "Legs"), ("Fix the seat and its cushion", "Seat"), ("Build the backrest", "Backrest"))


def desk(width, monitors, color, wood, glow):
    k, y, d = Kit(), .74, .75  # the user sits at +x and looks towards -x
    k.group = "Desk"
    k.box("Desk top", d, .035, width, (0, y, 0), wood, "wood", round=.008)
    k.box("Desk edge light", .008, .012, width - .06, (-d / 2 - .002, y - .012, 0), glow, "emissive")
    k.box("Leg", .06, y - .04, .06, (0, y / 2, width / 2 - .12), DARK, "metal", round=.01, mirror="z")
    k.box("Leg foot", d * .85, .035, .07, (0, .018, width / 2 - .12), DARK, "metal", round=.01, mirror="z")
    k.box("Leg head", d * .75, .035, .06, (0, y - .035, width / 2 - .12), DARK, "metal", round=.01, mirror="z")
    k.box("Back bar", .03, .1, width - .3, (-.05, y - .12, 0), DARK, "metal")
    k.box("Mouse mat", .36, .004, min(.95, width - .35), (.16, y + .02, .02), "#1b1f26", "fabric", round=.002)
    k.box("Mouse mat glow", .366, .002, min(.95, width - .35) + .006, (.16, y + .019, .02), glow, "emissive")
    k.group = "Screens"
    sw = min(.62, (width - .1) / monitors)
    for i in range(monitors):
        off = (i - (monitors - 1) / 2)
        z, turn = off * sw * .985, 0 if monitors == 1 else -off * 20
        x = -.2 + abs(off) * sw * math.sin(math.radians(abs(turn))) * .75
        n = i + 1
        cx, cz = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        k.box(f"Monitor {n}", .03, sw * .58, sw * .97, (x, y + .36, z), DARK, "plastic", (0, turn, 0), round=.01)
        k.box(f"Picture {n}", .004, sw * .53, sw * .93, (x + .0155 * cx, y + .36, z - .0155 * cz), "#0d3a5c", "emissive", (0, turn, 0))
        for j, (h, w) in enumerate(((.12, .5), (.06, .7), (0, .35), (-.08, .6))):
            k.box(f"Window line {n}.{j + 1}", .004, .02, sw * w * .6, (x + .018 * cx, y + .36 + h * sw * 1.4, z - .018 * cz), glow if j % 2 else "#bfe9ff", "emissive", (0, turn, 0))
        k.rod(f"Stand {n}", .015, .22, (x - .035 * cx, y + .13, z + .035 * cz), STEEL, "metal")
        k.box(f"Stand foot {n}", .16, .012, .2, (x - .02, y + .024, z), DARK, "metal", round=.005)
    k.group = "Keyboard and mouse"
    k.box("Keyboard", .14, .018, .42, (.15, y + .032, .08), "#23272e", "plastic", round=.006)
    for r in range(4):
        k.box(f"Keys row {r + 1}", .022, .012, .024, (.105 + r * .03, y + .046, .08 - .185), ("#e9edf1", color)[r == 0], "plastic", round=.004, row=14, step=[0, 0, .0285])
    k.box("Keyboard glow", .144, .004, .424, (.15, y + .025, .08), glow, "emissive")
    k.add("Mouse", "sphere", (.055, .022, .032), (.17, y + .034, -.25), DARK, "plastic")
    k.box("Mouse wheel", .02, .008, .006, (.14, y + .055, -.25), glow, "emissive", round=.003)
    k.group = "Computer"
    pz = width / 2 - .33
    k.box("PC case", .42, .44, .2, (-.05, .26, pz), DARK, "metal", round=.01)
    k.box("PC foot", .05, .045, .18, (.1, .022, pz), DARK, "rubber", row=2, step=[-.3, 0, 0])
    k.box("PC front", .006, .4, .17, (.163, .26, pz), "#1b1f26", "plastic")
    for i in range(3):
        k.add(f"Fan ring {i + 1}", "torus", (.052, .005, 0), (.169, .13 + i * .13, pz), (glow, color, glow)[i], "emissive", (0, 90, 0))
        for j in range(5):
            a = j * 72
            k.box(f"Fan blade {i + 1}.{j + 1}", .004, .04, .016, (.168, .13 + i * .13 + .024 * math.cos(math.radians(a)), pz + .024 * math.sin(math.radians(a))), "#59626c", "plastic", (a, 0, 0))
    k.box("PC side glass", .38, .4, .004, (-.05, .26, pz - .102), "#13202c", "glass")
    k.box("Graphics card", .25, .05, .02, (-.03, .22, pz - .1), color, "metal")
    k.group = "Extras"
    k.rod("Mug", .035, .085, (.02, y + .06, width / 2 - .2), color, "plastic")
    k.add("Mug handle", "torus", (.024, .006, 0), (.02, y + .06, width / 2 - .155), color, "plastic", (0, 90, 0))
    k.box("Speaker", .1, .19, .1, (-.25, y + .112, -width / 2 + .1), DARK, "plastic", round=.01)
    k.rod("Speaker cone", .034, .01, (-.198, y + .09, -width / 2 + .1), "#59626c", "metal", (0, 0, 90))
    k.rod("Tweeter", .016, .01, (-.198, y + .16, -width / 2 + .1), "#59626c", "metal", (0, 0, 90))
    k.group = "Lamp"
    lz = -width / 2 + .26
    k.rod("Lamp base", .06, .018, (-.27, y + .026, lz), color)
    k.beam("Lamp lower arm", (-.27, y + .03, lz), (-.33, y + .33, lz), .008, STEEL, "chrome")
    k.beam("Lamp upper arm", (-.33, y + .33, lz), (-.12, y + .5, lz), .008, STEEL, "chrome")
    k.ball("Lamp joint", .014, (-.33, y + .33, lz), color)
    k.spin("Lamp shade", [[.075, -.07], [.045, .0], [.018, .035], [.004, .036]], (-.1, y + .5, lz), color, rot=(0, 0, 22))
    k.ball("Lamp bulb", .03, (-.085, y + .46, lz), "#fff1c4", "emissive")
    return k.done("Gaming desk", ("Bolt the legs to the desk top", "Desk"), (f"Set up the {monitors} screen{'s' if monitors > 1 else ''}", "Screens"), ("Place the computer under the desk", "Computer"),
                  ("Connect the keyboard and mouse", "Keyboard and mouse"), ("Add the lamp, speaker and mug", "Lamp", "Extras"))


def sword(length, style, color, gem, glow):
    k = Kit()  # stands on its tip in a stone, so it can be seen from all sides
    grip_h, base = length * .17, length * .09
    blade_l, w = length - grip_h - length * .05, length * (.03 if style == "katana" else .042)
    y0 = base + blade_l
    k.group = "Blade"
    edge = "#dfe6ec" if not glow else color
    if style == "katana":
        def bend(t):
            return -length * .07 * t * t
        ts = [i / 12 for i in range(13)]
        back = [[bend(t) - w * .5, -blade_l * t] for t in ts]
        front = [[bend(t) + w * .5, -blade_l * t] for t in ts[:-1]] + [[bend(1) - w * .45, -blade_l * 1.01]]
        k.plate("Blade", back + front[::-1], length * .008, (0, y0, 0), STEEL, "chrome", round=length * .0025)
        k.plate("Cutting edge", [[bend(t) + w * .3, -blade_l * t] for t in ts[:-1]] + [[bend(t) + w * .53, -blade_l * t] for t in ts[:-1]][::-1], length * .004, (0, y0, 0), edge, "emissive" if glow else "chrome", round=0)
    else:
        tip = blade_l * .9
        k.plate("Blade", [[-w * .5, 0], [w * .5, 0], [w * .42, -tip], [0, -blade_l], [-w * .42, -tip]], length * .009, (0, y0, 0), STEEL, "chrome", round=length * .0035)
        k.box("Blood groove", w * .22, blade_l * .72, length * .0165, (0, y0 - blade_l * .38, 0), color if glow else "#7d868f", "emissive" if glow else "metal", round=length * .003)
        k.plate("Edge", [[w * .44, 0], [w * .54, 0], [w * .46, -tip], [0, -blade_l * 1.01], [w * .36, -tip]], length * .004, (0, y0, 0), edge, "emissive" if glow else "chrome", round=0, mirror="x")
    k.group = "Guard"
    if style == "katana":
        k.rod("Guard", length * .042, length * .009, (0, y0 + length * .004, 0), "#2a2e33", "metal")
        k.add("Guard rim", "torus", (length * .042, length * .004, 0), (0, y0 + length * .004, 0), "#d4a017", "gold", (90, 0, 0))
    else:
        half = smooth([[0, -length * .016], [length * .06, -length * .012], [length * .115, -length * .034], [length * .125, -length * .02], [length * .07, length * .012], [0, length * .02]], 2)
        k.plate("Cross guard", half + [[-x, y] for x, y in reversed(half)][1:-1], length * .028, (0, y0 + length * .005, 0), "#d4a017", "gold", round=length * .005)
        k.ball("Guard ball", length * .013, (length * .122, y0 - length * .022, 0), "#d4a017", "gold", mirror="x")
        k.ball("Guard gem", (length * .013, length * .013, length * .018), (0, y0 + length * .006, 0), gem, "emissive")
    k.group = "Grip"
    gy = y0 + length * .02
    k.rod("Grip", length * .0125, grip_h, (0, gy + grip_h / 2, 0), shade(color, .45), "fabric", r2=length * .0145)
    for i in range(8):
        k.add(f"Grip wrap {i + 1}", "torus", (length * .0138, length * .0028, 0), (0, gy + grip_h * (i + .6) / 8.2, 0), color, "fabric", (90 + (14 if i % 2 else -14), 0, 0))
    k.group = "Pommel"
    py = gy + grip_h + length * .012
    k.ball("Pommel", length * .021, (0, py, 0), "#d4a017", "gold")
    k.add("Pommel ring", "torus", (length * .0175, length * .0035, 0), (0, py - length * .013, 0), DARK, "metal", (90, 0, 0))
    k.ball("Pommel gem", length * .0135, (0, py, length * .012), gem, "emissive", mirror="z")
    k.group = "Stone"
    bx = -length * .07 if style == "katana" else 0
    k.ball("Stone", (length * .16, length * .1, length * .13), (bx, 0, 0), "#7c838a", "stone")
    k.ball("Small stone", (length * .08, length * .055, length * .07), (bx + length * .15, -.01, length * .06), "#6a7178", "stone")
    k.ball("Moss", (length * .07, length * .012, length * .05), (bx - length * .07, length * .085, length * .02), "#4c8f3c", "grass")
    return k.done("Katana" if style == "katana" else "Knight's sword", ("Forge and sharpen the blade", "Blade"), ("Slide on the guard", "Guard"), ("Wrap the grip", "Grip"),
                  ("Rivet the pommel with its gem", "Pommel"), ("Set the sword into the stone", "Stone"))


# ================================================================ the list

_LONG, _SHORT, _BIG, _SMALL = "longer|dlhš\\w*", "shorter|kratš\\w*", "bigger|larger|taller|väčš\\w*|vyšš\\w*", "smaller|lower|menš\\w*|nižš\\w*"

TEMPLATES = {
    "car": {"label": "Car", "build": car, "words": r"(race|racing|sports?)?\s?cars?|supercar|automobile|vehicle|sedan|suv|aut[oáa]|autíčko|auticko|športiak|sportiak",
            "params": {"color": col("Paint", "#d3202b"), "style": pick("Style", "sports", "sedan", "suv", sports="race|racing|supercar|šport\\w*", sedan="family|limousine", suv="jeep|off-?road\\w*|teren\\w*|terén\\w*"),
                       "length": num("Length", 4.5, 3.6, 5.6, .05, "", _LONG, _SHORT), "rims": col("Rims", "#c3cad1", "rim|wheels?|kolesá"),
                       "spoiler": yes_no("Spoiler", False, "wing|krídlo"), "stripes": yes_no("Racing stripes", False, "stripes?|pruhy")}},
    "house": {"label": "House", "build": house, "words": r"houses?|home|villa|cottage|bungalow|garage|dom|domček|domcek|vila|chata",
              "params": {"floors": num("Floors", 2, 1, 4, 1, "floors?|stor(?:e?y|ies|eys)|posch\\w*"), "width": num("Width", 9, 6, 16, .5, "", "wider|bigger|larger|širš\\w*|väčš\\w*", "narrower|smaller|užš\\w*|menš\\w*"),
                         "depth": num("Depth", 7, 5, 12, .5, "", "deeper|bigger|larger|väčš\\w*", "smaller|menš\\w*"), "roof": pick("Roof type", "gable", "flat", flat="modern|moder\\w*|ploch\\w*"),
                         "walls": col("Walls", "#ece5d8", "wall|steny"), "roof_color": col("Roof colour", "#9c3f2e", "roof|strech\\w*"),
                         "garage": yes_no("Garage", True, "garáž|garaz"), "chimney": yes_no("Chimney", True, "komín|komin"), "garden": yes_no("Garden", True, "trees?|záhrad\\w*|zahrad\\w*")}},
    "robot": {"label": "Robot", "build": robot, "words": r"robots?|androids?|mech|robota",
              "params": {"color": col("Armour", "#2f6fb8", "armor|body"), "eyes": col("Lights", "#39d8ff", "eyes?|glow|core|oči|oci"), "height": num("Height", 1.8, .3, 6, .1, "tall|high|vysok\\w*", _BIG, _SMALL),
                         "build": pick("Build", "normal", "slim", "heavy", heavy="strong|big|war|battle|silný", slim="thin"), "pack": yes_no("Jetpack", False, "jet pack|backpack")}},
    "drone": {"label": "Drone", "build": drone, "words": r"(racing\s)?drones?|quadcopters?|hexacopters?|octocopters?|dron|drona",
              "params": {"color": col("Colour", "#f07a1a"), "arms": num("Arms", 4, 3, 8, 1, "arms?|rotors?|propellers?|motors?|ramen\\w*|vrtu\\w*"), "size": num("Size", .42, .2, 1.4, .02, "", _BIG, _SMALL),
                         "camera": yes_no("Camera", True, "kamer\\w*"), "guards": yes_no("Propeller guards", False, "guards?|kryt\\w*"), "lights": yes_no("Lights", True, "leds?|svet\\w*")}},
    "rocket": {"label": "Rocket", "build": rocket, "words": r"(space\s)?rockets?|raket[au]",
               "params": {"color": col("Colour", "#d3202b"), "height": num("Height", 20, 1, 100, 1, "tall|high|vysok\\w*", _BIG, _SMALL), "fins": num("Fins", 4, 3, 6, 1, "fins?|kriel\\w*"),
                          "boosters": num("Boosters", 0, 0, 4, 1, "boosters?"), "flame": yes_no("Flame", False, "fire|flying|launching|plameň|oheň"), "pad": yes_no("Launch pad", False, "tower|launchpad|ramp\\w*")}},
    "airplane": {"label": "Airplane", "build": airplane, "words": r"(air)?planes?|aeroplanes?|airliners?|jet|aircraft|lietadl[oa]|letadlo",
                 "params": {"color": col("Colour", "#1f5fd6"), "length": num("Length", 38, 8, 75, 1, "", _LONG + "|" + _BIG, _SHORT + "|" + _SMALL), "span": num("Wingspan", 36, 8, 80, 1, "wingspan|span"),
                            "engines": num("Engines", 2, 2, 4, 2, "engines?|motor\\w*"), "gear": yes_no("Landing gear", True, "wheels?|kolesá")}},
    "spaceship": {"label": "Spaceship", "build": spaceship, "words": r"space\s?ships?|star\s?ships?|(space|star)\s?fighters?|ufo|vesmírn\w* lo[dď]|vesmirn\w* lod",
                  "params": {"color": col("Colour", "#d3202b"), "glow": col("Engine glow", "#39d8ff", "glow|engines?|lights?"), "length": num("Length", 12, 3, 60, .5, "", _LONG + "|" + _BIG, _SHORT + "|" + _SMALL),
                             "wings": num("Wings", 4, 2, 4, 2, "wings?|krídl\\w*"), "guns": yes_no("Cannons", True, "guns?|lasers?|weapons?|zbran\\w*")}},
    "boat": {"label": "Boat", "build": boat, "words": r"(speed|motor|sail(ing)?)?\s?boats?|ships?|yachts?|lo[dď]|loďka|lodka|čln|cln|plachetnica",
             "params": {"color": col("Hull", "#1f5fd6"), "length": num("Length", 9, 3, 40, .5, "", _LONG + "|" + _BIG, _SHORT + "|" + _SMALL), "sail": yes_no("Sails", False, "sail\\w*|plach\\w*"), "cabin": yes_no("Cabin", True, "kajut\\w*")}},
    "castle": {"label": "Castle", "build": castle, "words": r"castles?|fortress|fort|hrad|zámok|zamok",
               "params": {"color": col("Stone", "#a39e93", "walls?"), "roof_color": col("Roofs", "#35548f", "roofs?|strech\\w*"), "towers": num("Towers", 4, 3, 8, 1, "towers?|vež\\w*"),
                          "size": num("Size", 40, 15, 100, 5, "", _BIG, _SMALL), "moat": yes_no("Moat", True, "water|vod\\w*"), "flags": yes_no("Flags", True, "vlajk\\w*")}},
    "sword": {"label": "Sword", "build": sword, "words": r"swords?|katanas?|blade|meč|mec|meca",
              "params": {"color": col("Colour", "#1f5fd6"), "style": pick("Style", "knight", "katana", katana="samurai|japanese|ninja"), "length": num("Length", 1.1, .4, 3, .05, "", _LONG + "|" + _BIG, _SHORT + "|" + _SMALL),
                         "gem": col("Gems", "#ff3355", "gem|jewel|drahokam\\w*"), "glow": yes_no("Glowing blade", False, "glow\\w*|magic\\w*|laser|energy|svieti\\w*")}},
    "desk": {"label": "Gaming desk", "build": desk, "words": r"(gaming\s|office\s|computer\s)?desks?|(gaming\s|pc\s)?set-?up|battlestation|písací stôl|herný stôl",
             "params": {"color": col("Colour", "#d3202b"), "glow": col("RGB light", "#39d8ff", "rgb|glow|lights?|led"), "monitors": num("Screens", 2, 1, 3, 1, "screens?|monitors?|obrazov\\w*"),
                        "width": num("Width", 1.6, 1.1, 2.4, .05, "", "wider|bigger|larger|širš\\w*|väčš\\w*", "narrower|smaller|užš\\w*|menš\\w*"), "wood": col("Desk top", "#7a5230", "top|wood|doska")}},
    "table": {"label": "Table", "build": table, "words": r"(dining\s|coffee\s|wooden\s)?tables?|stôl|stol|stolík|stolik",
              "params": {"wood": col("Table top", "#a9713d", "top|wood|doska"), "color": col("Legs", "#5f3d22", "legs?|frame|noh\\w*"), "top": pick("Shape", "rectangular", "round", round="circular|okrúhl\\w*|gul[aá]t\\w*"),
                         "length": num("Length", 1.6, .5, 3.5, .05, "", _LONG + "|" + _BIG, _SHORT + "|" + _SMALL), "width": num("Width", .85, .4, 1.6, .05, "", "wider|širš\\w*", "narrower|užš\\w*"),
                         "height": num("Height", .75, .3, 1.2, .01, "", "taller|higher|vyšš\\w*", "lower|nižš\\w*")}},
    "chair": {"label": "Chair", "build": chair, "words": r"(gaming\s|office\s|wooden\s)?chairs?|stool|stoličk[au]|stolick[au]|kreslo",
              "params": {"color": col("Cushion", "#d3202b", "seat|cushion|sedadlo"), "kind": pick("Kind", "wooden", "office", office="gaming|computer|kancel\\w*|hern\\w*", wooden="wood|dreven\\w*|kitchen|dining"), "wood": col("Wood", "#8a5a33", "legs?|noh\\w*"),
                         "height": num("Seat height", .46, .3, .8, .01, "", "taller|higher|vyšš\\w*", "lower|nižš\\w*")}},
}
