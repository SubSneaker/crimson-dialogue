"""Where the game's places are (build_regions.py -> data/map/regions.json + regions.bin -> regionmap.py): decoding the
game's region grid, looking places up, the maths of "Where this can play", and the /api/places routes. A tiny made-up
grid for most of it; the real files (when built) for the known points of the real game."""
import json
import math
import os
import struct
import tempfile
import unittest

import fixture  # noqa: F401  (puts the studio folder on the path)
import build_regions as br
import regionmap as rm
from regionmap import PlacesApi, Regions, Grid

try:
    import numpy  # noqa: F401
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False
try:
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False

STUDIO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL = os.path.join(STUDIO, "data", "map")

# ---------------------------------------------------------------- a tiny made-up world
# 8 x 6 cells of 10 m, centre (40, -30): left x 0, top z 0; cell (row r, column c) covers x 10c..10c+10, z -10r-10..-10r
TOWN = 155 | (41 << 8)     # a town's number: its area's number (155) as low byte
GRID = [
    [128, 128, 128, 128, 128, 128, 128, 128],
    [128, 12, 12, 155, 155, 155, 4, 4],
    [128, 12, TOWN, TOWN, 155, 155, 4, 4],
    [128, 12, TOWN, TOWN, 155, 155, 4, 4],
    [128, 12, 12, 12, 12, 155, 4, 4],
    [1, 1, 1, 1, 1, 4, 4, 4],
]
NATURE = [[149 if 1 <= r <= 3 and 1 <= c <= 2 else 0 for c in range(8)] for r in range(6)]
REGIONS = [  # name, key, level, parent, number in the grid
    ("Region_Pywel", 1, 3, 0, 1),
    ("Region_Kweiden", 2, 4, 1, 0),
    ("Region_Pailunese_Territory", 12, 5, 2, 12),
    ("Region_Pailunese", 14000, 6, 12, 155),
    ("Region_Pailune_Town", 1102, 7, 14000, TOWN),
    ("Region_Node_Kwe_Castle", 41000, 7, 14000, 0),
    ("Region_NoneplayZone", 7, 4, 1, 0),
    ("Region_NoneplayZone_0001", 60001, 5, 7, 128),
    ("Region_GreatOcean", 9, 4, 1, 4),
    ("Region_Silverwolf_Mountain", 10037, 8, 0, 149),
    ("Region_Abyss", 8, 4, 0, 0),
    ("Region_Node_Abyssone_0001", 52001, 7, 8, 0),
]
ENGLISH = {1: "Continent", 2: "Pailune", 12: "Tribal State", 14000: "Pailune area", 1102: "City of Pailune",
           41000: "The Castle", 10037: "Silver Wolf Mountain", 52001: "Sky Island"}
LABELS = [
    {"key": 1, "name": "City of Pailune", "x": 25.0, "z": -25.0, "region": 1102},
    {"key": 2, "name": "Castle", "x": 45.0, "z": -15.0, "region": 41000},
    {"key": 3, "name": "Area camp", "x": 45.0, "z": -15.0, "region": 14000},
    {"key": 4, "name": "Sky Island", "x": 5.0, "z": -5.0, "y": 1900.0, "region": 52001},
]
KNOWN = [dict(x=25.0, z=-25.0, regions=[1, 2, 12, 1102, 10037, 14000], source="made-up")]


def plane(values):
    """values (0..255) -> one run-length layer as the game stores it"""
    runs = []
    for v in values:
        if runs and runs[-1][0] == v and runs[-1][1] < 255:
            runs[-1][1] += 1
        else:
            runs.append([v, 1])
    return (struct.pack("<I", 1) + struct.pack("<I", len(values)) + struct.pack("<I", len(runs))
            + bytes(b for r in runs for b in r))


def grid_rec(name, key, grid, cx, cz, cell=10.0):
    flat = [v for row in grid for v in row]
    wide = any(v > 255 for v in flat)
    n = name.encode()
    rec = struct.pack("<I", len(n)) + n + struct.pack("<I", key) + bytes([0, 1, 1])
    rec += struct.pack("<ffII", cell, 1450.0, len(grid[0]), len(grid)) + bytes([1]) + struct.pack("<H", 1 if wide else 0)
    rec += plane([v & 255 for v in flat])
    if wide:
        rec += plane([v >> 8 for v in flat])
    return rec + bytes(16) + struct.pack("<ff", cx, cz) + bytes(4) + bytes([1, 1, 0])


