"""Made-up things for the tests of the 3D stage (stage*.py, motionfiles.py): a person's body with the game's bone names, a person who
waves as a .bvh, a .glb and an .fbx file, and a game that knows two characters and a few animations. No file of the game is in here."""
import json
import math
import os
import struct
import sys
import zlib

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stagefit  # noqa: E402
import stageio  # noqa: E402
from motionfiles import _axis  # noqa: E402
from stagemath import quats_of  # noqa: E402

# ---------------------------------------------------------------------------------------- somebody who waves (as other programs have it)
# name, parent, place from the parent in cm; y is up, the figure looks along +z, its left is +x; arms straight out at rest
BONES = [("Hips", None, (0, 100, 0)), ("Spine", "Hips", (0, 10, 0)), ("Spine1", "Spine", (0, 12, 0)), ("Spine2", "Spine1", (0, 12, 0)), ("Neck", "Spine2", (0, 16, 0)), ("Head", "Neck", (0, 10, 0))]
for _s, _k in (("Left", 1), ("Right", -1)):
    BONES += [(_s + "Shoulder", "Spine2", (5 * _k, 12, 0)), (_s + "Arm", _s + "Shoulder", (12 * _k, 0, 0)), (_s + "ForeArm", _s + "Arm", (28 * _k, 0, 0)), (_s + "Hand", _s + "ForeArm", (26 * _k, 0, 0)),
              (_s + "UpLeg", "Hips", (9 * _k, -4, 0)), (_s + "Leg", _s + "UpLeg", (0, -44, 0)), (_s + "Foot", _s + "Leg", (0, -44, 0)), (_s + "ToeBase", _s + "Foot", (0, -6, 14))]
NAMES = [b[0] for b in BONES]
FPS = 30


def waving(seconds=2.0, walk=0.0):
    """(turns in degrees about x, y, z (first z, then x, then y): (f, n, 3), places of the hips (f, 3))"""
    n = int(round(seconds * FPS)) + 1; t = np.arange(n) / FPS
    r = np.zeros((n, len(BONES), 3)); up = np.minimum(1, t * 2)
    r[:, NAMES.index("RightArm"), 2] = -60 * up; r[:, NAMES.index("RightForeArm"), 2] = -30 + 25 * np.sin(t * 9); r[:, NAMES.index("LeftArm"), 2] = -75
    r[:, NAMES.index("Head"), 1] = 20 * np.sin(t * 3); r[:, NAMES.index("LeftUpLeg"), 0] = -15 * up; r[:, NAMES.index("LeftLeg"), 0] = 15 * up
    at = np.tile([0.0, 100, 0], (n, 1)); at[:, 2] += 100 * walk * t
    return r, at


def bvh(seconds=2.0, walk=0.0, prefix="mixamorig:"):
    r, at = waving(seconds, walk); out, order = ["HIERARCHY"], []

    def put(i, deep):
        name, up, p = BONES[i]; tab = "  " * deep; order.append(i)
        out.extend([tab + ("JOINT " if up else "ROOT ") + prefix + name, tab + "{", tab + "  OFFSET %g %g %g" % p, tab + "  CHANNELS " + ("3" if up else "6 Xposition Yposition Zposition") + " Zrotation Xrotation Yrotation"])
        kids = [k for k, b in enumerate(BONES) if b[1] == name]
        for k in kids: put(k, deep + 1)
        if not kids: out.extend([tab + "  End Site", tab + "  {", tab + "    OFFSET 0 5 0", tab + "  }"])
        out.append(tab + "}")
    put(0, 0)
    out += ["MOTION", "Frames: %d" % len(r), "Frame Time: %.7f" % (1 / FPS)]
    for f in range(len(r)): out.append(" ".join(["%.5f %.5f %.5f" % tuple(at[f])] + ["%.5f %.5f %.5f" % (r[f, i, 2], r[f, i, 0], r[f, i, 1]) for i in order]))
    return "\n".join(out).encode()


def _turns(r): return _axis("Z", r[..., 2].ravel()) @ _axis("X", r[..., 0].ravel()) @ _axis("Y", r[..., 1].ravel())


