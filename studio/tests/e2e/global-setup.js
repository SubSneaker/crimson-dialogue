// Makes the sandbox (sandbox.js) and starts its studio once for the whole run.
'use strict';
const fs = require('fs');
const path = require('path');
const sb = require('./sandbox');
const plugin = require('./plugin');

module.exports = async () => {
  const dirs = await sb.makeSandbox();
  plugin.write(dirs.bridge, false);      // the plugin was seen once; the game is closed now
  const eleven = await sb.startFakeEleven(dirs);   // ElevenLabs' stand-in: no take ever reaches the real service
  const srv = await sb.startServer(dirs, eleven.url);
  fs.mkdirSync(path.dirname(sb.STATE), { recursive: true });
  fs.writeFileSync(sb.STATE, JSON.stringify(Object.assign({ base: `http://127.0.0.1:${srv.port}`, elevenUrl: eleven.url, elevenPid: eleven.pid }, dirs, srv), null, 1));
  process.env.CDB_E2E_BASE = `http://127.0.0.1:${srv.port}`;
};
