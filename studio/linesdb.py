"""Read-only queries over the line database built by build_index.py.

Lines of the paid expansion "Charting the Unknown" (CONTRACT.md 6p): the one definition is the index's own column
lines.dlc (1 when the line's voice file exists only in the expansion's folder, or its English subtitle only in the
expansion's text table). Players who do not own the expansion do not hear such a line. A key name with "_dlc_" in it
says nothing (many base-game lines have one). Everything in the studio asks needs_expansion() / expansion_keys() or
filters on that column (search(base_only=True)); nothing else decides it."""
import json
import os
import re
import sqlite3
import threading


class NoDatabase(Exception):
    pass


GROUP_ORDER = "CASE s.grp WHEN 'main' THEN 0 WHEN 'named' THEN 1 WHEN 'people' THEN 2 ELSE 3 END"
SORTS = {
    "relevance": None,  # filled in when there is a text query
    "speaker": f"{GROUP_ORDER}, l.speaker, l.key",
    "scene": "l.scene, l.key, l.voice",
    "shortest": "l.dur_ms, l.id",
    "longest": "l.dur_ms DESC, l.id",
    "id": "l.voice, l.key",
}


def fts_query(q: str) -> str:
    """Turn what the user typed into an FTS5 query: every word must appear, each word may be the
    start of a longer word; ids with underscores become a phrase. Quoted text stays a phrase."""
    parts = []
    for m in re.finditer(r'"([^"]*)"|(\S+)', q):
        if m.group(1) is not None:
            words = re.findall(r"\w+", m.group(1))
            if words:
                parts.append('"' + " ".join(words) + '"')
            continue
        words = re.findall(r"\w+", m.group(2))
        if not words:
            continue
        if len(words) == 1:
            parts.append(f'"{words[0]}"*')
        else:
            parts.append('"' + " ".join(words) + '"*')
    return " AND ".join(parts)


