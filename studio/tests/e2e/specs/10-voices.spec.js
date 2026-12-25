// Voices (ElevenLabs) with no key saved (the sandbox's keys folder is empty): every screen opens and says how to connect,
// nothing fails, nothing is sent outside this PC (the page's own requests are checked here; the studio cannot call
// ElevenLabs without a key). "Connect" is never pressed: it would send the key to ElevenLabs.
'use strict';
const { test, expect } = require('../fixtures');
const { editor } = require('../helpers');

test.describe('Voices (ElevenLabs) with no key', () => {
  test('every tab of the Voices part opens and says how to connect', async ({ page, studio }) => {
    await studio.open('Packs');
    await page.locator('.citem', { hasText: 'Voices (ElevenLabs)' }).click();
    const nav = page.locator('nav.vtabs');
    await expect(nav).toBeVisible();
    for (const t of ['Make a voice', 'Character voices', 'Voices', 'Copy a game voice', 'History', 'Account']) {
      await nav.locator('button', { hasText: new RegExp('^' + t + '$') }).click();
      await expect(nav.locator('button.on')).toHaveText(t);
      await page.waitForTimeout(500);
    }
    await expect(page.locator('input[type=password][placeholder="Paste your key"]')).toBeVisible();
    await expect(page.locator('button', { hasText: /^Connect/ })).toBeDisabled();
    const bad = (await studio.toasts()).filter(t => t.bad);
    expect(bad).toEqual([]);
  });

  test('a written line\'s "Make its voice…" and a dialogue\'s "Make the missing voices…" open and close', async ({ page, studio }) => {
    await studio.newDialogue('E2E voices ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Write a line' }).click();
    await page.locator('.modal.vwrite textarea').fill('A line for the voice panel ' + Date.now());
    await page.locator('.modal.vwrite button', { hasText: 'Add the line' }).click();
    await studio.saved();
    await editor(page).locator('a.novoice', { hasText: 'Make its voice…' }).click();
    const drawer = page.locator('aside.vdrawer');
    await expect(drawer).toBeVisible();
    await page.waitForTimeout(800);
    await page.keyboard.press('Escape');
    await expect(drawer).toHaveCount(0);
    await editor(page).locator('button', { hasText: 'Make the missing voices…' }).click();
    const miss = page.locator('.modal.vmissing');
    await expect(miss).toBeVisible();
    await page.waitForTimeout(800);
    await page.keyboard.press('Escape');
    await expect(miss).toHaveCount(0);
  });
});
