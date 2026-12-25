// Copy a game voice: pick a character, the lines tick themselves, the file is made from the game's own voice files (real
// ones, so this needs the game installed), it downloads, and the voice is made in the stand-in for ElevenLabs only after
// the box about the right to copy it is ticked.
'use strict';
const fs = require('fs');
const { test, expect } = require('../fixtures');

async function openSampler(page, studio) {
  await studio.open('Packs');
  await page.locator('.citem', { hasText: 'Voices (ElevenLabs)' }).click();
  await page.locator('nav.vtabs button', { hasText: 'Copy a game voice' }).click();
  await expect(page.locator('.vs-who').first()).toBeVisible();
}

test.describe('Copy a game voice', () => {
  test('without an account: pick, change what is taken, make the file, download it', async ({ page, studio }) => {
    await openSampler(page, studio);
    await page.getByLabel('Find a character').fill('zzzz');
    await expect(page.locator('.vsample')).toContainText('No character matches.');
    await page.getByLabel('Find a character').fill('alustin');
    await expect(page.locator('.vs-who')).toHaveCount(1);
    await page.locator('.vs-who').click();
    const lines = page.locator('.vs-lines > button');
    await expect(lines).toContainText(/lines ticked · about [12]:/);
    const two = await lines.textContent();
    await page.locator('.vs-choice button', { hasText: 'Up to 5 MB' }).click();
    await expect(lines).not.toHaveText(two);
    await page.locator('.vs-choice button', { hasText: '1 minute' }).click();
    await lines.click();
    const boxes = page.locator('.vs-line input');
    const before = await page.locator('.vs-line input:checked').count();
    await boxes.first().uncheck();
    await expect(page.locator('.vs-line input:checked')).toHaveCount(before - 1);
    await page.locator('.vsample button', { hasText: 'Make the file' }).click();
    const file = page.locator('.vs-file');
    await expect(file).toBeVisible({ timeout: 60000 });
    await expect(file).toContainText('alustin-voice-sample.');
    await expect(file).toContainText('Connect your account');
    const [dl] = await Promise.all([page.waitForEvent('download'), file.locator('a', { hasText: 'Download' }).click()]);
    expect(dl.suggestedFilename()).toMatch(/^alustin-voice-sample\.(mp3|wav)$/);
    const size = fs.statSync(await dl.path()).size;
    expect(size).toBeGreaterThan(300000); expect(size).toBeLessThanOrEqual(5000000);
    // other lines: the old file is no longer what is shown
    await boxes.first().check();
    await expect(file).toHaveCount(0);
    await page.locator('.vs-choice button', { hasText: 'Fighting' }).click();
    await expect(page.locator('.vsample')).toContainText('This character has no such lines');
    await page.locator('button', { hasText: 'Another character' }).click();
    await expect(page.locator('.vs-who').first()).toBeVisible();
  });

  test('an enemy\'s fighting voice becomes an ElevenLabs voice, and Oongka can use it', async ({ page, studio }) => {
    await studio.api('POST', '/api/voice/key', { key: 'sk_good_TEST_KEY_0123456789abcdef' });
    try {
      await openSampler(page, studio);
      await page.getByLabel('Find a character').fill('soldier 3 (man)');
      await page.locator('.vs-who', { hasText: 'Adult soldier 3 (man)' }).click();
      await page.locator('.vs-choice button', { hasText: 'Fighting' }).click();
      await expect(page.locator('.vs-lines > button')).toContainText('lines ticked');
      await page.locator('.vsample button', { hasText: 'Make the file' }).click();
      const go = page.locator('button', { hasText: 'Make the voice in ElevenLabs' });
      await expect(go).toBeVisible({ timeout: 60000 });
      await expect(go).toBeDisabled();
      await page.locator('.vs-eleven input[type=text]').fill('Inquisitor');
      await page.locator('.vs-rights input').check();
      await go.click();
      await expect(page.locator('.vs-made')).toContainText('“Inquisitor” is in your ElevenLabs voices');
      await page.locator('.vs-made select').selectOption('Oongka');
      await expect.poll(async () => (await studio.api('GET', '/api/voice')).characters.Oongka.voiceName).toBe('Inquisitor');
      await page.locator('.vs-made button', { hasText: 'Make a line with it' }).click();
      await expect(page.locator('nav.vtabs button.on')).toHaveText('Make a voice');
    } finally { await studio.api('DELETE', '/api/voice/key'); }
  });
});