class LinesDB:
    def __init__(self, path):
        self.path = path
        self._local = threading.local()
        self._meta = None
        self._mtime = None
        self._exp = None            # (mtime, frozenset of (voice, key) that need the expansion)
        self._remarks = None        # (mtime, what each type of remark holds)
        self._all = []
        self._all_lock = threading.Lock()

    def conn(self):
        if not os.path.exists(self.path):
            raise NoDatabase("No line database yet. Run rebuild_index.bat (takes about a minute).")
        mtime = os.path.getmtime(self.path)
        c = getattr(self._local, "c", None)
        if c is None or getattr(self._local, "mtime", None) != mtime:
            if c is not None:
                c.close()
            uri = "file:" + self.path.replace("\\", "/") + "?mode=ro"
            c = sqlite3.connect(uri, uri=True, check_same_thread=False)
            c.row_factory = sqlite3.Row
            with self._all_lock:
                self._all.append(c)
            self._local.c, self._local.mtime = c, mtime
        if self._mtime != mtime:
            self._meta, self._mtime = None, mtime
        return c

    # ------------------------------------------------------------ the expansion (CONTRACT.md 6p)
    def expansion_keys(self):
        """frozenset of (voice, key) of every line that needs the expansion (lines.dlc = 1), read once per build of the
        index (about ten thousand pairs, a few milliseconds)."""
        c = self.conn()
        mtime = os.path.getmtime(self.path)
        hit = self._exp
        if hit is None or hit[0] != mtime:
            hit = (mtime, frozenset((r[0], r[1]) for r in c.execute("SELECT voice, key FROM lines WHERE dlc = 1")))
            self._exp = hit
        return hit[1]

    def needs_expansion(self, voice, key, speaker=None):
        """True when the game line `key` in `voice` is only in the expansion "Charting the Unknown": players without it
        will not hear it (or not see its subtitle). False for any other line, also one the index does not know. A step
        that names no voice is looked up by its speaker (Kliff, Oongka, Damian), as the studio plays it."""
        voice, key = str(voice or ""), str(key or "")
        if not voice and speaker:
            d = self.find_for_speaker(speaker, key)
            voice = d["voice"] if d else ""
        return (voice, key) in self.expansion_keys()

    # ------------------------------------------------------------ types of remarks (CONTRACT.md 6s)
    def remark_types(self, options):
        """What the types of "When someone says something" hold, for the pop-up on their buttons: {value: {"examples": up to 4
        texts, "lines": how many different texts of the game itself, "expansion": how many more with the expansion}}. The
        examples are the ones the type names (its "examples", line ids); when the game no longer has them, others of that
        type. Lines that need the expansion are examples only for a type that has no others. Read once per build of the
        index (about 0.1 s)."""
        c = self.conn()
        mtime = os.path.getmtime(self.path)
        if self._remarks is not None and self._remarks[0] == mtime:
            return self._remarks[1]
        out = {}
        for o in options:
            base, extra = {}, {}        # text -> line id
            if o.get("story"):          # no beginning of a line id tells these: only its own examples, and no count
                some = [self.find_key(k) for k in o.get("examples", [])]
                out[o["value"]] = dict(examples=[d["text"] for d in some if d and d["text"]][:4], lines=0, expansion=0)
                continue
            for stem in o.get("stems", []):
                for r in c.execute("SELECT key, text, dlc FROM lines WHERE key >= ? AND key < ? ORDER BY key", (stem + "_", stem + "`")):
                    if r["text"] and r["key"][len(stem) + 1:].isdigit():
                        (extra if r["dlc"] else base).setdefault(r["text"], r["key"])
            pool = base or extra
            text = {k: t for t, k in pool.items()}
            some = [text[k] for k in o.get("examples", []) if k in text]
            some += [t for t in pool if 12 <= len(t) <= 60 and t not in some][:max(0, 4 - len(some))]
            out[o["value"]] = dict(examples=some[:4], lines=len(base), expansion=sum(1 for t in extra if t not in base))
        self._remarks = (mtime, out)
        return out

    def said_kinds(self, voices):
        """What these voices say, told by the game's line ids: ({beginning of the id: how many lines}, {every id}). Like the
        plugin (heard.inc FileIsVoice) "unique_bastier" is also "unique_bastier_awakening", but "soldier_1" is not "soldier_1_2"."""
        c, kinds, keys = self.conn(), {}, set()
        every = [r[0] for r in c.execute("SELECT voice FROM speakers") if r[0]]
        for v in sorted({x for v in voices for x in every if x == v or x.startswith(v + "_") and not x[len(v) + 1:len(v) + 2].isdigit()}):
            for (key,) in c.execute("SELECT key FROM lines WHERE voice = ?", (v,)):
                stem, _, number = key.rpartition("_")
                stem = stem if number.isdigit() else key
                kinds[stem] = kinds.get(stem, 0) + 1
                keys.add(key)
        return kinds, keys

    def close(self):
        """Close every connection opened by any thread (handler threads keep their own)."""
        with self._all_lock:
            for c in self._all:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
            self._all = []
        self._local = threading.local()

    # ------------------------------------------------------------ overview
    def meta(self):
        c = self.conn()
        if self._meta is not None:
            return self._meta
        stats = json.loads(c.execute("SELECT v FROM meta WHERE k='stats'").fetchone()[0])
        kinds = [dict(key=r["key"], name=r["name"], label=r["label"], lines=r["lines"])
                 for r in c.execute("SELECT * FROM kinds WHERE lines > 0 AND key != 0 ORDER BY label")]
        speakers = [dict(voice=r["voice"], raw=r["raw"], label=r["label"], group=r["grp"],
                         bridge=r["bridge"], lines=r["lines"])
                    for r in c.execute(f"SELECT * FROM speakers s ORDER BY {GROUP_ORDER}, s.label")]
        cats = [dict(source=r[0], label=r[1], lines=r[2]) for r in c.execute(
            "SELECT source, category, COUNT(*) FROM lines GROUP BY source ORDER BY 3 DESC")]
        main_kinds = {}
        for r in c.execute(
                "SELECT s.bridge, k.key, k.label, k.name, COUNT(*) n FROM lines l "
                "JOIN speakers s ON s.voice = l.voice JOIN line_kinds lk ON lk.line_id = l.id "
                "JOIN kinds k ON k.key = lk.kind WHERE s.bridge != '' AND k.key != 0 "
                "GROUP BY s.bridge, k.key ORDER BY k.label"):
            main_kinds.setdefault(r["bridge"], []).append(
                dict(key=r["key"], label=r["label"], name=r["name"], lines=r["n"]))
        self._meta = dict(stats=stats, kinds=kinds, speakers=speakers, categories=cats,
                          mainKinds=main_kinds)
        return self._meta

    def scenes(self, q="", limit=30):
        c = self.conn()
        q = (q or "").strip().lower()
        rows = c.execute("SELECT scene, COUNT(*) n FROM lines WHERE scene LIKE ? ESCAPE '\\' "
                         "GROUP BY scene ORDER BY (scene LIKE ? ESCAPE '\\') DESC, n DESC LIMIT ?",
                         (f"%{_like(q)}%", f"{_like(q)}%", int(limit))).fetchall()
        return [dict(scene=r[0], lines=r[1]) for r in rows]

    # ------------------------------------------------------------ search
    def search(self, q="", voice=None, group=None, kind=None, scene=None, source=None,
               lang=None, has_text=None, sort=None, offset=0, limit=100, base_only=False):
        """`base_only`: leave out the lines that need the expansion (lines.dlc = 1), so the total and the pages count
        only what every player hears."""
        c = self.conn()
        where, args, joins = [], [], ["JOIN speakers s ON s.voice = l.voice"]
        fq = fts_query(q or "")
        if base_only:
            where.append("l.dlc = 0")
        if voice:
            vs = [v for v in str(voice).split(",") if v != "*"]
            if vs:
                where.append(f"l.voice IN ({','.join('?' * len(vs))})")
                args += vs
        if group:
            where.append("s.grp = ?")
            args.append(group)
        if kind not in (None, ""):
            where.append("EXISTS (SELECT 1 FROM line_kinds lk WHERE lk.line_id = l.id AND lk.kind = ?)")
            args.append(int(kind))
        if scene:
            where.append("l.scene = ?")
            args.append(scene)
        if source:
            where.append("l.source = ?")
            args.append(source)
        if lang:
            where.append("l.langs LIKE ?")
            args.append(f"%,{lang},%")
        if has_text in (True, "1", "true", 1):
            where.append("l.text != ''")
        elif has_text in (False, "0", "false", 0):
            where.append("l.text = ''")
        head = ""
        if fq and where:
            # words and another filter (a speaker, a kind, a scene…): the text match runs once, and the other filters go
            # through what it found. Left to itself SQLite went through every line of the speaker and ran the whole match
            # again for each one: "a line of its own" with one speaker took 8 seconds (web tool 0.4.0). Same lines, same
            # order.
            head = "WITH f AS MATERIALIZED (SELECT rowid AS rid, rank FROM lines_fts WHERE lines_fts MATCH ?) "
            joins.append("JOIN f ON f.rid = l.id")
            args = [fq] + args
        elif fq:
            joins.append("JOIN lines_fts f ON f.rowid = l.id")
            where.append("lines_fts MATCH ?")
            args.append(fq)
        w = ("WHERE " + " AND ".join(where)) if where else ""
        j = " ".join(joins)
        total = c.execute(f"{head}SELECT COUNT(*) FROM lines l {j} {w}", args).fetchone()[0]
        sort = sort if sort in SORTS else ("relevance" if fq else "speaker")
        order = SORTS[sort] or ("f.rank" if fq else SORTS["speaker"])
        if sort == "relevance" and not fq:
            order = SORTS["speaker"]
        limit = max(1, min(int(limit), 500))
        rows = c.execute(f"{head}SELECT l.*, s.grp, s.bridge FROM lines l {j} {w} ORDER BY {order} "
                         f"LIMIT ? OFFSET ?", args + [limit, max(0, int(offset))]).fetchall()
        return dict(total=total, offset=int(offset), items=self._items(rows))

    def _items(self, rows):
        c = self.conn()
        ids = [r["id"] for r in rows]
        kinds = {}
        if ids:
            for r in c.execute(
                    f"SELECT lk.line_id, lk.kind, lk.list, k.label, k.name FROM line_kinds lk "
                    f"LEFT JOIN kinds k ON k.key = lk.kind WHERE lk.line_id IN ({','.join('?' * len(ids))})",
                    ids):
                kinds.setdefault(r[0], []).append(dict(key=r[1], list=r[2], label=r[3] or "No kind",
                                                       name=r[4] or ""))
        return [line_dict(r, kinds.get(r["id"], [])) for r in rows]

    def line(self, line_id):
        c = self.conn()
        r = c.execute("SELECT l.*, s.grp, s.bridge FROM lines l JOIN speakers s ON s.voice = l.voice "
                      "WHERE l.id = ?", (int(line_id),)).fetchone()
        if not r:
            return None
        d = self._items([r])[0]
        d["texts"] = {"eng": r["text"]} if r["text"] else {}
        for t in c.execute("SELECT lang, text FROM texts WHERE key = ?", (r["key"],)):
            d["texts"][t[0]] = t[1]
        d["sameText"] = [dict(id=x[0], voice=x[1], speaker=x[2]) for x in c.execute(
            "SELECT id, voice, speaker FROM lines WHERE key = ? AND id != ? ORDER BY speaker LIMIT 50",
            (r["key"], r["id"]))]
        return d

    def find(self, voice, key):
        c = self.conn()
        r = c.execute("SELECT l.*, s.grp, s.bridge FROM lines l JOIN speakers s ON s.voice = l.voice "
                      "WHERE l.voice = ? AND l.key = ?", (voice, key)).fetchone()
        return self._items([r])[0] if r else None

    def find_key(self, key):
        """A line by its id alone: the words are the same whoever says it."""
        r = self.conn().execute("SELECT l.*, s.grp, s.bridge FROM lines l JOIN speakers s ON s.voice = l.voice "
                                "WHERE l.key = ? ORDER BY l.id LIMIT 1", (key,)).fetchone()
        return self._items([r])[0] if r else None

    def find_for_speaker(self, bridge_name, key):
        """Find the line a playable character says for a text key."""
        c = self.conn()
        r = c.execute("SELECT l.*, s.grp, s.bridge FROM lines l JOIN speakers s ON s.voice = l.voice "
                      "WHERE s.bridge = ? AND l.key = ?", (bridge_name, key)).fetchone()
        return self._items([r])[0] if r else None

    def audio(self, line_id, lang):
        c = self.conn()
        r = c.execute("SELECT * FROM audio WHERE line_id = ? AND lang = ?", (int(line_id), lang)).fetchone()
        return dict(r) if r else None


def _like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def line_dict(r, kinds):
    return dict(
        id=r["id"], voice=r["voice"], key=r["key"], speaker=r["speaker"], text=r["text"],
        source=r["source"], category=r["category"], scene=r["scene"], dlc=bool(r["dlc"]),
        durMs=r["dur_ms"], langs=[x for x in r["langs"].split(",") if x], group=r["grp"],
        bridge=r["bridge"], kinds=kinds)
