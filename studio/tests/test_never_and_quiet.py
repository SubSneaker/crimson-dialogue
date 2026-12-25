"""CONTRACT.md 6v: (1) the warning on a member's row when the rotation's conditions and its own can never both be true
(convs.when_clash, "neverWarnings" in the save report); (2) the switch "says nothing else from this rotation"
(convs.quiet_others, "quietNotes"). Temporary folders only."""
import unittest

import fixture  # noqa: F401
from convs import clean_member, member_when, never_why, quiet_others, when_clash
from test_packs import Base, HELLO, ROAD, WHERE

DAM = {"speaker": "Damian", "lineKey": "d1", "voice": "v"}
KLI = {"speaker": "Kliff", "lineKey": "k1", "voice": "v"}
YOU = {"speaker": "controlled", "lineKey": "y1", "voice": "v"}


class Clash(unittest.TestCase):
    def test_what_can_never_be_true_together(self):
        for a, b, want in (
                ({"missionsActive": [1, 2]}, {"missionsDone": [2, 3]}, ({"missionsActive": [2]}, {"missionsDone": [2]})),
                ({"questsDone": [7]}, {"questsActive": [7]}, ({"questsDone": [7]}, {"questsActive": [7]})),
                ({"questsDone": [7]}, {"questsNotDone": [7]}, ({"questsDone": [7]}, {"questsNotDone": [7]})),
                ({"present": ["Kliff"]}, {"absent": ["Kliff"]}, ({"present": ["Kliff"]}, {"absent": ["Kliff"]})),
                ({"playingAs": ["Kliff"]}, {"playingAs": ["Oongka"]}, ({"playingAs": ["Kliff"]}, {"playingAs": ["Oongka"]})),
                ({"combat": "fighting"}, {"combat": "calm"}, ({"combat": "fighting"}, {"combat": "calm"})),
                ({"inRegions": [1]}, {"notInRegions": [1, 2]}, ({"inRegions": [1]}, {"notInRegions": [1]}))):
            self.assertEqual(when_clash(a, b), want)
            self.assertEqual(when_clash(b, a), (want[1], want[0]))
        night, noon = {"from": "20:00", "to": "05:00"}, {"from": "11:00", "to": "13:00"}
        self.assertIsNotNone(when_clash({"timeBetween": night}, {"timeBetween": noon}))
        self.assertIsNotNone(when_clash({"vars": [{"var": "n", "is": "<", "value": 2}]}, {"vars": [{"var": "n", "is": ">", "value": 4}]}))
        self.assertIsNotNone(when_clash({"played": [{"played": "c_a", "is": "=", "value": 0}]}, {"played": [{"played": "c_a", "is": ">=", "value": 1}]}))

    def test_what_can_hold_together_is_never_named(self):
        for a, b in (
                ({"questsNotDone": [7]}, {"questsActive": [7]}),              # not finished yet: also while it is in progress
                ({"questsDone": [7]}, {"questsActive": [8]}),
                ({"inRegions": [1, 2]}, {"notInRegions": [1]}),               # still plays in 2
                ({"inRegions": [1]}, {"inRegions": [2]}),                     # places lie inside and across one another
                ({"weatherIs": ["rainy"]}, {"weatherIs": ["fog"]}),           # both at once
                ({"weatherIs": ["rainy", "fog"]}, {"weatherIsNot": ["fog"]}),
                ({"duringScenes": ["a"]}, {"duringScenes": ["b"]}),           # several scenes run at once
                ({"combat": "any"}, {"combat": "calm"}), ({}, {"combat": "calm"}), (None, None),
                ({"playingAs": ["Kliff", "Oongka"]}, {"playingAs": ["Oongka"]}),
                ({"timeBetween": {"from": "20:00", "to": "05:00"}}, {"timeBetween": {"from": "04:00", "to": "06:00"}})):
            self.assertIsNone(when_clash(a, b), (a, b))
            self.assertIsNone(when_clash(b, a), (b, a))

    def test_drawn_areas(self):
        areas = {"a_1": {"shape": "circle", "center": [0, 0], "radius": 10}, "a_2": {"shape": "circle", "center": [15, 0], "radius": 10},
                 "a_3": {"shape": "polygon", "points": [[100, 100], [120, 100], [110, 130]]},
                 "a_low": {"shape": "circle", "center": [0, 0], "radius": 10, "minY": 0, "maxY": 5},
                 "a_high": {"shape": "circle", "center": [0, 0], "radius": 10, "minY": 50, "maxY": 60}}
        clash = lambda x, y: when_clash({"inAreas": x}, {"inAreas": y}, areas)
        self.assertIsNone(clash(["a_1"], ["a_2"]))
        self.assertIsNone(clash(["a_1", "a_3"], ["a_2"]))
        self.assertIsNotNone(clash(["a_1", "a_2"], ["a_3"]))
        self.assertIsNotNone(clash(["a_low"], ["a_high"]))
        self.assertIsNone(clash(["a_1"], ["a_high"]))
        self.assertIsNone(clash(["a_1"], ["a_gone"]))                         # not known: nothing certain

    def test_one_of_these_and_none_of_these(self):
        # "in 1 or 2" with "not in 1" still plays in 2: before, such a dialogue was left out of the game
        when, notes, never = member_when({"inRegions": [1, 2]}, {"notInRegions": [1]})
        self.assertIsNone(never)
        self.assertEqual(when, {"inRegions": [1, 2], "notInRegions": [1]})
        self.assertIsNotNone(member_when({"inRegions": [1]}, {"notInRegions": [1]})[2])
        self.assertEqual(never_why({"inRegions": [1, 2]}, {"notInRegions": [1]}), "")
        self.assertIn("would have to be in both", never_why({"all": [{"inRegions": [1]}, {"inRegions": [2]}]}, {"notInRegions": [1]}))
        self.assertIn("would have to be in both", never_why({"missionsActive": [5]}, {"missionsDone": [5]}))


