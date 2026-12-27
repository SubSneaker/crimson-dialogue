// The Cutscenes tab: one step back and forward again (Ctrl+Z, Ctrl+Shift+Z), taking something out right on the time line (the x, Delete),
// what comes after a cutscene in plain words, and the switch in the Settings that turns all of it off.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const { useLine } = require('../helpers');
const { humanClick } = require('../pickers');
const NAIRA = 'cd_seq_quest_bloodcoronation_3350_dlc#2', MOD = 'Crimson Dialogue Cutscenes';
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };
const pg = (page) => page.locator('.cutpage');
const card = (page, title) => pg(page).locator('section.card').filter({ has: page.locator('h3', { hasText: title }) });
const made = (page) => card(page, 'What you made here').locator('.cut-list li');
const now = (page) => card(page, 'At the marker');
const row = (page, title) => now(page).locator('.cut-do', { has: page.locator('h4', { hasText: title }) });
const kept = (studio) => { const f = path.join(studio.st.data, 'packs', 'my_lines', 'pack.json'); return fs.existsSync(f) ? (JSON.parse(fs.readFileSync(f, 'utf-8')).cutscenes || []).find(x => x.id === NAIRA)?.changes || [] : []; };
const mine = async (studio) => (await studio.api('GET', '/api/conversations')).items.filter(c => c.trigger.kind === 'in_cutscene');
const inGame = (studio, id) => { const f = path.join(studio.st.bridge, 'conversations.json'); return fs.existsSync(f) && JSON.parse(fs.readFileSync(f, 'utf-8')).conversations.some(c => c.id === id); };
const saved = (page) => expect(pg(page).locator('.cut-keep .saved')).not.toHaveText('Saving…', { timeout: 30000 });
async function mark(page, part) { const r = pg(page).locator('.cut-ruler'), b = await r.boundingBox(); await r.click({ position: { x: Math.round(b.width * part), y: 12 } }); }
async function open(page, studio) {
  await studio.open('Cutscenes');
  const box = pg(page).locator('.cut-find .kp-box input');
  await box.click(); await box.fill('beatrice azerian');
  await humanClick(page, pg(page).locator('.kp-item', { hasText: 'Corpse – 2nd cutscene' }));
  await expect(pg(page).locator('.cut-open h3')).toContainText('2nd cutscene', { timeout: 30000 });
  await expect.poll(() => page.evaluate(() => !!document.querySelector('.stage canvas')?.stageView?.data && !document.querySelector('.stage-wait')), { timeout: 60000 }).toBe(true);
}
let errs = [];
test.beforeEach(async ({ studio, page }) => {
  errs = []; page.on('pageerror', e => errs.push(e.message));
  await studio.api('PUT', '/api/settings', { cutscenes: true });
  await page.goto(studio.base + '/');
  await page.evaluate(() => localStorage.removeItem('cdb.cutPack'));
  for (const c of await mine(studio)) await studio.api('DELETE', '/api/conversations/' + c.id);
  await studio.api('DELETE', '/api/cutscenes/scene?pack=my_lines&id=' + encodeURIComponent(NAIRA));
  fs.rmSync(path.join(studio.st.mods, MOD), { recursive: true, force: true });
});
test.afterEach(() => { expect(errs).toEqual([]); });

