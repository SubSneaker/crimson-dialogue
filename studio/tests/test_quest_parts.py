"""Quest pickers that also list the parts of quests (2026-12-14, the author: "Why is the frostwarden not selectable as a
conditional quest?").

What the quest log shows is often a part of a bigger quest in the game's files: "The Frostwarden" is the one mission of
"Lantern-lit Frost", so a quest search for it found nothing. A quest field with "parts" (triggers.json) now lists the
parts of quests, each with its steps, after the quests, and keeps those picked in the mission field it names; that field
has "partOf" and is no row or start field of its own. The saved files and the game's file keep quests and missions apart
as before. Temporary folders only."""
import json
import os
import unittest

from catfixture import build_catalog
import fixture  # noqa: F401
from catalog import Catalog
from test_packs import Base

SPEC = json.load(open(os.path.join(fixture.STUDIO, "triggers.json"), encoding="utf-8"))


class TheSpec(unittest.TestCase):
    def test_every_quest_field_names_its_parts_and_they_point_back(self):
        conds = {c["name"]: c for c in SPEC["conditions"]}
        pairs = {c["name"]: c["parts"] for c in SPEC["conditions"] if c.get("parts")}
        self.assertEqual(pairs, {"questsDone": "missionsDone", "questsNotDone": "missionsNotDone",
                                 "questsActive": "missionsActive"})
        for q, m in pairs.items():
            self.assertEqual((conds[q]["catalog"], conds[m]["catalog"], conds[m]["partOf"]), ("quest", "mission", q))
            self.assertIn("quest log", conds[q]["help"])
        # the opposites stay paired the same way
        self.assertEqual((conds["questsDone"]["opposite"], conds["missionsDone"]["opposite"]), ("questsNotDone", "missionsNotDone"))
        for kind in ("quest_started", "quest_completed"):
            t = next(t for t in SPEC["triggers"] if t["kind"] == kind)
            f = {x["name"]: x for x in t["fields"]}
            self.assertEqual((f["quests"]["parts"], f["missions"]["partOf"], t["needsOneOf"]),
                             ("missions", "quests", ["quests", "missions"]))
            self.assertEqual(f["quests"]["label"], "Quests or their parts (any of them)")


class TheSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "catalog.db")
        build_catalog(cls.tmp.name, cls.db)
        cls.cat = Catalog(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def keys(self, r):
        return [(i["type"], i["key"]) for i in r["items"]]

    def test_a_part_is_found_by_its_own_name(self):
        # "The Broken Trail" is a part of "Lord Amidst the Ruins": no quest has that name
        self.assertEqual(self.cat.search("quest", "broken trail")["total"], 0)
        r = self.cat.search("quest", "broken trail", parts=True)
        self.assertEqual((r["total"], r["quests"], r["parts"]), (3, 0, 3))
        self.assertEqual(self.keys(r), [("mission", 1000147), ("mission", 4294964941), ("mission", 4294964940)])  # steps under it
        self.assertEqual(r["items"][0]["detail"], "part of “Lord Amidst the Ruins” · mission 1")
        # a step found by its own name
        self.assertEqual(self.keys(self.cat.search("quest", "staglord", parts=True)), [("mission", 4294964935)])

    def test_quests_first_then_their_parts_paged_over_both(self):
        r = self.cat.search("quest", "lord amidst", parts=True)
        self.assertEqual((r["total"], r["quests"], r["parts"]), (7, 1, 6))
        self.assertEqual(r["items"][0]["type"], "quest")
        every = self.keys(r)
        got = []
        for off in range(0, 7, 3):
            page = self.cat.search("quest", "lord amidst", parts=True, limit=3, offset=off)
            self.assertEqual((page["total"], page["offset"]), (7, off))
            got += self.keys(page)
        self.assertEqual(got, every)
        self.assertEqual(len(set(got)), 7)

    def test_without_words_or_parts_it_is_the_quest_search(self):
        plain, with_parts = self.cat.search("quest", "", limit=100), self.cat.search("quest", "", limit=100, parts=True)
        self.assertEqual(with_parts, plain)
        self.assertNotIn("parts", with_parts)
        self.assertEqual({i["type"] for i in self.cat.search("quest", "lord amidst")["items"]}, {"quest"})

    def test_the_kinds_of_quest_and_shown_narrow_the_parts_too(self):
        self.assertEqual(self.cat.search("quest", "kutum", parts=True, quest_kinds=["main"])["total"], 0)
        r = self.cat.search("quest", "kutum", parts=True, quest_kinds=["special"], shown=True)
        self.assertEqual((r["quests"], r["parts"]), (1, 3))      # its internal name has "Kutum" in it
        self.assertEqual([i.get("kind") or i.get("questKind") for i in r["items"]], ["special"] * 4)


class TheApi(Base):
    def test_parts_through_the_page_call(self):
        build_catalog(os.path.join(self.tmp.name, "cat"), os.path.join(self.data, "catalog.db"))
        a = self.app()
        q = lambda **kw: a.route("GET", "/api/catalog/search", {k: [str(v)] for k, v in kw.items()}, None)  # noqa: E731
        self.assertEqual(q(type="quest", q="broken trail")["total"], 0)
        d = q(type="quest", q="broken trail", parts=1)
        self.assertEqual((d["total"], d["quests"], d["parts"], d["items"][0]["label"]), (3, 0, 3, "The Broken Trail"))
        self.assertEqual(q(type="quest", q="", parts=1)["total"], 15)       # nothing typed: the story window's list


if __name__ == "__main__":
    unittest.main()
