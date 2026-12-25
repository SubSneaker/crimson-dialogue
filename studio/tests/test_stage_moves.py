"""Another movement for somebody in a cutscene, and where people stand when time is added (cutedit.py, stagepose.py); the calls of the
3D stage (stage.py, CONTRACT.md 6z). The scene, the bodies and the animations are made up (scenefixture.py, stagefixture.py)."""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import cutedit as E  # noqa: E402
import cutscenes as C  # noqa: E402
import scenefixture as S  # noqa: E402
import packs  # noqa: E402
import stage  # noqa: E402
import stagefixture as X  # noqa: E402
import stageown  # noqa: E402
import stagepose  # noqa: E402
from test_cutscenes import DONOR, Err, moves, sound  # noqa: E402

FILES = X.Files()
with open(os.path.join(os.path.dirname(HERE), "triggers.json"), encoding="utf-8") as _f: SPEC = json.load(_f)
WALK, STILL = FILES.FOLDER + "02_mission/cd_seq_walk_ing_00", FILES.FOLDER + "cd_phm_basic_00_00_nor_std_idle_00"
KLIFF, SOLDIER = {"id": S.KLIFF, "name": "Kliff"}, {"id": S.SOLDIER, "name": "NHM_Test_Soldiers_OneHandSword_6"}


def scene(files=None, poses=None):
    f = files or S.build(places=True)
    return E.Scene(f[".paseq"], f[".paseqc"], f[".pastage"], lambda n: DONOR if DONOR.class_id(n) is not None else None, poses or stagepose.Poses(FILES))


def changed(changes, poses=None):
    s = scene(poses=poses).apply(changes)
    return scene(s.files(), poses), s


def clips(s, who): return [(E.start(x) / 3600 - 1, E.end(x) / 3600 - 1, E._file(x.child("_eventData")).rpartition("/")[2]) for t, up in s.event_tracks(E.BODY) if s.actor_of(up)["_nodeId"] == who["id"] for x in s.segments(t)]


def ground(s, who, sec):
    """Where somebody stands (x, z) `sec` seconds into SCENE_1, and which way they are turned."""
    p, r = stagepose.back(s._stands(s.find_actor(who), 3600 + int(sec * 3600)))
    return np.array([p[0], p[2]]), r[1] % 360


def move(who=KLIFF, a=2.0, b=3.5, file=STILL, **more): return dict({"op": "move", "who": who, "part": "SCENE_1", "from": a, "to": b, "file": file}, **more)


