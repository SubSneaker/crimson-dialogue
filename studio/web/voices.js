/* CDBanter Studio: voices made with ElevenLabs (voice_api.py), on the owner's own account.
     VoiceHub          the Voices part of the Packs tab: Make a voice, Character voices, Voices, History, Account
     VoiceGen          the voice panel, modelled on ElevenLabs' text to speech page: the text, the voice, the model, the
                       voice settings, the cost before and the credits after, then the takes to listen to and pick from
     VoiceSampler      Copy a game voice: a character's own lines joined into one file of at most 5 MB, to download or to
                       make an ElevenLabs voice from
     VoiceDrawer       the voice panel for one custom line (its caption, its speaker's voice), from the Packs tab and
                       the conversation editor; the take picked becomes the line's sound, converted like an upload
     MissingVoices     "Make the missing voices" of a conversation or a pack: every line without a voice, in order
     WriteLineDialog   a custom line that is only written so far (it gets its voice later)
     VoicePickDialog   pick a voice: yours, or one from the Voice Library
   Loaded after recordings.js; uses app.js's shared state S and helpers, and T() from recordings.js. */
'use strict';

const V = reactive({ st: null, account: null, accountErr: '', models: null, modelsErr: '', pick: null, previews: {}, tags: null });
const SETTING_TEXT = {
  speed: { name: 'Speed', lo: T('Slower'), hi: T('Faster'), hint: T('How fast the voice speaks.') },
  stability: { name: 'Stability', lo: T('More variable'), hi: T('More stable'),
    hint: T('Lower gives more feeling and more difference between takes; higher is steadier and can sound flat.') },
  similarity_boost: { name: 'Similarity', lo: T('Low'), hi: T('High'),
    hint: T('How closely it keeps to the voice as it was made. Very high can bring its background noise along.') },
  style: { name: 'Style exaggeration', lo: T('None'), hi: T('Exaggerated'),
    hint: T('Leans into the way the voice speaks. Above none it is less steady and takes longer to make.') },
  use_speaker_boost: { name: 'Speaker boost', hint: T('Keeps closer to the voice as it was made; takes a little longer to make.') },
};
const V3_STOPS = [
  { v: 0, name: 'Creative', hint: T('The most feeling and the best at following audio tags, but it may wander.') },
  { v: 0.5, name: 'Natural', hint: T('Close to the voice as it was made, with some feeling.') },
  { v: 1, name: 'Robust', hint: T('Very steady, but it follows audio tags less.') },
];
const VTABS = [
  { id: 'make', name: 'Make a voice', icon: 'wave' }, { id: 'characters', name: 'Character voices', icon: 'user' },
  { id: 'voices', name: 'Voices', icon: 'mic' }, { id: 'sample', name: 'Copy a game voice', icon: 'copy' }, { id: 'history', name: 'History', icon: 'clock' },
  { id: 'account', name: 'Account', icon: 'key' },
];
const GENDERS = { '': 'Any gender', male: 'Male', female: 'Female', neutral: 'Neutral' };
const AGES = { '': 'Any age', young: 'Young', middle_aged: 'Middle aged', old: 'Old' };
const USES = { '': 'Any use', characters_animation: 'Characters', narrative_story: 'Stories', conversational: 'Conversation',
  social_media: 'Social media', entertainment_tv: 'Entertainment', advertisement: 'Advertising', informative_educational: 'Teaching' };
const LIB_LANGS = { '': 'Any language', en: 'English', de: 'German', fr: 'French', es: 'Spanish', it: 'Italian', pl: 'Polish',
  pt: 'Portuguese', ru: 'Russian', tr: 'Turkish', ja: 'Japanese', ko: 'Korean', zh: 'Chinese', ar: 'Arabic' };
const SORTS = { trending: 'Trending', usage_character_count_1y: 'Most used', cloned_by_count: 'Most added', created_date: 'Newest' };
const STOP_KINDS = ['key', 'permission', 'credits', 'unusual', 'unreachable', 'format'];

// ---------------------------------------------------------------------------------------------- loading
async function vStatus() {
  try { V.st = await get('/api/voice'); setTags(V.st.learned); } catch (e) { toast(e.message, true); }
  return V.st;
}
async function vAccount(fresh) {
  if (!V.st?.connected) { V.account = null; return null; }
  try { V.account = await get('/api/voice/account' + (fresh ? '?fresh=1' : '')); V.accountErr = ''; }
  catch (e) { V.accountErr = e.message; }
  return V.account;
}
async function vModels(force) {
  if (!V.st?.connected) return null;
  if (V.models && !force) return V.models;
  try { V.models = await get('/api/voice/models'); V.modelsErr = ''; } catch (e) { V.modelsErr = e.message; }
  return V.models;
}
// the samples of the account's voices, so a chosen voice can be listened to anywhere
let previewsAsked = false;
async function vPreviews() {
  if (previewsAsked || !V.st?.connected) return;
  previewsAsked = true;
  try { for (const v of (await get('/api/voice/voices')).items) if (v.previewUrl) V.previews[v.id] = v.previewUrl; }
  catch (e) { previewsAsked = false; }
}
async function vEnsure() {
  if (!V.st) await vStatus();
  if (V.st?.connected) { await vModels(); if (!V.account) vAccount(); vPreviews(); }
}
const vModel = (id) => V.models?.items?.find(m => m.id === id) || null;
const num = (n) => (typeof n === 'number' ? n.toLocaleString() : '');
const nice = (s) => String(s || '').replace(/_/g, ' ');
const lineText = (r) => ((r?.captions || {}).eng || (r?.captions || {})[r?.captionLanguage] || '').trim();
// what a custom line's voice says: the words kept with their audio tags (a line written with tags), else its caption
const spokenText = (r) => (r?.voiceText || lineText(r)).trim();
const stripTags = (t) => String(t || '').replace(/\[[^\[\]\n]{1,40}\]/g, '').replace(/\s{2,}/g, ' ').trim();

