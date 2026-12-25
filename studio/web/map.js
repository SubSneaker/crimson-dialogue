/* CDBanter Studio: the Map page, drawn areas and the area picker. Loaded after app.js and uses its shared
   state (S), api(), toast() and helpers. Everything is drawn on one <canvas>: map tiles, place names, a few
   hundred areas of up to 400 corners each and the player stay smooth that way, where the same number of SVG
   elements would make every zoom step re-layout the page. */
'use strict';

// ------------------------------------------------------------------ geometry (same rules as geom.py)
const Geo = {
  MAX: 400,
  area(pts) { let a = 0; for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; a += p[0] * q[1] - q[0] * p[1]; } return a / 2; },
  segDist(p, a, b) {
    const dx = b[0] - a[0], dz = b[1] - a[1], L = dx * dx + dz * dz;
    if (!L) return Math.hypot(p[0] - a[0], p[1] - a[1]);
    const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / L));
    return Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dz));
  },
  rdpKeep(pts, tol) {
    const keep = new Uint8Array(pts.length); keep[0] = keep[pts.length - 1] = 1;
    const stack = [[0, pts.length - 1]];
    while (stack.length) {
      const [i, j] = stack.pop(); let best = -1, at = -1;
      for (let k = i + 1; k < j; k++) { const d = Geo.segDist(pts[k], pts[i], pts[j]); if (d > best) { best = d; at = k; } }
      if (at >= 0 && best > tol) { keep[at] = 1; stack.push([i, at], [at, j]); }
    }
    return keep;
  },
  tidy(points) {
    const out = [];
    for (const p of points) if (!out.length || out[out.length - 1][0] !== p[0] || out[out.length - 1][1] !== p[1]) out.push([p[0], p[1]]);
    while (out.length > 1 && out[0][0] === out[out.length - 1][0] && out[0][1] === out[out.length - 1][1]) out.pop();
    return out;
  },
  // Thin a closed outline to at most `max` corners, keeping its form (smallest Ramer-Douglas-Peucker tolerance that fits).
  simplify(points, max = Geo.MAX) {
    const pts = Geo.tidy(points);
    if (pts.length <= max) return pts;
    const far = (arr) => { let b = 0, at = 0; arr.forEach((p, k) => { const d = (p[0] - arr[0][0]) ** 2 + (p[1] - arr[0][1]) ** 2; if (d > b) { b = d; at = k; } }); return at; };
    const f = far(pts), ring = pts.slice(f).concat(pts.slice(0, f)), f2 = far(ring);
    const a = ring.slice(0, f2 + 1), b = ring.slice(f2).concat([ring[0]]);
    const xs = pts.map(p => p[0]), zs = pts.map(p => p[1]);
    let lo = 0, hi = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)) || 1;
    const run = (tol) => { const ka = Geo.rdpKeep(a, tol), kb = Geo.rdpKeep(b, tol); return a.filter((_, i) => ka[i]).concat(b.slice(1, -1).filter((_, i) => kb[i + 1])); };
    let best = run(hi);
    for (let i = 0; i < 40 && hi - lo > 1e-4; i++) { const mid = (lo + hi) / 2, r = run(mid); if (r.length <= max) { best = r; hi = mid; } else lo = mid; }
    return best;
  },
  contains(pts, x, z) {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const [xi, zi] = pts[i], [xj, zj] = pts[j];
      if ((zi > z) !== (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) inside = !inside;
    }
    return inside;
  },
  areaContains(a, x, z, y) {
    if (y != null && a.minY != null && (y < a.minY || y > a.maxY)) return false;
    if (a.shape === 'circle') return (x - a.center[0]) ** 2 + (z - a.center[1]) ** 2 <= a.radius ** 2;
    return Geo.contains(a.points || [], x, z);
  },
  bbox(a) {
    if (a.shape === 'circle') return [a.center[0] - a.radius, a.center[1] - a.radius, a.center[0] + a.radius, a.center[1] + a.radius];
    const xs = a.points.map(p => p[0]), zs = a.points.map(p => p[1]);
    return [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)];
  },
  crosses(pts) {
    const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const n = pts.length;
    for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue;
      const p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[j], p4 = pts[(j + 1) % n];
      const d1 = cr(p3, p4, p1), d2 = cr(p3, p4, p2), d3 = cr(p1, p2, p3), d4 = cr(p1, p2, p4);
      if (d1 && d2 && d3 && d4 && (d1 > 0) !== (d2 > 0) && (d3 > 0) !== (d4 > 0)) return true;
    }
    return false;
  },
};
const r2 = (v) => Math.round(v * 100) / 100;

// ------------------------------------------------------------------ the map description and its transform
// Without map data the page still works on a plain grid: 1 pixel = 1 metre, x to the right, z upwards.
const PLAIN_MAP = { id: 'plain', name: 'Plain grid', plain: true, tileSize: 256, width: 40000, height: 40000, levels: [],
  toWorld: [1, 0, -20000, 0, -1, 20000], toPixel: [1, 0, 20000, 0, -1, 20000], metresPerPixel: 1, north: null };
async function loadMapInfo(force) {
  if (S.mapInfo && !force) return S.mapInfo;
  try { S.mapInfo = await get('/api/map'); } catch (e) { S.mapInfo = { ok: false, message: e.message }; }
  return S.mapInfo;
}
// The map data can hold the ground map and the sky islands map (same x and z, the islands float far above).
// S.mapId is the one shown; without a choice the ground map.
const allMaps = () => (S.mapInfo?.ok ? S.mapInfo.maps : []);
const mapOfLayer = (layer) => allMaps().find(m => m.layer === layer) || null;
const hasSkyMap = () => !!(mapOfLayer('sky') && mapOfLayer('ground'));
const curMap = () => { const ms = allMaps(); return ms.find(m => m.id === S.mapId) || mapOfLayer('ground') || ms[0] || PLAIN_MAP; };
const mapLayer = (m) => m.layer || 'ground';

// "Where does it count?": the heights come from geom.py through /api/map (groundLowest, split, skyHighest).
const heightsInfo = () => S.mapInfo?.heights || null;
function whereHeights(k) { const h = heightsInfo(); return !h ? null : k === 'ground' ? [h.groundLowest, h.split] : k === 'sky' ? [h.split, h.skyHighest] : null; }
function whereOf(a) { // 'ground' | 'sky' | 'between' | 'any', recognised by the exact numbers
  if (!a || a.minY == null || a.maxY == null) return 'any';
  for (const k of ['ground', 'sky']) { const r = whereHeights(k); if (r && a.minY === r[0] && a.maxY === r[1]) return k; }
  return 'between';
}
// The map an area is drawn on: the sky islands map for "on the sky islands" and for a height range that starts
// at or above the split; the ground map for the others. On the other map it shows fainter where it also counts
// there ("at any height", or a range that reaches across the split), and not at all where it does not count.
function areaHome(a) { const h = heightsInfo(), w = whereOf(a); return w === 'sky' || (w === 'between' && h && a.minY >= h.split) ? 'sky' : 'ground'; }
function areaLook(a, m) { // 'full' | 'faint' | '' (not shown on this map)
  if (!hasSkyMap() || m.plain) return 'full';
  const layer = mapLayer(m);
  if (areaHome(a) === layer) return 'full';
  const w = whereOf(a), h = heightsInfo();
  if (w === 'any') return 'faint';
  if (w === 'between' && h) return (layer === 'sky' ? a.maxY > h.split : a.minY < h.split) ? 'faint' : '';
  return '';
}
const toPx = (m, x, z) => { const t = m.toPixel; return [t[0] * x + t[1] * z + t[2], t[3] * x + t[4] * z + t[5]]; };
const toWorld = (m, px, py) => { const t = m.toWorld; return [t[0] * px + t[1] * py + t[2], t[3] * px + t[4] * py + t[5]]; };
function areaOutlinePx(a, m) {
  if (a.shape === 'circle') { const c = toPx(m, a.center[0], a.center[1]); return { circle: true, cx: c[0], cy: c[1], r: a.radius / m.metresPerPixel }; }
  return { pts: (a.points || []).map(p => toPx(m, p[0], p[1])) };
}

// A small outline of an area, for lists and pickers.
const AreaShape = {
  props: { area: Object, size: { type: Number, default: 26 } },
  setup(p) {
    const d = computed(() => {
      const a = p.area; if (!a) return '';
      const o = areaOutlinePx(a, curMap());
      if (o.circle) return 'circle';
      const xs = o.pts.map(q => q[0]), ys = o.pts.map(q => q[1]);
      const x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(...xs) - x0 || 1, h = Math.max(...ys) - y0 || 1, k = (p.size - 4) / Math.max(w, h);
      const ox = (p.size - w * k) / 2, oy = (p.size - h * k) / 2;
      const step = Math.max(1, Math.floor(o.pts.length / 60));
      return 'M' + o.pts.filter((_, i) => i % step === 0).map(q => ((q[0] - x0) * k + ox).toFixed(1) + ',' + ((q[1] - y0) * k + oy).toFixed(1)).join('L') + 'Z';
    });
    return { d };
  },
  template: `<svg class="ashape" :width="size" :height="size" :viewBox="'0 0 ' + size + ' ' + size" aria-hidden="true">
    <circle v-if="d==='circle'" :cx="size/2" :cy="size/2" :r="size/2-2" /><path v-else :d="d" /></svg>`,
};

