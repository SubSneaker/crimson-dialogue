// "When someone says something" (CONTRACT.md 6s): what counts is picked by type, by voice, by exact line and from what was
// just heard in the running game; whoever it answers says game lines and custom lines, written for people added by name; what the game's file gets.
'use strict';
const { test, expect } = require('../fixtures');
const plugin = require('../plugin');
const { editor, useLine, topSteps, chooseByText } = require('../helpers');

const NPC_LINE = "You don't stand a chance now";

async function start(page, studio, name) {
  const id = await studio.newDialogue(name + ' ' + Date.now());
  const when = editor(page).locator('.card[data-tour=when]');
  await when.locator('label.field select').first().selectOption('line_heard');
  await studio.saved();
  return { id, when };
}

test.describe('when someone says something', () => {
  test('a fresh dialogue starts at 100 % without a wait; a chance set by hand stays', async ({ page, studio }) => {
    const { id, when } = await start(page, studio, 'E2E answers');
    const c = studio.convInFile(id);
    expect(c.chancePercent).toBe(100);
    expect(c.repeat).toMatchObject({ mode: 'always', cooldownMinutes: 0 });
    expect(c.trigger).toMatchObject({ kind: 'line_heard', remarks: [], voices: [], characters: [], lines: [], maxDistance: 25, stopLine: false });
    await expect(when.locator('.justheard')).toContainText('Play the game with this page open');
    await when.locator('label.field select').first().selectOption('combat_start');
    await when.locator('label.field select').first().selectOption('line_heard');
    await studio.saved();
    expect(studio.convInFile(id).chancePercent).toBe(100);
    const how = editor(page).locator('.card', { hasText: 'How likely, how often' });
    await how.locator('input[type=number]').first().fill('60');
    await when.locator('label.field select').first().selectOption('combat_start');
    await when.locator('label.field select').first().selectOption('line_heard');
    await studio.saved();
    expect(studio.convInFile(id).chancePercent).toBe(60);
  });

  test('the button of a type shows example lines while the mouse is on it or the keyboard reaches it', async ({ page, studio }) => {
    const { when } = await start(page, studio, 'E2E examples');
    const type = (t) => when.locator('.quick.chips button', { hasText: t });
    const pop = page.locator('.expop');
    await type('Outlaws pleading or cursing').hover();
    await expect(pop.locator('.expop-line')).toHaveCount(4);
    await expect(pop).toContainText('“What have I done to deserve this?”');
    await expect(pop).toContainText('different lines');
    expect(await type('Outlaws pleading or cursing').getAttribute('title')).toBeNull();
    // it is inside the window and does not lie on its own button
    const b = await type('Outlaws pleading or cursing').boundingBox(), r = await pop.boundingBox(), v = page.viewportSize();
    expect(r.x).toBeGreaterThanOrEqual(0); expect(r.x + r.width).toBeLessThanOrEqual(v.width);
    expect(r.y).toBeGreaterThanOrEqual(0); expect(r.y + r.height).toBeLessThanOrEqual(v.height);
    expect(r.y >= b.y + b.height || r.y + r.height <= b.y).toBe(true);
    await type('Beggars').hover();
    await expect(pop).toHaveCount(1);
    await expect(pop).toContainText('“Spare some coin?”');
    await type('Workers and customers at your camp').hover();
    await expect(pop).toContainText('all from the Charting the Unknown expansion');
    // a click still picks the type; away from the buttons it is gone
    await type('Beggars').click();
    await expect(type('Beggars')).toHaveAttribute('aria-pressed', 'true');
    await page.mouse.move(2, 2);
    await expect(pop).toHaveCount(0);
    await type('Beggars').focus();
    await page.keyboard.press('Tab');
    await expect(pop).toContainText('“Quality is guaranteed.”');
    await page.keyboard.press('Escape');
    await expect(pop).toHaveCount(0);
  });

  test('pick from what was just heard: this line, this character, this type; take them out again', async ({ page, studio, st }) => {
    const game = plugin.run(st.bridge);
    try {
      const { id, when } = await start(page, studio, 'E2E just heard');
      const rows = when.locator('.jh-row');
      await expect(rows).toHaveCount(2, { timeout: 15000 });
      const row = rows.first();
      await expect(row).toContainText('Righteous Inquisitor');
      await expect(row).toContainText('10 m away · in a fight');
      await row.locator('button', { hasText: 'This line' }).click();
      await row.locator('button', { hasText: 'Anything Righteous Inquisitor says' }).click();
      await row.locator('button', { hasText: 'Shouts during a fight' }).click();
      for (const b of await row.locator('button').all()) await expect(b).toBeDisabled();
      await expect(when.locator('.kchip', { hasText: 'almost done' })).toHaveCount(1);
      await studio.saved();
      expect(studio.convInFile(id).trigger).toMatchObject({ remarks: ['fight'], characters: [{ id: 1002232, name: 'Righteous Inquisitor' }],
        lines: ['aidialogstringinfogroup_battleing_01359'] });
      if (process.env.CDB_SHOT) await when.screenshot({ path: process.env.CDB_SHOT });
      // a scene's line the list does not know cannot be picked
      await expect(rows.nth(1)).toContainText('in a scene');
      await expect(rows.nth(1).locator('button', { hasText: 'This line' })).toBeDisabled();
      await when.locator('.kchip', { hasText: 'Righteous Inquisitor' }).locator('.x').click();
      await when.locator('.kchip', { hasText: 'almost done' }).locator('.x').click();
      await studio.saved();
      expect(studio.convInFile(id).trigger).toMatchObject({ remarks: ['fight'], characters: [], lines: [] });
      await expect(row.locator('button', { hasText: 'This line' })).toBeEnabled();
    } finally { game.stop(); }
  });

  // the author's Bastier, 2026-12-24: "Shouts during a fight" + Bastier could never go off, and nothing said so
  test('a type the picked person never says is dimmed, a start that can never go off says so; story lines during a fight fix it', async ({ page, studio }) => {
    const { id, when } = await start(page, studio, 'E2E boss');
    const type = (t) => when.locator('.quick.chips button', { hasText: t }), never = when.locator('.warn', { hasText: 'can never go off' });
    await type('Shouts during a fight').click();
    await expect(never).toHaveCount(0);
    await when.getByLabel('Who says it').fill('bastier');
    await when.locator('.kp-item', { has: page.locator('.kp-name', { hasText: /^Bastier$/ }) }).first().click();
    await expect(never).toHaveCount(1);
    await expect(never).toContainText('Bastier never says “Shouts during a fight”. What Bastier does say: story lines (');
    await expect(never).toContainText('Pick “Story lines during a fight” instead.');
    await studio.saved();
    await expect(never).toHaveCount(1);          // the check after saving does not say it a second time
    await expect(type('Shouts during a fight')).toHaveClass(/never/);
    await expect(type('Beggars')).toHaveClass(/never/);
    await expect(type('Story lines during a fight')).not.toHaveClass(/never/);
    await type('Beggars').hover();
    await expect(page.locator('.expop')).toContainText('Bastier never says any of these');
    await type('Story lines during a fight').hover();
    await expect(page.locator('.expop')).toContainText('“One of Azerian\'s pups, are you?”');
    await expect(page.locator('.expop')).toContainText('A cutscene in the middle of the fight does not count.');
    if (process.env.CDB_SHOT4) await page.screenshot({ path: process.env.CDB_SHOT4 });
    await type('Shouts during a fight').click();
    await type('Story lines during a fight').click();
    await expect(never).toHaveCount(0);
    await studio.saved();
    expect(studio.convInFile(id).trigger).toMatchObject({ remarks: ['story_fight'], voices: ['unique_bastier'] });
    await when.locator('.kchip', { hasText: 'Bastier' }).locator('.x').click();
    await expect(when.locator('.quick.chips button.never')).toHaveCount(0);
  });

  test('a rotation says it too; a plugin that does not know story lines yet is named', async ({ page, studio, st }) => {
    await studio.open('Rotations');
    await page.locator('.clist .list-title button', { hasText: 'New' }).click();
    await studio.expectToast(/Made a new rotation/);
    const ed = page.locator('section.editor'), type = (t) => ed.locator('.quick.chips button', { hasText: t });
    await chooseByText(ed.locator('label.field select').first(), 'When someone says something');
    await type('Threats, and shouts').click();
    await ed.getByLabel('Who says it').fill('bastier');
    await ed.locator('.kp-item', { has: page.locator('.kp-name', { hasText: /^Bastier$/ }) }).first().click();
    await expect(ed.locator('.heard-never')).toContainText('This start can never go off: Bastier never says');
    await type('Threats, and shouts').click();
    await type('Any story line').click();
    await expect(ed.locator('.heard-never')).toHaveCount(0);
    const old = ed.locator('.warn', { hasText: 'does not know “Any story line” yet' });
    await expect(old).toHaveCount(0);
    const game = plugin.run(st.bridge, { older: '0.5.1' });
    try { await expect(old).toHaveCount(1, { timeout: 15000 }); } finally { game.stop(); }
    await studio.saved();
  });

  test('the last line of a cutscene is found under Exact lines, by its words and who says it', async ({ page, studio }) => {
    const { id, when } = await start(page, studio, 'E2E after a cutscene');
    await expect(when).toContainText('use the start “When a cutscene ends”');
    const box = when.getByLabel('Exact lines');
    await box.fill('be careful nairah');
    const hit = when.locator('.kp-item', { hasText: 'Cutscene' }).filter({ hasText: 'Nairah' }).first();
    await expect(hit).toContainText('Be careful.');
    await hit.click();
    await expect(when.locator('.kchip', { hasText: 'Be careful.' })).toContainText('Nairah');
    await studio.saved();
    expect(studio.convInFile(id).trigger).toMatchObject({ kind: 'line_heard', lines: ['bloodcoronation_3350_dlc_npc_01_00031'], voices: [] });
  });

  test('whoever it answers speaks a game line and a line written for someone added by name, in place of theirs', async ({ page, studio }) => {
    const { id, when } = await start(page, studio, 'E2E back and forth');
    await when.locator('.quick.chips button', { hasText: 'Shouts during a fight' }).click();
    await when.locator('label.check', { hasText: 'Take the place of what they said' }).locator('input').check();
    await editor(page).locator('button', { hasText: /^Add a line/ }).first().click();
    await useLine(page, NPC_LINE);
    await studio.saved();
    let c = studio.convInFile(id);
    expect(c.steps[0].speaker).toBe('heard');
    await expect(topSteps(page).first().locator('.spk select')).toHaveValue('heard');
    await expect(topSteps(page).first().locator('.warn')).toHaveCount(0);
    // a new line of theirs
    await editor(page).locator('button', { hasText: /Write a (new )?line/ }).first().click();
    const dlg = page.locator('.modal, [role=dialog]').filter({ has: page.getByLabel('Who says it') }).last();
    const name = 'Alustin ' + Date.now();
    await dlg.getByLabel('Who says it').selectOption({ label: 'Add someone…' });
    const adding = page.locator('.modal.addperson');
    await adding.locator('input').fill(name);
    await adding.locator('input').press('Enter');
    await expect(adding).toHaveCount(0);
    await expect(dlg.getByLabel('Who says it')).toHaveValue('heard:' + name);
    await dlg.locator('textarea').first().fill('Then you will die tired!');
    await dlg.locator('button.primary').first().click();
    await expect(topSteps(page)).toHaveCount(2);
    await expect(topSteps(page).nth(1).locator('.recspeaker')).toHaveText(name);
    await studio.saved();
    c = studio.convInFile(id);
    expect(c.steps[1]).toMatchObject({ speaker: 'heard', voice: 'cdb_heard', soundFormat: 1 });
    expect(c.trigger.stopLine).toBe(true);
    // another start: nobody has said anything then
    await when.locator('label.field select').first().selectOption('combat_start');
    await expect(topSteps(page).first().locator('.warn')).toContainText('whoever this dialogue answers');
    // two people in one dialogue: said by the same one
    const two = await studio.api('POST', '/api/recordings/write', { speaker: 'heard:Someone else', caption: 'Me too.', pack: 'my_lines' });
    expect(two).toMatchObject({ speaker: 'heard', person: 'Someone else' });
  });

  test('characters are added to and taken off Character voices', async ({ page, studio }) => {
    await studio.open('Packs');
    await page.locator('.citem', { hasText: 'Voices (ElevenLabs)' }).click();
    await expect(page.locator('.vtabs button.on')).toHaveText('Account');      // where it opens with no key
    await page.locator('.vtabs button', { hasText: 'Character voices' }).click();
    const card = page.locator('.vcard', { hasText: 'Character voices' });
    const n = await card.locator('.vchar').count();
    await card.locator('button', { hasText: 'Add a character' }).click();
    const adding = page.locator('.modal.addperson');
    await adding.locator('input').fill('citizen');
    await adding.locator('.ap-row').first().click();
    await studio.expectToast(/is on the list/);
    await expect(card.locator('.vchar')).toHaveCount(n + 1);
    // the same name again is the same person; one of the three is found by name too
    await card.locator('button', { hasText: 'Add a character' }).click();
    await adding.locator('input').fill('DAMIANE');
    await adding.locator('button', { hasText: 'Add' }).last().click();
    await expect(card.locator('.vchar')).toHaveCount(n + 1);
    if (process.env.CDB_SHOT2) await page.screenshot({ path: process.env.CDB_SHOT2 });
    await card.locator('.vchar button[aria-label$="off the list"]:enabled').first().click();
    await expect(card.locator('.vchar')).toHaveCount(n);
  });

  test('a rotation can answer too, and a game line put into it is said by them', async ({ page, studio }) => {
    await studio.open('Rotations');
    await page.locator('.clist .list-title button', { hasText: 'New' }).click();
    await studio.expectToast(/Made a new rotation/);
    const ed = page.locator('section.editor');
    await chooseByText(ed.locator('label.field select').first(), 'When someone says something');
    await expect(ed.locator('.justheard')).toBeVisible();
    await studio.saved();
    await ed.locator('.sec-actions button', { hasText: /^\s*A line\s*$/ }).click();
    await useLine(page, NPC_LINE);
    const row = ed.locator('.members .member').first();
    await expect(row).toContainText(/Game line · (?!Kliff|Whoever)/);
    if (process.env.CDB_SHOT3) await ed.screenshot({ path: process.env.CDB_SHOT3 });
    // the line becomes a dialogue in its place, opened to add more lines to
    const rid = await page.evaluate(() => S.activeRotation);
    await row.locator('button', { hasText: 'Make it a dialogue' }).click();
    await studio.expectToast(/It has the line’s place in the rotation/);
    await expect(topSteps(page)).toHaveCount(1);
    const cid = await page.evaluate(() => S.activeConv);
    expect(studio.rotationInFile(rid).members).toEqual([{ type: 'conversation', id: cid }]);
    expect(studio.convInFile(cid).steps[0].speaker).toBe('heard');
    await expect(topSteps(page).first().locator('.warn')).toHaveCount(0);
  });
});
