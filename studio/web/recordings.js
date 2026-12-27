/* CDBanter Studio: the Packs page. A pack is where custom lines, conversations, rotations and drawn areas are saved;
   it is switched on or off as a whole and shared as one file. On the left the packs (the ones that come with
   CDBanter, then yours) and the two parts that cover every pack (installing the custom lines into the game, the
   translation service). On the right everything in the picked pack, part by part with its count, a "new / add" action
   that makes the thing inside this pack, and a link to where each thing is edited. Each custom line says where it is
   used, or that it is not used yet (a line plays only inside a conversation or a rotation), with the three ways to make
   it play. A short "How it fits together" panel explains lines, conversations, rotations and packs.
   Loaded after app.js (it uses its shared state S and helpers). Sentences the script builds go through T() so a test
   can check the wording (no jargon); the template's own text is checked the same way. */
'use strict';

const T = (s) => s;
const VOICE_NAMES = {
  'english(us)': 'English', 'korean': 'Korean', 'chinese(prc)': 'Chinese', 'french': 'French',
  'german': 'German', 'japanese': 'Japanese', 'portuguese(br)': 'Portuguese (Brazil)', 'spanish(es)': 'Spanish (Spain)',
};
// "How it fits together": the four things, smallest first, and the three ways a line comes to play.
const FIT = [
  { icon: 'lines', name: 'Line', text: 'One sentence one character says: a game line, or a custom line you upload into a pack. A line never plays on its own.' },
  { icon: 'chat', name: 'Dialogue', text: 'One or more lines in order, plus when it plays: its start, conditions, chance and how often. A single line that should play by itself (say only at night) is a dialogue with one line.' },
  { icon: 'rotate', name: 'Rotation', text: 'One shared rule under which dialogues, single lines or whole packs take turns, so they do not pile up.' },
  { icon: 'layers', name: 'Pack', text: 'Where custom lines, dialogues, rotations and drawn areas are saved. Switched on or off as a whole; shared as one file. Game lines are not saved in packs: they are already in the game.' },
];
const MANY = 8;   // a part of a pack shows this many, then "Show all"

