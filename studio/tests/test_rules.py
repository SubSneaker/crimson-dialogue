"""Contract 2 conversations: every checking rule, the contract 1 -> 2 conversion, the stored file and its
one-time backup, game settings, bulk changes and importing packs."""
import json
import os
import tempfile
import unittest

import fixture  # noqa: F401
import convs
from convs import Store, ValidationError, clean, to_contract1, upgrade

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
STEP = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}


def ok(**kw):
    return clean(dict({"id": "c_test", "name": "t", "steps": [STEP]}, **kw), SPEC)


def errors(**kw):
    with self_raises() as cm:
        clean(dict({"id": "c_test", "name": "t", "steps": [STEP]}, **kw), SPEC)
    return cm.errors


class self_raises:
    def __enter__(self):
        return self

    def __exit__(self, t, ex, tb):
        if t is not ValidationError:
            raise AssertionError(f"expected ValidationError, got {t}")
        self.errors = ex.errors
        return True


class Checking(unittest.TestCase):
    def test_defaults_and_shape(self):
        c = ok()
        self.assertEqual(c["trigger"], {"kind": "manual"})
        self.assertEqual((c["when"], c["chancePercent"], c["priority"], c["pack"]), ({}, 100, 0, "main"))
        self.assertEqual(c["repeat"], {"mode": "always", "times": 1, "cooldownMinutes": 0})
        self.assertEqual((c["setFlags"], c["clearFlags"]), ([], []))
        self.assertEqual(list(convs.for_plugin(c)), ["id", "name", "enabled", "notes", "pack", "steps", "trigger", "when",
                                                       "chancePercent", "repeat", "priority", "setFlags", "clearFlags"])

    def test_every_trigger_kind_with_its_fields(self):
        cases = {
            "manual": {}, "combat_start": {}, "combat_end": {}, "inspect": {},
            "enter_region": {"regions": [1102]}, "leave_region": {"regions": ["14000"]},
            "near_point": {"x": 1.5, "y": -2, "z": 3, "radius": 40},
            "in_combat": {"minSeconds": 10, "maxSeconds": 30},
            "knowledge_learned": {"knowledge": []},
            "quest_started": {"quests": [1000597]}, "quest_completed": {"missions": [1000004]},
            "companion_joined": {"who": ["Oongka", "Kliff"]}, "companion_left": {"who": []},
            "bounty_pickup": {}, "bounty_load": {},
            "line_heard": {"remarks": ["fight"], "voices": ["nhm_adult_soldier_1"], "stopLine": True},
            "interaction": {"interaction": "pet"}, "idle": {"afterMinutes": 10},
            "interval": {"minMinutes": 5, "maxMinutes": 15},
            "enter_area": {"areas": ["a_market"]}, "leave_area": {"areas": ["a_market", "a_bend"]},
            "rotation": {}, "weather_change": {"weather": ["storm", "rainy"]}, "day_phase": {"phases": []},
            "temperature_change": {"temperature": ["freezing"]},
            "visione_memory": {"memories": ["cd_seq_memory_sinkhole_0001"], "toTheEnd": True},
            "cutscene_ended": {"cutscenes": ["cd_seq_quest_dawn_9000#2", "cd_seq_quest_dawn_0100"]},
            "in_cutscene": {"cutscenes": ["cd_seq_quest_dawn_9000#2"], "after": "dawn_9000_npc_01_00030", "seconds": 4.5},
            "boss_defeated": {"bosses": [{"boss": 2147483241}, {"boss": 10, "fight": "later"}]},
        }
        self.assertEqual(set(cases), {t["kind"] for t in SPEC["triggers"]})
        for kind, fields in cases.items():
            t = ok(trigger=dict(kind=kind, **fields), rotation="r_road")["trigger"]
            self.assertEqual(t["kind"], kind)
        self.assertEqual(ok(trigger={"kind": "leave_region", "regions": ["14000"]})["trigger"]["regions"], [14000])
        self.assertEqual(ok(trigger={"kind": "companion_joined", "who": ["Oongka", "Kliff"]})["trigger"]["who"],
                         ["Kliff", "Oongka"])
        self.assertEqual(ok(trigger={"kind": "idle"})["trigger"], {"kind": "idle", "afterMinutes": 10})  # default

    def test_outlaw_transport(self):
        for value in ("player", "mount", "either"):
            self.assertEqual(ok(when={"bountyCarry": value})["when"], {"bountyCarry": value})
        self.assertEqual(ok(when={"bountyCarry": "any"})["when"], {})
        self.assertIn("when.bountyCarry", errors(when={"bountyCarry": "escaped"}))

    def test_bounty_distance(self):
        for d in (1, 3, 30, 5000):
            rule = {"bountyCarry": "either", "bountyMaxDistance": d}
            self.assertEqual(ok(when=rule)["when"], rule)
        self.assertEqual(ok(when={"bountyCarry": "mount", "bountyMaxDistance": 10})["when"], {"bountyCarry": "mount"})
        self.assertEqual(ok(when={"bountyCarry": "any", "bountyMaxDistance": 30})["when"], {})
        for bad in (0, -1, 2.5, 5001, "no"):
            self.assertIn("when.bountyMaxDistance", errors(when={"bountyCarry": "player", "bountyMaxDistance": bad}))

    def test_trigger_mistakes(self):
        e = errors(trigger={"kind": "teleport"})
        self.assertIn("Unknown kind of trigger", e["trigger.kind"])
        self.assertIn("pick at least one", errors(trigger={"kind": "enter_region", "regions": []})["trigger.regions"])
        self.assertEqual(errors(trigger={"kind": "quest_started"})["trigger.quests"], "Pick at least one of the quests or their parts.")
        self.assertIn("must not be shorter than", errors(trigger={"kind": "in_combat", "minSeconds": 30, "maxSeconds": 10})["trigger.maxSeconds"])
        self.assertIn("must not be shorter than", errors(trigger={"kind": "interval", "minMinutes": 30, "maxMinutes": 10})["trigger.maxMinutes"])
        self.assertIn("whole number", errors(trigger={"kind": "in_combat", "minSeconds": 2.5})["trigger.minSeconds"])
        self.assertIn("from 1 to 5000", errors(trigger={"kind": "near_point", "radius": 0})["trigger.radius"])
        self.assertIn("Pick one of", errors(trigger={"kind": "interaction", "interaction": "hug"})["trigger.interaction"])
        self.assertIn("no setting called", errors(trigger={"kind": "combat_end", "regions": [1]})["trigger.regions"])
        self.assertIn("not a number", errors(trigger={"kind": "enter_region", "regions": ["Pailune"]})["trigger.regions"])
        self.assertIn("Damiane", errors(trigger={"kind": "companion_left", "who": ["Yann"]})["trigger.who"])

    def test_conditions(self):
        w = ok(when={"present": ["Oongka", "Kliff"], "questsDone": [1000597], "questsNotDone": ["1000099", 1000099],
                     "combat": "any", "flagsSet": ["met_oongka"], "inRegions": [], "knowledgeKnown": [1000065]})["when"]
        # sparse: empty lists and "any" are left out; repeats dropped; speakers in the fixed order
        self.assertEqual(w, {"present": ["Kliff", "Oongka"], "questsDone": [1000597], "questsNotDone": [1000099],
                             "knowledgeKnown": [1000065], "flagsSet": ["met_oongka"]})
        self.assertEqual(ok(when={"combat": "calm"})["when"], {"combat": "calm"})
        for name in [c["name"] for c in SPEC["conditions"]]:
            self.assertIn(name, ["present", "absent", "playingAs", "questsDone", "questsNotDone", "questsActive",
                                 "missionsDone", "missionsNotDone", "missionsActive", "bossesBeaten", "bossesNotBeaten",
                                 "lastVisioneIs", "lastVisioneToEnd", "duringScenes", "bountyCarry", "bountyMaxDistance", "knowledgeKnown", "knowledgeUnknown",
                                 "inRegions", "notInRegions", "inAreas", "notInAreas", "timeBetween", "dayPhaseIs", "weatherIs",
                                 "weatherIsNot", "temperatureIs", "temperatureIsNot", "combat", "flagsSet", "flagsClear"])

    def test_condition_mistakes(self):
        e = errors(when={"present": ["Kliff"], "absent": ["Kliff"], "questsDone": [5], "questsNotDone": [5],
                         "flagsSet": ["a b"], "combat": "angry", "weather": "rain", "inRegions": [1], "notInRegions": [1]})
        self.assertIn("can never be true", e["when.present"])
        self.assertIn("can never be true", e["when.questsNotDone"])
        self.assertIn("can never be true", e["when.notInRegions"])
        self.assertIn("not a usable flag name", e["when.flagsSet"])
        self.assertIn("Pick one of", e["when.combat"])
        self.assertIn("no condition called", e["when.weather"])
        self.assertIn("object", errors(when=["x"])["when"])
        self.assertIn("not a number", errors(when={"questsDone": [True]})["when.questsDone"])
        self.assertIn("not a number", errors(when={"questsDone": [-4]})["when.questsDone"])

    def test_chance_repeat_priority_flags_pack_id(self):
        c = ok(chancePercent=30, repeat={"mode": "limited", "times": 3, "cooldownMinutes": 5}, priority=-2,
               setFlags=["a.b-c_1"], clearFlags="x, y", pack="  story  ")
        self.assertEqual((c["chancePercent"], c["repeat"], c["priority"]), (30, {"mode": "limited", "times": 3, "cooldownMinutes": 5}, -2))
        self.assertEqual((c["setFlags"], c["clearFlags"], c["pack"]), (["a.b-c_1"], ["x", "y"], "story"))
        self.assertEqual(ok(repeat={"mode": "once", "times": 9})["repeat"]["times"], 1)
        e = errors(chancePercent=101, repeat={"mode": "sometimes", "times": 0, "cooldownMinutes": -1}, priority=5000,
                   setFlags=["x" * 41], pack="p" * 61, id="bad id")
        for k in ("chancePercent", "repeat.mode", "repeat.times", "repeat.cooldownMinutes", "priority", "setFlags", "pack", "id"):
            self.assertIn(k, e)
        self.assertIn("same time", errors(setFlags=["x"], clearFlags=["x"])["clearFlags"])
        self.assertIn("200 steps", errors(steps=[STEP] * 201)["steps"])


