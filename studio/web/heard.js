/* The start "When someone says something" (CONTRACT.md 6s): the pickers for who speaks and for exact lines, the list of what
   people just said in the running game, and the words for all of it. Whoever the dialogue answers (speaker "heard") can speak
   in it too: with game lines, and with custom lines written for a person the owner added by name ("heard:Alustin"). Loaded after app.js; the parts are registered in tour.js. */
'use strict';
// Who a custom line can be written for: the three, and the people added by name (Character voices, or named by a line).
// One word for each: "Kliff", "heard:Alustin" (recordings.speaker_key).
const whoKey = (r) => (!r ? '' : r.person ? 'heard:' + r.person : r.speaker);
const whoName = (k) => BRIDGE_NAMES[k] || (String(k || '').startsWith('heard:') ? k.slice(6) : k || '');
const people = computed(() => [...new Set(Object.keys(V.st?.characters || {}).concat(S.recordings.map(whoKey)))]
  .filter(k => k.startsWith('heard:')).sort((a, b) => whoName(a).localeCompare(whoName(b))));
const sayers = () => MAIN.concat(people.value);
// whose voice a game line is in, for the one in the game who says it
const lineVoice = (l) => (l && !l.bridge && l.speaker) || BRIDGE_NAMES.heard;
const heardDef = () => trigDefOf('line_heard')?.fields.find(f => f.name === 'remarks');
const remarkName = (v) => heardDef()?.options.find(o => o.value === v)?.label || v;
const voiceName = (v) => (S.meta?.speakers || []).find(s => s.voice === v)?.label || v;
const heardStart = (t) => t?.kind === 'line_heard' || (t?.kind === 'in_cutscene' && !!t.after);
// Does a dialogue answer something said: by its own starts, or as a member of such a rotation?
const answersHeard = (c) => !!c && (CDBLogic.convTriggers(c).some(heardStart) || rotationsOf(c).some(r => heardStart(r.trigger)));
// Who says a game line put into a dialogue: its character, else (someone in the game) whoever the dialogue answers, where there is one
const sayerOf = (line, c) => line.bridge || (answersHeard(c) ? 'heard' : 'controlled');

// the words of exact lines, by their ids (asked for once, many at a time)
const HEARD_LINES = reactive({});
let heardAsk = null;
function heardLine(key) {
  if (!(key in HEARD_LINES)) {
    HEARD_LINES[key] = undefined;
    if (!heardAsk) heardAsk = setTimeout(async () => {
      heardAsk = null;
      const keys = Object.keys(HEARD_LINES).filter(k => HEARD_LINES[k] === undefined).slice(0, 400);
      try {
        const d = await api('POST', '/api/resolve', { items: keys.map(k => ({ key: k, any: true })) });
        keys.forEach((k, i) => { HEARD_LINES[k] = d.items[i] || null; });
      } catch (e) { for (const k of keys) delete HEARD_LINES[k]; }
    }, 20);
  }
  return HEARD_LINES[key];
}
const heardText = (k) => { const l = heardLine(k); return l ? l.text || k : k; };
const few = (a) => orList(a.length > 3 ? a.slice(0, 2).concat(`${a.length - 2} more`) : a);

// "when an Adult soldier 1 (man) shouts…": the start in words (the lists, the sentence under a dialogue, rotations)
function heardPhrase(t) {
  const what = few((t.lines || []).map(k => `“${heardText(k)}”`).concat((t.remarks || []).map(v => remarkName(v).toLowerCase())));
  const by = few((t.characters || []).map(c => c.name || 'character ' + c.id).concat((t.voices || []).map(voiceName)));
  return `when ${by || 'someone'} says something` + (what ? ': ' + what : '') + (t.maxDistance ? ` (within ${t.maxDistance} m)` : '') +
    (t.stopLine ? ', in place of it' : '');
}

