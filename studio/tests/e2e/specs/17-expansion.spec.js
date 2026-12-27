// Lines only in the paid expansion "Charting the Unknown" (CONTRACT.md 6p): "Base game only" in the line search (kept in
// the studio's settings, so it is still on after a reload and in every line picker), the "Expansion" badge in the search,
// in a dialogue's lines and in a rotation's rows, the warning when one is added, the marks on the lists, the Packs tab's
// notice, and the "Expansion lines" page: making a take (the sandbox's stand-in for ElevenLabs, never the real service),
// swapping it in, another take, undo. Everything happens in the sandbox's own copy of the data.
'use strict';
const { test, expect } = require('../fixtures');
const { editor, topSteps } = require('../helpers');

const GOOD_KEY = 'sk_good_TEST_KEY_0123456789abcdef';      // the stand-in's own test key (tests\fake_elevenlabs.py)
const TIP = "Only in the Charting the Unknown expansion: players who don't own it won't hear this line.";
const ADDED = /only in the Charting the Unknown expansion: players who don't own it won't hear it/;

// a line of Kliff's that only the expansion has, and two of the base game, from the sandbox's line index
async function lines(studio) {
  let exp = null;
  for (const q of ['nobody sails until those pirates', 'pirates', 'sail', 'ship', 'ocean']) {
    const d = await studio.api('GET', '/api/lines?' + new URLSearchParams({ q, voice: 'unique_kliff', limit: '200', hasText: '1' }));
    exp = d.items.find(l => l.dlc && l.text && l.text.length > 12);
    if (exp) break;
  }
  if (!exp) throw new Error('the sandbox line index has no line of Kliff only in the expansion');
  const base = (await studio.api('GET', '/api/lines?voice=unique_kliff&hasText=1&baseGameOnly=1&limit=40')).items.filter(l => l.text && l.text.length > 8);
  expect(base.every(l => !l.dlc)).toBe(true);
  return { exp, base: base.slice(0, 2) };
}
const stepOf = (l, pause = 300) => Object.assign({}, l.step, { pauseBeforeMs: pause });
// in the open line picker: search the line's words, then "Use" on that very line (Kliff's, the same words)
async function pick(page, l) {
  const modal = page.locator('.modal[role=dialog]').filter({ has: page.locator('.browser.pick') });
  await expect(modal).toBeVisible();
  await modal.locator('input[aria-label="Search lines"]').fill(l.text);
  const row = modal.locator('.list .row').filter({ hasText: l.text }).filter({ has: page.locator('.who b', { hasText: /^Kliff$/ }) }).first();
  await expect(row).toBeVisible();
  await row.locator('.end button', { hasText: 'Use' }).click();
  await expect(modal).toHaveCount(0);
}

