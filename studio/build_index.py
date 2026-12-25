"""Build the Crimson Dialogue Studio line database from the game files.

    python build_index.py                 (uses the game folder from data/settings.json)
    python build_index.py --game "<the game folder>" --out data/studio.db

Re-run after every game patch. It reads the archive lists (.pamt) directly, so it never needs any
other index. Stop the studio first (Windows cannot replace a database file that is open).
"""
import argparse
import collections
import json
import os
import re
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamefiles as gf  # noqa: E402

SCHEMA_VERSION = 1

# voice folder under sound/windows -> (code, plain name)
VOICE_LANGS = {
    "english(us)": ("en", "English"), "korean": ("ko", "Korean"),
    "chinese(prc)": ("zh", "Chinese (simplified)"), "french": ("fr", "French"),
    "german": ("de", "German"), "japanese": ("ja", "Japanese"),
    "portuguese(br)": ("pt", "Portuguese (Brazil)"), "spanish(es)": ("es", "Spanish (Spain)"),
}
TEXT_LANGS = {
    "eng": "English", "kor": "Korean", "jpn": "Japanese", "rus": "Russian", "tur": "Turkish",
    "spa-es": "Spanish (Spain)", "spa-mx": "Spanish (Latin America)", "fre": "French",
    "ger": "German", "ita": "Italian", "pol": "Polish", "por-br": "Portuguese (Brazil)",
    "zho-tw": "Chinese (traditional)", "zho-cn": "Chinese (simplified)", "ara": "Arabic",
}
# text table -> plain name of that kind of line
CATEGORIES = {
    "aidialog": "Everyday remark",
    "questdialog": "Quest dialogue",
    "sequencer": "Cutscene",
    "stageclosedialog": "End-of-fight line",
    "narrationdialog": "Narration",
    "": "No subtitle found",
}
# the playable characters: voice -> name used in the plugin bridge, name shown to the user
MAIN = {"unique_kliff": ("Kliff", "Kliff"), "unique_oongka": ("Oongka", "Oongka"),
        "unique_damian": ("Damian", "Damiane")}

VOICE_DIR = "sound/windows/"
SKIP_VOICE_FOLDERS = {"media"}  # numbered sound effects and music, not spoken lines
TEXT_DIR = "gamedata/stringtable/binary__/"
STATIC_DIR = "gamedata/binarystaticinfo__/bin/"


# ---------------------------------------------------------------- small pure helpers (unit tested)

def split_words(name: str) -> str:
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.replace("_", " "))
    return re.sub(r"\s+", " ", s).strip()


KIND_WORDS = {"BattleIng": "InBattle", "ISee": "I_See", "WhatARelief": "What_A_Relief", "Dlc": "DLC",
              "CheerUpEND": "CheerUp_End", "rockpapersci": "rock_paper_scissors"}


def kind_label(name: str) -> str:
    for a, b in KIND_WORDS.items():
        name = name.replace(a, b)
    s = split_words(name)
    s = s[:1].upper() + s[1:].lower() if s else name
    return re.sub(r"\bdlc\b", "expansion", s).replace(" i see", " I see")


def speaker_info(raw: str):
    """dialogvoiceinfo record name -> (label, group). group: main / named / people / other."""
    low = raw.lower()
    if low in MAIN:
        return MAIN[low][1], "main"
    if low.startswith("unique_"):
        return split_words(raw[7:]), "named"
    m = re.match(r"^N[A-Z]([MW])_(.+)$", raw, re.I)
    if m:
        who = "man" if m.group(1).upper() == "M" else "woman"
        s = split_words(m.group(2))
        return f"{s[:1].upper()}{s[1:].lower()} ({who})", "people"
    if not raw:
        return "Unknown speaker", "other"
    s = split_words(raw)
    return s[:1].upper() + s[1:], "other"


def split_file_name(name: str, voices: set, text_keys) -> tuple:
    """'unique_kliff_questdialog_quest_05158' -> ('unique_kliff', 'questdialog_quest_05158').
    Prefers the split whose remainder is a known text key, then the longest known voice."""
    parts = name.split("_")
    cands = [i for i in range(1, len(parts)) if "_".join(parts[:i]) in voices]
    if name.startswith("_"):
        cands.insert(0, 1)  # empty voice name
    for i in sorted(cands, reverse=True):
        if "_".join(parts[i:]) in text_keys:
            return "_".join(parts[:i]), "_".join(parts[i:])
    if cands:
        i = max(cands)
        return "_".join(parts[:i]), "_".join(parts[i:])
    for i in range(1, len(parts)):  # unknown voice: find a known key at the end
        if "_".join(parts[i:]) in text_keys:
            return "_".join(parts[:i]), "_".join(parts[i:])
    return "", name


