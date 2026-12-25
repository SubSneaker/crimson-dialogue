"""Drawn areas and rotations (CONTRACT.md section 6a): checking, references, storage, publishing, the geometry
helpers and the map description reader."""
import json
import math
import os
import tempfile
import unittest

import fixture  # noqa: F401
import convs
import geom
import mapdata
from convs import Store, ValidationError, clean, clean_area, clean_rotation

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
STEP = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}
MARKET = {"id": "a_market", "name": "Pailune market square", "shape": "circle", "center": [-9811.7, 8.0], "radius": 35}
BEND = {"id": "a_bend", "name": "River bend", "shape": "polygon",
        "points": [[300, 0], [340, 0], [340, 40], [320, 40], [320, 20], [300, 20]], "minY": 10, "maxY": 30}
ROAD = {"id": "r_road", "name": "Road chatter", "enabled": True,
        "trigger": {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}, "when": {"combat": "calm"},
        "chancePercent": 100, "cooldownMinutes": 0, "order": "shuffle"}


def area_errors(**kw):
    try:
        clean_area(dict(MARKET, **kw))
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected a mistake")


def rot_errors(**kw):
    try:
        clean_rotation(dict(ROAD, **kw), SPEC)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected a mistake")


def conv(**kw):
    return dict({"id": "c_test", "name": "t", "steps": [STEP]}, **kw)


def conv_errors(known=None, **kw):
    try:
        clean(conv(**kw), SPEC, known)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected a mistake")


class Areas(unittest.TestCase):
    def test_contract_examples_are_accepted_unchanged(self):
        self.assertEqual(convs.area_for_plugin(clean_area(MARKET)), MARKET)
        self.assertEqual(convs.area_for_plugin(clean_area(BEND)), BEND)

    def test_area_mistakes_in_words(self):
        self.assertIn("a_", area_errors(id="market")["id"])
        self.assertIn("name", area_errors(name="  ")["name"])
        self.assertIn("80", area_errors(name="x" * 81)["name"])
        self.assertIn("circle", area_errors(shape="square")["shape"])
        self.assertIn("more than 0", area_errors(radius=0)["radius"])
        self.assertIn("more than 0", area_errors(radius="wide")["radius"])
        self.assertIn("[x, z]", area_errors(center=[1, 2, 3])["center"])
        self.assertIn("[x, z]", area_errors(center=[1, float("nan")])["center"])
        poly = dict(BEND)
        poly.pop("minY"), poly.pop("maxY")
        self.assertIn("at least 3", area_errors(**dict(poly, points=[[0, 0], [1, 1], [0, 0]]))["points"])
        self.assertIn("one line", area_errors(**dict(poly, points=[[0, 0], [10, 10], [20, 20]]))["points"])
        self.assertIn("Corner 2", area_errors(**dict(poly, points=[[0, 0], [1], [2, 2]]))["points"])
        many = geom.circle_points(0, 0, 100, 401)
        self.assertIn("up to 400 corners", area_errors(**dict(poly, points=many))["points"])
        self.assertIn("both numbers", area_errors(minY=5)["maxY"])  # the missing one
        self.assertIn("both numbers", area_errors(maxY=5)["minY"])
        self.assertIn("above its bottom", area_errors(minY=30, maxY=10)["maxY"])

    def test_where_does_it_count(self):
        # the page's "Where does it count?" choice is stored as plain heights and recognised by its exact numbers
        ground, sky = geom.WHERE_HEIGHTS["ground"], geom.WHERE_HEIGHTS["sky"]
        self.assertEqual((ground, sky), ((-1000, 1400), (1400, 100000)))
        for want, extra in (("ground", {"minY": ground[0], "maxY": ground[1]}), ("sky", {"minY": sky[0], "maxY": sky[1]}),
                            ("between", {"minY": 713, "maxY": 760}), ("any", {})):
            a = clean_area(dict(MARKET, **extra))  # inside the limits clean_area allows
            self.assertEqual(geom.where_of(a), want)
            back = json.loads(json.dumps(convs.area_for_plugin(a)))  # the file written for the plugin
            self.assertEqual(back, dict(MARKET, **extra))
            self.assertEqual(geom.where_of(back), want)
        self.assertEqual(geom.where_of(dict(MARKET, minY=-1000, maxY=1399)), "between")

    def test_tidy_corners_and_limits(self):
        a = clean_area({"id": "a_t", "name": "t", "shape": "polygon", "points": [[0, 0], [10, 0], [10, 0], [10, 10], [0, 0]]})
        self.assertEqual(a["points"], [[0, 0], [10, 0], [10, 10]])
        self.assertEqual(len(clean_area(dict(BEND, points=geom.circle_points(0, 0, 50, 400)))["points"]), 400)
        self.assertEqual(clean_area(dict(MARKET, center=["-9811.666", 8]))["center"], [-9811.67, 8])


