"""Voices made with ElevenLabs (voice_api.py, elevenlabs.py), through the real studio server against a fake ElevenLabs
on this PC (fake_elevenlabs.py): the exact requests sent (re\\inv\\elevenlabs\\NOTES.md), what is done with each kind
of refusal, where the key is kept (and that it is never shown or written anywhere else), that other websites cannot
use these calls, and the way from a take to a custom line's sound and into the game file. No network, no real key,
temporary folders only."""
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
sys.path.insert(0, HERE)
import elevenlabs as el  # noqa: E402
import recordings as rm  # noqa: E402
import settings as settings_mod  # noqa: E402
from fixture import build_fake, reset_studio  # noqa: E402
from recordings_api import RecordingsApi  # noqa: E402
from studio import ApiError, App, make_server  # noqa: E402
from test_contract2_api import STEP  # noqa: E402
from test_recordings import FakeDecoder, make_wav, speechlike  # noqa: E402
import fake_elevenlabs as fe  # noqa: E402

FAKE_VGM = os.path.join(HERE, "fake_vgm.py")
SPEECH_KEYS = {"text", "model_id", "voice_settings", "previous_text", "next_text", "previous_request_ids",
               "next_request_ids"}


class VoiceInStudio(unittest.TestCase):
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
        cls.fake = fe.FakeElevenLabs()
        rec_api = RecordingsApi(cls.data, keys_folder=cls.keys, is_game_running=lambda: False, error_cls=ApiError)
        rec_api.store.decoder = FakeDecoder()
        cls.app = App(cls.data, db_path=cls.db, audio_tool=[sys.executable, FAKE_VGM], recordings_api=rec_api,
                      elevenlabs_url=cls.fake.url)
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
        reset_studio(self.app)
        for p in (os.path.join(self.data, "voice-settings.json"),):
            if os.path.exists(p):
                os.remove(p)
        shutil.rmtree(os.path.join(self.data, "voice-takes"), ignore_errors=True)
        self.app.voice.keys.delete(el.SERVICE)
        self.app.voice._models = self.app.voice._account = None
        self.fake.requests.clear()
        self.fake.plan, self.fake.busy, self.fake.refuse_context, self.fake.echo_key_in_errors = "creator", 0, False, False
        self.fake.used = 1200            # the credits spent so far, as each test expects them
        self.call("PUT", "/api/recordings/options", {"modsDir": self.mods})

    # ------------------------------------------------------------------ helpers
    def call(self, method, path, body=None, raw=None, headers=None, studio_header=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        h = {"Host": f"127.0.0.1:{self.port}"}
        if studio_header:
            h["X-CDBanter-Studio"] = "1"
        h.update(headers or {})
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
            return r.status, payload, dict(r.getheaders())
        return r.status, json.loads(payload or b"{}")

    def connect(self, key=fe.GOOD):
        s, d = self.call("POST", "/api/voice/key", {"key": key})
        self.assertEqual(s, 200, d)
        return d

    def kliff_voice(self, model="eleven_multilingual_v2", settings=None):
        s, d = self.call("PUT", "/api/voice/characters", {"Kliff": {"voiceId": "VoiceKliff0000000001",
                                                                    "voiceName": "Grizzled Captain", "modelId": model,
                                                                    "settings": settings or {}}})
        self.assertEqual(s, 200, d)

    def write_line(self, caption, speaker="Kliff"):
        s, d = self.call("POST", "/api/recordings/write", {"speaker": speaker, "caption": caption, "lang": "eng"})
        self.assertEqual(s, 200, d)
        return d

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return json.load(f)

    def speech_calls(self):
        return [r for r in self.fake.calls("/v1/text-to-speech/") if (r["body"] or {}).get("text")]

    # ------------------------------------------------------------------ people added by name
    def test_added_people_have_voices_of_their_own(self):
        self.connect()
        self.assertEqual(list(self.call("GET", "/api/voice")[1]["characters"]), ["Kliff", "Damian", "Oongka"])
        put = lambda body: self.call("PUT", "/api/voice/characters", body)[1]["characters"]  # noqa: E731
        self.assertEqual(put({"heard:Alustin": {}})["heard:Alustin"]["voiceId"], "")
        chars = put({"heard:alustin": {"voiceId": "VoiceKliff0000000001", "voiceName": "Grizzled Captain"}, "heard:": {}, "nobody": {}})
        self.assertEqual(list(chars), ["Kliff", "Damian", "Oongka", "heard:Alustin"])     # other capitals: the same person
        put({"heard:Guard": {}})
        a = self.write_line("[calm] Stay back.", "heard:Alustin")
        self.write_line("Halt.", "heard:Guard")
        plan = self.call("POST", "/api/voice/missing", {"pack": "my_lines"})[1]
        self.assertEqual([(i["speaker"], i["voiceName"]) for i in plan["items"]], [("heard:Alustin", "Grizzled Captain"), ("heard:Guard", "")])
        self.assertEqual(plan["problems"], ["Pick a voice for Guard under Character voices first."])
        s, d = self.call("POST", "/api/voice/generate", {"text": "Stay back.", "voiceId": "VoiceKliff0000000001",
                                                         "modelId": "eleven_multilingual_v2", "line": a["id"]})
        self.assertEqual((s, d["take"]["speaker"]), (200, "heard:Alustin"))
        self.assertIn("heard:Alustin", d["tags"]["order"])
        s, d = self.call("POST", f"/api/voice/takes/{d['take']['id']}/new-line", {"pack": "my_lines"})
        self.assertEqual((s, d["line"]["speaker"], d["line"]["person"]), (200, "heard", "Alustin"))
        self.assertNotIn("heard:Guard", put({"heard:Guard": None}))

    # ------------------------------------------------------------------ connecting
    def test_connect_shows_the_account_and_sends_only_the_key(self):
        d = self.connect()
        self.assertTrue(d["connected"])
        self.assertEqual(d["key"]["last4"], fe.GOOD[-4:])
        acc = d["account"]
        self.assertEqual((acc["name"], acc["plan"], acc["used"], acc["limit"], acc["left"], acc["resetAt"]),
                         ("Ada", "creator", 1200, 100000, 98800, 1767225600))
        perms = {p["id"]: p["state"] for p in acc["permissions"]}
        self.assertEqual(perms["user_read"], "ok")
        self.assertEqual(perms["voices_read"], "ok")
        self.assertEqual(perms["models_read"], "ok")
        self.assertEqual(perms["speech_history_read"], "ok")
        self.assertEqual(perms["text_to_speech"], "ok")         # the empty request was refused, not spent
        paths = [(r["method"], r["path"]) for r in self.fake.requests]
        for want in (("GET", "/v1/user"), ("GET", "/v1/user/subscription"), ("GET", "/v1/models"),
                     ("GET", "/v2/voices"), ("GET", "/v1/history")):
            self.assertIn(want, paths)
        probe = [r for r in self.fake.calls("/v1/text-to-speech/")]
        self.assertEqual(len(probe), 1)
        self.assertEqual(probe[0]["body"]["text"], "")
        self.assertEqual(self.speech_calls(), [])
        for r in self.fake.requests:
            h = r["headers"]
            self.assertEqual(h["xi-api-key"], fe.GOOD)
            self.assertEqual(h["user-agent"], "CDBanterStudio")
            # nothing about the owner or the PC: only these headers leave
            self.assertLessEqual(set(h), {"xi-api-key", "user-agent", "accept", "content-type", "content-length",
                                          "host", "accept-encoding", "connection"})
        # the subscription call takes no parameters, the voices search asks for a small page
        v = next(r for r in self.fake.requests if r["path"] == "/v2/voices")
        self.assertEqual(v["query"]["page_size"], "1")
        s, st = self.call("GET", "/api/voice")
        self.assertTrue(st["connected"])
        self.assertEqual(st["keysPage"], "https://elevenlabs.io/app/developers/api-keys")

    def test_a_wrong_key_is_not_kept(self):
        s, d = self.call("POST", "/api/voice/key", {"key": "sk_wrong_key_123456789"})
        self.assertEqual(s, 400)
        self.assertEqual(d["errors"]["kind"], "key")
        self.assertIn("did not accept this key", d["error"])
        self.assertFalse(self.call("GET", "/api/voice")[1]["connected"])
        s, d = self.call("POST", "/api/voice/key", {"key": "two words"})
        self.assertEqual(s, 400)

    def test_restricted_key_says_which_permission_is_missing(self):
        d = self.connect(fe.RESTRICTED)
        acc = d["account"]
        self.assertTrue(acc["hidden"])                 # no plan and credits without User: Read
        perms = {p["id"]: p["state"] for p in acc["permissions"]}
        self.assertEqual((perms["user_read"], perms["voices_read"], perms["text_to_speech"]), ("missing", "missing", "ok"))
        s, d = self.call("GET", "/api/voice/voices")
        self.assertEqual(s, 403)
        self.assertEqual((d["errors"]["kind"], d["errors"]["permission"]), ("permission", "voices_read"))
        self.assertIn("“Voices: Read”", d["error"])
        self.assertIn("listing your voices", d["error"])
        # making a voice still works: the plan is not known, so the best sound quality is tried first and refused
        self.kliff_voice()
        s, d = self.call("POST", "/api/voice/generate", {"text": "Hold.", "voiceId": "VoiceKliff0000000001",
                                                          "modelId": "eleven_multilingual_v2"})
        self.assertEqual(s, 200, d)
        fmts = [r["query"]["output_format"] for r in self.speech_calls()]
        self.assertEqual(fmts, ["wav_44100", "mp3_44100_192"])
        self.assertIsNone(d["creditsLeft"])

    def test_disconnect_forgets_the_key(self):
        self.connect()
        s, d = self.call("DELETE", "/api/voice/key")
        self.assertEqual((s, d["connected"]), (200, False))
        s, d = self.call("GET", "/api/voice/account")
        self.assertEqual((s, d["errors"]["kind"]), (400, "key"))

    def test_key_is_kept_by_windows_and_never_shown_or_written_elsewhere(self):
        self.connect()
        self.kliff_voice()
        rec = self.write_line("Keep your blade sharp.")
        self.call("POST", "/api/voice/generate", {"text": "Keep your blade sharp.", "voiceId": "VoiceKliff0000000001",
                                                  "modelId": "eleven_multilingual_v2", "line": rec["id"], "use": True})
        self.fake.echo_key_in_errors = True
        self.app.voice.keys.save(el.SERVICE, fe.GOOD + "x")       # a key ElevenLabs refuses, echoed in its message
        s, err = self.call("GET", "/api/voice/account?fresh=1")
        self.assertEqual(s, 400)
        self.assertNotIn(fe.GOOD, json.dumps(err))
        self.app.voice.keys.save(el.SERVICE, fe.GOOD)
        seen = json.dumps([self.call("GET", p)[1] for p in ("/api/voice", "/api/voice/account", "/api/voice/takes",
                                                            "/api/recordings", "/api/info", "/api/voice/models")])
        self.assertNotIn(fe.GOOD, seen)
        self.assertNotIn(fe.GOOD[:-4], seen)
        for root, _dirs, names in os.walk(self.data):
            for n in names:
                with open(os.path.join(root, n), "rb") as f:
                    self.assertNotIn(fe.GOOD[:-4].encode(), f.read(), n)
        with open(os.path.join(self.keys, "keys.dat"), "rb") as f:
            self.assertNotIn(fe.GOOD.encode(), f.read())             # protected by Windows
        self.assertEqual(self.app.voice.keys.get(el.SERVICE), fe.GOOD)

    # ------------------------------------------------------------------ voices and models
    def test_voices_library_and_models(self):
        self.connect()
        s, d = self.call("GET", "/api/voice/voices?search=captain")
        self.assertEqual(s, 200, d)
        self.assertEqual([v["id"] for v in d["items"]], ["VoiceKliff0000000001", "VoiceMine00000000002"])
        self.assertEqual(d["items"][0]["previewUrl"], "https://storage.example/preview1.mp3")
        self.assertEqual(d["items"][1]["previewUrl"], "")          # only https addresses reach the page
        q = self.fake.calls("/v2/voices")[-1]["query"]
        self.assertEqual((q["search"], q["page_size"], q["sort"]), ("captain", "100", "name"))
        s, d = self.call("GET", "/api/voice/library?search=sage&gender=male&page=2&useCase=narrative_story")
        self.assertEqual(s, 200, d)
        self.assertEqual(d["items"][0]["ownerId"], "Owner0001")
        q = self.fake.calls("/v1/shared-voices")[-1]["query"]
        self.assertEqual((q["search"], q["gender"], q["page"], q["use_cases"], q["page_size"]),
                         ("sage", "male", "2", "narrative_story", "30"))
        s, d = self.call("POST", "/api/voice/library/add", {"ownerId": "Owner0001", "voiceId": "Shared000000000001",
                                                             "name": "Old Sage"})
        self.assertEqual((s, d["voiceId"]), (200, "AddedVoice00000001"))
        r = self.fake.calls("/v1/voices/add/")[-1]
        self.assertEqual((r["path"], r["body"]), ("/v1/voices/add/Owner0001/Shared000000000001", {"new_name": "Old Sage"}))
        s, d = self.call("GET", "/api/voice/models")
        ids = [m["id"] for m in d["items"]]
        self.assertNotIn("eleven_multilingual_sts_v2", ids)        # speech to speech only
        m = {x["id"]: x for x in d["items"]}
        self.assertEqual(m["eleven_v4"]["controls"], ["stability", "similarity_boost"])
        self.assertEqual(m["eleven_v3"]["controls"], ["stability"])
        self.assertEqual(m["eleven_multilingual_v2"]["controls"],
                         ["speed", "stability", "similarity_boost", "style", "use_speaker_boost"])
        self.assertEqual(m["eleven_flash_v2_5"]["controls"], ["speed", "stability", "similarity_boost", "use_speaker_boost"])
        self.assertEqual((m["eleven_flash_v2_5"]["costPerChar"], m["eleven_v3"]["maxChars"]), (0.5, 5000))
        self.assertTrue(m["eleven_v3"]["tags"] and m["eleven_v4"]["tags"] and not m["eleven_multilingual_v2"]["tags"])
        self.assertFalse(m["eleven_v3"]["continuity"])

    # ------------------------------------------------------------------ the exact speech requests
    def test_speech_request_shapes_per_model(self):
        self.connect()
        cases = [
            ("eleven_multilingual_v2", {"speed": 1.5, "stability": 0.3, "similarity_boost": 0.9, "style": 0.2,
                                        "use_speaker_boost": False},
             {"speed": 1.2, "stability": 0.3, "similarity_boost": 0.9, "style": 0.2, "use_speaker_boost": False}),
            ("eleven_v4", {"speed": 0.8, "stability": 0.7, "similarity_boost": 0.6, "style": 0.5},
             {"stability": 0.7, "similarity_boost": 0.6}),
            ("eleven_v3", {"stability": 0.42, "similarity_boost": 0.6}, {"stability": 0.5}),
        ]
        for model, given, sent in cases:
            s, d = self.call("POST", "/api/voice/generate", {"text": "[sighs] Not again.", "voiceId": "VoiceKliff0000000001",
                                                              "modelId": model, "settings": given})
            self.assertEqual(s, 200, d)
            r = self.speech_calls()[-1]
            self.assertEqual(r["path"], "/v1/text-to-speech/VoiceKliff0000000001/with-timestamps")
            self.assertEqual(r["query"], {"output_format": "mp3_44100_192"})     # the Creator plan's best
            self.assertEqual(r["body"], {"text": "[sighs] Not again.", "model_id": model, "voice_settings": sent})
            self.assertEqual(r["headers"]["content-type"], "application/json")
            self.assertEqual(d["characterCost"], 18)
            self.assertEqual(d["take"]["settings"], sent)
        self.assertEqual(d["creditsLeft"], 100000 - self.fake.used)

    def test_continuity_in_a_conversation_and_estimate(self):
        self.connect()
        self.kliff_voice()
        a = self.write_line("Then we go north.")
        b = self.write_line("Through the pass.")
        s, c = self.call("POST", "/api/conversations", {"name": "Road", "steps": [
            STEP, dict(self.call("GET", f"/api/recordings/{a['id']}/step?lang=eng")[1]),
            dict(self.call("GET", f"/api/recordings/{b['id']}/step?lang=eng")[1])]})
        self.assertEqual(s, 200, c)
        cid = c["item"]["id"]
        # not voiced yet: the conversation is left out of the game file, and says why
        self.assertNotIn(cid, [x["id"] for x in self.game_file()["conversations"]])
        self.assertIn("no voice yet", json.dumps(c["publish"]["leftOut"]))
        s, plan = self.call("POST", "/api/voice/missing", {"conversation": cid})
        self.assertEqual(s, 200, plan)
        self.assertEqual([i["line"] for i in plan["items"]], [a["id"], b["id"]])
        self.assertEqual(plan["items"][0]["previousText"], "Where to?")             # the game line before it
        self.assertEqual(plan["items"][0]["nextText"], "Through the pass.")
        self.assertTrue(plan["items"][1]["followsPrevious"])
        self.assertEqual((plan["characters"], plan["credits"], plan["creditsLeft"]), (34, 34, 98800))
        self.assertEqual(plan["problems"], [])
        s, d1 = self.call("POST", "/api/voice/generate", {"line": a["id"], "use": True, "conversation": cid,
                                                           "text": plan["items"][0]["text"], "voiceId": plan["items"][0]["voiceId"],
                                                           "modelId": plan["items"][0]["modelId"], "settings": plan["items"][0]["settings"]})
        self.assertEqual(s, 200, d1)
        r = self.speech_calls()[-1]["body"]
        self.assertEqual((r["previous_text"], r["next_text"]), ("Where to?", "Through the pass."))
        self.assertEqual(set(r) - SPEECH_KEYS, set())
        s, d2 = self.call("POST", "/api/voice/generate", {"line": b["id"], "use": True, "conversation": cid,
                                                           "text": "Through the pass.", "voiceId": "VoiceKliff0000000001",
                                                           "modelId": "eleven_multilingual_v2",
                                                           "previousRequestIds": [d1["requestId"]]})
        self.assertEqual(s, 200, d2)
        r = self.speech_calls()[-1]["body"]
        self.assertEqual(r["previous_request_ids"], [d1["requestId"]])     # follows on from the take before it
        self.assertNotIn("previous_text", r)                                  # (ElevenLabs ignores it next to ids)
        self.assertEqual(d2["take"]["withContext"], "Road")
        # every line has its voice now: the conversation goes to the game, with the new lengths
        mine = next(x for x in self.game_file()["conversations"] if x["id"] == cid)
        self.assertEqual([st.get("soundFormat") for st in mine["steps"]], [None, 1, 1])
        self.assertTrue(all(st["durationMs"] > 0 for st in mine["steps"]))
        stored = self.call("GET", f"/api/conversations/{cid}")[1]["item"]["steps"]       # the editor's copy follows
        self.assertEqual([s_["durationMs"] for s_ in stored[1:]], [d1["line"]["durationMs"], d2["line"]["durationMs"]])
        # Eleven v3 takes no lines around it: none are sent
        self.call("PUT", "/api/voice/characters", {"Kliff": {"modelId": "eleven_v3"}})
        s, d = self.call("POST", "/api/voice/generate", {"line": a["id"], "fresh": True, "text": "Then we go north.",
                                                         "voiceId": "VoiceKliff0000000001", "modelId": "eleven_v3",
                                                         "previousRequestIds": ["req-1"]})
        r = self.speech_calls()[-1]["body"]
        self.assertFalse({"previous_text", "next_text", "previous_request_ids"} & set(r))
        # a model that refuses them: asked once more without them (a refused request costs nothing)
        self.fake.refuse_context = True
        n = len(self.speech_calls())
        s, d = self.call("POST", "/api/voice/generate", {"line": a["id"], "fresh": True, "text": "Then we go north.",
                                                         "voiceId": "VoiceKliff0000000001", "modelId": "eleven_multilingual_v2"})
        self.assertEqual(s, 200, d)
        self.assertEqual(len(self.speech_calls()), n + 2)
        self.assertNotIn("previous_text", self.speech_calls()[-1]["body"])
        s, e = self.call("POST", "/api/voice/estimate", {"items": [{"text": "x" * 10, "modelId": "eleven_flash_v2_5"},
                                                                   {"text": "y" * 7, "modelId": "eleven_v3"}]})
        self.assertEqual((e["characters"], e["credits"], [i["credits"] for i in e["items"]]), (17, 12, [5, 7]))

    def test_take_becomes_the_line_sound_trimmed_and_nothing_is_paid_twice(self):
        self.connect()
        self.kliff_voice()
        rec = self.write_line("Stay close.")
        self.assertTrue(rec["noSound"])
        self.assertEqual(self.call("GET", f"/api/recordings/{rec['id']}/sound")[0], 404)
        self.assertNotIn(rec["lineKey"], self.call("GET", "/api/recordings/install-status")[1]["items"])
        body = {"text": "Stay close.", "voiceId": "VoiceKliff0000000001", "modelId": "eleven_multilingual_v2",
                "line": rec["id"]}
        s, d = self.call("POST", "/api/voice/generate", body)
        self.assertEqual(s, 200, d)
        take = d["take"]
        self.assertFalse(d["reused"])
        self.assertEqual((take["line"], take["speaker"], take["format"]), (rec["id"], "Kliff", "mp3_44100_192"))
        self.assertEqual(take["speech"], {"startMs": 400, "endMs": 1763})     # first to last letter
        s, audio, h = self.call("GET", take["download"])
        self.assertEqual((s, audio[:4], h["Content-Type"]), (200, b"DEC:", "audio/mpeg"))
        self.assertIn('attachment; filename="stay-close-', h["Content-Disposition"])
        # the same text, voice, model and settings again: the kept take, not a new request
        n = len(self.speech_calls())
        s, d2 = self.call("POST", "/api/voice/generate", body)
        self.assertEqual((d2["reused"], d2["take"]["id"], len(self.speech_calls())), (True, take["id"], n))
        s, d3 = self.call("POST", "/api/voice/generate", dict(body, fresh=True))       # "another take"
        self.assertEqual((d3["reused"], len(self.speech_calls())), (False, n + 1))
        self.assertNotEqual(d3["take"]["id"], take["id"])
        s, lst = self.call("GET", f"/api/voice/takes?line={rec['id']}")
        self.assertEqual([t["id"] for t in lst["items"]], [d3["take"]["id"], take["id"]])
        # pick the first take: converted like an upload, without the silence before and after the words
        s, u = self.call("POST", f"/api/voice/takes/{take['id']}/use", {"line": rec["id"]})
        self.assertEqual(s, 200, u)
        line = u["line"]
        self.assertFalse(line["noSound"])
        self.assertEqual(line["voiceTake"], take["id"])
        full = fe.LEAD + fe.SPEECH + fe.TAIL
        self.assertLess(line["durationMs"], full * 1000 - 600)
        self.assertGreater(line["durationMs"], fe.SPEECH * 1000)
        self.assertEqual(u["take"]["usedBy"], [rec["id"]])
        s, wav, _h = self.call("GET", f"/api/recordings/{rec['id']}/sound")
        x, rate = rm.read_wav(wav)
        self.assertEqual(rate, 48000)
        self.assertAlmostEqual(len(x) / rate * 1000, line["durationMs"], delta=2)
        self.assertGreater(float(np.abs(x[:int(0.2 * rate)]).max()), 0.001)      # the words start almost at once
        store = self.app.recordings.store
        game = store.path("game", store.get(rec["id"]))
        self.assertTrue(os.path.isfile(game))
        self.assertEqual(self.call("GET", "/api/recordings/install-status")[1]["items"][rec["lineKey"]], "missing")
        # a take as a new custom line, in a pack, without its audio tags in the caption
        s, t = self.call("POST", "/api/voice/generate", {"text": "[whispers] Quiet now.", "voiceId": "VoiceKliff0000000001",
                                                         "modelId": "eleven_v3", "speaker": "Kliff"})
        s, n2 = self.call("POST", f"/api/voice/takes/{t['take']['id']}/new-line", {"pack": "my_lines", "speaker": "Kliff"})
        self.assertEqual(s, 200, n2)
        self.assertEqual((n2["line"]["captions"], n2["line"]["noSound"]), ({"eng": "Quiet now."}, False))
        self.assertEqual(self.call("DELETE", f"/api/voice/takes/{d3['take']['id']}")[0], 200)
        self.assertEqual(self.call("GET", d3["take"]["audio"])[0], 404)

    def test_a_sound_file_for_a_written_line(self):
        rec = self.write_line("Mind the gap.", speaker="Oongka")
        s, d = self.call("POST", f"/api/recordings/{rec['id']}/sound?name=mine.wav", raw=make_wav(speechlike()))
        self.assertEqual(s, 200, d)
        self.assertEqual((d["noSound"], d["lineKey"], d["captions"]), (False, rec["lineKey"], {"eng": "Mind the gap."}))
        self.assertGreater(d["durationMs"], 1900)

    def test_refusals_in_plain_words(self):
        self.connect()
        body = {"text": "Go.", "voiceId": "VoiceKliff0000000001", "modelId": "eleven_multilingual_v2"}
        self.fake.busy = 1
        s, d = self.call("POST", "/api/voice/generate", body)
        self.assertEqual((s, d["errors"]["kind"]), (429, "busy"))
        self.assertIn("busy", d["error"])
        s, d = self.call("POST", "/api/voice/generate", dict(body, voiceId="Nobody0000000000001"))
        self.assertEqual((s, d["errors"]["kind"]), (400, "voice"))
        n = len(self.speech_calls())
        s, d = self.call("POST", "/api/voice/generate", dict(body, text="x" * 5001, modelId="eleven_v3"))
        self.assertEqual((s, d["errors"]["kind"]), (400, "too_long"))
        self.assertIn("5,000", d["error"])
        self.assertEqual(len(self.speech_calls()), n)          # refused here, nothing sent
        s, d = self.call("POST", "/api/voice/generate", dict(body, text="  "))
        self.assertEqual(s, 400)
        self.app.voice.keys.save(el.SERVICE, fe.BROKE)
        s, d = self.call("POST", "/api/voice/generate", body)
        self.assertEqual((s, d["errors"]["kind"]), (402, "credits"))
        self.assertIn("credits", d["error"])
        self.app.voice.keys.delete(el.SERVICE)
        s, d = self.call("POST", "/api/voice/generate", body)
        self.assertEqual((s, d["errors"]["kind"]), (400, "key"))
        self.assertIn("Connect your ElevenLabs account", d["error"])

    def test_the_sound_quality_the_plan_offers(self):
        self.fake.plan = "pro"
        self.connect()
        self.call("POST", "/api/voice/generate", {"text": "One.", "voiceId": "VoiceKliff0000000001"})
        self.assertEqual(self.speech_calls()[-1]["query"]["output_format"], "wav_44100")
        s, lst = self.call("GET", "/api/voice/takes")
        s, audio, h = self.call("GET", lst["items"][0]["audio"])
        self.assertEqual((audio[:4], h["Content-Type"]), (b"RIFF", "audio/wav"))
        self.fake.plan = "free"
        self.call("GET", "/api/voice/account?fresh=1")            # the plan changed: start again from its best
        self.call("POST", "/api/voice/generate", {"text": "Two.", "voiceId": "VoiceKliff0000000001"})
        self.assertEqual(self.speech_calls()[-1]["query"]["output_format"], "mp3_44100_128")

    def test_missing_voices_of_a_pack_and_what_is_needed_first(self):
        self.connect()
        a = self.write_line("One.", speaker="Damian")
        self.write_line("Two.", speaker="Kliff")
        s, plan = self.call("POST", "/api/voice/missing", {"pack": "my_lines"})
        self.assertEqual(s, 200, plan)
        self.assertEqual(len(plan["items"]), 2)
        self.assertEqual(plan["problems"][:2], ["Pick a voice for Kliff under Character voices first.",
                                                "Pick a voice for Damiane under Character voices first."])
        self.assertEqual(plan["items"][0]["line"], a["id"])

    def test_history_brought_in_once(self):
        self.connect()
        s, d = self.call("GET", "/api/voice/history")
        self.assertEqual(s, 200, d)
        self.assertEqual([(i["id"], i["imported"]) for i in d["items"]], [("Hist0001", False), ("Hist0002", False)])
        self.assertEqual(self.fake.calls("/v1/history")[-1]["query"]["source"], "TTS")
        s, d = self.call("POST", "/api/voice/history/import", {"ids": ["Hist0001", "../etc"]})
        self.assertEqual(s, 200, d)
        self.assertEqual([t["source"] for t in d["items"]], ["elevenlabs"])
        self.assertEqual(d["items"][0]["text"], "We ride at dawn.")
        n = len(self.fake.requests)
        s, d = self.call("POST", "/api/voice/history/import", {"ids": ["Hist0001"]})
        self.assertEqual((d["items"], len(self.fake.requests)), ([], n))
        self.assertTrue(self.call("GET", "/api/voice/history")[1]["items"][0]["imported"])

    def test_audio_tags_are_learned_and_never_reach_a_caption(self):
        """Web tool 0.6.5: the owner's own tags are offered first (and the starters for someone new), a new one as soon as
        a take with it is made; a line written with tags keeps them for its voice only, and the game never gets a tag."""
        import audiotags
        self.connect()
        st = self.call("GET", "/api/voice")[1]
        self.assertEqual((st["learned"]["mine"], st["learned"]["starters"], st["tags"]), ([], audiotags.STARTERS, audiotags.STARTERS))
        # "Write a line" with tags in it (how "[shiver][calm]" got into a caption before 0.6.5)
        a = self.write_line("[shiver][calm]This cold takes me back north.")
        self.assertEqual((a["captions"], a["name"], a["voiceText"]),
                         ({"eng": "This cold takes me back north."}, "This cold takes me back north.",
                          "[shiver][calm]This cold takes me back north."))
        tags = self.call("GET", "/api/voice/tags")[1]
        self.assertEqual(tags["order"]["Kliff"], ["[calm]", "[shiver]"])
        # its voice says the words with the tags; the dialogue it is in goes to the game without them
        self.call("PUT", "/api/voice/characters", {"Kliff": {"voiceId": "VoiceKliff0000000001", "voiceName": "Grizzled Captain",
                                                             "modelId": "eleven_v3"}})
        s, c = self.call("POST", "/api/conversations", {"name": "North", "steps": [
            STEP, dict(self.call("GET", f"/api/recordings/{a['id']}/step?lang=eng")[1])]})
        self.assertEqual(s, 200, c)
        cid = c["item"]["id"]
        s, plan = self.call("POST", "/api/voice/missing", {"conversation": cid})
        self.assertEqual(plan["items"][0]["text"], "[shiver][calm]This cold takes me back north.")
        it = plan["items"][0]
        s, d = self.call("POST", "/api/voice/generate", {"line": a["id"], "use": True, "conversation": cid, "text": it["text"],
                                                         "voiceId": it["voiceId"], "modelId": it["modelId"], "settings": it["settings"]})
        self.assertEqual(s, 200, d)
        self.assertEqual(self.speech_calls()[-1]["body"]["text"], "[shiver][calm]This cold takes me back north.")
        self.assertEqual(d["line"]["captions"], {"eng": "This cold takes me back north."})
        mine = next(x for x in self.game_file()["conversations"] if x["id"] == cid)
        self.assertEqual(mine["steps"][1]["text"], "This cold takes me back north.")
        self.assertNotIn("[", json.dumps(mine["steps"][1], ensure_ascii=False))
        # a take made with a new tag: offered at once (the answer carries the lists), Oongka's tags first for Oongka
        s, d = self.call("POST", "/api/voice/generate", {"text": "[ low pitch] [raspy] Don't wander off.", "speaker": "Oongka",
                                                         "voiceId": "VoiceKliff0000000001", "modelId": "eleven_v3"})
        self.assertEqual(s, 200, d)
        self.assertEqual(d["tags"]["order"]["Oongka"][:2], ["[low pitch]", "[raspy]"])
        self.assertEqual(d["tags"]["order"]["Kliff"][:2], ["[calm]", "[shiver]"])
        self.assertNotIn("[ low pitch]", d["tags"]["order"]["Kliff"])
        self.assertEqual(self.call("GET", "/api/voice")[1]["learned"], self.call("GET", "/api/voice/tags")[1])
        # the voice panel of the line opens with what its voice said; a take of it as a new line keeps a clean caption
        line = self.call("GET", f"/api/recordings/{a['id']}")[1]
        self.assertEqual(line.get("voiceText"), "[shiver][calm]This cold takes me back north.")
        s, n = self.call("POST", f"/api/voice/takes/{d['take']['id']}/new-line", {"pack": "my_lines", "speaker": "Oongka"})
        self.assertEqual(s, 200, n)
        self.assertEqual((n["line"]["captions"], n["line"]["name"], n["line"]["voiceText"]),
                         ({"eng": "Don't wander off."}, "Don't wander off.", "[ low pitch] [raspy] Don't wander off."))
        # editing a caption with a tag in it keeps the tag for the voice, never in the caption
        s, e = self.call("PUT", f"/api/recordings/{n['line']['id']}", {"captions": {"eng": "[warning] Don't wander off."}})
        self.assertEqual(s, 200, e)
        self.assertEqual((e["captions"]["eng"], e["voiceText"]), ("Don't wander off.", "[warning] Don't wander off."))

    def test_a_pack_with_a_written_line_is_shared_and_added_again(self):
        self.write_line("Not voiced yet.")
        s, raw, _h = self._raw_get("/api/packs/my_lines/export")
        self.assertEqual(s, 200)
        names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        self.assertEqual(names, ["my_lines/pack.json"])
        rep = self.app.import_pack(raw, "keep")
        self.assertTrue(rep["imported"], rep)
        p = self.app.library.get(rep["pack"]["id"])
        self.assertEqual([(x["noSound"], x["durationMs"]) for x in p["lines"]], [(True, 0)])

    def _raw_get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        out = r.read()
        c.close()
        return r.status, out, dict(r.getheaders())

    # ------------------------------------------------------------------ other websites
    def test_other_websites_cannot_use_it(self):
        self.connect()
        body = {"text": "Go.", "voiceId": "VoiceKliff0000000001"}
        n = len(self.speech_calls())
        s, d = self.call("POST", "/api/voice/generate", body, studio_header=False)     # a form on another site
        self.assertEqual(s, 403)
        s, d = self.call("POST", "/api/voice/key", {"key": "sk_other_site_key_000"}, studio_header=False)
        self.assertEqual(s, 403)
        s, d = self.call("POST", "/api/voice/generate", body, headers={"Origin": "https://evil.example"})
        self.assertEqual(s, 403)
        s, d = self.call("GET", "/api/voice/account", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(s, 403)
        s, d = self.call("POST", "/api/conversations", {"name": "x", "steps": []}, headers={"Sec-Fetch-Site": "same-site"})
        self.assertEqual(s, 403)
        s, d = self.call("POST", "/api/voice/generate", body, headers={"Host": "attacker.example:80"})
        self.assertEqual(s, 403)
        self.assertEqual(len(self.speech_calls()), n)            # nothing was spent
        self.assertEqual(self.app.voice.keys.get(el.SERVICE), fe.GOOD)
        # the studio's own page: same origin, its header
        s, d = self.call("POST", "/api/voice/generate", body, headers={"Origin": f"http://127.0.0.1:{self.port}",
                                                                        "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(s, 200, d)
        # reading is allowed without the header (nothing is spent): the page's plain GETs keep working
        self.assertEqual(self.call("GET", "/api/voice", studio_header=False)[0], 200)


class ElevenLabsPieces(unittest.TestCase):
    def test_error_shapes(self):
        e = el.parse_error(401, json.dumps({"detail": {"type": "authentication_error", "code": "unauthorized",
                                                       "status": "missing_permissions", "message": "The API key you used "
                                                       "is missing the permission text_to_speech to execute this operation."}}).encode())
        self.assertEqual((e.kind, e.permission), ("permission", "text_to_speech"))
        self.assertIn("“Text to Speech”", e.message)
        e = el.parse_error(403, json.dumps({"detail": {"type": "authorization_error", "code": "insufficient_permissions",
                                                       "message": "Not allowed"}}).encode())
        self.assertEqual(e.kind, "permission")
        e = el.parse_error(422, json.dumps({"detail": [{"loc": ["body", "text"], "msg": "field required", "type": "missing"}]}).encode())
        self.assertEqual(e.kind, "refused")
        self.assertIn("field required", e.message)
        e = el.parse_error(402, json.dumps({"detail": {"type": "payment_required", "code": "insufficient_credits"}}).encode())
        self.assertEqual(e.kind, "credits")
        e = el.parse_error(400, json.dumps({"detail": {"code": "text_too_long", "message": "x"}}).encode())
        self.assertEqual(e.kind, "too_long")
        e = el.parse_error(401, json.dumps({"detail": {"status": "detected_unusual_activity", "message": "Unusual activity detected."}}).encode())
        self.assertEqual(e.kind, "unusual")
        e = el.parse_error(503, b"<html>down</html>")
        self.assertEqual(e.kind, "busy")
        e = el.parse_error(400, json.dumps({"detail": {"code": "x", "message": "bad key sk_SECRET"}}).encode(), "sk_SECRET")
        self.assertNotIn("sk_SECRET", e.message)

    def test_speech_window_keeps_audio_tags_at_the_ends(self):
        al = {"characters": list("[sighs] Fine."), "starts": [i * 0.1 for i in range(13)],
              "ends": [i * 0.1 + 0.1 for i in range(13)]}
        a, b = el.speech_window(al, "[sighs] Fine.")
        self.assertEqual((a, round(b, 3)), (None, 1.2))          # to the last letter, not the full stop
        al = {"characters": list("Hi [laughs]"), "starts": [i * 0.1 for i in range(11)],
              "ends": [i * 0.1 + 0.1 for i in range(11)]}
        a, b = el.speech_window(al, "Hi [laughs]")
        self.assertEqual((round(a, 3), b), (0.0, None))
        self.assertIsNone(el.speech_window(None, "x"))

    def test_trim_never_cuts_a_sound(self):
        rate = 48000
        t = np.arange(rate) / rate
        x = np.concatenate([np.zeros(rate // 2), 0.3 * np.sin(2 * np.pi * 200 * t), np.zeros(rate // 2),
                            0.05 * np.sin(2 * np.pi * 300 * t[:rate // 4]), np.zeros(rate)]).astype(np.float32)
        # the words end at 1.5 s, but a quieter sound (a sigh) follows: it stays
        y = rm.trim_to_speech(x, rate, (0.5, 1.5))
        self.assertGreater(len(y) / rate, 2.25 - 0.44)         # to past the end of the quiet sound
        self.assertLess(len(y) / rate, 2.0)
        # an audio tag at both ends ([sighs] ... [laughs]): nothing is cut
        self.assertEqual(len(rm.trim_to_speech(x, rate, (None, None))), len(x))
        # only the end known: the silence before stays
        self.assertEqual(float(np.abs(rm.trim_to_speech(x, rate, (None, 1.5))[:rate // 4]).max()), 0.0)

    def test_settings_and_formats(self):
        self.assertEqual(el.clean_settings({"stability": 0.8}, ["stability"]), {"stability": 1.0})
        self.assertEqual(el.clean_settings({"speed": 0.1}, ["speed"]), {"speed": 0.7})
        self.assertEqual(el.format_order("pro"), ["wav_44100", "mp3_44100_192", "mp3_44100_128"])
        self.assertEqual(el.format_order("creator"), ["mp3_44100_192", "mp3_44100_128"])
        self.assertEqual(el.format_order("free"), ["mp3_44100_128"])
        self.assertEqual(el.estimate("abcd", {"costPerChar": 0.5}), (4, 2))
        self.assertEqual(el.estimate("abc", {"costPerChar": 0.5}), (3, 2))
        w = el.pcm_to_wav(b"\x01\x00" * 100, 24000)
        x, rate = rm.read_wav(w)
        self.assertEqual((len(x), rate), (100, 24000))


if __name__ == "__main__":
    unittest.main()
