"""Write and manage Crimson Dialogue dialogues from Python scripts (standard library only).

    import banter
    studio = banter.Studio()                      # the studio's own data folder; or Studio(data=r"D:\\test")
    c = (banter.Dialogue("Back in Pailune", pack="story")
         .say("Kliff", "We made it")              # a line by its words (or its line id)
         .say("Oongka", "fullplatearmortroll_0110_player_00007")
         .on_enter("City of Pailune")             # places, quests, ... by English name or number
         .only_with("Kliff", "Oongka")
         .after_quest("Dawn").before_quest("Decisive Battle")
         .once())
    print(studio.save(c))                          # checked exactly like the page; then saved for the game

A dialogue is one or more lines in order, plus when it plays. A single line that should play by itself (say, only
at night) is a dialogue with one line.

Everything goes through the same checks as the page (convs.clean). Saving merges by id: a dialogue
made by a script gets an id from its pack and name, so running the script again updates it instead of
adding a copy. Safe while the studio is open: the page notices the change and shows it.

Rotations hold dialogues, single lines (the game's or recorded ones) and whole packs:

    road = (banter.Rotation("Road chatter").every(8, 15).calm()
            .add(c)                                   # a Dialogue (or its id or name)
            .add_line("Kliff", "We made it")          # one of the game's lines, by its words or line id
            .add_my_line("Long road")                 # a recorded line of a pack, by its name, caption or line id
            .add_pack("road"))                        # everything in a pack, by its name or id
    studio.save(road)

Whole packs (the pack format, with the sound files): studio.export_pack("my_lines", "my_lines.zip"),
studio.import_pack("shared.zip", mode="keep"), studio.packs(), studio.switch_pack("road_chatter", False).

The older names still work, so scripts written before web tool 0.6.2 run unchanged: banter.Conversation is
banter.Dialogue, studio.conversations() is studio.dialogues().

Lines that play only if, branches and variables (web tool 0.7.0, CONTRACT.md 6k):

    c = (banter.Dialogue("Who is with me", pack="story")
         .say("Kliff", "Right then.")
         .say("Damiane", "I'm here.", only_if=banter.When().only_with("Damiane"))   # skipped when she is not there
         .branch(banter.If(banter.When().only_with("Oongka")).say("Oongka", "Where to?"),
                 banter.If(banter.When().only_with("Damiane")).say("Damiane", "Lead on."),
                 otherwise=banter.Otherwise().say("Kliff", "Just me, then."))   # without otherwise: the dialogue stops
         .branch(banter.If(banter.Played("this") >= 2).say("Kliff", "Again? Really?"), if_none="continue")
         .say("Kliff", "Let's go.", then=[banter.add("times_annoyed", 1)])
         .when_played(banter.set_var("mood", "grumpy")))

Conditions: banter.When() (every "only if" method), banter.Var("name") compared with ==, !=, <, <=, >, >= (or
.is_(v), .is_not(v), .more_than(n), .at_least(n), .less_than(n), .at_most(n), .has_value(), .has_no_value()),
banter.Played("this" or a dialogue) the same way (how many times it played to the end before this time), and
banter.All(...), banter.Any(...), banter.Not(...) / banter.NoneOf(...). Changes: banter.set_var(name, value),
banter.add(name, by), banter.clear(name).
"""
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from catalog import NoCatalog  # noqa: E402
import geom  # noqa: E402
from convs import (MAIN_SPEAKERS, ValidationError, area_for_plugin, clean, clean_area, clean_rotation,  # noqa: E402
                   clock, conv_triggers, load_spec, member_key, rotation_for_plugin)
import packs as packs_mod  # noqa: E402

__all__ = ["Studio", "Dialogue", "Conversation", "Rotation", "Area", "ValidationError", "LookupError", "PackError",
           "When", "If", "Otherwise", "Var", "Played", "All", "Any", "Not", "NoneOf", "set_var", "add", "clear"]
PackError = packs_mod.PackError

SPEAKER_ALIASES = {"kliff": "Kliff", "oongka": "Oongka", "damian": "Damian", "damiane": "Damian",
                   "controlled": "controlled", "me": "controlled", "player": "controlled"}
_SPEC = load_spec(os.path.join(HERE, "triggers.json"))


def _named_option(listname, what, name):
    """A weather kind, a part of the day or a stage of the body temperature by its key, the name the page shows or the
    game's own name."""
    n = str(name).strip().lower()
    for o in _SPEC[listname]:
        if n in (o["value"], o["label"].lower(), str(o.get("game", "")).lower()):
            return o["value"]
    raise ValueError(f"'{name}' is not {what}. Use one of: " + ", ".join(o["label"].lower() for o in _SPEC[listname]) + ".")


def weather_key(name):
    """"rain" / "Rain" / "rainy" -> "rainy"; "dry" or "sunny" -> "sunny" (no rain or snow is falling)."""
    return _named_option("weatherKinds", "a kind of weather", name)


def day_phase_key(name):
    """"dawn", "day", "dusk" or "night"."""
    return _named_option("dayPhases", "a part of the day", name)


def temperature_key(name):
    """A stage of the body temperature: "frozen solid" (or "frozen"), "freezing", "cold", "normal", "hot",
    "overheating", "on fire" (or "burning"); the game's own names (Freeze, FreezePhase1, ...) work too."""
    return _named_option("temperatureStages", "a stage of the body temperature", name)


def speaker_name(s):
    n = SPEAKER_ALIASES.get(str(s).strip().lower())
    if not n:
        raise ValueError(f"Unknown speaker '{s}': use Kliff, Oongka, Damiane or controlled.")
    return n


def _words(s):
    return re.sub(r"[^\w]+", " ", str(s).lower()).strip()


