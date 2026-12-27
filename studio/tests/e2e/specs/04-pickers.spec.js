// Picking quests, missions and the rest with the real mouse and the keyboard, in every place such a picker appears, at
// three window sizes, and in a long session with saves, other dialogues, rotation changes, changes made outside the
// page (as a script does), the page's check for those every 4 seconds and the game panel's poll every 1.5 seconds.
// ("Sometimes I can't select missions or questlines even when they appear in the search, and I need to refresh.")
// Missions and their steps are picked in the quest pickers, as parts of quests (2026-12-14: 18-quest-parts.spec.js).
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, topSteps, chooseByText } = require('../helpers');
const { pick } = require('../pickers');
const plugin = require('../plugin');

const onlyIf = (page) => editor(page).locator('.card[data-tour=onlyif]');
async function addCondition(page, label) {
  await chooseByText(onlyIf(page).locator('select[aria-label="Add a condition"]'), label);
  const row = onlyIf(page).locator('.extra').filter({ has: page.locator('.lbl', { hasText: label }) });
  await expect(row).toBeVisible();
  return row;
}
const whenInFile = (studio, id) => studio.convInFile(id).when || {};
// the story window's "After finishing" (0) and "Before finishing" (1): quests, and the parts of quests picked in them
const storyPicker = (page, i) => onlyIf(page).locator('.story .kp').nth(i);

// what a script does: changes another dialogue through the studio's own calls
async function scriptChange(studio, id) {
  const all = await studio.api('GET', '/api/conversations');
  const c = all.items.find(x => x.id === id);
  c.notes = 'changed by a script ' + Date.now();
  await studio.api('PUT', '/api/conversations/' + id, c);
}

const SIZES = [{ width: 1280, height: 800 }, { width: 1920, height: 1080 }, { width: 760, height: 900 }];

