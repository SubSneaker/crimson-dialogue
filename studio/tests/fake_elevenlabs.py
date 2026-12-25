"""A stand-in for ElevenLabs' HTTP service, run inside the test process on 127.0.0.1 (never the real one). It answers
the calls the studio makes with the shapes re\\inv\\elevenlabs\\NOTES.md documents, records every request it gets, and
can be told to refuse the way ElevenLabs refuses (wrong key, missing permission, no credits, busy, a sound quality
the plan does not offer).

Keys it knows (the value of the xi-api-key header):
    GOOD        everything allowed, plan `plan`
    RESTRICTED  a restricted key without voices_read and user_read
    BROKE       no credits left for making voices
    anything else: 401 invalid_api_key
"""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np

GOOD = "sk_good_TEST_KEY_0123456789abcdef"
RESTRICTED = "sk_restricted_TEST_KEY_0123456789"
BROKE = "sk_broke_TEST_KEY_0123456789abcdef"

RATE = 44100
LEAD, SPEECH, TAIL = 0.4, 1.5, 0.9          # seconds of silence, words, silence in every voice it makes


def wav_bytes(x, rate=RATE):
    import struct
    raw = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    return b"RIFF" + struct.pack("<I", len(body)) + body


def voice_sound():
    t = np.arange(int(SPEECH * RATE)) / RATE
    words = 0.2 * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2) * (np.sin(2 * np.pi * 180 * t) + 0.4 * np.sin(2 * np.pi * 540 * t))
    return np.concatenate([np.zeros(int(LEAD * RATE)), words, np.zeros(int(TAIL * RATE))])


def missing(perm):
    return 401, {"detail": {"type": "authentication_error", "code": "unauthorized", "status": "missing_permissions",
                            "message": f"The API key you used is missing the permission {perm} to execute this operation.",
                            "request_id": "r1"}}


MODELS = [
    {"model_id": "eleven_multilingual_v2", "name": "Eleven Multilingual v2", "can_do_text_to_speech": True,
     "can_use_style": True, "can_use_speaker_boost": True, "maximum_text_length_per_request": 10000,
     "model_rates": {"character_cost_multiplier": 1.0, "cost_discount_multiplier": 1.0},
     "languages": [{"language_id": "en", "name": "English"}]},
    {"model_id": "eleven_flash_v2_5", "name": "Eleven Flash v2.5", "can_do_text_to_speech": True,
     "can_use_style": False, "can_use_speaker_boost": True, "maximum_text_length_per_request": 40000,
     "model_rates": {"character_cost_multiplier": 0.5}},
    {"model_id": "eleven_v3", "name": "Eleven v3", "can_do_text_to_speech": True, "can_use_style": True,
     "can_use_speaker_boost": False, "maximum_text_length_per_request": 5000,
     "model_rates": {"character_cost_multiplier": 1.0}},
    {"model_id": "eleven_v4", "name": "Eleven v4", "can_do_text_to_speech": True, "can_use_style": False,
     "can_use_speaker_boost": False, "maximum_text_length_per_request": 10000,
     "model_rates": {"character_cost_multiplier": 1.0}},
    {"model_id": "eleven_multilingual_sts_v2", "name": "Speech to speech", "can_do_text_to_speech": False},
]
VOICES = [
    {"voice_id": "VoiceKliff0000000001", "name": "Grizzled Captain", "category": "premade",
     "labels": {"accent": "british", "age": "middle_aged", "gender": "male", "use_case": "characters"},
     "description": "Rough and low.", "preview_url": "https://storage.example/preview1.mp3", "is_owner": False},
    {"voice_id": "VoiceMine00000000002", "name": "My designed voice", "category": "generated",
     "labels": {"gender": "female"}, "preview_url": "javascript:alert(1)", "is_owner": True},
]
SHARED = [
    {"public_owner_id": "Owner0001", "voice_id": "Shared000000000001", "name": "Old Sage", "accent": "british",
     "gender": "male", "age": "old", "descriptive": "wise", "use_case": "narrative_story", "category": "professional",
     "language": "en", "description": "A calm old man.", "preview_url": "https://storage.example/sage.mp3",
     "cloned_by_count": 1200, "free_users_allowed": True, "is_added_by_user": False},
]
HISTORY = [
    {"history_item_id": "Hist0001", "request_id": "req-h1", "voice_id": "VoiceKliff0000000001",
     "voice_name": "Grizzled Captain", "model_id": "eleven_multilingual_v2", "text": "We ride at dawn.",
     "date_unix": 1763700000, "character_count_change_from": 0, "character_count_change_to": 16,
     "content_type": "audio/mpeg", "state": "created", "settings": {"stability": 0.5}},
    {"history_item_id": "Hist0002", "voice_id": "VoiceKliff0000000001", "voice_name": "Grizzled Captain",
     "model_id": "eleven_v3", "text": "[sighs] Again?", "date_unix": 1763600000, "state": "created"},
]


