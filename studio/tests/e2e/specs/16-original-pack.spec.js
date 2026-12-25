// Crimson Dialogue 0.4.0 (CONTRACT.md 6o): the name and logo on the page, and the notice when the Crimson Dialogue
// Original Pack (the read-only packs next to the program folder; the sandbox's is an empty temporary folder) is not
// installed: on top of every page until "Not now" (remembered in the browser), in the Packs list, on the tour's first
// step; gone once a pack of it is there.
'use strict';
const fs = require('fs');
const path = require('path');
const { test, expect } = require('../fixtures');
const { openTour } = require('../helpers');

const NOTICE = 'The Crimson Dialogue Original Pack is not installed. Crimson Dialogue is made around it, and it is the only content pack that is supported and kept up to date. Get it from the mod’s Nexus page, under Files: “Crimson Dialogue Original Pack”.';

test.describe('Crimson Dialogue: the name, and the Original Pack', () => {
  test('the page is called Crimson Dialogue Studio, with its logo and emblem', async ({ page, studio }) => {
    await studio.open('Lines');
    await expect(page).toHaveTitle('Crimson Dialogue Studio');
    const logo = page.locator('header.top .brand img.brand-logo');
    await expect(logo).toBeVisible();
    await expect(logo).toHaveAttribute('alt', 'Crimson Dialogue');
    expect(await logo.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true);
    expect(await page.locator('link[rel=icon]').first().getAttribute('href')).toBe('/img/emblem_32.png');
    // a narrow window shows the emblem instead
    await page.setViewportSize({ width: 800, height: 800 });
    await expect(page.locator('header.top .brand img.brand-emblem')).toBeVisible();
    await expect(logo).toBeHidden();
    expect((await studio.api('GET', '/api/info')).version).toBe('0.5.0');
  });

  test('not installed: said on every page, in the Packs list and on the tour, until "Not now"', async ({ page, studio, st }) => {
    expect(fs.readdirSync(st.cdbPacks)).toEqual([]);
    await studio.open('Lines');
    const banner = page.locator('.note.banner.noorig');
    await expect(banner).toBeVisible();
    await expect(banner).toContainText(NOTICE);
    await expect(banner.locator('.id')).toHaveText((await studio.api('GET', '/api/info')).packsFolder);
    await studio.tab('Dialogues');
    await expect(banner).toBeVisible();
    // the Packs tab says it in its list instead
    await banner.locator('button', { hasText: 'Open the Packs tab' }).click();
    await expect(page.locator('nav.tabs button.on')).toHaveText('Packs');
    await expect(banner).toHaveCount(0);
    await expect(page.locator('.note.noorig-pack')).toContainText(NOTICE);
    // the tour's first step
    await openTour(page);
    const card = page.locator('.tour-card');
    await expect(card.locator('.tour-note')).toHaveText(NOTICE);
    await card.locator('button', { hasText: 'Next' }).click();
    await expect(card.locator('.tour-note')).toHaveCount(0);
    await card.locator('button', { hasText: 'Skip the tour' }).click();
    // "Not now": gone from the top of the pages, also after loading again; the Packs list keeps it
    await studio.tab('Lines');
    await banner.locator('button', { hasText: 'Not now' }).click();
    await expect(banner).toHaveCount(0);
    await studio.open('Lines');
    await expect(page.locator('section.results input[aria-label="Search lines"]')).toBeVisible();
    await expect(banner).toHaveCount(0);
    await studio.tab('Packs');
    await expect(page.locator('.note.noorig-pack')).toBeVisible();
  });

  test('author mode (the PC that makes the Original Pack): no notice anywhere, one line in the Packs list instead', async ({ page, studio, st }) => {
    expect(fs.readdirSync(st.cdbPacks)).toEqual([]);
    await studio.api('PUT', '/api/settings', { authorMode: true });
    try {
      await studio.open('Lines');
      await expect(page.locator('section.results input[aria-label="Search lines"]')).toBeVisible();
      await expect(page.locator('.note.banner.noorig')).toHaveCount(0);
      await studio.tab('Packs');
      await expect(page.locator('.note.noorig-pack')).toHaveCount(0);
      await expect(page.locator('.noorig-author')).toContainText('this PC makes the Original Pack');
      await openTour(page);
      await expect(page.locator('.tour-card .tour-note')).toHaveCount(0);
      await page.locator('.tour-card button', { hasText: 'Skip the tour' }).click();
    } finally {
      await studio.api('PUT', '/api/settings', { authorMode: false });
    }
    await studio.open('Lines');
    await expect(page.locator('.note.banner.noorig')).toBeVisible();
  });

  test('installed: no notice, its packs listed as the Original Pack', async ({ page, studio, st }) => {
    const folder = path.join(st.cdbPacks, 'e2e_original');
    fs.mkdirSync(folder, { recursive: true });
    fs.writeFileSync(path.join(folder, 'pack.json'), JSON.stringify({ format: 1, id: 'e2e_original', name: 'E2E Original Pack part',
      author: 'Crimson Dialogue', description: '', lines: [], conversations: [], areas: [], rotations: [] }));
    try {
      await studio.open('Lines');
      await expect(page.locator('section.results input[aria-label="Search lines"]')).toBeVisible();
      await expect(page.locator('.note.banner.noorig')).toHaveCount(0);
      await studio.tab('Packs');
      await expect(page.locator('.note.noorig-pack')).toHaveCount(0);
      await expect(page.locator('.citem.pk', { hasText: 'E2E Original Pack part' })).toBeVisible();
      await expect(page.locator('.groupname.eyebrow', { hasText: /^Original Pack$/ })).toBeVisible();
      await openTour(page);
      await expect(page.locator('.tour-card h3')).toHaveText('Welcome to Crimson Dialogue Studio');
      await expect(page.locator('.tour-card .tour-note')).toHaveCount(0);
      await page.locator('.tour-card button', { hasText: 'Skip the tour' }).click();
    } finally {
      fs.rmSync(folder, { recursive: true, force: true });
    }
  });
});
