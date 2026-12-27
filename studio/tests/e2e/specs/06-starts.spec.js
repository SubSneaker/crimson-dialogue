// "When does it start": every kind of start with its fields; putting the dialogue in a rotation and taking it out;
// "How likely, how often": chance, priority, once / up to N / always, the wait between plays.
'use strict';
const { test, expect } = require('../fixtures');
const { editor } = require('../helpers');
const { fillCondition, pick } = require('../pickers');

const NUMBERS = { minMinutes: '5', maxMinutes: '10', afterMinutes: '6', minSeconds: '20', maxSeconds: '40', x: '100', y: '20', z: '-300', radius: '30' };

test.describe('when does it start', () => {
  test('every kind of start, with its fields, is saved', async ({ page, studio }) => {
    test.setTimeout(300000);
    const id = await studio.newDialogue('E2E every start ' + Date.now());
    const when = editor(page).locator('.card[data-tour=when]');
    const select = when.locator('label.field select').first();
    const kinds = await select.locator('option').evaluateAll(os => os.map(o => o.value));
    const defs = await page.evaluate(() => S.info.triggers);
    expect(kinds.length).toBeGreaterThanOrEqual(20);
    for (const kind of kinds) {
      const def = defs.find(t => t.kind === kind);
      await select.selectOption(kind);
      // its help, and for a start with a guide of its own the link to it
      const linked = await page.evaluate((k) => !!GUIDE_OF_START[k], kind);
      await expect(when.locator('.small.muted').first()).toHaveText(def.help.trim() + (linked ? ' Show me how' : ''));
      const fields = when.locator('.fields > .field');
      // a field picked through another one (the parts of quests, in the quest field) has no field of its own
      const shown = def.fields.filter(f => !f.partOf);
      await expect(fields).toHaveCount(shown.length);
      for (let i = 0; i < shown.length; i++) {
        const fd = shown[i];
        if (fd.type === 'number') { await fields.nth(i).locator('input').fill(NUMBERS[fd.name] || '5'); continue; }
        // a field of the same name keeps what the start before had (entering → leaving a place): nothing to add
        if (await fields.nth(i).locator('.kchip').count()) continue;
        await fillCondition(page, fields.nth(i), fd);
        if (fd.parts && fd.type === 'keys') await pick(page, fields.nth(i), 'Staglord', { part: true });
      }
      if (kind === 'interval') await expect(when.locator('.plain')).toContainText('waits between 5 and 10 minutes');
      if (kind === 'near_point') await expect(when.locator('button', { hasText: 'Use where I stand in the game now' })).toBeDisabled();
      if (kind === 'interaction') {
        await expect(when.locator('.note')).toContainText('Petting support is unconfirmed');
        const action = fields.first().locator('select').first();
        for (const value of ['pet', 'pet_horse', 'pet_dog']) {
          await action.selectOption(value);
          await studio.saved();
          expect(studio.convInFile(id).trigger.interaction).toBe(value);
        }
      }
      await studio.saved();
      const t = studio.convInFile(id).trigger;
      expect(t.kind, kind).toBe(kind);
      for (const fd of def.fields) {
        if (fd.type === 'characters') continue;          // picked from what was just heard (21-heard.spec.js)
        const v = t[fd.name];
        expect(v !== undefined && v !== null && !(Array.isArray(v) && !v.length), `${kind}.${fd.name}`).toBe(true);
      }
    }
  });

  test('put it in a rotation (an existing one and a new one), and take it out', async ({ page, studio }) => {
    const name = 'E2E in rotation ' + Date.now();
    const id = await studio.newDialogue(name);
    const join = editor(page).locator('select[aria-label="Put it in a rotation"]');
    const rname = 'E2E rotation for ' + Date.now();
    page.answer((d) => d.accept(rname));
    await join.selectOption('__new');
    await studio.expectToast(new RegExp('Made the rotation “' + rname + '”'));
    const inrot = editor(page).locator('.inrot');
    await expect(inrot).toContainText(rname);
    await expect(editor(page).locator('.card[data-tour=onlyif]')).toHaveClass(/on/);
    const rid = await page.evaluate((n) => S.rotations.find(r => r.name === n).id, rname);
    expect(studio.rotationInFile(rid).members).toEqual([{ type: 'conversation', id }]);
    // the link opens the rotation; back, and into a second (existing) rotation
    await inrot.locator('a', { hasText: rname }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Rotations');
    await expect(page.locator('.editor .title input[aria-label="Rotation name"]')).toHaveValue(rname);
    await page.locator('.editor .members a', { hasText: name }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    const other = await page.evaluate((r) => S.rotations.find(x => x.id !== r && !x.readOnly).id, rid);
    await join.selectOption(other);
    await studio.expectToast(/Put into/);
    await expect(inrot.locator('button', { hasText: /^Take it out of/ })).toHaveCount(2);
    await inrot.locator('button', { hasText: 'Take it out of “' + rname + '”' }).click();
    await studio.expectToast(/Taken out of/);
    await inrot.locator('button', { hasText: /^Take it out of/ }).click();
    await studio.expectToast(/Taken out of/);
    await expect(inrot).toHaveCount(0);
    expect(studio.rotationInFile(rid).members || []).toEqual([]);
  });

  test('how likely, how often: chance, priority, once / up to N / always, the wait', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E how often ' + Date.now());
    const often = editor(page).locator('.card[data-tour=often]');
    await often.locator('input[type=number]').first().fill('30');
    await often.locator('.field.prio input').fill('7');
    await often.locator('label.check', { hasText: 'Once per playthrough' }).locator('input').check();
    await studio.saved();
    let c = studio.convInFile(id);
    expect([c.chancePercent, c.priority, c.repeat.mode]).toEqual([30, 7, 'once']);
    await often.locator('label.check', { hasText: 'times per playthrough' }).locator('input[type=number]').fill('3');
    await expect(often.locator('label.check', { hasText: 'times per playthrough' }).locator('input[type=radio]')).toBeChecked();
    await often.locator('label.field', { hasText: 'And at least this many minutes' }).locator('input').fill('15');
    await studio.saved();
    c = studio.convInFile(id);
    expect([c.repeat.mode, c.repeat.times, c.repeat.cooldownMinutes]).toEqual(['limited', 3, 15]);
    // the slider moves the chance too
    await often.locator('input[type=range]').fill('55');
    await studio.saved();
    expect(studio.convInFile(id).chancePercent).toBe(55);
    // a mistake is said in red under the field, and nothing is saved
    await often.locator('.field.prio input').fill('5000');
    await expect(editor(page).locator('.title .saved')).toHaveText(/fixing|red notes/, { timeout: 10000 });
    await expect(often.locator('.field.prio .err')).toBeVisible();
    expect(studio.convInFile(id).priority).toBe(7);
    await often.locator('.field.prio input').fill('2');
    await studio.saved();
    expect(studio.convInFile(id).priority).toBe(2);
  });
});
