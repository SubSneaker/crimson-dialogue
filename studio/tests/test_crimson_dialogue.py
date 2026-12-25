"""Web tool 0.4.0, the public alpha "Crimson Dialogue" (CONTRACT.md 6o): what moves from the names used before.

- The exchange folder with the plugin is <game>\\bin64\\CrimsonDialogue; a saved setting that names ...\\bin64\\CDBanter is
  moved to it once (and saved), any other folder stays as it was.
- The mod manager's folders are "Crimson Dialogue Lines" / "Crimson Dialogue My Lines". An old one ("CDBanter Lines" /
  "CDBanter My Lines") whose new one is not there yet counts as installed until the next install, which renames it on
  disk (no sound file in two mods), gives its mod.json the new title and says once, in plain words, to tick it in the mod
  manager and press Mount. When both are there, nothing is renamed.
- No version before 0.4.0 in what a player reads on the page.
Temporary folders only."""
import json
import os
import re
import sys
import unittest

from test_packs import Base, wav
import recordings as rm
import recordings_install as inst
import settings as settings_mod
import studio as studio_mod

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), "web")


class ExchangeFolder(Base):
    def test_default_and_a_saved_old_folder_moves_once(self):
        s = dict(settings_mod.DEFAULTS, gameDir=r"D:\Games\Crimson Desert")
        self.assertEqual(settings_mod.bridge_dir(s), os.path.join(r"D:\Games\Crimson Desert", "bin64", "CrimsonDialogue"))
        game = os.path.join(self.tmp.name, "Crimson Desert")
        for old in (os.path.join(game, "bin64", "CDBanter"), os.path.join(game, "bin64", "cdbanter") + os.sep):
            settings_mod.save(self.data, dict(settings_mod.load(self.data), bridgeDir=old))
            s = settings_mod.load(self.data)
            self.assertEqual(s["bridgeDir"], os.path.join(game, "bin64", "CrimsonDialogue"))
            with open(settings_mod.path(self.data), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["bridgeDir"], os.path.join(game, "bin64", "CrimsonDialogue"))   # saved
        # any other folder, also one named CDBanter elsewhere, stays as it was
        for keep in (os.path.join(self.tmp.name, "bridge", "CDBanter"), os.path.join(game, "bin64", "MyFolder"), ""):
            settings_mod.save(self.data, dict(settings_mod.load(self.data), bridgeDir=keep))
            self.assertEqual(settings_mod.load(self.data)["bridgeDir"], keep)

    def test_the_studio_reads_the_game_from_the_new_folder(self):
        game = os.path.join(self.tmp.name, "game")
        old, new = os.path.join(game, "bin64", "CDBanter"), os.path.join(game, "bin64", "CrimsonDialogue")
        os.makedirs(old)
        os.makedirs(new)
        settings_mod.save(self.data, dict(settings_mod.load(self.data), gameDir=game, bridgeDir=old))
        with open(os.path.join(new, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"contract": 2, "plugin": "0.4.0", "updatedMs": 1, "supports": ["rotations"]}, f)
        a = self.app()
        self.assertEqual(settings_mod.bridge_dir(a.settings), new)
        self.assertEqual(a.bridge.status()["folder"], new)
        self.assertEqual(a.bridge.plugin_contract(), 2)
        self.assertEqual(a.route("GET", "/api/settings", {}, None)["bridgeFolder"], new)
        a.publish(force=True)
        self.assertTrue(os.path.isfile(os.path.join(new, "conversations.json")))
        self.assertFalse(os.path.exists(os.path.join(old, "conversations.json")))


