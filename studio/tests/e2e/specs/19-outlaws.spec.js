// Packs > Outlaw scripts (outlaws.py): collapsible context card, collapsible dialogue accordions using the actual
// DialogueEditor (StepList, Write a line, Add a line, Add a branch, per-line Only if / Change a variable, full starts
// & conditions, Story window, PlayWhere, chance/repeat, variables), accordion-like + bar to add more dialogues per
// outlaw, and all new lines/dialogues saved under the "Outlaws" pack by default.
'use strict';
const { test, expect } = require('../fixtures');

const outlaw = async (studio, name) => (await studio.api('GET', '/api/outlaws')).items.find(r => r.name === name);

async function openOutlaw(page, name) {
  const pane = page.locator('.outlaw');
  await pane.getByRole('searchbox').fill(name);
  await expect(pane.locator('h2')).toHaveText(name);
  return pane;
}

test.describe('Outlaw scripts', () => {
  test('shows game context, adopts suggestion into Outlaws pack with real DialogueEditor, and never calls ElevenLabs by itself', async ({ page, studio }) => {
    let requests = 0;
    await page.route('**/api/voice/generate', route => { requests++; return route.abort(); });
    await studio.open('Packs');
    await page.locator('.outlaw-link').click();
    const pane = page.locator('.outlaw');
    await expect(pane.locator('nav button')).toHaveCount(58);

    await openOutlaw(page, 'Wolfe');
    const ctx = pane.locator('.outlaw-context');
    await expect(ctx.locator('.oc-notice blockquote')).toContainText('wild boar hide');
    await expect(ctx.locator('.oc-notice')).toContainText('Last seen: Volstein Ruins');
    await expect(ctx.locator('.oc-steps li.here')).toContainText('Apprehend the outlaw');

    // adopt the suggested script into the Outlaws pack -> opens actual DialogueEditor inside the accordion
    await pane.locator('.outlaw-acc.suggestion').getByRole('button', { name: /Create in “Outlaws”/ }).first().click();
    const acc = pane.locator('.outlaw-acc:not(.suggestion)').first();
    await expect(acc).toBeVisible();
    await expect(acc.locator('.outlaw-acc-head .tag')).toHaveText('Outlaws');
    // actual DialogueEditor controls are rendered inside the accordion: StepList, Write a line, Add a line, Add a branch
    const ed = acc.locator('.editor.embedded');
    await expect(ed).toBeVisible();
    await expect(ed.locator('[data-tour=steps]')).toBeVisible();
    await expect(ed.getByRole('button', { name: 'Write a line' }).first()).toBeVisible();
    await expect(ed.getByRole('button', { name: 'Add a line' }).first()).toBeVisible();
    await expect(ed.getByRole('button', { name: 'Add a branch' })).toBeVisible();
    await expect(ed.getByRole('button', { name: 'Make the missing voices…' })).toBeVisible();
    // Saved in Outlaws pack by default
    await expect(ed.locator('.pack select')).toHaveValue('outlaws');
    // StepList shows Wolfe's line and supports per-line Only if / Change a variable / Add a branch
    await expect(ed.locator('.step')).toHaveCount(1);
    await ed.locator('.step').first().getByRole('button', { name: 'Only if…' }).click();
    await expect(ed.locator('.saved')).toContainText('Saved');
    await ed.getByRole('button', { name: 'Add a branch' }).click();
    await expect(ed.locator('.branch')).toHaveCount(1);
    if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/outlaw-acc-1.png', fullPage: true });

    // minimize and re-expand the dialogue accordion
    await acc.locator('.outlaw-acc-head').click();
    await expect(acc.locator('.editor.embedded')).toHaveCount(0);
    await acc.locator('.outlaw-acc-head').click();
    await expect(acc.locator('.editor.embedded')).toBeVisible();

    // phone width fits without horizontal overflow
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await pane.evaluate(e => e.scrollWidth <= e.clientWidth + 1)).toBeTruthy();
    await page.setViewportSize({ width: 1280, height: 800 });

    // reviewed toggle persists
    await pane.getByLabel('Reviewed', { exact: true }).check();
    await expect.poll(async () => (await outlaw(studio, 'Wolfe')).reviewed).toBe(true);
    await pane.getByLabel('Reviewed', { exact: true }).uncheck();
    await expect.poll(async () => (await outlaw(studio, 'Wolfe')).reviewed).toBe(false);

    // special quest warning on Nabila
    await openOutlaw(page, 'Nabila');
    await expect(pane.locator('.outlaw-context .warn-text')).toContainText('quest of its own');
    expect(requests).toBe(0);
  });

  test('accordion + bar adds multiple dialogues per outlaw in Outlaws pack with full DialogueEditor rules', async ({ page, studio }) => {
    await page.goto(studio.base + '/?direct=1#outlaws');
    const pane = await openOutlaw(page, 'Henrik');
    // add first dialogue via the accordion + bar ("On the way back")
    await pane.locator('.outlaw-acc-add-btn').click();
    await pane.locator('.outlaw-moment-picks').getByRole('button', { name: 'On the way back' }).click();
    await expect(pane.locator('.outlaw-acc:not(.suggestion)')).toHaveCount(1);
    const first = pane.locator('.outlaw-acc:not(.suggestion)').first();
    const ed1 = first.locator('.editor.embedded');
    await expect(ed1.locator('.pack select')).toHaveValue('outlaws');
    // edit conditions using the actual DialogueEditor controls
    const onlyIf = ed1.locator('.card[data-tour=onlyif]');
    const carry = onlyIf.locator('.extra').filter({ hasText: 'Transporting an outlaw' });
    await expect(carry.locator('select').first()).toHaveValue('mount');
    await carry.locator('input[type=number]').fill('30');
    await onlyIf.getByLabel('Add a condition').selectOption('dayPhaseIs');
    await onlyIf.locator('.extra').filter({ hasText: 'It is this part of the day' }).getByRole('button', { name: /^Night/ }).click();
    await expect(ed1.locator('.saved')).toContainText('Saved');

    // add a second dialogue to the same outlaw via the accordion + bar ("After the fact (with companions)")
    await pane.locator('.outlaw-acc-add-btn').click();
    await pane.locator('.outlaw-moment-picks').getByRole('button', { name: /After the fact/ }).click();
    await expect(pane.locator('.outlaw-acc:not(.suggestion)')).toHaveCount(2);
    // first accordion is now minimized while the newly added second accordion is expanded
    await expect(first.locator('.editor.embedded')).toHaveCount(0);
    const second = pane.locator('.outlaw-acc:not(.suggestion)').nth(1);
    await expect(second.locator('.editor.embedded')).toBeVisible();
    await expect(second.locator('.outlaw-acc-head .tag')).toHaveText('Outlaws');
    if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/outlaw-acc-2.png', fullPage: true });

    // persists across reload
    await page.reload();
    await openOutlaw(page, 'Henrik');
    await expect(pane.locator('.outlaw-acc:not(.suggestion)')).toHaveCount(2);
    const r = await outlaw(studio, 'Henrik');
    expect(r.conversationIds).toHaveLength(2);
    const conv1 = studio.convInFile(r.conversationIds[0]);
    expect(conv1.pack).toBe('outlaws');
    expect(conv1.when).toMatchObject({ bountyCarry: 'mount', bountyMaxDistance: 30, dayPhaseIs: ['night'] });
  });

  test('the outlaw condition saves its own radius and carrier on the Dialogues tab', async ({ page, studio }) => {
    const { editor } = require('../helpers');
    await studio.open();
    const id = await studio.newDialogue('Outlaw range ' + Date.now());
    const onlyIf = editor(page).locator('.card[data-tour=onlyif]');
    await onlyIf.getByLabel('Add a condition').selectOption('bountyCarry');
    const row = onlyIf.locator('.extra').filter({ hasText: 'Transporting an outlaw' }).first();
    await row.locator('select').first().selectOption('mount');
    const radius = row.locator('input[type=number]');
    await expect(radius).toHaveValue('10');
    await radius.fill('30');
    await studio.saved();
    expect(studio.convInFile(id).when).toMatchObject({ bountyCarry: 'mount', bountyMaxDistance: 30 });
  });
});