def scene_of(key: str) -> str:
    """Group cutscene / quest lines by the scene name inside their key.
    'splithorn_boss_0200_player_00002' -> 'splithorn_boss_0200'
    'kliffstory_1500_dlc_npc_00_00056' -> 'kliffstory_1500_dlc'
    'questdialog_quest_05158' -> 'questdialog_quest'"""
    s = re.sub(r"_\d+$", "", key)
    s2 = re.sub(r"_(npc|player|enemy|enemytarget\d*|boss|closedialog)(_\d+)?$", "", s)
    return s2 or s


def table_base(table: str) -> str:
    return table.split(".")[0]


# ---------------------------------------------------------------- game access

class GameSource:
    def __init__(self, game: str, log=print):
        self.game = game
        self.log = log
        self._static = {}

    def entries(self):
        out = []
        for rel, group, dlc in gf.group_folders(self.game):
            try:
                ents = gf.read_pamt(os.path.join(self.game, *rel.split("/")), group)
            except Exception as ex:  # a broken or unknown archive list: skip, but say so
                self.log(f"  ! could not read {rel}/0.pamt: {ex}")
                continue
            for e in ents:
                p = e["path"]
                if (p.startswith(VOICE_DIR) and e["ext"] == ".wem") or \
                        (p.startswith(TEXT_DIR) and e["ext"] == ".paloc") or p.startswith(STATIC_DIR):
                    e["rel"] = rel
                    e["dlc"] = dlc
                    out.append(e)
        return out

    def text_records(self, e):
        return gf.paloc_decode(gf.read(e))

    def static(self, ents, name):
        hs = [e for e in ents if e["path"] == STATIC_DIR + name]
        h = [e for e in hs if e["ext"] == ".staticinfoheader"]
        b = [e for e in hs if e["ext"] == ".staticinfobody"]
        if not h or not b:
            return []
        return gf.static_table(gf.read(h[0]), gf.read(b[0]))

    def wem_heads(self, ents, size=256):
        """Read the first bytes of many voice files, in file order per archive."""
        out = {}
        by = collections.defaultdict(list)
        for i, e in enumerate(ents):
            by[os.path.join(e["dir"], f"{e['paz']}.paz")].append((e["offset"], i, e))
        for path, lst in by.items():
            lst.sort()
            with open(path, "rb") as f:
                for off, i, e in lst:
                    f.seek(off)
                    out[i] = f.read(min(size, e["csize"]))
        return out


# ---------------------------------------------------------------- build

