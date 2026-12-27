r"""Where the game's places are, for the map previews next to the place pickers and for "Where this can play".

Reads <data>\map\regions.json and regions.bin (made by build_regions.py from the game's own region map: a grid of
10 m cells; details in ..\re\inv\map\FINDINGS.md, "Region outlines"). Standard library only; files are read once and
again only when they change; a place's cells are unpacked when first asked for and kept (the most recent 400).

A set of cells is kept row by row: {row: [start, end, start, end, ...]} with columns counted in the grid, `end` one past
the last cell, the pairs sorted and apart. The rule maths works on those at full resolution (10 m); what goes to the page
is the same set with `step` x `step` cells joined into one (a joined cell counts when any of its cells does), small
enough to draw quickly.

The rules, as the plugin checks them (CONTRACT.md): every condition must hold; "inside one of these places / areas" is
the union of them; "inside none of these" takes their union away; a place includes every smaller place in it.
"""
import collections
import json
import math
import os
import threading

import geom

INF = float("inf")
BUDGET_DEFAULT = 420     # joined cells across the longer side of what is shown
BUDGET_MAX = 1400
PLACE_FIELDS = ("inRegions", "notInRegions", "inAreas", "notInAreas")


# ---------------------------------------------------------------- cells, row by row

def _combine(a, b, keep):
    """Two sorted lists of [start, end, ...] -> the cells where keep(in a, in b) is true."""
    i = j = 0
    ina = inb = False
    out = []
    cur = None
    na, nb = len(a), len(b)
    while i < na or j < nb:
        x = min(a[i] if i < na else INF, b[j] if j < nb else INF)
        while i < na and a[i] == x:
            ina = not ina
            i += 1
        while j < nb and b[j] == x:
            inb = not inb
            j += 1
        v = keep(ina, inb)
        if v and cur is None:
            cur = x
        elif not v and cur is not None:
            if x > cur:
                out += [cur, x]
            cur = None
    return out


def _or(a, b):
    return a or b


def _and(a, b):
    return a and b


def _minus(a, b):
    return a and not b


def union(A, B):
    out = {}
    for r in set(A) | set(B):
        v = _combine(A.get(r, []), B.get(r, []), _or)
        if v:
            out[r] = v
    return out


def intersect(A, B):
    out = {}
    for r in set(A) & set(B):
        v = _combine(A[r], B[r], _and)
        if v:
            out[r] = v
    return out


def subtract(A, B):
    out = {}
    for r, iv in A.items():
        v = _combine(iv, B[r], _minus) if r in B else list(iv)
        if v:
            out[r] = v
    return out


def union_all(sets):
    out = {}
    for s in sets:
        out = union(out, s) if out else dict(s)
    return out


def cell_count(A):
    return sum(iv[k + 1] - iv[k] for iv in A.values() for k in range(0, len(iv), 2))


def cell_box(A):
    """[first row, first column, end row, end column] or None when empty."""
    if not A:
        return None
    rows = sorted(A)
    return [rows[0], min(A[r][0] for r in rows), rows[-1] + 1, max(A[r][-1] for r in rows)]


def _norm(lst):
    out = []
    for k in range(0, len(lst), 2):
        s, e = lst[k], lst[k + 1]
        if e <= s:
            continue
        if out and s <= out[-1]:
            out[-1] = max(out[-1], e)
        else:
            out += [s, e]
    return out