class FakeElevenLabs:
    def __init__(self, plan="creator"):
        self.plan = plan
        self.requests = []
        self.busy = 0               # this many speech requests are answered "busy" first
        self.echo_key_in_errors = False
        self.refuse_context = False  # answer 400 when previous_text / next_text / request ids are sent
        self.plain_audio = False     # MP3 asked for: an ordinary WAV anyway (the browser tests' studio has the real
                                     # sound converter, which cannot read the stand-in "DEC:" files)
        self.used = 1200
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    return json.loads(raw) if raw else None
                except ValueError:
                    return raw

            def _reply(self, status, obj, ctype="application/json", extra=None):
                data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _go(self, method):
                u = urlparse(self.path)
                req = {"method": method, "path": u.path, "query": {k: v if len(v) > 1 else v[0] for k, v in parse_qs(u.query).items()},
                       "headers": {k.lower(): v for k, v in self.headers.items()}, "body": self._body()}
                fake.requests.append(req)
                status, obj, *rest = fake.answer(req)
                self._reply(status, obj, *rest)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

            def do_DELETE(self):
                self._go("DELETE")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def calls(self, path_start=""):
        return [r for r in self.requests if r["path"].startswith(path_start)]

    # ------------------------------------------------------------------ the answers
    def answer(self, req):
        key = req["headers"].get("xi-api-key", "")
        path, method = req["path"], req["method"]
        if key not in (GOOD, RESTRICTED, BROKE):
            msg = "Invalid API key" + (f" {key}" if self.echo_key_in_errors else "")
            return 401, {"detail": {"type": "authentication_error", "code": "unauthorized", "status": "invalid_api_key",
                                    "message": msg, "request_id": "r0"}}
        if path == "/v1/user":
            if key == RESTRICTED:
                return missing("user_read")
            return 200, {"user_id": "u1", "first_name": "Ada", "subscription": {"tier": self.plan}}
        if path == "/v1/user/subscription":
            if key == RESTRICTED:
                return missing("user_read")
            return 200, {"tier": self.plan, "character_count": self.used, "character_limit": 100000,
                         "next_character_count_reset_unix": 1767225600, "status": "active", "voice_slots_used": 3,
                         "voice_limit": 30}
        if path == "/v1/models":
            return 200, MODELS
        if path == "/v2/voices":
            if key == RESTRICTED:
                return missing("voices_read")
            return 200, {"voices": VOICES, "has_more": False, "total_count": len(VOICES)}
        if path == "/v1/shared-voices":
            if key == RESTRICTED:
                return missing("voices_read")
            return 200, {"voices": SHARED, "has_more": True, "last_sort_id": "x"}
        if path == "/v1/voices/add" and method == "POST":
            if key == RESTRICTED:
                return missing("voices_write")
            if self.plan == "free":
                return 400, {"detail": {"status": "can_not_use_instant_voice_cloning",
                                        "message": "Your subscription has no access to use instant voice cloning, please upgrade."}}
            if not isinstance(req["body"], bytes) or b'name="files"; filename=' not in req["body"]:
                return 422, {"detail": [{"loc": ["body", "files"], "msg": "field required", "type": "value_error"}]}
            return 200, {"voice_id": "Copied000000000001", "requires_verification": False}
        if path.startswith("/v1/voices/add/") and method == "POST":
            return 200, {"voice_id": "AddedVoice00000001"}
        if path.startswith("/v1/text-to-speech/") and path.endswith("/with-timestamps") and method == "POST":
            return self.speech(req, key)
        if path == "/v1/history":
            return 200, {"history": HISTORY, "has_more": False, "last_history_item_id": "Hist0002"}
        if path.startswith("/v1/history/") and path.endswith("/audio"):
            return 200, b"DEC:" + wav_bytes(voice_sound()), "audio/mpeg"
        if path.startswith("/v1/history/"):
            hid = path.split("/")[3]
            for h in HISTORY:
                if h["history_item_id"] == hid:
                    return 200, h
            return 404, {"detail": {"type": "not_found", "code": "history_item_not_found", "status": "not_found",
                                    "message": "Not found"}}
        return 404, {"detail": {"type": "not_found", "code": "not_found", "message": "No such path"}}

    def speech(self, req, key):
        body = req["body"] if isinstance(req["body"], dict) else {}
        text = body.get("text") or ""
        if not text:
            return 400, {"detail": {"type": "validation_error", "code": "empty_text", "status": "empty_text",
                                    "message": "Text is empty."}}
        voice = req["path"].split("/")[3]
        if not voice.startswith(("Voice", "Added", "Shared")):
            return 404, {"detail": {"type": "not_found", "code": "voice_not_found", "status": "voice_not_found",
                                    "message": "Voice not found"}}
        if key == BROKE:
            return 401, {"detail": {"type": "payment_required", "code": "insufficient_credits", "status": "quota_exceeded",
                                    "message": "This request exceeds your quota."}}
        if self.busy > 0:
            self.busy -= 1
            return 429, {"detail": {"type": "rate_limit_error", "code": "concurrent_limit_exceeded",
                                    "status": "too_many_concurrent_requests", "message": "Too many concurrent requests"}}
        fmt = req["query"].get("output_format", "mp3_44100_128")
        allowed = {"free": ("mp3_44100_128",), "starter": ("mp3_44100_128",),
                   "creator": ("mp3_44100_128", "mp3_44100_192"),
                   "pro": ("mp3_44100_128", "mp3_44100_192", "wav_44100")}[self.plan]
        if fmt not in allowed:
            return 403, {"detail": {"type": "authorization_error", "code": "feature_not_available",
                                    "status": "invalid_output_format",
                                    "message": f"The output_format {fmt} is not available on your plan."}}
        if self.refuse_context and any(k in body for k in ("previous_text", "next_text", "previous_request_ids")):
            return 400, {"detail": [{"loc": ["body", "previous_text"], "msg": "not supported for this model",
                                     "type": "value_error"}]}
        x = voice_sound()
        audio = wav_bytes(x) if fmt.startswith("wav_") or self.plain_audio else b"DEC:" + wav_bytes(x)
        n = len(text)
        starts = [LEAD + SPEECH * i / n for i in range(n)]
        ends = [LEAD + SPEECH * (i + 1) / n for i in range(n)]
        self.used += n
        rid = f"req-{len(self.calls('/v1/text-to-speech/'))}"
        return 200, {"audio_base64": base64.b64encode(audio).decode(),
                     "alignment": {"characters": list(text), "character_start_times_seconds": starts,
                                   "character_end_times_seconds": ends},
                     "normalized_alignment": None}, "application/json", {"request-id": rid, "character-cost": str(n)}
