r"""The first start on a player's PC: find the game, read what the Studio needs from its files, show how far it got.

A new Studio has no line list (data\studio.db), no catalogue (data\catalog.db) and no map (data\map). Until the line
list and the catalogue are there, the address of the Studio shows the first-start page (web\setup.html) instead of the
Studio itself. The steps:

  1. game      the game folder: the one in Settings when it holds the game, else found by itself (gamefind.py), else
               the player picks it on the first-start page (typed in, or "Browse..." for Windows' folder picker);
  2. lines     the line list (build_index.py; about a minute);
  3. catalog   the quests, places, knowledge and Visione memories (build_catalog.py; a few seconds);
               -> the Studio opens; the last two go on in the background:
  4. map       the world map (build_map.py; about five minutes);
  5. regions   the outlines of the places on that map (build_regions.py; half a minute).

Each build runs as its own Python process, the same scripts the .bat files in the Studio folder run, so one that fails
never stops the Studio; the lines it prints become the progress shown on the page, in the Studio's window and in
data\first-start.log. A step that is already done (its file is there) is skipped. Nothing outside the Studio's data
folder is written, and the game folder is only read.
"""
import base64
import os
import re
import subprocess
import sys
import threading
import time

import gamefind
import settings as settings_mod

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_NAME = "first-start.log"

STEPS = (
    ("game", "Find the game", ""),
    ("lines", "Read the game's voice lines", "about a minute"),
    ("catalog", "Read the quests, places, knowledge and Visione memories", "a few seconds"),
    ("map", "Draw the world map", "about five minutes; the Studio can be used meanwhile"),
    ("regions", "Outline the game's places on the map", "about half a minute"),
)
REQUIRED = ("game", "lines", "catalog")

# where a step is when its script prints a line (the share of the step done); measured on a full run
LINES_PROGRESS = (("archive entries of interest", 0.06), ("English text entries", 0.10), ("speakers (voices)", 0.12),
                  ("voice files:", 0.20), ("kinds of line", 0.24), ("durations read", 0.62),
                  ("other text languages", 0.96), ("Done in", 1.0))
BROWSE_TIMEOUT = 600