def coarse(A, step):
    """Join step x step cells into one; a joined cell counts when any of its cells does."""
    if step <= 1:
        return {r: list(iv) for r, iv in A.items()}
    out = {}
    for r, iv in A.items():
        R = r // step
        lst = _norm([x // step if k % 2 == 0 else -(-x // step) for k, x in enumerate(iv)])
        out[R] = _combine(out[R], lst, _or) if R in out else lst
    return out


def encode(A):
    """For the page: [[row, start, end, start, end, ...], ...] sorted by row."""
    return [[r] + A[r] for r in sorted(A)]


# ---------------------------------------------------------------- the grid and drawn areas

class Grid:
    def __init__(self, g):
        self.cell = float(g["cell"])
        self.cols = int(g["cols"])
        self.rows = int(g["rows"])
        self.left = float(g["left"])
        self.top = float(g["top"])

    def cell_of(self, x, z):
        return int(math.floor((self.top - z) / self.cell)), int(math.floor((x - self.left) / self.cell))

    def world_box(self, box, step=1):
        """[row0, col0, row1, col1] (in cells of `step`) -> [xMin, zMin, xMax, zMax]"""
        c = self.cell * step
        return [self.left + box[1] * c, self.top - box[2] * c, self.left + box[3] * c, self.top - box[0] * c]

    def describe(self):
        return {"cell": self.cell, "cols": self.cols, "rows": self.rows, "left": self.left, "top": self.top}

    def _cols(self, x0, x1):
        """Columns whose centre lies in [x0, x1], clipped to the grid -> (first, end) or None"""
        c0 = max(0, int(math.ceil((x0 - self.left) / self.cell - 0.5)))
        c1 = min(self.cols - 1, int(math.floor((x1 - self.left) / self.cell - 0.5)))
        return (c0, c1 + 1) if c1 >= c0 else None

    def _row_z(self, r):
        return self.top - (r + 0.5) * self.cell

    def area_cells(self, a):
        """A drawn area (CONTRACT.md 6a: circle or polygon in x, z) -> the cells whose centre is inside it.
        An area smaller than one cell still gets the cell it lies in, so it shows."""
        out = {}
        if a.get("shape") == "circle":
            cx, cz = float(a["center"][0]), float(a["center"][1])
            R = float(a["radius"])
            r0, _ = self.cell_of(cx, cz + R)
            r1, _ = self.cell_of(cx, cz - R)
            for r in range(max(0, r0), min(self.rows - 1, r1) + 1):
                dz = self._row_z(r) - cz
                if abs(dz) > R:
                    continue
                h = math.sqrt(R * R - dz * dz)
                c = self._cols(cx - h, cx + h)
                if c:
                    out[r] = [c[0], c[1]]
            if not out:
                r, c = self.cell_of(cx, cz)
                if 0 <= r < self.rows and 0 <= c < self.cols:
                    out[r] = [c, c + 1]
            return out
        pts = [(float(p[0]), float(p[1])) for p in a.get("points") or []]
        if len(pts) < 3:
            return out
        zs = [p[1] for p in pts]
        r0, _ = self.cell_of(pts[0][0], max(zs))
        r1, _ = self.cell_of(pts[0][0], min(zs))
        n = len(pts)
        for r in range(max(0, r0), min(self.rows - 1, r1) + 1):
            z = self._row_z(r)
            xs = []
            for i in range(n):
                (xi, zi), (xj, zj) = pts[i], pts[i - 1]
                if (zi > z) != (zj > z):      # the same even-odd rule as the plugin and geom / Geo.contains
                    xs.append(xi + (z - zi) * (xj - xi) / (zj - zi))
            xs.sort()
            row = []
            for k in range(0, len(xs) - 1, 2):
                c = self._cols(xs[k], xs[k + 1])
                if c:
                    row += [c[0], c[1]]
            row = _norm(row)
            if row:
                out[r] = row
        if not out:
            cx, cz = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
            r, c = self.cell_of(cx, cz)
            if 0 <= r < self.rows and 0 <= c < self.cols:
                out[r] = [c, c + 1]
        return out


def area_height_note(a):
    """'' for an area that counts at any height; otherwise the heights in words."""
    lo, hi = a.get("minY"), a.get("maxY")
    if lo is None or hi is None:
        return ""
    if lo >= geom.HEIGHT_SPLIT:
        return "only on the sky islands"
    if lo <= geom.HEIGHT_GROUND_LOWEST and hi <= geom.HEIGHT_SPLIT:
        return "only on the ground, not on a sky island above"
    return f"only between {round(lo):,} and {round(hi):,} m high"


def area_is_sky(a):
    lo = a.get("minY")
    return lo is not None and lo >= geom.HEIGHT_SPLIT


# ---------------------------------------------------------------- the places

def _uvarint(b, i):
    n = s = 0
    while True:
        x = b[i]
        i += 1
        n |= (x & 0x7F) << s
        s += 7
        if x < 0x80:
            return n, i


class Regions:
    """The places from regions.json / regions.bin in one folder (normally <data>/map)."""

    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        self._stamp = "not read yet"
        self._idx = {}
        self._kids = {}
        self._blob = b""
        self.grid = None
        self.meta = {}
        self.problem = ""
        self._cells = collections.OrderedDict()

    # -------------------------------------------------- loading
    def _paths(self):
        return os.path.join(self.folder, "regions.json"), os.path.join(self.folder, "regions.bin")

    def _fresh(self):
        js, bn = self._paths()
        try:
            stamp = (os.path.getmtime(js), os.path.getsize(js), os.path.getmtime(bn), os.path.getsize(bn))
        except OSError:
            stamp = None
        if stamp == self._stamp:
            return
        self._stamp = stamp
        self._idx, self._kids, self._blob, self.grid, self.meta = {}, {}, b"", None, {}
        self._cells.clear()
        if stamp is None:
            self.problem = ("The outlines of the game's places have not been made yet. They are made once from the game "
                            "files: double-click build_regions.bat in the studio folder (after build_map.bat).")
            return
        try:
            with open(js, encoding="utf-8") as f:
                meta = json.load(f)
            with open(bn, "rb") as f:
                blob = f.read()
            grid = Grid(meta["grid"])
            idx = {int(e["key"]): e for e in meta["regions"]}
        except (OSError, ValueError, KeyError, TypeError) as ex:
            self.problem = f"The outlines of the game's places (regions.json) could not be read: {ex}. Build them again with build_regions.bat."
            return
        kids = {}
        for k, e in idx.items():
            if e.get("parent"):
                kids.setdefault(int(e["parent"]), []).append(k)
        self._idx, self._kids, self._blob, self.grid, self.problem = idx, kids, blob, grid, ""
        self.meta = {k: v for k, v in meta.items() if k != "regions"}

    @property
    def ok(self):
        with self.lock:
            self._fresh()
            return self.grid is not None

    def status(self):
        with self.lock:
            self._fresh()
            if self.grid is None:
                return {"ok": False, "message": self.problem}
            chk = self.meta.get("check") or {}
            return {"ok": True, "count": len(self._idx), "withOutline": sum(1 for e in self._idx.values() if e.get("cells")),
                    "built": self.meta.get("built"), "grid": self.grid.describe(),
                    "check": {"labels": {k: v for k, v in (chk.get("labels") or {}).items() if k != "outsideNames"},
                              "livePoints": [{"same": p.get("same"), "source": p.get("source")} for p in chk.get("livePoints") or []]}}

    # -------------------------------------------------- one place
    def entry(self, key):
        with self.lock:
            self._fresh()
            return self._idx.get(int(key))

    def name(self, key):
        e = self.entry(key)
        return (e.get("en") or e.get("name") or f"place {key}") if e else f"unknown place {key}"

    def cells(self, key):
        """The place's cells ({} when the game's region map has no outline for it)."""
        with self.lock:
            self._fresh()
            key = int(key)
            if key in self._cells:
                self._cells.move_to_end(key)
                return self._cells[key]
            e = self._idx.get(key)
            out = {}
            if e and e.get("cells") and e.get("box"):
                r0, c0, r1, _c1 = e["box"]
                b, i = self._blob, int(e["at"])
                for r in range(r1 - r0):
                    n, i = _uvarint(b, i)
                    prev, row = 0, []
                    for _ in range(n):
                        gap, i = _uvarint(b, i)
                        ln, i = _uvarint(b, i)
                        s = prev + gap
                        row += [c0 + s, c0 + s + ln]
                        prev = s + ln
                    if row:
                        out[r0 + r] = row
            self._cells[key] = out
            while len(self._cells) > 400:
                self._cells.popitem(last=False)
            return out

    def dots(self, key, limit=60):
        """Where a place without an outline is: its own map label, or those of the places inside it.
        [(x, z, key, on the sky islands)]"""
        with self.lock:
            self._fresh()
            out, todo, seen = [], [int(key)], set()
            while todo and len(out) < limit:
                k = todo.pop(0)
                if k in seen:
                    continue
                seen.add(k)
                e = self._idx.get(k)
                if not e:
                    continue
                if e.get("point"):
                    pt = e["point"]
                    out.append((pt[0], pt[1], k, len(pt) > 2 and pt[2] > geom.HEIGHT_SPLIT))
                elif not e.get("cells"):
                    todo += self._kids.get(k, [])
            return out

    def at(self, x, z):
        """The places at a point, widest first (what the plugin's region list would hold there, as far as the region
        map tells; the sky islands and caves are not in it)."""
        with self.lock:
            self._fresh()
            if self.grid is None:
                return []
            r, c = self.grid.cell_of(x, z)
            cand = [k for k, e in self._idx.items() if e.get("box") and e["box"][0] <= r < e["box"][2] and e["box"][1] <= c < e["box"][3]]
        out = []
        for k in cand:
            iv = self.cells(k).get(r, [])
            if any(iv[j] <= c < iv[j + 1] for j in range(0, len(iv), 2)):
                out.append(k)
        order = {"region.continent": 0, "region.country": 1, "region.state": 2, "region.area": 3, "region.place": 4, "region.nature": 5}
        return sorted(out, key=lambda k: (order.get(self._idx[k]["kind"], 9), k))


# ---------------------------------------------------------------- the API for the page

class PlacesApi:
    """/api/places/status, /api/places/preview, /api/places/where (see route)."""

    def __init__(self, folder, error_cls=ValueError):
        self.regions = Regions(folder)
        self.Error = error_cls

    @staticmethod
    def handles(path):
        return path.startswith("/api/places/")

    def route(self, method, path, body, areas):
        if path == "/api/places/status" and method == "GET":
            return self.regions.status()
        if path == "/api/places/preview" and method == "POST":
            return self.preview(body or {}, areas)
        if path == "/api/places/where" and method == "POST":
            return self.where(body or {}, areas)
        raise self.Error(404, "Not found.")

    # -------------------------------------------------- helpers
    def _keys(self, v):
        out = []
        for k in v or []:
            try:
                k = int(k)
            except (TypeError, ValueError):
                continue
            if k not in out:
                out.append(k)
        return out

    def _place(self, key):
        """-> dict(key, name, kind, cells (set), dots [(x, z, name, sky)], outline bool, known bool)"""
        R = self.regions
        e = R.entry(key)
        cells = R.cells(key) if e else {}
        dots = [] if cells else [(x, z, R.name(k), sky) for x, z, k, sky in R.dots(key)]
        return {"key": key, "name": R.name(key), "kind": (e or {}).get("kind", ""), "cells": cells, "dots": dots,
                "outline": bool(cells), "known": bool(e)}

    def _area(self, a):
        return {"area": a["id"], "name": a.get("name") or a["id"], "cells": self.regions.grid.area_cells(a), "dots": [],
                "outline": True, "known": True, "height": area_height_note(a), "sky": area_is_sky(a)}

    def _step(self, box_cells, budget):
        try:
            budget = max(60, min(BUDGET_MAX, int(budget or BUDGET_DEFAULT)))
        except (TypeError, ValueError):
            budget = BUDGET_DEFAULT
        if not box_cells:
            return 1
        side = max(box_cells[2] - box_cells[0], box_cells[3] - box_cells[1])
        return max(1, int(math.ceil(side / budget)))

    def _fit(self, sets, dots):
        """World box around the cells and dots (at least 600 m across, so a dot or a tiny place has surroundings)."""
        g = self.regions.grid
        boxes = [g.world_box(b) for b in (cell_box(s) for s in sets) if b]
        boxes += [[x, z, x, z] for x, z, *_ in dots]
        if not boxes:
            return None
        x0, z0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, z1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
        half = max(300.0, (x1 - x0) / 2, (z1 - z0) / 2)
        return [round(cx - half, 1), round(cz - half, 1), round(cx + half, 1), round(cz + half, 1)]

    def _box_cells(self, fit):
        g = self.regions.grid
        r0, c0 = g.cell_of(fit[0], fit[3])
        r1, c1 = g.cell_of(fit[2], fit[1])
        return [r0, c0, r1 + 1, c1 + 1]

    @staticmethod
    def _km2(cells, grid):
        return round(cells * grid.cell * grid.cell / 1e6, 6)

    def _shape_out(self, s, step, role):
        g = self.regions.grid
        n = cell_count(s["cells"])
        out = {k: s[k] for k in ("name", "outline", "known") if k in s}
        out.update(role=role, cells=n, km2=self._km2(n, g), rows=encode(coarse(s["cells"], step)),
                   dots=[[round(x, 1), round(z, 1), nm, sky] for x, z, nm, sky in s["dots"]])
        for k in ("key", "kind", "area", "height", "sky"):
            if k in s:
                out[k] = s[k]
        b = cell_box(s["cells"])
        out["box"] = g.world_box(b) if b else None
        return out

    def _need(self):
        if not self.regions.ok:
            return {"ok": False, "message": self.regions.problem}
        return None

    # -------------------------------------------------- one picker's places
    def preview(self, body, areas):
        """body: {keys: [place], areas: [area id], peek: place | null, peekArea: area id | null, budget: n}.
        Each picked place / area as its own shape (role "picked"), the one under the mouse in the open list as
        role "peek". The box to show is around the peeked one while there is one, else around all picked."""
        miss = self._need()
        if miss:
            return miss
        by_id = {a["id"]: a for a in areas or []}
        shapes = [(self._place(k), "picked") for k in self._keys(body.get("keys"))]
        shapes += [(self._area(by_id[a]), "picked") for a in body.get("areas") or [] if a in by_id]
        missing_areas = [a for a in body.get("areas") or [] if a not in by_id]
        peek = None
        if body.get("peek") not in (None, ""):
            try:
                peek = self._place(int(body["peek"]))
            except (TypeError, ValueError):
                peek = None
        elif body.get("peekArea") in by_id:
            peek = self._area(by_id[body["peekArea"]])
        if peek:
            shapes.append((peek, "peek"))
        focus = [s for s, _r in shapes if _r == "peek"] or [s for s, _r in shapes]
        fit = self._fit([s["cells"] for s in focus], [d for s in focus for d in s["dots"]])
        step = self._step(self._box_cells(fit) if fit else None, body.get("budget"))
        return {"ok": True, "grid": self.regions.grid.describe(), "step": step, "fit": fit,
                "shapes": [self._shape_out(s, step, role) for s, role in shapes], "missingAreas": missing_areas}

    # -------------------------------------------------- a whole rule
    def _parts(self, when, by_id, notes, dots):
        """One set of conditions -> (must, must_not): lists of dict(words, cells, shaped, kind). `shaped` is False when
        none of the places has an outline (then the rule cannot be drawn, only its dots)."""
        when = when or {}
        must, must_not = [], []

        def places(keys):
            ps = [self._place(k) for k in self._keys(keys)]
            for p in ps:
                if not p["known"]:
                    _add(notes, f"Place {p['key']} is not in the game's list of places.")
                elif not p["outline"]:
                    _add(notes, f"“{p['name']}” has no outline in the game's region map" +
                         (", so a dot marks where it is and it is not counted in the size." if p["dots"] else
                          " and no known position, so it cannot be shown."))
                    dots.extend(d for d in p["dots"] if d not in dots)
            return ps

        def areas_of(ids):
            out = []
            for aid in ids or []:
                a = by_id.get(aid)
                if not a:
                    _add(notes, f"The drawn area {aid} no longer exists.")
                    continue
                s = self._area(a)
                if s["height"]:
                    _add(notes, f"The drawn area “{s['name']}” counts {s['height']}; heights do not show on this flat map.")
                out.append(s)
            return out

        def entry(words, shapes, kind):
            return {"words": words, "cells": union_all(s["cells"] for s in shapes), "kind": kind,
                    "shaped": any(s["outline"] for s in shapes), "label": _short([s["name"] for s in shapes])}

        if when.get("inRegions"):
            ps = places(when["inRegions"])
            must.append(entry("inside " + _or_list([p["name"] for p in ps]), ps, "places"))
        if when.get("inAreas"):
            ss = areas_of(when["inAreas"])
            if ss:
                must.append(entry("inside the drawn area " + _or_list([s["name"] for s in ss]), ss, "areas"))
        if when.get("notInRegions"):
            ps = places(when["notInRegions"])
            must_not.append(entry("not in " + _or_list([p["name"] for p in ps]), ps, "places"))
        if when.get("notInAreas"):
            ss = areas_of(when["notInAreas"])
            if ss:
                must_not.append(entry("not in the drawn area " + _or_list([s["name"] for s in ss]), ss, "areas"))
        return must, must_not

    def _start(self, trig, by_id, notes, dots):
        """What the start adds: (must entry or None, edge cells or None, words about the edge)"""
        kind = trig.get("kind") or ""
        if kind in ("enter_region", "leave_region"):
            ps = [self._place(k) for k in self._keys(trig.get("regions"))]
            for p in ps:
                if not p["outline"]:
                    _add(notes, f"“{p['name']}” has no outline in the game's region map" +
                         (", so a dot marks where it is." if p["dots"] else "."))
                    dots.extend(d for d in p["dots"] if d not in dots)
            shapes, names = ps, _or_list([p["name"] for p in ps])
        elif kind in ("enter_area", "leave_area"):
            shapes = []
            for aid in trig.get("areas") or []:
                a = by_id.get(aid)
                if a:
                    shapes.append(self._area(a))
                else:
                    _add(notes, f"The drawn area {aid} no longer exists.")
            names = "the drawn area " + _or_list([s["name"] for s in shapes])
        elif kind == "near_point":
            try:
                c = {"shape": "circle", "center": [float(trig["x"]), float(trig["z"])], "radius": float(trig["radius"])}
            except (KeyError, TypeError, ValueError):
                return None, None, ""
            return ({"words": f"within {round(c['radius']):,} m of its point", "cells": self.regions.grid.area_cells(c),
                     "kind": "start", "shaped": True, "label": "its point"}, None, "")
        else:
            return None, None, ""
        if not shapes:
            return None, None, ""
        cells = union_all(s["cells"] for s in shapes)
        if kind.startswith("enter_"):
            return {"words": "on coming into " + names, "cells": cells, "kind": "start",
                    "shaped": any(s["outline"] for s in shapes), "label": _short([s["name"] for s in shapes])}, None, ""
        return None, cells, f"It starts when the player leaves {names}; the line shows that edge."

    @staticmethod
    def _solve(must, must_not):
        """-> (allowed cells, or None for "no inside rule": everywhere but the excluded)"""
        allowed = None
        for m in must:
            if m["shaped"]:
                allowed = m["cells"] if allowed is None else intersect(allowed, m["cells"])
        excluded = union_all(m["cells"] for m in must_not)
        if allowed is not None and excluded:
            allowed = subtract(allowed, excluded)
        return allowed, excluded

    def where(self, body, areas):
        """body: {trigger: {...}, extraTriggers: [...] | null, triggers: [...] | null, when: {...}, members: [[when, ...], ...] | null, budget: n}
        Where the rule lets it start, as far as places go: every "inside" rule together (multiple starts are ORed: if
        every start restricts the player to a place/area/point, their union counts as one inside rule; if any start can
        fire anywhere, starts add no inside restriction), minus every "inside none". A rotation's members (each a list of
        `when`s that all hold for it) narrow it: the result is where at least one member may play. -> dict(anywhere,
        everywhereBut, allowed, excluded, edge, dots, text, notes, km2, fit, step)"""
        miss = self._need()
        if miss:
            return miss
        g = self.regions.grid
        by_id = {a["id"]: a for a in areas or []}
        notes, dots = [], []
        must, must_not = self._parts(body.get("when"), by_id, notes, dots)
        raw_trigs = body.get("triggers")
        if isinstance(raw_trigs, list) and raw_trigs:
            trigs = [t for t in raw_trigs if isinstance(t, dict)]
        else:
            t0 = body.get("trigger")
            trigs = ([t0] if isinstance(t0, dict) else []) + [
                t for t in (body.get("extraTriggers") or []) if isinstance(t, dict)
            ]
        if len(trigs) <= 1:
            start, edge, edge_words = self._start(trigs[0] if trigs else {}, by_id, notes, dots)
        else:
            starts, edges, ewords = [], [], []
            any_unrestricted = False
            for tr in trigs:
                st, ed, ew = self._start(tr, by_id, notes, dots)
                if st:
                    starts.append(st)
                else:
                    any_unrestricted = True
                if ed is not None:
                    edges.append(ed)
                if ew:
                    ewords.append(ew)
            edge = union_all(edges) if edges else None
            edge_words = " ".join(dict.fromkeys(ewords))
            if starts and not any_unrestricted:
                start = {"words": " or ".join(s["words"] for s in starts),
                         "cells": union_all(s["cells"] for s in starts if s["shaped"]),
                         "kind": "start", "shaped": any(s["shaped"] for s in starts),
                         "label": _short([s["label"] for s in starts])}
            else:
                start = None
                if starts and any_unrestricted:
                    _add(notes, "One of its starts can fire anywhere, so the place of its other start does not narrow where it can play.")
        if start:
            must.insert(0, start)

        member_words = ""
        members = body.get("members")
        groups = None          # [(must, must_not)] per member, None = the rotation's rules alone
        if isinstance(members, list) and members:
            groups, some_own = [], False
            for whens in members:
                mm, mn = list(must), list(must_not)
                own = False
                for w in whens if isinstance(whens, list) else [whens]:
                    a, b = self._parts(w, by_id, notes, dots)
                    mm += a
                    mn += b
                    own = own or bool(a or b)
                some_own = some_own or own
                if not own:        # a member without place rules of its own: the rotation's rules decide
                    groups = None
                elif groups is not None:
                    groups.append((mm, mn))
            if groups is None and some_own:
                member_words = (" Some of its members have place rules of their own and play only where those allow;"
                                " the others play wherever the rotation does.")
            if groups is not None:
                member_words = (" Its own place rules in the rotation count too." if len(groups) == 1 else
                                " Each member has place rules of its own; green is where at least one of them may play.")

        words = [m["words"] for m in must] + [m["words"] for m in must_not]
        unshaped = [m["words"] for m in must if not m["shaped"]]
        result = {"ok": True, "grid": g.describe(), "notes": notes, "edgeWords": edge_words,
                  "anywhere": False, "everywhereBut": False, "km2": 0, "allowed": [], "excluded": [], "edge": []}
        allowed, excluded = None, {}
        if must or must_not or groups is not None:
            if groups is None:
                allowed, excluded = self._solve(must, must_not)
                out_words = [m["words"][len("not in "):] for m in must_not]
            else:
                # each member: a set of cells, or "anywhere but these" (only rules out places); joined: where at least
                # one member may play. set | set = set; but X | set S = but (X - S); but X | but Y = but (X & Y)
                acc, but = {}, False
                for mm, mn in groups:
                    a, x = self._solve(mm, mn)
                    if a is None:
                        acc, but = (intersect(acc, x) if but else subtract(x, acc)), True
                    else:
                        acc = subtract(acc, a) if but else union(acc, a)
                        excluded = union(excluded, x) if x else excluded
                if but:
                    allowed, excluded = None, acc
                else:
                    allowed = acc
                out_words = ([m["words"][len("not in "):] for m in groups[0][1]] if len(groups) == 1
                             else ["where none of its members may play"])
                words = ([m["words"] for m in groups[0][0]] + [m["words"] for m in groups[0][1]] if len(groups) == 1
                         else words)
            if allowed is None and unshaped and not any(m["shaped"] for m in must):
                text = "Only " + "; ".join(unshaped) + ", which the game's region map has no outline for (the dot shows where)."
            elif allowed is None and not excluded:
                result["anywhere"] = True
                text = "No place rule that narrows it: it can play anywhere, wherever its other conditions allow."
                member_words = ""
            elif allowed is None:
                result["everywhereBut"] = True
                text = "Anywhere except " + _and_list(out_words) + " (hatched)."
            elif not allowed:
                text = "Nowhere: these place rules leave no ground where they all hold (" + "; ".join(words) + ")."
            else:
                km2 = self._km2(cell_count(allowed), g)
                result["km2"] = km2
                text = f"It can play in the green part, about {_size(km2)}" + (": " + "; ".join(words) if words else "") + "."
            result["text"] = text + member_words
        else:
            result["anywhere"] = True
            result["text"] = ("No place rule: it can play anywhere, wherever its other conditions allow." if edge is None
                              else "No place rule besides where it starts.") + member_words

        fit_sets = [s for s in ([allowed] if allowed else [m["cells"] for m in must if m["cells"]] or
                                ([excluded] if excluded else [])) if s]
        if edge:
            fit_sets.append(edge)
        fit = self._fit(fit_sets, dots)
        step = self._step(self._box_cells(fit) if fit else None, body.get("budget"))
        result.update(fit=fit, step=step, dots=[[round(x, 1), round(z, 1), n, sky] for x, z, n, sky in dots],
                      allowed=encode(coarse(allowed, step)) if allowed else [],
                      excluded=encode(coarse(excluded, step)) if excluded else [],
                      edge=encode(coarse(edge, step)) if edge else [],
                      # rules that never meet: each one's own outline, so the map shows why
                      apart=[{"name": m["label"], "rows": encode(coarse(m["cells"], step))}
                             for m in must if m["cells"]] if must and not allowed and allowed is not None else [])
        return result


def _add(lst, s):
    if s not in lst:
        lst.append(s)


def _or_list(names, word="or"):
    names = [f"“{n}”" for n in names]
    if not names:
        return "(nothing)"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" {word} " + names[-1]


def _short(names):
    names = [n for n in names if n]
    return names[0] if len(names) == 1 else (", ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else ""))


def _and_list(items):
    if not items:
        return "(nothing)"
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _size(km2):
    if km2 >= 10:
        return f"{round(km2):,} km²"
    if km2 >= 1:
        return f"{km2:.1f} km²"
    m = km2 * 1e6
    side = math.sqrt(m)
    return f"{round(m, -2) if m >= 1000 else round(m):,.0f} m² (like a square {round(side):,} m across)"