class Rotations(unittest.TestCase):
    def test_contract_example_is_accepted_unchanged(self):
        self.assertEqual(convs.rotation_for_plugin(clean_rotation(ROAD, SPEC)), ROAD)
        r = clean_rotation({"id": "r_x"}, SPEC)
        self.assertEqual((r["trigger"], r["order"], r["chancePercent"], r["cooldownMinutes"], r["enabled"]),
                         ({"kind": "interval", "minMinutes": 8, "maxMinutes": 15}, "shuffle", 100, 0, True))

    def test_rotation_mistakes_in_words(self):
        self.assertIn("r_", rot_errors(id="c_road")["id"])
        self.assertIn("by itself", rot_errors(trigger={"kind": "manual"})["trigger.kind"])
        self.assertIn("by itself", rot_errors(trigger={"kind": "rotation"})["trigger.kind"])
        self.assertIn("Unknown kind", rot_errors(trigger={"kind": "teleport"})["trigger.kind"])
        self.assertIn("must not be shorter", rot_errors(trigger={"kind": "interval", "minMinutes": 20, "maxMinutes": 5})["trigger.maxMinutes"])
        self.assertIn("shuffle", rot_errors(order="alphabetical")["order"])
        self.assertIn("0 to 100", rot_errors(chancePercent=150)["chancePercent"])
        self.assertIn("minutes", rot_errors(cooldownMinutes=-1)["cooldownMinutes"])
        self.assertIn("no condition", rot_errors(when={"weather": "rain"})["when.weather"])
        for kind in ("enter_area", "combat_end", "enter_region", "idle"):
            fields = {"enter_area": {"areas": ["a_market"]}, "enter_region": {"regions": [1102]}}.get(kind, {})
            self.assertEqual(clean_rotation(dict(ROAD, trigger=dict(kind=kind, **fields)), SPEC)["trigger"]["kind"], kind)

    def test_rotation_area_references(self):
        known = {"areas": {"a_market"}, "rotations": set()}
        bad = dict(ROAD, trigger={"kind": "enter_area", "areas": ["a_gone"]})
        with self.assertRaises(ValidationError) as cm:
            clean_rotation(bad, SPEC, known)
        self.assertIn("does not exist", cm.exception.errors["trigger.areas"])
        with self.assertRaises(ValidationError) as cm:
            clean_rotation(dict(ROAD, trigger={"kind": "enter_area", "areas": []}), SPEC)
        self.assertIn("pick at least one", cm.exception.errors["trigger.areas"])


class ConversationsWithAreasAndRotations(unittest.TestCase):
    def test_member_shape(self):
        c = clean(conv(trigger={"kind": "rotation"}, rotation="r_road"), SPEC)
        self.assertEqual((c["trigger"], c["rotation"]), ({"kind": "rotation"}, "r_road"))
        p = convs.for_plugin(c)
        self.assertEqual((p["trigger"], p["rotation"]), ({"kind": "rotation"}, "r_road"))
        # a conversation that is not a member carries no rotation, even if an old one is left in it
        c = clean(conv(trigger={"kind": "combat_end"}, rotation="r_road"), SPEC)
        self.assertNotIn("rotation", convs.for_plugin(c))

    def test_member_mistakes(self):
        self.assertIn("Pick the rotation", conv_errors(trigger={"kind": "rotation"})["rotation"])
        self.assertIn("r_", conv_errors(trigger={"kind": "rotation"}, rotation="road")["rotation"])
        known = {"areas": set(), "rotations": {"r_other"}}
        self.assertIn("does not exist", conv_errors(known, trigger={"kind": "rotation"}, rotation="r_road")["rotation"])

    def test_area_triggers_and_conditions(self):
        c = clean(conv(trigger={"kind": "enter_area", "areas": ["a_market", "a_market", "a_bend"]},
                       when={"inAreas": ["a_bend"], "notInAreas": ["a_market"]}), SPEC)
        self.assertEqual(c["trigger"], {"kind": "enter_area", "areas": ["a_market", "a_bend"]})
        self.assertEqual(c["when"], {"inAreas": ["a_bend"], "notInAreas": ["a_market"]})
        self.assertIn("pick at least one", conv_errors(trigger={"kind": "leave_area", "areas": []})["trigger.areas"])
        self.assertIn("not the id of a drawn area", conv_errors(trigger={"kind": "enter_area", "areas": ["market"]})["trigger.areas"])
        self.assertIn("not the id", conv_errors(when={"inAreas": [5]})["when.inAreas"])
        known = {"areas": {"a_market"}, "rotations": set(), "areaNames": {"a_market": "Market"}}
        self.assertIn("does not exist", conv_errors(known, when={"notInAreas": ["a_bend"]})["when.notInAreas"])
        e = conv_errors(known, when={"inAreas": ["a_market"], "notInAreas": ["a_market"]})
        self.assertIn("Market cannot be in both", e["when.notInAreas"])


