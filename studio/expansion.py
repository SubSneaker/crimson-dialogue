"""Game lines that only the paid expansion "Charting the Unknown" has (CONTRACT.md 6p: studio only, the plugin is
unchanged). Players who do not own the expansion do not hear such a line in a dialogue or a rotation (Steam downloads
the expansion's files only for its owners).

The one definition is the line index's own column (linesdb.LinesDB.needs_expansion: lines.dlc = 1). Here:

  uses_of()                 every place a dialogue's line (at any depth, also inside a branch) or a rotation's single
                            line plays such a line, each with a stable id: "<pack>:<kind>:<item id>:<path>"
  ExpansionApi              the review page's calls: what still uses expansion lines, and swapping one for a new custom
                            line made from an ElevenLabs take (voice_api.py), with every swap kept so it can be undone

JSON calls (route), all under /api/expansion:
  GET    /api/expansion[?summary=1]       {uses, swaps, count, byPack} (summary: {count, swaps, byPack} only)
  POST   /api/expansion/swap              {use, take, text?, voice?, lineKey?}  a new custom line from the take, in the
                                          use's pack, takes the game line's place in that exact step or member
  POST   /api/expansion/swaps/<id>/take   {take}   that take becomes the new line's sound (voice_api use_take)
  POST   /api/expansion/swaps/<id>/undo   the game line goes back into its step or member; the new line is deleted when
                                          nothing else uses it
  DELETE /api/expansion/swaps/<id>        forget a swap whose place or line is gone (nothing else changes)

What is kept, in the studio's data folder: <data>/expansion-swaps.json, a list of
  {id, createdAt, pack, kind, itemId, itemName, path, speaker, old: {voice, lineKey, text, durationMs}, newLine (the custom
   line's id), text (the words with their audio tags), takes: [take ids]}
"""
import datetime
import json
import os
import re
import secrets
import threading

import recordings as rec_mod
from convs import ReadOnlyError, is_branch, walk_steps

BADGE = "Expansion"
EXPLAIN = "Only in the Charting the Unknown expansion: players who don't own it won't hear this line."
SWAPS_FILE = "expansion-swaps.json"
SPEAKERS = ("Kliff", "Oongka", "Damian")
SPEAKER_SHOWN = {"Kliff": "Kliff", "Oongka": "Oongka", "Damian": "Damiane", "controlled": "Whoever you control",
                 "heard": "Someone in the game"}
SWAP_ID_RE = re.compile(r"^sw_[0-9a-f]{10}$")
TAKE_ID_RE = re.compile(r"^tk_[0-9a-f]{12}$")
CONV_PATH_RE = re.compile(r"^steps\[\d{1,4}\](?:\.(?:branches\[\d{1,3}\]|else)\.steps\[\d{1,4}\]){0,8}$")
ROT_PATH_RE = re.compile(r"^members\[\d{1,4}\]$")
KINDS = ("conversation", "rotation")


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- where the expansion's lines are used
def use_id(pack, kind, item_id, path):
    """The stable id of one use: the pack, the kind of item, the item's id and the step's path in it."""
    return f"{pack}:{kind}:{item_id}:{path}"


def parse_use_id(value):
    """"<pack>:<kind>:<item id>:<path>" -> (pack, kind, item id, path); ValueError in words when it is not one."""
    parts = str(value or "").split(":", 3)
    if len(parts) != 4 or parts[1] not in KINDS or not parts[2]:
        raise ValueError("That is not a place where a line is used.")
    pack, kind, item, path = parts
    if not (CONV_PATH_RE if kind == "conversation" else ROT_PATH_RE).match(path):
        raise ValueError("That is not a place where a line is used.")
    return pack, kind, item, path


def _tokens(path):
    return [(m.group(1), int(m.group(2)) if m.group(2) is not None else None)
            for m in re.finditer(r"([A-Za-z]+)(?:\[(\d+)\])?", path)]


def at_path(obj, path):
    """The list or step a path ("steps[2].branches[0].steps[1]", "members[3]") names in a dialogue or rotation, or None."""
    for name, i in _tokens(path):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(name)
        if i is not None:
            obj = obj[i] if isinstance(obj, list) and 0 <= i < len(obj) else None
    return obj


