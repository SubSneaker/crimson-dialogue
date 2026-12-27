"""The start "When someone says something" and its speaker "heard", whoever it answers (CONTRACT.md 6s): the checks, what is
written for the game, the warnings, custom lines said by them, and the list of what was just heard."""
import os
import sqlite3
import unittest

import fixture  # noqa: F401
import convs
import linesdb
import recordings
import settings as settings_mod
import studio
from convs import ValidationError, clean, heard_for_plugin, heard_never, heard_types, heard_warnings
from test_packs import Base

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
HELLO = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}
NPC = {"speaker": "heard", "lineKey": "aidialogstringinfo_hello_00001", "voice": "nhm_adult_citizen_1"}
GREETING = "aidialogstringinfo_hello_00001"


def conv(trigger, steps=(HELLO,), **kw):
    return clean(dict({"id": "c_test", "name": "t", "steps": list(steps), "trigger": trigger}, **kw), SPEC)


def refused(trigger):
    try:
        conv(trigger)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected the checks to refuse it")


class Checks(unittest.TestCase):
    def test_kept_as_picked(self):
        t = conv({"kind": "line_heard"})["trigger"]
        self.assertEqual(t, {"kind": "line_heard", "remarks": [], "voices": [], "characters": [], "lines": [], "maxDistance": 25,
                             "stopLine": False})
        t = conv({"kind": "line_heard", "voices": ["NHM_Adult_Soldier_1", "nhm_adult_soldier_1"], "lines": [GREETING],
                  "characters": [{"id": 1002232, "name": "Righteous Inquisitor"}, {"id": 1002232}]})["trigger"]
        self.assertEqual(t["voices"], ["nhm_adult_soldier_1"])
        self.assertEqual(t["characters"], [{"id": 1002232, "name": "Righteous Inquisitor"}])

    def test_mistakes(self):
        for field, bad in (("remarks", ["shouting"]), ("voices", ["a b"]), ("voices", "x"), ("lines", [7]),
                           ("characters", [{"id": 0}]), ("characters", [{"id": True}]), ("maxDistance", 0), ("maxDistance", 201),
                           ("lines", [f"k_{i}" for i in range(201)])):
            self.assertIn(f"trigger.{field}", refused({"kind": "line_heard", field: bad}), (field, str(bad)[:40]))

    def test_the_kinds_name_line_ids_and_none_twice(self):
        fd = next(f for t in SPEC["triggers"] if t["kind"] == "line_heard" for f in t["fields"] if f["name"] == "remarks")
        stems = [s for o in fd["options"] for s in o["stems"]]
        self.assertEqual(len(stems), len(set(stems)))
        self.assertLessEqual(len(stems), 100)           # the plugin reads 100 (src\\convo.inc)
        for o in fd["options"]:
            for s in o["stems"]:
                self.assertRegex(s, r"^\*story(_fight)?$" if o.get("story") else r"^aidialogstringinfo[a-z_]*$")
        self.assertEqual([o["value"] for o in fd["options"] if o.get("story")], list(convs.STORY_TYPES))


