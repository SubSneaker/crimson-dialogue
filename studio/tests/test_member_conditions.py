"""A rotation member's own conditions ("Only when…" on its row): checked by the plugin on top of the rotation's own
(CONTRACT.md 6a: a member keeps its own `when`), optionally joined with the conversation's own conditions
("ownWhen"). How two sets of conditions become one, how they are kept, cleaned and written for the game, and that
areas used only by a member are known to the area bookkeeping. Temporary folders only."""
import unittest

import convs
from convs import ValidationError, member_when
from test_packs import Base, HELLO, ROAD, WHERE

PARENTS = {1102: 14000, 14000: 12, 12: 2, 2: 1, 41170: 11050, 11050: 13, 13: 4, 4: 1}   # as in the game's catalogue


class Joining(unittest.TestCase):
    def test_every_one_of_lists_are_joined(self):
        w, notes, never = member_when({"questsDone": [2], "present": ["Oongka"]}, {"questsDone": [1], "flagsSet": ["a"]})
        self.assertEqual(w, {"questsDone": [1, 2], "flagsSet": ["a"], "present": ["Oongka"]})
        self.assertEqual((notes, never), ([], None))

    def test_one_at_a_time_keeps_what_both_allow(self):
        w, _, never = member_when({"dayPhaseIs": ["night", "dusk"]}, {"dayPhaseIs": ["night", "dawn"]})
        self.assertEqual((w, never), ({"dayPhaseIs": ["night"]}, None))
        _, _, never = member_when({"dayPhaseIs": ["night"]}, {"dayPhaseIs": ["day"]})
        self.assertTrue(never)
        _, _, never = member_when({"playingAs": ["Kliff"]}, {"playingAs": ["Oongka"]})
        self.assertTrue(never)

    def test_opposites_can_never_hold(self):
        _, _, never = member_when({"questsNotDone": [1000099]}, {"questsDone": [1000099]},
                                  labels={"questsDone": "After these quests", "questsNotDone": "Before these quests"})
        self.assertIn("After these quests", never)
        _, _, never = member_when({"absent": ["Oongka"]}, {"present": ["Oongka"]})
        self.assertTrue(never)

    def test_bounty_carrier(self):
        for carrier in ("player", "mount"):
            specific = {"bountyCarry": carrier}
            either = {"bountyCarry": "either"}
            self.assertEqual(member_when(specific, either)[0], specific)
            self.assertEqual(member_when(either, specific)[0], specific)
        self.assertTrue(member_when({"bountyCarry": "player"}, {"bountyCarry": "mount"})[2])

    def test_member_uses_tighter_distance(self):
        for a, b in ((3, 30), (30, 3), (10, 30), (30, 10)):
            x, y = ({"bountyCarry": "mount", **({"bountyMaxDistance": d} if d != 10 else {})} for d in (a, b))
            self.assertEqual(member_when(x, y)[0].get("bountyMaxDistance", 10), min(a, b))

    def test_fighting_and_calm(self):
        self.assertEqual(member_when({"combat": "calm"}, {"combat": "any"})[0], {"combat": "calm"})
        self.assertTrue(member_when({"combat": "calm"}, {"combat": "fighting"})[2])

    def test_a_smaller_place_inside_a_bigger_one_counts(self):
        # the conversation says Pailune, the member the City of Pailune inside it: the city
        w, notes, never = member_when({"inRegions": [1102]}, {"inRegions": [2]}, PARENTS.get)
        self.assertEqual((w["inRegions"], notes, never), ([1102], [], None))
        # the other way round too
        w, notes, _ = member_when({"inRegions": [2]}, {"inRegions": [1102]}, PARENTS.get)
        self.assertEqual((w["inRegions"], notes), ([1102], []))
        # places that do not lie in one another: the member's own counts, and a note says so
        w, notes, never = member_when({"inRegions": [41170]}, {"inRegions": [1102]}, PARENTS.get, {"inRegions": "Places"})
        self.assertEqual((w["inRegions"], never), ([41170], None))
        self.assertEqual(len(notes), 1)
        self.assertIn("Places", notes[0])

    def test_weather_and_areas_keep_what_they_share(self):
        w, notes, _ = member_when({"weatherIs": ["rainy", "storm"]}, {"weatherIs": ["rainy"]})
        self.assertEqual((w["weatherIs"], notes), (["rainy"], []))
        w, notes, _ = member_when({"weatherIs": ["snowy"]}, {"weatherIs": ["rainy"]})
        self.assertEqual(w["weatherIs"], ["snowy"])
        self.assertEqual(len(notes), 1)
        self.assertTrue(member_when({"weatherIs": ["rainy"]}, {"weatherIsNot": ["rainy"]})[2])

    def test_clock_windows_overlap(self):
        w, notes, never = member_when({"timeBetween": {"from": "19:00", "to": "05:00"}},
                                      {"timeBetween": {"from": "22:00", "to": "08:00"}})
        self.assertEqual((w["timeBetween"], notes, never), ({"from": "22:00", "to": "05:00"}, [], None))
        w, _, _ = member_when({"timeBetween": {"from": "06:00", "to": "12:00"}},
                              {"timeBetween": {"from": "10:00", "to": "10:00"}})       # the whole day
        self.assertEqual(w["timeBetween"], {"from": "06:00", "to": "12:00"})
        w, _, _ = member_when({"timeBetween": {"from": "20:00", "to": "24:00"}}, {"timeBetween": {"from": "12:00", "to": "00:00"}})
        self.assertEqual(w["timeBetween"], {"from": "20:00", "to": "24:00"})
        self.assertTrue(member_when({"timeBetween": {"from": "06:00", "to": "08:00"}},
                                    {"timeBetween": {"from": "20:00", "to": "22:00"}})[2])
        # 18:00-06:00 and 04:00-20:00 meet twice (04-06 and 18-20): one window cannot say that
        w, notes, never = member_when({"timeBetween": {"from": "18:00", "to": "06:00"}},
                                      {"timeBetween": {"from": "04:00", "to": "20:00"}})
        self.assertEqual((w["timeBetween"], len(notes), never), ({"from": "18:00", "to": "06:00"}, 1, None))

    def test_body_temperature_is_one_stage_at_a_time(self):
        """Web tool 0.6.3: "the body temperature is" keeps what both allow, like the part of the day; nothing in common
        can never hold."""
        labels = {"temperatureIs": "The body temperature is", "temperatureIsNot": "The body temperature is NOT"}
        w, notes, never = member_when({"temperatureIs": ["frozen", "freezing", "cold"]}, {"temperatureIs": ["freezing", "cold", "normal"]})
        self.assertEqual((w, notes, never), ({"temperatureIs": ["freezing", "cold"]}, [], None))
        _, notes, never = member_when({"temperatureIs": ["hot"]}, {"temperatureIs": ["cold"]}, labels=labels)
        self.assertIn("The body temperature is", never)
        self.assertEqual(notes, [])
        # the same lists: as they are
        self.assertEqual(member_when({"temperatureIs": ["burning"]}, {"temperatureIs": ["burning"]})[0], {"temperatureIs": ["burning"]})

    def test_body_temperature_is_not_lists_are_joined(self):
        w, notes, never = member_when({"temperatureIsNot": ["hot"], "present": ["Oongka"]},
                                      {"temperatureIsNot": ["normal", "cold"], "dayPhaseIs": ["night"]})
        self.assertEqual(w, {"temperatureIsNot": ["normal", "cold", "hot"], "dayPhaseIs": ["night"], "present": ["Oongka"]})
        self.assertEqual((notes, never), ([], None))

    def test_body_temperature_is_and_is_not(self):
        labels = {"temperatureIs": "The body temperature is", "temperatureIsNot": "The body temperature is NOT"}
        # the same stage in "is" and in "is NOT": opposites, it never plays
        _, _, never = member_when({"temperatureIs": ["cold"]}, {"temperatureIsNot": ["cold"]}, labels=labels)
        self.assertIn("“The body temperature is” and “The body temperature is NOT”", never)
        self.assertTrue(member_when({"temperatureIsNot": ["freezing", "frozen"]}, {"temperatureIs": ["frozen", "freezing"]})[2])
        # cold or freezing, but not cold: freezing (only one stage holds at a time)
        w, notes, never = member_when({"temperatureIs": ["freezing", "cold"]}, {"temperatureIsNot": ["cold", "hot"]})
        self.assertEqual((w, notes, never), ({"temperatureIsNot": ["cold", "hot"], "temperatureIs": ["freezing"]}, [], None))
        # stages that do not meet: no clash
        w, _, never = member_when({"temperatureIs": ["hot"]}, {"temperatureIsNot": ["cold"]})
        self.assertEqual((w, never), ({"temperatureIsNot": ["cold"], "temperatureIs": ["hot"]}, None))

    def test_without_own_conditions_the_member_conditions_are_used_as_they_are(self):
        self.assertEqual(member_when({"dayPhaseIs": ["night"]}, None), ({"dayPhaseIs": ["night"]}, [], None))
        self.assertEqual(member_when(None, {"present": ["Oongka"]}), ({"present": ["Oongka"]}, [], None))