// Where an area is used, in words.
function areaUsers(id) { return S.usage.areas?.[id] || []; }
function usedText(id) {
  const u = areaUsers(id);
  if (!u.length) return 'not used yet';
  return 'used by ' + u.map(x => (x.type === 'rotation' ? 'rotation ' : '') + '“' + (x.name || x.id) + '”').join(', ');
}
async function deleteArea(a) {
  try {
    const d = await api('DELETE', `/api/areas/${a.id}`);
    applyAll(d); toast(`Deleted “${a.name}”.`); return true;
  } catch (e) {
    if (e.status !== 409) { toast(e.message, true); return false; }
    const users = e.data?.errors?.usedBy || [];
    const names = users.map(u => (u.type === 'rotation' ? 'the rotation “' : '“') + (u.name || u.id) + '”').join('\n  ');
    if (!confirm(`“${a.name}” is used by:\n  ${names}\n\nDelete it anyway? They no longer use it. Anything that started only by entering or leaving this area will then start only by hand (a rotation is switched off).`)) return false;
    try {
      const d = await api('DELETE', `/api/areas/${a.id}?force=1`);
      applyAll(d);
      const lost = d.result.lostStart.map(u => '“' + (u.name || u.id) + '”');
      toast(`Deleted “${a.name}”.` + (lost.length ? ` ${andList(lost)} now ${lost.length > 1 ? 'start' : 'starts'} only by hand.` : ''));
      return true;
    } catch (e2) { toast(e2.message, true); return false; }
  }
}
// Put a chosen area into the conversation / rotation that sent the user to the map, then go back there.
async function useAreaForReturn(aid) {
  const r = S.mapReturn; if (!r) return;
  const parts = r.field.split('.');
  const part = parts[0], key = parts[parts.length - 1];
  const isExtraTrig = part === 'extraTriggers' && parts.length === 3 && /^\d+$/.test(parts[1]);
  const add = (obj) => {
    if (isExtraTrig) {
      const idx = +parts[1];
      obj.extraTriggers = obj.extraTriggers || [];
      obj.extraTriggers[idx] = obj.extraTriggers[idx] || {};
      const v = obj.extraTriggers[idx][key] || [];
      if (!v.includes(aid)) v.push(aid);
      obj.extraTriggers[idx][key] = v;
      return;
    }
    obj[part] = obj[part] || {}; const v = obj[part][key] || []; if (!v.includes(aid)) v.push(aid); obj[part][key] = v;
  };
  // a condition inside a line's "Only if…" or a way of a branch: there is no place to put it by itself (a row not filled
  // yet is not kept), so go back and say so, instead of saying it was used (web tool 0.7.5)
  if (part !== 'when' && part !== 'trigger' && !isExtraTrig) {
    S.mapReturn = null;
    if (r.kind === 'conv') { S.activeConv = r.id; S.tab = 'conversations'; } else { S.activeRotation = r.id; S.tab = 'rotations'; }
    toast(`“${areaName(aid)}” is drawn. Pick it in the condition you were filling in.`, false, 8000);
    return;
  }
  try {
    if (r.kind === 'conv') {
      const c = S.convs.find(x => x.id === r.id); if (!c) throw new Error('That dialogue is gone.');
      const body = JSON.parse(JSON.stringify(r.base && r.base.id === c.id ? r.base : c)); add(body);
      const d = await api('PUT', `/api/conversations/${c.id}`, body);
      Object.assign(c, fillConv(d.item)); S.lastPublish = d.publish; S.activeConv = c.id; S.tab = 'conversations';
    } else if (r.kind === 'member') {
      // one member's own conditions in a rotation (rotations.js): its "when" lives in the rotation's member list
      const ro = rotationById(r.id); if (!ro) throw new Error('That rotation is gone.');
      const members = JSON.parse(JSON.stringify(ro.members || []));
      const m = members.find(x => memberKey(x) === r.member); if (!m) throw new Error('That is not in the rotation any more.');
      const v = (m.when && m.when[key]) || []; if (!v.includes(aid)) v.push(aid); m.when = Object.assign({}, m.when, { [key]: v });
      const d = await api('POST', `/api/rotations/${ro.id}/members`, { members });
      applyAll(d); S.activeRotation = ro.id; S.tab = 'rotations';
    } else {
      const ro = rotationById(r.id); if (!ro) throw new Error('That rotation is gone.');
      const body = JSON.parse(JSON.stringify(r.base && r.base.id === ro.id ? r.base : ro)); add(body);
      const d = await api('PUT', `/api/rotations/${ro.id}`, body);
      Object.assign(ro, d.item); S.lastPublish = d.publish; S.activeRotation = ro.id; S.tab = 'rotations';
    }
    await refreshUsage();
    toast(`Using “${areaName(aid)}” for “${r.label}”.`);
    S.mapReturn = null;
  } catch (e) { toast(e.message + (e.data?.errors ? ' ' + Object.values(e.data.errors).join(' ') : ''), true); }
}
async function refreshUsage() { try { const d = await get('/api/areas'); S.usage = Object.assign({}, S.usage, { areas: d.usage }); } catch (e) { /* only hints */ } }

// ------------------------------------------------------------------ the area picker used in conversations and rotations
const AreaPicker = {
  components: { AreaShape },
  props: { modelValue: Array, field: String, owner: Object },
  emits: ['update:modelValue', 'peek'],
  setup(p, { emit }) {
    const q = ref(''), open = ref(false), sel = ref(0), inputEl = ref(null);
    const options = computed(() => {
      const w = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      return S.areas.filter(a => !(p.modelValue || []).includes(a.id) && w.every(x => (a.name + ' ' + a.id).toLowerCase().includes(x)))
        .sort((a, b) => a.name.localeCompare(b.name)).slice(0, 80);
    });
    watch(() => (open.value && (q.value.trim() || sel.value > 0) && options.value[sel.value] ? options.value[sel.value].id : null), id => emit('peek', id)); // placepreview.js
    // a pick with the mouse closes the list, which would cover the fields below it (as KeyPicker, web tool 0.7.5)
    function add(id, mouse) { const v = (p.modelValue || []).slice(); if (!v.includes(id)) v.push(id); emit('update:modelValue', v); q.value = ''; if (mouse) open.value = false; }
    function reopen() { inputEl.value?.focus(); open.value = true; }
    function remove(id) { emit('update:modelValue', (p.modelValue || []).filter(x => x !== id)); }
    function drawNew() {
      if (!p.owner) return;
      // base: the editor's copy as it is now, with what is not saved yet (just "Entering a drawn area" picked, which
      // cannot be saved without an area): the area drawn goes into that (web tool 0.7.5; before, into the last saved
      // copy, so coming back failed with "'Only when I start it by hand' has no setting called 'areas'")
      const base = p.owner.item ? JSON.parse(JSON.stringify(Vue.toRaw(p.owner.item))) : null;
      S.mapReturn = { kind: p.owner.kind, id: p.owner.id, field: p.field, label: p.owner.label, member: p.owner.member, base };
      S.mapFocus = null; S.tab = 'map';
    }
    function show(id) { S.mapFocus = { area: id }; S.tab = 'map'; }
    function onKey(e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); sel.value = Math.min(options.value.length, sel.value + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel.value = Math.max(0, sel.value - 1); }
      else if (e.key === 'Enter') { e.preventDefault(); if (sel.value === options.value.length) drawNew(); else if (options.value[sel.value]) add(options.value[sel.value].id); }
      else if (e.key === 'Escape') { open.value = false; e.stopPropagation(); }
      else if (e.key === 'Backspace' && !q.value && (p.modelValue || []).length) remove(p.modelValue[p.modelValue.length - 1]);
      else open.value = true;
    }
    return { S, q, open, sel, inputEl, options, add, reopen, remove, drawNew, show, onKey, areaById, usedText,
      onBlur: () => setTimeout(() => { open.value = false; }, 160) };
  },
  template: `<div class="kp">
    <div class="kp-box" @click="reopen">
      <span v-for="id in modelValue" :key="id" class="kchip area" :class="{unknown: !areaById(id)}">
        <AreaShape v-if="areaById(id)" :area="areaById(id)" :size="18" />
        <b class="link" @click.stop="show(id)" :title="'Show “' + (areaById(id)?.name || id) + '” on the map'">{{ areaById(id)?.name || 'missing area' }}</b><span class="id">{{ id }}</span>
        <button type="button" class="x" @click.stop="remove(id)" :aria-label="'Remove ' + (areaById(id)?.name || id)" title="Remove"><Icon name="x" /></button></span>
      <input ref="inputEl" v-model="q" :placeholder="(modelValue||[]).length ? 'Add another area…' : 'Pick a drawn area, or draw a new one…'" @focus="open=true; sel=0" @blur="onBlur" @keydown="onKey">
    </div>
    <div class="kp-drop" v-if="open">
      <div v-if="!S.areas.length" class="kp-msg">No areas drawn yet.</div>
      <div v-else-if="!options.length" class="kp-msg">No other area matches.</div>
      <div v-for="(a, i) in options" :key="a.id" class="kp-item area-opt" :class="{sel: i===sel}" @mousedown.prevent="add(a.id, true)" @mouseenter="sel=i">
        <AreaShape :area="a" /><div><div>{{ a.name }}</div><div class="small muted">{{ a.shape === 'circle' ? 'circle, ' + Math.round(a.radius * 2).toLocaleString() + ' m across' : a.points.length + ' corners' }} · {{ usedText(a.id) }}</div></div>
      </div>
      <div class="kp-item draw-new" :class="{sel: sel===options.length}" @mousedown.prevent="drawNew"><Icon name="pencil" />Draw a new area on the map <span class="small muted">(you come back here with it picked)</span></div>
    </div>
  </div>`,
};

// ------------------------------------------------------------------ the Map page
const TOOLS = [
  { k: 'pan', label: 'Move', icon: 'hand', help: 'Drag to move the map, wheel or pinch to zoom. Click an area to pick it; drag it to move it, drag its corners or its edge to reshape it.' },
  { k: 'circle', label: 'Circle', icon: 'circle', help: 'Press on the centre and drag outwards; let go at the size you want.' },
  { k: 'rect', label: 'Rectangle', icon: 'square', help: 'Drag from one corner to the opposite one. It is drawn straight; afterwards drag any of its 4 corners to turn or bend it.' },
  { k: 'tri', label: 'Triangle', icon: 'triangle', help: 'Click the three corners.' },
  { k: 'poly', label: 'Corners', icon: 'polygon', help: 'Click each corner in turn. Click the first corner again, double-click, or press Enter to finish. Backspace takes back the last corner, Esc stops.' },
  { k: 'lasso', label: 'Lasso', icon: 'lasso', help: 'Press and draw around the place freehand; let go to finish. The outline is thinned to at most 400 corners, keeping its form.' },
];
const kindRank = (k) => /country|kingdom/i.test(k) ? 0 : /state|province|territor/i.test(k) ? 1 : /area|region\.area|district/i.test(k) ? 2
  : /town|city|village|place|settlement/i.test(k) ? 3 : 4;
