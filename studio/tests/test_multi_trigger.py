"""Web tool 0.8.3 / plugin 0.9.2 (CONTRACT.md 6n): multiple starts on one dialogue.
Checked here:
- convs.clean validation (2..8 starts, >8 refused, manual/rotation primary or extra refused, error keys extraTriggers.<i>.<field>)
- area references and area deletion (dropping an empty extra area start, promoting an extra start when primary loses its last area)
- trigger-local boss prerequisites (requireMissionsDone / requireQuestsDone on lowered boss_defeated when multi-start vs shared when)
- member_role_multi / member_roles parity between Python (convs.py) and JS (web/branchlogic.js under Node)
- rotation member game_file export (extraOwnStarts, alsoBackup, missing drawn area in extra start)
- PlacesApi.where() OR-union across multiple starts
- banter.py Dialogue.also() fluent builder & Rotation staying single-start
- bridge.py test_trigger triggerIndex (omitted at 0, gated on 'multi_trigger' at 1..7, invalid refused)
- Catalog.warnings() scanning extraTriggers.<i>.*
Temporary folders only."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

import banter
import convs
import fixture  # noqa: F401
from bridge import Bridge
from catalog import Catalog
from catfixture import build_catalog
from convs import MAX_TRIGGERS, ValidationError, bosses_for_plugin, conv_triggers, member_role_multi, member_roles
from regionmap import PlacesApi
from test_bosses import REAPERS, REAPER_STEPS
from test_bridge import FakePlugin
from test_packs import Base, HELLO, WHERE
from test_places import HAVE_NUMPY, write_made_up

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
WEB = os.path.join(STUDIO, "web")
SPEC = convs.load_spec(os.path.join(STUDIO, "triggers.json"))
NODE = shutil.which("node")

MEM_A = "cd_seq_memory_cow_0001"
MEM_B = "cd_seq_memory_goat_0001"


def clean_ok(**kw):
    return convs.clean(dict({"id": "c_mt", "name": "Multi", "steps": [HELLO]}, **kw), SPEC)


def clean_errs(**kw):
    try:
        convs.clean(dict({"id": "c_mt", "name": "Multi", "steps": [HELLO]}, **kw), SPEC)
    except ValidationError as ex:
        return ex.errors
    raise AssertionError("expected ValidationError")


class Validation(unittest.TestCase):
    def test_extra_triggers_empty_omitted_and_up_to_max(self):
        c0 = clean_ok(trigger={"kind": "combat_start"}, extraTriggers=[])
        self.assertNotIn("extraTriggers", c0)
        self.assertEqual(conv_triggers(c0), [{"kind": "combat_start"}])

        extras = [{"kind": "enter_region", "regions": [1100 + i]} for i in range(MAX_TRIGGERS - 1)]
        c_max = clean_ok(trigger={"kind": "combat_start"}, extraTriggers=extras)
        self.assertEqual(len(c_max["extraTriggers"]), MAX_TRIGGERS - 1)
        self.assertEqual(len(conv_triggers(c_max)), MAX_TRIGGERS)

        e_over = clean_errs(trigger={"kind": "combat_start"}, extraTriggers=extras + [{"kind": "combat_end"}])
        self.assertIn("extraTriggers", e_over)

    def test_manual_and_rotation_refused_with_extra_triggers(self):
        e_prim = clean_errs(trigger={"kind": "manual"}, extraTriggers=[{"kind": "combat_start"}])
        self.assertIn("extraTriggers", e_prim)

        e_rot = clean_errs(trigger={"kind": "rotation"}, extraTriggers=[{"kind": "combat_start"}])
        self.assertIn("extraTriggers", e_rot)

        e_ex_m = clean_errs(trigger={"kind": "combat_start"}, extraTriggers=[{"kind": "manual"}])
        self.assertIn("extraTriggers.0.kind", e_ex_m)

        e_ex_r = clean_errs(trigger={"kind": "combat_start"}, extraTriggers=[{"kind": "rotation"}])
        self.assertIn("extraTriggers.0.kind", e_ex_r)

    def test_extra_trigger_field_errors_prefixed_by_index(self):
        e = clean_errs(
            trigger={"kind": "combat_start"},
            extraTriggers=[
                {"kind": "combat_end"},
                {"kind": "interval", "minMinutes": 20, "maxMinutes": 5},
            ],
        )
        self.assertIn("extraTriggers.1.maxMinutes", e)

        e_not_list = clean_errs(trigger={"kind": "combat_start"}, extraTriggers={"kind": "combat_end"})
        self.assertIn("extraTriggers", e_not_list)


class AreaDeletion(Base):
    def _mk_area(self, app, name):
        return app.store.create_area({
            "name": name,
            "shape": "circle",
            "center": [10, -10],
            "radius": 25,
        })

    def test_deleting_last_area_in_extra_drops_only_that_start(self):
        a = self.app()
        a1 = self._mk_area(a, "Area One")
        a2 = self._mk_area(a, "Area Two")
        c = a.store.create({
            "name": "Two area starts",
            "steps": [HELLO],
            "trigger": {"kind": "enter_area", "areas": [a1["id"]]},
            "extraTriggers": [{"kind": "enter_area", "areas": [a2["id"]]}],
        })
        self.assertEqual(set(convs.area_refs(c)), {a1["id"], a2["id"]})
        no_force = a.store.delete_area(a2["id"])
        self.assertFalse(no_force["deleted"])
        self.assertTrue(any(u["id"] == c["id"] for u in no_force["usedBy"]))
        res = a.store.delete_area(a2["id"], force=True)
        self.assertTrue(res["deleted"])
        self.assertEqual(res["lostStart"], [])
        after = a.store.get(c["id"])
        self.assertEqual(after["trigger"], {"kind": "enter_area", "areas": [a1["id"]]})
        self.assertNotIn("extraTriggers", after)

    def test_deleting_last_area_in_primary_promotes_first_extra(self):
        a = self.app()
        a1 = self._mk_area(a, "Area One")
        c = a.store.create({
            "name": "Area or combat",
            "steps": [HELLO],
            "trigger": {"kind": "enter_area", "areas": [a1["id"]]},
            "extraTriggers": [{"kind": "combat_start"}, {"kind": "combat_end"}],
        })
        res = a.store.delete_area(a1["id"], force=True)
        self.assertTrue(res["deleted"])
        self.assertEqual(res["lostStart"], [])
        after = a.store.get(c["id"])
        self.assertEqual(after["trigger"], {"kind": "combat_start"})
        self.assertEqual(after["extraTriggers"], [{"kind": "combat_end"}])

    def test_deleting_last_area_when_single_start_falls_back_to_manual(self):
        a = self.app()
        a1 = self._mk_area(a, "Area One")
        c = a.store.create({
            "name": "Single area",
            "steps": [HELLO],
            "trigger": {"kind": "enter_area", "areas": [a1["id"]]},
        })
        res = a.store.delete_area(a1["id"], force=True)
        self.assertTrue(res["deleted"])
        self.assertEqual(len(res["lostStart"]), 1)
        after = a.store.get(c["id"])
        self.assertEqual(after["trigger"], {"kind": "manual"})


class BossTriggerLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, db)
        cls.cat = Catalog(db)
        cls.bosses = cls.cat.boss_map()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_trigger_local_puts_prerequisites_on_trigger_not_shared_when(self):
        # REAPERS "all" completes on any of the 3 reaper steps AND requires all 3 done.
        trig = {"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "all"}]}
        # Single-start (trigger_local=False): prerequisites go to shared `when`
        w_single, t_single = bosses_for_plugin({}, trig, self.bosses, trigger_local=False)
        self.assertEqual(w_single.get("missionsDone"), REAPER_STEPS)
        self.assertNotIn("requireMissionsDone", t_single)
        self.assertEqual(t_single["kind"], "quest_completed")

        # Multi-start (trigger_local=True): prerequisites stay local to the trigger
        w_multi, t_multi = bosses_for_plugin({}, trig, self.bosses, trigger_local=True)
        self.assertEqual(w_multi, {})
        self.assertEqual(t_multi["kind"], "quest_completed")
        self.assertEqual(t_multi["missions"], REAPER_STEPS)
        self.assertEqual(t_multi["requireMissionsDone"], REAPER_STEPS)

    def test_catalog_warnings_scan_extra_triggers(self):
        c = {
            "id": "c_warn",
            "name": "Warn test",
            "trigger": {"kind": "combat_start"},
            "extraTriggers": [
                {"kind": "enter_region", "regions": [999999]},
                {"kind": "quest_completed", "quests": [888888], "missions": []},
            ],
            "when": {},
        }
        ws = self.cat.warnings(c)
        fields = {w["field"] for w in ws}
        self.assertIn("extraTriggers.0.regions", fields)
        self.assertIn("extraTriggers.1.quests", fields)


class RoleParity(unittest.TestCase):
    def _js_roles(self, cases):
        if not NODE:
            self.skipTest("Node not installed")
        js_path = os.path.join(WEB, "branchlogic.js").replace("\\", "/")
        script = (
            f"const bl = require({json.dumps(js_path)});\n"
            f"const cases = {json.dumps(cases)};\n"
            "const out = cases.map(c => ({\n"
            "  multi: bl.memberRoleMulti(c.trigs, c.rot),\n"
            "  roles: bl.memberRoles(c.trigs, c.rots.map(([id, trigger]) => ({ id, trigger }))),\n"
            "}));\n"
            "console.log(JSON.stringify(out));\n"
        )
        res = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
        return json.loads(res.stdout)

    def test_python_and_js_agree_on_multi_start_roles(self):
        rot_vis = {"kind": "visione_memory", "memories": [], "toTheEnd": True}
        rot_int = {"kind": "interval", "minMinutes": 5, "maxMinutes": 10}
        t_part = {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False}
        t_part2 = {"kind": "visione_memory", "memories": [MEM_B], "toTheEnd": False}
        t_bk = {"kind": "visione_memory", "memories": [], "toTheEnd": True}
        t_own = {"kind": "combat_start"}
        t_int = {"kind": "interval", "minMinutes": 1, "maxMinutes": 2}

        cases = [
            # [particular, own] -> role=particular, alsoBackup=False, 2 ownStarts
            {"trigs": [t_part, t_own], "rot": rot_vis, "rots": [["r1", rot_vis], ["r2", rot_int]]},
            # [particular, backup] -> role=particular, alsoBackup=True
            {"trigs": [t_part, t_bk], "rot": rot_vis, "rots": [["r1", rot_vis]]},
            # [backup, own] -> role=own, alsoBackup=True
            {"trigs": [t_bk, t_own], "rot": rot_vis, "rots": [["r1", rot_vis]]},
            # [backup, backup] -> role=backup, alsoBackup=False
            {"trigs": [t_bk, {"kind": "visione_memory", "memories": [], "toTheEnd": False}], "rot": rot_vis, "rots": [["r1", rot_vis]]},
            # [particular, particular, backup] -> role=particular, alsoBackup=True, 2 ownStarts
            {"trigs": [t_part, t_part2, t_bk], "rot": rot_vis, "rots": [["r1", rot_vis], ["r2", rot_vis]]},
            # [interval, combat_start] against interval rot -> role=own, alsoBackup=True
            {"trigs": [t_int, t_own], "rot": rot_int, "rots": [["r1", rot_int], ["r2", rot_vis]]},
        ]
        js_out = self._js_roles(cases)
        for idx, (c, j) in enumerate(zip(cases, js_out)):
            with self.subTest(case=idx):
                pm = member_role_multi(c["trigs"], c["rot"])
                jm = j["multi"]
                self.assertEqual(pm["role"], jm["role"])
                self.assertEqual(pm["alsoBackup"], jm["alsoBackup"])
                self.assertEqual(len(pm["ownStarts"]), len(jm["ownStarts"]))
                self.assertEqual([r for r, _ in pm["ownStarts"]], [o["role"] for o in jm["ownStarts"]])

                pr = member_roles(c["trigs"], c["rots"])
                jr = j["roles"]
                self.assertEqual(
                    [(rid, role, first) for rid, role, first in pr],
                    [(x["id"], x["role"], x["first"]) for x in jr],
                )


class GameExport(Base):
    def app_with_catalogue(self):
        build_catalog(self.tmp.name, os.path.join(self.data, "catalog.db"))
        return self.app()

    def test_standalone_and_rotation_member_export(self):
        a = self.app_with_catalogue()
        # Standalone with boss_defeated (all three reapers) + combat_start: boss prereqs must stay trigger-local
        c_boss = a.store.create({
            "name": "Boss or fight",
            "steps": [HELLO],
            "trigger": {"kind": "boss_defeated", "bosses": [{"boss": REAPERS, "fight": "all"}]},
            "extraTriggers": [{"kind": "combat_start"}],
        })
        # Rotation member with [particular, own, backup] starts
        c_mem = a.store.create({
            "name": "Multi member",
            "steps": [HELLO, WHERE],
            "trigger": {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False},
            "extraTriggers": [
                {"kind": "combat_start"},
                {"kind": "visione_memory", "memories": [], "toTheEnd": True},
            ],
            "chancePercent": 70,
            "priority": 5,
        })
        rot_vis = {
            "name": "Vis rot",
            "enabled": True,
            "trigger": {"kind": "visione_memory", "memories": [], "toTheEnd": True},
            "chancePercent": 100,
            "cooldownMinutes": 0,
            "order": "shuffle",
        }
        r = a.store.create_rotation(rot_vis, members=[c_mem["id"]])
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)

        gf = self.game_file()
        by_id = {x["id"]: x for x in gf["conversations"]}

        # Check standalone boss + combat_start
        gb = by_id[c_boss["id"]]
        self.assertEqual(gb["trigger"]["kind"], "quest_completed")
        self.assertEqual(gb["trigger"]["requireMissionsDone"], REAPER_STEPS)
        self.assertEqual(gb["when"], {})
        self.assertEqual(gb["extraTriggers"], [{"kind": "combat_start"}])

        # Check rotation member
        mems = [x for x in gf["conversations"] if x.get("rotation") == r["id"]]
        self.assertEqual(len(mems), 1)
        gm = mems[0]
        self.assertEqual(gm["trigger"], {"kind": "rotation"})
        self.assertEqual(gm["rotationRole"], "particular")
        self.assertEqual(gm["ownStart"], {"kind": "visione_memory", "memories": [MEM_A], "toTheEnd": False})
        self.assertEqual(gm["extraOwnStarts"], [{"role": "own", "trigger": {"kind": "combat_start"}}])
        self.assertTrue(gm["alsoBackup"])
        self.assertNotIn("extraTriggers", gm)
        self.assertEqual(gm["chancePercent"], 70)

        # Unknown drawn area in extraTriggers is refused at create time with extraTriggers.0.areas
        with self.assertRaises(ValidationError) as cm:
            a.store.create({
                "name": "Missing area extra",
                "steps": [HELLO],
                "trigger": {"kind": "combat_start"},
                "extraTriggers": [{"kind": "enter_area", "areas": ["a_ghost"]}],
            })
        self.assertIn("extraTriggers.0.areas", cm.exception.errors)

        # If a referenced area disappears on disk, publish leaves the dialogue out cleanly
        ar = a.store.create_area({"name": "Temp area", "shape": "circle", "center": [5, -5], "radius": 10})
        c_gone = a.store.create({
            "name": "Area vanished",
            "steps": [HELLO],
            "trigger": {"kind": "combat_start"},
            "extraTriggers": [{"kind": "enter_area", "areas": [ar["id"]]}],
        })
        pack_path = os.path.join(self.data, "packs", ar["pack"], "pack.json")
        with open(pack_path, encoding="utf-8") as f:
            pdata = json.load(f)
        pdata["areas"] = [x for x in pdata.get("areas") or [] if x["id"] != ar["id"]]
        with open(pack_path, "w", encoding="utf-8") as f:
            json.dump(pdata, f)
        a2 = self.app()
        p2 = a2.publish(force=True)
        self.assertNotIn(c_gone["id"], {x["id"] for x in self.game_file()["conversations"]})
        self.assertTrue(any(x["id"] == c_gone["id"] for x in p2["leftOut"]), p2["leftOut"])


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed to build the outlines")
class PlacesUnion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        write_made_up(cls.tmp.name)
        cls.api = PlacesApi(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _where(self, **body):
        body.setdefault("budget", 1000)
        return self.api.where(body, [])

    def _cells(self, rows):
        return sum((r[k + 1] - r[k]) for r in rows for k in range(1, len(r), 2))

    def test_enter_region_union_and_unrestricted_with_anywhere_start(self):
        r_town = self._where(trigger={"kind": "enter_region", "regions": [1102]}, when={})
        r_ocean = self._where(trigger={"kind": "enter_region", "regions": [9]}, when={})
        r_both = self._where(
            trigger={"kind": "enter_region", "regions": [1102]},
            extraTriggers=[{"kind": "enter_region", "regions": [9]}],
            when={},
        )
        c_town = self._cells(r_town["allowed"])
        c_ocean = self._cells(r_ocean["allowed"])
        c_both = self._cells(r_both["allowed"])
        self.assertGreater(c_town, 0)
        self.assertGreater(c_ocean, 0)
        self.assertEqual(c_both, c_town + c_ocean)

        # enter_region OR combat_start (anywhere) -> unrestricted (anywhere=True)
        r_any = self._where(
            trigger={"kind": "enter_region", "regions": [1102]},
            extraTriggers=[{"kind": "combat_start"}],
            when={},
        )
        self.assertTrue(r_any["anywhere"])

        # leave_region edges union
        r_l1 = self._where(trigger={"kind": "leave_region", "regions": [1102]}, when={})
        r_l2 = self._where(trigger={"kind": "leave_region", "regions": [14000]}, when={})
        r_lboth = self._where(
            trigger={"kind": "leave_region", "regions": [1102]},
            extraTriggers=[{"kind": "leave_region", "regions": [14000]}],
            when={},
        )
        self.assertGreaterEqual(
            self._cells(r_lboth["edge"]),
            max(self._cells(r_l1["edge"]), self._cells(r_l2["edge"])),
        )


class BanterBuilder(Base):
    def studio(self):
        st = banter.Studio(self.data, db=self.db)
        self.apps.append(st.app)
        return st

    def test_dialogue_also_chains_and_rotation_stays_single_start(self):
        s = self.studio()
        d = (
            banter.Dialogue("Multi banter")
            .on_combat_start()
            .also().on_enter(1102)
            .also().on_knowledge(7005)
            .say("Kliff", HELLO["lineKey"])
        )
        built = d.build(s)
        self.assertEqual(built["trigger"], {"kind": "combat_start"})
        self.assertEqual(built["extraTriggers"], [
            {"kind": "enter_region", "regions": [1102]},
            {"kind": "knowledge_learned", "knowledge": [7005]},
        ])
        s.save(d)
        saved = next(x for x in s.dialogues() if x["name"] == "Multi banter")
        self.assertEqual(saved["extraTriggers"], built["extraTriggers"])
        self.assertEqual([x["id"] for x in s.dialogues(trigger="knowledge_learned")], [saved["id"]])

        # Dangling .also() without a following start raises ValueError
        dangling = banter.Dialogue("Bad").on_combat_start().also().say("Kliff", HELLO["lineKey"])
        with self.assertRaises(ValueError):
            dangling.build(s)

        # Rotations remain single-start (no .also())
        self.assertFalse(hasattr(banter.Rotation("Rot"), "also"))


class BridgeTriggerIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "CDBanter")
        self.b = Bridge(lambda: self.folder)

    def tearDown(self):
        self.tmp.cleanup()

    def test_trigger_index_omitted_at_zero_and_gated_above_zero(self):
        # Older plugin without multi_trigger
        with FakePlugin(self.folder, supports=("test_trigger",), contract=2):
            req0, err0 = self.b.send("test_trigger", conversationId="c_1", triggerIndex=0)
            self.assertIsNone(err0)
            self.assertNotIn("triggerIndex", req0)

            req1, err1 = self.b.send("test_trigger", conversationId="c_1", triggerIndex=1)
            self.assertIsNone(req1)
            self.assertIn("several starts", err1)

        # Plugin 0.9.2+ with multi_trigger
        with FakePlugin(self.folder, supports=("test_trigger", "multi_trigger"), contract=2):
            req2, err2 = self.b.send("test_trigger", conversationId="c_1", triggerIndex=2)
            self.assertIsNone(err2)
            self.assertEqual(req2["triggerIndex"], 2)

            for bad in (-1, 8, True, "abc"):
                req_b, err_b = self.b.send("test_trigger", conversationId="c_1", triggerIndex=bad)
                self.assertIsNone(req_b)
                self.assertIsNotNone(err_b)


class WebAssets(unittest.TestCase):
    def test_multi_start_ui_elements_present(self):
        with open(os.path.join(WEB, "app.js"), encoding="utf-8") as f:
            app_js = f.read()
        with open(os.path.join(WEB, "style.css"), encoding="utf-8") as f:
            css = f.read()
        for needle in ("addExtraStart", "removeStart", "extraTrigGroups", "start-card", "multiTriggerMissing"):
            self.assertIn(needle, app_js)
        for needle in (".start-card", ".start-or", ".addstart"):
            self.assertIn(needle, css)


if __name__ == "__main__":
    unittest.main()
