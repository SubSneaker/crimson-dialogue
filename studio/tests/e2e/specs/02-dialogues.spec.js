// Dialogues tab: the list, a new dialogue, its name, switch and pack, adding / writing / changing / moving / deleting
// lines, waits, listening, duplicate, delete, "Play in game" with no game, ticking several.
'use strict';
const { test, expect } = require('../fixtures');
const { editor, useLine, topSteps, chooseByText } = require('../helpers');

test.describe('Dialogues tab', () => {
  test('a new dialogue: name, switch, "Saved in" (another pack and a new pack), the pack link', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E basics ' + Date.now());
    expect(studio.convInFile(id).pack).toBe('my_lines');
    const name = 'E2E renamed ' + Date.now();
    await editor(page).locator('.title input[aria-label="Dialogue name"]').fill(name);
    await studio.saved();
    expect(studio.convInFile(id).name).toBe(name);
    await expect(page.locator('.clist .citem.sel .n')).toHaveText(name);

    await editor(page).locator('.title label.check', { hasText: 'Switched on' }).locator('input').uncheck();
    await studio.saved();
    expect(studio.convInFile(id).enabled).toBe(false);
    await editor(page).locator('.title label.check', { hasText: 'Switched on' }).locator('input').check();
    await studio.saved();
    expect(studio.convInFile(id).enabled).toBe(true);

    const other = await page.evaluate(() => S.packs.find(p => !p.readOnly && p.id !== 'my_lines').id);
    await editor(page).locator('#cdb-pack').selectOption(other);
    await studio.saved();
    expect(studio.convInFile(id).pack).toBe(other);

    const pname = 'E2E pack ' + Date.now();
    page.answer((d) => d.accept(pname));
    await editor(page).locator('#cdb-pack').selectOption('__new');
    await studio.expectToast(new RegExp('Made the pack “' + pname + '”'));
    await studio.saved();
    const newPack = await page.evaluate((n) => S.packs.find(p => p.name === n).id, pname);
    expect(studio.convInFile(id).pack).toBe(newPack);

    await editor(page).locator('.title button[aria-label="Open the pack"]').click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Packs');
    await expect(page.locator('input[aria-label="Pack name"]')).toHaveValue(pname);
  });

  test('"Add a line" (top and bottom), change a line by clicking it, waits, move, delete, listen', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E lines ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await expect(page.locator('.modal header b')).toHaveText('Add a line');
    const t1 = await useLine(page, 'Oongka', { source: 'Game' });
    await expect(topSteps(page)).toHaveCount(1);
    await expect(topSteps(page).first().locator('.linebox')).toContainText(t1.slice(0, 30));
    await editor(page).locator('.step-foot button', { hasText: 'Add a line' }).click();
    const t2 = await useLine(page, 'Kliff', { source: 'Game', nth: 1 });
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'sword', { source: 'Game', keyboard: true });
    await expect(topSteps(page)).toHaveCount(3);
    await studio.saved();
    let c = studio.convInFile(id);
    expect(c.steps.length).toBe(3);
    expect(c.steps[0].pauseBeforeMs).toBe(0);
    expect(c.steps[1].pauseBeforeMs).toBe(300);

    // the wait before line 2
    const wait = topSteps(page).nth(1).locator('.pause input');
    await wait.fill('1.5');
    await wait.press('Tab');
    await studio.saved();
    expect(studio.convInFile(id).steps[1].pauseBeforeMs).toBe(1500);

    // change line 2 by clicking its text: the picker says "Change line 2", the wait stays
    const oldKey = studio.convInFile(id).steps[1].lineKey;
    await topSteps(page).nth(1).locator('.linebox').click();
    await expect(page.locator('.modal header b')).toHaveText('Change line 2');
    await useLine(page, 'Damiane', { source: 'Game', nth: 2 });
    await studio.saved();
    c = studio.convInFile(id);
    expect(c.steps[1].lineKey).not.toBe(oldKey);
    expect(c.steps[1].pauseBeforeMs).toBe(1500);

    // move down, move up, the first's up and the last's down are greyed
    await expect(topSteps(page).first().locator('button[aria-label="Move up"]')).toBeDisabled();
    await expect(topSteps(page).last().locator('button[aria-label="Move down"]')).toBeDisabled();
    const k0 = c.steps[0].lineKey, k1 = c.steps[1].lineKey;
    await topSteps(page).first().locator('button[aria-label="Move down"]').click();
    await studio.saved();
    expect(studio.convInFile(id).steps.map(s => s.lineKey).slice(0, 2)).toEqual([k1, k0]);
    await topSteps(page).nth(1).locator('button[aria-label="Move up"]').click();
    await studio.saved();
    expect(studio.convInFile(id).steps.map(s => s.lineKey).slice(0, 2)).toEqual([k0, k1]);

    // who says it (the speaker of a game line)
    await topSteps(page).first().locator('.spk select').selectOption('controlled');
    await studio.saved();
    expect(studio.convInFile(id).steps[0].speaker).toBe('controlled');

    // listen to the whole dialogue, then stop
    const listen = editor(page).locator('.card[data-tour=steps] h3 button', { hasText: /Listen to the whole dialogue|Stop/ });
    await listen.click();
    await page.waitForTimeout(1200);
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: /Stop|Listen/ }).first().click();

    // delete the last line
    await topSteps(page).last().locator('button[aria-label="Take this line out"]').click();
    await studio.saved();
    expect(studio.convInFile(id).steps.length).toBe(2);
    expect(t2.length).toBeGreaterThan(0);
  });

  test('"Write a line" at the top writes a custom line without a voice into the dialogue', async ({ page, studio }) => {
    const id = await studio.newDialogue('E2E write ' + Date.now());
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Write a line' }).click();
    const dlg = page.locator('.modal.vwrite');
    await expect(dlg).toBeVisible();
    await dlg.locator('select[aria-label="Who says it"]').selectOption('Oongka');
    const words = 'Written by the browser test ' + Date.now();
    await dlg.locator('textarea').fill('[calm] ' + words);
    await dlg.locator('button', { hasText: 'Add the line' }).click();
    await expect(dlg).toHaveCount(0);
    await studio.expectToast(/Wrote the custom line/);
    await studio.saved();
    await expect(topSteps(page)).toHaveCount(1);
    await expect(topSteps(page).first()).toContainText(words);
    await expect(topSteps(page).first().locator('.warn')).toContainText('No voice yet');
    await expect(editor(page).locator('.note', { hasText: 'no voice yet' })).toBeVisible();
    const c = studio.convInFile(id);
    expect(c.steps.length).toBe(1);
    expect(c.steps[0].speaker).toBe('Oongka');
    const rec = studio.packFile('my_lines').lines.find(l => l.lineKey === c.steps[0].lineKey);
    expect(rec.captions.eng).toBe(words);
    // a second written line starts as someone else (a reply); Esc closes the dialog without writing
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Write a line' }).click();
    await expect(dlg.locator('select[aria-label="Who says it"]')).not.toHaveValue('Oongka');
    await page.keyboard.press('Escape');
    await expect(dlg).toHaveCount(0);
    expect(studio.convInFile(id).steps.length).toBe(1);
  });

  test('duplicate, delete, and "Play in game" with no game running', async ({ page, studio }) => {
    const name = 'E2E dup ' + Date.now();
    const id = await studio.newDialogue(name);
    await editor(page).locator('.card[data-tour=steps] h3 button', { hasText: 'Add a line' }).click();
    await useLine(page, 'hello', { source: 'Game' });
    await studio.saved();
    const play = editor(page).locator('.doc-actions button', { hasText: 'Play in game' });
    await expect(play).toBeDisabled();
    await expect(play).toHaveAttribute('title', /Start the game with Crimson Dialogue/);
    await expect(editor(page).locator('.doc-actions button', { hasText: 'Act as if its moment came' })).toBeDisabled();

    await editor(page).locator('.doc-actions button[title="Duplicate"]').click();
    await studio.expectToast('Duplicated');
    const dupId = await page.evaluate(() => S.activeConv);
    expect(dupId).not.toBe(id);
    expect(studio.convInFile(dupId).steps.length).toBe(1);
    const note = editor(page).locator('.copynote');
    await expect(note).toContainText('This is a copy of “' + name + '”');
    await expect(note).not.toContainText('Both start at the same moment');      // it starts by hand
    await note.locator('button', { hasText: 'Keep them' }).click();
    await expect(note).toHaveCount(0);

    page.answer((d) => { expect(d.type()).toBe('confirm'); d.accept(); });
    await editor(page).locator('.doc-actions button[title="Delete"]').click();
    await studio.expectToast('Deleted');
    await expect.poll(() => studio.convInFile(dupId)).toBeNull();
    expect(studio.convInFile(id)).not.toBeNull();
  });

  test('“Duplicate this dialogue”: what was just typed is in it, its row in the rotation too, and new words are a new line', async ({ page, studio }) => {
    test.setTimeout(150000);
    const tag = 'E2Etwin' + Date.now();
    const words = 'Out of my way, ' + tag;
    const rec = await studio.api('POST', '/api/recordings/write', { speaker: 'Damian', caption: words, lang: 'eng', pack: 'my_lines' });
    const st = await studio.api('GET', `/api/recordings/${rec.id}/step?lang=eng`);
    const step = { speaker: st.speaker, lineKey: st.lineKey, voice: st.voice, pauseBeforeMs: 0, durationMs: st.durationMs || 0, soundFormat: st.soundFormat };
    const id = (await studio.api('POST', '/api/conversations', { name: tag, pack: 'my_lines', steps: [step], when: { combat: 'fighting' } })).item.id;
    const rot = (await studio.api('POST', '/api/rotations', { name: tag + ' shouts', pack: 'my_lines',
      members: [{ type: 'conversation', id, ownWhen: true, quietOthers: true, when: { playingAs: ['Kliff'] } }] })).item.id;
    await studio.open('Dialogues');
    await page.locator('.clist input[aria-label="Find dialogues"]').fill(tag);
    await page.locator('.clist .citem', { hasText: tag }).first().click();
    const nameBox = editor(page).locator('.title input[aria-label="Dialogue name"]');
    await expect(nameBox).toHaveValue(tag);

    // typed and duplicated at once: the copy has the new notes, and so has the original
    await editor(page).locator('textarea').last().fill('typed a moment ago');
    await editor(page).locator('.title button', { hasText: 'Duplicate this dialogue' }).click();
    await expect(nameBox).toHaveValue(tag + ' (copy)');
    await expect(nameBox).toBeFocused();
    const copy = await page.evaluate(() => S.activeConv);
    expect(copy).not.toBe(id);
    const [a, b] = [studio.convInFile(id), studio.convInFile(copy)];
    expect(a.notes).toBe('typed a moment ago');
    for (const k of ['notes', 'steps', 'when', 'trigger', 'repeat', 'chancePercent', 'pack']) expect(b[k], k).toEqual(a[k]);
    const ms = studio.rotationInFile(rot).members;
    expect(ms.map(m => m.id)).toEqual([id, copy]);
    expect(ms[1]).toEqual(Object.assign({}, ms[0], { id: copy }));
    const note = editor(page).locator('.copynote');
    await expect(note).toContainText('it is in “' + tag + ' shouts” with the same settings');

    // the line is still the one the original says: the field says so, and offers a new line with the words typed
    await editor(page).locator('.ltext-edit').first().click();
    const also = editor(page).locator('.ltext-also');
    await expect(also).toContainText('Also said in “' + tag + '”: the words change there too.');
    await editor(page).locator('.ltext-in').fill('Move, ' + tag);
    await also.locator('a', { hasText: 'Write a new line here instead' }).click();
    const dlg = page.locator('.modal.vwrite');
    await expect(dlg).toBeVisible();
    await expect(dlg.locator('textarea')).toHaveValue('Move, ' + tag);
    await expect(dlg.locator('select[aria-label="Who says it"]')).toHaveValue('Damian');
    await dlg.locator('button', { hasText: 'Add the line' }).click();
    await expect(dlg).toHaveCount(0);
    await expect(note).toHaveCount(0);                                        // its lines are its own now
    await expect.poll(() => studio.convInFile(copy).steps[0].lineKey).not.toBe(rec.lineKey);
    expect(studio.convInFile(copy).steps.length).toBe(1);
    expect(studio.convInFile(id).steps[0].lineKey).toBe(rec.lineKey);
    expect(studio.packFile('my_lines').lines.find(l => l.lineKey === rec.lineKey).captions.eng).toBe(words);

    // a line said nowhere else has no such note
    await editor(page).locator('.ltext-edit').first().click();
    const field = editor(page).locator('.ltext-in');
    await expect(field).toBeFocused();
    await expect(also).toHaveCount(0);
    await expect(editor(page).locator('.ltext-edit')).toHaveCount(0);         // the field stands in for the words, not next to them
    // two rows of words stay two rows
    await field.fill('Move,');
    await field.press('Shift+Enter');
    await field.pressSequentially(tag);
    await field.press('Enter');
    await expect(field).toHaveCount(0);
    const mine = studio.convInFile(copy).steps[0].lineKey;
    const said = () => studio.packFile('my_lines').lines.find(l => l.lineKey === mine).captions.eng;
    await expect.poll(said).toBe('Move,\n' + tag);
    await editor(page).locator('.ltext-edit').first().click();
    await field.press('End');
    await field.pressSequentially('!');
    await field.press('Enter');
    await expect.poll(said).toMatch(/^Move,!?\nE2Etwin\d+!?$/);

    // once more from the copy, and its lines taken out: the start and conditions stay
    await editor(page).locator('.title button', { hasText: 'Duplicate this dialogue' }).click();
    await expect(nameBox).toHaveValue(tag + ' (copy 2)');
    const third = await page.evaluate(() => S.activeConv);
    await editor(page).locator('.copynote button', { hasText: 'Take its lines out' }).click();
    await expect.poll(() => studio.convInFile(third).steps.length).toBe(0);
    expect(studio.convInFile(third).when).toEqual(a.when);
    expect(studio.convInFile(copy).steps.length).toBe(1);
    expect(studio.rotationInFile(rot).members.map(m => m.id)).toEqual([id, copy, third]);
    for (const x of [third, copy, id]) await studio.api('DELETE', '/api/conversations/' + x);
    await studio.api('DELETE', '/api/rotations/' + rot + '?force=1');
  });

  test('a copy with a start of its own says that both start at once', async ({ page, studio }) => {
    const tag = 'E2Emeet' + Date.now();
    const id = (await studio.api('POST', '/api/conversations', { name: tag, steps: [{ speaker: 'Kliff', lineKey: 'aidialogstringinfo_hello_00001', voice: 'unique_kliff' }], trigger: { kind: 'combat_end' } })).item.id;
    await studio.open('Dialogues');
    await page.locator('.clist input[aria-label="Find dialogues"]').fill(tag);
    await page.locator('.clist .citem', { hasText: tag }).first().click();
    await editor(page).locator('.title button', { hasText: 'Duplicate this dialogue' }).click();
    await expect(editor(page).locator('.copynote')).toContainText('Both start at the same moment');
    const copy = await page.evaluate(() => S.activeConv);
    expect(studio.convInFile(copy).trigger.kind).toBe('combat_end');
    for (const x of [copy, id]) await studio.api('DELETE', '/api/conversations/' + x);
  });

  test('the list: filters, group by pack, ticking several (switch off/on, duplicate, move, delete)', async ({ page, studio }) => {
    const tag = 'E2Ebulk' + Date.now();
    const a = await studio.newDialogue(tag + ' one');
    const b = await studio.newDialogue(tag + ' two');
    const list = page.locator('.clist');
    await list.locator('input[aria-label="Find dialogues"]').fill(tag);
    await expect(list.locator('.citem')).toHaveCount(2);
    for (const label of ['Pack', 'What starts it', 'Speaker', 'Switched on or off']) {
      const sel = list.locator(`select[aria-label="${label}"]`);
      const opts = await sel.locator('option').evaluateAll(os => os.map(o => o.value));
      for (const v of opts.slice(0, 3)) { await sel.selectOption(v); await page.waitForTimeout(100); }
      await sel.selectOption('');
    }
    await expect(list.locator('.citem')).toHaveCount(2);
    await list.locator('label.groupby input').check();
    await expect(list.locator('.groupname')).toHaveCount(1);
    await list.locator('label.groupby input').uncheck();

    await list.locator('.bulkbar input[aria-label="Tick every dialogue shown"]').check();
    await expect(list.locator('.bulkbar')).toContainText('2 ticked');
    await list.locator('.bulkbar button', { hasText: 'Switch off' }).click();
    await studio.expectToast('Switched off: 2');
    expect(studio.convInFile(a).enabled).toBe(false);
    await list.locator('.bulkbar button', { hasText: 'Switch on' }).click();
    await studio.expectToast('Switched on: 2');
    expect(studio.convInFile(b).enabled).toBe(true);
    const pname = 'E2E moved ' + Date.now();
    page.answer((d) => d.accept(pname));
    await list.locator('.bulkbar button', { hasText: 'Move to pack…' }).click();
    await studio.expectToast('Moved: 2');
    const pid = await page.evaluate((n) => S.packs.find(p => p.name === n).id, pname);
    expect(studio.convInFile(a).pack).toBe(pid);
    await list.locator('.bulkbar button', { hasText: 'Duplicate' }).click();
    await studio.expectToast('Duplicated: 2');
    await expect(list.locator('.citem')).toHaveCount(4);
    await list.locator('.bulkbar input[aria-label="Tick every dialogue shown"]').check();
    page.answer((d) => d.accept());
    await list.locator('.bulkbar button', { hasText: 'Delete' }).click();
    await studio.expectToast('Deleted: 4');
    await expect(list.locator('.citem')).toHaveCount(0);
    expect(studio.convInFile(a)).toBeNull();
    await list.locator('input[aria-label="Find dialogues"]').fill('');
  });

  test('switching between dialogues keeps each one’s changes', async ({ page, studio }) => {
    const a = await studio.newDialogue('E2E switch A ' + Date.now());
    const b = await studio.newDialogue('E2E switch B ' + Date.now());
    await page.locator('.clist .citem', { hasText: 'E2E switch A' }).click();
    await editor(page).locator('textarea[placeholder^="Anything you want to remember"]').fill('notes of A');
    // switch away before the save happens: the change is saved on the way out
    await page.locator('.clist .citem', { hasText: 'E2E switch B' }).click();
    await expect(editor(page).locator('.title input[aria-label="Dialogue name"]')).toHaveValue(/E2E switch B/);
    await expect.poll(() => studio.convInFile(a).notes).toBe('notes of A');
    await editor(page).locator('textarea[placeholder^="Anything you want to remember"]').fill('notes of B');
    await studio.saved();
    expect(studio.convInFile(b).notes).toBe('notes of B');
    expect(studio.convInFile(a).notes).toBe('notes of A');
  });
});

module.exports = { chooseByText };
