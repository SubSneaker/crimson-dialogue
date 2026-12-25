"""Builds the outlines of the game's places (regions) for the web tool from the game's own region map:
data\\map\\regions.json (one entry per place: name, kind, the place it lies in, size, where its cells are) and
data\\map\\regions.bin (the cells of each place, row by row). Run build_map.py first (its labels.json gives the
dots for places without an outline and the check below).

    python build_regions.py                    default game folder (from Settings) and data folder
    python build_regions.py --game <folder> --data <folder> --places <places.json> --out <folder>

Read-only on the game folder; the game does not need to run. Takes about half a minute. Re-run after a patch.

How the game stores where its places are (details and checks: ..\\re\\inv\\map\\FINDINGS.md, section "Region outlines"):
- gamedata table `bitmapposition`, row `Bitmap_Region`: a grid of 3488 x 3488 cells of 10 m, run-length coded
  (pairs of value byte + count byte), in two layers: the low byte and the high byte of a 16-bit number. The last
  bytes of the row hold the world position of the grid's centre (-6144, -1024 in build 2.05). Row 0 is the north
  edge; x grows to the right, z upward.
- gamedata `regioninfo` (+ `.dlc_01`): each place has that 16-bit number in its row (0 = not in the grid). A cell
  holds the number of the SMALLEST place there; the places it lies in follow from each place's parent, up to the
  continent. A town's number has its area's number as low byte.
- Row `Bitmap_Region_Nature` is a second grid with the wilderness places (forests, mountain ranges, seas), which
  overlap the others and have no parent.
- The sky islands, caves, dungeons and about 220 small places have no number: the region map does not say where
  they are. They get the position of their map label (a dot), when there is one.
"""
import argparse, datetime, json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_map  # noqa: E402  (archive index and table reading)
import gamefiles  # noqa: E402
import settings as settings_mod  # noqa: E402

FORMAT = 1
KINDS = {3: 'region.continent', 4: 'region.country', 5: 'region.state', 6: 'region.area', 7: 'region.place',
         8: 'region.nature'}
# Readings of the RUNNING game (re\inv\world\where.py, plugin log, 2026-11-20): the player's position in the City of
# Pailune and the region list the game itself kept for the player there.
KNOWN = [
    dict(x=-9811.7, z=8.0, regions=[1, 2, 12, 1102, 10037, 14000], source='live reading in the City of Pailune'),
    dict(x=-9763.0, z=174.0, regions=[1, 2, 12, 1102, 10037, 14000], source='live reading in the City of Pailune'),
]


# ---------------------------------------------------------------- the game's grid

def read_plane(rec, at, cells):
    """One run-length layer at `at`: u32 block count, that many u32 (cells covered after each block of runs, an index
    for jumping in), u32 run count, then (value byte, count byte) pairs. -> (bytes of `cells` values, end offset)"""
    nblocks = struct.unpack_from('<I', rec, at)[0]
    at += 4 + 4 * nblocks
    nruns = struct.unpack_from('<I', rec, at)[0]
    at += 4
    pairs = rec[at:at + 2 * nruns]
    if len(pairs) != 2 * nruns:
        raise ValueError('the run list is cut short')
    out = b''.join(bytes((pairs[i],)) * pairs[i + 1] for i in range(0, len(pairs), 2))
    if len(out) != cells:
        raise ValueError(f'the runs cover {len(out)} cells, the grid has {cells}')
    return out, at + 2 * nruns


