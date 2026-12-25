// A stand-in for the game's side of the bridge, in the sandbox's bridge folder only: the state.json the Crimson Dialogue plugin
// writes. "Seen before" (the default for the whole run) is the usual situation of the person using the studio: the
// plugin ran once, so the page knows what it can do (branching, "The Visione memory just watched is"…), and the game is
// closed now. "Running" keeps the file fresh (the studio calls a game silent after 5 s) so the game panel and
// "Play in game" can be clicked; requests then land in the sandbox's bridge folder and nobody answers them.
// { older: true } stands for a plugin before 0.9.0: without "rotation:own_start" (CONTRACT.md 6l), so dialogues in
// rotations still go by the rotation only there (and without what came later). { older: '0.9.1' } stands for plugin
// 0.9.0: without "rotation:if_pick_cannot_play" (CONTRACT.md 6m), so a rotation still picks another one right away.
'use strict';
const fs = require('fs');
const path = require('path');

const STUDIO = path.resolve(__dirname, '..', '..');
const spec = JSON.parse(fs.readFileSync(path.join(STUDIO, 'triggers.json'), 'utf-8'));
const NEEDS = new Set();
for (const t of spec.triggers) { if (t.needs) NEEDS.add(t.needs.replace('{interaction}', 'pet')); for (const n of t.needsOneOf || []) NEEDS.add(n);
  for (const f of t.fields || []) for (const o of f.options || []) if (o.needs) NEEDS.add(o.needs); }
for (const c of spec.conditions) if (c.needs) NEEDS.add(c.needs);
const SUPPORTS = ['speaker:heard', 'line:thought', 'trigger:line_heard:stop', 'say_kind', 'say_line', 'play_conversation', 'stop', 'set_flag', 'set_var', 'reset_played', 'set_setting', 'test_trigger',
  'branching', 'rotations', 'play_cutscene', 'rotation:own_start', 'rotation:if_pick_cannot_play', 'sound_format', ...NEEDS].filter(x => !x.startsWith('trigger:interaction'));

// what a plugin older than a version lacks, and the version it says it is
const OLDER = {
  '0.9.0': { plugin: '0.8.1-e2e', lacks: ['rotation:own_start', 'rotation:if_pick_cannot_play'] },
  '0.9.1': { plugin: '0.9.0-e2e', lacks: ['rotation:if_pick_cannot_play'] },
  '0.6.0': { plugin: '0.5.1-e2e', lacks: ['trigger:in_cutscene', 'line:thought', 'play_cutscene'] },      // no lines during a cutscene (6x)
  '0.5.1': { plugin: '0.5.0-e2e', lacks: ['trigger:line_heard:story'] },      // (the public numbers, after 0.9.x) no story lines (6s)
};

// what people just said in the "running" game (CONTRACT.md 6s), as the plugin wrote it on 2026-12-23
const HEARD = [
  { number: 77, secondsAgo: 4.2, character: 1002232, remark: true, fighting: true, canAnswer: true, distance: 9.5, name: 'Righteous Inquisitor',
    file: 'nhm_adult_soldier_1_aidialogstringinfogroup_battleing_01359', text: "You're almost done!" },
  { number: 76, secondsAgo: 75, character: 0, remark: false, fighting: false, canAnswer: false, distance: -1, name: 'Somebody',
    file: 'nobody_knows_this_file_1', text: 'A line the list does not know.' },
];

// the scenes that run around the player, and those that ran in this session (CONTRACT.md 6t)
const BEATRICE = { key: 'cd_seq_quest_bloodcoronation_3350_dlc', name: "Discover Beatrice Azerian's Corpse" };
const SCENES = [{ ...BEATRICE, running: true, hasYou: true, meters: 8, overSeconds: null }];
const SCENES_SEEN = [{ ...BEATRICE, ms: 1, running: true }, { key: 'cd_seq_quest_bloodcoronation_1500', name: 'Demeniss Prison Stealth Caliburn', ms: 1, running: false }];
// and the cutscenes that ended in it, newest first (6u)
const CUTSCENES_SEEN = [{ key: BEATRICE.key + '#1', ms: 2 }, { key: 'cd_boss_airplane_9000', ms: 1 }];

// opts.test: how the test of a cutscene goes (6za); null: the game version does not allow it
const NO_TEST = { phase: 'off', key: null, part: '', startedMs: 0, savesHeldBack: 0, note: '' };

function state(running, opts = {}) {
  const old = opts.older ? OLDER[opts.older === true ? '0.9.0' : opts.older] : null;
  if (opts.older && !old) throw new Error('plugin.js knows no plugin older than ' + opts.older);
  const st = {
    contract: 2, plugin: old ? old.plugin : '0.4.0-e2e', updatedMs: running ? Date.now() : Date.now() - 3600 * 1000, ready: true, problem: '',
    supports: old ? SUPPORTS.filter(x => !old.lacks.includes(x)) : SUPPORTS,
    speakers: running ? [{ name: 'Kliff', controlled: true, canSpeak: true }, { name: 'Oongka', canSpeak: true, distanceM: 4 }] : [],
    now: running ? { places: ['Hernand'], position: [1000.5, 30.2, -2000.25], combat: false, gameTalking: false, quietSeconds: 12,
      clock: { hour: 21, minute: 30, day: 3 }, weather: ['Rain'], playingAs: 'Kliff', scenes: SCENES, comingUp: [], heldBack: '' } : null,
    playthrough: running ? { id: '9f31c2a7d04e11b6', recognised: true, clock: 1234 } : null,
    waiting: [], recent: [], heard: running ? HEARD : [], scenesSeen: running ? SCENES_SEEN : [], cutscenesSeen: running ? CUTSCENES_SEEN : [],
    cutsceneTest: opts.test === undefined ? NO_TEST : opts.test,
  };
  if (opts.test === null) st.supports = st.supports.filter(x => x !== 'play_cutscene');
  if (old && old.lacks.includes('play_cutscene')) delete st.cutsceneTest;
  return st;
}

function write(dir, running, opts) {
  fs.mkdirSync(dir, { recursive: true });
  const f = path.join(dir, 'state.json');
  fs.writeFileSync(f + '.tmp', JSON.stringify(state(running, opts)));
  fs.renameSync(f + '.tmp', f);
}

// keeps a "running" game's state.json fresh until stop() is called (which leaves the usual "seen before" plugin)
function run(dir, opts) {
  write(dir, true, opts);
  const t = setInterval(() => { try { write(dir, true, opts); } catch (e) { /* the next tick tries again */ } }, 1000);
  return { stop() { clearInterval(t); write(dir, false); } };
}

function forget(dir) { fs.rmSync(path.join(dir, 'state.json'), { force: true }); }

module.exports = { write, run, forget, SUPPORTS, NO_TEST };
