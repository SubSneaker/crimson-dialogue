"""What stands around a place of the world (stageworld.py): levels, prefabs, shapes, trees, the ground, out of a made-up game folder that
is written here byte by byte. No file of the game is in the tests.

The made-up place: x 0-256, z 0-256 (one square), the ground rises a little to the east and to the north. A house (floor, wall, roof,
door, the mark for its inside) stands at (100, 100), a second one at (130, 100) without a wall and with a higher roof; a tree; a castle
with two stages of the story; siege works that are not there from the start; a cellar 30 m under all of it."""
import io
import os
import shutil
import struct
import sys
import tempfile
import unittest

import lz4.block
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import gamefiles  # noqa: E402
import scenefixture as X  # noqa: E402
import sceneio  # noqa: E402
import stageworld as W  # noqa: E402
from stageio import StageError  # noqa: E402

U16, U32 = sceneio.U16, sceneio.U32
PLACE, PATH, LIST = ("Transform", 0, 40), ("ReflectObject", 4, 8), ("ReflectObjectPtr", 7, 0)
OBJECT = [("_applyPosition", "bool", 0, 1), ("_worldTransform",) + PLACE, ("_components",) + LIST, ("_childSceneObjects",) + LIST]
MESH = [("_isEnable", "bool", 0, 1), ("_offsetTransform",) + PLACE, ("_objectFilename",) + PATH, ("_staticMeshInstanceFileName",) + PATH, ("_opacity", "float", 0, 4)]
HOUSE = "/object/prefab/house.prefab"
CLASSES = {
    "SceneObject": OBJECT, HOUSE: OBJECT, "/object/prefab/loop.prefab": OBJECT, "MeshComponent": MESH, "TreeComponent": MESH, "LightComponent": MESH[:1],
    "MeshGroupComponent": [("_isEnable", "bool", 0, 1), ("_meshGroupInfo",) + LIST],
    "MeshGroupInfo": [("_staticMeshInstanceFileName",) + PATH, ("_transforms", "Transform", 3, 40)],
    "ResourceReferencePath_StaticMeshInstance": [("_path", "NormalizedPathA", 1, 1)],
}
LEVEL = {"SceneLevelDataReflect": [("_name", "staticstringA", 1, 1), ("_minVerts", "float3", 0, 12), ("_maxVerts", "float3", 0, 12), ("_isLoadable", "bool", 0, 1)]}


# ---- writing the files

def place(x=0, y=0, z=0, size=1.0, quarter=0):
    """A place as the game writes it: size, turn (quarters around y), place."""
    a = quarter * np.pi / 4
    return (size, size, size, 0, float(np.sin(a)), 0, float(np.cos(a)), x, y, z)


def put(o, field, objs, gone=(), whole=False):
    """A list with its head: what is taken out of the prefab's list, or that it takes the place of that list. objs: {number: object}."""
    head = b"\0" + U32.pack(max(objs, default=0)) + bytes(4) + U32.pack(0xFFFFFFFF if whole else len(gone)) + b"".join(struct.pack("<Q", g) for g in gone)
    for n, x in objs.items(): x.number = struct.pack("<Q", n)
    o.vals[o.field(field)] = sceneio.ObjList(head, list(objs.values()))


def thing(f, at=None, shapes=(), kids=None, cls="SceneObject", change=False, **lists):
    o = f.make(cls); o.kind = int(change)
    if at: o["_worldTransform"] = at
    if shapes: put(o, "_components", dict(enumerate(shapes)))
    if kids is not None or lists: put(o, "_childSceneObjects", kids or {}, **lists)
    return o


def mesh(f, path, cls="MeshComponent", **v): return f.make(cls, _staticMeshInstanceFileName=f.make("ResourceReferencePath_StaticMeshInstance", _path=path), **v)


def roots(f, objs):
    """A file with many objects: the second part of a level, or a prefab (only one list of texts, its places counted from its beginning)."""
    w = bytearray(f.prefix)
    def s(b): w.extend(U32.pack(len(b)) + b)
    w += U16.pack(len(f.classes))
    for name, fields in f.classes:
        s(name.encode()); w.extend(U16.pack(len(fields)))
        for a, b, k, z, fl in fields: s(a.encode()); s(b.encode()); w.extend(struct.pack("<HHI", k, z, fl))
    w += U32.pack(0)
    if f.base:
        w += U32.pack(len(f.texts))
        for i, t in f.texts.items(): w.extend(U32.pack(i)); s(t)
    p = len(w); w += U32.pack(len(objs)) + bytes(4 + 20 * len(objs))
    for i, o in enumerate(objs):
        at, m = len(w), f._mask(o); w += U16.pack(len(m)) + m + bytes(4); f._write_values(w, o)
        struct.pack_into("<I8sII", w, p + 8 + 20 * i, o.cls, struct.pack("<Q", i), at - f.base, len(w) - at)
    U32.pack_into(w, p + 4, len(w) - f.base)
    return bytes(w)


