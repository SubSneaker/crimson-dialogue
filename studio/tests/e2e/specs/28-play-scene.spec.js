// "Play it in the game" on the Cutscenes tab (experimental; CONTRACT.md 6za): the running game is asked for the open cutscene as a
// test. The game is a stand-in (plugin.js): the request lands in the sandbox's bridge folder, and how the test goes is written here.
// The saves that are copied first are a stand-in folder too.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const plugin = require('../plugin');
const { humanClick } = require('../pickers');

const NAIRA = 'cd_seq_quest_bloodcoronation_3350_dlc#2';
const pg = (page) => page.locator('.cutpage');
const panel = (page) => pg(page).locator('.cut-game');
const button = (page) => panel(page).locator('button.primary');
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };
const request = (st) => JSON.parse(fs.readFileSync(path.join(st.bridge, 'request.json'), 'utf-8'));

async function open(page, studio) {
  await studio.open('Cutscenes');
  const box = pg(page).locator('.cut-find .kp-box input');
  await box.click();
  await box.fill('beatrice azerian');
  await humanClick(page, pg(page).locator('.kp-item', { hasText: 'Corpse – 2nd cutscene' }));
  await expect(pg(page).locator('.cut-open h3')).toContainText('2nd cutscene', { timeout: 30000 });
}
const press = (page) => pg(page).locator('.cut-bar button', { hasText: 'Play it in the game…' }).click();