class Geometry(unittest.TestCase):
    def test_simplify_keeps_the_form_under_400_corners(self):
        # a wobbly lasso of 3000 points around a 500 m circle
        pts = [[500 * math.cos(t) + 3 * math.sin(40 * t), 500 * math.sin(t) + 3 * math.cos(37 * t)]
               for t in (2 * math.pi * k / 3000 for k in range(3000))]
        s = geom.simplify(pts)
        self.assertLessEqual(len(s), 400)
        self.assertGreater(len(s), 30)
        a0, a1 = abs(geom.polygon_area(pts)), abs(geom.polygon_area(s))
        self.assertLess(abs(a0 - a1) / a0, 0.01)
        self.assertTrue(all(any(p == q for q in pts) for p in s))  # only corners of the original are kept
        self.assertEqual(clean_area({"id": "a_l", "name": "l", "shape": "polygon", "points": s})["shape"], "polygon")
        # an L shape keeps its inner corner
        L = [[0, 0], [100, 0], [100, 10], [10, 10], [10, 100], [0, 100]]
        dense = [[a[0] + (b[0] - a[0]) * k / 200, a[1] + (b[1] - a[1]) * k / 200]
                 for a, b in zip(L, L[1:] + L[:1]) for k in range(200)]
        out = geom.simplify(dense, 20)
        for corner in L:
            self.assertIn([float(corner[0]), float(corner[1])], out)
        self.assertEqual(geom.simplify(L), [[float(x), float(z)] for x, z in L])

    def test_inside_outside_heights_and_crossing(self):
        a = clean_area(BEND)
        self.assertTrue(geom.area_contains(a, 330, 30))
        self.assertFalse(geom.area_contains(a, 310, 30))      # the cut-out part of the L
        self.assertTrue(geom.area_contains(a, 310, 10, y=20))
        self.assertFalse(geom.area_contains(a, 310, 10, y=31))  # above the height range
        m = clean_area(MARKET)
        self.assertTrue(geom.area_contains(m, -9811.7 + 34, 8))
        self.assertFalse(geom.area_contains(m, -9811.7 + 36, 8))
        self.assertEqual(geom.bbox(m), [-9846.7, -27.0, -9776.7, 43.0])
        self.assertTrue(geom.self_intersects([[0, 0], [10, 10], [10, 0], [0, 10]]))
        self.assertFalse(geom.self_intersects(BEND["points"]))