// ---------------------------------------------------------------------------------------------- audio tags
// The owner's own tags come first (voice_api.learned_tags / audiotags.py: most used, recent use counting a little more,
// the speaker's own first); the starters from ElevenLabs' guide follow, without the ones already among them.
const TAGS_SHOWN = 12;
function setTags(d) { if (d && Array.isArray(d.mine) && d.order) V.tags = d; }
async function vTags() { try { setTags(await get('/api/voice/tags')); } catch (e) { /* the lists stay as they are */ } }
const tagKey = (t) => String(t || '').trim().replace(/^\[|\]$/g, '').trim().replace(/\s+/g, ' ').toLowerCase();
function tagsFor(sp) {
  const d = V.tags;
  if (!d) return { mine: [], starters: V.st?.tags || [] };
  return { mine: (sp && d.order[sp]) || d.mine.map(m => m.tag), starters: d.starters };
}
function tagUses(t) { const k = tagKey(t); return (V.tags?.mine || []).find(m => tagKey(m.tag) === k) || null; }
// the tag being typed where the cursor is ("[lo|"), from its "[" to the cursor; `rest`: with what is left of it
// after the cursor ("[lo|w pitch]"), so a pick replaces the whole tag
function openTagAt(v, pos, rest) {
  v = String(v || '');
  if (!pos) return null;
  const i = v.lastIndexOf('[', pos - 1);
  if (i < 0) return null;
  const q = v.slice(i + 1, pos);
  if (/[\[\]\n]/.test(q) || q.length > 40) return null;
  const m = /^[^\[\]\n]{0,40}\]/.exec(v.slice(pos));
  if (m && !rest) return null;       // inside a finished tag: not one being typed
  return { start: i, end: pos + (m ? m[0].length : 0), q };
}
// a tag whose closing bracket was forgotten before the next one ("[calm[ low pitch]"); tidyTags closes it and drops the
// spaces just inside the brackets
const UNCLOSED_RE = /\[([^\[\]\n]{1,40}?)\s*(?=\[)/g;
// `typing`: where the tag the cursor is in starts (TagText's "tagat"); that one is still being written, so not shown
const unclosedTags = (t, typing) => [...String(t || '').matchAll(UNCLOSED_RE)].filter(m => m.index !== typing).map(m => '[' + m[1].trim());
const tidyTags = (t) => String(t || '').replace(UNCLOSED_RE, (m, w) => '[' + w.trim() + '] ').replace(/\[\s*([^\[\]\n]*?)\s*\]/g, '[$1]');
// where the cursor of a text box is on the screen, by laying its text out the same way in a hidden copy
function caretXY(el, pos) {
  const cs = getComputedStyle(el), div = document.createElement('div');
  for (const k of ['boxSizing', 'width', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'borderTopWidth', 'borderRightWidth',
    'borderBottomWidth', 'borderLeftWidth', 'borderStyle', 'fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'letterSpacing', 'lineHeight',
    'textTransform', 'wordSpacing', 'textIndent', 'tabSize']) div.style[k] = cs[k];
  Object.assign(div.style, { position: 'absolute', visibility: 'hidden', whiteSpace: 'pre-wrap', overflowWrap: 'break-word', top: '0', left: '-9999px' });
  div.textContent = el.value.slice(0, pos);
  const mark = document.createElement('span'); mark.textContent = el.value.slice(pos, pos + 1) || '.'; div.appendChild(mark);
  document.body.appendChild(div);
  const r = el.getBoundingClientRect();
  const out = { x: r.left + mark.offsetLeft - el.scrollLeft, y: r.top + mark.offsetTop - el.scrollTop,
    h: parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.4, top: r.top, bottom: r.bottom };
  document.body.removeChild(div);
  return out;
}

// the Audio tags row: the owner's own (top 12, then the rest on request), then the starters, quieter
const TagRow = {
  props: { speaker: String },
  emits: ['pick'],
  setup(p, { emit }) {
    const all = ref(false);
    const list = computed(() => tagsFor(p.speaker));
    const shown = computed(() => (all.value ? list.value.mine : list.value.mine.slice(0, TAGS_SHOWN)));
    const more = computed(() => Math.max(0, list.value.mine.length - TAGS_SHOWN));
    function tip(t) {
      const u = tagUses(t), sp = whoName(p.speaker), n = u ? (u.speakers || {})[p.speaker] || 0 : 0;
      const used = !u ? '' : ' · in ' + (u.uses === 1 ? 'one line' : u.uses + ' lines') + ' you wrote' + (n && sp ? ', ' + (n === u.uses ? 'all' : n) + ' for ' + sp : '');
      return 'Put ' + t + ' where the cursor is' + used;
    }
    return { list, shown, more, all, tip, pick: (t) => emit('pick', t) };
  },
  template: `<div class="vg-tags">
    <div class="vg-tags-row">
      <span class="vg-tags-lbl">Audio tags <Help k="tags" /></span>
      <template v-if="list.mine.length">
        <button v-for="t in shown" :key="t" type="button" class="vtag mine" @click="pick(t)" :title="tip(t)">{{ t }}</button>
        <button v-if="more" type="button" class="vtag-more" @click="all = !all" :aria-expanded="all">{{ all ? 'Fewer' : more + ' more' }}</button>
      </template>
      <template v-else><button v-for="t in list.starters" :key="'s' + t" type="button" class="vtag" @click="pick(t)" :title="tip(t)">{{ t }}</button></template>
    </div>
    <div class="vg-tags-row starters" v-if="list.mine.length && list.starters.length">
      <span class="vg-tags-sub">Others to try</span>
      <button v-for="t in list.starters" :key="t" type="button" class="vtag starter" @click="pick(t)" :title="tip(t)">{{ t }}</button>
    </div>
  </div>`,
};

// a text box for words to speak: typing [ offers the audio tags that match (the owner's own first); the arrow keys move,
// Enter or Tab puts the tag in with its closing bracket, Esc closes the list. Anything else types as usual.
let tagTextNo = 0;
const TagText = {
  inheritAttrs: false,
  props: { modelValue: String, speaker: String, off: Boolean },
  emits: ['update:modelValue', 'tagat'],
  setup(p, { emit }) {
    const ta = ref(null), pop = ref(null);
    // where the tag the cursor is in starts (-1: none), so a "no closing bracket" note can wait until it is finished
    function report() {
      const el = ta.value;
      const c = el && document.activeElement === el && el.selectionStart === el.selectionEnd ? openTagAt(el.value, el.selectionStart, true) : null;
      emit('tagat', c ? c.start : -1);
    }
    const id = 'tagac-' + (++tagTextNo);
    const ac = reactive({ open: false, items: [], sel: 0, start: -1, end: -1, x: 0, y: 0, shut: -1 });
    const choices = computed(() => { const l = tagsFor(p.speaker); return l.mine.map(t => ({ t, mine: true })).concat(l.starters.map(t => ({ t, mine: false }))); });
    function close() { ac.open = false; }
    function update() {
      const el = ta.value;
      if (p.off || !el || el.selectionStart !== el.selectionEnd) return close();
      const c = openTagAt(el.value, el.selectionStart, true);
      if (!c || c.start === ac.shut) return close();
      const q = c.q.trim().replace(/\s+/g, ' ').toLowerCase();
      const first = [], then = [];
      for (const it of choices.value) {
        const at = tagKey(it.t).indexOf(q);
        if (at === 0) first.push(it); else if (at > 0) then.push(it);
      }
      const items = first.concat(then).slice(0, 8);
      if (!items.length) return close();         // nothing to offer: out of the way
      Object.assign(ac, { items, start: c.start, end: c.end, sel: 0, open: true });
      place();
    }
    function place() {
      const el = ta.value; if (!el) return;
      const xy = caretXY(el, ac.start);
      const w = pop.value?.offsetWidth || 240, h = pop.value?.offsetHeight || (ac.items.length * 30 + 34);
      const below = Math.min(xy.y + xy.h + 4, xy.bottom + 4);
      ac.x = Math.max(8, Math.min(xy.x, window.innerWidth - w - 8));
      ac.y = below + h > window.innerHeight - 8 ? Math.max(8, xy.y - h - 4) : below;
      if (!pop.value) nextTick(() => { if (ac.open && pop.value) place(); });
    }
    function onInput(e) {
      emit('update:modelValue', e.target.value);
      const c = openTagAt(e.target.value, e.target.selectionStart, true);
      if (!c || c.start !== ac.shut) ac.shut = -1;
      update();
      report();
    }
    function onKey(e) {
      if (!ac.open || e.isComposing) return;
      const n = ac.items.length;
      if (e.key === 'ArrowDown') { e.preventDefault(); ac.sel = (ac.sel + 1) % n; }
      else if (e.key === 'ArrowUp') { e.preventDefault(); ac.sel = (ac.sel - 1 + n) % n; }
      else if ((e.key === 'Enter' || e.key === 'Tab') && !(e.shiftKey || e.ctrlKey || e.altKey || e.metaKey)) { e.preventDefault(); pick(ac.items[ac.sel].t); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); ac.shut = ac.start; close(); }
    }
    function onMove(e) { if (ac.open && ['ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown'].includes(e.key)) update(); report(); }
    function pick(tag) {
      const el = ta.value, v = el ? el.value : (p.modelValue || '');
      const before = v.slice(0, ac.start), after = v.slice(ac.end);
      const add = tag + (/^\s/.test(after) ? '' : ' ');
      close(); ac.shut = -1;
      emit('update:modelValue', before + add + after);
      nextTick(() => { if (!el) return; el.focus(); const pos = (before + add).length; el.setSelectionRange(pos, pos); report(); });
    }
    function onBlur() { close(); emit('tagat', -1); }
    const away = () => close();
    // the lists came in (the page just opened) or changed (a take was made) while a tag is being typed: offer them now
    watch(() => V.tags, () => { if (ta.value && document.activeElement === ta.value) update(); });
    onMounted(() => { window.addEventListener('resize', away); window.addEventListener('scroll', away, true); });
    onBeforeUnmount(() => { window.removeEventListener('resize', away); window.removeEventListener('scroll', away, true); });
    return { p, ta, pop, id, ac, onInput, onKey, onMove, onBlur, pick, close, update, report };
  },
  template: `<div class="tagtext">
    <textarea ref="ta" v-bind="$attrs" :value="modelValue" @input="onInput" @keydown="onKey" @keyup="onMove" @click="ac.open && update(); report()" @blur="onBlur"
      aria-autocomplete="list" :aria-expanded="ac.open ? 'true' : 'false'" :aria-controls="id" :aria-activedescendant="ac.open ? id + '-' + ac.sel : null"></textarea>
    <Teleport to="body">
      <div v-if="ac.open" ref="pop" class="tagac" :id="id" role="listbox" aria-label="Audio tags" :style="{left: ac.x + 'px', top: ac.y + 'px'}" @mousedown.prevent>
        <div v-for="(it, i) in ac.items" :key="it.t" :id="id + '-' + i" role="option" :aria-selected="i === ac.sel" class="tagac-item" :class="{sel: i === ac.sel, starter: !it.mine}" @mousedown.prevent="pick(it.t)" @mouseenter="ac.sel = i">
          <span class="tagac-tag">{{ it.t }}</span><span class="tagac-meta" v-if="!it.mine">to try</span></div>
        <div class="tagac-foot">Enter or Tab puts it in · Esc closes</div>
      </div>
    </Teleport>
  </div>`,
};
function modelHint(m) {
  if (!m) return '';
  const cheap = m.costPerChar < 1 ? ' ' + (m.costPerChar === 0.5 ? T('Half the credits per character.') : T('Fewer credits per character.')) : '';
  if (m.family === 'v4') return T('The newest and most natural. Follows audio tags.') + cheap;
  if (m.family === 'v3') return T('Very expressive. Follows audio tags; it does not use the lines around it.') + cheap;
  if (/flash|turbo/.test(m.id)) return T('Quick to make, a little less rich.') + cheap;
  return T('Steady and natural, in many languages.') + cheap;
}
function planName(p) { return p ? p.charAt(0).toUpperCase() + p.slice(1).replace(/_/g, ' ') + ' ' + T('plan') : ''; }
function whenText(ms) {
  const d = new Date(ms), now = new Date();
  const same = d.toDateString() === now.toDateString();
  return same ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString([], { day: 'numeric', month: 'short' });
}
// one sound at a time, in the page's own player (a voice's sample or a take)
async function playUrl(pid, url) {
  if (!url) return;
  if (player.id === pid && !player.seq) { stopAll(); return; }
  stopAll();
  const tok = seqToken;
  const r = await playOnce(pid, '', url);
  if (tok !== seqToken) return;
  if (!r.ok) toast(T('Could not play this sound.'), true);
  player.id = null;
}
function openVoiceAccount() { S.voiceLine = null; S.voiceMissing = null; S.packFocus = { pack: '#voices', vtab: 'account' }; S.tab = 'packs'; }

// ---------------------------------------------------------------------------------------------- small parts
const PreviewButton = {
  props: { url: String, pid: String, small: Boolean, what: String },
  setup(p) {
    const on = computed(() => !!p.pid && player.id === p.pid && !player.seq);
    const title = computed(() => (!p.url ? T('No sample to listen to') : on.value ? T('Stop') : (p.what || T('Listen'))));
    return { on, title, player, click: () => playUrl(p.pid, p.url) };
  },
  template: `<button type="button" class="btn icon play" :class="{on, sm: small}" :disabled="!url" :title="title" :aria-label="title" @click.stop="click">
    <span v-if="on && player.loading" class="spin"></span><Icon v-else :name="on ? 'stop' : 'play'" /></button>`,
};

// the voice chosen (opens the voice picker), with its sample
const VoiceChoice = {
  components: { PreviewButton },
  props: { voiceId: String, voiceName: String, title: String },
  emits: ['pick'],
  setup(p, { emit }) {
    const initial = computed(() => (p.voiceName || '?').trim().charAt(0).toUpperCase());
    function open() { V.pick = { title: p.title || T('Pick a voice'), onPick: (v) => emit('pick', v) }; }
    return { V, initial, open };
  },
  template: `<div class="vchoice-row">
    <button type="button" class="vchoice" :class="{unset: !voiceId}" @click="open" :title="voiceId ? 'Change the voice' : 'Pick a voice'">
      <span class="vavatar" aria-hidden="true">{{ voiceId ? initial : '' }}<Icon v-if="!voiceId" name="plus" /></span>
      <span class="vchoice-txt"><b class="ellip">{{ voiceId ? (voiceName || voiceId) : 'Pick a voice' }}</b><span class="ellip">{{ voiceId ? 'Change the voice' : 'From your voices or the Voice Library' }}</span></span>
      <Icon name="chevron-down" class="vchoice-chev" /></button>
    <PreviewButton :url="V.previews[voiceId]" :pid="'pv:' + voiceId" what="Listen to the voice's sample" />
  </div>`,
};

// the voice settings, as ElevenLabs names them, only those the model takes
const VoiceSliders = {
  props: { modelValue: Object, model: Object },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const controls = computed(() => p.model?.controls || ['speed', 'stability', 'similarity_boost', 'style', 'use_speaker_boost']);
    const v3 = computed(() => p.model?.family === 'v3');
    const val = (k) => { const v = p.modelValue?.[k]; return v === undefined || v === null ? V.st?.defaults?.[k] : v; };
    const range = (k) => (k === 'speed' ? (V.st?.speedRange || [0.7, 1.2]) : [0, 1]);
    const pct = (k) => { const [lo, hi] = range(k); return Math.max(0, Math.min(100, (val(k) - lo) / (hi - lo) * 100)).toFixed(1) + '%'; };
    const shown = (k) => (k === 'speed' ? Number(val(k)).toFixed(2) + '×' : Math.round(val(k) * 100) + '%');
    const stop = computed(() => V3_STOPS.reduce((a, s) => (Math.abs(s.v - val('stability')) < Math.abs(a.v - val('stability')) ? s : a), V3_STOPS[1]));
    function set(k, x) { emit('update:modelValue', Object.assign({}, p.modelValue, { [k]: x })); }
    function reset() { emit('update:modelValue', Object.assign({}, V.st?.defaults || {})); }
    return { SETTING_TEXT, V3_STOPS, controls, v3, val, range, pct, shown, stop, set, reset };
  },
  template: `<div class="vsliders">
    <template v-for="k in controls" :key="k">
      <div v-if="k === 'use_speaker_boost'" class="vs">
        <label class="check vs-switch"><input type="checkbox" class="switch" :checked="!!val(k)" @change="set(k, $event.target.checked)"> Speaker boost</label>
        <span class="hint">{{ SETTING_TEXT[k].hint }}</span>
      </div>
      <div v-else-if="k === 'stability' && v3" class="vs">
        <div class="vs-head"><span class="vs-name">Stability</span></div>
        <div class="quick vs-stops" role="group" aria-label="Stability">
          <button v-for="s in V3_STOPS" :key="s.v" type="button" :class="{on: stop.v === s.v}" :aria-pressed="stop.v === s.v" @click="set(k, s.v)">{{ s.name }}</button>
        </div>
        <span class="hint">{{ stop.hint }}</span>
      </div>
      <div v-else class="vs">
        <div class="vs-head"><span class="vs-name">{{ SETTING_TEXT[k].name }}</span><span class="vs-val">{{ shown(k) }}</span></div>
        <input type="range" class="vrange" :min="range(k)[0]" :max="range(k)[1]" step="0.01" :value="val(k)" :style="{'--fill': pct(k)}" @input="set(k, Number($event.target.value))" :aria-label="SETTING_TEXT[k].name">
        <div class="vs-ends"><span>{{ SETTING_TEXT[k].lo }}</span><span>{{ SETTING_TEXT[k].hi }}</span></div>
        <span class="hint">{{ SETTING_TEXT[k].hint }}</span>
      </div>
    </template>
    <div><button type="button" class="btn ghost sm vs-reset" @click="reset"><Icon name="undo" />Reset values</button></div>
  </div>`,
};

