// Stops the sandbox studio and removes the sandbox (set CDB_E2E_KEEP=1 to keep it for a look afterwards).
'use strict';
const fs = require('fs');
const sb = require('./sandbox');

module.exports = async () => {
  if (!fs.existsSync(sb.STATE)) return;
  const st = sb.state();
  sb.stopPid(st.pid);
  if (st.elevenPid) sb.stopPid(st.elevenPid);
  if (!process.env.CDB_E2E_KEEP) sb.removeDir(st.root);
  else console.log('Sandbox kept in ' + st.root);
  fs.rmSync(sb.STATE, { force: true });
};
