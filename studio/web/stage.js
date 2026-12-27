/* Crimson Dialogue Studio: the 3D stage of the Cutscenes tab (experimental; stage.py, CONTRACT.md 6z).
   A quick, simple picture of a cutscene: its people in their own bodies and clothes, the things they hold, what
   stands around them, and the game's cameras. Everything comes out of the user's own game files, a pack at a time, and is only drawn.
   The game's axes are left-handed (x = a person's left, y = up, a person looks along -z): the whole scene hangs in a group that is
   mirrored along z, and everything inside keeps the game's own numbers.
   three.js is loaded the first time a stage is shown. Loaded before cutscenes.js. */
'use strict';

const StageKit = {
  T: null, packs: new Map(),
  three() { return (this.T_ ||= import('/vendor/three.module.min.js').then(m => (this.T = m))); },
  // one pack: what it says about itself, and its lists of numbers. Kept while the page is open (the most recent ones).
  pack(url) {
    if (!this.packs.has(url)) {
      if (this.packs.size > 260) this.packs.delete(this.packs.keys().next().value);
      this.packs.set(url, (async () => {
        const r = await fetch(url, { headers: { 'X-CDBanter-Studio': '1' } });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || 'It could not be read.');
        const b = await r.arrayBuffer(), n = new DataView(b).getUint32(4, true), about = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 8, n))), l = {};
        const kinds = { f4: Float32Array, u4: Uint32Array, u2: Uint16Array, i2: Int16Array, u1: Uint8Array, i1: Int8Array };
        for (const [k, [kind, at, count]] of Object.entries(about.lists)) l[k] = new kinds[kind](b, 8 + n + at, count);
        return Object.assign(about, { l });
      })());
      this.packs.get(url).catch(() => this.packs.delete(url));
    }
    return this.packs.get(url);
  },
  // a picture that came in a pack, ready to be put on a shape. colour: it is a colour (not bumps or how much is there)
  async picture(p, name, colour) {
    const T = this.T, b = await createImageBitmap(new Blob([p.l[name]]), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' }), t = new T.Texture(b);
    t.wrapS = t.wrapT = T.RepeatWrapping; t.flipY = false; t.anisotropy = 4; if (colour) t.colorSpace = T.SRGBColorSpace;
    t.needsUpdate = true; t.addEventListener('dispose', () => b.close());
    return t;
  },
  async clip(file) {
    const c = await this.pack('/api/stage/clip?' + qs({ file }));
    if (!c.of) {
      const { f, q, v } = c.l; c.of = new Map(); c.wide = new Map();
      for (const [h, ch, wide, at, n, from] of c.tracks) {
        const m = wide ? c.wide : c.of; if (!m.has(h)) m.set(h, {});
        m.get(h)[ch] = { f: f.subarray(at, at + n), v: ch === 'R' ? q.subarray(from * 4, (from + n) * 4) : v.subarray(from * 3, (from + n) * 3) };
      }
    }
    return c;
  },
  // the curve of a place or a turn: keys [second, value, slope before, slope after, kind]
  curve(ks, t) {
    if (!ks || !ks.length) return 0;
    if (t <= ks[0][0]) return ks[0][1];
    for (let i = 1; i < ks.length; i++) if (t < ks[i][0]) {
      const a = ks[i - 1], b = ks[i], n = b[0] - a[0], x = (t - a[0]) / n;
      if (a[4] === 2) return a[1];
      if (a[4] === 1) return a[1] + (b[1] - a[1]) * x;
      const m0 = 3 * a[3] * n, m1 = -3 * b[2] * n, x2 = x * x, x3 = x2 * x;
      return (2 * x3 - 3 * x2 + 1) * a[1] + (x3 - 2 * x2 + x) * m0 + (3 * x2 - 2 * x3) * b[1] + (x3 - x2) * m1;
    }
    return ks[ks.length - 1][1];
  },
  // where in the keys a frame is: [the key before, the key after, how far between them]
  at(f, x) {
    let lo = 0, hi = f.length - 1;
    if (x <= f[0]) return [0, 0, 0];
    if (x >= f[hi]) return [hi, hi, 0];
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (f[m] <= x) lo = m; else hi = m; }
    return [lo, hi, (x - f[lo]) / (f[hi] - f[lo])];
  },
};
const STAGE_SOCKETS = { rhand_socket: 'Bip01 R Hand', lhand_socket: 'Bip01 L Hand', head_socket: 'Bip01 Head' };

class StageView {
  constructor(canvas, on) {
    const T = StageKit.T;
    this.canvas = canvas; this.on = on || {}; this.people = new Map(); this.things = []; this.pics = []; this.mode = 'game'; this.t = 0; this.part = null; this.dead = false;
    this.r = new T.WebGLRenderer({ canvas, antialias: true, powerPreference: 'low-power' });
    this.r.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.scene = new T.Scene(); this.root = new T.Group(); this.root.scale.z = -1; this.scene.add(this.root);
    this.cam = new T.PerspectiveCamera(40, 16 / 9, .05, 400);
    this.sky = new T.HemisphereLight(0xffffff, 0x8a8378, 2.5); this.sun = new T.DirectionalLight(0xfff4e2, 2.6);
    this.scene.add(this.sky, this.sun, this.sun.target);
    // only people throw a shadow: it shows where they stand, and no roof makes the picture dark
    this.r.shadowMap.enabled = this.sun.castShadow = true; this.sun.shadow.mapSize.set(2048, 2048); this.sun.shadow.normalBias = .03; this.sun.shadow.radius = 3;
    Object.assign(this.sun.shadow.camera, { left: -11, right: 11, top: 11, bottom: -11, near: 1, far: 50 });
    this.floor = new T.GridHelper(40, 40, 0x888888, 0x888888); this.floor.material.transparent = true; this.floor.material.opacity = .3; this.root.add(this.floor);
    this.free = { at: new T.Vector3(), yaw: .6, pitch: .25, far: 5, fov: 40 }; this.grab = 0; this.nudge = null; this.turned = null;
    this.tmp = { m: new T.Matrix4(), m2: new T.Matrix4(), m3: new T.Matrix4(), v: new T.Vector3(), v2: new T.Vector3(), q: new T.Quaternion(), q2: new T.Quaternion(), q3: new T.Quaternion(), e: new T.Euler(0, 0, 0, 'YXZ'), one: new T.Vector3(1, 1, 1), s: new T.Vector3() };
    this.hands();
    this.watch = new ResizeObserver(() => { this.size(); this.draw(); }); this.watch.observe(canvas.parentElement); this.size();
  }
  size() {
    const b = this.canvas.parentElement.getBoundingClientRect(); if (!b.width || !b.height) return;
    this.r.setSize(b.width, b.height, false); this.cam.aspect = b.width / b.height; this.cam.updateProjectionMatrix();
  }
  colours(bg) { const T = StageKit.T; this.scene.background = new T.Color(bg); this.scene.fog = new T.Fog(bg, 38, 85); this.draw(); }     // (the surroundings end at 60 m)
  draw() { if (!this.asked && !this.dead) this.asked = requestAnimationFrame(() => { this.asked = 0; if (!this.dead) this.render(); }); }
  close() {
    this.dead = true; cancelAnimationFrame(this.asked); this.watch.disconnect();
    this.root.traverse(o => { o.geometry?.dispose(); for (const m of o.material ? [o.material].flat() : []) m.dispose(); o.skeleton?.dispose(); });
    for (const t of this.pics) t.dispose();
    this.r.dispose(); this.r.forceContextLoss?.();
  }