def member(i, steps, when=None, **kw):
    return dict({"id": f"c_{i}", "name": i, "enabled": True, "steps": steps, "when": when or {}, "priority": 0,
                 "repeat": {"mode": "always", "times": 1, "cooldownMinutes": 0}}, **kw)


class Quiet(unittest.TestCase):
    def test_only_the_same_person_and_only_while_it_can_play(self):
        ms = [member("mine", [dict(DAM)], {"missionsActive": [5]}, quiet=True), member("hers", [dict(DAM)]),
              member("his", [dict(KLI)]), member("talk", [dict(KLI), dict(DAM)], {"combat": "fighting"})]
        notes = quiet_others(ms)
        cond = {"not": {"missionsActive": [5], "present": ["Damian"]}}
        self.assertNotIn("quiet", ms[0])
        self.assertEqual(ms[0]["steps"], [DAM])
        self.assertEqual(ms[1]["steps"], [dict(DAM, **{"if": cond})])
        self.assertEqual(ms[1]["when"], {"present": ["Damian"]})      # a line with "if" no longer says who must be there
        self.assertEqual(ms[2]["steps"], [KLI])
        self.assertEqual(ms[3]["steps"], [{"type": "branch", "branches": [{"if": cond, "label": "", "steps": [KLI, DAM]}], "ifNone": "stop"}])
        self.assertEqual(ms[3]["when"], {"combat": "fighting", "present": ["Kliff", "Damian"]})
        self.assertEqual([(n["others"], n["always"]) for n in notes], [(["hers", "talk"], False)])

    def test_how_often_variables_and_plays_are_part_of_it(self):
        ms = [member("mine", [dict(DAM)], {"vars": [{"var": "x", "is": "=", "value": 1}], "played": [{"played": "this", "is": "<", "value": 9}]},
                     quiet=True, repeat={"mode": "limited", "times": 3}), member("hers", [dict(DAM)])]
        quiet_others(ms)
        self.assertEqual(ms[1]["steps"][0]["if"], {"not": {"all": [
            {"present": ["Damian"]}, {"var": "x", "is": "=", "value": 1}, {"played": "c_mine", "is": "<", "value": 9},
            {"played": "c_mine", "is": "<", "value": 3}]}})

    def test_whoever_you_control(self):
        ms = [member("mine", [dict(DAM)], {"missionsActive": [5]}, quiet=True), member("you", [dict(YOU)])]
        quiet_others(ms)
        self.assertEqual(ms[1]["steps"][0]["if"], {"not": {"missionsActive": [5], "present": ["Damian"], "playingAs": ["Damian"]}})
        # it only plays while you are Kliff, so it never meets what you say as Damiane
        ms = [member("mine", [dict(DAM)], {"playingAs": ["Kliff"]}, quiet=True), member("you", [dict(YOU)])]
        self.assertEqual(quiet_others(ms)[0]["others"], [])
        self.assertEqual(ms[1]["steps"], [YOU])
        # nothing can ever stop it: the other is switched off
        ms = [member("mine", [dict(YOU)], quiet=True), member("you", [dict(YOU)])]
        self.assertTrue(quiet_others(ms)[0]["always"])
        self.assertFalse(ms[1]["enabled"])

    def test_two_marked_ones_take_turns(self):
        ms = [member("a", [dict(DAM)], {"missionsActive": [5]}, quiet=True), member("b", [dict(DAM)], {"missionsActive": [6]}, quiet=True),
              member("c", [dict(DAM)])]
        notes = quiet_others(ms)
        self.assertEqual((ms[0]["steps"], ms[1]["steps"]), ([DAM], [DAM]))
        self.assertEqual(ms[2]["steps"][0]["if"], {"not": {"any": [{"missionsActive": [5], "present": ["Damian"]},
                                                                  {"missionsActive": [6], "present": ["Damian"]}]}})
        self.assertEqual([n["others"] for n in notes], [["c"], ["c"]])

    def test_switched_off_does_nothing_and_no_conditions_is_said(self):
        ms = [member("a", [dict(DAM)], quiet=True, enabled=False), member("c", [dict(DAM)])]
        self.assertEqual(quiet_others(ms), [])
        self.assertEqual(ms[1]["steps"], [DAM])
        ms = [member("a", [dict(DAM)], {"combat": "fighting"}, quiet=True), member("c", [dict(DAM)])]
        self.assertTrue(quiet_others(ms, {"combat": "fighting"})[0]["always"])

    def test_branches_as_deep_as_the_plugin_reads(self):
        deep = [dict(DAM)]
        for _ in range(8):
            deep = [{"type": "branch", "branches": [{"if": {"combat": "calm"}, "label": "", "steps": deep}], "ifNone": "stop"}]
        ms = [member("a", [dict(DAM)], {"missionsActive": [5]}, quiet=True), member("deep", deep)]
        n = quiet_others(ms)[0]
        self.assertEqual((n["others"], n["tooDeep"]), ([], ["deep"]))
        self.assertIs(ms[1]["steps"], deep)

    def test_the_row(self):
        self.assertTrue(clean_member({"type": "conversation", "id": "c_1", "quietOthers": True})["quietOthers"])
        self.assertNotIn("quietOthers", clean_member({"type": "conversation", "id": "c_1", "quietOthers": False}))
        self.assertNotIn("quietOthers", clean_member({"type": "pack", "id": "p", "quietOthers": True}))