test.describe('a cutscene played in the game as a test', () => {
  let game;
  test.beforeEach(async ({ page, st }) => {
    fs.writeFileSync(path.join(st.saves, 'slot.save'), 'a save');
    fs.rmSync(path.join(st.bridge, 'request.json'), { force: true });
    await page.addInitScript(() => localStorage.setItem('cdb.stage', 'false'));
  });
  test.afterEach(async ({ st }) => { if (game) game.stop(); game = null; plugin.write(st.bridge, false); });

  test('asked for, watched, played again and over when a save is loaded', async ({ page, studio, st }) => {
    game = plugin.run(st.bridge);
    await open(page, studio);
    await expect(panel(page)).toHaveCount(0);
    await press(page);
    await expect(panel(page)).toContainText('load your save');
    await expect(button(page)).toBeEnabled({ timeout: 15000 });
    await shot(panel(page), 'play-before');
    await button(page).click();
    await expect.poll(() => fs.existsSync(path.join(st.bridge, 'request.json')) && request(st).action).toBe('play_cutscene');
    expect(request(st)).toMatchObject({ cutscene: NAIRA, where: 'own' });
    const first = request(st);
    expect(first.part).not.toBe('');                       // the scene's second cutscene begins at a part of its own
    // the saves were copied, and only copied
    await expect(panel(page)).toContainText('A copy of your saves');
    const root = path.join(st.data, 'saves-before-tests'), copy = fs.readdirSync(root);
    expect(copy.length).toBe(1);
    expect(fs.readFileSync(path.join(root, copy[0], 'slot.save'), 'utf-8')).toBe('a save');
    expect(fs.readdirSync(st.saves)).toEqual(['slot.save']);
    // how it goes
    const now = async (phase, note, held = 0) => { game.stop(); game = plugin.run(st.bridge, { test: { phase, key: NAIRA, part: first.part, startedMs: Date.now(), savesHeldBack: held, note } }); };
    await now('asked', 'asked the game to play it');
    await expect(panel(page).locator('[role=status]')).toContainText('Waiting for the game to begin it', { timeout: 15000 });
    await expect(button(page)).toBeDisabled();
    await now('playing', 'the cutscene plays', 1);
    await expect(panel(page).locator('[role=status]')).toContainText('It plays now', { timeout: 15000 });
    await expect(panel(page).locator('[role=status]')).toContainText('1 save was held back');
    await now('over', 'the scene is over', 2);
    await expect(panel(page).locator('[role=status]')).toContainText('The cutscene is over', { timeout: 15000 });
    await expect(panel(page).locator('[role=status]')).toContainText('2 saves were held back');
    await shot(panel(page), 'play-over');
    // again, where the player stands
    await panel(page).locator('button', { hasText: 'Where I stand' }).click();
    await expect(button(page)).toHaveText('Play it again');
    await button(page).click();
    await expect.poll(() => request(st).where).toBe('here');
    expect(request(st).seq).toBeGreaterThan(first.seq);
    expect(fs.readdirSync(root).length).toBe(1);           // nothing changed since: no second copy
    await panel(page).locator('button', { hasText: 'At its own place' }).click();
    // the page says it anywhere on the tab, also without a cutscene open; ending it by hand asks first
    await page.evaluate(() => localStorage.setItem('cdb.cut', '""'));
    await studio.open('Cutscenes');
    await expect(panel(page).locator('[role=status]')).toContainText('The cutscene is over', { timeout: 15000 });
    page.answer(d => d.dismiss());
    await panel(page).locator('button', { hasText: 'End the test without loading' }).click();
    expect(request(st).action).toBe('play_cutscene');
    page.answer(d => d.accept());
    await panel(page).locator('button', { hasText: 'End the test without loading' }).click();
    await expect.poll(() => request(st).action).toBe('end_cutscene_test');
    game.stop(); game = plugin.run(st.bridge);
    await expect(panel(page)).toHaveCount(0, { timeout: 15000 });
  });

  test('from the part at the marker', async ({ page, studio, st }) => {
    game = plugin.run(st.bridge);
    await studio.open();
    // a cutscene with several parts
    const book = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', '..', '..', 'data', 'scenes.json'), 'utf-8')).scenes;
    let found = null;
    for (const s of book.filter(x => (x.cuts || []).length).slice(0, 60)) {
      const d = await studio.api('GET', '/api/cutscenes/scene?id=' + encodeURIComponent(s.key)).catch(() => null);
      if (d && d.cutscene.parts.length > 1 && d.cutscene.parts.every(p => p.length > .5)) { found = d; break; }
    }
    expect(found).not.toBeNull();
    await page.evaluate((id) => localStorage.setItem('cdb.cut', JSON.stringify(id)), found.id);
    await studio.open('Cutscenes');
    await expect(pg(page).locator('.cut-ruler')).toBeVisible({ timeout: 30000 });
    await press(page);
    await expect(button(page)).toBeEnabled({ timeout: 15000 });
    await expect(panel(page).locator('button', { hasText: 'The part at the marker' })).toHaveCount(0);
    const r = pg(page).locator('.cut-ruler'), b = await r.boundingBox();
    await r.click({ position: { x: Math.round(b.width - 3), y: 12 } });
    await panel(page).locator('button', { hasText: 'The part at the marker' }).click();
    await shot(panel(page), 'play-part');
    await button(page).click();
    await expect.poll(() => fs.existsSync(path.join(st.bridge, 'request.json')) && request(st).part).toBe(found.cutscene.parts[found.cutscene.parts.length - 1].name);
  });

  test('why it cannot be asked for: no game, an older plugin, a game version it does not know', async ({ page, studio, st }) => {
    plugin.write(st.bridge, false);
    await open(page, studio);
    await press(page);
    await expect(panel(page)).toContainText('The game stopped answering', { timeout: 15000 });
    await expect(button(page)).toBeDisabled();
    game = plugin.run(st.bridge, { older: '0.6.0' });
    await expect(panel(page)).toContainText('does not know this yet', { timeout: 15000 });
    await expect(button(page)).toBeDisabled();
    game.stop(); game = plugin.run(st.bridge, { test: null });
    await expect(panel(page)).toContainText('did not find everything it needs', { timeout: 15000 });
    await expect(button(page)).toBeDisabled();
    await panel(page).locator('button[aria-label=Close]').click();
    await expect(panel(page)).toHaveCount(0);
  });
});
