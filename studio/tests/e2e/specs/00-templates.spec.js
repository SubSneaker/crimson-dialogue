// Every component template of the page compiles, every expression in it is JavaScript, every call passes what the
// called function needs, bare handlers take the event, every name and component a template uses exists
// (static-templates.js). And the same templates compiled in the browser by the very Vue the studio ships
// (web\vendor\vue.js) and by Vue's development build, which checks each expression as the browser reads it.
// Settings was left empty from web tool 0.7.0 to 0.7.4 by one broken quote in its template; this catches that family.
'use strict';
const path = require('path');
const { test, expect } = require('../fixtures');
const tpl = require('../static-templates');

const VENDOR_VUE = path.join(__dirname, '..', '..', '..', 'web', 'vendor', 'vue.js');
const DEV_VUE = path.join(__dirname, '..', 'node_modules', 'vue', 'dist', 'vue.global.js');

test('every template passes the static check (compiles, expressions, calls, handlers, names, components)', () => {
  expect(tpl.components.length).toBeGreaterThanOrEqual(47);
  expect(tpl.components.length).toBe(tpl.written);
  expect(tpl.problems).toEqual([]);
});

for (const [which, file] of [['the studio’s own Vue (web\\vendor\\vue.js)', VENDOR_VUE], ['Vue’s development build', DEV_VUE]]) {
  test(`every template compiles in the browser with ${which}`, async ({ page }) => {
    await page.goto('about:blank');
    await page.addScriptTag({ path: file });
    const list = tpl.components.filter(c => c.template).map(c => ({ where: `${c.file}:${c.line} ${c.name}`, template: c.template }));
    const bad = await page.evaluate((items) => {
      const out = [];
      const origWarn = console.warn;
      for (const it of items) {
        const errs = [];
        console.warn = (...a) => { const t = a.join(' '); if (/Template compilation error|Error parsing JavaScript expression/.test(t)) errs.push(t.split('\n')[0]); };
        try {
          const render = Vue.compile(it.template, { onError: (e) => errs.push(e.message), onWarn: () => {} });
          if (typeof render !== 'function') errs.push('no render function came out');
        } catch (e) { errs.push(String(e && e.message || e)); }
        console.warn = origWarn;
        if (errs.length) out.push(it.where + ': ' + errs.join(' | '));
      }
      return out;
    }, list);
    page.problems.length = 0;          // what the compiler printed is in `bad`
    expect(bad).toEqual([]);
  });
}
