"""Conversations, drawn areas and rotations: checking them against the bridge contract (2), and keeping them
(Store, over one file or over the packs of packs.py).

Everything that decides what a valid conversation is comes from triggers.json (kinds of trigger,
conditions, game settings), so the page, the checks here and the scripts never disagree.
Conversations saved by version 0.1 of the studio (contract 1: `conditions`, trigger `zone`) are
converted when they are read; the file on disk is only rewritten on the next save, and the first
such save keeps a copy of the old file as conversations.v1.bak.json.

Bosses (web tool 0.6.8) are kept in a dialogue as they were picked: conditions `bossesBeaten` / `bossesNotBeaten` and the
start `boss_defeated`, each a list of {"boss": <key in the game's Bosses book>, "fight": <which fight, when it has several>}.
The plugin knows no bosses: bosses_for_plugin turns them into the quest steps the game marks each defeat with
(missionsDone / missionsNotDone, and the start "a quest or mission is finished"), from the game catalogue.

A rotation lists its members in order (`members`: conversations, single lines, whole packs). Whatever is in a
rotation plays through it. From web tool 0.8.0 (CONTRACT.md 6l) a dialogue's own start decides its part there
(member_role): a backup the rotation picks, a dialogue made for a particular moment of the rotation's start that plays
first at that moment, or one with another kind of start that plays at its own moment under the rotation's conditions
and switch; its own chance and "how often" always count. expand_rotations and as_member_for_plugin turn that into what
the plugin reads (CONTRACT.md 6a, 6l). Rotations saved before members existed are read with absorb_legacy_members.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time

import geom
from bridge import MAIN_SPEAKERS, write_json_atomic

CONTRACT = 2
HEARD = "heard"           # someone in the game (CONTRACT.md 6s): the one who said what the dialogue answers
STEP_SPEAKERS = ["controlled"] + MAIN_SPEAKERS + [HEARD]
REPEAT_MODES = ["once", "limited", "always"]
FLAG_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
ID_RE = re.compile(r"^c_[0-9A-Za-z_]{1,38}$")
AREA_ID_RE = re.compile(r"^a_[0-9A-Za-z_]{1,38}$")
ROT_ID_RE = re.compile(r"^r_[0-9A-Za-z_]{1,38}$")
DEFAULT_ROTATION_TRIGGER = {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}
MAX_KEY = 2 ** 53
MAX_TRIGGERS = 8          # main trigger + up to 7 extraTriggers (CONTRACT.md 6n, src\convo.inc kMaxTriggers)
CONTRACT1_TRIGGERS = {"manual", "interval", "combat_start", "combat_end"}
SPEAKER_NAMES = {"Kliff": "Kliff", "Oongka": "Oongka", "Damian": "Damiane", "controlled": "whoever you control",
                 HEARD: "someone in the game"}


def jcopy(o):
    """A deep copy of JSON data (dicts, lists and plain values): what copy.deepcopy gives for it, several times quicker
    (web tool 0.4.0: copying every pack with deepcopy, several times per request, was most of the time a save took)."""
    t = type(o)
    if t is dict:
        return {k: jcopy(v) for k, v in o.items()}
    if t is list:
        return [jcopy(v) for v in o]
    return o


def conv_triggers(conv):
    """All starts of a dialogue (or the single start of a rotation): [trigger] + extraTriggers."""
    if not isinstance(conv, dict):
        return []
    t = conv.get("trigger")
    out = [t] if isinstance(t, dict) else []
    extra = conv.get("extraTriggers")
    if isinstance(extra, list):
        out += [x for x in extra if isinstance(x, dict)]
    return out


def load_spec(path):
    """triggers.json as a dict: triggers, conditions, gameSettings, speakers, weatherKinds, dayPhases,
    temperatureStages. A field with "optionsFrom" (a "choices" field: weather kinds, parts of the day, stages of the
    body temperature) gets that list as its "options", so every reader (the checks here, the page, the scripts) sees the
    options in the field itself."""
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    spec.setdefault("conditions", [])
    spec.setdefault("gameSettings", [])
    spec.setdefault("weatherKinds", [])
    spec.setdefault("dayPhases", [])
    spec.setdefault("temperatureStages", [])
    for fd in [f for t in spec.get("triggers", []) for f in t.get("fields", [])] + spec["conditions"]:
        if fd.get("optionsFrom"):
            fd["options"] = [{"value": o["value"], "label": o["label"]} for o in spec.get(fd["optionsFrom"], [])]
    return spec


def load_triggers(path):
    return load_spec(path)["triggers"]


def default_settings(spec):
    return {s["name"]: s["default"] for s in spec["gameSettings"]}


class ValidationError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors


def _num(v, lo=None, hi=None, integer=True):
    if isinstance(v, bool) or v is None or v == "":
        raise ValueError
    n = float(v)
    if n != n or n in (float("inf"), float("-inf")):
        raise ValueError
    if integer:
        if not n.is_integer():
            raise ValueError
        n = int(n)
    elif n.is_integer():
        n = int(n)
    if lo is not None and n < lo or hi is not None and n > hi:
        raise ValueError
    return n


def _range_text(fd):
    if "min" in fd and "max" in fd:
        return f" from {fd['min']} to {fd['max']}"
    if "min" in fd:
        return f" of at least {fd['min']}"
    return ""


def _keys(v, what):
    """A list of game keys (numbers). Accepts numbers and digit strings; keeps the order, drops repeats."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError(f"Expected a list of {what}.")
    out = []
    for x in v:
        if isinstance(x, bool):
            raise ValueError(f"'{x}' is not a number from the list of {what}.")
        if isinstance(x, str) and x.strip().isdigit():
            x = int(x.strip())
        if isinstance(x, float) and x.is_integer():
            x = int(x)
        if not isinstance(x, int) or not 0 < x < MAX_KEY:
            raise ValueError(f"'{x}' is not a number from the list of {what}. Pick them from the list (or type their number).")
        if x not in out:
            out.append(x)
    return out


MEMORY_RE = re.compile(r"^cd_seq_[a-z0-9_]{1,73}$")


SCENE_RE = re.compile(r"^cd_[a-z0-9_]{1,77}$")
CUTSCENE_RE = re.compile(r"^cd_[a-z0-9_]{1,77}(#[1-9][0-9]?)?$")


def _scenes(v, cut=False):
    """A list of the game's scenes by the names of their files ("cd_seq_quest_bloodcoronation_3350_dlc", CONTRACT.md 6t);
    keeps the order, drops repeats. `cut`: of cutscenes, "<scene>" or "<scene>#2" (6u)."""
    v = [v] if isinstance(v, str) else v or []
    what = "cutscene" if cut else "scene"
    if not isinstance(v, list):
        raise ValueError(f"Expected a list of {what}s.")
    out = []
    for x in v:
        if not isinstance(x, str) or not (CUTSCENE_RE if cut else SCENE_RE).match(x.strip()):
            raise ValueError(f"'{x}' is not a {what} of the game. Pick them from the list.")
        if x.strip() not in out:
            out.append(x.strip())
    return out


def _memories(v):
    """A list of Visione memories by the game's scene name ("cd_seq_memory_sinkhole_0001", CONTRACT.md 6g); keeps the
    order, drops repeats."""
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        raise ValueError("Expected a list of Visione memories.")
    out = []
    for x in v:
        if not isinstance(x, str) or not MEMORY_RE.match(x.strip()):
            raise ValueError(f"'{x}' is not a Visione memory. Pick them from the list (their keys look like cd_seq_memory_sinkhole_0001).")
        if x.strip() not in out:
            out.append(x.strip())
    return out


FIGHT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def _bosses(v):
    """A list of picked bosses: {"boss": key, "fight": which fight} ("fight" left out = the boss's main fight; the
    catalogue lists the fights of each boss). A bare number is read as {"boss": number}. Keeps the order, drops
    repeats."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError("Expected a list of bosses.")
    out = []
    for x in v:
        if isinstance(x, (int, str)) and not isinstance(x, bool):
            x = {"boss": x}
        if not isinstance(x, dict):
            raise ValueError(f"'{x}' is not a boss. Pick bosses from the list.")
        extra = [k for k in x if k not in ("boss", "fight")]
        if extra:
            raise ValueError(f"A picked boss has only 'boss' and 'fight', not '{extra[0]}'.")
        k = x.get("boss")
        if isinstance(k, str) and k.strip().isdigit():
            k = int(k.strip())
        if isinstance(k, float) and k.is_integer():
            k = int(k)
        if isinstance(k, bool) or not isinstance(k, int) or not 0 < k < MAX_KEY:
            raise ValueError(f"'{x.get('boss')}' is not a boss. Pick bosses from the list.")
        item = {"boss": k}
        f = x.get("fight")
        if f not in (None, ""):
            if not isinstance(f, str) or not FIGHT_RE.match(f):
                raise ValueError(f"'{f}' is not a fight of a boss. Pick it from the list.")
            item["fight"] = f
        if item not in out:
            out.append(item)
    return out


def _speakers(v):
    if v is None:
        return []
    if not isinstance(v, list) or any(x not in MAIN_SPEAKERS for x in v):
        raise ValueError("Only Kliff, Oongka and Damiane (written Damian) can be picked here.")
    return [x for x in MAIN_SPEAKERS if x in v]


HEARD_NAME_RE = re.compile(r"^[a-z0-9_]{1,120}$")
MAX_HEARD = 200


def _heard_names(v, what):
    """Voices or line ids of the game (CONTRACT.md 6s), as the game's recordings are named: lower case."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError(f"Expected a list of {what}.")
    out = []
    for x in v:
        x = x.strip().lower() if isinstance(x, str) else ""
        if not HEARD_NAME_RE.match(x):
            raise ValueError(f"One of these is not one of the game's {what}. Pick them from the list.")
        if x not in out:
            out.append(x)
    if len(out) > MAX_HEARD:
        raise ValueError(f"Up to {MAX_HEARD} {what} in one start.")
    return out


def _characters(v):
    """Kinds of character heard in the game: [{"id": <the game's number>, "name"}]."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError("Expected a list of characters.")
    out = {}
    for x in v:
        n = x.get("id") if isinstance(x, dict) else x
        if isinstance(n, bool) or not isinstance(n, int) or not 0 < n <= 0xFFFFFFFF:
            raise ValueError("One of these is not a character of the game. Pick them from what was just heard.")
        out.setdefault(n, {"id": n, "name": str((x.get("name") if isinstance(x, dict) else "") or "")[:80]})
    if len(out) > MAX_HEARD:
        raise ValueError(f"Up to {MAX_HEARD} characters in one start.")
    return list(out.values())


def _flags(v):
    if v is None:
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[,\s]+", v) if x]
    if not isinstance(v, list):
        raise ValueError("Expected a list of flag names.")
    out = []
    for x in v:
        if not isinstance(x, str) or not FLAG_RE.match(x):
            raise ValueError(f"'{x}' is not a usable flag name: use letters, digits, _ - or . (up to 40, no spaces).")
        if x not in out:
            out.append(x)
    return out


def _areas(v, known=None):
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError("Expected a list of drawn areas.")
    out = []
    ids = (known or {}).get("areas")
    for x in v:
        if not isinstance(x, str) or not AREA_ID_RE.match(x):
            raise ValueError(f"'{x}' is not the id of a drawn area. Pick areas from the list.")
        if ids is not None and x not in ids:
            raise ValueError(f"The drawn area '{x}' does not exist (any more). Remove it, or draw it again on the Map tab.")
        if x not in out:
            out.append(x)
    return out


CLOCK_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")
CLOCK_HELP = "Use a time on the game's clock like 19:00 (hours 0 to 23, minutes 00 to 59; 24:00 is the end of the day)."


def clock(v):
    """A time on the game's clock as the plugin reads it: "HH:MM", 00:00 to 24:00 ("7:05" -> "07:05")."""
    m = CLOCK_RE.match(v) if isinstance(v, str) else None
    if not m:
        raise ValueError(CLOCK_HELP)
    h, mi = int(m.group(1)), int(m.group(2))
    if mi > 59 or h > 24 or (h == 24 and mi):
        raise ValueError(CLOCK_HELP)
    return f"{h:02d}:{mi:02d}"


def _choices(v, fd):
    """Any of a field's options (weather kinds, parts of the day, stages of the body temperature): a list, in the order
    of the options, no repeats."""
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        raise ValueError(f"{fd['label'].split(' (')[0]}: expected a list.")
    vals = [o["value"] for o in fd["options"]]
    bad = [x for x in v if x not in vals]
    if bad:
        raise ValueError(f"'{bad[0]}' is not one of: " + ", ".join(f"{o['value']} ({o['label']})" for o in fd["options"]) + ".")
    return [x for x in vals if x in v]


def _timewindow(v):
    """{"from": "HH:MM", "to": "HH:MM"} (CONTRACT.md 1, timeBetween), or None when neither time is given."""
    if v is None or v == {} or v == "":
        return None
    if not isinstance(v, dict):
        raise ValueError("Give a time to start and a time to end, like 19:00 and 05:00.")
    extra = [k for k in v if k not in ("from", "to")]
    if extra:
        raise ValueError(f"A time window has only 'from' and 'to', not '{extra[0]}'.")
    f, t = (str(v.get(k) or "").strip() for k in ("from", "to"))
    if not f and not t:
        return None
    if not f or not t:
        raise ValueError("Fill in both times: when the window starts and when it ends.")
    return {"from": clock(f), "to": clock(t)}


def time_window_words(w):
    """"between 19:00 and 05:00 (past midnight)" for a clean time window; "" when it is the whole day."""
    if not w or w["from"] == w["to"] or {w["from"], w["to"]} == {"00:00", "24:00"}:
        return ""
    past = w["to"] != "24:00" and w["to"] < w["from"]
    return f"between {w['from']} and {w['to']}" + (" (past midnight)" if past else "")


def _field(fd, v, errs, key, known=None):
    """Check one value against its description from triggers.json. Returns the clean value."""
    t = fd["type"]
    try:
        if t == "areas":
            return _areas(v, known)
        if t == "choices":
            return _choices(v, fd)
        if t == "timewindow":
            return _timewindow(v)
        if t == "bool":
            return bool(v)
        if t == "number":
            return _num(v, fd.get("min"), fd.get("max"), integer=fd.get("integer", False))
        if t == "choice":
            vals = [o["value"] for o in fd["options"]]
            if v not in vals:
                raise ValueError("Pick one of: " + ", ".join(o["label"] for o in fd["options"]) + ".")
            return v
        if t == "speakers":
            return _speakers(v)
        if t == "keys" and fd.get("catalog") == "memory":
            return _memories(v)
        if t == "keys" and fd.get("catalog") in ("scene", "cutscene"):
            return _scenes(v, fd["catalog"] == "cutscene")
        if t == "keys":
            return _keys(v, {"quest": "quests", "mission": "missions", "knowledge": "knowledge entries",
                             "region": "places"}[fd["catalog"]])
        if t == "voices":
            return _heard_names(v, "voices")
        if t == "heardlines":
            return _heard_names(v, "lines")
        if t == "cutline":          # one line of the picked cutscenes, "" = the beginning of the cutscene (6x)
            return (_heard_names([v], "lines") or [""])[0] if v else ""
        if t == "characters":
            return _characters(v)
        if t == "flags":
            return _flags(v)
        if t == "bosses":
            return _bosses(v)
    except (TypeError, ValueError) as ex:
        msg = str(ex) if t not in ("number",) else ""
        if t == "number" or not msg:
            msg = f"{fd['label']}: use a{' whole' if fd.get('integer') else ''} number{_range_text(fd)}."
        errs[key] = msg
        return None
    raise ValueError(f"unknown field type {t}")


def needs_word(tdef, trig):
    """The supports word the plugin must list for this trigger (with {field} filled in)."""
    n = tdef.get("needs", "")
    return re.sub(r"\{(\w+)\}", lambda m: str(trig.get(m.group(1), "")), n)


# ------------------------------------------------------------------ contract 1 -> 2
def is_contract1(conv):
    return isinstance(conv, dict) and ("conditions" in conv or (conv.get("trigger") or {}).get("kind") == "zone")


def upgrade(conv):
    """A conversation saved in the contract 1 shape, converted exactly as CONTRACT.md section 1 says.
    Conversations already in the new shape are returned unchanged."""
    if not is_contract1(conv):
        return conv
    c = {k: v for k, v in conv.items() if k != "conditions"}
    cond = conv.get("conditions") if isinstance(conv.get("conditions"), dict) else {}
    when = dict(c.get("when") or {})
    if cond.get("speakersPresent"):
        when["present"] = list(cond["speakersPresent"])
    c["when"] = when
    c.setdefault("chancePercent", cond.get("chancePercent", 100))
    repeat = {"mode": "always", "times": 1, "cooldownMinutes": cond.get("cooldownMinutes", 10)}
    trig = dict(conv.get("trigger") or {"kind": "manual"})
    if trig.get("kind") == "zone":
        once = trig.pop("once", False)
        trig["kind"] = "near_point"
        if once:
            repeat["mode"] = "once"
    c["trigger"] = trig
    c.setdefault("repeat", repeat)
    c.setdefault("pack", "main")
    return c


def to_contract1(conv):
    """The closest contract 1 shape, for a plugin that only reads contract 1 (0.3 / 0.4). That plugin
    only plays by hand; triggers it does not know become manual."""
    trig = dict(conv["trigger"])
    rep = conv.get("repeat") or {}
    if trig["kind"] == "near_point":
        trig = {"kind": "zone", "x": trig["x"], "y": trig["y"], "z": trig["z"], "radius": trig["radius"],
                "once": rep.get("mode") == "once"}
    elif trig["kind"] not in CONTRACT1_TRIGGERS:
        trig = {"kind": "manual"}
    return {"id": conv["id"], "name": conv["name"], "enabled": conv["enabled"], "notes": conv.get("notes", ""),
            "steps": conv["steps"], "trigger": trig,
            "conditions": {"speakersPresent": list((conv.get("when") or {}).get("present", [])),
                           "cooldownMinutes": int(rep.get("cooldownMinutes", 0)),
                           "chancePercent": conv.get("chancePercent", 100)}}


# ------------------------------------------------------------------ checking
def _clean_trigger(trig, spec, errs, prefix, known=None, exclude=(), exclude_msg=None):
    """Check a trigger (of a conversation or of a rotation). Returns the clean trigger."""
    tdefs = {t["kind"]: t for t in spec["triggers"]}
    if not isinstance(trig, dict) or trig.get("kind") not in tdefs:
        kind = trig.get("kind") if isinstance(trig, dict) else trig
        errs[f"{prefix}.kind"] = f"Unknown kind of trigger '{kind}'. Use one of: " + ", ".join(
            k for k in tdefs if k not in exclude) + "."
        return {"kind": "manual"} if "manual" not in exclude else dict(DEFAULT_ROTATION_TRIGGER)
    if trig["kind"] in exclude:
        errs[f"{prefix}.kind"] = exclude_msg or ("A rotation needs something that starts it by itself: 'Only when I start it by hand' and "
                                                 "'When its rotation picks it' cannot be used for a rotation.")
    td = tdefs[trig["kind"]]
    t = {"kind": trig["kind"]}
    known_fields = {fd["name"] for fd in td.get("fields", [])} | {"kind"}
    if trig["kind"] == "near_point":
        known_fields.add("anyHeight")
    for k in trig:
        if k not in known_fields:
            errs[f"{prefix}.{k}"] = f"'{td['label']}' has no setting called '{k}'."
    for fd in td.get("fields", []):
        v = trig.get(fd["name"], fd.get("default"))
        t[fd["name"]] = _field(fd, v, errs, f"{prefix}.{fd['name']}", known)
        if fd.get("required") and fd["type"] in ("keys", "speakers", "flags", "areas", "choices", "bosses") and not t[fd["name"]] \
                and f"{prefix}.{fd['name']}" not in errs:
            errs[f"{prefix}.{fd['name']}"] = f"{fd['label']}: pick at least one."
    if trig["kind"] == "near_point" and trig.get("anyHeight"):
        t["anyHeight"] = True
    for fd in td.get("fields", []):
        lo = fd.get("notBelow")
        if lo and isinstance(t.get(lo), (int, float)) and isinstance(t.get(fd["name"]), (int, float)) \
                and t[fd["name"]] < t[lo]:
            low = next(f["label"] for f in td["fields"] if f["name"] == lo).split(" (")[0]
            errs[f"{prefix}.{fd['name']}"] = f"'{fd['label'].split(' (')[0]}' must not be shorter than '{low}'."
    for fd in td.get("fields", []):
        picked = t.get(fd["name"]) if fd["type"] == "bosses" else None
        if picked and len(picked) > 1 and any(x.get("fight") == "all" for x in picked):
            errs[f"{prefix}.{fd['name']}"] = ("“All of them” waits for the last of those foes to fall, so it has to be the only "
                                              "boss here. Pick one of them instead, or start another dialogue for the others.")
    one_of = td.get("needsOneOf")
    if one_of and not any(t.get(n) for n in one_of) and not any(f"{prefix}.{n}" in errs for n in one_of):
        # a field picked through another one ("partOf": the parts of quests) is not named on its own
        labels = [fd["label"].split(" (")[0].lower() for fd in td["fields"] if fd["name"] in one_of and not fd.get("partOf")]
        errs[f"{prefix}.{one_of[0]}"] = f"Pick at least one of the {' or '.join(labels)}."
    return t


