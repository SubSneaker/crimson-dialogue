// A dialogue's part in its rotation (web tool 0.8.0, CONTRACT.md 6l): the dialogue editor says it, and changing the start
// changes it at once; the Rotations tab marks every member (a dialogue's row, a whole pack's row) and says it in the
// rotation's sentence; a whole pack's row says which of its lines play only inside a dialogue; with a plugin before 0.9.0
// the game panel has one short note (and the editor one hint), with the current plugin neither.
'use strict';
const { test, expect } = require('../fixtures');
const { editor } = require('../helpers');
const { fillCondition } = require('../pickers');
const plugin = require('../plugin');

const ANY_TO_END = { kind: 'visione_memory', memories: [], toTheEnd: true };
const panel = (page) => page.locator('.drawer', { has: page.locator('h2', { hasText: /^Game/ }) });
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// a pack of its own for each test, so what other tests leave behind (a rotation holding a whole pack) never touches it
const freshPack = async (studio, name) => (await studio.api('POST', '/api/packs', { name })).item.id;

async function openDialogue(page, studio, name) {
  await studio.open('Dialogues');
  await page.locator('.clist .citem', { hasText: name }).first().click();
  await expect(editor(page).locator('.title input[aria-label="Dialogue name"]')).toHaveValue(name);
}

