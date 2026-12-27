// What every browser test shares. The page runs with Vue's development build (the studio ships the production one,
// which says nothing about mistakes in templates), and a test fails on: any console error, any Vue warning, an uncaught
// exception or rejected promise, the red "Something in the page failed" message, and any answer 500 from the studio.
'use strict';
const fs = require('fs');
const path = require('path');
const base = require('@playwright/test');
const sb = require('./sandbox');

const DEV_VUE = path.join(__dirname, 'node_modules', 'vue', 'dist', 'vue.global.js');
const { expect } = base;

// console messages that are not the page's fault (each with its reason)
const HARMLESS = [
  /Download the Vue Devtools extension/,          // Vue's development build says hello
  /You are running a development build of Vue/,   // idem
  // the browser's own line for every answer that is not 2xx; the answers are checked below instead (a refused save
  // answers 400 with what to fix, which the page shows; a 500 or a missing page file fails the test)
  /^Failed to load resource: the server responded with a status of 4\d\d/,
];

class Studio {
  constructor(page, st) { this.page = page; this.st = st; this.base = st.base; }
  // ------------------------------------------------------------ the sandbox's side
  async api(method, p, body) {
    const r = await this.page.request.fetch(this.base + p, { method, data: body === undefined ? undefined : body,
      headers: { 'X-CDBanter-Studio': '1' }, failOnStatusCode: false });
    const text = await r.text();
    let data; try { data = JSON.parse(text); } catch (e) { data = text; }
    if (!r.ok()) { const err = new Error(`${method} ${p}: ${r.status()} ${data && data.error || text}`); err.status = r.status(); err.data = data; throw err; }
    return data;
  }
  packFile(id) { return sb.readJson(path.join(this.st.data, 'packs', id, 'pack.json')); }
  convInFile(id) {
    for (const p of fs.readdirSync(path.join(this.st.data, 'packs'))) {
      const f = path.join(this.st.data, 'packs', p, 'pack.json');
      if (!fs.existsSync(f)) continue;
      const c = (sb.readJson(f).conversations || []).find(x => x.id === id);
      if (c) return Object.assign({ pack: p }, c);
    }
    return null;
  }
  rotationInFile(id) {
    for (const p of fs.readdirSync(path.join(this.st.data, 'packs'))) {
      const f = path.join(this.st.data, 'packs', p, 'pack.json');
      if (!fs.existsSync(f)) continue;
      const r = (sb.readJson(f).rotations || []).find(x => x.id === id);
      if (r) return Object.assign({ pack: p }, r);
    }
    return null;
  }
  // ------------------------------------------------------------ the page
  async open(tab) {
    await this.page.goto(this.base + '/');
    await expect(this.page.locator('nav.tabs')).toBeVisible();
    await expect(this.page.locator('main.page .loading')).toHaveCount(0, { timeout: 30000 });
    await this.page.waitForFunction(() => typeof S !== 'undefined' && S.info && Array.isArray(S.convs) && S.convVersion, null, { timeout: 30000 });
    if (tab) await this.tab(tab);
  }
  async tab(name) {
    await this.page.locator('nav.tabs button', { hasText: new RegExp('^' + name + '$') }).click();
  }
  // make a dialogue through the page's own "New" button and return its id
  async newDialogue(name) {
    if (!this.page.url().startsWith(this.base)) await this.open();
    await this.tab('Dialogues');
    const before = await this.page.evaluate(() => S.convs.map(c => c.id));
    await this.page.locator('.clist .list-title button', { hasText: 'New' }).click();
    const id = await this.page.waitForFunction((b) => { const c = S.convs.find(x => !b.includes(x.id)); return c && c.id; }, before).then(h => h.jsonValue());
    await expect(this.page.locator('.editor .title input[aria-label="Dialogue name"]')).toHaveValue('New dialogue');
    if (name) {
      await this.page.locator('.editor .title input[aria-label="Dialogue name"]').fill(name);
      await this.saved();
    }
    return id;
  }
  // the editor's "Saved…" mark after the last change (the editor saves 0.6 s after a change)
  async saved(scope) {
    const mark = (scope || this.page).locator('.editor .title .saved').first();
    await expect(mark).toHaveText(/^Saved/, { timeout: 15000 });
    await this.page.waitForFunction(() => !S.dirty, null, { timeout: 15000 });
  }
  toasts() { return this.page.evaluate(() => window.__cdbToasts || []); }
  async expectToast(re, opts) { await expect(this.page.locator('.toasts .toast', { hasText: re }).first()).toBeVisible(opts); }
}

const test = base.test.extend({
  st: [async ({}, use) => { await use(sb.state()); }, { scope: 'worker' }],
  page: async ({ page, st }, use, testInfo) => {
    const problems = [];
    page.on('console', (m) => {
      const t = m.text();
      if (HARMLESS.some(re => re.test(t))) return;
      if (m.type() === 'error') problems.push('console error: ' + t);
      else if (m.type() === 'warning' && /\[Vue warn\]/.test(t)) problems.push('Vue warning: ' + t);
    });
    page.on('pageerror', (e) => problems.push('uncaught: ' + (e.stack || e.message)));
    page.on('response', (r) => {
      if (r.status() >= 500) problems.push(`server ${r.status()}: ${r.request().method()} ${r.url()}`);
      else if (r.status() === 404 && !new URL(r.url()).pathname.startsWith('/api/')) problems.push(`missing file: ${r.url()}`);
    });
    page.on('dialog', (d) => { problems.push('unexpected browser dialog: ' + d.message()); d.dismiss().catch(() => {}); });
    await page.route('**/vendor/vue.js', (route) => route.fulfill({ path: DEV_VUE, contentType: 'application/javascript; charset=utf-8' }));
    // the page itself never asks anything outside this PC (fonts, scripts, services): anything else is refused and fails
    await page.route((url) => !/^(http:\/\/127\.0\.0\.1:|about:|data:|blob:)/.test(url.href), (route) => {
      problems.push('a request outside this PC: ' + route.request().url()); route.abort();
    });
    await page.addInitScript(() => {
      window.__cdbToasts = [];
      const seen = new WeakSet();
      const look = () => document.querySelectorAll('.toasts .toast').forEach((el) => {
        if (seen.has(el)) return; seen.add(el);
        window.__cdbToasts.push({ bad: el.classList.contains('bad'), text: el.textContent.trim(), at: Date.now() });
      });
      new MutationObserver(look).observe(document, { childList: true, subtree: true });
    });
    page.problems = problems;
    // a test that expects a browser dialog (confirm/prompt) answers it with page.answer(...) before the click
    page.answer = (fn) => { page.removeAllListeners('dialog'); page.on('dialog', fn); };
    await use(page);
    const toasts = await page.evaluate(() => window.__cdbToasts || []).catch(() => []);
    for (const t of toasts) if (/Something in the page failed/.test(t.text)) problems.push('page failure message: ' + t.text);
    if (testInfo.status === testInfo.expectedStatus) expect(problems, 'errors seen in the page').toEqual([]);
    else if (problems.length) console.log('Also seen in the page:\n' + problems.join('\n'));
  },
  studio: async ({ page, st }, use) => { await use(new Studio(page, st)); },
});

module.exports = { test, expect, Studio };