for (const size of SIZES) {
  test.describe(`pickers at ${size.width}×${size.height}`, () => {
    test.use({ viewport: size });

    test('dialogue "Only if": missions, quests, knowledge, memories, places, bosses (mouse and keyboard)', async ({ page, studio }) => {
      const id = await studio.newDialogue(`E2E pick ${size.width} ` + Date.now());
      // missions: parts of quests, picked in "After finishing"
      let row = storyPicker(page, 0);
      const m1 = await pick(page, row, 'Saigord', { part: true });
      await studio.saved();
      expect(whenInFile(studio, id).missionsDone).toEqual([isNaN(m1) ? m1 : Number(m1)]);
      const m2 = await pick(page, row, 'Defeat', { keyboard: true, nth: 2, part: true });
      await studio.saved();
      expect(whenInFile(studio, id).missionsDone.map(String)).toEqual([m1, m2]);
      // the chip's "About" opens what it is about under the field
      await row.locator('.kchip').first().locator('.kchip-info').click();
      await expect(row.locator('.kp-card .ci')).toBeVisible();
      await expect(row.locator('.kp-card .ci-msg', { hasText: 'Loading' })).toHaveCount(0, { timeout: 10000 });
      await row.locator('.kp-card button[aria-label="Close"]').click();
      // remove one chip with the mouse, the other with Backspace in the empty field
      await row.locator('.kchip').first().locator('button.x').click();
      await studio.saved();
      expect(whenInFile(studio, id).missionsDone.map(String)).toEqual([m2]);
      await row.locator('.kp-box input').focus();
      await page.keyboard.press('Backspace');
      await page.keyboard.press('Escape');      // the list it opened would lie over "Before finishing"
      await studio.saved();
      expect(whenInFile(studio, id).missionsDone || []).toEqual([]);
      // "Before finishing" takes parts too ("camp" finds over 60 whole quests first: their parts come on scrolling)
      const nk = await pick(page, storyPicker(page, 1), 'Staglord', { part: true, nth: 1 });
      await studio.saved();
      expect(whenInFile(studio, id).missionsNotDone.map(String)).toEqual([nk]);
      await page.keyboard.press('Escape');

      for (const [label, field, q, part] of [['While these quests are in progress', 'questsActive', 'Halted'], ['While these quests are in progress', 'missionsActive', 'Defeat', true],
        ['The player knows these entries', 'knowledgeKnown', 'sword'], ['The Visione memory just watched is', 'lastVisioneIs', 'Myurdin'],
        ['The player is inside one of these places', 'inRegions', 'Hernand']]) {
        row = onlyIf(page).locator('.extra').filter({ has: page.locator('.lbl', { hasText: label }) });
        if (!(await row.count())) row = await addCondition(page, label);
        const k = await pick(page, row, q, { part });
        await studio.saved();
        expect(whenInFile(studio, id)[field].map(String), label).toContain(k);
      }
      row = await addCondition(page, 'These bosses are beaten');
      const boss = await pick(page, row, 'Saigord', { boss: true });
      await studio.saved();
      expect(whenInFile(studio, id).bossesBeaten.length).toBe(1);
      expect(boss).toMatch(/Saigord/);
    });

    test('story window, the start "A quest or mission is finished", a line\'s and a way\'s condition', async ({ page, studio }) => {
      const id = await studio.newDialogue(`E2E story ${size.width} ` + Date.now());
      // story: "After finishing" lists the main story; "Before finishing" starts after it
      const story = onlyIf(page).locator('.story');
      const after = story.locator('.kp').nth(0), before = story.locator('.kp').nth(1);
      const q1 = await pick(page, after, '');
      const q2 = await pick(page, before, '');
      await studio.saved();
      expect(whenInFile(studio, id).questsDone.map(String)).toEqual([q1]);
      expect(whenInFile(studio, id).questsNotDone.map(String)).toEqual([q2]);
      await expect(story.locator('.plain')).toBeVisible();

      // the start
      const when = editor(page).locator('.card[data-tour=when]');
      await chooseByText(when.locator('label.field select').first(), 'A quest or mission is finished');
      const fields = when.locator('.fields .field');
      await expect(fields.filter({ hasText: 'Missions (any of them)' })).toHaveCount(0);      // picked as parts of quests
      const qk = await pick(page, fields.nth(0), 'Halted');
      const mk = await pick(page, fields.nth(0), 'Saigord', { keyboard: true, part: true });
      await studio.saved();
      const t = studio.convInFile(id).trigger;
      expect(t.kind).toBe('quest_completed');
      expect(t.quests.map(String)).toEqual([qk]);
      expect(t.missions.map(String)).toEqual([mk]);

      // a line's "Only if…"
      await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
      await useLine(page, 'Kliff', { source: 'Game' });
      await topSteps(page).first().locator('button[aria-label="Only if…"]').click();
      const more = editor(page).locator('.step-more').first();
      await chooseByText(more.locator('select[aria-label="Add a condition"]'), 'After these quests (finished)');
      const lk = await pick(page, more.locator('.cb-row').last(), 'Defeat', { part: true });
      await studio.saved();
      expect(JSON.stringify(studio.convInFile(id).steps[0].if)).toContain(isNaN(lk) ? lk : String(Number(lk)));

      // a way's condition: a new way shows its picker with nothing picked
      await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
      const lane = editor(page).locator('.branch .lane').first();
      await expect(lane.locator('.lane-cond.static')).toHaveText('Pick when these lines play:');
      await chooseByText(lane.locator('.lane-builder select[aria-label="Add a condition"]'), 'While these quests are in progress');
      const wk = await pick(page, lane.locator('.cb-row').last(), 'Halted');
      await expect(lane.locator('.lane-head .eyebrow')).toHaveText('If');
      await studio.saved();
      const br = studio.convInFile(id).steps.find(s => s.type === 'branch');
      expect(JSON.stringify(br.branches[0].if)).toContain(String(wk));
    });

    test('a rotation\'s own condition and a member\'s "Only when…"', async ({ page, studio }) => {
      const cid = await studio.newDialogue(`E2E rot member ${size.width} ` + Date.now());
      await studio.tab('Rotations');
      await page.locator('.clist .list-title button', { hasText: 'New' }).click();
      await studio.expectToast(/Made a new rotation/);
      const rid = await page.evaluate(() => S.activeRotation);
      const ed = editor(page);
      await ed.locator('.sec-actions button', { hasText: 'Dialogues' }).click();
      await ed.locator('.addbox input[aria-label="Find dialogues"]').fill(`E2E rot member ${size.width}`);
      await ed.locator('.addbox .addrow input[type=checkbox]').first().check();
      await ed.locator('.addbox button', { hasText: /^Put 1 in$/ }).click();
      await expect(ed.locator('.members .member')).toHaveCount(1);
      // the rotation's own "Only if…"
      const own = ed.locator('.card', { has: page.locator('h3', { hasText: /^Only if…/ }) });
      await chooseByText(own.locator('select[aria-label="Add a condition"]'), 'The player knows these entries');
      const k = await pick(page, own.locator('.extra').last(), 'sword');
      await studio.saved();
      expect(studio.rotationInFile(rid).when.knowledgeKnown.map(String)).toEqual([k]);
      // the member's own
      await ed.locator('.members .member').first().locator('button', { hasText: 'Only when…' }).click();
      const mw = ed.locator('.member-when');
      await chooseByText(mw.locator('select[aria-label="Add a condition of its own"]'), 'After these quests (finished)');
      const mk = await pick(page, mw.locator('.extra').last(), 'Saigord', { part: true });
      await expect.poll(() => JSON.stringify(studio.rotationInFile(rid).members[0].when || {}), { timeout: 10000 }).toContain(String(mk));
      // a second pick in the member's panel after the save came back (the rotation was loaded again)
      await page.waitForTimeout(800);
      const mk2 = await pick(page, mw.locator('.extra').last(), 'Defeat', { nth: 1, part: true });
      await expect.poll(() => JSON.stringify(studio.rotationInFile(rid).members[0].when || {}), { timeout: 10000 }).toContain(String(mk2));
      // and the rotation's own once more, after the member changes
      const k2 = await pick(page, own.locator('.extra').last(), 'sword', { nth: 1 });
      await studio.saved();
      expect(studio.rotationInFile(rid).when.knowledgeKnown.map(String)).toEqual([k, k2]);
      expect(cid).toBeTruthy();
    });
  });
}