class Duplicate(Base):
    """A copy of a dialogue also takes over the original's rows in rotations."""

    def test_a_copy_gets_the_same_row_right_after_the_original(self):
        s = self.app().store
        rot = lambda rid: next(r for r in s.rotations() if r["id"] == rid)
        a = s.create({"name": "Out of my way", "steps": [HELLO], "when": {"missionsActive": [5]}, "chancePercent": 60,
                      "repeat": {"mode": "limited", "times": 5, "cooldownMinutes": 1}})
        b = s.create({"name": "Other", "steps": [HELLO]})
        row = {"type": "conversation", "id": a["id"], "ownWhen": True, "quietOthers": True, "when": {"combat": "fighting"}}
        r1 = s.create_rotation({"name": "Shouts", "members": [row, {"type": "conversation", "id": b["id"]}]})
        r2 = s.create_rotation({"name": "Without it", "members": [{"type": "conversation", "id": b["id"]}]})
        before = next(m for m in rot(r1["id"])["members"] if m["id"] == a["id"])
        c = s.duplicate(a["id"])
        self.assertEqual(c["name"], "Out of my way (copy)")
        for k in ("steps", "trigger", "when", "chancePercent", "repeat", "pack", "priority"):
            self.assertEqual(c.get(k), a.get(k), k)
        ms = rot(r1["id"])["members"]
        self.assertEqual([m["id"] for m in ms], [a["id"], c["id"], b["id"]])
        self.assertEqual(ms[1], dict(before, id=c["id"]))
        self.assertEqual(ms[0], before)
        self.assertEqual(len(rot(r2["id"])["members"]), 1)
        # a copy of the copy: a free name, its row after the copy's
        d = s.duplicate(c["id"])
        self.assertEqual(d["name"], "Out of my way (copy 2)")
        self.assertEqual([m["id"] for m in rot(r1["id"])["members"]], [a["id"], c["id"], d["id"], b["id"]])
        # several at once do the same
        self.assertEqual(s.bulk([a["id"], b["id"]], "duplicate"), 2)
        names = {x["id"]: x["name"] for x in s.all()}
        self.assertEqual([names[m["id"]] for m in rot(r1["id"])["members"]],
                         ["Out of my way", "Out of my way (copy 3)", "Out of my way (copy)", "Out of my way (copy 2)", "Other", "Other (copy)"])
        self.assertEqual([names[m["id"]] for m in rot(r2["id"])["members"]], ["Other", "Other (copy)"])


