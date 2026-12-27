// CONTRACT.md 6v on the Rotations tab: a row says when the rotation's conditions and its own can never both be true, with
// a link to where they are, and stops saying it once they can; the switch "says nothing else from this rotation" on a
// dialogue's and a line's row, what it says there, and what it writes for the game.
'use strict';
const { test, expect } = require('../fixtures');
const { editor } = require('../helpers');

const freshPack = async (studio, name) => (await studio.api('POST', '/api/packs', { name })).item.id;
const line = (speaker, n) => ({ speaker, lineKey: 'aidialogstringinfo_hello_0000' + n, voice: 'unique_kliff' });

async function openRotation(page, studio, name) {
  await studio.open('Rotations');
  await page.locator('.clist .citem', { hasText: name }).first().click();
  await expect(editor(page).locator('.title input[aria-label="Rotation name"]')).toHaveValue(name);
}
const row = (page, name) => editor(page).locator('.members .member', { hasText: name });

test.describe('a row that can never play, and one that keeps the others quiet', () => {
  test('the warning names both sides, opens the dialogue, and goes away once both can be true', async ({ page, studio }) => {
    test.setTimeout(150000);
    const tag = 'E2Enever' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const calm = (await studio.api('POST', '/api/conversations', { name: tag + ' calm talk', pack: pid, steps: [line('Kliff', 1)], when: { combat: 'calm' } })).item.id;
    const fine = (await studio.api('POST', '/api/conversations', { name: tag + ' other talk', pack: pid, steps: [line('Kliff', 1)] })).item.id;
    await studio.api('POST', '/api/rotations', { name: tag + ' fights', pack: pid, when: { combat: 'fighting' },
      members: [{ type: 'conversation', id: calm, ownWhen: true }, { type: 'conversation', id: fine }] });
    await openRotation(page, studio, tag + ' fights');
    const warn = row(page, tag + ' calm talk').locator('.mnever');
    await expect(warn).toHaveCount(1);
    await expect(warn).toContainText('Can never play here: the rotation plays only “a fight is on”, but the dialogue’s own “Only if” says “no fight is on”.');
    await expect(row(page, tag + ' other talk').locator('.mnever')).toHaveCount(0);

    // its own conditions switched off for this rotation: it can play again
    await row(page, tag + ' calm talk').locator('button', { hasText: 'Only when…' }).click();
    const own = editor(page).locator('.member-when label.check', { hasText: 'Its own conditions count too' }).locator('input');
    await own.uncheck();
    await expect(warn).toHaveCount(0);
    await own.check();
    await expect(warn).toHaveCount(1);
    await editor(page).locator('.member-when button', { hasText: 'Done' }).click();

    // the link opens the dialogue the condition is in
    await warn.locator('a', { hasText: 'Open the dialogue' }).click();
    await expect(editor(page).locator('.title input[aria-label="Dialogue name"]')).toHaveValue(tag + ' calm talk');
  });

  test('the row’s own condition: the link opens its “Only when…”', async ({ page, studio }) => {
    test.setTimeout(120000);
    const tag = 'E2Enrow' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const id = (await studio.api('POST', '/api/conversations', { name: tag + ' talk', pack: pid, steps: [line('Kliff', 1)] })).item.id;
    await studio.api('POST', '/api/rotations', { name: tag + ' rot', pack: pid, when: { playingAs: ['Kliff'] },
      members: [{ type: 'conversation', id, when: { playingAs: ['Oongka'] } }] });
    await openRotation(page, studio, tag + ' rot');
    const warn = row(page, tag + ' talk').locator('.mnever');
    await expect(warn).toContainText('the rotation plays only “playing as Kliff”, but its “Only when…” here says “playing as Oongka”.');
    await warn.locator('a', { hasText: 'Its conditions' }).click();
    await expect(editor(page).locator('.member-when')).toBeVisible();
    await expect(editor(page).locator('.member-when button', { hasText: 'Done' })).toBeVisible();
  });

  test('the switch: said on the row, kept after a reload, written for the game and taken back', async ({ page, studio }) => {
    test.setTimeout(150000);
    const tag = 'E2Equiet' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const mk = async (name, who, when) => (await studio.api('POST', '/api/conversations', { name: `${tag} ${name}`, pack: pid, steps: [line(who, 1)], when: when || {} })).item.id;
    const mine = await mk('mine', 'Damian', { combat: 'fighting' }), hers = await mk('hers', 'Damian'), his = await mk('his', 'Kliff');
    const r = (await studio.api('POST', '/api/rotations', { name: tag + ' rot', pack: pid,
      members: [{ type: 'conversation', id: mine, ownWhen: true }, { type: 'conversation', id: hers }, { type: 'conversation', id: his }] })).item.id;
    await openRotation(page, studio, tag + ' rot');
    const quiet = row(page, tag + ' mine').locator('.mquiet');
    await expect(quiet).toHaveCount(0);
    await row(page, tag + ' mine').locator('button', { hasText: 'Only when…' }).click();
    const sw = editor(page).locator('.member-when label.quietothers');
    await expect(sw).toContainText('While this can play, Damiane says nothing else from this rotation');
    await sw.locator('input').check();
    await expect(quiet).toHaveText('While this can play, the 1 other with Damiane in this rotation stays quiet.');
    expect(studio.rotationInFile(r).members[0].quietOthers).toBe(true);
    await openRotation(page, studio, tag + ' rot');
    await expect(quiet).toHaveCount(1);
    // no conditions that count any more: the row says the others never play
    await row(page, tag + ' mine').locator('button', { hasText: 'Only when…' }).click();
    await editor(page).locator('.member-when label.check', { hasText: 'Its own conditions count too' }).locator('input').uncheck();
    await expect(quiet).toContainText('Nothing can stop this one, so the 1 other with Damiane in this rotation never plays');
    await expect(quiet).toHaveClass(/mnever/);
    await sw.locator('input').uncheck();
    await expect(quiet).toHaveCount(0);
    expect(studio.rotationInFile(r).members[0].quietOthers).toBeUndefined();
  });
});
