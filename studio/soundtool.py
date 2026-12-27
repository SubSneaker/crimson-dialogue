r"""The sound program: vgmstream, which turns the game's voice files, and MP3, OGG, FLAC and M4A files, into sound a
browser can play. It does not come with the Studio (since 0.5.0): it is added once, by hand, into tools\vgm. The guide for
that (web\soundtool.js) is on the first-start page, under Settings, and wherever something needs it; it asks here every
two seconds and turns green by itself.

A file that is there may still not run (only the .exe was copied without the DLL files next to it, a download for another
system, an antivirus in the way), so the program is started once with -V, which prints its version, and the answer is kept
until something in its folder changes. It is found in tools\vgm, in a folder inside it (a zip unpacked into its own
folder) and in tools itself."""
import ctypes
import os
import re
import subprocess
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = "vgmstream-cli.exe"
FOLDER = os.path.join(HERE, "tools", "vgm")
DEFAULT_TOOL = os.path.join(FOLDER, EXE)

# the official download, as the guide names it (the page of the release, never the file itself: the player gets it)
PAGE = "https://github.com/vgmstream/vgmstream/releases/tag/r2168"
FILE = "vgmstream-win64.zip"
SIZE = "4.6 MB"

NEEDED = "This needs the sound program (vgmstream), which is added once: Settings, Listening shows how."
AGAIN_S = 10          # a program that did not start is tried again after this long, also when no file changed
SETTLE_S = 3          # files that are just being unpacked are not called wrong yet
START_TIMEOUT_S = 20

# what Windows answers when a program's own DLL files are missing, of another kind, or do not start
NO_DLL_CODES = {0xC0000135, 0xC0000139, 0xC000007B, 0xC0000142}
WRONG_KIND_ERRORS = {11, 129, 193, 216}
BLOCKED_ERRORS = {5, 225, 226, 1260, 4551}


def _no_error_boxes():
    """Windows shows a box ("... .dll was not found") for a program that cannot start, and the program waits for it. A
    program inherits this setting from the one that starts it."""
    try:
        k = ctypes.windll.kernel32
        k.SetErrorMode(k.GetErrorMode() | 0x0001 | 0x0002 | 0x8000)
    except (AttributeError, OSError):
        pass


