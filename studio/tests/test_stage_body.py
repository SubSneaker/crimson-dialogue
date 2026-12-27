"""People and things of the 3D stage (stagebody.py, stagepack.py): what hides what, the packs, the second program. The first part needs no
game; the second reads the installed game (skipped when there is none)."""
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE)]
import cutedit  # noqa: E402
import cutscenes  # noqa: E402
import gamefind  # noqa: E402
import stage  # noqa: E402
import stagebody as B  # noqa: E402
import stagefiles  # noqa: E402
import stagepack  # noqa: E402
from stageio import StageError  # noqa: E402


def opened(b):
    """A pack as the page reads it: (description, {list: numbers})."""
    n = struct.unpack_from("<I", b, 4)[0]; about = json.loads(b[8:8 + n])
    return about, {k: np.frombuffer(b, "<" + kind, count, 8 + n + at) for k, (kind, at, count) in about["lists"].items()}


def ball(r, n=24, at=(0, 0, 0)):
    """A ball: points, which way they look, triangles."""
    a, b = np.meshgrid(np.linspace(0, np.pi, n), np.linspace(0, 2 * np.pi, n), indexing="ij"); N = np.stack([np.sin(a) * np.cos(b), np.cos(a), np.sin(a) * np.sin(b)], -1).reshape(-1, 3)
    q = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    return N * r + np.array(at), N, np.concatenate([np.stack([q, q + 1, q + n], 1), np.stack([q + 1, q + n + 1, q + n], 1)])


