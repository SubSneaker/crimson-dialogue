r"""Packs: the line library and everything made with it, in three tiers.

    Game       the game's own voice lines (the line database, read only; not a pack)
    CDBanter   packs that ship inside the CDBanter mod, made by its author. They live in the mod-package folder
               (Settings "packsDir", default <program folder>\..\packs) and are read only, unless "author mode" is on
               in Settings (for the person who makes the CDBanter mod package).
    Yours      everything you make or import, in <data>\packs\<pack id>\. New lines and dialogues go into the
               default pack "My lines" unless you pick another one.

A pack is a folder (the pack format, also what a shared .zip holds):

    <pack id>\pack.json                 {"format": 1, "id", "name", "author", "description",
                                         "lines": [...], "conversations": [...], "areas": [...], "rotations": [...],
                                         "cutscenes": [...]}     (only when the pack changes cutscenes, see cutscenes.py)
    <pack id>\sounds\<line id>.wav      each line as an ordinary WAV, for listening in the browser
    <pack id>\game\<voice>_<lineKey>.wem   each line as the file the game plays (see recordings.write_game_file)
    <pack id>\originals\...             the files you uploaded (yours only; never exported)
    <pack id>\motions\...               only in a shared .zip: the animations of its maker that its cutscenes use ("animations")

A line in "lines": {"id": "rec_<hex>", "name", "speaker": "Kliff" | "Damian" | "Oongka" | "heard" (with "person"), "voice": "cdb_<speaker>",
"lineKey": "u<hex>", "durationMs", "captionLanguage", "captions": {language: text}, "autoTranslated": [languages],
"loudness": {...}}. Conversations, drawn areas and rotations have the shapes of convs.py (a rotation with its
`members`). Ids are unique across all packs; the game file name <voice>_<lineKey> too (both mod folders end up
in the same game folder).

<data>\library.json keeps what is yours but not part of any pack: which packs are switched off ("off"), the order
of your packs, the default settings for automatic play ("defaults"), and the note of the one-time move from the
older layout ("migrated"). A switched-off pack sends nothing to the game.
"""
import contextlib
import copy
import datetime
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile

import convs as convs_mod
from convs import (AREA_ID_RE, ID_RE, PACK_ID_RE, ROT_ID_RE, ReadOnlyError, ValidationError, area_refs,
                   clean, clean_area, clean_rotation, jcopy, write_json_atomic)

HERE = os.path.dirname(os.path.abspath(__file__))
FORMAT = 1
TIERS = ("game", "cdbanter", "yours")
TIER_NAMES = {"game": "Game", "cdbanter": "Original Pack", "yours": "Yours"}
TIER_HELP = {"game": "The game's own voice lines.",
             "cdbanter": "Lines and dialogues of the Crimson Dialogue Original Pack, the content pack made for the mod.",
             "yours": "Everything you made or added yourself."}
DEFAULT_PACK_ID = "my_lines"
DEFAULT_PACK_NAME = "My lines"
PACK_FILE = "pack.json"
STATE_FILE = "library.json"
DEFAULT_MOD_DIR = os.path.normpath(os.path.join(HERE, "..", "packs"))
ITEM_KINDS = ("conversations", "areas", "rotations")
CUTSCENES = "cutscenes"                # changes to the game's cutscenes; read and written by cutscenes.py, not by convs.Store
STUDIO_ONLY = ("createdMs", "updatedMs", "pack", "tier")
LINE_FIELDS = ("id", "name", "speaker", "person", "voice", "lineKey", "durationMs", "captionLanguage", "captions",
               "autoTranslated", "loudness", "noSound")      # noSound: only written so far, no voice yet
MAX_TOTAL_BYTES = 4 * 1024 ** 3        # a whole pack, unpacked
MAX_SOUND_BYTES = 64 * 1024 ** 2       # one sound file (a minute of speech is about 6 MB)
MAX_LINES = 5000
READ_ONLY_MSG = ("This belongs to the Original Pack, which only its maker changes. Make your own copy to change it "
                 "(or, if you make the Original Pack, switch on author mode in Settings).")


class PackError(Exception):
    """A problem to show as it is (plain words)."""


class PackNotFound(PackError):
    pass


def _now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    return (s or "pack")[:32]


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1)


def _stamp(st):
    """What tells a file's versions apart: its time, size and file id (a file replaced as a whole, as every pack file
    is written, gets a new id even when its time and size stay the same)."""
    return (st.st_mtime_ns, st.st_size, st.st_ino)


