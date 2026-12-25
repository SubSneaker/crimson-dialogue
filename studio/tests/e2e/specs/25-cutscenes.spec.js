// The Cutscenes tab (experimental; CONTRACT.md 6x and 6y): one cutscene of the game on a time line, your own lines and
// thoughts during it (dialogues with the start "During a cutscene"), and changes to it, installed as a mod of their own.
// Reads the installed game's own files (never writes there); the mod goes into the sandbox's mods folder.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const plugin = require('../plugin');
const { editor, useLine } = require('../helpers');
const { humanClick } = require('../pickers');

const NAIRA = 'cd_seq_quest_bloodcoronation_3350_dlc#2';
const MOD = 'Crimson Dialogue Cutscenes';
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };
const pg = (page) => page.locator('.cutpage');
const card = (page, title) => pg(page).locator('section.card').filter({ has: page.locator('h3', { hasText: title }) });
const list = (page) => card(page, 'What you made here').locator('.cut-list li:not([data-kind=own])');

// the words of every block are drawn in their block (not pushed out of it by a style of another part of the page)
const wordsShown = (page) => page.evaluate(() => [...document.querySelectorAll('.ctb')].filter(e => e.offsetWidth > 60 && e.textContent.trim()).filter(e => {
  const b = e.getBoundingClientRect();
  return [...e.childNodes].some(n => { if (!n.textContent.trim()) return false; const r = document.createRange(); r.selectNode(n); const x = r.getBoundingClientRect(); return x.top < b.top - 2 || x.bottom > b.bottom + 2; });
}).map(e => e.className + ': ' + e.textContent.trim()));

async function open(page, studio) {
  await studio.open('Cutscenes');
  const box = pg(page).locator('.cut-find .kp-box input');
  await box.click();
  await box.fill('beatrice azerian');
  await humanClick(page, pg(page).locator('.kp-item', { hasText: 'Corpse – 2nd cutscene' }));
  await expect(pg(page).locator('.cut-open h3')).toContainText('2nd cutscene', { timeout: 30000 });
  await expect.poll(() => page.evaluate(() => !!document.querySelector('.stage canvas')?.stageView?.data && !document.querySelector('.stage-wait')), { timeout: 60000 }).toBe(true);    // (while people are read out of the game everything else waits)
}
// the marker set by a click on the ruler, at so much of its width
async function mark(page, part) {
  const r = pg(page).locator('.cut-ruler'), b = await r.boundingBox();
  await r.click({ position: { x: Math.round(b.width * part), y: 12 } });
}
const clock = async (page) => { const [m, s] = (await pg(page).locator('.cut-clock').innerText()).split(':').map(Number); return m * 60 + s; };
const saved = (page) => expect(pg(page).locator('.cut-keep .saved')).not.toHaveText('Saving…', { timeout: 30000 });
const kept = (studio, pack = 'my_lines') => { const f = path.join(studio.st.data, 'packs', pack, 'pack.json'); return fs.existsSync(f) ? Object.fromEntries((JSON.parse(fs.readFileSync(f, 'utf-8')).cutscenes || []).map(x => [x.id, x])) : {}; };

