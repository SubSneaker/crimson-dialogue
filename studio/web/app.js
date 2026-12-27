/* Crimson Dialogue Studio (CDBanter Studio before 0.4.0) front end. Vue 3 (global build, no build step). */
'use strict';
const { createApp, reactive, ref, shallowRef, computed, watch, onMounted, onBeforeUnmount, nextTick } = Vue;

// ------------------------------------------------------------------ helpers
async function api(method, url, body) {
  // the studio's own header: calls that spend ElevenLabs credits or touch its key are refused without it (studio.py)
  const opt = { method, headers: { 'X-CDBanter-Studio': '1' } };
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, opt); }
  catch (e) { const err = new Error('The studio is not running (could not reach it).'); err.offline = true; throw err; }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { const err = new Error(data.error || `Request failed (${res.status})`); err.data = data; err.status = res.status; if (data.need === 'soundTool') openSoundGuide(); throw err; }
  // the packs' version after our own change: not a change "from outside" (see seenVersion); the list of everything
  // says the version of what it lists (the check every 4 s asks /api/conversations/version and compares it itself)
  if (!seenVersion(data) && method === 'GET' && url === '/api/conversations' && typeof data.version === 'string') S.convVersion = data.version;
  // who uses what (also where each line is used) comes with every change to conversations and rotations
  if (data.usage && data.usage.lineSteps) S.usage = data.usage;
  return data;
}
const get = (u) => api('GET', u);
// A call that changed the pack files carries the packs' version before and after it ("convVersionBefore",
// "convVersion", web tool 0.7.5): dialogues, rotations, drawn areas, packs and custom lines all live there. The page
// takes the new version as its own when the one before is the one it knows, so the check every 4 s for changes made
// outside the page (a script, another window) does not take the page's own change for one, and still notices one made
// in between. Before 0.7.5 that check could never see a change (asking for the version wrote it down before comparing),
// so what a script changed showed only after a refresh, and saving a dialogue wrote the page's old copy over it. The
// calls that send a file use this too.
function seenVersion(d) {
  if (!d || typeof d.convVersion !== 'string') return false;
  if (d.convVersionBefore === S.convVersion) S.convVersion = d.convVersion;
  return true;
}
const qs = (o) => Object.entries(o).filter(([, v]) => v !== '' && v !== null && v !== undefined && v !== false)
  .map(([k, v]) => encodeURIComponent(k) + '=' + encodeURIComponent(v)).join('&');
const secs = (ms) => (ms / 1000).toFixed(ms < 10000 ? 1 : 0) + ' s';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const BRIDGE_NAMES = { Kliff: 'Kliff', Oongka: 'Oongka', Damian: 'Damiane', controlled: 'Whoever you control', heard: 'Someone in the game' };
const MAIN = ['Kliff', 'Oongka', 'Damian'];
const LIST_FIELDS = ['keys', 'bosses', 'speakers', 'areas', 'choices', 'voices', 'heardlines', 'characters'];   // fields that hold a list
const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private window */ } };
const ICON_PLAY = CDBIcons.svg('play');
const ICON_STOP = CDBIcons.svg('stop');

// ------------------------------------------------------------------ shared state
const S = reactive({
  info: null, meta: null, error: '', tab: lsGet('cdb.tab', 'lines'),
  convs: [], activeConv: lsGet('cdb.conv', ''), lastPublish: null,
  game: { connected: false, reason: 'Checking…', supports: [], speakers: [], waiting: [], recent: [], places: [], memories: [] },
  toasts: [], gameOpen: false, picker: null, theme: lsGet('cdb.theme', 'auto'),
  requests: [], // {seq, label, sentAt, result}
  lineCache: {}, // "voice|key" -> line
  defaults: null, convVersion: '', dirty: false, oldFormat: false,
  // studio 0.3.0: drawn areas, rotations, the map, the guided tour
  areas: [], rotations: [], usage: { areas: {}, rotations: {} }, activeRotation: lsGet('cdb.rot', ''),
  mapInfo: null, mapFocus: null, mapReturn: null, tour: { on: false, i: 0, guide: '' },
  // the Help window ({news} while open; guides.js); openCond: {id, name}, a condition's box to open in that dialogue
  help: null, openCond: null,
  // custom lines of every pack (S.recordings, by line key) and whether each is in the mod manager's folder
  recordings: [], recReady: false, recInstall: {},   // recReady: the list of custom lines has arrived (before that no line is "deleted")
  // packs: the CDBanter mod package's and yours; author mode lets the maker of the mod package change its packs.
  // packFocus: another part of the page asks the Packs tab to show a pack, a line or the install part.
  packs: [], authorMode: false, defaultPack: 'my_lines', packFocus: null,
  // the "pick one" dialog (ChooseDialog), the pack new drawn areas go into, a remark just made from a line
  choose: null, mapPack: '', justMade: '',
  // the Packs tab's "How it fits together" panel: open or folded (remembered in the browser)
  packFit: lsGet('cdb.fit', true),
  // the window with the sound program's guide (SoundDialog)
  soundGuide: false,
  // voices made with ElevenLabs (voices.js): the custom line whose voice panel is open ({rec, conversation}), the
  // conversation or pack whose missing voices are being made ({conversation} or {pack}), a line being written
  // ({pack, speaker, conversation, onDone}); recVersion counts changes to the custom lines made there
  voiceLine: null, voiceMissing: null, writeLine: null, addPerson: null, recVersion: 0,
  // rotation members that play first in every round (web tool 0.6.13, see prioNotes): the check made when the page loaded
  // (each save's report carries its own); prioFocus: the id of a dialogue whose Priority box is to be shown and focused
  prioCheck: [], neverCheck: [], quietCheck: [], prioFocus: '',
  copyOf: null,            // the dialogue made last with “Duplicate this dialogue”: {copy, id, name, keys (the lines it came with)}
  // the custom line whose words are being changed where they are shown (LineText; web tool 0.4.0): rows are not dragged then
  lineEditing: '',
  // the Packs tab's "Expansion lines" page, opened on one dialogue, rotation or pack ({kind, id, name}; expansion.js)
  expFocus: null,
  cutFocus: null,          // a cutscene to open on the Cutscenes tab (cutscenes.js)
});
// One answer from the server that carries everything (conversations, areas, rotations, who uses what).
function applyAll(d) {
  if (Array.isArray(d.items)) S.convs = d.items.map(fillConv);
  if (Array.isArray(d.areas)) S.areas = d.areas;
  if (Array.isArray(d.rotations)) S.rotations = d.rotations;
  if (d.usage) S.usage = d.usage;
  if (d.publish) S.lastPublish = d.publish;
  if (Array.isArray(d.packs)) S.packs = d.packs;
  if (typeof d.authorMode === 'boolean') S.authorMode = d.authorMode;
  if (d.defaultPack) S.defaultPack = d.defaultPack;
}
const areaById = (id) => S.areas.find(a => a.id === id);
const rotationById = (id) => S.rotations.find(r => r.id === id);
const areaName = (id) => areaById(id)?.name || `missing area ${id}`;
const packById = (id) => S.packs.find(p => p.id === id);
const packName = (id) => packById(id)?.name || id || '';
// The rotations something plays through: [{id, name, direct}] (direct = put in by itself, not as part of its pack).
function rotationsOf(c) {
  if (!c) return [];
  return (S.usage.playsThrough?.[c.id] || []).map(rid => {
    const r = rotationById(rid);
    return { id: rid, name: r?.name || rid, direct: !!r?.members?.some(m => m.type === 'conversation' && m.id === c.id) };
  });
}
// The rotations where the whole pack's row that brings dialogue c in has a higher priority than c's own (web tool 0.6.12:
// a pack row's priority counts for everything it brings in, and a dialogue with a higher one of its own keeps it):
// [{id, name, prio}]. A dialogue that also has its own row there goes by its own Priority box. own: its priority as
// typed right now (the editor's draft), else its saved one.
function packRowRaises(c, own) {
  const mine = Number(own ?? c?.priority) || 0;
  return rotationsOf(c).filter(r => !r.direct).map(r => {
    const row = (rotationById(r.id)?.members || []).find(m => m.type === 'pack' && m.id === c.pack);
    return { id: r.id, name: r.name, prio: Number(row?.priority) || 0 };
  }).filter(x => x.prio > mine);
}
// ---- a dialogue's part in each rotation it is in (web tool 0.8.0, CONTRACT.md 6l; CDBLogic.memberRole, the same rule
// as convs.member_role): 'backup' (the rotation picks it), 'particular' (made for a particular moment of the rotation's
// start: it plays first at that moment) or 'own' (another kind of start: it plays at its own moment, under the rotation's
// conditions and switch). One that is particular or own in several rotations is that only in the first of them (in the
// order they are written for the game; a rotation of a switched-off pack is not written) and a backup in the others.
// trigger: its start as typed right now (the editor's draft), else its saved one.
// → [{id, name, direct, role, first (the rotation where it plays at its own moment, when that made it a backup here),
//     firstName}]
function convRoles(c, trigger) {
  if (!c) return [];
  const t = Array.isArray(trigger) ? trigger
    : (trigger ? (trigger === c.trigger && c.extraTriggers?.length ? CDBLogic.convTriggers(c) : [trigger]) : CDBLogic.convTriggers(c));
  const rots = rotationsOf(c);
  const sent = rots.filter(r => rotationById(r.id)?.packOn !== false);
  const roles = CDBLogic.memberRoles(t, sent.map(r => ({ id: r.id, trigger: rotationById(r.id)?.trigger })));
  return rots.map(r => {
    const x = roles.find(y => y.id === r.id);
    const m = x || CDBLogic.memberRoleMulti(t, rotationById(r.id)?.trigger);
    return Object.assign({}, r, { role: m.role, alsoBackup: !!m.alsoBackup, ownStarts: m.ownStarts || [],
      first: x?.first || null, firstName: x?.first ? (rotationById(x.first)?.name || x.first) : '' });
  });
}
const roleIn = (c, rid, trigger) => convRoles(c, trigger).find(x => x.id === rid) || { id: rid, role: 'backup', alsoBackup: false, ownStarts: [], first: null, firstName: '' };
// The plugin last seen plays a dialogue's own start in a rotation only from 0.9.0 ("rotation:own_start"); before that,
// dialogues in rotations still go by the rotation only. False while the game never ran with the plugin.
const ownStartMissing = () => { const k = gameKnown(); return !!k && k.includes('rotations') && !k.includes('rotation:own_start'); };
// "Play nothing until the next time" (CONTRACT.md 6m) is done by the plugin from 0.9.1 ("rotation:if_pick_cannot_play");
// before that the game picks another one right away. False while the game never ran with the plugin.
const ifPickMissing = () => { const k = gameKnown(); return !!k && k.includes('rotations') && !k.includes('rotation:if_pick_cannot_play'); };
// Several starts on one dialogue (CONTRACT.md 6n) are handled by the plugin from 0.9.2 ("multi_trigger").
const multiTriggerMissing = () => { const k = gameKnown(); return !!k && !k.includes('multi_trigger'); };
// A start as the end of "Plays …": "when “Archive Entry #7” (a Visione memory) is over", "when Oongka joins",
// "on entering “Pailune”" (the sentences of a dialogue's part in a rotation).
function startWords(t) {
  t = t || {};
  const q = (s) => '“' + s + '”';
  const cat = (name) => trigDefOf(t.kind)?.fields?.find(f => f.name === name)?.catalog;
  const keys = (name) => orList((t[name] || []).map(k => q(catLabel(cat(name), k))));
  const end = t.toTheEnd ? ', watched to the end' : '';
  switch (t.kind) {
    case 'visione_memory':
      return t.memories?.length ? `when ${keys('memories')} (${t.memories.length > 1 ? 'Visione memories' : 'a Visione memory'}) is over${end}`
        : `when any Visione memory is over${end}`;
    case 'cutscene_ended': return 'right after ' + cutsceneWords(t);
    case 'in_cutscene': return inCutsceneWords(t);
    case 'knowledge_learned': return t.knowledge?.length ? `on learning ${keys('knowledge')}` : 'on learning something new';
    case 'quest_started': case 'quest_completed': {
      const what = orList([keys('quests'), keys('missions')].filter(Boolean));
      return `when ${what || 'a quest'} ${t.kind === 'quest_started' ? 'starts' : 'is finished'}`;
    }
    case 'boss_defeated': return t.bosses?.length ? 'right after defeating ' + orList(t.bosses.map(x => bossWords(x, false, true))) : 'after defeating a boss (none picked yet)';
    case 'enter_region': return t.regions?.length ? `on entering ${keys('regions')}` : 'on entering a place (none picked yet)';
    case 'leave_region': return t.regions?.length ? `on leaving ${keys('regions')}` : 'on leaving a place (none picked yet)';
    case 'enter_area': return t.areas?.length ? `on entering ${orList(t.areas.map(a => q(areaName(a))))}` : 'on entering a drawn area (none picked yet)';
    case 'leave_area': return t.areas?.length ? `on leaving ${orList(t.areas.map(a => q(areaName(a))))}` : 'on leaving a drawn area (none picked yet)';
    case 'line_heard': return heardPhrase(t);
    case 'near_point': return `on coming within ${t.radius} m of a spot on the map`;
    case 'combat_start': return 'when a fight starts';
    case 'combat_end': return 'when a fight is over';
    case 'in_combat': return `again and again during a fight, every ${t.minSeconds} to ${t.maxSeconds} seconds`;
    case 'idle': return `after ${t.afterMinutes} minutes of silence`;
    case 'interval': return `now and then, ${t.minMinutes} to ${t.maxMinutes} minutes after it last played`;
    case 'weather_change': return t.weather?.length ? 'when the weather turns to ' + orList(t.weather.map(k => WEATHER_TURNS[k] || k)) : 'when the weather changes';
    case 'day_phase': return t.phases?.length ? 'when ' + orList(t.phases.map(k => phaseLabel(k).toLowerCase())) + ' begins' : 'when a new part of the day begins';
    case 'temperature_change': return t.temperature?.length ? 'when the body temperature reaches ' + tempWords(t.temperature) : 'when the body temperature changes';
    case 'companion_joined': return t.who?.length ? `when ${orList(who(t.who))} joins` : 'when a companion joins';
    case 'companion_left': return t.who?.length ? `when ${orList(who(t.who))} leaves` : 'when a companion leaves';
    case 'inspect': return 'on investigating something';
    case 'interaction': return 'on ' + ((trigDefOf('interaction')?.fields?.[0]?.options || []).find(o => o.value === t.interaction)?.label || 'doing something with an animal or object').toLowerCase();
    case 'manual': return 'only when started by hand';
    default: return trigPhrase(t).replace(/^./, ch => ch.toLowerCase());
  }
}
// Whether rotation rid has a dialogue made for a particular moment of its start (other than dialogue `but`).
const hasParticular = (rid, but) => rotationPlays(rotationById(rid)).some(x => x.role === 'particular' && x.convId !== but);
// A dialogue's part in one rotation, in one sentence (x from convRoles). trigger: as typed right now.
function roleSentence(c, x, trigger) {
  const rn = '“' + x.name + '”', t = trigger || c?.trigger;
  const ownWords = x.ownStarts?.length ? orList(x.ownStarts.map(s => startWords(s.trigger))) : startWords(t);
  const also = x.alsoBackup ? ` Also plays as a backup when ${rn} picks it.` : '';
  if (x.role === 'particular') return `Plays ${ownWords}, ahead of the rotation ${rn}, whose other dialogues are the backup.${also}`;
  if (x.role === 'own') return `Plays ${ownWords}, at its own moment; the rotation ${rn} adds its conditions and its on/off switch.${also}`;
  const s = `Plays when ${rn} picks it (one of its backups${hasParticular(x.id, c?.id) ? ': when no dialogue made for that particular moment plays' : ', taking turns with the others'}).`;
  return x.first ? s + ` It already plays at its own moment through “${x.firstName}”, so here it is only a backup.` : s;
}
// "Once per playthrough, 50% chance": how often and how likely, in words
function repeatWords(c) {
  const r = c.repeat || {};
  let s = r.mode === 'once' ? 'Once per playthrough' : r.mode === 'limited' ? `Up to ${r.times} times per playthrough` : 'As often as its moment comes';
  if (r.cooldownMinutes) s += `, at least ${r.cooldownMinutes} min apart`;
  if (c.chancePercent < 100 && c.trigger?.kind !== 'rotation') s += `, ${c.chancePercent}% chance`;
  return s;
}
// One member of a rotation, ready to show: {kind, name, sub, missing, off, ...}.
function memberInfo(m) {
  if (m.type === 'conversation') {
    const c = S.convs.find(x => x.id === m.id);
    return { kind: 'conversation', name: c ? c.name : 'A deleted dialogue', conv: c, missing: !c, off: !!c && !c.enabled };
  }
  if (m.type === 'pack') {
    const p = packById(m.id);
    const n = packItems(m.id);
    return { kind: 'pack', name: p ? p.name : 'A deleted pack', pack: p, missing: !p, off: !!p && !p.on, count: n };
  }
  if (m.custom) {
    const r = S.recordings.find(x => x.lineKey === m.lineKey);
    return { kind: 'line', custom: true, name: r ? (recCaption(r) || r.name) : S.recReady ? 'A deleted line' : 'Loading…', rec: r, speaker: r?.speaker, missing: !r && S.recReady, off: !!r && r.packOn === false };
  }
  const k = m.voice + '|' + m.lineKey, l = S.lineCache[k];
  return { kind: 'line', name: l ? (l.text || m.lineKey) : m.lineKey, line: l, speaker: m.speaker, missing: k in S.lineCache && !l };
}
// What a whole pack brings into a rotation right now: its dialogues, and those of its custom lines that no dialogue sent
// to the game says (of any switched-on pack, also inside a branch): a bare copy of a dialogue's line would play without
// the dialogue's conditions; it plays through its dialogue (convs.expand_rotations; web tool 0.8.0 - before, only the
// pack's own dialogues counted, so a line said by a dialogue of another pack came in bare).
// (worked out once per change of the dialogues, not on every call: the lists of every rotation and pack ask for it)
const saidKeysCache = computed(() => new Set(S.convs.filter(c => c.packOn !== false).flatMap(c => convLines(c).filter(s => s.soundFormat).map(s => s.lineKey))));
const saidCustomKeys = () => saidKeysCache.value;
const packLinesOnTheirOwn = (pid) => {
  const said = saidCustomKeys();
  return S.recordings.filter(r => r.pack === pid && !said.has(r.lineKey));
};
// The custom lines of pack pid that a whole pack row does not bring in because a dialogue says them.
const packLinesInDialogues = (pid) => {
  const said = saidCustomKeys();
  return S.recordings.filter(r => r.pack === pid && said.has(r.lineKey));
};
function packItems(pid) {
  const p = packById(pid);
  if (!p || !p.on) return { conversations: 0, lines: 0, total: 0 };
  const conversations = S.convs.filter(c => c.pack === pid).length, lines = packLinesOnTheirOwn(pid).length;
  return { conversations, lines, total: conversations + lines };
}
// The whole pack in rotation r that still brings in a dialogue or custom line once its own row is gone (or '').
function packThatBringsIn(r, m) {
  const pid = m.type === 'conversation' ? S.convs.find(c => c.id === m.id)?.pack
    : (m.custom ? S.recordings.find(x => x.lineKey === m.lineKey)?.pack : '');
  return pid && packById(pid)?.on && (r?.members || []).some(x => x.type === 'pack' && x.id === pid) ? pid : '';
}
const stillInText = (name, rname, pid) => `“${name}” is still in “${rname}”: the whole pack “${packName(pid)}” brings it in. `
  + `To take it out for good, take that pack out of the rotation, or move “${name}” to another pack.`;
// Everything a rotation can pick from right now, each once (packs opened up): [{key, oneLine}].
// prio: its priority in the rotation (plugin 0.7.10): a dialogue's own Priority box; a single line's from its row; what
// a whole pack brings in, the pack row's (web tool 0.6.12: a dialogue in it keeps a higher one of its own). A dialogue
// with its own row goes by that row, never by the pack's (as convs.expand_rotations). role: its part in the rotation
// (convRoles; a line is always a backup), convId: a dialogue's id, row: the memberKey of the row it comes from.
// A saved rotation's list is worked out once per change (the list of rotations, its sentence, its rows and every dialogue's
// part ask for it again and again); a copy being edited is worked out each time.
const playsCache = computed(() => new Map(S.rotations.map(r => [r.id, playsOf(r)])));
function rotationPlays(r) {
  return r && rotationById(r.id) === r ? (playsCache.value.get(r.id) || playsOf(r)) : playsOf(r);
}
function playsOf(r) {
  const seen = new Map();
  const ownRows = new Set((r?.members || []).filter(m => m.type === 'conversation').map(m => m.id));
  const addConv = (c, row, rowKey) => {
    if (!c || seen.has('c:' + c.id)) return;
    const ri = roleIn(c, r.id);
    seen.set('c:' + c.id, { oneLine: c.steps.length <= 1 && lineCount(c) <= 1, prio: Math.max(c.priority || 0, row || -Infinity), role: ri.role, alsoBackup: !!ri.alsoBackup, convId: c.id, row: rowKey });
  };
  for (const m of r?.members || []) {
    if (m.type === 'conversation') addConv(S.convs.find(x => x.id === m.id), undefined, 'conversation:' + m.id);
    else if (m.type === 'pack') {
      if (!packById(m.id)?.on) continue;
      S.convs.filter(c => c.pack === m.id && !ownRows.has(c.id)).forEach(c => addConv(c, m.priority, 'pack:' + m.id));
      packLinesOnTheirOwn(m.id).forEach(x => { if (!seen.has('l:' + x.lineKey)) seen.set('l:' + x.lineKey, { oneLine: true, prio: m.priority || 0, role: 'backup', alsoBackup: false, row: 'pack:' + m.id }); });
    } else {
      const k = 'l:' + (m.custom ? m.lineKey : m.voice + '|' + m.lineKey);
      if (!seen.has(k)) seen.set(k, { oneLine: true, prio: m.priority || 0, role: 'backup', alsoBackup: false, row: k });
    }
  }
  return [...seen.entries()].map(([key, x]) => ({ key, oneLine: x.oneLine, prio: x.prio, role: x.role, alsoBackup: !!x.alsoBackup, convId: x.convId || '', row: x.row }));
}
const rotationMembers = (rid) => rotationPlays(rotationById(rid));
// Rotation members that play first in every round (web tool 0.6.13, convs.priority_warnings): at the rotation's top
// priority, above at least one other member, and with no condition that can stop them. Plugin 0.7.11 goes by rounds:
// they play first, then the others take their turns before a new round starts. A calm note, not a warning (it was one
// in 0.6.11-0.6.12, when plugin 0.7.10 picked the top every time). Worked out by the web tool from exactly what is
// written for the game (its own "Only when…", the dialogue's own conditions when its row keeps them; the rotation's own
// conditions do not count, they are the same for every member): from the last save's report ("priorityWarnings", the
// name kept), or from the check made when the page loaded. Each: {rotation, rotationName, id, name, row (memberKey of its
// row), conversation (a dialogue's id), priority, lower (how many are below it), atTop, plain (no conditions at all),
// ownIgnored, note (in words)}.
const prioNotes = () => S.lastPublish?.priorityWarnings || S.prioCheck || [];
// Rotation members that can never play there, because the rotation's conditions and theirs can never both be true, and those
// that keep the same person's other lines quiet (CONTRACT.md 6v): from the same report as the notes above.
const neverNotes = () => S.lastPublish?.neverWarnings || S.neverCheck || [];
const quietNotes = () => S.lastPublish?.quietNotes || S.quietCheck || [];
// Open a dialogue with its Priority box in view and focused (the dialogue editor watches prioFocus).
function openConvPriority(id) { S.activeConv = id; S.tab = 'conversations'; S.prioFocus = id; }
function openPack(id, line) { S.packFocus = { pack: id, line }; S.tab = 'packs'; }
// The Crimson Dialogue Original Pack (the read-only packs next to the program folder, Settings "packsDir") is not installed
// (web tool 0.4.0, CONTRACT.md 6o): the mod is made around it. Known once the packs are loaded.
// with author mode on, this PC makes the Original Pack (its packs are the author's own until a release is built), so it
// is not "missing" here
const originalMissing = () => !!S.convVersion && !S.authorMode && !S.packs.some(p => p.tier === 'cdbanter');
const ORIGINAL_MISSING = 'The Crimson Dialogue Original Pack is not installed. Crimson Dialogue is made around it, and it is the only content pack that is supported and kept up to date. Get it from the mod’s Nexus page, under Files: “Crimson Dialogue Original Pack”.';
// The pack chooser of the editors (a conversation's or a rotation's draft): a pack of yours (or of CDBanter in author
// mode), or "New pack…".
async function choosePackFor(draft, e) {
  const v = e.target.value;
  if (v !== '__new') { draft.pack = v; return; }
  e.target.value = draft.pack;
  const name = prompt('Name of the new pack (for example “Road chatter” or “Story, chapter 7”):', '');
  if (!name || !name.trim()) return;
  try {
    const d = await api('POST', '/api/packs', { name: name.trim() });
    S.packs = d.packs.packs; draft.pack = d.item.id;
    toast(`Made the pack “${d.item.name}”.`);
  } catch (err) { toast(err.message, true); }
}

// ------------------------------------------------------------------ lines: where each is used, three ways to make one play
// A line never plays on its own: only inside a conversation (with other lines, or as a remark of its own) or a rotation.
// Every part of the page passes a line around as one shape:
//   a custom line of a pack  {custom: true, lineKey, recId, pack, speaker}
//   a game line              {custom: false, lineKey, voice, speaker, item}   (item: the line as the line search gives it)
const lineRefOfRec = (r) => ({ custom: true, lineKey: r.lineKey, recId: r.id, pack: r.pack, speaker: r.speaker });
const lineRefOfItem = (l) => (l.custom ? { custom: true, lineKey: l.key, recId: l.id, pack: l.pack, speaker: l.bridge }
  : { custom: false, lineKey: l.key, voice: l.voice, speaker: l.bridge || 'controlled', item: l });
const useKey = (ref) => (ref.custom ? 'custom:' + ref.lineKey : 'line:' + (ref.voice || '') + ':' + ref.lineKey);
// From the server's index (usage.lineSteps, lineIn, packIn): the conversations that say the line, the rotations it is
// in by itself, and the rotations it plays in as part of its whole pack.
function lineUse(ref) {
  const u = S.usage || {}, k = useKey(ref);
  const conversations = (u.lineSteps?.[k] || []).map(id => S.convs.find(c => c.id === id)).filter(Boolean);
  const rotations = (u.lineIn?.[k] || []).map(rotationById).filter(Boolean);
  const viaPack = ref.custom && ref.pack ? (u.packIn?.[ref.pack] || []).map(rotationById).filter(r => r && !rotations.includes(r)) : [];
  return { conversations, rotations, viaPack, used: conversations.length + rotations.length + viaPack.length > 0 };
}
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
// "in 2 dialogues and 1 rotation" ('' when it is not used)
function useText(u) {
  const parts = [];
  if (u.conversations.length) parts.push(plural(u.conversations.length, 'dialogue'));
  if (u.rotations.length + u.viaPack.length) parts.push(plural(u.rotations.length + u.viaPack.length, 'rotation'));
  return parts.length ? 'in ' + andList(parts) : '';
}
// The pack a new conversation or rotation made from a line goes into: the line's own pack when it may be changed, else
// the default pack ("My lines").
function homePackOf(ref) {
  const p = ref.custom ? packById(ref.pack) : null;
  return p && !p.readOnly ? p.id : S.defaultPack;
}
function openConversation(id) { S.activeConv = id; S.tab = 'conversations'; }
function openRotationTab(id) { S.activeRotation = id; S.tab = 'rotations'; }
// 1. Add the line to a conversation: one of yours (those in the line's pack first), or a new one in its pack.
function chooseConversationFor(ref) {
  const home = homePackOf(ref);
  const mine = S.convs.filter(c => !c.readOnly);
  const items = mine.filter(c => c.pack === home).concat(mine.filter(c => c.pack !== home)).map(c => ({
    id: c.id, name: c.name, sub: plural(lineCount(c), 'line') + (c.pack === home ? '' : ' · ' + packName(c.pack)),
    group: c.pack === home ? 'In “' + packName(home) + '”' : 'In other packs' }));
  S.choose = { title: 'Add the line to a dialogue', icon: 'chat', items,
    intro: 'It goes at the end of the dialogue; open the dialogue to move it or change the wait before it.',
    newLabel: 'A new dialogue in “' + packName(home) + '”', newSub: 'with this line as its first line',
    none: 'You have no dialogues yet.',
    onPick: (id) => (id === '__new' ? remarkOf(ref, 'New dialogue') : addRefToConversation(ref, id)) };
}
async function addRefToConversation(ref, convId) {
  if (ref.custom) await addRecordingToConversation({ id: ref.recId, lineKey: ref.lineKey }, convId);
  else await addLineToConversation(ref.item, convId);
}
// 2. Make it a remark of its own: a conversation with just this line, opened so its start can be picked.
async function remarkOf(ref, name) {
  try {
    const line = ref.custom ? { custom: true, lineKey: ref.lineKey } : { voice: ref.voice, lineKey: ref.lineKey, speaker: ref.speaker };
    const d = await api('POST', '/api/conversations/from-line', Object.assign({ line, pack: homePackOf(ref) }, name ? { name } : {}));
    if (ref.item) S.lineCache[ref.item.voice + '|' + ref.item.key] = ref.item;
    S.convs.push(fillConv(d.item)); S.lastPublish = d.publish;
    if (ref.custom && !S.recordings.some(r => r.lineKey === ref.lineKey)) loadRecordings();
    S.justMade = name ? '' : d.item.id;
    openConversation(d.item.id);
    toast(name ? `Made “${d.item.name}” in “${packName(d.item.pack)}” with this line. Add more lines to it.`
      : `Made the dialogue “${d.item.name}” in “${packName(d.item.pack)}”. Now pick when it plays.`);
    expansionAdded(ref.item);
  } catch (e) { toast(e.message, true); }
}
// 3. Add it to a rotation (or put a whole pack in one): one of yours, or a new one.
function chooseRotation(member, o) {
  const home = o.home || S.defaultPack;
  const skip = new Set(o.skip || []);
  const mine = S.rotations.filter(r => !r.readOnly && !skip.has(r.id));
  const items = mine.filter(r => r.pack === home).concat(mine.filter(r => r.pack !== home)).map(r => ({
    id: r.id, name: r.name, sub: plural(rotationPlays(r).length, 'thing') + ' to pick from' + (r.enabled ? '' : ' · switched off') + (r.pack === home ? '' : ' · ' + packName(r.pack)),
    group: r.pack === home ? 'In “' + packName(home) + '”' : 'In other packs' }));
  S.choose = { title: o.title, intro: o.intro, icon: 'rotate', items, none: o.none || 'You have no other rotations.',
    newLabel: 'A new rotation in “' + packName(home) + '”', newSub: 'one of what is in it plays about every 8 to 15 minutes; change that on the Rotations tab',
    onPick: async (id) => {
      try {
        if (id === '__new') {
          const name = prompt('Name of the new rotation (for example “Road chatter” or “Things Oongka mutters”):', o.newName || 'Lines now and then');
          if (!name || !name.trim()) return;
          const d = await api('POST', '/api/rotations', { name: name.trim(), pack: home, members: [member] });
          applyAll(d); resolveMembers();
          toast(`Made the rotation “${d.item.name}” in “${packName(d.item.pack)}” with ${o.what} in it.`);
        } else {
          const d = await api('POST', `/api/rotations/${id}/members`, { add: [member] });
          applyAll(d); resolveMembers();
          toast(`Put ${o.what} into “${d.item.name}”.`);
        }
        expansionAdded(o.line);
      } catch (e) { toast(e.message, true); }
    } };
}
function chooseRotationFor(ref) {
  const member = ref.custom ? { type: 'line', lineKey: ref.lineKey, custom: true }
    : { type: 'line', speaker: ref.speaker || 'controlled', voice: ref.voice, lineKey: ref.lineKey };
  if (ref.item) S.lineCache[ref.item.voice + '|' + ref.item.key] = ref.item;
  chooseRotation(member, { title: 'Add the line to a rotation', home: homePackOf(ref), what: 'the line', skip: lineUse(ref).rotations.map(r => r.id), line: ref.item,
    intro: 'Each time the rotation’s moment comes, one of what is in it plays: the line takes turns with the rest.' });
}
function chooseRotationForPack(p) {
  chooseRotation({ type: 'pack', id: p.id }, { title: `Put the whole pack “${p.name}” in a rotation`, home: p.readOnly ? S.defaultPack : p.id,
    what: 'the whole pack', skip: S.usage.packIn?.[p.id] || [], newName: p.name,
    intro: 'Everything in the pack takes turns in it: its dialogues and its custom lines, also the ones you add later (never the rotations saved in the pack).' });
}
// bad: true (something failed), 'warn' (done, but check this) or false
function toast(msg, bad, ms) { const t = { msg, bad, id: Math.random() }; S.toasts.push(t); setTimeout(() => { S.toasts.splice(S.toasts.indexOf(t), 1); }, ms || (bad ? 6000 : 2800)); }

// ------------------------------------------------------------------ the sound program (soundtool.js, soundtool.py)
// Its guide in a window of its own, opened by whatever needs it; once it works the page knows without a restart.
function openSoundGuide() { S.soundGuide = true; }
function soundWorks() { if (S.info && !S.info.audio.ok) { S.info.audio = { ok: true, message: '' }; toast('The sound program works. You can listen now.'); } }
const SoundSetup = {
  setup() {
    const el = ref(null); let guide = null;
    onMounted(() => { guide = SoundGuide.mount(el.value, { call: api, onReady: soundWorks }); });
    onBeforeUnmount(() => guide?.stop());
    return { el };
  },
  template: '<div class="sg" ref="el"></div>',
};
const SoundDialog = {
  components: { SoundSetup },
  setup() {
    const close = () => { S.soundGuide = false; };
    const onKey = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
    onMounted(() => { window.addEventListener('keydown', onKey, true); nextTick(() => document.querySelector('.sounddlg > .body > .row-actions .btn')?.focus()); });
    onBeforeUnmount(() => window.removeEventListener('keydown', onKey, true));
    return { S, close };
  },
  template: `<div class="scrim" @click="close"></div>
  <div class="modal dialog sounddlg" role="dialog" aria-modal="true" aria-label="The sound program">
    <header><b>{{ S.info.audio.ok ? 'The sound program' : 'This needs the sound program' }}</b><span class="spacer"></span><button class="btn ghost icon" @click="close" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body"><SoundSetup />
      <div class="row-actions"><span class="small faint">Also under Settings, Listening.</span><span class="spacer"></span><button type="button" class="btn" :class="{primary: S.info.audio.ok}" @click="close">{{ S.info.audio.ok ? 'Done' : 'Later' }}</button></div></div>
  </div>`,
};
// one sentence where something does not work without it, with the way to its guide
const SoundNote = {
  setup() { return { S, openSoundGuide }; },
  template: `<div class="note soundnote" v-if="S.info && !S.info.audio.ok"><slot />
    <div class="row-actions"><button type="button" class="btn sm" @click="openSoundGuide">Add the sound program…</button></div></div>`,
};
function copy(text) { navigator.clipboard?.writeText(text).then(() => toast('Copied: ' + text), () => toast('Could not copy', true)); }

