/* Crimson Dialogue Studio: the Packs tab's "Expansion lines" page (expansion.py, CONTRACT.md 6p). The paid expansion
   "Charting the Unknown" has game lines of its own; players who don't own it won't hear them. This page lists:
     Still uses expansion lines   every place a dialogue (at any depth) or a rotation of a pack you may change plays one,
                                  with the lines around it; "Replace with a new voice line" makes takes with the speaker's
                                  own ElevenLabs voice (the words prefilled with the speaker's own most-used audio tags),
                                  and "Swap in" puts a new custom line made from the picked take in its place
     Swapped                      every swap made: both lines, the words (to make another take from), every take made for
                                  it (pick one: it becomes the new line's sound) and "Undo swap"
   Opened on one dialogue, rotation or pack from their marks (S.expFocus), or on everything. Loaded after voices.js: it
   uses TagText, TagRow, PreviewButton, the voice settings (V) and T() from recordings.js. */
'use strict';

// the speaker's own most-used audio tags (voice_api.learned_tags: their ranking, only the tags they used themselves)
function ownTags(sp, n = 2) {
  const d = V.tags;
  if (!d || !sp) return [];
  const used = new Set((d.mine || []).filter(m => (m.speakers || {})[sp]).map(m => tagKey(m.tag)));
  return ((d.order || {})[sp] || []).filter(t => used.has(tagKey(t))).slice(0, n);
}
const expLine = (lineId, langs) => (lineId ? { id: lineId, langs: langs || [], custom: false } : null);

