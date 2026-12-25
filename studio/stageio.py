"""Reads what the 3D stage of the Cutscenes tab needs out of the game's files: skeletons (.pab), a character's own
proportions (.pabc), bodies and clothes (.pac) and animations (.paa). Only reading; the formats were worked out on the
game's own files (CONTRACT.md 6z). Nothing here knows the web page or the archives.

Axes of the game: x = a person's left, y = up, a person looks along -z; left-handed; metres; quaternions x y z w.
Matrices here are 4x4 for ROW vectors (the place is the 4th row), as in the game's files.
"""
import struct

import numpy as np

FPS = 30.0                      # frames of an animation per second
MAX_BONES, MAX_FRAMES = 2048, 65535


class StageError(ValueError):
    """A file that is not laid out as expected."""


def unpack_par(d, size):
    """A body file whose parts are packed one by one (kind 1 in the archives), made plain."""
    if d[:4] != b"PAR " or len(d) < 0x50 or len(d) == size: return d
    import lz4.block
    out, o, slots = bytearray(d[:0x50]), 0x50, []
    for s in range(8):
        c, n = struct.unpack_from("<II", d, 0x10 + 8 * s)
        if n: slots.append((c, n))
    for c, n in slots:
        out += lz4.block.decompress(d[o:o + c], uncompressed_size=n) if c else d[o:o + n]
        o += c or n
    if len(out) != size: raise StageError("a packed body file does not have its size")
    for s in range(8): struct.pack_into("<I", out, 0x10 + 8 * s, 0)
    return bytes(out)


# ------------------------------------------------------------------------------------------------- the skeleton

class Skeleton:
    """names, hashes (24 bits, what every other file calls a bone by), parents (-1 = none), world (n,4,4) at rest."""

    def __init__(self, names, hashes, parents, world):
        self.names, self.hashes, self.parents, self.world = names, hashes, parents, world
        self.index = {h: i for i, h in enumerate(hashes)}
        self.by_name = {n: i for i, n in enumerate(names)}

    def locals(self, world=None):
        w = self.world if world is None else world
        out = w.copy()
        for i, p in enumerate(self.parents):
            if p >= 0: out[i] = w[i] @ np.linalg.inv(w[p])
        return out

    def varied(self, own):
        """The rest pose of a character with proportions of their own ({hash: 4x4}); other bones follow their parent."""
        if not own: return self.world.copy()
        loc, out = self.locals(), self.world.copy()
        for i, p in enumerate(self.parents):
            h = self.hashes[i]
            out[i] = own[h] if h in own else loc[i] if p < 0 else loc[i] @ out[p]
        return out


def read_pab(d):
    if d[:4] != b"PAR " or len(d) < 0x18: raise StageError("not a skeleton file")
    n = struct.unpack_from("<H", d, 0x14)[0]
    if not 0 < n <= MAX_BONES: raise StageError("not a skeleton file")
    o, names, hashes, parents, world = 0x17, [], [], [], []
    try:
        for i in range(n):
            hashes.append(struct.unpack_from("<I", d, o)[0] & 0xFFFFFF)
            k = d[o + 3]; names.append(d[o + 4:o + 4 + k].decode("ascii", "replace")); o += 4 + k
            p = struct.unpack_from("<i", d, o)[0]
            if not -1 <= p < i: raise StageError("a bone of the skeleton hangs on one that comes later")
            parents.append(p); world.append(struct.unpack_from("<16f", d, o + 4)); o += 301
    except (struct.error, IndexError):
        raise StageError("the skeleton file ends too early") from None
    w = np.array(world, dtype=float).reshape(-1, 4, 4)
    if not np.isfinite(w).all(): raise StageError("a bone of the skeleton has no place")
    return Skeleton(names, hashes, parents, w)


