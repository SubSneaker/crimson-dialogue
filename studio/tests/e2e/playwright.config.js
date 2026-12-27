// The browser tests of the Crimson Dialogue Studio page: one headless Chrome at a time (the installed Chrome, nothing is
// downloaded), against a sandbox studio started by global-setup.js.
'use strict';
const { defineConfig } = require('@playwright/test');

const RUN = '.state/' + (process.env.CDB_E2E_RUN ? process.env.CDB_E2E_RUN + '/' : '');       // see sandbox.js

module.exports = defineConfig({
  testDir: './specs',
  globalSetup: require.resolve('./global-setup.js'),
  globalTeardown: require.resolve('./global-teardown.js'),
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 90000,
  expect: { timeout: 8000 },
  reporter: [['list'], ['json', { outputFile: RUN + 'results.json' }]],
  outputDir: RUN + 'artifacts',
  use: {
    channel: 'chrome',
    headless: true,
    viewport: { width: 1280, height: 800 },
    actionTimeout: 10000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    permissions: ['clipboard-read', 'clipboard-write'],
    launchOptions: { args: ['--autoplay-policy=no-user-gesture-required', '--mute-audio'] },
  },
});
