"""Trying a cutscene in the running game (CONTRACT.md 6za): what is asked of the plugin, and the copy of the saves before it."""
import json
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import cutscenes as C  # noqa: E402
import savecopy  # noqa: E402
import scenefixture as X  # noqa: E402
from bridge import Bridge  # noqa: E402


class Err(Exception):
    def __init__(self, status, message): super().__init__(message); self.status, self.message = status, message


class Saves(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="saves-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.src, self.data = os.path.join(self.d, "save"), os.path.join(self.d, "data")
        os.makedirs(os.path.join(self.src, "107", "slot1"))
        os.makedirs(self.data)
        self.write("107/slot1/save.save", b"one")
        self.write("107/lobby.save", b"lobby")

    def write(self, rel, data):
        with open(os.path.join(self.src, *rel.split("/")), "wb") as f: f.write(data)

    def test_copied_once_while_nothing_changes(self):
        before = savecopy.listing(self.src)
        a = savecopy.copy_saves(self.data, self.src, now=1000)
        self.assertEqual((a["files"], a["fresh"]), (2, True))
        self.assertEqual(savecopy.listing(a["folder"]), before)
        with open(os.path.join(a["folder"], "107", "slot1", "save.save"), "rb") as f: self.assertEqual(f.read(), b"one")
        b = savecopy.copy_saves(self.data, self.src, now=2000)
        self.assertEqual((b["folder"], b["fresh"]), (a["folder"], False))
        self.write("107/slot1/save.save", b"another")
        c = savecopy.copy_saves(self.data, self.src, now=3000)
        self.assertTrue(c["fresh"] and c["folder"] != a["folder"])
        self.assertEqual(len(savecopy.copies(self.data)), 2)
        self.assertEqual(sorted(savecopy.listing(self.src)), sorted(before))       # nothing was added to the game's folder

    def test_the_newest_five_are_kept_and_nothing_else_is_touched(self):
        other = os.path.join(self.data, savecopy.FOLDER, "mine")
        os.makedirs(other)
        for i in range(8):
            self.write("107/slot1/save.save", b"x" * (i + 1))
            last = savecopy.copy_saves(self.data, self.src, now=100000 + i * 100)
        self.assertEqual(len(savecopy.copies(self.data)), savecopy.KEEP)
        self.assertEqual(savecopy.copies(self.data)[0], last["folder"])
        self.assertTrue(os.path.isdir(other))

    def test_nothing_to_copy(self):
        self.assertIsNone(savecopy.copy_saves(self.data, os.path.join(self.d, "nowhere")))
        self.assertIsNone(savecopy.copy_saves(self.data, ""))

    def test_a_save_that_cannot_be_read(self):
        with mock.patch.object(savecopy.shutil, "copy2", side_effect=PermissionError(13, "Permission denied")), mock.patch.object(savecopy.time, "sleep"):
            with self.assertRaisesRegex(savecopy.SaveCopyError, "could not be copied"): savecopy.copy_saves(self.data, self.src)
        self.assertEqual(os.listdir(os.path.join(self.data, savecopy.FOLDER)) if os.path.isdir(os.path.join(self.data, savecopy.FOLDER)) else [], [])

    def test_the_game_saves_meanwhile(self):
        real, n = shutil.copy2, []

        def copy2(a, b):
            if not n: self.write("107/lobby.save", b"written again")
            n.append(a)
            return real(a, b)
        with mock.patch.object(savecopy.shutil, "copy2", copy2), mock.patch.object(savecopy.time, "sleep"):
            r = savecopy.copy_saves(self.data, self.src)
        self.assertEqual(savecopy.listing(r["folder"]), savecopy.listing(self.src))


class Play(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="playscene-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.src, self.folder = os.path.join(self.d, "save"), os.path.join(self.d, "bridge")
        for p in (self.src, self.folder): os.makedirs(p)
        with open(os.path.join(self.src, "a.save"), "wb") as f: f.write(b"a")
        p = mock.patch.dict(os.environ, {"CDB_SAVES_DIR": self.src})
        p.start()
        self.addCleanup(p.stop)
        self.app = types.SimpleNamespace(data_dir=os.path.join(self.d, "data"), settings={"gameDir": ""}, bridge=Bridge(lambda: self.folder))
        self.c = C.Cutscenes(self.app, Err)
        f = X.build()
        self.c.game.files = lambda name: (dict(f), {})
        self.c.game.donor = lambda n: None
        self.scene = self.c.scene(X.SCENE)
        self.state(["play_cutscene"])

    def state(self, supports, **more):
        with open(os.path.join(self.folder, "state.json"), "w", encoding="utf-8") as f:
            json.dump(dict(contract=2, ready=True, updatedMs=int(time.time() * 1000), supports=supports, **more), f)

    def call(self, path, body=None): return self.c.route("POST", "/api/cutscenes" + path, {}, body or {})

    def sent(self):
        with open(os.path.join(self.folder, "request.json"), encoding="utf-8") as f: return json.load(f)

    def test_from_the_beginning_and_from_a_part(self):
        first = self.scene.parts[0]["name"]
        for nth, parts in enumerate(self.scene.cutscenes, 1):
            r = self.call("/play", {"id": "%s#%d" % (X.SCENE, nth)})
            q = self.sent()
            self.assertEqual((q["action"], q["cutscene"], q["where"]), ("play_cutscene", X.SCENE if len(self.scene.cutscenes) == 1 else "%s#%d" % (X.SCENE, nth), "own"))
            self.assertEqual(q["part"], "" if parts[0]["name"] == first else parts[0]["name"])
            self.assertEqual(r["request"], q)
            self.call("/play", {"id": "%s#%d" % (X.SCENE, nth), "part": parts[-1]["name"], "here": True})
            q = self.sent()
            self.assertEqual((q["part"], q["where"]), ("" if parts[-1]["name"] == first else parts[-1]["name"], "here"))
        self.assertGreater(len(self.scene.cutscenes), 1)     # (so both ways were tried)

    def test_the_saves_are_copied_first(self):
        r = self.call("/play", {"id": X.SCENE + "#1"})
        self.assertEqual(os.listdir(r["saves"]["folder"]), ["a.save"])
        with mock.patch.object(savecopy, "copy_saves", side_effect=savecopy.SaveCopyError("Your saves cannot be read.")):
            seq = self.sent()["seq"]
            with self.assertRaisesRegex(Err, "Nothing was started"): self.call("/play", {"id": X.SCENE + "#1"})
        self.assertEqual(self.sent()["seq"], seq)

    def test_what_is_not_there(self):
        for body in ({"id": X.SCENE + "#9"}, {"id": X.SCENE + "#1", "part": "NOWHERE"}, {"id": "../x"}, {}):
            with self.assertRaises(Err): self.call("/play", body)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "request.json")))

    def test_an_older_plugin_or_no_game(self):
        self.state(["say_line"])
        with self.assertRaisesRegex(Err, "does not offer this"): self.call("/play", {"id": X.SCENE + "#1"})
        with self.assertRaisesRegex(Err, "does not offer this"): self.call("/play/end")
        os.remove(os.path.join(self.folder, "state.json"))
        with self.assertRaisesRegex(Err, "No word from the game"): self.call("/play", {"id": X.SCENE + "#1"})
        self.assertEqual(savecopy.copies(self.app.data_dir), [])                    # nothing is copied for nothing

    def test_ending_it(self):
        self.assertEqual(self.call("/play/end")["request"]["action"], "end_cutscene_test")
        self.assertEqual(self.sent()["action"], "end_cutscene_test")


if __name__ == "__main__":
    unittest.main()
