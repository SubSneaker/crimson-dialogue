// Lines made and changed where they are used (web tool 0.4.0, the author: "add lines directly from the search when they don't
// exist", "creating lines possible directly from rotations as well", "edit the line text in case of mistakes, not just
// in the pack page"): a line search that finds nothing offers "Write a new line: “…”", which opens the Write a line window
// with the words typed and puts the new line where it was being added (a dialogue at that place, a rotation as a member,
// in that dialogue's or rotation's pack); the Rotations tab's own "Write a line"; a custom line's words changed with the
// pencil in a dialogue's line, a line inside a branch, a rotation's row and the Lines tab's panel, with the Packs tab's
// rules (the other languages stay, audio tags go to the voice only, Esc puts the words back).
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, topSteps } = require('../helpers');

const picker = (page) => page.locator('.modal[role=dialog]').filter({ has: page.locator('.browser.pick') });
const writeWin = (page) => page.locator('.modal.vwrite');

// type words nobody says into the open line picker (or the Lines tab) and press "Write a new line: “…”"
async function writeFromEmptySearch(page, scope, words, opts = {}) {
  if (opts.speaker) {
    const btn = scope.locator('.filters .quick button', { hasText: new RegExp('^' + opts.speaker + '$') });
    const narrow = !(await btn.isVisible());
    if (narrow) await scope.locator('.filters-toggle').click();
    await btn.click();
    if (narrow) await scope.locator('.filters-toggle').click();
  }
  await scope.locator('input[aria-label="Search lines"]').fill(words);
  const row = scope.locator('.list .empty .writenew');
  await expect(row).toBeVisible();
  await expect(row).toContainText('Write a new line: “' + words + '”');
  await row.click();
  await expect(writeWin(page)).toBeVisible();
  await expect(writeWin(page).locator('textarea')).toHaveValue(words);
}

// a custom line's row: its words, then the pencil, the field, Enter
async function changeWords(page, scope, words) {
  await scope.locator('.ltext-edit').first().click();
  const box = scope.locator('.ltext-in');
  await expect(box).toBeFocused();
  await box.fill(words);
  await box.press('Enter');
  await expect(box).toHaveCount(0);
}

const recByKey = (studio, pack, key) => studio.packFile(pack).lines.find(l => l.lineKey === key);