def parent_of(obj, path):
    """(the list that holds the step at `path`, its index there) or (None, -1)."""
    head, _, last = path.rpartition(".")
    m = re.fullmatch(r"([A-Za-z]+)\[(\d+)\]", last)
    if not m:
        return None, -1
    holder = at_path(obj, head) if head else obj
    lst = holder.get(m.group(1)) if isinstance(holder, dict) else None
    i = int(m.group(2))
    return (lst, i) if isinstance(lst, list) and i < len(lst) else (None, -1)


def is_game_line(step):
    """A dialogue's step that plays one of the game's own lines (not a custom line of a pack, not a branch block)."""
    return isinstance(step, dict) and not is_branch(step) and not step.get("soundFormat") and bool(step.get("lineKey"))


def is_game_member(m):
    return isinstance(m, dict) and m.get("type") == "line" and not m.get("custom") and bool(m.get("lineKey"))


def uses_of(conversations, rotations, needs, packs=None):
    """Every place a dialogue or a rotation plays a line that needs the expansion, in the order of the items and their
    steps: [{id, pack, kind, itemId, itemName, path, speaker, voice, lineKey, durationMs}]. `needs(voice, key, speaker)`
    says whether a line needs it (linesdb.LinesDB.needs_expansion); `packs`: only the items of these packs. The same
    line twice in one dialogue is two uses (each its own step)."""
    out = []
    for c in conversations or []:
        if not isinstance(c, dict) or (packs is not None and c.get("pack") not in packs):
            continue
        for path, s in walk_steps(c.get("steps")):
            if is_game_line(s) and needs(s.get("voice"), s.get("lineKey"), s.get("speaker")):
                out.append({"id": use_id(c.get("pack") or "", "conversation", c.get("id"), path),
                            "pack": c.get("pack") or "", "kind": "conversation", "itemId": c.get("id"),
                            "itemName": c.get("name") or "", "path": path, "speaker": s.get("speaker") or "",
                            "voice": s.get("voice") or "", "lineKey": s["lineKey"],
                            "durationMs": int(s.get("durationMs") or 0)})
    for r in rotations or []:
        if not isinstance(r, dict) or (packs is not None and r.get("pack") not in packs):
            continue
        for i, m in enumerate(r.get("members") or []):
            if is_game_member(m) and needs(m.get("voice"), m.get("lineKey"), m.get("speaker")):
                path = f"members[{i}]"
                out.append({"id": use_id(r.get("pack") or "", "rotation", r.get("id"), path),
                            "pack": r.get("pack") or "", "kind": "rotation", "itemId": r.get("id"),
                            "itemName": r.get("name") or "", "path": path, "speaker": m.get("speaker") or "",
                            "voice": m.get("voice") or "", "lineKey": m["lineKey"], "durationMs": 0})
    return out


def uses_in_packs(pack_datas, needs):
    """uses_of() over pack.json contents (each a dict with "id", "conversations", "rotations"), e.g. the Original Pack a
    release is made of (release_check.py)."""
    convs, rots = [], []
    for p in pack_datas:
        pid = str(p.get("id") or "")
        convs += [dict(c, pack=pid) for c in p.get("conversations") or [] if isinstance(c, dict)]
        rots += [dict(r, pack=pid) for r in p.get("rotations") or [] if isinstance(r, dict)]
    return uses_of(convs, rots, needs)


def count_by_pack(uses):
    out = {}
    for u in uses:
        out[u["pack"]] = out.get(u["pack"], 0) + 1
    return out


def position_words(kind, path):
    """Where a use is, as the editors number things: "line 3", "line 2 of way 1 in branch 4", "row 5" of a rotation."""
    t = _tokens(path)
    if kind == "rotation":
        return f"row {t[0][1] + 1}"
    words = f"line {t[-1][1] + 1}"
    i = len(t) - 2
    while i >= 1:                        # outward: (the way, the branch block holding it)
        way, block = t[i], t[i - 1]
        words += (" of “otherwise”" if way[0] == "else" else f" of way {way[1] + 1}") + f" in branch {block[1] + 1}"
        i -= 2
    return words


