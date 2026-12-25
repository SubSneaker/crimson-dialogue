"""Builds the world map for the web tool from the game's own files: data\\map\\tiles\\{level}\\{x}_{y}.webp,
data\\map\\map.json (sizes and the picture <-> world relation) and data\\map\\labels.json (named places).

    python build_map.py                    default game folder (from Settings) and data folder
    python build_map.py --game <folder> --data <folder> --places <places.json> --no-tiles

Read-only on the game folder; the game does not need to run. Takes a few minutes. Re-run after a patch.

Where things come from (details: ..\\re\\inv\\map\\FINDINGS.md):
- The in-game world map is drawn by the game from distance-field pictures, one per layer (land, mountains,
  roads, wagon roads ...), in ui/texture/image/worldmap/cd_worldmap_<layer>_sdf_51200x51200_<col>_<row>.dds,
  25 x 25 tiles of 512 px = 12,800 px. A pixel value of 128 is the edge; above is inside.
- The square they cover is in the field table (gamedata fieldinfo, row 'MainField_UIMap_Texture'): world
  x at the left edge, world z at the top edge, side length in metres (-19456, 8192, 30720 in build 2.05).
  North is up: x grows to the right, z grows upward (falls going down the picture).
- Named places with positions: faction nodes (gamedata factionnode), English names from places.json.
- Check: the faction road paths (gamedata factionwaypoint, 22,678 points) must fall on the drawn roads.
  The result is written into map.json ('check'); a value near 120 is right, near 3 means the relation broke.
"""
import argparse, datetime, io, json, math, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamefiles  # noqa: E402
import settings as settings_mod  # noqa: E402

TEX = 'ui/texture/image/worldmap/'
TAB = 'gamedata/binarystaticinfo__/bin/'
LAYERS = ('land', 'mountain', 'road', 'road_wagon')
ABYSS_LAYERS = ('land', 'abyss_hex', 'abyss_road')
TILE = 512
QUALITY = 80
UPSCALE = 2          # the top level is drawn at twice the stored resolution (distance fields stay sharp)

SEA = (38, 56, 68)
LAND = (203, 190, 158)
COAST = (92, 84, 66)
MOUNT = (160, 139, 108)
ROAD = (122, 84, 52)
WAGON = (160, 64, 44)
ABYSS_BG = (24, 30, 52)
HEX = (120, 160, 220)
SKYROAD = (240, 200, 90)


# ---------------------------------------------------------------- archives

def index(game):
    """path+ext -> entry, DLC entries replacing base ones; only the files this builder needs"""
    out = {}
    for rel, group, dlc in gamefiles.group_folders(game):
        for e in gamefiles.read_pamt(os.path.join(game, rel), group):
            p = e['path'] + e['ext']
            if p.startswith(TEX) or p.startswith(TAB):
                if p not in out or dlc:
                    out[p] = e
    return out


def dds_unpack(raw, usize):
    """Stored texture (archive flags 1: DDS header, then each mip stored plain or as one LZ4 block, the
    stored sizes in the header's reserved words) -> (width, height, top mip bytes) for 8-bit single-channel"""
    import lz4.block
    h, w, _p, _d, mips = struct.unpack_from('<5I', raw, 12)
    pf_flags, fourcc, bits = struct.unpack_from('<I4sI', raw, 80)
    if fourcc != b'\0\0\0\0' or bits != 8:
        raise ValueError(f'unexpected map texture format {fourcc} {bits} bits')
    top = w * h
    if len(raw) == usize:
        return w, h, raw[128:128 + top]
    st = struct.unpack_from('<I', raw, 0x20)[0] or top
    chunk = raw[128:128 + st]
    return w, h, (lz4.block.decompress(chunk, uncompressed_size=top) if st < top else chunk)


def tex(e):
    import numpy as np
    raw = gamefiles.read_raw(e)
    w, h, b = dds_unpack(raw, e['usize'])
    a = np.frombuffer(b, np.uint8).reshape(h, w)
    if (w, h) != (TILE, TILE):           # empty tiles are stored as tiny textures of one value
        a = np.full((TILE, TILE), int(a.mean() + 0.5), np.uint8)
    return a