class Movements(unittest.TestCase):
    def close(self, a, b, d=.02):
        self.assertLess(float(np.linalg.norm(a[0] - b[0])), d, (a, b)); self.assertLess(min(abs(a[1] - b[1]), 360 - abs(a[1] - b[1])), 1.5, (a, b))

    def test_in_the_middle(self):
        old = scene(); s, _ = changed([move()])
        sound(self, s)
        self.assertEqual(clips(s, KLIFF)[:3], [(0, 2, "kliff_talk"), (2, 3.5, "cd_phm_basic_00_00_nor_std_idle_00"), (3.5, 10, "kliff_talk")])
        self.assertEqual(clips(s, SOLDIER), clips(old, SOLDIER))
        for sec in (.5, 1.9, 2.0, 3.0, 3.6, 5.0, 9.9): self.close(ground(s, KLIFF, sec), ground(old, KLIFF, sec))
        x = [r for r in moves(s, "Kliff")][:3]
        self.assertAlmostEqual(x[2][2], 1 + 3.5 * .5, 3)                      # afterwards the old movement is where it would have been
        for t, _up in s.event_tracks(E.BODY):                               # each one names the next
            row = s.segments(t)
            self.assertEqual([q.child("_eventData")["_preloadAnimationNodeId"] for q in row], [q["_nodeId"] for q in row[1:]] + [E.NO_NEXT])

    def test_over_a_change_of_place_and_to_the_end(self):
        old = scene(); s, _ = changed([move(a=3, b=6)])
        sound(self, s)
        for sec in (3.1, 5.9): self.close(ground(s, KLIFF, sec), ground(old, KLIFF, 3.0))       # stays where they stood when it began
        for sec in (6.1, 9): self.close(ground(s, KLIFF, sec), ground(old, KLIFF, sec))
        s, _ = changed([move(a=0, b=10)])
        sound(self, s)
        self.assertEqual(clips(s, KLIFF)[0], (0, 10, "cd_phm_basic_00_00_nor_std_idle_00"))
        self.assertEqual(len(clips(s, KLIFF)), 2)
        self.close(ground(s, KLIFF, 12), ground(old, KLIFF, 12))              # the second cutscene is as it was

    def test_turned_and_moved_a_little(self):
        old = scene(); s, _ = changed([move(turn=90, ahead=1, side=.5)])
        at, way = ground(old, KLIFF, 2.0)
        self.close(ground(s, KLIFF, 2.5), (at + [.5, -1], way + 90))
        self.close(ground(s, KLIFF, 3.6), ground(old, KLIFF, 3.6))

    def test_somebody_who_walks(self):
        s, _ = changed([move(file=WALK, b=4)])
        a, b = ground(s, KLIFF, 2.0)[0], ground(s, KLIFF, 3.9)[0]
        self.assertAlmostEqual(float(np.linalg.norm(b - a)), 1.2 * 1.9, 1)
        s, _ = changed([move(file=WALK, b=4, offset=.5)])                    # from its middle on: still from where they stand
        self.close((ground(s, KLIFF, 2.0)[0], 0), (ground(scene(), KLIFF, 2.0)[0], 0))
        old = scene(); s, _ = changed([move(who=SOLDIER, a=3, b=5)])          # the soldier walks on and on, and goes on doing so afterwards
        sound(self, s)
        for sec in (1, 2.9, 5.2, 9.5): self.close(ground(s, SOLDIER, sec), ground(old, SOLDIER, sec))

    def test_more_time_for_somebody_who_walks(self):
        old = scene(); s, done = changed([{"op": "hold", "part": "SCENE_1", "at": 5, "seconds": 3}])
        sound(self, s)
        for sec in (1, 4.9): self.close(ground(s, SOLDIER, sec), ground(old, SOLDIER, sec))
        for sec in (.5, 3, 6, 9.9): self.close(ground(s, KLIFF, sec + (3 if sec > 5 else 0)), ground(old, KLIFF, sec))

    def test_with_other_changes(self):
        s, _ = changed([move(), {"op": "hold", "part": "SCENE_1", "at": 7, "seconds": 2}, {"op": "cut", "part": "SCENE_1", "from": 9, "to": 10}, move(who=SOLDIER, a=1, b=9, file=STILL, loop=True), move(a=6, b=8, file=WALK)])
        sound(self, s)
        d = s.describe(1)["parts"][0]
        self.assertEqual(s.describe(1)["length"], 12)
        self.assertTrue(any(m["file"].endswith("cd_seq_walk_ing_00") for p in d["people"] for m in p["moves"]))

    def test_cannot_be(self):
        for bad in (move(a=2, b=2.1), move(file="character/motion/not_there"), move(file="../../x"), move(file=""), move(who={"id": 9, "name": "Nobody"}), move(b=99), move(offset=50), move(file="own/0123456789ab")):
            with self.assertRaises(E.CutError, msg=str(bad)): scene().apply([bad])
        with self.assertRaises(E.CutError): E.Scene(*[S.build(places=True)[k] for k in (".paseq", ".paseqc", ".pastage")]).apply([move()])      # nothing known about bodies
        with self.assertRaises(E.CutError): scene(S.build()).apply([move()])                                                              # nobody has a place