class Studio:
    """The studio's data without the web page: dialogues, line database, catalogue, game folder."""

    def __init__(self, data=None, db=None, catalog=None):
        from studio import App  # here, so importing banter stays light
        self.app = App(data or os.path.join(HERE, "data"), db_path=db, catalog_path=catalog)
        self.store, self.catalog, self.db = self.app.store, self.app.catalog, self.app.db

    # ---------------------------------------------------------------- dialogues
    def dialogues(self, pack=None, trigger=None):
        """Dialogues, of one pack (id or name) and / or with one kind of start of their own."""
        pid = self.app.library.resolve(pack, create=False) if pack else None
        return [c for c in self.store.all() if (not pid or c.get("pack") == pid)
                and (not trigger or any(t.get("kind") == trigger for t in conv_triggers(c)))]

    conversations = dialogues     # the older name, still works

    def get(self, id_or_name):
        """One saved dialogue by its id or name."""
        cs = self.store.all()
        hit = [c for c in cs if c["id"] == id_or_name] or [c for c in cs if c["name"].lower() == str(id_or_name).lower()]
        if not hit:
            raise LookupError(f"No dialogue with the id or name '{id_or_name}'.")
        return hit[0]

    # ---------------------------------------------------------------- drawn areas and rotations
    def areas(self):
        return self.store.areas()

    def rotations(self):
        return self.store.rotations()

    def _named(self, items, what, value):
        hit = [x for x in items if x.get("id") == value] or \
              [x for x in items if str(x.get("name", "")).lower() == str(value).lower()]
        if not hit:
            raise LookupError(f"No {what} with the id or name '{value}'.")
        return hit[0]

    def area(self, id_or_name):
        return self._named(self.areas(), "drawn area", id_or_name)

    def rotation(self, id_or_name):
        return self._named(self.rotations(), "rotation", id_or_name)

    def area_id(self, v):
        if isinstance(v, Area):
            return v.id
        if v in self._pending.get("areas", {}):
            return v
        named = [a for a in self._pending.get("areas", {}).values() if a["name"].lower() == str(v).lower()]
        return named[0]["id"] if named else self.area(v)["id"]

    def rotation_id(self, v):
        if isinstance(v, Rotation):
            return v.id
        if v in self._pending.get("rotations", {}):
            return v
        named = [r for r in self._pending.get("rotations", {}).values() if r["name"].lower() == str(v).lower()]
        return named[0]["id"] if named else self.rotation(v)["id"]

    _pending = {}

    def check(self, conv):
        """(clean dialogue, warnings). Raises ValidationError with plain messages per field."""
        if isinstance(conv, Dialogue):
            conv = conv.build(self)
        c = clean(conv, self.app.spec)
        # the catalogue's warnings, and those about branches, lines that play only if and variables (CONTRACT.md 6k)
        return c, self.app.check(c)["warnings"]

    def save(self, *things, publish=True):
        """Save dialogues, rotations and drawn areas (builders or dicts; a list counts as its items), merging by
        id. Areas and rotations that dialogues use are saved with them. A rotation keeps the members it already
        has and gets the ones the script adds (dialogues put in with in_rotation or add, lines, packs) at the end.
        Returns a report: {"added": [...], "changed": [...], "unchanged": [...], "areasAdded": [...],
        "rotationsAdded": [...], ..., "warnings": {...}}. All or nothing: if one of them has a mistake, nothing is
        saved."""
        flat = []
        for t in things:
            flat += list(t) if isinstance(t, (list, tuple)) else [t]
        areas, rots, convs = {}, {}, []
        for t in flat:
            for a in getattr(t, "_areas_used", []):
                areas[a.id] = a.build(self)
            if isinstance(t, Dialogue) and isinstance(t._rotation, Rotation):
                rots[t._rotation.id] = t._rotation
                for a in t._rotation._areas_used:
                    areas[a.id] = a.build(self)
        for t in flat:
            if isinstance(t, Area) or (isinstance(t, dict) and str(t.get("id", "")).startswith("a_")):
                d = t.build(self) if isinstance(t, Area) else dict(t)
                areas[d["id"]] = d
            elif isinstance(t, Rotation) or (isinstance(t, dict) and str(t.get("id", "")).startswith("r_")):
                rots[t.id if isinstance(t, Rotation) else t["id"]] = t
            else:
                convs.append(t)
        self._pending = {"areas": areas, "rotations": {}}
        try:
            # every dialogue of this save that joins a rotation
            join_packs = {}
            for t in flat:
                if isinstance(t, Dialogue) and t._rotation is not None:
                    if isinstance(t._rotation, Rotation):      # (in_rotation put it in already)
                        join_packs.setdefault(t._rotation.id, set()).add(t.pack)
                        continue
                    rid = self.rotation_id(t._rotation)
                    if rid not in rots:
                        rots[rid] = dict(self.rotation(rid))
                    target = rots[rid]
                    if isinstance(target, Rotation):
                        target._add({"type": "conversation", "id": t.id})
                    else:
                        target.setdefault("_join", []).append({"type": "conversation", "id": t.id})
            rot_items = []
            have = {r["id"]: r for r in self.store.rotations()}
            for r in rots.values():
                d = r.build(self) if isinstance(r, Rotation) else dict(r)
                if isinstance(r, Rotation) and not d.get("pack") and d["id"] not in have                         and len(join_packs.get(d["id"], ())) == 1:
                    d["pack"] = next(iter(join_packs[d["id"]]))     # a new rotation goes into the pack of its dialogues
                join = d.pop("_join", [])
                if "members" in d or join:
                    old = [dict(m) for m in (have.get(d["id"]) or {}).get("members") or []]
                    keys = {member_key(m) for m in old}
                    scripted = list(d.get("members") or [])
                    for i, m in enumerate(scripted + join):
                        try:
                            k = member_key(m)
                        except (KeyError, TypeError):
                            k = None
                        if k is None or k not in keys:
                            old.append(m)
                            keys.add(k)
                        elif i < len(scripted):
                            # already in it: the script says what its own conditions and priority are ("Only when…")
                            o = next(x for x in old if member_key(x) == k)
                            for f in ("when", "ownWhen", "priority", "quietOthers"):
                                o.pop(f, None)
                                if m.get(f):
                                    o[f] = m[f]
                    d["members"] = old
                rot_items.append(d)
            self._pending["rotations"] = {r["id"]: r for r in rot_items}
            items, warnings = [], {}
            known = self.store.known_from(self.store.areas() + list(areas.values()), self.store.rotations() + rot_items)
            for c in convs:
                d = c.build(self) if isinstance(c, Dialogue) else dict(c)
                clean(d, self.app.spec, known)  # mistakes are raised here, per field, as before
                _, w = self.check(d)
                if w:
                    warnings[d.get("name") or d.get("id")] = [x["message"] for x in w]
                items.append(d)
        finally:
            self._pending = {}
        rep = self.store.import_many(items, areas=list(areas.values()), rotations=rot_items)
        if publish and any(rep[k] for k in ("areasAdded", "areasChanged", "rotationsAdded", "rotationsChanged")) \
                and not (rep["added"] or rep["changed"]):
            rep["publish"] = self.app.publish()
        rep["warnings"] = warnings
        if publish and (rep["added"] or rep["changed"]):
            rep["publish"] = self.app.publish()
        return rep

    # ---------------------------------------------------------------- packs
    def packs(self):
        """Every pack: [{"id", "name", "author", "description", "tier" ("cdbanter" or "yours"), "on", "readOnly",
        "counts": {"lines", "conversations" (the number of dialogues), "areas", "rotations"}}]."""
        return self.app.library.listing()["packs"]

    def pack(self, id_or_name):
        hit = [p for p in self.packs() if p["id"] == id_or_name] or \
              [p for p in self.packs() if p["name"].lower() == str(id_or_name).lower()]
        if not hit:
            raise LookupError(f"No pack with the id or name '{id_or_name}'.")
        return hit[0]

    def create_pack(self, name, author="", description=""):
        return self.app.library.summary(self.app.library.create_pack(name, author=author, description=description))

    def switch_pack(self, id_or_name, on=True, publish=True):
        """Switch a whole pack on or off (a switched-off pack sends nothing to the game)."""
        pid = self.pack(id_or_name)["id"]
        self.app.library.set_on(pid, on)
        return self.app.publish() if publish else None

    def my_lines(self, pack=None):
        """The recorded lines of the packs (yours and the Original Pack's), of one pack (id or name) if given."""
        pid = self.pack(pack)["id"] if pack else None
        return [r for r in self.app.recordings.store.all() if not pid or r.get("pack") == pid]

    def my_line(self, text_or_name):
        """One recorded line by its line id, name or caption (any language)."""
        v = str(text_or_name).strip()
        lines = self.my_lines()
        hit = [r for r in lines if r.get("lineKey") == v or r.get("id") == v] or \
              [r for r in lines if str(r.get("name", "")).lower() == v.lower()] or \
              [r for r in lines if any(_words(c) == _words(v) for c in (r.get("captions") or {}).values())]
        if not hit:
            raise LookupError(f"No recorded line with the line id, name or caption '{v}'.")
        if len(hit) > 1:
            raise LookupError(f"'{v}' fits {len(hit)} recorded lines: " + ", ".join(
                f"{r['lineKey']} ({r.get('name')})" for r in hit[:8]) + ". Use the line id.")
        return hit[0]

    def import_pack(self, path_or_data, dry_run=False, publish=True, mode=None):
        """Bring in a pack. A pack's .zip or folder (the pack format, with its sound files): checked first; when a
        pack with the same id exists, say mode="replace" or mode="keep" (both stay), otherwise nothing is added and
        the report says "needsChoice". An older dialogues file (.json with {"conversations": [...]}, or its contents
        as a dict) is merged by id as before. Returns a report."""
        if isinstance(path_or_data, (bytes, bytearray)) or (isinstance(path_or_data, str) and (
                os.path.isdir(path_or_data) or path_or_data.lower().endswith(".zip"))):
            rep = self.app.library.import_pack(path_or_data, self.app.spec, mode=mode, dry_run=dry_run)
            if publish and rep.get("imported"):
                rep["publish"] = self.app.publish()
            return rep
        data = path_or_data
        if isinstance(path_or_data, str):
            with open(path_or_data, encoding="utf-8-sig") as f:
                data = json.load(f)
        items = data.get("conversations") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValidationError({"file": "A pack file holds a list of dialogues, or {\"conversations\": [...]}."})
        lists = {k: data.get(k) if isinstance(data, dict) and isinstance(data.get(k), list) else None
                 for k in ("areas", "rotations")}
        rep = self.store.import_many(items, dry_run=dry_run, **lists)
        if publish and not dry_run and (rep["added"] or rep["changed"] or any(
                rep[k] for k in ("areasAdded", "areasChanged", "rotationsAdded", "rotationsChanged"))):
            rep["publish"] = self.app.publish()
        return rep

    def export_pack(self, pack=None, path=None):
        """With `path` (a .zip): the whole pack in the pack format, sound files included, written there; returns the
        path. Without: the older dialogues file as a dict (the pack's dialogues, under "conversations", plus the drawn
        areas and rotations they use; everything without `pack`)."""
        if path:
            name, data = self.app.library.export_zip(self.pack(pack)["id"])
            with open(path, "wb") as f:
                f.write(data)
            return path
        return self.app.pack(pack)

    def validate_pack(self, path_or_data):
        """{name: {"errors": {...}, "warnings": [...]}} for every dialogue that has any. For a pack's .zip or
        folder: {"pack": {"errors": {n: problem}, "warnings": [...]}} from the same checks as importing it."""
        if isinstance(path_or_data, (bytes, bytearray)) or (isinstance(path_or_data, str) and (
                os.path.isdir(path_or_data) or path_or_data.lower().endswith(".zip"))):
            try:
                rep = self.app.library.import_pack(path_or_data, self.app.spec, mode="keep", dry_run=True)
            except packs_mod.PackError as ex:
                return {"pack": {"errors": {str(i + 1): x.lstrip("- ") for i, x in enumerate(str(ex).split("\n")[1:])}
                                 or {"1": str(ex)}, "warnings": []}}
            return {"pack": {"errors": {}, "warnings": rep["warnings"]}} if rep["warnings"] else {}
        data = path_or_data
        if isinstance(path_or_data, str):
            with open(path_or_data, encoding="utf-8-sig") as f:
                data = json.load(f)
        items = data.get("conversations") if isinstance(data, dict) else data
        out, seen = {}, set()
        p_areas = (data.get("areas") if isinstance(data, dict) else None) or []
        p_rots = (data.get("rotations") if isinstance(data, dict) else None) or []
        conv_ids = {c["id"] for c in self.store.all()} | {str((c or {}).get("id")) for c in (items or []) if isinstance(c, dict)}
        member_known = {"conversations": conv_ids, "packs": set(self.app.library.ids())}
        for what, raw_list, fn in (("area", p_areas, lambda r: clean_area(r)),
                                   ("rotation", p_rots, lambda r: clean_rotation(r, self.app.spec, member_known))):
            for n, raw in enumerate(raw_list):
                label = f"{what} " + str((raw or {}).get("name") or (raw or {}).get("id") or f"#{n + 1}")
                try:
                    fn(raw)
                except ValidationError as ex:
                    out[label] = {"errors": ex.errors, "warnings": []}
        have_areas, have_rots = self.store.areas(), self.store.rotations()
        known = self.store.known_from(have_areas + [a for a in p_areas if isinstance(a, dict)],
                                      have_rots + [r for r in p_rots if isinstance(r, dict)])
        for n, raw in enumerate(items or []):
            label = (raw or {}).get("name") or (raw or {}).get("id") or f"#{n + 1}"
            errs, warns = {}, []
            if not re.match(r"^c_[0-9A-Za-z_]{1,38}$", str((raw or {}).get("id") or "")):
                errs["id"] = "Every dialogue in a pack needs an id (c_ and up to 38 letters, digits or _)."
            elif raw["id"] in seen:
                errs["id"] = f"The id {raw['id']} is used twice."
            else:
                seen.add(raw["id"])
            try:
                clean(raw, self.app.spec, known)
                _, w = self.check(raw)
                warns = [x["message"] for x in w]
            except ValidationError as ex:
                errs.update(ex.errors)
            if errs or warns:
                out[label] = {"errors": errs, "warnings": warns}
        return out

    def publish(self):
        return self.app.publish(force=True)

    # ---------------------------------------------------------------- lookups
    def find(self, kind, text):
        """A quest / mission / knowledge / region by English name or number, a Visione memory ("memory"), a
        scene of the game ("scene") or a cutscene ("cutscene") by English name or scene name -> catalogue entry."""
        return self.catalog.find_one(kind, text)

    def search(self, kind, text="", limit=20):
        return self.catalog.search(kind, text, limit=limit)["items"]

    def towns(self):
        return self.catalog.towns()

    def lines(self, text="", speaker=None, limit=20, tier=None):
        """Search lines. Without `tier` the game's own lines; with tier "game", "cdbanter", "yours" (several with
        commas) or "all", the recorded lines of the packs too (each with "tier", "pack", "custom")."""
        if tier:
            q = {"q": text, "tier": tier, "limit": str(limit)}
            if speaker:
                q["speaker"] = speaker_name(speaker)
            return self.app.search_lines(q)["items"]
        voice = None
        if speaker:
            sp = speaker_name(speaker)
            voice = ",".join(s["voice"] for s in self.db.meta()["speakers"] if s["bridge"] == sp) or "-"
        return self.db.search(q=text, voice=voice, limit=limit)["items"]

    def line(self, speaker, text_or_key, best=False):
        """The one line `speaker` says with these words (or this line id). Raises LookupError listing
        the candidates when several fit, unless best=True (then the best match is taken)."""
        sp = speaker_name(speaker)
        who = MAIN_SPEAKERS if sp == "controlled" else [sp]
        for w in who:
            d = self.db.find_for_speaker(w, str(text_or_key))
            if d:
                return d
        found = []
        for w in who:
            found += self.lines(text_or_key, w, limit=50)
        if not found:
            raise LookupError(f"{speaker} has no line with the words '{text_or_key}'.")
        exact = [d for d in found if _words(d["text"]) == _words(text_or_key)]
        if exact:
            return exact[0]
        if len(found) == 1 or best:
            return found[0]
        raise LookupError(f"'{text_or_key}' fits {len(found)} lines of {speaker}, for example:\n" +
                          "\n".join(f"  {d['key']}  {d['text']}" for d in found[:8]) +
                          "\nUse more of the words, the line id, or best=True.")


