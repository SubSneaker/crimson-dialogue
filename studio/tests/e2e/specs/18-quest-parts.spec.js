// "Why is the frostwarden not selectable as a conditional quest for me? It IS a quest in the game" (2026-12-14).
// What the quest log shows is often a part of a bigger quest in the game's files: "The Frostwarden" is the one mission
// of "Lantern-lit Frost". The quest pickers now list the parts of quests, each with its steps, after the quests; a part
// picked is kept as a mission condition (the saved file and the game's file as before), its chip shows in the same
// field, and the sentences name it with its quest. In the story window, in a condition row, in a start, in a way of a
// branch, and for a part saved before (a row of its own until now). The sandbox's copy of the real catalogue.
'use strict';
const { test, expect } = require('../fixtures');
const { editor, chooseByText } = require('../helpers');
const { pick } = require('../pickers');

const FROSTWARDEN = 1000141, LANTERN = 1000861;
const onlyIf = (page) => editor(page).locator('.card[data-tour=onlyif]');
const storyPicker = (page, i) => onlyIf(page).locator('.story .kp').nth(i);
const whenInFile = (studio, id) => studio.convInFile(id).when || {};

test.describe('parts of quests in the quest pickers', () => {
  test('"Frostwarden" in "After finishing": found as a part of "Lantern-lit Frost", kept, named, removed', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E Frostwarden ' + Date.now());
    const after = storyPicker(page, 0);
    await after.locator('.kp-box input').click();
    await page.keyboard.type('Frostwarden', { delay: 15 });
    const drop = after.locator('.kp-drop');
    await expect(drop.locator('.kp-count')).toHaveText(/^0 quests and 4 parts and steps match/);
    await expect(drop.locator('.kp-sep')).toHaveText('Parts of quests, with their steps');
    const first = drop.locator('.kp-item.kp-part').first();
    await expect(first.locator('.kp-name')).toContainText('The Frostwarden');
    await expect(first).toContainText('part of “Lantern-lit Frost”');
    await expect(drop.locator('.kp-item.kp-part.kp-nested')).toHaveCount(3);         // its steps, right under it
    await expect(drop.locator('.kp-info .ci-where')).toContainText('Part of “Lantern-lit Frost”');   // the details beside
    await first.click();
    const chip = after.locator('.kchip.part');
    await expect(chip).toHaveCount(1);
    await expect(chip.locator('b')).toHaveText('The Frostwarden');
    await expect(chip.locator('small')).toContainText('Lantern-lit Frost');
    await studio.saved();
    expect(whenInFile(studio, id).missionsDone).toEqual([FROSTWARDEN]);
    expect(whenInFile(studio, id).questsDone || []).toEqual([]);
    await expect(onlyIf(page).locator('.story .plain')).toHaveText('Plays only after “The Frostwarden” (part of “Lantern-lit Frost”) is finished.');
    await expect(editor(page).locator('p.summary')).toContainText('after The Frostwarden');

    // the quest itself in the same field: its chip comes first, the part's after it
    const q = await pick(page, after, 'Lantern-lit');
    expect(Number(q)).toBe(LANTERN);
    await expect(after.locator('.kchip').first().locator('.id')).toHaveText(String(LANTERN));
    await expect(after.locator('.kchip').nth(1)).toHaveClass(/part/);
    await studio.saved();
    expect([whenInFile(studio, id).questsDone, whenInFile(studio, id).missionsDone]).toEqual([[LANTERN], [FROSTWARDEN]]);

    // the part's "About", then taken out again; the quest stays
    await after.locator('.kchip.part .kchip-info').click();
    await expect(after.locator('.kp-card .ci-where')).toContainText('Part of “Lantern-lit Frost”');
    await after.locator('.kp-card button[aria-label="Close"]').click();
    await after.locator('.kchip.part button.x').click();
    await studio.saved();
    expect([whenInFile(studio, id).questsDone, whenInFile(studio, id).missionsDone || []]).toEqual([[LANTERN], []]);
  });

  test('the start "A quest or mission is finished" has one picker for both', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E Frostwarden start ' + Date.now());
    const when = editor(page).locator('.card[data-tour=when]');
    await chooseByText(when.locator('label.field select').first(), 'A quest or mission is finished');
    const field = when.locator('.fields .field').filter({ hasText: 'Quests or their parts (any of them)' });
    await expect(field).toHaveCount(1);
    await expect(when.locator('.fields .field', { hasText: 'Missions (any of them)' })).toHaveCount(0);
    const k = await pick(page, field, 'Frostwarden', { part: true });
    expect(Number(k)).toBe(FROSTWARDEN);
    await studio.saved();
    const t = studio.convInFile(id).trigger;
    expect([t.kind, t.quests || [], t.missions]).toEqual(['quest_completed', [], [FROSTWARDEN]]);
    await expect(editor(page).locator('p.summary')).toContainText('The Frostwarden');
  });

  test('a part saved before shows in its quest row, and "Remove this condition" takes it out', async ({ page, studio }) => {
    const name = 'E2E older part ' + Date.now();
    const id = await studio.newDialogue(name);
    // as an older page saved it: "While these missions are in progress", a row of its own until now
    const c = (await studio.api('GET', '/api/conversations')).items.find(x => x.id === id);
    c.when = Object.assign({}, c.when, { missionsActive: [FROSTWARDEN] });
    await studio.api('PUT', '/api/conversations/' + id, c);
    await studio.open('Dialogues');
    await page.locator('.clist .citem', { hasText: name }).click();
    const row = onlyIf(page).locator('.extra').filter({ has: page.locator('.lbl', { hasText: 'While these quests are in progress' }) });
    await expect(row.locator('.kchip.part b')).toHaveText('The Frostwarden');
    await expect(onlyIf(page).locator('.extra .lbl', { hasText: /missions/i })).toHaveCount(0);
    await expect(editor(page).locator('p.summary')).toContainText('while The Frostwarden is in progress');
    // the menu offers the quest rows only
    const offered = await onlyIf(page).locator('select[aria-label="Add a condition"] option').evaluateAll(os => os.map(o => o.textContent));
    expect(offered.filter(t => /missions/i.test(t))).toEqual([]);
    await row.locator('button', { hasText: 'Remove this condition' }).click();
    await studio.saved();
    expect(whenInFile(studio, id).missionsActive || []).toEqual([]);
  });

  test('a way of a branch: a part picked in its quest row is kept, and shown there again after a reload', async ({ page, studio }) => {
    const name = 'E2E branch part ' + Date.now();
    const id = await studio.newDialogue(name);
    await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
    const lane = editor(page).locator('.branch .lane').first();
    await chooseByText(lane.locator('.lane-builder select[aria-label="Add a condition"]'), 'After these quests (finished)');
    const k = await pick(page, lane.locator('.cb-row').last(), 'Frostwarden', { part: true });
    expect(Number(k)).toBe(FROSTWARDEN);
    await studio.saved();
    const branch = () => studio.convInFile(id).steps.find(s => s.type === 'branch');
    expect(branch().branches[0].if).toEqual({ missionsDone: [FROSTWARDEN] });
    await studio.open('Dialogues');
    await page.locator('.clist .citem', { hasText: name }).click();
    const lane2 = editor(page).locator('.branch .lane').first();
    await expect(lane2.locator('.lane-cond').first()).toContainText('after The Frostwarden');
    await lane2.locator('.lane-cond').first().click();
    const row = lane2.locator('.cb-row').filter({ has: page.locator('.kchip.part') });
    await expect(row.locator('.sf > .lbl').first()).toContainText('After these quests (finished)');
    await expect(row.locator('.kchip.part b')).toHaveText('The Frostwarden');
    await expect(lane2.locator('.cb-row')).toHaveCount(1);
    // a quest added in the same row goes with it
    await pick(page, row, 'Lantern-lit');
    await studio.saved();
    expect(branch().branches[0].if).toEqual({ questsDone: [LANTERN], missionsDone: [FROSTWARDEN] });
  });
});
