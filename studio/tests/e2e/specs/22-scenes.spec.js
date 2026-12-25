// "Only during these scenes of the game" (CONTRACT.md 6t): picking a scene with its preview (which quest, who is in it,
// where, what is said), the kinds, the scenes just seen in the running game, and what the dialogue then says and saves.
// And the start "When a cutscene ends" (6u): one cutscene of a scene, with only its own lines.
'use strict';
const { test, expect } = require('../fixtures');
const plugin = require('../plugin');
const { editor } = require('../helpers');
const { humanClick } = require('../pickers');

const BEATRICE = 'cd_seq_quest_bloodcoronation_3350_dlc';

async function condition(page, studio, name) {
  const id = await studio.newDialogue(name + ' ' + Date.now());
  const when = editor(page).locator('.card[data-tour=when]');
  await when.locator('label.field select').first().selectOption('combat_start');
  const only = editor(page).locator('.card[data-tour=onlyif]');
  await only.locator('select[aria-label="Add a condition"]').selectOption('duringScenes');
  const field = only.locator('.sf').filter({ hasText: 'Only during these scenes of the game' }).last();
  await expect(field).toBeVisible();
  return { id, when, field };
}
const shot = async (loc, name) => { if (process.env.SHOTS) await loc.screenshot({ path: process.env.SHOTS + '/' + name + '.png' }); };

test.describe('only during these scenes of the game', () => {
  test('found by what happens in it, previewed, picked, shown again in the dialogue', async ({ page, studio }) => {
    const { id, field } = await condition(page, studio, 'E2E in the scene');
    const box = field.locator('.kp-box input').first();
    await box.click();
    await expect(field.locator('.kp-count')).toContainText(/1,\d\d\d scenes/);
    await box.fill('beatrice azerian');
    const row = field.locator('.kp-item', { hasText: 'Discover Beatrice Azerian' });
    await expect(row).toContainText('Cutscene and fight · “Traitor” · ');
    await row.hover();
    const info = field.locator('.kp-info');
    for (const t of ['Part of “Traitor”', 'Chapter 8', 'Defeat Bastier\'s men.', 'Who is in it', 'Naira', 'Demeniss', 'Beatrice!!', 'While the cutscene plays nothing starts'])
      await expect(info).toContainText(t);
    await expect(info.locator('canvas')).toBeVisible();
    await shot(page, 'scene-picker');
    await humanClick(page, row);
    await studio.saved();
    expect(studio.convInFile(id).when.duringScenes).toEqual([BEATRICE]);
    await expect(field.locator('.kchip')).toContainText('Discover Beatrice Azerian');
    await expect(editor(page)).toContainText('during “Discover Beatrice Azerian\'s Corpse”');
    const about = editor(page).locator('details.memsaid', { hasText: 'What happens in the scene it plays in' });
    await about.locator('summary').click();
    await expect(about).toContainText('Damiane, you alright?');
    await shot(about, 'scene-in-dialogue');
    await field.locator('.kchip .x').click();
    await studio.saved();
    expect(studio.convInFile(id).when.duringScenes || []).toEqual([]);
    await expect(about).toHaveCount(0);
  });

  test('narrowed by kind; a scene is found by the words said in it', async ({ page, studio }) => {
    const { field } = await condition(page, studio, 'E2E kinds');
    await field.locator('.kp-box input').first().click();
    await field.locator('.kp-filters button', { hasText: /^Fights$/ }).click();
    await expect(field.locator('.kp-count')).toContainText(/^\s*\d{3} scenes/);
    for (const t of await field.locator('.kp-item .muted').allInnerTexts()) expect(t).toMatch(/^Fight · /);
    await field.locator('.kp-filters button', { hasText: 'Every kind' }).click();
    await expect(field.locator('.kp-filters')).not.toContainText('Show all');
    await field.locator('.kp-box input').first().fill('stopping bastier comes first');
    await expect(field.locator('.kp-item').first().locator('mark').first()).toBeVisible();
    await expect(field.locator('.kp-item').first()).toContainText('Discover Beatrice');
    await field.locator('.kp-box input').first().fill('zzzz nothing');
    await expect(field.locator('.kp-msg')).toContainText('Nothing matches. Try fewer words.');
  });

  test('picked from what just ran in the game; the game page names the scene', async ({ page, studio, st }) => {
    const game = plugin.run(st.bridge);
    try {
      const { id, field } = await condition(page, studio, 'E2E just seen');
      await field.locator('.kp-box input').first().click();
      const seen = field.locator('.kp-seen');
      await expect(seen).toContainText('Just seen in your game', { timeout: 15000 });
      await expect(seen.locator('button')).toHaveCount(2);
      await seen.locator('button', { hasText: 'Demeniss Prison' }).click();
      await studio.saved();
      expect(studio.convInFile(id).when.duringScenes).toEqual(['cd_seq_quest_bloodcoronation_1500']);
      await page.locator('[data-tour=game-pill]').click();
      await expect(page.locator('.kv', { hasText: 'Scene' }).first()).toContainText('“Discover Beatrice Azerian\'s Corpse”');
    } finally { game.stop(); }
  });
});

