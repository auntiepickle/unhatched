// The page over real HTTP against standin.py: the connection, a Hatch that is unplugged, frozen, restarted or updated.
//   node tests/webui/real.mjs <part>      part: use | unplug | freeze | update | touch | preview | login      each about a minute at most, side by side
import { spawn } from 'node:child_process'; import { createHash } from 'node:crypto'; import { profile } from './profile.mjs'; import { fileURLToPath } from 'node:url';
const part = process.argv[2], n = ['use', 'unplug', 'freeze', 'update', 'touch', 'preview', 'login'].indexOf(part), port = 9360 + n, web = 8790 + n, dir = fileURLToPath(new URL('.', import.meta.url));
const sleep = ms => new Promise(r => setTimeout(r, ms)), md5 = (...a) => createHash('md5').update(a.join(':')).digest('hex');
// A login as the Hatch wants it. Its answers do not depend on the nonce being one it has given out.
const digest = (path, [name, password] = ['hatch', 'test'], method = 'GET') => `Digest username="${name}", realm="Login Required", nonce="n", uri="${path}", qop=auth, nc=00000001, cnonce="c", response="${md5(md5(name, 'Login Required', password), 'n', '00000001', 'c', 'auth', md5(method, path))}"`;
const at = (path, headers = {}, who) => fetch(`http://127.0.0.1:${web}${path}`, { headers: { authorization: digest(path, who), ...headers } });
let hatch, bad = 0;
const plugIn = async () => {
  hatch = spawn('python3', [dir + 'standin.py', '--port', String(web), '--bind', '127.0.0.1', '--state', part === 'touch' || part === 'login' ? 'fresh' : 'rgb', ...(part === 'login' ? ['--user', ''] : []), ...(part === 'update' ? ['--update', 'avail'] : [])], { stdio: 'ignore' });
  for (let i = 0; i < 40; i++) { await sleep(150); try { if ((await at('/')).ok) return; } catch {} }
};
const says = async path => (await (await at(`/${path}`)).json());
await plugIn();
const c = spawn('chromium', ['--headless', '--disable-gpu', '--no-first-run', '--autoplay-policy=no-user-gesture-required', `--user-data-dir=${profile()}`, `--remote-debugging-port=${port}`, 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => { c.kill(); hatch.kill('SIGCONT'); hatch.kill(); });
let tabs; for (let i = 0; i < 40 && !tabs; i++) { await sleep(250); try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); } catch {} }
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r); let id = 0; const w = new Map();
const ok = (name, good, more = '') => { if (!good) bad++; console.log((good ? 'ok    ' : 'FAIL  ') + name, more); };
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) w.get(d.id)(d.result || d.error); else if (d.method === 'Fetch.requestPaused') cmd('Fetch.continueRequest', { requestId: d.params.requestId }); else if (d.method === 'Fetch.authRequired') question(d.params); else if (d.method === 'Runtime.exceptionThrown') ok('no script error', false, d.params.exceptionDetails.exception?.description); };
const cmd = (method, params = {}) => new Promise(r => { w.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async e => (await cmd('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true })).result?.value;
const wait = async (e, seconds) => { const t = Date.now(); while (Date.now() - t < seconds * 1000) { if (await js(e)) return (Date.now() - t) / 1000; await sleep(150); } return 0; };
const click = sel => js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});e?.click();return !!e})()`);
const tapOn = text => js(`(()=>{const e=[...document.querySelectorAll('#hatch-setup button')].filter(e=>e.offsetParent).find(e=>e.textContent.includes(${JSON.stringify(text)}));e?.click();return !!e})()`);
const box = "document.querySelector('#hatch-say.on')?.textContent||''";
await cmd('Runtime.enable'); await cmd('Page.enable'); await cmd('Emulation.setDeviceMetricsOverride', { width: 390, height: 664, deviceScaleFactor: 1, mobile: true });
// The browser's own question for a name and a password. `typed` is what the user answers; the browser keeps it, as it does for people.
let typed = ['hatch', 'test'], questions = 0; const tried = new Set();
const question = ({ requestId, authChallenge: a }) => { questions++; const again = tried.has(requestId); tried.add(requestId);
  cmd('Fetch.continueWithAuth', { requestId, authChallengeResponse: a.scheme.toLowerCase() === 'digest' && typed && !again ? { response: 'ProvideCredentials', username: typed[0], password: typed[1] } : { response: 'CancelAuth' } }); };
await cmd('Fetch.enable', { handleAuthRequests: true, patterns: [{ urlPattern: '*' }] });
await cmd('Page.addScriptToEvaluateOnNewDocument', { source: 'const A=window.Audio;window.Audio=function(s){return window.lastAudio=new A(s)}' });
await cmd('Page.navigate', { url: `http://127.0.0.1:${web}/` });
ok('the page shows the Hatch', await wait("document.querySelector('.home h1')?.textContent==='Hatch Rest'", 10));
if (part !== 'touch' && part !== 'login') { ok('it opens with only the lamp', await js("!!document.querySelector('.at-rest')")); await click('.view'); await sleep(500); }