class MapDescription(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, obj, labels=None):
        with open(os.path.join(self.tmp.name, "map.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f)
        if labels is not None:
            with open(os.path.join(self.tmp.name, "labels.json"), "w", encoding="utf-8") as f:
                json.dump(labels, f)

    def test_missing_map_says_how_to_build_it(self):
        d = mapdata.load(self.tmp.name)
        self.assertFalse(d["ok"])
        self.assertIn("build_map.bat", d["message"])

    def test_transform_round_trip_and_spellings(self):
        # 2 m per pixel, north up (z grows upwards, so it shrinks with the pixel row), origin in the middle
        t = {"ax": 2.0, "bx": 0.0, "cx": -16384.0, "az": 0.0, "bz": -2.0, "cz": 16384.0}
        self.write({"tileSize": 256, "width": 16384, "height": 16384, "toWorld": t,
                    "levels": [{"level": 0, "width": 256, "height": 256}, {"level": 6, "width": 16384, "height": 16384},
                               {"level": 3, "width": 2048, "height": 2048}]},
                   [{"key": 1102, "en": "City of Pailune", "kind": "region.place", "x": -9812, "z": 8}, {"name": "no position"}])
        d = mapdata.load(self.tmp.name)
        self.assertTrue(d["ok"], d)
        m = d["maps"][0]
        self.assertEqual([lv["level"] for lv in m["levels"]], ["0", "3", "6"])
        self.assertEqual((m["levels"][1]["cols"], m["levels"][1]["url"]), (8, "/map/tiles/3/{x}_{y}.webp"))
        self.assertAlmostEqual(m["metresPerPixel"], 2.0)
        for px, py in ((0, 0), (16384, 16384), (1234.5, 9876.25)):
            x, z = mapdata.to_world(m["toWorld"], px, py)
            bx, by = mapdata.to_pixel(m["toPixel"], x, z)
            self.assertAlmostEqual(bx, px, places=6)
            self.assertAlmostEqual(by, py, places=6)
        px, py = mapdata.to_pixel(m["toPixel"], -9812, 8)
        self.assertEqual((px, py), (3286.0, 8188.0))
        self.assertEqual(d["labels"], [{"key": 1102, "name": "City of Pailune", "kind": "region.place", "x": -9812,
                                        "z": 8, "y": None, "map": None}])
        # the same facts spelled as lists, and several maps
        self.write({"maps": [{"id": "world", "tileSize": 512, "toWorld": [2, 0, -16384, 0, -2, 16384],
                              "levels": [{"level": 0, "size": [512, 512]}]}]})
        self.assertEqual(mapdata.load(self.tmp.name)["maps"][0]["toWorld"], [2, 0, -16384, 0, -2, 16384])
        self.write({"toWorld": [0, 0, 0, 0, 0, 0], "levels": [{"level": 0, "width": 1, "height": 1}]})
        self.assertFalse(mapdata.load(self.tmp.name)["ok"])


    def test_ground_and_sky_islands_maps(self):
        tf = lambda k: {"ax": k, "bx": 0.0, "cx": -19456.0, "az": 0.0, "bz": -k, "cz": 8192.0}
        self.write({"maps": [
            {"name": "main", "tiles": "tiles/{level}/{x}_{y}.webp", "tileSize": 512, "width": 1024, "height": 1024,
             "transform": tf(1.2), "levels": [{"level": 0, "width": 512, "height": 512}, {"level": 1, "width": 1024, "height": 1024}]},
            {"name": "abyss", "title": "The Abyss (sky islands)", "tiles": "tiles_abyss/{level}/{x}_{y}.webp", "tileSize": 512,
             "width": 512, "height": 512, "transform": tf(2.4), "levels": [{"level": 0, "width": 512, "height": 512}]}]},
            [{"en": "Hernand Castle", "x": -100, "y": 640.5, "z": 10}, {"en": "Garden of Trials", "x": -90, "y": 1769, "z": 40},
             {"en": "No height", "x": 0, "z": 0}, {"en": "Kept", "x": 0, "y": 2000, "z": 0, "map": "main"}])
        d = mapdata.load(self.tmp.name)
        self.assertTrue(d["ok"], d)
        ground, sky = d["maps"]
        self.assertEqual((ground["layer"], sky["layer"]), ("ground", "sky"))
        self.assertEqual(ground["levels"][1]["url"], "/map/tiles/1/{x}_{y}.webp")
        self.assertEqual(sky["levels"][0]["url"], "/map/tiles_abyss/0/{x}_{y}.webp")  # its own tiles, not the ground's
        self.assertAlmostEqual(sky["metresPerPixel"], 2.4)
        # a place higher than the split is shown on the sky islands map, the others on the ground map
        self.assertEqual([(lb["name"], lb["map"]) for lb in d["labels"]],
                         [("Hernand Castle", "main"), ("Garden of Trials", "abyss"), ("No height", "main"), ("Kept", "main")])
        self.assertEqual(d["heights"], {"groundLowest": -1000, "split": 1400, "skyHighest": 100000})
        self.assertEqual(mapdata.load(os.path.join(self.tmp.name, "nowhere"))["heights"]["split"], 1400)


@unittest.skipUnless(os.path.isfile(os.path.join(fixture.STUDIO, "data", "map", "map.json")), "the real map is not built")
class RealMap(unittest.TestCase):
    def test_pailune_is_where_the_game_says(self):
        d = mapdata.load(os.path.join(fixture.STUDIO, "data", "map"))
        self.assertTrue(d["ok"], d.get("message"))
        m = d["maps"][0]
        px, py = mapdata.to_pixel(m["toPixel"], -9812, 8)
        self.assertTrue(0 <= px <= m["width"] and 0 <= py <= m["height"], (px, py))
        x, z = mapdata.to_world(m["toWorld"], px, py)
        self.assertAlmostEqual(x, -9812, places=3)
        self.assertAlmostEqual(z, 8, places=3)
        hits = [lb for lb in d["labels"] if "Pailune" in lb["name"]]
        self.assertTrue(hits, "a place called Pailune is among the labels")
        near = min(hits, key=lambda lb: math.hypot(lb["x"] + 9812, lb["z"] - 8))
        self.assertLess(math.hypot(near["x"] + 9812, near["z"] - 8), 600, near)


class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "conversations.json")
        self.store = Store(self.path, SPEC)

    def tearDown(self):
        self.tmp.cleanup()

    def file(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_older_files_and_shape_on_disk(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"contract": 2, "defaults": {}, "conversations": [conv()]}, f)
        self.assertEqual((self.store.areas(), self.store.rotations()), ([], []))
        self.store.create(conv(name="second"))
        self.assertNotIn("areas", self.file())  # nothing new is written until there is something
        a = self.store.create_area(MARKET)
        self.assertEqual(a["id"], "a_market")
        r = self.store.create_rotation(ROAD)
        self.assertEqual(r["id"], "r_road")
        self.assertEqual(list(self.file()), ["contract", "defaults", "areas", "rotations", "conversations"])
        a2 = self.store.create_area(dict(MARKET, id="a_market"))  # taken id: gets a new one
        self.assertRegex(a2["id"], r"^a_[0-9a-f]{6}$")
        self.assertIsNone(self.store.update_area("a_nothing", MARKET))
        self.assertEqual(self.store.update_area("a_market", dict(MARKET, radius=50))["radius"], 50)
        with self.assertRaises(ValidationError):
            self.store.create(conv(trigger={"kind": "enter_area", "areas": ["a_gone"]}))
        with self.assertRaises(ValidationError):
            self.store.create(conv(trigger={"kind": "rotation"}, rotation="r_gone"))

    def test_delete_area_in_use_asks_then_cleans_up(self):
        self.store.create_area(MARKET)
        self.store.create_area(BEND)
        c1 = self.store.create(conv(name="enter", trigger={"kind": "enter_area", "areas": ["a_market"]}))
        c2 = self.store.create(conv(name="both", trigger={"kind": "enter_area", "areas": ["a_market", "a_bend"]},
                                    when={"notInAreas": ["a_market"], "inAreas": ["a_bend"]}))
        self.store.create_rotation(dict(ROAD, when={"notInAreas": ["a_market"]}))
        use = self.store.usage()["areas"]["a_market"]
        self.assertEqual([(u["type"], u["name"]) for u in use], [("rotation", "Road chatter"), ("conversation", "enter"),
                                                                ("conversation", "both")])
        r = self.store.delete_area("a_market")
        self.assertEqual((r["deleted"], len(r["usedBy"])), (False, 3))
        self.assertEqual(len(self.store.areas()), 2)
        r = self.store.delete_area("a_market", force=True)
        self.assertTrue(r["deleted"])
        self.assertEqual(r["lostStart"], [{"type": "conversation", "id": c1["id"], "name": "enter"}])
        got = {c["id"]: c for c in self.store.all()}
        self.assertEqual(got[c1["id"]]["trigger"], {"kind": "manual"})
        self.assertEqual(got[c2["id"]]["trigger"]["areas"], ["a_bend"])
        self.assertEqual(got[c2["id"]]["when"], {"inAreas": ["a_bend"]})
        self.assertEqual(self.store.rotations()[0]["when"], {})
        self.assertIsNone(self.store.delete_area("a_market"))
        self.assertEqual(self.store.delete_area("a_bend", force=True)["lostStart"][0]["name"], "both")

    def test_rotation_members_order_and_delete(self):
        self.store.create_rotation(ROAD)
        ids = [self.store.create(conv(name=f"r{i}", trigger={"kind": "interval", "minMinutes": 10 + i,
                                                             "maxMinutes": 20 + i}))["id"] for i in range(4)]
        other = self.store.create(conv(name="other"))["id"]
        self.assertEqual(self.store.set_rotation(ids[:3], "r_road"), 3)
        self.assertEqual(self.store.set_rotation(ids[:3], "r_road"), 0)     # already in it
        with self.assertRaises(ValidationError):
            self.store.set_rotation(ids, "r_gone")
        self.assertEqual(self.store.usage()["rotations"]["r_road"], ids[:3])
        # they keep their own start (not used while they are in the rotation)
        self.assertTrue(all(c["trigger"]["kind"] == "interval" for c in self.store.all() if c["id"] in ids))
        new = self.store.order_rotation("r_road", [ids[2], ids[0]])
        self.assertEqual(new, [ids[2], ids[0], ids[1]])
        self.assertEqual([m["id"] for m in self.store.rotations()[0]["members"]], [ids[2], ids[0], ids[1]])
        self.assertEqual([c["id"] for c in self.store.all()], ids + [other])   # the list of conversations stays
        r = self.store.delete_rotation("r_road")
        self.assertEqual((r["deleted"], [u["id"] for u in r["usedBy"]]), (False, [ids[2], ids[0], ids[1]]))
        self.assertEqual(self.store.set_rotation([ids[1]], ""), 1)
        r = self.store.delete_rotation("r_road", force=True)
        self.assertTrue(r["deleted"])
        # out of the rotation, their own start applies again
        self.assertEqual([c["trigger"]["minMinutes"] for c in self.store.all() if c["id"] in ids], [10, 11, 12, 13])
        self.assertTrue(all("rotation" not in c for c in self.store.all()))
        # a new rotation from conversations that each play "now and then"
        r = self.store.rotation_from([ids[1], ids[3]], "Chatter")
        self.assertEqual((r["name"], r["trigger"], r["order"]),
                         ("Chatter", {"kind": "interval", "minMinutes": 11, "maxMinutes": 21}, "shuffle"))
        self.assertEqual(self.store.usage()["rotations"][r["id"]], [ids[1], ids[3]])
        with self.assertRaises(ValidationError):
            self.store.rotation_from([ids[0]])
        self.assertEqual(self.store.bulk([ids[0]], "rotation", r["id"]), 1)
        # deleting a conversation takes it out of its rotations
        self.store.delete(ids[1])
        self.assertEqual(self.store.usage()["rotations"][r["id"]], [ids[3], ids[0]])

    def test_import_with_areas_and_rotations_is_all_or_nothing(self):
        member = conv(id="c_m1", trigger={"kind": "rotation"}, rotation="r_road",
                      when={"notInAreas": ["a_market"]})
        bad = conv(id="c_m2", trigger={"kind": "enter_area", "areas": ["a_nowhere"]})
        with self.assertRaises(ValidationError) as cm:
            self.store.import_many([member, bad], areas=[MARKET], rotations=[ROAD])
        self.assertIn("does not exist", json.dumps(cm.exception.errors))
        self.assertFalse(os.path.exists(self.path))
        with self.assertRaises(ValidationError) as cm:
            self.store.import_many([member], areas=[dict(MARKET, radius=-1)], rotations=[ROAD])
        self.assertIn("area Pailune market square", cm.exception.errors)
        rep = self.store.import_many([member], areas=[MARKET, BEND], rotations=[ROAD])
        self.assertEqual((rep["added"], rep["areasAdded"], rep["rotationsAdded"]), (["c_m1"], ["a_market", "a_bend"], ["r_road"]))
        rep = self.store.import_many([member], areas=[MARKET, dict(BEND, name="Bend")], rotations=[ROAD])
        self.assertEqual((rep["unchanged"], rep["areasChanged"], rep["rotationsChanged"]), (["c_m1"], ["a_bend"], []))
        rep = self.store.import_many([], rotations=[dict(ROAD, order="random")], dry_run=True)
        self.assertEqual(rep["rotationsChanged"], ["r_road"])
        self.assertEqual(self.store.rotations()[0]["order"], "shuffle")


if __name__ == "__main__":
    unittest.main()