async function afterCutscene(page, studio, name) {
  const id = await studio.newDialogue(name + ' ' + Date.now());
  const when = editor(page).locator('.card[data-tour=when]');
  await when.locator('label.field select').first().selectOption('cutscene_ended');
  const field = when.locator('.sf').filter({ hasText: 'Cutscenes (any of them; empty = any cutscene)' }).last();
  await expect(field).toBeVisible();
  return { id, when, field };
}

test.describe('when a cutscene ends', () => {
  test('one cutscene of a scene: found, previewed with its own lines, picked, shown again in the dialogue', async ({ page, studio }) => {
    const { id, field } = await afterCutscene(page, studio, 'E2E after the cutscene');
    await studio.saved();
    expect(studio.convInFile(id).trigger).toEqual({ kind: 'cutscene_ended', cutscenes: [] });
    await expect(editor(page)).toContainText('Right after any cutscene');
    const box = field.locator('.kp-box input').first();
    await box.click();
    await expect(field.locator('.kp-count')).toContainText(/1,3\d\d cutscenes/);
    await expect(field.locator('.kp-filters')).toHaveCount(0);
    await box.fill('beatrice azerian');
    const row = field.locator('.kp-item', { hasText: 'Corpse – 2nd cutscene' });
    await expect(row).toContainText('2nd of 2 cutscenes, after a fight · “Traitor” · ');
    await expect(row).toContainText('Damiane, you alright?');
    await row.hover();
    const info = field.locator('.kp-info');
    for (const t of ['2nd of 2 cutscenes, after a fight', 'Part of “Traitor”', 'Naira', 'Demeniss', 'Be careful.', 'your dialogue starts once it is over, watched or skipped.'])
      await expect(info).toContainText(t);
    await expect(info).not.toContainText('Beatrice!!');                       // that is said in the 1st
    await expect(info.locator('canvas')).toBeVisible();
    await shot(page, 'cutscene-picker');
    await humanClick(page, row);
    await studio.saved();
    expect(studio.convInFile(id).trigger).toEqual({ kind: 'cutscene_ended', cutscenes: [BEATRICE + '#2'] });
    await expect(field.locator('.kchip')).toContainText('Corpse – 2nd cutscene');
    await expect(editor(page)).toContainText('Right after “Discover Beatrice Azerian\'s Corpse – 2nd cutscene”');
    const about = editor(page).locator('details.memsaid', { hasText: 'What happens in the cutscene it follows' });
    await about.locator('summary').click();
    await expect(about).toContainText('Damiane, you alright?');
    await expect(about).not.toContainText('Beatrice!!');
    await shot(editor(page), 'cutscene-in-dialogue');
    await page.reload();
    await expect(editor(page).locator('.card[data-tour=when] .kchip')).toContainText('Corpse – 2nd cutscene');
  });

  test('found by what is said in it; a silent one says so; one that is the only one of its scene', async ({ page, studio }) => {
    const { id, field } = await afterCutscene(page, studio, 'E2E silent cutscene');
    const box = field.locator('.kp-box input').first();
    await box.click();
    await box.fill('stopping bastier comes first');
    await expect(field.locator('.kp-item').first().locator('mark').first()).toBeVisible();
    await expect(field.locator('.kp-item').first()).toContainText('Corpse – 2nd cutscene');
    await box.fill('marni airship');
    const row = field.locator('.kp-item', { hasText: "Marni's Airship" }).first();
    await expect(row).toContainText('No one speaks in it');
    await row.hover();
    await expect(field.locator('.kp-info')).toContainText('No one speaks in this cutscene.');
    await humanClick(page, row);
    await studio.saved();
    expect(studio.convInFile(id).trigger.cutscenes).toEqual(['cd_boss_airplane_9000']);
    await expect(editor(page)).toContainText("Right after the cutscene “Marni's Airship”");
    await box.click();
    await box.fill('zzzz nothing');
    await expect(field.locator('.kp-msg')).toContainText('Nothing matches. Try fewer words.');
  });

  test('picked from the cutscenes that just ended in the game', async ({ page, studio, st }) => {
    const game = plugin.run(st.bridge);
    try {
      const { id, field } = await afterCutscene(page, studio, 'E2E just ended');
      await field.locator('.kp-box input').first().click();
      const seen = field.locator('.kp-seen');
      await expect(seen).toContainText('Just seen in your game', { timeout: 15000 });
      await expect(seen.locator('button')).toHaveText([/Corpse – 1st cutscene/, /Marni's Airship/]);
      await seen.locator('button').first().click();
      await studio.saved();
      expect(studio.convInFile(id).trigger.cutscenes).toEqual([BEATRICE + '#1']);
    } finally { game.stop(); }
  });
});
