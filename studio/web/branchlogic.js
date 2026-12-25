/* CDBanter Studio: lines that play only if, branches and variables (web tool 0.7.0, CONTRACT.md 6k) - the plain logic,
   no page parts. The same rules as convs.py (walk_steps, required_speakers, guaranteed_present, stop_warnings,
   var_holds); tests\test_branching.py runs this file under Node and compares. Loaded before app.js.

   A dialogue's steps are lines and branch blocks:
     a line    {speaker, lineKey, voice, pauseBeforeMs, durationMs, (soundFormat), if: <cond>, do: [<change>]}
     a branch  {type: 'branch', branches: [{if: <cond>, label, steps}], else: {label, steps}, ifNone: 'stop' | 'continue'}
   <cond>: an object with fields of "only if" (all must hold), {all: [...]}, {any: [...]}, {not: <cond>},
           {var, is, value}, {played: 'this' | id, is, value}. */
'use strict';
(function (root) {
  const MAIN_SPEAKERS = ['Kliff', 'Oongka', 'Damian'];
  const NAMES = { Kliff: 'Kliff', Oongka: 'Oongka', Damian: 'Damiane', controlled: 'whoever you control', heard: 'someone in the game' };
  const isBranch = (s) => !!s && typeof s === 'object' && s.type === 'branch';
  // the ways of a branch block, "otherwise" last: [[key, way]] with key "branches[j]" or "else"
  function waysOf(s) {
    const out = (s.branches || []).map((w, j) => ['branches[' + j + ']', w]).filter(x => x[1] && typeof x[1] === 'object');
    if (s.else && typeof s.else === 'object') out.push(['else', s.else]);
    return out;
  }
  // every step at every depth in play order: fn(step, path, list, index, owner way info)
  function walkSteps(steps, fn, prefix) {
    (steps || []).forEach((s, i) => {
      if (!s || typeof s !== 'object') return;
      const p = (prefix || 'steps') + '[' + i + ']';
      fn(s, p, steps, i);
      if (isBranch(s)) for (const [k, w] of waysOf(s)) walkSteps(w.steps, fn, p + '.' + k + '.steps');
    });
  }
  function lineSteps(steps) { const out = []; walkSteps(steps, (s) => { if (!isBranch(s)) out.push(s); }); return out; }
  // the step at a path ("steps[2].branches[0].steps[1]"), with the list it is in and its index there
  function stepAt(conv, path) {
    const parts = path.match(/[a-z]+(\[\d+\])?/gi) || [];
    let obj = conv, list = null, idx = -1;
    for (const part of parts) {
      const m = /^([a-z]+)(?:\[(\d+)\])?$/i.exec(part);
      if (!m || obj == null) return null;
      obj = obj[m[1]];
      if (m[2] !== undefined) { list = obj; idx = +m[2]; obj = obj ? obj[idx] : undefined; }
    }
    return obj === undefined ? null : { step: obj, list, index: idx };
  }
  // every condition object of "only if" fields inside the lines and branches, at any depth (for the names of quests,
  // places and bosses it picks)
  function condLeaves(conv) {
    const out = [];
    const look = (c) => {
      if (!c || typeof c !== 'object') return;
      if (c.all || c.any) (c.all || c.any).forEach(look);
      else if (c.not) look(c.not);
      else if (!('var' in c) && !('played' in c)) out.push(c);
    };
    walkSteps(conv.steps, (s) => { if (isBranch(s)) (s.branches || []).forEach(w => look(w && w.if)); else look(s.if); });
    return out;
  }
  // who must be with you for the dialogue to start by itself: the speakers of lines that always play (outside every
  // branch, without "if"); whoever you control is always there
  function requiredSpeakers(steps) {
    const have = new Set((steps || []).filter(s => s && !isBranch(s) && s.if == null).map(s => s.speaker));
    return MAIN_SPEAKERS.filter(n => have.has(n));
  }
  const union = (sets) => sets.reduce((a, b) => new Set([...a, ...b]), new Set());
  const inter = (sets) => sets.length ? sets.reduce((a, b) => new Set([...a].filter(x => b.has(x)))) : new Set();
  // the companions surely with you whenever cond holds (or, negated, whenever it does not)
  function guaranteedPresent(cond, negated) {
    if (!cond || typeof cond !== 'object' || !Object.keys(cond).length) return new Set();
    if ('not' in cond) return guaranteedPresent(cond.not, !negated);
    if ('all' in cond || 'any' in cond) {
      const parts = (cond.all || cond.any || []).map(x => guaranteedPresent(x, negated));
      if (!parts.length) return new Set();
      return ('all' in cond) !== !!negated ? union(parts) : inter(parts);
    }
    if ('var' in cond || 'played' in cond) return new Set();
    if (negated) {
      const ks = Object.keys(cond);
      return ks.length === 1 && ks[0] === 'absent' && (cond.absent || []).length === 1 ? new Set(cond.absent) : new Set();
    }
    const out = new Set(cond.present || []);
    if ((cond.playingAs || []).length === 1) out.add(cond.playingAs[0]);
    return out;
  }
  function wayName(s, key) {
    if (key === 'else') return s.else && s.else.label ? '“' + s.else.label + '”' : '“Otherwise”';
    const j = +key.slice(9, -1), w = (s.branches || [])[j] || {};
    return w.label ? '“' + w.label + '”' : 'way ' + (j + 1);
  }
  // the lines where the dialogue stops when their speaker is not with you: [{path, speaker, never, where, message}]
  function stopWarnings(conv, nameOf) {
    nameOf = nameOf || wayName;
    const when = conv.when || {};
    const base = new Set([...requiredSpeakers(conv.steps), ...guaranteedPresent(when)]);
    const absent = new Set(when.absent || []);
    const out = [];
    (function walk(steps, prefix, sure, where) {
      (steps || []).forEach((s, i) => {
        if (!s || typeof s !== 'object') return;
        const p = prefix + '[' + i + ']';
        if (isBranch(s)) {
          let earlier = new Set();
          for (const [k, w] of waysOf(s)) {
            let here = new Set(earlier);
            if (k !== 'else') {
              here = union([here, guaranteedPresent(w.if)]);
              earlier = union([earlier, guaranteedPresent(w.if, true)]);
            }
            walk(w.steps, p + '.' + k + '.steps', union([sure, here]), where.concat([nameOf(s, k)]));
          }
          return;
        }
        const sp = s.speaker;
        if (!MAIN_SPEAKERS.includes(sp) || s.if != null || sure.has(sp)) return;
        const name = NAMES[sp] || sp, never = absent.has(sp);
        out.push({ path: p, speaker: sp, never, where: where.join(' › '),
          message: never ? `${name} is never with you in this dialogue (“NOT with the player”), so it always stops here.`
            : `If ${name} isn't with you, the dialogue stops here.` });
      });
    })(conv.steps, 'steps', base, []);
    return out;
  }
  // changes that only switch flags on (set to yes) or off (clear): [on, off]; else null
  function flagsOfActions(actions) {
    const on = [], off = [];
    for (const a of actions || []) {
      if ('set' in a && a.to === true) on.push(a.set);
      else if ('clear' in a) off.push(a.clear);
      else return null;
    }
    return [on, off];
  }
  // whether the dialogue needs a CDBanter that knows branches (supports word "branching")
  function usesBranching(conv) {
    let yes = false;
    walkSteps(conv.steps, (s) => { if (isBranch(s) || s.if != null || (s.do && s.do.length)) yes = true; });
    return yes || flagsOfActions(conv.do) === null;
  }
  // a variable holding value (undefined / null = no value) against "is <op> <want>": numbers compare as numbers and no
  // value counts as 0 for them; a word or yes equals only the very same; a word or yes is never more or less than a number
  function varHolds(value, op, want) {
    const none = value === undefined || value === null;
    if (op === 'set') return !none;
    if (op === 'unset') return none;
    let eq;
    if (want === true) eq = value === true;
    else if (typeof want === 'number') {
      const v = none ? 0 : value;
      if (typeof v !== 'number') return op === '!=';
      return { '=': v === want, '!=': v !== want, '<': v < want, '<=': v <= want, '>': v > want, '>=': v >= want }[op];
    } else eq = typeof value === 'string' && value === want;
    return op === '=' ? eq : op === '!=' ? !eq : false;
  }
  // A pretend situation for listening: {with: [speakers], as: speaker, played: n, vars: {name: value}, other: bool,
  // playedOther: {id: n}}. Conditions on things the page cannot judge (story, places, weather…) count as `other`.
  const WHO_FIELDS = ['present', 'absent', 'playingAs', 'flagsSet', 'flagsClear'];
  function evalCond(cond, sit) {
    if (!cond || typeof cond !== 'object') return true;
    if ('all' in cond) return (cond.all || []).every(x => evalCond(x, sit));
    if ('any' in cond) return (cond.any || []).some(x => evalCond(x, sit));
    if ('not' in cond) return !evalCond(cond.not, sit);
    if ('var' in cond) return varHolds((sit.vars || {})[cond.var], cond.is, cond.value);
    if ('played' in cond) {
      const n = cond.played === 'this' ? (sit.played || 0) : ((sit.playedOther || {})[cond.played] || 0);
      return varHolds(n, cond.is, cond.value);
    }
    const w = new Set(sit.with || []);
    w.add(sit.as || 'Kliff');
    for (const [k, v] of Object.entries(cond)) {
      if (k === 'present' && !(v || []).every(n => w.has(n))) return false;
      if (k === 'absent' && (v || []).some(n => w.has(n))) return false;
      if (k === 'playingAs' && (v || []).length && !v.includes(sit.as || 'Kliff')) return false;
      if (k === 'flagsSet' && !(v || []).every(n => varHolds((sit.vars || {})[n], 'set'))) return false;
      if (k === 'flagsClear' && !(v || []).every(n => varHolds((sit.vars || {})[n], 'unset'))) return false;
      if (!WHO_FIELDS.includes(k) && !isEmptyValue(v) && !sit.other) return false;
    }
    return true;
  }
  const isEmptyValue = (v) => v === undefined || v === null || v === false || v === 'any' || (Array.isArray(v) && !v.length);
  function applyChanges(vars, actions) {
    for (const a of actions || []) {
      if ('set' in a) vars[a.set] = a.to;
      else if ('add' in a) { const v = vars[a.add]; vars[a.add] = (typeof v === 'number' ? v : 0) + Number(a.by || 0); }
      else if ('clear' in a) delete vars[a.clear];
    }
  }
  // What a dialogue plays in a pretend situation, as the plugin would (CONTRACT.md 6k): {lines: [{step, path}], end:
  // {path, why} | null (where it stops early), ways: [{path, key}] (the way each branch took), skipped: [path]}
  function walkPath(conv, sit) {
    const vars = Object.assign({}, sit.vars || {});
    const s2 = Object.assign({}, sit, { vars });
    const w = new Set(sit.with || []); w.add(sit.as || 'Kliff');
    const out = { lines: [], end: null, ways: [], skipped: [] };
    (function play(steps, prefix) {
      for (let i = 0; i < (steps || []).length; i++) {
        if (out.end) return;
        const s = steps[i]; if (!s || typeof s !== 'object') continue;
        const p = prefix + '[' + i + ']';
        if (isBranch(s)) {
          const ways = waysOf(s);
          let took = ways.find(([k, x]) => k !== 'else' && evalCond(x.if, s2));
          if (!took) took = ways.find(([k]) => k === 'else');
          if (!took) {
            out.ways.push({ path: p, key: null });
            if ((s.ifNone || 'stop') === 'stop') { out.end = { path: p, why: 'none of its ways holds, so the dialogue ends here' }; return; }
            continue;
          }
          out.ways.push({ path: p, key: took[0] });
          play(took[1].steps, p + '.' + took[0] + '.steps');
          continue;
        }
        const here = s.speaker === 'controlled' || s.speaker === 'heard' || w.has(s.speaker);
        if (s.if != null) {
          if (!here || !evalCond(s.if, s2)) { out.skipped.push(p); continue; }
        } else if (!here) {
          out.end = { path: p, why: `${NAMES[s.speaker] || s.speaker} isn't with you, so the dialogue stops here` };
          return;
        }
        out.lines.push({ step: s, path: p });
        applyChanges(vars, s.do);
      }
    })(conv.steps, 'steps');
    return out;
  }
  // Every variable (flags too) the dialogues and rotations name: {name: {set: [{id, name, path, what}], used: [...],
  // kinds: ['number' | 'word' | 'yes']}}
  function variableIndex(convs, rotations) {
    const out = {};
    const entry = (n) => (out[n] = out[n] || { set: [], used: [], kinds: [] });
    const vw = (v) => (v === true ? 'yes' : typeof v === 'string' ? '“' + v + '”' : String(v));
    const kind = (v) => (v === true ? 'yes' : typeof v === 'number' ? 'number' : 'word');
    function noteActions(c, acts, path) {
      for (const a of acts || []) {
        const k = 'set' in a ? 'set' : 'add' in a ? 'add' : 'clear', e = entry(a[k]);
        e.set.push({ id: c.id, name: c.name, path, what: k === 'set' ? 'sets it to ' + vw(a.to) : k === 'add' ? (a.by < 0 ? 'takes away ' + (-a.by) : 'adds ' + a.by) : 'clears it' });
        if (k === 'set' && !e.kinds.includes(kind(a.to))) e.kinds.push(kind(a.to));
        if (k === 'add' && !e.kinds.includes('number')) e.kinds.push('number');
      }
    }
    function noteCond(o, cond, path) {
      if (!cond || typeof cond !== 'object') return;
      if ('var' in cond) { entry(cond.var).used.push({ id: o.id, name: o.name, path, op: cond.is, value: cond.value }); return; }
      for (const k of ['all', 'any']) (cond[k] || []).forEach((x, i) => noteCond(o, x, path + '.' + k + '[' + i + ']'));
      if ('not' in cond) noteCond(o, cond.not, path + '.not');
      for (const [f, op] of [['flagsSet', 'set'], ['flagsClear', 'unset']]) for (const n of (Array.isArray(cond[f]) ? cond[f] : [])) entry(n).used.push({ id: o.id, name: o.name, path: path + '.' + f, op });
      if (Array.isArray(cond.vars)) cond.vars.forEach((v, i) => {
        if (v && typeof v === 'object' && 'var' in v) entry(v.var).used.push({ id: o.id, name: o.name, path: path + '.vars[' + i + ']', op: v.is, value: v.value });
      });
    }
    for (const c of convs || []) {
      for (const n of c.setFlags || []) noteActions(c, [{ set: n, to: true }], 'setFlags');
      for (const n of c.clearFlags || []) noteActions(c, [{ clear: n }], 'clearFlags');
      noteActions(c, c.do, 'do');
      noteCond(c, c.when, 'when');
      walkSteps(c.steps, (s, p) => {
        if (isBranch(s)) (s.branches || []).forEach((w, j) => noteCond(c, w.if, p + '.branches[' + j + '].if'));
        else { noteCond(c, s.if, p + '.if'); noteActions(c, s.do, p + '.do'); }
      });
    }
    for (const r of rotations || []) {
      noteCond(r, r.when, 'when');
      (r.members || []).forEach((m, i) => noteCond(r, m && m.when, 'members[' + i + '].when'));
    }
    return out;
  }
  // ---- a dialogue's part in a rotation (web tool 0.8.0, CONTRACT.md 6l; the same rule as convs.member_role, which
  // tests\test_rotation_roles.py compares with this under Node). 'backup': by hand, or the same start as the rotation's
  // (naming nothing it does not), or the same kind of timing; 'particular': the same kind, narrower in some field (one
  // memory of "any memory", "to the end", one place, another spot…): it plays first at that moment; 'own': another kind
  // of start: it plays at its own moment under the rotation's conditions and switch.
  const NO_START_KINDS = ['manual', 'rotation'];
  const TIMING_KINDS = ['interval', 'idle', 'in_combat'];
  const POINT_FIELDS = ['x', 'y', 'z', 'radius'];
  const sortKeys = (v) => (Array.isArray(v) ? v.map(sortKeys) : v && typeof v === 'object'
    ? Object.keys(v).sort().reduce((o, k) => { o[k] = sortKeys(v[k]); return o; }, {}) : v);
  const listItems = (v) => new Set((Array.isArray(v) ? v : []).map(x => JSON.stringify(sortKeys(x))));
  function sameNumber(a, b) {
    const x = Number(a), y = Number(b);
    return a !== null && b !== null && a !== '' && b !== '' && a !== undefined && b !== undefined && !isNaN(x) && !isNaN(y) ? x === y : a === b;
  }
  function narrowerField(name, mine, theirs) {
    if (Array.isArray(mine) || Array.isArray(theirs)) {
      const m = listItems(mine), t = listItems(theirs);
      return m.size > 0 && (m.size !== t.size || [...m].some(x => !t.has(x)));
    }
    if (typeof mine === 'boolean' || typeof theirs === 'boolean') return !!mine && !theirs;
    if (POINT_FIELDS.includes(name)) return !sameNumber(mine, theirs);
    if (mine === null || mine === undefined || mine === '' || mine === theirs) return false;
    return !sameNumber(mine, theirs);
  }
  const MAX_TRIGGERS = 8;
  function convTriggers(c) {
    if (!c || typeof c !== 'object' || !c.trigger || typeof c.trigger !== 'object') return [];
    const extras = Array.isArray(c.extraTriggers) ? c.extraTriggers.filter(t => t && typeof t === 'object') : [];
    return [c.trigger].concat(extras);
  }
  function memberRole(own, rot) {
    own = own && typeof own === 'object' ? own : {};
    rot = rot && typeof rot === 'object' ? rot : {};
    const kind = own.kind;
    if (!kind || NO_START_KINDS.includes(kind)) return 'backup';
    if (kind !== rot.kind) return 'own';
    if (TIMING_KINDS.includes(kind)) return 'backup';
    const names = [...new Set(Object.keys(own).concat(Object.keys(rot)))].filter(k => k !== 'kind' && k !== 'maxDistance');
    return names.some(k => narrowerField(k, own[k], rot[k])) ? 'particular' : 'backup';
  }
  function memberRoleMulti(triggers, rot) {
    const trigs = Array.isArray(triggers) ? triggers : (triggers && typeof triggers === 'object' ? [triggers] : []);
    if (!trigs.length) return { role: 'backup', alsoBackup: false, ownStarts: [], startRoles: [] };
    const startRoles = trigs.map(t => memberRole(t, rot));
    const ownStarts = [];
    for (let i = 0; i < trigs.length; i++) if (startRoles[i] !== 'backup') ownStarts.push({ role: startRoles[i], trigger: trigs[i] });
    if (!ownStarts.length) return { role: 'backup', alsoBackup: false, ownStarts: [], startRoles };
    return { role: ownStarts[0].role, alsoBackup: startRoles.some(r => r === 'backup'), ownStarts, startRoles };
  }
  // its part in each rotation it is in, in the order they are written for the game: particular or own only in the first
  // of them (it plays at its own start once), a backup in the others. trigger may be one trigger object or an array of
  // starts (CONTRACT.md 6n). rots: [{id, trigger}]. → [{id, role, alsoBackup, ownStarts, first}]
  function memberRoles(trigger, rots) {
    let first = null;
    return (rots || []).map(r => {
      const m = memberRoleMulti(trigger, r.trigger);
      const role = m.role;
      if (role !== 'backup' && first) return { id: r.id, role: 'backup', alsoBackup: false, ownStarts: [], first };
      if (role !== 'backup') first = r.id;
      return { id: r.id, role, alsoBackup: m.alsoBackup, ownStarts: m.ownStarts, first: null };
    });
  }
  const api = { MAIN_SPEAKERS, MAX_TRIGGERS, convTriggers, isBranch, waysOf, walkSteps, lineSteps, stepAt, condLeaves, requiredSpeakers, guaranteedPresent, stopWarnings,
    flagsOfActions, usesBranching, varHolds, evalCond, applyChanges, walkPath, variableIndex, wayName, memberRole, memberRoleMulti, memberRoles };
  root.CDBLogic = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
