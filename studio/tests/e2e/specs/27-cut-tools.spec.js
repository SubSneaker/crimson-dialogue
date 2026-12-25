// The Cutscenes tab: where what is made there is kept (the pack), changing something that is kept, and the tools with the 3D picture:
// another place, seen or not, a camera of one's own (experimental; CONTRACT.md 6y and 6z).
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const { useLine } = require('../helpers');
const { humanClick } = require('../pickers');
const NAIRA = 'cd_seq_quest_bloodcoronation_3350_dlc#2';
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };
const pg = (page) => page.locator('.cutpage');
const card = (page, title) => pg(page).locator('section.card').filter({ has: page.locator('h3', { hasText: title }) });
const made = (page) => card(page, 'What you made here').locator('.cut-list li');
const now = (page) => card(page, 'At the marker');
const row = (page, title) => now(page).locator('.cut-do', { has: page.locator('h4', { hasText: title }) });
const kept = (studio, pack = 'my_lines') => { const f = path.join(studio.st.data, 'packs', pack, 'pack.json'); return fs.existsSync(f) ? (JSON.parse(fs.readFileSync(f, 'utf-8')).cutscenes || []).find(x => x.id === NAIRA)?.changes || [] : []; };
async function mark(page, part) { const r = pg(page).locator('.cut-ruler'), b = await r.boundingBox(); await r.click({ position: { x: Math.round(b.width * part), y: 12 } }); }
const loaded = (page) => expect.poll(() => page.evaluate(() => { const v = document.querySelector('.stage canvas')?.stageView; return !!v && !!v.data && v.people.size > 0 && !document.querySelector('.stage-wait'); }), { timeout: 40000 }).toBe(true);
const view = (page, f, a) => page.evaluate(([f, a]) => new Function('v', 'a', 'return ' + f)(document.querySelector('.stage canvas').stageView, a), [f, a]);
async function open(page, studio) {
  await studio.open('Cutscenes');
  const box = pg(page).locator('.cut-find .kp-box input');
  await box.click(); await box.fill('beatrice azerian');
  await humanClick(page, pg(page).locator('.kp-item', { hasText: 'Corpse – 2nd cutscene' }));
  await expect(pg(page).locator('.cut-open h3')).toContainText('2nd cutscene', { timeout: 30000 });
  await expect.poll(() => page.evaluate(() => !!document.querySelector('.stage canvas')?.stageView?.data && !document.querySelector('.stage-wait')), { timeout: 60000 }).toBe(true);    // (while people are read out of the game everything else waits)
}
let errs = [];
test.beforeEach(async ({ studio, page }) => {
  errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.goto(studio.base + '/');
  await page.evaluate(() => localStorage.removeItem('cdb.cutPack'));
  for (const c of (await studio.api('GET', '/api/conversations')).items) if (c.trigger.kind === 'in_cutscene') await studio.api('DELETE', '/api/conversations/' + c.id);
  await studio.api('DELETE', '/api/packs/drama?force=1').catch(() => {});
  await studio.api('DELETE', '/api/cutscenes/scene?pack=my_lines&id=' + encodeURIComponent(NAIRA));
});
test.afterEach(() => { expect(errs).toEqual([]); });

