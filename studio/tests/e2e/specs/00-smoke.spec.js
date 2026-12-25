'use strict';
const { test, expect } = require('../fixtures');

test('the page loads and every tab opens', async ({ page, studio }) => {
  await studio.open();
  for (const t of ['Lines', 'Dialogues', 'Rotations', 'Map', 'Packs', 'Settings']) {
    await studio.tab(t);
    await expect(page.locator('nav.tabs button.on')).toHaveText(t);
    await page.waitForTimeout(400);
  }
});
