"""Web tool 0.6.10 for plugin 0.7.10 (CONTRACT.md 6a, 6g):
- the condition "The Visione memory just watched is" (lastVisioneIs, with the tick lastVisioneToEnd shown in the same
  row), offered only when the plugin lists its words; checked, joined for rotation members and written for the game;
- a rotation member's priority: a dialogue's own Priority box, a single line's (and a pack's custom lines') on its row
  in the rotation; written as "priority" on each member conversation;
- the page: one more entry in "+ Add a condition…", the Priority box counting in a rotation, scripts.
Temporary folders only."""
import inspect
import os
import unittest

import fixture  # noqa: F401
import convs
from convs import ValidationError, member_when
from catfixture import build_catalog
from test_packs import Base, HELLO, ROAD, WHERE, wav

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
SINK, COW, GONE = "cd_seq_memory_sinkhole_0001", "cd_seq_memory_whycowdead_0001_dlc", "cd_seq_memory_hiddenspace_0001"


def ok(**kw):
    return convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)


def errors(**kw):
    try:
        convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected the checks to refuse it")


class TheCondition(unittest.TestCase):
    def test_described_once_in_triggers_json(self):
        c = {x["name"]: x for x in SPEC["conditions"]}
        lv, end = c["lastVisioneIs"], c["lastVisioneToEnd"]
        self.assertEqual((lv["label"], lv["type"], lv["catalog"], lv["group"], lv["needs"]),
                         ("The Visione memory just watched is", "keys", "memory", "story", "when:lastVisioneIs"))
        self.assertIn("until the next memory is watched or a save is loaded", lv["help"])
        self.assertIn("not only right after", lv["help"])
        self.assertEqual((end["type"], end["default"], end["needs"], end["partOf"]),
                         ("bool", False, "when:lastVisioneToEnd", "lastVisioneIs"))
        self.assertIn("watched to the end", end["label"])
        # shown inside another's row: it, and the parts of quests (picked in the quest fields: test_quest_parts.py); the
        # only ones that wait for a supports word
        self.assertEqual([x["name"] for x in SPEC["conditions"] if x.get("partOf")],
                         ["missionsDone", "missionsNotDone", "missionsActive", "lastVisioneToEnd", "bountyMaxDistance"])
        self.assertEqual([x["name"] for x in SPEC["conditions"] if x.get("needs")], ["lastVisioneIs", "lastVisioneToEnd", "duringScenes", "bountyCarry"])
        self.assertTrue(lv["group"] in {g["name"] for g in SPEC["conditionGroups"]})   # no new group: one more entry

    def test_checked(self):
        w = ok(when={"lastVisioneIs": [SINK, " " + SINK, COW], "lastVisioneToEnd": True})["when"]
        self.assertEqual(w, {"lastVisioneIs": [SINK, COW], "lastVisioneToEnd": True})
        self.assertEqual(ok(when={"lastVisioneIs": [], "lastVisioneToEnd": False})["when"], {})     # unused: left out
        self.assertEqual(ok(when={"lastVisioneToEnd": True})["when"], {"lastVisioneToEnd": True})  # any memory, to the end
        self.assertEqual(ok(when={"lastVisioneIs": SINK})["when"], {"lastVisioneIs": [SINK]})
        for bad in ([12], ["Sinkhole"], ["cd_seq_Memory"], {"x": 1}):
            self.assertIn("when.lastVisioneIs", errors(when={"lastVisioneIs": bad}))
        # in a rotation's own conditions and in a member's own
        r = convs.clean_rotation(dict(ROAD, id="r_mem", trigger={"kind": "visione_memory"},
                                      when={"lastVisioneToEnd": True},
                                      members=[{"type": "conversation", "id": "c_x", "when": {"lastVisioneIs": [SINK]}},
                                               dict(HELLO, type="line", when={"lastVisioneIs": [COW], "lastVisioneToEnd": True})]),
                                 SPEC)
        self.assertEqual(r["when"], {"lastVisioneToEnd": True})
        self.assertEqual([m.get("when") for m in r["members"]],
                         [{"lastVisioneIs": [SINK]}, {"lastVisioneIs": [COW], "lastVisioneToEnd": True}])
        with self.assertRaises(ValidationError) as cm:
            convs.clean_rotation(dict(ROAD, id="r_mem", members=[{"type": "conversation", "id": "c_x",
                                                                    "when": {"lastVisioneIs": ["nope"]}}]), SPEC)
        self.assertIn("Visione memory", " ".join(cm.exception.errors.values()))

    def test_for_the_plugin(self):
        c = ok(when={"lastVisioneIs": [SINK], "lastVisioneToEnd": True}, trigger={"kind": "manual"})
        self.assertEqual(convs.for_plugin(c)["when"], {"lastVisioneIs": [SINK], "lastVisioneToEnd": True})