def prefab(make):
    f = X.blank(CLASSES, "SceneObject", False)
    return roots(f, [make(f)])


def level(make, lo=(0, 0, 0), hi=(256, 100, 256), there=1):
    a = X.blank(LEVEL, "SceneLevelDataReflect", True); a.root["_name"] = "test"; a.root["_minVerts"], a.root["_maxVerts"], a.root["_isLoadable"] = lo, hi, there
    f = X.blank(CLASSES, "SceneObject", True)
    return bytes(16) + a.write() + roots(f, make(f)) + struct.pack("<IH", 0, 0)


def grid(n, sx=10.0, sz=10.0, y=0.0):
    """A plate of n x n squares around (0, y, 0), seen from above."""
    a = np.linspace(-.5, .5, n + 1); x, z = np.meshgrid(a, a); q = (np.arange(n)[:, None] * (n + 1) + np.arange(n)).ravel()
    P = np.stack([x.ravel() * sx, np.full(x.size, y), z.ravel() * sz], 1)
    return P, np.concatenate([np.stack([q, q + n + 1, q + 1], 1), np.stack([q + 1, q + n + 1, q + n + 2], 1)])


def box(x, y, z):
    """A box standing on (0, 0, 0)."""
    P = np.array([(i, j, k) for i in (-.5, .5) for j in (0, 1) for k in (-.5, .5)]) * (x, y, z)
    return P, np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])


def points(P, lo, hi):
    span = np.where(hi > lo, hi - lo, 1); v = np.zeros(len(P), W.VERT)
    v["p"] = np.round((P - lo) / span * 65535); v["uv"] = P[:, [0, 2]]
    return v.tobytes()


def heads(pieces):
    return b"".join(struct.pack("<4I256s256s8x", len(P), F.size, v, i, b"cd_test", name.encode()) for (name, P, F), v, i in
                    zip(pieces, np.cumsum([0] + [len(p[1]) for p in pieces]), np.cumsum([0] + [p[2].size for p in pieces])))


def body(pieces, lo, hi): return b"".join(points(P, lo, hi) for _n, P, _F in pieces) + b"".join(F.astype("<u2").tobytes() for _n, _P, F in pieces)


def span(pieces): P = np.concatenate([p[1] for p in pieces]); return P.min(0), P.max(0)


def pam(pieces):
    """pieces: [(name, P, F)]"""
    lo, hi = span(pieces); h = heads(pieces); b = body(pieces, lo, hi); d = bytearray(0x410); d[:4] = b"PAR "
    struct.pack_into("<I6f", d, 0x10, len(pieces), *lo, *hi); struct.pack_into("<III", d, 0x3C, 0x410 + len(h), len(b), 0)
    return bytes(d) + h + b


def pamlod(details, packed=()):
    """details: [(how far off, pieces)]. Between two of them stands something of an odd length, as in the game's own files."""
    lo, hi = span(details[0][1]); d = bytearray(0x54); struct.pack_into("<6f", d, 0x10, *lo, *hi); struct.pack_into("<%df" % len(details), d, 0x28, *[x[0] for x in details])
    for k, (_far, pieces) in enumerate(details): d += struct.pack("<II", k + 1, len(pieces)) + heads(pieces) + b"\xaa" * (7 + 6 * k)
    b, table, data = len(d) + 12 * len(details), b"", b""
    for k, (_far, pieces) in enumerate(details):
        x = body(pieces, lo, hi); y = lz4.block.compress(x, store_size=False) if k in packed else x
        table += struct.pack("<III", b + len(data), len(x), len(y) if k in packed else 0); data += y
    struct.pack_into("<4I", d, 0, len(details), b, 0, 4)
    return bytes(d) + table + data


def pami(shape_path, *mats):
    """mats: (piece, shader, picture, tint)"""
    return ('<StaticMesh Path="%s">' % shape_path + "".join('<Material PrimitiveName="%s"><Common MaterialName="%s"><RepresentColor x="0.4" y="0.3" z="0.2"/></Common>'
            '<Parameter Name="_baseColorTexture" Value="%s"/><Parameter Name="_tintColor" Value="%s"/></Material>' % m for m in mats) + "</StaticMesh>").encode()


