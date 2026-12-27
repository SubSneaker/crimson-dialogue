"""Web tool 0.6.13: a calm note when a rotation member with a higher priority can always play: it plays first in
every round, and the others take their turns after it (plugin 0.7.11 goes by rounds; from 0.6.11 to 0.6.12 this was a
warning that the others "never get a turn", true for plugin 0.7.10). Only a note: the save goes ahead as before, and the
same line may be in several rows or rotations (the context is what matters). Worked out from what is written for each
member (convs.priority_warnings, studio.App.game_file). Temporary folders only."""
import os
import unittest

import fixture  # noqa: F401
import recordings as rm
from convs import conditions_that_can_stop, pack_member_priority, priority_warnings
from test_packs import Base, HELLO, ROAD, WHERE, wav

ROT = {"id": "r_barks", "name": "Kliff: Random barks", "when": {}}


def member(name, prio=0, when=None, **kw):
    """One member as written for the game (as_member_for_plugin), with the row it comes from."""
    return dict({"id": "c_m" + name, "name": name, "enabled": True, "priority": prio, "when": when or {},
                 "row": "custom:" + name}, **kw)


class TheRule(unittest.TestCase):
    def test_no_note_when_priorities_are_equal(self):
        self.assertEqual(priority_warnings(ROT, [member("a", 2), member("b", 2), member("c", 2)]), [])
        self.assertEqual(priority_warnings(ROT, [member("a"), member("b")]), [])
        self.assertEqual(priority_warnings(ROT, [member("a", 7)]), [])
        self.assertEqual(priority_warnings(ROT, []), [])

    def test_note_when_a_top_member_has_no_conditions(self):
        # the rotation that started this: two loose lines at priority 2, everything else at 0 with conditions
        ms = [member("Kliff: Long road.", 2), member("Kliff: Quite the rain today", 2)] + \
             [member(f"x{i}", 0, {"dayPhaseIs": ["night"]}) for i in range(22)]
        ws = priority_warnings(ROT, ms)
        self.assertEqual([w["name"] for w in ws], ["Kliff: Long road.", "Kliff: Quite the rain today"])
        w = ws[0]
        self.assertEqual((w["rotation"], w["rotationName"], w["row"], w["priority"], w["lower"], w["atTop"], w["plain"]),
                         ("r_barks", "Kliff: Random barks", "custom:Kliff: Long road.", 2, 22, 2, True))
        # another member shares its priority (here the other loose line): they play first together
        self.assertEqual(w["note"], "‘Kliff: Long road.’ has priority 2 and no conditions, so it plays first in every round, "
                                    "along with any other priority-2 member that can play; the others take their turns "
                                    "after them.")
        # alone at the top, one member below: the sentence the user asked for
        one = priority_warnings(ROT, [member("a", 5), member("b", 0, {"present": ["Oongka"]})])
        self.assertEqual(one[0]["note"], "‘a’ has priority 5 and no conditions, so it plays first in every round; the "
                                         "others take their turns after it.")
        # at the top below 0: the same calm sentence
        low = priority_warnings(ROT, [member("a"), member("b", -5, {"present": ["Oongka"]})])
        self.assertEqual(low[0]["note"], "‘a’ has priority 0 and no conditions, so it plays first in every round; the "
                                         "others take their turns after it.")
        # nothing in any of them says the others never play, or asks for a fix
        for x in ws + one + low:
            self.assertNotRegex(x["note"], r"never|Give it a condition|set its priority back")

    def test_only_the_top_counts(self):
        # a member without conditions below the top shuts nobody out; one with conditions at the top lets the rest play
        self.assertEqual(priority_warnings(ROT, [member("a", 3, {"weatherIs": ["rainy"]}), member("b", 1), member("c")]),
                         [])

    def test_no_note_when_it_has_conditions(self):
        for when in ({"dayPhaseIs": ["night"]}, {"present": ["Oongka"]}, {"flagsSet": ["met"]}, {"inRegions": ["hernand"]},
                     {"timeBetween": {"from": "20:00", "to": "04:00"}}, {"lastVisioneToEnd": True},
                     {"playingAs": ["Kliff"]}, {"combat": "calm"}, {"missionsDone": ["m1"]}):
            self.assertEqual(priority_warnings(ROT, [member("a", 2, when), member("b")]), [], when)
        # of two top members only the one without conditions is named
        ws = priority_warnings(ROT, [member("a", 2, {"weatherIs": ["rainy"]}), member("b", 2), member("c")])
        self.assertEqual([(w["name"], w["atTop"]) for w in ws], [("b", 2)])

    def test_the_rotations_own_conditions_do_not_count(self):
        kliff = dict(ROT, when={"playingAs": ["Kliff"], "combat": "calm", "flagsSet": ["met", "camp"]})
        # "playing as Kliff" on a member of a rotation that already says so can never stop it
        ws = priority_warnings(kliff, [member("a", 2, {"playingAs": ["Kliff"]}), member("b")])
        self.assertEqual(len(ws), 1)
        self.assertFalse(ws[0]["plain"])
        self.assertEqual(ws[0]["note"], "‘a’ has priority 2 and no conditions beyond the rotation’s own, so it plays first "
                                        "in every round; the others take their turns after it.")
        self.assertEqual(conditions_that_can_stop({"playingAs": ["Kliff", "Oongka"]}, kliff["when"]), [])
        self.assertEqual(conditions_that_can_stop({"combat": "calm"}, kliff["when"]), [])
        self.assertEqual(conditions_that_can_stop({"flagsSet": ["met"]}, kliff["when"]), [])
        self.assertEqual(conditions_that_can_stop({"flagsSet": ["met", "boat"]}, kliff["when"]), ["flagsSet"])
        self.assertEqual(conditions_that_can_stop({"combat": "fighting"}, kliff["when"]), ["combat"])
        # the rotation allows Kliff or Oongka, the member only Kliff: that can stop it
        both = dict(ROT, when={"playingAs": ["Kliff", "Oongka"]})
        self.assertEqual(priority_warnings(both, [member("a", 2, {"playingAs": ["Kliff"]}), member("b")]), [])
        # and a rotation without it: "playing as Kliff" is a condition like any other
        self.assertEqual(conditions_that_can_stop({"playingAs": ["Kliff"]}, {}), ["playingAs"])

    def test_switched_off_members_count_on_neither_side(self):
        self.assertEqual(priority_warnings(ROT, [member("a", 2), member("b", enabled=False)]), [])
        ws = priority_warnings(ROT, [member("a", 9, enabled=False), member("b", 1), member("c")])
        self.assertEqual([(w["name"], w["priority"], w["lower"]) for w in ws], [("b", 1, 1)])


