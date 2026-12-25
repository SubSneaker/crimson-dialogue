"""The people, things and places of the 3D stage (CONTRACT.md 6z): a character's body, hair and clothes with the game's own pictures on
them, as one shape that hangs on its bones; still things; and what stands around a scene. Out of the user's own game files; only read.
stage.py hands them out, stagepack.py says how a pack looks and runs this in a program of its own.
"""
import json
import re

import numpy as np

import stagefiles
import stageio
import stageworld
from stageio import StageError
from stagemath import parts_of
from stagepack import as_file, light, pack

# bones that carry skin but that no animation moves (the game's own rules move them): their share goes to the bones that do.
# (what the name says, [(bone, share)]); "@" = L or R of the bone itself, "^" = the nearest moved bone above it
HELPERS = [
    (r"UpArmTwist|UpperArm.*_Sub|Muscle_Arm", [("Bip01 @ UpperArm", 1)]), (r"ClavicleTwist_Back", [("Bip01 @ UpperArm", .56), ("Bip01 @ Clavicle", .44)]),
    (r"ClavicleTwist", [("Bip01 @ UpperArm", .7), ("Bip01 @ Clavicle", .3)]), (r"Clavicle_Back", [("Bip01 @ UpperArm", .4), ("Bip01 @ Clavicle", .6)]),
    (r"Clavicle_Front", [("Bip01 @ UpperArm", .5), ("Bip01 @ Clavicle", .5)]), (r"Clavicle_Body", [("Bip01 @ Clavicle", .5), ("Bip01 Spine2", .5)]),
    (r"Chest", [("Bip01 Spine2", .8), ("Bip01 @ Clavicle", .2)]), (r"ForeTwist|HandTwist", [("Bip01 @ Forearm", .7), ("Bip01 @ Hand", .3)]),
    (r"Elbow", [("Bip01 @ UpperArm", .5), ("Bip01 @ Forearm", .5)]), (r"Knee", [("Bip01 @ Thigh", .5), ("Bip01 @ Calf", .5)]),
    (r"Hip", [("Bip01 @ Thigh", .5), ("Bip01 Pelvis", .5)]), (r"ThighTwist", [("Bip01 @ Thigh", 1)]),
    (r"Pelvis_Sub", [("Bip01 Pelvis", .7), ("Bip01 @ Thigh", .3)]),
]
HELPER = re.compile(r"_Sub|Twist|_Dummy|Knee|Elbow|(^| )Hip|Clavicle_|Chest|Muscle|Joint|Neck_|T Head|B Head|^B_Ear_|B_Toothup_C", re.I)
PLAIN = {"nude": (.8, .62, .52), "head": (.8, .62, .52), "hair": (.24, .18, .15), "beard": (.24, .18, .15), "armor": (.5, .48, .46)}      # what no picture tells
# the most triangles for each file of a character (the game keeps four copies of each, coarser and coarser)
WANT = {"head": 8000, "hair": 20000, "beard": 12000, "nude": 30000, "armor": 16000}
CROWD = {"head": 1200, "hair": 1200, "beard": 800, "nude": 1500, "armor": 2500}  # somebody far away among many
# how fine the pictures are: points for each metre of the character, and the most points on a side
FINE = {"head": (2200, 1024), "hair": (4000, 1024), "beard": (4000, 1024), "armor": (650, 1024)}
WORLD = 650000                                                                 # about how many triangles the surroundings may have
THING = 12000                                                             # triangles of a thing somebody holds or that stands in the scene
NOT_SEEN = re.compile(r"hyperspaceplug|_bag(_|\b)|_fuzz_|eyecover")            # never in a cutscene; down on the skin; the wet shine of the eyes


def _side(p, kind):
    """How many points on a side the pictures of a piece need: what is large on the character gets more."""
    t, u = p.P[p.F], p.UV[p.F]
    d, e = u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
    flat = np.abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]).sum()
    real = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum()
    much, most = FINE.get(kind, FINE["armor"])
    n = np.sqrt(real / max(flat, 1e-9)) * much
    return int(min(most, 64 * 2 ** max(0, np.ceil(np.log2(max(n, 1) / 64)))))


