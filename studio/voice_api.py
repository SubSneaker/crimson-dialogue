"""Voices made with ElevenLabs, inside the studio (the "Voices" part of the Packs tab, the voice panel of a custom line,
and "Make the missing voices" of a dialogue or a pack). Same style as recordings_api: JSON in, JSON out, errors
raised as `error_cls(status, message, {"kind", "permission"})`.

JSON calls (route), all under /api/voice:
  GET    /api/voice                           connected or not, the key's last 4 characters, the character voices,
                                              what each permission is for, the audio tags
  GET    /api/voice/account                   name, plan, credits used and left, reset date, permissions found
  POST   /api/voice/check                     the account again, and each permission asked again (nothing is spent)
  POST   /api/voice/key     {key}             save the key (keystore.py, protected by Windows) and check it
  DELETE /api/voice/key                       disconnect: the key is forgotten
  GET    /api/voice/models                    the models that speak
  GET    /api/voice/voices?search=&next=      the voices in the account
  GET    /api/voice/library?search=&gender=&age=&language=&useCase=&sort=&page=     the Voice Library
  POST   /api/voice/library/add  {ownerId, voiceId, name}
  PUT    /api/voice/characters   {Kliff|Damian|Oongka|"heard:<name>": {voiceId, voiceName, modelId, settings}}
                                          (a new "heard:<name>" adds that person; null takes them off the list)
  POST   /api/voice/estimate     {items: [{text, modelId}]}
  POST   /api/voice/generate     {text, voiceId, voiceName, modelId, settings, speaker?, line?, use?, fresh?,
                                  conversation?, previousRequestIds?, previousText?, nextText?, contextName?, forUse?}
                                  previousText / nextText (strings, at most 500 characters each, audio tags left out):
                                  the words said just before and after, when no `line` is given (a line finds its own in
                                  its dialogue); sent like a line's own, only to a model that follows on from the lines
                                  around it; contextName: the dialogue they come from, for the take's note. forUse: the
                                  place an expansion line is used that the take is made for (expansion.py, CONTRACT.md
                                  6p), kept with the take so the review page finds it again
  GET    /api/voice/takes[?line=rec_...]
  GET    /api/voice/tags                  the owner's own audio tags, ranked (audiotags.learn), and the starters
  DELETE /api/voice/takes/<id>
  POST   /api/voice/takes/<id>/use       {line}
  POST   /api/voice/takes/<id>/new-line  {pack, speaker, lang?, caption?, name?}
  POST   /api/voice/missing      {conversation} or {pack}
  GET    /api/voice/history?after=        what was made on elevenlabs.io (not yet brought in is marked)
  POST   /api/voice/history/import  {ids}
  GET    /api/voice/samples/voices?lang=                 every voice of the game, to make a sample of (voicesample.py)
  GET    /api/voice/samples/lines?voice=&style=&lang=    its lines, the best for a sample first; style talk | fight | any
  POST   /api/voice/samples                {voice, lines: [ids], lang?}   join them into one file of at most 5 MB
  GET    /api/voice/samples/<id>
  POST   /api/voice/samples/<id>/create    {name, rights: true}   make an ElevenLabs voice from the file (sends it there)
Raw calls (serve_raw): GET /api/voice/takes/<id>/audio[?download=1], GET /api/voice/samples/<id>/audio[?download=1]

What is kept, in the studio's data folder (never the key):
  <data>/voice-settings.json           the character voices, the sound quality that works with the plan
  <data>/voice-takes/takes.json        every take made (or brought in): text, voice, model, settings, timing
  <data>/voice-takes/<take id>.wav|mp3 its sound, so nothing has to be paid for twice
  <data>/voice-samples/<id>.mp3|wav    the newest sample files made of a character's own lines
A take that becomes a line's sound goes through recordings.Store.set_sound / add: the same conversion as an upload.
"""
import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets
import threading
import time

import audiotags
import elevenlabs as el
import recordings as rec_mod
import voicesample
from convs import ReadOnlyError

MAIN = ("Kliff", "Damian", "Oongka")      # always on the list of character voices; the owner adds anyone else by name
MAX_PEOPLE = 200
TAKE_ID_RE = re.compile(r"^tk_[0-9a-f]{12}$")
TAG_RE = audiotags.TAG_RE
MAX_TEXT = 40000
MODELS_TTL = 900
ACCOUNT_TTL = 60
# Audio tags (Eleven v4 and Eleven v3) offered to start with, from ElevenLabs' prompting guide and help pages; the
# owner's own tags come first (learned_tags).
TAGS = audiotags.STARTERS
DEFAULT_CHARACTER = {"voiceId": "", "voiceName": "", "modelId": el.DEFAULT_MODEL, "settings": dict(el.DEFAULT_SETTINGS)}


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


strip_tags = audiotags.strip_tags         # the words of a text without its audio tags: what the caption shows


