"""Web tool 0.6.9: what each catalogue entry is about, and lists that load on as they are scrolled.

- re\\gen_visione.py keeps what is said in each Visione memory, in the scene's order, with who says it;
- the catalogue finds memories by the words said in them (after those found by name) and pages every list;
- /api/catalog/details gives the pickers' details panel: a memory's lines, a quest's missions and steps, a mission's
  quest and the steps around it, a knowledge entry's text, a place, a boss.
Temporary folders only."""
import importlib.util
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from catfixture import build_catalog, SINKHOLE_SAID
import fixture  # noqa: F401
import catalog
from catalog import Catalog
from studio import ApiError
from test_packs import Base

REPO = os.path.dirname(fixture.STUDIO)


def load_generator():
    spec = importlib.util.spec_from_file_location("gen_visione", os.path.join(REPO, "re", "gen_visione.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)          # only defines; the game is read by main()
    return mod


class Generator(unittest.TestCase):
    """re\\gen_visione.py: the lines of a memory in spoken order (by .paseq timeline, else key number), with who says each."""

    @classmethod
    def setUpClass(cls):
        cls.g = load_generator()
        import build_index
        cls.label = lambda self, v: build_index.speaker_info({"unique_whitecrow": "Unique_WhiteCrow"}.get(v, v))[0]

    def test_order_speakers_and_text(self):
        keys = {"memory_x_0001_npc_00_00010", "memory_x_0001_npc_01_00002", "memory_x_0001_00011",
                "memory_x_0001_player_00_00005", "memory_x_0001_narration_00007", "memory_x_0001_npc_00_00003"}
        text = {"memory_x_0001_npc_00_00010": "Ten.", "memory_x_0001_npc_01_00002": "{StaticInfo:Knowledge:K_M#Myurdin}, two.",
                "memory_x_0001_00011": "Eleven<br>and more.", "memory_x_0001_player_00_00005": "Five.",
                "memory_x_0001_narration_00007": "Seven.", "memory_x_0001_npc_00_00003": "  "}
        files = ["unique_whitecrow_memory_x_0001_npc_00_00010", "nhm_adult_soldier_6_memory_x_0001_npc_01_00002",
                 "unique_kliff_memory_x_0001_player_00_00005", "unique_damian_memory_x_0001_player_00_00005",
                 "unique_oongka_memory_x_0001_player_00_00005", "unique_kliff_memory_x_0001_00011",
                 "something_else_entirely"]
        voices = self.g.voices_by_key(files, keys)
        self.assertEqual(voices["memory_x_0001_npc_00_00010"], {"unique_whitecrow"})
        said = self.g.transcript(keys, text, voices, self.label)
        self.assertEqual(said, [
            {"who": "Adult soldier 6 (man)", "text": "Myurdin, two."},                       # 00002
            {"who": "Kliff / Damiane / Oongka", "text": "Five.", "player": True},            # 00005: said by whoever is played
            {"who": "", "text": "Seven."},                                                   # 00007: no voice file
            {"who": "White Crow", "text": "Ten."},                                           # 00010
            {"who": "Kliff", "text": "Eleven and more."},                                    # 00011
        ])                                                                                   # 00003 has no text: left out
        # timeline timestamps win over the numeric suffix; ties break by file offset; untimed lines fall back after timed ones
        times = {
            "memory_x_0001_npc_00_00010": (1000, 50),
            "memory_x_0001_00011": (2000, 10),
            "memory_x_0001_player_00_00005": (2000, 90),
            "memory_x_0001_npc_01_00002": (3000, 20),
        }
        timed = self.g.transcript(keys, text, voices, self.label, times)
        self.assertEqual([x["text"] for x in timed],
                         ["Ten.", "Eleven and more.", "Five.", "Myurdin, two.", "Seven."])

    def test_the_counted_lines_are_the_voiced_lines(self):
        """Plugin 0.7.10: "lines" (the plugin's count, src\\visione_data.h) is every line of "said" with a voice file;
        the old rule (only _npc_ / _player_ keys) is kept only to report how many memories it counted short."""
        d = b"\x28memory_x_0001_npc_00_00005\x32\x10memory_x_0001_00009\x07memory_x_0001_narration_00004a"
        self.assertEqual(sorted(m.decode() for m in self.g.OLD_COUNTED_KEY.findall(d)), ["memory_x_0001_npc_00_00005"])
        self.assertEqual(sorted(m.decode() for m in self.g.ANY_LINE_KEY.findall(d)),
                         ["memory_x_0001_00009", "memory_x_0001_narration_00004", "memory_x_0001_npc_00_00005"])
        with open(os.path.join(REPO, "data", "visione.json"), encoding="utf-8") as f:
            mems = json.load(f)["memories"]
        self.assertEqual([m["lines"] for m in mems], [sum(1 for x in m["said"] if x["who"]) for m in mems])

    def test_the_real_list_says_what_is_said(self):
        with open(os.path.join(REPO, "data", "visione.json"), encoding="utf-8") as f:
            mems = json.load(f)["memories"]
        self.assertTrue(all(isinstance(m.get("said"), list) for m in mems))
        self.assertGreater(sum(1 for m in mems if m["said"]), 200)
        self.assertTrue(all(x["who"] and x["text"] for m in mems for x in m["said"]))
        sink = next(m for m in mems if m["key"] == "cd_seq_memory_sinkhole_0001")
        self.assertEqual(len(sink["said"]), 6)
        self.assertEqual(sink["said"][0], {"who": "Adult citizen 4 (man)", "text": "No, s-stop... no, no! Please..."})
        a1 = next(m for m in mems if m["key"] == "cd_seq_memory_alustin_journal_0001")
        self.assertEqual([x["who"] for x in a1["said"][:3]], ["White Crow", "Alustin", "Alustin"])
        self.assertEqual(a1["said"][0]["text"], "Did Umbra follow us?")
        byron = next(m for m in mems if m["key"] == "cd_seq_faction_mansion_byron_0800")
        self.assertEqual([x["who"] for x in byron["said"][:4]], ["Myurdin", "Myurdin", "Noble Byron", "Noble Byron"])
        self.assertEqual(byron["said"][0]["text"], "Listen here, George...")
        # every memory shows at least the lines the plugin counts
        self.assertTrue(all(len(m["said"]) >= m["lines"] for m in mems))


class Catalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, cls.db)
        cls.cat = Catalog(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_memory_rows_carry_their_first_lines(self):
        it = self.cat.search("memory", "sinkhole")["items"][0]
        self.assertEqual((it["saidCount"], it["lines"], it["preview"]), (6, 6, SINKHOLE_SAID[:2]))
        self.assertEqual(it["hint"], "A fragment containing the memory of being forced to use a visione.")
        cow = self.cat.search("memory", "missing cow")["items"][0]
        self.assertEqual((cow["saidCount"], cow["detail"]), (1, "Hernand > Incidents · 1 spoken line"))  # what the list shows
        hidden = self.cat.search("memory", "hidden space")["items"][0]
        self.assertEqual((hidden["preview"], hidden["detail"].endswith("no one speaks in it")), ([], True))

    def test_search_by_what_is_said_after_names(self):
        res = self.cat.search("memory", "Myurdin")
        self.assertEqual([i["key"] for i in res["items"]], ["cd_seq_memory_sinkhole_0001"])
        self.assertEqual(res["items"][0]["match"], SINKHOLE_SAID[2])
        # "cow": the memory named for it first, then the one where it is said
        res = self.cat.search("memory", "cow")
        self.assertEqual([i["key"] for i in res["items"]], ["cd_seq_memory_whycowdead_0001_dlc", "cd_seq_memory_sinkhole_0001"])
        self.assertNotIn("match", res["items"][0])
        self.assertEqual(res["items"][1]["match"]["text"], "Myurdin's men. They took the cow too.")
        # every word must be there, in the name or in what is said; who says it counts too
        self.assertEqual(self.cat.search("memory", "myurdin bottom")["total"], 1)
        self.assertEqual(self.cat.search("memory", "myurdin dragon")["total"], 0)
        self.assertEqual(self.cat.search("memory", "oongka too")["items"][0]["match"], {"who": "Oongka", "text": "Too late."})
        self.assertTrue(self.cat.search("memory", "oongka")["items"][0]["match"]["player"])   # the first line that has it

    def test_pages(self):
        """Every list comes in pages: offset and limit, the same total on each, the filters kept."""
        whole = self.cat.search("mission", "", limit=500)
        self.assertEqual(whole["total"], 19)
        got = []
        for off in range(0, 25, 4):
            page = self.cat.search("mission", "", limit=4, offset=off)
            self.assertEqual((page["total"], page["offset"], page["limit"]), (19, off, 4))
            got += [i["key"] for i in page["items"]]
        self.assertEqual(got, [i["key"] for i in whole["items"]])          # no gaps, no repeats, the same order
        boss = self.cat.search("mission", "", limit=500, quest_kinds=["territory_boss"], shown=True)
        p1 = self.cat.search("mission", "", limit=3, offset=0, quest_kinds=["territory_boss"], shown=True)
        p2 = self.cat.search("mission", "", limit=3, offset=3, quest_kinds=["territory_boss"], shown=True)
        self.assertEqual((p1["total"], p2["total"]), (boss["total"], boss["total"]))
        self.assertEqual([i["key"] for i in p1["items"] + p2["items"]], [i["key"] for i in boss["items"]][:6])
        self.assertTrue(all(i["questKind"] == "territory_boss" for i in p2["items"]))
        mem = [self.cat.search("memory", "", limit=1, offset=n)["items"] for n in range(4)]
        self.assertEqual([len(x) for x in mem], [1, 1, 1, 0])
        self.assertEqual(self.cat.search("quest", "", limit=0)["limit"], 1)   # at least one, at most 500
        self.assertEqual(self.cat.search("quest", "", limit=10000)["limit"], 500)

    def test_hints_on_rows(self):
        q = self.cat.search("quest", "lord amidst")["items"][0]
        self.assertEqual(q["hint"], "A soldier has asked for help looking for Middler.")
        m = self.cat.search("mission", "broken trail")["items"][0]
        self.assertEqual((m["todo"], m["hint"]), ("Find out where Williem went.", "Find out where Williem went."))
        k = self.cat.search("knowledge", "health")["items"][0]
        self.assertEqual(k["hint"], "Endure damage taken during combat.")
        k = next(i for i in self.cat.search("knowledge", "ethereal")["items"] if i["key"] == 1000065)
        self.assertEqual(k["hint"], "The true path has no form but still stands firm before faith.")   # the fullest one

    def test_details_of_each_kind(self):
        d = self.cat.details("memory", "cd_seq_memory_sinkhole_0001")
        self.assertEqual((d["item"]["label"], d["said"], d["about"]),
                         ("Sinkhole", SINKHOLE_SAID, "A fragment containing the memory of being forced to use a visione."))
        self.assertEqual(self.cat.details("memory", "cd_seq_memory_hiddenspace_0001")["said"], [])
        q = self.cat.details("quest", 1000894)
        self.assertEqual(q["missionsTotal"], 2)
        self.assertEqual([(m["label"], [s["label"] for s in m["steps"]]) for m in q["missions"]],
                         [("The Broken Trail", ["Meet the lieutenant", "Search for Williem in Ivynook"]),
                          ("King of the Fallen Kingdom", ["Defeat Saigord the Staglord", "Obtain the artifact"])])
        self.assertEqual(q["missions"][0]["todo"], "Find out where Williem went.")
        # a step: its mission, the steps around it (this one marked), the missions before and after
        s = self.cat.details("mission", 4294964935)
        self.assertEqual((s["quest"]["label"], s["parent"]["label"], s["todo"]), ("Lord Amidst the Ruins", "King of the Fallen Kingdom", ""))
        self.assertEqual([(x["label"], x["current"]) for x in s["steps"]],
                         [("Defeat Saigord the Staglord", True), ("Obtain the artifact", False)])
        self.assertEqual((s["before"]["label"], s["next"]), ("The Broken Trail", None))
        m = self.cat.details("mission", 1000147)
        self.assertEqual((m["todo"], m["after"], m["parent"]), ("Find out where Williem went.", "Williem was last seen near Ivynook.", None))
        self.assertEqual([x["label"] for x in m["steps"]], ["Meet the lieutenant", "Search for Williem in Ivynook"])
        self.assertEqual((m["before"], m["next"]["label"]), (None, "King of the Fallen Kingdom"))
        k = self.cat.details("knowledge", 1000065)
        self.assertEqual(len(k["texts"]), 2)
        self.assertEqual(self.cat.details("knowledge", 1003559)["texts"], [])
        r = self.cat.details("region", 14000)
        self.assertEqual((r["partOf"], r["insideTotal"], [x["label"] for x in r["inside"]]),
                         ("Tribal State of Pailune", 2, ["City of Pailune", "Pailune Castle"]))
        b = self.cat.details("boss", 2147483241)
        self.assertEqual((b["item"]["label"], b["item"]["fights"][0]["where"]),
                         ("Saigord the Staglord", "the step “Defeat Saigord the Staglord” of “Lord Amidst the Ruins”"))
        for t, k in (("memory", "cd_seq_memory_nothing_0001"), ("memory", "Sinkhole"), ("quest", 5), ("quest", "x"), ("boss", 1)):
            with self.assertRaises(LookupError):
                self.cat.details(t, k)
        with self.assertRaises(ValueError):
            self.cat.details("weather", 1)

    def test_a_catalogue_from_before_still_answers(self):
        """A catalogue built by 0.6.8 has no texts: names still found, "said" unknown (None), and it asks to be built again."""
        old = os.path.join(self.tmp.name, "old.db")
        shutil.copy(self.db, old)
        c = sqlite3.connect(old)
        c.executescript("ALTER TABLE memories DROP COLUMN said; ALTER TABLE memories DROP COLUMN said_count;"
                        "ALTER TABLE memories DROP COLUMN said_search; ALTER TABLE memories DROP COLUMN about;"
                        "ALTER TABLE knowledge DROP COLUMN description; ALTER TABLE missions DROP COLUMN todo;"
                        "ALTER TABLE missions DROP COLUMN after;")
        meta = json.loads(c.execute("SELECT v FROM meta WHERE k='info'").fetchone()[0])
        meta["schema"] = 3
        c.execute("UPDATE meta SET v=? WHERE k='info'", (json.dumps(meta),))
        c.commit()
        c.close()
        cat = Catalog(old)
        self.assertTrue(cat.needs_upgrade())
        it = cat.search("memory", "sinkhole")["items"][0]
        self.assertEqual((it["saidCount"], it["preview"], it["hasSaid"]), (6, [], False))
        self.assertEqual(cat.search("memory", "myurdin")["total"], 0)
        self.assertIsNone(cat.details("memory", "cd_seq_memory_sinkhole_0001")["said"])
        self.assertEqual(cat.details("knowledge", 1000065)["texts"], [])
        self.assertEqual(cat.details("mission", 1000147)["todo"], "")


class Api(Base):
    def app_with_catalogue(self):
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        return self.app()

    @staticmethod
    def get(a, path, **q):
        return a.route("GET", path, {k: [str(v)] for k, v in q.items()}, None)

    def test_search_pages_and_details(self):
        a = self.app_with_catalogue()
        p1 = self.get(a, "/api/catalog/search", type="mission", limit=5, offset=0)
        p2 = self.get(a, "/api/catalog/search", type="mission", limit=5, offset=5)
        self.assertEqual((p1["total"], p2["total"], p2["offset"], len(p2["items"])), (19, 19, 5, 5))
        self.assertFalse({i["key"] for i in p1["items"]} & {i["key"] for i in p2["items"]})
        f1 = self.get(a, "/api/catalog/search", type="quest", limit=2, offset=0, questKinds="main,camp", shown=1)
        f2 = self.get(a, "/api/catalog/search", type="quest", limit=2, offset=2, questKinds="main,camp", shown=1)
        self.assertEqual((f1["total"], f2["total"]), (6, 6))
        self.assertTrue(all(i["kind"] in ("main", "camp") for i in f1["items"] + f2["items"]))
        said = self.get(a, "/api/catalog/search", type="memory", q="myurdin")
        self.assertEqual(said["items"][0]["match"]["who"], "Adult citizen 4 (man)")
        d = self.get(a, "/api/catalog/details", type="memory", key="cd_seq_memory_sinkhole_0001")
        self.assertEqual([x["who"] for x in d["said"]][:2], ["Adult citizen 8 (woman)", "Kliff"])
        self.assertTrue(d["said"][4]["player"])
        self.assertEqual(self.get(a, "/api/catalog/details", type="quest", key=1000597)["missionsTotal"], 2)
        self.assertEqual(self.get(a, "/api/catalog/details", type="boss", key=10)["item"]["label"], "Myurdin")
        with self.assertRaises(ApiError) as cm:
            self.get(a, "/api/catalog/details", type="quest", key=42)
        self.assertEqual(cm.exception.status, 404)
        with self.assertRaises(ApiError) as cm:
            self.get(a, "/api/catalog/details", type="weather", key=1)
        self.assertEqual(cm.exception.status, 400)

    def test_without_a_catalogue(self):
        a = self.app()
        with self.assertRaises(catalog.NoCatalog):
            self.get(a, "/api/catalog/details", type="memory", key="cd_seq_memory_sinkhole_0001")


class Page(unittest.TestCase):
    def test_pickers_load_on_and_explain(self):
        def read(name):
            with open(os.path.join(fixture.STUDIO, "web", name), encoding="utf-8") as f:
                return f.read()
        app, css, pp = read("app.js"), read("style.css"), read("placepreview.js")
        for s in ("const KP_PAGE = 60;", "offset: res.items.length", '@scroll.passive="onScroll"', "Loading more…",
                  "'/api/catalog/details?'", "const CatInfo = {", "const SaidList = {", "chipWord", "What’s said",
                  '<aside class="kp-info" v-if="showInfo"', '<CatInfo type="boss" :k="cur.key" />', '<PlacePreview :keys="[it.key]" />',
                  '<details class="memsaid" v-if="saidMems.length">', 'class="memsaid"'):
            self.assertIn(s, app)
        self.assertNotIn("more. Type a few letters of the name to narrow down.", app)
        self.assertIn("writeLine, catLabel,", app)    # the editor's read-along names the memories (it blanked the editor once)
        self.assertIn('<div class="kp" ref="rootEl"><div class="kp-anchor">', app)   # the list opens under the field
        self.assertIn(':info="false"', pp)            # a place picker's details panel is the map beside it
        for s in (".kp-info {", ".said {", ".memsaid {", "@container (min-width: 600px)"):
            self.assertIn(s, css)


if __name__ == "__main__":
    unittest.main()