test('Ctrl+Z takes back the last step and Ctrl+Shift+Z does it again: time, a cut, a line, moving and deleting it', async ({ page, studio }) => {
  await open(page, studio);
  await mark(page, .5);
  await row(page, 'More time').locator('button').click(); await expect(made(page)).toHaveCount(1, { timeout: 30000 }); await saved(page);
  await mark(page, .2);
  await row(page, 'Cut out').locator('button').click(); await expect(made(page)).toHaveCount(2); await saved(page);
  await mark(page, .8);
  await now(page).locator('button', { hasText: 'Say something here' }).click(); await useLine(page, 'be careful'); await expect(made(page)).toHaveCount(3);
  const c0 = (await mine(studio))[0];
  await pg(page).locator('button', { hasText: '+0.5 s' }).click();
  const secs = async () => (await mine(studio))[0]?.trigger.seconds;
  await expect.poll(secs).toBeCloseTo(c0.trigger.seconds + .5, 1);
  await shot(page, 'undo-made');
  const all = kept(studio);
  // back: pressed twice quickly, none is lost
  await page.keyboard.press('Control+z'); await page.keyboard.press('Control+z'); await expect(made(page)).toHaveCount(2); expect(await mine(studio)).toEqual([]);
  await page.keyboard.press('Control+z'); await expect(made(page)).toHaveCount(1); await saved(page); expect(kept(studio).map(c => c.op)).toEqual(['hold']);
  await page.keyboard.press('Control+z'); await expect(made(page)).toHaveCount(0); await saved(page); expect(kept(studio)).toEqual([]);
  await expect(pg(page).locator('button[aria-label="Undo"]')).toBeDisabled();
  await page.keyboard.press('Control+z'); await expect(made(page)).toHaveCount(0);
  // and forward again (also with Ctrl+Y and the button)
  await page.keyboard.press('Control+Shift+Z'); await expect(made(page)).toHaveCount(1); await saved(page);
  await page.keyboard.press('Control+y'); await expect(made(page)).toHaveCount(2); await saved(page); expect(kept(studio)).toEqual(all);
  await pg(page).locator('button[aria-label="Redo"]').click(); await expect(made(page)).toHaveCount(3);
  await saved(page); await page.keyboard.press('Control+Shift+Z'); await expect.poll(secs).toBeCloseTo(c0.trigger.seconds + .5, 1);
  const back = (await mine(studio))[0]; expect(back.id).toBe(c0.id); expect(back.steps).toEqual(c0.steps); expect(back.name).toBe(c0.name);
  await expect(pg(page).locator('button[aria-label="Redo"]')).toBeDisabled();
  // still there after a look at another tab; a new step ends "again"
  await studio.tab('Packs'); await studio.tab('Cutscenes'); await expect(made(page)).toHaveCount(3, { timeout: 30000 });
  await page.keyboard.press('Control+z'); await expect.poll(secs).toBeCloseTo(c0.trigger.seconds, 2);
  await mark(page, .3); await row(page, 'Cut out').locator('button').click(); await expect(made(page)).toHaveCount(4); await saved(page);
  await expect(pg(page).locator('button[aria-label="Redo"]')).toBeDisabled();
  // in a box somebody types in, Ctrl+Z is the box's own
  const n = kept(studio).length; await row(page, 'More time').locator('input').click(); await page.keyboard.press('Control+z'); await page.waitForTimeout(400); expect(kept(studio)).toHaveLength(n);
});

