/* CDBanter Studio: the Rotations page. A rotation holds conversations, single lines and whole packs that take turns
   under one shared rule: each time the rotation's moment comes, one of them plays. From web tool 0.8.0 (CONTRACT.md 6l)
   a dialogue's own start decides its part: a backup the rotation picks, one made for a particular moment of the
   rotation's start that plays first then, or one with another kind of start that plays at its own moment under the
   rotation's conditions and switch (convRoles in app.js); each member row says which. Loaded after app.js and map.js. */
'use strict';

// Every order goes by rounds (plugin 0.7.11, CONTRACT.md 6a): each one that can play gets a turn before any gets a second,
// so "random" now works like "shuffle". One plain line each.
const ORDER_CHOICES = [
  { v: 'shuffle', label: 'Everyone once before anyone twice', help: 'Picked at random; each gets a turn before any is heard again, and a new round never starts with the one that just spoke.' },
  { v: 'random', label: 'Random, round by round', help: 'Picked at random among those that haven’t had their turn this round, so it works the same as “Everyone once before anyone twice”.' },
  { v: 'in_order', label: 'In the order listed below', help: 'First, second, third… then from the top again. Drag the list to change the order.' },
];
// What it does when the one it lands on cannot play (web tool 0.8.2, plugin 0.9.1, CONTRACT.md 6m): the user's rule, per
// rotation; the default is what every rotation did before.
const IF_PICK_CHOICES = [
  { v: 'another', label: 'Pick another one right away', help: 'Of the ones that can play at that moment, one plays.' },
  { v: 'wait', label: 'Play nothing until the next time', help: 'The one it landed on has had its turn this round; the rotation waits for its next moment.' },
];
// Every condition present in the page's copy, so the editor never meets a missing field (like fillConv). The members
// are not part of it: they change through their own buttons.
function fillRot(r) {
  const when = {};
  for (const cd of S.info.conditions) when[cd.name] = r.when?.[cd.name] ?? condEmpty(cd);
  when.vars = Array.isArray(r.when?.vars) ? r.when.vars.map(x => Object.assign({}, x)) : [];
  when.played = Array.isArray(r.when?.played) ? r.when.played.map(x => Object.assign({}, x)) : [];
  const out = Object.assign({}, r, { when, notes: r.notes || '', chancePercent: r.chancePercent ?? 100, cooldownMinutes: r.cooldownMinutes ?? 0, order: r.order || 'shuffle', ifPickCannotPlay: r.ifPickCannotPlay || 'another' });
  delete out.members;
  return out;
}
const memberKey = (m) => m.type === 'line' ? (m.custom ? 'custom:' + m.lineKey : 'line:' + m.voice + ':' + m.lineKey) : m.type + ':' + m.id;
// Members that play first in every round (prioNotes in app.js), in words: a calm note, not a warning (plugin 0.7.11: once
// they have had their turn, the others take theirs). One: its own sentence from the web tool. Several in one rotation
// (they share the top priority): one sentence that names up to three.
function prioFirstText(ws) {
  if (ws.length === 1) return ws[0].note;
  const w = ws[0], names = ws.slice(0, 3).map(x => '‘' + x.name + '’');
  const who = ws.length > 3 ? names.join(', ') + ' and ' + (ws.length - 3) + ' more' : andList(names);
  const what = ws.every(x => x.plain) ? 'no conditions' : 'no conditions beyond the rotation’s own';
  const also = w.atTop > ws.length ? `, along with any other priority-${w.priority} member that can play` : '';
  return `${who} have priority ${w.priority} and ${what}, so they play first in every round${also}; the others take their turns after them.`;
}
// the short version on the member's row (a whole pack's row names what in it does it)
const rowPrioFirstText = (x, w) => (x.kind === 'pack' ? `‘${w.name}’ in it has priority ${w.priority} and no conditions: ` : `Priority ${w.priority} and no conditions: `) + 'plays first in every round';

// Why a member can never play in its rotation, in words: both sides of what can never be true together (neverNotes in app.js).
const NEVER_SIDE = { rotation: 'the rotation plays only', start: 'the rotation only starts while', row: 'its “Only when…” here says', dialogue: 'the dialogue’s own “Only if” says', both: 'its conditions together say' };
function neverText(w) {
  if (!w.sides?.length) return 'Can never play here: ' + w.why + '.';
  const side = (x) => `${NEVER_SIDE[x.who]} “${andList(onlyParts(x.when).concat(timeWeatherParts(x.when)))}”`;
  return 'Can never play here: ' + w.sides.map(side).join(', but ') + '.';
}
// whoever speaks in a member, by name ("Damiane"), for the switch "says nothing else from this rotation"
function memberPeople(x) {
  const said = x.kind === 'conversation' ? CDBLogic.lineSteps(x.conv?.steps || []).map(s => s.speaker) : [x.custom ? x.rec?.speaker : x.m.speaker];
  const names = [...new Set(said.filter(Boolean))].map(n => (n === 'controlled' ? 'whoever you play' : who([n])[0]));
  return names.length ? andList(names) : 'whoever speaks in it';
}
const quietSwitchText = (x) => { const p = memberPeople(x); return `While this can play, ${p} ${p.includes(' and ') ? 'say' : 'says'} nothing else from this rotation`; };
// what the switch does right now, on the member's row
function quietText(x, w) {
  const p = memberPeople(x), n = w.others.length;
  if (!n) return `Meant to be all ${p} says here; nothing else in this rotation has ${p} in it`;
  if (w.always) return `Nothing can stop this one, so the ${n} other${n === 1 ? '' : 's'} with ${p} in this rotation never ${n === 1 ? 'plays' : 'play'}. Give it an “Only when…”, or its dialogue an “Only if”`;
  return `While this can play, the ${n} other${n === 1 ? '' : 's'} with ${p} in this rotation ${n === 1 ? 'stays' : 'stay'} quiet`;
}