// ---------------------------------------------------------------------------------------------- voices: yours and the Voice Library
const VoiceBrowser = {
  components: { PreviewButton },
  props: { picking: Boolean },
  emits: ['pick'],
  setup(p, { emit }) {
    const B = reactive({ tab: 'mine', q: '', gender: '', age: '', language: '', useCase: '', sort: 'trending',
      mine: [], mineNext: '', lib: [], libPage: 0, libMore: false, loading: false, err: '', errKind: '', adding: '' });
    let timer = null, reqNo = 0;
    function remember(items) { for (const v of items) if (v.previewUrl) V.previews[v.id] = v.previewUrl; }
    async function load(more) {
      const no = ++reqNo; B.loading = true; B.err = '';
      try {
        if (B.tab === 'mine') {
          const d = await get('/api/voice/voices?' + qs({ search: B.q, next: more ? B.mineNext : '' }));
          if (no !== reqNo) return;
          B.mine = more ? B.mine.concat(d.items) : d.items; B.mineNext = d.more ? d.next : ''; remember(d.items);
        } else {
          const page = more ? B.libPage + 1 : 0;
          const d = await get('/api/voice/library?' + qs({ search: B.q, gender: B.gender, age: B.age, language: B.language, useCase: B.useCase, sort: B.sort, page }));
          if (no !== reqNo) return;
          B.lib = more ? B.lib.concat(d.items) : d.items; B.libPage = page; B.libMore = d.more; remember(d.items);
        }
      } catch (e) { if (no === reqNo) { B.err = e.message; B.errKind = e.data?.errors?.kind || ''; } }
      if (no === reqNo) B.loading = false;
    }
    watch(() => [B.q, B.gender, B.age, B.language, B.useCase, B.sort], () => { clearTimeout(timer); timer = setTimeout(() => load(false), 300); });
    watch(() => B.tab, () => load(false));
    onMounted(() => load(false));
    const chips = (v) => [v.labels?.accent || v.accent, v.labels?.age || v.age, v.labels?.gender || v.gender,
      v.labels?.use_case || v.useCase, v.labels?.descriptive || v.descriptive].filter(Boolean).map(nice).slice(0, 4);
    const kindName = (c) => ({ premade: T('ElevenLabs'), cloned: T('Cloned'), generated: T('Designed'), professional: T('Professional') })[c] || nice(c);
    const free = computed(() => V.account?.plan === 'free');
    function pick(v) { emit('pick', { voiceId: v.id, voiceName: v.name }); }
    async function add(v, thenPick) {
      B.adding = v.id;
      try {
        const d = await api('POST', '/api/voice/library/add', { ownerId: v.ownerId, voiceId: v.id, name: v.name });
        v.added = true;
        if (v.previewUrl) V.previews[d.voiceId] = v.previewUrl;
        toast(T('Added “') + v.name + T('” to your voices.'));
        if (thenPick) emit('pick', { voiceId: d.voiceId, voiceName: d.name });
      } catch (e) { toast(e.message, true); }
      B.adding = '';
    }
    async function useFor(v, sp) {
      if (!sp) return;
      try {
        const d = await api('PUT', '/api/voice/characters', { [sp]: { voiceId: v.id, voiceName: v.name } });
        V.st.characters = d.characters;
        toast(whoName(sp) + T(' now speaks with “') + v.name + '”.');
      } catch (err) { toast(err.message, true); }
    }
    return { B, V, load, chips, kindName, free, pick, add, useFor, num, GENDERS, AGES, USES, LIB_LANGS, SORTS, whoName, whoKey, MAIN, openVoiceAccount };
  },
  template: `<div class="vbrowse">
    <div class="vbrowse-top">
      <div class="quick src vseg" role="tablist" aria-label="Which voices">
        <button type="button" role="tab" :class="{on: B.tab === 'mine'}" :aria-selected="B.tab === 'mine'" @click="B.tab = 'mine'">My voices</button>
        <button type="button" role="tab" :class="{on: B.tab === 'library'}" :aria-selected="B.tab === 'library'" @click="B.tab = 'library'">Voice Library</button>
      </div>
      <div class="searchfield"><Icon name="search" /><input type="search" v-model="B.q" :placeholder="B.tab === 'mine' ? 'Find by name…' : 'Find by name, accent or what it sounds like…'" aria-label="Find a voice"></div>
    </div>
    <div class="vfilters" v-if="B.tab === 'library'">
      <select v-model="B.gender" aria-label="Gender"><option v-for="(n, k) in GENDERS" :key="k" :value="k">{{ n }}</option></select>
      <select v-model="B.age" aria-label="Age"><option v-for="(n, k) in AGES" :key="k" :value="k">{{ n }}</option></select>
      <select v-model="B.language" aria-label="Language"><option v-for="(n, k) in LIB_LANGS" :key="k" :value="k">{{ n }}</option></select>
      <select v-model="B.useCase" aria-label="Made for"><option v-for="(n, k) in USES" :key="k" :value="k">{{ n }}</option></select>
      <select v-model="B.sort" aria-label="Order"><option v-for="(n, k) in SORTS" :key="k" :value="k">{{ n }}</option></select>
    </div>
    <div class="note" v-if="B.tab === 'library' && free">On the free plan, ElevenLabs lets other programs use only its own voices and the ones you made, not the Voice Library. Adding a voice here works once your plan allows it.</div>
    <div class="note bad" v-if="B.err">{{ B.err }} <a v-if="B.errKind === 'permission' || B.errKind === 'key'" href="#" @click.prevent="openVoiceAccount">Open Account</a></div>
    <div class="vlist" :class="{busy: B.loading}">
      <template v-if="B.tab === 'mine'">
        <div v-for="v in B.mine" :key="v.id" class="vrow">
          <PreviewButton :url="v.previewUrl" :pid="'pv:' + v.id" small />
          <div class="vrow-txt">
            <div class="vrow-name"><b class="ellip" :title="v.name">{{ v.name }}</b><span class="tag">{{ kindName(v.category) }}</span></div>
            <div class="vrow-sub"><span v-for="c in chips(v)" :key="c" class="chip">{{ c }}</span><span class="vrow-desc ellip" v-if="v.description" :title="v.description">{{ v.description }}</span></div>
          </div>
          <button v-if="picking" type="button" class="btn sm" @click="pick(v)">Use</button>
          <WhoSelect v-else class="vrow-use" placeholder="Use for…" @update:model-value="sp => useFor(v, sp)" :label="'Use “' + v.name + '” for a character'" />
        </div>
        <div v-if="!B.mine.length && !B.loading && !B.err" class="small muted vlist-none">{{ B.q ? 'No voice of yours matches.' : 'Your account has no voices yet. Find one in the Voice Library.' }}</div>
        <div v-if="B.mineNext"><button type="button" class="btn ghost sm" @click="load(true)">Show more</button></div>
      </template>
      <template v-else>
        <div v-for="v in B.lib" :key="v.ownerId + v.id" class="vrow">
          <PreviewButton :url="v.previewUrl" :pid="'pv:' + v.id" small />
          <div class="vrow-txt">
            <div class="vrow-name"><b class="ellip" :title="v.name">{{ v.name }}</b><span class="tag" v-if="v.language">{{ v.language.toUpperCase() }}</span><span class="small faint" v-if="v.clonedBy">{{ num(v.clonedBy) }} added</span></div>
            <div class="vrow-sub"><span v-for="c in chips(v)" :key="c" class="chip">{{ c }}</span><span class="vrow-desc ellip" v-if="v.description" :title="v.description">{{ v.description }}</span></div>
          </div>
          <span class="small ok-text vrow-added" v-if="v.added && !picking"><Icon name="check" />In your voices</span>
          <button v-else-if="picking" type="button" class="btn sm" :disabled="B.adding === v.id" @click="add(v, true)">{{ v.added ? 'Use' : 'Add and use' }}</button>
          <button v-else type="button" class="btn sm" :disabled="B.adding === v.id" @click="add(v, false)"><Icon name="plus" />Add to my voices</button>
        </div>
        <div v-if="!B.lib.length && !B.loading && !B.err" class="small muted vlist-none">No voice matches. Try fewer words or other filters.</div>
        <div v-if="B.libMore"><button type="button" class="btn ghost sm" @click="load(true)">Show more</button></div>
      </template>
      <div class="loading vlist-loading" v-if="B.loading">Loading voices…</div>
    </div>
  </div>`,
};

const VoicePickDialog = {
  components: { VoiceBrowser },
  setup() {
    function pick(v) { const f = V.pick?.onPick; V.pick = null; stopAll(); if (f) f(v); }
    function close() { V.pick = null; stopAll(); }
    return { V, pick, close };
  },
  template: `<template v-if="V.pick"><div class="scrim vpick-scrim" @click="close"></div>
  <div class="modal dialog vpick" role="dialog" :aria-label="V.pick.title" @keydown.esc="close">
    <header><b>{{ V.pick.title }}</b><span class="spacer"></span><button class="btn ghost icon" @click="close" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body"><VoiceBrowser picking @pick="pick" /></div>
  </div></template>`,
};

