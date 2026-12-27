"""The game catalogue: quests, missions (with their steps), knowledge entries, places (regions), Visione memories and
bosses with their English names, so rules can show "Dawn" instead of 1000597, and what each one is about (a quest's
description and missions, a mission's "what to do" text, a knowledge entry's text, what is said in a memory).

Built by build_catalog.py from seven files made by the reverse-engineering scripts (in the released Studio: its own
"gamedata" folder, under the same file names):
  ..\\re\\inv\\story\\story.json   quests, missions, knowledge, chapters, story order
  ..\\re\\inv\\world\\places.json  places; only kinds starting with "region." can be used in rules
  ..\\data\\visione.json         Visione memories (made by ..\\re\\gen_visione.py); their keys are the game's
                                scene names ("cd_seq_memory_sinkhole_0001"), not numbers; "said": what is said in each
  ..\\data\\scenes.json          the game's scenes (made by ..\\re\\gen_scenes.py): fights, cutscenes and talks the player can be
                                in, keyed by the name of the scene's file; who is in each, what is said, where, which quest,
                                and its cutscenes (type "cutscene": "<scene>", or "<scene>#2" where a scene has several)
  ..\\re\\inv\\story\\knowledge_text.json  the game's text of each knowledge entry (made by ..\\re\\gen_knowledge_text.py)
  ..\\re\\inv\\boss\\quests.json   what kind of quest each one is (main story, side quest, minigame, internal...), whether
                                the player ever sees it, and a one-line description (made by build_quests.py there)
  ..\\re\\inv\\boss\\bosses.json   the bosses of the game's Bosses book, each with the quest step whose "done" marks the
                                defeat (made by build_bosses.py there; the game keeps no list of beaten bosses)
into data\\catalog.db (SQLite). Rebuilding takes a few seconds and never touches dialogues. All but the first two are
optional: without them there are no memories, no bosses, no texts, and every quest counts as one the player sees.

A mission is a STEP of another mission when it is in that mission's step list (story.json "objectives", its "parent");
the size of its key means nothing (..\\re\\inv\\boss\\FINDINGS.md section 4). Steps are listed under their mission, in the
game's order (the N of the game's own "step N of mission M is done").
"""
import json
import os
import re
import sqlite3
import contextlib
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# In the released Studio the seven files sit in its own "gamedata" folder (release\make_release.py puts them there);
# in the development folder they are where the scripts that make them write them.
GAMEDATA = os.path.join(HERE, "gamedata")


def _source(name, *dev):
    shipped = os.path.join(GAMEDATA, name)
    return shipped if os.path.isfile(shipped) else os.path.normpath(os.path.join(HERE, "..", *dev, name))


DEFAULT_STORY = _source("story.json", "re", "inv", "story")
DEFAULT_PLACES = _source("places.json", "re", "inv", "world")
DEFAULT_VISIONE = _source("visione.json", "data")
DEFAULT_SCENES = _source("scenes.json", "data")
DEFAULT_QUEST_KINDS = _source("quests.json", "re", "inv", "boss")
DEFAULT_BOSSES = _source("bosses.json", "re", "inv", "boss")
DEFAULT_KNOWLEDGE_TEXT = _source("knowledge_text.json", "re", "inv", "story")
TYPES = ("quest", "mission", "knowledge", "region", "memory", "boss", "scene", "cutscene")
MEMORY_RE = re.compile(r"^cd_seq_[a-z0-9_]{1,73}$")
SCENE_RE = re.compile(r"^cd_[a-z0-9_]{1,77}$")
CUTSCENE_RE = re.compile(r"^cd_[a-z0-9_]{1,77}(#[1-9][0-9]?)?$")
NAME_RES = {"memory": MEMORY_RE, "scene": SCENE_RE, "cutscene": CUTSCENE_RE}     # the types whose keys are names, not numbers
# What a scene of the game is made of: (value, name of the chip, what one is called), in the order of the picker's chips
SCENE_KINDS = [("fight", "Fights", "Fight"), ("both", "Cutscene and fight", "Cutscene and fight"),
               ("cutscene", "Cutscenes", "Cutscene"), ("talk", "Talks", "Talk")]
SCENE_KIND_ONE = {k[0]: k[2] for k in SCENE_KINDS}
# 1 = quests, missions, knowledge, places; 2 = Visione memories (web tool 0.6.7); 3 = bosses, quest kinds and
# descriptions, steps found by the step lists (0.6.8); 4 = what is said in each memory (searchable), the knowledge
# entries' texts, the missions' "what to do" texts (0.6.9); 5 = Visione memory lines in the order spoken on the
# scene's timeline; 6 = the game's scenes; 7 = their cutscenes. An older catalogue is built again when the web tool starts.
SCHEMA_VERSION = 7
# Silent cutscenes of these are chores and games played over and over (milking, the camp's shops, races): not in the picker's list
CHORE_SCENES = ("cd_seq_basecamp_", "cd_minigame_")
# The kinds of quest (..\re\inv\boss\quests.json) in the order the picker's filter shows them, with a short name for its
# chips and what one quest of that kind is called. The player never sees the last three (hidden unless "Show all").
QUEST_KINDS = [("main", "Main story", "Main story"), ("character", "Character stories", "Character story"),
               ("special", "Special side stories", "Special side story"),
               ("territory_boss", "Territory and bosses", "Territory and boss quest"), ("side", "Side quests", "Side quest"),
               ("faction", "Faction", "Faction quest"), ("research", "Research", "Research quest"),
               ("town_stories", "Town stories", "Town stories"), ("bounty", "Bounties", "Bounty notices"),
               ("camp", "Camps", "Clear a camp"), ("ocean", "Ocean", "Ocean story"), ("challenge", "Challenges", "Challenge"),
               ("minigame", "Minigames", "Minigame"), ("territory_status", "Territory status", "Territory status"),
               ("vendor", "Shops", "Shop (not a quest)"), ("internal", "Internal", "Internal (not a quest)")]
QUEST_KIND_RANK = {k[0]: i for i, k in enumerate(QUEST_KINDS)}
QUEST_KIND_ONE = {k[0]: k[2] for k in QUEST_KINDS}
# the country a quest is in, read from its internal name ("Quest_Node_Her_..." = Hernand); used only to tell apart
# quests that share an English name
PLACE_CODES = {"Her": "Hernand", "Hernand": "Hernand", "Dem": "Demeniss", "Demeniss": "Demeniss", "Del": "Delesyia",
               "Delesyia": "Delesyia", "Kwe": "Pailune", "Pailune": "Pailune", "Crim": "Crimson Desert",
               "Cal": "Calphade, Hernand", "Ocean": "Great Ocean"}
BOSS_KINDS = {"story": "Story boss", "world": "World boss", "ocean": "Ocean boss"}
NUMBER_WORDS = {2: "both", 3: "three", 4: "four", 5: "five"}
REGION_KINDS = {"region.continent": "continent", "region.country": "country", "region.state": "state",
                "region.area": "area", "region.place": "place", "region.nature": "wilderness"}
SKY_FROM = 1400      # metres: higher up are the sky islands (geom.HEIGHT_SPLIT)
CHAPTER_NAMES = {0: "Prologue", 13: "Epilogue"}

SCHEMA = """
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE chapters (chapter INTEGER PRIMARY KEY, en TEXT, name TEXT);
CREATE TABLE quests (key INTEGER PRIMARY KEY, name TEXT, en TEXT, chapter INTEGER, chapter_en TEXT,
  order_in_chapter INTEGER, story_order INTEGER, grp TEXT, missions INTEGER, search TEXT,
  kind TEXT, show INTEGER, description TEXT, place TEXT, tell_apart TEXT, kind_rank INTEGER);
CREATE TABLE missions (key INTEGER PRIMARY KEY, name TEXT, en TEXT, quest INTEGER, order_in_quest INTEGER,
  objective INTEGER, parent INTEGER, story_major INTEGER, story_minor INTEGER, search TEXT,
  step_index INTEGER, sort_in_quest INTEGER, todo TEXT, after TEXT);
CREATE TABLE knowledge (key INTEGER PRIMARY KEY, name TEXT, en TEXT, grp TEXT, search TEXT, description TEXT);
CREATE TABLE regions (key INTEGER PRIMARY KEY, name TEXT, en TEXT, kind TEXT, parent INTEGER, town INTEGER,
  dlc INTEGER, path TEXT, depth INTEGER, search TEXT);
CREATE TABLE memories (key TEXT PRIMARY KEY, en TEXT, grp TEXT, knowledge INTEGER, item INTEGER, item_name TEXT,
  lines INTEGER, search TEXT, said TEXT, said_count INTEGER, said_search TEXT, about TEXT);
CREATE TABLE bosses (key INTEGER PRIMARY KEY, name TEXT, en TEXT, region TEXT, region_order INTEGER, book_order INTEGER,
  kind TEXT, dlc INTEGER, confidence TEXT, can_pick INTEGER, caveat TEXT, caveat_why TEXT, note TEXT, quest INTEGER,
  quest_en TEXT, step_en TEXT, fights TEXT, search TEXT);
CREATE TABLE scenes (key TEXT PRIMARY KEY, name TEXT, en TEXT, kind TEXT, quest INTEGER, quest_en TEXT, mission INTEGER,
  mission_en TEXT, place TEXT, region INTEGER, x REAL, y REAL, z REAL, people TEXT, you INTEGER, todo TEXT, rematch INTEGER,
  said TEXT, said_count INTEGER, said_search TEXT, search TEXT, ord INTEGER);
CREATE TABLE cutscenes (key TEXT PRIMARY KEY, scene TEXT, nth INTEGER, total INTEGER, after_fight INTEGER, listed INTEGER, en TEXT,
  said TEXT, said_count INTEGER, said_search TEXT, search TEXT, ord INTEGER);
CREATE INDEX missions_quest ON missions(quest);
CREATE INDEX regions_parent ON regions(parent);
"""

