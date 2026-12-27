"""ElevenLabs text to speech for CDBanter Studio: the calls to ElevenLabs' own HTTP service, standard library only.

What was relied on (paths, fields, errors, limits, with the pages they come from) is written down in
re\\inv\\elevenlabs\\NOTES.md. In short:

    every call      header xi-api-key: <the owner's key>; nothing else about the owner or the PC (neutral User-Agent)
    account         GET  /v1/user, GET /v1/user/subscription
    voices          GET  /v2/voices, GET /v1/shared-voices, POST /v1/voices/add/{public owner id}/{voice id},
                    POST /v1/voices/add (a new voice from a sound file: the one call that is a form, not JSON)
    models          GET  /v1/models
    speech          POST /v1/text-to-speech/{voice id}/with-timestamps?output_format=...  (JSON in, JSON with the
                    sound in base64 and the timing of every character out; headers request-id and character-cost)
    history         GET  /v1/history, GET /v1/history/{id}/audio

The key is passed in by the caller for each client and is never written anywhere, never put in an error message and
never sent to any other address. The network call is a parameter (`transport`) and the address is a parameter
(`base_url`), so the tests talk to a fake ElevenLabs on this PC and never to the real one.
"""
import base64
import json
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://api.elevenlabs.io"
KEYS_PAGE = "https://elevenlabs.io/app/developers/api-keys"
USER_AGENT = "CDBanterStudio"
TIMEOUT = 120
SERVICE = "elevenlabs"          # its name in keystore.py

# What each part of the studio needs a restricted key to allow. The names are ElevenLabs' own permission names as
# its errors give them ("... is missing the permission voices_read ..."); `label` is how its key page shows them.
PERMISSIONS = {
    "text_to_speech": {"label": "Text to Speech", "for": "making voices"},
    "voices_read": {"label": "Voices: Read", "for": "listing your voices and the Voice Library"},
    "voices_write": {"label": "Voices: Write", "for": "adding a Voice Library voice to your voices, and making a voice from a character's lines"},
    "models_read": {"label": "Models: Access", "for": "the list of models (without it the studio uses its own list)"},
    "user_read": {"label": "User: Read", "for": "showing your plan and the credits left"},
    "speech_history_read": {"label": "History: Read", "for": "bringing in what you made on elevenlabs.io"},
}

# Sound formats, best first. ElevenLabs' rules (output_format in its reference): 44.1 kHz WAV/PCM needs the Pro plan or
# above, MP3 at 192 kbps the Creator plan or above, MP3 at 128 kbps every plan (the default). A refused format is
# answered with an error before anything is made, so the next one is tried.
FORMATS = ("wav_44100", "mp3_44100_192", "mp3_44100_128")
FORMAT_FOR_PLAN = {"pro": 0, "scale": 0, "business": 0, "enterprise": 0, "growing_business": 0,
                   "creator": 1, "starter": 2, "free": 2}

# The models the studio knows when the key may not read ElevenLabs' list (models_read). Limits from the Models page.
KNOWN_MODELS = [
    {"model_id": "eleven_v4", "name": "Eleven v4", "maximum_text_length_per_request": 10000},
    {"model_id": "eleven_v3", "name": "Eleven v3", "maximum_text_length_per_request": 5000},
    {"model_id": "eleven_multilingual_v2", "name": "Eleven Multilingual v2", "maximum_text_length_per_request": 10000},
    {"model_id": "eleven_flash_v2_5", "name": "Eleven Flash v2.5", "maximum_text_length_per_request": 40000,
     "model_rates": {"character_cost_multiplier": 0.5}},
]
DEFAULT_MODEL = "eleven_multilingual_v2"     # ElevenLabs' own default for model_id
# Voice settings as ElevenLabs names them, with its defaults (VoiceSettingsResponseModel) and ranges.
DEFAULT_SETTINGS = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.0}
SPEED_RANGE = (0.7, 1.2)
V3_STABILITY = (0.0, 0.5, 1.0)               # Creative, Natural, Robust