class OneStudio(Base):
    def test_a_second_studio_on_the_same_address_is_refused_and_a_restart_is_not(self):
        import threading
        import urllib.request
        from studio import make_server
        a = self.app()
        for lan in (False, True):
            srv = make_server(a, 0, lan=lan)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/conversations/version", timeout=10) as r:
                    self.assertEqual(r.status, 200)
                for other in (False, True):
                    with self.assertRaises(OSError):
                        make_server(a, port, lan=other).server_close()
            finally:
                srv.shutdown()
                srv.server_close()
            make_server(a, port, lan=lan).server_close()          # stopped and started again: the address is free


class InTheSaveReport(Base):
    def rot(self, a, members, **kw):
        return a.store.create_rotation(dict(ROAD, **kw), members=members)

    def never(self, a, r):
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        self.assertEqual(a.row_notes()["neverWarnings"], p["neverWarnings"])
        return [(w["name"], w["row"], [(s["who"], s["when"]) for s in w["sides"]]) for w in p["neverWarnings"] if w["rotation"] == r["id"]]

    def test_the_rotation_against_the_row_and_the_dialogue(self):
        a = self.app()
        c = a.store.create({"name": "After", "steps": [HELLO], "when": {"questsDone": [1000597]}})
        row = "conversation:" + c["id"]
        r = self.rot(a, [{"type": "conversation", "id": c["id"], "ownWhen": True}], when={"questsActive": [1000597]})
        self.assertEqual(self.never(a, r), [("After", row, [("rotation", {"questsActive": [1000597]}), ("dialogue", {"questsDone": [1000597]})])])
        # its own conditions do not count: nothing wrong
        r = a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"]}])
        self.assertEqual(self.never(a, r), [])
        # the row's own
        r = a.store.set_members(r["id"], members=[{"type": "conversation", "id": c["id"], "when": {"questsDone": [1000597]}},
                                                  dict(WHERE, type="line", when={"questsNotDone": [1000597]}),
                                                  dict(HELLO, type="line", when={"questsDone": [1000597]})])
        self.assertEqual([(n, s) for n, _, s in self.never(a, r)],
                         [("After", [("rotation", {"questsActive": [1000597]}), ("row", {"questsDone": [1000597]})]),
                          ("Kliff: Hello there.", [("rotation", {"questsActive": [1000597]}), ("row", {"questsDone": [1000597]})])])

    def test_the_row_against_the_dialogue_and_a_fight_start(self):
        a = self.app()
        c = a.store.create({"name": "Both", "steps": [HELLO], "when": {"questsDone": [1000597]}})
        calm = a.store.create({"name": "Calm", "steps": [HELLO], "when": {"combat": "calm"}})
        r = self.rot(a, [{"type": "conversation", "id": c["id"], "ownWhen": True, "when": {"questsNotDone": [1000597]}},
                         {"type": "conversation", "id": calm["id"], "ownWhen": True}],
                     when={}, trigger={"kind": "in_combat", "minSeconds": 10, "maxSeconds": 20})
        self.assertEqual([(n, s) for n, _, s in self.never(a, r)],
                         [("Both", [("row", {"questsNotDone": [1000597]}), ("dialogue", {"questsDone": [1000597]})]),
                          ("Calm", [("start", {"combat": "fighting"}), ("dialogue", {"combat": "calm"})])])
        # the page gets them when it loads too
        self.assertEqual(len(a.route("GET", "/api/conversations", {}, None)["neverWarnings"]), 2)

    def test_the_switch_is_written_for_the_game(self):
        a = self.app()
        c = a.store.create({"name": "Mine", "steps": [HELLO], "when": {"questsActive": [1000597]}})
        r = self.rot(a, [{"type": "conversation", "id": c["id"], "ownWhen": True, "quietOthers": True}, dict(HELLO, type="line"),
                         dict(WHERE, type="line")])
        a.branching_ok = lambda: True
        p = a.publish(force=True)
        got = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertNotIn("if", got["Mine"]["steps"][0])
        self.assertEqual(got["Kliff: Hello there."]["steps"][0]["if"], {"not": {"questsActive": [1000597], "present": ["Kliff"]}})
        self.assertNotIn("if", got["Oongka: Where to?"]["steps"][0])
        self.assertFalse(any("quiet" in g for g in got.values()))
        self.assertEqual([(n["row"], n["others"], n["always"]) for n in p["quietNotes"]], [("conversation:" + c["id"], ["Kliff: Hello there."], False)])
        # a plugin that cannot read it: written as before
        a.branching_ok = lambda: False
        self.assertEqual(a.publish(force=True)["quietNotes"], [])
        got = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertNotIn("if", got["Kliff: Hello there."]["steps"][0])


if __name__ == "__main__":
    unittest.main()