// ------------------------------------------------------------------ lines only in the expansion (CONTRACT.md 6p)
// The paid expansion "Charting the Unknown" has game lines of its own; players who don't own it won't hear them. The one
// definition is the studio's (its line index, linesdb.needs_expansion): a game line from the studio carries it as "dlc".
// The page only reads it, and says it with the same words everywhere: the "Expansion" badge (ExpBadge) and EXP_TIP.
const EXP_BADGE = 'Expansion';
const EXP_TIP = "Only in the Charting the Unknown expansion: players who don't own it won't hear this line.";
const isExpansion = (l) => !!l && !l.custom && !!l.dlc;
const stepExpansion = (s) => !!s && !s.soundFormat && !!s.lineKey && isExpansion(S.lineCache[stepKey(s)]);
const memberExpansion = (m) => !!m && m.type === 'line' && !m.custom && isExpansion(S.lineCache[m.voice + '|' + m.lineKey]);
const convExpansionCount = (c) => (c ? convLines(c).filter(stepExpansion).length : 0);
const rotExpansionCount = (r) => (r?.members || []).filter(memberExpansion).length;
const expCountText = (n, where) => `${n === 1 ? 'One line' : n + ' lines'} ${where} ${n === 1 ? 'is' : 'are'} only in the Charting the Unknown expansion: players who don't own it won't hear ${n === 1 ? 'it' : 'them'}.`;
// a game line was just put into a dialogue or a rotation (any way: Add, the line picker, a dialogue of its own): say it
// once, without stopping anything
function expansionAdded(line) {
  if (isExpansion(line)) toast("This line is only in the Charting the Unknown expansion: players who don't own it won't hear it. The Packs tab's Expansion lines page can replace it with a new voice line.", 'warn', 9000);
}
// the Packs tab's "Expansion lines" page, on one dialogue, rotation or pack (or all of them)
function openExpansion(focus) { S.expFocus = focus || null; S.packFocus = { pack: '#expansion' }; S.tab = 'packs'; }
const ExpBadge = {
  setup() { return { EXP_BADGE, EXP_TIP }; },
  template: `<span class="chip exp" :title="EXP_TIP" :aria-label="EXP_BADGE + ': ' + EXP_TIP"><Icon name="alert" />{{ EXP_BADGE }}</span>`,
};
const supports = (what) => S.game.connected && (S.game.supports || []).includes(what);
const voiceLang = () => S.info?.settings?.voiceLang || 'en';
const langName = (c) => S.info?.database?.stats?.voiceLanguages?.[c] || c;
const textLangName = (c) => S.info?.database?.stats?.textLanguages?.[c] || c;

// ------------------------------------------------------------------ audio player (one at a time)
const player = reactive({ id: null, loading: false, seq: null, seqIndex: -1, seqPath: null });
const audioEl = new Audio();
let seqToken = 0;
function stopAll() { seqToken++; audioEl.pause(); audioEl.removeAttribute('src'); player.id = null; player.loading = false; player.seq = null; player.seqIndex = -1; player.seqPath = null; }
function playOnce(id, lang, url) {
  return new Promise((resolve) => {
    audioEl.pause();
    player.id = id; player.loading = true;
    const done = (ok, why, need) => { audioEl.onended = audioEl.onerror = audioEl.onplaying = null; resolve({ ok, why, need }); };
    audioEl.onplaying = () => { player.loading = false; };
    audioEl.onended = () => done(true);
    audioEl.onerror = async () => {
      player.loading = false;
      let why = 'Could not play this line.', need = '';
      try { const r = await fetch(audioEl.src); const d = await r.json(); why = d.error || why; need = d.need || ''; } catch (e) { /* keep */ }
      if (need === 'soundTool') openSoundGuide();
      done(false, why, need);
    };
    audioEl.src = url || `/api/audio/${id}?lang=${encodeURIComponent(lang || voiceLang())}`;
    audioEl.play().catch(() => { /* the error event reports it */ });
  });
}
async function playLine(line, lang) {
  if (!line) return;
  if (line.custom) return playRecording(line);
  if (player.id === line.id && !player.seq) { stopAll(); return; }
  stopAll();
  const l = lang || (line.langs.includes(voiceLang()) ? voiceLang() : line.langs[0]);
  if (!l) { toast('This line has no sound.', true); return; }
  const tok = seqToken;
  const r = await playOnce(line.id, l);
  if (tok !== seqToken) return;
  if (!r.ok && !r.need) toast(r.why, true);      // (its guide is open: it says so itself)
  player.id = null;
}
// a custom line of a pack (a conversation's line or the picker): the same player, its own sound address
async function playRecording(rec) {
  if (!rec) return;
  const pid = 'rec:' + rec.id;
  if (player.id === pid && !player.seq) { stopAll(); return; }
  stopAll();
  const tok = seqToken;
  const r = await playOnce(pid, '', `/api/recordings/${rec.id}/sound`);
  if (tok !== seqToken) return;
  if (!r.ok) toast(r.why, true);
  player.id = null;
}
async function playSequence(items) { // items: [{line, rec, pauseBeforeMs, durationMs, path}]
  stopAll();
  const tok = seqToken;
  player.seq = true;
  for (let i = 0; i < items.length; i++) {
    if (tok !== seqToken) return;
    player.seqIndex = i;
    player.seqPath = items[i].path || null;
    const it = items[i];
    if (it.pauseBeforeMs) await sleep(it.pauseBeforeMs);
    if (tok !== seqToken) return;
    let r;
    if ((it.rec && it.rec.noSound) || (it.line && it.line.custom && it.line.noSound)) { await sleep(1200); continue; }   // no voice yet
    if (it.rec) r = await playOnce('rec:' + it.rec.id, '', `/api/recordings/${it.rec.id}/sound`);
    else if (it.line && it.line.custom) r = await playOnce('rec:' + it.line.id, '', `/api/recordings/${it.line.id}/sound`);
    else if (!it.line || !it.line.langs.length) { await sleep(it.durationMs || 1000); continue; }
    else { const l = it.line.langs.includes(voiceLang()) ? voiceLang() : it.line.langs[0]; r = await playOnce(it.line.id, l); }
    if (r.need) return stopAll();
    if (!r.ok) { toast(`Line ${i + 1}: ${r.why}`, true); await sleep(it.durationMs || 800); }
  }
  if (tok === seqToken) stopAll();
}