class WrittenForTheGame(Base):
    def custom(self, a, pack, caption, speaker="Kliff"):
        return a.recordings.store.add(wav(), caption + ".wav", speaker=speaker, caption=caption, pack=pack)

    def warns(self, report, rid):
        return [w for w in report["priorityWarnings"] if w["rotation"] == rid]

    def test_two_loose_lines_at_priority_2(self):
        a = self.app()
        barks = a.library.create_pack("Barks")["id"]
        road = self.custom(a, barks, "Long road.")
        rain = self.custom(a, barks, "Quite the rain today")
        night = a.store.create({"name": "At night", "steps": [HELLO], "when": {"dayPhaseIs": ["night"]}})
        r = a.store.create_rotation(dict(ROAD, name="Kliff: Random barks"), members=[
            {"type": "line", "lineKey": road["lineKey"], "custom": True, "priority": 2},
            {"type": "line", "lineKey": rain["lineKey"], "custom": True, "priority": 2},
            {"type": "conversation", "id": night["id"], "ownWhen": True},
            dict(WHERE, type="line", when={"weatherIs": ["rainy"]})])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        ws = self.warns(p, r["id"])
        self.assertEqual([(w["name"], w["row"], w["priority"], w["lower"], w["conversation"]) for w in ws],
                         [("Kliff: Long road.", "custom:" + road["lineKey"], 2, 2, None),
                          ("Kliff: Quite the rain today", "custom:" + rain["lineKey"], 2, 2, None)])
        self.assertIn("so it plays first in every round, along with any other priority-2 member that can play", ws[0]["note"])
        # only a note: everything is written for the game as before
        got = {g["name"]: g["priority"] for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertEqual(got, {"Kliff: Long road.": 2, "Kliff: Quite the rain today": 2, "At night": 0, "Oongka: Where to?": 0})
        # one gets a condition: only the other is named
        members = [dict(m, when={"weatherIs": ["rainy"]}) if m.get("lineKey") == rain["lineKey"] else m for m in r["members"]]
        r = a.store.set_members(r["id"], members=members)
        self.assertEqual([w["name"] for w in self.warns(a.publish(force=True), r["id"])], ["Kliff: Long road."])
        # its priority back to 0 as well: the one left with priority 2 has a condition, so nothing to say
        members = [{k: v for k, v in m.items() if k != "priority"} if m.get("lineKey") == road["lineKey"] else m
                   for m in r["members"]]
        r = a.store.set_members(r["id"], members=members)
        self.assertEqual(self.warns(a.publish(force=True), r["id"]), [])

    def test_also_without_saving_for_the_game_and_on_page_load(self):
        a = self.app()
        barks = a.library.create_pack("Barks")["id"]
        road = self.custom(a, barks, "Long road.")
        r = a.store.create_rotation(dict(ROAD, name="Barks"), members=[
            {"type": "line", "lineKey": road["lineKey"], "custom": True, "priority": 2}, dict(HELLO, type="line")])
        d = a.route("GET", "/api/conversations", {}, None)      # nothing saved yet in this session
        self.assertEqual([w["name"] for w in self.warns(d, r["id"])], ["Kliff: Long road."])
        a.settings["autoSaveToGame"] = False
        p = a.publish()
        self.assertTrue(p["skipped"])
        self.assertEqual([w["name"] for w in self.warns(p, r["id"])], ["Kliff: Long road."])
        # the page reads them from the last save's report afterwards: kept fresh when the page loads
        a.store.set_members(r["id"], members=[{"type": "line", "lineKey": road["lineKey"], "custom": True},
                                              dict(HELLO, type="line")])
        d = a.route("GET", "/api/conversations", {}, None)
        self.assertEqual((self.warns(d, r["id"]), self.warns(d["lastPublish"], r["id"])), ([], []))

    def test_a_pack_members_priority_reaches_its_loose_lines(self):
        a = self.app()
        barks = a.library.create_pack("Barks")["id"]
        road = self.custom(a, barks, "Long road.")
        said = self.custom(a, barks, "Hm.")
        talk = a.store.create({"name": "Packed talk", "pack": barks, "steps": [rm.step_for(said, "eng")]})
        r = a.store.create_rotation(dict(ROAD, name="Mixed"), members=[
            {"type": "pack", "id": barks, "priority": 3}, dict(WHERE, type="line", when={"dayPhaseIs": ["night"]})])
        ws = self.warns(a.publish(force=True), r["id"])
        # the loose line takes the pack row's priority 3 and has no conditions; so does the pack's dialogue (web tool
        # 0.6.12: the pack row's priority counts for its dialogues too), and the line it says is not brought in again
        self.assertEqual([(w["name"], w["row"], w["priority"], w["lower"], w["conversation"], w["from"]) for w in ws],
                         [("Packed talk", "pack:" + barks, 3, 1, talk["id"], "row"),
                          ("Kliff: Long road.", "pack:" + barks, 3, 1, None, "row")])
        # the dialogue's sentence names the pack row as where its priority comes from, and that is what to change
        self.assertEqual(ws[0]["note"], "‘Packed talk’ has priority 3 (from its pack’s row in the rotation) and no "
                                        "conditions, so it plays first in every round, along with any other priority-3 "
                                        "member that can play; the others take their turns after them.")
        self.assertNotIn("pack’s row", ws[1]["note"])
        # a condition on the pack row reaches everything in it: nothing to say
        r = a.store.set_members(r["id"], members=[{"type": "pack", "id": barks, "priority": 3, "when": {"weatherIs": ["rainy"]}},
                                                  r["members"][1]])
        self.assertEqual(self.warns(a.publish(force=True), r["id"]), [])

    def test_a_weather_pack_at_priority_2(self):
        # what started 0.6.12: priority 2 on the "Kliff - weather" pack row, meant for its weather dialogues
        a = self.app()
        weather = a.library.create_pack("Kliff - weather")["id"]
        self.custom(a, weather, "Odd weather.")
        a.store.create({"name": "Rain talk", "pack": weather, "steps": [HELLO], "when": {"weatherIs": ["rainy"]}})
        cold = a.store.create({"name": "Cold talk", "pack": weather, "steps": [WHERE], "priority": 5,
                               "when": {"temperatureIs": ["cold", "freezing"]}})
        night = a.store.create({"name": "At night", "steps": [HELLO], "when": {"dayPhaseIs": ["night"]}})
        r = a.store.create_rotation(dict(ROAD, name="Kliff: Random barks"), members=[
            {"type": "conversation", "id": night["id"], "ownWhen": True},
            {"type": "pack", "id": weather, "priority": 2, "ownWhen": True}])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        got = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        # the weather dialogues win when their weather holds: the pack row's 2, or a higher one of their own
        self.assertEqual({n: g["priority"] for n, g in got.items()},
                         {"At night": 0, "Rain talk": 2, "Cold talk": 5, "Kliff: Odd weather.": 2})
        self.assertEqual(got["Rain talk"]["when"], {"weatherIs": ["rainy"]})
        # 5 is the top and "Cold talk" has conditions: nothing to say
        self.assertEqual(self.warns(p, r["id"]), [])
        # with "Cold talk" back at 0 the pack row's 2 is the top: the dialogues have conditions, so they are fine; the
        # loose line has none, so it is named
        a.store.update(cold["id"], dict(a.store.get(cold["id"]), priority=0))
        ws = self.warns(a.publish(force=True), r["id"])
        self.assertEqual([(w["name"], w["priority"], w["row"], w["from"]) for w in ws],
                         [("Kliff: Odd weather.", 2, "pack:" + weather, "row")])
        # without "each dialogue also keeps its own conditions" the weather dialogues can always play: named, and
        # the page says their own conditions do not count there yet
        a.store.set_members(r["id"], members=[{"type": "conversation", "id": night["id"], "ownWhen": True},
                                              {"type": "pack", "id": weather, "priority": 2}])
        ws = self.warns(a.publish(force=True), r["id"])
        self.assertEqual([(w["name"], w["from"], w["ownIgnored"]) for w in ws],
                         [("Rain talk", "row", True), ("Cold talk", "row", True), ("Kliff: Odd weather.", "row", False)])

    def test_the_higher_of_its_own_and_the_pack_rows(self):
        a = self.app()
        pk = a.library.create_pack("Mixed")["id"]
        high = a.store.create({"name": "High", "pack": pk, "steps": [HELLO], "priority": 7, "when": {"dayPhaseIs": ["night"]}})
        low = a.store.create({"name": "Low", "pack": pk, "steps": [WHERE], "priority": -4, "when": {"weatherIs": ["rainy"]}})
        plain = a.store.create({"name": "Plain", "pack": pk, "steps": [HELLO, WHERE], "when": {"present": ["Oongka"]}})
        mine = a.store.create({"name": "Own row", "pack": pk, "steps": [WHERE, HELLO], "priority": 1,
                               "when": {"combat": "calm"}})
        other = a.store.create({"name": "Other", "steps": [HELLO], "when": {"flagsSet": ["x"]}})
        rows = [{"type": "pack", "id": pk, "priority": 3, "ownWhen": True},
                {"type": "conversation", "id": mine["id"], "ownWhen": True},       # its own row: its own box only
                {"type": "conversation", "id": other["id"], "ownWhen": True}]
        r = a.store.create_rotation(dict(ROAD, name="Prio"), members=rows)

        def prios():
            a.publish(force=True)
            return {g["name"]: g["priority"] for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertEqual(prios(), {"High": 7, "Low": 3, "Plain": 3, "Own row": 1, "Other": 0})
        # no priority on the pack row: each its own box
        a.store.set_members(r["id"], members=[dict(rows[0], priority=0)] + rows[1:])
        self.assertEqual(prios(), {"High": 7, "Low": -4, "Plain": 0, "Own row": 1, "Other": 0})
        # a pack row below 0: a dialogue keeps a higher one of its own (0 when its box is empty)
        a.store.set_members(r["id"], members=[dict(rows[0], priority=-2)] + rows[1:])
        self.assertEqual(prios(), {"High": 7, "Low": -2, "Plain": 0, "Own row": 1, "Other": 0})
        # the studio keeps each dialogue's own box as it was
        self.assertEqual([a.store.get(c["id"]).get("priority", 0) for c in (high, low, plain)], [7, -4, 0])

    def test_pack_member_priority(self):
        self.assertEqual(pack_member_priority(0, 2), 2)
        self.assertEqual(pack_member_priority(5, 2), 5)
        self.assertEqual(pack_member_priority(-3, 2), 2)
        self.assertEqual(pack_member_priority(-3, None), -3)     # no row priority: its own
        self.assertEqual(pack_member_priority(-3, 0), -3)
        self.assertEqual(pack_member_priority(0, -5), 0)
        self.assertEqual(pack_member_priority(None, 4), 4)
        self.assertEqual(pack_member_priority(2, 5000), 1000)
        self.assertEqual(pack_member_priority("x", 3), 3)

    def test_a_dialogue_keeping_its_own_conditions(self):
        a = self.app()
        talk = a.store.create({"name": "Rain talk", "steps": [HELLO], "priority": 4, "when": {"weatherIs": ["rainy"]}})
        other = a.store.create({"name": "Other", "steps": [WHERE]})
        r = a.store.create_rotation(dict(ROAD, name="Talk"), members=[{"type": "conversation", "id": talk["id"]}, other["id"]])
        # its own conditions are not kept on its row, so here it can always play; the note says they don't count yet
        ws = self.warns(a.publish(force=True), r["id"])
        self.assertEqual([(w["name"], w["conversation"], w["row"], w["priority"], w["ownIgnored"]) for w in ws],
                         [("Rain talk", talk["id"], "conversation:" + talk["id"], 4, True)])
        # keeping them: it plays only in rain, so the other gets its turns the rest of the time
        a.store.set_members(r["id"], members=[{"type": "conversation", "id": talk["id"], "ownWhen": True},
                                              {"type": "conversation", "id": other["id"]}])
        self.assertEqual(self.warns(a.publish(force=True), r["id"]), [])
        # a dialogue without conditions of its own, kept or not: named, and nothing about its own conditions
        a.store.update(talk["id"], dict(a.store.get(talk["id"]), when={}))
        ws = self.warns(a.publish(force=True), r["id"])
        self.assertEqual([(w["name"], w["ownIgnored"], w["plain"]) for w in ws], [("Rain talk", False, True)])


class Page(unittest.TestCase):
    @staticmethod
    def read(name):
        with open(os.path.join(fixture.STUDIO, "web", name), encoding="utf-8") as f:
            return f.read()

    def test_where_it_is_shown(self):
        app, rot, css = self.read("app.js"), self.read("rotations.js"), self.read("style.css")
        # one source: the last save's report, or the check made when the page loaded
        self.assertIn("const prioNotes = () => S.lastPublish?.priorityWarnings || S.prioCheck || [];", app)
        self.assertIn("S.prioCheck = d.priorityWarnings || [];", app)
        # the rotation: a calm summary above the members (the page's "info" note, not the warning colour) with a button
        # per member, a line on the member's row
        self.assertIn('<div class="note info prio-first" v-if="prioFirst.length">{{ prioFirstText(prioFirst) }}', rot)
        self.assertIn("'Open its Priority box'", rot)
        self.assertIn('v-for="w in rowPrioFirst(x).slice(0, 3)"', rot)
        self.assertIn('<Icon name="info" /><span class="ellip" :title="w.note">{{ rowPrioFirstText(x, w) }}</span>', rot)
        self.assertIn("+ 'plays first in every round';", rot)
        self.assertIn("so they play first in every round${also}; the others take their turns after them.", rot)
        self.assertIn("document.querySelector('.member-when .mprio input')", rot)
        self.assertIn(".member .mfirst {", css)
        self.assertIn(".member .mfirst .ico { flex: none; width: 13px; height: 13px; color: var(--text-3); }", css)
        # the old warning is gone everywhere
        for gone in ("never get", "never gets", "shutOut", "mwarn", "prio-shut", "note shutout", "prioWarnings"):
            self.assertNotIn(gone, app + rot + css, gone)
        # the dialogue: under its Priority box, and the rotation's button opens that box
        self.assertIn('<div class="note info prio-first" v-for="w in prioFirstHere" :key="w.rotation">', app)
        self.assertIn("function openConvPriority(id) { S.activeConv = id; S.tab = 'conversations'; S.prioFocus = id; }", app)
        self.assertIn("document.querySelector('.field.prio input')", app)

    def test_a_pack_rows_priority_in_words(self):
        # web tool 0.6.12: a whole pack's priority counts for everything it brings in
        app, rot, css = self.read("app.js"), self.read("rotations.js"), self.read("style.css")
        self.assertIn("Applies to every line and dialogue this pack brings in; a dialogue with a higher priority of its "
                      "own keeps it.", rot)
        self.assertIn("' for everything it brings in'", rot)
        # a dialogue raised by its pack's row: the note's button opens the pack row's box, not the dialogue's
        self.assertIn("if (w.conversation && w.from !== 'row') { openConvPriority(w.conversation); return; }", rot)
        # the dialogue's Priority box says where it is raised, and the rotation's sentence counts it
        self.assertIn('Raised to {{ x.prio }} by the pack row in “{{ x.name }}”', app)
        self.assertIn("function packRowRaises(c, own) {", app)
        self.assertIn("prio: Math.max(c.priority || 0, row || -Infinity)", app)
        self.assertIn("'raised to ' + x.prio + ' by the pack row in “' + x.name + '”'", app)
        self.assertIn(".field.prio .raised {", css)
        # the dialogue's sentence: whether its own conditions count is read from the rotation's rows
        self.assertIn("const ownWhenKeptIn = (c) => rotationsOf(c).filter(r => (rotationById(r.id)?.members || []).some(m => m.ownWhen", app)
        self.assertIn("const keep = ownWhenKeptIn(c);", app)


if __name__ == "__main__":
    unittest.main()