  // ---- what is on it
  // scene = /api/stage/scene; what was there already stays there (a change of the cutscene only changes times)
  async set(scene) {
    this.data = scene; this.partAt = null; this.nudge = null;
    const people = new Map(), files = new Set();
    for (const p of scene.parts) {
      for (const w of p.people) { if (w.known) people.set(w.id, w); for (const m of w.moves.concat(w.faces)) files.add(m.file); }
    }
    for (const [id, w] of this.people) if (!people.has(id)) { this.root.remove(w.group, w.dark); this.people.delete(id); }
    const jobs = []; let done = 0;
    const step = (what) => (p) => p.then(() => { this.on.progress?.(++done, jobs.length); this.draw(); }, e => { done++; this.on.problem?.(what, e.message); });
    const near = this.nearest(scene, people);
    for (const w of people.values()) if (!this.people.has(w.id)) jobs.push([w.name, () => this.person(w, !near.has(w.id))]);
    for (const f of files) jobs.push([f, () => this.clip(f)]);
    const seen = new Set(this.things.map(x => x.id));
    for (const p of scene.parts) for (const x of p.things) if (!seen.has(x.id)) { seen.add(x.id); jobs.push([x.name, () => this.thing(x), true]); }
    if (this.landOf !== scene.id) { this.landOf = scene.id; jobs.push(['the place', () => this.world(scene.id)]); }
    this.on.progress?.(0, jobs.length); this.draw();
    // a few at a time; a thing without a shape is no problem worth telling
    const queue = jobs.slice(), run = async () => { while (queue.length && !this.dead) { const [what, f, quiet] = queue.shift(); if (quiet) await step(what)(f().catch(() => {})); else await step(what)(f()); } };
    await Promise.all([run(), run(), run(), run()]);
  }
  async clip(file) { const c = await StageKit.clip(file); (this.clips ||= new Map()).set(file, c); return c; }
  shape(p, more) {
    const T = StageKit.T, g = new T.BufferGeometry();
    g.setAttribute('position', new T.BufferAttribute(p.l.P, 3)); g.setIndex(new T.BufferAttribute(p.l.F, 1));
    if (p.l.N) g.setAttribute('normal', p.l.N instanceof Int8Array ? new T.BufferAttribute(p.l.N, 4, true) : new T.BufferAttribute(p.l.N, 3));
    if (more) more(g);
    return g;
  }
  // In a crowd only the ones nearest to a camera are drawn in full: 100 of them would be too much for any computer.
  nearest(scene, people, most = 14) {
    if (people.size <= most) return new Set(people.keys());
    const T = StageKit.T, far = new Map(), q = new T.Quaternion(), a = new T.Vector3(), b = new T.Vector3();
    for (const p of scene.parts) for (const s of p.shots) for (const w of p.people) {
      const c = p.cameras[s.cam], t = s.t + s.d / 2; if (!c || !people.has(w.id) || this.much(w, t) < .1) continue;
      const on = c.attached?.find(k => k.t <= t && t < k.t + k.d), to = on && p.people.find(y => y.ctl === on.to);
      this.placeOf(to ? to.place : c, t, a, q); this.placeOf(w.place, t, b, new T.Quaternion()); const d = b.sub(a), ahead = to ? 1 : d.dot(new T.Vector3(0, 0, 1).applyQuaternion(q));
      const v = ahead > 0 ? d.length() * s.fov : 1e4; if (!(far.get(w.id) <= v)) far.set(w.id, v);
    }
    return new Set([...people.keys()].sort((x, y) => (far.get(x) ?? 1e6) - (far.get(y) ?? 1e6)).slice(0, most));
  }
  // the shape of a character and what lies on it: made once, however many of them are in the scene
  body(p) {
    const T = StageKit.T, all = (this.bodies ||= new Map());
    if (!all.has(p)) all.set(p, (async () => {
      const g = this.shape(p, (x) => {
        x.setAttribute('skinIndex', new T.BufferAttribute(p.l.BI, 4)); x.setAttribute('skinWeight', new T.BufferAttribute(p.l.BW, 4, p.l.BW instanceof Uint8Array));
        if (p.l.UV) x.setAttribute('uv', new T.BufferAttribute(p.l.UV, 2)); if (p.l.C) x.setAttribute('color', new T.BufferAttribute(p.l.C, 3, true));
      });
      if (!p.looks) return { g, looks: [new T.MeshLambertMaterial({ vertexColors: true, side: T.DoubleSide })] };        // (from a server of before 0.6)
      const pics = new Map(), pic = (name, colour) => { if (!pics.has(name)) pics.set(name, StageKit.picture(p, name, colour).then(t => (this.pics.push(t), t))); return pics.get(name); };
      const looks = await Promise.all(p.looks.map(async (l, i) => {
        g.addGroup(l.from, l.count, i);
        const m = new T.MeshLambertMaterial({ side: T.DoubleSide });
        if (l.map) m.map = await pic(l.map, true); else m.color.setRGB(...l.colour, T.SRGBColorSpace);
        if (l.normal) m.normalMap = await pic(l.normal);
        if (l.alpha) { m.alphaMap = await pic(l.alpha); m.alphaTest = .3; m.alphaToCoverage = true; }
        return m;
      }));
      return { g, looks };
    })());
    return all.get(p);
  }
  async person(w, crowd) {
    const T = StageKit.T, p = await StageKit.pack('/api/stage/person?' + qs({ key: w.key, crowd: crowd ? 1 : '' }));
    if (this.dead || this.people.has(w.id)) return;
    const { g, looks } = await this.body(p); if (this.dead || this.people.has(w.id)) return;
    const bones = p.bones.map((n, i) => { const b = new T.Bone(); b.name = n; b.position.fromArray(p.l.rp, i * 3); b.quaternion.fromArray(p.l.rq, i * 4); b.scale.fromArray(p.l.rs, i * 3); return b; });
    const group = new T.Group(), mesh = new T.SkinnedMesh(g, looks.map(m => m.clone()));       // (each fades by itself; the pictures are shared)
    p.parents.forEach((q, i) => (q < 0 ? group : bones[q]).add(bones[i]));
    mesh.frustumCulled = false; mesh.castShadow = true;
    mesh.bind(new T.Skeleton(bones, bones.map((_b, i) => new T.Matrix4().fromArray(p.l.back, i * 16))), new T.Matrix4());
    group.add(mesh); group.visible = false; this.root.add(group);
    const dark = new T.Mesh(this.round ||= new T.CircleGeometry(.42, 24).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: 0, transparent: true, opacity: .2, depthWrite: false, side: T.DoubleSide })); dark.visible = false; this.root.add(dark);
    const one = { id: w.id, name: w.name, pack: p, group, dark, bones, mesh, hips: p.bones.indexOf('Bip01'), head: p.bones.indexOf('Bip01 Head'), move: p.hashes[p.bones.indexOf('B_MoveControl_01')] };
    // the pose in numbers: turn 4, place 3, size 3 for each bone; two of them, to go from one animation into the next
    one.now = new Float32Array(bones.length * 10); one.before = new Float32Array(bones.length * 10);
    this.people.set(w.id, one); this.draw();
  }
  // things and surroundings: a shape for each piece, with its picture or its colour
  async pieces(p, all, to) {
    const T = StageKit.T, l = p.l, looks = new Map(), pics = new Map(), cut = (a, x, k, from = x.v) => new T.BufferAttribute(a.subarray(from * k, (from + x.n) * k), k, a instanceof Uint16Array);
    const pic = (n) => { if (!pics.has(n)) pics.set(n, StageKit.picture(p, n, true).then(t => (this.pics.push(t), t))); return pics.get(n); };
    const look = async (x) => {
      const m = new T.MeshLambertMaterial({ vertexColors: x.c !== undefined, side: x.cut || x.clear || x.both || x.kind === 'tree' ? T.DoubleSide : T.FrontSide });
      if (x.map) { m.map = await pic(x.map); m.color.setRGB(...x.tint); } else if (x.c === undefined) m.color.setRGB(...x.colour, T.SRGBColorSpace);
      if (x.cut) { m.alphaTest = .4; m.alphaToCoverage = true; }
      if (x.clear || x.kind === 'water') { m.transparent = true; m.opacity = x.clear ? .3 : .75; m.depthWrite = false; }
      return m;
    };
    for (const x of all) {
      const g = new T.BufferGeometry(), key = [x.map, x.kind, x.cut, x.clear, x.c !== undefined, x.map ? x.tint : x.colour].join();
      g.setAttribute('position', cut(l.P, x, 3)); g.setIndex(new T.BufferAttribute(l.F.subarray(x.f, x.f + x.m), 1)); g.computeVertexNormals();
      if (x.map) g.setAttribute('uv', cut(l.UV, x, 2)); if (x.c !== undefined) g.setAttribute('color', cut(l.C, x, 3, x.c));
      if (!looks.has(key)) looks.set(key, look(x));
      const mesh = new T.Mesh(g, await looks.get(key)); mesh.matrixAutoUpdate = false; mesh.receiveShadow = true; mesh.about = x; to.add(mesh);
    }
    return to;
  }
  async thing(x) {
    const T = StageKit.T, p = await StageKit.pack('/api/stage/thing?' + qs({ file: x.file })), all = (this.shapes ||= new Map());
    if (!all.has(p)) all.set(p, (async () => {
      if (p.pieces) return this.pieces(p, p.pieces, new T.Group());
      const g = this.shape(p); g.computeVertexNormals(); return new T.Group().add(new T.Mesh(g, new T.MeshLambertMaterial({ color: 0x9a8f80, side: T.DoubleSide })));      // (from a server of before 0.6)
    })());
    const one = await all.get(p); if (this.dead || this.things.some(y => y.id === x.id)) return;
    const group = new T.Group().add(...one.clone().children); group.traverse(m => { if (m.isMesh) m.castShadow = true; });     // (the same thing twice: shapes and pictures are shared)
    group.visible = false; this.root.add(group); this.things.push({ id: x.id, group }); this.draw();
  }
  // what stands around the scene: streets, rooms, trees, the ground
  async world(id) {
    const T = StageKit.T, p = await StageKit.pack('/api/stage/world?' + qs({ id })).catch(e => StageKit.pack('/api/stage/land?' + qs({ id })).catch(() => { throw e; }));       // (land: a server from before 0.6)
    if (this.dead || this.landOf !== id) return;
    if (this.ground) { this.root.remove(this.ground); this.ground.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); }); this.ground = null; }
    const all = p.pieces || (p.triangles ? [{ v: 0, n: p.l.P.length / 3, f: 0, m: p.l.F.length, c: 0, kind: 'ground' }] : []); this.floorOf = null; this.steps = null;
    if (!all.length) return;
    const group = await this.pieces(p, all, new T.Group());
    for (const m of group.children) { const x = m.about; m.over = !!x.over; m.solid = x.kind === 'thing' || x.kind === 'ground'; m.soil = x.kind === 'ground'; }
    if (this.dead || this.landOf !== id) return;
    this.ground = group; this.root.add(group); this.applyLand(); this.draw();
  }
  // Every piece of floor, by squares of 2 m: the game keeps people on the floor, whatever height the scene gives them.
  makeSteps() {
    const all = this.steps = new Map();
    for (const m of this.ground?.children || []) {
      if (!m.solid) continue;
      const P = m.geometry.attributes.position.array, F = m.geometry.index.array;
      for (let i = 0; i < F.length; i += 3) {
        const a = F[i] * 3, b = F[i + 1] * 3, c = F[i + 2] * 3, ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2], vx = P[c] - P[a], vy = P[c + 1] - P[a + 1], vz = P[c + 2] - P[a + 2];
        const ny = uz * vx - ux * vz; if (Math.abs(ny) <= .5 * Math.hypot(uy * vz - uz * vy, ny, ux * vy - uy * vx)) continue;       // nobody stands on a wall
        const t = [P[a], P[a + 1], P[a + 2], P[b], P[b + 1], P[b + 2], P[c], P[c + 1], P[c + 2], m.soil];
        const x1 = Math.floor(Math.max(t[0], t[3], t[6]) / 2), z1 = Math.floor(Math.max(t[2], t[5], t[8]) / 2);
        for (let x = Math.floor(Math.min(t[0], t[3], t[6]) / 2); x <= x1; x++) for (let z = Math.floor(Math.min(t[2], t[5], t[8]) / 2); z <= z1; z++) { const k = x * 4096 + z; if (!all.has(k)) all.set(k, []); all.get(k).push(t); }
      }
    }
  }
  // how high the floor nearest to a place is (at most 3 m over or under it), or null. What lies hidden under the ground is no floor.
  floorAt(x, y, z) {
    if (!this.steps) this.makeSteps();
    let soil = -Infinity; const got = [];
    for (const t of this.steps.get(Math.floor(x / 2) * 4096 + Math.floor(z / 2)) || []) {
      const d = (t[5] - t[8]) * (t[0] - t[6]) + (t[6] - t[3]) * (t[2] - t[8]), u = ((t[5] - t[8]) * (x - t[6]) + (t[6] - t[3]) * (z - t[8])) / d, v = ((t[8] - t[2]) * (x - t[6]) + (t[0] - t[6]) * (z - t[8])) / d;
      if (!(u >= -1e-6 && v >= -1e-6 && u + v <= 1 + 1e-6)) continue;
      const h = u * t[1] + v * t[4] + (1 - u - v) * t[7]; got.push(h); if (t[9] && Math.abs(h - y) < 2) soil = Math.max(soil, h);
    }
    let best = null; for (const h of got) if (h >= soil - .02 && Math.abs(h - y) <= 3 && (best === null || Math.abs(h - y) < Math.abs(best - y))) best = h;
    return best;
  }
  settle(one, w, t) {
    if (!this.ground || w.floor && StageKit.curve(w.floor, t) < .5 || w.attached.some(k => k.t <= t && t < k.t + k.d)) return;
    const { p } = this.under(one), y = p.y + (one.went ? one.went.p.y * one.group.scale.x : 0), h = this.floorAt(p.x, y, p.z); if (h !== null) one.group.position.y += h - y;
  }
  // where people are, for the grid that is there when the place is not
  findFloor() {
    const T = StageKit.T, p = this.part; if (!p) return;
    const feet = p.people.filter(w => w.known).map(w => this.placeOf(w.place, Math.max(0, w.moves[0]?.t || 0), new T.Vector3(), new T.Quaternion())).map(x => x.p.clone());
    this.floor.position.y = feet.length ? feet.map(f => f.y).sort((a, b) => a - b)[Math.floor(feet.length / 2)] : 0;
    this.applyLand();
    if (feet.length && !this.framed) {
      this.framed = true;
      const mid = feet.reduce((a, b) => a.add(b), new T.Vector3()).divideScalar(feet.length), wide = Math.max(...feet.map(f => f.distanceTo(mid)), 0);
      this.free.at.set(mid.x, mid.y + 1.1, -mid.z); this.free.far = Math.min(14, 3.2 + wide * 1.8);
    }
  }
  applyLand() { const on = !!this.ground && this.showLand !== false; if (this.ground) this.ground.visible = on; this.floor.visible = !on; this.on.land?.(!!this.ground); this.draw(); }

  // ---- one moment
  show(part, t) { this.want = [part, t]; this.draw(); }
  // the place of somebody or something at a moment
  placeOf(pl, t, p, q) {
    const C = StageKit.curve, { e } = this.tmp, D = Math.PI / 180;
    if (pl.p) p.set(C(pl.p[0], t), C(pl.p[1], t), C(pl.p[2], t)); else if (pl.init) p.fromArray(pl.init.p); else p.set(0, 0, 0);
    if (pl.r) q.setFromEuler(e.set(C(pl.r[0], t) * D, C(pl.r[1], t) * D, C(pl.r[2], t) * D, 'YXZ')); else if (pl.init) q.fromArray(pl.init.q); else q.identity();
    return { p, q };
  }
  // the animation somebody is in at a moment, and the one before it (while it goes over into the next)
  segs(w, t) {
    const l = w.moves; let i = -1;
    for (let k = 0; k < l.length; k++) if (l[k].t <= t) i = k;
    if (i < 0) return l.length ? [l[0], null] : [null, null];
    return [l[i], i && l[i].blend > 0 && t < l[i].t + l[i].blend ? l[i - 1] : null];
  }
  frame(m, c, t) {
    t = Math.max(t, m.t);
    const whole = c.seconds * 30, x = (m.off + (Math.min(t, m.t + m.d) - m.t) * m.speed) * 30;
    if (m.loop && x > whole && whole > 1) return [x % whole, Math.floor(x / whole)];
    return [Math.min(x, whole), 0];
  }
  // the pose of one animation into `out`; returns where the person's own ground is. when: the moment whose place counts
  pose(one, w, m, c, t, out, when = Math.max(t, m.t)) {
    const T = StageKit.T, K = StageKit, p = one.pack, [f, times] = this.frame(m, c, t), n = p.bones.length, { q, q2, v } = this.tmp;
    for (let i = 0; i < n; i++) {
      const h = p.hashes[i], tr = c.of.get(h), wide = i === one.hips ? c.wide.get(h) : null, o = i * 10;
      const R = wide?.R || tr?.R, P = wide?.T || tr?.T, S = tr?.S;
      q.fromArray(p.l.rq, i * 4);
      let sx = p.l.rs[i * 3], sy = p.l.rs[i * 3 + 1], sz = p.l.rs[i * 3 + 2];
      out[o + 4] = p.l.rp[i * 3]; out[o + 5] = p.l.rp[i * 3 + 1]; out[o + 6] = p.l.rp[i * 3 + 2];
      if (P) {
        const [a, b, x] = K.at(P.f, f);
        v.set(P.v[a * 3] + (P.v[b * 3] - P.v[a * 3]) * x, P.v[a * 3 + 1] + (P.v[b * 3 + 1] - P.v[a * 3 + 1]) * x, P.v[a * 3 + 2] + (P.v[b * 3 + 2] - P.v[a * 3 + 2]) * x);
        v.x *= sx; v.y *= sy; v.z *= sz; v.applyQuaternion(q); out[o + 4] += v.x; out[o + 5] += v.y; out[o + 6] += v.z;
      }
      if (R) { const [a, b, x] = K.at(R.f, f); T.Quaternion.slerpFlat(this.f4 ||= [0, 0, 0, 1], 0, R.v, a * 4, R.v, b * 4, x); q2.fromArray(this.f4).normalize(); q.multiply(q2); }
      if (S) { const [a, b, x] = K.at(S.f, f); sx *= S.v[a * 3] + (S.v[b * 3] - S.v[a * 3]) * x; sy *= S.v[a * 3 + 1] + (S.v[b * 3 + 1] - S.v[a * 3 + 1]) * x; sz *= S.v[a * 3 + 2] + (S.v[b * 3 + 2] - S.v[a * 3 + 2]) * x; }
      q.toArray(out, o); out[o + 7] = sx; out[o + 8] = sy; out[o + 9] = sz;
    }
    // the ground: where the scene puts the person now; a clip that is counted from its own start leaves out what it had travelled before
    const g = { p: new T.Vector3(), q: new T.Quaternion() }, size = (w.place.init?.s || 1) * (w.scale || p.tall), mv = c.wide.get(one.move);
    this.placeOf(w.place, when, g.p, g.q); one.went = null;
    if (mv) {
      const spot = (x) => {
        const r = { p: new T.Vector3(), q: new T.Quaternion() };
        if (mv.T) { const [a, b, k] = K.at(mv.T.f, x); r.p.fromArray(mv.T.v, a * 3).lerp(v.fromArray(mv.T.v, b * 3), k); }
        if (mv.R) { const [a, b, k] = K.at(mv.R.f, x); T.Quaternion.slerpFlat(this.f4 ||= [0, 0, 0, 1], 0, mv.R.v, a * 4, mv.R.v, b * 4, k); r.q.fromArray(this.f4).normalize(); }
        return r;
      };
      const then = (r) => { g.p.add(v.copy(r.p).multiplyScalar(size).applyQuaternion(g.q)); g.q.multiply(r.q); };
      if (m.off && m.rel) { const r = spot(m.off * 30); r.q.invert(); r.p.negate().applyQuaternion(r.q); then(r); }
      for (let k = 0; k < Math.min(times, 200); k++) { const r = spot(c.seconds * 30); if (r.p.lengthSq() < .0025 && Math.abs(r.q.w) > .9999) break; then(r); }
      one.went = spot(f);                          // the way covered since: the body's own bones hold it, the ground under them does not
    }
    return new T.Matrix4().compose(g.p, g.q, this.tmp.s.set(size, size, size));
  }
  act(one, w, t) {
    const T = StageKit.T, { m, m2, m3, v, q, q2, s } = this.tmp, B = one.bones;
    const [cur, prev] = this.segs(w, t);
    const c = cur && this.clips?.get(cur.file), cp = prev && this.clips?.get(prev.file);
    if (!c) {
      const g = this.placeOf(w.place, t, v, q), k = (w.place.init?.s || 1) * (w.scale || one.pack.tall);
      one.group.position.copy(g.p); one.group.quaternion.copy(g.q); one.group.scale.setScalar(k); one.went = null; return !cur;
    }
    const G = this.pose(one, w, cur, c, t, one.now), n = B.length, a = one.now, went = one.went;
    if (cp) {
      const k = (t - cur.t) / cur.blend, e = k * k * (3 - 2 * k), G0 = this.pose(one, w, prev, cp, t, one.before, cur.t - .002), b = one.before, h = one.hips * 10;
      if (one.hips >= 0) {               // the hips of the one before, seen from the ground of this one
        let up = one.pack.parents[one.hips]; m3.identity();
        while (up >= 0) { m2.compose(v.fromArray(a, up * 10 + 4), q.fromArray(a, up * 10), s.fromArray(a, up * 10 + 7)); m3.premultiply(m2); up = one.pack.parents[up]; }
        m.compose(v.fromArray(b, h + 4), q.fromArray(b, h), s.fromArray(b, h + 7)); m.premultiply(m3).premultiply(G0).premultiply(m2.copy(G).invert()).premultiply(m2.copy(m3).invert());
        m.decompose(v, q, s); if (v.distanceTo(this.tmp.v2.fromArray(a, h + 4)) < 1) { v.toArray(b, h + 4); q.toArray(b, h); } else b.set(a);
      }
      for (let i = 0; i < n; i++) {
        const o = i * 10; q.fromArray(b, o).slerp(q2.fromArray(a, o), e).toArray(a, o);
        for (let j = 4; j < 10; j++) a[o + j] = b[o + j] + (a[o + j] - b[o + j]) * e;
      }
    }
    this.face(one, w, t, a);
    for (let i = 0; i < n; i++) { const o = i * 10; B[i].quaternion.fromArray(a, o); B[i].position.fromArray(a, o + 4); B[i].scale.fromArray(a, o + 7); }
    G.decompose(one.group.position, one.group.quaternion, one.group.scale); one.went = went;
    return true;
  }
  // the face: only the bones of the face, over whatever the body does
  face(one, w, t, a) {
    const m = w.faces.findLast(x => x.t <= t && t < x.t + x.d), c = m && this.clips?.get(m.file); if (!c) return;
    const p = one.pack, [f] = this.frame(m, c, t), { q, q2, v } = this.tmp, K = StageKit;
    for (let i = 0; i < p.bones.length; i++) {
      if (p.bones[i].startsWith('Bip')) continue;
      const tr = c.of.get(p.hashes[i]), o = i * 10; if (!tr) continue;
      q.fromArray(p.l.rq, i * 4);
      if (tr.T) { const [x, y, k] = K.at(tr.T.f, f); v.fromArray(tr.T.v, x * 3).lerp(this.tmp.v2.fromArray(tr.T.v, y * 3), k).applyQuaternion(q); for (let j = 0; j < 3; j++) a[o + 4 + j] = p.l.rp[i * 3 + j] + v.getComponent(j); }
      if (tr.R) { const [x, y, k] = K.at(tr.R.f, f); StageKit.T.Quaternion.slerpFlat(this.f4 ||= [0, 0, 0, 1], 0, tr.R.v, x * 4, tr.R.v, y * 4, k); q.multiply(q2.fromArray(this.f4).normalize()).toArray(a, o); }
    }
  }
  // how much of somebody or something is to be seen: people fade in and out, things are switched on and off
  much(x, t) { return x.shown?.length ? Math.max(0, Math.min(1, StageKit.curve(x.shown, t))) : 1; }
  fade(group, o) {
    const some = o < .98;
    for (const c of group.children) for (const m of c.isMesh ? [c.material].flat() : []) {
      if (m.transparent !== some) { m.transparent = some; if (m.alphaMap) { m.alphaTest = some ? 0 : .3; m.alphaToCoverage = !some; } m.needsUpdate = true; }
      m.opacity = some ? o : 1;
    }
  }
  sizeOf(pl, t) { return pl.s ? StageKit.curve(pl.s, t) || .001 : pl.init?.s || 1; }
  // a thing in somebody's hand: the group follows the bone
  held(group, a, x, t) {
    const T = StageKit.T, w = this.part.people.find(y => y.ctl === a.to), one = w && this.people.get(w.id); if (!one || !one.group.visible) return false;
    const name = a.bone.toLowerCase(), bone = one.bones.find(b => b.name.toLowerCase() === name) || one.bones.find(b => b.name === STAGE_SOCKETS[name]) || one.bones[one.hips]; if (!bone) return false;
    this.tmp.m.copy(this.root.matrixWorld).invert().multiply(bone.matrixWorld).decompose(group.position, group.quaternion, group.scale); group.scale.setScalar(1);
    const g = this.placeOf(x.place, t, new T.Vector3(), new T.Quaternion());
    if (a.bone && a.rule !== 2 && g.p.length() < 1) { group.position.add(g.p.applyQuaternion(group.quaternion)); group.quaternion.multiply(g.q); }
    return true;
  }
  moment() {
    if (!this.want || !this.data) return;
    const [name, t] = this.want, part = this.data.parts.find(p => p.name === name) || this.data.parts[0]; if (!part) return;
    this.part = part; this.t = t;
    if (this.floorOf !== part.name + !!this.ground) { this.floorOf = part.name + !!this.ground; this.findFloor(); }
    const here = new Map(part.people.map(w => [w.id, w]));
    for (const [id, one] of this.people) { const w = here.get(id), o = w ? this.much(w, t) : 0; one.group.visible = o > .02 && this.act(one, w, t) !== false; if (one.group.visible) this.fade(one.group, o); }
    const d = this.nudge, moved = d && this.people.get(d.id);
    if (moved) {                                   // turned on the spot where they stand, which can be far from where their animation began
      const at = this.under(moved).p, turn = this.tmp.q.setFromAxisAngle(this.tmp.v.set(0, 1, 0), d.turn * Math.PI / 180), g = moved.group;
      g.position.sub(at).applyQuaternion(turn).add(at); g.position.x += d.x; g.position.z += d.z; g.quaternion.premultiply(turn);
    }
    for (const [id, one] of this.people) if (one.group.visible) this.settle(one, here.get(id), t);
    this.root.updateMatrixWorld(true);
    for (const one of this.people.values()) {
      one.dark.visible = one.group.visible && one.hips >= 0 && !this.ground?.visible; if (!one.dark.visible) continue;
      const v = one.bones[one.hips].getWorldPosition(this.tmp.v); one.dark.position.set(v.x, one.group.position.y + .012, -v.z);
    }
    const things = new Map(part.things.map(x => [x.id, x]));
    for (const y of this.things) {
      const x = things.get(y.id); y.group.visible = !!x && this.much(x, t) > .02; if (!y.group.visible) continue;
      const a = x.attached.find(k => k.t <= t && t < k.t + k.d);
      if (a && this.held(y.group, a, x, t)) continue;
      const g = this.placeOf(x.place, t, this.tmp.v, this.tmp.q); y.group.position.copy(g.p); y.group.quaternion.copy(g.q); y.group.scale.setScalar(this.sizeOf(x.place, t));
      if (x.attached.length && !a) y.group.visible = false;             // before it is taken in hand, and after
    }
  }
  shot() { const p = this.part, t = this.t; return p && (p.shots.findLast(s => s.t <= t + 1e-4) || p.shots[0]); }
  aim() {
    const T = StageKit.T, s = this.mode === 'game' && this.shot(), c = s && this.part.cameras[s.cam], cam = this.cam, { v, q } = this.tmp;
    if (c && this.placeCam(c, s, v, q)) {
      const f = new T.Vector3(0, 0, 1).applyQuaternion(q), up = new T.Vector3(0, 1, 0).applyQuaternion(q);
      cam.position.set(v.x, v.y, -v.z); cam.up.set(up.x, up.y, -up.z); cam.fov = s.zoom ? StageKit.curve(s.zoom, this.t) : s.fov; cam.updateProjectionMatrix();
      cam.lookAt(v.x + f.x, v.y + f.y, -(v.z + f.z));
    } else {
      const k = this.free; cam.up.set(0, 1, 0); cam.fov = k.fov; cam.updateProjectionMatrix();
      cam.position.set(k.at.x + Math.sin(k.yaw) * Math.cos(k.pitch) * k.far, k.at.y + Math.sin(k.pitch) * k.far, k.at.z + Math.cos(k.yaw) * Math.cos(k.pitch) * k.far); cam.lookAt(k.at);
    }
    // seen from above: without the roofs and ceilings
    const above = this.mode !== 'game' && cam.position.y > this.floor.position.y + 2.4 && this.free.pitch > .15;
    if (this.ground && this.ground.above !== above) { this.ground.above = above; for (const m of this.ground.children) if (m.over) m.visible = !above; }
  }
  // the place of the game's camera; one that goes along with somebody sits on them (its own place is then counted from there)
  placeCam(c, s, v, q) {
    const a = c.attached?.find(k => k.t <= this.t && this.t < k.t + k.d); this.placeOf(c, this.t, v, q);
    if (!a || v.lengthSq() > 2500) return true;                          // (far from the origin: a place in the world all the same)
    const at = this.seat(a.to, a.bone); if (!at) return false;
    v.applyQuaternion(at.q).add(at.p); q.premultiply(at.q); return true;
  }
  // the place and turn of somebody (or of one of their bones), or of a thing, now; null when they are not there
  seat(ctl, bone, deep = 0) {
    const T = StageKit.T, w = this.part.people.find(y => y.ctl === ctl), one = w && this.people.get(w.id);
    if (w) {
      if (!one || !one.group.visible) return null;
      const name = bone.toLowerCase(), b = bone && one.bones[one.bones.findIndex(b => b.name.toLowerCase() === name)] || one.bones.find(b => b.name === STAGE_SOCKETS[name]);
      if (!b || b.name === 'B_MoveControl_01') return this.under(one);   // the person as a whole: along with the walk
      const p = new T.Vector3(), q = new T.Quaternion(); this.root.updateMatrixWorld(true);
      this.tmp.m.copy(this.root.matrixWorld).invert().multiply(b.matrixWorld).decompose(p, q, this.tmp.s); return { p, q };
    }
    const x = [...this.part.things, ...this.part.carriers || []].find(y => y.ctl === ctl); if (!x) return null;
    const g = this.placeOf(x.place, this.t, new T.Vector3(), new T.Quaternion()), a = deep < 3 && x.attached?.find(k => k.t <= this.t && this.t < k.t + k.d), on = a && this.seat(a.to, a.bone, deep + 1);
    return on ? { p: g.p.applyQuaternion(on.q).add(on.p), q: g.q.premultiply(on.q) } : { p: g.p, q: g.q };
  }
  // what the free look sees, as a view for a camera of the game: place, turn in degrees, how wide, how far away it is sharp
  view() {
    const T = StageKit.T, k = this.free, D = 180 / Math.PI, d = new T.Vector3(Math.sin(k.yaw) * Math.cos(k.pitch), Math.sin(k.pitch), Math.cos(k.yaw) * Math.cos(k.pitch)), p = d.clone().multiplyScalar(k.far).add(k.at), f = d.negate();
    const near = [...this.people.values()].filter(x => x.group.visible && x.head >= 0).map(x => x.bones[x.head].getWorldPosition(new T.Vector3())).map(h => ({ d: h.distanceTo(p), a: h.sub(p).normalize().dot(f) })).filter(x => x.a > .85).sort((a, b) => b.a - a.a)[0];
    const r = (n, m = 1e3) => Math.round(n * m) / m;
    return { p: [r(p.x), r(p.y), r(-p.z)], r: [r(-Math.asin(Math.max(-1, Math.min(1, f.y))) * D, 100), r(Math.atan2(f.x, -f.z) * D, 100), 0], fov: r(k.fov, 10), focus: r(near ? near.d : k.far, 100) };
  }
  // the free look put where such a view is
  goto(x) {
    const T = StageKit.T, k = this.free, R = Math.PI / 180, a = x.r[0] * R, b = x.r[1] * R, f = new T.Vector3(Math.sin(b) * Math.cos(a), -Math.sin(a), -Math.cos(b) * Math.cos(a));
    k.far = Math.max(1, Math.min(12, x.focus || 4)); k.fov = x.fov; k.at.set(x.p[0], x.p[1], -x.p[2]).addScaledVector(f, k.far); k.yaw = Math.atan2(-f.x, -f.z); k.pitch = Math.asin(Math.max(-.99, Math.min(.99, -f.y)));
    this.mode = 'free'; this.on.mode?.('free'); this.draw();
  }
  render() {
    this.moment(); this.aim(); this.root.updateMatrixWorld(true);
    const at = this.sun.target.position, f = new StageKit.T.Vector3(0, 0, -1).applyQuaternion(this.cam.quaternion);       // the light goes along with the look
    at.copy(this.cam.position).addScaledVector(f, 7); at.y = this.floor.position.y; this.sun.position.set(at.x + 9, at.y + 20, at.z + 12);
    this.r.render(this.scene, this.cam);
    if (!this.on.labels || !this.part) return;
    const out = [], w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    for (const [id, one] of this.people) {
      if (!one.group.visible || one.head < 0) continue;
      const v = one.bones[one.head].getWorldPosition(new StageKit.T.Vector3()); v.y += .28; const far = v.distanceTo(this.cam.position); v.project(this.cam);
      if (v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.1) out.push({ id, x: (v.x + 1) / 2 * w, y: Math.max(12, (1 - v.y) / 2 * h), far });
    }
    this.on.labels(out.sort((a, b) => a.far - b.far));
  }
  // ---- looking around: drag turns, wheel nears, right button (or shift) moves
  hands() {
    const c = this.canvas; let last = null;
    const freeNow = () => { if (this.mode !== 'free') this.fromHere(); }, looked = () => { this.draw(); this.on.look?.(); };
    c.addEventListener('contextmenu', e => e.preventDefault());
    const let_go = () => { if (last?.[3] && this.nudge) this.dragged(); last = null; };
    c.addEventListener('pointerdown', e => { const right = e.button === 2; last = [e.clientX, e.clientY, right || e.shiftKey, this.grab && !right ? this.onThem(e) : null]; c.setPointerCapture(e.pointerId); });
    c.addEventListener('pointerup', let_go); c.addEventListener('pointercancel', let_go);
    c.addEventListener('pointermove', e => {
      if (!last) { if (this.grab) c.style.cursor = this.onThem(e) ? 'move' : ''; return; }
      const dx = e.clientX - last[0], dy = e.clientY - last[1]; if (Math.abs(dx) + Math.abs(dy) < 1) return;
      last[0] = e.clientX; last[1] = e.clientY;
      if (last[3]) { this.drag(last[3], dx, dy, e.shiftKey); return; }
      freeNow(); const k = this.free;
      if (last[2]) {
        const s = 2 * k.far * Math.tan(k.fov * Math.PI / 360) / c.clientHeight, T = StageKit.T, r = new T.Vector3(1, 0, 0).applyQuaternion(this.cam.quaternion), u = new T.Vector3(0, 1, 0).applyQuaternion(this.cam.quaternion);
        k.at.addScaledVector(r, -dx * s).addScaledVector(u, dy * s);
      } else { k.yaw -= dx * .008; k.pitch = Math.max(-1.4, Math.min(1.5, k.pitch + dy * .008)); }
      looked();
    });
    c.addEventListener('wheel', e => { e.preventDefault(); freeNow(); this.free.far = Math.max(.4, Math.min(60, this.free.far * Math.exp(e.deltaY * .0012))); looked(); }, { passive: false });
  }
  setMode(m) { if (m === 'free' && this.mode !== 'free') this.free.fov = 40; this.mode = m; this.draw(); }
  // looking around begins where the camera is
  fromHere() {
    const T = StageKit.T, k = this.free, f = new T.Vector3(0, 0, -1).applyQuaternion(this.cam.quaternion), p = this.cam.position;
    const near = [...this.people.values()].filter(x => x.group.visible && x.head >= 0).map(x => x.bones[x.head].getWorldPosition(new T.Vector3())).map(h => ({ d: h.distanceTo(p), a: h.sub(p).normalize().dot(f) })).filter(x => x.a > .8).sort((a, b) => a.d - b.d)[0];
    k.far = Math.max(1, Math.min(12, near ? near.d : 4)); k.at.copy(p).addScaledVector(f, k.far); k.yaw = Math.atan2(-f.x, -f.z); k.pitch = Math.asin(Math.max(-.99, Math.min(.99, -f.y))); k.fov = this.cam.fov;
    this.mode = 'free'; this.on.mode?.('free'); this.draw();
  }
  // Is the pointer on whoever may be dragged? Between the feet and the head, as wide as a body.
  onThem(e) {
    const one = this.people.get(this.grab); if (!one || !one.group.visible || one.head < 0) return null;
    const T = StageKit.T, b = this.canvas.getBoundingClientRect(), to = (v) => { v.project(this.cam); return v.z < 1 ? [(v.x + 1) / 2 * b.width, (1 - v.y) / 2 * b.height] : null; };
    const at = one.bones[Math.max(0, one.hips)].getWorldPosition(new T.Vector3()), foot = to(new T.Vector3(at.x, one.group.position.y, at.z)), head = to(one.bones[one.head].getWorldPosition(new T.Vector3())); if (!foot || !head) return null;
    const x = e.clientX - b.left, y = e.clientY - b.top, dx = head[0] - foot[0], dy = head[1] - foot[1], n = Math.hypot(dx, dy), k = Math.max(0, Math.min(1.1, ((x - foot[0]) * dx + (y - foot[1]) * dy) / (n * n || 1)));
    return Math.hypot(x - foot[0] - dx * k, y - foot[1] - dy * k) < Math.max(18, n * .2) ? { one, far: at.distanceTo(this.cam.position) } : null;
  }
  // Moves them over the ground as the pointer goes (up is away), or turns them. It is only shown here; on.dragged gets it when let go.
  drag(g, dx, dy, turn) {
    const T = StageKit.T, one = g.one, d = this.nudge ||= { id: this.grab, x: 0, z: 0, turn: 0 };
    if (turn) { d.turn += dx * .6; this.draw(); return; }
    const s = 2 * g.far * Math.tan(this.cam.fov * Math.PI / 360) / this.canvas.clientHeight, r = new T.Vector3(1, 0, 0).applyQuaternion(this.cam.quaternion), f = new T.Vector3(0, 0, -1).applyQuaternion(this.cam.quaternion), up = Math.min(3, 1 / Math.max(.05, Math.abs(f.y)));
    r.y = 0; r.normalize(); f.y = 0; f.normalize(); const v = r.multiplyScalar(dx * s).addScaledVector(f, -dy * s * up); d.x += v.x; d.z -= v.z; this.draw();
  }
  // the ground under somebody as it is shown now, in the game's axes: an animation walks its person away from where it began
  under(one) {
    const g = one.group, p = g.position.clone(), q = g.quaternion.clone();
    if (one.went) { p.add(one.went.p.clone().multiplyScalar(g.scale.x).applyQuaternion(q)); p.y = g.position.y; q.multiply(one.went.q); }
    return { p, q };
  }
  // the same, seen from where they stood before the change that is being made: metres ahead and to their left, degrees to their left
  dragged() {
    const T = StageKit.T, d = this.nudge, one = d && this.people.get(d.id); if (!one) return;
    const q = this.under(one).q.premultiply(new T.Quaternion().setFromAxisAngle(new T.Vector3(0, 1, 0), -(d.turn + (this.turned?.id === d.id ? this.turned.turn : 0)) * Math.PI / 180));
    const f = new T.Vector3(0, 0, -1).applyQuaternion(q), l = new T.Vector3(1, 0, 0).applyQuaternion(q); f.y = 0; f.normalize(); l.y = 0; l.normalize();
    this.on.dragged?.({ ahead: d.x * f.x + d.z * f.z, side: d.x * l.x + d.z * l.z, turn: d.turn });
  }
  // Nothing stands between the free look and what it looks at: it goes round until that is so, and nearer when no side is free.
  clear() {
    const T = StageKit.T, k = this.free, all = (this.ground?.visible && this.ground.children.filter(m => m.solid && !(m.over && k.pitch > .15))) || []; if (!all.length) return;
    const ray = new T.Raycaster(), from = new T.Vector3(), way = new T.Vector3(), yaw = k.yaw, far = k.far; this.root.updateMatrixWorld(true);
    const free = () => {
      way.set(-Math.sin(k.yaw) * Math.cos(k.pitch), -Math.sin(k.pitch), -Math.cos(k.yaw) * Math.cos(k.pitch)); from.copy(k.at).addScaledVector(way, -k.far);
      ray.set(from, way); ray.near = 0; ray.far = k.far - .35; return !ray.intersectObjects(all, false).length;
    };
    for (const n of [1, .7, .45]) { k.far = far * n; for (const d of [0, -.45, .4, -.9, -1.4, .9, -1.9, 1.5]) { k.yaw = yaw + d; if (free()) return; } }
    k.yaw = yaw; k.far = far;
  }
  // the whole person from the front, a little from the side (who they talk to stands before them)
  look(id, wide) {
    const one = this.people.get(id); if (!one) return false;
    const k = this.free, T = StageKit.T, foot = one.group.getWorldPosition(new T.Vector3()), d = new T.Vector3(0, 0, -1).applyQuaternion(this.under(one).q); d.z = -d.z;
    this.mode = 'free'; this.on.mode?.('free'); one.bones[Math.max(0, one.head)].getWorldPosition(k.at);
    const high = Math.max(.9, k.at.y - foot.y + .15); k.at.y = foot.y + high / 2; k.far = high * 1.9; k.yaw = Math.atan2(d.x, d.z) + .7; k.pitch = .12; k.fov = 40;
    if (wide) { k.far = high * 2.8; k.pitch = .42; }                    // (room around them, seen from a little above)
    this.clear();
    this.draw(); return true;
  }
}