def table(ix, name):
    h, b = ix.get(TAB + name + '.staticinfoheader'), ix.get(TAB + name + '.staticinfobody')
    if not h or not b:
        return []
    return gamefiles.static_table(gamefiles.read(h), gamefiles.read(b))


def is_206(ix, name):
    """True when the game lays this table out as 2.06 does (names in the header; some tables' fields moved then)"""
    h, b = ix.get(TAB + name + '.staticinfoheader'), ix.get(TAB + name + '.staticinfobody')
    return bool(h and b) and gamefiles._static_table_206(gamefiles.read(h), gamefiles.read(b)) is not None


# ---------------------------------------------------------------- data

def map_square(ix):
    """(left x, top z, side metres) from fieldinfo 'MainField_UIMap_Texture' (DLC table wins)"""
    found = None
    for tn in ('fieldinfo', 'fieldinfo.dlc_01'):
        # game 2.06 put three more values (12 bytes, 0 here) between the top and the side
        side_at = 45 if is_206(ix, tn) else 33
        for k, r in table(ix, tn):
            nm, p = gamefiles.record_name(r)
            if nm == 'MainField_UIMap_Texture':
                f = struct.unpack_from('<6f', r, p + 9) + struct.unpack_from('<f', r, p + side_at)
                found = dict(bounds=f[:4], left=f[4], top=f[5], side=f[6], table=tn)
    if not found:
        raise SystemExit('fieldinfo row MainField_UIMap_Texture not found')
    return found


def tile_set(ix):
    """largest 'cd_worldmap_land_sdf_<N>x<N>' set and its grid size"""
    best = None
    for p in ix:
        if p.startswith(TEX + 'cd_worldmap_land_sdf_') and p.endswith('.dds'):
            tag = p[len(TEX + 'cd_worldmap_land_sdf_'):].split('_')[0]
            if 'x' in tag and tag.split('x')[0].isdigit():
                n = int(tag.split('x')[0])
                if best is None or n > best:
                    best = n
    tag = f'{best}x{best}'
    cols = rows = 0
    for p in ix:
        if p.startswith(TEX + f'cd_worldmap_land_sdf_{tag}_'):
            a, b = p[:-4].rsplit('_', 2)[1:]
            cols, rows = max(cols, int(a) + 1), max(rows, int(b) + 1)
    return tag, cols, rows


def nodes(ix):
    out, base = {}, {}
    for tn in ('factionnode', 'factionnode.dlc_01'):
        pos_at = 48 if is_206(ix, tn) else 51     # game 2.06: the position sits 3 bytes earlier (all 1,855 nodes checked)
        for k, r in table(ix, tn):
            if tn.endswith('dlc_01') and base.get(k) == r:
                continue          # game 2.06: the DLC table repeats many base rows unchanged; a copy stays the base row
            if not tn.endswith('dlc_01'):
                base[k] = r
            nm, p = gamefiles.record_name(r)
            x, y, z = struct.unpack_from('<3f', r, p + pos_at)
            out[k] = dict(key=k, name=nm, x=x, y=y, z=z, dlc=tn.endswith('dlc_01'))
    return [n for n in out.values() if (n['x'] or n['z']) and abs(n['x']) < 1e5 and abs(n['z']) < 1e5]


def waypoints(ix):
    pts, base = [], {}
    for tn in ('factionwaypoint', 'factionwaypoint.dlc_01'):
        for k, r in table(ix, tn):
            if tn.endswith('dlc_01') and base.get(k) == r:
                continue          # game 2.06: the DLC table repeats many base rows unchanged; count each path once
            if not tn.endswith('dlc_01'):
                base[k] = r
            nm, p = gamefiles.record_name(r)
            n = struct.unpack_from('<I', r, p + 13)[0]
            if p + 17 + 12 * n <= len(r):
                pts += [struct.unpack_from('<3f', r, p + 17 + 12 * i) for i in range(n)]
    return pts


KINDS = [('town', ('Village', 'Town', 'City')), ('castle', ('Castle', 'Palace', 'Keep')), ('gate', ('Gate',)),
         ('beacon', ('Beacon',)), ('camp', ('Camp', 'Hideout', 'Den', 'Lair')), ('fort', ('Fort', 'Outpost', 'Watchtower', 'Tower')),
         ('port', ('Port', 'Harbor', 'Harbour', 'Dock', 'Pier')), ('cave', ('Cave', 'Cavern')), ('ruins', ('Ruins', 'Ruin')),
         ('temple', ('Temple', 'Church', 'Cathedral', 'Shrine', 'Monastery', 'Abbey')), ('mine', ('Mine', 'Quarry')),
         ('farm', ('Farm', 'Ranch', 'Orchard', 'Mill', 'Estate'))]


