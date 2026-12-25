/* Crimson Dialogue Studio: the tools at the marker of the Cutscenes tab (experimental; cutedit.py, CONTRACT.md 6y).
   A face, another place, seen or not, and a camera view of your own, each tried on the 3D stage before it is kept (the movements are in
   stage.js, CutMove). Loaded after stage.js and before cutscenes.js, which owns the marker, the list of changes and the stage. */
'use strict';

const cutRound = (n, m = 1e3) => Math.round((Number(n) || 0) * m) / m;
const CUT_TOOLS = [['face', 'A face'], ['move', 'A movement'], ['place', 'Another place'], ['show', 'Seen or not']];

// For how long: seconds from the marker, or one of the stretches the page offers ([{label, t, secs}])
const CutSpan = {
  props: { secs: Number, spans: Array, t: Number },
  emits: ['update:secs', 'go'],
  setup(p, { emit }) {
    const is = (x) => Math.abs(x.t - p.t) < .02 && Math.abs(x.secs - p.secs) < .02;
    return { is, emit, take: (x) => { emit('go', x.t); emit('update:secs', cutRound(x.secs)); } };
  },
  template: `<div class="row-actions cs-span"><span>for</span><input type="number" min="0.1" step="0.5" :value="secs" @input="emit('update:secs', Number($event.target.value))" aria-label="For how many seconds"><span>seconds from the marker</span>
    <span class="quick" role="group" aria-label="For how long"><button v-for="x in spans" :key="x.label" type="button" :class="{on: is(x)}" @click="take(x)" :title="x.title">{{ x.label }}</button></span></div>`,
};