class _Rule:
    """What starts something and what must be true then: shared by Dialogue and Rotation."""

    def __init__(self):
        self._trigger = {"kind": "manual"}
        self._extra_triggers = []
        self._also_next = False
        self._last_trig_where = "trigger"
        self._when = {}
        self._lookups = []        # (where, field, catalogue kind or "area", [names, numbers or Area objects])
        self._areas_used = []     # Area objects given directly: saved together with the rule

    # ---------------------------------------------------------------- what starts it
    def _set_trig(self, trig):
        if self._also_next:
            self._also_next = False
            idx = len(self._extra_triggers)
            self._extra_triggers.append(trig)
            where = ("extra", idx)
        else:
            self._trigger = trig
            where = "trigger"
        self._last_trig_where = where
        return where

    def _trig(self, kind, **fields):
        where = self._set_trig(dict(kind=kind, **fields))
        self._lookups = [x for x in self._lookups if x[0] != where]
        return self

    def _trig_keys(self, kind, field, cat, values, **more):
        where = self._set_trig(dict(kind=kind, **more))
        self._lookups = [x for x in self._lookups if x[0] != where]
        self._lookups.append((where, field, cat, list(values)))
        self._areas_used += [v for v in values if isinstance(v, Area)]
        return self

    def manual(self):
        return self._trig("manual")

    def on_enter(self, *places):
        return self._trig_keys("enter_region", "regions", "region", places)

    def on_leave(self, *places):
        return self._trig_keys("leave_region", "regions", "region", places)

    def near(self, x, y, z, radius=30):
        return self._trig("near_point", x=x, y=y, z=z, radius=radius)

    def on_combat_start(self):
        return self._trig("combat_start")

    def on_combat_end(self):
        return self._trig("combat_end")

    def during_combat(self, min_seconds=20, max_seconds=60):
        return self._trig("in_combat", minSeconds=min_seconds, maxSeconds=max_seconds)

    def on_knowledge(self, *entries):
        """When one of these knowledge entries is learned (none = any entry)."""
        return self._trig_keys("knowledge_learned", "knowledge", "knowledge", entries)

    def on_quest_started(self, *quests, missions=()):
        self._trig_keys("quest_started", "quests", "quest", quests)
        self._lookups.append((self._last_trig_where, "missions", "mission", list(missions)))
        return self

    def on_quest_completed(self, *quests, missions=()):
        self._trig_keys("quest_completed", "quests", "quest", quests)
        self._lookups.append((self._last_trig_where, "missions", "mission", list(missions)))
        return self

    def on_boss_defeated(self, *bosses):
        """Right after the player beats one of these bosses (any of them), by English name or by its number in the
        game's Bosses book. For a boss with several fights give (boss, fight): "first" or "later" for a boss fought twice;
        "all" or one foe ("half-moon-reaper") for the Lunar Reapers (st.find("boss", name)["fights"] lists them).
        The game file gets the quest steps that mark the defeat."""
        return self._trig_keys("boss_defeated", "bosses", "boss", bosses)

    def on_companion_joined(self, *who):
        return self._trig("companion_joined", who=[speaker_name(w) for w in who])

    def on_companion_left(self, *who):
        return self._trig("companion_left", who=[speaker_name(w) for w in who])

    def on_inspect(self):
        return self._trig("inspect")

    def on_pet(self):
        return self._trig("interaction", interaction="pet")

    def on_idle(self, minutes=10):
        return self._trig("idle", afterMinutes=minutes)

    def every(self, min_minutes=10, max_minutes=20):
        """Now and then, anywhere: again a random min..max minutes after it last played."""
        return self._trig("interval", minMinutes=min_minutes, maxMinutes=max_minutes)

    def on_weather_change(self, *kinds):
        """When one of these kinds of weather begins, once it has held for 5 seconds: "rain", "snow", "wind", "fog",
        "clouds", "dry" (no rain or snow is falling) or "storm". None given = any change of weather."""
        return self._trig("weather_change", weather=[weather_key(k) for k in kinds])

    def on_part_of_day(self, *parts):
        """When the game's clock enters one of these parts of the day: "dawn" (04:00), "day" (07:00), "dusk" (18:00),
        "night" (21:00). None given = every one."""
        return self._trig("day_phase", phases=[day_phase_key(p) for p in parts])

    def on_temperature_change(self, *stages):
        """When the body temperature of the character being played reaches one of these stages, once it has held for 5
        seconds: "frozen solid", "freezing", "cold", "normal", "hot", "overheating", "on fire". None given = any change."""
        return self._trig("temperature_change", temperature=[temperature_key(t) for t in stages])

    def on_visione_memory(self, *memories, to_the_end=False):
        """After the player has watched a Visione memory, once it is over: one of these memories, by English name
        ("Sinkhole") or by the game's scene name ("cd_seq_memory_sinkhole_0001"); none given = any memory.
        to_the_end=True: only when it was watched to the end, not skipped (the plugin's judgement, CONTRACT.md 6g)."""
        return self._trig_keys("visione_memory", "memories", "memory", memories, toTheEnd=bool(to_the_end))

    def on_cutscene_end(self, *cutscenes):
        """Right after a cutscene of the game's scenes is over: one of these, by name ("Discover Beatrice Azerian's Corpse –
        2nd cutscene") or by key ("cd_seq_quest_bloodcoronation_3350_dlc#2"); none given = any cutscene (CONTRACT.md 6u)."""
        return self._trig_keys("cutscene_ended", "cutscenes", "cutscene", cutscenes)

    def during_cutscene(self, *cutscenes, seconds=0, after=""):
        """While one of these cutscenes plays (named as for on_cutscene_end): so many seconds after it begins, or after its
        own line `after` begins (a line id, "bloodcoronation_3350_dlc_npc_01_00030"). Experimental (CONTRACT.md 6x)."""
        return self._trig_keys("in_cutscene", "cutscenes", "cutscene", cutscenes, after=str(after or ""), seconds=seconds)

    def on_enter_area(self, *areas):
        """Entering one of these drawn areas (Area objects, area names or ids)."""
        return self._trig_keys("enter_area", "areas", "area", areas)

    def on_leave_area(self, *areas):
        return self._trig_keys("leave_area", "areas", "area", areas)

    # ---------------------------------------------------------------- only if
    def _who(self, field, who):
        self._when[field] = [speaker_name(w) for w in who]
        return self

    def _keys(self, field, cat, values):
        self._lookups.append(("when", field, cat, list(values)))
        self._areas_used += [v for v in values if isinstance(v, Area)]
        return self

    def only_with(self, *who):
        return self._who("present", who)

    def without(self, *who):
        return self._who("absent", who)

    def playing_as(self, *who):
        return self._who("playingAs", who)

    def after_quest(self, *quests):
        return self._keys("questsDone", "quest", quests)

    def before_quest(self, *quests):
        """Only while these quests are not finished yet."""
        return self._keys("questsNotDone", "quest", quests)

    def during_quest(self, *quests):
        return self._keys("questsActive", "quest", quests)

    def after_mission(self, *missions):
        return self._keys("missionsDone", "mission", missions)

    def before_mission(self, *missions):
        return self._keys("missionsNotDone", "mission", missions)

    def during_mission(self, *missions):
        return self._keys("missionsActive", "mission", missions)

    def after_boss(self, *bosses):
        """Only once these bosses are beaten (by name or number, or (boss, fight); see on_boss_defeated)."""
        return self._keys("bossesBeaten", "boss", bosses)

    def before_boss(self, *bosses):
        """Only while these bosses are not beaten yet (by name or number, or (boss, fight); see on_boss_defeated)."""
        return self._keys("bossesNotBeaten", "boss", bosses)

    def knows(self, *entries):
        return self._keys("knowledgeKnown", "knowledge", entries)

    def does_not_know(self, *entries):
        return self._keys("knowledgeUnknown", "knowledge", entries)

    def inside(self, *places):
        return self._keys("inRegions", "region", places)

    def outside(self, *places):
        return self._keys("notInRegions", "region", places)

    def inside_area(self, *areas):
        """Only while the player is inside at least one of these drawn areas."""
        return self._keys("inAreas", "area", areas)

    def outside_area(self, *areas):
        """Only while the player is inside none of these drawn areas."""
        return self._keys("notInAreas", "area", areas)

    def outside_towns(self):
        """Not inside any place the game marks as a town."""
        self._lookups.append(("when", "notInRegions", "towns", []))
        return self

    def between(self, start, end):
        """Only while the game's clock is between these times: between("19:00", "05:00") goes on past midnight; the
        start is included, the end not; the same time twice = the whole day."""
        self._when["timeBetween"] = {"from": clock(start), "to": clock(end)}
        return self

    def part_of_day(self, *parts):
        """Only in one of these parts of the day: "dawn", "day", "dusk", "night"."""
        self._when["dayPhaseIs"] = [day_phase_key(p) for p in parts]
        return self

    def weather_is(self, *kinds):
        """Only while at least one of these kinds of weather is there (see on_weather_change for the names)."""
        self._when["weatherIs"] = [weather_key(k) for k in kinds]
        return self

    def weather_is_not(self, *kinds):
        """Only while none of these kinds of weather is there."""
        self._when["weatherIsNot"] = [weather_key(k) for k in kinds]
        return self

    def temperature_is(self, *stages):
        """Only while the body temperature of the character being played is at one of these stages (see
        on_temperature_change for the names)."""
        self._when["temperatureIs"] = [temperature_key(t) for t in stages]
        return self

    def temperature_is_not(self, *stages):
        """Only while it is at none of these stages."""
        self._when["temperatureIsNot"] = [temperature_key(t) for t in stages]
        return self

    def after_visione(self, *memories, to_the_end=False):
        """Only while the last Visione memory the player watched is one of these (by English name or scene name): from
        the moment it ends until the next memory is watched or a save is loaded (plugin 0.7.10). None given with
        to_the_end=True: any memory, watched to the end. to_the_end=True: a skipped memory does not count."""
        if memories:
            self._keys("lastVisioneIs", "memory", memories)
        if to_the_end:
            self._when["lastVisioneToEnd"] = True
        return self

    def during_scene(self, *scenes):
        """Only during one of these scenes of the game (by English name, or by the scene's name in the game, "cd_seq_..."): a
        fight with its cutscenes, a cutscene, a talk (plugin 0.5.0). It also holds for half a minute of play after it."""
        self._keys("duringScenes", "scene", scenes)
        return self

    def fighting(self):
        self._when["combat"] = "fighting"
        return self

    def calm(self):
        self._when["combat"] = "calm"
        return self

    def flags_on(self, *flags):
        self._when["flagsSet"] = list(flags)
        return self

    def flags_off(self, *flags):
        self._when["flagsClear"] = list(flags)
        return self

    def _resolve_all(self, studio):
        """The primary trigger, extra triggers, and conditions with every name looked up."""
        trig = dict(self._trigger)
        extras = [dict(t) for t in self._extra_triggers]
        when = {k: list(v) if isinstance(v, list) else v for k, v in self._when.items()}
        for where, field, cat, values in self._lookups:
            if where == "trigger":
                target = trig
            elif isinstance(where, tuple) and where[0] == "extra":
                target = extras[where[1]]
            else:
                target = when
            if cat == "towns":
                keys = studio.towns()
            elif cat == "area":
                keys = [studio.area_id(v) for v in values]
            elif cat == "boss":       # {"boss": key, "fight": which}, not a plain key
                picked = target.get(field, [])
                for v in values:
                    b, fight = v if isinstance(v, tuple) else (v, None)
                    item = {"boss": b if isinstance(b, int) else studio.find("boss", b)["key"]}
                    if fight:
                        item["fight"] = fight
                    if item not in picked:
                        picked = picked + [item]
                target[field] = picked
                continue
            else:
                keys = [v if isinstance(v, int) else studio.find(cat, v)["key"] for v in values]
            target[field] = list(dict.fromkeys(target.get(field, []) + keys))
        return trig, extras, when

    def _resolve(self, studio):
        """The trigger and the conditions with every name looked up."""
        trig, _extras, when = self._resolve_all(studio)
        return trig, when


