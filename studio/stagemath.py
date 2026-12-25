"""Turns and places for the 3D stage (CONTRACT.md 6z). Matrices are for row vectors, as in the game's files: a point goes p @ M."""
import math

import numpy as np


def quat_of(m):
    """x y z w of a 3x3 for row vectors."""
    m = m.T
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1) * 2; q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4]
    else:
        i = int(np.argmax(np.diag(m))); j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(max(1e-12, 1 + m[i, i] - m[j, j] - m[k, k])) * 2; q = [0, 0, 0, 0]
        q[i] = s / 4; q[j] = (m[j, i] + m[i, j]) / s; q[k] = (m[k, i] + m[i, k]) / s; q[3] = (m[k, j] - m[j, k]) / s
    q = np.array(q, float); return q / np.linalg.norm(q)


def mat_of(q):
    """3x3 for row vectors of a turn x y z w."""
    x, y, z, w = np.array(q, float) / max(1e-9, np.linalg.norm(q))
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)], [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
                     [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]])


def parts_of(m):
    """(place, turn, size) of a 4x4 for row vectors."""
    s = np.linalg.norm(m[:3, :3], axis=1)
    r = m[:3, :3] / np.maximum(s, 1e-9)[:, None]
    if np.linalg.det(r) < 0: r[0] *= -1; s[0] *= -1
    return m[3, :3], quat_of(r), s


def euler_of(m):
    """[x, y, z] in degrees of a 3x3 (row vectors) as the game's place tracks count it: first about z, then x, then y."""
    m = m.T
    x = math.asin(max(-1.0, min(1.0, -m[1, 2])))
    if abs(m[1, 2]) < .99999: y, z = math.atan2(m[0, 2], m[2, 2]), math.atan2(m[1, 0], m[1, 1])
    else: y, z = math.atan2(-m[2, 0], m[0, 0]), 0.0
    return [math.degrees(v) for v in (x, y, z)]


# ---- many at once: turns x y z w (..., 4) and matrices for row vectors (..., 3, 3)

def quats_of(m):
    m = np.asarray(m, float)
    xx, yy, zz = m[..., 0, 0], m[..., 1, 1], m[..., 2, 2]
    c = np.stack([np.maximum(0, 1 + xx - yy - zz), np.maximum(0, 1 - xx + yy - zz), np.maximum(0, 1 - xx - yy + zz), np.maximum(0, 1 + xx + yy + zz)], -1)
    a, b, d = m[..., 1, 2] - m[..., 2, 1], m[..., 2, 0] - m[..., 0, 2], m[..., 0, 1] - m[..., 1, 0]
    e, f, g = m[..., 0, 1] + m[..., 1, 0], m[..., 0, 2] + m[..., 2, 0], m[..., 1, 2] + m[..., 2, 1]
    rows = np.stack([np.stack([c[..., 0], e, f, a], -1), np.stack([e, c[..., 1], g, b], -1), np.stack([f, g, c[..., 2], d], -1), np.stack([a, b, d, c[..., 3]], -1)], -2)
    i = np.argmax(c, -1)
    q = np.take_along_axis(rows, i[..., None, None], -2)[..., 0, :]
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def mats_of(q):
    q = np.asarray(q, float); q = q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)], -1), np.stack([2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)], -1),
                     np.stack([2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def slerp(a, b, x):
    """From a to b; x has the shape of a without its last axis (or one that fits)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = (a * b).sum(-1); b = np.where(d[..., None] < 0, -b, b); d = np.clip(np.abs(d), 0, 1); x = np.broadcast_to(np.asarray(x, float), d.shape)
    o = np.arccos(d); s = np.sin(o); near = s < 1e-4
    s = np.where(near, 1, s)
    u, v = np.where(near, 1 - x, np.sin((1 - x) * o) / s), np.where(near, x, np.sin(x * o) / s)
    q = a * u[..., None] + b * v[..., None]
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def steady(q):
    """The same turns along the first axis without jumps between a turn and its double."""
    q = np.array(q, float)
    flip = np.cumprod(np.where((q[1:] * q[:-1]).sum(-1) < 0, -1.0, 1.0), 0)
    q[1:] *= flip[..., None]
    return q
