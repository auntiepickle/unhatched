// Uses the real page of a device in headless Chromium, in real time: node tests/webui/device.mjs http://<ip>/ <folder for pictures>
// It changes things on the device (volume 5 %, light, sound, bedtime and back): not while a child sleeps next to it.
import { spawn } from 'node:child_process'; import { mkdtempSync, writeFileSync, mkdirSync } from 'node:fs'; import { tmpdir } from 'node:os';
const [url, out] = process.argv.slice(2); mkdirSync(out, { recursive: true });
const c = spawn('chromium', ['--headless', '--disable-gpu', '--no-first-run', `--user-data-dir=${mkdtempSync(tmpdir() + '/cdp-')}`, '--remote-debugging-port=9333', '--window-size=390,844', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms)); let tabs;
for (let i = 0; i < 40 && !tabs; i++) { await sleep(250); try { tabs = await (await fetch('http://127.0.0.1:9333/json')).json(); } catch {} }
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let id = 0; const wait = new Map(); const reqs = [];
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) { wait.get(d.id)(d.result || d.error); return; }
  if (d.method === 'Network.responseReceived') { const r = d.params.response; reqs.push(`${r.status} ${decodeURIComponent(r.url.replace(url, '/'))}`); }
  if (d.method === 'Runtime.exceptionThrown') console.log('JS ERROR', d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); };
const cmd = (method, params = {}) => new Promise(r => { wait.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async e => (await cmd('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true })).result?.value;
const text = () => js("(document.querySelector('#hatch-setup')||document.body).innerText");
const tap = async t => { const ok = await js(`(()=>{const b=[...document.querySelectorAll('#hatch-setup button')].filter(b=>b.textContent.trim()===${JSON.stringify(t)}||b.textContent.trim().startsWith(${JSON.stringify(t)})).pop(); if(!b) return false; b.click(); return true})()`); if (!ok) console.log('NOT FOUND:', t); await sleep(1800); };
const set = async (sel, v) => { const ok = await js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)}); if(!e) return false; e.value=${JSON.stringify(v)}; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); return true})()`); if (!ok) console.log('NOT FOUND:', sel); await sleep(1500); };
const shot = async n => writeFileSync(`${out}/${n}.png`, Buffer.from((await cmd('Page.captureScreenshot')).data, 'base64'));
const check = async (name, ...want) => { const t = await text(); const miss = want.filter(w => !(w instanceof RegExp ? w.test(t) : t.includes(w))); console.log((miss.length ? 'FAIL ' : 'ok   ') + name + (miss.length ? '  missing: ' + miss : '')); };
const press = async sel => { const ok = await js(`(()=>{const b=document.querySelector(${JSON.stringify(sel)}); if(!b) return false; b.click(); return true})()`); if (!ok) console.log('NOT FOUND:', sel); await sleep(1800); };
const home = async () => { while (await js("!!document.querySelector('#hatch-setup') && !document.querySelector('.home')")) await tap('Back'); await sleep(400); };
const open = async () => { const t0 = Date.now(); await cmd('Page.navigate', { url }); for (let i = 0; i < 240; i++) { if (/Volume/.test(await text() || '')) break; await sleep(250); } console.log(`     page ready after ${((Date.now() - t0) / 1000).toFixed(1)} s`); await sleep(1500); };
const keep = process.argv[4];   // a command that presses "Keep This Build" after the restart (test images only)
await cmd('Page.enable'); await cmd('Network.enable'); await cmd('Runtime.enable'); await cmd('Emulation.setTimezoneOverride', { timezoneId: 'America/New_York' });
const T0 = Date.now(); await open(); await shot('1-first'); await check('home', 'Volume', 'Bedtime', 'Is the clock right?');
await set('.vol', '5'); await check('volume 5 %', '5%');
await tap("Use this phone's time zone"); await sleep(1500); console.log((await text()).includes('Is the clock right') ? 'FAIL the time zone question stays' : 'ok   time zone taken');
await press('[title="Bedtime Pink"]'); await sleep(900); await set('.bright', '60'); await sleep(1500); await check('pink at 60 %', '60%'); await shot('2-pink');
await press('[title="Lavender"]'); await shot('3-lavender'); await press('.tap'); await check('light off by the lamp', /Light\s*Off/); await shot('4-off');
await press('.what'); await tap('Basics'); await tap('Water'); await sleep(1500); await check('sound plays, library stays', 'Turn the sound off', 'Nature'); await shot('5-sounds');
await home(); await check('home names the sound', 'Water', 'Choose another sound'); await press('.play'); await sleep(1500); await check('sound stopped', 'Not playing');
await press('[aria-label=Settings]'); await tap('Updates and device'); await check('update screen', 'Installed: '); await shot('6-update');
await sleep(Math.max(0, 90000 - (Date.now() - T0)));   // an image that restarts in its first minute is undone by the bootloader
await tap('Restart the Hatch'); await tap('Tap again to restart'); console.log('     restarting'); await sleep(9000); await shot('7-restarting');
for (let i = 0; i < 60 && !/Installed/.test(await text() || ''); i++) await sleep(1000);
if (keep) (await import('node:child_process')).execSync(keep, { stdio: 'inherit' });
await open(); console.log((await text()).includes('Is the clock right') ? 'FAIL the time zone was lost in the restart' : 'ok   time zone kept over a restart');
await set('.vol', '5'); await press('.night');
const bed = await js("document.querySelector('input[aria-label=Bedtime]').value"), at = new Date(Date.now() + 130000).toLocaleTimeString('en-GB', { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit' });
await set('input[aria-label=Bedtime]', at); await tap('Bedtime and wake-up'); await shot('8-schedule'); await home(); await check('home names the bedtime', 'Bedtime ', 'up at');
console.log(`     bedtime set to ${at} in New York, waiting`); let fired = false;
for (let i = 0; i < 200 && !fired; i++) { await sleep(1000); fired = /Light\s*15%/.test(await text()); }
console.log(fired ? `ok   bedtime came at ${new Date().toLocaleTimeString('en-GB', { timeZone: 'America/New_York' })} New York time` : 'FAIL bedtime did not come'); await sleep(3500); await check('bedtime sound', 'Choose another sound'); await shot('9-bedtime');
await press('.night'); await tap('Bedtime and wake-up'); await set('input[aria-label=Bedtime]', bed); await home(); await tap('All Off'); await sleep(2500); await check('all off', /Light\s*Off/, 'Not playing');
const bad = reqs.filter(r => !/^200 /.test(r)); console.log(`${reqs.length} requests, refused: ${bad.length ? bad.join(' | ') : 'none'}`); ws.close(); c.kill();