_MARKUP = re.compile(r"\{[^{}#]*#([^{}]*)\}")


class NoCatalog(Exception):
    pass


def english(s):
    """'{StaticInfo:Knowledge:Knowledge_Node_X#Ethereal Pathway}' -> 'Ethereal Pathway'."""
    if not s:
        return ""
    s = _MARKUP.sub(lambda m: m.group(1), str(s))
    return re.sub(r"\{[^{}]*\}", "", s).strip()


def chapter_label(ch, en=""):
    if ch is None:
        return ""
    base = CHAPTER_NAMES.get(ch, f"Chapter {ch}")
    return f"{base}: {en}" if en else base


def _search_text(*parts):
    return " ".join(str(p).lower() for p in parts if p not in (None, ""))


def _load_optional(path):
    """A JSON file the catalogue can do without: its content, or None when it is not there."""
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _place_of(internal_name):
    for tok in str(internal_name or "").split("_"):
        if tok in PLACE_CODES:
            return PLACE_CODES[tok]
    return ""


def _tell_apart(rows):
    """{quest key: a few words that tell it apart} for quests that share their English name with another: its chapter
    (main story) or its country (from its internal name); where that is not enough, also its first mission's name, and
    as a last resort its internal name (..\\re\\inv\\boss\\FINDINGS.md section 3)."""
    groups, out = {}, {}
    for r in rows:
        if r["en"]:
            groups.setdefault(r["en"].lower(), []).append(r)

    def level(r, n):
        parts = [r["chapter"] or r["place"]]
        if n >= 1 and r["first"] and r["first"].lower() != r["en"].lower():
            parts.append(r["first"])
        if n >= 2:
            parts.append(r["name"])
        return ", ".join(x for x in parts if x)
    for grp in groups.values():
        if len(grp) < 2:
            continue
        cur = [level(r, 0) for r in grp]
        for n in (1, 2):
            seen = {}
            for v in cur:
                seen[v.lower()] = seen.get(v.lower(), 0) + 1
            cur = [level(r, n) if not v or seen[v.lower()] > 1 else v for r, v in zip(grp, cur)]
        for r, v in zip(grp, cur):
            out[r["key"]] = v
    return out


_FIGHT_VERB = re.compile(r"^(defeat|slay|destroy|eliminate)\s+(the\s+)?", re.I)


def _marker_where(m):
    """Where a boss's defeat is marked, in words: the step “Defeat Saigord the Staglord” of “Lord Amidst the Ruins”."""
    step, quest = english(m.get("en")), english(m.get("questEn"))
    of = f" of “{quest}”" if quest else ""
    if m.get("stepOf") is None:     # a whole mission, not one of its steps
        return f"the mission “{step}”{of}" if step else f"a mission{of}"
    return f"the step “{step}”{of}" if step else f"an unnamed step{of}"


def _boss_fights(b):
    """The fights a picked boss can mean, the first being what it means when nothing else is picked: [{value, label,
    notLabel, missions, quests, where}]. Most bosses have one. Bosses fought twice: "first" and "later". A boss made of
    several foes beaten in steps of one quest (the Lunar Reapers): "all" of them, or each one by name."""
    dw = b.get("defeatedWhen") or {}
    if dw.get("kind") not in ("mission", "quest") or not isinstance(dw.get("key"), int):
        return []
    ms = [m for m in b.get("markers") or [] if isinstance(m, dict) and isinstance(m.get("key"), int)]
    main = next((m for m in ms if m.get("kind") == dw["kind"] and m.get("key") == dw["key"]),
                {"kind": dw["kind"], "key": dw["key"], "stepOf": None})

    def opt(value, label, marks, not_label=None):
        return {"value": value, "label": label, "notLabel": not_label or label,
                "missions": [m["key"] for m in marks if m.get("kind") == "mission"],
                "quests": [m["key"] for m in marks if m.get("kind") == "quest"],
                "where": " and ".join(_marker_where(m) for m in marks)}
    parts = [m for m in ms if m is not main and m.get("kind") == "mission" and m.get("role") == "defeat step"
             and main.get("role") == "defeat step" and m.get("quest") is not None and m.get("quest") == main.get("quest")]
    if parts:
        every = [main] + parts
        n = len(every)
        out = [opt("all", "Both" if n == 2 else f"All {NUMBER_WORDS.get(n, n)}", every,
                   "Neither of the two yet" if n == 2 else f"None of the {NUMBER_WORDS.get(n, n)} yet")]
        taken = {"all", "first", "later"}
        for m in every:
            name = _FIGHT_VERB.sub("", english(m.get("en"))).strip() or str(m["key"])
            value = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or str(m["key"])
            while value in taken:
                value = (value + "-x")[-40:]
            taken.add(value)
            out.append(opt(value, name[:1].upper() + name[1:], [m]))
        return out
    # a "later fight" in the same mission as the first is the end of that same fight (Umbra's ending), not a second one
    later = [m for m in ms if m.get("role") == "later fight" and m.get("kind") in ("mission", "quest")
             and not (m.get("stepOf") is not None and m.get("stepOf") == main.get("stepOf"))]
    if later:
        return [opt("first", "First fight", [main]), opt("later", "Later fight", [later[0]])]
    return [opt("first", "", [main])]


def _boss_caveat(b, fights):
    """(a short badge, a sentence that explains it) for a boss whose defeat is less certain, or ("", "")."""
    conf = str(b.get("confidence") or "")
    if conf == "none" or not fights:
        return ("no record in the game", "The game keeps no record of this fight (no quest step marks it), so "
                "Crimson Dialogue cannot tell whether it was beaten. It cannot be picked.")
    if conf != "medium":
        return ("", "")
    ms = [m for m in b.get("markers") or [] if isinstance(m, dict)]
    if any(english(m.get("questEn")).lower().startswith("re-blockaded") for m in ms):
        return ("its camp can be retaken", "This boss guards a camp the enemy took back. If the enemy retakes the camp "
                "again, the fight can come again; whether the game then counts the boss as not beaten is not known.")
    if (b.get("defeatedWhen") or {}).get("role") == "fight mission":
        return ("counts when the whole mission ends", "The game marks no step for the fight itself, so this counts once "
                "the whole mission is done: right after the fight, or a little later.")
    return ("less certain", "The quest step used for this boss is the best match found, not a step named after the fight.")


def _said(v):
    """A memory's lines from visione.json "said": [{who, text[, player]}], anything else left out."""
    out = []
    for x in v.get("said") or []:
        if isinstance(x, dict) and str(x.get("text") or "").strip():
            e = {"who": str(x.get("who") or ""), "text": str(x["text"]).strip()}
            if x.get("player"):
                e["player"] = True
            out.append(e)
    return out