test.describe('Lines written and changed where they are used', () => {
  test('a dialogue: "Write a new line" from a search that finds nothing lands where the line was being added', async ({ page, studio }) => {
    const tag = 'E2Ewrite' + Date.now();
    const pack = (await studio.api('POST', '/api/packs', { name: tag + ' pack' })).item.id;
    const id = await studio.newDialogue(tag);
    await editor(page).locator('#cdb-pack').selectOption(pack);
    await studio.saved();
    expect(studio.convInFile(id).pack).toBe(pack);
    // two game lines first
    for (let k = 0; k < 2; k++) {
      await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
      await useLine(page, k ? 'Oongka' : 'hello', { source: 'Game' });
      await studio.saved();
    }
    await expect(topSteps(page)).toHaveCount(2);
    const before = studio.convInFile(id).steps.map(s => s.lineKey);

    // "Add a line": nothing found, written, at the end, in the dialogue's pack
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    const end = tag + ' said at the end';
    await writeFromEmptySearch(page, picker(page), end);
    await expect(picker(page)).toHaveCount(0);
    await expect(writeWin(page).locator('.body p')).toContainText(tag + ' pack');
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await expect(writeWin(page)).toHaveCount(0);
    await studio.expectToast(/Wrote the custom line/);
    await studio.saved();
    await expect(topSteps(page)).toHaveCount(3);
    await expect(topSteps(page).nth(2)).toContainText(end);
    let c = studio.convInFile(id);
    expect(c.steps.slice(0, 2).map(s => s.lineKey)).toEqual(before);
    expect(c.steps[2].soundFormat).toBe(1);
    expect(recByKey(studio, pack, c.steps[2].lineKey).captions.eng).toBe(end);

    // "Change line 1": the speaker picked in the search says it, it takes line 1's place and keeps line 2 and 3
    await topSteps(page).nth(0).locator('.linebox').click();
    await expect(picker(page).locator('header')).toContainText('Change line 1');
    const first = tag + ' said first instead';
    await writeFromEmptySearch(page, picker(page), first, { speaker: 'Oongka' });
    await expect(writeWin(page).locator('select[aria-label="Who says it"]')).toHaveValue('Oongka');
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await expect(writeWin(page)).toHaveCount(0);                                   // (written: only then is there something to save)
    await studio.saved();
    await expect(topSteps(page)).toHaveCount(3);
    await expect(topSteps(page).nth(0)).toContainText(first);
    c = studio.convInFile(id);
    expect(c.steps[0].speaker).toBe('Oongka');
    expect(c.steps[0].pauseBeforeMs).toBe(0);
    expect(recByKey(studio, pack, c.steps[0].lineKey).captions.eng).toBe(first);
    expect(c.steps[1].lineKey).toBe(before[1]);
    expect(recByKey(studio, pack, c.steps[2].lineKey).captions.eng).toBe(end);

    // the quieter "Write a new line" in the search bar when lines are found; Esc in the window writes nothing
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await picker(page).locator('input[aria-label="Search lines"]').fill('hello');
    await expect(picker(page).locator('.list .row').first()).toBeVisible();
    await picker(page).locator('.searchbar .writenew-q').click();
    await expect(writeWin(page).locator('textarea')).toHaveValue('hello');
    await page.keyboard.press('Escape');
    await expect(writeWin(page)).toHaveCount(0);
    expect(studio.convInFile(id).steps.length).toBe(3);

    // the bottom of the list has "Write a line" too
    await editor(page).locator('.step-foot button', { hasText: 'Write a line' }).click();
    await expect(writeWin(page).locator('textarea')).toHaveValue('');
    await writeWin(page).locator('textarea').fill(tag + ' from the bottom');
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await studio.saved();
    await expect(topSteps(page)).toHaveCount(4);
    await expect(topSteps(page).nth(3)).toContainText(tag + ' from the bottom');
  });

  test('a rotation: a line written from its search and with "Write a line" becomes a member, in the rotation\'s pack', async ({ page, studio }) => {
    const tag = 'E2Ewrot' + Date.now();
    const pack = (await studio.api('POST', '/api/packs', { name: tag + ' pack' })).item.id;
    const rid = (await studio.api('POST', '/api/rotations', { name: tag + ' rotation', pack })).item.id;
    await studio.open();
    await page.evaluate((id) => { S.activeRotation = id; }, rid);
    await studio.tab('Rotations');
    const ed = editor(page);
    await expect(ed.locator('.title input[aria-label="Rotation name"]')).toHaveValue(tag + ' rotation');

    await ed.locator('.sec-actions button', { hasText: /^\s*A line\s*$/ }).click();
    const one = tag + ' a line of its own';
    await writeFromEmptySearch(page, picker(page), one, { speaker: 'Damiane' });
    await expect(writeWin(page).locator('.body p')).toContainText(tag + ' pack');
    await expect(writeWin(page).locator('select[aria-label="Who says it"]')).toHaveValue('Damian');
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await studio.expectToast(/Wrote the line and put it into/);
    await expect(ed.locator('.members .member')).toHaveCount(1);
    await expect(ed.locator('.members .member').first()).toContainText(one);
    await expect.poll(() => (studio.rotationInFile(rid).members || []).length).toBe(1);
    let m = studio.rotationInFile(rid).members[0];
    expect(m).toMatchObject({ type: 'line', custom: true });
    expect(recByKey(studio, pack, m.lineKey)).toMatchObject({ speaker: 'Damian', captions: { eng: one } });

    // "Write a line" next to the other ways to put something in: said by the speaker of the last line by default
    await ed.locator('.sec-actions button', { hasText: 'Write a line' }).click();
    await expect(writeWin(page)).toBeVisible();
    await expect(writeWin(page).locator('.body p')).toContainText(tag + ' pack');
    await expect(writeWin(page).locator('select[aria-label="Who says it"]')).toHaveValue('Damian');
    await writeWin(page).locator('select[aria-label="Who says it"]').selectOption('Kliff');
    const two = tag + ' written for the rotation';
    await writeWin(page).locator('textarea').fill(two);
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await expect(ed.locator('.members .member')).toHaveCount(2);
    await expect(ed.locator('.members .member').nth(1)).toContainText(two);
    await expect.poll(() => (studio.rotationInFile(rid).members || []).length).toBe(2);
    m = studio.rotationInFile(rid).members[1];
    expect(recByKey(studio, pack, m.lineKey)).toMatchObject({ speaker: 'Kliff', captions: { eng: two } });
    // the written lines have no voice yet, so nothing else changed
    expect(studio.packFile(pack).lines.every(l => l.noSound)).toBe(true);
  });

  test('a custom line\'s words changed in a dialogue, inside a branch, in a rotation row and on the Lines tab', async ({ page, studio }) => {
    test.setTimeout(150000);
    const tag = 'E2Eedit' + Date.now();
    const pack = (await studio.api('POST', '/api/packs', { name: tag + ' pack' })).item.id;
    const a = await studio.api('POST', '/api/recordings/write', { speaker: 'Kliff', caption: tag + ' first words', pack });
    const b = await studio.api('POST', '/api/recordings/write', { speaker: 'Oongka', caption: tag + ' in the branch', pack });
    // another language and its "translated automatically" mark, as Translate leaves them
    await studio.api('PUT', `/api/recordings/${a.id}`, { captions: { fre: 'Premiers mots' } });
    const stepOf = async (r) => { const st = await studio.api('GET', `/api/recordings/${r.id}/step?lang=eng`); return { speaker: st.speaker, lineKey: st.lineKey, voice: st.voice, pauseBeforeMs: 0, durationMs: 0, soundFormat: 1 }; };
    const conv = (await studio.api('POST', '/api/conversations', { name: tag, pack, steps: [await stepOf(a),
      { type: 'branch', ifNone: 'continue', branches: [{ if: { present: ['Oongka'] }, label: '', steps: [await stepOf(b)] }] }] })).item;
    const rid = (await studio.api('POST', '/api/rotations', { name: tag + ' rotation', pack, members: [{ type: 'line', lineKey: a.lineKey, custom: true }] })).item.id;
    await studio.open();
    await page.evaluate((id) => { S.activeConv = id; }, conv.id);
    await studio.tab('Dialogues');
    await expect(editor(page).locator('.title input[aria-label="Dialogue name"]')).toHaveValue(tag);

    // a top line: Esc puts the words back, Enter saves them
    const top = topSteps(page).first();
    await expect(top).toContainText(tag + ' first words');
    await top.locator('.ltext-edit').click();
    await top.locator('.ltext-in').fill('not kept');
    await top.locator('.ltext-in').press('Escape');
    await expect(top.locator('.ltext-in')).toHaveCount(0);
    await expect(top).toContainText(tag + ' first words');
    await expect(picker(page)).toHaveCount(0);           // the pencil is not "choose another line"
    const changed = tag + ' changed words';
    await changeWords(page, top, '[sighs] ' + changed);
    await studio.expectToast('Saved.');
    await expect(top).toContainText(changed);
    await expect(top).not.toContainText('[sighs]');
    let rec = recByKey(studio, pack, a.lineKey);
    expect(rec.captions.eng).toBe(changed);               // audio tags go to its voice only, as on the Packs tab
    expect(rec.voiceText).toBe('[sighs] ' + changed);
    expect(rec.captions.fre).toBe('Premiers mots');       // the other languages stay
    expect(studio.convInFile(conv.id).steps[0].lineKey).toBe(a.lineKey);   // still the same line in the dialogue
    // a game line has no pencil
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'hello', { source: 'Game' });
    await studio.saved();
    await expect(topSteps(page).nth(2).locator('.ltext-edit')).toHaveCount(0);

    // a line inside a branch
    const inWay = editor(page).locator('.lane .step').first();
    await expect(inWay).toContainText(tag + ' in the branch');
    await changeWords(page, inWay, tag + ' branch words fixed');
    await expect(inWay).toContainText(tag + ' branch words fixed');
    expect(recByKey(studio, pack, b.lineKey).captions.eng).toBe(tag + ' branch words fixed');

    // the rotation row shows the words changed in the dialogue; changed there, the dialogue shows them
    await page.evaluate((id) => { S.activeRotation = id; }, rid);
    await studio.tab('Rotations');
    const row = editor(page).locator('.members .member').first();
    await expect(row).toContainText(changed);
    await changeWords(page, row, tag + ' words from the rotation');
    await studio.expectToast('Saved.');
    await expect(row).toContainText(tag + ' words from the rotation');
    rec = recByKey(studio, pack, a.lineKey);
    expect(rec.captions.eng).toBe(tag + ' words from the rotation');
    expect(rec.voiceText).toBeUndefined();               // other words now: the tags written before are not kept
    expect(rec.captions.fre).toBe('Premiers mots');
    expect(studio.rotationInFile(rid).members.length).toBe(1);
    expect(studio.rotationInFile(rid).members[0]).toMatchObject({ type: 'line', lineKey: a.lineKey, custom: true });
    await studio.tab('Dialogues');
    await expect(topSteps(page).first()).toContainText(tag + ' words from the rotation');

    // the Lines tab's panel, and its list
    await studio.tab('Lines');
    await page.locator('section.results input[aria-label="Search lines"]').fill(tag + ' words from');
    const listRow = page.locator('.browser .list .row').first();
    await expect(listRow).toContainText(tag + ' words from the rotation');
    await listRow.click();
    const panel = page.locator('.browser .detail');
    await expect(panel.locator('.big')).toContainText(tag + ' words from the rotation');
    await changeWords(page, panel.locator('.big'), tag + ' words from the Lines tab');
    await expect(panel.locator('.big')).toContainText(tag + ' words from the Lines tab');
    await expect(listRow).toContainText(tag + ' words from the Lines tab');
    expect(recByKey(studio, pack, a.lineKey).captions.eng).toBe(tag + ' words from the Lines tab');

    // the Packs tab shows them
    await page.evaluate(([p, r]) => { S.packFocus = { pack: p, line: r }; S.tab = 'packs'; }, [pack, a.id]);
    await expect(page.locator('#line-' + a.id + ' textarea.recp-caption')).toHaveValue(tag + ' words from the Lines tab');
    // and the game's file has them
    await studio.api('POST', '/api/conversations/publish');
  });

  test('the Lines tab: "Write a new line" when nothing is found adds it to the dialogue under "Add to"', async ({ page, studio }) => {
    const tag = 'E2Ewlines' + Date.now();
    const id = await studio.newDialogue(tag);
    await studio.tab('Lines');
    await expect(page.locator('.searchbar .addto select')).toHaveValue(id);
    const words = tag + ' written on the Lines tab';
    const scope = page.locator('.browser:not(.pick)');
    await writeFromEmptySearch(page, scope, words);
    await writeWin(page).locator('button', { hasText: 'Add the line' }).click();
    await studio.expectToast(/Wrote the line and added it to/);
    await expect.poll(() => (studio.convInFile(id).steps || []).length).toBe(1);
    const c = studio.convInFile(id);
    expect(recByKey(studio, c.pack, c.steps[0].lineKey).captions.eng).toBe(words);
  });

  test('while the custom lines are still on their way no line is called deleted', async ({ page, studio }) => {
    const rec = page.waitForRequest(/\/api\/recordings$/);
    let go; const held = new Promise(r => { go = r; });
    await page.route(/\/api\/recordings$/, async (route) => { await held; await route.continue(); });
    await page.goto(studio.base + '/');
    await rec;
    await page.waitForFunction(() => typeof S !== 'undefined' && S.convs.some(c => (c.steps || []).some(s => s.soundFormat)));
    await page.evaluate(() => { S.activeConv = S.convs.find(c => (c.steps || []).some(s => s.soundFormat)).id; S.tab = 'conversations'; });
    await expect(page.locator('section.editor')).toContainText('Loading…');
    await expect(page.locator('body')).not.toContainText(/deleted line|This line was deleted/);
    go();
    await expect(page.locator('section.editor')).not.toContainText('Loading…');
    await expect(page.locator('body')).not.toContainText(/deleted line|This line was deleted/);
  });
});
