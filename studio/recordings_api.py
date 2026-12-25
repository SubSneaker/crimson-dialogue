"""What the Recordings page calls. Same style as studio.App._route: JSON in, JSON out, errors raised as
`error_cls(status, message)` (pass studio.ApiError when wiring in).

JSON calls (route):
  GET    /api/recordings                       list + languages, speakers, options, key status, decoder
  PUT    /api/recordings/<id>                  {name?, speaker?, captionLanguage?, captions?}
  DELETE /api/recordings/<id>
  GET    /api/recordings/<id>/step?lang=eng    the conversation step for it
  POST   /api/recordings/<id>/translate        {languages?: [...]} -> the recording
  POST   /api/recordings/translate-all         {languages?: [...]} -> {items, problems}
  GET    /api/recordings/options               PUT the same with changes
  GET    /api/recordings/key?service=deepl     {saved, last4}
  POST   /api/recordings/key                   {service, key} -> {saved, last4}
  DELETE /api/recordings/key?service=deepl
  GET    /api/recordings/install-plan
  POST   /api/recordings/install
  POST   /api/recordings/write                 {speaker, caption, lang?, pack?, name?}: a line only written so far,
                                               without a voice yet (it gets one from a sound file or voice_api.py)

Raw calls (serve_raw; the body is not JSON, so they must be routed before the JSON parsing):
  POST   /api/recordings/upload?name=<file name>&speaker=Kliff&lang=eng&caption=...&pack=<pack id>   body = the file
                                               (pack: which pack of yours it goes into; default "My lines")
  GET    /api/recordings/<id>/sound            the converted sound as WAV for the browser
  POST   /api/recordings/<id>/sound?name=<file name>   body = a sound file: the line's new sound (converted like an
                                               upload; its id, captions and where it is used stay)
"""
import json
import os
import re
import threading
from urllib.parse import parse_qs, urlparse  # noqa: F401  (handy for callers)

import recordings as rec_mod
import recordings_install as inst
import translate as tr
from convs import ReadOnlyError
from keystore import KeyStore, KeyStoreError

SPEAKER_NAMES = rec_mod.SPEAKER_NAMES
OPTION_DEFAULTS = dict(tr.DEFAULT_CONFIG, modsDir=inst.DEFAULT_MODS_DIR, voiceFolders=list(inst.VOICE_FOLDERS),
                       translateInto=[k for k in tr.LANGUAGES])


class RecApiError(Exception):
    def __init__(self, status, message, errors=None):
        super().__init__(message)
        self.status, self.message, self.errors = status, message, errors


