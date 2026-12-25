"""Crimson Dialogue Studio: a small local web app to browse the game's voice lines and write dialogues
for the Crimson Dialogue plugin.

    python studio.py              start on http://127.0.0.1:8765 and open the browser
    python studio.py --lan        also allow other devices on your local network (LAN)
    python studio.py --no-browser --port 9000 --data <folder>
    python studio.py ... --elevenlabs-url http://127.0.0.1:<port>   (tests only: a stand-in for ElevenLabs on this PC)
"""
import argparse
import ipaddress
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import settings as settings_mod  # noqa: E402
from audio import Audio, AudioError  # noqa: E402
from bridge import ACTIONS, CONTRACT, MAIN_SPEAKERS, Bridge  # noqa: E402
from catalog import Catalog, NoCatalog  # noqa: E402
import catalog as catalog_mod  # noqa: E402
from convs import (WHEN_OVERLAP, BossProblem, ReadOnlyError, Store, ValidationError, area_for_plugin, area_refs,  # noqa: E402
                   as_member_for_plugin, bosses_for_plugin, branch_warnings, clean, clean_area, clean_rotation,
                   clean_settings, cond_leaves, conv_triggers, count_lines, expand_rotations, flags_of_actions, for_plugin,
                   heard_for_plugin, heard_never, heard_types, heard_warnings,
                   iter_lines, jcopy, load_spec, map_lines, member_key, member_priority, member_role, member_role_multi,
                   member_when, needs_word, pack_member_priority, priority_warnings, quiet_others, rotation_for_plugin,
                   STORY_TYPES, stop_warnings, to_contract1, uses_bosses, uses_branching, variable_index, when_clash)
import mapdata  # noqa: E402
import packs as packs_mod  # noqa: E402
from linesdb import LinesDB, NoDatabase  # noqa: E402
from recordings_api import RecordingsApi  # noqa: E402
import recordings as recordings_mod  # noqa: E402
import recordings_install  # noqa: E402
import elevenlabs as el  # noqa: E402
from voice_api import VoiceApi  # noqa: E402
from outlaws import OutlawScripts
import cutscenes as cutscenes_mod  # noqa: E402
import stage as stage_mod  # noqa: E402
import expansion as expansion_mod  # noqa: E402
from regionmap import PlacesApi  # noqa: E402
import firststart  # noqa: E402
import soundtool  # noqa: E402

VERSION = "0.5.0"
WEB = os.path.join(HERE, "web")
GAME_MAX_CONVERSATIONS = 10000  # src\convo.inc kMaxConversations: the plugin reads at most this many conversations
GAME_MAX_ROTATIONS = 10000      # ... kMaxRotations
GAME_MAX_AREAS = 2000           # ... drawn areas
SPEAKER_SHOWN = {"Kliff": "Kliff", "Oongka": "Oongka", "Damian": "Damiane", "controlled": "whoever you control",
                 "heard": "someone in the game"}


# Why a dialogue with branches, lines that play only if, or variables is not in the game's file (CONTRACT.md 6k)
BRANCHING_WHY = ("it has a branch, a line that plays only if…, or changes a variable, and the Crimson Dialogue plugin last "
                 "seen in your game does not know those; it goes into the game's file as soon as the game runs one that does "
                 "(start the game while this page is open, or open the page again afterwards)")


class ApiError(Exception):
    def __init__(self, status, message, errors=None):
        super().__init__(message)
        self.status, self.message, self.errors = status, message, errors