test.describe('Lines only in the expansion', () => {
  // the sandbox starts with a copy of the owner's settings, where "Base game only" may be on
  test.beforeEach(async ({ studio }) => { await studio.api('PUT', '/api/settings', { baseGameOnly: false }); });

  test.afterAll(async ({ browser }) => {
    // leave the sandbox as the other specs expect it: "Base game only" off, no key
    const page = await browser.newPage();
    const { state } = require('../sandbox');
    const st = state();
    await page.request.fetch(st.base + '/api/settings', { method: 'PUT', data: { baseGameOnly: false }, headers: { 'X-CDBanter-Studio': '1' } });
    await page.request.fetch(st.base + '/api/voice/key', { method: 'DELETE', headers: { 'X-CDBanter-Studio': '1' } });
    await page.close();
  });

  test('"Base game only" hides them in every line search and is kept after a reload', async ({ page, studio }) => {
    const { exp } = await lines(studio);
    await studio.open('Lines');
    const search = page.locator('input[aria-label="Search lines"]');
    await search.fill(exp.text);
    const row = page.locator('.list .row', { hasText: exp.text }).first();
    await expect(row).toBeVisible();
    const badge = row.locator('.chip.exp');
    await expect(badge).toHaveText('Expansion');
    await expect(badge).toHaveAttribute('title', TIP);
    await row.click();
    await expect(page.locator('aside.detail .chip.exp')).toBeVisible();
    await expect(page.locator('aside.detail .note.expnote')).toHaveText(TIP);
    // switched on: the line is gone, the count too, and the empty list says why
    const toggle = page.locator('.searchbar label.basegame input');
    await expect(toggle).not.toBeChecked();
    await toggle.check();
    await expect(page.locator('.list .row', { hasText: exp.text })).toHaveCount(0);
    await expect(page.locator('.list .empty .basegame-off')).toContainText('“Base game only” is on');
    await expect.poll(() => studio.api('GET', '/api/settings').then(d => d.settings.baseGameOnly)).toBe(true);
    // kept by the studio: on after a reload, and in the line picker of a dialogue
    await page.reload();
    await studio.open('Lines');
    await expect(page.locator('.searchbar label.basegame input')).toBeChecked();
    await page.locator('input[aria-label="Search lines"]').fill(exp.text);
    await expect(page.locator('.list .empty .basegame-off')).toBeVisible();
    await studio.newDialogue('E2E base game only ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    const modal = page.locator('.modal[role=dialog]').filter({ has: page.locator('.browser.pick') });
    await expect(modal.locator('.searchbar label.basegame input')).toBeChecked();
    await modal.locator('input[aria-label="Search lines"]').fill(exp.text);
    await expect(modal.locator('.list .empty .basegame-off')).toBeVisible();
    // "Show them too" switches it off again, everywhere
    await modal.locator('.list .empty .basegame-off a').click();
    await expect(modal.locator('.list .row', { hasText: exp.text }).first()).toBeVisible();
    await expect(modal.locator('.searchbar label.basegame input')).not.toBeChecked();
    await expect.poll(() => studio.api('GET', '/api/settings').then(d => d.settings.baseGameOnly)).toBe(false);
    await page.keyboard.press('Escape');
    await page.answer((d) => d.accept());
    await editor(page).locator('.doc-actions button', { hasText: 'Delete' }).click();
  });

  test('the badge and the warning when one is added to a dialogue and a rotation, and the marks on the lists', async ({ page, studio }) => {
    const { exp, base } = await lines(studio);
    const name = 'E2E expansion badge ' + Date.now();
    const id = await studio.newDialogue(name);
    // a base-game line: no badge, no warning
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await pick(page, base[0]);
    await studio.saved();
    await expect(topSteps(page).nth(0).locator('.chip.exp')).toHaveCount(0);
    // the expansion's line through the line picker: the warning, once, without stopping anything; the badge on its line
    const before = (await studio.toasts()).length;
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await pick(page, exp);
    await studio.expectToast(ADDED);
    await studio.saved();
    expect((await studio.toasts()).slice(before).filter(t => ADDED.test(t.text)).length).toBe(1);
    expect((await studio.toasts()).slice(before).filter(t => t.bad)).toEqual([]);
    await expect(topSteps(page).nth(1).locator('.chip.exp')).toHaveAttribute('title', TIP);
    await expect(editor(page).locator('.note.expnote')).toContainText('One line here is only in the Charting the Unknown expansion');
    // the dialogue's row in the list: a mark with the count
    const mark = page.locator('.clist .citem', { hasText: name }).locator('.expmark');
    await expect(mark).toHaveText('1');
    await expect(mark).toHaveAttribute('title', /One line in it is only in the Charting the Unknown expansion/);
    // the Lines tab's Add, and "Make it a dialogue of its own": the same warning
    await studio.tab('Lines');
    await page.locator('input[aria-label="Search lines"]').fill(exp.text);
    const row = page.locator('.list .row').filter({ hasText: exp.text }).filter({ has: page.locator('.who b', { hasText: /^Kliff$/ }) }).first();
    await row.click();
    await page.locator('.searchbar .addto select').selectOption(id);
    const n1 = (await studio.toasts()).length;
    await row.locator('.end button', { hasText: 'Add' }).click();
    await expect.poll(async () => (await studio.toasts()).slice(n1).filter(t => ADDED.test(t.text)).length).toBe(1);
    await studio.tab('Dialogues');
    await expect(page.locator('.clist .citem', { hasText: name }).locator('.expmark')).toHaveText('2');
    // a rotation: its row's badge, the warning, the list's mark
    await studio.tab('Rotations');
    await page.locator('.clist .list-title button', { hasText: 'New' }).click();
    await studio.expectToast(/Made a new rotation/);
    const rname = 'E2E expansion rotation ' + Date.now();
    await editor(page).locator('input[aria-label="Rotation name"]').fill(rname);
    await studio.saved();
    const n2 = (await studio.toasts()).length;
    await editor(page).locator('.card[data-tour=members] h3 button', { hasText: /^A line$/ }).click();
    await pick(page, exp);
    await expect.poll(async () => (await studio.toasts()).slice(n2).filter(t => ADDED.test(t.text)).length).toBe(1);
    const member = editor(page).locator('.members .member').first();
    await expect(member.locator('.chip.exp')).toHaveAttribute('title', TIP);
    await expect(editor(page).locator('.note.expnote')).toContainText('One line here is only in');
    await expect(page.locator('.clist .citem', { hasText: rname }).locator('.expmark')).toHaveText('1');
    // the mark opens the Packs tab's Expansion lines page on that rotation
    await page.locator('.clist .citem', { hasText: rname }).locator('.expmark').click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Packs');
    await expect(page.locator('.expreview .expfocus')).toContainText(rname);
    await expect(page.locator('.expreview .exp-uses .exp-use')).toHaveCount(1);
    // tidy up
    const rid = await page.evaluate((n) => S.rotations.find(r => r.name === n).id, rname);
    await studio.api('DELETE', `/api/rotations/${rid}?force=1`);
    await studio.api('DELETE', `/api/conversations/${id}`);
  });

  test('the Packs tab says so; a new voice line is made, swapped in, given another take, and undone', async ({ page, studio }) => {
    const { exp, base } = await lines(studio);
    await studio.api('POST', '/api/voice/key', { key: GOOD_KEY });          // the stand-in's key, never a real one
    await studio.api('PUT', '/api/voice/characters', { Kliff: { voiceId: 'VoiceKliff0000000001', voiceName: 'Grizzled Captain', modelId: 'eleven_multilingual_v2', settings: {} } });
    const name = 'E2E expansion swap ' + Date.now();
    const made = await studio.api('POST', '/api/conversations', { name, pack: 'my_lines', steps: [stepOf(base[0], 0), stepOf(exp, 900), stepOf(base[1])] });
    const id = made.item.id;
    // the Packs tab's notice, and the page it opens
    await studio.open('Packs');
    const notice = page.locator('.clist .note.expnotice');
    await expect(notice).toContainText('expansion-only lines');
    await notice.locator('button', { hasText: 'Review' }).click();
    await expect(page.locator('.expreview h1')).toHaveText('Expansion lines');
    await expect(page.locator('.expreview .exp-group', { hasText: name })).toBeVisible();
    // from the dialogue: only its own uses
    await page.evaluate((cid) => { S.activeConv = cid; S.tab = 'conversations'; }, id);
    await expect(editor(page).locator('.note.expnote')).toBeVisible();
    await editor(page).locator('.note.expnote button', { hasText: 'Replace with new voice lines…' }).click();
    await expect(page.locator('.expreview .expfocus')).toContainText(name);
    const use = page.locator('.expreview .exp-uses .exp-use');
    await expect(use).toHaveCount(1);
    // the lines around it, the line itself with its badge
    await expect(use.locator('.exp-ctx').first()).toContainText(base[0].text);
    await expect(use.locator('.exp-ctx').last()).toContainText(base[1].text);
    await expect(use.locator('.exp-line')).toContainText(exp.text);
    await expect(use.locator('.exp-line .chip.exp')).toBeVisible();
    // replace: the words are there to start from; a take with the stand-in; swap it in
    await use.locator('button', { hasText: 'Replace with a new voice line' }).click();
    const box = use.locator('.exp-make textarea');
    await expect(box).toHaveValue(new RegExp(exp.text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$'));
    await box.fill('[weary] ' + exp.text);
    await use.locator('button', { hasText: 'Make a take' }).click();
    await expect(use.locator('.exp-take')).toHaveCount(1, { timeout: 20000 });
    await expect(use.locator('.exp-take input[type=radio]')).toBeChecked();
    const listed = await studio.api('GET', '/api/expansion');
    const mine = listed.uses.find(u => u.itemId === id);
    expect(mine.takes[0].withContext).toBe(name);                    // the lines around it went along
    await use.locator('button', { hasText: 'Swap in' }).click();
    await studio.expectToast(/now plays the new voice line/);
    await expect(page.locator('.expreview .exp-uses .exp-use')).toHaveCount(0);
    const swap = page.locator('.expreview .exp-swaps .exp-swap');
    await expect(swap).toHaveCount(1);
    await expect(swap.locator('.exp-was')).toContainText(exp.text);
    await expect(swap.locator('.exp-now')).toContainText(exp.text);           // the game's own subtitle as its caption
    // in the pack: the step plays the new custom line, its wait kept; the line has the game's subtitles in every language
    let conv = studio.convInFile(id);
    const step = conv.steps[1];
    expect([step.soundFormat, step.pauseBeforeMs, step.voice]).toEqual([1, 900, 'cdb_kliff']);
    let line = studio.packFile('my_lines').lines.find(l => l.lineKey === step.lineKey);
    expect(line.captions.eng).toBe(exp.text);
    expect(Object.keys(line.captions).length).toBeGreaterThan(1);
    expect(line.autoTranslated).toEqual([]);
    expect(line.voiceText).toBe('[weary] ' + exp.text);
    // another take from changed words, then pick it
    const words = swap.locator('textarea');
    await expect(words).toHaveValue('[weary] ' + exp.text);
    await words.fill('[sighs] ' + exp.text);
    await swap.locator('button', { hasText: 'Make another take' }).click();
    await expect(swap.locator('.exp-take')).toHaveCount(2, { timeout: 20000 });
    await expect(swap.locator('.exp-take .chip.main')).toHaveCount(1);
    await swap.locator('.exp-take', { hasText: '[sighs]' }).locator('button', { hasText: 'Use this take' }).click();
    await studio.expectToast(/now speaks with take 2/);
    await expect(swap.locator('.exp-take', { hasText: '[sighs]' }).locator('.chip.main')).toHaveText('In use');
    line = studio.packFile('my_lines').lines.find(l => l.lineKey === step.lineKey);
    expect(line.voiceText).toBe('[sighs] ' + exp.text);
    // undo: the game line is back at its place, the new line is gone
    page.answer((d) => d.accept());
    await swap.locator('button', { hasText: 'Undo swap' }).click();
    await studio.expectToast(/The game line is back/);
    await expect(page.locator('.expreview .exp-swaps .exp-swap')).toHaveCount(0);
    await expect(page.locator('.expreview .exp-uses .exp-use')).toHaveCount(1);
    conv = studio.convInFile(id);
    expect([conv.steps[1].lineKey, conv.steps[1].voice, conv.steps[1].pauseBeforeMs, conv.steps[1].soundFormat]).toEqual([exp.key, exp.voice, 900, undefined]);
    expect(studio.packFile('my_lines').lines.find(l => l.lineKey === step.lineKey)).toBeUndefined();
    await studio.api('DELETE', `/api/conversations/${id}`);
  });

  test('the pack says how often it plays expansion lines, also when it is shared', async ({ page, studio }) => {
    const { exp } = await lines(studio);
    const made = await studio.api('POST', '/api/conversations', { name: 'E2E expansion pack ' + Date.now(), pack: 'my_lines', steps: [stepOf(exp, 0)] });
    await studio.open('Packs');
    // (an earlier spec may have added a second pack named "My lines (2)")
    const mine = page.locator('.citem.pk').filter({ has: page.locator('.n', { hasText: /^My lines$/ }) });
    await mine.click();
    const note = page.locator('section.editor .note.expnote');
    await expect(note).toContainText(/\d+ uses? of expansion lines/);
    await expect(mine.locator('.expmark')).toBeVisible();
    const dl = page.waitForEvent('download');
    await page.locator('.doc-actions a', { hasText: 'Export as .zip' }).click();
    await (await dl).cancel();
    await studio.expectToast(/uses? of expansion lines\. Players who don't own the Charting the Unknown expansion won't hear those lines/);
    await note.locator('button', { hasText: 'Replace with new voice lines…' }).click();
    await expect(page.locator('.expreview .expfocus')).toContainText('My lines');
    await page.locator('.expreview .expfocus button', { hasText: 'Show all' }).click();
    await expect(page.locator('.expreview .expfocus')).toHaveCount(0);
    await studio.api('DELETE', `/api/conversations/${made.item.id}`);
  });
});