// ------------------------------------------------------------------ data loading
async function loadInfo() {
  try {
    S.info = await get('/api/info');
    S.error = '';
    if (S.info.database.ok) S.meta = await get('/api/meta');
  } catch (e) { S.error = e.message; }
}
async function loadConvs() {
  const d = await get('/api/conversations');
  applyAll(d); S.lastPublish = d.lastPublish; S.defaults = d.defaults; S.oldFormat = d.oldFormat; S.prioCheck = d.priorityWarnings || []; S.neverCheck = d.neverWarnings || []; S.quietCheck = d.quietNotes || [];
  await loadRecordings();
  resolveMembers();
  if (!S.convs.find(c => c.id === S.activeConv)) S.activeConv = (S.convs.find(c => !c.readOnly) || S.convs[0])?.id || '';
  const active = S.convs.find(c => c.id === S.activeConv);
  if (active) await resolveLines(convLines(active));
  for (const c of S.convs) needConvNames(c);
  resolveLines(S.convs.flatMap(c => convLines(c))); // the rest in the background (for the text filter)
}
async function loadRecordings() {
  try {
    const [d, st] = await Promise.all([get('/api/recordings'), get('/api/recordings/install-status')]);
    S.recordings = d.items || []; S.recInstall = st.items || {}; S.recReady = true;
  } catch (e) { /* the conversation editor then shows recording steps without their caption */ }
}
const recOf = (s) => (s && s.soundFormat ? S.recordings.find(r => r.lineKey === s.lineKey) || null : null);
// the game's lines that are members of rotations, so their words can be shown
function resolveMembers() {
  const steps = [];
  for (const r of S.rotations) for (const m of r.members || []) if (m.type === 'line' && !m.custom) steps.push({ voice: m.voice, speaker: m.speaker, lineKey: m.lineKey });
  if (steps.length) resolveLines(steps).catch(() => {});
}
const recCaption = (r) => (r ? (r.captions[S.info?.settings?.textLang || 'eng'] || r.captions[r.captionLanguage] || '') : '');
const hasRecording = (c) => convLines(c).some(s => s.soundFormat);
async function resolveLines(steps) {
  const need = steps.filter(s => s.lineKey && !s.soundFormat && !(stepKey(s) in S.lineCache));
  if (!need.length || !S.info?.database?.ok) return;
  const uniq = [...new Map(need.map(s => [stepKey(s), s])).values()];
  for (let i = 0; i < uniq.length; i += 400) { // the server answers up to 500 at a time
    const part = uniq.slice(i, i + 400);
    const d = await api('POST', '/api/resolve', { items: part.map(s => ({ voice: s.voice, key: s.lineKey, speaker: s.speaker })) });
    part.forEach((s, j) => { S.lineCache[stepKey(s)] = d.items[j]; });
  }
}
const stepKey = (s) => (s.voice || s.speaker) + '|' + s.lineKey;
let gameTimer = null;
async function pollGame() {
  try {
    S.game = await get('/api/game');
    const lr = S.game.lastRequest;
    for (const r of S.requests) {
      if (r.result) continue;
      if (lr && lr.seq >= r.seq) r.result = lr.seq === r.seq ? { ok: !!lr.ok, message: lr.message || (lr.ok ? 'Done.' : 'Failed.') } : { ok: false, message: 'The game answered a newer request instead.' };
      else if (Date.now() - r.sentAt > 6000) r.result = { ok: false, message: 'The game did not answer within 6 seconds.' };
      if (r.result) toast((r.result.ok ? 'Game: ' : 'Game said no: ') + r.result.message, !r.result.ok);
    }
  } catch (e) { S.game = { connected: false, reason: e.message, supports: [], speakers: [], waiting: [], recent: [], places: [], memories: [] }; }
}
async function sendToGame(action, fields, label) {
  try {
    const d = await api('POST', '/api/game/request', Object.assign({ action }, fields));
    S.requests.unshift({ seq: d.request.seq, label, sentAt: Date.now(), result: null });
    S.requests.splice(8);
    toast('Sent to the game: ' + label);
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ conversation helpers
// The conversation step a line makes. A custom line of a pack makes the step the server gives with it (the same as
// the Packs page makes); a game line names its voice and line id.
function newStepFromLine(line, conv) {
  if (line.custom && line.step) {
    const st = line.step;
    return { speaker: st.speaker, lineKey: st.lineKey, voice: st.voice, pauseBeforeMs: 300, durationMs: st.durationMs || 0, soundFormat: st.soundFormat };
  }
  return { speaker: sayerOf(line, conv), lineKey: line.key, voice: line.voice, pauseBeforeMs: 300, durationMs: line.durMs || 0 };
}
async function addLineToConversation(line, convId, quiet) {
  if (!line.custom) S.lineCache[line.voice + '|' + line.key] = line;
  let c = S.convs.find(x => x.id === (convId || S.activeConv) && !x.readOnly);
  if (!c) {
    const d = await api('POST', '/api/conversations', { name: 'New dialogue', steps: [] });
    S.convs.push(fillConv(d.item)); c = S.convs[S.convs.length - 1]; S.activeConv = c.id;
  }
  const steps = c.steps.concat([newStepFromLine(line, c)]);
  if (steps.length === 1) steps[0].pauseBeforeMs = 0;
  try {
    const d = await api('PUT', `/api/conversations/${c.id}`, Object.assign({}, c, { steps }));
    Object.assign(c, fillConv(d.item)); S.lastPublish = d.publish;
    if (line.custom && !S.recordings.some(r => r.lineKey === line.key)) loadRecordings();
    if (!quiet) toast(`Added to “${c.name}” (line ${lineCount(c)}, at the end)`);
    expansionAdded(line);
  } catch (e) { toast(e.message, true); }
}

// A custom line as the Packs page has it: the step it makes comes from the server.
async function addRecordingToConversation(rec, convId, quiet) {
  try {
    const st = await api('GET', `/api/recordings/${rec.id}/step?lang=${encodeURIComponent(S.info?.settings?.textLang || 'eng')}`);
    await addLineToConversation({ custom: true, id: rec.id, key: rec.lineKey, voice: st.voice, step: st }, convId, quiet);
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ rules: catalogue names, defaults, plain summaries
const FLAG_RE = /^[A-Za-z0-9_.\-]{1,40}$/;
// memory: Visione memories, keyed by scene name (CONTRACT.md 6g); scene: the game's scenes, by file name (6t); cutscene: "<scene>" or "<scene>#2" (6u)
const CAT_TYPES = ['quest', 'mission', 'knowledge', 'region', 'memory', 'scene', 'cutscene'];
const catNames = reactive(Object.fromEntries(CAT_TYPES.map(t => [t, {}]))); // key -> item, or false when unknown
const namePending = Object.fromEntries(CAT_TYPES.map(t => [t, new Set()]));
let nameTimer = null;
const catalogOk = () => !!S.info?.catalog?.ok;
function needNames(type, keys) {
  if (!catalogOk() || !namePending[type]) return;
  let any = false;
  for (const k of keys || []) if (!(k in catNames[type])) { namePending[type].add(k); any = true; }
  if (any && !nameTimer) nameTimer = setTimeout(fetchNames, 25);
}
async function fetchNames() {
  nameTimer = null;
  const want = {};
  for (const t of CAT_TYPES) { want[t] = [...namePending[t]]; namePending[t].clear(); }
  try {
    const d = await api('POST', '/api/catalog/resolve', want);
    for (const t of CAT_TYPES) for (const k of want[t]) catNames[t][k] = (d[t] || {})[String(k)] || false;
  } catch (e) { /* the pickers keep showing numbers */ }
}
function rememberItem(it) { if (catNames[it.type]) catNames[it.type][it.key] = it; }
// The bosses of the game's Bosses book (web tool 0.6.8): a few dozen, loaded once for the boss picker and the sentences.
// Each has the fights it can mean (fights[0] when none is picked: "first" / "later" for a boss fought twice, "all" or one
// foe for the Lunar Reapers), whether it can be picked, and a short reason when it is less certain.
const bossBook = reactive({ items: null, regions: [], error: '', loading: false });
async function loadBosses(again) {
  if (!catalogOk() || bossBook.loading || (bossBook.items && !again)) return;
  bossBook.loading = true;
  try { const d = await get('/api/catalog/bosses'); bossBook.items = d.items; bossBook.regions = d.regions; bossBook.error = ''; }
  catch (e) { bossBook.items = []; bossBook.regions = []; bossBook.error = e.message; }
  finally { bossBook.loading = false; }
}
const bossOf = (key) => (bossBook.items || []).find(b => b.key === key);
function bossFightOf(b, x) { if (!b) return null; const f = x.fight || b.fights[0]?.value; return b.fights.find(o => o.value === f) || null; }
// A picked boss in a sentence: “Myurdin” (later fight), “The Lunar Reapers” (all three); "not beaten yet" with all of
// them: any of “The Lunar Reapers”; a start with all of them: the last of “The Lunar Reapers”
function bossWords(x, not, start) {
  const b = bossOf(x.boss);
  if (!bossBook.items) loadBosses();      // a rotation's summary can come before any boss picker
  if (!b) return bossBook.items ? `unknown boss ${x.boss}` : `boss ${x.boss}`;
  const o = bossFightOf(b, x);
  if (o && o.value === 'all' && b.fights.length > 1 && (not || start)) return (not ? 'any of “' : 'the last of “') + b.label + '”';
  const lbl = o && b.fights.length > 1 ? (not ? o.notLabel : o.label) : '';
  return '“' + b.label + '”' + (lbl ? ` (${lbl.toLowerCase()})` : '');
}
const catItem = (type, key) => catNames[type]?.[key];
function catLabel(type, key) {
  const it = catItem(type, key);
  if (type === 'memory' || type === 'scene' || type === 'cutscene') return it ? it.label : (it === false ? `unknown ${type} ${key}` : key);
  return it ? it.label : (it === false ? `unknown number ${key}` : `#${key}`);
}
// the cutscenes of a start in a sentence: “… – 2nd cutscene”, the cutscene “…” (its scene has just one)
function cutsceneWords(t) {
  return t.cutscenes?.length ? orList(t.cutscenes.map(k => (k.includes('#') || !catItem('cutscene', k) ? '' : catItem('cutscene', k).total > 1 ? 'any cutscene of ' : 'the cutscene ') + `“${catLabel('cutscene', k)}”`)) : 'any cutscene';
}
// "during “…”, 4.5 seconds after “Be careful.”" (the line's words once the cutscene was looked up: cutscenes.js)
function inCutsceneWords(t) {
  if (!t.cutscenes?.length) return 'during a cutscene (none picked yet)';
  const n = Number(t.seconds) || 0, line = t.after ? cutLineWords(t) : '';
  const from = t.after ? (line ? `“${line}” begins` : 'one of its lines begins') : 'it begins';
  return `during ${cutsceneWords(t)}, ` + (n ? `${n} ${n === 1 ? 'second' : 'seconds'} after ${from}` : t.after ? `as ${from}` : 'as it begins');
}
function catDetail(type, key) {
  const it = catItem(type, key);
  if (!it) return '';
  if (type === 'quest') return (it.chapterLabel ? [it.chapterLabel, it.storyOrder ? 'story #' + it.storyOrder : ''] : [it.kindLabel || it.group, it.tellApart]).filter(Boolean).join(' · ');
  if (type === 'region') return it.path.split(' - ').slice(1).join(' - ') || it.kind;
  return it.detail || '';
}
async function buildCatalog() {
  try {
    toast('Building the game catalogue…');
    const d = await api('POST', '/api/catalog/build');
    S.info.catalog = d.catalog;
    for (const t of CAT_TYPES) for (const k of Object.keys(catNames[t])) delete catNames[t][k];
    CAT_DETAILS.clear();
    bossBook.items = null; loadBosses();
    for (const c of S.convs) needConvNames(c);
    toast(`Catalogue built: ${d.counts.quests} quests, ${d.counts.regions} places, ${d.counts.bosses || 0} bosses.`);
  } catch (e) { toast(e.message, true); }
}
const trigDefOf = (kind) => S.info?.triggers?.find(t => t.kind === kind);
// a start of this kind with its fields' defaults (what the previous start had in the same fields is kept)
function makeTrig(kind, prev) {
  const def = trigDefOf(kind), t = { kind };
  for (const fd of def?.fields || []) t[fd.name] = prev?.[fd.name] ?? (LIST_FIELDS.includes(fd.type) ? [] : fd.default);
  return t;
}
const condDefOf = (name) => S.info?.conditions?.find(c => c.name === name);
function needConvNames(c) {
  let hasBoss = false;
  for (const t of CDBLogic.convTriggers(c)) {
    const td = trigDefOf(t.kind);
    for (const fd of td?.fields || []) {
      if (fd.type === 'keys') needNames(fd.catalog, t[fd.name]);
      if (fd.type === 'bosses') hasBoss = true;
    }
  }
  // the dialogue's own "Only if", and the conditions inside its lines and branches (web tool 0.7.0)
  const whens = [c.when || {}].concat(CDBLogic.condLeaves(c));
  for (const w of whens) for (const cd of S.info.conditions) if (cd.type === 'keys') needNames(cd.catalog, w[cd.name]);
  if (hasBoss || whens.some(w => S.info.conditions.some(cd => cd.type === 'bosses' && w[cd.name]?.length))) loadBosses();
}
// Every condition present in the page's copy, so the editor never meets a missing field.
// Key order follows triggers.json, so the page's copy and the saved copy compare equal.
function fillConv(c) {
  const when = {};
  for (const cd of S.info.conditions) when[cd.name] = c.when?.[cd.name] ?? condEmpty(cd);
  when.vars = Array.isArray(c.when?.vars) ? c.when.vars.map(x => Object.assign({}, x)) : [];
  when.played = Array.isArray(c.when?.played) ? c.when.played.map(x => Object.assign({}, x)) : [];
  // what changes when it has played (web tool 0.7.0, CONTRACT.md 6k): its flags switched on (set to yes) or off (clear)
  // first, then its other changes; the game's file gets flags-only changes as flags again (studio.py for_game)
  const did = (c.do || []).slice();
  const named = new Set(did.map(a => a.set || a.add || a.clear));
  const flags = (c.setFlags || []).filter(n => !named.has(n)).map(n => ({ set: n, to: true }))
    .concat((c.clearFlags || []).filter(n => !named.has(n)).map(n => ({ clear: n })));
  return Object.assign({}, c, {
    pack: c.pack || 'main', when, chancePercent: c.chancePercent ?? 100, rotation: c.rotation || '',
    extraTriggers: Array.isArray(c.extraTriggers) ? c.extraTriggers.map(t => Object.assign({}, t)) : [],
    repeat: Object.assign({ mode: 'always', times: 1, cooldownMinutes: 0 }, c.repeat || {}),
    priority: c.priority ?? 0, setFlags: [], clearFlags: [], do: flags.concat(did),
  });
}
const condUsed = (c, cd) => { const v = c?.when?.[cd.name]; return Array.isArray(v) ? v.length > 0 : (v !== undefined && v !== null && v !== cd.default); };
// A condition's value when it is not used: its default for a choice, "no" for a tick, nothing for a time window, an
// empty list otherwise.
function condEmpty(cd) { return cd.type === 'choice' || cd.type === 'number' ? cd.default : cd.type === 'bool' ? (cd.default ?? false) : cd.type === 'timewindow' ? null : []; }
// A condition shown inside another one's row ("partOf" in triggers.json: the tick "only if it was watched to the end"
// in "The Visione memory just watched is") is never a row or a choice of "+ Add a condition…" by itself.
const condParts = (cd) => (S.info?.conditions || []).filter(x => x.partOf === cd.name);
const condTop = (list) => list.filter(c => !c.partOf);
// a row counts as used when the condition or one of its parts is
const condRowUsed = (c, cd) => condUsed(c, cd) || condParts(cd).some(p => condUsed(c, p));
// "Remove this condition" clears its parts too
function clearCond(when, cd) { when[cd.name] = condEmpty(cd); for (const p of condParts(cd)) when[p.name] = condEmpty(p); }
// A condition with "needs" (triggers.json) is offered only when the plugin last seen lists that word in its supports
// (state.json), like the Visione conditions of plugin 0.7.10, which it lists only where it can read the Visione.
const condOffered = (cd) => !cd.needs || (gameKnown() || []).includes(cd.needs);
// a used condition the plugin last seen does not list: said on its row ('' when fine, or when the game never ran)
const condNotListed = (cd) => (cd.needs && gameKnown() && !condOffered(cd)
  ? cd.name === 'bountyCarry' ? 'Outlaw transport needs a compatible Crimson Dialogue plugin. The last game session did not report support.' : 'The Crimson Dialogue plugin in your game does not offer this condition yet: it needs an updated plugin, in a game version where it can read ' + (cd.name === 'duringScenes' ? 'which scene runs' : 'the Visione') + '. Until then it does not work as meant there.' : '');
// The "+ Add a condition…" list, sorted into the groups of triggers.json ("Who is there", "Time of day, weather and body
// temperature"…).
function condGroupsOf(list) {
  const groups = S.info.conditionGroups || [];
  return groups.map(g => ({ name: g.name, label: g.label, items: list.filter(c => c.group === g.name) }))
    .concat([{ name: '', label: 'Other', items: list.filter(c => !groups.some(g => g.name === c.group)) }]).filter(g => g.items.length);
}
// ---- time of day and weather in words (CONTRACT.md 6c; the names come from triggers.json)
const PHASE_AT = { dawn: 'at dawn', day: 'during the day', dusk: 'at dusk', night: 'at night' };
const WEATHER_IS = { rainy: 'it rains', snowy: 'it snows', windy: 'it is windy', fog: 'there is fog', cloudy: 'it is cloudy', sunny: 'it is dry', storm: 'there is a storm' };
const WEATHER_TURNS = { rainy: 'rain', snowy: 'snow', windy: 'wind', fog: 'fog', cloudy: 'clouds', sunny: 'dry weather', storm: 'storm' };
const weatherLabel = (k) => S.info?.weatherKinds?.find(o => o.value === k)?.label || k;
const phaseLabel = (k) => S.info?.dayPhases?.find(o => o.value === k)?.label || k;
// a stage of the body temperature (CONTRACT.md 6d) by the name the page shows: "Frozen solid" … "On fire"
const tempLabel = (k) => S.info?.temperatureStages?.find(o => o.value === k)?.label || k;
const tempWords = (list) => orList(list.map(k => '“' + tempLabel(k).toLowerCase() + '”'));
// "07:05" from what someone types: "7:05", "705", "7" (hours only) or "24:00" (the end of the day); null when it is no time
function clockOf(text) {
  const m = /^\s*(\d{1,2})(?::?(\d{2}))?\s*$/.exec(text || '');
  if (!m) return null;
  const h = +m[1], mi = m[2] === undefined ? 0 : +m[2];
  if (mi > 59 || h > 24 || (h === 24 && mi)) return null;
  return String(h).padStart(2, '0') + ':' + String(mi).padStart(2, '0');
}
// "between 19:00 and 05:00 (past midnight)"; '' for the whole day
function timeWindowWords(w) {
  if (!w || !w.from || !w.to || w.from === w.to || (w.from === '00:00' && w.to === '24:00')) return '';
  const past = w.to !== '24:00' && w.to < w.from;
  return `between ${w.from} and ${w.to}` + (past ? ' (past midnight)' : '');
}
// the time of day, weather and body temperature part of "only if", in words: ["at night", "when it rains",
// "when the body temperature is “cold” or “freezing”"]
function timeWeatherParts(w) {
  const out = [];
  if (!w) return out;
  const tw = timeWindowWords(w.timeBetween);
  if (tw) out.push(tw);
  if (w.dayPhaseIs?.length) out.push(orList(w.dayPhaseIs.map(k => PHASE_AT[k] || k)));
  if (w.weatherIs?.length) out.push('when ' + orList(w.weatherIs.map(k => WEATHER_IS[k] || k)));
  if (w.weatherIsNot?.length) out.push('unless ' + orList(w.weatherIsNot.map(k => WEATHER_IS[k] || k)));
  if (w.temperatureIs?.length) out.push('when the body temperature is ' + tempWords(w.temperatureIs));
  if (w.temperatureIsNot?.length) out.push('unless the body temperature is ' + tempWords(w.temperatureIsNot));
  return out;
}
// the flag names offered while typing one: those your dialogues use most come first, then the game's own, by name
const knownFlags = computed(() => {
  const n = new Map();
  for (const c of S.convs) for (const f of [].concat(c.setFlags || [], c.clearFlags || [], c.when?.flagsSet || [], c.when?.flagsClear || [])) n.set(f, (n.get(f) || 0) + 1);
  // variables (web tool 0.7.0): changed or looked at anywhere, also inside lines and branches
  for (const [name, e] of Object.entries(CDBLogic.variableIndex(S.convs, S.rotations))) n.set(name, (n.get(name) || 0) + e.set.length + e.used.length);
  for (const f of S.game.memory?.flags || []) if (!n.has(f.name)) n.set(f.name, 0);
  for (const f of S.game.memory?.vars || []) if (!n.has(f.name)) n.set(f.name, 0);
  return [...n.keys()].sort((a, b) => n.get(b) - n.get(a) || (a < b ? -1 : a > b ? 1 : 0));
});
// What the plugin can do, as far as known: null while the game has never run with the plugin.
// the experimental part about cutscenes, switched off or on in the Settings (a Studio from before that does not know the switch)
const cutsOn = () => S.info?.settings?.cutscenes !== false;
const startOffered = (t, has) => t.kind !== 'in_cutscene' || cutsOn() || has;
const gameKnown = () => (S.game.state ? (S.game.supports || []) : null);
// Use the last game's capabilities, including the animal-specific starts.
const notInGame = (word) => !!word && (word.startsWith('trigger:interaction:') || word.startsWith('trigger:bounty_')) && !gameKnown()?.includes(word);
function trigNeedsOne(t) {
  const td = trigDefOf(t?.kind);
  return td ? td.needs.replace(/\{(\w+)\}/g, (m, f) => t[f] ?? '') : '';
}
function trigNeeds(c) {
  const trigs = CDBLogic.convTriggers(c);
  for (const t of trigs) {
    const w = trigNeedsOne(t);
    if (notInGame(w)) return w;
  }
  return trigNeedsOne(c?.trigger);
}
const trigLabel = (c) => {
  const lbl = trigDefOf(c.trigger.kind)?.label || c.trigger.kind;
  const n = c.extraTriggers?.length || 0;
  return n ? `${lbl} (+${n})` : lbl;
};
const andList = (a) => a.length <= 1 ? (a[0] || '') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1];
const orList = (a) => a.length <= 1 ? (a[0] || '') : a.slice(0, -1).join(', ') + ' or ' + a[a.length - 1];
const who = (a) => a.map(n => BRIDGE_NAMES[n] || n);
// a part of a quest (a mission or a step, picked in a quest field) in a sentence: “The Frostwarden” (part of “Lantern-lit Frost”)
function partWords(k) {
  const it = catItem('mission', k);
  return `“${catLabel('mission', k)}”` + (!it ? '' : it.step ? ` (a step of “${it.parentLabel || it.questLabel}”)` : it.questLabel ? ` (part of “${it.questLabel}”)` : '');
}
function storyWindowText(c) {
  if (!c) return '';
  const q = (k) => { const it = catItem('quest', k); return `“${catLabel('quest', k)}”` + (it && it.storyOrder ? ` (${it.chapterLabel.split(':')[0]}, story #${it.storyOrder})` : ''); };
  const done = (c.when.questsDone || []).map(q).concat((c.when.missionsDone || []).map(partWords));
  const notDone = (c.when.questsNotDone || []).map(q).concat((c.when.missionsNotDone || []).map(partWords));
  if (!done.length && !notDone.length) return 'Any time in the story.';
  let s = 'Plays';
  if (done.length) s += ' only after ' + andList(done) + (done.length > 1 ? ' are' : ' is') + ' finished';
  if (notDone.length) s += (done.length ? ', and' : ' only') + ' while ' + andList(notDone) + (notDone.length > 1 ? ' are' : ' is') + ' not finished yet';
  return s + '.';
}
// The start of a rule in words ("Now and then, anywhere: 10 to 20 minutes after it last played").
function trigPhrase(t, rotationId) {
  const td = trigDefOf(t.kind);
  if (t.kind === 'interval') return `Now and then, anywhere: again ${t.minMinutes} to ${t.maxMinutes} minutes after it last played`;
  if (t.kind === 'in_combat') return `Again and again during a fight, every ${t.minSeconds} to ${t.maxSeconds} seconds`;
  if (t.kind === 'idle') return `After ${t.afterMinutes} minutes of silence`;
  if (t.kind === 'rotation') return rotationId ? `When the rotation “${rotationById(rotationId)?.name || rotationId}” picks it` : 'When its rotation picks it (no rotation chosen yet)';
  if (t.kind === 'weather_change') return t.weather?.length ? 'When the weather turns to ' + orList(t.weather.map(k => WEATHER_TURNS[k] || k)) : 'When the weather changes';
  if (t.kind === 'day_phase') return t.phases?.length ? 'When ' + orList(t.phases.map(k => phaseLabel(k).toLowerCase())) + ' begins' : 'When a new part of the day begins';
  if (t.kind === 'temperature_change') return t.temperature?.length ? 'When the body temperature reaches ' + tempWords(t.temperature) : 'When the body temperature changes';
  if (t.kind === 'visione_memory') return (t.memories?.length ? 'After watching the Visione memory ' + orList(t.memories.map(k => `“${catLabel('memory', k)}”`)) : 'After watching any Visione memory') +
    (t.toTheEnd ? ' to the end' : '');
  if (t.kind === 'cutscene_ended') return 'Right after ' + cutsceneWords(t);
  if (t.kind === 'in_cutscene') return inCutsceneWords(t).replace(/^d/, 'D');
  if (t.kind === 'line_heard') { const s = heardPhrase(t); return s[0].toUpperCase() + s.slice(1); }
  if (t.kind === 'boss_defeated') return t.bosses?.length ? 'Right after defeating ' + orList(t.bosses.map(x => bossWords(x, false, true))) : 'After defeating a boss (none picked yet)';
  let s = td ? td.label : t.kind;
  const bits = [];
  for (const fd of td?.fields || []) {
    const v = t[fd.name];
    if (fd.type === 'keys' && v?.length) bits.push(orList(v.map(k => catLabel(fd.catalog, k))));
    else if (fd.type === 'areas' && v?.length) bits.push(orList(v.map(k => `“${areaName(k)}”`)));
    else if (fd.type === 'speakers' && v?.length) bits.push(orList(who(v)));
    else if (fd.type === 'choice') bits.push(fd.options.find(o => o.value === v)?.label || v);
    else if (fd.type === 'number' && v !== '' && v !== undefined && !['x', 'y', 'z'].includes(fd.name)) bits.push(`${fd.label.toLowerCase()} ${v}`);
  }
  if (bits.length) s += ' (' + bits.join(', ') + ')';
  return s;
}
// "the Visione memory just watched is “Sinkhole” or “The Missing Cow” (watched to the end)" (plugin 0.7.10, CONTRACT.md 6g)
function lastVisioneWords(w) {
  const ks = w?.lastVisioneIs || [], end = w?.lastVisioneToEnd === true;
  if (ks.length) return 'the Visione memory just watched is ' + orList(ks.map(k => `“${catLabel('memory', k)}”`)) + (end ? ' (watched to the end)' : '');
  return end ? 'the last Visione memory watched was seen to the end' : '';
}
// The "only if" part in words.
function onlyParts(w) {
  const only = [];
  if (!w) return only;
  if (w.present?.length) only.push(andList(who(w.present)) + (w.present.length > 1 ? ' are' : ' is') + ' there');
  if (w.absent?.length) only.push(orList(who(w.absent)) + ' is not there');
  if (w.playingAs?.length) only.push('playing as ' + orList(who(w.playingAs)));
  // quests and the parts of quests picked with them (triggers.json "parts") in one sentence each
  const questsAnd = (qk, mk) => (w[qk] || []).map(k => catLabel('quest', k)).concat((w[mk] || []).map(k => catLabel('mission', k)));
  const done = questsAnd('questsDone', 'missionsDone'), notDone = questsAnd('questsNotDone', 'missionsNotDone'), active = questsAnd('questsActive', 'missionsActive');
  if (done.length) only.push('after ' + andList(done));
  if (notDone.length) only.push('before ' + andList(notDone) + (notDone.length > 1 ? ' are' : ' is') + ' finished');
  if (active.length) only.push('while ' + andList(active) + (active.length > 1 ? ' are' : ' is') + ' in progress');
  for (const cd of S.info.conditions) {
    if (['present', 'absent', 'playingAs', 'questsDone', 'questsNotDone', 'questsActive', 'missionsDone', 'missionsNotDone', 'missionsActive'].includes(cd.name) || cd.group === 'time' || !condUsed({ when: w }, cd)) continue;
    if (cd.name === 'lastVisioneToEnd' && condUsed({ when: w }, condDefOf('lastVisioneIs') || { name: 'lastVisioneIs' })) continue;   // said with it
    if (cd.name === 'lastVisioneIs' || cd.name === 'lastVisioneToEnd') { only.push(lastVisioneWords(w)); continue; }
    const v = w[cd.name];
    if (cd.name === 'duringScenes') only.push('during ' + orList(v.length > 4 ? v.slice(0, 3).map(k => `“${catLabel('scene', k)}”`).concat([(v.length - 3) + ' other scenes']) : v.map(k => `“${catLabel('scene', k)}”`)));
    else if (cd.type === 'keys') only.push(cd.label.toLowerCase() + ': ' + andList(v.map(k => catLabel(cd.catalog, k))));
    else if (cd.type === 'bosses') only.push((cd.name === 'bossesNotBeaten' ? 'before beating ' : 'after beating ') + andList(v.map(x => bossWords(x, cd.name === 'bossesNotBeaten'))));
    else if (cd.type === 'areas') only.push(cd.label.toLowerCase() + ': ' + andList(v.map(k => `“${areaName(k)}”`)));
    else if (cd.type === 'flags') only.push(cd.label.toLowerCase() + ': ' + andList(v));
    else if (cd.name === 'bountyCarry') only.push((cd.options.find(o => o.value === v)?.label || v).toLowerCase() + ' within ' + (w.bountyMaxDistance ?? 10) + ' m');
    else if (cd.name === 'combat') only.push(v === 'fighting' ? 'a fight is on' : 'no fight is on');
    else if (cd.type === 'choice') only.push((cd.options.find(o => o.value === v)?.label || v).toLowerCase());
  }
  if (typeof condWords === 'function') {
    for (const v of w.vars || []) only.push(condWords(v));
    for (const p of w.played || []) only.push(playedWords(p));
  }
  return only;
}
// The rotations whose row keeps dialogue c's own conditions ("Only when…" on its row, or its whole pack's: ownWhen)
// (rotationsOf gives ids and names only: the members come from the rotation itself)
const ownWhenKeptIn = (c) => rotationsOf(c).filter(r => (rotationById(r.id)?.members || []).some(m => m.ownWhen && ((m.type === 'conversation' && m.id === c.id) || (m.type === 'pack' && m.id === c.pack))));
function ruleSummary(c) {
  if (!c || !S.info) return '';
  const rots = convRoles(c);
  if (rots.length) {
    // its part in each rotation (web tool 0.8.0, CONTRACT.md 6l): its own start decides it
    let s = rots.map(x => roleSentence(c, x)).join(' ');
    const keep = ownWhenKeptIn(c);
    const hasOwn = onlyParts(c.when).length || timeWeatherParts(c.when).length;
    if (keep.length) s += ` Its own conditions below count there too${keep.length < rots.length ? ' (in ' + andList(keep.map(r => '“' + r.name + '”')) + ')' : ''}.`;
    else if (hasOwn) s += ' Its own conditions below do not count there (its row in the rotation does not keep them).';
    // its chance and how often count in a rotation too (6l); its priority decides among the rotation's backups
    s += ' ' + repeatWords(c) + '.';
    if (rots.some(x => x.role === 'backup' || x.alsoBackup)) {
      const up = packRowRaises(c);
      s += ` Its priority${c.priority ? ' (' + c.priority + ')' : ''} counts in the rotation's rounds`
        + (up.length ? ` (${andList(up.map(x => 'raised to ' + x.prio + ' by the pack row in “' + x.name + '”'))})` : '') + '.';
    }
    return s + branchSummary(c);
  }
  const trigs = CDBLogic.convTriggers(c);
  let s = trigs.length > 1
    ? trigs.map((t, i) => i ? trigPhrase(t).replace(/^./, ch => ch.toLowerCase()) : trigPhrase(t, c.rotation)).join(' — or ')
    : trigPhrase(c.trigger, c.rotation);
  const w = c.when, only = onlyParts(w), tw = timeWeatherParts(w);
  if (only.length) s += ', only if ' + andList(only);
  if (tw.length) s += (only.length ? ', and only ' : ', only ') + andList(tw);
  return s + '. ' + repeatWords(c) + '.' + branchSummary(c);
}
// What a rotation does, in one sentence ("About every 8 to 15 minutes while no fight is on, one of these 12 lines plays; …").
function rotationSentence(r, members) {
  if (!r || !S.info) return '';
  const t = r.trigger || {};
  let when;
  if (t.kind === 'interval') when = `About every ${t.minMinutes} to ${t.maxMinutes} minutes`;
  else if (t.kind === 'idle') when = `Each time nobody has said anything for ${t.afterMinutes} minutes`;
  else if (t.kind === 'in_combat') when = `Again and again during a fight, every ${t.minSeconds} to ${t.maxSeconds} seconds`;
  else if (['weather_change', 'day_phase', 'temperature_change'].includes(t.kind)) when = 'Each time ' + trigPhrase(t).replace(/^When /, '');
  else when = 'Each time this happens: ' + trigPhrase(t).replace(/^./, ch => ch.toLowerCase());
  const only = onlyParts(r.when), tw = timeWeatherParts(r.when);
  // "now and then" and "after a quiet while" never start during a fight: say so once, not twice
  if ((t.kind === 'interval' || t.kind === 'idle') && r.when?.combat !== 'fighting' && !only.includes('no fight is on')) only.unshift('no fight is on');
  let s = when + (only.length ? ' while ' + andList(only) : '') + (tw.length ? (only.length ? ', ' : ' ') + andList(tw) : '');
  // web tool 0.8.0 (CONTRACT.md 6l): a dialogue with another kind of start plays at its own moment, not at this one; one
  // made for a particular moment of this start plays first then; the others are the backups the rotation picks from
  const all = members || [];
  const atOwn = all.filter(x => x.role === 'own').length, part = all.filter(x => x.role === 'particular').length;
  const picks = all.filter(x => x.role !== 'own' || x.alsoBackup);
  const n = picks.length;
  const nLines = picks.filter(x => x.key.startsWith('l:')).length;
  const what = n && picks.every(x => x.oneLine) ? (n === 1 ? 'line' : 'lines')
    : nLines && nLines < n ? 'dialogues and lines' : (n === 1 ? 'dialogue' : 'dialogues');
  const ownText = atOwn ? ` ${atOwn === 1 ? '1 dialogue' : atOwn + ' dialogues'} in it ${atOwn === 1 ? 'has' : 'have'} another kind of start and ${atOwn === 1 ? 'plays' : 'play'} at ${atOwn === 1 ? 'its' : 'their'} own moment, with this rotation’s conditions and switch.` : '';
  if (!all.length) return s + ', one of the things in it plays. There is nothing in it yet: put dialogues, lines or a whole pack in below.';
  if (!n) return s + ', nothing in it plays: everything in it plays at its own moment.' + ownText;
  s += `, one of ${n === 1 ? 'its 1 ' + what : 'these ' + n + ' ' + what} plays`;
  if (r.chancePercent < 100) s += ` (with a ${r.chancePercent}% chance each time)`;
  // every order goes by rounds (plugin 0.7.11), so "random" says the same as "shuffle"
  s += part ? `: first a dialogue made for that particular moment, if one of the ${part} made for one fits; otherwise one of the backups, `
    + (r.order === 'in_order' ? 'in the order listed below' : 'picked at random, each getting a turn before any repeats')
    : r.order === 'in_order' ? '; they take turns in the order listed below, then start again from the top'
      : '; which one is picked at random, and each gets a turn before any repeats';
  if (r.cooldownMinutes) s += `, and at least ${r.cooldownMinutes} minute${r.cooldownMinutes === 1 ? '' : 's'} pass${r.cooldownMinutes === 1 ? 'es' : ''} between two of them`;
  // web tool 0.8.2 (CONTRACT.md 6m): the default, another one right away, is what it always did and needs no words
  const waits = r.ifPickCannotPlay === 'wait';
  if (waits) s += '; if the one it lands on can’t play, nothing plays until the next time';
  s += '.' + ownText;
  // members with their own "Only when…" (the page's copy of a rotation has no members: look them up)
  const own = ((r.members || rotationById(r.id)?.members) || []).filter(m => (m.when && Object.keys(m.when).length) || m.ownWhen).length;
  if (own) s += ' Some of what is in it has conditions of its own (“Only when…” below) and ' + (waits ? 'does not play' : 'is passed over') + ' while they don\'t hold.';
  // priorities (plugin 0.7.11): in each round the highest that can play go first, then the others have their turns
  if (new Set(all.filter(x => x.role === 'backup' || x.alsoBackup).map(x => x.prio || 0)).size > 1) s += ' Some have a higher priority: in each round the highest-priority ones that can play go first, and once they have had their turn the others take theirs before a new round starts.';
  if (!r.enabled) s = 'Switched off, so nothing plays from it. When switched on: ' + s.replace(/^./, ch => ch.toLowerCase());
  return s;
}
// ------------------------------------------------------------------ components
// Where a line is used, in words, with links to each place; or that it is not used yet (a line never plays alone).
const LineUse = {
  props: { line: Object },
  setup(p) {
    const u = computed(() => lineUse(p.line));
    const links = computed(() => [].concat(
      u.value.conversations.map(c => ({ key: 'c' + c.id, conv: true, id: c.id, name: c.name })),
      u.value.rotations.map(r => ({ key: 'r' + r.id, id: r.id, name: r.name })),
      u.value.viaPack.map(r => ({ key: 'p' + r.id, id: r.id, name: r.name, via: packName(p.line.pack) }))));
    const open = (x) => (x.conv ? openConversation(x.id) : openRotationTab(x.id));
    return { u, links, open, useText };
  },
  template: `<div class="lineuse" :class="{unused: !u.used}">
    <template v-if="u.used"><span class="lu-lead">Used {{ useText(u) }}:</span>
      <a v-for="x in links.slice(0, 6)" :key="x.key" href="#" @click.prevent="open(x)" :title="(x.conv ? 'Open the dialogue “' : 'Open the rotation “') + x.name + '”' + (x.via ? ': it is in there through the whole pack “' + x.via + '”; to take it out, take that pack out of the rotation or move the line to another pack' : '')"><Icon :name="x.conv ? 'chat' : 'rotate'" /><span class="ellip">{{ x.name }}</span><span class="faint" v-if="x.via">(through the whole pack “{{ x.via }}”)</span></a>
      <span class="faint" v-if="links.length > 6">and {{ links.length - 6 }} more</span>
    </template>
    <span v-else><b>Not used yet</b> — a line plays only inside a dialogue or a rotation.</span>
  </div>`,
};

// A custom line's words, changed right where they are shown (web tool 0.4.0): a dialogue's lines (also inside branches),
// a rotation's rows, the Lines tab's panel. The pencil turns the words into a field; Enter or leaving the field saves,
// Shift+Enter starts a new row (a caption may have several), Esc puts them back. It does exactly what the Packs tab's caption box does: the caption in the line's own caption language,
// through the same call (PUT /api/recordings/<id>), so the captions in other languages stay as they are (Translate fills
// the ones marked "translated automatically" again), audio tags go to its voice only, and its voice stays as it is. The
// game's own lines, and the lines of a pack that cannot be changed, show only their words.
async function saveRecCaption(rec, text) {
  const d = await api('PUT', `/api/recordings/${rec.id}`, { captions: { [rec.captionLanguage]: text } });
  const i = S.recordings.findIndex(r => r.id === d.id);
  if (i >= 0) S.recordings[i] = d; else S.recordings.push(d);
  S.recVersion++;          // the Packs tab shows it too
  return d;
}
const LineText = {
  // also: where else the line is said (names): changing its words changes them there too, so the field says it and offers
  // a new line in its place ('rewrite', with the words typed)
  props: { rec: Object, ro: Boolean, empty: { type: String, default: '' }, fallback: { type: String, default: '' }, also: { type: Array, default: () => [] } },
  emits: ['saved', 'rewrite'],
  setup(p, { emit }) {
    const ed = reactive({ on: false, value: '', saving: false });
    const inputEl = ref(null);
    const key = 'lt' + Math.random().toString(36).slice(2);
    const canEdit = computed(() => !!p.rec && !p.rec.readOnly && !p.ro);
    const text = computed(() => (p.rec ? recCaption(p.rec) : p.fallback));
    const own = () => (p.rec?.captions?.[p.rec.captionLanguage] || '');
    function start() {
      if (!canEdit.value) return;
      ed.value = own(); ed.on = true; S.lineEditing = key;
      nextTick(() => { inputEl.value?.focus(); inputEl.value?.select(); });
    }
    function stop() { ed.on = false; if (S.lineEditing === key) S.lineEditing = ''; }
    async function save() {
      if (!ed.on || ed.saving) return;
      if (ed.value.trim() === own().trim()) { stop(); return; }
      ed.saving = true;
      try { const d = await saveRecCaption(p.rec, ed.value); stop(); toast('Saved.'); emit('saved', d); }
      catch (e) { toast(e.message, true); nextTick(() => inputEl.value?.focus()); }
      finally { ed.saving = false; }
    }
    const alsoText = computed(() => andList(p.also.slice(0, 2).map(n => '“' + n + '”').concat(p.also.length > 2 ? [p.also.length - 2 + ' more'] : [])));
    function rewrite() { const w = ed.value.trim(); stop(); emit('rewrite', w === own().trim() ? '' : w); }
    onBeforeUnmount(stop);
    return { ed, inputEl, canEdit, text, start, save, stop, alsoText, rewrite };
  },
  template: `<div class="ltext" :class="{editing: ed.on}">
    <template v-if="ed.on"><textarea ref="inputEl" class="ltext-in" v-model="ed.value" maxlength="1000" :readonly="ed.saving" :rows="Math.min(8, ed.value.split('\\n').length)"
      aria-label="What this line says" title="Enter saves, Shift+Enter starts a new row, Esc puts the words back" placeholder="What is said in this line"
      @keydown.enter.exact.prevent.stop="save" @keydown.enter.shift.stop @keydown.esc.prevent.stop="stop" @blur="save" @click.stop @mousedown.stop @dblclick.stop></textarea>
    <div v-if="also.length" class="small ltext-also" @click.stop @mousedown.prevent.stop>Also said in {{ alsoText }}: the words change there too.
      <a href="#" @click.prevent.stop="rewrite">Write a new line here instead</a></div></template>
    <template v-else><span class="ltext-t">{{ text || empty }}</span><button v-if="canEdit" type="button" class="btn ghost icon sm ltext-edit"
      @click.stop="start" title="Change its words" aria-label="Change its words"><Icon name="pencil" /></button></template>
  </div>`,
};

// The "pick one" dialog: a conversation or a rotation to add a line to, or a new one (S.choose, see chooseRotation).
const ChooseDialog = {
  setup() {
    const q = ref(''), inputEl = ref(null);
    const shown = computed(() => {
      const w = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      return (S.choose?.items || []).filter(it => w.every(x => (it.name + ' ' + (it.sub || '')).toLowerCase().includes(x)));
    });
    const groups = computed(() => {
      const g = [];
      for (const it of shown.value) { let last = g[g.length - 1]; if (!last || last.name !== (it.group || '')) g.push(last = { name: it.group || '', items: [] }); last.items.push(it); }
      return g;
    });
    function pick(id) { const f = S.choose.onPick; S.choose = null; f(id); }
    onMounted(() => nextTick(() => (inputEl.value || document.querySelector('.choose-row'))?.focus()));
    return { S, q, inputEl, shown, groups, pick };
  },
  template: `<div class="scrim" @click="S.choose = null"></div>
  <div class="modal dialog choose" role="dialog" :aria-label="S.choose.title" @keydown.esc="S.choose = null">
    <header><b>{{ S.choose.title }}</b><span class="spacer"></span><button class="btn ghost icon" @click="S.choose = null" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body">
      <p class="small muted" v-if="S.choose.intro">{{ S.choose.intro }}</p>
      <div class="searchfield" v-if="S.choose.items.length > 6"><Icon name="search" /><input ref="inputEl" type="search" v-model="q" placeholder="Find by name…" aria-label="Find by name"></div>
      <div class="choose-list">
        <button v-if="S.choose.newLabel" class="choose-row new" @click="pick('__new')"><Icon name="plus" /><span class="choose-txt"><b class="ellip">{{ S.choose.newLabel }}</b><span class="small muted" v-if="S.choose.newSub">{{ S.choose.newSub }}</span></span></button>
        <template v-for="g in groups" :key="g.name">
          <div class="eyebrow choose-group" v-if="g.name">{{ g.name }}</div>
          <button v-for="it in g.items" :key="it.id" class="choose-row" @click="pick(it.id)" :title="it.name"><Icon :name="S.choose.icon || 'chat'" /><span class="choose-txt"><b class="ellip">{{ it.name }}</b><span class="small muted ellip" v-if="it.sub">{{ it.sub }}</span></span></button>
        </template>
        <div v-if="!shown.length" class="small muted choose-none">{{ S.choose.items.length ? 'Nothing matches.' : S.choose.none }}</div>
      </div>
    </div>
  </div>`,
};

const PlayButton = {
  props: { line: Object, small: Boolean, lang: String },
  setup(p) {
    // a recorded line of a pack ({custom: true, id: "rec_…"}) plays its own sound; a game line needs the game's audio
    const pid = computed(() => (p.line?.custom ? 'rec:' + p.line.id : p.line?.id));
    const on = computed(() => p.line && player.id === pid.value && !player.seq);
    const disabled = computed(() => !p.line || (p.line.custom ? !!p.line.noSound : !p.line.langs?.length));
    const title = computed(() => p.line?.custom ? (p.line.noSound ? 'No voice yet' : on.value ? 'Stop' : 'Listen') : (!p.line?.langs?.length ? 'No sound for this line' : (!on.value && !S.info?.audio?.ok ? 'Listen (needs the sound program: a click shows how to add it)' : (on.value ? 'Stop' : 'Listen'))));
    return { on, disabled, title, click: () => playLine(p.line, p.lang), ICON_PLAY, ICON_STOP, player };
  },
  template: `<button class="btn icon play" :class="{on, sm: small}" :disabled="disabled" :title="title" @click.stop="click" :aria-label="title">
    <span v-if="on && player.loading" class="spin"></span><Icon v-else :name="on ? 'stop' : 'play'" /></button>`,
};

const LineBrowser = {
  components: { PlayButton, ExpBadge },
  // canWrite (the line picker): it offers "Write a new line" with the words typed (web tool 0.4.0); the Lines tab always
  // does, for the dialogue named under "Add to"
  props: { pick: Boolean, canWrite: Boolean },
  emits: ['picked', 'write'],
  setup(props, { emit }) {
    const saved = props.pick ? {} : lsGet('cdb.filters', {});
    const f = reactive(Object.assign({ q: '', tier: '', voice: '', group: '', kind: '', scene: '', source: '', lang: '', hasText: '', sort: '' }, saved));
    const res = reactive({ items: [], total: 0, loading: false, error: '', done: false });
    const sel = ref(-1);
    const detail = ref(null);
    const searchEl = ref(null), listEl = ref(null);
    const speakerQ = ref('');
    const scenes = ref([]);
    let reqNo = 0, timer = null;
    const meta = computed(() => S.meta);
    const quickSpeakers = computed(() => (S.meta?.speakers || []).filter(s => s.group === 'main'));
    const speakerOptions = computed(() => {
      const q = speakerQ.value.toLowerCase();
      return (S.meta?.speakers || []).filter(s => !q || s.label.toLowerCase().includes(q) || s.voice.includes(q)).slice(0, 400);
    });
    const kindOptions = computed(() => {
      const ks = S.meta?.kinds || [];
      const main = S.meta?.speakers?.find(s => s.voice === f.voice)?.bridge;
      if (main && S.meta.mainKinds[main]) return S.meta.mainKinds[main];
      return ks.filter(k => k.key !== 0);
    });
    async function run(append) {
      const my = ++reqNo;
      res.loading = true; res.error = '';
      try {
        const d = await get('/api/lines?' + qs(Object.assign({}, f, { tier: f.tier || 'all', offset: append ? res.items.length : 0, limit: 100,
          baseGameOnly: baseOnly.value ? 1 : '' })));
        if (my !== reqNo) return;
        res.items = append ? res.items.concat(d.items) : d.items;
        res.total = d.total; res.done = res.items.length >= d.total;
        if (!append) { sel.value = res.items.length ? 0 : -1; if (listEl.value) listEl.value.scrollTop = 0; }
      } catch (e) { if (my === reqNo) { res.error = e.message; res.items = []; res.total = 0; } }
      finally { if (my === reqNo) res.loading = false; }
    }
    watch(() => Object.assign({}, f), () => {
      clearTimeout(timer); timer = setTimeout(() => run(false), 120);
      if (!props.pick) lsSet('cdb.filters', Object.assign({}, f, { q: '' }));
    });
    // "Base game only" (CONTRACT.md 6p): kept in the studio's settings, so it holds on every device that opens the studio
    // and in every line search (the Lines tab and each line picker)
    const baseOnly = computed(() => !!S.info?.settings?.baseGameOnly);
    watch(baseOnly, () => { clearTimeout(timer); timer = setTimeout(() => run(false), 0); });
    async function setBaseOnly(on) {
      const before = baseOnly.value;
      if (S.info?.settings) S.info.settings.baseGameOnly = !!on;          // at once; the studio keeps it
      try { const d = await api('PUT', '/api/settings', { baseGameOnly: !!on }); if (S.info) S.info.settings = d.settings; }
      catch (e) { if (S.info?.settings) S.info.settings.baseGameOnly = before; toast(e.message, true); }
    }
    watch(() => res.items[sel.value]?.id, async () => {
      const l = res.items[sel.value];
      if (!l) { detail.value = null; return; }
      detail.value = l;
      if (l.custom) return;   // a recorded line comes with everything already
      try { const d = await get('/api/lines/' + l.id); if (res.items[sel.value]?.id === d.id) detail.value = d; } catch (e) { /* keep the short form */ }
    });
    async function sceneSuggest(q) { try { scenes.value = (await get('/api/scenes?' + qs({ q: q || '' }))).items; } catch (e) { scenes.value = []; } }
    function onScroll(e) { const el = e.target; if (!res.done && !res.loading && el.scrollTop + el.clientHeight > el.scrollHeight - 400) run(true); }
    function move(d) {
      if (!res.items.length) return;
      sel.value = Math.max(0, Math.min(res.items.length - 1, sel.value + d));
      nextTick(() => { const el = listEl.value?.querySelector('.row.sel'); el?.scrollIntoView({ block: 'nearest' }); });
      if (sel.value > res.items.length - 10 && !res.done) run(true);
    }
    function add(line) { if (props.pick) emit('picked', line); else addLineToConversation(line); }
    // "Write a new line": the words typed in the search, said by the speaker picked in the filters (one of the three)
    const writes = computed(() => !props.pick || props.canWrite);
    const typed = computed(() => f.q.trim());
    function write() {
      if (!writes.value) return;
      const sp = (S.meta?.speakers || []).find(s => s.voice === f.voice)?.bridge;
      const w = { text: typed.value, speaker: MAIN.includes(sp) ? sp : '' };
      if (props.pick) { emit('write', w); return; }
      // the Lines tab: into the dialogue named under "Add to" (in its pack), or a new dialogue in "My lines"
      const c = writableConvs.value.find(x => x.id === targetConv.value);
      S.writeLine = { pack: c ? c.pack : S.defaultPack, conversation: c ? c.id : '', speaker: w.speaker || 'Kliff', caption: w.text,
        doneText: c ? `Wrote the line and added it to “${c.name}”. It goes to the game once it has a voice.` : 'Wrote the line and made a new dialogue with it. It goes to the game once it has a voice.',
        onDone: async (rec) => { await addRecordingToConversation({ id: rec.id, lineKey: rec.lineKey }, c ? c.id : '', true); } };
    }
    // the words of a custom line changed in the panel (LineText): the list shows them at once
    function wordsChanged(d) {
      for (const l of res.items.concat(detail.value ? [detail.value] : [])) {
        if (l.custom && l.id === d.id) { l.text = recCaption(d); l.captions = Object.assign({}, d.captions); }
      }
    }
    function onKey(e) {
      if (!props.pick && S.tab !== 'lines') return;
      if (S.gameOpen || (S.picker && !props.pick)) return;
      const t = e.target, typing = t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT';
      const inSearch = t === searchEl.value;
      if (e.key === '/' && !typing) { e.preventDefault(); searchEl.value?.focus(); searchEl.value?.select(); return; }
      if (typing && !inSearch) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (e.key === 'PageDown') { e.preventDefault(); move(10); }
      else if (e.key === 'PageUp') { e.preventDefault(); move(-10); }
      else if (e.key === 'Enter' && (e.shiftKey || props.pick) && res.items[sel.value]) { e.preventDefault(); add(res.items[sel.value]); }
      else if (e.key === 'Enter' && inSearch && props.pick && !res.items.length && !res.loading && typed.value && writes.value) { e.preventDefault(); write(); }
      else if (e.key === 'Enter' && res.items[sel.value]) { e.preventDefault(); playLine(res.items[sel.value]); }
      else if (e.key === 'Escape' && inSearch && f.q) { e.preventDefault(); f.q = ''; }
      else if (!typing && (e.key === 'a' || e.key === 'A') && res.items[sel.value]) { e.preventDefault(); add(res.items[sel.value]); }
      else if (!typing && e.key === ' ' && res.items[sel.value]) { e.preventDefault(); playLine(res.items[sel.value]); }
    }
    onMounted(() => { run(false); window.addEventListener('keydown', onKey); if (props.pick) nextTick(() => searchEl.value?.focus()); });
    onBeforeUnmount(() => window.removeEventListener('keydown', onKey));
    function reset() { Object.assign(f, { q: '', tier: '', voice: '', group: '', kind: '', scene: '', source: '', lang: '', hasText: '', sort: '' }); speakerQ.value = ''; }
    function setSpeaker(v) { f.voice = f.voice === v ? '' : v; f.group = ''; }
    const kindName = (k) => k.key ? k.label : (k.list ? 'In list ' + k.list : '');
    // only conversations of your own packs can take a new line (the CDBanter pack is read only)
    const writableConvs = computed(() => S.convs.filter(c => !c.readOnly));
    const targetConv = computed({ get: () => (writableConvs.value.some(c => c.id === S.activeConv) ? S.activeConv : ''), set: (v) => { S.activeConv = v; lsSet('cdb.conv', v); } });
    function sayLine(l) {
      const extra = l.custom ? { voice: l.voice, soundFormat: 1 } : {};
      sendToGame('say_line', Object.assign({ speaker: l.bridge, lineKey: l.key }, extra), `${BRIDGE_NAMES[l.bridge]}: “${l.text || l.key}”`);
    }
    // where the picked line is used, and the three ways to make it play (a line never plays on its own)
    const ref_ = computed(() => (detail.value ? lineRefOfItem(detail.value) : null));
    const useOf = (l) => lineUse(lineRefOfItem(l));
    const toRotation = (l) => chooseRotationFor(lineRefOfItem(l));
    const asRemark = (l) => remarkOf(lineRefOfItem(l));
    function sayKind(l, k) { sendToGame('say_kind', { speaker: l.bridge, kindKey: k.key }, `${BRIDGE_NAMES[l.bridge]}: a random “${k.label}” line`); }
    const filtered = computed(() => ['tier', 'voice', 'group', 'kind', 'scene', 'source', 'lang', 'hasText'].some(k => f[k]));
    const SOURCES = [{ v: '', label: 'All' }, { v: 'game', label: 'Game' }, { v: 'cdbanter', label: 'Original' }, { v: 'yours', label: 'Yours' }];
    const showFilters = ref(false); // narrow windows: the filters open over the list
    return { S, f, res, sel, detail, searchEl, listEl, meta, quickSpeakers, speakerOptions, speakerQ, kindOptions, scenes, run, onScroll, add,
      reset, setSpeaker, kindName, secs, copy, targetConv, writableConvs, BRIDGE_NAMES, sceneSuggest, sayLine, sayKind, supports, langName, textLangName, filtered, playLine, showFilters,
      SOURCES, openPack, ref_, useOf, useText, toRotation, asRemark, writes, typed, write, wordsChanged, recById: (id) => S.recordings.find(r => r.id === id),
      baseOnly, setBaseOnly, isExpansion, EXP_TIP };
  },
  template: `
  <div class="browser" :class="{pick, 'show-detail': detail && !pick}">
    <aside class="filters" :class="{open: showFilters}" aria-label="Filters">
      <div>
        <h4>Source</h4>
        <div class="quick src" role="group" aria-label="Source">
          <button v-for="o in SOURCES" :key="o.v" :class="{on: f.tier === o.v}" :aria-pressed="f.tier === o.v" @click="f.tier = o.v">{{ o.label }}</button>
        </div>
        <div class="hint" style="margin-top:6px">Game: the game's own voice lines. Original: the custom lines of the Crimson Dialogue Original Pack. Yours: your own custom lines. Custom lines are marked “Custom”.</div>
      </div>
      <div>
        <h4>Speaker</h4>
        <div class="quick">
          <button :class="{on: !f.voice && !f.group}" @click="f.voice=''; f.group=''">Everyone</button>
          <button v-for="s in quickSpeakers" :key="s.voice" :class="{on: f.voice===s.voice}" @click="setSpeaker(s.voice)">{{ s.label }}</button>
          <button :class="{on: f.group==='main'}" @click="f.group = f.group==='main' ? '' : 'main'; f.voice=''">All three</button>
        </div>
        <div class="stack">
          <input type="search" v-model="speakerQ" placeholder="Find another speaker…">
          <select v-model="f.voice" @change="f.group=''" size="1">
            <option value="">Any speaker</option>
            <option v-for="s in speakerOptions" :key="s.voice" :value="s.voice">{{ s.label }} ({{ s.lines }})</option>
          </select>
          <select v-model="f.group" @change="f.voice=''">
            <option value="">Any type of speaker</option>
            <option value="main">The three playable characters</option>
            <option value="named">Named characters</option>
            <option value="people">Unnamed people (citizens, soldiers…)</option>
            <option value="other">Animals and others</option>
          </select>
        </div>
      </div>
      <div>
        <h4>Kind of line</h4>
        <select v-model="f.kind">
          <option value="">Any kind</option>
          <option v-for="k in kindOptions" :key="k.key" :value="String(k.key)">{{ k.label }} ({{ k.lines }})</option>
        </select>
        <div class="hint" style="margin-top:6px">Only everyday remarks have a kind (greetings, fight shouts, replies…).</div>
      </div>
      <div>
        <h4>Where it comes from</h4>
        <select v-model="f.source">
          <option value="">Anywhere</option>
          <option v-for="c in meta?.categories || []" :key="c.source" :value="c.source">{{ c.label }} ({{ c.lines }})</option>
          <option value="custom">Custom lines of the packs</option>
        </select>
      </div>
      <div>
        <h4>Scene or list</h4>
        <input type="search" v-model.lazy="f.scene" list="scene-list" @input="sceneSuggest($event.target.value)" @focus="sceneSuggest(f.scene)" placeholder="Type, then pick from the list">
        <datalist id="scene-list"><option v-for="s in scenes" :key="s.scene" :value="s.scene">{{ s.lines }} lines</option></datalist>
      </div>
      <div>
        <h4>Sound and subtitle</h4>
        <select v-model="f.lang">
          <option value="">Any language</option>
          <option v-for="(name, code) in S.info?.database?.stats?.voiceLanguages || {}" :key="code" :value="code">Has {{ name }} audio</option>
        </select>
        <select v-model="f.hasText" style="margin-top:6px" aria-label="Subtitle">
          <option value="">With or without subtitle</option>
          <option value="1">Only with subtitle</option>
          <option value="0">Only without subtitle</option>
        </select>
      </div>
      <div>
        <h4>Order</h4>
        <select v-model="f.sort">
          <option value="">Best match first</option>
          <option value="speaker">By speaker</option>
          <option value="scene">By scene</option>
          <option value="shortest">Shortest first</option>
          <option value="longest">Longest first</option>
        </select>
      </div>
      <button class="btn" @click="reset" :disabled="!filtered && !f.q">Clear all filters</button>
      <div class="keys" v-if="!pick"><div><kbd>/</kbd> search</div><div><kbd>↑</kbd> <kbd>↓</kbd> move</div><div><kbd>Enter</kbd> listen</div><div><kbd>Shift</kbd>+<kbd>Enter</kbd> or <kbd>A</kbd> add to dialogue</div></div>
      <div class="keys" v-else><div><kbd>↑</kbd> <kbd>↓</kbd> move</div><div><kbd>Enter</kbd> pick</div><div><kbd>Space</kbd> listen (outside the search box)</div></div>
    </aside>
    <section class="results">
      <div class="searchbar">
        <button class="btn filters-toggle" :class="{on: showFilters || filtered}" @click="showFilters = !showFilters" :aria-expanded="showFilters"><Icon name="lines" />Filters</button>
        <div class="q">
          <Icon name="search" />
          <input ref="searchEl" type="search" v-model="f.q" placeholder="Search what they say, who says it, or an id…" aria-label="Search lines">
        </div>
        <span class="count">{{ res.loading && !res.items.length ? 'Searching…' : res.total.toLocaleString() + ' lines' }}</span>
        <label class="check basegame" title="Hide the lines that are only in the Charting the Unknown expansion: players who don't own it won't hear them. Kept for every device that opens the studio."><input type="checkbox" class="switch" :checked="baseOnly" @change="setBaseOnly($event.target.checked)" aria-label="Base game only"> Base game only</label>
        <button class="btn ghost sm writenew-q" v-if="writes" @click="write" :title="pick ? 'A new custom line, written now; it goes where you are adding the line' : 'A new custom line, written now, added to the dialogue named under “Add to”'"><Icon name="pencil" />Write a new line</button>
        <label class="addto" v-if="!pick">
          <span>Add to</span>
          <select v-model="targetConv" :title="S.convs.find(c => c.id === targetConv)?.name || 'A new dialogue'">
            <option value="">A new dialogue</option>
            <option v-for="c in writableConvs" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
        </label>
        <p class="pagedef" v-if="!pick">A <b>line</b> <Help k="line" /> is one sentence one character says: a <b>game line</b>, or a <b>custom line</b> from a pack (marked “Custom”). A line plays only inside a dialogue or a rotation.</p>
      </div>
      <div class="list" ref="listEl" @scroll="onScroll" @click="showFilters = false">
        <div v-if="res.error" class="empty">{{ res.error }}</div>
        <div v-else-if="!res.loading && !res.items.length" class="empty">No lines match. Try fewer words or clear a filter.
          <span v-if="baseOnly" class="basegame-off">“Base game only” is on, so lines only in the expansion are hidden. <a href="#" @click.prevent="setBaseOnly(false)">Show them too</a></span>
          <button v-if="writes && typed" class="writenew" @click="write" :title="pick ? 'Write it as a new custom line; it goes where you are adding the line' : 'Write it as a new custom line, added to the dialogue named under “Add to”'"><Icon name="pencil" /><span class="ellip">Write a new line: “{{ typed }}”</span></button></div>
        <div v-else-if="res.loading && !res.items.length" class="loading" style="height:auto; padding:56px 0">Searching…</div>
        <div v-for="(l, i) in res.items" :key="l.id" class="row" :class="{sel: i===sel, custom: l.custom, off: l.custom && l.packOn === false}" @click="sel=i" @dblclick="add(l)">
          <PlayButton :line="l" small />
          <div class="who" :title="l.speaker + ' · ' + l.category"><b>{{ l.speaker }}</b><small>{{ l.category }}</small></div>
          <div class="txt">
            <div class="who-inline"><b>{{ l.speaker }}</b><span>{{ l.category }}</span></div>
            <div class="t" :class="{none: !l.text}" :title="l.text || null">{{ l.text || 'No subtitle found for this line' }}</div>
            <div class="meta" v-if="l.custom">
              <span class="chip custom" title="A custom line of a pack, not one of the game's own">Custom</span>
              <span class="tag" :title="'Pack: ' + l.packName + (l.packOn === false ? ' (switched off)' : '')">{{ l.packName }}</span>
              <span class="small faint" v-if="l.packOn === false">pack switched off</span>
              <span class="small use" :class="useOf(l).used ? 'faint' : 'warn-text'">{{ useOf(l).used ? 'used ' + useText(useOf(l)) : 'not used yet' }}</span>
            </div>
            <div class="meta" v-else>
              <ExpBadge v-if="isExpansion(l)" />
              <span v-for="k in l.kinds" :key="k.key + k.list" class="chip kind" :title="k.list">{{ kindName(k) }}</span>
              <span class="chip" v-if="!l.kinds.length" :title="'Scene: ' + l.scene">{{ l.scene }}</span>
              <span class="small faint use" v-if="!pick && useOf(l).used">used {{ useText(useOf(l)) }}</span>
            </div>
          </div>
          <div class="end">
            <span class="dur">{{ l.durMs ? secs(l.durMs) : '' }}</span>
            <button class="btn sm" @click.stop="add(l)" :title="pick ? 'Use this line' : 'Add to dialogue'"><Icon name="plus" v-if="!pick" />{{ pick ? 'Use' : 'Add' }}</button>
          </div>
        </div>
        <div class="more" v-if="res.items.length && !res.done">{{ res.loading ? 'Loading more…' : 'Scroll for more' }}</div>
      </div>
    </section>
    <aside class="detail" v-if="!pick">
      <template v-if="detail && detail.custom">
        <div class="detail-head">
          <PlayButton :line="detail" />
          <div style="min-width:0"><div class="who-name">{{ detail.speaker }}</div><div class="small muted"><span class="chip custom">Custom</span> {{ detail.category }} · {{ detail.packName }}</div></div>
        </div>
        <LineText class="big" :class="{none: !detail.text}" :rec="recById(detail.id)" :fallback="detail.text" empty="No caption written for this line." @saved="wordsChanged" />
        <div class="row-actions">
          <button class="btn primary" @click="add(detail)" :title="'Add it to the dialogue named under “Add to”'"><Icon name="plus" />Add to dialogue</button>
          <button class="btn" @click="toRotation(detail)"><Icon name="rotate" />Add to a rotation…</button>
          <button class="btn" @click="asRemark(detail)" title="A dialogue with just this line, in its pack; then pick when it plays"><Icon name="chat" />Make it a dialogue of its own</button>
        </div>
        <LineUse :line="ref_" />
        <div class="row-actions"><button class="btn sm" @click="openPack(detail.pack, detail.id)"><Icon name="folder" />Open its pack “{{ detail.packName }}”</button></div>
        <div>
          <h4>In the game</h4>
          <div class="row-actions">
            <button class="btn sm" :disabled="!supports('say_line') || detail.packOn === false" :title="!S.game.connected ? 'Start the game with Crimson Dialogue to use this' : (detail.packOn === false ? 'Its pack is switched off' : 'Say it in the running game')" @click="sayLine(detail)"><Icon name="game" />Say this line in game</button>
          </div>
        </div>
        <div v-if="Object.keys(detail.captions || {}).length">
          <h4>Captions</h4>
          <div class="kv"><template v-for="(t, c) in detail.captions" :key="c"><span>{{ textLangName(c) }}</span><span :dir="c==='ara' ? 'rtl' : null">{{ t }}</span></template></div>
        </div>
        <div class="kv">
          <span>Name</span><span>{{ detail.name }}</span>
          <span>Length</span><span>{{ secs(detail.durMs) }}</span>
          <span>Pack</span><span>{{ detail.packName }}<span class="faint">{{ detail.packOn === false ? ' (switched off)' : '' }}</span></span>
          <span>Line id</span><span class="id" @click="copy(detail.key)">{{ detail.key }}</span>
        </div>
      </template>
      <template v-else-if="detail">
        <div class="detail-head">
          <PlayButton :line="detail" />
          <div style="min-width:0"><div class="who-name">{{ detail.speaker }}</div><div class="small muted">{{ detail.category }} <ExpBadge v-if="isExpansion(detail)" /></div></div>
        </div>
        <div class="big" :class="{none: !detail.text}">{{ detail.text || 'No subtitle was found for this line. It may be a cut line.' }}</div>
        <div class="note expnote" v-if="isExpansion(detail)">{{ EXP_TIP }}</div>
        <div class="row-actions">
          <button class="btn primary" @click="add(detail)" :title="'Add it to the dialogue named under “Add to”'"><Icon name="plus" />Add to dialogue</button>
          <button class="btn" @click="toRotation(detail)"><Icon name="rotate" />Add to a rotation…</button>
          <button class="btn" @click="asRemark(detail)" title="A dialogue with just this line, in “My lines”; then pick when it plays"><Icon name="chat" />Make it a dialogue of its own</button>
          <button class="btn ghost" @click="copy(detail.key)"><Icon name="copy" />Copy id</button>
        </div>
        <LineUse :line="ref_" />
        <div v-if="detail.bridge">
          <h4>In the game</h4>
          <div class="row-actions">
            <button class="btn sm" :disabled="!supports('say_line')" :title="S.game.connected ? 'Say it in the running game' : 'Start the game with Crimson Dialogue to use this'" @click="sayLine(detail)"><Icon name="game" />Say this line in game</button>
            <button v-for="k in detail.kinds.filter(k=>k.key)" :key="k.key" class="btn sm" :disabled="!supports('say_kind')" @click="sayKind(detail, k)">Say a random “{{ k.label }}”</button>
          </div>
        </div>
        <div>
          <h4>Spoken in</h4>
          <div class="langs">
            <span v-for="c in detail.langs" :key="c">
              <PlayButton :line="detail" :lang="c" small />{{ langName(c) }}
            </span>
          </div>
        </div>
        <div class="kv">
          <span>Length</span><span>{{ secs(detail.durMs) }}</span>
          <template v-for="k in detail.kinds" :key="k.key + k.list"><span>Kind</span><span>{{ k.key ? k.label : 'No kind' }} <span class="id" :title="'Copy'" @click="copy(k.name || String(k.key))">{{ k.name }} {{ k.key || '' }}</span><br><span class="small muted">list </span><span class="id" @click="copy(k.list)">{{ k.list }}</span></span></template>
          <span>Scene</span><span class="id" @click="copy(detail.scene)">{{ detail.scene }}</span>
          <span>Line id</span><span class="id" @click="copy(detail.key)">{{ detail.key }}</span>
          <span>Voice id</span><span class="id" @click="copy(detail.voice)">{{ detail.voice || '(none)' }}</span>
        </div>
        <div v-if="detail.texts && Object.keys(detail.texts).length > 1">
          <h4>Other languages</h4>
          <div class="kv"><template v-for="(t, c) in detail.texts" :key="c"><template v-if="c !== 'eng'"><span>{{ textLangName(c) }}</span><span :dir="c==='ara' ? 'rtl' : null">{{ t }}</span></template></template></div>
        </div>
        <div v-if="detail.sameText && detail.sameText.length">
          <h4>Same line, other speakers ({{ detail.sameText.length }})</h4>
          <div class="small muted">{{ detail.sameText.map(x => x.speaker).join(', ') }}</div>
        </div>
      </template>
      <div v-else class="empty">Pick a line to see everything about it.</div>
    </aside>
  </div>`,
};

// ------------------------------------------------------------------ rule editing: small parts
const SpeakerChecks = {
  props: { modelValue: Array },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    function toggle(n) { const v = new Set(p.modelValue || []); v.has(n) ? v.delete(n) : v.add(n); emit('update:modelValue', MAIN.filter(x => v.has(x))); }
    return { MAIN, BRIDGE_NAMES, toggle };
  },
  template: `<span class="row-actions"><label class="check" v-for="n in MAIN" :key="n"><input type="checkbox" :checked="(modelValue||[]).includes(n)" @change="toggle(n)"> {{ BRIDGE_NAMES[n] }}</label></span>`,
};

// ------------------------------------------------------------------ what one catalogue entry is about (web tool 0.6.9)
// The pickers' details panel (beside the open list, below it when narrow), a picked chip's "What's said" / "About", and
// the memories' text in the dialogue editor. Answers of /api/catalog/details are kept (the most recent 150).
const CAT_DETAILS = new Map();
function catDetails(type, key) {
  const k = type + ':' + key;
  let pr = CAT_DETAILS.get(k);
  if (pr) { CAT_DETAILS.delete(k); CAT_DETAILS.set(k, pr); return pr; }
  pr = get('/api/catalog/details?' + qs({ type, key })).catch(e => { CAT_DETAILS.delete(k); throw e; });
  CAT_DETAILS.set(k, pr);
  while (CAT_DETAILS.size > 150) CAT_DETAILS.delete(CAT_DETAILS.keys().next().value);
  return pr;
}
// who says a line of a memory: the three playable characters keep their colour mark; a line all three have a voice for is
// said by whoever is played
const SAID_WHO = { Kliff: 'Kliff', Oongka: 'Oongka', Damiane: 'Damian' };
const saidWho = (x) => (x.player ? 'controlled' : SAID_WHO[x.who] || null);
// the words typed in a search, marked in a line found by them: [{t, hit}]
function markWords(text, q) {
  const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (!words.length) return [{ t: text, hit: false }];
  return String(text).split(new RegExp('(' + words.join('|') + ')', 'ig')).filter(Boolean).map(t => ({ t, hit: words.some(w => new RegExp('^' + w + '$', 'i').test(t)) }));
}

// What is said in a memory, set like a script: the name only where the speaker changes.
const SaidList = {
  props: { said: Array },
  setup() { return { saidWho }; },
  template: `<ol class="said">
    <li v-for="(x, i) in said" :key="i" :class="{turn: !i || said[i-1].who !== x.who, main: !!saidWho(x)}" :data-who="saidWho(x)">
      <span class="said-who" :title="x.player ? 'Said by the character you play' : null">{{ x.who || 'Someone' }}</span>
      <span class="said-text">{{ x.text }}</span>
    </li>
  </ol>`,
};

const CI_COUNT = { quest: ['quest', 'quests'], mission: ['mission or step', 'missions and steps'], knowledge: ['knowledge entry', 'knowledge entries'],
  region: ['place', 'places'], memory: ['memory', 'memories'], boss: ['boss', 'bosses'], scene: ['scene', 'scenes'], cutscene: ['cutscene', 'cutscenes'] };
// what each kind of scene means for a dialogue bound to it (the note in its details)
const SCENE_NOTES = {
  cutscene: 'It is a cutscene: nothing of yours starts while it plays, except a dialogue made for it (“During a cutscene”). One bound to it comes right after, for half a minute.',
  both: 'Your dialogues are heard in the part you play. While the cutscene plays nothing starts, except a dialogue made for it (“During a cutscene”).',
  after: 'With “When a cutscene ends”, your dialogue starts once it is over, watched or skipped.',
};
// One entry, by type: a memory's text (who says what), a quest's description and missions with their steps, a mission's
// quest, what to do and the steps around it, a knowledge entry's text, a place on the small map (placepreview.js), a
// boss's region and the step that counts, a scene of the game: which quest and step it belongs to, who is in it, where, what is said;
// a cutscene: the same, with only its own lines.
const CatInfo = {
  components: { SaidList },
  // during: shown for a dialogue heard while it plays, so without the note about what comes after it
  props: { type: String, k: null, head: { type: Boolean, default: true }, during: Boolean },
  setup(p) {
    const st = reactive({ d: null, err: '', busy: false });
    let no = 0, tm = null;
    watch(() => [p.type, p.k], () => {
      clearTimeout(tm);
      const my = ++no;
      if (p.k == null || p.k === '') { st.d = null; st.err = ''; st.busy = false; return; }
      // a kept answer shows at once; others after a short pause, so moving over a long list does not ask for every row
      tm = setTimeout(async () => {
        st.busy = true;
        try { const d = await catDetails(p.type, p.k); if (my === no) { st.d = d; st.err = ''; } }
        catch (e) { if (my === no) { st.d = null; st.err = e.message; } }
        finally { if (my === no) st.busy = false; }
      }, CAT_DETAILS.has(p.type + ':' + p.k) ? 0 : 90);
    }, { immediate: true });
    onBeforeUnmount(() => clearTimeout(tm));
    const d = computed(() => st.d);
    const it = computed(() => st.d?.item || {});
    const stale = computed(() => !!st.d && String(st.d.key) !== String(p.k));
    const sub = computed(() => {
      const x = it.value, t = st.d?.type;
      if (t === 'quest') return [x.chapterLabel, x.storyOrder ? 'story #' + x.storyOrder : '', x.chapterLabel ? '' : x.tellApart].filter(Boolean).join(' · ');
      if (t === 'mission') return x.step ? (x.stepIndex != null ? 'Step ' + (x.stepIndex + 1) : 'A step') + (d.value.parent ? ' of “' + d.value.parent.label + '”' : '') : 'Mission';
      if (t === 'memory') return (x.group || '').replace(/^Memory Fragments > /, '');
      if (t === 'knowledge') return x.group || '';
      if (t === 'region') return x.kind + (x.town ? ' (town)' : '') + (d.value.partOf ? ' in ' + d.value.partOf : '');
      if (t === 'scene') return [x.kindLabel, x.place].filter(Boolean).join(' · ');
      if (t === 'cutscene') return [x.which, x.place].filter(Boolean).join(' · ');
      if (t === 'boss') return [x.kindLabel + (x.dlc ? ' (DLC)' : ''), x.region].filter(Boolean).join(' · ');
      return x.detail || '';
    });
    const questWords = (qi) => qi ? [qi.kind === 'main' ? '' : qi.kindLabel, qi.chapterLabel].filter(Boolean).join(' · ') : '';
    const bossWhere = (o) => 'Counts as beaten once ' + o.where + ' is done.';
    const people = computed(() => (it.value.people || []).concat(it.value.you ? ['the character you play'] : []));
    return { st, d, it, sub, stale, questWords, bossWhere, people, SCENE_NOTES };
  },
  template: `<div class="ci" :class="{stale}" aria-live="polite">
    <div v-if="st.err" class="ci-msg err">{{ st.err }}</div>
    <div v-else-if="!d" class="ci-msg">{{ st.busy || k != null ? 'Loading…' : 'Move over an entry, or use the arrow keys, to see what it is about.' }}</div>
    <template v-else>
      <div class="ci-head" v-if="head">
        <div class="ci-title">{{ it.label }}</div>
        <div class="ci-sub" v-if="sub">{{ sub }}</div>
      </div>
      <template v-if="d.type === 'memory'">
        <p class="ci-about" v-if="d.about">{{ d.about }}</p>
        <div v-if="d.said === null" class="ci-msg">Build the game catalogue again (Settings) to see what is said in this memory.</div>
        <div v-else-if="!d.said.length" class="ci-msg">No one speaks in this memory.</div>
        <template v-else>
          <h4 class="ci-h">What is said <span class="gcount">{{ d.said.length }}</span></h4>
          <SaidList :said="d.said" />
        </template>
      </template>
      <template v-else-if="d.type === 'scene' || d.type === 'cutscene'">
        <div class="ci-tags" v-if="it.rematch"><span class="tag" title="Fighting this boss again runs the same scene">also when you fight the boss again</span></div>
        <p class="ci-where" v-if="d.quest">Part of “{{ d.quest.label }}”<span class="faint" v-if="questWords(d.quest)"> · {{ questWords(d.quest) }}</span><span class="chip main" v-if="d.quest.kind === 'main'">Main story</span><template v-if="d.mission && d.mission.label !== d.quest.label && d.mission.label !== it.label">, at “{{ d.mission.label }}”</template></p>
        <p class="ci-text" v-if="d.mission?.todo || d.quest?.description">{{ d.mission?.todo || d.quest.description }}</p>
        <template v-if="d.todo.length"><h4 class="ci-h">{{ d.type === 'scene' ? 'What you do in it' : 'What you do in its scene' }}</h4>
          <ul class="ci-steps"><li v-for="(x, i) in d.todo" :key="i">{{ x }}</li></ul></template>
        <template v-if="people.length"><h4 class="ci-h">{{ d.type === 'scene' || it.total === 1 ? 'Who is in it' : 'Who is in its scene' }} <span class="gcount">{{ people.length }}</span></h4>
          <p class="ci-text ci-people">{{ people.join(', ') }}</p></template>
        <template v-if="d.position"><h4 class="ci-h">Where</h4>
          <p class="ci-text" v-if="it.place">{{ it.place }}</p><SpotMap :x="d.position[0]" :y="d.position[1]" :z="d.position[2]" :name="it.label" /></template>
        <h4 class="ci-h">What is said <span class="gcount">{{ d.said.length }}</span></h4>
        <div v-if="!d.said.length" class="ci-msg">No one speaks in this {{ d.type }}.</div>
        <SaidList v-else :said="d.said" />
        <p class="ci-after" v-if="d.type === 'cutscene' && !during">{{ SCENE_NOTES.after }}</p>
        <p class="ci-after" v-else-if="SCENE_NOTES[it.kind]">{{ SCENE_NOTES[it.kind] }}</p>
      </template>
      <template v-else-if="d.type === 'quest'">
        <div class="ci-tags"><span class="chip main" v-if="it.kind === 'main'">Main story</span><span class="chip" v-else-if="it.kindLabel">{{ it.kindLabel }}</span><span class="tag" v-if="it.show === false">the player never sees it</span></div>
        <p class="ci-text" v-if="it.description">{{ it.description }}</p>
        <h4 class="ci-h">Missions <span class="gcount">{{ d.missionsTotal }}</span></h4>
        <div v-if="!d.missions.length" class="ci-msg">No missions are listed for it.</div>
        <ol class="ci-missions">
          <li v-for="m in d.missions" :key="m.key"><span class="ci-mname">{{ m.label }}</span>
            <div class="ci-todo" v-if="m.todo">{{ m.todo }}</div>
            <ol class="ci-steps" v-if="m.steps.length"><li v-for="s in m.steps" :key="s.key">{{ s.label }}</li></ol>
          </li>
        </ol>
        <div class="ci-msg" v-if="d.missionsTotal > d.missions.length">And {{ d.missionsTotal - d.missions.length }} more.</div>
      </template>
      <template v-else-if="d.type === 'mission'">
        <p class="ci-where" v-if="d.quest">Part of “{{ d.quest.label }}”<span class="faint" v-if="questWords(d.quest)"> · {{ questWords(d.quest) }}</span><span class="chip main" v-if="d.quest.kind === 'main'">Main story</span></p>
        <p class="ci-text" v-if="d.todo || d.parent?.todo">{{ d.todo || d.parent.todo }}</p>
        <p class="ci-after" v-if="d.after">Once done: {{ d.after }}</p>
        <template v-if="d.steps.length">
          <h4 class="ci-h">{{ d.parent ? 'The steps of “' + d.parent.label + '”' : 'Its steps' }} <span class="gcount">{{ d.steps.length }}</span></h4>
          <ol class="ci-steps"><li v-for="s in d.steps" :key="s.key" :class="{cur: s.current}">{{ s.label }}</li></ol>
        </template>
        <div class="ci-around" v-if="d.before || d.next">
          <div v-if="d.before"><span class="faint">Mission before</span> {{ d.before.label }}</div>
          <div v-if="d.next"><span class="faint">Mission after</span> {{ d.next.label }}</div>
        </div>
      </template>
      <template v-else-if="d.type === 'knowledge'">
        <div v-if="!d.texts.length" class="ci-msg">The game has no text for this entry.</div>
        <template v-for="(t, i) in d.texts" :key="i"><h4 class="ci-h" v-if="i">Once more is known</h4><p class="ci-text">{{ t }}</p></template>
      </template>
      <template v-else-if="d.type === 'region'">
        <PlacePreview :keys="[it.key]" />
        <p class="ci-text" v-if="d.inside.length">Places in it: {{ d.inside.map(x => x.label + (x.town ? ' (town)' : '')).join(', ') }}{{ d.insideTotal > d.inside.length ? ' and ' + (d.insideTotal - d.inside.length) + ' more' : '' }}.</p>
      </template>
      <template v-else-if="d.type === 'boss'">
        <div class="ci-tags" v-if="it.caveat"><span class="bp-badge">{{ it.caveat }}</span></div>
        <p class="ci-text" v-if="it.caveatWhy">{{ it.caveatWhy }}</p>
        <template v-if="it.canPick">
          <p class="ci-text" v-if="it.fights.length === 1">{{ bossWhere(it.fights[0]) }}</p>
          <template v-else><h4 class="ci-h">What it can mean</h4>
            <ul class="ci-steps"><li v-for="o in it.fights" :key="o.value"><b>{{ o.label }}</b>: {{ bossWhere(o) }}</li></ul></template>
        </template>
        <p class="ci-where" v-if="it.questLabel">Its fight is in “{{ it.questLabel }}”<template v-if="it.stepLabel">, the step “{{ it.stepLabel }}”</template>.</p>
      </template>
      <div class="ci-key"><span class="id">{{ it.key }}</span><span class="ci-name" v-if="it.name && it.name !== it.label">{{ it.name }}</span></div>
    </template>
  </div>`,
};

// A catalogue picker: picked entries as chips over a field; typing searches the game catalogue. The open list loads on as
// it is scrolled (or arrowed past its end), 60 at a time, with the count over it (web tool 0.6.9). Beside the list (below
// it when narrow) the details panel shows what the entry under the mouse or the arrow keys is about (CatInfo); a picked
// chip opens the same under the field ("What's said" for a memory, "About" for the rest). A memory row shows its first
// lines; a search also finds memories by the words said in them (after those found by name), showing the line found.
// A quest or mission picker (web tool 0.6.8; not the story window's) has a row of chips over its list for the kinds of
// quest (main story, side quests, bounties…; none ticked = every kind) and "Show all": entries the player never sees
// (internal schedules, shops, territory status) stay out of the list until it is on. Remembered per picker type. A quest
// shows its one-line description, and what tells it apart when another quest has the same name; a mission lists its
// steps right under it, in the game's order. A place picker sits next to its own map (PlaceField: `info` off).
// A quest picker given `parts` (v-model:parts, the mission keys of the same condition or start: triggers.json "parts")
// also lists the parts of quests, each with its steps, after the quests once something is typed: what the quest log shows
// is often a part of a bigger quest in the game's files ("The Frostwarden" is the one mission of "Lantern-lit Frost").
// A part picked goes to `parts`; its chip follows the quests' chips in the same field.
const KP_PAGE = 60;
const KeyPicker = {
  components: { CatInfo },
  props: { type: String, modelValue: Array, placeholder: String, afterStory: Number, filters: { type: Boolean, default: true }, info: { type: Boolean, default: true },
    parts: { type: Array, default: undefined } },
  emits: ['update:modelValue', 'update:parts', 'peek'],
  setup(p, { emit }) {
    const q = ref(''), open = ref(false), sel = ref(0), inputEl = ref(null), all = ref(false), rootEl = ref(null), listEl = ref(null);
    const res = reactive({ items: [], total: 0, loading: false, more: false, error: '', q: '', quests: null, parts: null });
    const withParts = computed(() => p.type === 'quest' && Array.isArray(p.parts));
    const partType = 'mission';
    // the chips: what is picked in this field, then the parts of quests picked through it
    const chips = computed(() => (p.modelValue || []).map(k => ({ t: p.type, k })).concat(withParts.value ? p.parts.map(k => ({ t: partType, k })) : []));
    const chipId = (c) => c.t + ':' + c.k;
    const isPicked = (it) => (it.type === p.type ? (p.modelValue || []) : withParts.value && it.type === partType ? p.parts : []).includes(it.key);
    const shown = ref(null);     // the picked entry whose details are open under the field (chipId)
    const isScene = computed(() => p.type === 'scene'), isCut = computed(() => p.type === 'cutscene');
    const questKinds = computed(() => (isScene.value ? (S.info?.catalog?.sceneKinds || []).map(k => Object.assign({ shown: true }, k)) : S.info?.catalog?.questKinds || []));
    const filtering = computed(() => p.filters && (p.type === 'quest' || p.type === 'mission' || isScene.value) && catalogOk() && questKinds.value.length > 0);
    // the scenes the plugin saw run in this session of the game, newest first (state.json "scenesSeen", CONTRACT.md 6t)
    // and the cutscenes that ended in it ("cutscenesSeen", 6u)
    const seen = computed(() => {
      const l = !S.game.connected ? null : isScene.value ? S.game.scenesSeen : isCut.value ? S.game.cutscenesSeen : null;
      return (Array.isArray(l) ? l : []).slice(0, 8);
    });
    watch(() => (isCut.value ? seen.value.map(x => x.key) : []), v => needNames('cutscene', v), { immediate: true });
    const kf = reactive(Object.assign({ kinds: [], all: false }, lsGet('cdb.kpKinds.' + p.type, {})));
    const kindChips = computed(() => questKinds.value.filter(k => kf.all || k.shown));
    const kindsSent = () => kf.kinds.filter(k => kindChips.value.some(c => c.value === k));
    function saveKinds() { lsSet('cdb.kpKinds.' + p.type, { kinds: kf.kinds.slice(), all: kf.all }); }
    function toggleKind(v) { const i = kf.kinds.indexOf(v); if (i >= 0) kf.kinds.splice(i, 1); else kf.kinds.push(v); saveKinds(); run(); }
    function clearKinds() { kf.kinds.splice(0); saveKinds(); run(); }
    function toggleAll() { kf.all = !kf.all; saveKinds(); run(); }
    const visible = computed(() => all.value ? chips.value : chips.value.slice(0, 12));
    let tm = null, no = 0;
    watch(() => p.modelValue, v => needNames(p.type, v), { immediate: true });
    watch(() => p.parts, v => { if (withParts.value) needNames(partType, v); }, { immediate: true });
    watch(() => (open.value && (q.value.trim() || sel.value > 0) && res.items[sel.value] ? res.items[sel.value].key : null), k => emit('peek', k)); // the one under the mouse or arrow keys, once searched or moved to (placepreview.js)
    // the search as it is now: words, the story window, the kinds of quest; the next pages ask with the same
    const params = () => ({ type: p.type, q: q.value, afterStory: !q.value.trim() && p.afterStory ? p.afterStory : '',
      questKinds: filtering.value && !isScene.value ? kindsSent().join(',') : '', sceneKinds: filtering.value && isScene.value ? kindsSent().join(',') : '',
      shown: filtering.value && !isScene.value && !kf.all ? '1' : '', parts: withParts.value ? '1' : '' });
    async function run() {
      if (!catalogOk()) return;
      const my = ++no; res.loading = true; res.more = false;
      try {
        const d = await get('/api/catalog/search?' + qs(Object.assign(params(), { limit: KP_PAGE, offset: 0 })));
        if (my !== no) return;
        d.items.forEach(rememberItem); res.items = d.items; res.total = d.total; res.error = ''; res.q = q.value; sel.value = 0;
        res.quests = d.quests ?? null; res.parts = d.parts ?? null;
        nextTick(() => { if (listEl.value) listEl.value.scrollTop = 0; fill(); });
      } catch (e) { if (my === no) { res.items = []; res.total = 0; res.error = e.message; } }
      finally { if (my === no) res.loading = false; }
    }
    // the next page: when the list is scrolled near its end, or the arrow keys go past the last one loaded
    async function more() {
      if (res.loading || res.more || res.error || res.items.length >= res.total || !catalogOk()) return false;
      const my = no; res.more = true;
      try {
        const d = await get('/api/catalog/search?' + qs(Object.assign(params(), { limit: KP_PAGE, offset: res.items.length })));
        if (my !== no) return false;
        const have = new Set(res.items.map(i => i.type + ':' + i.key));
        const add = d.items.filter(i => !have.has(i.type + ':' + i.key));
        add.forEach(rememberItem); res.items.push(...add);
        res.total = add.length ? d.total : res.items.length;   // nothing new came: that was all
        return add.length > 0;
      } catch (e) { if (my === no) res.error = e.message; return false; }
      finally { if (my === no) { res.more = false; nextTick(fill); } }
    }
    function onScroll() { const el = listEl.value; if (el && el.scrollTop + el.clientHeight > el.scrollHeight - 160) more(); }
    // a list too short to scroll yet loads on until it fills its box
    function fill() { const el = listEl.value; if (el && open.value && el.scrollHeight <= el.clientHeight + 8) more(); }
    watch(q, () => { clearTimeout(tm); tm = setTimeout(run, 110); });
    function onFocus() { if (!open.value) { open.value = true; run(); } }
    // a click in the field opens the list again (also when the field still has the focus after a pick)
    function reopen() { inputEl.value?.focus(); onFocus(); }
    // the list stays open while the focus is in the picker (the input, or a filter chip reached with Tab)
    function onBlur() { setTimeout(() => { if (!rootEl.value?.contains(document.activeElement)) open.value = false; }, 160); }
    // A pick made with the mouse closes the list (web tool 0.7.5): left open, it hung over the fields below it, so the
    // next click meant for one of them ("Before finishing" under "After finishing", the next condition) landed in this
    // list and did nothing or picked here instead, and a chip's "About" opened under it. A pick with Enter keeps the
    // list open for the next one; typing, the down arrow or a click in the field opens it again.
    // `t`: the kind of entry picked; a part of a quest goes to `parts`
    function add(k, mouse, t = p.type) {
      const part = withParts.value && t === partType && t !== p.type;
      const v = ((part ? p.parts : p.modelValue) || []).slice(); if (!v.includes(k)) v.push(k);
      emit(part ? 'update:parts' : 'update:modelValue', v); q.value = ''; if (mouse) open.value = false;
    }
    // a step right under its mission (or under a step of the same mission) is drawn indented, without repeating where it is
    const nested = (i) => { const it = res.items[i], prev = res.items[i - 1]; return !!(it?.step && prev && prev.type === it.type && (prev.key === it.parent || (prev.step && prev.parent === it.parent))); };
    // the first part of a quest in a list that also has quests gets a heading over it
    const partsStart = (i) => withParts.value && res.items[i]?.type === partType && res.items[i - 1]?.type !== partType;
    const itemDetail = (it) => it.type === 'quest' ? (it.chapterLabel ? [it.chapterLabel, it.storyOrder ? 'story #' + it.storyOrder : ''] : [it.kindLabel || it.group]).filter(Boolean).join(' · ') : it.detail;
    function remove(c) {
      if (shown.value === chipId(c)) shown.value = null;
      if (c.t !== p.type) emit('update:parts', (p.parts || []).filter(x => x !== c.k));
      else emit('update:modelValue', (p.modelValue || []).filter(x => x !== c.k));
    }
    function down() {
      if (sel.value < res.items.length - 1) { sel.value++; scrollSel(); if (sel.value >= res.items.length - 6) more(); return; }
      more().then(got => { if (got) { sel.value = Math.min(res.items.length - 1, sel.value + 1); scrollSel(); } });
    }
    function onKey(e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (!open.value) { onFocus(); return; } down(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel.value = Math.max(0, sel.value - 1); scrollSel(); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        const t = q.value.trim();
        if (/^\d+$/.test(t) && (!catalogOk() || !res.items.length)) add(Number(t));
        else if (res.items[sel.value]) add(res.items[sel.value].key, false, res.items[sel.value].type);
      } else if (e.key === 'Escape') {
        if (open.value) { open.value = false; e.stopPropagation(); }
        else if (shown.value != null) { shown.value = null; e.stopPropagation(); }
      }
      else if (e.key === 'Backspace' && !q.value && chips.value.length) remove(chips.value[chips.value.length - 1]);
      else open.value = true;
    }
    function scrollSel() { nextTick(() => listEl.value?.querySelector('.kp-item.sel')?.scrollIntoView({ block: 'nearest' })); }
    const showInfo = computed(() => p.info && catalogOk() && res.items.length > 0);
    const infoKey = computed(() => res.items[sel.value]?.key ?? null);
    const infoType = computed(() => res.items[sel.value]?.type || p.type);
    const countText = computed(() => {
      const w = CI_COUNT[p.type] || ['entry', 'entries'], n = res.total;
      const count = (x, one, many) => x === 1 ? '1 ' + one : x.toLocaleString() + ' ' + many;
      const head = res.quests != null && res.parts != null
        ? count(res.quests, 'quest', 'quests') + ' and ' + count(res.parts, 'part or step', 'parts and steps') + (n === 1 ? ' matches' : ' match')
        : res.q.trim() ? (n === 1 ? '1 ' + w[0] + ' matches' : n.toLocaleString() + ' ' + w[1] + ' match') : n.toLocaleString() + ' ' + (n === 1 ? w[0] : w[1]);
      return head + (res.items.length < n ? ` · ${res.items.length.toLocaleString()} shown, scroll for more` : '');
    });
    const chipWord = computed(() => p.type === 'memory' ? 'What’s said' : 'About');
    const saidRows = computed(() => p.type === 'memory' || isScene.value || isCut.value);
    function toggleShown(c) { const id = chipId(c); shown.value = shown.value === id ? null : id; if (shown.value != null) open.value = false; }   // the card opens under the field, where the list would cover it
    const shownChip = computed(() => chips.value.find(c => chipId(c) === shown.value) || null);
    return { q, open, sel, res, inputEl, listEl, rootEl, all, chips, visible, chipId, isPicked, withParts, partsStart, onFocus, onBlur, reopen, add, remove, onKey, onScroll, catNames, catalogOk, buildCatalog, catLabel, catDetail,
      filtering, kf, kindChips, toggleKind, clearKinds, toggleAll, nested, itemDetail, showInfo, infoKey, infoType, countText, shown, shownChip, toggleShown, chipWord, markWords, isScene, isCut, seen, saidRows };
  },
  template: `<div class="kp" ref="rootEl"><div class="kp-anchor">
    <div class="kp-box" @click="reopen">
      <span v-for="c in visible" :key="chipId(c)" class="kchip" :class="{unknown: catNames[c.t][c.k]===false, open: shown === chipId(c), part: c.t !== type}" :title="catDetail(c.t, c.k)">
        <b>{{ catLabel(c.t, c.k) }}</b><small v-if="catDetail(c.t, c.k)">{{ catDetail(c.t, c.k) }}</small><span class="id">{{ c.k }}</span>
        <button type="button" class="kchip-info" v-if="catalogOk() && catNames[c.t][c.k] !== false" @click.stop="toggleShown(c)" :aria-expanded="shown === chipId(c)"
          :title="(shown === chipId(c) ? 'Hide' : 'Show') + (type === 'memory' ? ' what is said in it' : ' what it is about')">{{ chipWord }}</button>
        <button type="button" class="x" @click.stop="remove(c)" :aria-label="'Remove ' + catLabel(c.t, c.k)" title="Remove"><Icon name="x" /></button></span>
      <button type="button" class="btn sm" v-if="chips.length > 12" @click.stop="all = !all">{{ all ? 'Show fewer' : 'Show all ' + chips.length }}</button>
      <input ref="inputEl" v-model="q" :placeholder="chips.length ? 'Add another…' : placeholder" @focus="onFocus" @blur="onBlur" @keydown="onKey">
    </div>
    <div class="kp-drop kp-panes" :class="{split: showInfo}" v-if="open" @mousedown.prevent>
      <div class="kp-filters" v-if="filtering">
        <span class="quick chips kinds" role="group" :aria-label="isScene ? 'Kinds of scene' : 'Kinds of quest'">
          <button type="button" :class="{on: !kf.kinds.length}" :aria-pressed="!kf.kinds.length" @click="clearKinds" @blur="onBlur" :title="isScene ? 'Every kind of scene' : 'Every kind of quest'">Every kind</button>
          <button v-for="k in kindChips" :key="k.value" type="button" :class="{on: kf.kinds.includes(k.value)}" :aria-pressed="kf.kinds.includes(k.value)"
            :title="k.one + ': ' + k.count.toLocaleString() + (k.shown ? '' : ' (the player never sees these)')" @click="toggleKind(k.value)" @blur="onBlur">{{ k.label }}</button>
        </span>
        <label class="check kp-all" v-if="!isScene" title="Also list what the player never sees: internal schedules and spawns, shops, territory status"><input type="checkbox" class="switch" :checked="kf.all" @change="toggleAll" @blur="onBlur"> Show all</label>
      </div>
      <div class="kp-seen" v-if="seen.length">
        <span class="small faint">Just seen in your game</span>
        <button type="button" v-for="s in seen" :key="s.key" class="btn sm" :disabled="(modelValue || []).includes(s.key)" @click="add(s.key, true)" @blur="onBlur"
          :title="s.running ? 'It is running now' : 'It ran in this session of the game'"><span class="dot-live" v-if="s.running" aria-hidden="true"></span>{{ isCut ? catLabel('cutscene', s.key) : s.name }}</button>
      </div>
      <div class="kp-split">
        <div class="kp-list" ref="listEl" @scroll.passive="onScroll">
          <div v-if="!catalogOk()" class="kp-msg">The game catalogue is not built yet, so names cannot be shown or searched.
            <button type="button" class="btn sm" @click="buildCatalog">Build it now</button> (takes a second). You can also type a number and press Enter.</div>
          <div v-else-if="res.error && !res.items.length" class="kp-msg">{{ res.error }}</div>
          <div v-else-if="!res.loading && !res.items.length" class="kp-msg">Nothing matches. Try fewer words{{ filtering && (kf.kinds.length || (!kf.all && !isScene)) ? (isScene ? ' or another kind' : ', another kind, or “Show all”') : '' }}{{ isScene || isCut || type === 'memory' ? '' : ', or type the number' }}.</div>
          <div class="kp-count" v-if="catalogOk() && res.items.length" role="status">{{ countText }}</div>
          <template v-for="(it, i) in res.items" :key="it.type + ':' + it.key">
          <div class="kp-sep" v-if="partsStart(i)">Parts of quests, with their steps</div>
          <div class="kp-item" :class="{sel: i===sel, picked: isPicked(it), 'kp-step': it.step, 'kp-nested': nested(i), 'kp-part': withParts && it.type !== type}" @mousedown.prevent="add(it.key, true, it.type)" @mouseenter="sel=i">
            <div class="kp-name"><span class="kp-stepno" v-if="it.step && it.stepIndex != null">Step {{ it.stepIndex + 1 }}</span>{{ it.label }}<span class="kp-apart" v-if="it.tellApart && !it.chapterLabel"> · {{ it.tellApart }}</span> <span class="small faint" v-if="it.en && it.name && (!filtering || kf.all) && !saidRows">{{ it.name }}</span></div>
            <template v-if="saidRows">
              <div class="kp-said hit" v-if="it.match" :title="it.match.who + ': ' + it.match.text"><span class="kp-said-who">{{ it.match.who }}:</span> <template v-for="(w, j) in markWords(it.match.text, res.q)" :key="j"><mark v-if="w.hit">{{ w.t }}</mark><template v-else>{{ w.t }}</template></template></div>
              <template v-else><div class="kp-said" v-for="(x, j) in it.preview" :key="j" :title="x.who + ': ' + x.text"><span class="kp-said-who">{{ x.who }}:</span> {{ x.text }}</div></template>
              <div class="kp-desc" v-if="!it.match && !(it.preview || []).length && it.hint" :title="it.hint">{{ it.hint }}</div>
            </template>
            <div class="kp-desc" v-else-if="it.description || it.hint" :title="it.description || it.hint">{{ it.description || it.hint }}</div>
            <div class="small muted" v-if="nested(i)"><span class="id">{{ it.key }}</span></div>
            <div class="small muted" v-else>{{ itemDetail(it) }}<span v-if="itemDetail(it)"> · </span><span class="id">{{ it.key }}</span></div>
          </div>
          </template>
          <div class="kp-more" v-if="res.more" role="status"><span class="spin" aria-hidden="true"></span>Loading more…</div>
          <div class="kp-msg" v-else-if="res.error && res.items.length">{{ res.error }}</div>
        </div>
        <aside class="kp-info" v-if="showInfo" aria-label="About the entry under the mouse"><CatInfo :type="infoType" :k="infoKey" /></aside>
      </div>
    </div></div>
    <div class="kp-card" v-if="shownChip">
      <button type="button" class="btn ghost icon sm kp-card-x" @click="shown = null" title="Close" aria-label="Close"><Icon name="x" /></button>
      <CatInfo :type="shownChip.t" :k="shownChip.k" />
    </div>
  </div>`,
};

// Bosses (web tool 0.6.8), grouped by region as in the game's Bosses book, each with what kind of boss it is and whether
// it comes with the DLC. A picked boss is a chip; one with several fights (fought twice, or the Lunar Reapers) has a small
// choice in its chip. A less certain one carries a badge with the reason; the few the game keeps no record of are listed
// greyed out with the reason and cannot be picked. `not`: the "not beaten yet" list; `start`: the start "After defeating
// a boss". Stored as [{boss, fight}] ("fight" left out = its first fight); the game file gets the quest steps. Beside the
// open list the details panel (CatInfo) says where the boss is fought and which step counts; a chip's "About" shows it too.
const BOSS_KIND_CHIPS = [{ value: 'story', label: 'Story bosses' }, { value: 'world', label: 'World bosses' }, { value: 'ocean', label: 'Ocean bosses' }];
const BossPicker = {
  components: { CatInfo },
  props: { modelValue: Array, not: Boolean, start: Boolean, placeholder: String },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const q = ref(''), open = ref(false), sel = ref(0), inputEl = ref(null), dropEl = ref(null), rootEl = ref(null), shown = ref(null);
    const kinds = ref([]);
    onMounted(() => loadBosses());
    watch(() => catalogOk(), on => { if (on) loadBosses(); });
    const list = computed(() => {
      const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      return (bossBook.items || []).filter(b => (!kinds.value.length || kinds.value.includes(b.kind)) &&
        words.every(w => [b.label, b.region, b.questLabel, b.kindLabel, b.dlc ? 'dlc' : '', String(b.key)].join(' ').toLowerCase().includes(w)));
    });
    const groups = computed(() => (bossBook.regions || []).map(r => ({ region: r, items: list.value.filter(b => b.region === r) })).filter(g => g.items.length));
    const flat = computed(() => groups.value.flatMap(g => g.items));
    const cur = computed(() => flat.value[sel.value]);
    const picked = (b) => (p.modelValue || []).some(x => x.boss === b.key);
    const fightsOf = (x) => bossOf(x.boss)?.fights || [];
    const fightValue = (x) => x.fight || fightsOf(x)[0]?.value || '';
    const optLabel = (o) => (p.not ? o.notLabel : o.label) + (p.start && o.value === 'all' ? ' (when the last falls)' : '');
    function chipTitle(x) {
      const b = bossOf(x.boss);
      if (!b) return bossBook.items ? 'This boss is not in the game catalogue (any more). Take it out, or build the catalogue again.' : '';
      const o = bossFightOf(b, x);
      return [b.kindLabel + (b.dlc ? ' (DLC)' : '') + ', ' + b.region + '.', o ? `Counts as beaten once ${o.where} is done.` : '', b.caveatWhy].filter(Boolean).join(' ');
    }
    function whereText(b) {
      if (!b.canPick) return b.caveatWhy;
      const f = b.fights;
      if (f.length > 1 && f[0].value === 'all') return `${f.length - 1} foes in “${b.questLabel}”: all of them, or one`;
      if (f.length > 1) return `Fought twice (pick which fight once added): first in ${f[0].where.replace(/^the (step|mission) /, '')}, later in ${f[1].where.replace(/^the (step|mission) /, '')}`;
      return 'Counts once ' + f[0].where + ' is done';
    }
    function add(b, mouse) {
      if (!b || !b.canPick) return;
      const v = (p.modelValue || []).slice();
      if (!v.some(x => x.boss === b.key)) v.push({ boss: b.key });
      emit('update:modelValue', v); q.value = '';
      if (mouse) open.value = false;     // as KeyPicker (web tool 0.7.5): the open list would cover the fields below it
    }
    function remove(i) { const v = (p.modelValue || []).slice(); if (v[i] && v[i].boss === shown.value) shown.value = null; v.splice(i, 1); emit('update:modelValue', v); }
    function toggleShown(k) { shown.value = shown.value === k ? null : k; if (shown.value != null) open.value = false; }
    function setFight(i, f) {
      const v = (p.modelValue || []).map(x => Object.assign({}, x));
      const first = fightsOf(v[i])[0]?.value;
      if (!f || f === first) delete v[i].fight; else v[i].fight = f;
      emit('update:modelValue', v);
    }
    function toggleKind(k) { const v = kinds.value.slice(), i = v.indexOf(k); if (i >= 0) v.splice(i, 1); else v.push(k); kinds.value = v; sel.value = 0; }
    watch(q, () => { sel.value = 0; });
    function onFocus() { open.value = true; loadBosses(); }
    function reopen() { inputEl.value?.focus(); onFocus(); }
    function onBlur() { setTimeout(() => { if (!rootEl.value?.contains(document.activeElement)) open.value = false; }, 160); }
    function scrollSel() { nextTick(() => dropEl.value?.querySelector('.kp-item.sel')?.scrollIntoView({ block: 'nearest' })); }
    function onKey(e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); sel.value = Math.min(flat.value.length - 1, sel.value + 1); scrollSel(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel.value = Math.max(0, sel.value - 1); scrollSel(); }
      else if (e.key === 'Enter') { e.preventDefault(); add(cur.value); }
      else if (e.key === 'Escape') {
        if (open.value) { open.value = false; e.stopPropagation(); }
        else if (shown.value != null) { shown.value = null; e.stopPropagation(); }
      }
      else if (e.key === 'Backspace' && !q.value && (p.modelValue || []).length) remove(p.modelValue.length - 1);
      else open.value = true;
    }
    const hover = (b) => { sel.value = flat.value.indexOf(b); };
    const shownPicked = computed(() => shown.value != null && (p.modelValue || []).some(x => x.boss === shown.value));
    return { q, open, sel, inputEl, dropEl, rootEl, kinds, groups, flat, cur, picked, fightsOf, fightValue, optLabel, chipTitle, whereText, add, remove,
      setFight, toggleKind, onFocus, reopen, onBlur, onKey, hover, bossOf, bossBook, catalogOk, buildCatalog, BOSS_KIND_CHIPS, shown, toggleShown, shownPicked };
  },
  template: `<div class="kp bp" ref="rootEl"><div class="kp-anchor">
    <div class="kp-box" @click="reopen">
      <span v-for="(x, i) in (modelValue || [])" :key="x.boss + ':' + (x.fight || '')" class="kchip boss" :class="{unknown: bossBook.items && !bossOf(x.boss)}" :title="chipTitle(x)">
        <b>{{ bossOf(x.boss)?.label || (bossBook.items ? 'unknown boss' : 'boss') }}</b>
        <select v-if="fightsOf(x).length > 1" class="kchip-sel" :value="fightValue(x)" @change="setFight(i, $event.target.value)" @click.stop :aria-label="'Which fight of ' + (bossOf(x.boss)?.label || 'this boss')">
          <option v-for="o in fightsOf(x)" :key="o.value" :value="o.value">{{ optLabel(o) }}</option>
        </select>
        <span class="bp-badge" v-if="bossOf(x.boss)?.caveat">{{ bossOf(x.boss).caveat }}</span>
        <span class="id">{{ x.boss }}</span>
        <button type="button" class="kchip-info" v-if="bossOf(x.boss)" @click.stop="toggleShown(x.boss)" :aria-expanded="shown === x.boss" :title="(shown === x.boss ? 'Hide' : 'Show') + ' where this boss is fought and what counts'">About</button>
        <button type="button" class="x" @click.stop="remove(i)" :aria-label="'Remove ' + (bossOf(x.boss)?.label || x.boss)" title="Remove"><Icon name="x" /></button></span>
      <input ref="inputEl" v-model="q" :placeholder="(modelValue||[]).length ? 'Add another…' : (placeholder || (not ? 'Pick the bosses that must not be beaten yet…' : 'Pick bosses by name or region…'))" @focus="onFocus" @blur="onBlur" @keydown="onKey">
    </div>
    <div class="kp-drop kp-panes bp-drop" :class="{split: !!cur}" v-if="open" @mousedown.prevent>
      <div class="kp-filters" v-if="catalogOk() && bossBook.items && bossBook.items.length">
        <span class="quick chips kinds" role="group" aria-label="Kinds of boss">
          <button v-for="k in BOSS_KIND_CHIPS" :key="k.value" type="button" :class="{on: kinds.includes(k.value)}" :aria-pressed="kinds.includes(k.value)" @click="toggleKind(k.value)" @blur="onBlur">{{ k.label }}</button>
        </span>
      </div>
      <div class="kp-split"><div class="kp-list" ref="dropEl">
      <div v-if="!catalogOk()" class="kp-msg">The game catalogue is not built yet, so the bosses cannot be listed.
        <button type="button" class="btn sm" @mousedown.prevent="buildCatalog">Build it now</button> (takes a second).</div>
      <div v-else-if="bossBook.error" class="kp-msg">{{ bossBook.error }} <button type="button" class="btn sm" @mousedown.prevent="buildCatalog">Build it now</button></div>
      <div v-else-if="!bossBook.items" class="kp-msg">Loading the bosses…</div>
      <div v-else-if="!bossBook.items.length" class="kp-msg">The game catalogue has no bosses: their list (..\\re\\inv\\boss\\bosses.json) was not there when it was built. Build it again in Settings.</div>
      <div v-else-if="!groups.length" class="kp-msg">No boss matches. Try fewer words, or another kind.</div>
      <template v-for="g in groups" :key="g.region">
        <div class="bp-region eyebrow">{{ g.region }}<span class="gcount">{{ g.items.length }}</span></div>
        <div v-for="b in g.items" :key="b.key" class="kp-item bp-item" :class="{sel: b === cur, picked: picked(b), off: !b.canPick}" :aria-disabled="!b.canPick" @mousedown.prevent="add(b, true)" @mouseenter="hover(b)">
          <div class="bp-line"><span class="bp-name">{{ b.label }}</span><span class="chip">{{ b.kindLabel }}</span><span class="tag" v-if="b.dlc">DLC</span><span class="bp-badge" v-if="b.caveat" :title="b.caveatWhy">{{ b.caveat }}</span></div>
          <div class="small muted bp-where" :title="whereText(b)">{{ whereText(b) }}</div>
        </div>
      </template>
      </div>
      <aside class="kp-info" v-if="cur" aria-label="About the boss under the mouse"><CatInfo type="boss" :k="cur.key" /></aside>
      </div>
    </div></div>
    <div class="kp-card" v-if="shownPicked">
      <button type="button" class="btn ghost icon sm kp-card-x" @click="shown = null" title="Close" aria-label="Close"><Icon name="x" /></button>
      <CatInfo type="boss" :k="shown" />
    </div>
  </div>`,
};

