// Settings tab (in the sandbox): it opens (it did not from web tool 0.7.0 to 0.7.4), automatic play saved, the folders
// (kept on the sandbox's), "Save dialogues for the game now" (into the sandbox's bridge folder) and its report, the game
// catalogue built again, author mode on and off, the voice language, the sound cache, the port, the version.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const sb = require('../sandbox');

// the version of the studio the sandbox runs (sandbox.js: CDB_E2E_CODE or this folder's), read from its studio.py, so
// this test needs no change on every release
const VERSION = fs.readFileSync(path.join(process.env.CDB_E2E_CODE || sb.STUDIO, 'studio.py'), 'utf-8').match(/^VERSION = "([^"]+)"/m)[1];
const card = (page, h) => page.locator('.settings .card', { has: page.locator('h3', { hasText: h }) });

test.describe('Settings tab', () => {
  test('opens, and every part saves', async ({ page, studio, st }) => {
    test.setTimeout(180000);
    await studio.open('Settings');
    await expect(page.locator('.settings h1')).toHaveText('Settings');
    await expect(page.locator('.settings .small.faint', { hasText: /^Version / })).toHaveText(new RegExp('Version ' + VERSION.replace(/\./g, '\\.') + '\\b'));

    // automatic play: each value changed, saved, and in the sandbox's library.json
    const auto = card(page, 'Automatic play');
    const defs = await page.evaluate(() => S.info.gameSettings);
    const want = {};
    for (const d of defs) {
      const row = auto.locator('label', { hasText: d.label }).first();
      if (d.type === 'bool') { const box = row.locator('input'); want[d.name] = !(await box.isChecked()); await box.setChecked(want[d.name]); }
      else { const v = Math.min(d.max, Math.max(d.min, (d.min || 0) + 1)); want[d.name] = v; await row.locator('input').fill(String(v)); }
    }
    await auto.locator('button', { hasText: 'Save these' }).click();
    await expect(auto.locator('.row-actions .muted')).toHaveText(/^Saved/);
    const lib = sb.readJson(path.join(st.data, 'library.json')).defaults;
    for (const [k, v] of Object.entries(want)) expect(lib[k], k).toBe(v);

    // folders: the sandbox's bridge folder stays; "Save dialogues for the game now" writes into it
    const folders = card(page, 'Folders');
    await expect(folders.locator('label.field', { hasText: 'Bridge folder' }).locator('input')).toHaveValue(st.bridge);
    await folders.locator('label.check', { hasText: 'Save dialogues for the game every time' }).locator('input').check();
    await folders.locator('button', { hasText: 'Save folders' }).click();
    await expect(folders.locator('.row-actions .muted').last()).toHaveText(/^Saved/);
    expect(sb.readJson(path.join(st.data, 'settings.json')).autoSaveToGame).toBe(true);
    await folders.locator('label.check', { hasText: 'Save dialogues for the game every time' }).locator('input').uncheck();
    await folders.locator('button', { hasText: 'Save folders' }).click();
    await expect.poll(() => sb.readJson(path.join(st.data, 'settings.json')).autoSaveToGame).toBe(false);
    await folders.locator('button', { hasText: 'Save dialogues for the game now' }).click();
    await expect.poll(() => fs.existsSync(path.join(st.bridge, 'conversations.json'))).toBe(true);
    // its report links to a dialogue
    const report = folders.locator('.save-report a').first();
    if (await report.count()) { await report.click(); await expect(page.locator('nav.tabs button.on')).toHaveText('Dialogues'); await studio.tab('Settings'); }

    // the game catalogue built again (from the plugin project's files, into the sandbox)
    await card(page, 'Game catalogue').locator('button', { hasText: /Build the catalogue/ }).click();
    await studio.expectToast(/^Catalogue built: [1-9]/, { timeout: 90000 });

    // author mode on and off
    const author = card(page, 'Crimson Dialogue Original Pack');
    await author.locator('label.check', { hasText: 'Author mode' }).locator('input').check();
    await studio.expectToast(/Author mode is on/);
    await author.locator('label.check', { hasText: 'Author mode' }).locator('input').uncheck();
    await studio.expectToast(/Author mode is off/);
    expect(sb.readJson(path.join(st.data, 'settings.json')).packsDir).toBe(st.cdbPacks);

    // listening: another voice language, saved; the sound cache emptied
    const listen = card(page, 'Listening');
    const langs = await listen.locator('select').locator('option').evaluateAll(os => os.map(o => o.value));
    await listen.locator('select').selectOption(langs[1] || langs[0]);
    await listen.locator('button', { hasText: /^Save$/ }).click();
    await expect.poll(() => sb.readJson(path.join(st.data, 'settings.json')).voiceLang).toBe(langs[1] || langs[0]);
    await listen.locator('select').selectOption(langs[0]);
    await listen.locator('button', { hasText: /^Save$/ }).click();
    const clear = listen.locator('button', { hasText: 'Clear' });
    if (await clear.count()) { await clear.click(); await studio.expectToast(/Removed \d+ converted sound files/); }

    // the port: a wrong one is refused in words, a right one saved (it counts from the next start)
    const studioCard = card(page, 'Studio');
    await studioCard.locator('label.field', { hasText: 'Port' }).locator('input').fill('80');
    await studioCard.locator('button', { hasText: 'Save settings' }).click();
    await expect(studioCard.locator('.err')).toHaveText(/between 1024 and 65535/);
    await studioCard.locator('label.field', { hasText: 'Port' }).locator('input').fill('8799');
    await studioCard.locator('button', { hasText: 'Save settings' }).click();
    await expect.poll(() => sb.readJson(path.join(st.data, 'settings.json')).port).toBe(8799);
  });
});
