"""Somebody stands somewhere else, is to be seen or not, a camera of one's own (cutedit.py, CONTRACT.md 6y): what the changed files then
say, read back by the 3D stage. The scene is made up (scenefixture.py)."""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import cutedit as E  # noqa: E402
import cutscenes as C  # noqa: E402
import scenefixture as S  # noqa: E402
import stage  # noqa: E402
import stagefixture as X  # noqa: E402
import stagepose  # noqa: E402
from test_cutscenes import sound  # noqa: E402

FILES = X.Files()
DONOR = E.SceneFile(S.build(places=True, fades=True, cams=True)[".paseq"])
KLIFF, SOLDIER = {"id": S.KLIFF, "name": "Kliff"}, {"id": S.SOLDIER, "name": "NHM_Test_Soldiers_OneHandSword_6"}
WALK = FILES.FOLDER + "02_mission/cd_seq_walk_ing_00"
VIEW, END = {"p": [1, 2, 3], "r": [10, 350, 0], "fov": 30, "focus": 2}, {"p": [2, 2, 3], "r": [0, 20, 0], "fov": 20, "focus": 4}


def scene(files=None, poses=True, **how):
    f = files or S.build(**dict({"places": True, "cams": True}, **how))
    return E.Scene(f[".paseq"], f[".paseqc"], f[".pastage"], lambda n: DONOR if DONOR.class_id(n) is not None else None, stagepose.Poses(FILES) if poses else None)


def changed(*changes, **how): return scene(scene(**how).apply(list(changes)).files())


def curve(ks, t):
    """What the page makes of a curve (stage.js, StageKit.curve)."""
    if not ks: return 1.0
    if t <= ks[0][0]: return ks[0][1]
    for a, b in zip(ks, ks[1:]):
        if t < b[0]:
            n = b[0] - a[0]; x = (t - a[0]) / n
            if a[4] == 2: return a[1]
            if a[4] == 1: return a[1] + (b[1] - a[1]) * x
            return (2 * x**3 - 3 * x**2 + 1) * a[1] + (x**3 - 2 * x**2 + x) * 3 * a[3] * n + (3 * x**2 - 2 * x**3) * b[1] - (x**3 - x**2) * 3 * b[2] * n
    return ks[-1][1]


def part(s, name="SCENE_1"): return stage.Stage(s, FILES).part(s.of_part[name])
def spot(w, t): return [round(curve(k, t), 3) for k in w["place"]["p"]] + [round(curve(w["place"]["r"][1], t), 2)] if "p" in w["place"] else None
def who(p, name): return next(w for w in p["people"] if w["name"] == name)


