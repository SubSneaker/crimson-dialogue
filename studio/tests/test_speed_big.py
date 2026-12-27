"""Web tool 0.4.0 (the version after 0.8.3: Crimson Dialogue, CONTRACT.md 6o; the author: "as the amount of lines grows the check before adding new lines has grown slower and slower"):
the studio's answers on a large made-up set of packs, about five times the author's own data (tests\\bigdata.py: 750 dialogues,
1,800 custom lines with 15 caption languages, 45 rotations with whole packs, lines and dialogues in them).

What was slow, measured on a copy of the author's data and on this set: every request copied every pack in full (deepcopy) about
ten times; lists of lines looked at every pack folder once per line (the install state and the audio tags: half a second
with 350 lines, 1.6 s with 1,800); every save worked out every dialogue of the game's file again and wrote it with the
slow JSON encoder. Each check below catches one of these coming back: a time budget for every answer that changes or
lists things (best of three, generous for a slower PC; before 0.4.0 (that is, with 0.8.3) most of them took two to four times the budget), and
counts of the work itself (how often the pack folders are read, no deepcopy, only changed dialogues worked out again),
which do not depend on the PC. And the kept work changes nothing: the game's file is byte for byte what a fresh studio
writes, a change made outside the studio is seen, the JSON writer gives exactly json.dumps' text.
Temporary folders only."""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

from fixture import FAKE_VGM, build_fake
import bigdata
import bridge
import packs
import settings as settings_mod
from studio import App

# best of three, in milliseconds (measured on the author's PC, 2026-12-11: with 0.8.3 / with 0.4.0)
BUDGET = {
    "list everything (GET /api/conversations)": 550,      # 734 / 164
    "save a dialogue (PUT /api/conversations/<id>)": 900,  # 1215 / 356
    "check a dialogue (POST /api/conversations/check)": 120,   # 68 / 13
    "put a line into a rotation": 1000,                   # 1313 / 405
    "take a line out of a rotation": 1000,                # 1400 / 371
    "change a custom line's caption": 850,                # 900 / 340
    "write a line (POST /api/recordings/write)": 250,     # 191 / 44
    "search lines (GET /api/lines)": 300,                 # 140 / 71
    "custom lines (GET /api/recordings)": 120,            # 139 / 20
    "install state (GET /api/recordings/install-status)": 300,   # 1588 / 61
    "audio tags (GET /api/voice/tags)": 100,              # 233 / 14
    "packs (GET /api/packs)": 100,                        # 203 / 12
}