test('the pack is chosen, what is kept is said, and everything can be moved into another pack', async ({ page, studio }) => {
  await open(page, studio);
  const pack = pg(page).locator('#cut-pack');
  await expect(pack).toHaveValue('my_lines');
  await mark(page, .5);
  await row(page, 'More time').locator('button').click();
  await expect(made(page)).toHaveCount(1, { timeout: 30000 });     // (the first change reads a lot out of the game)
  await expect(pg(page).locator('.cut-keep .saved')).toContainText('Saved at');
  await now(page).locator('button', { hasText: 'A thought here' }).click(); await useLine(page, 'hm');
  await expect(made(page)).toHaveCount(2);
  expect(kept(studio)).toHaveLength(1);
  await shot(page, 'tools-made');
  // a new pack: nothing of the cutscene is in it yet, the other one's is said and still counts
  page.answer(d => d.accept('Drama'));
  await pack.selectOption('__new');
  await expect(pack).toHaveValue('drama');
  const other = pg(page).locator('.note', { hasText: 'for this cutscene too' });
  await expect(other).toContainText('“My lines” has 1 change and 1 dialogue');
  await expect(pg(page).locator('.cut-open h3')).toContainText('now 0:26.8');
  await expect(made(page)).toHaveCount(1);                                  // the thought, with the pack it is in
  await expect(made(page).locator('.tag')).toHaveText('My lines');
  await row(page, 'Cut out').locator('button').click();
  await expect(made(page)).toHaveCount(2);
  expect(kept(studio, 'drama').map(c => c.op)).toEqual(['cut']);
  await shot(page, 'tools-two-packs');
  await other.locator('button', { hasText: 'Move them into “Drama”' }).click();
  await expect(other).toHaveCount(0);
  await expect(made(page)).toHaveCount(3);
  expect(kept(studio, 'drama').map(c => c.op).sort()).toEqual(['cut', 'hold']); expect(kept(studio)).toEqual([]);
  expect((await studio.api('GET', '/api/conversations')).items.find(c => c.trigger.kind === 'in_cutscene').pack).toBe('drama');
  await page.reload();
  await expect(pack).toHaveValue('drama', { timeout: 30000 }); await expect(made(page)).toHaveCount(3);
});

test('what is kept is changed again with the pencil, or left as it was', async ({ page, studio }) => {
  await open(page, studio);
  await mark(page, .5);
  await row(page, 'More time').locator('button').click();
  await expect(made(page)).toHaveCount(1);
  const was = kept(studio)[0];
  await mark(page, .1);
  await made(page).first().locator('button[title="Change it"]').click();
  await expect(now(page).locator('.cut-edit')).toContainText('You are changing: 3 seconds more');
  await expect(row(page, 'Your own line')).toHaveCount(0);
  await row(page, 'More time').locator('input').fill('5');
  await row(page, 'More time').locator('button', { hasText: 'Save the change' }).click();
  await expect(made(page)).toHaveCount(1); await expect(made(page).first()).toContainText('5 seconds more');
  expect(kept(studio)).toEqual([Object.assign({}, was, { seconds: 5 })]);
  await expect(now(page).locator('.cut-edit')).toHaveCount(0);
  // a face: its own settings come back; the marker moves where it begins
  await now(page).locator('button', { hasText: 'A face' }).click();
  await now(page).locator('select[aria-label="Which face"]').selectOption('sadness');
  await now(page).locator('input[aria-label="Strength in percent"]').fill('60');
  await now(page).locator('button', { hasText: 'Set the face' }).click();
  await expect(made(page)).toHaveCount(2);
  const face = made(page).filter({ hasText: 'looks sad' });
  await face.locator('button[title="Change it"]').click();
  await expect(now(page).locator('select[aria-label="Which face"]')).toHaveValue('sadness'); await expect(now(page).locator('input[aria-label="Strength in percent"]')).toHaveValue('60');
  await now(page).locator('.cut-edit button', { hasText: 'Leave it as it was' }).click();
  await expect(now(page).locator('.mv-box')).toHaveCount(0); expect(kept(studio)).toHaveLength(2);
  await face.locator('button[title="Change it"]').click();
  await now(page).locator('select[aria-label="Which face"]').selectOption({ index: 0 });
  await mark(page, .3);
  await now(page).locator('button', { hasText: 'Save the change' }).click();
  await expect(made(page).filter({ hasText: 'looks sad' })).toHaveCount(0);
  const f = kept(studio)[1]; expect(f.op).toBe('face'); expect(f.strength).toBe(.6); expect(f.from).toBeLessThan(9);
  // your own line: the pencil opens it, the bin deletes it after a question
  await now(page).locator('button', { hasText: 'A thought here' }).click(); await useLine(page, 'hm');
  const own = made(page).and(page.locator('[data-kind=own]')); await expect(own).toHaveCount(1);
  await face.count(); await own.locator('button[title="Change it"]').click();
  await expect(pg(page).locator('button', { hasText: 'Move it to the marker' })).toBeInViewport();
  page.answer(d => d.accept());
  await own.locator('button.danger').click(); await expect(own).toHaveCount(0);
});