class Library:
    """Every pack of the two tiers that are packs (CDBanter, Yours), their switches, and the default settings."""

    def __init__(self, data_dir, mod_dir=None, author_mode=None):
        self.data_dir = data_dir
        self.user_root = os.path.join(data_dir, "packs")
        self._mod_dir = mod_dir
        self.author_mode = author_mode if callable(author_mode) else (lambda: bool(author_mode))
        self.state_path = os.path.join(data_dir, STATE_FILE)
        self.lock = threading.RLock()
        self.motions = None                    # the user's own animations (stageown.Own), set by the 3D stage: they travel with a shared pack
        self._cache = {}
        self.problems = []
        # web tool 0.4.0: what is worked out from the packs is kept until a pack file or library.json changes. Every
        # write through the library counts up `_gen` (two writes within one tick of the clock can leave a file's time
        # and size as they were); a change made outside the studio (a script) is seen from the files' stamps.
        self._gen = 0
        self._pin = threading.local()
        self._state_cache = None
        self._memo = {}

    def _changed(self, folder=None):
        """Something was written through the library: what was read or worked out before is not used again."""
        with self.lock:
            self._gen += 1
            if folder is not None:
                self._cache.pop(folder, None)
            self._memo.clear()

    @contextlib.contextmanager
    def pinned(self):
        """Inside it, this thread reads which packs there are (a listing of the folders, a look at every pack file and
        at library.json) once, not on every question about a pack: lists of lines ask once per line, and with a few
        hundred lines that took half a second (web tool 0.4.0). A write through the library, in any thread, makes it
        read them again, so nothing written is missed. Use it around reading, not around read-change-write (a change
        made outside the studio in between would be written over)."""
        tl = self._pin
        tl.depth = getattr(tl, "depth", 0) + 1
        try:
            yield self
        finally:
            tl.depth -= 1
            if not tl.depth:
                tl.snap = None

    # ---------------------------------------------------------------- where
    @property
    def mod_root(self):
        d = self._mod_dir() if callable(self._mod_dir) else self._mod_dir
        return os.path.normpath(d or DEFAULT_MOD_DIR)

    def roots(self):
        return [("cdbanter", self.mod_root), ("yours", self.user_root)]

    # ---------------------------------------------------------------- library.json
    def _state_raw(self):
        """(library.json's stamp, what it holds as read), kept until the file changes. Never change it in place."""
        try:
            stamp = _stamp(os.stat(self.state_path))
        except OSError:
            stamp = None
        hit = self._state_cache
        if hit is not None and stamp is not None and hit[0] == stamp:
            return hit
        try:
            with open(self.state_path, encoding="utf-8-sig") as f:
                s = json.load(f)
        except (OSError, ValueError):
            s = {}
        hit = (stamp, s if isinstance(s, dict) else {})
        self._state_cache = hit
        return hit

    def state(self):
        s = jcopy(self._state_raw()[1])
        s.setdefault("format", FORMAT)
        s["off"] = [x for x in s.get("off") or [] if isinstance(x, str)]
        s["order"] = [x for x in s.get("order") or [] if isinstance(x, str)]
        s["defaults"] = s.get("defaults") if isinstance(s.get("defaults"), dict) else {}
        return s

    def _save_state(self, s):
        os.makedirs(self.data_dir, exist_ok=True)
        write_json_atomic(self.state_path, s)
        self._state_cache = None
        self._changed()

    def exists(self):
        return os.path.isfile(self.state_path)

    def defaults(self):
        return dict(self.state()["defaults"])

    def set_defaults(self, d):
        with self.lock:
            s = self.state()
            if s["defaults"] != d:
                s["defaults"] = dict(d)
                self._save_state(s)

    # ---------------------------------------------------------------- reading packs
    def _read_folder(self, folder):
        return self._read_folder_stamped(folder)[1]

    def _read_folder_stamped(self, folder):
        """(the pack file's stamp, its data as read). The data is kept until the file changes and is never changed in
        place: whoever changes it changes a copy (jcopy)."""
        p = os.path.join(folder, PACK_FILE)
        stamp = _stamp(os.stat(p))
        hit = self._cache.get(folder)
        if hit and hit[0] == stamp:
            return hit
        with open(p, encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("pack.json is not an object")
        hit = (stamp, data)
        self._cache[folder] = hit
        return hit

    def _listing(self):
        """Which packs there are, in order: [(id, tier, folder, data as read)] - the CDBanter packs (by id), then yours
        (the default one first, then in the order they were made). A pack whose id is already taken by an earlier one,
        or whose pack.json cannot be read, is left out and listed in self.problems. Nothing is copied here (web tool
        0.8.0: folder_for, ids and get used to deep-copy every pack, and they are asked once per line or dialogue - the
        Packs tab's install status took about 5 s with 175 custom lines)."""
        return self._snap()[1]

    def _snap(self):
        """(key, _listing). The key names this exact state of every pack file and of library.json, and the count of
        writes made through the library, so what is worked out from them can be kept under it (_kept). Inside pinned()
        the folders are read once."""
        tl = self._pin
        pinned = getattr(tl, "depth", 0) > 0
        if pinned:
            snap = getattr(tl, "snap", None)
            if snap is not None and snap[0] == self._gen:
                return snap[1], snap[2]
        gen = self._gen
        key, out = self._read_listing()
        key = (gen,) + key
        if pinned:
            tl.snap = (gen, key, out)
        return key, out

    def _read_listing(self):
        with self.lock:
            problems, out, seen, stamps = [], [], set(), []
            state_stamp, state_raw = self._state_raw()
            state = {"order": [x for x in state_raw.get("order") or [] if isinstance(x, str)]}
            for tier, root in self.roots():
                try:
                    names = sorted(os.listdir(root))
                except OSError:
                    continue
                found = []
                for n in names:
                    full = os.path.join(root, n)
                    if not PACK_ID_RE.match(n) or not os.path.isfile(os.path.join(full, PACK_FILE)):
                        continue
                    try:
                        stamp, data = self._read_folder_stamped(full)
                    except (OSError, ValueError) as ex:
                        problems.append(f"The pack in {full} could not be read ({ex.__class__.__name__}).")
                        stamps.append((tier, n, None))
                        continue
                    stamps.append((tier, n, stamp))
                    if n in seen:
                        problems.append(f"The pack “{data.get('name') or n}” in {full} has the same id as a pack of the Original Pack "
                                        "pack and is not used. Import it again and choose “keep both”.")
                        continue
                    seen.add(n)
                    found.append((n, tier, full, data))
                if tier == "yours":
                    rank = {pid: i for i, pid in enumerate(state["order"])}
                    found.sort(key=lambda e: (e[0] != DEFAULT_PACK_ID, rank.get(e[0], len(rank)), e[0]))
                out += found
            self.problems = problems
            return (state_stamp, tuple(stamps)), out

    @staticmethod
    def _full(entry):
        """One pack of _listing, fully (a deep copy the caller may change)."""
        n, tier, full, data = entry
        p = jcopy(data)
        p.update(id=n, tier=tier, folder=full)
        p["name"] = str(p.get("name") or n)
        for k in ("author", "description"):
            p[k] = str(p.get(k) or "")
        for k in ("lines",) + ITEM_KINDS + (CUTSCENES,):
            p[k] = [x for x in p.get(k) or [] if isinstance(x, dict)] if isinstance(p.get(k), list) else []
        return p

    def packs(self):
        """Every pack, fully (deep copies), in the order of _listing (problems in self.problems)."""
        with self.lock:
            return [self._full(e) for e in self._listing()]

    def get(self, pid):
        with self.lock:
            e = next((e for e in self._listing() if e[0] == pid), None)
            return self._full(e) if e else None

    def ids(self):
        return [e[0] for e in self._listing()]

    def writable(self, pack_or_id):
        if isinstance(pack_or_id, str):        # by id: only its tier is needed, nothing is copied
            e = next((e for e in self._listing() if e[0] == pack_or_id), None)
            return bool(e) and (e[1] == "yours" or bool(self.author_mode()))
        p = pack_or_id
        return bool(p) and (p["tier"] == "yours" or bool(self.author_mode()))

    def _off(self):
        return {x for x in self._state_raw()[1].get("off") or [] if isinstance(x, str)}

    def is_on(self, pid):
        return pid not in self._off()

    def on_ids(self):
        off = self._off()
        return [e[0] for e in self._listing() if e[0] not in off]

    def set_on(self, pid, on):
        with self.lock:
            if not self.get(pid):
                raise PackNotFound("This pack no longer exists.")
            s = self.state()
            off = [x for x in s["off"] if x != pid] + ([] if on else [pid])
            if off != s["off"]:
                s["off"] = off
                self._save_state(s)
            return on

    def facts(self):
        """{pack id: {"name", "tier", "on", "readOnly"}} of every pack, read once (for long lists of lines)."""
        off = self._off()
        author = bool(self.author_mode())
        return {n: {"name": str(data.get("name") or n), "tier": tier, "on": n not in off,
                    "readOnly": not (tier == "yours" or author)} for n, tier, _folder, data in self._listing()}

    def summary(self, p):
        """A pack as lists show it."""
        return {"id": p["id"], "name": p["name"], "author": p["author"], "description": p["description"],
                "tier": p["tier"], "tierName": TIER_NAMES[p["tier"]], "on": self.is_on(p["id"]),
                "readOnly": not self.writable(p), "isDefault": p["id"] == DEFAULT_PACK_ID and p["tier"] == "yours",
                "counts": {k: len(p[k]) for k in ("lines",) + ITEM_KINDS + (CUTSCENES,)}}

    def summaries(self):
        """Every pack as lists show it, the same as summary() gives for each, without copying what is in the packs."""
        with self.pinned():
            off, author = self._off(), bool(self.author_mode())
            out = []
            for n, tier, _folder, data in self._listing():
                out.append({"id": n, "name": str(data.get("name") or n), "author": str(data.get("author") or ""),
                            "description": str(data.get("description") or ""), "tier": tier,
                            "tierName": TIER_NAMES[tier], "on": n not in off, "readOnly": not (tier == "yours" or author),
                            "isDefault": n == DEFAULT_PACK_ID and tier == "yours",
                            "counts": {k: len(self._items(data, k)) for k in ("lines",) + ITEM_KINDS + (CUTSCENES,)}})
            return out

    def listing(self):
        return {"packs": self.summaries(), "problems": list(self.problems), "defaultPack": DEFAULT_PACK_ID,
                "authorMode": bool(self.author_mode()), "modFolder": self.mod_root, "tiers": [
                    {"id": t, "name": TIER_NAMES[t], "help": TIER_HELP[t]} for t in TIERS]}

    def version(self):
        parts = []
        for tier, root in self.roots():
            try:
                names = sorted(os.listdir(root))
            except OSError:
                continue
            for n in names:
                try:
                    st = os.stat(os.path.join(root, n, PACK_FILE))
                    parts.append(f"{tier}/{n}:{st.st_mtime_ns}:{st.st_size}:{st.st_ino}")
                except OSError:
                    pass
        try:
            st = os.stat(self.state_path)
            parts.append(f"state:{st.st_mtime_ns}:{st.st_size}:{st.st_ino}")
        except OSError:
            pass
        import hashlib
        return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]

    # ---------------------------------------------------------------- writing packs
    def _write_folder(self, folder, data):
        os.makedirs(folder, exist_ok=True)
        out = {"format": FORMAT, "id": os.path.basename(folder), "name": data.get("name") or os.path.basename(folder),
               "author": data.get("author") or "", "description": data.get("description") or ""}
        for k in ("lines",) + ITEM_KINDS:
            out[k] = [{kk: vv for kk, vv in x.items() if kk not in ("pack", "tier")} for x in data.get(k) or []]
        if data.get(CUTSCENES):
            out[CUTSCENES] = [{kk: vv for kk, vv in x.items() if kk != "pack"} for x in data[CUTSCENES]]
        write_json_atomic(os.path.join(folder, PACK_FILE), out)
        self._changed(folder)

    def update(self, pid, fn):
        """Change one pack: fn(data) changes the pack's data (as stored) in place. Refused for a pack you may not
        change. Returns what fn returned."""
        with self.lock:
            e = next((e for e in self._listing() if e[0] == pid), None)     # (nothing else of the pack is copied)
            if not e:
                raise PackNotFound("This pack no longer exists.")
            if not (e[1] == "yours" or bool(self.author_mode())):
                raise ReadOnlyError(READ_ONLY_MSG)
            data = jcopy(self._read_folder(e[2]))
            for k in ("lines",) + ITEM_KINDS:
                if not isinstance(data.get(k), list):
                    data[k] = []
            res = fn(data)
            self._write_folder(e[2], data)
            return res

    def folder_for(self, pid):
        e = next((e for e in self._listing() if e[0] == pid), None)
        if not e:
            raise PackNotFound("This pack no longer exists.")
        return e[2]

    def _free_id(self, want, taken=None):
        taken = set(self.ids()) | {"x"} | set(taken or ())
        base = want if PACK_ID_RE.match(want) else slug(want)
        pid, n = base, 2
        while pid in taken or os.path.exists(os.path.join(self.user_root, pid)):
            pid = f"{base[:36]}_{n}"
            n += 1
        return pid

    def create_pack(self, name, tier="yours", pid=None, author="", description=""):
        name = str(name or "").strip()
        if not name or len(name) > 80:
            raise PackError("A pack needs a name of 1 to 80 characters.")
        if tier not in ("yours", "cdbanter"):
            raise PackError("A pack is either yours or part of the Original Pack.")
        if tier == "cdbanter" and not self.author_mode():
            raise ReadOnlyError("Only with author mode on (Settings) can packs be added to the Original Pack.")
        with self.lock:
            pid = self._free_id(pid or slug(name))
            root = self.user_root if tier == "yours" else self.mod_root
            self._write_folder(os.path.join(root, pid), {"name": name, "author": str(author or "")[:80],
                                                        "description": str(description or "")[:2000]})
            if tier == "yours":
                s = self.state()
                if pid not in s["order"]:
                    s["order"].append(pid)
                    self._save_state(s)
            return self.get(pid)

    def ensure_default(self):
        with self.lock:
            p = self.get(DEFAULT_PACK_ID)
            if p and p["tier"] == "yours":
                return p
            folder = os.path.join(self.user_root, DEFAULT_PACK_ID)
            if not os.path.isfile(os.path.join(folder, PACK_FILE)):
                self._write_folder(folder, {"name": DEFAULT_PACK_NAME, "description": "Your own lines and dialogues."})
            return self.get(DEFAULT_PACK_ID)

    def edit_pack(self, pid, changes):
        changes = changes or {}
        p = self.get(pid)
        if not p:
            raise PackNotFound("This pack no longer exists.")
        if "on" in changes:
            self.set_on(pid, bool(changes["on"]))
        meta = {k: changes[k] for k in ("name", "author", "description") if k in changes}
        if meta:
            if "name" in meta:
                meta["name"] = str(meta["name"] or "").strip()
                if not meta["name"] or len(meta["name"]) > 80:
                    raise PackError("A pack needs a name of 1 to 80 characters.")
            if len(str(meta.get("author") or "")) > 80:
                raise PackError("The author can be up to 80 characters.")
            if len(str(meta.get("description") or "")) > 2000:
                raise PackError("The description can be up to 2000 characters.")
            self.update(pid, lambda d: d.update({k: str(v or "") for k, v in meta.items()}))
        return self.summary(self.get(pid))

    def delete_pack(self, pid):
        with self.lock:
            p = self.get(pid)
            if not p:
                raise PackNotFound("This pack no longer exists.")
            if p["tier"] == "yours" and pid == DEFAULT_PACK_ID:
                raise PackError("“My lines” is where new things go, so it cannot be deleted. Empty it instead.")
            if not self.writable(p):
                raise ReadOnlyError(READ_ONLY_MSG)
            shutil.rmtree(p["folder"])
            self._changed(p["folder"])
            s = self.state()
            s["off"] = [x for x in s["off"] if x != pid]
            s["order"] = [x for x in s["order"] if x != pid]
            self._save_state(s)
            return True

    def resolve(self, value, create=True):
        """A pack id from what a page, script or older pack file says: nothing or "main" -> the default pack; a pack id
        or a pack name -> that pack; any other name -> a new pack of yours with that name (made now unless
        create=False)."""
        v = str(value or "").strip()
        if not v or v.lower() == "main":
            if create:
                self.ensure_default()
            return DEFAULT_PACK_ID
        ps = [(n, str(data.get("name") or n)) for n, _tier, _folder, data in self._listing()]
        for n, _name in ps:
            if n == v:
                return n
        for n, name in ps:
            if name.lower() == v.lower():
                return n
        if not create:
            return self._free_id(slug(v))
        return self.create_pack(v[:80])["id"]

    # ---------------------------------------------------------------- everything in one list
    @staticmethod
    def _items(p, k):
        """The entries of one part of a pack as read (the same that _full keeps)."""
        v = p.get(k)
        return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []

    def _kept(self, what, make):
        """(key, make(listing)), worked out once per state of the pack files and library.json (see _snap; web tool
        0.9.0). What is kept is shared: never change it, change a copy (jcopy)."""
        key, entries = self._snap()
        hit = self._memo.get(what)
        if hit is not None and hit[0] == key:
            return hit
        hit = (key, make(entries))
        with self.lock:
            if key[0] == self._gen:           # nothing was written meanwhile
                self._memo[what] = hit
        return hit

    def merged_kept(self):
        """(key, every pack's conversations, areas and rotations in one list, each with "pack", and the defaults), as
        kept: never change it."""
        def make(entries):
            d = self._state_raw()[1].get("defaults")
            data = {"contract": convs_mod.CONTRACT, "defaults": jcopy(d) if isinstance(d, dict) else {},
                    "areas": [], "rotations": [], "conversations": []}
            for n, _tier, _folder, p in entries:
                for k in ITEM_KINDS:
                    data[k] += [dict(x, pack=n) for x in self._items(p, k)]
            return data
        return self._kept("merged", make)

    def merged(self):
        """Every pack's conversations, areas and rotations in one list, each with "pack" (the caller's own copy)."""
        return jcopy(self.merged_kept()[1])

    def lines_kept(self):
        """(key, every line of every pack, each with "pack" and "tier"), as kept: never change it."""
        return self._kept("lines", lambda entries: [dict(x, pack=n, tier=tier) for n, tier, _folder, p in entries
                                                    for x in self._items(p, "lines")])

    def lines(self):
        """Every line of every pack, each with "pack" and "tier" (the caller's own copy)."""
        return jcopy(self.lines_kept()[1])

    def line_file(self, rec, kind):
        import recordings
        folder = self.folder_for(rec.get("pack") or DEFAULT_PACK_ID)
        return line_file(folder, kind, rec, recordings)

    # ---------------------------------------------------------------- export
    def export_data(self, pid):
        p = self.get(pid)
        if not p:
            raise PackNotFound("This pack no longer exists.")
        return export_data(p)

    def export_zip(self, pid):
        """-> (file name, bytes of the .zip): one folder named after the pack with pack.json, sounds\\ and game\\.
        Nothing that tells about this PC: no folders, no uploaded originals, no times."""
        import recordings
        p = self.get(pid)
        if not p:
            raise PackNotFound("This pack no longer exists.")
        data = export_data(p)
        animations = {}
        used = own_animations(data.get(CUTSCENES))
        if used and self.motions is not None:
            data["animations"], animations = self.motions.pack_up(used)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            def put(name, payload):
                zi = zipfile.ZipInfo(f"{pid}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, payload)
            put(PACK_FILE, _dump(data).encode("utf-8"))
            for rec in data["lines"]:
                if rec.get("noSound"):
                    continue              # only written so far: nothing to listen to yet
                for kind in ("preview", "game"):
                    src = line_file(p["folder"], kind, rec, recordings)
                    try:
                        with open(src, "rb") as f:
                            payload = f.read()
                    except OSError:
                        raise PackError(f"The sound of the line “{rec.get('name') or rec['id']}” is missing from the "
                                        "pack's folder, so the pack cannot be shared. Delete that line and add it again.")
                    put(os.path.relpath(src, p["folder"]).replace(os.sep, "/"), payload)
            for name, payload in animations.items():
                put("motions/" + name, payload)
        return f"{pid}.zip", buf.getvalue()

    # ---------------------------------------------------------------- import
    def import_pack(self, source, spec, mode=None, tier="yours", dry_run=False):
        """Bring in a pack from a .zip (bytes or a file path) or a pack folder. Everything is checked first; nothing is
        written when something is wrong (PackError with every problem in words). When a pack with the same id already
        exists and `mode` is not given, nothing is written either and the report says so ("needsChoice"): then call
        again with mode "replace" (the old one goes, its things keep their ids) or "keep" (both stay; the new one
        gets another id). Ids of lines, conversations, areas and rotations that another pack already uses are changed
        in the new pack (and every reference to them inside it). Returns a report."""
        if tier not in ("yours", "cdbanter"):
            raise PackError("A pack is either yours or part of the Original Pack.")
        if tier == "cdbanter" and not self.author_mode():
            raise ReadOnlyError("Only with author mode on (Settings) can packs be added to the Original Pack.")
        src = read_source(source)
        try:
            with self.lock:
                return self._import(src, spec, mode, tier, dry_run)
        finally:
            src.close()

    def _renumber_and_check(self, data, spec, pid, new_id, replace):
        """Give the new pack's things ids nobody else uses (see renumber) and check its conversations and rotations
        against everything that exists. PackError with every problem in words. -> what was renamed."""
        others = [p for p in self.packs() if p["id"] != replace]
        taken = {"conversations": set(), "areas": set(), "rotations": set(), "lineIds": set(), "lineKeys": set()}
        for p in others:
            taken["conversations"] |= {x.get("id") for x in p["conversations"]}
            taken["areas"] |= {x.get("id") for x in p["areas"]}
            taken["rotations"] |= {x.get("id") for x in p["rotations"]}
            taken["lineIds"] |= {x.get("id") for x in p["lines"]}
            taken["lineKeys"] |= {x.get("lineKey") for x in p["lines"]}
        other_keys = set(taken["lineKeys"])
        renamed = renumber(data, taken, old_pack=pid, new_pack=new_id)
        all_packs = {p["id"] for p in others} | {new_id}
        all_convs = taken["conversations"] | {c["id"] for c in data["conversations"]}
        all_areas = [a for p in others for a in p["areas"]] + data["areas"]
        all_rots = [r for p in others for r in p["rotations"]] + data["rotations"]
        known = convs_mod.Store.known_from(all_areas, all_rots, [{"id": c} for c in all_convs], all_packs,
                                           other_keys | {x["lineKey"] for x in data["lines"]})
        errs = []
        for r in data["rotations"]:
            try:
                clean_rotation(r, spec, known)
            except ValidationError as ex:
                errs += [f"Rotation “{r.get('name') or r.get('id')}”: {v}" for v in ex.errors.values()]
        for c in data["conversations"]:
            try:
                clean(c, spec, known)
            except ValidationError as ex:
                errs += [f"Dialogue “{c.get('name') or c.get('id')}”: {v}" for v in ex.errors.values()]
        if errs:
            raise PackError("This pack cannot be added:\n- " + "\n- ".join(errs))
        return renamed

    def _import(self, src, spec, mode, tier, dry_run):
        data, problems, warnings = check_pack_data(src, spec)
        pid = data.get("id") if isinstance(data, dict) else None
        existing = self.get(pid) if pid else None
        report = {"pack": {"id": pid, "name": (data or {}).get("name"), "author": (data or {}).get("author", ""),
                           "description": (data or {}).get("description", ""),
                           "counts": {k: len((data or {}).get(k) or []) for k in ("lines",) + ITEM_KINDS + (CUTSCENES,)}},
                  "problems": problems, "warnings": warnings, "exists": bool(existing),
                  "existing": self.summary(existing) if existing else None,
                  "canReplace": bool(existing) and existing["tier"] == tier and self.writable(existing),
                  "needsChoice": False, "imported": False, "renamed": {}}
        if problems:
            raise PackError("This pack cannot be added:\n- " + "\n- ".join(problems))
        if existing and mode == "replace" and not report["canReplace"]:
            raise PackError(f"There is already a pack “{existing['name']}” with this id in "
                            f"{TIER_NAMES[existing['tier']]}, and it cannot be replaced. Choose “keep both”.")
        if existing and mode not in ("replace", "keep"):
            # everything is checked before the question, so the answer cannot lead to a refusal
            self._renumber_and_check(copy.deepcopy(data), spec, pid, self._free_id(pid), None)
            report["needsChoice"] = True
            return report
        replace = existing["id"] if existing and mode == "replace" else None
        new_id = pid
        if existing and mode == "keep":
            new_id = self._free_id(pid)
            data["name"] = f"{data['name']} (2)"[:80]
        renamed = self._renumber_and_check(data, spec, pid, new_id, replace)
        report["renamed"] = renamed
        report["pack"]["id"] = new_id
        report["pack"]["name"] = data["name"]
        import recordings
        if dry_run:
            return report
        root = self.user_root if tier == "yours" else self.mod_root
        os.makedirs(root, exist_ok=True)
        work = os.path.join(root, f".incoming-{secrets.token_hex(4)}")
        try:
            os.makedirs(work)
            now = int(time.time() * 1000)
            for k in ITEM_KINDS:
                for x in data[k]:
                    x["createdMs"] = x["updatedMs"] = now
            for rec in data["lines"]:
                rec["addedAt"] = _now_iso()
                for kind, rel in rec["_files"].items():
                    dst = line_file(work, kind, rec, recordings)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst, "wb") as f:
                        f.write(src.read(rel))
                rec.pop("_files", None)
            if data.get("animations") and self.motions is not None:
                self.motions.unpack(data["animations"], src)
            self._write_folder(work, data)
            final = os.path.join(root, new_id)
            old = None
            if replace:
                old = os.path.join(os.path.dirname(existing["folder"]), f".old-{secrets.token_hex(4)}")
                os.replace(existing["folder"], old)
                self._changed(existing["folder"])
            os.replace(work, final)
            self._changed(final)
            work = None
            if old:
                shutil.rmtree(old, ignore_errors=True)
        finally:
            if work and os.path.isdir(work):
                shutil.rmtree(work, ignore_errors=True)
        if tier == "yours":
            s = self.state()
            if new_id not in s["order"]:
                s["order"].append(new_id)
                self._save_state(s)
        report["imported"] = True
        report["pack"] = self.summary(self.get(new_id))
        return report