class ModFolders(Base):
    LANGS = ["english(us)", "korean"]

    def old_install(self, store, name, recs):
        """What web tool 0.8.x installed: the lines in a folder under the old name."""
        root = os.path.join(self.mods, name)
        for lang in self.LANGS:
            d = os.path.join(root, "files", "sound", "windows", lang)
            os.makedirs(d, exist_ok=True)
            for r in recs:
                with open(store.path("game", r), "rb") as f, open(os.path.join(d, rm.game_file_name(r)), "wb") as g:
                    g.write(f.read())
        with open(os.path.join(root, "mod.json"), "w", encoding="utf-8") as f:
            json.dump({"modinfo": {"title": name, "version": "0.1.0", "author": "CDBanter Studio",
                                   "description": "Your own recorded lines for CDBanter."}}, f)
        return root

    def test_an_old_folder_is_renamed_on_install_and_said_once(self):
        a = self.app()
        store = a.recordings.store
        mine = store.add(wav(), "m.wav", speaker="Kliff", caption="Mine.")
        old = self.old_install(store, "CDBanter My Lines", [mine])
        voiced = store.voiced()
        # before installing: the lines in the old folder count as installed, the plan says what will happen
        self.assertEqual(inst.pending_renames(self.mods), {"Crimson Dialogue My Lines": "CDBanter My Lines"})
        self.assertEqual(inst.state_by_line_key(voiced, self.mods, self.LANGS)[mine["lineKey"]], "installed")
        plan = inst.plan(voiced, self.mods, self.LANGS)
        self.assertFalse(plan["nothingToDo"])
        self.assertEqual(plan["renames"], [{"from": "CDBanter My Lines", "to": "Crimson Dialogue My Lines"}])
        mine_folder = next(f for f in plan["folders"] if f["name"] == "Crimson Dialogue My Lines")
        self.assertEqual((mine_folder["renameFrom"], mine_folder["write"], mine_folder["unchanged"]), ("CDBanter My Lines", [], 2))
        self.assertTrue(mine_folder["modJson"])                    # its title changes
        # not while the game runs: nothing renamed
        with self.assertRaises(inst.InstallError):
            inst.install(voiced, self.mods, self.LANGS, is_game_running=lambda: True)
        self.assertTrue(os.path.isdir(old))
        res = inst.install(voiced, self.mods, self.LANGS, is_game_running=lambda: False)
        new = os.path.join(self.mods, "Crimson Dialogue My Lines")
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.isfile(os.path.join(new, "files", "sound", "windows", "korean", rm.game_file_name(mine))))
        self.assertEqual(res["written"], 0)                         # the sound files moved with the folder
        self.assertEqual(res["renamed"], [{"from": "CDBanter My Lines", "to": "Crimson Dialogue My Lines"}])
        with open(os.path.join(new, "mod.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["modinfo"]["title"], "Crimson Dialogue My Lines")
        self.assertIn("“CDBanter My Lines” is now called “Crimson Dialogue My Lines”", res["message"])
        self.assertIn("tick “Crimson Dialogue My Lines”", res["message"])
        self.assertIn("press Mount", res["message"])
        # said once: the next install has nothing to rename
        res = inst.install(voiced, self.mods, self.LANGS, is_game_running=lambda: False)
        self.assertEqual(res["renamed"], [])
        self.assertNotIn("now called", res["message"])
        self.assertTrue(inst.plan(voiced, self.mods, self.LANGS)["nothingToDo"])
        self.assertEqual(inst.state_by_line_key(voiced, self.mods, self.LANGS)[mine["lineKey"]], "installed")

    def test_both_folders_there_nothing_is_renamed(self):
        a = self.app()
        store = a.recordings.store
        mine = store.add(wav(), "m.wav", speaker="Kliff", caption="Mine.")
        old = self.old_install(store, "CDBanter My Lines", [mine])
        os.makedirs(os.path.join(self.mods, "Crimson Dialogue My Lines"))
        self.assertEqual(inst.pending_renames(self.mods), {})
        res = inst.install(store.voiced(), self.mods, self.LANGS, is_game_running=lambda: False)
        self.assertEqual(res["renamed"], [])
        self.assertTrue(os.path.isdir(old))                         # not touched
        self.assertTrue(os.path.isfile(os.path.join(self.mods, "Crimson Dialogue My Lines", "files", "sound", "windows",
                                                    "korean", rm.game_file_name(mine))))

    def test_through_the_page(self):
        a = self.app()
        store = a.recordings.store
        a.recordings.set_options({"voiceFolders": self.LANGS, "modsDir": self.mods})     # temporary folders only
        mine = store.add(wav(), "m.wav", speaker="Kliff", caption="Mine.")
        self.old_install(store, "CDBanter My Lines", [mine])
        a.recordings.is_game_running = lambda: False
        self.assertEqual(a.recording_install_status()["items"][mine["lineKey"]], "installed")
        plan = a.route("GET", "/api/recordings/install-plan", {}, None)
        self.assertEqual(plan["renames"][0]["to"], "Crimson Dialogue My Lines")
        res = a.route("POST", "/api/recordings/install", {}, {})
        self.assertIn("is now called “Crimson Dialogue My Lines”", res["message"])


class Words(unittest.TestCase):
    def test_the_page_names_no_version_before_0_4_0(self):
        """What a player reads names no plugin or web tool version before 0.4.0 (comments may)."""
        sys.path.insert(0, HERE)
        from test_page import visible_text, SCRIPTS
        for n in SCRIPTS + ("index.html",):
            with open(os.path.join(WEB, n), encoding="utf-8") as f:
                text = visible_text(f.read()) if n.endswith(".js") else f.read()
            self.assertNotRegex(text, r"(?i)\b(plugin|web tool|studio)\s+0\.[5-9]\.\d+", n)
            self.assertNotRegex(text, r"\b0\.(9|8|7|6|5)\.\d+\b(?!-e2e)", n)
            self.assertNotIn("CDBanter Studio", text, n)

    def test_the_version(self):
        self.assertEqual(studio_mod.VERSION, "0.5.0")
        # what the mod manager shows beside the voices and the changed cutscenes (the author, 2026-12-25: it still said 0.4.0)
        import cutscenes
        import recordings_install as inst
        for mod in list(inst.MOD_JSONS.values()) + [cutscenes.MOD_JSON]:
            self.assertEqual(mod["modinfo"]["version"], studio_mod.VERSION, mod["modinfo"]["title"])
        with open(os.path.join(os.path.dirname(HERE), "README.md"), encoding="utf-8") as f:
            self.assertEqual(f.readline().strip(), "# Crimson Dialogue Studio 0.5.0")


if __name__ == "__main__":
    unittest.main()