def pat():
    """A tree at two details: a trunk and leaves, then only the leaves."""
    trunk, leaf = box(.4, 4, .4), grid(2, 3, 3, 4.0); P = np.concatenate([trunk[0], leaf[0], leaf[0]]); lo, hi = P.min(0), P.max(0)
    v = np.zeros(len(P), np.dtype([("p", "<u2", (3,)), ("_", "V6"), ("uv", "<f2", (2,)), ("r", "V16")])); v["p"] = np.round((P - lo) / (hi - lo) * 65535)
    corners = [np.concatenate([trunk[1], leaf[1] + len(trunk[0])]), leaf[1]]; a, b = corners[0].size, corners[1].size; t = trunk[1].size
    d = bytearray(0x30); d[:4] = b"PAR "; struct.pack_into("<6f", d, 0x10, *lo, *hi); U32.pack_into(d, 0x28, 2)
    d += struct.pack("<2I", len(trunk[0]) + len(leaf[0]), len(P)) + v.tobytes() + struct.pack("<3I", 0, a, a + b) + b"".join(c.astype("<u2").tobytes() for c in corners)
    return bytes(d) + struct.pack("<3I", 0, 2, 3) + struct.pack("<12I", 0, 0, 0, t, 1, 0, t, a - t, 1, 0, 0, b) + b"\0trunk_mat\0bark_x_color.tga\0leaves_mat\0birch_color.tga\0"


def dds(size, *colours, pack=()):
    """A picture with a smaller copy for each further colour (565), of blocks of one colour."""
    h = bytearray(128); h[:4] = b"DDS "; struct.pack_into("<7I", h, 4, 124, 0x21007, size, size, 0, 0, len(colours)); struct.pack_into("<II4s", h, 76, 32, 4, b"DXT1"); out = b""
    for i, c in enumerate(colours):
        raw = struct.pack("<HHI", c, c, 0) * max(1, (size >> i) + 3 >> 2) ** 2
        if i in pack: raw = lz4.block.compress(raw, store_size=False); U32.pack_into(h, 32 + 4 * i, len(raw))
        out += raw
    return bytes(h) + out


def heights():
    """10 m + a millimetre for each unit: 50 m, 1 cm higher with each step to the east, 2 mm with each to the north; the first row is the north."""
    kx, kz = np.meshgrid(np.arange(512), np.arange(511, -1, -1)); h = bytearray(128); h[:4] = b"DDS "; struct.pack_into("<II", h, 12, 512, 512)
    return bytes(h) + (40000 + 10 * kx + 2 * kz).astype("<u2").tobytes()


def soil(x, z): return 50 + .01 * (x / 2 - .5) + .002 * (z / 2 - .5)