def build(source, out_path, log=print, all_text_langs=True):
    t0 = time.time()
    ents = source.entries()
    log(f"archive entries of interest: {len(ents)} ({time.time() - t0:.1f}s)")

    # --- text tables
    tables = collections.defaultdict(dict)  # lang -> table -> entry (dlc after base)
    for e in sorted((e for e in ents if e["ext"] == ".paloc"), key=lambda e: e["dlc"]):
        rest = e["path"][len(TEXT_DIR):].split("/")
        if len(rest) == 2:
            tables[rest[0]][rest[1]] = e
    if "eng" not in tables:
        raise SystemExit("No English text tables found. Is the game folder right?")
    eng, key_table = {}, {}
    for tname, e in tables["eng"].items():
        for _tag, k, x in source.text_records(e):
            if k not in eng:
                eng[k] = x
                key_table[k] = tname
    log(f"English text entries: {len(eng)} in {len(tables['eng'])} tables")

    # --- speakers
    voice_raw = {}
    for nm in ("dialogvoiceinfo", "dialogvoiceinfo.dlc_01"):
        for _k, rec in source.static(ents, nm):
            raw, _p = gf.record_name(rec)
            voice_raw.setdefault(raw.lower(), raw)
    voices = set(voice_raw)
    log(f"speakers (voices) in the game: {len(voices)}")

    # --- voice files
    wems = [e for e in ents if e["ext"] == ".wem"
            and e["path"][len(VOICE_DIR):].split("/")[0] not in SKIP_VOICE_FOLDERS]
    files = {}  # (voice, key) -> {lang code: entry}
    lang_count = collections.Counter()
    folder_langs = {}
    for e in sorted(wems, key=lambda e: e["dlc"]):  # DLC copies win
        rest = e["path"][len(VOICE_DIR):].split("/")
        if len(rest) != 2:
            continue
        folder, name = rest
        if folder in SKIP_VOICE_FOLDERS:
            continue
        code = VOICE_LANGS.get(folder, (folder, folder))[0]
        folder_langs[code] = VOICE_LANGS.get(folder, (folder, folder))[1]
        voice, key = split_file_name(name, voices, eng)
        files.setdefault((voice, key), {})[code] = e
        lang_count[code] += 1
    log(f"voice files: {len(wems)}; distinct lines (speaker + text key): {len(files)}")

    # --- kinds of line and the lists that hold everyday remarks
    kinds = {}
    for nm in ("aidialogtypeinfo", "aidialogtypeinfo.dlc_01"):
        for k, rec in source.static(ents, nm):
            kinds.setdefault(k, gf.record_name(rec)[0])
    hashes = {gf.hashlittle(k.encode(), gf.LINE_HASH_SEED): k
              for k, t in key_table.items() if table_base(t) == "aidialog"}
    line_lists = collections.defaultdict(set)  # text key -> {(kind, list name)}
    nlists = 0
    for nm in ("aidialogstringinfo", "aidialogstringinfo.dlc_01"):
        for _k, rec in source.static(ents, nm):
            lname, kind, keys = gf.line_list(rec, hashes)
            nlists += 1
            for k in keys:
                line_lists[k].add((kind if kind in kinds else 0, lname))
    log(f"kinds of line: {len(kinds)}; line lists: {nlists}; text keys in lists: {len(line_lists)}")

    # --- durations: read the header of the English file (else any language)
    pref = ["en"] + sorted(c for c in lang_count if c != "en")
    pick = []
    for vk, langs in files.items():
        code = next(c for c in pref if c in langs)
        pick.append(langs[code])
    heads = source.wem_heads(pick)
    durs, bad_head, channels = {}, 0, collections.Counter()
    for i, vk in enumerate(files):
        info = gf.wem_info(heads.get(i, b""))
        if info:
            durs[vk] = info["ms"]
            channels[info["channels"]] += 1
        else:
            bad_head += 1
    log(f"durations read: {len(durs)} (unreadable headers: {bad_head})")

    # --- other text languages, only for keys that are voiced
    voiced_keys = {k for _v, k in files if k in eng}
    voiced_tables = {key_table[k] for k in voiced_keys}
    other = {}
    if all_text_langs:
        for lang in sorted(tables):
            if lang == "eng":
                continue
            d = {}
            for tname in voiced_tables:
                e = tables[lang].get(tname)
                if e is None:
                    continue
                for _tag, k, x in source.text_records(e):
                    if k in voiced_keys and k not in d:
                        d[k] = x
            other[lang] = d
        log(f"other text languages: {', '.join(f'{l} {len(d)}' for l, d in other.items())}")

    # --- write
    tmp = out_path + ".new"
    if os.path.exists(tmp):
        os.remove(tmp)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO kinds(key, name, label) VALUES (?,?,?)",
                   [(k, n, kind_label(n)) for k, n in kinds.items()] + [(0, "", "No kind")])
    spk = {}
    for (voice, key) in files:
        if voice not in spk:
            raw = voice_raw.get(voice, voice)
            label, group = speaker_info(raw)
            spk[voice] = (voice, raw, label, group, MAIN.get(voice, ("", ""))[0])
    db.executemany("INSERT INTO speakers(voice, raw, label, grp, bridge) VALUES (?,?,?,?,?)",
                   spk.values())
    line_rows, audio_rows, kind_rows = [], [], []
    matched = unmatched = 0
    per_lang_matched = collections.Counter()
    for i, ((voice, key), langs) in enumerate(sorted(files.items())):
        lid = i + 1
        text = eng.get(key)
        tname = key_table.get(key, "")
        base = table_base(tname)
        if text is None:
            unmatched += 1
        else:
            matched += 1
            for c in langs:
                per_lang_matched[c] += 1
        lists = sorted(line_lists.get(key, ()))
        scene = lists[0][1] if lists else scene_of(key)
        dlc = int(any(e["dlc"] for e in langs.values()) or tname.endswith(".dlc_01"))
        line_rows.append((lid, voice, key, spk[voice][2], text or "", base, tname,
                          CATEGORIES.get(base, split_words(base) or "Other"), scene, dlc,
                          durs.get((voice, key), 0), "," + ",".join(sorted(langs)) + ","))
        for c, e in langs.items():
            audio_rows.append((lid, c, e["rel"], e["paz"], e["offset"], e["csize"]))
        for kind, lname in lists:
            kind_rows.append((lid, kind, lname))
    db.executemany("INSERT INTO lines(id, voice, key, speaker, text, source, tbl, category, scene,"
                   " dlc, dur_ms, langs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", line_rows)
    db.executemany("INSERT INTO audio(line_id, lang, dir, paz, offset, size) VALUES (?,?,?,?,?,?)",
                   audio_rows)
    db.executemany("INSERT INTO line_kinds(line_id, kind, list) VALUES (?,?,?)", kind_rows)
    db.executemany("INSERT INTO texts(key, lang, text) VALUES (?,?,?)",
                   [(k, lang, x) for lang, d in other.items() for k, x in d.items()])
    db.execute("INSERT INTO lines_fts(rowid, text, speaker, key) SELECT id, text, speaker, key FROM lines")
    db.execute("UPDATE kinds SET lines = (SELECT COUNT(*) FROM line_kinds WHERE kind = kinds.key)")
    db.execute("UPDATE speakers SET lines = (SELECT COUNT(*) FROM lines WHERE voice = speakers.voice)")
    stats = {
        "builtAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "game": getattr(source, "game", ""),
        "schema": SCHEMA_VERSION,
        "voiceFiles": len(wems),
        "lines": len(line_rows),
        "matched": matched,
        "unmatched": unmatched,
        "filesPerLanguage": dict(lang_count),
        "linesWithTextPerLanguage": dict(per_lang_matched),
        "voiceLanguages": folder_langs,
        "textLanguages": {l: TEXT_LANGS.get(l, l) for l in sorted(tables)},
        "textLanguagesStored": ["eng"] + sorted(other),
        "speakers": len(spk),
        "kinds": len(kinds),
        "lineLists": nlists,
        "durationsMissing": bad_head,
        "channelsOfMeasuredFiles": dict(channels),
        "tablesWithVoicedText": dict(collections.Counter(l[6] for l in line_rows if l[4])),
        "seconds": round(time.time() - t0, 1),
    }
    db.execute("INSERT INTO meta(k, v) VALUES ('stats', ?)", (json.dumps(stats),))
    db.commit()
    db.execute("VACUUM")
    db.close()
    try:
        os.replace(tmp, out_path)
    except PermissionError:
        raise SystemExit(f"Could not replace {out_path}: it is in use. Stop the studio and run again "
                         f"(the new database is ready in {tmp}).")
    return stats


