// What a rotation does when the one it lands on can't play (web tool 0.8.2, CONTRACT.md 6m): the choice on the Rotations
// tab ("Pick another one right away", the default, or "Play nothing until the next time"), the rotation's sentence and the
// explanations that follow it, saved and still there after the page is loaded again; with a plugin before 0.9.1 one short
// note under the choice, with the current plugin none.
'use strict';
const { test, expect } = require('../fixtures');
const { editor } = require('../helpers');
const plugin = require('../plugin');

const WAIT_WORDS = '; if the one it lands on can’t play, nothing plays until the next time.';
const OLD_NOTE = 'The plugin last seen in your game still picks another one right away, until the Crimson Dialogue plugin is updated.';

// a pack of its own for each test, so what other tests leave behind (a rotation holding a whole pack) never touches it
const freshPack = async (studio, name) => (await studio.api('POST', '/api/packs', { name })).item.id;

async function openRotation(page, studio, name) {
  await studio.open('Rotations');
  await page.locator('.clist .citem', { hasText: name }).first().click();
  await expect(editor(page).locator('.title input[aria-label="Rotation name"]')).toHaveValue(name);
}
const howCard = (page) => editor(page).locator('.card', { has: page.locator('h3', { hasText: 'How likely, how often, in which order' }) });
const choice = (page, label) => howCard(page).locator('.ifpick label.order', { hasText: label }).locator('input[type=radio]');

