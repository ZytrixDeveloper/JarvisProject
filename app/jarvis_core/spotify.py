"""Playing things in the Spotify desktop app.

A Spotify link only opens a page, it doesn't start the music. So Jarvis opens the right page (a search, or
"Liked Songs") and presses that page's own Play button through Windows' accessibility interface, the one screen
readers use. That needs no Spotify login or Premium, doesn't move the mouse, and works in every language because
buttons are recognised by where they are and what kind they are, not by their text.
Your own playlists are found in the library list on the left.
"""
import difflib
import logging
import os
import re
import time
import unicodedata
import urllib.parse

log = logging.getLogger("jarvis.spotify")

BUTTON, GROUP = 50000, 50026
BAR_HEIGHT = 95  # the strip with the player at the bottom of the window (at 100 % display scaling)
LIKED = re.compile(r"\b(liked|favou?rites?|saved)( (songs?|tracks?|music))?\b|oblubene|oblibene|lieblingssongs", re.I)


class SpotifyError(Exception):
    """Something the user should hear in plain words."""


def plain(text: str) -> str:
    """Lower case, without accents and punctuation, so names can be compared."""
    text = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"[\W_]+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def pick(query: str, names: list[str]):
    """Index of the library entry the user means, or None. Strict, because otherwise a search is better."""
    q = re.sub(r"\b(my|the|playlists?|spotify|on|from|play|songs?|music)\b", " ", plain(query))
    q = " ".join(q.split())
    low = [plain(n) for n in names]
    if not q:
        return None
    if q in low:
        return low.index(q)
    hits = [i for i, n in enumerate(low) if len(q) > 2 and re.search(rf"\b{re.escape(q)}\b", n)]
    if hits:
        return min(hits, key=lambda i: len(low[i]))
    close = difflib.get_close_matches(q, low, n=1, cutoff=0.82)
    return low.index(close[0]) if close else None


def library(items) -> list[tuple[str, object]]:
    """[(title, play button)] from the list on the left. items = [(type, name, class, rect, element)].
    Each entry is a wide button "Title Playlist • owner" followed by its small button "Play Title"."""
    out = []
    buttons = [i for i in items if i[0] == BUTTON]
    for row, play in zip(buttons, buttons[1:]):
        (left, top, right, bottom), (l2, t2, r2, b2) = row[3], play[3]
        if not ("list-row" in row[2] and l2 >= left and r2 <= right and t2 >= top and b2 <= bottom):
            continue
        words = play[1].split(" ")
        title = next((" ".join(words[i:]) for i in range(1, len(words)) if row[1].startswith(" ".join(words[i:]))), "")
        if title:
            out.append((title, play[4]))
    return out


def page_button(items, window):
    """The page's big Play button: the first main button that isn't in the player at the bottom."""
    floor = window[3] - BAR_HEIGHT
    return next((i for i in items if i[0] == BUTTON and "button-primary" in i[2] and i[3][3] <= floor), None)


