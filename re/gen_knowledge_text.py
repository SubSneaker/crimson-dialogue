"""The game's own text of each knowledge entry (what the in-game book says about it), for the web tool's catalogue.
Writes re/inv/story/knowledge_text.json: {"knowledge": {"<key>": ["text", ...]}}.

    python gen_knowledge_text.py <workspace root> [output.json]   (default: re/inv/story/knowledge_text.json)

Source (read-only, from the game archives): knowledgeinfo records hold text keys of the English table "knowledge".
The lower half of a text key says what the text is, per level of the entry (an entry can say more once more is known):
0x490 / 0x890 / 0xC90 = its name at level 1 / 2 / 3, 0x491 / 0x891 / 0xC91 = its text (0x49F, 0x49E: the same text in
other places of the game). Kept: each level's text that says something new ("Temp description" and empty ones are left
out), in level order. Game markup is taken out ({StaticInfo:..#Name} -> Name, {Key:..} -> the key's name).
"""
import json, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TKEY = re.compile(rb'(....)([\x08-\x14])\x00\x00\x00(\d{8,20})', re.S)
LEVELS = (0x400, 0x800, 0xC00)
TEXT_SLOTS = (0x91, 0x9F, 0x9E)                      # the text, in order of preference


def text_keys(body):
    """Embedded text keys: u32 upper half, u32 length, decimal digits (as re/inv/boss/tab.py reads them)."""
    out, pos = [], 0
    while True:
        m = TKEY.search(body, pos)
        if not m:
            return out
        if m.group(2)[0] == len(m.group(3)) and int(m.group(3)) >> 32 == struct.unpack('<I', m.group(1))[0]:
            out.append(int(m.group(3)))
            pos = m.end()
        else:
            pos = m.start() + 1


def clean(s):
    s = re.sub(r'\{Key:Key_([A-Za-z0-9]+)\}', lambda m: '[' + re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', m.group(1)) + ']', s or '')
    s = re.sub(r'\{[^{}#]*#([^{}]*)\}', r'\1', s)
    s = re.sub(r'\{[^{}]*\}', '', s)
    s = re.sub(r'<br\s*/?>', '\n', s)
    s = re.sub(r'<[^>]+>', '', s)
    return re.sub(r'[ \t]+', ' ', s).strip()


def texts_of(keys, table):
    """The entry's texts, one per level that says something new."""
    by_low = {}
    for v in keys:
        by_low.setdefault(v & 0xFFFFFFFF, v)
    out = []
    for lv in LEVELS:
        for slot in TEXT_SLOTS:
            v = by_low.get(lv + slot)
            t = clean(table.get(v, '')) if v is not None else ''
            if t and t.lower() != 'temp description':
                if t not in out:
                    out.append(t)
                break
    return out


def main(W, path=None):
    sys.path.insert(0, os.path.join(W, 'witcher_armor', 'scripts')); sys.path.insert(0, os.path.join(W, 'cdheb'))
    import cdarc, paloc
    table = {}
    for r in sorted((r for r in cdarc.rows() if r[0] in ('gamedata/stringtable/binary__/eng/knowledge',
                                                         'gamedata/stringtable/binary__/eng/knowledge.dlc_01')),
                    key=lambda r: ('dlc' in r[3].lower(), r[0])):
        for t, k, x in paloc.decode(cdarc.read(dict(zip(cdarc.K, r)))):
            try:
                table.setdefault(int(k), x)
            except ValueError:
                pass
    out = {}
    for name in ('knowledgeinfo', 'knowledgeinfo.dlc_01'):
        hs = [dict(zip(cdarc.K, r)) for r in cdarc.rows() if r[0] == 'gamedata/binarystaticinfo__/bin/' + name]
        hh, bb = [e for e in hs if e['ext'] == '.staticinfoheader'], [e for e in hs if e['ext'] == '.staticinfobody']
        if not hh or not bb:
            continue
        h, b = cdarc.read(hh[0]), cdarc.read(bb[0])
        sys.path.insert(0, HERE)
        import statictable   # either table layout (2.06 moved the names into the header): records in the earlier one
        for k, rec in statictable.split(h, b, name):
            ln = struct.unpack_from('<I', rec, 0)[0]
            body = rec[4 + ln:] if ln < 400 else rec
            t = texts_of(text_keys(body), table)
            if t and str(k) not in out:
                out[str(k)] = t
    path = path or os.path.join(ROOT, 're', 'inv', 'story', 'knowledge_text.json')
    json.dump({'about': 'The English text of each knowledge entry, one per level that says something new. Made by '
                        're\\gen_knowledge_text.py from the game data (2.06, Steam build 26949954).',
               'knowledge': dict(sorted(out.items(), key=lambda kv: int(kv[0])))},
              open(path, 'w', encoding='utf-8', newline='\n'), indent=0, ensure_ascii=False)
    print(f'{len(out)} knowledge entries with a text ({sum(1 for v in out.values() if len(v) > 1)} say more at a later level) -> {path}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)   # (optional output path, e.g. to compare a new game build)
