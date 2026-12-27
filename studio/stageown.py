"""The animations the user brought along (CONTRACT.md 6z): kept as they are in <data>\\stage, fitted to whoever uses them, and
written as files of the game for the mod "Crimson Dialogue Cutscenes". EXPERIMENTAL.

    <data>\\stage\\animations.json          [{"id", "name", "file", "take", "seconds", "added"}]
    <data>\\stage\\<number>.fbx ...         the file as it was given; several animations of one file share it

In a change such an animation is called "own/<id>"; in the game's folders "<the body's folder>/02_mission/cdb_own_<id>".
"""
import hashlib
import json
import os
import re
import threading
import time

import motionfiles
import stagefit
import stageio
from motionfiles import MotionError
from stageio import StageError

OWN = re.compile(r"(character/motion/[\w/]+)/02_mission/cdb_own_([0-9a-f]{12})")
KINDS = (".fbx", ".glb", ".gltf", ".bvh", ".paa")
MAX_BYTES, MAX_TAKES, MAX_OWN = 120 * 1024 * 1024, 40, 500


class Own:
    def __init__(self, files, folder):
        self.files, self.folder = files, folder
        self._lock = threading.RLock()

    # ---- the list

    def list(self):
        try:
            with open(os.path.join(self.folder, "animations.json"), encoding="utf-8") as f: return json.load(f)["animations"]
        except FileNotFoundError: return []
        except (OSError, ValueError, KeyError, TypeError) as x: raise MotionError("The list of your animations cannot be read (%s)." % x) from None

    def _save(self, row):
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, "animations.json")
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f: json.dump({"version": 1, "animations": row}, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)

    def add(self, name, data):
        """Every animation in the file that can be fitted: their entries."""
        name = re.sub(r"[\x00-\x1f]", "", os.path.basename(str(name or "").replace("\\", "/")))[:120]
        ext = os.path.splitext(name)[1].lower()
        if ext not in KINDS: raise MotionError("Use a .fbx, .glb, .gltf, .bvh or .paa file.")
        if not data: raise MotionError("The file is empty.")
        if len(data) > MAX_BYTES: raise MotionError("The file is larger than %d MB." % (MAX_BYTES >> 20))
        digest = hashlib.sha1(data).hexdigest()
        if ext == ".paa": found = [("", self._game(data).seconds)]
        else:
            found, why = [], None
            for t in motionfiles.read(data, name)[:MAX_TAKES]:
                try: stagefit.roles(t.names, t.parents); found.append((t.name, t.seconds))
                except MotionError as x: why = why or x; found.append(None)
            if not any(found): raise why
        with self._lock:
            row, new, title = self.list(), [], os.path.splitext(name)[0]
            for i, x in enumerate(found):
                if not x: continue
                own = hashlib.sha1(("%s %d" % (digest, i)).encode()).hexdigest()[:12]
                old = next((e for e in row if e["id"] == own), None)
                if old: new.append(old); continue
                many = sum(1 for y in found if y) > 1
                new.append({"id": own, "name": ("%s: %s" % (title, x[0] or i + 1) if many else title)[:120], "file": digest[:16] + ext, "take": i, "seconds": round(x[1], 2), "added": time.strftime("%Y-%m-%d %H:%M")})
                row.append(new[-1])
            if len(row) > MAX_OWN: raise MotionError("There are already %d animations of yours. Take some away first." % MAX_OWN)
            os.makedirs(self.folder, exist_ok=True)
            path = os.path.join(self.folder, digest[:16] + ext)
            with open(path + ".tmp", "wb") as f: f.write(data)
            os.replace(path + ".tmp", path)
            self._save(row)
        return new

    def remove(self, own):
        with self._lock:
            row = self.list(); e = next((x for x in row if x["id"] == own), None)
            if e is None: raise MotionError("This animation is not in your list.")
            row.remove(e); self._save(row)
            if not any(x["file"] == e["file"] for x in row):
                try: os.remove(os.path.join(self.folder, e["file"]))
                except OSError: pass

    # ---- along with a shared pack

    def pack_up(self, ids):
        """([their entries], {file name: bytes}) of these animations; one that is gone is left out."""
        row, files = [], {}
        for e in self.list():
            if e["id"] not in ids: continue
            try:
                with open(os.path.join(self.folder, e["file"]), "rb") as f: files[e["file"]] = f.read()
            except OSError: continue
            row.append({k: e[k] for k in ("id", "name", "file", "take", "seconds")})
        return row, files

    def unpack(self, entries, src):
        """Takes in the animations of an imported pack (src: packs._Source). They are read like files the user adds, so only what
        really is an animation comes in, under the same number as before."""
        for f in sorted({str(e.get("file") or "") for e in entries}):
            m = re.fullmatch(r"[0-9a-f]{16}(\.[a-z]+)", f)
            if not m or m.group(1) not in KINDS or (src.size("motions/" + f) or MAX_BYTES + 1) > MAX_BYTES: continue
            names = [str(e.get("name") or "") for e in entries if e.get("file") == f]
            try: self.add(re.sub(r"[\\/:*?\"<>|]", " ", names[0].split(": ")[0])[:100] + m.group(1), src.read("motions/" + f))
            except (MotionError, StageError): continue                    # (the change then says that it is missing)

    # ---- on a body

    def path(self, file, key):
        """What the animation "own/<id>" is called in the game's folders on this character's body."""
        m = re.fullmatch(r"own/([0-9a-f]{12})", file)
        if not m: return file
        if not any(e["id"] == m.group(1) for e in self.list()): raise StageError("this animation is not among yours any more.")
        return "%s02_mission/cdb_own_%s" % (self.files.motion_folder(self.files.person(key)["skeleton"]), m.group(1))

    def _game(self, data):
        c = stageio.read_paa(data)
        if len(c.tracks) < 20: raise MotionError("This .paa is not the movement of a whole person.")
        return c

    def clip(self, path):
        m = OWN.fullmatch(re.sub(r"\.paa$", "", path))
        if not m: return self.files.clip(path)
        e = next((x for x in self.list() if x["id"] == m.group(2)), None)
        if e is None: raise StageError("this animation is not among yours any more.")
        return self.files.kept(("own", m.group(1), m.group(2)), lambda: self._fitted(e, m.group(1) + "/"), 200)

    def _fitted(self, e, folder):
        rig = self.files.rig(folder)
        sk = self.files.skeleton(rig)
        try:
            with open(os.path.join(self.folder, e["file"]), "rb") as f: data = f.read()
        except OSError: raise StageError("the file of this animation is gone from the Studio's data folder.") from None
        try:
            if e["file"].endswith(".paa"):
                c = self._game(data)
                src = c.skeleton.lower().lstrip("/")
                if not src or src == rig or self.files.find(src) is None: return c
                take = stagefit.take_of(c, self.files.skeleton(src), e["name"])
            else: take = motionfiles.read(data, e["file"])[e["take"]]
            usual = self.files.standing(folder)
            return stagefit.fit(take, sk, usual and self.files.clip(usual))
        except (MotionError, IndexError) as x: raise StageError(str(x)) from None

    def game_files(self, path):
        """{path in the game: bytes} of one of the user's animations."""
        path = re.sub(r"\.paa$", "", path); c = self.clip(path); sk = self.files.skeleton(self.files.rig(OWN.fullmatch(path).group(1) + "/"))
        return {path + ".paa": stagefit.paa(c, sk), path.replace("character/motion/", "actionchart/bin__/animmeta/", 1) + ".paa_metabin": stagefit.metabin(c.seconds)}
