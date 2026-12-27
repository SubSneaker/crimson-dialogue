// The sound program (vgmstream, soundtool.py) as something the user adds: the first-start page's step, Settings, the
// window a play button opens, what is wrong when only the .exe is there, turning green by itself. A studio of its own
// looks for it in an empty temporary folder (--sound-folder); the real program is copied there from tools\vgm.
// Then the Help window: every guide to its end, the dialogue a guide makes, "Show me how", and the news once.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect, Studio } = require('../fixtures');
const { editor, openGuide } = require('../helpers');
const sb = require('../sandbox');

const VGM = path.join(sb.CODE, 'tools', 'vgm');
const EXE = 'vgmstream-cli.exe';
const HERE = fs.existsSync(path.join(VGM, EXE));
const GREEN = /^The sound program works \(vgmstream r\d+\)\.$/;

test.describe('the sound program is added by the user', () => {
  test.skip(!HERE, 'studio\\tools\\vgm has no vgmstream on this PC');
  let st, folder;
  const put = (names) => { fs.mkdirSync(folder, { recursive: true }); for (const f of names) fs.copyFileSync(path.join(VGM, f), path.join(folder, f)); };
  const all = () => fs.readdirSync(VGM).filter((f) => !f.endsWith('.txt'));

  test.beforeAll(async () => {
    const dirs = await sb.makeSandbox();
    folder = path.join(dirs.root, 'vgm');
    const srv = await sb.startServer(dirs, null, { args: ['--sound-folder', folder] });
    st = Object.assign({ base: `http://127.0.0.1:${srv.port}` }, dirs, srv);
  });
  test.afterAll(async () => { if (st) { sb.stopPid(st.pid); sb.removeDir(st.root); } });
  test.beforeEach(async () => { fs.rmSync(folder, { recursive: true, force: true }); });

  // the first-start page without reading a game: its own page and script, with made-up answers about how far it got
  async function firstStart(page) {
    const at = { needed: true };
    const step = (id, title, state) => ({ id, title, state, message: '', expect: '', progress: null, seconds: null });
    await page.route('**/api/setup', (r) => r.fulfill({ json: { needed: at.needed, running: at.needed, needGame: false, gameDir: '', gameHow: '',
      error: '', log: '', mapMissing: false, steps: [step('game', 'Find the game', 'done'), step('lines', 'Read the lines', at.needed ? 'running' : 'done')] } }));
    let opened = 0;
    await page.route(st.base + '/', (r) => {
      if (at.needed || !opened++) return r.fulfill({ path: path.join(sb.CODE, 'web', 'setup.html'), contentType: 'text/html; charset=utf-8' });
      return r.continue();
    });
    await page.goto(st.base + '/');
    opened = 1;                                             // (the next time it is the Studio, once nothing is needed)
    return at;
  }

  test('first start: the step waits for nobody, says what is wrong, turns green and opens the Studio', async ({ page }) => {
    const at = await firstStart(page);
    const card = page.locator('#soundCard');
    await expect(card).toContainText('Meanwhile: the sound program (optional)');
    await expect(card).toContainText('vgmstream-win64.zip');
    await expect(card.locator('.sg-folder')).toHaveText(folder);
    await expect(card.locator('a', { hasText: 'Open the download page' })).toHaveAttribute('href', 'https://github.com/vgmstream/vgmstream/releases/tag/r2168');
    await expect(card).toContainText('listening to the game’s own lines');
    const state = card.locator('.sg-state');
    await expect(state).toContainText('Looking for it');
    // the reading is done: the page stays, with a button, instead of taking the guide away
    at.needed = false;
    await expect(page.locator('#open')).toBeVisible();
    await page.waitForTimeout(2500);
    await expect(card).toBeVisible();
    // the .exe alone does not run
    put([EXE]);
    await expect(state).toHaveText(/files it needs are missing next to it/, { timeout: 15000 });
    // everything: green, and the Studio opens by itself
    put(all());
    await expect(page.locator('nav.tabs')).toBeVisible({ timeout: 25000 });
    await expect(page.locator('.nosound')).toHaveCount(0);
  });

  test('first start: "Not now" goes on without it; "Open the Studio" too', async ({ page }) => {
    const at = await firstStart(page);
    await expect(page.locator('#soundCard')).toBeVisible();
    at.needed = false;
    await page.locator('#open').click();
    await expect(page.locator('nav.tabs')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('.nosound')).toContainText('You cannot listen to the game’s own lines yet');
    await page.unrouteAll();
    const again = await firstStart(page);
    await page.locator('#later').click();
    await expect(page.locator('#soundCard')).toBeHidden();
    again.needed = false;
    await expect(page.locator('nav.tabs')).toBeVisible({ timeout: 15000 });
  });

  test('in the Studio: a play button opens the guide, a folder inside the folder is found, and then it plays', async ({ page }) => {
    const studio = new Studio(page, st);
    await studio.open('Lines');
    const note = page.locator('.nosound'), dlg = page.locator('.sounddlg');
    await note.locator('button', { hasText: 'Show me how' }).click();
    await expect(dlg).toContainText('This needs the sound program');
    await dlg.locator('button', { hasText: 'Later' }).click();
    await expect(dlg).toHaveCount(0);
    // a custom line plays without it
    await page.locator('.filters .quick.src button', { hasText: /^Yours$/ }).click();
    await page.locator('.list .row button.play:enabled').first().click();
    await expect.poll(() => page.evaluate(() => String(player.id || ''))).toMatch(/^rec:/);
    await expect(dlg).toHaveCount(0);
    await page.evaluate(() => stopAll());
    // a game line does not: its button says how to add it
    await page.locator('.filters .quick.src button', { hasText: /^Game$/ }).click();
    const play = page.locator('.list .row button.play').first();
    await expect(play).toHaveAttribute('title', /needs the sound program/);
    await play.click();
    await expect(dlg).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dlg).toHaveCount(0);
    await play.click();
    // "Open the folder" asks the studio (answered here, so no window opens on this PC)
    let asked = 0;
    await page.route('**/api/sound-tool/open-folder', (r) => { asked += 1; r.fulfill({ json: { ok: true } }); });
    await dlg.locator('button', { hasText: 'Open the folder' }).click();
    await expect.poll(() => asked).toBe(1);
    // unpacked into its own folder: found there too
    const inner = path.join(folder, 'vgmstream-win64');
    fs.mkdirSync(inner, { recursive: true });
    for (const f of all()) fs.copyFileSync(path.join(VGM, f), path.join(inner, f));
    await expect(dlg.locator('.sg-state')).toHaveText(GREEN, { timeout: 15000 });
    await dlg.locator('button', { hasText: 'Done' }).click();
    await expect(note).toHaveCount(0);
    await play.click();
    await expect.poll(() => page.evaluate(() => /^\d+$/.test(String(player.id)) && !player.loading), { timeout: 20000 }).toBe(true);
    await page.evaluate(() => stopAll());
    // the refused plays above are what this test is about
    for (let i = page.problems.length - 1; i >= 0; i--) if (/503/.test(page.problems[i])) page.problems.splice(i, 1);
  });

  test('Settings, Listening: the same guide, green once it is there; "Not now" on the notice is kept', async ({ page }) => {
    const studio = new Studio(page, st);
    await studio.open('Lines');
    await page.locator('.nosound button', { hasText: 'Not now' }).click();
    await studio.open('Lines');
    await expect(page.locator('.list .row').first()).toBeVisible();
    await expect(page.locator('.nosound')).toHaveCount(0);
    await studio.tab('Settings');
    const card = page.locator('[data-tour=listening]');
    await expect(card.locator('.sg-steps li')).toHaveCount(3);
    fs.mkdirSync(folder, { recursive: true });
    fs.writeFileSync(path.join(folder, 'vgmstream-win64.zip'), 'PK');
    await expect(card.locator('.sg-state')).toContainText('still packed', { timeout: 15000 });
    put(all());
    await expect(card.locator('.sg-state')).toHaveText(GREEN, { timeout: 15000 });
    await expect(card.locator('.sg-steps')).toHaveCount(0);
  });
});