def _clean_when(when, spec, errs, prefix, known=None, allow_this=True):
    """Check the conditions ("only if"). Returns the clean conditions, in the order of triggers.json
    (followed by optional "vars" and "played" lists when non-empty)."""
    if when is None:
        when = {}
    w = {}
    if not isinstance(when, dict):
        errs[prefix] = "Conditions must be an object."
        when = {}
    cdefs = {c["name"]: c for c in spec["conditions"]}
    for k, v in when.items():
        if k == "bountyMaxDistance" and when.get("bountyCarry") in (None, "any"):
            continue
        if k == "vars":
            if v in (None, []):
                continue
            if not isinstance(v, list):
                errs[f"{prefix}.vars"] = "Variable conditions must be a list."
                continue
            if len(v) > 32:
                errs[f"{prefix}.vars"] = "Up to 32 variable conditions in one place."
            items = []
            for i, x in enumerate(v[:32]):
                if not isinstance(x, dict):
                    errs[f"{prefix}.vars[{i}]"] = "Each variable condition must be an object."
                    continue
                item = _clean_var_cond(x, errs, f"{prefix}.vars[{i}]")
                if item is not None:
                    items.append(item)
            if items:
                w["vars"] = items
            continue
        if k == "played":
            if v in (None, []):
                continue
            if not isinstance(v, list):
                errs[f"{prefix}.played"] = "“Has played” conditions must be a list."
                continue
            if len(v) > 32:
                errs[f"{prefix}.played"] = "Up to 32 “has played” conditions in one place."
            items = []
            for i, x in enumerate(v[:32]):
                if not isinstance(x, dict):
                    errs[f"{prefix}.played[{i}]"] = "Each “has played” condition must be an object."
                    continue
                item = _clean_played_cond(x, errs, f"{prefix}.played[{i}]", allow_this=allow_this)
                if item is not None:
                    items.append(item)
            if items:
                w["played"] = items
            continue
        if k not in cdefs:
            errs[f"{prefix}.{k}"] = f"There is no condition called '{k}'."
            continue
        val = _field(cdefs[k], v, errs, f"{prefix}.{k}", known)
        if val in (None, [], cdefs[k].get("default")):
            continue
        w[k] = val
    for k, cd in cdefs.items():
        opp = cd.get("opposite")
        if cd["type"] == "bosses":
            if opp and k < opp and w.get(k) and w.get(opp):
                same = lambda x: (x["boss"], x.get("fight") or "")
                if {same(x) for x in w[k]} & {same(x) for x in w[opp]}:
                    errs[f"{prefix}.{opp}"] = (f"The same boss (and fight) cannot be in both '{cd['label']}' and "
                                               f"'{cdefs[opp]['label']}': that can never be true.")
            continue
        if opp and k < opp and w.get(k) and w.get(opp):
            both = [x for x in w[k] if x in w[opp]]
            if both:
                names = dict((known or {}).get("areaNames") or {}, **{o["value"]: o["label"] for o in cd.get("options", [])})
                shown = ", ".join(SPEAKER_NAMES.get(x, names.get(x, str(x))) for x in both)
                errs[f"{prefix}.{opp}"] = (f"{shown} cannot be in both '{cd['label']}' and "
                                           f"'{cdefs[opp]['label']}': that can never be true.")
    out = {k: w[k] for k in cdefs if k in w}
    for k in ("vars", "played"):
        if k in w:
            out[k] = w[k]
    return out


# ------------------------------------------------------------------ drawn areas
def _xz(v, what):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ValueError(f"{what} needs two numbers: [x, z].")
    try:
        return [round(_num(v[0], -1e7, 1e7, integer=False), 2), round(_num(v[1], -1e7, 1e7, integer=False), 2)]
    except (TypeError, ValueError):
        raise ValueError(f"{what} needs two numbers: [x, z].")


def clean_area(area):
    """A drawn area as CONTRACT.md section 6a describes it, or ValidationError. Polygons with more than
    400 corners are refused here (the page and banter.py thin them first, with geom.simplify)."""
    errs = {}
    if not isinstance(area, dict):
        raise ValidationError({"area": "Expected an object."})
    aid = str(area.get("id") or "")
    if aid != "x" and not AREA_ID_RE.match(aid):
        errs["id"] = "An area id starts with a_ and then up to 38 letters, digits or _."
    name = str(area.get("name") or "").strip()
    if not name:
        errs["name"] = "Give the area a name, so you can find it again."
    elif len(name) > 80:
        errs["name"] = "An area name can be up to 80 characters."
    out = {"id": aid, "name": name, "shape": area.get("shape")}
    if area.get("shape") == "circle":
        try:
            out["center"] = _xz(area.get("center"), "The centre")
        except ValueError as ex:
            errs["center"] = str(ex)
        try:
            out["radius"] = round(_num(area.get("radius"), 0, 100000, integer=False), 2)
            if out["radius"] <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errs["radius"] = "The radius is a distance in metres, more than 0 (up to 100000)."
    elif area.get("shape") == "polygon":
        pts = area.get("points")
        if not isinstance(pts, list):
            errs["points"] = "A shape with corners needs a list of corners, each [x, z]."
            pts = []
        clean_pts = []
        for i, p in enumerate(pts):
            try:
                clean_pts.append(_xz(p, f"Corner {i + 1}"))
            except ValueError as ex:
                errs["points"] = str(ex)
                break
        if "points" not in errs:
            clean_pts = geom.tidy(clean_pts)
            if len(clean_pts) < 3:
                errs["points"] = "A shape needs at least 3 different corners."
            elif len(clean_pts) > geom.MAX_CORNERS:
                errs["points"] = (f"A shape can have up to {geom.MAX_CORNERS} corners (this one has {len(clean_pts)}). "
                                  "Thin it out first; the lasso on the map does that by itself.")
            elif abs(geom.polygon_area(clean_pts)) < 0.5:
                errs["points"] = "The corners lie (almost) on one line, so the shape has no inside."
        out["points"] = clean_pts
    else:
        errs["shape"] = "The shape is either a circle or a shape with corners (polygon)."
    has_lo, has_hi = area.get("minY") not in (None, ""), area.get("maxY") not in (None, "")
    if has_lo or has_hi:
        try:
            lo = round(_num(area.get("minY"), -100000, 100000, integer=False), 2)
            hi = round(_num(area.get("maxY"), -100000, 100000, integer=False), 2)
            if hi <= lo:
                errs["maxY"] = "The top of the height range must be above its bottom."
            out["minY"], out["maxY"] = lo, hi
        except (TypeError, ValueError):
            errs["minY" if not has_lo else "maxY"] = ("A height range needs both numbers: the lowest and the highest "
                                                     "height in metres (or leave both empty).")
    if errs:
        raise ValidationError(errs)
    return out


def area_for_plugin(a):
    keys = ["id", "name", "shape"] + (["center", "radius"] if a["shape"] == "circle" else ["points"])
    keys += [k for k in ("minY", "maxY") if k in a]
    return {k: a[k] for k in keys}


# ------------------------------------------------------------------ rotations
ORDERS = ["shuffle", "random", "in_order"]
# What a rotation does when the backup it lands on cannot play (CONTRACT.md 6m, plugin 0.9.1): pick another one right
# away (the default, as before; also when the field is missing) or play nothing until its next moment.
IF_PICK_CANNOT_PLAY = ["another", "wait"]
MEMBER_TYPES = ("conversation", "line", "pack")
MAX_MEMBERS = 10000
PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,39}$")
PLAIN_RE = re.compile(r"^[A-Za-z0-9_\-]{1,160}$")     # src\line.inc PlainName: what a voice or line id may hold


def clean_member(m, known=None, spec=None):
    """One member of a rotation, or ValueError in words. A member is a conversation ({"type": "conversation", "id"}),
    one line of the game ({"type": "line", "speaker", "voice", "lineKey"}) or of a pack ({"type": "line", "lineKey",
    "custom": true}), or a whole pack ({"type": "pack", "id"}: everything in it, looked up when the game's file is
    written). A bare conversation id is read as a conversation. `known` may hold "conversations", "packs" and
    "lineKeys" (sets) to also check that the member exists, and "areas" for its own conditions.

    Any member may have its own conditions in this rotation ("when", the same conditions a conversation has),
    checked on top of the rotation's own when the rotation picks; a conversation or a pack may also say "ownWhen": true
    to add the conversation's own conditions (see member_when). With `spec` the conditions are checked; without it
    they are kept as they are.

    A single line, and a whole pack, may have a "priority" in this rotation (whole number from -1000 to 1000, kept only
    when it is not 0; CONTRACT.md 6a: of the members that can play and have not had their turn in the rotation's current
    round, the rotation picks among the highest - plugin 0.7.11; 0.7.10 picked among the highest every time). A pack's counts for everything it brings in (web tool 0.6.12): its custom lines take it, and each of its
    dialogues plays at the higher of it and its own Priority box (pack_member_priority). A dialogue on its own row goes
    by its own Priority box, so a conversation member keeps none here.

    A dialogue's or a line's own row may say "quietOthers": true: while its conditions hold, whoever speaks in it says
    nothing else from this rotation (quiet_others, CONTRACT.md 6v)."""
    out = _clean_member_base(m, known)
    if out["type"] in ("line", "pack") and isinstance(m, dict) and m.get("priority") not in (None, "", 0):
        try:
            prio = _num(m.get("priority"), -1000, 1000)
        except (TypeError, ValueError):
            raise ValueError("Priority: use a whole number from -1000 to 1000 (higher goes first).")
        if prio:
            out["priority"] = prio
    raw = m.get("when") if isinstance(m, dict) else None
    if raw:
        if spec is None:
            if isinstance(raw, dict):
                out["when"] = raw
        else:
            errs = {}
            w = _clean_when(raw, spec, errs, "when", known, allow_this=(out["type"] == "conversation"))
            if errs:
                raise ValueError("Its own conditions: " + " ".join(dict.fromkeys(errs.values())))
            if w:
                out["when"] = w
    if out["type"] in ("conversation", "pack") and isinstance(m, dict) and m.get("ownWhen"):
        out["ownWhen"] = True
    if out["type"] in ("conversation", "line") and isinstance(m, dict) and m.get("quietOthers"):
        out["quietOthers"] = True
    return out


def _clean_member_base(m, known=None):
    known = known or {}
    if isinstance(m, str):
        m = {"type": "conversation", "id": m}
    if not isinstance(m, dict):
        raise ValueError("A rotation holds dialogues, single lines and whole packs.")
    t = m.get("type")
    if t == "conversation":
        cid = str(m.get("id") or "")
        if not ID_RE.match(cid):
            raise ValueError(f"'{cid}' is not the id of a dialogue.")
        if known.get("conversations") is not None and cid not in known["conversations"]:
            raise ValueError(f"The dialogue '{cid}' does not exist (any more). Take it out of the rotation.")
        return {"type": "conversation", "id": cid}
    if t == "pack":
        pid = str(m.get("id") or "")
        if not PACK_ID_RE.match(pid):
            raise ValueError(f"'{pid}' is not the id of a pack.")
        if known.get("packs") is not None and pid not in known["packs"]:
            raise ValueError(f"The pack '{pid}' does not exist (any more). Take it out of the rotation.")
        return {"type": "pack", "id": pid}
    if t == "line":
        key = str(m.get("lineKey") or "")
        if not PLAIN_RE.match(key):
            raise ValueError("A line in a rotation needs its line id (letters, digits, _ or -).")
        if m.get("custom") or m.get("soundFormat") in (1, "1"):
            if known.get("lineKeys") is not None and key not in known["lineKeys"]:
                raise ValueError(f"The line '{key}' does not exist (any more). Take it out of the rotation.")
            return {"type": "line", "lineKey": key, "custom": True}
        voice = str(m.get("voice") or "")
        if not PLAIN_RE.match(voice) or len(voice) + len(key) > 200:
            raise ValueError(f"The line '{key}' needs the voice it was recorded in.")
        speaker = str(m.get("speaker") or "")
        if speaker not in STEP_SPEAKERS:
            raise ValueError(f"Say who says the line '{key}': Kliff, Oongka, Damiane or whoever you control.")
        return {"type": "line", "speaker": speaker, "voice": voice, "lineKey": key}
    raise ValueError("A rotation holds dialogues, single lines and whole packs.")


def member_key(m):
    """What makes a member the same member: a conversation or pack by id, a game line by voice and line id, a line of a
    pack by its line id. Also the base of the ids written for the game (see expand_rotations)."""
    if m["type"] == "line":
        return f"custom:{m['lineKey']}" if m.get("custom") else f"line:{m['voice']}:{m['lineKey']}"
    return f"{m['type']}:{m['id']}"


def line_key_of_step(step):
    """The member key (see member_key) of the line a conversation step says: "custom:<line id>" for a custom line of a
    pack, "line:<voice>:<line id>" for a game line. None for a step without a line."""
    if not isinstance(step, dict) or not step.get("lineKey"):
        return None
    if step.get("soundFormat"):
        return f"custom:{step['lineKey']}"
    return f"line:{step.get('voice') or ''}:{step['lineKey']}"


def clean_members(raw, errs, known=None, prefix="members", spec=None):
    out, seen = [], set()
    if raw is None:
        return out
    if not isinstance(raw, list):
        errs[prefix] = "The members of a rotation must be a list."
        return out
    if len(raw) > MAX_MEMBERS:
        errs[prefix] = f"A rotation can hold up to {MAX_MEMBERS} members."
    for i, m in enumerate(raw[:MAX_MEMBERS]):
        try:
            c = clean_member(m, known, spec)
        except ValueError as ex:
            errs[f"{prefix}[{i}]"] = str(ex)
            continue
        k = member_key(c)
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def clean_rotation(rot, spec, known=None):
    """A rotation as CONTRACT.md section 6a describes it (with "ifPickCannotPlay" of section 6m, always present here:
    "another" or "wait"), plus its ordered `members` (see clean_member), or ValidationError (keys like
    'trigger.minMinutes', 'members[2]')."""
    errs = {}
    if not isinstance(rot, dict):
        raise ValidationError({"rotation": "Expected an object."})
    rid = str(rot.get("id") or "")
    if rid != "x" and not ROT_ID_RE.match(rid):
        errs["id"] = "A rotation id starts with r_ and then up to 38 letters, digits or _."
    name = str(rot.get("name") or "").strip() or "Untitled rotation"
    if len(name) > 80:
        errs["name"] = "A rotation name can be up to 80 characters."
    out = {"id": rid, "name": name, "enabled": bool(rot.get("enabled", True)),
           "notes": str(rot.get("notes") or "")}
    out["trigger"] = _clean_trigger(rot.get("trigger") or dict(DEFAULT_ROTATION_TRIGGER), spec, errs, "trigger", known,
                                    exclude=("manual", "rotation"))
    out["when"] = _clean_when(rot.get("when"), spec, errs, "when", known, allow_this=False)
    try:
        out["chancePercent"] = _num(rot.get("chancePercent", 100), 0, 100)
    except (TypeError, ValueError):
        errs["chancePercent"] = "Chance: use a whole number from 0 to 100."
    try:
        out["cooldownMinutes"] = _num(rot.get("cooldownMinutes", 0), 0, 100000)
    except (TypeError, ValueError):
        errs["cooldownMinutes"] = "Least time between two plays: use a whole number of minutes (0 or more)."
    out["order"] = rot.get("order", "shuffle")
    if out["order"] not in ORDERS:
        errs["order"] = "Order: everyone once before anyone twice (shuffle), random, or in listed order (in_order)."
    # web tool 0.8.2 (CONTRACT.md 6m): missing or empty = "another", as every rotation did before
    out["ifPickCannotPlay"] = rot.get("ifPickCannotPlay") or "another"
    if out["ifPickCannotPlay"] not in IF_PICK_CANNOT_PLAY:
        errs["ifPickCannotPlay"] = ("If the one it lands on can't play: pick another one right away (another) or play "
                                    "nothing until the next time (wait).")
    out["members"] = clean_members(rot.get("members"), errs, known, spec=spec)
    if rot.get("pack"):
        out["pack"] = str(rot["pack"])
    if errs:
        raise ValidationError(errs)
    return out


def rotation_for_plugin(r):
    """A rotation as the game's file has it. "ifPickCannotPlay" is written only when it is "wait" (CONTRACT.md 6m): the
    default "another" is what every plugin does without it, so the file of a rotation that keeps it stays as before."""
    out = {k: r[k] for k in ("id", "name", "enabled", "trigger", "when", "chancePercent", "cooldownMinutes", "order")}
    if r.get("ifPickCannotPlay") == "wait":
        out["ifPickCannotPlay"] = "wait"
    return out


def absorb_legacy_members(convs, rots):
    """Rotations saved before they listed their members (studio 0.4 and older) have none: their members were the
    conversations whose start is "when its rotation picks it" with the rotation's id, in the order of the list of
    conversations. Those become members, and on their own such conversations now start only by hand. Changes the
    lists in place; True when something changed."""
    by_id = {r.get("id"): r for r in rots}
    changed = False
    for r in rots:
        if not isinstance(r.get("members"), list):
            r["members"] = []
            changed = True
    for c in convs:
        if (c.get("trigger") or {}).get("kind") != "rotation":
            continue
        r = by_id.get(c.get("rotation"))
        if r is not None and not any(isinstance(m, dict) and m.get("type") == "conversation" and m.get("id") == c.get("id")
                                     for m in r["members"]):
            r["members"].append({"type": "conversation", "id": c.get("id")})
        c["trigger"] = {"kind": "manual"}
        c.pop("rotation", None)
        changed = True
    return changed


def member_game_id(rotation_id, key):
    """The id a member gets in the game's file when it cannot keep its own: the same for the same rotation and member
    every time (the plugin remembers what played and whose turn it is by id), valid under the plugin's id rules
    (src\\convo.inc IdOk: up to 40 letters, digits or _), and never one the studio hands out itself (those are hex)."""
    return "c_m" + hashlib.sha1(f"{rotation_id}|{key}".encode("utf-8")).hexdigest()[:12]


def said_line_keys(conversations):
    """The member keys (line_key_of_step) of every line the given conversations say, at any depth (also inside
    branches). A whole pack does not bring such a line into a rotation on its own (expand_rotations)."""
    return {k for c in conversations for s in iter_lines((c or {}).get("steps")) for k in [line_key_of_step(s)] if k}


def expand_rotations(rotations, conversations, pack_contents, line_exists=None):
    """Which plays each rotation has, in its order, and under which id the game gets each one.

    rotations: the rotations sent to the game, in file order, each with `members`.
    conversations: {conversation id: conversation} that are sent to the game.
    pack_contents: {pack id: {"conversations": [ids in order], "lines": [line ids (lineKey) in order]}} of the packs
        that are sent to the game.
    line_exists(member) -> bool for single lines (a line of a pack that is switched off or gone is left out).

    A pack member stands for its conversations and then its lines, as they are when the file is written, each carrying
    the pack row's conditions, "also its own" and priority (its "priority" on a conversation is the pack row's; the
    dialogue plays at the higher of that and its own Priority box: pack_member_priority); a line that any conversation
    sent to the game says (of any pack, at any depth, also inside a branch: everything in `conversations`) is not brought
    in on its own: it plays through that conversation, with its conditions (web tool 0.6.4 did this for the pack's own
    conversations only, so a line of one pack said by a dialogue of another came in as a bare copy without conditions -
    web tool 0.8.0, see said_line_keys). A line on its own row is kept (it was put there by itself). Something that is
    also a member by itself (its own row) comes from that row, with that row's own conditions, never from the pack.
    Within one rotation a play is listed once. A
    conversation keeps its own id in the first rotation that has it (so playing it by hand by its id still works); in
    any further rotation, and for every line, the id comes from member_game_id.
    Returns (plays, claimed): plays = [{"rotation", "kind": "conversation"|"line", "member" (clean member), "id", "row"}],
    claimed = {conversation id: rotation id} for every conversation that plays through a rotation. "row" is the
    member_key of the rotation's row it comes from (its own row, or the whole pack that brings it in), so a remark about
    it can be shown on that row (see priority_warnings)."""
    plays, claimed = [], {}
    said = said_line_keys(conversations.values())
    for r in rotations:
        rid, seen = r["id"], set()
        own_rows = {member_key(m) for m in r.get("members") or [] if m["type"] != "pack"}
        flat = []
        for m in r.get("members") or []:
            if m["type"] == "pack":
                pc = pack_contents.get(m["id"])
                if not pc:
                    continue
                # what a pack brings in takes the pack member's own conditions (and "also its own") and its priority
                # (web tool 0.6.12: for its dialogues too; each of them then plays at the higher of that and its own
                # Priority box, see pack_member_priority)
                prio = {"priority": m["priority"]} if m.get("priority") else {}
                carry = dict({k: m[k] for k in ("when", "ownWhen") if m.get(k)}, **prio)
                cids = pc.get("conversations", [])
                row = member_key(m)
                flat += [(dict({"type": "conversation", "id": cid}, **carry), row) for cid in cids
                         if f"conversation:{cid}" not in own_rows]
                line_carry = dict({"when": carry["when"]} if carry.get("when") else {}, **prio)
                flat += [(dict({"type": "line", "lineKey": k, "custom": True}, **line_carry), row)
                         for k in pc.get("lines", []) if f"custom:{k}" not in said and f"custom:{k}" not in own_rows]
            else:
                flat.append((m, member_key(m)))
        for m, row in flat:
            k = member_key(m)
            if k in seen:
                continue
            if m["type"] == "conversation":
                if m["id"] not in conversations:
                    continue
                seen.add(k)
                gid = m["id"] if m["id"] not in claimed else member_game_id(rid, k)
                claimed.setdefault(m["id"], rid)
                plays.append({"rotation": rid, "kind": "conversation", "member": m, "id": gid, "row": row})
            else:
                if line_exists is not None and not line_exists(m):
                    continue
                seen.add(k)
                plays.append({"rotation": rid, "kind": "line", "member": m, "id": member_game_id(rid, k), "row": row})
    return plays, claimed


