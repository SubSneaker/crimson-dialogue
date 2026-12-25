"""Own recordings inside the studio (CONTRACT.md 6b): the Recordings calls through the real server, recording steps
in conversations, the file written for the game with and without the plugin's "sound_format", rewriting it when a
newer plugin shows up, deleting a recording that conversations use, and whether each recording is installed yet.
Temporary folders only: the bridge, mods and key folders are never the real ones; no network."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
sys.path.insert(0, HERE)
import settings as settings_mod  # noqa: E402
from fixture import build_fake, reset_studio  # noqa: E402
FAKE_VGM = os.path.join(HERE, "fake_vgm.py")
from bridge import now_ms, write_json_atomic  # noqa: E402
from recordings_api import RecordingsApi  # noqa: E402
from studio import ApiError, App, make_server  # noqa: E402
import translate as tr  # noqa: E402
from test_recordings import FakeDecoder, FakeService, make_wav, speechlike  # noqa: E402
from test_contract2_api import STEP  # noqa: E402

SECRET = "dl-test-SECRET-9876543210:fx"


class RecordingsInStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.tmp.name)
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.bridge = os.path.join(cls.tmp.name, "bridge", "CDBanter")
        cls.mods = os.path.join(cls.tmp.name, "mods")
        cls.keys = os.path.join(cls.tmp.name, "appdata", "CDBanter Studio")
        os.makedirs(os.path.dirname(cls.bridge))
        os.makedirs(cls.mods)
        settings_mod.save(cls.data, dict(settings_mod.DEFAULTS, gameDir=cls.game, bridgeDir=cls.bridge))
        cls.fake = FakeService(200, lambda r: {"translations": [{"text": "T-" + r["body"]["target_lang"]}]})
        rec_api = RecordingsApi(cls.data, keys_folder=cls.keys, transport=cls.fake, is_game_running=lambda: False,
                                error_cls=ApiError)
        rec_api.store.decoder = FakeDecoder()
        cls.app = App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM], recordings_api=rec_api)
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
        reset_studio(self.app)
        self.call("PUT", "/api/recordings/options", {"modsDir": self.mods, "translateInto": ["ger"]})

    # ------------------------------------------------ helpers
    def call(self, method, path, body=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        data = None
        if raw is not None:
            data, h["Content-Type"] = raw, "application/octet-stream"
        elif body is not None:
            data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read()
        c.close()
        if r.getheader("Content-Type", "").startswith("audio/"):
            return r.status, payload
        return r.status, json.loads(payload or b"{}")

    def plugin(self, supports):
        os.makedirs(self.bridge, exist_ok=True)
        write_json_atomic(os.path.join(self.bridge, "state.json"), {
            "contract": 2, "plugin": "test", "updatedMs": now_ms(), "ready": True, "problem": "",
            "supports": supports, "speakers": []})

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return json.load(f)

    def upload(self, name="hello there.wav", speaker="Oongka", caption="Hello there."):
        q = f"/api/recordings/upload?name={name.replace(' ', '%20')}&speaker={speaker}&lang=eng&caption={caption.replace(' ', '%20')}"
        s, rec = self.call("POST", q, raw=b"DEC:" + make_wav(speechlike()))
        self.assertEqual(s, 200, rec)
        return rec

    def conversation_with(self, rec, name="Mine"):
        s, st = self.call("GET", f"/api/recordings/{rec['id']}/step?lang=eng")
        self.assertEqual(s, 200, st)
        s, d = self.call("POST", "/api/conversations", {"name": name, "steps": [STEP, st]})
        self.assertEqual(s, 200, d)
        return d["item"]

    # ------------------------------------------------ tests
    def test_step_is_written_for_the_game_whatever_plugin_was_seen_last(self):
        for supports in (["play_conversation"], None):          # an older plugin seen last, or none seen yet
            if supports is None:
                self.app._last_plugin_reset = True
                folder = settings_mod.bridge_dir(self.app.settings)
                p = os.path.join(folder, "state.json")
                if os.path.exists(p):
                    os.remove(p)
            else:
                self.plugin(supports)
            rec = self.upload()
            c = self.conversation_with(rec, name="Mine " + str(bool(supports)))
            self.assertEqual(c["steps"][1], {"speaker": "Oongka", "lineKey": rec["lineKey"], "voice": "cdb_oongka",
                                             "pauseBeforeMs": 300, "durationMs": rec["durationMs"], "soundFormat": 1})
            mine = next(x for x in self.game_file()["conversations"] if x["name"] == c["name"])
            st = mine["steps"][1]
            self.assertEqual((st["soundFormat"], st["text"], st["voice"], st["speaker"], st["lineKey"]),
                             (1, "Hello there.", "cdb_oongka", "Oongka", rec["lineKey"]))
            self.assertNotIn("soundFormat", mine["steps"][0])     # the game's own line stays as it was
        s, d = self.call("POST", "/api/conversations", {"name": "Plain", "steps": [STEP]})
        self.assertNotIn("left out", d["publish"]["message"])
        self.assertNotIn("withoutRecordings", d["publish"])
        # the caption and speaker written are the current ones
        self.call("PUT", f"/api/recordings/{rec['id']}", {"captions": {"eng": "Good evening."}, "speaker": "Kliff"})
        st = next(x for x in self.game_file()["conversations"] if x["name"] == c["name"])["steps"][1]
        self.assertEqual((st["text"], st["speaker"], st["voice"]), ("Good evening.", "Kliff", "cdb_kliff"))
        stored = self.call("GET", f"/api/conversations/{c['id']}")[1]["item"]["steps"][1]   # the editor's copy follows
        self.assertEqual((stored["speaker"], stored["voice"]), ("Kliff", "cdb_kliff"))

    def test_recording_steps_rules(self):
        rec = self.upload()
        s, st = self.call("GET", f"/api/recordings/{rec['id']}/step?lang=eng")
        s, d = self.call("POST", "/api/conversations", {"name": "x", "steps": [dict(st, speaker="controlled")]})
        self.assertEqual(s, 400)
        self.assertIn("recorded for", d["errors"]["steps[0].speaker"])
        s, d = self.call("POST", "/api/conversations", {"name": "y", "steps": [dict(STEP, soundFormat=0)]})
        self.assertNotIn("soundFormat", d["item"]["steps"][0])

    def test_delete_used_recording_asks_first(self):
        self.plugin(["sound_format"])
        rec = self.upload()
        c = self.conversation_with(rec)
        s, d = self.call("DELETE", f"/api/recordings/{rec['id']}")
        self.assertEqual(s, 409)
        self.assertIn("“Mine”", d["error"])
        self.assertEqual(d["errors"]["usedBy"], [{"type": "conversation", "id": c["id"], "name": "Mine"}])
        self.assertEqual(len(self.call("GET", "/api/recordings")[1]["items"]), 1)   # still there
        s, d = self.call("DELETE", f"/api/recordings/{rec['id']}?force=1")
        self.assertEqual(s, 200, d)
        self.assertEqual(self.call("GET", "/api/recordings")[1]["items"], [])
        mine = next(x for x in d["items"] if x["id"] == c["id"])
        self.assertFalse(any(s_.get("soundFormat") for s_ in mine["steps"]))
        self.assertEqual(len(mine["steps"]), 1)
        self.assertNotIn("soundFormat", json.dumps(self.game_file()))
        # an unused one goes without asking
        rec2 = self.upload(name="second.wav")
        self.assertEqual(self.call("DELETE", f"/api/recordings/{rec2['id']}")[0], 200)

    def test_install_status_and_install_into_a_temporary_mods_folder(self):
        rec = self.upload()
        s, d = self.call("GET", "/api/recordings/install-status")
        self.assertEqual(d["items"], {rec["lineKey"]: "missing"})
        s, p = self.call("GET", "/api/recordings/install-plan")
        self.assertEqual((p["modsDirFound"], p["gameRunning"], len(p["write"])), (True, False, 8))
        s, d = self.call("POST", "/api/recordings/install")
        self.assertEqual((s, d["written"]), (200, 8), d)
        self.assertTrue(os.path.isfile(os.path.join(self.mods, "Crimson Dialogue My Lines", "mod.json")))
        self.assertEqual(self.call("GET", "/api/recordings/install-status")[1]["items"], {rec["lineKey"]: "installed"})
        self.call("PUT", f"/api/recordings/{rec['id']}", {"speaker": "Kliff"})       # another voice: another file
        self.assertEqual(self.call("GET", "/api/recordings/install-status")[1]["items"], {rec["lineKey"]: "missing"})
        self.call("POST", "/api/recordings/install")
        game = self.app.recordings.store.path("game", self.app.recordings.store.get(rec["id"]))
        with open(game, "ab") as f:
            f.write(b"\0\0")                                                       # remade since the last install
        self.assertEqual(self.call("GET", "/api/recordings/install-status")[1]["items"], {rec["lineKey"]: "changed"})

    def test_sound_upload_translate_and_key_never_leaks(self):
        rec = self.upload()
        s, wav = self.call("GET", f"/api/recordings/{rec['id']}/sound")
        self.assertEqual((s, wav[:4]), (200, b"RIFF"))
        s, d = self.call("POST", "/api/recordings/key", {"service": "deepl", "key": SECRET})
        self.assertEqual((s, d["saved"], d["last4"]), (200, True, SECRET[-4:]))
        s, d = self.call("POST", f"/api/recordings/{rec['id']}/translate", {})
        self.assertEqual((s, d["captions"]["ger"], d["autoTranslated"]), (200, "T-DE", ["ger"]), d)
        s, d = self.call("PUT", f"/api/recordings/{rec['id']}", {"captions": {"ger": "Von Hand."}})
        self.assertEqual((d["captions"]["ger"], d["autoTranslated"]), ("Von Hand.", []))
        everything = json.dumps([self.call("GET", p)[1] for p in ("/api/recordings", "/api/recordings/options",
                                                                 "/api/recordings/key?service=deepl", "/api/info")])
        self.assertNotIn(SECRET, everything)
        for root, _dirs, names in os.walk(self.data):
            for n in names:
                with open(os.path.join(root, n), "rb") as f:
                    self.assertNotIn(SECRET.encode(), f.read(), n)
        self.assertTrue(os.path.isfile(os.path.join(self.keys, "keys.dat")))
        with open(os.path.join(self.keys, "keys.dat"), "rb") as f:
            self.assertNotIn(SECRET.encode(), f.read())                          # encrypted by Windows
        s, d = self.call("DELETE", "/api/recordings/key?service=deepl")
        self.assertEqual((s, d["saved"]), (200, False))


class ClaudeRequestShape(unittest.TestCase):
    ANSWER = {"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"ger": "Hallo."}'}]}
    PLAIN = {"model", "max_tokens", "system", "messages", "output_config"}

    def translator(self, model, fake):
        return tr.Translator(dict(tr.DEFAULT_CONFIG, service="anthropic", claudeModel=model), lambda s: SECRET, fake)

    def test_default_model(self):
        self.assertEqual(tr.DEFAULT_CONFIG["claudeModel"], "claude-opus-5-5")

    def test_another_model_may_answer_when_the_chosen_one_declines(self):
        for model in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"):
            fake = FakeService(200, self.ANSWER)
            self.assertEqual(self.translator(model, fake).translate("Hello.", "eng", ["ger"]), {"ger": "Hallo."})
            self.assertEqual(len(fake.requests), 1)
            req = fake.requests[0]
            self.assertEqual({k.lower(): v for k, v in req["headers"].items()}.get("anthropic-beta"), "server-side-fallback-2026-07-01")
            self.assertEqual(req["body"].get("fallbacks"), "default")
            self.assertEqual(set(req["body"]), self.PLAIN | {"fallbacks"})

    def test_haiku_is_sent_plain(self):
        fake = FakeService(200, self.ANSWER)
        self.assertEqual(self.translator("claude-haiku-5-5", fake).translate("Hello.", "eng", ["ger"]), {"ger": "Hallo."})
        req = fake.requests[0]
        self.assertEqual(len(fake.requests), 1)
        self.assertNotIn("anthropic-beta", {k.lower() for k in req["headers"]})
        self.assertEqual(set(req["body"]), self.PLAIN)

    def test_repeated_plain_when_the_service_does_not_accept_the_option(self):
        class Picky(FakeService):
            def __call__(self, method, url, headers, body, timeout):
                status, out = super().__call__(method, url, headers, body, timeout)
                if "fallbacks" in self.requests[-1]["body"]:
                    return 400, json.dumps({"error": {"message": "fallbacks: unknown field"}}).encode()
                return status, out
        fake = Picky(200, self.ANSWER)
        self.assertEqual(self.translator("claude-opus-5-5", fake).translate("Hello.", "eng", ["ger"]), {"ger": "Hallo."})
        self.assertEqual(len(fake.requests), 2)
        self.assertEqual(set(fake.requests[1]["body"]), self.PLAIN)
        self.assertNotIn("anthropic-beta", {k.lower() for k in fake.requests[1]["headers"]})


# The page's parts and wording (the Custom lines page, one line picker, no jargon): tests/test_page.py.


if __name__ == "__main__":
    unittest.main()
