/* CDBanter Studio: lines that play only if, branches and variables in the dialogue editor (web tool 0.7.0, CONTRACT.md
   6k). The plain rules are in branchlogic.js (CDBLogic); this file has the words and the page parts:
     CondBuilder   "All of these / Any of these / None of these" with condition rows (the same pickers as "Only if…"),
                   a variable, how often this or another dialogue has played; the result as a sentence
     ChangeList    what changes when a line is said or a dialogue has played: set / add to / clear a variable
     StepList      the lines as a tree: each line with its own "Only if…", branch blocks drawn as lanes side by side
                   that join again below ("then the dialogue continues"); nested branches inside lanes
     ListenAs      "Listen as if…": who is with you, how often it played before, the variables; the way it takes
     VariablesDrawer   every variable (flags too): what changes it, what looks at it, what it holds
   Loaded after voices.js; registered in tour.js. */
'use strict';
const L = window.CDBLogic;
const isBranch = L.isBranch;
const convLines = (c) => L.lineSteps(c?.steps);           // every line of a dialogue, also inside branches
const lineCount = (c) => convLines(c).length;
let uidN = 0;
const uidOf = new WeakMap();
// a stable key for a step or way object (moving it keeps its key, so its open panels stay with it)
function keyOf(o) { const r = Vue.toRaw(o); if (!r || typeof r !== 'object') return 'x' + (uidN++); if (!uidOf.has(r)) uidOf.set(r, 'k' + (++uidN)); return uidOf.get(r); }
// The same dialogue in a fresh copy (changed outside the page): its lines and ways keep the keys they had at the same
// place in the tree, so the parts open on them (a line's "Only if…", a way's condition) stay open (web tool 0.7.5).
function carryKeys(from, to) {
  if (!Array.isArray(from) || !Array.isArray(to)) return;
  const carry = (a, b) => { const ra = Vue.toRaw(a), rb = Vue.toRaw(b); if (uidOf.has(ra) && !uidOf.has(rb)) uidOf.set(rb, uidOf.get(ra)); };
  for (let i = 0; i < Math.min(from.length, to.length); i++) {
    const a = from[i], b = to[i];
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || isBranch(a) !== isBranch(b)) continue;
    carry(a, b);
    if (!isBranch(a)) continue;
    (a.branches || []).forEach((w, j) => { const v = (b.branches || [])[j]; if (w && v) { carry(w, v); carryKeys(w.steps, v.steps); } });
    if (a.else && b.else) { carry(a.else, b.else); carryKeys(a.else.steps, b.else.steps); }
  }
}

// ------------------------------------------------------------------ words
const OP_WORDS = { '=': 'is', '!=': 'is not', '<': 'is less than', '<=': 'is at most', '>': 'is more than', '>=': 'is at least', set: 'has a value', unset: 'has no value' };
const OP_NOT_WORDS = { '=': 'is not', '!=': 'is', '<': 'is not less than', '<=': 'is not at most', '>': 'is not more than', '>=': 'is not at least', set: 'has no value', unset: 'has a value' };
const PLAYED_OPS = [['=', 'exactly'], ['!=', 'not exactly'], ['<', 'fewer than'], ['<=', 'at most'], ['>', 'more than'], ['>=', 'at least']];
const VAR_OPS = [['=', 'is'], ['!=', 'is not'], ['>', 'is more than'], ['>=', 'is at least'], ['<', 'is less than'], ['<=', 'is at most'], ['set', 'has a value'], ['unset', 'has no value']];
const ORDINAL = ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'];
const ordinal = (n) => ORDINAL[n] || (n + (n % 10 === 1 && n % 100 !== 11 ? 'st' : n % 10 === 2 && n % 100 !== 12 ? 'nd' : n % 10 === 3 && n % 100 !== 13 ? 'rd' : 'th'));
const valueWords = (v) => (v === true ? 'yes' : typeof v === 'string' ? '“' + v + '”' : String(v));
const times = (n) => (n === 1 ? 'once' : n === 2 ? 'twice' : n + ' times');
const convNameOf = (id) => S.convs.find(c => c.id === id)?.name || id;
function playedWords(c) {
  const mine = c.played === 'this', n = Number(c.value) || 0;
  const who = mine ? 'this dialogue' : '“' + convNameOf(c.played) + '”';
  if (mine && c.is === '=') return n === 0 ? 'this is the first time this dialogue plays' : `this is the ${ordinal(n + 1)} time this dialogue plays (it played ${times(n)} before)`;
  if (mine && c.is === '>=' && n > 0) return `this dialogue has played ${times(n)} or more before (the ${ordinal(n + 1)} time or later)`;
  if (!mine && c.is === '=' && n === 0) return `${who} has not played yet`;
  if (!mine && c.is === '>=' && n === 1) return `${who} has played at least once`;
  const op = Object.fromEntries(PLAYED_OPS)[c.is] || c.is;
  return `${who} has played ${op} ${n === 1 ? '1 time' : n + ' times'}${mine ? ' before' : ' so far'}`;
}
// the "who is with you" part in words; the rest as the dialogue's summary says it (onlyParts, timeWeatherParts)
function whenWords(w) {
  const parts = [];
  if (w.present?.length) parts.push(andList(who(w.present)) + (w.present.length > 1 ? ' are with you' : ' is with you'));
  if (w.absent?.length) parts.push(w.absent.length > 1 ? 'neither ' + who(w.absent).join(' nor ') + ' is with you' : who(w.absent)[0] + " isn't with you");
  const rest = Object.assign({}, w); delete rest.present; delete rest.absent;
  if (rest.flagsSet?.length) { parts.push(andList(rest.flagsSet.map(n => '“' + n + '”')) + (rest.flagsSet.length > 1 ? ' have a value' : ' has a value')); delete rest.flagsSet; }
  if (rest.flagsClear?.length) { parts.push(andList(rest.flagsClear.map(n => '“' + n + '”')) + (rest.flagsClear.length > 1 ? ' have no value' : ' has no value')); delete rest.flagsClear; }
  return parts.concat(onlyParts(rest), timeWeatherParts(rest));
}
// a condition as a sentence: "Oongka is with you and it rains", "either Oongka or Damiane is with you", "none of these: …"
function condWords(c) {
  if (!c || typeof c !== 'object' || !Object.keys(c).length) return 'nothing picked yet';
  if (c.all) return andList(c.all.map(x => wrapWords(x, 'all')));
  if (c.any) return c.any.length > 1 ? 'either ' + orList(c.any.map(x => wrapWords(x, 'any'))) : condWords(c.any[0]);
  if (c.not) return notWords(c.not);
  if ('var' in c) return `“${c.var}” ${OP_WORDS[c.is] || c.is}` + (['set', 'unset'].includes(c.is) ? '' : ' ' + valueWords(c.value));
  if ('played' in c) return playedWords(c);
  const parts = whenWords(c);
  return parts.length ? andList(parts) : 'nothing picked yet';
}
const wrapWords = (x, inside) => { const s = condWords(x); return (inside === 'all' && x.any && x.any.length > 1) || (inside === 'any' && x.all && x.all.length > 1) ? '(' + s + ')' : s; };
function notWords(x) {
  if (x.any && x.any.length > 1) return x.any.length === 2 ? 'neither ' + condWords(x.any[0]) + ' nor ' + condWords(x.any[1]) : 'none of these: ' + x.any.map(condWords).join('; ');
  if (x.any) return notWords(x.any[0]);
  if ('var' in x) return `“${x.var}” ${OP_NOT_WORDS[x.is] || 'is not'}` + (['set', 'unset'].includes(x.is) ? '' : ' ' + valueWords(x.value));
  const ks = Object.keys(x);
  if (ks.length === 1 && ks[0] === 'present') return x.present.length > 1 ? andList(who(x.present)) + ' are not both with you' : who(x.present)[0] + " isn't with you";
  if (ks.length === 1 && ks[0] === 'absent' && x.absent.length === 1) return who(x.absent)[0] + ' is with you';
  return 'not (' + condWords(x) + ')';
}
// a way of a branch in words: its name, or its condition ("“If Oongka is with you”", "“Otherwise”")
function wayWords(b, key) {
  if (key === 'else') return b.else?.label ? '“' + b.else.label + '”' : '“Otherwise”';
  const way = (b.branches || [])[+key.slice(9, -1)] || {};
  return '“' + (way.label || 'If ' + condWords(way.if)) + '”';
}
const changeWords = (a) => ('set' in a ? `sets “${a.set}” to ${valueWords(a.to)}` : 'add' in a ? (a.by < 0 ? `takes ${-a.by} from “${a.add}”` : `adds ${a.by} to “${a.add}”`) : `clears “${a.clear}”`);
const changesWords = (list) => andList((list || []).map(changeWords));
// "If Oongka isn't with you, it stops early (at a line of Oongka's in way 1)." for the dialogue's summary
function branchSummary(c) {
  if (!c) return '';
  let nb = 0, nif = 0;
  L.walkSteps(c.steps, (s) => { if (isBranch(s)) nb++; else if (s.if != null) nif++; });
  const bits = [];
  if (nb) bits.push(plural(nb, 'branch', 'branches'));
  if (nif) bits.push(plural(nif, 'line that plays', 'lines that play') + ' only if something holds');
  let out = bits.length ? ` It has ${andList(bits)}.` : '';
  const seen = new Set();
  for (const w of L.stopWarnings(c, wayWords)) {
    if (seen.has(w.speaker)) continue; seen.add(w.speaker);
    const n = BRIDGE_NAMES[w.speaker];
    out += w.never ? ` ${n} is never with you here, so it always stops at a line of ${n}'s${w.where ? ' in ' + w.where : ''}.`
      : ` If ${n} isn't with you, it stops early (at a line of ${n}'s${w.where ? ' in ' + w.where : ''}).`;
  }
  if (c.do?.length) out += ' When it has played, it ' + changesWords(c.do) + '.';
  return out;
}