class BigData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.tmp.name
        cls.game, cls.db, _ = build_fake(root)
        cls.data = os.path.join(root, "big")
        os.makedirs(cls.data)
        cls.counts = bigdata.build_big(cls.data)
        cls.bridge_dir = os.path.join(root, "bridge", "CDBanter")
        os.makedirs(os.path.dirname(cls.bridge_dir))
        os.makedirs(os.path.join(root, "mods"))
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game, bridgeDir=cls.bridge_dir,
                                         packsDir=os.path.join(root, "modpacks")))
        with open(os.path.join(cls.data, "recording-options.json"), "w", encoding="utf-8") as f:
            json.dump({"modsDir": os.path.join(root, "mods")}, f)
        cls.app = cls.new_app()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        cls.tmp.cleanup()

    @classmethod
    def new_app(cls):
        return App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM],
                   keys_folder=os.path.join(cls.tmp.name, "keys"))

    def call(self, method, path, body=None, query=None):
        return self.app.route(method, path, query or {}, body)

    def game_file_text(self):
        with open(os.path.join(self.bridge_dir, "conversations.json"), encoding="utf-8") as f:
            return f.read()

    def big_conv(self):
        convs = self.call("GET", "/api/conversations")["items"]
        return max((c for c in convs if not c["readOnly"]), key=lambda c: len(json.dumps(c)))

    @staticmethod
    def best(fn, n=3):
        out = None
        for _ in range(n):
            t = time.perf_counter()
            fn()
            ms = (time.perf_counter() - t) * 1000
            out = ms if out is None else min(out, ms)
        return out

    # ------------------------------------------------------------------ time budgets
    def test_answers_stay_within_their_budgets(self):
        ev = self.call("GET", "/api/conversations")
        self.assertEqual(len(ev["items"]), self.counts["dialogues"])
        self.assertFalse([x for x in ev["lastPublish"]["leftOut"] if "mistakes" in x["why"]] if ev.get("lastPublish") else [])
        big = self.big_conv()
        rid = ev["rotations"][0]["id"]
        took = {}
        took["list everything (GET /api/conversations)"] = self.best(lambda: self.call("GET", "/api/conversations"))
        took["save a dialogue (PUT /api/conversations/<id>)"] = self.best(
            lambda: self.call("PUT", f"/api/conversations/{big['id']}", dict(big, notes=str(time.time()))))
        took["check a dialogue (POST /api/conversations/check)"] = self.best(
            lambda: self.call("POST", "/api/conversations/check", big))
        made = []
        took["write a line (POST /api/recordings/write)"] = self.best(lambda: made.append(self.call(
            "POST", "/api/recordings/write", {"speaker": "Kliff", "caption": "Words for the speed test.", "pack": big["pack"]})))
        rec = made[-1]
        member = {"type": "line", "lineKey": rec["lineKey"], "custom": True}
        took["put a line into a rotation"] = self.best(lambda: self.call("POST", f"/api/rotations/{rid}/members", {"add": [member]}), 1)
        took["take a line out of a rotation"] = self.best(lambda: self.call("POST", f"/api/rotations/{rid}/members", {"remove": [member]}), 1)
        took["change a custom line's caption"] = self.best(
            lambda: self.call("PUT", f"/api/recordings/{rec['id']}", {"captions": {"eng": f"Other words {time.time()}."}}))
        took["search lines (GET /api/lines)"] = self.best(
            lambda: self.call("GET", "/api/lines", query={"tier": ["all"], "q": ["rain"], "limit": ["100"]}))
        took["custom lines (GET /api/recordings)"] = self.best(lambda: self.call("GET", "/api/recordings"))
        took["install state (GET /api/recordings/install-status)"] = self.best(lambda: self.call("GET", "/api/recordings/install-status"))
        took["audio tags (GET /api/voice/tags)"] = self.best(lambda: self.call("GET", "/api/voice/tags"))
        took["packs (GET /api/packs)"] = self.best(lambda: self.call("GET", "/api/packs"))
        for r in made:
            self.call("DELETE", f"/api/recordings/{r['id']}", query={"force": ["1"]})
        slow = {k: round(v) for k, v in took.items() if v > BUDGET[k]}
        self.assertEqual(slow, {}, "slower than the budget (ms): " + json.dumps({k: [round(took[k]), BUDGET[k]] for k in slow}))

    # ------------------------------------------------------------------ the work itself (not the PC's speed)
    def test_the_pack_folders_are_read_a_few_times_per_answer_not_once_per_line(self):
        lib = self.app.library
        for path in ("/api/recordings/install-status", "/api/voice/tags", "/api/packs", "/api/recordings",
                     "/api/conversations", "/api/voice"):
            with mock.patch.object(lib, "_read_listing", wraps=lib._read_listing) as reads:
                self.call("GET", path)
            self.assertLessEqual(reads.call_count, 2, path)
        with mock.patch.object(lib, "_read_listing", wraps=lib._read_listing) as reads:
            self.app.recording_install_status()
            self.app.voice.learned_tags()
        self.assertLessEqual(reads.call_count, 2)

    def test_a_save_copies_nothing_with_deepcopy(self):
        big = self.big_conv()
        with mock.patch.object(copy, "deepcopy", side_effect=AssertionError("deepcopy")), \
                mock.patch.object(packs.copy, "deepcopy", side_effect=AssertionError("deepcopy")):
            self.call("PUT", f"/api/conversations/{big['id']}", dict(big, notes="no deepcopy"))
            self.call("GET", "/api/conversations")

    def test_only_changed_dialogues_are_worked_out_again(self):
        big = self.big_conv()
        self.app.publish()
        with mock.patch.object(self.app, "for_game", wraps=self.app.for_game) as fg:
            self.app.publish()
        self.assertEqual(fg.call_count, 0)          # nothing changed: everything kept
        used_in = len(self.call("GET", "/api/conversations")["usage"]["playsThrough"].get(big["id"], []))
        with mock.patch.object(self.app, "for_game", wraps=self.app.for_game) as fg:
            self.call("PUT", f"/api/conversations/{big['id']}", dict(big, name=big["name"] + " (changed)"))
        self.assertLessEqual(fg.call_count, 1 + used_in)
        self.call("PUT", f"/api/conversations/{big['id']}", big)

    # ------------------------------------------------------------------ nothing changes
    def test_the_game_file_is_what_a_fresh_studio_writes(self):
        ev = self.call("GET", "/api/conversations")
        big = self.big_conv()
        # a custom line said in dialogues gets a new caption: every dialogue with it has to change
        said = max((k for k in ev["usage"]["lineSteps"] if k.startswith("custom:")), key=lambda k: len(ev["usage"]["lineSteps"][k]))
        self.assertGreater(len(ev["usage"]["lineSteps"][said]), 1)
        rec = self.app.recordings.store.by_line_key(said.split(":", 1)[1])
        try:
            self.call("PUT", f"/api/recordings/{rec['id']}", {"captions": {"eng": "A caption changed for the test."}})
            self.call("PUT", f"/api/conversations/{big['id']}", dict(big, chancePercent=35))
            kept = self.game_file_text()
            self.assertIn("A caption changed for the test.", kept)
            fresh = self.new_app()
            try:
                fresh.publish()
                self.assertEqual(self.game_file_text(), kept)
            finally:
                fresh.db.close()
            # the subtitle language changes: nothing kept is used
            self.app.settings["textLang"] = "ger"
            self.app.publish()
            ger = self.game_file_text()
            self.assertIn('"text": "ger: ', ger)
            self.assertNotIn('"text": "ger: ', kept)
            fresh = self.new_app()
            try:
                fresh.settings["textLang"] = "ger"
                fresh.publish()
                self.assertEqual(self.game_file_text(), ger)
            finally:
                fresh.db.close()
        finally:
            self.app.settings["textLang"] = "eng"
            self.call("PUT", f"/api/recordings/{rec['id']}", {"captions": {"eng": rec["captions"]["eng"]}})
            self.call("PUT", f"/api/conversations/{big['id']}", big)

    def test_a_change_made_outside_the_studio_is_seen(self):
        lib = self.app.library
        self.call("GET", "/api/conversations")
        folder = lib.folder_for("big_pack_03")
        p = os.path.join(folder, "pack.json")
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        saved = copy.deepcopy(data)
        try:
            # a script writes the pack file as a whole (a new file) ...
            data["conversations"][0]["name"] = "Renamed by a script"
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(p + ".tmp", p)
            items = self.call("GET", "/api/conversations")["items"]
            self.assertIn("Renamed by a script", [c["name"] for c in items])
            # ... or in place
            data["conversations"][0]["name"] = "Renamed again, in place"
            data["rotations"] = []
            time.sleep(0.05)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f)
            ev = self.call("GET", "/api/conversations")
            self.assertIn("Renamed again, in place", [c["name"] for c in ev["items"]])
            self.assertFalse([r for r in ev["rotations"] if r["pack"] == "big_pack_03"])
            self.assertFalse([rid for rid in ev["usage"]["rotations"] if rid in {r["id"] for r in saved["rotations"]}])
            self.app.publish()
            self.assertIn("Renamed again, in place", self.game_file_text())
        finally:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(saved, f, ensure_ascii=False, indent=1)
            self.call("GET", "/api/conversations")