# How two sets of conditions that must BOTH hold become one (CONTRACT.md 4: what each condition means).
WHEN_ALL_OF = ("present", "absent", "questsDone", "questsNotDone", "questsActive", "missionsDone", "missionsNotDone",
               "missionsActive", "knowledgeKnown", "knowledgeUnknown", "notInRegions", "notInAreas", "weatherIsNot",
               "temperatureIsNot", "flagsSet", "flagsClear", "bossesBeaten",
               "bossesNotBeaten", "vars", "played")          # "every one of these": both lists together
# "one of these", and only one can be true at once (who you play, the part of the day, the body temperature's stage,
# the last Visione memory watched, the scene of the game): what both allow
WHEN_ONE_AT_A_TIME = ("playingAs", "dayPhaseIs", "temperatureIs", "lastVisioneIs", "duringScenes")
WHEN_EITHER_TRUE = ("lastVisioneToEnd",)     # a yes/no that only narrows: true when either side says so
WHEN_OVERLAP = ("inRegions", "inAreas", "weatherIs", "timeBetween")   # "one of these", several can be true at once
WHEN_OPPOSITES = (("present", "absent"), ("questsDone", "questsNotDone"), ("missionsDone", "missionsNotDone"),
                  ("bossesBeaten", "bossesNotBeaten"),
                  ("knowledgeKnown", "knowledgeUnknown"), ("inRegions", "notInRegions"), ("inAreas", "notInAreas"),
                  ("weatherIs", "weatherIsNot"), ("temperatureIs", "temperatureIsNot"), ("flagsSet", "flagsClear"))
# an "is one of" that holds one at a time, with its "is none of": the stages the "none of" names are taken out of the
# "one of" (cold or freezing, but not cold = freezing); nothing left = never
WHEN_ONE_AND_NOT = (("temperatureIs", "temperatureIsNot"),)
# the first of an opposite pair that is an "is one of these": ruled out only when the other side names every one of them
# ("in Hernand or Demeniss" and "not in Hernand" still plays in Demeniss)
WHEN_ONE_OF = ("inRegions", "inAreas", "weatherIs", "temperatureIs")
# the game keeps one state for a quest or mission, so a finished one is never also in progress (the page warns, 6v)
WHEN_NEVER_BOTH = WHEN_OPPOSITES + (("questsDone", "questsActive"), ("missionsDone", "missionsActive"))


def _ruled_out(name, have, barred):
    """What of `have` (the condition `name`) the opposite condition's list `barred` makes impossible: [] when both can hold."""
    if not isinstance(have, list) or not isinstance(barred, list):
        return []
    both = [x for x in have if x in barred]
    return both if both and (name not in WHEN_ONE_OF or len(both) == len(have)) else []


def _minutes(t):
    try:
        h, m = str(t).split(":")
        v = int(h) * 60 + int(m)
        return v if 0 <= v <= 1440 else None
    except ValueError:
        return None


def _window_both(a, b):
    """Two clock windows ({"from", "to"}, CONTRACT.md 4) that must both hold, as one window; "never" when they do not
    meet; None when the overlap is two separate stretches (one window cannot say that)."""
    def minutes_of(w):
        f, t = _minutes(w.get("from")), _minutes(w.get("to"))
        if f is None or t is None:
            return None
        if f == t:
            return set(range(1440))
        return set(range(f, t)) if f < t else set(range(f, 1440)) | set(range(0, t))
    sa, sb = minutes_of(a), minutes_of(b)
    if sa is None or sb is None:
        return None
    both = sa & sb
    if not both:
        return "never"
    if len(both) == 1440:
        return {"from": "00:00", "to": "00:00"}
    starts = [m for m in both if (m - 1) % 1440 not in both]
    if len(starts) != 1:
        return None
    end = starts[0]
    while end % 1440 in both:
        end += 1
    hm = lambda v: f"{(v % 1440) // 60:02d}:{v % 60:02d}"
    return {"from": hm(starts[0]), "to": hm(end) if end % 1440 else "24:00"}


def member_when(extra, own=None, region_parent=None, labels=None):
    """The conditions a rotation member is written with: its own conditions in the rotation (`extra`) and, when it
    also uses them, the conversation's own conditions (`own`). Both must hold. Returns (when, notes, never):
    - lists of "every one of these" are joined; "one of these" that cannot be true together (who you play, the part
      of the day, the body temperature's stage, the last Visione memory watched) keep what both allow; a stage of the
      body temperature that one side allows and the other rules out ("is NOT") is taken out (cold or freezing, but not
      cold: freezing);
    - "watched to the end" (lastVisioneToEnd) holds when either side asks for it;
    - places: when one place lies inside the other (region_parent(key) -> parent key or None), the smaller one counts;
    - drawn areas and weather: what both lists share; a clock window: where the two windows overlap;
    - when that is not possible (nothing shared, or the overlap is two stretches of the clock), the member's own
      condition in the rotation counts for that one and a plain note says so;
    - never: the two can never hold together (for example "after quest X" and "before quest X"), so it never plays.
    `labels` {condition name: label} for the notes."""
    extra, own = dict(extra or {}), dict(own or {})
    labels = labels or {}
    out, notes = dict(own), []
    never = None
    for k, v in extra.items():
        if k not in own or own[k] == v:
            out[k] = v
            continue
        o = own[k]
        if k in WHEN_ALL_OF:
            out[k] = list(o) + [x for x in v if x not in o]
        elif k in WHEN_EITHER_TRUE:
            out[k] = bool(v) or bool(o)
        elif k in WHEN_ONE_AT_A_TIME:
            both = [x for x in v if x in o]
            if both:
                out[k] = both
            else:
                never = f"its own “{labels.get(k, k)}” and the dialogue's own allow nothing in common"
        elif k == "bountyCarry":
            if o in (None, "any", "either"):
                out[k] = o if v in (None, "any") else v
            elif v not in (None, "any", "either"):
                never = "one requires the outlaw on your back, the other on your mount"
        elif k == "combat":
            if o in (None, "any"):
                out[k] = v
            elif v not in (None, "any"):
                never = "one says fighting, the other calm"
        elif k == "timeBetween":
            w = _window_both(v, o)
            if w == "never":
                never = "the two clock windows never overlap"
            elif w is None:
                out[k] = v
                notes.append(f"“{labels.get(k, k)}”: the two clock windows overlap in two separate stretches, so "
                             "only this member's window counts")
            else:
                out[k] = w
        elif k == "inRegions" and region_parent is not None:
            def within(a, b):        # a lies inside b (or is b)
                seen = 0
                while a is not None and seen < 64:
                    if a == b:
                        return True
                    a, seen = region_parent(a), seen + 1
                return False
            both = [a for a in v if any(within(a, b) for b in o)] + \
                   [b for b in o if any(within(b, a) for a in v) and b not in v]
            if both:
                out[k] = both
            else:
                out[k] = v
                notes.append(f"“{labels.get(k, k)}”: the places of this member and of the dialogue do not lie "
                             "inside one another, so only this member's places count")
        elif k in WHEN_OVERLAP:
            both = [x for x in v if x in o]
            out[k] = both or v
            if not both:
                notes.append(f"“{labels.get(k, k)}”: this member and the dialogue share nothing here, so only "
                             "this member's choice counts")
        else:
            out[k] = v
    if all(w.get("bountyCarry") in ("player", "mount", "either") for w in (extra, own)):
        limit = min(w.get("bountyMaxDistance", 10) for w in (extra, own))
        if limit != 10:
            out["bountyMaxDistance"] = limit
        else:
            out.pop("bountyMaxDistance", None)
    for a, b in WHEN_ONE_AND_NOT:
        if isinstance(out.get(a), list) and isinstance(out.get(b), list) and out[a]:
            left = [x for x in out[a] if x not in out[b]]
            if left:
                out[a] = left
    for a, b in WHEN_OPPOSITES:
        if _ruled_out(a, out.get(a), out.get(b)):
            never = f"something is in both “{labels.get(a, a)}” and “{labels.get(b, b)}”"
    order = [k for k in own] + [k for k in extra if k not in own]
    return {k: out[k] for k in order if k in out and not (k in WHEN_EITHER_TRUE and out[k] is False)}, notes, never


# ------------------------------------------------------------------ conditions that can never both be true (CONTRACT.md 6v)
def _area_box(a):
    """(x from, x to, z from, z to, lowest, highest) around a drawn area; None when it has no usable shape."""
    try:
        if a.get("shape") == "circle":
            (x, z), r = a["center"], a["radius"]
            box = (x - r, x + r, z - r, z + r)
        else:
            xs, zs = [p[0] for p in a["points"]], [p[1] for p in a["points"]]
            box = (min(xs), max(xs), min(zs), max(zs))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return box + (a.get("minY", float("-inf")), a.get("maxY", float("inf")))


def _areas_apart(xs, ys, areas):
    """True when no area of `xs` can touch one of `ys`: the boxes around them do not meet (so it never says so wrongly)."""
    for x in xs:
        for y in ys:
            a, b = _area_box((areas or {}).get(x)), _area_box((areas or {}).get(y))
            if x == y or a is None or b is None or all(a[i] <= b[i + 1] and b[i] <= a[i + 1] for i in (0, 2, 4)):
                return False
    return True


def when_clash(a, b, areas=None):
    """Two sets of conditions that must both hold (a rotation's and its member's): the first thing that can never be true
    of both, as (part of `a`, part of `b`), each a small `when` of its own so the page can put it into words; None when
    they can both hold as far as the web tool can tell. It only names what is certain: two places, two kinds of weather and
    two scenes of the game can be true at once, so they never count. `areas` {id: drawn area}."""
    a, b = a or {}, b or {}
    for k in WHEN_ONE_AT_A_TIME:
        if k != "duringScenes" and a.get(k) and b.get(k) and not any(x in b[k] for x in a[k]):
            return {k: a[k]}, {k: b[k]}
    for x, y in WHEN_NEVER_BOTH:
        both = _ruled_out(x, a.get(x), b.get(y))
        if both:
            return {x: both}, {y: both}
        both = _ruled_out(x, b.get(x), a.get(y))
        if both:
            return {y: both}, {x: both}
    fights = [w.get("combat") for w in (a, b)]
    if "any" not in fights and None not in fights and fights[0] != fights[1]:
        return {"combat": fights[0]}, {"combat": fights[1]}
    carry = [w.get("bountyCarry") for w in (a, b)]
    if sorted(map(str, carry)) == ["mount", "player"]:
        return tuple({k: w[k] for k in ("bountyCarry", "bountyMaxDistance") if k in w} for w in (a, b))
    if a.get("timeBetween") and b.get("timeBetween") and _window_both(a["timeBetween"], b["timeBetween"]) == "never":
        return {"timeBetween": a["timeBetween"]}, {"timeBetween": b["timeBetween"]}
    if a.get("inAreas") and b.get("inAreas") and _areas_apart(a["inAreas"], b["inAreas"], areas):
        return {"inAreas": a["inAreas"]}, {"inAreas": b["inAreas"]}
    for field, key, can in (("vars", "var", _var_can_meet), ("played", "played", _plays_can_meet)):
        for name in dict.fromkeys(x.get(key) for x in a.get(field) or []):
            mine, theirs = ([x for x in w.get(field) or [] if x.get(key) == name] for w in (a, b))
            if theirs and not can([(x.get("is"), x.get("value")) for x in mine + theirs]):
                return {field: mine}, {field: theirs}
    return None


# ------------------------------------------------------------------ a member's part in its rotation (web tool 0.8.0)
# CONTRACT.md 6l, the user's rule: "When does it start should be respected just like Only If, where the more specified
# rule (typically the one the dialogue already has) supersedes the rotation. The rotation is only so it can serve as a
# backup when nothing else satisfies but something else in the rotation can." web\branchlogic.js memberRole says the
# same for the page (tests\test_rotation_roles.py runs both and compares).
ROLES = ("backup", "particular", "own")
NO_START_KINDS = ("manual", "rotation")           # a dialogue that does not start by itself
TIMING_KINDS = ("interval", "idle", "in_combat")  # the same kind of timing: the numbers are the rotation's
POINT_FIELDS = ("x", "y", "z", "radius")          # near_point: a different spot or radius is something else


