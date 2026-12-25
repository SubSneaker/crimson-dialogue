"""Scenes from the game data: every scripted scene the player can be in, with what is said in it, who is there, where, and
which quest it belongs to. Writes data/scenes.json (web tool catalogue; the condition "Only during these scenes").

    python gen_scenes.py [game folder] [output file]

What a scene is (re\\inv\\scene\\FINDINGS.md): a script file of the game (sequencer/binary__/stageseq/**/cd_seq_*.paseq) that
runs through named parts (GameData_Timeline: name, start and end time, commands): cutscene parts (the game has the camera,
"Timeline.set_cutScene(True)", or "(Battle)" for one that follows a fight: seen running as a cutscene on 2026-12-23) and
parts you play (a fight, "condition_kill" and the like, or walking, talking, following someone). Cutscene parts that lead
straight into each other are one cutscene; "cuts" lists a scene's cutscenes in the order of the file. Its key here is the file's name, which the plugin
reads from the scenes the running game lists (as the Visione memories' keys).

Where each thing comes from (all read from the installed game's archives through studio\\gamefiles.py):
  - stageinfo: the records that name the file: English name, quest; a mission or step key of that quest found in
    the record;
  - the .paseq file: the script's commands, the characters it puts in the world (character keys -> characterinfo -> English
    name), the keys of its spoken lines in the order they are played (re\\gen_visione.py paseq_line_times);
  - sequencer/binary__/sequencerstageheader.paseqh: where the scene stands in the world; the places around that spot ("places",
    region keys, widest first) from the web tool's region map (studio\\data\\map, made by studio\\build_regions.py);
  - memory_boss/*.paseq: a boss rematch moves the player into the story fight's own scene (set_move_field), so the rematch
    is the same scene; those entries get "rematch".

Left out as noise: names in the scene table without a file (animals and passers-by put into the world: over 50,000 of
54,830), shops, weather, music, schedules, loading and close-up filters, files no scene record names, Visione memories
(they have their own start), scenes in which nobody speaks, nobody fights and no cutscene plays, and silent cutscenes that are
only a loading screen, an effect or the moment the game turns you back.
"""
import collections, json, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, 'studio'), HERE]
import gamefiles
import geom
import regionmap
import gen_visione as gv
from build_index import speaker_info

FOLDERS = ('main', 'faction', 'quest', 'quest_onetime', 'boss', 'contents', 'abyssone', 'basecamp')
NOISE = re.compile(r'close_?filter|loading|weather|(?:^|_)bgm|^cd_midboss_abyss_artifact|_test(?:_|$)|crimetrigger|_police_|police_\d|wanted_?lv|spawnmainroad|_foley')
# a silent cutscene whose name says it is only a loading screen, an effect, or the moment the game turns you back
TECH = re.compile(r'loading|effect|cannot enter|restricted access|phase presentation|schedule', re.I)
CMD = re.compile(r'^([A-Za-z_0-9]+)\.([A-Za-z_]+)\((.*)\)$', re.S)
FIGHT = {'condition_kill', 'set_battleEnd', 'condition_AI_BossPhase', 'set_battleBoundary', 'set_battleLoopA', 'set_battleLoopB', 'set_aggroPlayer',
         'set_keepAggroPlayer', 'set_ui_hpBar', 'set_ui_hpBar_full', 'set_groggy', 'condition_groggy', 'set_battleEnd_onExit', 'condition_AI_Reset'}
WORLD = 45000.0          # no place of the world lies further out


def parse(d):
    """(classes, indexed texts, {id: text}, where the objects start) of a .paseq file."""
    p = 0x22
    n = struct.unpack_from('<H', d, p)[0]; p += 2
    def s():
        nonlocal p
        l = struct.unpack_from('<I', d, p)[0]; p += 4
        t = d[p:p + l].decode('utf-8', 'replace'); p += l
        return t
    classes = []
    for _ in range(n):
        name = s(); nf = struct.unpack_from('<H', d, p)[0]; p += 2
        fields = []
        for _ in range(nf):
            fn, tn = s(), s()
            kind, size, _f = struct.unpack_from('<HHI', d, p); p += 8
            fields.append((fn, tn, kind, size))
        classes.append((name, fields))
    n = struct.unpack_from('<I', d, p)[0]; p += 4
    idx = [s() for _ in range(n)]
    n = struct.unpack_from('<I', d, p)[0]; p += 4
    texts = {}
    for _ in range(n):
        i = struct.unpack_from('<I', d, p)[0]; p += 4
        texts[i] = s()
    return classes, idx, texts, p