test.describe('if the one a rotation lands on can’t play', () => {
  test('the choice changes the sentence, is saved and is still there after loading the page again', async ({ page, studio }) => {
    test.setTimeout(150000);
    const tag = 'E2Eifpick' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const c = await studio.api('POST', '/api/conversations', { name: tag + ' talk', pack: pid, steps: [] });
    const rname = tag + ' rotation';
    const r = await studio.api('POST', '/api/rotations', { name: rname, pack: pid,
      members: [{ type: 'conversation', id: c.item.id, when: { combat: 'calm' } }] });
    const rid = r.item.id;
    await openRotation(page, studio, rname);
    const ed = editor(page);
    const sentence = ed.locator('p.summary');
    // the default: another one right away, as every rotation did before; the sentence says nothing about it
    await expect(choice(page, 'Pick another one right away')).toBeChecked();
    await expect(choice(page, 'Play nothing until the next time')).not.toBeChecked();
    await expect(sentence).toContainText('which one is picked at random, and each gets a turn before any repeats. Some of');
    await expect(sentence).not.toContainText('nothing plays until the next time');
    await expect(sentence).toContainText('and is passed over while they don\'t hold.');
    await expect(howCard(page).locator('.ifpick-prio')).toHaveCount(0);
    await expect(howCard(page).locator('.ifpick .lbl')).toHaveText('If the one it lands on can’t play (its conditions, its chance, someone missing…)');
    await expect(howCard(page).locator('.ifpick label.order', { hasText: 'Play nothing until the next time' }))
      .toContainText('The one it landed on has had its turn this round; the rotation waits for its next moment.');
    await expect(howCard(page).locator('.small.faint').last()).toContainText('is passed over, and the next one takes the turn.');

    // play nothing until the next time: the sentence, the note under the choice and the explanation below change at once
    await choice(page, 'Play nothing until the next time').check();
    await expect(sentence).toContainText('each gets a turn before any repeats' + WAIT_WORDS + ' Some of');
    await expect(sentence).toContainText('and does not play while they don\'t hold.');
    await expect(howCard(page).locator('.ifpick-prio')).toHaveText('A dialogue with a higher priority goes first in each round, so if its conditions rarely hold, this rotation stays quiet once per round.');
    await expect(howCard(page).locator('.small.faint').last()).toContainText('If the one it lands on cannot play at that moment');
    await expect(howCard(page).locator('.small.faint').last()).toContainText('nothing plays this time.');
    // the current plugin does it: no note about an older one
    await expect(howCard(page).locator('.ifpick-old')).toHaveCount(0);
    await studio.saved();
    expect(studio.rotationInFile(rid).ifPickCannotPlay).toBe('wait');
    // a member's own "Only when…" says what happens when the rotation lands on it while they don't hold
    const row = ed.locator('.members .member', { hasText: tag + ' talk' });
    await row.locator('button', { hasText: 'Only when…' }).click();
    await expect(ed.locator('.member-when > .small.muted').first()).toContainText('If they don’t when the rotation lands on it, nothing plays that time.');
    await ed.locator('.member-when button', { hasText: 'Done' }).click();
    await expect(ed.locator('.member-when')).toHaveCount(0);

    // loaded again: still chosen, the same sentence
    await openRotation(page, studio, rname);
    await expect(choice(page, 'Play nothing until the next time')).toBeChecked();
    await expect(editor(page).locator('p.summary')).toContainText(WAIT_WORDS);
    // opening it changed nothing (no save of its own)
    await expect(editor(page).locator('.title .saved')).toHaveText('');

    // back to the default: saved, and the sentence and the member's explanation say so again
    await choice(page, 'Pick another one right away').check();
    await expect(editor(page).locator('p.summary')).not.toContainText('nothing plays until the next time');
    await expect(howCard(page).locator('.ifpick-prio')).toHaveCount(0);
    await studio.saved();
    expect(studio.rotationInFile(rid).ifPickCannotPlay).toBe('another');
    await editor(page).locator('.members .member', { hasText: tag + ' talk' }).locator('button', { hasText: 'Only when…' }).click();
    await expect(editor(page).locator('.member-when > .small.muted').first()).toContainText('If they don’t, the next one takes the turn.');
    await editor(page).locator('.member-when button', { hasText: 'Done' }).click();
    await studio.api('DELETE', `/api/rotations/${rid}?force=1`);
  });

  test('a plugin before 0.9.1: one short note under the choice, only while it is “play nothing”; none with the current plugin', async ({ page, studio, st }) => {
    test.setTimeout(120000);
    const tag = 'E2Eifold' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const c = await studio.api('POST', '/api/conversations', { name: tag + ' talk', pack: pid, steps: [] });
    const rname = tag + ' rotation';
    const r = await studio.api('POST', '/api/rotations', { name: rname, pack: pid, ifPickCannotPlay: 'wait',
      members: [{ type: 'conversation', id: c.item.id }] });
    expect(r.item.ifPickCannotPlay).toBe('wait');
    const game = plugin.run(st.bridge, { older: '0.9.1' });
    try {
      await openRotation(page, studio, rname);
      await expect(page.locator('.pill')).toContainText('Game connected', { timeout: 10000 });
      await expect(choice(page, 'Play nothing until the next time')).toBeChecked();
      const note = howCard(page).locator('.ifpick-old');
      await expect(note).toHaveText(OLD_NOTE);
      // plugin 0.9.0 plays a dialogue's own start in a rotation: the note of 0.9.0 is not in the game panel
      await page.locator('.pill').click();
      await expect(page.locator('.drawer .ownstart-old')).toHaveCount(0);
      await page.keyboard.press('Escape');
      // only while the rotation plays nothing: with the default the game does what the page says
      await choice(page, 'Pick another one right away').check();
      await expect(note).toHaveCount(0);
      await studio.saved();
      await choice(page, 'Play nothing until the next time').check();
      await expect(note).toHaveText(OLD_NOTE);
      await studio.saved();
      expect(studio.rotationInFile(r.item.id).ifPickCannotPlay).toBe('wait');
    } finally { game.stop(); }
    // the plugin that comes with this web tool lists "rotation:if_pick_cannot_play": no note
    await expect(howCard(page).locator('.ifpick-old')).toHaveCount(0, { timeout: 10000 });
    await studio.api('DELETE', `/api/rotations/${r.item.id}?force=1`);
  });
});