class TimeAndWeather(unittest.TestCase):
    """Web tool 0.5.2: the starts weather_change and day_phase, the conditions timeBetween, dayPhaseIs, weatherIs and
    weatherIsNot (CONTRACT.md 1 and 6c), written exactly as plugin 0.7.2 reads them."""

    def test_the_lists_are_the_plugins(self):
        self.assertEqual([(o["value"], o["label"]) for o in SPEC["weatherKinds"]],
                         [("rainy", "Rain"), ("snowy", "Snow"), ("windy", "Wind"), ("fog", "Fog"), ("cloudy", "Clouds"),
                          ("sunny", "Dry"), ("storm", "Storm")])
        self.assertEqual([(o["value"], o["from"], o["to"]) for o in SPEC["dayPhases"]],
                         [("dawn", "04:00", "07:00"), ("day", "07:00", "18:00"), ("dusk", "18:00", "21:00"), ("night", "21:00", "04:00")])
        # the same lists as the plugin's own (src\weather_data.h), when the plugin's source is next to the studio
        hdr = os.path.join(os.path.dirname(fixture.STUDIO), "src", "weather_data.h")
        if os.path.isfile(hdr):
            import re
            text = open(hdr, encoding="utf-8").read()
            self.assertEqual([(k, g, sh) for k, g, sh in re.findall(r'\{"(\w+)", "(\w+)", "([\w ]+)", "', text)],
                             [(o["value"], o["game"], o["label"].lower()) for o in SPEC["weatherKinds"]])
            mins = lambda t: int(t[:2]) * 60 + int(t[3:])  # noqa: E731
            self.assertEqual([(k, int(f), int(t)) for k, _s, f, t in re.findall(r'\{"(\w+)", "(\w+)", (\d+), (\d+)\}', text)],
                             [(o["value"], mins(o["from"]), mins(o["to"])) for o in SPEC["dayPhases"]])
        # every field that uses them has them as its options
        fields = [f for t in SPEC["triggers"] for f in t.get("fields", [])] + SPEC["conditions"]
        for f in fields:
            if f.get("optionsFrom"):
                self.assertEqual([o["value"] for o in f["options"]], [o["value"] for o in SPEC[f["optionsFrom"]]])

    def test_starts(self):
        self.assertEqual(ok(trigger={"kind": "weather_change", "weather": ["storm", "rainy", "storm"]})["trigger"],
                         {"kind": "weather_change", "weather": ["rainy", "storm"]})          # the plugin's order, once each
        self.assertEqual(ok(trigger={"kind": "weather_change"})["trigger"], {"kind": "weather_change", "weather": []})  # any
        self.assertEqual(ok(trigger={"kind": "day_phase", "phases": ["night", "dawn"]})["trigger"],
                         {"kind": "day_phase", "phases": ["dawn", "night"]})
        self.assertEqual(ok(trigger={"kind": "day_phase", "phases": "dusk"})["trigger"]["phases"], ["dusk"])
        e = errors(trigger={"kind": "weather_change", "weather": ["rain"]})
        self.assertIn("'rain' is not one of: rainy (Rain)", e["trigger.weather"])
        self.assertIn("sunny (Dry)", e["trigger.weather"])
        self.assertIn("trigger.phases", errors(trigger={"kind": "day_phase", "phases": ["noon"]}))
        self.assertIn("trigger.phases", errors(trigger={"kind": "day_phase", "phases": 5}))

    def test_time_window(self):
        tw = lambda f, t: ok(when={"timeBetween": {"from": f, "to": t}})["when"]["timeBetween"]  # noqa: E731
        self.assertEqual(tw("19:00", "05:00"), {"from": "19:00", "to": "05:00"})     # past midnight
        self.assertEqual(tw("7:05", "24:00"), {"from": "07:05", "to": "24:00"})      # as the plugin reads it
        self.assertEqual(tw(" 6:00 ", "6:00"), {"from": "06:00", "to": "06:00"})     # the whole day
        for f, t in (("25:00", "01:00"), ("19:60", "05:00"), ("24:30", "01:00"), ("7", "08:00"), ("19:00", "noon")):
            self.assertIn("like 19:00", errors(when={"timeBetween": {"from": f, "to": t}})["when.timeBetween"], (f, t))
        self.assertIn("Fill in both times", errors(when={"timeBetween": {"from": "19:00"}})["when.timeBetween"])
        self.assertIn("only 'from' and 'to'", errors(when={"timeBetween": {"from": "1:00", "to": "2:00", "at": 3}})["when.timeBetween"])
        self.assertIn("when.timeBetween", errors(when={"timeBetween": "19:00-05:00"}))
        # not given: no condition at all
        for empty in (None, {}, {"from": "", "to": ""}):
            self.assertNotIn("timeBetween", ok(when={"timeBetween": empty})["when"])
        self.assertEqual(convs.time_window_words({"from": "19:00", "to": "05:00"}), "between 19:00 and 05:00 (past midnight)")
        self.assertEqual(convs.time_window_words({"from": "07:00", "to": "24:00"}), "between 07:00 and 24:00")
        self.assertEqual(convs.time_window_words({"from": "06:00", "to": "06:00"}), "")

    def test_part_of_day_and_weather_conditions(self):
        w = ok(when={"dayPhaseIs": ["night", "dusk"], "weatherIs": ["storm", "rainy"], "weatherIsNot": ["fog"]})["when"]
        self.assertEqual(w, {"dayPhaseIs": ["dusk", "night"], "weatherIs": ["rainy", "storm"], "weatherIsNot": ["fog"]})
        self.assertEqual(list(ok(when={"weatherIsNot": ["fog"], "timeBetween": {"from": "1:00", "to": "2:00"},
                                       "combat": "calm", "present": ["Kliff"]})["when"]),
                         ["present", "timeBetween", "weatherIsNot", "combat"])            # the order of triggers.json
        self.assertEqual(ok(when={"dayPhaseIs": [], "weatherIs": []})["when"], {})
        e = errors(when={"weatherIs": ["sunny", "fog"], "weatherIsNot": ["sunny"]})
        self.assertEqual(e["when.weatherIsNot"], "Dry cannot be in both 'The weather is' and 'The weather is NOT': that can never be true.")
        self.assertIn("when.dayPhaseIs", errors(when={"dayPhaseIs": ["evening"]}))

    def test_rotations_take_them_too(self):
        r = convs.clean_rotation({"id": "r_night", "name": "Night", "trigger": {"kind": "day_phase", "phases": ["night"]},
                                  "when": {"weatherIs": ["windy"], "timeBetween": {"from": "22:00", "to": "3:00"}}}, SPEC)
        p = convs.rotation_for_plugin(r)
        self.assertEqual((p["trigger"], p["when"]), ({"kind": "day_phase", "phases": ["night"]},
                                                     {"timeBetween": {"from": "22:00", "to": "03:00"}, "weatherIs": ["windy"]}))
        c = convs.for_plugin(ok(trigger={"kind": "weather_change", "weather": ["snowy"]},
                                when={"dayPhaseIs": ["dawn"], "weatherIsNot": ["storm"]}))
        self.assertEqual((c["trigger"], c["when"]), ({"kind": "weather_change", "weather": ["snowy"]},
                                                     {"dayPhaseIs": ["dawn"], "weatherIsNot": ["storm"]}))


