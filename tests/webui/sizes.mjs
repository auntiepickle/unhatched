// Every screen of the page at every phone size, against the stand-in device: measures what does not fit and takes pictures.
//   node tests/webui/sizes.mjs <folder for pictures> [part/of] [only sizes with this in their name]      e.g. 1/3, 2/3, 3/3 side by side
// Sizes are what the page gets, in CSS px: "web" = Safari with its bars, "app" = the whole window with the safe areas.
import { spawn } from 'node:child_process'; import { writeFileSync, mkdirSync } from 'node:fs'; import { profile } from './profile.mjs'; import { fileURLToPath } from 'node:url';
const out = process.argv[2], [part, of] = (process.argv[3] || '1/1').split('/').map(Number); mkdirSync(out, { recursive: true });
const S = (name, width, height, inset = {}) => ({ name, width, height, inset: { top: 0, left: 0, bottom: 0, right: 0, ...inset } });
export const SIZES = [
  S('320-zoomed-se', 320, 454), S('344-fold-cover', 344, 748), S('360-android', 360, 640), S('375-se-web', 375, 553), S('375-mini-app', 375, 812, { top: 50, bottom: 34 }),
  S('390-web', 390, 664), S('402-app', 402, 874, { top: 62, bottom: 34 }), S('420-air-app', 420, 912, { top: 68, bottom: 34 }), S('440-max-app', 440, 956, { top: 62, bottom: 34 }),
  S('667-se-side', 667, 331), S('844-side-app', 844, 390, { left: 47, right: 47, bottom: 21 }), S('956-max-side-app', 956, 440, { left: 62, right: 62, bottom: 21 }),
  S('duo-closed-web', 382, 580), S('duo-closed-app', 466, 678, { right: 84, bottom: 34 }), S('duo-closed-side-web', 594, 368), S('duo-closed-side-app', 678, 466, { right: 84, bottom: 34 }),
  S('duo-open-web', 951, 585), S('duo-open-app', 951, 669, { right: 84, bottom: 34 }), S('duo-open-tall-web', 669, 867), S('duo-open-tall-app', 669, 951, { top: 82, bottom: 34 }),
  S('duo-split-web', 385, 571), S('duo-split-app', 469, 669, { right: 84, bottom: 34 }),
  // The app with the largest text it follows (1.25, less where there is no room): the page gets that many points fewer (ios/Unhatched/PageScript.swift, "fit").
  S('375-se-app-large-text', 300, 518, { top: 16 }), S('402-app-large-text', 322, 699, { top: 50, bottom: 27 }), S('844-side-app-large-text', 721, 333, { left: 40, right: 40, bottom: 18 }), S('956-max-side-app-large-text', 765, 352, { left: 50, right: 50, bottom: 17 }),
  S('duo-closed-app-large-text', 373, 542, { right: 67, bottom: 27 }), S('duo-closed-side-app-large-text', 542, 373, { right: 67, bottom: 27 }), S('duo-open-app-large-text', 761, 535, { right: 67, bottom: 27 }),
].filter(s => s.name.includes(process.argv[4] || ''));
const settings = 'sel:[aria-label^=Settings]';
const SCREENS = [['home', '', 'light=rgb'], ['home-first', 'keep', 'light=white'], ['home-off', '', ''], ['home-password', '', 'light=rgb&login=ask'], ['home-sound', 'sel:[data-tab=sound]|sel:.play', 'light=rgb'], ['home-scenes', 'sel:[data-tab=scenes]', 'light=rgb'], ['home-more', 'sel:[data-tab=more]', 'upd=avail'], ['home-playing', 'sel:.play', 'light=rgb'], ['home-offline', 'sse:drop', 'light=rgb'],
  ['light', 'sel:[aria-label^=More]', 'light=rgb'], ['light-effect', 'sel:[aria-label^=More]|text:Pulses with music', 'light=rgb'], ['clock', settings + '|has:Clock', ''], ['clock-text', settings + '|has:Clock|text:Moving text', ''], ['home-clock', 'sel:[data-tab=clock]', 'light=rgb'],
  ['sounds', 'sel:.what', ''], ['sounds-playing', 'sel:.what|text:Water', ''], ['schedule', 'sel:.night', ''], ['schedule-on', 'sel:.night|has:Run this schedule', ''],
  ['home-list', 'sel:[data-tab=sound]|sel:[data-list]|wait:1500', 'light=rgb'], ['sounds-lists', 'sel:.what|text:Playlists', ''], ['playlists', 'sel:.what|text:Playlists|has:Add or remove playlists|has:Quiet Piano|wait:1500', ''], ['playlists-out', 'sel:.what|has:Playlists', 'lists=out'], ['account', 'sel:.what|text:Playlists|has:Add or remove playlists|has:Choose from your Spotify|wait:9500', ''], ['schedule-list', 'sel:.night|has:Run this schedule', 'bedlist=1'],
  ['light-bedtime', 'sel:.night|has:Light at bedtime', ''], ['light-wake', 'sel:.night|has:Light at wake-up|has:Light at wake-up', ''], ['timer', 'sel:.what|has:Sleep timer|text:30 min', 'light=rgb'], ['settings', settings, 'upd=avail'], ['scenes', settings + '|has:Scenes', ''], ['scene-edit', settings + '|has:Scenes|has:Bedtime', ''], ['spotify-card', settings + '|has:Spotify, memory card|text:Look at the files', ''],
  ['wifi', settings + '|has:Wi-Fi', ''], ['password', settings + '|has:Password', ''], ['password-own', settings + '|has:Password', 'login=both'], ['password-done', settings + '|has:Password|sel:.login .act|word:battery staple|sel:.login .main|wait:400', ''], ['update', settings + '|has:Updates and restart', 'upd=avail'], ['buttons', settings + '|text:Buttons', ''], ['home-rest', 'sel:.view', 'light=rgb'], ['home-rest-more', 'sel:[data-tab=more]|sel:.view', 'light=rgb'], ['home-rest-clock', 'sel:[data-tab=clock]|sel:.view', 'light=rgb'], ['buttons-locked', settings + '|text:Buttons|has:Lock the buttons', '']].filter((_, i) => i % of === part - 1);
