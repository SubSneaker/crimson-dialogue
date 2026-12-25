"""Packs > Outlaw scripts: private writing desk for the 58 outlaws of the game's bounty notices, with optional one-click
publishing into any editable pack.

Nothing here touches a pack, the game's file or ElevenLabs until you explicitly click:
  - "Make a take"     -> /api/voice/generate
  - "Add to pack"     -> /api/outlaws/<id>/publish   (creates/updates custom lines + dialogue in your chosen pack)
  - "Remove from pack"-> /api/outlaws/<id>/unpublish (deletes that dialogue & its unused lines; keeps drafts & takes)

Each outlaw draft keeps one or more scripts:
  scripts   [{id, moment, lines, rules, notes, reviewed, pack?, published?}]
            id         stable id per script ("s1" for the seeded suggestion, "s..." for scripts you add)
            moment     notice | pickup | load | ride | handover | after
            lines      [{id, speaker, text, take?}]   take: voice_api take made for "outlaw:<outlaw id>:<line id>"
            rules      {trigger, when, repeat}        same form as a dialogue's (triggers.json, checked by convs.py)
            notes, reviewed
            pack       chosen destination pack id (optional; UI suggests Kliff: Quests for solo / Companions for multi)
            published  {pack, conversationId, lines: {<line id>: {recId, take}}} when added to a pack
  revision  optimistic concurrency counter per outlaw

Old drafts saved with a single script at top level ({moment, lines, rules, notes, reviewed}) are read transparently as
a one-element scripts list with id "s1", and PUT still accepts that legacy shape too.
"""
import copy
import json
import os
from pathlib import Path
import re
import sqlite3
import threading

import convs
import recordings as rec_mod
from recordings import _write_json_atomic


MOMENTS = ("notice", "pickup", "load", "ride", "handover", "after")
MOMENT_SHORT = {
    "notice": "Reading the notice",
    "pickup": "On pickup",
    "load": "Loading the mount",
    "ride": "On the way back",
    "handover": "After handover",
    "after": "After the fact",
}
SPEAKERS = ("Kliff", "Damian", "Oongka")
REPEATS = ("once", "limited", "always")
ID_RE = re.compile(r"[a-zA-Z0-9_-]{1,48}")
TAKE_RE = re.compile(r"tk_[0-9a-zA-Z]{4,40}")
PACK_RE = re.compile(r"[a-zA-Z0-9_-]{1,64}")
# the step of a bounty quest each moment belongs to (the quest log's step names)
STEP_OF = {
    "notice": re.compile(r"read the bounty notice", re.I),
    "pickup": re.compile(r"^(apprehend|catch|capture)", re.I),
    "load": re.compile(r"^(apprehend|catch|capture)", re.I),
    "ride": re.compile(r"^(apprehend|catch|capture)", re.I),
    "handover": re.compile(r"^turn ", re.I),
}


def default_rules(seed, moment, context=None, distance=10):
    """The suggested start and conditions for a script at one moment of the hunt."""
    mission = seed["mission"]
    read_step = (context or {}).get("readStep")
    when, trigger = {}, {"kind": "manual"}
    carry = {"missionsActive": [mission], "bountyMaxDistance": distance}
    if moment == "notice":
        # right after the step "Read the bounty notice"; a notice without that step: when its quest part starts
        trigger = ({"kind": "quest_completed", "quests": [], "missions": [read_step]} if read_step
                   else {"kind": "quest_started", "quests": [], "missions": [mission]})
    elif moment == "pickup":
        trigger = {"kind": "bounty_pickup"}
        when = dict(carry, bountyCarry="player")
    elif moment == "load":
        trigger = {"kind": "bounty_load"}
        when = dict(carry, bountyCarry="mount")
    elif moment == "ride":
        trigger = {"kind": "interval", "minMinutes": 1, "maxMinutes": 3}
        when = dict(carry, bountyCarry="mount", combat="calm")
    elif moment == "handover":
        trigger = {"kind": "quest_completed", "quests": [], "missions": [mission]}
    elif moment == "after":
        # later on the road once the bounty is finished, whenever the speakers are actually together
        trigger = {"kind": "interval", "minMinutes": 5, "maxMinutes": 15}
        when = {"missionsDone": [mission], "combat": "calm"}
    order = ("missionsActive", "missionsDone", "bountyCarry", "bountyMaxDistance", "combat")
    return {
        "trigger": trigger,
        "extraTriggers": [],
        "when": {k: when[k] for k in order if k in when},
        "repeat": {"mode": "once", "times": 1, "cooldownMinutes": 0},
        "chancePercent": 100,
        "priority": 0,
        "do": [],
    }