def _same_number(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def _list_items(v):
    """A list field as a set of comparable items (a picked boss is an object): order and repeats do not matter."""
    return {json.dumps(x, sort_keys=True) for x in (v if isinstance(v, list) else [])}


def _narrower_field(name, mine, theirs):
    """Whether one field of the member's start names something the rotation's start of the same kind does not
    (CONTRACT.md 6l "Narrower"): a list (empty = any) that is not empty and not exactly the rotation's; "to the end"
    when the member says yes and the rotation no; a spot on the map or its radius that differs; any other single choice
    that differs."""
    if isinstance(mine, list) or isinstance(theirs, list):
        m = _list_items(mine)
        return bool(m) and m != _list_items(theirs)
    if isinstance(mine, bool) or isinstance(theirs, bool):
        return bool(mine) and not bool(theirs)
    if name in POINT_FIELDS:
        return not _same_number(mine, theirs)
    if mine in (None, "") or mine == theirs:
        return False
    return not _same_number(mine, theirs)


def member_role(own_trigger, rotation_trigger):
    """A dialogue's part in one rotation, from its own start and the rotation's (CONTRACT.md 6l):
    - "backup": its own start is by hand (or "when its rotation picks it", or none); or the same kind as the rotation's
      and naming nothing the rotation's does not; or the same kind of timing (now and then, after a silence, again and
      again in a fight: the numbers are the rotation's). It plays when the rotation's moment comes and the rotation
      picks it.
    - "particular": the same kind as the rotation's start, narrower in at least one field (one memory of "any memory",
      "to the end" where the rotation says any, one place, another spot...). It plays at its own start, ahead of the
      rotation: for that event the rotation makes no backup pick.
    - "own": another kind of start than the rotation's. It plays at its own start; the rotation only adds its
      conditions and its on/off switches.
    The starts are compared as the web tool keeps them ("after defeating a boss" is a kind of its own, with its list of
    bosses)."""
    own = own_trigger if isinstance(own_trigger, dict) else {}
    rot = rotation_trigger if isinstance(rotation_trigger, dict) else {}
    kind = own.get("kind")
    if kind in (None, "") or kind in NO_START_KINDS:
        return "backup"
    if kind != rot.get("kind"):
        return "own"
    if kind in TIMING_KINDS:
        return "backup"
    # (how near someone must be to be heard is the rotation's too, CONTRACT.md 6s)
    names = [k for k in dict.fromkeys(list(own) + list(rot)) if k not in ("kind", "maxDistance")]
    return "particular" if any(_narrower_field(k, own.get(k), rot.get(k)) for k in names) else "backup"


def member_start_roles(triggers, rotation_trigger):
    """The part each start of a dialogue has in one rotation (CONTRACT.md 6l, 6n). Accepts one trigger dict or a list."""
    trigs = [triggers] if isinstance(triggers, dict) else list(triggers or [])
    return [member_role(t, rotation_trigger) for t in trigs]


def member_role_multi(triggers, rotation_trigger):
    """A dialogue's combined part in one rotation across all of its starts (CONTRACT.md 6l, 6n):
    - "role": the first non-backup start's role ("particular" or "own"), or "backup" when every start is a backup;
    - "alsoBackup": True when it has at least one non-backup start AND at least one backup start;
    - "ownStarts": [(role, trigger), ...] for every non-backup start, in order;
    - "startRoles": [role, ...] for every start, in order."""
    trigs = [triggers] if isinstance(triggers, dict) else list(triggers or [])
    if not trigs:
        return {"role": "backup", "alsoBackup": False, "ownStarts": [], "startRoles": []}
    sroles = [member_role(t, rotation_trigger) for t in trigs]
    own = [(r, t) for r, t in zip(sroles, trigs) if r != "backup"]
    if not own:
        return {"role": "backup", "alsoBackup": False, "ownStarts": [], "startRoles": sroles}
    return {"role": own[0][0], "alsoBackup": any(r == "backup" for r in sroles),
            "ownStarts": own, "startRoles": sroles}


def member_roles(conversation_trigger, rotations_in_order):
    """The part a dialogue has in each rotation it is in, in the order the rotations are written for the game: one that
    is "particular" or "own" in more than one rotation is that only in the first of them (it plays at its own start
    once) and a backup in the others (CONTRACT.md 6l). `conversation_trigger` may be one trigger dict or a list of
    starts (CONTRACT.md 6n). rotations_in_order: [(rotation id, rotation's start)].
    Returns [(rotation id, role, first)], first = the id of the rotation where it plays at its own start when this one
    made it only a backup (else None)."""
    out, first = [], None
    for rid, trig in rotations_in_order:
        role = member_role_multi(conversation_trigger, trig)["role"]
        if role != "backup" and first is not None:
            out.append((rid, "backup", first))
            continue
        if role != "backup":
            first = rid
        out.append((rid, role, None))
    return out


def member_priority(v):
    """A member's priority as the plugin reads it: a whole number from -1000 to 1000 (anything else counts as 0)."""
    try:
        return max(-1000, min(1000, _num(v)))
    except (TypeError, ValueError):
        return 0


def pack_member_priority(own, row=None):
    """The priority a dialogue plays at in a rotation (web tool 0.6.12: priorities go from the row down). `own` is its
    own Priority box, `row` the priority on the rotation's row that brings it in: a whole pack's (its "Only when…"
    panel), or none for a dialogue on its own row. A row priority counts for everything the row brings in, and a
    dialogue with a higher priority of its own keeps it: the higher of the two. No row priority (none, or 0): its own."""
    own = member_priority(own if own is not None else 0)
    return max(own, member_priority(row)) if row not in (None, "", 0) else own


MEMBER_DEFAULT_REPEAT = {"mode": "always", "times": 1, "cooldownMinutes": 0}


def as_member_for_plugin(conv_for_plugin, rotation_id, game_id, when=None, priority=None, role="backup", own_start=None,
                         extra_own_starts=None, also_backup=False):
    """A conversation (already in the plugin's shape) as a member of a rotation (CONTRACT.md 6a, 6l, 6n). It is written with
    the trigger {"kind": "rotation"} and the rotation's id, so a plugin before 0.9.0 goes on playing it only when the
    rotation picks it, and with its OWN chancePercent and repeat (once / up to N / always, its own wait; web tool 0.8.0 -
    before, "100 %, every time, no wait of its own" was written; a single line has none of its own: 100 %, every time).
    `role` (member_role): "backup" as before; "particular" or "own" also gets "rotationRole" and "ownStart" (its own
    start, exactly as a conversation's trigger, as the plugin reads it: a boss start already turned into quest steps),
    which plugin 0.9.0 (supports word "rotation:own_start") arms like any conversation's start, under the rotation's
    switches and conditions. From web tool 0.8.3 / plugin 0.9.2 (CONTRACT.md 6n, supports word "multi_trigger"), a
    multi-start dialogue in a rotation may also carry "extraOwnStarts" ([{"role": "particular"|"own", "trigger": ...}])
    and "alsoBackup": true when another of its starts takes turns as a backup.
    Its conditions are `when`: the member's own conditions in this rotation, joined with the
    conversation's own when the member says so (see member_when); none by default. src\\auto.inc MemberCanPlay checks them
    (switched on, has lines, everyone who speaks is there, these conditions), on top of the rotation's own, and passes
    over a member that cannot play. What it does afterwards (flags) still happens.
    `priority` (CONTRACT.md 6a): of the members that can play when the rotation picks and have not had their turn in its
    current round, only those with the highest priority are picked from (plugin 0.7.11; 0.7.10 left out the rounds); of
    several "particular" members for the same event the highest plays (6l). None = the conversation's own priority (its
    Priority box; 0 when it has none); a single line passes the priority on its row in the rotation, a dialogue brought in
    by a whole pack the higher of its own and the pack row's (pack_member_priority)."""
    out = dict(conv_for_plugin)
    prio = member_priority(conv_for_plugin.get("priority", 0) if priority is None else priority)
    rep = conv_for_plugin.get("repeat") if isinstance(conv_for_plugin.get("repeat"), dict) else MEMBER_DEFAULT_REPEAT
    out.update(id=game_id, trigger={"kind": "rotation"}, when=dict(when or {}),
               chancePercent=conv_for_plugin.get("chancePercent", 100), repeat=dict(MEMBER_DEFAULT_REPEAT, **rep),
               priority=prio, rotation=rotation_id)
    for k in ("extraTriggers", "rotationRole", "ownStart", "extraOwnStarts", "alsoBackup"):
        out.pop(k, None)
    if role in ("particular", "own"):
        if not isinstance(own_start, dict) or not own_start.get("kind"):
            raise ValueError("a dialogue that plays at its own start in a rotation needs that start")
        out.update(rotationRole=role, ownStart=dict(own_start))
        if extra_own_starts:
            cleaned_extra = []
            for e in extra_own_starts:
                if isinstance(e, dict) and e.get("role") in ("particular", "own") and isinstance(e.get("trigger"), dict) and e["trigger"].get("kind"):
                    cleaned_extra.append({"role": e["role"], "trigger": dict(e["trigger"])})
            if cleaned_extra:
                out["extraOwnStarts"] = cleaned_extra
        if also_backup:
            out["alsoBackup"] = True
    order = ("id", "name", "enabled", "notes", "pack", "steps", "trigger", "when", "chancePercent", "repeat",
             "priority", "setFlags", "clearFlags", "do", "rotation", "rotationRole", "ownStart", "extraOwnStarts",
             "alsoBackup")
    return dict({k: out[k] for k in order if k in out}, **{k: v for k, v in out.items() if k not in order})


# ------------------------------------------------------------------ the only thing someone says for a while (CONTRACT.md 6v)
def _quiet_parts(m):
    """What must hold for the rotation member `m` (as written for the game) to be able to play, as a list of <cond> parts:
    its conditions, everyone who always speaks in it being there, and plays left when it is "once" or "up to N"."""
    w = {k: v for k, v in (m.get("when") or {}).items() if k not in ("vars", "played")}
    there = [n for n in required_speakers(m.get("steps")) if n not in (w.get("present") or [])]
    if there:
        w["present"] = list(w.get("present") or []) + there
    parts = [w] if w else []
    parts += [dict(x) for x in (m.get("when") or {}).get("vars") or []]
    parts += [dict(x, played=m["id"] if x.get("played") == "this" else x.get("played"))
              for x in (m.get("when") or {}).get("played") or []]
    rep = m.get("repeat") or {}
    if rep.get("mode") in ("once", "limited"):
        parts.append({"played": m["id"], "is": "<", "value": 1 if rep["mode"] == "once" else int(rep.get("times") or 1)})
    return parts


def _depth(steps):
    return max([1 + _depth(w.get("steps")) for s in steps or [] if is_branch(s) for _, w in _ways(s)] + [0])


def quiet_others(members, rot_when=None):
    """The switch "says nothing else from this rotation" (web tool 0.5.1). `members`: everything one rotation has, as
    written for the game (as_member_for_plugin); the marked ones also have "quiet": True (taken off here). While a marked
    one can play as far as its conditions go, every other member in which the same person speaks has nothing to say, so the
    plugin passes it over (src\\auto.inc MemberBlock: "it has nothing to say right now"): its lines are written to play only
    if the marked one's conditions do not hold. Everyone else keeps their turns, and two marked ones of the same person take
    turns with each other. "Whoever you control" is the same person as a companion while you play as them. Changes the
    members in place and returns [{"member": the marked one, "others": [names of those it quiets], "always": it has nothing
    that can stop it, so they never play, "tooDeep": [names that cannot be quieted: their branches are already as deep as the
    plugin reads]}]."""
    marked = [m for m in members if m.pop("quiet", False) and m.get("enabled", True)]
    if not marked:
        return []
    says = {id(m): {s.get("speaker") for s in iter_lines(m.get("steps"))} for m in members}

    def stops(q):       # (that its own speakers are there stops nothing: without them the others could not speak either)
        w = dict(q.get("when") or {})
        w["present"] = [n for n in w.get("present") or [] if n not in required_speakers(q.get("steps"))]
        return bool(conditions_that_can_stop(w, rot_when)) or (q.get("repeat") or {}).get("mode", "always") != "always"
    notes = {id(q): {"member": q, "others": [], "tooDeep": [], "always": not stops(q)} for q in marked}
    quiet = {id(q): _quiet_parts(q) for q in marked}
    for m in members:
        if any(m is q for q in marked):
            continue
        whens, by = [], []
        for q in marked:
            mine, theirs, parts = says[id(q)], says[id(m)], jcopy(quiet[id(q)])
            if not mine & theirs:
                if "controlled" not in mine | theirs:
                    continue
                as_who = [n for n in MAIN_SPEAKERS if n in (mine if "controlled" in theirs else theirs)]
                first = parts[0] if parts and not ("var" in parts[0] or "played" in parts[0]) else None
                if first is None:
                    parts.insert(0, {"playingAs": as_who})
                else:
                    first["playingAs"] = [n for n in first.get("playingAs") or as_who if n in as_who]
                if not as_who or (first is not None and not first["playingAs"]):
                    continue
            whens.append(parts)
            by.append(q)
        if not whens:
            continue
        if any(not parts for parts in whens):      # nothing ever stops the marked one
            m["enabled"] = False
        else:
            conds = [p[0] if len(p) == 1 else {"all": p} for p in whens]
            cond = {"not": conds[0] if len(conds) == 1 else {"any": conds}}
            steps = m.get("steps") or []
            if len(steps) == 1 and not is_branch(steps[0]) and steps[0].get("if") is None:
                new = [dict(steps[0], **{"if": cond})]
            elif _depth(steps) < MAX_DEPTH and sum(1 for _ in walk_steps(steps)) < MAX_STEP_ITEMS:
                new = [{"type": "branch", "branches": [{"if": cond, "label": "", "steps": steps}], "ifNone": "stop"}]
            else:
                for q in by:
                    notes[id(q)]["tooDeep"].append(m.get("name"))
                continue
            # who always speaks in it must still be there for it to be picked (the plugin only asks for the speakers of
            # lines without "if", outside branches)
            there = [n for n in required_speakers(steps) if n not in ((m.get("when") or {}).get("present") or [])]
            if there:
                m["when"] = dict(m.get("when") or {}, present=list((m.get("when") or {}).get("present") or []) + there)
            m["steps"] = new
        for q in by:
            notes[id(q)]["others"].append(m.get("name"))
    return [notes[id(q)] for q in marked]


# ------------------------------------------------------------------ a member that plays first in every round (web tool 0.6.13)
# Plugin 0.7.11 (CONTRACT.md 6a): a rotation picks the highest priority among the members that can play and have not had
# their turn in its current round; once every one that can play has had its turn, a new round starts. A member at the top
# priority that can ALWAYS play therefore plays first in every round, and the others take their turns after it. The web
# tool says so in a calm note (from 0.6.11 to 0.6.12 a warning: plugin 0.7.10 picked the top every time, so the lower
# members never got a turn); it never stops anything, and it never minds the same line being in several rotations or
# rows (the context is what matters).
def _rotation_makes_it_true(k, v, rot_when):
    """True when the rotation's own conditions, checked first for every member, already make the member's condition
    `k` = `v` hold, so it can never be what stops the member: the very same condition; for "one of these" that only one
    can be true of at a time (who you play, the part of the day, the body temperature's stage, the last memory) when
    the rotation allows nothing the member does not ("playing as Kliff" on a member of a rotation that already says
    "playing as Kliff"); for "every one of these" lists when the rotation already asks for all of the member's."""
    r = (rot_when or {}).get(k)
    if r in (None, [], {}, "", False):
        return False
    if r == v:
        return True
    if isinstance(r, list) and isinstance(v, list):
        if k in WHEN_ONE_AT_A_TIME:
            return all(x in v for x in r)
        if k in WHEN_ALL_OF:
            return all(x in r for x in v)
    return False


def conditions_that_can_stop(when, rot_when=None):
    """The names of a rotation member's conditions that can be false when the rotation picks. `when` is the member's
    conditions as written for the game (its own "Only when…", joined with the dialogue's own when it keeps them; see
    member_when), `rot_when` the rotation's own. Every condition that is set counts (a time of day, a place, someone being
    there, a quest step, a flag, "playing as"…), except one the rotation's own conditions already make true (see
    _rotation_makes_it_true): the rotation's own conditions are the same for all its members, so they never let one
    member play while another waits. Empty = the member can play every time the rotation's moment comes."""
    return [k for k, v in (when or {}).items()
            if v not in (None, [], {}, "", False) and not _rotation_makes_it_true(k, v, rot_when)]


def _first_in_round_note(name, prio, others_at_top, plain, by_pack=False):
    """The note in words, as the page and the save report show it. by_pack: a dialogue that has its priority from the
    whole pack's row that brings it in (higher than its own Priority box). others_at_top: other members share its
    priority (they may have conditions, so only "any … that can play")."""
    src = " (from its pack’s row in the rotation)" if by_pack else ""
    what = "no conditions" if plain else "no conditions beyond the rotation’s own"
    if others_at_top:
        return (f"‘{name}’ has priority {prio}{src} and {what}, so it plays first in every round, along with any other "
                f"priority-{prio} member that can play; the others take their turns after them.")
    return f"‘{name}’ has priority {prio}{src} and {what}, so it plays first in every round; the others take their turns after it."


def priority_warnings(rotation, members):
    """The members of one rotation that play first in every round (a note, not a warning, from web tool 0.6.13; the
    name is kept from when it was one): at the rotation's top priority, that priority higher than at least one other
    member's, and no condition that can be false when the rotation picks (conditions_that_can_stop).
    rotation: as sent to the game ({"id", "name", "when"}, its bosses already turned into quest steps).
    members: what it picks from, as written for the game (as_member_for_plugin: "id", "name", "enabled", "when",
        "priority"), each also with "row" (expand_rotations), "from" ("row": its priority is the one on its row in the
        rotation, a line's own or the whole pack's that brings it in, also a dialogue's when the pack row's is higher than
        its own Priority box, web tool 0.6.12; "own": a dialogue's own Priority box) and, for a dialogue, "conversation"
        (its id in the web tool) and "ownIgnored" (it has conditions of its own that do not count here, because its row
        does not keep them).
    Switched-off members never play, so they count on neither side. A pack's dialogues raised to the top by the pack row
    are judged like any member: with conditions that can stop them (their own, kept by the row, or the row's) they are
    fine; the pack's loose lines have only the row's conditions, so without those they are named.
    Returns [{"rotation", "rotationName", "id", "name", "row", "conversation", "from", "priority", "lower" (how many
    members are below it), "atTop" (how many share its priority, itself too), "plain" (no conditions at all, not even
    ones the rotation already makes true), "ownIgnored", "note" (in words)}] in the rotation's order; [] when all members
    share one priority."""
    live = [m for m in members if m.get("enabled", True)]
    if not live:
        return []
    prio = {id(m): member_priority(m.get("priority")) for m in live}
    top = max(prio.values())
    lower = sum(1 for m in live if prio[id(m)] < top)
    if not lower:
        return []
    at_top = sum(1 for m in live if prio[id(m)] == top)
    out = []
    for m in live:
        if prio[id(m)] != top or conditions_that_can_stop(m.get("when"), rotation.get("when")):
            continue
        src = m.get("from") or ("own" if m.get("conversation") else "row")
        by_pack = bool(m.get("conversation")) and src == "row"
        out.append({"rotation": rotation.get("id"), "rotationName": rotation.get("name"), "id": m.get("id"),
                    "name": m.get("name"), "row": m.get("row"), "conversation": m.get("conversation"), "from": src,
                    "priority": top, "lower": lower, "atTop": at_top, "plain": not m.get("when"),
                    "ownIgnored": bool(m.get("ownIgnored")),
                    "note": _first_in_round_note(m.get("name"), top, at_top > 1, not m.get("when"), by_pack)})
    return out


def _member_whens(rule):
    """The own conditions of a rotation's members, and (web tool 0.7.0) the condition objects inside a dialogue's lines and
    branches (cond_leaves): every place besides the rule's own `when` where a drawn area can be named."""
    return [m["when"] for m in rule.get("members") or [] if isinstance(m, dict) and isinstance(m.get("when"), dict)] + \
        cond_leaves(rule)


def area_refs(rule):
    """Every area id a conversation or rotation points at (additional starts and rotation members' own conditions included)."""
    w = rule.get("when") or {}
    lists = [t.get("areas") for t in conv_triggers(rule)] + [w.get("inAreas"), w.get("notInAreas")]
    for mw in _member_whens(rule):
        lists += [mw.get("inAreas"), mw.get("notInAreas")]
    out = []
    for v in lists:
        for a in v if isinstance(v, list) else []:
            if a not in out:
                out.append(a)
    return out


def _drop_area(rule, aid):
    """Take an area out of a conversation's or rotation's lists (additional starts and members' own conditions included).
    If an additional start loses its last area, that extra start is dropped; if the main start loses its last area and
    additional starts remain, the first remaining one becomes the main start. Returns True when the rule lost its only start."""
    t, w = rule.get("trigger") or {}, rule.get("when") or {}
    extra = rule.get("extraTriggers") if isinstance(rule.get("extraTriggers"), list) else []
    trig_dicts = [t] + [et for et in extra if isinstance(et, dict)]
    for d, k in [(td, "areas") for td in trig_dicts] + [(w, "inAreas"), (w, "notInAreas")] + \
            [(mw, k) for mw in _member_whens(rule) for k in ("inAreas", "notInAreas")]:
        if isinstance(d.get(k), list) and aid in d[k]:
            d[k] = [a for a in d[k] if a != aid]
            if not d[k] and d not in trig_dicts:
                del d[k]
    if extra:
        kept = [et for et in extra if not (isinstance(et, dict) and et.get("kind") in ("enter_area", "leave_area")
                                           and not et.get("areas"))]
        if kept:
            rule["extraTriggers"] = kept
        else:
            rule.pop("extraTriggers", None)
    for m in rule.get("members") or []:
        if isinstance(m, dict) and m.get("when") == {}:
            del m["when"]
    prune_conds(rule)
    if t.get("kind") in ("enter_area", "leave_area") and not t.get("areas"):
        rem = rule.get("extraTriggers") or []
        if rem:
            rule["trigger"] = rem[0]
            if len(rem) > 1:
                rule["extraTriggers"] = rem[1:]
            else:
                rule.pop("extraTriggers", None)
            return False
        return True
    return False


# ------------------------------------------------------------------ lines that play only if, branches, variables
# Web tool 0.7.0, CONTRACT.md 6k. A dialogue's steps are lines and branch blocks:
#   a line   {"speaker", "lineKey", "voice", "pauseBeforeMs", "durationMs", ("soundFormat"), ("thought"), "if": <cond>, "do": [<action>]}
#   a branch {"type": "branch", "branches": [{"if": <cond>, "label", "steps": [...]}], "else": {"label", "steps"},
#             "ifNone": "stop" | "continue"}
# <cond> is a when-style object (every field of `when`), {"all": [...]}, {"any": [...]}, {"not": <cond>},
# {"var": name, "is": op, "value": v} or {"played": "this" | conversation id, "is": op, "value": n}.
# Variables hold a number, a word (text) or true; a flag is a variable that is true or has no value.
VAR_RE = FLAG_RE
VAR_OPS = ("=", "!=", "<", "<=", ">", ">=", "set", "unset")
PLAYED_OPS = ("=", "!=", "<", "<=", ">", ">=")
ORDER_OPS = ("<", "<=", ">", ">=")
IF_NONE = ("stop", "continue")
MAX_STEP_ITEMS = 200      # lines and branch blocks, at every depth (the plugin's limit: CONTRACT.md 6k)
MAX_DEPTH = 8             # branches inside branches
MAX_WAYS = 16             # ways in one branch block ("otherwise" not counted)
MAX_COND_DEPTH = 8        # groups inside groups in one condition
MAX_COND_LEAVES = 64      # conditions in one condition
MAX_ACTIONS = 32          # actions in one list
MAX_TEXT_VALUE = 200      # characters of a word a variable may hold
MAX_LABEL = 80
OP_WORDS = {"=": "is", "!=": "is not", "<": "is less than", "<=": "is at most", ">": "is more than",
            ">=": "is at least", "set": "has a value", "unset": "has no value"}
EMPTY_COND = "This condition is empty: pick what must be true, or turn “Only if…” off."
VAR_NAME_HELP = "use letters, digits, _ - or . (up to 40, no spaces)"


def clean_value(v):
    """A value a variable can hold: a number, a word (text, up to 200 characters) or true. Raises ValueError in words."""
    if v is True:
        return True
    if v is False or v is None:
        raise ValueError("Give a value: a number, a word or yes. (To take a variable's value away, use “clear”.)")
    if isinstance(v, (int, float)):
        if v != v or v in (float("inf"), float("-inf")) or abs(v) > 1e12:
            raise ValueError("Use a number between -1,000,000,000,000 and 1,000,000,000,000.")
        return int(v) if float(v).is_integer() else float(v)
    if isinstance(v, str):
        if not v.strip():
            raise ValueError("Give a value: a number, a word or yes.")
        if len(v) > MAX_TEXT_VALUE:
            raise ValueError(f"A word a variable holds can be up to {MAX_TEXT_VALUE} characters.")
        return v
    raise ValueError("Give a value: a number, a word or yes.")


def _var_name(v):
    if not isinstance(v, str) or not VAR_RE.match(v):
        raise ValueError(f"'{v}' is not a usable variable name: {VAR_NAME_HELP}.")
    return v


def _clean_var_cond(c, errs, prefix):
    extra = [x for x in c if x not in ("var", "is", "value")]
    if extra:
        errs[prefix] = f"A variable's condition has only 'var', 'is' and 'value', not '{extra[0]}'."
        return None
    try:
        name = _var_name(c.get("var"))
    except ValueError as ex:
        errs[f"{prefix}.var"] = str(ex)
        return None
    op = c.get("is") or ("=" if "value" in c else "set")
    if op not in VAR_OPS:
        errs[f"{prefix}.is"] = ("Say how to compare: " + ", ".join(f"“{OP_WORDS[o]}” ({o})" for o in VAR_OPS) + ".")
        return None
    if op in ("set", "unset"):
        return {"var": name, "is": op}
    if "value" not in c:
        errs[f"{prefix}.value"] = f"“{name} {OP_WORDS[op]} …”: give the value to compare with."
        return None
    try:
        val = clean_value(c["value"])
    except ValueError as ex:
        errs[f"{prefix}.value"] = str(ex)
        return None
    if op in ORDER_OPS and (isinstance(val, bool) or not isinstance(val, (int, float))):
        errs[f"{prefix}.value"] = f"“{OP_WORDS[op]}” compares numbers: give a number."
        return None
    return {"var": name, "is": op, "value": val}


def _clean_played_cond(c, errs, prefix, allow_this=True):
    extra = [x for x in c if x not in ("played", "is", "value")]
    if extra:
        errs[prefix] = f"“Has played” has only 'played', 'is' and 'value', not '{extra[0]}'."
        return None
    which = c.get("played")
    if which == "this":
        if not allow_this:
            errs[f"{prefix}.played"] = "Pick a dialogue (a rotation does not count its own plays)."
            return None
    elif not (isinstance(which, str) and ID_RE.match(which)):
        errs[f"{prefix}.played"] = ("Say which dialogue: “this” (this one) or another dialogue's id (c_…)."
                                    if allow_this else "Pick a dialogue's id (c_…).")
        return None
    op = c.get("is") or "="
    if op not in PLAYED_OPS:
        errs[f"{prefix}.is"] = ("Say how to compare: " + ", ".join(f"“{OP_WORDS[o]}” ({o})" for o in PLAYED_OPS) + ".")
        return None
    try:
        n = _num(c.get("value"), 0, 100000)
    except (TypeError, ValueError):
        errs[f"{prefix}.value"] = "How many times: use a whole number from 0 to 100000."
        return None
    return {"played": which, "is": op, "value": n}


def _clean_cond(c, spec, errs, prefix, known=None, depth=0, leaves=None):
    """One condition (<cond> above), cleaned; errors go into `errs` under `prefix` ("steps[2].if", "...if.all[1].var").
    Returns the clean condition, or None when it is unusable."""
    leaves = [0] if leaves is None else leaves
    if depth > MAX_COND_DEPTH:
        errs[prefix] = f"Groups can sit inside each other up to {MAX_COND_DEPTH} deep."
        return None
    if not isinstance(c, dict) or not c:
        errs[prefix] = EMPTY_COND
        return None
    special = [k for k in ("all", "any", "not", "var", "played") if k in c]
    if not special:      # every field of `when`: all must hold
        before = len(errs)
        w = _clean_when(c, spec, errs, prefix, known)
        if not w and len(errs) == before:
            errs[prefix] = EMPTY_COND
            return None
        leaves[0] += len(w)
        if leaves[0] > MAX_COND_LEAVES:
            errs[prefix] = f"One condition can hold up to {MAX_COND_LEAVES} parts."
        return w
    k = special[0]
    if k in ("all", "any", "not"):
        extra = [x for x in c if x != k]
        if extra:
            errs[prefix] = f"A group “{k}” holds only its conditions, not '{extra[0]}'."
            return None
        if k == "not":
            inner = _clean_cond(c["not"], spec, errs, f"{prefix}.not", known, depth + 1, leaves)
            return {"not": inner} if inner is not None else None
        items = c[k]
        if not isinstance(items, list) or not items:
            errs[prefix] = ("“All of these” needs at least one condition." if k == "all"
                            else "“Any of these” needs at least one condition.")
            return None
        out = [_clean_cond(x, spec, errs, f"{prefix}.{k}[{i}]", known, depth + 1, leaves) for i, x in enumerate(items)]
        out = [x for x in out if x is not None]
        return {k: out} if out else None
    leaves[0] += 1
    if leaves[0] > MAX_COND_LEAVES:
        errs[prefix] = f"One condition can hold up to {MAX_COND_LEAVES} parts."
    if k == "var":
        return _clean_var_cond(c, errs, prefix)
    return _clean_played_cond(c, errs, prefix)


def clean_cond(c, spec, known=None, prefix="if"):
    """A condition on its own (scripts, tests): the clean condition, or ValidationError."""
    errs = {}
    out = _clean_cond(c, spec, errs, prefix, known)
    if errs:
        raise ValidationError(errs)
    return out


def _clean_actions(v, errs, prefix):
    """What to change when a line is said or a dialogue has played: [{"set": name, "to": value}, {"add": name, "by":
    number}, {"clear": name}], one change per variable."""
    if v is None or v == []:
        return []
    if isinstance(v, dict):
        v = [v]
    if not isinstance(v, list):
        errs[prefix] = "What to change must be a list of changes."
        return []
    if len(v) > MAX_ACTIONS:
        errs[prefix] = f"Up to {MAX_ACTIONS} changes in one place."
    out, seen = [], set()
    for i, a in enumerate(v[:MAX_ACTIONS]):
        ap = f"{prefix}[{i}]"
        kinds = [k for k in ("set", "add", "clear") if isinstance(a, dict) and k in a]
        if len(kinds) != 1:
            errs[ap] = ("A change sets, adds to or clears one variable: {\"set\": name, \"to\": value}, "
                        "{\"add\": name, \"by\": number} or {\"clear\": name}.")
            continue
        k = kinds[0]
        extra = [x for x in a if x not in (k, {"set": "to", "add": "by", "clear": k}[k])]
        if extra:
            errs[ap] = f"A change has no '{extra[0]}'."
            continue
        try:
            name = _var_name(a[k])
        except ValueError as ex:
            errs[ap] = str(ex)
            continue
        if name in seen:
            errs[ap] = f"“{name}” is changed twice here; keep one change per variable."
            continue
        seen.add(name)
        try:
            if k == "set":
                out.append({"set": name, "to": clean_value(a.get("to"))})
            elif k == "add":
                by = a.get("by", 1)
                if isinstance(by, bool) or not isinstance(by, (int, float)) or by != by or abs(by) > 1e12:
                    raise ValueError(f"Add to “{name}”: give a number (a minus number takes away).")
                if by == 0:
                    raise ValueError(f"Adding 0 to “{name}” changes nothing: give another number.")
                out.append({"add": name, "by": int(by) if float(by).is_integer() else float(by)})
            else:
                out.append({"clear": name})
        except ValueError as ex:
            errs[ap] = str(ex)
    return out


def clean_actions(v, prefix="do"):
    errs = {}
    out = _clean_actions(v, errs, prefix)
    if errs:
        raise ValidationError(errs)
    return out


def _label(v, errs, key):
    s = str(v or "").strip()
    if len(s) > MAX_LABEL:
        errs[key] = f"A name for a way can be up to {MAX_LABEL} characters."
        s = s[:MAX_LABEL]
    return s


def _clean_line(s, spec, errs, p, known):
    st = {"speaker": str(s.get("speaker") or ""), "lineKey": str(s.get("lineKey") or ""),
          "voice": str(s.get("voice") or "")}
    if st["speaker"] not in STEP_SPEAKERS:
        errs[f"{p}.speaker"] = "Pick Kliff, Oongka, Damiane, whoever you control or someone in the game."
    if not st["lineKey"]:
        errs[f"{p}.lineKey"] = "Pick a line."
    for f, hi in (("pauseBeforeMs", 600000), ("durationMs", 600000)):
        try:
            st[f] = _num(s.get(f, 0) or 0, 0, hi)
        except (TypeError, ValueError):
            errs[f"{p}.{f}"] = "Use a whole number of milliseconds (0 or more)."
    if s.get("soundFormat") in (1, "1"):   # one of the owner's own recordings (CONTRACT.md 6b)
        st["soundFormat"] = 1
        if st["speaker"] == "controlled":
            errs[f"{p}.speaker"] = "A custom line is said by the one it was recorded for (change that on the Packs tab)."
    if s.get("thought"):                   # inner dialogue: said with no mouth movement (CONTRACT.md 6x)
        st["thought"] = True
    if s.get("if") is not None:
        cond = _clean_cond(s["if"], spec, errs, f"{p}.if", known)
        if cond is not None:
            st["if"] = cond
    acts = _clean_actions(s.get("do"), errs, f"{p}.do")
    if acts:
        st["do"] = acts
    return st


def _clean_branch(s, spec, errs, p, known, depth, count):
    if depth >= MAX_DEPTH:
        errs[p] = f"Branches can sit inside each other up to {MAX_DEPTH} deep."
    ways = s.get("branches")
    if not isinstance(ways, list) or not ways:
        errs[f"{p}.branches"] = "A branch needs at least one way, with when it is taken (“If …”)."
        ways = ways if isinstance(ways, list) else []
    if len(ways) > MAX_WAYS:
        errs[f"{p}.branches"] = f"One branch can split into up to {MAX_WAYS} ways (and “Otherwise”)."
    out_ways = []
    for j, b in enumerate(ways[:MAX_WAYS]):
        bp = f"{p}.branches[{j}]"
        if not isinstance(b, dict):
            errs[bp] = "Each way must be an object."
            continue
        cond = None
        if b.get("if") in (None, {}):
            errs[f"{bp}.if"] = "Say when this way is taken: pick at least one condition."
        else:
            cond = _clean_cond(b["if"], spec, errs, f"{bp}.if", known)
        out_ways.append({"if": cond if cond is not None else {}, "label": _label(b.get("label"), errs, f"{bp}.label"),
                         "steps": _clean_steps(b.get("steps"), spec, errs, f"{bp}.steps", known, depth + 1, count)})
    out = {"type": "branch", "branches": out_ways}
    els = s.get("else")
    if isinstance(els, list):          # scripts may give the "otherwise" lines as a plain list
        els = {"steps": els}
    if els not in (None, False):
        if not isinstance(els, dict):
            errs[f"{p}.else"] = "“Otherwise” must be an object with its steps."
        else:
            out["else"] = {"label": _label(els.get("label"), errs, f"{p}.else.label"),
                           "steps": _clean_steps(els.get("steps"), spec, errs, f"{p}.else.steps", known, depth + 1, count)}
    none = s.get("ifNone") or "stop"
    if none not in IF_NONE:
        errs[f"{p}.ifNone"] = "If none of these ways is taken: “stop” (the dialogue ends) or “continue” (it carries on)."
        none = "stop"
    out["ifNone"] = none
    return out


def _clean_steps(raw, spec, errs, prefix, known, depth=0, count=None):
    """A list of steps (lines and branch blocks), cleaned. Error keys: "steps[2].lineKey",
    "steps[1].branches[0].steps[3].if.present", ... The top list's prefix is "steps"."""
    count = [0] if count is None else count
    if raw is None:
        return []
    if not isinstance(raw, list):
        errs[prefix] = "Steps must be a list."
        return []
    out = []
    for i, s in enumerate(raw):
        p = f"{prefix}[{i}]"
        if not isinstance(s, dict):
            errs[p] = "Each step must be an object."
            continue
        count[0] += 1
        if count[0] == MAX_STEP_ITEMS + 1:
            errs["steps"] = f"A dialogue can have up to {MAX_STEP_ITEMS} steps (every line and every branch counts, also inside branches)."
        t = s.get("type") or "line"
        if t == "branch":
            out.append(_clean_branch(s, spec, errs, p, known, depth, count))
        elif t == "line":
            out.append(_clean_line(s, spec, errs, p, known))
        else:
            errs[f"{p}.type"] = "A step is a line or a branch."
    return out


# ---- reading the tree
def is_branch(step):
    return isinstance(step, dict) and step.get("type") == "branch"


def _ways(step):
    """The ways of a branch block with their paths' last part: [(key, way)], "otherwise" last."""
    out = [(f"branches[{j}]", w) for j, w in enumerate(step.get("branches") or []) if isinstance(w, dict)]
    if isinstance(step.get("else"), dict):
        out.append(("else", step["else"]))
    return out


def walk_steps(steps, prefix="steps"):
    """Every step at every depth, in play order: yields (path, step); a branch block comes before its ways."""
    for i, s in enumerate(steps or []):
        if not isinstance(s, dict):
            continue
        p = f"{prefix}[{i}]"
        yield p, s
        if is_branch(s):
            for key, w in _ways(s):
                yield from walk_steps(w.get("steps"), f"{p}.{key}.steps")


def iter_lines(steps):
    """Every line step at every depth, in play order (a branch's ways one after the other)."""
    return [s for _, s in walk_steps(steps) if not is_branch(s)]


def count_lines(steps):
    return len(iter_lines(steps))


def map_lines(steps, fn):
    """The steps with fn(line) applied to every line at every depth; a line for which fn returns None is left out."""
    out = []
    for s in steps or []:
        if is_branch(s):
            b = dict(s, branches=[dict(w, steps=map_lines(w.get("steps"), fn)) for w in s.get("branches") or []])
            if isinstance(s.get("else"), dict):
                b["else"] = dict(s["else"], steps=map_lines(s["else"].get("steps"), fn))
            out.append(b)
        else:
            n = fn(s)
            if n is not None:
                out.append(n)
    return out


def cond_leaves(rule):
    """Every condition object of "only if" fields inside a dialogue's lines and branches, at any depth, inside groups too
    (the very dicts, so changing one changes the dialogue): where drawn areas and bosses can be named besides `when`."""
    out = []

    def look(c):
        if not isinstance(c, dict):
            return
        if "all" in c or "any" in c:
            for x in c.get("all") or c.get("any") or []:
                look(x)
        elif "not" in c:
            look(c["not"])
        elif "var" not in c and "played" not in c:
            out.append(c)
    for _, s in walk_steps(rule.get("steps")):
        if is_branch(s):
            for w in s.get("branches") or []:
                if isinstance(w, dict):
                    look(w.get("if"))
        else:
            look(s.get("if"))
    return out


def prune_conds(rule):
    """After something was taken out of the conditions inside a dialogue's lines and branches (a deleted drawn area): empty
    parts go; a line whose whole "Only if" is gone always plays again; a way's empty condition stays empty (the editor then
    asks for one)."""
    def prune(c):
        if not isinstance(c, dict) or not c:
            return None
        for k in ("all", "any"):
            if k in c:
                kids = [y for y in (prune(x) for x in c[k] or []) if y is not None]
                return {k: kids} if kids else None
        if "not" in c:
            inner = prune(c["not"])
            return {"not": inner} if inner is not None else None
        return c
    for _, s in walk_steps(rule.get("steps")):
        if is_branch(s):
            for w in s.get("branches") or []:
                if isinstance(w, dict):
                    w["if"] = prune(w.get("if")) or {}
        elif s.get("if") is not None:
            p = prune(s["if"])
            if p is None:
                del s["if"]
            else:
                s["if"] = p


def uses_branching(conv):
    """True when the dialogue needs a plugin that lists "branching" (CONTRACT.md 6k): a branch block, a line that plays
    only if, a line that changes variables, or a change after it has played that is more than switching a flag on
    (set to yes) or off (clear)."""
    for _, s in walk_steps(conv.get("steps")):
        if is_branch(s) or s.get("if") is not None or s.get("do"):
            return True
    return flags_of_actions(conv.get("do")) is None


def flags_of_actions(actions):
    """(flags switched on, flags switched off) when every change is "set to yes" or "clear" (what setFlags / clearFlags
    say), else None."""
    on, off = [], []
    for a in actions or []:
        if "set" in a and a.get("to") is True:
            on.append(a["set"])
        elif "clear" in a:
            off.append(a["clear"])
        else:
            return None
    return on, off


def required_speakers(steps):
    """Who must be with you for the dialogue to start by itself (CONTRACT.md 6k): the speakers of the lines that always
    play, outside every branch and without "if". "Whoever you control" is always there."""
    have = {s.get("speaker") for s in steps or [] if isinstance(s, dict) and not is_branch(s) and s.get("if") is None}
    return [n for n in MAIN_SPEAKERS if n in have]


def guaranteed_present(cond, negated=False):
    """The companions that are surely with you whenever `cond` holds (or, negated, whenever it does not hold)."""
    if not isinstance(cond, dict) or not cond:
        return set()
    if "not" in cond:
        return guaranteed_present(cond["not"], not negated)
    if "all" in cond or "any" in cond:
        parts = [guaranteed_present(x, negated) for x in cond.get("all") or cond.get("any") or []]
        if not parts:
            return set()
        joins = ("all" in cond) != negated          # all: every part holds (or, negated: none of "any" holds)
        return set().union(*parts) if joins else set.intersection(*parts)
    if "var" in cond or "played" in cond:
        return set()
    if negated:      # not every field holds: only "X is NOT with you" alone tells us X is there
        if list(cond) == ["absent"] and len(cond["absent"]) == 1:
            return set(cond["absent"])
        return set()
    out = set(cond.get("present") or [])
    if len(cond.get("playingAs") or []) == 1:
        out |= set(cond["playingAs"])
    return out


def _cap(s):
    return s[:1].upper() + s[1:]


def _way_words(step, key):
    if key == "else":
        lbl = (step.get("else") or {}).get("label")
        return f"“{lbl}”" if lbl else "“Otherwise”"
    j = int(key[len("branches["):-1])
    lbl = (step.get("branches") or [])[j].get("label")
    return f"“{lbl}”" if lbl else f"way {j + 1}"


def stop_warnings(conv):
    """The lines where the dialogue stops when their speaker is not with you (CONTRACT.md 6k): lines without "if" whose
    speaker is neither required (a line that always plays, outside branches; the dialogue then does not start by itself
    without them) nor sure to be there (ticked in "With the player", the one you play, or the way's own conditions).
    Returns [{"path", "speaker", "never" (the dialogue says they are NOT with you), "where", "message"}]."""
    when = conv.get("when") or {}
    base = set(required_speakers(conv.get("steps"))) | guaranteed_present(when)
    absent = set(when.get("absent") or [])
    out = []

    def walk(steps, prefix, sure, where):
        for i, s in enumerate(steps or []):
            if not isinstance(s, dict):
                continue
            p = f"{prefix}[{i}]"
            if is_branch(s):
                earlier = set()
                ways = _ways(s)
                for key, w in ways:
                    here = set(earlier)
                    if key != "else":
                        here |= guaranteed_present(w.get("if"))
                        earlier |= guaranteed_present(w.get("if"), negated=True)
                    walk(w.get("steps"), f"{p}.{key}.steps", sure | here, where + [_way_words(s, key)])
                continue
            sp = s.get("speaker")
            if sp not in MAIN_SPEAKERS or s.get("if") is not None or sp in sure:
                continue
            name = SPEAKER_NAMES.get(sp, sp)
            never = sp in absent
            msg = (f"{name} is never with you in this dialogue (“NOT with the player”), so it always stops here."
                   if never else f"If {name} isn't with you, the dialogue stops here.")
            out.append({"path": p, "speaker": sp, "never": never, "where": " › ".join(where), "message": msg})
    walk(conv.get("steps"), "steps", base, [])
    return out


# ---- what a condition means, and whether it can ever hold
def var_holds(value, op, want=None):
    """Whether a variable holding `value` (None = no value) meets "is <op> <want>" (CONTRACT.md 6k): numbers compare as
    numbers and a variable without a value counts as 0 for them; a word or yes equals only the very same; a variable
    holding a word or yes is never more or less than a number (only "is not" holds)."""
    if op == "set":
        return value is not None
    if op == "unset":
        return value is None
    if want is True:
        eq = value is True
    elif isinstance(want, (int, float)):
        v = 0 if value is None else value
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return op == "!="
        return {"=": v == want, "!=": v != want, "<": v < want, "<=": v <= want, ">": v > want, ">=": v >= want}[op]
    else:
        eq = isinstance(value, str) and value == want
    return eq if op == "=" else (not eq) if op == "!=" else False


def _var_can_meet(rules):
    """Whether any value of a variable meets all of `rules` [(op, value)]."""
    nums = [v for _, v in rules if isinstance(v, (int, float)) and not isinstance(v, bool)]
    cands = [None, True, 0, "\u0000a word nobody uses"] + [v for _, v in rules if v is not None] + \
            [n + d for n in nums for d in (-1, -0.5, 0.5, 1)]
    return any(all(var_holds(c, op, v) for op, v in rules) for c in cands)


def _plays_can_meet(rules):
    """Whether any number of plays meets all of `rules` [(op, n)]."""
    top = max([n for _, n in rules] + [0]) + 2
    return any(all(var_holds(n, op, v) for op, v in rules) for n in range(0, int(top) + 1))


def _gather(cond, acc):
    """What an "all of these" chain asks for, gathered into acc (only parts that must hold; "any" and "not" are left
    out): {"when": [when objects], "vars": {name: [(op, value)]}, "played": {which: [(op, n)]}}."""
    if not isinstance(cond, dict) or not cond:
        return
    if "all" in cond:
        for x in cond["all"]:
            _gather(x, acc)
    elif isinstance(cond.get("var"), str):
        acc["vars"].setdefault(cond["var"], []).append((cond.get("is"), cond.get("value")))
    elif isinstance(cond.get("played"), str):
        acc["played"].setdefault(cond["played"], []).append((cond.get("is"), cond.get("value")))
    elif "any" not in cond and "not" not in cond:
        acc["when"].append(cond)


def never_why(cond, base_when=None, labels=None):
    """Why `cond` (together with `base_when`, the dialogue's own "Only if") can never hold, in words, or "".
    Finds: someone both with you and not, a story step both done and not, two "one of these" that share nothing (who
    you play, the part of the day…), fighting and calm, a variable or play count no value can meet, and "any of these"
    whose every part is impossible."""
    labels = labels or {}
    if isinstance(cond, dict) and "any" in cond and cond["any"]:
        whys = [never_why(x, base_when, labels) for x in cond["any"]]
        if all(whys):
            return whys[0]
    acc = {"when": [base_when] if base_when else [], "vars": {}, "played": {}}
    _gather(cond, acc)
    merged = {}
    for w in acc["when"]:
        for k, v in (w or {}).items():
            if k in WHEN_ONE_AT_A_TIME and isinstance(v, list) and v:
                if k in merged:
                    both = [x for x in merged[k] if x in v]
                    if not both:
                        return f"“{labels.get(k, k)}” is asked twice with nothing in common"
                    merged[k] = both
                else:
                    merged[k] = list(v)
            elif k == "bountyCarry" and v not in (None, "any"):
                if merged.get(k) in (None, "any", "either"):
                    merged[k] = v
                elif v != "either" and merged[k] != v:
                    return "it asks for an outlaw on your back and on your mount at once"
            elif k == "combat" and v not in (None, "any"):
                if merged.get(k) not in (None, v):
                    return "it asks for a fight and for no fight at once"
                merged[k] = v
            elif isinstance(v, list):
                merged[k] = list(merged.get(k) or []) + [x for x in v if x not in (merged.get(k) or [])]
            else:
                merged.setdefault(k, v)
    for a, b in WHEN_NEVER_BOTH:
        # (an "is one of these" is looked at as each place asks for it: two such lists do not add up to one)
        for have in ([w.get(a) for w in acc["when"]] if a in WHEN_ONE_OF else [merged.get(a)]):
            both = _ruled_out(a, have, merged.get(b))
            if both:
                shown = ", ".join(SPEAKER_NAMES.get(x, str(x)) for x in both)
                return f"{shown} would have to be in both “{labels.get(a, a)}” and “{labels.get(b, b)}”"
    for name in merged.get("flagsSet") or []:
        acc["vars"].setdefault(name, []).append(("set", None))
    for name in merged.get("flagsClear") or []:
        acc["vars"].setdefault(name, []).append(("unset", None))
    for item in merged.get("vars") or []:
        if isinstance(item, dict) and item.get("var"):
            acc["vars"].setdefault(item["var"], []).append((item.get("is"), item.get("value")))
    for item in merged.get("played") or []:
        if isinstance(item, dict) and item.get("played"):
            acc["played"].setdefault(item["played"], []).append((item.get("is"), item.get("value")))
    for name, rules in acc["vars"].items():
        if not _var_can_meet(rules):
            return f"no value of “{name}” can meet all of: " + ", ".join(
                f"{OP_WORDS.get(op, op)}{'' if op in ('set', 'unset') else ' ' + _value_words(v)}" for op, v in rules)
    for which, rules in acc["played"].items():
        if not _plays_can_meet(rules):
            who = "this dialogue" if which == "this" else f"the dialogue {which}"
            return f"no number of plays of {who} can meet all of its “has played” conditions"
    return ""


def _value_words(v):
    if v is True:
        return "yes"
    if isinstance(v, str):
        return f"“{v}”"
    return str(v)


def variable_index(convs, rotations=()):
    """Every variable (flags too) the dialogues and rotations name: {name: {"set": [{"id", "name", "path", "what"}],
    "used": [{"id", "name", "path", "what"}], "kinds": ["number", "word", "yes"]}}. "set": what changes it (a dialogue's
    "When it has played", a line's "When this line is said", its flags); "used": the conditions that look at it."""
    out = {}

    def entry(n):
        return out.setdefault(n, {"set": [], "used": [], "kinds": []})

    def kind(v):
        return "yes" if v is True else "number" if isinstance(v, (int, float)) else "word"

    def note_actions(c, acts, path):
        for a in acts or []:
            k = "set" if "set" in a else "add" if "add" in a else "clear"
            e = entry(a[k])
            what = {"set": f"sets it to {_value_words(a.get('to'))}", "add": f"adds {a.get('by')}", "clear": "clears it"}[k]
            e["set"].append({"id": c.get("id"), "name": c.get("name"), "path": path, "what": what})
            if k == "set" and kind(a["to"]) not in e["kinds"]:
                e["kinds"].append(kind(a["to"]))
            if k == "add" and "number" not in e["kinds"]:
                e["kinds"].append("number")

    def note_cond(owner, cond, path):
        if not isinstance(cond, dict):
            return
        if "var" in cond:
            entry(cond["var"])["used"].append({"id": owner.get("id"), "name": owner.get("name"), "path": path,
                                               "what": f"{OP_WORDS.get(cond.get('is'), '')}"
                                                       + ("" if cond.get("is") in ("set", "unset") else " " + _value_words(cond.get("value")))})
            return
        for k in ("all", "any"):
            for i, x in enumerate(cond.get(k) or []):
                note_cond(owner, x, f"{path}.{k}[{i}]")
        if "not" in cond:
            note_cond(owner, cond["not"], f"{path}.not")
        for f, what in (("flagsSet", "has a value"), ("flagsClear", "has no value")):
            for n in cond.get(f) or [] if isinstance(cond.get(f), list) else []:
                entry(n)["used"].append({"id": owner.get("id"), "name": owner.get("name"), "path": f"{path}.{f}", "what": what})
        for i, item in enumerate(cond.get("vars") or [] if isinstance(cond.get("vars"), list) else []):
            if isinstance(item, dict) and item.get("var"):
                note_cond(owner, item, f"{path}.vars[{i}]")

    for c in convs or []:
        for n in c.get("setFlags") or []:
            note_actions(c, [{"set": n, "to": True}], "setFlags")
        for n in c.get("clearFlags") or []:
            note_actions(c, [{"clear": n}], "clearFlags")
        note_actions(c, c.get("do"), "do")
        note_cond(c, c.get("when"), "when")
        for p, s in walk_steps(c.get("steps")):
            if is_branch(s):
                for j, w in enumerate(s.get("branches") or []):
                    note_cond(c, w.get("if"), f"{p}.branches[{j}].if")
            else:
                note_cond(c, s.get("if"), f"{p}.if")
                note_actions(c, s.get("do"), f"{p}.do")
    for r in rotations or []:
        note_cond(r, r.get("when"), "when")
        for i, m in enumerate(r.get("members") or []):
            if isinstance(m, dict):
                note_cond(r, m.get("when"), f"members[{i}].when")
    return out


def rename_played(conv, renamed):
    """A dialogue's "how often another dialogue has played" conditions follow renamed ids ({old id: new id}, a pack
    added with ids of its own). Changes the dialogue in place."""
    if not renamed:
        return

    def fix(cond):
        if not isinstance(cond, dict):
            return
        if cond.get("played") in renamed:
            cond["played"] = renamed[cond["played"]]
        for k in ("all", "any"):
            for x in cond.get(k) or []:
                fix(x)
        if "not" in cond:
            fix(cond["not"])
    for item in (conv.get("when") or {}).get("played") or []:
        fix(item)
    for _, s in walk_steps(conv.get("steps")):
        if is_branch(s):
            for w in s.get("branches") or []:
                fix(w.get("if"))
        else:
            fix(s.get("if"))


def played_refs(conv):
    """The other dialogues a dialogue's conditions count the plays of: [(path, id)]."""
    out = []

    def look(cond, path):
        if not isinstance(cond, dict):
            return
        if cond.get("played") not in (None, "this"):
            out.append((path, cond["played"]))
        for k in ("all", "any"):
            for i, x in enumerate(cond.get(k) or []):
                look(x, f"{path}.{k}[{i}]")
        if "not" in cond:
            look(cond["not"], f"{path}.not")
    for i, item in enumerate((conv.get("when") or {}).get("played") or []):
        look(item, f"when.played[{i}]")
    for p, s in walk_steps(conv.get("steps")):
        if is_branch(s):
            for j, w in enumerate(s.get("branches") or []):
                look(w.get("if"), f"{p}.branches[{j}].if")
        else:
            look(s.get("if"), f"{p}.if")
    return out


def branch_warnings(conv, spec=None, set_somewhere=None, conv_ids=None):
    """Warnings about lines that play only if, branches and variables (saved anyway): where the dialogue stops when
    someone is not with you, ways without lines, conditions that can never hold, variables nothing changes, plays of a
    dialogue that does not exist. [{"field", "message"}] (field: the step's path)."""
    labels = {c["name"]: c["label"] for c in (spec or {}).get("conditions", [])}
    when = conv.get("when") or {}
    out = [{"field": w["path"], "message": w["message"], "speaker": w["speaker"]} for w in stop_warnings(conv)]
    req = required_speakers(conv.get("steps"))
    clash = [n for n in req if n in (when.get("absent") or [])]
    if clash:
        names = " and ".join(SPEAKER_NAMES.get(n, n) for n in clash)
        out.append({"field": "when.absent", "message": f"{names} {'speak lines' if len(clash) > 1 else 'speaks a line'} "
                    "that always play, so this dialogue needs them with you; with “NOT with the player” it never starts by "
                    "itself. Give those lines an “Only if…”, or put them in a branch."})
    for p, s in walk_steps(conv.get("steps")):
        if is_branch(s):
            for key, w in _ways(s):
                if not iter_lines(w.get("steps")) and not w.get("steps"):
                    out.append({"field": f"{p}.{key}", "message": f"{_cap(_way_words(s, key))} has no lines yet: when it is "
                                "taken, nothing is said there and the dialogue goes on."})
            for j, w in enumerate(s.get("branches") or []):
                why = never_why(w.get("if"), when, labels)
                if why:
                    out.append({"field": f"{p}.branches[{j}].if", "message": f"{_cap(_way_words(s, f'branches[{j}]'))} "
                                f"is never taken: {why}."})
        elif s.get("if") is not None:
            why = never_why(s["if"], when, labels)
            if why:
                out.append({"field": f"{p}.if", "message": f"This line never plays: {why}."})
            elif s.get("speaker") in (when.get("absent") or []):
                out.append({"field": f"{p}.if", "message": f"This line never plays: {SPEAKER_NAMES.get(s['speaker'])} is "
                            "never with you in this dialogue (“NOT with the player”)."})
    if set_somewhere is not None:
        seen = set()
        for name, e in variable_index([conv]).items():
            if e["used"] and name not in set_somewhere and name not in seen:
                seen.add(name)
                out.append({"field": e["used"][0]["path"], "message": f"No dialogue changes “{name}”, so it has a value only "
                            "if you set it by hand in the game panel."})
    if conv_ids is not None:
        for path, cid in played_refs(conv):
            if cid not in conv_ids:
                out.append({"field": path, "message": f"There is no dialogue {cid} (any more), so it counts as never played."})
    return out


def clean(conv, spec, known=None):
    """Return a normalised copy of a conversation or raise ValidationError. Error keys name the field
    (e.g. 'trigger.regions', 'when.questsDone', 'repeat.times'); messages are plain sentences.
    `known` ({"areas": set of ids, "rotations": set of ids}) also checks that the areas and the rotation
    it points at exist; without it only their form is checked."""
    if isinstance(spec, list):  # older callers passed only the trigger list
        spec = {"triggers": spec, "conditions": [], "gameSettings": []}
    errs = {}
    if not isinstance(conv, dict):
        raise ValidationError({"conversation": "Expected an object."})
    conv = upgrade(conv)
    cid = str(conv.get("id") or "")
    if cid and cid != "x" and not ID_RE.match(cid):
        errs["id"] = "An id starts with c_ and then up to 38 letters, digits or _."
    pack = str(conv.get("pack") or "").strip() or "main"
    if len(pack) > 60:
        errs["pack"] = "A pack name can be up to 60 characters."
    out = {"id": cid, "name": str(conv.get("name") or "").strip() or "Untitled",
           "enabled": bool(conv.get("enabled", True)), "notes": str(conv.get("notes") or ""), "pack": pack}

    # steps: lines, and branch blocks with their ways (CONTRACT.md 6k)
    out["steps"] = _clean_steps(conv.get("steps") or [], spec, errs, "steps", known)

    # trigger (and optional additional starts: CONTRACT.md 6n)
    rot = str(conv.get("rotation") or "")
    out["trigger"] = _clean_trigger(conv.get("trigger") or {"kind": "manual"}, spec, errs, "trigger", known)
    if out["trigger"]["kind"] == "rotation":
        if not rot:
            errs["rotation"] = "Pick the rotation it belongs to (or make a new one)."
        elif not ROT_ID_RE.match(rot):
            errs["rotation"] = "A rotation id starts with r_ and then up to 38 letters, digits or _."
        elif known is not None and known.get("rotations") is not None and rot not in known["rotations"]:
            errs["rotation"] = f"The rotation '{rot}' does not exist (any more). Pick another one."
        out["rotation"] = rot
    raw_extra = conv.get("extraTriggers")
    if raw_extra is not None:
        if not isinstance(raw_extra, list):
            errs["extraTriggers"] = "Additional starts must be a list."
        elif raw_extra:
            if out["trigger"]["kind"] in NO_START_KINDS:
                errs["extraTriggers"] = ("A dialogue that starts only by hand (or through a rotation) cannot have "
                                         "additional starts; pick an automatic start first.")
            if len(raw_extra) > MAX_TRIGGERS - 1:
                errs["extraTriggers"] = f"A dialogue can have up to {MAX_TRIGGERS} starts in all (1 main and {MAX_TRIGGERS - 1} extra)."
            ex_msg = ("An additional start needs something that starts by itself: 'Only when I start it by hand' and "
                      "'When its rotation picks it' cannot be used here.")
            clean_extra = [_clean_trigger(et, spec, errs, f"extraTriggers.{i}", known,
                                          exclude=NO_START_KINDS, exclude_msg=ex_msg)
                           for i, et in enumerate(raw_extra[:MAX_TRIGGERS - 1])]
            if clean_extra:
                out["extraTriggers"] = clean_extra

    # when
    out["when"] = _clean_when(conv.get("when"), spec, errs, "when", known)

    # chance, repeat, priority, flags
    try:
        out["chancePercent"] = _num(conv.get("chancePercent", 100), 0, 100)
    except (TypeError, ValueError):
        errs["chancePercent"] = "Chance: use a whole number from 0 to 100."
    rep = conv.get("repeat")
    if rep is None:
        rep = {}
    if not isinstance(rep, dict):
        errs["repeat"] = "Repeat must be an object."
        rep = {}
    r = {"mode": rep.get("mode", "always"), "times": 1, "cooldownMinutes": 0}
    if r["mode"] not in REPEAT_MODES:
        errs["repeat.mode"] = "How often: use once, limited or always."
    try:
        r["times"] = _num(rep.get("times", 1), 1, 1000)
    except (TypeError, ValueError):
        errs["repeat.times"] = "Number of times: use a whole number from 1 to 1000."
    if r["mode"] == "once":
        r["times"] = 1
    try:
        r["cooldownMinutes"] = _num(rep.get("cooldownMinutes", 0), 0, 100000)
    except (TypeError, ValueError):
        errs["repeat.cooldownMinutes"] = "Time between two plays: use a whole number of minutes (0 or more)."
    out["repeat"] = r
    try:
        out["priority"] = _num(conv.get("priority", 0), -1000, 1000)
    except (TypeError, ValueError):
        errs["priority"] = "Priority: use a whole number from -1000 to 1000 (higher goes first)."
    for f in ("setFlags", "clearFlags"):
        try:
            out[f] = _flags(conv.get(f))
        except ValueError as ex:
            errs[f] = str(ex)
            out[f] = []
    both = [x for x in out["setFlags"] if x in out["clearFlags"]]
    if both:
        errs["clearFlags"] = f"{', '.join(both)} cannot be switched on and off at the same time."
    # what changes when it has played (CONTRACT.md 6k): variables, one change each (flags included)
    acts = _clean_actions(conv.get("do"), errs, "do")
    twice = [a.get("set") or a.get("add") or a.get("clear") for a in acts]
    twice = [n for n in twice if n in out["setFlags"] or n in out["clearFlags"]]
    if twice:
        errs["do"] = f"“{twice[0]}” is changed twice when it has played; keep one change per variable."
    if acts:
        out["do"] = acts
    if errs:
        raise ValidationError(errs)
    return out


BOSS_CONDITIONS = (("bossesBeaten", "missionsDone", "questsDone"), ("bossesNotBeaten", "missionsNotDone", "questsNotDone"))


class BossProblem(ValueError):
    """A picked boss that cannot be turned into quest steps: not in the game catalogue, without a record in the game, a fight
    it does not have, or beaten and not beaten at once. The message is a plain sentence."""


def uses_bosses(when=None, trigger=None, extra_triggers=None):
    return bool((when or {}).get("bossesBeaten") or (when or {}).get("bossesNotBeaten")
                or (trigger or {}).get("kind") == "boss_defeated"
                or any((t or {}).get("kind") == "boss_defeated" for t in (extra_triggers or [])))


def boss_keys(item, bosses):
    """(mission keys, quest keys) whose "done" marks this picked boss ({"boss", "fight"}) as beaten, from the game
    catalogue's bosses ({key: boss}, catalog.Catalog.boss_map). Raises BossProblem."""
    b = (bosses or {}).get(item.get("boss"))
    if not b:
        raise BossProblem(f"it uses the boss {item.get('boss')}, which is not in the game catalogue (build the catalogue "
                          "again in Settings)")
    if not b.get("canPick") or not b.get("fights"):
        raise BossProblem(f"the game keeps no record of beating “{b['label']}”, so that can never be checked")
    f = item.get("fight") or b["fights"][0]["value"]
    opt = next((o for o in b["fights"] if o["value"] == f), None)
    if not opt:
        raise BossProblem(f"“{b['label']}” has no fight called “{f}” (pick it again)")
    return list(opt["missions"]), list(opt["quests"])


def _add_keys(w, field, keys):
    if keys:
        cur = list(w.get(field) or [])
        w[field] = cur + [k for k in keys if k not in cur]


def bosses_for_plugin(when, trigger, bosses, trigger_local=False):
    """A dialogue's (or rotation's, or member's) conditions and start as the plugin reads them: every picked boss becomes
    the quest steps that mark its defeat (CONTRACT.md 1 has no bosses; the web tool translates).
    - "beaten" adds the boss's steps to missionsDone (questsDone for a quest), "not beaten yet" to missionsNotDone;
      they join the lists already there (every one of them must hold);
    - the start "after defeating a boss" becomes "a quest or mission is finished" with the steps of all picked bosses
      (any of them starts it). A boss that counts only once several of its steps are done ("all three" Lunar Reapers)
      also needs all of them done then, so it starts when the last one falls;
      with `trigger_local=True` (multi-start dialogues and multi-start / alsoBackup rotation members, CONTRACT.md 6n),
      those prerequisites are placed on that trigger ("requireMissionsDone" / "requireQuestsDone") instead of dialogue-wide
      `when` so sibling starts and backup picks are not blocked;
    - `trigger` None: only the conditions (a rotation member, whose start is the rotation's).
    Returns (when, trigger); raises BossProblem when a boss cannot be told, or when the result could never hold (the same
    step both done and not done)."""
    w = {k: (list(v) if isinstance(v, list) else v) for k, v in (when or {}).items()
         if k not in ("bossesBeaten", "bossesNotBeaten")}
    names = {}
    for field, mf, qf in BOSS_CONDITIONS:
        for item in (when or {}).get(field) or []:
            ms, qs = boss_keys(item, bosses)
            for k in ms + qs:
                names.setdefault(k, (bosses.get(item["boss"]) or {}).get("label", str(item["boss"])))
            _add_keys(w, mf, ms)
            _add_keys(w, qf, qs)
    t = dict(trigger) if trigger is not None else None
    if t is not None and t.get("kind") == "boss_defeated":
        ms, qs, req_m, req_q = [], [], [], []
        for item in t.get("bosses") or []:
            m, q = boss_keys(item, bosses)
            ms += [k for k in m if k not in ms]
            qs += [k for k in q if k not in qs]
            if len(m) + len(q) > 1:
                if trigger_local:
                    req_m += [k for k in m if k not in req_m]
                    req_q += [k for k in q if k not in req_q]
                else:
                    _add_keys(w, "missionsDone", m)
                    _add_keys(w, "questsDone", q)
                    for k in m + q:
                        names.setdefault(k, (bosses.get(item["boss"]) or {}).get("label", str(item["boss"])))
        t = {"kind": "quest_completed", "quests": qs, "missions": ms}
        if req_m:
            t["requireMissionsDone"] = req_m
        if req_q:
            t["requireQuestsDone"] = req_q
    for done, notdone in (("missionsDone", "missionsNotDone"), ("questsDone", "questsNotDone")):
        both = [k for k in w.get(done) or [] if k in (w.get(notdone) or [])]
        if both:
            who = names.get(both[0])
            raise BossProblem(f"it could never play: “{who}” would have to be beaten and not beaten yet at the same time"
                              if who else "it could never play: a quest step would have to be done and not done at once")
    return w, t


def _or(words, most=3):
    words = [w for w in words if w]
    if len(words) > most:
        words = words[:most - 1] + [f"{len(words) - most + 1} more"]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1] if words else ""