// ------------------------------------------------------------------ the condition builder
const condRowEmpty = (k, v) => { const cd = condDefOf(k); return v === undefined || v === null || (Array.isArray(v) && !v.length) || (cd && (cd.type === 'choice' || cd.type === 'number') && v === cd.default) || (cd && cd.type === 'bool' && !v); };
function toRows(x, inside) {
  if (!x || typeof x !== 'object' || !Object.keys(x).length) return [];
  if (x.all || x.any || x.not) {
    if (x.all && inside === 'all') return x.all.flatMap(y => toRows(y, 'all'));
    return [{ id: keyOf({}), kind: 'group', group: toGroup(x) }];
  }
  if ('var' in x) return [{ id: keyOf({}), kind: 'var', name: x.var, is: x.is || 'set', value: x.value === undefined || x.value === true ? '' : String(x.value), vtype: x.value === true ? 'yes' : typeof x.value === 'string' ? 'word' : 'number' }];
  if ('played' in x) return [{ id: keyOf({}), kind: 'played', which: x.played || 'this', is: x.is || '=', value: x.value ?? 0 }];
  // a part (triggers.json "partOf") is shown in its condition's row: one picked without that condition still gets the row
  const keys = [...new Set(Object.keys(x).map(k => condDefOf(k)?.partOf || k))];
  if (inside !== 'all' && keys.length > 1) return [{ id: keyOf({}), kind: 'group', group: { mode: 'all', rows: toRows(x, 'all') } }];
  return keys.map(k => {
    const w = { [k]: x[k] };
    for (const pd of condParts(condDefOf(k) || { name: k })) if (pd.name in x) w[pd.name] = x[pd.name];
    return { id: keyOf({}), kind: 'when', name: k, when: w };
  });
}
function toGroup(c) {
  c = c || {};
  if (c.all) return { mode: 'all', rows: c.all.flatMap(x => toRows(x, 'all')) };
  if (c.any) return { mode: 'any', rows: c.any.flatMap(x => toRows(x, 'any')) };
  if (c.not) return { mode: 'none', rows: c.not.any ? c.not.any.flatMap(x => toRows(x, 'any')) : toRows(c.not, 'any') };
  return { mode: 'all', rows: toRows(c, 'all') };
}
function typedValue(r) {
  if (r.vtype === 'yes') return true;
  if (r.vtype === 'word') return String(r.value ?? '');
  const t = String(r.value ?? '').trim();
  return t === '' || isNaN(Number(t)) ? t : Number(t);
}
function rowCond(r) {
  if (r.kind === 'group') { const c = fromGroup(r.group); return Object.keys(c).length ? c : null; }
  if (r.kind === 'var') {
    if (!r.name) return null;
    return ['set', 'unset'].includes(r.is) ? { var: r.name, is: r.is } : { var: r.name, is: r.is, value: typedValue(r) };
  }
  if (r.kind === 'played') return { played: r.which || 'this', is: r.is || '=', value: Number(r.value) || 0 };
  const w = {};
  for (const [k, v] of Object.entries(r.when || {})) if (!condRowEmpty(k, v)) w[k] = v;
  if (!w.bountyCarry) delete w.bountyMaxDistance;
  return Object.keys(w).length ? w : null;
}
function fromGroup(g) {
  const kids = (g.rows || []).map(rowCond).filter(Boolean);
  if (!kids.length) return {};
  if (g.mode === 'any') return kids.length === 1 ? kids[0] : { any: kids };
  if (g.mode === 'none') return { not: kids.length === 1 ? kids[0] : { any: kids } };
  return kids.length === 1 ? kids[0] : { all: kids };
}
const MODES = [{ v: 'all', label: 'All of these', tip: 'Every condition below must hold' },
  { v: 'any', label: 'Any of these', tip: 'At least one condition below must hold' },
  { v: 'none', label: 'None of these', tip: 'No condition below may hold: the way to say NOT' }];