class App:
    def __init__(self, data_dir, db_path=None, audio_tool=None, catalog_path=None, keys_folder=None,
                 recordings_api=None, packs_dir=None, elevenlabs_url=None, elevenlabs_transport=None):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.settings = settings_mod.load(data_dir)
        self.db = LinesDB(db_path or os.path.join(data_dir, "studio.db"))
        self.spec = load_spec(os.path.join(HERE, "triggers.json"))
        self.triggers = self.spec["triggers"]
        # the packs: the CDBanter mod package's (read only without author mode) and yours (packs.py)
        self.library = packs_mod.Library(data_dir, mod_dir=lambda: packs_dir or settings_mod.packs_path(self.settings),
                                         author_mode=lambda: bool(self.settings.get("authorMode")))
        self.migration = packs_mod.migrate(data_dir, self.library, self.spec)   # once, from the layout before packs
        self.library.ensure_default()
        self.store = Store(packs_mod.LibraryBackend(self.library), self.spec)
        self.catalog = Catalog(catalog_path or os.path.join(data_dir, "catalog.db"))
        self.bridge = Bridge(lambda: settings_mod.bridge_dir(self.settings), self.check_setting)
        # the sound program (soundtool.py): one check for listening and for adding sound files
        self.sound = soundtool.as_tool(audio_tool)
        self.audio = Audio(os.path.join(data_dir, "cache"), lambda: self.settings["gameDir"], tool=self.sound)
        # recorded lines (in the packs); keys for the translation services live outside the data folder
        self.recordings = recordings_api or RecordingsApi(
            data_dir, keys_folder=keys_folder, error_cls=ApiError, library=self.library,
            decoder_tool=audio_tool if isinstance(audio_tool, soundtool.SoundTool) else None)
        self.recordings.store.library = self.library
        self.recordings.on_sound_change = self.line_changed
        # voices made with ElevenLabs (voice_api.py): the key sits next to the translation keys, outside the data folder
        self.voice = VoiceApi(data_dir, self.recordings.keys, self.recordings.store, ApiError, hooks=self,
                              base_url=elevenlabs_url or el.API_URL, transport=elevenlabs_transport)
        # game lines only in the expansion "Charting the Unknown", and swapping them for new voice lines (CONTRACT.md 6p)
        self.expansion = expansion_mod.ExpansionApi(self, ApiError)
        self.cutscenes = cutscenes_mod.Cutscenes(self, ApiError)     # changing the game's cutscenes, experimental (6y)
        self.stage = stage_mod.StageApi(self, self.cutscenes, ApiError, os.path.join(data_dir, "cache"))   # their 3D picture (6z)
        self.outlaws = OutlawScripts(data_dir, ApiError, spec=self.spec, catalog_path=self.catalog.path, app=self)
        # where the game's places are (regionmap.py; data\map\regions.json from build_regions.py)
        self.places = PlacesApi(os.path.join(data_dir, "map"), ApiError)
        self.last_publish = None
        self.last_names = {}
        self._pub_branching = None      # whether the last save for the game could include branches (branching_ok)
        self._line_cache, self._line_cache_key = {}, None
        self._heard_files = {}             # recording name -> the game line it is (heard_lines)
        self._fg_kept = (None, {}, {})     # what game_file wrote for each dialogue last time (_for_game_kept)
        self._build_lock = threading.Lock()
        # the first start on a new PC: the game folder, the line list, the catalogue, the map (firststart.py)
        self.setup = firststart.Setup(self)
        if self.migration and self.migration.get("before", {}).get("conversations") \
                and self.settings.get("autoSaveToGame", True):
            self.publish()      # the game's file in the new way of writing rotations

    def check_setting(self, name, value):
        new, errs = clean_settings({name: value}, self.spec, partial=True)
        if errs:
            return None, next(iter(errs.values()))
        return new[name], None

    # ------------------------------------------------------------ helpers
    def needs_expansion(self, voice, key, speaker=None):
        """The one helper (CONTRACT.md 6p): True when a game line is only in the paid expansion "Charting the Unknown",
        so players who don't own it won't hear it (the line index's own dlc column; never the line's key name)."""
        return self.expansion.needs(voice, key, speaker)

    def line_for_game(self, speaker, key, voice=None):
        """What the plugin needs to say one line: voice file prefix, subtitle text, length.
        None when the line is not in the database (or there is no database). Answers are kept until
        the line database or the subtitle language changes, so publishing hundreds of conversations
        stays quick."""
        try:
            stamp = (os.path.getmtime(self.db.path), self.settings.get("textLang"))
        except OSError:
            stamp = None
        if stamp != self._line_cache_key:
            self._line_cache, self._line_cache_key = {}, stamp
        ck = (speaker, key, voice)
        if ck not in self._line_cache:
            self._line_cache[ck] = self._line_for_game(speaker, key, voice)
        return self._line_cache[ck]

    def _line_for_game(self, speaker, key, voice=None):
        try:
            d = self.db.find(voice, key) if voice else None
            if d is None and speaker in MAIN_SPEAKERS:
                d = self.db.find_for_speaker(speaker, key)
            if d is None:
                return None
            text = d.get("text") or ""
            lang = self.settings.get("textLang") or "eng"
            if lang != "eng":   # the subtitle language picked in Settings, when the line has it
                text = (self.db.line(d["id"]) or {}).get("texts", {}).get(lang) or text
            return {"voice": d["voice"], "text": text, "durationMs": d.get("durMs") or 0}
        except NoDatabase:
            return None

    def _all_lines(self):
        """Every custom line of every pack, only to be read: the library's kept list, not a copy (web tool 0.4.0)."""
        kept = getattr(self.recordings.store.library, "lines_kept", None)
        return kept()[1] if kept else self.recordings.store.all()

    def game_lines(self):
        """{lineKey: line} of every recorded line in a switched-on pack that has its sound: what the game can play.
        Only to be read (the lines are not copies)."""
        on = set(self.library.on_ids())
        return {r["lineKey"]: r for r in self._all_lines()
                if r.get("pack") in on and recordings_mod.has_sound(r)}

    def silent_line_keys(self):
        """The line ids of custom lines that are only written so far (no voice yet)."""
        return {r["lineKey"] for r in self._all_lines() if not recordings_mod.has_sound(r)}

    # what voice_api.VoiceApi asks of the studio
    def conversation(self, cid):
        return self.store.get(cid)

    def conversations(self):
        return self.store.all()

    def step_text(self, st):
        """The English words of a conversation step (a game line's subtitle), for the voice of a line next to it."""
        try:
            d = self.db.find(st.get("voice"), st.get("lineKey")) if st.get("voice") else None
            if d is None and st.get("speaker") in MAIN_SPEAKERS:
                d = self.db.find_for_speaker(st["speaker"], st.get("lineKey"))
            return (d or {}).get("text") or ""
        except NoDatabase:
            return ""

    def line_changed(self, rec=None):
        """A custom line got a new sound: the conversations that say it get its new length, and the game file is
        written again (a conversation waiting for this voice now goes to the game)."""
        if rec:
            self.store.relength_recording(rec["lineKey"], int(rec.get("durationMs") or 0))
        self.publish()

    def boss_map(self):
        """{boss key: boss} from the game catalogue, to turn picked bosses into quest steps; BossProblem without it.
        Read once per build of the catalogue."""
        try:
            stamp = os.path.getmtime(self.catalog.path) if self.catalog.exists() else None
            cached = getattr(self, "_bosses_cache", None)
            if stamp is None or not cached or cached[0] != stamp:
                self._bosses_cache = (stamp, self.catalog.boss_map())
            return self._bosses_cache[1]
        except NoCatalog as ex:
            raise BossProblem("it uses a boss, and " + str(ex)[0].lower() + str(ex)[1:].rstrip("."))

    def who_says(self, step, rec=None):
        """Who says a line, for a name or a list: a person the owner added by their name, someone in the game with a game
        line by the name of its voice."""
        sp = step["speaker"]
        if sp == recordings_mod.HEARD:
            return (rec or {}).get("person") or (None if rec else self.voice_name(step.get("voice"))) or SPEAKER_SHOWN[sp]
        return SPEAKER_SHOWN.get(sp, sp)

    def voice_name(self, voice):
        """"Adult soldier 1 (man)" for a voice of the game, or None."""
        try:
            meta = self.db.meta()
        except NoDatabase:
            return None
        if getattr(self, "_voice_names", (None,))[0] is not meta:
            self._voice_names = (meta, {s["voice"]: s["label"] for s in meta["speakers"]})
        return self._voice_names[1].get(voice)

    def heard_text(self, key):
        """The words of a game line by its id alone (whoever says it), or None."""
        try:
            return (self.db.find_key(key) or {}).get("text")
        except NoDatabase:
            return None

    def heard_lines(self, items):
        """What the plugin last heard people in the game say (state.json "heard", CONTRACT.md 6s), each with the game line it
        is: "key", "voice", its type of remark and the voice's name, as far as the line list knows them."""
        out = []
        for h in (items if isinstance(items, list) else [])[:16]:
            if not isinstance(h, dict):
                continue
            h = dict(h)
            f = str(h.get("file") or "").lower()
            if f not in self._heard_files:
                if len(self._heard_files) > 400:
                    self._heard_files.clear()
                self._heard_files[f] = self._heard_file(f)
            h.update(self._heard_files[f])
            if h.get("remark") is False and h["key"] and not h["remarkType"]:
                h["remarkType"] = "story"           # a scene's line: no type of remark, but one of the story lines
            out.append(h)
        return out

    def _heard_file(self, name):
        try:
            voices = [s["voice"] for s in self.db.meta()["speakers"] if s["voice"] and name.startswith(s["voice"] + "_")]
            d = next((d for v in sorted(voices, key=len, reverse=True) for d in [self.db.find(v, name[len(v) + 1:])] if d), None)
        except NoDatabase:
            d = None
        if not d:
            return {"key": "", "voice": "", "voiceName": "", "remarkType": ""}
        stem = re.sub(r"_\d+$", "", d["key"])
        return {"key": d["key"], "voice": d["voice"], "voiceName": self.voice_name(d["voice"]) or d["voice"],
                "remarkType": next((o["value"] for o in self.remark_options() if stem in o["stems"]), "")}

    def remark_options(self):
        """The types of remarks the start "When someone says something" offers (triggers.json)."""
        return next(f for t in self.triggers if t["kind"] == "line_heard" for f in t["fields"] if f["name"] == "remarks")["options"]

    def heard_fit(self, trigger):
        """For the picker of "When someone says something": {"types": {type: how many lines of it the voices picked have} or
        None when that cannot be told, "never": why this start can never go off, or ""}."""
        t = trigger if isinstance(trigger, dict) else {}
        voices = [v for v in t.get("voices") or [] if isinstance(v, str)] if isinstance(t.get("voices"), list) else []
        if t.get("kind") != "line_heard" or not voices or t.get("characters"):
            return {"types": None, "never": ""}
        try:
            said = self.db.said_kinds(voices)
        except NoDatabase:
            return {"types": None, "never": ""}
        if not said[1]:
            return {"types": None, "never": ""}
        return {"types": heard_types(said, self.remark_options()),
                "never": heard_never(t, self.remark_options(), said, self.voice_name)}

    def bosses_for_game(self, when, trigger=None, trigger_local=False):
        """Conditions (and a start) with their picked bosses turned into the quest steps that mark each defeat
        (convs.bosses_for_plugin). Unchanged when no boss is picked. Raises BossProblem."""
        trigger = heard_for_plugin(trigger, self.spec, self.voice_name, self.heard_text)
        if not uses_bosses(when, trigger):
            return dict(when or {}), (dict(trigger) if trigger is not None else None)
        return bosses_for_plugin(when, trigger, self.boss_map(), trigger_local=trigger_local)

    def for_game(self, conv, contract=CONTRACT, known=None, lines=None, own_start=True):
        """A conversation as written for the plugin: every step gets its subtitle text. A step that plays a recorded
        line gets the line's current speaker, caption and length (CONTRACT.md 6b); a step whose line was deleted, or
        whose pack is switched off, is left out. `lines`: game_lines(), when already at hand. Picked bosses become the
        quest steps that mark each defeat (raises BossProblem when one cannot be told); `own_start` False: its start is not
        used (a rotation member), so a boss start adds nothing to its conditions."""
        conv = clean(conv, self.spec, known)
        out = for_plugin(conv) if contract >= 2 else to_contract1(conv)
        if contract >= 2:
            if own_start:
                trigs = conv_triggers(out)
                if len(trigs) > 1:
                    out["when"], _ = self.bosses_for_game(out["when"], None)
                    lowered = [self.bosses_for_game({}, t, trigger_local=True)[1] for t in trigs]
                    out["trigger"] = lowered[0]
                    out["extraTriggers"] = lowered[1:]
                else:
                    out["when"], out["trigger"] = self.bosses_for_game(out["when"], out["trigger"])
            else:
                out["when"], _ = self.bosses_for_game(out["when"], None)
            # bosses picked in the conditions of its lines and branches become quest steps too (CONTRACT.md 6k)
            for leaf in cond_leaves(out):
                if uses_bosses(leaf):
                    new = self.bosses_for_game(leaf)[0]
                    leaf.clear()
                    leaf.update(new)
            # a change after it has played that only switches flags on (set to yes) or off (clear) is written as the
            # flags every plugin knows (setFlags / clearFlags; the page keeps them in one list with the other changes,
            # CONTRACT.md 6k), so such a dialogue needs nothing new from the plugin
            flags = flags_of_actions(out.get("do"))
            if out.get("do") and flags is not None:
                out["setFlags"] = out["setFlags"] + [n for n in flags[0] if n not in out["setFlags"]]
                out["clearFlags"] = out["clearFlags"] + [n for n in flags[1] if n not in out["clearFlags"]]
                del out["do"]
        lang = self.settings.get("textLang") or "eng"
        lines = self.game_lines() if lines is None else lines

        def fill(st):
            """A line (at any depth, also inside a branch) with its subtitle; a deleted custom line is left out."""
            st = dict(st)
            if st.get("soundFormat"):
                r = lines.get(st.get("lineKey"))
                if not r:
                    return None
                st.update(recordings_mod.step_for(r, lang), pauseBeforeMs=st.get("pauseBeforeMs", 0))
                return st
            d = self.line_for_game(st.get("speaker"), st.get("lineKey"), st.get("voice")) or {}
            st["text"] = d.get("text", "")
            if not st.get("voice"):
                st["voice"] = d.get("voice", "")
            if not st.get("durationMs"):
                st["durationMs"] = d.get("durationMs", 0)
            return st
        out["steps"] = map_lines(out["steps"], fill)
        return out

    _ENC = json.JSONEncoder(ensure_ascii=False, check_circular=False, separators=(",", ":")).encode   # C, quick

    def _fg_context(self, contract, known):
        """What every dialogue's part of the game file depends on besides the dialogue and its custom lines: if any of it
        changed since the last game file, nothing written then is used again (see _for_game_kept)."""
        def stamp(p):
            try:
                return os.path.getmtime(p)
            except (OSError, TypeError):
                return None
        sig = None if known is None else self._ENC({k: sorted(v, key=str) if isinstance(v, (set, list)) else v
                                                    for k, v in sorted(known.items())})
        key = (contract, self.settings.get("textLang") or "eng", stamp(self.db.path),
               stamp(self.catalog.path) if self.catalog.exists() else None, sig)
        old_key, old, old_stops = self._fg_kept
        same = old_key == key
        return {"key": key, "old": old if same else {}, "oldStops": old_stops if same else {}, "new": {}, "stops": {},
                "convText": {}, "lineText": {}}

    def _for_game_kept(self, conv, contract, known, lines, own_start, ctx):
        """for_game(conv, ...), the caller's own copy. Kept from the last game file when the dialogue as stored, each of
        its custom lines and everything _fg_context names are the same (web tool 0.4.0: every save worked out every
        dialogue again, most of what a save took with hundreds of dialogues)."""
        enc, ct, lt = self._ENC, ctx["convText"], ctx["lineText"]
        text = ct.get(id(conv))          # (the same dialogue comes again for each rotation it is in)
        if text is None:
            text = ct[id(conv)] = (conv, enc(conv), tuple(st.get("lineKey") for st in iter_lines(conv.get("steps"))
                                                          if isinstance(st, dict) and st.get("soundFormat")))
        for x in text[2]:
            if x not in lt:
                lt[x] = enc(lines.get(x))
        k = (text[1], own_start, known is not None, tuple(lt[x] for x in text[2]))
        hit = ctx["old"].get(k) or ctx["new"].get(k)
        if hit is None:
            hit = self.for_game(conv, contract, known, lines, own_start=own_start)
        ctx["new"][k] = hit
        return jcopy(hit)

    def _stops_kept(self, conv, ctx):
        """stop_warnings(clean(conv)), kept like _for_game_kept (by the dialogue as stored). ValidationError as clean."""
        k = self._ENC(conv)
        hit = ctx["oldStops"].get(k)
        if hit is None:
            hit = ctx["stops"].get(k)
        if hit is None:
            hit = stop_warnings(clean(conv, self.spec))
        ctx["stops"][k] = hit
        return hit

    def any_branching(self):
        """True when a dialogue uses branches, lines that play only if, or variables (checked once per web tool start, to
        save the game's file for the plugin seen now)."""
        for c in self.store.all():
            try:
                if uses_branching(clean(c, self.spec)):
                    return True
            except ValidationError:
                pass
        self._pub_branching = self.branching_ok()     # nothing to save again for
        return False

    def branching_ok(self):
        """Whether the game's file may hold branches, lines that play only if, and variables (CONTRACT.md 6k): the plugin
        last seen lists "branching", or no plugin was seen yet (the one that comes with this web tool knows them)."""
        if self.bridge.plugin_contract() is None:
            return True
        return "branching" in self.bridge.plugin_supports()

    def line_play(self, member, rotation, game_id, lines, pack):
        """One line that is a member of a rotation, as a conversation of one step for the plugin (None when the line
        is gone or its pack is switched off), with the member's own conditions and priority in the rotation (a line
        brought in by a whole pack has the pack member's)."""
        lang = self.settings.get("textLang") or "eng"
        if member.get("custom"):
            rec = lines.get(member["lineKey"])
            if not rec:
                return None
            step = dict(recordings_mod.step_for(rec, lang), pauseBeforeMs=0)
            name, pack = (step["text"] or rec.get("name") or rec["lineKey"]), rec.get("pack") or pack
        else:
            d = self.line_for_game(member["speaker"], member["lineKey"], member["voice"]) or {}
            step = {"speaker": member["speaker"], "lineKey": member["lineKey"], "voice": member["voice"],
                    "text": d.get("text", ""), "pauseBeforeMs": 0, "durationMs": d.get("durationMs", 0)}
            name = step["text"] or member["lineKey"]
        name = f"{self.who_says(step, rec=rec if member.get('custom') else None)}: {name}"
        name = name if len(name) <= 80 else name[:79] + "…"
        base = {"id": game_id, "name": name, "enabled": True, "notes": "", "pack": pack, "steps": [step],
                "setFlags": [], "clearFlags": []}
        return as_member_for_plugin(base, rotation, game_id, self.bosses_for_game(member.get("when"))[0],
                                    priority=member.get("priority") or 0)

    def game_file(self, contract=CONTRACT):
        """What conversations.json gets: (conversations, areas, rotations, report). Only switched-on packs count.
        For a contract 2 plugin every rotation member is written as CONTRACT.md 6a and 6l say (trigger "rotation" and the
        rotation's id, its own chance and "how often"; see convs.expand_rotations and as_member_for_plugin): a single
        line becomes a conversation of one line, a pack its conversations and lines (never a line a dialogue says), and
        something in two rotations one copy per rotation. A dialogue's part in each rotation comes from its own start
        (convs.member_role, web tool 0.8.0): one made for a particular moment of the rotation's start, or with another
        kind of start, also gets "rotationRole" and "ownStart" - in the first rotation where it is that; in any later one
        it is a backup, and "memberNotes" says so. A conversation that plays through a rotation is not written a second
        time with its own start. Conversations with mistakes (only possible by editing a file by hand) are left out and
        listed. "roles" in the report: {rotation id: {conversation id: "backup" | "particular" | "own"}}.
        The report also names the rotation members that play first in every round ("priorityWarnings": a note since web
        tool 0.6.13, a warning in 0.6.11-0.6.12; see convs.priority_warnings), worked out from exactly what is written for
        each member."""
        with self.library.pinned():      # read only: the packs' folders are looked at once (web tool 0.4.0)
            return self._game_file(contract)

    @staticmethod
    def _without_cutscenes(c, left_out):
        """A dialogue without its starts "During a cutscene", for the time these are switched off in the Settings; None (and named in
        left_out) when it has no other start."""
        starts = conv_triggers(c)
        keep = [t for t in starts if (t or {}).get("kind") != "in_cutscene"]
        if len(keep) == len(starts): return c
        if keep: return dict(c, trigger=keep[0], extraTriggers=keep[1:])
        left_out.append({"id": c.get("id"), "name": c.get("name"), "why": "it is said during a cutscene, and cutscenes are switched off in the Settings"})
        return None

    def _game_file(self, contract):
        on = set(self.library.on_ids())
        stored, areas, rots = self.store.everything()
        left_out, out, names = [], [], {}

        def once(items, what):
            """The first of each id (two only when a pack folder was copied by hand)."""
            seen, keep = set(), []
            for x in items:
                if x.get("pack") not in on:
                    continue
                if x.get("id") in seen:
                    left_out.append({"id": x.get("id"), "name": x.get("name"), "why": f"another {what} in pack "
                                     f"“{x.get('pack')}” has the same id"})
                    continue
                seen.add(x.get("id"))
                keep.append(x)
            return keep
        stored, areas, rots = once(stored, "dialogue"), once(areas, "drawn area"), once(rots, "rotation")
        if not self.settings.get("cutscenes", True):
            stored = [c for c in (self._without_cutscenes(c, left_out) for c in stored) if c]
            rots = [r for r in rots if self._without_cutscenes(r, left_out)]
        lines = self.game_lines()
        silent = self.silent_line_keys()
        waiting = set()

        def no_voice_yet(c):
            """A conversation with a custom line that has no voice yet is left out until it has one (it would play
            with a gap), and listed once."""
            if not any(isinstance(st, dict) and st.get("soundFormat") and st.get("lineKey") in silent
                       for st in iter_lines(c.get("steps"))):
                return False
            if c.get("id") not in waiting:
                waiting.add(c.get("id"))
                left_out.append({"id": c.get("id"), "name": c.get("name"), "why": "a custom line in it has no voice "
                                 "yet; make its voice, or give it a sound file, on the Packs tab"})
            return True
        if contract < 2:
            members = set()
            for r in rots:
                for m in r.get("members") or []:
                    if m.get("type") == "conversation":
                        members.add(m.get("id"))
                    elif m.get("type") == "pack":
                        members |= {c["id"] for c in stored if c.get("pack") == m.get("id")}
            for c in stored:
                if no_voice_yet(c):
                    continue
                try:
                    g = self.for_game(c, contract, None, lines)
                except ValidationError:
                    left_out.append({"id": c.get("id"), "name": c.get("name"), "why": "has mistakes"})
                    continue
                if c["id"] in members:
                    g["trigger"] = {"kind": "manual"}      # the older plugin knows no rotations: by hand only
                if uses_branching(clean(c, self.spec)):
                    left_out.append({"id": c.get("id"), "name": c.get("name"), "why": BRANCHING_WHY})
                    continue
                if count_lines(g["steps"]) or not c.get("steps"):
                    out.append(g)
                    names[g["id"]] = g["name"]
            return out, [], [], {"leftOut": left_out, "names": names, "plays": [], "priorityWarnings": [],
                                 "neverWarnings": [], "quietNotes": [], "stopWarnings": []}
        boss_why = {}
        game_areas, full_rots = self.usable_areas_rotations(areas, rots, full=True, problems=boss_why)
        good = {r["id"] for r in full_rots}
        left_out += [{"id": r.get("id"), "name": r.get("name"),
                      "why": (f"this rotation is not sent to the game: {boss_why[r.get('id')]}; what is in it follows its "
                              "own start") if r.get("id") in boss_why else
                      "this rotation has mistakes, or uses a drawn area of a switched-off pack; what is in it follows its "
                      "own start"} for r in rots if r.get("id") not in good]
        known = self.store.known_from(game_areas, full_rots)
        fg = self._fg_context(contract, known)
        by_id = {c["id"]: c for c in stored}
        contents = {pid: {"conversations": [c["id"] for c in stored if c.get("pack") == pid],
                          "lines": [k for k, r in lines.items() if r.get("pack") == pid]} for pid in on}
        plays, claimed = expand_rotations(full_rots, by_id, contents,
                                          lambda m: not m.get("custom") or m["lineKey"] in lines)
        branching = self.branching_ok()
        held, stops, stopped = set(), [], set()

        def needs_branching(c):
            """A dialogue with branches, lines that play only if or variables, while the plugin last seen does not know
            them (CONTRACT.md 6k): left out, once, with the reason."""
            if branching:
                return False
            try:
                if not uses_branching(clean(c, self.spec)):
                    return False
            except ValidationError:
                return False
            if c.get("id") not in held:
                held.add(c.get("id"))
                left_out.append({"id": c.get("id"), "name": c.get("name"), "why": BRANCHING_WHY})
            return True

        def note_stops(c):
            """Where a dialogue that goes to the game stops when someone is not with you (the save report)."""
            if c.get("id") in stopped:
                return
            stopped.add(c.get("id"))
            try:
                for w in self._stops_kept(c, fg):
                    stops.append(dict(w, id=c.get("id"), name=c.get("name")))
            except ValidationError:
                pass
        for c in stored:
            if c["id"] in claimed or no_voice_yet(c) or needs_branching(c):
                continue
            try:
                g = self._for_game_kept(c, contract, known, lines, True, fg)
            except ValidationError:
                left_out.append({"id": c.get("id"), "name": c.get("name"), "why": "has mistakes, or uses something "
                                 "that is not sent to the game (a drawn area of a switched-off pack)"})
                continue
            except BossProblem as ex:
                left_out.append({"id": c.get("id"), "name": c.get("name"), "why": str(ex)})
                continue
            if count_lines(g["steps"]) or not c.get("steps"):
                out.append(g)  # (one whose only steps were deleted lines has nothing to say)
                names[g["id"]] = g["name"]
                note_stops(c)
        rot_pack = {r["id"]: r.get("pack") for r in full_rots}
        rot_name = {r["id"]: r.get("name") for r in full_rots}
        # each rotation's start as the web tool keeps it (a boss start still a boss start), to tell a member's part
        # (convs.member_role, CONTRACT.md 6l); full_rots already have their bosses turned into quest steps
        rot_start = {r.get("id"): r.get("trigger") or {} for r in rots}
        own_start_in = {}    # conversation id -> the first rotation where it plays at its own start (6l: only there)
        cond_labels = {c["name"]: c["label"] for c in self.spec["conditions"]}
        parents = None
        member_notes = []
        roles = {}           # rotation id -> {conversation id: its part there} (the report; the page works it out too)
        picks_from = {}      # rotation id -> its backups as written, with the row they come from (priority_warnings)
        rot_by_id = {r["id"]: r for r in full_rots}
        rot_as_set = {r.get("id"): r.get("when") or {} for r in rots}     # as you set it (a boss still a boss)
        area_by_id = {a["id"]: a for a in game_areas}
        never_here = []      # members whose conditions and the rotation's can never both be true (CONTRACT.md 6v)
        everyone_in = {}     # rotation id -> [(member as written, its row)], for "says nothing else from this rotation"

        def note_never(p, name, row_when, own_when, as_written, takes_turns, left=""):
            """Adds p to never_here when it can never play in its rotation. row_when, own_when: its "Only when…" there and
            the dialogue's own "Only if" (None when that does not count), as set; as_written: both as the game gets them;
            takes_turns: it waits for the rotation's start; left: why it was left out, when it was."""
            rid = p["rotation"]
            row_when, own_when, rot_when = row_when or {}, own_when or {}, rot_as_set.get(rid) or {}
            both = member_when(row_when, own_when, (parents or {}).get)[0]
            sides = [("rotation", rot_when), ("row", row_when), ("dialogue", own_when)]
            found = None
            for i, j in ((0, 1), (0, 2), (1, 2)):
                (who_a, a), (who_b, b) = sides[i], sides[j]
                if j == 2:      # where both say a place, an area, the weather or the clock, what they share counts
                    b = {k: v for k, v in b.items() if not (k in WHEN_OVERLAP and row_when.get(k))}
                hit = when_clash(a, b, area_by_id)
                if hit:
                    found = (who_a, hit[0]), (who_b, hit[1])
                    break
            if not found and takes_turns and rot_start.get(rid, {}).get("kind") == "in_combat" and both.get("combat") == "calm":
                found = ("start", {"combat": "fighting"}), ("row" if row_when.get("combat") == "calm" else "dialogue", {"combat": "calm"})
            if not found:
                hit = when_clash(rot_when, both, area_by_id) or when_clash(rot_by_id[rid].get("when"), as_written, area_by_id)
                if hit:
                    found = ("rotation", hit[0]), ("both", hit[1])
            if found or left:
                sides = [{"who": w, "when": c} for w, c in found or ()]
                never_here.append({"rotation": rid, "id": p["id"], "name": name, "row": p["row"], "sides": sides, "why": left,
                                   "conversation": p["member"]["id"] if p["kind"] == "conversation" else None})
        for p in plays:
            role = "backup"
            also_backup = False
            if p["kind"] == "conversation":
                c = by_id[p["member"]["id"]]
                if no_voice_yet(c) or needs_branching(c):
                    continue
                rname = rot_name.get(p["rotation"])
                own_start = None
                extra_own_starts = []
                start_when = {}
                try:
                    g = self._for_game_kept(c, contract, None, lines, False, fg)
                    mrm = member_role_multi(conv_triggers(g), rot_start.get(p["rotation"]))
                    role = mrm["role"]
                    also_backup = mrm["alsoBackup"]
                    first = own_start_in.get(c["id"]) if role != "backup" else None
                    mine = self.bosses_for_game(p["member"].get("when") or {})[0]
                    # its own starts, as the plugin reads a start (a boss start becomes quest steps; "the last of the
                    # Lunar Reapers" also needs all of them done, a condition that comes with that start — kept on that
                    # start when the member has several starts or also takes turns as a backup, CONTRACT.md 6n)
                    if role != "backup" and not first:
                        own_starts = mrm["ownStarts"]
                        trig_local = len(own_starts) > 1 or also_backup
                        lowered_own = []
                        for srole, strig in own_starts:
                            sw, lt = self.bosses_for_game({}, strig, trigger_local=trig_local)
                            if sw:
                                start_when = sw
                            lowered_own.append((srole, lt))
                        own_start = lowered_own[0][1]
                        extra_own_starts = [{"role": sr, "trigger": lt} for sr, lt in lowered_own[1:]]
                except ValidationError:
                    left_out.append({"id": c.get("id"), "name": c.get("name"), "why": "has mistakes"})
                    continue
                except BossProblem as ex:
                    left_out.append({"id": c.get("id"), "name": c.get("name"), "why": f"in the rotation “{rname}”: {ex}"})
                    continue
                if not count_lines(g["steps"]):
                    continue
                if first:
                    # particular or own in an earlier rotation too: it plays at its own start once, through that one
                    member_notes.append({"rotation": p["rotation"], "id": c.get("id"), "name": c.get("name"),
                                         "note": f"it already plays at its own start through the rotation "
                                                 f"“{rot_name.get(first)}”, so here it is only one of the backups "
                                                 "this rotation picks from"})
                    role = "backup"
                    also_backup = False
                elif role != "backup":
                    all_own = [own_start] + [e["trigger"] for e in extra_own_starts]
                    missing = [x for st in all_own for x in (st.get("areas") or []) if x not in known["areas"]]
                    if missing:
                        left_out.append({"id": c.get("id"), "name": c.get("name"),
                                         "why": f"in the rotation “{rname}” it plays at its own start, which uses a drawn "
                                                "area that is not sent to the game (a drawn area of a switched-off pack)"})
                        continue
                note_stops(c)
                # conditions of its own that do not count here (its row does not keep them): the note says so
                extra = {"conversation": c.get("id"), "ownIgnored": bool(g.get("when")) and not p["member"].get("ownWhen")}
                own = g.get("when") if p["member"].get("ownWhen") else None
                when, notes, never = mine, [], None
                if own:
                    if parents is None and ("inRegions" in own and "inRegions" in when):
                        parents = self.catalog.region_parents()
                    when, notes, never = member_when(when, own, (parents or {}).get, cond_labels)
                if start_when and not never:
                    when, more, never = member_when(start_when, when, (parents or {}).get, cond_labels)
                    notes += more
                note_never(p, c.get("name"), p["member"].get("when"),
                           by_id[c["id"]].get("when") if p["member"].get("ownWhen") else None, when,
                           role == "backup" or also_backup, never or "")
                if never:
                    left_out.append({"id": c.get("id"), "name": c.get("name"),
                                     "why": f"in the rotation “{rname}” it could never play: {never}"})
                    continue
                member_notes += [{"rotation": p["rotation"], "id": c.get("id"), "name": c.get("name"), "note": n}
                                 for n in notes]
                # its priority in the rotation (plugin 0.7.10, CONTRACT.md 6a): its own Priority box, or the whole pack
                # row's that brings it in when that is higher (web tool 0.6.12); the note says which box it is
                own_prio, row_prio = g.get("priority", 0), p["member"].get("priority")
                prio = pack_member_priority(own_prio, row_prio)
                extra["from"] = "row" if row_prio and prio > member_priority(own_prio) else "own"
                g = as_member_for_plugin(g, p["rotation"], p["id"], when, priority=prio, role=role, own_start=own_start,
                                         extra_own_starts=extra_own_starts, also_backup=also_backup)
                if role != "backup":
                    own_start_in[c["id"]] = p["rotation"]
                roles.setdefault(p["rotation"], {})[c["id"]] = role
            else:
                # a line's priority is its row's: its own, or the whole pack's that brings it in
                extra = {"from": "row"} if p["member"].get("priority") else {}
                try:
                    g = self.line_play(p["member"], p["rotation"], p["id"], lines, rot_pack.get(p["rotation"]))
                except BossProblem as ex:
                    left_out.append({"id": p["id"], "name": p["member"].get("lineKey"),
                                     "why": f"a line in the rotation “{rot_name.get(p['rotation'])}”: {ex}"})
                    continue
                if g is None:
                    continue
                note_never(p, g["name"], p["member"].get("when"), None, g["when"], True)
            if p["member"].get("quietOthers") and branching:
                g["quiet"] = True
            everyone_in.setdefault(p["rotation"], []).append((g, p["row"]))
            out.append(g)
            names[g["id"]] = g["name"]
            # rounds and priorities are for the backups: one that plays at its own start takes no turn unless another
            # of its starts is a backup (CONTRACT.md 6l, 6n)
            if role == "backup" or also_backup:
                picks_from.setdefault(p["rotation"], []).append(dict(g, row=p["row"], **extra))
        rot_shapes = [rotation_for_plugin(r) for r in full_rots]
        prio_warnings = [w for r in full_rots for w in priority_warnings(r, picks_from.get(r["id"], []))]
        quiet_notes = []
        for rid, got in everyone_in.items():
            rows = {id(g): row for g, row in got}
            for n in quiet_others([g for g, _ in got], rot_by_id[rid].get("when")):
                quiet_notes.append({"rotation": rid, "row": rows[id(n["member"])], "id": n["member"]["id"],
                                    "name": n["member"]["name"], "others": n["others"], "always": n["always"],
                                    "tooDeep": n["tooDeep"]})
        self._fg_kept = (fg["key"], fg["new"], fg["stops"])
        return out, game_areas, rot_shapes, {"leftOut": left_out, "names": names, "plays": plays,
                                             "memberNotes": member_notes, "priorityWarnings": prio_warnings,
                                             "neverWarnings": never_here, "quietNotes": quiet_notes,
                                             "stopWarnings": stops, "branching": branching, "roles": roles}

    ROW_NOTES = ("priorityWarnings", "neverWarnings", "quietNotes")

    def row_notes(self):
        """What the page says on the rows of a rotation: the members that play first in every round (convs.priority_warnings),
        those that can never play there and those that keep others quiet (CONTRACT.md 6v), from what would be written for the
        game, also when nothing is written (saving to the game folder is off, or the folder is missing). Only notes: they
        never get in the way of saving."""
        try:
            rep = self.game_file(self.bridge.plugin_contract() or CONTRACT)[3]
        except Exception:  # noqa: BLE001 (a hint; the save itself reports real problems)
            rep = {}
        return {k: rep.get(k) or [] for k in self.ROW_NOTES}

    def publish(self, force=False):
        if not force and not self.settings.get("autoSaveToGame", True):
            self.last_publish = dict(ok=False, skipped=True, message="Saving to the game folder is off.",
                                     **self.row_notes())
            return self.last_publish
        folder = settings_mod.bridge_dir(self.settings)
        parent = os.path.dirname(os.path.normpath(folder))
        if not os.path.isdir(parent):
            self.last_publish = dict(ok=False, message=f"Not saved to the game: the folder {parent} "
                                                       "does not exist. Check the game folder in Settings.",
                                     **self.row_notes())
            return self.last_publish
        contract = self.bridge.plugin_contract() or CONTRACT
        try:
            convs, areas, rots, rep_ = self.game_file(contract)
            path = self.bridge.write_conversations(convs, self.store.defaults(), contract,
                                                   areas=areas or None, rotations=rots or None)
            msg = "Saved for the game."
            warnings = []
            for what, n, most in (("dialogues", len(convs), GAME_MAX_CONVERSATIONS),
                                  ("rotations", len(rots), GAME_MAX_ROTATIONS), ("drawn areas", len(areas), GAME_MAX_AREAS)):
                if n > most:
                    warnings.append(f"The game reads at most {most} {what}, and {n} were written (in a rotation every "
                                    f"line and every dialogue counts once). The last {n - most} are not used in "
                                    "the game: switch off packs you do not need, or take things out of rotations.")
            self.last_names = rep_["names"]
            self._pub_branching = self.branching_ok()
            self.last_publish = dict(ok=True, path=path, atMs=int(time.time() * 1000), contract=contract,
                                     count=len(convs), areas=len(areas), rotations=len(rots), message=msg,
                                     leftOut=rep_["leftOut"], warnings=warnings,
                                     memberNotes=rep_.get("memberNotes") or [],
                                     **{k: rep_.get(k) or [] for k in self.ROW_NOTES},
                                     stopWarnings=rep_.get("stopWarnings") or [])
        except OSError as ex:
            self.last_publish = dict(ok=False, message=f"Not saved to the game: {ex}", **self.row_notes())
        return self.last_publish

    def delete_recording(self, rid, force=False):
        """Like deleting an area: when conversations use the recording, say which and delete only with force;
        then its steps are taken out of them first."""
        try:
            rec = self.recordings.store.get(rid)
        except recordings_mod.NotFound as ex:
            raise ApiError(404, str(ex))
        if not self.recordings.store.writable(rec):
            raise ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
        used = self.store.recording_users(rec["lineKey"])
        if used and not force:
            raise ApiError(409, "This custom line is used in " + ", ".join(f"“{u['name'] or u['id']}”" for u in used) + ".",
                           {"usedBy": used})
        changed = self.store.drop_recording(rec["lineKey"]) if used else 0
        self.recordings.store.delete(rid)
        return dict(self.everything(), deleted=rid, usedBy=used, publish=self.publish() if changed else self.last_publish)

    def recording_install_status(self):
        """Per recorded line (by its line key): "installed", "missing" (not in the mod manager's folder yet),
        "changed" (different from the last install) or "off" (its pack is switched off), from the same comparison
        the install uses."""
        o = self.recordings.options()
        try:
            st = recordings_install.state_by_line_key(self.recordings.store.voiced(), o["modsDir"], o["voiceFolders"])
        except recordings_install.InstallError:
            st = {r["lineKey"]: "missing" for r in self.recordings.store.all()}
        return {"items": st}

    def usable_areas_rotations(self, areas, rots, full=False, problems=None):
        """The areas and rotations written for the game, in the plugin's shape (rotations with their members too
        when `full`): ones with mistakes (only possible by editing a file by hand) are left out, like conversations
        with mistakes. A rotation's picked bosses become quest steps (its members' own conditions are turned when they
        are written); one whose boss cannot be told is left out too, and `problems` {rotation id: why} says why."""
        good_areas = []
        for a in areas:
            try:
                good_areas.append(area_for_plugin(clean_area(a)))
            except ValidationError:
                pass
        known = self.store.known_from(good_areas, rots)
        good_rots = []
        for r in rots:
            try:
                c = clean_rotation(r, self.spec, known)
                if r.get("pack"):
                    c["pack"] = r["pack"]
                c["when"], c["trigger"] = self.bosses_for_game(c["when"], c["trigger"])
                good_rots.append(c if full else rotation_for_plugin(c))
            except ValidationError:
                pass
            except BossProblem as ex:
                if problems is not None:
                    problems[r.get("id")] = str(ex)
        return good_areas, good_rots

    def everything(self):
        """What the page loads: conversations, areas, rotations (each with its pack, and "readOnly" when it belongs to
        a pack you may not change), who uses what, and the packs."""
        with self.library.pinned():
            convs, areas, rots = self.store.everything()
            lib = self.library
            packs = lib.summaries()
            ro = {p["id"]: p["readOnly"] for p in packs}
            tier = {p["id"]: p["tier"] for p in packs}
            on = {p["id"]: p["on"] for p in packs}
            for x in convs + areas + rots:
                x["readOnly"] = ro.get(x.get("pack"), False)
                x["tier"] = tier.get(x.get("pack"), "yours")
                x["packOn"] = on.get(x.get("pack"), True)
            return {"items": convs, "areas": areas, "rotations": rots, "usage": self.store.usage(),
                    "lastPublish": self.last_publish, "version": self.store.version(),
                    "defaults": self.store.defaults(), "oldFormat": self.store.needs_backup(),
                    "packs": packs, "authorMode": bool(self.settings.get("authorMode")),
                    "defaultPack": packs_mod.DEFAULT_PACK_ID}

    def pack(self, pack=None):
        """An older-style pack file (no sound files: see packs.export_zip for whole packs): the pack's conversations
        plus the drawn areas and rotations of the pack and the rotations its conversations are in (all of them for
        the whole set)."""
        convs, areas, rots = self.store.everything()
        pid = self.library.resolve(pack, create=False) if pack else None
        items = [for_plugin(clean(c, self.spec)) for c in convs if not pid or c.get("pack") == pid]
        if pid:
            ids = {c["id"] for c in items}
            rots = [r for r in rots if r.get("pack") == pid or any(
                m.get("type") == "conversation" and m.get("id") in ids for m in r.get("members") or [])]
            aids = {a for x in items + rots for a in area_refs(x)}
            areas = [a for a in areas if a.get("id") in aids or a.get("pack") == pid]
            for r in rots:
                r["members"] = [m for m in r.get("members") or [] if (m.get("type") == "conversation" and m.get("id") in ids)
                                or m.get("type") == "line" or (m.get("type") == "pack" and m.get("id") == pid)]
        out = {"contract": CONTRACT, "pack": pid or ""}
        good = []
        for a in areas:
            try:
                good.append(area_for_plugin(clean_area(a)))
            except ValidationError:
                pass
        if good:
            out["areas"] = good
        rr = []
        for r in rots:
            try:
                c = clean_rotation(r, self.spec)
                rr.append(dict(rotation_for_plugin(c), members=c["members"]))
            except ValidationError:
                pass
        if rr:
            out["rotations"] = rr
        out["conversations"] = items
        return out

    # ------------------------------------------------------------ the line library: the game's lines and the packs'
    def custom_item(self, rec, facts=None, lang=None):
        """A recorded line of a pack in the shape of a game line from the line database (so lists can show both),
        plus: tier, pack, packName, packOn, readOnly, custom, name, captions, the conversation step it makes ("step",
        exactly what recordings.step_for makes), and the address of its sound. `facts`: library.facts()."""
        lang = lang or self.settings.get("textLang") or "eng"
        facts = self.library.facts() if facts is None else facts
        p = facts.get(rec.get("pack")) or {}
        tier = rec.get("tier") or p.get("tier") or "yours"
        return {"id": rec["id"], "voice": rec["voice"], "key": rec["lineKey"],
                "speaker": self.who_says(rec, rec=rec), "person": rec.get("person") or "",
                "text": recordings_mod.caption_for(rec, lang), "source": "custom",
                "category": "Original Pack line" if tier == "cdbanter" else "Your line", "scene": "", "dlc": False,
                "durMs": int(rec.get("durationMs") or 0), "langs": [], "group": "main", "bridge": rec["speaker"],
                "kinds": [], "tier": tier, "tierName": packs_mod.TIER_NAMES.get(tier, tier), "pack": rec.get("pack"),
                "noSound": not recordings_mod.has_sound(rec),
                "packName": p.get("name", ""), "packOn": bool(p.get("on", True)),
                "readOnly": bool(p.get("readOnly", False)), "custom": True,
                "name": rec.get("name", ""), "captions": dict(rec.get("captions") or {}),
                "step": recordings_mod.step_for(rec, lang), "sound": f"/api/recordings/{rec['id']}/sound"}

    @staticmethod
    def game_item(d):
        """A game line from the line database with the same extra fields as custom_item."""
        return dict(d, tier="game", tierName="Game", pack="", packName="", custom=False,
                    step={"speaker": d.get("bridge") or "controlled", "lineKey": d["key"], "voice": d["voice"],
                          "pauseBeforeMs": recordings_mod.PAUSE_BEFORE_MS, "durationMs": d.get("durMs") or 0},
                    sound=f"/api/audio/{d['id']}")

    def custom_lines(self, q, tiers):
        """The recorded lines of the packs that fit the filters of /api/lines, as the list shows them."""
        recs, facts = self._custom_matches(q, tiers)
        lang = self.settings.get("textLang") or "eng"
        return [self.custom_item(r, facts, lang) for r in recs]

    def _custom_matches(self, q, tiers):
        """(the recorded lines that fit the filters of /api/lines, in the list's order; library.facts()). The lines are
        the library's kept ones, only to be read: a page of the list is made into items (custom_item), not every line
        on every search (web tool 0.4.0)."""
        words = [w for w in re.findall(r"\w+", (q.get("q") or "").lower())]
        voices = [v for v in str(q.get("voice") or "").split(",") if v and v != "*"]
        speaker = q.get("speaker") or ""
        facts = self.library.facts()
        out = []
        for rec in self._all_lines():
            if rec.get("tier") not in tiers:
                continue
            if q.get("pack") and rec.get("pack") != q["pack"]:
                continue
            if speaker and rec.get("speaker") != speaker:
                continue
            if voices and rec.get("voice") not in voices and "unique_" + rec.get("speaker", "").lower() not in voices:
                continue
            if q.get("group") and q["group"] != "main":
                continue
            if q.get("kind") not in (None, "") or q.get("scene"):
                continue
            if q.get("source") and q["source"] != "custom":
                continue
            caps = rec.get("captions") or {}
            if q.get("lang") and q["lang"] not in caps:
                continue
            if q.get("hasText") in ("1", "true") and not any(caps.values()):
                continue
            if q.get("hasText") in ("0", "false") and any(caps.values()):
                continue
            if words:
                hay = " ".join([rec.get("name", ""), rec.get("lineKey", ""), rec.get("id", "")] + list(caps.values())).lower()
                hay_words = re.findall(r"\w+", hay)
                if not all(any(h.startswith(w) for h in hay_words) or w in hay for w in words):
                    continue
            out.append(rec)
        # the same order custom_item's fields give
        dur = lambda r: int(r.get("durationMs") or 0)  # noqa: E731
        sort = q.get("sort")
        if sort == "shortest":
            out.sort(key=lambda r: (dur(r), r["id"]))
        elif sort == "longest":
            out.sort(key=lambda r: (-dur(r), r["id"]))
        elif sort == "id":
            out.sort(key=lambda r: r["lineKey"])
        else:
            out.sort(key=lambda r: (self._tier_of(r, facts) != "cdbanter", r["speaker"], r.get("name", "").lower()))
        return out, facts

    @staticmethod
    def _tier_of(rec, facts):
        return rec.get("tier") or (facts.get(rec.get("pack")) or {}).get("tier") or "yours"

    def search_lines(self, q):
        """/api/lines. Without `tier`: the game's lines only, as always. With `tier` (game, cdbanter, yours, several
        with commas, or all): the recorded lines of the packs first (they are few), then the game's lines; one
        `total`, and `counts` per tier. Every item has tier, pack, custom and the step it makes. `baseGameOnly` (1 or
        true): the game lines only in the expansion "Charting the Unknown" are left out, from the counts too (CONTRACT.md
        6p); custom lines never need it."""
        offset = max(0, int(q.get("offset", 0) or 0))
        limit = max(1, min(int(q.get("limit", 100) or 100), 500))
        tiers_q = q.get("tier")

        def game(off, lim):
            voice = q.get("voice")
            if q.get("speaker") and not voice:
                voice = ",".join(s["voice"] for s in self.db.meta()["speakers"] if s["bridge"] == q["speaker"]) or "-"
            return self.db.search(q=q.get("q", ""), voice=voice, group=q.get("group"),
                                  kind=q.get("kind"), scene=q.get("scene"),
                                  source=None if q.get("source") == "custom" else q.get("source"),
                                  lang=q.get("lang"), has_text=q.get("hasText"), sort=q.get("sort"),
                                  offset=off, limit=lim, base_only=q.get("baseGameOnly") in ("1", "true"))
        if not tiers_q:
            res = game(offset, limit)
            res["items"] = [self.game_item(d) for d in res["items"]]
            return res
        tiers = set(packs_mod.TIERS) if tiers_q == "all" else {t for t in tiers_q.split(",") if t in packs_mod.TIERS}
        custom, facts = self._custom_matches(q, tiers) if tiers & {"cdbanter", "yours"} else ([], None)
        lang = self.settings.get("textLang") or "eng"
        items = [self.custom_item(r, facts, lang) for r in custom[offset:offset + limit]]
        tier_of = [self._tier_of(r, facts) for r in custom]
        counts = {"game": 0, "cdbanter": tier_of.count("cdbanter"), "yours": tier_of.count("yours")}
        missing = ""
        if "game" in tiers and q.get("source") != "custom":
            try:
                want = limit - len(items)
                res = game(max(0, offset - len(custom)), max(1, want))
                counts["game"] = res["total"]
                if want > 0:
                    items += [self.game_item(d) for d in res["items"]]
            except NoDatabase as ex:
                missing = str(ex)
        out = {"total": sum(counts.values()), "offset": offset, "items": items, "counts": counts}
        if missing:
            out["gameLinesMissing"] = missing
        return out

    def custom_by_key(self, line_key):
        rec = self.recordings.store.by_line_key(line_key)
        return self.custom_item(rec) if rec else None

    # ------------------------------------------------------------ where a line is used; a line as a dialogue of its own
    def line_member(self, line):
        """A line as the page or a script names it -> the rotation member it is ({"type": "line", ...}), plus the custom
        line itself (None for a game line). `line`: {"lineKey", "custom": true} for a custom line of a pack, or
        {"voice", "lineKey"[, "speaker"]} for a game line."""
        line = line if isinstance(line, dict) else {}
        key = str(line.get("lineKey") or line.get("key") or "")
        if not key:
            raise ApiError(400, "Name the line (its line id).")
        if line.get("custom") or line.get("soundFormat") or str(line.get("voice") or "").startswith("cdb_"):
            rec = self.recordings.store.by_line_key(key)
            if not rec:
                raise ApiError(404, "This custom line no longer exists.")
            return {"type": "line", "lineKey": key, "custom": True}, rec
        voice = str(line.get("voice") or "")
        speaker = str(line.get("speaker") or "")
        try:
            d = self.db.find(voice, key) if voice else None
            if d is None and speaker:
                d = self.db.find_for_speaker(speaker, key)
        except NoDatabase:
            d = None
        if d is None and not voice:
            raise ApiError(404, "No such line.")
        if d is not None:
            voice, speaker = d["voice"], speaker or d.get("bridge") or "controlled"
        return {"type": "line", "speaker": speaker or "controlled", "voice": voice, "lineKey": key}, None

    def line_used_in(self, line):
        """Where one line is used: the conversations that say it, the rotations it is in by itself, and the rotations
        it plays in as part of its whole pack (custom lines only). A line never plays on its own: "used" is False when
        it is in none of them. Each entry is {"id", "name", "pack"}."""
        member, rec = self.line_member(line)
        key = member_key(member)
        convs, _areas, rots = self.store.everything()
        use = self.store.usage()
        by_c = {c["id"]: c for c in convs}
        by_r = {r["id"]: r for r in rots}
        short = lambda x: {"id": x.get("id"), "name": x.get("name"), "pack": x.get("pack")}  # noqa: E731
        out = {"key": key,
               "conversations": [short(by_c[i]) for i in use["lineSteps"].get(key, []) if i in by_c],
               "rotations": [short(by_r[i]) for i in use["lineIn"].get(key, []) if i in by_r],
               "viaPack": [short(by_r[i]) for i in use["packIn"].get((rec or {}).get("pack"), []) if i in by_r]
               if rec else [],
               "pack": (rec or {}).get("pack") or ""}
        out["used"] = bool(out["conversations"] or out["rotations"] or out["viaPack"])
        return out

    def remark_from_line(self, line, pack=None, name=None, rotation=None):
        """A dialogue with just this line ("Make it a dialogue of its own"), in the line's own pack when that may be
        changed (else in "My lines"), or in `pack`. It starts only by hand until its start is picked in the editor.
        `rotation`: a rotation the line is in by itself. The dialogue then goes into that rotation's pack and takes the
        line's place there: same position, same conditions of its own, same priority (now the dialogue's)."""
        member, rec = self.line_member(line)
        rot = at = None
        if rotation:
            rot = next((r for r in self.store.rotations() if r["id"] == rotation), None)
            if rot is None:
                raise ApiError(404, "This rotation no longer exists.")
            if not self.library.writable(rot.get("pack") or ""):
                raise ReadOnlyError(packs_mod.READ_ONLY_MSG)
            at = next((i for i, m in enumerate(rot.get("members") or []) if member_key(m) == member_key(member)), None)
            if at is None:
                raise ApiError(404, "This line is not in the rotation any more.")
            old = rot["members"][at]
            member = dict(member, speaker=old.get("speaker") or member.get("speaker"))
            pack = rot["pack"]
        lang = self.settings.get("textLang") or "eng"
        if rec:
            st = recordings_mod.step_for(rec, lang)
            step = {k: st[k] for k in ("speaker", "lineKey", "voice", "durationMs", "soundFormat")}
            text = st["text"] or rec.get("name") or rec["lineKey"]
            if not pack:
                pack = rec["pack"] if self.library.writable(rec.get("pack") or "") else packs_mod.DEFAULT_PACK_ID
        else:
            d = self.line_for_game(member["speaker"], member["lineKey"], member["voice"]) or {}
            step = {"speaker": member["speaker"], "lineKey": member["lineKey"], "voice": member["voice"],
                    "durationMs": d.get("durationMs", 0)}
            text = d.get("text") or member["lineKey"]
        step["pauseBeforeMs"] = 0
        if not name:
            name = f"{self.who_says(step, rec=rec)}: {text}"
            name = name if len(name) <= 80 else name[:79] + "…"
        p = self.library.get(self.library.resolve(pack, create=False)) if pack else None
        if p is not None and not self.library.writable(p):
            raise ReadOnlyError(packs_mod.READ_ONLY_MSG)
        c = self.store.create(dict({"name": name, "pack": pack or "", "steps": [step]},
                                   **({"priority": old["priority"]} if rot and old.get("priority") else {})))
        if rot:
            new = dict({"type": "conversation", "id": c["id"]}, **({"when": old["when"]} if old.get("when") else {}))
            self.store.set_members(rot["id"], rot["members"][:at] + [new] + rot["members"][at + 1:])
        return {"item": c, "publish": self.publish()}

    # ------------------------------------------------------------ packs
    def packs_info(self):
        """The packs, with the rotations each is in as a whole and how often each plays a line only in the expansion
        ("expansionUses"; "expansion": {count, swaps} of the packs you may change, CONTRACT.md 6p)."""
        with self.library.pinned():
            out = self.library.listing()
            use = self.store.usage()["packIn"]
            rnames = {r["id"]: r["name"] for r in self.store.rotations()}
            exp = self.expansion.listing(summary=True)
            for p in out["packs"]:
                p["inRotations"] = [{"id": rid, "name": rnames.get(rid, rid)} for rid in use.get(p["id"], [])]
                p["expansionUses"] = exp["byPack"].get(p["id"], 0)
            out["expansion"] = {"count": exp["count"], "swaps": exp["swaps"]}
            out["migration"] = self.library.state().get("migrated")
            return out

    def delete_pack(self, pid, force=False):
        p = self.library.get(pid)
        if not p:
            raise ApiError(404, "This pack no longer exists.")
        if not self.library.writable(p):
            raise ReadOnlyError(packs_mod.READ_ONLY_MSG)
        if pid == packs_mod.DEFAULT_PACK_ID and p["tier"] == "yours":
            raise ApiError(400, "“My lines” is where new things go, so it cannot be deleted. Empty it instead.")
        counts = {k: len(p[k]) for k in ("lines", "conversations", "areas", "rotations", "cutscenes")}
        used = self.store.usage()["packIn"].get(pid, [])
        if (any(counts.values()) or used) and not force:
            raise ApiError(409, f"The pack “{p['name']}” holds {counts['lines']} lines, {counts['conversations']} "
                                f"dialogues, {counts['rotations']} rotations and {counts['areas']} drawn areas"
                                + (f", and changes to {counts['cutscenes']} of the game's cutscenes" if counts["cutscenes"] else "")
                                + (f", and is in {len(used)} rotation(s)" if used else "") + ". Delete it anyway?",
                           {"counts": counts, "inRotations": used})
        self.store.drop_pack_members(pid)
        self.library.delete_pack(pid)
        return {"deleted": pid, "publish": self.publish()}

    def import_pack(self, source, mode=None, tier="yours", dry_run=False):
        try:
            rep_ = self.library.import_pack(source, self.spec, mode=mode or None, tier=tier or "yours", dry_run=dry_run)
        except packs_mod.PackError as ex:
            raise ApiError(400, str(ex))
        if rep_.get("imported"):
            rep_["publish"] = self.publish()
        return rep_

    def map_info(self):
        out = mapdata.load(os.path.join(self.data_dir, "map"))
        if not out.get("ok"):
            # the first start draws the map in the background (firststart.py): say so, or offer to draw it
            note = self.setup.map_note()
            if note:
                out["message"] = note
            elif out.get("missing"):
                out["message"] = ("It is drawn once from the game files, in about five minutes: press “Draw the map”, "
                                  "then “Look again” when it is done.")
            out["drawing"] = self.setup.running()
            out["canDraw"] = bool(out.get("missing")) and not self.setup.running()
        return out

    def game_status(self):
        """state.json plus what the page shows next to it: the playthrough's memory, the player's own
        settings and the names of the places the player is in. Fields a contract 1 plugin does not
        write are simply null."""
        st = self.bridge.status()
        state = st.get("state") or {}
        # the game file must be in the version the plugin reads; fix it when the plugin changed
        wc = self.bridge.written_contract()
        if st.get("contract") in (1, 2) and wc is not None and wc != st["contract"] \
                and self.settings.get("autoSaveToGame", True):
            self.publish()
        # ... and when the plugin's knowledge of branches and variables changed since the last save (CONTRACT.md 6k):
        # a dialogue left out for an older plugin goes in as soon as the game runs one that knows them
        elif self.settings.get("autoSaveToGame", True) and (
                (self._pub_branching is not None and self._pub_branching != self.branching_ok())
                or (self._pub_branching is None and self.any_branching())):
            self.publish()
        st["autoPlay"] = st.get("contract") == 2
        st["now"] = state.get("now") if isinstance(state.get("now"), dict) else None
        st["playthrough"] = state.get("playthrough") if isinstance(state.get("playthrough"), dict) else None
        st["settings"] = state.get("settings") if isinstance(state.get("settings"), dict) else None
        st["waiting"] = [w for w in state.get("waiting") or [] if isinstance(w, dict)] \
            if isinstance(state.get("waiting"), list) else []
        st["recent"] = [r for r in state.get("recent") or [] if isinstance(r, dict)] \
            if isinstance(state.get("recent"), list) else []
        st["heard"] = self.heard_lines(state.get("heard"))        # what people just said (CONTRACT.md 6s)
        # the game's scenes that ran in this session, newest first (CONTRACT.md 6t)
        # and the cutscenes that ended in it (6u)
        for name in ("scenesSeen", "cutscenesSeen"):
            seen = state.get(name)
            st[name] = [x for x in seen if isinstance(x, dict) and isinstance(x.get("key"), str)] if isinstance(seen, list) else []
        st["pluginSettings"] = self.bridge.plugin_settings()
        st["memories"] = self.bridge.memory_files()
        pt = st["playthrough"] or {}
        st["memory"] = self.bridge.memory(pt.get("id"), pt.get("clock")) if pt.get("id") else None
        for e in (st["memory"] or {}).get("played") or []:
            e["name"] = self.last_names.get(e.get("id"))     # members of rotations are written under ids of their own
        # what the plugin expects to play next (state.json now.comingUp, plugin 0.7.1 and later): soonest first; an
        # entry without a known time ("when you enter …") goes last. Missing or broken: an empty list.
        # the rule holding every automatic start back right now (plugin 0.7.2), and the game's time and weather
        # (now.time, now.weather: null while not known right now; CONTRACT.md 6c) and the body temperature of the
        # character being played (now.temperature, plugin 0.7.4; CONTRACT.md 6d) are in "now" as the plugin wrote them
        hb = (st["now"] or {}).get("heldBack")
        st["heldBack"] = hb if isinstance(hb, str) and hb else None
        cu = (st["now"] or {}).get("comingUp")
        st["comingUp"] = [dict(e) for e in cu if isinstance(e, dict) and e.get("id")] if isinstance(cu, list) else []
        st["comingUp"].sort(key=lambda e: e["inSeconds"] if isinstance(e.get("inSeconds"), (int, float))
                            and not isinstance(e.get("inSeconds"), bool) else float("inf"))
        for e in st["recent"] + st["waiting"] + st["comingUp"]:
            if not e.get("name"):
                e["name"] = self.last_names.get(e.get("id"))
        st["places"] = []
        regions = (st["now"] or {}).get("regions")
        if isinstance(regions, list) and regions:
            try:
                names = self.catalog.resolve({"region": regions})["region"]
                st["places"] = [names.get(str(k)) or {"key": k, "label": f"place {k}", "kind": ""} for k in regions]
            except NoCatalog:
                st["places"] = [{"key": k, "label": f"place {k}", "kind": ""} for k in regions]
        return st

    def build_catalog(self):
        with self._build_lock:
            try:
                meta = catalog_mod.build(self.catalog.path, settings_mod.story_path(self.settings),
                                         settings_mod.places_path(self.settings), log=lambda *a: None)
            except (NoCatalog, OSError, ValueError, KeyError) as ex:
                raise ApiError(400, f"The catalogue could not be built: {ex}")
            return {"ok": True, "counts": meta["counts"], "catalog": self.catalog.info()}

    def check(self, conv):
        """Errors (would not save) and warnings (saves, but probably not what you meant)."""
        with self.library.pinned():
            return self._check(conv)

    def _check(self, conv):
        errors = {}
        try:
            c = clean(dict(conv or {}, id=(conv or {}).get("id") or "x"), self.spec)
        except ValidationError as ex:
            return {"errors": ex.errors, "warnings": []}
        warnings = []
        try:
            warnings = self.catalog.warnings(c)
        except NoCatalog:
            pass
        convs, _areas, rots = self.store.everything()
        others = [x for x in convs if x.get("id") != c.get("id")] + [c]
        index = variable_index(others, rots)
        changed = {n for n, e in index.items() if e["set"]}
        warnings += branch_warnings(c, self.spec, changed, {x.get("id") for x in others})
        warnings += heard_warnings(c, [r for r in rots if self._in_rotation(c, r)])
        for i, t in enumerate(conv_triggers(c)):
            never = self.heard_fit(t)["never"]
            if never:           # "fit": the page shows it at the types themselves
                warnings.append({"field": f"extraTriggers.{i - 1}.remarks" if i else "trigger.remarks", "fit": True, "message": never})
        # a line only in the expansion (CONTRACT.md 6p): a note on that line ("expansion": the page shows it as the badge)
        for u in expansion_mod.uses_of([c], [], self.needs_expansion):
            warnings.append({"field": u["path"], "expansion": True, "lineKey": u["lineKey"],
                             "message": f"{expansion_mod.position_words('conversation', u['path']).capitalize()}: "
                                        + expansion_mod.EXPLAIN})
        return {"errors": errors, "warnings": warnings}

    @staticmethod
    def _in_rotation(conv, rot):
        return any(m.get("type") == "conversation" and m.get("id") == conv.get("id")
                   or m.get("type") == "pack" and m.get("id") == conv.get("pack")
                   for m in rot.get("members") or [] if isinstance(m, dict))

    def needs(self, conv):
        tdef = next((t for t in self.triggers if t["kind"] == conv["trigger"]["kind"]), None)
        return needs_word(tdef, conv["trigger"]) if tdef else ""

    def needs_all(self, conv):
        """Every supports word a dialogue's starts need (CONTRACT.md 6n)."""
        trigs = conv_triggers(conv)
        out = []
        for t in trigs:
            tdef = next((x for x in self.triggers if x["kind"] == t.get("kind")), None)
            w = needs_word(tdef, t) if tdef else ""
            if w and w not in out:
                out.append(w)
            if t.get("kind") == "line_heard" and any(r in STORY_TYPES for r in t.get("remarks") or []):
                out.append("trigger:line_heard:story")
        if len(trigs) > 1 and "multi_trigger" not in out:
            out.append("multi_trigger")
        return out

    def info(self):
        db_ok, db_msg, stats = True, "", None
        try:
            stats, remarks = self.db.meta()["stats"], self.db.remark_types(self.remark_options())
        except NoDatabase as ex:
            db_ok, db_msg, remarks = False, str(ex), {}
        a_ok, a_msg = self.audio.available()
        return dict(version=VERSION, database=dict(ok=db_ok, message=db_msg, stats=stats),
                    audio=dict(ok=a_ok, message=a_msg), settings=self.settings,
                    bridgeFolder=settings_mod.bridge_dir(self.settings), triggers=self.triggers,
                    triggerGroups=self.spec.get("triggerGroups", []), conditionGroups=self.spec.get("conditionGroups", []),
                    conditions=self.spec["conditions"], gameSettings=self.spec["gameSettings"],
                    weatherKinds=self.spec["weatherKinds"], dayPhases=self.spec["dayPhases"],
                    temperatureStages=self.spec["temperatureStages"], remarkTypes=remarks,
                    catalog=self.catalog.info(), storyPath=settings_mod.story_path(self.settings),
                    placesPath=settings_mod.places_path(self.settings),
                    actions=ACTIONS, lastPublish=self.last_publish, packsFolder=self.library.mod_root)

    def setup_route(self, method, path, body):
        """The first-start page: GET /api/setup (how far it got), POST /api/setup/start (again, after a failure),
        POST /api/setup/game-dir {"path"} (the game folder the player picked), POST /api/setup/browse (Windows' folder
        picker), POST /api/setup/map (draw the map now)."""
        b = body or {}
        if method == "GET" and path == "/api/setup":
            return self.setup.status()
        if method == "POST" and path in ("/api/setup/start", "/api/setup/map"):
            return self.setup.start()
        if method == "POST" and path == "/api/setup/game-dir":
            folder, why = self.setup.set_game_dir(b.get("path"))
            if why:
                raise ApiError(400, why)
            return self.setup.start()
        if method == "POST" and path == "/api/setup/browse":
            try:
                return {"path": firststart.browse_folder(b.get("start") or self.settings.get("gameDir") or "")}
            except (OSError, ValueError, firststart.subprocess.SubprocessError) as ex:
                raise ApiError(500, f"Windows' folder picker could not be opened ({ex}). Type the folder instead.")
        raise ApiError(404, f"Unknown address: {method} {path}")

    def sound_route(self, method, path):
        """The sound program (soundtool.py): GET /api/sound-tool (is it there, does it work, what the guide shows), POST
        /api/sound-tool/open-folder (the folder it goes in, in Windows' Explorer on the PC the Studio runs on)."""
        if method == "GET" and path == "/api/sound-tool":
            return self.sound.status()
        if method == "POST" and path == "/api/sound-tool/open-folder":
            try:
                return {"folder": self.sound.open_folder()}
            except (OSError, AttributeError) as ex:
                raise ApiError(500, f"The folder could not be opened ({ex}). Open it yourself: {self.sound.folder}")
        raise ApiError(404, f"Unknown address: {method} {path}")

    # ------------------------------------------------------------ routing
    def route(self, method, path, query, body):
        before = self.store.version() if method != "GET" else None
        if method == "GET":
            # a GET only reads: the packs' folders are looked at once for the whole answer (web tool 0.4.0)
            with self.library.pinned():
                out = self._route(method, path, query, body)
        else:
            out = self._route(method, path, query, body)
        # A call that changed the pack files (dialogues, rotations, drawn areas, packs, custom lines all live there)
        # says the packs' version before and after it. The page takes the new one as its own only when the one before
        # is the one it knows, so its own changes are not taken for changes made outside it, and a change made outside
        # it (a script) in between is still noticed. A call that changed nothing says nothing (web tool 0.7.5; before,
        # every dialogue call, even the check run when a dialogue opens, handed the page the current version, so a
        # change made by a script was never noticed).
        if method != "GET" and isinstance(out, dict):
            after = self.store.version()
            if after != before:
                out["convVersion"], out["convVersionBefore"] = after, before
            if path.startswith("/api/conversations") or path == "/api/defaults":
                out["version"] = after           # what scripts read
            if path.startswith("/api/conversations") and path != "/api/conversations/check" and "usage" not in out:
                out["usage"] = self.store.usage()   # where each line is used changes with the conversations
        return out

    def _route(self, method, path, query, body):
        q = {k: v[-1] for k, v in query.items()}
        m = None

        def match(pattern):
            nonlocal m
            m = re.fullmatch(pattern, path)
            return m

        if method == "GET" and path == "/api/info":
            return self.info()
        # ------------------------------------------------ the sound program (soundtool.py)
        if path.startswith("/api/sound-tool"):
            return self.sound_route(method, path)
        # ------------------------------------------------ the first start (firststart.py)
        if path.startswith("/api/setup"):
            return self.setup_route(method, path, body)
        # ------------------------------------------------ the owner's own recordings
        if path == "/api/recordings/install-status" and method == "GET":
            return self.recording_install_status()
        if method == "POST" and match(r"/api/recordings/(rec_[0-9a-f]{8,16})/move"):
            try:
                rec = self.recordings.store.move(m.group(1), (body or {}).get("pack"))
            except recordings_mod.NotFound as ex:
                raise ApiError(404, str(ex))
            except recordings_mod.RecordingError as ex:
                raise ApiError(400, str(ex))
            return {"item": self.recordings.item(rec), "publish": self.publish()}
        if method == "DELETE" and match(r"/api/recordings/(rec_[0-9a-f]{8,16})"):
            return self.delete_recording(m.group(1), force=q.get("force") == "1")
        if method == "GET" and path == "/api/outlaws":
            return self.outlaws.listing(self.voice)
        if method == "PUT" and match(r"/api/outlaws/([0-9]+)"):
            return self.outlaws.save(m.group(1), body)
        if method == "POST" and match(r"/api/outlaws/([0-9]+)/dialogues"):
            return self.outlaws.create_dialogue(m.group(1), body)
        if method == "POST" and match(r"/api/outlaws/([0-9]+)/link"):
            return self.outlaws.link_dialogue(m.group(1), body)
        if method == "POST" and match(r"/api/outlaws/([0-9]+)/reviewed"):
            return self.outlaws.set_reviewed(m.group(1), body)
        if method == "POST" and match(r"/api/outlaws/([0-9]+)/publish"):
            return self.outlaws.publish_script(m.group(1), body)
        if method == "POST" and match(r"/api/outlaws/([0-9]+)/unpublish"):
            return self.outlaws.unpublish_script(m.group(1), body)
        if self.voice.handles(path):
            return self.voice.route(method, path, query, body)
        if self.stage.handles(path):          # the 3D stage of a cutscene (stage.py, CONTRACT.md 6z)
            return self.stage.route(method, path, q, body)
        if self.cutscenes.handles(path):      # changes to the game's cutscenes (cutscenes.py, CONTRACT.md 6y)
            return self.cutscenes.route(method, path, q, body)
        if self.expansion.handles(path):      # the expansion's lines and their swaps (expansion.py, CONTRACT.md 6p)
            return self.expansion.route(method, path, q, body)
        if self.recordings.handles(path):
            out = self.recordings.route(method, path, query, body)
            if method == "POST" and path == "/api/recordings/install" and isinstance(out, dict):
                # "Install into the game" also writes the plugin's list of dialogues (conversations.json) into the game's
                # exchange folder: a new Studio has never saved anything, so the plugin would have nothing to play
                out["publish"] = self.publish(force=True)
                if not out["publish"].get("ok"):
                    out["message"] = (out.get("message") or "") + " The dialogues were not saved for the game: " + \
                        str(out["publish"].get("message") or "")
            if method == "PUT" and re.fullmatch(r"/api/recordings/rec_[0-9a-f]{8,16}", path) \
                    and any(has_recording(c) for c in self.store.all()):
                if "speaker" in (body or {}):   # its steps are said by the new speaker too
                    rec = self.recordings.store.get(out["id"])
                    self.store.respeak_recording(rec["lineKey"], rec["speaker"], rec["voice"])
                self.publish()   # its speaker or caption is written into the conversations for the game
            return out
        if method == "GET" and path == "/api/meta":
            return self.db.meta()
        if method == "POST" and path == "/api/heard-fit":
            return self.heard_fit((body or {}).get("trigger"))
        if method == "GET" and path == "/api/lines":
            return self.search_lines(q)
        if method == "GET" and path == "/api/lines/used-in":
            return self.line_used_in({"lineKey": q.get("lineKey"), "voice": q.get("voice"), "speaker": q.get("speaker"),
                                      "custom": q.get("custom") in ("1", "true")})
        if method == "GET" and match(r"/api/lines/custom/([a-z0-9]{1,40})"):
            d = self.custom_by_key(m.group(1))
            if not d:
                raise ApiError(404, "No such line.")
            return d
        if method == "GET" and match(r"/api/lines/(\d+)"):
            d = self.db.line(int(m.group(1)))
            if not d:
                raise ApiError(404, "No such line.")
            return d
        if method == "POST" and path == "/api/resolve":
            out = []
            for it in (body or {}).get("items", [])[:500]:
                d = None
                if it.get("soundFormat") or str(it.get("voice") or "").startswith("cdb_"):
                    out.append(self.custom_by_key(str(it.get("key") or it.get("lineKey") or "")))
                    continue
                if it.get("any"):      # by its id alone, whoever says it (CONTRACT.md 6s)
                    out.append(self.db.find_key(str(it.get("key") or "")))
                    continue
                if it.get("voice"):
                    d = self.db.find(it["voice"], it.get("key", ""))
                if d is None and it.get("speaker"):
                    d = self.db.find_for_speaker(it["speaker"], it.get("key", ""))
                out.append(d)
            return {"items": out}
        if method == "GET" and path == "/api/scenes":
            return {"items": self.db.scenes(q.get("q", ""), int(q.get("limit", 30)))}
        if method == "GET" and path == "/api/conversations":
            # the rotation members that play first in every round, also before anything is saved in this session (and
            # fresh in the last save's report, which the page reads them from afterwards)
            notes = self.row_notes()
            if self.last_publish is not None:
                self.last_publish.update(notes)
            return dict(self.everything(), **notes)
        if method == "GET" and path == "/api/conversations/version":
            return {"version": self.store.version()}
        if method == "POST" and path == "/api/conversations":
            c = self.store.create(body or {})
            return {"item": c, "publish": self.publish()}
        if method == "POST" and path == "/api/conversations/from-line":
            b = body or {}
            d = self.remark_from_line(b.get("line"), b.get("pack") or None, b.get("name") or None, b.get("rotation") or None)
            return dict(self.everything(), **d) if b.get("rotation") else d
        if method == "POST" and path == "/api/conversations/publish":
            return {"publish": self.publish(force=True)}
        if method == "POST" and path == "/api/conversations/check":
            return self.check(body or {})
        if method == "POST" and path == "/api/conversations/bulk":
            b = body or {}
            n = self.store.bulk(b.get("ids") or [], b.get("action"), b.get("value"))
            # everything the page shows, with the packs: "Move to pack…" may have made a new pack (web tool 0.7.5)
            return dict(self.everything(), changed=n, publish=self.publish() if n else self.last_publish)
        if method == "POST" and path == "/api/conversations/import":
            b = body or {}
            items = b.get("conversations") if isinstance(b.get("conversations"), list) else []
            lists = {k: b[k] if isinstance(b.get(k), list) else None for k in ("areas", "rotations")}
            rep_ = self.store.import_many(items, dry_run=bool(b.get("dryRun")), **lists)
            changed = rep_["added"] or rep_["changed"] or any(rep_[k] for k in ("areasAdded", "areasChanged",
                                                                                "rotationsAdded", "rotationsChanged"))
            if changed and not rep_["dryRun"]:
                rep_["publish"] = self.publish()
            return rep_
        if method == "GET" and path == "/api/conversations/export":
            return self.pack(q.get("pack"))
        # ------------------------------------------------ packs
        if path == "/api/packs" and method == "GET":
            return self.packs_info()
        if path == "/api/packs" and method == "POST":
            b = body or {}
            try:
                p = self.library.create_pack(b.get("name"), tier=b.get("tier") or "yours", author=b.get("author", ""),
                                             description=b.get("description", ""))
            except packs_mod.PackError as ex:
                raise ApiError(400, str(ex))
            return {"item": self.library.summary(p), "packs": self.packs_info()}
        if path == "/api/packs/import-folder" and method == "POST":
            b = body or {}
            folder = str(b.get("folder") or "").strip().strip('"')
            if not folder or not os.path.exists(folder):
                raise ApiError(400, "That folder (or .zip file) was not found.")
            return self.import_pack(folder, b.get("mode"), b.get("tier") or "yours", bool(b.get("dryRun")))
        if match(r"/api/packs/([a-z0-9][a-z0-9_]{0,39})"):
            pid = m.group(1)
            if method == "GET":
                p = self.library.get(pid)
                if not p:
                    raise ApiError(404, "This pack no longer exists.")
                facts = self.library.facts()
                return dict(self.library.summary(p), lines=[self.recordings.item(dict(x, pack=pid, tier=p["tier"]), facts)
                                                            for x in p["lines"]])
            if method == "PUT":
                b = body or {}
                try:
                    item = self.library.edit_pack(pid, b)
                except packs_mod.PackNotFound as ex:
                    raise ApiError(404, str(ex))
                except packs_mod.PackError as ex:
                    raise ApiError(400, str(ex))
                return {"item": item, "publish": self.publish() if "on" in b else self.last_publish}
            if method == "DELETE":
                return self.delete_pack(pid, force=q.get("force") == "1")
        if match(r"/api/conversations/(c_[0-9a-zA-Z_]+)/copy") and method == "POST":
            c = self.store.copy_to(m.group(1), (body or {}).get("pack"))
            if not c:
                raise ApiError(404, "No such dialogue.")
            return {"item": c, "publish": self.publish()}
        if match(r"/api/rotations/(r_[0-9A-Za-z_]+)/copy") and method == "POST":
            r = self.store.copy_rotation_to(m.group(1), (body or {}).get("pack"))
            if not r:
                raise ApiError(404, "No such rotation.")
            return dict(self.everything(), item=r, publish=self.publish())
        if match(r"/api/rotations/(r_[0-9A-Za-z_]+)/members") and method == "POST":
            b = body or {}
            r = self.store.set_members(m.group(1), b.get("members"), b.get("add"), b.get("remove"))
            if r is None:
                raise ApiError(404, "No such rotation.")
            return dict(self.everything(), item=r, publish=self.publish())
        if path == "/api/conversations/rotation" and method == "POST":
            b = body or {}
            if b.get("newFrom"):
                r = self.store.rotation_from(b.get("ids") or [], b.get("name"))
                return dict(self.everything(), rotation=r, publish=self.publish())
            n = self.store.set_rotation(b.get("ids") or [], str(b.get("rotation") or ""))
            return dict(self.everything(), changed=n, publish=self.publish() if n else self.last_publish)
        # ------------------------------------------------ drawn areas
        if path == "/api/areas" and method == "GET":
            return {"items": self.store.areas(), "usage": self.store.usage()["areas"]}
        if path == "/api/areas" and method == "POST":
            a = self.store.create_area(body or {})
            return {"item": a, "publish": self.publish()}
        if path == "/api/areas/check" and method == "POST":
            try:
                clean_area(dict(body or {}, id="x"))
            except ValidationError as ex:
                return {"errors": ex.errors}
            return {"errors": {}}
        if match(r"/api/areas/(a_[0-9A-Za-z_]+)"):
            aid = m.group(1)
            if method == "PUT":
                a = self.store.update_area(aid, body or {})
                if not a:
                    raise ApiError(404, "No such area.")
                return {"item": a, "publish": self.publish()}
            if method == "DELETE":
                r = self.store.delete_area(aid, force=q.get("force") == "1")
                if r is None:
                    raise ApiError(404, "No such area.")
                if not r["deleted"]:
                    raise ApiError(409, "This area is used: " + ", ".join(u["name"] or u["id"] for u in r["usedBy"]) + ".",
                                   {"usedBy": r["usedBy"]})
                return dict(self.everything(), result=r, publish=self.publish())
        # ------------------------------------------------ rotations
        if path == "/api/rotations" and method == "POST":
            b = dict(body or {})
            members = b.pop("members", None) or []
            r = self.store.create_rotation(b, members=members)   # conversation ids, or members of any kind
            return dict(self.everything(), item=r, publish=self.publish())
        if path == "/api/rotations/check" and method == "POST":
            try:
                clean_rotation(dict(body or {}, id="x"), self.spec, self.store.known())
            except ValidationError as ex:
                return {"errors": ex.errors}
            return {"errors": {}}
        if match(r"/api/rotations/(r_[0-9A-Za-z_]+)(/order)?"):
            rid, order = m.group(1), m.group(2)
            if order and method == "POST":
                ids = self.store.order_rotation(rid, (body or {}).get("ids") or [])
                return dict(self.everything(), order=ids, publish=self.publish())
            if not order and method == "PUT":   # the rule only; members change through /members
                r = self.store.update_rotation(rid, {k: v for k, v in (body or {}).items() if k != "members"})
                if not r:
                    raise ApiError(404, "No such rotation.")
                return {"item": r, "publish": self.publish()}
            if not order and method == "DELETE":
                r = self.store.delete_rotation(rid, force=q.get("force") == "1")
                if r is None:
                    raise ApiError(404, "No such rotation.")
                if not r["deleted"]:
                    raise ApiError(409, "This rotation has members: " + ", ".join(u["name"] or u["id"] for u in r["usedBy"]) + ".",
                                   {"usedBy": r["usedBy"]})
                return dict(self.everything(), result=r, publish=self.publish())
        # ------------------------------------------------ the map
        if method == "GET" and path == "/api/map":
            return self.map_info()
        if self.places.handles(path):     # outlines of the game's places, "Where this can play"
            return self.places.route(method, path, body, self.store.areas())
        if path == "/api/defaults":
            if method == "GET":
                return {"defaults": self.store.defaults()}
            if method == "PUT":
                d = self.store.set_defaults(body or {})
                return {"defaults": d, "publish": self.publish()}
        if method == "GET" and path == "/api/catalog":
            return self.catalog.info()
        if method == "POST" and path == "/api/catalog/build":
            return self.build_catalog()
        if method == "GET" and path == "/api/catalog/search":
            t = q.get("type", "")
            if t not in catalog_mod.TYPES:
                raise ApiError(400, "Unknown kind of catalogue entry.")
            town = {"1": True, "0": False}.get(q.get("town", ""))
            return self.catalog.search(t, q.get("q", ""), limit=int(q.get("limit", 30) or 30),
                                       offset=int(q.get("offset", 0) or 0), story=q.get("story") == "1",
                                       town=town, quest=q.get("quest") or None,
                                       after_story=int(q["afterStory"]) if q.get("afterStory", "").isdigit() else None,
                                       quest_kinds=[k for k in q.get("questKinds", "").split(",") if k],
                                       shown=q.get("shown") == "1", parts=q.get("parts") == "1",
                                       scene_kinds=[k for k in q.get("sceneKinds", "").split(",") if k])
        if method == "GET" and path == "/api/catalog/details":
            t = q.get("type", "")
            if t not in catalog_mod.TYPES:
                raise ApiError(400, "Unknown kind of catalogue entry.")
            try:
                return self.catalog.details(t, q.get("key", ""))
            except LookupError as ex:
                raise ApiError(404, str(ex))
        if method == "GET" and path == "/api/catalog/bosses":
            return self.catalog.bosses()
        if method == "POST" and path == "/api/catalog/resolve":
            return self.catalog.resolve(body or {})
        if match(r"/api/conversations/(c_[0-9a-zA-Z_]+)(/duplicate)?"):
            cid, dup = m.group(1), m.group(2)
            if dup and method == "POST":
                c = self.store.duplicate(cid)
                if not c:
                    raise ApiError(404, "No such dialogue.")
                return {"item": c, "publish": self.publish()}
            if not dup and method == "GET":
                c = self.store.get(cid)
                if not c:
                    raise ApiError(404, "No such dialogue.")
                return {"item": c}
            if not dup and method == "PUT":
                c = self.store.update(cid, body or {})
                if not c:
                    raise ApiError(404, "No such dialogue.")
                return {"item": c, "publish": self.publish(), "warnings": self.check(c)["warnings"]}
            if not dup and method == "DELETE":
                if not self.store.delete(cid):
                    raise ApiError(404, "No such dialogue.")
                return {"ok": True, "publish": self.publish()}
        if method == "GET" and path == "/api/game":
            return self.game_status()
        if method == "GET" and path == "/api/game/memory":
            m = self.bridge.memory(q.get("id", ""))
            if not m:
                raise ApiError(404, "No memory file for that playthrough.")
            for e in m.get("played") or []:
                e["name"] = self.last_names.get(e.get("id"))
            return m
        if method == "POST" and path == "/api/game/request":
            b = dict(body or {})
            rec = None
            if b.get("action") == "say_line" and b.get("lineKey") and (b.get("soundFormat") or str(b.get("voice") or "").startswith("cdb_")):
                rec = self.game_lines().get(b["lineKey"])
                if not rec and b["lineKey"] in self.silent_line_keys():
                    raise ApiError(409, "This custom line has no voice yet, so the game has nothing to play.")
                if not rec:
                    raise ApiError(409, "This line is not in a switched-on pack, so the game cannot play it.")
                st = recordings_mod.step_for(rec, self.settings.get("textLang") or "eng")
                b.update(speaker=st["speaker"], voice=st["voice"], text=st["text"], durationMs=st["durationMs"],
                         soundFormat=st["soundFormat"])
            if b.get("action") == "say_line" and b.get("lineKey") and not rec:
                d = self.line_for_game(b.get("speaker"), b["lineKey"], b.get("voice"))
                if d:
                    for k, v in d.items():
                        b.setdefault(k, v)
            req, err = self.bridge.send(b.pop("action", ""), **b)
            if err:
                raise ApiError(409, err)
            return {"request": req}
        if path == "/api/settings":
            if method == "GET":
                return {"settings": self.settings, "bridgeFolder": settings_mod.bridge_dir(self.settings)}
            if method == "PUT":
                new, errors = settings_mod.validate(body or {})
                if errors:
                    raise ApiError(400, "Some settings are not valid.", errors)
                self.settings.update(new)
                settings_mod.save(self.data_dir, self.settings)
                more = {"publish": self.publish()} if "packsDir" in new or "authorMode" in new or "cutscenes" in new else {}
                return {**more, "settings": self.settings, "bridgeFolder": settings_mod.bridge_dir(self.settings),
                        "note": "The port change takes effect the next time the studio starts."
                        if "port" in new else ""}
        if method == "GET" and path == "/api/cache":
            n, size = self.audio.cache_size()
            return {"files": n, "bytes": size}
        if method == "POST" and path == "/api/cache/clear":
            return {"removed": self.audio.clear_cache()}
        raise ApiError(404, f"Unknown address: {method} {path}")


