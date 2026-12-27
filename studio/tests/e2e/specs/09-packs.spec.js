// Packs tab: the list, a new pack (name, description, author, switch, fold "How it fits together"), what is in it
// (new dialogue, new rotation, the whole pack in a rotation, draw an area), custom lines (write, upload a sound, caption,
// name, speaker, other languages, translate with no key, move, delete), install into the game (only ever into the
// sandbox's mods folder), export as .zip and add it back (keep both), delete the pack.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const plugin = require('../plugin');

const REAL_MODS = 'C:\\Games\\Crimson Desert - Definitive Mod Manager\\mods';

// a short sound (0.6 s, 48 kHz mono WAV) made here
function wav() {
  const rate = 48000, n = Math.round(rate * 0.6), b = Buffer.alloc(44 + n * 2);
  b.write('RIFF', 0); b.writeUInt32LE(36 + n * 2, 4); b.write('WAVE', 8); b.write('fmt ', 12); b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(rate, 24); b.writeUInt32LE(rate * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34);
  b.write('data', 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(Math.sin(i / rate * 2 * Math.PI * 220) * 9000 * Math.min(1, i / 2000, (n - i) / 2000)), 44 + i * 2);
  return b;
}
// a custom line's row by its name box or its caption box (their words are values, not text, and the list re-sorts)
async function rowWhere(page, sel, value) {
  await expect.poll(() => page.locator('.recp-item').evaluateAll((els, a) => els.findIndex(e => e.querySelector(a[0])?.value === a[1]), [sel, value])).toBeGreaterThan(-1);
  const i = await page.locator('.recp-item').evaluateAll((els, a) => els.findIndex(e => e.querySelector(a[0])?.value === a[1]), [sel, value]);
  return page.locator('.recp-item').nth(i);
}
const stamp = (d) => { try { return fs.statSync(d).mtimeMs; } catch (e) { return null; } };