// The names that can be read: whoever is chosen first, then the nearest; one that would lie over another is left out, and in a crowd
// (more than 14 of them) they stand further apart. l: [{id, x, y, far}], nearest first.
function stageNames(l, name, who) {
  const got = [], gap = l.length > 14 ? 24 : 2;
  for (const x of [...l.filter(x => x.id === who), ...l.filter(x => x.id !== who)]) {
    const w = String(name(x.id)).length * 3.4 + 10;                    // (half as wide as it is drawn)
    if (got.every(y => Math.abs(y.x - x.x) > y.w + w + gap || Math.abs(y.y - x.y) > 20 + gap)) got.push({ ...x, w });
  }
  return got;
}

// ------------------------------------------------------------------ the stage on the page
// id: the cutscene; version: changes whenever its changes do; at: {part, t, t0} the moment; names: {who: label};
// tried: the changes to show instead of the kept ones (something is tried out), or null; who: whose name is marked; grab: who can be
// dragged over the ground (0: nobody). looked: the free look changed; dragged: {ahead, side, turn} more than before
const CutStage = {
  props: { id: String, version: [String, Number], at: Object, names: Object, changed: Boolean, tried: Array, who: Number, grab: { type: Number, default: 0 } },
  emits: ['person', 'looked', 'dragged'],
  setup(p, { emit, expose }) {
    const canvas = ref(null), mode = ref('game'), labels = shallowRef([]), names = ref(lsGet('cdb.stageNames', true)), landOn = ref(lsGet('cdb.stageLand', true)), hasLand = ref(false);
    const plain = ref(false), work = reactive({ done: 0, all: 0 }), err = ref(''), missing = ref([]), ready = ref(false);
    let v = null, no = 0, want = null;       // want: somebody to look at as soon as they are there
    const paint = () => { const s = getComputedStyle(canvas.value.parentElement); v?.colours(s.getPropertyValue('--stage-sky').trim() || '#20242b'); };
    async function load() {
      const my = ++no; if (!v || !p.id) return;
      err.value = ''; missing.value = [];
      try {
        const s = p.tried && !plain.value ? await api('POST', '/api/stage/scene', { id: p.id, changes: p.tried }) : await get('/api/stage/scene?' + qs({ id: p.id, plain: plain.value ? 1 : '' }));
        if (my !== no) return;
        const first = v.data?.id !== s.id; if (first) v.framed = false;
        v.floorOf = null; if (s.problem) err.value = s.problem;
        const go = v.set(s), last = !plain.value && p.tried?.[p.tried.length - 1]; v.turned = last && last.op === 'place' ? { id: last.who.id, turn: last.turn || 0 } : null; here(); ready.value = true; await go;
        if (my === no && want && v?.look(...want)) want = null;
      } catch (e) { if (my === no) err.value = e.message; }
    }
    const here = () => { const a = p.at; if (v && a) v.show(a.part, plain.value ? a.t0 : a.t); };
    onMounted(async () => {
      try { await StageKit.three(); } catch (e) { err.value = 'The 3D part of the page could not be loaded.'; return; }
      if (!canvas.value) return;
      try {
        v = new StageView(canvas.value, { labels: l => { labels.value = stageNames(l, id => p.names?.[id] || 'Somebody', p.who); }, mode: m => { mode.value = m; }, land: x => { hasLand.value = x; },
          look: () => emit('looked'), dragged: x => emit('dragged', x), progress: (a, b) => { work.done = a; work.all = b; }, problem: (_w, m) => { if (!missing.value.includes(m)) missing.value.push(m); } });
      } catch (e) { err.value = 'This browser cannot draw in 3D here (WebGL is switched off).'; return; }
      v.showLand = landOn.value; v.grab = p.grab; canvas.value.stageView = v; paint(); load();
    });
    onBeforeUnmount(() => { no++; clearTimeout(later); v?.close(); v = null; });
    let later = 0;
    watch(() => [p.id, p.version, plain.value, JSON.stringify(p.tried || null)], () => { clearTimeout(later); later = setTimeout(load, p.tried ? 200 : 0); });
    watch(() => p.at, here); watch(() => p.grab, x => { if (v) { v.grab = x; if (!x) canvas.value.style.cursor = ''; } });
    watch(() => S.theme, () => nextTick(paint));
    const setMode = (m) => { mode.value = m; v?.setMode(m); };
    const setNames = (x) => { names.value = x; lsSet('cdb.stageNames', x); };
    const setLand = (x) => { landOn.value = x; lsSet('cdb.stageLand', x); if (v) { v.showLand = x; v.applyLand(); } };
    expose({ look: (id, wide) => { want = v?.look(id, wide) ? null : [id, wide]; }, view: () => v, setMode });
    return { canvas, mode, labels, names, landOn, hasLand, plain, work, err, missing, ready, setMode, setNames, setLand, emit, label: id => p.names?.[id] || 'Somebody', busy: computed(() => work.done < work.all) };
  },
  template: `<div class="stage">
    <div class="stage-box"><canvas ref="canvas" aria-label="A simple 3D picture of the cutscene at the marker"></canvas>
      <template v-if="names"><button v-for="l in labels" :key="l.id" class="stage-name" :class="{on: l.id === who}" title="Choose this person below" :style="{left: l.x + 'px', top: l.y + 'px'}" @click="emit('person', l.id)">{{ label(l.id) }}</button></template>
      <div class="stage-wait" v-if="!err && (!ready || busy)">{{ ready ? 'Loading people and things: ' + work.done + ' of ' + work.all : 'Reading the scene out of the game…' }}</div>
      <div class="stage-wait bad" v-if="err">{{ err }}</div></div>
    <div class="stage-bar row-actions">
      <span class="quick src" role="group" aria-label="What to look through"><button :class="{on: mode === 'game'}" @click="setMode('game')" title="What the player sees">The game’s camera</button><button :class="{on: mode === 'free'}" @click="setMode('free')" title="Drag to turn, wheel to come nearer, right button to move">Look around</button></span>
      <label class="check"><input type="checkbox" :checked="names" @change="setNames($event.target.checked)"> Names</label>
      <label class="check" v-if="hasLand" title="The streets, rooms, trees and ground around the scene, out of your game’s own files"><input type="checkbox" :checked="landOn" @change="setLand($event.target.checked)"> The place</label>
      <label class="check" v-if="changed"><input type="checkbox" v-model="plain"> As the game has it</label>
      <span class="spacer"></span><span class="small faint" v-if="missing.length" :title="missing.join('\\n')">{{ missing.length === 1 ? 'One thing' : missing.length + ' things' }} could not be shown</span></div></div>`,
};