class WholePacks(unittest.TestCase):
    """What a whole pack brings into a rotation (web tool 0.6.4): no bare copy of a line one of its dialogues says, and
    a dialogue or line that also has its own row comes from that row, with that row's conditions."""
    CONVS = {"c_cold": {"id": "c_cold", "steps": [{"lineKey": "u1", "soundFormat": 1, "voice": "cdb_kliff"}],
                        "when": {"temperatureIs": ["cold"]}},
             "c_rain": {"id": "c_rain", "steps": [{"lineKey": "u3", "soundFormat": 1, "voice": "cdb_kliff"}]}}
    PACK = {"p": {"conversations": ["c_cold", "c_rain"], "lines": ["u1", "u2", "u3"]}}

    def plays(self, members):
        plays, _ = convs.expand_rotations([{"id": "r_t", "members": members}], self.CONVS, self.PACK)
        return [(x["kind"], x["member"].get("id") or x["member"].get("lineKey"), x["member"].get("ownWhen", False),
                 x["member"].get("when")) for x in plays]

    def test_no_bare_copy_of_a_line_its_dialogues_say(self):
        got = self.plays([{"type": "pack", "id": "p"}])
        self.assertEqual([(k, i) for k, i, _, _ in got], [("conversation", "c_cold"), ("conversation", "c_rain"), ("line", "u2")])

    def test_its_own_row_wins_over_the_pack(self):
        got = self.plays([{"type": "pack", "id": "p"},
                          {"type": "conversation", "id": "c_rain", "ownWhen": True, "when": {"weatherIs": ["rainy"]}},
                          {"type": "line", "lineKey": "u2", "custom": True, "when": {"dayPhaseIs": ["night"]}}])
        self.assertEqual(got, [("conversation", "c_cold", False, None),
                               ("conversation", "c_rain", True, {"weatherIs": ["rainy"]}),
                               ("line", "u2", False, {"dayPhaseIs": ["night"]})])

    def test_the_pack_members_own_conditions_reach_what_it_brings(self):
        got = self.plays([{"type": "pack", "id": "p", "ownWhen": True, "when": {"combat": "calm"}}])
        self.assertEqual(got, [("conversation", "c_cold", True, {"combat": "calm"}), ("conversation", "c_rain", True, {"combat": "calm"}),
                               ("line", "u2", False, {"combat": "calm"})])