const root = fileURLToPath(new URL('../..', import.meta.url)), port = 9340 + part, web = 8770 + part;
const srv = spawn('python3', ['-m', 'http.server', String(web), '--bind', '127.0.0.1', '-d', root], { stdio: 'ignore' });
const c = spawn('chromium', ['--headless', '--disable-gpu', '--no-first-run', '--hide-scrollbars', `--user-data-dir=${profile()}`, `--remote-debugging-port=${port}`, 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => { c.kill(); srv.kill(); });
const sleep = ms => new Promise(r => setTimeout(r, ms)); let tabs;
for (let i = 0; i < 40 && !tabs; i++) { await sleep(250); try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); } catch {} }
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r); let id = 0; const w = new Map(); let errors = 0;
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) w.get(d.id)(d.result || { error: d.error }); else if (d.method === 'Runtime.exceptionThrown') { errors++; console.log('JS ERROR', d.params.exceptionDetails.exception?.description); } };
const cmd = (method, params = {}) => new Promise(r => { w.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async e => (await cmd('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true })).result?.value;
const MEASURE = `(() => {
  const W = document.documentElement.clientWidth, H = innerHeight, cs = getComputedStyle(document.querySelector('#hatch-setup')), pad = s => parseFloat(cs['padding-' + s]) || 0, bad = [];
  const label = e => (e.getAttribute('aria-label') || e.textContent || e.className || e.tagName).trim().replace(/\\s+/g, ' ').slice(0, 34);
  if (document.documentElement.scrollWidth > W + 1) bad.push('scrolls sideways: ' + document.documentElement.scrollWidth + ' in ' + W);
  for (const e of document.querySelectorAll('#hatch-setup button, #hatch-setup input, #hatch-setup select, #hatch-setup a')) {
    const r = e.getBoundingClientRect(); if (!r.width || getComputedStyle(e).visibility === 'hidden') continue;
    if (r.height < 43.5 || r.width < 43.5) bad.push('small target ' + Math.round(r.width) + 'x' + Math.round(r.height) + ': ' + label(e));
    if (!e.closest('.scenes, .one, .quick') && (r.left < pad('left') - 11 || r.right > W - pad('right') + 11)) bad.push('off the side: ' + label(e));
  }
  // The Duo's fold, open sideways: nothing to touch or read on it.
  if (W === 951) for (const e of document.querySelectorAll('#hatch-setup button, #hatch-setup input, #hatch-setup select, #hatch-setup h1, #hatch-setup p')) {
    const r = e.getBoundingClientRect(); if (r.width && r.left < 494.5 && r.right > 455.5 && !e.closest('.scenes, .one, .quick')) bad.push('on the fold: ' + label(e) + ' ' + Math.round(r.left) + '-' + Math.round(r.right)); }
  for (const e of document.querySelectorAll('#hatch-setup *:not(#hatch-speak)')) if (e.children.length === 0 && e.textContent.trim() && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible') bad.push('cut off: ' + label(e));
  const q = s => document.querySelector(s)?.getBoundingClientRect(), lamp = q('.home .lamp'), more = document.documentElement.scrollHeight - H;
  if (more > 0 && document.querySelector('.at-home')) bad.push('home scrolls ' + more);
  bad.push('- ' + (more > 0 ? more + ' to scroll' : 'fits') + (lamp.width ? ', lamp ' + Math.round(lamp.width) + 'x' + Math.round(lamp.height) : ''));
  return [...new Set(bad)]; })()`;
await cmd('Runtime.enable'); await cmd('Page.enable');
let count = 0;
const load = async state => { await cmd('Page.navigate', { url: 'about:blank' }); await cmd('Page.navigate', { url: `http://127.0.0.1:${web}/tests/webui/harness.html#` + encodeURIComponent(`mod=1&${state}`) }); await sleep(2300); };
await load(''); await js("document.querySelector('.notice button')?.click()"); await sleep(400);
const zone = encodeURIComponent(await js("E.find(e => e.name === 'Time Zone').st.value"));      // the rule of this computer's zone, as the page makes it
for (const [name, steps, state] of SCREENS) {
  await cmd('Emulation.setDeviceMetricsOverride', { width: 390, height: 664, deviceScaleFactor: 1, mobile: true });
  await load(steps === 'keep' ? state : `${state}&tz=${zone}`); await sleep(1300);
  for (const st of steps === 'keep' ? [] : steps.split('|').filter(Boolean)) {
    const i = st.indexOf(':'), k = st.slice(0, i), v = JSON.stringify(st.slice(i + 1));
    if (k === 'word') { await js(`document.querySelector('.login [aria-label=Password]').value=${v}`); continue; }
    if (k === 'wait') { await sleep(Number(st.slice(5))); continue; }
    const done = await js(k === 'sel' ? `(()=>{const e=document.querySelector(${v});e?.click();return !!e})()` : k === 'sse' ? `(window.gone=true,sseErr(new Event('error')),true)`
      : `(()=>{const e=[...document.querySelectorAll('#hatch-setup button')].filter(e=>e.offsetParent).find(e=>${k === 'text' ? `e.textContent.trim()===${v}` : `e.textContent.includes(${v})`});e?.click();return !!e})()`);
    if (!done) { errors++; console.log('NOT FOUND', name, st); } await sleep(450);
  }
  for (const s of SIZES) {
    await cmd('Emulation.setDeviceMetricsOverride', { width: s.width, height: s.height, deviceScaleFactor: 1, mobile: true });
    const inset = await cmd('Emulation.setSafeAreaInsetsOverride', { insets: { ...s.inset, topMax: s.inset.top, leftMax: s.inset.left, bottomMax: s.inset.bottom, rightMax: s.inset.right } });
    if (inset.error && !count) console.log('safe areas not simulated:', inset.error.message);
    await js('scrollTo(0,0)'); await sleep(110);
    const found = await js(MEASURE); const real = found.filter(f => !f.startsWith('-')); count += real.length;
    console.log(`${name} @ ${s.name} ${s.width}x${s.height}: ${found.join(' | ')}`);
    writeFileSync(`${out}/${name}@${s.name}.png`, Buffer.from((await cmd('Page.captureScreenshot')).data, 'base64'));
  }
}
console.log(`${SCREENS.length} screens at ${SIZES.length} sizes, ${count} things to look at, ${errors} errors`); ws.close(); process.exit(0);
