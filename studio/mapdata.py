r"""The game's world map for the Map page: reads <data>\map\map.json and labels.json (made by build_map.py,
which is not part of the studio) and hands the page one tidy description.

map.json holds one map, or {"maps": [...]} with several. For each map: the tile size, the levels of the
tile pyramid with their pixel sizes, the full-resolution pixel size, and the transform between a
full-resolution pixel (px, py) and the game's ground coordinates (x, z):

    x = ax*px + bx*py + cx
    z = az*px + bz*py + cz

The tiles are tiles\<level>\<col>_<row>.webp (or .jpg / .png). This reader accepts a few spellings of the
same facts (see _transform and _levels) and always works the inverse out itself, so a page and the plugin
can never disagree about it. Only reads; never writes anything.
"""
import json
import math
import os

import geom

EXTS = (".webp", ".jpg", ".jpeg", ".png")


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError
    return float(v)


def _pair(v):
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return _num(v[0]), _num(v[1])
    if isinstance(v, dict):
        for a, b in (("width", "height"), ("w", "h"), ("x", "y")):
            if a in v and b in v:
                return _num(v[a]), _num(v[b])
    raise ValueError


def _first(d, *names):
    for n in names:
        if isinstance(d, dict) and n in d and d[n] is not None:
            return d[n]
    return None


def _transform(m):
    """[ax, bx, cx, az, bz, cz] from the spellings build_map may use."""
    t = _first(m, "toWorld", "pixelToWorld", "pixel_to_world", "transform", "affine", "world")
    if t is None:
        raise ValueError("no transform")
    if isinstance(t, dict) and isinstance(t.get("toWorld"), (dict, list)):
        t = t["toWorld"]
    if isinstance(t, dict) and all(k in t for k in ("ax", "bx", "cx", "az", "bz", "cz")):
        return [_num(t[k]) for k in ("ax", "bx", "cx", "az", "bz", "cz")]
    if isinstance(t, dict) and isinstance(t.get("x"), list) and isinstance(t.get("z"), list):
        return [_num(v) for v in t["x"][:3] + t["z"][:3]]
    if isinstance(t, list) and len(t) == 6:
        return [_num(v) for v in t]
    if isinstance(t, list) and len(t) in (2, 3) and all(isinstance(r, list) and len(r) == 3 for r in t[:2]):
        return [_num(v) for v in t[0] + t[1]]
    raise ValueError("transform not understood")


def invert(t):
    """The inverse affine: [apx, bpx, cpx, apy, bpy, cpy] with px = apx*x + bpx*z + cpx, py = apy*x + bpy*z + cpy."""
    ax, bx, cx, az, bz, cz = t
    det = ax * bz - bx * az
    if abs(det) < 1e-15:
        raise ValueError("the transform cannot be turned around (it squashes the map flat)")
    apx, bpx = bz / det, -bx / det
    apy, bpy = -az / det, ax / det
    return [apx, bpx, -(apx * cx + bpx * cz), apy, bpy, -(apy * cx + bpy * cz)]


def to_world(t, px, py):
    return t[0] * px + t[1] * py + t[2], t[3] * px + t[4] * py + t[5]


def to_pixel(inv, x, z):
    return inv[0] * x + inv[1] * z + inv[2], inv[3] * x + inv[4] * z + inv[5]


def _levels(m, root, tile, prefix):
    tpl = _first(m, "tiles", "tileUrl", "tilePath")
    tpl = tpl.replace("\\", "/").strip("/") if isinstance(tpl, str) and "{level}" in tpl and "/" in tpl else None
    raw = _first(m, "levels", "zoomLevels", "pyramid") or []
    if isinstance(raw, dict):
        raw = [dict(v, level=k) if isinstance(v, dict) else {"level": k, "size": v} for k, v in raw.items()]
    out = []
    for i, lv in enumerate(raw):
        if not isinstance(lv, dict):
            continue
        name = str(_first(lv, "level", "z", "index", "name", "id") if _first(lv, "level", "z", "index", "name", "id") is not None else i)
        try:
            w, h = _pair(_first(lv, "size", "pixels", "pixelSize") or lv)
        except ValueError:
            continue
        ts = _first(lv, "tileSize", "tile") or tile
        cols = int(_first(lv, "cols", "columns", "tilesX") or math.ceil(w / ts))
        rows = int(_first(lv, "rows", "tilesY") or math.ceil(h / ts))
        folder = _first(lv, "dir", "path", "folder")
        rel = (folder.strip("/\\").replace("\\", "/") if isinstance(folder, str) else f"{prefix}{name}")
        ext = _first(lv, "ext", "format")
        if tpl and not isinstance(folder, str):  # "tiles_abyss/{level}/{x}_{y}.webp": that map's own folder
            rel = tpl.rsplit("/", 1)[0].replace("{level}", name)
            ext = os.path.splitext(tpl)[1] or None
        if isinstance(ext, str):
            ext = ext if ext.startswith(".") else "." + ext
        else:
            ext = _guess_ext(os.path.join(root, *rel.split("/")))
        out.append({"level": name, "width": w, "height": h, "cols": cols, "rows": rows, "tileSize": ts,
                    "url": f"/map/{rel}/{{x}}_{{y}}{ext}", "dir": rel})
    out.sort(key=lambda lv: lv["width"])
    return out