// ---------------------------------------------------------------------------------------------- the voice panel
const VoiceGen = {
  components: { VoiceSliders, VoiceChoice, PreviewButton, TagRow, TagText },
  props: { line: Object, speaker: String, conversation: String, compact: Boolean },
  emits: ['used'],
  setup(p, { emit }) {
    const g = reactive({ text: '', speaker: p.speaker || whoKey(p.line) || 'Kliff', voiceId: '', voiceName: '', modelId: '',
      settings: {}, busy: false, err: '', errKind: '', takes: [], fresh: '', using: '', open: !p.compact, ready: false, tagAt: -1 });
    const box = ref(null);
    const textEl = () => box.value?.ta || null;
    function fromCharacter(sp) {
      const c = V.st?.characters?.[sp]; if (!c) return;
      g.voiceId = c.voiceId; g.voiceName = c.voiceName; g.modelId = c.modelId; g.settings = Object.assign({}, c.settings);
    }
    async function loadTakes() {
      try {
        const d = await get('/api/voice/takes' + (p.line ? '?line=' + p.line.id : ''));
        g.takes = p.line ? d.items : d.items.filter(t => !t.line).slice(0, 8);
      } catch (e) { /* the list stays as it is */ }
    }
    onMounted(async () => {
      await vEnsure();
      if (p.line) g.text = spokenText(p.line);
      fromCharacter(g.speaker);
      if (V.models?.items?.length && !vModel(g.modelId)) g.modelId = V.models.items.find(m => m.family === 'classic')?.id || V.models.items[0].id;
      g.ready = true;
      loadTakes();
    });
    const model = computed(() => vModel(g.modelId));
    const n = computed(() => g.text.trim().length);      // what is sent: the text without spaces at its ends
    const max = computed(() => model.value?.maxChars || 5000);
    const est = computed(() => Math.ceil(n.value * (model.value ? model.value.costPerChar : 1)));
    const left = computed(() => V.account?.left);
    const canGo = computed(() => !g.busy && !!g.text.trim() && !!g.voiceId && n.value <= max.value && !!V.st?.connected);
    const why = computed(() => (!V.st?.connected ? T('Connect your ElevenLabs account first.') : !g.voiceId ? T('Pick a voice first.')
      : !g.text.trim() ? T('Write what is said first.') : n.value > max.value ? T('Too long for one request with this model.') : ''));
    const takeNo = (t) => g.takes.length - g.takes.indexOf(t);
    const changedText = computed(() => p.line && stripTags(g.text) !== lineText(p.line));
    async function generate(fresh) {
      if (!canGo.value) return;
      g.busy = true; g.err = ''; g.errKind = '';
      try {
        const d = await api('POST', '/api/voice/generate', { text: g.text, voiceId: g.voiceId, voiceName: g.voiceName, modelId: g.modelId,
          settings: g.settings, speaker: g.speaker, line: p.line?.id || undefined, conversation: p.conversation || undefined, fresh: !!fresh });
        g.takes = [d.take].concat(g.takes.filter(t => t.id !== d.take.id));
        g.fresh = d.take.id;
        setTags(d.tags);                 // a tag used for the first time is offered from now on
        if (d.creditsLeft !== null && d.creditsLeft !== undefined && V.account) V.account.left = d.creditsLeft;
        if (d.reused) toast(T('You made this exact take before, so it is played again and nothing was spent. “Another take” makes a new one.'));
        playUrl('tk:' + d.take.id, d.take.audio);
      } catch (e) { g.err = e.message; g.errKind = e.data?.errors?.kind || ''; }
      g.busy = false;
    }
    async function use(t) {
      g.using = t.id;
      const no = takeNo(t);
      try {
        const d = await api('POST', `/api/voice/takes/${t.id}/use`, { line: p.line.id });
        const i = g.takes.findIndex(x => x.id === t.id); if (i >= 0) g.takes[i] = d.take;
        S.recVersion++; await loadRecordings();
        emit('used', d.line);
        toast(T('The line now speaks with take ') + no + T('. Install into the game to hear it there.'));
      } catch (e) { toast(e.message, true); }
      g.using = '';
    }
    function newLine(t) {
      const mine = S.packs.filter(x => !x.readOnly);
      S.choose = { title: T('Make it a custom line'), icon: 'layers', items: mine.map(x => ({ id: x.id, name: x.name, sub: x.on ? '' : T('switched off') })),
        intro: T('A new custom line said by ') + whoName(g.speaker) + T(', with this take as its sound and its words (without audio tags) as the caption. Pick its pack.'),
        none: T('You have no packs of your own.'),
        onPick: async (pid) => {
          try {
            const d = await api('POST', `/api/voice/takes/${t.id}/new-line`, { pack: pid, speaker: g.speaker, lang: 'eng' });
            const i = g.takes.findIndex(x => x.id === t.id); if (i >= 0) g.takes[i] = d.take;
            S.recVersion++; loadRecordings();
            toast(T('Made the custom line “') + d.line.name + T('” in “') + packName(pid) + T('”. Add it to a dialogue or a rotation on the Packs tab.'));
          } catch (e) { toast(e.message, true); }
        } };
    }
    async function del(t) {
      if (!confirm(T('Delete take ') + takeNo(t) + T('? Its sound is removed from this PC. A line that already uses it keeps its sound.'))) return;
      try { await api('DELETE', `/api/voice/takes/${t.id}`); g.takes = g.takes.filter(x => x.id !== t.id); }
      catch (e) { toast(e.message, true); }
    }
    function insertTag(tag) {
      const el = textEl();
      let a = el ? (el.selectionStart ?? g.text.length) : g.text.length, b = el ? (el.selectionEnd ?? a) : a;
      // the cursor is in a tag still being typed ("[lo|"): the picked one takes its place, closed, with no stray spaces
      const open = a === b ? openTagAt(g.text, a, false) : null;
      if (open) { a = open.start; b = open.end; }
      const before = g.text.slice(0, a), after = g.text.slice(b);
      const add = (before && !/\s$/.test(before) ? ' ' : '') + tag + (/^\s/.test(after) ? '' : ' ');
      g.text = before + add + after;
      if (el) nextTick(() => { el.focus(); const pos = (before + add).length; el.setSelectionRange(pos, pos); });
    }
    const unclosed = computed(() => unclosedTags(g.text, g.tagAt));
    const unclosedText = computed(() => {
      const q = unclosed.value.map(t => '“' + t + '”');
      return q.length === 1 ? q[0] + T(' has no closing bracket, so it may be read out as words.')
        : andList(q) + T(' have no closing bracket, so they may be read out as words.');
    });
    function tidy() { g.text = tidyTags(g.text); }
    function resetText() { g.text = lineText(p.line); }
    const used = (t) => !!p.line && p.line.voiceTake === t.id && !p.line.noSound;
    return { S, V, p, g, box, fromCharacter, model, n, max, est, left, canGo, why, takeNo, changedText, generate, use, newLine, del,
      insertTag, unclosed, unclosedText, tidy, resetText, used, modelHint, num, secs, whenText, player, playUrl, whoName, whoKey, MAIN, openVoiceAccount, nice };
  },
  template: `<SoundNote>You can make and hear takes, but most ElevenLabs plans give them as MP3, and to use one for a line the studio needs the sound program.</SoundNote>
  <div class="vg" :class="{compact}">
    <div class="vg-main">
      <div class="vg-paper">
        <TagText ref="box" class="vg-text" v-model="g.text" :speaker="g.speaker" :off="!(model && model.tags)" @tagat="v => g.tagAt = v" placeholder="Write what is said…" aria-label="Text to speak" :disabled="!V.st?.connected" />
        <div class="vg-paper-foot">
          <span class="vg-count" :class="{over: n > max}" :title="'At most ' + num(max) + ' characters in one request with this model'">{{ num(n) }} / {{ num(max) }}</span>
          <button v-if="changedText" type="button" class="btn ghost sm" @click="resetText" title="Put the line's caption back as the text"><Icon name="undo" />The caption again</button>
        </div>
      </div>
      <div class="vg-tagfix" v-if="unclosed.length">
        <span class="small warn-text">{{ unclosedText }}</span>
        <button type="button" class="btn ghost sm" @click="tidy" title="Close the open tags and take out the spaces just inside the brackets">Close the tags</button>
      </div>
      <TagRow v-if="model && model.tags" :speaker="g.speaker" @pick="insertTag" />
      <p class="hint" v-if="line">The caption stays as it is: changing the text here only changes what is spoken.</p>
    </div>
    <aside class="vg-side">
      <label class="field" v-if="!line"><span>For</span>
        <WhoSelect v-model="g.speaker" @update:model-value="fromCharacter" label="Who speaks" />
        <span class="hint">Starts from this character's voice; a custom line made from a take is said by them.</span></label>
      <div class="field vg-field"><span class="lbl-like">Voice</span>
        <VoiceChoice :voice-id="g.voiceId" :voice-name="g.voiceName" :title="'Voice for ' + whoName(g.speaker)" @pick="v => { g.voiceId = v.voiceId; g.voiceName = v.voiceName; }" /></div>
      <label class="field"><span>Model</span>
        <select v-model="g.modelId" :disabled="!V.models"><option v-for="m in (V.models?.items || [])" :key="m.id" :value="m.id">{{ m.name }}</option></select>
        <span class="hint">{{ modelHint(model) }}<template v-if="V.models?.fromStudio"> Your key does not allow reading ElevenLabs' list of models, so the studio's own list is shown.</template></span></label>
      <div class="vg-settings" :class="{open: g.open}">
        <button type="button" class="vg-settings-head" @click="g.open = !g.open" :aria-expanded="g.open"><Icon name="chevron-right" /><span class="lbl-like">Voice settings</span></button>
        <VoiceSliders v-if="g.open" v-model="g.settings" :model="model" />
      </div>
    </aside>
    <div class="vg-bar">
      <div class="vg-cost"><b>{{ n ? 'About ' + num(est) + ' credits' : 'No credits yet' }}</b><span v-if="left !== null && left !== undefined">{{ num(left) }} left on your account</span><Help k="credits" /></div>
      <span class="small faint vg-why" v-if="why && !g.busy">{{ why }}</span>
      <span class="vg-go"><button type="button" class="btn" v-if="g.takes.length" :disabled="!canGo" @click="generate(true)" title="Make a new take with the same text and settings">Another take</button>
      <button type="button" class="btn primary" :disabled="!canGo" @click="generate(false)"><span class="spin" v-if="g.busy"></span><Icon v-else name="wave" />{{ g.busy ? 'Making…' : 'Generate' }}</button></span>
    </div>
    <div class="note bad vg-err" v-if="g.err">{{ g.err }} <a v-if="g.errKind === 'permission' || g.errKind === 'key'" href="#" @click.prevent="openVoiceAccount">Open Account</a></div>
    <section class="vtakes" v-if="g.takes.length">
      <h4 class="eyebrow">{{ line ? 'Takes for this line' : 'Recent takes' }}</h4>
      <div v-for="t in g.takes" :key="t.id" class="vtake" :class="{fresh: g.fresh === t.id, used: used(t)}">
        <button type="button" class="btn icon play sm" :class="{on: player.id === 'tk:' + t.id && !player.seq}" @click="playUrl('tk:' + t.id, t.audio)" :title="'Listen to take ' + takeNo(t)" :aria-label="'Listen to take ' + takeNo(t)"><Icon :name="player.id === 'tk:' + t.id && !player.seq ? 'stop' : 'play'" /></button>
        <div class="vtake-txt">
          <div class="vtake-head"><b>Take {{ takeNo(t) }}</b><span class="chip main" v-if="used(t)">In use</span><span class="vtake-meta">{{ secs(t.durationMs || 0) }} · {{ t.voiceName || 'voice' }} · {{ t.modelName }} · {{ whenText(Date.parse(t.createdAt)) }}</span></div>
          <div class="vtake-line" v-if="!line || t.text !== g.text" :title="t.text">{{ t.text }}</div>
          <div class="small faint" v-if="t.withContext">Follows on from the lines around it in “{{ t.withContext }}”.</div>
        </div>
        <div class="vtake-tools">
          <button v-if="line && !used(t)" type="button" class="btn sm primary" :disabled="!!g.using" @click="use(t)"><span class="spin" v-if="g.using === t.id"></span><Icon v-else name="check" />Use this take</button>
          <button v-if="!line" type="button" class="btn sm" @click="newLine(t)"><Icon name="plus" />Make it a custom line…</button>
          <a class="btn ghost icon sm" :href="t.download" title="Download this take" aria-label="Download this take"><Icon name="download" /></a>
          <button type="button" class="btn ghost icon sm danger" @click="del(t)" title="Delete this take" aria-label="Delete this take"><Icon name="trash" /></button>
        </div>
      </div>
    </section>
  </div>`,
};