def _sized(a, n):
    """A picture (values 0..1) as n x n x colours."""
    if a.shape[:2] == (n, n): return a
    from PIL import Image
    b = (a * 255 + .5).astype("u1")
    return np.asarray(Image.fromarray(b, "RGBA" if a.shape[2] == 4 else "RGB").resize((n, n), Image.BILINEAR), np.float32) / np.float32(255)


def dressed(files, mat, kind, n):
    """What a piece looks like: {"colour": screen colour when it is the same everywhere, "map": picture, "alpha": how much is there,
    "normal": bumps}, the pictures as u1, n points on a side."""
    out = {"colour": PLAIN.get(kind, PLAIN["armor"])}
    if not mat: return out
    p, c = mat["pictures"], mat["colours"]
    u1 = lambda a: (np.clip(a, 0, 1) * 255 + .5).astype("u1")
    base = p.get("_baseColorTexture", "")
    if "_irisDiffuseTexture" in p:                                             # an eye: the iris lies on the ball, the pupil on the iris
        n = 256; a = None
        for t in (base, p["_irisDiffuseTexture"], p.get("_pupilTexture", "")):
            b = stagefiles.picture(files, t, n, True)
            if b is None: continue
            b = _sized(b, n); a = b[..., :3] if a is None else a + (b[..., :3] - a) * b[..., 3:]
        if a is not None: out["map"] = u1(a)
        return out
    if mat["cut"] or "_hairDyeingColor" in c:
        a = stagefiles.picture(files, base, n, True)
        if a is not None and a[..., 3].min() < .9: out["alpha"] = u1(_sized(a, n)[..., 3])
    if "_hairDyeingColor" in c:
        out["colour"] = tuple(max(x, .055) for x in c["_hairDyeingColor"][:3])  # (black hair still has a shine)
        return out

    def at(path):
        a = stagefiles.picture(files, path, n)
        return None if a is None else _sized(a, n).reshape(-1, 3)
    a = stagefiles.painted(files, mat, at)
    if a is not None and len(a) == 1: out["colour"] = tuple(a[0])
    elif a is not None: out["map"] = u1(a.reshape(n, n, 3))
    if kind == "nude": return out
    b = p.get("_normalTexture", "")
    a = stagefiles.picture(files, b, n) if b and "nonetexture" not in b else None
    if a is not None:
        a = _sized(a, n)[..., :2] * 2 - 1
        out["normal"] = u1(np.dstack([a, np.sqrt(np.maximum(0, 1 - a[..., 0] ** 2 - a[..., 1] ** 2))]) / 2 + .5)
    return out


def moved_bones(sk):
    """For each bone: [(bone that animations move, share)]."""
    out = []
    for i, n in enumerate(sk.names):
        if not HELPER.search(n) or n in ("Bip01 Neck", "Bip01 Head"): out.append([(i, 1.0)]); continue
        side = "L" if re.search(r"(^|[ _])L([ _]|$)|_L$", n) else "R" if re.search(r"(^|[ _])R([ _]|$)|_R$", n) else ""
        got = []
        for pat, to in HELPERS:
            if re.search(pat, n):
                for name, share in to:
                    if "@" in name and not side: continue
                    j = sk.by_name.get(name.replace("@", side))
                    if j is not None: got.append((j, share))
                break
        if not got:
            p = sk.parents[i]
            while p >= 0 and HELPER.search(sk.names[p]) and sk.names[p] not in ("Bip01 Neck", "Bip01 Head"): p = sk.parents[p]
            got = [(max(p, 0), 1.0)]
        t = sum(x[1] for x in got)
        out.append([(j, x / t) for j, x in got])
    return out


def _spread(P, F, step=.012):
    """Points all over a shape, about `step` metres apart, and the corner of the shape each is nearest to."""
    t = P[F]
    many = np.ceil(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2 / step ** 2).astype(int).clip(1, 400)
    which = np.repeat(np.arange(len(F)), many); i = np.arange(len(which))
    a, b = np.mod(i * .7548776662466927, 1), np.mod(i * .5698402909980532, 1)      # (evenly spread, and the same every time)
    over = a + b > 1; a[over], b[over] = 1 - a[over], 1 - b[over]
    w = np.stack([1 - a - b, a, b], 1)
    return np.concatenate([P[F.ravel()], (t[which] * w[:, :, None]).sum(1)]), np.concatenate([F.ravel(), F[which, w.argmax(1)]])