def _first_line(s, n=180):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def build(db_path, story_path=None, places_path=None, log=print, visione_path=None, quest_kinds_path=None,
          bosses_path=None, knowledge_text_path=None, scenes_path=None):
    """Read the catalogue files and write db_path (replaced atomically). Returns counts. The Visione memories, the
    kinds of quest, the bosses and the knowledge texts are optional: without their files the catalogue simply has none."""
    story_path = story_path or DEFAULT_STORY
    places_path = places_path or DEFAULT_PLACES
    visione_path = visione_path or DEFAULT_VISIONE
    quest_kinds_path = quest_kinds_path or DEFAULT_QUEST_KINDS
    bosses_path = bosses_path or DEFAULT_BOSSES
    knowledge_text_path = knowledge_text_path or DEFAULT_KNOWLEDGE_TEXT
    scenes_path = scenes_path or DEFAULT_SCENES
    t0 = time.time()
    for p in (story_path, places_path):
        if not os.path.isfile(p):
            raise NoCatalog(f"Catalogue source not found: {p}")
    with open(story_path, encoding="utf-8") as f:
        story = json.load(f)
    with open(places_path, encoding="utf-8") as f:
        places = json.load(f)
    kinds_file = _load_optional(quest_kinds_path)
    bosses_file = _load_optional(bosses_path)
    ktext = {str(k): [english(t) if "{" in str(t) else str(t).strip() for t in v if str(t).strip()]
             for k, v in ((_load_optional(knowledge_text_path) or {}).get("knowledge") or {}).items() if isinstance(v, list)}
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    tmp = db_path + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    c = sqlite3.connect(tmp)
    c.executescript(SCHEMA)
    chapters = {}
    for ch in story.get("chapters", []):
        chapters[ch["chapter"]] = ch.get("en") or ""
        c.execute("INSERT INTO chapters VALUES (?,?,?)", (ch["chapter"], ch.get("en") or "", ch.get("name") or ""))
    # what kind of quest each one is, whether the player sees it, its description (quests.json; optional)
    qk = {q["key"]: q for q in (kinds_file or {}).get("quests", []) if isinstance(q, dict) and isinstance(q.get("key"), int)}
    missions = [m for m in story.get("missions", []) if isinstance(m, dict) and isinstance(m.get("key"), int)]
    mission_en = {m["key"]: english(m.get("en")) for m in missions}
    rows = []
    for q in story.get("quests", []):
        k = qk.get(q["key"]) or {}
        first = ""
        if k.get("missions"):
            first = english(k["missions"][0].get("en"))
        elif q.get("missions"):
            first = mission_en.get(q["missions"][0], "")
        ch = q.get("chapter")
        rows.append({"key": q["key"], "en": english(q.get("en")), "name": q.get("name") or "",
                     "place": _place_of(q.get("name")), "first": first or "",
                     "chapter": chapter_label(ch, chapters.get(ch, "")) if ch is not None else ""})
    apart = _tell_apart(rows)
    nq = 0
    for q, r in zip(story.get("quests", []), rows):
        en = r["en"]
        ch = q.get("chapter")
        k = qk.get(q["key"])
        kind = (k or {}).get("kind") or ""
        show = (1 if k.get("show") else 0) if k else (1 if en or not qk else 0)
        desc = english((k or {}).get("description"))
        c.execute("INSERT OR REPLACE INTO quests VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            q["key"], q.get("name") or "", en, ch, chapters.get(ch, q.get("chapter_name") or "") if ch is not None else "",
            q.get("order_in_chapter"), q.get("story_order"), english(q.get("group_en")) or q.get("group_name") or "",
            len(q.get("missions") or []), _search_text(en, q.get("name"), q["key"], apart.get(q["key"])),
            kind, show, desc, r["place"], apart.get(q["key"], ""), QUEST_KIND_RANK.get(kind, len(QUEST_KINDS))))
        nq += 1
    # a mission's own texts (quests.json): what to do, and what happened once it is done
    mtext = {}
    for k in qk.values():
        for m in k.get("missions") or []:
            if isinstance(m, dict) and isinstance(m.get("key"), int):
                mtext[m["key"]] = (english(m.get("todo")), english(m.get("after")))
    # a step is a mission listed in another mission's step list; its number is its place in that list
    step_of = {}
    for m in missions:
        for i, sk in enumerate(m.get("objectives") or []):
            step_of.setdefault(sk, (m["key"], i))
    order = {m["key"]: m.get("order_in_quest") for m in missions}
    nm = nsteps = 0
    for m in missions:
        en = english(m.get("en"))
        so = m.get("story_order") or [None, None]
        parent = m.get("parent")
        if parent is None and m["key"] in step_of:
            parent = step_of[m["key"]][0]
        idx = step_of[m["key"]][1] if parent is not None and step_of.get(m["key"], (None,))[0] == parent else None
        own = order.get(parent) if parent is not None else m.get("order_in_quest")
        sort = (own if isinstance(own, int) else 999999) * 1000 + (0 if parent is None else 1 + (idx if idx is not None else 998))
        todo, after = mtext.get(m["key"], ("", ""))
        c.execute("INSERT OR REPLACE INTO missions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            m["key"], m.get("name") or "", en, m.get("quest"), m.get("order_in_quest"),
            1 if parent is not None else 0, parent,
            so[0] if isinstance(so, list) else None, so[1] if isinstance(so, list) and len(so) > 1 else None,
            _search_text(en, m.get("name"), m["key"]), idx, sort, todo or "", after or ""))
        nm += 1
        nsteps += 1 if parent is not None else 0
    # the bosses of the game's Bosses book (bosses.json; optional), in the book's order
    nb = 0
    region_order = []
    for i, b in enumerate((bosses_file or {}).get("bosses", [])):
        if not isinstance(b, dict) or not isinstance(b.get("key"), int):
            continue
        region = b.get("region") or ""
        if region not in region_order:
            region_order.append(region)
        kind = "ocean" if str(b.get("kind") or "").startswith("ocean") else (b.get("kind") or "world")
        fights = _boss_fights(b)
        can_pick = 1 if fights and b.get("confidence") != "none" else 0
        caveat, why = _boss_caveat(b, fights)
        dw = b.get("defeatedWhen") or {}
        main = next((m for m in b.get("markers") or [] if isinstance(m, dict) and m.get("key") == dw.get("key")
                     and m.get("kind") == dw.get("kind")), {})
        name = english(b.get("name")) or str(b["key"])
        c.execute("INSERT OR REPLACE INTO bosses VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            b["key"], b.get("internalName") or "", name, region, region_order.index(region), i, kind,
            1 if b.get("dlc") else 0, str(b.get("confidence") or ""), can_pick, caveat, why, b.get("note") or "",
            main.get("quest"), english(main.get("questEn")), english(main.get("en")), json.dumps(fights),
            _search_text(name, region, b.get("internalName"), english(main.get("questEn")), b["key"],
                         BOSS_KINDS.get(kind, kind))))
        nb += 1
    nk = 0
    for k in story.get("knowledge", []):
        en = english(k.get("en"))
        c.execute("INSERT OR REPLACE INTO knowledge VALUES (?,?,?,?,?,?)", (
            k["key"], k.get("name") or "", en, k.get("group_path") or "",
            _search_text(en, k.get("name"), k["key"], k.get("group_path")), "\n\n".join(ktext.get(str(k["key"]), []))))
        nk += 1
    regs = {p["key"]: p for p in places.get("places", []) if str(p.get("kind", "")).startswith("region.")}
    nr = 0
    for key, p in regs.items():
        chain, seen, cur = [], set(), p
        while cur is not None and cur["key"] not in seen and len(chain) < 12:
            seen.add(cur["key"])
            name = cur.get("english") or cur.get("name") or str(cur["key"])
            if name not in chain:  # a country often has the same name as its area: say it once
                chain.append(name)
            cur = regs.get(cur.get("parent"))
        # the continent at the top adds nothing to read; keep it only for the continent itself
        if len(chain) > 1 and regs.get(_top(p, regs), {}).get("kind") == "region.continent":
            chain = chain[:-1]
        path = " - ".join(chain)
        c.execute("INSERT INTO regions VALUES (?,?,?,?,?,?,?,?,?,?)", (
            key, p.get("name") or "", p.get("english") or "", p["kind"], p.get("parent"),
            1 if p.get("town_flag") else 0, 1 if p.get("dlc") else 0, path, len(chain),
            _search_text(path, p.get("name"), key)))
        nr += 1
    nv = nsaid = 0
    if os.path.isfile(visione_path):
        with open(visione_path, encoding="utf-8") as f:
            memories = json.load(f).get("memories", [])
        for v in memories:
            if not MEMORY_RE.match(str(v.get("key", ""))):
                continue
            grp = v.get("group") or ""
            said = _said(v)
            nsaid += 1 if said else 0
            c.execute("INSERT OR REPLACE INTO memories VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                v["key"], v.get("en") or "", grp, v.get("knowledge") or None, v.get("item") or None, v.get("itemName") or "",
                int(v.get("lines") or 0), _search_text(v.get("en"), v["key"], v.get("itemName"), grp),
                json.dumps(said, ensure_ascii=False) if "said" in v else None, len(said),
                "\n".join(f"{x['who']}: {x['text']}".lower() for x in said),
                "\n\n".join(ktext.get(str(v.get("knowledge") or ""), []))))
            nv += 1
    ns, ncut = _build_scenes(c, _load_optional(scenes_path))
    counts = {"scenes": ns, "cutscenes": ncut, "quests": nq, "missions": nm, "knowledge": nk, "regions": nr,
              "towns": sum(1 for p in regs.values() if p.get("town_flag")), "memories": nv, "steps": nsteps,
              "bosses": nb, "questKinds": len(qk), "memoriesWithLines": nsaid,
              "knowledgeTexts": sum(1 for k in story.get("knowledge", []) if ktext.get(str(k.get("key")))),
              "missionTexts": sum(1 for t in mtext.values() if t[0])}
    meta = {"builtAt": time.strftime("%Y-%m-%d %H:%M:%S"), "schema": SCHEMA_VERSION, "story": os.path.abspath(story_path),
            "places": os.path.abspath(places_path), "visione": os.path.abspath(visione_path) if nv else "",
            "scenesFile": os.path.abspath(scenes_path) if ns else "",
            "questKindsFile": os.path.abspath(quest_kinds_path) if qk else "",
            "bossesFile": os.path.abspath(bosses_path) if nb else "",
            "knowledgeTextFile": os.path.abspath(knowledge_text_path) if ktext else "",
            "counts": counts}
    c.execute("INSERT INTO meta VALUES ('info', ?)", (json.dumps(meta),))
    c.commit()
    c.close()
    os.replace(tmp, db_path)
    log(f"Catalogue built in {time.time() - t0:.1f} s: {nq} quests ({len(qk)} with their kind), {nm} missions "
        f"({nsteps} of them steps), {nk} knowledge entries, {nr} places ({counts['towns']} towns), {nv} Visione memories, {ns} scenes, {ncut} cutscenes, "
        f"{nb} bosses; texts for {counts['knowledgeTexts']} knowledge entries and {counts['missionTexts']} missions, "
        f"{nsaid} memories with what is said -> {db_path}")
    return meta