// Can this start go off at all? What was said and who said it must both fit, and most named characters have no line of the
// ordinary types (a boss's lines in a fight are story lines). The server counts: {types: {type: lines the voices picked have},
// never: why it can never go off, or ''}. Asked once per choice; the counts of the voices stay while the types change.
const HEARD_FIT = reactive({}), HEARD_TYPES = reactive({});
const byVoices = (t) => heardStart(t) && t.voices?.length > 0 && !t.characters?.length;
function heardFit(t) {
  if (!byVoices(t)) return null;
  const key = JSON.stringify([t.voices, t.remarks || [], t.lines || []]), who = JSON.stringify(t.voices);
  if (!(key in HEARD_FIT)) {
    HEARD_FIT[key] = null;
    const trigger = { kind: 'line_heard', voices: [...t.voices], remarks: [...(t.remarks || [])], lines: [...(t.lines || [])] };
    api('POST', '/api/heard-fit', { trigger }).then(d => { HEARD_TYPES[who] = d.types; HEARD_FIT[key] = d; }, () => { setTimeout(() => { delete HEARD_FIT[key]; }, 5000); });
  }
  return HEARD_FIT[key];
}
// {type: how many of these lines the voices picked have}, or null when nobody is picked or it is not known
function heardTypes(t) { heardFit(t); return (byVoices(t) && HEARD_TYPES[JSON.stringify(t.voices)]) || null; }
// a type that the plugin in the running game cannot tell yet
const typeTooNew = (o) => !!(o?.needs && S.game.connected && !supports(o.needs));

// Pick from a list by typing: the chips of what is picked, a box, and the matches under it. `find(words)` gives the matches
// ([{id, name, sub}], or a promise of them).
const PickList = {
  props: { picked: Array, find: Function, placeholder: String, none: String, label: String },
  emits: ['add', 'remove'],
  setup(p, { emit }) {
    const q = ref(''), open = ref(false), sel = ref(0), items = ref([]), busy = ref(false), root = ref(null), box = ref(null), err = ref('');
    let n = 0, timer = null;
    async function look() {
      const mine = ++n; busy.value = true; err.value = '';
      try { const r = await p.find(q.value.trim()); if (mine === n) { items.value = r; sel.value = 0; } }
      catch (e) { if (mine === n) { items.value = []; err.value = e.message; } }
      if (mine === n) busy.value = false;
    }
    watch(q, () => { clearTimeout(timer); timer = setTimeout(look, 120); });
    onBeforeUnmount(() => { clearTimeout(timer); n++; });
    const has = (x) => (p.picked || []).some(y => y.id === x.id);
    function add(x, mouse) {
      if (!x || has(x)) return;
      emit('add', x); q.value = '';
      if (mouse) open.value = false;       // as KeyPicker: the open list would cover the field below
    }
    const show = () => { if (!open.value) { open.value = true; look(); } };
    const blur = () => setTimeout(() => { if (!root.value?.contains(document.activeElement)) open.value = false; }, 160);
    function key(e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); show(); sel.value = Math.min(items.value.length - 1, sel.value + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel.value = Math.max(0, sel.value - 1); }
      else if (e.key === 'Enter') { e.preventDefault(); if (open.value && !busy.value) add(items.value[sel.value]); }
      else if (e.key === 'Escape') { if (open.value) { open.value = false; e.stopPropagation(); } }
      else if (e.key === 'Backspace' && !q.value && p.picked?.length) emit('remove', p.picked[p.picked.length - 1]);
      else show();
      nextTick(() => root.value?.querySelector('.kp-item.sel')?.scrollIntoView({ block: 'nearest' }));
    }
    return { q, open, sel, items, busy, root, box, err, has, add, show, blur, key, focus: () => { box.value?.focus(); show(); } };
  },
  template: `<div class="kp" ref="root"><div class="kp-anchor">
    <div class="kp-box" @click="focus">
      <span v-for="x in picked" :key="x.id" class="kchip" :title="x.sub"><b>{{ x.name }}</b><small v-if="x.sub">{{ x.sub }}</small>
        <button type="button" class="x" @click.stop="$emit('remove', x)" :aria-label="'Remove ' + x.name" title="Remove"><Icon name="x" /></button></span>
      <input ref="box" v-model="q" :placeholder="picked && picked.length ? 'Add another…' : placeholder" :aria-label="label" @focus="show" @blur="blur" @keydown="key">
    </div>
    <div class="kp-drop" v-if="open" @mousedown.prevent>
      <div class="kp-msg" v-if="err">{{ err }}</div>
      <div class="kp-msg" v-else-if="!items.length">{{ busy ? 'Looking…' : none }}</div>
      <div v-for="(x, i) in items" :key="x.id" class="kp-item" :class="{sel: i === sel, picked: has(x)}" @mousedown.prevent="add(x, true)" @mouseenter="sel = i"><div class="kp-name">{{ x.name }}</div><div class="kp-desc">{{ x.sub }}</div></div>
    </div>
  </div></div>`,
};

