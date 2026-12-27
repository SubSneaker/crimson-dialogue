/* Crimson Dialogue Studio: the Cutscenes tab (experimental; cutscenes.py, CONTRACT.md 6x and 6y).
   One cutscene of the game on a time line: its shots, who says what when, the faces. Two kinds of things are made here:
     your own lines during it   ordinary dialogues with the start "During a cutscene" (the plugin says them)
     changes to it              cut out, more time, shots, cameras, faces, movements, places, its own lines, what comes next: kept as
                                a list in a pack, made into a mod of its own ("Crimson Dialogue Cutscenes") that the mod manager serves
   Every time in a change is one of the game's own cutscene; what the page shows is the time as the player gets it.
   Loaded after app.js; the parts are registered in tour.js. */
'use strict';

// ------------------------------------------------------------------ time
const CutTime = {
  // The cutscene in pieces, in order: "play" (a to b of a part), "cut" (a to b, not shown), "hold" (n seconds added at a).
  // D: where the piece begins on the page (what is cut out still has its place there), R: when, for the player.
  pieces(c, changes) {
    const out = []; let D = 0, R = 0;
    for (const p of c.parts) {
      const mine = (op) => (changes || []).filter(x => x.op === op && x.part === p.name);
      const cuts = [];
      for (const [a, b] of (p.cuts || []).concat(mine('cut').map(x => [x.from, x.to])).map(x => [Math.max(0, x[0]), Math.min(p.length, x[1])]).sort((x, y) => x[0] - y[0])) {
        const last = cuts[cuts.length - 1];
        if (last && a <= last[1] + .02) last[1] = Math.max(last[1], b); else if (b > a) cuts.push([a, b]);
      }
      const marks = cuts.map(x => ({ at: x[0], to: x[1] }))
        .concat(mine('hold').filter(x => !cuts.some(y => x.at > y[0] && x.at < y[1])).map(x => ({ at: Math.min(x.at, p.length), n: x.seconds }))).sort((x, y) => x.at - y.at);
      let x = 0;
      const add = (kind, a, b, n) => { if (n <= 0) return; out.push({ kind, part: p.name, a, b, n, D, R }); D += n; if (kind !== 'cut') R += n; };
      for (const k of marks) {
        if (k.at > x) { add('play', x, k.at, k.at - x); x = k.at; }
        if (k.n) add('hold', k.at, k.at, k.n); else { add('cut', k.at, k.to, k.to - k.at); x = k.to; }
      }
      if (x < p.length) add('play', x, p.length, p.length - x);
    }
    return { list: out, D, R };
  },
  // Where a moment of a part is. end: the end of something that stops there (before time that is added at that very moment).
  at(ps, part, t, end) {
    const mine = ps.list.filter(x => x.part === part);
    let hit = mine.find(x => x.kind !== 'hold' && (end ? t > x.a && t <= x.b + 1e-6 : t >= x.a - 1e-6 && t < x.b - 1e-6));
    if (!hit) hit = t <= 0 ? mine[0] : mine[mine.length - 1];
    if (!hit) return { D: 0, R: 0, cut: false };
    const by = Math.max(0, Math.min(hit.n, hit.kind === 'hold' ? hit.n : t - hit.a));
    return { D: hit.D + by, R: hit.R + (hit.kind === 'cut' ? 0 : by), cut: hit.kind === 'cut' };
  },
  fromD(ps, D) {
    const x = ps.list.find(y => D < y.D + y.n) || ps.list[ps.list.length - 1];
    if (!x) return null;
    const by = Math.max(0, Math.min(x.n, D - x.D));
    return { part: x.part, t: x.kind === 'hold' ? x.a : x.a + by, R: x.R + (x.kind === 'cut' ? 0 : by), D: x.D + by, kind: x.kind };
  },
  fromR(ps, R) {
    const x = ps.list.find(y => y.kind !== 'cut' && R < y.R + y.n) || ps.list[ps.list.length - 1];
    return x ? x.D + Math.max(0, Math.min(x.n, R - x.R)) : 0;
  },
  words(s) { s = Math.max(0, Math.round(s * 10) / 10); return Math.floor(s / 60) + ':' + (s % 60 < 10 ? '0' : '') + (s % 60).toFixed(1); },
};
const cutSecs = (n) => { n = Math.round(n * 10) / 10; return n + (n === 1 ? ' second' : ' seconds'); };

// ------------------------------------------------------------------ cutscenes looked up (kept while the page is open)
const cutBook = reactive({});       // cutscene id -> {d} or {err}
const cutAsked = new Map();
function loadCut(id, again) {
  if (again) cutAsked.delete(id);
  if (!cutAsked.has(id)) cutAsked.set(id, get('/api/cutscenes/scene?' + qs({ id })).then(d => { cutBook[id] = { d }; return d; }, e => { cutBook[id] = { err: e.message }; cutAsked.delete(id); throw e; }));
  return cutAsked.get(id);
}
function needCut(id) { if (id && !cutBook[id] && !cutAsked.has(id)) setTimeout(() => loadCut(id).catch(() => { /* said where it is shown */ }), 0); }
const cutLines = (d) => (d ? d.cutscene.parts.flatMap(p => p.lines.map(l => Object.assign({ part: p.name, o: p.at + l.t }, l))) : []);
const cutLineText = (l) => (l.text ? l.text : l.breath || !l.speaker ? `(${l.speaker || 'someone'} breathes)` : `(${l.speaker}, no words)`);
// the words of the line a start counts from; '' while they are not known yet
function cutLineWords(t) {
  for (const id of t.cutscenes || []) {
    needCut(id);
    const l = cutLines(cutBook[id]?.d).find(x => x.key.toLowerCase() === t.after);
    if (l) return cutLineText(l);
  }
  return '';
}
function openCutscene(id) { if (!cutsOn()) { S.tab = 'settings'; return; } S.cutFocus = id; S.tab = 'cutscenes'; }
const cutStarts = (c) => CDBLogic.convTriggers(c).map((t, i) => ({ t, i })).filter(x => x.t.kind === 'in_cutscene');

// "Counted from the beginning of": the cutscene, or one of its lines
const CutLineSelect = {
  props: { modelValue: String, cutscenes: Array },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    watch(() => (p.cutscenes || []).slice(), v => v.forEach(needCut), { immediate: true });
    const groups = computed(() => (p.cutscenes || []).map(id => ({ id, d: cutBook[id]?.d, err: cutBook[id]?.err, lines: cutLines(cutBook[id]?.d) })));
    const known = computed(() => !p.modelValue || groups.value.some(g => g.lines.some(l => l.key.toLowerCase() === p.modelValue)));
    const waiting = computed(() => groups.value.some(g => !g.d && !g.err));
    return { groups, known, waiting, emit, catLabel, cutLineText, words: CutTime.words, openCutscene, cutsOn };
  },
  template: `<div class="cutline"><select :value="modelValue" @change="emit('update:modelValue', $event.target.value)" aria-label="Counted from the beginning of" :disabled="!groups.length">
      <option value="">the cutscene</option>
      <option v-if="!known" :value="modelValue">{{ waiting ? 'Loading…' : 'a line that is not in it: ' + modelValue }}</option>
      <optgroup v-for="g in groups.filter(g => g.lines.length)" :key="g.id" :label="'The lines of “' + catLabel('cutscene', g.id) + '”'">
        <option v-for="l in g.lines" :key="l.part + l.ref.id" :value="l.key.toLowerCase()">{{ words(l.o) }} {{ l.speaker ? l.speaker + ': ' : '' }}{{ cutLineText(l) }}</option></optgroup>
    </select>
    <span class="row-actions" v-if="groups.length && cutsOn()"><button type="button" class="btn sm" v-for="g in groups" :key="g.id" @click="openCutscene(g.id)"><Icon name="film" />{{ groups.length > 1 ? 'Time line of “' + catLabel('cutscene', g.id) + '”' : 'Pick the moment on the time line' }}</button></span>
    <span class="err" v-for="g in groups.filter(g => g.err)" :key="'e' + g.id">{{ g.err }}</span></div>`,
};

// ------------------------------------------------------------------ what was done, to take it back (Ctrl+Z) and do it again
// For each cutscene, kept while the page is open. A step: {what, kind, a: how it was, b: how it is}, or {what, list: steps that go together}
//   changes  one pack's list: {changes, on}       start  when one of your dialogues comes: {trigger, extraTriggers}
//   have     a whole dialogue of yours, null where it is not there
const cutPast = reactive({});
const cutPlain = (x) => JSON.stringify(x), cutCopy = (x) => (x == null ? null : JSON.parse(JSON.stringify(x)));

// What the game waits for in a stretch you play, in its own word (cutedit.py chain)
const CUT_UNTIL = {
  enterTrigger: 'until you walk to a certain spot', enterTrigger_front: 'until you walk to a certain spot', enterGamePlayTriggerTag: 'until you walk to a certain spot',
  exitTrigger: 'until you leave a certain spot', exitGamePlayTriggerTag: 'until you leave a certain spot', interaction: 'until you talk to somebody or use something',
  kill: 'until somebody is beaten', AI_BossPhase: 'until the boss fight reaches its next stage', AI_Runaway: 'until the enemy runs away', haveItem: 'until you have a certain item',
  getItem: 'until you pick something up', completeMission: 'until a mission is done', ride: 'until you ride', rideVehicleType: 'until you ride',
  completeLoading: 'while the game loads', completeLoading_level: 'while the game loads',
};
const cutNth = (n) => n + (n % 10 === 1 && n % 100 !== 11 ? 'st' : n % 10 === 2 && n % 100 !== 12 ? 'nd' : n % 10 === 3 && n % 100 !== 13 ? 'rd' : 'th');

const CUT_STATES = {
  off: ['Switched off', ''], packOff: ['Its pack is switched off', ''], waiting: ['Not in the game yet', 'warn-text'], installed: ['In the mod manager', 'ok-text'],
  changed: ['The game was updated: install again', 'warn-text'], broken: ['No longer fits', 'err'],
};

const CUT_ICONS = { hold: 'clock', cut: 'cut', shot: 'film', camera: 'camera', face: 'user', move: 'user', place: 'user', show: 'eye', line: 'lines', next: 'chevron-right' };
const clockNow = () => new Date().toTimeString().slice(0, 5);