const FlagPicker = {
  props: { modelValue: Array, placeholder: String },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const q = ref(''), err = ref('');
    function add() {
      const parts = q.value.split(/[\s,]+/).filter(Boolean);
      if (!parts.length) return;
      const bad = parts.find(x => !FLAG_RE.test(x));
      if (bad) { err.value = `“${bad}”: use letters, digits, _ - or . (up to 40, no spaces).`; return; }
      const v = (p.modelValue || []).slice(); for (const x of parts) if (!v.includes(x)) v.push(x);
      emit('update:modelValue', v); q.value = ''; err.value = '';
    }
    function remove(x) { emit('update:modelValue', (p.modelValue || []).filter(y => y !== x)); }
    function onKey(e) { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); } else if (e.key === 'Backspace' && !q.value && (p.modelValue || []).length) remove(p.modelValue[p.modelValue.length - 1]); }
    return { q, err, add, remove, onKey, knownFlags };
  },
  template: `<div><div class="kp-box">
      <span v-for="x in modelValue" :key="x" class="kchip flag"><b>{{ x }}</b><button type="button" class="x" @click="remove(x)" :aria-label="'Remove ' + x" title="Remove"><Icon name="x" /></button></span>
      <input v-model="q" list="cdb-flags" :placeholder="(modelValue||[]).length ? 'Add another…' : (placeholder || 'Type a flag name, then Enter')" @keydown="onKey" @blur="add">
    </div><span class="err" v-if="err">{{ err }}</span></div>`,
};

