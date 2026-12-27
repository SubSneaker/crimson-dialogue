"""What really stands around a place of the game's world, for the 3D stage of the Cutscenes tab (CONTRACT.md 6z): the buildings,
rooms, furniture, rocks and trees the game puts there, and the ground under them, out of the user's own game files (only read).

    got = around(files, at, turn, radius=60, most=300000, spots=[...])       # what each field means stands at around()

How the game keeps it (the research: re\\inv\\world3d\\FINDINGS.md):

    .palevel      a level: a box, then its objects. The open world is cut in squares of 256 m (sector_X_Z), each with finer levels
                  (_sub_, _indoor_, _extra_); a dungeon, a shop or a stage of the story is a level of its own.
    .prefab       a group of objects used many times. A level names it and says what is different there (Placed, _node).
    .pami         a shape with its materials (text) -> .pam the shape, .pamlod the same with less and less detail; .pat a tree
    terrain       heights every 2 m in squares of 1024 m

The list of these files and the boxes of the levels are kept in <cache>\\stage-world.db, made again when the game's archives change.
"""
import io
import math
import os
import re
import sqlite3
import struct
import threading
import weakref

import numpy as np
from PIL import Image

import gamefiles
import stagefiles
from sceneio import EMPTY, LISTS, MAGIC, U16, U32, Obj, ObjList, SceneError, SceneFile
from stageio import StageError
from stagemath import mats_of

VERSION = 1
LEVELS, SECTORS = "leveldata/bin__/rootlevel/", "leveldata/bin__/rootlevel/sectorlevel/"
SECTOR, TILE, STEP = 256.0, 1024.0, 2.0                 # metres: a square of levels, a square of heights, from one height to the next
GROUND = "leveldata/rootlevel/terrain/"
# which files are wanted: ending -> what their folder begins with
WANT = {".palevel": ("leveldata/bin__/rootlevel",), ".prefab": ("object/bin__", "character/bin__", "tree/bin__"), ".pami": ("object", "leveldata/hda"), ".pam": ("object", "leveldata/hda"),
        ".pamlod": ("object", "leveldata/hda"), ".pat": ("tree",), ".dds": ("object", "tree/texture", GROUND + "height16f", GROUND + "color"), ".xml": (GROUND + "heighttable",)}
# levels without anything to see: who walks where, animals, sounds, effects, triggers
NOT_LEVELS = re.compile(r"^(roadlevel|levelsequencerspawn|gameplaytrigger|trigger|terrainheight|fx_|cd_audio|\d+_(levelsequencer|road|levelaction))|_fx$|_smoke|_dev$")
# marks for the makers of the game, planes that only shine, shapes only for the breaking and the bumping into
NOT_SHAPES = re.compile(r"/system/|norender|_nodraw|/base/base_|clipper|_collision\b|/decals?/|cloud|/skydome")
NOT_MATERIALS = re.compile(r"^Indoor$|Decal|WaterVolume|NoRender|Invisible|Particle|Distortion|Fog", re.I)
WATER = re.compile(r"^(Water|Ocean|River|Lake|Sea)", re.I)
CLEAR = re.compile(r"Translucent|Glass|Liquid", re.I)
CUT = re.compile(r"Foliage|Leaf|Grass|AlphaTest|ThinGeometry", re.I)
OVER = re.compile(r"_(roof|ceiling|rooftop)", re.I)
DOOR = re.compile(r"[_/](door|gate|portcullis)(_|\d|/)", re.I)
# how the detail is chosen (_chosen), found by comparing pictures with those in full detail: of something big only a part is near; how
# much a wrong outline counts; how far off a shape is that was melted together; how much it counts that an error is big for the thing itself
PART, OUTLINE, MELTED, BROKEN = .1, .5, 1.5, 1.0
HEAD = 2.3                              # metres over the floor: what lies flat above this is a roof or a ceiling


# ------------------------------------------------------------------------------------------------- the list of files

def _listing(folder):
    """The wanted files of one archive folder: [(path with ending, paz, offset, packed size, size, flags)]. The whole list is long, so
    only the wanted names are put together."""
    with open(os.path.join(folder, "0.pamt"), "rb") as f: d = f.read()
    p = 12 + 12 * U32.unpack_from(d, 4)[0]
    n = U32.unpack_from(d, p)[0]; dirs = gamefiles._names(d[p + 4:p + 4 + n]); p += 4 + n
    n = U32.unpack_from(d, p)[0]; names = d[p + 4:p + 4 + n]; p += 4 + n
    n = U32.unpack_from(d, p)[0]; where = [struct.unpack_from("<IIII", d, p + 4 + 16 * i) for i in range(n)]; p += 4 + 16 * n
    n = U32.unpack_from(d, p)[0]; recs = np.frombuffer(d, np.dtype([("name", "<u4"), ("off", "<u4"), ("cs", "<u4"), ("us", "<u4"), ("paz", "<u2"), ("fl", "<u2")]), n, p + 4); p += 4 + 20 * n
    exts = [x.decode("ascii", "replace") for x in d[p:][5:].split(b"\0")]
    out, known = [], {}

    def name(at):
        if at in known: return known[at]
        back, q = gamefiles._varint(names, at); n, q = gamefiles._varint(names, q)
        known[at] = (name(at - back) if back else "") + names[q:q + n].decode("utf-8", "replace")
        return known[at]
    for _h, doff, start, count in where:
        folder_ = dirs.get(doff, "").lower(); ok = [i + 1 for i, x in enumerate(exts) if x in WANT and folder_.startswith(WANT[x])]
        if not ok: continue
        r = recs[start:start + count]
        for x in r[np.isin(r["fl"] >> 8, ok)]:
            path = folder_ + "/" + name(int(x["name"])).lower() + exts[(int(x["fl"]) >> 8) - 1]
            if path.endswith(("_n.dds", "_sp.dds", "_d.dds", "_normal.dds", "_dmap.dds")): continue
            out.append((path, int(x["paz"]), int(x["off"]), int(x["cs"]), int(x["us"]), int(x["fl"]) & 255))
    return out