def read_pabc(d):
    """{bone hash: its 4x4 at rest} of a character's own proportions."""
    if d[:4] != b"PAR ": raise StageError("not a proportions file")
    n = struct.unpack_from("<I", d, 0x10)[0]
    if n > MAX_BONES or 0x14 + 196 * n > len(d): raise StageError("not a proportions file")
    return {struct.unpack_from("<I", d, 0x14 + 196 * i)[0] >> 8:
            np.array(struct.unpack_from("<16f", d, 0x18 + 196 * i), dtype=float).reshape(4, 4) for i in range(n)}


# ------------------------------------------------------------------------------------------------- animations

class Clip:
    """seconds, frames; tracks {bone hash: {"S"|"R"|"T": (frames, values)}} = changes from the rest pose in the bone's own
    axes; root {"R","T"}: how the whole person travels (place and turn on the ground, from the animation's own start)."""

    def __init__(self):
        self.seconds, self.frames, self.tracks, self.wide, self.starts, self.skeleton, self.whole = 0.0, 0, {}, {}, [], "", False


def _keys(d, p, width, last, wide=False):
    n = struct.unpack_from("<H", d, p)[0]; p += 2
    if not n: return None, p
    rec = np.dtype([("f", "<u2"), ("_", "<u2"), ("v", "<f4", (width,))] if wide else [("f", "<u2"), ("v", "<f2", (width,))])
    if p + n * rec.itemsize > len(d): raise StageError("the animation ends too early")
    a = np.frombuffer(d, rec, n, p)
    f, v = a["f"].astype(int), a["v"].astype(float)
    if (np.diff(f) <= 0).any() or f[-1] > last or not np.isfinite(v).all(): raise StageError("bad keys in the animation")
    if width == 4 and (np.abs(np.linalg.norm(v, axis=1) - 1) > .05).any(): raise StageError("bad turns in the animation")
    return (f, v), p + n * rec.itemsize


def _track(d, p, last, wide=False):
    h = struct.unpack_from("<I", d, p)[0] >> 8; p += 4; t = {}
    for ch, w in (("S", 3), ("R", 4), ("T", 3)):
        k, p = _keys(d, p, w, last, wide and ch == "T")
        if k: t[ch] = k
    return h, t, p