def characters(d, classes, texts, start):
    """Keys of the characters the scene brings or takes hold of, most often used first; things (gimmicks) left out."""
    out = collections.Counter()
    for ti, (cn, f) in enumerate(classes):
        if cn not in ('ActorTrackNodeData_SpawnCharacter', 'ActorTrackNodeData_CurrentControl'):
            continue
        ml = (len(f) + 7) // 8 or 1
        pat = struct.pack('<HB', ti, 0)
        pos = start
        while True:
            o = d.find(pat, pos)
            if o < 0 or o + 19 > len(d):
                break
            pos = o + 1
            if struct.unpack_from('<I', d, o + 11)[0] != o - 1:
                continue
            st = o - ml - 2
            if st < start or struct.unpack_from('<H', d, st)[0] != ml:
                continue
            v = gv._decode_leading_fields(d, o + 19, d[st + 2:st + 2 + ml], f, texts, '_gimmickKey')
            if v.get('_gimmickKey'):
                continue
            if v.get('_spawnCharacterKey'):
                out[v['_spawnCharacterKey']] += 1
    return out


def timelines(d, classes, texts, start):
    """The scene's parts in the file's order: [{name, tags (its commands), from, to (time pieces)}]."""
    ti = next((i for i, c in enumerate(classes) if c[0] == 'GameData_Timeline'), None)
    if ti is None:
        return []
    names = [x[0] for x in classes[ti][1]]
    ml = (len(names) + 7) // 8 or 1
    pat = struct.pack('<HB', ti, 0)
    pos, out = start, []
    while True:
        o = d.find(pat, pos)
        if o < 0 or o + 19 > len(d):
            return out
        pos = o + 1
        if struct.unpack_from('<I', d, o + 11)[0] != o - 1:
            continue
        st = o - ml - 2
        if st < start or struct.unpack_from('<H', d, st)[0] != ml:
            continue
        has = {n for i, n in enumerate(names) if (d[st + 2 + (i >> 3)] >> (i & 7)) & 1}
        c, v = o + 19, {'name': '', 'tags': [], 'from': 0, 'to': None}
        if '_nodeId' in has: c += 4
        if '_timelineName' in has: v['name'] = texts.get(struct.unpack_from('<I', d, c)[0], ''); c += 4
        if '_tagList' in has:                    # u8 0, u32 count, the texts' ids, u8 1
            n = struct.unpack_from('<I', d, c + 1)[0]
            if n < 500:
                v['tags'] = [texts.get(x, '') for x in struct.unpack_from('<%dI' % n, d, c + 5)]
                c += 6 + 4 * n
        if '_alterList' not in has and d[c - 1] == 1:
            if '_startTimePiece' in has: v['from'] = struct.unpack_from('<i', d, c)[0]; c += 4
            if '_endTimePiece' in has: v['to'] = struct.unpack_from('<i', d, c)[0]
        out.append(v)


def cutscenes(parts, times):
    """[{keys: lines said in it, by time; fight: a fight comes before it}] for each cutscene of a scene."""
    cut = [any(re.match(r'Timeline\.set_cutScene\(\s*(?!false)\w', a, re.I) for a in t['tags']) for t in parts]
    at = {t['name']: i for i, t in enumerate(parts)}
    one = list(range(len(parts)))
    def root(i):
        while one[i] != i: i = one[i]
        return i
    for i, t in enumerate(parts):
        for a in t['tags'] if cut[i] else ():
            m = re.match(r'\w+\.branch\w*\(\s*([^,)]+)', a)
            j = at.get(m.group(1).strip()) if m else None
            if j is not None and cut[j]: one[max(root(i), root(j))] = min(root(i), root(j))
    runs = collections.defaultdict(list)
    for i in range(len(parts)):
        if cut[i]: runs[root(i)].append(i)
    out = []
    for r in sorted(runs):
        keys = [k for k, (t, _o) in sorted(times.items(), key=lambda x: x[1]) if any(parts[i]['to'] is not None and parts[i]['from'] <= t <= parts[i]['to'] for i in runs[r])]
        fight = any((CMD.match(a) or [0, 0, ''])[2] in FIGHT for t in parts[:r] for a in t['tags'])
        out.append({'keys': keys, 'fight': fight})
    return out


def line_hash(key):
    h = 2166136261
    for b in key.lower().encode():
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h