def _build_scenes(c, data):
    """The game's scenes (scenes.json; optional), in the order of the story: the quests as the pickers order them, a quest's
    scenes by the mission or step they belong to. Their cutscenes too. Returns how many scenes and how many cutscenes are listed."""
    quests = {r[0]: r for r in c.execute("SELECT key, en, name, story_order, kind_rank FROM quests")}
    missions = {r[0]: r for r in c.execute("SELECT key, en, sort_in_quest FROM missions")}
    regions = {r[0]: (r[1], r[2]) for r in c.execute("SELECT key, en, kind FROM regions")}
    rows = []
    for s in (data or {}).get("scenes", []):
        if not isinstance(s, dict) or not SCENE_RE.match(str(s.get("key", ""))):
            continue
        q, m = quests.get(s.get("quest")), missions.get(s.get("mission"))
        pos = s.get("pos") or [None, None, None]
        # the place in words: the town, castle or forest, then the state it lies in; the region it is shown by on the map
        near = [k for k in s.get("places") or [] if regions.get(k, ("",))[0]]
        by_kind = {regions[k][1]: k for k in near}
        spot = next((by_kind[k] for k in ("region.place", "region.nature", "region.area") if k in by_kind), None)
        state = next((by_kind[k] for k in ("region.state", "region.country") if k in by_kind), None)
        names = []
        for k in (spot, state):
            if k and regions[k][0] not in names:
                names.append(regions[k][0])
        place = ", ".join(names) or ("The sky islands of the Abyss" if pos[1] and pos[1] > SKY_FROM else "")
        cast = [str(x) for x in s.get("cast") or [] if x]
        people = [x for x in cast if x != "Player"]
        said = _said(s)
        todo = "\n".join(str(x) for x in s.get("todo") or [])
        kind = s.get("kind") if s.get("kind") in SCENE_KIND_ONE else "talk"
        quest_en = (q[1] or q[2] or "") if q else ""
        mission_en = (m[1] or "") if m else ""
        en = s.get("en") or s["key"]
        rows.append(((q[3] is None, q[3] or 0, q[4] or 0, quest_en) if q else (True, 0, 99, ""),
                     (m[2] or 0) if m else 999999999, s["key"],
                     [s["key"], s.get("internal") or "", en, kind, q[0] if q else None, quest_en, m[0] if m else None, mission_en,
                      place, spot, *pos[:3], json.dumps(people, ensure_ascii=False), 1 if "Player" in cast else 0, todo,
                      int(s.get("rematch") or 0), json.dumps(said, ensure_ascii=False), len(said),
                      "\n".join(f"{x['who']}: {x['text']}".lower() for x in said),
                      _search_text(en, s.get("internal"), s["key"], quest_en, mission_en, place, " ".join(people),
                                   SCENE_KIND_ONE[kind], todo, "boss rematch" if s.get("rematch") else "")],
                     _cutscene_rows(s, en, said)))
    rows.sort(key=lambda r: r[:3])
    listed = 0
    for i, r in enumerate(rows):
        c.execute(f"INSERT OR REPLACE INTO scenes VALUES ({','.join('?' * 22)})", r[3] + [i])
        for x in r[4]:
            x[10] = _search_text(x[10], r[3][20])
            c.execute(f"INSERT OR REPLACE INTO cutscenes VALUES ({','.join('?' * 12)})", x + [i * 100 + x[2]])
            listed += x[5]
    return len(rows), listed