test.describe('pickers in a long session', () => {
  test('many saves, other dialogues, rotations, outside changes and the 4-second check: every pick sticks', async ({ page, studio }) => {
    test.setTimeout(240000);
    const other = await studio.newDialogue('E2E long other ' + Date.now());
    const id = await studio.newDialogue('E2E long main ' + Date.now());
    const rid = (await studio.api('POST', '/api/rotations', { name: 'E2E long rotation ' + Date.now() })).item.id;
    await page.waitForTimeout(4500);       // that change came from outside: the page shows it, then goes on
    // a branch whose way has its condition picker open (a way needs a condition before the dialogue can be saved)
    await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
    const lane = editor(page).locator('.branch .lane').first();
    await chooseByText(lane.locator('.lane-builder select[aria-label="Add a condition"]'), 'After these quests (finished)');
    await pick(page, lane.locator('.cb-row').last(), 'Saigord', { part: true });
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Oongka', { source: 'Game' });
    await studio.saved();
    const picks = { missionsDone: [], questsActive: [] };
    for (let round = 0; round < 4; round++) {
      // 1. a condition row in "Only if…" or a part of a quest in "After finishing", picked with the mouse
      const label = 'While these quests are in progress';
      const field = round % 2 ? 'questsActive' : 'missionsDone';
      let row = storyPicker(page, 0);
      if (round % 2) {
        row = onlyIf(page).locator('.extra').filter({ has: page.locator('.lbl', { hasText: label }) });
        if (!(await row.count())) row = await addCondition(page, label);
      }
      // 2. something that changes the packs from this page (a rotation), and a change made outside the page (a script)
      if (round === 1) {
        const opts = await editor(page).locator('select[aria-label="Put it in a rotation"] option').evaluateAll(os => os.map(o => o.value + '=' + o.textContent));
        expect(opts.join(' | '), 'the rotation made outside the page is offered').toContain(rid);
        await editor(page).locator('select[aria-label="Put it in a rotation"]').selectOption(rid);
        await studio.expectToast(/Put into/);
      }
      if (round === 2) await scriptChange(studio, other);
      const k = await pick(page, row, round % 2 ? 'Halted' : 'Defeat', { nth: round, part: !(round % 2) });
      picks[field].push(k);
      // 3. the way's condition, picked again while the rest is being saved
      if (round === 0) await pick(page, lane.locator('.cb-row').last(), 'Defeat', { nth: 3, part: true });
      // 4. wait past the page's check for outside changes (every 4 s), then the pick must still be there
      await studio.saved();
      await page.waitForTimeout(4500);
      await expect(row.locator('.kchip .id', { hasText: new RegExp('^' + k + '$') })).toBeVisible();
      expect((whenInFile(studio, id)[field] || []).map(String)).toEqual(picks[field]);
      // 5. away to the other dialogue and back
      if (round === 3) {
        await page.locator('.clist .citem', { hasText: 'E2E long other' }).click();
        // what the "script" changed is shown without a refresh
        await expect(editor(page).locator('textarea[placeholder^="Anything you want to remember"]')).toHaveValue(/changed by a script/);
        await page.locator('.clist .citem', { hasText: 'E2E long main' }).click();
        await expect(onlyIf(page).locator('.extra')).toHaveCount(1);
        await expect(storyPicker(page, 0).locator('.kchip.part')).toHaveCount(2);
      }
    }
    const bad = (await studio.toasts()).filter(t => /changed outside this page/.test(t.text));
    // exactly the two outside changes (the rotation made by the test's own call, and the "script"); none from the page's own saves
    expect(bad.length, bad.map(t => t.text).join('\n')).toBeLessThanOrEqual(2);
  });

  test('a change from outside arriving while a pick is being made keeps the pick and the open parts', async ({ page, studio }) => {
    const other = await studio.newDialogue('E2E race other ' + Date.now());
    const id = await studio.newDialogue('E2E race main ' + Date.now());
    // a line whose "Only if…" is open with a row just added and not filled yet
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'Oongka', { source: 'Game' });
    await topSteps(page).first().locator('button[aria-label="Only if…"]').click();
    const more = editor(page).locator('.step-more').first();
    await chooseByText(more.locator('select[aria-label="Add a condition"]'), 'After these quests (finished)');
    await expect(more.locator('.cb-row')).toHaveCount(2);
    await studio.saved();
    const row = storyPicker(page, 0);
    // hold back the page's reload of the dialogues, so the pick happens while it is on its way
    let release, held = new Promise(r => { release = r; }), seen;
    const reloadSeen = new Promise(r => { seen = r; });
    await page.route('**/api/conversations', async (route) => { if (route.request().method() === 'GET') { seen(); await held; } await route.continue(); });
    const all = await studio.api('GET', '/api/conversations');
    const c = all.items.find(x => x.id === other); c.notes = 'changed by a script ' + Date.now();
    await studio.api('PUT', `/api/conversations/${other}`, c);
    await reloadSeen;                       // the page noticed the outside change and is loading everything again
    const k = await pick(page, row, 'Saigord', { part: true });
    release();
    await page.unroute('**/api/conversations');
    await studio.expectToast(/changed outside this page/);
    await page.waitForTimeout(800);
    await expect(row.locator('.kchip .id', { hasText: new RegExp('^' + k + '$') })).toBeVisible();
    // the line's open "Only if…" (with its row not filled yet) is still there
    await expect(more.locator('.cb-row')).toHaveCount(2);
    await studio.saved();
    expect((whenInFile(studio, id).missionsDone || []).map(String)).toEqual([k]);
  });

  test('with the game running (its panel polled every 1.5 s) picks stick too', async ({ page, studio, st }) => {
    const game = plugin.run(st.bridge);
    try {
      const id = await studio.newDialogue('E2E game running ' + Date.now());
      await expect(page.locator('.pill')).toContainText('Game connected', { timeout: 10000 });
      const row = storyPicker(page, 0);
      for (let i = 0; i < 3; i++) {
        await pick(page, row, 'Defeat', { nth: i, part: true });
        await page.waitForTimeout(1700);
      }
      await studio.saved();
      expect((whenInFile(studio, id).missionsDone || []).length).toBe(3);
    } finally { game.stop(); }
  });
});