def glb(seconds=2.0, walk=0.0, prefix="mixamorig:", moving=True):
    """In metres, as the format asks for."""
    r, at = waving(seconds, walk); n = len(r); t = np.arange(n, dtype="<f4") / FPS
    q = quats_of(_turns(r)).reshape(n, len(BONES), 4)
    blob, views, accs = b"", [], []

    def acc(a, typ):
        nonlocal blob
        a = np.asarray(a, "<f4"); views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes}); accs.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(a), "type": typ}); blob += a.tobytes()
        return len(accs) - 1
    ti = acc(t, "SCALAR"); sam, ch = [], []
    for i in range(len(BONES)):
        sam.append({"input": ti, "output": acc(q[:, i], "VEC4")}); ch.append({"sampler": len(sam) - 1, "target": {"node": i, "path": "rotation"}})
    sam.append({"input": ti, "output": acc(at / 100, "VEC3")}); ch.append({"sampler": len(sam) - 1, "target": {"node": 0, "path": "translation"}})
    d = {"asset": {"version": "2.0"}, "nodes": [{"name": prefix + b[0], "translation": [x / 100 for x in b[2]], "children": [k for k, c in enumerate(BONES) if c[1] == b[0]]} for b in BONES],
         "animations": [{"name": "Waving", "samplers": sam, "channels": ch}] if moving else [], "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accs}
    for x in d["nodes"]:
        if not x["children"]: del x["children"]
    js = json.dumps(d).encode(); js += b" " * (-len(js) % 4)
    body = struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(blob), b"BIN\0") + blob
    return b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body


def fbx(seconds=2.0, walk=0.0, prefix="mixamorig:", moving=True, version=7400):
    """Binary, as Mixamo gives it: cm, turns in degrees, a turn of its own at rest for the arms ("PreRotation")."""
    r, at = waving(seconds, walk); wide = version >= 7500
    head = struct.Struct("<QQQB" if wide else "<IIIB")

    def prop(v):
        if isinstance(v, bytes): return b"S" + struct.pack("<I", len(v)) + v
        if isinstance(v, bool): return b"C" + struct.pack("<?", v)
        if isinstance(v, int): return b"L" + struct.pack("<q", v)
        if isinstance(v, float): return b"D" + struct.pack("<d", v)
        k = {"int64": b"l", "float32": b"f", "float64": b"d"}[v.dtype.name]; raw = v.tobytes(); z = zlib.compress(raw)
        return k + struct.pack("<III", len(v), 1, len(z)) + z

    def node(at_, name, props, kids=()):
        p = b"".join(prop(x) for x in props); start = at_ + head.size + len(name) + len(p); body = b""
        for k in kids: body += node(start + len(body), *k)
        if kids: body += bytes(head.size)
        return head.pack(start + len(body), len(props), len(p), len(name)) + name.encode() + p + body
    p70 = lambda **v: ("Properties70", [], [("P", [k.replace("_", " ").replace("d ", "d|").encode() if k.startswith(("Lcl", "d_")) else k.encode(), b"", b"", b"A"] + [float(x) for x in (y if isinstance(y, (tuple, list)) else [y])]) for k, y in v.items()])
    objects, links = [], []
    ident = lambda i: 1000 + i
    pre = {i: (0.0, 0.0, 30.0) for i, b in enumerate(BONES) if b[0].endswith("ForeArm")}
    for i, (name, up, place) in enumerate(BONES):
        v = {"Lcl_Translation": place, "RotationOrder": 4}
        # its turns are first z, then x, then y (order 4 = ZXY)
        if i in pre: v["PreRotation"] = pre[i]; v["RotationActive"] = 1
        objects.append(("Model", [ident(i), (prefix + name).encode() + b"\0\1Model", b"LimbNode"], [p70(**v)]))
        links.append(("C", [b"OO", ident(i), ident(NAMES.index(up)) if up else 0]))
    if moving:
        objects += [("AnimationStack", [1, b"mixamo.com\0\1AnimStack", b""], []), ("AnimationLayer", [2, b"Base\0\1AnimLayer", b""], [])]; links.append(("C", [b"OO", 2, 1]))
        ticks = np.round(np.arange(len(r)) / FPS * 46186158000).astype("<i8"); free = 5000

        def animate(i, what, v):
            nonlocal free
            cn = free; free += 1; objects.append(("AnimationCurveNode", [cn, b"x\0\1AnimCurveNode", b""], [p70(d_X=v[0, 0], d_Y=v[0, 1], d_Z=v[0, 2])]))
            links.extend([("C", [b"OO", cn, 2]), ("C", [b"OP", cn, ident(i), what])])
            for k in range(3):
                c = free; free += 1; objects.append(("AnimationCurve", [c, b"\0\1AnimCurve", b""], [("KeyTime", [ticks]), ("KeyValueFloat", [v[:, k].astype("<f4")])])); links.append(("C", [b"OP", c, cn, b"d|" + b"XYZ"[k:k + 1]]))
        for i in range(len(BONES)):
            v = r[:, i].copy()
            if i in pre: v[:, 2] -= 30.0                              # (only about z, so the two simply add up)
            animate(i, b"Lcl Rotation", v)
        animate(0, b"Lcl Translation", at)
    out = b"Kaydara FBX Binary  \0\x1a\0" + struct.pack("<I", version)
    for x in (("Objects", [], objects), ("Connections", [], links)): out += node(len(out), *x)
    return out + bytes(head.size + 160)