def heard_for_plugin(trigger, spec, voice_name=None, line_text=None):
    """The start "when someone says something" as the plugin reads it (CONTRACT.md 6s): the types of remark become the
    beginnings of the game's line ids, and "label" says it all in words for the in-game menu. Other starts unchanged."""
    if (trigger or {}).get("kind") != "line_heard" or "remarks" not in trigger:
        return trigger
    fd = next(f for t in spec["triggers"] if t["kind"] == "line_heard" for f in t["fields"] if f["name"] == "remarks")
    picked = [o for o in fd["options"] if o["value"] in (trigger.get("remarks") or [])]
    who = [c["name"] or f"character {c['id']}" for c in trigger.get("characters") or []]
    who += [(voice_name(v) if voice_name else None) or v for v in trigger.get("voices") or []]
    lines = [(line_text(k) if line_text else None) or k for k in trigger.get("lines") or []]
    lines = ["'" + (x if len(x) <= 60 else x[:57].rstrip() + "...") + "'" for x in lines]
    what = _or(lines + [o["label"].lower() for o in picked]) or ("anything" if who else "any remark")
    out = {"kind": "line_heard", "label": what + (" (" + _or(who) + ")" if who else "")}
    if picked:
        out["lineKinds"] = [s for o in picked for s in o["stems"]]
    for k in ("lines", "voices", "characters"):
        if trigger.get(k):
            out[k] = trigger[k]
    out["maxDistance"] = trigger.get("maxDistance", 25)
    if trigger.get("stopLine"):
        out["stopLine"] = True
    return out


