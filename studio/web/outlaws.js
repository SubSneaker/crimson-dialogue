/* Crimson Dialogue Studio: Packs > Outlaw scripts (outlaws.py).
   Each of the 58 outlaws has its game context (bounty notice + quest log + steps) and an accordion stack of real
   Studio dialogues edited with the actual <DialogueEditor> from app.js (full StepList, Write a line, Add a line for
   game + custom lines, Add a branch, per-line Only if / Change a variable, ListenAs, Make the missing voices, full
   starts / conditions / Story window / PlayWhere / chance & repeat / variables).
   Every dialogue and custom line created here defaults to the "Outlaws" pack. Nothing calls ElevenLabs until you press
   Make a take / Make the missing voices inside the Dialogue editor. */
'use strict';

const OUTLAW_MOMENTS = {
  notice: ['Reading the notice', 'Right after the bounty notice is read. Solo by default.'],
  pickup: ['On pickup', 'When the outlaw is lifted onto your back. Solo by default.'],
  load: ['Loading the mount', 'When the outlaw is loaded onto your own mount. Solo by default.'],
  ride: ['On the way back', 'Now and then while the outlaw rides on your mount and no fight is on. Solo by default.'],
  handover: ['Right after handover', 'Right after the guards take the outlaw and the quest part is finished. Solo by default.'],
  after: ['After the fact (with companions)', 'Later on a calm stretch of road once the bounty is done, whenever the speaking companions are together.'],
};
const OUTLAW_MOMENT_ORDER = ['notice', 'pickup', 'load', 'ride', 'handover', 'after'];
const OUTLAW_STEP = {
  notice: /read the bounty notice/i,
  pickup: /^(apprehend|catch|capture)/i,
  load: /^(apprehend|catch|capture)/i,
  ride: /^(apprehend|catch|capture)/i,
  handover: /^turn /i,
};