test.describe('Help', () => {
  const card = (page) => page.locator('.tour-card');

  test('every guide, to its end: each step points at something that is there', async ({ page, studio }) => {
    test.setTimeout(240000);
    await studio.open('Lines');
    const ids = await page.evaluate(() => GUIDE_ORDER);
    expect(ids.length).toBeGreaterThan(6);
    for (const id of ids) {
      await openGuide(page, id);
      const n = await page.evaluate(() => tourSteps().length);
      for (let i = 0; i < n; i++) {
        await expect(card(page).locator('.tour-step')).toContainText(`${i + 1} of ${n}`);
        await page.waitForTimeout(350);
        await expect(card(page), `${id} step ${i + 1}`).not.toContainText('This part shows once');
        // the card does not lie over what it points at (unless that is taller than the window)
        const hidden = await page.evaluate(() => {
          const h = document.querySelector('.tour-hole')?.getBoundingClientRect(), c = document.querySelector('.tour-card').getBoundingClientRect();
          return !!h && Math.min(h.right, c.right) - Math.max(h.left, c.left) > 1 && Math.min(h.bottom, c.bottom) - Math.max(h.top, c.top) > 1;
        });
        expect(hidden, `${id} step ${i + 1}: the card covers it`).toBe(false);
        await card(page).locator('button.primary').click();
      }
      await expect(card(page)).toHaveCount(0);
    }
    // back to the list from inside a guide
    await openGuide(page, 'cutscene');
    await card(page).locator('button', { hasText: 'Other guides' }).click();
    await expect(page.locator('.helphub')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('.helphub')).toHaveCount(0);
  });

  for (const [id, kind, cond] of [['cutscene', 'cutscene_ended', ''], ['scene', 'in_combat', 'duringScenes'], ['answer', 'line_heard', '']]) {
    test(`the guide "${id}" makes the dialogue it is about`, async ({ page, studio }) => {
      await studio.open('Lines');
      await openGuide(page, id);
      const make = card(page).locator('button', { hasText: 'Make this dialogue now' });
      const last = await page.evaluate(() => tourSteps().length - 1);
      for (let i = 0; i < last; i++) { await expect(make).toHaveCount(0); await card(page).locator('button.primary').click(); }
      const before = await page.evaluate(() => S.convs.map((c) => c.id));
      await make.click();
      await expect(card(page)).toHaveCount(0);
      const made = await page.waitForFunction((b) => { const c = S.convs.find((x) => !b.includes(x.id)); return c && c.id; }, before).then((h) => h.jsonValue());
      await studio.expectToast(/^Made “/);
      await expect(editor(page).locator('[data-tour=when] select').first()).toHaveValue(kind);
      expect(studio.convInFile(made).trigger.kind).toBe(kind);
      if (cond) await expect(editor(page).locator('[data-tour=onlyif]')).toContainText('Only during these scenes of the game');
      expect(studio.convInFile(made)).toMatchObject({ chancePercent: 100, repeat: { mode: 'always', cooldownMinutes: 0 } });   // no limits nobody asked for
      // under a start that has a guide of its own: "Show me how"
      await editor(page).locator('[data-tour=when] .guidelink').first().click();
      await expect(card(page).locator('.tour-step')).toContainText('1 of');
      await page.keyboard.press('Escape');
      await expect(card(page)).toHaveCount(0);
    });
  }

  test('after an update the news opens once; someone new gets the tour instead', async ({ page, studio }) => {
    const version = await studio.open('Lines').then(() => page.evaluate(() => NEWS.version));
    const hub = page.locator('.helphub');
    await studio.api('PUT', '/api/settings', { newsSeen: '' });
    await studio.open();
    await expect(hub).toBeVisible({ timeout: 5000 });
    await expect(hub.locator('header')).toContainText('New in ' + version);
    await hub.locator('.hub-news .hub-row').first().click();          // one of them: its guide
    await expect(card(page)).toBeVisible();
    await page.keyboard.press('Escape');
    await expect.poll(async () => (await studio.api('GET', '/api/settings')).settings.newsSeen).toBe(version);
    await studio.open('Lines');
    await expect(page.locator('.list .row').first()).toBeVisible();
    await page.waitForTimeout(1200);
    await expect(hub).toHaveCount(0);
    // the very first start: the tour, and no news after it
    await studio.api('PUT', '/api/settings', { tourSeen: false, newsSeen: '' });
    await studio.open();
    await expect(card(page)).toBeVisible({ timeout: 5000 });
    await expect(hub).toHaveCount(0);
    await card(page).locator('button', { hasText: 'Skip the tour' }).click();
    await expect.poll(async () => (await studio.api('GET', '/api/settings')).settings.newsSeen).toBe(version);
    await studio.open('Lines');
    await page.waitForTimeout(1200);
    await expect(hub).toHaveCount(0);
  });
});
