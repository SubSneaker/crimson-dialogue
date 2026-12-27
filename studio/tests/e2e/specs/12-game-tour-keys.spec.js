// The game panel (Alt+G, the pill, Esc, its X) with no game, then with a stand-in for a running game in the sandbox's
// bridge folder ("Play in game" writes its request there; nobody answers, and the page says so); the guided tour
// (started, every step, Back, Skip, and the first start); the keys Alt+1..6.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const { editor, useLine, openTour } = require('../helpers');
const plugin = require('../plugin');

const panel = (page) => page.locator('.drawer', { has: page.locator('h2', { hasText: /^Game/ }) });

test.describe('game panel, tour, keys', () => {
  test('the game panel with no game running', async ({ page, studio }) => {
    await studio.open('Lines');
    await expect(page.locator('.pill')).toContainText('Game not connected');
    await page.keyboard.press('Alt+g');
    await expect(panel(page)).toBeVisible();
    await expect(panel(page)).toContainText(/Game/);
    await page.keyboard.press('Escape');
    await expect(panel(page)).toHaveCount(0);
    await page.locator('.pill').click();
    await expect(panel(page)).toBeVisible();
    await panel(page).locator('button[aria-label="Close"]').first().click();
    await expect(panel(page)).toHaveCount(0);
  });

  test('with a running game: its panel, "Play in game" sends a request (and says nobody answered)', async ({ page, studio, st }) => {
    const game = plugin.run(st.bridge);
    try {
      const id = await studio.newDialogue('E2E play in game ' + Date.now());
      await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
      await useLine(page, 'Kliff', { source: 'Game' });
      await studio.saved();
      await expect(page.locator('.pill')).toContainText('Game connected', { timeout: 10000 });
      await page.locator('.pill').click();
      const p = panel(page);
      await expect(p.locator('h3', { hasText: 'Right now' })).toBeVisible();
      await expect(p).toContainText('1001, 30, -2000');      // where the player stands, as the stand-in says
      for (const h of ['Playthrough', 'Settings in the game', 'Say something now']) await expect(p.locator('h3', { hasText: h })).toBeVisible();
      await p.locator('button', { hasText: /^Stop$/ }).click();          // "Stop talking", sent to the stand-in
      await studio.expectToast(/Sent to the game/);
      await page.keyboard.press('Escape');
      const play = editor(page).locator('.doc-actions button', { hasText: 'Play in game' });
      await expect(play).toBeEnabled();
      await play.click();
      await studio.expectToast(/Sent to the game: dialogue/);
      await expect.poll(() => fs.existsSync(path.join(st.bridge, 'request.json'))).toBe(true);
      expect(fs.readFileSync(path.join(st.bridge, 'request.json'), 'utf-8')).toContain(id);
      await studio.expectToast(/did not answer within 6 seconds|answered a newer request/, { timeout: 12000 });
      await editor(page).locator('.doc-actions button', { hasText: 'Act as if its moment came' }).click();
      await studio.expectToast(/Sent to the game/);
    } finally { game.stop(); }
    await expect(page.locator('.pill')).toContainText('Game not connected', { timeout: 10000 });
    await expect(editor(page).locator('.doc-actions button', { hasText: 'Play in game' })).toBeDisabled();
  });

  test('the guided tour: every step with Next, Back, Finish; Skip; and on the very first start', async ({ page, studio }) => {
    await studio.open('Lines');
    await openTour(page);
    const card = page.locator('.tour-card');
    await expect(card).toBeVisible();
    const steps = await page.evaluate(() => TOUR.length);
    expect(steps).toBeGreaterThan(10);
    const titles = [];
    for (let i = 0; i < steps; i++) {
      titles.push((await card.locator('h3').innerText()).trim());
      if (i === 2) {             // one step back and forward again
        await card.locator('button', { hasText: 'Back' }).click();
        await expect(card.locator('h3')).toHaveText(titles[1]);
        await card.locator('button', { hasText: 'Next' }).click();
      }
      await card.locator('button.primary').click();
    }
    await expect(card).toHaveCount(0);
    expect(new Set(titles).size).toBe(steps);
    // Skip
    await openTour(page);
    await card.locator('button', { hasText: 'Next' }).click();
    await card.locator('button', { hasText: 'Skip the tour' }).click();
    await expect(card).toHaveCount(0);
    // the first start: it opens by itself, and once skipped it is remembered by the studio
    await studio.api('PUT', '/api/settings', { tourSeen: false });
    await studio.open();
    await expect(card).toBeVisible({ timeout: 5000 });
    await card.locator('button', { hasText: 'Skip the tour' }).click();
    await expect.poll(async () => (await studio.api('GET', '/api/settings')).settings.tourSeen).toBe(true);
    // Settings → "Start the guided tour" opens it too
    await studio.tab('Settings');
    await page.locator('.settings button', { hasText: 'Start the guided tour' }).click();
    await expect(card).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(card).toHaveCount(0);
  });

  test('Alt+1 to Alt+6 switch tabs, the theme button cycles', async ({ page, studio }) => {
    await studio.open('Lines');
    const names = ['Lines', 'Dialogues', 'Rotations', 'Map', 'Packs', 'Settings'];
    for (let i = 6; i >= 1; i--) {
      await page.keyboard.press('Alt+' + i);
      await expect(page.locator('nav.tabs button.on')).toHaveText(names[i - 1]);
    }
    const theme = page.locator('button[aria-label^="Theme:"]');
    for (let i = 0; i < 3; i++) await theme.click();
    await expect(theme).toHaveAttribute('aria-label', 'Theme: auto');
  });
});
