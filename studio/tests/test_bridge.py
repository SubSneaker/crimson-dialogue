"""Bridge files against a temporary folder, with a simulated plugin."""
import json
import os
import tempfile
import threading
import time
import unittest

import fixture  # noqa: F401  (puts the studio folder on the path)
from bridge import Bridge, now_ms, write_json_atomic


class FakePlugin:
    """Behaves like the plugin side of contract 1: writes state.json often, answers request.json."""

    def __init__(self, folder, supports=("say_kind",), contract=1, start_seq=0):
        self.folder, self.supports, self.contract = folder, list(supports), contract
        self.last = {"seq": start_seq, "ok": True, "message": "boot"} if start_seq else None
        self.handled = []
        self.stop_flag = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def write_state(self, updated=None):
        os.makedirs(self.folder, exist_ok=True)
        write_json_atomic(os.path.join(self.folder, "state.json"), {
            "contract": self.contract, "plugin": "test", "updatedMs": updated or now_ms(), "gameBuild": "2.05.00",
            "ready": True, "problem": "", "supports": self.supports,
            "speakers": [{"id": "101", "name": "Oongka", "controlled": True, "canSpeak": True},
                         {"id": "7", "name": "Kliff", "controlled": False, "canSpeak": True}],
            "lastRequest": self.last})

    def _run(self):
        while not self.stop_flag.is_set():
            try:
                with open(os.path.join(self.folder, "request.json"), encoding="utf-8") as f:
                    r = json.load(f)
                if r["seq"] > (self.last or {}).get("seq", 0):
                    self.handled.append(r)
                    ok = r["action"] in self.supports
                    self.last = {"seq": r["seq"], "ok": ok, "message": f"Sent: {r.get('speaker')} - {r.get('kindKey')}"}
            except (FileNotFoundError, ValueError, PermissionError):
                pass
            self.write_state()
            time.sleep(0.05)

    def __enter__(self):
        self.write_state()
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.stop_flag.set()
        self.thread.join(2)


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.03)
    return cond()


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "CDBanter")
        self.b = Bridge(lambda: self.folder)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_folder_means_not_connected_and_is_not_created(self):
        st = self.b.status()
        self.assertFalse(st["connected"])
        self.assertIn("No word from the game", st["reason"])
        req, err = self.b.send("say_kind", speaker="Oongka", kindKey=1000035)
        self.assertIsNone(req)
        self.assertFalse(os.path.exists(self.folder))

    def test_stale_state(self):
        FakePlugin(self.folder).write_state(updated=now_ms() - 6000)
        st = self.b.status()
        self.assertFalse(st["connected"])
        self.assertIn("stopped answering", st["reason"])
        FakePlugin(self.folder).write_state(updated=now_ms() - 1000)
        self.assertTrue(self.b.status()["connected"])

    def test_wrong_contract_and_broken_file(self):
        FakePlugin(self.folder, contract=3).write_state()
        st = self.b.status()
        self.assertFalse(st["connected"])
        self.assertIn("version 3", st["reason"])
        FakePlugin(self.folder, contract=2).write_state()
        self.assertTrue(self.b.status()["connected"])
        with open(os.path.join(self.folder, "state.json"), "w") as f:
            f.write("{half a file")
        st = self.b.status()
        self.assertFalse(st["connected"])
        self.assertIn("could not be read", st["reason"])

    def test_say_kind_round_trip_and_rising_seq(self):
        with FakePlugin(self.folder, start_seq=12) as p:
            req, err = self.b.send("say_kind", speaker="Oongka", kindKey="1000035")
            self.assertIsNone(err)
            self.assertEqual(req, {"contract": 1, "seq": 13, "action": "say_kind", "speaker": "Oongka", "kindKey": 1000035})
            with open(os.path.join(self.folder, "request.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), req)
            self.assertFalse(os.path.exists(os.path.join(self.folder, "request.json.tmp")))
            st = wait_for(lambda: (lambda s: s if (s["lastRequest"] or {}).get("seq") == 13 else None)(self.b.status()))
            self.assertTrue(st["lastRequest"]["ok"])
            req2, _ = self.b.send("say_kind", speaker="controlled", kindKey=1000000)
            req3, _ = self.b.send("say_kind", speaker="101", kindKey=1000000)  # speaker id from state
            self.assertEqual((req2["seq"], req3["seq"]), (14, 15))
            wait_for(lambda: len(p.handled) >= 2 and p.handled[-1]["seq"] == 15)
            self.assertEqual(p.handled[-1]["speaker"], "101")

    def test_seq_continues_after_studio_restart(self):
        with FakePlugin(self.folder):
            self.b.send("say_kind", speaker="Kliff", kindKey=1)
            self.b.send("say_kind", speaker="Kliff", kindKey=1)
            fresh = Bridge(lambda: self.folder)  # a new studio process knows nothing in memory
            req, _ = fresh.send("say_kind", speaker="Kliff", kindKey=1)
            self.assertEqual(req["seq"], 3)

    def test_unsupported_and_invalid_requests(self):
        with FakePlugin(self.folder):
            for action, fields, msg in [
                ("say_line", {"speaker": "Kliff", "lineKey": "x"}, "does not offer this"),
                ("play_conversation", {"conversationId": "c_1"}, "does not offer this"),
                ("dance", {}, "Unknown request"),
                ("say_kind", {"speaker": "Bob", "kindKey": 1}, "Unknown speaker"),
                ("say_kind", {"speaker": "Kliff", "kindKey": "x"}, "Pick a kind"),
            ]:
                req, err = self.b.send(action, **fields)
                self.assertIsNone(req)
                self.assertIn(msg, err)
            self.assertFalse(os.path.exists(os.path.join(self.folder, "request.json")))

    def test_say_line_when_supported(self):
        with FakePlugin(self.folder, supports=["say_kind", "say_line", "play_conversation", "stop"]):
            req, err = self.b.send("say_line", speaker="Kliff", lineKey="aidialogstringinfo_hello_00001")
            self.assertEqual(req["lineKey"], "aidialogstringinfo_hello_00001")
            self.assertNotIn("voice", req)
            req, err = self.b.send("say_line", speaker="Kliff", lineKey="k", voice="unique_kliff", text="Hi.", durationMs=1200)
            self.assertEqual((req["voice"], req["text"], req["durationMs"]), ("unique_kliff", "Hi.", 1200))
            req, err = self.b.send("play_conversation", conversationId="c_ab12")
            self.assertEqual(req["conversationId"], "c_ab12")
            req, err = self.b.send("stop")
            self.assertEqual(req["action"], "stop")

    def test_write_conversations(self):
        path = self.b.write_conversations([{"id": "c_1"}])
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"contract": 2, "defaults": {}, "conversations": [{"id": "c_1"}]})
        self.b.write_conversations([{"id": "c_1"}], contract=1)  # for a plugin that reads only contract 1
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"contract": 1, "conversations": [{"id": "c_1"}]})
        self.assertEqual(sorted(os.listdir(self.folder)), ["conversations.json"])


if __name__ == "__main__":
    unittest.main()