const CondBuilder = {
  name: 'CondBuilder',
  props: { modelValue: Object, prefix: String, errors: Object, owner: Object, depth: { type: Number, default: 0 }, ro: Boolean, group: Object },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    // a nested group edits its part of the parent's model directly (p.group); the top one keeps its own and sends the
    // condition up as it changes
    const g = p.group || reactive(toGroup(p.modelValue));
    let lastIn = JSON.stringify(p.modelValue || {}), lastOut = JSON.stringify(fromGroup(g));
    if (!p.group) {
      watch(() => JSON.stringify(p.modelValue || {}), (j) => {
        if (j === lastIn || j === lastOut) return;
        lastIn = j; const ng = toGroup(p.modelValue); g.mode = ng.mode; g.rows = ng.rows; lastOut = JSON.stringify(fromGroup(g));
      });
      watch(() => JSON.stringify(fromGroup(g)), (j) => { if (j === lastOut) return; lastOut = j; lastIn = j; emit('update:modelValue', JSON.parse(j)); });
    }
    const offered = computed(() => condGroupsOf(condTop(S.info.conditions).filter(c => condOffered(c))));
    const others = computed(() => S.convs.filter(c => c.id !== p.owner?.id));
    function add(v) {
      if (!v) return;
      if (v.startsWith('w:')) { const cd = condDefOf(v.slice(2)); g.rows.push({ id: keyOf({}), kind: 'when', name: cd.name, when: { [cd.name]: condEmpty(cd) } }); }
      else if (v === 'var') g.rows.push({ id: keyOf({}), kind: 'var', name: '', is: '>=', value: '1', vtype: 'number' });
      else if (v === 'played:this') g.rows.push({ id: keyOf({}), kind: 'played', which: 'this', is: '=', value: 2 });
      else if (v === 'played:other') g.rows.push({ id: keyOf({}), kind: 'played', which: others.value[0]?.id || 'this', is: '>=', value: 1 });
      else if (v.startsWith('group:')) g.rows.push({ id: keyOf({}), kind: 'group', group: { mode: v.slice(6), rows: [] } });
    }
    const remove = (r) => { g.rows.splice(g.rows.indexOf(r), 1); };
    const sentence = computed(() => condWords(fromGroup(g)));
    const errs = computed(() => (p.depth ? [] : Object.entries(p.errors || {}).filter(([k]) => k === p.prefix || k.startsWith(p.prefix + '.')).map(([, v]) => v)));
    const varKinds = (n) => (varIndex.value[n]?.kinds || []);
    function setOp(r, op) { r.is = op; if (['<', '<=', '>', '>='].includes(op)) r.vtype = 'number'; }
    return { g, MODES, offered, others, add, remove, sentence, errs, VAR_OPS, PLAYED_OPS, condDefOf, condParts, condOffered, condUsed, varKinds, setOp, openVars };
  },
  template: `<div class="cb" :class="{nested: depth > 0}">
    <div class="cb-head">
      <span class="quick cb-mode" role="radiogroup" aria-label="How the conditions combine">
        <button v-for="m in MODES" :key="m.v" type="button" :class="{on: g.mode === m.v}" :aria-pressed="g.mode === m.v" :title="m.tip" @click="g.mode = m.v" :disabled="ro">{{ m.label }}</button>
      </span>
      <slot name="head" />
    </div>
    <div class="cb-rows">
      <div class="small faint" v-if="!g.rows.length">Nothing picked yet: add a condition below.</div>
      <div v-for="r in g.rows" :key="r.id" class="cb-row" :class="'k-' + r.kind">
        <template v-if="r.kind === 'when'">
          <SpecField :def="condDefOf(r.name)" v-model="r.when[r.name]" :owner="owner" :field="'cond.' + r.name" compact :bag="r.when">
            <template v-for="pd in condParts(condDefOf(r.name))" :key="pd.name"><SpecField v-if="pd.name !== condDefOf(r.name).parts && (condOffered(pd) || condUsed({ when: r.when }, pd))" class="part" :def="pd" v-model="r.when[pd.name]" :field="'cond.' + pd.name" compact /></template>
          </SpecField>
        </template>
        <div v-else-if="r.kind === 'var'" class="cb-var">
          <span class="lbl">The variable</span>
          <input type="text" v-model.trim="r.name" list="cdb-flags" placeholder="its name" aria-label="Variable name" class="cb-name" :disabled="ro">
          <select :value="r.is" @change="setOp(r, $event.target.value)" aria-label="How to compare" :disabled="ro"><option v-for="o in VAR_OPS" :key="o[0]" :value="o[0]">{{ o[1] }}</option></select>
          <template v-if="!['set', 'unset'].includes(r.is)">
            <input v-if="r.vtype !== 'yes'" :type="r.vtype === 'number' ? 'number' : 'text'" v-model="r.value" :placeholder="r.vtype === 'number' ? '3' : 'a word'" aria-label="Value to compare with" class="cb-value" :disabled="ro">
            <select v-model="r.vtype" aria-label="What kind of value" :disabled="ro || ['<', '<=', '>', '>='].includes(r.is)"><option value="number">a number</option><option value="word">a word</option><option value="yes">yes</option></select>
          </template>
          <span class="small faint" v-if="r.name && varKinds(r.name).length">it holds {{ varKinds(r.name).map(k => k === 'yes' ? 'yes' : 'a ' + k).join(' or ') }} · <a href="#" @click.prevent="openVars(r.name)">where it changes</a></span>
          <span class="small faint" v-else-if="r.name">nothing changes it yet · <a href="#" @click.prevent="openVars(r.name)">all variables</a></span>
        </div>
        <div v-else-if="r.kind === 'played'" class="cb-var">
          <select v-model="r.which" aria-label="Which dialogue" class="cb-which" :disabled="ro">
            <option value="this">This dialogue</option>
            <option v-for="c in others" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
          <span>has played</span>
          <select v-model="r.is" aria-label="How to compare" :disabled="ro"><option v-for="o in PLAYED_OPS" :key="o[0]" :value="o[0]">{{ o[1] }}</option></select>
          <input type="number" min="0" step="1" v-model.number="r.value" aria-label="How many times" class="cb-num" :disabled="ro">
          <span>{{ r.which === 'this' ? 'times before (to the end, in this playthrough)' : 'times (to the end, in this playthrough)' }}</span>
        </div>
        <div v-else-if="r.kind === 'group'" class="cb-sub">
          <CondBuilder :group="r.group" :owner="owner" :depth="depth + 1" :ro="ro" />
        </div>
        <button class="btn ghost icon sm cb-x" v-if="!ro" type="button" @click="remove(r)" title="Remove this condition" aria-label="Remove this condition"><Icon name="x" /></button>
      </div>
    </div>
    <div class="row-actions cb-add" v-if="!ro">
      <select @change="add($event.target.value); $event.target.value=''" aria-label="Add a condition">
        <option value="">+ Add a condition…</option>
        <optgroup v-for="og in offered" :key="og.name" :label="og.label"><option v-for="c in og.items" :key="c.name" :value="'w:' + c.name">{{ c.label }}</option></optgroup>
        <optgroup label="Variables and how often it played">
          <option value="var">A variable…</option>
          <option value="played:this">This dialogue has played … times before</option>
          <option value="played:other" v-if="others.length">Another dialogue has played … times</option>
        </optgroup>
        <optgroup label="Groups" v-if="depth < 3">
          <option value="group:all">A group: all of these</option>
          <option value="group:any">A group: any of these</option>
          <option value="group:none">A group: none of these</option>
        </optgroup>
      </select>
    </div>
    <div class="plain cb-says" v-if="!depth">So: {{ sentence }}.</div>
    <div class="err" v-for="e in errs" :key="e">{{ e }}</div>
  </div>`,
};

