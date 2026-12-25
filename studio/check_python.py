"""Checks that the Python starting Crimson Dialogue Studio can run it: a 64-bit Python 3.12 or newer with the packages
the Studio uses. Run by "Start Crimson Dialogue Studio.bat" before the Studio starts; says what is wrong in plain words.

    python check_python.py [--kind bundled|py|path]

Exit codes: 0 all there; 2 this Python cannot run the Studio; 3 packages are missing (the starter then offers to
install them from requirements.txt).
"""
import argparse
import sys

# (what to import, the package to install, what the Studio uses it for)
NEEDED = (
    ("numpy", "numpy", "sound and map calculations"),
    ("scipy.signal", "scipy", "converting your own recordings"),
    ("scipy.ndimage", "scipy", "the outlines of places on the map"),
    ("PIL.Image", "pillow", "drawing the world map"),
    ("lz4.block", "lz4", "reading the game's files"),
    ("cryptography.hazmat.primitives.ciphers", "cryptography", "reading the game's text tables"),
)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="path", choices=("bundled", "py", "path"))
    a = ap.parse_args(argv)
    v = sys.version_info
    where = {"bundled": "the Python that came with Crimson Dialogue",
             "py": "your Python 3.12 (through the py launcher)", "path": "your Python"}[a.kind]
    print(f"Using {where}: Python {v.major}.{v.minor}.{v.micro} ({sys.executable})")
    if v < (3, 12) or sys.maxsize <= 2 ** 32:
        print()
        print(f"  This Python ({v.major}.{v.minor}, {'64' if sys.maxsize > 2 ** 32 else '32'}-bit) is too old or not 64-bit.")
        print("  Crimson Dialogue Studio needs Python 3.12 (64-bit) or newer. Install it from")
        print("  https://www.python.org/downloads/windows/ , or use the download \"with Python\" instead.")
        return 2
    missing = []
    for mod, pkg, why in NEEDED:
        try:
            __import__(mod)
        except Exception as ex:  # noqa: BLE001 (a broken package counts as missing)
            missing.append((pkg, why, f"{ex.__class__.__name__}: {ex}"))
    try:
        import sqlite3
        c = sqlite3.connect(":memory:")
        c.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        c.close()
    except Exception as ex:  # noqa: BLE001
        print()
        print(f"  This Python's SQLite cannot search text (FTS5): {ex}.")
        print("  Use the Python from python.org (64-bit) or the download \"with Python\".")
        return 2
    if not missing:
        return 0
    print()
    print("  Some parts the Studio needs are missing from this Python:")
    seen = set()
    for pkg, why, err in missing:
        if pkg in seen:
            continue
        seen.add(pkg)
        print(f"    - {pkg} (for {why})")
    if a.kind == "bundled":
        print()
        print("  The folder \"python\" of the download is incomplete. Delete it and extract the download")
        print("  \"Crimson Dialogue - with Python\" again, keeping its folders.")
        for pkg, _why, err in missing:
            print(f"    ({pkg}: {err})")
        return 2
    print()
    print("  They are installed with one command (needs the internet, a minute or two):")
    launcher = "py -3.12" if a.kind == "py" else "python"
    print(f"    {launcher} -m pip install -r requirements.txt")
    print("  (run it in the Crimson Dialogue folder, the one with requirements.txt in it).")
    return 3


if __name__ == "__main__":
    sys.exit(main())
