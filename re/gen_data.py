"""Extract bark types, which types each main character has voiced lines for, and the cast's character keys.
Writes data/barks.json and src/bark_data.h.   python gen_data.py <workspace root> [barks.json: write it there instead]"""
import struct, sys, os, re, json, collections
W = sys.argv[1]
sys.path.insert(0, os.path.join(W, 'witcher_armor', 'scripts')); sys.path.insert(0, os.path.join(W, 'cdheb'))
import cdarc, paloc, paz
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statictable   # either table layout (2.06 moved the names into the header): records come back in the earlier one
def table(name):
    hs = [dict(zip(cdarc.K, r)) for r in cdarc.rows() if r[0] == 'gamedata/binarystaticinfo__/bin/' + name and 'dlc' not in r[3].lower()]
    h = cdarc.read([e for e in hs if e['ext'] == '.staticinfoheader'][0]); b = cdarc.read([e for e in hs if e['ext'] == '.staticinfobody'][0])
    return statictable.split(h, b, name)
def name_of(rec):
    ln = struct.unpack_from('<I', rec, 0)[0]
    return rec[4:4 + ln].decode('ascii', 'replace'), 4 + ln
types = {}
for k, rec in table('aidialogtypeinfo'):
    types[k] = name_of(rec)[0]
eng = {k: x for t, k, x in paloc.decode(cdarc.read([dict(zip(cdarc.K, r)) for r in cdarc.rows() if r[0] == 'gamedata/stringtable/binary__/eng/aidialog' and r[2] == '0020' and 'dlc' not in r[3].lower()][0]))}
hk = {paz.hashlittle(k.encode(), 0xC5EDE): k for k in eng}
voice = set(r[0].split('/')[-1] for r in cdarc.rows() if r[1] == '.wem' and r[2] == '0006')
CAST = {'Kliff': 'unique_kliff', 'Oongka': 'unique_oongka', 'Damian': 'unique_damian'}
avail = {c: collections.OrderedDict() for c in CAST}
untyped = collections.Counter()
for k, rec in table('aidialogstringinfo'):
    nm, p = name_of(rec)
    tk = struct.unpack_from('<I', rec, p + 4 + 6)[0] if len(rec) >= p + 14 else 0
    lines = [hk[v] for v in (struct.unpack_from('<I', rec, i)[0] for i in range(p, len(rec) - 3)) if v in hk]
    for c, pref in CAST.items():
        mine = [l for l in lines if f'{pref}_{l}' in voice]
        if not mine: continue
        if tk not in types:
            untyped[(c, nm)] += len(mine); continue
        e = avail[c].setdefault(tk, {'n': 0, 'pools': [], 'sample': eng[mine[0]]})
        e['n'] += len(mine); e['pools'].append(nm)
print("untyped pools with cast lines:", len(untyped), list(untyped.items())[:6])
for c in CAST:
    print(f'== {c}: {len(avail[c])} types, {sum(e["n"] for e in avail[c].values())} lines')
    print('   ', [(types[t], e['n']) for t, e in avail[c].items()])
# character keys of the three
chars = {c: [] for c in CAST}
for k, rec in table('characterinfo'):
    nm, p = name_of(rec)
    for c in CAST:
        if re.search(c + r'(?![a-z])', nm, re.I) and not re.search('damiana', nm, re.I):
            chars[c].append((k, nm))
for c in CAST: print(c, 'character records:', len(chars[c]), chars[c][:40])
json.dump({'types': types, 'avail': avail, 'chars': chars}, open(sys.argv[2] if len(sys.argv) > 2 else os.path.join(W, 'cdbanter', 'data', 'barks.json'), 'w'), indent=1)
