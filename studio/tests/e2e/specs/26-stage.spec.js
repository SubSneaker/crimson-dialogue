// The 3D stage of the Cutscenes tab (experimental; CONTRACT.md 6z): the cutscene's people in their own bodies, the things and
// the land around them, seen through the game's cameras or by looking around. Reads the installed game's own files only.
'use strict';
const { test, expect } = require('../fixtures');
const { humanClick } = require('../pickers');
const { waveBvh } = require('../wave-bvh');
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };
const pg = (page) => page.locator('.cutpage');
async function open(page, studio, words, title) {
  await studio.open('Cutscenes');
  const box = pg(page).locator('.cut-find .kp-box input');
  await box.click(); await box.fill(words);
  await humanClick(page, pg(page).locator('.kp-item', title ? { hasText: title } : {}).first());
  await expect(pg(page).locator('.cut-open h3')).toBeVisible({ timeout: 12000 });
}
const loaded = (page) => expect.poll(() => page.evaluate(() => { const v = document.querySelector('.stage canvas')?.stageView; return !!v && !!v.data && v.people.size > 0 && !document.querySelector('.stage-wait'); }), { timeout: 90000 }).toBe(true);
async function mark(page, part) { const r = pg(page).locator('.cut-ruler'), b = await r.boundingBox(); await r.click({ position: { x: Math.round(b.width * part), y: 12 } }); }

test('the stage shows the people of the cutscene through the game’s camera', async ({ page, studio }) => {
  await open(page, studio, 'beatrice azerian', 'Corpse – 2nd cutscene');
  await loaded(page);
  for (const [i, x] of [.1, .3, .5, .75, .95].entries()) { await mark(page, x); await page.waitForTimeout(150); await shot(pg(page).locator('.stage'), 'stage-naira-' + i); }
  await pg(page).locator('.stage-bar button', { hasText: 'Look around' }).click(); await page.waitForTimeout(150);
  await shot(pg(page).locator('.stage'), 'stage-naira-free');
});

const move = (page) => pg(page).locator('.cut-do', { has: page.locator('h4', { hasText: 'Somebody' }) });
const list = (page) => pg(page).locator('.cut-list li:not([data-kind=own])');
// where a bone of somebody is on the stage right now (metres), to see a movement move them
const bones = (page, who) => page.evaluate(w => { const v = document.querySelector('.stage canvas').stageView, x = v.people.get(w); return x?.bones ? x.bones.slice(0, 80).map(b => { b.updateWorldMatrix(true, false); const e = b.matrixWorld.elements; return [e[12], e[13], e[14]].map(n => Math.round(n * 1000) / 1000); }) : null; }, who);

test('the place around the scene is there, the things have their pictures, names never lie over each other, and nothing stands in the way of a look at somebody', async ({ page, studio }) => {
  test.setTimeout(200000);
  await open(page, studio, 'beatrice azerian', 'Corpse – 2nd cutscene');
  await loaded(page); await mark(page, .5); await page.waitForTimeout(150);
  const is = await page.evaluate(() => {
    const v = document.querySelector('.stage canvas').stageView, T = v.ground.children[0].constructor, meshes = v.ground.children.filter(m => m instanceof T), size = v.canvas.getBoundingClientRect();
    const held = v.things.flatMap(x => x.group.children); let hidden = 0, seen = 0;
    for (const w of v.part.people) { const one = v.people.get(w.id); if (!one?.group.visible || !v.look(w.id)) continue; seen++; const k = { ...v.free, at: v.free.at.clone() }; v.clear(); if (Math.abs(k.yaw - v.free.yaw) > 1e-6) hidden++; }
    v.setMode('game'); v.render();
    return { pieces: meshes.length, pictures: meshes.filter(m => m.material.map).length, held: held.length, painted: held.filter(m => m.material.map).length, seen, hidden, wide: size.width, looks: [...v.people.values()].map(x => x.mesh.material.length) };
  });
  expect(is.pieces).toBeGreaterThan(30); expect(is.pictures).toBeGreaterThan(20); expect(is.seen).toBeGreaterThan(0); expect(is.hidden).toBe(0); expect(Math.max(...is.looks)).toBeGreaterThan(5);
  if (is.held) expect(is.painted).toBeGreaterThan(0);
  await expect(page.locator('.stage-name').first()).toBeVisible();
  const at = await page.locator('.stage-name').evaluateAll(l => l.map(x => { const b = x.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }));
  for (const a of at) for (const b of at) if (a !== b) expect(a[0] < b[2] - 1 && b[0] < a[2] - 1 && a[1] < b[3] - 1 && b[1] < a[3] - 1).toBe(false);
  await expect(page.locator('.stage')).not.toContainText('could not be shown');
  await page.getByRole('checkbox', { name: 'The place' }).uncheck();
  expect(await page.evaluate(() => { const v = document.querySelector('.stage canvas').stageView; return [v.ground.visible, v.floor.visible]; })).toEqual([false, true]);
});

