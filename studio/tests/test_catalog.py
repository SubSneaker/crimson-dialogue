"""The game catalogue: building it from its source files, searching, resolving keys, warnings; steps, kinds of quest and
bosses (web tool 0.6.8)."""
import os
import tempfile
import unittest

from catfixture import build_catalog, write_sources
import catalog
from catalog import Catalog, NoCatalog


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, cls.db)
        cls.cat = Catalog(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.cat.close()
        cls.tmp.cleanup()

    def test_build_counts_and_info(self):
        info = self.cat.info()
        self.assertTrue(info["ok"])
        self.assertEqual(info["counts"], {"quests": 15, "missions": 19, "knowledge": 3, "regions": 7, "towns": 2, "memories": 3, "scenes": 4, "cutscenes": 4,
                                          "steps": 9, "bosses": 9, "questKinds": 15, "memoriesWithLines": 2,
                                          "knowledgeTexts": 2, "missionTexts": 1})
        self.assertEqual((info["schema"], info["upToDate"]), (catalog.SCHEMA_VERSION, True))
        self.assertEqual([c["label"] for c in info["chapters"]], ["Prologue: Dead of Night", "Chapter 7: Homecoming"])

    def test_only_regions_and_place_chain(self):
        r = self.cat.resolve({"region": [1102, 3, 50000, 14000, 1]})["region"]
        self.assertEqual(sorted(r), ["1", "1102", "14000"])  # the field and the node are not regions
        self.assertEqual(r["1102"]["path"], "City of Pailune - Pailune - Tribal State of Pailune")
        self.assertEqual((r["1102"]["kind"], r["1102"]["town"]), ("place", True))
        self.assertEqual(r["1"]["path"], "Continent of Pywel")

    def test_markup_is_stripped(self):
        self.assertEqual(catalog.english("{StaticInfo:Knowledge:K_X#Ethereal Pathway}"), "Ethereal Pathway")
        self.assertEqual(self.cat.resolve({"mission": [1000207]})["mission"]["1000207"]["label"], "Driving out the Shadows")

    def test_search(self):
        q = self.cat.search("quest", "")
        self.assertEqual([i["key"] for i in q["items"]][:4], [10001, 1000579, 1000597, 1000099])  # story order first
        self.assertEqual(q["items"][2]["detail"], "Chapter 7: Homecoming · story #21")
        self.assertEqual([i["key"] for i in self.cat.search("quest", "", after_story=21)["items"]], [1000099])
        self.assertEqual(self.cat.search("quest", "dawn")["items"][0]["key"], 1000597)  # exact name, story first
        self.assertEqual(self.cat.search("quest", "jackal")["items"][0]["key"], 1000597)  # internal name
        self.assertEqual(self.cat.search("quest", "1000099")["items"][0]["key"], 1000099)  # key
        self.assertEqual(self.cat.search("quest", "decisive battle")["total"], 1)  # every word
        self.assertEqual(self.cat.search("quest", "100%_")["total"], 0)  # odd input
        self.assertEqual(self.cat.search("quest", "", limit=2, offset=2)["items"][0]["key"], 1000597)
        m = self.cat.search("mission", "shadows")["items"]
        self.assertEqual(m[0]["questLabel"], "Dawn")
        self.assertEqual(self.cat.search("mission", "", quest=1000597)["total"], 3)
        self.assertEqual(self.cat.search("knowledge", "ethereal")["total"], 2)
        self.assertEqual(self.cat.search("region", "pailune")["items"][0]["kind"], "country")
        self.assertEqual({i["key"] for i in self.cat.search("region", "", town=True)["items"]}, {1102, 1103})
        self.assertEqual(self.cat.towns(), [1102, 1103])
        with self.assertRaises(ValueError):
            self.cat.search("monster", "")

    def test_find_one(self):
        self.assertEqual(self.cat.find_one("quest", "Dawn")["key"], 1000597)  # the main-story one wins
        self.assertEqual(self.cat.find_one("quest", 1000099)["key"], 1000099)
        self.assertEqual(self.cat.find_one("region", "City of Pailune")["key"], 1102)
        self.assertEqual(self.cat.find_one("mission", "Shadows Over Pailune")["key"], 1000004)
        with self.assertRaises(LookupError) as cm:
            self.cat.find_one("knowledge", "Ethereal Pathway")
        self.assertIn("Use the number", str(cm.exception))
        with self.assertRaises(LookupError):
            self.cat.find_one("quest", "Nothing like this")
        with self.assertRaises(LookupError):
            self.cat.find_one("quest", 42)

    def test_warnings(self):
        w = self.cat.warnings({"trigger": {"kind": "enter_region", "regions": [1102, 3]},
                               "when": {"questsDone": [1000099], "questsNotDone": [1000597], "knowledgeKnown": [9]}})
        msgs = " | ".join(x["message"] for x in w)
        self.assertIn("3 is not a known place", msgs)
        self.assertIn("9 is not a known knowledge entry", msgs)
        self.assertIn("may never be open", msgs)
        self.assertEqual(self.cat.warnings({"trigger": {"kind": "manual"},
                                            "when": {"questsDone": [1000597], "questsNotDone": [1000099]}}), [])

    def test_missing_catalogue_and_sources(self):
        c = Catalog(os.path.join(self.tmp.name, "nothing.db"))
        self.assertFalse(c.info()["ok"])
        self.assertIn("not built yet", c.info()["message"])
        self.assertEqual(c.warnings({"when": {"questsDone": [1]}}), [])
        with self.assertRaises(NoCatalog):
            c.search("quest", "x")
        with self.assertRaises(NoCatalog):
            catalog.build(os.path.join(self.tmp.name, "x.db"), os.path.join(self.tmp.name, "none.json"),
                          os.path.join(self.tmp.name, "none2.json"), log=lambda *a: None)

    def test_rebuild_replaces_the_file(self):
        db = os.path.join(self.tmp.name, "again.db")
        s, p = write_sources(os.path.join(self.tmp.name, "src2"))
        catalog.build(db, s, p, log=lambda *a: None)
        catalog.build(db, s, p, log=lambda *a: None)
        self.assertFalse(os.path.exists(db + ".building"))
        self.assertEqual(Catalog(db).info()["counts"]["quests"], 15)

    # ---------------------------------------------------------------- web tool 0.6.8: steps, kinds of quest, bosses
    def test_steps_are_found_by_the_step_lists_not_by_key_size(self):
        r = self.cat.resolve({"mission": [1001748, 4294900001, 4294964935, 1000148]})["mission"]
        kutum = r["1001748"]       # a small key, in "Beneath the Dig Site"'s step list (no parent written in the file)
        self.assertEqual((kutum["step"], kutum["parent"], kutum["stepIndex"]), (True, 1001108, 0))
        self.assertEqual(kutum["detail"], "step 1 of “Beneath the Dig Site” · “Trembles from Below”")
        self.assertFalse(r["4294900001"]["step"])      # a big key in no step list is a mission of its own
        self.assertEqual(r["4294900001"]["detail"], "part of “Trembles from Below” · mission 2")
        self.assertEqual((r["4294964935"]["step"], r["4294964935"]["parentLabel"]), (True, "King of the Fallen Kingdom"))
        # each mission comes with its steps right under it, in the game's order (not in key order)
        self.assertEqual([i["key"] for i in self.cat.search("mission", "", quest=1000894)["items"]],
                         [1000147, 4294964941, 4294964940, 1000148, 4294964935, 4294964934])
        self.assertEqual([i["stepIndex"] for i in self.cat.search("mission", "", quest=1000044)["items"]],
                         [None, 0, None, 0, 1])
        # a search keeps a mission's steps together under it too
        self.assertEqual([i["label"] for i in self.cat.search("mission", "kutum")["items"]],
                         ["Beneath the Dig Site", "Defeat Kutum", "Report the dig site"])
        # a mission found by its name brings its steps along; a quest found by its name its missions and steps
        self.assertEqual([i["key"] for i in self.cat.search("mission", "king of the fallen")["items"]],
                         [1000148, 4294964935, 4294964934])
        self.assertEqual(self.cat.search("mission", "lord amidst")["total"], 6)
        self.assertEqual([i["key"] for i in self.cat.search("mission", "staglord")["items"]], [4294964935])

    def test_kinds_of_quest_descriptions_and_names_told_apart(self):
        kinds = {k["value"]: k for k in self.cat.info()["questKinds"]}
        self.assertEqual(list(kinds)[:3], ["main", "special", "territory_boss"])       # the picker's order
        self.assertEqual((kinds["research"]["count"], kinds["research"]["label"], kinds["internal"]["shown"]),
                         (2, "Research", False))
        r = self.cat.resolve({"quest": [1000597, 1000894, 1000011, 1000031, 1001029, 2000001, 1000670]})["quest"]
        self.assertEqual(r["1000597"]["description"], "Pailune waits for dawn.")     # the game's markup taken out
        self.assertEqual((r["1000894"]["kind"], r["1000894"]["kindLabel"], r["1000894"]["show"]),
                         ("territory_boss", "Territory and boss quest", True))
        self.assertEqual(r["1000894"]["detail"], "Territory and boss quest")
        self.assertEqual(r["1000011"]["tellApart"], "Halted Red Seaweed Research")   # no country: its first mission
        self.assertEqual(r["1000031"]["detail"], "Research quest · Halted Gold Vein Research")
        self.assertEqual(r["1001029"]["tellApart"], "Hernand")                       # Quest_Node_ThiefCamp_Her
        self.assertEqual(r["1000597"]["tellApart"], "Chapter 7: Homecoming")         # the story's "Dawn" ...
        self.assertEqual(r["2000001"]["tellApart"], "Quest_Side_Dawn")               # ... and the other one
        self.assertEqual(r["1000894"]["tellApart"], "")                              # a name of its own
        self.assertFalse(r["1000670"]["show"])

    def test_quest_and_mission_filters(self):
        every = self.cat.search("quest", "", limit=100)
        self.assertEqual(every["total"], 15)                       # no filter: as before (the story window)
        shown = self.cat.search("quest", "", limit=100, shown=True)
        self.assertEqual(shown["total"], 13)                       # internal entries left out
        self.assertNotIn(1000670, [i["key"] for i in shown["items"]])
        self.assertEqual([i["key"] for i in shown["items"]][:4], [10001, 1000579, 1000597, 1000099])  # story first
        self.assertEqual([i["key"] for i in shown["items"]][4:7], [1000394, 1000894, 1000044])         # then by kind, name
        res = self.cat.search("quest", "", quest_kinds=["research", "camp"], shown=True)
        self.assertEqual({i["kind"] for i in res["items"]}, {"research", "camp"})
        self.assertEqual(res["total"], 4)
        self.assertEqual(self.cat.search("quest", "halted", quest_kinds=["main"])["total"], 0)
        self.assertEqual(self.cat.search("quest", "seaweed")["items"][0]["key"], 1000011)   # found by what tells it apart
        self.assertEqual(self.cat.search("quest", "", quest_kinds=["nonsense"])["total"], 15)  # unknown kinds: ignored
        m = self.cat.search("mission", "", quest_kinds=["special"], shown=True)
        self.assertEqual({i["quest"] for i in m["items"]}, {1000394})
        self.assertEqual((m["items"][0]["questKind"], m["items"][0]["questShow"]), ("special", True))

    def test_bosses(self):
        res = self.cat.bosses()
        self.assertEqual(res["regions"], ["Hernand", "Pailune", "Demeniss", "Continent of Pywel", "Great Ocean"])
        b = {x["key"]: x for x in res["items"]}
        self.assertEqual(len(b), 9)                                # the one without a number is left out
        saigord = b[2147483241]
        self.assertEqual((saigord["label"], saigord["kindLabel"], saigord["canPick"], saigord["caveat"]),
                         ("Saigord the Staglord", "World boss", True, ""))
        self.assertEqual(saigord["fights"], [{"value": "first", "label": "", "notLabel": "", "missions": [4294964935],
                                              "quests": [], "where": "the step “Defeat Saigord the Staglord” of “Lord Amidst the Ruins”"}])
        # fought twice: first fight (the default) and later fight
        self.assertEqual([(f["value"], f["missions"]) for f in b[10]["fights"]], [("first", [4294964331]), ("later", [1004336])])
        # three foes beaten in one quest: all three (the default), or each one
        reapers = b[1000543]["fights"]
        self.assertEqual([(f["value"], f["label"], f["notLabel"]) for f in reapers][0], ("all", "All three", "None of the three yet"))
        self.assertEqual(reapers[0]["missions"], [4294965964, 4294965961, 4294965958])
        self.assertEqual([f["value"] for f in reapers[1:]], ["full-moon-reaper", "half-moon-reaper", "new-moon-reaper"])
        # less certain ones carry a short reason; the one the game keeps no record of cannot be picked
        self.assertEqual(b[2147483244]["caveat"], "counts when the whole mission ends")
        self.assertEqual(b[1006033]["caveat"], "its camp can be retaken")
        self.assertTrue(b[1006033]["dlc"])
        self.assertEqual(b[1006033]["fights"][0]["where"], "an unnamed step of “Re-blockaded - Ghadir-jahr Camp”")
        self.assertEqual((b[2147483271]["canPick"], b[2147483271]["caveat"], b[2147483271]["fights"]),
                         (False, "no record in the game", []))
        self.assertEqual(b[1006029]["kind"], "ocean")
        # a "later fight" in the same mission is the end of the same fight: one fight only
        self.assertEqual([f["value"] for f in b[1001079]["fights"]], ["first"])
        self.assertEqual(self.cat.search("boss", "staglord")["items"][0]["key"], 2147483241)
        self.assertEqual(self.cat.search("boss", "pailune")["total"], 2)
        self.assertEqual(self.cat.find_one("boss", "Myurdin")["key"], 10)
        self.assertEqual(self.cat.resolve({"boss": [{"boss": 10}, 1000543, 99]})["boss"].keys(), {"10", "1000543"})

    def test_boss_warnings(self):
        def msgs(when, trig=None):
            return " | ".join(w["message"] for w in self.cat.warnings({"trigger": trig or {"kind": "manual"}, "when": when}))
        self.assertEqual(msgs({"bossesBeaten": [{"boss": 2147483241}, {"boss": 10, "fight": "later"}]}), "")
        self.assertIn("99 is not a known boss", msgs({"bossesBeaten": [{"boss": 99}]}))
        self.assertIn("keeps no record of beating this boss", msgs({"bossesNotBeaten": [{"boss": 2147483271}]}))
        self.assertIn("has no fight called “middle”", msgs({"bossesBeaten": [{"boss": 10, "fight": "middle"}]}))
        self.assertIn("not a known boss", msgs({}, {"kind": "boss_defeated", "bosses": [{"boss": 5}]}))
        # beaten and not beaten at once: through the boss lists, or through the story window's missions
        self.assertIn("can never play", msgs({"bossesBeaten": [{"boss": 1000543, "fight": "half-moon-reaper"}],
                                              "bossesNotBeaten": [{"boss": 1000543}]}))
        self.assertIn("can never play", msgs({"bossesBeaten": [{"boss": 2147483241}], "missionsNotDone": [4294964935]}))
        self.assertIn("can never play", msgs({"bossesNotBeaten": [{"boss": 2147483241}], "missionsDone": [4294964935]}))
        # the first fight beaten, the later one not yet: fine
        self.assertEqual(msgs({"bossesBeaten": [{"boss": 10}], "bossesNotBeaten": [{"boss": 10, "fight": "later"}]}), "")

    def test_an_older_catalogue_asks_to_be_built_again(self):
        import sqlite3
        db = os.path.join(self.tmp.name, "old.db")
        c = sqlite3.connect(db)
        c.executescript("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT); CREATE TABLE chapters (chapter INTEGER, en TEXT, name TEXT);"
                        "CREATE TABLE quests (key INTEGER PRIMARY KEY, name TEXT, en TEXT, chapter INTEGER, chapter_en TEXT,"
                        " order_in_chapter INTEGER, story_order INTEGER, grp TEXT, missions INTEGER, search TEXT);"
                        "CREATE TABLE missions (key INTEGER PRIMARY KEY, name TEXT, en TEXT, quest INTEGER, order_in_quest INTEGER,"
                        " objective INTEGER, parent INTEGER, story_major INTEGER, story_minor INTEGER, search TEXT);"
                        "CREATE TABLE memories (key TEXT PRIMARY KEY, en TEXT, grp TEXT, knowledge INTEGER, item INTEGER,"
                        " item_name TEXT, lines INTEGER, search TEXT);")
        c.execute("INSERT INTO meta VALUES ('info', ?)", ('{"builtAt": "x", "counts": {}}',))
        c.execute("INSERT INTO quests VALUES (1000597, 'Q', 'Dawn', 7, 'Homecoming', 1, 21, '', 1, 'dawn')")
        c.execute("INSERT INTO missions VALUES (5, 'M', 'Step', 1000597, NULL, 1, 4, NULL, NULL, 'step')")
        c.commit()
        c.close()
        old = Catalog(db)
        self.assertEqual((old.schema(), old.needs_upgrade(), old.has_bosses()), (2, True, False))
        self.assertFalse(old.info()["upToDate"])
        self.assertEqual(old.search("quest", "", shown=True, quest_kinds=["main"])["total"], 1)  # still searchable
        self.assertTrue(old.search("mission", "")["items"][0]["step"])
        with self.assertRaises(NoCatalog) as cm:
            old.bosses()
        self.assertIn("Build it again", str(cm.exception))
        self.assertEqual(old.warnings({"when": {"bossesBeaten": [{"boss": 10}]}}), [])
        self.assertFalse(Catalog(self.db).needs_upgrade())


if __name__ == "__main__":
    unittest.main()