VOICE_ID_RE = re.compile(r"^[A-Za-z0-9]{1,64}$")
MODEL_ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
OWNER_ID_RE = re.compile(r"^[A-Za-z0-9]{1,128}$")
HISTORY_ID_RE = re.compile(r"^[A-Za-z0-9]{1,64}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class TransportError(Exception):
    pass


class ElevenError(Exception):
    """A problem in plain words. `kind`: key, permission, credits, busy, too_long, voice, format, model, settings,
    unusual, refused, unreachable, answer. `permission`: ElevenLabs' name of the missing permission (or "")."""

    def __init__(self, message, kind="refused", status=0, permission="", code=""):
        super().__init__(message)
        self.message, self.kind, self.status, self.permission, self.code = message, kind, status, permission, code


def http_transport(method, url, headers, body=None, timeout=TIMEOUT):
    """-> (status, {header name in small letters: value}, body bytes). TransportError when it cannot be reached."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        try:
            data = e.read()
        except Exception:
            data = b""
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, data
    except (urllib.error.URLError, OSError, ValueError):
        raise TransportError()


# ------------------------------------------------------------------------------------------------ model facts
def model_family(model_id):
    m = str(model_id or "")
    if m.startswith("eleven_v4"):
        return "v4"
    if m.startswith("eleven_v3"):
        return "v3"
    return "classic"


def model_controls(model):
    """Which voice settings a model takes: ElevenLabs' text to speech page says Eleven v4 uses Stability and Similarity
    only; Eleven v3 has no Speed, no Similarity and no Speaker boost; the earlier models have all five, as far as the
    model list's can_use_style / can_use_speaker_boost allow."""
    fam = model_family(model.get("model_id"))
    if fam == "v4":
        return ["stability", "similarity_boost"]
    if fam == "v3":
        return ["stability"]
    out = ["speed", "stability", "similarity_boost"]
    if model.get("can_use_style", True):
        out.append("style")
    if model.get("can_use_speaker_boost", True):
        out.append("use_speaker_boost")
    return out


def model_info(m):
    """A model as the page needs it."""
    rates = m.get("model_rates") if isinstance(m.get("model_rates"), dict) else {}
    try:
        mult = float(rates.get("character_cost_multiplier", 1.0))
    except (TypeError, ValueError):
        mult = 1.0
    try:
        disc = float(rates.get("cost_discount_multiplier", 1.0))
    except (TypeError, ValueError):
        disc = 1.0
    limit = m.get("maximum_text_length_per_request") or m.get("max_characters_request_subscribed_user") or 5000
    fam = model_family(m.get("model_id"))
    return {"id": str(m.get("model_id")), "name": str(m.get("name") or m.get("model_id")),
            "description": str(m.get("description") or "")[:400],
            "maxChars": int(limit), "costPerChar": round(mult * disc, 4), "family": fam,
            "controls": model_controls(m), "tags": fam in ("v3", "v4"),
            "continuity": fam != "v3",               # request stitching is not available for Eleven v3
            "languages": [str((x or {}).get("name") or "") for x in (m.get("languages") or [])][:80]}


def clean_settings(settings, controls):
    """Only the settings the model takes, inside their ranges (ElevenLabs refuses or ignores others)."""
    s = dict(DEFAULT_SETTINGS)
    for k in DEFAULT_SETTINGS:
        if k in (settings or {}):
            s[k] = (settings or {})[k]
    out = {}
    for k in controls:
        v = s[k]
        if k == "use_speaker_boost":
            out[k] = bool(v)
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = DEFAULT_SETTINGS[k]
        lo, hi = SPEED_RANGE if k == "speed" else (0.0, 1.0)
        out[k] = round(min(hi, max(lo, v)), 3)
    if controls == ["stability"]:                   # Eleven v3: one of three stops
        out["stability"] = min(V3_STABILITY, key=lambda x: abs(x - out["stability"]))
    return out


def estimate(text, model):
    """(characters, credits) for one request. Credits per character come from the model list's model_rates."""
    n = len(text or "")
    return n, int(-(-n * float(model.get("costPerChar", 1.0)) // 1))


def format_order(plan):
    start = FORMAT_FOR_PLAN.get(str(plan or "").lower(), 2)
    return list(FORMATS[start:])


def pcm_to_wav(raw, rate):
    """Raw 16-bit mono samples (ElevenLabs' pcm_*) -> a WAV file."""
    import struct
    raw = raw[:len(raw) // 2 * 2]
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    if len(raw) & 1:
        body += b"\0"
    return b"RIFF" + struct.pack("<I", len(body)) + body


def multipart(fields, files):
    """A form with files -> (content type, bytes). files: [(field, file name, type, bytes)]."""
    while True:
        mark = secrets.token_hex(16).encode()
        if not any(mark in data for _f, _n, _t, data in files):
            break
    out = []
    for k, v in fields.items():
        out.append(b"--" + mark + f'\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + str(v).encode("utf-8") + b"\r\n")
    for field, name, kind, data in files:
        name = re.sub(r"[^A-Za-z0-9._-]", "-", name)
        out.append(b"--" + mark + f'\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
                                  f"Content-Type: {kind}\r\n\r\n".encode() + data + b"\r\n")
    out.append(b"--" + mark + b"--\r\n")
    return "multipart/form-data; boundary=" + mark.decode(), b"".join(out)


def file_ext(fmt):
    return "wav" if fmt.startswith(("wav_", "pcm_")) else "mp3"


# ------------------------------------------------------------------------------------------------ errors
_BUSY = {"too_many_concurrent_requests", "concurrent_limit_exceeded", "rate_limit_exceeded", "system_busy"}
_CREDITS = {"quota_exceeded", "insufficient_credits", "payment_required"}
_KEY = {"invalid_api_key", "needs_authorization", "api_key_expired"}
_PERM = {"missing_permissions", "insufficient_permissions"}
_TOO_LONG = {"text_too_long", "max_character_limit_exceeded"}
_VOICE = {"voice_not_found", "voice_access_denied", "voice_does_not_exist"}
_FORMAT = {"invalid_output_format", "output_format_not_allowed"}
_MODEL = {"model_access_denied", "unsupported_model", "model_not_found", "model_not_available"}


def parse_error(status, body, key=""):
    """ElevenLabs' answer to a refused request -> ElevenError in plain words. Its answers look like
    {"detail": {"type", "code", "message", "status", "request_id"}} ("status" is its older field and still carries the
    specific reason), or {"detail": [{"loc", "msg", "type"}]} when a field is not valid."""
    try:
        d = json.loads(body.decode("utf-8")) if body else {}
    except (ValueError, UnicodeDecodeError):
        d = {}
    det = d.get("detail") if isinstance(d, dict) else None
    names, msg, typ = set(), "", ""
    if isinstance(det, dict):
        names = {str(det.get("code") or ""), str(det.get("status") or "")} - {""}
        msg = str(det.get("message") or "")
        typ = str(det.get("type") or "")
    elif isinstance(det, list):
        msg = "; ".join(str((x or {}).get("msg") or "") for x in det if isinstance(x, dict))[:300]
        names = {"validation_error"}
    elif isinstance(det, str):
        msg = det
    if key:
        msg = msg.replace(key, "[key]")
    low = msg.lower()
    code = sorted(names)[0] if names else ""
    if names & _PERM or "missing the permission" in low:
        m = re.search(r"missing the permission[s]? ([a-z_]+)", low)
        perm = m.group(1) if m else ""
        p = PERMISSIONS.get(perm)
        what = f"“{p['label']}” ({p['for']})" if p else (f"“{perm}”" if perm else "a permission this needs")
        return ElevenError(f"Your ElevenLabs key does not allow {what}. On the ElevenLabs key page, edit the key "
                           "and allow it, or make a new key.", "permission", status, perm, code)
    if names & _KEY or (status == 401 and not names & (_CREDITS | {"detected_unusual_activity"})):
        return ElevenError("ElevenLabs did not accept the key. Check that it is complete and still valid (keys can "
                           "expire), or make a new one on the ElevenLabs key page.", "key", status, code=code)
    if "detected_unusual_activity" in names or "unusual activity" in low:
        return _unusual(status, code)
    if names & _CREDITS or status == 402:
        return ElevenError("Your ElevenLabs account does not have enough credits left for this. Wait for the "
                           "monthly reset or add credits on elevenlabs.io, then try again.", "credits", status, code=code)
    if names & _BUSY or status == 429:
        return ElevenError("ElevenLabs is busy with other requests from your account right now. Wait a moment, then "
                           "try again.", "busy", status, code=code)
    if names & _TOO_LONG:
        return ElevenError("The text is too long for one request with this model. Shorten it, or split it into two "
                           "lines.", "too_long", status, code=code)
    if names & _VOICE:
        return ElevenError("This voice is not in your ElevenLabs voices (any more), or your plan cannot use it. "
                           "Pick another voice.", "voice", status, code=code)
    if names & _FORMAT or ("output_format" in low and status in (400, 403)) \
            or (names & {"feature_not_available", "subscription_required"} and "format" in low):
        return ElevenError("Your ElevenLabs plan does not offer this sound quality.", "format", status, code=code)
    if names & _MODEL:
        return ElevenError("Your ElevenLabs account cannot use this model. Pick another model.", "model", status,
                           code=code)
    if "can_not_use_instant_voice_cloning" in names or "instant voice cloning" in low:
        return ElevenError("Your ElevenLabs plan cannot make a voice from a sound file. A paid plan can. You can still "
                           "download the file and use it elsewhere.", "plan", status, code=code)
    if "voice_limit_reached" in names or "maximum amount of custom voices" in low:
        return ElevenError("Your ElevenLabs account has no room for another voice. Delete one you do not use on "
                           "elevenlabs.io, then try again.", "voice", status, code=code)
    if "invalid_voice_settings" in names:
        return ElevenError("ElevenLabs did not accept these voice settings. Press “Reset values” and try again.",
                           "settings", status, code=code)
    if "empty_text" in names:
        return ElevenError("There is no text to speak.", "settings", status, code=code)
    if status >= 500:
        return ElevenError("ElevenLabs is having problems right now. Try again in a few minutes.", "busy", status,
                           code=code)
    if status == 404:
        return ElevenError("ElevenLabs does not know this (it may have been deleted on elevenlabs.io).", "refused",
                           status, code=code)
    words = f": {msg.rstrip('.')}." if msg else "."
    return ElevenError(f"ElevenLabs refused the request (code {status}){words}", "refused", status, code=code)


def _unusual(status, code):
    return ElevenError("ElevenLabs has paused free use from this connection (it does this for free accounts it "
                       "sees used through a VPN or a proxy). A paid plan, or another connection, lifts it.",
                       "unusual", status, code=code)


# ------------------------------------------------------------------------------------------------ the client
class Client:
    """One ElevenLabs account, by its key. Every method raises ElevenError in plain words."""

    def __init__(self, key, base_url=API_URL, transport=http_transport):
        if not key:
            raise ElevenError("Connect your ElevenLabs account first: paste your key under Account.", "key")
        self.key = key
        self.base = (base_url or API_URL).rstrip("/")
        self.transport = transport

    # -------------------------------------------------- the one way out
    def call(self, method, path, query=None, body=None, accept="application/json", timeout=TIMEOUT, form=None):
        """-> (headers, body bytes) of a 2xx answer. `body` is sent as JSON; `form` = (content type, bytes) as it is."""
        url = self.base + path
        q = [(k, v) for k, v in (query or {}).items() if v not in (None, "")]
        if q:
            url += "?" + urllib.parse.urlencode(q, doseq=True)
        headers = {"xi-api-key": self.key, "User-Agent": USER_AGENT, "Accept": accept}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        elif form is not None:
            headers["Content-Type"], data = form
        try:
            status, h, out = self.transport(method, url, headers, data, timeout)
        except TransportError:
            raise ElevenError("Could not reach ElevenLabs. Check the internet connection and try again.",
                              "unreachable") from None
        if not 200 <= status < 300:
            raise parse_error(status, out, self.key)
        return h, out

    def get_json(self, path, query=None):
        _h, out = self.call("GET", path, query)
        return self._decode(out)

    @staticmethod
    def _decode(out):
        try:
            d = json.loads(out.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ElevenError("ElevenLabs sent an answer the studio did not understand. Try again.", "answer")
        if not isinstance(d, (dict, list)):
            raise ElevenError("ElevenLabs sent an answer the studio did not understand. Try again.", "answer")
        return d

    # -------------------------------------------------- account
    def user(self):
        return self.get_json("/v1/user")

    def subscription(self):
        return self.get_json("/v1/user/subscription")

    # -------------------------------------------------- voices and models
    def voices(self, search="", page_token="", page_size=100):
        return self.get_json("/v2/voices", {"search": search[:100], "next_page_token": page_token,
                                            "page_size": max(1, min(100, int(page_size))),
                                            "sort": "name", "sort_direction": "asc", "include_total_count": "true"})

    def voice(self, voice_id):
        if not VOICE_ID_RE.match(str(voice_id or "")):
            raise ElevenError("Pick a voice.", "voice")
        return self.get_json(f"/v1/voices/{voice_id}")

    def shared_voices(self, search="", page=0, page_size=30, gender="", age="", language="", accent="", use_case="",
                      sort=""):
        q = {"page_size": max(1, min(100, int(page_size))), "page": max(0, int(page)), "search": search[:100],
             "gender": gender, "age": age, "language": language, "accent": accent, "sort": sort}
        if use_case:
            q["use_cases"] = [use_case]
        return self.get_json("/v1/shared-voices", q)

    def add_shared_voice(self, owner_id, voice_id, name):
        if not OWNER_ID_RE.match(str(owner_id or "")) or not VOICE_ID_RE.match(str(voice_id or "")):
            raise ElevenError("This voice cannot be added.", "voice")
        _h, out = self.call("POST", f"/v1/voices/add/{owner_id}/{voice_id}", body={"new_name": str(name)[:100]})
        return self._decode(out)

    def create_voice(self, name, sound, filename):
        """A new voice from one sound file (instant voice cloning). -> {voice_id, requires_verification}."""
        kind = "audio/wav" if filename.endswith(".wav") else "audio/mpeg"
        _h, out = self.call("POST", "/v1/voices/add", timeout=300,
                            form=multipart({"name": str(name)[:100], "remove_background_noise": "false"},
                                           [("files", filename, kind, sound)]))
        d = self._decode(out)
        if not isinstance(d, dict) or not VOICE_ID_RE.match(str(d.get("voice_id") or "")):
            raise ElevenError("ElevenLabs sent an answer the studio did not understand. Look under My voices whether the "
                              "voice was made before you try again.", "answer")
        return d

    def models(self):
        d = self.get_json("/v1/models")
        return d if isinstance(d, list) else []

    # -------------------------------------------------- speech
    def speech(self, voice_id, text, model_id, settings, fmt, previous_text="", next_text="",
               previous_request_ids=None, next_request_ids=None):
        """One request to POST /v1/text-to-speech/{voice_id}/with-timestamps. -> {audio (bytes of a WAV or MP3 file),
        format, alignment ({characters, starts, ends} in seconds, or None), requestId, characterCost (or None)}."""
        if not VOICE_ID_RE.match(str(voice_id or "")):
            raise ElevenError("Pick a voice.", "voice")
        if not MODEL_ID_RE.match(str(model_id or "")):
            raise ElevenError("Pick a model.", "model")
        body = {"text": text, "model_id": model_id}
        if settings:
            body["voice_settings"] = settings
        if previous_request_ids:
            body["previous_request_ids"] = [x for x in previous_request_ids if REQUEST_ID_RE.match(str(x))][-3:]
        elif previous_text:
            body["previous_text"] = previous_text
        if next_request_ids:
            body["next_request_ids"] = [x for x in next_request_ids if REQUEST_ID_RE.match(str(x))][:3]
        elif next_text:
            body["next_text"] = next_text
        h, out = self.call("POST", f"/v1/text-to-speech/{voice_id}/with-timestamps", {"output_format": fmt}, body)
        d = self._decode(out)
        try:
            audio = base64.b64decode(d.get("audio_base64") or "", validate=False)
        except (ValueError, TypeError):
            audio = b""
        if not audio:
            raise ElevenError("ElevenLabs sent no sound back. Try again.", "answer")
        if fmt.startswith(("pcm_", "wav_")) and audio[:4] != b"RIFF":
            audio = pcm_to_wav(audio, int(fmt.split("_")[1]))
        al = d.get("alignment") if isinstance(d.get("alignment"), dict) else None
        alignment = None
        if al:
            try:
                alignment = {"characters": [str(c) for c in al.get("characters") or []],
                             "starts": [float(x) for x in al.get("character_start_times_seconds") or []],
                             "ends": [float(x) for x in al.get("character_end_times_seconds") or []]}
            except (TypeError, ValueError):
                alignment = None
        cost = h.get("character-cost")
        try:
            cost = int(float(cost)) if cost not in (None, "") else None
        except ValueError:
            cost = None
        rid = h.get("request-id") or ""
        return {"audio": audio, "format": fmt, "alignment": alignment,
                "requestId": rid if REQUEST_ID_RE.match(rid) else "", "characterCost": cost}

    # -------------------------------------------------- history on elevenlabs.io
    def history(self, page_size=50, after=""):
        q = {"page_size": max(1, min(1000, int(page_size))), "source": "TTS"}
        if after and HISTORY_ID_RE.match(after):
            q["start_after_history_item_id"] = after
        return self.get_json("/v1/history", q)

    def history_audio(self, item_id):
        if not HISTORY_ID_RE.match(str(item_id or "")):
            raise ElevenError("This history item cannot be found.", "refused")
        h, out = self.call("GET", f"/v1/history/{item_id}/audio", accept="audio/mpeg")
        if not out:
            raise ElevenError("ElevenLabs sent no sound back. Try again.", "answer")
        return out, h.get("content-type", "audio/mpeg")


# ------------------------------------------------------------------------------------------------ timing
def speech_window(alignment, text):
    """(start, end) in seconds of the spoken words, from the timing of each character: from the first letter or digit
    to the last one. An audio tag at the very start or end ([sighs], [laughs]) makes a sound of its own outside the
    words, so that side is kept whole (None). -> (start or None, end or None), or None without a timing."""
    if not alignment:
        return None
    chars, starts, ends = alignment.get("characters") or [], alignment.get("starts") or [], alignment.get("ends") or []
    n = min(len(chars), len(starts), len(ends))
    if not n:
        return None
    t = (text or "").strip()
    lead_tag, tail_tag = t.startswith("["), t.endswith("]")
    depth, word = 0, []
    for i in range(n):
        c = chars[i]
        if c == "[":
            depth += 1
        elif c == "]":
            depth = max(0, depth - 1)
        elif depth == 0 and c.isalnum():
            word.append(i)
    if not word:
        return None
    a = None if lead_tag else starts[word[0]]
    b = None if tail_tag else ends[word[-1]]
    return a, b
