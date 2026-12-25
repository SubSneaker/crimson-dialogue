r"""The file bridge between the studio and the in-game plugin (contract version 2, see ..\CONTRACT.md).

Files in the bridge folder, all UTF-8 JSON written atomically (<name>.tmp, then rename):
  state.json            plugin -> studio, about once a second while the game runs
  request.json          studio -> plugin, one "do this now" request with a rising seq number
  conversations.json    studio -> plugin, every saved conversation; each step carries the line's
                        subtitle text, because the plugin has no line database of its own
  settings.json         plugin only: what the player changed in the in-game menu (read here, never written)
  memory\<id>.json      plugin only: per playthrough, what already played and the flags (read here only)

A contract 1 plugin (0.3 / 0.4) refuses files and requests whose contract is not 1, so the studio
speaks the version the plugin last reported in state.json.
"""
import json
import os
import re
import threading
import time

CONTRACT = 2
KNOWN_CONTRACTS = (1, 2)
STALE_MS = 5000
MAIN_SPEAKERS = ["Kliff", "Oongka", "Damian"]

# Everything a request can ask for. `supports` in state.json says which ones the plugin can do.
ACTIONS = {
    "say_kind": "Say a random line of a kind",
    "say_line": "Say one specific line",
    "play_conversation": "Play a dialogue",
    "stop": "Stop talking",
    "set_flag": "Switch a flag on or off",
    "set_var": "Give a variable a value, or clear it",       # CONTRACT.md 6k (plugins that list "set_var")
    "reset_played": "Forget that a dialogue played",
    "set_setting": "Change a setting in the game",
    "test_trigger": "Act as if a dialogue's (or rotation's) moment came",
    "play_cutscene": "Play a cutscene as a test",             # CONTRACT.md 6za
    "end_cutscene_test": "End the test of a cutscene",
}
LISTED_AS = {"end_cutscene_test": "play_cutscene"}            # the word in `supports`, where it is not the request's own name
CUTSCENE_RE = re.compile(r"^[a-z0-9_]{1,80}(#\d{1,2})?$")
FLAG_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
PLAYTHROUGH_RE = re.compile(r"^[0-9a-fA-F]{16}$")


def now_ms():
    return int(time.time() * 1000)


_enc_str = json.encoder.encode_basestring                  # the C version when there is one, as json.dumps uses
_float_repr = float.__repr__
_int_repr = int.__repr__


def _json_float(o):
    if o != o:
        return "NaN"
    if o == float("inf"):
        return "Infinity"
    if o == -float("inf"):
        return "-Infinity"
    return _float_repr(o)


_compact = json.JSONEncoder(ensure_ascii=False, check_circular=False, separators=(",", ":")).encode   # the C encoder


def dumps_indent1(obj, kept=None):
    """Exactly json.dumps(obj, ensure_ascii=False, indent=1), quicker (web tool 0.4.0): with an indent json.dumps cannot
    use its C encoder, and writing the game's file and the pack files that way took a good part of every save.
    `kept`: (old, new) {compact text: indented text} of the objects in the lists of the file's top-level object (a
    dialogue, a line, a rotation): one whose compact form (made by the C encoder) is in `old` is written as it was last
    time, without being encoded again; every one written is put in `new`. Strings go through json's own encoder; the tests
    compare the output with json.dumps on many shapes and on real packs."""
    out = []
    put = out.append
    old, new = kept if kept is not None else (None, None)

    def key_of(k):
        if isinstance(k, str):
            return k
        if isinstance(k, float):
            return _json_float(k)
        if k is True:
            return "true"
        if k is False:
            return "false"
        if k is None:
            return "null"
        if isinstance(k, int):
            return _int_repr(k)
        raise TypeError(f"keys must be str, int, float, bool or None, not {k.__class__.__name__}")

    def enc(o, level):
        if isinstance(o, str):
            put(_enc_str(o))
        elif o is None:
            put("null")
        elif o is True:
            put("true")
        elif o is False:
            put("false")
        elif isinstance(o, int):
            put(_int_repr(o))
        elif isinstance(o, float):
            put(_json_float(o))
        elif isinstance(o, (list, tuple)):
            if not o:
                put("[]")
                return
            inner = "\n" + " " * (level + 1)
            put("[")
            first = True
            for v in o:
                put(inner if first else "," + inner)
                first = False
                enc(v, level + 1)
            put("\n" + " " * level + "]")
        elif isinstance(o, dict):
            if not o:
                put("{}")
            elif level == 2 and new is not None:
                c = _compact(o)
                text = old.get(c) or new.get(c)
                if text is None:
                    n = len(out)
                    enc_dict(o, level)
                    text = "".join(out[n:])
                    del out[n:]
                new[c] = text
                put(text)
            else:
                enc_dict(o, level)
        else:
            raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")

    def enc_dict(o, level):
        inner = "\n" + " " * (level + 1)
        put("{")
        first = True
        for k, v in o.items():
            put((inner if first else "," + inner) + _enc_str(key_of(k)) + ": ")
            first = False
            enc(v, level + 1)
        put("\n" + " " * level + "}")

    enc(obj, 0)
    return "".join(out)