const RotationsPage = {
  components: { PlayButton },
  setup() {
    const draft = ref(null);
    const status = reactive({ saving: false, msg: '', bad: false, errors: {} });
    const shown = reactive({});
    const add = reactive({ open: '', q: '', checked: {} });
    const dragFrom = ref(-1), dragOver = ref(-1);
    let timer = null, dirty = false, edits = 0, alive = true;
    S.dirty = false;   // edits: as in the dialogue editor (a save during another change)
    // the list: one pack or every pack, grouped by pack or not; "New" makes the rotation in the pack shown
    const rf = reactive(Object.assign({ pack: '', group: false }, lsGet('cdb.rotFilter', {})));
    watch(rf, () => lsSet('cdb.rotFilter', Object.assign({}, rf)));
    if (rf.pack && S.packs.length && !packById(rf.pack)) rf.pack = '';
    const list = computed(() => S.rotations.filter(r => !rf.pack || r.pack === rf.pack));
    const grouped = computed(() => {
      if (!rf.group) return [{ id: '', items: list.value }];
      const by = new Map();
      for (const r of list.value) { if (!by.has(r.pack)) by.set(r.pack, []); by.get(r.pack).push(r); }
      const order = S.packs.map(p => p.id);
      return [...by.entries()].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([id, items]) => ({ id, items }));
    });
    const newPack = computed(() => (rf.pack && packById(rf.pack) && !packById(rf.pack).readOnly ? rf.pack : S.defaultPack));
    const packChoicesEdit = computed(() => S.packs.filter(p => !p.readOnly));
    const choosePack = (e) => choosePackFor(draft.value, e);
    const rot = computed(() => rotationById(S.activeRotation));
    const ro = computed(() => !!rot.value?.readOnly);
    watch(() => [S.rotations.length, S.activeRotation], () => {
      if (!rot.value && S.rotations.length) S.activeRotation = S.rotations[0].id;
      lsSet('cdb.rot', S.activeRotation);
    }, { immediate: true });
    watch(rot, (r, old) => {
      // the open rotation in a fresh copy (its members changed, everything loaded again): keep the editor's own copy
      // while its change is being saved, and when nothing differs, so a pick in its "Only if…" is not lost (web tool
      // 0.7.5; before, the copy was replaced even with a change waiting to be saved)
      if (draft.value && r && draft.value.id === r.id) {
        if (dirty) return;
        const f = fillRot(r);
        if (JSON.stringify(draft.value) !== JSON.stringify(f)) draft.value = JSON.parse(JSON.stringify(f));
        return;
      }
      if (dirty && draft.value && old && draft.value.id === old.id) { clearTimeout(timer); save(draft.value); }
      draft.value = r ? JSON.parse(JSON.stringify(fillRot(r))) : null; status.errors = {}; status.msg = ''; dirty = false;
      for (const k of Object.keys(shown)) delete shown[k];
      add.open = '';
    }, { immediate: true });
    watch(draft, () => {
      if (!draft.value || !rot.value || ro.value) return;
      if (JSON.stringify(draft.value) === JSON.stringify(fillRot(rot.value))) return;
      dirty = true; S.dirty = true; edits++; status.msg = 'Not saved yet…'; clearTimeout(timer); timer = setTimeout(save, 600);
    }, { deep: true });
    async function save(which) {
      const body = which || draft.value; if (!body) return;
      const sent = edits;
      status.saving = true;
      try {
        const d = await api('PUT', `/api/rotations/${body.id}`, body);
        const r = rotationById(body.id); if (r) Object.assign(r, d.item);
        S.lastPublish = d.publish;
        if (draft.value?.id !== body.id) { if (!dirty) S.dirty = false; return; }    // saved on the way out to another rotation
        status.errors = {}; status.bad = !d.publish.ok && !d.publish.skipped;
        if (edits !== sent) { status.msg = 'Not saved yet…'; return; }              // changed again meanwhile: its timer saves it
        status.msg = d.publish.ok ? 'Saved, and saved for the game.' : (d.publish.skipped ? 'Saved (not saved for the game: turned off in Settings).' : 'Saved here. ' + d.publish.message);
        dirty = false; S.dirty = false;
      } catch (e) {
        if (draft.value?.id !== body.id || !alive) { if (!S.mapReturn) toast(`“${body.name}” was not saved: ${e.message}`, true); if (!alive) S.dirty = false; return; }
        status.bad = true; status.msg = e.message + ' Look for the red notes below.'; status.errors = e.data?.errors || {};
      }
      finally { status.saving = false; }
    }
    async function create() {
      try {
        const d = await api('POST', '/api/rotations', { name: 'New rotation', pack: newPack.value });
        applyAll(d); S.activeRotation = d.item.id;
        toast(`Made a new rotation in “${packName(d.item.pack)}”. Put in what takes turns, then pick when its moment comes.`);
      } catch (e) { toast(e.message, true); }
    }
    async function makeCopy() {
      try {
        const d = await api('POST', `/api/rotations/${draft.value.id}/copy`, {});
        applyAll(d); S.activeRotation = d.item.id;
        toast(`Made your own copy in “${packName(d.item.pack)}”. Change it as you like.`);
      } catch (e) { toast(e.message, true); }
    }
    async function del() {
      const r = draft.value; if (!r) return;
      clearTimeout(timer); dirty = false; S.dirty = false;
      try {
        if (!confirm(`Delete the rotation “${r.name}”?`)) return;
        const d = await api('DELETE', `/api/rotations/${r.id}`);
        applyAll(d); toast('Deleted'); S.activeRotation = S.rotations[0]?.id || '';
      } catch (e) {
        if (e.status !== 409) { toast(e.message, true); return; }
        const names = (e.data?.errors?.usedBy || []).map(u => '“' + (u.name || u.id) + '”');
        if (!confirm(`“${r.name}” has ${names.length} thing${names.length === 1 ? '' : 's'} in it:\n  ${names.join('\n  ')}\n\nDelete it anyway? Dialogues in it then follow their own start again.`)) return;
        try { const d = await api('DELETE', `/api/rotations/${r.id}?force=1`); applyAll(d); toast('Deleted. What was in it follows its own start again.'); S.activeRotation = S.rotations[0]?.id || ''; }
        catch (e2) { toast(e2.message, true); }
      }
    }
    // ---------------------------------------------------------------- what is in it
    const members = computed(() => (rot.value?.members || []).map(m => Object.assign({ m }, memberInfo(m))));
    const plays = computed(() => rotationPlays(rot.value));
    async function setMembers(body, msg) {
      try {
        const d = await api('POST', `/api/rotations/${draft.value.id}/members`, body);
        applyAll(d); resolveMembers();
        if (msg) toast(msg);
        return true;
      } catch (e) { toast(e.message, true); return false; }
    }
    function moveMember(i, d) {
      const list = (rot.value.members || []).slice(); const j = i + d;
      if (j < 0 || j >= list.length) return;
      list.splice(j, 0, list.splice(i, 1)[0]); setMembers({ members: list });
    }
    function dropMember(i) {
      if (dragFrom.value < 0) return;
      const list = (rot.value.members || []).slice();
      list.splice(i, 0, list.splice(dragFrom.value, 1)[0]); dragFrom.value = dragOver.value = -1; setMembers({ members: list });
    }
    async function takeOut(x) {
      // still in through a whole pack of this rotation: say so, and how to take it out for good
      const pid = x.kind === 'pack' ? '' : packThatBringsIn(rot.value, x.m), rname = rot.value.name;
      const what = x.kind === 'conversation' ? `“${x.name}” left the rotation; it follows its own start again.` : 'Taken out of the rotation.';
      await setMembers({ remove: [x.m] }, pid ? '' : what);
      if (pid) toast(stillInText(x.name, rname, pid), false, 9000);
    }
    // A single line becomes a dialogue in the line's place: same position, "Only when…" and priority. More lines go into it there.
    async function makeDialogue(x) {
      const rid = rot.value.id, rname = rot.value.name;
      try {
        if (meTimer) { clearTimeout(meTimer); await saveWhen(); }
        if (dirty) { clearTimeout(timer); await save(draft.value); }
        const line = x.custom ? { custom: true, lineKey: x.m.lineKey } : { voice: x.m.voice, lineKey: x.m.lineKey, speaker: x.m.speaker };
        const d = await api('POST', '/api/conversations/from-line', { line, rotation: rid });
        applyAll(d); openConv(d.item);
        toast(`Made the dialogue “${d.item.name}”. It has the line’s place in the rotation “${rname}”. Add more lines to it here.`);
      } catch (e) { toast(e.message, true); }
    }
    function toggleAdd(kind) { add.open = add.open === kind ? '' : kind; add.q = ''; }
    const inHere = computed(() => new Set((rot.value?.members || []).map(memberKey)));
    // any conversation may be in several rotations; only the ones already in this one are left out
    const candidates = computed(() => {
      const w = add.q.toLowerCase().split(/\s+/).filter(Boolean);
      return S.convs.filter(c => !inHere.value.has('conversation:' + c.id))
        .filter(c => w.every(x => (c.name + ' ' + packName(c.pack) + ' ' + c.steps.map(s => S.lineCache[stepKey(s)]?.text || recCaption(recOf(s))).join(' ')).toLowerCase().includes(x)));
    });
    const nAdd = computed(() => candidates.value.filter(c => add.checked[c.id]).length);
    async function putIn() {
      const ids = candidates.value.filter(c => add.checked[c.id]).map(c => ({ type: 'conversation', id: c.id }));
      if (!ids.length) return;
      await setMembers({ add: ids }, `Put ${ids.length} into “${draft.value.name}”.`);
      for (const k of Object.keys(add.checked)) delete add.checked[k];
      add.open = '';
    }
    const packChoices = computed(() => S.packs.filter(p => !inHere.value.has('pack:' + p.id)));
    function putPack(p) { setMembers({ add: [{ type: 'pack', id: p.id }] }, `The pack “${p.name}” is in “${draft.value.name}” now: everything in it takes turns, also what is added to it later.`); add.open = ''; }
    function addLine() {
      const name = draft.value.name;
      S.picker = { title: `Put a line into “${name}”`, onPick: async (l) => {
        S.lineCache[l.voice + '|' + l.key] = l;
        const m = l.custom ? { type: 'line', lineKey: l.key, custom: true } : { type: 'line', speaker: l.bridge || (heardStart(draft.value?.trigger) ? 'heard' : 'controlled'), voice: l.voice, lineKey: l.key };
        S.picker = null;
        if (inHere.value.has(memberKey(m))) { toast('That line is in this rotation already.'); return; }
        if (await setMembers({ add: [m] }, `Put the line into “${name}”.`)) expansionAdded(l);
      }, onWrite: (w) => { S.picker = null; writeLine(w); } };
    }
    // "Write a line" (web tool 0.4.0): a new custom line in the rotation's pack, put into the rotation at once. Also from
    // its line picker when the search finds nothing (w: the words typed, and the speaker picked there). Who says it:
    // that speaker, else the one of the last line in the rotation, else Kliff.
    function writeLine(w = null) {
      const r = draft.value; if (!r) return;
      const lastLine = [...members.value].reverse().find(x => x.kind === 'line' && MAIN.includes(x.speaker));
      const rid = r.id, name = r.name;
      S.writeLine = { pack: r.pack, conversation: '', caption: w?.text || '', speaker: w?.speaker || lastLine?.speaker || 'Kliff',
        doneText: `Wrote the line and put it into “${name}”. It goes to the game once it has a voice.`,
        onDone: async (rec) => {
          try {
            const d = await api('POST', `/api/rotations/${rid}/members`, { add: [{ type: 'line', lineKey: rec.lineKey, custom: true }] });
            applyAll(d); resolveMembers();
          } catch (e) { toast(e.message, true); }
        } };
    }
    const startLabel = (c) => rotationsOf(c).length ? 'in rotation “' + rotationsOf(c).map(r => r.name).join('”, “') + '”' : trigLabel(c);
    function openConv(c) { S.activeConv = c.id; S.tab = 'conversations'; }
    const firstLine = (c) => { const s = c.steps[0]; return s ? (s.soundFormat ? (recCaption(recOf(s)) || s.lineKey) : (S.lineCache[stepKey(s)]?.text || s.lineKey)) : '(no lines in it)'; };
    watch(() => members.value.map(x => x.conv).filter(Boolean), (cs) => resolveLines(cs.flatMap(c => c.steps.slice(0, 1))), { immediate: true });
    const recItem = (r) => (r ? { custom: true, id: r.id } : null);
    function memberSub(x) {
      if (x.kind === 'conversation') return x.conv ? `Dialogue · ${x.conv.steps.length} line${x.conv.steps.length === 1 ? "" : "s"}${x.off ? ' · switched off' : ''}` : 'It was deleted; take it out.';
      if (x.kind === 'pack') {
        if (!x.pack) return 'It was deleted; take it out.';
        // a rotation may play the very pack it is saved in: say so, and that the pack's rotations never come in
        const own = draft.value && draft.value.pack === x.pack.id ? ', the one this rotation is saved in' : '';
        if (!x.pack.on) return `Whole pack${own} · switched off, so it brings in nothing now`;
        const n = x.count, rots = S.rotations.some(r => r.pack === x.pack.id);
        const inDlg = packLinesInDialogues(x.pack.id).length;
        return `Whole pack${own} · brings in ${n.conversations} dialogue${n.conversations === 1 ? '' : 's'} and ${n.lines} custom line${n.lines === 1 ? "" : "s"} right now${rots ? ', never the rotations saved in it' : ''}`
          + (inDlg ? ` · ${inDlg} more of its lines ${inDlg === 1 ? 'plays' : 'play'} only inside ${inDlg === 1 ? 'the dialogue that says it' : 'the dialogues that say them'}` : '');
      }
      if (x.custom) return x.rec ? `Custom line · ${whoName(whoKey(x.rec))} · ${x.rec.packName}${x.off ? ' (switched off)' : ''}` : 'It was deleted; take it out.';
      if (x.missing) return 'Not found in the line list (a game patch may have changed it); take it out.';
      return `Game line · ${x.speaker === 'heard' ? lineVoice(x.line) : BRIDGE_NAMES[x.speaker] || x.speaker}`;
    }
    const memberIcon = (x) => ({ conversation: 'chat', pack: 'layers', line: 'lines' })[x.kind];
    // ---------------------------------------------------------------- each member's part here (web tool 0.8.0, CONTRACT.md 6l)
    // A dialogue's own start decides it (convRoles): a backup the rotation picks, one made for a particular moment of this
    // rotation's start (plays first then), or one with another kind of start (plays at its own moment). A line is a backup.
    const q = (s) => '‘' + s + '’';
    // each row's part, worked out once per change (the template asks for it four times per row)
    const rowRoles = computed(() => new Map(members.value.map(x => [memberKey(x.m), roleText(x)])));
    const rowRole = (x) => rowRoles.value.get(memberKey(x.m)) || null;
    function roleText(x) {
      const r = rot.value;
      if (!r) return null;
      if (x.kind === 'conversation') {
        if (!x.conv) return null;
        const y = roleIn(x.conv, r.id);
        const ownPhrase = y.ownStarts?.length ? orList(y.ownStarts.map(s => startWords(s.trigger))) : startWords(x.conv.trigger);
        if (y.role === 'particular') return { role: y.role, text: `Plays first ${ownPhrase}` + (y.alsoBackup ? '; also a backup this rotation picks from' : '; this rotation’s backups do not play then') };
        if (y.role === 'own') return { role: y.role, text: `Plays at its own moment, ${ownPhrase}` + (y.alsoBackup ? ', and also as a backup this rotation picks from' : '; this rotation adds its conditions and switch') };
        if (y.first) return { role: 'backup', text: `A backup here: it plays at its own moment through “${y.firstName}”` };
        return { role: 'backup', text: 'A backup: one of what this rotation picks from' };
      }
      if (x.kind === 'pack') {
        if (!x.pack || !x.pack.on) return null;
        const from = plays.value.filter(p => p.row === 'pack:' + x.pack.id);
        const name = (p) => q(S.convs.find(c => c.id === p.convId)?.name || p.convId);
        const part = from.filter(p => p.role === 'particular'), own = from.filter(p => p.role === 'own');
        const rest = from.length - part.length - own.length;
        if (!part.length && !own.length) return { role: 'backup', text: 'Everything it brings in is a backup this rotation picks from' };
        // web tool 0.8.1 (a rotation "could potentially hold dozens of entries"): counts on the row, the names when pointed at
        const bits = [];
        if (part.length) bits.push(`${part.length} ${part.length === 1 ? 'plays' : 'play'} first at ${part.length === 1 ? 'its' : 'their'} own moment`);
        if (own.length) bits.push(`${own.length} ${own.length === 1 ? 'has' : 'have'} another kind of start`);
        if (rest) bits.push(`${rest} ${rest === 1 ? 'backup' : 'backups'}`);
        const full = [];
        if (part.length) full.push('Play first at their own moment, ahead of the backups: ' + part.map(name).join(', ') + '.');
        if (own.length) full.push('Play at their own moment (another kind of start): ' + own.map(name).join(', ') + '.');
        if (rest) full.push(`The other ${rest} ${rest === 1 ? 'is a backup' : 'are backups'} this rotation picks from.`);
        return { role: 'mixed', text: bits.join(' · '), full: full.join(' ') };
      }
      return { role: 'backup', text: 'A backup: one of what this rotation picks from' };
    }
    // the names of what the dialogues in it start on (a memory, a place, a quest…), for the words on their rows
    watch(() => plays.value.map(p => p.convId).filter(Boolean).join(','), () => {
      for (const p of plays.value) { const c = p.convId && S.convs.find(x => x.id === p.convId); if (c) needConvNames(c); }
    }, { immediate: true });
    // ---------------------------------------------------------------- one member's own conditions
    // Any member may have its own "only when…" in this rotation, checked on top of the rotation's own when the
    // rotation picks; one that cannot play then is passed over. A conversation (or a whole pack) may also bring its
    // own conditions along ("ownWhen"); the web tool joins the two (convs.member_when). One member open at a time.
    // A single line, and a whole pack, also has its priority here (plugin 0.7.10: of what can play, the rotation picks
    // among the highest). A pack's counts for every line and dialogue it brings in, and a dialogue with a higher one of
    // its own keeps it (web tool 0.6.12); a dialogue on its own row goes by its own Priority box.
    const me = reactive({ key: '', rid: '', when: null, ownWhen: false, quietOthers: false, priority: 0, shown: {}, err: '', saving: false });
    let meTimer = null;
    const fillWhen = (w) => {
      const out = {};
      for (const cd of S.info.conditions) out[cd.name] = w?.[cd.name] ?? condEmpty(cd);
      out.vars = Array.isArray(w?.vars) ? w.vars.map(x => Object.assign({}, x)) : [];
      out.played = Array.isArray(w?.played) ? w.played.map(x => Object.assign({}, x)) : [];
      return out;
    };
    const compactWhen = (w) => {
      const out = {};
      for (const cd of S.info.conditions) if (condUsed({ when: w }, cd)) out[cd.name] = w[cd.name];
      if (w?.vars?.length) out.vars = w.vars;
      if (w?.played?.length) out.played = w.played;
      return out;
    };
    const meWhenExtraMap = new Map();
    const setMeWhenExtra = (k, el) => { if (el) meWhenExtraMap.set(k, el); else meWhenExtraMap.delete(k); };
    function addMeCond(name) {
      if (!name) return;
      if (name === 'var') meWhenExtraMap.get(me.key)?.addVar();
      else if (name === 'played:this') meWhenExtraMap.get(me.key)?.addPlayed('this');
      else if (name === 'played:other') meWhenExtraMap.get(me.key)?.addPlayed('other');
      else me.shown[name] = true;
    }
    function openWhen(x) {
      flushWhen();
      const k = memberKey(x.m);
      if (me.key === k) { me.key = ''; me.when = null; return; }
      Object.assign(me, { key: k, rid: rot.value.id, when: fillWhen(x.m.when), ownWhen: !!x.m.ownWhen, quietOthers: !!x.m.quietOthers, priority: x.m.priority || 0, shown: {}, err: '' });
    }
    const meRows = computed(() => (me.when ? condTop(S.info.conditions).filter(c => me.shown[c.name] || condRowUsed({ when: me.when }, c)) : []));
    const meAddable = computed(() => condGroupsOf(condTop(S.info.conditions).filter(c => !meRows.value.includes(c) && condOffered(c))));
    function meRemove(c) { clearCond(me.when, c); delete me.shown[c.name]; }
    watch(() => [me.key, JSON.stringify(me.when), me.ownWhen, me.priority, me.quietOthers], (now, old) => {
      if (!me.key || !old || now[0] !== old[0]) return;          // opening or closing a member is not a change
      clearTimeout(meTimer); meTimer = setTimeout(saveWhen, 600); me.err = '';
    });
    function flushWhen() { if (meTimer) { clearTimeout(meTimer); saveWhen(); } }
    async function saveWhen() {
      meTimer = null;
      const r = rotationById(me.rid); if (!r || !me.key || !me.when) return;
      const list = (r.members || []).map(m => {
        if (memberKey(m) !== me.key) return m;
        const out = Object.assign({}, m); delete out.when; delete out.ownWhen; delete out.priority; delete out.quietOthers;
        const w = compactWhen(me.when); if (Object.keys(w).length) out.when = w;
        if (me.ownWhen && m.type !== 'line') out.ownWhen = true;
        if (me.quietOthers && m.type !== 'pack') out.quietOthers = true;
        if (m.type !== 'conversation' && me.priority !== '' && Number(me.priority)) out.priority = Number(me.priority);
        return out;
      });
      me.saving = true;
      try { const d = await api('POST', `/api/rotations/${r.id}/members`, { members: list }); applyAll(d); resolveMembers(); }
      catch (e) { me.err = Object.values(e.data?.errors || {}).join(' ') || e.message; }
      finally { me.saving = false; }
    }
    watch(() => rot.value?.id, () => { flushWhen(); me.key = ''; me.when = null; });
    // the names of the quests, places, memories… in the rotation's and its members' conditions, for the words below
    watch(() => rot.value, (r) => {
      for (const w of [r?.when].concat((r?.members || []).map(m => m.when))) for (const cd of S.info.conditions) if (cd.type === 'keys') needNames(cd.catalog, w?.[cd.name]);
    }, { immediate: true });
    // in words, for the member's row: "only when it rains and at night", "also its own conditions", "priority 10"
    function memberWhenText(m, conv) {
      const w = m.when || {};
      const parts = onlyParts(w).concat(timeWeatherParts(w));
      const bits = [];
      // the priority first, so a narrow row that is cut short still shows it
      const prio = m.type === 'conversation' ? conv?.priority || 0 : m.priority || 0;
      if (prio) bits.push(`priority ${prio}` + (m.type === 'pack' ? ' for everything it brings in' : ''));
      if (parts.length) bits.push('only ' + andList(parts));
      if (m.ownWhen) bits.push(m.type === 'pack' ? 'each dialogue in it also keeps its own conditions' : 'its own conditions count too');
      return bits.join(' · ');
    }
    const memberOwner = (x) => (draft.value ? { kind: 'member', id: draft.value.id, member: memberKey(x.m), label: x.name + ' (in the rotation ' + draft.value.name + ')' } : null);
    // conditions the web tool cannot join with the conversation's own (both say a place, a drawn area, the weather
    // or the clock): the publish report names them (memberNotes); the row says so before that
    const OVERLAP = ['inRegions', 'inAreas', 'weatherIs', 'timeBetween'];
    function memberClash(x) {
      if (!x.m.ownWhen || x.kind !== 'conversation' || !x.conv) return '';
      const mine = x.m.when || {}, own = x.conv.when || {};
      const both = OVERLAP.filter(k => condUsed({ when: mine }, condDefOf(k) || { name: k }) && condUsed({ when: own }, condDefOf(k) || { name: k }) && JSON.stringify(mine[k]) !== JSON.stringify(own[k]));
      return both.length ? 'Both this member and the dialogue itself set “' + both.map(k => condDefOf(k)?.label || k).join('”, “') + '”: what both allow counts (a smaller place inside a bigger one counts as the smaller one); if they have nothing in common, this member\'s choice counts.' : '';
    }
    const publishNotes = computed(() => (S.lastPublish?.memberNotes || []).filter(n => n.rotation === draft.value?.id));
    // ---------------------------------------------------------------- members that play first in every round (0.6.13)
    // From the save report (prioNotes): a summary above the members, a line on each such member's row, and a button that
    // opens its Priority box (a line's or pack's in its "Only when…", a dialogue's in the dialogue itself; a dialogue
    // raised by its pack's row: that row's, from "row" in the note).
    const prioFirst = computed(() => prioNotes().filter(w => w.rotation === draft.value?.id));
    const rowPrioFirst = (x) => prioFirst.value.filter(w => w.row === memberKey(x.m));
    // members that can never play here, and those that keep others quiet (CONTRACT.md 6v), each on its row; the link opens
    // where the conditions that do not fit are: the row's own, or the dialogue
    const rowNever = (x) => neverNotes().filter(w => w.rotation === draft.value?.id && w.row === memberKey(x.m));
    const rowQuiet = (x) => (x.m.quietOthers ? quietNotes().filter(w => w.rotation === draft.value?.id && w.row === memberKey(x.m)) : []);
    watch(() => neverNotes().filter(w => w.rotation === draft.value?.id), (ws) => {      // the names of the quests, places… in them
      for (const w of ws) for (const x of w.sides) for (const cd of S.info.conditions) if (cd.type === 'keys') needNames(cd.catalog, x.when[cd.name]);
    }, { immediate: true });
    const neverInDialogue = (w) => !!w.conversation && w.sides.some(s => s.who === 'dialogue');
    function openNever(x, w) {
      if (neverInDialogue(w)) { const c = S.convs.find(y => y.id === w.conversation); if (c) openConv(c); return; }
      if (me.key !== memberKey(x.m)) openWhen(x);
      nextTick(() => document.querySelector('.member-when')?.scrollIntoView({ block: 'center' }));
    }
    function openPriority(w) {
      if (w.conversation && w.from !== 'row') { openConvPriority(w.conversation); return; }
      const x = members.value.find(y => memberKey(y.m) === w.row); if (!x) return;
      if (me.key !== w.row) openWhen(x);
      nextTick(() => { const el = document.querySelector('.member-when .mprio input'); el?.scrollIntoView({ block: 'center' }); el?.focus(); });
    }
    // ---------------------------------------------------------------- the rule
    const trigGroups = computed(() => (S.info.triggerGroups || []).map(g => ({ g, items: S.info.triggers.filter(t => t.group === g.name && !['manual', 'rotation'].includes(t.kind) && startOffered(t, S.rotations.some(r => r.id === S.activeRotation && r.trigger?.kind === t.kind))) })).filter(x => x.items.length));
    const trigDef = computed(() => trigDefOf(draft.value?.trigger?.kind));
    function setTrigger(kind) {
      const def = trigDefOf(kind), t = { kind };
      for (const fd of def.fields) t[fd.name] = draft.value.trigger[fd.name] ?? (LIST_FIELDS.includes(fd.type) ? [] : fd.default);
      draft.value.trigger = t;
    }
    function useMyPosition() {
      const pos = S.game.now?.position;
      if (!Array.isArray(pos)) { toast('The game has not reported where you stand.', true); return; }
      Object.assign(draft.value.trigger, { x: Math.round(pos[0] * 10) / 10, y: Math.round(pos[1] * 10) / 10, z: Math.round(pos[2] * 10) / 10 });
      delete draft.value.trigger.anyHeight;
    }
    const condRows = computed(() => condTop(S.info.conditions).filter(c => shown[c.name] || condRowUsed(draft.value, c)));
    const addable = computed(() => condTop(S.info.conditions).filter(c => !condRows.value.includes(c) && condOffered(c)));
    const rotWhenExtra = ref(null);
    function addRotCond(name) {
      if (!name) return;
      if (name === 'var') rotWhenExtra.value?.addVar();
      else if (name === 'played:other') rotWhenExtra.value?.addPlayed('other');
      else shown[name] = true;
    }
    function removeCond(c) { clearCond(draft.value.when, c); delete shown[c.name]; }
    const addableGroups = computed(() => condGroupsOf(addable.value));
    const owner = computed(() => draft.value ? { kind: 'rotation', id: draft.value.id, label: 'rotation ' + draft.value.name, item: draft.value } : null);
    const err = (k) => status.errors[k];
    function testMoment() { sendToGame('test_trigger', { rotationId: draft.value.id }, `act as if the moment of the rotation “${draft.value.name}” came`); }
    onBeforeUnmount(() => { alive = false; if (dirty) { clearTimeout(timer); save(draft.value); } });
    const sentence = computed(() => rotationSentence(draft.value, plays.value));
    const nInList = (r) => rotationPlays(r).length;
    const expHere = computed(() => rotExpansionCount(rot.value));
    const plural = (k, word) => k + ' ' + word + (k === 1 ? '' : 's');
    return { rf, list, grouped, newPack, packChoicesEdit, choosePack, packById,
      S, draft, ro, status, create, del, makeCopy, members, plays, moveMember, dropMember, takeOut, makeDialogue, add, toggleAdd, candidates, nAdd, putIn,
      packChoices, putPack, addLine, writeLine, startLabel, openConv, openPack, firstLine, recItem, memberSub, memberIcon, packName, packItems,
      trigGroups, trigDef, setTrigger, useMyPosition, condRows, addable, addableGroups, shown, rotWhenExtra, addRotCond, removeCond, owner, err, testMoment, sentence, nInList, plural, ORDER_CHOICES,
      IF_PICK_CHOICES, ifPickMissing,
      dragFrom, dragOver, supports, notInGame,
      me, openWhen, meRows, meAddable, meRemove, setMeWhenExtra, addMeCond, memberWhenText, memberOwner, memberClash, publishNotes, memberKey, rowRole,
      prioFirst, rowPrioFirst, openPriority, prioFirstText, rowPrioFirstText, rowNever, rowQuiet, neverText, neverInDialogue, openNever, quietText, quietSwitchText,
      condParts, condOffered, condUsed, condNotListed, isExpansion, rotExpansionCount, expCountText, openExpansion, expHere };
  },
  template: `
  <div class="convs">
    <aside class="clist">
      <div class="head">
        <div class="list-title"><h2>Rotations</h2><Help k="rotation" /><span class="count">{{ S.rotations.length }}</span><span class="spacer"></span><button class="btn primary sm" @click="create" :title="'A new rotation in “' + packName(newPack) + '”'"><Icon name="plus" />New</button></div>
        <p class="pagedef">A <b>rotation</b> is one shared rule under which dialogues, single lines and whole packs take turns: each time its moment comes, <b>one</b> of them plays, so they do not pile up. New ones go into “{{ packName(newPack) }}”.</p>
        <div class="lfilters one">
          <select v-model="rf.pack" aria-label="Pack" title="Show the rotations of one pack"><option value="">Every pack</option><option v-for="p in S.packs" :key="p.id" :value="p.id">{{ p.name }}{{ p.on ? '' : ' (off)' }}</option></select>
          <label class="check groupby"><input type="checkbox" v-model="rf.group"> Group by pack</label>
        </div>
      </div>
      <div class="items">
        <div v-if="!S.rotations.length" class="empty rot">No rotations yet.<br>Press <b>New</b>, or in a dialogue choose “Put it in a rotation”.</div>
        <div v-else-if="!list.length" class="empty rot">No rotation in this pack.</div>
        <template v-for="g in grouped" :key="g.id">
        <div class="groupname eyebrow" v-if="g.id"><span class="ellip">{{ packName(g.id) }}</span><span class="gcount">{{ g.items.length }}</span><span class="faint" v-if="packById(g.id)?.on === false">off</span></div>
        <div v-for="r in g.items" :key="r.id" class="citem" :class="{sel: r.id===S.activeRotation, off: !r.enabled || packById(r.pack)?.on === false}" @click="S.activeRotation = r.id">
          <span class="citem-icon"><Icon name="rotate" /></span>
          <div style="min-width:0">
            <div class="n" :title="r.name">{{ r.name }}</div>
            <div class="sub"><span>{{ nInList(r) }} to pick from<span v-if="!r.enabled"> · switched off</span></span><span class="tag" v-if="r.pack && !rf.group" :title="'Pack: ' + packName(r.pack) + (packById(r.pack)?.on === false ? ' (switched off)' : '')" :class="{off: packById(r.pack)?.on === false}">{{ packName(r.pack) }}</span>
              <button type="button" class="expmark" v-if="rotExpansionCount(r)" @click.stop="openExpansion({ kind: 'rotation', id: r.id, name: r.name })" :title="expCountText(rotExpansionCount(r), 'in it') + ' Click to replace them with new voice lines.'" :aria-label="'Expansion lines: ' + rotExpansionCount(r)"><Icon name="alert" />{{ rotExpansionCount(r) }}</button></div>
          </div>
        </div>
        </template>
      </div>
    </aside>
    <section class="editor" v-if="draft">
      <div class="note info ro-note" v-if="ro">This rotation comes with the Original Pack, so it cannot be changed here. Make your own copy to change it; the copy has the same rule and the same things in it.
        <div class="row-actions"><button class="btn sm primary" @click="makeCopy"><Icon name="copy" />Make my own copy</button></div></div>
      <fieldset class="ro-set" :disabled="ro">
      <div class="title">
        <input type="text" v-model="draft.name" aria-label="Rotation name" maxlength="80" :title="draft.name">
        <label class="check"><input type="checkbox" class="switch" v-model="draft.enabled"> Switched on</label>
        <span class="pack"><Icon name="layers" /><label for="cdb-rpack">Saved in</label>
          <select id="cdb-rpack" :value="draft.pack" @change="choosePack" :title="'Saved in the pack “' + packName(draft.pack) + '”: it is switched on or off and shared with that pack'">
            <option v-if="ro" :value="draft.pack">{{ packName(draft.pack) }}</option>
            <option v-for="p in packChoicesEdit" :key="p.id" :value="p.id">{{ p.name }}{{ p.tier === 'cdbanter' ? ' (Original Pack)' : '' }}{{ p.on ? '' : ' (off)' }}</option>
            <option value="__new">New pack…</option>
          </select>
          <button type="button" class="btn ghost icon sm" @click="openPack(draft.pack)" :title="'Open the pack “' + packName(draft.pack) + '” on the Packs tab'" aria-label="Open the pack"><Icon name="link" /></button><Help k="pack" /></span>
        <span class="saved" :class="{bad: status.bad, pending: status.saving || status.msg === 'Not saved yet…'}" role="status">{{ status.saving ? 'Saving…' : status.msg }}</span>
      </div>
      <div class="err" v-if="err('name')">{{ err('name') }}</div>
      <div class="note" v-if="packById(draft.pack)?.on === false">The pack “{{ packName(draft.pack) }}” is switched off, so this rotation is not sent to the game and what is in it follows its own start. Switch the pack on on the <a href="#" @click.prevent="openPack(draft.pack)">Packs tab</a>.</div>
      <p class="summary big-summary">{{ sentence }}</p>
      </fieldset>
      <div class="note info prio-first" v-if="prioFirst.length">{{ prioFirstText(prioFirst) }}
        <div class="row-actions" v-if="!ro"><button v-for="w in prioFirst.slice(0, 4)" :key="w.id" class="btn sm" @click="openPriority(w)" :title="'Open the Priority box of ‘' + w.name + '’'"><span class="ellip">{{ prioFirst.length === 1 ? 'Open its Priority box' : 'Priority of ‘' + w.name + '’' }}</span></button></div></div>

      <div class="card" data-tour="members">
        <h3>In this rotation <Help k="member" /><span class="small">{{ members.length }} · {{ plays.length }} to pick from</span><span class="sec-actions" v-if="!ro">
          <button class="btn sm" :class="{on: add.open === 'conv'}" @click="toggleAdd('conv')" :aria-expanded="add.open === 'conv'"><Icon name="chat" />Dialogues</button>
          <button class="btn sm" @click="addLine"><Icon name="lines" />A line</button>
          <button class="btn sm" @click="writeLine()" :title="'A new custom line in “' + packName(draft.pack) + '”, put into this rotation: write its words now, make its voice now or later'"><Icon name="pencil" />Write a line</button>
          <button class="btn sm" :class="{on: add.open === 'pack'}" @click="toggleAdd('pack')" :aria-expanded="add.open === 'pack'"><Icon name="layers" />A whole pack</button>
        </span></h3>
        <div v-if="add.open === 'conv'" class="addbox">
          <div class="searchfield"><Icon name="search" /><input type="search" v-model="add.q" placeholder="Find dialogues by name, pack or what is said…" aria-label="Find dialogues"></div>
          <div class="hint">Each one’s own start decides how it plays here: by hand, or the same start as this rotation’s, makes it a backup this rotation picks; the same kind of start made for a particular moment (one memory, one place…) plays first at that moment; another kind of start plays at its own moment, with this rotation’s conditions and switch. Their own chance and “how often” count too. To keep a dialogue's own conditions, or give it extra ones here (only at night, only in rain…), use “Only when…” on its row. A dialogue can be in several rotations.</div>
          <div class="addlist">
            <label v-for="c in candidates" :key="c.id" class="check addrow"><input type="checkbox" v-model="add.checked[c.id]"> <span class="n ellip" :title="c.name">{{ c.name }}</span> <span class="small muted ellip">{{ startLabel(c) }}</span></label>
            <div v-if="!candidates.length" class="small muted">No other dialogues{{ add.q ? ' match' : '' }}.</div>
          </div>
          <div class="row-actions"><button class="btn primary sm" :disabled="!nAdd" @click="putIn">Put {{ nAdd || '' }} in</button><button class="btn ghost sm" @click="add.open = ''">Close</button></div>
        </div>
        <div v-if="add.open === 'pack'" class="addbox">
          <div class="hint">A whole pack brings in all its dialogues and custom lines, also the ones added to it later. It never brings in the rotations saved in it.</div>
          <div class="addlist">
            <div v-for="p in packChoices" :key="p.id" class="addrow packrow">
              <span class="citem-icon"><Icon name="layers" /></span>
              <span style="min-width:0"><span class="n ellip" :title="p.name">{{ p.name }}</span><span class="small muted"> · {{ p.tierName }} · {{ p.on ? plural(packItems(p.id).conversations, 'dialogue') + ', ' + plural(packItems(p.id).lines, 'custom line') : 'switched off' }}</span></span>
              <button class="btn sm" @click="putPack(p)">Put in</button>
            </div>
            <div v-if="!packChoices.length" class="small muted">Every pack is in this rotation already.</div>
          </div>
          <div class="row-actions"><button class="btn ghost sm" @click="add.open = ''">Close</button></div>
        </div>
        <div class="note expnote" v-if="expHere">{{ expCountText(expHere, 'here') }}
          <div class="row-actions" v-if="!ro"><button class="btn sm" @click="openExpansion({ kind: 'rotation', id: draft.id, name: draft.name })"><Icon name="swap" />Replace with new voice lines…</button></div></div>
        <div v-if="!members.length && !add.open" class="muted">Nothing in it yet. Put in dialogues, single lines (game lines or custom lines) or a whole pack with the buttons above, or write a new line for it.</div>
        <div class="members">
          <template v-for="(x, i) in members" :key="i + ':' + x.name">
          <div class="member any" :class="{'drag-over': dragOver===i, off: x.off || x.missing, open: me.key === memberKey(x.m)}"
               :draggable="!ro && me.key !== memberKey(x.m) && !S.lineEditing" @dragstart="dragFrom=i" @dragover.prevent="!ro && (dragOver=i)" @dragleave="dragOver=-1" @drop="!ro && dropMember(i)" @dragend="dragFrom=dragOver=-1">
            <div class="num" title="Drag to reorder"><Icon name="grip" />{{ i+1 }}</div>
            <div class="mkind">
              <PlayButton v-if="x.kind === 'line'" :line="x.custom ? recItem(x.rec) : x.line" small />
              <span v-else class="citem-icon"><Icon :name="memberIcon(x)" /></span>
            </div>
            <div style="min-width:0">
              <a href="#" v-if="x.kind === 'conversation' && x.conv" class="n" @click.prevent="openConv(x.conv)">{{ x.name }}</a>
              <a href="#" v-else-if="x.kind === 'pack' && x.pack" class="n" @click.prevent="openPack(x.pack.id)">{{ x.name }}</a>
              <LineText v-else-if="x.kind === 'line' && x.custom && x.rec" class="n line" :rec="x.rec" :ro="ro" :empty="x.name" />
              <span v-else class="n" :class="{line: x.kind === 'line'}">{{ x.name }}</span>
              <div class="small ellip" :title="memberSub(x)"><span class="first" v-if="x.kind === 'conversation' && x.conv">{{ firstLine(x.conv) }} · </span><span class="muted">{{ memberSub(x) }}</span> <ExpBadge v-if="x.kind === 'line' && !x.custom && isExpansion(x.line)" /></div>
              <div class="small mrole" v-if="rowRole(x)" :data-role="rowRole(x).role" :title="rowRole(x).full || rowRole(x).text"><Icon name="rotate" /><span class="ellip">{{ rowRole(x).text }}</span></div>
              <div class="small mwhen" v-if="memberWhenText(x.m, x.conv)" :title="memberWhenText(x.m, x.conv)"><Icon name="flag" />{{ memberWhenText(x.m, x.conv) }}</div>
              <div class="small mnever" v-for="w in rowNever(x).slice(0, 3)" :key="'n' + w.id" :title="neverText(w)"><Icon name="alert" /><span>{{ x.kind === 'pack' ? '‘' + w.name + '’ in it: ' : '' }}{{ neverText(w) }} <a href="#" v-if="!ro" @click.prevent="openNever(x, w)">{{ neverInDialogue(w) ? 'Open the dialogue' : 'Its conditions' }}</a></span></div>
              <div class="small mnever" v-if="rowNever(x).length > 3"><Icon name="alert" /><span>and {{ rowNever(x).length - 3 }} more in this pack can never play here</span></div>
              <div class="small mquiet" v-for="w in rowQuiet(x)" :key="'q' + w.id" :class="{ mnever: w.always && w.others.length }" :title="w.others.join(' · ')"><Icon :name="w.always && w.others.length ? 'alert' : 'info'" /><span>{{ quietText(x, w) }}.{{ w.tooDeep.length ? ' These go on as before, because their branches are too deep: ' + w.tooDeep.join(', ') + '.' : '' }}</span></div>
              <div class="small mfirst" v-for="w in rowPrioFirst(x).slice(0, 3)" :key="w.id"><Icon name="info" /><span class="ellip" :title="w.note">{{ rowPrioFirstText(x, w) }}</span><a href="#" v-if="!ro" @click.prevent="openPriority(w)">its priority</a></div>
              <div class="small mfirst" v-if="rowPrioFirst(x).length > 3"><Icon name="info" /><span class="ellip">and {{ rowPrioFirst(x).length - 3 }} more in this pack</span></div>
            </div>
            <div class="tools" v-if="!ro">
              <button class="btn ghost sm" :class="{on: me.key === memberKey(x.m)}" @click="openWhen(x)" :aria-expanded="me.key === memberKey(x.m)" :title="x.kind === 'conversation' ? 'Conditions of its own in this rotation, checked on top of the rotation’s' : 'Conditions of its own in this rotation, checked on top of the rotation’s, and its priority'">Only when…</button>
              <button class="btn ghost sm" v-if="x.kind === 'line' && !x.missing" @click="makeDialogue(x)" title="Turn this line into a dialogue you can add more lines to. It keeps its place, conditions and priority in this rotation.">Make it a dialogue</button>
              <button class="btn ghost icon sm" @click="moveMember(i,-1)" :disabled="i===0" title="Move up" aria-label="Move up"><Icon name="arrow-up" /></button>
              <button class="btn ghost icon sm" @click="moveMember(i,1)" :disabled="i===members.length-1" title="Move down" aria-label="Move down"><Icon name="arrow-down" /></button>
              <button class="btn ghost sm" @click="takeOut(x)" title="Take it out of the rotation">Take out</button>
            </div>
            <div v-else></div>
          </div>
          <div class="member-when" v-if="me.key === memberKey(x.m) && me.when">
            <div class="small muted">Its own conditions in this rotation. When the rotation's moment comes, its own “Only if…” below is checked first; then this one may only play if these hold too. {{ draft.ifPickCannotPlay === 'wait' ? 'If they don’t when the rotation lands on it, nothing plays that time.' : 'If they don’t, the next one takes the turn.' }}</div>
            <label class="check" v-if="x.kind !== 'line'"><input type="checkbox" class="switch" v-model="me.ownWhen">
              <span>{{ x.kind === 'pack' ? 'Each dialogue in this pack also keeps its own conditions' : 'Its own conditions count too' }} <span class="small muted">(the ones set in the dialogue{{ x.kind === 'pack' ? 's' : '' }}: story, who is there, place, weather…; its own start, chance and “how often” always count)</span></span></label>
            <label class="check quietothers" v-if="x.kind !== 'pack'"><input type="checkbox" class="switch" v-model="me.quietOthers">
              <span>{{ quietSwitchText(x) }} <span class="small muted">(as long as its conditions hold; everyone else keeps their turns, and what the game itself makes them say still plays)</span></span></label>
            <div class="note" v-if="memberClash(x)">{{ memberClash(x) }}</div>
            <div class="mprio" v-if="x.kind !== 'conversation'">
              <label class="field"><span>{{ x.kind === 'pack' ? 'Priority of everything it brings in (higher goes first)' : 'Priority (higher goes first)' }}</span><input type="number" min="-1000" max="1000" step="1" v-model.number="me.priority" :aria-label="'Priority of ' + x.name + ' in this rotation'"></label>
              <span class="small faint"><template v-if="x.kind === 'pack'">Applies to every line and dialogue this pack brings in; a dialogue with a higher priority of its own keeps it. </template>In a rotation, the highest-priority one that can play goes first in each round; once it has had its turn, the others take theirs before it comes again.</span>
            </div>
            <div class="small muted mprio" v-else-if="x.conv">Priority in this rotation: {{ x.conv.priority || 0 }}, from the dialogue’s own Priority box (<a href="#" @click.prevent="openConv(x.conv)">open the dialogue</a> to change it). The highest-priority one that can play goes first in each round; once it has had its turn, the others take theirs before it comes again.</div>
            <div v-for="c in meRows" :key="c.name" class="extra">
              <SpecField :def="c" v-model="me.when[c.name]" :field="'when.' + c.name" :owner="memberOwner(x)" :bag="me.when">
                <template v-for="pd in condParts(c)" :key="pd.name"><SpecField v-if="pd.name !== c.parts && (condOffered(pd) || condUsed({ when: me.when }, pd))" class="part" :def="pd" v-model="me.when[pd.name]" :field="'when.' + pd.name" compact /></template>
              </SpecField>
              <div class="note" v-if="condNotListed(c)">{{ condNotListed(c) }}</div>
              <button class="btn ghost sm" @click="meRemove(c)"><Icon name="x" />Remove this condition</button>
            </div>
            <WhenVarPlayed :ref="(el) => setMeWhenExtra(memberKey(x.m), el)" :when="me.when" :owner-id="x.kind === 'conversation' ? x.m.id : ''" :allow-this="x.kind === 'conversation'" :ro="ro" />
            <div class="row-actions">
              <select @change="addMeCond($event.target.value); $event.target.value=''" aria-label="Add a condition of its own">
                <option value="">+ Add a condition…</option>
                <optgroup v-for="g in meAddable" :key="g.name" :label="g.label"><option v-for="c in g.items" :key="c.name" :value="c.name">{{ c.label }}</option></optgroup>
                <optgroup label="Variables and how often it played">
                  <option value="var">A variable…</option>
                  <option value="played:this" v-if="x.kind === 'conversation'">This dialogue has played … times before</option>
                  <option value="played:other" v-if="x.kind === 'conversation' ? S.convs.some(c => c.id !== x.m.id) : S.convs.length">{{ x.kind === 'conversation' ? 'Another dialogue has played … times' : 'A dialogue has played … times' }}</option>
                </optgroup>
              </select>
              <span class="small faint">for example only at night, only in rain, only when freezing, only in Hernand, a variable or whether a dialogue has played</span>
              <span class="spacer"></span>
              <span class="saved" :class="{bad: !!me.err, pending: me.saving}" role="status">{{ me.saving ? 'Saving…' : '' }}</span>
              <button class="btn ghost sm" @click="openWhen(x)">Done</button>
            </div>
            <div class="err" v-if="me.err">{{ me.err }}</div>
          </div>
          </template>
        </div>
        <div class="note" v-for="n in publishNotes" :key="n.id + n.note">“{{ n.name }}”: {{ n.note }}.</div>
        <div class="small faint" v-if="members.length > 1">{{ draft.order === 'in_order' ? 'They play in this order (a pack in the order of its contents). Drag the numbers to change it.' : 'The order only matters for “In the order listed below”.' }}</div>
      </div>

      <fieldset class="ro-set" :disabled="ro">
      <div class="card" data-tour="rule">
        <h3>When does its moment come</h3>
        <label class="field"><span>What starts it</span>
          <select :value="draft.trigger.kind" @change="setTrigger($event.target.value)" style="max-width:440px">
            <optgroup v-for="x in trigGroups" :key="x.g.name" :label="x.g.label">
              <option v-for="t in x.items" :key="t.kind" :value="t.kind">{{ t.label }}{{ notInGame(t.needs.replace('{interaction}', 'pet')) ? ' (support unconfirmed)' : '' }}</option>
            </optgroup>
          </select>
          <span class="err" v-if="err('trigger.kind')">{{ err('trigger.kind') }}</span>
        </label>
        <div class="small muted" v-if="trigDef">{{ trigDef.help.replace('Several of these? Put them in a rotation so they take turns instead of piling up.', '') }}</div>
        <div class="fields" v-if="trigDef && trigDef.fields.length">
          <SpecField v-for="fd in trigDef.fields.filter(f => !f.partOf)" :key="fd.name" :def="fd" v-model="draft.trigger[fd.name]" :error="err('trigger.'+fd.name)" compact :field="'trigger.' + fd.name" :owner="owner" :bag="draft.trigger" :parts-error="fd.parts ? err('trigger.' + fd.parts) : ''" />
        </div>
        <JustHeard v-if="draft.trigger.kind === 'line_heard'" :t="draft.trigger" :off="ro" />
        <div v-if="draft.trigger.kind==='near_point'">
          <button type="button" class="btn sm" :disabled="!Array.isArray(S.game.now?.position)" @click="useMyPosition()">Use where I stand in the game now</button>
          <SpotPicker :trigger="draft.trigger" :disabled="ro" />
        </div>
      </div>

      <div class="card">
        <h3>Only if… <span class="small muted">checked once each time its moment comes; it decides for everything in the rotation (each member can add its own with “Only when…”)</span></h3>
        <div v-for="c in condRows" :key="c.name" class="extra">
          <SpecField :def="c" v-model="draft.when[c.name]" :error="err('when.'+c.name)" :field="'when.' + c.name" :owner="owner" :bag="draft.when" :parts-error="c.parts ? err('when.' + c.parts) : ''">
            <template v-for="pd in condParts(c)" :key="pd.name"><SpecField v-if="pd.name !== c.parts && (condOffered(pd) || condUsed(draft, pd))" class="part" :def="pd" v-model="draft.when[pd.name]" :error="err('when.'+pd.name)" :field="'when.' + pd.name" compact /></template>
          </SpecField>
          <div class="note" v-if="condNotListed(c)">{{ condNotListed(c) }}</div>
          <button class="btn ghost sm" @click="removeCond(c)"><Icon name="x" />Remove this condition</button>
        </div>
        <WhenVarPlayed ref="rotWhenExtra" :when="draft.when" :owner-id="''" :allow-this="false" :errors="status.errors" :ro="ro" />
        <div class="row-actions">
          <select @change="addRotCond($event.target.value); $event.target.value=''" aria-label="Add a condition">
            <option value="">+ Add a condition…</option>
            <optgroup v-for="g in addableGroups" :key="g.name" :label="g.label"><option v-for="c in g.items" :key="c.name" :value="c.name">{{ c.label }}</option></optgroup>
            <optgroup label="Variables and how often it played">
              <option value="var">A variable…</option>
              <option value="played:other" v-if="S.convs.length">A dialogue has played … times</option>
            </optgroup>
          </select>
          <span class="small faint">for example the time of day, the weather, the body temperature, a place or a fight, a variable, or whether a dialogue has played</span>
        </div>
      </div>

      <PlayWhere kind="rotation" :item="draft" />

      <div class="card">
        <h3>How likely, how often, in which order</h3>
        <div class="fields">
          <label class="field"><span>Chance that one plays when the moment comes (%)</span>
            <span class="row-actions"><input type="range" min="0" max="100" step="5" v-model.number="draft.chancePercent" style="width:160px"><input type="number" min="0" max="100" v-model.number="draft.chancePercent"></span>
            <span class="err" v-if="err('chancePercent')">{{ err('chancePercent') }}</span></label>
          <label class="field"><span>At least this many minutes between two plays from this rotation</span><input type="number" min="0" v-model.number="draft.cooldownMinutes">
            <span class="small faint">0 = no extra wait.</span><span class="err" v-if="err('cooldownMinutes')">{{ err('cooldownMinutes') }}</span></label>
        </div>
        <div class="orders">
          <label v-for="o in ORDER_CHOICES" :key="o.v" class="check order"><input type="radio" :value="o.v" v-model="draft.order"><span><b>{{ o.label }}</b><br><span class="small muted">{{ o.help }}</span></span></label>
        </div>
        <div class="ifpick" role="radiogroup" aria-labelledby="cdb-ifpick">
          <span class="lbl" id="cdb-ifpick">If the one it lands on can’t play <span class="small muted">(its conditions, its chance, someone missing…)</span></span>
          <div class="orders">
            <label v-for="o in IF_PICK_CHOICES" :key="o.v" class="check order"><input type="radio" name="cdb-ifpick" :value="o.v" v-model="draft.ifPickCannotPlay"><span><b>{{ o.label }}</b><br><span class="small muted">{{ o.help }}</span></span></label>
          </div>
          <div class="hint ifpick-prio" v-if="draft.ifPickCannotPlay === 'wait'">A dialogue with a higher priority goes first in each round, so if its conditions rarely hold, this rotation stays quiet once per round.</div>
          <div class="hint ifpick-old" v-if="draft.ifPickCannotPlay === 'wait' && ifPickMissing()">The plugin last seen in your game still picks another one right away, until the Crimson Dialogue plugin is updated.</div>
          <span class="err" v-if="err('ifPickCannotPlay')">{{ err('ifPickCannotPlay') }}</span>
        </div>
        <div class="small faint"><template v-if="draft.ifPickCannotPlay === 'wait'">Something switched off, or with its “once” or “up to N times” used up, is left out. If the one it lands on cannot play at that moment (someone who speaks in it is not there, its own “Only when…” in this rotation doesn't hold, its own chance misses), nothing plays this time.</template><template v-else>Something that cannot play at that moment (switched off, someone who speaks in it is not there, or its own “Only when…” in this rotation doesn't hold) is passed over, and the next one takes the turn.</template> It goes by rounds: each one that can play gets a turn before any gets a second. Priority comes first in each round: the highest-priority one that can play goes first (a dialogue's own Priority box; a line's in its “Only when…”; a whole pack's, in its “Only when…”, for everything it brings in, unless a dialogue in it has a higher one of its own), then the others take their turns in this order. That is for the backups: a dialogue made for a particular moment of this rotation’s start plays first at that moment, and one with another kind of start plays at its own moment (each row says which). A dialogue’s own chance and “how often” count too; conditions add up.</div>
      </div>
      <div class="card">
        <h3>Notes</h3>
        <textarea v-model="draft.notes" placeholder="Anything you want to remember about this rotation"></textarea>
      </div>
      </fieldset>
      <div class="row-actions doc-actions">
        <button class="btn" :disabled="!supports('test_trigger') || !supports('rotations')" @click="testMoment" :title="supports('rotations') ? 'The game acts as if the rotation\\'s moment had come: its conditions, chance and the quiet rule still apply' : 'Start the game with Crimson Dialogue to use this'">Act as if its moment came</button>
        <span class="spacer"></span>
        <span class="id">{{ draft.id }}</span>
        <button class="btn ghost" v-if="ro" @click="makeCopy"><Icon name="copy" /><span class="hide-sm">Make my own copy</span></button>
        <button class="btn ghost danger" v-else @click="del" title="Delete"><Icon name="trash" /><span class="hide-sm">Delete</span></button>
      </div>
    </section>
    <section class="editor" v-else><div class="empty rot">Pick a rotation on the left, or make a new one.</div></section>
  </div>`,
};