def _cut(P, spaces):
    """Which points are in one of these spaces (stageio.cut_volumes)."""
    out = np.zeros(len(P), bool)
    for a in spaces: out |= (P @ a[:, :3].T + a[:, 3] < 0).all(1)
    return out


def _tucked(P, N, over):
    """The points of a garment, pushed in where they would stick out of what is worn over them. over: [(k-d tree of points all over the
    garment over it, those points, which way they look, its reach)]."""
    P, by = P.copy(), np.zeros(len(P))
    for kd, Q, M, reach in over:
        d, j = kd.query(P, k=6, distance_upper_bound=reach + .02); ok = np.isfinite(d); j = np.minimum(j, len(Q) - 1)
        v = Q[j] - P[:, None]; out = (v * N[:, None]).sum(2)                    # how far the other garment is outside (inside: less than 0)
        ok &= (np.linalg.norm(v - out[..., None] * N[:, None], axis=2) < .02) & ((M[j] * N[:, None]).sum(2) > .3) & (out < .004) & (out > -reach)
        by = np.maximum(by, np.where(ok, .004 - out, 0).max(1))
    return P - N * by[:, None]


def _bytes(W):
    """Shares that add up to 1 as bytes that add up to 255."""
    b = np.round(W * 255).astype(int); b[:, 0] += 255 - b.sum(1)
    return b