// kind: face | place | show | camera; person: who it is about (not for a camera); part, t: where the marker is; spans: stretches to offer;
// edit: the kept change it is about, or null; stage(): the CutStage. tried: {c, part, from, to, still?, ends?} or null, what the stage shows.
const CutTool = {
  components: { CutSpan },
  props: { kind: String, person: Object, part: Object, t: Number, spans: Array, emotions: Array, busy: Boolean, edit: Object, stage: Function },
  emits: ['tried', 'add', 'slot', 'grab', 'go'],
  setup(p, { emit, expose }) {
    const usual = { ahead: 0, side: 0, up: 0, turn: 0, seen: 0, fade: .5, emotion: 'Worry', strength: 100, fov: 40 };
    const f = reactive(Object.assign({ secs: 3 }, usual)), views = reactive({ first: null, last: null }), glide = ref(false);
    const step = ref(p.kind === 'camera' ? 'first' : p.kind === 'place' ? 'set' : 'watch'), box = ref(null), place = ref(null);
    const span = (l) => p.spans.find(x => x.label === l) || p.spans[0];
    let gone = false, moving = false;
    function start() {
      const c = p.edit; Object.assign(f, usual); views.first = views.last = null; glide.value = false;
      if (!c) { f.secs = p.kind === 'face' ? 3 : cutRound(Math.max(.2, (p.kind === 'camera' ? span('This shot') : span('From here on')).t + (p.kind === 'camera' ? span('This shot') : span('From here on')).secs - p.t)); return; }
      f.secs = cutRound(c.to - c.from);
      if (p.kind === 'place') for (const k of ['ahead', 'side', 'up', 'turn']) f[k] = c[k] || 0;
      if (p.kind === 'show') { f.seen = Math.round(c.opacity * 100); f.fade = c.fade || 0; }
      if (p.kind === 'face') { f.emotion = (p.emotions || []).find(x => x.key.toLowerCase() === String(c.emotion).toLowerCase())?.key || c.emotion; f.strength = Math.round((c.strength ?? 1) * 100); }
      if (p.kind === 'camera') { views.first = c.view; views.last = c.end || null; glide.value = !!c.end; f.fov = c.view.fov; }
    }
    start();
    const to = computed(() => cutRound(Math.min(p.part.length, p.t + Number(f.secs || 0))));
    const change = computed(() => {
      if (!p.part || !(f.secs > 0) || to.value <= p.t || (p.kind !== 'camera' && !p.person)) return null;
      const c = Object.assign({ op: p.kind }, p.kind === 'camera' ? {} : { who: p.person.ref }, { part: p.part.name, from: cutRound(p.t), to: to.value });
      if (p.kind === 'face') return Object.assign(c, { emotion: f.emotion, strength: (Number(f.strength) || 100) / 100 });
      if (p.kind === 'show') { c.opacity = cutRound(f.seen / 100); if (f.fade > 0) c.fade = cutRound(f.fade); return c; }
      if (p.kind === 'place') { for (const k of ['ahead', 'side', 'up', 'turn']) if (cutRound(f[k])) c[k] = cutRound(f[k]); return c.ahead || c.side || c.up || c.turn ? c : null; }
      if (!views.first) return null;
      c.view = Object.assign({}, views.first); if (glide.value && views.last) c.end = Object.assign({}, views.last);
      return c;
    });
    const view = () => p.stage?.()?.view();
    const show = () => {
      if (gone || p.kind === 'face' || !p.part) return;
      const a = { part: p.part.name, from: p.t, to: to.value };
      if (step.value === 'watch') emit('tried', Object.assign(a, { c: change.value, ends: p.kind !== 'camera' }));
      else if (p.kind === 'camera') emit('tried', Object.assign(a, { c: null, still: step.value === 'last' ? Math.max(p.t, to.value - .05) : p.t }));
      else emit('tried', Object.assign(a, { c: change.value, still: p.t + .02 }));
    };
    watch(() => JSON.stringify([change.value, step.value, p.t, to.value]), show);
    watch(() => p.person?.id, () => { if (!p.edit) start(); });
    watch(() => p.edit, () => { start(); begin(); });
    watch(step, x => { if (p.kind === 'place') emit('grab', x === 'set'); if (p.kind === 'camera') begin(); });
    // the camera: what is seen in the picture while looking around is the view; it begins where the game's camera is
    async function begin() {
      if (p.kind !== 'camera') return;
      for (let i = 0; i < 600 && !gone && !(view()?.data && view()?.part); i++) await new Promise(r => setTimeout(r, 100));
      const v = view(); if (gone || !v) return;
      if (step.value === 'watch') { p.stage().setMode('game'); return; }
      const have = step.value === 'last' ? views.last || views.first : views.first;
      moving = true;
      if (have) v.goto(have); else { v.mode = 'game'; v.moment(); v.aim(); v.fromHere(); }
      moving = false; f.fov = cutRound(v.free.fov, 10); looked();
    }
    function looked() {
      const v = view(); if (moving || !v || p.kind !== 'camera' || step.value === 'watch') return;
      f.fov = cutRound(v.free.fov, 10); views[step.value === 'last' ? 'last' : 'first'] = v.view();
    }
    function wide(n) { const v = view(); f.fov = n; if (v && step.value !== 'watch') { v.free.fov = n; v.draw(); looked(); } }
    function setGlide(x) { glide.value = x; if (x) step.value = 'last'; else if (step.value === 'last') step.value = 'first'; }
    function again() { views[step.value === 'last' ? 'last' : 'first'] = null; const v = view(); if (v) { v.mode = 'game'; v.moment(); v.aim(); v.fromHere(); looked(); } }
    // somebody was dragged on the stage
    function dragged(x) { if (p.kind !== 'place') return; for (const k of ['ahead', 'side', 'turn']) f[k] = cutRound(f[k] + x[k], k === 'turn' ? 1 : 100); if (f.turn > 180) f.turn -= 360; if (f.turn < -180) f.turn += 360; }
    onMounted(() => {
      if (place.value) emit('slot', place.value);
      if (p.kind === 'place') emit('grab', true);
      show(); begin(); setTimeout(() => box.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 60);
    });
    onBeforeUnmount(() => { gone = true; emit('grab', false); emit('tried', null); });
    const name = computed(() => (p.person?.label === 'You' ? 'the one you play' : p.person?.label));
    expose({ looked, dragged });
    return { f, step, box, place, change, views, glide, setGlide, wide, again, name, emit };
  },
  template: `<div class="mv-box" ref="box">
    <div :class="{'mv-two': kind !== 'face'}"><div class="mv-place" ref="place" v-if="kind !== 'face'"></div>
    <div class="ct-form">
      <template v-if="kind === 'face'"><div class="row-actions"><span>{{ name }} looks</span><select v-model="f.emotion" aria-label="Which face"><option v-for="x in emotions" :key="x.key" :value="x.key">{{ x.label.toLowerCase() }}</option></select><span>strength</span><input type="number" min="10" max="100" step="10" v-model.number="f.strength" aria-label="Strength in percent"><span>%</span></div></template>

      <template v-if="kind === 'place'"><p class="hint">Drag {{ name }} in the picture; hold Shift to turn them. Drag beside them to look around.</p>
        <div class="ct-grid"><label class="field"><span>Ahead (m)</span><input type="number" step="0.1" v-model.number="f.ahead"></label><label class="field"><span>To their left (m)</span><input type="number" step="0.1" v-model.number="f.side"></label>
          <label class="field"><span>Up (m)</span><input type="number" step="0.1" v-model.number="f.up"></label><label class="field"><span>Turned to their left (°)</span><input type="number" step="15" v-model.number="f.turn"></label></div>
        <span class="quick src" role="group" aria-label="What the picture shows"><button type="button" :class="{on: step === 'set'}" @click="step = 'set'">Set it up</button><button type="button" :class="{on: step === 'watch'}" @click="step = 'watch'">Watch it</button></span></template>

      <template v-if="kind === 'show'"><div class="row-actions"><span class="quick" role="group" aria-label="How much is seen"><button type="button" :class="{on: f.seen === 0}" @click="f.seen = 0">Not there</button><button type="button" :class="{on: f.seen === 50}" @click="f.seen = 50">Half see-through</button><button type="button" :class="{on: f.seen === 100}" @click="f.seen = 100">Fully there</button></span></div>
        <label class="field"><span>How much of {{ name }} is seen: {{ f.seen }} %</span><input type="range" min="0" max="100" step="5" v-model.number="f.seen"></label>
        <div class="row-actions"><span>fading in and out for</span><input type="number" min="0" step="0.1" v-model.number="f.fade" aria-label="Seconds to fade"><span>seconds</span></div></template>

      <template v-if="kind === 'camera'"><p class="hint">Look around in the picture until it is right: what you see is what the camera shows. Drag turns, the wheel comes nearer, the right button moves.</p>
        <span class="quick src" role="group" aria-label="Which view"><button type="button" :class="{on: step === 'first'}" @click="step = 'first'">{{ glide ? 'First view' : 'The view' }}</button><button type="button" v-if="glide" :class="{on: step === 'last'}" @click="step = 'last'">Last view</button><button type="button" :class="{on: step === 'watch'}" @click="step = 'watch'">Watch it</button></span>
        <label class="check"><input type="checkbox" :checked="glide" @change="setGlide($event.target.checked)"> The camera glides to another view</label>
        <label class="field" v-if="step !== 'watch'"><span>How wide it sees: {{ f.fov }}°</span><input type="range" min="8" max="90" step="1" :value="f.fov" @input="wide(Number($event.target.value))"></label>
        <div class="row-actions" v-if="step !== 'watch'"><button type="button" class="btn sm ghost" @click="again"><Icon name="undo" />From the game’s camera again</button></div></template>

      <CutSpan v-model:secs="f.secs" :spans="spans" :t="t" @go="x => emit('go', x)" />
      <div class="row-actions"><button type="button" class="btn primary" :disabled="busy || !change" @click="emit('add', change)"><Icon name="check" />{{ edit ? 'Save the change' : kind === 'face' ? 'Set the face' : kind === 'place' ? 'Put them there' : kind === 'show' ? 'Use it for ' + name : 'Use this camera' }}</button>
        <span class="hint" v-if="kind === 'place' && !change">Nobody is moved yet.</span></div>
    </div></div></div>`,
};
