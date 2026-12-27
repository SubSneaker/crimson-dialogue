"""Fits an animation somebody brings along (motionfiles.py) to a body of the game (CONTRACT.md 6z). EXPERIMENTAL.

    who = roles(names, parents)            which bone of the file is the left upper arm, the hips ... (by name and by what hangs on what)
    clip = fit(take, skeleton, usual)      the same movement on the game's body, as a stageio.Clip
    paa(clip, ...), metabin(seconds)       as files the game reads

How it is fitted: for every bone the file says how it is turned from where it is at rest. That turn is given to the same bone of the
game's body, whose arms hang differently at rest (so first both limbs are laid in the same direction). The way of the hips is made
larger or smaller by the length of the legs, and the whole is put on the ground.

The game's axes: x = the person's left, y = up, they look along -z; left-handed. Matrices are for row vectors.
"""
import re
import struct

import numpy as np

import stageio
from motionfiles import MotionError, Take
from stagemath import mats_of, quats_of, slerp, steady

FPS = 30.0
SKIP = {"twist", "twst", "roll", "ik", "pole", "end", "nub", "tip", "helper", "jiggle", "weapon", "socket", "prop", "attach", "metacarpal", "footsteps", "target", "effector", "site"}
FINGERS = {"thumb": 0, "index": 1, "middle": 2, "mid": 2, "ring": 3, "pinky": 4, "pinkie": 4, "little": 4}
NEEDED = {"hips": "the hips", "L thigh": "the left thigh", "R thigh": "the right thigh", "L calf": "the left shin", "R calf": "the right shin", "L foot": "the left foot", "R foot": "the right foot",
          "L upperarm": "the left upper arm", "R upperarm": "the right upper arm", "L forearm": "the left forearm", "R forearm": "the right forearm", "head": "the head"}
GAME = dict({"hips": "Bip01", "neck": "Bip01 Neck", "head": "Bip01 Head", "spine0": "Bip01 Spine", "spine1": "Bip01 Spine1", "spine2": "Bip01 Spine2"},
            **{"%s %s" % (s, a): "Bip01 %s %s" % (s, b) for s in "LR" for a, b in (("clavicle", "Clavicle"), ("upperarm", "UpperArm"), ("forearm", "Forearm"), ("hand", "Hand"), ("thigh", "Thigh"), ("calf", "Calf"), ("foot", "Foot"), ("toe", "Toe0"))},
            **{"%s finger%d%d" % (s, f, j): "Bip01 %s Finger%d%s" % (s, f, j or "") for s in "LR" for f in range(5) for j in range(3)})


# ------------------------------------------------------------------------------------------------- which bone is what

def words(name):
    n = re.sub(r"^.*[:|]", "", name)
    n = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", n)
    return [w.lower() for w in re.split(r"[^A-Za-z0-9]+", n) if w]


def _part(w):
    """(side, part) of a bone by the words of its name; part "" when it is nothing known."""
    side = "L" if "left" in w or "l" in w or "lft" in w else "R" if "right" in w or "r" in w or "rgt" in w or "rt" in w else ""
    if SKIP & set(w): return side, ""
    digits = [x for x in w if x.isdigit()]
    c = "".join(x for x in w if not x.isdigit() and x not in ("left", "right", "l", "r", "lft", "rgt", "rt", "def", "org", "bip", "mixamorig", "character", "j", "sec", "b", "jnt", "joint", "bone", "skel"))
    if not side:
        return "", "hips" if c in ("hips", "hip", "pelvis", "root hips", "cog") else "neck" if c.startswith("neck") else "head" if c == "head" else ""
    f = next((v for k, v in FINGERS.items() if k in c), None)
    if f is not None: return side, "finger%d" % f
    if "finger" in c and digits: return side, "finger%s" % digits[-1][0]                        # Finger0, Finger01: finger 0, its 2nd joint
    for part, pat in (("toe", r"toe|ball$"), ("foot", r"foot|ankle"), ("forearm", r"fore_?arm|lower?arm|elbow|armlower"), ("upperarm", r"up(per)?arm|shldr|armupper"), ("hand", r"hand$|wrist|hand(?!le)"),
                      ("thigh", r"thigh|up(per)?leg|legupper|femur"), ("calf", r"calf|shin|knee|lower?leg|leglower|tibia"), ("clavicle", r"clavicle|collar"), ("shoulder", r"shoulder"), ("arm", r"^arm$"), ("leg", r"^leg$"), ("hip", r"^hips?$|^buttock$")):
        if re.search(pat, c): return side, part
    return side, ""