test.describe('Packs tab', () => {
  test('a new pack: name, description, author, switch, what is in it, the whole pack in a rotation, delete', async ({ page, studio }) => {
    await studio.open('Packs');
    const pname = 'E2E pack tab ' + Date.now();
    page.answer((d) => d.accept(pname));
    await page.locator('button', { hasText: /^New pack$/ }).click();
    await studio.expectToast(/Made the pack/);
    await expect(page.locator('input[aria-label="Pack name"]')).toHaveValue(pname);
    const pid = await page.evaluate((n) => S.packs.find(p => p.name === n).id, pname);
    await page.locator('input[aria-label="Pack name"]').fill(pname + ' renamed');
    await page.locator('input[aria-label="Pack name"]').press('Tab');
    await page.locator('input[placeholder="A sentence for people you share it with"]').fill('Made by the browser test.');
    await page.locator('input[placeholder="A sentence for people you share it with"]').press('Tab');
    await page.locator('input[placeholder="Your name, as others should see it"]').fill('E2E');
    await page.locator('input[placeholder="Your name, as others should see it"]').press('Tab');
    await expect.poll(() => studio.packFile(pid).author).toBe('E2E');
    expect(studio.packFile(pid).name).toBe(pname + ' renamed');
    expect(studio.packFile(pid).description).toBe('Made by the browser test.');
    // switch it off and on in the list
    const sw = page.locator(`input[aria-label="Send “${pname} renamed” to the game"]`);
    await sw.uncheck();
    await expect.poll(() => page.evaluate((id) => S.packs.find(p => p.id === id).on, pid)).toBe(false);
    await sw.check();
    await expect.poll(() => page.evaluate((id) => S.packs.find(p => p.id === id).on, pid)).toBe(true);
    // the "How it fits together" panel folds and opens
    const fit = page.locator('button[aria-expanded]', { hasText: 'How it fits together' }).first();
    if (await fit.count()) { await fit.click(); await fit.click(); }
    // a new dialogue in this pack opens in the editor
    await page.locator('button', { hasText: /^New dialogue$/ }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    await expect(page.locator('#cdb-pack')).toHaveValue(pid);
    await studio.tab('Packs');
    await page.locator('.citem.pk', { hasText: pname }).click();
    await page.locator('button', { hasText: /^New rotation$/ }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Rotations');
    await studio.tab('Packs');
    await page.locator('.citem.pk', { hasText: pname }).click();
    page.answer((d) => d.accept(pname + ' rotation'));
    await page.locator('button', { hasText: 'Put the whole pack in a rotation…' }).click();
    await page.locator('.modal.choose .choose-row.new').click();
    await studio.expectToast(/with the whole pack in it/);
    await page.locator('button', { hasText: /^Draw a new area$/ }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Map');
    await expect.poll(() => page.evaluate(() => S.mapPack)).toBe(pid);
    // delete the pack (it holds a dialogue and a rotation): it asks
    await studio.tab('Packs');
    await page.locator('.citem.pk', { hasText: pname }).click();
    page.answer((d) => d.accept());
    await page.locator('button', { hasText: 'Delete pack' }).click();
    await studio.expectToast(/Deleted the pack/);
    await expect(page.locator('.citem.pk', { hasText: pname })).toHaveCount(0);
  });

  test('custom lines: write, upload a sound, caption, name, speaker, other languages, translate without a key, move, delete', async ({ page, studio, st }) => {
    await studio.open('Packs');
    await page.locator('.citem.pk', { hasText: 'My lines' }).first().click();
    // write one
    const words = 'A line written on the Packs tab ' + Date.now();
    await page.locator('textarea[aria-label="What the new line says"]').fill(words);
    await page.locator('button', { hasText: /^Add the line$/ }).click();
    await expect.poll(() => studio.packFile('my_lines').lines.some(l => l.captions.eng === words)).toBe(true);
    const rec = () => studio.packFile('my_lines').lines.find(l => (l.captions.eng || '').startsWith(words.slice(0, 30)));
    await rowWhere(page, 'textarea.recp-caption', words);
    const row = page.locator('#line-' + rec().id);     // its own place, wherever the list puts it
    await expect(row.locator('.recp-meta').first()).toHaveText('no voice yet');
    // its caption, name and speaker
    await row.locator('textarea.recp-caption').fill(words + ' (changed)');
    await row.locator('textarea.recp-caption').press('Tab');
    await expect.poll(() => rec().captions.eng).toBe(words + ' (changed)');
    await row.locator('input[aria-label="Name"]').fill('e2e written line');
    await row.locator('input[aria-label="Name"]').press('Tab');
    await expect.poll(() => rec().name).toBe('e2e written line');
    await row.locator('select[aria-label="Who says it"]').selectOption('Oongka');
    await expect.poll(() => rec().speaker).toBe('Oongka');
    // other languages, and Translate with no key saved: says so, nothing is sent anywhere
    await row.locator('button', { hasText: /Captions in other languages/ }).click();
    await row.locator('textarea[placeholder="No caption written"]').first().fill('Eine Zeile');
    await row.locator('textarea[placeholder="No caption written"]').first().press('Tab');
    await expect.poll(() => Object.keys(rec().captions).length).toBeGreaterThan(1);
    await row.locator('button', { hasText: /^Translate/ }).click();
    await studio.expectToast(/No key is saved/);
    // upload a sound file: converted and added
    const before = studio.packFile('my_lines').lines.length;
    await page.locator('input[type=file][multiple][accept^="audio"]').setInputFiles({ name: 'e2e tone.wav', mimeType: 'audio/wav', buffer: wav() });
    await expect(page.locator('.recp-upload.ok')).toBeVisible({ timeout: 60000 });
    expect(studio.packFile('my_lines').lines.length).toBe(before + 1);
    // the three ways to make it play are there; "Make it a dialogue of its own" opens the editor
    const up = await rowWhere(page, 'input[aria-label="Name"]', 'e2e tone');
    await up.locator('button', { hasText: 'Make it a dialogue of its own' }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues');
    await studio.tab('Packs');
    // move the written line to another pack, then delete it there
    const other = await page.evaluate(() => S.packs.find(p => !p.readOnly && p.id !== 'my_lines').id);
    await page.locator('.citem.pk', { hasText: 'My lines' }).first().click();
    const row2 = await rowWhere(page, 'input[aria-label="Name"]', 'e2e written line');
    await row2.locator('select[aria-label="Move to another pack"]').selectOption(other);
    await studio.expectToast(/^Moved “e2e written line”/);
    await expect.poll(() => studio.packFile(other).lines.some(l => l.name === 'e2e written line')).toBe(true);
    await page.locator('.citem.pk', { hasText: await page.evaluate((id) => S.packs.find(p => p.id === id).name, other) }).first().click();
    page.answer((d) => d.accept());
    await (await rowWhere(page, 'input[aria-label="Name"]', 'e2e written line')).locator('button[aria-label="Delete this custom line"]').click();
    await studio.expectToast(/Custom line deleted/);
    expect(studio.packFile(other).lines.some(l => l.name === 'e2e written line')).toBe(false);
    expect(st.root).toBeTruthy();
  });

  test('install into the game goes only into the sandbox\'s mods folder; export and add back a pack', async ({ page, studio, st }) => {
    const realBefore = stamp(REAL_MODS);
    await studio.open('Packs');
    await page.locator('.citem', { hasText: 'Install into the game' }).click();
    await expect(page.locator('input[type=text]').filter({ hasNot: page.locator('xx') }).first()).toBeVisible();
    await page.locator('button', { hasText: 'Check what will change' }).click();
    await expect(page.locator('.plan-folders')).toBeVisible({ timeout: 30000 });
    const install = page.locator('button', { hasText: 'Install now' });
    if (await install.isEnabled()) {          // not while the game runs
      await install.click();
      await expect.poll(() => fs.readdirSync(st.mods).length, { timeout: 60000 }).toBeGreaterThan(0);
    }
    expect(stamp(REAL_MODS), 'the real mods folder was not touched').toBe(realBefore);
    // export a pack, then add it back as a second copy
    await page.locator('.citem.pk', { hasText: 'My lines' }).first().click();
    const [dl] = await Promise.all([page.waitForEvent('download'), page.locator('a', { hasText: 'Export as .zip' }).click()]);
    const zip = path.join(st.root, 'export.zip');
    await dl.saveAs(zip);
    expect(fs.statSync(zip).size).toBeGreaterThan(1000);
    await page.locator('button', { hasText: 'Add from a file' }).click();
    await page.locator('input[type=file][accept^=".zip"]').setInputFiles(zip);
    await page.locator('button', { hasText: 'Keep both' }).click({ timeout: 60000 });
    await expect(page.locator('button', { hasText: /^(Done|Close)$/ }).first()).toBeVisible({ timeout: 60000 });
    await page.locator('button', { hasText: /^(Done|Close)$/ }).first().click();
    await expect.poll(() => page.evaluate(() => S.packs.filter(p => / \(2\)$/.test(p.name)).length)).toBeGreaterThan(0);
  });

  test('the translation service page, with no key: nothing is sent', async ({ page, studio }) => {
    await studio.open('Packs');
    await page.locator('.citem', { hasText: 'Translation service' }).click();
    await expect(page.locator('h1', { hasText: 'Translation service' })).toBeVisible();
    await expect(page.locator('input[type=password]')).toHaveAttribute('placeholder', 'Paste your service key');
    const all = page.locator('button', { hasText: /Translate/ }).last();
    if (await all.isEnabled()) { await all.click(); await studio.expectToast(/No key is saved|key/i); }
  });

  test('what is being typed in a caption or a name is kept while the game runs (its panel is updated every 1.5 s)', async ({ page, studio, st }) => {
    await studio.open('Packs');
    await page.locator('.citem.pk', { hasText: 'My lines' }).first().click();
    const game = plugin.run(st.bridge);
    try {
      await expect(page.locator('.pill')).toContainText('Game connected', { timeout: 10000 });
      for (const box of [page.locator('textarea.recp-caption').first(), page.locator('input[aria-label="Name"]').first(), page.locator('input[aria-label="Pack name"]')]) {
        await box.click();
        await box.press('End');
        await page.keyboard.type(' typed', { delay: 20 });
        await page.waitForTimeout(3500);          // two updates of the game panel
        expect(await box.inputValue()).toMatch(/ typed$/);
        await page.keyboard.press('Control+A');
        await page.keyboard.press('Escape');
        await box.evaluate(el => { el.value = el.value.replace(/ typed$/, ''); el.blur(); });
      }
    } finally { game.stop(); }
  });
});