def has_recording(conv):
    """True when a conversation has a step that plays one of the owner's own recordings."""
    return any(isinstance(s, dict) and s.get("soundFormat") for s in iter_lines(conv.get("steps")))


def _lan_host_ok(host, port):
    """True when a Host header matches this port on localhost, this machine's hostname, or a private/LAN IP."""
    suffix = f":{port}"
    if host.endswith(suffix):
        name = host[:-len(suffix)]
    elif port == 80 and ":" not in host:
        name = host
    else:
        return False
    if name in ("127.0.0.1", "localhost"):
        return True
    try:
        local_name = socket.gethostname().lower()
    except OSError:
        local_name = ""
    if local_name and name in (local_name, f"{local_name}.local"):
        return True
    raw = name[1:-1] if name.startswith("[") and name.endswith("]") else name
    try:
        ip = ipaddress.ip_address(raw)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def make_handler(app, port_ref, lan=False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "CDBanterStudio/" + VERSION
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            if os.environ.get("CDB_STUDIO_LOG"):
                sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def _host_ok(self):
            host = (self.headers.get("Host") or "").lower()
            if lan:
                if not _lan_host_ok(host, port_ref[0]):
                    return False
                origin = self.headers.get("Origin")
                if origin and origin.lower() != f"http://{host}":
                    return False
                return True
            ok = {f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}"}
            if host not in ok:
                return False
            origin = self.headers.get("Origin")
            if origin and origin.lower() not in {f"http://{h}" for h in ok}:
                return False
            return True

        def _send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elif isinstance(body, bytes) and ctype.startswith("application/json"):
                ctype = "application/octet-stream"            # a pack of numbers for the 3D stage (stage.py)
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _error(self, status, message, errors=None):
            out = {"error": message, "errors": errors or {}}
            if soundtool.NEEDED in str(message):
                out["need"] = "soundTool"          # the page shows how to add it (web\\soundtool.js)
            self._send(status, out)

        def _same_site(self, path):
            """Other websites open in the browser must not be able to use the studio: the browser says where a request
            comes from (Sec-Fetch-Site; the page itself is "same-origin", an address typed in is "none"). Calls that
            spend ElevenLabs credits or touch its key must also carry the studio page's own header, which a form or an
            image on another website cannot send (and a script there could only send after asking, which the studio
            never allows)."""
            if path.startswith("/api/") and (self.headers.get("Sec-Fetch-Site") or "").lower() in ("cross-site", "same-site"):
                return False
            if (path == "/api/voice" or path.startswith(("/api/voice/", "/api/outlaws/"))) and self.command not in ("GET", "HEAD") \
                    and self.headers.get("X-CDBanter-Studio") != "1":
                return False
            return True

        def _handle(self, method):
            if not self._host_ok():
                return self._error(403, "This studio only answers on this computer's own address.")
            u = urlparse(self.path)
            path = u.path
            if not self._same_site(path):
                return self._error(403, "Only the studio's own page may do this.")
            try:
                if path.startswith("/map/") and method == "GET":
                    return self._map_file(path)
                if path.startswith("/api/audio/"):
                    return self._audio(path, parse_qs(u.query))
                if app.recordings.is_raw(path):   # the body is a sound file, not JSON
                    return app.recordings.serve_raw(self, method, path, parse_qs(u.query))
                if app.voice.is_raw(path):        # a take's sound
                    return app.voice.serve_raw(self, method, path, {k: v[-1] for k, v in parse_qs(u.query).items()})
                if app.stage.is_raw(path):        # an animation file
                    return self._own_animation(method, {k: v[-1] for k, v in parse_qs(u.query).items()})
                if re.fullmatch(r"/api/packs/([a-z0-9][a-z0-9_]{0,39})/export", path) or path == "/api/packs/import":
                    return self._packs_raw(method, path, {k: v[-1] for k, v in parse_qs(u.query).items()})
                if path.startswith("/api/"):
                    body = None
                    n = int(self.headers.get("Content-Length") or 0)
                    if n:
                        try:
                            body = json.loads(self.rfile.read(n).decode("utf-8"))
                        except ValueError:
                            return self._error(400, "The request body is not valid JSON.")
                    return self._send(200, app.route(method, path, parse_qs(u.query), body))
                if method in ("GET", "HEAD"):
                    return self._static(path)
                return self._error(405, "Not allowed.")
            except ApiError as ex:
                return self._error(ex.status, ex.message, ex.errors)
            except ReadOnlyError as ex:
                return self._error(403, str(ex))
            except packs_mod.PackNotFound as ex:
                return self._error(404, str(ex))
            except packs_mod.PackError as ex:
                return self._error(400, str(ex))
            except ValidationError as ex:
                return self._error(400, "Some fields need fixing.", ex.errors)
            except (NoDatabase, NoCatalog) as ex:
                return self._error(503, str(ex))
            except (ConnectionError, BrokenPipeError):
                return None
            except Exception as ex:  # keep the server alive, tell the page what broke
                traceback.print_exc()
                return self._error(500, f"Something went wrong in the studio: {ex}")

        def _own_animation(self, method, q):
            n = int(self.headers.get("Content-Length") or 0)
            if method != "POST" or n <= 0:
                return self._error(400, "Nothing was sent: pick an animation file.")
            if n > stage_mod.stageown.MAX_BYTES:
                return self._error(400, f"This file is larger than {stage_mod.stageown.MAX_BYTES >> 20} MB.")
            return self._send(200, app.stage.add_own(q.get("name"), self.rfile.read(n)))

        def _packs_raw(self, method, path, q):
            if path == "/api/packs/import" and method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0:
                    return self._error(400, "Nothing was sent: pick a pack's .zip file.")
                if n > packs_mod.MAX_TOTAL_BYTES:
                    return self._error(400, "This file is far too large to be a pack of spoken lines.")
                data = self.rfile.read(n)
                return self._send(200, app.import_pack(data, q.get("mode"), q.get("tier") or "yours",
                                                       q.get("dryRun") == "1"))
            m = re.fullmatch(r"/api/packs/([a-z0-9][a-z0-9_]{0,39})/export", path)
            if m and method == "GET":
                name, data = app.library.export_zip(m.group(1))
                return self._send(200, data, "application/zip",
                                  {"Content-Disposition": f'attachment; filename="{name}"'})
            return self._error(404, "Not found.")

        def _static(self, path):
            if path in ("/", "/index.html"):
                # a new Studio shows the first-start page until the line list and the catalogue are made (firststart.py)
                rel = "setup.html" if app.setup.needed() else "index.html"
            else:
                rel = path.lstrip("/")
            full = os.path.normpath(os.path.join(WEB, *rel.split("/")))
            if not full.startswith(os.path.normpath(WEB) + os.sep) or not os.path.isfile(full):
                return self._error(404, "Not found.")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)

        def _map_file(self, path):
            """The map's tiles and files from <data>/map (read only)."""
            root = os.path.normpath(os.path.join(app.data_dir, "map"))
            rel = path[len("/map/"):]
            full = os.path.normpath(os.path.join(root, *[p for p in rel.split("/") if p]))
            if not full.startswith(root + os.sep) or not os.path.isfile(full):
                return self._error(404, "Not found.")
            ctype = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                     ".json": "application/json; charset=utf-8"}.get(os.path.splitext(full)[1].lower(),
                                                                       "application/octet-stream")
            with open(full, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _audio(self, path, query):
            m = re.fullmatch(r"/api/audio/(\d+)", path)
            if not m:
                return self._error(404, "Not found.")
            lang = (query.get("lang") or [app.settings.get("voiceLang", "en")])[-1]
            a = app.db.audio(int(m.group(1)), lang)
            if not a:
                return self._error(404, "This line has no recording in that language.")
            try:
                wav = app.audio.wav(a)
            except AudioError as ex:
                return self._error(503, str(ex))
            size = os.path.getsize(wav)
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            status = 200
            if rng:
                mm = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
                if mm and (mm.group(1) or mm.group(2)):
                    if mm.group(1):
                        start = int(mm.group(1))
                        end = int(mm.group(2)) if mm.group(2) else size - 1
                    else:
                        start = max(0, size - int(mm.group(2)))
                    end = min(end, size - 1)
                    if start > end:
                        return self._send(416, b"", "audio/wav", {"Content-Range": f"bytes */{size}"})
                    status = 206
            with open(wav, "rb") as f:
                f.seek(start)
                data = f.read(end - start + 1)
            extra = {"Accept-Ranges": "bytes"}
            if status == 206:
                extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            self.send_response(status)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_GET(self):
            self._handle("GET")

        def do_HEAD(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._handle("PUT")

        def do_DELETE(self):
            self._handle("DELETE")

    return Handler


class StudioServer(ThreadingHTTPServer):
    """One studio per address. Python's servers ask for SO_REUSEADDR, and with that Windows lets a second program listen
    on the same address without a word: two studios then ran side by side, and the page talked to the older one. Asked for
    alone, the second start fails and main() opens the one that runs."""
    request_queue_size = 128      # connections that may wait: a page asks for some 30 files at once, and Windows refuses what is over (usual: 5)
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(app, port=0, lan=False):
    port_ref = [port]
    bind = "0.0.0.0" if lan else "127.0.0.1"
    srv = StudioServer((bind, port), make_handler(app, port_ref, lan=lan))
    port_ref[0] = srv.server_address[1]
    return srv


def _lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return None


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--db", help="line database (default: <data>/studio.db)")
    ap.add_argument("--catalog", help="game catalogue (default: <data>/catalog.db)")
    ap.add_argument("--port", type=int)
    ap.add_argument("--keys", help="folder for the service keys: translation, ElevenLabs (default: CDBanter Studio in %%APPDATA%%)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--lan", action="store_true", help="listen on the local network so other devices on your LAN can open the studio")
    ap.add_argument("--elevenlabs-url", help=argparse.SUPPRESS)   # the browser tests' stand-in, on this PC only
    ap.add_argument("--sound-folder", help=argparse.SUPPRESS)     # the browser tests: another folder than tools\vgm
    a = ap.parse_args()
    if a.elevenlabs_url and not re.fullmatch(r"http://127\.0\.0\.1:\d{2,5}", a.elevenlabs_url):
        ap.error("--elevenlabs-url takes only a stand-in on this PC: http://127.0.0.1:<port>")
    app = App(a.data, db_path=a.db, catalog_path=a.catalog, keys_folder=a.keys, elevenlabs_url=a.elevenlabs_url or None,
              audio_tool=soundtool.SoundTool(folder=os.path.abspath(a.sound_folder)) if a.sound_folder else None)
    port = a.port or int(app.settings.get("port", 8765))
    url = f"http://127.0.0.1:{port}/"
    try:
        srv = make_server(app, port, lan=a.lan)
    except OSError:
        print(f"Port {port} is busy - the studio is probably already running. Opening {url}")
        if not a.no_browser:
            webbrowser.open(url)
        return
    print(f"Crimson Dialogue Studio {VERSION} is running at {url}")
    if a.lan:
        lan_ip = _lan_ip()
        if lan_ip:
            print(f"LAN access enabled: http://{lan_ip}:{port}/")
        else:
            print(f"LAN access enabled on port {port}.")
    print("Close this window (or press Ctrl+C) to stop it.")
    info = app.info()
    setting_up = app.setup.needed() or app.setup.map_missing()
    if app.setup.needed():
        # a new Studio: find the game and read its files; the page shows how far it got (firststart.py)
        print("First start: reading what the Studio needs from the game's files (about a minute, the page shows how far "
              "it got; the world map follows in the background, about five minutes)...")
    elif setting_up:
        print("The world map is not drawn yet: drawing it in the background (about five minutes)...")
    if setting_up:
        app.setup.start()       # also brings an old catalogue up to date (one builder at a time)
    if not info["audio"]["ok"]:
        print("! Listening to the game's own lines needs the sound program (vgmstream), which is not set up yet: the page "
              "shows how (Settings, Listening).")
    if setting_up:
        pass
    elif not info["catalog"]["ok"]:
        print("!", info["catalog"]["message"])
    elif app.catalog.needs_upgrade():
        # a catalogue built by an older web tool (before 0.6.7: no Visione memories; before 0.6.8: no bosses, no kinds of
        # quest, steps told by key size; before 0.6.9: no texts, nothing of what is said in memories; before the public
        # 0.5.0: no scenes): build it again (a few seconds), so they can be picked and read
        print("Bringing the game catalogue up to date (quests, places, bosses, Visione memories and the scenes of the game)...")
        try:
            app.build_catalog()
        except ApiError as ex:
            print("!", ex)
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