class BodyTemperature(unittest.TestCase):
    """Web tool 0.6.3: the start temperature_change and the conditions temperatureIs and temperatureIsNot (CONTRACT.md
    1 and 6d), written exactly as plugin 0.7.4 reads them."""

    def test_the_stages(self):
        self.assertEqual([(o["value"], o["game"], o["label"]) for o in SPEC["temperatureStages"]],
                         [("frozen", "Freeze", "Frozen solid"), ("freezing", "FreezePhase1", "Freezing"), ("cold", "Cold", "Cold"),
                          ("normal", "None", "Normal"), ("hot", "Hot", "Hot"), ("overheating", "BurnPhase1", "Overheating"),
                          ("burning", "Burn", "On fire")])
        self.assertTrue(all(o["means"] for o in SPEC["temperatureStages"]))
        # the same list as the plugin's own (src\temperature_data.h), when the plugin's source is next to the studio
        hdr = os.path.join(os.path.dirname(fixture.STUDIO), "src", "temperature_data.h")
        if os.path.isfile(hdr):
            import re
            with open(hdr, encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(re.findall(r'\{"(\w+)", "(\w+)", "([\w ]+)", "', text),
                             [(o["value"], o["game"], o["label"].lower()) for o in SPEC["temperatureStages"]])
        t = next(t for t in SPEC["triggers"] if t["kind"] == "temperature_change")
        self.assertEqual((t["needs"], t["group"], t["fields"][0]["name"]), ("trigger:temperature_change", "timeweather", "temperature"))
        self.assertEqual([o["label"] for o in t["fields"][0]["options"]][:2], ["Frozen solid", "Freezing"])
        cds = {c["name"]: c for c in SPEC["conditions"]}
        self.assertEqual((cds["temperatureIs"]["opposite"], cds["temperatureIsNot"]["opposite"], cds["temperatureIs"]["group"]),
                         ("temperatureIsNot", "temperatureIs", "time"))
        # the group is renamed, no "any cold / any hot" groups of stages
        self.assertEqual({g["name"]: g["label"] for g in SPEC["triggerGroups"]}["timeweather"], "Time of day, weather and body temperature")
        self.assertEqual({g["name"]: g["label"] for g in SPEC["conditionGroups"]}["time"], "Time of day, weather and body temperature")
        self.assertEqual(len(SPEC["temperatureStages"]), 7)

    def test_start(self):
        self.assertEqual(ok(trigger={"kind": "temperature_change", "temperature": ["burning", "freezing", "burning"]})["trigger"],
                         {"kind": "temperature_change", "temperature": ["freezing", "burning"]})   # cold to hot, once each
        self.assertEqual(ok(trigger={"kind": "temperature_change"})["trigger"],
                         {"kind": "temperature_change", "temperature": []})                        # any change
        self.assertEqual(ok(trigger={"kind": "temperature_change", "temperature": "cold"})["trigger"]["temperature"], ["cold"])
        e = errors(trigger={"kind": "temperature_change", "temperature": ["Freeze"]})
        self.assertIn("'Freeze' is not one of: frozen (Frozen solid)", e["trigger.temperature"])
        self.assertIn("burning (On fire)", e["trigger.temperature"])
        self.assertIn("trigger.temperature", errors(trigger={"kind": "temperature_change", "temperature": 3}))

    def test_conditions(self):
        w = ok(when={"temperatureIs": ["freezing", "frozen"], "temperatureIsNot": ["hot"], "weatherIsNot": ["fog"],
                     "combat": "calm"})["when"]
        self.assertEqual(w, {"weatherIsNot": ["fog"], "temperatureIs": ["frozen", "freezing"], "temperatureIsNot": ["hot"],
                             "combat": "calm"})                                                 # the order of triggers.json
        self.assertEqual(ok(when={"temperatureIs": [], "temperatureIsNot": []})["when"], {})
        e = errors(when={"temperatureIs": ["cold", "burning"], "temperatureIsNot": ["burning"]})
        self.assertEqual(e["when.temperatureIsNot"],
                         "On fire cannot be in both 'The body temperature is' and 'The body temperature is NOT': that can never be true.")
        self.assertIn("when.temperatureIs", errors(when={"temperatureIs": ["chilly"]}))

    def test_rotations_take_them_too(self):
        r = convs.clean_rotation({"id": "r_cold", "name": "Cold", "trigger": {"kind": "temperature_change", "temperature": ["cold"]},
                                  "when": {"temperatureIsNot": ["normal"], "dayPhaseIs": ["night"]}}, SPEC)
        p = convs.rotation_for_plugin(r)
        self.assertEqual((p["trigger"], p["when"]), ({"kind": "temperature_change", "temperature": ["cold"]},
                                                     {"dayPhaseIs": ["night"], "temperatureIsNot": ["normal"]}))
        c = convs.for_plugin(ok(trigger={"kind": "temperature_change", "temperature": []}, when={"temperatureIs": ["hot"]}))
        self.assertEqual((c["trigger"], c["when"]), ({"kind": "temperature_change", "temperature": []}, {"temperatureIs": ["hot"]}))


class Contract1(unittest.TestCase):
    OLD = {"id": "c_1296", "name": "Old", "enabled": True, "notes": "", "steps": [STEP],
           "trigger": {"kind": "manual"},
           "conditions": {"speakersPresent": ["Kliff", "Oongka"], "cooldownMinutes": 10, "chancePercent": 70},
           "createdMs": 1, "updatedMs": 2}

    def test_conditions_are_read_as_contract_2(self):
        c = upgrade(self.OLD)
        self.assertNotIn("conditions", c)
        self.assertEqual(c["when"], {"present": ["Kliff", "Oongka"]})
        self.assertEqual(c["repeat"], {"mode": "always", "times": 1, "cooldownMinutes": 10})
        self.assertEqual((c["chancePercent"], c["pack"], c["createdMs"]), (70, "main", 1))
        self.assertIs(upgrade(c), c)  # the new shape is left alone

    def test_zone_becomes_near_point(self):
        c = upgrade(dict(self.OLD, trigger={"kind": "zone", "x": 1, "y": 2, "z": 3, "radius": 30, "once": True}))
        self.assertEqual(c["trigger"], {"kind": "near_point", "x": 1, "y": 2, "z": 3, "radius": 30})
        self.assertEqual(c["repeat"]["mode"], "once")
        c = upgrade(dict(self.OLD, trigger={"kind": "zone", "x": 1, "y": 2, "z": 3, "radius": 30, "once": False}))
        self.assertEqual(c["repeat"]["mode"], "always")
        self.assertEqual(clean(dict(self.OLD, trigger={"kind": "interval", "minMinutes": 1, "maxMinutes": 2}), SPEC)["trigger"]["kind"], "interval")

    def test_back_to_contract_1_for_an_old_plugin(self):
        c = clean(dict(self.OLD, trigger={"kind": "near_point", "x": 1, "y": 2, "z": 3, "radius": 30},
                       repeat={"mode": "once"}), SPEC)
        old = to_contract1(c)
        self.assertEqual(set(old), {"id", "name", "enabled", "notes", "steps", "trigger", "conditions"})
        self.assertEqual(old["trigger"], {"kind": "zone", "x": 1, "y": 2, "z": 3, "radius": 30, "once": True})
        self.assertEqual(old["conditions"], {"speakersPresent": ["Kliff", "Oongka"], "cooldownMinutes": 0, "chancePercent": 70})
        self.assertEqual(to_contract1(clean(dict(self.OLD, trigger={"kind": "idle"}), SPEC))["trigger"], {"kind": "manual"})


class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "conversations.json")
        self.store = Store(self.path, SPEC)

    def tearDown(self):
        self.tmp.cleanup()

    def test_old_file_is_converted_on_reading_and_backed_up_once_on_first_save(self):
        old = {"contract": 1, "conversations": [Contract1.OLD]}
        raw = json.dumps(old, indent=1)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(raw)
        self.assertTrue(self.store.needs_backup())
        c = self.store.all()[0]
        self.assertEqual(c["when"], {"present": ["Kliff", "Oongka"]})
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), raw)  # reading never rewrites the file
        self.assertFalse(os.path.exists(self.store.backup_path))
        self.store.update("c_1296", dict(c, name="New name"))
        with open(self.store.backup_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), raw)  # the backup is the untouched old file
        with open(self.path, encoding="utf-8") as f:
            new = json.load(f)
        self.assertEqual(new["contract"], 2)
        self.assertNotIn("conditions", new["conversations"][0])
        self.assertEqual(new["conversations"][0]["createdMs"], 1)
        self.assertFalse(self.store.needs_backup())
        self.store.update("c_1296", dict(c, name="Again"))
        with open(self.store.backup_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), raw)  # never overwritten

    def test_no_backup_for_a_new_file(self):
        self.store.create({"name": "x"})
        self.assertFalse(os.path.exists(self.store.backup_path))

    def test_defaults(self):
        self.assertEqual(self.store.defaults(), convs.default_settings(SPEC))
        d = self.store.set_defaults({"minGapSeconds": 30, "autoPlay": False})
        self.assertEqual((d["minGapSeconds"], d["autoPlay"], d["combatOverSeconds"]), (30, False, 8))
        with self.assertRaises(ValidationError) as cm:
            self.store.set_defaults({"combatOverSeconds": 1, "nope": 1})
        self.assertIn("2 to 60", cm.exception.errors["combatOverSeconds"])
        self.assertIn("nope", cm.exception.errors)
        self.assertEqual(Store(self.path, SPEC).defaults()["minGapSeconds"], 30)

    def test_create_keeps_a_good_unused_id(self):
        a = self.store.create({"id": "c_mine", "name": "a"})
        b = self.store.create({"id": "c_mine", "name": "b"})
        self.assertEqual(a["id"], "c_mine")
        self.assertNotEqual(b["id"], "c_mine")

    def test_bulk(self):
        ids = [self.store.create({"name": f"n{i}"})["id"] for i in range(4)]
        self.assertEqual(self.store.bulk(ids[:2], "disable"), 2)
        self.assertEqual([c["enabled"] for c in self.store.all()], [False, False, True, True])
        self.assertEqual(self.store.bulk(ids[:1], "enable"), 1)
        self.assertEqual(self.store.bulk(ids[2:], "pack", "camp"), 2)
        self.assertEqual([c["pack"] for c in self.store.all()], ["main", "main", "camp", "camp"])
        self.assertEqual(self.store.bulk(ids[1:2], "duplicate"), 1)
        self.assertEqual([c["name"] for c in self.store.all()], ["n0", "n1", "n1 (copy)", "n2", "n3"])
        self.assertEqual(self.store.bulk(ids[:2], "delete"), 2)
        self.assertEqual(len(self.store.all()), 3)
        with self.assertRaises(ValidationError):
            self.store.bulk(ids, "pack", "")
        with self.assertRaises(ValidationError):
            self.store.bulk(ids, "explode")

    def test_import_merges_by_id_and_is_all_or_nothing(self):
        a = {"id": "c_a", "name": "A", "steps": [STEP]}
        b = {"id": "c_b", "name": "B", "steps": [STEP], "trigger": {"kind": "combat_end"}, "chancePercent": 30}
        rep = self.store.import_many([a, b])
        self.assertEqual((rep["added"], rep["changed"], rep["unchanged"]), (["c_a", "c_b"], [], []))
        rep = self.store.import_many([a, dict(b, chancePercent=40)])
        self.assertEqual((rep["added"], rep["changed"], rep["unchanged"]), ([], ["c_b"], ["c_a"]))
        self.assertEqual(self.store.get("c_b")["chancePercent"], 40)
        rep = self.store.import_many([dict(a, name="A2")], dry_run=True)
        self.assertEqual(rep["changed"], ["c_a"])
        self.assertEqual(self.store.get("c_a")["name"], "A")  # dry run saved nothing
        with self.assertRaises(ValidationError) as cm:
            self.store.import_many([dict(a, name="A3"), {"id": "c_c", "name": "C", "chancePercent": 500}, {"name": "no id"}])
        self.assertIn("chancePercent", cm.exception.errors["C"])
        self.assertIn("id", cm.exception.errors["no id"])
        self.assertEqual(self.store.get("c_a")["name"], "A")  # nothing saved
        with self.assertRaises(ValidationError) as cm:
            self.store.import_many([a, a])
        self.assertIn("twice", json.dumps(cm.exception.errors))
        # a pack in the old shape is converted too
        rep = self.store.import_many([dict(Contract1.OLD, id="c_old")])
        self.assertEqual(self.store.get("c_old")["when"], {"present": ["Kliff", "Oongka"]})


if __name__ == "__main__":
    unittest.main()