// Any of a fixed list (weather kinds, parts of the day, stages of the body temperature): one toggle per option. A part of
// the day shows its hours on the game's clock; the weather has its "?" (what "Dry" means), the body temperature its own
// (what the stages do).
const CHOICE_HELP = { weatherKinds: 'weather', dayPhases: 'daytime', temperatureStages: 'temperature' };
const ChoiceChips = {
  props: { modelValue: Array, def: Object, bag: Object },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const list = computed(() => (p.def.optionsFrom && S.info?.[p.def.optionsFrom]) || []);
    const info = (v) => list.value.find(o => o.value === v) || {};
    const tip = (o) => { const i = info(o.value); return i.means ? `${o.label}: ${i.means}` : i.from ? `${o.label}: ${i.from} to ${i.to} on the game's clock` : o.label; };
    const on = (v) => (p.modelValue || []).includes(v);
    function toggle(v) { const cur = new Set(p.modelValue || []); if (cur.has(v)) cur.delete(v); else cur.add(v); emit('update:modelValue', p.def.options.map(o => o.value).filter(x => cur.has(x))); }
    // Example lines of a type of remark, next to its button while the mouse is on it or the keyboard has reached it.
    // Placed on the page itself (fixed) and kept inside the window, like Help.
    const has = (o) => !!(p.def.name === 'remarks' && S.info?.remarkTypes?.[o.value]?.examples?.length);
    // a type the people picked have no line of: dimmed, and its example lines say so (heard.js heardFit)
    const counts = computed(() => (p.def.name === 'remarks' && p.bag ? heardTypes(p.bag) : null));
    const never = (o) => counts.value?.[o.value] === 0;
    const ex = ref(null), pop = ref(null), pos = reactive({ left: 0, top: 0 });
    const exId = 'ex-' + Math.random().toString(36).slice(2, 8);
    let timer = 0, btn = null;
    const n = (x) => x.toLocaleString('en');
    const exLines = computed(() => (ex.value ? S.info.remarkTypes[ex.value.value].examples : []));
    const exCount = computed(() => {
      if (!ex.value) return '';
      if (never(ex.value)) return p.bag.voices.length === 1 ? `${voiceName(p.bag.voices[0])} never says any of these` : 'None of the voices picked ever says any of these';
      if (ex.value.about) return ex.value.about;
      const { lines, expansion } = S.info.remarkTypes[ex.value.value];
      if (!lines) return `${n(expansion)} different lines, all from the Charting the Unknown expansion`;
      return `${n(lines)} different lines${expansion ? `, ${n(expansion)} more with the Charting the Unknown expansion` : ''}`;
    });
    function place() {
      const b = btn?.getBoundingClientRect(); if (!b) return;
      const w = pop.value?.offsetWidth || 320, h = pop.value?.offsetHeight || 150, vw = window.innerWidth, vh = window.innerHeight;
      pos.left = Math.max(8, Math.min(b.left, vw - w - 8));
      pos.top = b.bottom + 8 + h > vh - 8 ? Math.max(8, b.top - h - 8) : b.bottom + 8;
    }
    function hide() { clearTimeout(timer); ex.value = null; btn = null; window.removeEventListener('scroll', hide, true); }
    function show(o, e, wait) {
      clearTimeout(timer);
      if (!has(o)) return;
      const el = e.currentTarget;
      timer = setTimeout(() => { btn = el; ex.value = o; place(); nextTick(place); window.addEventListener('scroll', hide, true); }, ex.value ? 0 : wait);
    }
    const enter = (o, e) => { if (e.pointerType === 'mouse') show(o, e, 250); };
    const focus = (o, e) => { if (e.currentTarget.matches(':focus-visible')) show(o, e, 0); };
    const esc = (e) => { if (ex.value) { e.stopPropagation(); hide(); } };
    onBeforeUnmount(hide);
    return { info, tip, on, toggle, CHOICE_HELP, has, never, ex, exId, exLines, exCount, pop, pos, enter, focus, hide, esc };
  },
  template: `<span class="quick chips" role="group" :aria-label="def.label">
    <button v-for="o in def.options" :key="o.value" type="button" :class="{on: on(o.value), never: never(o)}" :aria-pressed="on(o.value)" :title="has(o) ? null : tip(o)" :aria-describedby="ex === o ? exId : null" @click="toggle(o.value)"
      @pointerenter="enter(o, $event)" @pointerleave="hide" @focus="focus(o, $event)" @blur="hide" @keydown.esc="esc">{{ o.label }}<small v-if="info(o.value).from">{{ info(o.value).from }}–{{ info(o.value).to }}</small></button>
    <Help v-if="def.optionsFrom" :k="CHOICE_HELP[def.optionsFrom] || 'daytime'" />
    <span class="helppop expop" ref="pop" v-if="ex" :id="exId" role="tooltip" :style="{left: pos.left + 'px', top: pos.top + 'px'}"><span v-for="t in exLines" :key="t" class="expop-line">“{{ t }}”</span><small>{{ exCount }}</small></span>
  </span>`,
};

// A window on the game's clock: two times in 24-hour form, and what they mean in words (past midnight, the whole day).
const TimeWindow = {
  props: { modelValue: Object },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const from = ref(p.modelValue?.from || ''), to = ref(p.modelValue?.to || ''), bad = ref('');
    watch(() => p.modelValue, (v) => { if (v) { from.value = v.from; to.value = v.to; } });
    function send() {
      const f = from.value.trim() ? clockOf(from.value) : '', t = to.value.trim() ? clockOf(to.value) : '';
      if (f === null || t === null) { bad.value = 'Type a time like 19:00 or 5:30 (24-hour clock; 24:00 is the end of the day).'; return; }
      bad.value = '';
      from.value = f; to.value = t;
      if (f && t) emit('update:modelValue', { from: f, to: t });
      else if (!f && !t) emit('update:modelValue', null);
    }
    function fill(ph) { from.value = ph.from; to.value = ph.to; send(); }
    const words = computed(() => {
      const fv = from.value.trim(), tv = to.value.trim(), f = clockOf(fv), t = clockOf(tv);
      if ((fv && !f) || (tv && !t)) return '';   // the line under it says what is wrong
      if (!f || !t) return fv || tv ? 'Fill in both times.' : 'Type when the window starts and when it ends, on the game’s clock.';
      if (f === t || (f === '00:00' && t === '24:00')) return 'The same time twice: the whole day.';
      if (t === '00:00' || t === '24:00') return `From ${f} until midnight.`;
      if (t < f) return `From ${f}, past midnight, until ${t}.`;
      return `From ${f} until ${t}.`;
    });
    return { from, to, bad, send, fill, words, phases: computed(() => S.info?.dayPhases || []) };
  },
  template: `<div class="tw">
    <span class="tw-times"><label class="tw-time"><span>From</span><input type="text" inputmode="numeric" maxlength="5" placeholder="19:00" v-model="from" @change="send" aria-label="From, on the game's clock"></label>
      <label class="tw-time"><span>until</span><input type="text" inputmode="numeric" maxlength="5" placeholder="05:00" v-model="to" @change="send" aria-label="Until, on the game's clock"></label><Help k="daytime" /></span>
    <span class="plain" v-if="words">{{ words }}</span>
    <span class="err" v-if="bad">{{ bad }}</span>
    <span class="hint tw-fill">Fill in a part of the day: <template v-for="(ph, i) in phases" :key="ph.value">{{ i ? ' · ' : '' }}<a href="#" @click.prevent="fill(ph)">{{ ph.label.toLowerCase() }} {{ ph.from }}–{{ ph.to }}</a></template></span>
  </div>`,
};

// `bag`: the object the field lives in (a dialogue's "when", a start), for a quest field with "parts" (triggers.json):
// the parts of quests picked in it go to bag[def.parts]; `partsError` is what the checks said about those.
const SpecField = {
  components: { KeyPicker, BossPicker, FlagPicker, SpeakerChecks, ChoiceChips, TimeWindow },
  props: { def: Object, modelValue: null, error: String, afterStory: Number, compact: Boolean, field: String, owner: Object, bag: Object, partsError: String },
  emits: ['update:modelValue'],
  setup(p, { emit }) {
    const set = (v) => emit('update:modelValue', v);
    const num = (e) => set(e.target.value === '' ? '' : Number(e.target.value));
    const hasParts = computed(() => !!(p.def.parts && p.bag));
    const parts = computed(() => (hasParts.value ? (p.bag[p.def.parts] || []) : undefined));
    function setParts(v) { if (hasParts.value) p.bag[p.def.parts] = v; }
    const ph = computed(() => (hasParts.value ? 'Search quests, their parts and steps by name or number…' : ({ quest: 'Search quests by name or number…', mission: 'Search missions and their steps…', knowledge: 'Search knowledge entries…', region: 'Search places (town, area, state, wilderness)…', memory: 'Search Visione memories by name or by what is said in them…', scene: 'Search by name, quest, person, place or what is said…', cutscene: 'Search by name, quest, person, place or what is said…' })[p.def.catalog]) || '');
    return { set, num, ph, parts, setParts };
  },
  template: `<div class="field sf" :class="{wide: ['keys','bosses','flags','areas','choices','timewindow','voices','heardlines','cutline'].includes(def.type)}">
    <span class="lbl" v-if="def.type !== 'bool'">{{ def.label }}<template v-if="def.type === 'bosses'"> <Help k="boss" /></template><template v-if="def.catalog === 'scene'"> <Help k="scene" /></template></span>
    <label class="check" v-if="def.type==='bool'"><input type="checkbox" :checked="modelValue" @change="set($event.target.checked)"> {{ def.label }}</label>
    <input v-else-if="def.type==='number'" type="number" :min="def.min" :max="def.max" :step="def.integer ? 1 : 'any'" :value="modelValue ?? def.default" @input="num">
    <select v-else-if="def.type==='choice'" :value="modelValue" @change="set($event.target.value)" style="max-width:320px"><option v-for="o in def.options" :key="o.value" :value="o.value">{{ o.label }}</option></select>
    <SpeakerChecks v-else-if="def.type==='speakers'" :model-value="modelValue" @update:model-value="set" />
    <PlaceField v-else-if="def.type==='keys' && def.catalog==='region'" :model-value="modelValue || []" @update:model-value="set" :placeholder="ph" :field="field" />
    <KeyPicker v-else-if="def.type==='keys'" :type="def.catalog" :model-value="modelValue || []" @update:model-value="set" :parts="parts" @update:parts="setParts" :placeholder="ph" :after-story="afterStory" />
    <BossPicker v-else-if="def.type==='bosses'" :model-value="modelValue || []" @update:model-value="set" :not="def.name === 'bossesNotBeaten'" :start="(field || '').startsWith('trigger.') || (field || '').startsWith('extraTriggers.')" />
    <FlagPicker v-else-if="def.type==='flags'" :model-value="modelValue || []" @update:model-value="set" />
    <PlaceField v-else-if="def.type==='areas'" areas :model-value="modelValue || []" @update:model-value="set" :field="field" :owner="owner" />
    <VoicesPicker v-else-if="def.type==='voices'" :model-value="modelValue || []" @update:model-value="set" :characters="bag ? bag[def.parts] || [] : []" @update:characters="setParts" />
    <CutLineSelect v-else-if="def.type==='cutline'" :model-value="modelValue || ''" @update:model-value="set" :cutscenes="bag ? bag[def.of] || [] : []" />
    <HeardLinesPicker v-else-if="def.type==='heardlines'" :model-value="modelValue || []" @update:model-value="set" />
    <ChoiceChips v-else-if="def.type==='choices'" :model-value="modelValue || []" @update:model-value="set" :def="def" :bag="bag" />
    <TimeWindow v-else-if="def.type==='timewindow'" :model-value="modelValue" @update:model-value="set" />
    <slot />
    <span class="hint" v-if="def.help && !compact">{{ def.help }}</span>
    <span class="err" v-if="error">{{ error }}</span>
    <span class="err" v-if="partsError">{{ partsError }}</span>
  </div>`,
};