// ---------------------------------------------------------------------------------------------- one line's voice (a drawer)
const VoiceDrawer = {
  components: { VoiceGen },
  setup() {
    const fileEl = ref(null);
    const rec = computed(() => S.recordings.find(r => r.id === S.voiceLine?.rec?.id) || S.voiceLine?.rec);
    const busy = ref(false);
    function close() { stopAll(); S.voiceLine = null; }
    function used() { /* the line list was loaded again by the panel */ }
    async function filePicked() {
      const f = fileEl.value?.files?.[0]; if (!f) return;
      fileEl.value.value = ''; busy.value = true;
      try {
        const res = await fetch(`/api/recordings/${rec.value.id}/sound?name=` + encodeURIComponent(f.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f });
        const d = await res.json().catch(() => ({}));
        if (d.need === 'soundTool') openSoundGuide();
        if (!res.ok) throw new Error(d.error || T('Something went wrong.'));
        seenVersion(d);
        S.recVersion++; await loadRecordings();
        toast(T("Your file is now this line's sound, made as loud as the game's own voices. Install into the game to hear it there."));
      } catch (e) { toast(e.message, true); }
      busy.value = false;
    }
    return { S, V, rec, close, used, fileEl, filePicked, busy, whoName, whoKey, secs, lineText };
  },
  template: `<div class="scrim" @click="close"></div>
  <aside class="drawer vdrawer" role="dialog" aria-label="Voice for this line" @keydown.esc="close">
    <div class="drawer-head"><h2><Icon name="wave" />Voice for this line</h2><span class="spacer"></span><button class="btn ghost icon" @click="close" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></div>
    <div class="drawer-body" v-if="rec">
      <div class="vd-line">
        <span class="recspeaker" :data-who="rec.speaker">{{ whoName(whoKey(rec)) }}</span>
        <span class="vd-name ellip" :title="rec.name">{{ rec.name }}</span>
        <span class="tag" v-if="rec.packName">{{ rec.packName }}</span>
        <span class="vd-state" :class="rec.noSound ? 'warn-text' : 'faint'">{{ rec.noSound ? 'no voice yet' : 'has a sound · ' + secs(rec.durationMs || 0) }}</span>
      </div>
      <VoiceGen :line="rec" :speaker="whoKey(rec)" :conversation="S.voiceLine.conversation || ''" compact @used="used" />
      <div class="vd-file">
        <span class="small muted">Or give it a sound file of your own (MP3, WAV, OGG, FLAC or M4A); it is converted like an upload.</span>
        <button type="button" class="btn sm" :disabled="busy" @click="fileEl.click()"><Icon name="upload" />{{ busy ? 'Converting…' : 'Use a sound file…' }}</button>
        <input ref="fileEl" type="file" accept="audio/*,.mp3,.wav,.ogg,.flac,.m4a" class="recp-hidden" @change="filePicked">
      </div>
    </div>
  </aside>`,
};

// ---------------------------------------------------------------------------------------------- the missing voices of a conversation or a pack
const MissingVoices = {
  setup() {
    const M = reactive({ plan: null, err: '', running: false, stop: false, done: 0, failed: 0, state: {}, msg: {}, finished: false, left: null });
    const where = computed(() => (S.voiceMissing?.conversation ? T('the dialogue “') + (M.plan?.title || '') + '”' : T('the pack “') + packName(S.voiceMissing?.pack) + '”'));
    async function load() {
      M.err = '';
      try {
        await vEnsure();
        M.plan = await api('POST', '/api/voice/missing', S.voiceMissing);
        M.left = M.plan.creditsLeft;
      } catch (e) { M.err = e.message; }
    }
    // the focus goes into the window, so Esc (its X says "Close (Esc)") closes it without a click first (web tool 0.7.5)
    const dlg = ref(null);
    onMounted(() => { load(); nextTick(() => dlg.value?.focus()); });
    const todo = computed(() => (M.plan?.items || []).filter(it => M.state[it.line] !== 'done'));
    const blocked = computed(() => !V.st?.connected || !M.plan || M.plan.problems.length > 0 || !todo.value.length);
    const tooMuch = computed(() => M.plan && M.left !== null && M.left !== undefined && M.plan.credits > M.left);
    async function run() {
      if (blocked.value) return;
      M.running = true; M.stop = false; M.finished = false;
      let prevRid = '';
      for (const it of M.plan.items) {
        if (M.stop) break;
        if (M.state[it.line] === 'done') { prevRid = ''; continue; }
        M.state[it.line] = 'busy'; M.msg[it.line] = '';
        for (let tries = 0; ; tries++) {
          try {
            const d = await api('POST', '/api/voice/generate', { line: it.line, use: true, conversation: S.voiceMissing.conversation || undefined,
              text: it.text, voiceId: it.voiceId, voiceName: it.voiceName, modelId: it.modelId, settings: it.settings,
              previousRequestIds: it.followsPrevious && prevRid ? [prevRid] : [] });
            M.state[it.line] = 'done'; M.done++; prevRid = d.requestId || ''; setTags(d.tags);
            if (d.creditsLeft !== null && d.creditsLeft !== undefined) { M.left = d.creditsLeft; if (V.account) V.account.left = d.creditsLeft; }
            break;
          } catch (e) {
            const kind = e.data?.errors?.kind || '';
            if (kind === 'busy' && tries < 3 && !M.stop) { M.msg[it.line] = T('ElevenLabs is busy; trying again in a moment…'); await sleep(4000 * (tries + 1)); continue; }
            M.state[it.line] = 'bad'; M.msg[it.line] = e.message; M.failed++; prevRid = '';
            if (STOP_KINDS.includes(kind)) M.stop = true;     // the same would happen for every line
            break;
          }
        }
      }
      M.running = false; M.finished = true;
      S.recVersion++; loadRecordings(); loadConvs().catch(() => {});
    }
    function close() { if (M.running) { M.stop = true; return; } S.voiceMissing = null; }
    const stateText = (it) => ({ busy: T('making…'), done: T('done'), bad: T('not made') })[M.state[it.line]] || '';
    return { S, V, M, dlg, where, todo, blocked, tooMuch, run, close, stateText, num, whoName, openVoiceAccount };
  },
  template: `<div class="scrim" @click="!M.running && close()"></div>
  <div class="modal dialog vmissing" ref="dlg" tabindex="-1" role="dialog" aria-label="Make the missing voices" @keydown.esc="close">
    <header><b>Make the missing voices</b><span class="spacer"></span><button class="btn ghost icon" @click="close" :aria-label="M.running ? 'Stop after this line' : 'Close'" :title="M.running ? 'Stop after this line' : 'Close (Esc)'"><Icon name="x" /></button></header>
    <div class="body">
      <div class="note bad" v-if="M.err">{{ M.err }}</div>
      <div class="loading" v-else-if="!M.plan" style="height:auto; padding:28px 0">Looking for lines without a voice…</div>
      <template v-else>
        <p v-if="!M.plan.items.length">Every custom line in {{ where }} has its voice. Nothing to make.</p>
        <template v-else>
          <p>{{ M.plan.items.length === 1 ? 'One custom line' : M.plan.items.length + ' custom lines' }} in {{ where }} {{ M.plan.items.length === 1 ? 'has' : 'have' }} no voice yet. They are made one after another, in order, each with its character's voice and following on from the lines around it; each take becomes its line's sound.</p>
          <div class="note" v-if="!V.st?.connected">Connect your ElevenLabs account first. <a href="#" @click.prevent="openVoiceAccount">Open Account</a></div>
          <div class="note" v-for="(pr, i) in M.plan.problems" :key="i">{{ pr }} <a v-if="pr.includes('Character voices')" href="#" @click.prevent="S.voiceMissing = null; S.packFocus = { pack: '#voices', vtab: 'characters' }; S.tab = 'packs'">Open Character voices</a></div>
          <ol class="vm-list">
            <li v-for="it in M.plan.items" :key="it.line" class="vm-row" :class="M.state[it.line]">
              <span class="vm-state" :title="stateText(it)"><span v-if="M.state[it.line] === 'busy'" class="spin"></span><Icon v-else-if="M.state[it.line] === 'done'" name="check" /><Icon v-else-if="M.state[it.line] === 'bad'" name="alert-circle" /><span v-else class="vm-dot"></span></span>
              <span class="recspeaker" :data-who="it.speaker">{{ whoName(it.speaker) }}</span>
              <span class="vm-txt"><span class="vm-line" :title="it.text">{{ it.text || '(no caption written)' }}</span><span class="small faint">{{ it.voiceName || 'no voice picked' }} · {{ it.modelName }} · {{ num(it.characters) }} characters</span><span class="small" :class="M.state[it.line] === 'bad' ? 'err' : 'faint'" v-if="M.msg[it.line]">{{ M.msg[it.line] }}</span></span>
            </li>
          </ol>
          <div class="vm-sum">
            <span>About <b>{{ num(M.plan.credits) }} credits</b> for {{ num(M.plan.characters) }} characters<template v-if="M.left !== null && M.left !== undefined">; {{ num(M.left) }} left on your account</template>.</span>
            <span class="warn-text" v-if="tooMuch">That is more than you have left: the last lines would be refused.</span>
          </div>
          <div class="note ok" v-if="M.finished && !M.failed">Made {{ M.done === 1 ? 'one voice' : M.done + ' voices' }}. Listen to them on the Packs tab, then install into the game to hear them there.</div>
          <div class="note bad" v-else-if="M.finished && M.failed">{{ M.failed === 1 ? 'One line was' : M.failed + ' lines were' }} not made; the reason is under each. {{ M.done ? 'The others have their voice.' : '' }}</div>
          <div class="row-actions">
            <span class="spacer"></span>
            <button type="button" class="btn ghost" @click="close">{{ M.running ? 'Stop after this line' : (M.finished ? 'Close' : 'Cancel') }}</button>
            <button type="button" class="btn primary" v-if="todo.length" :disabled="blocked || M.running" @click="run"><span class="spin" v-if="M.running"></span><Icon v-else name="wave" />{{ M.running ? 'Making ' + (M.done + 1) + ' of ' + M.plan.items.length + '…' : (M.finished ? 'Try the rest again' : 'Make ' + (todo.length === 1 ? 'the voice' : todo.length + ' voices')) }}</button>
          </div>
        </template>
      </template>
    </div>
  </div>`,
};

// ---------------------------------------------------------------------------------------------- a written line (its voice comes later)
const WriteLineDialog = {
  components: { TagText },
  setup() {
    // S.writeLine.caption: the words typed in a line search that found nothing (web tool 0.4.0)
    const w = reactive({ speaker: S.writeLine?.speaker || 'Kliff', caption: S.writeLine?.caption || '', busy: false, err: '' });
    const box = ref(null);
    onMounted(() => { if (!V.st) vStatus(); nextTick(() => { const el = box.value?.ta; el?.focus(); if (el && w.caption) el.setSelectionRange(w.caption.length, w.caption.length); }); });
    async function add(thenVoice) {
      if (!w.caption.trim()) return;
      w.busy = true; w.err = '';
      try {
        const rec = await api('POST', '/api/recordings/write', { speaker: w.speaker, caption: w.caption, lang: 'eng', pack: S.writeLine.pack });
        const job = S.writeLine; S.writeLine = null;
        if (rec.voiceText) vTags();
        // the new line is known to the page at once; the full list comes again in the background (web tool 0.4.0: the
        // page waited for every custom line and the install state of each before the line showed where it was written)
        if (!S.recordings.some(r => r.id === rec.id)) S.recordings = S.recordings.concat([rec]);
        S.recVersion++; loadRecordings();
        if (job.onDone) await job.onDone(rec);
        if (thenVoice) S.voiceLine = { rec, conversation: job.conversation || '' };
        else toast(job.doneText || T('Wrote the custom line. It goes to the game once it has a voice.'));
      } catch (e) { w.err = e.message; }
      w.busy = false;
    }
    return { S, w, box, add, MAIN, whoName, whoKey, packName };
  },
  template: `<div class="scrim" @click="S.writeLine = null"></div>
  <div class="modal dialog vwrite" role="dialog" aria-label="Write a line" @keydown.esc="S.writeLine = null">
    <header><b>Write a line</b><span class="spacer"></span><button class="btn ghost icon" @click="S.writeLine = null" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body">
      <p class="small muted">A custom line in “{{ packName(S.writeLine.pack) }}” that is only written so far. Make its voice with ElevenLabs now or later, or give it a sound file; until then nothing that uses it goes to the game.</p>
      <label class="field"><span>Who says it</span><WhoSelect v-model="w.speaker" label="Who says it" /></label>
      <label class="field"><span>What is said</span><TagText ref="box" class="vwrite-text" rows="3" v-model="w.caption" :speaker="w.speaker" maxlength="1000" placeholder="The words, as the caption shows them" />
        <span class="hint">Audio tags such as [calm] go to its voice only; the caption shows the words without them. Type [ to pick one.</span></label>
      <div class="err" v-if="w.err">{{ w.err }}</div>
      <div class="row-actions"><span class="spacer"></span>
        <button type="button" class="btn" :disabled="w.busy || !w.caption.trim()" @click="add(false)">Add the line</button>
        <button type="button" class="btn primary" :disabled="w.busy || !w.caption.trim()" @click="add(true)"><Icon name="wave" />Add it and make its voice…</button>
      </div>
    </div>
  </div>`,
};

