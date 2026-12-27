/* CDBanter Studio: small maps of the game's places next to the place pickers ("The player is inside one / none of these
   places", "Entering / Leaving a place", the drawn areas) and "Where this can play" for a whole dialogue or rotation.
   Loaded after map.js and uses its helpers (loadMapInfo, mapOfLayer, toPx, kindRank, MAP_FONT, PLAIN_MAP) and app.js's
   api(), S, areaById, rotationById.

   The outlines come from /api/places (regionmap.py): the game's own region map, cells of 10 m, joined into bigger cells for
   a small view. They are asked for only while a preview is on the screen, and answers are kept, so typing in the editor
   stays quick. Everything is drawn on one <canvas> per preview, like the Map page. */
'use strict';

// ------------------------------------------------------------------ answers from /api/places (kept, most recent 80)
const PP_ANSWERS = new Map();
function ppAsk(path, body) {
  const key = path + ' ' + JSON.stringify(body);
  let p = PP_ANSWERS.get(key);
  if (p) { PP_ANSWERS.delete(key); PP_ANSWERS.set(key, p); return p; }
  p = api('POST', path, body).catch(e => { PP_ANSWERS.delete(key); throw e; });
  PP_ANSWERS.set(key, p);
  while (PP_ANSWERS.size > 80) PP_ANSWERS.delete(PP_ANSWERS.keys().next().value);
  return p;
}
// drawn areas change shape on the Map page: their versions go into the request so a changed area is asked for again
const ppAreaStamp = (ids) => (ids || []).map(id => { const a = areaById(id); return a ? (a.updatedMs || 0) + ':' + (a.radius || (a.points || []).length) : 'x'; }).join(',');
const ppPlaceFields = (w) => { const o = {}; for (const k of ['inRegions', 'notInRegions', 'inAreas', 'notInAreas']) if (w && Array.isArray(w[k]) && w[k].length) o[k] = w[k]; return o; };
const PP_TRIGGERS = ['enter_region', 'leave_region', 'enter_area', 'leave_area', 'near_point'];
const ppTrigger = (t) => (t && PP_TRIGGERS.includes(t.kind) ? t : { kind: (t && t.kind) || '' });

// ------------------------------------------------------------------ drawing
const PP_TILES = new Map();          // url -> {img, ok, bad}
const ppViews = new Set();           // redraw functions of the previews on the screen
function ppTile(url) {
  let t = PP_TILES.get(url);
  if (!t) {
    t = { img: new Image(), ok: false, bad: false };
    t.img.onload = () => { t.ok = true; ppViews.forEach(f => f()); };
    t.img.onerror = () => { t.bad = true; };
    t.img.src = url; PP_TILES.set(url, t);
    if (PP_TILES.size > 400) for (const k of [...PP_TILES.keys()].slice(0, 100)) PP_TILES.delete(k);
  }
  return t;
}
let ppCss = {}, ppCssAt = 0;
function ppVar(n) {
  const now = performance.now();
  if (now - ppCssAt > 800) { ppCss = {}; ppCssAt = now; }
  if (!(n in ppCss)) ppCss[n] = getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#888';
  return ppCss[n];
}
try { matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { ppCss = {}; ppViews.forEach(f => f()); }); } catch (e) { /* old browsers */ }

// One view: a map (tiles), a box of the world to show, and what to draw on it.
// st: {W, H, dpr, map, s, ox, oy}; screen = (map pixel - o) * s
function ppFit(st, box) {
  const m = st.map, a = toPx(m, box[0], box[3]), b = toPx(m, box[2], box[1]);
  const x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
  const s = Math.min(st.W / Math.max(1, x1 - x0), st.H / Math.max(1, y1 - y0)) * 0.86;
  st.s = s; st.ox = (x0 + x1) / 2 - st.W / 2 / s; st.oy = (y0 + y1) / 2 - st.H / 2 / s;
}
const ppWS = (st, x, z) => { const p = toPx(st.map, x, z); return [(p[0] - st.ox) * st.s, (p[1] - st.oy) * st.s]; };
const ppSW = (st, sx, sy) => { const t = st.map.toWorld, px = st.ox + sx / st.s, py = st.oy + sy / st.s; return [t[0] * px + t[1] * py + t[2], t[3] * px + t[4] * py + t[5]]; };

function ppDrawTiles(ctx, st) {
  const m = st.map, lv = m.levels || [];
  if (!lv.length) { ctx.fillStyle = ppVar('--surface-3'); ctx.fillRect(0, 0, st.W, st.H); return; }
  const want = m.width * st.s * st.dpr;
  let i = lv.findIndex(l => l.width >= want); if (i < 0) i = lv.length - 1;
  const [ex0, ey0] = [(0 - st.ox) * st.s, (0 - st.oy) * st.s], [ex1, ey1] = [(m.width - st.ox) * st.s, (m.height - st.oy) * st.s];
  ctx.save(); ctx.beginPath(); ctx.rect(ex0, ey0, ex1 - ex0, ey1 - ey0); ctx.clip();
  const level = (l) => {
    const k = l.width / m.width, ts = l.tileSize || m.tileSize, span = ts / k;
    const x0 = Math.max(0, Math.floor(st.ox / span)), y0 = Math.max(0, Math.floor(st.oy / span));
    const x1 = Math.min(l.cols - 1, Math.floor((st.ox + st.W / st.s) / span)), y1 = Math.min(l.rows - 1, Math.floor((st.oy + st.H / st.s) / span));
    for (let ty = y0; ty <= y1; ty++) for (let tx = x0; tx <= x1; tx++) {
      const t = ppTile(l.url.replace('{x}', tx).replace('{y}', ty));
      if (!t.ok) continue;
      const sx = (tx * span - st.ox) * st.s, sy = (ty * span - st.oy) * st.s;
      ctx.drawImage(t.img, Math.floor(sx), Math.floor(sy), Math.ceil(t.img.naturalWidth / k * st.s) + 1, Math.ceil(t.img.naturalHeight / k * st.s) + 1);
    }
  };
  level(lv[0]);
  if (i > 1) level(lv[Math.max(1, i - 2)]);
  if (i > 0) level(lv[i]);
  ctx.restore();
}

