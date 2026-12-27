"""Visione memories from the game data: which scene each memory plays, its name, its knowledge entry and chip item,
how many spoken lines it has, and what is said in it. Writes data/visione.json (web tool catalogue) and
src/visione_data.h (plugin).

    python gen_visione.py <workspace root>
    python gen_visione.py <workspace root> <story.json> <output folder>   (writes visione.json and visione_data.h there instead,
                                          e.g. to compare a new game build first: re/inv/port/FINDINGS.md)

Sources (all read from the game archives; re\\inv\\visione\\FINDINGS.md explains them):
  - itemuseinfo: "Visione_Chip_<X>_item_use_N" records of type 15 (play a scene only) name the scene they play;
  - iteminfo: the chip items (key, name);
  - knowledgeinfo: "Knowledge_Visione_Chip_<X>" holds the chip's item key; English names and groups from
    re\\inv\\story\\story.json (the catalogue the web tool already uses);
  - sequencer/binary__/stageseq/memory/*.paseq: every memory scene (each runs the game's "ReadMemory" mode) and the
    keys of its spoken lines (memory_<name>_<nnnn>_npc_.., _player_.., _narration_.., ..._<nnnnn>);
  - stringtable eng/*: the English text of those lines (the ones the game shows);
  - sound/windows/<language>/<voice>_<line key>.wem: who speaks each line (the voice files are named after the voice and
    the line), named for people with dialogvoiceinfo and studio\\build_index.py speaker_info, as the web tool's Lines
    page names them ("Kliff", "White Crow", "Adult soldier 6 (man)"). A line every playable character has a voice
    file for is said by the character being played: "Kliff / Damiane / Oongka".

"said" (the web tool's transcript) holds every line the scene refers to that has English text, in the order the scene
plays them: each line's _startTimePiece from its TimelineSegmentNode_EventData in the .paseq sequencer file (ties broken
by position in the file, falling back to the five-digit number at the end of the key if no timeline entry is found).
"lines" (the plugin's count, src\\visione_data.h; plugin 0.7.10) is the number of those lines that have a voice file: the
plugin counts a memory's lines as the game lists them on screen while it plays (not by their keys), so every voiced line
of the scene counts, narration and lines numbered without _npc_ included. A line without a voice file is left out of the
count (in build 2.05.00 there is none). Before 0.7.10 the count took only keys ending in _npc_NN_NNNNN or _player_NN_NNNNN
and missed lines in 27 memories.
"""
import json, os, re, struct, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# the keys the plugin's count took before 0.7.10 (only for the summary line: how many memories that rule counted short)
OLD_COUNTED_KEY = re.compile(rb'[a-z][a-z0-9_]*?_(?:npc|player)_\d\d_\d{5}')
# every line key a scene refers to: words joined by "_" and a five-digit number at the end (the shortest such string)
ANY_LINE_KEY = re.compile(rb'[a-z][a-z0-9]*(?:_[a-z0-9]+?)*?_\d{5}')
LINE_NUMBER = re.compile(r'_(\d{5})$')
MAIN_VOICES = ('unique_kliff', 'unique_damian', 'unique_oongka')   # the order the three are named in
SKIP_VOICE_FOLDERS = {'media'}