def body(files, key, crowd=False):
    """The pack of a character: skeleton, and skin, hair and clothes as one shape with a picture for each piece ("looks"). crowd: simpler, with
    one colour for each point ("C") instead of pictures."""
    want = CROWD if crowd else WANT
    who = files.person(key)
    sk = files.skeleton(who["skeleton"])
    own = stageio.read_pabc(files.load(who["own"])) if who["own"] else {}
    rest = sk.locals(sk.varied(own))
    h = sk.by_name.get("Bip01 Head")
    if h is not None and .5 < who["head"] < 2: rest[h][:3, :3] *= who["head"]
    look, got = moved_bones(sk), []
    hairy = {f for _k, f in who["parts"] if who["worn"].get(f, ("",))[0] in ("Hair", "LongHair", "Hair_Tail")}
    hat = any(k == "armor" and f in hairy for k, f in who["parts"])                   # a helmet that brings the hair that shows under it
    for kind, f in who["parts"]:
        if NOT_SEEN.search(f) or hat and kind == "hair" and f in hairy: continue
        if "/head/hair/" in f: kind = "hair"                                 # (a helmet can bring hair of its own)
        paint = stagefiles.materials(files, f)
        try: parts, _lod = stageio.read_pac(files.load(f), sk, min(600, want["head"]) if "_tooth_" in f else want.get(kind, want["armor"]))
        except StageError: continue
        for p in parts:
            # (a cloak has a second shape for flying, which hangs on bones of its own)
            if not len(p.F) or np.abs(p.P).max() > 60 or "flight" in p.name.lower() or NOT_SEEN.search(p.name.lower()) or (p.BW.sum(1) == 0).mean() > .2: continue
            p.paint = paint.get(p.name.lower())
            W = np.zeros((len(p.P), len(sk.names)), np.float32)
            for c in range(p.BI.shape[1]):
                for j in np.unique(p.BI[:, c]):
                    m = (p.BI[:, c] == j) & (p.BW[:, c] > 0)
                    for to, share in look[j] if m.any() else (): W[m, to] += p.BW[m, c] * share
            got.append((kind if "underwear" not in f and "/uw_" not in f else "armor", p, W, f))
    if not got: raise StageError("Nothing of this character's body could be read.")
    # what is worn over what: the game's table says which kinds of garment hide which; each garment has the spaces it hides things in, and
    # what is still in the way there is pushed in
    from scipy.spatial import cKDTree
    hides, spaces, points = files.hides(), {f: stageio.cut_volumes(files.load(f)) for f in {x[3] for x in got}}, {}
    worn = {f: who["worn"].get(f, ("", 0.0)) for f in spaces}
    for k, p, _w, f in got:
        if k == "armor" and worn[f][1] > 0: q, c = _spread(p.P, p.F); points.setdefault(f, []).append((q, p.N[c]))
    trees = {}
    for f, l in points.items(): q = np.concatenate([x[0] for x in l]); trees[f] = (cKDTree(q), q, np.concatenate([x[1] for x in l]), min(worn[f][1], .03))
    P, N, UV, F, BI, BW, C, n, looks, files_of, pics = [], [], [], [], [], [], [], 0, [], {}, {}
    for kind, p, W, f in got:
        t, over = p.F, [g for g in spaces if g != f and worn[f][0] in hides.get(worn[g][0], ())]
        for g in over: t = t[~_cut(p.P, spaces[g])[t].all(1)]
        if not len(t): continue
        P0 = _tucked(p.P, p.N, [trees[g] for g in over if g in trees])
        # (what is left of the body between the clothes needs no fine picture; hands do)
        look = dressed(files, p.paint, kind, 64) if crowd or kind == "nude" and "hand" not in p.name.lower() else dressed(files, p.paint, "head" if kind == "nude" else kind, _side(p, "head" if kind == "nude" else kind))
        u, inv = np.unique(t, return_inverse=True)
        if crowd:
            c, uv = np.tile(np.array(look["colour"], float), (len(u), 1)), np.mod(p.UV[u], 1)
            if "map" in look: m = look["map"]; c = m[(uv[:, 1] * len(m)).astype(int) % len(m), (uv[:, 0] * len(m)).astype(int) % len(m)] / 255
            C.append(c); look = {}
        one = {"from": sum(x.size for x in F), "count": t.size, "piece": p.name}
        for k, a in look.items():
            if k == "colour": one[k] = [round(float(x), 4) for x in a]; continue
            name = files_of.setdefault((k, a.tobytes()), "%s%d" % (k, len(files_of))); one[k] = name
            if name not in pics: pics[name] = ("u1", as_file(a, k == "normal"))
        looks.append(one)
        W = W[u]
        four = np.argsort(-W, 1)[:, :4]
        w = np.take_along_axis(W, four, 1); w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        P.append(P0[u]); N.append(p.N[u]); UV.append(p.UV[u]); F.append(inv.reshape(-1, 3) + n); BI.append(four); BW.append(w); n += len(u)
    P, N, UV, F, BI, BW = (np.concatenate(x) for x in (P, N, UV, F, BI, BW))
    # only the bones something hangs on, with everything above them, and those a thing can be held with
    keep = set(np.unique(BI[BW > 0]).tolist()) | {i for i, x in enumerate(sk.names) if re.search(r"Weapon|Socket|MoveControl|_Position_", x)}
    for i in list(keep):
        while i >= 0 and i not in keep or i >= 0 and sk.parents[i] not in keep and sk.parents[i] >= 0: keep.add(i); i = sk.parents[i]; keep.add(i)
    keep = sorted(keep); no = {b: i for i, b in enumerate(keep)}
    rp, rq, rs = zip(*(parts_of(rest[b]) for b in keep))
    back = np.array([np.linalg.inv(sk.world[b]) for b in keep])                    # rows; three.js reads them as columns: the same 16 numbers
    remap = np.zeros(len(sk.names), int); remap[keep] = range(len(keep))
    return pack({"what": "person", "key": key, "tall": round(who["tall"], 4), "bones": [sk.names[b] for b in keep], "hashes": [sk.hashes[b] for b in keep],
                 "parents": [no.get(sk.parents[b], -1) for b in keep], "triangles": len(F), "rig": who["skeleton"].rsplit("/", 1)[-1][:-4], **({} if crowd else {"looks": looks})},
                rp=("f", rp), rq=("f", rq), rs=("f", rs), back=("f", back), P=("f", P), N=("i1", np.round(np.pad(N, ((0, 0), (0, 1))) * 127)), **({"C": ("u2", light(np.concatenate(C)))} if crowd else {"UV": ("f", UV)}), F=("u4", F), BI=("u2", np.where(BW > 0, remap[BI], 0)), BW=("u1", _bytes(BW)), **pics)


