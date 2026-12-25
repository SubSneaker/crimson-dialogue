/* Crimson Dialogue Studio: "Play it in the game" on the Cutscenes tab (experimental; play() in cutscenes.py, CONTRACT.md 6za).
   Asks the running game for the cutscene that is open. The game does not save from then on, until a save is loaded: that ends the
   test and puts everything back. What the test is doing comes from the plugin ("cutsceneTest" in state.json).
   Loaded before cutscenes.js, which shows it. */
'use strict';

// {phase, key, part, startedMs, savesHeldBack, note} while the game runs and can do this, otherwise null
const cutTest = () => (S.game.connected && S.game.state?.cutsceneTest) || null;
const cutTestOn = () => !!cutTest() && cutTest().phase !== 'off';

const CutGame = {
  // id: the cutscene ('' = only how the test is going); parts, part: its parts and the one the marker is in; notYet: what of it is not in the game;
  // able: whether the Studio that is running knows this
  props: { id: String, parts: Array, part: String, notYet: String, able: Boolean },
  emits: ['close'],
  setup(p, { emit }) {
    const here = ref(lsGet('cdb.playHere', false)), later = ref(false), busy = ref(false), err = ref(''), saves = ref(null);
    const t = computed(cutTest), on = computed(cutTestOn);
    const setHere = (x) => { here.value = x; lsSet('cdb.playHere', x); };
    const from = computed(() => { const i = (p.parts || []).findIndex(x => x.name === p.part); return i > 0 ? { name: p.part, at: p.parts[i].at } : null; });
    watch(from, v => { if (!v) later.value = false; });
    const why = computed(() => {
      if (!p.able) return 'The Studio that is running is older than this page. Close its window and start it again.';
      if (!S.game.connected) return S.game.reason || 'Start the game with Crimson Dialogue to use this.';
      if (supports('play_cutscene')) return '';
      return 'cutsceneTest' in (S.game.state || {}) ? 'The plugin did not find everything it needs in this version of the game, so it leaves this off.'
        : 'The Crimson Dialogue plugin in your game does not know this yet. Update it with the game closed, press Mount in the mod manager and start the game again.';
    });
    async function ask(path, body, label) {
      busy.value = true; err.value = '';
      try {
        const r = await api('POST', '/api/cutscenes/' + path, body);
        S.requests.unshift({ seq: r.request.seq, label, sentAt: Date.now(), result: null }); S.requests.splice(8);
        if ('saves' in r) saves.value = r.saves || { folder: '' };
        toast('Sent to the game: ' + label);
        setTimeout(pollGame, 400);
      } catch (e) { err.value = e.message; }
      finally { busy.value = false; }
    }
    const start = () => ask('play', { id: p.id, part: later.value && from.value ? from.value.name : '', here: here.value }, 'play “' + catLabel('cutscene', p.id) + '”');
    const end = () => { if (confirm('Let the game save again without loading a save?\n\nWhat the cutscene changed would then get into your next save. The test ends by itself when you load a save.')) ask('play/end', {}, 'end the test'); };
    return { here, setHere, later, from, busy, err, saves, t, on, why, start, end, emit, catLabel, words: (x) => CutTime.words(x), plural };
  },
  template: `<section class="card cut-game"><h3>Play it in the game <Help k="cutplay" /><span class="spacer"></span><button v-if="!on" class="btn ghost icon sm" @click="emit('close')" title="Close" aria-label="Close"><Icon name="x" /></button></h3>
    <div class="note" v-if="on" role="status"><b>{{ { asked: 'Waiting for the game to begin it', playing: 'It plays now', over: 'The cutscene is over', loading: 'A save is being loaded' }[t.phase] || 'A test is on' }}<template v-if="t.key">: {{ catLabel('cutscene', t.key) }}</template>.</b>
      Until you load a save, the game does not save<template v-if="t.savesHeldBack">; {{ plural(t.savesHeldBack, 'save was', 'saves were') }} held back so far</template>.
      <div class="small muted" v-if="t.note">From the game: {{ t.note }}.</div></div>
    <ol class="cg-steps" v-else><li><b>Save</b> in the game.</li><li>Press the button here and go back to the game.</li><li>When you have seen enough, <b>load your save</b>. It puts everything back; whatever you did since is gone.</li></ol>
    <div class="note" v-if="notYet && id">Not in the game yet: {{ notYet }}. The game plays the cutscene without that. Install it with the game closed, press Mount, then start the game again.</div>
    <template v-if="id"><div class="cut-form">
        <span class="field"><span>Where</span><span class="quick" role="group" aria-label="Where it plays"><button :class="{on: !here}" :aria-pressed="!here" @click="setHere(false)">At its own place</button><button :class="{on: here}" :aria-pressed="here" @click="setHere(true)">Where I stand</button></span></span>
        <span class="field" v-if="from"><span>From</span><span class="quick" role="group" aria-label="Where it begins"><button :class="{on: !later}" :aria-pressed="!later" @click="later = false">The beginning</button><button :class="{on: later}" :aria-pressed="later" @click="later = true" title="The part of the cutscene that the marker is in">The part at the marker ({{ words(from.at) }})</button></span></span>
      </div>
      <div class="hint" v-if="!here">Stand near its place first. Far from you the game may not show it, or its people stay silent, and then a line of yours that waits for their words never comes. Or pick “Where I stand”.</div></template>
    <div class="note" v-if="why">{{ why }}</div>
    <div class="note bad" v-if="err">{{ err }}</div>
    <div class="row-actions"><button v-if="id" class="btn primary" :disabled="busy || !!why || (on && t.phase !== 'over')" @click="start"><Icon name="play" />{{ busy ? 'One moment…' : on ? 'Play it again' : 'Play it in the game' }}</button>
      <button v-if="on" class="btn ghost" :disabled="busy" @click="end">End the test without loading</button></div>
    <div class="small muted" v-if="!on && t && t.note">Last test: {{ t.note }}.</div>
    <div class="small muted cg-saves" v-if="saves">{{ saves.folder ? 'A copy of your saves, just in case: ' + saves.folder : 'No saves were found on this PC, so none were copied.' }}</div>
  </section>`,
};
