"""The condition "Only during these scenes of the game" (CONTRACT.md 6t): the scenes in the game catalogue (search, details,
names), the checks, scripts, warnings, and the plugin's list being the web tool's; and the start "When a cutscene ends" (6u).
Temporary folders only."""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest

from catfixture import build_catalog
import fixture
import catalog
import convs
from catalog import Catalog
from test_packs import Base, HELLO

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
REPO = os.path.dirname(fixture.STUDIO)
BOSS, ARRIVAL = "cd_seq_quest_dawn_9000", "cd_seq_quest_dawn_0100"
MILKING = "cd_seq_basecamp_milking"


def ok(**kw):
    return convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)


class WithCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, cls.db)
        cls.cat = Catalog(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class SceneCatalogue(WithCatalogue):
    def keys(self, q, **kw):
        return [i["key"] for i in self.cat.search("scene", q, **kw)["items"]]

    def test_search(self):
        self.assertEqual(self.cat.info()["counts"]["scenes"], 4)                    # the entry that is no scene name is left out
        self.assertEqual([(k["value"], k["count"]) for k in self.cat.info()["sceneKinds"]], [("fight", 1), ("both", 1), ("cutscene", 2)])
        self.assertEqual(self.keys("")[-2:], ["cd_boss_nowhere_1", "cd_seq_basecamp_milking"])                    # without a quest: at the end
        for q in ("greymanes", "marius", "pailune castle", "dawn boss", "rematch", "cd_seq_quest_dawn_9000", "ludvig fight"):
            self.assertEqual(self.keys(q), [BOSS], q)
        self.assertEqual(sorted(self.keys("dawn")), [ARRIVAL, BOSS])                # by the quest's name
        self.assertEqual(self.keys("dawn", scene_kinds=["cutscene"]), [ARRIVAL])
        r = self.cat.search("scene", "behind you")["items"][0]                      # by what is said in it
        self.assertEqual((r["key"], r["match"]["who"]), (BOSS, "Marius"))

    def test_details(self):
        d = self.cat.details("scene", BOSS)
        it = d["item"]
        self.assertEqual((it["label"], it["kindLabel"], it["questLabel"], it["place"], it["people"], it["you"], it["rematch"]),
                         ("Fallen Greymanes", "Cutscene and fight", "Dawn", "Pailune Castle, Tribal State of Pailune", ["Ludvig", "Marius"], True, True))
        self.assertEqual((d["todo"], d["quest"]["label"], d["mission"], d["position"], d["region"], len(d["said"])),
                         (["Defeat Ludvig."], "Dawn", None, [10.0, 20.0, 30.0], 1103, 2))
        self.assertEqual(self.cat.details("scene", ARRIVAL)["item"]["place"], "The sky islands of the Abyss")
        for bad in ("cd_seq_gone", "Fallen Greymanes", 5):
            with self.assertRaises(LookupError):
                self.cat.details("scene", bad)

    def test_names_and_warnings(self):
        self.assertEqual(self.cat.find_one("scene", "Fallen Greymanes")["key"], BOSS)
        self.assertEqual(self.cat.find_one("scene", BOSS)["label"], "Fallen Greymanes")
        self.assertEqual(sorted(self.cat.resolve({"scene": [BOSS, "cd_gone", 4]})["scene"]), [BOSS])
        w = self.cat.warnings({"when": {"duringScenes": [BOSS, "cd_gone"], "combat": "fighting"}})
        self.assertEqual([x["message"] for x in w], ["cd_gone is not a known scene of the game (not in the game catalogue)."])
        w = self.cat.warnings({"when": {"duringScenes": [ARRIVAL], "combat": "fighting"}})
        self.assertIn("There is no fight in this scene", w[0]["message"])

    def test_a_catalogue_from_before(self):
        old = os.path.join(self.tmp.name, "old.db")
        shutil.copy(self.db, old)
        c = sqlite3.connect(old)
        c.execute("DROP TABLE scenes")
        meta = json.loads(c.execute("SELECT v FROM meta WHERE k='info'").fetchone()[0])
        c.execute("UPDATE meta SET v=? WHERE k='info'", (json.dumps(dict(meta, schema=5)),))
        c.commit()
        c.close()
        cat = Catalog(old)
        self.assertTrue(cat.needs_upgrade())
        with self.assertRaises(catalog.NoCatalog):
            cat.search("scene", "dawn")
        self.assertEqual(cat.resolve({"scene": [BOSS]}), {"scene": {}})
        self.assertEqual(cat.info()["sceneKinds"], [])

    def test_the_real_list(self):
        """data\\scenes.json (re\\gen_scenes.py) and the plugin's own list (src\\scene_data.h) hold the same scenes."""
        with open(os.path.join(REPO, "data", "scenes.json"), encoding="utf-8") as f:
            scenes = {s["key"]: s for s in json.load(f)["scenes"]}
        self.assertGreater(len(scenes), 1300)
        self.assertTrue(all(catalog.SCENE_RE.match(k) and s["en"] and s["cast"] and s["quest"] and s["pos"] for k, s in scenes.items()))
        bea = scenes["cd_seq_quest_bloodcoronation_3350_dlc"]
        self.assertEqual((bea["en"], bea["kind"], bea["todo"][0]), ("Discover Beatrice Azerian's Corpse", "both", "Defeat Bastier's men."))
        self.assertGreaterEqual(sum(1 for s in scenes.values() if s.get("rematch")), 60)
        self.assertFalse([k for k in scenes if "weather" in k or "_memory_" in k or "funcnpc_store" in k])
        with open(os.path.join(REPO, "src", "scene_data.h"), encoding="utf-8") as f:
            plugin = re.findall(r'\{"(cd_[a-z0-9_]+)", "((?:[^"\\]|\\.)*)"\}', f.read())
        self.assertEqual({k: n.replace('\\"', '"') for k, n in plugin}, {k: s["en"] for k, s in scenes.items()})

    def test_the_real_cutscenes(self):
        """The same for their cutscenes: a scene with several has them in both lists, in the same order."""
        with open(os.path.join(REPO, "data", "scenes.json"), encoding="utf-8") as f:
            scenes = json.load(f)["scenes"]
        self.assertTrue(all(0 <= i < len(s["said"]) for s in scenes for c in s.get("cuts", ()) for i in c["said"]))
        self.assertEqual([s["key"] for s in scenes if bool(s.get("cuts")) != (s["kind"] in ("cutscene", "both"))], [])
        with open(os.path.join(REPO, "src", "scene_data.h"), encoding="utf-8") as f:
            text = f.read()
        plugin = [(int(a), int(b), c == "true") for a, b, c in re.findall(r"\{(\d+), (\d+), (true|false), \d+, \d+\}", text)]
        keys = [k for k, _ in re.findall(r'\{"(cd_[a-z0-9_]+)", "((?:[^"\\]|\\.)*)"\}', text)]
        here = {s["key"]: s.get("cuts", ()) for s in scenes}
        self.assertEqual(plugin, [(i, n, bool(c.get("afterFight"))) for i, k in enumerate(keys) if len(here[k]) > 1 for n, c in enumerate(here[k], 1)])


class Cutscenes(WithCatalogue):
    def keys(self, q):
        return [i["key"] for i in self.cat.search("cutscene", q)["items"]]

    def test_list(self):
        """Each cutscene on its own, in the order of the story; silent ones too, except the camp's chores."""
        self.assertEqual(sorted(self.keys("")), [ARRIVAL, BOSS + "#1", BOSS + "#2", BOSS + "#3"])
        self.assertEqual(self.keys("fallen greymanes"), [BOSS + "#1", BOSS + "#2", BOSS + "#3"])
        self.assertEqual(self.keys("2nd cutscene"), [BOSS + "#2"])
        self.assertEqual(self.keys("pailune castle ludvig again"), [BOSS + "#1"])       # its people and place, and only its own lines
        r = self.cat.search("cutscene", "behind you")["items"]
        self.assertEqual([(x["key"], x["match"]["text"]) for x in r], [(BOSS + "#2", "Behind you!")])

    def test_details_and_names(self):
        d = self.cat.details("cutscene", BOSS + "#2")
        self.assertEqual((d["item"]["label"], d["item"]["which"], d["said"], d["quest"]["label"], d["position"], d["region"]),
                         ("Fallen Greymanes – 2nd cutscene", "2nd of 3 cutscenes, after a fight", [{"who": "Marius", "text": "Behind you!"}], "Dawn",
                          [10.0, 20.0, 30.0], 1103))
        self.assertEqual(self.cat.details("cutscene", BOSS + "#3")["said"], [])
        got = self.cat.resolve({"cutscene": [BOSS, BOSS + "#1", BOSS + "#4", ARRIVAL, MILKING, "Bad", 5]})["cutscene"]
        self.assertEqual({k: (x["label"], x["which"]) for k, x in got.items()},
                         {BOSS: ("Fallen Greymanes", "Any of its 3 cutscenes"), BOSS + "#1": ("Fallen Greymanes – 1st cutscene", "1st of 3 cutscenes"),
                          ARRIVAL: ("Arrival", "Cutscene"), MILKING: ("Milking", "Cutscene")})
        self.assertEqual(self.cat.find_one("cutscene", "Fallen Greymanes – 2nd cutscene")["key"], BOSS + "#2")
        self.assertEqual(self.cat.find_one("cutscene", BOSS + "#1")["key"], BOSS + "#1")
        for bad in (BOSS + "#0", BOSS + "#9", "Arrival", 5):
            with self.assertRaises(LookupError):
                self.cat.details("cutscene", bad)
        w = self.cat.warnings({"trigger": {"kind": "manual"}, "extraTriggers": [{"kind": "cutscene_ended", "cutscenes": [BOSS + "#1", BOSS + "#7"]}]})
        self.assertEqual(w, [{"field": "extraTriggers.0.cutscenes", "message": BOSS + "#7 is not a known cutscene of the game (not in the game catalogue)."}])

    def test_a_catalogue_from_before(self):
        old = os.path.join(self.tmp.name, "old6.db")
        shutil.copy(self.db, old)
        c = sqlite3.connect(old)
        c.execute("DROP TABLE cutscenes")
        meta = json.loads(c.execute("SELECT v FROM meta WHERE k='info'").fetchone()[0])
        c.execute("UPDATE meta SET v=? WHERE k='info'", (json.dumps(dict(meta, schema=6)),))
        c.commit()
        c.close()
        cat = Catalog(old)
        self.assertTrue(cat.needs_upgrade())
        with self.assertRaises(catalog.NoCatalog):
            cat.search("cutscene", "")
        self.assertEqual((cat.resolve({"cutscene": [ARRIVAL]}), len(cat.search("scene", "")["items"])), ({"cutscene": {}}, 4))


class Condition(Base):
    def test_checks(self):
        w = ok(when={"duringScenes": [BOSS, " " + BOSS, ARRIVAL]})["when"]
        self.assertEqual(w["duringScenes"], [BOSS, ARRIVAL])
        for bad in ([5], ["Fallen Greymanes"], ["weather"], 7):
            with self.assertRaises(convs.ValidationError) as cm:
                ok(when={"duringScenes": bad})
            self.assertIn("when.duringScenes", cm.exception.errors)
        cd = next(c for c in SPEC["conditions"] if c["name"] == "duringScenes")
        self.assertEqual((cd["type"], cd["catalog"], cd["needs"]), ("keys", "scene", "when:duringScenes"))

    def test_in_a_rotation_both_sides_must_allow_it(self):
        when, _notes, never = convs.member_when({"duringScenes": [BOSS, ARRIVAL]}, {"duringScenes": [ARRIVAL]})
        self.assertEqual((when["duringScenes"], never), ([ARRIVAL], None))
        self.assertTrue(convs.member_when({"duringScenes": [BOSS]}, {"duringScenes": [ARRIVAL]})[2])

    def test_the_page_gets_the_scenes_just_seen(self):
        a = self.app()
        os.makedirs(self.bridge, exist_ok=True)
        with open(os.path.join(self.bridge, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"contract": 2, "updatedMs": 0, "supports": [], "scenesSeen": [{"key": BOSS, "name": "x"}, "junk", {"key": 4}]}, f)
        self.assertEqual(a.game_status()["scenesSeen"], [{"key": BOSS, "name": "x"}])
        self.assertEqual(a.game_status()["cutscenesSeen"], [])


class CutsceneEnds(Base):
    def test_checks(self):
        t = ok(trigger={"kind": "cutscene_ended", "cutscenes": [BOSS + "#2", " " + BOSS + "#2", ARRIVAL]})["trigger"]
        self.assertEqual(t, {"kind": "cutscene_ended", "cutscenes": [BOSS + "#2", ARRIVAL]})
        self.assertEqual(ok(trigger={"kind": "cutscene_ended"})["trigger"], {"kind": "cutscene_ended", "cutscenes": []})
        for bad in ([5], ["Fallen Greymanes"], [BOSS + "#"], [BOSS + "#0"], [BOSS + "#123"], [BOSS + "#x"], 7):
            with self.assertRaises(convs.ValidationError) as cm:
                ok(trigger={"kind": "cutscene_ended", "cutscenes": bad})
            self.assertIn("trigger.cutscenes", cm.exception.errors)

    def test_in_a_rotation(self):
        """One cutscene in a rotation for any of them plays at that one, ahead of the rotation (CONTRACT.md 6l)."""
        any_, one = {"kind": "cutscene_ended", "cutscenes": []}, {"kind": "cutscene_ended", "cutscenes": [BOSS + "#2"]}
        self.assertEqual([convs.member_role(*x) for x in ((one, any_), (any_, any_), (one, one), (any_, one))], ["particular", "backup", "backup", "backup"])

    def test_scripts(self):
        import banter
        d = banter.Dialogue("After").say("Kliff", "Hello there.").on_cutscene_end("Fallen Greymanes – 2nd cutscene", ARRIVAL)
        self.assertEqual(d._lookups, [("trigger", "cutscenes", "cutscene", ["Fallen Greymanes – 2nd cutscene", ARRIVAL])])

    def test_the_page_gets_the_cutscenes_just_seen(self):
        a = self.app()
        os.makedirs(self.bridge, exist_ok=True)
        with open(os.path.join(self.bridge, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"contract": 2, "updatedMs": 0, "supports": [], "cutscenesSeen": [{"key": BOSS + "#2", "ms": 5}, 3, {}]}, f)
        self.assertEqual(a.game_status()["cutscenesSeen"], [{"key": BOSS + "#2", "ms": 5}])


class DuringACutscene(Base):
    """The start "During a cutscene" and thoughts (CONTRACT.md 6x)."""
    CUT, LINE = BOSS + "#2", "dawn_9000_npc_01_00030"

    def test_checks(self):
        t = ok(trigger={"kind": "in_cutscene", "cutscenes": [self.CUT, " " + self.CUT], "after": " %s " % self.LINE, "seconds": 4.5})["trigger"]
        self.assertEqual(t, {"kind": "in_cutscene", "cutscenes": [self.CUT], "after": self.LINE, "seconds": 4.5})
        self.assertEqual(ok(trigger={"kind": "in_cutscene", "cutscenes": [self.CUT]})["trigger"], {"kind": "in_cutscene", "cutscenes": [self.CUT], "after": "", "seconds": 0})
        for field, bad in (("cutscenes", {"cutscenes": []}), ("cutscenes", {"cutscenes": ["Dawn"]}), ("seconds", {"seconds": -1}), ("seconds", {"seconds": 601}), ("seconds", {"seconds": "x"}),
                           ("after", {"after": 5}), ("after", {"after": "hello world"})):
            with self.assertRaises(convs.ValidationError) as cm:
                ok(trigger=dict({"kind": "in_cutscene", "cutscenes": [self.CUT]}, **bad))
            self.assertIn("trigger." + field, cm.exception.errors)

    def test_a_thought(self):
        steps = ok(steps=[dict(HELLO, thought=True), dict(HELLO, thought=False), HELLO])["steps"]
        self.assertEqual([s.get("thought") for s in steps], [True, None, None])

    def test_the_one_who_said_it(self):
        """Their line needs a start that hears somebody: the cutscene counted from its beginning does not."""
        conv = lambda **t: {"trigger": dict({"kind": "in_cutscene", "cutscenes": [self.CUT]}, **t), "steps": [dict(HELLO, speaker=convs.HEARD)]}
        self.assertEqual(convs.heard_warnings(conv(after=self.LINE)), [])
        self.assertEqual([w["field"] for w in convs.heard_warnings(conv(after=""))], ["steps[0]"])

    def test_scripts(self):
        import banter
        d = banter.Dialogue("In it").say("Kliff", "Hello there.").think("Kliff", "Hello there.").during_cutscene("Fallen Greymanes – 2nd cutscene", seconds=4.5, after=self.LINE)
        self.assertEqual(d._lookups, [("trigger", "cutscenes", "cutscene", ["Fallen Greymanes – 2nd cutscene"])])
        self.assertEqual({k: d._trigger[k] for k in ("kind", "after", "seconds")}, {"kind": "in_cutscene", "after": self.LINE, "seconds": 4.5})
        self.assertEqual(d._thoughts, {1})


if __name__ == "__main__":
    unittest.main()