def _guess_ext(folder):
    try:
        for n in os.listdir(folder):
            e = os.path.splitext(n)[1].lower()
            if e in EXTS:
                return e
    except OSError:
        pass
    return ".webp"


def _labels(root):
    path = os.path.join(root, "labels.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(raw, dict):
        raw = _first(raw, "labels", "items", "places") or []
    out = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        try:
            x, z = _num(_first(it, "x")), _num(_first(it, "z"))
        except (ValueError, TypeError):
            pos = _first(it, "position", "pos", "world")
            try:
                x, z = _num(pos[0]), _num(pos[2] if len(pos) == 3 else pos[1])
            except (TypeError, ValueError, IndexError):
                continue
        name = _first(it, "en", "english", "name", "label")
        if not name:
            continue
        y = _first(it, "y")
        out.append({"key": _first(it, "key", "id"), "name": str(name), "kind": str(_first(it, "kind", "type") or ""),
                    "x": round(x, 2), "z": round(z, 2), "y": y if isinstance(y, (int, float)) else None,
                    "map": _first(it, "map")})
    return out


def _is_sky(m, mid):
    """The sky islands map ("abyss" in the game's files) by its id, name or title."""
    words = " ".join(str(_first(m, k) or "") for k in ("name", "title", "label")) + " " + mid
    return any(w in words.lower() for w in ("abyss", "sky"))


def heights():
    """The heights behind the page's "Where does it count?" choice (geom.py holds the numbers)."""
    return {"groundLowest": geom.HEIGHT_GROUND_LOWEST, "split": geom.HEIGHT_SPLIT, "skyHighest": geom.HEIGHT_SKY_HIGHEST}


def split_labels(labels, maps):
    """Give each place without a map of its own the map it belongs on: the sky islands map when it lies
    higher than geom.HEIGHT_SPLIT, the ground map otherwise. Only when there is a sky islands map."""
    sky = next((m["id"] for m in maps if m["layer"] == "sky"), None)
    ground = next((m["id"] for m in maps if m["layer"] == "ground"), None)
    if not sky or not ground:
        return labels
    for lb in labels:
        if not lb.get("map"):
            lb["map"] = sky if isinstance(lb.get("y"), (int, float)) and lb["y"] > geom.HEIGHT_SPLIT else ground
    return labels


def load(root):
    """{"ok": True, "maps": [...], "labels": [...], "heights": {...}} or {"ok": False, "message": "..."} (in words)."""
    r = _load(root)
    r["heights"] = heights()
    return r


def _load(root):
    path = os.path.join(root, "map.json")
    if not os.path.isfile(path):
        return {"ok": False, "missing": True,
                "message": "The game's map has not been made yet. It is made once from the game files: "
                           "double-click build_map.bat in the studio folder, wait until it says it is done, "
                           "then press 'Look again'."}
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError) as ex:
        return {"ok": False, "message": f"The map description (map.json) could not be read: {ex}"}
    entries = raw.get("maps") if isinstance(raw, dict) and isinstance(raw.get("maps"), list) else [raw]
    maps, problems = [], []
    for i, m in enumerate(entries):
        if not isinstance(m, dict):
            continue
        mid = str(_first(m, "id", "key", "name") or f"map{i}")
        try:
            tile = int(_first(m, "tileSize", "tile", "tile_size") or (raw.get("tileSize") if isinstance(raw, dict) else 0) or 256)
            t = _transform(m)
            inv = invert(t)
            prefix = "tiles/" if len(entries) == 1 else f"tiles/{mid}/"
            if len(entries) > 1 and not os.path.isdir(os.path.join(root, "tiles", mid)):
                prefix = "tiles/"
            levels = _levels(m, root, tile, prefix)
            if not levels:
                raise ValueError("no levels")
            full = _first(m, "fullSize", "full", "pixelSize", "size", "fullResolution")
            try:
                w, h = _pair(full if full is not None else m)
            except ValueError:
                w, h = levels[-1]["width"], levels[-1]["height"]
        except (ValueError, TypeError) as ex:
            problems.append(f"{mid}: {ex}")
            continue
        corners = [to_world(t, px, py) for px, py in ((0, 0), (w, 0), (0, h), (w, h))]
        maps.append({
            "id": mid, "name": str(_first(m, "name", "label", "en") or mid), "tileSize": tile,
            "width": w, "height": h, "levels": levels, "toWorld": t, "toPixel": inv,
            "metresPerPixel": math.sqrt(abs(t[0] * t[4] - t[1] * t[3])),
            "bounds": _first(m, "worldBounds", "bounds") or [min(c[0] for c in corners), min(c[1] for c in corners),
                                                           max(c[0] for c in corners), max(c[1] for c in corners)],
            "north": _first(m, "north", "up"),
            "layer": "sky" if _is_sky(m, mid) else "ground",
        })
    if not maps:
        return {"ok": False, "message": "The map description (map.json) is there but could not be understood"
                + (f" ({'; '.join(problems)})" if problems else "") + ". Build the map again with build_map.bat."}
    return {"ok": True, "maps": maps, "labels": split_labels(_labels(root), maps), "problems": problems}
