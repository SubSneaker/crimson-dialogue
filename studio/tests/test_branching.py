"""Lines that play only if, branches and variables (web tool 0.7.0, CONTRACT.md 6k): the format and its checks, the
speaker rule and its warnings, flags as variables, writing the game's file (and leaving such dialogues out for a
CDBanter that does not list "branching"), scripts, the page's parts, and the page's own copy of the rules
(web\\branchlogic.js, run under Node when it is installed) agreeing with convs.py."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from catfixture import build_catalog
from fixture import FAKE_VGM, build_fake
import banter
import convs
import packs as packs_mod
import settings as settings_mod
from bridge import Bridge, now_ms, write_json_atomic
from studio import App, BRANCHING_WHY

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
WEB = os.path.join(STUDIO, "web")
SPEC = convs.load_spec(os.path.join(STUDIO, "triggers.json"))

K = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}
O = {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka"}
D = {"speaker": "Damian", "lineKey": "aidialogstringinfo_threat_00007", "voice": "unique_damian"}


def line(base, **kw):
    return dict(base, **kw)


def way(cond, *steps, label=""):
    return {"if": cond, "label": label, "steps": list(steps)}


def branch(*ways, otherwise=None, if_none=None):
    b = {"type": "branch", "branches": list(ways)}
    if otherwise is not None:
        b["else"] = {"label": "", "steps": list(otherwise)}
    if if_none:
        b["ifNone"] = if_none
    return b


def conv(steps, **kw):
    return dict({"id": "c_test", "name": "Test", "steps": steps}, **kw)


def errors(c):
    try:
        convs.clean(c, SPEC)
    except convs.ValidationError as ex:
        return ex.errors
    return {}


# The user's three scenarios, as the page would save them
SCENARIO_1 = conv([K, branch(way({"present": ["Oongka"]}, O), way({"present": ["Damian"]}, D)), line(K, lineKey="k_after")])
SCENARIO_2 = conv([K, O, D, line(K, lineKey="k_after")])          # Damiane's line has no "Only if": stops there
SCENARIO_3 = conv([K, branch(way({"present": ["Oongka"]}, O), way({"present": ["Damian"]}, D),
                             otherwise=[line(K, lineKey="k_alone")])])


class Format(unittest.TestCase):
    def test_lines_branches_and_changes_are_kept(self):
        c = convs.clean(conv([
            line(K, **{"if": {"present": ["Oongka"]}, "do": [{"add": "n", "by": 1}]}),
            branch(way({"any": [{"present": ["Oongka"]}, {"present": ["Damian"]}]}, O, label="Either of them"),
                   otherwise=[D]),
            branch(way({"played": "this", "is": ">=", "value": 2}, line(K, lineKey="k_annoyed"))),
        ], do=[{"set": "mood", "to": "grumpy"}]), SPEC)
        s = c["steps"]
        self.assertEqual(s[0]["if"], {"present": ["Oongka"]})
        self.assertEqual(s[0]["do"], [{"add": "n", "by": 1}])
        self.assertEqual(s[1]["type"], "branch")
        self.assertEqual(s[1]["branches"][0]["label"], "Either of them")
        self.assertEqual(s[1]["else"]["steps"][0]["speaker"], "Damian")
        self.assertEqual(s[1]["ifNone"], "stop")                      # the default: the user's scenario 3
        self.assertEqual(s[2]["branches"][0]["if"], {"played": "this", "is": ">=", "value": 2})
        self.assertEqual(c["do"], [{"set": "mood", "to": "grumpy"}])
        self.assertIn("do", convs.for_plugin(c))
        # a plain dialogue has neither "if", "do" nor branches: the same as before
        plain = convs.clean(conv([K, O]), SPEC)
        self.assertEqual(list(plain["steps"][0]), ["speaker", "lineKey", "voice", "pauseBeforeMs", "durationMs"])
        self.assertNotIn("do", plain)
        self.assertNotIn("do", convs.for_plugin(plain))

    def test_conditions(self):
        ok = lambda c: convs.clean_cond(c, SPEC)  # noqa: E731
        self.assertEqual(ok({"all": [{"present": ["Oongka"]}, {"not": {"var": "x", "is": "set"}}]}),
                         {"all": [{"present": ["Oongka"]}, {"not": {"var": "x", "is": "set"}}]})
        self.assertEqual(ok({"var": "times", "value": 3}), {"var": "times", "is": "=", "value": 3})   # "is" may be left out
        self.assertEqual(ok({"var": "times", "is": ">=", "value": 2.0}), {"var": "times", "is": ">=", "value": 2})
        self.assertEqual(ok({"var": "mood", "is": "!=", "value": "angry"}), {"var": "mood", "is": "!=", "value": "angry"})
        self.assertEqual(ok({"var": "met", "is": "set", "value": 9}), {"var": "met", "is": "set"})
        self.assertEqual(ok({"played": "c_other", "is": "<", "value": 1}), {"played": "c_other", "is": "<", "value": 1})
        self.assertEqual(ok({"weatherIs": ["rainy"], "combat": "any"}), {"weatherIs": ["rainy"]})

    def test_mistakes_in_plain_words(self):
        bad = {
            "empty": ({}, "This condition is empty"),
            "op": ({"var": "x", "is": "~", "value": 1}, "Say how to compare"),
            "order with a word": ({"var": "x", "is": ">", "value": "high"}, "compares numbers"),
            "no value": ({"var": "x", "is": "="}, "give the value"),
            "name": ({"var": "has space", "is": "set"}, "not a usable variable name"),
            "played": ({"played": "someone", "is": "=", "value": 1}, "Say which dialogue"),
            "played count": ({"played": "this", "is": "=", "value": -1}, "whole number"),
            "empty group": ({"any": []}, "needs at least one condition"),
            "mixed group": ({"all": [{"present": ["Oongka"]}], "var": "x"}, "holds only its conditions"),
            "opposites": ({"present": ["Oongka"], "absent": ["Oongka"]}, "can never be true"),
            "unknown field": ({"nope": 1}, "There is no condition called"),
        }
        for what, (cond, want) in bad.items():
            e = errors(conv([line(K, **{"if": cond})]))
            self.assertTrue(any(want in m for m in e.values()), (what, e))
            self.assertTrue(all(k.startswith("steps[0].if") for k in e), (what, e))
        e = errors(conv([branch(way({}, O))]))
        self.assertIn("Say when this way is taken", e["steps[0].branches[0].if"])
        self.assertIn("at least one way", errors(conv([{"type": "branch", "branches": []}]))["steps[0].branches"])
        self.assertIn("“stop”", errors(conv([branch(way({"present": ["Oongka"]}, O), if_none="maybe")]))["steps[0].ifNone"])
        self.assertIn("a line or a branch", errors(conv([{"type": "song"}]))["steps[0].type"])
        e = errors(conv([branch(way({"present": ["Oongka"]}, line(O, lineKey="")))]))
        self.assertEqual(e, {"steps[0].branches[0].steps[0].lineKey": "Pick a line."})
        # changes
        self.assertIn("changed twice", errors(conv([line(K, do=[{"set": "a", "to": 1}, {"add": "a", "by": 1}])]))["steps[0].do[1]"])
        self.assertIn("changes nothing", errors(conv([K], do=[{"add": "a", "by": 0}]))["do[0]"])
        self.assertIn("Give a value", errors(conv([K], do=[{"set": "a", "to": False}]))["do[0]"])
        self.assertIn("changed twice", errors(conv([K], setFlags=["a"], do=[{"add": "a", "by": 1}]))["do"])
        self.assertIn("sets, adds to or clears", errors(conv([K], do=[{"set": "a", "clear": "a"}]))["do[0]"])

    def test_limits(self):
        deep = [K]
        for _ in range(9):
            deep = [branch(way({"present": ["Oongka"]}, *deep))]
        self.assertTrue(any("up to 8 deep" in m for m in errors(conv(deep)).values()))
        many = [branch(way({"present": ["Oongka"]}, *[K] * 120), otherwise=[K] * 90)]
        self.assertIn("200 steps", errors(conv(many))["steps"])
        self.assertIn("up to 16 ways", errors(conv([branch(*[way({"present": ["Oongka"]}, O)] * 17)]))["steps[0].branches"])

    def test_walking_the_tree(self):
        c = convs.clean(SCENARIO_3, SPEC)
        self.assertEqual([p for p, _ in convs.walk_steps(c["steps"])],
                         ["steps[0]", "steps[1]", "steps[1].branches[0].steps[0]", "steps[1].branches[1].steps[0]",
                          "steps[1].else.steps[0]"])
        self.assertEqual(convs.count_lines(c["steps"]), 4)
        no_damiane = convs.map_lines(c["steps"], lambda s: None if s["speaker"] == "Damian" else s)
        self.assertEqual(convs.count_lines(no_damiane), 3)
        self.assertEqual(no_damiane[1]["branches"][1]["steps"], [])


class SpeakerRule(unittest.TestCase):
    def test_who_must_be_with_you(self):
        self.assertEqual(convs.required_speakers(SCENARIO_1["steps"]), ["Kliff"])      # Oongka and Damiane in branches only
        self.assertEqual(convs.required_speakers(SCENARIO_2["steps"]), ["Kliff", "Oongka", "Damian"])
        self.assertEqual(convs.required_speakers([K, line(O, **{"if": {"var": "x", "is": "set"}})]), ["Kliff"])
        self.assertEqual(convs.required_speakers([line(K, speaker="controlled")]), [])

    def test_where_it_stops(self):
        # scenario 1: each line is covered by its way's own condition
        self.assertEqual(convs.stop_warnings(SCENARIO_1), [])
        # scenario 2: every speaker speaks a line that always plays, so all three are needed: no warning, they are required
        self.assertEqual(convs.stop_warnings(SCENARIO_2), [])
        # an Oongka line in a way that does not make sure he is there
        c = conv([K, branch(way({"weatherIs": ["rainy"]}, O))])
        w = convs.stop_warnings(c)
        self.assertEqual([(x["path"], x["speaker"]) for x in w], [("steps[1].branches[0].steps[0]", "Oongka")])
        self.assertEqual(w[0]["message"], "If Oongka isn't with you, the dialogue stops here.")
        # ... but not when the dialogue's own "Only if" asks for him, or the line has its own "Only if"
        self.assertEqual(convs.stop_warnings(dict(c, when={"present": ["Oongka"]})), [])
        self.assertEqual(convs.stop_warnings(conv([K, branch(way({"weatherIs": ["rainy"]}, line(O, **{"if": {"weatherIs": ["rainy"]}})))])), [])
        # "Otherwise" after "If Oongka is NOT with you": he is there
        self.assertEqual(convs.stop_warnings(conv([branch(way({"absent": ["Oongka"]}, line(K, speaker="controlled")), otherwise=[O])])), [])
        # Kliff is a companion too when you play someone else: his line in a way is not sure to be heard either
        self.assertEqual([w["speaker"] for w in convs.stop_warnings(conv([branch(way({"absent": ["Oongka"]}, K))]))], ["Kliff"])
        # "None of these: Oongka is with you" is the same as "Oongka isn't": his line in it always stops
        never = convs.stop_warnings(conv([branch(way({"not": {"present": ["Oongka"]}}, O))]))
        self.assertEqual(len(never), 1)
        # either of them: neither is sure
        either = conv([branch(way({"any": [{"present": ["Oongka"]}, {"present": ["Damian"]}]}, O, D))])
        self.assertEqual(sorted(x["speaker"] for x in convs.stop_warnings(either)), ["Damian", "Oongka"])
        both = conv([branch(way({"all": [{"present": ["Oongka"]}, {"present": ["Damian"]}]}, O, D))])
        self.assertEqual(convs.stop_warnings(both), [])
        # the dialogue says Oongka is NOT with you: it always stops at his line
        nv = convs.stop_warnings(conv([K, branch(way({"weatherIs": ["rainy"]}, O))], when={"absent": ["Oongka"]}))
        self.assertTrue(nv[0]["never"])
        self.assertIn("never with you", nv[0]["message"])

    def test_guaranteed(self):
        g = convs.guaranteed_present
        self.assertEqual(g({"present": ["Oongka", "Damian"]}), {"Oongka", "Damian"})
        self.assertEqual(g({"playingAs": ["Damian"]}), {"Damian"})
        self.assertEqual(g({"any": [{"present": ["Oongka"]}, {"present": ["Oongka", "Damian"]}]}), {"Oongka"})
        self.assertEqual(g({"not": {"any": [{"absent": ["Oongka"]}, {"weatherIs": ["rainy"]}]}}), {"Oongka"})
        self.assertEqual(g({"not": {"present": ["Oongka"]}}), set())
        self.assertEqual(g({"var": "x", "is": "set"}), set())


class Warnings(unittest.TestCase):
    def test_conditions_that_can_never_hold(self):
        n = convs.never_why
        self.assertIn("no value of “a”", n({"all": [{"var": "a", "is": ">", "value": 5}, {"var": "a", "is": "<", "value": 3}]}))
        self.assertIn("no value", n({"all": [{"var": "a", "is": "=", "value": "x"}, {"var": "a", "is": "unset"}]}))
        self.assertEqual(n({"all": [{"var": "a", "is": "unset"}, {"var": "a", "is": "<", "value": 3}]}), "")   # no value counts as 0
        self.assertIn("Oongka", n({"all": [{"present": ["Oongka"]}, {"absent": ["Oongka"]}]}))
        self.assertIn("Oongka", n({"present": ["Oongka"]}, base_when={"absent": ["Oongka"]}))
        self.assertIn("fight", n({"all": [{"combat": "fighting"}, {"combat": "calm"}]}))
        self.assertIn("nothing in common", n({"all": [{"dayPhaseIs": ["night"]}, {"dayPhaseIs": ["day"]}]}))
        self.assertIn("plays", n({"all": [{"played": "this", "is": ">", "value": 3}, {"played": "this", "is": "<", "value": 2}]}))
        self.assertTrue(n({"any": [{"all": [{"var": "a", "is": "set"}, {"var": "a", "is": "unset"}]},
                                  {"all": [{"present": ["Oongka"]}, {"absent": ["Oongka"]}]}]}))
        self.assertEqual(n({"any": [{"var": "a", "is": "set"}, {"var": "a", "is": "unset"}]}), "")
        self.assertEqual(n({"not": {"present": ["Oongka"]}}), "")

    def test_branch_warnings(self):
        c = convs.clean(conv([K, branch(way({"present": ["Oongka"]}), way({"var": "x", "is": ">", "value": 2}, O)),
                              line(D, **{"if": {"all": [{"present": ["Damian"]}, {"absent": ["Damian"]}]}}),
                              branch(way({"played": "c_gone", "is": ">=", "value": 1}, K))],
                             when={"present": ["Oongka"]}), SPEC)
        w = convs.branch_warnings(c, SPEC, set_somewhere=set(), conv_ids={"c_test"})
        by = {x["field"]: x["message"] for x in w}
        self.assertIn("has no lines yet", by["steps[1].branches[0]"])
        self.assertTrue(by["steps[1].branches[0]"].startswith("Way 1 has no lines yet"), by["steps[1].branches[0]"])
        self.assertIn("This line never plays", by["steps[2].if"])
        self.assertIn("No dialogue changes “x”", by["steps[1].branches[1].if"])
        self.assertIn("There is no dialogue c_gone", by["steps[3].branches[0].if"])
        # a speaker who must be there (a line that always plays) and "NOT with the player" together
        clash = convs.branch_warnings(convs.clean(conv([K, O], when={"absent": ["Oongka"]}), SPEC), SPEC)
        self.assertTrue(any(x["field"] == "when.absent" and "never starts by itself" in x["message"] for x in clash))
        # a way that is never taken
        nv = convs.branch_warnings(convs.clean(conv([branch(way({"present": ["Oongka"]}, K))], when={"absent": ["Oongka"]}), SPEC), SPEC)
        self.assertTrue(any(x["message"].startswith("Way 1 is never taken") for x in nv))
        # a way with nothing picked (how a new way starts in the editor) cannot be saved until a condition is chosen
        with self.assertRaises(convs.ValidationError) as cm:
            convs.clean(conv([K, branch(way({}, O))]), SPEC)
        self.assertIn("Say when this way is taken", str(cm.exception.errors))

    def test_variable_semantics(self):
        h = convs.var_holds
        self.assertTrue(h(None, "<", 3))            # no value counts as 0 for numbers
        self.assertTrue(h(None, "=", 0))
        self.assertFalse(h(None, "=", "x"))
        self.assertTrue(h(None, "!=", "x"))
        self.assertTrue(h(2, ">=", 2))
        self.assertFalse(h("high", ">", 1))         # a word is never more than a number
        self.assertTrue(h("high", "!=", 1))
        self.assertTrue(h(True, "=", True))
        self.assertFalse(h(1, "=", True))
        self.assertTrue(h(True, "set"))
        self.assertTrue(h(None, "unset"))
        self.assertFalse(h(0, "unset"))


class FlagsAreVariables(unittest.TestCase):
    def test_flag_changes_need_nothing_new(self):
        self.assertEqual(convs.flags_of_actions([{"set": "a", "to": True}, {"clear": "b"}]), (["a"], ["b"]))
        self.assertIsNone(convs.flags_of_actions([{"set": "a", "to": 1}]))
        flags_only = convs.clean(conv([K], do=[{"set": "met", "to": True}, {"clear": "left"}]), SPEC)
        self.assertFalse(convs.uses_branching(flags_only))
        self.assertTrue(convs.uses_branching(convs.clean(conv([K], do=[{"add": "n", "by": 1}]), SPEC)))
        old = convs.clean(conv([K], setFlags=["met"], when={"flagsSet": ["a"], "flagsClear": ["b"]}), SPEC)
        self.assertFalse(convs.uses_branching(old))
        self.assertEqual(old["when"], {"flagsSet": ["a"], "flagsClear": ["b"]})

    def test_the_index_has_flags_and_variables(self):
        c1 = convs.clean(conv([K], setFlags=["met"], do=[{"add": "times", "by": 1}]), SPEC)
        c2 = convs.clean(dict(conv([line(K, **{"if": {"var": "times", "is": ">=", "value": 3}})], id="c_two", name="Two"),
                              when={"flagsSet": ["met"]}), SPEC)
        idx = convs.variable_index([c1, c2], [{"id": "r_x", "name": "R", "when": {"flagsClear": ["met"]}, "members": []}])
        self.assertEqual(idx["met"]["kinds"], ["yes"])
        self.assertEqual([u["id"] for u in idx["met"]["used"]], ["c_two", "r_x"])
        self.assertEqual(idx["times"]["kinds"], ["number"])
        self.assertEqual(idx["times"]["used"][0]["path"], "steps[0].if")


class Publishing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.bridge = os.path.join(cls.tmp.name, "bridge", "CDBanter")
        os.makedirs(os.path.dirname(cls.bridge))
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game, bridgeDir=cls.bridge))
        cls.app = App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM])

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        cls.tmp.cleanup()

    def setUp(self):
        shutil.rmtree(self.bridge, ignore_errors=True)
        for c in self.app.store.all():
            self.app.store.delete(c["id"])
        self.app._pub_branching = None

    def plugin(self, supports):
        os.makedirs(self.bridge, exist_ok=True)
        write_json_atomic(os.path.join(self.bridge, "state.json"), {
            "contract": 2, "plugin": "test", "updatedMs": now_ms(), "ready": True, "problem": "", "supports": supports,
            "speakers": [], "lastRequest": None})

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return {c["id"]: c for c in json.load(f)["conversations"]}

    def test_branches_go_to_the_game_with_their_words(self):
        c = self.app.store.create(dict(SCENARIO_3, id="c_three", name="Scenario 3"))
        rep = self.app.publish(force=True)
        self.assertTrue(rep["ok"], rep)
        g = self.game_file()["c_three"]
        b = g["steps"][1]
        self.assertEqual(b["type"], "branch")
        self.assertEqual(b["branches"][0]["steps"][0]["text"], "Where to?")             # nested lines get their subtitle
        self.assertEqual(b["branches"][1]["steps"][0]["text"], "Back off!")
        self.assertEqual(b["else"]["steps"][0]["lineKey"], "k_alone")
        self.assertEqual(b["ifNone"], "stop")
        self.assertEqual(rep["stopWarnings"], [])
        self.assertEqual(c["id"], "c_three")

    def test_flag_changes_are_written_as_flags(self):
        self.app.store.create(conv([K], id="c_flags", do=[{"set": "met", "to": True}, {"clear": "gone"}]))
        self.app.store.create(conv([K], id="c_vars", name="Vars", do=[{"add": "times", "by": 1}, {"set": "met", "to": True}]))
        self.app.publish(force=True)
        f = self.game_file()
        self.assertEqual((f["c_flags"]["setFlags"], f["c_flags"]["clearFlags"]), (["met"], ["gone"]))
        self.assertNotIn("do", f["c_flags"])
        self.assertEqual(f["c_vars"]["do"], [{"add": "times", "by": 1}, {"set": "met", "to": True}])

    def test_left_out_for_a_plugin_that_does_not_know_branches(self):
        self.app.store.create(dict(SCENARIO_1, id="c_one", name="Scenario 1"))
        self.app.store.create(conv([K, O], id="c_plain", name="Plain"))
        self.app.store.create(conv([K], id="c_flagsonly", name="Flags only", do=[{"set": "met", "to": True}]))
        self.plugin(["play_conversation", "rotations"])                 # an older CDBanter: no "branching"
        self.assertFalse(self.app.branching_ok())
        rep = self.app.publish(force=True)
        f = self.game_file()
        self.assertNotIn("c_one", f)
        self.assertIn("c_plain", f)
        self.assertEqual(f["c_flagsonly"]["setFlags"], ["met"])          # flags only: still goes to the game
        self.assertEqual([(x["id"], x["why"]) for x in rep["leftOut"]], [("c_one", BRANCHING_WHY)])
        self.assertNotRegex(BRANCHING_WHY, r"(?i)not working|yet\)|for safety")
        # the game runs a CDBanter that knows them: the next look at the game saves the file again, with it
        self.plugin(["play_conversation", "rotations", "branching"])
        self.app.game_status()
        self.assertIn("c_one", self.game_file())
        self.assertEqual(self.app.last_publish["leftOut"], [])

    def test_no_plugin_seen_yet_gets_everything(self):
        self.app.store.create(dict(SCENARIO_1, id="c_one", name="Scenario 1"))
        self.assertTrue(self.app.branching_ok())
        self.app.publish(force=True)
        self.assertIn("c_one", self.game_file())

    def test_started_with_a_branching_dialogue_saves_once(self):
        self.app.store.create(dict(SCENARIO_1, id="c_one", name="Scenario 1"))
        os.makedirs(self.bridge, exist_ok=True)
        self.app._pub_branching = None
        self.app.game_status()
        self.assertTrue(os.path.exists(os.path.join(self.bridge, "conversations.json")))

    def test_check_and_save_report(self):
        c = self.app.store.create(conv([K, branch(way({"weatherIs": ["rainy"]}, O))], id="c_rain", name="Rain"))
        w = self.app.check(c)["warnings"]
        self.assertIn({"field": "steps[1].branches[0].steps[0]", "message": "If Oongka isn't with you, the dialogue stops here.",
                       "speaker": "Oongka"}, w)
        rep = self.app.publish(force=True)
        self.assertEqual([(x["id"], x["path"], x["speaker"]) for x in rep["stopWarnings"]],
                         [("c_rain", "steps[1].branches[0].steps[0]", "Oongka")])

    def test_rotation_members_keep_their_branches(self):
        self.app.store.create(dict(SCENARIO_1, id="c_one", name="Scenario 1"))
        r = self.app.store.create_rotation({"name": "Road", "members": [{"type": "conversation", "id": "c_one"}]})
        self.app.publish(force=True)
        g = self.game_file()["c_one"]
        self.assertEqual(g["rotation"], r["id"])
        self.assertEqual(g["steps"][1]["type"], "branch")

    def test_custom_lines_inside_branches(self):
        st = self.app.store
        st.create(conv([K, branch(way({"present": ["Oongka"]}, {"speaker": "Oongka", "lineKey": "u12345", "voice": "cdb_x",
                                                              "soundFormat": 1}))], id="c_rec", name="Rec"))
        self.assertEqual([x["id"] for x in st.recording_users("u12345")], ["c_rec"])
        self.assertIn("custom:u12345", st.usage()["lineSteps"])
        self.assertEqual(st.relength_recording("u12345", 1234), 1)
        self.assertEqual(st.get("c_rec")["steps"][1]["branches"][0]["steps"][0]["durationMs"], 1234)
        self.assertEqual(st.drop_recording("u12345"), 1)
        self.assertEqual(st.get("c_rec")["steps"][1]["branches"][0]["steps"], [])


class NestedConditions(unittest.TestCase):
    """Drawn areas and bosses named inside a line's or a way's condition count like the dialogue's own "Only if"."""

    def test_areas_inside_branches(self):
        c = conv([line(K, **{"if": {"inAreas": ["a_market"]}}),
                  branch(way({"any": [{"notInAreas": ["a_market", "a_bend"]}, {"var": "x", "is": "set"}]}, O))],
                 when={"inAreas": ["a_bend"]})
        self.assertEqual(convs.area_refs(c), ["a_bend", "a_market"])
        self.assertEqual(len(convs.cond_leaves(c)), 2)
        convs._drop_area(c, "a_market")
        self.assertNotIn("if", c["steps"][0])                      # its whole "Only if" is gone: it always plays again
        self.assertEqual(c["steps"][1]["branches"][0]["if"], {"any": [{"notInAreas": ["a_bend"]}, {"var": "x", "is": "set"}]})
        convs._drop_area(c, "a_bend")
        self.assertEqual(c["steps"][1]["branches"][0]["if"], {"any": [{"var": "x", "is": "set"}]})

    def test_bosses_become_quest_steps_for_the_game(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            game, db, _ = build_fake(tmp.name)
            data = os.path.join(tmp.name, "data")
            settings_mod.save(data, dict(settings_mod.DEFAULTS, gameDir=game, bridgeDir=os.path.join(tmp.name, "bridge")))
            app = App(data, db_path=db, audio_tool=[sys.executable, FAKE_VGM])
            app.boss_map = lambda: {7: {"label": "Myurdin", "canPick": True,
                                        "fights": [{"value": "first", "missions": [5001], "quests": []}]}}
            c = convs.clean(conv([K, branch(way({"all": [{"bossesBeaten": [{"boss": 7}]}, {"present": ["Oongka"]}]}, O))]), SPEC)
            g = app.for_game(c)
            self.assertEqual(g["steps"][1]["branches"][0]["if"], {"all": [{"missionsDone": [5001]}, {"present": ["Oongka"]}]})
            self.assertEqual(c["steps"][1]["branches"][0]["if"]["all"][0], {"bossesBeaten": [{"boss": 7}]})   # the saved one keeps the boss
            app.db.close()
        finally:
            tmp.cleanup()

    def test_pack_ids_follow_inside_branches(self):
        data = {"conversations": [conv([line(K, **{"if": {"inAreas": ["a_old"]}})], id="c_one")], "areas": [{"id": "a_old"}],
                "rotations": [], "lines": []}
        taken = {"conversations": set(), "areas": {"a_old"}, "rotations": set(), "lineIds": set(), "lineKeys": set()}
        ren = packs_mod.renumber(data, taken, "p", "p")
        self.assertEqual(data["conversations"][0]["steps"][0]["if"]["inAreas"], [ren["areas"]["a_old"]])


class Requests(unittest.TestCase):
    def test_set_var_and_the_memory_file(self):
        tmp = tempfile.mkdtemp()
        try:
            b = Bridge(lambda: tmp)
            write_json_atomic(os.path.join(tmp, "state.json"), {
                "contract": 2, "plugin": "t", "updatedMs": now_ms(), "ready": True, "problem": "",
                "supports": ["set_var"], "speakers": []})
            req, err = b.send("set_var", name="times_annoyed", value=3)
            self.assertIsNone(err)
            self.assertEqual((req["action"], req["name"], req["value"]), ("set_var", "times_annoyed", 3))
            self.assertIsNone(b.send("set_var", name="mood", value=None)[1])           # clear
            self.assertIn("variable name", b.send("set_var", name="bad name", value=1)[1])
            self.assertIn("Give a number", b.send("set_var", name="x", value=False)[1])
            pid = "9f31c2a7d04e11b6"
            os.makedirs(os.path.join(tmp, "memory"))
            write_json_atomic(os.path.join(tmp, "memory", pid + ".json"), {
                "contract": 2, "playthrough": pid, "flags": {"met": {"on": True, "clock": 1}},
                "vars": {"times": [{"value": 1, "clock": 100, "ms": 1}, {"value": 2, "clock": 400, "ms": 2}],
                         "mood": [{"value": "grumpy", "clock": 500, "ms": 3}]}})
            m = b.memory(pid, 300)                      # an older save: the value written at clock 100 counts
            v = {x["name"]: x for x in m["vars"]}
            self.assertEqual(v["times"]["value"], 1)
            self.assertIsNone(v["mood"]["value"])
            self.assertTrue(v["mood"]["later"])
            self.assertEqual(b.memory(pid)["vars"][1]["value"], 2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Packs(unittest.TestCase):
    def test_played_refs_follow_renamed_dialogues(self):
        c = conv([branch(way({"any": [{"played": "c_old", "is": ">=", "value": 1}, {"not": {"played": "c_keep", "is": "=", "value": 0}}]}, K))])
        convs.rename_played(c, {"c_old": "c_new"})
        cond = c["steps"][0]["branches"][0]["if"]["any"]
        self.assertEqual((cond[0]["played"], cond[1]["not"]["played"]), ("c_new", "c_keep"))


class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game, self.db, _ = build_fake(self.tmp.name)
        self.data = os.path.join(self.tmp.name, "data")
        settings_mod.save(self.data, dict(settings_mod.DEFAULTS, gameDir=self.game,
                                          bridgeDir=os.path.join(self.tmp.name, "bridge")))
        build_catalog(os.path.join(self.tmp.name, "src"), os.path.join(self.data, "catalog.db"))
        self.st = banter.Studio(self.data, db=self.db)

    def tearDown(self):
        self.st.db.close()
        self.tmp.cleanup()

    def test_the_three_scenarios_from_a_script(self):
        d = (banter.Dialogue("Who is with me", pack="story")
             .say("Kliff", "Hello there.")
             .branch(banter.If(banter.When().only_with("Oongka")).say("Oongka", "Where to?"),
                     banter.If(banter.When().only_with("Damiane"), label="Damiane").say("Damiane", "Back off!"),
                     otherwise=banter.Otherwise().say("Kliff", "aidialogstringinfo_hello_00001"))
             .say("Damiane", "Back off!", only_if=banter.When().only_with("Damiane"))
             .branch(banter.If(banter.Played("this") >= 2).say("Kliff", "Hello there.", then=[banter.add("annoyed")]),
                     if_none="continue")
             .branch(banter.If(banter.All(banter.Var("annoyed") > 2, banter.NoneOf(banter.When().only_with("Oongka"))))
                     .say("Kliff", "Hello there."))
             .when_played(banter.set_var("mood", "grumpy"), banter.clear("calm")))
        b = d.build(self.st)
        s = b["steps"]
        self.assertEqual(s[1]["branches"][0]["if"], {"present": ["Oongka"]})
        self.assertEqual(s[1]["branches"][1]["label"], "Damiane")
        self.assertEqual(s[1]["else"]["steps"][0]["speaker"], "Kliff")
        self.assertEqual(s[1]["branches"][0]["steps"][0]["pauseBeforeMs"], 300)
        self.assertEqual(s[2]["if"], {"present": ["Damian"]})
        self.assertEqual(s[3]["branches"][0]["if"], {"played": "this", "is": ">=", "value": 2})
        self.assertEqual(s[3]["branches"][0]["steps"][0]["do"], [{"add": "annoyed", "by": 1}])
        self.assertEqual(s[3]["ifNone"], "continue")
        self.assertEqual(s[4]["branches"][0]["if"], {"all": [{"var": "annoyed", "is": ">", "value": 2},
                                                             {"not": {"present": ["Oongka"]}}]})
        self.assertEqual(b["do"], [{"set": "mood", "to": "grumpy"}, {"clear": "calm"}])
        rep = self.st.save(d)
        self.assertEqual(rep["added"], [d.id])
        saved = self.st.get(d.id)
        self.assertEqual(saved["steps"][1]["type"], "branch")
        self.assertEqual(convs.required_speakers(saved["steps"]), ["Kliff"])
        # its warnings: the last way's Kliff line is fine; nothing stops
        self.assertFalse([w for w in rep["warnings"].get("Who is with me", []) if "stops here" in w])

    def test_wrong_ways(self):
        with self.assertRaises(TypeError):
            banter.Dialogue("x").branch(banter.Otherwise())
        with self.assertRaises(ValueError):
            banter.Dialogue("x").branch(banter.If(banter.Var("a").has_value()), if_none="later")
        self.assertEqual(banter.Var("a").has_no_value().build(None), {"var": "a", "is": "unset"})
        self.assertEqual(banter.Played("this").times(0).build(None), {"played": "this", "is": "=", "value": 0})


class PageParts(unittest.TestCase):
    def read(self, n):
        with open(os.path.join(WEB, n), encoding="utf-8") as f:
            return f.read()

    def test_files_and_order(self):
        html = self.read("index.html")
        order = [html.index(x) for x in ("/icons.js", "/branchlogic.js", "/app.js", "/voices.js", "/branches.js", "/tour.js")]
        self.assertEqual(order, sorted(order))
        self.assertIn("/branches.css", html)
        tour = self.read("tour.js")
        for want in ("StepList, CondBuilder, ChangeList, ListenAs, VariablesDrawer, SpeakerChecksLocked", "  branch: 'A branch splits",
                     "  variable: 'A variable is a name you make up"):
            self.assertIn(want, tour)
        icons = self.read("icons.js")
        for name in ("funnel:", "variable:", "branch:"):
            self.assertIn(name, icons)

    def test_the_editor_parts(self):
        br, app = self.read("branches.js"), self.read("app.js")
        for want in ("All of these", "Any of these", "None of these", "A variable…", "This dialogue has played … times before",
                     "Another dialogue has played … times", "'has a value'", "'has no value'", "'is at least'", "'is not'",
                     "Add another way", "Add “Otherwise”", "If none of these:", "stop the dialogue", "carry on",
                     "then the dialogue continues", "Otherwise, if", "Listen as if", "Show which lines are heard",
                     "Play it only if", "Turn “Only if…” off: it always plays", "When this line is said", "Add a change",
                     "(speaks in this dialogue)", "Nothing changes it, so it has a value only if you set it by hand"):
            self.assertIn(want, br, want)
        for want in ("<StepList :steps=\"draft.steps\" path=\"steps\"", "Add a branch", "When it has played",
                     "<ChangeList v-model=\"draft.do\"", "<SpeakerChecksLocked v-model=\"draft.when.present\" :locked=\"required\"",
                     "<ListenAs v-if=\"hasLogic\"", "Not in the game's file right now", "Stops early when someone is not with you",
                     "sendToGame('set_var'", "+ branchSummary(c)"):
            self.assertIn(want, app, want)
        # the old flat list of lines is gone
        self.assertNotIn("dragFrom", app)
        self.assertNotIn("moveStep", app)

    def test_words(self):
        from test_page import visible_text
        text = " ".join(visible_text(self.read(n)) for n in ("branches.js", "app.js", "tour.js"))
        for bad in (r"\btrigger", r"(?<![.\w])JSON\b", r"\bconversations?\b", r"not working (in the game )?yet", r"\bboolean\b",
                    r"\bcombinator", r"\bnull\b", r"\bundefined\b", r"\bpredicate"):
            self.assertNotRegex(text, r"(?i)" + bad, bad)


NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node is not installed: the page's copy of the rules is checked in a browser instead")
class PageAgreesWithServer(unittest.TestCase):
    """web\\branchlogic.js (what the page shows at once) and convs.py (what is saved and written for the game) say the
    same about who must be with you, where a dialogue stops, flags-only changes and how variables compare."""

    CASES = [SCENARIO_1, SCENARIO_2, SCENARIO_3,
             conv([K, branch(way({"weatherIs": ["rainy"]}, O))]),
             conv([branch(way({"absent": ["Oongka"]}, K), otherwise=[O, D])]),
             conv([branch(way({"not": {"present": ["Oongka"]}}, O), way({"any": [{"present": ["Damian"]}, {"present": ["Oongka"]}]}, D))]),
             conv([K, branch(way({"weatherIs": ["rainy"]}, O))], when={"absent": ["Oongka"]}),
             conv([line(O, **{"if": {"present": ["Oongka"]}}), branch(way({"playingAs": ["Damian"]}, D, O))], do=[{"set": "a", "to": True}]),
             conv([K], do=[{"add": "n", "by": 2}])]
    VARS = [(None, "<", 3), (None, "=", 0), (None, "=", "x"), (None, "!=", "x"), ("high", ">", 1), ("high", "!=", 1),
            (True, "=", True), (1, "=", True), (2, ">=", 2), (True, "set", None), (None, "unset", None), (0, "unset", None)]

    def test_same_answers(self):
        cases = [convs.clean(c, SPEC) for c in self.CASES]
        script = ("const L = require(" + json.dumps(os.path.join(WEB, "branchlogic.js")) + ");"
                  "const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "process.stdout.write(JSON.stringify({"
                  " req: data.cases.map(c => L.requiredSpeakers(c.steps)),"
                  " stops: data.cases.map(c => L.stopWarnings(c).map(w => [w.path, w.speaker, w.never, w.message])),"
                  " branching: data.cases.map(c => L.usesBranching(c)),"
                  " lines: data.cases.map(c => L.lineSteps(c.steps).length),"
                  " vars: data.vars.map(([v, op, w]) => L.varHolds(v, op, w === null ? undefined : w)) }));")
        out = subprocess.run([NODE, "-e", script], input=json.dumps({"cases": cases, "vars": self.VARS}),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        js = json.loads(out.stdout)
        self.assertEqual(js["req"], [convs.required_speakers(c["steps"]) for c in cases])
        self.assertEqual(js["stops"], [[[w["path"], w["speaker"], w["never"], w["message"]] for w in convs.stop_warnings(c)]
                                       for c in cases])
        self.assertEqual(js["branching"], [convs.uses_branching(c) for c in cases])
        self.assertEqual(js["lines"], [convs.count_lines(c["steps"]) for c in cases])
        self.assertEqual(js["vars"], [convs.var_holds(v, op, w) for v, op, w in self.VARS])

    def test_listening_follows_the_rules(self):
        """The way "Listen as if…" plays: the first way that holds, "Otherwise", stop or carry on, a line skipped by its
        own "Only if", a line that stops the dialogue, changes made by a line seen by later conditions."""
        c = convs.clean(conv([
            K,
            branch(way({"present": ["Oongka"]}, O), way({"present": ["Damian"]}, D)),        # stops when neither
            line(D, **{"if": {"present": ["Damian"]}}),
            line(K, lineKey="k_counted", do=[{"add": "n", "by": 1}]),
            branch(way({"var": "n", "is": ">=", "value": 1}, line(K, lineKey="k_seen")), if_none="continue"),
            branch(way({"played": "this", "is": "=", "value": 2}, line(K, lineKey="k_third")), if_none="continue"),
            O,
        ]), SPEC)
        script = ("const L = require(" + json.dumps(os.path.join(WEB, "branchlogic.js")) + ");"
                  "const c = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "const run = (sit) => { const p = L.walkPath(c, Object.assign({vars: {}, playedOther: {}, other: true, as: 'Kliff'}, sit));"
                  " return [p.lines.map(x => x.step.lineKey), p.end && p.end.path]; };"
                  "process.stdout.write(JSON.stringify([run({with: []}), run({with: ['Oongka']}), run({with: ['Damian']}),"
                  " run({with: ['Oongka'], played: 2})]));")
        out = subprocess.run([NODE, "-e", script], input=json.dumps(c), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        alone, oongka, damiane, third = json.loads(out.stdout)
        k, o, d = K["lineKey"], O["lineKey"], D["lineKey"]
        self.assertEqual(alone, [[k], "steps[1]"])                                      # no way holds: it stops
        self.assertEqual(oongka, [[k, o, "k_counted", "k_seen", o], None])               # Damiane's own line skipped
        self.assertEqual(damiane, [[k, d, d, "k_counted", "k_seen"], "steps[6]"])         # Oongka's last line stops it
        self.assertEqual(third, [[k, o, "k_counted", "k_seen", "k_third", o], None])


class TopLevelWhenVarsAndPlayed(unittest.TestCase):
    def test_clean_when_vars_and_played_on_dialogue(self):
        c = convs.clean(conv([K], when={
            "vars": [{"var": "mood", "is": "=", "value": "grumpy"}, {"var": "count", "is": ">=", "value": 2}],
            "played": [{"played": "this", "is": "=", "value": 0}, {"played": "c_intro", "is": ">=", "value": 1}],
        }), SPEC)
        self.assertEqual(c["when"]["vars"], [
            {"var": "mood", "is": "=", "value": "grumpy"},
            {"var": "count", "is": ">=", "value": 2},
        ])
        self.assertEqual(c["when"]["played"], [
            {"played": "this", "is": "=", "value": 0},
            {"played": "c_intro", "is": ">=", "value": 1},
        ])
        # empty arrays are omitted
        c_empty = convs.clean(conv([K], when={"vars": [], "played": []}), SPEC)
        self.assertNotIn("vars", c_empty["when"])
        self.assertNotIn("played", c_empty["when"])

    def test_rotation_rejects_played_this_but_allows_other_and_vars(self):
        ok = convs.clean_rotation({
            "id": "r_ok", "name": "R",
            "when": {
                "vars": [{"var": "flag_x", "is": "set"}],
                "played": [{"played": "c_intro", "is": ">=", "value": 1}],
            },
            "members": [
                {"type": "conversation", "id": "c_one", "when": {"played": [{"played": "this", "is": "=", "value": 0}]}},
            ],
        }, SPEC)
        self.assertEqual(ok["when"]["vars"], [{"var": "flag_x", "is": "set"}])
        self.assertEqual(ok["when"]["played"], [{"played": "c_intro", "is": ">=", "value": 1}])
        self.assertEqual(ok["members"][0]["when"]["played"], [{"played": "this", "is": "=", "value": 0}])
        with self.assertRaises(convs.ValidationError) as ctx:
            convs.clean_rotation({"id": "r_bad", "name": "Bad", "when": {"played": [{"played": "this", "is": "=", "value": 0}]}}, SPEC)
        self.assertIn("when.played[0].played", ctx.exception.errors)
        with self.assertRaises(convs.ValidationError) as ctx2:
            convs.clean_rotation({
                "id": "r_badpack", "name": "BadPack",
                "members": [{"type": "pack", "id": "p_x", "when": {"played": [{"played": "this", "is": "=", "value": 0}]}}],
            }, SPEC)
        self.assertIn("members[0]", ctx2.exception.errors)

    def test_member_when_merges_vars_and_played(self):
        extra = {"vars": [{"var": "a", "is": "set"}], "played": [{"played": "c_1", "is": ">=", "value": 1}]}
        own = {"vars": [{"var": "b", "is": "=", "value": 3}], "played": [{"played": "this", "is": "=", "value": 0}]}
        merged, notes, never = convs.member_when(extra, own)
        self.assertEqual(notes, [])
        self.assertIsNone(never)
        self.assertEqual(merged["vars"], [{"var": "b", "is": "=", "value": 3}, {"var": "a", "is": "set"}])
        self.assertEqual(merged["played"], [{"played": "this", "is": "=", "value": 0}, {"played": "c_1", "is": ">=", "value": 1}])

    def test_variable_index_and_played_refs_and_rename_and_never_why(self):
        c = convs.clean(conv([K], id="c_a", name="A", when={
            "vars": [{"var": "v_top", "is": ">=", "value": 1}],
            "played": [{"played": "c_old", "is": ">=", "value": 1}],
        }), SPEC)
        r = convs.clean_rotation({
            "id": "r_1", "name": "R1",
            "when": {"vars": [{"var": "v_rot", "is": "set"}], "played": [{"played": "c_old", "is": ">=", "value": 1}]},
            "members": [{"type": "conversation", "id": "c_a", "when": {"vars": [{"var": "v_mem", "is": "unset"}]}}],
        }, SPEC)
        idx = convs.variable_index([c], [r])
        self.assertEqual(idx["v_top"]["used"][0]["path"], "when.vars[0]")
        self.assertEqual(idx["v_rot"]["used"][0]["path"], "when.vars[0]")
        self.assertEqual(idx["v_mem"]["used"][0]["path"], "members[0].when.vars[0]")
        self.assertEqual(convs.played_refs(c), [("when.played[0]", "c_old")])
        self.assertEqual(convs.played_refs(r), [("when.played[0]", "c_old")])
        convs.rename_played(c, {"c_old": "c_new"})
        convs.rename_played(r, {"c_old": "c_new"})
        self.assertEqual(c["when"]["played"][0]["played"], "c_new")
        self.assertEqual(r["when"]["played"][0]["played"], "c_new")
        # never_why catches impossible top-level when.played (< 0)
        bad = convs.clean(conv([K], when={"played": [{"played": "this", "is": "<", "value": 0}]}), SPEC)
        self.assertTrue(convs.never_why(bad["when"]))


if __name__ == "__main__":
    unittest.main()