// Who says it: voices of the game, and the characters picked from what was just heard (`characters`)
const VoicesPicker = {
  components: { PickList },
  props: { modelValue: Array, characters: Array },
  emits: ['update:modelValue', 'update:characters'],
  setup(p, { emit }) {
    const picked = computed(() => (p.characters || []).map(c => ({ id: 'c' + c.id, name: c.name || 'Character ' + c.id, sub: 'this kind of character', c }))
      .concat((p.modelValue || []).map(v => ({ id: v, name: voiceName(v), sub: 'voice' }))));
    function find(q) {
      const words = q.toLowerCase().split(/\s+/).filter(Boolean);
      return (S.meta?.speakers || []).filter(s => s.voice && words.every(w => (s.label + ' ' + s.voice).toLowerCase().includes(w)))
        .slice(0, 80).map(s => ({ id: s.voice, name: s.label, sub: s.lines.toLocaleString() + ' lines' }));
    }
    function remove(x) {
      if (x.c) emit('update:characters', p.characters.filter(c => c.id !== x.c.id));
      else emit('update:modelValue', p.modelValue.filter(v => v !== x.id));
    }
    return { picked, find, remove, add: (x) => emit('update:modelValue', (p.modelValue || []).concat(x.id)) };
  },
  template: `<PickList :picked="picked" :find="find" label="Who says it" placeholder="Search voices: soldier, bandit, a name…" none="No voice has these words in its name." @add="add" @remove="remove" />`,
};

const HeardLinesPicker = {
  components: { PickList },
  props: { modelValue: Array },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const picked = computed(() => (p.modelValue || []).map(k => ({ id: k, name: heardText(k), sub: heardLine(k)?.speaker || '' })));
    async function find(q) {
      if (!q) return [];
      const d = await get('/api/lines?' + qs({ q, limit: 100 }));
      const said = d.items.filter(l => !l.custom);          // your own lines never start anything
      for (const l of said) HEARD_LINES[l.key] = l;
      return said.map(l => ({ id: l.key, name: l.text || l.key, sub: l.speaker + (l.category ? ' · ' + l.category : '') }));
    }
    return { picked, find, add: (x) => emit('update:modelValue', (p.modelValue || []).concat(x.id)), remove: (x) => emit('update:modelValue', p.modelValue.filter(k => k !== x.id)) };
  },
  template: `<PickList :picked="picked" :find="find" label="Exact lines" placeholder="Search by the words said, and who says them…" none="Type some of the words. Lines of cutscenes are here too: your dialogue then plays once the cutscene is over." @add="add" @remove="remove" />`,
};