SCHEMA = """
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE kinds(key INTEGER PRIMARY KEY, name TEXT, label TEXT, lines INTEGER DEFAULT 0);
CREATE TABLE speakers(voice TEXT PRIMARY KEY, raw TEXT, label TEXT, grp TEXT, bridge TEXT,
                      lines INTEGER DEFAULT 0);
CREATE TABLE lines(id INTEGER PRIMARY KEY, voice TEXT, key TEXT, speaker TEXT, text TEXT,
                   source TEXT, tbl TEXT, category TEXT, scene TEXT, dlc INTEGER, dur_ms INTEGER,
                   langs TEXT, UNIQUE(voice, key));
CREATE INDEX lines_key ON lines(key);
CREATE INDEX lines_scene ON lines(scene);
CREATE INDEX lines_source ON lines(source);
CREATE TABLE audio(line_id INTEGER, lang TEXT, dir TEXT, paz INTEGER, offset INTEGER, size INTEGER,
                   PRIMARY KEY(line_id, lang)) WITHOUT ROWID;
CREATE TABLE line_kinds(line_id INTEGER, kind INTEGER, list TEXT);
CREATE INDEX line_kinds_line ON line_kinds(line_id);
CREATE INDEX line_kinds_kind ON line_kinds(kind);
CREATE TABLE texts(key TEXT, lang TEXT, text TEXT, PRIMARY KEY(key, lang)) WITHOUT ROWID;
CREATE VIRTUAL TABLE lines_fts USING fts5(text, speaker, key, tokenize='unicode61 remove_diacritics 2',
                                          prefix='2 3');
"""


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", help="Crimson Desert folder (default: from settings)")
    ap.add_argument("--out", default=os.path.join(HERE, "data", "studio.db"))
    ap.add_argument("--english-only", action="store_true", help="skip the other 14 text languages")
    a = ap.parse_args()
    game = a.game
    if not game:
        import settings
        game = settings.load(os.path.join(HERE, "data"))["gameDir"]
    if not os.path.isdir(game):
        raise SystemExit(f"Game folder not found: {game}")
    print(f"Reading {game}")
    st = build(GameSource(game), a.out, all_text_langs=not a.english_only)
    print()
    print(f"Lines: {st['lines']}  with text: {st['matched']}  without text: {st['unmatched']}")
    print("Voice files per language:", st["filesPerLanguage"])
    print("Lines with text per voice language:", st["linesWithTextPerLanguage"])
    print("Tables holding voiced text:", st["tablesWithVoicedText"])
    print("Recordings by channel count (one file per line measured):", st["channelsOfMeasuredFiles"])
    print(f"Speakers: {st['speakers']}  kinds of line: {st['kinds']}  line lists: {st['lineLists']}")
    print(f"Done in {st['seconds']}s -> {a.out}")


if __name__ == "__main__":
    main()