class ForTheGame(unittest.TestCase):
    def test_written_for_the_plugin(self):
        t = conv({"kind": "line_heard", "remarks": ["search", "hiding"], "characters": [{"id": 5, "name": "Bandit"}],
                  "voices": ["nhm_x"], "stopLine": True, "maxDistance": 40})["trigger"]
        self.assertEqual(heard_for_plugin(t, SPEC, {"nhm_x": "Soldier"}.get), {
            "kind": "line_heard", "label": "searching for you or calling you out of hiding (Bandit or Soldier)",
            "lineKinds": ["aidialogstringinfogroup_detect", "aidialogstringinfogroup_safezone", "aidialogstringinfogroup_safezone_protect"],
            "voices": ["nhm_x"], "characters": [{"id": 5, "name": "Bandit"}], "maxDistance": 40, "stopLine": True})
        t = conv({"kind": "line_heard", "lines": [GREETING]})["trigger"]
        self.assertEqual(heard_for_plugin(t, SPEC, None, lambda k: "Hello there."),
                         {"kind": "line_heard", "label": "'Hello there.'", "lines": [GREETING], "maxDistance": 25})
        self.assertEqual(heard_for_plugin(conv({"kind": "line_heard"})["trigger"], SPEC)["label"], "any remark")
        self.assertEqual(heard_for_plugin({"kind": "combat_start"}, SPEC), {"kind": "combat_start"})
        self.assertIsNone(heard_for_plugin(None, SPEC))

    def test_warnings(self):
        hears = {"kind": "line_heard"}
        self.assertEqual(heard_warnings(conv(hears, [HELLO, NPC])), [])
        self.assertEqual(heard_warnings(conv({"kind": "combat_start"}, [HELLO])), [])
        w = heard_warnings(conv({"kind": "combat_start"}, [HELLO, NPC]))
        self.assertEqual([x["field"] for x in w], ["steps[1]"])
        self.assertEqual(heard_warnings(conv({"kind": "combat_start"}, [NPC], extraTriggers=[hears])), [])
        self.assertEqual(heard_warnings(conv({"kind": "manual"}, [NPC]), [{"trigger": hears}]), [])
        w = heard_warnings(conv({"kind": "line_heard", "lines": ["some_scene_00_npc_00_00001"], "stopLine": True}))
        self.assertEqual([x["field"] for x in w], ["trigger.stopLine"])

    def test_story_lines(self):
        t = conv({"kind": "line_heard", "remarks": ["story_fight"], "voices": ["unique_bastier"]})["trigger"]
        self.assertEqual(heard_for_plugin(t, SPEC, {"unique_bastier": "Bastier"}.get), {
            "kind": "line_heard", "label": "story lines during a fight (Bastier)", "lineKinds": ["*story_fight"],
            "voices": ["unique_bastier"], "maxDistance": 25})
        w = heard_warnings(conv({"kind": "line_heard", "remarks": ["story"], "stopLine": True}))
        self.assertEqual([x["field"] for x in w], ["trigger.stopLine"])

    def test_a_start_that_can_never_go_off(self):
        options = next(f for t in SPEC["triggers"] if t["kind"] == "line_heard" for f in t["fields"] if f["name"] == "remarks")["options"]
        bastier = ({"bloodcoronation_2500_globalgametrack": 5, "bloodcoronation_2500_boss_00": 12, "aidialogstringinfogroup_dev": 1},
                   {"bloodcoronation_2500_globalgametrack_00062", "aidialogstringinfogroup_dev_41395"})
        def never(said=bastier, **t):
            return heard_never(dict({"kind": "line_heard", "voices": ["unique_bastier"]}, **t), options, said, {"unique_bastier": "Bastier"}.get)
        self.assertEqual(never(remarks=["fight", "threat"]),
                         "This start can never go off: Bastier never says “Shouts during a fight” or “Threats, and shouts as a fight begins”. "
                         "What Bastier does say: story lines (17). Pick “Story lines during a fight” instead.")
        self.assertIn("Bastier never says the exact line picked.", never(lines=["bloodcoronation_2500_globalgametrack_00099"]))
        self.assertIn("none of the voices picked ever says “Beggars” or any of the exact lines picked.",
                      never(voices=["unique_bastier", "unique_x"], remarks=["beggar"], lines=["a_1", "a_2"]))
        self.assertNotIn("instead", never(remarks=["beggar"]))
        for fine in (dict(), dict(remarks=["story_fight"]), dict(remarks=["fight", "story"]),
                     dict(remarks=["fight"], lines=["bloodcoronation_2500_globalgametrack_00062"]), dict(remarks=["fight"], voices=[]),
                     dict(remarks=["fight"], characters=[{"id": 5, "name": "Bandit"}]), dict(remarks=["fight"], said=({}, set()))):
            self.assertEqual(never(**fine), "", fine)
        self.assertEqual(heard_types(bastier, options)["story_fight"], 17)
        self.assertEqual(heard_types(bastier, options)["fight"], 0)

    def test_nobody_has_to_be_with_you(self):
        c = conv({"kind": "line_heard"}, [NPC])
        self.assertEqual(convs.required_speakers(c["steps"]), [])
        self.assertEqual(convs.stop_warnings(c), [])


class CutscenesOff(Base):
    """The switch in the Settings for everything about cutscenes: what is said during one does not go to the game."""
    CUT = {"kind": "in_cutscene", "cutscenes": ["cd_seq_quest_dawn_9000"], "after": "", "seconds": 1}

    def test_lines_during_a_cutscene_stay_here(self):
        app = self.app()
        make = lambda name, **more: app.route("POST", "/api/conversations", {}, dict({"name": name, "steps": [HELLO], "pack": "my_lines"}, **more))["item"]["id"]
        only, both, other = make("only", trigger=self.CUT), make("both", trigger=self.CUT, extraTriggers=[{"kind": "combat_start"}]), make("other", trigger={"kind": "combat_start"})
        there = lambda: {c["id"]: (c["trigger"]["kind"], len(c.get("extraTriggers") or [])) for c in self.game_file()["conversations"]}
        self.assertEqual(there(), {only: ("in_cutscene", 0), both: ("in_cutscene", 1), other: ("combat_start", 0)})
        r = app.route("PUT", "/api/settings", {}, {"cutscenes": False})
        self.assertFalse(r["settings"]["cutscenes"])
        self.assertEqual(there(), {both: ("combat_start", 0), other: ("combat_start", 0)})
        self.assertIn("switched off in the Settings", next(x["why"] for x in r["publish"]["leftOut"] if x["id"] == only))
        self.assertEqual(settings_mod.load(self.data)["cutscenes"], False)
        app.route("PUT", "/api/settings", {}, {"cutscenes": True})
        self.assertEqual(set(there()), {only, both, other})