test('somebody stands elsewhere: dragged in the picture, turned, kept, changed again', async ({ page, studio }) => {
  await open(page, studio); await loaded(page); await mark(page, .4);
  const m = row(page, 'Somebody');
  await m.locator('select[aria-label="Who"]').selectOption({ label: 'Nairah' });
  await m.locator('button', { hasText: 'Another place' }).click();
  await expect(m.locator('.mv-place .stage canvas')).toBeInViewport({ timeout: 15000 }); await loaded(page); await page.waitForTimeout(500);
  await expect(m.locator('button', { hasText: 'Put them there' })).toBeDisabled();
  const id = await m.locator('select[aria-label="Who"]').evaluate(e => e._value ?? Number(e.value));
  const spot = () => view(page, 'v.under(v.people.get(v.grab)).p.toArray()');
  // where they are on the screen, then 90 points to the right
  const on = () => view(page, '(() => { const o = v.people.get(v.grab), b = v.canvas.getBoundingClientRect(), p = o.bones[o.hips].getWorldPosition(o.group.position.clone()).project(v.cam); return [b.left + (p.x + 1) / 2 * b.width, b.top + (1 - p.y) / 2 * b.height]; })()');
  const a = await spot(), s = await on();
  await shot(page, 'tools-place-0');
  await page.mouse.move(s[0], s[1]); await page.mouse.down(); await page.mouse.move(s[0] + 45, s[1], { steps: 4 }); await page.mouse.move(s[0] + 90, s[1], { steps: 4 }); await page.mouse.up();
  const b = await spot(); expect(Math.hypot(b[0] - a[0], b[2] - a[2])).toBeGreaterThan(.2);
  await loaded(page); await page.waitForTimeout(900);
  const c = await spot(); expect(Math.hypot(b[0] - c[0], b[2] - c[2])).toBeLessThan(.06);        // the changed cutscene puts them exactly where they were let go
  const s2 = await on(); expect(Math.abs(s2[0] - s[0] - 90)).toBeLessThan(12);
  // turned with Shift
  await page.keyboard.down('Shift'); await page.mouse.move(s2[0], s2[1]); await page.mouse.down(); await page.mouse.move(s2[0] + 60, s2[1], { steps: 5 }); await page.mouse.up(); await page.keyboard.up('Shift');
  const turn = m.locator('.ct-grid label', { hasText: 'Turned' }).locator('input'); await expect.poll(async () => Number(await turn.inputValue())).toBeGreaterThan(20);
  await loaded(page); await page.waitForTimeout(900); await shot(page, 'tools-place');
  const d = await spot(); expect(Math.hypot(b[0] - d[0], b[2] - d[2])).toBeLessThan(.06);
  await m.locator('button', { hasText: 'Watch it' }).click(); await page.waitForTimeout(600);
  await m.locator('button', { hasText: 'Put them there' }).click();
  await expect(made(page)).toHaveCount(1); await expect(made(page).first()).toContainText(/Nairah stands .* m .*turned \d+° to the left/);
  const k = kept(studio)[0]; expect(k.op).toBe('place'); expect(k.who.id).toBe(id); expect(Math.hypot(k.ahead || 0, k.side || 0)).toBeGreaterThan(.2);
  await expect(pg(page).locator('.cut-row .c-face.c-mine')).toHaveText('another place');
  await pg(page).locator('.cut-row .c-face.c-mine').click();                      // the block on the time line is a way to change it too
  await expect(now(page).locator('.cut-edit')).toBeVisible(); expect(Number(await turn.inputValue())).toBeCloseTo(k.turn, 1);
  await turn.fill('0'); await now(page).locator('button', { hasText: 'Save the change' }).click();
  await expect(made(page).first()).not.toContainText('turned'); expect(kept(studio)).toHaveLength(1);
});