// Top-level "Only if…" / "Only when…" variable and played-count rows (when.vars and when.played).
// Keeps local reactive rows so an unfinished variable name never fires a save error while typing.
function toWhenVarRows(list) {
  return (Array.isArray(list) ? list : []).map(x => ({
    id: keyOf({}), name: x.var || '', is: x.is || 'set',
    value: x.value === undefined || x.value === true ? '' : String(x.value),
    vtype: x.value === true ? 'yes' : typeof x.value === 'string' ? 'word' : 'number',
  }));
}
function fromWhenVarRows(rows) {
  return rows.filter(r => r.name).map(r => (['set', 'unset'].includes(r.is)
    ? { var: r.name, is: r.is } : { var: r.name, is: r.is, value: typedValue(r) }));
}
function toWhenPlayedRows(list) {
  return (Array.isArray(list) ? list : []).map(x => ({
    id: keyOf({}), which: x.played || 'this', is: x.is || '=', value: x.value ?? 0,
  }));
}
function fromWhenPlayedRows(rows, allowThis) {
  return rows.filter(r => r.which && (allowThis || r.which !== 'this'))
    .map(r => ({ played: r.which, is: r.is || '=', value: Number(r.value) || 0 }));
}
const WhenVarPlayed = {
  name: 'WhenVarPlayed',
  props: { when: Object, ownerId: { type: String, default: '' }, allowThis: { type: Boolean, default: true }, errors: Object, ro: Boolean },
  setup(p, { expose }) {
    const varRows = ref(toWhenVarRows(p.when?.vars));
    const playedRows = ref(toWhenPlayedRows(p.when?.played));
    let prevWhen = p.when;
    let lastVars = JSON.stringify(p.when?.vars || []);
    let lastPlayed = JSON.stringify(p.when?.played || []);
    watch(() => p.when, (w) => {
      if (w === prevWhen) return;
      prevWhen = w;
      lastVars = JSON.stringify(w?.vars || []);
      lastPlayed = JSON.stringify(w?.played || []);
      varRows.value = toWhenVarRows(w?.vars);
      playedRows.value = toWhenPlayedRows(w?.played);
    });
    watch(() => JSON.stringify(p.when?.vars || []), (j) => {
      if (j === lastVars) return;
      lastVars = j;
      varRows.value = toWhenVarRows(p.when?.vars);
    });
    watch(() => JSON.stringify(p.when?.played || []), (j) => {
      if (j === lastPlayed) return;
      lastPlayed = j;
      playedRows.value = toWhenPlayedRows(p.when?.played);
    });
    watch(() => JSON.stringify(fromWhenVarRows(varRows.value)), (j) => {
      if (!p.when || j === lastVars) return;
      lastVars = j;
      p.when.vars = JSON.parse(j);
    });
    watch(() => JSON.stringify(fromWhenPlayedRows(playedRows.value, p.allowThis)), (j) => {
      if (!p.when || j === lastPlayed) return;
      lastPlayed = j;
      p.when.played = JSON.parse(j);
    });
    const others = computed(() => S.convs.filter(c => c.id !== p.ownerId));
    const varKinds = (n) => (varIndex.value[n]?.kinds || []);
    function setOp(r, op) { r.is = op; if (['<', '<=', '>', '>='].includes(op)) r.vtype = 'number'; }
    function addVar() {
      varRows.value.push({ id: keyOf({}), name: '', is: '>=', value: '1', vtype: 'number' });
    }
    function addPlayed(which) {
      if (which === 'this' && p.allowThis) {
        playedRows.value.push({ id: keyOf({}), which: 'this', is: '=', value: 2 });
      } else if (others.value.length) {
        playedRows.value.push({ id: keyOf({}), which: others.value[0].id, is: '>=', value: 1 });
      }
    }
    const removeVar = (r) => { const i = varRows.value.indexOf(r); if (i >= 0) varRows.value.splice(i, 1); };
    const removePlayed = (r) => { const i = playedRows.value.indexOf(r); if (i >= 0) playedRows.value.splice(i, 1); };
    const varErrs = computed(() => Object.entries(p.errors || {}).filter(([k]) => k === 'when.vars' || k.startsWith('when.vars.') || k.startsWith('when.vars[')).map(([, v]) => v));
    const playedErrs = computed(() => Object.entries(p.errors || {}).filter(([k]) => k === 'when.played' || k.startsWith('when.played.') || k.startsWith('when.played[')).map(([, v]) => v));
    expose({ addVar, addPlayed });
    return { varRows, playedRows, others, VAR_OPS, PLAYED_OPS, varKinds, setOp, removeVar, removePlayed, varErrs, playedErrs, openVars };
  },
  template: `<div v-for="r in varRows" :key="r.id" class="extra">
      <div class="cb-var">
        <span class="lbl">The variable</span>
        <input type="text" v-model.trim="r.name" list="cdb-flags" placeholder="its name" aria-label="Variable name" class="cb-name" :disabled="ro">
        <select :value="r.is" @change="setOp(r, $event.target.value)" aria-label="How to compare" :disabled="ro"><option v-for="o in VAR_OPS" :key="o[0]" :value="o[0]">{{ o[1] }}</option></select>
        <template v-if="!['set', 'unset'].includes(r.is)">
          <input v-if="r.vtype !== 'yes'" :type="r.vtype === 'number' ? 'number' : 'text'" v-model="r.value" :placeholder="r.vtype === 'number' ? '3' : 'a word'" aria-label="Value to compare with" class="cb-value" :disabled="ro">
          <select v-model="r.vtype" aria-label="What kind of value" :disabled="ro || ['<', '<=', '>', '>='].includes(r.is)"><option value="number">a number</option><option value="word">a word</option><option value="yes">yes</option></select>
        </template>
        <span class="small faint" v-if="r.name && varKinds(r.name).length">it holds {{ varKinds(r.name).map(k => k === 'yes' ? 'yes' : 'a ' + k).join(' or ') }} · <a href="#" @click.prevent="openVars(r.name)">where it changes</a></span>
        <span class="small faint" v-else-if="r.name">nothing changes it yet · <a href="#" @click.prevent="openVars(r.name)">all variables</a></span>
      </div>
      <button type="button" class="btn ghost sm" v-if="!ro" @click="removeVar(r)"><Icon name="x" />Remove this condition</button>
    </div>
    <div class="err" v-for="e in varErrs" :key="'v:' + e">{{ e }}</div>
    <div v-for="r in playedRows" :key="r.id" class="extra">
      <div class="cb-var">
        <select v-model="r.which" aria-label="Which dialogue" class="cb-which" :disabled="ro">
          <option v-if="allowThis" value="this">This dialogue</option>
          <option v-for="c in others" :key="c.id" :value="c.id">{{ c.name }}</option>
          <option v-if="r.which && r.which !== 'this' && !others.some(c => c.id === r.which)" :value="r.which">{{ r.which }}</option>
        </select>
        <span>has played</span>
        <select v-model="r.is" aria-label="How to compare" :disabled="ro"><option v-for="o in PLAYED_OPS" :key="o[0]" :value="o[0]">{{ o[1] }}</option></select>
        <input type="number" min="0" step="1" v-model.number="r.value" aria-label="How many times" class="cb-num" :disabled="ro">
        <span>{{ r.which === 'this' ? 'times before (to the end, in this playthrough)' : 'times (to the end, in this playthrough)' }}</span>
      </div>
      <button type="button" class="btn ghost sm" v-if="!ro" @click="removePlayed(r)"><Icon name="x" />Remove this condition</button>
    </div>
    <div class="err" v-for="e in playedErrs" :key="'p:' + e">{{ e }}</div>`,
};

// ------------------------------------------------------------------ what changes (a line said, a dialogue played)
function toChangeRows(list) {
  return (list || []).map(a => ('set' in a ? { id: keyOf({}), verb: 'set', name: a.set, value: a.to === true ? '' : String(a.to), vtype: a.to === true ? 'yes' : typeof a.to === 'string' ? 'word' : 'number' }
    : 'add' in a ? { id: keyOf({}), verb: 'add', name: a.add, value: String(a.by), vtype: 'number' } : { id: keyOf({}), verb: 'clear', name: a.clear, value: '', vtype: 'number' }));
}
function fromChangeRows(rows) {
  return rows.filter(r => r.name).map(r => (r.verb === 'set' ? { set: r.name, to: typedValue(r) } : r.verb === 'add' ? { add: r.name, by: Number(r.value) || 0 } : { clear: r.name }));
}
const ChangeList = {
  props: { modelValue: Array, ro: Boolean, prefix: String, errors: Object, empty: String },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const rows = ref(toChangeRows(p.modelValue));
    let last = JSON.stringify(p.modelValue || []);
    watch(() => JSON.stringify(p.modelValue || []), (j) => { if (j !== last) { last = j; rows.value = toChangeRows(p.modelValue); } });
    watch(() => JSON.stringify(fromChangeRows(rows.value)), (j) => { if (j === last) return; last = j; emit('update:modelValue', JSON.parse(j)); });
    const add = () => rows.value.push({ id: keyOf({}), verb: 'set', name: '', value: '', vtype: 'yes' });
    const remove = (r) => rows.value.splice(rows.value.indexOf(r), 1);
    const errs = computed(() => Object.entries(p.errors || {}).filter(([k]) => k === p.prefix || k.startsWith(p.prefix + '[') || k.startsWith(p.prefix + '.')).map(([, v]) => v));
    return { rows, add, remove, errs, openVars };
  },
  template: `<div class="chg">
    <div class="small faint" v-if="!rows.length">{{ empty || 'Nothing changes.' }}</div>
    <div v-for="r in rows" :key="r.id" class="chg-row">
      <select v-model="r.verb" aria-label="What to do" :disabled="ro"><option value="set">Set</option><option value="add">Add to</option><option value="clear">Clear</option></select>
      <input type="text" v-model.trim="r.name" list="cdb-flags" placeholder="variable name" aria-label="Variable name" class="cb-name" :disabled="ro">
      <template v-if="r.verb === 'set'"><span>to</span>
        <input v-if="r.vtype !== 'yes'" :type="r.vtype === 'number' ? 'number' : 'text'" v-model="r.value" :placeholder="r.vtype === 'number' ? '1' : 'a word'" aria-label="New value" class="cb-value" :disabled="ro">
        <select v-model="r.vtype" aria-label="What kind of value" :disabled="ro"><option value="yes">yes (like a flag switched on)</option><option value="number">a number</option><option value="word">a word</option></select></template>
      <template v-else-if="r.verb === 'add'"><span>the number</span><input type="number" step="any" v-model="r.value" placeholder="1" aria-label="How much to add (a minus number takes away)" class="cb-num" :disabled="ro"></template>
      <span v-else class="small faint">(it has no value afterwards, like a flag switched off)</span>
      <button class="btn ghost icon sm" v-if="!ro" type="button" @click="remove(r)" title="Remove this change" aria-label="Remove this change"><Icon name="x" /></button>
    </div>
    <div class="row-actions" v-if="!ro"><button class="btn sm" type="button" @click="add"><Icon name="plus" />Add a change</button><a href="#" class="small" @click.prevent="openVars('')">All variables…</a></div>
    <div class="err" v-for="e in errs" :key="e">{{ e }}</div>
  </div>`,
};