// ---------------------------------------------------------------------------------------------- the Voices part of the Packs tab
// ---------------------------------------------------------------------------------------------- copy a game voice
const SAMPLE_LENGTHS = [
  { s: 60, name: T('1 minute') }, { s: 120, name: T('2 minutes'), best: true }, { s: 180, name: T('3 minutes') }, { s: 0, name: T('Up to 5 MB') },
];
const SAMPLE_GROUPS = { main: T('You play them'), named: T('Named characters'), people: T('People and enemies'), other: T('Others') };
const VoiceSampler = {
  emits: ['tab'],
  setup() {
    const W = reactive({ all: null, info: null, err: '', q: '', voice: null, style: 'talk', length: 120, list: null, sel: {}, loading: false, open: false,
      busy: false, file: null, name: '', rights: false, making: false, made: null, makeErr: '', makeKind: '', used: '' });
    let no = 0;
    const lang = voiceLang;
    onMounted(async () => {
      try { W.info = await get('/api/voice/samples/voices?' + qs({ lang: lang() })); W.all = W.info.items; }
      catch (e) { W.err = e.message; }
    });
    const groups = computed(() => {
      const w = W.q.toLowerCase().split(/\s+/).filter(Boolean);
      const hit = (W.all || []).filter(v => w.every(x => v.name.toLowerCase().includes(x)));
      return Object.entries(SAMPLE_GROUPS).map(([id, name]) => ({ id, name, items: hit.filter(v => v.group === id) })).filter(g => g.items.length);
    });
    const nHits = computed(() => groups.value.reduce((n, g) => n + g.items.length, 0));
    function forget() { W.file = null; W.made = null; W.makeErr = ''; W.rights = false; W.used = ''; }
    async function pick(v) { W.voice = v; W.style = 'talk'; W.name = v.name; W.open = false; await load(); }
    function another() { stopAll(); forget(); W.voice = null; W.list = null; }
    async function load() {
      const me = ++no; forget(); stopAll(); W.loading = true; W.err = '';
      try {
        const d = await get('/api/voice/samples/lines?' + qs({ voice: W.voice.voice, style: W.style, lang: lang() }));
        if (me !== no) return;
        W.list = d; tick();
      } catch (e) { if (me === no) W.err = e.message; }
      if (me === no) W.loading = false;
    }
    // from the best line down, until the length asked for is reached
    const gap = computed(() => W.info?.pauseMs || 450);
    function tick() {
      const want = (W.length || W.info.maxSeconds) * 1000, sel = {};
      let t = 0;
      for (const x of W.list.items) {
        if (t >= want) break;
        if (!W.length && t + x.ms + gap.value > want) continue;
        sel[x.id] = true; t += x.ms + gap.value;
      }
      W.sel = sel;
    }
    watch(() => W.style, () => { if (W.voice) load(); });
    watch(() => W.length, () => { if (W.list) { forget(); tick(); } });
    const ticked = computed(() => (W.list?.items || []).filter(x => W.sel[x.id]));
    const total = computed(() => ticked.value.reduce((n, x) => n + x.ms + gap.value, 0) / 1000);
    const over = computed(() => W.info && total.value > W.info.maxSeconds);
    const clock = (s) => Math.floor(s / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0');
    const mb = (b) => (b / 1e6).toFixed(1) + ' MB';
    function toggle(x) { const f = W.file; if (W.sel[x.id]) delete W.sel[x.id]; else W.sel[x.id] = true; if (f) forget(); }
    const few = computed(() => W.list && !W.loading && W.list.items.reduce((n, x) => n + x.ms, 0) < 60000);
    async function make() {
      W.busy = true; W.err = ''; forget(); stopAll();
      try { W.file = await api('POST', '/api/voice/samples', { voice: W.voice.voice, lines: ticked.value.map(x => x.id), lang: lang() }); }
      catch (e) { W.err = e.message; }
      W.busy = false;
    }
    async function create() {
      W.making = true; W.makeErr = '';
      try {
        W.made = await api('POST', `/api/voice/samples/${W.file.id}/create`, { name: W.name.trim() || W.voice.name, rights: W.rights });
        toast(T('Made the voice “') + W.made.name + T('” in your ElevenLabs account.'));
      } catch (e) { W.makeErr = e.message; W.makeKind = e.data?.errors?.kind || ''; }
      W.making = false;
    }
    async function useFor(sp) {
      if (!sp) return;
      try {
        const d = await api('PUT', '/api/voice/characters', { [sp]: { voiceId: W.made.voiceId, voiceName: W.made.name } });
        V.st.characters = d.characters; W.used = sp;
        toast(whoName(sp) + T(' now speaks with “') + W.made.name + '”.');
      } catch (e) { toast(e.message, true); }
    }
    return { W, V, S, SAMPLE_LENGTHS, groups, nHits, pick, another, make, create, useFor, toggle, tick, forget, ticked, total, over, few, clock, mb, secs, num,
      player, playUrl, MAIN, whoName, whoKey, connected: computed(() => !!V.st?.connected) };
  },
  template: `<div class="vsample">
    <SoundNote>To put a character's own lines into a file, the studio needs the sound program.</SoundNote>
    <div class="note bad" v-if="W.err">{{ W.err }}</div>
    <template v-if="!W.voice">
      <div class="searchfield"><Icon name="search" /><input type="search" v-model="W.q" placeholder="Find a character: Alustin, soldier, woman…" aria-label="Find a character"></div>
      <div class="loading" v-if="!W.all && !W.err" style="height:auto; padding:20px 0">Loading the game's voices…</div>
      <div class="vs-people" v-if="W.all">
        <section v-for="g in groups" :key="g.id">
          <h4 class="eyebrow">{{ g.name }}</h4>
          <div class="vs-grid">
            <button v-for="v in g.items" :key="v.voice" type="button" class="vs-who" :disabled="v.seconds < 10" @click="pick(v)" :title="v.seconds < 10 ? 'Too few spoken words to copy this voice' : ''">
              <b class="ellip">{{ v.name }}</b><span>{{ num(v.lines) }} lines · {{ clock(v.seconds) }}</span></button>
          </div>
        </section>
        <div v-if="!nHits" class="small muted">No character matches.</div>
      </div>
    </template>

    <template v-else>
      <div class="vs-picked">
        <span class="vavatar" aria-hidden="true">{{ W.voice.name.charAt(0) }}</span>
        <b class="vacc-name">{{ W.voice.name }}</b><button type="button" class="btn ghost sm" :disabled="W.busy || W.making" @click="another">Another character</button>
      </div>
      <div class="vs-choices">
        <div class="vs-choice" role="group" aria-label="Which lines"><span class="lbl-like">Which lines</span>
          <div class="quick"><button v-for="st in W.info.styles" :key="st.id" type="button" :class="{on: W.style === st.id}" :aria-pressed="W.style === st.id" :disabled="W.busy || W.making" @click="W.style = st.id">{{ st.name }}</button></div></div>
        <div class="vs-choice" role="group" aria-label="How long"><span class="lbl-like">How long</span>
          <div class="quick"><button v-for="l in SAMPLE_LENGTHS" :key="l.s" type="button" :class="{on: W.length === l.s}" :aria-pressed="W.length === l.s" :disabled="W.busy || W.making" @click="W.length = l.s">{{ l.name }}</button></div></div>
      </div>
      <p class="hint" style="margin:0">ElevenLabs copies a voice best from 1 to 2 minutes of clear speech, and says more than 3 can make it worse. A longer file is for other services.</p>
      <div class="loading" v-if="W.loading" style="height:auto; padding:14px 0">Loading the lines…</div>
      <template v-else-if="W.list">
        <div class="note" v-if="!W.list.items.length">This character has no such lines. Pick “Everything”.</div>
        <div class="note" v-else-if="few">There is less than a minute of these lines, so the copy may sound less like them.<template v-if="W.style !== 'any'"> “Everything” may have more.</template></div>
        <div class="vs-lines" v-if="W.list.items.length">
          <button type="button" class="btn ghost sm" :class="{open: W.open}" :aria-expanded="W.open" @click="W.open = !W.open"><Icon name="chevron-right" />{{ num(ticked.length) }} lines ticked · about {{ clock(total) }}</button>
          <div class="vs-list" v-if="W.open">
            <div v-for="x in W.list.items" :key="x.id" class="vs-line">
              <button type="button" class="btn icon play sm" :class="{on: player.id === 'vsl:' + x.id}" @click="playUrl('vsl:' + x.id, '/api/audio/' + x.id + '?lang=' + (S.info?.settings?.voiceLang || 'en'))" title="Listen" aria-label="Listen"><Icon :name="player.id === 'vsl:' + x.id && !player.loading ? 'stop' : 'play'" /></button>
              <label class="check"><input type="checkbox" :checked="!!W.sel[x.id]" :disabled="W.busy || W.making" @change="toggle(x)"><span>{{ x.text }}</span></label>
              <span class="small faint">{{ secs(x.ms) }}</span>
            </div>
          </div>
        </div>
        <div class="note" v-if="over">That is more than fits in 5 MB. The last lines will be left out.</div>
        <div class="row-actions" v-if="!W.file"><button type="button" class="btn primary" :disabled="W.busy || !ticked.length" @click="make"><span v-if="W.busy" class="spin"></span><Icon v-else name="wave" />{{ W.busy ? 'Making the file…' : 'Make the file' }}</button></div>
      </template>

      <section class="vs-file" v-if="W.file">
        <div class="vs-filehead">
          <button type="button" class="btn icon play" :class="{on: player.id === 'vs:' + W.file.id}" @click="playUrl('vs:' + W.file.id, W.file.audio)" title="Listen" aria-label="Listen to the file"><Icon :name="player.id === 'vs:' + W.file.id && !player.loading ? 'stop' : 'play'" /></button>
          <div class="vs-filetxt"><b>{{ W.file.fileName }}</b><span class="vtake-meta">{{ clock(W.file.seconds) }} · {{ mb(W.file.bytes) }} · {{ W.file.lines.length }} lines<template v-if="W.file.leftOut"> · {{ W.file.leftOut }} had no room</template><template v-if="W.file.unreadable"> · {{ W.file.unreadable }} could not be read</template></span></div>
          <a class="btn" :href="W.file.download"><Icon name="download" />Download</a>
        </div>
        <div class="vs-eleven">
          <h4 class="eyebrow">Make it an ElevenLabs voice</h4>
          <div v-if="W.made" class="vs-made">
            <p style="margin:0"><Icon name="check" /> “{{ W.made.name }}” is in your ElevenLabs voices.<template v-if="W.made.needsVerification"> ElevenLabs asks you to verify it on elevenlabs.io before it can speak.</template></p>
            <div class="row-actions">
              <WhoSelect placeholder="Use for…" :suggest="W.voice.name" @update:model-value="useFor" label="Use it for a character" />
              <button type="button" class="btn" @click="$emit('tab', 'make')"><Icon name="wave" />Make a line with it</button>
              <button type="button" class="btn ghost" @click="another">Copy another voice</button>
            </div>
          </div>
          <div v-else-if="!connected" class="small">Connect your account to make the voice from here, or download the file and add it on elevenlabs.io under Voices. <a href="#" @click.prevent="$emit('tab', 'account')">Open Account</a></div>
          <template v-else>
            <label class="field"><span>Name of the voice</span><input type="text" v-model="W.name" maxlength="100" :disabled="W.making"></label>
            <label class="check vs-rights"><input type="checkbox" v-model="W.rights" :disabled="W.making"><span>I have the right and the consent to copy this voice. ElevenLabs asks this of everyone. These lines were spoken by a real actor.</span></label>
            <div class="note bad" v-if="W.makeErr">{{ W.makeErr }} <a v-if="W.makeKind === 'permission' || W.makeKind === 'key'" href="#" @click.prevent="$emit('tab', 'account')">Open Account</a></div>
            <div class="row-actions"><button type="button" class="btn primary" :disabled="!W.rights || W.making" @click="create"><span v-if="W.making" class="spin"></span><Icon v-else name="mic" />{{ W.making ? 'Sending it to ElevenLabs…' : 'Make the voice in ElevenLabs' }}</button><span class="small muted">Sends this file to ElevenLabs.</span></div>
          </template>
        </div>
      </section>
    </template>
  </div>`,
};

const VoiceHub = {
  components: { VoiceSampler, VoiceGen, VoiceChoice, VoiceSliders, VoiceBrowser, PreviewButton },
  props: { start: String },
  setup(p) {
    const H = reactive({ tab: p.start || lsGet('cdb.vtab', 'make'), keyIn: '', busy: false, note: '', open: {}, takes: null, hist: null, histErr: '', histSel: {}, histBusy: false, q: '' });
    watch(() => H.tab, (v) => { lsSet('cdb.vtab', v); if (v === 'history') loadTakes(); });
    watch(() => p.start, (v) => { if (v) H.tab = v; });
    onMounted(async () => {
      await vStatus();
      if (!V.st?.connected) { if (H.tab !== 'sample') H.tab = 'account'; }
      else { vAccount(); vModels(); vPreviews(); }
      if (H.tab === 'history') loadTakes();
    });
    const connected = computed(() => !!V.st?.connected);
    // ------------------------------------------------ account
    async function connect() {
      H.busy = true; H.note = '';
      try {
        const d = await api('POST', '/api/voice/key', { key: H.keyIn });
        H.keyIn = ''; V.st = d; V.account = d.account || null; H.note = d.note || '';
        V.models = null; vModels(true); previewsAsked = false; vPreviews();
        toast(T('Connected to ElevenLabs.'));
      } catch (e) { toast(e.message, true); }
      H.busy = false;
    }
    async function recheck() {
      H.busy = true;
      try { V.account = await api('POST', '/api/voice/check'); await vStatus(); V.models = null; vModels(true); toast(T('Checked again.')); }
      catch (e) { toast(e.message, true); }
      H.busy = false;
    }
    async function disconnect() {
      if (!confirm(T('Disconnect your ElevenLabs account? The key is removed from this PC. Your takes and the voices of your lines stay.'))) return;
      try { V.st = await api('DELETE', '/api/voice/key'); V.account = null; V.models = null; toast(T('Disconnected. The key was removed from this PC.')); }
      catch (e) { toast(e.message, true); }
    }
    const usedPct = computed(() => (V.account?.limit ? Math.min(100, Math.round(V.account.used / V.account.limit * 100)) : 0));
    const low = computed(() => V.account?.limit && V.account.left / V.account.limit < 0.1);
    const resetText = computed(() => (V.account?.resetAt ? new Date(V.account.resetAt * 1000).toLocaleDateString([], { day: 'numeric', month: 'long', year: 'numeric' }) : ''));
    const perms = computed(() => V.account?.permissions || V.st?.permissions || []);
    // ------------------------------------------------ character voices
    const saving = {};
    async function saveChar(sp, changes) {
      V.st.characters[sp] = Object.assign({}, charOf(sp), changes);
      clearTimeout(saving[sp]);
      saving[sp] = setTimeout(async () => {
        try { const d = await api('PUT', '/api/voice/characters', { [sp]: V.st.characters[sp] }); V.st.characters = d.characters; }
        catch (e) { toast(e.message, true); }
      }, 350);
    }
    const charOf = (sp) => V.st.characters[sp] || V.st.newCharacter;
    const charModel = (sp) => vModel(charOf(sp).modelId);
    const nSet = computed(() => sayers().filter(sp => V.st?.characters?.[sp]?.voiceId).length);
    const linesOf = (sp) => S.recordings.filter(r => whoKey(r) === sp).length;
    const addPerson = () => { S.addPerson = {}; };
    async function dropPerson(sp) {
      clearTimeout(saving[sp]);
      try { const d = await api('PUT', '/api/voice/characters', { [sp]: null }); V.st.characters = d.characters; toast(T('Took ') + whoName(sp) + T(' off the list.')); }
      catch (e) { toast(e.message, true); }
    }
    // ------------------------------------------------ history
    async function loadTakes() { try { H.takes = (await get('/api/voice/takes')).items; } catch (e) { toast(e.message, true); } }
    const takes = computed(() => {
      const w = H.q.toLowerCase().split(/\s+/).filter(Boolean);
      return (H.takes || []).filter(t => w.every(x => ((t.text || '') + ' ' + (t.voiceName || '') + ' ' + (t.modelName || '')).toLowerCase().includes(x)));
    });
    const recName = (id) => S.recordings.find(r => r.id === id)?.name || T('a deleted line');
    function useForLine(t) {
      const mine = S.recordings.filter(r => !r.readOnly);
      const groups = S.packs.filter(x => !x.readOnly).map(x => x.id);
      S.choose = { title: T('Use the take for a custom line'), icon: 'lines',
        intro: T('The take becomes the line’s sound, converted like an upload. Its caption stays as it is.'),
        none: T('You have no custom lines in your packs yet.'),
        items: mine.slice().sort((a, b) => groups.indexOf(a.pack) - groups.indexOf(b.pack)).map(r => ({ id: r.id, name: r.name, sub: whoName(whoKey(r)) + (r.noSound ? T(' · no voice yet') : ''), group: packName(r.pack) })),
        onPick: async (rid) => {
          try {
            const d = await api('POST', `/api/voice/takes/${t.id}/use`, { line: rid });
            Object.assign(t, d.take); S.recVersion++; loadRecordings();
            toast(T('“') + d.line.name + T('” now speaks with this take. Install into the game to hear it there.'));
          } catch (e) { toast(e.message, true); }
        } };
    }
    function newLineFrom(t) {
      const mine = S.packs.filter(x => !x.readOnly);
      const sp = t.speaker || 'Kliff';
      S.choose = { title: T('Make it a custom line'), icon: 'layers', items: mine.map(x => ({ id: x.id, name: x.name, sub: x.on ? '' : T('switched off') })),
        intro: T('A new custom line said by ') + whoName(sp) + T(', with this take as its sound and its words (without audio tags) as the caption. Pick its pack; change who says it on the Packs tab.'),
        none: T('You have no packs of your own.'),
        onPick: async (pid) => {
          try {
            const d = await api('POST', `/api/voice/takes/${t.id}/new-line`, { pack: pid, speaker: sp, lang: 'eng' });
            Object.assign(t, d.take); S.recVersion++; loadRecordings();
            toast(T('Made the custom line “') + d.line.name + T('” in “') + packName(pid) + '”.');
          } catch (e) { toast(e.message, true); }
        } };
    }
    async function delTake(t) {
      if (!confirm(T('Delete this take? Its sound is removed from this PC. A line that already uses it keeps its sound.'))) return;
      try { await api('DELETE', `/api/voice/takes/${t.id}`); H.takes = H.takes.filter(x => x.id !== t.id); } catch (e) { toast(e.message, true); }
    }
    async function loadHist(more) {
      H.histBusy = true; H.histErr = '';
      try {
        const d = await get('/api/voice/history' + (more && H.hist?.last ? '?after=' + encodeURIComponent(H.hist.last) : ''));
        H.hist = more ? { items: H.hist.items.concat(d.items), more: d.more, last: d.last } : d;
      } catch (e) { H.histErr = e.message; }
      H.histBusy = false;
    }
    const histPicked = computed(() => (H.hist?.items || []).filter(h => H.histSel[h.id] && !h.imported).map(h => h.id));
    async function importHist() {
      H.histBusy = true;
      try {
        const d = await api('POST', '/api/voice/history/import', { ids: histPicked.value });
        H.histSel = {}; await loadTakes(); await loadHist(false);
        toast(d.items.length === 1 ? T('Brought in one take.') : T('Brought in ') + d.items.length + T(' takes.'));
        if (d.problems.length) toast(d.problems[0], true);
      } catch (e) { toast(e.message, true); }
      H.histBusy = false;
    }
    return { S, V, H, VTABS, connected, connect, recheck, disconnect, usedPct, low, resetText, perms, saveChar, charModel, nSet, sayers, charOf, linesOf, addPerson, dropPerson,
      takes, recName, useForLine, newLineFrom, delTake, loadHist, histPicked, importHist, num, secs, whenText, planName, modelHint,
      MAIN, whoName, whoKey, player, playUrl };
  },
  template: `<div class="vhub">
    <div class="title"><h1 class="title-h">Voices</h1><span class="chip" v-if="connected && V.account?.plan">{{ planName(V.account.plan) }}</span><span class="saved" v-if="connected">Connected to ElevenLabs</span></div>
    <p class="summary">Make the spoken lines of your custom lines with ElevenLabs, on your own account: pick a voice for each character, write or keep the line's words, listen to the takes and keep the best one. The take you keep is converted like an uploaded file.</p>
    <nav class="vtabs" aria-label="Voices">
      <button v-for="t in VTABS" :key="t.id" type="button" :class="{on: H.tab === t.id}" :aria-current="H.tab === t.id ? 'page' : null" @click="H.tab = t.id"><Icon :name="t.icon" />{{ t.name }}</button>
    </nav>

    <div class="note" v-if="!connected && H.tab !== 'account' && H.tab !== 'sample'">Connect your ElevenLabs account first. <a href="#" @click.prevent="H.tab = 'account'">Open Account</a></div>

    <!-- make a voice -->
    <div class="card vcard" v-if="H.tab === 'make'">
      <h3>Make a voice <span class="small">write it, pick the voice, listen to the takes</span></h3>
      <VoiceGen v-if="connected" speaker="Kliff" />
    </div>

    <!-- character voices -->
    <div class="card vcard" v-else-if="H.tab === 'characters'">
      <h3>Character voices <span class="small">{{ nSet }} of {{ sayers().length }} have a voice</span></h3>
      <p class="hint" style="margin:0">Each line a character says is made with their voice, model and settings, unless you pick another voice for that one line. Kliff, Damiane and Oongka keep their own voices in the game's own lines; these are for your custom lines. Add anyone else in the game by name. They speak in dialogues that start when someone says something: their lines come from whoever the dialogue answers.</p>
      <div class="vchars" v-if="V.st">
        <div v-for="sp in sayers()" :key="sp" class="vchar" :data-who="sp">
          <div class="vchar-who"><span class="who-mark"></span><b>{{ whoName(sp) }}</b>
            <button v-if="!MAIN.includes(sp)" type="button" class="btn ghost icon sm" :disabled="linesOf(sp) > 0" @click="dropPerson(sp)" :title="linesOf(sp) ? 'Says ' + linesOf(sp) + (linesOf(sp) === 1 ? ' custom line' : ' custom lines') + ', so they stay on the list' : 'Take off the list'" :aria-label="'Take ' + whoName(sp) + ' off the list'"><Icon name="x" /></button></div>
          <VoiceChoice :voice-id="charOf(sp).voiceId" :voice-name="charOf(sp).voiceName" :title="'Voice for ' + whoName(sp)" @pick="v => saveChar(sp, v)" />
          <label class="field vchar-model"><span class="sr-only">Model for {{ whoName(sp) }}</span>
            <select :value="charOf(sp).modelId" @change="saveChar(sp, {modelId: $event.target.value})" :disabled="!V.models" :aria-label="'Model for ' + whoName(sp)">
              <option v-for="m in (V.models?.items || [])" :key="m.id" :value="m.id">{{ m.name }}</option></select></label>
          <button type="button" class="btn ghost sm vchar-more" :class="{open: H.open[sp]}" :aria-expanded="!!H.open[sp]" @click="H.open[sp] = !H.open[sp]"><Icon name="chevron-right" />Voice settings</button>
          <div class="vchar-settings" v-if="H.open[sp]">
            <span class="hint">{{ modelHint(charModel(sp)) }}</span>
            <VoiceSliders :model-value="charOf(sp).settings" :model="charModel(sp)" @update:model-value="v => saveChar(sp, {settings: v})" />
          </div>
        </div>
        <div class="row-actions"><button type="button" class="btn" @click="addPerson"><Icon name="plus" />Add a character</button></div>
      </div>
    </div>

    <!-- the voices of the account, the Voice Library -->
    <div class="card vcard" v-else-if="H.tab === 'voices'">
      <h3>Voices <span class="small">yours, and the Voice Library that people share on ElevenLabs</span></h3>
      <p class="hint" style="margin:0">Voices you made or saved on elevenlabs.io are under My voices. Add a Voice Library voice to use it; “Use for…” makes it a character's voice.</p>
      <VoiceBrowser v-if="connected" />
    </div>

    <!-- a character's own lines as one file, and a voice made from it -->
    <div class="card vcard" v-else-if="H.tab === 'sample'">
      <h3>Copy a game voice <span class="small">a character's own lines in one file, to teach a voice service how they sound</span></h3>
      <VoiceSampler @tab="t => H.tab = t" />
    </div>

    <!-- what was made -->
    <div class="card vcard" v-else-if="H.tab === 'history'">
      <h3>History <span class="small">every take made here, kept on this PC so nothing is paid for twice</span></h3>
      <div class="searchfield" v-if="H.takes && H.takes.length > 6"><Icon name="search" /><input type="search" v-model="H.q" placeholder="Find by words, voice or model…" aria-label="Find a take"></div>
      <div class="loading" v-if="!H.takes" style="height:auto; padding:20px 0">Loading…</div>
      <div v-else-if="!H.takes.length" class="small muted">Nothing made yet. Takes appear here as soon as you make them, for every line.</div>
      <div class="vtakes" v-else>
        <div v-for="t in takes" :key="t.id" class="vtake">
          <button type="button" class="btn icon play sm" :class="{on: player.id === 'tk:' + t.id && !player.seq}" @click="playUrl('tk:' + t.id, t.audio)" title="Listen" aria-label="Listen"><Icon :name="player.id === 'tk:' + t.id && !player.seq ? 'stop' : 'play'" /></button>
          <div class="vtake-txt">
            <div class="vtake-line" :title="t.text">{{ t.text }}</div>
            <div class="vtake-meta">{{ secs(t.durationMs || 0) }} · {{ t.voiceName || 'voice' }} · {{ t.modelName }} · {{ whenText(Date.parse(t.createdAt)) }}<template v-if="t.source === 'elevenlabs'"> · brought in from elevenlabs.io</template></div>
            <div class="small" v-if="t.usedBy.length"><span class="faint">Sound of </span><template v-for="(rid, k) in t.usedBy" :key="rid">{{ k ? ', ' : '' }}<a href="#" @click.prevent="S.packFocus = { pack: S.recordings.find(r => r.id === rid)?.pack, line: rid }">“{{ recName(rid) }}”</a></template></div>
          </div>
          <div class="vtake-tools">
            <button type="button" class="btn sm" @click="useForLine(t)"><Icon name="lines" />Use for a line…</button>
            <button type="button" class="btn sm ghost" @click="newLineFrom(t)" title="A new custom line with this take as its sound"><Icon name="plus" /><span class="hide-md">New custom line…</span></button>
            <a class="btn ghost icon sm" :href="t.download" title="Download this take" aria-label="Download this take"><Icon name="download" /></a>
            <button type="button" class="btn ghost icon sm danger" @click="delTake(t)" title="Delete this take" aria-label="Delete this take"><Icon name="trash" /></button>
          </div>
        </div>
      </div>
      <div class="vimport" v-if="connected">
        <h4 class="eyebrow">Made on elevenlabs.io</h4>
        <p class="hint" style="margin:0">Bring in what you made on the ElevenLabs website, to listen to here or to use for a line. Bringing it in makes nothing new.</p>
        <div class="row-actions" v-if="!H.hist"><button type="button" class="btn" :disabled="H.histBusy" @click="loadHist(false)"><Icon name="download" />Show what I made there</button></div>
        <div class="note bad" v-if="H.histErr">{{ H.histErr }}</div>
        <template v-if="H.hist">
          <div v-if="!H.hist.items.length" class="small muted">Nothing there yet.</div>
          <label v-for="h in H.hist.items" :key="h.id" class="vhist" :class="{done: h.imported}">
            <input type="checkbox" :disabled="h.imported" :checked="h.imported || !!H.histSel[h.id]" @change="H.histSel[h.id] = $event.target.checked">
            <span class="vtake-line" :title="h.text">{{ h.text }}</span>
            <span class="vtake-meta">{{ h.voiceName }} · {{ h.dateUnix ? whenText(h.dateUnix * 1000) : '' }}{{ h.imported ? ' · brought in' : '' }}</span>
          </label>
          <div class="row-actions">
            <button type="button" class="btn primary" :disabled="!histPicked.length || H.histBusy" @click="importHist"><Icon name="download" />{{ histPicked.length ? 'Bring in ' + histPicked.length : 'Tick what to bring in' }}</button>
            <button type="button" class="btn ghost" v-if="H.hist.more" :disabled="H.histBusy" @click="loadHist(true)">Show older</button>
          </div>
        </template>
      </div>
    </div>

    <!-- account -->
    <div class="card vcard" v-else>
      <h3>Account</h3>
      <template v-if="!connected">
        <p class="vacc-intro">Connect your ElevenLabs account with a key from it. ElevenLabs has no sign-in for other programs, so a key you make there is how the studio works for you; you pay ElevenLabs for what you make.</p>
        <ol class="vsteps">
          <li><a :href="V.st?.keysPage || 'https://elevenlabs.io/app/developers/api-keys'" target="_blank" rel="noopener noreferrer">Open the key page on elevenlabs.io</a> and sign in.</li>
          <li>Create a key. If you restrict what it may do, allow what the list below needs.</li>
          <li>Copy it and paste it here.</li>
        </ol>
        <label class="field"><span>Your ElevenLabs key</span><span class="row-actions vkey"><input type="password" autocomplete="off" v-model="H.keyIn" placeholder="Paste your key" style="flex:1; min-width:220px" @keydown.enter="H.keyIn && connect()">
          <button type="button" class="btn primary" :disabled="!H.keyIn.trim() || H.busy" @click="connect"><span class="spin" v-if="H.busy"></span>Connect</button></span></label>
        <div class="hint">Saved on this PC only, protected by Windows, next to your translation key. It is never put in the game folder, in shared files or in this page. ElevenLabs gets only the words to speak, the voice and its settings.</div>
      </template>
      <template v-else>
        <div class="vacc">
          <div class="vacc-who"><span class="vacc-name">{{ V.account?.name || 'Your ElevenLabs account' }}</span><span class="small faint">key ending in {{ V.st.key.last4 }}</span></div>
          <div class="note" v-if="V.account?.hidden">Your key does not allow “User: Read”, so the plan and the credits cannot be shown. Making voices still works.</div>
          <div class="note bad" v-else-if="V.accountErr">{{ V.accountErr }}</div>
          <div class="vmeter" v-else-if="V.account && V.account.limit">
            <div class="vmeter-nums"><b>{{ num(V.account.left) }}</b><span>credits left of {{ num(V.account.limit) }} this month</span><Help k="credits" /></div>
            <div class="vmeter-bar" :class="{low}" role="meter" :aria-valuenow="V.account.used" aria-valuemin="0" :aria-valuemax="V.account.limit" aria-label="Credits used this month"><span :style="{width: usedPct + '%'}"></span></div>
            <div class="small faint"><template v-if="resetText">Back to {{ num(V.account.limit) }} on {{ resetText }}. </template>{{ num(V.account.used) }} used.</div>
          </div>
          <div class="loading" v-else style="height:auto; padding:8px 0">Asking ElevenLabs…</div>
          <div class="hint" v-if="H.note">{{ H.note }}</div>
        </div>
        <div class="row-actions"><button type="button" class="btn" :disabled="H.busy" @click="recheck"><span class="spin" v-if="H.busy"></span><Icon v-else name="rotate" />Check again</button>
          <span class="spacer"></span><button type="button" class="btn ghost danger" @click="disconnect"><Icon name="x" />Disconnect</button></div>
      </template>
      <h4 class="eyebrow vperm-title">What the key must allow</h4>
      <div class="vperms">
        <div v-for="pm in perms" :key="pm.id" class="vperm" :class="pm.state">
          <span class="vperm-ico"><Icon :name="pm.state === 'ok' ? 'check' : pm.state === 'missing' ? 'alert-circle' : 'dot'" /></span>
          <b>{{ pm.label }}</b><span class="vperm-for">for {{ pm.for }}</span>
          <span class="vperm-state">{{ pm.state === 'ok' ? 'allowed' : pm.state === 'missing' ? 'not allowed' : (connected ? 'checked when first used' : '') }}</span>
        </div>
      </div>
      <p class="hint" style="margin:0">A key without restrictions allows all of them. Only “Text to Speech” is needed to make voices; without the others the studio shows less.</p>
    </div>
  </div>`,
};

// ---------------------------------------------------------------------------------------------- Escape closes the top one
window.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (V.pick) { V.pick = null; stopAll(); }
  else if (S.writeLine) S.writeLine = null;
  else if (S.voiceMissing) { /* MissingVoices asks first while it is making voices */ }
  else if (S.voiceLine && !S.choose) { stopAll(); S.voiceLine = null; }
});
