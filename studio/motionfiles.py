"""Reads animations people make or download: .bvh, .glb/.gltf (in one file) and binary .fbx (CONTRACT.md 6z). Every reader gives
the same thing back, a list of Takes, which stagefit.py then fits to a body of the game. Nothing here knows the game.

Matrices are for row vectors (p @ M), whatever the file itself uses.
"""
import base64
import json
import re
import struct
import zlib

import numpy as np

from stagemath import quats_of, mats_of, slerp

FPS = 30.0
MAX_SECONDS, MAX_BONES = 180.0, 1500


class MotionError(ValueError):
    """This file cannot be used; the text says why, in plain words."""


class Take:
    """One animation: names, parents (-1 = none), rests: [(turns (n,3,3), places (n,3))] in which the figure may stand at rest,
    the likeliest first; rot (f,n,3,3), pos (f,n,3): every bone in the world, 30 times a second."""

    def __init__(self, name, names, parents, rests, rot, pos):
        self.name, self.names, self.parents, self.rests, self.rot, self.pos = name, names, parents, rests, rot, pos
        self.seconds = (len(rot) - 1) / FPS


def _times(seconds):
    if not seconds > 0: raise MotionError("The animation has no length.")
    if seconds > MAX_SECONDS: raise MotionError("The animation is %d seconds long; at most %d can be used." % (seconds, MAX_SECONDS))
    return np.arange(int(round(seconds * FPS)) + 1) / FPS


def _worlds(parents, rot, pos):
    """Every bone in the world, from turns (f,n,3,3) and places (f,n,3) seen from its parent."""
    R, P = rot.copy(), pos.copy()
    for i, p in enumerate(parents):
        if p < 0: continue
        R[:, i] = rot[:, i] @ R[:, p]
        P[:, i] = np.einsum("fi,fij->fj", pos[:, i], R[:, p]) + P[:, p]
    return R, P


def _axis(ax, deg):
    """(f,3,3) for row vectors of turns about one axis."""
    a = np.radians(np.asarray(deg, float)); c, s, o, z = np.cos(a), np.sin(a), np.ones_like(a), np.zeros_like(a)
    m = {"X": [[o, z, z], [z, c, s], [z, -s, c]], "Y": [[c, z, -s], [z, o, z], [s, z, c]], "Z": [[c, s, z], [-s, c, z], [z, z, o]]}[ax]
    return np.moveaxis(np.array(m), -1, 0)


# ------------------------------------------------------------------------------------------------- .bvh

