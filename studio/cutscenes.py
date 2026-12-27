"""The Studio's cutscene workshop (CONTRACT.md 6y), EXPERIMENTAL: it reads a cutscene out of the game's files, keeps the
changes you make to it as a list, and writes the changed scenes into a mod folder of the mod manager:

    <data>\\packs\\<pack>\\pack.json, "cutscenes"                     your changes: a list per cutscene, never a game file
    <data>\\cutscenes.json                                            which files of the game they were last installed on
    <mods>\\Crimson Dialogue Cutscenes\\mod.json
    <mods>\\Crimson Dialogue Cutscenes\\files\\sequencer\\...\\<scene>.paseq (.paseqc, .pastage)

The game's own files are only read. Because only the list is kept, an update of the game is no loss: the changed scenes are
made again from the new files (state "changed": press install again). A scene whose changes no longer fit is left as the game has it and
says why ("broken").

HARD RULE, as for the recorded lines (recordings_install.py): nothing is written while the game runs.
"""
import collections
import functools
import hashlib
import copy
import json
import math
import os
import re
import threading
import time
from pathlib import Path

import cutedit
import gamefiles
import packs
import recordings_install as inst
import savecopy
from sceneio import SceneFile, SceneError
from stageio import StageError

MOD = "Crimson Dialogue Cutscenes"
OFF_MSG = "Cutscenes are switched off in the Settings. Switch them on there first."
MOD_JSON = {"modinfo": {"title": MOD, "version": inst.VERSION, "author": "Crimson Dialogue Studio",
                        "description": "EXPERIMENTAL, not guaranteed to work: your changes to the game's cutscenes, made with the "
                                       "Crimson Dialogue Studio. Replaces the scene files of the cutscenes you changed. After an update of "
                                       "the game, install them again from the Studio."}}
EXTS = (".paseq", ".paseqc", ".pastage")
OURS = EXTS + (".paa", ".paa_metabin")                  # and the user's own animations
ID = re.compile(r"([a-z0-9_]{3,120})(?:#([1-9][0-9]?))?")
MAX_CHANGES = 200


class CutscenesError(Exception):
    pass


class GameScenes:
    """The scene files in the game's archives (read only)."""

    def __init__(self, game_dir):
        self.game_dir = game_dir                 # a function: the folder can be changed in the settings
        self._index, self._stamp, self._lock = {}, None, threading.Lock()
        self._donors = {}

    def _groups(self):
        """The archive folders with scene files: number 0014 of the game and of its expansions; any other when a game update moved them."""
        game = str(self.game_dir() or "")
        if not game or not os.path.isdir(game): raise CutscenesError("The game's folder is not known. Set it in the Settings.")
        try:
            all_ = [(rel, g) for rel, g, _dlc in gamefiles.group_folders(game)]
        except OSError as x:
            raise CutscenesError("The game's folder cannot be read (%s)." % x)
        return game, [x for x in all_ if x[1] == "0014"], all_

    def index(self):
        """{scene: {extension: archive entry}}, read again when the game's archive lists changed."""
        game, some, all_ = self._groups()
        with self._lock:
            def stamp(row): return tuple((r, os.stat(os.path.join(game, r, "0.pamt")).st_mtime_ns, os.stat(os.path.join(game, r, "0.pamt")).st_size) for r, _g in row)
            now = (game, stamp(all_))
            if now == self._stamp: return self._index
            out = {}
            for row in (some, all_):
                for rel, g in row:
                    for e in gamefiles.read_pamt(os.path.join(game, rel), g):
                        if e["ext"] in EXTS and "/stageseq/" in e["path"]: out.setdefault(e["path"].rsplit("/", 1)[1].lower(), {})[e["ext"]] = e
                if out: break
            self._index, self._stamp, self._donors = out, now, {}
            return out

    def files(self, scene):
        """{extension: bytes} of one scene, and {extension: its path in the game}."""
        e = self.index().get(scene)
        if not e or ".paseq" not in e or ".paseqc" not in e: raise CutscenesError("The game has no scene “%s”." % scene)
        try:
            return {x: gamefiles.read(e[x]) for x in EXTS if x in e}, {x: e[x]["path"] + x for x in EXTS if x in e}
        except (OSError, ValueError, IndexError) as x:
            raise CutscenesError("The scene's files could not be read out of the game (%s)." % x)

    def donor(self, name):
        """A scene file that describes this class of the game's timeline (a file only describes those it uses)."""
        if name in self._donors: return self._donors[name]
        found, rest = None, sorted(k for k in self.index() if "quest" in k)
        for k in [d for d in cutedit.DONORS if d in self.index()] + rest[:150]:
            try:
                d = self.files(k)[0][".paseq"]
                if name.encode() in d:
                    f = SceneFile(d)
                    if f.class_id(name) is not None: found = f; break
            except (CutscenesError, SceneError): continue
        self._donors[name] = found
        return found


