// Small steps the specs share: the line picker, the dialogue editor's parts, the condition pickers.
'use strict';
const { expect } = require('@playwright/test');

const editor = (page) => page.locator('section.editor');

// the line picker (a modal with the Lines tab's search): search, then "Use" on the first line found
async function useLine(page, query, opts = {}) {
  const modal = page.locator('.modal[role=dialog]').filter({ has: page.locator('.browser.pick') });
  await expect(modal).toBeVisible();
  const box = modal.locator('input[aria-label="Search lines"]');
  await expect(box).toBeFocused();
  if (opts.source) {
    const src = modal.locator('.filters .quick.src button', { hasText: new RegExp('^' + opts.source + '$') });
    const narrow = !(await src.isVisible());          // a narrow window: the filters open over the list
    if (narrow) await modal.locator('.filters-toggle').click();
    await src.click();
    if (narrow) await modal.locator('.filters-toggle').click();
  }
  await box.fill(query || '');
  await page.waitForTimeout(500);
  await expect(modal.locator('.searchbar .count')).not.toHaveText('Searching…');
  // a base-game line unless asked otherwise: an expansion line brings a warning toast that can sit over what the test
  // clicks next, and which line comes first depends on the installed game build
  const rows = modal.locator('.list .row');
  const row = (opts.expansion ? rows : rows.filter({ hasNot: page.locator('.chip.exp') })).nth(opts.nth || 0);
  await expect(row).toBeVisible();
  const text = (await row.locator('.t').innerText()).trim();
  if (opts.keyboard) { await box.press('Enter'); }
  else await row.locator('.end button', { hasText: 'Use' }).click();
  await expect(modal).toHaveCount(0);
  return text;
}

// the top-level line rows of the open dialogue (not inside branches)
const topSteps = (page) => editor(page).locator('.card[data-tour=steps] > .steps > .step');

// a select's option by its visible text (optgroups included)
async function chooseByText(select, text) {
  const value = await select.locator('option', { hasText: text }).first().getAttribute('value');
  if (value === null) throw new Error('no option ' + text);
  await select.selectOption(value);
}

// waits until the open picker list (KeyPicker / BossPicker / AreaPicker) has entries and returns the list locator
async function openList(scope) {
  const drop = scope.locator('.kp-drop').first();
  await expect(drop).toBeVisible();
  const item = drop.locator('.kp-item:not(.off):not(.draw-new)').first();
  await expect(item).toBeVisible({ timeout: 15000 });
  return drop;
}

// drag with the real mouse in small steps (the page's drag and drop needs the moves in between)
async function mouseDrag(page, from, to) {
  // both ends on the screen: the place to drop in the middle, the line to drag above or below it
  await to.evaluate(el => el.scrollIntoView({ block: 'center' }));
  const vh = page.viewportSize().height;
  const a0 = await from.boundingBox();
  if (!a0 || a0.y < 0 || a0.y + a0.height > vh) throw new Error('the line to drag and the place to drop are not on the screen together');
  const a = await from.boundingBox();
  const sx = a.x + a.width / 2, sy = a.y + a.height / 2;
  await page.mouse.move(sx, sy);
  await page.mouse.down();
  await page.mouse.move(sx + 6, sy + 6, { steps: 3 });
  const b = await to.boundingBox();
  const tx = b.x + b.width / 2, ty = b.y + b.height / 2;
  await page.mouse.move(tx, ty, { steps: 12 });
  await page.waitForTimeout(100);
  await page.mouse.move(tx + 2, ty + 1, { steps: 2 });
  await page.mouse.up();
}

// Help at the top, then one of its guides, or the whole tour
async function openGuide(page, id) {
  await page.locator('button[data-tour="tour-button"]').click();
  await page.locator(`.helphub [data-guide="${id}"]`).click();
  await expect(page.locator('.helphub')).toHaveCount(0);
}
const openTour = (page) => openGuide(page, 'tour');

module.exports = { editor, useLine, topSteps, chooseByText, openList, mouseDrag, openGuide, openTour };
