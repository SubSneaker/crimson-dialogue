"""Animations somebody brings along: read (motionfiles.py), fitted to the game's body (stagefit.py), written as files of the game and
read back (stageio.py), kept (stageown.py). Everything here is made up (stagefixture.py)."""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import motionfiles as M  # noqa: E402
import stagefit  # noqa: E402
import stagefixture as X  # noqa: E402
import stageio  # noqa: E402
import stagemath  # noqa: E402
import stageown  # noqa: E402
import stagepose  # noqa: E402

LIMBS = [("UpperArm", "Forearm", "Arm", "ForeArm"), ("Forearm", "Hand", "ForeArm", "Hand"), ("Thigh", "Calf", "UpLeg", "Leg"), ("Calf", "Foot", "Leg", "Foot")]


def places(take, prefix="mixamorig:"): return take.pos[:, [take.names.index(prefix + n) for n in X.NAMES]]


class Reading(unittest.TestCase):
    def test_all_kinds_say_the_same(self):
        a = M.read(X.bvh(walk=1), "a.bvh")[0]
        self.assertEqual((a.seconds, len(a.pos)), (2.0, 61))
        for data, name, size in ((X.glb(walk=1), "a.glb", 100), (X.fbx(walk=1), "a.fbx", 1), (X.fbx(walk=1, version=7500), "a.fbx", 1)):
            b = M.read(data, name)
            self.assertEqual(len(b), 1)
            self.assertAlmostEqual(b[0].seconds, 2.0, 4)
            self.assertLess(np.abs(places(a) - places(b[0]) * size).max(), .01, name)

    def test_other_speeds_become_30_a_second(self):
        text = X.bvh().replace(b"Frame Time: 0.0333333", b"Frame Time: 0.0166667")
        a = M.read(text, "fast.bvh")[0]
        self.assertAlmostEqual(a.seconds, 1.0, 2)
        self.assertEqual(len(a.pos), 31)

    def test_what_cannot_be_used_says_why(self):
        for data, name, word in ((b"nothing", "a.fbx", "not an .fbx"), (b"; FBX 7.4.0 project file", "a.fbx", "old text kind"), (X.fbx()[:4000], "a.fbx", "damaged"), (X.fbx(moving=False), "a.fbx", "no movement"),
                                 (b"glTF" + bytes(30), "a.glb", "damaged"), (X.glb(moving=False), "a.glb", "no movement"), (b"HIERARCHY\nROOT x", "a.bvh", ""), (b"x", "a.txt", "Use a")):
            with self.assertRaises(M.MotionError) as e: M.read(data, name)
            self.assertIn(word, str(e.exception), name)
        with self.assertRaises(M.MotionError) as e: M.read(X.bvh(200), "long.bvh")
        self.assertIn("at most", str(e.exception))


