"""The web API for contract 2: catalogue, checks, bulk changes, packs, game settings, publishing in the version
the plugin reads, the game panel's data (state.json 'now', memory files) and the new requests. Everything runs
against temporary folders; the bridge folder is a temporary one, never the game's."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

from catfixture import write_sources
from fixture import FAKE_VGM, build_fake
from test_bridge import FakePlugin, wait_for
import settings as settings_mod
from bridge import now_ms, write_json_atomic
from studio import App, make_server

STEP = {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka"}
PID = "9f31c2a7d04e11b6"
ALL = ["say_kind", "say_line", "play_conversation", "stop", "set_flag", "reset_played", "set_setting", "test_trigger",
       "trigger:enter_region", "when:present"]


class Plugin2(FakePlugin):
    """A contract 2 plugin: state.json with 'now', 'playthrough', 'waiting', 'recent' and a memory file. `extra`: more
    of state.json, written over the rest (a later plugin's fields)."""

    def __init__(self, folder, extra=None, **kw):
        kw.setdefault("supports", ALL)
        self.extra = extra or {}
        super().__init__(folder, contract=2, **kw)

    def write_state(self, updated=None):
        os.makedirs(self.folder, exist_ok=True)
        st = {"contract": 2, "plugin": "test2", "updatedMs": updated or now_ms(), "gameBuild": "2.05.00",
              "ready": True, "problem": "", "supports": self.supports, "lastRequest": self.last,
              "speakers": [{"id": "101", "name": "Kliff", "controlled": True, "canSpeak": True}]}
        st.update({"now": {"inPlay": True, "why": "", "playingAs": "Kliff", "present": ["Kliff", "Oongka"],
                           "position": [-9763.2, 646.0, 174.5], "regions": [1102, 14000, 99999], "combat": False,
                           "gameTalking": False, "quietForSeconds": 42, "inspecting": None},
                   "playthrough": {"id": PID, "clock": 412, "memoryFile": f"memory\\{PID}.json"},
                   "settings": {"autoPlay": True, "minGapSeconds": 120},
                   "waiting": [{"id": "c_x", "name": "X", "forSeconds": 3, "blockedBy": "the game is talking"}, "junk"],
                   "recent": [{"ms": now_ms(), "id": "c_x", "what": "skipped: chance"}]})
        st.update(self.extra)
        write_json_atomic(os.path.join(self.folder, "state.json"), st)


class Api2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.bridge = os.path.join(cls.tmp.name, "bridge", "CDBanter")
        os.makedirs(os.path.dirname(cls.bridge))
        story, places = write_sources(os.path.join(cls.tmp.name, "src"))
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game, bridgeDir=cls.bridge,
                                         storyCatalog=story, placesCatalog=places))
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

    def setUp(self):
        shutil.rmtree(self.bridge, ignore_errors=True)

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        return r.status, json.loads(payload or b"{}")

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return json.load(f)

    # ------------------------------------------------------------ catalogue
    def test_a_catalogue_missing_then_built(self):
        if os.path.exists(self.app.catalog.path):
            os.remove(self.app.catalog.path)
        s, d = self.call("GET", "/api/info")
        self.assertFalse(d["catalog"]["ok"])
        self.assertIn("not built yet", d["catalog"]["message"])
        s, d = self.call("GET", "/api/catalog/search?type=quest&q=dawn")
        self.assertEqual(s, 503)
        self.assertIn("not built yet", d["error"])
        # the rest keeps working without it
        s, d = self.call("POST", "/api/conversations", {"name": "no catalogue", "steps": [STEP],
                                                         "trigger": {"kind": "enter_region", "regions": [1102]}})
        self.assertEqual(s, 200, d)
        d = self.call("POST", "/api/conversations/check", d["item"])[1]
        self.assertEqual((d["errors"], d["warnings"]), ({}, []))
        s, d = self.call("POST", "/api/catalog/build")
        self.assertEqual((s, d["counts"]["quests"]), (200, 15))
        s, d = self.call("GET", "/api/catalog/search?type=quest&afterStory=21")
        self.assertEqual([i["key"] for i in d["items"]], [1000099])
        s, d = self.call("GET", "/api/catalog/search?type=region&town=1")
        self.assertEqual(d["total"], 2)
        s, d = self.call("POST", "/api/catalog/resolve", {"quest": [1000597, "x", 5], "region": [1102], "bad": [1]})
        self.assertEqual(sorted(d["quest"]), ["1000597"])
        self.assertEqual(d["region"]["1102"]["label"], "City of Pailune")
        self.assertEqual(self.call("GET", "/api/catalog/search?type=monster")[0], 400)
        s, d = self.call("POST", "/api/conversations/check", {"name": "w", "when": {"questsDone": [1000099],
                                                                                     "questsNotDone": [1000597]}})
        self.assertIn("may never be open", d["warnings"][0]["message"])
        s, d = self.call("POST", "/api/conversations/check", {"name": "w", "chancePercent": 300})
        self.assertIn("chancePercent", d["errors"])

    # ------------------------------------------------------------ conversations
    def test_publish_contract_2_with_defaults_and_warnings_on_save(self):
        s, d = self.call("POST", "/api/conversations", {"name": "Back in Pailune", "pack": "story", "steps": [STEP],
                                                         "trigger": {"kind": "enter_region", "regions": [1102]},
                                                         "when": {"present": ["Kliff", "Oongka"], "questsDone": [1000597],
                                                                  "questsNotDone": [1000099]},
                                                         "repeat": {"mode": "once"}, "setFlags": ["pailune_done"]})
        self.assertEqual(s, 200, d)
        self.assertIn("version", d)
        g = self.game_file()
        self.assertEqual(g["contract"], 2)
        self.assertEqual(set(g["defaults"]), {"autoPlay", "quietAfterGameTalkSeconds", "quietAfterLoadSeconds", "minGapSeconds",
                                              "waitForOpeningSeconds", "replayCutOffWithinSeconds", "hearingRangeMeters",
                                              "combatOverSeconds", "chanceScalePercent"})
        c = next(x for x in g["conversations"] if x["id"] == d["item"]["id"])
        self.assertEqual((c["trigger"], c["when"]["questsDone"], c["repeat"]["mode"], c["pack"]),
                         ({"kind": "enter_region", "regions": [1102]}, [1000597], "once", "story"))
        self.assertEqual(c["steps"][0]["text"], "Where to?")
        item = dict(d["item"], when={"questsDone": [1000099], "questsNotDone": [1000597]})
        s, d = self.call("PUT", f"/api/conversations/{item['id']}", item)
        self.assertIn("may never be open", d["warnings"][0]["message"])

    def test_defaults(self):
        s, d = self.call("PUT", "/api/defaults", {"minGapSeconds": 45, "autoPlay": False})
        self.assertEqual((s, d["defaults"]["minGapSeconds"]), (200, 45))
        self.assertEqual(self.game_file()["defaults"]["autoPlay"], False)
        s, d = self.call("PUT", "/api/defaults", {"chanceScalePercent": 999})
        self.assertEqual(s, 400)
        self.assertIn("0 to 300", d["errors"]["chanceScalePercent"])
        self.assertEqual(self.call("GET", "/api/defaults")[1]["defaults"]["minGapSeconds"], 45)
        self.call("PUT", "/api/defaults", {"minGapSeconds": 90, "autoPlay": True})

    def test_bulk_import_export(self):
        pack = {"conversations": [{"id": f"c_p{i}", "name": f"P{i}", "pack": "camp", "steps": [STEP],
                                   "trigger": {"kind": "combat_end"}, "chancePercent": 30} for i in range(3)]}
        s, d = self.call("POST", "/api/conversations/import", dict(pack, dryRun=True))
        self.assertEqual((d["added"], d["dryRun"]), (["c_p0", "c_p1", "c_p2"], True))
        self.assertEqual(self.call("GET", "/api/conversations/c_p0")[0], 404)
        s, d = self.call("POST", "/api/conversations/import", pack)
        self.assertEqual((s, len(d["added"]), d["publish"]["ok"]), (200, 3, True))
        s, d = self.call("POST", "/api/conversations/import", {"conversations": [{"id": "c_p0", "name": "x", "repeat": {"mode": "x"}}]})
        self.assertEqual(s, 400)
        self.assertIn("repeat.mode", d["errors"]["x"])
        s, d = self.call("POST", "/api/conversations/bulk", {"ids": ["c_p0", "c_p1"], "action": "disable"})
        self.assertEqual(d["changed"], 2)
        self.assertEqual([c["enabled"] for c in d["items"] if c["id"].startswith("c_p")], [False, False, True])
        self.assertEqual([c["enabled"] for c in self.game_file()["conversations"] if c["id"].startswith("c_p")],
                         [False, False, True])
        s, d = self.call("POST", "/api/conversations/bulk", {"ids": ["c_p2"], "action": "pack", "value": "night"})
        s, d = self.call("GET", "/api/conversations/export?pack=camp")
        self.assertEqual([c["id"] for c in d["conversations"]], ["c_p0", "c_p1"])
        self.assertEqual(d["contract"], 2)
        self.assertNotIn("createdMs", d["conversations"][0])
        s, d = self.call("POST", "/api/conversations/bulk", {"ids": ["c_p0", "c_p1", "c_p2"], "action": "delete"})
        self.assertEqual(d["changed"], 3)
        self.assertEqual(self.call("POST", "/api/conversations/bulk", {"ids": [], "action": "boom"})[0], 400)

    def test_version_changes_when_a_script_writes(self):
        v1 = self.call("GET", "/api/conversations/version")[1]["version"]
        self.app.store.create({"name": "from a script"})
        v2 = self.call("GET", "/api/conversations/version")[1]["version"]
        self.assertNotEqual(v1, v2)

    # ------------------------------------------------------------ game
    def test_game_panel_reactions_and_trying_to_start(self):
        """Plugin 0.7.11 (CONTRACT.md 6h): a reaction waiting to play says what it reacts to (waiting[].reactionTo), and the
        dialogue playing says when the game refuses its line and whether it is only trying to start. The game panel gets
        them as the plugin wrote them (the page puts them in words: test_rounds_and_reactions)."""
        far = "Oongka is too far away to be heard (34 m; the game lets them be heard up to 10 m)"
        extra = {"waiting": [{"id": "c_r", "name": "After the memory", "forSeconds": 0,
                              "blockedBy": "the game is paused or in a menu", "reactionTo": "'Sinkhole'"},
                             {"id": "c_x", "name": "X", "forSeconds": 3, "blockedBy": "", "reactionTo": None}],
                 "playing": {"id": "c_t", "name": "Road talk", "line": 1, "of": 3, "state": "next", "holdWhy": None,
                             "refusedSeconds": 3, "refusedWhy": far, "tryingToStart": True}}
        with Plugin2(self.bridge, extra=extra):
            d = wait_for(lambda: (lambda r: r if r.get("waiting") and r["waiting"][0].get("id") == "c_r" else None)(
                self.call("GET", "/api/game")[1]))
            self.assertTrue(d and d["connected"], d)
            self.assertEqual([(w["name"], w["reactionTo"], w["blockedBy"]) for w in d["waiting"]],
                             [("After the memory", "'Sinkhole'", "the game is paused or in a menu"), ("X", None, "")])
            p = d["state"]["playing"]
            self.assertEqual((p["name"], p["tryingToStart"], p["refusedSeconds"], p["refusedWhy"]), ("Road talk", True, 3, far))

    def test_game_panel_with_a_contract_2_plugin(self):
        os.makedirs(os.path.join(self.bridge, "memory"))
        write_json_atomic(os.path.join(self.bridge, "memory", f"{PID}.json"), {
            "contract": 2, "playthrough": PID, "updatedMs": now_ms(), "clock": 412,
            "played": {"c_a": {"count": 2, "lastMs": now_ms(), "clock": 398}, "c_b": {"count": 1, "lastMs": 1, "clock": 500},
                       "c_bad": "x"},
            "flags": {"met_oongka": {"on": True, "ms": 1, "clock": 120}, "old_style": False}})
        write_json_atomic(os.path.join(self.bridge, "memory", "notes.json"), {})  # not a playthrough: ignored
        write_json_atomic(os.path.join(self.bridge, "settings.json"), {"contract": 2, "minGapSeconds": 120, "disabled": ["c_a"]})
        with Plugin2(self.bridge):
            s, d = self.call("GET", "/api/game")
            self.assertTrue(d["connected"], d["reason"])
            self.assertEqual((d["contract"], d["autoPlay"]), (2, True))
            self.assertEqual(d["now"]["present"], ["Kliff", "Oongka"])
            self.assertEqual([p["label"] for p in d["places"]], ["City of Pailune", "Pailune", "place 99999"])
            self.assertEqual(d["playthrough"]["id"], PID)
            self.assertEqual(len(d["waiting"]), 1)  # the broken entry is dropped
            self.assertEqual(d["recent"][0]["what"], "skipped: chance")
            self.assertEqual(d["pluginSettings"]["disabled"], ["c_a"])
            m = d["memory"]
            self.assertEqual([(p["id"], p["count"], p["later"]) for p in m["played"]], [("c_a", 2, False), ("c_b", 1, True)])
            self.assertEqual([(f["name"], f["on"]) for f in m["flags"]], [("met_oongka", True), ("old_style", False)])
            self.assertEqual([x["id"] for x in d["memories"]], [PID])
            self.assertEqual(self.call("GET", f"/api/game/memory?id={PID}")[1]["clock"], 412)
            self.assertEqual(self.call("GET", "/api/game/memory?id=..%5Cstate")[0], 404)

    def test_new_requests(self):
        with Plugin2(self.bridge, start_seq=10) as p:
            for body, check in [
                ({"action": "set_flag", "flag": "met_oongka", "on": True}, {"flag": "met_oongka", "on": True}),
                ({"action": "reset_played", "conversationId": "*"}, {"conversationId": "*"}),
                ({"action": "set_setting", "name": "minGapSeconds", "value": "30"}, {"name": "minGapSeconds", "value": 30}),
                ({"action": "set_setting", "name": "autoPlay", "value": False}, {"name": "autoPlay", "value": False}),
                ({"action": "test_trigger", "conversationId": "c_ab12"}, {"conversationId": "c_ab12"}),
            ]:
                s, d = self.call("POST", "/api/game/request", body)
                self.assertEqual(s, 200, d)
                self.assertEqual(d["request"]["contract"], 2)
                for k, v in check.items():
                    self.assertEqual(d["request"][k], v)
            wait_for(lambda: p.handled and p.handled[-1]["action"] == "test_trigger")
            self.assertEqual(p.handled[-1]["conversationId"], "c_ab12")
            for body, msg in [
                ({"action": "set_flag", "flag": "has space"}, "flag name"),
                ({"action": "reset_played"}, "which dialogue"),
                ({"action": "set_setting", "name": "minGapSeconds", "value": 99999}, "0 to 3600"),
                ({"action": "set_setting", "name": "volume", "value": 1}, "no setting called"),
                ({"action": "test_trigger"}, "Pick a dialogue"),
            ]:
                s, d = self.call("POST", "/api/game/request", body)
                self.assertEqual(s, 409, body)
                self.assertIn(msg, d["error"])

    def test_old_plugin_gets_contract_1_files_and_requests(self):
        self.call("POST", "/api/conversations", {"name": "old", "steps": [STEP], "trigger": {"kind": "idle"},
                                                  "when": {"present": ["Oongka"]}})
        self.assertEqual(self.game_file()["contract"], 2)  # no plugin seen yet
        with FakePlugin(self.bridge, supports=["say_kind", "say_line", "play_conversation", "stop"]) as p:
            s, d = self.call("GET", "/api/game")
            self.assertTrue(d["connected"])
            self.assertEqual((d["contract"], d["autoPlay"], d["now"], d["memory"], d["waiting"]), (1, False, None, None, []))
            g = self.game_file()  # rewritten for the old plugin by the status check
            self.assertEqual(g["contract"], 1)
            self.assertNotIn("defaults", g)
            c = next(x for x in g["conversations"] if x["name"] == "old")
            self.assertEqual((c["trigger"], c["conditions"]["speakersPresent"]), ({"kind": "manual"}, ["Oongka"]))
            s, d = self.call("POST", "/api/game/request", {"action": "play_conversation", "conversationId": c["id"]})
            self.assertEqual((s, d["request"]["contract"]), (200, 1))
            s, d = self.call("POST", "/api/game/request", {"action": "set_flag", "flag": "x", "on": True})
            self.assertEqual(s, 409)
            self.assertIn("does not offer this", d["error"])
            s, d = self.call("POST", "/api/conversations/publish")
            self.assertEqual((d["publish"]["contract"], d["publish"]["message"]), (1, "Saved for the game."))
            wait_for(lambda: p.handled)
        with Plugin2(self.bridge):  # the plugin was updated: back to contract 2
            self.call("GET", "/api/game")
            self.assertEqual(self.game_file()["contract"], 2)


if __name__ == "__main__":
    unittest.main()