def _plain(names):
    """The names without the figure's own name in front of every one ("Bob_LeftArm")."""
    names = [re.sub(r"^.*[:|]", "", n) for n in names]
    front = [m.group(0) if m else "" for m in (re.match(r"[^_.\- ]+[_.\- ]+(?=.)", n) for n in names)]
    top = max(set(front), key=front.count) if front else ""
    return [n[len(top):] if top and f == top else n for n, f in zip(names, front)] if top and front.count(top) > .6 * len(names) else names


def roles(names, parents):
    """{role: number of the bone}. MotionError when something without which nothing can be fitted is missing."""
    given, names = names, _plain(names)
    kind = [_part(words(n)) for n in names]
    deep = []
    for i, p in enumerate(parents): deep.append(0 if p < 0 else deep[p] + 1)
    out = {}
    for s in "LR":
        here = {}
        for i, (side, part) in enumerate(kind):
            if side == s and part: here.setdefault(part, []).append(i)
        first = lambda part: min(here[part], key=lambda i: (deep[i], i)) if here.get(part) else None
        arm, sh = first("upperarm"), first("shoulder")
        if arm is None: arm = first("arm")
        if arm is None: arm, sh = sh, None
        thigh, hip = first("thigh"), first("hip")
        if thigh is None: thigh = hip
        calf = first("calf")
        if calf is None: calf = first("leg")
        if thigh is None and calf is not None and len(here.get("leg", ())) > 1: thigh, calf = sorted(here["leg"], key=lambda i: deep[i])[:2]
        for part, i in (("clavicle", first("clavicle") if first("clavicle") is not None else sh), ("upperarm", arm), ("forearm", first("forearm")), ("hand", first("hand")), ("thigh", thigh), ("calf", calf), ("foot", first("foot")), ("toe", first("toe"))):
            if i is not None: out["%s %s" % (s, part)] = i
        for f in range(5):
            for j, i in enumerate(sorted(here.get("finger%d" % f, ()), key=lambda i: deep[i])[:3]): out["%s finger%d%d" % (s, f, j)] = i
    for part in ("neck", "head"):
        got = [i for i, k in enumerate(kind) if k == ("", part)]
        if got: out[part] = min(got, key=lambda i: (deep[i], i)) if part == "neck" else max(got, key=lambda i: -deep[i])

    def up(i):
        r = []
        while i >= 0: r.append(i); i = parents[i]
        return r
    a, b, h = out.get("L thigh"), out.get("R thigh"), out.get("head")
    if None not in (a, b, h):                                      # the hips: where both legs and the back come together
        out["hips"] = next((i for i in up(a) if i in set(up(b)) and i in set(up(h))), None)
        if out["hips"] is None: del out["hips"]
        else:
            row = up(h)[1:]; row = row[:row.index(out["hips"])][::-1]
            neck = out.get("neck")
            if neck in row: row = row[:row.index(neck)]
            row = [i for i in row if not SKIP & set(words(names[i]))]
            for j, i in enumerate(row): out["back%d" % j] = i
    miss = [w for k, w in NEEDED.items() if k not in out]
    if miss: raise MotionError("This animation cannot be fitted by itself: %s not found among its bones (%s …)." % (", ".join(miss[:3]) + (" and more were" if len(miss) > 3 else " was" if len(miss) == 1 else " were"), ", ".join(given[:6])[:120]))
    return out


# ------------------------------------------------------------------------------------------------- fitting

def _unit(v): return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _between(a, b):
    """The smallest turn (3x3, row vectors) that lays direction a on direction b."""
    a, b = _unit(a), _unit(b); d = float(a @ b)
    if d < -.9999:
        x = _unit(np.cross(a, [1.0, 0, 0] if abs(a[0]) < .9 else [0, 1.0, 0])); return 2 * np.outer(x, x) - np.eye(3)
    v = np.cross(a, b); k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return (np.eye(3) + k + k @ k / (1 + d)).T


