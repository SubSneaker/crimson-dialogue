"""A copy of the game's saves before a cutscene is tried in the running game (CONTRACT.md 6za).

The game does not save during such a test, so nothing here should ever be needed. The saves are only read, never written or put
back; the copies are kept in <data>\\saves-before-tests\\<date-time>, the newest five."""
import os
import re
import shutil
import time

KEEP = 5
NAME = re.compile(r"^\d{8}-\d{6}$")
FOLDER = "saves-before-tests"


class SaveCopyError(Exception): pass


def saves_dir():
    """Where the game keeps its saves on this PC, or "" when that cannot be told."""
    own = os.environ.get("CDB_SAVES_DIR")                    # (the tests' stand-in)
    if own is not None: return own
    base = os.environ.get("LOCALAPPDATA")
    return os.path.join(base, "Pearl Abyss", "CD", "save") if base else ""


def listing(root):
    """{path below root: (size, time)} of every file."""
    out = {}
    for f, _d, names in os.walk(root):
        for n in names:
            p = os.path.join(f, n)
            st = os.stat(p)
            out[os.path.relpath(p, root)] = (st.st_size, st.st_mtime_ns // 10**7)     # (as exactly as a copy keeps it everywhere)
    return out


def copies(data_dir):
    """The folders of the copies made here, newest first."""
    root = os.path.join(data_dir, FOLDER)
    try: return [os.path.join(root, n) for n in sorted(os.listdir(root), reverse=True) if NAME.match(n)]
    except OSError: return []


def copy_saves(data_dir, src=None, now=None):
    """Copies the saves unless the newest copy is the same already. {"folder", "files", "fresh"}, or None when there are none to copy."""
    src = saves_dir() if src is None else src
    try: have = listing(src) if src and os.path.isdir(src) else {}
    except OSError as x: raise SaveCopyError("Your saves cannot be read: %s" % (x.strerror or x))
    if not have: return None
    old = copies(data_dir)
    try:
        if old and listing(old[0]) == have: return {"folder": old[0], "files": len(have), "fresh": False}
    except OSError: pass
    root = os.path.join(data_dir, FOLDER)
    dst = os.path.join(root, time.strftime("%Y%m%d-%H%M%S", time.localtime(now)))
    tmp = dst + ".part"
    for left in range(2, -1, -1):
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            for rel in have:
                to = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.copy2(os.path.join(src, rel), to)
            after = listing(src)
            if after == have and listing(tmp) == have: break  # (the game wrote nothing meanwhile)
            have = after
        except OSError as x:
            if not left:
                shutil.rmtree(tmp, ignore_errors=True)
                raise SaveCopyError("Your saves could not be copied: %s" % (x.strerror or x))
        if not left:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SaveCopyError("Your saves could not be copied: the game is writing them right now.")
        time.sleep(.5)
    if os.path.isdir(dst): shutil.rmtree(dst)                # (two within one second)
    os.replace(tmp, dst)
    for x in copies(data_dir)[KEEP:]: shutil.rmtree(x, ignore_errors=True)
    return {"folder": dst, "files": len(have), "fresh": True}