def nth(n):
    return f"{n}" + ("th" if n % 100 // 10 == 1 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _cutscene_rows(s, en, said):
    """A scene's cutscenes as rows of the table (without their place in the order): "<scene>" where it has one; "<scene>#1",
    "<scene>#2"... where it has several, each with its own lines, and "<scene>" for any of them (not in the picker's list)."""
    cuts = [x for x in s.get("cuts") or [] if isinstance(x, dict)]
    if not cuts:
        return []
    chore = s["key"].startswith(CHORE_SCENES)
    out = []
    def row(n, lines, after, listed):
        name = en if not n else f"{en} – {nth(n)} cutscene"
        out.append([s["key"] + (f"#{n}" if n else ""), s["key"], n, len(cuts), 1 if after else 0, 1 if listed and (lines or not chore) else 0, name,
                    json.dumps(lines, ensure_ascii=False), len(lines), "\n".join(f"{x['who']}: {x['text']}".lower() for x in lines),
                    f"{name} cutscene"])
    own = [[said[i] for i in x.get("said") or [] if isinstance(i, int) and 0 <= i < len(said)] for x in cuts]
    if len(cuts) == 1:
        row(0, own[0], cuts[0].get("afterFight"), True)
        return out
    row(0, [y for x in own for y in x], False, False)
    for n, (x, lines) in enumerate(zip(cuts, own), 1):
        row(n, lines, x.get("afterFight"), True)
    return out


def _top(p, regs):
    seen, cur = set(), p
    while regs.get(cur.get("parent")) and cur["key"] not in seen:
        seen.add(cur["key"])
        cur = regs[cur["parent"]]
    return cur["key"]


# ------------------------------------------------------------------ reading
class Catalog:
    """Read-only access. The file is opened for each lookup and closed again, so build_catalog can
    replace it at any time (Windows does not allow replacing a file that is held open)."""

    def __init__(self, path):
        self.path = path

    def exists(self):
        return os.path.isfile(self.path)

    @contextlib.contextmanager
    def _open(self):
        if not self.exists():
            raise _no_catalog()
        c = sqlite3.connect("file:" + self.path.replace("\\", "/") + "?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    def close(self):
        """Nothing stays open; kept so callers can treat this like the line database."""

    @staticmethod
    def _table(c, name):
        return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

    @classmethod
    def _schema_of(cls, c):
        """Which version of the catalogue this file is (SCHEMA_VERSION); files from before 0.6.8 say it by their tables."""
        try:
            meta = json.loads(c.execute("SELECT v FROM meta WHERE k='info'").fetchone()[0])
            if isinstance(meta.get("schema"), int):
                return meta["schema"]
        except (sqlite3.Error, TypeError, ValueError):
            pass
        return 2 if cls._table(c, "memories") else 1

    def schema(self):
        """The version of the catalogue file (0 when there is none)."""
        if not self.exists():
            return 0
        try:
            with self._open() as c:
                return self._schema_of(c)
        except sqlite3.Error:
            return 0

    def needs_upgrade(self):
        """True for a catalogue built by an older web tool (without Visione memories, bosses or the kinds of quest)."""
        return self.exists() and 0 < self.schema() < SCHEMA_VERSION

    def has_memories(self):
        """True when the catalogue has its table of Visione memories (catalogues built before web tool 0.6.7 do not)."""
        if not self.exists():
            return False
        try:
            with self._open() as c:
                return self._table(c, "memories")
        except sqlite3.Error:
            return False

    def has_bosses(self):
        """True when the catalogue has its bosses and kinds of quest (catalogues built before web tool 0.6.8 do not)."""
        return self.schema() >= 3

    def region_parents(self):
        """{region key: the key of the region it lies in, or None}; {} without a catalogue."""
        if not self.exists():
            return {}
        try:
            with self._open() as c:
                return {r[0]: r[1] for r in c.execute("SELECT key, parent FROM regions")}
        except sqlite3.Error:
            return {}

    def info(self):
        if not self.exists():
            return {"ok": False, "message": str(_no_catalog())}
        try:
            with self._open() as c:
                meta = json.loads(c.execute("SELECT v FROM meta WHERE k='info'").fetchone()[0])
                chapters = [dict(chapter=r[0], en=r[1], label=chapter_label(r[0], r[1]))
                            for r in c.execute("SELECT chapter, en FROM chapters ORDER BY chapter")]
                schema = self._schema_of(c)
                kinds = []
                scene_kinds = []
                if schema >= 6:
                    n = dict(c.execute("SELECT kind, COUNT(*) FROM scenes GROUP BY kind").fetchall())
                    scene_kinds = [dict(value=k, label=chip, one=one, count=n[k]) for k, chip, one in SCENE_KINDS if k in n]
                if schema >= 3:
                    have = {r[0]: (r[1], r[2]) for r in c.execute("SELECT kind, COUNT(*), MAX(show) FROM quests GROUP BY kind")}
                    kinds = [dict(value=k, label=chip, one=one, count=have[k][0], shown=bool(have[k][1]))
                             for k, chip, one in QUEST_KINDS if k in have]
            meta.pop("schema", None)
            return dict(ok=True, message="", chapters=chapters, schema=schema, upToDate=schema >= SCHEMA_VERSION,
                        questKinds=kinds, sceneKinds=scene_kinds, **meta)
        except (sqlite3.Error, TypeError, ValueError) as ex:
            return {"ok": False, "message": f"The game catalogue could not be read ({ex}). Build it again."}

    # -------------------------------------------------- items
    def _item(self, t, r):
        has = set(r.keys())
        if t == "quest":
            ch = r["chapter"]
            kind = r["kind"] if "kind" in has else ""
            apart = (r["tell_apart"] or "") if "tell_apart" in has else ""
            kind_one = QUEST_KIND_ONE.get(kind, "")
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"],
                        chapter=ch, chapterLabel=chapter_label(ch, r["chapter_en"]) if ch is not None else "",
                        orderInChapter=r["order_in_chapter"], storyOrder=r["story_order"], group=r["grp"],
                        missions=r["missions"], kind=kind, kindLabel=kind_one,
                        show=bool(r["show"]) if "show" in has else True,
                        description=(r["description"] or "") if "description" in has else "",
                        hint=_first_line((r["description"] or "") if "description" in has else ""),
                        place=(r["place"] or "") if "place" in has else "", tellApart=apart,
                        detail=_join(chapter_label(ch, r["chapter_en"]) if ch is not None else (kind_one or r["grp"]),
                                     f"story #{r['story_order']}" if r["story_order"] else "",
                                     apart if ch is None else ""))
        if t == "mission":
            ql = r["q_en"] or r["q_name"] or ""
            if "step_index" not in has:     # a catalogue from before 0.6.8
                return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"],
                            quest=r["quest"], questLabel=ql, orderInQuest=r["order_in_quest"],
                            objective=bool(r["objective"]), step=bool(r["objective"]), stepIndex=None, parent=r["parent"],
                            parentLabel="", storyOrder=r["q_story"], chapter=r["q_chapter"], questKind="", questShow=True,
                            detail=_join(("part of " + ql) if r["q_name"] else "",
                                         "step" if r["objective"] else ""))
            step, idx = bool(r["objective"]), r["step_index"]
            pl = r["p_en"] or r["p_name"] or (str(r["parent"]) if r["parent"] else "")
            if step:
                detail = _join((f"step {idx + 1} of “{pl}”" if idx is not None else f"a step of “{pl}”"),
                               f"“{ql}”" + (f" ({r['q_apart']})" if r["q_apart"] else "") if ql else "")
            else:
                detail = _join(f"part of “{ql}”" + (f" ({r['q_apart']})" if r["q_apart"] else "") if ql else "",
                               f"mission {r['order_in_quest'] + 1}" if r["order_in_quest"] is not None else "")
            todo = (r["todo"] or "") if "todo" in has else ""
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"],
                        quest=r["quest"], questLabel=ql, orderInQuest=r["order_in_quest"],
                        objective=step, step=step, stepIndex=idx, parent=r["parent"], parentLabel=pl if step else "",
                        storyOrder=r["q_story"], chapter=r["q_chapter"], questKind=r["q_kind"] or "",
                        questShow=bool(r["q_show"]) if r["q_show"] is not None else True, detail=detail,
                        todo=todo, hint=_first_line(todo))
        if t == "knowledge":
            text = (r["description"] or "") if "description" in has else ""
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"],
                        group=r["grp"], detail=r["grp"], hint=_first_line(text.split("\n\n")[-1]))
        if t == "memory":
            grp = r["grp"].replace("Memory Fragments > ", "", 1)
            said = None
            if "said" in has and r["said"] is not None:
                try:
                    said = json.loads(r["said"])
                except ValueError:
                    said = []
            n = len(said) if said is not None else r["lines"]     # what the list shows: the lines in its transcript
            about = (r["about"] or "") if "about" in has else ""
            return dict(type=t, key=r["key"], name=r["item_name"], en=r["en"], label=r["en"] or r["key"], group=r["grp"],
                        knowledge=r["knowledge"], item=r["item"], lines=r["lines"], saidCount=n,
                        preview=(said or [])[:2], hasSaid=said is not None, hint=_first_line(about),
                        detail=_join(grp, "no one speaks in it" if not n else f"{n} spoken line{'s' if n != 1 else ''}"))
        if t == "scene":
            people, said = json.loads(r["people"] or "[]"), json.loads(r["said"] or "[]")
            n = len(said)
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"], kind=r["kind"],
                        kindLabel=SCENE_KIND_ONE.get(r["kind"], r["kind"]), quest=r["quest"], questLabel=r["quest_en"],
                        mission=r["mission"], stepLabel=r["mission_en"], place=r["place"], people=people, you=bool(r["you"]),
                        rematch=bool(r["rematch"]), saidCount=n, preview=said[:2], hint=_first_line(r["todo"]),
                        detail=_join(SCENE_KIND_ONE.get(r["kind"], ""), f"“{r['quest_en']}”" if r["quest_en"] else "", r["place"]))
        if t == "cutscene":
            people, said = json.loads(r["people"] or "[]"), json.loads(r["said"] or "[]")
            n, total = r["nth"], r["total"]
            which = ("Cutscene" if total == 1 else f"{nth(n)} of {total} cutscenes" if n else f"Any of its {total} cutscenes") + \
                (", after a fight" if r["after_fight"] else "")
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"], scene=r["scene"], nth=n, total=total,
                        afterFight=bool(r["after_fight"]), which=which, quest=r["quest"], questLabel=r["quest_en"], mission=r["mission"],
                        stepLabel=r["mission_en"], place=r["place"], people=people, you=bool(r["you"]), rematch=bool(r["rematch"]),
                        saidCount=len(said), preview=said[:2], hint="" if said else "No one speaks in it",
                        detail=_join(which if total > 1 or r["after_fight"] else "", f"“{r['quest_en']}”" if r["quest_en"] else "", r["place"]))
        if t == "boss":
            try:
                fights = json.loads(r["fights"] or "[]")
            except ValueError:
                fights = []
            kl = BOSS_KINDS.get(r["kind"], r["kind"])
            return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"], region=r["region"],
                        regionOrder=r["region_order"], kind=r["kind"], kindLabel=kl, dlc=bool(r["dlc"]),
                        confidence=r["confidence"], canPick=bool(r["can_pick"]), caveat=r["caveat"] or "",
                        caveatWhy=r["caveat_why"] or "", note=r["note"] or "", quest=r["quest"],
                        questLabel=r["quest_en"] or "", stepLabel=r["step_en"] or "", fights=fights,
                        detail=_join(kl + (" (DLC)" if r["dlc"] else ""), r["region"], r["quest_en"]))
        return dict(type=t, key=r["key"], name=r["name"], en=r["en"], label=r["en"] or r["name"],
                    kind=REGION_KINDS.get(r["kind"], r["kind"]), town=bool(r["town"]), parent=r["parent"],
                    path=r["path"], detail=_join(REGION_KINDS.get(r["kind"], r["kind"]) + (" (town)" if r["town"] else ""),
                                                 r["path"].split(" - ", 1)[1] if " - " in r["path"] else ""))

    def _scenes_known(self, t):
        if t in SCENE_SCHEMAS and self.exists() and self.schema() < SCENE_SCHEMAS[t]:
            raise _old_for_scenes()

    def _select(self, t, schema=SCHEMA_VERSION):
        if t == "mission":
            if schema >= 3:
                return ("SELECT m.*, q.en q_en, q.name q_name, q.story_order q_story, q.chapter q_chapter, q.kind q_kind, "
                        "q.show q_show, q.kind_rank q_rank, q.tell_apart q_apart, p.en p_en, p.name p_name "
                        "FROM missions m LEFT JOIN quests q ON q.key = m.quest LEFT JOIN missions p ON p.key = m.parent", "m.")
            return ("SELECT m.*, q.en q_en, q.name q_name, q.story_order q_story, q.chapter q_chapter "
                    "FROM missions m LEFT JOIN quests q ON q.key = m.quest", "m.")
        if t == "cutscene":
            return ("SELECT x.*, s.name, s.quest, s.quest_en, s.mission, s.mission_en, s.place, s.region, s.x px, s.y py, s.z pz, "
                    "s.people, s.you, s.todo, s.rematch FROM cutscenes x JOIN scenes s ON s.key = x.scene", "x.")
        table = {"quest": "quests", "knowledge": "knowledge", "region": "regions", "memory": "memories", "boss": "bosses",
                 "scene": "scenes"}[t]
        return f"SELECT * FROM {table} x", "x."

    def search(self, t, q="", limit=30, offset=0, story=False, town=None, quest=None, kinds=None, after_story=None,
               quest_kinds=None, shown=False, parts=False, scene_kinds=None):
        """Every word must appear in the English name, the internal name or the key. Without words, quests come in
        story order (main story first, then the other kinds the player sees, by kind and name), missions by quest with
        each mission's steps right under it in the game's order, and places by size. Quests and missions can be
        narrowed to some kinds of quest (`quest_kinds`: "main", "side"...; QUEST_KINDS) and to what the player sees
        (`shown`: no internal entries, shops or territory status). `parts` (quests, with words): the parts of quests
        after the quests (_with_parts). Scenes can be narrowed to some kinds (`scene_kinds`: "fight"...; SCENE_KINDS).
        Returns {total, items}."""
        if t not in TYPES:
            raise ValueError(f"Unknown catalogue type: {t}")
        if t == "quest" and parts and re.findall(r"[^\s]+", q or "") and self.schema() >= 3:
            return self._with_parts(q, limit, offset, quest_kinds, shown)
        if t == "memory" and self.exists() and not self.has_memories():
            raise NoCatalog("The game catalogue was built before Visione memories were added to it. Build it again "
                            "(Settings, 'Build the catalogue'; restarting the web tool does it too).")
        if t == "boss" and self.exists() and not self.has_bosses():
            raise _old_for_bosses()
        self._scenes_known(t)
        with self._open() as c:
            schema = self._schema_of(c)
            sql, p = self._select(t, schema)
            where, args = [], []
            words = re.findall(r"[^\s]+", (q or "").lower())
            likes = ["%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for w in words]
            said_words = (t == "memory" and schema >= 4 or t in ("scene", "cutscene")) and bool(words)
            if t == "mission" and schema >= 3 and words:
                # a mission found by its name brings its steps along (listed under it), a quest found by its name its
                # missions and steps
                every = lambda a: "(" + " AND ".join(f"{a}.search LIKE ? ESCAPE '\\'" for _ in words) + ")"
                where.append(f"({every('m')} OR {every('p')} OR {every('q')})")
                args += likes * 3
            elif said_words:
                # a memory or a scene is also found by the words said in it (each word in its name or in what is said)
                for like in likes:
                    where.append("(x.search LIKE ? ESCAPE '\\' OR x.said_search LIKE ? ESCAPE '\\')")
                    args += [like, like]
            else:
                for like in likes:
                    where.append(f"{p}search LIKE ? ESCAPE '\\'")
                    args.append(like)
            if t == "quest" and story:
                where.append("x.story_order IS NOT NULL")
            if t == "quest" and after_story:
                where.append("x.story_order > ?")
                args.append(int(after_story))
            if t == "region" and town is not None:
                where.append("x.town = ?")
                args.append(1 if town else 0)
            if t == "region" and kinds:
                ks = [k for k, v in REGION_KINDS.items() if v in kinds or k in kinds]
                where.append(f"x.kind IN ({','.join('?' * len(ks))})")
                args += ks
            if t == "mission" and quest:
                where.append("m.quest = ?")
                args.append(int(quest))
            if t == "cutscene":
                where.append("x.listed = 1")
            if t == "scene":
                ks = [k for k in (scene_kinds or []) if k in SCENE_KIND_ONE]
                if ks:
                    where.append(f"x.kind IN ({','.join('?' * len(ks))})")
                    args += ks
            if t in ("quest", "mission") and schema >= 3:
                qp = "x." if t == "quest" else "q."
                ks = [k for k in (quest_kinds or []) if k in QUEST_KIND_RANK]
                if ks:
                    where.append(f"{qp}kind IN ({','.join('?' * len(ks))})")
                    args += ks
                if shown:
                    where.append(f"{qp}show = 1")
            w = (" WHERE " + " AND ".join(where)) if where else ""
            exact = words[0] if len(words) == 1 and words[0].isdigit() and t not in NAME_RES else None
            first = f"({p}key = {int(exact)}) DESC, " if exact else ""
            qtext = " ".join(words)
            starts = (f"(lower({p}en) = ?) DESC, (lower({p}en) LIKE ? ESCAPE '\\') DESC, " if qtext else "")
            sargs = [qtext, qtext.replace("_", "\\_") + "%"] if qtext else []
            if t == "mission" and qtext and schema >= 3:
                starts = ""     # a search keeps the steps of a mission together, right under it
                sargs = []
            if said_words:      # memories found by their name before those found by what is said in them
                starts = "(" + " AND ".join("x.search LIKE ? ESCAPE '\\'" for _ in words) + ") DESC, " + starts
                sargs = likes + sargs
            order = {
                "quest": ("(x.story_order IS NULL), x.story_order, (x.show = 0), x.kind_rank, (x.en = ''), x.en, x.key"
                          if schema >= 3 else
                          "(x.story_order IS NULL), x.story_order, (x.en = ''), x.chapter IS NULL, x.chapter, "
                          "x.order_in_chapter, x.key"),
                "mission": ("(q.show = 0), (q.story_order IS NULL), q.story_order, q.kind_rank, (q.en = ''), q.en, m.quest, "
                            "m.sort_in_quest, m.key" if schema >= 3 else
                            "(m.en = ''), m.objective, (q.story_order IS NULL), q.story_order, m.quest, m.order_in_quest, m.key"),
                "knowledge": "(x.en = ''), x.grp, x.en, x.key",
                "region": "x.depth, (x.en = ''), x.en, x.key",
                "memory": "(x.knowledge IS NULL), x.grp, x.en, x.key",
                "boss": "x.book_order, x.key",
                "scene": "x.ord", "cutscene": "x.ord",
            }[t]
            limit, offset = max(1, min(int(limit), 500)), max(0, int(offset))
            total = c.execute(f"SELECT COUNT(*) FROM ({sql}{w})", args).fetchone()[0]
            rows = c.execute(f"{sql}{w} ORDER BY {first}{starts}{order} LIMIT ? OFFSET ?",
                             args + sargs + [limit, offset]).fetchall()
            items = [self._item(t, r) for r in rows]
            if said_words:      # found by what is said: the line that has the words
                for it, r in zip(items, rows):
                    if not all(w in (r["search"] or "") for w in words):
                        it["match"] = _said_match(r["said"], words)
            return {"total": total, "items": items, "offset": offset, "limit": limit}

    def _with_parts(self, q, limit, offset, quest_kinds, shown):
        """A quest search that lists the parts of quests (their missions, each with its steps right under it) after the
        quests: those found by their own name, by their mission's (a step) or by their quest's. What the quest log shows
        is often a part of a bigger quest in the game's files ("The Frostwarden" is the one mission of "Lantern-lit
        Frost"), so a name from the game finds something either way. Paged over both lists, quests first; says how many
        of each match ("quests", "parts")."""
        limit, offset = max(1, min(int(limit), 500)), max(0, int(offset))
        kw = dict(quest_kinds=quest_kinds, shown=shown)
        qs = self.search("quest", q, limit=limit, offset=offset, **kw)
        nq = qs["total"]
        ps = self.search("mission", q, limit=max(1, limit - len(qs["items"])), offset=max(0, offset - nq), **kw)
        items = qs["items"] + (ps["items"] if len(qs["items"]) < limit else [])
        return {"total": nq + ps["total"], "items": items, "offset": offset, "limit": limit,
                "quests": nq, "parts": ps["total"]}

    def bosses(self):
        """Every boss of the game's Bosses book in the book's order (grouped by region), with what each can mean
        ("fights") and whether it can be picked: {items, regions}."""
        if self.exists() and not self.has_bosses():
            raise _old_for_bosses()
        with self._open() as c:
            items = [self._item("boss", r) for r in c.execute("SELECT * FROM bosses ORDER BY book_order, key")]
        regions = []
        for b in items:
            if b["region"] not in regions:
                regions.append(b["region"])
        return {"items": items, "regions": regions}

    def boss_map(self):
        """{boss key: boss} for turning picked bosses into the quest steps the game marks them with. NoCatalog when the
        catalogue is not built or is from before bosses were in it."""
        return {b["key"]: b for b in self.bosses()["items"]}

    # -------------------------------------------------- what one entry is about (the pickers' details panel)
    def details(self, t, key):
        """Everything the pickers show beside their list about one entry: {type, key, item, ...}, by type:
        memory: said (what is said, in order: [{who, text}]; None = the catalogue was built before it knew), about;
        quest: missions (in the game's order, each with its steps), missionsTotal;
        mission: quest, todo, after, parent (a step's mission), steps (its own, or its mission's for a step, the one asked
        about marked "current"), before / next (the missions around it in its quest);
        knowledge: texts (the game's text of the entry, one per level that says something new);
        region: partOf, inside (a few places in it), insideTotal; boss: nothing more than its item;
        scene: said, todo (what the game tells the player to do in it), quest and mission (their items, or None), position
        ([x, y, z]), region (the place that shows it on the map); cutscene: the same, with only what is said in it.
        LookupError when there is no such entry."""
        if t not in TYPES:
            raise ValueError(f"Unknown catalogue type: {t}")
        if t == "memory":
            key = str(key or "").strip()
            if self.exists() and not self.has_memories():
                raise NoCatalog("The game catalogue was built before Visione memories were added to it. Build it again "
                                "(Settings, 'Build the catalogue'; restarting the web tool does it too).")
            if not MEMORY_RE.match(key):
                raise LookupError(f"There is no Visione memory with the scene name {key}.")
        elif t in ("scene", "cutscene"):
            key = str(key or "").strip()
            self._scenes_known(t)
            if not NAME_RES[t].match(key):
                raise LookupError(f"There is no {t} with the name {key}.")
        else:
            if t == "boss" and self.exists() and not self.has_bosses():
                raise _old_for_bosses()
            try:
                key = int(key)
            except (TypeError, ValueError):
                raise LookupError(f"There is no {t} with the number {key}.")
        with self._open() as c:
            schema = self._schema_of(c)
            sql, p = self._select(t, schema)
            r = c.execute(f"{sql} WHERE {p}key = ?", (key,)).fetchone()
            if not r:
                raise LookupError(f"There is no {_NAMES[t]} {key} in the game catalogue.")
            item = self._item(t, r)
            out = {"type": t, "key": item["key"], "item": item}
            has = set(r.keys())
            if t == "memory":
                out["said"] = (json.loads(r["said"]) if r["said"] else []) if "said" in has and schema >= 4 else None
                out["about"] = (r["about"] or "") if "about" in has else ""
            elif t in ("scene", "cutscene"):
                out["said"] = json.loads(r["said"] or "[]")
                out["todo"] = [x for x in (r["todo"] or "").split("\n") if x]
                at = [r[k] for k in (("x", "y", "z") if t == "scene" else ("px", "py", "pz"))]
                out["position"] = at if at[0] is not None else None
                out["region"] = r["region"]
                for k in ("quest", "mission"):
                    s2, p2 = self._select(k, schema)
                    x = c.execute(f"{s2} WHERE {p2}key = ?", (r[k],)).fetchone() if r[k] else None
                    out[k] = self._item(k, x) if x else None
            elif t == "knowledge":
                out["texts"] = [x for x in ((r["description"] or "") if "description" in has else "").split("\n\n") if x]
            elif t == "quest":
                out.update(self._quest_missions(c, key, schema))
            elif t == "mission":
                out.update(self._mission_context(c, item, r, schema))
            elif t == "region":
                par = c.execute("SELECT en, name FROM regions WHERE key = ?", (r["parent"],)).fetchone() if r["parent"] else None
                out["partOf"] = (par["en"] or par["name"]) if par else ""
                out["insideTotal"] = c.execute("SELECT COUNT(*) FROM regions WHERE parent = ?", (key,)).fetchone()[0]
                out["inside"] = [dict(key=x["key"], label=x["en"] or x["name"], kind=REGION_KINDS.get(x["kind"], x["kind"]),
                                      town=bool(x["town"]))
                                 for x in c.execute("SELECT key, en, name, kind, town FROM regions WHERE parent = ? "
                                                    "ORDER BY town DESC, (en = ''), en, key LIMIT 12", (key,))]
            return out

    def _mission_rows(self, c, where, args, schema):
        sql, _ = self._select("mission", schema)
        order = "m.sort_in_quest, m.key" if schema >= 3 else "m.order_in_quest, m.key"
        return [self._item("mission", x) for x in c.execute(f"{sql} WHERE {where} ORDER BY {order}", args)]

    def _quest_missions(self, c, key, schema, most=150):
        """A quest's missions in the game's order, each with its steps: {missions, missionsTotal}."""
        rows = self._mission_rows(c, "m.quest = ?", (key,), schema)
        top, by = [], {}
        for m in rows:
            m["steps"] = []
            if m["step"] and m["parent"] in by:
                by[m["parent"]]["steps"].append(m)
            else:
                top.append(m)
                by[m["key"]] = m
        return {"missions": top[:most], "missionsTotal": len(top)}

    def _mission_context(self, c, item, r, schema):
        """Where a mission sits: its quest, its texts, its steps (a step: its mission and the steps around it), and
        the missions before and after it in its quest."""
        out = {"todo": item.get("todo", ""), "after": (r["after"] or "") if "after" in set(r.keys()) else "",
               "quest": None, "parent": None, "steps": [], "before": None, "next": None}
        if item["quest"] is not None:
            sql, _ = self._select("quest", schema)
            q = c.execute(f"{sql} WHERE x.key = ?", (item["quest"],)).fetchone()
            out["quest"] = self._item("quest", q) if q else None
        own = item
        if item["step"] and item["parent"] is not None:
            sql, _ = self._select("mission", schema)
            pr = c.execute(f"{sql} WHERE m.key = ?", (item["parent"],)).fetchone()
            if pr:
                own = self._item("mission", pr)
                out["parent"] = own
        steps = self._mission_rows(c, "m.parent = ?", (own["key"],), schema)
        steps.sort(key=lambda s: (s["stepIndex"] is None, s["stepIndex"] if s["stepIndex"] is not None else 0, s["key"]))
        for s in steps:
            s["current"] = s["key"] == item["key"]
        out["steps"] = steps
        if own["quest"] is not None:
            tops = [m for m in self._mission_rows(c, "m.quest = ? AND m.objective = 0", (own["quest"],), schema)]
            i = next((n for n, m in enumerate(tops) if m["key"] == own["key"]), None)
            if i is not None:
                out["before"] = tops[i - 1] if i > 0 else None
                out["next"] = tops[i + 1] if i + 1 < len(tops) else None
        return out

    def resolve(self, wanted):
        """{type: [keys]} -> {type: {key: item}}; unknown keys are left out."""
        with self._open() as c:
            return self._resolve(c, wanted)

    def _resolve(self, c, wanted):
        out = {}
        schema = self._schema_of(c)
        memories = self._table(c, "memories")
        for t, keys in (wanted or {}).items():
            if t not in TYPES:
                continue
            if (t == "memory" and not memories) or (t == "boss" and schema < 3) or schema < SCENE_SCHEMAS.get(t, 0):
                out[t] = {}
                continue
            ks = []
            for k in keys or []:
                if t in NAME_RES:
                    if isinstance(k, str) and NAME_RES[t].match(k):
                        ks.append(k)
                    continue
                if t == "boss" and isinstance(k, dict):
                    k = k.get("boss")
                try:
                    ks.append(int(k))
                except (TypeError, ValueError):
                    pass
            out[t] = {}
            sql, p = self._select(t, schema)
            for i in range(0, len(ks), 500):
                part = ks[i:i + 500]
                for r in c.execute(f"{sql} WHERE {p}key IN ({','.join('?' * len(part))})", part):
                    out[t][str(r["key"])] = self._item(t, r)
        return out

    def find_one(self, t, text):
        """A key from a name or number, for scripts: exact English name first, then the only match.
        Raises LookupError with the candidates when it is not clear. A Visione memory can also be given by its scene name."""
        if t == "memory" and isinstance(text, str) and MEMORY_RE.match(text.strip()):
            r = self.resolve({t: [text.strip()]})[t].get(text.strip())
            if not r:
                raise LookupError(f"There is no Visione memory with the scene name {text.strip()}.")
            return r
        if t in ("scene", "cutscene") and isinstance(text, str) and NAME_RES[t].match(text.strip()):
            r = self.resolve({t: [text.strip()]})[t].get(text.strip())
            if not r:
                raise LookupError(f"There is no {t} with the name {text.strip()}.")
            return r
        if t not in NAME_RES and (isinstance(text, int) or (isinstance(text, str) and text.strip().isdigit())):
            k = int(text)
            r = self.resolve({t: [k]})[t].get(str(k))
            if not r:
                raise LookupError(f"There is no {t} with the number {k}.")
            return r
        res = self.search(t, text, limit=50)
        exact = [i for i in res["items"] if (i["en"] or "").lower() == text.strip().lower()
                 or i["name"].lower() == text.strip().lower()]
        if t == "mission":
            exact = [i for i in exact if not i["objective"]] or exact
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            # several with the same English name: a main-story quest / the biggest place wins
            if t == "quest" and sum(1 for i in exact if i["storyOrder"]) == 1:
                return next(i for i in exact if i["storyOrder"])
            if t == "region":
                return exact[0]
            raise LookupError(f"Several {t}s are called '{text}': " +
                              "; ".join(f"{i['key']} ({i['detail']})" for i in exact[:8]) + ". Use the number.")
        if res["total"] == 1:
            return res["items"][0]
        if not res["total"]:
            raise LookupError(f"No {t} matches '{text}'.")
        raise LookupError(f"'{text}' matches {res['total']} {t}s, for example: " +
                          "; ".join(f"{i['label']} = {i['key']}" for i in res["items"][:8]) + ". Be more exact or use the number.")

    def towns(self):
        with self._open() as c:
            return [r[0] for r in c.execute("SELECT key FROM regions WHERE town = 1 ORDER BY key")]

    def warnings(self, conv):
        """Plain-language warnings about a conversation's rule that can be seen from the catalogue:
        keys that do not exist, places that are not regions, a story window that can never be open, bosses that cannot
        be told or that would have to be beaten and not beaten at once."""
        out = []
        if not self.exists():
            return out
        when = conv.get("when") or {}
        trigs = [("trigger", conv.get("trigger") or {})] + [
            (f"extraTriggers.{i}", t) for i, t in enumerate(conv.get("extraTriggers") or []) if isinstance(t, dict)
        ]
        lists = {
            "quest": [(p, "quests", t.get("quests")) for p, t in trigs] + [
                ("when", "questsDone", when.get("questsDone")),
                ("when", "questsNotDone", when.get("questsNotDone")),
                ("when", "questsActive", when.get("questsActive")),
            ],
            "mission": [(p, "missions", t.get("missions")) for p, t in trigs] + [
                ("when", "missionsDone", when.get("missionsDone")),
                ("when", "missionsNotDone", when.get("missionsNotDone")),
                ("when", "missionsActive", when.get("missionsActive")),
            ],
            "knowledge": [(p, "knowledge", t.get("knowledge")) for p, t in trigs] + [
                ("when", "knowledgeKnown", when.get("knowledgeKnown")),
                ("when", "knowledgeUnknown", when.get("knowledgeUnknown")),
            ],
            "region": [(p, "regions", t.get("regions")) for p, t in trigs] + [
                ("when", "inRegions", when.get("inRegions")),
                ("when", "notInRegions", when.get("notInRegions")),
            ],
            "memory": [(p, "memories", t.get("memories")) for p, t in trigs],
            "scene": [("when", "duringScenes", when.get("duringScenes"))],
            "cutscene": [(p, "cutscenes", t.get("cutscenes")) for p, t in trigs],
        }
        names = {"quest": "quest", "mission": "mission", "knowledge": "knowledge entry", "region": "place",
                 "memory": "Visione memory", "scene": "scene of the game", "cutscene": "cutscene of the game"}
        boss_lists = [
            (p, "bosses", t.get("bosses") if t.get("kind") == "boss_defeated" else None) for p, t in trigs
        ] + [
            ("when", "bossesBeaten", when.get("bossesBeaten")),
            ("when", "bossesNotBeaten", when.get("bossesNotBeaten")),
        ]
        wanted = {t: [k for _, _, ks in v for k in ks or []] for t, v in lists.items()}
        if any(ks for _, _, ks in boss_lists) and self.has_bosses():
            wanted["boss"] = [x.get("boss") for _, _, ks in boss_lists for x in ks or [] if isinstance(x, dict)]
        found = self.resolve(wanted)
        for t, v in lists.items():
            for part, field, ks in v:
                for k in ks or []:
                    if str(k) not in found[t]:
                        out.append({"field": f"{part}.{field}",
                                    "message": f"{k} is not a known {names[t]} (not in the game catalogue)."})
        done = [found["quest"].get(str(k)) for k in when.get("questsDone") or []]
        notdone = [found["quest"].get(str(k)) for k in when.get("questsNotDone") or []]
        for a in done:
            for b in notdone:
                if a and b and a["storyOrder"] and b["storyOrder"] and a["storyOrder"] >= b["storyOrder"]:
                    out.append({"field": "when.questsNotDone",
                                "message": f"'{b['label']}' (story #{b['storyOrder']}) comes before '{a['label']}' "
                                           f"(story #{a['storyOrder']}) in the main story, so this window may never be open."})
        scenes = [found["scene"].get(str(k)) for k in when.get("duringScenes") or []]
        if scenes and all(s and s["kind"] == "cutscene" for s in scenes) and when.get("combat") == "fighting":
            out.append({"field": "when.duringScenes", "message": "There is no fight in " + ("this scene" if len(scenes) == 1 else "these scenes")
                                                                 + ", but “fighting” is asked for too, so this may never play."})
        if "boss" in found:
            out += _boss_warnings(boss_lists, found["boss"], when)
        return out


def _boss_warnings(boss_lists, bosses, when):
    """Warnings about picked bosses: unknown, without a record in the game, a fight it does not have, and a boss that
    would have to be beaten and not beaten yet at once (directly, or through the quest steps of the story window)."""
    out = []
    marks = {"bossesBeaten": [], "bossesNotBeaten": []}
    for part, field, ks in boss_lists:
        for x in ks or []:
            if not isinstance(x, dict):
                continue
            b = bosses.get(str(x.get("boss")))
            where = f"{part}.{field}"
            if not b:
                out.append({"field": where, "message": f"{x.get('boss')} is not a known boss (not in the game catalogue)."})
                continue
            if not b["canPick"]:
                out.append({"field": where, "message": f"“{b['label']}”: the game keeps no record of beating this boss, "
                                                       "so this can never be checked. Take it out."})
                continue
            f = x.get("fight") or (b["fights"][0]["value"] if b["fights"] else "")
            opt = next((o for o in b["fights"] if o["value"] == f), None)
            if not opt:
                out.append({"field": where, "message": f"“{b['label']}” has no fight called “{f}”. Pick it again."})
                continue
            if field in marks:
                marks[field].append((b, opt))
    done_keys = {("m", k) for k in when.get("missionsDone") or []} | {("q", k) for k in when.get("questsDone") or []}
    notdone_keys = {("m", k) for k in when.get("missionsNotDone") or []} | {("q", k) for k in when.get("questsNotDone") or []}
    keys = lambda o: {("m", k) for k in o["missions"]} | {("q", k) for k in o["quests"]}
    for b, o in marks["bossesBeaten"]:
        notdone = set(notdone_keys)
        for b2, o2 in marks["bossesNotBeaten"]:
            notdone |= keys(o2)
        if keys(o) & notdone:
            out.append({"field": "when.bossesBeaten", "message": f"“{b['label']}” would have to be beaten and not beaten "
                                                                  "yet at the same time, so this can never play."})
    for b, o in marks["bossesNotBeaten"]:
        if keys(o) & done_keys:
            out.append({"field": "when.bossesNotBeaten", "message": f"“{b['label']}” would have to be beaten and not "
                                                                     "beaten yet at the same time, so this can never play."})
    return out


def _old_for_bosses():
    return NoCatalog("The game catalogue was built before bosses and the kinds of quest were added to it. Build it again "
                     "(Settings, 'Build the catalogue'; restarting the web tool does it too).")


def _old_for_scenes():
    return NoCatalog("The game catalogue was built before the game's scenes were added to it. Build it again "
                     "(Settings, 'Build the catalogue'; restarting the web tool does it too).")


# From which catalogue on it has these
SCENE_SCHEMAS = {"scene": 6, "cutscene": 7}


def _join(*parts):
    return " · ".join(p for p in parts if p)


_NAMES = {"quest": "quest", "mission": "mission", "knowledge": "knowledge entry", "region": "place",
          "memory": "Visione memory", "boss": "boss", "scene": "scene", "cutscene": "cutscene"}


def _said_match(said_json, words):
    """The first line said in a memory that has all the words (else any of them): {who, text}, or None."""
    try:
        said = json.loads(said_json or "[]")
    except ValueError:
        return None
    low = [(x, f"{x.get('who', '')}: {x.get('text', '')}".lower()) for x in said if isinstance(x, dict)]
    for test in (all, any):
        for x, s in low:
            if test(w in s for w in words):
                return x
    return None


def _no_catalog():
    return NoCatalog("The game catalogue (quests, places, knowledge, Visione memories, bosses) is not built yet. "
                     "Press 'Build the catalogue' in Settings, or run build_catalog.bat.")