class _Lines:
    """Lines and branches in order: shared by a Dialogue and each way of a branch (If, Otherwise)."""

    def _init_lines(self):
        self._thoughts = set()    # places in _steps said as a thought
        self._steps = []          # ("line", speaker, text or key, pause seconds, best, only_if, then) or ("branch", ...)

    def think(self, speaker, text_or_key, **more):
        """A line said as a thought (inner dialogue): the mouth does not move. Everything else as in say()."""
        self.say(speaker, text_or_key, **more)
        self._thoughts.add(len(self._steps) - 1)
        return self

    def say(self, speaker, text_or_key, pause=0.3, best=False, only_if=None, then=None):
        """Add a line. `pause` is the silence before it, in seconds (a dialogue's first line starts at once).
        only_if=: it plays only if this holds (a When, Var, Played, All, Any or Not), and is skipped otherwise, also when
        its speaker is not with you. then=[banter.add(...), ...]: what changes when the line is said."""
        self._steps.append(("line", speaker, text_or_key, pause, best, only_if, list(then or [])))
        return self

    def branch(self, *ways, otherwise=None, if_none="stop"):
        """Split the dialogue: the first way (banter.If(condition).say(...)) whose condition holds plays its lines, then
        the dialogue goes on after the branch. When none holds: the otherwise=banter.Otherwise().say(...) lines, or,
        without them, if_none="stop" ends the dialogue there, "continue" carries on after the branch."""
        for w in ways:
            if not isinstance(w, If):
                raise TypeError("branch() takes banter.If(condition) ways; the lines for “otherwise” go in otherwise=.")
        if otherwise is not None and not isinstance(otherwise, (Otherwise, If)):
            raise TypeError("otherwise= takes banter.Otherwise().say(...).")
        if if_none not in ("stop", "continue"):
            raise ValueError('if_none= is "stop" (the dialogue ends) or "continue" (it carries on).')
        self._steps.append(("branch", list(ways), otherwise, if_none))
        return self

    def _build_steps(self, studio, first=True):
        out = []
        for i, st in enumerate(self._steps):
            if st[0] == "line":
                _, sp, text, pause, best, only_if, then = st
                d = studio.line(sp, text, best=best)
                step = {"speaker": speaker_name(sp), "lineKey": d["key"], "voice": d["voice"],
                        "pauseBeforeMs": 0 if first and not out else int(round(pause * 1000)), "durationMs": d["durMs"] or 0}
                if i in self._thoughts:
                    step["thought"] = True
                if only_if is not None:
                    step["if"] = _cond(only_if, studio)
                if then:
                    step["do"] = [dict(a) for a in then]
                out.append(step)
            else:
                _, ways, otherwise, if_none = st
                b = {"type": "branch", "branches": [{"if": _cond(w.condition, studio), "label": w.label,
                                                     "steps": w._build_steps(studio, False)} for w in ways],
                     "ifNone": if_none}
                if otherwise is not None:
                    b["else"] = {"label": otherwise.label, "steps": otherwise._build_steps(studio, False)}
                out.append(b)
        return out