class InTheStudio(Base):
    def test_example_lines_of_every_type(self):
        path = os.path.join(self.tmp.name, "lines.db")
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE lines(key TEXT, text TEXT, dlc INTEGER)")
        c.executemany("INSERT INTO lines VALUES(?,?,?)", [
            ("a_hello_1", "Good day to you.", 0), ("a_hello_2", "Good day to you.", 0), ("a_hello_3", "Well met, friend.", 0),
            ("a_hello_4", "Hm.", 0), ("a_hello_5", "Only with the expansion.", 1), ("a_hello_6", "", 0),
            ("a_hello_sad_7", "Another type of line.", 0), ("a_sea_1", "Land at last.", 1)])
        c.commit()
        c.close()
        db = linesdb.LinesDB(path)
        got = db.remark_types([{"value": "hello", "stems": ["a_hello"], "examples": ["a_hello_3", "a_hello_99", "a_hello_5"]},
                               {"value": "sea", "stems": ["a_sea"]}, {"value": "none", "stems": ["a_none"]}])
        db.close()
        # its own examples first, then others; nothing twice, nothing too short, nothing a player without the expansion never hears
        self.assertEqual(got["hello"], {"examples": ["Well met, friend.", "Good day to you."], "lines": 3, "expansion": 1})
        self.assertEqual(got["sea"], {"examples": ["Land at last."], "lines": 0, "expansion": 1})
        self.assertEqual(got["none"], {"examples": [], "lines": 0, "expansion": 0})

    def test_the_page_gets_the_examples(self):
        app = self.app()
        types = app.info()["remarkTypes"]
        self.assertEqual(set(types), {o["value"] for o in app.remark_options()})
        self.assertIn("Hello there.", types["hello"]["examples"])
        for o in app.remark_options():
            self.assertEqual(len(o["examples"]), 4, o["value"])
            for k in o["examples"]:
                if not o.get("story"):
                    self.assertIn(k.rsplit("_", 1)[0], o["stems"], k)

    def test_what_the_voices_picked_say(self):
        app = self.app()
        hello = {"kind": "line_heard", "voices": ["nhm_adult_citizen_1"], "remarks": ["hello"]}
        d = app.route("POST", "/api/heard-fit", {}, {"trigger": hello})
        self.assertGreater(d["types"]["hello"], 0)
        self.assertEqual((d["types"]["fight"], d["never"]), (0, ""))
        fight = dict(hello, remarks=["fight"])
        never = app.route("POST", "/api/heard-fit", {}, {"trigger": fight})["never"]
        self.assertIn("can never go off", never)
        self.assertIn("“Greetings”", never)
        for t in (None, {}, "x", {"kind": "line_heard"}, {"kind": "line_heard", "voices": "x"}, dict(fight, characters=[{"id": 5}]), dict(fight, voices=["nobody"])):
            self.assertEqual(app.route("POST", "/api/heard-fit", {}, {"trigger": t}), {"types": None, "never": ""}, t)
        c = {"name": "x", "steps": [HELLO], "trigger": {"kind": "combat_start"}, "extraTriggers": [fight]}
        w = [x for x in app.check(c)["warnings"] if x.get("fit")]
        self.assertEqual([(x["field"], x["message"]) for x in w], [("extraTriggers.0.remarks", never)])

    def test_game_file_and_rotation(self):
        app = self.app()
        hears = {"kind": "line_heard", "remarks": ["hello"], "voices": ["nhm_adult_citizen_1"]}
        made = app.store.create({"name": "Answer", "steps": [HELLO, NPC], "trigger": hears})
        both = app.store.create({"name": "Two starts", "steps": [HELLO], "trigger": {"kind": "combat_start"}, "extraTriggers": [hears]})
        out = {c["name"]: c for c in app.game_file()[0]}
        t = out["Answer"]["trigger"]
        self.assertIn("aidialogstringinfo_hello", t["lineKinds"])
        self.assertNotIn("remarks", t)
        self.assertTrue(t["label"].startswith("greetings ("), t["label"])
        self.assertEqual([s["speaker"] for s in out["Answer"]["steps"]], ["Kliff", "heard"])
        self.assertEqual(out["Answer"]["steps"][1]["text"], "Hello there.")
        self.assertIn("lineKinds", out["Two starts"]["extraTriggers"][0])
        self.assertTrue(made["id"] and both["id"])

    def test_custom_lines_of_people_by_name(self):
        app = self.app()
        store = app.recordings.store
        r = store.add_text("heard", "You again?")
        self.assertEqual((r["speaker"], r["voice"], r.get("person")), ("heard", "cdb_heard", None))
        r = store.add_text("heard:  Righteous   Inquisitor ", "Repent!")
        self.assertEqual((r["speaker"], r["voice"], r["person"]), ("heard", "cdb_heard", "Righteous Inquisitor"))
        self.assertEqual(recordings.public(store.get(r["id"]))["person"], "Righteous Inquisitor")
        self.assertEqual(app.custom_item(store.get(r["id"]))["speaker"], "Righteous Inquisitor")
        d = app.remark_from_line({"lineKey": r["lineKey"], "custom": True})
        self.assertEqual(d["item"]["name"], "Righteous Inquisitor: Repent!")
        self.assertNotIn("person", d["item"]["steps"][0])
        self.assertEqual(store.update(r["id"], {"speaker": "heard:Alustin"})["person"], "Alustin")
        r = store.update(r["id"], {"speaker": "Oongka"})
        self.assertEqual((r["speaker"], r["voice"]), ("Oongka", "cdb_oongka"))
        self.assertNotIn("person", r)
        for wrong in ("Kliff:Bob", "nobody", "", None):
            with self.assertRaises(recordings.RecordingError):
                store.add_text(wrong, "Hm.")

    def test_a_rotation_line_becomes_a_dialogue_in_its_place(self):
        app = self.app()
        line = app.recordings.store.add_text("Oongka", "One more.")
        other = app.store.create({"name": "Other", "steps": [HELLO]})
        game = {"type": "line", "speaker": "heard", "voice": NPC["voice"], "lineKey": NPC["lineKey"], "priority": 4, "when": {"combat": "fighting"}}
        own = {"type": "line", "lineKey": line["lineKey"], "custom": True}
        r = app.store.create_rotation({"name": "Turns", "trigger": {"kind": "line_heard"}}, members=[game, own, {"type": "conversation", "id": other["id"]}])
        before = r["members"]
        d = app.route("POST", "/api/conversations/from-line", {}, {"rotation": r["id"], "line": {"voice": NPC["voice"], "lineKey": NPC["lineKey"]}})
        c, m = d["item"], next(x for x in d["rotations"] if x["id"] == r["id"])["members"]
        self.assertEqual(m, [{"type": "conversation", "id": c["id"], "when": before[0]["when"]}] + before[1:])
        self.assertEqual((c["pack"], c["priority"], c["trigger"]["kind"]), (r["pack"], 4, "manual"))
        self.assertEqual([(s["speaker"], s["voice"], s["lineKey"]) for s in c["steps"]], [("heard", NPC["voice"], NPC["lineKey"])])
        self.assertIn(c["id"], [x["id"] for x in d["items"]])
        d = app.route("POST", "/api/conversations/from-line", {}, {"rotation": r["id"], "line": {"lineKey": line["lineKey"], "custom": True}})
        m = next(x for x in d["rotations"] if x["id"] == r["id"])["members"]
        self.assertEqual([x["type"] for x in m], ["conversation"] * 3)
        self.assertEqual((m[1]["id"], d["item"]["steps"][0]["soundFormat"]), (d["item"]["id"], 1))
        n = len(app.store.everything()[0])
        with self.assertRaises(studio.ApiError):          # it is no line of the rotation any more: nothing is made
            app.route("POST", "/api/conversations/from-line", {}, {"rotation": r["id"], "line": {"lineKey": line["lineKey"], "custom": True}})
        self.assertEqual(len(app.store.everything()[0]), n)

    def test_just_heard(self):
        app = self.app()
        got = app.heard_lines([{"number": 1, "file": "NHM_Adult_Citizen_1_aidialogstringinfo_hello_00001"}, {"number": 2, "file": "nobody_1"}, 7])
        self.assertEqual([h["number"] for h in got], [1, 2])
        self.assertEqual((got[0]["key"], got[0]["voice"], got[0]["remarkType"]), (GREETING, "nhm_adult_citizen_1", "hello"))
        self.assertEqual((got[1]["key"], got[1]["remarkType"]), ("", ""))
        scene = app.db.conn().execute("SELECT voice, key FROM lines WHERE key NOT LIKE 'aidialog%' AND voice LIKE 'unique_%' LIMIT 1").fetchone()
        got2 = app.heard_lines([{"number": 3, "file": scene["voice"] + "_" + scene["key"], "remark": False}])
        self.assertEqual((got2[0]["key"], got2[0]["remarkType"]), (scene["key"], "story"))
        self.assertEqual(app.heard_lines(None), [])


if __name__ == "__main__":
    unittest.main()
