// Lines tab: search, filters, listening, the details of a line, the three ways to make it play, the keys.
'use strict';
const { test, expect } = require('../fixtures');

const rows = (page) => page.locator('.browser .results .list .row');
const count = async (page) => Number((await page.locator('.browser .searchbar .count').innerText()).replace(/[^\d]/g, ''));

async function search(page, q) {
  const box = page.locator('.browser input[aria-label="Search lines"]');
  await box.fill(q);
  await expect(page.locator('.browser .searchbar .count')).not.toHaveText('Searching…');
  await page.waitForTimeout(400);
  await expect(page.locator('.browser .searchbar .count')).not.toHaveText('Searching…');
}

test.describe('Lines tab', () => {
  test('search finds lines and each filter narrows them', async ({ page, studio }) => {
    await studio.open('Lines');
    await expect(rows(page).first()).toBeVisible({ timeout: 20000 });
    const all = await count(page);
    expect(all).toBeGreaterThan(1000);
    await search(page, 'sword');
    const n = await count(page);
    expect(n).toBeGreaterThan(0);
    expect(n).toBeLessThan(all);
    await expect(rows(page).first().locator('.t')).toContainText(/sword/i);

    // Source: Game, Original (the Original Pack), Yours, All
    await search(page, '');
    for (const src of ['Game', 'Yours', 'Original', 'All']) {
      await page.locator('.filters .quick.src button', { hasText: new RegExp('^' + src + '$') }).click();
      await expect(page.locator('.filters .quick.src button.on')).toHaveText(src);
      await page.waitForTimeout(500);
      if (src === 'Game') await expect(rows(page).locator('.chip.custom')).toHaveCount(0);
      if (src === 'Yours') { await expect(rows(page).first()).toBeVisible(); await expect(rows(page).first().locator('.chip.custom')).toBeVisible(); }
    }
    // Speaker: the three quick buttons and "All three"
    for (const who of ['Kliff', 'Oongka', 'All three', 'Everyone']) {
      await page.locator('.filters .quick:not(.src) button', { hasText: new RegExp('^' + who + '$') }).first().click();
      await page.waitForTimeout(400);
      await expect(rows(page).first()).toBeVisible();
    }
    // Kind of line, where it comes from, language, subtitle, order: each one picked and the list still answers
    const selects = page.locator('.filters select');
    const nSel = await selects.count();
    for (let i = 0; i < nSel; i++) {
      const sel = selects.nth(i);
      const opts = await sel.locator('option').evaluateAll(os => os.map(o => o.value).filter(v => v !== ''));
      if (!opts.length) continue;
      await sel.selectOption(opts[Math.min(1, opts.length - 1)]);
      await page.waitForTimeout(450);
      await expect(page.locator('.browser .searchbar .count')).toHaveText(/lines$/);
    }
    await page.locator('.filters input[placeholder="Find another speaker…"]').fill('kli');
    await page.locator('.filters input[placeholder="Type, then pick from the list"]').focus();
    await page.locator('.filters button', { hasText: 'Clear all filters' }).click();
    await page.waitForTimeout(500);
    expect(await count(page)).toBe(all);
  });

  test('scrolling the list loads more lines', async ({ page, studio }) => {
    await studio.open('Lines');
    await expect(rows(page).first()).toBeVisible({ timeout: 20000 });
    const before = await rows(page).count();
    await page.locator('.browser .results .list').evaluate(el => { el.scrollTop = el.scrollHeight; });
    await expect.poll(() => rows(page).count()).toBeGreaterThan(before);
  });

  test('listening to a game line and a custom line does not fail', async ({ page, studio }) => {
    await studio.open('Lines');
    await search(page, 'Oongka');
    await page.locator('.filters .quick.src button', { hasText: /^Game$/ }).click();
    await page.waitForTimeout(500);
    const play = rows(page).first().locator('button.play');
    await expect(play).toBeEnabled();
    await play.click();
    await page.waitForTimeout(1500);
    await play.click();     // stop (or start again)
    await page.locator('.filters .quick.src button', { hasText: /^Yours$/ }).click();
    await search(page, '');
    const custom = rows(page).filter({ has: page.locator('button.play:not([disabled])') }).first();
    await custom.locator('button.play').click();
    await page.waitForTimeout(1200);
    const bad = (await studio.toasts()).filter(t => t.bad);
    expect(bad, 'messages after listening').toEqual([]);
  });

  test('the details of a line, copy id, and "Add to dialogue"', async ({ page, studio }) => {
    const name = 'E2E lines add ' + Date.now();
    const id = await studio.newDialogue(name);
    await studio.tab('Lines');
    await page.locator('.browser .addto select').selectOption(id);
    await search(page, 'hurry');
    await page.locator('.filters .quick.src button', { hasText: /^Game$/ }).click();
    await page.waitForTimeout(600);
    const first = rows(page).first();
    await first.click();
    const detail = page.locator('.browser aside.detail');
    await expect(detail.locator('.big')).toBeVisible();
    await expect(detail.locator('h4', { hasText: 'Spoken in' })).toBeVisible();
    await detail.locator('button', { hasText: 'Copy id' }).click();
    await studio.expectToast(/^Copied: /);
    const key = await page.evaluate(() => navigator.clipboard.readText());
    await detail.locator('button', { hasText: 'Add to dialogue' }).click();
    await studio.expectToast(new RegExp('Added to “' + name + '” \\(line 1, at the end\\)'));
    await first.locator('.end button', { hasText: 'Add' }).click();
    await studio.expectToast(/\(line 2, at the end\)/);
    await expect.poll(() => (studio.convInFile(id)?.steps || []).length).toBe(2);
    expect(studio.convInFile(id).steps[0].lineKey).toBe(key);
    // the line now says where it is used, with a link to the dialogue
    await expect(detail.locator('.lineuse')).toContainText('Used in 1 dialogue');
    await detail.locator('.lineuse a', { hasText: name }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    await expect(page.locator('.editor .title input[aria-label="Dialogue name"]')).toHaveValue(name);
  });

  test('"Make it a dialogue of its own" and "Add to a rotation…" from a line', async ({ page, studio }) => {
    // a line of its own in a pack of its own, so no rotation of the owner's data plays the new dialogue already (a pack a
    // rotation plays as a whole brings it in, and then it does not start only by hand)
    const tag = 'E2Eown' + Date.now();
    const pack = (await studio.api('POST', '/api/packs', { name: tag + ' pack' })).item.id;
    await studio.api('POST', '/api/recordings/write', { speaker: 'Kliff', caption: tag + ' words of its own', pack });
    await studio.open('Lines');
    await search(page, tag);
    await expect(rows(page)).toHaveCount(1);
    await rows(page).first().click();
    const detail = page.locator('.browser aside.detail');
    const before = await page.evaluate(() => S.convs.length);
    await detail.locator('button', { hasText: 'Make it a dialogue of its own' }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    await expect(page.locator('.card[data-tour=when] .note')).toContainText('plays only when you start it by hand');
    expect(await page.evaluate(() => S.convs.length)).toBe(before + 1);
    const newId = await page.evaluate(() => S.activeConv);
    expect(studio.convInFile(newId).steps.length).toBe(1);
    expect(studio.convInFile(newId).pack).toBe(pack);

    await studio.tab('Lines');
    await search(page, 'storm');
    await rows(page).first().click();
    const rname = 'E2E rotation from a line ' + Date.now();
    page.answer((d) => d.accept(rname));
    await detail.locator('button', { hasText: 'Add to a rotation…' }).click();
    const dlg = page.locator('.modal.choose');
    await expect(dlg).toBeVisible();
    await dlg.locator('.choose-row.new').click();
    await studio.expectToast(new RegExp('Made the rotation “' + rname + '”'));
    const r = await page.evaluate((n) => S.rotations.find(x => x.name === n), rname);
    expect(r.members.length).toBe(1);
    expect(studio.rotationInFile(r.id).members[0].type).toBe('line');
    // the rotation dialog can be closed with Esc and its X too
    await rows(page).nth(1).click();
    await detail.locator('button', { hasText: 'Add to a rotation…' }).click();
    await expect(dlg).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dlg).toHaveCount(0);
    await detail.locator('button', { hasText: 'Add to a rotation…' }).click();
    await dlg.locator('header button[aria-label="Close"]').click();
    await expect(dlg).toHaveCount(0);
  });

  test('keys: / searches, arrows move, Shift+Enter and A add, Enter listens', async ({ page, studio }) => {
    const name = 'E2E keys ' + Date.now();
    const id = await studio.newDialogue(name);
    await studio.tab('Lines');
    await page.locator('.browser .addto select').selectOption(id);
    await page.locator('body').click({ position: { x: 5, y: 300 } });
    await page.keyboard.press('/');
    await expect(page.locator('.browser input[aria-label="Search lines"]')).toBeFocused();
    await page.keyboard.type('run');
    await page.waitForTimeout(600);
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await expect(rows(page).nth(2)).toHaveClass(/sel/);
    await page.keyboard.press('ArrowUp');
    await expect(rows(page).nth(1)).toHaveClass(/sel/);
    await page.keyboard.press('Shift+Enter');
    await studio.expectToast(/\(line 1, at the end\)/);
    await page.locator('.browser .results .list').click({ position: { x: 400, y: 5 } });
    await page.keyboard.press('a');
    await studio.expectToast(/\(line 2, at the end\)/);
    await page.locator('.browser input[aria-label="Search lines"]').focus();
    await page.keyboard.press('Enter');
    await page.waitForTimeout(800);
    await page.keyboard.press('Escape');
    await expect(page.locator('.browser input[aria-label="Search lines"]')).toHaveValue('');
    await expect.poll(() => (studio.convInFile(id)?.steps || []).length).toBe(2);
  });

  test('narrow window: the filters open over the list', async ({ page, studio }) => {
    await page.setViewportSize({ width: 700, height: 900 });
    await studio.open('Lines');
    const toggle = page.locator('.browser .filters-toggle');
    await expect(toggle).toBeVisible();
    await toggle.click();
    await expect(page.locator('.browser aside.filters')).toHaveClass(/open/);
    await page.locator('.filters .quick.src button', { hasText: /^Game$/ }).click();
    await rows(page).nth(1).locator('.dur').click();      // a line's length, beside the filters that lie over the list
    await expect(page.locator('.browser aside.filters')).not.toHaveClass(/open/);
  });
});