def read_grid(rec):
    """A bitmapposition row: name, u32 key, 3 bytes, f32 cell size, f32 (1450, use unknown), u32 columns, u32 rows,
    u8 1, u16 'has a high byte layer', the layer(s), then 31 bytes of which bytes 16-23 are two f32: the world x, z of
    the grid's centre. -> dict(name, key, cell, cols, rows, lo, hi (bytes or None), left, top, centre)"""
    name, p = gamefiles.record_name(rec)
    key = struct.unpack_from('<I', rec, p)[0]
    cell, _f2, cols, rows = struct.unpack_from('<ffII', rec, p + 7)
    q = p + 7 + 16
    wide = struct.unpack_from('<H', rec, q + 1)[0]
    lo, end = read_plane(rec, q + 3, cols * rows)
    hi = None
    if wide:
        hi, end = read_plane(rec, end, cols * rows)
    tail = rec[end:]
    cx, cz = struct.unpack_from('<ff', tail, 16)
    return dict(name=name, key=key, cell=cell, cols=cols, rows=rows, lo=lo, hi=hi,
                left=cx - cols * cell / 2, top=cz + rows * cell / 2, centre=(cx, cz), tail=len(tail))


def parse_region(rec, dlc=False):
    """A regioninfo row: name, then (from the name's end) u32 key, 2 bytes, town flag, level (3 continent .. 7 place,
    8 wilderness), 5 bytes, u16 parent key, u16 the place's number in the region grid (0 = not in it)."""
    nm, p = gamefiles.record_name(rec)
    return dict(key=struct.unpack_from('<I', rec, p)[0], name=nm, town=rec[p + 6], level=rec[p + 7],
                parent=struct.unpack_from('<H', rec, p + 13)[0] or None, value=struct.unpack_from('<H', rec, p + 15)[0], dlc=dlc)


def region_rows(ix):
    """regioninfo + DLC (a DLC row replaces the base row with the same key) -> {key: dict}. From game 2.06 the DLC table
    also repeats many base rows unchanged; such a copy stays the base row."""
    out, base = {}, {}
    for tn, dlc in (('regioninfo', False), ('regioninfo.dlc_01', True)):
        for k, r in build_map.table(ix, tn):
            if dlc and base.get(k) == r:
                continue
            if not dlc:
                base[k] = r
            out[k] = dict(parse_region(r, dlc), key=k)
    return out


# ---------------------------------------------------------------- runs, row by row

def varint(n, out):
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def encode_rows(starts_by_row, h):
    """[(row in box, [(start in box, length), ...])] -> bytes: for each of the h rows: run count, then per run the gap
    since the end of the previous run (from the box's left edge) and the length; all unsigned LEB128."""
    out = bytearray()
    for r in range(h):
        runs = starts_by_row.get(r, ())
        varint(len(runs), out)
        prev = 0
        for s, n in runs:
            varint(s - prev, out)
            varint(n, out)
            prev = s + n
    return bytes(out)


def mask_runs(mask):
    """2-D bool array -> {row: [(start, length), ...]}"""
    import numpy as np
    h, w = mask.shape
    m = np.zeros((h, w + 2), np.int8)
    m[:, 1:-1] = mask
    d = np.diff(m, axis=1)
    rs, cs = np.nonzero(d == 1)
    _re, ce = np.nonzero(d == -1)
    out = {}
    for r, s, e in zip(rs.tolist(), cs.tolist(), ce.tolist()):
        out.setdefault(r, []).append((s, e - s))
    return out


SPECK_CELLS = 16        # a stray piece of a place this small, or one or two cells thin ...
SPECK_FAR = 100         # ... more than this many cells (1 km) from the place's biggest piece, is left out


