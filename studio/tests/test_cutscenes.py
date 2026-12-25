"""Changing the game's cutscenes (cutedit.py, cutscenes.py, CONTRACT.md 6y), on a made-up scene (scenefixture.py). When the game is
installed, a few of its own scenes are changed too, in memory only."""
import json
import os
import random
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import cutedit as E  # noqa: E402
import cutscenes as C  # noqa: E402
import gamefiles  # noqa: E402
import gamefind  # noqa: E402
import packs  # noqa: E402
import recordings_install as inst  # noqa: E402
import scenefixture as X  # noqa: E402
import sceneio as S  # noqa: E402

DONOR = S.SceneFile(X.build(skips=True)[".paseq"])


def scene(files=None, donors=True):
    f = files or X.build()
    return E.Scene(f[".paseq"], f[".paseqc"], f[".pastage"], (lambda n: DONOR if DONOR.class_id(n) is not None else None) if donors else None)


def changed(changes, files=None):
    """(the scene read back from the changed files, the notes)"""
    s = scene(files).apply(changes)
    return scene(s.files()), s.notes


def moves(s, who):
    """The body clips of somebody: [(from, to, where in the movement at the start, speed)], seconds of the file."""
    out = []
    for t, up in s.event_tracks("GameBodyAnimationEventData"):
        if (s.actor_of(up)["_nameForEditor"]) == who:
            for x in s.segments(t):
                d = x.child("_eventData")
                out.append((E.start(x) / 3600, E.end(x) / 3600, d["_startOffset"] or 0, d.get("_playSpeed", 1.0)))
    return out


def content(row, t):
    a = next(x for x in row if x[0] <= t < x[1])
    return a[2] + (t - a[0]) * a[3]


def sound(self, s):
    """The two halves agree and nothing is numbered twice."""
    row = s.c.root.items("_timelineEventList")
    self.assertEqual([o["_key"] for o in row], [E.GAME_ID + i for i in range(len(row))])
    ids = [o["_nodeId"] for o in s.q.objects() if o["_nodeId"] and o.name.startswith("Timeline")]
    self.assertEqual(len(ids), len(set(ids)))
    self.assertLess(max(i for i in ids if i < 0x20000000), s.tree["_lastNodeId"])
    by = {o["_key"]: o for o in row}
    for t, _up in s.tracks():
        segs = s.segments(t)
        for a, b in zip(segs, segs[1:]): self.assertLessEqual(E.end(a), E.start(b), t["_eventDataMetaName"])
        for x in segs:
            for _kl, ks in s.keys(x):
                st = [E.start(k) for k in ks]
                self.assertEqual(st, sorted(st))
                self.assertTrue(not st or st[0] >= E.start(x) and st[-1] <= E.end(x))
            d = x.child("_eventData")
            if d is not None and d.name == "GameBodyAnimationEventData":
                g = by[x["_nodeId"]]
                self.assertEqual((E.start(g), g["_endTimePiece"] + 1), (E.start(x), E.end(x)))
                self.assertAlmostEqual(g["_startOffset"] or 0, d["_startOffset"] or 0, 4)
                self.assertEqual(d.child("_gamePlayDataEvent")["_key"], x["_nodeId"])
    for p in s.parts:
        self.assertEqual((E.start(p["game"]), p["game"]["_endTimePiece"] + 1), (p["a"], p["b"]))
        self.assertEqual((E.start(p["section"]), E.end(p["section"])), (p["a"], p["b"]))