test('somebody is not seen for a while; and the picture shows it', async ({ page, studio }) => {
  await open(page, studio); await loaded(page); await mark(page, .3);
  const m = row(page, 'Somebody');
  await m.locator('select[aria-label="Who"]').selectOption({ label: 'Nairah' });
  await m.locator('button', { hasText: 'Seen or not' }).click();
  await m.locator('button', { hasText: 'Not there' }).click(); await loaded(page);
  await m.locator('.cs-span button', { hasText: 'All of it' }).click();
  await page.waitForTimeout(500); await shot(page, 'tools-show');
  await m.locator('button', { hasText: 'Use it for Nairah' }).click();
  await expect(made(page).first()).toContainText('Nairah is not there from 0:00.0');
  expect(kept(studio)[0]).toMatchObject({ op: 'show', opacity: 0, from: 0 });
  await mark(page, .5); await loaded(page);
  await expect.poll(() => view(page, '[...v.people.values()].filter(x => x.group.visible).length')).toBeLessThan(2);
});

test('a camera of your own: what is seen while looking around, gliding to a second view, watched and kept', async ({ page, studio }) => {
  await open(page, studio); await loaded(page); await mark(page, .5);
  const m = row(page, 'The camera');
  await m.locator('button', { hasText: 'A view of your own' }).click();
  await expect(m.locator('.mv-place .stage canvas')).toBeInViewport({ timeout: 15000 }); await loaded(page);
  await expect(m.locator('button', { hasText: 'Use this camera' })).toBeEnabled({ timeout: 10000 });
  await expect(pg(page).locator('.stage-bar button.on')).toHaveText('Look around');
  const box = await m.locator('.stage canvas').boundingBox(), x = box.x + box.width * .15, y = box.y + box.height * .5;
  const drag = async (dx, dy) => { await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + dx, y + dy, { steps: 6 }); await page.mouse.up(); };
  await drag(60, 20); await page.mouse.wheel(0, 300);
  await m.locator('input[type=range]').fill('55');
  const first = await view(page, 'v.view()'); expect(first.fov).toBe(55);
  await shot(page, 'tools-camera-first');
  await m.locator('label', { hasText: 'glides' }).locator('input').check();
  await expect(m.locator('button.on', { hasText: 'Last view' })).toHaveCount(1); await page.waitForTimeout(300);
  await drag(-120, 0); const last = await view(page, 'v.view()'); expect(last.p).not.toEqual(first.p);
  await m.locator('button', { hasText: 'First view' }).click(); await page.waitForTimeout(300);
  const back = await view(page, 'v.view()'); for (const i of [0, 1, 2]) { expect(back.p[i]).toBeCloseTo(first.p[i], 1); expect(back.r[i]).toBeCloseTo(first.r[i], 0); }
  await m.locator('button', { hasText: 'Watch it' }).click(); await loaded(page);
  await expect(pg(page).locator('.stage-bar button.on')).toHaveText('The game’s camera');
  await expect.poll(() => view(page, 'v.shot() && Math.round(v.cam.fov)'), { timeout: 10000 }).toBe(55);
  await shot(page, 'tools-camera-watch');
  await m.locator('button', { hasText: 'Use this camera' }).click();
  await expect(made(page).first()).toContainText(/A camera of your own from .*, gliding/);
  const k = kept(studio)[0]; expect(k.op).toBe('camera'); for (const i of [0, 1, 2]) { expect(k.view.p[i]).toBeCloseTo(first.p[i], 1); expect(k.end.p[i]).toBeCloseTo(last.p[i], 1); }
  // the game's camera in the picture now is that one: the same place and the same way
  await mark(page, .5); await loaded(page); await page.waitForTimeout(400);
  const cam = await view(page, '(() => { v.moment(); v.aim(); return [v.cam.position.x, v.cam.position.y, -v.cam.position.z]; })()'), near = Math.min(...[k.view.p, k.end.p].map(p => Math.hypot(p[0] - cam[0], p[1] - cam[1], p[2] - cam[2])));
  expect(near).toBeLessThan(6);
  await made(page).first().locator('button[title="Change it"]').click(); await expect(m.locator('button', { hasText: 'Last view' })).toBeVisible();
  await m.locator('label', { hasText: 'glides' }).locator('input').uncheck();
  await m.locator('button', { hasText: 'Save the change' }).click();
  await expect(made(page).first()).not.toContainText('gliding'); expect(kept(studio)[0].end).toBeUndefined();
});