class Pieces:
    """Pieces with a picture or a colour each, for the page. Every list holds all pieces one after the other: "v", "n" = the first point of a
    piece and how many, "f", "m" = the same for the corners of its triangles (counted from its own first point), "c" = its first point colour."""

    def __init__(self): self.about, self.P, self.F, self.UV, self.C, self.pics, self.v, self.f, self.c = [], [], [], [], [], {}, 0, 0, 0

    def picture(self, name, data):
        if data is not None: self.pics[name] = ("u1", np.frombuffer(data, "u1") if isinstance(data, bytes) else data)
        return name if data is not None else None

    def add(self, P, F, UV=None, C=None, **about):
        self.about.append({"v": self.v, "n": len(P), "f": self.f, "m": F.size, **{k: [round(float(x), 4) for x in a] if k in ("tint", "colour") else a for k, a in about.items() if a not in (None, False)}})
        if C is not None: self.about[-1]["c"] = self.c; self.C.append(light(C)); self.c += len(P)
        self.P.append(P); self.F.append(F); self.UV.append(UV if UV is not None else np.zeros((len(P), 2))); self.v += len(P); self.f += F.size

    def pack(self, about):
        z = lambda a, k: np.concatenate(a) if a else np.zeros((0, k))
        return pack({**about, "pieces": self.about, "triangles": self.f // 3}, P=("f", z(self.P, 3)), F=("u4", z(self.F, 3)), UV=("f", z(self.UV, 2)), C=("u2", z(self.C, 3)), **self.pics)


def thing(files, path):
    """The pack of a still thing: its real shape with its pictures."""
    d = files.prefab(path)
    out, no_rig = Pieces(), stageio.Skeleton(["root"], [0], [-1], np.eye(4)[None])
    for q in sorted(set(re.findall(rb"(?:character|object)/[\w/.%-]+?\.pa[cm](?!_|lod)", d))):
        f = q.decode().lower()
        if "/system/" in f: continue                                          # marks for the makers of the game
        if f.endswith(".pam"):
            st = stageworld.store(files); s = stageworld.shape(st, f + "i") or stageworld.shape(st, f)
            if s is None: continue
            i = next((i for i, l in enumerate(s.lods) if l[1] <= THING), len(s.lods) - 1)
            for m, P, UV, F in s.pieces(i):
                see = bool(m["cut"] or m["clear"]); name = "map%d" % len(out.pics)
                out.add(P, F, UV, map=out.picture(name, stageworld.picture(files, m["picture"], 512, see) if m["picture"] else None), tint=m["tint"], colour=m["colour"], cut=m["cut"], clear=m["clear"], kind="thing")
            continue
        try: parts = stageio.read_pac(files.load(f), no_rig, THING)[0]
        except StageError: continue
        paint = stagefiles.materials(files, f)
        for p in parts:
            if not len(p.F): continue
            look = dressed(files, paint.get(p.name.lower()), "armor", 512)
            P, F, UV = stagefiles.used_only(p.P, p.F, p.UV)
            out.add(P, F, UV, map=out.picture("map%d" % len(out.pics), as_file(look["map"], False)) if "map" in look else None, tint=(1, 1, 1), colour=look["colour"], both=True, kind="thing")
    if not out.P: raise StageError("This thing has no shape that can be read.")
    return out.pack({"what": "thing", "size": np.round(np.ptp(np.concatenate(out.P), 0), 4).tolist()})


def world(files, key):
    """The pack of what stands around a scene. key: {"at": its place in the world, "turn": 3x3, "spots": [places of people and cameras]}
    (JSON)."""
    k = json.loads(key)
    r = stageworld.around(files, k["at"], np.array(k["turn"], float), spots=k["spots"], most=WORLD)
    out, names = Pieces(), {}
    for p in r["pieces"]:
        see = bool(p["cut"] or p["clear"]); what = (p["picture"], see)
        if p["picture"] and what not in names: names[what] = out.picture("map%d" % len(names), stageworld.picture(files, p["picture"], 256, see))
        out.add(p["P"], p["F"], p["UV"], p["C"], map=names.get(what), tint=p["tint"], colour=p["colour"], kind=p["kind"], over=p["over"], cut=p["cut"], clear=p["clear"])
    return out.pack({"what": "world", "things": r["things"], "under": r["under"]})


MAKE = {"person": lambda files, key: body(files, int(key)), "crowd": lambda files, key: body(files, int(key), True), "thing": thing, "world": world}      # (the key can come from a command line)
