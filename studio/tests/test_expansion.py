"""Game lines only in the paid expansion "Charting the Unknown" (CONTRACT.md 6p): the one helper (the line index's dlc
column, never the key's name), "Base game only" in the line search, where dialogues and rotations use such lines, the
dialogue check's note, the counts on the Packs tab, swapping a use for a new custom line made from an ElevenLabs take
(the fake one, fake_elevenlabs.py), another take, undo, and what is refused. Through the real studio server; temporary
folders only, no network."""
import contextlib
import http.client
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
sys.path.insert(0, HERE)
import build_index as bi  # noqa: E402
import elevenlabs as el  # noqa: E402
import expansion as ex_mod  # noqa: E402
import packs as packs_mod  # noqa: E402
import settings as settings_mod  # noqa: E402
from fixture import build_fake, reset_studio  # noqa: E402
from linesdb import LinesDB  # noqa: E402
from recordings_api import RecordingsApi  # noqa: E402
from studio import ApiError, App, make_server  # noqa: E402
from test_recordings import FakeDecoder  # noqa: E402
import fake_elevenlabs as fe  # noqa: E402

FAKE_VGM = os.path.join(HERE, "fake_vgm.py")
EXP = {"speaker": "Kliff", "lineKey": "kliffstory_1700_dlc_player_00000", "voice": "unique_kliff"}      # expansion
HELLO = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}       # base game
WHERE = {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka"}
EXP_TEXT = "For now, it's only a field of sand."
EXP_KOR = "지금은 그저 모래밭일 뿐이야."


def st(base, **kw):
    return dict(base, pauseBeforeMs=kw.pop("pauseBeforeMs", 300), **kw)


class ExpansionLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.bridge = os.path.join(cls.tmp.name, "bridge", "CrimsonDialogue")
        cls.keys = os.path.join(cls.tmp.name, "appdata", "keys")
        cls.modpacks = os.path.join(cls.tmp.name, "original")
        os.makedirs(os.path.dirname(cls.bridge))
        os.makedirs(cls.modpacks)
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game, bridgeDir=cls.bridge))
        cls.fake = fe.FakeElevenLabs()
        rec_api = RecordingsApi(cls.data, keys_folder=cls.keys, is_game_running=lambda: False, error_cls=ApiError)
        rec_api.store.decoder = FakeDecoder()
        cls.app = App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM], recordings_api=rec_api,
                      elevenlabs_url=cls.fake.url, packs_dir=cls.modpacks)
        cls.srv = make_server(cls.app, 0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.fake.close()
        cls.app.db.close()
        cls.tmp.cleanup()

    def setUp(self):
        shutil.rmtree(self.bridge, ignore_errors=True)
        os.makedirs(self.bridge, exist_ok=True)
        shutil.rmtree(self.modpacks, ignore_errors=True)
        os.makedirs(self.modpacks)
        reset_studio(self.app)
        for p in ("voice-settings.json", ex_mod.SWAPS_FILE):
            if os.path.exists(os.path.join(self.data, p)):
                os.remove(os.path.join(self.data, p))
        shutil.rmtree(os.path.join(self.data, "voice-takes"), ignore_errors=True)
        self.app.voice.keys.delete(el.SERVICE)
        self.app.voice._models = self.app.voice._account = None
        self.app.settings.update(autoSaveToGame=True, authorMode=False, baseGameOnly=False)
        self.fake.requests.clear()
        self.fake.plan, self.fake.refuse_context = "creator", False

    # ------------------------------------------------------------------ helpers
    def call(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Host": f"127.0.0.1:{self.port}", "X-CDBanter-Studio": "1"}
        data = None
        if body is not None:
            data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        return r.status, json.loads(payload or b"{}")

    def ok(self, method, path, body=None):
        s, d = self.call(method, path, body)
        self.assertEqual(s, 200, d)
        return d

    def voices_ready(self):
        self.ok("POST", "/api/voice/key", {"key": fe.GOOD})
        self.ok("PUT", "/api/voice/characters", {sp: {"voiceId": "VoiceKliff0000000001", "voiceName": "Grizzled Captain",
                                                      "modelId": "eleven_multilingual_v2"} for sp in ("Kliff", "Oongka")})

    def take(self, text, use=None, **kw):
        body = dict({"text": text, "voiceId": "VoiceKliff0000000001", "voiceName": "Grizzled Captain",
                     "modelId": "eleven_multilingual_v2", "speaker": "Kliff", "fresh": True}, **kw)
        if use:
            body["forUse"] = use
        return self.ok("POST", "/api/voice/generate", body)["take"]

    def dialogue(self, steps, name="Sand talk", pack=None):
        body = {"name": name, "steps": steps, "trigger": {"kind": "interval", "minMinutes": 5, "maxMinutes": 9}}
        if pack:
            body["pack"] = pack
        return self.ok("POST", "/api/conversations", body)["item"]

    def tree(self):
        """A dialogue with the expansion line at the top, inside a branch's way, in its "otherwise" next to a base line,
        and once more at the end (the same line twice), plus a rotation with it as a single line."""
        c = self.dialogue([st(EXP, pauseBeforeMs=0), st(HELLO),
                           {"type": "branch", "branches": [{"if": {"present": ["Oongka"]}, "label": "", "steps": [st(EXP)]}],
                            "else": {"label": "", "steps": [st(WHERE), st(EXP, pauseBeforeMs=700, **{"if": {"present": ["Kliff"]}})]}},
                           st(EXP)])
        r = self.ok("POST", "/api/rotations", {"name": "Desert mutters", "members": [
            dict(EXP, type="line"), dict(HELLO, type="line"), {"type": "conversation", "id": c["id"]}]})["item"]
        return c, r

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return json.load(f)

    # ------------------------------------------------------------------ the one helper
    def test_the_helper_reads_the_index_column_only(self):
        self.assertTrue(self.app.needs_expansion("unique_kliff", EXP["lineKey"]))
        self.assertFalse(self.app.needs_expansion("unique_kliff", HELLO["lineKey"]))
        self.assertFalse(self.app.needs_expansion("unique_kliff", "no_such_line"))
        self.assertTrue(self.app.needs_expansion("", EXP["lineKey"], "Kliff"))          # a step without its voice
        # a line whose key says "_dlc_" but that the index has in the base game: not the expansion's
        db = os.path.join(self.tmp.name, "names.db")
        c = sqlite3.connect(db)
        c.executescript(bi.SCHEMA)
        c.executemany("INSERT INTO lines(id, voice, key, speaker, text, source, tbl, category, scene, dlc, dur_ms, langs) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(1, "unique_kliff", "kliffstory_1500_dlc_npc_00_00056", "Kliff", "Base.", "s", "sequencer", "", "", 0, 900, ",en,"),
                       (2, "unique_kliff", "aidialogstringinfo_hug_54138", "Kliff", "Hmm...", "s", "sequencer.dlc_01", "", "", 1, 900, ",en,")])
        c.commit()
        c.close()
        names = LinesDB(db)
        try:
            self.assertFalse(names.needs_expansion("unique_kliff", "kliffstory_1500_dlc_npc_00_00056"))
            self.assertTrue(names.needs_expansion("unique_kliff", "aidialogstringinfo_hug_54138"))
            self.assertEqual(names.expansion_keys(), {("unique_kliff", "aidialogstringinfo_hug_54138")})
        finally:
            names.close()

    def test_no_line_index_means_no_expansion_line(self):
        gone = App(os.path.join(self.tmp.name, "noindex"), db_path=os.path.join(self.tmp.name, "nothing.db"),
                   packs_dir=self.modpacks)
        self.assertFalse(gone.needs_expansion("unique_kliff", EXP["lineKey"]))

    # ------------------------------------------------------------------ "Base game only"
    def test_base_game_only_leaves_expansion_lines_out_of_counts_and_pages(self):
        everything = self.ok("GET", "/api/lines?voice=unique_kliff")
        base = self.ok("GET", "/api/lines?voice=unique_kliff&baseGameOnly=1")
        self.assertEqual(everything["total"] - base["total"], 1)
        self.assertIn(EXP["lineKey"], [x["key"] for x in everything["items"]])
        self.assertNotIn(EXP["lineKey"], [x["key"] for x in base["items"]])
        self.assertTrue(next(x for x in everything["items"] if x["key"] == EXP["lineKey"])["dlc"])
        self.assertEqual(self.ok("GET", "/api/lines?q=sand&baseGameOnly=true")["total"], 0)
        self.assertEqual(self.ok("GET", "/api/lines?q=sand")["total"], 1)
        # with the custom lines too: the game's count drops, the pages stay right
        self.ok("POST", "/api/recordings/write", {"speaker": "Kliff", "caption": "A line of my own.", "lang": "eng"})
        a = self.ok("GET", "/api/lines?tier=all&limit=2")
        b = self.ok("GET", "/api/lines?tier=all&limit=2&baseGameOnly=1")
        self.assertEqual((a["counts"]["game"] - b["counts"]["game"], b["counts"]["yours"]), (1, 1))
        self.assertEqual(b["total"], b["counts"]["game"] + 1)
        seen, off = [], 0
        while off < b["total"]:
            page = self.ok("GET", f"/api/lines?tier=all&limit=2&offset={off}&baseGameOnly=1")
            seen += [x["key"] for x in page["items"]]
            off += 2
        self.assertEqual(len(seen), b["total"])
        self.assertNotIn(EXP["lineKey"], seen)

    def test_the_choice_is_kept_in_the_settings(self):
        self.assertFalse(self.ok("GET", "/api/settings")["settings"]["baseGameOnly"])
        d = self.ok("PUT", "/api/settings", {"baseGameOnly": True})
        self.assertTrue(d["settings"]["baseGameOnly"])
        self.assertTrue(settings_mod.load(self.data, find_game=False)["baseGameOnly"])

    # ------------------------------------------------------------------ where they are used
    def test_every_use_is_found_with_its_place_and_the_lines_around_it(self):
        c, r = self.tree()
        d = self.ok("GET", "/api/expansion")
        paths = [(u["kind"], u["path"]) for u in d["uses"]]
        self.assertEqual(paths, [("conversation", "steps[0]"), ("conversation", "steps[2].branches[0].steps[0]"),
                                 ("conversation", "steps[2].else.steps[1]"), ("conversation", "steps[3]"),
                                 ("rotation", "members[0]")])
        self.assertEqual(d["count"], 5)
        self.assertEqual(d["byPack"], {packs_mod.DEFAULT_PACK_ID: 5})
        self.assertEqual(len({u["id"] for u in d["uses"]}), 5)                       # each place its own id
        self.assertEqual(d["uses"][0]["id"], f"my_lines:conversation:{c['id']}:steps[0]")
        u = d["uses"][2]
        self.assertEqual((u["text"], u["voiceSpeaker"], u["canSwap"], u["packName"], u["itemName"]),
                         (EXP_TEXT, "Kliff", True, "My lines", "Sand talk"))
        self.assertEqual(u["before"], [{"speaker": "Oongka", "text": "Where to?", "custom": False}])  # the way's own
        self.assertEqual(u["after"], [])
        self.assertEqual(u["position"], "line 2 of “otherwise” in branch 3")
        last = d["uses"][3]
        self.assertEqual([x["text"] for x in last["before"]], [EXP_TEXT, "Hello there."])       # the branch is passed
        first = d["uses"][0]
        self.assertEqual(([x["text"] for x in first["after"]], first["before"]), (["Hello there.", EXP_TEXT], []))
        self.assertEqual(first["start"], "Now and then, anywhere")
        rot = d["uses"][4]
        self.assertEqual((rot["itemId"], rot["position"], rot["before"]), (r["id"], "row 1", []))
        self.assertTrue(rot["lineId"])
        self.assertEqual(self.ok("GET", "/api/expansion?summary=1"), {"count": 5, "swaps": 0, "byPack": {"my_lines": 5}})
        # the Packs tab's counts
        p = self.ok("GET", "/api/packs")
        self.assertEqual(next(x for x in p["packs"] if x["id"] == "my_lines")["expansionUses"], 5)
        self.assertEqual(p["expansion"], {"count": 5, "swaps": 0})

    def test_the_dialogue_check_notes_each_expansion_line(self):
        c, _r = self.tree()
        w = [x for x in self.ok("POST", "/api/conversations/check", c)["warnings"] if x.get("expansion")]
        self.assertEqual([x["field"] for x in w], ["steps[0]", "steps[2].branches[0].steps[0]", "steps[2].else.steps[1]",
                                                   "steps[3]"])
        self.assertIn(ex_mod.EXPLAIN, w[0]["message"])
        plain = self.dialogue([st(HELLO)], name="Plain")
        self.assertFalse([x for x in self.ok("POST", "/api/conversations/check", plain)["warnings"] if x.get("expansion")])

    def test_original_pack_uses_are_counted_but_not_offered_without_author_mode(self):
        self.app.settings["authorMode"] = True
        p = self.ok("POST", "/api/packs", {"name": "Shipped", "tier": "cdbanter"})["item"]
        self.dialogue([st(EXP)], name="Shipped talk", pack=p["id"])
        self.app.settings["authorMode"] = False
        d = self.ok("GET", "/api/expansion")
        self.assertEqual((d["count"], d["byPack"]), (0, {p["id"]: 1}))
        self.app.settings["authorMode"] = True
        self.assertEqual(self.ok("GET", "/api/expansion")["count"], 1)

    # ------------------------------------------------------------------ generate with the words around it
    def test_generate_sends_the_words_around_it_without_a_line(self):
        self.voices_ready()
        d = self.ok("POST", "/api/voice/generate", {"text": "[tired] For now, it's only sand.", "voiceId": "VoiceKliff0000000001",
                                                     "modelId": "eleven_multilingual_v2", "speaker": "Kliff",
                                                     "previousText": "[calm] Hello there.", "nextText": "Where to?",
                                                     "contextName": "Sand talk", "forUse": "my_lines:conversation:c_x:steps[0]"})
        body = [r for r in self.fake.calls("/v1/text-to-speech/") if (r["body"] or {}).get("text")][-1]["body"]
        self.assertEqual((body["previous_text"], body["next_text"]), ("Hello there.", "Where to?"))   # no audio tags
        self.assertEqual((d["take"]["withContext"], d["take"]["forUse"]), ("Sand talk", "my_lines:conversation:c_x:steps[0]"))
        # at most 500 characters each
        s, e = self.call("POST", "/api/voice/generate", {"text": "Again.", "voiceId": "VoiceKliff0000000001",
                                                          "modelId": "eleven_multilingual_v2", "previousText": "x" * 501})
        self.assertEqual(s, 400, e)
        s, e = self.call("POST", "/api/voice/generate", {"text": "Again.", "voiceId": "VoiceKliff0000000001",
                                                          "modelId": "eleven_multilingual_v2", "nextText": ["no"]})
        self.assertEqual(s, 400, e)
        # a model that takes no lines around it gets none
        self.ok("POST", "/api/voice/generate", {"text": "Sand again.", "voiceId": "VoiceKliff0000000001", "modelId": "eleven_v3",
                                                 "previousText": "Hello there.", "fresh": True})
        body = [r for r in self.fake.calls("/v1/text-to-speech/") if (r["body"] or {}).get("text")][-1]["body"]
        self.assertNotIn("previous_text", body)

    # ------------------------------------------------------------------ swapping
    def test_swap_keeps_the_step_copies_captions_and_records_it(self):
        self.voices_ready()
        c, r = self.tree()
        d = self.ok("GET", "/api/expansion")
        use = d["uses"][2]                                   # in "otherwise", with its own wait and "Only if"
        t1 = self.take("[weary] For now, it's only a field of sand.", use=use["id"])
        t2 = self.take("[dry] For now, it's only sand.", use=use["id"])
        listed = self.ok("GET", "/api/expansion")["uses"][2]
        self.assertEqual([t["id"] for t in listed["takes"]], [t2["id"], t1["id"]])  # newest first, found again
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": t1["id"], "text": t1["text"],
                                                      "voice": EXP["voice"], "lineKey": EXP["lineKey"]})
        line = res["line"]
        self.assertEqual(line["captions"], {"eng": EXP_TEXT, "kor": EXP_KOR})          # the game's own subtitles
        self.assertEqual(line["autoTranslated"], [])                                   # none of them a machine's
        self.assertEqual(line["voiceText"], "[weary] For now, it's only a field of sand.")
        self.assertEqual((line["name"], line["speaker"], line["pack"]), (EXP_TEXT, "Kliff", "my_lines"))
        stored = self.ok("GET", f"/api/conversations/{c['id']}")["item"]
        step = stored["steps"][2]["else"]["steps"][1]
        self.assertEqual((step["lineKey"], step["soundFormat"], step["speaker"], step["pauseBeforeMs"], step["if"]),
                         (line["lineKey"], 1, "Kliff", 700, {"present": ["Kliff"]}))
        self.assertEqual(step["voice"], "cdb_kliff")
        self.assertGreater(step["durationMs"], 0)
        self.assertEqual(stored["steps"][0]["lineKey"], EXP["lineKey"])              # the other uses are untouched
        self.assertEqual(stored["steps"][3]["lineKey"], EXP["lineKey"])
        sw = res["swap"]
        self.assertEqual((sw["pack"], sw["kind"], sw["itemId"], sw["path"], sw["speaker"], sw["newLine"]),
                         ("my_lines", "conversation", c["id"], "steps[2].else.steps[1]", "Kliff", line["id"]))
        self.assertEqual(sw["old"]["voice"], "unique_kliff")
        self.assertEqual((sw["old"]["lineKey"], sw["old"]["text"]), (EXP["lineKey"], EXP_TEXT))
        self.assertEqual(sw["takes"], [t1["id"], t2["id"]])
        with open(os.path.join(self.data, ex_mod.SWAPS_FILE), encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual([k["id"] for k in kept], [sw["id"]])
        self.assertEqual(set(kept[0]), {"id", "createdAt", "pack", "kind", "itemId", "itemName", "path", "speaker", "old",
                                        "newLine", "text", "takes"})
        # the game's file has the new line there
        g = next(x for x in self.game_file()["conversations"] if x["id"] == c["id"])
        self.assertEqual(g["steps"][2]["else"]["steps"][1]["soundFormat"], 1)
        # the list now has four uses and one swap, with both takes and the one in use
        d = self.ok("GET", "/api/expansion")
        self.assertEqual((d["count"], len(d["swaps"])), (4, 1))
        v = d["swaps"][0]
        self.assertEqual((v["state"], v["inUse"], v["line"]["id"]), ("ok", t1["id"], line["id"]))
        self.assertEqual({t["id"] for t in v["takeItems"]}, {t1["id"], t2["id"]})
        self.assertEqual(v["before"], [{"speaker": "Oongka", "text": "Where to?", "custom": False}])
        # another take for this swap (made for its line: the dialogue around it is found by itself), then picked
        t3 = self.ok("POST", "/api/voice/generate", {"text": "[sigh] Only sand, for now.", "voiceId": "VoiceKliff0000000001",
                                                     "modelId": "eleven_multilingual_v2", "line": line["id"],
                                                     "fresh": True})["take"]
        body = [x for x in self.fake.calls("/v1/text-to-speech/") if (x["body"] or {}).get("text")][-1]["body"]
        self.assertEqual(body["previous_text"], "Where to?")
        res = self.ok("POST", f"/api/expansion/swaps/{sw['id']}/take", {"take": t3["id"]})
        self.assertEqual((res["swap"]["inUse"], res["swap"]["text"]), (t3["id"], "[sigh] Only sand, for now."))
        self.assertEqual(res["line"]["voiceText"], "[sigh] Only sand, for now.")
        self.assertEqual(res["swap"]["takes"], [t1["id"], t2["id"], t3["id"]])
        self.assertEqual(res["line"]["captions"]["eng"], EXP_TEXT)                       # the caption stays

    def test_swap_in_a_rotation_keeps_its_priority_and_conditions(self):
        self.voices_ready()
        r = self.ok("POST", "/api/rotations", {"name": "Mutters", "members": [
            dict(EXP, type="line", priority=5, when={"combat": "calm"}), dict(HELLO, type="line")]})["item"]
        use = next(u for u in self.ok("GET", "/api/expansion")["uses"] if u["itemId"] == r["id"])
        t = self.take("Only sand.", use=use["id"])
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": t["id"]})
        m = next(x for x in self.app.store.rotations() if x["id"] == r["id"])["members"][0]
        self.assertEqual(m, {"type": "line", "lineKey": res["line"]["lineKey"], "custom": True, "priority": 5,
                             "when": {"combat": "calm"}})
        u = self.ok("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")
        self.assertTrue(u["lineDeleted"])
        m = next(x for x in self.app.store.rotations() if x["id"] == r["id"])["members"][0]
        self.assertEqual(m, dict(EXP, type="line", priority=5, when={"combat": "calm"}))

    def test_undo_puts_the_game_line_back_and_deletes_the_unused_new_line(self):
        self.voices_ready()
        c, _r = self.tree()
        use = self.ok("GET", "/api/expansion")["uses"][2]
        t = self.take("Sand.", use=use["id"])
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": t["id"]})
        rid, sid = res["line"]["id"], res["swap"]["id"]
        u = self.ok("POST", f"/api/expansion/swaps/{sid}/undo")
        self.assertEqual((u["undone"], u["lineDeleted"]), (sid, True))
        step = self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"][2]["else"]["steps"][1]
        self.assertEqual(step, dict(EXP, pauseBeforeMs=700, durationMs=step["durationMs"], **{"if": {"present": ["Kliff"]}}))
        self.assertNotIn("soundFormat", step)
        self.assertEqual(self.call("GET", f"/api/recordings/{rid}")[0], 404)
        d = self.ok("GET", "/api/expansion")
        self.assertEqual((d["count"], d["swaps"]), (5, []))
        # a new line that something else uses too stays
        t = self.take("Sand once more.", use=use["id"])
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": t["id"]})
        line = res["line"]
        self.dialogue([dict(st(HELLO)), {"speaker": "Kliff", "lineKey": line["lineKey"], "voice": "cdb_kliff",
                                         "soundFormat": 1, "pauseBeforeMs": 0, "durationMs": line["durationMs"]}],
                      name="Also says it")
        u = self.ok("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")
        self.assertFalse(u["lineDeleted"])
        self.assertEqual(self.call("GET", f"/api/recordings/{line['id']}")[0], 200)

    def test_undo_follows_a_moved_step_and_refuses_when_it_cannot_tell(self):
        self.voices_ready()
        c = self.dialogue([st(HELLO, pauseBeforeMs=0), st(EXP)])
        use = self.ok("GET", "/api/expansion")["uses"][0]
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": self.take("Sand.", use=use["id"])["id"]})
        conv = self.ok("GET", f"/api/conversations/{c['id']}")["item"]
        conv["steps"] = list(reversed(conv["steps"]))                       # the new line moved to the top
        self.ok("PUT", f"/api/conversations/{c['id']}", conv)
        self.assertEqual(self.ok("GET", "/api/expansion")["swaps"][0]["state"], "ok")
        self.ok("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")
        steps = self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"]
        self.assertEqual([s["lineKey"] for s in steps], [EXP["lineKey"], HELLO["lineKey"]])
        # the new line twice in the dialogue: which one to put back cannot be told
        use = self.ok("GET", "/api/expansion")["uses"][0]
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": self.take("Sand!", use=use["id"])["id"]})
        conv = self.ok("GET", f"/api/conversations/{c['id']}")["item"]
        new_step, hello = conv["steps"]
        conv["steps"] = [hello, new_step, dict(new_step)]          # not at its place, and there twice
        self.ok("PUT", f"/api/conversations/{c['id']}", conv)
        s, e = self.call("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")
        self.assertEqual(s, 409, e)
        self.assertEqual(self.ok("GET", "/api/expansion")["swaps"][0]["state"], "moved")
        # forgetting it changes nothing else
        before = self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"]
        self.ok("DELETE", f"/api/expansion/swaps/{res['swap']['id']}")
        self.assertEqual(self.ok("GET", "/api/expansion")["swaps"], [])
        self.assertEqual(self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"], before)

    def test_a_changed_place_is_refused_and_nothing_is_made(self):
        self.voices_ready()
        c = self.dialogue([st(EXP, pauseBeforeMs=0), st(HELLO)])
        use = self.ok("GET", "/api/expansion")["uses"][0]
        t = self.take("Sand.", use=use["id"])
        conv = self.ok("GET", f"/api/conversations/{c['id']}")["item"]
        conv["steps"] = list(reversed(conv["steps"]))                  # another line is at that place now
        self.ok("PUT", f"/api/conversations/{c['id']}", conv)
        n = len(self.app.recordings.store.all())
        s, e = self.call("POST", "/api/expansion/swap", {"use": use["id"], "take": t["id"]})
        self.assertEqual(s, 409, e)
        self.assertIn("changed since the list was made", e["error"])
        self.assertEqual(len(self.app.recordings.store.all()), n)
        self.assertEqual([x["lineKey"] for x in self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"]],
                         [HELLO["lineKey"], EXP["lineKey"]])
        # the same expansion line moved to that place is still refused when the page says which line it saw there
        conv["steps"] = [st(EXP, pauseBeforeMs=0), st(HELLO)]
        self.ok("PUT", f"/api/conversations/{c['id']}", conv)
        s, e = self.call("POST", "/api/expansion/swap", {"use": use["id"], "take": t["id"], "lineKey": HELLO["lineKey"]})
        self.assertEqual(s, 409, e)
        # a dialogue that is gone, an unknown place, no take
        self.assertEqual(self.call("POST", "/api/expansion/swap", {"use": "my_lines:conversation:c_gone:steps[0]",
                                                                   "take": t["id"]})[0], 404)
        self.assertEqual(self.call("POST", "/api/expansion/swap", {"use": "nonsense", "take": t["id"]})[0], 400)
        self.assertEqual(self.call("POST", "/api/expansion/swap", {"use": use["id"]})[0], 400)
        self.assertEqual(self.call("POST", "/api/expansion/swaps/sw_0000000000/undo")[0], 404)

    def test_the_original_pack_is_read_only_here(self):
        self.voices_ready()
        self.app.settings["authorMode"] = True
        p = self.ok("POST", "/api/packs", {"name": "Shipped", "tier": "cdbanter"})["item"]
        c = self.dialogue([st(EXP)], name="Shipped talk", pack=p["id"])
        use_id = ex_mod.use_id(p["id"], "conversation", c["id"], "steps[0]")
        t = self.take("Sand.", use=use_id)
        self.app.settings["authorMode"] = False
        n = len(self.app.recordings.store.all())
        s, e = self.call("POST", "/api/expansion/swap", {"use": use_id, "take": t["id"]})
        self.assertEqual(s, 403, e)
        self.assertEqual(len(self.app.recordings.store.all()), n)
        # in author mode it may be changed; without it again, neither undo nor another take
        self.app.settings["authorMode"] = True
        res = self.ok("POST", "/api/expansion/swap", {"use": use_id, "take": t["id"]})
        self.app.settings["authorMode"] = False
        self.assertEqual(self.call("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")[0], 403)
        self.assertEqual(self.call("POST", f"/api/expansion/swaps/{res['swap']['id']}/take", {"take": t["id"]})[0], 403)

    def test_a_step_said_by_whoever_you_control_gets_the_lines_own_speaker(self):
        self.voices_ready()
        c = self.dialogue([st(EXP, speaker="controlled", pauseBeforeMs=0)])
        use = self.ok("GET", "/api/expansion")["uses"][0]
        self.assertEqual((use["speaker"], use["voiceSpeaker"], use["canSwap"]), ("controlled", "Kliff", True))
        res = self.ok("POST", "/api/expansion/swap", {"use": use["id"], "take": self.take("Sand.", use=use["id"])["id"]})
        self.assertEqual(self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"][0]["speaker"], "Kliff")
        self.ok("POST", f"/api/expansion/swaps/{res['swap']['id']}/undo")
        self.assertEqual(self.ok("GET", f"/api/conversations/{c['id']}")["item"]["steps"][0]["speaker"], "controlled")


class ReleaseStop(unittest.TestCase):
    """release\\release_check.py and make_release.py stop when the Original Pack plays a line only in the expansion,
    and when the line index to tell it is missing."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        sys.path.insert(0, os.path.join(os.path.dirname(STUDIO), "release"))
        import release_check
        cls.rc = release_check

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def packs(self, steps, members=()):
        root = tempfile.mkdtemp(dir=self.tmp.name)
        os.makedirs(os.path.join(root, "packs", "story"))
        with open(os.path.join(root, "packs", "story", "pack.json"), "w", encoding="utf-8") as f:
            json.dump({"format": 1, "id": "story", "name": "Story", "lines": [],
                       "conversations": [{"id": "c_one", "name": "One", "steps": steps}],
                       "rotations": [{"id": "r_one", "name": "Rot", "members": list(members)}] if members else [],
                       "areas": []}, f)
        return os.path.join(root, "packs")

    def test_expansion_lines_in_the_original_pack_stop_the_build(self):
        bad = self.packs([dict(HELLO), {"type": "branch", "branches": [{"if": {}, "steps": [dict(EXP)]}]}],
                         [dict(EXP, type="line")])
        found = self.rc.expansion_problems(bad, self.db)
        self.assertEqual(len(found), 2)
        self.assertIn("c_one", found[0])
        self.assertIn("Charting the Unknown", found[0])
        self.assertEqual(self.rc.expansion_problems(self.packs([dict(HELLO)]), self.db), [])
        # a missing line index is said, never passed
        missing = self.rc.expansion_problems(bad, os.path.join(self.tmp.name, "no.db"))
        self.assertEqual(len(missing), 1)
        self.assertIn("line index", missing[0])
        # the check of a folder (or zip) with packs in it lists them to fix
        rep = self.rc.check_path(os.path.dirname(bad), db=self.db)
        self.assertEqual(len([m for m in rep.must if m[1] == "expansion line"]), 2)
        rep = self.rc.check_path(os.path.dirname(bad), db=os.path.join(self.tmp.name, "no.db"))
        self.assertTrue([m for m in rep.must if m[1] == "line index missing"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.rc.main(["--db", self.db, os.path.dirname(bad)]), 1)
        self.assertIn("[expansion line]", out.getvalue())

    def test_make_release_stops_before_the_zips(self):
        sys.path.insert(0, os.path.join(os.path.dirname(STUDIO), "release"))
        import make_release
        bad = self.packs([dict(EXP)])
        with self.assertRaises(make_release.BuildError) as cm:
            make_release.check_expansion(os.path.dirname(bad), self.db, make_release.Log())
        self.assertIn("Charting the Unknown", str(cm.exception))
        with self.assertRaises(make_release.BuildError) as cm:
            make_release.check_expansion(os.path.dirname(bad), os.path.join(self.tmp.name, "no.db"), make_release.Log())
        self.assertIn("line index", str(cm.exception))
        with contextlib.redirect_stdout(io.StringIO()):
            make_release.check_expansion(os.path.dirname(self.packs([dict(HELLO)])), self.db, make_release.Log())


if __name__ == "__main__":
    unittest.main()