// ------------------------------------------------------------------ variables: every name used, where it changes and is looked at
const varIndex = computed(() => L.variableIndex(S.convs, S.rotations));
const varsUi = reactive({ open: false, focus: '' });
function openVars(name) { varsUi.open = true; varsUi.focus = name || ''; }
const VariablesDrawer = {
  setup() {
    const q = ref('');
    watch(() => varsUi.focus, (f) => { if (f) q.value = f; });
    const inGame = computed(() => {
      const m = S.game.memory || {}, out = {};
      for (const f of m.flags || []) out[f.name] = f.on ? true : null;
      for (const v of m.vars || []) out[v.name] = v.value;
      return out;
    });
    const list = computed(() => {
      const names = new Set([...Object.keys(varIndex.value), ...Object.keys(inGame.value)]);
      const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      return [...names].filter(n => words.every(w => n.toLowerCase().includes(w))).sort((a, b) => a.localeCompare(b))
        .map(n => ({ name: n, e: varIndex.value[n] || { set: [], used: [], kinds: [] }, game: n in inGame.value ? inGame.value[n] : undefined }));
    });
    const kindWords = (k) => (k.length ? k.map(x => (x === 'yes' ? 'yes (a flag)' : 'a ' + x)).join(' or ') : 'nothing sets it');
    const usedWords = (u) => (u.op ? (OP_WORDS[u.op] || u.op) + (['set', 'unset'].includes(u.op) ? '' : ' ' + valueWords(u.value)) : '');
    function go(x) {
      if (S.convs.some(c => c.id === x.id)) { openConversation(x.id); varsUi.open = false; }
      else if (S.rotations.some(r => r.id === x.id)) { openRotationTab(x.id); varsUi.open = false; }
    }
    return { varsUi, q, list, kindWords, usedWords, go, valueWords };
  },
  template: `<div v-if="varsUi.open"><div class="scrim" @click="varsUi.open = false"></div>
    <aside class="drawer vars-drawer" role="dialog" aria-label="Variables" @keydown.esc="varsUi.open = false">
      <div class="drawer-head"><h2>Variables <Help k="variable" /></h2><span class="spacer"></span><button class="btn ghost icon sm" @click="varsUi.open = false" title="Close" aria-label="Close"><Icon name="x" /></button></div>
      <div class="drawer-body">
        <p class="small muted">A variable is a name you make up that holds a number, a word or yes, per playthrough. Flags are variables too: on is yes, off is no value. Dialogues change them when a line is said or when they have played; lines, branches and dialogues can look at them.</p>
        <div class="searchfield"><Icon name="search" /><input type="search" v-model="q" placeholder="Find a variable…" aria-label="Find a variable"></div>
        <div class="empty" v-if="!list.length">No variables yet. Add one with “Add a change” under a line or under “When it has played”.</div>
        <div v-for="v in list" :key="v.name" class="var-item">
          <div class="var-name"><span class="id">{{ v.name }}</span><span class="small faint">holds {{ kindWords(v.e.kinds) }}</span>
            <span class="small var-game" v-if="v.game !== undefined">in the game now: {{ v.game === null ? 'no value' : valueWords(v.game) }}</span></div>
          <div class="small" v-if="v.e.set.length"><span class="muted">Changed by</span> <template v-for="(x, i) in v.e.set" :key="'s' + i">{{ i ? ', ' : '' }}<a href="#" @click.prevent="go(x)">{{ x.name }}</a> <span class="faint">({{ x.what }})</span></template></div>
          <div class="small warn-text" v-else>Nothing changes it, so it has a value only if you set it by hand in the game panel.</div>
          <div class="small" v-if="v.e.used.length"><span class="muted">Looked at by</span> <template v-for="(x, i) in v.e.used" :key="'u' + i">{{ i ? ', ' : '' }}<a href="#" @click.prevent="go(x)">{{ x.name }}</a> <span class="faint">({{ usedWords(x) }})</span></template></div>
          <div class="small faint" v-else>Nothing looks at it yet.</div>
        </div>
      </div>
    </aside></div>`,
};

