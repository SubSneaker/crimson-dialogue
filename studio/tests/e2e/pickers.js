// Driving the catalogue pickers (quests, missions, knowledge, places, memories, bosses, drawn areas) the way a person
// does: click into the field, type, move the mouse over an entry, press and release the mouse button on it (real input
// events from the browser, not synthetic ones), or use the arrow keys and Enter.
'use strict';
const { expect } = require('@playwright/test');

// press and release the real mouse button in the middle of an element, after moving over it
async function humanClick(page, loc) {
  // the entry in the middle of its list, wholly in sight (not half under the list's count line), as a person would have it
  await loc.evaluate(el => el.scrollIntoView({ block: 'center', inline: 'nearest' }));
  await loc.page().waitForTimeout(80);
  const b = await loc.boundingBox();
  if (!b) throw new Error('not on screen');
  const x = b.x + Math.min(b.width / 2, 120), y = b.y + b.height / 2;
  await page.mouse.move(x - 30, y + 20);
  await page.mouse.move(x, y, { steps: 4 });
  await page.waitForTimeout(60);
  // what is really under the mouse there must be the entry itself (nothing lying over it)
  const hit = await page.evaluate(([px, py]) => { const el = document.elementFromPoint(px, py); return el ? el.closest('.kp-item') !== null : false; }, [x, y]);
  if (!hit) {
    const what = await page.evaluate(([px, py]) => { const el = document.elementFromPoint(px, py); return el ? el.outerHTML.slice(0, 200) : 'nothing'; }, [x, y]);
    throw new Error('Something lies over the entry under the mouse: ' + what);
  }
  await page.mouse.down();
  await page.waitForTimeout(40);
  await page.mouse.up();
}

// pick from a KeyPicker / BossPicker / AreaPicker inside `scope`: returns the picked entry's key (or name for areas).
// `part`: one of the parts of quests a quest picker lists after its quests (a mission or a step)
async function pick(page, scope, query, opts = {}) {
  const box = scope.locator('.kp-box input').first();
  await box.scrollIntoViewIfNeeded();
  const searched = !opts.area && !opts.boss ? page.waitForResponse((r) => {
    if (!r.url().includes('/api/catalog/search')) return false;
    const u = new URL(r.url());
    return (u.searchParams.get('q') || '') === (query || '') && (u.searchParams.get('offset') || '0') === '0';
  }, { timeout: 20000 }) : null;
  await humanFocus(page, box);
  if (query) await page.keyboard.type(query, { delay: 15 });
  const drop = scope.locator('.kp-drop').first();
  await expect(drop).toBeVisible();
  if (searched) { await searched; await page.waitForTimeout(150); }   // the list shows the answer for the whole words typed
  const items = drop.locator(opts.part ? '.kp-item.kp-part:not(.picked)' : '.kp-item:not(.off):not(.draw-new):not(.picked)');
  await expect(items.first()).toBeVisible({ timeout: 15000 });
  const n = opts.nth || 0;
  const item = items.nth(n);
  const key = opts.area ? (await item.locator('div > div').first().innerText()).trim()
    : opts.boss ? (await item.locator('.bp-name').innerText()).trim()
    : (await item.locator('.id').first().innerText()).trim();
  const chips = scope.locator('.kchip');
  const before = await chips.count();
  if (opts.keyboard) {
    // from the first entry of the list down to it (a part comes after the quests)
    const steps = opts.part ? await item.evaluate(el => [...el.parentElement.querySelectorAll('.kp-item')].indexOf(el)) : n;
    for (let i = 0; i < steps; i++) await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
  } else {
    await humanClick(page, item);
  }
  await expect(chips).toHaveCount(before + 1);
  const chip = chips.nth(before);
  if (opts.boss) await expect(chip).toContainText(key);
  else if (opts.area) await expect(chip).toContainText(key);
  // a quest picker's chips: its quests, then the parts of quests picked in it (a new quest goes before those)
  else await expect(scope.locator('.kchip .id', { hasText: new RegExp('^' + key + '$') })).toHaveCount(1);
  return key;
}