def _frame(a, b):
    a = _unit(a); b = _unit(b - (b @ a) * a)
    return np.stack([a, b, np.cross(a, b)])


def _axes(pos, who):
    """How the figure stands: [its left, up, forward] as rows, from places at rest; None when that cannot be told."""
    p = lambda k: pos[who[k]]
    feet = (p("L foot") + p("R foot")) / 2
    up = _unit(p("head") - feet) if np.linalg.norm(p("head") - feet) > 1e-6 else None
    left = p("L thigh") - p("R thigh")
    if up is None or np.linalg.norm(left) < 1e-9: return None
    # upright means along one of the file's own axes, if it nearly is
    i = int(np.argmax(np.abs(up)))
    if abs(up[i]) > .96: up = np.sign(up[i]) * np.eye(3)[i]
    left = left - (left @ up) * up
    if np.linalg.norm(left) < 1e-9: return None
    left = _unit(left)
    j = int(np.argmax(np.abs(left)))
    if abs(left[j]) > .985 and abs(up[j]) < .1: left = np.sign(left[j]) * np.eye(3)[j]; left = _unit(left - (left @ up) * up)
    fwd = np.cross(left, up)                                       # right-handed files; a left-handed one is told by its toes
    toes = sum((pos[who[s + " toe"]] - p(s + " foot") for s in "LR" if s + " toe" in who), np.zeros(3))
    toes = toes - (toes @ up) * up
    if np.linalg.norm(toes) > 1e-9 and _unit(toes) @ fwd < -.5: fwd = -fwd
    return np.stack([left, up, fwd])


def _stands(pos, who):
    """How much a pose looks like somebody standing straight with both arms alike (more is better)."""
    ax = _axes(pos, who)
    if ax is None: return -9.0
    q = lambda k: pos[who[k]] @ ax.T
    legs = [_unit(q(b) - q(a))[1] for s in "LR" for a, b in ((s + " thigh", s + " calf"), (s + " calf", s + " foot"))]
    arms = [_unit(q(s + " forearm") - q(s + " upperarm")) for s in "LR"]
    return float(-np.mean(legs) + .5 * (arms[0] @ (arms[1] * [-1, 1, 1])) + .5 * _unit(q("head") - q("hips"))[1])


