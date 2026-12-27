"""Web tool 0.6.7: Visione memories (CONTRACT.md 6g) - the memories in the game catalogue, the start "After watching a
Visione memory" (checks, the game file, scripts), the game panel's now.visione / now.lastVisione, and the memory list the
plugin carries (src\\visione_data.h) being the web tool's (data\\visione.json). Temporary folders only."""
import json
import os
import re
import tempfile
import unittest

from catfixture import build_catalog
import fixture  # noqa: F401
import banter
import catalog
import convs
from catalog import Catalog
from test_packs import Base, HELLO, ROAD

SPEC = convs.load_spec(os.path.join(fixture.STUDIO, "triggers.json"))
REPO = os.path.dirname(fixture.STUDIO)


def ok(**kw):
    return convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)


def errors(**kw):
    try:
        convs.clean(dict({"id": "c_test", "name": "t", "steps": [HELLO]}, **kw), SPEC)
    except convs.ValidationError as ex:
        return ex.errors
    raise AssertionError("expected the checks to refuse it")


class MemoryCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, cls.db)
        cls.cat = Catalog(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_search_and_resolve_by_scene_name(self):
        self.assertEqual(self.cat.info()["counts"]["memories"], 3)            # the entry that is no scene name is left out
        res = self.cat.search("memory", "sinkhole")
        self.assertEqual([i["key"] for i in res["items"]], ["cd_seq_memory_sinkhole_0001"])
        it = res["items"][0]
        self.assertEqual((it["label"], it["knowledge"], it["lines"], it["detail"]),
                         ("Sinkhole", 1003609, 6, "Delesyia > Natural Disasters · 6 spoken lines"))
        self.assertEqual(self.cat.search("memory", "missing cow")["items"][0]["key"], "cd_seq_memory_whycowdead_0001_dlc")
        self.assertEqual(self.cat.search("memory", "bremer")["total"], 1)       # the chip's own name finds it too
        self.assertEqual(self.cat.search("memory", "whycowdead")["total"], 1)   # and the scene name
        # with no words: the ones with a knowledge entry (named in the game's book) first, by group and name
        self.assertEqual([i["key"] for i in self.cat.search("memory", "")["items"]][-1], "cd_seq_memory_hiddenspace_0001")
        self.assertEqual(self.cat.search("memory", "")["items"][-1]["detail"], "The Abyss > Hidden spaces (no knowledge entry) · no one speaks in it")
        r = self.cat.resolve({"memory": ["cd_seq_memory_sinkhole_0001", "cd_seq_memory_nothing_0001", 12, "Sinkhole"]})["memory"]
        self.assertEqual(sorted(r), ["cd_seq_memory_sinkhole_0001"])
        self.assertEqual(r["cd_seq_memory_sinkhole_0001"]["label"], "Sinkhole")

    def test_find_one_and_warnings(self):
        self.assertEqual(self.cat.find_one("memory", "The Missing Cow")["key"], "cd_seq_memory_whycowdead_0001_dlc")
        self.assertEqual(self.cat.find_one("memory", "cd_seq_memory_sinkhole_0001")["label"], "Sinkhole")
        with self.assertRaises(LookupError):
            self.cat.find_one("memory", "cd_seq_memory_nothing_0001")
        w = self.cat.warnings({"trigger": {"kind": "visione_memory", "memories": ["cd_seq_memory_sinkhole_0001", "cd_seq_memory_gone_0001"]}})
        self.assertEqual([x["message"] for x in w], ["cd_seq_memory_gone_0001 is not a known Visione memory (not in the game catalogue)."])

    def test_a_catalogue_from_before(self):
        """A catalogue built before 0.6.7 has no memories: searching them says to build it again, names are simply not
        known, and the rest works as before (the web tool rebuilds it by itself when it starts, studio.py main)."""
        import shutil
        import sqlite3
        old = os.path.join(self.tmp.name, "old.db")
        shutil.copy(self.db, old)
        c = sqlite3.connect(old)
        c.execute("DROP TABLE memories")
        c.commit()
        c.close()
        cat = Catalog(old)
        self.assertTrue(self.cat.has_memories())
        self.assertFalse(cat.has_memories())
        with self.assertRaises(catalog.NoCatalog) as cm:
            cat.search("memory", "sink")
        self.assertIn("Build it again", str(cm.exception))
        self.assertEqual(cat.resolve({"memory": ["cd_seq_memory_sinkhole_0001"], "quest": [1000597]})["memory"], {})
        self.assertEqual(cat.search("quest", "dawn")["items"][0]["key"], 1000597)
        self.assertFalse(Catalog(os.path.join(self.tmp.name, "none.db")).has_memories())

    def test_the_real_list(self):
        """data\\visione.json (re\\gen_visione.py): 412 memories, scene names as keys, each once; the plugin's own list is the same."""
        with open(os.path.join(REPO, "data", "visione.json"), encoding="utf-8") as f:
            mems = json.load(f)["memories"]
        keys = [m["key"] for m in mems]
        self.assertEqual(len(mems), 412)
        self.assertEqual(len(set(keys)), 412)
        self.assertTrue(all(catalog.MEMORY_RE.match(k) for k in keys))
        self.assertEqual(keys, sorted(keys))
        sink = next(m for m in mems if m["key"] == "cd_seq_memory_sinkhole_0001")
        self.assertEqual((sink["en"], sink["knowledge"], sink["lines"]), ("Sinkhole", 1003609, 6))
        hdr = open(os.path.join(REPO, "src", "visione_data.h"), encoding="utf-8").read()
        plugin = re.findall(r'\{"(cd_seq_[a-z0-9_]+)", "((?:[^"\\]|\\.)*)", (\d+)u, (\d+)\}', hdr)
        self.assertEqual([(k, n.replace('\\"', '"'), int(kn), int(ln)) for k, n, kn, ln in plugin],
                         [(m["key"], m["en"], m["knowledge"], m["lines"]) for m in mems])


class StartAfterAMemory(unittest.TestCase):
    def test_the_start_in_triggers_json(self):
        t = next(t for t in SPEC["triggers"] if t["kind"] == "visione_memory")
        self.assertEqual((t["needs"], t["group"], t["label"]), ("trigger:visione_memory", "story", "After watching a Visione memory"))
        self.assertEqual([(f["name"], f["type"], f.get("catalog")) for f in t["fields"]], [("memories", "keys", "memory"), ("toTheEnd", "bool", None)])
        self.assertIn({"name": "story", "label": "Story, bosses, knowledge and Visione memories"}, SPEC["triggerGroups"])

    def test_checks(self):
        self.assertEqual(ok(trigger={"kind": "visione_memory"})["trigger"], {"kind": "visione_memory", "memories": [], "toTheEnd": False})
        t = ok(trigger={"kind": "visione_memory", "memories": ["cd_seq_memory_sinkhole_0001", " cd_seq_memory_sinkhole_0001",
                                                              "cd_seq_memory_whycowdead_0001_dlc"], "toTheEnd": True})["trigger"]
        self.assertEqual(t, {"kind": "visione_memory", "memories": ["cd_seq_memory_sinkhole_0001", "cd_seq_memory_whycowdead_0001_dlc"], "toTheEnd": True})
        self.assertEqual(ok(trigger={"kind": "visione_memory", "memories": "cd_seq_memory_sinkhole_0001"})["trigger"]["memories"],
                         ["cd_seq_memory_sinkhole_0001"])
        for bad in ([1003609], ["Sinkhole"], ["cd_seq_Memory_X"], 5):
            self.assertIn("trigger.memories", errors(trigger={"kind": "visione_memory", "memories": bad}))
        self.assertIn("trigger.chips", errors(trigger={"kind": "visione_memory", "chips": []}))
        # as a rotation's start too
        r = convs.clean_rotation(dict(ROAD, id="r_mem", trigger={"kind": "visione_memory", "toTheEnd": True}), SPEC,
                                 {"areas": set(), "rotations": set()})
        self.assertEqual(r["trigger"], {"kind": "visione_memory", "memories": [], "toTheEnd": True})


class GameFileAndPanel(Base):
    def test_written_for_the_game_and_shown(self):
        from bridge import now_ms, write_json_atomic
        a = self.app()
        c = a.store.create({"name": "After the sinkhole", "steps": [HELLO],
                            "trigger": {"kind": "visione_memory", "memories": ["cd_seq_memory_sinkhole_0001"], "toTheEnd": True}})
        r = a.store.create_rotation(dict(ROAD, name="Memory talk", trigger={"kind": "visione_memory"}), members=[dict(HELLO, type="line")])
        a.publish(force=True)
        f = self.game_file()
        self.assertEqual(next(x for x in f["conversations"] if x["id"] == c["id"])["trigger"],
                         {"kind": "visione_memory", "memories": ["cd_seq_memory_sinkhole_0001"], "toTheEnd": True})
        self.assertEqual(next(x for x in f["rotations"] if x["id"] == r["id"])["trigger"], {"kind": "visione_memory", "memories": [], "toTheEnd": False})
        # the game panel: what the plugin wrote, passed on as it is; missing with an older plugin
        os.makedirs(self.bridge, exist_ok=True)
        watching = {"watching": True, "key": "cd_seq_memory_sinkhole_0001", "name": "Sinkhole", "forSeconds": 42, "linesSaid": 3, "lines": 6}
        last = {"key": "cd_seq_memory_sinkhole_0001", "name": "Sinkhole", "toTheEnd": False, "skippedWhy": "only 1 of its 6 lines were said",
                "seconds": 20, "linesSaid": 1, "lines": 6, "endedSecondsAgo": 5}
        now = {"inPlay": False, "why": "watching a Visione memory", "playingAs": "Kliff", "visione": watching, "lastVisione": last, "comingUp": [],
               "hold": {"holding": True, "why": "watching a Visione memory", "whyKey": "visione", "kind": "talk", "forSeconds": 42, "signals": {}}}
        state = {"contract": 2, "plugin": "0.7.9", "updatedMs": now_ms(), "ready": True, "problem": "",
                 "supports": ["trigger:visione_memory", "hold_visione"], "speakers": [], "now": now}
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        st = a.game_status()
        self.assertEqual((st["now"]["visione"], st["now"]["lastVisione"], st["now"]["hold"]["whyKey"]), (watching, last, "visione"))
        self.assertIn("trigger:visione_memory", st["supports"])
        del now["visione"], now["lastVisione"]
        state["supports"], state["plugin"] = [], "0.7.8"
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        st = a.game_status()
        self.assertNotIn("visione", st["now"])
        self.assertNotIn("trigger:visione_memory", st["supports"])

    def test_scripts(self):
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        st = banter.Studio(self.data, db=self.db)
        try:
            d = banter.Dialogue("Cows", pack="main").say("Kliff", "Hello there.").on_visione_memory("The Missing Cow", "cd_seq_memory_sinkhole_0001",
                                                                                                    to_the_end=True)
            any_ = banter.Dialogue("Any memory").say("Kliff", "Hello there.").on_visione_memory()
            st.save(d, any_)
            self.assertEqual(st.get("Cows")["trigger"], {"kind": "visione_memory", "toTheEnd": True,
                                                         "memories": ["cd_seq_memory_whycowdead_0001_dlc", "cd_seq_memory_sinkhole_0001"]})
            self.assertEqual(st.get("Any memory")["trigger"], {"kind": "visione_memory", "memories": [], "toTheEnd": False})
            self.assertEqual(st.find("memory", "Sinkhole")["key"], "cd_seq_memory_sinkhole_0001")
        finally:
            st.db.close()
            st.catalog.close()


class Page(unittest.TestCase):
    def test_page_knows_memories(self):
        app = open(os.path.join(fixture.STUDIO, "web", "app.js"), encoding="utf-8").read()
        tour = open(os.path.join(fixture.STUDIO, "web", "tour.js"), encoding="utf-8").read()
        self.assertIn("const CAT_TYPES = ['quest', 'mission', 'knowledge', 'region', 'memory', 'scene', 'cutscene'];", app)
        self.assertIn("memory: 'Search Visione memories by name or by what is said in them…'", app)
        self.assertIn("if (t.kind === 'visione_memory')", app)
        self.assertIn('<Help k="visione" />', app)
        self.assertIn("visioneText(g.now.visione, g.now.lastVisione)", app)
        self.assertRegex(tour, r"\n  visione: 'A Visione memory is ")


if __name__ == "__main__":
    unittest.main()