class Game:
    def __init__(self, folder):
        self.files = {}
        for rel, grp, dlc in gamefiles.group_folders(folder):
            for e in gamefiles.read_pamt(os.path.join(folder, rel), grp):
                e['dlc'] = dlc
                self.files[(e['path'], e['ext'])] = e

    def read(self, path, ext):
        e = self.files.get((path, ext))
        return gamefiles.read(e) if e else None

    def table(self, name):
        out = {}
        for v in (name, name + '.dlc_01'):
            h, b = (self.read('gamedata/binarystaticinfo__/bin/' + v, x) for x in ('.staticinfoheader', '.staticinfobody'))
            if h and b:
                out.update(gamefiles.static_table(h, b))
        return out

    def english(self):
        out = {}
        rows = [e for (p, x), e in self.files.items() if x == '.paloc' and p.startswith('gamedata/stringtable/binary__/eng/')]
        for e in sorted(rows, key=lambda e: (e['dlc'], e['path'])):
            for _t, k, s in gamefiles.paloc_decode(gamefiles.read(e)):
                out.setdefault(k, s)
        return out


def positions(d):
    """{scene file: (x, y, z)} from sequencerstageheader.paseqh: ... u32 length + name, u32 length + path, 3 floats."""
    out = {}
    for m in re.finditer(rb'stageseq/[a-z0-9_/]+', d):
        o = m.start()
        n = struct.unpack_from('<I', d, o - 4)[0]
        if n > 300 or o + n + 12 > len(d):
            continue
        xyz = struct.unpack_from('<3f', d, o + n)
        if all(abs(v) < WORLD for v in xyz) and (abs(xyz[0]) > 1 or abs(xyz[2]) > 1):
            out[d[o:o + n].decode('ascii', 'replace').rsplit('/', 1)[1]] = tuple(round(v, 1) for v in xyz)
    return out


def words(internal):
    """A readable name for a scene without an English one: its internal name in words."""
    s = re.sub(r'_(Miseenscene|Block|Stage|Normal)(?=_|$)', '', internal)
    s = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', s.replace('_', ' '))
    return re.sub(r'\s+', ' ', s).strip() or internal