class Dialogue(_Rule, _Lines):
    """A dialogue written in Python: one or more lines in order, plus when it plays. A dialogue with one line is how
    a single line plays by itself. Every method returns the dialogue, so calls can be chained.
    Places, quests, missions and knowledge can be given by English name (looked up in the catalogue) or
    by number. (banter.Conversation is the older name of this class and still works.)
    Lines can play only if something holds (say(..., only_if=...)), branches split it (branch(...)), and variables
    change when a line is said (say(..., then=...)) or when it has played (when_played(...))."""

    def __init__(self, name, id=None, pack="main", notes="", enabled=True):
        self.name, self.pack, self.notes, self.enabled = name, pack, notes, enabled
        super().__init__()
        self._init_lines()
        self.id = id or "c_" + hashlib.sha1(f"{pack}/{name}".encode("utf-8")).hexdigest()[:10]
        self._rotation = None     # a Rotation, or a rotation's id or name
        self.chance_percent, self._repeat, self._priority = 100, {"mode": "always", "times": 1, "cooldownMinutes": 0}, 0
        self._set, self._clear, self._do = [], [], []

    def also(self):
        """Add another start condition to this dialogue (inclusive OR: any start can play it, once; CONTRACT.md 6n).
        Follow it with any start method: .on_knowledge(...).also().on_enter(...). Dialogues only (not rotations)."""
        self._also_next = True
        return self

    def in_rotation(self, rotation):
        """Put it into a rotation (a Rotation, or its name or id). Its own start decides its part there (web tool 0.8.0,
        CONTRACT.md 6l): by hand, or the same start as the rotation's, makes it a backup the rotation picks; the same
        kind of start made for a particular moment (one memory, one place...) plays first at that moment; another kind
        of start plays at its own moment, under the rotation's conditions and switch. Its own chance and "how often"
        count too. What it does afterwards (flags) still happens."""
        self._rotation = rotation
        if isinstance(rotation, Rotation):
            rotation._add({"type": "conversation", "id": self.id})
        return self

    # ---------------------------------------------------------------- how likely, how often, afterwards
    def chance(self, percent):
        self.chance_percent = percent
        return self

    def once(self):
        self._repeat.update(mode="once", times=1)
        return self

    def times(self, n):
        self._repeat.update(mode="limited", times=n)
        return self

    def always(self):
        self._repeat.update(mode="always")
        return self

    def cooldown(self, minutes):
        self._repeat["cooldownMinutes"] = minutes
        return self

    def priority(self, n):
        self._priority = n
        return self

    def sets(self, *flags):
        self._set = list(flags)
        return self

    def clears(self, *flags):
        self._clear = list(flags)
        return self

    def when_played(self, *changes):
        """What changes once it has played to the end: banter.set_var(name, value), banter.add(name, by),
        banter.clear(name)."""
        self._do = [dict(a) for a in changes]
        return self

    # ---------------------------------------------------------------- result
    def build(self, studio):
        """The dialogue as a dict in the contract 2 shape, with names looked up."""
        if self._also_next:
            raise ValueError("also() must be followed by a start method (on_enter, on_knowledge, ...).")
        steps = self._build_steps(studio)
        trig, extras, when = self._resolve_all(studio)
        out = {"id": self.id, "name": self.name, "enabled": self.enabled, "notes": self.notes, "pack": self.pack,
               "steps": steps, "trigger": trig, "when": when, "chancePercent": self.chance_percent,
               "repeat": dict(self._repeat), "priority": self._priority, "setFlags": self._set,
               "clearFlags": self._clear}
        if extras:
            out["extraTriggers"] = extras
        if self._do:
            out["do"] = [dict(a) for a in self._do]
        return out