class Fitting(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.sk = X.body()

    def limbs(self, take, clip, sk=None):
        """The worst angle between a limb of the file and the same limb of the game's body."""
        sk = sk or self.sk; t = stagefit.take_of(clip, sk); out = {}; p = places(take)
        for s, q in (("L", "Left"), ("R", "Right")):
            for a, b, c, d in LIMBS:
                mine = t.pos[:, sk.by_name["Bip01 %s %s" % (s, b)]] - t.pos[:, sk.by_name["Bip01 %s %s" % (s, a)]]
                theirs = p[:, X.NAMES.index(q + d)] - p[:, X.NAMES.index(q + c)]
                out[s + a] = float(X.angle(mine, theirs * [1, 1, -1]).max())
        return out

    def test_every_limb_points_the_same_way(self):
        for data, name in ((X.bvh(), "a.bvh"), (X.glb(), "a.glb"), (X.fbx(), "a.fbx")):
            take = M.read(data, name)[0]
            for sk in (self.sk, X.body(.62)):                                     # a grown-up and a child
                got = self.limbs(M.read(X.bvh(), "a.bvh")[0], stagefit.fit(take, sk), sk)
                self.assertLess(max(got.values()), .5, (name, got))

    def test_stands_on_the_ground_and_walks_as_far_as_the_legs_are_long(self):
        c = stagefit.fit(M.read(X.bvh(walk=1.0), "a.bvh")[0], self.sk)
        t = stagefit.take_of(c, self.sk)
        toes = t.pos[:, [self.sk.by_name["Bip01 %s Toe0" % s] for s in "LR"], 1]
        self.assertAlmostEqual(float(np.median(toes.min(1))), .01, 2)
        way = t.pos[-1, self.sk.by_name["Bip01"]] - t.pos[0, self.sk.by_name["Bip01"]]
        self.assertAlmostEqual(float(way[2]), -2 * (.97 - .09) / .88, 1)          # ahead is -z; legs of .88 m there and here
        ground = c.wide[self.sk.hashes[self.sk.by_name["B_MoveControl_01"]]]["T"][1]
        self.assertAlmostEqual(float(ground[-1][2]), float(way[2]), 2)               # the game is told about the way

    def test_other_names_and_nobody_at_all(self):
        for swap in ({}, {b"mixamorig:": b""}, {b"mixamorig:": b"Bob_"}):
            data = X.bvh()
            for a, b in swap.items(): data = data.replace(a, b)
            t = M.read(data, "a.bvh")[0]
            who = stagefit.roles(t.names, t.parents)
            self.assertTrue(t.names[who["L forearm"]].endswith("LeftForeArm") and t.names[who["R thigh"]].endswith("RightUpLeg"))
        with self.assertRaises(M.MotionError) as e: stagefit.roles(["box", "lid"], [-1, 0])
        self.assertTrue(str(e.exception))

    def test_written_and_read_back(self):
        c = stagefit.fit(M.read(X.bvh(walk=.5), "a.bvh")[0], self.sk)
        d = stageio.read_paa(stagefit.paa(c, self.sk), known=self.sk.hashes)
        self.assertTrue(d.whole)
        self.assertAlmostEqual(d.seconds, c.seconds, 4)
        a, b = stagefit.take_of(c, self.sk), stagefit.take_of(d, self.sk)
        self.assertLess(np.abs(a.pos - b.pos).max(), .004)                       # millimetres
        meta = stagefit.metabin(2.0)
        self.assertEqual((len(meta), meta.count(np.float32(2.0).tobytes())), (126, 4))
        self.assertIn(b"AnimationMetaData", meta)


class Sums(unittest.TestCase):
    def test_turns_there_and_back(self):
        rng = np.random.default_rng(2)
        for _ in range(40):
            r = rng.uniform(-80, 80, 3)
            m = stagepose.euler(r)
            np.testing.assert_allclose(stagepose.euler(stagemath.euler_of(m)), m, atol=1e-6)
            q = stagemath.quat_of(m)
            np.testing.assert_allclose(stagemath.mat_of(q), m, atol=1e-6)
            np.testing.assert_allclose(stagemath.mats_of(stagemath.quats_of(m[None]))[0], m, atol=1e-6)
        a, b = stagemath.quats_of(np.stack([stagepose.euler((0, 0, 0)), stagepose.euler((0, 90, 0))]))
        np.testing.assert_allclose(stagemath.mats_of(stagemath.slerp(a[None], b[None], np.array([.5])))[0], stagepose.euler((0, 45, 0)), atol=1e-6)


class Kept(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="own-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.files = X.Files()
        self.own = stageown.Own(self.files, os.path.join(self.d, "stage"))

    def test_add_use_and_remove(self):
        self.assertEqual(self.own.list(), [])
        e = self.own.add("C:\\x\\waving.fbx", X.fbx())[0]
        self.assertEqual((e["name"], e["seconds"]), ("waving", 2.0))
        self.assertEqual(self.own.add("again.fbx", X.fbx())[0]["id"], e["id"])       # the same file is there once
        self.assertEqual(len(self.own.list()), 1)
        path = self.own.path("own/" + e["id"], 1)
        self.assertEqual(path, "character/motion/1_pc/1_phm/02_mission/cdb_own_" + e["id"])
        self.assertEqual(self.own.path("character/motion/x", 1), "character/motion/x")
        self.assertAlmostEqual(self.own.clip(path).seconds, 2.0, 3)
        made = self.own.game_files(path)
        self.assertEqual(sorted(made), ["actionchart/bin__/animmeta/1_pc/1_phm/02_mission/cdb_own_%s.paa_metabin" % e["id"], path + ".paa"])
        self.own.remove(e["id"])
        self.assertEqual((self.own.list(), os.listdir(os.path.join(self.d, "stage"))), ([], ["animations.json"]))
        with self.assertRaises(stageio.StageError): self.own.path("own/" + e["id"], 1)
        with self.assertRaises(M.MotionError): self.own.remove(e["id"])

    def test_an_animation_of_the_game_as_a_file(self):
        data = stagefit.paa(self.files.clip(self.files.FOLDER + "02_mission/cd_seq_walk_ing_00"), self.files.sk)
        e = self.own.add("walk.paa", data)[0]
        self.assertAlmostEqual(self.own.clip(self.own.path("own/" + e["id"], 77)).seconds, 2.0, 3)

    def test_refused(self):
        for name, data in (("a.zip", b"x"), ("a.fbx", b""), ("a.fbx", b"x"), ("a.paa", b"PAR " + bytes(80)), ("", X.fbx())):
            with self.assertRaises((M.MotionError, stageio.StageError)): self.own.add(name, data)
        self.assertEqual(self.own.list(), [])


if __name__ == "__main__":
    unittest.main()