class Members(Base):
    def test_a_member_keeps_its_own_conditions(self):
        a = self.app()
        c = a.store.create({"name": "Rain talk", "steps": [HELLO, WHERE], "when": {"present": ["Oongka"]}})
        r = a.store.create_rotation(dict(ROAD), members=[
            {"type": "conversation", "id": c["id"], "when": {"weatherIs": ["rainy"], "combat": "any"}, "ownWhen": True},
            dict(HELLO, type="line", when={"dayPhaseIs": ["night"]}, ownWhen=True)])
        self.assertEqual(r["members"][0], {"type": "conversation", "id": c["id"], "when": {"weatherIs": ["rainy"]},
                                           "ownWhen": True})
        # a line has no conditions of its own to bring along
        self.assertEqual(r["members"][1], dict(HELLO, type="line", when={"dayPhaseIs": ["night"]}))
        # adding what is already in it keeps its settings; reordering keeps them too
        r = a.store.set_members(r["id"], add=[{"type": "conversation", "id": c["id"]}])
        self.assertEqual(r["members"][0]["when"], {"weatherIs": ["rainy"]})
        r = a.store.set_members(r["id"], members=list(reversed(r["members"])))
        self.assertEqual([m.get("when") for m in r["members"]], [{"dayPhaseIs": ["night"]}, {"weatherIs": ["rainy"]}])

    def test_bad_conditions_are_refused_in_words(self):
        a = self.app()
        c = a.store.create({"name": "x", "steps": [HELLO]})
        r = a.store.create_rotation(dict(ROAD), members=[c["id"]])
        with self.assertRaises(ValidationError) as cm:
            a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"], "when": {"dayPhaseIs": ["noon"]}}])
        self.assertIn("Its own conditions", " ".join(cm.exception.errors.values()))
        with self.assertRaises(ValidationError) as cm:
            a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"], "when": {"inAreas": ["a_nowhere"]}}])
        with self.assertRaises(ValidationError):
            a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"],
                                                   "when": {"questsDone": [1], "questsNotDone": [1]}}])

    def test_written_for_the_game(self):
        a = self.app()
        road = a.library.create_pack("Road")
        own = {"present": ["Oongka"], "questsDone": [1000112], "dayPhaseIs": ["night", "dusk"]}
        c1 = a.store.create({"name": "Night talk", "steps": [HELLO, WHERE], "when": own,
                             "trigger": {"kind": "combat_end"}, "chancePercent": 30})
        c2 = a.store.create({"name": "Keeps nothing", "steps": [WHERE], "when": {"questsDone": [1000099]}})
        c3 = a.store.create({"name": "In the pack", "pack": road["id"], "steps": [HELLO], "when": {"flagsSet": ["met"]}})
        r = a.store.create_rotation(dict(ROAD), members=[
            {"type": "conversation", "id": c1["id"], "when": {"dayPhaseIs": ["night"], "weatherIs": ["rainy"]}, "ownWhen": True},
            {"type": "conversation", "id": c2["id"], "when": {"weatherIs": ["snowy"]}},
            dict(HELLO, type="line", when={"weatherIs": ["windy"]}),
            {"type": "pack", "id": road["id"], "when": {"dayPhaseIs": ["dawn"]}, "ownWhen": True}])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        by_name = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        # own conditions joined with the member's: Oongka there, after the quest, at night (what both allow), in rain
        self.assertEqual(by_name["Night talk"]["when"], {"present": ["Oongka"], "questsDone": [1000112],
                                                         "dayPhaseIs": ["night"], "weatherIs": ["rainy"]})
        # its own chance counts (web tool 0.8.0, CONTRACT.md 6l); its own start (a fight being over, another kind than
        # the rotation's "now and then") makes it play at its own moment, under the rotation's conditions and switch
        self.assertEqual((by_name["Night talk"]["chancePercent"], by_name["Night talk"]["trigger"]),
                         (30, {"kind": "rotation"}))
        self.assertEqual((by_name["Night talk"]["rotationRole"], by_name["Night talk"]["ownStart"]), ("own", {"kind": "combat_end"}))
        self.assertNotIn("rotationRole", by_name["Keeps nothing"])
        # without "its own count too": only the member's
        self.assertEqual(by_name["Keeps nothing"]["when"], {"weatherIs": ["snowy"]})
        # a single line
        self.assertEqual(by_name["Kliff: Hello there."]["when"], {"weatherIs": ["windy"]})
        # a pack hands its member conditions (and "its own count too") to what it brings in
        self.assertEqual(by_name["In the pack"]["when"], {"flagsSet": ["met"], "dayPhaseIs": ["dawn"]})
        self.assertEqual(p["memberNotes"], [])

    def test_one_that_could_never_play_is_left_out_and_named(self):
        a = self.app()
        c = a.store.create({"name": "Day talk", "steps": [HELLO], "when": {"dayPhaseIs": ["day"]}})
        a.store.create_rotation(dict(ROAD), members=[
            {"type": "conversation", "id": c["id"], "when": {"dayPhaseIs": ["night"]}, "ownWhen": True}])
        p = a.publish(force=True)
        self.assertFalse([g for g in self.game_file()["conversations"] if g["name"] == "Day talk"])
        self.assertTrue(any(x["id"] == c["id"] and "never" in x["why"] for x in p["leftOut"]), p["leftOut"])

    def test_body_temperature_written_for_the_game(self):
        """Web tool 0.6.3: a member's own "only when freezing" joined with the dialogue's own, written for the game; a
        member whose stages can never meet the dialogue's is left out and named."""
        a = self.app()
        c1 = a.store.create({"name": "Freezing talk", "steps": [HELLO], "when": {"temperatureIs": ["frozen", "freezing", "cold"]}})
        c2 = a.store.create({"name": "Warm talk", "steps": [WHERE], "when": {"temperatureIsNot": ["cold", "freezing"]}})
        c3 = a.store.create({"name": "Never talk", "steps": [HELLO, WHERE], "when": {"temperatureIs": ["hot"]}})
        r = a.store.create_rotation(dict(ROAD, trigger={"kind": "temperature_change", "temperature": ["freezing", "frozen"]}), members=[
            {"type": "conversation", "id": c1["id"], "when": {"temperatureIs": ["freezing", "frozen"]}, "ownWhen": True},
            {"type": "conversation", "id": c2["id"], "when": {"temperatureIs": ["freezing", "normal"]}, "ownWhen": True},
            {"type": "conversation", "id": c3["id"], "when": {"temperatureIs": ["cold"]}, "ownWhen": True},
            dict(HELLO, type="line", when={"temperatureIsNot": ["normal"]})])
        self.assertEqual(r["trigger"], {"kind": "temperature_change", "temperature": ["frozen", "freezing"]})
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        f = self.game_file()
        self.assertEqual(next(x for x in f["rotations"] if x["id"] == r["id"])["trigger"],
                         {"kind": "temperature_change", "temperature": ["frozen", "freezing"]})
        by_name = {g["name"]: g for g in f["conversations"] if g.get("rotation") == r["id"]}
        self.assertEqual(by_name["Freezing talk"]["when"], {"temperatureIs": ["frozen", "freezing"]})
        # freezing or normal, but not cold or freezing: normal
        self.assertEqual(by_name["Warm talk"]["when"], {"temperatureIsNot": ["freezing", "cold"], "temperatureIs": ["normal"]})
        self.assertEqual(by_name["Kliff: Hello there."]["when"], {"temperatureIsNot": ["normal"]})
        self.assertNotIn("Never talk", by_name)
        self.assertTrue(any(x["id"] == c3["id"] and "never" in x["why"] for x in p["leftOut"]), p["leftOut"])
        self.assertEqual(p["memberNotes"], [])

    def test_places_that_do_not_nest_are_noted(self):
        a = self.app()
        c = a.store.create({"name": "Place talk", "steps": [HELLO], "when": {"weatherIs": ["rainy"]}})
        r = a.store.create_rotation(dict(ROAD), members=[
            {"type": "conversation", "id": c["id"], "when": {"weatherIs": ["snowy"]}, "ownWhen": True}])
        p = a.publish(force=True)
        self.assertEqual([(n["rotation"], n["id"]) for n in p["memberNotes"]], [(r["id"], c["id"])])
        g = next(g for g in self.game_file()["conversations"] if g["name"] == "Place talk")
        self.assertEqual(g["when"], {"weatherIs": ["snowy"]})

    def test_areas_used_only_by_a_member(self):
        a = self.app()
        area = a.store.create_area({"id": "a_river", "name": "River", "shape": "circle", "center": [10, 20], "radius": 30})
        c = a.store.create({"name": "By the river", "steps": [HELLO]})
        r = a.store.create_rotation(dict(ROAD), members=[
            {"type": "conversation", "id": c["id"], "when": {"inAreas": [area["id"]]}}])
        self.assertEqual(convs.area_refs(r), [area["id"]])
        self.assertEqual([u["id"] for u in a.store.usage()["areas"][area["id"]]], [r["id"]])
        self.assertFalse(a.store.delete_area(area["id"])["deleted"])        # in use: asks first
        self.assertTrue(a.store.delete_area(area["id"], force=True)["deleted"])
        r = next(x for x in a.store.rotations() if x["id"] == r["id"])
        self.assertEqual(r["members"], [{"type": "conversation", "id": c["id"]}])
        self.assertTrue(r["enabled"])