# ---------------------------------------------------------------- the review page's calls
class ExpansionApi:
    """`app`: studio.App (store, db, library, recordings, voice, settings, spec, publish, error class ApiError)."""

    def __init__(self, app, error_cls):
        self.app = app
        self.err = error_cls
        self.path = os.path.join(app.data_dir, SWAPS_FILE)
        self._lock = threading.RLock()

    # -------------------------------------------------- the one helper (CONTRACT.md 6p)
    def needs(self, voice, key, speaker=None):
        """Whether a game line needs the expansion (the line index's dlc column); False without a line index."""
        from linesdb import NoDatabase
        try:
            return self.app.db.needs_expansion(voice, key, speaker)
        except NoDatabase:
            return False

    def uses(self, convs=None, rots=None, packs=None):
        if convs is None or rots is None:
            convs, _areas, rots = self.app.store.everything()
        return uses_of(convs, rots, self.needs, packs)

    # -------------------------------------------------- swaps file
    def _swaps(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return [x for x in d if isinstance(x, dict) and SWAP_ID_RE.match(str(x.get("id") or ""))] \
                if isinstance(d, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, items):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        rec_mod._write_json_atomic(self.path, items)

    def _swap(self, sid):
        if not SWAP_ID_RE.match(str(sid or "")):
            raise self.err(404, "This swap no longer exists.")
        for x in self._swaps():
            if x["id"] == sid:
                return x
        raise self.err(404, "This swap no longer exists.")

    def _set_swap(self, sid, fn):
        with self._lock:
            items = self._swaps()
            for x in items:
                if x["id"] == sid:
                    fn(x)
                    self._write(items)
                    return x
        raise self.err(404, "This swap no longer exists.")

    # -------------------------------------------------- reading what a page shows
    def _line(self, voice, key, speaker=None, cache=None):
        """The line index's entry for a game line ({id, text, bridge, durMs, ...}) or None."""
        from linesdb import NoDatabase
        ck = (voice, key, speaker)
        if cache is not None and ck in cache:
            return cache[ck]
        try:
            d = self.app.db.find(voice, key) if voice else None
            if d is None and speaker in SPEAKERS:
                d = self.app.db.find_for_speaker(speaker, key)
        except NoDatabase:
            d = None
        if cache is not None:
            cache[ck] = d
        return d

    def _step_words(self, st, recs, cache):
        """{speaker, text} of a dialogue's line, for the lines around a use (a game line's English subtitle, a custom
        line's caption)."""
        if st.get("soundFormat"):
            r = recs.get(st.get("lineKey"))
            text = rec_mod.strip_tags(rec_mod.caption_for(r, "eng")) if r else ""
            return {"speaker": st.get("speaker") or "", "text": text, "custom": True}
        d = self._line(st.get("voice"), st.get("lineKey"), st.get("speaker"), cache)
        return {"speaker": st.get("speaker") or "", "text": (d or {}).get("text") or "", "custom": False}

    def _around(self, conv, path, recs, cache, n=2):
        """Up to `n` lines before and after the step at `path` in the same list of lines (inside a branch, that way's
        own lines); branch blocks in between are passed over."""
        lst, i = parent_of(conv, path)
        if lst is None:
            return [], []
        before = [s for s in lst[:i] if isinstance(s, dict) and not is_branch(s)][-n:]
        after = [s for s in lst[i + 1:] if isinstance(s, dict) and not is_branch(s)][:n]
        return [self._step_words(s, recs, cache) for s in before], [self._step_words(s, recs, cache) for s in after]

    def _start(self, kind, item, plays_through, rot_names):
        """The item's start in a few words: the label of its kind of start ("Entering a place"), or the rotation(s) it
        takes turns in."""
        labels = {t["kind"]: t["label"] for t in self.app.spec["triggers"]}
        trig = (item.get("trigger") or {}).get("kind") or ""
        if kind == "conversation" and plays_through and trig in ("manual", "rotation", ""):
            names = [rot_names.get(r, r) for r in plays_through]
            return "Takes turns in the rotation " + ", ".join(f"“{n}”" for n in names)
        lbl = labels.get(trig, trig)
        lbl = re.sub(r"\s*\(.*\)$", "", lbl)
        extra = len(item.get("extraTriggers") or [])
        return lbl + (f" (or {extra} more start{'s' if extra > 1 else ''})" if extra else "")

    def _speaker_for(self, use_speaker, d):
        """Who says the new custom line: the step's own speaker, else (a step said by whoever you control) the
        character whose voice the game line is in. None when that is none of the three."""
        if use_speaker in SPEAKERS:
            return use_speaker
        b = (d or {}).get("bridge") or ""
        return b if b in SPEAKERS else None

    def listing(self, summary=False):
        app = self.app
        with app.library.pinned():
            convs, _areas, rots = app.store.everything()
            facts = app.library.facts()
            every = uses_of(convs, rots, self.needs)
            mine = {pid for pid, f in facts.items() if not f.get("readOnly")}
            uses = [u for u in every if u["pack"] in mine]
            swaps = self._swaps()
            out = {"count": len(uses), "swaps": len(swaps), "byPack": count_by_pack(every)}
            if summary:
                return out
            cache = {}
            recs = {r["lineKey"]: r for r in app._all_lines()}
            by_c = {c["id"]: c for c in convs}
            by_r = {r["id"]: r for r in rots}
            usage = app.store.usage()
            rot_names = {r["id"]: r.get("name") or r["id"] for r in rots}
            takes = app.voice._takes()
            for_use = {}
            for t in takes:
                if t.get("forUse"):
                    for_use.setdefault(t["forUse"], []).append(t)
            for u in uses:
                d = self._line(u["voice"], u["lineKey"], u["speaker"], cache)
                item = by_c.get(u["itemId"]) if u["kind"] == "conversation" else by_r.get(u["itemId"])
                u["packName"] = (facts.get(u["pack"]) or {}).get("name") or u["pack"]
                u["text"] = (d or {}).get("text") or ""
                u["lineId"] = (d or {}).get("id")
                u["lineLangs"] = list((d or {}).get("langs") or [])
                u["durationMs"] = u["durationMs"] or int((d or {}).get("durMs") or 0)
                u["position"] = position_words(u["kind"], u["path"])
                if u["kind"] == "conversation":
                    u["before"], u["after"] = self._around(item, u["path"], recs, cache)
                else:
                    u["before"], u["after"] = [], []
                u["start"] = self._start(u["kind"], item or {}, usage["playsThrough"].get(u["itemId"], [])
                                         if u["kind"] == "conversation" else [], rot_names)
                sp = self._speaker_for(u["speaker"], d)
                u["voiceSpeaker"] = sp or ""
                u["canSwap"] = bool(sp)
                u["why"] = "" if sp else ("Only lines said by Kliff, Oongka or Damiane can get a new voice here: "
                                          "their voices are the ones set under Character voices.")
                mine_takes = sorted(for_use.get(u["id"], []), key=lambda t: t.get("createdMs") or 0, reverse=True)
                u["takes"] = [app.voice.public_take(t) for t in mine_takes]
            out["uses"] = uses
            out["swaps"] = [self._swap_view(s, by_c, by_r, recs, takes, facts, cache) for s in swaps]
            out["explain"] = EXPLAIN
            return out

    def _swap_view(self, s, by_c, by_r, recs, takes, facts, cache):
        """A swap as the page shows it: the record, plus where it is now, both lines and every take made for it."""
        app = self.app
        out = json.loads(json.dumps(s))
        item = by_c.get(s.get("itemId")) if s.get("kind") == "conversation" else by_r.get(s.get("itemId"))
        rec = next((r for r in recs.values() if r.get("id") == s.get("newLine")), None)
        old = out.get("old") or {}
        d = self._line(old.get("voice"), old.get("lineKey"), s.get("speaker"), cache)
        old["lineId"] = (d or {}).get("id")
        old["langs"] = list((d or {}).get("langs") or [])
        old["text"] = old.get("text") or (d or {}).get("text") or ""
        out["old"] = old
        out["packName"] = (facts.get(s.get("pack")) or {}).get("name") or s.get("pack")
        out["position"] = position_words(s.get("kind"), s.get("path") or "")
        out["itemExists"] = item is not None
        if item is not None:
            out["itemName"] = item.get("name") or out.get("itemName")
        out["line"] = None
        if rec is not None:
            pub = rec_mod.public(dict(rec))
            pub["packName"] = (facts.get(rec.get("pack")) or {}).get("name") or ""
            pub["readOnly"] = bool((facts.get(rec.get("pack")) or {}).get("readOnly"))
            out["line"] = pub
        # where the new line is now: its place, else (moved within the item) the one step that plays it
        out["state"] = "ok"
        if item is None:
            out["state"] = "itemGone"
        elif rec is None:
            out["state"] = "lineGone"
        elif self._new_line_path(s, item, rec) is None:
            out["state"] = "moved"
        if s.get("kind") == "conversation" and item is not None and out["state"] == "ok":
            path = self._new_line_path(s, item, rec)
            out["before"], out["after"] = self._around(item, path, recs, cache)
            out["path"] = path
        else:
            out["before"], out["after"] = [], []
        ids = list(dict.fromkeys(s.get("takes") or []))
        mine = [t for t in takes if t["id"] in ids or (s.get("newLine") and (t.get("line") == s["newLine"]
                                                                              or s["newLine"] in (t.get("usedBy") or [])))]
        mine.sort(key=lambda t: t.get("createdMs") or 0, reverse=True)
        out["takeItems"] = [app.voice.public_take(t) for t in mine]
        out["inUse"] = (rec or {}).get("voiceTake") or ""
        return out

    @staticmethod
    def _new_line_path(s, item, rec):
        """Where the swap's new line is in its dialogue or rotation: its own place, else the only place that plays it
        (the step was moved); None when it is at none or at several."""
        key = rec.get("lineKey")
        if s.get("kind") == "rotation":
            here = at_path(item, s.get("path") or "")
            if isinstance(here, dict) and here.get("custom") and here.get("lineKey") == key:
                return s["path"]
            hits = [f"members[{i}]" for i, m in enumerate(item.get("members") or [])
                    if isinstance(m, dict) and m.get("custom") and m.get("lineKey") == key]
            return hits[0] if len(hits) == 1 else None
        here = at_path(item, s.get("path") or "")
        if isinstance(here, dict) and here.get("soundFormat") and here.get("lineKey") == key:
            return s["path"]
        hits = [p for p, st in walk_steps(item.get("steps"))
                if isinstance(st, dict) and st.get("soundFormat") and st.get("lineKey") == key]
        return hits[0] if len(hits) == 1 else None

    def _view(self, sid):
        app = self.app
        with app.library.pinned():
            convs, _areas, rots = app.store.everything()
            s = self._swap(sid)
            recs = {r["lineKey"]: r for r in app._all_lines()}
            return self._swap_view(s, {c["id"]: c for c in convs}, {r["id"]: r for r in rots}, recs,
                                   app.voice._takes(), app.library.facts(), {})

    # -------------------------------------------------- changing things
    def _item(self, kind, item_id):
        app = self.app
        if kind == "conversation":
            return app.store.get(item_id)
        return next((r for r in app.store.rotations() if r.get("id") == item_id), None)

    def _writable(self, pack):
        if not self.app.library.writable(pack or ""):
            import packs as packs_mod
            raise ReadOnlyError(packs_mod.READ_ONLY_MSG)

    def swap(self, b):
        """POST /api/expansion/swap {use, take, text?, voice?, lineKey?}: see the module's docstring."""
        app = self.app
        try:
            pack, kind, item_id, path = parse_use_id(b.get("use"))
        except ValueError as ex:
            raise self.err(400, str(ex))
        tid = str(b.get("take") or "")
        if not TAKE_ID_RE.match(tid):
            raise self.err(400, "Pick the take to use first.")
        with self._lock:
            item = self._item(kind, item_id)
            what = "dialogue" if kind == "conversation" else "rotation"
            if item is None:
                raise self.err(404, f"This {what} no longer exists. Look again: the list was made before it changed.")
            if (item.get("pack") or "") != pack:
                raise self.err(409, f"“{item.get('name')}” was moved to another pack since the list was made. Look "
                                    "again, then swap the line there.")
            self._writable(pack)
            here = at_path(item, path)
            ok = is_game_line(here) if kind == "conversation" else is_game_member(here)
            # the line the page saw there (when it says): a step moved or changed in between is not swapped
            if ok and b.get("lineKey") and here.get("lineKey") != str(b["lineKey"]):
                ok = False
            if ok and b.get("voice") and (here.get("voice") or "") != str(b["voice"]):
                ok = False
            if not ok or not self.needs(here.get("voice"), here.get("lineKey"), here.get("speaker")):
                raise self.err(409, f"“{item.get('name')}” changed since the list was made: this place no longer plays "
                                    "that expansion line, so nothing was changed. Look again.")
            d = self._line(here.get("voice"), here.get("lineKey"), here.get("speaker"))
            speaker = self._speaker_for(here.get("speaker"), d)
            if not speaker:
                raise self.err(400, "Only lines said by Kliff, Oongka or Damiane can get a new voice here.")
            take = app.voice.get_take(tid)
            from linesdb import NoDatabase
            try:
                full = app.db.line(d["id"]) if d else None
            except NoDatabase:
                full = None
            texts = dict((full or {}).get("texts") or {})
            eng = (d or {}).get("text") or ""
            # the new custom line, from the take (the voice panel's own "make it a custom line"), in the use's pack
            made = app.voice.new_line_from_take(tid, {"pack": pack, "speaker": speaker, "lang": "eng",
                                                      "caption": eng or rec_mod.strip_tags(take.get("text") or ""),
                                                      "name": eng or None})["line"]
            rid = made["id"]
            try:
                langs = rec_mod.known_languages()
                others = {k: v for k, v in texts.items() if k != "eng" and k in langs and str(v or "").strip()}
                if others:      # the game's own subtitles in every language it has: none of them a machine translation
                    app.recordings.store.update(rid, {"captions": others})
                rec = app.recordings.store.get(rid)
                # read again (making the line took a moment): the place must still hold the same game line
                fresh = self._item(kind, item_id)
                st = at_path(fresh, path) if fresh is not None else None
                if not isinstance(st, dict) or st.get("soundFormat") or st.get("custom") \
                        or (st.get("lineKey"), st.get("voice")) != (here.get("lineKey"), here.get("voice")):
                    raise self.err(409, f"“{item.get('name')}” changed while the new line was being made, so nothing "
                                        "was changed. Look again.")
                if kind == "conversation":
                    new = {k: v for k, v in st.items() if k not in ("speaker", "voice", "lineKey", "durationMs", "text")}
                    new.update(speaker=rec["speaker"], voice=rec["voice"], lineKey=rec["lineKey"],
                               durationMs=int(rec.get("durationMs") or 0), soundFormat=rec_mod.SOUND_FORMAT)
                    lst, i = parent_of(fresh, path)
                    lst[i] = new
                    app.store.update(item_id, fresh)
                else:
                    members = [dict(m) for m in fresh.get("members") or []]
                    i = int(re.search(r"\d+", path).group(0))
                    keep = {k: v for k, v in members[i].items() if k not in ("type", "speaker", "voice", "lineKey", "custom")}
                    members[i] = dict({"type": "line", "lineKey": rec["lineKey"], "custom": True}, **keep)
                    app.store.set_members(item_id, members=members)
            except Exception:
                try:          # nothing half done: the new line goes again
                    app.recordings.store.delete(rid)
                except Exception:  # noqa: BLE001
                    pass
                raise
            others_takes = [t["id"] for t in app.voice._takes() if t.get("forUse") == b.get("use") and t["id"] != tid]
            record = {"id": "sw_" + secrets.token_hex(5), "createdAt": _now(), "pack": pack, "kind": kind,
                      "itemId": item_id, "itemName": item.get("name") or "", "path": path,
                      "speaker": here.get("speaker") or speaker,
                      "old": {"voice": here.get("voice") or (d or {}).get("voice") or "", "lineKey": here["lineKey"],
                              "text": eng, "durationMs": int(here.get("durationMs") or (d or {}).get("durMs") or 0)},
                      "newLine": rid, "text": str(b.get("text") or take.get("text") or "").strip()[:1000],
                      "takes": [tid] + others_takes}
            items = self._swaps()
            while any(x["id"] == record["id"] for x in items):
                record["id"] = "sw_" + secrets.token_hex(5)
            items.append(record)
            self._write(items)
        return {"swap": self._view(record["id"]), "line": rec_mod.public(app.recordings.store.get(rid)),
                "publish": app.publish()}

    def use_take(self, sid, b):
        """POST /api/expansion/swaps/<id>/take {take}: that take becomes the new line's sound."""
        app = self.app
        s = self._swap(sid)
        tid = str(b.get("take") or "")
        if not TAKE_ID_RE.match(tid):
            raise self.err(400, "Pick the take to use first.")
        self._writable(s.get("pack"))
        try:
            app.recordings.store.get(s.get("newLine"))
        except rec_mod.NotFound:
            raise self.err(409, "The new line of this swap was deleted, so it cannot get another take. Forget this swap, "
                                "or undo it if its place still plays the line.")
        t = app.voice.get_take(tid)
        app.voice.use_take(tid, s["newLine"])            # checks that the line may be changed; writes the game file
        self._set_swap(sid, lambda x: (x.__setitem__("takes", list(dict.fromkeys((x.get("takes") or []) + [tid]))),
                                       x.__setitem__("text", str(t.get("text") or x.get("text") or "")[:1000])))
        return {"swap": self._view(sid), "line": rec_mod.public(app.recordings.store.get(s["newLine"]))}

    def undo(self, sid):
        """POST /api/expansion/swaps/<id>/undo: the game line goes back where the new line is (its own place, or the one
        step that plays it after a move); refused when that cannot be told."""
        app = self.app
        with self._lock:
            s = self._swap(sid)
            item = self._item(s.get("kind"), s.get("itemId"))
            what = "dialogue" if s.get("kind") == "conversation" else "rotation"
            if item is None:
                raise self.err(409, f"The {what} “{s.get('itemName')}” no longer exists, so there is nowhere to put the "
                                    "game line back. Forget this swap instead.")
            self._writable(item.get("pack"))
            try:
                rec = app.recordings.store.get(s.get("newLine"))
            except rec_mod.NotFound:
                raise self.err(409, "The new line of this swap was deleted, and the game line cannot be put back where "
                                    "it was. Forget this swap instead, and add the game line again by hand.")
            path = self._new_line_path(s, item, rec)
            if path is None:
                raise self.err(409, f"The new line is no longer in “{item.get('name')}” (or it is there more than once), "
                                    "so nothing was changed.")
            old = s.get("old") or {}
            if s.get("kind") == "conversation":
                st = at_path(item, path)
                back = {k: v for k, v in st.items() if k not in ("speaker", "voice", "lineKey", "durationMs", "soundFormat",
                                                                 "text", "texts")}
                back.update(speaker=s.get("speaker") or rec.get("speaker"), voice=old.get("voice") or "",
                            lineKey=old.get("lineKey"), durationMs=int(old.get("durationMs") or 0))
                lst, i = parent_of(item, path)
                lst[i] = back
                app.store.update(item["id"], item)
            else:
                members = [dict(m) for m in item.get("members") or []]
                i = int(re.search(r"\d+", path).group(0))
                keep = {k: v for k, v in members[i].items() if k not in ("type", "speaker", "voice", "lineKey", "custom")}
                members[i] = dict({"type": "line", "speaker": s.get("speaker") or rec.get("speaker"),
                                   "voice": old.get("voice") or "", "lineKey": old.get("lineKey")}, **keep)
                app.store.set_members(item["id"], members=members)
            deleted = False
            if not app.store.recording_users(rec["lineKey"]):
                app.recordings.store.delete(rec["id"])
                deleted = True
            items = [x for x in self._swaps() if x["id"] != sid]
            self._write(items)
        return {"undone": sid, "lineDeleted": deleted, "publish": app.publish()}

    def forget(self, sid):
        """DELETE /api/expansion/swaps/<id>: the record only."""
        with self._lock:
            self._swap(sid)
            self._write([x for x in self._swaps() if x["id"] != sid])
        return {"forgotten": sid}

    # -------------------------------------------------- routing
    def handles(self, path):
        return path == "/api/expansion" or path.startswith("/api/expansion/")

    def route(self, method, path, q, body):
        b = body if isinstance(body, dict) else {}
        try:
            if path == "/api/expansion" and method == "GET":
                return self.listing(summary=q.get("summary") in ("1", "true"))
            if path == "/api/expansion/swap" and method == "POST":
                return self.swap(b)
            m = re.fullmatch(r"/api/expansion/swaps/(sw_[0-9a-f]{10})(/take|/undo)?", path)
            if m:
                sid, sub = m.group(1), m.group(2)
                if sub == "/take" and method == "POST":
                    return self.use_take(sid, b)
                if sub == "/undo" and method == "POST":
                    return self.undo(sid)
                if sub is None and method == "DELETE":
                    return self.forget(sid)
        except rec_mod.NotFound as ex:
            raise self.err(404, str(ex))
        except rec_mod.RecordingError as ex:
            raise self.err(400, str(ex))
        raise self.err(404, f"Unknown address: {method} {path}")
