"""Scripts: the banter module and its dialogue builder, and the cdb command line tool."""
import contextlib
import math
import io
import json
import os
import tempfile
import unittest

from catfixture import build_catalog
from fixture import build_fake
import banter
import cdb
import settings as settings_mod


class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game, self.db, _ = build_fake(self.tmp.name)
        self.data = os.path.join(self.tmp.name, "data")
        self.bridge = os.path.join(self.tmp.name, "bridge")
        settings_mod.save(self.data, dict(settings_mod.DEFAULTS, gameDir=self.game, bridgeDir=self.bridge))
        build_catalog(os.path.join(self.tmp.name, "src"), os.path.join(self.data, "catalog.db"))
        self.st = banter.Studio(self.data, db=self.db)

    def tearDown(self):
        self.st.db.close()
        self.tmp.cleanup()

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cdb.main(["--data", self.data, "--db", self.db] + list(args))
        return code, out.getvalue()

    # ------------------------------------------------------------ the three README examples, on made-up data
    def examples(self):
        pailune = (banter.Conversation("Back in Pailune", pack="story")
                   .say("Oongka", "Where to?")
                   .say("Kliff", "aidialogstringinfo_hello_00001", pause=0.4)
                   .on_enter("City of Pailune").only_with("Kliff", "Oongka")
                   .after_quest("Dawn").before_quest(1000099).once().sets("pailune_done"))
        fight = (banter.Conversation("After a fight", pack="remarks").say("Damiane", "Back off!")
                 .on_combat_end().chance(30).always().cooldown(5))
        thought = (banter.Conversation("Quiet thought", pack="thoughts").say("Kliff", "field of sand")
                   .on_idle(10).outside_towns().calm())
        return pailune, fight, thought

    def test_builder_makes_the_contract_shape(self):
        p, f, t = self.examples()
        d = p.build(self.st)
        self.assertRegex(d["id"], r"^c_[0-9a-f]{10}$")
        self.assertEqual(d["trigger"], {"kind": "enter_region", "regions": [1102]})
        self.assertEqual(d["when"], {"present": ["Kliff", "Oongka"], "questsDone": [1000597], "questsNotDone": [1000099]})
        self.assertEqual(d["repeat"]["mode"], "once")
        self.assertEqual([(s["speaker"], s["voice"], s["pauseBeforeMs"]) for s in d["steps"]],
                         [("Oongka", "unique_oongka", 0), ("Kliff", "unique_kliff", 400)])
        self.assertEqual(d["steps"][0]["durationMs"], 1830)
        self.assertEqual(f.build(self.st)["steps"][0]["speaker"], "Damian")
        td = t.build(self.st)
        self.assertEqual(td["when"], {"notInRegions": [1102, 1103], "combat": "calm"})
        self.assertEqual(td["trigger"], {"kind": "idle", "afterMinutes": 10})

    def test_every_builder_method_passes_the_checks(self):
        k = "aidialogstringinfo_hello_00001"
        for c in [banter.Conversation("a").say("Kliff", k).manual(),
                  banter.Conversation("b").say("Kliff", k).on_leave(14000).without("Damiane").playing_as("Kliff"),
                  banter.Conversation("c").say("Kliff", k).near(1, 2, 3, 40).fighting(),
                  banter.Conversation("d").say("Kliff", k).on_combat_start().times(3).priority(5),
                  banter.Conversation("e").say("Kliff", k).during_combat(10, 30).inside("Pailune Castle"),
                  banter.Conversation("f").say("Kliff", k).on_knowledge("Health").knows(1000065).does_not_know(1003559),
                  banter.Conversation("g").say("Kliff", k).on_quest_started("Dawn", missions=["Shadows Over Pailune"])
                  .during_quest("Dawn").after_mission(1000004).before_mission(1000207).during_mission(1000207),
                  banter.Conversation("h").say("Kliff", k).on_quest_completed(missions=[1000004]),
                  banter.Conversation("i").say("Kliff", k).on_companion_joined("Oongka").flags_on("x").flags_off("y"),
                  banter.Conversation("j").say("Kliff", k).on_companion_left().clears("x"),
                  banter.Conversation("k").say("Kliff", k).on_inspect().outside("Ancient Rift"),
                  banter.Conversation("l").say("Kliff", k).on_pet(),
                  banter.Conversation("m").say("Kliff", k).every(5, 10)]:
            clean, _ = self.st.check(c)
            self.assertTrue(clean["steps"])

    def test_time_of_day_and_weather(self):
        """Web tool 0.5.2: weather and parts of the day by the names the page shows (or the keys, or the game's own
        names), the time window by its two times; checked like the page; the command line lists the words."""
        k = "aidialogstringinfo_hello_00001"
        c = (banter.Conversation("Rainy night").say("Kliff", k).on_weather_change("Rain", "storm")
             .between("21:00", "4:00").part_of_day("Night").weather_is_not("dry"))
        clean, _ = self.st.check(c)
        self.assertEqual(clean["trigger"], {"kind": "weather_change", "weather": ["rainy", "storm"]})
        self.assertEqual(clean["when"], {"timeBetween": {"from": "21:00", "to": "04:00"}, "dayPhaseIs": ["night"],
                                         "weatherIsNot": ["sunny"]})
        any_change, _ = self.st.check(banter.Conversation("Any").say("Kliff", k).on_weather_change().weather_is("Sunny", "clouds"))
        self.assertEqual((any_change["trigger"]["weather"], any_change["when"]["weatherIs"]), ([], ["cloudy", "sunny"]))
        r = banter.Rotation("Dawn remarks", pack="weather").on_part_of_day("dawn", "DUSK").weather_is("fog")
        self.st.save(r, c)
        saved = self.st.rotation("Dawn remarks")
        self.assertEqual((saved["trigger"], saved["when"]), ({"kind": "day_phase", "phases": ["dawn", "dusk"]}, {"weatherIs": ["fog"]}))
        self.assertEqual(self.st.get("Rainy night")["trigger"]["weather"], ["rainy", "storm"])
        with self.assertRaises(ValueError) as e:
            banter.Conversation("x").on_weather_change("drizzle")
        self.assertIn("Use one of: rain, snow, wind, fog, clouds, dry, storm", str(e.exception))
        with self.assertRaises(ValueError):
            banter.Conversation("x").part_of_day("noon")
        with self.assertRaises(ValueError):
            banter.Conversation("x").between("25:00", "1:00")
        code, out = self.cli("kinds")
        self.assertEqual(code, 0)
        for want in ("weather_change", "day_phase", "timeBetween", "weatherIsNot", "sunny    Dry", "night    21:00 to 04:00"):
            self.assertIn(want, out)
        self.assertIn("begins: dawn/dusk", self.cli("rotations")[1])
        self.assertIn("1 dialogue", self.cli("list", "--trigger", "weather_change")[1])

    def test_body_temperature(self):
        """Web tool 0.6.3: stages of the body temperature by the names the page shows (or the keys, or the game's own
        names); checked like the page; the command line lists them."""
        k = "aidialogstringinfo_hello_00001"
        c = (banter.Dialogue("So cold").say("Kliff", k).on_temperature_change("Frozen solid", "freezing")
             .temperature_is_not("normal").weather_is("snow"))
        clean, _ = self.st.check(c)
        self.assertEqual(clean["trigger"], {"kind": "temperature_change", "temperature": ["frozen", "freezing"]})
        self.assertEqual(clean["when"], {"weatherIs": ["snowy"], "temperatureIsNot": ["normal"]})
        any_change, _ = self.st.check(banter.Dialogue("Any").say("Kliff", k).on_temperature_change()
                                      .temperature_is("On Fire", "BurnPhase1", "hot"))
        self.assertEqual((any_change["trigger"]["temperature"], any_change["when"]["temperatureIs"]),
                         ([], ["hot", "overheating", "burning"]))
        self.assertEqual(banter.temperature_key("Freeze"), "frozen")
        self.assertEqual(banter.temperature_key("none"), "normal")
        r = banter.Rotation("Heat chatter", pack="weather").on_temperature_change("overheating", "burning").temperature_is_not("cold")
        self.st.save(r, c)
        saved = self.st.rotation("Heat chatter")
        self.assertEqual((saved["trigger"], saved["when"]),
                         ({"kind": "temperature_change", "temperature": ["overheating", "burning"]}, {"temperatureIsNot": ["cold"]}))
        self.assertEqual(self.st.get("So cold")["trigger"]["temperature"], ["frozen", "freezing"])
        with self.assertRaises(ValueError) as e:
            banter.Dialogue("x").on_temperature_change("chilly")
        self.assertIn("Use one of: frozen solid, freezing, cold, normal, hot, overheating, on fire", str(e.exception))
        with self.assertRaises(banter.ValidationError) as cm:
            self.st.check(banter.Dialogue("x").say("Kliff", k).temperature_is("cold").temperature_is_not("cold"))
        self.assertIn("can never be true", cm.exception.errors["when.temperatureIsNot"])
        code, out = self.cli("kinds")
        self.assertEqual(code, 0)
        for want in ("temperature_change", "temperatureIs", "temperatureIsNot", "frozen       Frozen solid  Freeze",
                     "burning      On fire       Burn"):
            self.assertIn(want, out)
        self.assertIn("temperature: overheating/burning", self.cli("rotations")[1])
        self.assertIn("1 dialogue", self.cli("list", "--trigger", "temperature_change")[1])

    def test_save_merges_by_id_and_reports(self):
        rep = self.st.save(*self.examples())
        self.assertEqual((len(rep["added"]), rep["changed"], rep["publish"]["ok"]), (3, [], True))
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["conversations"]), 3)
        rep = self.st.save(*self.examples())
        self.assertEqual((rep["added"], rep["changed"], len(rep["unchanged"])), ([], [], 3))
        p = self.examples()[0].chance(50)
        self.assertEqual(self.st.save(p)["changed"], [p.id])
        self.assertEqual(self.st.get("Back in Pailune")["chancePercent"], 50)
        bad = banter.Conversation("bad").say("Kliff", "aidialogstringinfo_hello_00001").chance(150)
        with self.assertRaises(banter.ValidationError) as cm:
            self.st.save(bad)
        self.assertIn("chancePercent", cm.exception.errors)
        w = self.st.save(banter.Conversation("odd window").say("Kliff", "aidialogstringinfo_hello_00001")
                         .after_quest("Decisive Battle").before_quest("Dawn"))["warnings"]
        self.assertIn("may never be open", w["odd window"][0])

    def test_line_lookup(self):
        self.assertEqual(self.st.line("Oongka", "where to")["key"], "aidialogstringinfo_reply_following_43210")
        self.assertEqual(self.st.line("controlled", "Back off!")["voice"], "unique_damian")
        with self.assertRaises(LookupError):
            self.st.line("Kliff", "where to")  # Oongka's line, not Kliff's
        with self.assertRaises(ValueError):
            self.st.line("Yann", "hello")
        with self.assertRaises(LookupError):
            banter.Conversation("x").say("Kliff", "hello").on_enter("Atlantis").build(self.st)

    # ------------------------------------------------------------ command line
    def test_cli(self):
        self.st.save(*self.examples())
        code, out = self.cli("list")
        self.assertEqual(code, 0)
        self.assertIn("Back in Pailune", out)
        self.assertIn("3 dialogues", out)
        self.assertIn("1 dialogue", self.cli("list", "--pack", "remarks")[1])
        self.assertIn("1 dialogue", self.cli("list", "--trigger", "idle")[1])
        code, out = self.cli("show", "After a fight")
        self.assertEqual(json.loads(out)["steps"][0]["text"], "Back off!")
        self.assertEqual(self.cli("show", "nothing")[0], 1)
        pack = os.path.join(self.tmp.name, "remarks.json")
        code, out = self.cli("export", "remarks", "-o", pack)
        self.assertIn("Wrote 1", out)
        with open(pack, encoding="utf-8") as f:
            data = json.load(f)
        data["conversations"][0]["chancePercent"] = 60
        data["conversations"].append(dict(data["conversations"][0], id="c_new", name="New one"))
        with open(pack, "w", encoding="utf-8") as f:
            json.dump(data, f)
        code, out = self.cli("validate", pack)
        self.assertEqual((code, "No mistakes found." in out), (0, True))
        code, out = self.cli("import", pack, "--dry-run")
        self.assertIn("Added: 1", out)
        self.assertIn("Dry run", out)
        code, out = self.cli("import", pack)
        self.assertIn("Changed: 1", out)
        self.assertIn("Game: Saved for the game.", out)
        data["conversations"][0]["repeat"] = {"mode": "sometimes"}
        data["conversations"][1]["id"] = "bad id"
        with open(pack, "w", encoding="utf-8") as f:
            json.dump(data, f)
        code, out = self.cli("validate", pack)
        self.assertEqual(code, 1)
        self.assertIn("How often: use once, limited or always.", out)
        self.assertIn("An id starts with c_", out)
        code, out = self.cli("import", pack)
        self.assertEqual(code, 1)
        self.assertIn("Not saved", out)
        code, out = self.cli("find", "quest", "dawn")
        self.assertIn("1000597  Dawn", out)
        code, out = self.cli("lines", "where", "--speaker", "Oongka")
        self.assertIn("Where to?", out)
        code, out = self.cli("publish")
        self.assertEqual(code, 0)
        self.assertIn("Saved for the game", out)
        self.assertEqual(self.cli("export")[0], 0)

    def test_cli_build_catalog_and_missing_catalog(self):
        os.remove(os.path.join(self.data, "catalog.db"))
        code, out = self.cli("find", "quest", "dawn")
        self.assertEqual(code, 1)
        self.assertIn("not built yet", out)
        settings_mod.save(self.data, dict(settings_mod.load(self.data),
                                          storyCatalog=os.path.join(self.tmp.name, "src", "story.json"),
                                          placesCatalog=os.path.join(self.tmp.name, "src", "places.json")))
        code, out = self.cli("build-catalog")
        self.assertEqual(code, 0)
        self.assertIn("1000597  Dawn", self.cli("find", "quest", "dawn")[1])

    def test_dialogue_names_and_the_older_names(self):
        """Web tool 0.6.2 calls a conversation a dialogue: the new names work, and the older ones still do, so scripts
        written before keep running."""
        self.assertIs(banter.Conversation, banter.Dialogue)
        self.assertTrue({"Dialogue", "Conversation"} <= set(banter.__all__))
        new = banter.Dialogue("New hello", pack="new").say("Kliff", "Hello there.")
        old = banter.Conversation("Old hello", pack="old").say("Kliff", "Hello there.")
        self.assertIsInstance(old, banter.Dialogue)
        self.assertEqual(len(self.st.save(new, old)["added"]), 2)
        self.assertEqual([c["id"] for c in self.st.dialogues(pack="new")], [new.id])
        self.assertEqual([c["id"] for c in self.st.conversations("old")], [old.id])
        self.assertEqual(self.st.dialogues(), self.st.conversations())
        self.st.save(banter.Rotation("Both").add(new, old))
        self.assertEqual([m["id"] for m in self.st.rotation("Both")["members"]], [new.id, old.id])
        with self.assertRaises(LookupError) as cm:
            self.st.get("nothing")
        self.assertIn("No dialogue with the id or name", str(cm.exception))
        # the command line: --dialogue, and --conversation as before
        code, out = self.cli("rotation-remove", "Both", "--dialogue", "New hello")
        self.assertEqual(code, 0, out)
        self.assertIn("Both now has 1 member.", out)
        code, out = self.cli("rotation-add", "Both", "--conversation", "New hello")
        self.assertEqual(code, 0, out)
        self.assertIn("Both now has 2 members.", out)
        code, out = self.cli("show", "Both")
        self.assertIn("2 dialogues take turns in it", out)
        self.assertIn("dialogue New hello", out)
        code, out = self.cli("rotation-add", "Both")
        self.assertEqual(code, 2)
        self.assertIn("--dialogue", out)
        self.assertIn("2 dialogues", self.cli("list")[1])
        self.assertIn("   1 dialogues", self.cli("packs")[1])
        help_text = io.StringIO()
        with contextlib.redirect_stdout(help_text), self.assertRaises(SystemExit):
            cdb.main(["--data", self.data, "rotation-add", "--help"])
        self.assertIn("--dialogue DIALOGUE, --conversation DIALOGUE", help_text.getvalue())