def fit(take, sk, usual=None):
    """The take on the skeleton `sk` (stageio.Skeleton) as a stageio.Clip. usual: a Clip of somebody just standing there; what the
    file does not say (fingers, the places things hang on) stays as in it."""
    who = roles(take.names, take.parents)
    rests = sorted(range(len(take.rests)), key=lambda i: -(_stands(take.rests[i][1], who) - .12 * i))
    rest_rot, rest_pos = take.rests[rests[0]]
    ax = _axes(rest_pos, who)
    if ax is None: raise MotionError("The figure in this file does not stand anywhere, so it cannot be fitted.")
    C = np.stack([ax[0], ax[1], -ax[2]]).T                          # a point of the file @ C = in the game's axes
    f = len(take.rot)
    src = who
    W = {k: C.T @ (rest_rot[i].T @ take.rot[:, i]) @ C for k, i in src.items()}                       # each bone's turn away from rest
    S0 = {k: rest_pos[i] @ C for k, i in src.items()}
    S = {k: take.pos[:, src[k]] @ C for k in ("L thigh", "R thigh")}
    # the back: three bones in the game, any number in the file
    back = [W["hips"]] + [W["back%d" % j] for j in range(20) if "back%d" % j in W]
    if len(back) == 1: back.append(W.get("neck", W["head"]))
    q = [quats_of(m) for m in back]
    for j in range(3):
        x = (j + 1) / 3 * (len(back) - 1); a = min(int(x), len(back) - 2)
        W["spine%d" % j] = mats_of(slerp(q[a], q[a + 1], x - a))
    if "neck" not in W: W["neck"] = mats_of(slerp(quats_of(W["spine2"]), quats_of(W["head"]), .5))
    for s in "LR":
        W.setdefault(s + " clavicle", W["spine2"]); W.setdefault(s + " hand", W[s + " forearm"]); W.setdefault(s + " toe", W[s + " foot"])

    # the game's body
    bone = {k: sk.by_name[n] for k, n in GAME.items() if n in sk.by_name}
    if any(k not in bone for k in NEEDED): raise MotionError("This body is not a person's, so an animation cannot be fitted to it.")
    T0 = {k: sk.world[i][3, :3] for k, i in bone.items()}
    TR = sk.world[:, :3, :3] / np.linalg.norm(sk.world[:, :3, :3], axis=2, keepdims=True)

    # how both bodies' limbs lie at rest
    A = {}
    way = lambda P, a, b: P[b] - P[a] if a in P and b in P and np.linalg.norm(P[b] - P[a]) > 1e-6 else None
    for s in "LR":
        for a, b in (("upperarm", "forearm"), ("forearm", "hand"), ("thigh", "calf"), ("calf", "foot")):
            t, u = way(T0, s + " " + a, s + " " + b), way(S0, s + " " + a, s + " " + b)
            if t is not None and u is not None: A[s + " " + a] = _between(t, u)
        across = lambda P: P[s + " finger40"] - P[s + " finger10"] if s + " finger40" in P and s + " finger10" in P else None
        t, u, ta, ua = way(T0, s + " hand", s + " finger20"), way(S0, s + " hand", s + " finger20"), across(T0), across(S0)
        both = ta is not None and ua is not None and np.linalg.norm(ua) > 1e-6
        if t is not None and u is not None: A[s + " hand"] = _frame(t, ta).T @ _frame(u, ua) if both else _between(t, u)
        else: A[s + " hand"] = A.get(s + " forearm", np.eye(3))
        for g in range(5):
            last = A[s + " hand"]
            for j in range(3):
                k, n = "%s finger%d%d" % (s, g, j), "%s finger%d%d" % (s, g, j + 1)
                t, u = way(T0, k, n), way(S0, k, n)
                if t is not None and u is not None: last = _frame(t, ta).T @ _frame(u, ua) if g and both else A[s + " hand"] @ _between(t @ A[s + " hand"], u)
                A[k] = last
        flat = lambda v: v * [1, 0, 1]
        t, u = way(T0, s + " foot", s + " toe"), way(S0, s + " foot", s + " toe")
        if t is not None and u is not None and np.linalg.norm(flat(t)) > 1e-6 and np.linalg.norm(flat(u)) > .3 * np.linalg.norm(u): A[s + " foot"] = A[s + " toe"] = _between(flat(t), flat(u))

    # where it begins: at the person's own place, looking the way they look
    def looks(m):
        l, w = np.array([1.0, 0, 0]) @ m, np.array([0, 0, -1.0]) @ m                                # their left, and ahead
        by_left, by_fwd = np.arctan2(-l[..., 2], l[..., 0]), np.arctan2(-w[..., 0], -w[..., 2])
        return np.where(np.hypot(l[..., 0], l[..., 2]) > np.hypot(w[..., 0], w[..., 2]) - .2, by_left, by_fwd)

    def turned(a):
        a = np.atleast_1d(a); c, s, z, o = np.cos(a), np.sin(a), np.zeros(len(a)), np.ones(len(a))
        return np.stack([np.stack([c, z, -s], -1), np.stack([z, o, z], -1), np.stack([s, z, c], -1)], -2)
    ground = min(S0["L foot"][1], S0["R foot"][1])
    k = (min(T0["L thigh"][1], T0["R thigh"][1]) - min(T0["L foot"][1], T0["R foot"][1])) / max(1e-9, (S0["L thigh"][1] + S0["R thigh"][1]) / 2 - ground)
    begin = turned(-looks(W["hips"])[0])[0]
    W = {n: m @ begin for n, m in W.items()}
    mid = (S["L thigh"] + S["R thigh"]) / 2 * k
    mid = (mid - mid[0] * [1, 0, 1]) @ begin + [0, min(T0["L foot"][1], T0["R foot"][1]) - ground * k, 0]
    hips = mid - ((T0["L thigh"] + T0["R thigh"]) / 2 - T0["hips"]) @ W["hips"]

    # every bone of the game's body in the world
    keep = dict(usual.tracks) if usual is not None else {}
    kind, rest = {i: n for n, i in bone.items()}, sk.locals()
    need = set()
    for i in bone.values():
        while i >= 0: need.add(i); i = sk.parents[i]
    R, P, own = {}, {}, {}
    for i in sorted(need):
        p, n = sk.parents[i], kind.get(i)
        if n in W: R[i] = TR[i] @ A.get(n, np.eye(3)) @ W[n]
        else:
            t = keep.get(sk.hashes[i], {}).get("R"); m = (mats_of(t[1][0]) if t else np.eye(3)) @ rest[i][:3, :3]
            R[i] = m @ R[p] if p >= 0 else np.tile(m, (f, 1, 1))
        t = keep.get(sk.hashes[i], {}).get("T"); at = rest[i][3, :3] + (t[1][0] @ rest[i][:3, :3] if t else 0)
        P[i] = hips.copy() if n == "hips" else at @ R[p] + P[p] if p >= 0 else np.tile(at, (f, 1))
        own[i] = R[i] @ np.swapaxes(R[p], 1, 2) if p >= 0 else R[i]
    # on the ground: the lowest thing that touches it, over the whole movement
    low = np.min([P[bone[n]][:, 1] - min(T0[n][1], most) for n, most in [(s + " " + b, m) for s in "LR" for b, m in (("foot", 9), ("toe", 9), ("calf", .07), ("hand", .04), ("forearm", .06))] + [("head", .12), ("hips", .12), ("spine2", .14)] if n in bone], 0)
    lift = -float(np.percentile(low, 4))
    h = bone["hips"]
    P[h][:, 1] += lift

    # as changes from rest, the way the game keeps it
    c = stageio.Clip(); c.frames = f; c.seconds = (f - 1) / FPS; c.whole = True
    fr = np.arange(f)

    def put(i, m, to):
        q = steady(quats_of(m @ rest[i][:3, :3].T)); to["R"] = (fr[:1], q[:1]) if np.abs(q - q[0]).max() < 1e-4 else (fr, q)
    face = np.unwrap(looks(W["hips"]))
    flat = turned(face); at = P[h] * [1, 0, 1]
    for i in sorted(need):
        if i == h: continue
        t = {}
        if kind.get(i) in W: put(i, own[i], t)
        else: t.update(keep.get(sk.hashes[i], {}))
        if "T" not in t and "T" in keep.get(sk.hashes[i], {}): t["T"] = keep[sk.hashes[i]]["T"]
        c.tracks[sk.hashes[i]] = {ch: (v[0][:1] * 0, v[1][:1]) if kind.get(i) not in W or ch != "R" else v for ch, v in t.items()}
    steps = sk.by_name.get("Bip01 Footsteps")
    for bh, t in keep.items():                                     # everything else stands still
        if bh in c.tracks or bh not in sk.index or sk.index[bh] in (h, steps): continue
        c.tracks[bh] = {ch: (v[0][:1] * 0, v[1][:1]) for ch, v in t.items()}
    if steps is not None and sk.parents[steps] == h:               # it stays on the ground under them
        w = sk.world[steps]; m = w[:3, :3] @ flat; p = w[3, :3] @ flat + at
        t = {}; put(steps, m @ np.swapaxes(R[h], 1, 2), t)
        t["T"] = (fr, (np.einsum("fi,fji->fj", p - P[h], R[h]) - rest[steps][3, :3]) @ rest[steps][:3, :3].T); c.tracks[sk.hashes[steps]] = t
    t = {}; put(h, R[h], t)
    t["T"] = (fr, (P[h] - rest[h][3, :3]) @ rest[h][:3, :3].T)
    move = sk.by_name.get("B_MoveControl_01")
    if move is not None and (np.abs(at).max() > .01 or np.abs(face).max() > .02):
        c.wide[sk.hashes[move]] = {"R": (fr, steady(quats_of(flat))), "T": (fr, at)}
    c.wide[sk.hashes[h]] = t
    c.bones = {n: i for n, i in who.items()}
    return c