class Scripts(Base):
    def test_banter_only_when_and_own_conditions(self):
        import banter
        st = banter.Studio(self.data, db=self.db)
        try:
            talk = banter.Conversation("Night talk").say("Kliff", "Hello there.").only_with("Oongka")
            road = (banter.Rotation("Road").every(5, 9)
                    .add(talk, only=banter.When().part_of_day("night"), own_conditions=True)
                    .add_line("Oongka", "Where to?", only=banter.When().weather_is("rain")))
            st.save(talk, road)
            r = st.rotation("Road")
            self.assertEqual(r["members"][0], {"type": "conversation", "id": talk.id, "when": {"dayPhaseIs": ["night"]},
                                               "ownWhen": True})
            self.assertEqual(r["members"][1]["when"], {"weatherIs": ["rainy"]})
            # running the script again with other conditions: the script says what they are
            st.save(talk, banter.Rotation("Road").every(5, 9).add(talk, only=banter.When().part_of_day("dusk")))
            r = st.rotation("Road")
            self.assertEqual(r["members"][0], {"type": "conversation", "id": talk.id, "when": {"dayPhaseIs": ["dusk"]}})
            self.assertEqual(len(r["members"]), 2)
            with self.assertRaises(TypeError):
                banter.Rotation("Bad").add(talk, only={"dayPhaseIs": ["night"]})
            # the body temperature (web tool 0.6.3), by the names the page shows
            st.save(talk, banter.Rotation("Road").on_temperature_change("on fire")
                    .add(talk, only=banter.When().temperature_is("Overheating", "on fire").temperature_is_not("normal")))
            r = st.rotation("Road")
            self.assertEqual((r["trigger"], r["members"][0]["when"]),
                             ({"kind": "temperature_change", "temperature": ["burning"]},
                              {"temperatureIs": ["overheating", "burning"], "temperatureIsNot": ["normal"]}))
        finally:
            st.db.close()
            st.catalog.close()


if __name__ == "__main__":
    unittest.main()
