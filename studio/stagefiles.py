"""What the 3D stage of the Cutscenes tab takes out of the user's own game files (CONTRACT.md 6z): where a file is, what a
character wears, a prop's shape (what stands around a place: stageworld.py). Only reading; nothing of the game is ever shipped with the Studio.

The list of the game's files is long (half a million), so it is kept in <data>\\cache\\stage-files.db and made again when the
game's archive lists changed.
"""
import contextlib
import os
import re
import sqlite3
import struct
import threading
import time

import numpy as np

import gamefiles
import stageio
from sceneio import SceneError, SceneFile
from stageio import StageError

EXTS = (".paa", ".pac", ".pab", ".pabc", ".pac_xml", ".prefab", ".prefabdata_xml", ".app_xml", ".pam")
TABLES = ("characterappearanceindexinfo", "gimmickinfo")
# the ones you play are not in the game's list of who looks like what: the files of their looks
PLAYED = {1: "cd_phm_macduff_00000", 4: "cd_phw_damian_00000", 6: "cd_phm_oongka_00000"}
HIDES = "character/descriptors/partshrinkdesc.xml"                            # which garment hides what
PICTURES = "character/texture"          # the pictures of bodies and clothes
VERSION = 4


@contextlib.contextmanager
def one_at_a_time(path):
    """Only one program at a time is in here, the others wait: the first scene starts several that all need the same list. (The lock goes
    with the program that has it, however that one ends.)"""
    with open(path + ".lock", "a+b") as f:
        if os.name == "nt":
            import msvcrt
            hold, let_go, end = (lambda: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)), (lambda: msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)), time.monotonic() + 300
        else:
            import fcntl
            hold, let_go, end = (lambda: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)), (lambda: fcntl.flock(f, fcntl.LOCK_UN)), time.monotonic() + 300
        while True:
            f.seek(0)
            try: hold(); break
            except OSError:
                if time.monotonic() > end: raise StageError("Another program has been making the list of the game's files for minutes. Try again.") from None
                time.sleep(.05)
        try: yield
        finally: f.seek(0); let_go()