// ------------------------------------------------------------------ the page
const CutscenesPage = {
  components: { KeyPicker, CatInfo, PlayButton, CutStage, CutMove, CutTool, CutGame, LineText },
  setup() {
    const id = ref(lsGet('cdb.cut', '')), d = ref(null), err = ref(''), busy = ref(false), loading = ref(false);
    const st = ref(null), stErr = ref(''), msg = ref(''), msgBad = ref(false), installing = ref(false);
    const pos = reactive({ part: '', t: 0 }), sel = ref(null), zoom = ref(1), everyone = ref(false);
    const form = reactive({ hold: 3, cut: 2, who: '' });
    const run = reactive({ on: false, D: 0 }); let runNo = 0, sounds = [];   // listening to it
    const drifted = ref([]);           // own lines that a change moved to another moment of the picture
    const pack = ref(S.defaultPack), savedAt = ref('');      // the pack that what is made here goes into; when something was last kept
    const tool = ref(''), edit = shallowRef(null), toolEl = ref(null);   // the open tool at the marker; the kept change that is being changed: {i, c}

    // ---- which cutscene
    async function open(k, again) {
      if (!k) return;
      stop(); id.value = k; err.value = ''; loading.value = true;
      try {
        const x = await loadCut(k, again);
        if (id.value !== k) return;
        shutNow(); d.value = x; id.value = x.id; if (x.id !== k) cutBook[x.id] = { d: x };
        lsSet('cdb.cut', x.id); if (!cutPast[x.id]) cutPast[x.id] = { done: [], undone: [] }; drifted.value = []; sel.value = null; form.who = ''; savedAt.value = '';
        // the pack that already has something for this cutscene; otherwise the one used last
        const mineIn = S.convs.find(c => !packById(c.pack)?.readOnly && cutStarts(c).some(y => here(y.t)))?.pack, last = lsGet('cdb.cutPack', '');
        pack.value = x.changes.length ? x.pack || S.defaultPack : mineIn || (packById(last) && !packById(last).readOnly ? last : x.pack || S.defaultPack);
        needNames('cutscene', [x.id]); pos.part = x.cutscene.parts[0]?.name || ''; pos.t = 0;
        for (const o of S.convs) if (cutStarts(o).length) resolveLines(convLines(o));
      } catch (e) { if (id.value === k) { d.value = null; err.value = e.message; } }
      finally { if (id.value === k || d.value) loading.value = false; }
    }
    async function status() {
      try {
        const [a, b] = await Promise.all([get('/api/cutscenes'), get('/api/recordings/install-status')]);
        st.value = a; stErr.value = a.problem || ''; S.recInstall = b.items || {};
      } catch (e) { stErr.value = e.message; }
    }
    // while the game is open nothing can be installed: look again now and then, so that the button wakes up by itself
    const again = setInterval(() => { if (st.value?.gameRunning && !document.hidden && (needs.value.cuts || needs.value.voices)) status(); }, 10000);
    onBeforeUnmount(() => clearInterval(again));
    watch(() => S.cutFocus, (k) => { if (k) { S.cutFocus = null; open(k, true); } }, { immediate: true });
    onMounted(() => { status(); if (!S.recReady) loadRecordings(); if (id.value && !d.value && !loading.value) open(id.value, true); });
    onBeforeUnmount(() => stop());
    // everything of yours: changed cutscenes, and those one of your dialogues is heard in
    const mine = computed(() => {
      const by = new Map(), rank = ['off', 'packOff', 'installed', 'waiting', 'changed', 'broken'];
      for (const x of st.value?.cutscenes || []) {           // (several packs can change the same one)
        const e = by.get(x.id); if (!e) { by.set(x.id, Object.assign({ lines: 0 }, x)); continue; }
        e.changes += x.changes; if (rank.indexOf(x.state) > rank.indexOf(e.state)) e.state = x.state;
      }
      for (const c of S.convs) for (const { t } of cutStarts(c)) for (const k of t.cutscenes || []) {
        if (!by.has(k)) by.set(k, { id: k, changes: 0, lines: 0 });
        by.get(k).lines++;
      }
      return [...by.values()];
    });
    watch(mine, v => needNames('cutscene', v.map(x => x.id)), { immediate: true });
    const stateOf = (x) => (x.state ? CUT_STATES[x.state] : null);

    // ---- the time line
    const changes = computed(() => d.value?.changes || []);
    const packed = computed(() => !!d.value && 'pack' in d.value);      // (a Studio from before that is still running does not know packs here)
    const packOn = computed(() => packById(pack.value)?.on !== false);
    // what counts: the changes shown here, and those of other packs that are on
    const active = computed(() => (d.value?.on === false || !packOn.value ? [] : changes.value).concat((d.value?.others || []).filter(x => x.on).flatMap(x => x.changes)));
    const cut = computed(() => d.value?.cutscene);
    const ps = computed(() => (cut.value ? CutTime.pieces(cut.value, active.value) : { list: [], D: 0, R: 0 }));
    const partOf = (n) => cut.value.parts.find(p => p.name === n);
    const at = (part, t, end = false) => CutTime.at(ps.value, part, t, end);
    const pc = (D) => (ps.value.D ? (100 * D / ps.value.D) : 0) + '%';
    const box = (part, t, len) => { const a = at(part, t).D, b = at(part, t + len, true).D; return { left: pc(a), width: pc(Math.max(0, b - a)) }; };
    const same = (r, q) => r && q && r.id === q.id && r.part === q.part;
    const lineChange = (l) => active.value.find(x => x.op === 'line' && (same(x.line, l.ref)));
    const shotChange = (s) => active.value.find(x => x.op === 'shot' && same(x.shot, s.ref));
    const lensName = (k) => (d.value?.lenses || []).find(x => x.key === k)?.label || (k || '').replace(/^Fov_(\d+)_?/, '').replace(/_/g, ' ');
    const emoName = (k) => (d.value?.emotions || []).find(x => x.key.toLowerCase() === String(k || '').replace(/_V\d+$/i, '').toLowerCase())?.label || String(k || '').replace(/_/g, ' ');
    // a note of the Studio names people as the scene's file does (“NHM_Unique_Andrew_647”): here by the name the page has for them
    const named = (n) => (cut.value?.parts || []).flatMap(p => p.people).reduce((t, w) => w.name && w.label ? t.split('“' + w.name + '”').join(w.label) : t, String(n || ''));
    const shots = computed(() => {
      const all = (cut.value?.parts || []).flatMap(p => p.shots.map(s => Object.assign({ part: p.name }, s))).map((s, i) => Object.assign(s, { n: i + 1, ch: shotChange(s) }));
      all.forEach((s, i) => {
        const nxt = all[i + 1], own = s.ch?.start ?? s.t;
        s.t0 = own; s.d0 = (nxt && nxt.part === s.part && nxt.ch?.start != null ? nxt.ch.start : s.t + s.d) - own;
        s.look = lensName(s.ch?.lens || s.lens);
      });
      return all;
    });
    const lines = computed(() => cutLines(d.value).map(l => {
      const ch = lineChange(l), t0 = l.t + (ch?.move || 0), w = at(l.part, t0);
      return Object.assign(l, { ch, t0, D: w.D, R: w.R, off: !!ch?.off, gone: w.cut, item: l.line ? { id: l.line, langs: l.langs || [] } : null });
    }));
    const people = computed(() => {
      const by = new Map();
      for (const p of cut.value?.parts || []) for (const w of p.people) {
        const e = by.get(w.id) || by.set(w.id, { id: w.id, ref: w.ref, label: w.label, person: w.person, character: w.character, faces: [], lines: [], moves: [], own: [] }).get(w.id);
        e.moves.push(...w.moves.map(f => Object.assign({ part: p.name }, f)));
        e.faces.push(...w.faces.map(f => Object.assign({ part: p.name }, f)));
      }
      for (const l of lines.value) { const e = by.get(l.who); if (e) e.lines.push(l); }
      for (const c of active.value) if (c.who) by.get(c.who.id)?.own.push({ part: c.part, t: c.from, d: c.to - c.from, c, i: changes.value.indexOf(c), text: short(c) });
      return [...by.values()].filter(e => e.person);
    });
    const shownPeople = computed(() => (everyone.value ? people.value : people.value.filter(w => w.lines.length || w.faces.length || w.own.length)));
    const short = (c) => (c.op === 'face' ? emoName(c.emotion) : c.op === 'move' ? motionName(c.file) : c.op === 'place' ? 'another place' : c.op === 'show' ? (c.opacity ? `${Math.round(c.opacity * 100)} % seen` : 'not there') : 'your camera');
    const views = computed(() => active.value.filter(c => c.op === 'camera').map(c => ({ part: c.part, t: c.from, d: c.to - c.from, c, i: changes.value.indexOf(c), text: short(c) })));
    // time that is cut out or added, as blocks of its own
    const times = computed(() => {
      const holds = ps.value.list.filter(x => x.kind === 'hold');
      return active.value.filter(c => c.op === 'cut' || c.op === 'hold').map(c => {
        const i = changes.value.indexOf(c); if (c.op === 'cut') return { c, i, text: '−' + cutSecs(c.to - c.from), style: box(c.part, c.from, c.to - c.from) };
        const n = holds.findIndex(x => x.part === c.part && Math.abs(x.a - c.at) < 1e-6 && x.n === c.seconds), h = n < 0 ? null : holds.splice(n, 1)[0];
        return { c, i, text: '+' + cutSecs(c.seconds), lost: !h, style: h ? { left: pc(h.D), width: pc(h.n) } : { left: pc(at(c.part, c.at).D), width: pc(0) } };
      });
    });
    const xAt = (s) => ({ left: `calc(${s.left} + max(${s.width}, 24px) - 18px)` });
    const narr = computed(() => lines.value.filter(l => !people.value.some(w => w.id === l.who)));
    watch(people, v => { if (!v.some(w => w.id === form.who)) form.who = (v.find(w => w.faces.length || w.lines.length) || v[0])?.id || ''; });

    // your dialogues in it: where each line of them is heard
    const recFor = (s) => S.recordings.find(r => r.lineKey === s.lineKey);
    const here = (t) => { const k = t.cutscenes || []; return !!d.value && (k.includes(d.value.id) || k.includes(d.value.scene)); };
    function placed(c, t, i) {
      const from = t.after ? lines.value.find(l => l.key.toLowerCase() === t.after) : null;
      const lost = !!t.after && (!from || from.off || from.gone);
      const R = (from ? from.R : 0) + (Number(t.seconds) || 0);
      let r = R; const said = [];
      for (const [k, s] of convLines(c).entries()) {
        const rec = s.soundFormat ? recFor(s) : null, len = (s.durationMs || rec?.durationMs || 1500) / 1000;
        r += (s.pauseBeforeMs || 0) / 1000;
        said.push({ key: k, R: r, D: CutTime.fromR(ps.value, r), len, late: r > ps.value.R, step: s, rec, thought: !!s.thought,
          text: s.soundFormat ? (recCaption(rec) || '(no caption written)') : (S.lineCache[stepKey(s)]?.text || s.lineKey), who: s.soundFormat ? whoName(whoKey(rec) || s.speaker) : BRIDGE_NAMES[s.speaker] || s.speaker });
        r += len;
      }
      return { c, t, i, R, D: CutTime.fromR(ps.value, R), said, lost, late: R > ps.value.R + .05, from };
    }
    const own = computed(() => (d.value ? S.convs.flatMap(c => cutStarts(c).filter(x => here(x.t)).map(x => placed(c, x.t, x.i))) : []).sort((a, b) => a.R - b.R));

    const mark = computed(() => at(pos.part, pos.t));
    const where = computed(() => {
      if (!cut.value) return '';
      const s = shots.value.find(x => x.part === pos.part && pos.t >= x.t0 - 1e-6 && pos.t < x.t0 + x.d0), l = [...lines.value].reverse().find(x => !x.off && !x.gone && x.R <= mark.value.R && !x.breath && x.text);
      return [s ? 'shot ' + s.n : '', l ? 'after “' + l.text + '” began' : 'before anyone speaks', mark.value.cut ? 'cut out' : ''].filter(Boolean).join(', ');
    });
    const ticks = computed(() => {
      const R = ps.value.R, step = [1, 2, 5, 10, 15, 30, 60, 120].find(x => R / x <= 14 * zoom.value) || 300, out = [];
      for (let r = 0; r <= R; r += step) out.push({ r, D: CutTime.fromR(ps.value, r) });
      return out;
    });
    const trackEl = ref(null);
    function goD(D) { const x = CutTime.fromD(ps.value, Math.max(0, Math.min(ps.value.D, D))); if (x) { pos.part = x.part; pos.t = Math.round(x.t * 1000) / 1000; } }
    function click(e) {
      const r = trackEl.value.getBoundingClientRect(); stop(); sel.value = null;
      goD((e.clientX - r.left) / r.width * ps.value.D);
    }
    function key(e) {
      const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!by) return;
      e.preventDefault(); stop(); goD(mark.value.D + by * (e.shiftKey ? 1 : .1) + 1e-9);
    }
    function pickShot(s) { stop(); sel.value = { kind: 'shot', n: s.n }; pos.part = s.part; pos.t = s.t0; }
    function pickLine(l) { stop(); sel.value = { kind: 'line', part: l.part, id: l.ref.id }; pos.part = l.part; pos.t = l.t0; }
    function pickOwn(o) { stop(); sel.value = { kind: 'own', id: o.c.id, i: o.i }; goD(o.D); }
    const selShot = computed(() => (sel.value?.kind === 'shot' ? shots.value.find(s => s.n === sel.value.n) : null));
    const selLine = computed(() => (sel.value?.kind === 'line' ? lines.value.find(l => l.part === sel.value.part && l.ref.id === sel.value.id) : null));
    const selOwn = computed(() => (sel.value?.kind === 'own' ? own.value.find(o => o.c.id === sel.value.id && o.i === sel.value.i) : null));

    // ---- changes to the cutscene
    // where your lines are in the picture, to tell which a change moves away from it
    const pictures = () => own.value.filter(o => !o.lost && !o.late).map(o => ({ id: o.c.id, i: o.i, name: o.c.name, at: CutTime.fromD(ps.value, o.D) }));
    const take = (r) => { for (const k of ['changes', 'check', 'on', 'others', 'saved']) if (k in r) d.value[k] = r[k]; };
    async function save(list, what) {
      if (busy.value || !d.value) return false;
      busy.value = true; msg.value = '';
      const before = cutCopy(changes.value), was = d.value.on !== false, kept = pictures(), k = d.value.id;
      try {
        const r = await api('PUT', '/api/cutscenes/scene?' + qs({ id: k }), { pack: pack.value, changes: list, on: list.length ? was || !before.length : true, strict: true });
        did(k, { what, kind: 'changes', pack: pack.value, a: { changes: before, on: was }, b: { changes: cutCopy(r.changes), on: r.on !== false } });
        if (d.value?.id !== k) return true;
        take(r); savedAt.value = clockNow();
        await nextTick();
        const now = kept.map(x => { const o = own.value.find(y => y.c.id === x.id && y.i === x.i), n = o && CutTime.fromD(ps.value, o.D); return Object.assign(x, { off: !o || x.at.kind === 'hold' || n.kind === 'hold' || (n.part === x.at.part && Math.abs(n.t - x.at.t) < .06) }); });
        drifted.value = now.filter(x => !x.off);
        status();
        return true;
      } catch (e) { msg.value = e.message; msgBad.value = true; return false; }
      finally { busy.value = false; }
    }
    // a new change, or the one that is being changed in its new form
    async function add(c) {
      const e = edit.value, i = e ? changes.value.indexOf(e.c) : -1;
      if (!await save(i < 0 ? changes.value.concat([c]) : changes.value.map((x, j) => (j === i ? c : x)), say(c))) return false;
      await shut(); return true;
    }
    async function remove(i) { const c = changes.value[i], what = say(c) + ', taken out'; if (edit.value?.c === c) await shut(); return save(changes.value.filter((_x, j) => j !== i), what); }

    // ---- one step back, or forward again
    const past = computed(() => (d.value && cutPast[d.value.id]) || { done: [], undone: [] });
    const did = (k, step) => { const h = cutPast[k]; h.done.push(step); if (h.done.length > 200) h.done.shift(); h.undone = []; };
    const ELSEWHERE = 'It was changed somewhere else since, so this step cannot be taken back or done again.';
    async function turnOne(e, back) {
      if (e.list) { for (const x of back ? [...e.list].reverse() : e.list) await turnOne(x, back); return; }
      const want = back ? e.a : e.b, was = back ? e.b : e.a, c = e.id && S.convs.find(x => x.id === e.id), k = d.value.id;
      if (e.kind === 'changes') {
        if (packed.value && e.pack !== pack.value) { if (!packById(e.pack)) throw new Error('The pack it was in is gone.'); await usePack(e.pack); }
        if (cutPlain(changes.value) !== cutPlain(was.changes)) throw new Error(ELSEWHERE);
        const r = await api('PUT', '/api/cutscenes/scene?' + qs({ id: k }), { pack: e.pack, changes: want.changes, on: want.on, strict: false });
        if (d.value?.id === k) take(r);
      } else if (e.kind === 'start') {
        if (!c) throw new Error(ELSEWHERE);
        const x = await api('PUT', `/api/conversations/${c.id}`, Object.assign({}, c, cutCopy(want))); Object.assign(c, fillConv(x.item)); S.lastPublish = x.publish;
      } else if (want) {
        if (c) throw new Error(ELSEWHERE);
        const x = await api('POST', '/api/conversations', want); S.convs.push(fillConv(x.item)); S.lastPublish = x.publish; resolveLines(convLines(x.item));
        if (x.item.id !== e.id) for (const h of past.value.done.concat(past.value.undone)) for (const y of h.list || [h]) if (y.id === e.id) y.id = x.item.id;
      } else if (c) {
        e[back ? 'b' : 'a'] = cutCopy(c);                    // as it is now, with what was changed in it since
        const x = await api('DELETE', `/api/conversations/${c.id}`); S.convs = S.convs.filter(y => y !== c && y.id !== e.id); if (x?.publish) S.lastPublish = x.publish;
      }
    }
    // pressed quickly several times: one after the other, none is lost
    let turns = Promise.resolve();
    const turn = (back) => (turns = turns.then(() => turnNow(back)));
    async function turnNow(back) {
      while (busy.value) await new Promise(r => setTimeout(r, 30));
      const h = past.value, from = back ? h.done : h.undone, e = from[from.length - 1];
      if (!e) return;
      await shut(); stop(); sel.value = null; busy.value = true; msg.value = '';
      try {
        await turnOne(e, back); from.pop(); (back ? h.undone : h.done).push(e);
        savedAt.value = clockNow(); drifted.value = []; toast(`${back ? 'Taken back' : 'Done again'}: ${e.what}.`); status();
      } catch (x) { from.length = 0; msg.value = x.message; msgBad.value = true; }
      finally { busy.value = false; }
    }
    const undo = () => turn(true), redo = () => turn(false);
    // what is picked on the time line and is yours: Delete takes it out
    const picked = computed(() => {
      const c = edit.value ? edit.value.c : selShot.value?.ch || selLine.value?.ch, i = c ? changes.value.indexOf(c) : -1;
      return i >= 0 ? () => remove(i) : selOwn.value && !selOwn.value.c.readOnly ? () => dropOwn(selOwn.value) : null;
    });
    function keys(e) {
      const el = e.target, k = e.key.toLowerCase(), cmd = e.ctrlKey || e.metaKey;
      if (!d.value || e.defaultPrevented || e.altKey || S.tour.on || S.help || S.picker || document.querySelector('.modal, .vdrawer') || el.closest?.('.drawer')) return;
      if (el.isContentEditable || el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !/^(checkbox|radio|range|button)$/.test(el.type))) return;     // (typing has its own)
      if (cmd && (k === 'z' || k === 'y')) { e.preventDefault(); if (!e.repeat) turn(k === 'z' && !e.shiftKey); }
      else if (!cmd && (k === 'delete' || k === 'backspace') && el.tagName !== 'SELECT' && picked.value && !busy.value) { e.preventDefault(); picked.value(); }
    }
    window.addEventListener('keydown', keys); onBeforeUnmount(() => window.removeEventListener('keydown', keys));
    async function setOn(v) {
      busy.value = true;
      const was = { changes: cutCopy(changes.value), on: d.value.on !== false };
      try { const r = await api('PUT', '/api/cutscenes/scene?' + qs({ id: d.value.id }), { pack: pack.value, on: v }); take(r); d.value.on = r.on; did(d.value.id, { what: `your changes switched ${v ? 'on' : 'off'}`, kind: 'changes', pack: pack.value, a: was, b: { changes: was.changes, on: v } }); status(); } catch (e) { msg.value = e.message; msgBad.value = true; }
      finally { busy.value = false; }
    }
    const r3 = (n) => Math.round(n * 1000) / 1000;
    const addHold = () => add({ op: 'hold', part: pos.part, at: r3(pos.t), seconds: Number(form.hold) || 0 });
    const cutFrom = (part, a, b) => add({ op: 'cut', part, from: r3(a), to: r3(Math.min(partOf(part).length, b)) });
    // one entry for each shot, line and part: changing it again changes that entry
    function put(find, entry) {
      const i = changes.value.findIndex(find), list = changes.value.slice();
      if (i < 0) { if (entry) list.push(entry); else return Promise.resolve(true); } else if (entry) list[i] = entry; else list.splice(i, 1);
      return save(list, entry ? say(entry) : say(changes.value[i]) + ', taken out');
    }
    function setShot(s, more) {
      const e = Object.assign({ op: 'shot', shot: s.ref }, s.ch, more);
      for (const k of ['start', 'lens', 'picture']) if (e[k] === null || e[k] === '' || e[k] === undefined) delete e[k];
      return put(x => x.op === 'shot' && same(x.shot, s.ref), e.start == null && !e.lens && !e.picture ? null : e);
    }
    const setLine = (l, more) => put(x => x.op === 'line' && same(x.line, l.ref), more ? Object.assign({ op: 'line', line: l.ref }, more) : null);
    const setNext = (p, to) => put(x => x.op === 'next' && x.part === p.name, to && to !== p.next.part ? { op: 'next', part: p.name, to } : null);
    const nextOf = (p) => changes.value.find(x => x.op === 'next' && x.part === p.name)?.to || p.next.part;
    const canNext = computed(() => (cut.value?.parts || []).filter(p => p.next.can));
    // the scene as a row of pieces (an older Studio that is still running only knows their names)
    const chain = computed(() => {
      const c = cut.value; if (!c) return [];
      const l = c.chain || (c.scene_parts || []).map(n => ({ name: n, cutscene: partOf(n) ? c.nth : /^PLAY/.test(n) ? 0 : -1, length: 0, until: '', first: '' }));
      return l.map((x, i) => {
        const mine = !!partOf(x.name), some = c.parts.length > 1 ? `, its ${cutNth(c.parts.findIndex(p => p.name === x.name) + 1)} piece` : '';
        const text = mine ? 'this cutscene' + some : x.cutscene > 0 ? `the ${cutNth(x.cutscene)} cutscene${x.first ? `, “${x.first.length > 44 ? x.first.slice(0, 42) + '…' : x.first}”` : x.length ? `, ${CutTime.words(x.length)}` : ''}`
          : x.cutscene < 0 ? 'another cutscene' : /^PLAY/.test(x.name) ? ['you play', CUT_UNTIL[x.until] || (x.until ? 'until the quest goes on' : '')].filter(Boolean).join(' ') : CUT_UNTIL[x.until] ? 'a moment ' + CUT_UNTIL[x.until] : 'a moment in between';
        return { name: x.name, n: i + 1, mine, text };
      });
    });
    const piece = (n) => chain.value.find(x => x.name === n), upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
    const pieceName = (n) => { const x = piece(n); return x ? `${x.n}. ${upper(x.text)}` : n === 'Terminate' ? 'The scene ends and the game goes on' : `The game goes on (“${n}”)`; };
    const backwards = (p, to) => { const a = piece(p), b = piece(to); return !!a && !!b && b.n < a.n; };
    const goesTo = (p, to) => { const x = piece(to); return x ? `${backwards(p, to) ? 'back' : 'on'} to piece ${x.n}, ${x.text}` : 'the scene ends'; };
    const overAt = (p) => (cut.value.parts.length > 1 ? `After the ${cutNth(cut.value.parts.findIndex(x => x.name === p) + 1)} piece of this cutscene` : 'When this cutscene is over');
    const shotRefOf = (r) => shots.value.find(s => same(s.ref, r));
    const heldAt = (c) => (ps.value.list.find(y => y.kind === 'hold' && y.part === c.part && y.a === c.at) || at(c.part, c.at)).R;    // where the added time begins
    function say(c) {
      const w = (part, t, end) => CutTime.words(at(part, t, end).R);
      if (c.op === 'cut') return `${cutSecs(c.to - c.from)} cut out at ${w(c.part, c.from)}`;
      if (c.op === 'hold') return `${cutSecs(c.seconds)} more at ${CutTime.words(heldAt(c))}`;
      if (c.op === 'shot') {
        const s = shotRefOf(c.shot), p = c.picture && shotRefOf(c.picture);
        return `Shot ${s ? s.n : '?'}: ` + andList([c.start != null ? `begins at ${w(c.shot.part, c.start)}` : '', c.lens ? lensName(c.lens).toLowerCase() : '', c.picture ? `shows the picture of shot ${p ? p.n : '?'}` : ''].filter(Boolean));
      }
      if (c.op === 'face') return `${people.value.find(x => x.id === c.who.id)?.label || c.who.name} looks ${emoName(c.emotion).toLowerCase()} from ${w(c.part, c.from)} to ${w(c.part, c.to, true)}`;
      if (c.op === 'camera') return `A camera of your own from ${w(c.part, c.from)} to ${w(c.part, c.to, true)}${c.end ? ', gliding' : ''}`;
      if (c.op === 'show') return `${people.value.find(x => x.id === c.who.id)?.label || c.who.name} is ${c.opacity ? (c.opacity < 1 ? Math.round(c.opacity * 100) + ' % seen' : 'fully seen') : 'not there'} from ${w(c.part, c.from)} to ${w(c.part, c.to, true)}`;
      if (c.op === 'place') {
        const m = (n, a, b) => (n ? `${Math.abs(Math.round(n * 100) / 100)} m ${n > 0 ? a : b}` : ''), l = [m(c.ahead, 'ahead', 'back'), m(c.side, 'to the left', 'to the right'), m(c.up, 'up', 'down'), c.turn ? `turned ${Math.abs(Math.round(c.turn))}° to the ${c.turn > 0 ? 'left' : 'right'}` : ''].filter(Boolean);
        return `${people.value.find(x => x.id === c.who.id)?.label || c.who.name} stands ${andList(l)} from ${w(c.part, c.from)} to ${w(c.part, c.to, true)}`;
      }
      if (c.op === 'move') return `${people.value.find(x => x.id === c.who.id)?.label || c.who.name} moves as in “${motionName(c.file)}” from ${w(c.part, c.from)} to ${w(c.part, c.to, true)}`;
      if (c.op === 'line') { const l = lines.value.find(x => same(x.ref, c.line)), q = l ? cutLineText(l) : c.line.key; return c.off ? `“${q}” is left out` : `“${q}” comes ${cutSecs(Math.abs(c.move))} ${c.move < 0 ? 'earlier' : 'later'}`; }
      if (c.op === 'next') return `${overAt(c.part)}: ${goesTo(c.part, c.to)}`;
      return c.op;
    }

    // ---- your own lines
    // counted from the last line that begins before that moment (of this voice, for a line someone in the game says)
    function anchor(R, voice) {
      const once = lines.value.filter(l => !l.off && !l.gone && lines.value.filter(x => x.key === l.key).length === 1 && (!voice || l.voice === voice || l.speaker === voice));
      const l = once.filter(x => x.R <= R + .001).sort((a, b) => b.R - a.R)[0];
      return { after: l ? l.key.toLowerCase() : '', seconds: Math.round((R - (l ? l.R : 0)) * 100) / 100 };
    }
    async function make(step, thought, voice, R) {
      const a = anchor(R, step.speaker === 'heard' ? voice : '');
      const body = { name: `${catLabel('cutscene', d.value.id)} · ${CutTime.words(R)}`.slice(-120), pack: pack.value, steps: [Object.assign(step, { pauseBeforeMs: 0 }, thought ? { thought: true } : {})],
        trigger: Object.assign({ kind: 'in_cutscene', cutscenes: [d.value.id] }, a) };
      try {
        const x = await api('POST', '/api/conversations', body);
        S.convs.push(fillConv(x.item)); S.lastPublish = x.publish; savedAt.value = clockNow(); loadRecordings();
        did(d.value.id, { what: `“${step.text || x.item.name}” added`, kind: 'have', id: x.item.id, a: null, b: cutCopy(x.item) });
        await nextTick();
        sel.value = { kind: 'own', id: x.item.id, i: 0 };
        if (step.speaker === 'heard' && !a.after) toast(`Nobody with that voice has spoken before ${CutTime.words(R)}, so the game would not know who says it. Move it after one of their lines.`, 'warn', 9000);
        else toast(`Added in “${packName(x.item.pack)}”. It is an ordinary dialogue: open it for conditions, chance and more lines.`);
      } catch (e) { toast(e.message, true); }
    }
    function addLine(thought, R = mark.value.R) {
      stop();
      const speaker = MAIN.find(n => lines.value.some(l => l.speaker === BRIDGE_NAMES[n])) || 'Kliff';
      const custom = async (rec) => { const s = await api('GET', `/api/recordings/${rec.id}/step?lang=${encodeURIComponent(S.info?.settings?.textLang || 'eng')}`); await make(newStepFromLine({ custom: true, step: s }), thought, rec.person || rec.speaker, R); };
      S.picker = { title: `${thought ? 'A thought' : 'A line'} at ${CutTime.words(R)}`,
        onPick: (l) => { S.picker = null; if (!l.custom) S.lineCache[l.voice + '|' + l.key] = l; make(l.custom ? newStepFromLine(l) : newStepFromLine(l, { trigger: { kind: 'in_cutscene', after: 'x' } }), thought, l.voice, R); },
        onWrite: (w) => { S.picker = null; S.writeLine = { pack: pack.value, conversation: '', caption: w.text, speaker: w.speaker || speaker, onDone: custom }; } };
    }
    async function setStart(o, R, steps) {
      const voice = convLines(o.c).some(s => s.speaker === 'heard') ? (o.from?.voice || '') : '';
      const t = Object.assign({}, o.t, anchor(Math.max(0, R), voice)), c = o.c;
      await putStarts(c, o.i ? { extraTriggers: c.extraTriggers.map((x, k) => (k === o.i - 1 ? t : x)) } : { trigger: t }, `“${o.said[0]?.text || c.name}” moved`, steps);
    }
    async function putStarts(c, starts, what, steps) {
      const now = () => cutCopy({ trigger: c.trigger, extraTriggers: c.extraTriggers || [] }), a = now();
      try {
        const x = await api('PUT', `/api/conversations/${c.id}`, Object.assign({}, c, starts)); Object.assign(c, fillConv(x.item)); S.lastPublish = x.publish; savedAt.value = clockNow();
        const e = { what, kind: 'start', id: c.id, a, b: now() }; if (steps) steps.push(e); else did(d.value.id, e);
      } catch (e) { toast(e.message, true); }
    }
    async function keepPictures() {
      const steps = [];
      for (const x of drifted.value) { const o = own.value.find(y => y.c.id === x.id && y.i === x.i); if (o) await setStart(o, at(x.at.part, x.at.t).R, steps); }
      if (steps.length) did(d.value.id, { what: plural(steps.length, 'line', 'lines') + ' kept at the same picture', list: steps });
      drifted.value = [];
    }
    const editOwn = (o) => { shut(); pickOwn(o); into(detailEl); }, savedNow = () => { savedAt.value = clockNow(); status(); };
    async function dropOwn(o) {
      const all = CDBLogic.convTriggers(o.c), text = o.said[0]?.text || o.c.name;
      if (sel.value?.kind === 'own' && sel.value.id === o.c.id) sel.value = null;
      if (all.length > 1) {                                  // it plays elsewhere too: only this start of it goes
        const keep = cutCopy(all.filter((_t, i) => i !== o.i));
        await putStarts(o.c, { trigger: keep[0], extraTriggers: keep.slice(1) }, `“${text}” taken out`); toast(`“${o.c.name}” no longer plays here. Its other starts stay. Ctrl+Z brings it back.`); return;
      }
      const rots = rotationsOf(o.c).filter(r => r.direct);
      if (rots.length && !confirm(`“${o.c.name}” is also in the rotation “${rots[0].name}”. Delete it there too?`)) return;
      const b = cutCopy(o.c);
      try {
        const x = await api('DELETE', `/api/conversations/${o.c.id}`); S.convs = S.convs.filter(c => c.id !== o.c.id); if (x?.publish) S.lastPublish = x.publish;
        did(d.value.id, { what: `“${text}” deleted`, kind: 'have', id: b.id, a: b, b: null }); toast(`“${text}” deleted. Ctrl+Z brings it back.`); savedAt.value = clockNow(); status();
      } catch (e) { toast(e.message, true); }
    }
    async function instead(l) { const R = l.R; if (await setLine(l, { off: true })) addLine(false, R); }

    // ---- listening to it: the lines at their moments, yours too
    function stop() { runNo++; run.on = false; for (const a of sounds) { a.pause(); a.removeAttribute('src'); } sounds = []; }
    function play() {
      if (run.on) { stop(); return; }
      stopAll();
      const my = ++runNo, lang = (x) => (x.langs.includes(voiceLang()) ? voiceLang() : x.langs[0]);
      const todo = lines.value.filter(l => !l.off && !l.gone && l.item?.langs.length).map(l => ({ R: l.R, url: S.info.audio.ok && `/api/audio/${l.item.id}?lang=${encodeURIComponent(lang(l.item))}` }));
      for (const o of own.value) if (!o.lost && o.c.enabled !== false) for (const s of o.said) {
        const g = s.step.soundFormat ? null : S.lineCache[stepKey(s.step)];
        todo.push({ R: s.R, url: s.rec ? !s.rec.noSound && `/api/recordings/${s.rec.id}/sound` : g?.langs?.length && S.info.audio.ok && `/api/audio/${g.id}?lang=${encodeURIComponent(lang(g))}` });
      }
      if (!S.info.audio.ok) toast('The game’s own lines cannot be heard here until the sound program is added (Settings, Listening).', 'warn');
      let R0 = mark.value.R; if (R0 > ps.value.R - .2) R0 = 0;
      const t0 = performance.now(), queue = todo.filter(x => x.url && x.R >= R0 - .05).sort((a, b) => a.R - b.R);
      run.on = true;
      const step = () => {
        if (my !== runNo) return;
        const r = R0 + (performance.now() - t0) / 1000;
        for (const x of queue) if (!x.a && x.R < r + 8) { x.a = new Audio(x.url); x.a.preload = 'auto'; sounds.push(x.a); }
        while (queue.length && queue[0].R <= r) queue.shift().a.play().catch(() => { /* no sound for it */ });
        goD(CutTime.fromR(ps.value, r)); run.D = CutTime.fromR(ps.value, r);
        if (r >= ps.value.R) { run.on = false; return; }      // what is being said ends by itself, as in the game
        requestAnimationFrame(step);
      };
      step();
    }
    const markD = computed(() => (run.on ? run.D : mark.value.D));

    // ---- the tools at the marker. What is tried out is shown on the stage from just before it to just after it, over and over
    // (ends: of a long stretch only its beginning and its end), or stands still at one moment (still)
    const tried = shallowRef(null), tryT = ref(0); let tryNo = 0;
    function tryOut(x) {
      const my = ++tryNo, first = !tried.value; tried.value = x; if (!x) return;
      if (first) stop();
      if (x.still != null) { tryT.value = x.still; return; }
      const n = partOf(x.part).length, a = Math.max(0, x.from - .4), b = x.to + .4, legs = x.ends && b - a > 7 ? [[Math.max(0, x.from - 1), x.from + 2], [x.to - 2, Math.min(n, x.to + 1)]] : [[a, b]], all = legs.reduce((k, l) => k + l[1] - l[0], 0), t0 = performance.now();
      const step = () => {
        if (my !== tryNo) return;
        if (!run.on) { let r = ((performance.now() - t0) / 1000) % all; for (const l of legs) { if (r <= l[1] - l[0]) { tryT.value = l[0] + r; break; } r -= l[1] - l[0]; } }
        requestAnimationFrame(step);
      };
      step();
    }
    // while a tool is open the picture stands beside it; its own place stays as high as it was
    const stageSlot = shallowRef(null), stageHigh = ref(''), grabbing = ref(false);
    const lookAt = () => { if (tool.value !== 'camera' && form.who) stageEl.value?.look(form.who, tool.value === 'place'); };
    function toSlot(e) {
      const v = stageEl.value?.view(), home = document.querySelector('.stage-home');
      if (e && home) stageHigh.value = home.offsetHeight + 'px';
      stageSlot.value = e; if (!e) { stageHigh.value = ''; if (v?.mode === 'free') stageEl.value.setMode('game'); } else nextTick(lookAt);
    }
    watch(() => form.who, w => { if (stageSlot.value && w) lookAt(); });
    async function shut() { if (stageSlot.value) { toSlot(null); await nextTick(); } edit.value = null; tool.value = ''; await nextTick(); }   // (the picture goes back to its place first)
    function shutNow() { if (tool.value || edit.value) { toSlot(null); edit.value = null; tool.value = ''; } }
    async function useTool(k) { const was = tool.value; await shut(); if (was !== k) { stop(); tool.value = k; } }
    // a kept change again: the marker goes to where it begins, its settings into the tool it was made with
    const markerEl = ref(null), nextEl = ref(null), into = (el) => nextTick(() => el.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })), detailEl = ref(null);
    async function change(i) {
      const c = changes.value[i]; if (!c) return;
      await shut(); stop(); sel.value = null;
      if (c.op === 'shot') { const x = shotRefOf(c.shot); if (x) pickShot(x); into(detailEl); return; }
      if (c.op === 'line') { const l = lines.value.find(x => same(x.ref, c.line)); if (l) pickLine(l); into(detailEl); return; }
      if (c.op === 'next') { into(nextEl); return; }
      pos.part = c.part; pos.t = c.op === 'hold' ? c.at : c.from; edit.value = { i, c };
      if (c.op === 'hold') form.hold = c.seconds; else if (c.op === 'cut') form.cut = r3(c.to - c.from);
      else { if (c.who) form.who = c.who.id; await nextTick(); tool.value = c.op; }
      into(markerEl);
    }
    const person = computed(() => people.value.find(w => w.id === form.who));
    const spans = computed(() => {
      const p = cut.value && partOf(pos.part); if (!p) return [];
      const x = shots.value.find(y => y.part === pos.part && pos.t >= y.t0 - 1e-6 && pos.t < y.t0 + y.d0) || { t0: pos.t, d0: p.length - pos.t };
      return [{ label: 'This shot', t: r3(x.t0), secs: r3(x.d0), title: 'From the beginning to the end of this shot' }, { label: 'From here on', t: pos.t, secs: r3(p.length - pos.t), title: 'From the marker to the end of this part of the cutscene' }, { label: 'All of it', t: 0, secs: r3(p.length), title: 'This whole part of the cutscene' }];
    });
    const triedList = computed(() => {
      const x = tried.value; if (!x) return null;
      const l = active.value.filter(c => c !== edit.value?.c); return x.c ? l.concat([x.c]) : edit.value ? l : null;
    });
    onBeforeUnmount(() => { tryNo++; });

    // ---- the packs: which one all this goes into, and what other packs do here
    async function usePack(pid) {
      await shut(); pack.value = pid; lsSet('cdb.cutPack', pid); msg.value = '';
      if (!packed.value) return;
      const k = d.value.id;
      try { const r = await get('/api/cutscenes/scene?' + qs({ id: k, pack: pid })); if (d.value?.id === k && pack.value === pid) take(r); } catch (e) { msg.value = e.message; msgBad.value = true; }
    }
    async function choosePack(e) { const x = { pack: pack.value }; await choosePackFor(x, e); if (x.pack !== pack.value) usePack(x.pack); }
    const packChoices = computed(() => S.packs.filter(p => !p.readOnly));
    const elsewhere = computed(() => {
      const by = new Map(), of = (x) => by.get(x) || by.set(x, { id: x, name: packName(x), readOnly: !!packById(x)?.readOnly, on: packById(x)?.on !== false, changes: 0, own: [] }).get(x);
      for (const x of d.value?.others || []) of(x.pack).changes = x.changes.length;
      for (const o of own.value) if (o.c.pack !== pack.value && !of(o.c.pack).own.includes(o.c)) of(o.c.pack).own.push(o.c);
      return [...by.values()].filter(x => x.changes || x.own.length);
    });
    const count = (x) => andList([x.changes ? plural(x.changes, 'change', 'changes') : '', x.own.length ? plural(x.own.length, 'dialogue', 'dialogues') : ''].filter(Boolean));
    async function moveIn(x) {
      busy.value = true; await shut();
      try {
        if (x.own.length) {
          const recs = [...new Set(x.own.flatMap(c => convLines(c)).map(recFor).filter(r => r && r.pack === x.id))];
          applyAll(await api('POST', '/api/conversations/bulk', { ids: x.own.map(c => c.id), action: 'pack', value: pack.value }));
          for (const r of recs) await api('POST', `/api/recordings/${r.id}/move`, { pack: pack.value });
          await loadRecordings();
        }
        if (x.changes) take(await api('POST', '/api/cutscenes/move', { id: d.value.id, from: x.id, to: pack.value }));
        cutPast[d.value.id] = { done: [], undone: [] };
        savedAt.value = clockNow(); status();
      } catch (e) { msg.value = e.message; msgBad.value = true; }
      finally { busy.value = false; }
    }
    // everything made here, in the order it happens: your lines and the changes
    const made = computed(() => (d.value ? own.value.map(o => ({ key: o.c.id + o.i, R: o.R, icon: o.said[0]?.thought ? 'thought' : 'chat', o, text: o.said.length ? o.said.map(x => `${x.who} ${x.thought ? 'thinks' : 'says'}: “${x.text}”`).join(' ') : `“${o.c.name}” has no lines yet`,
      bad: o.lost || o.late, off: !o.c.enabled, pack: o.c.pack !== pack.value ? packName(o.c.pack) : '', silent: o.said.some(x => x.rec?.noSound) })) : [])
      .concat(changes.value.map((c, i) => { const p = c.part || (c.shot || c.line).part, t = c.op === 'next' ? partOf(p)?.length || 0 : c.op === 'shot' ? shotRefOf(c.shot)?.t0 ?? c.shot.t ?? 0 : c.op === 'line' ? lines.value.find(x => same(x.ref, c.line))?.t0 ?? 0 : c.op === 'hold' ? c.at : c.from;
        return { key: 'c' + i, R: c.op === 'hold' ? heldAt(c) : at(p, t).R, icon: CUT_ICONS[c.op], c, i, text: say(c), bad: d.value.check.bad?.includes(i), off: d.value.on === false }; }))
      .sort((a, b) => a.R - b.R));

    // ---- the stage (stage.js): the marker's moment in the changed cutscene (time that is added stays in a part, what is cut
    // out keeps its place there), and in the game's own (t0)
    const showStage = ref(lsGet('cdb.stage', true)), stageEl = ref(null);
    const setStage = (x) => { showStage.value = x; lsSet('cdb.stage', x); };
    const stageAt = computed(() => {
      if (tried.value && !run.on) {                          // (time added before it in its part comes on top)
        const x = tried.value, t = tryT.value, more = active.value.filter(c => c.op === 'hold' && c.part === x.part && c.at < t).reduce((n, c) => n + c.seconds, 0);
        return { part: x.part, t: t + more, t0: t };
      }
      const l = ps.value.list, D = markD.value, x = l.find(y => D < y.D + y.n) || l[l.length - 1]; if (!x) return null;
      const by = Math.max(0, Math.min(x.n, D - x.D)); let more = 0;
      for (const y of l) { if (y === x) break; if (y.kind === 'hold' && y.part === x.part) more += y.n; }
      return { part: x.part, t: x.a + by + more, t0: x.kind === 'hold' ? x.a : x.a + by };
    });
    const stageVersion = computed(() => JSON.stringify([active.value, d.value?.basis]));
    const stageNames = computed(() => Object.fromEntries((cut.value?.parts || []).flatMap(p => p.people.map(w => [w.id, w.label]))));

    // ---- into the game
    // what is not in the mod manager's folder yet: cutscenes that were changed, custom lines (of the whole Studio: they go together)
    const inst = computed(() => st.value?.install);
    const needs = computed(() => ({ cuts: (st.value?.cutscenes || []).filter(x => x.state === 'waiting' || x.state === 'changed').length, voices: Object.values(S.recInstall).filter(v => v === 'missing' || v === 'changed').length }));
    const canInstall = computed(() => !!inst.value && (!inst.value.nothingToDo || needs.value.voices > 0));
    const toInstall = computed(() => andList([needs.value.cuts ? plural(needs.value.cuts, 'changed cutscene', 'changed cutscenes') : !inst.value?.nothingToDo ? 'the changed cutscenes' : '', needs.value.voices ? plural(needs.value.voices, 'custom line', 'custom lines') : ''].filter(Boolean)));
    // of this cutscene alone
    const hereNot = computed(() => {
      const c = (st.value?.cutscenes || []).filter(x => x.id === d.value?.id && (x.state === 'waiting' || x.state === 'changed')).reduce((n, x) => n + x.changes, 0);
      const v = new Set(own.value.flatMap(o => o.said).filter(x => x.rec && ['missing', 'changed'].includes(S.recInstall[x.rec.id])).map(x => x.rec.id)).size;
      return andList([c ? plural(c, 'change', 'changes') : '', v ? plural(v, 'custom line', 'custom lines') : ''].filter(Boolean));
    });
    async function install() {
      installing.value = true; msg.value = ''; const said = [];
      try {
        if (!inst.value.nothingToDo) { const r = await api('POST', '/api/cutscenes/install'); st.value = r; said.push(r.message); }
        if (needs.value.voices) said.push((await api('POST', '/api/recordings/install')).message);
        msg.value = said.join(' '); msgBad.value = false; if (d.value) d.value.gameChanged = false; await status();
      } catch (e) { msg.value = e.message; msgBad.value = true; status(); }
      finally { installing.value = false; }
    }
    const playOpen = ref(false), gameEl = ref(null);         // "Play it in the game" (cutgame.js)
    const showPlay = () => { playOpen.value = !playOpen.value || cutTestOn(); if (playOpen.value) into(gameEl); };
    const oldPlugin = computed(() => { const k = gameKnown(); return !!k && !k.includes('trigger:in_cutscene'); });
    return { S, id, d, err, busy, loading, st, stErr, msg, msgBad, installing, pos, sel, zoom, everyone, past, drifted, open, mine, stateOf, changes, cut, ps, at, pc, box, shots, lines, people, shownPeople, narr,
      own, mark, markD, where, tool, edit, toolEl, useTool, shut, change, person, spans, markerEl, nextEl, detailEl, grabbing, views, short, CUT_TOOLS, pack, packed, packOn, choosePack, usePack, packChoices, elsewhere, count, moveIn, made, savedAt, dropOwn, editOwn, savedNow, needs, canInstall, toInstall, hereNot, packName, openPack, form, ticks, trackEl, click, key, pickShot, pickLine, pickOwn, selShot, selLine, selOwn, remove, undo, setOn, addHold, cutFrom, add, setShot, setLine, setNext, nextOf, canNext, chain, pieceName, backwards, overAt, redo, picked, times, xAt, say, addLine, setStart,
      keepPictures, instead, named, partOf, stageSlot, stageHigh, toSlot, tryOut, triedList, motionName, active, showStage, setStage, stageEl, stageAt, stageVersion, stageNames, run, play, install, inst, oldPlugin, catLabel, lensName, emoName, cutLineText, cutSecs, words: CutTime.words, openConversation, plural, playOpen, showPlay, gameEl, cutTestOn };
  },
  template: `<div class="cutpage">
    <header class="page-head"><h1>Cutscenes <span class="chip exp">Experimental</span></h1>
      <p>Add spoken lines and thoughts to a cutscene of the game, or change the cutscene itself: its length, its cameras, who stands where and moves how, and what comes next. <GuideLink g="during" /></p></header>
    <div class="note info">This is an experiment and not guaranteed to work: the game was never made for it. Save before a scene you changed. The changes are a small mod of their own, “Crimson Dialogue Cutscenes”; untick it in the mod manager and every cutscene is the game’s again. The Settings can switch all of this off.</div>
    <div class="note" v-if="oldPlugin">The Crimson Dialogue plugin last seen in your game does not know lines during a cutscene yet. Update it and press Mount.</div>
    <div class="field cut-find" data-tour="cut-find"><span>Find a cutscene</span><KeyPicker type="cutscene" :model-value="[]" @update:model-value="v => v.length && open(v[v.length - 1], true)" placeholder="A quest, a name, or words that are said in it…" /></div>
    <div class="cut-mine" v-if="mine.length"><h4 class="eyebrow">Yours</h4>
      <button v-for="x in mine" :key="x.id" class="cut-one" :class="{on: d && d.id === x.id}" @click="open(x.id, true)"><b>{{ catLabel('cutscene', x.id) }}</b>
        <small>{{ [x.changes ? plural(x.changes, 'change', 'changes') : '', x.lines ? plural(x.lines, 'dialogue', 'dialogues') : ''].filter(Boolean).join(', ') }}<template v-if="stateOf(x)"> · <span :class="stateOf(x)[1]">{{ stateOf(x)[0] }}</span></template></small></button></div>
    <div class="note bad" v-if="stErr">{{ stErr }}</div>
    <div class="note bad" v-if="err">{{ err }}</div>
    <div class="loading" v-if="loading && !d">Reading the cutscene…</div>
    <CutGame v-if="!d && cutTestOn()" id="" :able="!!st && st.canPlay === true" />
    <div class="empty" v-if="!d && !loading && !err"><Icon name="film" /><p>Find a cutscene above. It opens here on a time line.</p></div>

    <template v-if="d && cut">
    <section class="card cut-open">
      <h3>{{ catLabel('cutscene', d.id) }} <span class="small">{{ words(cut.length) }}<template v-if="Math.abs(ps.R - cut.length) > .05">, now {{ words(ps.R) }}</template></span></h3>
      <div class="cut-keep" data-tour="cut-pack"><span class="pack"><Icon name="layers" /><label for="cut-pack">What you make here goes into the pack</label>
          <select id="cut-pack" :value="pack" @change="choosePack" :disabled="busy"><option v-for="p in packChoices" :key="p.id" :value="p.id">{{ p.name }}{{ p.on ? '' : ' (off)' }}</option><option value="__new">New pack…</option></select><Help k="cutsave" /></span>
        <span class="saved" role="status" :class="{pending: busy}">{{ busy ? 'Saving…' : savedAt ? 'Saved at ' + savedAt : d.changes.length || own.length ? 'Saved' + (d.saved ? ' ' + d.saved : '') : '' }}</span></div>
      <div class="note" v-if="!packOn">The pack “{{ packName(pack) }}” is switched off, so nothing in it reaches the game. Switch it on on the <a href="#" @click.prevent="openPack(pack, '')">Packs tab</a>.</div>
      <div class="note" v-if="!packed">The Studio that is running is older than this page. Close its window and start it again: then changes are kept in the pack you choose, and you can move people, hide them and place cameras.</div>
      <div class="note info" v-for="x in elsewhere" :key="x.id">“{{ x.name }}”{{ x.on ? '' : ' (switched off)' }} has {{ count(x) }} for this cutscene too.
        <span class="row-actions" v-if="!x.readOnly"><button class="btn sm" :disabled="busy" @click="moveIn(x)">Move {{ x.changes + x.own.length === 1 ? 'it' : 'them' }} into “{{ packName(pack) }}”</button><button class="btn sm ghost" @click="usePack(x.id)">Work in “{{ x.name }}”</button></span></div>
      <details class="memsaid"><summary><Icon name="chevron-right" />What happens in it</summary><div class="memsaid-body"><CatInfo type="cutscene" :k="d.id" :head="false" during /></div></details>
      <div class="note" v-if="d.gameChanged">The game was updated since you installed this. Your changes were made again on the new files; look them over, then install them again.</div>
      <div class="note bad" v-if="d.check.problem">{{ named(d.check.problem) }} Until the marked change is gone, the game’s own cutscene stays as it is.</div>
      <div class="stage-home" v-if="showStage || stageSlot" :style="{minHeight: stageHigh}"><Teleport :to="stageSlot || 'body'" :disabled="!stageSlot"><CutStage ref="stageEl" :id="d.id" :version="stageVersion" :at="stageAt" :names="stageNames" :changed="active.length > 0" :tried="triedList" :who="form.who || 0" :grab="grabbing ? form.who : 0" @person="w => form.who = w" @looked="toolEl?.looked?.()" @dragged="x => toolEl?.dragged?.(x)" /></Teleport><p class="small muted" v-if="stageSlot">The picture is beside the tool below.</p></div>
      <div class="cut-bar row-actions">
        <button class="btn" :class="{on: run.on}" @click="play" :title="showStage ? 'The lines at their moments, yours too, and the picture above' : 'The lines at their moments, yours too'"><Icon :name="run.on ? 'stop' : 'play'" />{{ run.on ? 'Stop' : 'Listen from the marker' }}</button>
        <button class="btn" data-tour="cut-play" :class="{on: playOpen || cutTestOn()}" :aria-expanded="playOpen || cutTestOn()" @click="showPlay" title="A test in the running game; nothing of it is saved"><Icon name="film" />Play it in the game…</button>
        <span class="cut-clock">{{ words(mark.R) }}</span><span class="small muted cut-where">{{ where }}</span><span class="spacer"></span>
        <button class="btn ghost icon sm" :disabled="!past.done.length || busy" @click="undo" :title="past.done.length ? 'Take back: ' + past.done[past.done.length - 1].what + ' (Ctrl+Z)' : 'Nothing to take back'" aria-label="Undo"><Icon name="undo" /></button>
        <button class="btn ghost icon sm" :disabled="!past.undone.length || busy" @click="redo" :title="past.undone.length ? 'Do again: ' + past.undone[past.undone.length - 1].what + ' (Ctrl+Shift+Z)' : 'Nothing to do again'" aria-label="Redo"><Icon name="redo" /></button>
        <button class="btn ghost sm" @click="setStage(!showStage)" :aria-pressed="showStage" title="A simple 3D picture of the cutscene, made from your game’s own files">{{ showStage ? 'Hide the picture' : 'Show the picture' }}</button>
        <button class="btn ghost icon sm" @click="zoom = Math.max(1, zoom / 1.6)" :disabled="zoom <= 1" title="Smaller" aria-label="Show more of the time line"><Icon name="minus" /></button>
        <button class="btn ghost icon sm" @click="zoom = Math.min(24, zoom * 1.6)" title="Larger" aria-label="Show the time line larger"><Icon name="plus" /></button>
      </div>
      <div class="cut-scroll"><div class="cut-track" ref="trackEl" :style="{width: 100 * zoom + '%'}">
        <div class="cut-ruler" @click="click" @keydown="key" tabindex="0" role="slider" aria-label="The marker on the time line" :aria-valuemin="0" :aria-valuemax="Math.round(ps.R * 10) / 10" :aria-valuenow="Math.round(mark.R * 10) / 10" :aria-valuetext="words(mark.R)">
          <span v-for="x in ticks" :key="x.r" :style="{left: pc(x.D)}">{{ words(x.r).replace(/\\.0$/, '') }}</span></div>
        <div class="cut-row c-times" v-if="times.length"><span class="cut-lab">Time you changed</span><div class="cut-lane c-faces" @click.self="click"><template v-for="(f, i) in times" :key="i"><button class="ctb c-face c-mine" :class="{on: edit && edit.c === f.c, 'c-lost': f.lost}" :style="f.style" :title="say(f.c)" @click="f.i < 0 ? click($event) : change(f.i)">{{ f.text }}</button><button v-if="f.i >= 0" class="cut-x" tabindex="-1" :style="xAt(f.style)" :disabled="busy" @click="remove(f.i)" title="Take it out (Delete)" :aria-label="'Take out: ' + say(f.c)"><Icon name="x" /></button></template></div></div>
        <div class="cut-row"><span class="cut-lab">Shots</span><div class="cut-lane" @click.self="click">
          <template v-for="s in shots" :key="s.n"><button class="ctb c-shot" :class="{on: selShot === s, 'c-mine': s.ch}" :style="box(s.part, s.t0, s.d0)" @click="pickShot(s)" :title="'Shot ' + s.n + (s.look ? ': ' + s.look : '')"><b>{{ s.n }}</b> {{ s.look }}</button><button v-if="s.ch && changes.includes(s.ch)" class="cut-x" tabindex="-1" :style="xAt(box(s.part, s.t0, s.d0))" :disabled="busy" @click="remove(changes.indexOf(s.ch))" title="Take your change out (Delete)" :aria-label="'Take out: ' + say(s.ch)"><Icon name="x" /></button></template></div></div>
        <div class="cut-row" v-if="views.length"><span class="cut-lab">Your cameras</span><div class="cut-lane c-faces" @click.self="click"><template v-for="(f, i) in views" :key="i"><button class="ctb c-face c-mine" :class="{on: edit && edit.c === f.c}" :style="box(f.part, f.t, f.d)" :title="say(f.c)" @click="f.i < 0 ? click($event) : change(f.i)">{{ f.text }}</button><button v-if="f.i >= 0" class="cut-x" tabindex="-1" :style="xAt(box(f.part, f.t, f.d))" :disabled="busy" @click="remove(f.i)" title="Take it out (Delete)" :aria-label="'Take out: ' + say(f.c)"><Icon name="x" /></button></template></div></div>
        <div class="cut-row"><span class="cut-lab">Your lines</span><div class="cut-lane" @click.self="click">
          <template v-for="o in own" :key="o.c.id + o.i"><button v-for="x in o.said" :key="x.key" class="ctb c-own" :class="{on: selOwn === o, 'c-lost': o.lost || o.late, 'c-thought': x.thought, 'c-off': !o.c.enabled}" :style="{left: pc(x.D), width: pc(x.len)}" @click="pickOwn(o)" :title="x.who + ': ' + x.text"><Icon :name="x.thought ? 'thought' : 'chat'" />{{ x.text }}</button>
            <button v-if="!o.said.length" class="ctb c-own" :class="{on: selOwn === o}" :style="{left: pc(o.D), width: pc(1.5)}" @click="pickOwn(o)">(no lines yet)</button><button v-if="!o.c.readOnly" class="cut-x c-onown" tabindex="-1" :style="xAt(o.said.length ? {left: pc(o.said[o.said.length - 1].D), width: pc(o.said[o.said.length - 1].len)} : {left: pc(o.D), width: pc(1.5)})" @click="dropOwn(o)" title="Take it out (Delete)" :aria-label="'Take out: ' + o.c.name"><Icon name="x" /></button></template>
          <span class="cut-none" v-if="!own.length">None yet. Click the time line to set the marker, then add one below.</span></div></div>
        <div class="cut-row" v-for="w in shownPeople" :key="w.id"><span class="cut-lab">{{ w.label }}</span>
          <div class="cut-lane" @click.self="click"><template v-for="l in w.lines" :key="l.part + l.ref.id"><button class="ctb c-said" :class="{on: selLine === l, 'c-breath': l.breath, 'c-lost': l.off || l.gone, 'c-mine': l.ch}" :style="{left: pc(l.D), width: pc(Math.min(l.said || l.d, l.d))}" @click="pickLine(l)" :title="words(l.R) + ' ' + cutLineText(l)">{{ l.breath ? '' : cutLineText(l) }}</button><button v-if="l.ch && changes.includes(l.ch)" class="cut-x" tabindex="-1" :style="xAt({left: pc(l.D), width: pc(Math.min(l.said || l.d, l.d))})" :disabled="busy" @click="remove(changes.indexOf(l.ch))" title="Take your change out (Delete)" :aria-label="'Take out: ' + say(l.ch)"><Icon name="x" /></button></template></div>
          <div class="cut-lane c-faces" v-if="w.faces.length" @click.self="click"><span v-for="(f, i) in w.faces" :key="i" class="ctb c-face" :style="box(f.part, f.t, f.d)" :title="w.label + ': ' + emoName(f.emotion)" @click="click">{{ emoName(f.emotion) }}</span></div>
          <div class="cut-lane c-faces" v-if="w.own.length" @click.self="click"><template v-for="(f, i) in w.own" :key="i"><button class="ctb c-face c-mine" :class="{on: edit && edit.c === f.c}" :style="box(f.part, f.t, f.d)" :title="say(f.c)" @click="f.i < 0 ? click($event) : change(f.i)">{{ f.text }}</button><button v-if="f.i >= 0" class="cut-x" tabindex="-1" :style="xAt(box(f.part, f.t, f.d))" :disabled="busy" @click="remove(f.i)" title="Take it out (Delete)" :aria-label="'Take out: ' + say(f.c)"><Icon name="x" /></button></template></div></div>
        <div class="cut-row" v-if="narr.length"><span class="cut-lab">Others</span><div class="cut-lane" @click.self="click"><button v-for="l in narr" :key="l.part + l.ref.id" class="ctb c-said" :class="{on: selLine === l, 'c-breath': l.breath, 'c-lost': l.off || l.gone, 'c-mine': l.ch}" :style="{left: pc(l.D), width: pc(Math.min(l.said || l.d, l.d))}" @click="pickLine(l)" :title="words(l.R) + ' ' + cutLineText(l)">{{ l.breath ? '' : cutLineText(l) }}</button></div></div>
        <template v-for="(x, i) in ps.list" :key="'p' + i"><div v-if="x.kind !== 'play'" class="cut-gap" :class="x.kind" :style="{left: pc(x.D), width: pc(x.n)}"><span v-if="x.kind === 'cut'">cut out</span></div></template>
        <div class="cut-mark" :style="{left: pc(markD)}"></div>
      </div></div>
      <div class="hint" v-if="made.length">Click something of yours on the time line to change it. The × on it or the Delete key takes it out. Ctrl+Z takes back your last step, Ctrl+Shift+Z does it again.</div>
      <div class="small faint" v-if="people.length > shownPeople.length || everyone"><a href="#" @click.prevent="everyone = !everyone">{{ everyone ? 'Only who speaks or has a face set' : 'Show ' + (people.length - shownPeople.length) + ' more who are in it' }}</a></div>
      <div class="note bad" v-if="msg && msgBad">{{ msg }}</div>
      <div class="note" v-if="drifted.length">{{ drifted.length === 1 ? 'Your line in “' + drifted[0].name + '” now comes' : drifted.length + ' of your lines now come' }} at another moment of the picture, because time before it changed.
        <div class="row-actions"><button class="btn sm primary" @click="keepPictures">Keep {{ drifted.length === 1 ? 'it' : 'them' }} at the same picture</button><button class="btn sm ghost" @click="drifted = []">Leave it</button></div></div>
    </section>

    <div ref="gameEl" v-if="playOpen || cutTestOn()"><CutGame :id="d.id" :parts="cut.parts" :part="pos.part" :not-yet="hereNot" :able="!!st && st.canPlay === true" @close="playOpen = false" /></div>

    <section class="card" ref="detailEl" v-if="selShot || selLine || selOwn">
      <template v-if="selShot"><h3>Shot {{ selShot.n }} <span class="small">{{ words(at(selShot.part, selShot.t0).R) }}, {{ cutSecs(selShot.d0) }}</span></h3>
        <div class="cut-form">
          <label class="field"><span>How close</span><select :value="selShot.ch?.lens || ''" @change="setShot(selShot, { lens: $event.target.value })" :disabled="busy"><option value="">as it is{{ selShot.lens ? ' (' + lensName(selShot.lens).toLowerCase() + ')' : '' }}</option><option v-for="x in d.lenses" :key="x.key" :value="x.key">{{ x.label }}</option></select></label>
          <label class="field"><span>Show the picture of</span><select :value="selShot.ch?.picture ? shots.find(s => s.ref.id === selShot.ch.picture.id)?.n : ''" @change="setShot(selShot, { picture: shots.find(s => s.n === Number($event.target.value))?.ref || null })" :disabled="busy"><option value="">this shot</option><option v-for="s in shots.filter(s => s.n !== selShot.n)" :key="s.n" :value="s.n">shot {{ s.n }}{{ s.look ? ' (' + s.look.toLowerCase() + ')' : '' }}</option></select></label>
          <span class="field"><span>Begins</span><span class="row-actions"><button class="btn sm" v-for="n in [-0.5, -0.1, 0.1, 0.5]" :key="n" :disabled="busy" @click="setShot(selShot, { start: Math.round((selShot.t0 + n) * 1000) / 1000 })">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }} s</button></span></span>
        </div>
        <div class="row-actions"><button class="btn sm" :disabled="busy" @click="cutFrom(selShot.part, selShot.t0, selShot.t0 + selShot.d0)"><Icon name="cut" />Cut out this shot</button><button class="btn sm ghost" v-if="selShot.ch" :disabled="busy" @click="setShot(selShot, { start: null, lens: null, picture: null })">As the game has it</button></div>
      </template>
      <template v-else-if="selLine"><h3>{{ selLine.speaker || 'A line' }} <span class="small">{{ words(selLine.R) }}</span></h3>
        <p class="line-text"><PlayButton :line="selLine.item" small /> {{ cutLineText(selLine) }}</p>
        <div class="row-actions">
          <button class="btn sm" v-if="!selLine.off" :disabled="busy" @click="setLine(selLine, { off: true })"><Icon name="x" />Leave it out</button>
          <button class="btn sm" v-if="!selLine.off && !selLine.breath" :disabled="busy" @click="instead(selLine)"><Icon name="swap" />Say something else instead…</button>
          <template v-if="!selLine.off"><span class="small muted">Move it</span><button class="btn sm" v-for="n in [-0.5, -0.1, 0.1, 0.5]" :key="n" :disabled="busy" @click="setLine(selLine, Math.abs((selLine.ch?.move || 0) + n) < .01 ? null : { move: Math.round(((selLine.ch?.move || 0) + n) * 1000) / 1000 })">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }} s</button></template>
          <button class="btn sm ghost" v-if="selLine.ch" :disabled="busy" @click="setLine(selLine, null)">As the game has it</button></div>
        <div class="note" v-if="selLine.gone && !selLine.off">It begins in a stretch that is cut out, so it is probably not said.</div>
        <div class="hint" v-if="!selLine.breath">Lips and voice are not changed with a line that is moved or left out: the mouth still moves as before.</div>
      </template>
      <template v-else><h3>{{ selOwn.c.name }} <span class="small">{{ words(selOwn.R) }}</span></h3>
        <p class="line-text" v-for="x in selOwn.said" :key="x.key"><PlayButton :line="x.rec ? Object.assign({ custom: true }, x.rec) : S.lineCache[x.step.voice + '|' + x.step.lineKey]" small /> <b>{{ x.who }}</b> {{ x.thought ? 'thinks' : 'says' }}: <LineText v-if="x.rec" :rec="x.rec" empty="(no caption written)" @saved="savedNow" /><template v-else>{{ x.text }}</template>
          <button class="btn sm ghost" v-if="x.rec && !x.rec.readOnly" @click="S.voiceLine = { rec: x.rec, conversation: selOwn.c.id }"><Icon name="wave" />{{ x.rec.noSound ? 'Make its voice…' : 'Its voice…' }}</button><span class="chip" v-if="x.rec?.noSound">No voice yet</span></p>
        <div class="note" v-if="selOwn.lost">It is counted from a line that is no longer said, so it would never be heard. Set the marker and press “Move it to the marker”.</div>
        <div class="note" v-else-if="selOwn.late">The cutscene is over before this moment, so it would never be heard.</div>
        <div class="row-actions"><button class="btn sm" v-for="n in [-0.5, -0.1, 0.1, 0.5]" :key="n" @click="setStart(selOwn, selOwn.R + n)">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }} s</button>
          <button class="btn sm" @click="setStart(selOwn, mark.R)"><Icon name="crosshair" />Move it to the marker</button><button class="btn sm" @click="openConversation(selOwn.c.id)"><Icon name="chat" />Open the dialogue</button><button class="btn sm ghost danger" v-if="!selOwn.c.readOnly" @click="dropOwn(selOwn)"><Icon name="trash" />{{ selOwn.c.extraTriggers?.length ? 'Take it out of here' : 'Delete it' }}</button></div>
        <div class="hint">“Open the dialogue” has everything else: more lines, conditions, how often, another pack.</div>
      </template>
    </section>

    <section class="card" ref="markerEl" data-tour="cut-marker"><h3>At the marker <span class="small">{{ words(mark.R) }}{{ where ? ', ' + where : '' }}</span></h3>
      <div class="note info cut-edit" v-if="edit">You are changing: {{ say(edit.c) }}. Click the time line to let it begin somewhere else.<span class="row-actions"><button class="btn sm ghost" @click="shut">Leave it as it was</button><button class="btn sm ghost danger" v-if="picked" :disabled="busy" @click="picked()"><Icon name="trash" />Take it out</button></span></div>
      <template v-if="!edit"><div class="cut-do"><h4>Your own line</h4><div class="row-actions"><button class="btn primary" @click="addLine(false)"><Icon name="chat" />Say something here…</button><button class="btn" @click="addLine(true)"><Icon name="thought" />A thought here…</button>
        <span class="hint">A thought is heard without the mouth moving. Whoever speaks has to be in the cutscene or with you.</span></div></div></template>
      <div class="cut-do" v-if="!edit || edit.c.op === 'hold'"><h4>More time</h4><div class="row-actions"><input type="number" min="0.1" max="120" step="0.5" v-model.number="form.hold" aria-label="Seconds to add"><span>seconds</span><button class="btn" :class="{primary: edit}" :disabled="busy || !(form.hold > 0)" @click="addHold"><Icon :name="edit ? 'check' : 'clock'" />{{ edit ? 'Save the change' : 'Add them here' }}</button>
        <span class="hint">No slow motion: people repeat their last movement at normal speed, and everything after it comes later.</span></div></div>
      <div class="cut-do" v-if="!edit || edit.c.op === 'cut'"><h4>Cut out</h4><div class="row-actions"><input type="number" min="0.1" step="0.5" v-model.number="form.cut" aria-label="Seconds to cut out"><span>seconds</span><button class="btn" :class="{primary: edit}" :disabled="busy || !(form.cut > 0)" @click="cutFrom(pos.part, pos.t, pos.t + form.cut)"><Icon :name="edit ? 'check' : 'cut'" />{{ edit ? 'Save the change' : 'Cut them out from here' }}</button></div></div>
      <div class="cut-do" v-if="people.length && (!edit || edit.c.who)" data-tour="cut-move"><h4>Somebody</h4><div class="cut-move">
        <div class="row-actions"><select v-model="form.who" aria-label="Who" :disabled="!!edit"><option v-for="w in people" :key="w.id" :value="w.id">{{ w.label }}</option></select>
          <span class="quick" role="group" aria-label="What to change about them"><button v-for="x in CUT_TOOLS.filter(x => !edit || x[0] === tool)" :key="x[0]" :class="{on: tool === x[0]}" :aria-pressed="tool === x[0]" :disabled="!packed && (x[0] === 'place' || x[0] === 'show')" @click="useTool(x[0])">{{ x[1] }}</button></span>
          <span class="hint" v-if="!tool || tool === 'camera'">Their face, a movement out of the game or of your own, where they stand, and whether they are seen at all.</span></div>
        <CutMove v-if="tool === 'move'" ref="toolEl" :person="person" :part="partOf(pos.part)" :t="pos.t" :busy="busy" :edit="edit && edit.c" @tried="tryOut" @add="add" @slot="toSlot" />
        <CutTool v-else-if="tool && tool !== 'camera'" ref="toolEl" :key="tool" :kind="tool" :person="person" :part="partOf(pos.part)" :t="pos.t" :spans="spans" :emotions="d.emotions" :busy="busy" :edit="edit && edit.c" :stage="() => stageEl" @tried="tryOut" @add="add" @slot="toSlot" @grab="x => grabbing = x" @go="t => pos.t = t" />
      </div></div>
      <div class="cut-do" v-if="shots.length && (!edit || edit.c.op === 'camera')"><h4>The camera</h4><div class="cut-move">
        <div class="row-actions" v-if="!edit"><button class="btn" :class="{on: tool === 'camera'}" :disabled="!packed" @click="useTool('camera')" :aria-expanded="tool === 'camera'"><Icon :name="tool === 'camera' ? 'x' : 'camera'" />{{ tool === 'camera' ? 'Close' : 'A view of your own…' }}</button>
          <span class="hint" v-if="tool !== 'camera'">Look at the scene from anywhere, and let the camera stand there or glide. To change one of the game’s own shots, click it on the time line.</span></div>
        <CutTool v-if="tool === 'camera'" ref="toolEl" kind="camera" :part="partOf(pos.part)" :t="pos.t" :spans="spans" :busy="busy" :edit="edit && edit.c" :stage="() => stageEl" @tried="tryOut" @add="add" @slot="toSlot" @grab="x => grabbing = x" @go="t => pos.t = t" />
      </div></div>
    </section>

    <section class="card" data-tour="cut-changes"><h3>What you made here <span class="small">{{ made.length ? made.length + (made.length === 1 ? ' thing' : ' things') + ' in this cutscene' : 'nothing yet' }}</span><span class="spacer"></span>
        <button class="btn sm ghost" :disabled="!past.done.length || busy" @click="undo" title="Takes back your last step (Ctrl+Z)"><Icon name="undo" />Undo</button><button class="btn sm ghost" :disabled="!past.undone.length || busy" @click="redo" title="Does again what you took back (Ctrl+Shift+Z)"><Icon name="redo" />Redo</button></h3>
      <ol class="cut-list" v-if="made.length"><li v-for="x in made" :key="x.key" :data-kind="x.c ? x.c.op : 'own'" :class="{bad: x.bad, off: x.off, now: edit && edit.c === x.c || selOwn && selOwn === x.o}"><span class="cl-t">{{ words(x.R) }}</span><Icon :name="x.icon" /><span class="cl-w">{{ x.text }}<small class="err" v-if="x.bad"> {{ x.c ? 'does not fit any more' : 'is not heard at this moment' }}</small><span class="chip" v-if="x.silent">No voice yet</span><span class="chip" v-if="x.o && x.off">Switched off</span><span class="tag" v-if="x.pack" :title="'It is in the pack “' + x.pack + '”'">{{ x.pack }}</span></span>
        <button class="btn ghost icon sm" :disabled="busy" @click="x.c ? change(x.i) : editOwn(x.o)" title="Change it" :aria-label="'Change: ' + x.text"><Icon name="pencil" /></button><button class="btn ghost icon sm danger" :disabled="busy" @click="x.c ? remove(x.i) : dropOwn(x.o)" :title="x.c ? 'Take this change out' : 'Delete it'" :aria-label="'Take out: ' + x.text"><Icon name="trash" /></button></li></ol>
      <label class="check" v-if="changes.length"><input type="checkbox" class="switch" :checked="d.on !== false" @change="setOn($event.target.checked)" :disabled="busy"> Use my changes to this cutscene</label>
      <div class="note" v-for="n in d.check.notes" :key="n">{{ named(n) }}</div>
      <div class="hint" v-if="!made.length">Whatever you add at the marker is listed here, kept at once in the pack chosen above, and can be changed or taken back at any time.</div>
      <template v-else-if="inst"><div class="cut-in row-actions" v-if="hereNot"><span class="warn-text">Not in the game yet: {{ hereNot }}.</span><button class="btn sm" :disabled="installing || !inst.modsDirFound || st.gameRunning === true" @click="install"><Icon name="download" />{{ installing ? 'Installing…' : 'Install' }}</button><span class="small muted" v-if="st.gameRunning === true">Close the game first.</span></div>
        <div class="hint" v-else>All of it is in the mod manager’s folder. If you have not pressed Mount there since, do that before you play.</div></template>
    </section>

    <section class="card" ref="nextEl" v-if="canNext.length"><h3>What comes next <span class="small">when the cutscene is over</span></h3>
      <p class="small muted">The game builds a scene out of pieces: you play for a while, a cutscene comes, you play again. These are the pieces of this one:</p>
      <ol class="cut-chain"><li v-for="x in chain" :key="x.name" :class="{on: x.mine}"><span>{{ x.n }}</span>{{ x.text }}</li></ol>
      <div class="cut-form"><label class="field" v-for="p in canNext" :key="p.name"><span>{{ overAt(p.name) }}</span><select :value="nextOf(p)" :disabled="busy" @change="setNext(p, $event.target.value)"><option :value="p.next.part">As in the game: {{ pieceName(p.next.part) }}</option><option v-for="x in chain.filter(x => x.name !== p.name && x.name !== p.next.part)" :key="x.name" :value="x.name">{{ backwards(p.name, x.name) ? 'Go back to' : 'Skip to' }} {{ pieceName(x.name) }}</option></select></label></div>
      <template v-for="p in canNext" :key="'w' + p.name"><div class="note" v-if="nextOf(p) !== p.next.part">{{ backwards(p.name, nextOf(p)) ? 'This goes back to a piece that was already there. The scene can go round in a circle and never end, and then the quest does not go on.' : 'Everything in between is left out, also what the quest does there, and then the quest may not go on.' }} Keep a save from before it.
        <div class="row-actions"><button class="btn sm" :disabled="busy" @click="setNext(p, null)">As in the game</button></div></div></template>
      <div class="hint" v-if="canNext.every(p => nextOf(p) === p.next.part)">Leave it as it is unless you want to skip a piece or see one again.</div>
    </section>
    </template>

    <section class="card" v-if="inst && (msg || mine.some(x => x.changes) || canInstall)"><h3 data-tour="cut-into">Into the game</h3>
      <div class="note bad" v-if="!inst.modsDirFound">The mod manager’s mods folder was not found. Set it on the Packs tab, under “Install into the game”.</div>
      <p class="small muted">When a line is said goes to the game by itself. The voice of a custom line and every change to a cutscene go into the mod manager’s folder, with the game closed; press Mount there afterwards.</p>
      <div class="row-actions"><button class="btn primary" :disabled="installing || !canInstall || !inst.modsDirFound || st.gameRunning === true" @click="install"><Icon name="download" />{{ installing ? 'Installing…' : canInstall ? 'Install ' + toInstall : 'Everything is installed' }}</button>
        <span class="small warn-text" v-if="st.gameRunning === true && canInstall">The game is running. Close it first.</span></div>
      <div class="note ok" v-if="msg && !msgBad">{{ msg }}</div>
    </section>
  </div>`,
};
