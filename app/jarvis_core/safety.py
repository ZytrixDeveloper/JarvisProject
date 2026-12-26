"""Decides what Jarvis may do on its own, what needs the user's OK, and what is never allowed.

The AI reads web pages, files and the screen, so its tool calls can't be trusted blindly:
anything that could run a program has to be confirmed by the user first.
"""
import os
import re
from pathlib import Path

# Opening one of these runs code (or changes the system) instead of just showing a document.
RUNS_CODE = {
    ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta",
    ".msi", ".msp", ".msix", ".appx", ".scr", ".pif", ".cpl", ".reg", ".inf", ".msc", ".chm", ".jar", ".py",
    ".pyw", ".ahk", ".lnk", ".url", ".appref-ms", ".application", ".settingcontent-ms", ".iso", ".img", ".vhd", ".vhdx",
}

SYSTEM_ROOTS = [Path(os.environ.get(var, default)) for var, default in (
    ("SystemRoot", r"C:\Windows"), ("ProgramFiles", r"C:\Program Files"),
    ("ProgramFiles(x86)", r"C:\Program Files (x86)"), ("ProgramData", r"C:\ProgramData"))]
STARTUP = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft/Windows/Start Menu/Programs/Startup"

# Windows where typed text or Enter can run a command.
COMMAND_WINDOWS = {"cmd", "powershell", "pwsh", "windowsterminal", "conhost", "openconsole", "wsl", "bash", "mintty",
                   "regedit", "searchhost", "startmenuexperiencehost"}


def _same_or_inside(path: Path, root: Path) -> bool:
    p, r = str(path).lower().rstrip("\\"), str(root).lower().rstrip("\\")
    return p == r or p.startswith(r + "\\")


def runs_code(path: Path) -> bool:
    name = path.name.split(":")[0].rstrip(". ").lower()  # Windows ignores trailing dots: "x.bat." is x.bat
    return os.path.splitext(name)[1] in RUNS_CODE


def is_system_path(path: Path) -> bool:
    return any(_same_or_inside(path.resolve(), root) for root in SYSTEM_ROOTS)


def in_startup(path: Path) -> bool:
    return _same_or_inside(path.resolve(), STARTUP)


# ---------------------------------------------------------------- PowerShell commands

_BLOCKED = re.compile(
    r"\bformat(\.com)?\s+[a-z]:|\bformat-volume\b|\bclear-disk\b|\binitialize-disk\b|\bremove-partition\b|"
    r"\bdiskpart\b|\bbcdedit\b|\bbootrec\b|\bvssadmin\b.*\bdelete\b|\bshadowcopy\b.*\bdelete\b|\bcipher\b.*/w|"
    r"\breg(\.exe)?\s+delete\s+(hklm|hkey_local_machine)|\bhklm:.*-recurse|-recurse.*\bhklm:|"
    r"\b(set|add)-mppreference\b|\s-e(nc(odedcommand)?)?\s+[a-z0-9+/=]{16,}|\bfrombase64string\b|"
    r"\b(iex|invoke-expression)\b|\bdownloadstring\b|\bmshta\b|\btakeown\b|\bicacls\b.*\bc:\\?(\s|$)", re.I | re.S)
_DELETE = re.compile(r"\b(remove-item|rm|ri|del|erase|rd|rmdir)\b(.*)", re.I | re.S)


def _expand(token: str) -> str:
    token = re.sub(r"\$\{?env:([\w()]+)\}?", lambda m: os.environ.get(m.group(1), m.group(0)), token, flags=re.I)
    token = re.sub(r"\$home\b|^~", lambda m: str(Path.home()), token, flags=re.I)
    return os.path.expandvars(token)


def _too_important(raw: str) -> bool:
    text = re.sub(r"[\\/]+(\*(\.\*)?)?$", "", _expand(raw).replace("/", "\\"))
    if re.fullmatch(r"[a-z]:", text, re.I):
        return True  # a whole drive
    if not re.match(r"[a-z]:\\", text, re.I):
        return False
    path = Path(os.path.normpath(text))
    users = Path.home().parent
    return any(_same_or_inside(path, r) for r in SYSTEM_ROOTS) or path in (users, *Path.home().parents) \
        or path.parent == users or path == Path.home() / "AppData"


def is_dangerous(command: str) -> bool:
    """True for commands that could wreck Windows, wipe a drive or a whole user profile, or hide what they do."""
    plain = command.replace("`", "").replace("^", "")
    if _BLOCKED.search(plain):
        return True
    for part in re.split(r"[;|&\n{}]+", plain):
        m = _DELETE.search(part)
        if m:
            tokens = re.findall(r"\"[^\"]*\"|'[^']*'|[^\s,]+", m.group(2))
            if any(_too_important(t.strip("\"'()")) for t in tokens):
                return True
    return False
