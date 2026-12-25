// Every condition in "+ Add a condition…", in the three places it is offered: the dialogue's own "Only if…", a line's
// "Only if…" and a way of a branch. Each is added, filled the way a person does (picker, chips, times, flags…), saved
// (checked in the sandbox's pack.json) and removed again.
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, topSteps, chooseByText } = require('../helpers');
const { fillCondition, pick } = require('../pickers');

const onlyIf = (page) => editor(page).locator('.card[data-tour=onlyif]');
const conditionsOf = (page) => page.evaluate(() => S.info.conditions);
// a row's label exactly ("The weather is" is not "The weather is NOT"; a boss row also has its ? mark)
const exact = (label) => new RegExp('^\\s*' + label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*\\??\\s*$');
const filled = (v) => v !== undefined && v !== null && !(Array.isArray(v) && !v.length) && v !== '' && v !== false;

// at least three drawn areas, so 'inside' and 'not inside' can take different ones
async function enoughAreas(studio) {
  await studio.open();
  const have = (await studio.api('GET', '/api/areas')).items.map(a => a.name);
  for (const n of ['E2E area east', 'E2E area west']) if (!have.includes(n)) await studio.api('POST', '/api/areas', { name: n, shape: 'circle', center: [n.endsWith('east') ? 500 : -500, 0], radius: 40 });
  await studio.open();
}

test.describe('every condition', () => {
  test('the dialogue\'s own "Only if…": every condition added, filled, saved and removed', async ({ page, studio }) => {
    test.setTimeout(300000);
    await enoughAreas(studio);
    const other = await studio.newDialogue('E2E counted top ' + Date.now());
    const id = await studio.newDialogue('E2E every condition ' + Date.now());
    const defs = await conditionsOf(page);
    const select = onlyIf(page).locator('select[aria-label="Add a condition"]');
    const allVals = await select.locator('option').evaluateAll(os => os.map(o => o.value).filter(Boolean));
    expect(allVals).toContain('var');
    expect(allVals).toContain('played:this');
    expect(allVals).toContain('played:other');
    const names = allVals.filter(v => !['var', 'played:this', 'played:other'].includes(v));
    expect(names.length).toBeGreaterThanOrEqual(17);
    // missions are picked as parts of quests, in the quest rows (and in "After finishing" / "Before finishing")
    expect(names.filter(n => n.startsWith('missions'))).toEqual([]);
    for (const name of names) {
      const cd = defs.find(d => d.name === name);
      await select.selectOption(name);
      const row = onlyIf(page).locator('.extra').filter({ has: page.locator('.sf > .lbl', { hasText: exact(cd.label) }) }).first();
      await expect(row, cd.label).toBeVisible();
      await fillCondition(page, row.locator('.sf').first(), cd);
      // a part shown inside the row (the tick "watched to the end" of the Visione memory), or picked in the row's own
      // field (the parts of quests in a quest field: triggers.json "parts")
      for (const part of defs.filter(d => d.partOf === name)) {
        if (cd.parts === part.name) await pick(page, row.locator('.sf').first(), 'Defeat', { part: true });
        else await fillCondition(page, row.locator('.sf.part').filter({ hasText: part.label }), part);
        await studio.saved();
        expect(filled(studio.convInFile(id).when[part.name]), `${part.label} is saved`).toBe(true);
      }
      await studio.saved();
      expect(filled(studio.convInFile(id).when[name]), `${cd.label} is saved`).toBe(true);
    }
    // variable and played-count conditions in top-level "Only if…"
    await select.selectOption('var');
    const varRow = onlyIf(page).locator('.extra').filter({ has: page.locator('input[aria-label="Variable name"]') }).last();
    await varRow.locator('input[aria-label="Variable name"]').fill('e2e_top_var');
    await varRow.locator('select[aria-label="How to compare"]').selectOption('>');
    await varRow.locator('input[aria-label="Value to compare with"]').fill('2');
    await select.selectOption('played:this');
    const playedThisRow = onlyIf(page).locator('.extra').filter({ has: page.locator('select[aria-label="Which dialogue"]') }).last();
    await playedThisRow.locator('select[aria-label="How to compare"]').selectOption('=');
    await playedThisRow.locator('input[aria-label="How many times"]').fill('1');
    await select.selectOption('played:other');
    const playedOtherRow = onlyIf(page).locator('.extra').filter({ has: page.locator('select[aria-label="Which dialogue"]') }).last();
    await playedOtherRow.locator('select[aria-label="Which dialogue"]').selectOption(other);
    await studio.saved();
    const savedWhen = studio.convInFile(id).when || {};
    expect(savedWhen.vars).toEqual([{ var: 'e2e_top_var', is: '>', value: 2 }]);
    expect(savedWhen.played).toEqual([{ played: 'this', is: '=', value: 1 }, { played: other, is: '>=', value: 1 }]);
    await expect(editor(page).locator('p.summary')).toContainText('only');
    await expect(editor(page).locator('p.summary')).toContainText('e2e_top_var');
    // and each removed again
    await varRow.locator('button', { hasText: 'Remove this condition' }).click();
    await playedOtherRow.locator('button', { hasText: 'Remove this condition' }).click();
    await playedThisRow.locator('button', { hasText: 'Remove this condition' }).click();
    await studio.saved();
    expect((studio.convInFile(id).when || {}).vars).toBeUndefined();
    expect((studio.convInFile(id).when || {}).played).toBeUndefined();
    for (const name of names) {
      const cd = defs.find(d => d.name === name);
      const row = onlyIf(page).locator('.extra').filter({ has: page.locator('.sf > .lbl', { hasText: exact(cd.label) }) }).first();
      await row.locator('button', { hasText: 'Remove this condition' }).click();
      await expect(row).toHaveCount(0);
      await studio.saved();
      expect(filled((studio.convInFile(id).when || {})[name]), `${cd.label} is removed`).toBe(false);
    }
  });

  for (const where of ['line', 'way']) {
    test(`a ${where === 'line' ? 'line\'s "Only if…"' : 'way of a branch'}: every condition, variables, how often it played, groups`, async ({ page, studio }) => {
      test.setTimeout(300000);
      await enoughAreas(studio);
      const other = await studio.newDialogue('E2E counted ' + Date.now());
      const id = await studio.newDialogue(`E2E ${where} conditions ` + Date.now());
      let builder;
      if (where === 'line') {
        await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
        await useLine(page, 'Kliff', { source: 'Game' });
        await topSteps(page).first().locator('button[aria-label="Only if…"]').click();
        builder = editor(page).locator('.step-more .cb').first();
        // a line starts with nothing or with its speaker; take that out first
        while (await builder.locator('> .cb-rows > .cb-row').count()) await builder.locator('> .cb-rows > .cb-row').first().locator('> .cb-x').click();
      } else {
        await editor(page).locator('.step-foot button', { hasText: 'Add a branch' }).click();
        builder = editor(page).locator('.branch .lane').first().locator('.lane-builder .cb').first();
      }
      const defs = await conditionsOf(page);
      const select = builder.locator('> .cb-add select[aria-label="Add a condition"]');
      const values = await select.locator('option').evaluateAll(os => os.map(o => o.value).filter(v => v.startsWith('w:')));
      expect(values.length).toBeGreaterThanOrEqual(20);
      const rows = builder.locator('> .cb-rows > .cb-row');
      for (const v of values) {
        const cd = defs.find(d => d.name === v.slice(2));
        await select.selectOption(v);
        const row = rows.last();
        await expect(row.locator('.sf > .lbl, .sf label.check').first()).toContainText(cd.label);
        await fillCondition(page, row.locator('.sf').first(), cd);
        await expect(builder.locator('> .cb-says')).not.toContainText('Nothing picked');
      }
      // a variable, how often this and another dialogue played, a group with one inside
      await select.selectOption('var');
      await rows.last().locator('input[aria-label="Variable name"]').fill('e2e_count');
      await rows.last().locator('select[aria-label="How to compare"]').selectOption('>');
      await rows.last().locator('input[aria-label="Value to compare with"]').fill('2');
      await select.selectOption('played:this');
      await rows.last().locator('select[aria-label="How to compare"]').selectOption('=');
      await rows.last().locator('input[aria-label="How many times"]').fill('2');
      await select.selectOption('played:other');
      await rows.last().locator('select[aria-label="Which dialogue"]').selectOption(other);
      await select.selectOption('group:none');
      const inner = rows.last().locator('.cb.nested');
      await inner.locator('select[aria-label="Add a condition"]').selectOption('w:combat');
      await fillCondition(page, inner.locator('.cb-row').last().locator('.sf').first(), defs.find(d => d.name === 'combat'));
      for (const mode of ['Any of these', 'None of these', 'All of these']) {
        await builder.locator('> .cb-head .cb-mode button', { hasText: mode }).click();
        await expect(builder.locator('> .cb-head .cb-mode button.on')).toHaveText(mode);
      }
      await expect(builder.locator('> .cb-says')).toContainText('So:');
      await studio.saved();
      const c = studio.convInFile(id);
      const cond = JSON.stringify(where === 'line' ? c.steps[0].if : c.steps.find(s => s.type === 'branch').branches[0].if);
      for (const v of values) expect(cond, v).toContain('"' + v.slice(2) + '"');
      expect(cond).toContain('"var":"e2e_count"');
      expect(cond).toContain('"played":"this"');
      expect(cond).toContain('"played":"' + other + '"');
      expect(cond).toContain('"not"');
      if (where === 'way') await expect(editor(page).locator('.branch .lane').first().locator('.lane-head .eyebrow')).toHaveText('If');
      // remove every row but one, then (a line) turn "Only if…" off
      while (await rows.count() > 1) await rows.last().locator('> .cb-x').click();
      await studio.saved();
      const c2 = studio.convInFile(id);
      const left = JSON.stringify(where === 'line' ? c2.steps[0].if : c2.steps.find(s => s.type === 'branch').branches[0].if);
      expect(left).not.toContain('e2e_count');
      if (where === 'line') {
        await editor(page).locator('.step-more button', { hasText: 'Turn “Only if…” off' }).click();
        await studio.saved();
        expect(studio.convInFile(id).steps[0].if).toBeUndefined();
      }
    });
  }
});