// The cells of one shape ([[row, start, end, ...], ...] in joined cells of `step`) as a small picture, one pixel a cell.
const ppMasks = new WeakMap();
function ppMask(rows) {
  if (!rows || !rows.length) return null;
  let m = ppMasks.get(rows);
  if (m) return m;
  let r0 = Infinity, r1 = -Infinity, c0 = Infinity, c1 = -Infinity;
  for (const row of rows) { r0 = Math.min(r0, row[0]); r1 = Math.max(r1, row[0]); c0 = Math.min(c0, row[1]); c1 = Math.max(c1, row[row.length - 1]); }
  const w = c1 - c0, h = r1 - r0 + 1;
  const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
  const g = cv.getContext('2d'), img = g.createImageData(w, h), px = new Uint32Array(img.data.buffer);
  for (const row of rows) { const o = (row[0] - r0) * w - c0; for (let k = 1; k < row.length; k += 2) px.fill(0xffffffff, o + row[k], o + row[k + 1]); }
  g.putImageData(img, 0, 0);
  m = { cv, r0, c0, w, h };
  ppMasks.set(rows, m);
  return m;
}
function ppScratch(st) {
  const W = Math.round(st.W * st.dpr), H = Math.round(st.H * st.dpr);
  if (!st.scratch || st.scratch[0].width !== W || st.scratch[0].height !== H) {
    st.scratch = [0, 1].map(() => { const c = document.createElement('canvas'); c.width = W; c.height = H; return c; });
  }
  return st.scratch;
}
const ppHatches = new Map();
function ppHatch(ctx, colour, dpr) {
  const key = colour + dpr;
  if (!ppHatches.has(key)) {
    const n = Math.round(8 * dpr), c = document.createElement('canvas'); c.width = c.height = n;
    const g = c.getContext('2d'); g.strokeStyle = colour; g.lineWidth = Math.max(1, 1.6 * dpr); g.beginPath();
    for (const o of [-n, 0, n]) { g.moveTo(o, n); g.lineTo(o + n, 0); }
    g.stroke(); ppHatches.set(key, c);
  }
  return ctx.createPattern(ppHatches.get(key), 'repeat');
}
// Paint one set of cells: look 'fill' (tinted inside + edge), 'hatch' (hatched inside + edge), 'peek' (faint inside +
// edge), 'line' (edge only). The edge is drawn round the outside of the cells, so it stays crisp at any size.
function ppPaint(ctx, st, grid, step, rows, colour, look) {
  const mask = ppMask(rows); if (!mask) return null;
  const k = grid.cell * step;
  const [sx0, sy0] = ppWS(st, grid.left + mask.c0 * k, grid.top - mask.r0 * k);
  const [sx1, sy1] = ppWS(st, grid.left + (mask.c0 + mask.w) * k, grid.top - (mask.r0 + mask.h) * k);
  if (sx1 < -4 || sy1 < -4 || sx0 > st.W + 4 || sy0 > st.H + 4) return [sx0, sy0, sx1, sy1];
  const d = st.dpr, [A, B] = ppScratch(st), a = A.getContext('2d'), b = B.getContext('2d');
  for (const g of [a, b]) { g.setTransform(1, 0, 0, 1, 0, 0); g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1; g.clearRect(0, 0, A.width, A.height); }
  a.imageSmoothingEnabled = false;
  a.drawImage(mask.cv, sx0 * d, sy0 * d, Math.max(1, (sx1 - sx0) * d), Math.max(1, (sy1 - sy0) * d));
  const t = (look === 'line' ? 2 : 1.6) * d, q = t * 0.7;
  for (const [dx, dy] of [[t, 0], [-t, 0], [0, t], [0, -t], [q, q], [-q, q], [q, -q], [-q, -q]]) b.drawImage(A, dx, dy);
  b.globalCompositeOperation = 'destination-out'; b.drawImage(A, 0, 0);
  b.globalCompositeOperation = 'source-in'; b.fillStyle = colour; b.fillRect(0, 0, B.width, B.height);
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (look !== 'line') {
    a.globalCompositeOperation = 'source-in';
    a.fillStyle = look === 'hatch' ? ppHatch(a, colour, d) : colour; a.fillRect(0, 0, A.width, A.height);
    ctx.globalAlpha = look === 'hatch' ? 0.8 : look === 'peek' ? 0.14 : 0.24;
    ctx.drawImage(A, 0, 0);
  }
  ctx.globalAlpha = 1; ctx.drawImage(B, 0, 0);
  ctx.restore();
  return [sx0, sy0, sx1, sy1];
}
function ppLabel(ctx, text, x, y, colour, size = 12, weight = '600') {
  ctx.font = `${weight} ${size}px ${MAP_FONT}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.lineWidth = 3.5; ctx.lineJoin = 'round'; ctx.strokeStyle = ppVar('--surface-2'); ctx.strokeText(text, x, y);
  ctx.fillStyle = colour || ppVar('--text'); ctx.fillText(text, x, y);
  const w = ctx.measureText(text).width + 8;
  return [x - w / 2, y - size * 0.75, x + w / 2, y + size * 0.75];
}
const ppHits = (placed, b) => placed.some(p => p[0] < b[2] && p[2] > b[0] && p[1] < b[3] && p[3] > b[1]);
function ppDot(ctx, st, x, z, colour, name, placed) {
  const [sx, sy] = ppWS(st, x, z);
  ctx.beginPath(); ctx.arc(sx, sy, 9, 0, Math.PI * 2); ctx.fillStyle = colour; ctx.globalAlpha = 0.18; ctx.fill(); ctx.globalAlpha = 1;
  ctx.beginPath(); ctx.arc(sx, sy, 4.5, 0, Math.PI * 2); ctx.fillStyle = colour; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = ppVar('--surface-2'); ctx.stroke();
  if (name) { const b = ppLabel(ctx, name, sx, sy - 16, ppVar('--text'), 12, '650'); placed.push(b, [sx - 10, sy - 10, sx + 10, sy + 10]); }
}
// Place names of the map for orientation: the bigger places first, none on top of another or of the shapes' names.
function ppOrientation(ctx, st, placed) {
  const labs = S.mapInfo?.ok ? S.mapInfo.labels : [];
  const mpp = st.map.metresPerPixel / st.s;
  const minRank = mpp > 25 ? 1 : mpp > 9 ? 2 : mpp > 3.5 ? 3 : 4;
  const cand = [];
  for (const l of labs) {
    if (l.map && st.map.id && l.map !== st.map.id) continue;
    const r = kindRank(l.kind); if (r > minRank) continue;
    const [sx, sy] = ppWS(st, l.x, l.z);
    if (sx < 20 || sy < 12 || sx > st.W - 20 || sy > st.H - 12) continue;
    cand.push({ l, r, sx, sy });
  }
  cand.sort((a, b) => a.r - b.r);
  let n = 0;
  for (const c of cand) {
    ctx.font = `500 11.5px ${MAP_FONT}`;
    const w = ctx.measureText(c.l.name).width + 8, box = [c.sx - w / 2, c.sy - 8, c.sx + w / 2, c.sy + 8];
    if (ppHits(placed, box)) continue;
    placed.push(box);
    ctx.beginPath(); ctx.arc(c.sx, c.sy + 9, 1.6, 0, Math.PI * 2); ctx.fillStyle = ppVar('--text-2'); ctx.fill();
    ppLabel(ctx, c.l.name, c.sx, c.sy, ppVar('--text-2'), 11.5, '500');
    if (++n >= (st.W > 420 ? 22 : 12)) break;
  }
}
// Draw a whole preview. layers: [{rows, look, colour, name, dots: [[x, z, name, sky]]}] drawn in order; names after.
function ppRender(ctx, st, grid, step, layers) {
  ctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
  ctx.fillStyle = ppVar('--surface-3'); ctx.fillRect(0, 0, st.W, st.H);
  if (!st.map.plain) ppDrawTiles(ctx, st);
  const placed = [], names = [];
  for (const L of layers) {
    const box = grid && L.rows && L.rows.length ? ppPaint(ctx, st, grid, step, L.rows, L.colour, L.look) : null;
    if (box && L.name) names.push({ box, L });
  }
  for (const L of layers) for (const d of L.dots || []) ppDot(ctx, st, d[0], d[1], L.colour, d[2], placed);
  for (const { box, L } of names) {
    const cx = Math.max(40, Math.min(st.W - 40, (box[0] + box[2]) / 2)), cy = Math.max(14, Math.min(st.H - 14, (box[1] + box[3]) / 2));
    ctx.font = `650 12.5px ${MAP_FONT}`;
    const w = ctx.measureText(L.name).width + 8, b = [cx - w / 2, cy - 9, cx + w / 2, cy + 9];
    if (ppHits(placed, b)) continue;
    placed.push(ppLabel(ctx, L.name, cx, cy, L.ink || L.colour, 12.5, '650'));
  }
  ppOrientation(ctx, st, placed);
}
// The map a preview is drawn on: the sky islands map when everything shown is up there, else the ground map.
function ppMapFor(skyOnly) {
  const m = skyOnly ? mapOfLayer('sky') : mapOfLayer('ground');
  return m || (S.mapInfo?.ok && S.mapInfo.maps[0]) || PLAIN_MAP;
}
const ppSize = (km2) => !km2 ? '' : km2 >= 10 ? Math.round(km2).toLocaleString() + ' km²' : km2 >= 1 ? km2.toFixed(1) + ' km²'
  : 'about ' + Math.round(Math.sqrt(km2 * 1e6) / 10) * 10 + ' m across';

// A canvas that follows its box's size and redraws on demand; `paint(ctx, st)` does the drawing.
function ppCanvas(wrap, cv, paint) {
  const st = { W: 0, H: 0, dpr: 1, map: PLAIN_MAP, s: 1, ox: 0, oy: 0 };
  let frame = 0;
  const draw = () => { frame = 0; if (!cv.value || !st.W) return; paint(cv.value.getContext('2d'), st); };
  const req = () => { if (!frame) frame = requestAnimationFrame(draw); };
  function resize() {
    if (!wrap.value || !cv.value) return;
    const r = wrap.value.getBoundingClientRect();
    st.W = Math.max(60, Math.round(r.width)); st.H = Math.max(60, Math.round(r.height)); st.dpr = window.devicePixelRatio || 1;
    cv.value.width = Math.round(st.W * st.dpr); cv.value.height = Math.round(st.H * st.dpr);
    cv.value.style.width = st.W + 'px'; cv.value.style.height = st.H + 'px';
    req();
  }
  const ro = new ResizeObserver(resize);
  watch(wrap, (el, old) => { if (old) ro.unobserve(old); if (el) { ro.observe(el); resize(); } }, { flush: 'post' });  // the box may come later (v-if)
  onMounted(() => { if (wrap.value) { ro.observe(wrap.value); resize(); } ppViews.add(req); });
  onBeforeUnmount(() => { ro.disconnect(); ppViews.delete(req); if (frame) cancelAnimationFrame(frame); });
  return { st, req };
}
// Open the Map page on what a preview shows (the same shapes, finer), from where the user can look around.
async function ppOpenMap(path, body, title, box, sky, mode) {
  let d = null;
  try { d = await ppAsk(path, Object.assign({}, body, { budget: 1400 })); } catch (e) { toast(e.message, true); return; }
  S.mapShow = { title, path, data: d, mode: mode || 'in' };
  const m = ppMapFor(sky);
  S.mapId = m.id || S.mapId;
  S.mapFocus = { box: box || d.fit };
  S.tab = 'map';
}

// ------------------------------------------------------------------ the preview next to one picker
const PlacePreview = {
  props: { keys: Array, areas: Array, peek: null, peekArea: null, mode: { type: String, default: 'in' }, title: String },
  setup(p) {
    const wrap = ref(null), cv = ref(null);
    const ui = reactive({ data: null, err: '', busy: false, loaded: !!S.mapInfo });
    const want = computed(() => {
      const keys = (p.keys || []).filter(k => k !== '' && k != null), areas = p.areas || [];
      const peek = p.peek != null && p.peek !== '' && !keys.includes(p.peek) ? p.peek : null;
      const peekArea = p.peekArea && !areas.includes(p.peekArea) ? p.peekArea : null;
      if (!keys.length && !areas.length && peek == null && !peekArea) return null;
      return { keys, areas, peek, peekArea, budget: 520, v: ppAreaStamp(areas.concat(peekArea ? [peekArea] : [])) };
    });
    const colours = () => ({ picked: p.mode === 'out' ? ppVar('--map-ink') : ppVar('--map-pick'), peek: ppVar('--map-ink') });
    const { st, req } = ppCanvas(wrap, cv, (ctx, st) => {
      const d = ui.data, c = colours();
      const shapes = d ? d.shapes : [];
      st.map = ppMapFor(shapes.length && shapes.every(s => s.sky || (!s.outline && s.dots.length && s.dots.every(x => x[3]))));
      if (d && d.fit) ppFit(st, d.fit); else ppFit(st, [-16000, -9000, 2000, 5000]);
      const layers = shapes.map(s => ({
        rows: s.rows, dots: s.dots, name: s.name, colour: s.role === 'peek' ? c.peek : c.picked,
        ink: s.role === 'peek' ? ppVar('--text') : p.mode === 'out' ? ppVar('--text') : ppVar('--accent-ink'),
        look: s.role === 'peek' ? 'peek' : p.mode === 'out' ? 'hatch' : 'fill',
      }));
      ppRender(ctx, st, d && d.grid, d ? d.step : 1, layers);
    });
    let tm = null, no = 0;
    watch(() => JSON.stringify(want.value), () => {
      clearTimeout(tm);
      const body = want.value;
      if (!body) { ui.data = null; ui.err = ''; req(); return; }
      tm = setTimeout(async () => {
        const my = ++no; ui.busy = true;
        try {
          const d = await ppAsk('/api/places/preview', body);
          if (my !== no) return;
          if (!d.ok) { ui.err = d.message; ui.data = null; } else { ui.err = ''; ui.data = d; }
        } catch (e) { if (my === no) ui.err = e.message; } finally { if (my === no) { ui.busy = false; req(); } }
      }, body.peek != null || body.peekArea ? 60 : 0);
    }, { immediate: true });
    onMounted(async () => { await loadMapInfo(); ui.loaded = true; req(); });
    watch(() => [S.theme, S.mapInfo], () => { ppCss = {}; req(); });
    const peeked = computed(() => ui.data?.shapes.find(s => s.role === 'peek') || null);
    const picked = computed(() => (ui.data?.shapes || []).filter(s => s.role === 'picked'));
    const caption = computed(() => {
      const pk = peeked.value;
      if (pk) return `“${pk.name}”${pk.outline ? ' · ' + ppSize(pk.km2) : pk.dots.length ? ' · no outline in the game’s map data, the dot shows where it is' : ' · not on the map'} · not picked yet`;
      const xs = picked.value;
      if (!xs.length) return p.mode === 'out' ? 'Pick the places it must not play in; they show here hatched.' : 'Pick a place to see where it is on the map.';
      const one = xs.length === 1 ? xs[0] : null;
      const lead = p.mode === 'out' ? 'Hatched: it does not play there' : one ? `“${one.name}”` : `${xs.length} places`;
      const size = one && one.outline ? ' · ' + ppSize(one.km2) : '';
      const dots = xs.filter(s => !s.outline);
      return lead + size + (dots.length ? ` · ${dots.length === 1 ? '“' + dots[0].name + '” has' : dots.length + ' have'} no outline in the game’s map data${dots.some(s => s.dots.length) ? ' (a dot shows where)' : ''}` : '');
    });
    const empty = computed(() => !want.value);
    function open() {
      if (!want.value || !ui.data) return;
      const names = (ui.data.shapes || []).map(s => s.name);
      const sky = ui.data.shapes.length && ui.data.shapes.every(s => s.sky || (!s.outline && s.dots.length && s.dots.every(x => x[3])));
      ppOpenMap('/api/places/preview', want.value, names.length > 3 ? names.slice(0, 3).join(', ') + ' and ' + (names.length - 3) + ' more' : names.join(', '), ui.data.fit, sky, p.mode);
    }
    return { S, wrap, cv, ui, caption, empty, open, st };
  },
  template: `<div class="pp" :class="{out: mode==='out'}">
    <div class="pp-map" ref="wrap" :class="{none: empty}" @click="open" :title="empty ? '' : 'Open the map here'">
      <canvas ref="cv" role="img" :aria-label="caption"></canvas>
      <span class="pp-busy" v-if="ui.busy" aria-hidden="true"></span>
      <button type="button" class="btn icon sm pp-open" v-if="!empty && ui.data" @click.stop="open" title="Open the map here" aria-label="Open the map here"><Icon name="map" /></button>
    </div>
    <div class="pp-cap small" :class="{err: ui.err}">{{ ui.err || caption }}</div>
  </div>`,
};

// One spot of the world on a small map: where a scene of the game stands (CatInfo).
const SpotMap = {
  props: { x: Number, y: Number, z: Number, name: String },
  setup(p) {
    const wrap = ref(null), cv = ref(null);
    const sky = computed(() => p.y >= (S.mapInfo?.heights?.split ?? 1400));
    const box = () => [p.x - 700, p.z - 700, p.x + 700, p.z + 700];
    const { req } = ppCanvas(wrap, cv, (ctx, st) => {
      st.map = ppMapFor(sky.value);
      ppFit(st, box());
      ppRender(ctx, st, null, 1, [{ rows: null, dots: [[p.x, p.z, '']], colour: ppVar('--map-pick') }]);
    });
    onMounted(async () => { await loadMapInfo(); req(); });
    watch(() => [p.x, p.z, S.theme, S.mapInfo], () => { ppCss = {}; req(); });
    return { wrap, cv };
  },
  template: `<div class="pp"><div class="pp-map none" ref="wrap"><canvas ref="cv" role="img" :aria-label="'Where “' + name + '” is on the map'"></canvas></div></div>`,
};

// A place picker (or a drawn-area picker) with its preview beside it: what SpecField shows for those fields. The map is
// the place picker's details panel (it shows the place under the mouse or the arrow keys), so its KeyPicker has none.
const PlaceField = {
  components: { PlacePreview, KeyPicker },
  props: { modelValue: Array, def: Object, field: String, owner: Object, placeholder: String, areas: Boolean },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const peek = ref(null);
    const mode = computed(() => /^when\.notIn/.test(p.field || '') ? 'out' : 'in');
    return { peek, mode, set: (v) => emit('update:modelValue', v) };
  },
  template: `<div class="pp-pair"><div class="pp-grid">
    <div class="pp-pick">
      <AreaPicker v-if="areas" :model-value="modelValue || []" @update:model-value="set" @peek="peek = $event" :field="field" :owner="owner" />
      <KeyPicker v-else type="region" :model-value="modelValue || []" @update:model-value="set" @peek="peek = $event" :placeholder="placeholder" :info="false" />
    </div>
    <PlacePreview v-if="areas" :areas="modelValue || []" :peek-area="peek" :mode="mode" />
    <PlacePreview v-else :keys="modelValue || []" :peek="peek" :mode="mode" />
  </div></div>`,
};

// ------------------------------------------------------------------ "Where this can play"
// The rules a dialogue or a rotation plays by, as far as places go: its start and its place conditions; for a rotation
// also each member's own (in the rotation, and the dialogue's own when "its own conditions count too").
function ppRuleOf(kind, item) {
  if (!item) return null;
  if (kind === 'rotation') {
    const ro = rotationById(item.id);
    const members = [];
    for (const m of ro?.members || []) {
      const own = ppPlaceFields(m.when);
      if (m.type === 'conversation') {
        const c = m.ownWhen ? S.convs.find(x => x.id === m.id) : null;
        members.push([own, c ? ppPlaceFields(c.when) : {}]);
      } else if (m.type === 'pack' && m.ownWhen) {
        const cs = S.convs.filter(c => c.pack === m.id);
        if (!cs.length) members.push([own]);
        for (const c of cs) members.push([own, ppPlaceFields(c.when)]);
      } else members.push([own]);
    }
    const anyOwn = members.some(ws => ws.some(w => Object.keys(w).length));
    return { title: '', body: { trigger: ppTrigger(item.trigger), when: ppPlaceFields(item.when), members: anyOwn ? members : null } };
  }
  // a dialogue in a rotation: the rotation's place rules (and this one's own in it) decide, with the rotation's start - or,
  // when it plays at its own start there (web tool 0.8.0, CONTRACT.md 6l: made for a particular moment of the rotation's
  // start, or another kind of start), with its own starts (as typed right now)
  const ro = S.rotations.find(r => (r.members || []).some(m => (m.type === 'conversation' && m.id === item.id) || (m.type === 'pack' && m.id === item.pack)));
  if (ro) {
    const m = ro.members.find(x => x.type === 'conversation' && x.id === item.id) || ro.members.find(x => x.type === 'pack' && x.id === item.pack);
    const y = roleIn(item, ro.id, CDBLogic.convTriggers(item));
    const own = y.role !== 'backup';
    const trigs = own ? (y.ownStarts || []).map(x => ppTrigger(x.trigger)).concat(y.alsoBackup ? [ppTrigger(ro.trigger)] : []) : [ppTrigger(ro.trigger)];
    const body = { trigger: trigs[0] || ppTrigger(ro.trigger), when: ppPlaceFields(ro.when), members: [[ppPlaceFields(m.when), m.ownWhen ? ppPlaceFields(item.when) : {}]] };
    if (trigs.length > 1) body.extraTriggers = trigs.slice(1);
    return { title: ro.name, rotationId: ro.id, ownStart: own, body };
  }
  const extras = (item.extraTriggers || []).map(ppTrigger);
  const body = { trigger: ppTrigger(item.trigger), when: ppPlaceFields(item.when), members: null };
  if (extras.length) body.extraTriggers = extras;
  return { title: '', body };
}

const PlayWhere = {
  props: { kind: { type: String, default: 'conv' }, item: Object },
  setup(p) {
    const wrap = ref(null), cv = ref(null);
    const ui = reactive({ data: null, err: '', busy: false });
    const rule = computed(() => ppRuleOf(p.kind, p.item));
    const want = computed(() => {
      const r = rule.value; if (!r) return null;
      const ids = [].concat(r.body.when.inAreas || [], r.body.when.notInAreas || [], r.body.trigger.areas || []);
      for (const et of r.body.extraTriggers || []) ids.push(...(et.areas || []));
      for (const ws of r.body.members || []) for (const w of ws) ids.push(...(w.inAreas || []), ...(w.notInAreas || []));
      return Object.assign({}, r.body, { budget: 640, v: ppAreaStamp(ids) });
    });
    const shows = computed(() => !!(ui.data && !ui.data.anywhere) || !!(ui.data && ui.data.edge && ui.data.edge.length));
    const { req } = ppCanvas(wrap, cv, (ctx, st) => {
      const d = ui.data;
      if (!d || !d.fit) return;
      st.map = ppMapFor(false);
      ppFit(st, d.fit);
      const ok = ppVar('--map-ok');
      ppRender(ctx, st, d.grid, d.step, [
        { rows: d.excluded, look: 'hatch', colour: ppVar('--map-ink') },
        { rows: d.allowed, look: 'fill', colour: ok, dots: d.dots.map(x => [x[0], x[1], x[2]]) },
        { rows: d.edge, look: 'line', colour: ppVar('--map-pick') },
      ].concat((d.apart || []).map(a => ({ rows: a.rows, look: 'line', colour: ppVar('--map-ink'), name: a.name, ink: ppVar('--text') }))));
    });
    let tm = null, no = 0;
    watch(() => JSON.stringify(want.value), () => {
      clearTimeout(tm);
      const body = want.value;
      if (!body) { ui.data = null; return; }
      tm = setTimeout(async () => {
        const my = ++no; ui.busy = true;
        try {
          const d = await ppAsk('/api/places/where', body);
          if (my !== no) return;
          if (!d.ok) { ui.err = d.message; ui.data = null; } else { ui.err = ''; ui.data = d; }
        } catch (e) { if (my === no) ui.err = e.message; } finally { if (my === no) { ui.busy = false; nextTick(req); } }
      }, 220);
    }, { immediate: true });
    watch(() => [S.theme, S.mapInfo, shows.value], () => { ppCss = {}; nextTick(req); });
    onMounted(async () => { await loadMapInfo(); req(); });
    const legend = computed(() => {
      const d = ui.data; if (!d) return [];
      const out = [];
      if (d.allowed?.length) out.push({ k: 'ok', t: 'It can play here' });
      if (d.excluded?.length) out.push({ k: 'out', t: 'Ruled out (“inside none of these”)' });
      if (d.edge?.length) out.push({ k: 'edge', t: 'The edge it starts at when the player leaves' });
      if (d.apart?.length) out.push({ k: 'apart', t: 'Each rule’s places on their own: they do not meet' });
      if (d.dots?.length) out.push({ k: 'dot', t: 'A place without an outline in the game’s map data' });
      return out;
    });
    function open() {
      if (!ui.data || !want.value) return;
      ppOpenMap('/api/places/where', want.value, 'where “' + (p.item?.name || 'this') + '” can play', ui.data.fit, false);
    }
    const openRotation = () => { const r = rule.value; if (r?.rotationId) { S.activeRotation = r.rotationId; S.tab = 'rotations'; } };
    return { S, wrap, cv, ui, rule, shows, legend, open, openRotation };
  },
  template: `<div class="card playwhere" data-tour="playwhere">
    <h3>Where this can play <span class="small muted" v-if="rule && rule.title && rule.ownStart">at its own start, with the place rules of the rotation <a href="#" @click.prevent="openRotation">“{{ rule.title }}”</a> and this dialogue’s own in it</span><span class="small muted" v-else-if="rule && rule.title">through the rotation <a href="#" @click.prevent="openRotation">“{{ rule.title }}”</a>: its start and place rules, with this dialogue’s own in it</span><span class="small muted" v-else>its start and its place conditions together</span></h3>
    <div class="note bad" v-if="ui.err">{{ ui.err }}</div>
    <template v-else-if="ui.data">
      <p class="plain pw-text">{{ ui.data.text }}<template v-if="ui.data.edgeWords"> {{ ui.data.edgeWords }}</template></p>
      <div class="pw-body" v-show="shows">
        <div class="pp-map pw-map" ref="wrap" @click="open" title="Open the map here">
          <canvas ref="cv" role="img" :aria-label="ui.data.text"></canvas>
          <span class="pp-busy" v-if="ui.busy" aria-hidden="true"></span>
          <button type="button" class="btn icon sm pp-open" @click.stop="open" title="Open the map here" aria-label="Open the map here"><Icon name="map" /></button>
        </div>
        <div class="pw-side">
          <ul class="pw-legend small"><li v-for="l in legend" :key="l.k"><i :class="'sw ' + l.k" aria-hidden="true"></i>{{ l.t }}</li></ul>
          <div class="small faint" v-for="n in ui.data.notes" :key="n">{{ n }}</div>
          <div class="small faint">The game decides “inside a place” by its own region map; this is that map, 10 m to a cell. Heights do not show here.</div>
          <button type="button" class="btn sm" @click="open"><Icon name="map" />Open the map here</button>
        </div>
      </div>
    </template>
    <div class="small faint" v-else-if="ui.busy">Working out where…</div>
  </div>`,
};

// ------------------------------------------------------------------ on the Map page: what a preview sent there
// map.js calls this while S.mapShow is set (from "Open the map here"); view = {W, H, dpr, map, wToS, mpp}
function ppMapLayer(ctx, view) {
  const sh = S.mapShow; if (!sh || !sh.data) return;
  const d = sh.data, grid = d.grid; if (!grid) return;
  // the Map page's own view: screen = wToS(world); build an equivalent st for the painters
  const m = view.map, p0 = toPx(m, 0, 0), s0 = view.wToS(0, 0), p1 = toPx(m, 1000, -1000), s1 = view.wToS(1000, -1000);
  const s = (s1[0] - s0[0]) / (p1[0] - p0[0]);
  const st = { W: view.W, H: view.H, dpr: view.dpr, map: m, s, ox: p0[0] - s0[0] / s, oy: p0[1] - s0[1] / s, scratch: ppMapLayer.scratch };
  ctx.save();
  const layers = d.shapes
    ? d.shapes.map(x => ({ rows: x.rows, dots: x.dots, look: x.role === 'peek' ? 'peek' : sh.mode === 'out' ? 'hatch' : 'fill',
      colour: x.role === 'peek' || sh.mode === 'out' ? ppVar('--map-ink') : ppVar('--map-pick') }))
    : [{ rows: d.excluded, look: 'hatch', colour: ppVar('--map-ink') }, { rows: d.allowed, look: 'fill', colour: ppVar('--map-ok'), dots: d.dots }, { rows: d.edge, look: 'line', colour: ppVar('--map-pick') }];
  for (const L of layers) if (L.rows && L.rows.length) ppPaint(ctx, st, grid, d.step, L.rows, L.colour, L.look);
  ctx.setTransform(view.dpr, 0, 0, view.dpr, 0, 0);
  const placed = [];
  for (const L of layers) for (const x of L.dots || []) ppDot(ctx, st, x[0], x[1], L.colour, x[2], placed);
  ppMapLayer.scratch = st.scratch;
  ctx.restore();
}

// ------------------------------------------------------------------ interactive map picker for "Coming near a spot"
const SpotPicker = {
  props: { trigger: { type: Object, required: true }, disabled: Boolean },
  setup(p) {
    const wrap = ref(null), cv = ref(null);
    const ui = reactive({ layer: 'ground', q: '', open: false, hover: null, dragging: false });
    let fittedKey = '', lastPick = null, drag = null, closeTm = null;

    const currentMap = () => mapOfLayer(ui.layer) || mapOfLayer('ground') || (S.mapInfo?.ok && S.mapInfo.maps[0]) || PLAIN_MAP;
    const spotNum = (v) => (v !== '' && v != null && Number.isFinite(Number(v)) ? Number(v) : null);
    const spotCoords = () => {
      const x = spotNum(p.trigger?.x), z = spotNum(p.trigger?.z);
      return x != null && z != null ? [x, z] : null;
    };
    const spotRadius = () => Math.max(1, Number(p.trigger?.radius) || 30);
    const clampS = (s) => {
      const m = st.map;
      const minS = Math.min(st.W / Math.max(1, m.width), st.H / Math.max(1, m.height)) * 0.72;
      const maxS = (m.metresPerPixel || 1) / 0.12;
      return Math.max(minS || 1e-4, Math.min(maxS || 40, s));
    };
    function fitWhole() {
      if (!st.W || !st.H) return;
      st.map = currentMap();
      const m = st.map;
      const s = Math.min(st.W / Math.max(1, m.width), st.H / Math.max(1, m.height)) * 0.96;
      st.s = clampS(s);
      st.ox = m.width / 2 - st.W / 2 / st.s;
      st.oy = m.height / 2 - st.H / 2 / st.s;
      req();
    }
    function fitBox(wx, wz, pad) {
      if (!st.W || !st.H) return;
      st.map = currentMap();
      ppFit(st, [wx - pad, wz - pad, wx + pad, wz + pad]);
      st.s = clampS(st.s);
      const px = toPx(st.map, wx, wz);
      st.ox = px[0] - st.W / 2 / st.s;
      st.oy = px[1] - st.H / 2 / st.s;
      req();
    }
    function fitInitial() {
      if (!st.W || !st.H) return;
      const h = heightsInfo();
      if (hasSkyMap() && !p.trigger?.anyHeight && h && spotNum(p.trigger?.y) != null && Number(p.trigger.y) >= h.split) ui.layer = 'sky';
      st.map = currentMap();
      const c = spotCoords();
      if (c && (c[0] !== 0 || c[1] !== 0)) {
        fitBox(c[0], c[1], Math.max(spotRadius() * 5, 650));
      } else if (S.game.connected && Array.isArray(S.game.now?.position)) {
        const pos = S.game.now.position;
        fitBox(pos[0], pos[2], 900);
      } else {
        fitWhole();
      }
      fittedKey = st.map.id + ':' + (S.mapInfo?.ok ? '1' : '0');
    }
    function centerOnSpot() {
      const c = spotCoords();
      if (c && (c[0] !== 0 || c[1] !== 0)) { fitBox(c[0], c[1], Math.max(spotRadius() * 5, 650)); return; }
      if (S.game.connected && Array.isArray(S.game.now?.position)) {
        const pos = S.game.now.position; fitBox(pos[0], pos[2], 900); return;
      }
      fitWhole();
    }
    function zoomBy(f) {
      if (!st.W || !st.H) return;
      const cx = st.W / 2, cy = st.H / 2, oldS = st.s;
      st.s = clampS(st.s * f);
      const px = st.ox + cx / oldS, py = st.oy + cy / oldS;
      st.ox = px - cx / st.s; st.oy = py - cy / st.s;
      req();
    }
    function setLayer(layer) {
      if (ui.layer === layer) return;
      const oldMap = st.map;
      const center = st.W && st.H ? ppSW(st, st.W / 2, st.H / 2) : null;
      const mpp = (oldMap.metresPerPixel || 1) / (st.s || 1);
      ui.layer = layer;
      st.map = currentMap();
      if (center && st.W && st.H) {
        st.s = clampS((st.map.metresPerPixel || 1) / mpp);
        const px = toPx(st.map, center[0], center[1]);
        st.ox = px[0] - st.W / 2 / st.s; st.oy = px[1] - st.H / 2 / st.s;
      } else {
        fitWhole();
      }
      fittedKey = st.map.id + ':' + (S.mapInfo?.ok ? '1' : '0');
      req();
    }
    function nearestLabel(wx, wz, maxDist = 550) {
      const labs = S.mapInfo?.ok ? S.mapInfo.labels : [];
      let best = null, bestD = maxDist * maxDist;
      for (const l of labs) {
        if (l.map && st.map.id && l.map !== st.map.id) continue;
        const d = (l.x - wx) ** 2 + (l.z - wz) ** 2;
        if (d < bestD) { bestD = d; best = l; }
      }
      return best;
    }

    const { st, req } = ppCanvas(wrap, cv, (ctx, st) => {
      st.map = currentMap();
      const wantKey = st.map.id + ':' + (S.mapInfo?.ok ? '1' : '0');
      if (fittedKey !== wantKey && st.W && st.H) fitInitial();
      ctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
      ctx.fillStyle = ppVar('--surface-3'); ctx.fillRect(0, 0, st.W, st.H);
      if (!st.map.plain) {
        ppDrawTiles(ctx, st);
      } else {
        ctx.strokeStyle = ppVar('--border'); ctx.lineWidth = 1; ctx.beginPath();
        const [wx0, wz0] = ppSW(st, 0, st.H), [wx1, wz1] = ppSW(st, st.W, 0);
        const step = Math.max(100, Math.pow(10, Math.floor(Math.log10(Math.max(10, (st.map.metresPerPixel / st.s) * 120)))));
        for (let x = Math.ceil(Math.min(wx0, wx1) / step) * step; x <= Math.max(wx0, wx1); x += step) {
          const a = ppWS(st, x, wz0), b = ppWS(st, x, wz1); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
        }
        for (let z = Math.ceil(Math.min(wz0, wz1) / step) * step; z <= Math.max(wz0, wz1); z += step) {
          const a = ppWS(st, wx0, z), b = ppWS(st, wx1, z); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
        }
        ctx.stroke();
      }

      const placed = [];
      // Reserve spot pin space before orientation labels so place names never cover it
      const c = spotCoords();
      const showSpot = !!c && (c[0] !== 0 || c[1] !== 0 || !!p.trigger?.anyHeight);
      if (showSpot) {
        const [sx, sy] = ppWS(st, c[0], c[1]);
        placed.push([sx - 34, sy - 26, sx + 34, sy + 14]);
      }
      ppOrientation(ctx, st, placed);

      // Live player marker
      if (S.game.connected && Array.isArray(S.game.now?.position)) {
        const pos = S.game.now.position;
        const [px, py] = ppWS(st, pos[0], pos[2]);
        if (px >= -20 && py >= -20 && px <= st.W + 20 && py <= st.H + 20) {
          const ok = ppVar('--map-ok');
          ctx.beginPath(); ctx.arc(px, py, 9, 0, Math.PI * 2); ctx.fillStyle = ok; ctx.globalAlpha = 0.22; ctx.fill(); ctx.globalAlpha = 1;
          ctx.beginPath(); ctx.arc(px, py, 4.5, 0, Math.PI * 2); ctx.fillStyle = ok; ctx.fill();
          ctx.lineWidth = 2; ctx.strokeStyle = ppVar('--surface-2'); ctx.stroke();
          ppLabel(ctx, 'You', px, py - 14, ok, 11, '650');
        }
      }

      // Selected spot + radius ring
      if (showSpot) {
        const [sx, sy] = ppWS(st, c[0], c[1]);
        const r = spotRadius();
        const rPx = (r / (st.map.metresPerPixel || 1)) * st.s;
        const pick = ppVar('--map-pick');
        ctx.save();
        if (rPx < 7) {
          ctx.beginPath(); ctx.arc(sx, sy, 12, 0, Math.PI * 2);
          ctx.fillStyle = pick; ctx.globalAlpha = 0.16; ctx.fill();
          ctx.globalAlpha = 0.7; ctx.lineWidth = 1.5; ctx.setLineDash([3, 3]); ctx.strokeStyle = pick; ctx.stroke();
          ctx.setLineDash([]);
        }
        ctx.beginPath(); ctx.arc(sx, sy, Math.max(2, rPx), 0, Math.PI * 2);
        ctx.fillStyle = pick; ctx.globalAlpha = 0.22; ctx.fill();
        ctx.globalAlpha = 1; ctx.lineWidth = 2; ctx.strokeStyle = pick; ctx.stroke();
        ctx.beginPath(); ctx.arc(sx, sy, 4.5, 0, Math.PI * 2);
        ctx.fillStyle = pick; ctx.fill();
        ctx.lineWidth = 2; ctx.strokeStyle = ppVar('--surface-2'); ctx.stroke();
        const tag = `${Math.round(r)} m`;
        ppLabel(ctx, tag, sx, sy - Math.max(15, Math.min(rPx + 12, 42)), pick, 11.5, '650');
        ctx.restore();
      }
    });

    function localXY(e) {
      const r = cv.value.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    }
    function onDown(e) {
      if (e.button !== 0 || !cv.value) return;
      drag = { id: e.pointerId, sx0: e.clientX, sy0: e.clientY, ox0: st.ox, oy0: st.oy, moved: false };
      try { cv.value.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    }
    function onMove(e) {
      if (!cv.value || !st.W) return;
      const [lx, ly] = localXY(e);
      const [wx, wz] = ppSW(st, lx, ly);
      const near = nearestLabel(wx, wz, 450);
      ui.hover = { x: Math.round(wx), z: Math.round(wz), near: near ? near.name : '' };
      if (!drag || drag.id !== e.pointerId) return;
      const dx = e.clientX - drag.sx0, dy = e.clientY - drag.sy0;
      if (!drag.moved && Math.hypot(dx, dy) >= 5) { drag.moved = true; ui.dragging = true; }
      if (drag.moved) {
        st.ox = drag.ox0 - dx / st.s;
        st.oy = drag.oy0 - dy / st.s;
        req();
      }
    }
    function onUp(e) {
      if (!drag || drag.id !== e.pointerId) return;
      const wasMoved = drag.moved;
      drag = null; ui.dragging = false;
      try { cv.value?.releasePointerCapture(e.pointerId); } catch (_) { /* ignore */ }
      if (wasMoved || p.disabled || !cv.value) return;
      const [lx, ly] = localXY(e);
      const [wx, wz] = ppSW(st, lx, ly);
      const rx = Math.round(wx * 10) / 10, rz = Math.round(wz * 10) / 10;
      const near = nearestLabel(wx, wz, 500);
      lastPick = [rx, rz];
      p.trigger.x = rx;
      p.trigger.z = rz;
      p.trigger.y = near && Number.isFinite(near.y) ? Math.round(near.y * 10) / 10 : 0;
      p.trigger.anyHeight = true;
      req();
    }
    function onLeave() { ui.hover = null; }
    function onWheel(e) {
      if (!cv.value || !st.W) return;
      const [lx, ly] = localXY(e);
      const oldS = st.s;
      const f = Math.exp(-e.deltaY * 0.0018);
      st.s = clampS(st.s * f);
      const px = st.ox + lx / oldS, py = st.oy + ly / oldS;
      st.ox = px - lx / st.s; st.oy = py - ly / st.s;
      req();
    }
    function setAnyHeight(on) {
      if (p.disabled) return;
      if (on) p.trigger.anyHeight = true;
      else delete p.trigger.anyHeight;
      req();
    }

    // Place search
    const hits = computed(() => {
      const q = ui.q.trim().toLowerCase();
      if (!q || !S.mapInfo?.ok) return [];
      const out = [];
      for (const l of S.mapInfo.labels || []) {
        const n = (l.name || '').toLowerCase();
        const at = n.indexOf(q);
        if (at < 0) continue;
        out.push({ l, at, r: kindRank(l.kind) });
      }
      out.sort((a, b) => (a.at === 0 ? 0 : 1) - (b.at === 0 ? 0 : 1) || a.r - b.r || a.l.name.localeCompare(b.l.name));
      return out.slice(0, 10).map(x => x.l);
    });
    function goToPlace(l) {
      if (!l) return;
      ui.open = false;
      ui.q = l.name;
      if (hasSkyMap() && l.map) {
        const sky = mapOfLayer('sky');
        ui.layer = sky && l.map === sky.id ? 'sky' : 'ground';
      }
      st.map = currentMap();
      fittedKey = st.map.id + ':' + (S.mapInfo?.ok ? '1' : '0');
      const pad = kindRank(l.kind) <= 1 ? 1800 : 520;
      fitBox(l.x, l.z, pad);
    }
    function pickFirst() { if (hits.value.length) goToPlace(hits.value[0]); }
    function closeSoon() { clearTimeout(closeTm); closeTm = setTimeout(() => { ui.open = false; }, 160); }

    onMounted(async () => { await loadMapInfo(); req(); });
    onBeforeUnmount(() => { clearTimeout(closeTm); });
    watch(() => p.trigger, () => { fittedKey = ''; nextTick(req); });
    watch(() => [p.trigger?.x, p.trigger?.z, p.trigger?.radius, p.trigger?.anyHeight], () => {
      const c = spotCoords();
      const fromClick = lastPick && c && Math.abs(c[0] - lastPick[0]) < 1e-6 && Math.abs(c[1] - lastPick[1]) < 1e-6;
      lastPick = null;
      if (c && !fromClick && (c[0] !== 0 || c[1] !== 0) && st.W && st.H) {
        const [sx, sy] = ppWS(st, c[0], c[1]);
        if (sx < 14 || sy < 14 || sx > st.W - 14 || sy > st.H - 14) {
          fitBox(c[0], c[1], Math.max(spotRadius() * 5, 650));
          return;
        }
      }
      req();
    });
    watch(() => [S.theme, S.mapInfo, S.game.connected, S.game.now?.position?.[0], S.game.now?.position?.[2]], () => { ppCss = {}; req(); });

    const skyAvail = computed(() => hasSkyMap());
    const hintText = computed(() => {
      if (ui.hover) return `X ${ui.hover.x}, Z ${ui.hover.z}` + (ui.hover.near ? ` · near ${ui.hover.near}` : '');
      return p.disabled ? 'Drag to pan · scroll to zoom' : 'Click on the map to pick a spot · drag to pan · scroll to zoom';
    });
    return { wrap, cv, ui, hits, skyAvail, hintText, fitWhole, centerOnSpot, zoomBy, setLayer, setAnyHeight, goToPlace, pickFirst, closeSoon, onDown, onMove, onUp, onLeave, onWheel };
  },
  template: `<div class="spotpick">
    <div class="spotpick-bar">
      <div class="spotpick-find">
        <input type="search" v-model="ui.q" @focus="ui.open = true" @blur="closeSoon" @keydown.enter.prevent="pickFirst" @keydown.esc="ui.open = false" placeholder="Find a place on the map…" aria-label="Find a place on the map">
        <div class="spotpick-hits" v-if="ui.open && hits.length" role="listbox">
          <button type="button" v-for="l in hits" :key="l.name + ':' + l.x + ':' + l.z" @mousedown.prevent="goToPlace(l)">
            <span>{{ l.name }}</span><span class="small faint">{{ l.kind }}</span>
          </button>
        </div>
      </div>
      <div class="spotpick-tools">
        <span class="spotpick-seg" v-if="skyAvail">
          <button type="button" class="btn sm" :class="{primary: ui.layer==='ground'}" @click="setLayer('ground')">Ground</button>
          <button type="button" class="btn sm" :class="{primary: ui.layer==='sky'}" @click="setLayer('sky')">Sky</button>
        </span>
        <button type="button" class="btn sm" @click="zoomBy(1 / 1.6)" title="Zoom out" aria-label="Zoom out">−</button>
        <button type="button" class="btn sm" @click="zoomBy(1.6)" title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" class="btn sm" @click="centerOnSpot()" title="Center on spot">Spot</button>
        <button type="button" class="btn sm" @click="fitWhole()" title="Show whole map">Whole map</button>
      </div>
    </div>
    <div class="spotpick-map" ref="wrap" :class="{drag: ui.dragging, ro: disabled}">
      <canvas ref="cv" role="img" aria-label="Map for picking a spot"
        @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp" @pointerleave="onLeave" @wheel.prevent="onWheel"></canvas>
      <div class="spotpick-pill small">{{ hintText }}</div>
    </div>
    <div class="spotpick-foot">
      <label class="check small" title="Ignore height (Y) when checking distance — ticked automatically when you pick a spot on this 2D map, so hills and cliffs do not stop it from playing">
        <input type="checkbox" :checked="!!trigger.anyHeight" :disabled="disabled" @change="setAnyHeight($event.target.checked)">
        <span>Any height (ignore Y)</span>
      </label>
      <span class="small faint" v-if="trigger.anyHeight">Height (Y) is ignored — works at any elevation on that spot.</span>
    </div>
  </div>`,
};

if (!('mapShow' in S)) S.mapShow = null;
app.component('PlacePreview', PlacePreview);
app.component('SpotMap', SpotMap);
app.component('PlaceField', PlaceField);
app.component('PlayWhere', PlayWhere);
app.component('SpotPicker', SpotPicker);