class Changes(unittest.TestCase):
    def test_reads_back_the_same(self):
        f = X.build()
        s = scene(f).files()
        self.assertEqual({k: s[k] == f[k] for k in f}, dict.fromkeys(f, True))

    def test_what_is_in_it(self):
        s = scene()
        d = s.describe(1)
        p = d["parts"][0]
        self.assertEqual((d["total"], d["length"], p["name"]), (2, 10.0, "SCENE_1"))
        self.assertEqual([(x["t"], x["d"], x["camera"], x["lens"]) for x in p["shots"]],
                         [(0, 3, "camera_1", "Fov_35_Medium"), (3, 4, "camera_2", "Fov_30_Bust"), (7, 3, "camera_1", "Fov_35_Medium")])
        self.assertEqual([(x["t"], x["breath"]) for x in p["lines"]], [(2, False), (6, False), (8, True)])
        self.assertEqual(p["next"], {"part": "PLAY_2", "can": True})
        self.assertTrue(s.describe(2)["parts"][0]["battle"])
        self.assertEqual(d["chain"], s.describe(2)["chain"])
        self.assertEqual([(x["name"], x["cutscene"], x["length"], x["until"]) for x in d["chain"]],
                         [("PLAY_0", 0, 1, ""), ("SCENE_1", 1, 10, ""), ("PLAY_2", 0, 1, "kill"), ("SCENE_3", 2, 4, "")])
        self.assertEqual(d["chain"][1]["first"], p["lines"][0]["key"])
        with self.assertRaises(E.CutError): s.describe(3)

    def test_cut(self):
        s, _ = changed([{"op": "cut", "part": "SCENE_1", "from": 2, "to": 4}, {"op": "cut", "part": "SCENE_1", "from": 3.5, "to": 5}, {"op": "cut", "part": "SCENE_1", "from": 9, "to": 10}])
        self.assertEqual(s.describe(1)["parts"][0]["cuts"], [[2, 5], [9, 10]])
        self.assertEqual(s.parts[-1]["b"], scene().parts[-1]["b"])
        s, _ = changed([{"op": "cut", "part": "SCENE_1", "from": 1, "to": 2}], X.build(skips=True))       # next to one the game has
        self.assertEqual(s.describe(1)["parts"][0]["cuts"], [[1, 2], [8, 8.5]])
        with self.assertRaises(E.CutError): scene().apply([{"op": "cut", "part": "SCENE_1", "from": 2, "to": 99}])
        with self.assertRaises(E.CutError): scene(donors=False).apply([{"op": "cut", "part": "SCENE_1", "from": 2, "to": 3}])

    def test_hold(self):
        old = scene()
        for at, more in ((4.0, 3.0), (4.0, 1.5), (3.0, 2.0), (2.0, 7.5), (0.4, 3.0), (9.9, 2.0)):
            s, _ = changed([{"op": "hold", "part": "SCENE_1", "at": at, "seconds": more}])
            sound(self, s)
            self.assertAlmostEqual((s.parts[-1]["b"] - old.parts[-1]["b"]) / 3600, more)
            self.assertAlmostEqual((s.parts[1]["b"] - s.parts[1]["a"]) / 3600, 10 + more)
            a, b = moves(old, "Kliff"), moves(s, "Kliff")
            for x in (0.1, at - 0.05, at + 0.01, 9.95):                       # outside the added time everybody does what they did
                if 0 < x < 10: self.assertAlmostEqual(content(a, 1 + x), content(b, 1 + x + (more if x >= at else 0)), 3, "%s %s %s" % (at, more, x))
            for x, y in zip(b, b[1:]):
                if y[0] < 11 + more: self.assertEqual(x[1], y[0])            # no gap
                self.assertLessEqual(y[2], 1 + 0.5 * 10)
            self.assertTrue(all(x[3] == 0.5 for x in b[:-1]))                 # never slower than it was
            self.assertEqual(len(moves(s, "NHM_Test_Soldiers_OneHandSword_6")), 1)     # what loops just goes on
            self.assertEqual([round(x["t"], 2) for x in s.describe(1)["parts"][0]["lines"]], [round(t + (more if t >= at else 0), 2) for t in (2, 6, 8)])

    def test_hold_at_a_line(self):
        s, _ = changed([{"op": "hold", "part": "SCENE_1", "at": 5.5, "seconds": 4}])
        lips = [(E.start(x) / 3600 - 1, E.end(x) / 3600 - 1, x.child("_eventData")["_startOffset"] or 0) for t, _u in s.event_tracks("GameFaceAnimationEventData") for x in s.segments(t)]
        self.assertEqual(lips, [(2, 6, 0), (9.5, 13, 3.5)])                   # the second line keeps its lips
        d = s.describe(1)["parts"][0]
        self.assertEqual([(x["t"], x["d"]) for x in d["shots"]], [(0, 3), (3, 8), (11, 3)])

    def test_hold_where_the_camera_jumps(self):
        s, _ = changed([{"op": "hold", "part": "SCENE_1", "at": 5, "seconds": 2}])
        cam = s.cameras()[300]
        t = next(t for t, up in s.tracks() if t["_propertyName"] == "_position" and cam in up)
        keys = [(round(E.start(k) / 3600 - 1, 3), k["_value"]) for _kl, ks in s.keys(s.segments(t)[0]) for k in ks]
        self.assertEqual(keys, [(0, 0), (4.983, 5), (6.983, 5), (7, 50), (12, 60)])

    def test_two_holds_and_a_cut(self):
        s, notes = changed([{"op": "hold", "part": "SCENE_1", "at": 4, "seconds": 1}, {"op": "cut", "part": "SCENE_1", "from": 6, "to": 7},
                            {"op": "hold", "part": "SCENE_1", "at": 2, "seconds": 2}, {"op": "hold", "part": "SCENE_1", "at": 6.5, "seconds": 1}])
        sound(self, s)
        self.assertEqual(s.describe(1)["parts"][0]["cuts"], [[9, 11]])
        self.assertEqual(len(notes), 1)
        self.assertEqual(s.describe(1)["length"], 14)
        with self.assertRaises(E.CutError): scene().apply([{"op": "hold", "part": "SCENE_1", "at": 4, "seconds": 0}])

    def test_shots(self):
        p = scene().describe(1)["parts"][0]
        a, b, c = [x["ref"] for x in p["shots"]]
        s, _ = changed([{"op": "shot", "shot": b, "start": 4.5}])
        self.assertEqual([(x["t"], x["d"]) for x in s.describe(1)["parts"][0]["shots"]], [(0, 4.5), (4.5, 2.5), (7, 3)])
        s, _ = changed([{"op": "shot", "shot": c, "lens": "Fov_20_CloseUp"}])
        sound(self, s)
        self.assertEqual([x["lens"] for x in s.describe(1)["parts"][0]["shots"]], ["Fov_35_Medium", "Fov_30_Bust", "Fov_20_CloseUp"])
        s, _ = changed([{"op": "shot", "shot": b, "picture": c}])
        sound(self, s)
        self.assertEqual([x["camera"] for x in s.describe(1)["parts"][0]["shots"]], ["camera_1"] * 3)
        cam = s.cameras()[300]
        t = next(t for t, up in s.tracks() if t["_propertyName"] == "_position" and cam in up)
        at = lambda sec: next(s._value_at(ks, 3600 + int(sec * 3600))["_value"] for x in s.segments(t, 3600 + int(sec * 3600), 3601 + int(sec * 3600)) for _kl, ks in s.keys(x))
        old = scene()
        t0 = next(t for t, up in old.tracks() if t["_propertyName"] == "_position" and old.cameras()[300] in up)
        was = lambda sec: next(old._value_at(ks, 3600 + int(sec * 3600))["_value"] for x in old.segments(t0) for _kl, ks in old.keys(x))
        for x in (0.5, 2.9, 7.5, 9.0): self.assertAlmostEqual(at(x), was(x), 3)              # its own shots are as they were
        for x in (3.0, 4.5, 5.9): self.assertAlmostEqual(at(x), was(x + 4), 1)                # the shot shows the other one's picture
        with self.assertRaises(E.CutError): scene().apply([{"op": "shot", "shot": b, "start": 8}])
        with self.assertRaises(E.CutError): scene().apply([{"op": "shot", "shot": b, "lens": "Fish eye"}])

    def test_faces(self):
        who = {x["label"] if "label" in x else x["name"]: x["ref"] for x in scene().describe(1)["parts"][0]["people"]}
        for files in (X.build(), X.build(emotions=False)):
            s, _ = changed([{"op": "face", "who": who["Kliff"], "part": "SCENE_1", "from": 2, "to": 3, "emotion": "Rage", "strength": 0.5},
                            {"op": "face", "who": who["NHM_Test_Soldiers_OneHandSword_6"], "part": "SCENE_1", "from": 0, "to": 5, "emotion": "Fear"}], files)
            sound(self, s)
            k, w = s.describe(1)["parts"][0]["people"]
            got = [(x["t"], x["d"], x["emotion"], x["strength"]) for x in k["faces"]]
            self.assertEqual(got, [(1, 1, "Worry", 1), (2, 1, "Rage", .5), (3, 1, "Worry", 1)] if files[".paseq"] == X.build()[".paseq"] else [(2, 1, "Rage", .5)])
            self.assertEqual([(x["t"], x["emotion"]) for x in w["faces"]], [(0, "Fear")])
            a = s.find_actor(who["Kliff"])
            self.assertEqual(sorted(a["_updateOrderList"]), list(range(len(a.items("_childNodeList")))))
        with self.assertRaises(E.CutError): scene().apply([{"op": "face", "who": {"id": 1, "name": "Nobody"}, "part": "SCENE_1", "from": 0, "to": 1, "emotion": "Rage"}])

    def test_lines(self):
        one, two, _ = [x["ref"] for x in scene().describe(1)["parts"][0]["lines"]]
        s, _ = changed([{"op": "line", "line": one, "off": True}])
        self.assertEqual([x["t"] for x in s.describe(1)["parts"][0]["lines"]], [6, 8])
        s, _ = changed([{"op": "line", "line": two, "move": -0.5}])
        sound(self, s)
        self.assertEqual([x["t"] for x in s.describe(1)["parts"][0]["lines"]], [2, 5.5, 8])
        with self.assertRaises(E.CutError): scene().apply([{"op": "line", "line": two, "move": -4.5}])
        with self.assertRaises(E.CutError): scene().apply([{"op": "line", "line": two, "move": 9}])

    def test_next(self):
        s, notes = changed([{"op": "next", "part": "SCENE_1", "to": "SCENE_3"}])
        self.assertEqual(s.follows(s.of_part["SCENE_1"])["part"], "SCENE_3")
        self.assertIn("Timeline.branch(SCENE_3)", s.of_part["SCENE_1"]["game"]["_tagList"])
        self.assertEqual(s.follows(s.of_part["SCENE_3"]), {"part": "Terminate", "can": True})
        self.assertEqual(len(notes), 1)
        with self.assertRaises(E.CutError): scene().apply([{"op": "next", "part": "PLAY_2", "to": "SCENE_1"}])     # not an "it has ended" rule

    def test_after_an_update_of_the_game(self):
        """The game renumbered everything and all came 0.4 s later: the same list still finds its places."""
        p = scene().describe(1)["parts"][0]
        ch = [{"op": "shot", "shot": p["shots"][1]["ref"], "lens": "Fov_50_Wide"}, {"op": "line", "line": p["lines"][1]["ref"], "off": True},
              {"op": "face", "who": p["people"][0]["ref"], "part": "SCENE_1", "from": 5, "to": 6, "emotion": "sadness"}, {"op": "hold", "part": "SCENE_1", "at": 9, "seconds": 1}]
        s, _ = changed(ch, X.build(ids=900, late=0.4))
        sound(self, s)
        d = s.describe(1)["parts"][0]
        self.assertEqual([x["lens"] for x in d["shots"]], ["Fov_35_Medium", "Fov_50_Wide", "Fov_35_Medium"])
        self.assertNotIn("test_0100_player_00002", [x["key"] for x in d["lines"]])
        with self.assertRaises(E.CutError) as x: scene(X.build(without_line=True)).apply(ch)
        self.assertIn("not in the game's cutscene any more", str(x.exception))

    def test_not_understood(self):
        for bad in ([{"op": "dance"}], [{"op": "cut", "part": "SCENE_1"}], [{"op": "hold", "part": "SCENE_9", "at": 1, "seconds": 1}], [{"op": "cut", "part": "SCENE_1", "from": "x", "to": 2}]):
            with self.assertRaises(E.CutError): scene().apply(bad)
        with self.assertRaises(E.CutError): E.Scene(b"nothing", b"at all")


