// Branches: a new way shows its condition picker with nothing picked, another way, "Otherwise", "if none: stop / carry
// on", ways checked earlier or later, taken out; lines added and written inside a way, a branch inside a way, lines
// dragged into and out of a branch; a line's "When said, change a variable"; "When it has played"; the Variables list;
// "Listen as if…" and "Listen to this way".
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, topSteps, chooseByText, mouseDrag } = require('../helpers');

const lanes = (page) => editor(page).locator('.card[data-tour=steps] > .steps > .branch .lanes').first().locator('> .lane');
async function wayCondition(page, lane, who) {
  await chooseByText(lane.locator('.lane-builder select[aria-label="Add a condition"]').first(), 'These characters are with the player');
  await lane.locator('.lane-builder .cb-row').last().locator('label.check', { hasText: who }).locator('input').check();
  await expect(lane.locator('.lane-head .lane-cond').first()).toContainText(who);
}
const branchIn = (studio, id) => studio.convInFile(id).steps.find(s => s.type === 'branch');

test.describe('branches', () => {
  test('ways: a new one shows its picker, another way, "Otherwise", if none, order, take out', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E branch ways ' + Date.now());
    await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
    await expect(lanes(page)).toHaveCount(1);
    await expect(lanes(page).first().locator('.lane-cond.static')).toHaveText('Pick when these lines play:');
    await expect(lanes(page).first().locator('.lane-builder')).toBeVisible();
    await expect(lanes(page).first().locator('.lane-builder .cb-rows')).toContainText('Nothing picked yet');
    await wayCondition(page, lanes(page).first(), 'Oongka');
    await expect(lanes(page).first().locator('.lane-head .eyebrow')).toHaveText('If');
    // name the way, then Done closes its builder; clicking its condition opens it again
    await lanes(page).first().locator('.lane-builder input[maxlength="80"]').fill('With Oongka');
    await lanes(page).first().locator('.lane-builder button', { hasText: 'Done' }).click();
    await expect(lanes(page).first().locator('.lane-builder')).toHaveCount(0);
    await expect(lanes(page).first().locator('.lane-cond')).toContainText('With Oongka:');
    await lanes(page).first().locator('button.lane-cond').click();
    await expect(lanes(page).first().locator('.lane-builder')).toBeVisible();
    await lanes(page).first().locator('.lane-builder button', { hasText: 'Done' }).click();

    await editor(page).locator('.branch-foot button', { hasText: 'Add another way' }).click();
    await expect(lanes(page)).toHaveCount(2);
    await expect(lanes(page).nth(1).locator('.lane-cond.static')).toHaveText('Pick when these lines play:');
    await wayCondition(page, lanes(page).nth(1), 'Damiane');
    await expect(lanes(page).nth(1).locator('.lane-head .eyebrow')).toHaveText('Otherwise, if');
    await studio.saved();
    expect(branchIn(studio, id).branches.length).toBe(2);
    expect(branchIn(studio, id).branches[0].label).toBe('With Oongka');

    // if none of these: carry on, then stop again
    const ifNone = editor(page).locator('select[aria-label="If none of these ways holds"]');
    await ifNone.selectOption('continue');
    await expect(editor(page).locator('.branch-foot .join')).toHaveText(/then the dialogue continues$/);
    await studio.saved();
    expect(branchIn(studio, id).ifNone).toBe('continue');
    await ifNone.selectOption('stop');
    await studio.saved();
    expect(branchIn(studio, id).ifNone).toBe('stop');

    // "Otherwise", and taking it out
    await editor(page).locator('.branch-foot button', { hasText: 'Add “Otherwise”' }).click();
    await expect(editor(page).locator('.lane.else')).toBeVisible();
    await expect(ifNone).toHaveCount(0);
    await studio.saved();
    expect(branchIn(studio, id).else).toBeTruthy();
    await editor(page).locator('.lane.else button[aria-label="Take out “Otherwise”"]').click();
    await expect(editor(page).locator('.lane.else')).toHaveCount(0);

    // check the second way earlier, then take the (now second) Oongka way out
    await lanes(page).nth(1).locator('button[aria-label="Check this way earlier"]').click();
    await expect(lanes(page).first().locator('.lane-cond')).toContainText('Damiane');
    await studio.saved();
    expect(JSON.stringify(branchIn(studio, id).branches[0].if)).toContain('Damian');
    await lanes(page).nth(1).locator('button[aria-label="Take out this way"]').click();
    await expect(lanes(page)).toHaveCount(1);
    await studio.saved();
    expect(branchIn(studio, id).branches.length).toBe(1);
    // the whole branch out
    await editor(page).locator('.branch-head button[aria-label="Take out this branch"]').click();
    await expect(editor(page).locator('.branch')).toHaveCount(0);
    await studio.saved();
    expect(branchIn(studio, id)).toBeUndefined();
  });

  test('inside a way: Add a line, Write a line, a branch inside; drag lines into and out of the branch', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E branch lines ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Kliff', { source: 'Game' });
    await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
    const lane = lanes(page).first();
    await wayCondition(page, lane, 'Oongka');
    // Add a line inside the way
    await lane.locator('.step-add button', { hasText: 'Add a line' }).click();
    await expect(page.locator('.modal header b')).toHaveText('Add a line');
    await useLine(page, 'Oongka', { source: 'Game' });
    await expect(lane.locator('.steps.nested > .step')).toHaveCount(1);
    // Write a line inside the way: it goes into the way, not the top
    await lane.locator('.step-add button', { hasText: 'Write a line' }).click();
    const dlg = page.locator('.modal.vwrite');
    await dlg.locator('textarea').fill('Written inside a way ' + Date.now());
    await dlg.locator('button', { hasText: 'Add the line' }).click();
    await expect(dlg).toHaveCount(0);
    await expect(lane.locator('.steps.nested > .step')).toHaveCount(2);
    await studio.saved();
    let br = branchIn(studio, id);
    expect(br.branches[0].steps.length).toBe(2);
    expect(studio.convInFile(id).steps.filter(s => s.type !== 'branch').length).toBe(1);
    // a branch inside the way
    await lane.locator('.step-add button', { hasText: 'Add a branch' }).first().click();
    const innerLane = lane.locator('.branch .lane').first();
    await expect(innerLane.locator('.lane-cond.static')).toHaveText('Pick when these lines play:');
    await wayCondition(page, innerLane, 'Damiane');
    await studio.saved();
    expect(branchIn(studio, id).branches[0].steps.some(s => s.type === 'branch')).toBe(true);

    // drag the top line into the way (onto its first line), then drag it back out (onto the branch's head); the ways'
    // condition pickers are closed first (Done), so both ends fit on the screen, as a person would do
    for (const done of await editor(page).locator('.lane-builder button', { hasText: 'Done' }).all()) await done.click().catch(() => {});
    await page.setViewportSize({ width: 1280, height: 1000 });
    const topLine = topSteps(page).first();
    await mouseDrag(page, topLine.locator('.num'), lane.locator('.steps.nested > .step').first());
    await expect(topSteps(page)).toHaveCount(0);
    await studio.saved();
    br = branchIn(studio, id);
    expect(br.branches[0].steps.filter(s => s.type !== 'branch').length).toBe(3);
    await mouseDrag(page, lane.locator('.steps.nested > .step').first().locator('.num'), editor(page).locator('.card[data-tour=steps] > .steps > .branch > .branch-head').first());
    await expect(topSteps(page)).toHaveCount(1);
    await studio.saved();
    expect(studio.convInFile(id).steps[0].type).not.toBe('branch');
  });

  test('a line\'s "When said, change a variable", "When it has played", Variables…, "Listen as if…"', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E variables ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Kliff', { source: 'Game' });
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Oongka', { source: 'Game' });
    // line 1 sets a variable when it is said
    await topSteps(page).first().locator('button[aria-label="When this line is said: change a variable"]').click();
    const more = editor(page).locator('.step-more').first();
    await more.locator('button', { hasText: 'Add a change' }).click();
    await more.locator('.chg-row input[aria-label="Variable name"]').fill('e2e_mood');
    await more.locator('.chg-row select[aria-label="What kind of value"]').selectOption('number');
    await more.locator('.chg-row input[aria-label="New value"]').fill('3');
    await more.locator('button', { hasText: 'Done' }).click();
    await expect(topSteps(page).first().locator('.linedo')).toContainText('sets “e2e_mood” to 3');
    // line 2 plays only if the variable is more than 2
    await topSteps(page).nth(1).locator('button[aria-label^="Only if"]').click();
    const b2 = editor(page).locator('.step-more .cb').first();
    while (await b2.locator('> .cb-rows > .cb-row').count()) await b2.locator('> .cb-rows > .cb-row').first().locator('> .cb-x').click();
    await b2.locator('> .cb-add select').selectOption('var');
    await b2.locator('.cb-row input[aria-label="Variable name"]').fill('e2e_mood');
    await b2.locator('.cb-row select[aria-label="How to compare"]').selectOption('>');
    await b2.locator('.cb-row input[aria-label="Value to compare with"]').fill('2');
    await editor(page).locator('.step-more button', { hasText: 'Done' }).click();
    await expect(topSteps(page).nth(1).locator('.lineif')).toContainText('e2e_mood');
    // when it has played: add 1 to a counter, clear a flag
    const after = editor(page).locator('.card[data-tour=afterwards]');
    await after.locator('button', { hasText: 'Add a change' }).click();
    await after.locator('.chg-row').last().locator('select[aria-label="What to do"]').selectOption('add');
    await after.locator('.chg-row').last().locator('input[aria-label="Variable name"]').fill('e2e_times');
    await after.locator('.chg-row').last().locator('input[aria-label^="How much to add"]').fill('1');
    await after.locator('button', { hasText: 'Add a change' }).click();
    await after.locator('.chg-row').last().locator('select[aria-label="What to do"]').selectOption('clear');
    await after.locator('.chg-row').last().locator('input[aria-label="Variable name"]').fill('e2e_flag');
    await studio.saved();
    const c = studio.convInFile(id);
    expect(c.steps[0].do).toEqual([{ set: 'e2e_mood', to: 3 }]);
    expect(c.steps[1].if).toEqual({ var: 'e2e_mood', is: '>', value: 2 });
    expect(JSON.stringify(c.do || []) + JSON.stringify(c.clearFlags || [])).toContain('e2e_times');
    // the Variables list
    await after.locator('button', { hasText: 'Variables…' }).click();
    const drawer = page.locator('.vars-drawer');
    await expect(drawer).toBeVisible();
    await drawer.locator('input[aria-label="Find a variable"]').fill('e2e_mood');
    await expect(drawer.locator('.var-item')).toHaveCount(1);
    await expect(drawer.locator('.var-item')).toContainText('Looked at by');
    await drawer.locator('button[aria-label="Close"]').click();
    await expect(drawer).toHaveCount(0);
    // Listen as if…: the way it takes, which lines are heard, listen to this way
    const la = editor(page).locator('.listen-as');
    await expect(la).toBeVisible();
    await expect(la.locator('.la-says')).toContainText('You hear 2 lines');
    await la.locator('input[aria-label="Value of e2e_mood"]').fill('0');
    await la.locator('input[aria-label="Value of e2e_mood"]').press('Tab');
    await la.locator('label.la-show input').check();
    await la.locator('select[aria-label="Playing as"]').selectOption('Oongka');
    await la.locator('select[aria-label="Everything else"]').selectOption({ label: 'does not hold' });
    await la.locator('select[aria-label="Everything else"]').selectOption({ label: 'holds' });
    await la.locator('label.check', { hasText: 'Damiane' }).locator('input').uncheck();
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Listen to this way' }).click();
    await page.waitForTimeout(1000);
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: /Stop|Listen to this way/ }).click();
    // the remove buttons of the changes
    await topSteps(page).first().locator('.linedo').click();
    await editor(page).locator('.step-more button', { hasText: 'Change nothing' }).click();
    await studio.saved();
    expect(studio.convInFile(id).steps[0].do).toBeUndefined();
  });

  test('the warning "If Oongka isn’t with you, the dialogue stops here" and its link', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E stop warning ' + Date.now());
    await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
    const lane = lanes(page).first();
    await wayCondition(page, lane, 'Damiane');
    await lane.locator('.step-add button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Oongka', { source: 'Game' });
    await lane.locator('.steps.nested > .step').first().locator('.spk select').selectOption('Oongka');
    await studio.saved();
    const warn = lane.locator('.stopwarn');
    await expect(warn).toContainText("If Oongka isn't with you, the dialogue stops here.");
    await expect(editor(page).locator('p.summary')).toContainText(/stops/);
    await warn.locator('a', { hasText: 'Play it only if Oongka is with you' }).click();
    await expect(warn).toHaveCount(0);
    await studio.saved();
    const line = studio.convInFile(id).steps.find(x => x.type === 'branch').branches[0].steps[0];
    expect(line.if).toEqual({ present: ['Oongka'] });
  });
});
