// The sandbox the browser tests run against: a fresh copy of the studio's data in a temporary folder, an empty keys
// folder (so no translation or ElevenLabs key exists and nothing paid can be called), and temporary folders for the
// bridge (the game's side), the mod manager's mods folder and the Original Pack's folder (empty). The studio is started from
// this folder's studio.py on a free port (never 8765), with --no-browser. Nothing outside the temporary folder is
// written: not studio\data, not studio_live, not the game folder, not the mod manager.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const net = require('net');
const http = require('http');
const { spawn, execFileSync } = require('child_process');

const STUDIO = path.resolve(__dirname, '..', '..');
// CDB_E2E_DATA: take the data to copy from another folder (a frozen copy of the program has none of its own)
const DATA = process.env.CDB_E2E_DATA || path.join(STUDIO, 'data');
// CDB_E2E_CODE: run another copy of the studio's program (for example an older version, to compare); the data still comes from studio\data
const CODE = process.env.CDB_E2E_CODE || STUDIO;
// CDB_E2E_RUN: a name for this run, so that several (npx playwright test --shard=1/3 ...) can go side by side
const STATE = path.join(__dirname, '.state', process.env.CDB_E2E_RUN || '', 'sandbox.json');
const PYTHON = fs.existsSync('C:\\Python312\\python.exe') ? 'C:\\Python312\\python.exe' : 'python';
const COPY = ['packs', 'map', 'library.json', 'voice-settings.json', 'recording-options.json', 'catalog.db', 'studio.db', 'settings.json'];
const FORBIDDEN_PORT = 8765;   // the live studio

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

function getJson(port, p) {
  return new Promise((resolve, reject) => {
    const req = http.get({ host: '127.0.0.1', port, path: p, timeout: 5000 }, (res) => {
      let body = '';
      res.on('data', (c) => { body += c; });
      res.on('end', () => { try { resolve({ status: res.statusCode, data: JSON.parse(body) }); } catch (e) { reject(e); } });
    });
    req.on('error', reject);
    req.on('timeout', () => req.destroy(new Error('timeout')));
  });
}

function readJson(f) { return JSON.parse(fs.readFileSync(f, 'utf-8').replace(/^\uFEFF/, '')); }
function writeJson(f, d) { fs.writeFileSync(f, JSON.stringify(d, null, 1), 'utf-8'); }

// the version of the "what is new" window: seen already, or it would lie on top of every test
function newsVersion() {
  const f = path.join(CODE, 'web', 'guides.js');
  return fs.existsSync(f) ? /NEWS = \{\s*version: '([^']+)'/.exec(fs.readFileSync(f, 'utf-8'))[1] : '';
}

async function makeSandbox() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cdbanter-e2e-'));
  const dirs = { root, data: path.join(root, 'data'), keys: path.join(root, 'keys'), bridge: path.join(root, 'bridge'),
    mods: path.join(root, 'mods'), saves: path.join(root, 'saves'), cdbPacks: path.join(root, 'cdbanter-packs') };
  for (const d of Object.values(dirs)) fs.mkdirSync(d, { recursive: true });
  for (const name of COPY) {
    const from = path.join(DATA, name);
    if (fs.existsSync(from)) fs.cpSync(from, path.join(dirs.data, name), { recursive: true });
  }
  // the changes to cutscenes somebody made here are left out: the tests count their own
  for (const id of fs.existsSync(path.join(dirs.data, 'packs')) ? fs.readdirSync(path.join(dirs.data, 'packs')) : []) {
    const pf = path.join(dirs.data, 'packs', id, 'pack.json'), pk = fs.existsSync(pf) ? readJson(pf) : null;
    if (pk && pk.cutscenes) { delete pk.cutscenes; writeJson(pf, pk); }
  }
  // the copy's settings: nothing goes to the game's folder, the Original Pack comes from an empty temporary folder
  const sp = path.join(dirs.data, 'settings.json');
  const s = fs.existsSync(sp) ? readJson(sp) : {};
  Object.assign(s, { autoSaveToGame: false, bridgeDir: dirs.bridge, packsDir: dirs.cdbPacks, tourSeen: true, newsSeen: newsVersion(), authorMode: false });
  writeJson(sp, s);
  const rp = path.join(dirs.data, 'recording-options.json');
  const r = fs.existsSync(rp) ? readJson(rp) : {};
  r.modsDir = dirs.mods;
  writeJson(rp, r);
  return dirs;
}