STORY_TYPES = ("story_fight", "story")      # told by the plugin from the moment, not from the line's id (CONTRACT.md 6s)


def _is_story(stem):
    return not stem.startswith("aidialog")


def heard_types(said, options):
    """How many lines of each type these voices have, {type: number}; `said`: LinesDB.said_kinds. For the two story types
    it is every story line they have: which of those are said in a fight only the running game knows."""
    kinds, _keys = said
    story = sum(n for k, n in kinds.items() if _is_story(k))
    return {o["value"]: story if o.get("story") else sum(kinds.get(s, 0) for s in o["stems"]) for o in options}


def heard_never(trigger, options, said, voice_name=None):
    """Why a start "when someone says something" can never go off, in words, or "": what was said and who said it must both
    fit, and the ones picked say none of it (a boss's story lines are no "Shouts during a fight"). Told only when all of
    them are voices: a character picked from "Just heard" names no voice."""
    voices, types, lines = (trigger or {}).get("voices"), trigger.get("remarks") or [], trigger.get("lines") or []
    if trigger.get("kind") != "line_heard" or not voices or trigger.get("characters") or not (types or lines):
        return ""
    kinds, keys = said
    if not keys:
        return ""
    n = heard_types(said, options)
    if any(n.get(t) for t in types) or any(k in keys or any(k.endswith("_" + x) for x in keys) for k in lines):
        return ""
    one = ((voice_name(voices[0]) if voice_name else None) or voices[0]) if len(voices) == 1 else ""
    labels = {o["value"]: o["label"] for o in options}
    picked = " or ".join([" or ".join(f"“{labels.get(t, t)}”" for t in types)] * bool(types)
                         + [("the exact line picked" if len(lines) == 1 else "any of the exact lines picked")] * bool(lines))
    does = sorted((t for t in n if n[t] and t != "story_fight"), key=lambda t: -n[t])[:3]
    text = f"This start can never go off: {one or 'none of the voices picked'} {'never says' if one else 'ever says'} {picked}."
    if does:
        text += (f" What {one or 'they'} {'does' if one else 'do'} say: "
                 + ", ".join(f"{'story lines' if t == 'story' else '“' + labels[t] + '”'} ({n[t]})" for t in does) + ".")
        if "story" in does and "fight" in types + ["fight"] * ("threat" in types):
            text += " Pick “" + labels.get("story_fight", "Story lines during a fight") + "” instead."
    return text