// ------------------------------------------------------------------ the lines as a tree
// A path ("steps[2].branches[0].steps") to the list or step it names in a dialogue.
function atPath(obj, path) {
  for (const part of path.match(/[A-Za-z]+(\[\d+\])?/g) || []) {
    const m = /^([A-Za-z]+)(?:\[(\d+)\])?$/.exec(part);
    if (obj == null) return undefined;
    obj = obj[m[1]];
    if (m[2] !== undefined) obj = obj ? obj[+m[2]] : undefined;
  }
  return obj;
}
// The path ("steps", "steps[2].branches[0].steps", "steps[4].else.steps") of one list of lines in a dialogue, so it can be
// found again after a wait (a line written in a window; the dialogue may have been loaded again meanwhile). 'steps' when
// it is not there.
function pathOfList(conv, list) {
  const raw = Vue.toRaw(list);
  function look(steps, path) {
    if (Vue.toRaw(steps) === raw) return path;
    for (let i = 0; i < (steps || []).length; i++) {
      const s = steps[i];
      if (!isBranch(s)) continue;
      for (let j = 0; j < (s.branches || []).length; j++) {
        const r = look(s.branches[j].steps, `${path}[${i}].branches[${j}].steps`);
        if (r) return r;
      }
      if (s.else) { const r = look(s.else.steps, `${path}[${i}].else.steps`); if (r) return r; }
    }
    return '';
  }
  return look(conv?.steps, 'steps') || 'steps';
}
// whether `list` lies inside step `item` (a branch cannot be dropped into itself)
function holds(item, list) {
  if (!isBranch(item)) return false;
  const raw = Vue.toRaw(list);
  return L.waysOf(item).some(([, w]) => Vue.toRaw(w.steps) === raw || (w.steps || []).some(s => holds(s, list)));
}
// a new way starts with nothing picked: its "If …" header shows once a condition is chosen (web tool 0.7.2)
const newWay = () => ({ if: {}, label: '', steps: [] });
const hasCond = (c) => !!c && typeof c === 'object' && Object.keys(c).length > 0;
const StepList = {
  name: 'StepList',
  components: { PlayButton },
  props: { steps: Array, path: String, depth: { type: Number, default: 0 }, ctx: Object, ro: Boolean },
  setup(p) {
    const c = p.ctx;
    const pathOf = (i) => p.path + '[' + i + ']';
    const open = (s, what) => !!c.open[keyOf(s) + ':' + what];
    const toggle = (s, what, on) => { const k = keyOf(s) + ':' + what; c.open[k] = on === undefined ? !c.open[k] : on; };
    function onlyIf(s) {
      if (s.if != null) { toggle(s, 'if'); return; }
      s.if = MAIN.includes(s.speaker) ? { present: [s.speaker] } : {};
      toggle(s, 'if', true);
    }
    // inner dialogue (CONTRACT.md 6x): the plugin asks for no mouth movement
    const think = (s) => { if (s.thought) delete s.thought; else s.thought = true; };
    const noThoughts = () => { const k = gameKnown(); return !!k && !k.includes('line:thought'); };
    function dropIf(s) { delete s.if; toggle(s, 'if', false); }
    function changes(s) { if (!s.do) s.do = []; toggle(s, 'do'); }
    function dropDo(s) { delete s.do; toggle(s, 'do', false); }
    function move(i, d) { const st = p.steps, j = i + d; if (j < 0 || j >= st.length) return; st.splice(j, 0, st.splice(i, 1)[0]); }
    const remove = (i) => { if (isBranch(p.steps[i]) && L.lineSteps([p.steps[i]]).length && !confirm('Take out this branch with every line in it?')) return; p.steps.splice(i, 1); };
    // drag and drop between any lists of the tree
    function dragStart(i, e) { c.drag = { list: p.steps, index: i }; e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', 'step'); } catch (x) { /* old browsers */ } }
    function dropAt(i) {
      const d = c.drag; c.drag = null; c.over = '';
      if (!d || p.ro) return;
      const item = d.list[d.index];
      if (!item || holds(item, p.steps)) { toast('A branch cannot go inside itself.', true); return; }
      let to = i < 0 ? p.steps.length : i;
      if (Vue.toRaw(d.list) === Vue.toRaw(p.steps) && d.index < to) to--;
      d.list.splice(d.index, 1);
      p.steps.splice(to, 0, item);
    }
    const overKey = (i) => p.path + ':' + i;
    // the new way's picker stays open while its condition is filled in (Done closes it)
    function addWay(s) { const w = newWay(); s.branches.push(w); toggle(w, 'if', true); }
    function moveWay(s, j, d) { const k = j + d; if (k < 0 || k >= s.branches.length) return; s.branches.splice(k, 0, s.branches.splice(j, 1)[0]); }
    function removeWay(s, j) {
      if (s.branches[j].steps.length && !confirm('Take out this way with its lines?')) return;
      s.branches.splice(j, 1);
      if (!s.branches.length) { if (s.else) { const w = newWay(); s.branches.push(w); toggle(w, 'if', true); } }
    }
    function removeElse(s) { if (s.else.steps.length && !confirm('Take out “Otherwise” with its lines?')) return; delete s.else; }
    const wayWarn = (pth) => c.warnings.filter(w => w.field === pth || w.field === pth + '.if' || w.field.startsWith(pth + '.if.'));
    // (a line only in the expansion has its badge instead of the check's note about it, CONTRACT.md 6p)
    const lineWarn = (pth) => c.warnings.filter(w => !w.speaker && !w.expansion && (w.field === pth || w.field === pth + '.if' || w.field.startsWith(pth + '.if.') || w.field.startsWith(pth + '.do')));
    const stopOf = (pth) => c.stops[pth];
    const playing = (pth) => !!player.seq && player.seqPath === pth;
    const offPath = (pth) => !!c.path && !c.path.on.has(pth);
    const wayTaken = (pth, key) => !c.path || c.path.ways[pth] === key;
    return { S, pathOf, open, toggle, think, noThoughts, onlyIf, dropIf, changes, dropDo, move, remove, dragStart, dropAt, overKey, addWay, moveWay, removeWay, removeElse,
      wayWarn, lineWarn, stopOf, playing, offPath, wayTaken, isBranch, keyOf, hasCond, condWords, changesWords, BRIDGE_NAMES, MAIN, player, secs, lineVoice,
      recWho: (s) => whoName(whoKey(p.ctx.recOf(s)) || s.speaker) };
  },
  template: `<div class="steps" :class="{nested: depth > 0}">
    <template v-for="(s, i) in steps" :key="keyOf(s)">
      <div v-if="!isBranch(s)" class="step" :class="{now: playing(pathOf(i)), 'drag-over': ctx.over === overKey(i), ro, offpath: offPath(pathOf(i)), cond: s.if != null}"
           :draggable="!ro && !ctx.editing" @dragstart.stop="dragStart(i, $event)" @dragover.prevent.stop="!ro && (ctx.over = overKey(i))" @dragleave="ctx.over = ''" @drop.prevent.stop="dropAt(i)" @dragend="ctx.drag = null; ctx.over = ''">
        <div class="num" title="Drag to move it, also into or out of a branch"><Icon name="grip" />{{ i + 1 }}</div>
        <template v-if="s.soundFormat">
          <button class="btn icon play sm" :class="{on: player.id === 'rec:' + ctx.recOf(s)?.id && !player.seq}" :disabled="!ctx.recOf(s) || ctx.recOf(s).noSound" @click.stop="ctx.playRec(ctx.recOf(s))" :title="ctx.recOf(s)?.noSound ? 'No voice yet' : 'Listen'" :aria-label="ctx.recOf(s)?.noSound ? 'No voice yet' : 'Listen'"><Icon :name="player.id === 'rec:' + ctx.recOf(s)?.id && !player.seq ? 'stop' : 'play'" /></button>
          <span class="recspeaker" :data-who="s.speaker" :title="'This custom line is said by ' + recWho(s) + '; change that on the Packs tab'">{{ recWho(s) }}</span>
          <div class="linebox" @click="ctx.pick(steps, i)" title="Click to choose another line">
            <LineText :rec="ctx.recOf(s)" :ro="ro" :also="ctx.alsoIn ? ctx.alsoIn(ctx.recOf(s)) : []" @rewrite="w => ctx.writeLine(path, i, w ? { text: w } : null)" :empty="ctx.recOf(s) ? '(no caption written)' : S.recReady ? '(deleted line)' : 'Loading…'" />
            <div class="small"><span class="chip custom">Custom</span> <span class="faint">{{ ctx.recOf(s)?.name }}<template v-if="ctx.recOf(s)"> · {{ ctx.recOf(s).packName }}</template></span>
              <a href="#" class="novoice" v-if="ctx.recOf(s) && !ctx.recOf(s).readOnly" @click.stop.prevent="ctx.voiceFor(ctx.recOf(s))" :title="ctx.recOf(s).noSound ? 'Make the voice of this line with ElevenLabs' : 'Make another voice for this line'"><Icon name="wave" />{{ ctx.recOf(s).noSound ? 'Make its voice…' : 'Voice…' }}</a></div>
            <div class="linethought" v-if="s.thought"><Icon name="thought" />Said as a thought<span class="faint" v-if="noThoughts()"> (the plugin last seen in your game says it aloud: update it)</span></div>
            <div class="lineif" v-if="s.if != null" @click.stop="toggle(s, 'if')" title="Change when this line plays"><Icon name="funnel" />Only if {{ condWords(s.if) }}</div>
            <div class="linedo" v-if="s.do && s.do.length" @click.stop="toggle(s, 'do')" title="Change what this line changes"><Icon name="variable" />When said, it {{ changesWords(s.do) }}</div>
            <div class="warn" v-if="ctx.stepWarn(s)">{{ ctx.stepWarn(s) }}</div>
            <div class="warn stopwarn" v-if="stopOf(pathOf(i))"><Icon name="alert" />{{ stopOf(pathOf(i)).message }} <a href="#" v-if="!ro && !stopOf(pathOf(i)).never" @click.stop.prevent="onlyIf(s)">Play it only if {{ BRIDGE_NAMES[s.speaker] }} is with you</a></div>
            <div class="warn" v-for="w in lineWarn(pathOf(i))" :key="w.message">{{ w.message }}</div>
            <div class="err" v-if="ctx.err(pathOf(i) + '.lineKey') || ctx.err(pathOf(i) + '.speaker')">{{ ctx.err(pathOf(i) + '.lineKey') || ctx.err(pathOf(i) + '.speaker') }}</div>
          </div>
        </template>
        <template v-else>
          <PlayButton :line="ctx.line(s)" small />
          <span class="spk" :data-who="s.speaker"><select v-model="s.speaker" :disabled="ro" :aria-label="'Who says line ' + (i + 1)">
            <option v-for="n in MAIN" :key="n" :value="n">{{ BRIDGE_NAMES[n] }}</option>
            <option value="controlled">Whoever you control</option>
            <option v-if="s.speaker === 'heard' || !ctx.line(s)?.bridge" value="heard">{{ lineVoice(ctx.line(s)) }}</option>
          </select></span>
          <div class="linebox" @click="ctx.pick(steps, i)" title="Click to choose another line">
            <div>{{ ctx.line(s)?.text || (ctx.line(s) ? '(no subtitle)' : s.lineKey) }}</div>
            <div class="small"><span class="faint">{{ ctx.line(s)?.speaker }}</span> <span class="id" @click.stop="ctx.copy(s.lineKey)" title="Copy the line id">{{ s.lineKey }}</span> <ExpBadge v-if="ctx.expansion && ctx.expansion(s)" /></div>
            <div class="linethought" v-if="s.thought"><Icon name="thought" />Said as a thought<span class="faint" v-if="noThoughts()"> (the plugin last seen in your game says it aloud: update it)</span></div>
            <div class="lineif" v-if="s.if != null" @click.stop="toggle(s, 'if')" title="Change when this line plays"><Icon name="funnel" />Only if {{ condWords(s.if) }}</div>
            <div class="linedo" v-if="s.do && s.do.length" @click.stop="toggle(s, 'do')" title="Change what this line changes"><Icon name="variable" />When said, it {{ changesWords(s.do) }}</div>
            <div class="warn" v-if="ctx.stepWarn(s)">{{ ctx.stepWarn(s) }}</div>
            <div class="warn stopwarn" v-if="stopOf(pathOf(i))"><Icon name="alert" />{{ stopOf(pathOf(i)).message }} <a href="#" v-if="!ro && !stopOf(pathOf(i)).never" @click.stop.prevent="onlyIf(s)">Play it only if {{ BRIDGE_NAMES[s.speaker] }} is with you</a></div>
            <div class="warn" v-for="w in lineWarn(pathOf(i))" :key="w.message">{{ w.message }}</div>
            <div class="err" v-if="ctx.err(pathOf(i) + '.lineKey') || ctx.err(pathOf(i) + '.speaker')">{{ ctx.err(pathOf(i) + '.lineKey') || ctx.err(pathOf(i) + '.speaker') }}</div>
          </div>
        </template>
        <div class="pause" title="The silence before this line starts"><span>wait</span><input v-keep type="number" min="0" step="0.1" :disabled="ro" :value="(s.pauseBeforeMs / 1000)" @change="s.pauseBeforeMs = Math.max(0, Math.round(Number($event.target.value || 0) * 1000))" :aria-label="'Wait before line ' + (i + 1) + ' in seconds'"><span>s first</span></div>
        <div class="tools" v-if="!ro">
          <button class="btn ghost icon sm" :class="{on: s.if != null}" @click="onlyIf(s)" :title="s.if != null ? 'When this line plays (change or turn off)' : 'Only if…: let this line play only when something holds; it is skipped otherwise'" :aria-label="s.if != null ? 'When this line plays' : 'Only if…'"><Icon name="funnel" /></button>
          <button class="btn ghost icon sm" :class="{on: s.do && s.do.length}" @click="changes(s)" title="When this line is said: change a variable" aria-label="When this line is said: change a variable"><Icon name="variable" /></button>
          <button class="btn ghost icon sm" :class="{on: s.thought}" :aria-pressed="!!s.thought" @click="think(s)" :title="s.thought ? 'Said as a thought. Click to say it aloud' : 'Say it as a thought: the mouth does not move (experimental)'" aria-label="Say it as a thought"><Icon name="thought" /></button>
          <button class="btn ghost icon sm mv" @click="move(i, -1)" :disabled="i === 0" title="Move up" aria-label="Move up"><Icon name="arrow-up" /></button>
          <button class="btn ghost icon sm mv" @click="move(i, 1)" :disabled="i === steps.length - 1" title="Move down" aria-label="Move down"><Icon name="arrow-down" /></button>
          <button class="btn ghost icon sm danger" @click="remove(i)" title="Take this line out" aria-label="Take this line out"><Icon name="trash" /></button>
        </div>
        <div class="tools" v-else></div>
      </div>
      <div v-if="!isBranch(s) && s.if != null && open(s, 'if')" class="step-more">
        <div class="step-more-head"><Icon name="funnel" /><b>Line {{ i + 1 }} plays only if…</b><span class="small faint">otherwise it is skipped and the dialogue goes on (also when {{ BRIDGE_NAMES[s.speaker] === 'Whoever you control' ? 'its speaker' : BRIDGE_NAMES[s.speaker] }} isn't with you)</span></div>
        <CondBuilder v-model="s.if" :prefix="pathOf(i) + '.if'" :errors="ctx.errors" :owner="ctx.owner" :ro="ro" />
        <div class="row-actions" v-if="!ro"><button class="btn ghost sm" @click="dropIf(s)"><Icon name="x" />Turn “Only if…” off: it always plays</button><span class="spacer"></span><button class="btn sm" @click="toggle(s, 'if', false)">Done</button></div>
      </div>
      <div v-if="!isBranch(s) && s.do && open(s, 'do')" class="step-more">
        <div class="step-more-head"><Icon name="variable" /><b>When line {{ i + 1 }} is said</b><span class="small faint">these variables change, once the line has been said</span></div>
        <ChangeList v-model="s.do" :prefix="pathOf(i) + '.do'" :errors="ctx.errors" :ro="ro" empty="Nothing changes when this line is said." />
        <div class="row-actions" v-if="!ro"><button class="btn ghost sm" @click="dropDo(s)"><Icon name="x" />Change nothing</button><span class="spacer"></span><button class="btn sm" @click="toggle(s, 'do', false)">Done</button></div>
      </div>
      <div v-if="isBranch(s)" class="branch" :class="{'drag-over': ctx.over === overKey(i)}">
        <div class="branch-head" :draggable="!ro" @dragstart.stop="dragStart(i, $event)" @dragover.prevent.stop="!ro && (ctx.over = overKey(i))" @dragleave="ctx.over = ''" @drop.prevent.stop="dropAt(i)" @dragend="ctx.drag = null; ctx.over = ''">
          <div class="num" title="Drag to move the whole branch"><Icon name="grip" />{{ i + 1 }}</div>
          <Icon name="branch" />
          <span class="branch-title">Branch: {{ s.else ? 'one of these ways plays' : (s.ifNone === 'continue' ? 'one of these ways plays, or none' : 'one of these ways plays, or the dialogue ends here') }}</span>
          <span class="spacer"></span>
          <div class="tools" v-if="!ro">
            <button class="btn ghost icon sm" @click="move(i, -1)" :disabled="i === 0" title="Move the branch up" aria-label="Move the branch up"><Icon name="arrow-up" /></button>
            <button class="btn ghost icon sm" @click="move(i, 1)" :disabled="i === steps.length - 1" title="Move the branch down" aria-label="Move the branch down"><Icon name="arrow-down" /></button>
            <button class="btn ghost icon sm danger" @click="remove(i)" title="Take out this branch" aria-label="Take out this branch"><Icon name="trash" /></button>
          </div>
        </div>
        <div class="err" v-if="ctx.err(pathOf(i) + '.branches') || ctx.err(pathOf(i))">{{ ctx.err(pathOf(i) + '.branches') || ctx.err(pathOf(i)) }}</div>
        <div class="lanes" :style="{'--ways': s.branches.length + (s.else ? 1 : 0)}">
          <div v-for="(w, j) in s.branches" :key="keyOf(w)" class="lane" :class="{dim: !wayTaken(pathOf(i), 'branches[' + j + ']')}">
            <div class="lane-head">
              <template v-if="hasCond(w.if)">
                <span class="eyebrow">{{ j === 0 ? 'If' : 'Otherwise, if' }}</span>
                <button type="button" class="lane-cond" @click="toggle(w, 'if')" :aria-expanded="open(w, 'if')" :title="ro ? condWords(w.if) : 'Change when this way is taken'"><span>{{ w.label ? w.label + ': ' : '' }}{{ condWords(w.if) }}</span><Icon name="funnel" /></button>
              </template>
              <span class="lane-cond static" v-else>{{ ro ? 'No condition picked yet' : 'Pick when these lines play:' }}</span>
              <span class="lane-tools" v-if="!ro">
                <button class="btn ghost icon sm" @click="moveWay(s, j, -1)" :disabled="j === 0" title="Check this way earlier" aria-label="Check this way earlier"><Icon name="chevron-left" /></button>
                <button class="btn ghost icon sm" @click="moveWay(s, j, 1)" :disabled="j === s.branches.length - 1" title="Check this way later" aria-label="Check this way later"><Icon name="chevron-right" /></button>
                <button class="btn ghost icon sm danger" @click="removeWay(s, j)" title="Take out this way" aria-label="Take out this way"><Icon name="trash" /></button>
              </span>
            </div>
            <div class="lane-builder" v-if="open(w, 'if') || (!ro && !hasCond(w.if))">
              <CondBuilder v-model="w.if" :prefix="pathOf(i) + '.branches[' + j + '].if'" :errors="ctx.errors" :owner="ctx.owner" :ro="ro" />
              <label class="field" v-if="hasCond(w.if)"><span>A name for this way (optional)</span><input type="text" v-model="w.label" maxlength="80" :placeholder="condWords(w.if)" :disabled="ro"></label>
              <div class="row-actions" v-if="hasCond(w.if)"><span class="spacer"></span><button class="btn sm" @click="toggle(w, 'if', false)">Done</button></div>
            </div>
            <div class="warn" v-for="m in wayWarn(pathOf(i) + '.branches[' + j + ']')" :key="m.message">{{ m.message }}</div>
            <StepList :steps="w.steps" :path="pathOf(i) + '.branches[' + j + '].steps'" :depth="depth + 1" :ctx="ctx" :ro="ro" />
          </div>
          <div class="lane else" v-if="s.else" :class="{dim: !wayTaken(pathOf(i), 'else')}">
            <div class="lane-head">
              <span class="eyebrow">Otherwise</span>
              <span class="lane-cond static">{{ s.else.label ? s.else.label + ': ' : '' }}when none of the ways before it holds</span>
              <span class="lane-tools" v-if="!ro"><button class="btn ghost icon sm danger" @click="removeElse(s)" title="Take out “Otherwise”" aria-label="Take out “Otherwise”"><Icon name="trash" /></button></span>
            </div>
            <div class="warn" v-for="m in wayWarn(pathOf(i) + '.else')" :key="m.message">{{ m.message }}</div>
            <StepList :steps="s.else.steps" :path="pathOf(i) + '.else.steps'" :depth="depth + 1" :ctx="ctx" :ro="ro" />
          </div>
        </div>
        <div class="branch-foot">
          <div class="row-actions" v-if="!ro">
            <button class="btn sm" @click="addWay(s)"><Icon name="plus" />Add another way</button>
            <button class="btn sm" v-if="!s.else" @click="s.else = { label: '', steps: [] }"><Icon name="plus" />Add “Otherwise”</button>
            <label class="ifnone" v-if="!s.else"><span>If none of these:</span><select v-model="s.ifNone" aria-label="If none of these ways holds"><option value="stop">stop the dialogue</option><option value="continue">carry on</option></select></label>
          </div>
          <div class="join"><Icon name="arrow-down" />{{ s.else || s.ifNone === 'continue' ? 'then the dialogue continues' : 'then the dialogue continues (if none of the ways holds, it ends here)' }}</div>
        </div>
      </div>
    </template>
    <div class="step-add" v-if="!ro && (depth > 0 || ctx.drag)" :class="{'drag-over': ctx.over === overKey(-1), top: depth === 0}" @dragover.prevent.stop="ctx.over = overKey(-1)" @dragleave="ctx.over = ''" @drop.prevent.stop="dropAt(-1)">
      <span class="small faint" v-if="depth === 0">Drop here to put it at the end.</span>
      <span class="small faint" v-else-if="!steps.length">No lines here yet: when this way is taken, nothing is said here.</span>
      <span class="row-actions" v-if="depth > 0">
        <button class="btn sm" @click="ctx.pick(steps, -1)"><Icon name="plus" />Add a line</button>
        <button class="btn sm" @click="ctx.writeLine(path)" title="A new custom line in this dialogue's pack"><Icon name="pencil" />Write a line</button>
        <button class="btn sm" @click="ctx.addBranch(steps)" v-if="depth < 7"><Icon name="branch" />Add a branch</button>
      </span>
    </div>
  </div>`,
};

// ------------------------------------------------------------------ "Listen as if…": the way a dialogue takes
const ListenAs = {
  props: { conv: Object, sit: Object, path: Object },
  setup(p) {
    const names = computed(() => {
      const idx = L.variableIndex([p.conv], []);
      return Object.keys(idx).filter(n => idx[n].used.length).sort();
    });
    const playsOthers = computed(() => {
      const out = new Set();
      L.walkSteps(p.conv.steps, (s) => {
        const look = (c) => { if (!c || typeof c !== 'object') return; if (c.played && c.played !== 'this') out.add(c.played); (c.all || c.any || []).forEach(look); if (c.not) look(c.not); };
        if (isBranch(s)) (s.branches || []).forEach(w => look(w.if)); else look(s.if);
      });
      return [...out];
    });
    const usesPlayed = computed(() => JSON.stringify(p.conv.steps || []).includes('"played":"this"'));
    function toggleWho(n) { const i = p.sit.with.indexOf(n); if (i < 0) p.sit.with.push(n); else p.sit.with.splice(i, 1); }
    const heard = computed(() => {
      const n = p.path.lines.length;
      let s = n ? `You hear ${plural(n, 'line')}` : 'You hear nothing';
      // the way each branch takes, by its name or its condition in words
      const took = p.path.ways.filter(w => w.key).map(w => { const b = L.stepAt(p.conv, w.path)?.step; return b ? wayWords(b, w.key) : ''; }).filter(Boolean);
      if (took.length) s += ', taking ' + andList(took);
      if (p.path.skipped.length) s += `; ${plural(p.path.skipped.length, 'line is', 'lines are')} skipped`;
      if (p.path.end) s += `; it ends early: ${p.path.end.why}`;
      return s + '.';
    });
    return { MAIN, BRIDGE_NAMES, names, playsOthers, usesPlayed, toggleWho, heard, convNameOf };
  },
  template: `<div class="listen-as">
    <div class="la-row"><span class="lbl">Listen as if</span>
      <span class="row-actions"><label class="check" v-for="n in MAIN" :key="n"><input type="checkbox" :checked="sit.with.includes(n) || sit.as === n" :disabled="sit.as === n" @change="toggleWho(n)"> {{ BRIDGE_NAMES[n] }}</label><span class="small faint">{{ sit.with.length > 1 ? 'are' : 'is' }} with you</span></span>
      <label class="la-as"><span>playing as</span><select v-model="sit.as" aria-label="Playing as"><option v-for="n in MAIN" :key="n" :value="n">{{ BRIDGE_NAMES[n] }}</option></select></label>
      <label class="la-num" v-if="usesPlayed"><span>it played</span><input type="number" min="0" step="1" v-model.number="sit.played" aria-label="Times it played before"><span>times before</span></label>
    </div>
    <div class="la-row" v-if="names.length || playsOthers.length">
      <label class="la-var" v-for="n in names" :key="n"><span class="id">{{ n }}</span><input v-keep type="text" :value="sit.vars[n] === undefined ? '' : (sit.vars[n] === true ? 'yes' : sit.vars[n])" @change="sit.setVar(n, $event.target.value)" placeholder="no value" :aria-label="'Value of ' + n"></label>
      <label class="la-var" v-for="id in playsOthers" :key="id"><span>“{{ convNameOf(id) }}” played</span><input v-keep type="number" min="0" :value="sit.playedOther[id] || 0" @change="sit.playedOther[id] = Number($event.target.value) || 0" :aria-label="'Times ' + convNameOf(id) + ' played'"><span>times</span></label>
    </div>
    <div class="la-row"><label class="la-as"><span>Everything else (story, places, weather…)</span><select v-model="sit.other" aria-label="Everything else"><option :value="true">holds</option><option :value="false">does not hold</option></select></label>
      <label class="check la-show"><input type="checkbox" v-model="sit.show"> Show which lines are heard</label></div>
    <div class="plain la-says">{{ heard }}</div>
  </div>`,
};

// ------------------------------------------------------------------ "With the player": who speaks lines that always play
const SpeakerChecksLocked = {
  props: { modelValue: Array, locked: Array },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    function toggle(n) { const v = new Set(p.modelValue || []); v.has(n) ? v.delete(n) : v.add(n); emit('update:modelValue', MAIN.filter(x => v.has(x))); }
    return { MAIN, BRIDGE_NAMES, toggle };
  },
  template: `<span class="row-actions spk-locked"><label class="check" v-for="n in MAIN" :key="n" :class="{locked: (locked || []).includes(n)}"
      :title="(locked || []).includes(n) ? BRIDGE_NAMES[n] + ' speaks a line that always plays, so the dialogue starts by itself only with ' + BRIDGE_NAMES[n] + ' there. Give those lines an “Only if…”, or put them in a branch, to make them optional.' : ''">
      <input type="checkbox" :checked="(modelValue || []).includes(n) || (locked || []).includes(n)" :disabled="(locked || []).includes(n)" @change="toggle(n)"> {{ BRIDGE_NAMES[n] }}<span class="small faint" v-if="(locked || []).includes(n)"> (speaks in this dialogue)</span></label></span>`,
};