class Joining(unittest.TestCase):
    """convs.member_when: a member's own conditions joined with the dialogue's own ("its own conditions count too")."""

    def test_only_one_memory_is_the_last_one(self):
        w, notes, never = member_when({"lastVisioneIs": [SINK, COW]}, {"lastVisioneIs": [COW, GONE]})
        self.assertEqual((w, notes, never), ({"lastVisioneIs": [COW]}, [], None))
        _, _, never = member_when({"lastVisioneIs": [SINK]}, {"lastVisioneIs": [COW]},
                                  labels={"lastVisioneIs": "The Visione memory just watched is"})
        self.assertIn("The Visione memory just watched is", never)
        self.assertIn("nothing in common", never)
        self.assertEqual(member_when({"lastVisioneIs": [SINK]}, {"present": ["Oongka"]})[0],
                         {"present": ["Oongka"], "lastVisioneIs": [SINK]})

    def test_watched_to_the_end_when_either_says_so(self):
        self.assertEqual(member_when({"lastVisioneToEnd": True}, {"lastVisioneIs": [SINK]})[0],
                         {"lastVisioneIs": [SINK], "lastVisioneToEnd": True})
        self.assertEqual(member_when({"lastVisioneIs": [SINK]}, {"lastVisioneToEnd": True})[0],
                         {"lastVisioneToEnd": True, "lastVisioneIs": [SINK]})
        # before 0.6.10 the member's own value won: its "no" undid the dialogue's "to the end"
        self.assertEqual(member_when({"lastVisioneToEnd": False}, {"lastVisioneToEnd": True})[0], {"lastVisioneToEnd": True})
        self.assertEqual(member_when({"lastVisioneToEnd": True}, {"lastVisioneToEnd": False})[0], {"lastVisioneToEnd": True})
        self.assertEqual(member_when({"lastVisioneToEnd": False}, {"lastVisioneToEnd": False})[0], {})


class Priority(unittest.TestCase):
    BASE = {"id": "c_a", "name": "a", "enabled": True, "notes": "", "pack": "main", "steps": [], "trigger": {"kind": "manual"},
            "when": {}, "chancePercent": 30, "repeat": {"mode": "once", "times": 1, "cooldownMinutes": 5}, "priority": 4,
            "setFlags": [], "clearFlags": []}

    def test_written_on_each_member(self):
        self.assertIn("priority", inspect.signature(convs.as_member_for_plugin).parameters)   # the plugin's link check uses it
        m = convs.as_member_for_plugin(dict(self.BASE), "r_x", "c_a")
        # its own Priority box; from web tool 0.8.0 (CONTRACT.md 6l) its own chance and "how often" too
        self.assertEqual((m["priority"], m["chancePercent"], m["repeat"]), (4, 30, {"mode": "once", "times": 1, "cooldownMinutes": 5}))
        self.assertEqual(convs.as_member_for_plugin(dict(self.BASE), "r_x", "c_a", priority=7)["priority"], 7)
        self.assertEqual(convs.as_member_for_plugin(dict(self.BASE), "r_x", "c_a", priority=-3)["priority"], -3)
        self.assertEqual(convs.as_member_for_plugin(dict(self.BASE), "r_x", "c_a", priority=5000)["priority"], 1000)
        self.assertEqual(convs.as_member_for_plugin(dict(self.BASE), "r_x", "c_a", priority="x")["priority"], 0)
        no_box = {k: v for k, v in self.BASE.items() if k != "priority"}
        self.assertEqual(convs.as_member_for_plugin(no_box, "r_x", "c_a")["priority"], 0)
        self.assertEqual(list(m)[:11], ["id", "name", "enabled", "notes", "pack", "steps", "trigger", "when", "chancePercent",
                                        "repeat", "priority"])

    def test_on_a_line_or_pack_row(self):
        clean = lambda m: convs.clean_member(m, None, SPEC)
        self.assertEqual(clean(dict(HELLO, type="line", priority=10)), dict(HELLO, type="line", priority=10))
        self.assertEqual(clean({"type": "line", "lineKey": "u1", "custom": True, "priority": "-5"}),
                         {"type": "line", "lineKey": "u1", "custom": True, "priority": -5})
        self.assertEqual(clean({"type": "pack", "id": "road", "priority": 3}), {"type": "pack", "id": "road", "priority": 3})
        self.assertEqual(clean(dict(HELLO, type="line", priority=0)), dict(HELLO, type="line"))
        # a dialogue's priority is its own Priority box: none on its row
        self.assertEqual(clean({"type": "conversation", "id": "c_x", "priority": 9}), {"type": "conversation", "id": "c_x"})
        for bad in (2.5, 1001, "high", True):
            with self.assertRaises(ValueError) as cm:
                clean(dict(HELLO, type="line", priority=bad))
            self.assertIn("Priority", str(cm.exception))

    def test_a_pack_hands_it_to_everything_it_brings_in(self):
        # web tool 0.6.12 (before: to its custom lines only): the pack row's priority reaches its dialogues too
        conv = {"c_p": {"id": "c_p", "steps": [{"lineKey": "u1", "soundFormat": 1}]}}
        plays, _ = convs.expand_rotations([{"id": "r_t", "members": [{"type": "pack", "id": "p", "priority": 6}]}], conv,
                                          {"p": {"conversations": ["c_p"], "lines": ["u1", "u2"]}})
        self.assertEqual([(x["kind"], x["member"].get("priority")) for x in plays], [("conversation", 6), ("line", 6)])


