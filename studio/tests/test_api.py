"""The HTTP API end to end: real server on a free port, temporary database, fake game, fake plugin."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest

from fixture import FAKE_VGM, build_fake, own_pack_file
from test_bridge import FakePlugin, wait_for
import settings as settings_mod
from studio import VERSION, App, make_server


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.bridge = os.path.join(cls.game, "bin64", "CrimsonDialogue")
        os.makedirs(os.path.join(cls.game, "bin64"))
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game))
        cls.app = App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM])
        cls.srv = make_server(cls.app, 0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.app.db.close()
        cls.tmp.cleanup()

    def call(self, method, path, body=None, headers=None, raw=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        if raw:
            return r.status, r.getheader("Content-Type"), payload
        return r.status, json.loads(payload or b"{}")

    # ------------------------------------------------------------ lines
    def test_info_and_meta(self):
        s, d = self.call("GET", "/api/info")
        self.assertEqual(s, 200)
        self.assertTrue(d["database"]["ok"])
        self.assertTrue(d["audio"]["ok"])
        self.assertEqual(d["database"]["stats"]["lines"], 9)
        self.assertEqual([t["kind"] for t in d["triggers"]][:3], ["interval", "idle", "rotation"])  # "by itself" first
        self.assertEqual({t["group"] for t in d["triggers"]}, {g["name"] for g in d["triggerGroups"]})
        self.assertEqual(len(d["triggers"]), 29)            # 0.6.0: during a cutscene; 0.5.0: someone says something, a cutscene ends; 0.5.2: the weather turns, a part of the day begins; 0.6.3: the body temperature changes; 0.6.7: after a Visione memory; 0.6.8: after defeating a boss
        self.assertEqual({c["group"] for c in d["conditions"]}, {g["name"] for g in d["conditionGroups"]})
        self.assertIn("questsDone", [c["name"] for c in d["conditions"]])
        # the version comes from studio.py (no test to edit on every release); the README's title says the same
        self.assertEqual(d["version"], VERSION)
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as f:
            self.assertEqual(f.readline().strip(), "# Crimson Dialogue Studio " + VERSION)
        s, m = self.call("GET", "/api/meta")
        self.assertEqual({k["label"] for k in m["kinds"]}, {"Hello", "Reply following"})
        self.assertEqual(m["speakers"][0]["group"], "main")
        self.assertEqual(sorted(m["mainKinds"]), ["Kliff", "Oongka"])

    def test_search_and_filters(self):
        s, d = self.call("GET", "/api/lines?q=where")
        self.assertEqual((s, d["total"], d["items"][0]["speaker"]), (200, 1, "Oongka"))
        self.assertEqual(d["items"][0]["kinds"][0]["label"], "Reply following")
        self.assertEqual(self.call("GET", "/api/lines?q=hel")[1]["total"], 2)            # word start
        self.assertEqual(self.call("GET", "/api/lines?q=questdialog_quest_05158")[1]["total"], 1)  # an id
        self.assertEqual(self.call("GET", "/api/lines?q=%22home+in+ruin%22")[1]["total"], 1)   # a phrase
        self.assertEqual(self.call("GET", "/api/lines?voice=unique_kliff")[1]["total"], 3)
        self.assertEqual(self.call("GET", "/api/lines?group=main")[1]["total"], 5)
        self.assertEqual(self.call("GET", "/api/lines?kind=1000000")[1]["total"], 2)
        self.assertEqual(self.call("GET", "/api/lines?scene=kliffstory_1700_dlc")[1]["total"], 1)
        self.assertEqual(self.call("GET", "/api/lines?source=questdialog")[1]["total"], 1)
        self.assertEqual(self.call("GET", "/api/lines?lang=fr")[1]["total"], 1)
        self.assertEqual(self.call("GET", "/api/lines?hasText=0")[1]["total"], 2)
        page1 = self.call("GET", "/api/lines?limit=4&sort=shortest")[1]
        page2 = self.call("GET", "/api/lines?limit=4&offset=4&sort=shortest")[1]
        self.assertEqual(page1["total"], 9)
        self.assertFalse({i["id"] for i in page1["items"]} & {i["id"] for i in page2["items"]})
        durs = [i["durMs"] for i in page1["items"] + page2["items"]]
        self.assertEqual(durs, sorted(durs))
        self.assertEqual(self.call("GET", "/api/lines?q=%22%22%22*()")[0], 200)  # odd input does not break

    def test_line_detail_resolve_scenes(self):
        lid = self.call("GET", "/api/lines?q=where")[1]["items"][0]["id"]
        s, d = self.call("GET", f"/api/lines/{lid}")
        self.assertEqual(d["texts"], {"eng": "Where to?", "kor": "어디로?"})
        self.assertEqual(self.call("GET", "/api/lines/99999")[0], 404)
        s, d = self.call("POST", "/api/resolve", {"items": [
            {"voice": "unique_oongka", "key": "aidialogstringinfo_reply_following_43210"},
            {"speaker": "Kliff", "key": "aidialogstringinfo_hello_00001"},
            {"voice": "nobody", "key": "nothing"}]})
        self.assertEqual(d["items"][0]["durMs"], 1830)
        self.assertEqual(d["items"][1]["voice"], "unique_kliff")
        self.assertIsNone(d["items"][2])
        self.assertEqual(self.call("GET", "/api/scenes?q=kliff")[1]["items"][0]["scene"], "kliffstory_1700_dlc")

    def test_audio(self):
        lid = self.call("GET", "/api/lines?q=where")[1]["items"][0]["id"]
        runs = os.path.join(self.data, "cache", "runs.txt")
        before = open(runs).read().count("1") if os.path.exists(runs) else 0
        s, ctype, body = self.call("GET", f"/api/audio/{lid}?lang=ko", raw=True)
        self.assertEqual((s, ctype, body[:4]), (200, "audio/wav", b"RIFF"))
        s, ctype, body2 = self.call("GET", f"/api/audio/{lid}?lang=ko", raw=True)
        self.assertEqual(body, body2)
        self.assertEqual(open(runs).read().count("1") - before, 1)  # second time came from the cache
        s, _, part = self.call("GET", f"/api/audio/{lid}?lang=ko", raw=True, headers={"Range": "bytes=0-9"})
        self.assertEqual((s, part), (206, body[:10]))
        self.assertEqual(self.call("GET", f"/api/audio/{lid}?lang=fr")[0], 404)
        self.assertEqual(self.call("POST", "/api/cache/clear")[1]["removed"], 1)

    def test_audio_when_game_files_moved(self):
        lid = self.call("GET", "/api/lines?q=anne")[1]["items"][0]["id"]
        a = self.app.db.audio(lid, "en")
        broken = dict(a, offset=a["offset"] + 1)
        from audio import AudioError
        with self.assertRaises(AudioError) as cm:
            self.app.audio.wav(broken)
        self.assertIn("rebuild the index", str(cm.exception))

    # ------------------------------------------------------------ conversations
    def test_conversation_crud_and_game_file(self):
        self.assertFalse(os.path.exists(self.bridge))  # nothing written before the first save
        conv = {"name": "On the road", "notes": "test", "steps": [
            {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka",
             "pauseBeforeMs": 0, "durationMs": 1830}],
            "trigger": {"kind": "interval", "minMinutes": 5, "maxMinutes": 15},
            "conditions": {"speakersPresent": ["Kliff", "Oongka"], "cooldownMinutes": 10, "chancePercent": 50}}
        s, d = self.call("POST", "/api/conversations", conv)
        self.assertEqual(s, 200)
        c = d["item"]
        self.assertRegex(c["id"], r"^c_[0-9a-f]{4}$")
        self.assertTrue(d["publish"]["ok"], d["publish"])
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            game = json.load(f)
        self.assertEqual(game["contract"], 2)
        self.assertEqual(game["defaults"]["minGapSeconds"], 90)
        g = next(x for x in game["conversations"] if x["id"] == c["id"])
        self.assertEqual(set(g), {"id", "name", "enabled", "notes", "pack", "steps", "trigger", "when", "chancePercent",
                                  "repeat", "priority", "setFlags", "clearFlags"})
        self.assertEqual(g["trigger"], {"kind": "interval", "minMinutes": 5, "maxMinutes": 15})
        # sent in the old shape: read as contract 2 (CONTRACT.md section 1)
        self.assertEqual(g["when"], {"present": ["Kliff", "Oongka"]})
        self.assertEqual(g["repeat"], {"mode": "always", "times": 1, "cooldownMinutes": 10})
        self.assertEqual(g["chancePercent"], 50)
        self.assertEqual(g["steps"][0]["durationMs"], 1830)
        # the plugin has no line database: each step is written with its subtitle text
        self.assertEqual(g["steps"][0]["text"], "Where to?")
        self.assertEqual(set(g["steps"][0]), {"speaker", "lineKey", "voice", "pauseBeforeMs", "durationMs", "text"})

        c["steps"].append({"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "pauseBeforeMs": 500, "durationMs": 1000})
        c["trigger"] = {"kind": "near_point", "x": 1.5, "y": 2, "z": -3, "radius": 40}
        c["enabled"] = False
        s, d = self.call("PUT", f"/api/conversations/{c['id']}", c)
        self.assertEqual((s, len(d["item"]["steps"]), d["item"]["enabled"]), (200, 2, False))
        self.assertEqual(d["item"]["trigger"], {"kind": "near_point", "x": 1.5, "y": 2, "z": -3, "radius": 40})

        s, d = self.call("POST", f"/api/conversations/{c['id']}/duplicate")
        dup = d["item"]
        self.assertEqual(dup["name"], "On the road (copy)")
        self.assertNotEqual(dup["id"], c["id"])
        ids = [x["id"] for x in self.call("GET", "/api/conversations")[1]["items"]]
        self.assertIn(dup["id"], ids)

        self.assertEqual(self.call("DELETE", f"/api/conversations/{dup['id']}")[0], 200)
        self.assertEqual(self.call("GET", f"/api/conversations/{dup['id']}")[0], 404)
        self.assertEqual(self.call("DELETE", f"/api/conversations/{dup['id']}")[0], 404)
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            game = json.load(f)
        self.assertNotIn(dup["id"], [x["id"] for x in game["conversations"]])
        # a step saved without a voice gets it from the line database, and its text
        st = next(x for x in game["conversations"] if x["id"] == c["id"])["steps"][1]
        self.assertEqual((st["voice"], st["text"], st["durationMs"]), ("unique_kliff", "Hello there.", 1000))
        # the copy kept in the studio's own folder is not changed by this
        with open(own_pack_file(self.data), encoding="utf-8") as f:
            own = next(x for x in json.load(f)["conversations"] if x["id"] == c["id"])
        self.assertNotIn("text", own["steps"][0])
        self.assertEqual(sorted(f for f in os.listdir(self.bridge) if f.endswith(".tmp")), [])

    def test_conversation_validation(self):
        bad = {"name": "x", "steps": [{"speaker": "Bob", "lineKey": "", "pauseBeforeMs": -1}],
               "trigger": {"kind": "interval", "minMinutes": 30, "maxMinutes": 10},
               "conditions": {"chancePercent": 140, "speakersPresent": ["Yann"]}}
        s, d = self.call("POST", "/api/conversations", bad)
        self.assertEqual(s, 400)
        for k in ("steps[0].speaker", "steps[0].lineKey", "steps[0].pauseBeforeMs", "trigger.maxMinutes",
                  "chancePercent", "when.present"):
            self.assertIn(k, d["errors"])
        self.assertEqual(self.call("POST", "/api/conversations", {"trigger": {"kind": "teleport"}})[0], 400)
        self.assertEqual(self.call("PUT", "/api/conversations/c_zzzz", {"name": "x"})[0], 404)

    # ------------------------------------------------------------ game
    def test_game_requests_through_the_api(self):
        s, d = self.call("GET", "/api/game")
        self.assertFalse(d["connected"])
        s, d = self.call("POST", "/api/game/request", {"action": "say_kind", "speaker": "Oongka", "kindKey": 1000035})
        self.assertEqual(s, 409)
        with FakePlugin(self.bridge, start_seq=40) as p:
            s, d = self.call("GET", "/api/game")
            self.assertTrue(d["connected"])
            self.assertEqual([x["name"] for x in d["speakers"]], ["Oongka", "Kliff"])
            s, d = self.call("POST", "/api/game/request", {"action": "say_kind", "speaker": "Oongka", "kindKey": 1000035})
            self.assertEqual((s, d["request"]["seq"]), (200, 41))
            st = wait_for(lambda: (lambda g: g if (g["lastRequest"] or {}).get("seq") == 41 else None)(self.call("GET", "/api/game")[1]))
            self.assertTrue(st["lastRequest"]["ok"])
            s, d = self.call("POST", "/api/game/request", {"action": "say_line", "speaker": "Kliff", "lineKey": "x"})
            self.assertEqual(s, 409)
            self.assertIn("does not offer this", d["error"])
            self.assertEqual(p.handled[-1]["seq"], 41)
        with FakePlugin(self.bridge, supports=["say_kind", "say_line", "play_conversation", "stop"], start_seq=50):
            # "say this line": the studio adds the voice file, the subtitle and the length for the plugin
            s, d = self.call("POST", "/api/game/request", {"action": "say_line", "speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001"})
            self.assertEqual(s, 200, d)
            r = d["request"]
            self.assertEqual((r["voice"], r["text"], r["durationMs"]), ("unique_kliff", "Hello there.", 1000))
            # a line the database does not know is still sent as asked, without the extras
            s, d = self.call("POST", "/api/game/request", {"action": "say_line", "speaker": "Kliff", "lineKey": "nope"})
            self.assertEqual(s, 200, d)
            self.assertNotIn("voice", d["request"])

    # ------------------------------------------------------------ settings, safety, page
    def test_settings(self):
        s, d = self.call("PUT", "/api/settings", {"port": "abc"})
        self.assertEqual(s, 400)
        self.assertIn("port", d["errors"])
        s, d = self.call("PUT", "/api/settings", {"voiceLang": "ko", "unknown": 1})
        self.assertEqual((s, d["settings"]["voiceLang"]), (200, "ko"))
        self.assertTrue(d["bridgeFolder"].endswith(os.path.join("bin64", "CrimsonDialogue")))
        self.assertEqual(settings_mod.load(self.data)["voiceLang"], "ko")
        self.call("PUT", "/api/settings", {"voiceLang": "en"})

    def test_only_local_pages_may_call(self):
        self.assertEqual(self.call("GET", "/api/info", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.call("POST", "/api/conversations", {}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.call("GET", "/api/info", headers={"Host": f"localhost:{self.port}"})[0], 200)

    def test_page_and_errors(self):
        s, ctype, body = self.call("GET", "/", raw=True)
        self.assertEqual(s, 200)
        self.assertIn(b"Crimson Dialogue Studio", body)
        for path in ("/app.js", "/style.css", "/vendor/vue.js"):
            self.assertEqual(self.call("GET", path, raw=True)[0], 200, path)
        self.assertEqual(self.call("GET", "/../studio.py", raw=True)[0], 404)
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)

    def test_no_database_message(self):
        app = App(os.path.join(self.tmp.name, "empty"), db_path=os.path.join(self.tmp.name, "none.db"))
        info = app.info()
        self.assertFalse(info["database"]["ok"])
        self.assertIn("rebuild_index.bat", info["database"]["message"])


if __name__ == "__main__":
    unittest.main()