def _read_tracks(d, p, seconds, count, extra, known):
    c = Clip(); c.seconds = seconds; last = int(round(seconds * FPS)) + 2; strange = 0
    for _ in range(count):
        h, t, p = _track(d, p, last)
        if known is not None and h not in known:
            strange += 1
            if strange > max(3, count // 4): raise StageError("the animation is for another skeleton")
        c.tracks[h] = t
    try:                                                                     # the travelling: the last of the wide tracks
        for _ in range(extra):
            h, t, p = _track(d, p, last, True)
            c.wide[h] = t
        c.whole = p == len(d)
    except (StageError, struct.error): pass
    c.frames = max([int(round(seconds * FPS))] + [int(k[0][-1]) for t in c.tracks.values() for k in t.values()]) + 1
    return c


def _start(d):
    """(seconds, tracks, travelling tracks, starts, skeleton, place of the first track); which pieces a file starts with is in
    its flags. None for a kind that is not known (the ones for far away, and a few rare ones)."""
    f = struct.unpack_from("<I", d, 0x10)[0]
    if f & 0x3FFFF800 or f & 0x10: return None
    p, starts, path = 0x14, [], b""
    if f & 0x400: p += 4
    if f >> 30: p += 2 + struct.unpack_from("<H", d, p)[0]                    # words about it, in Korean
    if f & 1: starts = [struct.unpack_from("<10f", d, p), struct.unpack_from("<10f", d, p + 40)]; p += 80
    if f & 2: p += 4
    if f & 0x40: path = d[p + 1:p + 1 + d[p]]; p += 1 + d[p]
    sec, = struct.unpack_from("<f", d, p); p += 4
    if f & 0x100: p += 4
    if f & 0x40 and f & 0x100: p += 2
    count, extra = struct.unpack_from("<HH", d, p); p += 4
    if f & 0x100: p += 2
    size, = struct.unpack_from("<I", d, p)
    if not 0 < sec < 1200 or not 0 < count <= MAX_BONES or extra > 8 or size > len(d): return None
    return sec, count, extra, starts, path.decode("ascii", "replace"), p + 4


def read_paa(d, known=None):
    """An animation. `known`: the bone hashes of the skeleton it is meant for."""
    if d[:4] != b"PAR " or len(d) < 0x40: raise StageError("not an animation file")
    known = set(known) if known is not None else None
    try:
        h = _start(d)
        if h:
            c = _read_tracks(d, h[5], h[0], h[1], h[2], known); c.starts, c.skeleton = h[3], h[4]
            return c
    except (StageError, struct.error, IndexError): pass
    for at in range(0x14, min(len(d) - 12, 0x400)):                          # any other start: found by what must follow
        sec, count, extra, size = struct.unpack_from("<fHHI", d, at)
        if not 0 < sec < 1200 or not 4 <= count <= MAX_BONES or size > len(d): continue
        try: return _read_tracks(d, at + 12, sec, count, min(extra, 4), known)
        except (StageError, struct.error): continue
    raise StageError("the animation is laid out in a way that is not known, or is for another skeleton")


# ------------------------------------------------------------------------------------------------- bodies and clothes

class Part:
    """name, material; P (n,3), N (n,3), UV (n,2), F (m,3); BI/BW (n,6): bone numbers of the skeleton and their share."""


_LODS = ((b"\x04\x00\x01\x02\x03", 4, 48), (b"\x03\x00\x01\x01\x02", 3, 46), (b"\x03\x00\x01\x02", 3, 46), (b"\x02\x00\x01", 2, 44))


def _described(r):
    """The pieces of a body as its first part describes them: where, name, material, box, vertices and corners per detail."""
    out = {}
    for pat, lods, ic in _LODS:
        i = r.find(pat)
        while i >= 0:
            s = i - 35
            clash = i and (r[i - 1] == 4 if lods == 3 and len(pat) == 4 else r[i - 1] in (3, 4) if lods == 2 else False)
            if s >= 0 and s not in out and not clash and r[s] == 1 and s + ic + 4 * lods <= len(r):
                box = struct.unpack_from("<6f", r, s + 11)
                vc = struct.unpack_from("<%dH" % lods, r, s + 40); fc = struct.unpack_from("<%dI" % lods, r, s + ic)
                if any(vc) and max(fc) < 20000000 and all(abs(x) < 1e4 for x in box):
                    names, c = [], s
                    for _ in range(2):
                        k = next((k for k in range(1, min(200, c)) if r[c - 1 - k] == k and
                                  all(32 <= x < 127 for x in r[c - k:c])), 0)
                        names.append(r[c - k:c].decode("ascii", "replace") if k else ""); c -= k + 1 if k else 0
                    out[s] = dict(name=names[1], material=names[0], box=box, vc=vc, ic=fc, end=s + ic + 4 * lods)
            i = r.find(pat, i + 1)
    return [out[s] for s in sorted(out)]


def _palette(d, hashes):
    """The bones a body's numbers stand for: the longest run of bone hashes in the file."""
    a = np.frombuffer(d, np.uint8).astype(np.uint32)
    if len(a) < 8: return []
    w = a[:-3] | a[1:-2] << 8 | a[2:-1] << 16
    ok = np.isin(w, np.array(sorted(hashes), np.uint32))
    best, at = 0, 0
    for ph in range(4):
        x = np.concatenate(([0], ok[ph::4].astype(np.int8), [0])); e = np.diff(x)
        a0, a1 = np.flatnonzero(e == 1), np.flatnonzero(e == -1)
        if len(a0):
            k = int((a1 - a0).argmax())
            if a1[k] - a0[k] > best: best, at = int(a1[k] - a0[k]), int(a0[k]) * 4 + ph
    return [int(x) for x in w[at:at + 4 * best:4]] if best >= 1 else []


def _after(r, desc):
    """What follows the descriptions of the pieces (desc) in the first part of a body file: (the bones its numbers stand for, the spaces in
    which it hides what is under it). Between them: the net a piece of cloth is moved by, boxes, simple shapes the game bumps with."""
    n = struct.unpack_from("<H", r, 5 + 8 * r[4])[0]                          # how many pieces there really are
    if not 0 < n <= len(desc): raise StageError("a body file laid out in a way that is not known")
    o = desc[n - 1]["end"]

    def many(size, o): return o + 2 + size * struct.unpack_from("<H", r, o)[0]

    def groups(o, tag=0):
        n = struct.unpack_from("<H", r, o)[0]; o += 2
        for _ in range(n): o = many(2, o) + tag
        return o
    flags = struct.unpack_from("<I", r)[0]; net = flags >> 8 & 15
    if net not in (0, 3, 7) or flags & 0x60: raise StageError("a body file laid out in a way that is not known")
    if net:
        n = struct.unpack_from("<H", r, o)[0]; o += 2 + 18 * n
        o = many(2, o) + (n + 31) // 32 * 4
        o = many(2, groups(many(4, many(2, many(10, groups(o, net == 7)))))) + 24
    if flags & 0x2000: o = many(24, many(16, o + 24))
    n = struct.unpack_from("<H", r, o)[0]; bones = struct.unpack_from("<%dI" % n, r, o + 2); o += 2 + 4 * n + (48 if flags & 4 else 24)
    n = struct.unpack_from("<H", r, o)[0]; o += 2
    for _ in range(n):
        shape = r[o + 69]; o += 70
        o = many(2, many(12, o)) if shape == 2 else o + 4 * {0: 3, 1: 2, 4: 1, 5: 2}[shape]
        o += 4
    spaces, n = [], r[o]; o += 1
    for _ in range(n):
        k = r[o]; a = np.frombuffer(r, "<f4", 4 * k, o + 1).reshape(k, 4).astype(float); o += 1 + 16 * k
        if k and not (np.isfinite(a).all() and np.abs(np.linalg.norm(a[:, 1:], axis=1) - 1).max() < .02): raise StageError("a body file laid out in a way that is not known")
        spaces.append(a[:, [1, 2, 3, 0]])
    return bones, spaces


def cut_volumes(d):
    """The spaces in which a garment hides the garments and the skin under it: [planes (n, 4)]; a point p is inside when x*p.x + y*p.y +
    z*p.z + w < 0 for all of its planes (none: everything is inside). [] when there are none or they cannot be found."""
    try:
        if d[:6] != b"PAR \3\t": return []
        c, n = struct.unpack_from("<II", d, 0x10); r = d[0x50:0x50 + (c or n)]
        return _after(r, _described(r))[1]
    except (struct.error, IndexError, KeyError, ValueError, StageError): return []


def read_pac(d, skeleton, want=9000):
    """The pieces of a body or a piece of clothing at the most detail that needs at most `want` corners of triangles / 3
    (or the least there is)."""
    if d[:4] != b"PAR " or len(d) < 0x50: raise StageError("not a body file")
    sec, o = {}, 0x50
    for i in range(8):
        c, n = struct.unpack_from("<II", d, 0x10 + 8 * i)
        if n: sec[i] = (o, n); o += c or n
    if 0 not in sec or o > len(d): raise StageError("not a body file")
    r = d[sec[0][0]:sum(sec[0])]
    desc = _described(r)
    if not desc: raise StageError("the body file describes no pieces")
    try: pal = [x >> 8 for x in _after(r, desc)[0]]
    except (struct.error, IndexError, KeyError, ValueError): pal = _palette(d, skeleton.hashes)
    look = np.array([skeleton.index.get(h, -1) for h in pal] or [-1], int)
    there = [4 - i for i in (4, 3, 2, 1) if i in sec]                         # section 4 = the finest detail
    if not there: raise StageError("the body file has no shape")
    count = lambda l: sum(x["ic"][l] if l < len(x["ic"]) else 0 for x in desc) // 3
    fit = [l for l in there if 0 < count(l) <= want]
    err = None
    for lod in (fit[:1] or [l for l in there if count(l)][-1:]) + there:
        try: return _shape(d, sec[4 - lod], desc, lod, look), lod
        except StageError as e: err = e
    raise err


def _shape(d, sec, desc, lod, look):
    off, size = sec
    vc = [x["vc"][lod] if lod < len(x["vc"]) else 0 for x in desc]
    ic = [x["ic"][lod] if lod < len(x["ic"]) else 0 for x in desc]
    ni, nv = sum(ic), sum(vc)
    if not ni or not nv: raise StageError("nothing at this detail")
    g = d[off:off + size]
    # corners of the triangles come last; the vertices (40 bytes each) before them, sometimes with some of a coarser shape
    best = None
    for start in range(0, max(0, size - nv * 40 - ni * 2) + 1, 40):
        for at in {size - ni * 2, start + nv * 40}:
            if at < start + nv * 40 or at + ni * 2 > size: continue
            idx = np.frombuffer(g, "<u2", ni, at).astype(int); q, a, ok, far = 0, start, True, 0.0
            for x, v, k in zip(desc, vc, ic):
                part = idx[q:q + k]; q += k
                if k:
                    if v == 0 or part.max() >= v: ok = False; break
                    raw = np.frombuffer(g, np.dtype([("p", "<u2", (3,)), ("_", "V34")]), v, a)["p"].astype(float) / 32767 * np.array(x["box"][3:])
                    t = part[:k // 3 * 3].reshape(-1, 3)[:: max(1, k // 3 // 400)]
                    far += float(np.linalg.norm(raw[t] - raw[np.roll(t, 1, 1)], axis=2).max(1).sum()) / max(1, len(t))
                a += v * 40
            if ok and (best is None or far < best[0]): best = (far, start, at)
        if best and start > best[1] + 400 * 40: break
    if not best: raise StageError("the shape could not be found in the body file")
    _far, a, at = best
    out, q = [], at
    rec = np.dtype([("p", "<u2", (4,)), ("uv", "<f2", (4,)), ("n", "<u4"), ("b", "<u4", (2,)), ("w", "u1", (8,)), ("c", "u1", (4,))])
    for x, v, k in zip(desc, vc, ic):
        if k >= 3 and v:
            t = np.frombuffer(g, rec, v, a); p = Part(); p.name, p.material = x["name"], x["material"]
            p.P = np.array(x["box"][:3]) + t["p"][:, :3].astype(float) / 32767 * np.array(x["box"][3:])
            nx, ny = (t["n"] >> 10 & 1023) / 511.5 - 1, (t["n"] >> 20 & 1023) / 511.5 - 1
            nz = np.sqrt(np.maximum(0, 1 - nx * nx - ny * ny)) * np.where(t["n"] >> 30 & 1, -1, 1)
            p.N = np.stack([nx, ny, nz], 1); p.UV = np.nan_to_num(t["uv"][:, :2].astype(float))
            p.F = np.frombuffer(g, "<u2", k // 3 * 3, q).reshape(-1, 3).astype(int)
            b = np.stack([t["b"][:, i // 3] >> 10 * (i % 3) & 1023 for i in range(6)], 1).astype(int)
            w = t["w"][:, :6].astype(float); w[(t["c"][:, 3] & 63) != 63, 4:] = 0
            bi = np.where(b < len(look), look[np.minimum(b, len(look) - 1)], -1); w[bi < 0] = 0
            s = w.sum(1, keepdims=True); p.BW = np.where(s > 0, w / np.maximum(s, 1e-9), 0); p.BI = np.where(bi < 0, 0, bi)
            out.append(p)
        a += v * 40; q += k * 2
    return out