_KEPT_TEXT = {}         # file -> what dumps_indent1 kept of its entries the last time it was written


def write_json_atomic(target, obj, retries=20):
    tmp = target + ".tmp"
    if len(_KEPT_TEXT) > 64:
        _KEPT_TEXT.clear()
    new = {}
    data = dumps_indent1(obj, (_KEPT_TEXT.get(target) or {}, new))
    _KEPT_TEXT[target] = new
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for i in range(retries):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:  # the plugin may have the file open for a moment
            if i == retries - 1:
                raise
            time.sleep(0.025)


def read_json(path, retries=3):
    for i in range(retries):
        try:
            with open(path, encoding="utf-8-sig") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except (ValueError, PermissionError):
            if i == retries - 1:
                raise
            time.sleep(0.02)


class Bridge:
    def __init__(self, folder_fn, setting_check=None):
        """folder_fn() returns the current bridge folder (it can change in settings).
        setting_check(name, value) -> (clean value, error or None) for set_setting requests."""
        self.folder_fn = folder_fn
        self.setting_check = setting_check
        self.lock = threading.Lock()
        self.last_sent = {}  # folder -> last seq we wrote

    def folder(self):
        return self.folder_fn()

    def _p(self, name):
        return os.path.join(self.folder(), name)

    # ------------------------------------------------------------ state
    def status(self, now=None):
        now = now_ms() if now is None else now
        folder = self.folder()
        out = dict(folder=folder, connected=False, reason="", state=None, ageMs=None, contract=None,
                   supports=[], speakers=[], lastRequest=None, lastSent=self.last_sent.get(folder))
        if not folder:      # no game folder yet (settings.bridge_dir): nothing to read, never a file where the Studio runs
            out["reason"] = "No game folder yet: set it in Settings."
            return out
        path = os.path.join(folder, "state.json")
        try:
            st = read_json(path)
        except (ValueError, PermissionError) as ex:
            out["reason"] = f"The game's status file could not be read ({ex.__class__.__name__})."
            return out
        if st is None:
            out["reason"] = ("No word from the game. Start the game with the Crimson Dialogue plugin installed."
                             if os.path.isdir(folder) else
                             "No word from the game yet (the bridge folder does not exist yet).")
            return out
        if not isinstance(st, dict):
            out["reason"] = "The game's status file is not in the expected format."
            return out
        out["state"] = st
        upd = st.get("updatedMs")
        if not isinstance(upd, (int, float)):
            try:
                upd = os.path.getmtime(path) * 1000
            except OSError:
                upd = 0
        out["ageMs"] = int(now - upd)
        out["supports"] = [s for s in st.get("supports") or [] if isinstance(s, str)]
        out["speakers"] = [s for s in st.get("speakers") or [] if isinstance(s, dict)]
        out["lastRequest"] = st.get("lastRequest") if isinstance(st.get("lastRequest"), dict) else None
        out["contract"] = st.get("contract")
        if st.get("contract") not in KNOWN_CONTRACTS:
            out["reason"] = (f"The plugin speaks bridge version {st.get('contract')}, "
                             "the studio knows versions 1 and 2. Update the studio.")
            return out
        if out["ageMs"] > STALE_MS:
            out["reason"] = (f"The game stopped answering {out['ageMs'] // 1000} seconds ago "
                             "(closed, paused in a menu, or loading).")
            return out
        out["connected"] = True
        if not st.get("ready", False):
            out["reason"] = st.get("problem") or "The plugin is running but not ready yet."
        elif st.get("problem"):
            out["reason"] = st.get("problem")
        return out

    # ------------------------------------------------------------ requests
    def send(self, action, **fields):
        """Validate and write request.json. Returns (request, None) or (None, error message)."""
        with self.lock:
            st = self.status()
            if not st["connected"]:
                return None, st["reason"] or "The game is not connected."
            if not (st["state"] or {}).get("ready", False):
                return None, st["reason"] or "The plugin is not ready yet."
            if action not in ACTIONS:
                return None, f"Unknown request: {action}"
            if LISTED_AS.get(action, action) not in st["supports"]:
                return None, f"The plugin in the game does not offer this ({ACTIONS[action].lower()})."
            # a contract 1 plugin refuses requests marked 2; the shared requests mean the same in both
            req = {"contract": st.get("contract") if st.get("contract") in KNOWN_CONTRACTS else CONTRACT,
                   "seq": 0, "action": action}
            err = None
            if action in ("say_kind", "say_line"):
                sp = fields.get("speaker") or "controlled"
                ids = {str(s.get("id")) for s in st["speakers"]}
                if sp not in ["controlled"] + MAIN_SPEAKERS and str(sp) not in ids:
                    err = f"Unknown speaker: {sp}"
                req["speaker"] = sp
            if action == "say_kind":
                try:
                    req["kindKey"] = int(fields.get("kindKey"))
                except (TypeError, ValueError):
                    err = "Pick a kind of line."
            elif action == "say_line":
                if not fields.get("lineKey"):
                    err = "Pick a line."
                req["lineKey"] = str(fields.get("lineKey") or "")
                # the plugin has no line database: it needs the voice file prefix and the subtitle
                for k in ("voice", "text"):
                    if fields.get(k):
                        req[k] = str(fields[k])
                try:
                    if fields.get("durationMs"):
                        req["durationMs"] = max(0, int(fields["durationMs"]))
                except (TypeError, ValueError):
                    pass
                if fields.get("soundFormat") in (1, "1"):     # a recorded line of a pack (CONTRACT.md 6b)
                    if "sound_format" not in st["supports"]:
                        err = ("The game is running an older Crimson Dialogue plugin that cannot play recorded lines. "
                               "Update the plugin, press Mount in the mod manager, then restart the game.")
                    req["soundFormat"] = 1
            elif action == "test_trigger" and fields.get("rotationId"):
                # contract 6a: test_trigger also takes rotationId (plugins that list "rotations")
                if "rotations" not in st["supports"]:
                    err = ("The game is running an older Crimson Dialogue plugin that does not know rotations. "
                           "Update the plugin, press Mount in the mod manager, then restart the game.")
                req["rotationId"] = str(fields.get("rotationId") or "")
            elif action in ("play_conversation", "test_trigger"):
                if not fields.get("conversationId"):
                    err = "Pick a dialogue."
                req["conversationId"] = str(fields.get("conversationId") or "")
                if action == "test_trigger" and fields.get("triggerIndex") not in (None, ""):
                    ti = fields.get("triggerIndex")
                    try:
                        if isinstance(ti, bool):
                            raise ValueError
                        ti = int(ti)
                        if ti < 0 or ti >= 8:
                            raise ValueError
                    except (TypeError, ValueError):
                        err = "Start number must be a whole number from 0 to 7."
                    else:
                        if ti > 0:
                            if "multi_trigger" not in st["supports"]:
                                err = ("The game is running an older Crimson Dialogue plugin that does not know several starts "
                                       "on one dialogue. Update the plugin, press Mount in the mod manager, then restart the game.")
                            req["triggerIndex"] = ti
            elif action == "reset_played":
                cid = str(fields.get("conversationId") or "")
                if not cid:
                    err = "Say which dialogue to forget (or * for all)."
                req["conversationId"] = cid
            elif action == "play_cutscene":
                req.update(cutscene=str(fields.get("cutscene") or "").lower(), part=str(fields.get("part") or ""),
                           where="here" if fields.get("where") == "here" else "own")
                if not CUTSCENE_RE.match(req["cutscene"]):
                    err = "Pick a cutscene."
                elif len(req["part"].encode("utf-8")) > 60 or not req["part"].isprintable():
                    err = "That part of the cutscene cannot be asked for."
            elif action == "set_flag":
                flag = str(fields.get("flag") or "")
                if not FLAG_RE.match(flag):
                    err = "A flag name uses letters, digits, _ - or . (up to 40, no spaces)."
                req["flag"] = flag
                req["on"] = bool(fields.get("on"))
            elif action == "set_var":
                name, value = str(fields.get("name") or ""), fields.get("value")
                if not FLAG_RE.match(name):
                    err = "A variable name uses letters, digits, _ - or . (up to 40, no spaces)."
                if value is not None:
                    if value is True or (isinstance(value, (int, float)) and not isinstance(value, bool)
                                         and value == value and abs(value) <= 1e12):
                        pass
                    elif isinstance(value, str) and value.strip() and len(value) <= 200:
                        pass
                    else:
                        err = "Give a number, a word (up to 200 characters) or yes; or nothing to clear it."
                req["name"] = name
                req["value"] = value
            elif action == "set_setting":
                name, value = fields.get("name"), fields.get("value")
                if self.setting_check is None:
                    err = "The studio cannot check settings."
                else:
                    value, err = self.setting_check(name, value)
                req["name"] = str(name or "")
                req["value"] = value
            if err:
                return None, err
            folder = self.folder()
            prev = [self.last_sent.get(folder, 0)]
            lr = st.get("lastRequest") or {}
            if isinstance(lr.get("seq"), int):
                prev.append(lr["seq"])
            try:
                old = read_json(os.path.join(folder, "request.json"))
                if isinstance(old, dict) and isinstance(old.get("seq"), int):
                    prev.append(old["seq"])
            except (ValueError, PermissionError):
                pass
            req["seq"] = max(prev) + 1
            os.makedirs(folder, exist_ok=True)
            write_json_atomic(os.path.join(folder, "request.json"), req)
            self.last_sent[folder] = req["seq"]
            return req, None

    # ------------------------------------------------------------ conversations
    def plugin_contract(self):
        """The contract the plugin last reported (even if the game is closed now); None if never seen."""
        try:
            st = read_json(os.path.join(self.folder(), "state.json"))
        except (ValueError, PermissionError, OSError):
            return None
        c = st.get("contract") if isinstance(st, dict) else None
        return c if c in KNOWN_CONTRACTS else None

    def plugin_supports(self):
        """The supports words of the plugin last seen (even if the game is closed now); [] if never seen."""
        try:
            st = read_json(os.path.join(self.folder(), "state.json"))
        except (ValueError, PermissionError, OSError):
            return []
        sup = st.get("supports") if isinstance(st, dict) else None
        return [s for s in sup if isinstance(s, str)] if isinstance(sup, list) else []

    def written_contract(self):
        """The contract of the conversations.json now in the bridge folder (None if there is none)."""
        try:
            d = read_json(os.path.join(self.folder(), "conversations.json"))
        except (ValueError, PermissionError, OSError):
            return None
        return d.get("contract") if isinstance(d, dict) else None

    def write_conversations(self, convs, defaults=None, contract=CONTRACT, areas=None, rotations=None):
        """conversations.json for the plugin. `areas` and `rotations` (CONTRACT.md 6a, already in the plugin's
        shape) are written as top-level lists only for contract 2 and only when given; without them the file
        is exactly what studio 0.2.0 wrote."""
        folder = self.folder()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "conversations.json")
        data = {"contract": contract}
        if contract >= 2:
            data["defaults"] = defaults or {}
            if areas is not None:
                data["areas"] = areas
            if rotations is not None:
                data["rotations"] = rotations
        data["conversations"] = convs
        write_json_atomic(path, data)
        return path

    # ------------------------------------------------------------ plugin-owned files (read only)
    def plugin_settings(self):
        """settings.json written by the plugin: what the player changed in the in-game menu."""
        try:
            d = read_json(os.path.join(self.folder(), "settings.json"))
        except (ValueError, PermissionError, OSError):
            return None
        return d if isinstance(d, dict) else None

    def memory_files(self):
        """Every playthrough the plugin remembers: [{id, updatedMs, played, flags}], newest first."""
        d = os.path.join(self.folder(), "memory")
        out = []
        try:
            names = os.listdir(d)
        except OSError:
            return out
        for n in names:
            pid = n[:-5] if n.lower().endswith(".json") else ""
            if not PLAYTHROUGH_RE.match(pid):
                continue
            m = self.memory(pid)
            if m:
                out.append(dict(id=pid, updatedMs=m["updatedMs"], played=len(m["played"]), flags=len(m["flags"]),
                                vars=len(m.get("vars") or [])))
        out.sort(key=lambda x: -(x["updatedMs"] or 0))
        return out

    def memory(self, playthrough, current_clock=None):
        """One playthrough's memory file, tidied for showing. Entries written at a later point of the
        story than `current_clock` (an older save is loaded) are marked `later`: the plugin ignores
        them for now but keeps them."""
        if not PLAYTHROUGH_RE.match(str(playthrough or "")):
            return None
        path = os.path.join(self.folder(), "memory", f"{playthrough}.json")
        try:
            d = read_json(path)
        except (ValueError, PermissionError, OSError) as ex:
            return dict(id=playthrough, error=f"The memory file could not be read ({ex.__class__.__name__}).",
                        updatedMs=None, clock=None, played=[], flags=[], vars=[])
        if not isinstance(d, dict):
            return None

        def later(e):
            return isinstance(current_clock, (int, float)) and isinstance(e.get("clock"), (int, float)) \
                and e["clock"] > current_clock

        played = []
        for cid, e in (d.get("played") or {}).items():
            if isinstance(e, dict):
                played.append(dict(id=cid, count=e.get("count") if isinstance(e.get("count"), int) else 0,
                                   lastMs=e.get("lastMs"), clock=e.get("clock"), later=later(e)))
        flags = []
        for name, e in (d.get("flags") or {}).items():
            if isinstance(e, dict):
                flags.append(dict(name=name, on=bool(e.get("on")), ms=e.get("ms"), clock=e.get("clock"),
                                  later=later(e)))
            elif isinstance(e, bool):
                flags.append(dict(name=name, on=e, ms=None, clock=None, later=False))
        # variables (CONTRACT.md 6k): per name its changes, oldest first, each {value (null = cleared), clock, ms}; the
        # value in effect is the newest one written at or before the current clock (an older save sees an older value)
        vars_ = []
        for name, hist in (d.get("vars") or {}).items():
            if isinstance(hist, dict):
                hist = [hist]
            if not isinstance(hist, list):
                continue
            hist = [e for e in hist if isinstance(e, dict) and "value" in e]
            now = [e for e in hist if not later(e)]
            cur = now[-1] if now else None
            vars_.append(dict(name=name, value=cur.get("value") if cur else None, ms=(cur or {}).get("ms"),
                              clock=(cur or {}).get("clock"), later=bool(hist) and not now, changes=len(hist)))
        played.sort(key=lambda x: -(x["lastMs"] or 0))
        flags.sort(key=lambda x: x["name"].lower())
        vars_.sort(key=lambda x: x["name"].lower())
        return dict(id=playthrough, error="", updatedMs=d.get("updatedMs"), clock=d.get("clock"),
                    played=played, flags=flags, vars=vars_)
