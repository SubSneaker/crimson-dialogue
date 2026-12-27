"""Scripts are private, revision checked and never call the voice generator. Each has the game's context, rules in a
dialogue's own form (checked like a dialogue's) and a picked take per line."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock
from pathlib import Path

import convs
from outlaws import OutlawScripts, default_rules, MOMENTS

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fake_catalog(path, seeds):
    """The tables and columns outlaws.py reads, for every outlaw: notice, mission, quest, steps."""
    db = sqlite3.connect(path)
    db.execute("create table knowledge (key integer primary key, description text)")
    db.execute("create table missions (key integer primary key, en text, quest integer, parent integer, step_index integer, todo text, after text)")
    db.execute("create table quests (key integer primary key, en text)")
    db.execute("insert into quests values (9, 'Outlaws in Testland')")
    step = 4000000000
    for s in seeds:
        she = s["name"] in ("Sigrid", "Nabila")
        db.execute("insert into knowledge values (?, ?)", (int(s["id"]), (
            f"Age: Late 30s\nRace: Human\nBuild: Bulky\nBounty: \nLast Seen: {s['place']}\n\n{s['name']} is sought for things. "
            f"The bounty will be paid to any who capture this thief and deliver {'her' if she else 'him'} to the constabulary."
            "\n\n— Test Constabulary")))
        db.execute("insert into missions values (?, ?, 9, null, null, 'A notice is up.', ?)",
                   (s["mission"], s["quest"], f"The outlaw {s['name']} has been handed over to the guards."))
        if s["name"] == "Ulzok":
            continue        # like the game: a notice without steps of its own
        for i, name in enumerate(["Read the bounty notice", "Apprehend the outlaw", "Turn in the outlaw"]):
            step += 1
            db.execute("insert into missions values (?, ?, 9, ?, ?, '', '')", (step, name, s["mission"], i))
    db.commit()
    db.close()


class Scripts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "data"
        self.folder.mkdir()
        self.seeds = json.loads(Path(HERE, "outlaws.json").read_text(encoding="utf-8"))
        self.catalog = Path(tmp.name) / "catalog.db"
        fake_catalog(str(self.catalog), self.seeds)
        self.scripts = OutlawScripts(self.folder, ValueError, catalog_path=self.catalog)
        self.voice = Mock()
        self.voice.takes.return_value = {"items": [{"forUse": "another"}, {"forUse": "outlaw:1:1"}]}

    def item(self, name, scripts=None):
        return next(x for x in (scripts or self.scripts).listing(self.voice)["items"] if x["name"] == name)

    def test_roster(self):
        d = self.scripts.listing(self.voice)
        self.assertEqual(len({r["name"] for r in d["items"]}), 58)
        self.assertEqual(sum(len(r["lines"]) for r in d["items"]), 93)
        self.assertEqual(len(d["takes"]), 1)
        self.assertEqual(list(self.folder.iterdir()), [])
        for r in d["items"]:
            self.assertTrue(r["place"] and r["crime"] and r["quest"] and r["why"])
            speakers = {l["speaker"] for l in r["lines"]}
            spoken = " ".join(l["text"] for l in r["lines"]).lower()
            self.assertIn(r["name"].lower(), spoken, r["name"])
            if r["moment"] == "after":
                self.assertGreaterEqual(len(speakers), 2, r["name"])
            else:
                self.assertEqual(speakers, {"Kliff"}, r["name"])
            self.scripts.save(r["id"], r)
        self.voice.generate.assert_not_called()

    def test_context_from_the_catalogue(self):
        r = self.item("Wolfe")
        ctx = r["context"]
        self.assertIn("Wolfe is sought", ctx["notice"]["text"])
        self.assertEqual(ctx["notice"]["by"], "Test Constabulary")
        self.assertEqual(ctx["notice"]["lastSeen"], "Volstein Ruins")
        self.assertEqual(ctx["notice"]["looks"], "Late 30s · Human · Bulky build")
        self.assertEqual(ctx["group"], "Outlaws in Testland")
        self.assertEqual([s["name"] for s in ctx["steps"]], ["Read the bounty notice", "Apprehend the outlaw", "Turn in the outlaw"])
        self.assertEqual(ctx["pronoun"], "him")
        self.assertEqual(self.item("Sigrid")["context"]["pronoun"], "her")
        self.assertIn("handed over", ctx["ending"])
        # no catalogue: the page still works, without context
        bare = OutlawScripts(self.folder, ValueError, catalog_path=Path(self.folder, "none.db"))
        self.assertEqual(self.item("Wolfe", bare)["context"], {})

    def test_suggested_rules_per_moment(self):
        r = self.item("Wolfe")
        read_step = r["context"]["steps"][0]["key"]
        p = r["presets"]
        self.assertEqual(set(p), set(MOMENTS))
        self.assertEqual(p["notice"]["trigger"], {"kind": "quest_completed", "quests": [], "missions": [read_step]})
        self.assertEqual(p["pickup"]["trigger"], {"kind": "bounty_pickup"})
        # in their saved form: the default distance (10 m) is not written
        self.assertEqual(p["pickup"]["when"], {"missionsActive": [r["mission"]], "bountyCarry": "player"})
        self.assertEqual(p["load"]["when"]["bountyCarry"], "mount")
        self.assertEqual(p["ride"]["trigger"]["kind"], "interval")
        self.assertEqual(p["ride"]["when"]["combat"], "calm")
        self.assertEqual(p["handover"]["trigger"], {"kind": "quest_completed", "quests": [], "missions": [r["mission"]]})
        self.assertEqual(p["after"]["trigger"], {"kind": "interval", "minMinutes": 5, "maxMinutes": 15})
        self.assertEqual(p["after"]["when"], {"missionsDone": [r["mission"]], "combat": "calm"})
        self.assertEqual(r["rules"], p["load"])         # Wolfe's script is for loading the mount
        # a notice without the step "Read the bounty notice" starts with its quest part
        u = self.item("Ulzok")
        self.assertEqual(u["presets"]["notice"]["trigger"], {"kind": "quest_started", "quests": [], "missions": [u["mission"]]})
        # every suggestion is a valid start and set of conditions for a dialogue
        spec = convs.load_spec(os.path.join(HERE, "triggers.json"))
        for seed in self.seeds:
            for m in MOMENTS:
                rules = default_rules(seed, m, {"readStep": 4000000001})
                errs = {}
                convs._clean_trigger(rules["trigger"], spec, errs, "trigger")
                convs._clean_when(rules["when"], spec, errs, "when")
                self.assertEqual(errs, {}, (seed["name"], m))

    def test_edit_is_private(self):
        r = self.item("Wolfe")
        rules = json.loads(json.dumps(r["rules"]))
        rules["when"]["bountyMaxDistance"] = 30
        rules["when"]["present"] = ["Oongka"]
        rules["repeat"] = {"mode": "limited", "times": 3}
        r = dict(r, reviewed=True, rules=rules, lines=[dict(r["lines"][0], text="New words.", take="tk_c5faaafe5191")])
        saved = self.scripts.save(r["id"], r)
        self.assertEqual(saved["revision"], 1)
        with self.assertRaisesRegex(ValueError, "another window"):
            self.scripts.save(r["id"], r)
        read = self.item("Wolfe", OutlawScripts(self.folder, ValueError, catalog_path=self.catalog))
        self.assertEqual((read["reviewed"], read["lines"][0]["text"], read["lines"][0]["take"]), (True, "New words.", "tk_c5faaafe5191"))
        self.assertEqual(read["rules"]["when"], {"present": ["Oongka"], "missionsActive": [r["mission"]], "bountyCarry": "mount", "bountyMaxDistance": 30})
        self.assertEqual(read["rules"]["repeat"], {"mode": "limited", "times": 3, "cooldownMinutes": 0})
        self.assertNotEqual(read["original"]["lines"], read["lines"])
        self.assertEqual([p.name for p in self.folder.iterdir()], ["outlaw-drafts.json"])
        # unpicking a take leaves no take on the line
        self.scripts.save(r["id"], dict(read, lines=[dict(read["lines"][0], take=None)]))
        self.assertNotIn("take", self.item("Wolfe")["lines"][0])
        self.voice.generate.assert_not_called()

    def test_multiple_scripts_and_full_dialogue_rules(self):
        r = self.item("Wolfe")
        s1 = dict(r["scripts"][0])
        s2 = {
            "id": "s_extra",
            "moment": "after",
            "reviewed": True,
            "notes": "Later on the road",
            "pack": "oongka_kliff_convos",
            "lines": [
                {"id": "l_a", "speaker": "Damian", "text": "Wolfe still smelled from ten paces."},
                {"id": "l_b", "speaker": "Kliff", "text": "Try carrying him."},
            ],
            "rules": {
                "trigger": {"kind": "interval", "minMinutes": 5, "maxMinutes": 15},
                "extraTriggers": [{"kind": "idle", "afterMinutes": 8}],
                "when": {
                    "missionsDone": [r["mission"]],
                    "absent": ["Oongka"],
                    "playingAs": ["Kliff"],
                    "combat": "calm",
                    "vars": [{"var": "wolf_talked", "is": "unset"}],
                },
                "repeat": {"mode": "limited", "times": 2, "cooldownMinutes": 10},
                "chancePercent": 60,
                "priority": 5,
                "do": [{"set": "wolf_talked", "to": True}],
            },
        }
        saved = self.scripts.save(r["id"], {"revision": r["revision"], "scripts": [s1, s2]})
        self.assertEqual(saved["revision"], 1)
        read = self.item("Wolfe", OutlawScripts(self.folder, ValueError, catalog_path=self.catalog))
        self.assertEqual(len(read["scripts"]), 2)
        self.assertEqual(read["scripts"][1]["pack"], "oongka_kliff_convos")
        self.assertEqual(read["scripts"][1]["rules"]["chancePercent"], 60)
        self.assertEqual(read["scripts"][1]["rules"]["priority"], 5)
        self.assertEqual(read["scripts"][1]["rules"]["extraTriggers"], [{"kind": "idle", "afterMinutes": 8}])
        self.assertEqual(read["scripts"][1]["rules"]["when"]["absent"], ["Oongka"])
        self.assertEqual(read["scripts"][1]["rules"]["do"], [{"set": "wolf_talked", "to": True}])
        # duplicate line ids across scripts of the same outlaw are rejected
        bad_s2 = dict(s2, lines=[dict(s1["lines"][0])])
        with self.assertRaises(ValueError):
            self.scripts.save(r["id"], {"revision": 1, "scripts": [s1, bad_s2]})

    def test_draft_from_before_rules(self):
        """A draft saved by the first version of the page (a distance, no rules) gets its moment's rules with that
        distance, and a page of that version can still save."""
        r = self.item("Wolfe")
        self.scripts.path.write_text(json.dumps({r["id"]: {"revision": 2, "moment": "load", "distance": 25, "reviewed": False,
                                                           "notes": "", "lines": r["lines"]}}), encoding="utf-8")
        read = self.item("Wolfe")
        self.assertEqual(read["rules"]["when"]["bountyMaxDistance"], 25)
        self.assertNotIn("distance", read)
        old_page = {k: read[k] for k in ("revision", "moment", "notes", "lines", "reviewed")}
        self.scripts.save(r["id"], dict(old_page, distance=40))
        self.assertEqual(self.item("Wolfe")["rules"]["when"]["bountyMaxDistance"], 40)

    def test_rejects_bad_drafts(self):
        r = self.scripts.listing(self.voice)["items"][0]
        for bad in [{"lines": []}, {"lines": [r["lines"][0]] * 2},
                    {"lines": [dict(r["lines"][0], speaker="Unknown")]}, {"moment": "yesterday"},
                    {"lines": [dict(r["lines"][0], take="../../etc")]},
                    {"rules": None}, {"rules": {"trigger": {"kind": "nope"}, "when": {}}},
                    {"rules": {"trigger": {"kind": "rotation"}, "when": {}}},
                    {"rules": dict(r["rules"], when={"bountyCarry": "flying"})},
                    {"rules": dict(r["rules"], when={"present": ["Nobody"]})},
                    {"rules": dict(r["rules"], repeat={"mode": "sometimes"})},
                    {"rules": dict(r["rules"], repeat={"mode": "limited", "times": 0})}]:
            with self.assertRaises(ValueError, msg=bad):
                self.scripts.save(r["id"], dict(r, **bad))
        self.assertFalse(self.scripts.path.exists())


if __name__ == "__main__":
    unittest.main()