def _iso_ms(v):
    try:
        return int(datetime.datetime.fromisoformat(str(v)).timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def _https(u):
    u = str(u or "")
    return u if u.startswith("https://") and len(u) < 2000 and not any(c in u for c in "\"'<> ") else ""


class VoiceApi:
    def __init__(self, data_dir, keys, store, error_cls, hooks=None, base_url=el.API_URL, transport=None):
        """keys: keystore.KeyStore (the same file as the translation keys). store: recordings.Store. hooks: an object
        with conversation(id), conversations(), step_text(step) and line_changed() (studio.App), or None."""
        self.data_dir = data_dir
        self.keys = keys
        self.store = store
        self.error_cls = error_cls
        self.hooks = hooks
        self.base_url = base_url
        self.transport = transport or el.http_transport
        self.settings_path = os.path.join(data_dir, "voice-settings.json")
        self.takes_dir = os.path.join(data_dir, "voice-takes")
        self.index_path = os.path.join(self.takes_dir, "takes.json")
        self._lock = threading.RLock()
        db, audio = getattr(hooks, "db", None), getattr(hooks, "audio", None)
        self.samples = voicesample.VoiceSamples(data_dir, db, audio) if db is not None and audio is not None else None
        self._models = None             # (key stamp, time, [info])
        self._account = None            # (key stamp, time, dict)

    # ------------------------------------------------------------------ small helpers
    def err(self, status, message, kind="", permission=""):
        return self.error_cls(status, message, {"kind": kind, "permission": permission} if kind else None)

    def from_eleven(self, e):
        status = {"key": 400, "permission": 403, "credits": 402, "busy": 429, "unreachable": 502,
                  "unusual": 403, "plan": 403}.get(e.kind, 400)
        if e.kind == "permission" and e.permission:
            self._note_permission(e.permission, False)
        return self.err(status, e.message, e.kind or "refused", e.permission)

    def key(self):
        return self.keys.get(el.SERVICE)

    def _stamp(self, key):
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16] if key else ""

    def client(self):
        k = self.key()
        if not k:
            raise self.err(400, "Connect your ElevenLabs account first: paste your key under Account.", "key")
        return el.Client(k, self.base_url, self.transport)

    # ------------------------------------------------------------------ settings (no secrets in here)
    def settings(self):
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        chars = d.get("characters") if isinstance(d.get("characters"), dict) else {}
        out = {"characters": {}, "format": d.get("format") if d.get("format") in el.FORMATS else "",
               "refused": [f for f in d.get("refused") or [] if f in el.FORMATS], "plan": str(d.get("plan") or ""),
               "permissions": {k: v for k, v in (d.get("permissions") or {}).items()
                               if k in el.PERMISSIONS and v in ("ok", "missing")}}
        for sp in MAIN + tuple(k for k in chars if self._person_key(k) == k):
            c = chars.get(sp) if isinstance(chars.get(sp), dict) else {}
            out["characters"][sp] = self._clean_character(c)
        return out

    @staticmethod
    def _person_key(who):
        """"heard:<name>" as it is kept, or "" when it names nobody."""
        sp, person = rec_mod.split_speaker(who)
        return f"{rec_mod.HEARD}:{person}" if person else ""

    def _speaker(self, who):
        """Who the page says speaks, as a take keeps it: a main character or "heard[:<name>]"; None = not said."""
        sp, person = rec_mod.split_speaker(who)
        return self._person_key(who) if person else sp

    def _clean_character(self, c):
        vid = str(c.get("voiceId") or "")
        mid = str(c.get("modelId") or el.DEFAULT_MODEL)
        s = dict(el.DEFAULT_SETTINGS)
        for k, v in (c.get("settings") or {}).items():
            if k in s:
                s[k] = bool(v) if k == "use_speaker_boost" else (float(v) if isinstance(v, (int, float)) else s[k])
        return {"voiceId": vid if el.VOICE_ID_RE.match(vid) else "",
                "voiceName": str(c.get("voiceName") or "")[:100] if el.VOICE_ID_RE.match(vid) else "",
                "modelId": mid if el.MODEL_ID_RE.match(mid) else el.DEFAULT_MODEL, "settings": s}

    def _save_settings(self, d):
        os.makedirs(self.data_dir, exist_ok=True)
        rec_mod._write_json_atomic(self.settings_path, d)

    def _update_settings(self, fn):
        with self._lock:
            d = self.settings()
            fn(d)
            self._save_settings(d)
            return d

    def _note_permission(self, perm, ok):
        if perm not in el.PERMISSIONS:
            return
        state = "ok" if ok else "missing"
        if self.settings()["permissions"].get(perm) != state:
            self._update_settings(lambda d: d["permissions"].__setitem__(perm, state))

    # ------------------------------------------------------------------ status, key, account
    def status(self):
        s = self.settings()
        return {"connected": bool(self.key()), "key": self.keys.status(el.SERVICE), "keysPage": el.KEYS_PAGE,
                "characters": s["characters"], "newCharacter": self._clean_character({}),
                "permissions": [dict(v, id=k, state=s["permissions"].get(k, "")) for k, v in el.PERMISSIONS.items()],
                "tags": TAGS, "learned": self.learned_tags(), "defaults": el.DEFAULT_SETTINGS, "speedRange": list(el.SPEED_RANGE),
                "v3Stability": list(el.V3_STABILITY), "plan": s["plan"]}

    def save_key(self, key):
        key = str(key or "").strip()
        self.keys.save(el.SERVICE, key)        # KeyStoreError for an empty or odd-looking key (caller: 400)
        self._models = self._account = None
        self._update_settings(lambda d: (d.__setitem__("permissions", {}), d.__setitem__("refused", []),
                                         d.__setitem__("format", "")))
        try:
            acc = self.check()
        except self.error_cls as e:
            if (e.errors or {}).get("kind") == "key":
                self.keys.delete(el.SERVICE)
                raise self.err(400, "ElevenLabs did not accept this key, so it was not kept. Copy the whole key from "
                                    "the ElevenLabs key page and paste it again.", "key")
            if (e.errors or {}).get("kind") == "unreachable":
                return dict(self.status(), account=None, note="The key is saved. ElevenLabs could not be reached to "
                                                               "check it; it is checked the next time.")
            raise
        return dict(self.status(), account=acc, note="")

    def delete_key(self):
        self.keys.delete(el.SERVICE)
        self._models = self._account = None
        self._update_settings(lambda d: (d.__setitem__("permissions", {}), d.__setitem__("plan", "")))
        return self.status()

    def check(self):
        """On connecting: the account, then each permission the studio uses, by asking for a little of what it allows
        (nothing that costs credits: a voice request without text is refused before anything is made)."""
        c = self.client()
        acc = self.account(force=True)
        probes = {"models_read": lambda: c.get_json("/v1/models"),
                  "voices_read": lambda: c.voices(page_size=1),
                  "speech_history_read": lambda: c.history(page_size=1)}
        for perm, fn in probes.items():
            try:
                fn()
                self._note_permission(perm, True)
            except el.ElevenError as e:
                if e.kind == "permission":
                    self._note_permission(e.permission or perm, False)
                elif e.kind == "key":
                    raise self.from_eleven(e)
        try:
            c.call("POST", f"/v1/text-to-speech/{'0' * 20}/with-timestamps", {"output_format": el.FORMATS[-1]},
                   {"text": "", "model_id": el.DEFAULT_MODEL})
        except el.ElevenError as e:
            if e.kind == "permission":
                self._note_permission(e.permission or "text_to_speech", False)
            elif e.kind not in ("key", "unreachable", "busy"):
                self._note_permission("text_to_speech", True)
        acc["permissions"] = self.status()["permissions"]
        return acc

    def account(self, force=False):
        k = self.key()
        if not k:
            raise self.err(400, "Connect your ElevenLabs account first: paste your key under Account.", "key")
        st = self._stamp(k)
        if not force and self._account and self._account[0] == st and time.time() - self._account[1] < ACCOUNT_TTL:
            return dict(self._account[2])
        c = self.client()
        out = {"name": "", "plan": "", "status": "", "used": None, "limit": None, "left": None, "resetAt": None,
               "voiceSlotsUsed": None, "voiceLimit": None, "hidden": False}
        try:
            u = c.user()
            out["name"] = str(u.get("first_name") or "")[:80]
            sub = c.subscription()
            self._note_permission("user_read", True)
        except el.ElevenError as e:
            if e.kind != "permission":
                raise self.from_eleven(e)
            self._note_permission(e.permission or "user_read", False)
            out["hidden"] = True
            sub = None
        if sub:
            def num(v):
                return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
            out.update(plan=str(sub.get("tier") or ""), status=str(sub.get("status") or ""),
                       used=num(sub.get("character_count")), limit=num(sub.get("character_limit")),
                       resetAt=num(sub.get("next_character_count_reset_unix")),
                       voiceSlotsUsed=num(sub.get("voice_slots_used")), voiceLimit=num(sub.get("voice_limit")))
            if out["used"] is not None and out["limit"] is not None:
                out["left"] = max(0, out["limit"] - out["used"])
            plan = out["plan"].lower()
            if plan != self.settings()["plan"]:
                # another plan may allow other sound qualities: try them again
                self._update_settings(lambda d: (d.__setitem__("plan", plan), d.__setitem__("refused", [])))
        out["permissions"] = self.status()["permissions"]
        self._account = (st, time.time(), dict(out))
        return out

    def credits_left(self):
        """The credits left right now (one call: the subscription), or None when the key may not read it."""
        if self.settings()["permissions"].get("user_read") == "missing":
            return None
        try:
            sub = self.client().subscription()
        except (el.ElevenError, self.error_cls):
            return None
        used, limit = sub.get("character_count"), sub.get("character_limit")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (used, limit)):
            return None
        left = max(0, int(limit) - int(used))
        if self._account:
            self._account[2].update(used=int(used), limit=int(limit), left=left)
        return left

    # ------------------------------------------------------------------ models and voices
    def models(self):
        k = self.key()
        st = self._stamp(k)
        if self._models and self._models[0] == st and time.time() - self._models[1] < MODELS_TTL:
            return self._models[2]
        own = False
        try:
            raw = [m for m in self.client().models() if isinstance(m, dict) and m.get("can_do_text_to_speech", True)]
            self._note_permission("models_read", True)
        except el.ElevenError as e:
            if e.kind not in ("permission", "unreachable"):
                raise self.from_eleven(e)
            if e.kind == "permission":
                self._note_permission(e.permission or "models_read", False)
            raw, own = el.KNOWN_MODELS, True
        items = [el.model_info(m) for m in raw if el.MODEL_ID_RE.match(str(m.get("model_id") or ""))]
        rank = {"v4": 0, "v3": 1, "classic": 2}
        items.sort(key=lambda m: (rank[m["family"]], "turbo" in m["id"] or "flash" in m["id"], m["name"]))
        out = {"items": items, "fromStudio": own}
        if not own:
            self._models = (st, time.time(), out)
        return out

    def model(self, model_id):
        for m in self.models()["items"]:
            if m["id"] == model_id:
                return m
        known = {m["model_id"]: m for m in el.KNOWN_MODELS}
        if model_id in known:
            return el.model_info(known[model_id])
        raise self.err(400, "This model is not offered to your account. Pick another model.", "model")

    @staticmethod
    def _voice(v):
        labels = v.get("labels") if isinstance(v.get("labels"), dict) else {}
        return {"id": str(v.get("voice_id") or ""), "name": str(v.get("name") or "")[:100],
                "category": str(v.get("category") or ""),
                "labels": {str(k)[:30]: str(x)[:40] for k, x in list(labels.items())[:8] if isinstance(x, (str, int))},
                "description": str(v.get("description") or "")[:300], "previewUrl": _https(v.get("preview_url")),
                "owner": bool(v.get("is_owner"))}

    def voices(self, search="", next_token=""):
        try:
            d = self.client().voices(search=search, page_token=next_token, page_size=100)
            self._note_permission("voices_read", True)
        except el.ElevenError as e:
            raise self.from_eleven(e)
        items = [self._voice(v) for v in d.get("voices") or [] if isinstance(v, dict)]
        return {"items": [v for v in items if el.VOICE_ID_RE.match(v["id"])], "more": bool(d.get("has_more")),
                "next": str(d.get("next_page_token") or ""), "total": d.get("total_count")}

    def library(self, q):
        try:
            d = self.client().shared_voices(search=q.get("search") or "", page=int(q.get("page") or 0),
                                            gender=q.get("gender") or "", age=q.get("age") or "",
                                            language=q.get("language") or "", use_case=q.get("useCase") or "",
                                            sort=q.get("sort") or "")
            self._note_permission("voices_read", True)
        except (ValueError, TypeError):
            raise self.err(400, "Unknown page.")
        except el.ElevenError as e:
            raise self.from_eleven(e)
        out = []
        for v in d.get("voices") or []:
            if not isinstance(v, dict) or not el.VOICE_ID_RE.match(str(v.get("voice_id") or "")) \
                    or not el.OWNER_ID_RE.match(str(v.get("public_owner_id") or "")):
                continue
            out.append({"id": v["voice_id"], "ownerId": v["public_owner_id"], "name": str(v.get("name") or "")[:100],
                        "accent": str(v.get("accent") or ""), "gender": str(v.get("gender") or ""),
                        "age": str(v.get("age") or ""), "descriptive": str(v.get("descriptive") or ""),
                        "useCase": str(v.get("use_case") or ""), "category": str(v.get("category") or ""),
                        "language": str(v.get("language") or ""), "description": str(v.get("description") or "")[:300],
                        "previewUrl": _https(v.get("preview_url")), "clonedBy": v.get("cloned_by_count"),
                        "freeUsersAllowed": v.get("free_users_allowed", True) is not False,
                        "added": bool(v.get("is_added_by_user"))})
        return {"items": out, "more": bool(d.get("has_more")), "page": int(q.get("page") or 0)}

    def add_library_voice(self, b):
        name = str(b.get("name") or "").strip()[:100] or "Voice"
        try:
            d = self.client().add_shared_voice(str(b.get("ownerId") or ""), str(b.get("voiceId") or ""), name)
            self._note_permission("voices_write", True)
        except el.ElevenError as e:
            raise self.from_eleven(e)
        vid = str(d.get("voice_id") or b.get("voiceId") or "")
        return {"voiceId": vid if el.VOICE_ID_RE.match(vid) else "", "name": name}

    # ------------------------------------------------------------------ a voice from a character's own lines
    def _samples(self):
        if self.samples is None:
            raise self.err(503, "The list of the game's lines is not made yet.")
        return self.samples

    def create_from_sample(self, sid, b):
        """Sends the file to ElevenLabs. Only after the owner has said they may: ElevenLabs asks everyone who makes a voice
        this way to confirm it, and the studio never answers that for them."""
        rec = self._samples().get(sid)
        if b.get("rights") is not True:
            raise self.err(400, "ElevenLabs only makes a voice from a sound file when you confirm that you have the right and "
                                "consent to copy this voice.", "rights")
        name = str(b.get("name") or "").strip()[:100] or rec["name"]
        try:
            d = self.client().create_voice(name, self.samples.read(rec), self.samples.file_name(rec))
            self._note_permission("voices_write", True)
        except el.ElevenError as e:
            raise self.from_eleven(e)
        return {"voiceId": d["voice_id"], "name": name, "voice": rec["voice"], "needsVerification": bool(d.get("requires_verification"))}

    # ------------------------------------------------------------------ character voices
    def set_characters(self, body):
        def fn(d):
            for sp, c in (body or {}).items():
                if sp not in MAIN:
                    sp = self._person_key(sp)
                    # the same name in other capitals is the same person
                    sp = next((k for k in d["characters"] if k.casefold() == sp.casefold()), sp)
                    if sp and c is None:
                        d["characters"].pop(sp, None)
                    if sp and sp not in d["characters"] and len(d["characters"]) >= MAX_PEOPLE:
                        raise self.err(400, f"The list holds at most {MAX_PEOPLE} characters. Take one off first.")
                if not sp or not isinstance(c, dict):
                    continue
                cur = dict(d["characters"].get(sp) or self._clean_character({}))
                cur.update({k: c[k] for k in ("voiceId", "voiceName", "modelId", "settings") if k in c})
                if cur["voiceId"] and not el.VOICE_ID_RE.match(str(cur["voiceId"])):
                    raise self.err(400, "That voice cannot be used.")
                d["characters"][sp] = self._clean_character(cur)
        return self._update_settings(fn)["characters"]

    # ------------------------------------------------------------------ takes (what was made, kept on this PC)
    def _takes(self):
        try:
            with open(self.index_path, encoding="utf-8") as f:
                d = json.load(f)
            return [t for t in d if isinstance(t, dict) and TAKE_ID_RE.match(str(t.get("id") or ""))] \
                if isinstance(d, list) else []
        except (OSError, ValueError):
            return []

    def _write_takes(self, items):
        os.makedirs(self.takes_dir, exist_ok=True)
        rec_mod._write_json_atomic(self.index_path, items)

    def take_path(self, t):
        return os.path.join(self.takes_dir, t["id"] + "." + ("wav" if t.get("ext") == "wav" else "mp3"))

    def get_take(self, tid):
        if not TAKE_ID_RE.match(str(tid or "")):
            raise self.err(404, "This take no longer exists.")
        for t in self._takes():
            if t["id"] == tid:
                return t
        raise self.err(404, "This take no longer exists.")

    def public_take(self, t):
        out = {k: t.get(k) for k in ("id", "createdAt", "text", "voiceId", "voiceName", "modelId", "modelName",
                                     "settings", "speaker", "line", "durationMs", "speech", "characterCost",
                                     "characters", "source", "format", "withContext", "forUse")}
        out["usedBy"] = list(t.get("usedBy") or [])
        out["audio"] = f"/api/voice/takes/{t['id']}/audio"
        out["download"] = f"/api/voice/takes/{t['id']}/audio?download=1"
        return out

    def takes(self, line=None):
        items = self._takes()
        if line:
            items = [t for t in items if t.get("line") == line or line in (t.get("usedBy") or [])]
        items.sort(key=lambda t: t.get("createdMs") or 0, reverse=True)
        return {"items": [self.public_take(t) for t in items]}

    @staticmethod
    def signature(text, voice_id, model_id, settings):
        raw = json.dumps([text, voice_id, model_id, settings], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def _add_take(self, audio, ext, **fields):
        with self._lock:
            items = self._takes()
            tid = "tk_" + secrets.token_hex(6)
            while any(t["id"] == tid for t in items):
                tid = "tk_" + secrets.token_hex(6)
            t = dict(fields, id=tid, ext=ext, createdAt=_now(), createdMs=int(time.time() * 1000), usedBy=[])
            os.makedirs(self.takes_dir, exist_ok=True)
            p = self.take_path(t)
            with open(p + ".tmp", "wb") as f:
                f.write(audio)
            os.replace(p + ".tmp", p)
            items.append(t)
            self._write_takes(items)
            return t

    def _set_take(self, tid, fn):
        with self._lock:
            items = self._takes()
            for t in items:
                if t["id"] == tid:
                    fn(t)
                    self._write_takes(items)
                    return t
        raise self.err(404, "This take no longer exists.")

    def delete_take(self, tid):
        t = self.get_take(tid)
        with self._lock:
            self._write_takes([x for x in self._takes() if x["id"] != tid])
            try:
                os.remove(self.take_path(t))
            except OSError:
                pass
        return {"deleted": tid}

    @staticmethod
    def _duration_ms(audio, ext, alignment):
        if ext == "wav":
            try:
                x, rate = rec_mod.read_wav(audio)
                return int(round(len(x) * 1000 / rate))
            except ValueError:
                pass
        if alignment and alignment.get("ends"):
            return int(round(max(alignment["ends"]) * 1000)) + 100
        return int(round(len(audio) * 8 / 128000 * 1000))       # an MP3 at 128 kbps (ElevenLabs' default)

    # ------------------------------------------------------------------ the owner's own audio tags
    def learned_tags(self):
        """The audio tags the owner writes, most used first (and per character), from every take made or brought in
        and every custom line of theirs whose voice says more than its caption (a written line's tags)."""
        uses = [{"text": t.get("text"), "speaker": t.get("speaker"), "ms": t.get("createdMs") or 0}
                for t in self._takes()]
        try:
            # the packs are looked at once for all the lines (web tool 0.4.0: once per line, half a second with 350)
            pin = getattr(getattr(self.store, "library", None), "pinned", None)
            with pin() if pin else contextlib.nullcontext():
                for r in self.store.all():
                    if r.get("voiceText") and self.store.writable(r):
                        uses.append({"text": r["voiceText"], "speaker": rec_mod.speaker_key(r), "ms": _iso_ms(r.get("addedAt"))})
        except Exception:      # the lines cannot be read just now: the takes alone still say a lot
            pass
        return audiotags.learn(uses)

    # ------------------------------------------------------------------ generating
    def _line(self, rid):
        try:
            return self.store.get(str(rid or ""))
        except rec_mod.NotFound as e:
            raise self.err(404, str(e))

    @staticmethod
    def line_text(rec):
        """What a custom line says, for its voice: the words kept for its voice with their audio tags (recordings.py
        "voiceText"), else its English caption, else the caption in its own language."""
        caps = rec.get("captions") or {}
        return (rec.get("voiceText") or caps.get("eng") or caps.get(rec.get("captionLanguage")) or "").strip()

    def _step_text(self, st):
        if not isinstance(st, dict):
            return ""
        if st.get("soundFormat"):
            r = self.store.by_line_key(st.get("lineKey"))
            return self.line_text(r) if r else ""
        try:
            return (self.hooks.step_text(st) if self.hooks else "") or ""
        except Exception:
            return ""

    def context_for(self, rec, conversation_id=None):
        """The lines around a custom line in a conversation (the one named, else the first that says it), so its
        voice can follow on from them: (previous text, next text, conversation name)."""
        if not self.hooks:
            return "", "", ""
        convs = []
        if conversation_id:
            c = self.hooks.conversation(conversation_id)
            if c:
                convs = [c]
        if not convs:
            convs = self.hooks.conversations()
        for c in convs:
            steps = rec_mod.lines_of(c.get("steps"))     # every line in play order, also inside branches
            for i, st in enumerate(steps):
                if st.get("soundFormat") and st.get("lineKey") == rec.get("lineKey"):
                    prev = self._step_text(steps[i - 1]) if i > 0 else ""
                    nxt = self._step_text(steps[i + 1]) if i + 1 < len(steps) else ""
                    return strip_tags(prev)[-1000:], strip_tags(nxt)[:1000], c.get("name") or ""
        return "", "", ""

    def generate(self, b):
        text = str(b.get("text") or "").strip()
        if not text:
            raise self.err(400, "Write the text to speak first.", "settings")
        if len(text) > MAX_TEXT:
            raise self.err(400, "The text is too long for one request.", "too_long")
        voice_id, model_id = str(b.get("voiceId") or ""), str(b.get("modelId") or el.DEFAULT_MODEL)
        if not el.VOICE_ID_RE.match(voice_id):
            raise self.err(400, "Pick a voice first.", "voice")
        model = self.model(model_id)
        if len(text) > model["maxChars"]:
            raise self.err(400, f"{model['name']} takes at most {model['maxChars']:,} characters in one request; this "
                                f"text has {len(text):,}. Shorten it, or split it into two lines.", "too_long")
        settings = el.clean_settings(b.get("settings") or {}, model["controls"])
        rec = self._line(b["line"]) if b.get("line") else None
        if b.get("use") and rec is not None and not self.store.writable(rec):
            raise ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
        speaker = self._speaker(b.get("speaker")) or (rec_mod.speaker_key(rec) if rec else None)
        for_use = str(b.get("forUse") or "")[:300]
        given = {}
        for k in ("previousText", "nextText"):    # the words around it, sent by a page that knows them (no line)
            v = b.get(k)
            if v in (None, ""):
                continue
            if not isinstance(v, str):
                raise self.err(400, "The words around the line must be text.", "settings")
            v = strip_tags(v).strip()
            if len(v) > 500:
                raise self.err(400, "The words around the line can be at most 500 characters long.", "too_long")
            given[k] = v
        sig = self.signature(text, voice_id, model_id, settings)
        take, reused = None, False
        if not b.get("fresh"):
            for t in sorted(self._takes(), key=lambda t: t.get("createdMs") or 0, reverse=True):
                if t.get("signature") == sig and os.path.isfile(self.take_path(t)):
                    take, reused = t, True
                    break
            if take is not None and for_use and not take.get("forUse"):
                take = self._set_take(take["id"], lambda x: x.__setitem__("forUse", for_use))
        cost, left = None, None
        if take is None:
            prev_text = next_text = ctx_name = ""
            if model["continuity"] and rec is not None and b.get("context", True):
                prev_text, next_text, ctx_name = self.context_for(rec, b.get("conversation"))
            elif model["continuity"] and rec is None and given and b.get("context", True):
                prev_text, next_text = given.get("previousText", ""), given.get("nextText", "")
                ctx_name = str(b.get("contextName") or "").strip()[:100] or "the dialogue"
            prev_ids = [x for x in b.get("previousRequestIds") or [] if el.REQUEST_ID_RE.match(str(x))][-3:] \
                if model["continuity"] else []
            res = self._speak(voice_id, text, model_id, settings, prev_text, next_text, prev_ids)
            ext = el.file_ext(res["format"])
            win = el.speech_window(res["alignment"], text)
            take = self._add_take(
                res["audio"], ext, text=text, voiceId=voice_id, voiceName=str(b.get("voiceName") or "")[:100],
                modelId=model_id, modelName=model["name"], settings=settings, speaker=speaker,
                line=rec["id"] if rec else None, signature=sig, format=res["format"],
                durationMs=self._duration_ms(res["audio"], ext, res["alignment"]),
                alignment=res["alignment"],
                speech={"startMs": None if not win or win[0] is None else int(win[0] * 1000),
                        "endMs": None if not win or win[1] is None else int(win[1] * 1000)},
                requestId=res["requestId"], characterCost=res["characterCost"], characters=len(text),
                source="studio", withContext=ctx_name if (prev_text or next_text or prev_ids) else "",
                **({"forUse": for_use} if for_use else {}))
            left = self.credits_left()
            cost = res["characterCost"]
        out = {"take": self.public_take(take), "reused": reused, "requestId": take.get("requestId") or "",
               "characterCost": cost, "creditsLeft": left}
        if b.get("use") and rec is not None:
            out["line"] = self.use_take(take["id"], rec["id"])["line"]
        out["tags"] = self.learned_tags()       # a new tag is offered at once, without loading the page again
        return out

    def _speak(self, voice_id, text, model_id, settings, prev_text, next_text, prev_ids):
        c = self.client()
        s = self.settings()
        plan = s["plan"]
        order = [f for f in (el.format_order(plan) if plan else list(el.FORMATS)) if f not in s["refused"]] \
            or [el.FORMATS[-1]]
        if s["format"] in order:      # the one that worked last time first
            order.remove(s["format"])
            order.insert(0, s["format"])
        with_context = bool(prev_text or next_text or prev_ids)
        i = 0
        while i < len(order):
            fmt = order[i]
            try:
                res = c.speech(voice_id, text, model_id, settings, fmt,
                               previous_text=prev_text if with_context else "", next_text=next_text if with_context else "",
                               previous_request_ids=prev_ids if with_context else None)
            except el.ElevenError as e:
                if e.kind == "format" and i + 1 < len(order):
                    self._update_settings(lambda d: d["refused"].append(fmt) if fmt not in d["refused"] else None)
                    i += 1
                    continue
                if with_context and e.status in (400, 422) and e.kind in ("refused", "settings"):
                    with_context = False          # this model does not take the lines around it: once without them
                    continue
                raise self.from_eleven(e)
            self._note_permission("text_to_speech", True)
            if s["format"] != fmt:
                self._update_settings(lambda d: d.__setitem__("format", fmt))
            return res
        raise self.err(400, "ElevenLabs offered none of the sound qualities the studio can use.", "format")

    def estimate(self, b):
        items, total_chars, total = [], 0, 0
        for it in (b.get("items") or [])[:2000]:
            text = str((it or {}).get("text") or "")
            try:
                m = self.model(str((it or {}).get("modelId") or el.DEFAULT_MODEL))
            except self.error_cls:
                m = el.model_info({"model_id": "x", "name": "?"})
            n, credits = el.estimate(text, m)
            items.append({"characters": n, "credits": credits, "maxChars": m["maxChars"], "tooLong": n > m["maxChars"]})
            total_chars += n
            total += credits
        left = None
        if b.get("withCredits"):
            left = self.credits_left()
        return {"items": items, "characters": total_chars, "credits": total, "creditsLeft": left}

    # ------------------------------------------------------------------ a take as a line's sound
    def use_take(self, tid, rid):
        t = self.get_take(tid)
        rec = self._line(rid)
        if not self.store.writable(rec):
            raise ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
        try:
            with open(self.take_path(t), "rb") as f:
                data = f.read()
        except OSError:
            raise self.err(404, "The sound of this take is missing. Make the take again.")
        sp = t.get("speech") or {}
        trim = None
        if sp.get("startMs") is not None or sp.get("endMs") is not None:
            trim = (None if sp.get("startMs") is None else sp["startMs"] / 1000,
                    None if sp.get("endMs") is None else sp["endMs"] / 1000)
        try:
            new = self.store.set_sound(rec["id"], data, "voice." + ("wav" if t.get("ext") == "wav" else "mp3"),
                                       trim=trim, extra={"voiceTake": t["id"]})
            new = self.store.set_voice_text(new["id"], t.get("text"))    # its voice panel opens with these words
        except rec_mod.RecordingError as e:
            raise self.err(400, str(e))
        self._set_take(t["id"], lambda x: x["usedBy"].append(rec["id"]) if rec["id"] not in x["usedBy"] else None)
        if self.hooks:
            self.hooks.line_changed(new)
        return {"line": rec_mod.public(new), "take": self.public_take(self.get_take(t["id"]))}

    def new_line_from_take(self, tid, b):
        t = self.get_take(tid)
        speaker = self._speaker(b.get("speaker")) or t.get("speaker") or "Kliff"
        caption = strip_tags(str(b.get("caption") or t.get("text") or ""))[:1000]   # a caption never has audio tags
        try:
            with open(self.take_path(t), "rb") as f:
                data = f.read()
        except OSError:
            raise self.err(404, "The sound of this take is missing. Make the take again.")
        sp = t.get("speech") or {}
        trim = None
        if sp.get("startMs") is not None or sp.get("endMs") is not None:
            trim = (None if sp.get("startMs") is None else sp["startMs"] / 1000,
                    None if sp.get("endMs") is None else sp["endMs"] / 1000)
        name = str(b.get("name") or "").strip() or (caption if len(caption) <= 60 else caption[:59].rstrip() + "…")
        try:
            rec = self.store.add(data, "voice." + ("wav" if t.get("ext") == "wav" else "mp3"), speaker=speaker,
                                 caption=caption, caption_language=b.get("lang") or "eng", name=name or "New line",
                                 pack=b.get("pack") or None, trim=trim, extra={"voiceTake": t["id"]})
            rec = self.store.set_voice_text(rec["id"], t.get("text"))    # the words with their tags, for its voice
        except rec_mod.RecordingError as e:
            raise self.err(400, str(e))
        self._set_take(t["id"], lambda x: x["usedBy"].append(rec["id"]))
        if self.hooks:
            self.hooks.line_changed(rec)
        return {"line": rec_mod.public(rec), "take": self.public_take(self.get_take(t["id"]))}

    # ------------------------------------------------------------------ the missing voices of a dialogue or a pack
    def missing(self, b):
        chars = self.settings()["characters"]
        items, steps_of = [], None
        if b.get("conversation"):
            c = self.hooks.conversation(str(b["conversation"])) if self.hooks else None
            if not c:
                raise self.err(404, "No such dialogue.")
            steps_of, title = rec_mod.lines_of(c.get("steps")), c.get("name") or ""
            seen = set()
            for i, st in enumerate(steps_of):
                if not st.get("soundFormat"):
                    continue
                r = self.store.by_line_key(st.get("lineKey"))
                if not r or rec_mod.has_sound(r) or r["id"] in seen:
                    continue
                seen.add(r["id"])
                items.append((r, i))
        elif b.get("pack"):
            pid = str(b["pack"])
            title = pid
            for r in self.store.all():
                if r.get("pack") == pid and not rec_mod.has_sound(r):
                    items.append((r, None))
        else:
            raise self.err(400, "Name the dialogue or the pack.")
        out, problems, total_chars, total = [], [], 0, 0
        need_voice = set()
        for r, i in items:
            who = rec_mod.speaker_key(r)
            ch = chars.get(who) or DEFAULT_CHARACTER
            text = self.line_text(r)
            try:
                m = self.model(ch["modelId"])
            except self.error_cls:
                m = el.model_info({"model_id": ch["modelId"], "name": ch["modelId"]})
            n, credits = el.estimate(text, m)
            prev = nxt = ""
            same_as_prev = False
            if steps_of is not None and i is not None:
                prev = strip_tags(self._step_text(steps_of[i - 1])) if i > 0 else ""
                nxt = strip_tags(self._step_text(steps_of[i + 1])) if i + 1 < len(steps_of) else ""
                if i > 0 and steps_of[i - 1].get("soundFormat"):
                    pr = self.store.by_line_key(steps_of[i - 1].get("lineKey"))
                    same_as_prev = bool(pr and not rec_mod.has_sound(pr) and rec_mod.speaker_key(pr) == who)
            writable = self.store.writable(r)
            item = {"line": r["id"], "name": r.get("name") or "", "speaker": who, "text": text,
                    "characters": n, "credits": credits, "voiceId": ch["voiceId"], "voiceName": ch["voiceName"],
                    "modelId": m["id"], "modelName": m["name"], "settings": el.clean_settings(ch["settings"], m["controls"]),
                    "writable": writable, "previousText": prev[-300:], "nextText": nxt[:300],
                    "followsPrevious": same_as_prev and m["continuity"], "tooLong": n > m["maxChars"]}
            if not text:
                problems.append(f"“{item['name']}” has no caption to speak. Write its caption first.")
            if not ch["voiceId"]:
                need_voice.add(who)
            if not writable:
                problems.append(f"“{item['name']}” belongs to the Original Pack, which only its maker changes.")
            if item["tooLong"]:
                problems.append(f"“{item['name']}” is longer than {m['name']} takes in one request.")
            out.append(item)
            total_chars += n
            total += credits
        problems = [f"Pick a voice for {rec_mod.who_name(sp)} under Character voices first."
                    for sp in sorted(need_voice, key=lambda k: (MAIN.index(k) if k in MAIN else len(MAIN), k))] + problems
        return {"title": title, "items": out, "characters": total_chars, "credits": total, "problems": problems,
                "creditsLeft": self.credits_left() if out and self.key() else None}

    # ------------------------------------------------------------------ history on elevenlabs.io
    def history(self, after=""):
        try:
            d = self.client().history(page_size=50, after=after)
            self._note_permission("speech_history_read", True)
        except el.ElevenError as e:
            raise self.from_eleven(e)
        have = {t.get("historyItemId") for t in self._takes() if t.get("historyItemId")}
        out = []
        for h in d.get("history") or []:
            if not isinstance(h, dict) or not el.HISTORY_ID_RE.match(str(h.get("history_item_id") or "")):
                continue
            if h.get("state") not in (None, "created"):
                continue
            out.append({"id": h["history_item_id"], "text": str(h.get("text") or "")[:2000],
                        "voiceName": str(h.get("voice_name") or "")[:100], "voiceId": str(h.get("voice_id") or ""),
                        "modelId": str(h.get("model_id") or ""), "dateUnix": h.get("date_unix"),
                        "imported": h["history_item_id"] in have})
        return {"items": out, "more": bool(d.get("has_more")), "last": str(d.get("last_history_item_id") or "")}

    def import_history(self, ids):
        c = self.client()
        have = {t.get("historyItemId") for t in self._takes() if t.get("historyItemId")}
        done, problems = [], []
        for hid in [str(x) for x in (ids or [])][:100]:
            if not el.HISTORY_ID_RE.match(hid) or hid in have:
                continue
            try:
                h = c.get_json(f"/v1/history/{hid}")
                audio, ctype = c.history_audio(hid)
            except el.ElevenError as e:
                if e.kind in ("permission", "key", "unreachable"):
                    raise self.from_eleven(e)
                problems.append(e.message)
                continue
            ext = "wav" if "wav" in ctype else "mp3"
            text = str(h.get("text") or "")[:MAX_TEXT]
            vid = str(h.get("voice_id") or "")
            t = self._add_take(audio, ext, text=text, voiceId=vid if el.VOICE_ID_RE.match(vid) else "",
                               voiceName=str(h.get("voice_name") or "")[:100], modelId=str(h.get("model_id") or ""),
                               modelName=str(h.get("model_id") or ""), settings=h.get("settings") if isinstance(
                                   h.get("settings"), dict) else {}, speaker=None, line=None, signature="",
                               format="mp3" if ext == "mp3" else "wav", alignment=None,
                               durationMs=self._duration_ms(audio, ext, None), speech={"startMs": None, "endMs": None},
                               requestId=str(h.get("request_id") or "")[:128], characterCost=None,
                               characters=len(text), source="elevenlabs", historyItemId=hid, withContext="")
            done.append(self.public_take(t))
            have.add(hid)
        return {"items": done, "problems": problems}

    # ------------------------------------------------------------------ routing
    def handles(self, path):
        return path == "/api/voice" or path.startswith("/api/voice/")

    RAW_RE = re.compile(r"/api/voice/takes/(tk_[0-9a-f]{12})/audio")
    SAMPLE_RE = re.compile(r"/api/voice/samples/(vs_[0-9a-f]{12})/audio")

    def is_raw(self, path):
        return bool(self.RAW_RE.fullmatch(path) or self.SAMPLE_RE.fullmatch(path))

    def route(self, method, path, query, body):
        q = {k: (v[-1] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        b = body if isinstance(body, dict) else {}
        from keystore import KeyStoreError
        try:
            return self._route(method, path, q, b)
        except KeyStoreError as e:
            raise self.err(400, str(e), "key")
        except el.ElevenError as e:
            raise self.from_eleven(e)
        except rec_mod.NotFound as e:
            raise self.err(404, str(e))
        except (rec_mod.RecordingError, voicesample.SampleError) as e:
            raise self.err(400, str(e))

    def _route(self, method, path, q, b):
        if path == "/api/voice" and method == "GET":
            return self.status()
        if path == "/api/voice/account" and method == "GET":
            return self.account(force=q.get("fresh") == "1")
        if path == "/api/voice/check" and method == "POST":
            return self.check()
        if path == "/api/voice/key":
            if method == "POST":
                return self.save_key(b.get("key"))
            if method == "DELETE":
                return self.delete_key()
        if path == "/api/voice/models" and method == "GET":
            return self.models()
        if path == "/api/voice/voices" and method == "GET":
            return self.voices(q.get("search") or "", q.get("next") or "")
        if path == "/api/voice/library" and method == "GET":
            return self.library(q)
        if path == "/api/voice/library/add" and method == "POST":
            return self.add_library_voice(b)
        if path == "/api/voice/characters" and method == "PUT":
            return {"characters": self.set_characters(b)}
        if path == "/api/voice/estimate" and method == "POST":
            return self.estimate(b)
        if path == "/api/voice/generate" and method == "POST":
            return self.generate(b)
        if path == "/api/voice/missing" and method == "POST":
            return self.missing(b)
        if path == "/api/voice/takes" and method == "GET":
            return self.takes(q.get("line") or None)
        if path == "/api/voice/tags" and method == "GET":
            return self.learned_tags()
        if path == "/api/voice/history" and method == "GET":
            return self.history(q.get("after") or "")
        if path == "/api/voice/history/import" and method == "POST":
            return self.import_history(b.get("ids") or [])
        if path == "/api/voice/samples/voices" and method == "GET":
            return self._samples().voices(q.get("lang") or "en")
        if path == "/api/voice/samples/lines" and method == "GET":
            return self._samples().lines(q.get("voice") or "", q.get("style") or "talk", q.get("lang") or "en")
        if path == "/api/voice/samples" and method == "POST":
            return self._samples().make(b.get("voice"), b.get("lines"), str(b.get("lang") or "en"))
        m = re.fullmatch(r"/api/voice/samples/(vs_[0-9a-f]{12})(/create)?", path)
        if m:
            if m.group(2) is None and method == "GET":
                return self._samples().public(self._samples().get(m.group(1)))
            if m.group(2) and method == "POST":
                return self.create_from_sample(m.group(1), b)
        m = re.fullmatch(r"/api/voice/takes/(tk_[0-9a-f]{12})(/use|/new-line)?", path)
        if m:
            tid, sub = m.group(1), m.group(2)
            if sub is None and method == "DELETE":
                return self.delete_take(tid)
            if sub is None and method == "GET":
                return self.public_take(self.get_take(tid))
            if sub == "/use" and method == "POST":
                return self.use_take(tid, b.get("line"))
            if sub == "/new-line" and method == "POST":
                return self.new_line_from_take(tid, b)
        raise self.err(404, f"Unknown address: {method} {path}")

    def serve_raw(self, handler, method, path, query):
        try:
            m = self.SAMPLE_RE.fullmatch(path)
            if m and method in ("GET", "HEAD"):
                try:
                    rec = self._samples().get(m.group(1))
                    data = self.samples.read(rec)
                except voicesample.SampleError as e:
                    raise self.err(404, str(e))
                extra = {"Content-Disposition": f'attachment; filename="{self.samples.file_name(rec)}"'} \
                    if (query or {}).get("download") else {}
                return handler._send(200, data, "audio/wav" if rec.get("ext") == "wav" else "audio/mpeg", extra)
            m = self.RAW_RE.fullmatch(path)
            if not m or method != "GET":
                raise self.err(404, "Not found.")
            t = self.get_take(m.group(1))
            try:
                with open(self.take_path(t), "rb") as f:
                    data = f.read()
            except OSError:
                raise self.err(404, "The sound of this take is missing.")
            wav = t.get("ext") == "wav"
            extra = {}
            if (query or {}).get("download"):
                words = re.sub(r"[^A-Za-z0-9]+", "-", strip_tags(t.get("text") or ""))[:40].strip("-").lower() or "take"
                extra["Content-Disposition"] = f'attachment; filename="{words}-{t["id"][3:9]}.{"wav" if wav else "mp3"}"'
            return handler._send(200, data, "audio/wav" if wav else "audio/mpeg", extra)
        except self.error_cls as e:
            return handler._error(e.status, e.message)