class Unpacking(unittest.TestCase):
    def test_lz4_in_plain_python(self):
        packed = bytes([0x40]) + b"abcd" + b"\4\0" + bytes([0x0F]) + b"\1\0" + bytes([3]) + bytes([0x50]) + b"12345"
        real = sys.modules.get("lz4.block"), sys.modules.get("lz4")
        sys.modules["lz4"] = sys.modules["lz4.block"] = None
        try:
            self.assertEqual(gamefiles.lz4_block(packed, 35), b"abcdabcd" + b"d" * 22 + b"12345")
            with self.assertRaises(ValueError): gamefiles.lz4_block(packed, 34)
            with self.assertRaises(ValueError): gamefiles.lz4_block(b"\0\7\0", 4)
        finally:
            for k, v in zip(("lz4.block", "lz4"), real):
                if v is None: sys.modules.pop(k, None)
                else: sys.modules[k] = v


class Err(Exception):
    def __init__(self, status, message): super().__init__(message); self.status, self.message = status, message


class Workshop(unittest.TestCase):
    """The API with the scene coming from a made-up game."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cutscenes-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.mods = os.path.join(self.d, "mods")
        os.makedirs(self.mods)
        self.running, self.now = False, X.build()
        rec = types.SimpleNamespace(options=lambda: {"modsDir": self.mods}, is_game_running=lambda: self.running)
        words = {"test_0100_player_00001": dict(id=5, text="Hello there.", speaker="Kliff", voice="kliff", durMs=1500)}
        self.app = types.SimpleNamespace(data_dir=self.d, settings={"gameDir": ""}, recordings=rec, db=types.SimpleNamespace(find_key=words.get), library=packs.Library(self.d))
        self.c = C.Cutscenes(self.app, Err)
        base = "sequencer/binary__/stageseq/quest/" + X.SCENE

        def files(name):
            if name != X.SCENE: raise C.CutscenesError("The game has no scene “%s”." % name)
            return dict(self.now), {e: base + e for e in self.now}
        self.c.game.files = files
        self.c.game.donor = lambda n: DONOR if DONOR.class_id(n) is not None else None
        self.id = X.SCENE + "#1"

    def call(self, method, path, q=None, body=None): return self.c.route(method, "/api/cutscenes" + path, q or {}, body)
    def put(self, changes, **more): return self.call("PUT", "/scene", {"id": self.id}, dict(changes=changes, **more))
    def state(self): return {x["id"]: x["state"] for x in self.call("GET", "")["cutscenes"]}

    def files(self):
        return sorted(os.path.relpath(os.path.join(f, n), self.mods).replace(os.sep, "/") for f, _d, ns in os.walk(self.mods) for n in ns)

    def test_page(self):
        d = self.call("GET", "/scene", {"id": self.id})
        p = d["cutscene"]["parts"][0]
        self.assertEqual((p["lines"][0]["text"], p["lines"][0]["said"], p["people"][0]["label"]), ("Hello there.", 1.5, "Kliff"))
        self.assertEqual(p["people"][1]["label"], "Test Soldiers One Hand Sword 6")
        with mock.patch.object(C, "char_names", lambda: {77: "Test Bandit"}):                    # what the game calls them comes before that
            self.assertEqual(self.call("GET", "/scene", {"id": self.id})["cutscene"]["parts"][0]["people"][1]["label"], "Test Bandit")
        self.assertEqual((C.char_names()[1000310], C.char_names()[1000903]), ("Awakened Lucian Bastier", "Lucian Bastier"))
        self.assertEqual((d["changes"], d["gameChanged"]), ([], False))
        for bad in ("nix", X.SCENE + "#7", "../../x", ""):
            with self.assertRaises(Err): self.call("GET", "/scene", {"id": bad})

    def test_keep_install_and_take_back(self):
        cut = {"op": "cut", "part": "SCENE_1", "from": 1, "to": 2, "junk": 1}
        r = self.put([cut])
        self.assertEqual(r["changes"], [{"op": "cut", "part": "SCENE_1", "from": 1.0, "to": 2.0}])
        self.assertEqual(self.state(), {self.id: "waiting"})
        self.running = True
        with self.assertRaises(Err) as x: self.call("POST", "/install")
        self.assertEqual((x.exception.status, self.files()), (409, []))
        self.running = False
        r = self.call("POST", "/install")
        self.assertIn("press Mount", r["message"])
        self.assertIn("tick", r["message"])
        base = C.MOD + "/files/sequencer/binary__/stageseq/quest/" + X.SCENE
        self.assertEqual(self.files(), sorted([C.MOD + "/mod.json", base + ".paseq"]))             # a cut is in one file only
        self.assertEqual(self.state(), {self.id: "installed"})
        self.put([dict(cut, to=3)])
        self.assertEqual(self.state(), {self.id: "waiting"})
        self.put([cut, {"op": "hold", "part": "SCENE_1", "at": 5, "seconds": 2}])
        self.assertNotIn("tick", self.call("POST", "/install")["message"])
        self.assertEqual(len(self.files()), 3)
        self.put([cut], on=False)
        self.assertEqual(self.state(), {self.id: "off"})
        self.call("POST", "/install")
        self.assertEqual(self.files(), [C.MOD + "/mod.json"])
        self.call("DELETE", "/scene", {"id": self.id})
        self.assertEqual(self.state(), {})

    def test_the_whole_thing_switched_off(self):
        cut = {"op": "cut", "part": "SCENE_1", "from": 1.0, "to": 2.0}
        self.put([cut])
        self.call("POST", "/install")
        d = self.call("GET", "")
        self.assertEqual((d["on"], d["canPlay"], d["inMods"]), (True, True, 1))
        self.app.settings["cutscenes"] = False
        d = self.call("GET", "")
        self.assertEqual((d["on"], d["canPlay"], d["inMods"], self.state()), (False, False, 1, {self.id: "off"}))
        with self.assertRaises(Err) as x: self.call("POST", "/play", {}, {"id": self.id})
        self.assertIn("switched off", x.exception.message)
        self.call("POST", "/install")
        self.assertEqual(self.files(), [C.MOD + "/mod.json"])
        self.assertEqual(self.call("GET", "/scene", {"id": self.id})["changes"], [cut])          # nothing is lost
        self.app.settings["cutscenes"] = True
        self.assertEqual(self.state(), {self.id: "waiting"})

    def test_two_cutscenes_of_one_scene(self):
        self.put([{"op": "cut", "part": "SCENE_1", "from": 1, "to": 2}])
        with self.assertRaises(Err): self.call("PUT", "/scene", {"id": X.SCENE + "#2"}, {"changes": [{"op": "cut", "part": "SCENE_1", "from": 1, "to": 2}]})
        self.call("PUT", "/scene", {"id": X.SCENE + "#2"}, {"changes": [{"op": "hold", "part": "SCENE_3", "at": 1, "seconds": 2}]})
        self.call("POST", "/install")
        made = {".pastage": b""}
        for e in (".paseq", ".paseqc"):
            with open(os.path.join(self.mods, C.MOD, "files", "sequencer", "binary__", "stageseq", "quest", X.SCENE + e), "rb") as f: made[e] = f.read()
        s = scene(made)
        self.assertEqual((s.describe(1)["parts"][0]["cuts"], s.describe(2)["length"]), ([[1, 2]], 6))

    def test_the_game_is_updated(self):
        two = self.call("GET", "/scene", {"id": self.id})["cutscene"]["parts"][0]["lines"][1]["ref"]
        self.put([{"op": "line", "line": two, "off": True}])
        self.call("POST", "/install")
        self.now = X.build(ids=500, late=0.3)
        self.assertEqual(self.state(), {self.id: "changed"})
        self.assertTrue(self.call("GET", "/scene", {"id": self.id})["gameChanged"])
        self.call("POST", "/install")
        self.assertEqual(self.state(), {self.id: "installed"})
        self.now = X.build(without_line=True)
        st = self.call("GET", "")
        self.assertEqual(st["cutscenes"][0]["state"], "broken")
        self.assertIn("not in the game's cutscene", st["cutscenes"][0]["problem"])
        r = self.call("POST", "/install")                              # the scene is the game's own again
        self.assertEqual(self.files(), [C.MOD + "/mod.json"])
        self.assertIn("do not fit", r["message"])

    def test_check_says_which_one(self):
        ok, bad = {"op": "cut", "part": "SCENE_1", "from": 1, "to": 2}, {"op": "cut", "part": "SCENE_1", "from": 1, "to": 200}
        r = self.call("POST", "/check", body={"id": self.id, "changes": [ok, bad]})
        self.assertEqual(r["bad"], [1])
        self.assertIn("outside the part", r["problem"])
        for wrong in ("x", [{"op": "cut"}], [{"op": "hold", "part": "SCENE_1", "at": 1, "seconds": 999}], [{}]):
            with self.assertRaises(Err): self.call("POST", "/check", body={"id": self.id, "changes": wrong})

    def test_strict_keeps_only_what_fits(self):
        bad = {"op": "cut", "part": "SCENE_1", "from": 1, "to": 200}
        with self.assertRaises(Err): self.put([bad], strict=True)
        self.assertEqual(self.state(), {})
        self.put([bad])                                                 # without it the list is kept as it is, and says so
        self.assertEqual(self.state(), {self.id: "broken"})

    CUT = {"op": "cut", "part": "SCENE_1", "from": 1.0, "to": 2.0}
    HOLD = {"op": "hold", "part": "SCENE_1", "at": 5.0, "seconds": 2.0}

    def show(self, pack=""): return self.call("GET", "/scene", {"id": self.id, "pack": pack})
    def in_pack(self, pid): return self.app.library.get(pid)["cutscenes"]

    def test_a_change_is_in_a_pack(self):
        lib = self.app.library
        d = self.show()
        self.assertEqual((d["pack"], d["saved"], d["others"], d["packOn"]), ("my_lines", None, [], True))         # (there is no pack yet)
        d = self.put([self.CUT])
        self.assertEqual((d["pack"], d["on"], d["packOn"], bool(d["saved"])), ("my_lines", True, True, True))     # without a choice: My lines
        self.assertEqual([(x["id"], x["changes"]) for x in self.in_pack("my_lines")], [(self.id, [self.CUT])])
        lib.create_pack("Drama")
        d = self.put([self.HOLD], pack="drama")
        self.assertEqual((d["pack"], d["changes"], [(x["pack"], x["name"], x["changes"]) for x in d["others"]]), ("drama", [self.HOLD], [("my_lines", "My lines", [self.CUT])]))
        self.assertEqual(self.show("drama")["changes"], [self.HOLD])
        self.assertEqual(self.show("my_lines")["changes"], [self.CUT])
        self.assertEqual((self.show("nowhere")["changes"], self.show("nowhere")["pack"]), ([], "nowhere"))
        with self.assertRaises(Err): self.put([self.CUT], pack="nowhere")
        row = lambda: [(x["pack"], x["state"], x["changes"]) for x in self.call("GET", "")["cutscenes"]]
        self.call("POST", "/install")                                                      # both are in the game's files
        self.assertEqual(row(), [("my_lines", "installed", 1), ("drama", "installed", 1)])
        with open(os.path.join(self.mods, C.MOD, "files", "sequencer", "binary__", "stageseq", "quest", X.SCENE + ".paseq"), "rb") as f: both = f.read()
        lib.set_on("drama", False)                                                         # a pack that is off changes nothing
        self.assertEqual(row(), [("my_lines", "waiting", 1), ("drama", "packOff", 1)])
        self.call("POST", "/install")
        with open(os.path.join(self.mods, C.MOD, "files", "sequencer", "binary__", "stageseq", "quest", X.SCENE + ".paseq"), "rb") as f: self.assertNotEqual(f.read(), both)
        self.assertEqual(self.call("DELETE", "/scene", {"id": self.id, "pack": "drama"})["changes"], [])
        self.assertEqual((row(), self.in_pack("drama")), ([("my_lines", "installed", 1)], []))

    def test_together_with_another_pack(self):
        self.put([self.CUT])
        self.app.library.create_pack("Drama")
        with self.assertRaises(Err): self.put([{"op": "hold", "part": "SCENE_1", "at": 1.5, "seconds": 2}, dict(self.CUT, to=200)], pack="drama", strict=True)
        self.assertEqual(self.in_pack("drama"), [])
        self.put([self.HOLD], pack="drama", strict=True)
        self.assertEqual(len(self.in_pack("drama")), 1)

    def test_into_another_pack(self):
        self.put([self.CUT])
        self.app.library.create_pack("Drama")
        d = self.call("POST", "/move", body={"id": self.id, "from": "my_lines", "to": "drama"})
        self.assertEqual((d["pack"], d["changes"], d["others"], self.in_pack("my_lines")), ("drama", [self.CUT], [], []))
        self.put([self.HOLD], pack="my_lines")
        d = self.call("POST", "/move", body={"id": self.id, "from": "my_lines", "to": "drama"})                    # after those that are there
        self.assertEqual((d["changes"], self.in_pack("my_lines")), ([self.CUT, self.HOLD], []))
        with self.assertRaises(Err): self.call("POST", "/move", body={"id": self.id, "from": "drama", "to": "nowhere"})
        self.assertEqual(self.show("drama")["changes"], [self.CUT, self.HOLD])                                      # nothing is lost by it

    def test_a_pack_that_cannot_be_changed(self):
        theirs = os.path.join(self.d, "mod", "packs"); os.makedirs(os.path.join(theirs, "original"))
        with open(os.path.join(theirs, "original", "pack.json"), "w") as f: json.dump({"name": "Original", "cutscenes": [{"id": self.id, "on": True, "changes": [self.CUT]}]}, f)
        self.app.library = packs.Library(self.d, mod_dir=lambda: theirs)
        d = self.show()
        self.assertEqual((d["pack"], d["changes"], d["others"][0]["readOnly"], d["others"][0]["changes"]), ("my_lines", [], True, [self.CUT]))
        self.assertEqual([x["state"] for x in self.call("GET", "")["cutscenes"]], ["waiting"])
        with self.assertRaises(Err): self.put([self.HOLD], pack="original")
        with self.assertRaises(Err): self.call("POST", "/move", body={"id": self.id, "from": "original", "to": "my_lines"})
        self.assertEqual(self.in_pack("original")[0]["changes"], [self.CUT])
        self.assertEqual(self.show()["changes"], [])                                       # and nothing was copied

    def test_changes_from_before_there_were_packs(self):
        with open(os.path.join(self.d, "cutscenes.json"), "w") as f: json.dump({"version": 1, "cutscenes": {self.id: {"on": True, "changes": [self.CUT], "saved": "2026-12-25 01:00", "basis": "abc"}}}, f)
        self.assertEqual((self.show()["changes"], self.show()["gameChanged"]), ([self.CUT], True))
        self.assertEqual([(x["id"], x["saved"]) for x in self.in_pack("my_lines")], [(self.id, "2026-12-25 01:00")])
        self.assertEqual([x["state"] for x in C.Cutscenes(self.app, Err).route("GET", "/api/cutscenes", {}, None)["cutscenes"]], ["broken"])
        self.put([])
        c = C.Cutscenes(self.app, Err)                                                     # once only
        self.assertEqual(c.entries(), [])

    def test_people_and_camera(self):
        who, view = {"id": 77, "name": "x", "junk": 1}, {"p": [1, 2, 3], "r": [0, 90, 0], "fov": 40, "junk": 1}
        base = {"part": "SCENE_1", "from": 1, "to": 2}
        keep = lambda c: self.c.clean([dict(base, **c)])
        self.assertEqual(keep({"op": "place", "who": who, "ahead": 1.23456, "side": 0, "turn": "x" and 90}), [{"op": "place", "who": {"id": 77, "name": "x"}, "part": "SCENE_1", "from": 1, "to": 2, "ahead": 1.235, "turn": 90}])
        self.assertEqual(keep({"op": "place", "who": who, "ahead": 0}), [])                # nobody is moved
        self.assertEqual(keep({"op": "show", "who": who, "opacity": 0.5, "fade": 0}), [{"op": "show", "who": {"id": 77, "name": "x"}, "part": "SCENE_1", "from": 1, "to": 2, "opacity": 0.5}])
        self.assertEqual(keep({"op": "camera", "view": view, "end": dict(view, focus=2)}), [{"op": "camera", "part": "SCENE_1", "from": 1, "to": 2, "view": {"p": [1, 2, 3], "r": [0, 90, 0], "fov": 40}, "end": {"p": [1, 2, 3], "r": [0, 90, 0], "fov": 40, "focus": 2}}])
        for bad in ({"op": "place", "who": who, "ahead": float("nan")}, {"op": "place", "who": 5, "ahead": 1}, {"op": "show", "who": who, "opacity": 2}, {"op": "show", "who": who, "opacity": "x"},
                    {"op": "camera", "view": dict(view, fov=0)}, {"op": "camera", "view": dict(view, p=[1, 2])}, {"op": "camera"}, {"op": "camera", "view": dict(view, r=[1, 2, float("inf")])}):
            with self.assertRaises(C.CutscenesError, msg=str(bad)): keep(bad)

    def test_nothing_known_yet(self):
        c = C.Cutscenes(self.app, Err)                                  # the real reader without a game folder
        self.assertEqual(c.route("GET", "/api/cutscenes", {}, None)["cutscenes"], [])
        with self.assertRaises(Err): c.route("GET", "/api/cutscenes/scene", {"id": self.id}, None)
        with open(c.path, "w") as f: f.write("{broken")
        c = C.Cutscenes(self.app, Err)
        with self.assertRaises(Err): c.route("PUT", "/api/cutscenes/scene", {"id": self.id}, {"changes": []})


@unittest.skipUnless(gamefind.find_game_dir()[0], "the game is not installed")
class RealScenes(unittest.TestCase):
    def test_a_few_of_the_games_own(self):
        g = C.GameScenes(lambda: gamefind.find_game_dir()[0])
        keys = ["cd_seq_quest_bloodcoronation_3350_dlc", "cd_seq_quest_bloodcoronation_2500_dlc"]
        with open(os.path.join(os.path.dirname(os.path.dirname(HERE)), "data", "scenes.json"), encoding="utf-8") as f: known = {s["key"]: len(s["cuts"]) for s in json.load(f)["scenes"] if s.get("cuts")}
        keys += random.Random(3).sample(sorted(known), 4)
        for k in keys:
            if k not in g.index(): continue
            f, _paths = g.files(k)
            s = E.Scene(f[".paseq"], f[".paseqc"], f.get(".pastage", b""), g.donor)
            self.assertEqual(s.files(), dict({".pastage": b""}, **f), k)
            self.assertEqual(len(s.cutscenes), known[k], k)
            p = s.describe(1)["parts"][0]
            n = p["length"]
            t = E.Scene(f[".paseq"], f[".paseqc"], f.get(".pastage", b""), g.donor).apply([{"op": "cut", "part": p["name"], "from": n * .1, "to": n * .2}, {"op": "hold", "part": p["name"], "at": n * .5, "seconds": 2}])
            made = t.files()
            again = E.Scene(made[".paseq"], made[".paseqc"], made[".pastage"])
            self.assertAlmostEqual((again.parts[-1]["b"] - s.parts[-1]["b"]) / 3600, 2, 2, k)


if __name__ == "__main__":
    unittest.main()