class WrittenForTheGame(Base):
    def test_priorities_and_the_condition_in_the_game_file(self):
        a = self.app()
        road = a.library.create_pack("Road")
        line = a.recordings.store.add(wav(), "r.wav", speaker="Damian", caption="That place again.", pack=road["id"])
        general = a.store.create({"name": "General", "steps": [WHERE]})
        sink = a.store.create({"name": "After the sinkhole", "steps": [HELLO], "priority": 10,
                               "when": {"lastVisioneIs": [SINK, COW], "lastVisioneToEnd": True}})
        never = a.store.create({"name": "Never", "steps": [HELLO, WHERE], "when": {"lastVisioneIs": [GONE]}})
        packed = a.store.create({"name": "Packed", "pack": road["id"], "steps": [WHERE], "priority": -2})
        r = a.store.create_rotation(dict(ROAD, trigger={"kind": "visione_memory"}), members=[
            general["id"],
            {"type": "conversation", "id": sink["id"], "when": {"lastVisioneIs": [SINK]}, "ownWhen": True},
            {"type": "conversation", "id": never["id"], "when": {"lastVisioneIs": [SINK]}, "ownWhen": True},
            dict(HELLO, type="line", priority=4, when={"lastVisioneIs": [COW]}),
            {"type": "pack", "id": road["id"], "priority": 2}])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        got = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertEqual({n: g["priority"] for n, g in got.items()},
                         {"General": 0, "After the sinkhole": 10, "Kliff: Hello there.": 4, "Packed": 2,
                          "Damiane: That place again.": 2})     # "Packed" (-2 of its own): raised by the pack row (0.6.12)
        # its own "the sinkhole or the cow, to the end" and the row's "the sinkhole": the sinkhole, to the end
        self.assertEqual(got["After the sinkhole"]["when"], {"lastVisioneIs": [SINK], "lastVisioneToEnd": True})
        self.assertEqual(got["Kliff: Hello there."]["when"], {"lastVisioneIs": [COW]})
        # nothing in common: never plays, and is named
        self.assertNotIn("Never", got)
        self.assertTrue(any(x["id"] == never["id"] and "never" in x["why"] for x in p["leftOut"]), p["leftOut"])
        # the studio keeps the dialogue's own conditions and priority as they were
        self.assertEqual((a.store.get(sink["id"])["priority"], a.store.get(sink["id"])["when"]["lastVisioneIs"]), (10, [SINK, COW]))
        # changing a line's priority on its row in the rotation
        members = [dict(m, priority=8) if m.get("lineKey") == HELLO["lineKey"] else m for m in r["members"]]
        r = a.store.set_members(r["id"], members=members)
        self.assertEqual(next(m for m in r["members"] if m.get("lineKey") == HELLO["lineKey"])["priority"], 8)
        with self.assertRaises(ValidationError):
            a.store.set_members(r["id"], members=[dict(m, priority="lots") if m["type"] == "pack" else m for m in r["members"]])
        a.publish(force=True)
        got = {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]}
        self.assertEqual(got["Kliff: Hello there."]["priority"], 8)

    def test_scripts(self):
        import banter
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        st = banter.Studio(self.data, db=self.db)
        try:
            talk = (banter.Dialogue("After a memory").say("Kliff", "Hello there.").priority(10)
                    .after_visione("Sinkhole", to_the_end=True))
            any_end = banter.Dialogue("Any memory to the end").say("Kliff", "Hello there.").after_visione(to_the_end=True)
            road = (banter.Rotation("Memories").on_visione_memory()
                    .add(talk)
                    .add_line("Oongka", "Where to?", priority=3, only=banter.When().after_visione(COW)))
            st.save(talk, any_end, road)
            self.assertEqual(st.get("After a memory")["when"], {"lastVisioneIs": [SINK], "lastVisioneToEnd": True})
            self.assertEqual(st.get("After a memory")["priority"], 10)
            self.assertEqual(st.get("Any memory to the end")["when"], {"lastVisioneToEnd": True})
            r = st.rotation("Memories")
            self.assertEqual(r["members"][0], {"type": "conversation", "id": talk.id})
            self.assertEqual((r["members"][1]["priority"], r["members"][1]["when"]), (3, {"lastVisioneIs": [COW]}))
            # running it again with another priority: the script says what it is
            st.save(banter.Rotation("Memories").on_visione_memory().add_line("Oongka", "Where to?", priority=5))
            self.assertEqual(st.rotation("Memories")["members"][1]["priority"], 5)
        finally:
            st.db.close()
            st.catalog.close()