def heard_warnings(conv, rotations=()):
    """What cannot work with "when someone says something" (saved anyway): someone in the game speaks although no start
    of the dialogue, or of a rotation it is in, waits for someone to speak; or a scene's line is to be replaced."""
    out, trigs = [], [(f"extraTriggers.{i - 1}" if i else "trigger", t) for i, t in enumerate(conv_triggers(conv))]
    mine = [(p, s) for p, s in walk_steps(conv.get("steps")) if not is_branch(s) and s.get("speaker") == HEARD]
    said = lambda t: t.get("kind") == "line_heard" or t.get("kind") == "in_cutscene" and bool(t.get("after"))
    waits = any(said(t) for _, t in trigs) or any(said(r.get("trigger") or {}) for r in rotations)
    if mine and not waits:
        out.append({"field": mine[0][0], "message": "Someone in the game says this line: whoever this dialogue answers. "
                    "So give it the start “When someone says something”, or “During a cutscene” counted from one of its lines. Started any other way, it stops at this line "
                    "unless someone spoke shortly before."})
    for p, t in trigs:
        if t.get("kind") == "line_heard" and t.get("stopLine") and (
                any(not k.startswith("aidialog") for k in t.get("lines") or []) or any(r in STORY_TYPES for r in t.get("remarks") or [])):
            out.append({"field": p + ".stopLine", "message": "Story lines belong to a scene or a talk. Only shouts and "
                        "everyday remarks can be replaced; a story line is heard to its end first."})
    return out


def for_plugin(conv):
    """The shape written to conversations.json for a contract 2 plugin (steps get their text later).
    A rotation member also carries "rotation": its rotation's id (its trigger is {"kind": "rotation"})."""
    out = {k: conv[k] for k in ("id", "name", "enabled", "notes", "pack", "steps", "trigger", "when",
                                "chancePercent", "repeat", "priority", "setFlags", "clearFlags")}
    if conv.get("extraTriggers"):
        out["extraTriggers"] = conv["extraTriggers"]
    if conv.get("do"):          # what changes when it has played (CONTRACT.md 6k)
        out["do"] = conv["do"]
    if conv["trigger"]["kind"] == "rotation" and conv.get("rotation"):
        out["rotation"] = conv["rotation"]
    return out


def clean_settings(values, spec, partial=False):
    """Check the game settings (the `defaults` block). Returns (clean, errors)."""
    out, errs = ({} if partial else default_settings(spec)), {}
    defs = {s["name"]: s for s in spec["gameSettings"]}
    for k, v in (values or {}).items():
        if k not in defs:
            if partial:
                errs[k] = f"There is no setting called '{k}'."
            continue
        val = _field(defs[k], v, errs, k)
        if k not in errs:
            out[k] = val
    return out, errs


# ------------------------------------------------------------------ storage
class ReadOnlyError(Exception):
    """A change to something the user may not change (the CDBanter pack without author mode). Plain words."""


class FileBackend:
    """Everything in one file: {"contract": 2, "defaults": {...}, "areas": [...], "rotations": [...],
    "conversations": [...]} (studio 0.4 and older, and the tests of the checks). The studio itself keeps its
    conversations in packs (packs.LibraryBackend) since 0.5; this is also how it reads the old file once."""

    def __init__(self, path):
        self.path = path

    @property
    def backup_path(self):
        return os.path.join(os.path.dirname(self.path), "conversations.v1.bak.json")

    def read(self):
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {"contract": CONTRACT, "conversations": []}
        if not isinstance(data, dict):
            data = {"conversations": data if isinstance(data, list) else []}
        return data

    def needs_backup(self):
        """True while the stored file is still in the old (contract 1) shape."""
        data = self.read()
        return os.path.exists(self.path) and (data.get("contract") != CONTRACT or
                                              any(is_contract1(c) for c in data.get("conversations", [])))

    def write(self, out):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if self.needs_backup() and not os.path.exists(self.backup_path):
            shutil.copy2(self.path, self.backup_path)
        data = {"contract": CONTRACT, "defaults": out.get("defaults") or {}}
        if out.get("areas"):
            data["areas"] = out["areas"]
        if out.get("rotations"):
            data["rotations"] = out["rotations"]
        data["conversations"] = out.get("conversations") or []
        write_json_atomic(self.path, data)

    def version(self):
        try:
            st = os.stat(self.path)
            return f"{st.st_mtime_ns}-{st.st_size}"
        except OSError:
            return "none"

    # one file has no packs: the pack is just the label on each conversation ("main" when there is none)
    def resolve_pack(self, value, create=True):
        return str(value or "").strip() or "main"

    def default_pack(self):
        return "main"

    def pack_ids(self):
        return None


def _member_of(rot, kind, ref):
    return any(m.get("type") == kind and m.get("id") == ref for m in rot.get("members") or [])


