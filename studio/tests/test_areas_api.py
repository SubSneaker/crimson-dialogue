"""The web API for drawn areas and rotations (CONTRACT.md 6a): what the game file then contains, deleting what
is in use, putting conversations into rotations, packs that carry both, the rotation test request, the map
description and its tiles, and the tour flag. Temporary folders only; the bridge folder is never the game's."""
import json
import os
import shutil
import unittest

import test_contract2_api as base
from test_contract2_api import Plugin2, STEP, ALL
from test_bridge import FakePlugin, wait_for
from test_areas_rotations import MARKET, BEND, ROAD
from fixture import own_pack_file, reset_studio


class AreasApi(unittest.TestCase):
    # the same temporary studio, made-up game and server as test_contract2_api, without its tests
    setUpClass = classmethod(base.Api2.setUpClass.__func__)
    tearDownClass = classmethod(base.Api2.tearDownClass.__func__)
    call = base.Api2.call
    game_file = base.Api2.game_file

    def setUp(self):
        base.Api2.setUp(self)
        reset_studio(self.app)
        shutil.rmtree(os.path.join(self.data, "map"), ignore_errors=True)

    def test_publish_writes_areas_and_rotations_exactly(self):
        self.assertEqual(self.call("POST", "/api/areas", MARKET)[0], 200)
        s, d = self.call("POST", "/api/areas", BEND)
        self.assertEqual((s, d["item"]["id"]), (200, "a_bend"))
        self.assertEqual(d["publish"]["areas"], 2)
        s, d = self.call("POST", "/api/areas", {"name": "", "shape": "circle", "center": [0, 0], "radius": 0})
        self.assertEqual(s, 400)
        self.assertEqual(set(d["errors"]), {"name", "radius"})
        s, d = self.call("POST", "/api/rotations", dict(ROAD, members=[]))
        self.assertEqual((s, d["item"]["id"]), (200, "r_road"))
        ids = []
        for i in range(3):
            s, d = self.call("POST", "/api/conversations", {"name": f"Road remark {i}", "steps": [STEP],
                                                             "trigger": {"kind": "interval", "minMinutes": 10, "maxMinutes": 20}})
            ids.append(d["item"]["id"])
        s, d = self.call("POST", "/api/conversations/rotation", {"ids": ids, "rotation": "r_road"})
        self.assertEqual((s, d["changed"]), (200, 3))
        self.assertEqual(d["usage"]["rotations"]["r_road"], ids)
        s, d = self.call("POST", "/api/conversations", {"name": "Market", "steps": [STEP],
                                                         "trigger": {"kind": "enter_area", "areas": ["a_market"]},
                                                         "when": {"notInAreas": ["a_bend"]}})
        self.assertEqual(s, 200, d)
        s, d = self.call("POST", "/api/conversations", {"name": "Bad", "steps": [STEP],
                                                         "trigger": {"kind": "enter_area", "areas": ["a_gone"]}})
        self.assertEqual(s, 400)
        self.assertIn("does not exist", d["errors"]["trigger.areas"])
        f = self.game_file()
        self.assertEqual(list(f), ["contract", "defaults", "areas", "rotations", "conversations"])
        self.assertEqual(f["areas"], [MARKET, BEND])
        self.assertEqual(f["rotations"], [ROAD])
        members = [c for c in f["conversations"] if c.get("rotation")]
        self.assertEqual([(c["id"], c["trigger"], c["rotation"]) for c in members],
                         [(i, {"kind": "rotation"}, "r_road") for i in ids])
        market = next(c for c in f["conversations"] if c["name"] == "Market")
        self.assertEqual((market["trigger"], market["when"]), ({"kind": "enter_area", "areas": ["a_market"]},
                                                               {"notInAreas": ["a_bend"]}))
        self.assertNotIn("rotation", market)
        # reordering the members changes their order in the game file ("in listed order")
        s, d = self.call("POST", "/api/rotations/r_road/order", {"ids": [ids[2], ids[0]]})
        self.assertEqual(d["order"], [ids[2], ids[0], ids[1]])
        self.assertEqual([c["id"] for c in self.game_file()["conversations"] if c.get("rotation")], [ids[2], ids[0], ids[1]])
        # a hand-made mistake in the studio's file: that area is left out of the game file, and so is what needs it
        p = own_pack_file(self.data)
        with open(p, encoding="utf-8") as fh:
            raw = json.load(fh)
        raw["areas"][1]["radius"] = 5  # a polygon with a radius
        raw["areas"][1]["points"] = [[0, 0]]
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        self.call("POST", "/api/conversations/publish")
        f = self.game_file()
        self.assertEqual([a["id"] for a in f["areas"]], ["a_market"])
        self.assertNotIn("Market", [c["name"] for c in f["conversations"]])

    def test_where_does_it_count_round_trip(self):
        ground = dict(MARKET, id="a_ground", name="Castle yard", minY=-1000, maxY=1400)
        sky = dict(MARKET, id="a_sky", name="Garden of Trials", minY=1400, maxY=100000)
        cave = dict(MARKET, id="a_cave", name="Cave under the village", minY=713, maxY=760)
        for a in (ground, sky, cave, MARKET):
            s, d = self.call("POST", "/api/areas", a)
            self.assertEqual(s, 200, d)
        s, d = self.call("PUT", "/api/areas/a_cave", dict(cave, minY=1400, maxY=100000))  # changed to "on the sky islands"
        self.assertEqual(s, 200, d)
        want = [ground, sky, dict(cave, minY=1400, maxY=100000), MARKET]
        got = {a["id"]: a for a in self.call("GET", "/api/areas")[1]["items"]}  # after a reload
        for a in want:
            self.assertEqual({k: got[a["id"]].get(k) for k in ("minY", "maxY")}, {k: a.get(k) for k in ("minY", "maxY")})
        self.assertEqual(self.game_file()["areas"], want)  # the file written for the plugin, exactly
        self.assertEqual(self.call("GET", "/api/map")[1]["heights"], {"groundLowest": -1000, "split": 1400, "skyHighest": 100000})

    def test_delete_in_use_asks_first(self):
        self.call("POST", "/api/areas", MARKET)
        self.call("POST", "/api/rotations", dict(ROAD, trigger={"kind": "enter_area", "areas": ["a_market"]}))
        s, d = self.call("POST", "/api/conversations", {"name": "In it", "steps": [STEP],
                                                         "trigger": {"kind": "rotation"}, "rotation": "r_road"})
        cid = d["item"]["id"]
        s, d = self.call("DELETE", "/api/areas/a_market")
        self.assertEqual(s, 409)
        self.assertIn("Road chatter", d["error"])
        self.assertEqual(d["errors"]["usedBy"][0]["type"], "rotation")
        s, d = self.call("DELETE", "/api/areas/a_market?force=1")
        self.assertEqual(s, 200)
        self.assertEqual(d["result"]["lostStart"][0]["name"], "Road chatter")
        self.assertFalse(d["rotations"][0]["enabled"])  # it lost what started it: switched off, not broken
        s, d = self.call("DELETE", "/api/rotations/r_road")
        self.assertEqual((s, d["errors"]["usedBy"][0]["id"]), (409, cid))
        s, d = self.call("DELETE", "/api/rotations/r_road?force=1")
        self.assertEqual(s, 200)
        self.assertEqual(next(c for c in d["items"] if c["id"] == cid)["trigger"], {"kind": "manual"})
        self.assertEqual(self.call("DELETE", "/api/rotations/r_road")[0], 404)
        self.assertEqual(self.call("PUT", "/api/areas/a_none", MARKET)[0], 404)

    def test_rotation_from_many_now_and_then(self):
        ids = [self.call("POST", "/api/conversations", {"name": f"r{i}", "steps": [STEP],
                                                         "trigger": {"kind": "interval", "minMinutes": 5 + i, "maxMinutes": 30}})[1]["item"]["id"]
               for i in range(12)]
        s, d = self.call("POST", "/api/conversations/rotation", {"ids": ids, "newFrom": True, "name": "Road"})
        self.assertEqual(s, 200, d)
        self.assertEqual((d["rotation"]["trigger"]["minMinutes"], d["rotation"]["trigger"]["maxMinutes"]), (5, 30))
        self.assertEqual(len(d["usage"]["rotations"][d["rotation"]["id"]]), 12)
        s, d = self.call("PUT", f"/api/rotations/{d['rotation']['id']}", dict(ROAD, order="in_order", chancePercent=50))
        self.assertEqual((s, d["item"]["order"], d["item"]["chancePercent"]), (200, "in_order", 50))
        s, d = self.call("POST", "/api/rotations/check", dict(ROAD, trigger={"kind": "manual"}))
        self.assertIn("trigger.kind", d["errors"])

    def test_pack_carries_what_it_uses(self):
        self.call("POST", "/api/areas", MARKET)
        self.call("POST", "/api/areas", BEND)
        self.call("POST", "/api/rotations", dict(ROAD, when={"notInAreas": ["a_market"]}))
        self.call("POST", "/api/conversations", {"id": "c_a", "name": "a", "pack": "road", "steps": [STEP],
                                                 "trigger": {"kind": "rotation"}, "rotation": "r_road"})
        self.call("POST", "/api/conversations", {"id": "c_b", "name": "b", "pack": "other", "steps": [STEP],
                                                 "trigger": {"kind": "enter_area", "areas": ["a_bend"]}})
        d = self.call("GET", "/api/conversations/export?pack=road")[1]
        self.assertEqual(([a["id"] for a in d["areas"]], [r["id"] for r in d["rotations"]], [c["id"] for c in d["conversations"]]),
                         (["a_market"], ["r_road"], ["c_a"]))
        everything = self.call("GET", "/api/conversations/export")[1]
        self.assertEqual(len(everything["areas"]), 2)
        # into an empty studio: the pack brings its area and rotation along
        reset_studio(self.app)
        s, rep = self.call("POST", "/api/conversations/import", d)
        self.assertEqual((s, rep["added"], rep["areasAdded"], rep["rotationsAdded"]), (200, ["c_a"], ["a_market"], ["r_road"]))
        s, rep = self.call("POST", "/api/conversations/import", {"conversations": [
            {"id": "c_x", "name": "x", "steps": [STEP], "trigger": {"kind": "rotation"}, "rotation": "r_none"}]})
        self.assertEqual(s, 400)
        self.assertIn("does not exist", json.dumps(rep["errors"]))

    def test_rotation_test_request(self):
        self.call("POST", "/api/rotations", ROAD)
        with Plugin2(self.bridge, supports=ALL) as p:
            s, d = self.call("POST", "/api/game/request", {"action": "test_trigger", "rotationId": "r_road"})
            self.assertEqual(s, 409)
            self.assertIn("does not know rotations", d["error"])
        with Plugin2(self.bridge, supports=ALL + ["rotations", "trigger:rotation"], start_seq=3) as p:
            s, d = self.call("POST", "/api/game/request", {"action": "test_trigger", "rotationId": "r_road"})
            self.assertEqual(s, 200, d)
            self.assertEqual((d["request"]["rotationId"], d["request"]["contract"]), ("r_road", 2))
            self.assertNotIn("conversationId", d["request"])
            wait_for(lambda: p.handled and p.handled[-1].get("rotationId") == "r_road")

    def test_old_plugin_gets_no_areas_or_rotations(self):
        self.call("POST", "/api/areas", MARKET)
        self.call("POST", "/api/rotations", ROAD)
        self.call("POST", "/api/conversations", {"name": "m", "steps": [STEP], "trigger": {"kind": "rotation"},
                                                 "rotation": "r_road"})
        with FakePlugin(self.bridge, supports=["play_conversation"], contract=1):
            self.call("POST", "/api/conversations/publish")
            f = self.game_file()
        self.assertEqual(list(f), ["contract", "conversations"])
        self.assertEqual(f["conversations"][0]["trigger"], {"kind": "manual"})

    def test_map_description_tiles_and_tour_flag(self):
        s, d = self.call("GET", "/api/map")
        self.assertEqual((s, d["ok"]), (200, False))
        # a missing map is drawn from the page (firststart.py; before 0.4.0: build_map.bat by hand)
        self.assertIn("Draw the map", d["message"])
        self.assertTrue(d["canDraw"])
        root = os.path.join(self.data, "map")
        os.makedirs(os.path.join(root, "tiles", "0"))
        with open(os.path.join(root, "map.json"), "w", encoding="utf-8") as fh:
            json.dump({"tileSize": 256, "width": 512, "height": 512, "toWorld": [2, 0, -512, 0, -2, 512],
                       "levels": [{"level": 0, "width": 256, "height": 256}, {"level": 1, "width": 512, "height": 512}]}, fh)
        with open(os.path.join(root, "tiles", "0", "0_0.jpg"), "wb") as fh:
            fh.write(b"\xff\xd8 not really a picture")
        d = self.call("GET", "/api/map")[1]
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["maps"][0]["levels"][0]["url"], "/map/tiles/0/{x}_{y}.jpg")
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/map/tiles/0/0_0.jpg", headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        self.assertEqual((r.status, r.getheader("Content-Type"), r.read()[:2]), (200, "image/jpeg", b"\xff\xd8"))
        c.request("GET", "/map/..%2F..%2Fsettings.json", headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 404)
        c.close()
        s, d = self.call("PUT", "/api/settings", {"tourSeen": True})
        self.assertEqual((s, d["settings"]["tourSeen"]), (200, True))
        self.assertTrue(self.call("GET", "/api/info")[1]["settings"]["tourSeen"])

