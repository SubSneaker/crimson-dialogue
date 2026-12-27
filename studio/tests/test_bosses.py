"""Web tool 0.6.8: bosses. The conditions "These bosses are beaten" / "These bosses are not beaten yet" and the start
"After defeating a boss" are kept in a dialogue as the bosses picked; when written for the game they become the quest
steps the game marks each defeat with (missionsDone / missionsNotDone, and "a quest or mission is finished"), joined
with the other quest conditions. The plugin is not changed (CONTRACT.md 1). The quest and boss pickers' API. Temporary
folders only; the bosses are the made-up ones of catfixture.BOSSES."""
import os
import unittest

from catfixture import build_catalog
import fixture  # noqa: F401
import banter
import convs
from convs import BossProblem, ValidationError, bosses_for_plugin
from test_packs import Base, HELLO, ROAD, WHERE

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
SAIGORD, SKULL, TERVIS, MYURDIN, REAPERS, GEAGO, KUTUM = 2147483241, 2147483244, 2147483271, 10, 1000543, 1006033, 2147483275
REAPER_STEPS = [4294965964, 4294965961, 4294965958]


def ok(**kw):
    return convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)


def errors(**kw):
    try:
        convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected the checks to refuse it")


class Checks(unittest.TestCase):
    def test_kept_as_picked(self):
        w = ok(when={"bossesBeaten": [{"boss": SAIGORD}, {"boss": str(MYURDIN), "fight": "later"}, SAIGORD],
                     "bossesNotBeaten": [REAPERS]})["when"]
        # readable fields of their own; a bare number is a boss with its main fight; repeats dropped
        self.assertEqual(w, {"bossesBeaten": [{"boss": SAIGORD}, {"boss": MYURDIN, "fight": "later"}],
                             "bossesNotBeaten": [{"boss": REAPERS}]})
        self.assertEqual(list(w), ["bossesBeaten", "bossesNotBeaten"])
        t = ok(trigger={"kind": "boss_defeated", "bosses": [{"boss": SAIGORD, "fight": ""}]})["trigger"]
        self.assertEqual(t, {"kind": "boss_defeated", "bosses": [{"boss": SAIGORD}]})
        # the first fight beaten, the later one not yet: a window between two fights
        w = ok(when={"bossesBeaten": [{"boss": MYURDIN}], "bossesNotBeaten": [{"boss": MYURDIN, "fight": "later"}]})["when"]
        self.assertEqual(len(w), 2)

    def test_mistakes(self):
        for bad in (["Saigord"], [{"boss": 0}], [{"boss": True}], [{"boss": SAIGORD, "fight": "Later Fight"}],
                    [{"boss": SAIGORD, "level": 3}], "x"):
            self.assertIn("when.bossesBeaten", errors(when={"bossesBeaten": bad}), bad)
        e = errors(when={"bossesBeaten": [{"boss": SAIGORD}], "bossesNotBeaten": [{"boss": SAIGORD}]})
        self.assertIn("can never be true", e["when.bossesNotBeaten"])
        self.assertIn("pick at least one", errors(trigger={"kind": "boss_defeated", "bosses": []})["trigger.bosses"])
        # "all three" waits for the last of them, so it stands alone in a start
        e = errors(trigger={"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "all"}, {"boss": SAIGORD}]})
        self.assertIn("only boss here", e["trigger.bosses"])
        ok(trigger={"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "all"}]})


class Translating(unittest.TestCase):
    """bosses_for_plugin with the fixture's bosses (what catalog.Catalog.boss_map gives)."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from catalog import Catalog
        cls.tmp = tempfile.TemporaryDirectory()
        db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, db)
        cls.bosses = Catalog(db).boss_map()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def go(self, when, trigger=None):
        return bosses_for_plugin(when, trigger, self.bosses)

    def test_beaten_and_not_beaten_become_steps(self):
        w, t = self.go({"bossesBeaten": [{"boss": SAIGORD}], "bossesNotBeaten": [{"boss": KUTUM}]})
        self.assertEqual((w, t), ({"missionsDone": [4294964935], "missionsNotDone": [1001748]}, None))
        # which fight
        self.assertEqual(self.go({"bossesBeaten": [{"boss": MYURDIN, "fight": "later"}]})[0], {"missionsDone": [1004336]})
        self.assertEqual(self.go({"bossesBeaten": [{"boss": MYURDIN}]})[0], {"missionsDone": [4294964331]})
        self.assertEqual(self.go({"bossesBeaten": [{"boss": MYURDIN, "fight": "first"}],
                                  "bossesNotBeaten": [{"boss": MYURDIN, "fight": "later"}]})[0],
                         {"missionsDone": [4294964331], "missionsNotDone": [1004336]})
        # the Lunar Reapers: all three, or one of them; "not beaten yet" with all three = none of them yet
        self.assertEqual(self.go({"bossesBeaten": [{"boss": REAPERS}]})[0], {"missionsDone": REAPER_STEPS})
        self.assertEqual(self.go({"bossesBeaten": [{"boss": REAPERS, "fight": "half-moon-reaper"}]})[0],
                         {"missionsDone": [4294965961]})
        self.assertEqual(self.go({"bossesNotBeaten": [{"boss": REAPERS, "fight": "all"}]})[0], {"missionsNotDone": REAPER_STEPS})
        # a boss marked by the end of a whole mission: that mission's key, still a mission check
        self.assertEqual(self.go({"bossesBeaten": [{"boss": SKULL}]})[0], {"missionsDone": [1000141]})

    def test_joined_with_the_other_quest_conditions(self):
        when = {"present": ["Kliff"], "questsDone": [1000597], "missionsDone": [1000004], "bossesBeaten": [{"boss": SAIGORD}],
                "missionsNotDone": [4294964934], "bossesNotBeaten": [{"boss": KUTUM}], "flagsSet": ["met"]}
        w, _ = self.go(when)
        self.assertEqual(w, {"present": ["Kliff"], "questsDone": [1000597], "missionsDone": [1000004, 4294964935],
                             "missionsNotDone": [4294964934, 1001748], "flagsSet": ["met"]})
        # a step already in the list is not written twice
        self.assertEqual(self.go({"missionsDone": [4294964935], "bossesBeaten": [{"boss": SAIGORD}]})[0],
                         {"missionsDone": [4294964935]})
        # beaten and its step not done: can never play, said with the boss's name
        with self.assertRaises(BossProblem) as cm:
            self.go({"missionsNotDone": [4294964935], "bossesBeaten": [{"boss": SAIGORD}]})
        self.assertIn("“Saigord the Staglord” would have to be beaten and not beaten yet", str(cm.exception))
        with self.assertRaises(BossProblem):
            self.go({"bossesBeaten": [{"boss": REAPERS, "fight": "new-moon-reaper"}], "bossesNotBeaten": [{"boss": REAPERS}]})
        # the input is not changed
        self.assertIn("bossesBeaten", when)

    def test_the_start(self):
        w, t = self.go({}, {"kind": "boss_defeated", "bosses": [{"boss": SAIGORD}, {"boss": MYURDIN, "fight": "later"}]})
        self.assertEqual((w, t), ({}, {"kind": "quest_completed", "quests": [], "missions": [4294964935, 1004336]}))
        # all three Reapers: any of the three steps starts it, and all three must be done then (so: when the last falls)
        w, t = self.go({"missionsDone": [1000004]}, {"kind": "boss_defeated", "bosses": [{"boss": REAPERS}]})
        self.assertEqual(t, {"kind": "quest_completed", "quests": [], "missions": REAPER_STEPS})
        self.assertEqual(w, {"missionsDone": [1000004] + REAPER_STEPS})
        # one reaper: just its step
        w, t = self.go({}, {"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "full-moon-reaper"}]})
        self.assertEqual((w, t["missions"]), ({}, [4294965964]))
        # a start that is no boss start is left alone
        self.assertEqual(self.go({}, {"kind": "combat_end"}), ({}, {"kind": "combat_end"}))

    def test_bosses_that_cannot_be_told(self):
        for when, words in (({"bossesBeaten": [{"boss": TERVIS}]}, "keeps no record of beating “Tervis, the Forestwalker”"),
                            ({"bossesBeaten": [{"boss": 99}]}, "not in the game catalogue"),
                            ({"bossesNotBeaten": [{"boss": MYURDIN, "fight": "third"}]}, "has no fight called “third”")):
            with self.assertRaises(BossProblem) as cm:
                self.go(when)
            self.assertIn(words, str(cm.exception))
        with self.assertRaises(BossProblem):
            self.go({}, {"kind": "boss_defeated", "bosses": [{"boss": TERVIS}]})


class GameFile(Base):
    """What conversations.json gets: the plugin's own fields only."""

    def app_with_catalogue(self):
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        return self.app()

    def test_dialogues(self):
        a = self.app_with_catalogue()
        c1 = a.store.create({"name": "After the Staglord", "steps": [HELLO],
                             "when": {"questsDone": [1000597], "bossesBeaten": [{"boss": SAIGORD}],
                                      "bossesNotBeaten": [{"boss": MYURDIN, "fight": "later"}]},
                             "trigger": {"kind": "interval", "minMinutes": 5, "maxMinutes": 10}})
        c2 = a.store.create({"name": "Reapers down", "steps": [WHERE],
                             "trigger": {"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "all"}]}})
        c3 = a.store.create({"name": "Any of two", "steps": [HELLO],
                             "trigger": {"kind": "boss_defeated", "bosses": [{"boss": SAIGORD}, {"boss": KUTUM}]},
                             "when": {"missionsNotDone": [1004336]}})
        bad = a.store.create({"name": "Tervis", "steps": [HELLO], "when": {"bossesBeaten": [{"boss": TERVIS}]}})
        never = a.store.create({"name": "Never", "steps": [HELLO],
                                "when": {"bossesBeaten": [{"boss": SAIGORD}], "missionsNotDone": [4294964935]}})
        # the dialogue keeps what was picked
        self.assertEqual(a.store.get(c1["id"])["when"]["bossesBeaten"], [{"boss": SAIGORD}])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        got = {g["id"]: g for g in self.game_file()["conversations"]}
        self.assertEqual(got[c1["id"]]["when"], {"questsDone": [1000597], "missionsDone": [4294964935],
                                                 "missionsNotDone": [1004336]})
        self.assertEqual(got[c2["id"]]["trigger"], {"kind": "quest_completed", "quests": [], "missions": REAPER_STEPS})
        self.assertEqual(got[c2["id"]]["when"], {"missionsDone": REAPER_STEPS})
        self.assertEqual(got[c3["id"]]["trigger"], {"kind": "quest_completed", "quests": [], "missions": [4294964935, 1001748]})
        self.assertEqual(got[c3["id"]]["when"], {"missionsNotDone": [1004336]})
        # nothing of the web tool's own words reaches the game
        for g in got.values():
            self.assertFalse({"bossesBeaten", "bossesNotBeaten"} & set(g["when"]))
            self.assertNotEqual(g["trigger"]["kind"], "boss_defeated")
        # the ones that cannot be told are left out, with the reason in words
        self.assertNotIn(bad["id"], got)
        self.assertNotIn(never["id"], got)
        why = {x["id"]: x["why"] for x in p["leftOut"]}
        self.assertIn("keeps no record of beating “Tervis, the Forestwalker”", why[bad["id"]])
        self.assertIn("could never play", why[never["id"]])
        # the page's checks warn about them before that
        self.assertIn("keeps no record", " ".join(w["message"] for w in a.check(bad)["warnings"]))
        self.assertIn("can never play", " ".join(w["message"] for w in a.check(never)["warnings"]))

    def test_rotations_and_their_members(self):
        a = self.app_with_catalogue()
        c = a.store.create({"name": "Own boss rule", "steps": [HELLO, WHERE], "when": {"bossesBeaten": [{"boss": KUTUM}]},
                            "trigger": {"kind": "boss_defeated", "bosses": [{"boss": REAPERS}]}})
        r = a.store.create_rotation(dict(ROAD, name="After bosses", trigger={"kind": "boss_defeated", "bosses": [{"boss": SAIGORD}]},
                                         when={"bossesNotBeaten": [{"boss": MYURDIN, "fight": "later"}]}), members=[
            {"type": "conversation", "id": c["id"], "when": {"bossesBeaten": [{"boss": MYURDIN}]}, "ownWhen": True},
            dict(HELLO, type="line", when={"bossesBeaten": [{"boss": SKULL}]})])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        f = self.game_file()
        rot = next(x for x in f["rotations"] if x["id"] == r["id"])
        self.assertEqual(rot["trigger"], {"kind": "quest_completed", "quests": [], "missions": [4294964935]})
        self.assertEqual(rot["when"], {"missionsNotDone": [1004336]})
        members = {g["name"]: g for g in f["conversations"] if g.get("rotation") == r["id"]}
        # its own conditions count too: Kutum beaten (its own) and Myurdin's first fight (the member's). Web tool 0.8.0
        # (CONTRACT.md 6l): its own start names another boss than the rotation's, so it plays at its own start (the last
        # of the Lunar Reapers falling), ahead of the rotation; that start also needs all three Reapers done
        g = members["Own boss rule"]
        self.assertEqual(g["when"], {"missionsDone": [1001748, 4294964331] + REAPER_STEPS})
        self.assertEqual((g["trigger"], g["rotationRole"]), ({"kind": "rotation"}, "particular"))
        self.assertEqual(g["ownStart"], {"kind": "quest_completed", "quests": [], "missions": REAPER_STEPS})
        self.assertNotIn("rotationRole", members["Kliff: Hello there."])
        self.assertEqual(members["Kliff: Hello there."]["when"], {"missionsDone": [1000141]})
        # a member whose own and member conditions clash is left out, in words
        a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"], "ownWhen": True,
                                               "when": {"bossesNotBeaten": [{"boss": KUTUM}]}}])
        p = a.publish(force=True)
        self.assertIn("in the rotation “After bosses” it could never play", " ".join(x["why"] for x in p["leftOut"]))
        # a rotation whose boss cannot be told is left out, and what is in it follows its own start
        a.store.update_rotation(r["id"], dict(a.store.rotations()[0], trigger={"kind": "boss_defeated", "bosses": [{"boss": TERVIS}]}))
        p = a.publish(force=True)
        self.assertIn("keeps no record", " ".join(x["why"] for x in p["leftOut"] if x["id"] == r["id"]))
        self.assertNotIn(r["id"], [x["id"] for x in self.game_file().get("rotations") or []])

    def test_without_a_catalogue(self):
        a = self.app()
        c = a.store.create({"name": "Needs the catalogue", "steps": [HELLO], "when": {"bossesBeaten": [{"boss": SAIGORD}]}})
        plain = a.store.create({"name": "Plain", "steps": [HELLO]})
        p = a.publish(force=True)
        ids = [g["id"] for g in self.game_file()["conversations"]]
        self.assertEqual((c["id"] in ids, plain["id"] in ids), (False, True))
        self.assertIn("not built yet", next(x["why"] for x in p["leftOut"] if x["id"] == c["id"]))

    def test_the_api(self):
        a = self.app_with_catalogue()
        d = a.route("GET", "/api/catalog/bosses", {}, None)
        self.assertEqual(d["regions"][0], "Hernand")
        self.assertEqual(next(b for b in d["items"] if b["key"] == TERVIS)["canPick"], False)
        q = lambda **kw: a.route("GET", "/api/catalog/search", {k: [v] for k, v in kw.items()}, None)
        self.assertEqual(q(type="quest", limit="100")["total"], 15)
        self.assertEqual(q(type="quest", limit="100", shown="1")["total"], 13)
        self.assertEqual({i["kind"] for i in q(type="quest", questKinds="research,camp", shown="1")["items"]}, {"research", "camp"})
        steps = q(type="mission", quest="1000894")["items"]
        self.assertEqual([(i["step"], i["stepIndex"]) for i in steps][:3], [(False, None), (True, 0), (True, 1)])
        self.assertEqual(q(type="boss", q="reaper")["items"][0]["key"], REAPERS)
        self.assertEqual([k["value"] for k in a.info()["catalog"]["questKinds"]][:2], ["main", "special"])

    def test_scripts(self):
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        st = banter.Studio(self.data, db=self.db)
        try:
            d = (banter.Dialogue("Boss talk").say("Kliff", "Hello there.").on_boss_defeated("Saigord the Staglord", (MYURDIN, "later"))
                 .after_boss(("The Lunar Reapers", "half-moon-reaper")).before_boss("Kutum"))
            st.save(d)
            got = st.get("Boss talk")
            self.assertEqual(got["trigger"], {"kind": "boss_defeated", "bosses": [{"boss": SAIGORD}, {"boss": MYURDIN, "fight": "later"}]})
            self.assertEqual(got["when"], {"bossesBeaten": [{"boss": REAPERS, "fight": "half-moon-reaper"}],
                                           "bossesNotBeaten": [{"boss": KUTUM}]})
            self.assertEqual(st.find("boss", "Myurdin")["key"], MYURDIN)
        finally:
            st.db.close()
            st.catalog.close()


class Page(unittest.TestCase):
    def test_the_page_knows_bosses_and_the_quest_filters(self):
        with open(os.path.join(fixture.STUDIO, "web", "app.js"), encoding="utf-8") as f:
            app = f.read()
        self.assertIn("const BossPicker = {", app)
        self.assertIn("<BossPicker v-else-if=\"def.type==='bosses'\"", app)
        self.assertIn("if (t.kind === 'boss_defeated')", app)
        self.assertIn("questKinds:", app)
        self.assertIn("'/api/catalog/bosses'", app)


if __name__ == "__main__":
    unittest.main()
