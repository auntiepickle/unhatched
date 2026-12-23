// Turns the lamp on the page with real finger events, in real time, against the stand-in device: node tests/webui/lamp.mjs <folder for pictures>
import { spawn } from 'node:child_process'; import { writeFileSync, mkdirSync } from 'node:fs'; import { profile } from './profile.mjs'; import { fileURLToPath } from 'node:url';
const out = process.argv[2]; mkdirSync(out, { recursive: true });
const root = fileURLToPath(new URL('../..', import.meta.url)), port = 9335, web = 8765;
const srv = spawn('python3', ['-m', 'http.server', String(web), '--bind', '127.0.0.1', '-d', root], { stdio: 'ignore' });
const c = spawn('chromium', ['--headless', '--disable-gpu', '--no-first-run', `--user-data-dir=${profile()}`, `--remote-debugging-port=${port}`, 'about:blank'], { stdio: 'ignore' });
const stop = () => { c.kill(); srv.kill(); }; process.on('exit', stop); setTimeout(() => { console.log('FAIL took too long'); process.exit(1); }, 100000).unref();
const sleep = ms => new Promise(r => setTimeout(r, ms)); let tabs;
for (let i = 0; i < 40 && !tabs; i++) { await sleep(250); try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); } catch {} }
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r); let id = 0; const w = new Map(); let bad = 0;
const ok = (name, good, more = '') => { if (!good) bad++; console.log((good ? 'ok    ' : 'FAIL  ') + name, more); };
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) w.get(d.id)(d.result || d.error); else if (d.method === 'Runtime.exceptionThrown') ok('no script error', false, d.params.exceptionDetails.exception?.description); };
const cmd = (method, params = {}) => new Promise(r => { w.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async e => { const r = await cmd('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true }); return r.exceptionDetails ? 'ERROR ' + r.exceptionDetails.exception?.description : r.result?.value; };
const shot = async n => writeFileSync(`${out}/${n}.png`, Buffer.from((await cmd('Page.captureScreenshot')).data, 'base64'));
const touch = (type, x, y) => cmd('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
const drag = async (dx, y = 250, ms = 300) => { const n = 15, x0 = 195 - dx / 2; await touch('touchStart', x0, y); for (let i = 1; i <= n; i++) { await touch('touchMove', x0 + dx * i / n, y); await sleep(ms / n); } await sleep(120); await touch('touchEnd'); await sleep(900); };
const tap = async (x, y) => { await touch('touchStart', x, y); await touch('touchEnd'); await sleep(900); };
const open = async (hash, more = {}) => { await cmd('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true, ...more }); await cmd('Page.navigate', { url: 'about:blank' }); await cmd('Page.navigate', { url: `http://127.0.0.1:${web}/tests/webui/harness.html#` + encodeURIComponent('mod=1&' + hash) }); await sleep(2500); if (await js("!!document.querySelector('.notice button')")) await tap(...await middle('.notice button')); await sleep(2500); };      // a finger, not click(): that would be a keyboard, for which the controls stay
const middle = sel => js(`(()=>{const r=document.querySelector('${sel}').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
const rests = () => js("document.querySelector('#hatch-setup').classList.contains('at-rest')"), quiet = () => js("LOG.filter(l => l.includes('POST') && !l.includes('Time%20Zone')).length");
const clock = () => js("(()=>{const c=document.querySelector('.clock');return (c.style.visibility||'shown')+' '+c.style.transform})()"), light = () => js("document.querySelector('.bright').parentElement.innerText.match(/Off|[0-9]+%/)?.[0]");
await cmd('Runtime.enable'); await cmd('Page.enable'); await cmd('Emulation.setTouchEmulationEnabled', { enabled: true });
await open('light=rgb');
ok('the pictures are there', await js("document.querySelector('.lamp').classList.contains('ready')"));
if (await js("!document.querySelector('.lamp').classList.contains('ready')")) console.log(await js("fetch('/lamp?v=1').then(async r=>{const b=await r.arrayBuffer();const n=new DataView(b).getUint32(0,true);const p=JSON.parse(new TextDecoder().decode(new Uint8Array(b,4,n)));const [a,l]=p.files.body;const i=await createImageBitmap(new Blob([new Uint8Array(b,4+n+a,l)],{type:'image/webp'}));return r.status+' '+b.byteLength+' '+i.width})"));
await shot('pink-15'); ok('the lamp came round to the front', /shown translateX\(-?0(\.0)?%\)/.test(await clock()), await clock());
await tap(195, 200); ok('a tap on the lamp opens full screen, and switches nothing', await rests() && await light() === '15%' && await quiet() === 0); await shot('full');
await tap(195, 200); ok('and the next one brings the controls', !await rests() && await quiet() === 0);
await tap(...await middle('.power')); ok('the light button switches it', await light() === 'Off'); await shot('off'); await tap(...await middle('.power')); ok('and back on', await light() === '15%');
await drag(80); ok('a drag turns it, and does not tap', !await rests() && await light() === '15%' && !/translateX\(-?0(\.0)?%/.test(await clock()), await clock()); await shot('turned');
await drag(200); await drag(60); ok('the clock is hidden behind', /^hidden/.test(await clock()), await clock()); await shot('back');
await js("(()=>{const e=document.querySelector('.bright');e.value=100;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))})()"); await sleep(1200); await shot('back-full');
await open('light=rgb'); await js("(()=>{const e=document.querySelector('.bright');e.value=100;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))})()"); await sleep(1200); await shot('pink-100');
await js("document.querySelector('[title=\"Warm White\"]').click()"); await sleep(1300); await shot('white-100');
const cost = await js("(async()=>{const b=document.querySelector('.lamp');b.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));let n=0,t=performance.now();while(performance.now()-t<1000){await new Promise(requestAnimationFrame);n++}return n})()"); console.log('      frames in a second while turning:', cost);
await open('light=rgb', { width: 320, height: 568 }); await shot('small'); await tap(...await middle('.power')); ok('small phone: the light button works', await light() === 'Off');
await open('light=rgb', { width: 844, height: 390 }); await tap(...await middle('.clock')); ok('sideways: a tap on the clock opens its screen', await js("document.querySelector('.page h1').textContent") === 'Clock');
await js('history.back()'); await sleep(400); ok("the phone's way back closes it", await js("!document.querySelector('.page')"));
// The volume: scrolling over it and touching it change nothing, dragging it sends once.
const sent = () => js("LOG.filter(l => l.includes('Volume/set')).length"), vol = () => js("document.querySelector('.vol').value"), at = async f => js(`(()=>{const r=document.querySelector('.vol').getBoundingClientRect();return [r.x+r.width*${f},r.y+r.height/2]})()`);
const swipe = async (x, y, dx, dy) => { await touch('touchStart', x, y); for (let i = 1; i <= 12; i++) { await touch('touchMove', x + dx * i / 12, y + dy * i / 12); await sleep(16); } await touch('touchEnd'); await sleep(700); };
await open('light=rgb', { width: 320, height: 454 }); await tap(...await middle('[data-tab=sound]'));
await swipe(...await at(.9), 0, -120); ok('a swipe up that starts on the volume sends nothing', await sent() === 0 && await vol() === '40', await vol());
await swipe(...await at(.9), 25, -110); ok('nor does a slanted one', await sent() === 0 && await vol() === '40', await vol());
await tap(...await at(.98)); ok('nor does a tap at the loud end', await sent() === 0 && await vol() === '40', await vol());
await swipe(...await at(.4), -40, 2); ok('a drag sends once', await sent() === 1 && Number(await vol()) < 40 && !await rests(), await vol());
// The sheet goes down under the finger and comes up with a swipe; a short pull springs back, and the strips still slide sideways.
const top = () => js("document.querySelector('.panel').getBoundingClientRect().top");
await open('light=rgb'); const [sx, sy] = await middle('.what'), high = await top();
await touch('touchStart', sx, sy); for (let i = 1; i <= 8; i++) { await touch('touchMove', sx, sy + i * 6); await sleep(30); } const under = await top(); ok('the sheet follows the finger', under - high > 40 && under - high < 50, under - high); await sleep(200);
await touch('touchEnd'); await sleep(500); ok('a short, slow pull springs back', !await rests() && await top() === high);
await swipe(sx, sy, 4, 130); ok('a swipe down gives full screen', await rests() && await quiet() === 0); await shot('swiped');
await swipe(...await middle('.what'), 3, -90); ok('a swipe up brings the controls', !await rests() && await top() === high && await quiet() === 0);
await tap(...await middle('[data-tab=sound]')); await swipe(300, (await middle('.quick'))[1], -160, 3); ok('the sounds slide sideways', !await rests() && await js("document.querySelector('.quick').scrollLeft") > 60, await js("document.querySelector('.quick').scrollLeft"));
await tap(...await middle('.view')); const was = await middle('.view'); ok('Full screen', await rests()); await tap(...was); ok('Controls, on the same row', !await rests() && await js("document.querySelector('[data-tab=sound]').getAttribute('aria-pressed')") === 'true');
// Left alone the controls go. Turning the lamp and Stop leave it alone.
await open('light=rgb&rest=1500'); await tap(...await middle('.play')); for (let i = 0; i < 60 && !await rests(); i++) await sleep(200); await sleep(1100);
ok('left alone, only the lamp stays', await rests() && await js("document.querySelector('.lamp').offsetHeight / innerHeight") > .7); await shot('rest');
await drag(80, 350); ok('turning it brings no controls', await rests() && !/translateX\(-?0(\.0)?%/.test(await clock()), await clock());
await tap(...await middle('.play')); ok('nor does Stop, which works', await rests() && await js("LOG.some(l => l.includes('Stop%20Sound/press'))"));
await tap(195, 14); ok('a touch beside the lamp brings them', !await rests() && await js("document.querySelector('.tabs').offsetHeight") > 0); await shot('awake');
ws.close(); process.exit(bad ? 1 : 0);