def drop_specks(leaf, boxes_):
    """Along the borders between places the grids hold in-between numbers in places (a smoothing left-over: a line of
    cells counting 129, 130 ... 157 between 128 and 158). Where such a number belongs to a real place, that place would
    seem to reach kilometres away from where it is. Those pieces are cleared here (set to 0 = no place): at most
    SPECK_CELLS cells or at most two cells thin, and more than SPECK_FAR cells away from the place's biggest piece.
    Changes `leaf` in place; returns the number of cells cleared."""
    import numpy as np
    try:
        from scipy import ndimage
    except ImportError:
        print('scipy is not installed: stray cells along the borders are kept (pip install scipy).')
        return 0
    cleared = 0
    eight = np.ones((3, 3), bool)
    for i, (r0, c0, r1, c1, n) in boxes_.items():
        if (r1 - r0) * (c1 - c0) == n:
            continue
        sub = leaf[r0:r1, c0:c1]
        lab, k = ndimage.label(sub == i, structure=eight)
        if k < 2:
            continue
        sizes = np.bincount(lab.ravel())[1:]
        objs = ndimage.find_objects(lab)
        b = int(np.argmax(sizes))
        big = objs[b]
        for j, o in enumerate(objs):
            if j == b:
                continue
            thin = min(o[0].stop - o[0].start, o[1].stop - o[1].start) <= 2
            if sizes[j] > SPECK_CELLS and not thin:
                continue
            gap = max(0, big[0].start - o[0].stop, o[0].start - big[0].stop, big[1].start - o[1].stop, o[1].start - big[1].stop)
            if gap > SPECK_FAR:
                piece = lab[o] == j + 1
                sub[o][piece] = 0
                cleared += int(sizes[j])
    return cleared


# ---------------------------------------------------------------- main

def build(ix, labels, english):
    recs = {}
    for k, r in build_map.table(ix, 'bitmapposition'):
        recs[gamefiles.record_name(r)[0]] = r
    return build_from(recs, region_rows(ix), labels, english)