def _suggested_pack(script, packs, default_pack):
    """Default destination pack for all outlaw lines and dialogues: the dedicated Outlaws pack."""
    ids = [p["id"] for p in packs]
    for p in packs:
        if p["id"] == "outlaws" or (p.get("name") or "").strip().lower() == "outlaws":
            return p["id"]
    if default_pack in ids:
        return default_pack
    return ids[0] if ids else "outlaws"


class OutlawScripts:
    def __init__(self, data_dir, error, spec=None, catalog_path=None, app=None):
        self.path = Path(data_dir) / "outlaw-drafts.json"
        self.error = error
        self.app = app
        self.lock = threading.RLock()
        self.spec = spec or convs.load_spec(os.path.join(os.path.dirname(os.path.abspath(__file__)), "triggers.json"))
        self.catalog_path = str(catalog_path or Path(data_dir) / "catalog.db")
        self.seeds = {r["id"]: r for r in json.loads(Path(__file__).with_name("outlaws.json").read_text(encoding="utf-8"))}
        self._context, self._context_key = {}, None

    def _read(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise self.error(500, "Cannot read outlaw drafts. The original file was left intact.") from exc

    # ------------------------------------------------------------ what the game says about each outlaw
    def contexts(self):
        """{outlaw id: context}; read again when the catalogue file changes. Empty contexts without a catalogue."""
        try:
            st = os.stat(self.catalog_path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            return {k: {} for k in self.seeds}
        if key == self._context_key:
            return self._context
        out = {}
        try:
            db = sqlite3.connect("file:" + self.catalog_path.replace("\\", "/") + "?mode=ro", uri=True)
        except sqlite3.Error:
            return {k: {} for k in self.seeds}
        try:
            for oid, seed in self.seeds.items():
                out[oid] = self._context_of(db, oid, seed)
        except sqlite3.Error:
            out = {k: {} for k in self.seeds}
        finally:
            db.close()
        self._context, self._context_key = out, key
        return out

    @staticmethod
    def _context_of(db, oid, seed):
        ctx = {}
        k = db.execute("select description from knowledge where key=?", (int(oid),)).fetchone()
        if k and k[0]:
            parts = [p.strip() for p in k[0].split("\n\n") if p.strip()]
            facts = {}
            if parts and ":" in parts[0]:
                for row in parts[0].split("\n"):
                    name, _, value = row.partition(":")
                    if value.strip():
                        facts[name.strip()] = value.strip()
                parts = parts[1:]
            by = parts.pop()[1:].strip(" -—") if parts and parts[-1].startswith(("—", "-")) else ""
            text = "\n\n".join(parts)
            ctx["notice"] = {"text": text, "by": by, "lastSeen": facts.get("Last Seen", ""),
                             "looks": " · ".join(x for x in (facts.get("Age"), facts.get("Race"),
                                                             (facts.get("Build") + " build") if facts.get("Build") else "") if x)}
            low = text.lower()
            ctx["pronoun"] = "her" if re.search(r"\b(deliver|capture) her\b|\bshe\b", low) else "him"
        m = db.execute("select en, quest, todo, after from missions where key=?", (seed["mission"],)).fetchone()
        if m:
            q = db.execute("select en from quests where key=?", (m[1],)).fetchone()
            ctx.update(mission=m[0] or seed["quest"], group=(q[0] if q else "") or "", summary=m[2] or "", ending=m[3] or "")
            steps = db.execute("select key, en from missions where parent=? order by step_index", (seed["mission"],)).fetchall()
            ctx["steps"] = [{"key": s[0], "name": s[1]} for s in steps if s[1]]
            read = next((s["key"] for s in ctx["steps"] if STEP_OF["notice"].search(s["name"])), None)
            if read:
                ctx["readStep"] = read
        return ctx

    # ------------------------------------------------------------ packs info (editable packs & live published state)
    def _editable_packs(self):
        if not self.app:
            return [], ""
        listing = self.app.library.listing()
        editable = [{"id": p["id"], "name": p.get("name") or p["id"]}
                    for p in listing.get("packs") or [] if not p.get("readOnly")]
        return editable, listing.get("defaultPack") or ""

    def _outlaws_pack_id(self, create=False):
        if not self.app:
            return "outlaws"
        packs, _ = self._editable_packs()
        for p in packs:
            if p["id"] == "outlaws" or (p.get("name") or "").strip().lower() == "outlaws":
                return p["id"]
        if not create:
            return "outlaws"
        p = self.app.library.create_pack("Outlaws", tier="yours",
                                         description="Outlaw bounty dialogue and companion reactions.")
        return p["id"]

    def _scripts_for(self, seed, saved, ctx):
        """Normalize a stored outlaw entry (new multi-script or legacy single-script or unsaved) into a list of scripts."""
        if not saved:
            return [{
                "id": "s1",
                "moment": seed["moment"],
                "lines": copy.deepcopy(seed["lines"]),
                "rules": self._clean_rules(default_rules(seed, seed["moment"], ctx)),
                "notes": "",
                "reviewed": False,
            }]
        if isinstance(saved.get("scripts"), list) and saved["scripts"]:
            out = []
            for idx, sc in enumerate(saved["scripts"]):
                s = copy.deepcopy(sc)
                s.setdefault("id", f"s{idx + 1}")
                s.setdefault("notes", "")
                s["reviewed"] = s.get("reviewed") is True
                if not s.get("rules"):
                    s["rules"] = self._clean_rules(default_rules(seed, s.get("moment", seed["moment"]), ctx))
                out.append(s)
            return out
        # legacy single-script draft
        moment = saved.get("moment", seed["moment"])
        distance = saved.get("distance", 10)
        rules = copy.deepcopy(saved.get("rules")) if saved.get("rules") else self._clean_rules(
            default_rules(seed, moment, ctx, distance if type(distance) is int and 1 <= distance <= 5000 else 10))
        sc = {
            "id": "s1",
            "moment": moment,
            "lines": copy.deepcopy(saved.get("lines") or seed["lines"]),
            "rules": rules,
            "notes": saved.get("notes", ""),
            "reviewed": saved.get("reviewed") is True,
        }
        if saved.get("pack"):
            sc["pack"] = saved["pack"]
        if saved.get("published"):
            sc["published"] = copy.deepcopy(saved["published"])
        return [sc]

    def _enrich_published(self, sc, convs_by_id, pack_names):
        pub = sc.get("published")
        if not isinstance(pub, dict) or not pub.get("conversationId"):
            return sc
        cid = pub["conversationId"]
        conv = convs_by_id.get(cid)
        pub = copy.deepcopy(pub)
        pub["exists"] = conv is not None
        if conv is not None:
            pub["pack"] = conv.get("pack") or pub.get("pack") or ""
            pub["name"] = conv.get("name") or ""
        pub["packName"] = pack_names.get(pub.get("pack") or "", pub.get("pack") or "")
        sc["published"] = pub
        return sc

    # ------------------------------------------------------------ the page's list
    def listing(self, voice):
        packs, default_pack = self._editable_packs()
        pack_names = {p["id"]: p["name"] for p in packs}
        convs_by_id = {}
        if self.app:
            with self.app.library.pinned():
                all_convs, _areas, _rots = self.app.store.everything()
                convs_by_id = {c["id"]: c for c in all_convs}
                for pid, f in self.app.library.facts().items():
                    pack_names.setdefault(pid, f.get("name") or pid)
        with self.lock:
            changes = self._read()
            contexts = self.contexts()
            items = []
            for seed in self.seeds.values():
                ctx = contexts.get(seed["id"], {})
                presets = {m: self._clean_rules(default_rules(seed, m, ctx)) for m in MOMENTS}
                saved = changes.get(seed["id"])
                scripts = self._scripts_for(seed, saved, ctx)
                for sc in scripts:
                    self._enrich_published(sc, convs_by_id, pack_names)
                    if not sc.get("pack"):
                        sc["pack"] = (sc.get("published") or {}).get("pack") or _suggested_pack(sc, packs, default_pack)
                # real Studio dialogues linked to this outlaw (explicit list + any previously published script)
                raw_cids = list((saved or {}).get("conversations") or [])
                for sc in scripts:
                    cid = (sc.get("published") or {}).get("conversationId")
                    if cid and cid not in raw_cids:
                        raw_cids.append(cid)
                live_cids = [cid for cid in raw_cids if cid in convs_by_id] if self.app else raw_cids
                adopted = bool((saved or {}).get("adopted")) or any((sc.get("published") or {}).get("exists") for sc in scripts)
                first = scripts[0]
                item = {
                    **seed,
                    "revision": (saved or {}).get("revision", 0),
                    "reviewed": (saved or {}).get("reviewed") if isinstance((saved or {}).get("reviewed"), bool) else all(s["reviewed"] for s in scripts),
                    "notes": first["notes"],
                    "moment": first["moment"],
                    "lines": first["lines"],
                    "rules": first["rules"],
                    "scripts": scripts,
                    "conversationIds": live_cids,
                    "adopted": adopted,
                    "original": {"lines": seed["lines"], "moment": seed["moment"]},
                    "context": ctx,
                    "presets": presets,
                }
                items.append(item)
        takes = [t for t in voice.takes()["items"] if (t.get("forUse") or "").startswith("outlaw:")]
        return {"items": items, "takes": takes, "packs": packs, "defaultPack": default_pack,
                "outlawsPackId": self._outlaws_pack_id(create=False)}

    # ------------------------------------------------------------ validation & saving
    def _clean_rules(self, rules):
        if not isinstance(rules, dict):
            raise self.error(400, "Choose when this script plays.")
        trig = rules.get("trigger")
        if isinstance(trig, dict) and trig.get("kind") == "rotation":
            raise self.error(400, "A script cannot wait for a rotation here. Pick another start.")
        raw_rep = rules.get("repeat") if isinstance(rules.get("repeat"), dict) else {"mode": "once", "times": 1, "cooldownMinutes": 0}
        if "mode" not in raw_rep:
            raw_rep = dict(raw_rep, mode="once")
        payload = {
            "id": "x",
            "name": "Outlaw",
            "steps": [],
            "trigger": trig if isinstance(trig, dict) else {"kind": "manual"},
            "extraTriggers": rules.get("extraTriggers") if "extraTriggers" in rules else [],
            "when": rules.get("when") if isinstance(rules.get("when"), dict) else {},
            "repeat": raw_rep,
            "chancePercent": rules.get("chancePercent", 100),
            "priority": rules.get("priority", 0),
            "do": rules.get("do") if "do" in rules else [],
        }
        try:
            cleaned = convs.clean(payload, self.spec)
        except convs.ValidationError as ex:
            raise self.error(400, " ".join(dict.fromkeys(ex.errors.values()))) from ex
        out = {
            "trigger": cleaned["trigger"],
            "when": cleaned["when"],
            "repeat": cleaned["repeat"],
            "chancePercent": cleaned["chancePercent"],
            "priority": cleaned["priority"],
        }
        if cleaned.get("extraTriggers"):
            out["extraTriggers"] = cleaned["extraTriggers"]
        if cleaned.get("do"):
            out["do"] = cleaned["do"]
        return out

    def _clean_script(self, key, raw, existing_by_id, seen_lines, ctx):
        if not isinstance(raw, dict) or raw.get("moment") not in MOMENTS:
            raise self.error(400, "Choose when this scene belongs.")
        sid = raw.get("id") or "s1"
        if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
            raise self.error(400, "Invalid script id.")
        lines, notes = raw.get("lines"), raw.get("notes", "")
        if not isinstance(notes, str) or len(notes) > 2000:
            raise self.error(400, "Keep notes under 2,001 characters.")
        if not isinstance(lines, list) or not 1 <= len(lines) <= 40:
            raise self.error(400, "Keep 1 to 40 lines in a script.")
        clean = []
        for row in lines:
            if (not isinstance(row, dict) or row.get("speaker") not in SPEAKERS
                    or not isinstance(row.get("text"), str) or len(row["text"]) > 1000
                    or not isinstance(row.get("id"), str) or not ID_RE.fullmatch(row["id"])
                    or row["id"] in seen_lines):
                raise self.error(400, "Check the speaker and words on each line. Each line allows 1,000 characters.")
            take = row.get("take")
            if take not in (None, "") and not (isinstance(take, str) and TAKE_RE.fullmatch(take)):
                raise self.error(400, "That take cannot be picked. Make a new take for the line.")
            seen_lines.add(row["id"])
            clean.append(dict({k: row[k] for k in ("id", "speaker", "text")}, **({"take": take} if take else {})))
        prev = existing_by_id.get(sid) or {}
        if "rules" in raw:
            rules = self._clean_rules(raw["rules"])
        else:
            distance = raw.get("distance", prev.get("distance", 10))
            rules = prev.get("rules") if (prev.get("rules") and "distance" not in raw) else self._clean_rules(default_rules(
                self.seeds[key], raw["moment"], ctx,
                distance if type(distance) is int and 1 <= distance <= 5000 else 10))
        reviewed = raw.get("reviewed") is True
        if reviewed and any(not x["text"].strip() for x in clean):
            raise self.error(400, "Fill in or remove empty lines before marking this script reviewed.")
        out = dict(id=sid, moment=raw["moment"], reviewed=reviewed, notes=notes, lines=clean, rules=rules)
        pack = raw.get("pack")
        if isinstance(pack, str) and pack:
            if not PACK_RE.fullmatch(pack):
                raise self.error(400, "Choose a valid pack.")
            out["pack"] = pack
        # server owns the `published` link so a stale client save never wipes or forges it
        if prev.get("published"):
            out["published"] = copy.deepcopy(prev["published"])
        return out

    def save(self, key, data):
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        if not isinstance(data, dict):
            raise self.error(400, "Invalid script data.")
        ctx = self.contexts().get(key, {})
        with self.lock:
            changes = self._read()
            existing_entry = changes.get(key) or {}
            current = existing_entry.get("revision", 0)
            if data.get("revision") != current:
                raise self.error(409, "Edited in another window. Copy your changes before reloading.")
            existing_scripts = self._scripts_for(self.seeds[key], existing_entry, ctx) if existing_entry else []
            existing_by_id = {s["id"]: s for s in existing_scripts}
            if "scripts" in data and not any(k in data for k in ("moment", "lines", "rules")):
                raw_scripts = data.get("scripts")
                if not isinstance(raw_scripts, list) or not 1 <= len(raw_scripts) <= 20:
                    raise self.error(400, "Keep 1 to 20 scripts for an outlaw.")
            else:
                # legacy single-script PUT payload
                raw_scripts = [dict(data, id="s1")]
            seen_sids, seen_lines, clean_scripts = set(), set(), []
            for raw in raw_scripts:
                sc = self._clean_script(key, raw, existing_by_id, seen_lines, ctx)
                if sc["id"] in seen_sids:
                    raise self.error(400, "Duplicate script id.")
                seen_sids.add(sc["id"])
                clean_scripts.append(sc)
            entry_out = {"revision": current + 1, "scripts": clean_scripts}
            if existing_entry.get("conversations"):
                entry_out["conversations"] = list(existing_entry["conversations"])
            if existing_entry.get("adopted"):
                entry_out["adopted"] = True
            if "outlawReviewed" in data:
                entry_out["reviewed"] = data["outlawReviewed"] is True
            changes[key] = entry_out
            _write_json_atomic(str(self.path), changes)
            return {"revision": current + 1, "rules": clean_scripts[0]["rules"], "scripts": clean_scripts}

    # ------------------------------------------------------------ real dialogues in the Outlaws pack
    def create_dialogue(self, key, body=None):
        """POST /api/outlaws/<key>/dialogues {moment?, fromSuggestion?, pack?}: create a real Studio dialogue in the
        Outlaws pack (by default), either seeded from the outlaw's suggestion (as silent custom lines, no credits used)
        or a new dialogue pre-configured for the chosen moment of this outlaw's bounty."""
        if not self.app:
            raise self.error(500, "Packs are not available here.")
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        b = body if isinstance(body, dict) else {}
        seed = self.seeds[key]
        ctx = self.contexts().get(key, {})
        from_sugg = bool(b.get("fromSuggestion"))
        pack = str(b.get("pack") or "").strip()
        if pack:
            if not self.app.library.writable(pack):
                raise self.error(400, "Pick one of your editable packs.")
        else:
            pack = self._outlaws_pack_id(create=True)
        with self.lock:
            changes = self._read()
            entry = changes.get(key) or {}
            scripts = self._scripts_for(seed, entry if entry else None, ctx)
            created_recs = []
            steps = []
            try:
                if from_sugg:
                    sc = scripts[0]
                    moment = sc.get("moment", seed["moment"])
                    rules = copy.deepcopy(sc.get("rules") or self._clean_rules(default_rules(seed, moment, ctx)))
                    notes = sc.get("notes") or ""
                    lines = sc.get("lines") or seed["lines"]
                    for idx, l in enumerate(lines):
                        text = (l.get("text") or "").strip()
                        if not text:
                            continue
                        speaker = l.get("speaker") if l.get("speaker") in SPEAKERS else "Kliff"
                        rec = None
                        tid = l.get("take")
                        if tid:
                            try:
                                take = self.app.voice.get_take(tid)
                                if take.get("speaker") == speaker and (take.get("text") or "").strip() == text:
                                    made = self.app.voice.new_line_from_take(
                                        tid, {"pack": pack, "speaker": speaker, "lang": "eng",
                                              "caption": rec_mod.strip_tags(text)})["line"]
                                    created_recs.append(made["id"])
                                    rec = self.app.recordings.store.get(made["id"])
                            except Exception:
                                rec = None
                        if rec is None:
                            rec = self.app.recordings.store.add_text(
                                speaker=speaker, caption=text, caption_language="eng", pack=pack)
                            created_recs.append(rec["id"])
                        steps.append({
                            "speaker": rec["speaker"],
                            "voice": rec["voice"],
                            "lineKey": rec["lineKey"],
                            "durationMs": int(rec.get("durationMs") or 0),
                            "soundFormat": rec_mod.SOUND_FORMAT,
                            "pauseBeforeMs": 0 if idx == 0 else 400,
                        })
                    speakers = list(dict.fromkeys(s["speaker"] for s in steps))
                    when = copy.deepcopy(rules.get("when") or {})
                    if speakers:
                        when["present"] = list(dict.fromkeys(list(when.get("present") or []) + speakers))
                    conv_name = f"Outlaw: {seed['name']} ({MOMENT_SHORT.get(moment, moment)})"
                else:
                    moment = str(b.get("moment") or "notice")
                    if moment == "blank":
                        rules = self._clean_rules({
                            "trigger": {"kind": "manual"},
                            "when": {"missionsActive": [seed["mission"]]},
                            "repeat": {"mode": "once", "times": 1, "cooldownMinutes": 0},
                        })
                        conv_name = f"Outlaw: {seed['name']}"
                    elif moment in MOMENTS:
                        rules = self._clean_rules(default_rules(seed, moment, ctx))
                        conv_name = f"Outlaw: {seed['name']} ({MOMENT_SHORT[moment]})"
                    else:
                        raise self.error(400, "Choose a valid moment.")
                    when = copy.deepcopy(rules.get("when") or {})
                    notes = ""
                conv = self.app.store.create({
                    "name": conv_name,
                    "pack": pack,
                    "trigger": copy.deepcopy(rules.get("trigger") or {"kind": "manual"}),
                    "extraTriggers": copy.deepcopy(rules.get("extraTriggers") or []),
                    "when": when,
                    "repeat": copy.deepcopy(rules.get("repeat") or {"mode": "once", "times": 1, "cooldownMinutes": 0}),
                    "chancePercent": rules.get("chancePercent", 100),
                    "priority": rules.get("priority", 0),
                    "do": copy.deepcopy(rules.get("do") or []),
                    "steps": steps,
                    "notes": notes,
                })
            except Exception:
                for rid in created_recs:
                    try:
                        self.app.recordings.store.delete(rid)
                    except Exception:
                        pass
                raise
            cids = list(entry.get("conversations") or [])
            if conv["id"] not in cids:
                cids.append(conv["id"])
            current = entry.get("revision", 0)
            entry_out = {
                "revision": current + 1,
                "scripts": scripts,
                "conversations": cids,
                "adopted": bool(entry.get("adopted")) or from_sugg,
            }
            if isinstance(entry.get("reviewed"), bool):
                entry_out["reviewed"] = entry["reviewed"]
            changes[key] = entry_out
            _write_json_atomic(str(self.path), changes)
            pub = self.app.publish()
            return {"item": conv, "conversationIds": cids, "adopted": entry_out["adopted"],
                    "revision": current + 1, "pack": pack, "packs": self.app.packs_info(), "publish": pub}

    def link_dialogue(self, key, body):
        """POST /api/outlaws/<key>/link {conversationId, remove?}: attach or detach a real Studio dialogue to an outlaw."""
        if not self.app:
            raise self.error(500, "Packs are not available here.")
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        cid = str((body or {}).get("conversationId") or "").strip()
        if not cid:
            raise self.error(400, "Missing conversation id.")
        remove = bool((body or {}).get("remove"))
        ctx = self.contexts().get(key, {})
        with self.lock:
            changes = self._read()
            entry = changes.get(key) or {}
            scripts = self._scripts_for(self.seeds[key], entry if entry else None, ctx)
            cids = list(entry.get("conversations") or [])
            if remove:
                cids = [x for x in cids if x != cid]
            elif cid not in cids:
                cids.append(cid)
            current = entry.get("revision", 0)
            entry_out = {"revision": current + 1, "scripts": scripts, "conversations": cids}
            if entry.get("adopted"):
                entry_out["adopted"] = True
            if isinstance(entry.get("reviewed"), bool):
                entry_out["reviewed"] = entry["reviewed"]
            changes[key] = entry_out
            _write_json_atomic(str(self.path), changes)
            return {"revision": current + 1, "conversationIds": cids}

    def set_reviewed(self, key, body):
        """POST /api/outlaws/<key>/reviewed {reviewed: bool}: mark an outlaw reviewed without touching dialogues."""
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        val = bool((body or {}).get("reviewed"))
        ctx = self.contexts().get(key, {})
        with self.lock:
            changes = self._read()
            entry = changes.get(key) or {}
            scripts = self._scripts_for(self.seeds[key], entry if entry else None, ctx)
            current = entry.get("revision", 0)
            entry_out = dict(entry, revision=current + 1, scripts=scripts, reviewed=val)
            changes[key] = entry_out
            _write_json_atomic(str(self.path), changes)
            return {"revision": current + 1, "reviewed": val}

    # ------------------------------------------------------------ publishing a script into an editable pack
    def publish_script(self, key, body):
        """POST /api/outlaws/<key>/publish {scriptId, pack}: create or update custom lines + dialogue in `pack`."""
        if not self.app:
            raise self.error(500, "Packs are not available here.")
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        if not isinstance(body, dict):
            raise self.error(400, "Choose which script and pack to add to.")
        sid = str(body.get("scriptId") or "s1")
        pack = str(body.get("pack") or "").strip()
        if not pack or not self.app.library.writable(pack):
            raise self.error(400, "Pick one of your editable packs first. The Original Pack cannot be edited here.")
        seed = self.seeds[key]
        ctx = self.contexts().get(key, {})
        with self.lock:
            changes = self._read()
            entry = changes.get(key)
            scripts = self._scripts_for(seed, entry, ctx)
            sc = next((s for s in scripts if s["id"] == sid), None)
            if sc is None:
                raise self.error(404, "That script no longer exists.")
            lines = sc.get("lines") or []
            if not lines or any(not (l.get("text") or "").strip() for l in lines):
                raise self.error(400, "Fill in every line before adding this script to a pack.")
            # verify every line has a picked take matching its speaker and words
            resolved = []
            for idx, l in enumerate(lines, 1):
                tid = l.get("take")
                if not tid:
                    raise self.error(400, f"Pick a voice take for line {idx} before adding this script to a pack.")
                take = self.app.voice.get_take(tid)
                if take.get("speaker") != l["speaker"] or (take.get("text") or "").strip() != l["text"].strip():
                    raise self.error(400, f"Line {idx}'s picked take was made for other words or another speaker. Make a new take or pick a matching one.")
                resolved.append((l, take))
            prev_pub = sc.get("published") if isinstance(sc.get("published"), dict) else {}
            prev_lines = prev_pub.get("lines") if isinstance(prev_pub.get("lines"), dict) else {}
            created_recs = []
            new_pub_lines = {}
            steps = []
            try:
                for idx, (l, take) in enumerate(resolved):
                    lid, tid = l["id"], take["id"]
                    caption = rec_mod.strip_tags(l["text"]).strip()
                    prev_info = prev_lines.get(lid) if isinstance(prev_lines.get(lid), dict) else None
                    rec = None
                    if prev_info and prev_info.get("recId"):
                        try:
                            existing_rec = self.app.recordings.store.get(prev_info["recId"])
                            if self.app.library.writable(existing_rec.get("pack") or ""):
                                if (existing_rec.get("pack") or "") != pack:
                                    existing_rec = self.app.recordings.store.move(existing_rec["id"], pack)
                                if existing_rec.get("voiceTake") != tid or existing_rec.get("speaker") != l["speaker"]:
                                    self.app.voice.use_take(tid, existing_rec["id"])
                                self.app.recordings.store.update(
                                    existing_rec["id"],
                                    {"captions": {"eng": caption},
                                     "name": caption if len(caption) <= 60 else caption[:59].rstrip() + "…"})
                                rec = self.app.recordings.store.get(existing_rec["id"])
                        except (rec_mod.NotFound, rec_mod.RecordingError):
                            rec = None
                    if rec is None:
                        made = self.app.voice.new_line_from_take(
                            tid, {"pack": pack, "speaker": l["speaker"], "lang": "eng", "caption": caption})["line"]
                        created_recs.append(made["id"])
                        rec = self.app.recordings.store.get(made["id"])
                    new_pub_lines[lid] = {"recId": rec["id"], "take": tid}
                    steps.append({
                        "speaker": rec["speaker"],
                        "voice": rec["voice"],
                        "lineKey": rec["lineKey"],
                        "durationMs": int(rec.get("durationMs") or 0),
                        "soundFormat": rec_mod.SOUND_FORMAT,
                        "pauseBeforeMs": 0 if idx == 0 else 400,
                    })
                speakers = list(dict.fromkeys(l["speaker"] for l in lines))
                r = sc.get("rules") or {}
                when = copy.deepcopy(r.get("when") or {})
                when["present"] = list(dict.fromkeys(list(when.get("present") or []) + speakers))
                conv_name = f"Outlaw: {seed['name']} ({MOMENT_SHORT.get(sc['moment'], sc['moment'])})"
                conv_payload = {
                    "name": conv_name,
                    "pack": pack,
                    "trigger": copy.deepcopy(r.get("trigger") or {"kind": "manual"}),
                    "extraTriggers": copy.deepcopy(r.get("extraTriggers") or []),
                    "when": when,
                    "repeat": copy.deepcopy(r.get("repeat") or {"mode": "once", "times": 1, "cooldownMinutes": 0}),
                    "chancePercent": r.get("chancePercent", 100),
                    "priority": r.get("priority", 0),
                    "do": copy.deepcopy(r.get("do") or []),
                    "steps": steps,
                    "notes": sc.get("notes") or "",
                }
                existing_cid = prev_pub.get("conversationId")
                existing_conv = self.app.store.get(existing_cid) if existing_cid else None
                if existing_conv is not None and self.app.library.writable(existing_conv.get("pack") or ""):
                    conv = self.app.store.update(existing_cid, conv_payload)
                else:
                    conv = self.app.store.create(conv_payload)
            except Exception:
                for rid in created_recs:
                    try:
                        self.app.recordings.store.delete(rid)
                    except Exception:
                        pass
                raise
            # clean up any previously published custom lines removed from this script if nothing else uses them
            kept_rids = {v["recId"] for v in new_pub_lines.values()}
            usage = self.app.store.usage()
            for old_info in prev_lines.values():
                old_rid = old_info.get("recId") if isinstance(old_info, dict) else None
                if old_rid and old_rid not in kept_rids:
                    self._delete_rec_if_unused(old_rid, usage)
            sc["pack"] = pack
            sc["published"] = {"pack": pack, "conversationId": conv["id"], "lines": new_pub_lines}
            current = (entry or {}).get("revision", 0)
            changes[key] = {"revision": current + 1, "scripts": scripts}
            _write_json_atomic(str(self.path), changes)
            pub_res = self.app.publish()
            facts = self.app.library.facts()
            pack_names = {pid: f.get("name") or pid for pid, f in facts.items()}
            enriched = self._enrich_published(copy.deepcopy(sc), {conv["id"]: conv}, pack_names)
            return {"revision": current + 1, "script": enriched, "conversation": conv, "publish": pub_res}

    def unpublish_script(self, key, body):
        """POST /api/outlaws/<key>/unpublish {scriptId}: remove the dialogue from its pack; keep draft & takes."""
        if not self.app:
            raise self.error(500, "Packs are not available here.")
        if key not in self.seeds:
            raise self.error(404, "Unknown outlaw.")
        sid = str((body or {}).get("scriptId") or "s1")
        seed = self.seeds[key]
        ctx = self.contexts().get(key, {})
        with self.lock:
            changes = self._read()
            entry = changes.get(key)
            scripts = self._scripts_for(seed, entry, ctx)
            sc = next((s for s in scripts if s["id"] == sid), None)
            if sc is None:
                raise self.error(404, "That script no longer exists.")
            pub = sc.get("published")
            if not isinstance(pub, dict) or not pub.get("conversationId"):
                raise self.error(400, "This script has not been added to a pack yet.")
            cid = pub["conversationId"]
            existing = self.app.store.get(cid)
            if existing is not None:
                if not self.app.library.writable(existing.get("pack") or ""):
                    raise self.error(400, "That dialogue is in a read-only pack and cannot be removed here.")
                self.app.store.delete(cid)
            usage = self.app.store.usage()
            for info in (pub.get("lines") or {}).values():
                rid = info.get("recId") if isinstance(info, dict) else None
                if rid:
                    self._delete_rec_if_unused(rid, usage)
            sc.pop("published", None)
            current = (entry or {}).get("revision", 0)
            changes[key] = {"revision": current + 1, "scripts": scripts}
            _write_json_atomic(str(self.path), changes)
            return {"revision": current + 1, "script": copy.deepcopy(sc), "publish": self.app.publish()}

    def _delete_rec_if_unused(self, rid, usage):
        try:
            rec = self.app.recordings.store.get(rid)
        except rec_mod.NotFound:
            return
        if not self.app.library.writable(rec.get("pack") or ""):
            return
        if usage.get("lineIn", {}).get(rec.get("lineKey")):
            return
        try:
            self.app.recordings.store.delete(rid)
        except Exception:
            pass