Conversation = Dialogue     # the older name, still works


class When(_Rule):
    """Conditions on their own, for a rotation member's "Only when…": the same condition methods as a dialogue
    (part_of_day, weather_is, temperature_is, inside, after_quest, only_with, ...). They are checked on top of the
    rotation's own.

        road.add(talk, only=banter.When().part_of_day("night").weather_is("rain"), own_conditions=True)
        road.add_line("Oongka", "Snow. Quiet. I like it.", only=banter.When().weather_is("snow"))"""

    def build(self, studio):
        return self._resolve(studio)[1]


# ---------------------------------------------------------------- conditions, branches and changes (CONTRACT.md 6k)
class _Cond:
    """A condition that is not a plain set of "only if" fields: a variable or a play count compared, or a group."""

    def __init__(self, d):
        self._d = d

    def build(self, studio):
        return dict(self._d)


def _cond(c, studio):
    """Any condition object (When, Var / Played comparisons, All, Any, Not) or a plain dict, as the file has it."""
    if isinstance(c, (When, _Cond, _Group)):
        return c.build(studio)
    if isinstance(c, dict):
        return dict(c)
    raise TypeError("A condition is banter.When(), a Var or Played comparison, All(...), Any(...), Not(...) or a dict.")


class _Compare:
    _field = None

    def __init__(self, what):
        self._what = what

    def _c(self, op, value=None):
        d = {self._field: self._key(), "is": op}
        if op not in ("set", "unset"):
            d["value"] = value
        return _Cond(d)

    def _key(self):
        return self._what

    def __eq__(self, v):
        return self._c("=", v)

    def __ne__(self, v):
        return self._c("!=", v)

    def __lt__(self, v):
        return self._c("<", v)

    def __le__(self, v):
        return self._c("<=", v)

    def __gt__(self, v):
        return self._c(">", v)

    def __ge__(self, v):
        return self._c(">=", v)

    __hash__ = object.__hash__

    def is_(self, v):
        return self._c("=", v)

    def is_not(self, v):
        return self._c("!=", v)

    def more_than(self, n):
        return self._c(">", n)

    def at_least(self, n):
        return self._c(">=", n)

    def less_than(self, n):
        return self._c("<", n)

    fewer_than = less_than

    def at_most(self, n):
        return self._c("<=", n)