def region_rec(name, key, level, parent, value, town=0):
    n = name.encode()
    return (struct.pack("<I", len(n)) + n + struct.pack("<I", key) + bytes([0, 0, town, level]) + bytes(5)
            + struct.pack("<HH", parent, value) + bytes(20))


def made_up_world(speck=False):
    grid = [row[:] for row in GRID]
    if speck:                               # the last cell: a stray piece of the area, away from the rest
        grid[5][7] = 155
    recs = {"Bitmap_Region": grid_rec("Bitmap_Region", 1000001, grid, 40.0, -30.0),
            "Bitmap_Region_Nature": grid_rec("Bitmap_Region_Nature", 1000002, NATURE, 40.0, -30.0)}
    regs = {}
    for name, key, level, parent, value in REGIONS:
        regs[key] = br.parse_region(region_rec(name, key, level, parent, value))
    return recs, regs


def write_made_up(folder):
    recs, regs = made_up_world()
    entries, blob, grid, check = br.build_from(recs, regs, LABELS, ENGLISH, known_points=KNOWN, log=lambda *a: None)
    br.write(folder, entries, blob, grid, check, game="made up")
    return entries, check


# ---------------------------------------------------------------- decoding the game's grid
class Decoding(unittest.TestCase):
    def test_plane_and_grid(self):
        rec = grid_rec("Bitmap_Region", 1000001, GRID, 40.0, -30.0)
        g = br.read_grid(rec)
        self.assertEqual((g["name"], g["key"], g["cols"], g["rows"], g["cell"]), ("Bitmap_Region", 1000001, 8, 6, 10.0))
        self.assertEqual((g["left"], g["top"]), (0.0, 0.0))   # from the centre written at the end of the row
        vals = [lo | (hi << 8) for lo, hi in zip(g["lo"], g["hi"])]
        self.assertEqual(vals, [v for row in GRID for v in row])
        n = br.read_grid(grid_rec("Bitmap_Region_Nature", 1000002, NATURE, 40.0, -30.0))
        self.assertIsNone(n["hi"])                               # one layer only: numbers below 256
        self.assertEqual(list(n["lo"]), [v for row in NATURE for v in row])

    def test_runs_must_cover_the_grid(self):
        bad = struct.pack("<I", 0) + struct.pack("<I", 1) + bytes([5, 10])   # 10 cells for a grid of 48
        with self.assertRaises(ValueError):
            br.read_plane(bad, 0, 48)
        long_run = plane([7] * 600)                                          # runs longer than 255 are split
        out, end = br.read_plane(long_run, 0, 600)
        self.assertEqual((out, end), (bytes([7]) * 600, len(long_run)))

    def test_region_row(self):
        r = br.parse_region(region_rec("Region_Pailune_Town", 1102, 7, 14000, TOWN, town=1))
        self.assertEqual(r, dict(key=1102, name="Region_Pailune_Town", town=1, level=7, parent=14000, value=TOWN, dlc=False))
        self.assertIsNone(br.parse_region(region_rec("Region_Pywel", 1, 3, 0, 1))["parent"])

    def test_cells_row_by_row_round_trip(self):
        data = br.encode_rows({0: [(0, 3)], 2: [(1, 1), (5, 300)]}, 4)
        g = Grid({"cell": 10, "cols": 400, "rows": 400, "left": 0, "top": 0})
        with tempfile.TemporaryDirectory() as d:
            json.dump({"grid": g.describe(), "regions": [{"key": 5, "box": [10, 20, 14, 330], "cells": 304, "at": 0,
                                                          "size": len(data)}]}, open(os.path.join(d, "regions.json"), "w"))
            open(os.path.join(d, "regions.bin"), "wb").write(data)
            self.assertEqual(Regions(d).cells(5), {10: [20, 23], 12: [21, 22, 25, 325]})


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed to build the outlines")
class Building(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.entries, cls.check = write_made_up(cls.tmp.name)
        cls.by = {e["key"]: e for e in cls.entries}
        cls.R = Regions(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_each_place_holds_the_places_inside_it(self):
        cells = {k: e["cells"] for k, e in self.by.items()}
        self.assertEqual(cells[1102], 4)
        self.assertEqual(cells[14000], 4 + 8)                       # its own cells and the town's
        self.assertEqual(cells[12], 12 + 8)                         # the state: the area and its own 8
        self.assertEqual(cells[2], cells[12])                       # the country has no number: its state's cells
        self.assertEqual(cells[10037], 6)                           # wilderness: its own grid
        self.assertEqual(cells[1], 48)
        self.assertEqual((cells[41000], self.by[41000]["point"]), (0, [45.0, -15.0]))   # no number: a dot
        self.assertEqual(self.by[52001]["point"], [5.0, -5.0, 1900.0])                  # with its height when known
        self.assertEqual(self.by[1102]["en"], "City of Pailune")
        self.assertEqual(self.by[1102]["box"], [2, 2, 4, 4])

    @unittest.skipUnless(HAVE_SCIPY, "scipy finds the stray pieces")
    def test_stray_piece_far_from_the_rest_is_left_out(self):
        old = br.SPECK_FAR
        br.SPECK_FAR = 0
        try:
            recs, regs = made_up_world(speck=True)
            entries, _blob, _grid, check = br.build_from(recs, regs, LABELS, ENGLISH, known_points=KNOWN, log=lambda *a: None)
        finally:
            br.SPECK_FAR = old
        area = next(e for e in entries if e["key"] == 14000)
        self.assertEqual((area["cells"], area["box"]), (12, [1, 2, 5, 6]))
        self.assertEqual(check["straySpecksCleared"], 1)

    def test_checks_against_labels_and_known_points(self):
        lab = self.check["labels"]
        self.assertEqual((lab["inside"], lab["outside"]), (2, 0))   # the castle has no outline: not counted
        self.assertTrue(self.check["livePoints"][0]["same"])
        self.assertEqual(self.check["livePoints"][0]["found"], [1, 2, 12, 1102, 10037, 14000])

    def test_lookup(self):
        R = self.R
        self.assertTrue(R.ok)
        self.assertEqual(R.cells(1102), {2: [2, 4], 3: [2, 4]})
        self.assertEqual(R.at(25.0, -25.0), [1, 2, 12, 14000, 1102, 10037])   # widest first, as the game's list
        self.assertEqual(R.at(75.0, -15.0), [1, 9])
        self.assertEqual(R.at(500.0, -15.0), [])                     # outside the grid
        self.assertEqual(R.dots(41000), [(45.0, -15.0, 41000, False)])
        self.assertEqual(R.dots(8), [(5.0, -5.0, 52001, True)])      # the sky islands: the dots of the places in it
        self.assertEqual(R.name(1102), "City of Pailune")
        self.assertEqual(R.cells(99999), {})
        st = R.status()
        self.assertEqual((st["ok"], st["count"], st["withOutline"]), (True, len(REGIONS), 9))

    def test_files_changing_are_read_again(self):
        with tempfile.TemporaryDirectory() as d:
            R = Regions(d)
            self.assertFalse(R.ok)
            self.assertIn("build_regions.bat", R.status()["message"])
            write_made_up(d)
            self.assertTrue(R.ok)
            self.assertEqual(R.cells(1102), {2: [2, 4], 3: [2, 4]})


# ---------------------------------------------------------------- cells, row by row
class RowMaths(unittest.TestCase):
    A = {0: [0, 4, 6, 8], 1: [2, 5]}
    B = {0: [3, 7], 2: [0, 1]}

    def test_union_intersect_subtract(self):
        self.assertEqual(rm.union(self.A, self.B), {0: [0, 8], 1: [2, 5], 2: [0, 1]})
        self.assertEqual(rm.intersect(self.A, self.B), {0: [3, 4, 6, 7]})
        self.assertEqual(rm.subtract(self.A, self.B), {0: [0, 3, 7, 8], 1: [2, 5]})
        self.assertEqual(rm.subtract(self.B, self.A), {0: [4, 6], 2: [0, 1]})
        self.assertEqual(rm.union({0: [0, 2]}, {0: [2, 4]}), {0: [0, 4]})     # touching runs join
        self.assertEqual(rm.intersect({0: [0, 2]}, {0: [2, 4]}), {})
        self.assertEqual(rm.union_all([self.A, self.B, {5: [1, 2]}]), {0: [0, 8], 1: [2, 5], 2: [0, 1], 5: [1, 2]})

    def test_counting_and_boxes(self):
        self.assertEqual(rm.cell_count(self.A), 4 + 2 + 3)
        self.assertEqual(rm.cell_box(self.A), [0, 0, 2, 8])
        self.assertIsNone(rm.cell_box({}))

    def test_joining_cells_for_the_page(self):
        A = {0: [0, 1, 5, 6], 1: [3, 4], 2: [8, 9]}
        self.assertEqual(rm.coarse(A, 2), {0: [0, 3], 1: [4, 5]})
        self.assertEqual(rm.coarse(A, 1), A)
        self.assertEqual(rm.encode({2: [1, 2], 0: [3, 4]}), [[0, 3, 4], [2, 1, 2]])


class DrawnAreas(unittest.TestCase):
    g = Grid({"cell": 10, "cols": 20, "rows": 20, "left": 0, "top": 0})

    def centres(self, cells):
        return {(r, c) for r, iv in cells.items() for k in range(0, len(iv), 2) for c in range(iv[k], iv[k + 1])}

    def test_circle_takes_the_cells_whose_middle_is_inside(self):
        cells = self.g.area_cells({"shape": "circle", "center": [50, -50], "radius": 12})
        want = {(r, c) for r in range(20) for c in range(20) if math.hypot(c * 10 + 5 - 50, -(r * 10 + 5) + 50) <= 12}
        self.assertEqual(self.centres(cells), want)
        self.assertEqual(len(want), 4)

    def test_tiny_area_still_shows(self):
        self.assertEqual(self.g.area_cells({"shape": "circle", "center": [52, -57], "radius": 1}), {5: [5, 6]})

    def test_polygon_even_odd_like_the_plugin(self):
        L = {"shape": "polygon", "points": [[0, 0], [60, 0], [60, -20], [20, -20], [20, -60], [0, -60]]}
        got = self.centres(self.g.area_cells(L))
        want = {(r, c) for r in range(6) for c in range(6) if r < 2 or c < 2}
        self.assertEqual(got, want)
        # the same cells as the studio's own inside test (geom.area_contains, the rule the plugin uses) at each middle
        import geom
        every = {(r, c) for r in range(20) for c in range(20) if geom.area_contains(L, c * 10 + 5, -(r * 10 + 5))}
        self.assertEqual(got, every)
        ring = {"shape": "polygon", "points": [[0, 0], [100, 0], [100, -100], [0, -100], [0, -30], [70, -30], [70, -70],
                                               [30, -70], [30, -30], [0, -30]]}   # a ring that goes round a hole
        every = {(r, c) for r in range(20) for c in range(20) if geom.area_contains(ring, c * 10 + 5, -(r * 10 + 5))}
        self.assertEqual(self.centres(self.g.area_cells(ring)), every)

    def test_heights_in_words(self):
        import geom
        self.assertEqual(rm.area_height_note({}), "")
        self.assertEqual(rm.area_height_note({"minY": geom.HEIGHT_SPLIT, "maxY": geom.HEIGHT_SKY_HIGHEST}), "only on the sky islands")
        self.assertTrue(rm.area_is_sky({"minY": geom.HEIGHT_SPLIT, "maxY": geom.HEIGHT_SKY_HIGHEST}))
        self.assertIn("between", rm.area_height_note({"minY": 600, "maxY": 700}))


# ---------------------------------------------------------------- "Where this can play"
@unittest.skipUnless(HAVE_NUMPY, "numpy is needed to build the outlines")
class WhereItCanPlay(unittest.TestCase):
    AREAS = [{"id": "a_west", "name": "West strip", "shape": "polygon", "points": [[0, 0], [30, 0], [30, -60], [0, -60]]},
             {"id": "a_sky", "name": "Up there", "shape": "circle", "center": [45, -25], "radius": 15, "minY": 1400, "maxY": 100000}]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        write_made_up(cls.tmp.name)
        cls.api = PlacesApi(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def where(self, **body):
        body.setdefault("budget", 1000)
        return self.api.where(body, self.AREAS)

    def cells(self, rows):
        return sum((r[k + 1] - r[k]) for r in rows for k in range(1, len(r), 2))

    def test_no_place_rule_is_anywhere(self):
        d = self.where(trigger={"kind": "interval"}, when={"present": ["Oongka"]})
        self.assertTrue(d["anywhere"])
        self.assertIn("anywhere", d["text"])

    def test_only_exclusions(self):
        d = self.where(when={"notInRegions": [1102]})
        self.assertTrue(d["everywhereBut"])
        self.assertEqual(self.cells(d["excluded"]), 4)
        self.assertEqual(d["text"], "Anywhere except “City of Pailune” (hatched).")

    def test_inside_minus_excluded(self):
        d = self.where(when={"inRegions": [14000], "notInRegions": [1102]})
        self.assertEqual((self.cells(d["allowed"]), self.cells(d["excluded"])), (8, 4))
        self.assertEqual(d["km2"], 8 * 100 / 1e6)
        self.assertIn("inside “Pailune area”; not in “City of Pailune”", d["text"])

    def test_start_and_conditions_together(self):
        # comes into the state, inside the west strip (columns 0-2): state cells in columns 1-2 = rows 1-4 x 2 = 8
        d = self.where(trigger={"kind": "enter_region", "regions": [12]}, when={"inAreas": ["a_west"]})
        self.assertEqual(self.cells(d["allowed"]), 8)
        self.assertTrue(d["text"].startswith("It can play in the green part"))
        self.assertIn("on coming into “Tribal State”", d["text"])

    def test_rules_that_never_meet(self):
        d = self.where(when={"inRegions": [1102], "notInRegions": [12]})
        self.assertEqual(d["allowed"], [])
        self.assertTrue(d["text"].startswith("Nowhere"))
        self.assertIsNotNone(d["fit"])
        self.assertEqual([x["name"] for x in d["apart"]], ["City of Pailune"])     # each rule's own outline, to see why
        d = self.where(trigger={"kind": "enter_region", "regions": [1102]}, when={"inRegions": [10037], "inAreas": ["a_west"]})
        self.assertEqual(self.cells(d["allowed"]), 2)
        self.assertEqual(d["apart"], [])

    def test_place_without_outline_is_a_dot(self):
        d = self.where(when={"inRegions": [41000]})
        self.assertEqual(d["dots"], [[45.0, -15.0, "The Castle", False]])
        self.assertTrue(d["text"].startswith("Only inside “The Castle”"))
        self.assertTrue(any("no outline" in n for n in d["notes"]))

    def test_leaving_draws_the_edge(self):
        d = self.where(trigger={"kind": "leave_region", "regions": [1102]})
        self.assertTrue(d["anywhere"])
        self.assertEqual(self.cells(d["edge"]), 4)
        self.assertIn("leaves “City of Pailune”", d["edgeWords"])

    def test_near_point_and_heights(self):
        d = self.where(trigger={"kind": "near_point", "x": 45, "z": -25, "y": 0, "radius": 15}, when={"inAreas": ["a_sky"]})
        self.assertGreater(self.cells(d["allowed"]), 0)
        self.assertTrue(any("sky islands" in n for n in d["notes"]))

    def test_rotation_members(self):
        # the rotation: inside the continent; one member in the town, one in the mountain -> either
        d = self.where(when={"inRegions": [1]}, members=[[{"inRegions": [1102]}], [{"inRegions": [10037]}]])
        self.assertEqual(self.cells(d["allowed"]), 4 + 6 - 2)          # the town and the mountain share 2 cells
        self.assertIn("Each member", d["text"])
        # a member without place rules of its own: the rotation's rules alone
        d = self.where(when={"inRegions": [1102]}, members=[[{"inRegions": [10037]}], [{}]])
        self.assertEqual(self.cells(d["allowed"]), 4)
        self.assertIn("Some of its members have place rules of their own", d["text"])
        d = self.where(members=[[{"inRegions": [10037]}], [{}]])
        self.assertTrue(d["anywhere"])
        self.assertIn("Some of its members have place rules of their own", d["text"])
        # one dialogue in a rotation: its own rules are the words
        d = self.where(members=[[{"inRegions": [1102]}, {}]])
        self.assertEqual(d["text"], "It can play in the green part, about 400 m² (like a square 20 m across): inside “City of Pailune”."
                         " Its own place rules in the rotation count too.")
        # a member's own conditions and its dialogue's conditions both hold
        d = self.where(members=[[{"inRegions": [14000]}, {"notInRegions": [1102]}]])
        self.assertEqual(self.cells(d["allowed"]), 8)
        # a dialogue in a rotation without place rules whose own rule only rules a place out (seen in real data)
        d = self.where(trigger={"kind": "interval"}, when={}, members=[[{}, {"notInRegions": [1102]}]])
        self.assertTrue(d["everywhereBut"])
        self.assertEqual((self.cells(d["excluded"]), d["text"]), (4, "Anywhere except “City of Pailune” (hatched). Its own place rules in the rotation count too."))
        # members that only rule places out: hatched is where none of them may play
        d = self.where(members=[[{"notInRegions": [14000]}], [{"notInRegions": [1102]}]])
        self.assertEqual(self.cells(d["excluded"]), 4)
        self.assertIn("where none of its members may play", d["text"])
        # one member somewhere, one anywhere but the town: anywhere but the part of the town the first does not cover
        d = self.where(members=[[{"inRegions": [10037]}], [{"notInRegions": [1102]}]])
        self.assertEqual((d["everywhereBut"], self.cells(d["excluded"])), (True, 2))
        # a member's own rule that rules out nothing that exists: anywhere
        d = self.where(members=[[{"notInRegions": [41000]}]])
        self.assertTrue(d["anywhere"])

    def test_coarser_cells_for_a_small_budget(self):
        d = self.where(when={"inRegions": [1]}, budget=60)
        self.assertGreaterEqual(d["step"], 1)
        self.assertTrue(d["allowed"])

    def test_preview_of_a_picker(self):
        d = self.api.preview({"keys": [1102, 41000, 8], "areas": ["a_west", "a_gone"], "peek": 12, "budget": 400}, self.AREAS)
        roles = [(s.get("key") or s.get("area"), s["role"], s["outline"]) for s in d["shapes"]]
        self.assertEqual(roles, [(1102, "picked", True), (41000, "picked", False), (8, "picked", False),
                                 ("a_west", "picked", True), (12, "peek", True)])
        self.assertEqual(d["missingAreas"], ["a_gone"])
        town = d["shapes"][0]
        self.assertEqual((town["cells"], town["rows"], town["box"]), (4, [[2, 2, 4], [3, 2, 4]], [20.0, -40.0, 40.0, -20.0]))
        self.assertEqual(d["shapes"][2]["dots"], [[5.0, -5.0, "Sky Island", True]])
        # the view is around the peeked place while there is one
        st = d["shapes"][4]["box"]
        self.assertTrue(d["fit"][0] <= st[0] and d["fit"][2] >= st[2])


# ---------------------------------------------------------------- the routes
@unittest.skipUnless(HAVE_NUMPY, "numpy is needed to build the outlines")
class PlacesRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_contract2_api as base
        base.Api2.setUpClass.__func__(cls)
        cls.call = base.Api2.call

    @classmethod
    def tearDownClass(cls):
        import test_contract2_api as base
        base.Api2.tearDownClass.__func__(cls)

    def test_routes(self):
        from fixture import reset_studio
        import shutil
        reset_studio(self.app)
        folder = os.path.join(self.data, "map")
        shutil.rmtree(folder, ignore_errors=True)
        s, d = self.call("GET", "/api/places/status")
        self.assertEqual((s, d["ok"]), (200, False))
        self.assertIn("build_regions.bat", d["message"])
        s, d = self.call("POST", "/api/places/where", {"when": {"inRegions": [1102]}})
        self.assertEqual((s, d["ok"]), (200, False))
        write_made_up(folder)
        s, d = self.call("GET", "/api/places/status")
        self.assertEqual((s, d["ok"], d["withOutline"]), (200, True, 9))
        s, a = self.call("POST", "/api/areas", {"name": "West strip", "shape": "polygon",
                                                      "points": [[0, 0], [30, 0], [30, -60], [0, -60]]})
        self.assertEqual(s, 200, a)
        aid = a["item"]["id"]
        s, d = self.call("POST", "/api/places/preview", {"keys": [1102], "areas": [aid], "peek": None})
        self.assertEqual((s, [x["name"] for x in d["shapes"]]), (200, ["City of Pailune", "West strip"]))
        s, d = self.call("POST", "/api/places/where", {"trigger": {"kind": "enter_region", "regions": [12]},
                                                             "when": {"inAreas": [aid]}})
        self.assertEqual(s, 200)
        self.assertEqual(sum(r[k + 1] - r[k] for r in d["allowed"] for k in range(1, len(r), 2)), 8)
        s, d = self.call("GET", "/api/places/nothing")
        self.assertEqual(s, 404)


# ---------------------------------------------------------------- the page parts
class PageParts(unittest.TestCase):
    """The previews are wired into the page; their words are everyday words (the same rules as test_page)."""

    @staticmethod
    def read(name):
        with open(os.path.join(STUDIO, "web", name), encoding="utf-8") as f:
            return f.read()

    def test_wiring(self):
        html = self.read("index.html")
        order = [html.index(x) for x in ("/app.js", "/map.js", "/placepreview.js", "/rotations.js", "/tour.js")]
        self.assertEqual(order, sorted(order))
        self.assertIn('<link rel="stylesheet" href="/placepreview.css">', html)
        app, rot, mp, pp = self.read("app.js"), self.read("rotations.js"), self.read("map.js"), self.read("placepreview.js")
        # the place picker and the drawn-area picker come with their preview; the list says which one is under the mouse
        self.assertIn("<PlaceField v-else-if=\"def.type==='keys' && def.catalog==='region'\"", app)
        self.assertIn("<PlaceField v-else-if=\"def.type==='areas'\" areas", app)
        self.assertIn("emits: ['update:modelValue', 'update:parts', 'peek'],", app)    # KeyPicker (and its parts of quests)
        self.assertIn("emits: ['update:modelValue', 'peek'],", mp)
        # "Where this can play" in the dialogue and rotation editors
        self.assertIn('<PlayWhere kind="conv" :item="draft" />', app)
        self.assertIn('<PlayWhere kind="rotation" :item="draft" />', rot)
        # "Open the map here": the Map page flies to the box and draws what the preview showed
        self.assertIn("if (f.box) { ui.follow = false; flyToWorldBox(f.box, 300); }", mp)
        self.assertIn("ppMapLayer(ctx, { W, H, dpr, map: M.value, wToS })", mp)
        for name in ("PlacePreview", "PlaceField", "PlayWhere"):
            self.assertIn(f"app.component('{name}', {name});", pp)
        # "inside none of these" is drawn hatched, the one under the mouse faint, the picked ones filled
        self.assertIn("look: s.role === 'peek' ? 'peek' : p.mode === 'out' ? 'hatch' : 'fill'", pp)

    def test_everyday_words(self):
        import test_page
        text = test_page.visible_text(self.read("placepreview.js"))
        self.assertGreater(len(text), 300)
        for bad in ("wem", "codec", "API", "JSON", "tier", "trigger", "Abyss", "bitmap", "raster", "polygon", "region key"):
            self.assertNotRegex(text, r"(?i)(?<![.\w])" + bad + r"\b", bad)
        for bad in (r"not working (in the game )?yet", r"\(yet\)", r"for safety"):
            self.assertNotRegex(text, r"(?i)" + bad, bad)


# ---------------------------------------------------------------- the real game's files, when built
@unittest.skipUnless(os.path.isfile(os.path.join(REAL, "regions.json")) and os.path.isfile(os.path.join(REAL, "labels.json")),
                     "the real outlines are not built (build_regions.bat)")
class RealGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = Regions(REAL)

    def test_live_readings_give_the_games_own_list(self):
        # the plugin read the player's region list in the City of Pailune: [1 2 12 1102 10037 14000]
        for x, z in ((-9811.7, 8.0), (-9763.0, 174.0)):
            self.assertEqual(sorted(self.R.at(x, z)), [1, 2, 12, 1102, 10037, 14000])

    def test_map_labels_lie_in_their_own_place(self):
        labels = json.load(open(os.path.join(REAL, "labels.json"), encoding="utf-8"))["labels"]
        inside = total = 0
        for lb in labels:
            k = lb.get("region")
            e = k and self.R.entry(k)
            if not e or not e.get("cells"):
                continue
            total += 1
            inside += k in self.R.at(lb["x"], lb["z"])
        self.assertGreater(total, 400)
        self.assertGreaterEqual(inside / total, 0.98)

    def test_some_places(self):
        self.assertEqual(self.R.entry(41000)["cells"], 0)            # Hernand Castle: no outline, a dot
        self.assertEqual(self.R.dots(41000)[0], (-10556.8, -3815.7, 41000, False))
        self.assertTrue(all(d[3] for d in self.R.dots(8)))           # on the sky islands
        self.assertGreater(len(self.R.dots(8)), 20)                   # the sky islands: dots only
        e = self.R.entry(1102)
        x0 = self.R.grid.world_box(e["box"])
        self.assertTrue(x0[0] < -9811.7 < x0[2] and x0[1] < 8.0 < x0[3])


if __name__ == "__main__":
    unittest.main()
