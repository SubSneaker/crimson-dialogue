/* Crimson Dialogue Studio: how to add the sound program (vgmstream, soundtool.py), the same guide everywhere: on the
   first-start page (setup.js, a page without Vue), under Settings, and in a window of its own wherever something needs it.
   Plain page code, so both kinds of page can use it. It asks the studio every two seconds and turns green by itself. */
'use strict';
const SoundGuide = (function () {
  const EVERY_MS = 2000;
  const NOT_WITHOUT = [
    'listening to the game’s own lines',
    'adding sound files that are not WAV (MP3, OGG, FLAC, M4A)',
    'using voices from ElevenLabs that arrive as MP3 (they do on most plans)',
    'copying a game voice',
  ];
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const here = () => ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);

  // Puts the guide into `root`. opt: call(method, url) -> the answer (throws an Error with words), onReady(status) once
  // it works, onStatus(status) on every answer. -> { stop, look }
  function mount(root, opt) {
    let timer = 0, alive = true, ready = false, drawn = '';
    function draw(st) {
      const key = st.ok ? 'ok' : 'guide';
      if (drawn !== key) {
        drawn = key;
        root.innerHTML = st.ok ? '<div class="sg-state" role="status"></div>' : `
          <p class="sg-why">The game keeps its voices in a form a browser cannot play. A free program, <b>vgmstream</b>, turns them into sound. It does not come with the studio, so you add it once.</p>
          <p class="sg-why">Until then these do not work:</p>
          <ul class="sg-not">${NOT_WITHOUT.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
          <p class="sg-why">Everything else does: writing dialogues, playing the custom lines of packs, and sending it all to the game.</p>
          <ol class="sg-steps">
            <li><div><b>Download it.</b> On the program’s own page, scroll to “Assets” and click <b>${esc(st.file)}</b> (${esc(st.size)}).</div>
              <a class="btn sm" href="${esc(st.page)}" target="_blank" rel="noopener noreferrer">Open the download page</a></li>
            <li><div><b>Open its folder.</b> <span class="sg-folder">${esc(st.folder)}</span>${here() ? '' : ' (on the PC the studio runs on)'}</div>
              <button type="button" class="btn sm" data-sg="open">Open the folder</button></li>
            <li><div><b>Unzip everything into it.</b> Open the zip, select all the files in it (Ctrl+A) and drag them into that folder.</div></li>
          </ol>
          <div class="sg-state" role="status"></div>`;
        root.querySelector('[data-sg=open]')?.addEventListener('click', openFolder);
      }
      const el = root.querySelector('.sg-state');
      el.dataset.state = st.state;
      const text = st.ok ? st.message : st.state === 'missing' ? 'Looking for it… this turns green by itself once the files are there.' : st.message;
      if (el.textContent !== text) el.textContent = text;
      root.dataset.sound = st.ok ? 'ok' : 'no';
    }
    async function look() {
      clearTimeout(timer);
      if (!alive) return;
      try {
        const st = await opt.call('GET', '/api/sound-tool');
        if (!alive) return;
        draw(st);
        if (opt.onStatus) opt.onStatus(st);
        if (st.ok && !ready) { ready = true; if (opt.onReady) opt.onReady(st); }
        if (!st.ok) ready = false;
      } catch (e) { /* the studio does not answer right now: asked again below */ }
      if (alive && !ready) timer = setTimeout(look, EVERY_MS);
    }
    async function openFolder(e) {
      const b = e.currentTarget; b.disabled = true;
      try { await opt.call('POST', '/api/sound-tool/open-folder'); }
      catch (err) { const el = root.querySelector('.sg-state'); el.dataset.state = 'failed'; el.textContent = err.message; }
      b.disabled = false;
    }
    look();
    return { look, stop() { alive = false; clearTimeout(timer); } };
  }
  return { mount };
})();