test.describe('the Cutscenes tab', () => {
  test.beforeEach(async ({ studio, page }) => {
    await page.goto(studio.base + '/');
    await studio.api('DELETE', '/api/cutscenes/scene?id=' + encodeURIComponent(NAIRA));
    fs.rmSync(path.join(studio.st.mods, MOD), { recursive: true, force: true });
    for (const c of (await studio.api('GET', '/api/conversations')).items) if (c.trigger.kind === 'in_cutscene') await studio.api('DELETE', '/api/conversations/' + c.id);
  });

  test('a cutscene is found by its words and shown: shots, who says what, faces; it says that it is an experiment', async ({ page, studio }) => {
    await open(page, studio);
    await expect(pg(page)).toContainText('not guaranteed to work');
    await expect(pg(page).locator('.cut-open h3')).toContainText('0:23.8');
    await expect(pg(page).locator('.ctb.c-shot')).toHaveCount(5);
    await expect(pg(page).locator('.ctb.c-shot').first()).toContainText('Waist up');
    for (const t of ['Nairah', 'Damiane']) await expect(pg(page).locator('.cut-lab', { hasText: t })).toHaveCount(1);
    await expect(pg(page).locator('.ctb.c-said', { hasText: 'Be careful.' })).toHaveCount(1);
    await expect(pg(page).locator('.ctb.c-face', { hasText: 'Worried' }).first()).toBeVisible();
    expect(await wordsShown(page)).toEqual([]);
    await pg(page).locator('.ctb.c-said', { hasText: 'Be careful.' }).click();
    await expect(pg(page).locator('.cut-clock')).toHaveText('0:13.1');
    await expect(card(page, 'Nairah')).toContainText('Be careful.');
    await shot(page, 'cut-open');
    await page.reload();                                     // it is still open
    await expect(pg(page).locator('.cut-open h3')).toContainText('2nd cutscene', { timeout: 30000 });
  });

  test('your own line and a thought at the marker: ordinary dialogues, counted from the line before; moved; open in the editor', async ({ page, studio }) => {
    await open(page, studio);
    await mark(page, .7);
    const at = await clock(page);
    await card(page, 'At the marker').locator('button', { hasText: 'Say something here' }).click();
    const said = await useLine(page, 'be careful');
    const own = pg(page).locator('.ctb.c-own');
    await expect(own).toHaveCount(1);
    await expect(own).toContainText(said.slice(0, 10));
    const c1 = (await studio.api('GET', '/api/conversations')).items.find(c => c.trigger.kind === 'in_cutscene');
    expect(c1.trigger.cutscenes).toEqual([NAIRA]);
    expect(c1.trigger.after).toMatch(/^bloodcoronation_3350_dlc_/);
    const line = await page.evaluate((k) => cutLines(cutBook['cd_seq_quest_bloodcoronation_3350_dlc#2'].d).find(l => l.key.toLowerCase() === k).o, c1.trigger.after);
    expect(Math.abs(line + c1.trigger.seconds - at)).toBeLessThan(.06);
    expect(c1.steps[0].thought).toBeUndefined();
    // a little later, then to the marker
    await pg(page).locator('button', { hasText: '+0.5 s' }).click();
    await expect.poll(async () => (await studio.api('GET', '/api/conversations/' + c1.id)).item.trigger.seconds).toBeCloseTo(c1.trigger.seconds + .5, 1);
    await mark(page, .3);
    await card(page, 'At the marker').locator('button', { hasText: 'A thought here' }).click();
    await useLine(page, 'hm');
    await expect(own).toHaveCount(2);
    const c2 = (await studio.api('GET', '/api/conversations')).items.find(c => c.trigger.kind === 'in_cutscene' && c.id !== c1.id);
    expect(c2.steps[0].thought).toBe(true);
    await expect(pg(page).locator('.ctb.c-own.c-thought')).toHaveCount(1);
    await expect(pg(page).locator('.cut-one', { hasText: '2 dialogues' })).toHaveCount(1);
    expect(await wordsShown(page)).toEqual([]);
    await shot(page, 'cut-own');
    await pg(page).locator('button', { hasText: 'Open the dialogue' }).click();
    const when = editor(page).locator('.card[data-tour=when]');
    await expect(when.locator('select').first()).toHaveValue('in_cutscene');
    await expect(when.locator('.cutline select')).toHaveValue(c2.trigger.after, { timeout: 30000 });
    await expect(editor(page).locator('.linethought')).toContainText('Said as a thought');
    await expect(editor(page).locator('.summary')).toContainText(/seconds? after “/);
    await shot(editor(page), 'cut-dialogue');
    await editor(page).locator('button[aria-label="Say it as a thought"]').click();
    await studio.saved();
    expect(studio.convInFile(c2.id).steps[0].thought).toBeUndefined();
    await when.locator('button', { hasText: 'Pick the moment on the time line' }).click();
    await expect(pg(page).locator('.ctb.c-own')).toHaveCount(2);
  });

  test('more time, a cut, a shot, a face, a line left out: kept as a list, undone one by one; your line stays at its picture', async ({ page, studio }) => {
    await open(page, studio);
    await mark(page, .85);
    await card(page, 'At the marker').locator('button', { hasText: 'Say something here' }).click();
    await useLine(page, 'be careful');
    await expect(pg(page).locator('.ctb.c-own')).toHaveCount(1);
    const late = (await studio.api('GET', '/api/conversations')).items.find(c => c.trigger.kind === 'in_cutscene').trigger;
    // three seconds more, before the line it is counted from: nothing to keep; then after it
    await pg(page).locator('.ctb.c-shot').nth(4).click();       // 0:16.3
    await card(page, 'At the marker').locator('button', { hasText: 'Add them here' }).click();
    await expect(list(page)).toHaveCount(1);
    await expect(list(page).first()).toContainText('3 seconds more at 0:16.3');
    await expect(pg(page).locator('.cut-open h3')).toContainText('now 0:26.8');
    await expect(pg(page).locator('.cut-gap.hold')).toHaveCount(1); await expect(pg(page).locator('.c-times .ctb')).toHaveText('+3 seconds');
    const drift = pg(page).locator('.note', { hasText: 'another moment of the picture' });
    await expect(drift).toBeVisible();
    await drift.locator('button', { hasText: 'Keep it at the same picture' }).click();
    await expect(drift).toHaveCount(0);
    await expect.poll(async () => (await studio.api('GET', '/api/conversations')).items.find(c => c.trigger.kind === 'in_cutscene').trigger.seconds).toBeCloseTo(late.seconds + 3, 1);
    // a shot: closer, and another one's picture; one entry in the list
    await pg(page).locator('.ctb.c-shot').nth(1).click();
    await card(page, 'Shot 2').locator('select').first().selectOption('Fov_50_Wide');
    await expect(list(page)).toHaveCount(2);
    await saved(page);
    await card(page, 'Shot 2').locator('select').nth(1).selectOption('1');
    await expect(list(page).filter({ hasText: 'Shot 2: wide and shows the picture of shot 1' })).toHaveCount(1);
    // it can only begin so late: said, and not kept
    await saved(page);
    // a line left out, a face, a cut
    await pg(page).locator('.ctb.c-said', { hasText: 'go rally the others' }).click();
    await pg(page).locator('button', { hasText: 'Leave it out' }).click();
    await expect(list(page).filter({ hasText: 'is left out' })).toHaveCount(1);
    await saved(page);
    const now = card(page, 'At the marker');
    await now.locator('button', { hasText: 'A face' }).click();
    await now.locator('select[aria-label="Which face"]').selectOption('sadness');
    await now.locator('button', { hasText: 'Set the face' }).click();
    await expect(list(page).filter({ hasText: 'looks sad from' })).toHaveCount(1);
    await expect(now.locator('.mv-box')).toHaveCount(0);
    await saved(page);
    await mark(page, .1);
    await now.locator('button', { hasText: 'Cut them out from here' }).click(); await saved(page);
    await expect(list(page).filter({ hasText: '2 seconds cut out at' })).toHaveCount(1); await expect(list(page).last()).toContainText('3 seconds more');           // (in the order they happen)
    await expect(pg(page).locator('.cut-open h3')).toContainText('now 0:24.8');
    await shot(page, 'cut-changes');
    expect(kept(studio)[NAIRA].changes.map(c => c.op)).toEqual(['hold', 'shot', 'line', 'face', 'cut']);
    await saved(page);
    await card(page, 'What you made here').locator('button', { hasText: 'Undo' }).click();
    await expect(list(page)).toHaveCount(4);
    await saved(page);
    await list(page).filter({ hasText: 'is left out' }).locator('button.danger').click();
    await expect(list(page)).toHaveCount(3);
    expect(kept(studio)[NAIRA].changes.map(c => c.op)).toEqual(['hold', 'shot', 'face']);
  });

  test('what does not work is said and not kept', async ({ page, studio }) => {
    await open(page, studio);
    await pg(page).locator('.ctb.c-shot').first().click();
    await card(page, 'Shot 1').locator('button', { hasText: '−0.5 s' }).click(); await saved(page);
    await expect(pg(page).locator('.note.bad')).toContainText('outside the part');
    await pg(page).locator('.ctb.c-shot').nth(1).click();
    for (let i = 0; i < 9 && !(await pg(page).locator('.note.bad', { hasText: 'can only begin between' }).count()); i++) { await card(page, 'Shot 2').locator('button', { hasText: '+0.5 s' }).click(); await saved(page); }
    await expect(pg(page).locator('.note.bad')).toContainText('can only begin between');
    const e = kept(studio)[NAIRA];
    for (const c of e ? e.changes : []) expect(c.start).toBeLessThan(6.25);
  });

  test('into the mod manager\'s folder and out again; not while the game runs; a too old plugin is said', async ({ page, studio, st }) => {
    await open(page, studio);
    await card(page, 'At the marker').locator('button', { hasText: 'Add them here' }).click();
    await expect(list(page)).toHaveCount(1);
    const into = card(page, 'Into the game'), b = into.locator('button.primary');
    await expect(pg(page).locator('.cut-one.on')).toContainText('Not in the game yet');
    if (await into.locator('text=The game is running').count()) { await expect(b).toBeDisabled(); return; }      // (the real game is open on this PC)
    await b.click();
    await expect(into.locator('.note.ok')).toContainText('press Mount', { timeout: 60000 });
    await expect(pg(page).locator('.cut-one.on')).toContainText('In the mod manager');
    const files = path.join(st.mods, MOD, 'files');
    const all = fs.readdirSync(files, { recursive: true }).map(String).filter(f => /\.paseqc?$/.test(f));
    expect(all.length).toBe(2);
    await expect(b).toBeDisabled();
    await expect(card(page, 'What you made here')).toContainText('All of it is in the mod manager’s folder');
    await list(page).first().locator('button.danger').click();
    await expect(list(page)).toHaveCount(0);
    await b.click();
    await expect(into.locator('.note.ok')).toContainText('no cutscene is changed any more', { timeout: 60000 });
    expect(fs.existsSync(path.join(files, all[0]))).toBe(false);
  });

  test('a plugin too old for it is said; so is a thought it would say aloud', async ({ page, studio, st }) => {
    plugin.write(st.bridge, false, { older: '0.6.0' });
    try {
      await studio.open('Cutscenes');
      await expect(pg(page)).toContainText('does not know lines during a cutscene yet', { timeout: 15000 });
      const id = await studio.newDialogue('E2E thought ' + Date.now());
      await editor(page).locator('.card[data-tour=steps] button', { hasText: /^Add a line$/ }).first().click();
      await useLine(page, 'hm');
      await editor(page).locator('button[aria-label="Say it as a thought"]').click();
      await expect(editor(page).locator('.linethought')).toContainText('says it aloud');
      await studio.saved();
      expect(studio.convInFile(id).steps[0].thought).toBe(true);
    } finally { plugin.write(st.bridge, false); }
  });

  test('listening runs the marker along; the keys move it', async ({ page, studio }) => {
    await open(page, studio);
    await pg(page).locator('button', { hasText: 'Listen from the marker' }).click();
    await expect.poll(() => clock(page), { timeout: 8000 }).toBeGreaterThan(.8);
    await pg(page).locator('.cut-bar button', { hasText: 'Stop' }).click();
    const was = await clock(page);
    await page.waitForTimeout(400);
    expect(await clock(page)).toBe(was);
    await pg(page).locator('.cut-ruler').focus();
    await page.keyboard.press('Shift+ArrowRight');
    expect(await clock(page)).toBeCloseTo(was + 1, 0);
  });
});
