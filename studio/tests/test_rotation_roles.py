"""Web tool 0.8.0 (CONTRACT.md 6l): a dialogue in a rotation keeps its own start, chance and "how often". Its part in each
rotation comes from its own start (convs.member_role): a backup the rotation picks, one made for a particular moment of
the rotation's start (plays first then), or one with another kind of start (plays at its own moment). Checked here: the
rule for every kind of start and every field rule, the page's copy of it (web\\branchlogic.js, under Node) saying the
same, what is written for the game (own chance and repeat, "rotationRole", "ownStart", written once, the first rotation
only), the notes, and the related fix of the same release: a whole pack never brings in on its own a line that a
dialogue says (any pack, any depth). Last, the author's own rotations on a copy of his data. Temporary folders only."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import convs
import recordings as rm
import settings as settings_mod
from convs import member_role, member_roles
from studio import App
from test_packs import Base, HELLO, ROAD, WHERE, wav

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
WEB = os.path.join(STUDIO, "web")
SPEC = convs.load_spec(os.path.join(STUDIO, "triggers.json"))
NODE = shutil.which("node")

MEM_A, MEM_B = "cd_seq_memory_cow_0001", "cd_seq_memory_goat_0001"


def sample(fd, which):
    """Two different values for one field of a start (which = 0 or 1), as the web tool keeps them."""
    t, cat = fd["type"], fd.get("catalog")
    if t == "keys":
        return [MEM_A if which == 0 else MEM_B] if cat == "memory" else [1000 + which]
    if t == "areas":
        return ["a_one" if which == 0 else "a_two"]
    if t == "choices":
        return [fd["options"][which % len(fd["options"])]["value"]]
    if t == "speakers":
        return [["Oongka", "Kliff"][which]]
    if t == "bosses":
        return [{"boss": 1 + which}]
    if t in ("voices", "heardlines"):
        return [["nhm_one", "nhm_two"][which]]
    if t == "cutline":
        return ["dawn_npc_01_00030", "dawn_npc_01_00031"][which]
    if t == "characters":
        return [{"id": 1 + which, "name": ""}]
    if t == "number":
        return (fd.get("default") or 10) + 5 * which
    if t == "bool":
        return bool(which)
    if t == "choice":
        return fd["options"][0]["value"]
    raise AssertionError(f"a field type the test does not know: {t}")


def base_trigger(td):
    """A start of this kind with its first values (lists empty = any, where a list may be empty)."""
    out = {"kind": td["kind"]}
    for fd in td.get("fields", []):
        out[fd["name"]] = sample(fd, 0)
    return out


KINDS = [t for t in SPEC["triggers"] if t["kind"] not in ("manual", "rotation")]
LIST_TYPES = ("keys", "areas", "choices", "speakers", "bosses", "voices", "heardlines", "characters")


class Rule(unittest.TestCase):
    def test_no_start_of_its_own_is_a_backup(self):
        rot = {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}
        for own in ({"kind": "manual"}, {"kind": "rotation"}, None, {}, {"kind": ""}):
            self.assertEqual(member_role(own, rot), "backup", own)

    def test_every_kind_of_start(self):
        """Every kind the web tool knows (triggers.json): the same start as the rotation's is a backup; another kind is
        "own"; the same kind of timing with other numbers is a backup; a list that names something else, or less, is
        "particular", an empty list ("any") where the rotation names some is a backup (wider)."""
        self.assertGreaterEqual(len(KINDS), 20)
        for td in KINDS:
            kind = td["kind"]
            rot = base_trigger(td)
            with self.subTest(kind=kind):
                self.assertEqual(member_role(dict(rot), rot), "backup")
                other = next(k for k in KINDS if k["kind"] != kind)
                self.assertEqual(member_role(base_trigger(other), rot), "own")
                self.assertEqual(member_role(rot, base_trigger(other)), "own")
                for fd in td.get("fields", []):
                    changed = dict(rot, **{fd["name"]: sample(fd, 1)})
                    if kind in convs.TIMING_KINDS:
                        want = "backup"                     # the numbers are the rotation's
                    elif fd["type"] in LIST_TYPES or fd["type"] == "bool" or kind in ("near_point", "in_cutscene"):
                        want = "particular"           # (another moment of the cutscene)
                    else:                                    # interaction: the one choice there is, the same
                        want = "backup"
                    self.assertEqual(member_role(changed, rot), want, fd["name"])
                    if fd["type"] in LIST_TYPES:
                        # empty = any: wider than the rotation's list, so a backup
                        self.assertEqual(member_role(dict(rot, **{fd["name"]: []}), rot), "backup", fd["name"])
                        # one of the rotation's several: narrower
                        both = dict(rot, **{fd["name"]: sample(fd, 0) + sample(fd, 1)})
                        self.assertEqual(member_role(dict(rot), both), "particular", fd["name"])
                        # the rotation says any, the member names one: narrower
                        self.assertEqual(member_role(dict(rot), dict(rot, **{fd["name"]: []})), "particular", fd["name"])

    def test_kinds_without_fields_are_backups_when_the_same(self):
        for kind in ("combat_start", "combat_end", "inspect"):
            self.assertEqual(member_role({"kind": kind}, {"kind": kind}), "backup")

    def test_visione_memories_and_to_the_end(self):
        any_end = {"kind": "visione_memory", "memories": [], "toTheEnd": True}
        any_ = {"kind": "visione_memory", "memories": [], "toTheEnd": False}
        one = {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}
        self.assertEqual(member_role(one, any_end), "particular")            # one memory of any
        self.assertEqual(member_role(any_end, any_end), "backup")
        self.assertEqual(member_role(any_, any_end), "backup")               # wider: not to the end
        self.assertEqual(member_role(any_end, any_), "particular")           # to the end where the rotation says any
        self.assertEqual(member_role({"kind": "visione_memory"}, any_end), "backup")   # missing fields: any, no
        self.assertEqual(member_role(dict(one, memories=[MEM_A]), dict(one)), "backup")

    def test_lists_compare_as_sets(self):
        r = {"kind": "enter_region", "regions": [1, 2]}
        self.assertEqual(member_role({"kind": "enter_region", "regions": [2, 1]}, r), "backup")
        self.assertEqual(member_role({"kind": "enter_region", "regions": [2, 2, 1]}, r), "backup")
        self.assertEqual(member_role({"kind": "enter_region", "regions": [3]}, r), "particular")
        b = {"kind": "boss_defeated", "bosses": [{"boss": 5, "fight": "later"}]}
        self.assertEqual(member_role({"kind": "boss_defeated", "bosses": [{"fight": "later", "boss": 5}]}, b), "backup")
        self.assertEqual(member_role({"kind": "boss_defeated", "bosses": [{"boss": 5}]}, b), "particular")

    def test_quests_and_missions_each_count(self):
        r = {"kind": "quest_completed", "quests": [10], "missions": []}
        self.assertEqual(member_role({"kind": "quest_completed", "quests": [], "missions": [7]}, r), "particular")
        self.assertEqual(member_role({"kind": "quest_completed", "quests": [10], "missions": []}, r), "backup")
        self.assertEqual(member_role({"kind": "quest_started", "quests": [10], "missions": []}, r), "own")

    def test_a_spot_on_the_map(self):
        r = {"kind": "near_point", "x": 1, "y": 2, "z": 3, "radius": 30}
        self.assertEqual(member_role(dict(r), r), "backup")
        self.assertEqual(member_role(dict(r, x=1.0, radius=30.0), r), "backup")     # the same numbers
        for k in ("x", "y", "z", "radius"):
            self.assertEqual(member_role(dict(r, **{k: 99}), r), "particular", k)

    def test_timing_kinds_follow_the_rotation(self):
        self.assertEqual(member_role({"kind": "interval", "minMinutes": 1, "maxMinutes": 2},
                                     {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}), "backup")
        self.assertEqual(member_role({"kind": "idle", "afterMinutes": 3}, {"kind": "idle", "afterMinutes": 9}), "backup")
        self.assertEqual(member_role({"kind": "idle", "afterMinutes": 3},
                                     {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}), "own")

    def test_first_rotation_only(self):
        one = {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}
        any_mem = {"kind": "visione_memory", "memories": [], "toTheEnd": False}
        interval = {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}
        self.assertEqual(member_roles(one, [("r_a", interval), ("r_b", any_mem), ("r_c", any_mem)]),
                         [("r_a", "own", None), ("r_b", "backup", "r_a"), ("r_c", "backup", "r_a")])
        self.assertEqual(member_roles(one, [("r_a", one), ("r_b", any_mem)]),
                         [("r_a", "backup", None), ("r_b", "particular", None)])
        self.assertEqual(member_roles({"kind": "manual"}, [("r_a", interval)]), [("r_a", "backup", None)])


@unittest.skipUnless(NODE, "Node is not installed: the page's copy of the rule is checked in a browser instead")
class PageAgreesWithServer(unittest.TestCase):
    def cases(self):
        out = []
        for td in KINDS:
            rot = base_trigger(td)
            out.append((dict(rot), rot))
            for other in KINDS[:4]:
                out.append((base_trigger(other), rot))
            for fd in td.get("fields", []):
                out.append((dict(rot, **{fd["name"]: sample(fd, 1)}), rot))
                if fd["type"] in LIST_TYPES:
                    out.append((dict(rot, **{fd["name"]: []}), rot))
                    out.append((dict(rot), dict(rot, **{fd["name"]: []})))
                    out.append((dict(rot, **{fd["name"]: sample(fd, 1) + sample(fd, 0)}),
                                dict(rot, **{fd["name"]: sample(fd, 0) + sample(fd, 1)})))
        out += [({"kind": "manual"}, KINDS[0] and base_trigger(KINDS[0])), (None, {"kind": "combat_end"}),
                ({"kind": "near_point", "x": 1.0, "y": 2, "z": 3, "radius": 30}, {"kind": "near_point", "x": 1, "y": 2, "z": 3, "radius": 30}),
                ({"kind": "visione_memory"}, {"kind": "visione_memory", "memories": [], "toTheEnd": True}),
                ({"kind": "boss_defeated", "bosses": [{"fight": "later", "boss": 5}]}, {"kind": "boss_defeated", "bosses": [{"boss": 5, "fight": "later"}]})]
        return out

    def test_same_answers(self):
        cases = self.cases()
        chains = [(base_trigger(KINDS[i]), [(f"r_{j}", base_trigger(KINDS[(i + j) % len(KINDS)])) for j in range(4)])
                  for i in range(len(KINDS))]
        script = ("const L = require(" + json.dumps(os.path.join(WEB, "branchlogic.js")) + ");"
                  "const d = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "process.stdout.write(JSON.stringify({"
                  " roles: d.cases.map(([o, r]) => L.memberRole(o, r)),"
                  " chains: d.chains.map(([t, rs]) => L.memberRoles(t, rs.map(([id, tr]) => ({id, trigger: tr}))).map(x => [x.id, x.role, x.first])) }));")
        out = subprocess.run([NODE, "-e", script], input=json.dumps({"cases": cases, "chains": chains}),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        js = json.loads(out.stdout)
        self.assertEqual(js["roles"], [member_role(o, r) for o, r in cases])
        self.assertEqual(js["chains"], [[list(x) for x in member_roles(t, rs)] for t, rs in chains])
        self.assertEqual({r for r in js["roles"]}, {"backup", "particular", "own"})


ANY_MEMORY_TO_END = {"kind": "visione_memory", "memories": [], "toTheEnd": True}


class Written(Base):
    """What goes into conversations.json for each part (CONTRACT.md 6l)."""

    def setup_memories(self, a):
        part = a.store.create({"name": "For the cow", "steps": [HELLO], "chancePercent": 80, "repeat": {"mode": "once"},
                               "trigger": {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}})
        back = a.store.create({"name": "Any memory", "steps": [WHERE], "chancePercent": 50,
                               "repeat": {"mode": "limited", "times": 2, "cooldownMinutes": 3},
                               "trigger": dict(ANY_MEMORY_TO_END)})
        wide = a.store.create({"name": "Not to the end", "steps": [HELLO, WHERE],
                               "trigger": {"kind": "visione_memory", "memories": [], "toTheEnd": False}})
        hand = a.store.create({"name": "By hand", "steps": [WHERE, HELLO]})
        own = a.store.create({"name": "Oongka joins", "steps": [WHERE], "repeat": {"mode": "once"},
                              "trigger": {"kind": "companion_joined", "who": ["Oongka"]}})
        r1 = a.store.create_rotation(dict(ROAD, name="Memories", trigger=dict(ANY_MEMORY_TO_END)), members=[
            part["id"], back["id"], wide["id"], hand["id"], own["id"], dict(HELLO, type="line")])
        return part, back, wide, hand, own, r1

    def members_of(self, rid):
        return {g["name"]: g for g in self.game_file()["conversations"] if g.get("rotation") == rid}

    def test_each_part_as_the_plugin_reads_it(self):
        a = self.app()
        part, back, wide, hand, own, r1 = self.setup_memories(a)
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        m = self.members_of(r1["id"])
        # every member keeps the shape an older plugin reads (trigger "rotation" and its rotation), so it goes on as before
        for g in m.values():
            self.assertEqual((g["trigger"], g["rotation"]), ({"kind": "rotation"}, r1["id"]))
        # made for one memory of "any memory": first at its own moment, with its own start, chance and repeat
        g = m["For the cow"]
        self.assertEqual((g["rotationRole"], g["ownStart"]),
                         ("particular", {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}))
        self.assertEqual((g["chancePercent"], g["repeat"]), (80, {"mode": "once", "times": 1, "cooldownMinutes": 0}))
        # the same start as the rotation's, a wider one, by hand: backups, with their own chance and repeat
        for name in ("Any memory", "Not to the end", "By hand"):
            self.assertNotIn("rotationRole", m[name], name)
            self.assertNotIn("ownStart", m[name], name)
        self.assertEqual((m["Any memory"]["chancePercent"], m["Any memory"]["repeat"]),
                         (50, {"mode": "limited", "times": 2, "cooldownMinutes": 3}))
        # another kind of start: at its own moment
        g = m["Oongka joins"]
        self.assertEqual((g["rotationRole"], g["ownStart"], g["repeat"]["mode"]),
                         ("own", {"kind": "companion_joined", "who": ["Oongka"]}, "once"))
        # a single line has no rules of its own: 100 %, every time
        g = m["Kliff: Hello there."]
        self.assertEqual((g["chancePercent"], g["repeat"]["mode"]), (100, "always"))
        self.assertNotIn("rotationRole", g)
        # written once: no copy of its own outside the rotation, one entry in it
        f = self.game_file()
        self.assertEqual([g["rotation"] for g in f["conversations"] if g["name"] == "Oongka joins"], [r1["id"]])
        self.assertEqual([g.get("rotation") for g in f["conversations"] if g["name"] == "For the cow"], [r1["id"]])
        self.assertEqual(p["memberNotes"], [])
        self.assertEqual(a.game_file()[3]["roles"][r1["id"]],
                         {part["id"]: "particular", back["id"]: "backup", wide["id"]: "backup", hand["id"]: "backup",
                          own["id"]: "own"})

    def test_own_start_only_in_the_first_rotation(self):
        a = self.app()
        part, back, wide, hand, own, r1 = self.setup_memories(a)
        r2 = a.store.create_rotation(dict(ROAD, name="Road talk"), members=[part["id"], own["id"], hand["id"]])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        m2 = self.members_of(r2["id"])
        # in the second rotation both are backups (they already play at their own start through "Memories")
        for name in ("For the cow", "Oongka joins"):
            self.assertNotIn("rotationRole", m2[name], name)
            self.assertEqual(m2[name]["trigger"], {"kind": "rotation"})
        self.assertEqual(m2["For the cow"]["id"], convs.member_game_id(r2["id"], f"conversation:{part['id']}"))
        self.assertEqual(self.members_of(r1["id"])["For the cow"]["rotationRole"], "particular")
        notes = [(n["rotation"], n["id"]) for n in p["memberNotes"]]
        self.assertEqual(notes, [(r2["id"], part["id"]), (r2["id"], own["id"])])
        self.assertTrue(all("already plays at its own start through the rotation “Memories”" in n["note"]
                            for n in p["memberNotes"]))
        # the other order: "Road talk" first makes it "own" there and a backup in "Memories"
        a.store.delete_rotation(r1["id"], force=True)
        r1b = a.store.create_rotation(dict(ROAD, name="Memories again", trigger=dict(ANY_MEMORY_TO_END)), members=[part["id"]])
        p = a.publish(force=True)
        self.assertEqual(self.members_of(r2["id"])["For the cow"]["rotationRole"], "own")
        self.assertNotIn("rotationRole", self.members_of(r1b["id"])["For the cow"])
        self.assertEqual([n["rotation"] for n in p["memberNotes"]], [r1b["id"]])

    def test_rounds_and_priorities_are_for_the_backups(self):
        """A dialogue that plays at its own start takes no turn in the rotation's rounds, so its priority never makes it
        "play first in every round"."""
        a = self.app()
        part = a.store.create({"name": "For the cow", "steps": [HELLO], "priority": 5,
                               "trigger": {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}})
        back = a.store.create({"name": "Any memory", "steps": [WHERE], "trigger": dict(ANY_MEMORY_TO_END)})
        a.store.create_rotation(dict(ROAD, name="Memories", trigger=dict(ANY_MEMORY_TO_END), when={}),
                                members=[part["id"], back["id"]])
        p = a.publish(force=True)
        self.assertEqual(p["priorityWarnings"], [])
        # the same as a backup (its start by hand) does play first in every round
        a.store.update(part["id"], dict(a.store.get(part["id"]), trigger={"kind": "manual"}))
        p = a.publish(force=True)
        self.assertEqual([w["id"] for w in p["priorityWarnings"]], [part["id"]])

    def test_own_start_in_a_drawn_area_not_sent(self):
        a = self.app()
        night = a.library.create_pack("Night")
        area = a.store.create_area({"name": "Bend", "shape": "circle", "center": [5, 5], "radius": 20, "pack": night["id"]})
        c = a.store.create({"name": "At the bend", "steps": [HELLO], "trigger": {"kind": "enter_area", "areas": [area["id"]]}})
        r = a.store.create_rotation(dict(ROAD), members=[c["id"]])
        p = a.publish(force=True)
        g = self.members_of(r["id"])["At the bend"]
        self.assertEqual((g["rotationRole"], g["ownStart"]), ("own", {"kind": "enter_area", "areas": [area["id"]]}))
        a.library.set_on(night["id"], False)
        p = a.publish(force=True)
        self.assertNotIn("At the bend", self.members_of(r["id"]))
        self.assertIn("drawn area that is not sent to the game", " ".join(x["why"] for x in p["leftOut"] if x["id"] == c["id"]))


class LooseLines(unittest.TestCase):
    """A whole pack's row brings in its custom lines one by one, except a line some dialogue says: of the same pack (web
    tool 0.6.4) or of any other (web tool 0.8.0), also inside a branch. A line on its own row stays."""
    CONVS = {
        "c_rain": {"id": "c_rain", "pack": "barks", "when": {"weatherIs": ["rainy"]},
                   "steps": [{"lineKey": "u_rain", "soundFormat": 1, "voice": "cdb_kliff"}]},
        "c_branch": {"id": "c_branch", "pack": "barks", "steps": [
            {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"},
            {"type": "branch", "branches": [{"if": {"present": ["Oongka"]}, "steps": [
                {"lineKey": "u_deep", "soundFormat": 1, "voice": "cdb_kliff"}]}], "else": {"steps": []}}]},
    }
    PACKS = {"weather": {"conversations": [], "lines": ["u_rain", "u_deep", "u_free"]},
             "barks": {"conversations": ["c_rain", "c_branch"], "lines": []}}

    def plays(self, members):
        plays, _ = convs.expand_rotations([{"id": "r_t", "members": members}], self.CONVS, self.PACKS)
        return [(x["kind"], x["member"].get("id") or x["member"].get("lineKey")) for x in plays]

    def test_a_line_said_by_a_dialogue_of_another_pack(self):
        got = self.plays([{"type": "pack", "id": "weather"}])
        self.assertNotIn(("line", "u_rain"), got)
        self.assertIn(("line", "u_free"), got)

    def test_a_line_said_inside_a_branch(self):
        self.assertNotIn(("line", "u_deep"), self.plays([{"type": "pack", "id": "weather"}]))
        self.assertEqual(convs.said_line_keys(self.CONVS.values()),
                         {"custom:u_rain", "custom:u_deep", "line:unique_kliff:aidialogstringinfo_hello_00001"})

    def test_both_packs_in_one_rotation(self):
        got = self.plays([{"type": "pack", "id": "weather"}, {"type": "pack", "id": "barks"}])
        self.assertEqual(got, [("line", "u_free"), ("conversation", "c_rain"), ("conversation", "c_branch")])

    def test_a_line_on_its_own_row_stays(self):
        got = self.plays([{"type": "pack", "id": "weather"}, {"type": "line", "lineKey": "u_rain", "custom": True}])
        self.assertEqual(got.count(("line", "u_rain")), 1)

    def test_a_dialogue_not_sent_does_not_hold_its_line_back(self):
        # what the game is sent decides: without the dialogue (its pack switched off), the line comes in by itself
        plays, _ = convs.expand_rotations([{"id": "r_t", "members": [{"type": "pack", "id": "weather"}]}], {},
                                          {"weather": self.PACKS["weather"]})
        self.assertEqual([x["member"]["lineKey"] for x in plays], ["u_rain", "u_deep", "u_free"])


class LooseLinesInTheGameFile(Base):
    def test_tom_s_case(self):
        """The custom line "Quite the rain today" lives in one pack and is said by a dialogue of another pack ("only if it
        rains"); a rotation holds both packs. Before, the game got a bare copy of the line, which played in dry weather."""
        a = self.app()
        weather, barks = a.library.create_pack("Weather"), a.library.create_pack("Barks")
        line = a.recordings.store.add(wav(), "rain.wav", speaker="Kliff", caption="Quite the rain today", pack=weather["id"])
        free = a.recordings.store.add(wav(), "free.wav", speaker="Kliff", caption="Hmm.", pack=weather["id"])
        c = a.store.create({"name": "Rain talk", "pack": barks["id"], "steps": [rm.step_for(line, "eng")],
                            "when": {"weatherIs": ["rainy"]}})
        r = a.store.create_rotation(dict(ROAD, name="Random barks"), members=[
            {"type": "pack", "id": weather["id"], "ownWhen": True}, {"type": "pack", "id": barks["id"], "ownWhen": True}])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        ids = [g["id"] for g in self.game_file()["conversations"] if g.get("rotation") == r["id"]]
        bare = convs.member_game_id(r["id"], "custom:" + line["lineKey"])
        self.assertNotIn(bare, ids)
        self.assertIn(convs.member_game_id(r["id"], "custom:" + free["lineKey"]), ids)
        g = next(g for g in self.game_file()["conversations"] if g["id"] == c["id"])
        self.assertEqual(g["when"], {"weatherIs": ["rainy"]})          # it plays only through its dialogue, in rain
        # the dialogue's pack switched off: the line comes in by itself again (nothing else says it)
        a.library.set_on(barks["id"], False)
        a.publish(force=True)
        self.assertIn(bare, [g["id"] for g in self.game_file()["conversations"]])


DATA = os.path.join(STUDIO, "data")
# the author's rotations as they were on 2026-11-30 (CONTRACT.md 6l): (rotation, dialogue, part). Each is checked only while
# the dialogue's and the rotation's starts are still the ones they had then (FINGERPRINT), so a later change of his data
# skips that line instead of failing.
ROTATIONS = [("r_7378ea", "c_9792", "particular"), ("r_7378ea", "c_5c98", "particular"), ("r_7378ea", "c_e4f1", "particular"),
       ("r_7378ea", "c_a82c", "particular"), ("r_7378ea", "c_4457", "backup"), ("r_7378ea", "c_b84b", "backup"),
       ("r_7378ea", "c_80f0", "backup"), ("r_7378ea", "c_75f6", "backup"),
       ("r_d48494", "c_c6ac", "particular"), ("r_d48494", "c_7ced", "particular"), ("r_d48494", "c_d46e", "particular"),
       ("r_d48494", "c_8987", "backup"),
       ("r_a47ecf", "c_1296", "own"), ("r_a47ecf", "c_dd43", "own"), ("r_a47ecf", "c_3749", "backup"),
       ("r_a47ecf", "c_2a43", "backup"), ("r_a47ecf", "c_faa4", "backup"), ("r_a47ecf", "c_c6be", "backup"),
       ("r_a47ecf", "c_4e36", "backup"), ("r_a47ecf", "c_0a4d", "backup"),
       ("r_618bca", "c_57b5", "own"), ("r_618bca", "c_64e3", "backup"),
       ("r_f3273f", "c_b2bc", "own"), ("r_f3273f", "c_cfcf", "backup"), ("r_f3273f", "c_7fc3", "backup"),
       ("r_f3273f", "c_8073", "backup"),
       ("r_60ab3d", "c_54ae", "backup"), ("r_bb885f", "c_890d", "backup")]
FINGERPRINT = {
    "r_7378ea": {"kind": "visione_memory", "memories": [], "toTheEnd": True},
    "r_d48494": {"kind": "knowledge_learned", "knowledge": []},
    "r_a47ecf": "interval", "r_618bca": "interval", "r_f3273f": "interval", "r_60ab3d": {"kind": "combat_end"},
    "r_bb885f": "in_combat",
    "c_9792": "visione_memory", "c_5c98": "visione_memory", "c_e4f1": "visione_memory", "c_a82c": "visione_memory",
    "c_4457": {"kind": "visione_memory", "memories": [], "toTheEnd": True},
    "c_b84b": {"kind": "visione_memory", "memories": [], "toTheEnd": False},
    "c_80f0": {"kind": "visione_memory", "memories": [], "toTheEnd": False}, "c_75f6": {"kind": "manual"},
    "c_c6ac": "knowledge_learned", "c_7ced": "knowledge_learned", "c_d46e": "knowledge_learned",
    "c_8987": {"kind": "knowledge_learned", "knowledge": []},
    "c_1296": "companion_joined", "c_dd43": "enter_region", "c_3749": "interval", "c_2a43": "interval", "c_faa4": "interval",
    "c_c6be": "interval", "c_4e36": "interval", "c_0a4d": {"kind": "manual"}, "c_57b5": "companion_left",
    "c_64e3": {"kind": "manual"}, "c_b2bc": "idle", "c_cfcf": "interval", "c_7fc3": "interval", "c_8073": {"kind": "manual"},
    "c_54ae": {"kind": "combat_end"}, "c_890d": "in_combat"}
# the loose lines of the pack kliff_weather that dialogues of kliff_quick_barks say (the bare copies that played anywhere)
TOM_DROPPED = [("r_f3273f", "u2705f16f", "c_8073"), ("r_f3273f", "ud315b48d", "c_7fc3")]


def _same_start(want, got):
    if isinstance(want, str):
        return (got or {}).get("kind") == want
    return {k: v for k, v in (got or {}).items()} == want


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "packs")), "no studio\\data\\packs here")
class TomsData(unittest.TestCase):
    """the author's rotations, exported from a copy of his pack files (read only: nothing in studio\\data is written)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        data = os.path.join(cls.tmp.name, "data")
        os.makedirs(os.path.join(data, "packs"))
        for pid in os.listdir(os.path.join(DATA, "packs")):
            src = os.path.join(DATA, "packs", pid, "pack.json")
            if os.path.isfile(src):
                os.makedirs(os.path.join(data, "packs", pid))
                shutil.copy2(src, os.path.join(data, "packs", pid, "pack.json"))
        for name in ("library.json", "catalog.db"):
            if os.path.isfile(os.path.join(DATA, name)):
                shutil.copy2(os.path.join(DATA, name), os.path.join(data, name))
        settings_mod.save(data, dict(settings_mod.DEFAULTS, autoSaveToGame=False,
                                     bridgeDir=os.path.join(cls.tmp.name, "bridge", "CDBanter"),
                                     packsDir=os.path.join(cls.tmp.name, "modpacks"), gameDir=cls.tmp.name))
        cls.app = App(data, db_path=os.path.join(cls.tmp.name, "no-line-database.db"),
                      keys_folder=os.path.join(cls.tmp.name, "keys"))
        cls.convs, _areas, cls.rots, cls.rep = cls.app.game_file(2)
        stored, _a, rots = cls.app.store.everything()
        cls.starts = dict({c["id"]: c.get("trigger") for c in stored}, **{r["id"]: r.get("trigger") for r in rots})

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        cls.app.catalog.close()
        cls.tmp.cleanup()

    def test_the_parts(self):
        checked = 0
        for rid, cid, want in ROTATIONS:
            with self.subTest(rotation=rid, dialogue=cid):
                if not (_same_start(FINGERPRINT[rid], self.starts.get(rid)) and _same_start(FINGERPRINT[cid], self.starts.get(cid))):
                    continue        # his data changed since: nothing to compare
                ids = (cid, convs.member_game_id(rid, "conversation:" + cid))     # its own id, or the id of a further copy
                got = [g for g in self.convs if g.get("rotation") == rid and g["id"] in ids]
                self.assertTrue(got, "not written")
                self.assertEqual(got[0].get("rotationRole", "backup"), want)
                if want != "backup":
                    self.assertEqual(got[0]["ownStart"]["kind"], self.starts[cid]["kind"])
                checked += 1
        self.assertGreater(checked, 0)

    def test_the_bare_copies_are_gone(self):
        ids = {g["id"] for g in self.convs}
        for rid, key, cid in TOM_DROPPED:
            if cid not in self.starts or rid not in self.starts:
                continue
            self.assertNotIn(convs.member_game_id(rid, "custom:" + key), ids, key)

    def test_older_plugin_shape(self):
        for g in self.convs:
            if g.get("rotation"):
                self.assertEqual(g["trigger"], {"kind": "rotation"})


if __name__ == "__main__":
    unittest.main()
