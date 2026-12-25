"""The sound program (vgmstream) the user adds (soundtool.py): what the Studio says about its folder, found by running it
and not by its name, the page's calls, what does and does not work without it, and a release without any program in the
Studio. Temporary folders only; the tests with the real program are skipped where studio\\tools\\vgm has none."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
REPO = os.path.dirname(STUDIO)
sys.path.insert(0, STUDIO)
import soundtool  # noqa: E402
from soundtool import EXE, NEEDED, SoundTool  # noqa: E402
from studio import App, make_server  # noqa: E402
from test_packs import Base, wav  # noqa: E402

REAL = soundtool.FOLDER
HAVE = os.path.isfile(os.path.join(REAL, EXE))


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "tools", "vgm")
        os.makedirs(self.dir)
        self.tool = SoundTool(folder=self.dir)
        p = mock.patch.object(soundtool, "SETTLE_S", 0)
        p.start()
        self.addCleanup(p.stop)

    def put(self, name, data=b"x", folder=None):
        d = folder or self.dir
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "wb") as f:
            f.write(data)

    def answers(self, *states):
        """Stands in for starting the program: one answer after another."""
        it = iter(states)
        m = mock.patch.object(soundtool, "try_program", side_effect=lambda p: next(it))
        self.addCleanup(m.stop)
        return m.start()

    def test_nothing_there(self):
        for prepare in (lambda: None, lambda: self.put("HOW TO ADD THE SOUND PROGRAM.txt"), lambda: shutil.rmtree(self.dir)):
            prepare()
            st = self.tool.status()
            self.assertEqual((st["ok"], st["state"]), (False, "missing"))
        self.assertEqual(self.tool.why(), NEEDED)
        self.assertIsNone(self.tool.command())
        self.assertEqual((st["folder"], st["file"]), (self.dir, "vgmstream-win64.zip"))
        self.assertTrue(st["page"].startswith("https://github.com/vgmstream/vgmstream/releases/"))

    def test_the_zip_and_other_files(self):
        self.put("vgmstream-win64.zip")
        st = self.tool.status()
        self.assertEqual(st["state"], "packed")
        self.assertIn("still packed", st["message"])
        os.remove(os.path.join(self.dir, "vgmstream-win64.zip"))
        self.put("foo_input_vgmstream.fb2k-component")
        st = self.tool.status()
        self.assertEqual(st["state"], "wrong")
        self.assertIn("vgmstream-win64.zip", st["message"])

    def test_not_a_program(self):
        self.put(EXE, b"this is no program")
        st = self.tool.status()
        self.assertEqual(st["state"], "wrong")
        self.assertIn("another kind of PC", st["message"])
        self.assertIn(NEEDED, self.tool.why())

    def test_found_in_a_folder_inside_and_next_to_it(self):
        deep = os.path.join(self.dir, "vgmstream-win64", "bin")
        self.put(EXE, folder=deep)
        self.answers(("ok", "r2168", ""), ("ok", "r2168", ""))
        self.assertEqual(self.tool.command(), [os.path.join(deep, EXE)])
        shutil.rmtree(os.path.join(self.dir, "vgmstream-win64"))
        self.put(EXE, folder=os.path.dirname(self.dir))
        self.assertEqual(self.tool.command(), [os.path.join(os.path.dirname(self.dir), EXE)])

    def test_tried_once_until_something_changes(self):
        self.put(EXE)
        m = self.answers(("nodlls", "", ""), ("ok", "r2168", ""))
        for _ in range(3):
            self.assertEqual(self.tool.status()["state"], "nodlls")
        self.assertEqual(m.call_count, 1)
        self.put("libvorbis.dll")                       # the rest arrives: tried again, and only once
        for _ in range(3):
            self.assertTrue(self.tool.status()["ok"])
        self.assertEqual(m.call_count, 2)
        self.assertEqual(self.tool.why(), "")

    def test_files_still_arriving_are_not_called_wrong(self):
        self.tool.status()
        self.put(EXE)
        self.answers(("nodlls", "", ""))
        with mock.patch.object(soundtool, "SETTLE_S", 0.4):
            self.assertEqual(self.tool.status()["state"], "arriving")
            time.sleep(0.5)
            self.assertEqual(self.tool.status()["state"], "nodlls")

    def test_one_that_did_not_start_is_tried_again_later(self):
        self.put(EXE)
        m = self.answers(("blocked", "", ""), ("ok", "r2168", ""))
        self.assertIn("antivirus", self.tool.status()["message"])
        with mock.patch.object(soundtool, "AGAIN_S", -1):
            self.assertTrue(self.tool.status()["ok"])
        self.assertEqual(m.call_count, 2)

    @unittest.skipUnless(HAVE, "no vgmstream in studio\\tools\\vgm")
    def test_the_real_program(self):
        shutil.copy(os.path.join(REAL, EXE), self.dir)
        st = self.tool.status()                         # the .exe alone, without its DLL files
        self.assertEqual(st["state"], "nodlls")
        self.assertIn("not only this one file", st["message"])
        for f in os.listdir(REAL):
            shutil.copy(os.path.join(REAL, f), self.dir)
        st = self.tool.status()
        self.assertTrue(st["ok"], st)
        self.assertRegex(st["version"], r"^r\d+$")

    def test_words(self):
        for state in ("ok", "missing", "arriving", "packed", "nodlls", "wrong", "blocked", "failed"):
            text = self.tool._answer(state, "x", "r1", "it did not answer")["message"]
            self.assertTrue(text.endswith((".", "…")), text)
            self.assertNotRegex(text, r"(?i)\bDLL|codec|exit code|binary|PATH\b")


class PageCalls(Base):
    """A whole Studio whose sound program's folder is empty."""

    def setUp(self):
        super().setUp()
        self.folder = os.path.join(self.tmp.name, "own vgm")
        self.studio = App(self.data, db_path=self.db, audio_tool=SoundTool(folder=self.folder))
        self.apps.append(self.studio)
        self.srv = make_server(self.studio, 0)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def call(self, method, path, body=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        c.request(method, path, body=data, headers={"X-CDBanter-Studio": "1", "Content-Type":
                                                    "application/octet-stream" if raw is not None else "application/json"})
        r = c.getresponse()
        out = r.read()
        c.close()
        return r.status, json.loads(out) if r.getheader("Content-Type", "").startswith("application/json") else out

    def test_status_and_folder(self):
        s, d = self.call("GET", "/api/sound-tool")
        self.assertEqual((s, d["ok"], d["state"], d["folder"]), (200, False, "missing", self.folder))
        with mock.patch.object(os, "startfile", create=True) as start:
            s, d = self.call("POST", "/api/sound-tool/open-folder", {})
        self.assertEqual((s, d["folder"]), (200, self.folder))
        start.assert_called_once_with(self.folder)
        self.assertTrue(os.path.isdir(self.folder))

    def test_what_needs_it_says_so_and_the_rest_works(self):
        self.assertFalse(self.call("GET", "/api/info")[1]["audio"]["ok"])
        game = self.call("GET", "/api/lines?limit=1")[1]["items"][0]
        s, d = self.call("GET", f"/api/audio/{game['id']}?lang={game['langs'][0]}")
        self.assertEqual((s, d["need"]), (503, "soundTool"))
        self.assertIn("Settings, Listening", d["error"])
        q = "&speaker=Kliff&lang=eng&caption=Hello."
        s, d = self.call("POST", "/api/recordings/upload?name=a.mp3" + q, raw=b"ID3 an mp3")
        self.assertEqual((s, d["need"]), (400, "soundTool"))
        self.assertIn("this one is MP3", d["error"])
        # a WAV file goes in and plays without it
        s, d = self.call("POST", "/api/recordings/upload?name=a.wav" + q, raw=wav())
        self.assertEqual(s, 200, d)
        rec = d.get("item") or d
        self.assertEqual(self.call("GET", f"/api/recordings/{rec['id']}/sound")[0], 200)
        # an error of another kind does not open the guide
        self.assertNotIn("need", self.call("GET", "/api/audio/99999999")[1])


class Release(unittest.TestCase):
    """No program goes into the Studio download, and the text file in its tools\\vgm says what the guide says."""

    @classmethod
    def setUpClass(cls):
        folder = os.path.join(REPO, "release")
        if not os.path.isfile(os.path.join(folder, "make_release.py")):
            raise unittest.SkipTest("no release scripts here")
        sys.path.insert(0, folder)
        import make_release
        import release_check
        cls.make, cls.check = make_release, release_check

    def test_the_text_file(self):
        text = self.make.sound_note(REPO)
        for want in (soundtool.PAGE, soundtool.FILE, soundtool.SIZE, "Settings, Listening"):
            self.assertIn(want, text)
        self.assertNotIn("readme", self.make.SOUND_NOTE.lower())       # prepare_player.py leaves those out
        self.assertTrue(self.make.SOUND_NOTE.endswith(".txt"))         # (the Studio does not call .txt files wrong)

    def test_a_program_in_the_studio_stops_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            vgm = os.path.join(tmp, "Crimson Dialogue", "Studio", "tools", "vgm")
            os.makedirs(vgm)
            with open(os.path.join(vgm, self.make.SOUND_NOTE), "w", encoding="utf-8") as f:
                f.write("words")
            self.assertEqual(self.make.programs_in(tmp), [])
            self.assertEqual(self.check.check_path(tmp).must, [])
            with open(os.path.join(vgm, "libvorbis.dll"), "wb") as f:
                f.write(b"MZ")
            self.assertEqual([os.path.basename(p) for p in self.make.programs_in(tmp)], ["libvorbis.dll"])
            self.assertEqual([m[1] for m in self.check.check_path(tmp).must], ["a program in the Studio"])


if __name__ == "__main__":
    unittest.main()
