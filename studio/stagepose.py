"""Where somebody is while an animation plays (CONTRACT.md 6z): what the ground under them does and where their hips are. The
changes to a cutscene (cutedit.py) need it to put another animation where the person stands, and to let a movement go on after it
was cut into pieces.

An animation tells two things besides the pose: the track of the bone B_MoveControl_01 is the ground the person has covered since
the animation's own beginning, and the hips (Bip01) are counted from that beginning too. In a scene the person's place is where that
beginning lies; with the switch "_useRelativeMoveControlBoneTransform" it is where the ground is when the clip starts.

Matrices are 4x4 for row vectors, as in stageio.py: a point goes p @ M; "first A, then B" is A @ B.
"""
import math

import numpy as np

import stageio
from stagemath import euler_of, mat_of
from stageio import StageError

MOVE, HIPS = "B_MoveControl_01", "Bip01"


def matrix(p, q=None, s=1.0):
    m = np.eye(4)
    if q is not None: m[:3, :3] = mat_of(q)
    m[:3, :3] *= s; m[3, :3] = p
    return m


def placed(p, r):
    """The matrix of a place and a turn in degrees, as the game's place tracks have them."""
    m = np.eye(4); m[:3, :3] = euler(r); m[3, :3] = p
    return m


def euler(r):
    """3x3 for row vectors: first about z, then x, then y (degrees)."""
    (cx, sx), (cy, sy), (cz, sz) = ((math.cos(math.radians(a)), math.sin(math.radians(a))) for a in r)
    x = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]); y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]); z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return (y @ x @ z).T


def back(m):
    """(place, turn in degrees) of a matrix without a size of its own."""
    s = np.linalg.norm(m[0, :3]) or 1.0
    return [float(v) for v in m[3, :3]], euler_of(m[:3, :3] / s)


def yaw(m):
    """The matrix of only the turn on the ground, and only the place on it."""
    p, r = back(m)
    return placed(p, (0, r[1], 0))


def _value(track, ch, frame):
    k = track.get(ch) if track else None
    if k is None: return None
    f, v = k
    j = int(np.searchsorted(f, frame, "right"))
    if j == 0: return v[0]
    if j == len(f): return v[-1]
    x = (frame - f[j - 1]) / (f[j] - f[j - 1]); a, b = v[j - 1], v[j]
    if ch == "R" and np.dot(a, b) < 0: b = -b
    return a + (b - a) * x


class Poses:
    """files: a stagefiles.GameFiles; own: the user's animations (stageown.Own), or None."""

    def __init__(self, files, own=None):
        self.files, self.own = files, own
        self.load = own.clip if own else files.clip                 # path -> the Clip of an animation

    def path(self, file, key):
        """What an animation is called in the game's folders, for this character's body."""
        return self.own.path(file, key) if self.own else file

    @staticmethod
    def frame(clip, second, loop=False):
        """(frame, how often it went round)."""
        whole, x = clip.seconds * stageio.FPS, max(0.0, second) * stageio.FPS
        if loop and whole > 1 and x > whole: return x % whole, int(x // whole)
        return min(x, whole), 0

    def skeleton(self, key):
        """(skeleton, its rest pose with this person's proportions, bone by bone)."""
        def make():
            who = self.files.person(key)
            sk = self.files.skeleton(who["skeleton"])
            return sk, sk.locals(sk.varied(stageio.read_pabc(self.files.load(who["own"])) if who["own"] else {}))
        return self.files.kept(("rest", key), make, 200)

    def travel(self, path, second, key, loop=False):
        """The ground covered since the animation's beginning, before the person's size."""
        clip, (sk, _rest) = self.load(path), self.skeleton(key)
        t = clip.wide.get(sk.hashes[sk.by_name[MOVE]]) if MOVE in sk.by_name else None
        if not t: return np.eye(4)

        def at(f):
            p, q = _value(t, "T", f), _value(t, "R", f)
            return matrix(p if p is not None else (0, 0, 0), q)
        f, times = self.frame(clip, second, loop)
        m = at(f)
        if times:
            whole = at(clip.seconds * stageio.FPS)
            for _ in range(min(times, 200)): m = m @ whole
        return m

    def travels(self, path, key):
        """Does the ground move at all in this animation? (More than a centimetre, or a degree.)"""
        clip, (sk, _rest) = self.load(path), self.skeleton(key)
        t = clip.wide.get(sk.hashes[sk.by_name[MOVE]]) if MOVE in sk.by_name else None
        return bool(t) and (("T" in t and np.abs(t["T"][1]).max() > .01) or ("R" in t and np.abs(t["R"][1][:, :3]).max() > .009))

    def hips(self, path, second, key, loop=False):
        """The hips, counted from the animation's beginning, before the person's size; without how often it went round."""
        clip, (sk, rest) = self.load(path), self.skeleton(key)
        i = sk.by_name.get(HIPS)
        if i is None: return np.eye(4)
        f, _times = self.frame(clip, second, loop)
        m, own = np.eye(4), True
        while i >= 0:
            t = clip.wide.get(sk.hashes[i], {}) if own else {}
            t = dict(clip.tracks.get(sk.hashes[i], {}), **t); own = False
            d = np.eye(4)
            q, p, s = _value(t, "R", f), _value(t, "T", f), _value(t, "S", f)
            if q is not None: d[:3, :3] = mat_of(q)
            if s is not None: d[:3, :3] *= np.asarray(s)[:, None]
            if p is not None: d[3, :3] = p
            m = m @ d @ rest[i]; i = sk.parents[i]
        return m