def main(folder='C:/Steam/steamapps/common/Crimson Desert', out_path=None):
    g = Game(folder)
    eng = g.english()
    clean = lambda k: gv.clean_text(eng.get(str(k), ''))
    seqs = {p.rsplit('/', 1)[1]: e for (p, x), e in g.files.items() if x == '.paseq' and p.startswith('sequencer/binary__/stageseq/')}
    where = positions(g.read('sequencer/binary__/sequencerstageheader', '.paseqh'))
    quests = {k: gamefiles.record_name(r)[0] for k, r in g.table('questinfo').items()}
    missions = {k: gamefiles.record_name(r)[0] for k, r in g.table('missioninfo').items()}

    with open(os.path.join(ROOT, 're', 'inv', 'story', 'story.json'), encoding='utf-8') as f:
        quest_of = {m['key']: m.get('quest') for m in json.load(f)['missions'] if isinstance(m, dict)}

    # ---- the scene records, by the file they name
    stage_of, by_file, total = {}, collections.defaultdict(list), 0
    for k, rec in g.table('stageinfo').items():
        nm, p = gamefiles.record_name(rec)
        b = rec[p:]
        total += 1
        m = re.search(rb'[\x05-\x60]\x00\x00\x00(cd_[a-z0-9_]+)', b)
        f = m.group(1).decode() if m else ''
        stage_of[nm] = f
        if f not in seqs:
            continue
        # its English name: the first text key (the game writes it as digits); the quest 42 bytes before the end
        t = re.search(rb'\x00\x00\x00(\d{12,20})', b[:0x40])
        q = struct.unpack_from('<I', b, len(b) - 42)[0] if len(b) > 42 else 0
        q = q if q in quests else 0
        ms = 0
        for o in range(m.end(1), len(b) - 7):        # u32 count 1, then a mission or step key
            if b[o:o + 4] == b'\x01\0\0\0':
                v = struct.unpack_from('<I', b, o + 4)[0]
                if v in missions and v > 100000 and q and quest_of.get(v) == q:   # another quest's key is only a number that happens to fit
                    ms = v
                    break
        by_file[f].append({'stage': k, 'name': nm, 'en': clean(t.group(1).decode()) if t else '', 'quest': q, 'mission': ms})

    # ---- boss rematches: the story fight they replay
    rematch = collections.defaultdict(list)
    lost = []
    for f, e in seqs.items():
        if '/memory_boss/' not in e['path']:
            continue
        _c, _i, texts, _p = parse(gamefiles.read(e))
        for t in texts.values():
            m = re.match(r'Player\.set_move_field\(\s*RematchField\s*,\s*([^,]+?)\s*,', t)
            if m:
                (rematch[stage_of[m.group(1)]] if stage_of.get(m.group(1)) in seqs else lost).append(f)

    # ---- the files
    left = collections.Counter()
    scenes, line_keys = {}, {}
    for f, e in sorted(seqs.items()):
        folder_ = e['path'].split('stageseq/')[1].split('/')[0]
        if folder_ not in FOLDERS: left['folder ' + folder_] += 1; continue
        if NOISE.search(f): left['weather, music, filters, loading, police'] += 1; continue
        if f not in by_file: left['no scene record names the file'] += 1; continue
        d = gamefiles.read(e)
        classes, _idx, texts, start = parse(d)
        cmds = [m.groups() for m in map(CMD.match, texts.values()) if m]
        names = {c for _o, c, _a in cmds}
        times = gv.paseq_line_times(d)
        cuts = cutscenes(timelines(d, classes, texts, start), times)
        cut = bool(cuts)
        fight = bool(names & FIGHT) or any(c == 'set_cutScene' and a.strip().lower().startswith('battle') for _o, c, a in cmds)
        said = {m.decode() for m in gv.ANY_LINE_KEY.findall(d)} & eng.keys()
        said = {k for k in said if clean(k)}
        if not (cut or fight or said): left['nobody speaks or fights, no cutscene'] += 1; continue
        line_keys[f] = said
        scenes[f] = {'cut': cut, 'fight': fight, 'folder': folder_, 'dlc': e['dlc'], 'times': times, 'cuts': cuts,
                     'cast': characters(d, classes, texts, start),
                     'guide': [a.split(',')[0].strip() for _o, c, a in cmds if c in ('set_guideText', 'set_background_guideText')]}

    # ---- who speaks
    wanted = set().union(*line_keys.values())
    voice_files = [p.rsplit('/', 1)[1] for (p, x) in g.files if x == '.wem' and p.startswith('sound/windows/') and p.split('/')[2] not in gv.SKIP_VOICE_FOLDERS]
    voices = gv.voices_by_key(voice_files, wanted)
    raw = {}
    for rec in g.table('dialogvoiceinfo').values():
        n = gamefiles.record_name(rec)[0]
        raw.setdefault(n.lower(), n)
    label_of = lambda v: speaker_info(raw.get(v, v))[0]

    # ---- the cast's names and the guide texts
    chars = {}
    need = set().union(*(set(s['cast']) for s in scenes.values()))
    main_names = {1: 'Kliff', 4: 'Damiane', 6: 'Oongka'}
    for k, rec in g.table('characterinfo').items():
        if k in need:
            chars[k] = main_names.get(k) or clean((k << 32) | 0x30)
    need = {t for s in scenes.values() for t in s['guide']}
    guide = {}
    for k, rec in g.table('localstringinfo').items():
        n, p = gamefiles.record_name(rec)
        if n in need:
            for m in re.findall(rb'\d{8,20}', rec[p:]):
                if clean(m.decode()):
                    guide[n] = clean(m.decode()); break

    region_map = regionmap.Regions(os.path.join(ROOT, 'studio', 'data', 'map'))
    out, several = [], {}
    for f, s in scenes.items():
        recs = sorted(by_file[f], key=lambda r: (not r['en'], '_Child' in r['name'], r['stage']))
        r = recs[0]
        if s['cut'] and not s['fight'] and not line_keys[f] and TECH.search(r['en'] + ' ' + r['name']): left['a silent loading screen, effect or turning back'] += 1; continue
        said = gv.transcript(line_keys[f], eng, voices, label_of, s['times'])
        cast = []
        for k, _n in s['cast'].most_common():
            n = chars.get(k)
            n = 'You' if n == 'Player' else n            # whoever you play then
            if n and n != 'Prop Character' and n not in cast:
                cast.append(n)
        cast.sort(key=lambda n: n == 'Stranger')         # nobody the game names: last
        e = {'key': f, 'en': r['en'] or words(r['name']), 'kind': 'both' if s['cut'] and s['fight'] else 'cutscene' if s['cut'] else 'fight' if s['fight'] else 'talk',
             'quest': r['quest'], 'mission': r['mission'], 'stages': [x['stage'] for x in recs], 'internal': r['name'],
             'cast': cast[:24], 'said': said}
        if s['cuts']:                                    # which of the lines in "said" belong to which cutscene
            order = gv.transcript_keys(line_keys[f], eng, s['times'])
            e['cuts'] = [dict({'said': [order.index(k) for k in c['keys'] if k in order]}, **({'afterFight': True} if c['fight'] else {})) for c in s['cuts']]
            if len(s['cuts']) > 1: several[f] = s['cuts']
        if not r['en']: e['unnamed'] = True
        todo = [guide[t] for t in s['guide'] if t in guide]
        if todo: e['todo'] = list(dict.fromkeys(todo))
        if f in where:
            x, y, z = e['pos'] = where[f]
            if y <= geom.HEIGHT_SPLIT:               # higher up it is one of the sky islands, which the region map does not have
                ks = [k for k in region_map.at(x, z) if k != 1]
                if ks: e['places'] = ks
        if f in rematch: e['rematch'] = len(rematch[f])
        if s['dlc']: e['dlc'] = True
        out.append(e)
    # one name for several scenes of the same quest: the later ones are numbered
    seen = collections.Counter()
    for e in sorted(out, key=lambda e: e['stages'][0]):
        k = (e['en'], e['quest'])
        seen[k] += 1
        if seen[k] > 1: e['en'] += f' ({seen[k]})'
    path = out_path or os.path.join(ROOT, 'data', 'scenes.json')
    with open(path, 'w', encoding='utf-8', newline='\n') as fo:
        json.dump({'about': 'Scenes of the game the player can be in: file name (key), English name, cutscene / fight / both / talk, quest and step, where, '
                            'cast, what is said in order; cuts = its cutscenes in order (with several: the lines of "said" in each, and whether a fight comes before it). Made by re\\gen_scenes.py from the game data (Steam build 27471360).', 'scenes': out}, fo, ensure_ascii=False,
                  separators=(',', ':'))
    c_str = lambda s: '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'
    with open(os.path.join(os.path.dirname(path) if out_path else os.path.join(ROOT, 'src'), 'scene_data.h'), 'w', encoding='utf-8', newline='\n') as fo:
        fo.write('// Scenes of the game the player can be in (made by re\\gen_scenes.py - do not edit). Sorted by file name.\n'
                 '// scene = the name of the scene\'s file in the game (its key in rules), name = shown name.\n#pragma once\n\n'
                 'struct GameScene { const char* scene; const char* name; };\n\nstatic const GameScene kScenes[] = {\n')
        for e in sorted(out, key=lambda e: e['key'].encode()):
            fo.write(f'    {{{c_str(e["key"])}, {c_str(e["en"])}}},\n')
        fo.write('};\n')
        # scenes with several cutscenes: the lines (FNV-1a of the lower-case line id) that tell which one is over
        fo.write('\n// The cutscenes of the scenes that have several, in order: scene = index in kScenes, which = 1, 2, ..., afterFight = a fight\n'
                 '// comes before it in the scene, lines from first on = its lines in kCutLines (FNV-1a of the line\'s id in lower case).\n'
                 'struct SceneCut { uint16_t scene; uint8_t which; bool afterFight; uint16_t first, lines; };\n\nstatic const SceneCut kSceneCuts[] = {\n')
        hashes = []
        for i, e in enumerate(sorted(out, key=lambda e: e['key'].encode())):
            for n, c in enumerate(several.get(e['key'], ()), 1):
                fo.write(f'    {{{i}, {n}, {"true" if c["fight"] else "false"}, {len(hashes)}, {len(c["keys"])}}},\n')
                hashes += [line_hash(k) for k in c['keys']]
        assert len(hashes) < 65536
        fo.write('};\n\nstatic const uint32_t kCutLines[] = {\n')
        for i in range(0, len(hashes), 12):
            fo.write('    ' + ', '.join('0x%08Xu' % h for h in hashes[i:i + 12]) + ',\n')
        fo.write('};\n')
    n = collections.Counter(e['kind'] for e in out)
    print(f'{total} names in the scene table, {len(seqs)} scene files -> {len(out)} scenes: {dict(n)}; {sum(1 for e in out if e.get("unnamed"))} without an English name, '
          f'{sum(1 for e in out if e["said"])} with lines ({sum(len(e["said"]) for e in out)} lines), {sum(1 for e in out if e.get("pos"))} with a place, '
          f'{sum(1 for e in out if e["quest"])} with a quest, {sum(1 for e in out if e["mission"])} with a mission or step, {sum(1 for e in out if e["cast"])} with a cast, '
          f'{sum(1 for e in out if e.get("todo"))} with a guide text, {sum(1 for e in out if e.get("rematch"))} replayed by {sum(map(len, rematch.values()))} rematches (not found: {lost})')
    print(f'{sum(len(e.get("cuts", ())) for e in out)} cutscenes in {sum(1 for e in out if e.get("cuts"))} scenes, {len(several)} scenes have several')
    print('left out:', dict(left.most_common()))
    print(f'{path}: {os.path.getsize(path) // 1024} KB')


if __name__ == '__main__':
    main(*sys.argv[1:3])