// ------------------------------------------------------------------ another movement for somebody
const ownMotions = ref([]);            // the user's own animations: [{id, name, seconds}]
let ownAsked = null;
const loadOwnMotions = (again) => { if (again) ownAsked = null; return (ownAsked ||= get('/api/stage/own').then(r => { ownMotions.value = r.items; }, e => { ownAsked = null; throw e; })); };
// The game's file names in words: "character/motion/.../cd_seq_phm_std_talk_len20_phm2_ing_003" -> "standing talk, person 2 (middle) 3".
// What a piece means is read off the names and what the movements show; a piece that is not known stays as it is.
const NAME_OUT = new Set('cd seq phm phw nhm nhw pdm pdw ptm ptw pgm pgw lk nor normal noraml basic base adult enc quest cvst'.split(' '));
const NAME_IN = { std: 'standing', standtalk: 'standing talk', idl: 'idle', att: 'attack', walkfast: 'walk fast', runfast: 'run fast', abn: 'hurt', swin: 'swing', dea: 'death', angr: 'angry', liedown: 'lying down', singledialogue: 'talk',
  injuryleg: 'hurt leg', injuryarm: 'hurt arm', drunkpeople: 'drunk people', leantalk: 'leaning talk', hideandseek: 'hide and seek', tobeg: 'begins to beg', '1knee': 'on one knee', surprise: 'surprised', scary: 'scared' };