def build_from(recs, regs, labels, english, known_points=KNOWN, log=print):
    """recs {bitmapposition row name: record}, regs {key: parse_region(...)} -> (entries, blob, grid, check)"""
    import numpy as np
    if 'Bitmap_Region' not in recs or 'Bitmap_Region_Nature' not in recs:
        raise SystemExit('The game data has no Bitmap_Region / Bitmap_Region_Nature rows (bitmapposition); '
                         'the format changed. Read ..\\re\\inv\\map\\FINDINGS.md.')
    g = read_grid(recs['Bitmap_Region'])
    gn = read_grid(recs['Bitmap_Region_Nature'])
    if (gn['cols'], gn['rows'], gn['left'], gn['top']) != (g['cols'], g['rows'], g['left'], g['top']):
        raise SystemExit('The two region grids do not cover the same square.')
    W, H = g['cols'], g['rows']
    vals = np.frombuffer(g['lo'], np.uint8).astype(np.int32)
    if g['hi'] is not None:
        vals = vals | (np.frombuffer(g['hi'], np.uint8).astype(np.int32) << 8)
    vals = vals.reshape(H, W)
    nat = np.frombuffer(gn['lo'], np.uint8).astype(np.int32).reshape(H, W)
    log(f'Region grid: {W} x {H} cells of {g["cell"]:g} m, left x {g["left"]:g}, top z {g["top"]:g}; '
          f'{len(np.unique(vals))} numbers in use; wilderness grid {len(np.unique(nat))} numbers')

    tree = [r for r in regs.values() if r['level'] != 8 and r['value']]
    wild = [r for r in regs.values() if r['level'] == 8 and r['value']]
    # cell -> index (1-based) of the smallest place there; 0 = none
    lut = np.zeros(65536, np.int32)
    for i, r in enumerate(tree):
        lut[r['value']] = i + 1
    leaf = lut[vals]
    unknown = int((leaf == 0).sum())
    fallback = (leaf == 0) & (lut[vals & 0xFF] > 0)
    leaf[fallback] = lut[(vals & 0xFF)[fallback]]
    nlut = np.zeros(256, np.int32)
    for i, r in enumerate(wild):
        nlut[r['value']] = i + 1
    nleaf = nlut[nat]

    # every place's chain of parents; the places each tree place contains
    def chain(k):
        out, seen = [], set()
        while k and k in regs and k not in seen:
            seen.add(k)
            out.append(k)
            k = regs[k]['parent']
        return out
    tree_idx = {r['key']: i + 1 for i, r in enumerate(tree)}
    holds = {}
    for r in tree:
        for a in chain(r['key']):
            holds.setdefault(a, []).append(tree_idx[r['key']])

    # boxes of each leaf index (rows and columns where it occurs)
    def boxes(lab, n):
        flat = lab.ravel()
        order = np.argsort(flat, kind='stable')
        sv = flat[order]
        edges = np.searchsorted(sv, np.arange(n + 2))
        out = {}
        for i in range(1, n + 1):
            a, b = edges[i], edges[i + 1]
            if a == b:
                continue
            pos = order[a:b]
            rr, cc = pos // W, pos % W
            out[i] = (int(rr.min()), int(cc.min()), int(rr.max()) + 1, int(cc.max()) + 1, int(b - a))
        return out
    tbox = boxes(leaf, len(tree))
    nbox = boxes(nleaf, len(wild))
    specks = drop_specks(leaf, tbox) + drop_specks(nleaf, nbox)
    if specks:
        tbox = boxes(leaf, len(tree))
        nbox = boxes(nleaf, len(wild))

    points = {}
    for lb in labels:
        k = lb.get('region')
        if k and k not in points:
            points[k] = (lb['x'], lb['z'], lb.get('y'))

    blob = bytearray()
    entries = []
    for k in sorted(regs):
        r = regs[k]
        box = None
        if r['level'] == 8:
            i = r['value'] and nlut[r['value']]
            if i and i in nbox:
                r0, c0, r1, c1, n = nbox[i]
                box, mask = (r0, c0, r1, c1), nleaf[r0:r1, c0:c1] == i
        elif k in holds:
            ids = [i for i in holds[k] if i in tbox]
            if ids:
                r0 = min(tbox[i][0] for i in ids); c0 = min(tbox[i][1] for i in ids)
                r1 = max(tbox[i][2] for i in ids); c1 = max(tbox[i][3] for i in ids)
                sel = np.zeros(len(tree) + 1, bool)
                sel[ids] = True
                box, mask = (r0, c0, r1, c1), sel[leaf[r0:r1, c0:c1]]
        e = dict(key=k, name=r['name'], en=english.get(k, ''), kind=KINDS.get(r['level'], f'region.level{r["level"]}'),
                 parent=r['parent'], value=r['value'], town=bool(r['town']), dlc=r['dlc'])
        if box is not None:
            cells = int(mask.sum())
            data = encode_rows(mask_runs(mask), box[2] - box[0])
            e.update(box=list(box), cells=cells, at=len(blob), size=len(data))
            blob += data
        else:
            e.update(box=None, cells=0)
        pt = points.get(k)
        if pt:
            e['point'] = [round(pt[0], 1), round(pt[1], 1)] + ([round(pt[2], 1)] if isinstance(pt[2], (int, float)) else [])
        entries.append(e)

    # ---------------------------------------------------------------- checks
    def at(x, z):
        c = int((x - g['left']) // g['cell'])
        rr = int((g['top'] - z) // g['cell'])
        if not (0 <= c < W and 0 <= rr < H):
            return []
        out = []
        i = int(leaf[rr, c])
        if i:
            out += chain(tree[i - 1]['key'])
        j = int(nleaf[rr, c])
        if j:
            out.append(wild[j - 1]['key'])
        return sorted(out)
    shaped = {e['key'] for e in entries if e['cells']}
    inside = outside = 0
    misses = []
    for lb in labels:
        k = lb.get('region')
        if not k or k not in shaped:
            continue
        if k in at(lb['x'], lb['z']):
            inside += 1
        else:
            outside += 1
            misses.append(lb.get('name') or lb.get('internal'))
    known = []
    for kp in known_points:
        got = at(kp['x'], kp['z'])
        known.append(dict(kp, found=got, same=got == sorted(kp['regions'])))
    check = dict(
        labels=dict(inside=inside, outside=outside, rate=round(inside / max(1, inside + outside), 4),
                    note='map labels (faction nodes) whose place has an outline: is the label inside that place?',
                    outsideNames=misses),
        livePoints=known,
        cellsWithoutPlace=unknown, cellsTakenFromTheirArea=int(fallback.sum()), straySpecksCleared=specks,
    )
    log(f'Check, map labels inside their own place: {inside} of {inside + outside} '
          f'({100 * inside / max(1, inside + outside):.1f} %)')
    for kp in known:
        log(f'Check, {kp["source"]} ({kp["x"]}, {kp["z"]}): the game said {kp["regions"]}, the map gives {kp["found"]}'
              f' -> {"same" if kp["same"] else "DIFFERENT"}')
    grid = dict(cell=g['cell'], cols=W, rows=H, left=g['left'], top=g['top'], centre=list(g['centre']),
                note='row 0 is the north edge; cell (row r, column c) covers x from left + cell*c to left + cell*(c+1) '
                     'and z from top - cell*(r+1) to top - cell*r')
    return entries, bytes(blob), grid, check


def write(out_dir, entries, blob, grid, check, game=''):
    """regions.bin first, then regions.json (the page reloads when either changes)"""
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'regions.bin.tmp'), 'wb') as f:
        f.write(blob)
    os.replace(os.path.join(out_dir, 'regions.bin.tmp'), os.path.join(out_dir, 'regions.bin'))
    settings_mod.write_json_atomic(os.path.join(out_dir, 'regions.json'), dict(
        format=FORMAT, built=datetime.datetime.now().isoformat(timespec='seconds'), builder='studio/build_regions.py',
        game=game,
        source='gamedata bitmapposition rows Bitmap_Region (two byte layers) and Bitmap_Region_Nature; '
               'regioninfo (+ .dlc_01): the number of each place 15 bytes after its name, its parent 13 bytes after',
        cells='regions.bin: for each place, for each row of its box (box = [first row, first column, end row, end column]):'
              ' run count, then per run the gap since the previous run and its length (unsigned LEB128), from the left edge of the box',
        grid=grid, check=check, binBytes=len(blob), count=len(entries),
        withOutline=sum(1 for e in entries if e['cells']), regions=entries))


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', default=os.path.join(HERE, 'data'))
    ap.add_argument('--game', help='game folder (default: from Settings)')
    ap.add_argument('--places', help='places.json for English names (default: from Settings)')
    ap.add_argument('--out', help='folder to write into (default: <data>\\map)')
    a = ap.parse_args(argv)
    s = settings_mod.load(a.data)
    game = a.game or s['gameDir']
    out_dir = a.out or os.path.join(a.data, 'map')
    os.makedirs(out_dir, exist_ok=True)
    english = {}
    try:
        for p in json.load(open(a.places or settings_mod.places_path(s), encoding='utf-8'))['places']:
            if str(p.get('kind', '')).startswith('region') and p.get('english'):
                english[p['key']] = p['english']
    except (OSError, ValueError, KeyError) as ex:
        print('No places.json, places keep their internal names:', ex)
    labels = []
    try:
        labels = json.load(open(os.path.join(a.data, 'map', 'labels.json'), encoding='utf-8'))['labels']
    except (OSError, ValueError, KeyError) as ex:
        print('No labels.json (run build_map.py first): no dots for places without an outline, no check.', ex)
    print('Reading the archive lists of', game)
    ix = build_map.index(game)
    entries, blob, grid, check = build(ix, labels, english)
    write(out_dir, entries, blob, grid, check, game)
    print(f'Wrote regions.json ({len(entries)} places, {sum(1 for e in entries if e["cells"])} with an outline, '
          f'{sum(1 for e in entries if not e["cells"] and e.get("point"))} more as a dot) and regions.bin '
          f'({len(blob) / 1e6:.2f} MB) in {out_dir}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