def take_of(c, sk, name=""):
    """An animation of the game as a Take, to fit it to another body."""
    n, f = len(sk.names), max(2, int(round(c.seconds * FPS)) + 1)
    rest, R, P = sk.locals(), np.zeros((f, n, 3, 3)), np.zeros((f, n, 3))
    x = np.arange(f)

    def keys(t, ch):
        a, v = t[ch]; j = np.clip(np.searchsorted(a, x, "right") - 1, 0, len(a) - 1); k = np.minimum(j + 1, len(a) - 1)
        w = np.clip((x - a[j]) / np.maximum(a[k] - a[j], 1), 0, 1)
        return slerp(v[j], v[k], w) if ch == "R" else v[j] + (v[k] - v[j]) * w[:, None]
    for i, p in enumerate(sk.parents):
        t = dict(c.tracks.get(sk.hashes[i], {}), **(c.wide.get(sk.hashes[i], {}) if p < 0 else {}))
        m = (mats_of(keys(t, "R")) if "R" in t else np.tile(np.eye(3), (f, 1, 1))) @ rest[i][:3, :3]
        at = (keys(t, "T") @ rest[i][:3, :3] if "T" in t else np.zeros((f, 3))) + rest[i][3, :3]
        R[:, i], P[:, i] = (m, at) if p < 0 else (m @ R[:, p], np.einsum("fi,fij->fj", at, R[:, p]) + P[:, p])
    return Take(name, sk.names, sk.parents, [(sk.world[:, :3, :3], sk.world[:, 3, :3])], R, P)