class RecordingsApi:
    def __init__(self, data_dir, decoder_tool=None, keys_folder=None, transport=None,
                 is_game_running=None, error_cls=RecApiError, store=None, library=None):
        self.data_dir = data_dir
        dec = rec_mod.Decoder(decoder_tool, data_dir=data_dir)
        self.store = store or rec_mod.Store(data_dir, decoder=dec, library=library)
        self.keys = KeyStore(keys_folder)
        self.transport = transport or tr.urllib_transport
        self.is_game_running = is_game_running or inst.game_running
        self.error_cls = error_cls
        # since packs: <data>\\recording-options.json (before: <data>\\recordings\\options.json, still read)
        self.options_path = os.path.join(data_dir, "recording-options.json")
        self.legacy_options_path = os.path.join(data_dir, "recordings", "options.json")
        self._olock = threading.Lock()
        inst.remember_in(os.path.join(data_dir, "install-check.json"))
        self.on_sound_change = None     # studio.App: a line's sound changed (the game file is written again)

    def err(self, status, message):
        return self.error_cls(status, message)

    # ------------------------------------------------ options (no secrets in here)
    def options(self):
        o = dict(OPTION_DEFAULTS)
        for path in (self.options_path, self.legacy_options_path):
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                o.update({k: v for k, v in d.items() if k in OPTION_DEFAULTS})
                break
            except (OSError, ValueError, AttributeError):
                continue
        if not str(o.get("modsDir") or "").strip():
            # not set yet: the mod manager's own mods folder when it can be found (saved once something is saved here)
            o["modsDir"] = inst.find_mods_dir()
        return o

    def set_options(self, changes):
        with self._olock:
            o = self.options()
            for k, v in (changes or {}).items():
                if k not in OPTION_DEFAULTS:
                    continue
                if k == "voiceFolders":
                    v = [x for x in (v or []) if x in inst.VOICE_FOLDERS]
                    if not v:
                        raise self.err(400, "Pick at least one voice language.")
                elif k == "translateInto":
                    v = [x for x in (v or []) if x in tr.LANGUAGES]
                elif k == "modsDir":
                    v = str(v or "").strip()
                    if not v:
                        raise self.err(400, "The mod manager's mods folder cannot be empty.")
                else:
                    v = str(v or "").strip()
                o[k] = v
            try:
                cfg = tr.clean_config(o)
            except tr.TranslateError as e:
                raise self.err(400, str(e))
            o.update(cfg)
            os.makedirs(os.path.dirname(self.options_path), exist_ok=True)
            rec_mod._write_json_atomic(self.options_path, o)
            return o

    def translator(self):
        return tr.Translator(self.options(), self.keys.get, self.transport)

    # ------------------------------------------------ JSON calls
    def item(self, r, facts=None):
        """A line as the page sees it, with its pack's name and whether it may be changed. `facts`:
        library.facts(), when many lines are shown at once."""
        facts = self.store.library.facts() if facts is None else facts
        out = rec_mod.public(r)
        f = facts.get(r.get("pack")) or {}
        out["packName"] = f.get("name", "")
        out["readOnly"] = bool(f.get("readOnly", False))
        out["packOn"] = bool(f.get("on", True))
        return out

    def info(self):
        o = self.options()
        lib = self.store.library
        facts = lib.facts()
        return {
            "items": [self.item(r, facts) for r in self.store.all()],
            "packs": lib.summaries(),
            "defaultPack": "my_lines",
            "languages": tr.LANGUAGES,
            "speakers": [{"id": s, "name": SPEAKER_NAMES[s]} for s in rec_mod.SPEAKERS],
            "options": o,
            "services": tr.SERVICES,
            "claudeModels": [{"id": m, "name": tr.CLAUDE_MODEL_NAMES[m]} for m in tr.CLAUDE_MODELS],
            "voiceFolders": inst.VOICE_FOLDERS,
            "key": self.keys.status(o["service"]),
            "converterReady": self.store.decoder.available(),
            "maxSeconds": rec_mod.MAX_SECONDS,
        }

    def handles(self, path):
        return path == "/api/recordings" or path.startswith("/api/recordings/")

    def route(self, method, path, query, body):
        q = {k: (v[-1] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        body = body or {}
        try:
            return self._route(method, path, q, body)
        except rec_mod.NotFound as e:
            raise self.err(404, str(e))
        except ReadOnlyError as e:
            raise self.err(403, str(e))
        except (rec_mod.RecordingError, tr.TranslateError, KeyStoreError, inst.InstallError) as e:
            raise self.err(400, str(e))

    def _route(self, method, path, q, body):
        if method == "GET" and path == "/api/recordings":
            return self.info()
        if path == "/api/recordings/options":
            if method == "GET":
                return self.options()
            if method == "PUT":
                o = self.set_options(body)
                return dict(o, key=self.keys.status(o["service"]))
        if path == "/api/recordings/key":
            service = body.get("service") or q.get("service") or self.options()["service"]
            if service not in tr.SERVICES:
                raise self.err(400, "Unknown translation service.")
            if method == "GET":
                return self.keys.status(service)
            if method == "POST":
                return self.keys.save(service, body.get("key", ""))
            if method == "DELETE":
                return self.keys.delete(service)
        if path == "/api/recordings/install-plan" and method == "GET":
            o = self.options()
            p = inst.plan(self.store.voiced(), o["modsDir"], o["voiceFolders"])
            try:
                p["gameRunning"] = bool(self.is_game_running())
            except inst.InstallError:
                p["gameRunning"] = None
            return p
        if path == "/api/recordings/install" and method == "POST":
            o = self.options()
            return inst.install(self.store.voiced(), o["modsDir"], o["voiceFolders"], self.is_game_running)
        if path == "/api/recordings/write" and method == "POST":
            return self.item(self.store.add_text(body.get("speaker") or "Kliff", body.get("caption") or "",
                                                 body.get("lang") or "eng", body.get("name") or None,
                                                 body.get("pack") or None))
        if path == "/api/recordings/translate-all" and method == "POST":
            items, problems = [], []
            t = self.translator()
            langs = body.get("languages") or self.options()["translateInto"]
            for r in self.store.all():
                if not self.store.writable(r):
                    continue      # the CDBanter pack's lines come with their captions
                try:
                    items.append(self.item(self._translate_one(t, r, langs)))
                except tr.TranslateError as e:
                    problems.append({"id": r["id"], "name": r["name"], "message": str(e)})
                    if "key" in str(e).lower() or "credit" in str(e).lower() or "reach" in str(e).lower():
                        break   # the same problem would repeat for every recording
            return {"items": items, "problems": problems}
        m = re.fullmatch(r"/api/recordings/(rec_[0-9a-f]{8,16})(/step|/translate)?", path)
        if m:
            rid, sub = m.group(1), m.group(2)
            if sub is None and method == "PUT":
                return self.item(self.store.update(rid, body))
            if sub is None and method == "DELETE":
                self.store.delete(rid)
                return {"deleted": rid}
            if sub is None and method == "GET":
                return self.item(self.store.get(rid))
            if sub == "/step" and method == "GET":
                return rec_mod.step_for(self.store.get(rid), q.get("lang") or "eng")
            if sub == "/translate" and method == "POST":
                r = self.store.get(rid)
                if not self.store.writable(r):
                    raise ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
                return self.item(self._translate_one(self.translator(), r, body.get("languages")
                                                     or self.options()["translateInto"]))
        raise self.err(404, f"Unknown address: {method} {path}")

    def _translate_one(self, t, r, langs):
        targets = self.store.needs_translation(r, langs)
        if not targets:
            return r
        src = r["captionLanguage"]
        text = (r.get("captions") or {}).get(src, "")
        context = "Spoken aloud by " + ("a character in the game." if rec_mod.speaker_key(r) == rec_mod.HEARD
                                        else f"{rec_mod.who_name(rec_mod.speaker_key(r))}, a character in the game.")
        out = t.translate(text, src, targets, context)
        return self.store.set_translations(r["id"], out)

    # ------------------------------------------------ raw calls
    RAW_RE = re.compile(r"/api/recordings/(upload|rec_[0-9a-f]{8,16}/sound)")

    def is_raw(self, path):
        return bool(self.RAW_RE.fullmatch(path))

    def upload(self, data, query):
        q = {k: (v[-1] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        try:
            r = self.store.add(data, q.get("name") or "recording", speaker=q.get("speaker") or "Kliff",
                               caption=q.get("caption") or "", caption_language=q.get("lang") or "eng",
                               pack=q.get("pack") or None)
        except ReadOnlyError as e:
            raise self.err(403, str(e))
        except rec_mod.RecordingError as e:
            raise self.err(400, str(e))
        return self.item(r)

    def sound_path(self, rid):
        try:
            rec = self.store.get(rid)
            p = self.store.path("preview", rec)
        except rec_mod.NotFound as e:
            raise self.err(404, str(e))
        if not rec_mod.has_sound(rec):
            raise self.err(404, "This custom line has no voice yet. Make its voice, or give it a sound file.")
        if not os.path.isfile(p):
            raise self.err(404, "The sound of this custom line is missing. Delete it and add it again.")
        return p

    def serve_raw(self, handler, method, path, query):
        """For studio's request handler: `handler` has headers, rfile, _send(status, body, ctype) and
        _error(status, message). Returns what those return."""
        try:
            if path == "/api/recordings/upload" and method == "POST":
                n = int(handler.headers.get("Content-Length") or 0)
                if n <= 0:
                    raise self.err(400, "The file is empty.")
                if n > rec_mod.MAX_UPLOAD_BYTES:
                    raise self.err(400, "The file is too large. A spoken line of up to a minute is far smaller.")
                data = handler.rfile.read(n)
                return handler._send(200, self.upload(data, query))
            m = re.fullmatch(r"/api/recordings/(rec_[0-9a-f]{8,16})/sound", path)
            if m and method == "GET":
                with open(self.sound_path(m.group(1)), "rb") as f:
                    return handler._send(200, f.read(), "audio/wav")
            if m and method == "POST":
                n = int(handler.headers.get("Content-Length") or 0)
                if n <= 0:
                    raise self.err(400, "The file is empty.")
                if n > rec_mod.MAX_UPLOAD_BYTES:
                    raise self.err(400, "The file is too large. A spoken line of up to a minute is far smaller.")
                data = handler.rfile.read(n)
                q = {k: (v[-1] if isinstance(v, list) else v) for k, v in (query or {}).items()}
                try:
                    rec = self.store.set_sound(m.group(1), data, q.get("name") or "sound")
                except rec_mod.NotFound as e:
                    raise self.err(404, str(e))
                except ReadOnlyError as e:
                    raise self.err(403, str(e))
                except rec_mod.RecordingError as e:
                    raise self.err(400, str(e))
                if self.on_sound_change:
                    self.on_sound_change(rec)
                return handler._send(200, self.item(rec))
            raise self.err(404, "Not found.")
        except self.error_cls as e:
            return handler._error(e.status, e.message)