const NAME_PART = { stt: 'start', start: 'start', st: 'start', ing: 'middle', in: 'middle', end: 'end', en: 'end', sttloop: 'start, loops', sttloo: 'start, loops', endloop: 'end, loops', endloo: 'end, loops', loop: 'loops', loo: 'loops' };
const NAME_WAY = { f: 'forward', b: 'back', l: 'left', r: 'right', fl: 'forward left', fr: 'forward right', bl: 'back left', br: 'back right' };
function motionWords(file) {
  const all = String(file || '').split('/').pop().replace(/\.paa$/, '').split('_'), out = []; let part = '', who = '', no = '', goes = false;
  all.forEach((x, i) => {
    let m;
    if ((m = /^(?:ph|nh|pd|pt|pg|ol)[mwd](\d+)$/.exec(x)) && i) who = 'person ' + Number(m[1]);
    else if (NAME_OUT.has(x) || /^len\d+$/.test(x)) return;
    else if (/^\d+$/.test(x)) { if (i === all.length - 1) no = Number(x) ? ' ' + Number(x) : ''; else if (x.length === 3 && Number(x)) out.push(String(Number(x))); }
    else if (NAME_PART[x] && i > all.length - 4) part = NAME_PART[x];
    else if (goes && NAME_WAY[x]) out.push(NAME_WAY[x]);
    else if ((m = /^turn(\d+)([lr])$/.exec(x))) out.push(`turn ${m[1]}° ${NAME_WAY[m[2]]}`);
    else if ((m = /^act(\d+)$/.exec(x))) out.push('part ' + m[1]);
    else if ((m = /^sit(\d+)$/.exec(x))) out.push('sit');
    else out.push(NAME_IN[x] || x);
    if (/^(move|walk|run|turn|step)/.test(x)) goes = true;
  });
  return (out.join(' ') || all.join(' ')) + (who ? ', ' + who : '') + (part ? ` (${part})` : '') + no;
}
function motionName(file) {
  if (/^own\//.test(file)) { loadOwnMotions().catch(() => { /* said in the panel */ }); return ownMotions.value.find(x => 'own/' + x.id === file)?.name || 'one of your own'; }
  return motionWords(file);
}
const MOTION_WORDS = ['talk', 'sit', 'stand', 'walk', 'lean', 'kneel', 'lie', 'sleep', 'drink', 'eat', 'pray', 'beg', 'afraid', 'hurt', 'fight', 'cough'];
const fileSize = (n) => (n > 1e6 ? (n / 1e6).toFixed(0) + ' MB' : Math.ceil(n / 1e3) + ' KB');

// It is there while it is open. person: who; part: the part the marker is in; t: where in it; edit: the kept change it is about, or null
const CutMove = {
  props: { person: Object, part: Object, t: Number, busy: Boolean, edit: Object },
  emits: ['tried', 'add', 'slot'],
  setup(p, { emit }) {
    const from = ref(CutMove.last || 'game'), q = ref(''), items = ref([]), total = ref(0), next = ref(null), err = ref(''), looking = ref(false), sending = ref(''), fileEl = ref(null);
    const usual = { secs: 3, offset: 0, speed: 1, turn: 0, ahead: 0, side: 0, loop: false }, f = reactive(Object.assign({ file: '', seconds: 0 }, usual));
    const person = computed(() => p.person);
    const round = (n) => Math.round((Number(n) || 0) * 1000) / 1000;
    let no = 0, wait = 0;
    async function search(more) {
      const w = person.value, my = ++no; if (!w || from.value !== 'game') return;
      looking.value = true; err.value = '';
      try {
        const r = await get('/api/stage/motions?' + qs({ q: q.value, key: w.character, like: w.moves?.[0]?.file || '', start: more ? next.value : 0 }));
        if (my !== no) return;
        items.value = more ? items.value.concat(r.items) : r.items; total.value = r.total; next.value = r.next;
      } catch (e) { if (my === no) { err.value = e.message; items.value = []; total.value = 0; next.value = null; } } finally { if (my === no) looking.value = false; }
    }
    watch([q], () => { clearTimeout(wait); wait = setTimeout(() => search(), 250); });
    watch([from, () => person.value?.character], () => { CutMove.last = from.value; if (from.value === 'own') loadOwnMotions().catch(e => { err.value = e.message; }); else search(); }, { immediate: true });
    onBeforeUnmount(() => { clearTimeout(wait); no++; emit('tried', null); });
    function pick(file, seconds) {
      const loop = /loop|idle/.test(file), rest = Math.max(.5, (p.part?.length || 3) - p.t);
      Object.assign(f, usual, { file, seconds, loop, secs: Math.round(Math.min(rest, loop ? Math.max(4, seconds) : seconds) * 10) / 10 });
    }
    const change = computed(() => {
      const w = person.value; if (!f.file || !w || !(f.secs > 0) || !p.part) return null;
      const c = { op: 'move', who: w.ref, part: p.part.name, from: round(p.t), to: round(Math.min(p.part.length, p.t + Number(f.secs))), file: f.file };
      for (const k of ['offset', 'speed', 'turn', 'ahead', 'side']) if (round(f[k]) !== usual[k]) c[k] = round(f[k]);
      if (f.loop) c.loop = true;
      return c;
    });
    const sig = computed(() => JSON.stringify(change.value)), fine = ref(false);
    watch(sig, () => { const c = change.value; emit('tried', c && { c, part: c.part, from: c.from, to: c.to }); });
    const clear = () => { Object.assign(f, usual, { file: '', seconds: 0 }); };
    watch(() => p.edit, c => {                         // a kept one: its settings
      if (!c) { clear(); return; }
      from.value = /^own\//.test(c.file) ? 'own' : 'game';
      Object.assign(f, usual, { file: c.file, seconds: 0, secs: round(c.to - c.from), loop: !!c.loop }); for (const k of ['offset', 'speed', 'turn', 'ahead', 'side']) if (c[k] != null) f[k] = c[k];
      fine.value = ['offset', 'speed', 'turn', 'ahead', 'side'].some(k => f[k] !== usual[k]);
    }, { immediate: true });
    const box = ref(null), place = ref(null); onMounted(() => { emit('slot', place.value); setTimeout(() => box.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 60); });
    // two with the same words: with the number that tells them apart
    const shown = computed(() => { const n = {}; for (const x of items.value) { const t = motionName(x.file); n[t] = (n[t] || 0) + 1; } return items.value.map(x => { const t = motionName(x.file); return Object.assign({ words: n[t] > 1 ? `${t} · ${x.file.split('/').pop().replace(/^cd_/, '')}` : t }, x); }); });
    async function send(list) {
      for (const x of list) {
        sending.value = `Reading ${x.name} (${fileSize(x.size)})…`; err.value = '';
        try {
          const res = await fetch('/api/stage/own/file?' + qs({ name: x.name }), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-CDBanter-Studio': '1' }, body: x });
          const r = await res.json().catch(() => ({})); if (!res.ok) throw new Error(r.error || 'The file could not be read.');
          await loadOwnMotions(true); if (r.items.length) pick('own/' + r.items[0].id, r.items[0].seconds);
        } catch (e) { err.value = `${x.name}: ${e.message}`; }
      }
      sending.value = '';
    }
    function picked(e) { const l = [...e.target.files]; e.target.value = ''; send(l); }
    function dropped(e) { from.value = 'own'; send([...e.dataTransfer.files]); }
    async function drop(x) {
      if (!confirm(`Take “${x.name}” out of your animations? The Studio’s copy is deleted; the file you added it from stays.`)) return;
      try { const r = await api('DELETE', '/api/stage/own?' + qs({ id: x.id })); ownMotions.value = r.items; if (f.file === 'own/' + x.id) clear(); } catch (e) { err.value = e.message; }
    }
    return { box, place, shown, from, q, items, total, next, err, looking, sending, fileEl, f, change, search, pick, clear, picked, dropped, drop, emit, own: ownMotions, words: MOTION_WORDS, name: motionName, fine };
  },
  template: `<div class="mv-box" ref="box" @dragover.prevent @drop.prevent="dropped">
      <div class="row-actions"><span class="quick src" role="group" aria-label="Where the movement comes from"><button :class="{on: from === 'game'}" @click="from = 'game'">From the game</button><button :class="{on: from === 'own'}" @click="from = 'own'">Yours</button></span>
        <template v-if="from === 'game'"><input type="search" v-model="q" placeholder="talk, sit, walk, afraid…" aria-label="Search the game’s movements"><span class="small muted" v-if="!looking">{{ total.toLocaleString('en') }} for this body</span><span class="small muted" v-else>Looking…</span></template>
        <template v-else><button class="btn sm" @click="fileEl.click()" :disabled="!!sending"><Icon name="upload" />Add a file…</button><input ref="fileEl" type="file" multiple accept=".fbx,.glb,.gltf,.bvh,.paa" class="recp-hidden" @change="picked"><span class="small muted">{{ sending || '.fbx, .glb, .bvh or .paa, for example from Mixamo' }}</span></template></div>
      <div class="quick chips" v-if="from === 'game'"><button v-for="w in words" :key="w" :class="{on: q.trim() === w}" @click="q = q.trim() === w ? '' : w">{{ w }}</button></div>
      <div class="note bad" v-if="err">{{ err }}</div>
      <div class="mv-two"><div class="mv-place" ref="place"></div>
      <ul class="mv-list" v-if="from === 'game'"><li v-for="x in shown" :key="x.file"><button :class="{on: f.file === x.file}" @click="pick(x.file, x.seconds)" :title="x.file"><span>{{ x.words }}</span><small>{{ x.seconds }} s</small></button></li>
        <li v-if="next != null"><button class="mv-more" @click="search(true)" :disabled="looking">Show more</button></li><li class="small muted mv-none" v-if="!items.length && !looking && !err">Nothing with these words. Try one of the words above.</li></ul>
      <ul class="mv-list" v-else><li v-for="x in own" :key="x.id"><button :class="{on: f.file === 'own/' + x.id}" @click="pick('own/' + x.id, x.seconds)"><span>{{ x.name }}</span><small>{{ x.seconds }} s</small></button><button class="btn ghost icon sm danger" @click="drop(x)" title="Take it out" :aria-label="'Take out: ' + x.name"><Icon name="trash" /></button></li>
        <li class="small muted mv-none" v-if="!own.length">None yet. Add a file, or drop it here. The people in it can have any size and any names for their bones: the movement is fitted to the body of whoever you choose above.</li></ul></div>
      <template v-if="f.file && person">
        <div class="row-actions mv-set"><span>for</span><input type="number" min="0.2" step="0.5" v-model.number="f.secs" aria-label="For how many seconds"><span>seconds</span><label class="check"><input type="checkbox" v-model="f.loop"> again and again</label>
          <a href="#" class="small" @click.prevent="fine = !fine">{{ fine ? 'Less' : 'Turn, move, speed…' }}</a></div>
        <div class="cut-form" v-if="fine"><label class="field"><span>Turned to their left (°)</span><input type="number" step="15" v-model.number="f.turn"></label><label class="field"><span>Ahead (m)</span><input type="number" step="0.1" v-model.number="f.ahead"></label><label class="field"><span>To their left (m)</span><input type="number" step="0.1" v-model.number="f.side"></label>
          <label class="field"><span>Speed</span><input type="number" min="0.1" max="4" step="0.1" v-model.number="f.speed"></label><label class="field"><span>Begin at (s)</span><input type="number" min="0" step="0.5" v-model.number="f.offset"></label></div>
        <div class="small muted" v-if="edit">Now: {{ name(f.file) }}</div>
        <div class="row-actions"><button class="btn primary" :disabled="busy || !change" @click="emit('add', change)"><Icon name="check" />{{ edit ? 'Save the change' : 'Use it for ' + (person.label === 'You' ? 'the one you play' : person.label) }}</button><button class="btn ghost" v-if="!edit" @click="clear">Not this one</button>
          <span class="hint">It starts at the marker and is shown over and over. Afterwards the person goes on as the game has it.</span></div>
      </template></div>`,
};