class Store:
    """Conversations, drawn areas and rotations with their checks. Where they are kept is the backend's business:
    FileBackend (one JSON file; `Store(path, spec)`) or packs.LibraryBackend (one pack.json per pack, each item
    carrying the id of its pack in "pack"). Each item also keeps createdMs / updatedMs (studio only, not sent to the
    game). Files without areas or rotations (studio 0.2.0 and older) are read as having none; rotations without
    members (studio 0.4 and older) get theirs from the conversations that named them (absorb_legacy_members)."""

    def __init__(self, where, spec):
        self.backend = FileBackend(where) if isinstance(where, str) else where
        self.path = getattr(self.backend, "path", None)
        self.spec = spec if isinstance(spec, dict) else {"triggers": spec, "conditions": [], "gameSettings": []}
        self.triggers = self.spec["triggers"]
        self.lock = threading.RLock()
        if hasattr(self.backend, "normalise"):
            self.backend.normalise = self.normalise
        if hasattr(self.backend, "kept"):
            self.backend.kept = self._kept
        # web tool 0.4.0: the stored data as the studio works with it, and who uses what, kept under the key of the state
        # of the files they come from (packs.LibraryBackend.snapshot); handed out as copies
        self._norm = None
        self._usage = None

    @property
    def backup_path(self):
        return getattr(self.backend, "backup_path", None)

    # ---------------------------------------------------------------- reading and writing
    def _read(self):
        return self.backend.read()

    def normalise(self, data):
        """The stored data as the studio works with it: old conversation shapes converted, rotation members
        filled in. Never changes the files."""
        convs = [upgrade(c) for c in data.get("conversations", []) if isinstance(c, dict)]
        areas = self._areas(data)
        rots = [dict(r) for r in self._rotations(data)]
        absorb_legacy_members(convs, rots)
        for r in rots:
            r["members"] = [m for m in r["members"] if isinstance(m, dict)]
        return {"contract": CONTRACT, "defaults": data.get("defaults") or {}, "areas": areas, "rotations": rots,
                "conversations": convs}

    def _load(self):
        return self.everything()[0]

    def _kept(self):
        """(key, normalise(the stored data)), kept while the stored files stay as they are (a backend that can tell:
        packs.LibraryBackend); else (None, read now). What is kept is shared: never change it, copy it."""
        snap = getattr(self.backend, "snapshot", None)
        if snap is None:
            return None, self.normalise(self._read())
        key, raw = snap()
        hit = self._norm
        if hit is not None and hit[0] == key:
            return hit
        hit = (key, self.normalise(jcopy(raw)))
        self._norm = hit
        return hit

    def needs_backup(self):
        nb = getattr(self.backend, "needs_backup", None)
        return bool(nb()) if nb else False

    def _save(self, convs, defaults=None, areas=None, rotations=None):
        if defaults is None or areas is None or rotations is None:
            data = self.normalise(self._read())
            defaults = self._defaults(data) if defaults is None else defaults
            areas = data["areas"] if areas is None else areas
            rotations = data["rotations"] if rotations is None else rotations
        self.backend.write({"contract": CONTRACT, "defaults": defaults, "areas": areas, "rotations": rotations,
                            "conversations": convs})

    @staticmethod
    def _areas(data):
        v = data.get("areas")
        return [a for a in v if isinstance(a, dict)] if isinstance(v, list) else []

    @staticmethod
    def _rotations(data):
        v = data.get("rotations")
        return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []

    @staticmethod
    def known_from(areas, rotations, convs=None, packs=None, line_keys=None):
        """What clean() needs to check references: the ids that exist (and area names for messages)."""
        out = {"areas": {a.get("id") for a in areas}, "rotations": {r.get("id") for r in rotations},
               "areaNames": {a.get("id"): a.get("name") for a in areas}}
        if convs is not None:
            out["conversations"] = {c.get("id") for c in convs}
        if packs is not None:
            out["packs"] = set(packs)
        if line_keys is not None:
            out["lineKeys"] = set(line_keys)
        return out

    def known(self, members=False):
        convs, areas, rots = self.everything()
        if not members:
            return self.known_from(areas, rots)
        return self.known_from(areas, rots, convs, self.backend.pack_ids())

    def _defaults(self, data=None):
        data = self._kept()[1] if data is None else data
        d, _ = clean_settings({k: v for k, v in (data.get("defaults") or {}).items()}, self.spec)
        return d

    def version(self):
        return self.backend.version()

    def all(self):
        with self.lock:
            return self._load()

    def everything(self):
        """(conversations, areas, rotations) read in one go: the caller's own copies."""
        with self.lock:
            key, n = self._kept()
            if key is None:
                return n["conversations"], n["areas"], n["rotations"]
            return jcopy(n["conversations"]), jcopy(n["areas"]), jcopy(n["rotations"])

    def _pack_of(self, value, create=True):
        return self.backend.resolve_pack(value, create=create)

    # ---------------------------------------------------------------- drawn areas
    def areas(self):
        with self.lock:
            return self.everything()[1]

    def _new_rid(self, prefix, taken):
        while True:
            rid = prefix + secrets.token_hex(3)
            if rid not in taken:
                return rid

    def usage(self):
        """Who uses what:
        "areas": {area id: [{"type", "id", "name"}]},
        "rotations": {rotation id: [conversation ids that are members of it themselves, in member order]},
        "members": {rotation id: [every member with "name" added (a line's name is its line id)]},
        "playsThrough": {conversation id: [rotation ids it plays through, itself or as part of a pack]},
        "packIn": {pack id: [rotation ids]}, "lineIn": {member key of a line: [rotation ids]},
        "lineSteps": {member key of a line: [ids of the conversations that say it]} (the "used in" index of lines:
        a line plays only inside a conversation or a rotation; see line_key_of_step).
        Worked out once per state of the stored files (web tool 0.4.0: it was worked out again for every answer)."""
        with self.lock:
            key, n = self._kept()
            hit = self._usage
            if key is None or hit is None or hit[0] != key:
                hit = (key, self._usage_of(n["conversations"], n["areas"], n["rotations"]))
                if key is not None:
                    self._usage = hit
            return jcopy(hit[1])

    @staticmethod
    def _usage_of(convs, areas, rots):
        """usage() of these lists (only read)."""
        out = {"areas": {a.get("id"): [] for a in areas}, "rotations": {r.get("id"): [] for r in rots},
               "members": {}, "playsThrough": {}, "packIn": {}, "lineIn": {}, "lineSteps": {}}
        names = {c.get("id"): c.get("name") for c in convs}
        by_pack = {}
        for c in convs:
            by_pack.setdefault(c.get("pack"), []).append(c.get("id"))
            for s in iter_lines(c.get("steps")):
                k = line_key_of_step(s)
                if k:
                    ids = out["lineSteps"].setdefault(k, [])
                    if c.get("id") not in ids:
                        ids.append(c.get("id"))
        for kind, items in (("rotation", rots), ("conversation", convs)):
            for it in items:
                for aid in area_refs(it):
                    out["areas"].setdefault(aid, []).append({"type": kind, "id": it.get("id"), "name": it.get("name")})
        for r in rots:
            rid = r.get("id")
            shown = []
            for m in r.get("members") or []:
                t = m.get("type")
                if t == "conversation":
                    out["rotations"][rid].append(m.get("id"))
                    out["playsThrough"].setdefault(m.get("id"), [])
                    if rid not in out["playsThrough"][m.get("id")]:
                        out["playsThrough"][m.get("id")].append(rid)
                    shown.append(dict(m, name=names.get(m.get("id")) or m.get("id")))
                elif t == "pack":
                    out["packIn"].setdefault(m.get("id"), []).append(rid)
                    for cid in by_pack.get(m.get("id"), []):
                        out["playsThrough"].setdefault(cid, [])
                        if rid not in out["playsThrough"][cid]:
                            out["playsThrough"][cid].append(rid)
                    shown.append(dict(m, name=m.get("id")))
                elif t == "line":
                    try:
                        out["lineIn"].setdefault(member_key(m), []).append(rid)
                    except KeyError:
                        pass
                    shown.append(dict(m, name=m.get("lineKey")))
            out["members"][rid] = shown
        return out

    def recording_users(self, line_key):
        """Who plays the owner's line `line_key`: conversations with a step that says it and rotations that have it as
        a member. [{"type", "id", "name"}]"""
        convs, _areas, rots = self.everything()
        out = [{"type": "conversation", "id": c.get("id"), "name": c.get("name")} for c in convs
               if any(s.get("soundFormat") and s.get("lineKey") == line_key for s in iter_lines(c.get("steps")))]
        out += [{"type": "rotation", "id": r.get("id"), "name": r.get("name")} for r in rots
                if any(m.get("type") == "line" and m.get("custom") and m.get("lineKey") == line_key
                       for m in r.get("members") or [])]
        return out

    def respeak_recording(self, line_key, speaker, voice):
        """The recording `line_key` is now said by `speaker`: its steps follow. Returns how many conversations changed."""
        with self.lock:
            convs, areas, rots = self.everything()
            n = 0
            for c in convs:
                hit = False
                for s in iter_lines(c.get("steps")):
                    if s.get("soundFormat") and s.get("lineKey") == line_key and (s.get("speaker"), s.get("voice")) != (speaker, voice):
                        s["speaker"], s["voice"], hit = speaker, voice, True
                n += hit
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def relength_recording(self, line_key, duration_ms):
        """The recording `line_key` has a new sound of `duration_ms`: its steps follow (the editor shows the length).
        Returns how many conversations changed."""
        with self.lock:
            convs, areas, rots = self.everything()
            n = 0
            for c in convs:
                hit = False
                for s in iter_lines(c.get("steps")):
                    if s.get("soundFormat") and s.get("lineKey") == line_key and s.get("durationMs") != duration_ms:
                        s["durationMs"], hit = int(duration_ms), True
                n += hit
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def drop_recording(self, line_key):
        """Take the steps that play recording `line_key` out of every conversation, and the line out of every rotation.
        Returns how many conversations and rotations changed."""
        with self.lock:
            convs, areas, rots = self.everything()
            n = 0
            for c in convs:
                keep = map_lines(c.get("steps"), lambda s: None if s.get("soundFormat") and s.get("lineKey") == line_key else s)
                if count_lines(keep) != count_lines(c.get("steps")):
                    c["steps"] = keep
                    n += 1
            for r in rots:
                keep = [m for m in r["members"] if not (m.get("type") == "line" and m.get("custom") and m.get("lineKey") == line_key)]
                if len(keep) != len(r["members"]):
                    r["members"] = keep
                    n += 1
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def create_area(self, area):
        with self.lock:
            convs, areas, rots = self.everything()
            want = str((area or {}).get("id") or "")
            a = clean_area(dict(area or {}, id="x"))
            taken = {x.get("id") for x in areas}
            a["id"] = want if AREA_ID_RE.match(want) and want not in taken else self._new_rid("a_", taken)
            a["createdMs"] = a["updatedMs"] = int(time.time() * 1000)
            a["pack"] = self._pack_of((area or {}).get("pack"))
            areas.append(a)
            self._save(convs, areas=areas, rotations=rots)
            return a

    def update_area(self, aid, area):
        with self.lock:
            convs, areas, rots = self.everything()
            for i, old in enumerate(areas):
                if old.get("id") == aid:
                    a = clean_area(dict(area or {}, id=aid))
                    a["createdMs"] = old.get("createdMs", 0)
                    a["updatedMs"] = int(time.time() * 1000)
                    a["pack"] = self._pack_of((area or {}).get("pack")) if (area or {}).get("pack") else old.get("pack")
                    if a["pack"] is None:
                        a.pop("pack")
                    areas[i] = a
                    self._save(convs, areas=areas, rotations=rots)
                    return a
            return None

    def delete_area(self, aid, force=False):
        """Without force, an area that conversations or rotations use is kept and {"deleted": False, "usedBy": [...]}
        says who uses it. With force it is taken out of them first; a conversation (or rotation) whose start was
        "entering / leaving" only this area is reported in "lostStart" (conversations then start only by hand,
        rotations are switched off)."""
        with self.lock:
            convs, areas, rots = self.everything()
            if not any(a.get("id") == aid for a in areas):
                return None
            used = self.usage()["areas"].get(aid, [])
            if used and not force:
                return {"deleted": False, "usedBy": used, "lostStart": []}
            lost = []
            for c in convs:
                if _drop_area(c, aid):
                    c["trigger"] = {"kind": "manual"}
                    lost.append({"type": "conversation", "id": c["id"], "name": c.get("name")})
            for r in rots:
                if _drop_area(r, aid):
                    r["trigger"] = dict(DEFAULT_ROTATION_TRIGGER)
                    r["enabled"] = False
                    lost.append({"type": "rotation", "id": r["id"], "name": r.get("name")})
            self._save(convs, areas=[a for a in areas if a.get("id") != aid], rotations=rots)
            return {"deleted": True, "usedBy": used, "lostStart": lost}

    # ---------------------------------------------------------------- rotations
    def rotations(self):
        with self.lock:
            return self.everything()[2]

    def _members_known(self, convs, extra_line_keys=None):
        return {"conversations": {c.get("id") for c in convs}, "packs": self.backend.pack_ids(),
                "lineKeys": extra_line_keys}

    def create_rotation(self, rot, members=()):
        """`members`: conversation ids or member dicts (see clean_member); also taken from rot["members"]."""
        with self.lock:
            convs, areas, rots = self.everything()
            want = str((rot or {}).get("id") or "")
            body = dict(rot or {}, id="x")
            body["members"] = list(body.get("members") or []) + list(members or [])
            known = dict(self.known_from(areas, rots), **{k: v for k, v in self._members_known(convs).items() if v is not None})
            r = clean_rotation(body, self.spec, known)
            taken = {x.get("id") for x in rots}
            r["id"] = want if ROT_ID_RE.match(want) and want not in taken else self._new_rid("r_", taken)
            r["createdMs"] = r["updatedMs"] = int(time.time() * 1000)
            r["pack"] = self._pack_of((rot or {}).get("pack"))
            rots.append(r)
            self._save(convs, areas=areas, rotations=rots)
            return r

    def update_rotation(self, rid, rot, members=None):
        """Change a rotation's rule (start, conditions, chance, wait, order, name, on/off). Its members stay as they
        are unless `members` is given (the page changes them with set_members, so an older copy of the rotation in
        the page cannot undo a change of members)."""
        with self.lock:
            convs, areas, rots = self.everything()
            for i, old in enumerate(rots):
                if old.get("id") == rid:
                    body = dict(rot or {}, id=rid, members=old.get("members") if members is None else members)
                    known = dict(self.known_from(areas, rots),
                                 **({k: v for k, v in self._members_known(convs).items() if v is not None} if members is not None else {}))
                    r = clean_rotation(body, self.spec, known)
                    r["createdMs"] = old.get("createdMs", 0)
                    r["updatedMs"] = int(time.time() * 1000)
                    r["pack"] = self._pack_of((rot or {}).get("pack")) if (rot or {}).get("pack") else old.get("pack")
                    if r["pack"] is None:
                        r.pop("pack")
                    rots[i] = r
                    self._save(convs, areas=areas, rotations=rots)
                    return r
            return None

    def set_members(self, rid, members=None, add=None, remove=None):
        """Set a rotation's members (in order), or add some at the end, or take some out (member dicts, or conversation
        ids). Returns the rotation, or None when there is no such rotation."""
        with self.lock:
            convs, areas, rots = self.everything()
            r = next((x for x in rots if x.get("id") == rid), None)
            if r is None:
                return None
            errs = {}
            cur = list(r.get("members") or [])
            mk = dict(self._members_known(convs), **self.known_from(areas, rots))
            if members is not None:
                cur = clean_members(members, errs, mk, spec=self.spec)
            if add:
                cur += clean_members(add, errs, mk, "add", spec=self.spec)
            if remove:
                gone = {member_key(m) for m in clean_members(remove, errs, None, "remove")}
                cur = [m for m in cur if member_key(m) not in gone]
            if errs:
                raise ValidationError(errs)
            seen, out = set(), []
            for m in cur:
                if member_key(m) not in seen:
                    seen.add(member_key(m))
                    out.append(m)
            if out != r.get("members"):
                r["members"] = out
                r["updatedMs"] = int(time.time() * 1000)
                self._save(convs, areas=areas, rotations=rots)
            return r

    def delete_rotation(self, rid, force=False):
        """Like delete_area: without force a rotation with members is kept and its members are listed; with force it
        goes, and its members follow their own start again (listed in "usedBy")."""
        with self.lock:
            convs, areas, rots = self.everything()
            r = next((x for x in rots if x.get("id") == rid), None)
            if r is None:
                return None
            used = self.usage()["members"].get(rid, [])
            used = [{"type": m.get("type"), "id": m.get("id") or m.get("lineKey"), "name": m.get("name")} for m in used]
            if used and not force:
                return {"deleted": False, "usedBy": used, "lostStart": []}
            self._save(convs, areas=areas, rotations=[x for x in rots if x.get("id") != rid])
            return {"deleted": True, "usedBy": used, "lostStart": []}

    def set_rotation(self, ids, rid):
        """Put conversations into a rotation (as members at the end), or take them out of every rotation (rid empty:
        their own start applies again). Returns the number changed."""
        with self.lock:
            convs, areas, rots = self.everything()
            ids = [i for i in (ids or []) if any(c["id"] == i for c in convs)]
            n = 0
            if rid:
                r = next((x for x in rots if x.get("id") == rid), None)
                if r is None:
                    raise ValidationError({"rotation": f"The rotation '{rid}' does not exist (any more)."})
                order = [c["id"] for c in convs if c["id"] in set(ids)]
                for cid in order:
                    if not _member_of(r, "conversation", cid):
                        r["members"].append({"type": "conversation", "id": cid})
                        n += 1
            else:
                for r in rots:
                    keep = [m for m in r["members"] if not (m.get("type") == "conversation" and m.get("id") in set(ids))]
                    if len(keep) != len(r["members"]):
                        n += len(r["members"]) - len(keep)
                        r["members"] = keep
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def order_rotation(self, rid, ids):
        """Reorder the conversations that are members of a rotation ("in listed order" plays them in member order).
        Other members (lines, packs) keep their places. Returns the conversation ids in their new order."""
        with self.lock:
            convs, areas, rots = self.everything()
            r = next((x for x in rots if x.get("id") == rid), None)
            if r is None:
                return []
            slots = [i for i, m in enumerate(r["members"]) if m.get("type") == "conversation"]
            have = [r["members"][i]["id"] for i in slots]
            ids = [i for i in (ids or []) if i in have]
            ids += [i for i in have if i not in ids]
            for slot, cid in zip(slots, ids):
                r["members"][slot] = {"type": "conversation", "id": cid}
            self._save(convs, areas=areas, rotations=rots)
            return ids

    def rotation_from(self, ids, name=None):
        """Make a new rotation out of conversations that each play "now and then": it takes the shortest of their
        waiting times (so the rotation plays about as often as the most frequent of them did alone, but only one of
        them each time) and puts them all in."""
        with self.lock:
            convs = self._load()
            picked = [c for c in convs if c["id"] in set(ids or [])]
            if len(picked) < 2:
                raise ValidationError({"ids": "Pick at least two dialogues to put into one rotation."})
            ivs = [t for c in picked for t in conv_triggers(c) if t.get("kind") == "interval"]
            trig = dict(DEFAULT_ROTATION_TRIGGER)
            try:
                if ivs:
                    lo = min(float(t.get("minMinutes", 10)) for t in ivs)
                    hi = max(lo, min(float(t.get("maxMinutes", 20)) for t in ivs))
                    trig = {"kind": "interval", "minMinutes": int(lo) if lo.is_integer() else lo,
                            "maxMinutes": int(hi) if hi.is_integer() else hi}
            except (TypeError, ValueError):
                pass
            packs = {c.get("pack") for c in picked}
            return self.create_rotation({"name": name or "Lines now and then", "trigger": trig, "order": "shuffle",
                                         "pack": packs.pop() if len(packs) == 1 else None},
                                        members=[c["id"] for c in picked])

    def defaults(self):
        with self.lock:
            return self._defaults()

    def set_defaults(self, values):
        with self.lock:
            new, errs = clean_settings(values, self.spec, partial=True)
            if errs:
                raise ValidationError(errs)
            d = self._defaults()
            d.update(new)
            convs, areas, rots = self.everything()
            self._save(convs, d, areas, rots)
            return d

    def get(self, cid):
        with self.lock:
            key, n = self._kept()
            c = next((c for c in n["conversations"] if c["id"] == cid), None)
            return jcopy(c) if key is not None and c is not None else c

    def _new_id(self, convs):
        ids = {c["id"] for c in convs}
        while True:
            cid = "c_" + secrets.token_hex(2)
            if cid not in ids:
                return cid

    @staticmethod
    def _legacy_rotation(conv, rots, errs):
        """A conversation sent in the older shape "starts when its rotation picks it" (pages, pack files and scripts
        made before rotations listed their members): -> the rotation id it asks to join (checked), and the conversation
        without that start."""
        if (conv.get("trigger") or {}).get("kind") != "rotation":
            return conv, None
        rid = str(conv.get("rotation") or "")
        if not rid:
            errs["rotation"] = "Pick the rotation it belongs to (or make a new one)."
        elif not ROT_ID_RE.match(rid):
            errs["rotation"] = "A rotation id starts with r_ and then up to 38 letters, digits or _."
        elif not any(r.get("id") == rid for r in rots):
            errs["rotation"] = f"The rotation '{rid}' does not exist (any more). Pick another one."
        conv = {k: v for k, v in conv.items() if k != "rotation"}
        conv["trigger"] = {"kind": "manual"}
        return conv, rid

    def create(self, conv):
        with self.lock:
            convs, areas, rots = self.everything()
            want = str((conv or {}).get("id") or "")
            errs = {}
            body, join = self._legacy_rotation(upgrade(dict(conv or {})), rots, errs)
            try:
                c = clean(dict(body, id="x"), self.spec, self.known_from(areas, rots))
            except ValidationError as ex:
                errs.update(ex.errors)
            if errs:
                raise ValidationError(errs)
            c["id"] = want if ID_RE.match(want) and want not in {x["id"] for x in convs} else self._new_id(convs)
            c["createdMs"] = c["updatedMs"] = int(time.time() * 1000)
            c["pack"] = self._pack_of(c.get("pack"))
            convs.append(c)
            if join:
                r = next(x for x in rots if x.get("id") == join)
                r["members"].append({"type": "conversation", "id": c["id"]})
            self._save(convs, areas=areas, rotations=rots)
            return c

    def update(self, cid, conv):
        with self.lock:
            convs, areas, rots = self.everything()
            for i, old in enumerate(convs):
                if old["id"] == cid:
                    errs = {}
                    body, join = self._legacy_rotation(upgrade(dict(conv or {})), rots, errs)
                    if join:      # its own start stays what it was; it joins the rotation
                        body["trigger"] = old.get("trigger") or {"kind": "manual"}
                        if old.get("extraTriggers") and "extraTriggers" not in body:
                            body["extraTriggers"] = old["extraTriggers"]
                    try:
                        c = clean(dict(body, id=cid), self.spec, self.known_from(areas, rots))
                    except ValidationError as ex:
                        errs.update(ex.errors)
                    if errs:
                        raise ValidationError(errs)
                    c["createdMs"] = old.get("createdMs", 0)
                    c["updatedMs"] = int(time.time() * 1000)
                    c["pack"] = self._pack_of(c.get("pack")) if (conv or {}).get("pack") else old.get("pack", c["pack"])
                    convs[i] = c
                    if join:
                        r = next(x for x in rots if x.get("id") == join)
                        if not _member_of(r, "conversation", cid):
                            r["members"].append({"type": "conversation", "id": cid})
                    self._save(convs, areas=areas, rotations=rots)
                    return c
            return None

    @staticmethod
    def _drop_members(rots, kind, ids):
        n = 0
        for r in rots:
            keep = [m for m in r["members"] if not (m.get("type") == kind and m.get("id") in ids)]
            n += len(r["members"]) - len(keep)
            r["members"] = keep
        return n

    def delete(self, cid):
        with self.lock:
            convs, areas, rots = self.everything()
            keep = [c for c in convs if c["id"] != cid]
            if len(keep) == len(convs):
                return False
            self._drop_members(rots, "conversation", {cid})
            self._save(keep, areas=areas, rotations=rots)
            return True

    @staticmethod
    def _copy_name(name, taken):
        """"On the road" -> "On the road (copy)", "On the road (copy 2)", ...: the first one that is free."""
        base = re.sub(r" \(copy(?: \d+)?\)$", "", name or "")[:185]
        n = 1
        while True:
            out = f"{base} (copy)" if n == 1 else f"{base} (copy {n})"
            if out not in taken:
                return out
            n += 1

    def _copy_of(self, src, convs, rots, now):
        """A copy of a dialogue with everything it has (lines, start, conditions, how often). It also goes into the
        rotations the original has a row of its own in, right after that row and with the same settings there: without
        that, a copy of a dialogue that plays through its rotation would never play. (In through its whole pack: the copy
        is in the same pack, so it is in there as well.)"""
        c = jcopy(src)
        c["id"] = self._new_id(convs)
        c["name"] = self._copy_name(src.get("name"), {x.get("name") for x in convs})
        c["createdMs"] = c["updatedMs"] = now
        lib = getattr(self.backend, "lib", None)
        for r in rots:
            if lib is not None and r.get("pack") and not lib.writable(r["pack"]):
                continue
            ms = r.get("members") or []
            at = next((i for i, m in enumerate(ms) if m.get("type") == "conversation" and m.get("id") == src["id"]), None)
            if at is not None and len(ms) < MAX_MEMBERS:
                ms.insert(at + 1, dict(jcopy(ms[at]), id=c["id"]))
                r["updatedMs"] = now
        return c

    def duplicate(self, cid):
        with self.lock:
            convs, areas, rots = self.everything()
            src = next((c for c in convs if c["id"] == cid), None)
            if not src:
                return None
            c = self._copy_of(src, convs, rots, int(time.time() * 1000))
            convs.insert(convs.index(src) + 1, c)
            self._save(convs, areas=areas, rotations=rots)
            return c

    def copy_to(self, cid, pack=None, name=None):
        """A copy of a conversation in another pack (by default the default pack of your own): how something of the
        CDBanter pack becomes yours to change. The copy is in no rotation."""
        with self.lock:
            convs, areas, rots = self.everything()
            src = next((c for c in convs if c["id"] == cid), None)
            if not src:
                return None
            c = json.loads(json.dumps(src))
            c["id"] = self._new_id(convs)
            c["name"] = (name or (src["name"] + " (my copy)"))[:200]
            c["createdMs"] = c["updatedMs"] = int(time.time() * 1000)
            c["pack"] = self._pack_of(pack) if pack else self.backend.default_pack()
            convs.append(c)
            self._save(convs, areas=areas, rotations=rots)
            return c

    def copy_rotation_to(self, rid, pack=None):
        """A copy of a rotation (same rule and members) in a pack of your own."""
        with self.lock:
            convs, areas, rots = self.everything()
            src = next((r for r in rots if r.get("id") == rid), None)
            if not src:
                return None
            r = json.loads(json.dumps(src))
            r["id"] = self._new_rid("r_", {x.get("id") for x in rots})
            r["name"] = (src.get("name", "") + " (my copy)")[:80]
            r["createdMs"] = r["updatedMs"] = int(time.time() * 1000)
            r["pack"] = self._pack_of(pack) if pack else self.backend.default_pack()
            rots.append(r)
            self._save(convs, areas=areas, rotations=rots)
            return r

    def bulk(self, ids, action, value=None):
        """Change many at once: action 'enable' / 'disable' / 'pack' (value = pack id or name) / 'delete' /
        'duplicate' / 'rotation' (value = rotation id, or empty to take them out of every rotation). One file write.
        Returns the number changed."""
        with self.lock:
            convs, areas, rots = self.everything()
            ids = set(ids or [])
            n = 0
            now = int(time.time() * 1000)
            if action == "delete":
                keep = [c for c in convs if c["id"] not in ids]
                n = len(convs) - len(keep)
                convs = keep
                self._drop_members(rots, "conversation", ids)
            elif action == "duplicate":
                out = []
                for c in convs:
                    out.append(c)
                    if c["id"] in ids:
                        out.append(self._copy_of(c, convs + out, rots, now))
                        n += 1
                convs = out
            elif action == "rotation":
                return self.set_rotation(list(ids), str(value or ""))
            elif action in ("enable", "disable", "pack"):
                if action == "pack":
                    value = str(value or "").strip()
                    if not value or len(value) > 60:
                        raise ValidationError({"pack": "A pack name needs 1 to 60 characters."})
                    value = self._pack_of(value)
                for c in convs:
                    if c["id"] in ids:
                        if action == "pack":
                            c["pack"] = value
                        else:
                            c["enabled"] = action == "enable"
                        c["updatedMs"] = now
                        n += 1
            else:
                raise ValidationError({"action": f"Unknown change '{action}'."})
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def drop_pack_members(self, pack_id):
        """Take a pack out of every rotation that has it as a member (before the pack is deleted). Returns how many."""
        with self.lock:
            convs, areas, rots = self.everything()
            n = self._drop_members(rots, "pack", {pack_id})
            if n:
                self._save(convs, areas=areas, rotations=rots)
            return n

    def import_many(self, items, dry_run=False, areas=None, rotations=None):
        """Merge conversations, drawn areas and rotations by id (new ids are added, known ids replaced). All are
        checked first, references included (a conversation may use an area or rotation from the same pack);
        nothing is written when one of them has a mistake. A rotation that lists its members gets exactly those; one
        that does not keeps the members it has. A conversation in the older shape "when its rotation picks it" joins
        that rotation. Returns a report."""
        with self.lock:
            convs, have_areas, have_rots = self.everything()
            by_id = {c["id"]: i for i, c in enumerate(convs)}
            errors, cleaned = {}, []
            seen = set()
            now = int(time.time() * 1000)
            rep_extra = {"areasAdded": [], "areasChanged": [], "rotationsAdded": [], "rotationsChanged": []}
            new_areas, new_rots = list(have_areas), [dict(r) for r in have_rots]
            for what, raw_list, have, id_re, prefix in (
                    ("area", areas, new_areas, AREA_ID_RE, "a_"),
                    ("rotation", rotations, new_rots, ROT_ID_RE, "r_")):
                ids_here = set()
                for n, raw in enumerate(raw_list or []):
                    label = f"{what} " + str((raw or {}).get("name") or (raw or {}).get("id") or f"#{n + 1}")
                    rid = str((raw or {}).get("id") or "") if isinstance(raw, dict) else ""
                    if not id_re.match(rid):
                        errors[label] = {"id": f"Every {what} in a pack needs an id ({prefix} and up to 38 letters, "
                                               "digits or _)."}
                        continue
                    if rid in ids_here:
                        errors[label] = {"id": f"The id {rid} is used twice in this pack."}
                        continue
                    ids_here.add(rid)
                    if what == "area":
                        try:
                            x = clean_area(raw)
                        except ValidationError as ex:
                            errors[label] = ex.errors
                            continue
                        if raw.get("pack"):
                            x["pack"] = raw["pack"]
                    else:
                        x = dict(raw)  # checked below, once every area is known
                    i = next((k for k, h in enumerate(have) if h.get("id") == rid), None)
                    if i is None:
                        if what == "rotation":
                            x.setdefault("members", [])
                        have.append(dict(x, createdMs=now, updatedMs=now))
                        rep_extra[what + "sAdded"].append(rid)
                    else:
                        if what == "rotation" and not isinstance(x.get("members"), list):
                            x["members"] = list(have[i].get("members") or [])
                        if what == "area":
                            same = area_for_plugin(x) == area_for_plugin(clean_area(have[i]))
                        else:
                            same = None
                        if not same:
                            if "pack" not in x and have[i].get("pack"):
                                x["pack"] = have[i]["pack"]
                            have[i] = dict(x, createdMs=have[i].get("createdMs", now), updatedMs=now)
                            rep_extra[what + "sChanged"].append(rid)
            # conversations in the older shape join their rotation
            joins = []
            items2 = []
            for n, raw in enumerate(items or []):
                if isinstance(raw, dict):
                    e = {}
                    body, join = self._legacy_rotation(upgrade(dict(raw)), new_rots, e)
                    if e:
                        errors[str(raw.get("name") or raw.get("id") or f"#{n + 1}")] = e
                        continue
                    if join:
                        joins.append((join, str(raw.get("id") or "")))
                    items2.append(body)
                else:
                    items2.append(raw)
            known = self.known_from(new_areas, new_rots)
            all_conv_ids = {c["id"] for c in convs} | {str((x or {}).get("id") or "") for x in items2 if isinstance(x, dict)}
            mk = {"conversations": all_conv_ids}
            packs = self.backend.pack_ids()
            if packs is not None:
                mk["packs"] = set(packs) | {self._pack_of(x.get("pack"), create=False) for x in items2 if isinstance(x, dict)}
            for i, r in enumerate(new_rots):
                if r.get("id") in set(rep_extra["rotationsAdded"] + rep_extra["rotationsChanged"]):
                    try:
                        c = clean_rotation(r, self.spec, dict(known, **mk))
                        if r.get("pack"):
                            c["pack"] = r["pack"]
                        new_rots[i] = dict(c, createdMs=r.get("createdMs", now), updatedMs=r.get("updatedMs", now))
                    except ValidationError as ex:
                        errors["rotation " + str(r.get("name") or r.get("id"))] = ex.errors
            for rid, cid in joins:
                r = next(x for x in new_rots if x.get("id") == rid)
                if not _member_of(r, "conversation", cid):
                    r["members"] = list(r.get("members") or []) + [{"type": "conversation", "id": cid}]
                    if rid not in rep_extra["rotationsAdded"] and rid not in rep_extra["rotationsChanged"]:
                        rep_extra["rotationsChanged"].append(rid)
            for rid in list(rep_extra["rotationsChanged"]):
                old = next((x for x in have_rots if x.get("id") == rid), None)
                new = next((x for x in new_rots if x.get("id") == rid), None)
                try:
                    if old and new and rotation_for_plugin(clean_rotation(old, self.spec)) == rotation_for_plugin(new) \
                            and old.get("members") == new.get("members"):
                        rep_extra["rotationsChanged"].remove(rid)
                except ValidationError:
                    pass
            for n, raw in enumerate(items2):
                label = (raw or {}).get("name") or (raw or {}).get("id") or f"#{n + 1}"
                try:
                    if not isinstance(raw, dict) or not ID_RE.match(str(raw.get("id") or "")):
                        raise ValidationError({"id": "Every dialogue in a pack needs an id (c_ and up to 38 "
                                                     "letters, digits or _)."})
                    c = clean(raw, self.spec, known)
                    if c["id"] in seen:
                        raise ValidationError({"id": f"The id {c['id']} is used twice in this pack."})
                    seen.add(c["id"])
                    cleaned.append(c)
                except ValidationError as ex:
                    errors[f"{label}"] = ex.errors
            if errors:
                raise ValidationError(errors)
            added, changed, same = [], [], []
            for c in cleaned:
                c["pack"] = self._pack_of(c.get("pack"), create=not dry_run)
                if c["id"] in by_id:
                    old = convs[by_id[c["id"]]]
                    if for_plugin(clean(old, self.spec)) == for_plugin(c):
                        same.append(c["id"])
                        continue
                    c["createdMs"] = old.get("createdMs", now)
                    c["updatedMs"] = now
                    convs[by_id[c["id"]]] = c
                    changed.append(c["id"])
                else:
                    c["createdMs"] = c["updatedMs"] = now
                    by_id[c["id"]] = len(convs)
                    convs.append(c)
                    added.append(c["id"])
            if not dry_run:
                for x in new_areas + new_rots:
                    if x.get("id") in set(rep_extra["areasAdded"] + rep_extra["rotationsAdded"]) and "pack" in x:
                        x["pack"] = self._pack_of(x["pack"])
            extra = any(rep_extra.values())
            if (added or changed or extra) and not dry_run:
                self._save(convs, areas=new_areas, rotations=new_rots)
            return dict({"added": added, "changed": changed, "unchanged": same, "dryRun": bool(dry_run)}, **rep_extra)