// click into the field with the mouse; when the page moved under the mouse (a part above appeared after a save), aim
// again like a person would, at most three times; what lies there is said if it never works
async function humanFocus(page, box) {
  let what = '';
  for (let i = 0; i < 3; i++) {
    await box.scrollIntoViewIfNeeded();
    const b = await box.boundingBox();
    const x = b.x + Math.min(20, b.width / 2), y = b.y + b.height / 2;
    what = await page.evaluate(([px, py]) => { const el = document.elementFromPoint(px, py); return el ? el.outerHTML.slice(0, 160) : 'nothing'; }, [x, y]);
    await page.mouse.click(x, y);
    if (await box.evaluate(el => el === document.activeElement)) return;
    await page.waitForTimeout(300);
  }
  throw new Error('Could not click into the picker; under the mouse was: ' + what);
}

// close the open list (click somewhere neutral, like a person does)
async function closeList(page) {
  await page.keyboard.press('Escape');
}

module.exports = { pick, humanClick, closeList };

// Fill one condition's field the way a person does, by its kind (triggers.json): `field` is the SpecField row,
// `cd` the condition's description from the page (S.info.conditions). Returns a short word for what was put in.
const QUERY = { quest: 'Halted', mission: 'Defeat', knowledge: 'sword', memory: 'Myurdin', region: 'Hernand', scene: 'Beatrice', cutscene: 'Beatrice' };
async function fillCondition(page, field, cd) {
  // the opposite of another condition (not done, not known, not inside, NOT) takes another entry, so the two can both hold
  const alt = /Not|Unknown|notIn|Clear/.test(cd.name) ? 2 : 0;
  if (cd.type === 'keys') return pick(page, field, QUERY[cd.catalog] || '', { nth: alt });
  if (cd.type === 'bosses') return pick(page, field, alt ? '' : 'Saigord', { boss: true, nth: alt });
  if (cd.type === 'areas') return pick(page, field, '', { area: true, nth: alt ? 1 : 0 });
  if (cd.type === 'choices') {
    const b = field.locator('.quick.chips button').nth(1 + alt);
    await b.click();
    await expect(b).toHaveClass(/on/);
    return (await b.innerText()).trim();
  }
  if (cd.type === 'timewindow') {
    await field.locator('input[aria-label^="From"]').fill('21:00');
    await field.locator('input[aria-label^="Until"]').fill('4');
    await field.locator('input[aria-label^="Until"]').press('Tab');
    await expect(field.locator('.plain')).toHaveText('From 21:00, past midnight, until 04:00.');
    return '21:00-04:00';
  }
  if (cd.type === 'flags') {
    const box = field.locator('.kp-box input');
    await box.fill('e2e_flag_' + cd.name);
    await box.press('Enter');
    await expect(field.locator('.kchip.flag')).toContainText('e2e_flag_' + cd.name);
    return 'e2e_flag_' + cd.name;
  }
  if (cd.type === 'choice') {
    const sel = field.locator('select').first();
    const v = await sel.locator('option').evaluateAll((os, d) => os.map(o => o.value).find(x => x !== d), cd.default);
    if (v === undefined) return sel.inputValue();      // only one choice (petting): it is already picked
    await sel.selectOption(v);
    return v;
  }
  if (cd.type === 'bool') { await field.locator('input[type=checkbox]').first().check(); return 'yes'; }
  if (cd.type === 'speakers') { await field.locator('label.check').first().locator('input').check(); return 'Kliff'; }
  if (cd.type === 'voices' || cd.type === 'heardlines') {      // PickList (heard.js): type, take the first one found
    const box = field.locator('.kp-box input');
    await box.click();
    await page.keyboard.type(cd.type === 'voices' ? 'soldier' : 'almost done', { delay: 15 });
    const item = field.locator('.kp-item:not(.picked)').filter({ hasText: cd.type === 'voices' ? /soldier/i : /almost done/i }).first();
    await expect(item).toBeVisible({ timeout: 15000 });
    await humanClick(page, item);
    await expect(field.locator('.kchip')).toHaveCount(1);
    return field.locator('.kchip b').innerText();
  }
  if (cd.type === 'number') { await field.locator('input[type=number]').fill('5'); return '5'; }
  if (cd.type === 'cutline') {                                 // a line of the cutscene picked in the field before it
    const sel = field.locator('select').first(), line = sel.locator('optgroup option');
    await expect(line.first()).toBeAttached({ timeout: 20000 });
    const v = await line.first().getAttribute('value');
    await sel.selectOption(v);
    return v;
  }
  throw new Error('no way to fill a condition of type ' + cd.type);
}

module.exports.fillCondition = fillCondition;