def try_program(path):
    """Starts it with -V -> (state, version, detail). States: ok, nodlls, wrong, blocked, failed."""
    _no_error_boxes()
    try:
        r = subprocess.run([path, "-V"], capture_output=True, stdin=subprocess.DEVNULL, timeout=START_TIMEOUT_S,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return "failed", "", "it did not answer"
    except OSError as ex:
        code = getattr(ex, "winerror", None)
        if code in WRONG_KIND_ERRORS:
            return "wrong", "", f"Windows error {code}"
        if code in BLOCKED_ERRORS:
            return "blocked", "", f"Windows error {code}"
        return "failed", "", ex.strerror or str(ex)
    text = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace")
    m = re.search(r'"version"\s*:\s*"([^"]{1,60})"', text) or re.search(r"vgmstream CLI decoder\s+(\S{1,60})", text)
    if m:                                    # (-V ends with exit code 1 in r2168, so the answer counts, not the code)
        return "ok", m.group(1), ""
    code = r.returncode & 0xFFFFFFFF
    if code in NO_DLL_CODES:
        return "nodlls", "", f"exit code 0x{code:08X}"
    return "failed", "", f"exit code {code if code < 0x80000000 else f'0x{code:08X}'}"


class SoundTool:
    """`tool`: None = look in `folder`; a path = exactly that file; a command list = a stand-in (tests), never tried."""

    def __init__(self, tool=None, folder=FOLDER):
        self.tool = tool
        self.folder = os.path.dirname(tool) if isinstance(tool, str) else folder
        self._lock = threading.Lock()
        self._key = None           # what was in the folders when it was last tried
        self._since = 0.0          # when that changed
        self._tried = 0.0
        self._last = None

    # ------------------------------------------------------------------ where it is
    def _candidates(self):
        if isinstance(self.tool, str):
            return [self.tool] if os.path.isfile(self.tool) else []
        found, level = [], [self.folder]
        for _depth in range(3):
            below = []
            for d in level:
                try:
                    with os.scandir(d) as it:
                        entries = sorted(it, key=lambda e: e.name.lower())
                except OSError:
                    continue
                for e in entries:
                    if e.is_dir():
                        below.append(e.path)
                    elif e.name.lower() == EXE:
                        found.append(e.path)
            level = below[:40]
        beside = os.path.join(os.path.dirname(self.folder), EXE)
        if os.path.isfile(beside):
            found.append(beside)
        return found

    @staticmethod
    def _files(d):
        out = []
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_file():
                        st = e.stat()
                        out.append((e.name.lower(), st.st_size, st.st_mtime_ns))
        except OSError:
            pass
        return tuple(sorted(out))

    # ------------------------------------------------------------------ does it work
    def status(self):
        """{ok, state, message, path, version, folder, page, file, size}"""
        if isinstance(self.tool, (list, tuple)):
            ok = os.path.isfile(self.tool[-1])
            return self._answer("ok" if ok else "missing", self.tool[-1] if ok else "", "", "")
        with self._lock:
            paths = self._candidates()
            key = tuple((p, self._files(os.path.dirname(p))) for p in paths) or (("", self._files(self.folder)),)
            now = time.monotonic()
            if key != self._key:
                self._since = 0.0 if self._key is None else now
                self._key, self._last = key, None
            if self._last is None or (paths and self._last[0] != "ok" and now - self._tried > AGAIN_S):
                self._last, self._tried = self._look(paths), now
            state, path, version, detail = self._last
            if state not in ("ok", "missing") and self._since and now - self._since < SETTLE_S:
                state, detail = "arriving", ""
        return self._answer(state, path, version, detail)

    def _look(self, paths):
        first = None
        for p in paths:
            state, version, detail = try_program(p)
            if state == "ok":
                return state, p, version, ""
            first = first or (state, p, "", detail)
        if first:
            return first
        names = [n for n, _s, _t in self._files(self.folder)]
        if any(n.endswith((".zip", ".7z", ".rar")) for n in names):
            return "packed", "", "", ""
        if any(not n.endswith(".txt") for n in names):
            return "wrong", "", "", "no " + EXE
        return "missing", "", "", ""

    def _answer(self, state, path, version, detail):
        text = {
            "ok": "The sound program works" + (f" (vgmstream {version})" if version else "") + ".",
            "missing": "The sound program (vgmstream) is not in its folder yet.",
            "arriving": "Files are arriving in the folder…",
            "packed": "The zip is in the folder, but it is still packed. Unzip it there: right-click it, then “Extract All”.",
            "nodlls": f"{EXE} is there, but files it needs are missing next to it. Unzip everything from the zip into "
                      "the folder, not only this one file.",
            "wrong": (f"There are files in the folder, but no {EXE}." if not path else f"This {EXE} is made for another "
                      "kind of PC.") + f" Take the download named {FILE}.",
            "blocked": f"Windows or your antivirus does not let {EXE} start. Look in your antivirus for a file it blocked, "
                       "and allow it if you trust it.",
            "failed": f"{EXE} is there but does not work ({detail}). Empty the folder and unzip {FILE} into it again.",
        }[state]
        return {"ok": state == "ok", "state": state, "message": text, "path": path, "version": version, "detail": detail,
                "folder": self.folder, "page": PAGE, "file": FILE, "size": SIZE}

    # ------------------------------------------------------------------ for the code that uses it
    def command(self):
        """The program as a command list, or None while it does not work."""
        if isinstance(self.tool, (list, tuple)):
            return list(self.tool) if self.status()["ok"] else None
        st = self.status()
        return [st["path"]] if st["ok"] else None

    def why(self):
        """Why something that needs it does not work now, in words; "" when it works."""
        st = self.status()
        if st["ok"]:
            return ""
        return NEEDED if st["state"] == "missing" else f"{NEEDED} {st['message']}"

    def open_folder(self):
        """The folder it goes in, in Windows' Explorer (made when it is not there)."""
        os.makedirs(self.folder, exist_ok=True)
        os.startfile(self.folder)  # noqa: S606 (a folder of the Studio itself)
        return self.folder


DEFAULT = SoundTool()          # one for the whole Studio, so it is tried once


def as_tool(tool):
    """None, a path, a command list or a SoundTool -> a SoundTool."""
    if tool is None:
        return DEFAULT
    return tool if isinstance(tool, SoundTool) else SoundTool(tool)