class LineSearch(unittest.TestCase):
    """Searching the line list with words and a speaker (the line picker with a speaker picked): SQLite went through every
    line of that speaker and ran the whole word match again for each one, 8 to 10 seconds on the real line list for "a
    line of its own" with Damiane picked, 9 to 14 s on this made-up one. The match now runs once; the same lines come
    back in the same order."""

    @classmethod
    def setUpClass(cls):
        import random
        import sqlite3
        cls.tmp = tempfile.TemporaryDirectory()
        _game, cls.db_path, _ = build_fake(cls.tmp.name)
        c = sqlite3.connect(cls.db_path)
        rnd = random.Random(3)
        words = ("a the of its own line road storm rain night fire wolf cold hill camp blade horse bread ale tower gate "
                 "fog old friend enemy shadow light dark").split()
        start = c.execute("SELECT MAX(id) FROM lines").fetchone()[0] + 1
        for i in range(24000):
            voice = ("unique_damian", "unique_kliff", "unique_oongka")[i % 3]
            text = " ".join(rnd.choice(words) for _ in range(rnd.randint(4, 14)))
            key = f"synthetic_{i:06d}"
            c.execute("INSERT INTO lines(id, voice, key, speaker, text, source, tbl, category, scene, dlc, dur_ms, langs) "
                      "VALUES (?, ?, ?, ?, ?, 'aidialog', '', '', '', 0, 1500, ',en,')", (start + i, voice, key, voice, text))
            c.execute("INSERT INTO lines_fts(rowid, text, speaker, key) VALUES (?, ?, ?, ?)", (start + i, text, voice, key))
        c.commit()
        c.close()
        import linesdb
        cls.lines = linesdb.LinesDB(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        cls.lines.close()
        cls.tmp.cleanup()

    def expected(self, q, voices, n):
        """The first n lines the search without a speaker finds (in its order) that the speakers say, and how many."""
        import linesdb
        c = self.lines.conn()
        total = sum(1 for (v,) in c.execute("SELECT voice FROM lines WHERE id IN (SELECT rowid FROM lines_fts WHERE "
                                            "lines_fts MATCH ?)", (linesdb.fts_query(q),)) if v in voices)
        out, off = [], 0
        while len(out) < n:
            part = self.lines.search(q=q, offset=off, limit=500)
            out += [d["id"] for d in part["items"] if d["voice"] in voices]
            off += 500
            if off >= part["total"]:
                break
        return out[:n], total

    def test_words_and_a_speaker_are_quick_and_find_the_same(self):
        for q in ("zzqxw a line of its own", "a line of its own", "storm", "of the", "a"):
            for voice in ("unique_damian", "unique_kliff,unique_oongka"):
                t = time.perf_counter()
                got = self.lines.search(q=q, voice=voice, limit=100)
                ms = (time.perf_counter() - t) * 1000
                self.assertLess(ms, 1500, (q, voice))
                ids, total = self.expected(q, voice.split(","), 100)
                self.assertEqual(got["total"], total, (q, voice))
                self.assertEqual([d["id"] for d in got["items"]], ids, (q, voice))
        # with another filter (a group), sorted otherwise
        a = self.lines.search(q="a line of its own", group="main", sort="shortest", limit=500)
        b = [d for d in self.lines.search(q="a line of its own", sort="shortest", limit=500)["items"] if d["group"] == "main"]
        self.assertEqual([d["id"] for d in a["items"]], [d["id"] for d in b])


class JsonWriter(unittest.TestCase):
    """bridge.dumps_indent1 (with and without what it keeps) writes exactly json.dumps(..., ensure_ascii=False, indent=1)."""

    SHAPES = [{}, [], [[]], [{}], {"a": []}, {"a": {}}, {"a": [{}, {"x": 1}, {"x": 1.0}, {"x": True}, {"x": None}]},
              {1: 2, 2.5: "x", True: 1, False: 2, None: 0, "z\n\"q\\": "\x00\x1f é😀"},
              [1, -0.0, 1e100, 1.5e-7, float("nan"), float("inf"), -float("inf"), 2 ** 70, True, False, None, "x"],
              (1, (2, 3), []), {"k": [{"a": [1, {"b": []}]}, "s"]}, "plain", 5, 1.25, None, True,
              {"a": {"b": {"c": {}}}}, {"conversations": [{"id": "c_1", "steps": [{"a": 1}]}, {"id": "c_1", "steps": []}]}]

    def same(self, obj, kept=None):
        self.assertEqual(bridge.dumps_indent1(obj, kept), json.dumps(obj, ensure_ascii=False, indent=1))

    def test_every_shape(self):
        for obj in self.SHAPES:
            self.same(obj)
            new = {}
            self.same(obj, ({}, new))
            self.same(obj, (new, {}))

    def test_kept_entries_and_changed_ones(self):
        with tempfile.TemporaryDirectory() as d:
            data = os.path.join(d, "data")
            os.makedirs(data)
            bigdata.build_big(data, packs=3, lines=120, dialogues=60, rotations=6)
            for n in os.listdir(os.path.join(data, "packs")):
                with open(os.path.join(data, "packs", n, "pack.json"), encoding="utf-8") as f:
                    obj = json.load(f)
                first = {}
                self.same(obj, ({}, first))
                obj["conversations"][0]["name"] += " (changed)"
                obj["lines"][-1]["captions"]["eng"] = "New words."
                obj["rotations"].append({"id": "r_new", "members": []})
                self.same(obj, (first, {}))
            # what write_json_atomic writes, twice into the same file
            target = os.path.join(d, "x.json")
            bridge.write_json_atomic(target, obj)
            obj["lines"][0]["name"] = "Another name"
            bridge.write_json_atomic(target, obj)
            with open(target, encoding="utf-8") as f:
                self.assertEqual(f.read(), json.dumps(obj, ensure_ascii=False, indent=1))

    def test_what_cannot_be_written_is_refused_alike(self):
        for bad in ({(1, 2): 3}, {"a": object()}, [set()], {"conversations": [{"x": object()}]}):
            with self.assertRaises(TypeError):
                json.dumps(bad, ensure_ascii=False, indent=1)
            with self.assertRaises(TypeError):
                bridge.dumps_indent1(bad, ({}, {}))


if __name__ == "__main__":
    unittest.main()
