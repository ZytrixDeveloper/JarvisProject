"""Generates the EXE icon and the installer artwork. Run: python assets/make_assets.py

installer art (assets/setup/, not in git): back.png = window background, side.png = title on the left,
small.png = corner logo, reactor_00..29.png = the spinning arc reactor, chime.wav = finished sound."""
import math
import random
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jarvis_core.icon import reactor_icon  # noqa: E402

HERE = Path(__file__).resolve().parent
SETUP = HERE / "setup"
FRAMES = 30  # one seamless turn of the reactor animation
BG = (3, 8, 14)
CYAN = (41, 211, 255)


def font(size):
    for name in ("bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def glow(size, draw, blur):
    """A blurred layer: draw(ImageDraw) paints it."""
    layer = Image.new("RGBA", size, CYAN + (0,))
    draw(ImageDraw.Draw(layer))
    return layer.filter(ImageFilter.GaussianBlur(blur))


def reactor(t, size):
    """The arc reactor at time t (0..1). Every ring turns by a whole number of its own segments per loop,
    so the last frame runs into the first one without a jump."""
    s = size * 2
    c, beat = s / 2, 0.5 + 0.5 * math.sin(t * 2 * math.pi)
    img = Image.new("RGBA", (s, s), CYAN + (0,))

    def ring(d, r, width, segments, fill, turn, colour):
        for i in range(segments):
            start = (i + turn * t) * 360 / segments
            d.arc((c - r * s, c - r * s, c + r * s, c + r * s), start, start + 360 / segments * fill, fill=colour, width=int(width * s))

    def rings(d, a):
        ring(d, .455, .010, 3, .62, 1, CYAN + (a,))
        ring(d, .415, .005, 5, .75, -2, (139, 233, 255, a))
        ring(d, .375, .014, 4, .5, 1, CYAN + (a,))

    img.alpha_composite(glow((s, s), lambda d: d.ellipse([c - s * .3, c - s * .3, c + s * .3, c + s * .3], fill=CYAN + (int(70 + 50 * beat),)), s * .055))
    img.alpha_composite(glow((s, s), lambda d: rings(d, 255), s * .012))
    d = ImageDraw.Draw(img)
    for i in range(72):  # tick marks
        a = math.radians((i + 6 * t) * 5)
        r1, r2 = .492 * s, (.47 if i % 6 else .458) * s
        d.line([(c + r1 * math.cos(a), c + r1 * math.sin(a)), (c + r2 * math.cos(a), c + r2 * math.sin(a))],
               fill=CYAN + (255 if i % 6 == 0 else 110,), width=max(2, s // 300))
    rings(d, 255)
    d.ellipse([c - s * .325, c - s * .325, c + s * .325, c + s * .325], fill=(4, 18, 30, 215), outline=CYAN + (150,), width=max(2, s // 220))
    ring(d, .295, .085, 10, .68, -1, (28, 128, 165, 255))
    ring(d, .283, .060, 10, .60, -1, (125, 226, 255, 255))
    d.ellipse([c - s * .175, c - s * .175, c + s * .175, c + s * .175], outline=CYAN + (255,), width=max(2, s // 130))
    img.alpha_composite(glow((s, s), lambda d2: d2.ellipse([c - s * .14, c - s * .14, c + s * .14, c + s * .14], fill=(150, 238, 255, int(190 + 65 * beat))), s * .022))
    k = .085 + .012 * beat
    img.alpha_composite(glow((s, s), lambda d2: d2.ellipse([c - s * k, c - s * k, c + s * k, c + s * k], fill=(255, 255, 255, 255)), s * .008))
    return img.resize((size, size), Image.LANCZOS)


def background():
    """The whole setup window (497:360): dark glass with a hologram floor, circuits and light."""
    w, h = 1491, 1080
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.zeros((h, w, 3), np.float32)
    base[:] = BG
    for cx, cy, r, colour, power in ((.16, .42, .55, (0, 120, 175), .62), (1.0, 1.05, .6, (0, 95, 160), .55), (.75, -.1, .45, (30, 60, 130), .35)):
        dist = np.sqrt(((x - cx * w) / w) ** 2 + ((y - cy * h) / w) ** 2) / r
        base += np.clip(1 - dist, 0, 1)[..., None] ** 2 * np.array(colour, np.float32) * power
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(4)

    def floor(d):  # perspective grid running to the horizon
        horizon = h * .80
        for i in range(-26, 27):
            d.line([(w / 2 + i * 34, horizon), (w / 2 + i * 260, h)], fill=CYAN + (46,), width=2)
        for i in range(12):
            yy = horizon + (h - horizon) * (i / 11) ** 2.1
            d.line([(0, yy), (w, yy)], fill=CYAN + (22 + i * 4,), width=2)

    layer = Image.new("RGBA", (w, h), CYAN + (0,))
    d = ImageDraw.Draw(layer)
    floor(d)
    for _ in range(16):  # circuit traces along the right edge
        px, py = w - rnd.randint(0, 120), rnd.randint(40, int(h * .75))
        for _ in range(3):
            nx, ny = px - rnd.randint(20, 90), py + rnd.choice((-1, 0, 1)) * rnd.randint(14, 46)
            d.line([(px, py), (nx, ny)], fill=CYAN + (30,), width=2)
            px, py = nx, ny
        d.ellipse([px - 4, py - 4, px + 4, py + 4], outline=CYAN + (85,), width=2)
    for _ in range(90):  # floating dust
        px, py, r = rnd.randint(0, w), rnd.randint(0, h), rnd.choice((1, 1, 2))
        d.ellipse([px - r, py - r, px + r, py + r], fill=(160, 235, 255, rnd.randint(25, 110)))
    img.alpha_composite(layer)
    img.convert("RGB").save(SETUP / "back.png", optimize=True)


def side_panel():
    """Welcome and finished page, left side (164:314). The reactor animation goes into the empty upper part."""
    w, h = 656, 1256
    img = Image.new("RGBA", (w, h), CYAN + (0,))
    title, f = "J.A.R.V.I.S.", font(92)
    d = ImageDraw.Draw(img)
    tx, ty = (w - d.textlength(title, font=f)) / 2, 780
    img.alpha_composite(glow((w, h), lambda g: g.text((tx, ty), title, font=f, fill=CYAN + (255,)), 14))
    d = ImageDraw.Draw(img)
    d.text((tx, ty), title, font=f, fill=(190, 243, 255, 255))
    sub, f2 = "PERSONAL AI ASSISTANT", font(32)
    d.text(((w - d.textlength(sub, font=f2)) / 2, 905), sub, font=f2, fill=(125, 190, 214, 255))
    for x0, x1 in ((90, 270), (386, 566)):
        d.line([(x0, 985), (x1, 985)], fill=CYAN + (150,), width=3)
    d.polygon([(w / 2 - 16, 985), (w / 2, 971), (w / 2 + 16, 985), (w / 2, 999)], outline=CYAN + (255,), width=3)
    img.save(SETUP / "side.png")


def chime():
    """A short, quiet power-up sound for the last page."""
    rate, t = 44100, np.linspace(0, 1.9, int(44100 * 1.9), endpoint=False)
    out = np.zeros_like(t)
    for start, freq in ((0, 392.0), (.12, 587.33), (.24, 783.99), (.38, 1174.66)):
        k = np.clip(t - start, 0, None)
        out += np.sin(2 * np.pi * freq * k) * np.exp(-3.2 * k) * (1 - np.exp(-60 * k)) * (t >= start)
    hum = np.sin(2 * np.pi * (70 * t + 45 * t ** 2)) * np.exp(-2.4 * t) * .6
    out = (out + hum) * np.minimum(1, (1.9 - t) * 6)
    with wave.open(str(SETUP / "chime.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((out / np.abs(out).max() * .28 * 32767).astype("<i2").tobytes())


def version_info():
    """Windows version resource for Jarvis.exe (publisher, product, version). Unsigned EXEs without
    this metadata look more suspicious to antivirus heuristics."""
    from jarvis_core.config import APP_VERSION
    nums = tuple(int(n) for n in APP_VERSION.split("."))[:3] + (0,)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'ZytrixDeveloper'),
      StringStruct('FileDescription', 'J.A.R.V.I.S. personal AI assistant'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', 'Jarvis'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 ZytrixDeveloper. MIT License.'),
      StringStruct('OriginalFilename', 'Jarvis.exe'),
      StringStruct('ProductName', 'J.A.R.V.I.S.'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    (HERE / "version_info.txt").write_text(text, "utf-8")


if __name__ == "__main__":
    version_info()
    reactor_icon(256).save(HERE / "jarvis.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    reactor_icon(512).save(HERE / "jarvis.png")
    SETUP.mkdir(exist_ok=True)
    background()
    side_panel()
    reactor(0, 220).save(SETUP / "small.png")
    for i in range(FRAMES):
        reactor(i / FRAMES, 340).save(SETUP / f"reactor_{i:02d}.png")
    chime()
    print("assets written to", HERE)