def archive(folder, files):
    """The game's archive: 0.pamt (the list) and 0.paz. files: {path: bytes or (bytes, flags)}; flags 2 = packed."""
    def varint(n): return bytes([n & 127 | 128]) + varint(n >> 7) if n > 127 else bytes([n])

    def names(all_):                                                         # each in two halves, the second one pointing back at the first
        out, at = b"", {}
        for n in all_: a, b = n[:len(n) // 2].encode(), n[len(n) // 2:].encode(); a = varint(0) + varint(len(a)) + a; at[n] = len(out) + len(a); out += a + varint(len(a)) + varint(len(b)) + b
        return out, at
    os.makedirs(folder); dirs, exts = {}, sorted({os.path.splitext(p)[1] for p in files})
    for p in sorted(files): a, b = p.rsplit("/", 1); dirs.setdefault(a, []).append(os.path.splitext(b) + (p,))
    db, dat = names(dirs); fb, fat = names({n for v in dirs.values() for n, _x, _p in v}); recs, where, data, n = b"", b"", b"", 0
    for a, v in dirs.items():
        where += struct.pack("<4I", 0, dat[a], n, len(v)); n += len(v)
        for name, ext, p in v:
            x, fl = files[p] if isinstance(files[p], tuple) else (files[p], 0); y = lz4.block.compress(x, store_size=False) if fl == 2 else x
            recs += struct.pack("<4I2H", fat[name], len(data), len(y), len(x), 0, exts.index(ext) + 1 << 8 | fl); data += y
    with open(os.path.join(folder, "0.pamt"), "wb") as f:
        f.write(struct.pack("<II", 0, 1) + bytes(16) + U32.pack(len(db)) + db + U32.pack(len(fb)) + fb + U32.pack(len(dirs)) + where + U32.pack(n) + recs + bytes(5) + b"\0".join(e.encode() for e in exts) + b"\0")
    with open(os.path.join(folder, "0.paz"), "wb") as f: f.write(data)


# ---- the made-up place

WALL = ("wall", "SkinnedMeshStandard", "/object/texture/Wall.dds", "0.5 0.5 0.5")
ROOT, SQUARE = "leveldata/bin__/rootlevel/", "leveldata/bin__/rootlevel/sectorlevel/sector_0_0"
AT, TURN = (100.0, 50.6, 100.0), np.array([[0, 0, -1.], [0, 1, 0], [1, 0, 0]])       # the scene's own x axis points to the world's -z


def house(f):
    kid = lambda path, at=None, **v: thing(f, at, [mesh(f, path, **v)])
    return thing(f, kids={1: kid("/object/x/Floor.pami"), 2: kid("/object/x/wall.pami", place(0, 0, 5)), 3: kid("/object/x/house_roof_01.pami", place(0, 4, 0)),
                          4: kid("/object/x/inside.pami"), 5: kid("/object/x/door_01.pami", place(5, 0, 0)), 6: kid("/object/x/wall.pami", _isEnable=0), 7: kid("/object/x/wall.pami", _opacity=0.0)})


def square(f):
    changed = thing(f, place(130, 50.6, 100), kids={3: thing(f, place(0, 6, 0), change=True)}, gone=[2], cls=HOUSE)
    group = f.make("MeshGroupComponent")
    put(group, "_meshGroupInfo", {0: f.make("MeshGroupInfo", _staticMeshInstanceFileName=f.make("ResourceReferencePath_StaticMeshInstance", _path="/object/x/wall.pami"), _transforms=[place(3, 0, 0), place(6, 0, 0, size=2)])})
    return [thing(f, place(100, 50.6, 100, quarter=1), cls=HOUSE), changed, thing(f, place(80, 50.6, 80), [group]), thing(f, place(110, 50.7, 120), [mesh(f, "/tree/x/birch.pat", "TreeComponent")]),
            thing(f, place(90, 50.6, 90), [f.make("LightComponent")]), thing(f, place(250, 50.6, 250), [mesh(f, "/object/x/wall.pami")]),
            thing(f, place(120, 45, 120, size=10), [mesh(f, "/object/00_common/system/terrain_clipper_01.pami")]), thing(f, place(100, 50, 100), cls="/object/prefab/loop.prefab")]


def walls(*at): return lambda f: [thing(f, place(*a), [mesh(f, "/object/x/wall.pami")]) for a in at]


def world():
    fine, floor = grid(40), lambda n: [("floor", *grid(n))]
    cube = pam([("wall", *box(4, 3, .3))])
    return {
        SQUARE + ".palevel": (level(square), 2),
        SQUARE + "_fx.palevel": level(walls((100, 50.6, 100))),
        ROOT + "castle/castle_0001_phase00_00.palevel": level(walls((100, 50.6, 90))),
        ROOT + "castle/castle_0001_phase01_00.palevel": level(walls((100, 50.6, 88), (103, 50.6, 88))),
        ROOT + "castle/siege_0001.palevel": level(walls((90, 50.6, 100)), there=0),
        ROOT + "far/away.palevel": level(walls((3000, 50, 3000)), (2900, 0, 2900), (3100, 100, 3100)),
        ROOT + "deep/cellar.palevel": level(lambda f: [thing(f, place(100, 20, 100), [mesh(f, "/object/x/floor.pami")]), *walls((102, 20, 100))(f)], (50, 10, 50), (150, 30, 150)),
        "object/bin__/prefab/house.prefab": prefab(house),
        "object/bin__/prefab/loop.prefab": prefab(lambda f: thing(f, kids={1: thing(f, cls="/object/prefab/loop.prefab")})),
        "object/x/floor.pami": pami("/object/x/floor.pam", ("floor", "SkinnedMeshStandard", "/object/texture/floor.dds", "1 1 1")),
        "object/x/floor.pam": pam([("floor", *fine)]),
        "object/x/floor.pamlod": pamlod([(.02, floor(20)), (.1, floor(10)), (.5, floor(2))], packed=(1,)),
        "object/x/wall.pami": pami("/object/x/wall.pam", WALL), "object/x/wall.pam": cube,
        "object/x/door_01.pami": pami("/object/x/wall.pam", WALL),
        "object/x/house_roof_01.pami": pami("/object/x/roof.pam", WALL), "object/x/roof.pam": pam([("wall", *box(10, .3, 10))]),
        "object/x/inside.pami": pami("/object/x/wall.pam", ("wall", "Indoor", "/object/texture/indoor_01.dds", "1 1 1")),
        "object/00_common/system/terrain_clipper_01.pami": pami("/object/x/wall.pam", WALL),
        "tree/x/birch.pat": pat(),
        "object/texture/wall.dds": dds(8, 0xF800, 0x07E0), "object/texture/packed.dds": (dds(32, 0xF800, 0x001F, pack=(0, 1)), 1), "object/texture/wall_n.dds": b"not wanted",
        W.GROUND + "height16f/terrain_0_0_height_h.dds": heights(),
        W.GROUND + "heighttable/sector_0_0.xml": b'<x><_heightRange type="float">65.535</_heightRange><_heightOffset type="float">10.0</_heightOffset></x>',
        W.GROUND + "color/terrain_0_0_color_c.dds": dds(16, 0x07E0),
    }


class Files:
    """What stageworld needs of stagefiles.GameFiles."""
    def __init__(self, game, cache): self.game_dir, self.cache_dir = lambda: game, cache


class Made(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(); cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        cls.game = os.path.join(cls.dir, "game"); archive(os.path.join(cls.game, "0015"), world())
        cls.files = Files(cls.game, os.path.join(cls.dir, "cache")); cls.st = W.store(cls.files)
        cls.addClassCleanup(lambda: cls.st._db.close())

    def around(self, at=AT, turn=TURN, **v): return W.around(self.files, at, turn, **v)

    @staticmethod
    def of(got, kind="thing", picture=None): return [p for p in got["pieces"] if p["kind"] == kind and picture in (None, p["picture"])]


class TheList(Made):
    def test_only_what_is_wanted_is_listed_the_same_as_by_the_studios_own_reader(self):
        own = {(e["path"] + e["ext"]).lower(): (e["paz"], e["offset"], e["csize"], e["usize"], e["flags"]) for e in gamefiles.read_pamt(os.path.join(self.game, "0015"), "0015")}
        mine = {r[0]: r[1:] for r in W._listing(os.path.join(self.game, "0015"))}
        self.assertEqual(set(own) - set(mine), {"object/texture/wall_n.dds"})
        self.assertEqual({k: own[k] for k in mine}, mine)

    def test_a_file_is_read_and_an_unknown_one_is_none(self):
        self.assertEqual(self.st.read(SQUARE + ".palevel"), world()[SQUARE + ".palevel"][0])
        self.assertIsNone(self.st.read("object/x/nothing.pam"))

    def test_levels_near_a_place(self):
        got = {p.rsplit("/", 1)[1]: lit for p, lit in self.st.levels(np.array(AT), 60)}
        self.assertEqual(got, {"sector_0_0.palevel": True, "sector_0_0_fx.palevel": True, "castle_0001_phase00_00.palevel": True, "castle_0001_phase01_00.palevel": True,
                               "siege_0001.palevel": False, "cellar.palevel": True})

    def test_the_beginning_of_a_packed_file(self):
        d = b"".join(b"level %d, " % (i % 300) + bytes(i % 40) for i in range(900)); raw = lz4.block.compress(d, store_size=False)
        self.assertGreater(len(raw), 1200)
        got = W._begin(raw[:1000], 2600)
        self.assertGreater(len(got), 1000)
        self.assertEqual(got, d[:len(got)])

    def test_the_files_of_an_expansion_win_and_a_changed_game_is_seen(self):
        game = os.path.join(self.dir, "game2"); files = Files(game, os.path.join(self.dir, "cache2")); st = W.store(files)
        archive(os.path.join(game, "0015"), {"object/x/a.pami": b"old", "object/x/b.pami": b"b"})
        st.db(); self.assertEqual(st.read("object/x/a.pami"), b"old")
        archive(os.path.join(game, "dlc", "dlc_01", "0015"), {"object/x/a.pami": b"new"})
        st.db(); self.assertEqual((st.read("object/x/a.pami"), st.read("object/x/b.pami")), (b"new", b"b"))
        st._db.close()

    def test_without_a_game_folder_it_says_so(self):
        with self.assertRaises(StageError): W.around(Files("", self.dir), AT, TURN)


class LevelsAndPrefabs(Made):
    def flat(self, i): n = W._node(self.st, W.read_level(self.st.read(SQUARE + ".palevel"))[i]); return {p.rsplit("/", 1)[1]: (m @ n.place)[:, 3, :3].round(3).tolist() for p, m in n.flat()}

    def test_a_prefab_stands_where_the_level_puts_it(self):
        self.assertEqual(self.flat(0), {"floor.pami": [[100, 50.6, 100]], "wall.pami": [[105, 50.6, 100]], "house_roof_01.pami": [[100, 54.6, 100]], "inside.pami": [[100, 50.6, 100]], "door_01.pami": [[100, 50.6, 95]]})

    def test_a_level_changes_and_removes_parts_of_a_prefab(self):
        got = self.flat(1)
        self.assertNotIn("wall.pami", got)                                   # taken out
        self.assertEqual(got["house_roof_01.pami"], [[130, 56.6, 100]])      # moved, its shape still the prefab's
        self.assertEqual(got["door_01.pami"], [[135, 50.6, 100]])            # as it was
        self.assertIn("wall.pami", self.flat(0))                             # and the prefab itself is not changed by it

    def test_a_list_can_take_the_place_of_the_prefabs_list(self):
        f = X.blank(CLASSES, "SceneObject", True)
        d = roots(f, [thing(f, place(1, 0, 0), kids={9: thing(f, shapes=[mesh(f, "/object/x/wall.pami")])}, whole=True, cls=HOUSE)])
        n = W._node(self.st, W.Placed(d).roots[0])
        self.assertEqual([p for p, _m in n.flat()], ["object/x/wall.pami"])

    def test_a_group_of_shapes_and_a_prefab_in_itself(self):
        self.assertEqual(self.flat(2), {"wall.pami": [[83, 50.6, 80], [86, 50.6, 80]]})
        self.assertEqual(self.flat(7), {})

    def test_one_place_worked_out_by_hand_is_the_same_as_many(self):
        t = np.random.default_rng(1).normal(size=(20, 10)); many = W._mats(t)
        for a, b in zip(t, many): np.testing.assert_allclose(W._mats(tuple(a))[0], b, atol=1e-12)

    def test_a_damaged_object_does_not_harm_the_others(self):
        d = level(walls((1, 0, 0), (2, 0, 0))); self.assertEqual([o["_worldTransform"][7] for o in W.read_level(d)], [1.0, 2.0])
        self.assertEqual([o["_worldTransform"][7] for o in W.read_level(d[:-60])], [1.0])


class Shapes(Made):
    def test_the_coarser_details_also_oddly_placed_and_packed(self):
        (lo, hi), got = W.lods_of(world()["object/x/floor.pamlod"])
        self.assertEqual([(round(f, 3), n, bool(p)) for f, n, _parts, _at, p, _size in got], [(.02, 800, False), (.1, 200, True), (.5, 8, False)])
        s = W.shape(self.st, "object/x/floor.pami"); self.assertEqual([l[1] for l in s.lods], [3200, 800, 200, 8])
        for i, n in enumerate((40, 20, 10, 2)):
            (mt, P, UV, F), = s.pieces(i); Q, G = grid(n)
            np.testing.assert_allclose(P, Q, atol=2e-4); self.assertEqual(F.tolist(), G.tolist()); self.assertEqual(mt["picture"], "object/texture/floor.dds")

    def test_a_shape_without_coarse_details_gets_some(self):
        class St:
            def read(self, p): return {"a.pami": pami("/a.pam", WALL), "a.pam": pam([("wall", *grid(60))])}.get(p)
        s = W._still_shape(St(), "a.pami"); n = [sum(len(p[3]) for p in s.pieces(i)) for i in range(len(s.lods))]
        self.assertEqual(n[0], 7200); self.assertGreater(len(n), 1); self.assertEqual(n, sorted(n, reverse=True)); self.assertGreater(n[-1], 0)

    def test_materials(self):
        m = W.materials(pami("/a.pam", WALL, ("glass", "StaticTranslucent", "/a.dds", "1 1 1"), ("leaf", "StaticFoliage", "/a.dds", "1 1 1"), ("lake", "WaterStandard", "/a.dds", "1 1 1"), ("in", "Indoor", "/a.dds", "1 1 1"), ("mark", "DecalStandard", "/a.dds", "1 1 1")).decode())
        self.assertEqual({k: v and [n for n in ("clear", "cut", "water") if v[n]] for k, v in m.items()}, {"wall": [], "glass": ["clear"], "leaf": ["cut"], "lake": ["water"], "in": None, "mark": None})
        self.assertEqual((m["wall"]["picture"], m["wall"]["colour"]), ("object/texture/wall.dds", (.4, .3, .2)))
        self.assertAlmostEqual(m["wall"]["tint"][0], .214, 3)                # an amount of light, not a screen colour

    def test_a_tree(self):
        s = W.shape(self.st, "tree/x/birch.pat"); self.assertEqual([l[1] for l in s.lods], [20, 8])
        (a, P, _u, F), (b, Q, _v, G) = s.pieces(0)
        self.assertEqual((a["picture"], a["cut"], len(F)), ("tree/texture/bark_x_color.dds", False, 12)); self.assertEqual((b["picture"], b["cut"], len(G)), ("tree/texture/birch_color.dds", True, 8))
        self.assertAlmostEqual(P[:, 1].min(), 0, 3); self.assertAlmostEqual(Q[:, 1].min(), 4, 3)

    def test_damaged_files_are_nothing_to_see(self):
        good = world()
        class St:
            shapes = {}
            def __init__(self, cut): self.cut = cut
            def read(self, p): d = good.get(p); d = d[0] if isinstance(d, tuple) else d; return d if d is None or p.endswith(".pami") else d[:self.cut]
        for cut in (0, 3, 40, 1100, 3000):
            for p in ("object/x/floor.pami", "tree/x/birch.pat"):
                st = St(cut); st.shapes = {}; s = W.shape(st, p)
                if s:
                    try: s.pieces(0)
                    except (StageError, ValueError, struct.error, IndexError): pass          # around() goes on without it


class Pictures(Made):
    def look(self, path, **v): return Image.open(io.BytesIO(W.picture(self.files, path, **v)))

    def test_the_smaller_copy_is_taken(self):
        a = self.look("object/texture/wall.dds"); self.assertEqual((a.format, a.size), ("JPEG", (8, 8))); self.assertGreater(a.getpixel((2, 2))[0], 200)
        b = self.look("object/texture/wall.dds", most=4); self.assertEqual(b.size, (4, 4)); self.assertGreater(b.getpixel((2, 2))[1], 200)

    def test_copies_packed_one_by_one(self):
        a = self.look("object/texture/packed.dds"); self.assertEqual(a.size, (32, 32)); self.assertGreater(a.getpixel((9, 9))[0], 200)
        b = self.look("object/texture/packed.dds", most=16); self.assertEqual(b.size, (16, 16)); self.assertGreater(b.getpixel((9, 9))[2], 200)

    def test_see_through_ones_are_png(self): self.assertEqual((lambda i: (i.format, i.mode))(self.look("object/texture/wall.dds", see=True)), ("PNG", "RGBA"))

    def test_none_when_there_is_none(self): self.assertIsNone(W.picture(self.files, "object/texture/nothing.dds"))


class Ground(Made):
    def test_the_height_of_the_ground(self):
        x, z = np.array([100., 101.3, 7, 900]), np.array([100., 55.5, 300, 20])
        np.testing.assert_allclose(W.height(self.st, x, z), soil(x, z), atol=1e-6)
        self.assertTrue(np.isnan(W.height(self.st, -500, 100)))

    def test_the_ground_of_a_scene(self):
        got = self.around(); g, = self.of(got, "ground"); P = g["P"] @ TURN + AT
        np.testing.assert_allclose(P[:, 1], soil(P[:, 0], P[:, 2]), atol=1e-6)
        self.assertLess(np.hypot(g["P"][:, 0], g["P"][:, 2]).max(), 63); self.assertGreater(g["C"][:, 1].min(), .9); self.assertLess(g["C"][:, 0].max(), .1)
        T = P[g["F"]].mean(1); inside = (np.abs(T[:, [0, 2]] - 120) < 5).all(1)
        self.assertFalse(inside.any())                                      # the hole somebody can go down through: 10 m wide around (120, 120)
        self.assertTrue((np.abs(T[:, [0, 2]] - 120) < 6).all(1).any())
        n = np.cross(P[g["F"][:, 1]] - P[g["F"][:, 0]], P[g["F"][:, 2]] - P[g["F"][:, 0]]); self.assertEqual(len(set(np.sign(n[:, 1]))), 1)


class Around(Made):
    def test_things_are_in_the_axes_of_the_scene(self):
        got = self.around(); self.assertFalse(got["under"])
        w = np.concatenate([p["P"] for p in self.of(got, picture="object/texture/wall.dds")]) @ TURN + AT
        for at in ((105, 50.6, 100), (100, 50.6, 90), (83, 50.6, 80), (100, 54.6, 100)): self.assertLess(np.abs(w - at).max(1).min(), 5.1, at)
        door = np.array([100, 50.6, 95]) - AT; self.assertIn([round(float(v), 2) for v in door @ TURN.T], got["doors"])
        a, b = (sum(len(p["F"]) for p in g["pieces"]) for g in (got, self.around(turn=np.eye(3)))); self.assertEqual(a, b)

    def test_only_what_is_near_and_to_be_seen(self):
        got = self.around(); w = np.concatenate([p["P"] for p in self.of(got)]) @ TURN + AT
        self.assertLess(w[:, 0].max(), 150)                                  # the wall at (250, 250) is too far
        self.assertGreater(w[:, 1].min(), 45)                                # nothing of the cellar: see the next test
        self.assertEqual({p["picture"] for p in got["pieces"]}, {"", "object/texture/wall.dds", "object/texture/floor.dds", "tree/texture/bark_x_color.dds", "tree/texture/birch_color.dds"})
        few = self.around(radius=8); self.assertEqual(few["things"], 4)       # floor, wall, roof and door of the house; the castle's wall is 10 m away
        self.assertLess(few["triangles"], got["triangles"])

    def test_below_the_ground_there_is_only_what_is_below(self):
        got = self.around(at=(100, 20, 100)); self.assertTrue(got["under"]); self.assertEqual(self.of(got, "ground"), [])
        w = np.concatenate([p["P"] for p in got["pieces"]]) @ TURN + (100, 20, 100); self.assertLess(w[:, 1].max(), 30); self.assertEqual(got["things"], 2); self.assertEqual(got["levels"], ["cellar"])

    def test_stages_of_the_story(self):
        got = self.around(); self.assertEqual(got["off"], {"castle_0001_phase01_00": 2, "siege_0001": 1}); self.assertIn("castle_0001_phase00_00", got["levels"])
        more = self.around(more=["siege_0001"]); self.assertEqual(more["things"], got["things"] + 1); self.assertNotIn("siege_0001", more["off"]); self.assertIn("siege_0001", more["levels"])

    def test_roofs_can_be_hidden(self):
        got = self.around(); over = [p for p in self.of(got) if p["over"]]; self.assertTrue(over)
        for p in over: self.assertGreater(p["P"][:, 1].min(), W.HEAD)
        T = np.concatenate([p["P"][p["F"]] for p in self.of(got) if not p["over"]]); n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        self.assertLess(T[np.abs(n[:, 1]) > .5 * np.linalg.norm(n, axis=1)][..., 1].max(), W.HEAD)           # what is left up there are the sides of walls

    def test_pieces_can_be_drawn(self):
        got = self.around()
        for p in got["pieces"]:
            self.assertTrue(len(p["F"]) and p["F"].min() == 0 and p["F"].max() == len(p["P"]) - 1 and np.isfinite(p["P"]).all())
            self.assertTrue(p["UV"] is None if p["kind"] == "ground" else len(p["UV"]) == len(p["P"]))
        self.assertEqual(got["triangles"], sum(len(p["F"]) for p in got["pieces"]))
        self.assertEqual(len(self.of(got, "tree")), 2)

    def test_the_limit_makes_things_coarser_before_it_leaves_them_out(self):
        full, less, none = (self.around(most=n, radius=40) for n in (300000, 700, 60)); size = lambda g: g["triangles"] - sum(len(p["F"]) for p in self.of(g, "ground"))
        self.assertGreater(size(full), 3200); self.assertEqual(full["left"], 0)
        self.assertLessEqual(size(less), 721); self.assertLessEqual(size(none), 62); self.assertLess(less["left"], none["left"])
        for g in (full, less, none): self.assertTrue(self.of(g, picture="object/texture/floor.dds"))                       # the floor under the scene is always there

    def test_an_empty_place(self):
        got = self.around(at=(9000, 0, 9000)); self.assertEqual((got["pieces"], got["things"], got["levels"], got["doors"], got["under"]), ([], 0, [], [], False))


class Choice(unittest.TestCase):
    def test_near_things_stay_fine_and_what_people_stand_on_is_not_left_out(self):
        off, tri = np.tile([0, .1, 1.], (4, 1)), np.tile([10000., 1000, 100], (4, 1)); size, area = np.full(4, 5.), np.full(4, 20.)
        far, on = np.array([3., 30, 300, 300]), np.array([1., 1, 1, 13])
        for most in (40000, 21000, 11200, 2000, 300):
            got = W._chosen(off, tri, size, far, area, on, most); cost = np.append(tri[0], 0)[got]
            self.assertLessEqual(cost.sum(), most); self.assertTrue(got[0] <= got[1] <= got[2], got); self.assertLessEqual(got[3], got[2])
        self.assertEqual(W._chosen(off, tri, size, far, area, on, 40000).tolist()[0], 0)

    def test_a_coarse_thing_is_better_than_none(self):
        got = W._chosen(np.array([[0, 4.]]), np.array([[9000., 50]]), np.array([5.]), np.array([4.]), np.array([20.]), np.array([1.]), 100)
        self.assertEqual(got.tolist(), [1])


class Stand(unittest.TestCase):
    def piece(self, P, F, kind="thing"): return dict(P=np.asarray(P, float), F=F, kind=kind)

    def test_people_are_put_on_the_nearest_floor(self):
        lawn = self.piece(*grid(4, 40, 40, 0.0), kind="ground"); table = self.piece(*box(2, 1, 2)); hidden = self.piece(*grid(1, 6, 6, -.4)); far = self.piece(*grid(1, 6, 6, 9.0))
        got = W.stand([lawn, table, hidden, far], [(0, .9, 0), (0, -.35, 2.5), (10, 1.7, 10), (0, 6, 0), (300, 0, 0)])
        np.testing.assert_allclose(got, [1, 0, 0, 9, np.nan], atol=1e-9)     # on the table; not on what lies under the lawn; on the lawn; too high for all but the upper floor; nothing there

    def test_a_cellar_floor_is_not_hidden_by_the_ground_high_above(self):
        self.assertAlmostEqual(W.stand([self.piece(*grid(1, 40, 40, 5.0), kind="ground"), self.piece(*grid(1, 6, 6, 0.0))], [(1, .1, 1)])[0], 0)

    def test_nothing_to_stand_on(self):
        self.assertTrue(np.isnan(W.stand([], [(0, 0, 0)])).all()); self.assertEqual(len(W.stand([self.piece(*grid(1))], np.zeros((0, 3)))), 0)


if __name__ == "__main__":
    unittest.main()