def digest(files): return hashlib.sha1(b"".join(files.get(x, b"") for x in EXTS)).hexdigest()[:16]


class Cutscenes:
    def __init__(self, app, error_cls):
        self.app, self.error = app, error_cls
        self.path = os.path.join(app.data_dir, "cutscenes.json")
        self.game = GameScenes(lambda: app.settings.get("gameDir"))
        self._lock = threading.RLock()
        self.poses = None                  # stagepose.Poses, set by the 3D stage: where people are while they move
        self._built = {}                   # scene -> (what it was made from, the result)
        self._adopted, self._tried = False, None

    # ---- what is kept

    def _file(self):
        try:
            with open(self.path, encoding="utf-8") as f: d = json.load(f)
            return d if isinstance(d, dict) else {}
        except FileNotFoundError: return {}
        except (OSError, ValueError) as x:
            raise CutscenesError("The Studio's note about cutscenes (data\\cutscenes.json) cannot be read: %s" % x)

    def _note(self, basis):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"version": 2, "about": "Which files of the game the changes to its cutscenes were last installed on. The changes themselves are in the packs.",
                       "basis": basis}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _adopt(self):
        """Once: before packs could hold them, the changes were in cutscenes.json. They go into the pack "My lines"."""
        d = self._file()
        old = d.get("cutscenes")
        if isinstance(old, dict):
            if old:
                self.app.library.ensure_default()
                new = [{"id": k, "on": e.get("on", True), "changes": e.get("changes") or [], "saved": e.get("saved")} for k, e in old.items()]
                self.app.library.update(packs.DEFAULT_PACK_ID, lambda p: p.update(cutscenes=[x for x in p.get("cutscenes") or [] if x.get("id") not in old] + new))
            self._note({self.split(k)[0]: e["basis"] for k, e in old.items() if e.get("basis")})
        self._adopted = True

    def entries(self, cid=None):
        """Every changed cutscene of every pack: [{"id", "on", "changes", "saved", "pack", "packName", "packOn", "readOnly"}], in the
        order of the packs. A cutscene can be changed by several packs."""
        if not self._adopted: self._adopt()
        out = []
        with self.app.library.pinned():
            for p in self.app.library.packs() if cid is None or cid else ():
                more = {"pack": p["id"], "packName": p["name"], "packOn": self.app.library.is_on(p["id"]), "readOnly": not self.app.library.writable(p)}
                out += [dict({"on": True, "changes": []}, **x, **more) for x in p[packs.CUTSCENES] if x.get("id") and (cid is None or x["id"] == cid)]
        return out

    def active(self, cid, but=None):
        """The changes to a cutscene that count: of every pack that is on. but: leave out this pack's."""
        return [c for e in self.entries(cid) if e["on"] and e["packOn"] and e["pack"] != but for c in e["changes"]]

    def _write(self, pid, cid, entry):
        """One pack's changes to one cutscene (None: it has none any more)."""
        def do(p):
            row = p.get(packs.CUTSCENES) or []
            i = next((i for i, x in enumerate(row) if x.get("id") == cid), None)
            if entry is None: row = [x for x in row if x.get("id") != cid]
            elif i is None: row = row + [entry]
            else: row[i] = entry
            p[packs.CUTSCENES] = row
        try: self.app.library.update(pid, do)
        except packs.PackNotFound: raise CutscenesError("This pack no longer exists.")
        except packs.ReadOnlyError as x: raise CutscenesError(str(x))

    @staticmethod
    def split(cid):
        m = ID.fullmatch(str(cid or "").lower())
        if not m: raise CutscenesError("“%s” is not a cutscene." % cid)
        return m.group(1), int(m.group(2) or 1)

    @staticmethod
    def clean(changes):
        """The list as it is kept: only what a change can have."""
        if not isinstance(changes, list) or len(changes) > MAX_CHANGES: raise CutscenesError("The list of changes is not valid.")
        out = []

        def num(v):
            v = round(float(v), 3)
            if not math.isfinite(v): raise ValueError("number")
            return v

        def view(v):
            """What a camera sees: its place, its turn (up and down, round, tilted) in degrees, how wide it sees, how far away is sharp."""
            e = {"p": [num(x) for x in v["p"]], "r": [num(x) for x in v["r"]], "fov": num(v["fov"])}
            if v.get("focus"): e["focus"] = num(v["focus"])
            if len(e["p"]) != 3 or len(e["r"]) != 3 or max(map(abs, e["p"])) > 100000: raise ValueError("view")
            if not 1 <= e["fov"] <= 170: raise CutscenesError("A camera can see between 1 and 170 degrees.")
            return e

        def ref(r, *names):
            if not isinstance(r, dict): raise ValueError("ref")
            return {k: (int(r[k]) if k == "id" else num(r[k]) if k == "at" else str(r[k])[:200]) for k in names if r.get(k) is not None}
        for c in changes:
            try:
                op, e = c["op"], None
                if op == "cut": e = {"part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"])}
                elif op == "hold": e = {"part": str(c["part"]), "at": num(c["at"]), "seconds": num(c["seconds"])}
                elif op == "shot":
                    e = {"shot": ref(c["shot"], "id", "part", "at")}
                    if c.get("start") is not None: e["start"] = num(c["start"])
                    if c.get("lens"): e["lens"] = str(c["lens"])
                    if c.get("picture"): e["picture"] = ref(c["picture"], "id", "part", "at")
                    if len(e) == 1: continue
                elif op == "face":
                    e = {"who": ref(c["who"], "id", "name"), "part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"]),
                         "emotion": str(c["emotion"]), "strength": num(c.get("strength", 1.0))}
                elif op == "move":
                    e = {"who": ref(c["who"], "id", "name"), "part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"]), "file": str(c["file"])[:300]}
                    for k, usual in (("offset", 0), ("speed", 1), ("turn", 0), ("ahead", 0), ("side", 0)):
                        if num(c.get(k, usual)) != usual: e[k] = num(c[k])
                    if c.get("loop"): e["loop"] = True
                    if not .1 <= e.get("speed", 1) <= 4: raise CutscenesError("The speed of a movement has to be between 0.1 and 4.")
                elif op == "place":
                    e = {"who": ref(c["who"], "id", "name"), "part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"])}
                    e.update({k: num(c[k]) for k in ("ahead", "side", "up", "turn") if c.get(k) and num(c[k])})
                    if len(e) == 4: continue                    # where they are anyway
                elif op == "show":
                    e = {"who": ref(c["who"], "id", "name"), "part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"]), "opacity": num(c.get("opacity") or 0)}
                    if not 0 <= e["opacity"] <= 1: raise ValueError("opacity")
                    if num(c.get("fade") or 0) > 0: e["fade"] = num(c["fade"])
                elif op == "camera":
                    e = {"part": str(c["part"]), "from": num(c["from"]), "to": num(c["to"]), "view": view(c["view"])}
                    if c.get("end"): e["end"] = view(c["end"])
                elif op == "line":
                    e = {"line": ref(c["line"], "id", "part", "at", "key")}
                    if c.get("off"): e["off"] = True
                    elif c.get("move"): e["move"] = num(c["move"])
                    else: continue
                elif op == "next": e = {"part": str(c["part"]), "to": str(c["to"])}
                if e is None: raise ValueError("op")
                if e.get("seconds", 1) > 120: raise CutscenesError("At most 120 seconds can be added at one moment.")
                out.append(dict({"op": op}, **e))
            except (KeyError, TypeError, ValueError, OverflowError) as x:
                raise CutscenesError("A change in the list is not complete (%s)." % x)
        return out

    def _cid(self, cid):
        """The way a cutscene is called: with its number only when its scene has several."""
        scene, nth = self.split(cid)
        n = len(self.scene(scene).cutscenes)
        if nth > n: raise CutscenesError("This scene has no cutscene number %d." % nth)
        return scene if n == 1 else "%s#%d" % (scene, nth)

    # ---- making the changed files

    def scene(self, name, files=None):
        f = files or self.game.files(name)[0]
        return cutedit.Scene(f[".paseq"], f[".paseqc"], f.get(".pastage", b""), self.game.donor, self.poses)

    def try_out(self, scene, changes):
        """{"notes": [...]} or {"problem": why, "bad": [places in the list that do not work on their own]}."""
        files = self.game.files(scene)[0]
        sig = (scene, digest(files), json.dumps(changes, sort_keys=True))
        if self._tried and self._tried[0] == sig: return copy.deepcopy(self._tried[1])       # (a save asks twice)
        out = self._try_out(scene, files, changes)
        self._tried = (sig, copy.deepcopy(out))
        return out

    def _try_out(self, scene, files, changes):
        try:
            s = self.scene(scene, files).apply(changes)
            s.files()
            return {"notes": s.notes, "bad": []}
        except cutedit.CutError as x:
            bad = []
            for i, c in enumerate(changes):
                try: self.scene(scene, files).apply([c])
                except cutedit.CutError: bad.append(i)
            return {"problem": str(x), "bad": bad, "notes": []}

    def on(self):
        """The whole experimental part is switched on (Settings)."""
        return bool(self.app.settings.get("cutscenes", True))

    def _changes_of(self, all_):
        """{scene: the changes of all its cutscenes that count: switched on, in a pack that is on}. None while cutscenes are switched off."""
        by = {}
        if not self.on(): return by
        for e in all_:
            if e["on"] and e["packOn"] and e["changes"]: by.setdefault(self.split(e["id"])[0], []).extend(e["changes"])
        return by

    def build(self, scene, changes):
        """{"files": {path in the game: bytes}, "basis", "notes"} or {"problem", "basis"}; kept until something changes."""
        try: files, paths = self.game.files(scene)
        except CutscenesError as x: return {"problem": str(x), "basis": "", "files": {}}
        basis = digest(files)
        sig = (basis, json.dumps(changes, sort_keys=True))
        old = self._built.get(scene)
        if old and old[0] == sig: return old[1]
        try:
            s = self.scene(scene, files).apply(changes)
            made = s.files()
            out = {"basis": basis, "notes": s.notes, "files": {paths[x]: made[x] for x in paths if made[x] != files[x]}}
            for p in sorted(s.brought): out["files"].update(self.poses.own.game_files(p))
        except (cutedit.CutError, StageError) as x:
            out = {"basis": basis, "problem": str(x), "files": {}}
        self._built[scene] = (sig, out)
        return out

    # ---- the mod folder

    def mods_dir(self): return str(self.app.recordings.options().get("modsDir") or "")

    def root(self): return os.path.join(self.mods_dir(), MOD)

    def there(self):
        """The scene files in the mod folder now: {path in the game: full path}."""
        out, base = {}, os.path.join(self.root(), "files")
        for folder, _d, names in os.walk(base) if self.mods_dir() else ():
            for n in names:
                if n.lower().endswith(OURS):
                    full = os.path.join(folder, n)
                    out[os.path.relpath(full, base).replace(os.sep, "/")] = full
        return out

    def plan(self):
        """What install() would do, and how every cutscene you changed stands."""
        all_, basis = self.entries(), self._file().get("basis") or {}
        built = {s: self.build(s, ch) for s, ch in self._changes_of(all_).items()}
        want = {p: b for x in built.values() for p, b in x["files"].items()}
        have = self.there()
        same = {p for p, b in want.items() if p in have and _same(have[p], b)}
        write, remove = sorted(set(want) - same), sorted(p for p in have if p not in want)
        states = []
        for e in all_:
            s = self.split(e["id"])[0]
            x = built.get(s)
            if not e["packOn"]: st = {"state": "packOff"}
            elif not self.on() or not e["on"] or not e["changes"]: st = {"state": "off"}
            elif x.get("problem"): st = {"state": "broken", "problem": x["problem"]}
            else:
                installed = bool(x["files"]) and all(p in same for p in x["files"])
                st = {"state": "installed" if installed else "changed" if basis.get(s) and basis[s] != x["basis"] else "waiting", "notes": x["notes"]}
            states.append(dict({"id": e["id"], "pack": e["pack"], "packName": e["packName"], "on": e["on"], "changes": len(e["changes"]), "saved": e.get("saved")}, **st))
        return {"write": write, "remove": remove, "want": want, "have": have, "states": states, "nothingToDo": not write and not remove,
                "modFolder": self.root(), "modsDirFound": bool(self.mods_dir()) and os.path.isdir(self.mods_dir()), "mod": MOD}

    def status(self):
        with self._lock:
            try: p = self.plan()
            except CutscenesError as x:
                p = {"write": [], "remove": [], "states": [{"id": e["id"], "pack": e["pack"], "packName": e["packName"], "on": e["on"], "changes": len(e["changes"])} for e in self.entries()],
                     "nothingToDo": True, "modFolder": "", "modsDirFound": False, "mod": MOD, "problem": str(x)}
            running = None
            try: running = bool(self.app.recordings.is_game_running())
            except inst.InstallError: pass
            return {"cutscenes": p["states"],
                    "install": {k: (len(p[k]) if k in ("write", "remove") else p[k]) for k in ("write", "remove", "nothingToDo", "modFolder", "modsDirFound", "mod")},
                    "gameRunning": running, "problem": p.get("problem", ""), "canPlay": self.on(), "on": self.on(), "inMods": len(p.get("have") or {})}      # (canPlay: this Studio knows play() below)

    # ---- a test in the running game (CONTRACT.md 6za): the plugin asks the game to play it, and the game does not save until a save is loaded

    def play(self, cid, part="", here=False):
        """Asks the running game for a cutscene, from its beginning or from one of its parts. The saves are copied first."""
        if not self.on(): raise CutscenesError(OFF_MSG)
        scene, nth = self.split(cid)
        s = self.scene(scene)
        if not 1 <= nth <= len(s.cutscenes): raise CutscenesError("This scene has no cutscene number %d." % nth)
        names = [p["name"] for p in s.cutscenes[nth - 1]]
        if part and part not in names: raise CutscenesError("This cutscene has no part “%s”." % part)
        part = part or names[0]
        if part == s.parts[0]["name"]: part = ""             # (where the scene begins anyway)
        st = self.app.bridge.status()
        if st["connected"] and "play_cutscene" in st["supports"]:        # (otherwise nothing is asked, and send() below says why)
            try: kept = savecopy.copy_saves(self.app.data_dir)
            except savecopy.SaveCopyError as x: raise CutscenesError("%s Nothing was started." % x)
        else: kept = None
        req, err = self.app.bridge.send("play_cutscene", cutscene=scene if len(s.cutscenes) == 1 else "%s#%d" % (scene, nth), part=part, where="here" if here else "own")
        if err: raise CutscenesError(err)
        return {"request": req, "saves": kept}

    def end_play(self):
        req, err = self.app.bridge.send("end_cutscene_test")
        if err: raise CutscenesError(err)
        return {"request": req}

    def install(self):
        with self._lock:
            if self.app.recordings.is_game_running(): raise CutscenesError(inst.GAME_RUNNING_MSG)
            if not self.mods_dir(): raise CutscenesError("The mod manager's mods folder was not found by itself. Set it on the Packs tab, in the install settings.")
            if not os.path.isdir(self.mods_dir()): raise CutscenesError("The mod manager's mods folder was not found: %s." % self.mods_dir())
            p = self.plan()
            root, base = self.root(), os.path.join(self.root(), "files")
            first = not os.path.isdir(root)
            if p["want"] or not first:
                os.makedirs(root, exist_ok=True)
                _write(os.path.join(root, "mod.json"), json.dumps(MOD_JSON, ensure_ascii=False, indent=2).encode())
            for rel in p["write"]:
                dst = os.path.join(base, *rel.split("/"))
                if not inst._inside(base, dst): raise CutscenesError("Refused to write outside the mod's folder.")
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                _write(dst, p["want"][rel])
            for rel in p["remove"]:
                try: os.remove(p["have"][rel])
                except OSError: pass
            if os.path.isdir(base): inst._remove_empty_dirs(root)
            by = self._changes_of(self.entries())
            self._note({s: self.build(s, ch)["basis"] for s, ch in by.items()})
            broken = {x["id"] for x in p["states"] if x["state"] == "broken"}
            msg = "Done: %d file%s in the mod “%s”." % (len(p["want"]), "" if len(p["want"]) == 1 else "s", MOD) if p["want"] else "Done: no cutscene is changed any more."
            if p["write"] or p["remove"]:
                msg += (" Now open the mod manager%s and press Mount, then start the game." % (", tick “%s” in its list (the first time only)" % MOD if first else ""))
            if broken: msg += " Left as the game has them, because the changes do not fit: %d." % len(broken)
            return dict(self.status(), ok=True, message=msg, written=len(p["write"]), removed=len(p["remove"]))

    # ---- for the page

    def show(self, cid, pack=""):
        """A cutscene as the page needs it, and the changes one pack makes to it: this one, or the first of yours that has some."""
        scene, nth = self.split(cid)
        files = self.game.files(scene)[0]
        s = self.scene(scene, files)
        try: d = s.describe(nth)
        except cutedit.CutError as x: raise CutscenesError(str(x))
        cid = scene if len(s.cutscenes) == 1 else "%s#%d" % (scene, nth)
        for p in d["chain"]: p["first"] = ((self._line(p["first"]) or {}).get("text") or "") if p["first"] else ""
        for p in d["parts"]:
            voices = {}
            for l in p["lines"]:
                row = self._line(l["key"])
                l["text"], l["speaker"], l["voice"], l["line"], l["said"], l["langs"] = "", "", "", None, None, []
                if row:
                    l["text"], l["speaker"], l["voice"], l["line"] = row.get("text") or "", row.get("speaker") or "", row.get("voice") or "", row.get("id")
                    l["langs"] = row.get("langs") or []
                    l["said"] = round((row.get("durMs") or row.get("dur_ms") or 0) / 1000, 3) or None
                    if l["who"] and l["speaker"]: voices.setdefault(l["who"], l["speaker"])
            for w in p["people"]: w["label"] = voices.get(w["id"]) or ("You" if w["you"] else "")
        # somebody who speaks in one part has that name in all of them; the others are called what the game calls them, with a
        # number when there are several, and only without such a name what the developers called them
        everyone = {}
        for p in d["parts"]:
            for w in p["people"]: everyone.setdefault(w["id"], [w["label"], w]); everyone[w["id"]][0] = w["label"] if w["label"] not in ("", "You") else everyone[w["id"]][0] or w["label"]
        taken, total = {}, collections.Counter(char_names().get(w["character"]) for label, w in everyone.values() if not label)
        for i, (label, w) in sorted(everyone.items()):
            if label: continue
            n = char_names().get(w["character"])
            if n: taken[n] = taken.get(n, 0) + 1
            everyone[i][0] = plain_name(w["name"]) if not n else n if total[n] == 1 else "%s %d" % (n, taken[n])
        for p in d["parts"]:
            for w in p["people"]: w["label"] = everyone[w["id"]][0]
        basis = (self._file().get("basis") or {}).get(scene)
        return {"id": cid, "scene": scene, "cutscene": d, **self._mine(cid, scene, pack), "basis": digest(files), "gameChanged": bool(basis) and basis != digest(files),
                "lenses": [{"key": k, "label": v} for k, v in cutedit.LENSES], "emotions": [{"key": k, "label": v} for k, v in cutedit.EMOTIONS]}

    def _mine(self, cid, scene, pack=""):
        """What the page shows of the changes: those of one pack, to be edited, and what other packs do to the same cutscene."""
        all_ = self.entries(cid)
        yours = [e for e in all_ if not e["readOnly"]]
        e = next((e for e in all_ if e["pack"] == pack), None) or (next(iter(yours), None) if not pack else None)
        pid = e["pack"] if e else pack or packs.DEFAULT_PACK_ID
        changes = e["changes"] if e else []
        others = [{"pack": x["pack"], "name": x["packName"], "on": x["on"] and x["packOn"], "changes": x["changes"], "readOnly": x["readOnly"]} for x in all_ if x["pack"] != pid]
        with_ = [c for x in others if x["on"] for c in x["changes"]]
        check = self.try_out(scene, changes + with_) if changes else {"notes": [], "bad": []}
        check["bad"] = [i for i in check["bad"] if i < len(changes)]
        return {"pack": pid, "changes": changes, "on": e["on"] if e else True, "packOn": self.app.library.is_on(pid), "saved": e.get("saved") if e else None, "others": others, "check": check}

    def _line(self, key):
        """The Studio's own entry of a line: its words, who says it, how long it is. None without a line list."""
        try: return self.app.db.find_key(key) or self.app.db.find_key(key.lower())
        except Exception: return None

    def put(self, cid, b):
        """Keeps one pack's changes to a cutscene. b: {"pack", "changes", "on", "strict"}."""
        scene, nth = self.split(cid)
        with self._lock:
            s = self.scene(scene)
            if nth > len(s.cutscenes): raise CutscenesError("This scene has no cutscene number %d." % nth)
            cid = scene if len(s.cutscenes) == 1 else "%s#%d" % (scene, nth)
            pid = str(b.get("pack") or self._mine(cid, scene)["pack"])
            if pid == packs.DEFAULT_PACK_ID: self.app.library.ensure_default()
            old = next((e for e in self.entries(cid) if e["pack"] == pid), {})
            changes = self.clean(b.get("changes") if "changes" in b else old.get("changes") or [])
            mine = {p["name"] for p in s.cutscenes[nth - 1]}
            for c in changes:
                part = c.get("part") or (c.get("shot") or c.get("line") or {}).get("part")
                if part not in mine: raise CutscenesError("A change belongs to another part of the scene (“%s”)." % part)
            # the page's own changes: one that does not work (also: not together with those of other packs) is said at once and not kept
            if b.get("strict") and changes:
                check = self.try_out(scene, changes + self.active(cid, pid))
                if check.get("problem"): raise CutscenesError(check["problem"])
            on = bool(b["on"]) if "on" in b else old.get("on", True)
            self._write(pid, cid, {"id": cid, "on": on, "changes": changes, "saved": time.strftime("%Y-%m-%d %H:%M")} if changes else None)
            return dict(self._mine(cid, scene, pid), id=cid)

    def move(self, cid, a, b):
        """All changes a pack makes to a cutscene go into another pack (after those it already has there)."""
        scene, _nth = self.split(cid)
        with self._lock:
            row = {e["pack"]: e for e in self.entries(cid)}
            if a != b and a in row:
                there = row.get(b) or {"on": row[a]["on"], "changes": []}
                self._write(b, cid, {"id": cid, "on": there["on"], "changes": there["changes"] + row[a]["changes"], "saved": time.strftime("%Y-%m-%d %H:%M")})
                self._write(a, cid, None)
            return dict(self._mine(cid, scene, b), id=cid)

    def handles(self, path): return path == "/api/cutscenes" or path.startswith("/api/cutscenes/")

    def route(self, method, path, q, body):
        b = body if isinstance(body, dict) else {}
        try:
            if path == "/api/cutscenes" and method == "GET": return self.status()
            if path == "/api/cutscenes/scene":
                if method == "GET": return self.show(q.get("id"), q.get("pack") or "")
                if method == "PUT": return self.put(q.get("id"), b)
                if method == "DELETE": return self.put(q.get("id"), {"changes": [], "pack": q.get("pack") or ""})
            if path == "/api/cutscenes/move" and method == "POST": return self.move(self._cid(b.get("id")), str(b.get("from") or ""), str(b.get("to") or ""))
            if path == "/api/cutscenes/check" and method == "POST": return self.try_out(self.split(b.get("id"))[0], self.clean(b.get("changes")))
            if path == "/api/cutscenes/install" and method == "POST": return self.install()
            if path == "/api/cutscenes/play" and method == "POST": return self.play(b.get("id"), str(b.get("part") or ""), b.get("here") is True)
            if path == "/api/cutscenes/play/end" and method == "POST": return self.end_play()
        except (CutscenesError, inst.InstallError) as x:
            raise self.error(409 if "running" in str(x) else 400, str(x))
        except cutedit.CutError as x:
            raise self.error(400, str(x))
        raise self.error(404, "Not found.")


@functools.lru_cache(1)
def char_names():
    """{number of a character: what the game calls them} (made by re/gen_charnames.py)."""
    try: d = json.loads(Path(__file__).with_name("charnames.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return {k: n for n, l in d.items() for k in l}


def plain_name(n):
    """“NHM_Caliburn_Soldiers_OneHandSword_6_1” -> “Caliburn Soldiers One Hand Sword 6 1”."""
    n = re.sub(r"^(N?[HD][HM]?[MWK]|NHM|NHW|PHM|PHW|CD)_", "", n or "", flags=re.I)
    n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n.replace("Unique_", ""))
    return re.sub(r"[\s_]+", " ", n).strip() or "Somebody"


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, path)


def _same(path, data):
    try:
        if os.path.getsize(path) != len(data): return False
        with open(path, "rb") as f: return f.read() == data
    except OSError: return False