def kind_of(name, town_flag):
    if town_flag:
        return 'town'
    for k, words in KINDS:
        if any(w in name for w in words):
            return k
    return 'place'


# ---------------------------------------------------------------- picture

def render(layers, scale):
    """layers: dict name -> uint8 512x512 distance field; returns RGB uint8 (512*scale)^2"""
    import numpy as np
    from PIL import Image

    def up(a):
        if scale == 1:
            return a.astype(np.float32)
        return np.asarray(Image.fromarray(a).resize((TILE * scale, TILE * scale), Image.BILINEAR), np.float32)

    def cover(v, edge, soft):                      # 0..1 coverage with an anti-aliased edge
        return np.clip((v - edge) / soft + 0.5, 0, 1)[..., None]

    sl = 4.0 / scale                               # field slope: about 4 values per stored pixel
    land = up(layers['land'])
    img = np.empty(land.shape + (3,), np.float32)
    img[:] = SEA
    img = img + (np.array(LAND, np.float32) - img) * cover(land, 128, sl)
    coast = np.clip(1 - np.abs(land - 128) / (2.2 * sl), 0, 1)[..., None] * 0.55
    img = img + (np.array(COAST, np.float32) - img) * coast
    img = img + (np.array(MOUNT, np.float32) - img) * cover(up(layers['mountain']), 128, sl) * 0.8
    img = img + (np.array(ROAD, np.float32) - img) * cover(up(layers['road']), 121, sl)
    img = img + (np.array(WAGON, np.float32) - img) * cover(up(layers['road_wagon']), 121, sl)
    return np.clip(img + 0.5, 0, 255).astype(np.uint8)


def render_abyss(layers, scale):
    """the sky map: the ground dimmed, the hex grid the game draws over the sky areas, the sky routes"""
    import numpy as np
    base = render(dict(land=layers['land'], mountain=np.zeros_like(layers['land']),
                       road=np.zeros_like(layers['land']), road_wagon=np.zeros_like(layers['land'])), scale)
    img = base.astype(np.float32) * 0.45 + np.array(ABYSS_BG, np.float32) * 0.55
    hexv = layers['abyss_hex'].astype(np.float32)
    img = img + (np.array(HEX, np.float32) - img) * np.clip((hexv - 128) / 4.0 + 0.5, 0, 1)[..., None] * 0.35
    img = img + (np.array(SKYROAD, np.float32) - img) * np.clip((layers['abyss_road'].astype(np.float32) - 121) / 4.0 + 0.5, 0, 1)[..., None]
    return np.clip(img + 0.5, 0, 255).astype(np.uint8)


def save_tile(img, path):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not isinstance(img, Image.Image):
        img = Image.fromarray(img)
    if img.size != (TILE, TILE):                  # edge tiles: pad with sea to a full tile
        full = Image.new('RGB', (TILE, TILE), SEA)
        full.paste(img, (0, 0))
        img = full
    img.save(path, 'WEBP', quality=QUALITY, method=4)


def build_tiles(ix, tag, cols, rows, out_dir, top_level, layer_names=LAYERS, draw=render, upscale=UPSCALE,
                sub='tiles'):
    """top level: every source tile drawn at UPSCALE, cut into UPSCALE^2 output tiles; each lower level
    is made from the level above (four tiles -> one)"""
    from PIL import Image
    tiles = os.path.join(out_dir, sub)
    for c in range(cols):
        for r in range(rows):
            layers = {}
            for L in layer_names:
                e = ix.get(f'{TEX}cd_worldmap_{L}_sdf_{tag}_{c}_{r}.dds')
                layers[L] = tex(e) if e else __import__('numpy').zeros((TILE, TILE), 'uint8')
            img = draw(layers, upscale)
            for i in range(upscale):
                for j in range(upscale):
                    save_tile(img[j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE],
                              os.path.join(tiles, str(top_level), f'{c * upscale + i}_{r * upscale + j}.webp'))
        print(f'  column {c + 1}/{cols}', flush=True)
    n = cols * upscale
    for lv in range(top_level - 1, -1, -1):
        m = (n + 1) // 2
        for x in range(m):
            for y in range(m):
                big = Image.new('RGB', (2 * TILE, 2 * TILE), SEA)
                for i in range(2):
                    for j in range(2):
                        p = os.path.join(tiles, str(lv + 1), f'{2 * x + i}_{2 * y + j}.webp')
                        if os.path.exists(p):
                            big.paste(Image.open(p).convert('RGB'), (i * TILE, j * TILE))
                save_tile(big.resize((TILE, TILE), Image.LANCZOS), os.path.join(tiles, str(lv), f'{x}_{y}.webp'))
        print(f'  level {lv}: {m} x {m} tiles', flush=True)
        n = m