def read_bvh(data):
    text = data.decode("utf-8", "replace")
    m = re.search(r"\bMOTION\b", text)
    if not m or "HIERARCHY" not in text[:2000].upper(): raise MotionError("This is not a .bvh animation.")
    tok = re.findall(r"[{}]|[^\s{}]+", text[:m.start()])
    names, parents, off, chan, stack, i, last = [], [], [], [], [], 0, None
    try:
        while i < len(tok):
            t = tok[i].upper()
            if t in ("ROOT", "JOINT", "END"):
                j = i + 1
                while tok[j] != "{": j += 1
                n = " ".join(tok[i + 1:j]) if t != "END" else (names[stack[-1]] if stack else "") + " End"
                last = len(names); names.append(n); parents.append(stack[-1] if stack else -1); off.append([0.0] * 3); chan.append([]); i = j; continue
            if t == "{": stack.append(last)
            elif t == "}": stack.pop()
            elif t == "OFFSET": off[stack[-1]] = [float(x) for x in tok[i + 1:i + 4]]; i += 3
            elif t == "CHANNELS": n = int(tok[i + 1]); chan[stack[-1]] = [x.lower() for x in tok[i + 2:i + 2 + n]]; i += 1 + n
            i += 1
        body = text[m.end():]
        h = re.search(r"Frames\s*:\s*(\d+)\s+Frame\s+Time\s*:\s*([\d.eE+-]+)", body, re.I)
        count, dt = int(h.group(1)), float(h.group(2))
        v = np.array(body[h.end():].split(), float)
    except (IndexError, ValueError, AttributeError, TypeError): raise MotionError("The .bvh file is damaged: its joints or its frames cannot be read.") from None
    width = sum(map(len, chan))
    if not width or len(names) > MAX_BONES or len(v) < width: raise MotionError("The .bvh file has no movement in it.")
    v = v[:len(v) // width * width].reshape(-1, width); f = len(v)
    if not 1e-4 < dt < 1: dt = 1 / FPS
    t = _times(max((f - 1) * dt, 1 / FPS))
    rot, pos, at = np.tile(np.eye(3), (f, len(names), 1, 1)), np.tile(np.array(off, float), (f, 1, 1)), 0
    for b, cs in enumerate(chan):
        r = np.tile(np.eye(3), (f, 1, 1))
        for c in cs:
            x = v[:, at]; at += 1
            if c.endswith("position"): pos[:, b, "xyz".index(c[0])] = x
            elif c.endswith("rotation"): r = _axis(c[0].upper(), x) @ r               # the last one named turns first
        rot[:, b] = r
    R, P = _worlds(parents, rot, pos)
    o = np.array(off, float)[None]
    rest = _worlds(parents, np.tile(np.eye(3), (1, len(names), 1, 1)), o)
    R, P = _again(np.arange(f) * dt, t, R, P)
    return [Take("", names, parents, [(rest[0][0], rest[1][0]), (R[0], P[0])], R, P)]


def _again(t0, t, R, P):
    """The same movement at other moments."""
    if len(t0) == len(t) and np.allclose(t0, t, atol=1e-4): return R, P
    j = np.clip(np.searchsorted(t0, t, "right") - 1, 0, max(0, len(t0) - 2)); k = np.minimum(j + 1, len(t0) - 1)
    x = np.clip((t - t0[j]) / np.maximum(t0[k] - t0[j], 1e-9), 0, 1)
    q = quats_of(R)
    return mats_of(slerp(q[j], q[k], x[:, None])), P[j] + (P[k] - P[j]) * x[:, None, None]


# ------------------------------------------------------------------------------------------------- .glb, .gltf

_GL = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_GLN = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_gltf(data):
    binary = None
    try:
        if data[:4] == b"glTF":
            at, js = 12, None
            while at + 8 <= len(data):
                n, kind = struct.unpack_from("<I4s", data, at); part = data[at + 8:at + 8 + n]; at += 8 + n
                if kind == b"JSON": js = part
                elif kind == b"BIN\0" and binary is None: binary = part
            d = json.loads(js)
        else: d = json.loads(data.decode("utf-8-sig"))
        nodes, bufs = d.get("nodes") or [], []
        for b in d.get("buffers") or []:
            u = b.get("uri")
            if u is None: bufs.append(binary or b"")
            elif u.startswith("data:"): bufs.append(base64.b64decode(u.split(",", 1)[1]))
            else: raise MotionError("This .gltf keeps its movement in a second file (%s). Save it as one .glb file instead." % u[:60])

        def acc(i):
            a = d["accessors"][i]; n, typ = _GLN[a["type"]], np.dtype(_GL[a["componentType"]])
            if "bufferView" not in a: return np.zeros((a["count"], n))
            v = d["bufferViews"][a["bufferView"]]; at = v.get("byteOffset", 0) + a.get("byteOffset", 0); step = v.get("byteStride") or typ.itemsize * n
            raw = np.frombuffer(bufs[v["buffer"]], np.uint8)
            if at + step * (a["count"] - 1) + typ.itemsize * n > len(raw): raise ValueError("short")
            rows = np.lib.stride_tricks.as_strided(raw[at:], (a["count"], typ.itemsize * n), (step, 1)).copy()
            x = rows.view(typ).astype(float).reshape(a["count"], n)
            if a.get("normalized") and typ.kind in "iu": x = np.maximum(x / np.iinfo(typ).max, -1)
            return x
        if len(nodes) > 20 * MAX_BONES: raise MotionError("This file has far too many parts.")
        parents = [-1] * len(nodes)
        for i, n in enumerate(nodes):
            for c in n.get("children") or (): parents[c] = i
        order, seen = [], set()
        stack = [i for i, p in enumerate(parents) if p < 0][::-1]
        while stack:
            i = stack.pop()
            if i in seen: raise ValueError("circle")
            seen.add(i); order.append(i); stack.extend((nodes[i].get("children") or [])[::-1])
        no = {b: i for i, b in enumerate(order)}
        up = [no.get(parents[b], -1) for b in order]
        names = [str(nodes[b].get("name") or "node %d" % b) for b in order]
        T, Q, S = np.zeros((len(order), 3)), np.tile([0, 0, 0, 1.0], (len(order), 1)), np.ones((len(order), 3))
        for i, b in enumerate(order):
            n = nodes[b]
            if "matrix" in n:
                m = np.array(n["matrix"], float).reshape(4, 4); s = np.linalg.norm(m[:3, :3], axis=1)
                T[i], S[i], Q[i] = m[3, :3], s, quats_of((m[:3, :3] / np.maximum(s, 1e-12)[:, None])[None])[0]
            else: T[i], Q[i], S[i] = n.get("translation") or T[i], n.get("rotation") or Q[i], n.get("scale") or S[i]

        def worlds(t, q, s):
            r, p, size = mats_of(q), t.copy(), s.copy()
            for i, u in enumerate(up):
                if u < 0: continue
                p[:, i] = np.einsum("fi,fij->fj", t[:, i] * size[:, u], r[:, u]) + p[:, u]
                r[:, i] = r[:, i] @ r[:, u]; size[:, i] = s[:, i] * size[:, u]
            return r, p
        rest = worlds(T[None], Q[None], S[None]); out = []
        for a in d.get("animations") or []:
            ch = [(no[c["target"]["node"]], c["target"]["path"], a["samplers"][c["sampler"]]) for c in a.get("channels") or [] if c["target"].get("node") in no and c["target"]["path"] in ("translation", "rotation", "scale")]
            if not ch: continue
            inputs = {id(s): acc(s["input"])[:, 0] for _n, _p, s in ch}
            first = min(x[0] for x in inputs.values()); t = _times(max(x[-1] for x in inputs.values()) - first)
            v = {"translation": np.tile(T, (len(t), 1, 1)), "rotation": np.tile(Q, (len(t), 1, 1)), "scale": np.tile(S, (len(t), 1, 1))}
            for n, path, s in ch:
                x, y, mode = inputs[id(s)], acc(s["output"]), s.get("interpolation", "LINEAR")
                now = t + first; j = np.clip(np.searchsorted(x, now, "right") - 1, 0, len(x) - 1); k = np.minimum(j + 1, len(x) - 1)
                gap = x[k] - x[j]; w = np.clip((now - x[j]) / np.where(gap > 0, gap, 1), 0, 1)
                if mode == "CUBICSPLINE":
                    y = y.reshape(len(x), 3, -1); w1 = w[:, None]; g = gap[:, None]
                    z = (2 * w1**3 - 3 * w1**2 + 1) * y[j, 1] + (w1**3 - 2 * w1**2 + w1) * g * y[j, 2] + (3 * w1**2 - 2 * w1**3) * y[k, 1] + (w1**3 - w1**2) * g * y[k, 0]
                elif mode == "STEP": z = y[j]
                elif path == "rotation": z = slerp(y[j], y[k], w)
                else: z = y[j] + (y[k] - y[j]) * w[:, None]
                v[path][:, n] = z
            R, P = worlds(v["translation"], v["rotation"], v["scale"])
            out.append(Take(str(a.get("name") or ""), names, up, [(rest[0][0], rest[1][0]), (R[0], P[0])], R, P))
    except MotionError: raise
    except (KeyError, IndexError, TypeError, ValueError, struct.error, AttributeError): raise MotionError("The file is damaged, or is not a .glb/.gltf that follows the rules.") from None
    if not out: raise MotionError("There is no movement in this file, only a figure.")
    return out


# ------------------------------------------------------------------------------------------------- .fbx (binary)

TICKS = 46186158000.0                                   # an .fbx counts time in these, per second
ORDERS = ("XYZ", "XZY", "YZX", "YXZ", "ZXY", "ZYX")


def _fbx_nodes(d):
    ver = struct.unpack_from("<I", d, 23)[0]
    head = struct.Struct("<QQQB" if ver >= 7500 else "<IIIB")
    sizes = {b"Y": "<h", b"C": "<?", b"I": "<i", b"F": "<f", b"D": "<d", b"L": "<q"}

    def prop(p):
        k = d[p:p + 1]; p += 1
        if k in sizes: return struct.unpack_from(sizes[k], d, p)[0], p + struct.calcsize(sizes[k])
        if k in (b"S", b"R"): n = struct.unpack_from("<I", d, p)[0]; return d[p + 4:p + 4 + n], p + 4 + n
        if k in (b"f", b"d", b"l", b"i", b"b"):
            n, packed, size = struct.unpack_from("<III", d, p); p += 12; raw = d[p:p + size]
            if packed: raw = zlib.decompress(raw)
            return np.frombuffer(raw, {b"f": "<f4", b"d": "<f8", b"l": "<i8", b"i": "<i4", b"b": "u1"}[k], n), p + size
        raise ValueError("a kind of value that is not known")

    def node(p, deep):
        stop, n, _len, name = head.unpack_from(d, p); p += head.size
        if not stop: return None, p
        if deep > 12 or stop > len(d) or stop < p: raise ValueError("bad node")
        label = d[p:p + name].decode("ascii", "replace"); p += name; props, kids = [], []
        for _ in range(n): x, p = prop(p); props.append(x)
        while p < stop:
            k, p = node(p, deep + 1)
            if k is None: break
            kids.append(k)
        return (label, props, kids), stop
    p, out = 27, []
    while p + head.size < len(d):
        k, p = node(p, 0)
        if k is None: break
        out.append(k)
    return out


def read_fbx(data):
    if data[:18] != b"Kaydara FBX Binary":
        raise MotionError("This is an .fbx of the old text kind. Save it as a binary .fbx, a .glb or a .bvh instead.") if b"FBX" in data[:200] else MotionError("This is not an .fbx file.")
    try:
        top = {n[0]: n for n in _fbx_nodes(data)}
        kid = lambda n, name: [k for k in n[2] if k[0] == name]
        text = lambda b: (b if isinstance(b, bytes) else b"").split(b"\0\1")[0].decode("utf-8", "replace")

        def props(n):
            return {x[1][0].decode("ascii", "replace"): x[1][4:] for p in kid(n, "Properties70") for x in kid(p, "P") if x[1] and isinstance(x[1][0], bytes)}
        objects = {}
        for n in top["Objects"][2]:
            if n[1] and not isinstance(n[1][0], bytes): objects[int(n[1][0])] = n
        links = [(k[1][0], int(k[1][1]), int(k[1][2]), k[1][3] if len(k[1]) > 3 else b"") for k in top["Connections"][2] if k[0] == "C" and len(k[1]) > 2 and not isinstance(k[1][1], bytes)]
        models = {i: n for i, n in objects.items() if n[0] == "Model"}
        up = {}
        for kind, a, b, _p in links:
            if kind == b"OO" and a in models and b in models: up[a] = b
        order, left = [], set(models)
        while left:
            now = [i for i in models if i in left and up.get(i) not in left]
            if not now: raise ValueError("circle")
            order += now; left -= set(now)
        if not order or len(order) > 20 * MAX_BONES: raise MotionError("There is no figure in this .fbx.")
        no = {i: k for k, i in enumerate(order)}; parents = [no.get(up.get(i), -1) for i in order]
        names = [text(models[i][1][1]) for i in order]
        P = [props(models[i]) for i in order]
        vec = lambda p, name, usual: np.array([float(x) for x in p[name][:3]]) if name in p and len(p[name]) > 2 else np.full(3, float(usual))
        def one(v, o): return _axis(o[0], v[None, "XYZ".index(o[0])])[0] @ _axis(o[1], v[None, "XYZ".index(o[1])])[0] @ _axis(o[2], v[None, "XYZ".index(o[2])])[0]
        rule = []
        for p in P:
            o = int(p["RotationOrder"][0]) if p.get("RotationOrder") else 0
            on = "RotationActive" not in p or bool(p["RotationActive"][0])
            rule.append({"order": ORDERS[o] if 0 <= o < 6 and on else "XYZ", "pre": one(vec(p, "PreRotation", 0), "XYZ") if on else np.eye(3), "post": one(vec(p, "PostRotation", 0), "XYZ").T if on else np.eye(3),
                         "rp": vec(p, "RotationPivot", 0), "ro": vec(p, "RotationOffset", 0), "sp": vec(p, "ScalingPivot", 0), "so": vec(p, "ScalingOffset", 0),
                         "t": vec(p, "Lcl Translation", 0), "r": vec(p, "Lcl Rotation", 0), "s": vec(p, "Lcl Scaling", 1)})

        def worlds(t, r, s):
            f, n = t.shape[:2]; R, W, Z = np.zeros((f, n, 3, 3)), np.zeros((f, n, 3)), np.ones((f, n, 3))
            for i, u in enumerate(parents):
                k = rule[i]; m = k["post"] @ (_axis(k["order"][0], r[:, i, "XYZ".index(k["order"][0])]) @ _axis(k["order"][1], r[:, i, "XYZ".index(k["order"][1])]) @ _axis(k["order"][2], r[:, i, "XYZ".index(k["order"][2])])) @ k["pre"]
                p = np.einsum("fi,fij->fj", (k["so"] + k["sp"] - k["sp"] * s[:, i]) - k["rp"], m) + k["rp"] + k["ro"] + t[:, i]
                if u < 0: R[:, i], W[:, i], Z[:, i] = m, p, s[:, i]
                else: R[:, i], W[:, i], Z[:, i] = m @ R[:, u], np.einsum("fi,fij->fj", p * Z[:, u], R[:, u]) + W[:, u], s[:, i] * Z[:, u]
            return R, W
        T0, R0, S0 = (np.array([k[x] for k in rule]) for x in "trs")
        rests = []
        for n in objects.values():                                                   # the pose the skin was bound in
            if n[0] == "Pose" and len(n[1]) > 2 and n[1][2] == b"BindPose":
                m = {int(kid(k, "Node")[0][1][0]): np.array(kid(k, "Matrix")[0][1][0], float).reshape(4, 4) for k in kid(n, "PoseNode") if kid(k, "Matrix")}
                w = worlds(T0[None], R0[None], S0[None]); Rb, Pb = w[0][0].copy(), w[1][0].copy(); got = 0
                for i, b in enumerate(order):
                    if b in m:
                        z = np.linalg.norm(m[b][:3, :3], axis=1); Rb[i], Pb[i] = m[b][:3, :3] / np.maximum(z, 1e-12)[:, None], m[b][3, :3]; got += 1
                if got > 10: rests.append((Rb, Pb))
        for r in ([R0 * 0] if any(np.abs(k["pre"] - np.eye(3)).max() > .01 for k in rule) else []) + [R0]:
            w = worlds(T0[None], r[None], S0[None]); rests.append((w[0][0], w[1][0]))
        # the animations: stack > layer > curve node > curve
        into = {}
        for kind, a, b, p in links: into.setdefault(b, []).append((a, p))
        out = []
        for sid, n in objects.items():
            if n[0] != "AnimationStack": continue
            curves, lo, hi = [], np.inf, -np.inf
            for lid, _p in into.get(sid, ()):
                for cid, _q in into.get(lid, ()):
                    if objects.get(cid, ("",))[0] != "AnimationCurveNode": continue
                    to = [(no[b], p.decode("ascii", "replace")) for kind, a, b, p in links if a == cid and b in no and p]
                    usual = props(objects[cid])
                    for b, what in to:
                        if what not in ("Lcl Translation", "Lcl Rotation", "Lcl Scaling"): continue
                        for ax in "XYZ":
                            if "d|" + ax in usual and usual["d|" + ax]: curves.append((b, what, "XYZ".index(ax), None, float(usual["d|" + ax][0])))
                        for vid, q in into.get(cid, ()):
                            c = objects.get(vid)
                            if c is None or c[0] != "AnimationCurve" or q[-1:] not in (b"X", b"Y", b"Z"): continue
                            kt, kv = np.array(kid(c, "KeyTime")[0][1][0], float) / TICKS, np.array(kid(c, "KeyValueFloat")[0][1][0], float)
                            if len(kt) and len(kt) == len(kv): curves.append((b, what, "XYZ".index(q[-1:].decode()), kt, kv)); lo, hi = min(lo, kt[0]), max(hi, kt[-1])
            if not hi > lo: continue
            t = _times(hi - lo); v = {"Lcl Translation": np.tile(T0, (len(t), 1, 1)), "Lcl Rotation": np.tile(R0, (len(t), 1, 1)), "Lcl Scaling": np.tile(S0, (len(t), 1, 1))}
            for b, what, ax, kt, kv in curves: v[what][:, b, ax] = kv if kt is None else np.interp(t + lo, kt, kv)
            R, W = worlds(v["Lcl Translation"], v["Lcl Rotation"], v["Lcl Scaling"])
            out.append(Take(text(n[1][1]), names, parents, rests + [(R[0], W[0])], R, W))
    except MotionError: raise
    except (KeyError, IndexError, TypeError, ValueError, struct.error, zlib.error, AttributeError): raise MotionError("The .fbx file is damaged or laid out in a way that is not known.") from None
    if not out: raise MotionError("There is no movement in this file, only a figure. When you download it, choose the animation too.")
    return out


def read(data, name):
    """The animations in a file, by what is in it."""
    if data[:18] == b"Kaydara FBX Binary" or name.lower().endswith(".fbx"): return read_fbx(data)
    if data[:4] == b"glTF" or name.lower().endswith((".gltf", ".glb")): return read_gltf(data)
    if name.lower().endswith(".bvh") or b"HIERARCHY" in data[:400]: return read_bvh(data)
    raise MotionError("Use a .fbx, .glb, .gltf, .bvh or .paa file.")