test('a movement of the game: tried on the stage, kept, on the time line, taken back', async ({ page, studio }) => {
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await open(page, studio, 'beatrice azerian', 'Corpse – 2nd cutscene');
  await loaded(page); await mark(page, .4);
  const m = move(page);
  await m.locator('select[aria-label="Who"]').selectOption({ label: 'Nairah' });
  await m.locator('button', { hasText: 'A movement' }).click();
  await expect(m.locator('.mv-list li button').first()).toBeVisible({ timeout: 20000 });
  await m.locator('.chips button', { hasText: /^sit$/ }).click();
  await expect(m.locator('.mv-list li').first()).toContainText(/sit/, { timeout: 10000 });
  await m.locator('input[type=search]').fill('qqqq zzzz'); await expect(m.locator('.mv-none')).toContainText('Nothing with these words');
  await m.locator('.chips button', { hasText: /^talk$/ }).click();
  await expect(m.locator('.mv-list li').first()).toContainText(/talk/, { timeout: 10000 });
  const n = await m.locator('.mv-list li button').count();
  if (await m.locator('.mv-more').count()) { await m.locator('.mv-more').click(); await expect.poll(() => m.locator('.mv-list li button').count(), { timeout: 10000 }).toBeGreaterThan(n); }
  await m.locator('.mv-list li button').first().click();
  await expect(m.locator('.mv-list button.on')).toHaveCount(1);
  await expect.poll(() => page.evaluate(() => !!document.querySelector('.stage canvas').stageView.data && !document.querySelector('.stage-wait')), { timeout: 20000 }).toBe(true);
  await expect(m.locator('.mv-place .stage canvas')).toBeInViewport();          // the picture stands beside the list, both in sight
  await expect(m.locator('.mv-list button.on')).toBeInViewport();
  await page.waitForTimeout(900); await shot(page, 'stage-move-tried');
  await expect(list(page)).toHaveCount(0);                                     // nothing is kept yet
  await m.locator('input[aria-label="For how many seconds"]').fill('2');
  await m.locator('a', { hasText: 'Turn, move, speed' }).click();
  await m.locator('.cut-form label', { hasText: 'Turned to their left' }).locator('input').fill('45');
  await m.locator('button', { hasText: 'Use it for Nairah' }).click();
  await expect(list(page)).toHaveCount(1); await expect(list(page).first()).toContainText(/Nairah moves as in “.*talk.*” from/);
  await expect(m.locator('.mv-list')).toHaveCount(0); await expect(pg(page).locator('.stage-home > .stage canvas')).toBeVisible();   // back in its place
  await expect(pg(page).locator('.cut-row .c-face.c-mine')).toHaveCount(1);
  await pg(page).locator('.stage').scrollIntoViewIfNeeded(); await shot(page, 'stage-move-kept');
  const kept = await page.evaluate(async () => (await (await fetch('/api/cutscenes/scene?id=' + encodeURIComponent('cd_seq_quest_bloodcoronation_3350_dlc#2'))).json()).changes);
  expect(kept).toHaveLength(1); expect(kept[0]).toMatchObject({ op: 'move', turn: 45 }); expect(Math.round((kept[0].to - kept[0].from) * 100) / 100).toBe(2);
  await pg(page).locator('button', { hasText: 'Undo' }).first().click(); await expect(list(page)).toHaveCount(0);
  expect(errs).toEqual([]);
});

