// Rotations tab: a new rotation, its name, switch and pack; members of every kind (dialogues, a line, a whole pack),
// their own "Only when…" and priority, order (arrows and drag), take out; the rotation's start, "Only if…", chance,
// wait and order; delete (also one with members).
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, chooseByText, mouseDrag } = require('../helpers');
const { fillCondition } = require('../pickers');

test.describe('Rotations tab', () => {
  test('make one, fill it with every kind of member, order them, their own conditions and priority, take out, delete', async ({ page, studio }) => {
    test.setTimeout(180000);
    const tag = 'E2Erot' + Date.now();
    const d1 = await studio.newDialogue(tag + ' dlg one');
    const d2 = await studio.newDialogue(tag + ' dlg two');
    await studio.tab('Rotations');
    await page.locator('.clist .list-title button', { hasText: 'New' }).click();
    await studio.expectToast(/Made a new rotation/);
    const rid = await page.evaluate(() => S.activeRotation);
    const ed = editor(page);
    await ed.locator('.title input[aria-label="Rotation name"]').fill(tag + ' rotation');
    await studio.saved();
    expect(studio.rotationInFile(rid).name).toBe(tag + ' rotation');
    await ed.locator('.title label.check input').uncheck();
    await studio.saved();
    expect(studio.rotationInFile(rid).enabled).toBe(false);
    await ed.locator('.title label.check input').check();
    await studio.saved();

    // dialogues: tick two, put them in
    await ed.locator('.sec-actions button', { hasText: 'Dialogues' }).click();
    await ed.locator('.addbox input[aria-label="Find dialogues"]').fill(tag);
    await expect(ed.locator('.addbox .addrow')).toHaveCount(2);
    for (const cb of await ed.locator('.addbox .addrow input[type=checkbox]').all()) await cb.check();
    await ed.locator('.addbox button', { hasText: /^Put 2 in$/ }).click();
    await expect(ed.locator('.members .member')).toHaveCount(2);
    // a line, through the line picker
    await ed.locator('.sec-actions button', { hasText: /^\s*A line\s*$/ }).click();
    await useLine(page, 'Oongka', { source: 'Game' });
    await studio.expectToast(/Put the line into/);
    // a whole pack
    await ed.locator('.sec-actions button', { hasText: 'A whole pack' }).click();
    await ed.locator('.addbox .packrow').first().locator('button', { hasText: 'Put in' }).click();
    await expect(ed.locator('.members .member')).toHaveCount(4);
    let r = studio.rotationInFile(rid);
    expect(r.members.map(m => m.type)).toEqual(['conversation', 'conversation', 'line', 'pack']);
    await expect(ed.locator('p.summary')).not.toHaveText('');

    // order: arrows and drag
    await ed.locator('.members .member').nth(0).locator('button[aria-label="Move down"]').click();
    await expect.poll(() => studio.rotationInFile(rid).members[0].id).toBe(d2);
    await expect(ed.locator('.members .member').nth(0)).toContainText(tag + ' dlg two');     // the page shows it too
    await ed.locator('.members .member').nth(1).locator('button[aria-label="Move up"]').click();
    await expect.poll(() => studio.rotationInFile(rid).members[0].id).toBe(d1);
    await expect(ed.locator('.members .member').nth(0)).toContainText(tag + ' dlg one');
    await mouseDrag(page, ed.locator('.members .member').nth(3).locator('.num'), ed.locator('.members .member').nth(0));
    await expect.poll(() => studio.rotationInFile(rid).members[0].type).toBe('pack');
    // the page has the new order too before anything else is clicked (the file is written before the page hears back)
    await expect.poll(() => page.evaluate((r) => S.rotations.find(x => x.id === r).members[0].type, rid)).toBe('pack');
    await expect(ed.locator('.members .member').nth(0).locator('.mkind .citem-icon')).toBeVisible();

    // the line's own "Only when…" with its priority
    const lineRow = ed.locator('.members .member').filter({ has: page.locator('.mkind button.play') }).first();
    await lineRow.locator('button', { hasText: 'Only when…' }).click();
    const mw = ed.locator('.member-when');
    await mw.locator('.mprio input').fill('3');
    await chooseByText(mw.locator('select[aria-label="Add a condition of its own"]'), 'It is this part of the day');
    await fillCondition(page, mw.locator('.extra').last().locator('.sf').first(), (await page.evaluate(() => S.info.conditions)).find(c => c.name === 'dayPhaseIs'));
    await expect.poll(() => JSON.stringify(studio.rotationInFile(rid).members.find(m => m.type === 'line')), { timeout: 10000 }).toContain('"priority":3');
    expect(JSON.stringify(studio.rotationInFile(rid).members.find(m => m.type === 'line').when)).toContain('dayPhaseIs');
    await mw.locator('button', { hasText: 'Done' }).click();
    await expect(lineRow.locator('.mwhen')).toContainText('priority 3');
    // a dialogue member: "its own conditions count too"
    const dRow = ed.locator('.members .member', { hasText: tag + ' dlg one' });
    await dRow.locator('button', { hasText: 'Only when…' }).click();
    await mw.locator('label.check', { hasText: 'Its own conditions count too' }).locator('input.switch').check();
    await expect.poll(() => studio.rotationInFile(rid).members.find(m => m.id === d1).ownWhen, { timeout: 10000 }).toBe(true);
    await mw.locator('button', { hasText: 'Done' }).click();

    // the rotation's own rule: start, only if, chance, wait, order
    const startSel = ed.locator('.card', { has: page.locator('h3', { hasText: 'When does its moment come' }) }).locator('select').first();
    await chooseByText(startSel, 'A part of the day begins');
    const own = ed.locator('.card', { has: page.locator('h3', { hasText: /^Only if…/ }) });
    await chooseByText(own.locator('select[aria-label="Add a condition"]'), 'Fighting or calm');
    await own.locator('.extra select').first().selectOption({ index: 1 });
    const how = ed.locator('.card', { has: page.locator('h3', { hasText: 'How likely, how often, in which order' }) });
    await how.locator('input[type=number]').first().fill('60');
    await how.locator('label.field', { hasText: 'At least this many minutes' }).locator('input').fill('4');
    await how.locator('label.order', { hasText: 'In the order listed below' }).locator('input').check();
    await ed.locator('textarea').fill('notes of the rotation');
    await studio.saved();
    r = studio.rotationInFile(rid);
    expect([r.trigger.kind, r.chancePercent, r.cooldownMinutes, r.order, r.notes]).toEqual(['day_phase', 60, 4, 'in_order', 'notes of the rotation']);
    expect(r.when.combat).toBeTruthy();
    await expect(ed.locator('.doc-actions button', { hasText: 'Act as if its moment came' })).toBeDisabled();

    // take one out; a dialogue's page links back
    await ed.locator('.members .member', { hasText: tag + ' dlg two' }).locator('button', { hasText: 'Take out' }).click();
    // it is still in through the whole pack of this rotation, and the message says so and how to take it out for good
    await studio.expectToast(/is still in .*the whole pack/);
    expect(studio.rotationInFile(rid).members.some(m => m.id === d2)).toBe(false);
    // the list: filter by pack, group by pack
    await page.locator('.clist select[aria-label="Pack"]').selectOption('my_lines');
    await page.locator('.clist label.groupby input').check();
    await expect(page.locator('.clist .citem', { hasText: tag + ' rotation' })).toBeVisible();
    await page.locator('.clist label.groupby input').uncheck();
    await page.locator('.clist select[aria-label="Pack"]').selectOption('');
    // delete: it has members, so it asks twice (the browser's confirm), then it is gone
    let asked = 0;
    page.answer((dlg) => { asked++; dlg.accept(); });
    await ed.locator('.doc-actions button[title="Delete"]').click();
    await studio.expectToast(/Deleted/);
    expect(asked).toBe(2);
    expect(studio.rotationInFile(rid)).toBeNull();
  });
});