test.describe('a dialogue’s part in its rotation', () => {
  test('the dialogue editor says it, and a change of its start changes it at once', async ({ page, studio }) => {
    test.setTimeout(180000);
    const tag = 'E2Erole' + Date.now();
    const name = tag + ' talk', rname = tag + ' memories';
    const pid = await freshPack(studio, tag + ' pack');
    const id = (await studio.api('POST', '/api/conversations', { name, pack: pid, steps: [] })).item.id;
    const r = await studio.api('POST', '/api/rotations', { name: rname, pack: pid, trigger: ANY_TO_END, members: [{ type: 'conversation', id }] });
    await openDialogue(page, studio, name);
    const when = editor(page).locator('.card[data-tour=when]');
    await expect(when.locator('.inrot-role')).toHaveCount(1);
    const role = when.locator('.inrot-role', { hasText: rname });
    // by hand: one of the backups the rotation picks
    await expect(role).toHaveAttribute('data-role', 'backup');
    await expect(role).toHaveText(`Plays when “${rname}” picks it (one of its backups, taking turns with the others).`);
    await expect(when.locator('.inrot-head')).toContainText('how it plays there');
    const select = when.locator('label.field select').first();
    // any memory, not to the end: the same kind and wider than the rotation's, still a backup
    await select.selectOption('visione_memory');
    await expect(role).toHaveAttribute('data-role', 'backup');
    // one memory: made for that particular moment, so it plays first then
    const fd = await page.evaluate(() => S.info.triggers.find(t => t.kind === 'visione_memory').fields.find(f => f.name === 'memories'));
    await fillCondition(page, when.locator('.fields > .field').first(), fd);
    await expect(role).toHaveAttribute('data-role', 'particular');
    await expect(role).toHaveText(new RegExp(`^Plays when “.+” \\(a Visione memory\\) is over, ahead of the rotation “${esc(rname)}”, whose other dialogues are the backup\\.$`));
    await expect(editor(page).locator('p.summary')).toContainText(`ahead of the rotation “${rname}”`);
    await studio.saved();
    expect(studio.convInFile(id).trigger.memories.length).toBe(1);
    // another kind of start: at its own moment, under the rotation's conditions and switch
    await select.selectOption('companion_joined');
    await expect(role).toHaveAttribute('data-role', 'own');
    await expect(role).toHaveText(`Plays when a companion joins, at its own moment; the rotation “${rname}” adds its conditions and its on/off switch.`);
    await when.locator('.fields > .field').first().locator('label.check', { hasText: 'Oongka' }).locator('input').check();
    await expect(role).toHaveText(`Plays when Oongka joins, at its own moment; the rotation “${rname}” adds its conditions and its on/off switch.`);
    await studio.saved();
    expect(studio.convInFile(id).trigger).toEqual({ kind: 'companion_joined', who: ['Oongka'] });
    // its chance and "how often" count in a rotation too: shown like anywhere else, and its summary says them
    const often = editor(page).locator('.card[data-tour=often]');
    await often.locator('label.check', { hasText: 'Once per playthrough' }).locator('input').check();
    await expect(editor(page).locator('p.summary')).toContainText('Once per playthrough.');
    await expect(often.locator('h3')).toContainText('they count in the rotation too');
    await studio.saved();
    // the same start as the rotation's: a backup again
    await select.selectOption('visione_memory');                                   // any memory again (none picked)
    await expect(when.locator('.fields > .field').first().locator('.kchip')).toHaveCount(0);
    await when.locator('.fields input[type=checkbox]').first().check();             // to the end
    await expect(role).toHaveAttribute('data-role', 'backup');
    await studio.saved();
    expect(studio.convInFile(id).trigger).toEqual(ANY_TO_END);
    await studio.api('DELETE', `/api/rotations/${r.item.id}?force=1`);
  });

  test('the Rotations tab marks each member’s part, also inside a whole pack, and the lines a pack leaves to its dialogues', async ({ page, studio }) => {
    test.setTimeout(180000);
    const tag = 'E2Eparts' + Date.now();
    const pid = await freshPack(studio, tag + ' pack');
    const mine = await freshPack(studio, tag + ' loose');
    // a custom line of this pack, said by a dialogue of ANOTHER pack: the whole pack's row does not bring it in by itself
    const line = await studio.api('POST', '/api/recordings/write', { speaker: 'Kliff', caption: tag + ' rain words', lang: 'eng', pack: pid });
    const rec = line.item || line;
    const step = { speaker: 'Kliff', lineKey: rec.lineKey, voice: rec.voice, soundFormat: 1, pauseBeforeMs: 0, durationMs: 0 };
    await studio.api('POST', '/api/conversations', { name: tag + ' says it', pack: mine, steps: [step], when: { weatherIs: ['rainy'] } });
    const mk = (n, trigger, pack) => studio.api('POST', '/api/conversations', { name: tag + ' ' + n, pack: pack || pid, trigger, steps: [] });
    await mk('cow', { kind: 'visione_memory', memories: ['cd_seq_memory_e2e_cow_0001'], toTheEnd: false });
    await mk('joins', { kind: 'companion_joined', who: ['Oongka'] });
    await mk('in the pack', { kind: 'manual' });
    const goat = await mk('goat', { kind: 'visione_memory', memories: ['cd_seq_memory_e2e_goat_0001'], toTheEnd: false }, mine);
    const hand = await mk('by hand', { kind: 'manual' }, mine);
    const rname = tag + ' rotation';
    await studio.api('POST', '/api/rotations', { name: rname, pack: 'my_lines', trigger: ANY_TO_END, members: [
      { type: 'conversation', id: goat.item.id }, { type: 'conversation', id: hand.item.id }, { type: 'pack', id: pid }] });
    await studio.open('Rotations');
    await page.locator('.clist .citem', { hasText: rname }).click();
    const ed = editor(page);
    await expect(ed.locator('.title input[aria-label="Rotation name"]')).toHaveValue(rname);
    const row = (n) => ed.locator('.members .member', { hasText: n });
    await expect(row(tag + ' goat').locator('.mrole')).toHaveAttribute('data-role', 'particular');
    await expect(row(tag + ' goat').locator('.mrole')).toHaveText(/^Plays first when “.+” \(a Visione memory\) is over; this rotation’s backups do not play then$/);
    await expect(row(tag + ' by hand').locator('.mrole')).toHaveAttribute('data-role', 'backup');
    await expect(row(tag + ' by hand').locator('.mrole')).toHaveText('A backup: one of what this rotation picks from');
    const packRow = row(tag + ' pack');
    await expect(packRow.locator('.mrole')).toHaveAttribute('data-role', 'mixed');
    // web tool 0.8.1: a short count on the row (a pack may hold dozens), every name when pointed at
    await expect(packRow.locator('.mrole')).toHaveText('1 plays first at its own moment · 1 has another kind of start · 1 backup');
    await expect(packRow.locator('.mrole')).toHaveAttribute('title', `Play first at their own moment, ahead of the backups: ‘${tag} cow’. Play at their own moment (another kind of start): ‘${tag} joins’. The other 1 is a backup this rotation picks from.`);
    // the pack's line is said by "… says it" (another pack): only through that dialogue, with its conditions
    await expect(packRow).toContainText('brings in 3 dialogues and 0 custom lines right now');
    await expect(packRow).toContainText('1 more of its lines plays only inside the dialogue that says it');
    // the rotation's sentence: what plays when its moment comes, and what plays at its own moment
    const sentence = ed.locator('p.summary');
    await expect(sentence).toContainText('first a dialogue made for that particular moment, if one of the 2 made for one fits; otherwise one of the backups');
    await expect(sentence).toContainText('1 dialogue in it has another kind of start and plays at its own moment, with this rotation’s conditions and switch.');
    // the pack's dialogue in its own editor: in the rotation through its pack, first at its moment
    await openDialogue(page, studio, tag + ' cow');
    await expect(editor(page).locator('.inrot-role')).toHaveAttribute('data-role', 'particular');
    await expect(editor(page).locator('.inrot-head')).toContainText(`as part of its pack “${tag} pack”`);
  });

  test('a plugin before 0.9.0: one short note in the game panel, a hint in the editor; none with the current plugin', async ({ page, studio, st }) => {
    test.setTimeout(120000);
    const tag = 'E2Eolder' + Date.now();
    const name = tag + ' cow';
    const c = await studio.api('POST', '/api/conversations', { name, pack: await freshPack(studio, tag + ' pack'), steps: [],
      trigger: { kind: 'visione_memory', memories: ['cd_seq_memory_e2e_cow_0001'], toTheEnd: false } });
    await studio.api('POST', '/api/rotations', { name: tag + ' memories', pack: 'my_lines', trigger: ANY_TO_END, members: [{ type: 'conversation', id: c.item.id }] });
    const game = plugin.run(st.bridge, { older: true });
    try {
      await openDialogue(page, studio, name);
      await expect(page.locator('.pill')).toContainText('Game connected', { timeout: 10000 });
      const inrot = editor(page).locator('.inrot');
      await expect(inrot.locator('.hint', { hasText: 'until the Crimson Dialogue plugin is updated' })).toHaveText('The plugin last seen in your game still plays it only when the rotation picks it, until the Crimson Dialogue plugin is updated.');
      // there "Act as if…" is the rotation's moment, as before
      await expect(editor(page).locator('.doc-actions button', { hasText: 'Act as if its rotation’s moment came' })).toBeVisible();
      await page.locator('.pill').click();
      const note = panel(page).locator('.ownstart-old');
      await expect(note).toHaveCount(1);
      await expect(note).toHaveText('Dialogues in rotations still go by the rotation only until the Crimson Dialogue plugin is updated: their own start, and a backup’s own chance, count from then on.');
      await page.keyboard.press('Escape');
    } finally { game.stop(); }
    // the plugin that comes with this web tool lists "rotation:own_start": no note, no hint, and "Act as if its moment came"
    await page.locator('.pill').click();
    await expect(panel(page).locator('.ownstart-old')).toHaveCount(0, { timeout: 10000 });
    await page.keyboard.press('Escape');
    await expect(editor(page).locator('.inrot .hint', { hasText: 'until the Crimson Dialogue plugin is updated' })).toHaveCount(0);
    await expect(editor(page).locator('.doc-actions button', { hasText: /^Act as if its moment came$/ })).toBeVisible();
  });
});