class Places(unittest.TestCase):
    def test_for_a_while(self):
        old, s = part(scene()), changed({"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 6, "ahead": 1, "side": 2, "up": .5})
        sound(self, s)
        k, was = who(part(s), "Kliff"), who(old, "Kliff")
        # ahead is -z and their left is +x while they are not turned; their own change of place at 4 s stays one
        self.assertEqual([spot(k, t) for t in (1.9, 2, 3.9, 4, 5.9)], [[1, 0, 2, 0], [3, .5, 1, 0], [3, .5, 1, 0], [5, .5, 1, 90], [5, .5, 1, 90]])
        for t in (0, 1.9, 6, 9): self.assertEqual(spot(k, t), spot(was, t))
        self.assertEqual(spot(who(part(s), SOLDIER["name"]), 3), spot(who(old, SOLDIER["name"]), 3))
        self.assertEqual(spot(who(part(s, "SCENE_3"), "Kliff"), 1), spot(who(part(scene(), "SCENE_3"), "Kliff"), 1))

    def test_turned_about_where_they_stand(self):
        s = changed({"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 0, "to": 10, "turn": 90})
        k = who(part(s), "Kliff")
        self.assertEqual(spot(k, 1), [1, 0, 2, 90])
        self.assertEqual(spot(k, 5), [1, 0, 0, 180])                            # 2 m to the right before, so now 2 m that much turned
        s = changed({"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 5, "to": 10, "ahead": 1})   # now they look along -x
        self.assertEqual(spot(who(part(s), "Kliff"), 6), [2, 0, 2, 90])

    def test_a_curve_stays_the_same_curve(self):
        f = S.build(places=True, cams=True); s = scene(f)
        t = s._place_props(s.find_actor(KLIFF))["_position"]; seg = s.segments(t)[0]
        for kl, ks in s.keys(seg):                                          # walks along a bow for 4 s, with other keys for x than for z
            n = kl.get("_channelIndex") or 0
            s_ = [(0, 1, .5), (1.5, 4, -.2), (3.9, 2, 0)] if n == 0 else [(0, 2, 0), (2.5, 7, 1)] if n == 2 else [(0, 0, 0)]
            row = []
            for sec, v, d in s_:
                k = s.q.copy(ks[0]); k["_nodeId"] = s.new_id(); k["_startTimePiece"] = 3600 + int(sec * 3600); k["_value"] = float(v); k["_innerTangent"], k["_outerTangent"] = -d / 3, d / 3
                row.append(k)
            kl.set_items("_childNodeList", row)
        bow = s.files(); a = who(part(scene(bow)), "Kliff")
        b = who(part(scene(scene(bow).apply([{"op": "place", "who": KLIFF, "part": "SCENE_1", "from": .7, "to": 3.5, "turn": 35, "side": 1}]).files())), "Kliff")
        first = stagepose.placed(spot(a, .7)[:3], (0, 0, 0)); step = np.linalg.inv(first) @ stagepose.placed((1, 0, 0), (0, 35, 0)) @ first
        for sec in np.arange(.71, 3.48, .1):
            want = (np.append(spot(a, sec)[:3], 1) @ step)[:3]
            self.assertLess(np.abs(want - spot(b, sec)[:3]).max(), .012, sec)
        for sec in (.3, .68, 3.6): self.assertLess(np.abs(np.subtract(spot(a, sec), spot(b, sec))).max(), .005)

    def test_a_place_whose_only_key_comes_late(self):
        """The game has pieces with one key in their middle: it counts for the whole piece, so also for what is left of it."""
        s = scene(); t = s._place_props(s.find_actor(KLIFF))["_position"]; seg = s.segments(t)[0]
        for _kl, ks in s.keys(seg): ks[0]["_startTimePiece"] = 3600 + 3 * 3600
        s = scene(scene(s.files()).apply([{"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 1, "to": 2, "side": 1}]).files())
        self.assertEqual([spot(who(part(s), "Kliff"), t)[0] for t in (0, .9, 1, 1.9, 2, 3.5, 4)], [1, 1, 2, 2, 1, 1, 3])

    def test_a_movement_begins_where_they_now_stand(self):
        s = changed({"op": "move", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 4, "file": WALK}, {"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 1, "to": 9, "ahead": 3})
        sound(self, s)
        self.assertEqual(spot(who(part(s), "Kliff"), 2), [1, 0, -1, 0])

    def test_nobody_said_where(self):
        s = changed({"op": "place", "who": SOLDIER, "part": "SCENE_1", "from": 2, "to": 4, "side": 1}, places=False)
        sound(self, s)
        w = who(part(s), SOLDIER["name"])
        self.assertEqual([spot(w, t)[0] for t in (0, 1.9, 2, 3.9, 4, 9)], [0, 0, 1, 1, 0, 0])
        s = scene(poses=False).apply([{"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 4, "side": 1}])        # nothing known about bodies

    def test_with_more_time(self):
        s = changed({"op": "place", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 6, "side": 2}, {"op": "hold", "part": "SCENE_1", "at": 3, "seconds": 5})
        sound(self, s)
        self.assertEqual([spot(who(part(s), "Kliff"), t)[0] for t in (1.9, 2, 8.9, 9.1, 10.9, 11.1)], [1, 3, 3, 5, 5, 3])


class Seen(unittest.TestCase):
    def much(self, s, t, name="Kliff", p="SCENE_1"): return round(curve(who(part(s, p), name)["shown"], t), 2)

    def test_away_for_a_while(self):
        s = changed({"op": "show", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 6, "opacity": 0})
        sound(self, s)
        self.assertEqual([self.much(s, t) for t in (0, 1.9, 2, 5.9, 6, 9.9)], [1, 1, 0, 0, 1, 1])
        self.assertEqual(self.much(s, 1, p="SCENE_3"), 1)
        self.assertEqual(self.much(s, 3, SOLDIER["name"]), 1)
        x = next(t for t, up in s.event_tracks(E.OPACITY)); row = s.segments(x)
        self.assertEqual([d.get("_opacity", 1.0) for d in (q.child("_eventData") for q in row)], [1.0, 0.0, 1.0])       # as the game writes it

    def test_glides(self):
        s = changed({"op": "show", "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 6, "opacity": .25, "fade": 1})
        self.assertEqual([self.much(s, t) for t in (2, 2.5, 3, 4.9, 6)], [1, .62, .25, .25, 1])

    def test_where_the_game_fades_itself(self):
        name = SOLDIER["name"]; how = {"fades": True}
        self.assertEqual([self.much(scene(**how), t, name) for t in (1, 2.5, 4)], [0, .5, 1])
        s = changed({"op": "show", "who": SOLDIER, "part": "SCENE_1", "from": 0, "to": 2.5, "opacity": 1}, **how)
        sound(self, s)
        self.assertEqual([self.much(s, t, name) for t in (0, 2.4, 2.75, 4)], [1, 1, round(curve([[2, 0, 0, 0, 0], [3, 1, 0, 0, 2]], 2.75), 2), 1])
        s = changed({"op": "show", "who": SOLDIER, "part": "SCENE_1", "from": 1, "to": 10, "opacity": 0}, **how)
        self.assertEqual([self.much(s, t, name) for t in (0, 5, 9.9)], [0, 0, 0])


class Cameras(unittest.TestCase):
    def test_one_shot(self):
        old, s = part(scene()), changed({"op": "camera", "part": "SCENE_1", "from": 1, "to": 2.5, "view": VIEW})
        sound(self, s)
        p = part(s)
        self.assertEqual([(x["t"], x["d"]) for x in p["shots"]], [(0, 1), (1, 1.5), (2.5, .5), (3, 4)])
        c = p["cameras"][300]
        at = lambda c, t: [round(curve(k, t), 3) for k in c["p"] + c["r"]]
        self.assertEqual([at(c, t) for t in (.9, 1, 2.4, 2.5, 9)], [[0, 1, 5, 0, 0, 0], [1, 2, 3, 10, 350, 0], [1, 2, 3, 10, 350, 0], [0, 1, 5, 0, 0, 0], [0, 1, 5, 0, 0, 0]])
        self.assertEqual([x["fov"] for x in p["shots"]], [35, 30, 35, 30])
        self.assertEqual(part(s)["cameras"][301], old["cameras"][301])
        t = next(t for t, up in s.tracks() if t["_propertyName"] == "_focusDistance" and up[0]["_nameForEditor"] == "camera_1")
        self.assertEqual([round(x[1][0]["_value"], 1) for q in s.segments(t) for x in s.keys(q)], [3, 2, 3])

    def test_glides_the_short_way_round(self):
        s = changed({"op": "camera", "part": "SCENE_1", "from": 0, "to": 2, "view": VIEW, "end": END})
        sound(self, s)
        p = part(s); c = p["cameras"][300]
        self.assertEqual([round(curve(c["r"][1], t)) for t in (0, 1, 1.98)], [350, 365, 380])
        self.assertEqual(round(curve(p["shots"][0]["zoom"], 1.98)), 20)
        self.assertAlmostEqual(curve(c["p"][0], 1), 1.5, 1)

    def test_over_a_change_of_shots_and_a_camera_that_is_held(self):
        s = changed({"op": "camera", "part": "SCENE_1", "from": 2, "to": 8, "view": VIEW})
        sound(self, s)
        p = part(s)
        self.assertEqual([(x["t"], x["d"], x["cam"]) for x in p["shots"]], [(0, 2, 300), (2, 6, 300)])                 # then the player's own
        s = changed({"op": "camera", "part": "SCENE_1", "from": 4, "to": 4.8, "view": VIEW})
        self.assertEqual([(a["t"], a["d"]) for a in part(s)["cameras"][301]["attached"]], [(0, 4), (4.8, .2)])
        s = changed({"op": "camera", "part": "SCENE_1", "from": 8, "to": 9, "view": VIEW})                             # where the game shows the player's camera
        sound(self, s)
        self.assertEqual([(x["t"], x["d"]) for x in part(s)["shots"]][-1], (8, 1))

    def test_cannot_be(self):
        for bad in ({"to": 1.05}, {"to": 99}, {"view": {"p": [1, 2], "r": [0, 0, 0], "fov": 30}}, {"view": dict(VIEW, fov=0)}, {"view": None}, {"part": "SCENE_9"}):
            with self.assertRaises(E.CutError, msg=str(bad)): scene().apply([dict({"op": "camera", "part": "SCENE_1", "from": 1, "to": 2, "view": VIEW}, **bad)])
        for bad in ({"to": 2}, {"who": {"id": 1, "name": "Nobody"}}, {"part": "x"}):
            for op in ("place", "show"):
                with self.assertRaises(E.CutError, msg=str(bad)): scene().apply([dict({"op": op, "who": KLIFF, "part": "SCENE_1", "from": 2, "to": 3}, **bad)])


if __name__ == "__main__":
    unittest.main()