// The stand-in for ElevenLabs (fake_eleven_server.py) on 127.0.0.1: the sandbox studio makes its takes there, so the real
// service is never reached and nothing is spent. -> {url, pid}
function startFakeEleven(dirs) {
  return new Promise((resolve, reject) => {
    const log = fs.openSync(path.join(dirs.root, 'fake-elevenlabs.log'), 'w');
    const child = spawn(PYTHON, [path.join(__dirname, 'fake_eleven_server.py')], { stdio: ['ignore', 'pipe', log], windowsHide: true });
    let out = '';
    const timer = setTimeout(() => { stopPid(child.pid); reject(new Error('The stand-in for ElevenLabs did not start.')); }, 30000);
    child.stdout.on('data', (c) => {
      out += c;
      const m = /^(http:\/\/127\.0\.0\.1:\d+)/m.exec(out);
      if (m) { clearTimeout(timer); child.stdout.removeAllListeners('data'); child.stdout.resume(); resolve({ url: m[1], pid: child.pid }); }
    });
    child.on('exit', (code) => { clearTimeout(timer); reject(new Error('The stand-in for ElevenLabs stopped: ' + code)); });
  });
}

// opt.args: more words for studio.py's command line
async function startServer(dirs, elevenUrl, opt = {}) {
  let port = await freePort();
  while (port === FORBIDDEN_PORT) port = await freePort();
  const log = fs.openSync(path.join(dirs.root, 'studio.log'), 'w');
  // (a copy of an older studio, CDB_E2E_CODE, may not know the stand-in: it then gets none)
  const knows = fs.readFileSync(path.join(CODE, 'studio.py'), 'utf-8').includes('--elevenlabs-url');
  const extra = (elevenUrl && knows ? ['--elevenlabs-url', elevenUrl] : []).concat(opt.args || []);
  const child = spawn(PYTHON, ['studio.py', '--data', dirs.data, '--keys', dirs.keys, '--port', String(port), '--no-browser'].concat(extra),
    { cwd: CODE, stdio: ['ignore', log, log], windowsHide: true, env: Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', CDB_SAVES_DIR: dirs.saves }) });
  const until = Date.now() + 120000;
  for (;;) {
    if (child.exitCode !== null) throw new Error('The sandbox studio stopped: ' + fs.readFileSync(path.join(dirs.root, 'studio.log'), 'utf-8'));
    try { const r = await getJson(port, '/api/info'); if (r.status === 200) break; } catch (e) { /* not up yet */ }
    if (Date.now() > until) { stopPid(child.pid); throw new Error('The sandbox studio did not start within 2 minutes.'); }
    await new Promise((res) => setTimeout(res, 300));
  }
  return { port, pid: child.pid };
}

function stopPid(pid) {
  try { execFileSync('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore' }); } catch (e) { /* gone already */ }
}

function removeDir(d, tries = 10) {
  for (let i = 0; i < tries; i++) {
    try { fs.rmSync(d, { recursive: true, force: true }); return; } catch (e) { execFileSync(process.execPath, ['-e', 'setTimeout(()=>{},300)']); }
  }
}

function state() { return readJson(STATE); }

module.exports = { CODE, makeSandbox, startServer, startFakeEleven, stopPid, removeDir, state, STATE, STUDIO, getJson, readJson, writeJson };