class Calls(unittest.TestCase):
    """The Studio's calls for the stage, and an own animation all the way into the mod."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="stage-"); self.addCleanup(shutil.rmtree, self.d, True)
        self.mods = os.path.join(self.d, "mods"); os.makedirs(self.mods)
        rec = types.SimpleNamespace(options=lambda: {"modsDir": self.mods}, is_game_running=lambda: False)
        app = types.SimpleNamespace(data_dir=self.d, settings={"gameDir": ""}, recordings=rec, db=types.SimpleNamespace(find_key=lambda k: None), library=packs.Library(self.d))
        self.c = C.Cutscenes(app, Err); base = "sequencer/binary__/stageseq/quest/" + S.SCENE; now = S.build(places=True)

        def files(name):
            if name != S.SCENE: raise C.CutscenesError("The game has no scene “%s”." % name)
            return dict(now), {e: base + e for e in now}
        self.c.game.files, self.c.game.donor = files, lambda n: DONOR if DONOR.class_id(n) is not None else None
        self.s = stage.StageApi(app, self.c, Err, os.path.join(self.d, "cache"))
        self.s.files = X.Files(); self.s.own = stageown.Own(self.s.files, os.path.join(self.d, "stage")); self.c.poses = stagepose.Poses(self.s.files, self.s.own)
        self.id = S.SCENE + "#1"

    def call(self, method, path, body=None, **q): return self.s.route(method, "/api/stage/" + path, q, body)

    def test_the_scene(self):
        d = self.call("GET", "scene", id=self.id)
        p = d["parts"][0]
        self.assertEqual([(w["name"], w["key"], w["known"]) for w in p["people"]], [("Kliff", 1, True), ("NHM_Test_Soldiers_OneHandSword_6", 77, True)])
        self.assertEqual([k[:2] for k in p["people"][0]["place"]["p"][0]][:2], [[0, 1], [4, 3]])
        self.assertEqual([c for c, _t in sorted((x["camera"] if "camera" in x else x.get("ctl"), 0) for x in p["shots"])][:1] != [], True)
        json.dumps(d)
        for bad in ("nix", "../x", S.SCENE + "#8", ""):
            with self.assertRaises(Err): self.call("GET", "scene", id=bad)

    def test_tried_out_without_keeping_it(self):
        d = self.call("POST", "scene", {"id": self.id, "changes": [move()]})
        self.assertEqual(d["problem"], ""); self.assertEqual(len(d["parts"][0]["people"][0]["moves"]), 3)
        self.assertEqual(self.c.entries(), [])
        d = self.call("POST", "scene", {"id": self.id, "changes": [move(file="character/motion/gone")]})
        self.assertIn("gone", d["problem"])                                    # the scene is there all the same
        self.assertEqual(len(d["parts"][0]["people"][0]["moves"]), 1)
        with self.assertRaises(Err): self.call("POST", "scene", {"id": self.id, "changes": [{"op": "dance"}]})

    def test_only_a_face(self):
        self.s.files.clips = {k: v for k, v in self.s.files.clips.items()}
        st = stage.Stage(self.c.scene(S.SCENE, S.build(places=True)), self.s.files)
        for t, up in list(st.s.event_tracks(E.BODY)):
            if st.s.actor_of(up)["_nodeId"] == S.KLIFF: st.s.put(t, [])
        w = st.part(st.s.parts[1])["people"][0]
        self.assertEqual((w["name"], len(w["moves"]), w["moves"][0]["file"], w["moves"][0]["loop"]), ("Kliff", 1, STILL, True))

    def test_who_is_to_be_seen(self):
        """The game hides and shows people with a curve inside an event; the event's own number is only what its first key says."""
        st = stage.Stage(self.c.scene(S.SCENE, S.build(places=True, fades=True)), self.s.files)
        p = st.part(st.s.parts[1])
        kliff, soldier = p["people"]
        self.assertEqual(kliff["shown"], [])                                    # always
        at = lambda t: next((k for k in reversed(soldier["shown"]) if k[0] <= t), None)
        self.assertEqual([(k[0], k[1]) for k in soldier["shown"]], [(0, 0), (2, 0), (3, 1), (5, 1)])
        self.assertEqual((at(2)[4], at(3)[4]), (0, 2))                           # it glides from 2 to 3 s and then stays
        self.assertEqual([k[1] for k in st.part(st.s.parts[3])["people"][0]["shown"]], [])

    def test_a_zoom(self):
        st = stage.Stage(self.c.scene(S.SCENE, S.build(places=True, fades=True)), self.s.files)
        shots = st.part(st.s.parts[1])["shots"]
        self.assertEqual([x["fov"] for x in shots], [35, 40, 35])
        self.assertEqual([[k[:2] for k in x.get("zoom", [])] for x in shots], [[], [[3, 40], [6.983, 20]], []])

    def test_the_games_movements(self):
        r = self.call("GET", "motions", q="walk", key="1")
        self.assertEqual(r, {"items": [{"file": WALK, "seconds": 2.0}], "total": 1, "next": None})
        self.call("GET", "motions", q="Sitting, quietly!", key="1", start="40")
        words, folder, limit, start = self.s.files.asked[-1]
        self.assertEqual(([w[0] for w in words], folder, limit, start), (["sitting", "quietly"], X.Files.FOLDER, 40, 40))
        self.assertIn("sit", words[0])
        with self.assertRaises(Err): self.call("GET", "motions", q="", key="5")
        self.assertGreater(len(self.call("GET", "clip", file=WALK)), 1000)
        for bad in ("", "x|y", "character/motion/none"):
            with self.assertRaises(Err): self.call("GET", "clip", file=bad)

    def test_an_own_one_into_the_mod_and_out_again(self):
        self.assertTrue(self.s.is_raw("/api/stage/own/file"))
        with self.assertRaises(Err) as e: self.s.add_own("x.fbx", b"no")
        self.assertEqual(e.exception.status, 400)
        e = self.s.add_own("waving.glb", X.glb())["items"][0]
        self.assertEqual([x["name"] for x in self.call("GET", "own")["items"]], ["waving"])
        ch = move(file="own/" + e["id"], loop=True, speed=1.5)
        kept = self.c.route("PUT", "/api/cutscenes/scene", {"id": self.id}, {"changes": [ch]})["changes"]
        self.assertEqual(kept, [ch])
        with self.assertRaises(Err) as x: self.call("DELETE", "own", id=e["id"])
        self.assertEqual(x.exception.status, 409)
        self.c.route("POST", "/api/cutscenes/install", {}, None)
        there = lambda: sorted(os.path.relpath(os.path.join(f, n), os.path.join(self.mods, C.MOD)).replace(os.sep, "/") for f, _d, ns in os.walk(self.mods) for n in ns)
        base, own = "files/sequencer/binary__/stageseq/quest/" + S.SCENE, "1_pc/1_phm/02_mission/cdb_own_" + e["id"]
        self.assertEqual(there(), sorted(["mod.json", base + ".paseq", base + ".paseqc", "files/character/motion/%s.paa" % own, "files/actionchart/bin__/animmeta/%s.paa_metabin" % own]))
        self.assertEqual([x["state"] for x in self.c.route("GET", "/api/cutscenes", {}, None)["cutscenes"]], ["installed"])
        self.c.route("DELETE", "/api/cutscenes/scene", {"id": self.id}, None)
        self.c.route("POST", "/api/cutscenes/install", {}, None)
        self.assertEqual(there(), ["mod.json"])
        self.assertEqual(self.call("DELETE", "own", id=e["id"]), {"items": []})
        with self.assertRaises(Err): self.call("DELETE", "own", id=e["id"])

    def test_an_own_one_travels_with_the_pack(self):
        e = self.s.add_own("waving.glb", X.glb())["items"][0]
        self.c.route("PUT", "/api/cutscenes/scene", {"id": self.id}, {"changes": [move(file="own/" + e["id"], loop=True)]})
        lib = self.s.app.library
        data = lib.export_zip("my_lines")
        data = data[1] if isinstance(data, tuple) else data
        import io, zipfile
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertEqual([n for n in names if "motions/" in n and n.endswith(".glb")] != [], True, names)
        d2 = tempfile.mkdtemp(prefix="stage-"); self.addCleanup(shutil.rmtree, d2, True)
        there = packs.Library(d2); there.motions = stageown.Own(self.s.files, os.path.join(d2, "stage"))
        r = there.import_pack(data, SPEC)
        self.assertEqual([x["id"] for x in there.motions.list()], [e["id"]])
        self.assertEqual([(x["id"], x["on"], x["changes"][0]["file"]) for p in there.packs() for x in p["cutscenes"]], [(self.id, True, "own/" + e["id"])], r)
        with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(os.path.join(d2, "less.zip"), "w") as z2:              # the animation is missing
            for n in names:
                if not n.endswith(".glb"): z2.writestr(n, z.read(n))
        with open(os.path.join(d2, "less.zip"), "rb") as f: r = there.import_pack(f.read(), SPEC, dry_run=True)
        self.assertIn("animation", json.dumps(r))

    def test_changes_that_are_not_one(self):
        for bad in ({"speed": 9}, {"speed": "x"}, {"file": 7}, {"who": "Kliff"}, {"to": None}):
            with self.assertRaises(Err, msg=str(bad)): self.c.route("PUT", "/api/cutscenes/scene", {"id": self.id}, {"changes": [dict(move(), **bad)], "strict": True})


if __name__ == "__main__":
    unittest.main()