test('an own animation: added from a file, fitted, used, and kept while it is in use', async ({ page, studio }) => {
  const errs = []; page.on('pageerror', e => errs.push(e.message)); const asked = []; page.answer(d => { asked.push(d.message()); d.accept(); });
  await open(page, studio, 'beatrice azerian', 'Corpse – 2nd cutscene');
  await loaded(page); await mark(page, .4);
  const m = move(page);
  await m.locator('select[aria-label="Who"]').selectOption({ label: 'Nairah' });
  await m.locator('button', { hasText: 'A movement' }).click();
  await m.locator('button', { hasText: 'Yours' }).click(); await expect(m.locator('.mv-none')).toContainText('None yet');
  await m.locator('input[type=file]').setInputFiles({ name: 'broken.fbx', mimeType: 'application/octet-stream', buffer: Buffer.from('not an animation') });
  await expect(m.locator('.note.bad')).toContainText('broken.fbx'); await expect(m.locator('.mv-list li button')).toHaveCount(0);
  await m.locator('input[type=file]').setInputFiles({ name: 'waving.bvh', mimeType: 'application/octet-stream', buffer: waveBvh(2) });
  await expect(m.locator('.mv-list button.on')).toContainText('waving', { timeout: 15000 }); await expect(m.locator('.note.bad')).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => !!document.querySelector('.stage canvas').stageView.data && !document.querySelector('.stage-wait')), { timeout: 20000 }).toBe(true);
  await page.waitForTimeout(1500); await shot(page, 'stage-own-tried');
  await m.locator('button', { hasText: 'Use it for Nairah' }).click();
  await expect(list(page).first()).toContainText('Nairah moves as in “waving”');
  await m.locator('button', { hasText: 'A movement' }).click();
  await m.locator('button[title="Take it out"]').click();                      // still used: refused, with the reason
  await expect(m.locator('.note.bad')).toBeVisible(); await expect(m.locator('.mv-list li')).toHaveCount(1);
  await shot(m, 'stage-own-used');
  await pg(page).locator('button', { hasText: 'Undo' }).first().click(); await expect(list(page)).toHaveCount(0);
  await m.locator('button', { hasText: 'A movement' }).click();                // (a step back closes what was open)
  await m.locator('button[title="Take it out"]').click(); await expect(m.locator('.mv-none')).toContainText('None yet');
  expect(asked).toHaveLength(2); expect(errs).toEqual([]);
});

test('the picture can be hidden, and a name on it chooses the person', async ({ page, studio }) => {
  await open(page, studio, 'beatrice azerian', 'Corpse – 2nd cutscene');
  await loaded(page); await mark(page, .3);
  const names = pg(page).locator('.stage-name'); await expect(names).toHaveCount(2); const t = 'Nairah', n = names.filter({ hasText: t });
  await n.click(); await expect(n).toHaveClass(/on/);
  await expect(move(page).locator('select[aria-label="Who"] option:checked')).toHaveText(t);
  await pg(page).locator('button', { hasText: 'Hide the picture' }).click(); await expect(pg(page).locator('.stage')).toHaveCount(0);
  await page.reload(); await expect(pg(page).locator('.cut-open h3')).toBeVisible({ timeout: 12000 }); await expect(pg(page).locator('.stage')).toHaveCount(0);
  await move(page).locator('button', { hasText: 'A movement' }).click(); await loaded(page);   // choosing a movement shows it all the same
  await expect(move(page).locator('.stage canvas')).toBeVisible(); await move(page).locator('button', { hasText: 'A movement' }).click(); await expect(pg(page).locator('.stage')).toHaveCount(0);
  await pg(page).locator('button', { hasText: 'Show the picture' }).click(); await loaded(page);
});