// Who says it: the three, the people added, and "Add someone…". With a `placeholder` it only picks ("Use for…") and shows
// that again; `suggest`: the name to start from when someone is added here.
const WhoSelect = {
  props: { modelValue: String, label: String, disabled: Boolean, placeholder: String, suggest: String },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const el = ref(null);
    onMounted(() => { if (!V.st) vStatus(); });
    const shown = computed({
      get: () => p.modelValue || '',
      set: (v) => {
        if (v === '__add') S.addPerson = { name: p.suggest || '', onDone: (k) => emit('update:modelValue', k) };
        else if (v) emit('update:modelValue', v);
        nextTick(() => { if (el.value) el.value.value = p.modelValue || ''; });
      } });
    const list = computed(() => { const a = sayers(); return !p.modelValue || a.includes(p.modelValue) ? a : a.concat(p.modelValue); });
    return { el, shown, list, whoName };
  },
  template: `<span class="spk" :class="{plain: placeholder}" :data-who="modelValue"><select ref="el" v-model="shown" :disabled="disabled" :aria-label="label">
    <option v-if="placeholder" value="">{{ placeholder }}</option><option v-for="k in list" :key="k" :value="k">{{ whoName(k) }}</option><option value="__add">Add someone…</option></select></span>`,
};

// "Add someone…" (S.addPerson: {name, onDone(key)}): any name, or one of the game's own voices, or someone just heard.
const AddPerson = {
  setup() {
    const a = reactive({ name: S.addPerson?.name || '', busy: false, err: '' }), box = ref(null);
    onMounted(() => { if (!V.st) vStatus(); nextTick(() => { box.value?.focus(); box.value?.select(); }); });
    const clean = (n) => n.replace(/\s+/g, ' ').trim();
    const ideas = computed(() => {
      const words = clean(a.name).toLowerCase().split(' ').filter(Boolean), seen = new Set(), out = [];
      const put = (name, sub) => {
        const k = clean(name || '').toLowerCase();
        if (!k || k.length > 60 || seen.has(k) || !words.every(w => k.includes(w))) return;
        seen.add(k); out.push({ name: clean(name), sub });
      };
      for (const h of S.game.connected && Array.isArray(S.game.heard) ? S.game.heard : []) put(h.name, 'just heard in your game');
      for (const s of S.meta?.speakers || []) if (s.voice && !s.bridge) put(s.label, s.lines.toLocaleString() + ' lines in the game');
      return out.slice(0, 40);
    });
    async function add(given = '') {
      const name = clean(given || a.name); if (!name || a.busy) return;
      const job = S.addPerson, before = sayers().find(k => whoName(k).toLowerCase() === name.toLowerCase());
      let key = before;
      if (!key) {
        a.busy = true; a.err = '';
        key = 'heard:' + name;
        try { const d = await api('PUT', '/api/voice/characters', { [key]: {} }); if (V.st) V.st.characters = d.characters; }
        catch (e) { a.err = e.message; a.busy = false; return; }
      }
      S.addPerson = null;
      if (job?.onDone) job.onDone(key); else toast(before ? `“${whoName(key)}” is on the list already.` : `“${whoName(key)}” is on the list. Pick their voice.`);
    }
    return { S, a, box, ideas, add };
  },
  template: `<div class="scrim addperson-scrim" @click="S.addPerson = null"></div>
  <div class="modal dialog addperson" role="dialog" aria-label="Add someone" @keydown.esc.stop="S.addPerson = null">
    <header><b>Add someone</b><span class="spacer"></span><button class="btn ghost icon" @click="S.addPerson = null" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body">
      <p class="small muted">Type any name, or pick someone from the game. They get a voice of their own under Character voices. In the game their lines are said by whoever the dialogue answers, so use them in a dialogue that starts when someone says something.</p>
      <label class="field"><span>Name</span><input ref="box" type="text" v-model="a.name" maxlength="60" placeholder="Alustin, Righteous Inquisitor…" @keydown.enter.prevent="add()"></label>
      <div class="ap-list" v-if="ideas.length"><button type="button" v-for="x in ideas" :key="x.name" class="ap-row" :disabled="a.busy" @click="add(x.name)"><b class="ellip">{{ x.name }}</b><span class="small faint">{{ x.sub }}</span></button></div>
      <div class="err" v-if="a.err">{{ a.err }}</div>
      <div class="row-actions"><span class="spacer"></span><button type="button" class="btn primary" :disabled="a.busy || !a.name.trim()" @click="add()"><Icon name="plus" />Add</button></div>
    </div>
  </div>`,
};