if __name__ == "__main__":
    unittest.main()


class ScriptsAreasRotations(Scripts):
    """banter.Rotation, banter.Area and the area / rotation commands of cdb.py."""
    # only the tests below; the base class's own tests run once, under Scripts
    test_builder_makes_the_contract_shape = test_every_builder_method_passes_the_checks = None
    test_save_merges_by_id_and_reports = test_line_lookup = test_cli = test_cli_build_catalog_and_missing_catalog = None
    test_dialogue_names_and_the_older_names = None

    def road(self):
        """The README example: twelve dialogues of one line each that take turns every 8 to 15 minutes outside
        towns."""
        road = banter.Rotation("Road chatter").every(8, 15).outside_towns().calm()
        words = ["Where to?", "Hello there.", "Back off!"]
        who = ["Oongka", "Kliff", "Damiane"]
        return road, [banter.Dialogue(f"Road chatter {i + 1}", pack="road").say(who[i % 3], words[i % 3])
                      .in_rotation(road) for i in range(12)]

    def test_twelve_remarks_in_one_rotation(self):
        road, remarks = self.road()
        rep = self.st.save(remarks)  # the rotation is saved with them
        self.assertEqual((len(rep["added"]), rep["rotationsAdded"]), (12, [road.id]))
        r = self.st.rotation("Road chatter")
        self.assertEqual(r["trigger"], {"kind": "interval", "minMinutes": 8, "maxMinutes": 15})
        self.assertEqual(r["when"]["combat"], "calm")
        self.assertEqual(sorted(r["when"]["notInRegions"]), sorted(self.st.towns()))
        self.assertEqual(self.st.store.usage()["rotations"][road.id], [c.id for c in remarks])
        f = json.load(open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8"))
        self.assertEqual([x["id"] for x in f["rotations"]], [road.id])
        self.assertEqual({c["rotation"] for c in f["conversations"]}, {road.id})
        # running the script again changes nothing; a rotation can be named instead of passed
        rep = self.st.save(self.road()[1])
        self.assertEqual((len(rep["unchanged"]), rep["rotationsAdded"], rep["rotationsChanged"]), (12, [], []))
        extra = banter.Conversation("Road chatter 13", pack="road").say("Kliff", "Hello there.").in_rotation("Road chatter")
        self.assertEqual(self.st.save(extra)["added"], [extra.id])
        with self.assertRaises(LookupError):
            self.st.save(banter.Conversation("x").say("Kliff", "Hello there.").in_rotation("No such rotation"))

    def test_areas_by_circle_and_corners(self):
        market = banter.Area("Pailune market", circle=(-9811.7, 8.0, 35))
        lasso = banter.Area("Valley", corners=[(1000 * math.cos(t), 1000 * math.sin(t))
                                               for t in (2 * math.pi * k / 2000 for k in range(2000))], heights=(10, 30))
        c = (banter.Conversation("At the market").say("Kliff", "Hello there.").on_enter_area(market)
             .outside_area(lasso).chance(50))
        rep = self.st.save(c)  # the areas it uses are saved with it
        self.assertEqual(sorted(rep["areasAdded"]), sorted([market.id, lasso.id]))
        v = self.st.area("Valley")
        self.assertLessEqual(len(v["points"]), 400)
        self.assertEqual((v["minY"], v["maxY"]), (10, 30))
        got = self.st.get("At the market")
        self.assertEqual(got["trigger"], {"kind": "enter_area", "areas": [market.id]})
        self.assertEqual(got["when"], {"notInAreas": [lasso.id]})
        # areas can be named once they exist
        c2 = banter.Conversation("Leaving").say("Kliff", "Hello there.").on_leave_area("Pailune market")
        self.assertEqual(self.st.save(c2)["added"], [c2.id])
        with self.assertRaises(ValueError):
            banter.Area("both", circle=(0, 0, 1), corners=[(0, 0), (1, 0), (0, 1)])
        with self.assertRaises(banter.ValidationError):
            self.st.save(banter.Area("tiny", circle=(0, 0, 0)))  # radius 0

    def test_area_where(self):
        self.assertNotIn("minY", banter.Area("Old", circle=(0, 0, 10)).build())  # as before: any height
        self.assertNotIn("minY", banter.Area("Any", circle=(0, 0, 10), where="any").build())
        self.st.save(banter.Area("Yard", circle=(-100, 10, 30), where="ground"))
        self.st.save(banter.Area("Garden", circle=(-90, 40, 30), where="sky"))
        self.assertEqual((self.st.area("Yard")["minY"], self.st.area("Yard")["maxY"]), (-1000, 1400))
        self.assertEqual((self.st.area("Garden")["minY"], self.st.area("Garden")["maxY"]), (1400, 100000))
        with self.assertRaises(ValueError):
            banter.Area("x", circle=(0, 0, 1), where="up")
        with self.assertRaises(ValueError):
            banter.Area("x", circle=(0, 0, 1), where="sky", heights=(1, 2))

    def test_cli_areas_rotations_and_packs(self):
        road, remarks = self.road()
        self.st.save(remarks)
        code, out = self.cli("area-add", "Bend", "--corners", "300,0 340,0 340,40 300,20", "--heights", "10", "30")
        self.assertEqual(code, 0, out)
        self.assertIn("Areas added: 1", out)
        code, out = self.cli("area-add", "Market", "--circle", "-9811.7", "8", "35")
        self.assertEqual(code, 0, out)
        code, out = self.cli("area-add", "Market", "--circle", "-9811.7", "8", "50")  # same name: updated
        self.assertIn("Areas changed: 1", out)
        code, out = self.cli("area-add", "Nothing")
        self.assertEqual(code, 2)
        code, out = self.cli("areas")
        self.assertIn("circle r=50", out)
        self.assertIn("2 drawn areas", out)
        code, out = self.cli("rotations")
        self.assertIn("every 8-15 min", out)
        self.assertIn(" 12 in it  Road chatter", out)
        code, out = self.cli("list", "--pack", "road")
        self.assertIn("in Road chatter", out)
        code, out = self.cli("show", "Road chatter")
        self.assertIn('"order": "shuffle"', out)
        self.assertIn("12 dialogues take turns", out)
        code, out = self.cli("show", "Bend")
        self.assertIn('"minY": 10', out)
        pack = os.path.join(self.tmp.name, "road.json")
        code, out = self.cli("export", "road", "-o", pack)
        data = json.load(open(pack, encoding="utf-8"))
        self.assertEqual(([r["id"] for r in data["rotations"]], len(data["conversations"])), ([road.id], 12))
        self.assertEqual(self.cli("validate", pack)[0], 0)
        self.assertEqual([m["id"] for m in data["rotations"][0]["members"]], [c["id"] for c in data["conversations"]])
        data["rotations"][0]["order"] = "backwards"
        data["rotations"][0]["members"][0]["id"] = "c_nowhere"
        json.dump(data, open(pack, "w", encoding="utf-8"))
        code, out = self.cli("validate", pack)
        self.assertEqual(code, 1)
        self.assertIn("shuffle", out)
        self.assertIn("does not exist", out)
        # into an empty studio, the pack brings its rotation along
        other = os.path.join(self.tmp.name, "other")
        settings_mod.save(other, dict(settings_mod.DEFAULTS, gameDir=self.game, bridgeDir=os.path.join(self.tmp.name, "b2")))
        code, out = self.cli("export", "road", "-o", pack)
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            code = cdb.main(["--data", other, "--db", self.db, "import", pack, "--no-publish"])
        self.assertEqual(code, 0, out2.getvalue())
        self.assertIn("Rotations added: 1", out2.getvalue())
        self.assertIn("Added: 12", out2.getvalue())