def road_check(ix, tag, cols, rows, sq, pts):
    """mean road value under the waypoint points (about 120 when right) and over the whole picture"""
    import numpy as np
    full = cols * TILE
    mpp = sq['side'] / full
    cache, vals = {}, []
    for x, _y, z in pts:
        px, py = (x - sq['left']) / mpp, (sq['top'] - z) / mpp
        if not (0 <= px < full and 0 <= py < rows * TILE):
            continue
        c, r = int(px) // TILE, int(py) // TILE
        if (c, r) not in cache:
            e = ix.get(f'{TEX}cd_worldmap_road_sdf_{tag}_{c}_{r}.dds')
            cache[(c, r)] = tex(e) if e else np.zeros((TILE, TILE), np.uint8)
        vals.append(int(cache[(c, r)][int(py) % TILE, int(px) % TILE]))
    bg = float(np.mean([a.mean() for a in cache.values()])) if cache else 0.0
    return dict(points=len(vals), meanRoadValueAtPaths=round(float(np.mean(vals)), 1) if vals else None,
                meanRoadValueInSameTiles=round(bg, 1), ok=bool(vals) and float(np.mean(vals)) > 90)


# ---------------------------------------------------------------- main

def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', default=os.path.join(HERE, 'data'))
    ap.add_argument('--game', help='game folder (default: from Settings)')
    ap.add_argument('--places', help='places.json for English names (default: from Settings)')
    ap.add_argument('--no-tiles', action='store_true', help='only map.json and labels.json')
    ap.add_argument('--only', choices=('main', 'abyss'), help='draw the tiles of one map only')
    a = ap.parse_args(argv)
    s = settings_mod.load(a.data)
    game = a.game or s['gameDir']
    out_dir = os.path.join(a.data, 'map')
    os.makedirs(out_dir, exist_ok=True)

    print('Reading the archive lists of', game)
    ix = index(game)
    sq = map_square(ix)
    tag, cols, rows = tile_set(ix)
    full_stored = cols * TILE
    full = full_stored * UPSCALE            # main map, full resolution (labels' onMap test)
    mpp = sq['side'] / full
    print(f'Map square: left x {sq["left"]}, top z {sq["top"]}, side {sq["side"]} m; tiles {tag} {cols}x{rows}')

    pts = waypoints(ix)
    chk = road_check(ix, tag, cols, rows, sq, pts)
    print('Check against road paths:', chk)
    if not chk['ok']:
        print('WARNING: the road paths do not fall on the drawn roads; the picture <-> world relation is wrong '
              'for this game version. Read ..\\re\\inv\\map\\FINDINGS.md before using the map.')

    L, T, S = sq['left'], sq['top'], sq['side']
    plans = [  # name, title, sub folder, layers, drawing, upscale
        ('main', 'Continent of Pywel (main world map)', 'tiles', LAYERS, render, UPSCALE),
        ('abyss', 'The Abyss (sky islands above the continent; same x, z; places there are 1,100+ m higher)',
         'tiles_abyss', ABYSS_LAYERS, render_abyss, 1),
    ]
    entries, total_all = [], 0
    for name, title, sub, lnames, draw, up in plans:
        top = int(math.ceil(math.log2(full_stored * up / TILE)))
        fullp = full_stored * up
        m = S / fullp
        if not a.no_tiles and (a.only is None or a.only == name):
            print(f'Drawing {name} tiles (a few minutes) ...')
            build_tiles(ix, tag, cols, rows, out_dir, top, lnames, draw, up, sub)
        levels = []
        for lv in range(top + 1):
            size = fullp // (2 ** (top - lv))
            levels.append(dict(level=lv, width=size, height=size, tilesX=-(-size // TILE), tilesY=-(-size // TILE),
                               metresPerPixel=round(S / size, 6)))
        total = 0
        for root, _d, files in os.walk(os.path.join(out_dir, sub)):
            total += sum(os.path.getsize(os.path.join(root, f)) for f in files)
        total_all += total
        entries.append(dict(
            name=name, title=title,
            tiles=sub + '/{level}/{x}_{y}.webp', tileSize=TILE, minLevel=0, maxLevel=top, levels=levels,
            width=fullp, height=fullp, tileBytes=total,
            note_pixels='Pixel (px, py) counts from the top-left corner of the full-resolution (max level) picture; '
                        'px to the right, py downward; pixel i covers [i, i+1). At level L divide by 2^(maxLevel-L). '
                        'Edge tiles are padded with sea colour.',
            metresPerPixel=m,
            transform=dict(ax=m, bx=0.0, cx=L, az=0.0, bz=-m, cz=T,
                           formula='x = ax*px + bx*py + cx ; z = az*px + bz*py + cz'),
            inverse=dict(apx=1 / m, bpx=0.0, cpx=-L / m, apy=0.0, bpy=-1 / m, cpy=T / m,
                         formula='px = apx*x + bpx*z + cpx ; py = apy*x + bpy*z + cpy'),
            worldBounds=dict(xMin=L, xMax=L + S, zMin=T - S, zMax=T),
            playableBounds=dict(zip(('xMin', 'zMin', 'xMax', 'zMax'), sq['bounds']), source='fieldinfo ' + sq['table']),
            north='up (z grows toward the top of the picture; x grows to the right)',
            units='metres, the same x and z the plugin reads from the player (height y is not shown)',
            source=dict(game=game, tiles=f'{TEX}cd_worldmap_<layer>_sdf_{tag}_<col>_<row>.dds', layers=list(lnames),
                        square=f'gamedata fieldinfo row MainField_UIMap_Texture ({sq["table"]})'),
            check=chk,
        ))
    meta = dict(built=datetime.datetime.now().isoformat(timespec='seconds'), builder='studio/build_map.py',
                totalTileBytes=total_all, maps=entries)
    settings_mod.write_json_atomic(os.path.join(out_dir, 'map.json'), meta)

    # labels
    places_file = a.places or settings_mod.places_path(s)
    allp = []
    try:
        allp = json.load(open(places_file, encoding='utf-8'))['places']
    except OSError as ex:
        print('No places.json, labels get internal names only:', ex)
    P = {p['key']: p for p in allp if str(p.get('kind', '')).startswith('region')}   # keys repeat across kinds
    by_node = {p['key']: p for p in allp if p.get('kind') == 'node'}
    labels = []
    for n in nodes(ix):
        pl = by_node.get(n['key'], {})
        reg = P.get(pl.get('region')) if pl.get('region') else None
        eng = pl.get('english') or ''
        area = None
        r = reg
        while r and r.get('parent'):
            r = P.get(r['parent'])
            if r and r.get('kind') == 'region.area':
                area = r.get('english'); break
        px = (n['x'] - L) / mpp; py = (T - n['z']) / mpp
        labels.append(dict(key=n['key'], name=eng, internal=n['name'],
                           kind=kind_of(n['name'], reg.get('town_flag') if reg else 0),
                           x=round(n['x'], 1), y=round(n['y'], 1), z=round(n['z'], 1),
                           region=pl.get('region'), area=area, dlc=n['dlc'],
                           onMap=bool(0 <= px < full and 0 <= py < full)))
    settings_mod.write_json_atomic(os.path.join(out_dir, 'labels.json'), dict(
        built=meta['built'], source='gamedata factionnode (+ .dlc_01): position 51 bytes after the name; '
        'English name from places.json (region named Region_ + node name)', count=len(labels),
        withEnglishName=sum(1 for l in labels if l['name']), labels=labels))
    print(f'Wrote map.json, labels.json ({len(labels)} places, {sum(1 for l in labels if l["name"])} with English names), '
          f'tiles {meta["totalTileBytes"] / 1e6:.1f} MB in {out_dir}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