def clean_text(s):
    """Game markup out of a line: {StaticInfo:..#Name} -> Name, {Key:..} and other {..} dropped, <br> -> space."""
    s = re.sub(r'\{[^{}#]*#([^{}]*)\}', r'\1', s or '')
    s = re.sub(r'\{[^{}]*\}', '', s)
    s = re.sub(r'<br\s*/?>', ' ', s)
    s = re.sub(r'<[^>]+>', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def line_order(key):
    """Fallback sort key for lines without a timeline entry: the number at the end of the key, then the key."""
    m = LINE_NUMBER.search(key)
    return (int(m.group(1)) if m else 10 ** 6, key)


def _decode_leading_fields(d, cur, mask, fields, strings, stop_after):
    """Decode present fixed-size and string-ID fields from a .paseq reflection object until `stop_after` or a compound field."""
    res = {}
    for i, (fn, tn, kind, size) in enumerate(fields):
        if not ((mask[i // 8] >> (i % 8)) & 1 if i // 8 < len(mask) else 0):
            continue
        if kind in (0, 2) and size > 0:
            if cur + size > len(d):
                break
            b = d[cur:cur + size]
            if tn == 'bool':
                v = bool(b[0])
            elif tn == 'int32':
                v = struct.unpack('<i', b)[0]
            elif tn == 'float':
                v = struct.unpack('<f', b)[0]
            elif size == 1:
                v = b[0]
            elif size == 2:
                v = struct.unpack('<H', b)[0]
            elif size == 4:
                v = struct.unpack('<I', b)[0]
            elif size == 8:
                v = struct.unpack('<Q', b)[0]
            else:
                v = b
            res[fn] = v
            cur += size
        elif kind == 1:
            if cur + 4 > len(d):
                break
            res[fn] = strings.get(struct.unpack_from('<I', d, cur)[0], '')
            cur += 4
        else:
            break
        if fn == stop_after:
            break
    return res


def paseq_line_times(d):
    """{subtitle string key: (start_time_piece, file_offset)} from a .paseq file's reflection timeline.
    Each spoken line lives in a CommonDialogData inside a TimelineSegmentNode_EventData whose _startTimePiece
    is when the scene plays it. Returns {} if `d` does not have the expected .paseq reflection header."""
    if len(d) < 0x24:
        return {}
    try:
        p = 0x22
        n_cls = struct.unpack_from('<H', d, p)[0]
        p += 2
        classes = []
        for _ in range(n_cls):
            clen = struct.unpack_from('<I', d, p)[0]; p += 4
            cname = d[p:p + clen].decode('ascii', 'replace'); p += clen
            n_fields = struct.unpack_from('<H', d, p)[0]; p += 2
            fields = []
            for _ in range(n_fields):
                flen = struct.unpack_from('<I', d, p)[0]; p += 4
                fname = d[p:p + flen].decode('ascii', 'replace'); p += flen
                tlen = struct.unpack_from('<I', d, p)[0]; p += 4
                tname = d[p:p + tlen].decode('ascii', 'replace'); p += tlen
                kind, size, _flags = struct.unpack_from('<HHI', d, p); p += 8
                fields.append((fname, tname, kind, size))
            classes.append((cname, fields))
        n_idxstr = struct.unpack_from('<I', d, p)[0]; p += 4
        for _ in range(n_idxstr):
            slen = struct.unpack_from('<I', d, p)[0]; p += 4 + slen
        n_str = struct.unpack_from('<I', d, p)[0]; p += 4
        strings = {}
        for _ in range(n_str):
            sid, slen = struct.unpack_from('<II', d, p); p += 8
            strings[sid] = d[p:p + slen].decode('utf-8', 'replace'); p += slen
        obj_start = p
    except (struct.error, ValueError):
        return {}

    cls_idx = {cname: i for i, (cname, _f) in enumerate(classes)}
    seg_ti = cls_idx.get('TimelineSegmentNode_EventData')
    dlg_ti = cls_idx.get('CommonDialogData')
    if seg_ti is None or dlg_ti is None:
        return {}

    # Scan only TimelineSegmentNode_EventData and CommonDialogData reflection objects by their header invariant:
    # u16 mlen, mask[mlen], u16 typeIndex, u8 0, u64 id, u32 self_off (== pos(typeIndex) - 1), u32 reserved.
    objs = []
    for ti in (seg_ti, dlg_ti):
        nf = len(classes[ti][1])
        mlen = (nf + 7) // 8 if nf else 1
        pat = struct.pack('<HB', ti, 0)
        pos = obj_start
        limit = len(d) - 19
        while pos <= limit:
            off = d.find(pat, pos, limit + 3)
            if off < 0:
                break
            pos = off + 1
            if off > limit:
                break
            if struct.unpack_from('<I', d, off + 11)[0] != off - 1:
                continue
            st = off - mlen - 2
            if st < obj_start or struct.unpack_from('<H', d, st)[0] != mlen:
                continue
            objs.append((st, off, ti, d[st + 2:st + 2 + mlen]))
    objs.sort()

    times = {}
    cur_start = None
    seg_fields = classes[seg_ti][1]
    dlg_fields = classes[dlg_ti][1]
    for st, off, ti, mask in objs:
        if ti == seg_ti:
            # TimelineSegmentNode_EventData writes a 1-byte header (0x01) before _nodeId when _childNodeList (bit 0) is absent.
            if mask[0] & 0x03:
                cur_start = None
                continue
            vals = _decode_leading_fields(d, off + 20, mask, seg_fields, strings, '_startTimePiece')
            cur_start = vals.get('_startTimePiece', 0)
        elif cur_start is not None:
            vals = _decode_leading_fields(d, off + 19, mask, dlg_fields, strings, '_subtitleStringKey')
            key = vals.get('_subtitleStringKey')
            if key:
                entry = (cur_start, st)
                if key not in times or entry < times[key]:
                    times[key] = entry
    return times


def voices_by_key(file_names, keys):
    """{line key: {voice}} from voice file names "<voice>_<line key>" (the longest line key wins)."""
    out = collections.defaultdict(set)
    for name in file_names:
        for i, ch in enumerate(name):
            if ch == '_' and i and name[i + 1:] in keys:
                out[name[i + 1:]].add(name[:i])
                break
    return out


def speaker_of(voices, label_of):
    """Who says a line, from the voices that have a file for it. Returns (name, said by the character being played)."""
    main = [v for v in MAIN_VOICES if v in voices]
    if len(main) >= 2:
        return ' / '.join(label_of(v) for v in main), True
    names = []
    for v in sorted(voices, key=lambda v: (v not in MAIN_VOICES, label_of(v).lower())):
        if label_of(v) not in names:
            names.append(label_of(v))
    return ' / '.join(names), False


def transcript_keys(keys, text_of, times=None):
    """The line keys of one scene that have English text, in spoken order."""
    def sort_key(k):
        if times and k in times:
            return (0, times[k][0], times[k][1], k)
        return (1, *line_order(k))
    return sorted((k for k in keys if clean_text(text_of.get(k))), key=sort_key)


def transcript(keys, text_of, voices, label_of, times=None):
    """[{who, text[, player]}] for the line keys of one scene that have English text, in spoken order."""
    out = []
    for k in transcript_keys(keys, text_of, times):
        who, player = speaker_of(voices.get(k, ()), label_of)
        e = {'who': who, 'text': clean_text(text_of[k])}
        if player:
            e['player'] = True
        out.append(e)
    return out


def main(W, story_path=None, out_dir=None):
    sys.path.insert(0, os.path.join(W, 'witcher_armor', 'scripts')); sys.path.insert(0, os.path.join(W, 'cdheb'))
    sys.path.insert(0, os.path.join(ROOT, 'studio'))
    import cdarc, paloc
    from build_index import speaker_info

    def table(name, dlc=False):
        hs = [dict(zip(cdarc.K, r)) for r in cdarc.rows() if r[0] == 'gamedata/binarystaticinfo__/bin/' + name and (dlc or 'dlc' not in r[3].lower())]
        hh, bb = [e for e in hs if e['ext'] == '.staticinfoheader'], [e for e in hs if e['ext'] == '.staticinfobody']
        if not hh or not bb:                     # as studiouild_index.py: a table without both halves has no records
            return []
        h = cdarc.read(hh[0]); b = cdarc.read(bb[0])
        sys.path.insert(0, HERE)
        import statictable   # either table layout (2.06 moved the names into the header): records in the earlier one
        return statictable.split(h, b, name)

    def name_of(rec):
        ln = struct.unpack_from('<I', rec, 0)[0]
        return rec[4:4 + ln].decode('ascii', 'replace'), 4 + ln

    def eng(tbl):
        e = [dict(zip(cdarc.K, r)) for r in cdarc.rows() if r[0] == 'gamedata/stringtable/binary__/eng/' + tbl and 'dlc' not in r[3].lower()][0]
        return {k: x for t, k, x in paloc.decode(cdarc.read(e))}

    def eng_all():
        """Every English text table, the base game's first (as studio\\build_index.py reads them)."""
        out = {}
        rows = [r for r in cdarc.rows() if r[0].startswith('gamedata/stringtable/binary__/eng/') and r[1] == '.paloc']
        for r in sorted(rows, key=lambda r: ('dlc' in r[3].lower(), r[0])):
            for t, k, x in paloc.decode(cdarc.read(dict(zip(cdarc.K, r)))):
                out.setdefault(k, x)
        return out

    # ---- chip items and the scenes their use plays
    items = {}                                   # item name -> (key, record)
    for k, rec in table('iteminfo'):
        nm, p = name_of(rec)
        if nm.startswith('Visione_Chip_'): items[nm] = (k, rec)
    plays = collections.defaultdict(set)         # item name -> scenes
    for k, rec in table('itemuseinfo'):
        nm, p = name_of(rec)
        m = re.match(r'(Visione_Chip_.+)_item_use_\d+$', nm)
        if not m or len(rec) <= p + 5 or rec[p + 5] != 15: continue
        for s in re.findall(rb'cd_seq_[a-z0-9_]+', rec[p:]):
            plays[m.group(1)].add(s.decode())
    item_text = eng('item')

    # ---- knowledge entries of the chips (the record holds the chip's item key)
    story = json.load(open(story_path or os.path.join(ROOT, 're', 'inv', 'story', 'story.json'), encoding='utf-8'))
    kinfo = {k['key']: k for k in story.get('knowledge', [])}
    know_of_item = {}
    for k, rec in table('knowledgeinfo'):
        nm, p = name_of(rec)
        if not nm.startswith('Knowledge_Visione_Chip_'): continue
        for inm, (ik, irec) in items.items():
            if struct.pack('<I', ik) in rec[p:] and inm[len('Visione_Chip_'):].lower() == nm[len('Knowledge_Visione_Chip_'):].lower():
                know_of_item[inm] = k
    for inm in items:                            # a few chips spell their knowledge name differently: the item key decides
        if inm in know_of_item: continue
        ik = items[inm][0]
        for k, rec in table('knowledgeinfo'):
            nm, p = name_of(rec)
            if nm.startswith('Knowledge_Visione_Chip_') and struct.pack('<I', ik) in rec[p:]:
                know_of_item[inm] = k
                break

    # ---- every memory scene and every line it refers to
    seq_text = eng('sequencer')
    all_text = eng_all()
    scenes = {}
    for r in cdarc.rows():
        if not r[0].startswith('sequencer/binary__/stageseq/') or r[1] != '.paseq': continue
        base = r[0].rsplit('/', 1)[1]
        if not (r[0].startswith('sequencer/binary__/stageseq/memory/') or any(base in s for s in sum(map(list, plays.values()), []))): continue
        d = cdarc.read(dict(zip(cdarc.K, r)))
        if b'ReadMemory' not in d: continue      # only scenes that run the Visione's ReadMemory mode
        old = sum(1 for m in set(OLD_COUNTED_KEY.findall(d)) if m.decode() in seq_text)
        said_keys = set(m.decode() for m in ANY_LINE_KEY.findall(d)) & set(all_text)
        scenes[base] = {'oldLines': old, 'path': r[0], 'said_keys': said_keys, 'times': paseq_line_times(d)}

    # ---- who speaks: the voice files, and the game's own names of the voices
    wanted = set().union(*(v['said_keys'] for v in scenes.values()))
    files = [r[0].rsplit('/', 1)[1] for r in cdarc.rows() if r[1] == '.wem' and r[0].startswith('sound/windows/')
             and r[0].split('/')[2] not in SKIP_VOICE_FOLDERS]
    voices = voices_by_key(files, wanted)
    voice_raw = {}
    for nm in ('dialogvoiceinfo', 'dialogvoiceinfo.dlc_01'):
        for k, rec in table(nm, dlc=True):
            raw = name_of(rec)[0]
            voice_raw.setdefault(raw.lower(), raw)
    label_of = lambda v: speaker_info(voice_raw.get(v, v))[0]
    for v in scenes.values():
        v['said'] = transcript(v['said_keys'], all_text, voices, label_of, v['times'])
        v['lines'] = sum(1 for x in v['said'] if x['who'])           # the plugin's count: the voiced lines

    # ---- the table
    out = []
    used = set()
    for inm, (ik, rec) in sorted(items.items()):
        for s in sorted(plays.get(inm, ())):
            if s not in scenes: continue
            kk = know_of_item.get(inm)
            ki = kinfo.get(kk, {})
            # the item's own name is the text id that follows the item key in its record
            ids = [m.decode() for m in re.findall(rb'\d{14,20}', rec)]
            iname = next((item_text[i] for i in ids if i in item_text), '')
            en = re.sub(r'\{[^{}#]*#([^{}]*)\}', r'\1', ki.get('en') or '') or iname or inm
            grp = ki.get('group_path') or ('Memory Fragments > The Abyss > Hidden spaces (no knowledge entry)' if 'HiddenSpace' in inm
                                           else 'Memory Fragments > (no knowledge entry)')
            out.append({'key': s, 'en': en, 'group': grp, 'knowledge': kk or 0, 'item': ik, 'itemName': inm,
                        'lines': scenes[s]['lines'], 'from': 'chip', 'said': scenes[s]['said']})
            used.add(s)
    for s, v in sorted(scenes.items()):
        if s in used: continue
        m = re.match(r'cd_seq_memory_([a-z_]+?)_?(\d+)?$', s)
        words = (m.group(1) if m else s).replace('_', ' ').strip().capitalize()
        num = int(m.group(2)) if m and m.group(2) else 0
        words = {'Marnimansion': "Marni's Mansion (story)"}.get(words, words)
        out.append({'key': s, 'en': f'{words} {num}' if num else words, 'group': 'Memory Fragments > Story (no chip; named after its scene)',
                    'knowledge': 0, 'item': 0, 'itemName': '', 'lines': v['lines'], 'from': 'scene', 'said': v['said']})
    out.sort(key=lambda e: e['key'])
    dup = collections.Counter(e['key'] for e in out)
    assert all(n == 1 for n in dup.values()), [k for k, n in dup.items() if n > 1][:5]
    json.dump({'about': 'Visione memories: the scene each plays (key), its name, knowledge entry and chip item, spoken lines '
                        '(said: every line shown, in order, with who says it; lines: the plugin\'s count, the lines in said with a voice file). '
                        'Made by re\\gen_visione.py from the game data (build 2.05.00).', 'memories': out},
              open(os.path.join(out_dir or os.path.join(ROOT, 'data'), 'visione.json'), 'w', encoding='utf-8', newline='\n'), indent=1,
              ensure_ascii=False)

    def c_str(s):
        return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'

    with open(os.path.join(out_dir or os.path.join(ROOT, 'src'), 'visione_data.h'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('// Visione memories from the game data (made by re\\gen_visione.py - do not edit). Sorted by scene name.\n')
        f.write('// scene = the memory scene the game plays (its key in rules), name = shown name, knowledge = its knowledge entry\n')
        f.write('// (0 = none), lines = spoken lines in the scene: those with English text and a voice file (0 = none known).\n#pragma once\n\n')
        f.write('struct VisioneMemory { const char* scene; const char* name; uint32_t knowledge; uint16_t lines; };\n\n')
        f.write('static const VisioneMemory kVisioneMemories[] = {\n')
        for e in out:
            f.write(f'    {{{c_str(e["key"])}, {c_str(e["en"])}, {e["knowledge"]}u, {e["lines"]}}},\n')
        f.write('};\n')
    said = [x for e in out for x in e['said']]
    print(f'{len(out)} memories ({sum(1 for e in out if e["from"] == "chip")} from chips, {sum(1 for e in out if e["from"] == "scene")} other scenes); '
          f'{sum(1 for e in out if e["lines"] == 0)} without counted lines, {sum(1 for e in out if not e["said"])} with nothing said; '
          f'{len(said)} lines said ({sum(1 for x in said if not x["who"])} without a voice file, '
          f'{sum(1 for x in said if x.get("player"))} by the character being played); '
          f'{sum(1 for e in out if len(e["said"]) != e["lines"])} memories say more than they count; '
          f'{sum(1 for e in out if scenes[e["key"]]["oldLines"] != e["lines"])} memories counted short before plugin 0.7.10; '
          f'chips without a scene: {sorted(set(items) - set(plays))[:10]}')


if __name__ == '__main__':
    main(sys.argv[1], *sys.argv[2:4])