class Page(unittest.TestCase):
    @staticmethod
    def read(name):
        with open(os.path.join(fixture.STUDIO, "web", name), encoding="utf-8") as f:
            return f.read()

    def test_one_more_entry_in_add_a_condition(self):
        app, rot = self.read("app.js"), self.read("rotations.js")
        # offered only when the plugin last seen lists the word; the tick is shown inside its row, never on its own
        self.assertIn("const condOffered = (cd) => !cd.needs || (gameKnown() || []).includes(cd.needs);", app)
        self.assertIn("const condTop = (list) => list.filter(c => !c.partOf);", app)
        self.assertIn("cd.type === 'bool' ? (cd.default ?? false)", app)          # an unused tick is "no", not []
        for page in (app, rot):
            self.assertIn("<template v-for=\"pd in condParts(c)\" :key=\"pd.name\">", page)
            self.assertIn("condNotListed(c)", page)
        self.assertIn("!extraRows.value.includes(c) && condOffered(c)", app)          # a dialogue's "Only if…"
        self.assertIn("!condRows.value.includes(c) && condOffered(c)", rot)           # a rotation's
        self.assertIn("!meRows.value.includes(c) && condOffered(c)", rot)             # a member's "Only when…"
        self.assertIn("<slot />", app)                                                 # the tick sits in the same row
        self.assertIn("'the Visione memory just watched is '", app)
        self.assertIn('<details class="memsaid" v-if="saidMems.length">', app)       # what is said in them, under the lines

    def test_the_priority_box_counts_in_a_rotation(self):
        app, css, rot = self.read("app.js"), self.read("style.css"), self.read("rotations.js")
        # plugin 0.7.11: by rounds - the highest priority first in each round, then the others take their turns
        self.assertIn("In a rotation, the highest-priority dialogue that can play goes first in each round; once it has had its "
                      "turn, the others take theirs before it comes again.", app)
        self.assertNotIn("kept for when it leaves the rotation; the rotation decides now", app)
        self.assertIn('<div class="card" data-tour="often">', app)                    # the card itself is no longer greyed
        # web tool 0.8.0 (CONTRACT.md 6l): its chance and "how often" count in a rotation too, so they are not quieter
        self.assertIn('<label class="field"><span>Chance it plays when its moment comes (%)</span>', app)
        self.assertIn('<div class="radios">', app)
        self.assertIn("they count in the rotation too; its priority decides who goes first among the rotation’s backups", app)
        self.assertNotIn("keptpart", app)
        self.assertNotIn(".keptpart", css)
        # a single line's and a pack's priority on its row in the rotation, a dialogue's in words
        self.assertIn("if (m.type !== 'conversation' && me.priority !== '' && Number(me.priority)) out.priority = Number(me.priority);", rot)
        self.assertIn("Priority of everything it brings in (higher goes first)", rot)
        self.assertIn("Applies to every line and dialogue this pack brings in; a dialogue with a higher priority of its own keeps it.", rot)
        self.assertIn("from the dialogue’s own Priority box", rot)
        self.assertIn("prio: m.priority || 0", app)
        self.assertIn("in each round the highest-priority ones that can play go first", app)


if __name__ == "__main__":
    unittest.main()