// ------------------------------------------------------------------ conversations: list + editor
const DialogueEditor = {
  components: { PlayButton, SpecField, KeyPicker, SpeakerChecks, FlagPicker, CatInfo },
  props: { convId: { type: String, default: '' }, embedded: { type: Boolean, default: false } },
  emits: ['deleted', 'duplicated', 'copied'],
  setup(props, { emit, expose }) {
    const draft = ref(null);
    const status = reactive({ saving: false, msg: '', bad: false, errors: {}, warnings: [] });
    const shown = reactive({}); // condition rows the user opened but has not filled yet
    let timer = null, dirty = false, edits = 0, alive = true;
    if (!props.embedded) S.dirty = false;
    const packChoices = computed(() => S.packs.filter(p => !p.readOnly));
    const activeId = computed(() => props.convId || '');
    const conv = computed(() => S.convs.find(c => c.id === activeId.value));
    watch(conv, (c, old) => {
      if (c && draft.value && draft.value.id === c.id) {
        if (dirty) return;
        if (JSON.stringify(draft.value) === JSON.stringify(c)) return;
        const fresh = JSON.parse(JSON.stringify(c));
        carryKeys(draft.value.steps, fresh.steps);
        draft.value = fresh; status.errors = {};
        resolveLines(convLines(c)); needConvNames(c); check(c);
        return;
      }
      if (dirty && draft.value && old && draft.value.id === old.id) { clearTimeout(timer); save(draft.value); }
      draft.value = c ? JSON.parse(JSON.stringify(c)) : null; status.errors = {}; status.msg = ''; status.warnings = []; dirty = false;
      for (const k of Object.keys(shown)) delete shown[k];
      if (c && S.openCond?.id === c.id) { shown[S.openCond.name] = true; S.openCond = null; }   // made by a guide (guides.js)
      if (c) { resolveLines(convLines(c)); needConvNames(c); check(c); if (hasRecording(c)) loadRecordings(); }
    }, { immediate: true });
    const ro = computed(() => !!conv.value?.readOnly);
    watch(draft, () => {
      if (!draft.value || !conv.value || ro.value) return;
      if (JSON.stringify(draft.value) === JSON.stringify(conv.value)) return;
      dirty = true; S.dirty = true; edits++; status.msg = 'Not saved yet…'; clearTimeout(timer); timer = setTimeout(save, 600);
    }, { deep: true });
    async function check(c) {
      try { const d = await api('POST', '/api/conversations/check', c); if (draft.value?.id === c.id) status.warnings = d.warnings; } catch (e) { /* only hints */ }
    }
    async function saveNow() {
      await nextTick();
      if (!dirty || !draft.value) return;
      clearTimeout(timer); await save(draft.value);
    }
    async function flushSave() {
      if (dirty && draft.value) { clearTimeout(timer); await save(draft.value); }
    }
    expose({ flushSave });
    async function save(which) {
      const body = which || draft.value;
      if (!body) return;
      const id = body.id, sent = edits;
      status.saving = true;
      try {
        const d = await api('PUT', `/api/conversations/${id}`, body);
        const c = S.convs.find(x => x.id === id); if (c) Object.assign(c, fillConv(d.item));
        S.lastPublish = d.publish; S.oldFormat = false;
        if (draft.value?.id !== id) { if (!dirty) S.dirty = false; return; }
        status.errors = {}; status.warnings = d.warnings || []; status.bad = !d.publish.ok && !d.publish.skipped;
        if (edits !== sent) { status.msg = 'Not saved yet…'; return; }
        status.msg = d.publish.ok ? 'Saved, and saved for the game.' : (d.publish.skipped ? 'Saved (not saved for the game: turned off in Settings).' : 'Saved here. ' + d.publish.message);
        dirty = false; S.dirty = false;
      } catch (e) {
        if (draft.value?.id !== id || !alive) { if (!S.mapReturn) toast(`“${body.name}” was not saved: ${e.message}`, true); if (!alive) S.dirty = false; return; }
        status.bad = true; status.msg = e.message + ' Look for the red notes below.'; status.errors = e.data?.errors || {};
      }
      finally { status.saving = false; }
    }
    const choosePack = (e) => choosePackFor(draft.value, e);
    async function makeCopy() {
      try {
        const d = await api('POST', `/api/conversations/${activeId.value}/copy`, {});
        await loadConvs();
        if (!props.embedded) S.activeConv = d.item.id;
        emit('copied', d.item.id);
        toast(`Made your own copy in “${packName(d.item.pack)}”. Change it as you like.`);
      } catch (e) { toast(e.message, true); }
    }
    // a copy with everything the dialogue has, also what was typed a moment ago, opened right away
    const duping = ref(false);
    async function dup() {
      if (duping.value) return;
      duping.value = true;
      try {
        await saveNow();
        if (dirty) { toast('Not duplicated yet: this dialogue has something that could not be saved. Look for the red notes.', true); return; }
        const from = { id: draft.value.id, name: draft.value.name, keys: convLines(draft.value).map(s => s.lineKey) };
        const d = await api('POST', `/api/conversations/${from.id}/duplicate`);
        await loadConvs();
        S.copyOf = Object.assign({ copy: d.item.id }, from);
        if (!props.embedded) S.activeConv = d.item.id;
        emit('duplicated', d.item.id);
        toast(`Duplicated. This is the copy: “${d.item.name}”.`);
        if (!props.embedded) nextTick(() => { const el = document.querySelector('section.editor'); if (!el) return; el.scrollTop = 0; const n = el.querySelector('.title > input[type=text]'); n?.focus({ preventScroll: true }); n?.select(); });
      } catch (e) { toast(e.message, true); }
      finally { duping.value = false; }
    }
    // the note on a fresh copy, until its lines are its own (or it is closed)
    const copyNote = computed(() => (S.copyOf && !ro.value && draft.value?.id === S.copyOf.copy && convLines(draft.value).some(s => S.copyOf.keys.includes(s.lineKey)) ? S.copyOf : null));
    const copyMeets = computed(() => !!copyNote.value && !through.value.length && allTrigs.value.some(t => t.kind !== 'manual'));
    async function emptyCopy() { draft.value.steps = []; S.copyOf = null; await saveNow(); }
    async function del() {
      if (!confirm(`Delete “${draft.value.name}”? This cannot be undone.`)) return;
      const gone = activeId.value;
      clearTimeout(timer); dirty = false; S.dirty = false;
      await api('DELETE', `/api/conversations/${gone}`);
      await loadConvs();
      emit('deleted', gone);
      toast('Deleted');
    }
    const line = (s) => S.lineCache[stepKey(s)];
    const sit = reactive({ with: [...MAIN], as: 'Kliff', played: 0, vars: {}, playedOther: {}, other: true, show: false,
      setVar(n, text) { const t = String(text ?? '').trim(); if (!t) delete this.vars[n]; else if (/^yes$/i.test(t)) this.vars[n] = true; else if (!isNaN(Number(t))) this.vars[n] = Number(t); else this.vars[n] = t; } });
    const hasLogic = computed(() => { let y = false; CDBLogic.walkSteps(draft.value?.steps, (s) => { if (isBranch(s) || s.if != null) y = true; }); return y; });
    const heardPath = computed(() => (draft.value ? CDBLogic.walkPath(draft.value, sit) : { lines: [], ways: [], skipped: [], end: null }));
    const total = computed(() => heardPath.value.lines.reduce((a, x) => a + (x.step.pauseBeforeMs || 0) + (x.step.durationMs || recOf(x.step)?.durationMs || 0), 0));
    const required = computed(() => CDBLogic.requiredSpeakers(draft.value?.steps));
    const stops = computed(() => Object.fromEntries((draft.value ? CDBLogic.stopWarnings(draft.value) : []).map(w => [w.path, w])));
    function place(list, i, st) {
      if (i < 0) { if (!lineCount(draft.value)) st.pauseBeforeMs = 0; list.push(st); }
      else { const old = list[i]; list[i] = Object.assign({}, st, { pauseBeforeMs: old.pauseBeforeMs }, old.if != null ? { if: old.if } : {}, old.do ? { do: old.do } : {}); }
    }
    function pick(list, i) {
      if (ro.value) return;
      const where = pathOfList(draft.value, list);
      S.picker = { title: i < 0 ? 'Add a line' : `Change line ${i + 1}`, onPick: (l) => {
        S.lineCache[l.voice + '|' + l.key] = l;
        place(list, i, newStepFromLine(l, draft.value));
        if (l.custom && !S.recordings.some(r => r.lineKey === l.key)) loadRecordings();
        S.picker = null;
        expansionAdded(l);
        saveNow();
      }, onWrite: (w) => { S.picker = null; writeLine(where, i, w); } };
    }
    function addBranch(list) {
      const way = { if: {}, label: '', steps: [] };
      list.push({ type: 'branch', branches: [way], ifNone: 'stop' });
      ctx.open[keyOf(way) + ':if'] = true;
      nextTick(() => { const els = document.querySelectorAll('.branch'); els[els.length - 1]?.scrollIntoView({ block: 'nearest' }); });
    }
    function playAll() {
      if (player.seq) { stopAll(); return; }
      const p = heardPath.value;
      if (p.end && !p.lines.length) toast('In this situation nothing is heard: ' + p.end.why + '.', true);
      playSequence(p.lines.map(x => ({ line: x.step.soundFormat ? null : line(x.step), rec: recOf(x.step), pauseBeforeMs: x.step.pauseBeforeMs, durationMs: x.step.durationMs, path: x.path })));
    }
    const recNotInstalled = computed(() => {
      const seen = new Set(), out = [];
      for (const s of convLines(draft.value)) {
        const r = recOf(s); if (!r || seen.has(r.id)) continue; seen.add(r.id);
        const st = S.recInstall[r.lineKey];
        if (st === 'missing' || st === 'changed') out.push({ r, st });
      }
      return out;
    });
    const openRecordings = () => { S.packFocus = { install: true }; S.tab = 'packs'; };
    const silent = computed(() => {
      const seen = new Set(), out = [];
      for (const s of convLines(draft.value)) { const r = recOf(s); if (r && r.noSound && !seen.has(r.id)) { seen.add(r.id); out.push(r); } }
      return out;
    });
    async function missingVoices() { if (dirty) { clearTimeout(timer); await save(draft.value); } S.voiceMissing = { conversation: draft.value.id }; }
    async function voiceFor(r) { if (!r) return; if (dirty) { clearTimeout(timer); await save(draft.value); } S.voiceLine = { rec: r, conversation: draft.value.id }; }
    function writeLine(path = 'steps', i = -1, w = null) {
      const where = typeof path === 'string' && path ? path : 'steps';
      const list = atPath(draft.value, where) || draft.value.steps;
      const last = [...(list.length ? list : convLines(draft.value))].reverse().find(s => MAIN.includes(s.speaker));
      const replaced = i >= 0 && list[i] && MAIN.includes(list[i].speaker) ? list[i].speaker : '';
      const id = draft.value.id;
      S.writeLine = { pack: draft.value.pack, conversation: id, caption: w?.text || '',
        speaker: w?.speaker || replaced || (last ? MAIN.find(n => n !== last.speaker) : 'Kliff'),
        onDone: async (rec) => {
          const st = await api('GET', `/api/recordings/${rec.id}/step?lang=${encodeURIComponent(S.info?.settings?.textLang || 'eng')}`);
          if (draft.value?.id !== id) return;
          const step = newStepFromLine({ custom: true, id: rec.id, key: rec.lineKey, voice: st.voice, step: st });
          const here = atPath(draft.value, where) || draft.value.steps;
          place(here, i >= 0 && here[i] && !isBranch(here[i]) ? i : -1, step);
          await saveNow();
        } };
    }
    const expHere = computed(() => convExpansionCount(draft.value));
    function reviewExpansion() { openExpansion({ kind: 'conversation', id: draft.value.id, name: draft.value.name }); }
    const ctx = reactive({
      open: {}, drag: null, over: '', line, recOf, recCaption, copy, stepWarn: (s) => stepWarn(s), pick, writeLine, addBranch,
      expansion: (s) => stepExpansion(s),
      // the other dialogues and the rotations that say a custom line of this one
      alsoIn: (r) => { if (!r) return []; const u = lineUse(lineRefOfRec(r)); return u.conversations.filter(c => c.id !== draft.value?.id).concat(u.rotations, u.viaPack).map(x => x.name); },
      get editing() { return !!S.lineEditing; },
      playRec: (r) => playRecording(r), voiceFor: (r) => voiceFor(r), err: (k) => status.errors[k],
      get errors() { return status.errors; }, get owner() { return owner.value; },
      get warnings() { return status.warnings; }, get stops() { return stops.value; },
      get path() { if (!sit.show || !hasLogic.value) return null; const p = heardPath.value; return { on: new Set(p.lines.map(x => x.path)), ways: Object.fromEntries(p.ways.map(w => [w.path, w.key])) }; },
    });
    const leftOutHere = computed(() => (S.lastPublish?.leftOut || []).filter(x => x.id === draft.value?.id));
    const allTrigs = computed(() => draft.value ? CDBLogic.convTriggers(draft.value) : []);
    const trigDef = computed(() => trigDefOf(draft.value?.trigger?.kind));
    const trigGroups = computed(() => (S.info.triggerGroups || []).map(g => ({ g, items: S.info.triggers.filter(t => t.group === g.name && (t.kind !== 'rotation' || draft.value?.trigger?.kind === 'rotation') && startOffered(t, draft.value?.trigger?.kind === t.kind)) })).filter(x => x.items.length));
    const extraTrigGroups = computed(() => (S.info.triggerGroups || []).map(g => ({ g, items: S.info.triggers.filter(t => t.group === g.name && !['manual', 'rotation'].includes(t.kind) && startOffered(t, allTrigs.value.some(x => x.kind === t.kind))) })).filter(x => x.items.length));
    const canAddStart = computed(() => !!draft.value && !ro.value && !['manual', 'rotation'].includes(draft.value.trigger?.kind) && allTrigs.value.length < CDBLogic.MAX_TRIGGERS);
    function setTrigger(kind) {
      draft.value.trigger = makeTrig(kind, draft.value.trigger);
      // a start never changes the chance or the wait: those are the writer's alone (100 %, no wait until they say so)
      if (kind === 'manual' || kind === 'rotation') draft.value.extraTriggers = [];
      if (kind === 'rotation' && !draft.value.rotation && S.rotations.length === 1) draft.value.rotation = S.rotations[0].id;
    }
    function addExtraStart(kind) {
      if (!kind || !canAddStart.value) return;
      if (!Array.isArray(draft.value.extraTriggers)) draft.value.extraTriggers = [];
      draft.value.extraTriggers.push(makeTrig(kind, null));
    }
    function setExtraTrigger(idx, kind) {
      draft.value.extraTriggers[idx] = makeTrig(kind, draft.value.extraTriggers[idx]);
    }
    function removeStart(idx) {
      if (!draft.value.extraTriggers?.length) return;
      if (idx === 0) {
        draft.value.trigger = draft.value.extraTriggers[0];
        draft.value.extraTriggers.splice(0, 1);
      } else {
        draft.value.extraTriggers.splice(idx - 1, 1);
      }
    }
    const owner = computed(() => draft.value ? { kind: 'conv', id: draft.value.id, label: draft.value.name, item: draft.value } : null);
    const through = computed(() => rotationsOf(conv.value));
    const roles = computed(() => (draft.value && conv.value ? convRoles(conv.value, allTrigs.value) : []));
    const startCounts = computed(() => roles.value.some(x => x.role !== 'backup'));
    const ownKept = computed(() => (conv.value ? ownWhenKeptIn(conv.value) : []));
    const viaPack = computed(() => through.value.some(r => !r.direct));
    const prioFirstHere = computed(() => prioNotes().filter(w => w.conversation && w.conversation === draft.value?.id));
    const prioRaised = computed(() => (draft.value ? packRowRaises(conv.value, draft.value.priority) : []));
    watch(() => [S.prioFocus, draft.value?.id], () => {
      if (!S.prioFocus || S.prioFocus !== draft.value?.id) return;
      S.prioFocus = '';
      nextTick(() => { const el = document.querySelector('.field.prio input'); el?.scrollIntoView({ block: 'center' }); el?.focus(); });
    }, { immediate: true });
    const fresh = computed(() => !!S.justMade && draft.value?.id === S.justMade && draft.value.trigger.kind === 'manual' && !through.value.length);
    watch(() => [S.justMade, draft.value?.id], () => { if (fresh.value) nextTick(() => document.querySelector('[data-tour=when]')?.scrollIntoView({ block: 'start' })); }, { immediate: true });
    watch(() => draft.value?.trigger?.kind, (k) => { if (k && k !== 'manual' && S.justMade === draft.value?.id) S.justMade = ''; });
    async function joinRotation(e) {
      const v = e.target.value; e.target.value = '';
      if (!v) return;
      if (dirty) { clearTimeout(timer); await save(draft.value); }
      let rid = v;
      try {
        if (v === '__new') {
          const name = prompt('Name of the new rotation (for example “Road chatter” or “Things Oongka mutters”):', 'Lines now and then');
          if (!name) return;
          const d = await api('POST', '/api/rotations', { name, members: [draft.value.id] });
          applyAll(d);
          toast(`Made the rotation “${d.item.name}” with this dialogue in it. It plays about every 8 to 15 minutes; change that on the Rotations tab.`);
          return;
        }
        const d = await api('POST', `/api/rotations/${rid}/members`, { add: [{ type: 'conversation', id: draft.value.id }] });
        applyAll(d);
        const x = roleIn(draft.value, d.item.id, allTrigs.value);
        toast(`Put into “${d.item.name}”. ` + roleSentence(draft.value, Object.assign({ name: d.item.name }, x), draft.value.trigger), false, 9000);
      } catch (err) { toast(err.message, true); }
    }
    async function leaveRotation(r) {
      try {
        const d = await api('POST', `/api/rotations/${r.id}/members`, { remove: [{ type: 'conversation', id: draft.value.id }] });
        const pid = packThatBringsIn(rotationById(r.id), { type: 'conversation', id: draft.value.id });
        applyAll(d);
        if (pid) toast(stillInText(draft.value.name, r.name, pid), false, 9000);
        else toast(`Taken out of “${r.name}”. Its own start applies again.`);
      } catch (e) { toast(e.message, true); }
    }
    function openRotation(id) { S.activeRotation = id; S.tab = 'rotations'; }
    function useMyPosition(idx = 0) {
      const pos = S.game.now?.position;
      if (!Array.isArray(pos)) { toast('The game has not reported where you stand.', true); return; }
      const target = idx === 0 ? draft.value.trigger : draft.value.extraTriggers?.[idx - 1];
      if (!target) return;
      Object.assign(target, { x: Math.round(pos[0] * 10) / 10, y: Math.round(pos[1] * 10) / 10, z: Math.round(pos[2] * 10) / 10 });
      delete target.anyHeight;
    }
    function stepWarn(s) {
      if (s.soundFormat) {
        const r = recOf(s);
        if (!r) return S.recReady ? 'This line was deleted. Take it out, or click it to pick another line.' : '';
        if (r.noSound) return 'No voice yet: this dialogue goes to the game once every line in it has its voice.';
        if (r.packOn === false) return `Its pack “${r.packName}” is switched off. Switch the pack on to hear this line in the game.`;
        const other = r.person && convLines(draft.value).map(recOf).find(o => o?.person && o.person.toLowerCase() !== r.person.toLowerCase());
        if (other) return `Only one person from the game speaks in a dialogue: whoever it answers. That one says the lines of both ${r.person} and ${other.person}.`;
        return '';
      }
      const l = line(s);
      if (!l) return 'This line was not found in the line list (maybe a game patch changed it).';
      if (s.speaker === 'heard') return l.bridge ? `This is recorded in ${BRIDGE_NAMES[l.bridge]}'s voice; whoever the dialogue answers would speak with it.` : '';
      if (!l.bridge) return `Said by ${l.speaker}. Anyone but Kliff, Oongka and Damiane speaks only in a dialogue that starts when someone says something: pick ${l.speaker} as the one who says this line there. Like this it will probably not play.`;
      if (s.speaker !== 'controlled' && s.speaker !== l.bridge) return `This is ${BRIDGE_NAMES[l.bridge]}'s line; ${BRIDGE_NAMES[s.speaker]} does not say it.`;
      if (s.speaker === 'controlled') return `This is ${BRIDGE_NAMES[l.bridge]}'s line; it only fits if you are playing ${BRIDGE_NAMES[l.bridge]}.`;
      return '';
    }
    const condDefs = computed(() => S.info.conditions);
    const cd = (n) => condDefs.value.find(c => c.name === n);
    const FIXED = ['present', 'absent', 'playingAs', 'questsDone', 'questsNotDone'];
    const extraRows = computed(() => condTop(condDefs.value).filter(c => !FIXED.includes(c.name) && (shown[c.name] || condRowUsed(draft.value, c))));
    const addable = computed(() => condTop(condDefs.value).filter(c => !FIXED.includes(c.name) && !extraRows.value.includes(c) && condOffered(c)));
    const whenExtra = ref(null);
    const otherConvs = computed(() => S.convs.filter(c => c.id !== draft.value?.id));
    function addCond(name) {
      if (!name) return;
      if (name === 'var') whenExtra.value?.addVar();
      else if (name === 'played:this') whenExtra.value?.addPlayed('this');
      else if (name === 'played:other') whenExtra.value?.addPlayed('other');
      else shown[name] = true;
    }
    function removeCond(c) { clearCond(draft.value.when, c); delete shown[c.name]; }
    const saidScenes = computed(() => draft.value?.when?.duringScenes || []);
    const cutsOf = (kind) => [...new Set(allTrigs.value.flatMap(t => t.kind === kind ? (t.cutscenes || []) : []))];
    const saidCuts = computed(() => cutsOf('cutscene_ended')), inCuts = computed(() => cutsOf('in_cutscene'));
    const saidMems = computed(() => [...new Set(allTrigs.value.flatMap(t => t.kind === 'visione_memory' ? (t.memories || []) : []).concat(draft.value?.when?.lastVisioneIs || []))]);
    const addableGroups = computed(() => condGroupsOf(addable.value));
    const afterStory = computed(() => {
      const so = (draft.value?.when?.questsDone || []).map(k => catItem('quest', k)?.storyOrder || 0);
      return so.length ? Math.max(...so) || undefined : undefined;
    });
    const storyText = computed(() => storyWindowText(draft.value));
    const canPlayConv = computed(() => supports('play_conversation'));
    function playInGame() { sendToGame('play_conversation', { conversationId: draft.value.id }, `dialogue “${draft.value.name}”`); }
    const testsOwnStart = computed(() => !!roles.value[0] && roles.value[0].role !== 'backup' && !ownStartMissing());
    function testTrigger(idx = 0) {
      const r = through.value[0];
      if (r && !testsOwnStart.value) {
        sendToGame('test_trigger', { rotationId: r.id }, `act as if the moment of the rotation “${r.name}” came`);
        return;
      }
      const payload = { conversationId: draft.value.id };
      if (idx > 0) payload.triggerIndex = idx;
      sendToGame('test_trigger', payload, idx > 0 ? `act as if start ${idx + 1} of “${draft.value.name}” came` : `act as if the moment of “${draft.value.name}” came`);
    }
    const err = (k) => status.errors[k];
    const warnFor = (prefix) => status.warnings.filter(w => !w.fit && w.field.startsWith(prefix));   // "fit": JustHeard says it
    const flush = () => { if (dirty && draft.value) { clearTimeout(timer); fetch(`/api/conversations/${draft.value.id}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft.value) }); dirty = false; } };
    window.addEventListener('beforeunload', flush);
    onBeforeUnmount(() => { alive = false; window.removeEventListener('beforeunload', flush); if (dirty) { clearTimeout(timer); save(draft.value); } });
    return { props, trigGroups, extraTrigGroups, allTrigs, canAddStart, addExtraStart, setExtraTrigger, removeStart, trigDefOf, multiTriggerMissing,
      GUIDE_OF_START, owner, through, roles, startCounts, ownKept, testsOwnStart, roleSentence, ownStartMissing, viaPack, prioFirstHere, prioRaised, joinRotation, leaveRotation, openRotation, rotationMembers,
      ro, packChoices, choosePack, makeCopy, packName, packById, fresh, openPack, andList,
      S, draft, status, dup, duping, copyNote, copyMeets, emptyCopy, del, line, total, secs, pick, playAll, player,
      trigDef, setTrigger, useMyPosition, stepWarn, canPlayConv, playInGame, testTrigger, BRIDGE_NAMES, MAIN, copy, supports, save,
      cd, extraRows, addable, addableGroups, whenExtra, otherConvs, addCond, removeCond, afterStory, storyText, err, warnFor, notInGame, trigNeeds, ruleSummary, gameKnown,
      condParts, condOffered, condUsed, condNotListed, saidMems, saidCuts, inCuts, openCutscene, cutsOn, saidScenes,
      recOf, recCaption, playRecording, hasRecording, recNotInstalled, openRecordings, ICON_PLAY, ICON_STOP,
      silent, missingVoices, voiceFor, writeLine, catLabel,
      ctx, sit, hasLogic, heardPath, required, addBranch, lineCount, openVars, leftOutHere,
      expHere, reviewExpansion, expCountText };
  },
  template: `
    <component :is="props.embedded ? 'div' : 'section'" class="editor" :class="{embedded: props.embedded}" v-if="draft">
      <div class="note info ro-note" v-if="ro">This dialogue comes with the Original Pack, so it cannot be changed here. Make your own copy to change it; the copy goes into your pack “{{ packName(S.defaultPack) }}”.
        <div class="row-actions"><button class="btn sm primary" @click="makeCopy"><Icon name="copy" />Make my own copy</button></div></div>
      <fieldset class="ro-set" :disabled="ro">
      <div class="title">
        <input type="text" v-model="draft.name" aria-label="Dialogue name" :title="draft.name" :readonly="ro">
        <label class="check"><input type="checkbox" class="switch" v-model="draft.enabled"> Switched on</label>
        <span class="pack" data-tour="pack"><Icon name="layers" /><label for="cdb-pack">Saved in</label>
          <select id="cdb-pack" :value="draft.pack" @change="choosePack" :title="'Saved in the pack “' + packName(draft.pack) + '”: it is switched on or off and shared with that pack'">
            <option v-if="ro" :value="draft.pack">{{ packName(draft.pack) }}</option>
            <option v-for="p in packChoices" :key="p.id" :value="p.id">{{ p.name }}{{ p.tier === 'cdbanter' ? ' (Original Pack)' : '' }}{{ p.on ? '' : ' (off)' }}</option>
            <option value="__new">New pack…</option>
          </select>
          <button type="button" class="btn ghost icon sm" @click="openPack(draft.pack, '')" :title="'Open the pack “' + packName(draft.pack) + '” on the Packs tab'" aria-label="Open the pack"><Icon name="link" /></button><Help k="pack" /></span>
        <button type="button" class="btn sm dupthis" v-if="!ro" @click="dup" :disabled="duping" title="A copy with the same start, conditions, lines and place in its rotation"><Icon name="copy" />Duplicate this dialogue</button>
        <span class="saved" :class="{bad: status.bad, pending: status.saving || status.msg === 'Not saved yet…'}" role="status">{{ status.saving ? 'Saving…' : status.msg }}</span>
      </div>
      <div class="err" v-if="err('pack')">{{ err('pack') }}</div>
      <div class="note" v-if="packById(draft.pack)?.on === false">The pack “{{ packName(draft.pack) }}” is switched off, so this dialogue is not sent to the game. Switch the pack on on the <a href="#" @click.prevent="openPack(draft.pack, '')">Packs tab</a>.</div>
      <p class="summary">{{ ruleSummary(draft) }}</p>
      <div class="note" v-for="x in leftOutHere" :key="x.why">Not in the game's file right now: {{ x.why }}.</div>
      </fieldset>
      <div class="card" data-tour="steps">
        <h3>Lines <span class="small" style="white-space:nowrap">{{ lineCount(draft) }}<template v-if="hasLogic"> · about {{ secs(total) }} on the way below</template><template v-else> · about {{ secs(total) }} in total</template></span><span class="sec-actions">
          <button class="btn" @click="playAll" :disabled="!lineCount(draft)"><Icon :name="player.seq ? 'stop' : 'play'" />{{ player.seq ? 'Stop' : (hasLogic ? 'Listen to this way' : 'Listen to the whole dialogue') }}</button>
          <button class="btn" @click="writeLine()" v-if="!ro" title="A new custom line in this dialogue's pack: write its words now, make its voice now or later"><Icon name="pencil" />Write a line</button>
          <button class="btn primary" @click="pick(draft.steps, -1)" v-if="!ro"><Icon name="plus" />Add a line</button></span></h3>
        <div class="note info copynote" v-if="copyNote"><b>This is a copy of “{{ copyNote.name }}”.</b>
          It has the same start and conditions{{ through.length ? ', and it is in ' + andList(through.map(r => '“' + r.name + '”')) + ' with the same settings' : '' }}. Its lines are still the same too: click one to choose another, or take them out and write new ones.
          <template v-if="copyMeets"> Both start at the same moment: one of them is picked at random, and the other is skipped or follows it. To make them take turns, put both in one rotation.</template>
          <div class="row-actions"><button class="btn sm" @click="emptyCopy">Take its lines out</button><button class="btn sm ghost" @click="S.copyOf = null">Keep them</button></div></div>
        <div class="note expnote" v-if="expHere">{{ expCountText(expHere, 'here') }}
          <div class="row-actions" v-if="!ro"><button class="btn sm" @click="reviewExpansion"><Icon name="swap" />Replace with new voice lines…</button></div></div>
        <div class="note" v-if="silent.length && !ro">{{ silent.length === 1 ? 'One custom line here has' : silent.length + ' custom lines here have' }} no voice yet, so this dialogue is not sent to the game until they do.
          <div class="row-actions"><button class="btn sm primary" @click="missingVoices"><Icon name="wave" />Make the missing voices…</button></div></div>

        <div class="note" v-if="recNotInstalled.length && !ro">
          <template v-for="(x, k) in recNotInstalled" :key="x.r.id">{{ k ? ' ' : '' }}“{{ x.r.name }}” {{ x.st === 'changed' ? 'was changed since you last installed it' : 'is not installed in the game' }}.</template>
          On the <a href="#" @click.prevent="openRecordings">Packs tab</a>, open <b>Install into the game</b> and install (with the game closed), then mount in the mod manager.
        </div>
        <details class="memsaid" v-if="saidMems.length">
          <summary><Icon name="chevron-right" />What is said in {{ saidMems.length === 1 ? 'the memory' : 'the ' + saidMems.length + ' memories' }} it reacts to
            <span class="memsaid-names">{{ saidMems.map(k => catLabel('memory', k)).join(', ') }}</span></summary>
          <div class="memsaid-body">
            <section v-for="k in saidMems" :key="k" class="memsaid-one"><CatInfo type="memory" :k="k" /></section>
          </div>
        </details>
        <details class="memsaid" v-if="saidCuts.length">
          <summary><Icon name="chevron-right" />What happens in {{ saidCuts.length === 1 ? 'the cutscene' : 'the ' + saidCuts.length + ' cutscenes' }} it follows
            <span class="memsaid-names">{{ saidCuts.map(k => catLabel('cutscene', k)).join(', ') }}</span></summary>
          <div class="memsaid-body">
            <section v-for="k in saidCuts" :key="k" class="memsaid-one"><CatInfo type="cutscene" :k="k" /></section>
          </div>
        </details>
        <details class="memsaid" v-if="inCuts.length">
          <summary><Icon name="chevron-right" />What happens in {{ inCuts.length === 1 ? 'the cutscene' : 'the ' + inCuts.length + ' cutscenes' }} it is heard in
            <span class="memsaid-names">{{ inCuts.map(k => catLabel('cutscene', k)).join(', ') }}</span></summary>
          <div class="memsaid-body">
            <section v-for="k in inCuts" :key="k" class="memsaid-one"><button class="btn sm" v-if="cutsOn()" @click="openCutscene(k)"><Icon name="film" />Show it on the time line</button><CatInfo type="cutscene" :k="k" during /></section>
          </div>
        </details>
        <details class="memsaid" v-if="saidScenes.length">
          <summary><Icon name="chevron-right" />What happens in {{ saidScenes.length === 1 ? 'the scene' : 'the ' + saidScenes.length + ' scenes' }} it plays in
            <span class="memsaid-names">{{ saidScenes.map(k => catLabel('scene', k)).join(', ') }}</span></summary>
          <div class="memsaid-body">
            <section v-for="k in saidScenes" :key="k" class="memsaid-one"><CatInfo type="scene" :k="k" /></section>
          </div>
        </details>
        <div v-if="!draft.steps.length" class="muted">No lines yet. Press <b>Add a line</b> to pick a game line or a custom line (when the search finds nothing, you can write the line right there), <b>Write a line</b> to write a new one, or press <b>Add</b> on any line on the Lines tab. A dialogue may have just one line.</div>
        <ListenAs v-if="hasLogic" :conv="draft" :sit="sit" :path="heardPath" />
        <StepList :steps="draft.steps" path="steps" :ctx="ctx" :ro="ro" />
        <div class="row-actions step-foot" v-if="!ro">
          <button class="btn sm" @click="pick(draft.steps, -1)"><Icon name="plus" />Add a line</button>
          <button class="btn sm" @click="writeLine()" title="A new custom line in this dialogue's pack: write its words now, make its voice now or later"><Icon name="pencil" />Write a line</button>
          <button class="btn sm" @click="addBranch(draft.steps)" title="Split the dialogue: different lines depending on who is with you, a variable, how often it played…"><Icon name="branch" />Add a branch</button>
          <Help k="branch" />
          <span class="hint" v-if="draft.steps.length">The wait is the silence before a line. Drag the numbers to move a line, also into or out of a branch. <Icon name="funnel" /> makes a line play only if something holds; <Icon name="variable" /> changes a variable when it is said.</span>
        </div>
      </div>
      <fieldset class="ro-set" :disabled="ro">

      <div class="card" data-tour="when">
        <h3>When does it start <Help k="start" /></h3>
        <div class="note" v-if="fresh">This dialogue plays only when you start it by hand until you pick when it starts. For a line now and then, pick <b>Now and then, anywhere</b> below, or put it in a rotation.</div>
        <div class="inrot" v-if="through.length">
          <div class="inrot-head"><Icon name="rotate" />
            <span>In {{ through.length > 1 ? 'the rotations' : 'the rotation' }} <template v-for="(r, k) in through" :key="r.id">{{ k ? (k === through.length - 1 ? ' and ' : ', ') : '' }}<a href="#" @click.prevent="openRotation(r.id)">“{{ r.name }}”</a></template><template v-if="viaPack"> (as part of its pack “{{ packName(draft.pack) }}”)</template>; how it plays there:</span></div>
          <div class="row-actions" v-if="!ro">
            <button v-for="r in through.filter(r => r.direct)" :key="r.id" class="btn sm" @click="leaveRotation(r)"><Icon name="x" />Take it out of “{{ r.name }}”</button>
          </div>
          <p class="plain inrot-role" v-for="x in roles" :key="x.id" :data-role="x.role">{{ roleSentence(draft, x, draft.trigger) }}</p>
          <div class="hint" v-if="viaPack">It is in {{ andList(through.filter(r => !r.direct).map(r => '“' + r.name + '”')) }} through the whole pack “{{ packName(draft.pack) }}”. To take it out, take that pack out of the rotation, or move this dialogue to another pack (“Saved in” at the top).</div>
          <div class="hint">Its start below decides how it plays in a rotation: by hand, or the same start as the rotation’s, makes it one of the backups the rotation picks; the same kind of start made for a particular moment (one memory, one place…) plays first at that moment, ahead of the backups; another kind of start plays at its own moment. Its chance and “how often” count too, and what it does afterwards still happens.</div>
          <div class="hint" v-if="ownStartMissing() && startCounts">The plugin last seen in your game still plays it only when the rotation picks it, until the Crimson Dialogue plugin is updated.</div>
        </div>
        <div class="kept">
        <div :class="{'start-card': draft.extraTriggers.length > 0}">
        <div class="start-head" v-if="draft.extraTriggers.length">
          <span class="start-num">Start 1</span>
          <span class="spacer"></span>
          <button type="button" class="btn ghost sm" v-if="supports('test_trigger') && (!through.length || testsOwnStart)" @click="testTrigger(0)" title="The game acts as if this start came">Test this start</button>
          <button type="button" class="btn ghost sm" v-if="!ro" @click="removeStart(0)"><Icon name="x" />Remove</button>
        </div>
        <label class="field"><span>What starts it</span>
          <select :value="draft.trigger.kind" @change="setTrigger($event.target.value)" style="max-width:440px">
            <optgroup v-for="x in trigGroups" :key="x.g.name" :label="x.g.label">
              <option v-for="t in x.items" :key="t.kind" :value="t.kind">{{ t.label }}{{ notInGame(t.needs.replace('{interaction}', 'pet')) ? ' (support unconfirmed)' : '' }}</option>
            </optgroup>
          </select>
          <span class="err" v-if="err('trigger.kind')">{{ err('trigger.kind') }}</span>
        </label>
        <div class="small muted" v-if="trigDef">{{ trigDef.help }} <GuideLink :g="GUIDE_OF_START[draft.trigger.kind]" /></div>
        <div class="small faint" v-if="!draft.extraTriggers.length && draft.trigger.kind !== 'interval' && draft.trigger.kind !== 'rotation' && draft.trigger.kind !== 'idle'">For a line that needs no special occasion, pick <b>Now and then, anywhere</b> (or put it in a rotation).</div>
        <div class="fields" v-if="trigDef && trigDef.fields.length">
          <SpecField v-for="fd in trigDef.fields.filter(f => !f.partOf)" :key="fd.name" :def="fd" v-model="draft.trigger[fd.name]" :error="err('trigger.'+fd.name)" compact :field="'trigger.' + fd.name" :owner="owner" :bag="draft.trigger" :parts-error="fd.parts ? err('trigger.' + fd.parts) : ''" />
        </div>
        <JustHeard v-if="draft.trigger.kind === 'line_heard'" :t="draft.trigger" :off="ro" />
        <div class="plain" v-if="draft.trigger.kind==='interval' && draft.trigger.minMinutes !== '' && draft.trigger.maxMinutes !== ''">
          So: it plays by itself wherever the player is, then waits between {{ draft.trigger.minMinutes }} and {{ draft.trigger.maxMinutes }} minutes of play before it may play again. The exact wait is picked at random each time.
        </div>
        <div v-if="draft.trigger.kind==='near_point'">
          <button type="button" class="btn sm" :disabled="!Array.isArray(S.game.now?.position)" @click="useMyPosition(0)">Use where I stand in the game now</button>
          <SpotPicker :trigger="draft.trigger" :disabled="ro" />
        </div>
        <div class="warn" v-for="w in warnFor('trigger.')" :key="w.message">{{ w.message }}</div>
        </div>
        <template v-for="(et, ei) in draft.extraTriggers" :key="ei">
          <div class="start-or">or</div>
          <div class="start-card">
            <div class="start-head">
              <span class="start-num">Start {{ ei + 2 }}</span>
              <span class="spacer"></span>
              <button type="button" class="btn ghost sm" v-if="supports('test_trigger') && supports('multi_trigger') && (!through.length || testsOwnStart)" @click="testTrigger(ei + 1)" title="The game acts as if this start came">Test this start</button>
              <button type="button" class="btn ghost sm" v-if="!ro" @click="removeStart(ei + 1)"><Icon name="x" />Remove</button>
            </div>
            <label class="field"><span>What starts it</span>
              <select :value="et.kind" @change="setExtraTrigger(ei, $event.target.value)" style="max-width:440px">
                <optgroup v-for="x in extraTrigGroups" :key="x.g.name" :label="x.g.label">
                  <option v-for="t in x.items" :key="t.kind" :value="t.kind">{{ t.label }}{{ notInGame(t.needs.replace('{interaction}', 'pet')) ? ' (support unconfirmed)' : '' }}</option>
                </optgroup>
              </select>
              <span class="err" v-if="err('extraTriggers.' + ei + '.kind')">{{ err('extraTriggers.' + ei + '.kind') }}</span>
            </label>
            <div class="small muted" v-if="trigDefOf(et.kind)">{{ trigDefOf(et.kind).help }}</div>
            <div class="fields" v-if="trigDefOf(et.kind) && trigDefOf(et.kind).fields.length">
              <SpecField v-for="fd in trigDefOf(et.kind).fields.filter(f => !f.partOf)" :key="fd.name" :def="fd" v-model="et[fd.name]" :error="err('extraTriggers.' + ei + '.' + fd.name)" compact :field="'extraTriggers.' + ei + '.' + fd.name" :owner="owner" :bag="et" :parts-error="fd.parts ? err('extraTriggers.' + ei + '.' + fd.parts) : ''" />
            </div>
            <JustHeard v-if="et.kind === 'line_heard'" :t="et" :off="ro" />
            <div class="plain" v-if="et.kind==='interval' && et.minMinutes !== '' && et.maxMinutes !== ''">
              So: it plays by itself wherever the player is, then waits between {{ et.minMinutes }} and {{ et.maxMinutes }} minutes of play before it may play again. The exact wait is picked at random each time.
            </div>
            <div v-if="et.kind==='near_point'">
              <button type="button" class="btn sm" :disabled="!Array.isArray(S.game.now?.position)" @click="useMyPosition(ei + 1)">Use where I stand in the game now</button>
              <SpotPicker :trigger="et" :disabled="ro" />
            </div>
            <div class="warn" v-for="w in warnFor('extraTriggers.' + ei + '.')" :key="w.message">{{ w.message }}</div>
          </div>
        </template>
        <div class="err" v-if="err('extraTriggers')">{{ err('extraTriggers') }}</div>
        <div class="row-actions addstart" v-if="canAddStart">
          <select @change="addExtraStart($event.target.value); $event.target.value=''" aria-label="Add another start">
            <option value="">+ Add another start…</option>
            <optgroup v-for="x in extraTrigGroups" :key="x.g.name" :label="x.g.label">
              <option v-for="t in x.items" :key="t.kind" :value="t.kind">{{ t.label }}{{ notInGame(t.needs.replace('{interaction}', 'pet')) ? ' (support unconfirmed)' : '' }}</option>
            </optgroup>
          </select>
          <span class="small faint" v-if="!draft.extraTriggers.length">any of its starts can play it (still only once when both happen)</span>
        </div>
        <div class="hint" v-if="multiTriggerMissing() && draft.extraTriggers.length">The plugin last seen in your game still plays only its first start, until the Crimson Dialogue plugin is updated.</div>
        <div class="note" v-if="notInGame(trigNeeds(draft)) && (!through.length || startCounts)">{{ trigNeeds(draft).startsWith('trigger:bounty_') ? 'Outlaw transport support is unconfirmed.' : 'Petting support is unconfirmed.' }} Start the game with the updated plugin to check this action. Your dialogue will still be saved.</div>
        </div>
        <div class="row-actions joinrot" v-if="!ro">
          <span class="small muted">{{ through.length ? 'Also put it in another rotation' : 'Or let a rotation decide when it plays' }} <Help k="rotation" /></span>
          <select @change="joinRotation" aria-label="Put it in a rotation">
            <option value="">Put it in a rotation…</option>
            <option v-for="r in S.rotations.filter(r => !r.readOnly && !through.some(t => t.id === r.id))" :key="r.id" :value="r.id">{{ r.name }} ({{ rotationMembers(r.id).length }} in it)</option>
            <option value="__new">New rotation…</option>
          </select>
        </div>
      </div>

      <div class="card kept" :class="{on: through.length && !ownKept.length}" data-tour="onlyif">
        <h3>Only if… <Help k="onlyif" /><span class="small muted">{{ !through.length ? 'everything here must be true at that moment; leave a part empty if it does not matter'
          : ownKept.length === through.length ? 'everything here must be true at that moment, and the rotation’s own “only if” too'
          : ownKept.length ? 'counts in ' + andList(ownKept.map(r => '“' + r.name + '”')) + ' (its row there keeps it), not in the others; the rotation’s own “only if” counts too'
          : 'not used while it is in a rotation, unless its row there keeps it (“Only when…” on its row); the rotation’s own “only if” counts' }}</span></h3>
        <div class="cond-grid">
          <span class="lbl">With the player</span><div><SpeakerChecksLocked v-model="draft.when.present" :locked="required" /><span class="small faint"> (in your party, summoned and within 80 m)</span><div class="err" v-if="err('when.present')">{{ err('when.present') }}</div>
            <div class="small faint" v-if="required.length">{{ andList(required.map(n => BRIDGE_NAMES[n])) }} {{ required.length > 1 ? 'speak lines' : 'speaks a line' }} that always {{ required.length > 1 ? 'play' : 'plays' }}, so it starts by itself only with {{ required.length > 1 ? 'them' : BRIDGE_NAMES[required[0]] }} there; started by hand without {{ required.length > 1 ? 'them' : BRIDGE_NAMES[required[0]] }}, it stops at the first such line. Give a line “Only if…” <Icon name="funnel" />, or put it in a branch, to make it optional.</div></div>
          <span class="lbl">NOT with the player</span><div><SpeakerChecks v-model="draft.when.absent" /><div class="err" v-if="err('when.absent')">{{ err('when.absent') }}</div><div class="warn" v-for="w in warnFor('when.absent')" :key="w.message">{{ w.message }}</div></div>
          <span class="lbl">Playing as</span><div><SpeakerChecks v-model="draft.when.playingAs" /><span class="small faint"> (none ticked = anyone)</span></div>
        </div>
        <div class="story">
          <div class="small muted">Story window <Help k="story" />: when in the story it may play. Pick the quest it comes after, then the quest it must come before. Main-story quests are listed in story order.</div>
          <div class="cond-grid">
            <span class="lbl">After finishing</span><div><KeyPicker type="quest" v-model="draft.when.questsDone" v-model:parts="draft.when.missionsDone" :filters="false" placeholder="Click to pick from the story, or type a quest or a part of one…" /><div class="err" v-if="err('when.questsDone')">{{ err('when.questsDone') }}</div><div class="err" v-if="err('when.missionsDone')">{{ err('when.missionsDone') }}</div></div>
            <span class="lbl">Before finishing</span><div><KeyPicker type="quest" v-model="draft.when.questsNotDone" v-model:parts="draft.when.missionsNotDone" :after-story="afterStory" :filters="false" placeholder="Click to pick the quest it must come before, or type a quest or a part of one…" /><div class="err" v-if="err('when.questsNotDone')">{{ err('when.questsNotDone') }}</div><div class="err" v-if="err('when.missionsNotDone')">{{ err('when.missionsNotDone') }}</div></div>
          </div>
          <div class="plain" v-if="storyText">{{ storyText }}</div>
          <div class="warn" v-for="w in warnFor('when.quests')" :key="w.message">{{ w.message }}</div>
        </div>
        <div v-for="c in extraRows" :key="c.name" class="extra">
          <SpecField :def="c" v-model="draft.when[c.name]" :error="err('when.'+c.name)" :field="'when.' + c.name" :owner="owner" :bag="draft.when" :parts-error="c.parts ? err('when.' + c.parts) : ''">
            <template v-for="pd in condParts(c)" :key="pd.name"><SpecField v-if="pd.name !== c.parts && (condOffered(pd) || condUsed(draft, pd))" class="part" :def="pd" v-model="draft.when[pd.name]" :error="err('when.'+pd.name)" :field="'when.' + pd.name" compact /></template>
          </SpecField>
          <div class="note" v-if="condNotListed(c)">{{ condNotListed(c) }}</div>
          <div class="warn" v-for="w in warnFor('when.'+c.name).filter(w => !w.field.startsWith('when.quests'))" :key="w.message">{{ w.message }}</div>
          <button class="btn ghost sm" @click="removeCond(c)"><Icon name="x" />Remove this condition</button>
        </div>
        <WhenVarPlayed ref="whenExtra" :when="draft.when" :owner-id="draft.id" :allow-this="true" :errors="status.errors" :ro="ro" />
        <div class="row-actions">
          <select @change="addCond($event.target.value); $event.target.value=''" aria-label="Add a condition">
            <option value="">+ Add a condition…</option>
            <optgroup v-for="g in addableGroups" :key="g.name" :label="g.label"><option v-for="c in g.items" :key="c.name" :value="c.name">{{ c.label }}</option></optgroup>
            <optgroup label="Variables and how often it played">
              <option value="var">A variable…</option>
              <option value="played:this">This dialogue has played … times before</option>
              <option value="played:other" v-if="otherConvs.length">Another dialogue has played … times</option>
            </optgroup>
          </select>
          <span class="small faint">for example the time of day, the weather, the body temperature, a place, a fight or a flag, a variable, or whether another dialogue has played</span>
        </div>
      </div>

      <PlayWhere kind="conv" :item="draft" />

      <div class="card" data-tour="often">
        <h3>How likely, how often <span class="small muted" v-if="through.length">they count in the rotation too; its priority decides who goes first among the rotation’s backups</span></h3>
        <div class="fields">
          <label class="field"><span>Chance it plays when its moment comes (%)</span>
            <span class="row-actions"><input type="range" min="0" max="100" step="5" v-model.number="draft.chancePercent" style="width:160px"><input type="number" min="0" max="100" v-model.number="draft.chancePercent"></span>
            <span class="small faint">100 = always. 30 = about one time in three; the other times nothing plays.</span>
            <span class="err" v-if="err('chancePercent')">{{ err('chancePercent') }}</span></label>
          <label class="field prio" :class="{counts: through.length}"><span>Priority (higher goes first)</span><input type="number" min="-1000" max="1000" v-model.number="draft.priority">
            <span class="small faint">{{ through.length ? 'In a rotation, the highest-priority dialogue that can play goes first in each round; once it has had its turn, the others take theirs before it comes again.' : 'Only matters when several dialogues wait for the same quiet moment, or when it is in a rotation: there the highest-priority dialogue that can play goes first in each round, then the others take their turns.' }}</span>
            <span class="small raised" v-for="x in prioRaised" :key="x.id">Raised to {{ x.prio }} by the pack row in “{{ x.name }}”: a whole pack’s priority applies to every line and dialogue it brings in, and only a higher priority here would count instead.</span><span class="err" v-if="err('priority')">{{ err('priority') }}</span></label>
        </div>
        <div class="note info prio-first" v-for="w in prioFirstHere" :key="w.rotation">In the rotation “{{ w.rotationName }}”: {{ w.note }}<span v-if="w.ownIgnored"> Its own conditions don’t count there yet: in the rotation, open “Only when…” on its row and turn on “{{ w.row && w.row.startsWith('pack:') ? 'Each dialogue in this pack also keeps its own conditions' : 'Its own conditions count too' }}”.</span><span v-else> Its conditions in that rotation are set with “Only when…” on its row there.</span>
          <div class="row-actions"><button class="btn sm" @click="openRotation(w.rotation)"><Icon name="rotate" />Open the rotation</button></div></div>
        <div class="radios">
          <label class="check"><input type="radio" value="once" v-model="draft.repeat.mode"> Once per playthrough</label>
          <label class="check"><input type="radio" value="limited" v-model="draft.repeat.mode"> Up to <input type="number" min="1" max="1000" v-model.number="draft.repeat.times" @focus="draft.repeat.mode='limited'" style="width:70px"> times per playthrough</label>
          <label class="check"><input type="radio" value="always" v-model="draft.repeat.mode"> As often as its moment comes</label>
        </div>
        <div class="err" v-if="err('repeat.mode') || err('repeat.times')">{{ err('repeat.mode') || err('repeat.times') }}</div>
        <label class="field"><span>And at least this many minutes between two plays (0 = no extra wait)</span><input type="number" min="0" v-model.number="draft.repeat.cooldownMinutes">
          <span class="small faint" v-if="allTrigs.some(t => t.kind === 'interval')">With “Now and then, anywhere” the waiting times above already space it out, so 0 is fine here.</span>
          <span class="err" v-if="err('repeat.cooldownMinutes')">{{ err('repeat.cooldownMinutes') }}</span></label>
        <div class="small faint">The plugin remembers per playthrough <Help k="playthrough" /> what played, in its own files next to the game (never in your saves). Loading an older save forgets what happened after it, and remembers again when you go back.</div>
      </div>

      <div class="card" data-tour="afterwards">
        <h3>When it has played <Help k="variable" /><span class="small muted">these variables change once its last line was said</span><span class="sec-actions"><button class="btn sm ghost" @click="openVars('')"><Icon name="variable" />Variables…</button></span></h3>
        <ChangeList v-model="draft.do" prefix="do" :errors="status.errors" :ro="ro" empty="Nothing changes when it has played." />
        <div class="err" v-if="err('setFlags') || err('clearFlags')">{{ err('setFlags') || err('clearFlags') }}</div>
        <div class="small faint">A variable is a name you make up, for example <span class="id">met_the_hermit</span> or <span class="id">times_annoyed</span>, that holds yes, a number or a word, per playthrough. A flag is the same: on is “yes”, off is no value. Lines, branches and other dialogues can look at it (“Only if…”), and you can set it by hand in the game panel.</div>
      </div>

      <div class="card">
        <h3>Notes</h3>
        <textarea v-model="draft.notes" placeholder="Anything you want to remember about this dialogue"></textarea>
      </div>
      </fieldset>
      <div class="row-actions doc-actions">
        <button class="btn primary" :disabled="!canPlayConv || !lineCount(draft)" @click="playInGame" :title="canPlayConv ? 'Starts it now, ignoring its rule' : 'Start the game with Crimson Dialogue to play it there'"><Icon name="game" />Play in game</button>
        <button class="btn" :disabled="!supports('test_trigger')" @click="testTrigger(0)" :title="supports('test_trigger') ? (through.length && !testsOwnStart ? 'The game acts as if its rotation\\'s moment had come: the rotation\\'s conditions, chance and the quiet rule still apply' : 'The game acts as if its moment had come: its conditions, chance and the quiet rule still apply') : 'Start the game with Crimson Dialogue to use this'">{{ through.length && !testsOwnStart ? 'Act as if its rotation’s moment came' : 'Act as if its moment came' }}</button>
        <span class="spacer"></span>
        <span class="id" @click="copy(draft.id)" title="Copy the id">{{ draft.id }}</span>
        <button class="btn ghost" v-if="ro" @click="makeCopy" title="Make my own copy"><Icon name="copy" /><span class="hide-sm">Make my own copy</span></button>
        <button class="btn ghost" v-else @click="dup" :disabled="duping" title="Duplicate"><Icon name="copy" /><span class="hide-sm">Duplicate</span></button>
        <button class="btn ghost danger" v-if="!ro" @click="del" title="Delete"><Icon name="trash" /><span class="hide-sm">Delete</span></button>
      </div>
    </component>
  `,
};

const Conversations = {
  components: { DialogueEditor },
  setup() {
    const editorRef = ref(null);
    const lf = reactive(Object.assign({ q: '', pack: '', kind: '', speaker: '', on: '', group: false }, lsGet('cdb.convFilter', {})));
    watch(lf, () => lsSet('cdb.convFilter', Object.assign({}, lf)));
    const checked = reactive({});
    const packs = computed(() => S.packs);
    if (lf.pack && S.packs.length && !packById(lf.pack)) lf.pack = '';
    const list = computed(() => {
      const words = lf.q.toLowerCase().split(/\s+/).filter(Boolean);
      return S.convs.filter(c => {
        if (lf.pack && c.pack !== lf.pack) return false;
        if (lf.kind && !CDBLogic.convTriggers(c).some(t => t.kind === lf.kind)) return false;
        if (lf.on && String(c.enabled) !== lf.on) return false;
        if (lf.speaker && !convLines(c).some(s => s.speaker === lf.speaker)) return false;
        if (!words.length) return true;
        const hay = (c.name + ' ' + c.notes + ' ' + c.id + ' ' + packName(c.pack) + ' ' + convLines(c).map(s => s.lineKey + ' ' + (S.lineCache[stepKey(s)]?.text || recCaption(recOf(s)))).join(' ')).toLowerCase();
        return words.every(w => hay.includes(w));
      });
    });
    const grouped = computed(() => {
      if (!lf.group) return [{ id: '', items: list.value }];
      const by = new Map();
      for (const c of list.value) { if (!by.has(c.pack)) by.set(c.pack, []); by.get(c.pack).push(c); }
      const order = S.packs.map(p => p.id);
      return [...by.entries()].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([id, items]) => ({ id, items }));
    });
    const newPack = computed(() => (lf.pack && packById(lf.pack) && !packById(lf.pack).readOnly ? lf.pack : S.defaultPack));
    const nChecked = computed(() => list.value.filter(c => checked[c.id]).length);
    const allChecked = computed(() => list.value.length > 0 && nChecked.value === list.value.length);
    function checkAll(on) { for (const c of list.value) checked[c.id] = on; }
    watch(() => S.activeConv, v => lsSet('cdb.conv', v));
    async function create() {
      try {
        const d = await api('POST', '/api/conversations', { name: 'New dialogue', steps: [], pack: newPack.value });
        S.convs.push(fillConv(d.item)); S.activeConv = d.item.id; S.lastPublish = d.publish;
        toast(`Made a new dialogue in “${packName(d.item.pack)}”. Add its lines, then pick when it plays.`);
      } catch (e) { toast(e.message, true); }
    }
    async function bulk(action) {
      const ids = list.value.filter(c => checked[c.id]).map(c => c.id);
      if (!ids.length) return;
      let value;
      if (action === 'delete' && !confirm(`Delete ${ids.length} dialogue${ids.length === 1 ? '' : 's'}? This cannot be undone.`)) return;
      if (action === 'pack') { value = prompt(`Move ${ids.length} dialogue${ids.length === 1 ? '' : 's'} to which pack? Type the name of a pack of yours, or a new name to make a new pack.`, packName(lf.pack) || packName(S.defaultPack)); if (!value) return; }
      await editorRef.value?.flushSave();
      try {
        const d = await api('POST', '/api/conversations/bulk', { ids, action, value });
        applyAll(d);
        if (action === 'delete' || action === 'duplicate') for (const k of Object.keys(checked)) delete checked[k];
        if (!S.convs.find(c => c.id === S.activeConv)) S.activeConv = S.convs[0]?.id || '';
        toast({ enable: 'Switched on', disable: 'Switched off', pack: 'Moved', delete: 'Deleted', duplicate: 'Duplicated' }[action] + `: ${d.changed}`);
      } catch (e) { toast(e.message, true); }
    }
    const loners = computed(() => S.convs.filter(c => c.enabled && CDBLogic.convTriggers(c).some(t => t.kind === 'interval') && !c.readOnly && !rotationsOf(c).length));
    const lonerRate = computed(() => {
      const per = loners.value.reduce((a, c) => {
        const t = CDBLogic.convTriggers(c).find(x => x.kind === 'interval') || c.trigger;
        return a + 1 / Math.max(0.5, ((t.minMinutes || 0) + (t.maxMinutes || 0)) / 2);
      }, 0);
      return per ? Math.max(1, Math.round(1 / per)) : 0;
    });
    const nudgeOff = ref(lsGet('cdb.nudgeOff', 0));
    const showNudge = computed(() => loners.value.length >= 3 && nudgeOff.value < loners.value.length);
    function hideNudge() { nudgeOff.value = loners.value.length; lsSet('cdb.nudgeOff', nudgeOff.value); }
    async function lonersToRotation() {
      const ids = loners.value.map(c => c.id);
      await editorRef.value?.flushSave();
      try {
        const d = await api('POST', '/api/conversations/rotation', { ids, newFrom: true, name: 'Lines now and then' });
        applyAll(d);
        toast(`Put ${ids.length} dialogues into the rotation “${d.rotation.name}”.`);
        S.activeRotation = d.rotation.id; S.tab = 'rotations';
      } catch (e) { toast(e.message, true); }
    }
    const hasActive = computed(() => !!S.convs.find(c => c.id === S.activeConv));
    return { editorRef, S, lf, list, packs, checked, nChecked, allChecked, checkAll, bulk, create, grouped, newPack, hasActive,
      loners, lonerRate, showNudge, hideNudge, lonersToRotation,
      packName, packById, rotationsOf, trigLabel, lineCount, notInGame, trigNeeds, BRIDGE_NAMES, MAIN,
      convExpansionCount, expCountText, openExpansion };
  },
  template: `
  <div class="convs">
    <aside class="clist">
      <div class="head">
        <div class="list-title"><h2>Dialogues</h2><span class="count">{{ S.convs.length }}</span><span class="spacer"></span><button class="btn primary sm" @click="create" :title="'A new dialogue in “' + packName(newPack) + '”'"><Icon name="plus" />New</button></div>
        <p class="pagedef">A <b>dialogue</b> is one or more lines in order, plus when it plays. New ones go into “{{ packName(newPack) }}”.</p>
        <div class="searchfield"><Icon name="search" /><input type="search" v-model="lf.q" placeholder="Find by name, notes or what is said…" title="Find by name, notes or what is said" aria-label="Find dialogues"></div>
        <div class="note info nudge" v-if="showNudge">
          {{ loners.length }} dialogues each play “now and then” on their own timer, so together one comes up about every {{ lonerRate === 1 ? 'minute' : lonerRate + ' minutes' }}.
          A <b>rotation</b> <Help k="rotation" /> makes them take turns under one timer instead, so they do not pile up.
          <div class="row-actions"><button class="btn sm primary" @click="lonersToRotation">Put them in one rotation</button><button class="btn sm ghost" @click="hideNudge">Not now</button></div>
        </div>
        <div class="lfilters">
          <select v-model="lf.pack" aria-label="Pack" title="Show the dialogues of one pack"><option value="">Every pack</option><option v-for="p in packs" :key="p.id" :value="p.id">{{ p.name }}{{ p.on ? '' : ' (off)' }}</option></select>
          <select v-model="lf.kind" aria-label="What starts it"><option value="">Any way of starting</option><option v-for="t in S.info.triggers.filter(t => t.kind !== 'rotation')" :key="t.kind" :value="t.kind">{{ t.label }}</option></select>
          <select v-model="lf.speaker" aria-label="Speaker"><option value="">Anyone speaks</option><option v-for="n in MAIN" :key="n" :value="n">{{ BRIDGE_NAMES[n] }} speaks</option><option value="controlled">Whoever you control speaks</option></select>
          <select v-model="lf.on" aria-label="Switched on or off"><option value="">On and off</option><option value="true">Only switched on</option><option value="false">Only switched off</option></select>
        </div>
        <div class="bulkbar">
          <label class="check"><input type="checkbox" :checked="allChecked" @change="checkAll($event.target.checked)" aria-label="Tick every dialogue shown"> {{ list.length }} of {{ S.convs.length }}</label>
          <label class="check groupby" v-if="!nChecked"><input type="checkbox" v-model="lf.group"> Group by pack</label>
          <template v-if="nChecked">
            <span class="muted">· {{ nChecked }} ticked</span>
            <button class="btn sm" @click="bulk('enable')">Switch on</button>
            <button class="btn sm" @click="bulk('disable')">Switch off</button>
            <button class="btn sm" @click="bulk('pack')">Move to pack…</button>
            <button class="btn sm" @click="bulk('duplicate')">Duplicate</button>
            <button class="btn sm danger" @click="bulk('delete')">Delete</button>
          </template>
        </div>
      </div>
      <div class="items">
        <div v-if="!S.convs.length" class="empty">No dialogues yet.<br>Press <b>New</b>, or add lines from the Lines tab.</div>
        <div v-else-if="!list.length" class="empty">No dialogue matches these filters.</div>
        <template v-for="g in grouped" :key="g.id">
        <div class="groupname eyebrow" v-if="g.id"><span class="ellip">{{ packName(g.id) }}</span><span class="gcount">{{ g.items.length }}</span><span class="faint" v-if="packById(g.id)?.on === false">off</span></div>
        <div v-for="c in g.items" :key="c.id" class="citem" :class="{sel: c.id===S.activeConv, off: !c.enabled}" @click="S.activeConv = c.id">
          <input type="checkbox" v-model="checked[c.id]" @click.stop :aria-label="'Tick ' + c.name">
          <div style="min-width:0">
            <div class="n" :title="c.name">{{ c.name }}</div>
            <div class="sub" :title="(rotationsOf(c).length ? 'In rotation “' + rotationsOf(c).map(r => r.name).join('”, “') + '”' : trigLabel(c)) + ' · ' + lineCount(c) + ' line' + (lineCount(c)===1?'':'s') + ' · pack ' + packName(c.pack)"><span>{{ rotationsOf(c).length ? 'In rotation “' + rotationsOf(c).map(r => r.name).join('”, “') + '”' : trigLabel(c) }} · {{ lineCount(c) }} line{{ lineCount(c)===1?'':'s' }}<span v-if="!c.enabled"> · switched off</span><span v-if="!rotationsOf(c).length && notInGame(trigNeeds(c))" class="warn-text"> · support unconfirmed</span></span><span class="tag" v-if="!lf.group" :title="'Pack: ' + packName(c.pack) + (packById(c.pack)?.on === false ? ' (switched off)' : '')" :class="{off: packById(c.pack)?.on === false}">{{ packName(c.pack) }}</span>
              <button type="button" class="expmark" v-if="convExpansionCount(c)" @click.stop="openExpansion({ kind: 'conversation', id: c.id, name: c.name })" :title="expCountText(convExpansionCount(c), 'in it') + ' Click to replace them with new voice lines.'" :aria-label="'Expansion lines: ' + convExpansionCount(c)"><Icon name="alert" />{{ convExpansionCount(c) }}</button></div>
          </div>
        </div>
        </template>
      </div>
    </aside>
    <DialogueEditor v-if="hasActive" ref="editorRef" :conv-id="S.activeConv" />
    <section class="editor" v-else><div class="empty">Pick a dialogue on the left, or make a new one.</div></section>
    <VariablesDrawer />
  </div>`,
};

// ------------------------------------------------------------------ game panel
const GamePanel = {
  setup() {
    const sp = ref('controlled'), kind = ref(''), newFlag = ref(''), viewMem = ref('');
    const g = computed(() => S.game);
    const speakerChoices = computed(() => [{ v: 'controlled', label: 'Whoever you control' }].concat(MAIN.map(n => ({ v: n, label: BRIDGE_NAMES[n] }))));
    const kinds = computed(() => {
      const m = S.meta?.mainKinds || {};
      if (sp.value !== 'controlled') return m[sp.value] || [];
      const all = new Map();
      for (const n of MAIN) for (const k of m[n] || []) all.set(k.key, k);
      return [...all.values()].sort((a, b) => a.label.localeCompare(b.label));
    });
    function send() {
      const k = kinds.value.find(x => String(x.key) === String(kind.value));
      if (!k) { toast('Pick a kind of line first.', true); return; }
      sendToGame('say_kind', { speaker: sp.value, kindKey: k.key }, `${BRIDGE_NAMES[sp.value] || sp.value}: a random “${k.label}” line`);
    }
    function sayAs(s) {
      const k = kinds.value.find(x => String(x.key) === String(kind.value));
      if (!k) { toast('Pick a kind of line first.', true); return; }
      sendToGame('say_kind', { speaker: String(s.id), kindKey: k.key }, `${s.name || 'speaker ' + s.id}: a random “${k.label}” line`);
    }
    const age = computed(() => g.value.ageMs == null ? '' : (g.value.ageMs < 2000 ? 'just now' : Math.round(g.value.ageMs / 1000) + ' s ago'));
    const actions = computed(() => Object.entries(S.info?.actions || {}));
    // members of rotations are written for the game under ids of their own: the server says their names
    const convName = (id, name) => S.convs.find(c => c.id === id)?.name || name || (id === '*' ? 'all' : id);
    const yes = (v) => v === null || v === undefined ? 'unknown' : (v ? 'yes' : 'no');
    const memory = ref(null);
    watch(viewMem, async (id) => { memory.value = null; if (id) { try { memory.value = await get('/api/game/memory?id=' + encodeURIComponent(id)); } catch (e) { toast(e.message, true); } } });
    const mem = computed(() => g.value.memory || memory.value);
    const flagsHere = computed(() => mem.value?.flags || []);
    // variables (CONTRACT.md 6k): what each holds in this playthrough now; set by hand with set_var
    const varsHere = computed(() => mem.value?.vars || []);
    const varVals = reactive({}), newVar = reactive({ name: '', value: '' });
    function parseValue(t) { t = String(t ?? '').trim(); return t === '' ? null : /^yes$/i.test(t) ? true : !isNaN(Number(t)) ? Number(t) : t; }
    function setVar(name, text) {
      if (!FLAG_RE.test(name || '')) { toast('A variable name uses letters, digits, _ - or . (up to 40, no spaces).', true); return; }
      const v = parseValue(text);
      sendToGame('set_var', { name, value: v }, v === null ? `clear ${name}` : `${name} to ${v === true ? 'yes' : v}`);
    }
    const varText = (v) => (v === null || v === undefined ? 'no value' : v === true ? 'yes' : typeof v === 'string' ? '“' + v + '”' : String(v));
    function setFlag(name, on) { sendToGame('set_flag', { flag: name, on }, `flag ${name} ${on ? 'on' : 'off'}`); }
    function addFlag() { const n = newFlag.value.trim(); if (!FLAG_RE.test(n)) { toast('A flag name uses letters, digits, _ - or . (up to 40, no spaces).', true); return; } setFlag(n, true); newFlag.value = ''; }
    function forget(id) { if (id === '*' && !confirm('Forget everything this playthrough has played? Once-only dialogues can then play again.')) return; sendToGame('reset_played', { conversationId: id }, id === '*' ? 'forget everything that played' : `forget that “${convName(id)}” played`); }
    const setVals = reactive({});
    watch(() => g.value.settings, (s) => { for (const d of S.info.gameSettings) if (!(d.name in setVals) || setVals[d.name] === undefined) setVals[d.name] = s?.[d.name] ?? S.defaults?.[d.name] ?? d.default; }, { immediate: true });
    function sendSetting(d) {
      let v = setVals[d.name];
      if (d.type === 'number') v = Number(v);
      sendToGame('set_setting', { name: d.name, value: v }, `setting “${d.label}” to ${d.type === 'bool' ? (v ? 'on' : 'off') : v}`);
    }
    const changedInGame = (n) => g.value.pluginSettings && n in g.value.pluginSettings;
    const ago = (ms) => { if (!ms) return ''; const s = Math.round((Date.now() - ms) / 1000); return s < 60 ? s + ' s ago' : s < 3600 ? Math.round(s / 60) + ' min ago' : s < 86400 ? Math.round(s / 3600) + ' h ago' : new Date(ms).toLocaleString(); };
    const trigName = (k) => S.info.triggers.find(t => t.kind === k)?.label || k;
    function showOnMap() { S.mapFocus = { me: true }; S.tab = 'map'; S.gameOpen = false; }
    // what the game expects to play next by itself (state.json now.comingUp; the server sorts it, soonest first)
    const comingName = (e) => (e.isRotation ? rotationById(e.id)?.name || e.name || e.id : convName(e.id, e.name));
    const canOpen = (e) => (e.isRotation ? !!rotationById(e.id) : S.convs.some(c => c.id === e.id));
    function openComing(e) { S.gameOpen = false; if (e.isRotation) openRotationTab(e.id); else openConversation(e.id); }
    // the game's time of day and weather (plugin 0.7.1 and later; null while not known right now)
    function timeText(t) {
      if (!t) return 'not known right now';
      let s = `${t.text}, ${phaseLabel(t.phase).toLowerCase()}` + (t.day ? ` (day ${t.day})` : '');
      if (t.fixedHere) s += ' · this place has its own fixed time of day';
      else if (t.standsStill) s += ' · the clock stands still right now';
      return s;
    }
    function weatherText(w) {
      if (!w) return 'not known right now';
      const k = (w.kinds || []).map(x => weatherLabel(x).toLowerCase());
      let s = k.length ? andList(k).replace(/^./, ch => ch.toUpperCase()) : 'Nothing the game names';
      if (w.changing) s += ' · changing';
      else if (typeof w.forSeconds === 'number') s += ` · for ${w.forSeconds < 90 ? w.forSeconds + ' s' : Math.round(w.forSeconds / 60) + ' min'}`;
      return s;
    }
    // the body temperature of the character being played (plugin 0.7.4, CONTRACT.md 6d; null while not known right now)
    function temperatureText(t) {
      if (!t || !t.stage) return 'not known right now';
      let s = tempLabel(t.stage);
      if (t.changing) s += ' · changing';
      else if (typeof t.forSeconds === 'number') s += ` · for ${t.forSeconds < 90 ? t.forSeconds + ' s' : Math.round(t.forSeconds / 60) + ' min'}`;
      return s;
    }
    // a Visione memory playing now, else the last one watched in this session (plugin 0.7.9, CONTRACT.md 6g; both null when none)
    // the game's scenes that run where the player is, or were over a moment ago (plugin 0.5.0, CONTRACT.md 6t)
    function sceneText(l) {
      if (!Array.isArray(l)) return 'cannot be read right now';
      if (!l.length) return 'none running here';
      return l.slice().sort((a, b) => (b.hasYou - a.hasYou) || (b.running - a.running)).map(s => `“${s.name}”` + (s.running ? '' : ` (over ${s.overSeconds} s ago)`)).join(', ');
    }
    function visioneText(v, last) {
      const secs = (n) => (n < 90 ? n + ' s' : Math.round(n / 60) + ' min');
      if (v && v.watching) return `watching ${v.name ? '“' + v.name + '”' : 'one (which one is not known yet)'} · for ${secs(v.forSeconds || 0)}` +
        (v.lines ? ` · ${v.linesSaid} of its ${v.lines} lines said` : '');
      if (last) return `last watched: ${last.name ? '“' + last.name + '”' : 'one the plugin could not name'}, ${secs(last.endedSecondsAgo || 0)} ago, ` +
        (last.toTheEnd ? 'to the end' : `skipped (${last.skippedWhy})`);
      return 'none watched in this session';
    }
    // the game paused, in a menu, on the map or loading (plugin 0.7.6), or its own talk: a cutscene, a talk... (plugin 0.7.7);
    // CONTRACT.md 6e; null until the plugin can tell
    function holdText(h) {
      if (!h) return 'cannot tell yet';
      const t = typeof h.forSeconds === 'number' ? ` · for ${h.forSeconds < 90 ? h.forSeconds + ' s' : Math.round(h.forSeconds / 60) + ' min'}` : '';
      return h.holding ? `yes: ${h.why}${t}` : 'no';
    }
    // the dialogue playing in the game and how far it is (playing.state from plugin 0.7.6); from plugin 0.7.11 (CONTRACT.md
    // 6h) also a line the game refuses (refusedWhy, refusedSeconds) and a dialogue whose first line has not been taken yet
    // (tryingToStart: shown as "Trying to start", it holds no other dialogue back)
    function refusedText(p) {
      if (!p || !p.refusedWhy) return '';
      return p.refusedWhy + (typeof p.refusedSeconds === 'number' ? `, for ${p.refusedSeconds} s so far` : '');
    }
    function playingText(p) {
      if (!p) return 'none';
      const at = `line ${p.line} of ${p.of}`;
      if (p.tryingToStart) return `${p.name}: ${refusedText(p) || 'the game has not let its first line be said yet'}. Other dialogues can still go first; if the game keeps refusing, it gives up without counting as played.`;
      if (p.state === 'onHold') return `${p.name}: waiting at ${at} until the game goes on (${p.holdWhy})`;
      if (p.state === 'saying') return `${p.name}: the game is saying ${at}`;
      if (p.refusedWhy) return `${p.name}: ${at} comes next, but the game won’t let it be said yet: ${refusedText(p)}`;
      return `${p.name}: ${at} comes next`;
    }
    // a reaction waiting to play (waiting[].reactionTo, plugin 0.7.11): what it reacts to, as the plugin names it
    // ("'Sinkhole'", "the quest step 'Slay the beast' being finished"), with the page's own quote marks
    const curlyQuotes = (t) => String(t || '').replace(/(^|[\s(])'/g, '$1‘').replace(/'/g, '’');
    function inText(s) {
      if (typeof s !== 'number') return '';
      if (s <= 0) return 'now';
      if (s < 60) return `in ${Math.round(s)} s`;
      if (s < 3600) return `in about ${Math.round(s / 60)} min`;
      return `in about ${(s / 3600).toFixed(1)} h`;
    }
    return { ownStartMissing, comingName, canOpen, openComing, inText, timeText, weatherText, temperatureText, visioneText, sceneText, holdText, playingText, curlyQuotes,
      showOnMap, areaName, S, g, sp, kind, kinds, speakerChoices, send, sayAs, age, actions, supports, BRIDGE_NAMES, stop: () => sendToGame('stop', {}, 'stop talking'),
      convName, yes, mem, flagsHere, setFlag, newFlag, addFlag, varsHere, varVals, newVar, setVar, varText, forget, viewMem, setVals, sendSetting, changedInGame, ago, copy, trigName };
  },
  template: `
  <div class="scrim" @click="S.gameOpen=false"></div>
  <aside class="drawer" role="dialog" aria-label="Game">
    <header class="drawer-head"><h2>Game</h2><span class="spacer"></span><button class="btn ghost icon" @click="S.gameOpen=false" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="drawer-body">
    <div class="conn" :class="g.connected ? (g.reason ? 'warn' : 'ok') : 'off'" role="status">
      <span class="dot"></span><b>{{ g.connected ? 'Connected' : 'Not connected' }}</b>
      <span class="why" v-if="g.reason">{{ g.reason }}</span>
    </div>
    <div class="kv small" v-if="g.state">
      <span>Plugin version</span><span>{{ g.state.plugin }}</span>
      <span>Game version</span><span>{{ g.state.gameBuild }}</span>
      <span>Last update</span><span>{{ age }}</span>
    </div>
    <div class="kv small"><span>Bridge folder</span><span class="id" @click="copy(g.folder)" title="Copy">{{ g.folder }}</span></div>
    <div class="note info ownstart-old" v-if="ownStartMissing() && S.rotations.length">Dialogues in rotations still go by the rotation only until the Crimson Dialogue plugin is updated: their own start, and a backup’s own chance, count from then on.</div>

    <div v-if="g.connected && g.now" class="card">
      <h3>Right now</h3>
      <div class="note info" v-if="g.now.inPlay === false">Not in normal play{{ g.now.why ? ': ' + g.now.why : '' }}. Nothing starts by itself now<template v-if="g.now.hold && g.now.hold.holding">, the clocks of the dialogues that start by themselves stand still, and a dialogue in progress waits for its next line until the game goes on</template>.</div>
      <div class="kv small">
        <span>Where</span><span><template v-if="g.places.length">{{ g.places[0].label }}<span class="faint" v-if="g.places.length > 1"> (in {{ [...new Set(g.places.slice(1).map(p => p.label))].filter(l => l !== g.places[0].label).join(', ') }})</span></template><template v-else>{{ g.now.regions === null ? 'unknown' : 'no known place' }}</template></span>
        <span>Position</span><span><template v-if="Array.isArray(g.now.position)"><span class="id" @click="copy(g.now.position.join(', '))" title="x, height, z - click to copy">{{ g.now.position.map(n => Math.round(n)).join(', ') }}</span>
          <button class="btn sm" style="margin-left:6px" @click="showOnMap">Show on the map</button></template><template v-else>unknown</template></span>
        <span>Drawn areas</span><span>{{ Array.isArray(g.now.areas) ? (g.now.areas.map(areaName).join(', ') || 'in none of them') : 'not reported by this plugin' }}</span>
        <template v-if="g.now.time !== undefined"><span>Time of day <Help k="daytime" /></span><span>{{ timeText(g.now.time) }}</span></template>
        <template v-if="g.now.weather !== undefined"><span>Weather <Help k="weather" /></span><span>{{ weatherText(g.now.weather) }}</span></template>
        <span>Playing as</span><span>{{ g.now.playingAs ? (BRIDGE_NAMES[g.now.playingAs] || g.now.playingAs) : 'unknown' }}</span>
        <template v-if="g.now.temperature !== undefined"><span>Body temperature <Help k="temperature" /></span><span>{{ temperatureText(g.now.temperature) }}</span></template>
        <span>With the player</span><span>{{ Array.isArray(g.now.present) ? (g.now.present.map(n => BRIDGE_NAMES[n] || n).join(', ') || 'nobody') : 'unknown' }}</span>
        <span>Fighting</span><span>{{ yes(g.now.combat) }}</span>
        <span>The game is talking</span><span>{{ yes(g.now.gameTalking) }}<span class="faint" v-if="g.now.gameTalking === false && g.now.quietForSeconds != null"> (quiet for {{ g.now.quietForSeconds }} s)</span></span>
        <span>Inspecting</span><span>{{ yes(g.now.inspecting) }}</span>
        <template v-if="g.now.visione !== undefined"><span>Visione memory <Help k="visione" /></span><span>{{ visioneText(g.now.visione, g.now.lastVisione) }}</span></template>
        <template v-if="g.now.scenes !== undefined"><span>Scene <Help k="scene" /></span><span>{{ sceneText(g.now.scenes) }}</span></template>
        <template v-if="g.now.hold !== undefined"><span>Holding (game paused or talking) <Help k="hold" /></span><span>{{ holdText(g.now.hold) }}</span></template>
        <template v-if="g.state && g.state.playing !== undefined"><span>{{ g.state.playing && g.state.playing.tryingToStart ? 'Trying to start' : 'Dialogue playing' }}</span><span>{{ playingText(g.state.playing) }}</span></template>
      </div>
    </div>

    <div v-if="g.state && g.contract === 2" class="card">
      <h3>Playthrough <Help k="playthrough" /></h3>
      <div class="small" v-if="g.playthrough">Recognised: <span class="id">{{ g.playthrough.id }}</span> · story progress {{ g.playthrough.clock }}</div>
      <div class="small muted" v-else>Not recognised yet (title screen, or the very start of a new game). Nothing is remembered and once-only dialogues do not start by themselves until it is.</div>
      <div v-if="!g.playthrough && g.memories.length" class="row-actions small">
        <span class="muted">Look at a remembered playthrough:</span>
        <select v-model="viewMem"><option value="">Pick…</option><option v-for="m in g.memories" :key="m.id" :value="m.id">{{ m.id }} · {{ m.played }} played · {{ ago(m.updatedMs) }}</option></select>
      </div>
    </div>

    <div v-if="g.connected && ((g.comingUp && g.comingUp.length) || g.heldBack)" class="card" data-tour="coming-up">
      <h3>Coming up</h3>
      <div class="small muted">What the game expects to play next by itself, soonest first. The settings below (and in Settings) still apply when its turn comes.</div>
      <div class="note info" v-if="g.heldBack">Held back right now: {{ g.heldBack }}.</div>
      <div class="reqlog small coming">
        <div v-for="e in g.comingUp" :key="e.id" class="coming-row"><Icon :name="e.isRotation ? 'rotate' : 'chat'" />
          <span class="coming-txt"><a href="#" v-if="canOpen(e)" @click.prevent="openComing(e)" :title="e.isRotation ? 'Open the rotation' : 'Open the dialogue'">{{ comingName(e) }}</a><b v-else>{{ comingName(e) }}</b><span class="faint" v-if="e.text">{{ e.text }}</span></span>
          <span class="faint coming-when">{{ inText(e.inSeconds) }}</span></div>
      </div>
    </div>
    <div v-if="g.waiting.length" class="card">
      <h3>Waiting to play</h3>
      <div class="reqlog"><div v-for="w in g.waiting" :key="w.id">{{ w.name || convName(w.id) }} — <template v-if="w.reactionTo">reaction to {{ curlyQuotes(w.reactionTo) }}: starts as soon as you’re back in the game<span class="faint" v-if="w.blockedBy"> · right now: {{ w.blockedBy }}</span></template><template v-else>waiting {{ w.forSeconds }} s<span v-if="w.blockedBy">: {{ w.blockedBy }}</span></template></div></div>
    </div>
    <div v-if="g.recent.length" class="card">
      <h3>What the automatic player decided</h3>
      <div class="reqlog small"><div v-for="(r, i) in g.recent" :key="i" :class="r.what === 'played' ? 'ok' : ''"><b>{{ convName(r.id, r.name) }}</b> — {{ r.what }} <span class="faint">{{ ago(r.ms) }}</span></div></div>
    </div>

    <div v-if="mem" class="card">
      <h3>Remembered in this playthrough</h3>
      <div class="small muted">What already played in this run of the story, and the flags <Help k="flag" />. The plugin keeps this in its own folder next to the game, never in your saves.</div>
      <div class="note bad" v-if="mem.error">{{ mem.error }}</div>
      <div class="small muted" v-if="!mem.played.length">Nothing has played yet.</div>
      <div class="reqlog small" v-else>
        <div v-for="p in mem.played" :key="p.id" class="memrow"><span><b>{{ convName(p.id, p.name) }}</b> · {{ p.count }}× · last {{ ago(p.lastMs) }}<span class="faint" v-if="p.later"> · happened later in the story than the loaded save (ignored for now)</span></span>
          <button class="btn sm" :disabled="!supports('reset_played')" @click="forget(p.id)">Forget</button></div>
      </div>
      <div class="row-actions" v-if="mem.played.length"><button class="btn sm" :disabled="!supports('reset_played')" @click="forget('*')">Forget everything that played</button></div>
      <h4 style="margin:4px 0 0">Flags</h4>
      <div class="small muted" v-if="!flagsHere.length">No flags yet.</div>
      <div class="reqlog small">
        <div v-for="f in flagsHere" :key="f.name" class="memrow" :class="f.on ? 'ok' : ''"><span><span class="id">{{ f.name }}</span> is {{ f.on ? 'on' : 'off' }}<span class="faint" v-if="f.later"> (set later in the story)</span></span>
          <button class="btn sm" :disabled="!supports('set_flag')" @click="setFlag(f.name, !f.on)">Switch {{ f.on ? 'off' : 'on' }}</button></div>
      </div>
      <div class="row-actions"><input type="text" v-model="newFlag" placeholder="flag name" list="cdb-flags" style="width:180px" @keydown.enter="addFlag"><button class="btn sm" :disabled="!supports('set_flag') || !newFlag" @click="addFlag">Switch on</button></div>
      <h4 style="margin:4px 0 0">Variables <Help k="variable" /></h4>
      <div class="small muted" v-if="!varsHere.length">No variables have a value yet.</div>
      <div class="reqlog small">
        <div v-for="v in varsHere" :key="v.name" class="memrow"><span><span class="id">{{ v.name }}</span> is {{ varText(v.value) }}<span class="faint" v-if="v.later"> (changed later in the story)</span></span>
          <span class="vset"><input type="text" v-model="varVals[v.name]" placeholder="new value" :aria-label="'New value of ' + v.name" @keydown.enter="setVar(v.name, varVals[v.name])"><button class="btn sm" :disabled="!supports('set_var')" @click="setVar(v.name, varVals[v.name])">{{ (varVals[v.name] || '').trim() ? 'Set' : 'Clear' }}</button></span></div>
      </div>
      <div class="row-actions"><input type="text" v-model="newVar.name" placeholder="variable name" list="cdb-flags" style="width:180px"><input type="text" v-model="newVar.value" placeholder="value: 3, a word or yes" style="width:180px" @keydown.enter="setVar(newVar.name, newVar.value)"><button class="btn sm" :disabled="!supports('set_var') || !newVar.name || !newVar.value" @click="setVar(newVar.name, newVar.value)">Set</button></div>
    </div>

    <div v-if="g.state && g.contract === 2" class="card">
      <h3>Settings in the game</h3>
      <div class="small muted">Changes the setting in the running game, like the in-game menu does. The defaults for everyone are in the studio's Settings tab.</div>
      <div v-for="d in S.info.gameSettings" :key="d.name" class="setrow">
        <label class="check" v-if="d.type==='bool'"><input type="checkbox" v-model="setVals[d.name]"> {{ d.label }}</label>
        <label class="field" v-else><span>{{ d.label }}</span><input type="number" :min="d.min" :max="d.max" v-model.number="setVals[d.name]"></label>
        <span class="small faint">now: {{ g.settings ? (d.type==='bool' ? (g.settings[d.name] ? 'on' : 'off') : g.settings[d.name]) : '?' }}{{ changedInGame(d.name) ? ' (changed in the game)' : '' }}</span>
        <button class="btn sm" :disabled="!supports('set_setting')" @click="sendSetting(d)">Set</button>
      </div>
      <div class="small" v-if="g.pluginSettings?.disabled?.length">Switched off in the game: {{ g.pluginSettings.disabled.map(convName).join(', ') }}</div>
      <div class="small" v-if="g.pluginSettings?.disabledTriggers?.length">Kinds of start switched off in the game: {{ g.pluginSettings.disabledTriggers.map(trigName).join(', ') }}</div>
      <div class="small" v-if="g.state?.conversations && (g.state.conversations.areas != null || g.state.conversations.rotations != null)">The plugin read {{ g.state.conversations.count }} dialogues, {{ g.state.conversations.areas ?? 0 }} drawn areas and {{ g.state.conversations.rotations ?? 0 }} rotations.</div>
    </div>

    <div v-if="g.connected">
      <h4 style="margin:0 0 6px">Who is here</h4>
      <div class="who-list">
        <div v-if="!g.speakers.length" class="muted small">Nobody reported.</div>
        <div class="w" v-for="s in g.speakers" :key="s.id">
          <b>{{ BRIDGE_NAMES[s.name] || s.name || 'Unknown (' + s.id + ')' }}</b>
          <span class="chip main" v-if="s.controlled">you</span>
          <span class="chip" v-if="!s.canSpeak">cannot speak right now</span>
          <span class="spacer" style="flex:1"></span>
          <button class="btn sm" :disabled="!s.canSpeak || !supports('say_kind') || !kind" @click="sayAs(s)">Say</button>
        </div>
      </div>
    </div>
    <div class="card">
      <h3>Say something now</h3>
      <label class="field"><span>Who</span><select v-model="sp"><option v-for="c in speakerChoices" :key="c.v" :value="c.v">{{ c.label }}</option></select></label>
      <label class="field"><span>Kind of line</span><select v-model="kind"><option value="">Pick one…</option><option v-for="k in kinds" :key="k.key" :value="String(k.key)">{{ k.label }} ({{ k.lines }})</option></select></label>
      <div class="row-actions">
        <button class="btn primary" :disabled="!supports('say_kind') || !kind" @click="send">Say a random line of this kind</button>
        <button class="btn" :disabled="!supports('stop')" @click="stop">Stop</button>
      </div>
      <div class="small faint">The game picks one of that character's lines of this kind at random.</div>
    </div>
    <div>
      <h4 style="margin:0 0 6px">What the plugin can do</h4>
      <div class="small" v-if="!g.state">Unknown until the game has run with the plugin.</div>
      <div class="reqlog can" v-else>
        <div v-for="[a, label] in actions" :key="a" :class="(g.supports||[]).includes(a) ? 'ok' : ''"><Icon :name="(g.supports||[]).includes(a) ? 'check' : 'minus'" />{{ label }}</div>
      </div>
    </div>
    <div v-if="S.requests.length">
      <h4 style="margin:0 0 6px">Sent from here</h4>
      <div class="reqlog">
        <div v-for="r in S.requests" :key="r.seq" :class="r.result ? (r.result.ok ? 'ok' : 'bad') : ''">#{{ r.seq }} {{ r.label }} — {{ r.result ? r.result.message : 'waiting for the game…' }}</div>
      </div>
    </div>
    <div v-if="g.lastRequest" class="small muted">Last answer from the game: #{{ g.lastRequest.seq }} {{ g.lastRequest.ok ? 'worked' : 'failed' }} — {{ g.lastRequest.message }}</div>
    </div>
  </aside>`,
};

const Settings = {
  setup() {
    const s = reactive(Object.assign({}, S.info.settings));
    const errors = ref({}), msg = ref(''), cache = ref(null);
    const def = reactive(Object.assign({}, S.defaults || {}));
    const defErrors = ref({}), defMsg = ref('');
    async function save() {
      try {
        const d = await api('PUT', '/api/settings', s);
        S.info.settings = d.settings; S.info.bridgeFolder = d.bridgeFolder; errors.value = {};
        msg.value = 'Saved. ' + (d.note || '');
        await loadInfo();
      } catch (e) { errors.value = e.data?.errors || {}; msg.value = e.message; }
    }
    async function saveDefaults() {
      try {
        const d = await api('PUT', '/api/defaults', def);
        S.defaults = d.defaults; Object.assign(def, d.defaults); defErrors.value = {}; S.lastPublish = d.publish;
        defMsg.value = d.publish.ok ? 'Saved, and saved for the game.' : 'Saved here. ' + d.publish.message;
      } catch (e) { defErrors.value = e.data?.errors || {}; defMsg.value = e.message; }
    }
    async function loadCache() { cache.value = await get('/api/cache'); }
    async function clearCache() { const d = await api('POST', '/api/cache/clear'); toast(`Removed ${d.removed} converted sound files`); loadCache(); }
    async function publish() { const d = await api('POST', '/api/conversations/publish'); S.lastPublish = d.publish; toast(d.publish.message, !d.publish.ok); }
    // author mode and the mod package's folder change what may be edited: everything is loaded again
    async function saveAuthor() {
      try {
        const d = await api('PUT', '/api/settings', { authorMode: !!s.authorMode, packsDir: s.packsDir || '' });
        S.info.settings = d.settings; errors.value = {};
        await loadConvs();
        toast(s.authorMode ? 'Author mode is on: the Original Pack can be changed.' : 'Author mode is off: the Original Pack is read only again.');
      } catch (e) { errors.value = e.data?.errors || {}; toast(e.message, true); }
    }
    onMounted(loadCache);
    const st = computed(() => S.info.database.stats);
    const cat = computed(() => S.info.catalog);
    // What the game uses, when it differs from the web tool's saved value. The game's menu (END) can change these
    // settings; the plugin keeps the player's values in its own settings.json, and they win over the web tool's.
    function gameValue(d) {
      const mine = S.game.pluginSettings || {};
      if (mine[d.name] !== undefined && mine[d.name] !== null) return { v: mine[d.name], menu: true };
      const now = S.game.connected ? S.game.settings : null;
      if (now && now[d.name] !== undefined && now[d.name] !== null) return { v: now[d.name], menu: false };
      return null;
    }
    function differs(d) { const g = gameValue(d); return g && S.defaults && g.v !== S.defaults[d.name] ? g : null; }
    const valueText = (d, v) => (d.type === 'bool' ? (v ? 'on' : 'off') : v + (/Seconds$/.test(d.name) ? ' seconds' : d.name === 'chanceScalePercent' ? ' %' : ''));
    function useOurs(d) { sendToGame('set_setting', { name: d.name, value: S.defaults[d.name] }, `setting “${d.label}” back to the web tool’s value`); }
    // cutscenes as a whole: at once, not with a Save button
    const cuts = reactive({ busy: false, msg: '', bad: false, left: 0, running: false });
    async function lookCuts() { if ('cutscenes' in S.info.settings) try { const d = await get('/api/cutscenes'); cuts.left = d.on === false ? d.inMods || 0 : 0; cuts.running = d.gameRunning === true; } catch (e) { /* nothing is known then */ } }
    async function saveCuts() {
      cuts.busy = true; cuts.msg = '';
      try { const d = await api('PUT', '/api/settings', { cutscenes: !!s.cutscenes }); S.info.settings = d.settings; S.lastPublish = d.publish || S.lastPublish; await lookCuts(); }
      catch (e) { s.cutscenes = !s.cutscenes; cuts.msg = e.message; cuts.bad = true; }
      finally { cuts.busy = false; }
    }
    async function takeCutsOut() {
      cuts.busy = true; cuts.msg = '';
      try { await api('POST', '/api/cutscenes/install'); cuts.msg = 'They are out of the mod manager’s folder. Press Mount there, and every cutscene is the game’s own again.'; cuts.bad = false; await lookCuts(); }
      catch (e) { cuts.msg = e.message; cuts.bad = true; }
      finally { cuts.busy = false; }
    }
    onMounted(lookCuts);
    const startsOff = computed(() => (S.game.pluginSettings?.disabledTriggers || []).map(k => S.info.triggers.find(t => t.kind === k)?.label || k));
    return { S, s, errors, msg, save, cache, clearCache, publish, st, langName, def, defErrors, defMsg, saveDefaults, cat, buildCatalog, startTour: () => startTour(), openHelp: () => openHelp(), saveAuthor,
      differs, valueText, useOurs, startsOff, supports, openConversation, BRIDGE_NAMES, cuts, saveCuts, takeCutsOut };
  },
  template: `
  <div class="settings">
    <header class="page-head"><h1>Settings</h1><p>How the game plays dialogues by itself, where the studio finds the game, and what it plays here.</p></header>
    <div class="card">
      <h3>Automatic play <span class="small muted">sent to the game with the dialogues</span></h3>
      <div class="small muted">These are the web tool's values for the game's own settings. The game's menu (END) can change them too; the game keeps what you change there, and that wins over the values here.</div>
      <div class="howworks" data-tour="howworks">
        <h4 class="eyebrow">How these work with each dialogue and rotation</h4>
        <p class="small muted">A rotation, or a dialogue's own start, decides when its turn comes and what plays. These settings are the rules every automatic play must still pass:</p>
        <ul class="small muted">
          <li><b>Dialogues may start by themselves</b> is the main switch: off, only what you start by hand plays.</li>
          <li><b>Quiet time after the game's own talk</b>: nothing starts until the game has been quiet this long.</li>
          <li><b>Quiet time after loading</b>: after a load nothing starts for this long, and the “now and then” clocks start counting only then (they also stand still while the game is paused).</li>
          <li><b>Least time between two dialogues</b> counts between any two automatic plays, from any dialogue or rotation; a rotation's own wait comes on top.</li>
          <li><b>How long a dialogue may wait for a quiet moment</b>: when a turn comes but it is not quiet, it waits this long; then that turn is skipped.</li>
          <li><b>Make every chance bigger or smaller</b> multiplies the chance of each dialogue and rotation.</li>
          <li>The <b>“Start …”</b> switches in the game's menu (for example “Start on entering a place”) turn a whole kind of start on or off.</li>
        </ul>
      </div>
      <div v-for="d in S.info.gameSettings" :key="d.name">
        <label class="check" v-if="d.type==='bool'"><input type="checkbox" v-model="def[d.name]"> {{ d.label }}</label>
        <label class="field" v-else><span>{{ d.label }} <span class="faint">({{ d.min }} to {{ d.max }})</span></span><input type="number" :min="d.min" :max="d.max" v-model.number="def[d.name]"></label>
        <div class="small faint" v-if="d.help">{{ d.help }}</div>
        <div class="ingame" v-if="differs(d)">
          <span>In the game: <b>{{ valueText(d, differs(d).v) }}</b> {{ differs(d).menu ? '(changed in the game’s menu)' : '(the game has not read this value yet)' }}</span>
          <button class="btn sm" v-if="differs(d).menu" :disabled="!supports('set_setting')" @click="useOurs(d)" :title="supports('set_setting') ? 'Sets the game back to ' + valueText(d, S.defaults[d.name]) : 'Start the game with Crimson Dialogue to change its settings from here'">Use the web tool’s value</button>
        </div>
        <div class="err" v-if="defErrors[d.name]">{{ defErrors[d.name] }}</div>
      </div>
      <div class="ingame" v-if="startsOff.length"><span>Kinds of start switched off in the game's menu: <b>{{ startsOff.join(', ') }}</b>. Switch them back on there (END, then Settings).</span></div>
      <div class="row-actions"><button class="btn primary" @click="saveDefaults">Save these</button><span class="small muted">{{ defMsg }}</span></div>
    </div>
    <div class="card" data-tour="cut-switch" v-if="'cutscenes' in S.info.settings">
      <h3>Cutscenes <span class="chip exp">Experimental</span></h3>
      <label class="check"><input type="checkbox" class="switch" v-model="s.cutscenes" :disabled="cuts.busy" @change="saveCuts"> Lines during cutscenes, and changes to cutscenes</label>
      <div class="hint">Off: the Cutscenes tab is gone, what you wrote for a cutscene stays silent in the game, and no cutscene is changed. Nothing you made is deleted; switch it on again and it is all there.</div>
      <div class="note" v-if="cuts.left">{{ cuts.left === 1 ? 'A file' : cuts.left + ' files' }} of the changed cutscenes {{ cuts.left === 1 ? 'is' : 'are' }} still in the mod manager’s folder.
        <div class="row-actions"><button class="btn sm" :disabled="cuts.busy || cuts.running" @click="takeCutsOut">Take them out</button><span class="small muted" v-if="cuts.running">Close the game first.</span></div></div>
      <div class="note" :class="cuts.bad ? 'bad' : 'ok'" v-if="cuts.msg">{{ cuts.msg }}</div>
      <div class="small faint">Without the studio: in the game press END, then Settings, and switch off “Start during a cutscene”. Changed cutscenes are a mod of their own, “Crimson Dialogue Cutscenes”: untick it in the mod manager and press Mount.</div>
    </div>
    <div class="card">
      <h3>Folders</h3>
      <label class="field"><span>Game folder</span><input type="text" v-model="s.gameDir"><span class="err" v-if="errors.gameDir">{{ errors.gameDir }}</span></label>
      <label class="field"><span>Bridge folder (where the studio and the plugin swap files)</span><input type="text" v-model="s.bridgeDir" :placeholder="s.gameDir + '\\\\bin64\\\\CrimsonDialogue'"><span class="small faint">Leave empty to use the game's bin64\\CrimsonDialogue folder. It is only created when you save or send something.</span></label>
      <label class="check"><input type="checkbox" class="switch" v-model="s.autoSaveToGame"> Save dialogues for the game every time I change one</label>
      <div class="row-actions"><button class="btn" @click="publish">Save dialogues for the game now</button><span class="small muted" v-if="S.lastPublish">{{ S.lastPublish.message }}</span></div>
      <div class="save-report small" v-if="S.lastPublish && ((S.lastPublish.leftOut || []).length || (S.lastPublish.stopWarnings || []).length)">
        <div v-if="(S.lastPublish.leftOut || []).length"><b>Not in the game's file:</b>
          <div v-for="x in S.lastPublish.leftOut" :key="x.id + x.why">“<a href="#" @click.prevent="openConversation(x.id)" v-if="S.convs.some(c => c.id === x.id)">{{ x.name || x.id }}</a><template v-else>{{ x.name || x.id }}</template>”: {{ x.why }}.</div></div>
        <div v-if="(S.lastPublish.stopWarnings || []).length"><b>Stops early when someone is not with you:</b>
          <div v-for="(w, i) in S.lastPublish.stopWarnings" :key="i">“<a href="#" @click.prevent="openConversation(w.id)">{{ w.name }}</a>”: {{ w.message.replace('the dialogue stops here', 'it stops at a line of ' + BRIDGE_NAMES[w.speaker] + '’s' + (w.where ? ' in ' + w.where : '')) }}</div></div>
      </div>
      <div class="row-actions"><button class="btn primary" @click="save">Save folders</button><span class="small muted">{{ msg }}</span></div>
    </div>
    <div class="card">
      <h3>Game catalogue <span class="small muted">names of quests, missions, knowledge and places</span></h3>
      <div class="kv small" v-if="cat.ok">
        <span>Built</span><span>{{ cat.builtAt }}</span>
        <span>Contains</span><span>{{ cat.counts.quests.toLocaleString() }} quests, {{ cat.counts.missions.toLocaleString() }} missions<template v-if="cat.counts.steps != null"> ({{ cat.counts.steps.toLocaleString() }} of them steps)</template>, {{ cat.counts.knowledge.toLocaleString() }} knowledge entries, {{ cat.counts.regions.toLocaleString() }} places ({{ cat.counts.towns }} towns)<template v-if="cat.counts.memories != null">, {{ cat.counts.memories.toLocaleString() }} Visione memories</template><template v-if="cat.counts.bosses != null">, {{ cat.counts.bosses }} bosses</template></span>
      </div>
      <div class="note" v-else>{{ cat.message }}</div>
      <label class="field"><span>Quests and knowledge file (story.json)</span><input type="text" v-model="s.storyCatalog" :placeholder="S.info.storyPath"></label>
      <label class="field"><span>Places file (places.json)</span><input type="text" v-model="s.placesCatalog" :placeholder="S.info.placesPath"></label>
      <div class="small faint">Leave empty for the files from the plugin project. After changing a file name, press Save folders first.</div>
      <div class="row-actions"><button class="btn" @click="buildCatalog">{{ cat.ok ? 'Build the catalogue again' : 'Build the catalogue' }}</button><span class="small muted">Takes a second. Dialogues are not touched.</span></div>
    </div>
    <div class="card" data-tour="author">
      <h3>Crimson Dialogue Original Pack</h3>
      <label class="check"><input type="checkbox" class="switch" v-model="s.authorMode" @change="saveAuthor"> Author mode</label>
      <div class="hint">For the person who makes the Original Pack: with it on, its packs can be changed like your own.</div>
      <label class="field"><span>Folder of the Original Pack</span><input type="text" v-model="s.packsDir" :placeholder="S.info.packsFolder"><span class="small faint">Leave empty for the “packs” folder next to the studio's own folder.</span><span class="err" v-if="errors.packsDir">{{ errors.packsDir }}</span></label>
      <div class="row-actions"><button class="btn" @click="saveAuthor">Save the folder</button></div>
    </div>
    <div class="card" data-tour="listening">
      <h3>Listening</h3>
      <label class="field"><span>Voice language to play</span>
        <select v-model="s.voiceLang" style="max-width:280px"><option v-for="(n, c) in st?.voiceLanguages || {}" :key="c" :value="c">{{ n }}</option></select></label>
      <div class="small muted">Not every game line is spoken in every language: the expansion added five voice languages for its own lines only. When a line is not spoken in this language, the studio plays the first one it has.</div>
      <h4 class="eyebrow">The sound program</h4>
      <SoundSetup />
      <div class="row-actions" v-if="cache"><span class="small muted">{{ cache.files }} converted sound files kept, {{ (cache.bytes/1048576).toFixed(1) }} MB</span><button class="btn sm" @click="clearCache">Clear</button></div>
      <div class="row-actions"><button class="btn primary" @click="save">Save</button></div>
    </div>
    <div class="card">
      <h3>Studio</h3>
      <label class="field"><span>Port</span><input type="number" v-model.number="s.port" min="1024" max="65535"><span class="err" v-if="errors.port">{{ errors.port }}</span></label>
      <div class="row-actions"><button class="btn primary" @click="save">Save settings</button><span class="small muted">{{ msg }}</span></div>
      <div class="row-actions"><button class="btn" @click="openHelp()"><Icon name="help" />Help and guides</button><button class="btn" @click="startTour()">Start the guided tour</button><span class="small muted">Short guides for one job each, or a walk through every part of the page (about two minutes).</span></div>
      <div class="small faint">Version {{ S.info.version }}</div>
    </div>
    <div class="card" v-if="st">
      <h3>Line list</h3>
      <div class="kv small">
        <span>Built</span><span>{{ st.builtAt }}</span>
        <span>Lines</span><span>{{ st.lines.toLocaleString() }} ({{ st.matched.toLocaleString() }} with subtitle, {{ st.unmatched.toLocaleString() }} without)</span>
        <span>Sound files</span><span>{{ Object.entries(st.filesPerLanguage).map(([c,n]) => langName(c) + ' ' + n.toLocaleString()).join(', ') }}</span>
        <span>Speakers</span><span>{{ st.speakers }}</span>
        <span>Kinds of line</span><span>{{ st.kinds }}</span>
      </div>
      <div class="small muted">After a game patch: close the studio, double-click <b>rebuild_index.bat</b> in the studio folder (about a minute), then start the studio again.</div>
    </div>
  </div>`,
};

const LinePicker = {
  components: { LineBrowser },
  setup() { return { S }; },
  template: `<div class="scrim" @click="S.picker=null"></div>
  <div class="modal" role="dialog" :aria-label="S.picker.title" @keydown.esc="S.picker=null">
    <header><b>{{ S.picker.title }}</b><span class="small faint hide-sm">Enter or Use picks the line · Esc closes</span><span class="spacer"></span><button class="btn ghost icon" @click="S.picker=null" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body"><LineBrowser pick :can-write="!!S.picker.onWrite" @picked="l => S.picker.onPick(l)" @write="w => S.picker.onWrite(w)" /></div>
  </div>`,
};

const App = {
  components: { LineBrowser, Conversations, GamePanel, Settings, LinePicker, ChooseDialog },
  setup() {
    watch(() => S.tab, v => lsSet('cdb.tab', v));
    if (S.tab === 'recordings' || S.tab === 'custom') S.tab = 'packs';   // the tab's names before 0.5.1
    if (!TABS.includes(S.tab)) S.tab = 'lines';
    watch(() => S.tab === 'cutscenes' && S.info && !cutsOn(), v => { if (v) S.tab = 'settings'; }, { immediate: true });
    if (location.hash === '#outlaws') {
      openPack('#outlaws');
      history.replaceState(null, '', location.pathname + location.search);
    }
    const pill = computed(() => {
      const g = S.game;
      if (!g.connected) return { cls: '', text: 'Game not connected' };
      const who = (g.speakers || []).map(s => (BRIDGE_NAMES[s.name] || s.name || '?') + (s.controlled ? ' (you)' : '')).join(', ');
      return { cls: g.reason ? 'warn' : 'ok', text: 'Game connected' + (who ? ' · ' + who : '') };
    });
    function cycleTheme() {
      const order = ['auto', 'light', 'dark']; S.theme = order[(order.indexOf(S.theme) + 1) % 3]; lsSet('cdb.theme', S.theme);
      if (S.theme === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = S.theme;
    }
    function onKey(e) {
      if (e.altKey && ['1', '2', '3', '4', '5', '6', '7'].includes(e.key)) { e.preventDefault(); S.tab = TABS[+e.key - 1]; }
      if (e.altKey && (e.key === 'g' || e.key === 'G')) { e.preventDefault(); S.gameOpen = !S.gameOpen; }
      if (e.key === 'Escape' && S.gameOpen) S.gameOpen = false;
      if (e.key === 'Escape' && S.choose) S.choose = null;
      else if (e.key === 'Escape' && S.picker) S.picker = null;
    }
    onMounted(async () => {
      if (S.theme !== 'auto') document.documentElement.dataset.theme = S.theme;
      window.addEventListener('keydown', onKey);
      await loadInfo();
      if (S.info) { try { await loadConvs(); } catch (e) { toast(e.message, true); } }
      if (S.info && !S.error) {
        if (!S.info.settings.tourSeen) setTimeout(() => startTour(), 400);
        else if (S.info.settings.newsSeen !== NEWS.version) openHelp(true);      // the first time after an update
      }
      pollGame(); gameTimer = setInterval(pollGame, 1500);
      // a script (or another window) changed the conversations: show the new ones when nothing is unsaved
      setInterval(async () => {
        if (document.hidden || S.dirty || !S.convVersion) return;
        try {
          const known = S.convVersion;
          const d = await get('/api/conversations/version');
          // (a change of the page's own that came back meanwhile is not one from outside)
          if (d.version !== known && S.convVersion === known && !S.dirty) { S.convVersion = d.version; await loadConvs(); toast('The dialogues were changed outside this page; showing the new ones.'); }
        } catch (e) { /* the studio stopped; the game poll says so */ }
      }, 4000);
    });
    // the Original Pack is not installed (0.4.0): said on top of every page until "Not now" (remembered in this browser);
    // the Packs tab and the tour's first step say it anyway
    const origHidden = ref(!!lsGet('cdb.origHidden', false));
    const noOrig = computed(() => originalMissing() && !origHidden.value);
    function hideOrig() { origHidden.value = true; lsSet('cdb.origHidden', true); }
    // the sound program is missing: said on top of the Lines and Dialogues pages until "Not now"
    const soundHidden = ref(!!lsGet('cdb.soundHidden', false));
    function hideSound() { soundHidden.value = true; lsSet('cdb.soundHidden', true); }
    return { S, pill, cycleTheme, loadInfo, knownFlags, openHelp: () => openHelp(), noOrig, hideOrig, ORIGINAL_MISSING, openPack, soundHidden, hideSound, openSoundGuide, cutsOn };
  },
  template: `
  <div class="shell">
    <header class="top">
      <div class="brand" :title="'Crimson Dialogue Studio ' + (S.info?.version || '')">
        <img class="brand-logo" src="/img/logo.png" alt="Crimson Dialogue" width="195" height="40">
        <img class="brand-emblem" src="/img/emblem_64.png" alt="Crimson Dialogue" width="30" height="30">
        <span class="brand-sub">Studio</span>
      </div>
      <nav class="tabs" aria-label="Pages">
        <button :class="{on: S.tab==='lines'}" :aria-current="S.tab==='lines' ? 'page' : null" @click="S.tab='lines'" data-tour="tab-lines" title="Lines · Alt 1">Lines</button>
        <button :class="{on: S.tab==='conversations'}" :aria-current="S.tab==='conversations' ? 'page' : null" @click="S.tab='conversations'" data-tour="tab-conversations" title="Dialogues · Alt 2">Dialogues</button>
        <button :class="{on: S.tab==='rotations'}" :aria-current="S.tab==='rotations' ? 'page' : null" @click="S.tab='rotations'" data-tour="tab-rotations" title="Rotations · Alt 3">Rotations</button>
        <button :class="{on: S.tab==='map'}" :aria-current="S.tab==='map' ? 'page' : null" @click="S.tab='map'" data-tour="tab-map" title="Map · Alt 4">Map</button>
        <button v-if="cutsOn()" :class="{on: S.tab==='cutscenes'}" :aria-current="S.tab==='cutscenes' ? 'page' : null" @click="S.tab='cutscenes'" data-tour="tab-cutscenes" title="Cutscenes (experimental): your own lines during a cutscene, and changes to it · Alt 7">Cutscenes</button>
        <button :class="{on: S.tab==='packs'}" :aria-current="S.tab==='packs' ? 'page' : null" @click="S.tab='packs'" data-tour="tab-packs" title="Packs: where custom lines, dialogues, rotations and drawn areas are saved · Alt 5">Packs</button>
        <button :class="{on: S.tab==='settings'}" :aria-current="S.tab==='settings' ? 'page' : null" @click="S.tab='settings'" data-tour="tab-settings" title="Settings · Alt 6">Settings</button>
      </nav>
      <span class="spacer"></span>
      <button class="btn ghost" @click="openHelp" title="Short guides, what is new, and the tour of the page" data-tour="tour-button"><Icon name="help" /><span class="hide-sm">Help</span></button>
      <button class="pill" data-tour="game-pill" :class="pill.cls" @click="S.gameOpen=true" :title="S.game.reason || 'Open the game panel (Alt+G)'"><span class="dot"></span><span class="pill-text">{{ pill.text }}</span></button>
      <button class="btn ghost icon" @click="cycleTheme" :title="'Theme: ' + (S.theme==='auto' ? 'follows Windows' : S.theme) + ' (click to change)'" :aria-label="'Theme: ' + S.theme"><Icon :name="S.theme==='auto' ? 'contrast' : S.theme==='light' ? 'sun' : 'moon'" /></button>
    </header>
    <main class="page">
      <div v-if="S.error" class="state"><h1>Could not load the studio</h1><div class="note bad">{{ S.error }}</div><button class="btn primary" @click="loadInfo">Try again</button></div>
      <div v-else-if="!S.info" class="loading">Loading…</div>
      <div v-else-if="!S.info.database.ok && !['settings', 'map', 'rotations', 'packs', 'cutscenes'].includes(S.tab)" class="state">
        <h1>The line list could not be opened</h1>
        <div class="note bad">{{ S.info.database.message }}</div>
        <div class="muted">Close the studio, double-click <b>rebuild_index.bat</b> in the studio folder, then start the studio again.</div>
      </div>
      <template v-else>
        <div class="note banner noorig nosound" v-if="!S.info.audio.ok && !soundHidden && !S.tour.on && (S.tab === 'lines' || S.tab === 'conversations')" role="status"><span>You cannot listen to the game’s own lines yet: the studio needs a small free program for that, which you add once.</span>
          <span class="row-actions"><button class="btn sm" @click="openSoundGuide">Show me how</button><button class="btn ghost sm" @click="hideSound">Not now</button></span></div>
        <div class="note banner noorig" v-if="noOrig && !S.tour.on && S.tab !== 'packs'" role="status"><span>{{ ORIGINAL_MISSING }} Unpack it into <span class="id">{{ S.info.packsFolder }}</span>, then start the studio again.</span>
          <span class="row-actions"><button class="btn sm" @click="openPack('')">Open the Packs tab</button><button class="btn ghost sm" @click="hideOrig">Not now</button></span></div>
        <LineBrowser v-if="S.tab==='lines'" />
        <Conversations v-else-if="S.tab==='conversations'" />
        <RotationsPage v-else-if="S.tab==='rotations'" />
        <MapPage v-else-if="S.tab==='map'" />
        <CutscenesPage v-else-if="S.tab==='cutscenes'" />
        <PacksPage v-else-if="S.tab==='packs'" />
        <Settings v-else />
      </template>
    </main>
    <GamePanel v-if="S.gameOpen" />
    <LinePicker v-if="S.picker" />
    <VoiceDrawer v-if="S.voiceLine" />
    <MissingVoices v-if="S.voiceMissing" />
    <WriteLineDialog v-if="S.writeLine" />
    <ChooseDialog v-if="S.choose" />
    <AddPerson v-if="S.addPerson" />
    <VoicePickDialog />
    <SoundDialog v-if="S.soundGuide && S.info" />
    <HelpHub v-if="S.help && S.info" />
    <Tour v-if="S.tour.on" />
    <datalist id="cdb-flags"><option v-for="f in knownFlags" :key="f" :value="f"></option></datalist>
    <div class="toasts" role="status" aria-live="polite"><div v-for="t in S.toasts" :key="t.id" class="toast" :class="{bad: t.bad === true, warn: t.bad === 'warn'}"><Icon :name="t.bad === 'warn' ? 'alert' : t.bad ? 'alert-circle' : 'check-circle'" /><span>{{ t.msg }}</span></div></div>
  </div>`,
};

const TABS = ['lines', 'conversations', 'rotations', 'map', 'packs', 'settings', 'cutscenes'];   // in the order of Alt 1 to Alt 7
// map.js, rotations.js and tour.js add their parts; start.js mounts the page.
const app = createApp(App);
// v-keep: a text box that shows a saved value and saves when it is left (@change) keeps what is being typed in it while
// it has the focus, also when the page is drawn again meanwhile (the game panel's update every 1.5 s, a save of something
// else coming back). Before web tool 0.7.5 that put the saved text back, and what was typed (a caption, a name) was lost.
app.directive('keep', {
  beforeUpdate(el) { el._cdbTyped = document.activeElement === el ? el.value : undefined; },
  updated(el) { if (el._cdbTyped !== undefined && document.activeElement === el && el.value !== el._cdbTyped) el.value = el._cdbTyped; el._cdbTyped = undefined; },
});
// A failure inside the page (a button or list that silently does nothing) is said on screen, not only in the browser's
// console, so it can be reported (web tool 0.7.3). The same message is said at most once every 15 s.
const pageErrSeen = new Map();
function pageError(err, where) {
  const msg = String(err?.message || err || 'unknown error');
  if (/ResizeObserver loop/.test(msg)) return;        // the browser's own harmless notice
  const now = Date.now();
  if (now - (pageErrSeen.get(msg) || 0) < 15000) return;
  pageErrSeen.set(msg, now);
  console.error('Crimson Dialogue Studio page error' + (where ? ' (' + where + ')' : '') + ':', err);
  try { toast('Something in the page failed: ' + msg + (where ? ' (' + where + ')' : '') + '. Refreshing the page clears it; please report this message.', true, 12000); } catch (e) { /* the toasts themselves failed */ }
}
app.config.errorHandler = (err, inst, info) => pageError(err, info);
window.addEventListener('error', (e) => pageError(e.error || e.message));
window.addEventListener('unhandledrejection', (e) => { if (e.reason?.status) return; pageError(e.reason); });   // API errors are said where they happen