class Parts(unittest.TestCase):
    def test_a_space_that_hides(self):
        box = np.array([[1, 0, 0, -1], [-1, 0, 0, 0], [0, 1, 0, -1], [0, -1, 0, 0]], float)                      # x and y between 0 and 1
        P = np.array([[.5, .5, 9], [1.5, .5, 0], [.5, -.1, 0]])
        self.assertEqual(B._cut(P, [box]).tolist(), [True, False, False]); self.assertEqual(B._cut(P, []).tolist(), [False] * 3)
        self.assertEqual(B._cut(P, [box, np.zeros((0, 4))]).tolist(), [True] * 3)                               # a space without sides is everywhere

    def tucked(self, r, over=.1, reach=.03, turned=1):
        from scipy.spatial import cKDTree
        P, N, _F = ball(r); Q, M, F = ball(over); q, c = B._spread(Q, F)
        return np.linalg.norm(B._tucked(P, N, [(cKDTree(q), q, M[c] * turned, reach)]), axis=1)

    def test_what_sticks_out_is_pushed_in_a_little_and_only_there(self):
        self.assertTrue((np.abs(self.tucked(.11) - .096) < .003).all())                                          # 1 cm outside: now 4 mm inside
        self.assertTrue(np.allclose(self.tucked(.09), .09))                                                      # it is inside already
        self.assertTrue(np.allclose(self.tucked(.16), .16))                                                      # further out than that garment reaches
        self.assertTrue(np.allclose(self.tucked(.11, turned=-1), .11))                                           # the inside of a garment pushes nobody

    def test_points_all_over_a_shape(self):
        P, _N, F = ball(1); q, c = B._spread(P, F, .1)
        self.assertGreater(len(q), F.size); self.assertLess(np.abs(np.linalg.norm(q, axis=1) - 1).max(), .02); self.assertLess(np.linalg.norm(P[c] - q, axis=1).max(), .3)

    def test_shares_add_up(self):
        w = np.random.default_rng(1).random((500, 4)); w /= w.sum(1, keepdims=True); b = B._bytes(w)
        self.assertEqual(set(b.sum(1).tolist()), {255}); self.assertGreaterEqual(b.min(), 0)

    def test_pieces_in_a_pack(self):
        out = B.Pieces(); a, b = np.eye(3), np.eye(3) * 2; F = np.array([[0, 1, 2]])
        out.add(a, F, a[:, :2], map=out.picture("map0", b"12345"), tint=(1, .5, 1), colour=(0, 0, 0), cut=False, kind="thing"); out.add(b, F, None, np.ones((3, 3)), map=out.picture("map1", None), kind="ground")
        about, l = opened(out.pack({"what": "world"})); p, g = about["pieces"]
        self.assertEqual((p["v"], p["n"], p["f"], p["m"], p["map"], p["tint"]), (0, 3, 0, 3, "map0", [1, .5, 1])); self.assertNotIn("cut", p); self.assertNotIn("c", p)
        self.assertEqual((g["v"], g["f"], g["c"]), (3, 3, 0)); self.assertNotIn("map", g); self.assertEqual(about["triangles"], 2)
        self.assertEqual(l["map0"].tobytes(), b"12345"); self.assertEqual(l["P"][9:].tolist(), b.ravel().tolist()); self.assertEqual(set(l["C"].tolist()), {65535})

    def test_pictures_as_files(self):
        self.assertEqual(stagepack.as_file(np.zeros((8, 8, 3), "u1"))[:2].tolist(), [0xFF, 0xD8]); self.assertEqual(stagepack.as_file(np.zeros((8, 8), "u1"))[1:4].tobytes(), b"PNG")

    def test_a_second_program_that_finds_no_game(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        try: got = stagepack.elsewhere("person", 1, d, os.path.join(d, "c"))
        except StageError as x: self.assertTrue(str(x))                                                          # told in words ...
        else: self.assertIsNone(got)                                                                             # ... or left to the server


def game():
    try: return gamefind.find_game_dir()[0]
    except Exception: return None


@unittest.skipUnless(game(), "the game is not installed here")
class RealGame(unittest.TestCase):
    KLIFF = 1

    @classmethod
    def setUpClass(cls): cls.dir = tempfile.mkdtemp(); cls.files = stagefiles.GameFiles(game, cls.dir)

    @classmethod
    def tearDownClass(cls): cls.files = None; shutil.rmtree(cls.dir, True)

    def test_the_games_table_of_what_hides_what(self):
        h = self.files.hides(); self.assertGreater(len(h), 10); self.assertTrue(any("Hair" in x for v in h.values() for x in v))

    def test_a_person_in_full_and_in_a_crowd(self):
        about, l = opened(B.body(self.files, self.KLIFF)); n = len(l["P"]) // 3
        self.assertGreater(about["triangles"], 30000); self.assertEqual(sum(x["count"] for x in about["looks"]), len(l["F"])); self.assertLess(l["F"].max(), n)
        self.assertTrue(any("map" in x for x in about["looks"]) and any("alpha" in x for x in about["looks"]) and any("normal" in x for x in about["looks"]))
        for x in about["looks"]:
            for k in ("map", "normal", "alpha"): self.assertIn(x.get(k, "P"), l)
        self.assertEqual(set(l["BW"].reshape(-1, 4).astype(int).sum(1).tolist()), {255}); self.assertLess(l["BI"].max(), len(about["bones"]))
        P = l["P"].reshape(-1, 3); self.assertTrue(1.6 < np.ptp(P[:, 1]) < 2.4)
        far, m = opened(B.body(self.files, self.KLIFF, True)); self.assertLess(far["triangles"], about["triangles"] / 3); self.assertNotIn("looks", far); self.assertEqual(len(m["C"]), len(m["P"])); self.assertEqual(far["bones"][:3], about["bones"][:3])

    def test_a_sword_and_a_barrel_have_their_pictures(self):
        for f in ("character/prefab/1_pc/01_phm/weapon/01_onehandweapon/cd_phm_01_sword_0002_02_r.prefab", "object/cd_gimmick/00_common/box/gimmick_box_barrel_01.prefab"):
            about, l = opened(B.thing(self.files, f)); self.assertTrue(about["pieces"] and all(p.get("map") in l for p in about["pieces"]), f); self.assertEqual(sum(p["m"] for p in about["pieces"]), len(l["F"]))
        with self.assertRaises(StageError): B.thing(self.files, "object/there/is/no_such_thing.prefab")

    def test_several_programs_at_once_that_all_need_the_lists_for_the_first_time(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); got = {}
        def one(i, f):
            try: got[i] = stagepack.elsewhere("thing", f, game(), d)
            except Exception as x: got[i] = x
        box = "object/cd_gimmick/00_common/box/gimmick_box_"; all_ = [threading.Thread(target=one, args=(i, box + f)) for i, f in enumerate(("barrel_01.prefab", "barrel_close_02.prefab", "close_01.prefab"))]
        for t in all_: t.start()
        for t in all_: t.join()
        self.assertEqual([got[i][:4] if isinstance(got[i], bytes) else got[i] for i in range(3)], [b"CDST"] * 3)

    def test_a_camera_that_goes_along_with_something_nobody_sees(self):
        s = cutscenes.GameScenes(game); f = s.files("cd_seq_quest_goldenarmor_9000")[0]
        q = cutedit.Scene(f[".paseq"], f[".paseqc"], f.get(".pastage", b""), s.donor, None); part = stage.Stage(q, self.files).part(q.cutscenes[1][0])
        to = {a["to"] for c in part["cameras"].values() for a in c["attached"]}; self.assertTrue(to)
        self.assertEqual({c["ctl"] for c in part["carriers"]}, to - {w["ctl"] for w in part["people"] + part["things"]}); self.assertTrue(all(c["place"] for c in part["carriers"]))


if __name__ == "__main__": unittest.main()
