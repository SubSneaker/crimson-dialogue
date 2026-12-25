/* The first-start page (studio firststart.py): how far reading the game's files got, and picking the game's folder
   when it was not found by itself. Opens the Studio as soon as the line list and the catalogue are there; while the sound
   program (soundtool.js) is still missing and "Not now" was not pressed, it waits for a click instead of leaving the guide. */
'use strict';
(function () {
  const $ = (id) => document.getElementById(id);
  const MARK = { done: '✓', failed: '!', running: '…', waiting: '', skipped: '–' };
  let opening = false, picking = false, timer = null;
  // the sound program: null = not known yet, true = works (or "Not now"), false = its guide is on the page
  let soundDone = null;

  async function call(method, url, body) {
    const opt = { method, headers: { 'X-CDBanter-Studio': '1' } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(url, opt); } catch (e) { throw new Error('The Studio is not running any more (its window was closed?). Start it again.'); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }
  const secs = (s) => (s == null ? '' : s < 90 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);
  function esc(t) { return String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

  function render(st) {
    $('steps').innerHTML = st.steps.map((s) => {
      const bar = s.state === 'running'
        ? (s.progress == null ? '<div class="bar busy"><i></i></div>' : `<div class="bar"><i style="width:${Math.round(s.progress * 100)}%"></i></div>`)
        : '';
      const meta = s.message || (s.state === 'waiting' && s.expect ? s.expect : s.state === 'running' && s.expect ? s.expect : '');
      return `<li class="${esc(s.state)}"><span class="mark" aria-hidden="true">${MARK[s.state] || ''}</span>
        <span class="st-title">${esc(s.title)}</span><span class="st-time">${s.state === 'running' || s.state === 'done' ? esc(secs(s.seconds)) : ''}</span>
        ${meta ? `<span class="st-meta">${esc(meta)}</span>` : ''}${bar}</li>`;
    }).join('');
    $('pick').classList.toggle('hidden', !st.needGame);
    if (st.needGame && !picking && !$('gameDir').value && st.gameDir) $('gameDir').value = st.gameDir;
    const failed = !!st.error && !st.running;
    $('err').classList.toggle('hidden', !failed);
    $('err').textContent = failed ? `${st.error} The details are in ${st.log}.` : '';
    $('again').classList.toggle('hidden', !failed);
    $('logline').textContent = st.log ? `What happens is also written to ${st.log}.` : '';
    const wait = !st.needed && soundDone === false;
    $('readyOpen').classList.toggle('hidden', !wait || opening);
    if (!st.needed && soundDone && !opening) openStudio(1200);
  }
  function openStudio(ms) {
    opening = true;
    $('readyOpen').classList.add('hidden');
    $('ready').classList.remove('hidden');
    setTimeout(() => location.reload(), ms);
  }
  const guide = SoundGuide.mount($('sound'), {
    call,
    onStatus(st) {
      if (st.ok) { soundDone = true; $('laterRow').classList.add('hidden'); }
      else if (soundDone === null) { soundDone = false; $('soundCard').classList.remove('hidden'); }
    },
  });
  $('open').addEventListener('click', () => openStudio(0));
  $('later').addEventListener('click', () => { soundDone = true; guide.stop(); $('soundCard').classList.add('hidden'); poll(); });

  async function poll() {
    clearTimeout(timer);
    try { render(await call('GET', '/api/setup')); $('err').dataset.offline = ''; }
    catch (e) { $('err').classList.remove('hidden'); $('err').textContent = e.message; }
    if (!opening) timer = setTimeout(poll, 1000);
  }

  async function useFolder() {
    const v = $('gameDir').value.trim();
    $('pickErr').classList.add('hidden');
    try { render(await call('POST', '/api/setup/game-dir', { path: v })); }
    catch (e) { $('pickErr').textContent = e.message; $('pickErr').classList.remove('hidden'); }
    poll();
  }

  $('use').addEventListener('click', useFolder);
  $('gameDir').addEventListener('input', () => { picking = true; });
  $('gameDir').addEventListener('keydown', (e) => { if (e.key === 'Enter') useFolder(); });
  $('browse').addEventListener('click', async () => {
    $('browse').disabled = true;
    $('pickErr').classList.add('hidden');
    try {
      const d = await call('POST', '/api/setup/browse', { start: $('gameDir').value.trim() });
      if (d.path) { $('gameDir').value = d.path; picking = true; await useFolder(); }
    } catch (e) { $('pickErr').textContent = e.message; $('pickErr').classList.remove('hidden'); }
    $('browse').disabled = false;
  });
  $('retry').addEventListener('click', async () => {
    try { render(await call('POST', '/api/setup/start')); } catch (e) { $('err').textContent = e.message; }
    poll();
  });
  poll();
})();