class Var(_Compare):
    """A variable in a condition: Var("times_annoyed") >= 3, Var("mood") == "grumpy", Var("met_hermit").has_value().
    Numbers compare as numbers; a variable without a value counts as 0 for them."""
    _field = "var"

    def has_value(self):
        return self._c("set")

    def has_no_value(self):
        return self._c("unset")


class Played(_Compare):
    """How many times a dialogue has played to the end in this playthrough, before this time: Played("this") == 2 is
    "the third time"; Played(other_dialogue) >= 1 (a Dialogue, or a saved one's id or name)."""
    _field = "played"

    def __init__(self, what="this"):
        super().__init__(what)

    def times(self, n):
        return self._c("=", n)

    def build_key(self, studio):
        w = self._what
        if w == "this":
            return "this"
        if isinstance(w, Dialogue):
            return w.id
        return w if str(w).startswith("c_") else studio.get(w)["id"]

    def _c(self, op, value=None):
        return _PlayedCond(self, op, value)


class _PlayedCond(_Cond):
    def __init__(self, played, op, value):
        super().__init__({})
        self._p, self._op, self._v = played, op, value

    def build(self, studio):
        return {"played": self._p.build_key(studio), "is": self._op, "value": self._v}


class _Group:
    def __init__(self, kind, parts):
        if not parts:
            raise ValueError(f"{kind.title()}(...) needs at least one condition.")
        self._kind, self._parts = kind, parts

    def build(self, studio):
        inner = [_cond(p, studio) for p in self._parts]
        if self._kind == "none":
            return {"not": inner[0] if len(inner) == 1 else {"any": inner}}
        return {self._kind: inner}


def All(*conds):        # noqa: N802  (reads like the page's "All of these")
    """Every one of these holds."""
    return _Group("all", conds)


def Any(*conds):        # noqa: N802
    """At least one of these holds."""
    return _Group("any", conds)


def NoneOf(*conds):     # noqa: N802
    """None of these holds (the page's "None of these")."""
    return _Group("none", conds)


def Not(cond):          # noqa: N802
    """This does not hold."""
    return _Group("none", (cond,))


class If(_Lines):
    """One way of a branch: its condition and its lines (and branches inside it)."""

    def __init__(self, condition, label=""):
        self._init_lines()
        self.condition, self.label = condition, label


class Otherwise(_Lines):
    """The lines of a branch when none of its ways holds."""

    def __init__(self, label=""):
        self._init_lines()
        self.label = label


def set_var(name, value=True):
    """Give a variable a value: a number, a word or True (a flag switched on)."""
    return {"set": name, "to": value}


def add(name, by=1):
    """Add to a variable (a minus number takes away; a variable without a value counts as 0)."""
    return {"add": name, "by": by}


def clear(name):
    """Take a variable's value away (a flag switched off)."""
    return {"clear": name}