# ------------------------------------------------------------------------------------------------- as files of the game

def _thin(f, v, most):
    """Leaves out keys that lie on the way between their neighbours anyway."""
    if len(f) < 3: return f, v
    keep, last = [0], 0
    for i in range(2, len(f)):
        x = (f[last + 1:i] - f[last]) / (f[i] - f[last])
        if np.abs(v[last] + (v[i] - v[last]) * x[:, None] - v[last + 1:i]).max() > most or i - last > 40: keep.append(i - 1); last = i - 1
    keep.append(len(f) - 1)
    return f[keep], v[keep]


def paa(c, sk):
    """The clip as an animation file: the plainest kind the game has (the one without words, words of its own or a skeleton's name)."""
    def track(h, t, wide):
        o = struct.pack("<I", h << 8)
        for ch, w in (("S", 3), ("R", 4), ("T", 3)):
            if ch not in t: o += b"\0\0"; continue
            f, v = _thin(np.asarray(t[ch][0]), np.asarray(t[ch][1], float), 4e-4 if ch == "R" else 5e-4)
            typ = [("f", "<u2"), ("_", "<u2"), ("v", "<f4", (w,))] if wide and ch == "T" else [("f", "<u2"), ("v", "<f2", (w,))]
            a = np.zeros(len(f), typ); a["f"], a["v"] = f, v
            o += struct.pack("<H", len(f)) + a.tobytes()
        return o
    wide = dict(c.wide)
    for n in ("B_TL_Position_01", "B_TL_Position_04", "B_TL_Position_02", "B_TL_Position_03"):
        if n in sk.by_name: wide.setdefault(sk.hashes[sk.by_name[n]], {"R": (np.zeros(1, int), np.array([[0, 0, 0, 1.0]])), "T": (np.zeros(1, int), np.zeros((1, 3)))})
    tracks = {h: t for h, t in c.tracks.items() if h not in wide}
    body = b"".join(track(h, t, False) for h, t in tracks.items()) + b"".join(track(h, t, True) for h, t in wide.items())
    still = struct.pack("<10f", 1, 1, 1, 0, 0, 0, 1, 0, 0, 0)
    tall = float(sk.world[sk.by_name["Bip01"]][3, 1])
    return (b"PAR " + bytes.fromhex("020300010203040506070809") + struct.pack("<I", 0xF) + still + still + struct.pack("<f", tall) + struct.pack("<fHH", c.seconds, len(tracks), len(wide)) +
            struct.pack("<I", len(body) - 10 * (len(tracks) + len(wide))) + body)


def metabin(seconds):
    """The small file the game keeps beside every animation, for one without steps or sounds of its own."""
    f = struct.pack("<f", seconds)
    return (bytes.fromhex("ffff0400000000000000000000000f000000010011000000") + b"AnimationMetaData" + bytes.fromhex("000000000000010000005100000000000000ffffffffffffffff4b0000000600000000000000000005000000000003") +
            bytes.fromhex("0000000000") + f + bytes.fromhex("0000000000") + f + bytes.fromhex("0400000000") + f + bytes.fromhex("050004000000") + b"\0" + f)