const PacksPage = {
  components: { PlayButton },
  setup() {
    const P = reactive({
      info: null, packs: null, error: '', sel: lsGet('cdb.pack', lsGet('cdb.custom', '')), open: {}, busy: {}, uploads: [],
      plan: null, installMsg: '', installBad: false, planBusy: false, flash: '',
      pick: { speaker: 'Kliff', lang: 'eng' }, dlg: null, folder: '', more: {},
      vtab: '', write: '', writing: false,      // the Voices part's section asked for; a line being written
    });
    const fileEl = ref(null), zipEl = ref(null), soundEl = ref(null);
    // ---------------------------------------------------------------- loading
    // only the newest answer counts (web tool 0.7.5): the first load, still on its way when "New pack" was pressed right
    // after opening the tab, came back without the new pack and put the page back on "My lines"
    let loadNo = 0;
    async function load() {
      const my = ++loadNo;
      try {
        const [info, packs, st] = await Promise.all([get('/api/recordings'), get('/api/packs'), get('/api/recordings/install-status')]);
        if (my !== loadNo) return;
        P.info = info; P.packs = packs; P.error = '';
        if (!V.st) vStatus();
        S.recordings = info.items; S.recInstall = st.items || {}; S.recReady = true; S.packs = packs.packs;
        if (!P.sel || (!P.sel.startsWith('#') && !packs.packs.some(p => p.id === P.sel))) P.sel = packs.defaultPack;
      } catch (e) { P.error = e.message; }
    }
    // a change here can change conversations and rotations too (a pack switched off, a line deleted): load them again
    async function reloadAll() { await Promise.all([load(), loadConvs().catch(() => {})]); }
    // another part of the page (or the tour) asks for a pack, a line or the install part
    function applyFocus() {
      const f = S.packFocus; if (!f) return;
      S.packFocus = null;
      if (f.install) P.sel = '#install';
      else if (f.pack && (!f.keep || P.sel.startsWith('#'))) P.sel = f.pack;
      if (f.line) P.flash = f.line;
      if (f.vtab) { P.vtab = ''; nextTick(() => { P.vtab = f.vtab; }); }
    }
    onMounted(async () => { applyFocus(); await load(); });
    watch(() => S.packFocus, applyFocus);
    watch(() => S.recVersion, () => load());         // a voice was made or a line written elsewhere (voices.js)
    watch(() => P.sel, (v) => { lsSet('cdb.pack', v); P.plan = null; P.installMsg = ''; P.more = {}; });
    // the line another part of the page pointed at: shown, and marked for a moment
    watch(() => [P.flash, !!P.info], () => {
      const id = P.flash; if (!id || !P.info) return;
      nextTick(() => document.getElementById('line-' + id)?.scrollIntoView({ block: 'center' }));
      setTimeout(() => { if (P.flash === id) P.flash = ''; }, 2400);
    });
    const packs = computed(() => P.packs?.packs || []);
    const modPacks = computed(() => packs.value.filter(p => p.tier === 'cdbanter'));
    const yourPacks = computed(() => packs.value.filter(p => p.tier === 'yours'));
    const pack = computed(() => packs.value.find(p => p.id === P.sel) || null);
    const ro = computed(() => !!pack.value?.readOnly);
    const lines = computed(() => (P.info?.items || []).filter(r => r.pack === P.sel).slice().reverse());
    const allLines = computed(() => P.info?.items || []);
    const moveTargets = computed(() => packs.value.filter(p => !p.readOnly && p.id !== P.sel));
    const langName = (c) => (P.info && P.info.languages[c]) || c;
    const inPack = computed(() => ({
      conversations: S.convs.filter(c => c.pack === P.sel),
      rotations: S.rotations.filter(r => r.pack === P.sel),
      areas: S.areas.filter(a => a.pack === P.sel),
      // the rotations the whole pack is in (they may be in other packs)
      wholeIn: (S.usage.packIn?.[P.sel] || []).map(rotationById).filter(Boolean),
    }));
    const n = (k, one, many) => k + ' ' + (k === 1 ? one : many);
    const count = (k, word) => n(k, word, word + 's');
    function packSub(p) {
      const c = p.counts, bits = [];
      if (c.conversations) bits.push(n(c.conversations, T('dialogue'), T('dialogues')));
      if (c.rotations) bits.push(n(c.rotations, T('rotation'), T('rotations')));
      if (c.lines) bits.push(n(c.lines, T('custom line'), T('custom lines')));
      if (c.areas) bits.push(n(c.areas, T('drawn area'), T('drawn areas')));
      return (bits.join(' · ') || T('empty')) + (p.on ? '' : ' · ' + T('off'));
    }
    const packSentence = computed(() => {
      const p = pack.value; if (!p) return '';
      const c = p.counts, parts = [];
      if (c.conversations) parts.push(n(c.conversations, T('dialogue'), T('dialogues')));
      if (c.rotations) parts.push(n(c.rotations, T('rotation'), T('rotations')));
      if (c.lines) parts.push(n(c.lines, T('custom line'), T('custom lines')));
      if (c.areas) parts.push(n(c.areas, T('drawn area'), T('drawn areas')));
      let s = parts.length ? andList(parts) + '. ' : T('Nothing in it yet. ');
      s += p.on ? T('Switched on: all of it goes to the game.') : T('Switched off: nothing of it goes to the game.');
      if (inPack.value.wholeIn.length) s += ' ' + T('The whole pack is in ') + andList(inPack.value.wholeIn.map(r => '“' + r.name + '”')) + '.';
      return s;
    });
    function toggleFit() { S.packFit = !S.packFit; lsSet('cdb.fit', S.packFit); }
    // lines only in the expansion "Charting the Unknown" (CONTRACT.md 6p): how many places of the packs you may change
    // still play one, how many were swapped for new voice lines, and per pack how often it plays one
    const exp = computed(() => P.packs?.expansion || { count: 0, swaps: 0 });
    const expNotice = computed(() => exp.value.count > 0 || exp.value.swaps > 0);
    const expSub = computed(() => (exp.value.count ? n(exp.value.count, T('place still uses them'), T('places still use them')) : T('none used'))
      + (exp.value.swaps ? ' · ' + exp.value.swaps + ' ' + T('swapped') : ''));
    const expPackText = (p) => n(p.expansionUses, T('use of expansion lines'), T('uses of expansion lines'));
    const EXP_PACK_TIP = T("Players who don't own the Charting the Unknown expansion won't hear those lines.");
    function reviewExpansion(p) { S.expFocus = p ? { kind: 'pack', id: p.id, name: p.name } : null; P.sel = '#expansion'; }
    // sharing a pack that plays expansion lines: said when the .zip is made (the download goes on)
    function exportNote(p) {
      if (p.expansionUses) toast(T('“') + p.name + T('” has ') + expPackText(p) + '. ' + EXP_PACK_TIP, 'warn', 9000);
    }
    const shown = (k, list) => (P.more[k] ? list : list.slice(0, MANY));
    // ---------------------------------------------------------------- packs
    async function setOn(p, on) {
      try {
        await api('PUT', `/api/packs/${p.id}`, { on });
        toast(on ? T('“') + p.name + T('” is switched on: it goes to the game.') : T('“') + p.name + T('” is switched off: nothing of it goes to the game.'));
        await reloadAll();
      } catch (e) { toast(e.message, true); await load(); }
    }
    async function savePack(changes) {
      try { await api('PUT', `/api/packs/${P.sel}`, changes); await reloadAll(); toast(T('Saved.')); }
      catch (e) { toast(e.message, true); }
    }
    async function newPack() {
      const name = prompt(T('Name of the new pack (for example “Road chatter” or “Kliff’s thoughts”):'), '');
      if (!name || !name.trim()) return;
      try {
        const d = await api('POST', '/api/packs', { name: name.trim() });
        P.sel = d.item.id; await reloadAll();
        toast(T('Made the pack “') + d.item.name + T('”. Add dialogues, rotations and custom lines to it below.'));
      } catch (e) { toast(e.message, true); }
    }
    async function delPack() {
      const p = pack.value; if (!p) return;
      try {
        if (!confirm(T('Delete the pack “') + p.name + T('”?'))) return;
        await api('DELETE', `/api/packs/${p.id}`);
      } catch (e) {
        if (e.status !== 409) { toast(e.message, true); return; }
        const rots = (e.data?.errors?.inRotations || []).map(id => '“' + (rotationById(id)?.name || id) + '”');
        const what = [];
        for (const c of S.convs.filter(c => c.pack === p.id).slice(0, 8)) what.push('“' + c.name + '”');
        if (!confirm(e.message + (what.length ? '\n\n' + T('Dialogues in it: ') + what.join(', ') + (p.counts.conversations > 8 ? ' …' : '') : '')
          + (rots.length ? '\n\n' + T('It is in the rotations ') + rots.join(', ') + T('; it is taken out of them.') : '')
          + '\n\n' + T('Its custom lines, dialogues, rotations and drawn areas are deleted with it. This cannot be undone.'))) return;
        try { await api('DELETE', `/api/packs/${p.id}?force=1`); } catch (e2) { toast(e2.message, true); return; }
      }
      P.sel = P.packs.defaultPack; await reloadAll();
      toast(T('Deleted the pack “') + p.name + T('”. Install into the game again to take its custom lines out there too.'));
    }
    // ---------------------------------------------------------------- what is in the pack: new ones are made in it
    async function newConversation() {
      try {
        const d = await api('POST', '/api/conversations', { name: 'New dialogue', steps: [], pack: P.sel });
        S.convs.push(fillConv(d.item)); S.lastPublish = d.publish;
        openConversation(d.item.id);
        toast(T('Made a new dialogue in “') + packName(d.item.pack) + T('”. Add its lines, then pick when it plays.'));
      } catch (e) { toast(e.message, true); }
    }
    async function newRotation() {
      try {
        const d = await api('POST', '/api/rotations', { name: 'New rotation', pack: P.sel });
        applyAll(d); openRotationTab(d.item.id);
        toast(T('Made a new rotation in “') + packName(d.item.pack) + T('”. Put in what takes turns, then pick when its moment comes.'));
      } catch (e) { toast(e.message, true); }
    }
    function drawArea() {
      S.mapPack = P.sel; S.mapReturn = null; S.mapFocus = null; S.tab = 'map';
      toast(T('Pick a drawing tool above the map and draw the area. It goes into “') + packName(P.sel) + '”.');
    }
    const packToRotation = () => chooseRotationForPack(pack.value);
    function convSub(c) {
      const rs = rotationsOf(c);
      return (rs.length ? T('in rotation ') + rs.map(r => '“' + r.name + '”').join(', ') : trigLabel(c)) + ' · '
        + n(c.steps.length, T('line'), T('lines')) + (c.enabled ? '' : ' · ' + T('switched off'));
    }
    const rotSub = (r) => n(rotationPlays(r).length, T('thing'), T('things')) + T(' to pick from') + (r.enabled ? '' : ' · ' + T('switched off'));
    function areaSub(a) {
      const k = (S.usage.areas?.[a.id] || []).length;
      return k ? T('used in ') + n(k, T('place'), T('places')) : T('not used yet');
    }
    const openArea = (a) => { S.mapFocus = { area: a.id }; S.tab = 'map'; };
    // ---------------------------------------------------------------- adding packs (a .zip, or a pack's folder)
    function importStart() { P.dlg = { kind: 'start' }; P.folder = ''; }
    function pickZip() { zipEl.value?.click(); }
    async function sendPack(mode) {
      const d = P.dlg;
      const q = mode ? '?mode=' + mode : '';
      try {
        let rep;
        if (d.file) {
          const res = await fetch('/api/packs/import' + q, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: d.file });
          rep = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(rep.error || T('The pack could not be added.'));
          seenVersion(rep);
        } else {
          rep = await api('POST', '/api/packs/import-folder', { folder: d.folder, mode: mode || '' });
        }
        if (rep.needsChoice) { P.dlg = Object.assign({}, d, { kind: 'choice', rep }); return; }
        P.sel = rep.pack.id; await reloadAll();
        const c = rep.pack.counts;
        const what = T('Added the pack “') + rep.pack.name + '”: ' + n(c.conversations, T('dialogue'), T('dialogues')) + ', ' + n(c.lines, T('custom line'), T('custom lines')) + '.';
        if (rep.warnings.length || Object.keys(rep.renamed || {}).length) P.dlg = { kind: 'done', rep, text: what };
        else { P.dlg = null; toast(what); }
      } catch (e) { P.dlg = { kind: 'problems', text: e.message }; }
    }
    async function zipPicked() {
      const f = zipEl.value?.files?.[0]; if (!f) return;
      zipEl.value.value = '';
      P.dlg = { kind: 'busy', file: await f.arrayBuffer(), name: f.name };
      await sendPack('');
    }
    async function folderPicked() {
      const folder = P.folder.trim(); if (!folder) return;
      P.dlg = { kind: 'busy', folder, name: folder };
      await sendPack('');
    }
    const problemList = (text) => (text || '').split('\n').map(x => x.replace(/^- /, '')).filter(Boolean);
    const renamedText = (ren) => Object.entries(ren || {}).map(([k, v]) => Object.keys(v).length + ' ' + ({ conversations: T('dialogues'), areas: T('drawn areas'), rotations: T('rotations'), lines: T('custom lines'), lineKeys: T('line names') })[k]).join(', ');
    // ---------------------------------------------------------------- custom lines
    function replaceItem(rec) {
      const i = P.info.items.findIndex(r => r.id === rec.id);
      if (i >= 0) P.info.items[i] = rec; else P.info.items.push(rec);
      S.recordings = P.info.items;
    }
    async function uploadFiles(files) {
      for (const f of files) {
        const row = reactive({ name: f.name, msg: T('Converting…'), bad: false, done: false });
        P.uploads.unshift(row);
        try {
          const q = new URLSearchParams({ name: f.name, speaker: P.pick.speaker, lang: P.pick.lang, pack: P.sel });
          const res = await fetch('/api/recordings/upload?' + q, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f });
          const rec = await res.json().catch(() => ({}));
          if (rec.need === 'soundTool') openSoundGuide();
          if (!res.ok) throw new Error(rec.error || T('Something went wrong.'));
          seenVersion(rec);
          replaceItem(rec);
          row.msg = T("Your file was converted so the game can play it. Made as loud as the game's own voices.") + ' ' + T('Now write its caption below, then make it play: add it to a dialogue, make it a dialogue of its own, or add it to a rotation.');
          row.done = true;
        } catch (e) { row.msg = e.message; row.bad = true; }
      }
      P.uploads.splice(8); P.plan = null;
      reloadAll();
    }
    function onDrop(e) { e.currentTarget.classList.remove('over'); uploadFiles([...e.dataTransfer.files]); }
    function filesPicked() { const fs = [...(fileEl.value?.files || [])]; fileEl.value.value = ''; uploadFiles(fs); }
    async function saveLine(r, changes, quiet) {
      try {
        const d = await api('PUT', `/api/recordings/${r.id}`, changes);
        replaceItem(d);
        if (!quiet) toast(T('Saved.'));
        if ('speaker' in changes) reloadAll();
        return d;
      } catch (e) { toast(e.message, true); return null; }
    }
    async function translateOne(r) {
      P.busy[r.id] = true;
      try {
        replaceItem(await api('POST', `/api/recordings/${r.id}/translate`, {}));
        P.open[r.id] = true;
        toast(T('Captions translated. Check them, and correct any you like.'));
      } catch (e) { toast(e.message, true); }
      P.busy[r.id] = false;
    }
    async function moveLine(r, e) {
      const to = e.target.value; e.target.value = '';
      if (!to) return;
      try {
        await api('POST', `/api/recordings/${r.id}/move`, { pack: to });
        toast(T('Moved “') + r.name + T('” to “') + packName(to) + T('”. Dialogues and rotations that use it keep it.'));
        await reloadAll();
      } catch (err) { toast(err.message, true); }
    }
    async function removeLine(r) {
      if (!confirm(T('Delete the custom line “') + r.name + T('”? Its sound file and captions are removed.'))) return;
      try { await api('DELETE', `/api/recordings/${r.id}`); }
      catch (e) {
        if (e.status !== 409) { toast(e.message, true); return; }
        const names = (e.data?.errors?.usedBy || []).map(u => '“' + (u.name || u.id) + '”').join(', ');
        if (!confirm(T('“') + r.name + T('” is used in ') + names + T('. Delete it anyway? It is taken out of them.'))) return;
        try { await api('DELETE', `/api/recordings/${r.id}?force=1`); } catch (e2) { toast(e2.message, true); return; }
      }
      P.info.items = P.info.items.filter(x => x.id !== r.id); S.recordings = P.info.items;
      await reloadAll();
      toast(T('Custom line deleted. Install into the game again to take it out there too.'));
    }
    const others = (r) => Object.keys(P.info.languages).filter(c => c !== r.captionLanguage);
    const filled = (r) => others(r).filter(c => r.captions[c]).length;
    const installState = (r) => ({ installed: T('in the game'), missing: T('needs installing'), changed: T('changed since the last install'), off: T('pack switched off') })[S.recInstall[r.lineKey]] || '';
    const installCls = (r) => ({ installed: 'ok-text', missing: 'warn-text', changed: 'warn-text' })[S.recInstall[r.lineKey]] || 'faint';
    const asItem = (r) => ({ custom: true, id: r.id, noSound: r.noSound });
    // ---------------------------------------------------------------- voices (voices.js): a line written now gets its voice later
    const nSilent = computed(() => lines.value.filter(r => r.noSound).length);
    const voiceSub = computed(() => (!V.st ? '' : V.st.connected ? T('Connected') + (V.account?.plan ? ' · ' + planName(V.account.plan) : '') : T('Not connected')));
    const openVoice = (r) => { S.voiceLine = { rec: r, conversation: '' }; };
    async function writeLine(thenVoice) {
      const caption = P.write.trim(); if (!caption) return;
      P.writing = true;
      try {
        const rec = await api('POST', '/api/recordings/write', { speaker: P.pick.speaker, caption, lang: P.pick.lang, pack: P.sel });
        P.write = ''; replaceItem(rec); reloadAll();
        if (rec.voiceText) vTags();          // its audio tags are offered from now on
        if (thenVoice) openVoice(rec);
        else toast(T('Wrote the custom line. Make its voice, or give it a sound file; until then nothing that uses it goes to the game.'));
      } catch (e) { toast(e.message, true); }
      P.writing = false;
    }
    let soundFor = null;
    function pickSound(r) { soundFor = r; soundEl.value?.click(); }
    async function soundPicked() {
      const f = soundEl.value?.files?.[0], r = soundFor;
      soundEl.value.value = '';
      if (!f || !r) return;
      P.busy[r.id] = true;
      try {
        const res = await fetch(`/api/recordings/${r.id}/sound?name=` + encodeURIComponent(f.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f });
        const d = await res.json().catch(() => ({}));
        if (d.need === 'soundTool') openSoundGuide();
        if (!res.ok) throw new Error(d.error || T('Something went wrong.'));
        seenVersion(d);
        replaceItem(d); reloadAll();
        toast(T("Your file is now this line's sound, made as loud as the game's own voices. Install into the game to hear it there."));
      } catch (e) { toast(e.message, true); }
      P.busy[r.id] = false;
    }
    // the three ways to make a line play
    const toConversation = (r) => chooseConversationFor(lineRefOfRec(r));
    const asRemark = (r) => remarkOf(lineRefOfRec(r));
    const toRotation = (r) => chooseRotationFor(lineRefOfRec(r));
    const nUnused = computed(() => lines.value.filter(r => !lineUse(lineRefOfRec(r)).used).length);
    // ---------------------------------------------------------------- translation service
    async function setOptions(ch) {
      try {
        const d = await api('PUT', '/api/recordings/options', ch);
        P.info.key = d.key; delete d.key; P.info.options = d;
      } catch (e) { toast(e.message, true); }
    }
    const keyIn = ref(''), urlIn = ref(''), modelIn = ref('');
    watch(() => P.info?.options, (o) => { if (o) { urlIn.value = o.openaiUrl || ''; modelIn.value = o.openaiModel || ''; } }, { immediate: true });
    async function saveKey() {
      try { P.info.key = await api('POST', '/api/recordings/key', { service: P.info.options.service, key: keyIn.value }); keyIn.value = ''; toast(T('Key saved.')); }
      catch (e) { toast(e.message, true); }
    }
    async function removeKey() {
      if (!confirm(T('Remove the saved key for this service?'))) return;
      try { P.info.key = await api('DELETE', '/api/recordings/key?service=' + encodeURIComponent(P.info.options.service)); toast(T('Key removed.')); }
      catch (e) { toast(e.message, true); }
    }
    function toggleLang(list, c, on) { return on ? [...list, c] : list.filter(x => x !== c); }
    async function translateAll() {
      P.busy.all = true;
      try {
        const d = await api('POST', '/api/recordings/translate-all', {});
        d.items.forEach(replaceItem);
        if (d.problems.length) toast(d.problems[0].name + ': ' + d.problems[0].message, true);
        else toast(T('All captions translated. Check them, and correct any you like.'));
      } catch (e) { toast(e.message, true); }
      P.busy.all = false;
    }
    // ---------------------------------------------------------------- installing into the game
    const modsIn = ref('');
    watch(() => P.info?.options?.modsDir, (v) => { modsIn.value = v || ''; }, { immediate: true });
    async function checkPlan() {
      P.planBusy = true;
      try { P.plan = await get('/api/recordings/install-plan'); P.installMsg = ''; }
      catch (e) { P.plan = null; P.installMsg = e.message; P.installBad = true; }
      P.planBusy = false;
    }
    async function doInstall() {
      P.planBusy = true;
      try {
        const d = await api('POST', '/api/recordings/install');
        P.installMsg = d.message; P.installBad = false; P.plan = null;
        S.recInstall = (await get('/api/recordings/install-status')).items || {};
      } catch (e) { P.installMsg = e.message; P.installBad = true; }
      P.planBusy = false;
    }
    const folderLabel = (f) => f.name === 'Crimson Dialogue Lines' ? T('the custom lines of the Original Pack') : T('your own custom lines');
    const needInstall = computed(() => Object.values(S.recInstall).filter(v => v === 'missing' || v === 'changed').length);
    return { whoKey, S, P, FIT, MANY, fileEl, zipEl, packs, modPacks, yourPacks, pack, ro, lines, allLines, moveTargets, langName, inPack, packSub, packSentence,
      toggleFit, shown, setOn, savePack, newPack, delPack, newConversation, newRotation, drawArea, packToRotation, convSub, rotSub, areaSub, openArea,
      importStart, pickZip, zipPicked, folderPicked, sendPack, problemList, renamedText,
      onDrop, filesPicked, saveLine, translateOne, moveLine, removeLine, others, filled, installState, installCls, asItem,
      toConversation, asRemark, toRotation, nUnused, lineRefOfRec, openConversation, openRotationTab,
      setOptions, keyIn, urlIn, modelIn, saveKey, removeKey, toggleLang, translateAll, modsIn, checkPlan, doInstall,
      folderLabel, needInstall, secs, packName, VOICE_NAMES, count,
      soundEl, nSilent, voiceSub, openVoice, writeLine, pickSound, soundPicked, ORIGINAL_MISSING,
      exp, expNotice, expSub, expPackText, EXP_PACK_TIP, reviewExpansion, exportNote, reloadAll, convExpansionCount, rotExpansionCount, expCountText };
  },
  template: `
  <div class="convs packs-page" :class="{'exp-open': P.sel === '#expansion' || P.sel === '#outlaws'}" data-tour="packs">
    <aside class="clist">
      <div class="head">
        <div class="list-title"><h2>Packs</h2><Help k="pack" /><span class="count">{{ packs.length }}</span></div>
        <p class="pagedef">A <b>pack</b> is where things are saved: custom lines, dialogues, rotations and drawn areas. Switch a whole pack on or off; share it as one file. Game lines are not saved in packs: they are already in the game.</p>
        <div class="row-actions"><button class="btn primary sm" @click="newPack"><Icon name="plus" />New pack</button>
          <button class="btn sm" @click="importStart" title="Add a pack someone shared (.zip), or a pack folder"><Icon name="download" />Add from a file</button></div>
      </div>
      <div class="items" v-if="P.packs">
        <div class="note expnotice" v-if="expNotice && P.sel !== '#expansion'">
          <span v-if="exp.count">{{ exp.count === 1 ? 'One place uses' : exp.count + ' places use' }} expansion-only lines: players who don't own Charting the Unknown won't hear them.</span>
          <span v-else>{{ exp.swaps === 1 ? 'One expansion line was' : exp.swaps + ' expansion lines were' }} swapped for new voice lines.</span>
          <div class="row-actions"><button class="btn sm" @click="reviewExpansion(null)"><Icon name="swap" />Review</button></div></div>
        <template v-if="!modPacks.length">
          <div class="groupname eyebrow">Original Pack</div>
          <div class="note noorig-pack" v-if="!S.authorMode">{{ ORIGINAL_MISSING }} Unpack it into <span class="id">{{ S.info?.packsFolder }}</span>, then start the studio again.</div>
          <div class="small faint noorig-author" v-else>Author mode is on: this PC makes the Original Pack. A release builds it from your packs below.</div>
        </template>
        <template v-if="modPacks.length">
          <div class="groupname eyebrow">Original Pack</div>
          <div v-for="p in modPacks" :key="p.id" class="citem pk" :class="{sel: P.sel === p.id, off: !p.on}" @click="P.sel = p.id">
            <span class="citem-icon"><Icon name="layers" /></span>
            <div style="min-width:0"><div class="n" :title="p.name">{{ p.name }}</div><div class="sub"><span :title="packSub(p)">{{ packSub(p) }}</span><span class="expmark" v-if="p.expansionUses" :title="expPackText(p) + '. ' + EXP_PACK_TIP"><Icon name="alert" />{{ p.expansionUses }}</span></div></div>
            <input type="checkbox" class="switch" :checked="p.on" @click.stop @change="setOn(p, $event.target.checked)" :aria-label="'Send “' + p.name + '” to the game'" :title="p.on ? 'Switched on: goes to the game' : 'Switched off: nothing of it goes to the game'">
          </div>
        </template>
        <div class="groupname eyebrow">Yours</div>
        <div v-for="p in yourPacks" :key="p.id" class="citem pk" :class="{sel: P.sel === p.id, off: !p.on}" @click="P.sel = p.id">
          <span class="citem-icon"><Icon name="folder" /></span>
          <div style="min-width:0"><div class="n" :title="p.name">{{ p.name }}</div><div class="sub"><span :title="packSub(p)">{{ packSub(p) }}</span><span class="expmark" v-if="p.expansionUses" :title="expPackText(p) + '. ' + EXP_PACK_TIP"><Icon name="alert" />{{ p.expansionUses }}</span></div></div>
          <input type="checkbox" class="switch" :checked="p.on" @click.stop @change="setOn(p, $event.target.checked)" :aria-label="'Send “' + p.name + '” to the game'" :title="p.on ? 'Switched on: goes to the game' : 'Switched off: nothing of it goes to the game'">
        </div>
        <div class="groupname eyebrow">For every pack</div>
        <div class="citem" :class="{sel: P.sel === '#install'}" @click="P.sel = '#install'" data-tour="install">
          <span class="citem-icon"><Icon name="game" /></span>
          <div style="min-width:0"><div class="n">Install into the game</div><div class="sub"><span :class="needInstall ? 'warn-text' : ''">{{ needInstall ? needInstall + (needInstall === 1 ? ' custom line needs installing' : ' custom lines need installing') : 'Every custom line is installed' }}</span></div></div>
        </div>
        <div class="citem" :class="{sel: P.sel === '#translate'}" @click="P.sel = '#translate'" data-tour="translation">
          <span class="citem-icon"><Icon name="globe" /></span>
          <div style="min-width:0"><div class="n">Translation service</div><div class="sub"><span>{{ P.info ? P.info.services[P.info.options.service] + (P.info.key.saved ? ' · key saved' : ' · no key saved') : '' }}</span></div></div>
        </div>
        <button type="button" class="citem outlaw-link" :class="{sel: P.sel === '#outlaws'}" @click="P.sel = '#outlaws'">
          <span class="citem-icon"><Icon name="pencil" /></span>
          <span><span class="n">Outlaw scripts</span><span class="sub">Review dialogue and make takes</span></span>
        </button>
        <div class="citem" :class="{sel: P.sel === '#expansion'}" @click="reviewExpansion(null)">
          <span class="citem-icon"><Icon name="swap" /></span>
          <div style="min-width:0"><div class="n">Expansion lines</div><div class="sub"><span :class="exp.count ? 'warn-text' : ''">{{ expSub }}</span></div></div>
        </div>
        <div class="citem" :class="{sel: P.sel === '#voices'}" @click="P.sel = '#voices'" data-tour="voices">
          <span class="citem-icon"><Icon name="wave" /></span>
          <div style="min-width:0"><div class="n">Voices (ElevenLabs)</div><div class="sub"><span>{{ voiceSub }}</span></div></div>
        </div>
        <div class="note" v-for="(pr, i) in P.packs.problems" :key="i" style="margin:10px 12px">{{ pr }}</div>
      </div>
      <div v-else-if="P.error" class="note bad" style="margin:12px">{{ P.error }}</div>
    </aside>

    <!-- one pack -->
    <section class="editor" v-if="pack && P.info">
      <section class="fit" :class="{open: S.packFit}" data-tour="fit">
        <button type="button" class="fit-head" @click="toggleFit" :aria-expanded="S.packFit"><Icon name="chevron-right" /><span class="eyebrow">How it fits together</span><span class="small faint fit-closed" v-if="!S.packFit">lines, dialogues, rotations, packs</span></button>
        <template v-if="S.packFit">
          <ol class="fit-steps">
            <li v-for="(f, i) in FIT" :key="f.name"><Icon v-if="i" name="chevron-right" class="fit-arrow" /><span class="fit-name"><Icon :name="f.icon" />{{ f.name }}</span><span class="fit-text">{{ f.text }}</span></li>
          </ol>
          <div class="fit-ways">
            <span class="fit-name">A line plays in one of three ways</span>
            <ol>
              <li><b>Add it to a dialogue</b>, with other lines.</li>
              <li><b>Make it a dialogue of its own</b>: a dialogue with just that line; then pick when it plays.</li>
              <li><b>Add it to a rotation</b>, alone or with its whole pack, so it takes turns with others.</li>
            </ol>
            <span class="hint">Each custom line below has these three buttons and says where it is used.</span>
          </div>
        </template>
      </section>
      <div class="note info ro-note" v-if="ro">This pack is part of the Original Pack, so it cannot be changed here. Listen to its custom lines and use them in your own dialogues and rotations; “Make my own copy” in the dialogue and rotation editors gives you a copy to change.</div>
      <div class="title">
        <input v-keep type="text" :value="pack.name" @change="savePack({name: $event.target.value})" :readonly="ro" aria-label="Pack name" :title="ro ? pack.name : 'Rename the pack: type a new name'" maxlength="80">
        <label class="check"><input type="checkbox" class="switch" :checked="pack.on" @change="setOn(pack, $event.target.checked)"> Switched on</label>
        <span class="chip">{{ pack.tierName }}</span>
      </div>
      <p class="summary">{{ packSentence }}</p>
      <div class="note expnote" v-if="pack.expansionUses">{{ expPackText(pack) }}. {{ EXP_PACK_TIP }}
        <div class="row-actions" v-if="!ro"><button class="btn sm" @click="reviewExpansion(pack)"><Icon name="swap" />Replace with new voice lines…</button></div></div>
      <div class="fields" v-if="!ro">
        <label class="field"><span>What is in it</span><input v-keep type="text" :value="pack.description" @change="savePack({description: $event.target.value})" placeholder="A sentence for people you share it with"></label>
        <label class="field"><span>Made by</span><input v-keep type="text" :value="pack.author" @change="savePack({author: $event.target.value})" placeholder="Your name, as others should see it" maxlength="80"></label>
      </div>
      <div class="small muted" v-else-if="pack.author || pack.description">{{ pack.description }}<span v-if="pack.author"> · made by {{ pack.author }}</span></div>

      <div class="card" data-tour="pack-convs">
        <h3><Icon name="chat" />Dialogues <span class="small">{{ inPack.conversations.length }}</span><span class="sec-actions" v-if="!ro">
          <button class="btn sm" @click="newConversation"><Icon name="plus" />New dialogue</button></span></h3>
        <div v-if="!inPack.conversations.length" class="small muted">No dialogues in this pack yet.{{ ro ? '' : ' “New dialogue” makes one here and opens it, so you can add its lines and pick when it plays.' }}</div>
        <div class="plist" v-else>
          <a v-for="c in shown('c', inPack.conversations)" :key="c.id" href="#" class="prow" :class="{off: !c.enabled}" @click.prevent="openConversation(c.id)" :title="'Open “' + c.name + '” in the dialogue editor'">
            <Icon name="chat" /><span class="prow-n">{{ c.name }}</span><span class="prow-sub">{{ convSub(c) }}</span><span class="expmark" v-if="convExpansionCount(c)" :title="expCountText(convExpansionCount(c), 'in it')"><Icon name="alert" />{{ convExpansionCount(c) }}</span><Icon name="chevron-right" class="prow-go" /></a>
        </div>
        <div v-if="inPack.conversations.length > MANY"><button class="btn ghost sm" @click="P.more.c = !P.more.c">{{ P.more.c ? 'Show fewer' : 'Show all ' + inPack.conversations.length }}</button></div>
      </div>

      <div class="card" data-tour="pack-rots">
        <h3><Icon name="rotate" />Rotations <span class="small">{{ inPack.rotations.length }}</span><span class="sec-actions">
          <button class="btn sm" v-if="!ro" @click="newRotation"><Icon name="plus" />New rotation</button>
          <button class="btn sm" @click="packToRotation" title="Everything in the pack takes turns in a rotation, also what you add later"><Icon name="layers" />Put the whole pack in a rotation…</button></span></h3>
        <div v-if="!inPack.rotations.length" class="small muted">No rotations in this pack yet.{{ ro ? '' : ' A rotation lets dialogues and lines take turns under one rule, for example one of them every 8 to 15 minutes.' }}</div>
        <div class="plist" v-else>
          <a v-for="r in shown('r', inPack.rotations)" :key="r.id" href="#" class="prow" :class="{off: !r.enabled}" @click.prevent="openRotationTab(r.id)" :title="'Open “' + r.name + '” on the Rotations tab'">
            <Icon name="rotate" /><span class="prow-n">{{ r.name }}</span><span class="prow-sub">{{ rotSub(r) }}</span><span class="expmark" v-if="rotExpansionCount(r)" :title="expCountText(rotExpansionCount(r), 'in it')"><Icon name="alert" />{{ rotExpansionCount(r) }}</span><Icon name="chevron-right" class="prow-go" /></a>
        </div>
        <div v-if="inPack.rotations.length > MANY"><button class="btn ghost sm" @click="P.more.r = !P.more.r">{{ P.more.r ? 'Show fewer' : 'Show all ' + inPack.rotations.length }}</button></div>
        <div class="small muted" v-if="inPack.wholeIn.length">The whole pack takes turns in <template v-for="(r, k) in inPack.wholeIn" :key="r.id">{{ k ? (k === inPack.wholeIn.length - 1 ? ' and ' : ', ') : '' }}<a href="#" @click.prevent="openRotationTab(r.id)">“{{ r.name }}”</a></template>.</div>
      </div>

      <div class="card" data-tour="pack-lines">
        <h3><Icon name="lines" />Custom lines <span class="small">{{ lines.length }}<template v-if="nUnused"> · {{ nUnused }} not used yet</template><template v-if="nSilent"> · {{ nSilent }} without a voice</template></span>
          <span class="sec-actions" v-if="!ro && nSilent"><button class="btn sm primary" @click="S.voiceMissing = { pack: P.sel }" title="Make the voice of every line here that has none, one after another, with each character's voice"><Icon name="wave" />Make the missing voices ({{ nSilent }})</button></span></h3>
        <section class="recp-add" v-if="!ro">
          <div class="recp-row">
            <label class="recp-inline">New lines are said by <WhoSelect v-model="P.pick.speaker" label="Who says the new lines" /></label>
            <label class="recp-inline">Captions written in <select v-model="P.pick.lang" aria-label="Caption language"><option v-for="(nm, c) in P.info.languages" :key="c" :value="c">{{ nm }}</option></select></label>
          </div>
          <div class="recp-ways">
          <div class="recp-drop" tabindex="0" role="button" @click="fileEl.click()" @keydown.enter.prevent="fileEl.click()" @keydown.space.prevent="fileEl.click()"
               @dragover.prevent="$event.currentTarget.classList.add('over')" @dragleave="$event.currentTarget.classList.remove('over')" @drop.prevent="onDrop">
            <Icon name="upload" />
            <b>Drop sound files here, or click to upload them</b>
            <div class="recp-muted">Each file becomes a custom line of this pack. MP3, WAV, OGG, FLAC or M4A, up to {{ P.info.maxSeconds }} seconds each. Your file is converted so the game can play it, and made as loud as the game's own voices.</div>
            <input ref="fileEl" type="file" multiple accept="audio/*,.mp3,.wav,.ogg,.flac,.m4a" class="recp-hidden" @change="filesPicked">
          </div>
          <div class="recp-write">
            <b><Icon name="pencil" />Or write a line</b>
            <TagText rows="2" v-model="P.write" :speaker="P.pick.speaker" maxlength="1000" placeholder="What is said" aria-label="What the new line says" @keydown.ctrl.enter="writeLine(false)" />
            <div class="recp-muted">Said by the character picked above. Audio tags such as [calm] go to its voice only, not into the caption; type [ to pick one. Make its voice with ElevenLabs now or later, or give it a sound file.</div>
            <div class="row-actions"><button class="btn sm" :disabled="!P.write.trim() || P.writing" @click="writeLine(false)">Add the line</button>
              <button class="btn sm" :disabled="!P.write.trim() || P.writing" @click="writeLine(true)"><Icon name="wave" />Add it and make its voice…</button></div>
          </div>
          </div>
          <SoundNote>Only WAV files can be added yet. For MP3, OGG, FLAC and M4A the studio needs the sound program.</SoundNote>
          <div class="recp-uploads"><div v-for="(u, i) in P.uploads" :key="i" class="recp-upload" :class="{ok: u.done, bad: u.bad}"><b>{{ u.name }}</b> {{ u.msg }}</div></div>
        </section>
        <div v-if="!lines.length" class="small muted">{{ ro ? 'This pack has no custom lines.' : 'No custom lines in this pack yet. Drop a sound file above to add the first one.' }}</div>
        <div class="recp-list">
          <article v-for="r in lines" :key="r.id" :id="'line-' + r.id" class="recp-item" :class="{ro, flash: P.flash === r.id}">
            <div class="recp-row">
              <PlayButton :line="asItem(r)" small />
              <input v-keep class="recp-name" :value="r.name" @change="saveLine(r, {name: $event.target.value})" :readonly="ro" aria-label="Name" :title="r.name">
              <label class="recp-inline">said by <WhoSelect :model-value="whoKey(r)" :disabled="ro" @update:model-value="v => saveLine(r, {speaker: v})" label="Who says it" /></label>
              <span class="recp-meta" :class="{'warn-text': r.noSound}">{{ r.noSound ? 'no voice yet' : secs(r.durationMs || 0) }}</span>
              <span class="recp-meta" :class="installCls(r)">{{ installState(r) }}</span>
            </div>
            <div class="recp-caprow">
              <label class="recp-inline">Caption in <select :value="r.captionLanguage" :disabled="ro" @change="saveLine(r, {captionLanguage: $event.target.value})" aria-label="Caption language"><option v-for="(nm, c) in P.info.languages" :key="c" :value="c">{{ nm }}</option></select></label>
              <textarea v-keep class="recp-caption" rows="2" :readonly="ro" placeholder="What is said in this line" :value="r.captions[r.captionLanguage] || ''" @change="saveLine(r, {captions: {[r.captionLanguage]: $event.target.value}})"></textarea>
            </div>
            <div class="recp-novoice" v-if="r.noSound && !ro"><b>No voice yet.</b><span>Nothing that uses this line goes to the game until it has one.</span><span class="recp-spacer"></span>
              <button class="btn sm" @click="openVoice(r)"><Icon name="wave" />Make its voice…</button>
              <button class="btn sm ghost" :disabled="!!P.busy[r.id]" @click="pickSound(r)"><Icon name="upload" />{{ P.busy[r.id] ? 'Converting…' : 'Use a sound file…' }}</button></div>
            <div class="recp-use">
              <LineUse :line="lineRefOfRec(r)" />
              <div class="recp-row">
                <button class="btn sm" @click="toConversation(r)" title="Put it at the end of a dialogue, or start a new dialogue with it"><Icon name="chat" />Add to a dialogue…</button>
                <button class="btn sm" @click="asRemark(r)" :title="ro ? 'A dialogue with just this line, in “' + packName(S.defaultPack) + '”; then pick when it plays' : 'A dialogue with just this line, in this pack; then pick when it plays'"><Icon name="plus" />Make it a dialogue of its own</button>
                <button class="btn sm" @click="toRotation(r)" title="It takes turns with what else is in the rotation"><Icon name="rotate" />Add to a rotation…</button>
              </div>
            </div>
            <div class="recp-row recp-tools">
              <button class="btn sm ghost" :class="{open: P.open[r.id]}" :aria-expanded="!!P.open[r.id]" @click="P.open[r.id] = !P.open[r.id]"><Icon name="chevron-right" />Captions in other languages ({{ filled(r) }}/{{ others(r).length }})</button>
              <button v-if="!ro" class="btn sm ghost" :disabled="!!P.busy[r.id] || !r.captions[r.captionLanguage]" :title="r.captions[r.captionLanguage] ? 'Fill the empty captions (and the ones marked “translated automatically”) with the translation service' : 'Write the caption first'" @click="translateOne(r)"><Icon name="globe" />{{ P.busy[r.id] ? 'Translating…' : 'Translate' }}</button>
              <button v-if="!ro && !r.noSound" class="btn sm ghost" @click="openVoice(r)" title="Make another voice for this line with ElevenLabs, or give it another sound file"><Icon name="wave" />Voice…</button>
              <span class="recp-spacer"></span>
              <select v-if="!ro && moveTargets.length" class="recp-move" @change="moveLine(r, $event)" aria-label="Move to another pack" title="Move this custom line to another pack">
                <option value="">Move to…</option>
                <option v-for="p in moveTargets" :key="p.id" :value="p.id">{{ p.name }}</option>
              </select>
              <button v-if="!ro" class="btn sm ghost danger" @click="removeLine(r)" title="Delete this custom line" aria-label="Delete this custom line"><Icon name="trash" /><span class="hide-md">Delete</span></button>
            </div>
            <div class="recp-langs" v-if="P.open[r.id]">
              <label v-for="c in others(r)" :key="c" class="recp-lang">
                <span class="recp-langname">{{ langName(c) }}<span v-if="(r.autoTranslated || []).includes(c)" class="recp-auto" title="Filled in by the translation service. Editing it removes this mark.">translated automatically</span></span>
                <textarea v-keep rows="1" :readonly="ro" :value="r.captions[c] || ''" placeholder="No caption written" :dir="c === 'ara' ? 'rtl' : null" @change="saveLine(r, {captions: {[c]: $event.target.value}}, true)"></textarea>
              </label>
            </div>
          </article>
        </div>
      </div>

      <div class="card" data-tour="pack-areas">
        <h3><Icon name="map" />Drawn areas <Help k="area" /><span class="small">{{ inPack.areas.length }}</span><span class="sec-actions" v-if="!ro">
          <button class="btn sm" @click="drawArea"><Icon name="plus" />Draw a new area</button></span></h3>
        <div v-if="!inPack.areas.length" class="small muted">No drawn areas in this pack yet.{{ ro ? '' : ' “Draw a new area” opens the map; the area you draw goes into this pack.' }}</div>
        <div class="plist" v-else>
          <a v-for="a in shown('a', inPack.areas)" :key="a.id" href="#" class="prow" @click.prevent="openArea(a)" :title="'Show “' + a.name + '” on the map'">
            <Icon name="map" /><span class="prow-n">{{ a.name }}</span><span class="prow-sub">{{ areaSub(a) }}</span><Icon name="chevron-right" class="prow-go" /></a>
        </div>
        <div v-if="inPack.areas.length > MANY"><button class="btn ghost sm" @click="P.more.a = !P.more.a">{{ P.more.a ? 'Show fewer' : 'Show all ' + inPack.areas.length }}</button></div>
      </div>

      <div class="row-actions doc-actions">
        <a class="btn" :href="'/api/packs/' + pack.id + '/export'" :download="pack.id + '.zip'" @click="exportNote(pack)" title="One .zip file with everything in the pack and its sounds, to share"><Icon name="upload" />Export as .zip</a>
        <span class="spacer"></span>
        <span class="id">{{ pack.id }}</span>
        <button class="btn ghost danger" v-if="!ro && !pack.isDefault" @click="delPack"><Icon name="trash" /><span class="hide-sm">Delete pack</span></button>
      </div>
    </section>

    <!-- installing -->
    <section class="editor" v-else-if="P.sel === '#install' && P.info">
      <div class="title"><h1 class="title-h">Install into the game</h1></div>
      <p class="summary">The game hears custom lines only after they are copied into the mod manager's mods folder: the ones of the Original Pack as the mod “Crimson Dialogue Lines”, yours as “Crimson Dialogue My Lines”. This covers every pack; custom lines of a switched-off pack are not copied.</p>
      <div class="card">
        <h3>Where</h3>
        <label class="field"><span>Mod manager's mods folder</span><span class="row-actions"><input type="text" v-model="modsIn" style="flex:1; min-width:240px"><button class="btn" @click="setOptions({modsDir: modsIn})">Save</button></span></label>
        <div><span class="lbl-like">Voice languages to copy into</span> <span class="hint">(the game uses the folder of the voice language you play with)</span></div>
        <div class="recp-checks">
          <label v-for="v in P.info.voiceFolders" :key="v"><input type="checkbox" :checked="P.info.options.voiceFolders.includes(v)" @change="setOptions({voiceFolders: toggleLang(P.info.options.voiceFolders, v, $event.target.checked)})"> {{ VOICE_NAMES[v] || v }}</label>
        </div>
      </div>
      <div class="card">
        <h3>What will change</h3>
        <div class="row-actions"><button class="btn" @click="checkPlan" :disabled="P.planBusy"><Icon name="search" />Check what will change</button></div>
        <template v-if="P.plan">
          <div class="note bad" v-if="!P.plan.modsDirFound">This mods folder does not exist. Check the folder above: it is the “mods” folder inside the mod manager's folder.</div>
          <div class="note ok" v-if="P.plan.nothingToDo">Everything is already installed. Nothing to change.</div>
          <div class="plan-folders" v-else>
            <div v-for="f in P.plan.folders" :key="f.name" class="plan-folder">
              <div class="plan-name"><b>{{ f.name }}</b> <span class="small muted">{{ folderLabel(f) }} · {{ f.lines }} custom line{{ f.lines === 1 ? '' : 's' }}</span></div>
              <ul class="small"><li v-if="f.renameFrom">“{{ f.renameFrom }}” is renamed to “{{ f.name }}” (Crimson Dialogue’s new name); afterwards, tick it in the mod manager and press Mount</li><li>{{ f.write.length }} sound file{{ f.write.length === 1 ? '' : 's' }} to add or update</li><li>{{ f.remove.length }} to take out (deleted lines, switched-off packs)</li><li>{{ f.unchanged }} already up to date</li></ul>
            </div>
            <div v-if="P.plan.legacy" class="plan-folder"><div class="plan-name"><b>CDBanter Recordings</b> <span class="small muted">the folder used before packs</span></div>
              <ul class="small"><li>{{ P.plan.legacy.remove.length }} file{{ P.plan.legacy.remove.length === 1 ? '' : 's' }} to take out: those lines are in “Crimson Dialogue My Lines” now</li></ul></div>
            <div class="hint">Each custom line is copied once per voice language, so the numbers are the lines times the languages.</div>
          </div>
          <div class="note" v-for="(pr, i) in P.plan.problems" :key="i">{{ pr }}</div>
          <div class="note bad" v-if="P.plan.gameRunning">The game is running. Close Crimson Desert first: changing its mod files while it runs has crashed it.</div>
          <div class="note" v-else-if="P.plan.gameRunning === null">Could not check whether the game is running. Close it before installing.</div>
          <div class="row-actions" v-if="!P.plan.nothingToDo"><button class="btn primary" :disabled="!!P.plan.gameRunning || !P.plan.modsDirFound || P.planBusy" @click="doInstall"><Icon name="download" />Install now</button></div>
        </template>
        <div class="note" :class="P.installBad ? 'bad' : 'ok'" v-if="P.installMsg">{{ P.installMsg }}</div>
      </div>
    </section>

    <!-- translation service -->
    <section class="editor" v-else-if="P.sel === '#translate' && P.info">
      <div class="title"><h1 class="title-h">Translation service</h1></div>
      <p class="summary">Translate fills the captions of your custom lines in other languages, through a service you pick, with your own key and on your own account.</p>
      <div class="card">
        <h3>Service</h3>
        <label class="field"><span>Service</span><select :value="P.info.options.service" @change="setOptions({service: $event.target.value})" style="max-width:360px"><option v-for="(nm, k) in P.info.services" :key="k" :value="k">{{ nm }}</option></select></label>
        <div class="hint" v-if="P.info.options.service === 'deepl'">Use the key from your DeepL account page. Free keys (ending in “:fx”) work too.</div>
        <template v-else-if="P.info.options.service === 'anthropic'">
          <label class="field"><span>Model</span><select :value="P.info.options.claudeModel" @change="setOptions({claudeModel: $event.target.value})" style="max-width:360px"><option v-for="m in P.info.claudeModels" :key="m.id" :value="m.id">{{ m.name }}</option></select></label>
          <div class="hint">Use a key from your own Anthropic account (console.anthropic.com). You pay Anthropic for what you translate.</div>
        </template>
        <template v-else>
          <div class="fields">
            <label class="field"><span>Service address</span><input type="text" v-model="urlIn" placeholder="https://…/v1"></label>
            <label class="field"><span>Model</span><input type="text" v-model="modelIn" placeholder="model name"></label>
          </div>
          <div class="row-actions"><button class="btn" @click="setOptions({openaiUrl: urlIn, openaiModel: modelIn})">Save</button><span class="hint">Any service that works like OpenAI's: fill in its address, your key and the model name it gives you.</span></div>
        </template>
        <label class="field"><span>Service key</span><span class="row-actions"><input type="password" autocomplete="off" v-model="keyIn" :placeholder="P.info.key.saved ? 'A key is saved (ends in ' + P.info.key.last4 + ')' : 'Paste your service key'" style="flex:1; min-width:240px">
          <button class="btn" @click="saveKey" :disabled="!keyIn">Save key</button><button class="btn ghost danger" v-if="P.info.key.saved" @click="removeKey">Remove key</button></span></label>
        <div class="hint">Saved on this PC only, protected by Windows. It is never put in the game folder or in shared files. Only the caption text, the names of the languages and who says it are sent to the service, and only when you press Translate.</div>
      </div>
      <div class="card">
        <h3>Translate into</h3>
        <div class="recp-checks"><label v-for="(nm, c) in P.info.languages" :key="c"><input type="checkbox" :checked="P.info.options.translateInto.includes(c)" @change="setOptions({translateInto: toggleLang(P.info.options.translateInto, c, $event.target.checked)})"> {{ nm }}</label></div>
        <div class="row-actions"><button class="btn primary" @click="translateAll" :disabled="P.busy.all || !allLines.some(r => !r.readOnly)"><Icon name="globe" />{{ P.busy.all ? 'Translating…' : 'Translate all my custom lines' }}</button>
          <span class="hint">Fills every empty caption of every custom line in your packs (and the ones still marked “translated automatically”). Captions you wrote by hand are never changed.</span></div>
      </div>
    </section>
    <!-- lines only in the expansion, and their swaps for new voice lines (expansion.js) -->
    <section class="editor" v-else-if="P.sel === '#outlaws'"><OutlawReview @changed="reloadAll" @back="P.sel = P.packs?.defaultPack || S.defaultPack" /></section>
    <section class="editor" v-else-if="P.sel === '#expansion'"><ExpansionReview @changed="reloadAll" @back="P.sel = P.packs?.defaultPack || S.defaultPack" /></section>
    <!-- voices made with ElevenLabs (voices.js) -->
    <section class="editor" v-else-if="P.sel === '#voices'"><VoiceHub :start="P.vtab" /></section>
    <section class="editor" v-else><div class="loading" v-if="!P.error">Loading…</div><div class="note bad" v-else>{{ P.error }}</div></section>

    <!-- adding a pack -->
    <template v-if="P.dlg">
      <div class="scrim" @click="P.dlg.kind !== 'busy' && (P.dlg = null)"></div>
      <div class="modal dialog" role="dialog" aria-label="Add a pack from a file" @keydown.esc="P.dlg = null">
        <header><b>Add a pack from a file</b><span class="spacer"></span><button class="btn ghost icon" @click="P.dlg = null" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
        <div class="body">
          <template v-if="P.dlg.kind === 'start'">
            <p>A pack someone shared is one .zip file. Pick it, and the studio checks everything in it before anything is added.</p>
            <div class="row-actions"><button class="btn primary" @click="pickZip"><Icon name="folder" />Pick a .zip file…</button></div>
            <label class="field"><span>Or the folder of a pack on this PC</span><span class="row-actions"><input type="text" v-model="P.folder" placeholder="For example D:\\Packs\\road_chatter" style="flex:1; min-width:220px" @keydown.enter="folderPicked"><button class="btn" :disabled="!P.folder.trim()" @click="folderPicked">Add</button></span></label>
          </template>
          <div v-else-if="P.dlg.kind === 'busy'" class="loading" style="height:auto; padding:32px 0">Checking “{{ P.dlg.name }}”…</div>
          <template v-else-if="P.dlg.kind === 'choice'">
            <p>You already have this pack: “{{ P.dlg.rep.existing.name }}” ({{ P.dlg.rep.existing.tierName }}, {{ count(P.dlg.rep.existing.counts.conversations, 'dialogue') }}, {{ count(P.dlg.rep.existing.counts.lines, 'custom line') }}).
              The one you picked is “{{ P.dlg.rep.pack.name }}”<span v-if="P.dlg.rep.pack.author"> by {{ P.dlg.rep.pack.author }}</span>, with {{ count(P.dlg.rep.pack.counts.conversations, 'dialogue') }} and {{ count(P.dlg.rep.pack.counts.lines, 'custom line') }}.</p>
            <div class="choice-rows">
              <div><button class="btn primary" :disabled="!P.dlg.rep.canReplace" @click="sendPack('replace')">Replace it</button><span class="hint">{{ P.dlg.rep.canReplace ? 'The old pack goes; this one takes its place. Things keep their ids, so rotations and what the game remembers still fit.' : 'A pack of the Original Pack cannot be replaced; keep both instead.' }}</span></div>
              <div><button class="btn" @click="sendPack('keep')">Keep both</button><span class="hint">This one is added next to the old one, with “(2)” after its name.</span></div>
            </div>
            <div class="row-actions"><span class="spacer"></span><button class="btn ghost" @click="P.dlg = null">Cancel</button></div>
          </template>
          <template v-else-if="P.dlg.kind === 'problems'">
            <div class="note bad">{{ problemList(P.dlg.text)[0] }}</div>
            <ul class="problems" v-if="problemList(P.dlg.text).length > 1"><li v-for="(x, i) in problemList(P.dlg.text).slice(1)" :key="i">{{ x }}</li></ul>
            <div class="hint">Nothing was added.</div>
            <div class="row-actions"><span class="spacer"></span><button class="btn" @click="P.dlg = null">Close</button></div>
          </template>
          <template v-else-if="P.dlg.kind === 'done'">
            <div class="note ok">{{ P.dlg.text }}</div>
            <p v-if="Object.keys(P.dlg.rep.renamed || {}).length" class="small muted">Some things got new ids because your other packs already use theirs ({{ renamedText(P.dlg.rep.renamed) }}); everything in the pack that points at them was changed to match.</p>
            <ul class="problems" v-if="P.dlg.rep.warnings.length"><li v-for="(w, i) in P.dlg.rep.warnings" :key="i">{{ w }}</li></ul>
            <div class="row-actions"><span class="spacer"></span><button class="btn primary" @click="P.dlg = null">Done</button></div>
          </template>
        </div>
      </div>
    </template>
    <input ref="zipEl" type="file" accept=".zip,application/zip" class="recp-hidden" @change="zipPicked">
    <input ref="soundEl" type="file" accept="audio/*,.mp3,.wav,.ogg,.flac,.m4a" class="recp-hidden" @change="soundPicked">
  </div>`,
};