# ---------------------------------------------------------------------------------------------- pack files
def line_file(folder, kind, rec, recordings):
    if kind == "preview":
        return os.path.join(folder, "sounds", rec["id"] + ".wav")
    if kind == "game":
        return os.path.join(folder, "game", recordings.game_file_name(rec))
    if kind == "original":
        return os.path.join(folder, "originals", rec["id"] + "." + str(rec.get("sourceExt") or "bin"))
    raise ValueError(kind)


def export_data(p):
    out = {"format": FORMAT, "id": p["id"], "name": p["name"], "author": p.get("author", ""),
           "description": p.get("description", "")}
    out["lines"] = [{k: copy.deepcopy(x[k]) for k in LINE_FIELDS if k in x} for x in p["lines"]]
    for k in ITEM_KINDS:
        out[k] = [{kk: copy.deepcopy(vv) for kk, vv in x.items() if kk not in STUDIO_ONLY} for x in p[k]]
    if p.get(CUTSCENES):
        out[CUTSCENES] = [{k: copy.deepcopy(x[k]) for k in ("id", "on", "changes") if k in x} for x in p[CUTSCENES]]
    return out


def own_animations(cutscenes):
    """The user's own animations that changes to cutscenes use: their ids."""
    return sorted({c["file"][4:] for x in cutscenes or [] for c in x.get("changes") or [] if str(c.get("file") or "").startswith("own/")})