const ExpansionReview = {
  components: { PlayButton, TagText, TagRow, PreviewButton, ExpBadge },
  emits: ['changed', 'back'],
  setup(p, { emit }) {
    const E = reactive({ data: null, err: '', loading: false, open: {}, text: {}, busy: {}, pick: {}, msg: {}, swapText: {}, swapBusy: {} });
    let loadNo = 0;
    async function load() {
      const my = ++loadNo;
      E.loading = true;
      try { const d = await get('/api/expansion'); if (my === loadNo) { E.data = d; E.err = ''; } }
      catch (e) { if (my === loadNo) E.err = e.message; }
      finally { if (my === loadNo) E.loading = false; }
    }
    onMounted(async () => { load(); await vEnsure(); vTags(); });
    // a dialogue or rotation changed elsewhere (another window, a script): look again
    watch(() => S.convVersion, (v, old) => { if (old && v !== old) load(); });
    const focus = computed(() => S.expFocus);
    const inFocus = (x) => !focus.value || (focus.value.kind === 'pack' ? x.pack === focus.value.id : x.kind === focus.value.kind && x.itemId === focus.value.id);
    const uses = computed(() => (E.data?.uses || []).filter(inFocus));
    const swaps = computed(() => (E.data?.swaps || []).filter(inFocus).slice().reverse());
    // the uses in groups, one per dialogue or rotation (they come in the order of the items and their lines)
    const groups = computed(() => {
      const out = [];
      for (const u of uses.value) {
        const key = u.kind + ':' + u.itemId;
        let g = out[out.length - 1];
        if (!g || g.key !== key) out.push(g = { key, kind: u.kind, itemId: u.itemId, itemName: u.itemName, pack: u.pack, packName: u.packName, start: u.start, items: [] });
        g.items.push(u);
      }
      return out;
    });
    function startOf(g) {
      if (g.kind === 'conversation') { const c = S.convs.find(x => x.id === g.itemId); if (c) return rotationsOf(c).length ? g.start : trigPhrase(c.trigger); }
      const r = rotationById(g.itemId); return r ? trigPhrase(r.trigger) : g.start;
    }
    const openItem = (kind, id) => (kind === 'conversation' ? openConversation(id) : openRotationTab(id));
    const who = (sp) => BRIDGE_NAMES[sp] || sp || '';
    // ------------------------------------------------------------ the voice of a speaker (Character voices)
    const charOf = (sp) => V.st?.characters?.[sp] || null;
    function blocker(sp) {
      if (!V.st) return '';
      if (!V.st.connected) return 'connect';
      if (!charOf(sp)?.voiceId) return 'voice';
      return '';
    }
    function openCharacters() { S.packFocus = { pack: '#voices', vtab: 'characters' }; }
    function credits(text, sp) {
      const m = vModel(charOf(sp)?.modelId);
      const n = String(text || '').trim().length;
      return n ? Math.ceil(n * (m ? m.costPerChar : 1)) : 0;
    }
    // ------------------------------------------------------------ still uses expansion lines
    function openReplace(u) {
      E.open[u.id] = !E.open[u.id];
      if (E.open[u.id] && E.text[u.id] === undefined) {
        const tags = ownTags(u.voiceSpeaker);
        E.text[u.id] = (tags.length ? tags.join(' ') + ' ' : '') + (u.text || '');
      }
      if (E.open[u.id] && !E.pick[u.id] && u.takes.length) E.pick[u.id] = u.takes[0].id;
    }
    function insertTag(u, tag) {
      const t = E.text[u.id] || '';
      E.text[u.id] = (t && !/\s$/.test(t) ? t + ' ' : t) + tag + ' ';
    }
    async function makeTake(u) {
      const sp = u.voiceSpeaker, c = charOf(sp);
      if (!c || blocker(sp)) return;
      E.busy[u.id] = 'take'; E.msg[u.id] = '';
      try {
        const d = await api('POST', '/api/voice/generate', { text: E.text[u.id], voiceId: c.voiceId, voiceName: c.voiceName, modelId: c.modelId,
          settings: c.settings, speaker: sp, forUse: u.id, fresh: true, contextName: u.itemName,
          previousText: (u.before[u.before.length - 1] || {}).text || '', nextText: (u.after[0] || {}).text || '' });
        u.takes = [d.take].concat(u.takes.filter(t => t.id !== d.take.id));
        E.pick[u.id] = d.take.id;
        setTags(d.tags);
        if (d.creditsLeft !== null && d.creditsLeft !== undefined && V.account) V.account.left = d.creditsLeft;
        if (d.reused) toast(T('You made this exact take before, so it is played again and nothing was spent.'));
        playUrl('tk:' + d.take.id, d.take.audio);
      } catch (e) { E.msg[u.id] = e.message; }
      E.busy[u.id] = '';
    }
    async function swapIn(u) {
      const tid = E.pick[u.id]; if (!tid) return;
      E.busy[u.id] = 'swap'; E.msg[u.id] = '';
      try {
        const d = await api('POST', '/api/expansion/swap', { use: u.id, take: tid, text: E.text[u.id] || '', voice: u.voice, lineKey: u.lineKey });
        seenVersion(d);
        toast(T('Swapped: ') + u.position + T(' of “') + u.itemName + T('” now plays the new voice line. Install into the game to hear it there.'));
        delete E.open[u.id]; delete E.text[u.id]; delete E.pick[u.id];
        stopAll();
        await load();
        emit('changed');
      } catch (e) { E.msg[u.id] = e.message; if (e.status === 409 || e.status === 404) load(); }
      E.busy[u.id] = '';
    }
    // ------------------------------------------------------------ swapped
    const swapText = (s) => (E.swapText[s.id] !== undefined ? E.swapText[s.id] : s.text || '');
    const takeNo = (s, t) => s.takeItems.length - s.takeItems.indexOf(t);
    async function anotherTake(s) {
      const sp = s.line?.speaker, c = charOf(sp);
      if (!c || blocker(sp) || !s.line) return;
      E.swapBusy[s.id] = 'take'; E.msg[s.id] = '';
      try {
        // made for the new line: the studio finds the lines around it in its dialogue by itself
        const d = await api('POST', '/api/voice/generate', { text: swapText(s), voiceId: c.voiceId, voiceName: c.voiceName, modelId: c.modelId,
          settings: c.settings, speaker: sp, line: s.line.id, fresh: true });
        setTags(d.tags);
        if (d.creditsLeft !== null && d.creditsLeft !== undefined && V.account) V.account.left = d.creditsLeft;
        s.takeItems = [d.take].concat(s.takeItems.filter(t => t.id !== d.take.id));
        playUrl('tk:' + d.take.id, d.take.audio);
      } catch (e) { E.msg[s.id] = e.message; }
      E.swapBusy[s.id] = '';
    }
    async function useTake(s, t) {
      E.swapBusy[s.id] = 'use:' + t.id; E.msg[s.id] = '';
      try {
        const d = await api('POST', `/api/expansion/swaps/${s.id}/take`, { take: t.id });
        seenVersion(d);
        const i = E.data.swaps.findIndex(x => x.id === s.id); if (i >= 0) E.data.swaps[i] = d.swap;
        delete E.swapText[s.id];
        S.recVersion++; loadRecordings();
        toast(T('The new line now speaks with take ') + takeNo(s, t) + T('. Install into the game to hear it there.'));
      } catch (e) { E.msg[s.id] = e.message; }
      E.swapBusy[s.id] = '';
    }
    async function undo(s) {
      if (!confirm(T('Put the game line back into “') + s.itemName + T('”? The new voice line is deleted when nothing else uses it; its takes stay on this PC.'))) return;
      E.swapBusy[s.id] = 'undo'; E.msg[s.id] = '';
      try {
        const d = await api('POST', `/api/expansion/swaps/${s.id}/undo`);
        seenVersion(d);
        toast(T('The game line is back in “') + s.itemName + T('”.') + (d.lineDeleted ? T(' The new voice line was deleted.') : T(' The new voice line stays: something else uses it.')));
        stopAll();
        await load();
        emit('changed');
      } catch (e) { E.msg[s.id] = e.message; }
      E.swapBusy[s.id] = '';
    }
    async function forget(s) {
      try { await api('DELETE', `/api/expansion/swaps/${s.id}`); await load(); }
      catch (e) { E.msg[s.id] = e.message; }
    }
    const stateText = (s) => ({
      itemGone: T('This dialogue or rotation was deleted, so there is nowhere to put the game line back.'),
      lineGone: T('The new voice line was deleted, so this swap cannot be changed or undone any more.'),
      moved: T('The new voice line is no longer at its place (or it is there more than once), so it cannot be undone from here.'),
    })[s.state] || '';
    const recItem = (l) => (l ? { custom: true, id: l.id, noSound: l.noSound } : null);
    return { S, V, E, p, focus, uses, swaps, groups, startOf, openItem, who, blocker, openCharacters, openVoiceAccount, credits, openReplace,
      insertTag, makeTake, swapIn, swapText, takeNo, anotherTake, useTake, undo, forget, stateText, recItem, expLine, load, secs, num,
      EXP_TIP, player, playUrl, recCaption };
  },
  template: `<div class="expreview">
    <button type="button" class="btn ghost sm exp-back" @click="$emit('back')" title="Back to the list of packs"><Icon name="arrow-left" />Packs</button>
    <div class="title"><h1 class="title-h">Expansion lines</h1></div>
    <p class="summary">Lines from the paid expansion “Charting the Unknown” play only for players who own it. Replace each one with a new voice line, made with the speaker's own ElevenLabs voice, so everyone hears it. A swap can be undone.</p>
    <div class="note info expfocus" v-if="focus">Showing only {{ focus.kind === 'pack' ? 'the pack' : focus.kind === 'conversation' ? 'the dialogue' : 'the rotation' }} “{{ focus.name }}”.
      <button class="btn ghost sm" @click="S.expFocus = null">Show all</button></div>
    <div class="note bad" v-if="E.err">{{ E.err }}</div>
    <div class="loading" v-if="!E.data && !E.err" style="height:auto; padding:40px 0">Looking for expansion lines…</div>
    <template v-if="E.data">
      <div class="note" v-if="V.st && !V.st.connected && uses.length">Making a new voice line needs your ElevenLabs account. <a href="#" @click.prevent="openVoiceAccount">Connect it under Account</a>.</div>

      <section class="card exp-uses">
        <h3>Still uses expansion lines <span class="small">{{ uses.length }}</span></h3>
        <div v-if="!uses.length" class="small muted">{{ focus ? 'Nothing here plays a line only in the expansion.' : 'None of your dialogues and rotations plays a line only in the expansion.' }}</div>
        <section v-for="g in groups" :key="g.key" class="exp-group">
          <div class="exp-ghead">
            <Icon :name="g.kind === 'conversation' ? 'chat' : 'rotate'" />
            <a href="#" class="exp-gname" @click.prevent="openItem(g.kind, g.itemId)" :title="'Open “' + g.itemName + '”'">{{ g.itemName }}</a>
            <span class="tag">{{ g.packName }}</span>
            <span class="small muted exp-start" v-if="startOf(g)">{{ startOf(g) }}</span>
          </div>
          <article v-for="u in g.items" :key="u.id" class="exp-use" :class="{open: E.open[u.id]}">
            <div class="exp-pos small faint">{{ u.position }}</div>
            <div class="exp-script">
              <div v-for="(x, i) in u.before" :key="'b' + i" class="exp-ctx" :data-who="x.speaker"><span class="exp-who">{{ who(x.speaker) }}</span><span class="exp-say">{{ x.text || '…' }}</span></div>
              <div class="exp-line" :data-who="u.speaker">
                <PlayButton :line="expLine(u.lineId, u.lineLangs)" small />
                <span class="exp-who">{{ who(u.speaker) }}</span>
                <span class="exp-say">{{ u.text || u.lineKey }}</span>
                <ExpBadge />
              </div>
              <div v-for="(x, i) in u.after" :key="'a' + i" class="exp-ctx" :data-who="x.speaker"><span class="exp-who">{{ who(x.speaker) }}</span><span class="exp-say">{{ x.text || '…' }}</span></div>
            </div>
            <div class="row-actions exp-acts" v-if="!E.open[u.id]">
              <button class="btn sm" :disabled="!u.canSwap" @click="openReplace(u)" :title="u.why || 'Make a new voice line with ' + who(u.voiceSpeaker) + '’s voice and swap it in'"><Icon name="wave" />Replace with a new voice line</button>
              <span class="small faint" v-if="u.takes.length">{{ u.takes.length === 1 ? 'one take made' : u.takes.length + ' takes made' }}</span>
              <span class="small muted" v-if="!u.canSwap">{{ u.why }}</span>
            </div>
            <div class="exp-make" v-else>
              <div class="note" v-if="blocker(u.voiceSpeaker) === 'connect'">Connect your ElevenLabs account first. <a href="#" @click.prevent="openVoiceAccount">Open Account</a></div>
              <div class="note" v-else-if="blocker(u.voiceSpeaker) === 'voice'">Pick a voice for {{ who(u.voiceSpeaker) }} under Character voices first. <a href="#" @click.prevent="openCharacters">Open Character voices</a></div>
              <label class="lbl-like" :for="'exp-t-' + u.id">What {{ who(u.voiceSpeaker) }} says</label>
              <TagText :id="'exp-t-' + u.id" class="exp-text" rows="2" v-model="E.text[u.id]" :speaker="u.voiceSpeaker" maxlength="1000" aria-label="Words to speak, with audio tags" />
              <TagRow :speaker="u.voiceSpeaker" @pick="t => insertTag(u, t)" />
              <div class="hint">The new line keeps the game line's subtitles in every language; the words here are only what is spoken. It uses {{ who(u.voiceSpeaker) }}’s voice and settings from Character voices.</div>
              <div class="row-actions">
                <button class="btn primary sm" :disabled="!!E.busy[u.id] || !!blocker(u.voiceSpeaker) || !(E.text[u.id] || '').trim()" @click="makeTake(u)"><span class="spin" v-if="E.busy[u.id] === 'take'"></span><Icon v-else name="wave" />{{ E.busy[u.id] === 'take' ? 'Making…' : (u.takes.length ? 'Make another take' : 'Make a take') }}</button>
                <span class="small faint" v-if="credits(E.text[u.id], u.voiceSpeaker)">about {{ num(credits(E.text[u.id], u.voiceSpeaker)) }} credits</span>
                <span class="spacer"></span>
                <button class="btn ghost sm" @click="E.open[u.id] = false">Close</button>
              </div>
              <div class="exp-takes" v-if="u.takes.length" role="radiogroup" :aria-label="'Takes for ' + u.position">
                <label v-for="(t, i) in u.takes" :key="t.id" class="exp-take" :class="{on: E.pick[u.id] === t.id}">
                  <input type="radio" :name="'pick-' + u.id" :value="t.id" v-model="E.pick[u.id]" :aria-label="'Pick take ' + (u.takes.length - i)">
                  <PreviewButton :url="t.audio" :pid="'tk:' + t.id" small :what="'Listen to take ' + (u.takes.length - i)" />
                  <span class="exp-take-txt"><b>Take {{ u.takes.length - i }}</b> <span class="small faint">{{ secs(t.durationMs || 0) }}</span><span class="small muted ellip" :title="t.text">{{ t.text }}</span></span>
                </label>
              </div>
              <div class="row-actions" v-if="u.takes.length">
                <button class="btn primary" :disabled="!E.pick[u.id] || !!E.busy[u.id]" @click="swapIn(u)"><span class="spin" v-if="E.busy[u.id] === 'swap'"></span><Icon v-else name="swap" />Swap in</button>
                <span class="small muted">The picked take becomes a new custom line in “{{ u.packName }}”, in this exact place.</span>
              </div>
              <div class="note bad" v-if="E.msg[u.id]">{{ E.msg[u.id] }}</div>
            </div>
          </article>
        </section>
      </section>

      <section class="card exp-swaps">
        <h3>Swapped <span class="small">{{ swaps.length }}</span></h3>
        <div v-if="!swaps.length" class="small muted">No expansion line was swapped{{ focus ? ' here' : '' }} yet.</div>
        <article v-for="s in swaps" :key="s.id" class="exp-swap">
          <div class="exp-ghead">
            <Icon :name="s.kind === 'conversation' ? 'chat' : 'rotate'" />
            <a href="#" class="exp-gname" v-if="s.itemExists" @click.prevent="openItem(s.kind, s.itemId)">{{ s.itemName }}</a><span class="exp-gname" v-else>{{ s.itemName }}</span>
            <span class="tag">{{ s.packName }}</span><span class="small faint">{{ s.position }}</span>
          </div>
          <div class="note" v-if="s.state !== 'ok'">{{ stateText(s) }} <button class="btn ghost sm" @click="forget(s)">Forget this swap</button></div>
          <div class="exp-script" v-if="s.before.length || s.after.length">
            <div v-for="(x, i) in s.before" :key="'b' + i" class="exp-ctx" :data-who="x.speaker"><span class="exp-who">{{ who(x.speaker) }}</span><span class="exp-say">{{ x.text || '…' }}</span></div>
          </div>
          <div class="exp-pair">
            <div class="exp-was" :data-who="s.speaker">
              <span class="eyebrow">Before</span>
              <div class="exp-line"><PlayButton :line="expLine(s.old.lineId, s.old.langs)" small /><span class="exp-say">{{ s.old.text || s.old.lineKey }}</span><ExpBadge /></div>
            </div>
            <div class="exp-now" :data-who="s.line ? s.line.speaker : s.speaker">
              <span class="eyebrow">Now</span>
              <div class="exp-line"><PlayButton :line="recItem(s.line)" small /><span class="exp-say">{{ s.line ? recCaption(s.line) : '(deleted)' }}</span><span class="chip custom">Custom</span></div>
            </div>
          </div>
          <div class="exp-script" v-if="s.after.length">
            <div v-for="(x, i) in s.after" :key="'a' + i" class="exp-ctx" :data-who="x.speaker"><span class="exp-who">{{ who(x.speaker) }}</span><span class="exp-say">{{ x.text || '…' }}</span></div>
          </div>
          <template v-if="s.state === 'ok' && s.line">
            <label class="lbl-like" :for="'exp-s-' + s.id">What is spoken</label>
            <TagText :id="'exp-s-' + s.id" class="exp-text" rows="2" :model-value="swapText(s)" @update:model-value="v => E.swapText[s.id] = v" :speaker="s.line.speaker" maxlength="1000" aria-label="Words to speak, with audio tags" />
            <div class="exp-takes" v-if="s.takeItems.length">
              <div v-for="t in s.takeItems" :key="t.id" class="exp-take" :class="{on: s.inUse === t.id}">
                <PreviewButton :url="t.audio" :pid="'tk:' + t.id" small :what="'Listen to take ' + takeNo(s, t)" />
                <span class="exp-take-txt"><b>Take {{ takeNo(s, t) }}</b> <span class="small faint">{{ secs(t.durationMs || 0) }}</span><span class="small muted ellip" :title="t.text">{{ t.text }}</span></span>
                <span class="chip main" v-if="s.inUse === t.id">In use</span>
                <button v-else class="btn sm" :disabled="!!E.swapBusy[s.id]" @click="useTake(s, t)"><span class="spin" v-if="E.swapBusy[s.id] === 'use:' + t.id"></span><Icon v-else name="check" />Use this take</button>
              </div>
            </div>
            <div class="row-actions">
              <button class="btn sm" :disabled="!!E.swapBusy[s.id] || !!blocker(s.line.speaker) || !swapText(s).trim()" @click="anotherTake(s)"><span class="spin" v-if="E.swapBusy[s.id] === 'take'"></span><Icon v-else name="wave" />{{ E.swapBusy[s.id] === 'take' ? 'Making…' : 'Make another take' }}</button>
              <span class="small faint" v-if="blocker(s.line.speaker) === 'connect'">Connect your ElevenLabs account first.</span>
              <span class="small faint" v-else-if="blocker(s.line.speaker) === 'voice'">Pick a voice for {{ who(s.line.speaker) }} under Character voices first.</span>
              <span class="spacer"></span>
              <button class="btn ghost danger sm" :disabled="!!E.swapBusy[s.id]" @click="undo(s)"><Icon name="undo" />Undo swap</button>
            </div>
          </template>
          <div class="note bad" v-if="E.msg[s.id]">{{ E.msg[s.id] }}</div>
        </article>
      </section>
    </template>
  </div>`,
};