const RANK_MIN_ZOOM = [Infinity, 60, 25, 9, 3.5]; // shown when one screen pixel is fewer metres than this
const MAP_FONT = '"Source Sans 3", "Segoe UI", system-ui, sans-serif'; // the page's font (style.css)

const MapPage = {
  components: { AreaShape },
  setup() {
    const wrap = ref(null), cv = ref(null), nameEl = ref(null);
    const ui = reactive({ tool: 'pan', sel: '', q: '', listQ: '', cursor: null, drawingN: 0, corner: -1, saving: false, err: {}, follow: false, hoverLabel: '', loaded: !!S.mapInfo, plusMinus: 5, pendingBetween: '', draft: { minY: '', maxY: '' } });
    let W = 0, H = 0, dpr = 1, ctx = null, frame = 0, anim = null;
    const view = { s: 0.05, ox: 0, oy: 0 }; // screen = (pixel - o) * s
    const tiles = new Map(); // url -> {img, ok, t}
    const pxCache = new Map(); // area id -> {key, o}
    let labelsPx = null;
    let drawing = null; // {tool, pts (world), start, cur}
    let drag = null; // {type, id, idx, startW, orig, moved}
    const pointers = new Map(); let pinch = null;
    const undo = [];
    const M = computed(() => curMap());
    const selected = computed(() => S.areas.find(a => a.id === ui.sel) || null);
    const mpp = () => M.value.metresPerPixel / view.s; // metres per screen pixel
    const req = () => { if (!frame) frame = requestAnimationFrame(draw); };

    // ---------------------------------------------------------------- coordinates
    const sToPx = (sx, sy) => [view.ox + sx / view.s, view.oy + sy / view.s];
    const pxToS = (px, py) => [(px - view.ox) * view.s, (py - view.oy) * view.s];
    const sToW = (sx, sy) => { const p = sToPx(sx, sy); return toWorld(M.value, p[0], p[1]); };
    const wToS = (x, z) => { const p = toPx(M.value, x, z); return pxToS(p[0], p[1]); };
    function fit(bx) { // fit full-res pixel box [x0,y0,x1,y1] into the view
      const [x0, y0, x1, y1] = bx, w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0);
      const s = Math.min(W / w, H / h) * 0.9;
      return { s, ox: (x0 + x1) / 2 - W / 2 / s, oy: (y0 + y1) / 2 - H / 2 / s };
    }
    function homeView() {
      const m = M.value;
      if (!m.plain) return fit([0, 0, m.width, m.height]);
      const pts = [];
      for (const a of S.areas) { const b = Geo.bbox(a); pts.push(toPx(m, b[0], b[1]), toPx(m, b[2], b[3])); }
      const pos = S.game.now?.position; if (Array.isArray(pos)) pts.push(toPx(m, pos[0], pos[2]));
      if (!pts.length) return fit([20000 - 2000, 20000 - 2000, 20000 + 2000, 20000 + 2000]);
      const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
      return fit([Math.min(...xs) - 200, Math.min(...ys) - 200, Math.max(...xs) + 200, Math.max(...ys) + 200]);
    }
    const clampS = (s) => { const m = M.value, lo = Math.min(W / m.width, H / m.height) * 0.3, hi = m.plain ? 20 : 6; return Math.max(lo, Math.min(hi, s)); };
    function animateTo(t, ms = 320) {
      const from = { s: view.s, cx: view.ox + W / 2 / view.s, cy: view.oy + H / 2 / view.s };
      const to = { s: clampS(t.s), cx: t.ox + W / 2 / t.s, cy: t.oy + H / 2 / t.s };
      anim = { from, to, t0: performance.now(), ms, kind: 'fly' }; req();
    }
    function zoomAt(factor, sx, sy, ms = 160) {
      const base = anim && anim.kind === 'zoom' ? anim.s1 : view.s;
      const s1 = clampS(base * factor);
      const anchor = sToPx(sx, sy);
      anim = { kind: 'zoom', s0: view.s, s1, anchor, sx, sy, t0: performance.now(), ms }; req();
    }
    function stepAnim(now) {
      if (!anim) return false;
      const t = Math.min(1, (now - anim.t0) / anim.ms), e = 1 - Math.pow(1 - t, 3);
      if (anim.kind === 'zoom') {
        view.s = anim.s0 * Math.pow(anim.s1 / anim.s0, e);
        view.ox = anim.anchor[0] - anim.sx / view.s; view.oy = anim.anchor[1] - anim.sy / view.s;
      } else {
        const { from, to } = anim;
        view.s = from.s * Math.pow(to.s / from.s, e);
        const cx = from.cx + (to.cx - from.cx) * e, cy = from.cy + (to.cy - from.cy) * e;
        view.ox = cx - W / 2 / view.s; view.oy = cy - H / 2 / view.s;
      }
      if (t >= 1) anim = null;
      return true;
    }
    function flyToWorldBox(b, minMetres = 600) {
      const m = M.value;
      const cx = (b[0] + b[2]) / 2, cz = (b[1] + b[3]) / 2, half = Math.max(minMetres / 2, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2) * 1.25;
      const p1 = toPx(m, cx - half, cz - half), p2 = toPx(m, cx + half, cz + half);
      animateTo(fit([Math.min(p1[0], p2[0]), Math.min(p1[1], p2[1]), Math.max(p1[0], p2[0]), Math.max(p1[1], p2[1])]), 520);
    }

    // ---------------------------------------------------------------- tiles
    function tile(url) {
      let t = tiles.get(url);
      if (!t) {
        t = { img: new Image(), ok: false, bad: false, t: 0 };
        t.img.onload = () => { t.ok = true; req(); };
        t.img.onerror = () => { t.bad = true; };
        t.img.src = url; tiles.set(url, t);
        if (tiles.size > 700) { // forget the tiles not drawn for the longest time
          const old = [...tiles.entries()].sort((a, b) => a[1].t - b[1].t).slice(0, 200);
          for (const [u] of old) tiles.delete(u);
        }
      }
      t.t = performance.now();
      return t;
    }
    function drawLevel(lv, only) {
      const m = M.value, k = lv.width / m.width, ts = lv.tileSize || m.tileSize, span = ts / k;
      const x0 = Math.max(0, Math.floor(view.ox / span)), y0 = Math.max(0, Math.floor(view.oy / span));
      const x1 = Math.min(lv.cols - 1, Math.floor((view.ox + W / view.s) / span)), y1 = Math.min(lv.rows - 1, Math.floor((view.oy + H / view.s) / span));
      let missing = 0;
      for (let ty = y0; ty <= y1; ty++) for (let tx = x0; tx <= x1; tx++) {
        const t = tile(lv.url.replace('{x}', tx).replace('{y}', ty));
        if (!t.ok) { if (!t.bad) missing++; continue; }
        if (only && !only(tx, ty)) continue;
        const [sx, sy] = pxToS(tx * span, ty * span);
        const w = t.img.naturalWidth / k * view.s, h = t.img.naturalHeight / k * view.s;
        ctx.drawImage(t.img, Math.floor(sx), Math.floor(sy), Math.ceil(w) + 1, Math.ceil(h) + 1);
      }
      return missing;
    }
    function drawTiles() {
      const m = M.value, lv = m.levels;
      if (!lv.length) return;
      const want = m.width * view.s * dpr;
      let i = lv.findIndex(l => l.width >= want); if (i < 0) i = lv.length - 1;
      // edge tiles are padded with sea: keep the drawing inside the map itself, so the map does not look pushed to one side
      const [ex0, ey0] = pxToS(0, 0), [ex1, ey1] = pxToS(m.width, m.height);
      ctx.save(); ctx.beginPath(); ctx.rect(ex0, ey0, ex1 - ex0, ey1 - ey0); ctx.clip();
      drawLevel(lv[0]); // the smallest level is always there underneath while sharper tiles load
      if (i > 1) drawLevel(lv[Math.max(1, i - 2)]);
      if (i > 0) drawLevel(lv[i]);
      ctx.restore();
    }
    function drawGrid() {
      const step = niceLen(mpp() * 120);
      const m = M.value;
      ctx.strokeStyle = cssVar('--border-strong'); ctx.lineWidth = 1; ctx.beginPath();
      const [wx0, wz0] = sToW(0, H), [wx1, wz1] = sToW(W, 0);
      for (let x = Math.ceil(Math.min(wx0, wx1) / step) * step; x <= Math.max(wx0, wx1); x += step) { const a = wToS(x, wz0), b = wToS(x, wz1); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
      for (let z = Math.ceil(Math.min(wz0, wz1) / step) * step; z <= Math.max(wz0, wz1); z += step) { const a = wToS(wx0, z), b = wToS(wx1, z); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
      ctx.stroke();
      void m;
    }

    // ---------------------------------------------------------------- areas
    function areaPx(a) {
      const raw = Vue.toRaw(a);
      const key = raw.updatedMs + ':' + (raw.shape === 'circle' ? raw.center + ':' + raw.radius : raw.points.length + ':' + raw.points[0]) + ':' + M.value.id;
      let c = pxCache.get(raw.id);
      if (!c || c.key !== key) {
        const o = areaOutlinePx(raw, M.value);
        o.bb = o.circle ? [o.cx - o.r, o.cy - o.r, o.cx + o.r, o.cy + o.r]
          : [Math.min(...o.pts.map(p => p[0])), Math.min(...o.pts.map(p => p[1])), Math.max(...o.pts.map(p => p[0])), Math.max(...o.pts.map(p => p[1]))];
        c = { key, o }; pxCache.set(raw.id, c);
      }
      return c.o;
    }
    function tracePath(o) {
      ctx.beginPath();
      if (o.circle) { const [sx, sy] = pxToS(o.cx, o.cy); ctx.arc(sx, sy, Math.max(1, o.r * view.s), 0, Math.PI * 2); return; }
      let lx = 1e9, ly = 1e9;
      for (let i = 0; i < o.pts.length; i++) {
        const sx = (o.pts[i][0] - view.ox) * view.s, sy = (o.pts[i][1] - view.oy) * view.s;
        if (i && Math.abs(sx - lx) < 0.7 && Math.abs(sy - ly) < 0.7 && i < o.pts.length - 1) continue; // closer than a pixel: skip
        if (!i) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        lx = sx; ly = sy;
      }
      ctx.closePath();
    }
    const onScreen = (bb) => !((bb[2] - view.ox) * view.s < -20 || (bb[0] - view.ox) * view.s > W + 20 || (bb[3] - view.oy) * view.s < -20 || (bb[1] - view.oy) * view.s > H + 20);
    function playerAreas() {
      const now = S.game.connected ? S.game.now : null;
      if (!now) return new Set();
      if (Array.isArray(now.areas)) return new Set(now.areas);
      const pos = now.position; if (!Array.isArray(pos)) return new Set();
      return new Set(S.areas.filter(a => Geo.areaContains(a, pos[0], pos[2], pos[1])).map(a => a.id));
    }
    function drawAreas() {
      const inside = playerAreas(), acc = cssVar('--accent'), ink = cssVar('--accent-ink'), ok = cssVar('--ok');
      ctx.lineJoin = 'round';
      for (const a of S.areas) {
        if (a.id === ui.sel && drag && drag.preview) continue;
        const look = areaLook(a, M.value); if (!look) continue;
        const o = areaPx(a); if (!onScreen(o.bb)) continue;
        const isSel = a.id === ui.sel, isIn = inside.has(a.id), k = look === 'faint' && !isSel ? 0.45 : 1;
        tracePath(o);
        ctx.globalAlpha = (isSel ? 0.22 : isIn ? 0.28 : 0.12) * k; ctx.fillStyle = isIn ? ok : acc; ctx.fill();
        ctx.globalAlpha = k; ctx.lineWidth = isSel ? 2.5 : 1.5; ctx.strokeStyle = isIn ? ok : acc; ctx.stroke();
        if (whereOf(a) === 'between') { ctx.setLineDash([5, 4]); ctx.lineWidth = 1; ctx.strokeStyle = cssVar('--text'); ctx.stroke(); ctx.setLineDash([]); }
        ctx.globalAlpha = 1;
        const w = (o.bb[2] - o.bb[0]) * view.s;
        if (w > 70 || isSel) {
          const [sx, sy] = pxToS((o.bb[0] + o.bb[2]) / 2, (o.bb[1] + o.bb[3]) / 2);
          ctx.font = '600 12.5px ' + MAP_FONT;
          const tw = ctx.measureText(a.name).width + 8;
          placed.push([sx - tw / 2, sy - 9, sx + tw / 2, sy + 9]);
          label(a.name, sx, sy, isIn ? ok : ink, 12.5, '650');
        }
      }
      if (drag && drag.preview) { tracePath(drag.preview); ctx.globalAlpha = 0.22; ctx.fillStyle = acc; ctx.fill(); ctx.globalAlpha = 1; ctx.lineWidth = 2.5; ctx.strokeStyle = acc; ctx.stroke(); }
      const sel = selected.value;
      if (sel && ui.tool === 'pan') drawHandles(drag && drag.preview ? drag.previewArea : sel);
    }
    function handles(a) { // screen positions of the editing handles
      const out = [];
      if (a.shape === 'circle') { const c = wToS(a.center[0], a.center[1]); const r = a.radius / M.value.metresPerPixel * view.s; out.push({ t: 'radius', x: c[0] + r, y: c[1] }); return out; }
      const sp = a.points.map(p => wToS(p[0], p[1]));
      let per = 0; sp.forEach((p, i) => { const q = sp[(i + 1) % sp.length]; per += Math.hypot(q[0] - p[0], q[1] - p[1]); });
      if (per / sp.length < 14) return out; // corners too close together on screen to grab one by one: zoom in to edit them
      sp.forEach((p, i) => out.push({ t: 'corner', i, x: p[0], y: p[1] }));
      if (sp.length < 400) sp.forEach((p, i) => { const q = sp[(i + 1) % sp.length]; if (Math.hypot(q[0] - p[0], q[1] - p[1]) > 34) out.push({ t: 'mid', i, x: (p[0] + q[0]) / 2, y: (p[1] + q[1]) / 2 }); });
      return out;
    }
    function drawHandles(a) {
      for (const h of handles(a)) {
        ctx.beginPath();
        if (h.t === 'mid') { ctx.arc(h.x, h.y, 4, 0, Math.PI * 2); ctx.fillStyle = cssVar('--surface-2'); ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = cssVar('--accent'); ctx.stroke(); continue; }
        ctx.rect(h.x - 5, h.y - 5, 10, 10); ctx.fillStyle = h.t === 'corner' && h.i === ui.corner ? cssVar('--accent') : cssVar('--surface-2'); ctx.fill();
        ctx.lineWidth = 2; ctx.strokeStyle = cssVar('--accent'); ctx.stroke();
      }
    }

    // ---------------------------------------------------------------- labels, player, drawing in progress
    function label(text, x, y, color, size = 12, weight = '500') {
      ctx.font = `${weight} ${size}px ${MAP_FONT}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.lineWidth = 3.5; ctx.lineJoin = 'round'; ctx.strokeStyle = cssVar('--surface-2'); ctx.strokeText(text, x, y);
      ctx.fillStyle = color || cssVar('--text'); ctx.fillText(text, x, y);
    }
    function prepLabels() {
      const m = M.value, raw = S.mapInfo?.ok ? S.mapInfo.labels : [];
      labelsPx = raw.filter(l => !l.map || l.map === m.id).map(l => ({ l, p: toPx(m, l.x, l.z), r: kindRank(l.kind) })).sort((a, b) => a.r - b.r);
    }
    let placed = []; // boxes of names already drawn this frame (area names first), so place names avoid them
    function drawLabels() {
      if (!labelsPx) prepLabels();
      const metres = mpp();
      const pos = S.game.connected && S.game.now?.position;
      if (Array.isArray(pos)) { const [px, py] = wToS(pos[0], pos[2]); placed.push([px - 14, py - 28, px + 14, py + 12]); }
      ctx.font = '500 12.5px ' + MAP_FONT;
      let n = 0;
      for (const it of labelsPx) {
        if (metres > RANK_MIN_ZOOM[it.r] && it.r > 0) continue;
        const [sx, sy] = pxToS(it.p[0], it.p[1]);
        if (sx < -50 || sy < -20 || sx > W + 50 || sy > H + 20) continue;
        const w = ctx.measureText(it.l.name).width + 8, box = [sx - w / 2, sy - 9, sx + w / 2, sy + 9];
        if (placed.some(b => b[0] < box[2] && b[2] > box[0] && b[1] < box[3] && b[3] > box[1])) continue;
        placed.push(box);
        ctx.beginPath(); ctx.arc(sx, sy + 11, 2, 0, Math.PI * 2); ctx.fillStyle = cssVar('--text'); ctx.fill();
        label(it.l.name, sx, sy, null, it.r <= 1 ? 13.5 : 12.5, it.r <= 1 ? '650' : '550');
        if (++n > 160) break;
      }
    }
    function drawPlayer() {
      const pos = S.game.connected && S.game.now?.position;
      if (!Array.isArray(pos)) return;
      const [sx, sy] = wToS(pos[0], pos[2]);
      ctx.globalAlpha = otherMapHint.value ? 0.5 : 1; // the player is on the other map (ground / sky islands)
      ctx.beginPath(); ctx.arc(sx, sy, 11, 0, Math.PI * 2); ctx.fillStyle = cssVar('--ok-soft'); ctx.fill();
      ctx.beginPath(); ctx.arc(sx, sy, 6, 0, Math.PI * 2); ctx.fillStyle = cssVar('--ok'); ctx.fill(); ctx.lineWidth = 2.5; ctx.strokeStyle = '#fff'; ctx.stroke();
      label('You', sx, sy - 18, cssVar('--ok'), 12, '650');
      ctx.globalAlpha = 1;
    }
    function drawDrawing() {
      if (!drawing) return;
      const acc = cssVar('--accent');
      ctx.strokeStyle = acc; ctx.fillStyle = acc; ctx.lineWidth = 2; ctx.setLineDash([6, 4]);
      const d = drawing;
      if (d.tool === 'circle' && d.cur) {
        const c = wToS(d.start[0], d.start[1]), r = Math.hypot(d.cur[0] - d.start[0], d.cur[1] - d.start[1]) / M.value.metresPerPixel * view.s;
        ctx.beginPath(); ctx.arc(c[0], c[1], r, 0, Math.PI * 2); ctx.stroke();
        ctx.setLineDash([]); label(Math.round(Math.hypot(d.cur[0] - d.start[0], d.cur[1] - d.start[1])) + ' m', c[0], c[1] - r - 12, acc);
      } else if (d.tool === 'rect' && d.cur) {
        const a = wToS(d.start[0], d.start[1]), b = wToS(d.cur[0], d.cur[1]);
        ctx.strokeRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
      } else if (d.pts.length) {
        ctx.beginPath();
        d.pts.forEach((p, i) => { const s = wToS(p[0], p[1]); if (!i) ctx.moveTo(s[0], s[1]); else ctx.lineTo(s[0], s[1]); });
        if (d.cur && d.tool !== 'lasso') { const s = wToS(d.cur[0], d.cur[1]); ctx.lineTo(s[0], s[1]); }
        ctx.stroke(); ctx.setLineDash([]);
        if (d.tool !== 'lasso') d.pts.forEach((p, i) => { const s = wToS(p[0], p[1]); ctx.beginPath(); ctx.arc(s[0], s[1], i ? 4 : 6, 0, Math.PI * 2); ctx.fill(); });
      }
      ctx.setLineDash([]);
    }
    let cssCache = {}, cssStamp = 0;
    function cssVar(n) {
      const now = performance.now();
      if (now - cssStamp > 1000) { cssCache = {}; cssStamp = now; }
      if (!(n in cssCache)) cssCache[n] = getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#888';
      return cssCache[n];
    }
    function draw(now) {
      frame = 0;
      if (!ctx) return;
      const moving = stepAnim(now || performance.now());
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = cssVar('--surface-3'); ctx.fillRect(0, 0, W, H);
      if (M.value.plain) drawGrid(); else drawTiles();
      if (S.mapShow && typeof ppMapLayer === 'function') ppMapLayer(ctx, { W, H, dpr, map: M.value, wToS }); // places a preview sent here
      placed = [];
      drawAreas(); drawLabels(); drawPlayer(); drawDrawing();
      updateScale();
      if (moving || anim) req();
    }

    // ---------------------------------------------------------------- scale bar, cursor
    const scale = reactive({ px: 100, text: '' });
    function niceLen(m) { const p = Math.pow(10, Math.floor(Math.log10(m))); for (const k of [1, 2, 5, 10]) if (k * p >= m) return k * p; return 10 * p; }
    function updateScale() {
      const metres = niceLen(mpp() * 110);
      scale.px = Math.round(metres / mpp());
      scale.text = metres >= 1000 ? (metres / 1000) + ' km' : metres + ' m';
    }

    // ---------------------------------------------------------------- pointer handling
    const local = (e) => { const r = cv.value.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    function hitArea(sx, sy) {
      const [x, z] = sToW(sx, sy);
      const hits = S.areas.filter(a => areaLook(a, M.value) && Geo.areaContains(a, x, z));
      if (!hits.length) return null;
      hits.sort((a, b) => { const A = Geo.bbox(a), B = Geo.bbox(b); return (A[2] - A[0]) * (A[3] - A[1]) - (B[2] - B[0]) * (B[3] - B[1]); });
      return hits.find(a => a.id === ui.sel) || hits[0]; // the picked one, else the smallest
    }
    function hitHandle(sx, sy) {
      const a = selected.value; if (!a) return null;
      let best = null, bd = 9;
      for (const h of handles(a)) { const d = Math.hypot(h.x - sx, h.y - sy); if (d < bd) { bd = d; best = h; } }
      return best;
    }
    function areaWith(a, fn) { const c = JSON.parse(JSON.stringify(Vue.toRaw(a))); fn(c); return c; }
    function onDown(e) {
      try { cv.value.setPointerCapture(e.pointerId); } catch (err) { /* a pointer the browser no longer tracks */ }
      pointers.set(e.pointerId, local(e));
      if (pointers.size === 2) { // pinch
        const [a, b] = [...pointers.values()];
        pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), s: view.s, anchor: sToPx((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) };
        drag = null; return;
      }
      anim = null;
      const [sx, sy] = local(e), w = sToW(sx, sy);
      if (ui.tool !== 'pan') return startDrawing(w, e);
      const h = hitHandle(sx, sy);
      const a = selected.value;
      if (h && a) {
        if (h.t === 'mid') { // a new corner in the middle of an edge, then drag it
          const before = JSON.parse(JSON.stringify(Vue.toRaw(a)));
          const na = areaWith(a, c => c.points.splice(h.i + 1, 0, [r2(w[0]), r2(w[1])]));
          Object.assign(a, na); ui.corner = h.i + 1;
          drag = { type: 'corner', id: a.id, idx: h.i + 1, orig: before, startW: w, moved: true };
        } else drag = { type: h.t, id: a.id, idx: h.i, orig: JSON.parse(JSON.stringify(Vue.toRaw(a))), startW: w, moved: false };
        if (h.t === 'corner') ui.corner = h.i;
        return;
      }
      const hit = hitArea(sx, sy);
      if (hit && hit.id === ui.sel) { drag = { type: 'move', id: hit.id, orig: JSON.parse(JSON.stringify(Vue.toRaw(hit))), startW: w, moved: false }; return; }
      drag = { type: 'pan', start: [sx, sy], o: [view.ox, view.oy], moved: false, hit: hit?.id || '' };
    }
    function onMove(e) {
      const p = local(e);
      ui.cursor = sToW(p[0], p[1]);
      if (pointers.has(e.pointerId)) pointers.set(e.pointerId, p);
      if (pinch && pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        view.s = clampS(pinch.s * Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d);
        const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
        view.ox = pinch.anchor[0] - mx / view.s; view.oy = pinch.anchor[1] - my / view.s;
        return req();
      }
      if (drawing) { moveDrawing(ui.cursor, p); return req(); }
      if (!drag) { cv.value.style.cursor = ui.tool !== 'pan' ? 'crosshair' : hitHandle(p[0], p[1]) ? 'pointer' : (hitArea(p[0], p[1]) ? 'move' : 'grab'); return; }
      if (drag.type === 'pan') {
        if (Math.hypot(p[0] - drag.start[0], p[1] - drag.start[1]) > 3) drag.moved = true;
        view.ox = drag.o[0] - (p[0] - drag.start[0]) / view.s; view.oy = drag.o[1] - (p[1] - drag.start[1]) / view.s;
        ui.follow = false; return req();
      }
      const a = S.areas.find(x => x.id === drag.id); if (!a) return;
      const w = ui.cursor, dx = w[0] - drag.startW[0], dz = w[1] - drag.startW[1];
      drag.moved = true;
      const o = drag.orig;
      let na;
      if (drag.type === 'move') na = o.shape === 'circle' ? areaWith(o, c => { c.center = [r2(o.center[0] + dx), r2(o.center[1] + dz)]; })
        : areaWith(o, c => { c.points = o.points.map(q => [r2(q[0] + dx), r2(q[1] + dz)]); });
      else if (drag.type === 'radius') na = areaWith(o, c => { c.radius = Math.max(1, r2(Math.hypot(w[0] - o.center[0], w[1] - o.center[1]))); });
      else if (drag.type === 'corner') na = areaWith(a, c => { c.points[drag.idx] = [r2(w[0]), r2(w[1])]; });
      na.updatedMs = (Vue.toRaw(a).updatedMs || 0) + 1e-3 * Math.random();
      Object.assign(a, na); req();
    }
    async function onUp(e) {
      pointers.delete(e.pointerId);
      if (pinch) { if (pointers.size < 2) pinch = null; return; }
      if (drawing) return endDrawingStroke(e);
      const d = drag; drag = null;
      if (!d) return;
      if (d.type === 'pan') { if (!d.moved) { ui.sel = d.hit; ui.corner = -1; } return; }
      if (d.moved) { const a = S.areas.find(x => x.id === d.id); if (a) await saveArea(a, d.orig); }
    }
    function onWheel(e) {
      e.preventDefault();
      const [sx, sy] = local(e);
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      zoomAt(Math.exp(-dy * 0.0018), sx, sy);
    }
    function onDbl(e) {
      if (drawing && drawing.tool === 'poly') { e.preventDefault(); finishPolygon(); return; }
      if (ui.tool === 'pan' && selected.value && selected.value.shape === 'polygon') {
        const [sx, sy] = local(e), h = hitHandle(sx, sy);
        if (h && h.t === 'corner') removeCorner(h.i);
      }
    }

    // ---------------------------------------------------------------- drawing new areas
    function startDrawing(w, e) {
      const t = ui.tool;
      if (t === 'tri' || t === 'poly') {
        if (!drawing) drawing = { tool: t, pts: [], cur: w };
        const first = drawing.pts[0];
        if (first && drawing.pts.length >= 3) { const [fx, fy] = wToS(first[0], first[1]), [sx, sy] = local(e); if (Math.hypot(fx - sx, fy - sy) < 10) return finishPolygon(); }
        drawing.pts.push([r2(w[0]), r2(w[1])]); ui.drawingN = drawing.pts.length;
        if (t === 'tri' && drawing.pts.length === 3) finishPolygon();
        return req();
      }
      drawing = { tool: t, start: w, cur: null, pts: t === 'lasso' ? [w] : [], last: local(e) };
      req();
    }
    function moveDrawing(w, p) {
      if (!drawing) return;
      if (drawing.tool === 'lasso') {
        if (!pointers.size) return;
        if (Math.hypot(p[0] - drawing.last[0], p[1] - drawing.last[1]) >= 3) { drawing.pts.push(w); drawing.last = p; ui.drawingN = drawing.pts.length; }
      } else drawing.cur = w;
    }
    function endDrawingStroke() {
      const d = drawing; if (!d || d.tool === 'tri' || d.tool === 'poly') return; // corners are added on press
      if (d.tool === 'circle') {
        drawing = null;
        const r = d.cur ? Math.hypot(d.cur[0] - d.start[0], d.cur[1] - d.start[1]) : 0;
        if (r * view.s / M.value.metresPerPixel < 4) { toast('Press on the centre and drag outwards to draw a circle.', true); return req(); }
        createArea({ shape: 'circle', center: [r2(d.start[0]), r2(d.start[1])], radius: Math.max(1, r2(r)) });
      } else if (d.tool === 'rect') {
        drawing = null;
        if (!d.cur) return req();
        const a = wToS(d.start[0], d.start[1]), b = wToS(d.cur[0], d.cur[1]);
        if (Math.abs(a[0] - b[0]) < 5 || Math.abs(a[1] - b[1]) < 5) { toast('Drag from one corner to the opposite one to draw a rectangle.', true); return req(); }
        const cs = [[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]]].map(s => sToW(s[0], s[1])).map(q => [r2(q[0]), r2(q[1])]);
        createArea({ shape: 'polygon', points: cs });
      } else if (d.tool === 'lasso') {
        drawing = null;
        const pts = Geo.simplify(d.pts.map(q => [r2(q[0]), r2(q[1])]), Geo.MAX);
        if (pts.length < 3 || Math.abs(Geo.area(pts)) < 1) { toast('Draw around the place to make a lasso shape.', true); return req(); }
        createArea({ shape: 'polygon', points: pts }, d.pts.length > pts.length ? `Thinned the outline from ${d.pts.length} to ${pts.length} corners.` : '');
      }
      ui.drawingN = 0; req();
    }
    function finishPolygon() {
      const d = drawing; if (!d) return;
      drawing = null; ui.drawingN = 0;
      const pts = Geo.tidy(d.pts);
      if (pts.length < 3) { toast('A shape needs at least 3 corners.', true); return req(); }
      createArea({ shape: 'polygon', points: pts });
    }
    function cancelDrawing() { drawing = null; ui.drawingN = 0; req(); }
    function nearestPlace(x, z) {
      let best = null, bd = Infinity;
      for (const l of S.mapInfo?.ok ? S.mapInfo.labels : []) { if (l.map && l.map !== M.value.id) continue; const d = Math.hypot(l.x - x, l.z - z); if (d < bd) { bd = d; best = l; } }
      return best && bd < 3000 ? best.name : '';
    }
    async function createArea(shape, note) {
      const b = Geo.bbox(shape), place = nearestPlace((b[0] + b[2]) / 2, (b[1] + b[3]) / 2);
      let name = place ? `Near ${place}` : `Area ${S.areas.length + 1}`;
      if (S.areas.some(a => a.name === name)) { let i = 2; while (S.areas.some(a => a.name === `${name} ${i}`)) i++; name = `${name} ${i}`; }
      try {
        const r = whereHeights(mapLayer(M.value)); // "on the ground" or "on the sky islands", after the map it is drawn on
        const pack = S.mapPack && packById(S.mapPack) && !packById(S.mapPack).readOnly ? S.mapPack : S.defaultPack;
        const d = await api('POST', '/api/areas', Object.assign({ name, pack }, shape, r ? { minY: r[0], maxY: r[1] } : {}));
        d.item.readOnly = false;
        S.areas.push(d.item); S.lastPublish = d.publish; ui.sel = d.item.id; ui.tool = 'pan';
        undo.push({ id: d.item.id, before: null });
        await refreshUsage();
        toast(`Drew “${name}”. ${note || ''} Give it a name on the left.`);
        nextTick(() => { nameEl.value?.focus(); nameEl.value?.select(); });
      } catch (e) { toast(e.message + ' ' + Object.values(e.data?.errors || {}).join(' '), true); }
      req();
    }

    // ---------------------------------------------------------------- saving, undo
    let nameTimer = null;
    async function saveArea(a, before) {
      if (a.readOnly) {   // a drawn area of the CDBanter pack: it goes back to where it was
        if (before) Object.assign(a, before);
        toast('This area comes with the Original Pack, so it cannot be changed here. Draw your own, or switch on author mode in Settings.', true);
        req(); return;
      }
      ui.saving = true;
      try {
        const body = JSON.parse(JSON.stringify(Vue.toRaw(a)));
        const d = await api('PUT', `/api/areas/${a.id}`, body);
        if (before) undo.push({ id: a.id, before });
        if (undo.length > 60) undo.shift();
        Object.assign(a, d.item); S.lastPublish = d.publish; ui.err = {};
      } catch (e) {
        ui.err = e.data?.errors || {};
        toast(e.message + ' ' + Object.values(ui.err).join(' '), true);
        if (before) Object.assign(a, before);
      } finally { ui.saving = false; req(); }
    }
    function editField(fn) { // name, radius, heights: change, then save a moment later
      const a = selected.value; if (!a) return;
      const before = JSON.parse(JSON.stringify(Vue.toRaw(a)));
      fn(a); req();
      clearTimeout(nameTimer);
      nameTimer = setTimeout(() => saveArea(a, before), 500);
    }
    async function undoLast() {
      const u = undo.pop();
      if (!u) { toast('Nothing to undo.'); return; }
      const a = S.areas.find(x => x.id === u.id);
      if (u.before === null) { // it was just drawn: take it away again
        if (a) { const ok = await deleteArea(a); if (ok && ui.sel === u.id) ui.sel = ''; }
      } else if (a) {
        try { const d = await api('PUT', `/api/areas/${a.id}`, u.before); Object.assign(a, d.item); S.lastPublish = d.publish; ui.sel = a.id; }
        catch (e) { toast(e.message, true); }
      }
      req();
    }
    function removeCorner(i) {
      const a = selected.value; if (!a || a.shape !== 'polygon') return;
      if (a.points.length <= 3) { toast('A shape needs at least 3 corners.', true); return; }
      const before = JSON.parse(JSON.stringify(Vue.toRaw(a)));
      a.points.splice(i, 1); a.updatedMs = (a.updatedMs || 0) + 0.001; ui.corner = -1;
      saveArea(a, before);
    }
    async function del() {
      const a = selected.value; if (!a) return;
      if (await deleteArea(a)) { ui.sel = ''; req(); }
    }

    // ---------------------------------------------------------------- heights
    const myHeight = computed(() => { const p = S.game.connected && S.game.now?.position; return Array.isArray(p) ? p[1] : null; });
    function useMyHeight() {
      const y = myHeight.value; if (y == null) return;
      const n = Math.max(1, Number(ui.plusMinus) || 5);
      ui.pendingBetween = '';
      editField(a => { a.minY = r2(y - n); a.maxY = r2(y + n); });
      keepInView();
    }
    const where = computed(() => selected.value && ui.pendingBetween === selected.value.id ? 'between' : whereOf(selected.value));
    function setWhere(k) {
      const a = selected.value; if (!a || k === where.value) return;
      ui.pendingBetween = '';
      if (k === 'between') { // keep what is stored until both new heights are typed in
        if (myHeight.value != null) return useMyHeight();
        ui.pendingBetween = a.id; ui.draft = { minY: '', maxY: '' }; return;
      }
      const r = whereHeights(k);
      editField(x => { if (r) { x.minY = r[0]; x.maxY = r[1]; } else { delete x.minY; delete x.maxY; } });
      keepInView();
    }
    function setHeight(k, v) {
      const a = selected.value; if (!a) return;
      if (ui.pendingBetween === a.id) {
        ui.draft[k] = v;
        if (ui.draft.minY === '' || ui.draft.maxY === '') return;
        const lo = Number(ui.draft.minY), hi = Number(ui.draft.maxY);
        ui.pendingBetween = '';
        editField(x => { x.minY = lo; x.maxY = hi; });
      } else editField(x => { if (v === '') { delete x[k]; } else x[k] = Number(v); });
      keepInView();
    }
    function keepInView() { // the area no longer shows on this map: show the map it is drawn on now
      const a = selected.value; if (!a || areaLook(a, M.value)) return;
      const m = mapOfLayer(areaHome(a));
      if (m) { showMap(m.id); toast(`“${a.name}” is now shown on the ${m.layer === 'sky' ? 'sky islands' : 'ground'} map.`); }
    }

    // ---------------------------------------------------------------- ground / sky islands
    function showMap(id) { // keeps the same spot in the middle and the same scale
      const from = M.value, to = allMaps().find(m => m.id === id);
      if (!to || to.id === from.id) return;
      const c = W ? sToW(W / 2, H / 2) : null, metres = W ? mpp() : null;
      S.mapId = to.id; labelsPx = null; anim = null;
      if (selected.value && !areaLook(selected.value, to)) { ui.sel = ''; ui.corner = -1; } // not shown there
      if (c) { view.s = to.metresPerPixel / metres; const p = toPx(to, c[0], c[1]); view.ox = p[0] - W / 2 / view.s; view.oy = p[1] - H / 2 / view.s; }
      req();
    }
    const layerOfMap = computed(() => mapLayer(M.value));
    // The player is on the other map (higher than the split = on the sky islands): suggest it, never switch by itself.
    const otherMapHint = computed(() => {
      const h = heightsInfo(), y = myHeight.value;
      if (!hasSkyMap() || !h || y == null) return '';
      const on = y > h.split ? 'sky' : 'ground';
      return on !== layerOfMap.value ? on : '';
    });
    function showLayer(layer) { const m = mapOfLayer(layer); if (m) showMap(m.id); }

    // ---------------------------------------------------------------- searching places and areas
    const placeHits = computed(() => {
      const w = ui.q.toLowerCase().split(/\s+/).filter(Boolean);
      if (!w.length) return [];
      const labs = (S.mapInfo?.ok ? S.mapInfo.labels : []).filter(l => w.every(x => l.name.toLowerCase().includes(x)))
        .sort((a, b) => kindRank(a.kind) - kindRank(b.kind) || a.name.length - b.name.length).slice(0, 12).map(l => ({ t: 'place', l }));
      const ars = S.areas.filter(a => w.every(x => a.name.toLowerCase().includes(x))).slice(0, 6).map(a => ({ t: 'area', a }));
      return ars.concat(labs);
    });
    function goPlace(l) { if (l.map && l.map !== M.value.id) showMap(l.map); flyToWorldBox([l.x, l.z, l.x, l.z], kindRank(l.kind) <= 1 ? 6000 : kindRank(l.kind) === 2 ? 2500 : 800); ui.hoverLabel = l.name; }
    function goArea(a) { if (!areaLook(a, M.value)) { const m = mapOfLayer(areaHome(a)); if (m) showMap(m.id); } ui.sel = a.id; ui.tool = 'pan'; flyToWorldBox(Geo.bbox(a), 150); }
    function onSearchKey(e) { if (e.key === 'Enter' && placeHits.value[0]) { const h = placeHits.value[0]; h.t === 'place' ? goPlace(h.l) : goArea(h.a); } }
    const areaList = computed(() => {
      const w = ui.listQ.toLowerCase().split(/\s+/).filter(Boolean);
      return S.areas.filter(a => areaLook(a, M.value) && w.every(x => a.name.toLowerCase().includes(x))).slice().sort((a, b) => a.name.localeCompare(b.name));
    });
    const otherMapAreas = computed(() => S.areas.filter(a => !areaLook(a, M.value)).length);
    function centreOnMe() {
      const pos = S.game.connected && S.game.now?.position;
      if (!Array.isArray(pos)) { toast('The game has not reported where you are.', true); return; }
      flyToWorldBox([pos[0], pos[2], pos[0], pos[2]], 500);
    }
    function home() { animateTo(homeView(), 450); }
    function zoomBtn(f) { zoomAt(f, W / 2, H / 2, 220); }
    function setTool(k) { cancelDrawing(); ui.tool = k; if (k !== 'pan') ui.corner = -1; }

    // ---------------------------------------------------------------- keys
    function onKey(e) {
      if (S.tab !== 'map' || S.tour.on && e.key !== 'Escape') return;
      const t = e.target, typing = t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT';
      if (typing) return;
      if (e.key === 'Escape') { if (drawing) cancelDrawing(); else if (ui.tool !== 'pan') setTool('pan'); else { ui.sel = ''; req(); } }
      else if (e.key === 'Enter' && drawing && drawing.tool === 'poly') finishPolygon();
      else if (e.key === 'Backspace' && drawing && drawing.pts.length) { drawing.pts.pop(); ui.drawingN = drawing.pts.length; req(); e.preventDefault(); }
      else if ((e.key === 'Delete' || e.key === 'Backspace') && ui.corner >= 0 && selected.value?.shape === 'polygon') { removeCorner(ui.corner); e.preventDefault(); }
      else if ((e.ctrlKey || e.metaKey) && (e.key === 'z' || e.key === 'Z')) { e.preventDefault(); undoLast(); }
      else if (e.key === '+' || e.key === '=') zoomBtn(1.6);
      else if (e.key === '-') zoomBtn(1 / 1.6);
    }

    // ---------------------------------------------------------------- life cycle
    let ro = null, poll = null;
    function resize() {
      const r = wrap.value.getBoundingClientRect();
      const cx = view.ox + W / 2 / view.s, cy = view.oy + H / 2 / view.s, first = !W;
      W = Math.max(50, r.width); H = Math.max(50, r.height); dpr = window.devicePixelRatio || 1;
      cv.value.width = Math.round(W * dpr); cv.value.height = Math.round(H * dpr);
      cv.value.style.width = W + 'px'; cv.value.style.height = H + 'px';
      if (first) Object.assign(view, homeView()); else { view.ox = cx - W / 2 / view.s; view.oy = cy - H / 2 / view.s; }
      req();
    }
    function applyFocus() {
      const f = S.mapFocus; if (!f) return;
      S.mapFocus = null;
      if (f.area) { const a = areaById(f.area); if (a) goArea(a); }
      if (f.me) { ui.follow = true; centreOnMe(); }
      if (f.box) { ui.follow = false; flyToWorldBox(f.box, 300); } // "Open the map here" on a place preview
    }
    window.cdbMap = { view, wToS, sToW, ui, zoomAt, flyToWorldBox, draw: () => draw(performance.now()) }; // for checking the page from the browser's console
    let alive = true;
    onMounted(async () => {
      await loadMapInfo(); ui.loaded = true;
      await nextTick();
      // the tab was left while the map's description was loading (Alt+4 then Alt+5): nothing to set up (web tool
      // 0.7.5; before, it failed with "Cannot read properties of null (reading 'getContext')")
      if (!alive || !cv.value) return;
      ctx = cv.value.getContext('2d');
      ro = new ResizeObserver(resize); ro.observe(wrap.value);
      resize();
      window.addEventListener('keydown', onKey);
      applyFocus();
      poll = setInterval(() => { if (ui.follow && S.game.connected) { const p = S.game.now?.position; if (Array.isArray(p)) { const [sx, sy] = wToS(p[0], p[2]); if (sx < W * 0.25 || sx > W * 0.75 || sy < H * 0.25 || sy > H * 0.75) centreOnMe(); } } req(); }, 1000);
    });
    onBeforeUnmount(() => { alive = false; ro?.disconnect(); window.removeEventListener('keydown', onKey); clearInterval(poll); if (frame) cancelAnimationFrame(frame); });
    watch(() => S.mapFocus, applyFocus);
    watch(() => [S.areas.length, ui.sel, S.theme, S.mapShow], req);
    watch(() => ui.sel, () => { ui.pendingBetween = ''; });
    watch(() => S.mapInfo, () => { labelsPx = null; pxCache.clear(); if (W) { Object.assign(view, homeView()); req(); } });
    async function lookAgain() { const d = await loadMapInfo(true); toast(d.ok ? 'The map is there now.' : d.message, !d.ok); }
    // a new Studio draws the map in the background after its first start (firststart.py); this starts it when it is missing
    async function drawMap() {
      try { await api('POST', '/api/setup/map'); } catch (e) { toast(e.message, true); return; }
      await loadMapInfo(true); toast('Drawing the map from the game files: about five minutes. Press “Look again” when it is done.');
    }

    const toolHelp = computed(() => TOOLS.find(t => t.k === ui.tool)?.help || '');
    const fmt = (v) => v == null ? '' : Math.round(v).toLocaleString();
    const shapeText = (a) => a.shape === 'circle' ? `Circle, ${Math.round(a.radius)} m from the centre to the edge` : `${a.points.length} corners`;
    const crosses = computed(() => selected.value?.shape === 'polygon' && selected.value.points.length <= 400 && Geo.crosses(selected.value.points));
    const returnArea = computed(() => S.mapReturn && selected.value);
    // the packs a drawn area can be in (new ones go into S.mapPack, set by a pack's "Draw a new area")
    const areaPacks = computed(() => S.packs.filter(p => !p.readOnly));
    return { areaPacks, packName,
      S, ui, wrap, cv, nameEl, TOOLS, scale, selected, placeHits, areaList, toolHelp, fmt, shapeText, crosses, myHeight, returnArea,
      where, setWhere, hasSkyMap, heightsInfo, layerOfMap, otherMapHint, showLayer, otherMapAreas, mapOfLayer,
      onDown, onMove, onUp, onWheel, onDbl, setTool, zoomBtn, home, centreOnMe, goPlace, goArea, onSearchKey, editField, setHeight, useMyHeight,
      undoLast, del, lookAgain, drawMap, usedText, areaUsers, useAreaForReturn, finishPolygon, cancelDrawing,
      cancelReturn: () => { const r = S.mapReturn; S.mapReturn = null; if (r) { if (r.kind === 'conv') { S.activeConv = r.id; S.tab = 'conversations'; } else { S.activeRotation = r.id; S.tab = 'rotations'; } } }, // a member returns to its rotation too
      openUser: (u) => { if (u.type === 'rotation') { S.activeRotation = u.id; S.tab = 'rotations'; } else { S.activeConv = u.id; S.tab = 'conversations'; } } };
  },
  template: `
  <div class="mappage">
    <aside class="mapside">
      <div class="note ok" v-if="S.mapReturn">
        Drawing an area for <b>“{{ S.mapReturn.label }}”</b>. Pick a drawing tool above the map and draw it (or click an existing area), name it, then press the button below.
        <div class="row-actions" style="margin-top:6px">
          <button class="btn sm primary" :disabled="!selected" @click="useAreaForReturn(selected.id)">{{ selected ? 'Use “' + selected.name + '” and go back' : 'Draw or pick an area first' }}</button>
          <button class="btn sm ghost" @click="cancelReturn">Go back without one</button>
        </div>
      </div>
      <div class="note info" v-if="ui.loaded && S.mapInfo && !S.mapInfo.ok">
        <b>The game's map is not here yet.</b> {{ S.mapInfo.message }}
        You can still draw areas on the plain grid; they are in the game's own coordinates and will sit in the right place once the map is built.
        <div class="row-actions" style="margin-top:6px"><button class="btn sm primary" v-if="S.mapInfo.canDraw" @click="drawMap">Draw the map</button><button class="btn sm" @click="lookAgain">Look again</button></div>
      </div>
      <label class="field mappack"><span>New drawn areas go into the pack</span>
        <select v-model="S.mapPack" aria-label="The pack new drawn areas go into"><option value="">{{ packName(S.defaultPack) }}</option><option v-for="p in areaPacks.filter(p => p.id !== S.defaultPack)" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
      <div class="msearch">
        <div class="searchfield"><Icon name="search" /><input type="search" v-model="ui.q" @keydown="onSearchKey" placeholder="Find a place or an area by name…" aria-label="Find a place"></div>
        <div class="mhits" v-if="placeHits.length">
          <div v-for="(h, i) in placeHits" :key="i" class="mhit" @click="h.t==='place' ? goPlace(h.l) : goArea(h.a)">
            <template v-if="h.t==='place'"><span>{{ h.l.name }}</span><span class="small faint">{{ h.l.kind.replace('region.', '') }}{{ hasSkyMap() && h.l.map === mapOfLayer('sky')?.id ? ' · sky islands' : '' }}</span></template>
            <template v-else><AreaShape :area="h.a" :size="16" /><span>{{ h.a.name }}</span><span class="small faint">your area</span></template>
          </div>
        </div>
        <div class="small faint" v-else-if="ui.q">No place or area with that name.</div>
      </div>

      <div class="card aedit" v-if="selected">
        <h3><AreaShape :area="selected" /> <span style="flex:1">Area</span><span class="chip" v-if="selected.readOnly">Original Pack</span><span class="saved" v-else :class="{pending: ui.saving}" style="font-family:var(--font-sans)">{{ ui.saving ? 'Saving…' : 'Saved' }}</span></h3>
        <div class="small muted" v-if="selected.readOnly">This area comes with the Original Pack: use it in your dialogues and rotations; it cannot be changed here.</div>
        <fieldset class="ro-set" :disabled="selected.readOnly">
        <label class="field"><span>Name</span><input ref="nameEl" type="text" :value="selected.name" @input="editField(a => { a.name = $event.target.value })" maxlength="80"><span class="err" v-if="ui.err.name">{{ ui.err.name }}</span></label>
        <div class="small muted">{{ shapeText(selected) }} · <span class="id" title="the id the game uses">{{ selected.id }}</span></div>
        <label class="field"><span>Saved in</span>
          <select :value="selected.pack" @change="editField(a => { a.pack = $event.target.value })" aria-label="The pack this drawn area is saved in">
            <option v-if="selected.readOnly" :value="selected.pack">{{ packName(selected.pack) }}</option>
            <option v-for="p in areaPacks" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
        <label class="field" v-if="selected.shape==='circle'"><span>Radius (metres from the centre to the edge)</span>
          <input v-keep type="number" min="1" step="1" :value="selected.radius" @change="editField(a => { a.radius = Math.max(1, Number($event.target.value) || 1) })"></label>
        <div class="small faint" v-else>{{ selected.points.length > 60 ? 'Zoom in to see its corners. ' : '' }}Drag a corner to move it; drag a small round dot between two corners to add one; double-click a corner (or pick it and press Delete) to remove it.</div>
        <div class="warn" v-if="crosses">The outline crosses itself. It still works, but the parts that overlap may count as outside; drag a corner to untangle it.</div>
        <div class="heights" role="radiogroup" aria-label="Where does it count?">
          <div class="small"><b>Where does it count?</b></div>
          <template v-if="heightsInfo()">
            <label class="hchoice"><input type="radio" name="where" :checked="where==='ground'" @change="setWhere('ground')"> <span>On the ground <span class="small faint">— not on a sky island above it</span></span></label>
            <label class="hchoice"><input type="radio" name="where" :checked="where==='sky'" @change="setWhere('sky')"> <span>On the sky islands <span class="small faint">— only up there, not on the ground below</span></span></label>
          </template>
          <label class="hchoice"><input type="radio" name="where" :checked="where==='between'" @change="setWhere('between')"> <span>Only between these heights <span class="small faint">— for places above each other, like a cave under a town</span></span></label>
          <label class="hchoice"><input type="radio" name="where" :checked="where==='any'" @change="setWhere('any')"> <span>At any height</span></label>
          <template v-if="where==='between'">
            <div class="row-actions">
              <label class="field"><span>Lowest (m)</span><input v-keep type="number" :value="ui.pendingBetween===selected.id ? ui.draft.minY : selected.minY" @change="setHeight('minY', $event.target.value)"></label>
              <label class="field"><span>Highest (m)</span><input v-keep type="number" :value="ui.pendingBetween===selected.id ? ui.draft.maxY : selected.maxY" @change="setHeight('maxY', $event.target.value)"></label>
            </div>
            <div class="small faint" v-if="ui.pendingBetween===selected.id">Type both heights; until then it keeps counting where it did.</div>
            <div class="row-actions" v-if="myHeight != null">
              <button class="btn sm" @click="useMyHeight">Use my height now ± </button><input type="number" min="1" v-model.number="ui.plusMinus" style="width:64px"> m <span class="small faint">(you stand at {{ Math.round(myHeight) }} m)</span>
            </div>
            <div class="small faint" v-else>With the game connected, a button here takes your current height.</div>
          </template>
          <span class="err" v-if="ui.err.minY || ui.err.maxY">{{ ui.err.minY || ui.err.maxY }}</span>
        </div>
        <div class="small"><b>Used by:</b> <template v-if="areaUsers(selected.id).length"><span v-for="(u, i) in areaUsers(selected.id)" :key="u.id"><a href="#" @click.prevent="openUser(u)">{{ u.type === 'rotation' ? 'rotation ' : '' }}“{{ u.name || u.id }}”</a>{{ i < areaUsers(selected.id).length - 1 ? ', ' : '' }}</span></template><span class="muted" v-else>nothing yet. Pick it in a dialogue (“Entering a drawn area”) or a rotation.</span></div>
        </fieldset>
        <div class="row-actions">
          <button class="btn sm" @click="undoLast" title="Ctrl+Z"><Icon name="undo" />Undo</button>
          <button class="btn sm ghost danger" @click="del" :disabled="selected.readOnly"><Icon name="trash" />Delete</button>
          <span class="spacer"></span>
          <button class="btn sm primary" @click="ui.sel=''"><Icon name="check" />Done</button>
        </div>
      </div>

      <div class="alist">
        <div class="alist-head"><h2>Drawn areas{{ hasSkyMap() ? (layerOfMap === 'sky' ? ' on the sky islands' : ' on the ground') : '' }} <span class="small faint" style="font-family:var(--font-sans)">{{ hasSkyMap() ? areaList.length : S.areas.length }}</span></h2><Help k="area" /></div>
        <div class="searchfield" v-if="S.areas.length > 6"><Icon name="search" /><input type="search" v-model="ui.listQ" placeholder="Find an area…"></div>
        <div v-if="hasSkyMap() && otherMapAreas" class="small faint">{{ otherMapAreas }} more on the <a href="#" @click.prevent="showLayer(layerOfMap === 'sky' ? 'ground' : 'sky')">{{ layerOfMap === 'sky' ? 'ground' : 'sky islands' }} map</a>.</div>
        <div v-if="!S.areas.length" class="small muted">None yet. Pick Circle, Rectangle, Triangle, Corners or Lasso above the map and draw one.</div>
        <div v-for="a in areaList" :key="a.id" class="arow" :class="{sel: a.id===ui.sel}" @click="goArea(a)">
          <AreaShape :area="a" />
          <div style="min-width:0"><div class="n" :title="a.name">{{ a.name }}</div><div class="small muted ellip" :title="usedText(a.id) + ' · pack ' + packName(a.pack)">{{ usedText(a.id) }} · {{ packName(a.pack) }}</div></div>
        </div>
      </div>
    </aside>
    <section class="mapmain" ref="wrap" data-tour="map-canvas">
      <canvas ref="cv" @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp" @wheel="onWheel" @dblclick="onDbl" @pointerleave="ui.cursor=null" aria-label="The map. Drag to move, wheel to zoom."></canvas>
      <div class="mtools" data-tour="map-tools">
        <button v-for="t in TOOLS" :key="t.k" class="btn" :class="{on: ui.tool===t.k}" :aria-pressed="ui.tool===t.k" @click="setTool(t.k)" :title="t.help"><Icon :name="t.icon" /><span class="tool-label">{{ t.label }}</span></button>
      </div>
      <div class="mhelp small" v-if="ui.tool !== 'pan' || ui.drawingN">{{ toolHelp }}
        <template v-if="ui.drawingN && ui.tool==='poly'"> · {{ ui.drawingN }} corner{{ ui.drawingN===1?'':'s' }} <button class="btn sm" @click="finishPolygon" :disabled="ui.drawingN < 3">Finish</button></template>
        <button class="btn sm" @click="setTool('pan')"><Icon name="x" />Stop drawing</button></div>
      <div class="mzoom">
        <button class="btn icon" @click="zoomBtn(1.6)" title="Zoom in (+)" aria-label="Zoom in"><Icon name="plus" /></button>
        <button class="btn icon" @click="zoomBtn(1/1.6)" title="Zoom out (-)" aria-label="Zoom out"><Icon name="minus" /></button>
        <button class="btn icon" @click="home" title="The whole map" aria-label="The whole map"><Icon name="home" /></button>
        <button class="btn icon" :class="{on: ui.follow}" :aria-pressed="ui.follow" @click="ui.follow = !ui.follow; ui.follow && centreOnMe()" :disabled="!S.game.connected || !Array.isArray(S.game.now?.position)" title="Centre on me (and keep following)" aria-label="Centre on me"><Icon name="crosshair" /></button>
      </div>
      <div class="mlayer" v-if="hasSkyMap()">
        <div class="mlayer-hint small" v-if="otherMapHint">You are {{ otherMapHint === 'sky' ? 'on the sky islands' : 'on the ground' }} ({{ fmt(myHeight) }} m high). <button class="btn sm" @click="showLayer(otherMapHint)">Show {{ otherMapHint === 'sky' ? 'the sky islands' : 'the ground' }}</button></div>
        <div class="mlayer-switch" role="radiogroup" aria-label="Which map">
          <button class="btn" role="radio" :aria-checked="layerOfMap==='ground'" :class="{on: layerOfMap==='ground'}" @click="showLayer('ground')" title="The ground: towns, roads, caves">Ground</button>
          <button class="btn" role="radio" :aria-checked="layerOfMap==='sky'" :class="{on: layerOfMap==='sky'}" @click="showLayer('sky')" title="The sky islands that float high above the ground (same places on the map, 1,400 m and more higher up)">Sky islands</button>
        </div>
      </div>
      <div class="mshow small" v-if="S.mapShow"><span>Showing</span><b :title="S.mapShow.title">{{ S.mapShow.title }}</b><button class="btn sm ghost" @click="S.mapShow = null"><Icon name="x" />Hide</button></div>
      <div class="mfoot small">
        <span class="scalebar"><i :style="{width: scale.px + 'px'}"></i>{{ scale.text }}</span>
        <span v-if="ui.cursor" class="faint">x {{ fmt(ui.cursor[0]) }} · z {{ fmt(ui.cursor[1]) }}</span>
        <span v-if="S.game.connected && Array.isArray(S.game.now?.position)" class="ok-text">You: x {{ fmt(S.game.now.position[0]) }} · z {{ fmt(S.game.now.position[2]) }} · height {{ fmt(S.game.now.position[1]) }}</span>
      </div>
    </section>
  </div>`,
};