class Spotify:
    def __init__(self, windows, ctx):
        self.windows = windows  # () -> [(hwnd, title, process name)]
        self.ctx = ctx

    @property
    def media(self):  # live.MediaWatcher, which the app creates later than the tools
        return self.ctx.media

    # ------------------------------------------------------------ the window

    def _hwnd(self):
        return next((h for h, _, proc in self.windows() if proc == "spotify"), None)

    def _items(self, hwnd):
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        self._u = U
        ui = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        want = ui.CreateOrCondition(ui.CreatePropertyCondition(U.UIA_ControlTypePropertyId, BUTTON),
                                    ui.CreatePropertyCondition(U.UIA_ControlTypePropertyId, GROUP))
        out, r = [], None
        try:
            root = ui.ElementFromHandle(hwnd)
            r = root.CurrentBoundingRectangle
            found = root.FindAll(U.TreeScope_Descendants, want)
            for n in range(found.Length):
                e = found.GetElement(n)
                b = e.CurrentBoundingRectangle
                out.append((e.CurrentControlType, e.CurrentName or "", e.CurrentClassName or "", (b.left, b.top, b.right, b.bottom), e))
        except (comtypes.COMError, ValueError):  # the page changed while it was being read: look again
            return [], (0, 0, 0, 0)
        return out, (r.left, r.top, r.right, r.bottom)

    def _press(self, element):
        element.GetCurrentPattern(self._u.UIA_InvokePatternId).QueryInterface(self._u.IUIAutomationInvokePattern).Invoke()

    def _wait(self, find, seconds):
        """Read the window until find(items, window) gives something."""
        end = time.time() + seconds
        while True:
            hwnd = self._hwnd()
            if hwnd:
                hit = find(*self._items(hwnd))
                if hit:
                    return hit
            if time.time() > end:
                return None
            time.sleep(0.3)

    def _open(self, uri="spotify:"):
        try:
            os.startfile(uri)
        except PermissionError:
            raise
        except OSError:
            raise SpotifyError("Spotify isn't installed on this PC. YouTube works too: use play_youtube.") from None

    # ------------------------------------------------------------ playing

    def play(self, query: str = "") -> str:
        query = query.strip()
        if plain(query) in ("", "spotify", "music", "something", "playlist", "my playlist", "a playlist", "songs"):
            return self._resume()
        if not self._hwnd():
            self._open()
            if not self._wait(lambda items, w: len(items) > 20, 45):
                raise SpotifyError("Spotify is taking too long to start. Ask me again in a moment.")
        for last_try in (False, True):
            try:
                return self._find_and_press(query)
            except (OSError, ValueError) as e:  # COM errors: the button was redrawn just before it was pressed
                if last_try or isinstance(e, PermissionError):
                    raise
                log.info("the page changed, trying again: %s", e)
                time.sleep(0.5)

    def _find_and_press(self, query) -> str:
        before = self._song()
        if LIKED.search(plain(query)):
            name = "Liked Songs"
            button, _ = self._page("spotify:collection:tracks", lambda title: title.lower().startswith("spotify"))
        else:
            entries = self._wait(lambda items, w: library(items), 3) or []
            i = pick(query, [title for title, _ in entries])
            if i is not None:
                name, button = entries[i]
            else:
                name, words = query, plain(query).split()
                button, top = self._page("spotify:search:" + urllib.parse.quote(query),
                                         lambda title: all(w in plain(title).split() for w in words))
                name = top or name
        if button is None:
            raise SpotifyError(f"Spotify is open, but I couldn't find anything to play for '{query}'.")
        self._press(button)
        return self._result(name, before)

    def _page(self, uri, is_it):
        """Open a page. Gives (its Play button, name of the top result) once it is really there, not the old page."""
        def ready(items, window):
            page = any(kind == GROUP and r[2] - r[0] > 300 and "spotify" in name.lower() and is_it(name) for kind, name, _, r, _ in items)
            hit = page and page_button(items, window)
            if not hit:
                return None
            above = items[:items.index(hit)]  # the group around the button is called like the song, artist or playlist
            top = next((name for kind, name, _, r, _ in reversed(above) if kind == GROUP and name and "spotify" not in name.lower()
                        and r[0] <= hit[3][0] and r[1] <= hit[3][1] and r[3] >= hit[3][3]), "")
            return hit[4], top
        for seconds in (4, 7):  # while it is busy, Spotify sometimes ignores a link: send it once more
            self._open(uri)
            hit = self._wait(ready, seconds)
            if hit:
                return hit
        return None, ""

    def _resume(self) -> str:
        song = self._song()
        if song and song["playing"]:
            return f"Spotify is already playing '{song['title']}' by {song['artist']}."
        if song and self.media.control("play", "spotify"):
            return self._result("", song)
        self._open()  # not running: start it, then press the play button in the bar at the bottom
        bar = self._wait(lambda items, w: next((i[4] for i in items if i[0] == BUTTON and "button-primary" in i[2]
                                                and i[3][1] > w[3] - BAR_HEIGHT), None), 45)
        if bar is None:
            raise SpotifyError("I opened Spotify, but there is no song to continue. Tell me what to play.")
        time.sleep(1)
        self._press(bar)
        return self._result("", song)

    def _song(self):
        return self.media.read("spotify")

    def _result(self, name, before) -> str:
        """Look at what is really playing now, instead of assuming that it worked."""
        start, song, sure = time.time(), None, False
        while not sure and time.time() < start + 7:
            time.sleep(0.4)
            song = self._song()
            if song and (song["playing"] or song["ad"]):
                asked = name and (plain(name) in plain(song["title"]) or plain(name) == plain(song["artist"]))
                changed = not name or not before or song["title"] != before["title"]
                sure = asked or song["ad"] or changed and (not name or time.time() > start + 1.5)
        if song and not song["playing"]:  # this very page was playing already: the button paused it
            self.media.control("play", "spotify")
            time.sleep(0.6)
            song = self._song()
        elif song and not sure:  # never announce the song from before as the new one
            return f"Spotify is loading '{name}', it starts in a moment."
        if not song:
            raise SpotifyError("Spotify is open, but nothing started playing. Is it signed in and online?")
        if song["ad"]:
            return f"Spotify is playing an advertisement first (free account). After it comes: {name or 'your music'}."
        what = f"'{song['title']}' by {song['artist']}"
        if not song["playing"]:
            raise SpotifyError(f"Spotify is open with {what}, but it didn't start playing.")
        return f"Now playing in Spotify: {what}" + (f" (from: {name})" if name and plain(name) not in plain(what) else "") + "."
