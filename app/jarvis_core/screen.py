"""Seeing the screen: a whole monitor, or one window even when others cover it, once or as a live view.
Pictures only go to the HUD and to the AI on this PC. Nothing is saved or sent anywhere."""
import base64
import ctypes
import io
import logging
import threading
import time
from ctypes import wintypes

log = logging.getLogger("jarvis.screen")

user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")  # own copies, so the types set here stay here
for _lib, _name, _result, _args in (
        (user32, "GetWindowDC", wintypes.HDC, [wintypes.HWND]), (user32, "ReleaseDC", ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
        (user32, "PrintWindow", wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
        (user32, "SetWindowDisplayAffinity", wintypes.BOOL, [wintypes.HWND, wintypes.DWORD]),
        (gdi32, "CreateCompatibleDC", wintypes.HDC, [wintypes.HDC]), (gdi32, "DeleteDC", wintypes.BOOL, [wintypes.HDC]),
        (gdi32, "CreateCompatibleBitmap", wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
        (gdi32, "SelectObject", wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]), (gdi32, "DeleteObject", wintypes.BOOL, [wintypes.HGDIOBJ]),
        (gdi32, "GetDIBits", ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT])):
    getattr(_lib, _name).restype, getattr(_lib, _name).argtypes = _result, _args


def invisible(hwnd, on: bool) -> bool:
    """Leave a window of ours out of every screen capture while it stays visible to the user."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11 if on else 0))  # WDA_EXCLUDEFROMCAPTURE


def monitors() -> list[dict]:
    """[0] = all monitors together, [1..n] = each monitor."""
    import mss
    with mss.MSS() if hasattr(mss, "MSS") else mss.mss() as sct:
        return [dict(m) for m in sct.monitors]


def grab_area(area: dict):
    import mss
    from PIL import Image
    with mss.MSS() if hasattr(mss, "MSS") else mss.mss() as sct:
        shot = sct.grab({k: area[k] for k in ("left", "top", "width", "height")})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def grab_window(hwnd):
    """A picture of one window, also when it is covered. None if the window gives no picture (minimised, protected)."""
    from PIL import Image
    if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 2 or height < 2:
        return None
    window_dc = user32.GetWindowDC(hwnd)
    dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    old = gdi32.SelectObject(dc, bitmap)
    try:
        ok = user32.PrintWindow(hwnd, dc, 2)  # PW_RENDERFULLCONTENT: also browsers and games
        gdi32.SelectObject(dc, old)
        header = (ctypes.c_uint32 * 10)(40, width, ctypes.c_uint32(-height).value, 1 | 32 << 16)  # 32 bit, top row first
        pixels = ctypes.create_string_buffer(width * height * 4)
        ok = ok and gdi32.GetDIBits(dc, bitmap, 0, height, pixels, header, 0)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(hwnd, window_dc)
    if not ok:
        return None
    image = Image.frombuffer("RGB", (width, height), pixels, "raw", "BGRX", 0, 1).copy()
    return image if image.resize((64, 64)).convert("L").getextrema()[1] > 8 else None  # all black = it refused


def jpeg(image, max_side=1280, quality=82) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


class ScreenFeed:
    """The live screen share: shows a monitor or window in the HUD, and is what Jarvis looks at while it runs."""

    def __init__(self, on_frame, before=None, after=None):
        self.on_frame = on_frame  # ({"img", "name"} or {"ended": reason})
        self.before, self.after = before, after
        self.target = None  # (name, () -> image or None)
        self._run_id = 0

    @property
    def name(self) -> str:
        return self.target[0] if self.target else ""

    def start(self, name, grab):
        first = self.target is None
        self.target = (name, grab)
        self._run_id += 1
        if first and self.before:
            self.before()
        threading.Thread(target=self._run, args=(self._run_id, name, grab), name="screen share", daemon=True).start()

    def stop(self, reason=""):
        if self.target is None:
            return False
        self.target = None
        self._run_id += 1
        if self.after:
            self.after()
        if self.on_frame:
            self.on_frame({"ended": reason})
        return True

    def _run(self, run_id, name, grab):
        missing, last = 0, None
        while self._run_id == run_id:
            started = time.time()
            try:
                image = grab()
            except Exception:  # noqa: BLE001 - e.g. the lock screen refuses pictures
                log.debug("no picture", exc_info=True)
                image = None
            if self._run_id != run_id:
                return
            missing = 0 if image else missing + 1
            if missing > 40:  # about 20 seconds: closed or minimised for good
                self.stop(f"{name} isn't visible any more, so I stopped looking.")
                return
            if image and self.on_frame:
                data = jpeg(image, 720, 70)
                if data != last:  # nothing moved: nothing to send
                    last = data
                    self.on_frame({"img": base64.b64encode(data).decode(), "name": name})
            time.sleep(max(0.15, 0.5 - (time.time() - started)))