def _creationflags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Setup:
    def __init__(self, app, python=None):
        self.app = app
        self.python = python or sys.executable
        self.lock = threading.RLock()
        self.thread = None
        self.steps = {sid: dict(id=sid, title=title, expect=expect, state="waiting", message="", progress=None,
                                seconds=None) for sid, title, expect in STEPS}
        self.need_game = False
        self.game_how = ""
        self.error = ""
        self.started_at = None
        self._proc = None

    # ------------------------------------------------------------ files
    @property
    def data_dir(self):
        return self.app.data_dir

    def _db(self):
        return self.app.db.path

    def _catalog(self):
        return self.app.catalog.path

    def _map_dir(self):
        return os.path.join(self.data_dir, "map")

    def required_missing(self):
        return not os.path.isfile(self._db()) or not os.path.isfile(self._catalog())

    def map_missing(self):
        return (not os.path.isfile(os.path.join(self._map_dir(), "map.json"))
                or not os.path.isfile(os.path.join(self._map_dir(), "regions.json")))

    def needed(self):
        """True while the address of the Studio should show the first-start page."""
        return self.required_missing()

    def running(self):
        return bool(self.thread and self.thread.is_alive())

    # ------------------------------------------------------------ what the page sees
    def status(self):
        with self.lock:
            steps = [dict(self.steps[sid]) for sid, _t, _e in STEPS]
            for st in steps:
                if st["state"] == "running" and st.get("_t0"):
                    st["seconds"] = round(time.time() - st["_t0"], 1)
                st.pop("_t0", None)
            return {"needed": self.needed(), "running": self.running(), "needGame": self.need_game,
                    "gameDir": self.app.settings.get("gameDir") or "", "gameHow": self.game_how, "error": self.error,
                    "steps": steps, "log": os.path.join(self.data_dir, LOG_NAME), "mapMissing": self.map_missing()}

    def map_note(self):
        """A line for the Map tab while the map is being drawn (or failed), else ""."""
        with self.lock:
            m, r = self.steps["map"], self.steps["regions"]
            if m["state"] == "running":
                pct = f" ({int((m['progress'] or 0) * 100)} % done)" if m["progress"] is not None else ""
                return ("The map is being drawn from the game files right now" + pct + ". It takes about five minutes; "
                        "press “Look again” when it is done.")
            if r["state"] == "running":
                return "The map is almost done: the places are being outlined. Press “Look again” in half a minute."
            for st in (m, r):
                if st["state"] == "failed":
                    return f"Drawing the map failed: {st['message']} (details in {os.path.join(self.data_dir, LOG_NAME)})."
        return ""

    # ------------------------------------------------------------ log
    def log(self, text):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}"
        try:
            print(text, flush=True)
        except (OSError, ValueError, UnicodeError):
            pass
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            with open(os.path.join(self.data_dir, LOG_NAME), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def _set(self, sid, **kw):
        with self.lock:
            self.steps[sid].update(kw)

    # ------------------------------------------------------------ the game folder
    def set_game_dir(self, path):
        """The folder the player picked or typed -> (folder, None) or (None, what is wrong in words)."""
        p = gamefind.normalize_game_dir(path)
        if not p:
            return None, "Type or pick the game's folder first."
        if not os.path.isdir(p):
            return None, f"There is no folder {p}."
        if not gamefind.is_game_dir(p):
            return None, (f"This is not the game's folder: {p} has no bin64\\{gamefind.GAME_EXE}. Pick the folder "
                          "“Crimson Desert” itself (in Steam: right-click the game, Manage, Browse local files).")
        with self.lock:
            self.app.settings["gameDir"] = p
            settings_mod.save(self.data_dir, self.app.settings)
            self.need_game = False
            self.game_how = "picked by you"
        self.log(f"Game folder set: {p}")
        return p, None

    def _find_game(self):
        s = self.app.settings
        # what is saved in Settings (settings.load already fills in a folder it found, without saving it)
        saved = str(settings_mod.load(self.data_dir, find_game=False).get("gameDir") or "").strip()
        if gamefind.is_game_dir(saved):
            s["gameDir"] = saved
            if not self.game_how:
                self.game_how = "from Settings"
            return saved
        found, how = gamefind.find_game_dir()
        if found:
            with self.lock:
                s["gameDir"] = found
                settings_mod.save(self.data_dir, s)
                self.game_how = f"found through {how}"
            return found
        return ""

    # ------------------------------------------------------------ running
    def start(self, with_map=True):
        """Start (or start again) whatever is missing. Returns the status."""
        with self.lock:
            if self.running():
                return self.status()
            self.error = ""
            self.started_at = time.time()
            for sid, _t, _e in STEPS:
                if self.steps[sid]["state"] in ("failed", "waiting"):
                    self.steps[sid].update(state="waiting", message="", progress=None, seconds=None)
            self.thread = threading.Thread(target=self._run, args=(with_map,), name="first-start", daemon=True)
            self.thread.start()
        return self.status()

    def _run(self, with_map):
        try:
            self._run_steps(with_map)
        except Exception as ex:  # noqa: BLE001 (shown on the page; the Studio keeps running)
            self.error = f"Something went wrong: {ex}"
            self.log("! " + self.error)

    def _run_steps(self, with_map):
        t0 = time.time()
        self._set("game", state="running", _t0=t0, message="")
        game = self._find_game()
        if not game:
            with self.lock:
                self.need_game = True
                self.steps["game"].update(state="waiting", message="Not found by itself: pick the game's folder below.",
                                          seconds=round(time.time() - t0, 1))
            self.log("The game folder was not found by itself; waiting for it to be picked on the page.")
            return
        self._set("game", state="done", message=f"{game} ({self.game_how})", seconds=round(time.time() - t0, 1),
                  progress=1.0)
        self.log(f"Game folder: {game} ({self.game_how})")

        if not os.path.isfile(self._db()):
            # build_index.py writes <db>.new and puts it in place only when it is complete
            if not self._script("lines", ["build_index.py", "--game", game, "--out", self._db()], self._lines_progress):
                return
        else:
            self._set("lines", state="done", message="already there", progress=1.0)

        if not os.path.isfile(self._catalog()) or self._catalog_old():
            if not self._script("catalog", ["build_catalog.py", "--data", self.data_dir], None):
                return
        else:
            self._set("catalog", state="done", message="already there", progress=1.0)

        if not with_map:
            return
        if not os.path.isfile(os.path.join(self._map_dir(), "map.json")):
            if not self._script("map", ["build_map.py", "--data", self.data_dir, "--game", game], self._map_progress):
                return
        else:
            self._set("map", state="done", message="already there", progress=1.0)
        if not os.path.isfile(os.path.join(self._map_dir(), "regions.json")):
            self._script("regions", ["build_regions.py", "--data", self.data_dir, "--game", game], None)
        else:
            self._set("regions", state="done", message="already there", progress=1.0)
        self.log(f"First start finished in {round(time.time() - self.started_at, 1)} s.")

    def _catalog_old(self):
        try:
            return bool(self.app.catalog.needs_upgrade())
        except Exception:  # noqa: BLE001 (an unreadable catalogue is built again)
            return True

    def _fail(self, sid, why):
        with self.lock:
            st = self.steps[sid]
            secs = round(time.time() - st["_t0"], 1) if st.get("_t0") else None
            st.update(state="failed", message=why, seconds=secs)
            self.error = f"“{st['title']}” failed: {why}"
        self.log("! " + self.error)

    def _script(self, sid, args, progress_of):
        """Runs one build script; its printed lines move the step's progress. True when it finished well."""
        title = self.steps[sid]["title"]
        t0 = time.time()
        self._set(sid, state="running", _t0=t0, progress=0.0 if progress_of else None, message="")
        self.log(f"{title} ({self.steps[sid]['expect']})...")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        cmd = [self.python, "-u", os.path.join(HERE, args[0])] + args[1:]
        tail = []
        try:
            proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, env=env, creationflags=_creationflags())
        except OSError as ex:
            self._fail(sid, f"Python could not be started ({ex})")
            return False
        self._proc = proc
        state = {}
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            tail = (tail + [line])[-12:]
            with open(os.path.join(self.data_dir, LOG_NAME), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}  [{sid} +{time.time() - t0:5.1f}s] {line}\n")
            if progress_of:
                p = progress_of(line, state)
                if p is not None:
                    with self.lock:
                        self.steps[sid]["progress"] = max(self.steps[sid]["progress"] or 0.0, min(1.0, p))
        proc.stdout.close()
        code = proc.wait()
        self._proc = None
        secs = round(time.time() - t0, 1)
        if code != 0:
            why = next((x for x in reversed(tail) if x.strip() and not x.startswith(" ")), "") or f"exit code {code}"
            self._fail(sid, why[:300])
            return False
        self._set(sid, state="done", progress=1.0, seconds=secs, message=f"done in {secs:g} s")
        self.log(f"{title}: done in {secs:g} s")
        return True

    @staticmethod
    def _lines_progress(line, _state):
        for key, p in LINES_PROGRESS:
            if key in line:
                return p
        return None

    @staticmethod
    def _map_progress(line, state):
        if line.startswith("Drawing "):
            state["plan"] = state.get("plan", -1) + 1
            return 0.05 if state["plan"] == 0 else 0.85
        m = re.search(r"column (\d+)/(\d+)", line)
        if m:
            done, cols = int(m.group(1)), max(1, int(m.group(2)))
            if state.get("plan", 0) == 0:
                return 0.05 + 0.75 * done / cols
            return 0.85 + 0.13 * done / cols
        if line.startswith("Wrote map.json"):
            return 1.0
        return None


# ---------------------------------------------------------------- Windows' folder picker

_BROWSE_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.StartPosition = 'CenterScreen'
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.Opacity = 0
$owner.Show()
$owner.Activate()
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = 'Pick the Crimson Desert folder (the one that has the folder bin64 in it).'
$d.ShowNewFolderButton = $false
if ($env:CD_BROWSE_START -and (Test-Path -LiteralPath $env:CD_BROWSE_START)) { $d.SelectedPath = $env:CD_BROWSE_START }
$r = $d.ShowDialog($owner)
$owner.Close()
if ($r -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.SelectedPath) }
"""


def browse_command():
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
            "-EncodedCommand", base64.b64encode(_BROWSE_PS.encode("utf-16-le")).decode("ascii")]


def browse_folder(start=""):
    """Opens Windows' folder picker on this PC -> the folder picked, or "" when cancelled. Raises OSError when it
    cannot be opened."""
    env = dict(os.environ, CD_BROWSE_START=str(start or ""))
    r = subprocess.run(browse_command(), capture_output=True, timeout=BROWSE_TIMEOUT, env=env,
                       creationflags=_creationflags())
    return (r.stdout or b"").decode("utf-8", "replace").strip()