test('something of yours is taken out right on the time line: the x on it, or picked and Delete', async ({ page, studio }) => {
  await open(page, studio);
  const time = pg(page).locator('.c-times'), x = (b) => b.locator('xpath=following-sibling::button[contains(@class,"cut-x")][1]');
  await expect(time).toHaveCount(0);
  await mark(page, .5); await row(page, 'More time').locator('button').click(); await expect(made(page)).toHaveCount(1, { timeout: 30000 }); await saved(page);
  await mark(page, .2); await row(page, 'Cut out').locator('button').click(); await expect(made(page)).toHaveCount(2); await saved(page);
  await expect(time.locator('.ctb')).toHaveText(['+3 seconds', '−2 seconds']);
  // the x comes when it is pointed at
  const hold = time.locator('.ctb', { hasText: '+3' });
  await expect(x(hold)).toHaveCSS('opacity', '0'); await hold.hover(); await expect(x(hold)).toHaveCSS('opacity', '1'); await shot(page, 'undo-x');
  await x(hold).click(); await expect(time.locator('.ctb')).toHaveText(['−2 seconds']); await saved(page); expect(kept(studio).map(c => c.op)).toEqual(['cut']);
  // picked: it can be changed, taken out with the button beside it, or with Delete
  await time.locator('.ctb').click(); await expect(now(page).locator('.cut-edit')).toContainText('You are changing: 2 seconds cut out');
  await expect(now(page).locator('.cut-edit button', { hasText: 'Take it out' })).toBeVisible();
  await page.keyboard.press('Delete'); await expect(time).toHaveCount(0); await expect(now(page).locator('.cut-edit')).toHaveCount(0); await saved(page); expect(kept(studio)).toEqual([]);
  await page.keyboard.press('Control+z'); await expect(time.locator('.ctb')).toHaveText(['−2 seconds']); await saved(page);
  await time.locator('.ctb').click(); await now(page).locator('.cut-edit button', { hasText: 'Take it out' }).click(); await expect(time).toHaveCount(0); await saved(page);
  // a changed shot and a changed line go back to the game's own; one that is the game's own is left alone
  const s2 = pg(page).locator('.ctb.c-shot').nth(1);
  await s2.click(); await page.keyboard.press('Delete'); await page.waitForTimeout(300); expect(kept(studio)).toEqual([]);
  await card(page, 'Shot 2').locator('select').first().selectOption('Fov_50_Wide'); await expect(made(page)).toHaveCount(1); await saved(page);
  await s2.hover(); await x(s2).click(); await expect(made(page)).toHaveCount(0); await saved(page);
  const said = pg(page).locator('.ctb.c-said', { hasText: 'Be careful.' });
  await said.click(); await pg(page).locator('button', { hasText: 'Leave it out' }).click(); await expect(made(page)).toHaveCount(1); await saved(page);
  await said.click(); await page.keyboard.press('Delete'); await expect(made(page)).toHaveCount(0); await saved(page);
  // your own line: no question, and Ctrl+Z brings it back as it was
  await mark(page, .7); await now(page).locator('button', { hasText: 'A thought here' }).click(); await useLine(page, 'hm'); await expect(made(page)).toHaveCount(1);
  const was = (await mine(studio))[0], own = pg(page).locator('.ctb.c-own');
  await own.hover(); await x(own).click(); await expect(own).toHaveCount(0); expect(await mine(studio)).toEqual([]);
  await page.keyboard.press('Control+z'); await expect(own).toHaveCount(1);
  const is = (await mine(studio))[0]; for (const k of ['id', 'name', 'pack', 'trigger', 'steps', 'when', 'chance', 'repeat']) expect(is[k]).toEqual(was[k]);
  // one that also starts elsewhere only leaves this cutscene
  await studio.api('PUT', '/api/conversations/' + is.id, Object.assign({}, is, { extraTriggers: [{ kind: 'combat_start' }] })); await page.reload();
  await expect(own).toHaveCount(1, { timeout: 30000 }); await own.click(); await page.keyboard.press('Delete'); await expect(own).toHaveCount(0);
  expect((await studio.api('GET', '/api/conversations/' + is.id)).item.trigger.kind).toBe('combat_start');
  await page.keyboard.press('Control+z'); await expect(own).toHaveCount(1); expect((await studio.api('GET', '/api/conversations/' + is.id)).item.trigger.kind).toBe('in_cutscene');
  await studio.api('DELETE', '/api/conversations/' + is.id);
});

test('what comes next is said in words, with a warning once it is changed', async ({ page, studio }) => {
  await open(page, studio);
  const c = card(page, 'What comes next'), sel = c.locator('select');
  await c.scrollIntoViewIfNeeded();
  await expect(c).not.toContainText(/PLAY_|SCENE_|Terminate/);
  await expect(c.locator('.cut-chain li')).toHaveCount(5); await expect(c.locator('.cut-chain li.on')).toHaveText(/this cutscene/);
  await expect(c.locator('.cut-chain li').first()).toContainText('you play'); await expect(c.locator('.cut-chain li').nth(1)).toContainText('the 1st cutscene, “');
  const words = await sel.locator('option').allInnerTexts();
  expect(words[0]).toMatch(/^As in the game: 5\. You play/); expect(words.slice(1).every(t => /^(Go back to|Skip to) \d\. /.test(t))).toBe(true);
  await expect(c.locator('.note')).toHaveCount(0); await shot(c, 'next-as-it-is');
  await sel.selectOption({ index: 1 }); await expect(c.locator('.note')).toContainText('never end', { timeout: 30000 }); await saved(page);
  await expect(made(page)).toHaveText(/When this cutscene is over: back to piece 1, you play/); await shot(c, 'next-changed');
  await c.locator('.note button').click(); await expect(made(page)).toHaveCount(0); await expect(c.locator('.note')).toHaveCount(0);
});