def opened(path, now, make):
    """The list at `path`, made again (by make) when it is not from `now`."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with one_at_a_time(path):
            con = None
            try:
                if os.path.exists(path):
                    con = sqlite3.connect(path, check_same_thread=False); row = con.execute("select v from about where k='stamp'").fetchone()
                    if row and row[0] == now: return con
            except sqlite3.Error: pass
            if con is not None: con.close()
            for p in (path + ".tmp", path):
                with contextlib.suppress(FileNotFoundError): os.remove(p)
            make(path + ".tmp"); os.replace(path + ".tmp", path)
            return sqlite3.connect(path, check_same_thread=False)
    except OSError as x: raise StageError("The list of the game's files cannot be written (%s)." % x) from None


class GameFiles:
    def __init__(self, game_dir, cache_dir):
        self.game_dir, self.cache_dir = game_dir, cache_dir           # game_dir: a function, it can be changed in the settings
        self._lock, self._db, self._stamp = threading.RLock(), None, None
        self._keep, self._looks, self._props = {}, None, None

    # ---- the list of files

    def _now(self, game):
        out = [VERSION, game]
        for rel, _g, _d in gamefiles.group_folders(game):
            s = os.stat(os.path.join(game, rel, "0.pamt")); out.append((rel, s.st_mtime_ns, s.st_size))
        return repr(out)

    def db(self):
        with self._lock:
            game = str(self.game_dir() or "")
            if not game or not os.path.isdir(game): raise StageError("The game's folder is not known. Set it in the Settings.")
            try: now = self._now(game)
            except OSError as x: raise StageError("The game's folder cannot be read (%s)." % x) from None
            if self._db is not None and now == self._stamp: return self._db
            if self._db is not None: self._db.close(); self._db = None
            self._keep, self._looks, self._props = {}, None, None
            self._db, self._stamp = opened(os.path.join(self.cache_dir, "stage-files.db"), now, lambda tmp: self._make(tmp, game, now)), now
            return self._db

    @staticmethod
    def _make(tmp, game, now):
        con = sqlite3.connect(tmp)
        con.executescript("pragma journal_mode=off; pragma synchronous=off; create table about(k text primary key, v);"
                          "create table groups(id integer primary key, rel text); create table dirs(id integer primary key, path text);"
                          "create table files(name text, ext text, dir int, grp int, paz int, off int, cs int, us int, fl int, primary key(name, ext, dir)) without rowid;")
        dirs, rows = {}, {}
        for gi, (rel, g, _dlc) in enumerate(gamefiles.group_folders(game)):              # an expansion comes later: its files win
            con.execute("insert into groups values(?,?)", (gi, rel))
            for e in gamefiles.read_pamt(os.path.join(game, rel), g):
                p, x = e["path"].lower(), e["ext"]
                if x in EXTS:
                    if "/motion_lod__/" in p: continue
                elif x == ".dds":
                    if not p.startswith(PICTURES + "/"): continue
                elif p + x != HIDES and not (x in (".staticinfoheader", ".staticinfobody") and re.sub(r"[.].*", "", p.rsplit("/", 1)[-1]) in TABLES): continue
                d, _, n = p.rpartition("/")
                rows[(n, x, dirs.setdefault(d, len(dirs)))] = (gi, e["paz"], e["offset"], e["csize"], e["usize"], e["flags"])
        con.executemany("insert into dirs values(?,?)", ((i, d) for d, i in dirs.items()))
        con.executemany("insert into files values(?,?,?,?,?,?,?,?,?)", (k + v for k, v in sorted(rows.items())))
        con.execute("insert into about values('stamp',?)", (now,))
        con.commit(); con.close()

    def rows(self, where, args=(), more=""):
        """[(path without ending, ending, how to read it)]."""
        with self._lock:
            got = self.db().execute("select d.path, f.name, f.ext, g.rel, f.paz, f.off, f.cs, f.us, f.fl from files f join dirs d on d.id=f.dir "
                                    "join groups g on g.id=f.grp where " + where + " " + more, args).fetchall()
        game = str(self.game_dir())
        return [(d + "/" + n, x, dict(path=d + "/" + n, ext=x, dir=os.path.join(game, *rel.split("/")), paz=p, offset=o, csize=c, usize=u, flags=fl))
                for d, n, x, rel, p, o, c, u, fl in got]

    def find(self, path):
        """The entry of a file by its whole path, or None."""
        path = path.lower().replace("\\", "/").strip("/")
        d, _, n = path.rpartition("/")
        n, dot, x = n.rpartition(".")
        got = self.rows("f.name=? and f.ext=? and d.path=?", (n, dot + x, d))
        return got[0][2] if got else None

    def named(self, name, ext):
        """Files with this name in any folder."""
        return [(p, e) for p, _x, e in self.rows("f.name=? and f.ext=?", (name.lower(), ext))]

    @staticmethod
    def read(e):
        try: d = gamefiles.read(e)
        except (OSError, ValueError, IndexError, struct.error) as x: raise StageError("A file of the game could not be read (%s)." % x) from None
        return stageio.unpack_par(d, e["usize"]) if e["ext"] == ".pac" else d

    def load(self, path):
        e = self.find(path)
        if e is None: raise StageError("The game has no file “%s”." % path)
        return self.read(e)

    def kept(self, key, make, most=60):
        with self._lock:
            if key in self._keep: return self._keep[key]
        v = make()
        with self._lock:
            if len(self._keep) >= most: self._keep.pop(next(iter(self._keep)))
            self._keep[key] = v
        return v

    # ---- who looks like what

    def _table(self, name):
        """The rows of one of the game's tables, the expansions' included: [record bytes by key]."""
        out = {}
        heads = [r for r in self.rows("f.ext='.staticinfoheader'") if re.sub(r"[.].*", "", r[0].rsplit("/", 1)[-1]) == name]
        for p, _x, e in sorted(heads, key=lambda r: (len(r[0]), r[2]["dir"])):
            body = self.find(p + ".staticinfobody")
            if body: out[p] = (gamefiles.read(e), gamefiles.read(body))
        return out

    def looks(self):
        """{character number: (the file of their look, how tall)}."""
        with self._lock:
            if self._looks is None:
                by = {gamefiles.hashlittle((p + x).encode(), 0x000C5EDE): p for p, x, _e in self.rows("f.ext='.app_xml'")}
                out = {}
                for _p, (_head, body) in self._table("characterappearanceindexinfo").items():
                    for o in range(0, len(body) - 28, 29):
                        key, m, _i, _z, _h, path, tall, again = struct.unpack_from("<IiIBIIfI", body, o)
                        if m == -2 and key == again and path in by: out[key] = (by[path], tall if .2 < tall < 5 else 1.0)
                for key, n in PLAYED.items():
                    got = self.named(n, ".app_xml")
                    if key not in out and got: out[key] = (got[0][0], 1.0)
                self._looks = out
            return self._looks

    def gimmick(self, key):
        """The prefab of an object of the gameplay by its number, or ''."""
        with self._lock:
            if self._props is None:
                out = {}
                for _p, (head, body) in self._table("gimmickinfo").items(): out.update(gamefiles.static_table(head, body))
                self._props = out
            r = self._props.get(key)
        m = re.search(rb"/?((?:object|character)/[\w/.%\-]+?\.prefab)", r or b"")
        return m.group(1).decode().lower() if m else ""

    def prefab(self, path):
        """The bytes of a prefab: a scene names it by its source, the game keeps it under bin__."""
        path = path.lower().lstrip("/")
        path = re.sub(r"\.prefab(\.xml)?$", "", path) + ".prefab"
        a, _, b = path.partition("/")
        e = self.find(a + "/bin__/" + b) or self.find(path)
        if e is None:
            got = self.named(path.rsplit("/", 1)[-1][:-7], ".prefab")
            e = got[0][1] if got else None
        if e is None: raise StageError("The game has no object “%s”." % path)
        return self.read(e)

    def skeleton(self, path): return self.kept(("pab", path), lambda: stageio.read_pab(self.load(path)))

    def clip(self, path):
        """An animation of the game, with or without its ending."""
        path = re.sub(r"\.paa$", "", path.lower().lstrip("/")) + ".paa"
        return self.kept(("clip", path), lambda: stageio.read_paa(self.load(path)), 200)

    def person(self, key):
        """How somebody is built: {"skeleton": path, "own": path of the proportions or "", "tall", "parts": [(kind, file)], "worn": {file: (kind of
        garment, how far it reaches in when it pushes what is under it out of sight)}}."""
        return self.kept(("person", key), lambda: self._person(key), 200)

    def hides(self):
        """{kind of garment: the kinds it hides} (the game's own table)."""
        def make():
            t = re.sub(r"<!--.*?-->", "", self.load(HIDES).decode("utf-8-sig", "replace"), flags=re.S)
            return {m.group(1): set(re.findall(r"<Shrink>\s*(\w+)\s*</Shrink>", m.group(2))) for m in re.finditer(r'<ShrinkTag Name="(\w+)"[^>]*>(.*?)</ShrinkTag>', t, re.S)}
        return self.kept(("hides",), make)

    def _person(self, key):
        look = self.looks().get(key)
        if not look: raise StageError("The game has no look for this character (number %s)." % key)
        x = self.load(look[0] + ".app_xml").decode("utf-8-sig", "replace")
        out, tall, head = {"skeleton": "", "own": "", "parts": [], "worn": {}, "look": look[0]}, look[1], 1.0
        for m in re.finditer(r"<(\w+)([^<>]*)>|<Prefab\s+Name=\"([^\"]+)\"", x):
            v = re.search(r'CharacterScale\s*=\s*"([\d.]+)"', m.group(2) or "")
            if v: tall = float(v.group(1)) or tall
            v = re.search(r'HeadScale\s*=\s*"([\d.]+)"', m.group(2) or "")
            if v: head = float(v.group(1)) or head
        kind, all_ = "other", re.findall(r"<(Nude|Head|Hair|Beard|Armor|Weapon|Attach\w*)\b|<Prefab\s+Name=\"([^\"]+)\"([^<>]*)", x)
        # what they have put on ("Preview") takes the place of what everybody of their kind wears below it
        slot = lambda n: (re.findall(r"_(ub|lb|hand|foot|cloak|hel|sho)(?=_|$)", n.lower()) or [""])[0]
        put_on = {slot(n) for _k, n, more in all_ if "Preview=\"true\"" in more} - {""}
        for k, name, more in all_:
            if k: kind = k.lower(); continue
            if slot(name) in put_on and "Preview=\"true\"" not in more: continue
            name = name.lower()
            for _p, e in self.named(name, ".prefabdata_xml")[:1]:
                t = self.read(e).decode("utf-8-sig", "replace")
                a = re.search(r'<SkeletonName\s+FileName="([^"]+\.pab)"', t); b = re.search(r'<SkeletonVariationName\s+FileName="([^"]+\.pabc)"', t)
                if a and not out["skeleton"]: out["skeleton"] = "character/model/" + a.group(1).lower().lstrip("/")
                if b and not out["own"]: out["own"] = "character/model/" + b.group(1).lower().lstrip("/")
            for _p, e in self.named(name, ".prefab")[:1]:
                d = self.read(e)
                for q in sorted(set(re.findall(rb"character/[\w/.%-]+?\.pac(?!_)", d))):
                    f = q.decode().lower()
                    if (kind, f) not in out["parts"]: out["parts"].append((kind, f))
                out["worn"].update(worn_as(d))
        out["tall"], out["head"] = tall, head
        if not out["skeleton"] or self.find(out["skeleton"]) is None: raise StageError("The body of this character could not be found.")
        if out["own"] and self.find(out["own"]) is None: out["own"] = ""
        return out

    # ---- animations of the game

    # ---- animations

    @staticmethod
    def motion_folder(skeleton):
        """Where the animations of a body are: character/model/1_pc/1_phm/phm_01.pab -> character/motion/1_pc/1_phm/"""
        return skeleton.rpartition("/")[0].replace("character/model/", "character/motion/", 1) + "/"

    def rig(self, folder):
        """The skeleton the animations of a folder are made for."""
        f = folder.strip("/").replace("character/motion/", "character/model/", 1)
        got = sorted(p + x for p, x, _e in self.rows("f.ext='.pab' and d.path=?", (f,)))
        name = re.sub(r"^\d+_", "", f.rpartition("/")[2])
        hit = [p for p in got if p.rpartition("/")[2] == name + "_01.pab"] or got[:1]
        if not hit: raise StageError("The game has no body for this animation.")
        return hit[0]

    def standing(self, folder):
        """The name of an animation of somebody just standing there, or None."""
        def make():
            plain = "cd_%s_basic_00_" % re.sub(r"^\d+_", "", folder.strip("/").rpartition("/")[2])        # (not with a weapon in hand)
            got = [p for p in self.motions([["basic"], ["std", "stand"], ["idle"]], folder, 80)[0] if not re.search(r"_(prh|sit|alert)", p.rpartition("/")[2])]
            for p in sorted(got, key=lambda p: not p.rpartition("/")[2].startswith(plain)):
                try: c = self.clip(p)
                except StageError: continue
                if len(c.tracks) > 40: return p
        return self.kept(("standing", folder), make)

    def motions(self, words, folder="", limit=60, start=0):
        """Movements of the body whose name has all these words ([one or another] for each): [path], how many there are. The shortest names first: those are the plainest movements."""
        # (an "add" is only the difference to another movement: nothing to see by itself)
        w, a = "f.ext='.paa' and f.name not like '%!_add!_%' escape '!' and f.name not like '%!_add' escape '!' and d.path not like '%/99!_%' escape '!' and d.path not like '%/weapon%' and d.path not like '%/armor%' and d.path not like '%/98!_item%' escape '!'", []
        safe = lambda x: re.sub(r"([%_!])", r"!\1", x.lower())
        for x in words:
            some = [x] if isinstance(x, str) else list(x)
            w += " and (%s)" % " or ".join("f.name like ? escape '!'" for _ in some); a += ["%" + safe(y) + "%" for y in some]
        if folder: w += " and (d.path=? or d.path like ? escape '!')"; a += [folder.lower().strip("/"), safe(folder.strip("/")) + "/%"]
        with self._lock:
            n = self.db().execute("select count(*) from files f join dirs d on d.id=f.dir where " + w, a).fetchone()[0]
        return [p for p, _x, _e in self.rows(w, a, "order by length(f.name), f.name limit %d offset %d" % (int(limit), int(start)))], n


def worn_as(d):
    """{body file: (the kind of garment it is worn as, its reach in metres)} of a prefab."""
    try: some = SceneFile(d).objects("SkinnedMeshComponent")
    except (SceneError, struct.error, IndexError, KeyError): return {}
    out = {}
    for o in some:
        f = o.child("_skinnedMeshFile")
        if f is not None and f["_path"]: out[f["_path"].lower().strip("/")] = (o["_shrinkTag"] or "", float(o.get("_shrinkMaskDistance", .05)))
    return out


# ------------------------------------------------------------------------------------------------- still things

def read_pam(d):
    """A still thing: [(name of its picture, P, UV, F)], and its box."""
    if d[:4] != b"PAR " or len(d) < 0x450: raise StageError("not a model file")
    n, *box = struct.unpack_from("<I6f", d, 0x10)
    at, size, packed = struct.unpack_from("<III", d, 0x3C)
    if not 0 < n <= 512 or 0x410 + 536 * n > len(d) or at + (packed or size) > len(d) or size > 1 << 28 or not all(np.isfinite(box)): raise StageError("not a model file")
    if packed:
        import lz4.block
        try: d = d[:at] + lz4.block.decompress(d[at:at + packed], uncompressed_size=size)
        except lz4.block.LZ4BlockError: raise StageError("a model file that cannot be unpacked") from None
    lo, hi = np.array(box[:3], float), np.array(box[3:], float)
    parts = []
    for i in range(n):
        o = 0x410 + 536 * i
        vc, ic, v0, i0 = struct.unpack_from("<4I", d, o)
        parts.append((d[o + 16:o + 272].split(b"\0")[0].decode("ascii", "replace"), vc, ic, v0, i0))
    nv, ni = sum(p[1] for p in parts), sum(p[2] for p in parts)
    if not nv or nv * 20 + ni * 2 > size + 64: raise StageError("a model file laid out in a way that is not known")
    # all points first, then all corners; or each piece by itself
    out = []
    t = np.dtype([("p", "<u2", (3,)), ("_", "<u2"), ("uv", "<f2", (2,)), ("r", "V8")])
    a, q = at, at + nv * 20
    for name, vc, ic, _v0, _i0 in parts:
        r = np.frombuffer(d, t, vc, a); a += vc * 20
        f = np.frombuffer(d, "<u2", ic // 3 * 3, q).reshape(-1, 3).astype(int); q += ic * 2
        if len(f) and f.max() >= vc: raise StageError("a model file laid out in a way that is not known")
        out.append((name, lo + r["p"].astype(float) / 65535 * (hi - lo), np.nan_to_num(r["uv"].astype(float)), f))
    return out, (lo, hi)


def coarser(P, F, cell, *more):
    """The same shape with fewer triangles: points in the same small cube become one (values in `more` are averaged)."""
    k = np.floor(P / cell).astype(np.int64)
    k -= k.min(0)
    key = (k[:, 0] * (k[:, 1].max() + 1) + k[:, 1]) * (k[:, 2].max() + 1) + k[:, 2]
    _u, inv, n = np.unique(key, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    mean = lambda v: np.stack([np.bincount(inv, v[:, i]) / n for i in range(v.shape[1])], 1)
    F = inv[F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    if len(F): F = F[np.unique(np.sort(F, 1), axis=0, return_index=True)[1]]
    return (mean(P), F) + tuple(mean(v) for v in more)


def used_only(P, F, *more):
    u, inv = np.unique(F, return_inverse=True)
    return (P[u], inv.reshape(-1, 3)) + tuple(v[u] for v in more)


def small_picture(d, most=256, clear=False):
    """One of the smaller copies in a picture file (.dds), as an array h x w x 3 of 0..1 (as stored: screen colours); clear: x 4, with
    how much is there. In the game's archives the first copies are packed one by one, their packed sizes stand in the header."""
    import io
    from PIL import Image
    if d[:4] != b"DDS " or len(d) < 200: raise StageError("not a picture file")
    h, w = struct.unpack_from("<II", d, 12); n = max(1, struct.unpack_from("<I", d, 28)[0]); kind = d[84:88]
    head = 148 if kind == b"DX10" else 128
    form = struct.unpack_from("<I", d, 128)[0] if kind == b"DX10" else 0
    block = 8 if kind in (b"DXT1", b"BC4U", b"ATI1") or form in (71, 72, 80) else 16 if kind in (b"DXT3", b"DXT5", b"BC5U", b"ATI2") or form in (74, 75, 77, 78, 83, 95, 98, 99) else 0
    if not block: im = Image.open(io.BytesIO(d))
    else:
        size = lambda i: max(1, (w >> i) + 3 >> 2) * max(1, (h >> i) + 3 >> 2) * block
        raw = [size(i) for i in range(n)]
        have = [struct.unpack_from("<I", d, 32 + 4 * i)[0] if i < 4 else 0 for i in range(n)]
        have = raw if len(d) >= head + sum(raw) else [x if 0 < x < r else r for x, r in zip(have, raw)]
        i = next((i for i in range(n) if max(w >> i, h >> i) <= most), n - 1); at = head + sum(have[:i])
        m = d[at:at + have[i]]
        if have[i] != raw[i]:
            import lz4.block
            try: m = lz4.block.decompress(m, uncompressed_size=raw[i])
            except lz4.block.LZ4BlockError: raise StageError("a picture that cannot be unpacked") from None
        one = bytearray(d[:head]); struct.pack_into("<II", one, 12, max(1, h >> i), max(1, w >> i)); struct.pack_into("<I", one, 20, raw[i]); struct.pack_into("<I", one, 28, 1)
        im = Image.open(io.BytesIO(bytes(one) + m))
    return np.asarray(im.convert("RGBA" if clear else "RGB"), np.float32) / np.float32(255)


def picture(files, path, most=256, clear=False):
    """A small copy of a picture of the game, or None when it cannot be read."""
    def make():
        try:
            e = files.find(path)
            return None if e is None else small_picture(files.read(e), most, clear)
        except Exception: return None                                      # a kind of picture that is not known: no colour
    return files.kept(("dds", path, most, clear), make, 80)


def to_light(c):
    """Screen colours as amounts of light."""
    c = np.clip(np.asarray(c, float), 0, 1); return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def to_screen(c):
    c = np.clip(np.asarray(c, float), 0, 1); return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def materials(files, path):
    """{piece of a body file: {"pictures": {what for: file}, "colours": {what for: r g b strength, 0..1}, "numbers": {what for: four bytes},
    "made": the game's name for the kind of material, "cut": has it holes (where its picture is see-through)}}."""
    e = files.find(re.sub(r"^character/model/", "character/modelproperty/", path) + "_xml")
    if e is None: return {}
    x, out = files.read(e).decode("utf-8-sig", "replace"), {}
    for m in re.finditer(r"<SkinnedMeshMaterialWrapper\b[^>]*_subMeshName=\"([^\"]*)\"(.*?)</SkinnedMeshMaterialWrapper>", x, re.S):
        t = {a: p.lower() for a, p in re.findall(r"<MaterialParameterTexture\b[^>]*?\b_name=\"(\w+)\"[^>]*>\s*<ResourceReferencePath_ITexture\b[^>]*_path=\"([^\"]+)\"", m.group(2))}
        c = {a: [int(v[i:i + 2], 16) / 255 for i in (0, 2, 4, 6)] for a, v in re.findall(r"<MaterialParameterColor\b[^>]*?\b_name=\"(\w+)\"[^>]*_value=\"#([0-9a-fA-F]{8})\"", m.group(2))}
        n = {a: int(v) & 0xFFFFFFFF for a, v in re.findall(r"<MaterialParameterByte4\b[^>]*?\b_name=\"(_grime\w+)\"[^>]*_value=\"(-?\d+)\"", m.group(2))}
        made = re.search(r'_materialName="(\w+)"', m.group(2))
        cut = re.search(r'_name="AlphaTest"\s+_value="1"', re.sub(r'\b(?:ItemID|_uid|StringItemID)="[^"]*"', "", m.group(2)))
        out.setdefault(m.group(1).lower(), {"pictures": t, "colours": c, "numbers": n, "made": made.group(1) if made else "", "cut": bool(cut)})
    return out


def _dyed(t, dye):
    """A material's colour (as light) with a dye over it."""
    if not dye: return t
    grey = t + (t @ np.array([.299, .587, .114]) - t) * .8
    return t + (to_light(_over(np.array(dye[:3]), to_screen(grey))) - t) * dye[3]


def _dirt(files, mat, colours, where, zone):
    """The colours of the zones at every point, with the dirt over them: its picture (`where`) says where, each zone's numbers how much,
    its own dye the colour. The picture has only 256 steps, so each zone's colour is worked out once for each step."""
    p, c, n = mat["pictures"], mat["colours"], mat.get("numbers", {})
    sill = n.get("_grimeBlendingOpacityParameter", 0) | n.get("_grimeBlendingOpacityParameter1", 0) << 32
    steps, out = np.arange(256) / 255, np.repeat(np.asarray(colours, float)[:, None], 256, 1)
    for i, x in enumerate("RGB"):
        much = n.get("_grimeBlendingParameter" + x, 0) >> 24
        t = picture(files, p["_grimeDiffuseTexture" + x]) if much and "_grimeDiffuseTexture" + x in p and (zone == i).any() else None
        if t is None: continue
        lo, hi = (sill >> 16 * i & 255) / 255, (sill >> 16 * i + 8 & 255) / 255
        w = np.clip((steps - lo) / max(min(max(hi, lo + .005), 1) - lo, .005), 0, 1)
        w = np.clip(w * w * (3 - 2 * w) * much * 2 / 255, 0, 1)[:, None]
        out[i] = to_screen(to_light(out[i]) * (1 - w) + _dyed(to_light(t).reshape(-1, 3).mean(0), c.get("_tintColor" + x)) * w)
    return out.astype(np.float32)[zone, np.round(where[:, 1] * 255).astype(int)]


def _over(c, t): return c * (1 - np.abs(2 * t - 1)) + np.maximum(2 * t - 1, 0)


def painted(files, mat, at):
    """The colour (screen colours) of a piece by the game's own rule. at(file) = the colours of a picture at the wanted points (n x 3), or
    None. Each point belongs to one zone, the strongest colour of the mask; its colour is the zone's material (here: its mean) with the
    zone's dye and dirt over it, made lighter or darker by one more picture. None when the files say nothing."""
    p, c = mat["pictures"], mat["colours"]
    base, out = p.get("_baseColorTexture"), None
    if base and "nonetexture" not in base: out = at(base)
    mask, zones = p.get("_colorBlendingMaskTexture"), []
    for x in "RGB":
        t = picture(files, p["_detailDiffuseMask" + x]) if "_detailDiffuseMask" + x in p else None
        dye = c.get("_dyeingDetailLayerColorMask" + x) or c.get("_tintColor" + x)
        if t is None and dye is None: zones.append(None); continue
        t = to_light(t).reshape(-1, 3).mean(0) if t is not None else np.full(3, to_light(.5))
        t = _dyed(t, dye)
        # bare metal is bright in its picture and only looks darker because it mirrors what is around it
        zones.append(to_screen(t) * (.6 if "texturelayer_003" in p.get("_detailDiffuseMask" + x, "") or "metal" in p.get("_detailDiffuseMask" + x, "") else 1))
    if out is None and any(z is not None for z in zones):
        first = next(z for z in zones if z is not None)
        z = np.array([first if x is None else x for x in zones])
        a = at(mask) if mask else None
        if a is None: return np.clip(z[:1], 0, 1)                             # one colour everywhere
        zone = a.argmax(1)
        where = at(p["_detailMaskTexture"]) if "_detailMaskTexture" in p else None
        out = z.astype(np.float32)[zone] if where is None else _dirt(files, mat, z, where, zone)
        o = at(p["_overlayColorTexture"]) if "_overlayColorTexture" in p else None
        if o is not None: out = _over(out, o[:, :1])
    return None if out is None else np.clip(out, 0, 1)