def _begin(raw, want):
    """The first bytes of a packed file, unpacked by hand (the rest of it has not been read)."""
    out, p, end = bytearray(), 0, len(raw)
    try:
        while p < end and len(out) < want:
            t = raw[p]; p += 1; n = t >> 4
            if n == 15:
                while True:
                    b = raw[p]; p += 1; n += b
                    if b != 255: break
            out += raw[p:p + n]; p += n
            back = raw[p] | raw[p + 1] << 8; p += 2; n = (t & 15) + 4
            if n == 19:
                while True:
                    b = raw[p]; p += 1; n += b
                    if b != 255: break
            at = len(out) - back
            if back >= n: out += out[at:at + n]
            else: out += (out[at:] * (n // back + 1))[:n]
    except (IndexError, ZeroDivisionError): pass
    return bytes(out)


class Store:
    """The files of the world, and what was read of them. files: a stagefiles.GameFiles (its game folder and its cache folder)."""

    def __init__(self, files):
        self.game_dir, self.cache_dir = files.game_dir, files.cache_dir
        self._lock, self._db, self._stamp = threading.RLock(), None, None
        self.clear()

    def clear(self): self.prefabs, self.shapes, self.boxes, self.tiles = {}, {}, {}, {}

    def db(self):
        """The list, after a look whether the game's archives are still the same (some 100 files to ask for: once for each picture)."""
        with self._lock:
            game = str(self.game_dir() or "")
            if not game or not os.path.isdir(game): raise StageError("The game's folder is not known. Set it in the Settings.")
            try: now = repr([VERSION, game] + [(rel, os.stat(os.path.join(game, rel, "0.pamt")).st_mtime_ns, os.stat(os.path.join(game, rel, "0.pamt")).st_size) for rel, _g, _d in gamefiles.group_folders(game)])
            except OSError as x: raise StageError("The game's folder cannot be read (%s)." % x) from None
            if self._db is not None and now == self._stamp: return self._db
            if self._db is not None: self._db.close(); self._db = None
            self.clear(); con = stagefiles.opened(os.path.join(self.cache_dir, "stage-world.db"), now, lambda tmp: self._make(tmp, game, now))
            self._groups = dict(con.execute("select id, rel from groups")); self._game = game
            self._db, self._stamp = con, now
            return con

    def _make(self, tmp, game, now):
        con, rows = sqlite3.connect(tmp), {}
        con.executescript("pragma journal_mode=off; pragma synchronous=off; create table about(k text primary key, v); create table groups(id integer primary key, rel text);"
                          "create table files(path text primary key, grp int, paz int, off int, cs int, us int, fl int) without rowid;"
                          "create table levels(path text primary key, lit int, x0 real, y0 real, z0 real, x1 real, y1 real, z1 real) without rowid;")
        for gi, (rel, _g, _dlc) in enumerate(gamefiles.group_folders(game)):            # an expansion comes later: its files win
            con.execute("insert into groups values(?,?)", (gi, rel))
            for r in _listing(os.path.join(game, *rel.split("/"))): rows[r[0]] = (gi,) + r[1:]
        con.executemany("insert into files values(?,?,?,?,?,?,?)", ((k,) + v for k, v in sorted(rows.items())))
        # the squares of the open world are found by their names; of all other levels the box is needed
        rel = dict(con.execute("select id, rel from groups")); boxes = []
        for p, v in sorted(((p, v) for p, v in rows.items() if p.endswith(".palevel") and not p.startswith(SECTORS)), key=lambda x: x[1][:3]):
            if NOT_LEVELS.search(p.rsplit("/", 1)[1][:-8]): continue
            b = self._box(os.path.join(game, *rel[v[0]].split("/")), v[1:])
            if b: boxes.append((p,) + b)
        con.executemany("insert into levels values(?,?,?,?,?,?,?,?)", boxes)
        con.execute("insert into about values('stamp',?)", (now,)); con.commit(); con.close()

    @staticmethod
    def _box(folder, v):
        """(is it there without the story asking for it, x0, y0, z0, x1, y1, z1) of a level: they stand at its beginning."""
        paz, off, cs, us, fl = v; n = min(cs, 4096)
        try:
            with open(os.path.join(folder, "%d.paz" % paz), "rb") as f: f.seek(off); d = f.read(n)
            if fl == 2 and cs != us: d = _begin(d, 2600) if n < cs else gamefiles.lz4_block(d, us)
            o = SceneFile(d[16:]).root
            a, b = o["_minVerts"], o["_maxVerts"]
        except (OSError, ValueError, IndexError, struct.error): return None
        return (int(o.get("_isLoadable", 1)),) + tuple(a) + tuple(b) if a and b else None

    def _entry(self, path, r): return dict(path=os.path.splitext(path)[0], ext=os.path.splitext(path)[1], dir=os.path.join(self._game, *self._groups[r[0]].split("/")), paz=r[1], offset=r[2], csize=r[3], usize=r[4], flags=r[5])

    def find(self, path):
        with self._lock: r = (self._db or self.db()).execute("select grp, paz, off, cs, us, fl from files where path=?", (path,)).fetchone()
        return self._entry(path, r) if r else None

    def read(self, path):
        """The bytes of a file, or None when the game has none of this name."""
        e = self.find(path)
        if e is None: return None
        try: return gamefiles.read(e)
        except (OSError, ValueError, IndexError, struct.error): return None

    def levels(self, at, radius, more=()):
        """The levels with something near a place: [(path, is it there from the start)]."""
        out, lo, hi = [], at - radius, at + radius
        with self._lock:
            con = self._db or self.db(); got = con.execute("select path, lit from levels where x0<? and x1>? and z0<? and z1>? and y0<? and y1>?", (hi[0], lo[0], hi[2], lo[2], hi[1] + 40, lo[1] - 40)).fetchall()
            out += [(p, bool(lit)) for p, lit in got]
            # things stand up to a few steps outside of the square that names them
            for x in range(int((lo[0] - 70) // SECTOR), int((hi[0] + 70) // SECTOR) + 1):
                for z in range(int((lo[2] - 70) // SECTOR), int((hi[2] + 70) // SECTOR) + 1):
                    n = SECTORS + "sector_%d_%d" % (x, z)
                    for r in con.execute("select path, grp, paz, off, cs, us, fl from files where path=? or path>? and path<?", (n + ".palevel", n + "_", n + "`")).fetchall():
                        if r[0] not in self.boxes: self.boxes[r[0]] = self._box(os.path.join(self._game, *self._groups[r[1]].split("/")), r[2:])
                        b = self.boxes[r[0]]
                        if b and b[1] < hi[0] and b[4] > lo[0] and b[3] < hi[2] and b[6] > lo[2] and b[2] < hi[1] + 40 and b[5] > lo[1] - 40: out.append((r[0], bool(b[0])))
        return sorted(out)


_stores, _stores_lock = weakref.WeakKeyDictionary(), threading.Lock()


def store(files):
    """The one Store that belongs to these files."""
    with _stores_lock:
        if files not in _stores: _stores[files] = Store(files)
        return _stores[files]


# ------------------------------------------------------------------------------------------------- levels and prefabs

class Changed(ObjList):
    """A list as a level or a prefab has it: also what it takes out of the list it changes (gone), or that it takes its place (whole)."""
    __slots__ = ("gone", "whole")


class Placed(SceneFile):
    """The objects of a level's second part, or of a prefab: the same as a scene file (sceneio.py), but many trees in one file, each
    beginning where a table says: u32 how many, u32 end, then u32 class, 8 bytes, u32 place, u32 size each. A prefab has one list of texts
    less. An object that cannot be read is left out, the others are not harmed. .roots: [Obj]"""

    def _header(self, p):
        if self.base: return super()._header(p)
        d, q = self.data, p + 2                                             # a prefab: the second list of texts is put in, empty

        def skip(q): return q + 4 + U32.unpack_from(d, q)[0]
        for _ in range(U16.unpack_from(d, p)[0]):
            q = skip(q); m = U16.unpack_from(d, q)[0]; q += 2
            for _ in range(m): q = skip(skip(q)) + 8
        n = U32.unpack_from(d, q)[0]; q += 4
        for _ in range(n): q = skip(q)
        self.data = d[:q] + bytes(4)
        super()._header(p)
        self.data = d
        return q

    def _root(self, p):
        d = self.data; n = U32.unpack_from(d, p)[0]; self.roots, self.bad = [], 0
        if n > 1000000 or p + 8 + 20 * n > len(d): raise SceneError("bad list of objects")
        for i in range(n):
            cls, number, at, _size = struct.unpack_from("<I8sII", d, p + 8 + 20 * i)
            try:
                q = at + self.base; m = U16.unpack_from(d, q)[0]; o = Obj(self, cls, 0, number)
                self._values(o, d[q + 2:q + 2 + m], q + 6 + m); self.roots.append(o)
            except (SceneError, struct.error, IndexError, RecursionError): self.bad += 1
        self.root, self.tail = self.roots[0] if self.roots else None, b""

    def _values(self, o, mask, p):
        d, fields, bits = self.data, self.classes[o.cls][1], int.from_bytes(mask, "little")
        if bits >> len(fields): raise SceneError("bad mask at %x" % p)
        for i, (_name, _typ, kind, size, flags) in enumerate(fields):
            there = bits >> i & 1
            if kind in LISTS:
                if not there and (not flags & 0x1000 or flags & 0x82): continue
                b = d[p]
                if b == 1: p += 1; o.vals[i] = None if there else EMPTY; continue
                n = U32.unpack_from(d, p + 1)[0]; p += 5
                if b or n > 1000000: raise SceneError("bad list at %x" % p)
                if kind == 3: o.vals[i] = d[p:p + n * size]; p += n * size
                elif kind == 10:
                    t = []
                    for _ in range(n): x, p = self._str(p); t.append(x)
                    o.vals[i] = t
                else:
                    head = d[p:p + 13]; p += 13; k = U32.unpack_from(head, 9)[0]; whole = k == 0xFFFFFFFF
                    if whole: k = 0
                    if p + 8 * k > len(d): raise SceneError("bad list at %x" % p)
                    v = Changed(head, []); v.gone, v.whole = [d[p + 8 * j:p + 8 * j + 8] for j in range(k)], whole; p += 8 * k
                    for _ in range(n): x, p = self._object(p); v.objs.append(x)
                    o.vals[i] = v
            elif not there: continue
            elif kind in (0, 2): o.vals[i] = d[p:p + size]; p += size
            elif kind == 1: o.vals[i], p = self._str(p)
            elif kind == 4: o.vals[i], p = self._object(p)
            elif kind == 5:
                p += 1; o.vals[i] = None
                if d[p - 1] == 1: o.vals[i], p = self._object(p)
            else: raise SceneError("unknown kind %d" % kind)
        return p


def read_level(d):
    """The objects of a level: its first part describes the level itself, the second one has the objects (a few have none)."""
    i = d.find(MAGIC, d.find(MAGIC) + 4)
    return Placed(d[i - 16:]).roots if i >= 16 else []


def _mats(t):
    """4x4 for row vectors of places as the game writes them: size x y z, turn x y z w, place x y z."""
    if len(t) == 10:                                                         # one place, by far the most often: done by hand, ten times as fast
        a, b, c, x, y, z, w, i, j, k = map(float, t); n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0; x, y, z, w = x / n, y / n, z / n, w / n
        return np.array([[[a * (1 - 2 * (y * y + z * z)), a * 2 * (x * y + z * w), a * 2 * (x * z - y * w), 0], [b * 2 * (x * y - z * w), b * (1 - 2 * (x * x + z * z)), b * 2 * (y * z + x * w), 0],
                          [c * 2 * (x * z + y * w), c * 2 * (y * z - x * w), c * (1 - 2 * (x * x + y * y)), 0], [i, j, k, 1]]])
    t = np.asarray(t, float).reshape(-1, 10); m = np.zeros((len(t), 4, 4)); m[:, 3, 3] = 1
    m[:, :3, :3] = mats_of(t[:, 3:7]) * t[:, :3, None]; m[:, 3, :3] = t[:, 7:10]
    return m


class Node:
    """An object with its shapes and the objects that hang on it, put together from prefabs and changes. It is never changed again."""
    __slots__ = ("place", "shapes", "kids", "_flat")

    def __init__(self, place=None, shapes=None, kids=None): self.place, self.shapes, self.kids, self._flat = place, shapes or {}, kids or {}, None

    def flat(self):
        """[(file of a shape, its places (n, 4, 4))] in the axes of this object."""
        if self._flat is None:
            out = {}
            for s in self.shapes.values():
                if s["on"]:
                    for path, m in s["groups"].values() if s["groups"] else [(s["path"], s["place"])]:
                        if path: out.setdefault(path, []).append(np.eye(4)[None] if m is None else m)
            for k in self.kids.values():
                for path, m in k.flat(): out.setdefault(path, []).append(m if k.place is None else m @ k.place)
            self._flat = [(p, np.concatenate(m)) for p, m in out.items()]
        return self._flat


def _merged(o, field, old, make):
    """The list `field` of an object over what its prefab has: {number: thing}."""
    v = o.vals.get(o.field(field)) if o.field(field) is not None else None
    if not isinstance(v, Changed): return old
    out = {} if v.whole else dict(old)
    for g in v.gone: out.pop(g, None)
    for x in v.objs:
        k = bytes(x.number[:8])
        new = make(x, out.get(k) if x.kind == 1 else None)
        if new is not None: out[k if x.kind == 1 or k not in out else (k, len(out))] = new
    return out


def _file(o):
    for f in ("_staticMeshInstanceFileName", "_objectFilename"):
        c = o.child(f)
        if c is not None and c["_path"]: return c["_path"].lower().lstrip("/")
    return ""


def _group(o, old):
    t = o.vals.get(o.field("_transforms"))
    m = _mats(np.frombuffer(t, "<f4")) if isinstance(t, bytes) and t else None
    return (_file(o) or (old[0] if old else ""), m if m is not None else old[1] if old else None)


def _shape(o, old):
    """A component that is to be seen: a shape, a group of shapes, a tree."""
    if not (o.name.endswith("MeshComponent") or o.name in ("MeshGroupComponent", "TreeComponent")) or o.name == "HoudiniSubnetInputMeshComponent": return None
    s = dict(old) if old else {"on": True, "path": "", "place": None, "groups": {}}
    if o.has("_isEnable"): s["on"] = bool(o["_isEnable"])
    if o.has("_opacity") and o["_opacity"] < .05: s["on"] = False
    s["path"] = _file(o) or s["path"]
    if o.has("_offsetTransform"): s["place"] = _mats(o["_offsetTransform"])
    s["groups"] = _merged(o, "_meshGroupInfo", s["groups"], _group)
    return s


def _node(st, o, old=None, deep=0):
    """An object of a level or a prefab as a Node. Its class is "SceneObject" or the prefab it is made from; old: what it changes."""
    base = old if old is not None else st_prefab(st, o.name, deep) if ".prefab" in o.name else None
    base = base or Node()
    place = _mats(o["_worldTransform"])[0] if o.has("_worldTransform") else base.place
    if deep > 24: return Node(place)
    shapes = _merged(o, "_components", base.shapes, _shape)
    kids = _merged(o, "_childSceneObjects", base.kids, lambda x, was: _node(st, x, was, deep + 1))
    if shapes is base.shapes and kids is base.kids:
        n = Node(place, shapes, kids); n._flat = base.flat(); return n         # nothing is different: what was worked out for the prefab holds
    return Node(place, shapes, kids)


def st_prefab(st, path, deep=0):
    path = path.lower().strip("/")
    if path not in st.prefabs:
        st.prefabs[path] = Node()                                            # (one that contains itself stays empty)
        a, _, b = path.partition("/"); d = st.read(a + "/bin__/" + b)
        if d:
            try:
                r = Placed(d).roots
                if r: st.prefabs[path] = _node(st, r[0], None, deep + 1)
            except (SceneError, struct.error, IndexError): pass
    return st.prefabs[path]


# ------------------------------------------------------------------------------------------------- shapes

class Shape:
    """A shape of the game at several details. box; lods: [(how far off it can be in metres, triangles, reads its pieces)], finest
    first; a piece = (material, P, UV, F)."""

    def __init__(self, box, lods): self.box, self.lods, self._got = box, lods, {}

    def pieces(self, i):
        if i not in self._got: self._got[i] = self.lods[i][2]()
        return self._got[i]


def _numbers(s): return [float(x) for x in re.findall(r"[-\d.]+(?:e-?\d+)?", s)]


def materials(x):
    """{piece of a shape: its material} out of a .pami (text): picture, tint (amounts of light the picture is multiplied with),
    colour (the mean of the whole, screen colours), and what it is: water, clear (glass), cut (holes where its picture is see-through)."""
    out = {}
    for m in re.finditer(r'<Material PrimitiveName="([^"]*)"\s*>(.*?)</Material>', x, re.S):
        s = m.group(2); kind = (re.search(r'MaterialName="([^"]*)"', s) or [0, ""])[1]
        if NOT_MATERIALS.search(kind): out.setdefault(m.group(1).lower(), None); continue
        pic = re.search(r'Name="_baseColorTexture" Value="([^"]+)"', s); tint = re.search(r'Name="_tintColor" Value="([^"]+)"', s)
        c = re.search(r'<RepresentColor x="([^"]+)" y="([^"]+)" z="([^"]+)"', s)
        t = (_numbers(tint.group(1)) + [1, 1, 1])[:3] if tint else [1, 1, 1]
        out.setdefault(m.group(1).lower(), dict(picture=pic.group(1).lower().lstrip("/") if pic else "", tint=tuple(round(float(v), 4) for v in stagefiles.to_light(t)), shader=kind,
                                               colour=tuple(round(float(v), 3) for v in c.groups()) if c else (.5, .5, .5), water=bool(WATER.search(kind)), clear=bool(CLEAR.search(kind)), cut=bool(CUT.search(kind))))
    return out


def _still(d, mats, prims):
    """The finest detail of a shape (.pam)."""
    parts, _box = stagefiles.read_pam(d)
    return [(mats.get(n), P, UV, F) for (_t, P, UV, F), n in zip(parts, prims) if len(F) and mats.get(n) is not None]


VERT = np.dtype([("p", "<u2", (3,)), ("_", "<u2"), ("uv", "<f2", (2,)), ("r", "V8")])


def lods_of(d):
    """A .pamlod: (box, [(how far off, triangles, [(piece, vertices, corners)], place, packed size, size)]), finest first."""
    n, b = struct.unpack_from("<II", d, 0)
    if not 0 < n <= 32 or not 0x50 < b < len(d): raise StageError("not a file of coarser shapes")
    box, far, p, out = struct.unpack_from("<6f", d, 0x10), struct.unpack_from("<%df" % n, d, 0x28), 0x54, []
    for k in range(1, n + 1):
        while True:                                                          # between two details stand things of other kinds, of any length: the next one is found by its look
            p = d.find(U32.pack(k), p, b)
            if p < 0 or p + 24 > b: raise StageError("a file of coarser shapes laid out in a way that is not known")
            _no, m, vc, ic, v0, i0 = struct.unpack_from("<6I", d, p)
            if 0 < m <= 512 and vc and ic and ic % 3 == 0 and not v0 and not i0 and p + 8 + 536 * m <= b and 32 < d[p + 24] < 127: break
            p += 1
        parts = []
        for i in range(m):
            q = p + 8 + 536 * i; vc, ic = struct.unpack_from("<II", d, q)
            parts.append((d[q + 272:q + 528].split(b"\0")[0].decode("ascii", "replace").lower(), vc, ic))
        out.append(parts); p += 8 + 536 * m
    # right before the shapes: where each detail lies: (packed size or 0, place, size)
    sizes = [sum(v * 20 + i * 2 for _n, v, i in parts) for parts in out]
    at = d.find(struct.pack("<II", b, sizes[0]), p - 4, b)
    if at < 0: raise StageError("a file of coarser shapes laid out in a way that is not known")
    got = []
    for k, parts in enumerate(out):
        place, size, packed = struct.unpack_from("<III", d, at + 12 * k)
        if size != sizes[k] or place + (packed or size) > len(d): raise StageError("a file of coarser shapes laid out in a way that is not known")
        got.append((float(far[k]), sum(i for _n, _v, i in parts) // 3, parts, place, packed, size))
    return (np.array(box[:3], float), np.array(box[3:], float)), got


def _coarse(d, box, lod, mats):
    _far, _n, parts, place, packed, size = lod
    g = d[place:place + (packed or size)]
    if packed: g = gamefiles.lz4_block(g, size)
    out, a, q = [], 0, 20 * sum(v for _n, v, _i in parts)
    for n, v, i in parts:
        r = np.frombuffer(g, VERT, v, a); a += 20 * v
        F = np.frombuffer(g, "<u2", i, q).reshape(-1, 3).astype(int); q += 2 * i
        if len(F) and F.max() < v and mats.get(n) is not None: out.append((mats[n], box[0] + r["p"].astype(float) / 65535 * (box[1] - box[0]), np.nan_to_num(r["uv"].astype(float)), F))
    return out


def _still_shape(st, path):
    if path.endswith(".pami"):
        x = st.read(path)
        if x is None: return None
        x = x.decode("utf-8-sig", "replace"); mats = materials(x)
        m = re.search(r'<StaticMesh Path="([^"]+)"', x); path = m.group(1).lower().lstrip("/") if m else path[:-1]
    else: mats = None
    d = st.read(path)
    if d is None or not path.endswith(".pam"): return None
    n = U32.unpack_from(d, 0x10)[0]; box = struct.unpack_from("<6f", d, 0x14); box = np.array(box[:3], float), np.array(box[3:], float)
    if not 0 < n <= 512 or 0x410 + 536 * n > len(d): return None
    heads = [struct.unpack_from("<II", d, 0x410 + 536 * i) for i in range(n)]
    prims = [d[0x410 + 536 * i + 272:0x410 + 536 * i + 528].split(b"\0")[0].decode("ascii", "replace").lower() for i in range(n)]
    if mats is None: mats = {p: dict(picture="object/texture/" + d[0x420 + 536 * i:0x520 + 536 * i].split(b"\0")[0].decode("ascii", "replace").lower(), tint=(1., 1., 1.), colour=(.5, .5, .5), shader="", water=False, clear=False, cut=False) for i, p in enumerate(prims)}
    if not any(mats.get(p) for p in prims): return None
    lods, tris = [(0.0, sum(i for _v, i in heads) // 3, lambda: _still(d, mats, prims))], sum(i for _v, i in heads) // 3
    e = st.read(path + "lod") if tris > 60 else None
    if e:
        try:
            b2, more = lods_of(e)
            for l in more:
                if l[1] < lods[-1][1]: lods.append((l[0], l[1], lambda l=l: _coarse(e, b2, l, mats)))
        except (StageError, struct.error): pass
    size, last = float(np.linalg.norm(box[1] - box[0])), lods[-1]
    for part, many in ((40, 1000), (16, 1000)):                              # the game has none that is coarse: made here, by melting near points together
        if last[1] > many:
            def make(cell=size / part):
                out = []
                for mt, P, UV, F in last[2]():
                    P, F, UV = stagefiles.coarser(P, F, cell, UV)
                    if len(F): P, F, UV = stagefiles.used_only(P, F, UV); out.append((mt, P, UV, F))
                return out
            lods.append((max(size / part * MELTED, last[0] * 1.5), int(min(last[1] * .6, part * part)), make))      # (thin parts break: only for what is far off)
    return Shape(box, lods)


def _tree_shape(st, path):
    """A tree or a bush (.pat): all points (32 bytes each) of all details, all corners, then which part has which material."""
    d = st.read(path)
    if d is None or d[:4] != b"PAR ": return None
    box = struct.unpack_from("<6f", d, 0x10); box = np.array(box[:3], float), np.array(box[3:], float); n = U32.unpack_from(d, 0x28)[0]
    if not 0 < n <= 8: return None
    ends = (0,) + struct.unpack_from("<%dI" % n, d, 0x30); q = 0x30 + 4 * n + 32 * ends[-1]
    ie = struct.unpack_from("<%dI" % (n + 1), d, q); i0 = q + 4 * n + 4; e = i0 + 2 * ie[-1]
    de = struct.unpack_from("<%dI" % (n + 1), d, e); draws = np.frombuffer(d, "<u4", 4 * de[-1], e + 4 * n + 4).reshape(-1, 4)
    V = np.frombuffer(d, np.dtype([("p", "<u2", (3,)), ("_", "V6"), ("uv", "<f2", (2,)), ("r", "V16")]), ends[-1], 0x30 + 4 * n)
    # the names of the materials and their pictures stand at the end: <name>_mat, <name>_color.tga ...
    mats = []
    for m in re.finditer(rb"([\w\-.]+?)_mat\b|([\w\-.]+?_color)\.tga", d[e:]):
        if m.group(1): mats.append(None)
        elif mats and mats[-1] is None:
            pic = m.group(2).decode().lower(); leaf = not pic.startswith(("bark", "trunk", "wood", "root", "stump"))
            mats[-1] = dict(picture="tree/texture/" + pic + ".dds", tint=(1., 1., 1.), colour=(.25, .32, .14) if leaf else (.33, .27, .2), shader="Tree", water=False, clear=False, cut=leaf)

    def pieces(l):
        out, v = [], V[ends[l]:ends[l + 1]]; P = box[0] + v["p"].astype(float) / 65535 * (box[1] - box[0]); UV = np.nan_to_num(v["uv"].astype(float))
        for no, _kind, first, count in draws[de[l]:de[l + 1]].tolist():
            F = np.frombuffer(d, "<u2", count // 3 * 3, i0 + 2 * (ie[l] + first)).reshape(-1, 3).astype(int); m = mats[no] if no < len(mats) else None
            if m and len(F) and F.max() < len(P): p, f, uv = stagefiles.used_only(P, F, UV); out.append((m, p, uv, f))
        return out
    size = float(np.linalg.norm(box[1] - box[0]))
    return Shape(box, [(size * x, (ie[l + 1] - ie[l]) // 3, lambda l=l: pieces(l)) for l, x in zip(range(n), (0, .004, .008, .015, .03, .05, .08, .1))])


def shape(st, path):
    """The Shape of a file a level names, or None when there is nothing to see or to read."""
    if path not in st.shapes:
        try: st.shapes[path] = _tree_shape(st, path) if path.endswith(".pat") else _still_shape(st, path)
        except (StageError, ValueError, struct.error, IndexError): st.shapes[path] = None
    return st.shapes[path]


def picture(files, path, most=256, see=False):
    """A picture of the game as a small file for the page: JPEG, or PNG with its see-through parts (see: for pieces with "cut" or
    "clear"). None when there is none, or when it is of a kind that cannot be read."""
    e = store(files).find(path)
    if e is None: return None
    # as in stagefiles.small_picture, but with what is see-through, with pictures of a few points, and only the small copy is read
    try:
        plain = e["flags"] in (0, 1)
        if plain:
            with open(os.path.join(e["dir"], "%d.paz" % e["paz"]), "rb") as f:
                f.seek(e["offset"]); d = f.read(min(e["csize"], 148)); long = e["csize"]
        else: d = gamefiles.read(e); long = len(d)
        if d[:4] != b"DDS " or len(d) < 128: return None
        h, w = struct.unpack_from("<II", d, 12); n = max(1, U32.unpack_from(d, 28)[0]); kind = d[84:88]; head = 148 if kind == b"DX10" else 128
        form = U32.unpack_from(d, 128)[0] if kind == b"DX10" else 0; at, much = 0, long
        block = 8 if kind in (b"DXT1", b"BC4U", b"ATI1") or form in (71, 72, 80) else 16 if kind in (b"DXT3", b"DXT5", b"BC5U", b"ATI2") or form in (74, 75, 77, 78, 83, 95, 98, 99) else 0
        if block:
            raw = [max(1, (w >> i) + 3 >> 2) * max(1, (h >> i) + 3 >> 2) * block for i in range(n)]
            have = raw if long >= head + sum(raw) else [x if 0 < x < r else r for x, r in zip((U32.unpack_from(d, 32 + 4 * i)[0] if i < 4 else 0 for i in range(n)), raw)]
            i = next((i for i in range(n) if max(w >> i, h >> i) <= most), n - 1); at, much = head + sum(have[:i]), have[i]
        if plain:
            with open(os.path.join(e["dir"], "%d.paz" % e["paz"]), "rb") as f: f.seek(e["offset"] + at); m = f.read(min(much, e["csize"] - at))
        else: m = d[at:at + much]
        if block:
            if much != raw[i]: m = gamefiles.lz4_block(m, raw[i])
            one = bytearray(d[:head]); struct.pack_into("<II", one, 12, max(1, h >> i), max(1, w >> i)); struct.pack_into("<I", one, 20, raw[i]); struct.pack_into("<I", one, 28, 1); m = bytes(one) + m
        d = m
        im = Image.open(io.BytesIO(d)); im = im.convert("RGBA" if see else "RGB"); im.thumbnail((most, most)); out = io.BytesIO()
        if see: im.save(out, "PNG", compress_level=3)
        else: im.save(out, "JPEG", quality=82)
        return out.getvalue()
    except (OSError, ValueError, IndexError, struct.error, NotImplementedError): return None


# ------------------------------------------------------------------------------------------------- the ground

def _tile(st, i, j):
    """The heights of a square of 1024 m: 512 x 512, first row = the far end (z), first column = the small x; None where there is none."""
    if (i, j) not in st.tiles:
        d, x = st.read(GROUND + "height16f/terrain_%d_%d_height_h.dds" % (i, j)), st.read(GROUND + "heighttable/sector_%d_%d.xml" % (i, j))
        t, v = None, [re.search(rb'%s\W+(?:type="[^"]+">)?([-\d.]+)' % k, x or b"") for k in (b"_heightRange", b"_heightOffset")]
        if d and all(v) and d[:4] == b"DDS " and struct.unpack_from("<II", d, 12) == (512, 512) and len(d) >= 128 + 524288:
            t = float(v[1].group(1)) + np.frombuffer(d, "<u2", 262144, 128).reshape(512, 512) / 65535.0 * float(v[0].group(1))
        if len(st.tiles) > 40: st.tiles.clear()
        st.tiles[i, j] = t
    return st.tiles[i, j]


def _heights(st, kx, kz):
    """The heights at these numbers of steps of 2 m (nan = none)."""
    out = np.full(np.broadcast(kx, kz).shape, np.nan); kx, kz = np.broadcast_to(kx, out.shape), np.broadcast_to(kz, out.shape); i, j = kx // 512, kz // 512
    for a, b in {*zip(i.ravel().tolist(), j.ravel().tolist())}:
        t = _tile(st, a, b)
        if t is not None: m = (i == a) & (j == b); out[m] = t[511 - (kz[m] - b * 512), kx[m] - a * 512]
    return out


def height(st, x, z):
    """How high the ground is at a place of the world (nan = none)."""
    x, z = np.asarray(x, float) / STEP - .5, np.asarray(z, float) / STEP - .5
    a, b = np.floor(x).astype(int), np.floor(z).astype(int); u, v = x - a, z - b
    return (_heights(st, a, b) * (1 - u) + _heights(st, a + 1, b) * u) * (1 - v) + (_heights(st, a, b + 1) * (1 - u) + _heights(st, a + 1, b + 1) * u) * v


def _ground(st, at, radius, holes):
    """The ground within a radius: (P in the world, F, colour (screen colours)), or None. holes: boxes (4x4 from the world into the
    axes of the cutter, a box 1 x 1 x 1 standing on its place) the game cuts out of it, where one can go down."""
    a = np.arange(int((at[0] - radius) // STEP), int((at[0] + radius) // STEP) + 2); b = np.arange(int((at[2] - radius) // STEP), int((at[2] + radius) // STEP) + 2)
    kx, kz = np.meshgrid(a, b); y = _heights(st, kx, kz)
    P = np.stack([(kx + .5) * STEP, y, (kz + .5) * STEP], -1).reshape(-1, 3); n = len(a)
    q = (np.arange(len(b) - 1)[:, None] * n + np.arange(n - 1)).ravel()
    F = np.concatenate([np.stack([q, q + n, q + 1], 1), np.stack([q + 1, q + n, q + n + 1], 1)])
    c = P[F].mean(1); keep = np.isfinite(c).all(1) & (np.hypot(c[:, 0] - at[0], c[:, 2] - at[2]) < radius)
    for m in holes: keep &= ~(np.abs(c @ m[:3, :3] + m[3, :3] - (0, .5, 0)) < .5).all(1)
    if not keep.any(): return None
    P, F = stagefiles.used_only(P, F[keep]); C = np.full((len(P), 3), (.36, .34, .26))
    i, j = np.floor(P[:, 0] / TILE).astype(int), np.floor(P[:, 2] / TILE).astype(int)
    for u, v in {*zip(i.tolist(), j.tolist())}:
        d = st.read(GROUND + "color/terrain_%d_%d_color_c.dds" % (u, v))
        try: pic = stagefiles.small_picture(d, 512) if d else None
        except Exception: pic = None                                         # a kind of picture that is not known: the plain colour stays
        if pic is not None:
            m = (i == u) & (j == v); h, w = pic.shape[:2]
            C[m] = pic[np.clip(((1 - (P[m, 2] / TILE - v)) * h).astype(int), 0, h - 1), np.clip(((P[m, 0] / TILE - u) * w).astype(int), 0, w - 1)]
    return P, F, C


# ------------------------------------------------------------------------------------------------- all of it

def _phases(levels, more):
    """Which of these levels are there. A building site, a shop or a castle has a level for each stage of the story (name_phase00_00,
    name_phase01_00 ...): the game's own rules choose one while playing; here it is the first one that is there from the start."""
    first, out, off = {}, [], []
    for p, lit in levels:
        n = p.rsplit("/", 1)[1][:-8]; m = re.match(r"(.+?)_phase_?(\d+)", n)
        if lit and m and n not in more: first[m.group(1)] = min(first.get(m.group(1), "99"), m.group(2))
    for p, lit in levels:
        n = p.rsplit("/", 1)[1][:-8]; m = re.match(r"(.+?)_phase_?(\d+)", n)
        if NOT_LEVELS.search(n): continue
        (out if n in more or lit and (not m or first[m.group(1)] == m.group(2)) else off).append((n, p))
    return out, off


def _chosen(off, tri, size, far, area, on, most):
    """Which detail for which thing: its number for each, or one more than there are = left out. off, tri (things, details): how far off the
    shape is in metres (inf = no such detail) and its triangles.

    Each detail has a price (triangles) and leaves something wrong in the picture: an outline off by so much, or, when the thing is left
    out, all of it. The best for a limit is the least of "wrong + price x triangles" for each, the price raised until all of it fits."""
    n, deep = off.shape; there = np.isfinite(off); without = np.minimum(area / far ** 2, 6)[:, None] + 1e-9
    outline = OUTLINE * np.maximum(np.where(there, off, 0) / far[:, None], .001) * (size / far)[:, None]
    broken = np.minimum(BROKEN * np.where(there, off, 0) / size[:, None], .97)               # off by a sixth of its size nothing can be known again; still better than nothing
    wrong = np.concatenate([np.where(there, without * np.maximum(outline / (outline + without), broken), np.inf), without], 1) * on[:, None]
    cost = np.concatenate([tri, np.zeros((n, 1))], 1); lo, hi, all_ = -9.0, 1.0, np.arange(n)
    for _ in range(24):
        mid = (lo + hi) / 2
        if cost[all_, np.argmin(wrong + 10 ** mid * cost, 1)].sum() > most: lo = mid
        else: hi = mid
    return np.argmin(wrong + 10 ** hi * cost, 1)


def around(files, at, turn, radius=60.0, most=300000, spots=(), more=()):
    """What stands within `radius` metres of a place of the world, in the axes of the scene.

    files   a stagefiles.GameFiles; at, turn: the scene's place and its 3x3 turn (row vectors), as Stage.world() has them
    most    about how many triangles there may be: far things become coarser and the smallest are left out until it fits
    spots   places in the scene's axes where somebody stands or a camera is: what is near one of them stays detailed ((0, 0, 0) if none)
    more    names of levels that only are there at some point of the story, to be shown as well (see "off")

    {"pieces": [...]      each {"P": (n, 3), "F": (m, 3), "UV": (n, 2) or None, "picture": file of the game or "", "tint": r g b, amounts of
                          light to multiply the picture with, "colour": r g b, its mean in screen colours (for when the picture cannot be
                          read), "C": (n, 3) screen colours of the points or None, "kind": "thing", "tree", "water" or "ground",
                          "over": a roof or a ceiling, "cut": see-through where its picture is, "clear": glass}
     "under": the place lies below the ground (what stands on the ground above it is left out, and so is the ground),
     "triangles", "things" (how many were placed), "left" (how many were left out as too small),
     "levels": the levels used, "off": {level that belongs to another stage of the story: how many things it would add here} (siege works,
     a finished house ...; to be named in `more`), "doors": [places of doors] (they stand as the level has them: shut)}"""
    st = store(files); at, turn = np.asarray(at, float), np.asarray(turn, float); st.db()
    eyes = np.asarray(spots, float).reshape(-1, 3) if len(spots) else np.zeros((1, 3))
    floor = float(np.median(eyes[:, 1])) if len(spots) else 0.0
    levels, off = _phases(st.levels(at, radius), set(more))
    todo, holes, used, hidden = {}, [], [], {}
    top = height(st, at[0], at[2]); under = bool(np.isfinite(top) and top - at[1] > 3); low = at[1] + eyes[:, 1].min() - 3

    def things(p):
        """[(file of a shape, its places in the world)] of a level."""
        d = st.read(p)
        try: roots = read_level(d) if d else []
        except (SceneError, struct.error, IndexError): roots = []
        for o in roots:
            n = _node(st, o)
            for path, m in n.flat(): yield path, m if n.place is None else m @ n.place

    def seen_here(c, ext):
        """Not on the other side of the ground (c, ext: the middles and the half sizes of boxes in the world)."""
        if under: return ~(c[:, 1] > np.nan_to_num(height(st, c[:, 0], c[:, 2]), nan=1e9) - 1)
        y = c[:, 1] + ext[:, 1]; ok = y > low                                # a cellar, the foot of a rock: all of it well below the ground, wherever one looks at its box
        for i, j in ((0, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)): ok |= ~(y < height(st, c[:, 0] + i * ext[:, 0], c[:, 2] + j * ext[:, 2]) - 1)
        return ok

    def here(got):
        """How many of these things are near and to be seen."""
        m = [m for path, m in got if path.endswith((".pami", ".pat")) and not NOT_SHAPES.search(path)]
        if not m: return 0
        m = np.concatenate(m); m = m[np.hypot(m[:, 3, 0] - at[0], m[:, 3, 2] - at[2]) < radius]
        return int(seen_here(m[:, 3, :3], np.ones((len(m), 3))).sum())
    for name, p in levels:
        got = list(things(p))
        for path, m in got: todo.setdefault(path, []).append(m)
        if name not in used and here(got): used.append(name)
    for name, p in off:
        n = here(things(p))
        if n: hidden[name] = n
    todo = {p: np.concatenate(m) for p, m in todo.items()}
    # near enough? first by the place alone (a shape is seldom bigger than 60 m), then by its box
    back = np.eye(4); back[:3, :3] = turn.T; back[3, :3] = -at @ turn.T        # from the world to the scene
    rows, shapes = [], []
    for path, m in sorted(todo.items()):
        ok = np.isfinite(m).all((1, 2)) & (np.hypot(m[:, 3, 0] - at[0], m[:, 3, 2] - at[2]) < radius + 60)
        if "terrain_clipper" in path: holes += list(m[ok])
        if not ok.any() or NOT_SHAPES.search(path): continue
        s = shape(st, path)
        if s is None: continue
        m = m[ok]; mid, half = (s.box[0] + s.box[1]) / 2, (s.box[1] - s.box[0]) / 2
        c = mid @ m[:, :3, :3] + m[:, 3, :3]; ext = np.abs(m[:, :3, :3] * half[:, None]).sum(1)              # its box in the world
        ok = np.hypot(np.maximum(np.abs(c[:, 0] - at[0]) - ext[:, 0], 0), np.maximum(np.abs(c[:, 2] - at[2]) - ext[:, 2], 0)) < radius
        if ok.any(): ok[ok] = seen_here(c[ok], ext[ok])
        if not ok.any(): continue
        m, c = m[ok] @ back, c[ok]; big = np.cbrt(np.abs(np.linalg.det(m[:, :3, :3]))); e = np.sort(2 * half)
        size = 2 * np.linalg.norm(half) * big; c = (c - at) @ turn.T
        # how far it is: from all the spots together, the nearest one counting more (a crowd stands near everything)
        x = np.maximum(np.linalg.norm(c[:, None] - eyes[None], axis=2) - size[:, None] / 2, np.maximum(size * PART, 1.5)[:, None]) ** -2.0; far = (.8 * x.mean(1) + .2 * x.max(1)) ** -.5
        # what somebody stands on must not be missing: one of the spots is within its box, seen from above, and not far over it
        q = np.abs((eyes[None] - m[:, None, 3, :3]) @ np.linalg.pinv(m[:, :3, :3]) - mid) - half; on = ((q[..., 0] < 0) & (q[..., 2] < 0) & (q[..., 1] < .5)).mean(1)
        shapes.append((path, s, m)); rows.append((np.full(len(m), len(shapes) - 1), np.arange(len(m)), big, size, far, e[1] * e[2] * big * big * (.3 if "/weed_" in path else 1), 1 + 12 * on))
    if rows: who, nth, big, size, far, area, on = (np.concatenate(x) for x in zip(*rows))
    else: who = nth = np.zeros(0, int); big = size = far = area = on = np.zeros(0)
    deep = max([len(s.lods) for _p, s, _m in shapes] or [1]); err, tri = np.full((len(shapes), deep), np.inf), np.zeros((len(shapes), deep))
    for i, (_p, s, _m) in enumerate(shapes): err[i, :len(s.lods)] = [l[0] for l in s.lods]; tri[i, :len(s.lods)] = [l[1] for l in s.lods]
    lod = _chosen(err[who] * big[:, None], tri[who], size, far, area, on, most)
    for _ in range(4):                                                       # how many triangles it really is shows when a shape has been read
        off_by = 0
        for i, l in {*zip(who.tolist(), lod.tolist())}:
            if l == deep: continue
            try: k = sum(len(x[3]) for x in shapes[i][1].pieces(l))
            except (StageError, ValueError, struct.error, IndexError): k = 0; shapes[i][1]._got[l] = []
            off_by += abs(k - tri[i, l]); tri[i, l] = k
        if not off_by or tri[who[lod < deep], lod[lod < deep]].sum() <= most * 1.03 and off_by < most * .05: break
        lod = _chosen(err[who] * big[:, None], tri[who], size, far, area, on, most)
    seen, bins = lod < deep, {}
    for i, (path, s, m) in enumerate(shapes):
        me = (who == i) & seen
        for l in np.unique(lod[me]):
            M = m[nth[me & (lod == l)]]; flip = np.linalg.det(M[:, :3, :3]) < 0; tree = path.endswith(".pat")
            for mt, P, UV, F in s.pieces(int(l)):
                Q = np.einsum("nj,kji->kni", P, M[:, :3, :3]) + M[:, 3, None, :3]; G = np.tile(F, (len(M), 1, 1)).reshape(len(M), -1, 3); G[flip] = G[flip][:, :, ::-1]
                G = G + (np.arange(len(M)) * len(P))[:, None, None]
                kind = "water" if mt["water"] else "tree" if tree else "thing"
                bins.setdefault((kind, mt["picture"], mt["tint"], mt["cut"], mt["clear"], bool(OVER.search(path)), "" if mt["picture"] else mt["colour"]), []).append((Q.reshape(-1, 3), np.tile(UV, (len(M), 1)), G.reshape(-1, 3), mt["colour"]))
    pieces = []
    for (kind, picture, tint, cut, clear, over, _c), got in sorted(bins.items(), key=lambda x: repr(x[0])):
        n = np.cumsum([0] + [len(g[0]) for g in got])
        P, UV, F = np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got]), np.concatenate([g[2] + k for g, k in zip(got, n)])
        T = P[F]; keep = np.hypot(*(T.mean(1)[:, [0, 2]]).T) < radius + 25                                      # the far ends of something very big
        flat = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); flat = np.abs(flat[:, 1]) > .35 * np.linalg.norm(flat, axis=1)
        high = keep & (T[..., 1].min(1) > floor + HEAD) & (flat | over) if kind == "thing" else np.zeros(len(F), bool)
        for part, over in ((keep & ~high, False), (high, True)):
            if part.any(): p, f, uv = stagefiles.used_only(P, F[part], UV); pieces.append(dict(P=p, F=f, UV=uv, picture=picture, tint=tint, colour=got[0][3], C=None, kind=kind, over=over, cut=cut, clear=clear))
    if not under:
        boxes = []
        for m in holes: k = np.eye(4); k[:3, :3] = np.linalg.pinv(m[:3, :3]); k[3, :3] = -m[3, :3] @ k[:3, :3]; boxes.append(k)
        g = _ground(st, at, radius, boxes)
        if g: pieces.append(dict(P=(g[0] - at) @ turn.T, F=g[1], UV=None, picture="", tint=(1., 1., 1.), colour=tuple(g[2].mean(0).round(3).tolist()), C=g[2], kind="ground", over=False, cut=False, clear=False))
    doors = [[round(float(v), 2) for v in x[3, :3]] for path, _s, m in shapes if DOOR.search(path) for x in m]
    return dict(pieces=pieces, under=under, triangles=int(sum(len(p["F"]) for p in pieces)), things=int(seen.sum()), left=int((~seen).sum()), levels=used, off=hidden, doors=doors)


def stand(pieces, points, reach=3.0):
    """How high the floor is at some places (n, 3) in the scene's axes: the surface nearest to each, at most `reach` metres over or under
    it (nan = none). The game puts everybody on the ground whose switch "_attachTerrain" is not off, whatever height the scene says; its
    cameras stay where they are. What lies hidden under the ground is no floor."""
    Q = np.asarray(points, float).reshape(-1, 3); out = np.full(len(Q), np.nan)
    T = [p["P"][p["F"]] for p in pieces if p["kind"] in ("thing", "ground")]
    if not T or not len(Q): return out
    G = np.repeat([p["kind"] == "ground" for p in pieces if p["kind"] in ("thing", "ground")], [len(t) for t in T]); T = np.concatenate(T)
    lo, hi = Q.min(0) - (.1, reach, .1), Q.max(0) + (.1, reach, .1); m = ((T.min(1) <= hi) & (T.max(1) >= lo)).all(1); T, G = T[m], G[m]
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); m = np.abs(n[:, 1]) > .5 * np.linalg.norm(n, axis=1); T, G = T[m], G[m]        # nobody stands on a wall
    a, b = T[..., [0, 2]].min(1), T[..., [0, 2]].max(1); cells = np.floor(Q[:, [0, 2]] / 2).astype(int)
    for c in np.unique(cells, axis=0):
        me = np.nonzero((cells == c).all(1))[0]; m = ((a <= 2 * c + 2) & (b >= 2 * c)).all(1); t, g = T[m], G[m]
        if not len(t): continue
        x, z = Q[me, 0][:, None], Q[me, 2][:, None]; (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = (t[:, i].T for i in range(3))
        d = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2); u = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / d; v = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / d
        y = u * y0 + v * y1 + (1 - u - v) * y2; off = np.where((u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6), np.abs(y - Q[me, 1][:, None]), np.inf)
        soil = np.where(np.isfinite(off) & (off < 2) & g, y, -np.inf).max(1); off[y < soil[:, None] - .02] = np.inf
        best = off.argmin(1); ok = off[np.arange(len(me)), best] <= reach; out[me[ok]] = y[np.arange(len(me)), best][ok]
    return out