class _Source:
    """The files of a pack being imported: from a .zip or a folder. Paths are like "sounds/rec_1.wav"."""

    def __init__(self):
        self.files = {}         # relative path -> size
        self._zip = None
        self._folder = None
        self.pack_json = None

    def read(self, rel):
        if self._zip is not None:
            return self._zip.read(self.files[rel][1])
        with open(os.path.join(self._folder, *rel.split("/")), "rb") as f:
            return f.read()

    def size(self, rel):
        v = self.files.get(rel)
        return v[0] if isinstance(v, tuple) else v

    def close(self):
        if self._zip is not None:
            self._zip.close()


def _safe_rel(name):
    n = name.replace("\\", "/")
    if n.startswith("/") or re.match(r"^[A-Za-z]:", n) or any(part in ("..",) for part in n.split("/")):
        return None
    return n


def read_source(source):
    """A .zip (bytes, or the path of a .zip file) or a pack folder -> _Source. PackError in words when it is not a
    pack."""
    s = _Source()
    if isinstance(source, str) and os.path.basename(source).lower() == PACK_FILE and os.path.isfile(source):
        source = os.path.dirname(os.path.abspath(source))
    if isinstance(source, (bytes, bytearray)) or (isinstance(source, str) and os.path.isfile(source)):
        try:
            z = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source)
        except (zipfile.BadZipFile, OSError):
            raise PackError("This is not a pack: a pack is shared as a .zip file, and this file is not one (or it is "
                            "damaged).")
        s._zip = z
        infos = [i for i in z.infolist() if not i.is_dir()]
        total = 0
        names = {}
        for i in infos:
            rel = _safe_rel(i.filename)
            if rel is None:
                z.close()
                raise PackError("This .zip has files that would land outside the pack's folder, so it was not opened.")
            names[rel] = i
            total += i.file_size
        if total > MAX_TOTAL_BYTES:
            z.close()
            raise PackError("This pack is far too large to be a pack of spoken lines.")
        prefix = ""
        if "pack.json" not in names:
            cands = [n for n in names if n.endswith("/pack.json") and n.count("/") == 1]
            if len(cands) != 1:
                z.close()
                raise PackError("This .zip holds no pack: there is no pack.json in it (at the top, or in one folder).")
            prefix = cands[0][:-len("pack.json")]
        for n, i in names.items():
            if prefix and not n.startswith(prefix):
                continue
            s.files[n[len(prefix):]] = (i.file_size, i)
    elif isinstance(source, str) and os.path.isdir(source):
        s._folder = source
        for dirpath, _dirs, files in os.walk(source):
            for n in files:
                full = os.path.join(dirpath, n)
                rel = os.path.relpath(full, source).replace(os.sep, "/")
                s.files[rel] = os.path.getsize(full)
        if PACK_FILE not in s.files:
            raise PackError("This folder holds no pack: there is no pack.json in it.")
    else:
        raise PackError("Nothing to import: give a pack's .zip file or its folder.")
    if s.size(PACK_FILE) > 64 * 1024 ** 2:
        s.close()
        raise PackError("The pack's description file (pack.json) is far too large.")
    try:
        s.pack_json = json.loads(s.read(PACK_FILE).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        s.close()
        raise PackError("The pack's description file (pack.json) cannot be read: it is damaged or not in the "
                        "expected form.")
    return s


def check_pack_data(src, spec):
    """Check a pack being imported. -> (clean data with "_files" on each line, problems, warnings). Problems are
    plain sentences; any problem means the pack is not added."""
    import recordings
    import translate
    problems, warnings = [], []
    d = src.pack_json
    if not isinstance(d, dict):
        return {}, ["The pack's description file (pack.json) is not in the expected form."], warnings
    fmt = d.get("format")
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt < 1:
        problems.append("The pack's description file says nothing about its format, so it is not a Crimson Dialogue pack.")
    elif fmt > FORMAT:
        problems.append("This pack was made by a newer Crimson Dialogue Studio. Update the studio, then add the pack again.")
    pid = str(d.get("id") or "")
    if not PACK_ID_RE.match(pid):
        problems.append("The pack's id must be 1 to 40 small letters, digits or _ (starting with a letter or digit).")
    name = str(d.get("name") or "").strip()
    if not name or len(name) > 80:
        problems.append("The pack needs a name of 1 to 80 characters.")
    out = {"format": FORMAT, "id": pid, "name": name, "author": str(d.get("author") or "")[:80],
           "description": str(d.get("description") or "")[:2000]}
    if len(str(d.get("author") or "")) > 80:
        warnings.append("The author's name was cut to 80 characters.")
    for k in ("lines",) + ITEM_KINDS:
        v = d.get(k, [])
        if not isinstance(v, list):
            problems.append(f"The pack's “{k}” must be a list.")
            v = []
        out[k] = v
    if len(out["lines"]) > MAX_LINES:
        problems.append(f"A pack can hold up to {MAX_LINES} lines.")
    langs = translate.LANGUAGES
    lines, ids, keys = [], set(), set()
    for n, raw in enumerate(out["lines"][:MAX_LINES]):
        label = f"Line {n + 1}"
        if not isinstance(raw, dict):
            problems.append(f"{label} is not in the expected form.")
            continue
        label = f"Line “{str(raw.get('name') or raw.get('id') or n + 1)[:60]}”"
        rec = {}
        rid = str(raw.get("id") or "")
        if not recordings.ID_RE.match(rid):
            problems.append(f"{label}: its id must be rec_ and 8 to 16 small hex digits.")
            continue
        if rid in ids:
            problems.append(f"{label}: the id {rid} is used twice in this pack.")
            continue
        sp = raw.get("speaker")
        if sp not in recordings.SPEAKERS:
            problems.append(f"{label}: who says it must be Kliff, Damian (Damiane), Oongka or heard (someone else in the game).")
            continue
        key = str(raw.get("lineKey") or "")
        if not re.fullmatch(r"[a-z0-9]{1,40}", key):
            problems.append(f"{label}: its line id must be 1 to 40 small letters or digits.")
            continue
        if key in keys:
            problems.append(f"{label}: the line id {key} is used twice in this pack.")
            continue
        rec.update(id=rid, name=str(raw.get("name") or "Line").strip()[:80] or "Line", speaker=sp,
                   voice=recordings.voice_for(sp), lineKey=key)
        person = recordings.clean_person(raw.get("person")) if sp == recordings.HEARD else ""
        if person:
            rec["person"] = person
        if raw.get("voice") not in (None, rec["voice"]):
            warnings.append(f"{label}: its voice was set to {rec['voice']} (the one for {sp}).")
        try:
            rec["durationMs"] = convs_mod._num(raw.get("durationMs", 0), 0, 600000)
        except (TypeError, ValueError):
            problems.append(f"{label}: its length must be a whole number of milliseconds.")
            continue
        cl = raw.get("captionLanguage") or recordings.DEFAULT_CAPTION_LANG
        if cl not in langs:
            problems.append(f"{label}: unknown caption language {cl!r}.")
            continue
        rec["captionLanguage"] = cl
        caps = raw.get("captions") or {}
        if not isinstance(caps, dict) or any(k not in langs or not isinstance(v, str) or len(v) > 1000
                                              for k, v in caps.items()):
            problems.append(f"{label}: its captions must be given per known language, each up to 1000 characters.")
            continue
        rec["captions"] = {k: v.strip() for k, v in caps.items() if v.strip()}
        rec["autoTranslated"] = [x for x in raw.get("autoTranslated") or [] if x in rec["captions"]]
        if isinstance(raw.get("loudness"), dict):
            rec["loudness"] = {k: v for k, v in raw["loudness"].items()
                               if k in ("before", "after", "peakDb") and isinstance(v, (int, float))}
        if raw.get("noSound") is True:
            # a line that is only written so far (no voice yet): it comes without sound files
            rec.update(noSound=True, durationMs=0)
            rec.pop("loudness", None)
            rec["_files"] = {}
            ids.add(rid)
            keys.add(key)
            lines.append(rec)
            continue
        files = {"preview": f"sounds/{rid}.wav", "game": f"game/{recordings.game_file_name(rec)}"}
        bad = False
        for kind, rel in files.items():
            if rel not in src.files:
                # a game file named for another speaker's voice still counts (the speaker was changed later)
                alt = [f for f in src.files if f.startswith("game/") and f.endswith(f"_{key}{recordings.GAME_FILE_EXT}")]
                if kind == "game" and len(alt) == 1:
                    files[kind] = alt[0]
                    continue
                what = "the sound for listening" if kind == "preview" else "the sound file for the game"
                problems.append(f"{label}: {what} is missing from the pack.")
                bad = True
                continue
            if src.size(rel) > MAX_SOUND_BYTES:
                problems.append(f"{label}: its sound file is far too large for a spoken line.")
                bad = True
        if bad:
            continue
        try:
            x, rate = recordings.read_wav(src.read(files["preview"]))
            if not len(x):
                raise ValueError
        except ValueError:
            problems.append(f"{label}: the sound for listening is not a readable WAV file.")
            continue
        g = src.read(files["game"])
        if g[:4] != b"RIFF" or g[8:12] != b"WAVE":
            problems.append(f"{label}: the sound file for the game is not in the expected form.")
            continue
        rec["_files"] = files
        ids.add(rid)
        keys.add(key)
        lines.append(rec)
    out["lines"] = lines
    # areas, rotations, conversations: their own checks here; references are checked against what exists on import
    areas, aids = [], set()
    for n, raw in enumerate(out["areas"]):
        label = f"Area “{str((raw or {}).get('name') or (raw or {}).get('id') or n + 1)[:60]}”" if isinstance(raw, dict) else f"Area {n + 1}"
        if not isinstance(raw, dict) or not AREA_ID_RE.match(str(raw.get("id") or "")):
            problems.append(f"{label}: its id must be a_ and up to 38 letters, digits or _.")
            continue
        if raw["id"] in aids:
            problems.append(f"{label}: the id {raw['id']} is used twice in this pack.")
            continue
        try:
            a = clean_area(raw)
        except ValidationError as ex:
            problems += [f"{label}: {v}" for v in ex.errors.values()]
            continue
        aids.add(a["id"])
        areas.append(a)
    out["areas"] = areas
    rots, rids = [], set()
    for n, raw in enumerate(out["rotations"]):
        label = f"Rotation “{str((raw or {}).get('name') or (raw or {}).get('id') or n + 1)[:60]}”" if isinstance(raw, dict) else f"Rotation {n + 1}"
        if not isinstance(raw, dict) or not ROT_ID_RE.match(str(raw.get("id") or "")):
            problems.append(f"{label}: its id must be r_ and up to 38 letters, digits or _.")
            continue
        if raw["id"] in rids:
            problems.append(f"{label}: the id {raw['id']} is used twice in this pack.")
            continue
        try:
            r = clean_rotation({k: v for k, v in raw.items() if k != "pack"}, spec)
        except ValidationError as ex:
            problems += [f"{label}: {v}" for v in ex.errors.values()]
            continue
        rids.add(r["id"])
        rots.append(r)
    cvs, cids = [], set()
    for n, raw in enumerate(out["conversations"]):
        label = f"Dialogue “{str((raw or {}).get('name') or (raw or {}).get('id') or n + 1)[:60]}”" if isinstance(raw, dict) else f"Dialogue {n + 1}"
        if not isinstance(raw, dict) or not ID_RE.match(str(raw.get("id") or "")):
            problems.append(f"{label}: its id must be c_ and up to 38 letters, digits or _.")
            continue
        if raw["id"] in cids:
            problems.append(f"{label}: the id {raw['id']} is used twice in this pack.")
            continue
        try:
            c = clean({k: v for k, v in raw.items() if k != "pack"}, spec)
        except ValidationError as ex:
            problems += [f"{label}: {v}" for v in ex.errors.values()]
            continue
        c.pop("pack", None)
        for s in convs_mod.iter_lines(c["steps"]):
            if s.get("soundFormat") and s["lineKey"] not in keys:
                warnings.append(f"{label}: one of its lines is a custom line that is not in this pack; that line "
                                "plays only if the line is in another pack you have.")
                break
        cids.add(c["id"])
        cvs.append(c)
    convs_mod.absorb_legacy_members(cvs, rots)
    out["rotations"], out["conversations"] = rots, cvs
    # changes to the game's cutscenes, and the animations of the pack's maker they use
    import cutscenes
    many, seen = d.get(CUTSCENES) if isinstance(d.get(CUTSCENES), list) else [], set()
    for n, raw in enumerate(many):
        try:
            if not isinstance(raw, dict):
                raise cutscenes.CutscenesError("it is not in the expected form.")
            scene, nth = cutscenes.Cutscenes.split(raw.get("id"))
            if raw["id"] in seen:
                raise cutscenes.CutscenesError("it is in this pack twice.")
            seen.add(raw["id"])
            out.setdefault(CUTSCENES, []).append({"id": raw["id"], "on": raw.get("on", True) is not False, "changes": cutscenes.Cutscenes.clean(raw.get("changes"))})
        except cutscenes.CutscenesError as ex:
            problems.append(f"Changed cutscene {n + 1}: {ex}")
    used = own_animations(out.get(CUTSCENES))
    out["animations"] = [x for x in d.get("animations") or [] if isinstance(x, dict) and x.get("id") in used] if used else []
    have = {x["id"] for x in out["animations"] if f"motions/{x.get('file')}" in src.files}
    out["animations"] = [x for x in out["animations"] if x["id"] in have]
    if set(used) - have:
        warnings.append("Its changes to cutscenes use %d animation%s of its maker that %s not in the pack." % (len(set(used) - have), *(("", "is") if len(set(used) - have) == 1 else ("s", "are"))))
    return out, problems, warnings


def renumber(data, taken, old_pack, new_pack):
    """Give the things of an imported pack ids nobody else uses, and fix every reference inside the pack.
    -> {"conversations": {old: new}, "areas": ..., "rotations": ..., "lines": ..., "lineKeys": ...} (only changes)."""
    ren = {"conversations": {}, "areas": {}, "rotations": {}, "lines": {}, "lineKeys": {}}

    def fresh(prefix, used, n_hex):
        while True:
            v = prefix + secrets.token_hex(n_hex)
            if v not in used:
                used.add(v)
                return v

    for x in data["conversations"]:
        if x["id"] in taken["conversations"]:
            ren["conversations"][x["id"]] = x["id"] = fresh("c_", taken["conversations"], 4)
        taken["conversations"].add(x["id"])
    for x in data["areas"]:
        if x["id"] in taken["areas"]:
            ren["areas"][x["id"]] = x["id"] = fresh("a_", taken["areas"], 4)
        taken["areas"].add(x["id"])
    for x in data["rotations"]:
        if x["id"] in taken["rotations"]:
            ren["rotations"][x["id"]] = x["id"] = fresh("r_", taken["rotations"], 4)
        taken["rotations"].add(x["id"])
    for x in data["lines"]:
        if x["id"] in taken["lineIds"]:
            ren["lines"][x["id"]] = x["id"] = fresh("rec_", taken["lineIds"], 6)
        taken["lineIds"].add(x["id"])
        if x["lineKey"] in taken["lineKeys"]:
            new = fresh("u", taken["lineKeys"], 5)
            ren["lineKeys"][x["lineKey"]] = new
            x["lineKey"] = new
        taken["lineKeys"].add(x["lineKey"])
    a, k = ren["areas"], ren["lineKeys"]
    for rule in data["conversations"] + data["rotations"]:
        t, w = rule.get("trigger") or {}, rule.get("when") or {}
        # (web tool 0.7.0: also the conditions inside a dialogue's lines and branches, CONTRACT.md 6k)
        for d, f in [(t, "areas"), (w, "inAreas"), (w, "notInAreas")] + \
                [(x, f) for x in convs_mod.cond_leaves(rule) for f in ("inAreas", "notInAreas")]:
            if isinstance(d.get(f), list):
                d[f] = [a.get(v, v) for v in d[f]]
    for c in data["conversations"]:
        for s in convs_mod.iter_lines(c.get("steps")):
            if s.get("soundFormat") and s.get("lineKey") in k:
                s["lineKey"] = k[s["lineKey"]]
        # "how often another dialogue of the pack has played" follows that dialogue's new id (CONTRACT.md 6k)
        convs_mod.rename_played(c, ren["conversations"])
    for r in data["rotations"]:
        for m in r.get("members") or []:
            if m["type"] == "conversation":
                m["id"] = ren["conversations"].get(m["id"], m["id"])
            elif m["type"] == "pack" and m["id"] == old_pack:
                m["id"] = new_pack
            elif m["type"] == "line" and m.get("custom"):
                m["lineKey"] = k.get(m["lineKey"], m["lineKey"])
    if old_pack != new_pack:
        data["id"] = new_pack
    return {kind: v for kind, v in ren.items() if v}


# ---------------------------------------------------------------------------------------------- the studio's store
class LibraryBackend:
    """convs.Store's storage in packs: reading gives every pack's conversations, areas and rotations in one list (each
    with "pack"); writing puts each back into its own pack.json, and only the packs that changed. A change to a pack
    you may not change is refused (ReadOnlyError) before anything is written."""

    def __init__(self, library):
        self.lib = library
        self.normalise = lambda d: d     # convs.Store sets its own
        self.kept = None                 # ... and this: () -> (key, normalise(read()) as it keeps it, not to be changed)

    def read(self):
        return self.lib.merged()

    def snapshot(self):
        """(key, what read() gives, as kept: never change it), so convs.Store can keep what it works out from it under
        the same key (web tool 0.4.0)."""
        return self.lib.merged_kept()

    def pinned(self):
        return self.lib.pinned()

    def version(self):
        return self.lib.version()

    def resolve_pack(self, value, create=True):
        return self.lib.resolve(value, create=create)

    def default_pack(self):
        self.lib.ensure_default()
        return DEFAULT_PACK_ID

    def pack_ids(self):
        return self.lib.ids()

    @staticmethod
    def _group(data, ids, default):
        g = {pid: {k: [] for k in ITEM_KINDS} for pid in ids}
        for k in ITEM_KINDS:
            for x in data.get(k) or []:
                pid = x.get("pack") or default
                g.setdefault(pid, {kk: [] for kk in ITEM_KINDS})[k].append(
                    {kk: vv for kk, vv in x.items() if kk != "pack"})
        return g

    def write(self, out):
        lib = self.lib
        with lib.lock:
            # what is stored now, as the store keeps it (only compared here; web tool 0.4.0: it was read, copied and
            # converted again for every write)
            before = self.kept()[1] if self.kept else self.normalise(lib.merged())
            ids = lib.ids()
            old = self._group(before, ids, DEFAULT_PACK_ID)
            new = self._group(out, ids, DEFAULT_PACK_ID)
            changed = [pid for pid in new if new[pid] != old.get(pid)]
            for pid in changed:
                if pid in ids and not lib.writable(pid):
                    raise ReadOnlyError(READ_ONLY_MSG)
            for pid in changed:
                if pid not in lib.ids():      # a pack named by a new item: made now
                    if pid == DEFAULT_PACK_ID:
                        lib.ensure_default()
                    else:
                        lib.create_pack(pid, pid=pid)
                lib.update(pid, lambda d, g=new[pid]: d.update(g))
            if "defaults" in out and out["defaults"] != before.get("defaults"):
                lib.set_defaults(out["defaults"])


# ---------------------------------------------------------------------------------------------- moving in
def migrate(data_dir, library, spec, log=None):
    """The one-time move from the older layout (studio 0.4: data\\conversations.json and data\\recordings\\) into
    packs. A copy of both is made first, in data\\backup-before-packs\\. Each pack label of the conversations becomes a
    pack of yours with that name ("main" becomes "My lines"); rotations and drawn areas go into the pack of the
    conversations that use them (into "My lines" when those are in several packs or none); every recording becomes a
    line of "My lines". Rotations get their members from the conversations that named them; those conversations start
    only by hand on their own (they play through the rotation, as before). Afterwards the old files are gone (they are
    in the backup) and data\\library.json exists. Returns a report, or None when there was nothing to do."""
    import recordings
    if library.exists():
        return None
    log = log or (lambda *a: None)
    old_conv = os.path.join(data_dir, "conversations.json")
    rec_dir = os.path.join(data_dir, "recordings")
    rec_index = os.path.join(rec_dir, "recordings.json")
    has_old = os.path.isfile(old_conv) or os.path.isfile(rec_index)
    backup = None
    if has_old or (os.path.isdir(library.user_root) and os.listdir(library.user_root)):
        backup = os.path.join(data_dir, "backup-before-packs")
        n = 2
        while os.path.exists(backup):
            backup = os.path.join(data_dir, f"backup-before-packs-{n}")
            n += 1
        os.makedirs(backup)
        if os.path.isfile(old_conv):
            shutil.copy2(old_conv, os.path.join(backup, "conversations.json"))
        if os.path.isdir(rec_dir):
            shutil.copytree(rec_dir, os.path.join(backup, "recordings"))
        if os.path.isdir(library.user_root) and os.listdir(library.user_root):   # an earlier move that did not finish
            os.replace(library.user_root, os.path.join(backup, "packs-unfinished"))
    # read the old data the way the studio always read it
    store = convs_mod.Store(old_conv, spec)
    cvs, areas, rots = store.everything() if os.path.isfile(old_conv) else ([], [], [])
    defaults = store.defaults() if os.path.isfile(old_conv) else {}
    try:
        with open(rec_index, encoding="utf-8") as f:
            recs = [r for r in (json.load(f).get("items") or []) if isinstance(r, dict)]
    except (OSError, ValueError, AttributeError):
        recs = []
    before = {"conversations": len(cvs), "areas": len(areas), "rotations": len(rots),
              "rotationMembers": sum(len(r.get("members") or []) for r in rots), "recordings": len(recs),
              "stepsWithRecordings": sum(1 for c in cvs for s in convs_mod.iter_lines(c.get("steps")) if s.get("soundFormat")),
              "packLabels": sorted({str(c.get("pack") or "main") for c in cvs})}
    # packs from the labels
    os.makedirs(library.user_root, exist_ok=True)
    library.ensure_default()
    label_to_id = {}
    order = [DEFAULT_PACK_ID]
    for c in cvs:
        label = str(c.get("pack") or "").strip() or "main"
        if label.lower() == "main" or label == DEFAULT_PACK_ID:
            label_to_id[label] = DEFAULT_PACK_ID
        elif label not in label_to_id:
            pid = library._free_id(slug(label))
            library._write_folder(os.path.join(library.user_root, pid), {"name": label[:80]})
            label_to_id[label] = pid
            order.append(pid)
        c["pack"] = label_to_id[label]
    pack_of = {c["id"]: c["pack"] for c in cvs}
    for r in rots:
        ps = {pack_of[m["id"]] for m in r.get("members") or [] if m.get("type") == "conversation" and m.get("id") in pack_of}
        r["pack"] = ps.pop() if len(ps) == 1 else DEFAULT_PACK_ID
    for a in areas:
        users = {c["pack"] for c in cvs if a.get("id") in area_refs(c)} | \
                {r["pack"] for r in rots if a.get("id") in area_refs(r)}
        a["pack"] = users.pop() if len(users) == 1 else DEFAULT_PACK_ID
    groups = {pid: {k: [] for k in ("lines",) + ITEM_KINDS} for pid in order}
    for kind, items in (("conversations", cvs), ("areas", areas), ("rotations", rots)):
        for x in items:
            groups[x["pack"]][kind].append({k: v for k, v in x.items() if k != "pack"})
    # the recordings become lines of "My lines"
    folder = os.path.join(library.user_root, DEFAULT_PACK_ID)
    problems = []
    for r in recs:
        if not recordings.ID_RE.match(str(r.get("id") or "")) or r.get("speaker") not in recordings.SPEAKERS:
            problems.append(f"A custom line in an unknown form was left out: {r.get('name') or r.get('id')}")
            continue
        rec = dict(r)
        try:
            gname = recordings.game_file_name(rec)
        except recordings.RecordingError:
            problems.append(f"The custom line “{r.get('name')}” has a broken file name and was left out.")
            continue
        src_prev = os.path.join(rec_dir, "preview", rec["id"] + ".wav")
        src_game = os.path.join(rec_dir, "game", gname)
        src_orig = os.path.join(rec_dir, "originals", rec["id"] + "." + str(rec.get("sourceExt") or "bin"))
        if not os.path.isfile(src_prev):
            problems.append(f"The custom line “{r.get('name')}” had lost its sound and was left out.")
            continue
        for kind, src in (("preview", src_prev), ("game", src_game), ("original", src_orig)):
            dst = line_file(folder, kind, rec, recordings)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isfile(src):
                shutil.copy2(src, dst)
            elif kind == "game":       # remake it from the sound for listening
                with open(src_prev, "rb") as f:
                    x, rate = recordings.read_wav(f.read())
                with open(dst, "wb") as f:
                    f.write(recordings.write_game_file(recordings.to_int16(x), rate))
        groups[DEFAULT_PACK_ID]["lines"].append(rec)
    names = {DEFAULT_PACK_ID: DEFAULT_PACK_NAME}
    for label, pid in label_to_id.items():
        names.setdefault(pid, label[:80])
    for pid in order:
        cur = library._read_folder(os.path.join(library.user_root, pid))
        library._write_folder(os.path.join(library.user_root, pid),
                              dict(groups[pid], name=cur.get("name") or names.get(pid, pid),
                                   description=cur.get("description", "")))
    after = {pid: {k: len(v) for k, v in g.items()} for pid, g in groups.items()}
    state = {"format": FORMAT, "defaults": defaults, "off": [], "order": order,
             "migrated": {"at": _now_iso(), "backup": os.path.basename(backup) if backup else None,
                          "before": before, "after": after, "problems": problems}}
    library._save_state(state)
    # the old files are in the backup now
    opts = os.path.join(rec_dir, "options.json")
    new_opts = os.path.join(data_dir, "recording-options.json")
    if os.path.isfile(opts) and not os.path.exists(new_opts):
        shutil.copy2(opts, new_opts)
    if backup:
        if os.path.isfile(old_conv):
            os.remove(old_conv)
        if os.path.isdir(rec_dir):
            shutil.rmtree(rec_dir, ignore_errors=True)
    log(f"Moved into packs: {before['conversations']} dialogues, {before['recordings']} recordings "
        f"(backup: {backup})")
    return state["migrated"]