// What people just said in the running game, to pick from: this very line, anything this kind of character says, or this
// type of remark. `t`: the start it goes into.
const JustHeard = {
  props: { t: Object, off: Boolean },
  setup(p) {
    const list = computed(() => (S.game.connected && Array.isArray(S.game.heard) ? S.game.heard : []).filter(h => h.text || h.key));
    const put = (name, v, same) => { const a = p.t[name] || []; if (!a.some(same)) p.t[name] = a.concat([v]); };
    const line = (h) => { put('lines', h.key, x => x === h.key); };
    // (in a scene the game does not say which kind of character speaks: there the voice tells who it is)
    const byKind = (h) => h.character && h.remark;
    const person = (h) => { if (byKind(h)) put('characters', { id: h.character, name: h.name || '' }, x => x.id === h.character); else put('voices', h.voice, x => x === h.voice); };
    const type = (h) => { put('remarks', h.remarkType, x => x === h.remarkType); };
    const hasLine = (h) => (p.t.lines || []).includes(h.key);
    const hasPerson = (h) => (byKind(h) ? (p.t.characters || []).some(x => x.id === h.character) : (p.t.voices || []).includes(h.voice));
    const hasType = (h) => (p.t.remarks || []).includes(h.remarkType);
    const never = computed(() => heardFit(p.t)?.never || '');
    const tooNew = computed(() => (heardDef()?.options || []).filter(o => (p.t.remarks || []).includes(o.value) && typeTooNew(o)).map(o => o.label));
    return { S, never, tooNew, list, line, person, type, hasLine, hasPerson, hasType, byKind, remarkName, supports,
      ago: (s) => (s < 60 ? Math.round(s) + ' s ago' : Math.round(s / 60) + ' min ago') };
  },
  template: `<div class="warn heard-never" v-if="never">{{ never }}</div>
  <div class="warn" v-if="tooNew.length">The Crimson Dialogue plugin running in your game does not know “{{ tooNew.join('” and “') }}” yet, so this type does nothing there. Start the game with the newest plugin.</div>
  <div class="justheard">
    <div class="jh-head"><Icon name="wave" /><b>Just heard in your game</b><span class="small faint">newest first; pick what this dialogue should answer</span></div>
    <div class="small muted" v-if="!S.game.connected">Play the game with this page open, and what people say shows up here to pick from.</div>
    <div class="small muted" v-else-if="!supports('trigger:line_heard')">The Crimson Dialogue plugin in your game is too old to tell. Start the game with the newest one.</div>
    <div class="small muted" v-else-if="!list.length">Nobody has said anything yet.</div>
    <div v-for="h in list" :key="h.number" class="jh-row">
      <div class="jh-what"><b>{{ h.name || h.voiceName || 'Someone' }}</b> <span>{{ h.text ? '“' + h.text + '”' : '(no subtitle)' }}</span>
        <span class="small faint">{{ ago(h.secondsAgo) }}<template v-if="h.distance != null && h.distance >= 0"> · {{ Math.round(h.distance) }} m away</template><template v-if="h.fighting"> · in a fight</template><template v-if="!h.remark"> · in a scene</template></span></div>
      <div class="row-actions">
        <button type="button" class="btn sm" :disabled="off || !h.key || hasLine(h)" @click="line(h)">This line</button>
        <button type="button" class="btn sm" :disabled="off || !(byKind(h) || h.voice) || hasPerson(h)" @click="person(h)">Anything {{ h.name || 'they' }} say{{ h.name ? 's' : '' }}</button>
        <button type="button" class="btn sm" v-if="h.remarkType" :disabled="off || hasType(h)" @click="type(h)">{{ remarkName(h.remarkType) }}</button>
      </div>
    </div>
  </div>`,
};