# ---------------------------------------------------------------------------------------- the game's body, made up
# x = the person's left, y = up, they look along -z; metres; the arms hang down a little
def _body():
    b = [("B_MoveControl_01", None, (0, 0, 0)), ("Bip01", None, (0, .97, 0)), ("Bip01 Pelvis", "Bip01", (0, .97, 0)), ("Bip01 Spine", "Bip01 Pelvis", (0, 1.05, 0)), ("Bip01 Spine1", "Bip01 Spine", (0, 1.17, 0)),
         ("Bip01 Spine2", "Bip01 Spine1", (0, 1.31, 0)), ("Bip01 Neck", "Bip01 Spine2", (0, 1.53, 0)), ("Bip01 Head", "Bip01 Neck", (0, 1.65, -.04))]
    for s, k in (("L", 1), ("R", -1)):
        q = "Bip01 %s " % s
        b += [(q + "Clavicle", "Bip01 Spine2", (.04 * k, 1.5, 0)), (q + "UpperArm", q + "Clavicle", (.19 * k, 1.5, 0)), (q + "Forearm", q + "UpperArm", (.33 * k, 1.21, 0)), (q + "Hand", q + "Forearm", (.40 * k, .97, -.05)),
              (q + "Finger2", q + "Hand", (.41 * k, .89, -.08)), (q + "Finger21", q + "Finger2", (.41 * k, .84, -.08)),
              (q + "Thigh", "Bip01 Pelvis", (.11 * k, .97, 0)), (q + "Calf", q + "Thigh", (.13 * k, .52, .02)), (q + "Foot", q + "Calf", (.15 * k, .09, .05)), (q + "Toe0", q + "Foot", (.16 * k, .01, -.1))]
    return b


def turn(ax, deg): return _axis(ax, np.array([deg]))[0]


def body(tall=1.0):
    b = _body(); names = [x[0] for x in b]; w = np.tile(np.eye(4), (len(b), 1, 1))
    for i, x in enumerate(b):
        w[i, 3, :3] = np.array(x[2]) * tall
        if i > 1: w[i, :3, :3] = turn("Y", 90) @ turn("X", 7 * i)          # every bone's own axes lie differently
    return stageio.Skeleton(names, [zlib.crc32(n.encode()) & 0xFFFFFF for n in names], [names.index(x[1]) if x[1] else -1 for x in b], w)


class Files:
    """Stands for stagefiles.GameFiles: character 1 (Kliff) and 77 (a soldier) with the same kind of body."""
    FOLDER = "character/motion/1_pc/1_phm/"

    def __init__(self):
        self.sk = body(); self._kept, self.asked = {}, []
        still, walk = (stagefit.fit(_take(0.0), self.sk), stagefit.fit(_take(1.2), self.sk))
        self.clips = {self.FOLDER + "cd_phm_basic_00_00_nor_std_idle_00": still, self.FOLDER + "02_mission/cd_seq_walk_ing_00": walk,
                      "character/motion/kliff_talk": still, "character/motion/kliff_end": still, "character/motion/soldier_idle": walk}

    def kept(self, key, make, most=60):
        if key not in self._kept: self._kept[key] = make()
        return self._kept[key]

    def looks(self): return {1: ("kliff", 1.0), 77: ("soldier", 1.0)}
    def person(self, key):
        if key not in self.looks(): raise stageio.StageError("The game has no look for this character (number %s)." % key)
        return {"skeleton": "character/model/1_pc/1_phm/phm_01.pab", "own": "", "tall": 1.0, "head": 1.0, "parts": []}
    def skeleton(self, path): return self.sk
    def rig(self, folder): return "character/model/1_pc/1_phm/phm_01.pab"
    def motion_folder(self, skeleton): return self.FOLDER
    def standing(self, folder): return self.FOLDER + "cd_phm_basic_00_00_nor_std_idle_00"
    def find(self, path): return path if path.startswith("character/model") else None
    def load(self, path): raise stageio.StageError("not here")

    def clip(self, path):
        path = path[:-4] if path.endswith(".paa") else path
        if path not in self.clips: raise stageio.StageError("The game has no file “%s.paa”." % path)
        return self.clips[path]

    def motions(self, words, folder="", limit=60, start=0):
        self.asked.append((words, folder, limit, start))
        got = sorted(p for p in self.clips if p.startswith(folder) and all(any(w in p.rpartition("/")[2] for w in ([x] if isinstance(x, str) else x)) for x in words))
        return got[start:start + limit], len(got)


def _take(walk):
    import motionfiles
    return motionfiles.read_bvh(bvh(2.0, walk))[0]


def angle(a, b):
    """Degrees between two rows of directions."""
    a, b = (x / np.linalg.norm(x, axis=-1, keepdims=True) for x in (np.asarray(a, float), np.asarray(b, float)))
    return np.degrees(np.arccos(np.clip((a * b).sum(-1), -1, 1)))


assert math.isclose(turn("X", 90)[1, 2], 1.0)
