// Map tab: it loads, finds a place, zooms, draws a circle and a rectangle, renames, resizes, undoes, deletes (an area in
// use asks first); "Draw a new area" from a dialogue's area picker comes back with it picked.
'use strict';
const { test, expect } = require('../fixtures');
const { editor, chooseByText } = require('../helpers');

async function drawCircle(page) {
  const cv = page.locator('canvas[aria-label^="The map"]');
  const b = await cv.boundingBox();
  const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
  await page.mouse.move(cx, cy);
  await page.mouse.down();
  await page.mouse.move(cx + 60, cy, { steps: 8 });
  await page.mouse.up();
}

test.describe('Map tab', () => {
  test('loads, finds a place, zooms, draws, renames, resizes, undoes and deletes an area', async ({ page, studio }) => {
    await studio.open('Map');
    const cv = page.locator('canvas[aria-label^="The map"]');
    await expect(cv).toBeVisible();
    await page.locator('input[aria-label="Find a place"]').fill('Hernand');
    await expect(page.locator('.mhits .mhit').first()).toBeVisible();
    await page.locator('.mhits .mhit').first().click();
    for (const l of ['Zoom in', 'Zoom out', 'The whole map']) await page.locator(`button[aria-label="${l}"]`).click();
    await page.locator('button[role=radio]', { hasText: 'Sky islands' }).click().catch(() => {});
    await page.locator('button[role=radio]', { hasText: 'Ground' }).click().catch(() => {});
    // draw a circle into "My lines"
    await page.locator('select[aria-label="The pack new drawn areas go into"]').selectOption('');     // the default pack (“My lines”) is the first choice
    const before = await page.evaluate(() => S.areas.length);
    await page.locator('button', { hasText: /^Circle$/ }).click();
    await drawCircle(page);
    await expect.poll(() => page.evaluate(() => S.areas.length)).toBe(before + 1);
    const a = await page.evaluate(() => S.areas[S.areas.length - 1]);
    const edit = page.locator('.card.aedit');
    await expect(edit).toBeVisible();
    const name = 'E2E circle ' + Date.now();
    await edit.locator('label.field', { hasText: 'Name' }).locator('input').fill(name);
    await expect.poll(() => (studio.packFile('my_lines').areas || []).find(x => x.id === a.id)?.name, { timeout: 10000 }).toBe(name);
    await edit.locator('label.field', { hasText: /Radius|radius/ }).locator('input').fill('123');
    await edit.locator('label.field', { hasText: /Radius|radius/ }).locator('input').press('Tab');
    await expect.poll(() => (studio.packFile('my_lines').areas || []).find(x => x.id === a.id)?.radius, { timeout: 10000 }).toBe(123);
    await edit.locator('button', { hasText: 'Undo' }).click();
    await expect.poll(() => (studio.packFile('my_lines').areas || []).find(x => x.id === a.id)?.radius, { timeout: 10000 }).not.toBe(123);
    await edit.locator('select[aria-label="Where does it count?"]').selectOption({ index: 1 }).catch(() => {});
    await edit.locator('button', { hasText: 'Done' }).click();
    // a rectangle, then deleted
    await page.locator('button', { hasText: /^Rectangle$/ }).click();
    const b = await cv.boundingBox();
    await page.mouse.move(b.x + 120, b.y + b.height - 260);      // below the tool's help box
    await page.mouse.down();
    await page.mouse.move(b.x + 240, b.y + b.height - 180, { steps: 8 });
    await page.mouse.up();
    await expect.poll(() => page.evaluate(() => S.areas.length)).toBe(before + 2);
    const rect = await page.evaluate(() => S.areas[S.areas.length - 1]);
    expect(rect.points.length).toBe(4);
    await page.locator('.card.aedit button', { hasText: 'Delete' }).click();
    await studio.expectToast(/Deleted/);
    expect((studio.packFile('my_lines').areas || []).some(x => x.id === rect.id)).toBe(false);
    // the list on the left finds it, and picking it shows it
    const find = page.locator('input[placeholder="Find an area…"]');
    if (await find.count()) await find.fill(name);     // shown once there are many areas
    await page.locator('.arow', { hasText: name }).click();
    await expect(page.locator('.card.aedit')).toBeVisible();
  });

  test('"Draw a new area on the map" from a dialogue comes back with the area picked; deleting a used area asks first', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E draw from dialogue ' + Date.now());
    const when = editor(page).locator('.card[data-tour=when]');
    await chooseByText(when.locator('label.field select').first(), 'Entering a drawn area');
    await when.locator('.fields .kp-box input').click();
    await when.locator('.kp-item.draw-new').click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Map');
    await page.locator('button', { hasText: /^Circle$/ }).click();
    await drawCircle(page);
    const use = page.locator('button', { hasText: /^Use “/ });
    await expect(use).toBeEnabled();
    await use.click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    await expect(editor(page).locator('.card[data-tour=when] .kchip.area')).toHaveCount(1);
    await studio.expectToast(/^Using “/);
    await expect.poll(() => (studio.convInFile(id).trigger.areas || []).length).toBe(1);
    expect(studio.convInFile(id).trigger.kind).toBe('enter_area');
    const aid = studio.convInFile(id).trigger.areas[0];
    expect(aid).toMatch(/^a_/);
    // delete it on the Map tab: it is used, so it says by what and asks
    await editor(page).locator('.card[data-tour=when] .kchip.area b.link').click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Map');
    let msg = '';
    page.answer((d) => { msg = d.message(); d.accept(); });
    await page.locator('.card.aedit button', { hasText: 'Delete' }).click();
    await studio.expectToast(/Deleted/);
    expect(msg).toContain('E2E draw from dialogue');
    await expect.poll(() => (studio.convInFile(id).trigger.areas || []).length).toBe(0);
  });
});