if (part === 'use') {
  await click('.power'); await sleep(1200); ok('the light goes off', (await says('light/Light')).state === 'OFF');
  await click('.play'); await sleep(1200); ok('a sound plays', (await says('select/Sound')).value === 'Water');
  await click('.play'); await sleep(1200); ok('Stop stops it', (await says('select/Sound')).value === 'Off');
  await click('[data-tab=scenes]'); await sleep(100); await tapOn('Bedtime'); await sleep(2500); const vol = await says('number/Volume'), light = await says('light/Light');
  ok('the scene Bedtime arrives whole', (await says('select/Sound')).value === 'Water' && Number(vol.value) === 25 && light.brightness === 38 && !(await says('switch/Clock%20Display')).value, JSON.stringify([vol.value, light.brightness]));
  ok('and is marked', await js("document.querySelector('.scenes [aria-pressed=true]')?.dataset.scene") === 'Bedtime');
  await click('.gear'); await sleep(300); await tapOn('Wi-Fi'); await sleep(300); ok('two screens deep', await js("document.querySelector('.page h1').textContent") === 'Wi-Fi');
  await js('history.back()'); await sleep(400); ok("the phone's way back closes one", await js("document.querySelector('.page h1').textContent") === 'Settings');
  await click('[aria-label=Back]'); await sleep(400); ok('the arrow closes the other', await js("!document.querySelector('.page') && !(history.state?.screens||[]).length"));
  await click('.gear'); await sleep(300); await tapOn('Scenes'); await sleep(300); await tapOn('Night Light'); await sleep(300); await cmd('Page.reload');
  ok('loaded again on the scene editor', await wait("document.querySelector('.page h1')?.textContent==='Scenes'", 8)); await sleep(400); await click('[aria-label=Back]'); await sleep(500);
  ok('one tap on the arrow leaves the scenes', await js("document.querySelector('.page h1').textContent") === 'Settings'); await click('[aria-label=Back]'); await sleep(400);
  await js("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"); await sleep(5400);
  await js("Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))");
  ok('after the phone was asleep it checks again', await wait("document.querySelector('.waiting')", 2)); ok('and is ready again', await wait("!document.querySelector('.waiting')", 4));
}
if (part === 'touch') {
  const spot = (sel, f = .5) => js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return [r.x+r.width*${f},r.y+r.height/2]})()`);
  const mouse = async (sel, ms) => { const [x, y] = await spot(sel), b = { x, y, button: 'left', clickCount: 1 }; await cmd('Input.dispatchMouseEvent', { type: 'mousePressed', ...b }); await sleep(ms); await cmd('Input.dispatchMouseEvent', { type: 'mouseReleased', ...b }); };
  const keys = async t => { for (const c of t) await cmd('Input.dispatchKeyEvent', { type: 'char', text: c }); };
  const out = "document.querySelector('.bright ~ output').textContent";
  await click('.notice button'); await sleep(900); await cmd('Emulation.setTouchEmulationEnabled', { enabled: true }); const [x, y] = await spot('.bright', .8);
  await cmd('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] }); await cmd('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await sleep(700);
  ok('a touch on the light slider leaves the light off, and shown as off', await js(out) === 'Off' && (await says('light/Light')).state === 'OFF', await js(out));
  // The plus and minus buttons: a tap is one step, a finger that slides across is none, holding goes on until it is let go.
  const finger = async (sel, ms, by = 0) => { const [x, y] = await spot(sel), t = (type, dx) => cmd('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: x + dx, y }] });
    await t('touchStart', 0); for (let i = 1; by && i < 6; i++) { await t('touchMove', by * i / 5); await sleep(20); } await sleep(ms); await t('touchEnd', 0); await sleep(1000); };
  const loud = async () => Number((await says('number/Volume')).value), was = await loud(); await click('[data-tab=sound]'); await sleep(300);
  await finger('[aria-label="Volume up"]', 40); ok('a tap on plus is one step', await loud() === was + 2, `${was} -> ${await loud()}`);
  await finger('[aria-label="Volume up"]', 40, -120); ok('a finger that slides across changes nothing', await loud() === was + 2, `${await loud()}`);
  await finger('[aria-label="Volume down"]', 1200); const held = await loud(); ok('holding minus goes on', held < was - 6 && held > 0, `${was + 2} -> ${held}`);
  await sleep(1200); ok('and ends when it is let go', await loud() === held && await js("document.querySelector('.vol').value") === String(held), `${await loud()}`);
  await cmd('Emulation.setTouchEmulationEnabled', { enabled: false }); await cmd('Emulation.setDeviceMetricsOverride', { width: 1100, height: 760, deviceScaleFactor: 1, mobile: false });
  await click('.what'); await sleep(400); await mouse('.find', 60); await keys('thunder'); await sleep(5500); const name = await js("document.querySelector('.row button').textContent");
  await mouse('.row button', 110); await sleep(900); ok('the first click after typing counts', (await says('select/Sound')).value === name, name);
}
if (part === 'preview') {
  const played = 'window.lastAudio?.currentTime||0', pieces = () => js("performance.getEntriesByType('resource').filter(r=>r.name.includes('card-file')).length");
  const ask = async range => { const r = await at(`/card-file?path=${encodeURIComponent((await says('sound-path?name=Water')).path)}`, { range }); return [r.status, r.headers.get('content-length'), r.headers.get('content-range')].join(' '); };
  ok('the first two bytes, with a length', /^206 2 bytes 0-1\/\d+$/.test(await ask('bytes=0-1')), await ask('bytes=0-1')); ok('"everything" comes in pieces', /^206 65536 bytes 0-65535\/\d+$/.test(await ask('bytes=0-')), await ask('bytes=0-'));
  ok('past the end', (await ask('bytes=99999999-')).startsWith('416')); await click('.what'); await sleep(300); await tapOn('Try sounds on this phone'); await sleep(300); await click('[aria-label="Listen to Water on this phone"]');
  ok('one of the basics plays on the phone, on beyond the first piece', await wait(`(${played})>3`, 8), `${Number(await js(played)).toFixed(1)} s`); ok('not on the Hatch', (await says('select/Sound')).value === 'Off');
  await wait("!document.querySelector('[aria-label=\"Stop Water on this phone\"]')", 9); ok('it stops by itself, and the download with it', await js("window.lastAudio.paused && window.lastAudio.networkState===0"));
}
if (part === 'unplug') {
  hatch.kill('SIGKILL'); ok('unplugged: it says so', await wait(`${box}.startsWith("Can't reach the Hatch. Trying")`, 4));
  ok('after 15 seconds it helps', await wait(`${box}.includes('Is it plugged in')`, 22)); await plugIn(); ok('plugged in: it comes back by itself', await wait("!document.querySelector('.offline')", 12));
  ok('and VoiceOver hears it', await js("document.querySelector('#hatch-speak').textContent") === 'The Hatch is back.');
}
if (part === 'freeze') {
  hatch.kill('SIGSTOP'); const t = await wait("document.querySelector('.offline')", 48); ok('frozen without hanging up: noticed', t > 20 && t < 46, `after ${Math.round(t)} s`);
  hatch.kill('SIGCONT'); ok('and it comes back', await wait("!document.querySelector('.offline')", 14));
}
if (part === 'update') {
  ok('home shows a dot', await wait("document.querySelector('.gear').getAttribute('aria-label')==='Settings, update ready'", 5));
  await click('.gear'); await sleep(300); await tapOn('Updates and restart'); await sleep(300); await tapOn('Install it now'); await sleep(500);
  ok('it installs', await js("document.querySelector('.page').innerText.includes('Installing.')"));
  ok('the new version is reported after the page has loaded itself again', await wait("performance.getEntriesByType('navigation')[0].type==='reload' && (document.querySelector('.page')?.innerText||'').includes('Updated to version')", 45));
  ok('on the same screen', await js("document.querySelector('.page h1')?.textContent") === 'Updates and restart');
  await tapOn('Restart the Hatch'); await sleep(900); await tapOn('Tap again to restart'); ok('a restart is called a restart', await wait(`${box}.startsWith('The Hatch is restarting')`, 12)); ok('and it is back', await wait("!document.querySelector('.offline')", 20));
}
if (part === 'login') {
  const type = (label, text) => js(`(()=>{const e=document.querySelector('.login [aria-label="${label}"]');e.focus();e.value=${JSON.stringify(text)};e.blur()})()`);
  const screen = "document.querySelector('.page .body')?.innerText||''", card = "document.querySelector('.notice[data-card=password]')?.innerText||''", loaded = () => js('performance.timeOrigin');
  const code = async (path, who) => (await (who ? at(path, {}, who) : fetch(`http://127.0.0.1:${web}${path}`))).status;
  const post = (words, headers) => fetch(`http://127.0.0.1:${web}/login`, { method: 'POST', body: new URLSearchParams(words), headers }).then(r => r.status);
  ok('the first question is the clock', await wait("document.querySelector('.notice').innerText.includes('clock')", 3) && !(await js(card))); await click('.notice button');
  ok('the second one the password', await wait(card, 5), await js(card)); ok('nobody has been asked for one so far', questions === 0);
  await click('.notice button'); await sleep(400); ok('it opens the screen', (await js(screen)).startsWith('This Hatch has no password'));
  await type('Password', 'short'); await click('.login .main'); await sleep(200); ok('too short: it says so', (await js(box)).includes('at least 8')); await sleep(800);
  const other = await fetch(`http://127.0.0.1:${web}/events`), end = (async () => { for await (const _ of other.body); })().then(() => true, () => true);      // somebody else has the page open
  await type('Password', 'correct horse & 100%+='); await click('.login .main'); ok('it is set, and the page says what comes next', await wait(`(${screen}).startsWith('The password is set.')`, 5), JSON.stringify(await js(screen)));
  ok('the other phone is cut off', await Promise.race([end, sleep(3000)])); await sleep(4000);
  ok('nothing has asked behind its back, and it does not look broken', questions === 0 && !(await js(box)) && !(await js("!!document.querySelector('.offline')")), JSON.stringify(await js(box)));
  for (const path of ['/', '/0.js', '/0.css', '/events', '/lamp', '/playlists', '/login', '/card-list', '/card-file?path=x', '/sound-path?name=Water', '/select/Sound']) { const c = await code(path); if (c !== 401) ok(`${path} is behind it`, false, c); }
  ok('every address is behind it, and the Spotify app still gets through', await code('/spotify_info') === 200 && await code('/', ['hatch', 'correct horse & 100%+=']) === 200);
  typed = ['hatch', 'correct horse & 100%+=']; const before = await loaded(); await tapOn('Go on');
  ok('the browser asks, and the page is back', await wait(`performance.timeOrigin!==${before} && (${screen}).startsWith('This page asks for a name')`, 10) && questions > 0, `${questions} question(s)`); ok('it says that it worked', await wait(`(${box})==='The password works.'`, 3));
  const once = questions; await click('[aria-label=Back]'); await sleep(600); ok('no card any more', !(await js(card))); await click('.power'); await sleep(900);
  ok('a tap works without another question', (await (await at('/light/Light', {}, typed)).json()).state === 'ON' && questions === once);
  await click('.gear'); await sleep(300); await tapOn('Password'); await sleep(500); typed = ['family', 'battery staple']; await type('Name', 'family'); await type('Password', 'battery staple'); await click('.login .main');
  ok('changed', await wait(`(${screen}).includes('The name is family')`, 5)); await click('[aria-label=Back]');
  ok('going back instead also asks', await wait(`!!document.querySelector('.page') && (${box})==='The password works.'`, 10)); ok('the old one is over', await code('/', ['hatch', 'correct horse & 100%+=']) === 401 && await code('/', typed) === 200);
  await wait("[...document.querySelectorAll('.page .line')].some(l=>l.innerText.startsWith('Password'))", 5); await tapOn('Password'); await sleep(500); await tapOn('Remove the password'); await sleep(900); await tapOn('Tap again to remove it');
  ok('removed: open again', await wait(`(${screen}).startsWith('This Hatch has no password')`, 5) && await code('/') === 200 && (await js(box)) === 'The password is removed.', JSON.stringify([await code('/'), await js(box), await js(screen)]));
  await sleep(4000); ok('and the page goes on', !(await js("!!document.querySelector('.offline')")));
  const own = { 'X-Hatch': '1' }, evil = { do: 'set', name: 'evil', password: '12345678' };
  ok('without the header, or from another site: refused', await post(evil, {}) === 400 && await post(evil, { ...own, Origin: 'http://evil.com' }) === 400); ok('a bad name: refused', await post({ ...evil, name: 'a b' }, own) === 422 && await code('/') === 200);
  // A page of another site in this browser, as far as a browser lets it go: a plain form, and a request with the header.
  await cmd('Page.navigate', { url: 'data:text/html,<p>elsewhere' }); await sleep(500);
  await js(`fetch('http://127.0.0.1:${web}/login',{method:'POST',mode:'no-cors',body:new URLSearchParams(${JSON.stringify(evil)})}).catch(()=>0)`); await js(`fetch('http://127.0.0.1:${web}/login',{method:'POST',headers:{'X-Hatch':'1'},body:new URLSearchParams(${JSON.stringify(evil)})}).catch(()=>0)`);
  ok('another site in the same browser gets nowhere', await code('/') === 200 && (await (await fetch(`http://127.0.0.1:${web}/login`)).json()).on === false);
  await post({ do: 'set', name: 'hatch', password: 'forgotten one' }, own); const shut = await code('/'); hatch.kill('SIGUSR1'); await sleep(300); ok('forgotten: the two buttons open it', shut === 401 && await code('/') === 200);
}
console.log(bad ? `${bad} failed` : `${part}: all right`); ws.close(); process.exit(bad ? 1 : 0);