class Rotation(_Rule):
    """Dialogues, lines and packs that take turns under one shared rule: each time its moment comes, one of them
    plays. A dialogue's own start decides its part (web tool 0.8.0): a backup the rotation picks, first at a particular
    moment of the rotation's start, or at its own moment with another kind of start (see Dialogue.in_rotation).

        road = banter.Rotation("Road chatter").every(8, 15).outside_towns().calm()
        talk = banter.Dialogue("Road 1", pack="road").say("Kliff", "...").in_rotation(road)
        road.add_line("Oongka", "Where to?").add_my_line("Long road").add_pack("road")
        road.add_line("Kliff", "Rain again.", only=banter.When().weather_is("rain"))   # its own "Only when…"

    Its id comes from its name, so running a script again updates it (it keeps the members it has and gets the new
    ones at the end)."""

    def __init__(self, name, id=None, notes="", enabled=True, pack=None):
        super().__init__()
        self.name, self.notes, self.enabled, self.pack = name, notes, enabled, pack
        self.id = id or "r_" + hashlib.sha1(f"rotation/{name}".encode("utf-8")).hexdigest()[:10]
        self._trigger = {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}
        self.chance_percent, self.cooldown_minutes, self._order = 100, 0, "shuffle"
        self._if_cannot_play = "another"
        self._members = []        # ("ready", member dict, extra) or (kind, args, extra) looked up when it is built

    def _extra(self, only, own_conditions, priority=0):
        """A member's own "Only when…" in this rotation (a When), whether a dialogue keeps its own conditions too
        (own_conditions) and, for a line or a pack, its priority in this rotation (plugin 0.7.10: of what can play,
        the highest goes first; a dialogue on its own row goes by its own, Dialogue.priority; a pack's counts for
        everything it brings in, and a dialogue in it with a higher one of its own keeps it)."""
        if only is not None and not isinstance(only, When):
            raise TypeError("only= takes banter.When(), for example banter.When().part_of_day('night').")
        if only is not None:
            self._areas_used += only._areas_used
        return {"only": only, "own": bool(own_conditions), "priority": priority}

    def _add(self, member, only=None, own_conditions=False):
        self._members.append(("ready", member, self._extra(only, own_conditions)))
        return self

    def add(self, *dialogues, only=None, own_conditions=False):
        """Put dialogues in (Dialogue objects, or ids / names of saved ones). only=banter.When()...: extra
        conditions for them in this rotation, checked on top of the rotation's; own_conditions=True: their own
        conditions count too."""
        for c in dialogues:
            if isinstance(c, Dialogue):
                self._add({"type": "conversation", "id": c.id}, only, own_conditions)
            else:
                self._members.append(("conversation", c, self._extra(only, own_conditions)))
        return self

    def add_line(self, speaker, text_or_key, best=False, only=None, priority=0):
        """Put in one of the game's lines: who says it and its words (or line id), as Dialogue.say finds it.
        only=banter.When()...: it plays only when these hold too. priority=: higher goes first when it can play
        (-1000 to 1000)."""
        self._members.append(("line", (speaker, text_or_key, best), self._extra(only, False, priority)))
        return self

    def add_my_line(self, text_or_name, only=None, priority=0):
        """Put in one recorded line of a pack: by its line id, its name or its caption. only= and priority= as for
        add_line."""
        self._members.append(("my_line", text_or_name, self._extra(only, False, priority)))
        return self

    def add_pack(self, id_or_name, only=None, own_conditions=False, priority=0):
        """Put in a whole pack: everything in it, also what is added to the pack later. only= and own_conditions=
        apply to everything it brings in; so does priority= (web tool 0.6.12: every line and dialogue in it; a dialogue
        with a higher priority of its own keeps it)."""
        self._members.append(("pack", id_or_name, self._extra(only, own_conditions, priority)))
        return self

    def members(self, studio):
        out = []
        for kind, v, extra in self._members:
            if kind == "ready":
                m = dict(v)
            elif kind == "conversation":
                m = {"type": "conversation", "id": studio.get(v)["id"]}
            elif kind == "line":
                sp, text, best = v
                d = studio.line(sp, text, best=best)
                m = {"type": "line", "speaker": speaker_name(sp), "voice": d["voice"], "lineKey": d["key"]}
            elif kind == "my_line":
                m = {"type": "line", "lineKey": studio.my_line(v)["lineKey"], "custom": True}
            else:
                m = {"type": "pack", "id": studio.pack(v)["id"]}
            if extra["only"] is not None:
                w = extra["only"].build(studio)
                if w:
                    m["when"] = w
            if extra["own"] and m["type"] != "line":
                m["ownWhen"] = True
            if extra.get("priority") and m["type"] != "conversation":
                m["priority"] = extra["priority"]
            out.append(m)
        return out

    def chance(self, percent):
        """The chance that one of them plays each time the moment comes."""
        self.chance_percent = percent
        return self

    def cooldown(self, minutes):
        """At least this long between two plays from this rotation."""
        self.cooldown_minutes = minutes
        return self

    def shuffle(self):
        """Everyone once before anyone twice (the default)."""
        self._order = "shuffle"
        return self

    def random_order(self):
        """Picked at random among those that have not had their turn this round (plugin 0.7.11: every order goes by
        rounds, so this works the same as shuffle)."""
        self._order = "random"
        return self

    def in_order(self):
        """In the order the dialogues were saved, then from the top again."""
        self._order = "in_order"
        return self

    def if_pick_cannot_play(self, what):
        """What it does when the one it lands on can't play (its conditions, its chance, someone missing…):
        "another" picks another one right away (the default), "wait" plays nothing until its next moment; the one it
        landed on has had its turn (web tool 0.8.2, plugin 0.9.1)."""
        if what not in ("another", "wait"):
            raise ValueError('if_pick_cannot_play takes "another" (pick another one right away) or "wait" '
                             '(play nothing until the next time).')
        self._if_cannot_play = what
        return self

    def build(self, studio):
        trig, when = self._resolve(studio)
        out = {"id": self.id, "name": self.name, "enabled": self.enabled, "notes": self.notes, "trigger": trig,
               "when": when, "chancePercent": self.chance_percent, "cooldownMinutes": self.cooldown_minutes,
               "order": self._order, "ifPickCannotPlay": self._if_cannot_play}
        if self.pack:
            out["pack"] = self.pack
        if self._members:
            out["members"] = self.members(studio)
        return out


class Area:
    """A drawn area: a circle, or a shape given by its corners, in the game's ground coordinates [x, z] (metres).

        market = banter.Area("Pailune market", circle=(-9811.7, 8.0, 35))
        bend = banter.Area("River bend", corners=[(300, 0), (340, 0), (340, 40), (300, 20)], heights=(10, 30))
        garden = banter.Area("Garden", circle=(-9800, 40, 60), where="sky")

    where= says at which height it counts, like the map page's "Where does it count?": "ground" (not on the
    sky islands above it), "sky" (only on the sky islands), "any" (any height; the same as leaving it out).
    heights=(lowest, highest) gives your own range instead; use one or the other.
    More than 400 corners are thinned out to 400, keeping the form. Its id comes from its name."""

    def __init__(self, name, circle=None, corners=None, heights=None, id=None, where=None):
        if (circle is None) == (corners is None):
            raise ValueError("An area is either a circle=(x, z, radius) or corners=[(x, z), ...].")
        if where not in (None, "any") and where not in geom.WHERE_HEIGHTS:
            raise ValueError('where= is "ground", "sky" or "any".')
        if where is not None and heights:
            raise ValueError("Give either where= or heights=, not both.")
        self.name = name
        self.id = id or "a_" + hashlib.sha1(f"area/{name}".encode("utf-8")).hexdigest()[:10]
        self.circle, self.corners = circle, corners
        self.heights = geom.WHERE_HEIGHTS.get(where) or heights

    def build(self, studio=None):
        d = {"id": self.id, "name": self.name}
        if self.circle is not None:
            x, z, r = self.circle
            d.update(shape="circle", center=[x, z], radius=r)
        else:
            d.update(shape="polygon", points=geom.simplify([[x, z] for x, z in self.corners]))
        if self.heights:
            d["minY"], d["maxY"] = self.heights
        return d


LookupError = LookupError  # noqa: A001  (named here so scripts can catch banter.LookupError)
