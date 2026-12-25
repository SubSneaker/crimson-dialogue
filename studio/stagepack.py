"""How the numbers and pictures of the 3D stage get to the web page (CONTRACT.md 6z), and the second program that makes the big ones.

A pack (binary): "CDST", length of the description (u32), the description (JSON), then its lists of numbers, each starting at a
multiple of 4 after the description: {"lists": {name: [kind, start, count]}}, kinds f4 u4 u2 i2 u1 i1. A list can be a picture (a
whole JPEG or PNG file as u1); "looks" then says which triangles wear it:

    "looks": [{"from": first corner, "count": corners, "map": list, "normal": list, "alpha": list, "colour": [r, g, b]}]
        colour: 0..1, screen colours, when there is no map; alpha: how much is there (hair, fringes); normal: bumps

Making a body takes seconds of hard work. Inside the Studio everything else (saving, for one) would have to wait for it, so it is
done by a program of its own, `python stagepack.py person <number> <game> <cache>`, which writes the pack to its output.
"""
import io
import json
import os
import struct
import subprocess
import sys
import threading

import numpy as np

import stagefiles
from stageio import StageError

KINDS = {"f": "f4", "u4": "u4", "u2": "u2", "i2": "i2", "u1": "u1", "i1": "i1"}
FAILED = 3                                                                     # the program's answer when the game has no such thing
AT_ONCE = threading.Semaphore(min(4, max(2, (os.cpu_count() or 4) // 4)))


def pack(about, **lists):
    at, spec, out = 0, {}, []
    for name, (kind, a) in lists.items():
        b = np.ascontiguousarray(a, "<" + KINDS[kind]).tobytes()
        spec[name] = [KINDS[kind], at, int(np.size(a))]
        out.append(b + b"\0" * (-len(b) % 4)); at += len(out[-1])
    head = json.dumps(dict(about, lists=spec), separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return b"CDST" + struct.pack("<I", len(head)) + head + b"".join(out)


def light(c): return np.round(stagefiles.to_light(c) * 65535)                  # the page wants amounts of light


def as_file(a, normal=False):
    """A picture (h x w x 3 colours, or h x w how much is there; u1) as a small file."""
    from PIL import Image
    f = io.BytesIO()
    if a.ndim == 2: Image.fromarray(a, "L").save(f, "PNG", compress_level=6)
    else: Image.fromarray(a, "RGB").save(f, "JPEG", quality=82 if normal else 88, subsampling=0 if normal else 2)
    return np.frombuffer(f.getvalue(), "u1")


def elsewhere(what, key, game, cache):
    """A pack made by a second program that leaves the computer to everything else; None when that program cannot run."""
    low = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    with AT_ONCE:
        try: r = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), what, str(key), str(game), str(cache)],
                                stdin=subprocess.DEVNULL, capture_output=True, creationflags=low, env=env, timeout=600)
        except (OSError, subprocess.SubprocessError): return None
    if r.returncode == FAILED: raise StageError(r.stderr.decode("utf-8", "replace").strip() or "It could not be read.")
    return r.stdout if r.returncode == 0 and r.stdout[:4] == b"CDST" else None


def main(what, key, game, cache):
    import stagebody
    files = stagefiles.GameFiles(lambda: game, cache)
    try: b = stagebody.MAKE[what](files, key)
    except StageError as x: sys.stderr.buffer.write(str(x).encode()); return FAILED
    sys.stdout.buffer.write(b); sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__": sys.exit(main(*sys.argv[1:5]))
