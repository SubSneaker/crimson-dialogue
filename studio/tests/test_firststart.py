"""The first start on a player's PC (firststart.py, gamefind.py): finding the game folder in made-up Steam libraries,
cleaning a picked folder, the mod manager's folder from its registered command, the first-start page and its API, the
progress read from the builders' printed lines, and no exchange folder while there is no game folder. Temporary
folders only; nothing is built from the real game and no folder picker is opened."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest

import firststart
import gamefind
import settings as settings_mod
from studio import App, make_server


def fake_game(root, name="Crimson Desert"):
    g = os.path.join(root, "steamapps", "common", name)
    os.makedirs(os.path.join(g, "bin64"))
    os.makedirs(os.path.join(g, "0000"))
    for p in (os.path.join(g, "bin64", gamefind.GAME_EXE), os.path.join(g, "0000", "0.pamt")):
        with open(p, "wb") as f:
            f.write(b"x")
    return g


class FindTheGame(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_game_folder_and_what_a_person_may_pick_instead(self):
        lib = os.path.join(self.tmp.name, "SteamLibrary")
        g = fake_game(lib)
        self.assertTrue(gamefind.is_game_dir(g))
        self.assertFalse(gamefind.is_game_dir(os.path.dirname(g)))
        self.assertFalse(gamefind.is_game_dir(""))
        for picked in (g, os.path.join(g, "bin64"), os.path.join(g, "bin64", gamefind.GAME_EXE), lib,
                       os.path.join(lib, "steamapps"), os.path.join(lib, "steamapps", "common"), f'  "{g}"  '):
            self.assertEqual(gamefind.normalize_game_dir(picked), os.path.normpath(g), picked)
        self.assertEqual(gamefind.normalize_game_dir(os.path.join(self.tmp.name, "nothing")),
                         os.path.join(self.tmp.name, "nothing"))
        self.assertEqual(gamefind.normalize_game_dir("   "), "")

    def test_steam_libraries_and_the_install_folder_its_manifest_names(self):
        steam = os.path.join(self.tmp.name, "Steam")
        other = os.path.join(self.tmp.name, "D", "Games Library")
        os.makedirs(os.path.join(steam, "steamapps"))
        g = fake_game(other, "CD renamed")
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), "w", encoding="utf-8") as f:
            f.write('"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n'
                    '\t\t"apps"\n\t\t{\n\t\t\t"3321460"\t\t"1"\n\t\t}\n\t}\n}\n'
                    % (steam.replace("\\", "\\\\"), other.replace("\\", "\\\\")))
        with open(os.path.join(other, "steamapps", "appmanifest_3321460.acf"), "w", encoding="utf-8") as f:
            f.write('"AppState"\n{\n\t"appid"\t\t"3321460"\n\t"installdir"\t\t"CD renamed"\n}\n')
        libs = gamefind.steam_libraries([steam])
        self.assertEqual([os.path.normcase(x) for x in libs], [os.path.normcase(steam), os.path.normcase(other)])
        self.assertEqual(gamefind.game_in_library(steam), "")
        self.assertEqual(gamefind.game_in_library(other), os.path.normpath(g))

    def test_the_mod_manager_from_its_registered_command(self):
        self.assertEqual(gamefind._exe_of_command('"C:\\Games\\DMM\\DMM.exe" "%1"'), "C:\\Games\\DMM\\DMM.exe")
        self.assertEqual(gamefind._exe_of_command("C:\\Tools\\Vortex.exe -d %1"), "C:\\Tools\\Vortex.exe")
        d = os.path.join(self.tmp.name, "DMM")
        os.makedirs(os.path.join(d, "mods"))
        self.assertEqual(gamefind.dmm_config(d), {})
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"modsPath": os.path.join(d, "mods"), "gamePath": "x"}, f)
        self.assertEqual(gamefind.dmm_config(d)["modsPath"], os.path.join(d, "mods"))

    def test_no_game_folder_means_no_exchange_folder(self):
        s = dict(settings_mod.DEFAULTS, gameDir="")
        self.assertEqual(settings_mod.bridge_dir(s), "")
        s["bridgeDir"] = os.path.join(self.tmp.name, "x")
        self.assertEqual(settings_mod.bridge_dir(s), os.path.join(self.tmp.name, "x"))
        s = dict(settings_mod.DEFAULTS, gameDir=self.tmp.name)
        self.assertTrue(settings_mod.bridge_dir(s).endswith(os.path.join("bin64", "CrimsonDialogue")))
        # a picked bin64 folder becomes the game folder when Settings are saved
        g = fake_game(os.path.join(self.tmp.name, "lib"))
        out, errors = settings_mod.validate({"gameDir": os.path.join(g, "bin64")})
        self.assertEqual((out["gameDir"], errors), (os.path.normpath(g), {}))


class Progress(unittest.TestCase):
    def test_the_line_list_and_the_map_move_forward_by_their_printed_lines(self):
        p = firststart.Setup._lines_progress
        self.assertIsNone(p("Reading C:\\x", {}))
        self.assertEqual(p("archive entries of interest: 123 (1.0s)", {}), 0.06)
        self.assertEqual(p("Done in 52.2s -> data/studio.db", {}), 1.0)
        m, st = firststart.Setup._map_progress, {}
        got = [m(x, st) for x in ("Reading the archive lists of g", "Drawing main tiles (a few minutes) ...",
                                  "  column 1/25", "  column 25/25", "Drawing abyss tiles (a few minutes) ...",
                                  "  column 5/5", "Wrote map.json, labels.json")]
        self.assertEqual(got[0], None)
        self.assertEqual([round(x, 2) for x in got[1:]], [0.05, 0.08, 0.8, 0.85, 0.98, 1.0])


class FirstStartPage(unittest.TestCase):
    """A Studio without a line list or catalogue shows the first-start page; with them, the Studio itself."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.tmp.name, "data")
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=os.path.join(cls.tmp.name, "no game"),
                                         bridgeDir=os.path.join(cls.tmp.name, "bridge", "CrimsonDialogue"),
                                         autoSaveToGame=False))
        cls.app = App(cls.data, keys_folder=os.path.join(cls.tmp.name, "keys"),
                      packs_dir=os.path.join(cls.tmp.name, "original"))
        cls.srv = make_server(cls.app, 0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.app.db.close()
        cls.tmp.cleanup()

    def call(self, method, path, body=None, raw=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        return r.status, (payload if raw else json.loads(payload or b"{}"))

    def test_the_page_the_steps_and_picking_the_game_folder(self):
        s, html = self.call("GET", "/", raw=True)
        self.assertEqual(s, 200)
        self.assertIn(b"First start", html)
        self.assertIn(b"/setup.js", html)
        self.assertEqual(self.call("GET", "/setup.js", raw=True)[0], 200)
        s, st = self.call("GET", "/api/setup")
        self.assertEqual(s, 200)
        self.assertTrue(st["needed"])
        self.assertEqual([x["id"] for x in st["steps"]], ["game", "lines", "catalog", "map", "regions"])
        # a folder that is not the game's is refused in words, and nothing is saved
        s, d = self.call("POST", "/api/setup/game-dir", {"path": self.tmp.name})
        self.assertEqual(s, 400)
        self.assertIn("not the game's folder", d["error"])
        s, d = self.call("POST", "/api/setup/game-dir", {"path": ""})
        self.assertEqual(s, 400)
        self.assertEqual(settings_mod.load(self.data, find_game=False)["gameDir"], os.path.join(self.tmp.name, "no game"))
        # the game's folder (picked as its bin64) is kept as the game folder itself
        g = fake_game(os.path.join(self.tmp.name, "lib"))
        self.app.setup.start = lambda with_map=True: self.app.setup.status()     # no builders in this test
        s, d = self.call("POST", "/api/setup/game-dir", {"path": os.path.join(g, "bin64")})
        self.assertEqual(s, 200, d)
        self.assertEqual(settings_mod.load(self.data)["gameDir"], os.path.normpath(g))
        self.assertEqual(d["gameDir"], os.path.normpath(g))
        # with a line list and a catalogue the address shows the Studio
        for p in (self.app.db.path, self.app.catalog.path):
            with open(p, "wb") as f:
                f.write(b"")
        try:
            s, html = self.call("GET", "/", raw=True)
            self.assertIn(b"/app.js", html)
            self.assertNotIn(b"/setup.js", html)
            self.assertFalse(self.call("GET", "/api/setup")[1]["needed"])
            m = self.call("GET", "/api/map")[1]
            self.assertFalse(m["ok"])
            self.assertTrue(m["canDraw"])
        finally:
            for p in (self.app.db.path, self.app.catalog.path):
                os.remove(p)

    def test_a_builder_that_fails_says_why_and_the_studio_goes_on(self):
        setup = firststart.Setup(self.app, python=sys.executable)
        ok = setup._script("catalog", ["check_python.py", "--kind", "nonsense"], None)
        self.assertFalse(ok)
        st = setup.status()
        self.assertEqual(next(x for x in st["steps"] if x["id"] == "catalog")["state"], "failed")
        self.assertIn("failed", st["error"])
        with open(os.path.join(self.data, firststart.LOG_NAME), encoding="utf-8") as f:
            self.assertIn("[catalog", f.read())


if __name__ == "__main__":
    unittest.main()