test('the Settings switch all of it off: the tab, the lines in the game, the changed cutscenes; and on again', async ({ page, studio }) => {
  await studio.api('PUT', '/api/settings', { autoSaveToGame: true });
  await open(page, studio);
  await mark(page, .5); await row(page, 'More time').locator('button').click(); await expect(made(page)).toHaveCount(1, { timeout: 30000 }); await saved(page);
  await now(page).locator('button', { hasText: 'A thought here' }).click(); await useLine(page, 'hm'); await expect(made(page)).toHaveCount(2);
  const c = (await mine(studio))[0]; await expect.poll(() => inGame(studio, c.id)).toBe(true);
  const running = (await studio.api('GET', '/api/cutscenes')).gameRunning;
  if (!running) await studio.api('POST', '/api/cutscenes/install');
  await studio.open('Settings');
  const set = page.locator('.settings .card', { has: page.locator('h3', { hasText: 'Cutscenes' }) }), sw = set.locator('input[type=checkbox]'), tab = page.locator('nav.tabs button', { hasText: 'Cutscenes' });
  await expect(sw).toBeChecked(); await expect(tab).toHaveCount(1);
  await sw.uncheck(); await expect(tab).toHaveCount(0);
  await expect.poll(() => inGame(studio, c.id)).toBe(false); expect(studio.convInFile(c.id)).toBeTruthy(); expect(kept(studio)).toHaveLength(1);   // kept here
  if (!running) {
    await expect(set.locator('.note')).toContainText('still in the mod manager’s folder'); await shot(set, 'switch-off');
    await set.locator('button', { hasText: 'Take them out' }).click(); await expect(set.locator('.note.ok')).toContainText('Press Mount');
    expect(fs.existsSync(path.join(studio.st.mods, MOD, 'files'))).toBe(false);
  }
  await page.keyboard.press('Alt+7'); await expect(page.locator('.settings')).toBeVisible();
  await page.locator('[data-tour=tour-button]').click(); await expect(page.locator('.helphub')).toBeVisible(); await expect(page.locator('.helphub [data-guide=during]')).toHaveCount(0); await page.keyboard.press('Escape');
  await page.reload(); await expect(tab).toHaveCount(0); await studio.open('Settings'); await expect(sw).not.toBeChecked();
  await sw.check(); await expect(tab).toHaveCount(1); await expect.poll(() => inGame(studio, c.id)).toBe(true);
  await tab.click(); await expect(made(page)).toHaveCount(2, { timeout: 30000 });
  await studio.api('PUT', '/api/settings', { autoSaveToGame: false });
});

test('people and faces are called what the page calls them, not what the game\'s files do', async ({ page, studio }) => {
  const CAMP = 'cd_seq_quest_greymanecamp_0600', del = () => studio.api('DELETE', '/api/cutscenes/scene?pack=my_lines&id=' + CAMP);
  await del(); await studio.open('Cutscenes');
  await page.evaluate(id => openCutscene(id), CAMP);
  await expect(pg(page).locator('.cut-lane.c-faces').first()).toContainText('Worried', { timeout: 30000 });
  expect((await pg(page).locator('.cut-lane.c-faces').allInnerTexts()).join(' ')).not.toMatch(/V1/);
  await mark(page, .42); await row(page, 'More time').locator('button').click();
  const note = card(page, 'What you made here').locator('.note', { hasText: 'goes those steps again' });
  await expect(note).toContainText('Andrew is on the way somewhere', { timeout: 30000 }); await expect(note).not.toContainText('NHM_');
  await del();
});