const OutlawReview = {
  emits: ['back', 'changed'],
  setup(props, { emit }) {
    const moments = OUTLAW_MOMENTS;
    const momentOrder = OUTLAW_MOMENT_ORDER;
    const rows = ref([]), error = ref(''), busy = ref('');
    const search = ref(''), region = ref(''), filter = ref('');
    const chosen = ref(lsGet('cdb.outlaw', ''));
    // which accordion cards are expanded: {<convId>: true} and {'sugg:<outlawId>': bool}
    const open = reactive({});
    const adding = ref(false);

    const convById = (cid) => S.convs.find(c => c.id === cid) || null;
    const convsOf = (r) => (r?.conversationIds || []).map(convById).filter(Boolean);
    const hasSilent = (c) => convLines(c).some(s => { const r = recOf(s); return r && r.noSound; });
    const reviewed = computed(() => rows.value.filter(r => r.reviewed).length);
    const regions = computed(() => [...new Set(rows.value.map(r => r.region))]);

    const hits = ref(null);
    watch([rows, search, () => S.convs.length], () => {
      const q = search.value.toLowerCase().trim();
      hits.value = q ? new Set(rows.value.filter(r => {
        const convTexts = convsOf(r).flatMap(c => [c.name, c.notes, ...convLines(c).map(s => S.lineCache[stepKey(s)]?.text || recCaption(recOf(s)))]);
        const suggTexts = (r.lines || []).map(l => l.text);
        return [r.name, r.place, r.region, r.crime, r.quest, r.why, r.context?.notice?.text, ...suggTexts, ...convTexts]
          .join(' ').toLowerCase().includes(q);
      }).map(r => r.id)) : null;
    });
    const listed = computed(() => rows.value.filter(r => (!region.value || r.region === region.value) &&
      (!filter.value || (
        filter.value === 'todo' ? !r.reviewed
        : filter.value === 'done' ? r.reviewed
        : filter.value === 'has' ? convsOf(r).length > 0
        : filter.value === 'none' ? convsOf(r).length === 0
        : r.moment === filter.value
      )) && (!hits.value || hits.value.has(r.id))));
    const current = computed(() => listed.value.find(r => r.id === chosen.value) || listed.value[0]);

    function initOpenFor(r) {
      if (!r) return;
      const list = convsOf(r);
      if (list.length) {
        // expand the first dialogue by default if none of this outlaw's dialogues have been toggled yet
        if (!list.some(c => c.id in open)) open[list[0].id] = true;
      } else if (!(('sugg:' + r.id) in open)) {
        open['sugg:' + r.id] = true;
      }
    }
    watch(current, (r) => { adding.value = false; initOpenFor(r); });
    function select(r) { chosen.value = r.id; lsSet('cdb.outlaw', r.id); adding.value = false; initOpenFor(r); }
    const isOpen = (id) => !!open[id];
    const toggle = (id) => { open[id] = !open[id]; };
    const isSuggOpen = (r) => open['sugg:' + r.id] !== false;
    const toggleSugg = (r) => { open['sugg:' + r.id] = !isSuggOpen(r); };

    async function load() {
      try {
        const d = await get('/api/outlaws');
        rows.value = d.items || [];
        initOpenFor(current.value);
      } catch (e) { error.value = e.message; }
    }
    onMounted(async () => {
      if (!S.convs.length) await loadConvs();
      if (!S.recordings.length) loadRecordings();
      await load();
    });

    const ctx = computed(() => current.value?.context || {});
    const steps = computed(() => {
      const re = OUTLAW_STEP[current.value?.moment];
      let found = false;
      return (ctx.value.steps || []).map(s => {
        const here = !found && !!re && re.test(s.name);
        if (here) found = true;
        return Object.assign({ here }, s);
      });
    });

    async function toggleReviewed(r) {
      const next = !r.reviewed;
      r.reviewed = next;
      try {
        const d = await api('POST', `/api/outlaws/${r.id}/reviewed`, { reviewed: next });
        r.revision = d.revision;
      } catch (e) { r.reviewed = !next; error.value = e.message; }
    }

    async function createDialogue(r, opts) {
      if (!r || busy.value) return;
      busy.value = opts.fromSuggestion ? 'adopt' : ('add:' + (opts.moment || 'blank'));
      error.value = '';
      try {
        const d = await api('POST', `/api/outlaws/${r.id}/dialogues`, opts);
        seenVersion(d);
        if (d.packs?.packs) S.packs = d.packs.packs;
        const conv = fillConv(d.item);
        const idx = S.convs.findIndex(x => x.id === conv.id);
        if (idx >= 0) S.convs[idx] = conv;
        else S.convs.push(conv);
        S.lastPublish = d.publish;
        r.conversationIds = d.conversationIds;
        r.adopted = d.adopted;
        r.revision = d.revision;
        await loadRecordings();
        // minimize any previously open dialogues for this outlaw so the newly created one is front and center
        for (const cid of r.conversationIds) open[cid] = (cid === conv.id);
        adding.value = false;
        emit('changed');
        toast(`Created “${conv.name}” in “${packName(conv.pack)}”.`);
      } catch (e) { error.value = e.message; }
      finally { busy.value = ''; }
    }

    async function onLinked(r, cid) {
      if (!r || !cid) return;
      try {
        const d = await api('POST', `/api/outlaws/${r.id}/link`, { conversationId: cid });
        r.conversationIds = d.conversationIds;
        r.revision = d.revision;
        for (const id of r.conversationIds) open[id] = (id === cid);
        emit('changed');
      } catch (e) { error.value = e.message; }
    }

    async function onDeleted(r, cid) {
      if (!r || !cid) return;
      delete open[cid];
      try {
        const d = await api('POST', `/api/outlaws/${r.id}/link`, { conversationId: cid, remove: true });
        r.conversationIds = d.conversationIds;
        r.revision = d.revision;
        emit('changed');
      } catch (e) { /* already deleted */ }
    }

    return {
      moments, momentOrder, rows, error, busy, search, region, regions, filter, listed, current, select, reviewed,
      ctx, steps, convsOf, hasSilent, isOpen, toggle, isSuggOpen, toggleSugg, adding,
      toggleReviewed, createDialogue, onLinked, onDeleted,
      BRIDGE_NAMES, packName, lineCount, trigLabel, S,
    };
  },
  template: `<div class="expreview outlaw">
    <button class="btn ghost sm exp-back" @click="$emit('back')"><Icon name="arrow-left"/> Packs</button>
    <div class="title"><h1 class="title-h">Outlaw scripts</h1><span class="spacer"></span>
      <span class="small muted">{{ reviewed }} of {{ rows.length }} reviewed</span>
      <progress v-if="rows.length" :value="reviewed" :max="rows.length" aria-label="Outlaws reviewed"></progress>
    </div>
    <p class="summary">Every dialogue and line created here is saved under the <b>Outlaws</b> pack by default and edited with the full Dialogue editor. Minimize or expand each dialogue below, or press <b>+</b> to add another dialogue for an outlaw.</p>
    <div v-if="error" class="note bad">{{ error }}</div>
    <div class="outlaw-tools">
      <input type="search" v-model="search" aria-label="Search outlaw scripts" placeholder="Name, crime, location or words…">
      <select v-model="region" aria-label="Region"><option value="">All regions</option><option v-for="g in regions" :key="g">{{ g }}</option></select>
      <select v-model="filter" aria-label="Filter scripts"><option value="">All outlaws</option>
        <option value="todo">To review</option><option value="done">Reviewed</option>
        <option value="has">Has dialogues in pack</option><option value="none">Suggestion only</option>
        <optgroup label="Suggested moment"><option v-for="(m,k) in moments" :key="k" :value="k">{{ m[0] }}</option></optgroup></select>
    </div>
    <div v-if="!current && !error" class="muted">{{ rows.length ? 'No outlaws match these filters.' : 'Loading outlaws…' }}</div>
    <div v-if="current" class="outlaw-desk">
      <nav aria-label="Outlaws" class="outlaw-list">
        <button v-for="r in listed" :key="r.id" :aria-current="current.id === r.id" @click="select(r)">
          <strong>{{ r.name }}</strong><Icon v-if="r.reviewed" name="check" />
          <small>{{ r.region }} · {{ convsOf(r).length ? (convsOf(r).length === 1 ? '1 dialogue' : convsOf(r).length + ' dialogues') : moments[r.moment][0] }}</small>
        </button>
      </nav>
      <div class="outlaw-page" :key="current.id">
        <div class="row-actions"><h2>{{ current.name }}</h2><span class="spacer"></span>
          <label class="check"><input type="checkbox" :checked="current.reviewed" @change="toggleReviewed(current)"> Reviewed</label>
        </div>
        <div class="small muted">{{ current.crime }} · {{ current.place }}, {{ current.region }}</div>

        <details class="outlaw-context" open aria-label="What happened">
          <summary><Icon name="chevron-right"/><b>Bounty notice &amp; quest log</b><span class="small muted"> · {{ current.quest }}</span></summary>
          <div class="oc-grid">
            <div class="oc-notice" v-if="ctx.notice">
              <span class="eyebrow">The bounty notice <span class="faint">· what the party knows</span></span>
              <blockquote>{{ ctx.notice.text }}<footer v-if="ctx.notice.by">— {{ ctx.notice.by }}</footer></blockquote>
              <div class="small muted">{{ ctx.notice.looks }}<template v-if="ctx.notice.lastSeen"> · Last seen: {{ ctx.notice.lastSeen }}</template></div>
            </div>
            <div class="oc-quest" v-if="ctx.mission">
              <span class="eyebrow">In the quest log</span>
              <div><b>{{ ctx.mission }}</b><span class="muted" v-if="ctx.group"> · {{ ctx.group }}</span></div>
              <div class="small" v-if="ctx.summary">{{ ctx.summary }}</div>
              <ol class="oc-steps" v-if="steps.length">
                <li v-for="s in steps" :key="s.key" :class="{here: s.here}">{{ s.name }}<span v-if="s.here && !current.adopted" class="chip main">suggestion</span></li>
              </ol>
              <div class="small" v-if="ctx.ending"><span class="faint">How it ends:</span> {{ ctx.ending }}</div>
            </div>
            <div v-if="!ctx.notice && !ctx.mission" class="small muted">The game catalogue is not built yet, so the notice and quest steps cannot be shown. Build it under Settings.</div>
          </div>
          <div v-if="['Dante', 'Nabila'].includes(current.name)" class="warn-text small">This outlaw has a quest of its own, so check the timing before use. The plugin's carrying checks do not recognise this outlaw.</div>
          <div v-if="current.name === 'Ulzok'" class="warn-text small">This notice is part of a longer quest that continues in “The Hidden Space of the Heart”. Check the exact step before use.</div>
        </details>

        <div class="outlaw-accs" :aria-label="'Dialogues for ' + current.name">
          <section v-for="c in convsOf(current)" :key="c.id" class="outlaw-acc" :class="{open: isOpen(c.id)}">
            <button type="button" class="outlaw-acc-head" :aria-expanded="isOpen(c.id)" @click="toggle(c.id)">
              <Icon :name="isOpen(c.id) ? 'chevron-down' : 'chevron-right'" />
              <span class="outlaw-acc-title">
                <strong>{{ c.name }}</strong>
                <small class="muted">{{ trigLabel(c) }} · {{ lineCount(c) }} {{ lineCount(c) === 1 ? 'line' : 'lines' }}<template v-if="!c.enabled"> · switched off</template></small>
              </span>
              <span class="tag">{{ packName(c.pack) }}</span>
              <span v-if="hasSilent(c)" class="chip">No voice yet</span>
              <span v-else-if="lineCount(c)" class="chip main">Voiced</span>
            </button>
            <div v-if="isOpen(c.id)" class="outlaw-acc-body">
              <DialogueEditor :conv-id="c.id" embedded @deleted="onDeleted(current, c.id)" @duplicated="id => onLinked(current, id)" @copied="id => onLinked(current, id)" />
            </div>
          </section>

          <section v-if="!current.adopted" class="outlaw-acc suggestion" :class="{open: isSuggOpen(current)}">
            <div class="outlaw-acc-head-row">
              <button type="button" class="outlaw-acc-head" :aria-expanded="isSuggOpen(current)" @click="toggleSugg(current)">
                <Icon :name="isSuggOpen(current) ? 'chevron-down' : 'chevron-right'" />
                <span class="outlaw-acc-title">
                  <strong>Suggestion · {{ moments[current.moment][0] }}</strong>
                  <small class="muted">{{ current.lines.length }} {{ current.lines.length === 1 ? 'line' : 'lines' }} · not in Outlaws pack yet</small>
                </span>
              </button>
              <button type="button" class="btn primary sm" :disabled="!!busy" @click="createDialogue(current, { fromSuggestion: true })">
                <span class="spin" v-if="busy === 'adopt'"></span><Icon v-else name="plus" />Create in “Outlaws” &amp; edit
              </button>
            </div>
            <div v-if="isSuggOpen(current)" class="outlaw-sugg-body">
              <div class="small muted"><b>Why these lines:</b> {{ current.why }}</div>
              <div class="outlaw-sugg-lines">
                <div v-for="l in current.lines" :key="l.id" class="outlaw-sugg-line" :data-who="l.speaker">
                  <span class="exp-who">{{ BRIDGE_NAMES[l.speaker] }}</span>
                  <span class="exp-say">{{ l.text }}</span>
                </div>
              </div>
              <div class="row-actions">
                <button type="button" class="btn primary sm" :disabled="!!busy" @click="createDialogue(current, { fromSuggestion: true })">
                  <span class="spin" v-if="busy === 'adopt'"></span><Icon v-else name="plus" />Create in “Outlaws” &amp; edit
                </button>
                <span class="small faint">Creates written lines in the “Outlaws” pack (no ElevenLabs credits spent) and opens the full Dialogue editor right here.</span>
              </div>
            </div>
          </section>

          <div class="outlaw-acc-add" :class="{open: adding}">
            <button type="button" class="outlaw-acc-add-btn" :aria-expanded="adding" @click="adding = !adding">
              <Icon name="plus" />
              <span>Add dialogue for {{ current.name }}</span>
              <span class="spacer"></span>
              <span class="small faint">saved in Outlaws pack</span>
              <Icon :name="adding ? 'chevron-down' : 'chevron-right'" />
            </button>
            <div v-if="adding" class="outlaw-acc-add-opts">
              <span class="small muted">Pick a starting preset (every start, line, branch and condition can be edited right away):</span>
              <div class="outlaw-moment-picks">
                <button v-for="m in momentOrder" :key="m" type="button" class="btn sm" :disabled="!!busy" @click="createDialogue(current, { moment: m })">
                  <Icon name="plus" />{{ moments[m][0] }}
                </button>
                <button type="button" class="btn ghost sm" :disabled="!!busy" @click="createDialogue(current, { moment: 'blank' })">
                  <Icon name="plus" />Blank dialogue
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <VariablesDrawer />
  </div>`
};
