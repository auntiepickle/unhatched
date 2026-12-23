// Unhatched: the Hatch's own web page, put into ESPHome's web_server v3 page.
//
// The lamp is what you look at; below it or beside it is what you touch. Order of this file: the connection and the
// commands, the look (themeCSS), the lamp, the home screen, the other screens, and at the end what puts them together.

const BASE = location.origin;
const state = {};             // every entity by its id ("select-sound"), as the Hatch last reported it
let root = null, home = null;

// --- Kept on this phone ---
function kept(key) { try { return JSON.parse(localStorage.getItem(key) || '[]'); } catch { return []; } }
function keep(key, list) {      // false in a browser that keeps nothing, such as some private windows
  try { localStorage.setItem(key, JSON.stringify(list)); return true; } catch { return false; }
}
const CANNOT_KEEP = "This browser doesn't let the page save anything. Is it a private window?";
const loadScenes = () => kept('unhatched_scenes'), saveScenes = s => keep('unhatched_scenes', s);
const loadRecentSounds = () => kept('unhatched_recents'), loadFavSounds = () => kept('unhatched_favs');
function addRecentSound(name) { keep('unhatched_recents', [name, ...loadRecentSounds().filter(s => s !== name)].slice(0, 8)); }
function toggleFav(name) { const f = loadFavSounds(); if (!keep('unhatched_favs', f.includes(name) ? f.filter(s => s !== name) : [...f, name])) say(CANNOT_KEEP); }

// ============================================================
//  COMMANDS
// ============================================================

const ANSWER_MS = 6000, NO_ANSWER = 'no answer';
function ask(path, opts) {
  const stop = new AbortController();
  let timer;
  const late = new Promise((_, no) => { timer = setTimeout(() => { no(new Error(NO_ANSWER)); stop.abort(); }, ANSWER_MS); });
  return Promise.race([fetch(`${BASE}/${path}`, { ...opts, signal: stop.signal }), late])
    .then(r => { if (!r.ok) throw new Error(String(r.status)); return r; }).finally(() => clearTimeout(timer));
}

// What a tap has asked for is shown at once and stands until the Hatch reports that entity or the command fails.
const wishes = {}, claims = {};      // claims: the latest wish for each entity, also after it has been met
const get = id => state[id] && wishes[id] ? { ...state[id], ...wishes[id].patch } : state[id];
const value = (id, otherwise = '') => { const e = get(id); return e && e.value !== undefined ? e.value : otherwise; };
const isOn = id => (get(id) || {}).state === 'ON';
function expect(patches) {
  const mine = Object.entries(patches || {}).filter(([, patch]) => patch).map(([id, patch]) => [id, claims[id] = wishes[id] = { patch, heard: false, answered: false }]);
  refresh();
  const done = arrived => {
    for (const [id, w] of mine) {
      if (wishes[id] !== w) continue;
      w.answered = true;
      if (!arrived || w.heard) { delete wishes[id]; continue; }
      // Spotify and streams need a moment to let go of the speaker.
      setTimeout(() => { if (wishes[id] === w) { delete wishes[id]; refresh(); } }, id === 'text_sensor-now_playing' ? 6000 : 2000);
    }
    if (!arrived) shown = '';        // a slider that was moved goes back
    refresh();
  };
  done.stands = () => mine.every(([id, w]) => claims[id] === w);      // nobody has asked for something else since
  return done;
}

// The web server accepts only the exact entity name, which every state event carries as `name_id` ("select/Bedtime Sound").
async function post(id, action, more) {      // '' when it arrived, else what to tell the user
  const e = state[id];
  if (!e || !e.name_id) return known() ? "This Hatch can't do that." : 'Not connected to the Hatch yet. Try again in a moment.';
  const cut = e.name_id.indexOf('/');
  try {
    await ask(`${e.name_id.slice(0, cut)}/${encodeURIComponent(e.name_id.slice(cut + 1))}/${action}`, { method: 'POST', ...more });
    return '';
  } catch (x) {
    return x.message === NO_ANSWER ? "The Hatch isn't answering. Try again, or use the buttons on the Hatch." : "The Hatch didn't get that. Try again.";
  }
}
async function send(id, action, patch, others, more) {
  const done = expect({ [id]: patch, ...others }), why = await post(id, action, more);
  done(!why);
  if (why && online !== false) say(why);      // offline: the line on the screen says it already
  return !why;
}
const choose = (id, option) => send(id, `set?option=${encodeURIComponent(option)}`, { value: option });
const setNumber = (id, v) => send(id, `set?value=${v}`, { value: String(v) });
const setText = (id, text) => send(id, `set?value=${encodeURIComponent(text)}`, { value: text });

// A double tap counts once: the second one would undo the first.
const tappedAt = {};
const once = (key, fn) => () => { const now = Date.now(); if (now - (tappedAt[key] || 0) < 800) return; tappedAt[key] = now; fn(); };

// What cannot be undone asks twice: the first tap changes the words on the button.
let asked = '', askedAt = 0, askedTimer = null;
function twice(key, fn) {
  if (asked === key && Date.now() - askedAt < 600) return;      // a double tap is one tap: nobody has read the question yet
  clearTimeout(askedTimer);
  if (asked === key) { asked = ''; fn(); } else { speak('Tap again to confirm.'); asked = key; askedAt = Date.now(); askedTimer = setTimeout(() => { asked = ''; refresh(); }, 6000); }
  refresh();
}

// ============================================================
//  THE CONNECTION
// ============================================================

// Later events carry only what changed (no option list, no installed version), so they are merged into what is known.
// The device's own units are turned into the page's here, once: brightness 0..255 becomes 0..1, and the white
// channel, which comes without r/g/b, gets the colour the lamp shows.
const WARM_WHITE = { r: 255, g: 236, b: 210 };
function readEntity(prev, d) {
  const e = { ...prev, ...d };
  if (e.id.startsWith('light-')) {
    if (d.brightness !== undefined) e.brightness = d.brightness / 255;
    e.isWhite = e.color_mode === 'white';
    if (e.isWhite || !e.color || e.color.r === undefined) e.color = { ...WARM_WHITE };
  }
  return e;
}

let source = null, reconnectTimer = null, opened = false, openedAt = 0, heardAt = 0;
let online = null, offlineAt = 0;      // null: nothing heard yet, true: events arrive, false: the connection is down
let waiting = false, fresh = {};       // after the phone was asleep the picture is old until the light and the sound have been reported again
let deviceName = '';
const startedAt = Date.now();
const known = () => !!state['light-light'] && !!state['select-sound'];      // never show a home that nobody has reported

function setOnline(v) {
  if (v === online) return;
  if (v && online === false) speak('The Hatch is back.');
  if (!v) offlineAt = Date.now(); else if (online === false) restartingTill = 0;
  online = v;
  refresh();
}
function listen() {
  if (source) source.close();
  clearTimeout(reconnectTimer);
  const mine = source = new EventSource(`${BASE}/events`);
  opened = false; openedAt = Date.now();
  const heard = () => { heardAt = Date.now(); opened = true; setOnline(true); };
  mine.addEventListener('state', e => {
    if (mine !== source) return;
    const d = JSON.parse(e.data), prev = state[d.id], w = wishes[d.id];
    state[d.id] = readEntity(prev, d);
    if (w) { w.heard = true; if (w.answered) delete wishes[d.id]; }
    fresh[d.id] = true;
    if (waiting && fresh['light-light'] && fresh['select-sound']) waiting = false;
    heard();
    noticed(d.id, prev, state[d.id]);
    refresh();
  });
  mine.addEventListener('ping', e => {      // every 10 seconds; the first one carries the Hatch's name
    if (mine !== source) return;
    heard();
    try { const t = JSON.parse(e.data).title; if (t && t !== deviceName) { deviceName = t; refresh(); } } catch { /* later pings are empty */ }
  });
  mine.onopen = () => { if (mine === source) heard(); };
  mine.onerror = () => { if (mine === source) lost(); };
}
function lost() {
  source.close();
  opened = false;
  if (update.started) update.away = true;
  setOnline(false);
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(listen, 3000);
}
// A Hatch that is unplugged does not hang up, so silence has to count: connect again quietly, and say so only if that fails.
function checkStream() {
  const now = Date.now();
  if (opened ? now - heardAt > (update.started ? 45000 : 25000) : false) listen();
  else if (!opened && source && source.readyState !== 2 && now - openedAt > 6000) source.dispatchEvent(new Event('error'));      // as if the browser had noticed; the app listens for that, too
  if (update.started) followUpdate();
  refresh();
}
function lookAgain() { waiting = known(); fresh = {}; listen(); refresh(); }

// Things that happen when the Hatch reports a change, whatever screen is open.
let tried = null;            // the sound chosen here a moment ago
let cardAskedAt = 0;
function noticed(id, prev, now) {
  if (id === 'select-sound' && prev && prev.value !== now.value) {
    if (now.value && now.value !== 'Off') addRecentSound(now.value);      // a change seen by this page, not the first full report
    else if (prev.value && prev.value !== 'Off') addRecentSound(prev.value);      // it had begun before the page was opened: Play brings it back
    if (now.value === 'Off' && tried && prev.value === tried.name && Date.now() - tried.at < 5000) {
      const { name } = tried;
      setTimeout(() => { if (!nowPlaying() && !fading()) say(`The Hatch couldn't play ${name}. Its memory card may be loose or missing.`); }, 400);
    }
    if (tried && now.value !== tried.name) tried = null;
  }
  if (id === 'text_sensor-card_ack' && prev && /^error/.test(now.value) && Date.now() - cardAskedAt < 5000) { cardAskedAt = 0; say("The Hatch couldn't play that file."); }
  if (id === 'text_sensor-spotify_connect' || (id === 'select-sound' && !prev) || (id === 'text_sensor-now_playing' && prev && /^spotify/.test(prev.value + now.value))) setTimeout(readShelf, 200);
  if (id === 'update-firmware' || id === 'text_sensor-firmware_version') followUpdate();
}

// ============================================================
//  WHAT THE PAGE SAYS
// ============================================================

// One box for messages. While the Hatch cannot be reached it holds that line; a message lies on top of it for 6 seconds.
const UNREACHABLE = "Can't reach the Hatch. Is it plugged in, and is this phone on your home Wi-Fi? The buttons on the Hatch still work.";
let sayBox = null, speakBox = null, note = '', noteTimer = null, restartingTill = 0;
function say(text, ms = 6000) {
  note = text;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { note = ''; showNote(); }, ms);
  showNote();
}
function speak(text) { if (!speakBox) return; speakBox.textContent = ''; setTimeout(() => { speakBox.textContent = text; }, 50); }      // only VoiceOver needs to hear it
function standingLine() {
  if (online !== false || !known()) return '';
  if (update.started || Date.now() < restartingTill) return 'The Hatch is restarting. This page comes back by itself.';
  return Date.now() - offlineAt < 15000 ? "Can't reach the Hatch. Trying again..." : UNREACHABLE;
}
function showNote() {
  if (!sayBox) return;
  const text = note || standingLine();
  if (sayBox.textContent !== text) sayBox.textContent = text;
  sayBox.classList.toggle('on', !!text);
  root.style.setProperty('--say', text ? `${sayBox.offsetHeight + 12}px` : '0px');
}

// ============================================================
//  DRAWING
// ============================================================

// Events redraw the page at most once per 40 ms, and not while a finger is down or a field is being filled in: a screen
// is replaced as a whole, so that would take it away. It is made up for as soon as they are done.
let refreshTimer = null, refreshPending = false, held = null, heldAt = 0, lastTapped = null;
function isField(e) { return !!e && !!root && root.contains(e) && /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) && e.type !== 'range'; }
const stepsDue = new Map();      // sliders whose value was set with plus or minus and has not been sent yet, with what drops it
// Turned off, or a scene, right after a minus: the brightness that would follow a moment later turns the light on again.
const dropSteps = name => stepsDue.forEach((drop, slider) => { if (!name || slider.getAttribute('aria-label') === name) drop(); });
function userIsBusy() { return (!!held && Date.now() - heldAt < 20000) || !!stepsDue.size || isField(document.activeElement); }
function refresh() {
  if (refreshTimer) return;
  refreshTimer = setTimeout(() => {
    refreshTimer = null;
    refreshPending = userIsBusy();
    if (refreshPending) showNote(); else updateUI();
  }, 40);
}
function watchTheUser() {
  document.addEventListener('pointerdown', e => { held = e.target; heldAt = Date.now(); }, true);
  const released = () => { held = null; if (refreshPending) refresh(); };
  ['pointerup', 'pointercancel'].forEach(t => document.addEventListener(t, () => setTimeout(released, 0), true));
  // Leaving a field with a mouse: the button that is being pressed must still be there when it is let go.
  document.addEventListener('focusout', () => setTimeout(() => { if (!held) released(); }, 0), true);
  document.addEventListener('change', e => { if (e.target.tagName === 'SELECT' || e.target.type === 'color') e.target.blur(); });
  document.addEventListener('click', e => {
    lastTapped = e.target.closest && e.target.closest('button, summary');
    if (lastTapped && isField(document.activeElement)) document.activeElement.blur();      // iPhones leave the field in use
  }, true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && screens.length) { e.stopImmediatePropagation(); closeScreen(); } });      // not the lamp's Escape, too
  addEventListener('scroll', () => document.body.classList.toggle('scrolled', scrollY > 4), { passive: true });
  let hiddenAt = 0;
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { hiddenAt = Date.now(); stopPreview(); } else if (hiddenAt && Date.now() - hiddenAt > 5000) lookAgain();
  });
  addEventListener('pageshow', e => { if (e.persisted) lookAgain(); });
  addEventListener('online', lookAgain);
  addEventListener('resize', refresh);      // turned or unfolded: what was measured is measured again
}

// Scrolling over a slider must not change it, nor a mere touch: next to a sleeping child that is the volume at 97 %. A change
// is held back only when it is known to come from a scroll or a tap, so a browser that reports fingers differently still works.
function guardSliders() {
  let s = null;
  addEventListener('pointerdown', e => { s = e.target.type === 'range' && e.pointerType === 'touch' ? { el: e.target, was: e.target.value, x: e.clientX, y: e.clientY, way: '' } : null; }, true);
  addEventListener('pointermove', e => { if (!s || s.way) return; const dx = Math.abs(e.clientX - s.x), dy = Math.abs(e.clientY - s.y); if (Math.max(dx, dy) >= 10) s.way = dx > dy ? 'drag' : 'scroll'; }, true);
  addEventListener('pointerup', () => { if (s && !s.way) s.way = 'tap'; }, true);
  addEventListener('pointercancel', () => { if (s && !s.way) s.way = 'scroll'; }, true);
  addEventListener('change', e => {
    if (!s || e.target !== s.el) return;
    if (s.way === 'tap' || s.way === 'scroll') { e.stopImmediatePropagation(); s.el.value = s.was; s.el.dispatchEvent(new Event('input', { bubbles: true })); shown = ''; refresh(); }
    s = null;
  }, true);
  // A touch that changed nothing is over, too: the next change may come from VoiceOver or a keyboard.
  for (const t of ['touchend', 'touchcancel']) addEventListener(t, () => { const mine = s; setTimeout(() => { if (s === mine) s = null; }, 400); }, true);
}

function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
  return e;
}

// ============================================================
//  THE LOOK
// ============================================================

// --- Design tokens: a dark room, lit by the lamp. No amber or red: the page is used next to a sleeping child. ---
const T = { bg: '#16141b', shape: '#2f2b38', border: '#403a4b', text: '#f3eef6', dim: '#b9b1c1', coral: '#ffc3d6' };
function themeCSS() {
  return `
    body { margin: 0; background: ${T.bg} !important; color-scheme: dark; touch-action: manipulation; }
    esp-app { display: none; }
    #hatch-setup { position: relative; max-width: 480px; box-sizing: border-box; min-height: 100vh; min-height: 100svh; display: flex; flex-direction: column; margin: 0 auto; color: ${T.text}; font-size: 16px; line-height: 1.4;
      font-family: ui-rounded, "Hanken Grotesk", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
    #hatch-setup * { box-sizing: border-box; }
    #hatch-setup button, #hatch-setup input, #hatch-setup select { font-family: inherit; }
    #hatch-setup button { transition: transform .1s; }
    #hatch-setup button:active { transform: scale(.97); }
    #hatch-setup :focus-visible { outline: 2px solid ${T.text}; outline-offset: 2px; }
    #hatch-setup input[type=range] { accent-color: ${T.text}; touch-action: pan-y; height: 44px; margin: 0; min-width: 0; border-radius: 12px; }

    #hatch-setup { --lamp: 255,77,140; --glow: 0; --side: 20px; --row: 44px; --play: 58px; --chip: 48px;
      --il: env(safe-area-inset-left); --ir: env(safe-area-inset-right); --it: env(safe-area-inset-top); --ib: env(safe-area-inset-bottom);
      --cx: calc((100vw + var(--il) - var(--ir)) / 2); }
    .room { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden; }
    .wall { position: absolute; left: var(--cx); width: max(150vw, 700px); transform: translateX(-50%); top: -12%; height: 92%; opacity: var(--glow); transition: opacity .6s;
      background: radial-gradient(closest-side, rgba(var(--lamp),.6), rgba(var(--lamp),.22) 48%, rgba(var(--lamp),0)); }
    .inner .wall { opacity: calc(var(--glow) * .5); }
    .home { position: relative; flex: 1; display: flex; flex-direction: column; padding: 0 var(--side) 8px; }
    .home header { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; padding-top: 6px; }
    .home h1 { margin: 0; font-size: 22px; font-weight: 600; line-height: 1.15; }
    .home .plain { background: none; border: 0; color: inherit; cursor: pointer; padding: 0; min-height: 44px; font-size: 16px; }
    .home .gear { width: 44px; margin-right: -10px; display: grid; place-items: center; }
    .home .stage { position: relative; flex: 1 1 0; min-height: 150px; max-height: 480px; display: flex; justify-content: center; }
    .home .lamp { aspect-ratio: 492 / 814.6; max-width: 100%; position: absolute; top: 10px; bottom: 26px; translate: 0 calc(-1px * var(--lift, 0)); transition: translate .35s; touch-action: pan-y pinch-zoom; user-select: none; -webkit-user-select: none; }
    .home .lamp canvas { position: absolute; left: -23.17%; top: -11.1%; width: 146.34%; height: 127.67%; pointer-events: none; opacity: 0; transition: opacity .5s; }
    .home .lamp svg { position: absolute; inset: 0; width: 100%; height: 100%; transition: opacity .5s; }
    .home .lamp.ready canvas { opacity: 1; }
    .home .lamp.ready svg { opacity: 0; }
    .home .lamp .tap { position: absolute; left: 0; right: 0; top: 0; height: 79%; background: none; border: 0; border-radius: 28px; cursor: pointer; touch-action: pan-y pinch-zoom; }
    .home .lamp .clock { position: absolute; left: 50%; width: max(48%, 60px); margin-left: calc(max(48%, 60px) / -2); top: 79%; height: 21%; min-height: 44px; touch-action: pan-y pinch-zoom; background: none; border: 0; border-radius: 10px; cursor: pointer; }
    .home .panel { position: relative; display: flex; flex-direction: column; }
    .home .notice button { display: block; width: 100%; min-height: 52px; margin: 0 0 4px; padding: 6px 16px; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; text-align: left; font-size: 15px; line-height: 1.3; cursor: pointer; }
    .home .notice b, .home .notice span { display: block; } .home .notice b { font-weight: 600; } .home .notice span { color: ${T.dim}; }
    .home .colours { display: flex; justify-content: space-between; margin: 0 min(-13px, calc((100% - 308px) / 2)); }
    .home .colours button { flex: 0 1 44px; min-width: 0; height: 44px; background: none; border: 0; padding: 0; display: grid; place-items: center; cursor: pointer; color: ${T.text}; }
    .home .colours i { display: block; width: 26px; height: 26px; border-radius: 50%; }
    .home .colours [aria-pressed=true] i { width: 30px; height: 30px; box-shadow: 0 0 0 3px ${T.bg}, 0 0 0 5px ${T.text}; }
    .home .level { display: flex; align-items: center; gap: 14px; min-height: var(--row); }
    .home .level > :first-child { flex: none; width: 52px; }
    .home .level input { flex: 1; } .home .level .step { margin: 0 -8px; }
    .home .sign { display: grid; place-items: center; color: ${T.dim}; }
    .step { flex: none; width: 44px; height: 44px; padding: 0; border: 0; border-radius: 50%; background: none; color: ${T.text}; display: grid; place-items: center; cursor: pointer; touch-action: manipulation; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
    .home .power { height: 44px; border: 0; border-radius: 22px; background: #ffffff1a; color: ${T.dim}; display: grid; place-items: center; cursor: pointer; }
    .home .power[aria-pressed=true] { background: ${T.text}; color: ${T.bg}; }
    #hatch-setup .bright { accent-color: color-mix(in srgb, rgb(var(--lamp)) 55%, ${T.text}); }
    .home .level output { min-width: 42px; text-align: right; font-variant-numeric: tabular-nums; }
    .home .sound { display: flex; align-items: center; gap: 14px; margin-top: 8px; }
    .home .play { flex: none; width: var(--play); height: var(--play); border: 0; border-radius: 50%; background: #ffffff26; color: ${T.text}; display: grid; place-items: center; cursor: pointer; }
    .home .play[aria-pressed=true] { background: ${T.text}; color: ${T.bg}; }
    .home .what { flex: 1; min-width: 0; text-align: left; }
    .home .what b { display: block; font-size: 21px; font-weight: 600; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .home .what span { color: ${T.dim}; font-size: 15px; }
    .home .scenes { display: grid; grid-auto-flow: column; grid-template-rows: repeat(2, var(--chip)); grid-auto-columns: minmax(max-content, 1fr); gap: 8px; overflow-x: auto; margin: 8px calc(-1 * var(--side)) 0; padding: 0 var(--side); scrollbar-width: none; }
    .home .scenes button { display: flex; align-items: center; gap: 9px; padding: 0 14px; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 15px; font-weight: 600; white-space: nowrap; cursor: pointer; }
    .home .scenes i { flex: none; width: 12px; height: 12px; border-radius: 50%; } .home .scenes i.off { box-shadow: inset 0 0 0 1.5px ${T.dim}; }
    .home .scenes .new { justify-content: center; min-width: 48px; color: ${T.dim}; background: none; box-shadow: inset 0 0 0 1.5px #ffffff26; }
    .home .scenes [aria-pressed=true] { background: ${T.text}; color: ${T.bg}; }
    .home .view { flex: none; width: 74px; height: 54px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; padding: 0; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 12px; font-weight: 600; line-height: 1.2; white-space: nowrap; cursor: pointer; }
    .home .quick, .home .tiles, .home .tabs, .home .level[data-pane=clock] { display: none; }
    .home .night { width: 100%; text-align: center; color: ${T.dim}; font-size: 15px; margin-top: 4px; }
    .home .notice:not(:empty) ~ .night { display: none; }
    .home .night::after { content: ''; display: inline-block; width: 7px; height: 7px; margin: 0 0 1px 8px; border: solid ${T.dim}; border-width: 1.8px 1.8px 0 0; transform: rotate(45deg); }
    .home .night b { color: ${T.text}; font-weight: 600; }

    /* the open screen: .page holds .bar, .body and .playing. Upright it has no box of its own. */
    .page { display: contents; }
    .page .bar { order: 0; position: sticky; top: 0; z-index: 5; display: flex; align-items: center; height: calc(52px + var(--it)); margin-top: calc(-1 * var(--it)); padding: var(--it) var(--side) 0 calc(var(--side) - 14px); }
    body.scrolled .page .bar { background: ${T.bg}; }      
    .page .bar button { flex: none; width: 44px; height: 44px; padding: 0; border: 0; background: none; color: ${T.text}; display: grid; place-items: center; cursor: pointer; }
    .page .bar .full { margin: 0 -10px 0 auto; } .page h1 { min-width: 0; margin: 0; font-size: 22px; font-weight: 600; line-height: 1.15; outline: none; }
    .page .body { order: 2; flex: 1; padding: 0 var(--side) calc(24px + var(--ib)); }
    .page .playing { order: 3; position: sticky; bottom: 0; z-index: 5; margin-right: calc(-1 * var(--ir)); margin-left: calc(-1 * var(--il)); display: flex; align-items: center; gap: 12px; padding: 8px calc(16px + var(--ir)) calc(8px + var(--ib)) calc(16px + var(--il)); background: #2b2733; border-radius: 20px 20px 0 0; }
    .page .playing button { min-height: 44px; border: 0; background: none; color: ${T.text}; font-size: 16px; font-weight: 600; cursor: pointer; }
    .page .playing button:first-child { flex: 1; min-width: 0; padding: 0; text-align: left; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .page .playing button:last-child { flex: none; padding: 0 20px; border-radius: 16px; background: #ffffff26; }
    #hatch-setup.inner { padding-bottom: 0; }
    .inner .home { display: none; }
    .inner.lamp-too .home { display: block; order: 1; flex: none; padding: 0; } .inner .home header, .inner .home .panel { display: none; }
    .inner .home .stage { height: clamp(150px, 34svh, 320px); min-height: 0; max-height: none; }
    .page h2 { margin: 20px 0 8px; font-size: 17px; font-weight: 600; line-height: 1.3; }
    .page p { margin: 0 0 8px; font-size: 15px; color: ${T.dim}; line-height: 1.45; }
    .page .plate { background: #ffffff12; border-radius: 20px; padding: 0 16px; } .page .plate + p { margin-top: 10px; }
    .page .line { display: flex; align-items: center; justify-content: space-between; gap: 12px; width: 100%; min-height: 52px; padding: 0; border: 0; background: none; color: ${T.text}; font-size: 16px; text-align: left; cursor: pointer; }
    .page .line + .line { border-top: 1px solid #ffffff14; }
    .page .line em { font-style: normal; font-size: 15px; color: ${T.dim}; text-align: right; }
    .page .slide { display: flex; align-items: center; gap: 14px; min-height: 48px; font-size: 16px; } .page .slide span { width: 82px; font-weight: 500; } .page .slide input { flex: 1; } .page .slide output { min-width: 42px; text-align: right; font-variant-numeric: tabular-nums; }
    .page .swatches { display: grid; grid-template-columns: repeat(5, 1fr); gap: 4px; }
    .page .swatches button { min-height: 72px; padding: 6px 0 0; border: 0; background: none; color: ${T.dim}; font-size: 13px; line-height: 1.15; display: grid; justify-items: center; align-content: start; gap: 7px; cursor: pointer; }
    .page .swatches i { width: 36px; height: 36px; border-radius: 50%; } .page .swatches [aria-pressed=true] { color: ${T.text}; } .page .swatches [aria-pressed=true] i { box-shadow: 0 0 0 3px ${T.bg}, 0 0 0 5px ${T.text}; }
    .page .chips { display: flex; flex-wrap: wrap; gap: 8px; } .page .chips.one { flex-wrap: nowrap; overflow-x: auto; margin: 0 calc(-1 * var(--side)); padding: 0 var(--side); scrollbar-width: none; }
    .page .chips button { flex: none; min-height: 44px; padding: 0 16px; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 15px; font-weight: 500; cursor: pointer; }
    .page .chips [aria-pressed=true] { background: ${T.text}; color: ${T.bg}; font-weight: 600; }
    .page .find { width: 100%; height: 44px; padding: 0 16px; margin: 6px 0 10px; border: 1px solid #857d91; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 16px; }
    .page .row { display: flex; align-items: center; min-height: 52px; } .page .row + .row { border-top: 1px solid #ffffff14; }
    .page .row > button { border: 0; background: none; color: ${T.dim}; height: 52px; padding: 0; cursor: pointer; } .page .row > button:first-child { flex: 1; min-width: 0; text-align: left; font-size: 17px; color: ${T.text}; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .page .row > button:not(:first-child) { flex: none; width: 44px; }
    .page .row.on > button:first-child { font-weight: 600; }
    .cover { position: relative; flex: none; display: grid; place-items: center; width: 48px; height: 48px; border-radius: 10px; overflow: hidden; color: #ffffffd9; } .cover img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
    .page .row.list { min-height: 64px; } .page .row.list > button:first-child { display: flex; align-items: center; gap: 14px; height: 64px; } .page .row.list .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
    .page .row.list em { display: block; font-style: normal; font-weight: 400; font-size: 14px; color: ${T.dim}; } .page .row.list.on .cover::after { content: ''; position: absolute; inset: 0; border: 3px solid ${T.text}; border-radius: 10px; }
    .page .row.list > button:nth-child(2) { min-width: 48px; } .page .row.list > button:disabled { cursor: default; }
    .day svg { display: block; width: 100%; height: auto; aspect-ratio: 390 / 250; max-height: 34svh; border-radius: 20px; }
    #hatch-say { position: fixed; z-index: 50; top: calc(8px + var(--it)); left: calc(16px + var(--il)); right: calc(64px + var(--ir)); max-width: 420px; margin: 0 auto; padding: 10px 16px; border-radius: 16px; background: ${T.text}; color: ${T.bg}; font-size: 15px; font-weight: 600; line-height: 1.35; pointer-events: none; }
    .inner #hatch-say { top: calc(56px + var(--it)); right: calc(16px + var(--ir)); }

    /* states, fields, switch */
    .waiting .panel > *, .waiting .body { opacity: .5; } .offline .panel > *, .offline .body { opacity: .45; } .offline .page .body { padding-top: var(--say, 0px); }
    #hatch-say { opacity: 0; transition: opacity .2s; } #hatch-say.on { opacity: 1; }
    #hatch-speak { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
    .busy { position: relative; } .busy::after { content: ''; position: absolute; inset: -4px; border-radius: 50%; border: 2px solid ${T.text}; border-right-color: transparent; animation: turn 1s linear infinite; } @keyframes turn { to { transform: rotate(1turn); } }
    .page .field { width: 100%; min-height: 44px; padding: 0 14px; border: 1px solid #857d91; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 16px; }
    .page .plate select, .page .plate input[type=time] { appearance: none; -webkit-appearance: none; min-height: 44px; max-width: 60%; border: 0; background: none; color: ${T.text}; font-size: 16px; text-align: right; }
    .page .plate select { padding: 0 20px 0 0; text-overflow: ellipsis; color: ${T.dim}; font-size: 15px; background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='16' fill='none' stroke='%23b9b1c1' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M1.5 6L5 2.5 8.5 6M1.5 10L5 13.5 8.5 10'/%3E%3C/svg%3E") no-repeat right 1px center; }
    #hatch-setup ::placeholder { color: ${T.dim}; opacity: 1; }
    .switch { flex: none; position: relative; width: 44px; height: 24px; border-radius: 12px; background: ${T.border}; box-shadow: inset 0 0 0 1.5px #857d91; } .switch::after { content: ''; position: absolute; left: 2px; top: 2px; width: 20px; height: 20px; border-radius: 50%; background: #fff; transition: transform .2s; }
    [aria-checked=true] > .switch { background: ${T.text}; box-shadow: none; } [aria-checked=true] > .switch::after { background: ${T.bg}; transform: translateX(20px); }

    .connecting > p { margin: 0; padding: 36svh 28px 0; text-align: center; color: ${T.dim}; }
    #hatch-setup button:disabled { cursor: default; }
    .page .line .end { display: flex; align-items: center; gap: 10px; min-width: 0; }
    .page .line .go, .page summary::after { flex: none; content: ''; width: 7px; height: 7px; margin-right: 3px; border: solid ${T.dim}; border-width: 1.8px 1.8px 0 0; transform: rotate(45deg); }
    .page label.line { cursor: default; } .page .line input, .page .line select { cursor: pointer; }
    .page .plate > * + * { border-top: 1px solid #ffffff14; }
    .page .slide.wide span { width: auto; }
    .page .slide.stepped { flex-wrap: wrap; gap: 0; padding: 10px 0 2px; } .page .stepped span { flex: 1; width: auto; } .page .stepped > div { display: flex; flex: 0 0 100%; gap: 4px; } .page .stepped .step:first-child { margin-left: -10px; } .page .stepped .step:last-child { margin-right: -10px; }
    .page .acts + p { margin-top: 14px; }
    .page .act { min-height: 48px; padding: 0 20px; border: 0; border-radius: 16px; background: #ffffff26; color: ${T.text}; font-size: 16px; font-weight: 600; cursor: pointer; }
    .page .act.main { background: ${T.text}; color: ${T.bg}; }
    .page .act.again { background: ${T.coral}; color: ${T.bg}; }
    .page .acts { display: flex; gap: 8px; margin: 20px 0 0; } .page .acts .act { flex: 1; }
    .page .ask { display: flex; gap: 8px; margin: 0 0 8px; } .page .ask .field { flex: 1; min-width: 0; } .page .ask .act { min-height: 44px; }
    .page .chips + .ask, .page .chips + .chips, .page .chips + .slide, .page .chips + p { margin-top: 12px; }
    .page .swatches label { position: relative; min-height: 72px; padding: 6px 0 0; color: ${T.dim}; font-size: 13px; line-height: 1.15; display: grid; justify-items: center; align-content: start; gap: 7px; }
    .page .swatches label.on { color: ${T.text}; } .page .swatches label.on i { box-shadow: 0 0 0 3px ${T.bg}, 0 0 0 5px ${T.text}; }
    .page .swatches input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
    .page .swatches label:focus-within { outline: 2px solid ${T.text}; border-radius: 12px; }
    .page .scene { justify-content: flex-start; min-height: 60px; padding: 8px 0; } .page .scene > span { flex: 1; min-width: 0; }
    .page .scene b { display: block; font-size: 17px; font-weight: 600; } .page .scene small { display: block; font-size: 15px; line-height: 1.35; color: ${T.dim}; }
    .page .scene > i:first-child { flex: none; width: 16px; height: 16px; border-radius: 50%; } .page .scene > i.off { box-shadow: inset 0 0 0 1.5px ${T.dim}; }
    .page dl { margin: 0; } .page dl > div { padding: 10px 0; } .page dt { font-weight: 600; } .page dd { margin: 2px 0 0; font-size: 15px; line-height: 1.4; color: ${T.dim}; }
    .page details { margin-top: 12px; } .page summary { display: flex; align-items: center; justify-content: space-between; min-height: 48px; font-size: 16px; cursor: pointer; list-style: none; }
    .page summary::-webkit-details-marker { display: none; } .page [open] > summary::after { transform: rotate(135deg); }
    .page .row > button { display: grid; place-items: center; } .page .row > button:first-child { display: block; }
    .page .strong { color: ${T.text}; } .page .strong b { font-weight: 600; }
    .page .day-plan { display: flex; flex-direction: column; } .page .day-top { display: contents; } .page .day-plan .words { min-height: 46px; margin: 8px 0 0; font-size: 16px; line-height: 1.4; color: ${T.text}; }
    .page .day-plan input[type=range] { width: 100%; } .page .day-plan .plate { margin: 8px 0; }
    .home .gear { position: relative; } .home .gear.ready::after { content: ''; position: absolute; top: 7px; right: 7px; width: 8px; height: 8px; border-radius: 50%; background: ${T.coral}; }
    .waiting .panel, .waiting .body, .waiting .lamp button { pointer-events: none; }

    /* 1 short */
    @media (max-height: 719px) {
      #hatch-setup { --play: 54px; }
      .home .lamp { top: 12px; bottom: 24px; }
      .inner.lamp-too:not(.planned) .home { margin-top: -44px; }
      .day svg { max-height: max(24svh, 156px); }
    }
    /* 2 shorter: one row of scenes beside the lamp */
    @media (max-height: 619px) { #hatch-setup { --chip: 46px; } .home .scenes { grid-template-rows: var(--chip); grid-auto-columns: max-content; } }
    /* 3 smallest */
    @media (max-height: 499px) { .home .view { height: 48px; } #hatch-setup { --play: 48px; --chip: 44px; } .home .sound, .home .scenes { margin-top: 0; } .home .lamp { top: 10px; bottom: 18px; } }
    @media (max-width: 340px) { .home .scenes i { display: none; } .page h1 { font-size: 20px; } }
    /* 4 tall and wide: Duo open upright */
    @media (min-width: 600px) and (min-height: 720px) and (orientation: portrait) {
      #hatch-setup { --side: 28px; --row: 46px; --chip: 50px; } #hatch-setup.inner { max-width: 616px; }
      .page .swatches { grid-template-columns: repeat(9, 1fr); } .day svg { max-width: 480px; max-height: none; margin: 0 auto; }
    }
    /* 5 sideways: the lamp on the left, always; the controls or the open screen on the right */
    @media (orientation: landscape) and (min-width: 560px) {
      #hatch-setup { --cx: calc(var(--il) + 20px + (100vw - 60px - var(--il) - var(--ir)) * .2); --chip: 44px; --left: minmax(0, 2fr); --right: minmax(0, 3fr); --gap: 20px; --foot: 4px; }
      #hatch-setup.at-home { max-width: none; overflow-y: clip; }
      .home { display: grid; grid-template-columns: var(--left) var(--right); grid-template-rows: auto 1fr; column-gap: var(--gap); padding-bottom: var(--foot); }
      .at-home .home .stage { grid-area: 1 / 1 / 3 / 2; height: auto; min-height: 0; max-height: none; }
      .home .lamp { top: 16px; bottom: 34px; max-height: 480px; margin: auto 0; }
      .home header { grid-area: 1 / 2; height: 48px; padding: 0; align-items: center; } .home header h1 { margin: 0; max-width: none; font-size: 20px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .home header .gear { margin-top: 0; }
      .home .panel { grid-area: 2 / 2; justify-content: space-evenly; }
      .home .notice button { margin: 0; }
      .home .scenes { gap: 7px; } .home .scenes button { padding: 0 10px; gap: 7px; }
      #hatch-setup.inner { max-width: none; display: grid; grid-template-columns: var(--left) var(--right); column-gap: var(--gap); padding-left: calc(var(--side) + var(--il)); padding-right: calc(var(--side) + var(--ir)); }
      .inner .home, .inner.lamp-too .home { display: block; grid-area: 1 / 1; position: sticky; top: var(--it); height: calc(100svh - var(--it) - var(--ib) - var(--foot)); margin: 0; padding: 0; }
      .inner .home .stage { height: 100%; }
      .page { display: flex; flex-direction: column; grid-area: 1 / 2; min-width: 0; min-height: 100svh; }
      .page .bar { padding-left: 0; padding-right: 0; margin-left: -14px; }
      .page .body { padding-left: 0; padding-right: 0; } .page .chips.one { margin: 0; padding: 0; }
      .page .playing { margin-left: 0; margin-right: 0; padding-left: 16px; padding-right: 16px; }
      .day svg { max-height: 58svh; }
      .page .day-top > :first-child, .page .day-plan .zone { order: -2; } .page .day-plan .plate { order: -1; }      /* the times are on the first screen here, too */
      #hatch-setup #hatch-say { left: calc(var(--il) + 40px + (100vw - 60px - var(--il) - var(--ir)) * .4); }
    }
    @media (orientation: landscape) and (min-width: 560px) and (min-height: 400px) { #hatch-setup { --play: 54px; } .home .scenes { grid-template-rows: repeat(2, var(--chip)); grid-auto-columns: minmax(max-content, 1fr); } }
    /* 6 Duo open, tablet, computer: two pages, nothing in the 40 px round the middle */
    @media (orientation: landscape) and (min-width: 740px) and (min-height: 460px) {      /* 951 x 585, less at a larger text size */
      #hatch-setup { --side: 28px; --row: 48px; --play: 64px; --chip: 52px; --cx: calc((50vw + 8px + var(--il)) / 2); --left: calc(50vw - 48px - var(--il)); --right: minmax(0, 480px); --gap: 40px; --foot: 20px; }
      .home .lamp { top: 28px; bottom: 60px; } .home .colours, .page .bar { margin-left: 0; margin-right: 0; } .page .stepped .step:first-child { margin-left: 0; }
      .home header { height: 60px; } .home header h1 { font-size: 24px; }
      #hatch-setup #hatch-say { left: calc(50vw + 20px); margin: 0; }
    }
    /* a mouse cannot pull a strip sideways */
    @media (hover: hover) and (pointer: fine) { .page .chips.one { flex-wrap: wrap; } .at-home .panel > .quick.on, .at-home .home .scenes { scrollbar-width: thin; scrollbar-color: #ffffff59 transparent; } }
    /* full screen: the lamp, what plays, Stop, and the way to the controls. The same elements as before, so nothing is drawn twice. */
    #hatch-setup.at-rest { overflow: clip; max-width: none; }
    .at-rest .home { cursor: pointer; }
    .at-rest .home header, .at-rest .panel > :not(.sound) { display: none; }
    .at-rest .home .lamp .tap { height: 100%; }
    .at-rest .home .stage { flex: 1 1 0; height: auto; min-height: 0; max-height: none; }
    .at-rest .home .lamp { top: 0; bottom: 0; margin: auto 0; height: min(calc(100% - 44px), calc((100vw - var(--il) - var(--ir) - 32px) * 1.6557)); max-width: none; max-height: none; }
    .at-rest .home .panel { flex: none; margin-top: 0; justify-content: flex-end; }
    .at-rest .home .sound { margin: 0; min-height: 60px; } .at-rest .home .what { text-shadow: 0 0 4px ${T.bg}, 0 0 10px ${T.bg}, 0 0 18px ${T.bg}; } .at-rest .home .what span { color: ${T.text}; }
    .at-rest .home .play { width: 52px; height: 52px; background: #ffffff1f; color: ${T.text}; }
    .at-rest .home .what b { font-size: 18px; font-weight: 500; } .at-rest .home .what span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    @keyframes arrive { from { opacity: 0; } }
    /* upright: the lamp stays as it is, and the controls come as a sheet over its foot. Its first row is the one that was there. */
    @media (orientation: portrait), (max-width: 559.98px) {
      #hatch-setup.at-home { overflow: clip; max-width: none; --cell: 48px; }
      .at-home .home { padding-bottom: 68px; }
      .at-home .home header, .at-home .panel .night, .at-home .panel > [data-pane]:not(.on) { display: none; }
      .at-home .home .stage { flex: 1 1 0; height: auto; min-height: 0; max-height: none; }
      .at-home .home .lamp { top: 0; bottom: 0; margin: auto 0; height: min(calc(100% - 44px), calc((100vw - var(--il) - var(--ir) - 32px) * 1.6557)); max-width: none; max-height: none; }
      .at-home:not(.at-rest) .home .lamp { margin: 8px 0 auto; }      /* on a tall phone it steps up, so that the clock is not behind the sheet */
      .at-home .home .lamp .tap { height: 100%; }
      .at-home .home .panel { position: absolute; bottom: 8px; left: max(var(--side), calc((100% - 560px) / 2)); right: max(var(--side), calc((100% - 560px) / 2)); z-index: 1; gap: 8px; margin: 0; touch-action: pan-x; }
      .at-home:not(.at-rest) .home .panel { padding-top: 14px; }
      .at-home:not(.at-rest) .panel::before { content: ''; position: absolute; z-index: -1; inset: 0 calc(-1 * var(--side) - var(--ir)) calc(-9px - var(--ib)) calc(-1 * var(--side) - var(--il)); border-radius: 26px 26px 0 0; background: #1f1b27e6; -webkit-backdrop-filter: blur(20px); backdrop-filter: blur(20px); box-shadow: inset 0 1px 0 #ffffff1f, 0 -12px 40px #0006; transition: opacity .22s; }
      .at-home:not(.at-rest) .panel::after { content: ''; position: absolute; top: 6px; left: 50%; width: 40px; height: 4px; margin-left: -20px; border-radius: 2px; background: #ffffff40; }
      .at-home .panel .notice:empty { display: none; } .at-home .panel .notice { order: -2; } .at-home .home .notice button { margin: 6px 0 0; }
      .at-home .home .sound { order: -1; margin: 0; min-height: 60px; } .at-home .home .play { width: 52px; height: 52px; } .at-home .home .what b { font-size: 18px; } .at-home .home .what span { display: block; font-size: 14px; line-height: 1.3; }
      .at-home .level .sign { width: 28px; } .at-home:not(.at-rest) .panel > .level.on { display: flex; }
      .at-home .panel > .level, .at-home .panel > .colours { min-height: var(--cell); align-items: center; }
      .at-home .home .scenes { grid-template-rows: repeat(2, var(--cell)); grid-auto-columns: minmax(max-content, 1fr); margin-top: 0; }
      .at-home:not(.at-rest) .panel > .quick.on { display: flex; gap: 8px; overflow-x: auto; margin: 0 calc(-1 * var(--side)); padding: 0 var(--side); scrollbar-width: none; }
      .at-home .quick button { flex: none; height: var(--cell); padding: 0 16px; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; font-size: 15px; font-weight: 600; white-space: nowrap; cursor: pointer; }
      .at-home .quick .list { display: flex; align-items: center; gap: 10px; padding-left: 6px; } .at-home .quick .cover { width: calc(var(--cell) - 12px); height: calc(var(--cell) - 12px); }
      .at-home .quick .all { background: none; box-shadow: inset 0 0 0 1.5px #ffffff40; } .at-home .quick [aria-pressed=true] { background: ${T.text}; color: ${T.bg}; }
      .at-home:not(.at-rest) .panel > .tiles.on { display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: var(--cell); gap: 8px; }
      .at-home .tiles button { position: relative; min-width: 0; display: flex; flex-direction: column; justify-content: center; padding: 0 14px; border: 0; border-radius: 16px; background: #ffffff1a; color: ${T.text}; text-align: left; line-height: 1.25; cursor: pointer; }
      .at-home .tiles b { font-size: 15px; font-weight: 600; } .at-home .tiles span { color: ${T.dim}; font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .at-home:not(.at-rest) .panel > .tabs { display: grid; grid-template-columns: repeat(5, 1fr); gap: 4px; margin-top: 2px; }
      .at-home .tabs button { position: relative; height: 52px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; padding: 0; border: 0; border-radius: 16px; background: none; color: ${T.dim}; font-size: 12px; font-weight: 600; line-height: 1.2; cursor: pointer; }
      .at-home .tabs [aria-pressed=true] { background: #ffffff1f; color: ${T.text}; }
      .at-home .tabs .ready::after, .at-home .tiles .ready::after { content: ''; position: absolute; top: 8px; right: calc(50% - 16px); width: 8px; height: 8px; border-radius: 50%; background: ${T.coral}; } .at-home .tiles .ready::after { top: 12px; right: 14px; }
      [data-rest=leaving] .panel::before, [data-rest=leaving] .panel::after { opacity: 0; } [data-rest=arriving] .panel::before { animation: arrive .25s ease-out backwards; }
    }
    @media (max-height: 499px) and (max-width: 559.98px) { #hatch-setup.at-home { --cell: 44px; } .at-home .home .panel { gap: 5px; } .at-home .tabs button { height: 48px; } }
    @media (orientation: landscape) and (min-width: 560px) {
      [data-rest=leaving] .home header, [data-rest=leaving] .panel > :not(.sound) { opacity: 0; transition: opacity .22s; }
      [data-rest=arriving] .home header, [data-rest=arriving] .panel > :not(.sound) { animation: arrive .45s ease-out backwards .1s; }
      #hatch-setup.at-rest { --cx: calc((100vw + var(--il) - var(--ir)) / 2); } .at-rest .home .stage { grid-area: 1 / 1 / 3 / 3; } .at-rest .home .lamp { height: min(calc(100% - 28px), 720px); }
      .at-rest .home .panel { align-items: flex-end; pointer-events: none; } .at-rest .home .sound { max-width: calc((100vw - var(--il) - var(--ir)) / 2 - (100svh - var(--it) - var(--ib)) * .31 - 26px); gap: 10px; pointer-events: auto; } .at-rest .home .view { width: 68px; }
    }
    /* the Duo open: the lamp keeps its page, so that the clock is not on the fold */
    @media (orientation: landscape) and (min-width: 740px) and (max-width: 1000px) and (min-height: 460px) { #hatch-setup.at-rest { --cx: calc((50vw + 8px + var(--il)) / 2); } .at-rest .home .stage { grid-area: 1 / 1 / 3 / 2; } .at-rest .home .sound { max-width: 100%; width: 100%; } }
    /* narrow and sideways: no room for a name beside a lamp in the middle, so the lamp stays on the left */
    @media (orientation: landscape) and (min-width: 560px) and (max-width: 720px) { #hatch-setup.at-rest { --cx: calc(var(--il) + 20px + (100vw - 60px - var(--il) - var(--ir)) * .2); } .at-rest .home .stage { grid-area: 1 / 1 / 3 / 2; } .at-rest .home .sound { max-width: 100%; width: 100%; } }
    .day .sky { transition: fill .4s; }
    @media (prefers-reduced-motion: reduce) { #hatch-setup *, .day .sky { transition: none !important; } #hatch-setup *::after { animation-duration: 4s !important; } }
  `;
}

// ============================================================
//  THE LAMP
// ============================================================

// The drawn outline: on the schedule's small picture, and in place of the lamp until its pictures have arrived.
const SHADE = 'M-1.4 317.8C1.1 291.3 3.8 268.5 5.3 245.8L29.0 35.3C29.5 22.0 35.0 12.2 55.0 7.2C82 4.4 102 4 120 4S178 6.0 185.0 7.2C205.0 12.2 210.5 22.0 211.0 35.3L234.7 245.8C236.2 268.5 238.9 291.3 241.4 317.8A121.4 19.0 0 0 1 -1.4 317.8Z';
const BASE_SHAPE = 'M-1.4 317.8A121.4 19.0 0 0 0 241.4 317.8C241.7 336.8 241.2 348.2 239.6 361.4C236.9 386.1 218.0 401.7 190 406.9C168 410.7 144 411.7 120 411.7C96 411.7 72 410.7 50 406.9C22.0 401.7 3.1 386.1 0.4 361.4C-1.2 348.2 -1.7 336.8 -1.4 317.8Z';
const SEGMENTS = { 0: 'abcdef', 1: 'bc', 2: 'abged', 3: 'abgcd', 4: 'fgbc', 5: 'afgcd', 6: 'afgedc', 7: 'abc', 8: 'abcdefg', 9: 'abcdfg' };
const SEGMENT_LINES = { a: 'M2 0H10', b: 'M12 2V11', c: 'M12 15V24', d: 'M2 26H10', e: 'M0 15V24', f: 'M0 2V11', g: 'M2 13H10' };
function clockDigits(text) {      // "7:42" as the seven segments of the real clock, centred on 0,0
  let x = 0, out = '';
  for (const c of text) {
    if (c === ':') { out += `<path d="M${x} 8.500v.01M${x} 17.500v.01"/>`; x += 7; continue; }
    if (SEGMENTS[c]) out += `<path transform="translate(${x} 0)" d="${[...SEGMENTS[c]].map(k => SEGMENT_LINES[k]).join('')}"/>`;
    else out += `<path d="M${x + 6} 13v.01"/>`;
    x += 19;
  }
  return `<g transform="skewX(-4) translate(${-(x - 7) / 2} -13)">${out}</g>`;
}

// The lamp itself: 3D-rendered layers from the device (/lamp, made by scripts/lamp/pack.py), put together here in the light's
// colour and brightness. The lamp is round, so turning it moves only what sits on its base: the clock in front, the
// buttons and the cable's port behind. That band is a flat strip of 360 degrees, wrapped round the base for every turn.
const LAMP_VERSION = 'da027d2a';
const STRIP_W = 1600, STRIP_H = 168, STRIP_DEG = 360 / STRIP_W;
const lampParts = (async () => {
  for (let wait = 1500; ; wait = Math.min(wait * 2, 30000)) {
    try {
      const r = await fetch(`/lamp?v=${LAMP_VERSION}`);
      if (!r.ok) throw new Error(r.status);
      const buf = await r.arrayBuffer(), n = new DataView(buf).getUint32(0, true);
      const parts = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
      for (const [name, [at, len]] of Object.entries(parts.files)) parts[name] = await createImageBitmap(new Blob([new Uint8Array(buf, 4 + n + at, len)], { type: 'image/webp' }));
      parts.floor = greyToAlpha(parts.floor); parts.core = greyToAlpha(parts.core);
      return parts;
    } catch { await new Promise(done => setTimeout(done, wait)); }
  }
})();
function sheet(w, h, often) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c.getContext('2d', { willReadFrequently: !!often }); }
function greyToAlpha(img) {
  const g = sheet(img.width, img.height, true); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, img.width, img.height);
  for (let i = 0; i < d.data.length; i += 4) { d.data[i + 3] = d.data[i]; d.data[i] = d.data[i + 1] = d.data[i + 2] = 255; }
  g.putImageData(d, 0, 0);
  return g.canvas;
}
// For every pixel of the base: which column (at turn 0) and row of the strip it shows. -1: none.
function wrapMap({ rings, centre, canvas, pTop, pBottom }) {
  const top = 690, h = 220, w = canvas[0], col = new Float32Array(w * h), row = new Float32Array(w * h).fill(-1);
  for (let x = 0; x < w; x++) {
    let was = null;
    for (let r = 0; r < STRIP_H; r++) {
      const p = pTop + (r + 0.5) * (pBottom - pTop) / STRIP_H, i = Math.max(1, rings.findIndex(q => q[0] >= p)), f = (p - rings[i - 1][0]) / (rings[i][0] - rings[i - 1][0]);
      const [a, b, down, e] = [1, 2, 3, 4].map(k => rings[i - 1][k] + f * (rings[i][k] - rings[i - 1][k]));
      const X = x + 0.5 - centre[0], R = Math.hypot(a, X * e);
      if (Math.abs(X) >= R) { was = null; continue; }
      const s = Math.asin(X / R) - Math.atan2(X * e, a), y = centre[1] + (down + b * Math.cos(s)) / (1 - e * Math.cos(s)) - 0.5 - top;
      const now = { y, r, c: s * 180 / Math.PI / STRIP_DEG };
      if (was) for (let Y = Math.max(0, Math.ceil(was.y)); Y <= Math.min(h - 1, y); Y++) {
        const g = (Y - was.y) / (y - was.y || 1);
        col[Y * w + x] = was.c + g * (now.c - was.c); row[Y * w + x] = was.r + g;
      }
      was = now;
    }
  }
  const seen = []; row.forEach((r, i) => { if (r >= 0) seen.push(i); });
  return { top, w, h, seen: Uint32Array.from(seen), col: Float32Array.from(seen, i => col[i]), row: Float32Array.from(seen, i => Math.min(row[i], STRIP_H - 1.01)) };
}
// Runs for every frame while the lamp turns, so it makes no objects and passes over the empty parts of the strip.
function wrapStrip(map, strip, turn, into) {
  const { w, h, seen, col, row } = map, out = into.createImageData(w, h), o = out.data, shift = turn / STRIP_DEG + 0.5, line = STRIP_W * 4;
  for (let n = 0; n < seen.length; n++) {
    let c = (col[n] - shift) % STRIP_W; if (c < 0) c += STRIP_W;
    const c0 = c | 0, r0 = row[n] | 0, fc = c - c0, fr = row[n] - r0;
    const k1 = r0 * line + (c0 % STRIP_W) * 4, k2 = r0 * line + ((c0 + 1) % STRIP_W) * 4, k3 = k1 + line, k4 = k2 + line;
    const a1 = strip[k1 + 3] * (1 - fc) * (1 - fr), a2 = strip[k2 + 3] * fc * (1 - fr), a3 = strip[k3 + 3] * (1 - fc) * fr, a4 = strip[k4 + 3] * fc * fr, a = a1 + a2 + a3 + a4;
    if (!a) continue;
    const i = seen[n] * 4;
    for (let q = 0; q < 3; q++) o[i + q] = (strip[k1 + q] * a1 + strip[k2 + q] * a2 + strip[k3 + q] * a3 + strip[k4 + q] * a4) / a;
    o[i + 3] = a;
  }
  into.putImageData(out, 0, 0);
}
// What the four digits can show. A frame is { d: a byte of segments (1 = a ... 64 = g) per digit, colon, ms }. The moving
// pictures are the Hatch's own (display_art.h), written like its "Display Art" text: digits in hex, ":" for the colon, "/" and ms.
// tests/webui/faces.py puts them here and checks that they are the same.
const ART = {
  'Zzz': '005B0000/600;005B5B00/600;005B5B5B/900;00435B5B/300;0001435B/300;00000143/300;00000001/300;00000000/900',
  'Twinkle': '02000040/260;02040000/260;00042000/260;02002000/260;02000004/260;00002004:/260;00012000:/260;00010004/260;00000804/260;00010800/260;10010000/260;10000800/260;00000840:/260;10000040/260;10040000/260;00040040/260',
  'Moon': '00000000/900;00000600/700;02000F00/700;00090F00/700;00390F20:/1800;00390900/700;00390010/700;00300000/700',
  'Sunrise': '08080808/1000;08584C08/700;08390F08/700;48390F48:/450;0A390F28:/450;48390F48:/450;0A390F28:/450;48390F48:/450;08390F08/900;08584C08/700;08080808/1000',
  'Rain': '000A0000/140;00040100/140;00084020/140;01000810/140;40000008/140;08000200/140;20000400/140;10200800/140;08100002/140;00080204/140;02000408/140;04002800/140;09001000/140;40000801/140;08020040/140;00040008/140',
  'Waves': '03440C42/320;440C4203/320;0C420344/320;4203440C/320',
  'Fish': '5C000000/300;305C0000/300;00705C00/300;0000305C/300;00000070/300;00000063/350;00000001/350;00000000/700;0000005C/300;00005C06/300;005C4600/300;5C060000/300;46000000/300;63000000/350;01000000/350;00000000/700',
  'Heartbeat': '08083754:/180;08375408:/180;37540808/180;54080808/180;08080808/540;08080837/180',
  'Snake': '61000000/110;21010000/110;01010100/110;00010101/110;00000103/110;00000043/110;00004042/110;00404040/110;40404000/110;50400000/110;58000000/110;18080000/110;08080800/110;00080808/110;0000080C/110;0000004C/110;00004044/110;00404040/110;40404000/110;60400000/110',
  'Peekaboo': '36080836:/1400;63584C63:/700;63180C63:/1600;63180C40:/400;63180C63:/1200;40180C40:/160;63180C63:/1200;23180C23:/900;63180C63:/800',
  'Pac-Man': '40404040/500;39404040/170;3F404040/170;00394040/170;003F4040/170;37003940/170;37003F40/170;00370039/170;0037003F/170;00003700/340;00000037/340;00000000/500;00000037/340;00003700/340;0037000F/170;0037003F/170;37000F00/170;37003F00/170;000F0000/170;003F0000/170;0F000000/170;3F000000/170;00000000/600',
  'Fireworks': '00000000/600;00040000/160;00020000/160;00000000:/120;00636300:/160;3909090F:/240;20010102/200;10404004/200;00080800/200;00000000/500;00000400/160;00000200/160;00000220/140;0000390F/240;00002002/200;00001004/200;00000808/200;00000000/900',
  'Dance': '01767608:/320;08745601/320;01767608:/320;08567401/320;01545408:/320;08767601/320;01747408:/320;08565601/320',
  'Equalizer': '08484948/240;48494808/240;49480848/240;48084849/240;08484949/240;48494948:/240;49494808/240;48480808/240;08084848/240;48080849/240;49484848/240;08490849/240',
  Bunny: '7E000000/520;5C000000/70;00630000/110;007E0000/520;005C0000/70;00006300/110;00007E00/520;00005C00/70;00000063/110;0000007E/520;0000005C/70;00006300/110;00007E00/520;00005C00/70;00630000/110;007E0000/520;005C0000/70;63000000/110',
};
const LETTERS = '0086227e6dd24620290b2170104080523f065b4f666d7d077f6f090d614843d35f777c395e79713d76301e753815373f736b336d783e3e2a766e5b39640f2308025f7c585e7b716f74100c753014545c7367506d781c1c14766e5b4630700100';
const BLANK = { d: [0, 0, 0, 0] };
const letter = c => { const n = c.charCodeAt(0) - 32; return n >= 0 && n < 96 ? parseInt(LETTERS.substr(n * 2, 2), 16) & 127 : 0; };
const word = (text, colon) => ({ d: [...text.padEnd(4).slice(0, 4)].map(letter), colon });
const frames = text => text.replace(/^!/, '').split(';').map(f => /^([\da-f]{8})(:?)\/(\d+)/i.exec(f)).filter(Boolean).slice(0, 40)
  .map(([, d, colon, ms]) => ({ d: d.match(/../g).map(h => parseInt(h, 16) & 127), colon: !!colon, ms: Math.min(5000, Math.max(60, Number(ms))) }));
function faceFrames(face, text, stepMs, art, look, sounding) {
  if (face === 'Ticker') { const t = `    ${text}`; return [...t].map((_, i) => ({ ...word([0, 1, 2, 3].map(k => t[(i + k) % t.length]).join('')), ms: Math.max(60, stepMs) })); }
  if (face === 'Text') return [word(' '.repeat((4 - Math.min(4, text.length)) >> 1) + text)];
  if (face === 'Custom') return frames(art);
  if (face === 'Talk') {
    const still = { Surprised: '3F390F3F/60', Happy: '23180C23/60', Wink: '40180C23/60' }[look]; if (still) return frames(still);
    // The page can't hear the voice: while something plays the mouth just moves, else it stays shut. The eyes blink.
    const mouth = { c: '0808', h: '584C', w: '390F' };
    return frames([...(sounding ? 'chwhcchwwhcwhchhwcchwhwc' : 'c')].map(m => `63${mouth[m]}63/${sounding ? 130 : 3800}`).join(';') + ';40080840/160');
  }
  return frames(ART[face] || '');
}

let digitSheet = null;
function digitStrip({ d, colon, dots }) {      // one frame as white light on the strip, the colon on column 0
  const g = digitSheet = digitSheet || sheet(STRIP_W, STRIP_H, true), px = deg => deg / STRIP_DEG, w = px(7.56), h = 56, top = 44;
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, STRIP_W, STRIP_H);
  const path = new Path2D(), dot = (x, y) => { path.moveTo(x, y); path.lineTo(x + 0.01, y); };
  if (dots) [-1, 0, 1].forEach(i => dot(i * 30, top + h / 2));
  if (colon) [0.33, 0.67].forEach(y => dot((0.5 - y) * 4, top + h * y));
  [-20.37, -10.51, 2.95, 12.81].forEach((t, i) => [...'abcdefg'].forEach((k, bit) => {
    if (d[i] >> bit & 1) path.addPath(new Path2D(SEGMENT_LINES[k]), new DOMMatrix([w / 12, 0, -0.07 * h / 26, h / 26, px(t) + 2, top]));
  }));
  g.lineWidth = 5; g.lineCap = 'round'; g.strokeStyle = '#fff'; g.shadowColor = 'rgba(255,255,255,.55)'; g.shadowBlur = 9;
  for (const x of [0, STRIP_W]) { g.setTransform(1, 0, 0, 1, x, 0); g.stroke(path); }
  return g.getImageData(0, 0, STRIP_W, STRIP_H).data;
}

function turningLamp(box, clock) {
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const want = { lit: 0, level: 0, room: 0.84, r: 255, g: 255, b: 255 }, show = { ...want };
  let parts = null, paint = null, digits = BLANK, reel = [], reelKey = '', at = 0, step = null, turn = 0, spin = 0, glide = null, asked = false, last = 0;
  const wake = () => { if (parts && !asked) { asked = true; last = performance.now(); requestAnimationFrame(frame); } };

  lampParts.then(p => {
    const [w, h] = p.canvas, screen = box.querySelector('canvas'), out = screen.getContext('2d'), work = sheet(w, h), map = wrapMap(p);
    screen.width = w; screen.height = h;
    const back = sheet(STRIP_W, STRIP_H, true); back.drawImage(p.back, 0, 0);
    const backStrip = back.getImageData(0, 0, STRIP_W, STRIP_H).data, behind = sheet(map.w, map.h, true), front = sheet(map.w, map.h, true);
    let wrapped = null, frontWrapped = null, drawn = null, front360 = null;
    const layer = (alpha, steps) => {      // a picture made on the work sheet, then laid on the lamp
      work.globalCompositeOperation = 'source-over'; work.clearRect(0, 0, w, h); steps();
      out.globalAlpha = alpha; out.drawImage(work.canvas, 0, 0); out.globalAlpha = 1;
    };
    const fill = (style, how) => { work.globalCompositeOperation = how; work.fillStyle = style; work.fillRect(0, 0, w, h); };
    const lay = (img, how, y = 0) => { work.globalCompositeOperation = how; work.drawImage(img, 0, y); };
    paint = () => {
      if (drawn !== digits) { drawn = digits; front360 = digitStrip(digits); frontWrapped = null; }
      if (wrapped !== turn) { wrapped = turn; wrapStrip(map, backStrip, turn, behind); }
      if (frontWrapped !== turn) { frontWrapped = turn; wrapStrip(map, front360, turn, front); }
      const colour = `rgb(${show.r},${show.g},${show.b})`, light = show.lit * Math.pow(show.level, 1 / 3), cover = Math.max(light, 0.9 * show.lit), dim = cover ? light / cover : 0;
      out.clearRect(0, 0, w, h);
      out.drawImage(p.shadow, 0, 0);
      if (light > 0) layer(light, () => { fill(colour, 'source-over'); lay(p.floor, 'destination-in'); });
      // The lamp was rendered in studio light. A dim lamp stands in a dark room, so its own white goes down with the light,
      // and the shade is covered with a darker colour, not with less of it: that would look pale.
      // With the light off it is seen by day; in a dark room the page must not be the brightest thing there.
      const room = show.room;
      layer(1, () => { lay(p.body, 'source-over'); lay(behind.canvas, 'source-atop', map.top); fill(`rgba(8,6,12,${1 - room})`, 'source-atop'); });
      if (light > 0) {
        layer(cover, () => { fill(`rgb(${show.r * dim},${show.g * dim},${show.b * dim})`, 'source-over'); lay(p.glow, 'multiply'); lay(p.glow, 'destination-in'); });
        out.globalAlpha = show.lit * show.level; out.drawImage(p.core, 0, 0); out.globalAlpha = 1;
      }
      out.drawImage(front.canvas, 0, map.top);
      const c = Math.cos(turn * Math.PI / 180), s = Math.sin(turn * Math.PI / 180);
      if (c <= 0.3 && document.activeElement === clock) box.querySelector('.tap').focus({ preventScroll: true });
      clock.style.visibility = c > 0.3 ? '' : 'hidden';
      clock.style.transform = `translateX(${(s * 104).toFixed(1)}%) scaleX(${Math.max(c, 0.3).toFixed(3)})`;
    };
    parts = p; Object.assign(show, want);
    if (!still) { turn = -75; glide = 0; }      // it comes round to the front once: that says it can be turned
    paint(); box.classList.add('ready'); wake();
  });

  function nextFrame() {
    at = (at + 1) % reel.length; digits = reel[at]; step = setTimeout(nextFrame, digits.ms);
    if (box.offsetParent) wake();
  }
  function frame(now) {
    const dt = Math.max(0, Math.min(50, now - last)); last = now; asked = false;
    let busy = false;
    for (const k in want) {
      const d = want[k] - show[k], near = k.length === 1 ? 0.5 : 0.002;
      if (still || Math.abs(d) < near) show[k] = want[k]; else { show[k] += d * (1 - Math.exp(-dt / 130)); busy = true; }
    }
    if (spin) {
      turn += spin * dt; spin *= Math.exp(-dt / 330);
      if (Math.abs(spin) < 0.015) { spin = 0; const front = Math.round(turn / 360) * 360; if (Math.abs(turn - front) < 25) glide = front; }
    } else if (glide !== null) {
      turn += (glide - turn) * (1 - Math.exp(-dt / 190));
      if (Math.abs(glide - turn) < 0.1) { turn = glide % 360; glide = null; }
    }
    paint();
    if (busy || spin || glide !== null) { asked = true; requestAnimationFrame(frame); }
  }

  // Dragging turns the lamp; a tap that has not moved is still a tap on the light or on the clock.
  let finger = null, moved = false;
  box.addEventListener('pointerdown', e => { if (!e.isPrimary) { finger = null; moved = true; return; } if (e.button) return; finger = { id: e.pointerId, x: e.clientX, from: e.clientX, t: e.timeStamp, v: 0 }; moved = false; spin = 0; });
  box.addEventListener('pointermove', e => {
    if (!finger || e.pointerId !== finger.id) return;
    if (!moved) { if (Math.abs(e.clientX - finger.from) < 7) return; moved = true; finger.x = e.clientX; finger.t = e.timeStamp; glide = null; box.setPointerCapture(e.pointerId); return; }
    const d = (e.clientX - finger.x) / (box.clientWidth / 2) * 180 / Math.PI, dt = Math.max(1, e.timeStamp - finger.t);
    turn += d; finger.v += (d / dt - finger.v) * Math.min(1, dt / 40); finger.x = e.clientX; finger.t = e.timeStamp;
    wake();
  });
  const lift = e => {
    if (!finger || e.pointerId !== finger.id) return;
    if (moved) spin = still || e.timeStamp - finger.t > 80 ? 0 : Math.max(-1.5, Math.min(1.5, finger.v)) || 0;
    if (moved && !spin) spin = still ? 0 : 0.0001;      // a slow end still settles on the front when it is near
    finger = null; wake();
  };
  box.addEventListener('pointerup', lift); box.addEventListener('pointercancel', lift);
  box.addEventListener('click', e => { if (moved && e.detail) { e.stopPropagation(); e.preventDefault(); } moved = false; }, true);
  box.addEventListener('dragstart', e => e.preventDefault());
  box.addEventListener('keydown', e => {
    const step = { ArrowLeft: -30, ArrowRight: 30 }[e.key]; if (!step) return;
    e.preventDefault(); spin = 0; const to = (glide === null ? turn : glide) + step; if (still) turn = to; else glide = to; wake();
  });

  return {
    light(on, level, colour, night) {
      want.lit = on ? 1 : 0; if (on) want.level = level;
      want.room = on ? 0.28 + 0.6 * level : night ? 0.3 : 0.84;
      if (colour) Object.assign(want, { r: colour.r, g: colour.g, b: colour.b });
      wake();
    },
    // One frame stays; several play round and round, each for its own time. The same key goes on where it is.
    digits(key, make) {
      if (key === reelKey) return;
      reelKey = key; reel = make(); clearTimeout(step);
      if (still || reel.length < 2) { digits = reel.find(f => f.dots || f.d.some(Boolean)) || BLANK; wake(); return; }
      at = -1; nextFrame();
    },
  };
}
// ============================================================
//  WHAT THE HATCH IS DOING
// ============================================================

const SOUND_CATEGORIES = {
  'Basics': ['Water', 'White Noise', 'Ocean', 'Rain', 'Wind', 'Crickets', 'Heartbeat', 'Dryer', 'Birds', 'Brahms', 'Twinkle', 'Rock-a-bye'],
  'Noise': ['White Noise', 'Brown Noise', 'Brown Noise 2', 'Pink Noise', 'Pink Noise 2', 'Pink Noise 2 (2021)', 'Soft White Noise', 'White Noise (2019)'],
  'Nature': ['Beach', 'Beach Ambience', 'Calm Ocean', 'Calm Sea', 'Campfire', 'Campfire Lake 2', 'Cascading Waterfalls',
    'Crashing Ocean Waves', 'Forest Ambience', 'Forest Lake', 'Forest Lake (2022)', 'Forest Rain', 'Forest Song',
    'Forest Waterfall', 'Frozen Rain', 'Lazy River', 'Mid Distance Waves', 'Mighty River', 'Morning River',
    'Mountain Alps', 'Mountain Stream', 'Mountain Waterfall', 'Raging Sea', 'River Creek', 'Sea Waves', 'Sea Wind',
    'Small Waterfall', 'Sunny Beach', 'Swamp', 'Water Seawaves', 'Wide River', 'Wild River'],
  'Rain': ['Heavy Rain', 'Light Rain', 'Rain Canvas', 'Rain Car', 'Rain Lake', 'Rain Leaves', 'Rain On Metal Roof',
    'Rain Roof', 'Rainstorm', 'Spring Rain', 'Steady Rain', 'Tropical Rain', 'Urban Rain'],
  'Wind and storms': ['Arctic Wind', 'Blizzard', 'Isolated Thunder', 'Sand Storm', 'Snowstorm', 'Thunderstorm',
    'Thunderstorm Wind', 'Wind City Park', 'Wind Tent'],
  'Birds and night': ['Birds Chirping', 'Birds City Park', 'Cartoon Bird', 'Morning Birds', 'Owl', 'Sparrows Tweeting',
    'Summer Night', 'Summer Night 2', 'Village Birds', 'Warm Winter Night', 'Woodland Birds', 'Night Tranquility'],
  'Fans and machines': ['AC Fan', 'Airplane', 'Airplane Cabin', 'Crowd', 'Dishwasher', 'Fan', 'Fan Noise', 'Hair Dryer',
    'Hair Dryer 2', 'Highway', 'Industrial Vacuum Cleaner', 'Inside Train', 'Loud Fan Noise', 'Shower',
    'Vacuum', 'Vacuum Cleaner', 'Washer', 'Water Sprinkler'],
  'Music and bells': ['Bamboo Wind Chimes', 'Bells', 'Big Singing Bowl', 'Big Singing Bowl (2020)', 'Chinese Bell',
    'Chimes A', 'Chimes B', 'Forged Singing Bowl', 'Large Bamboo Wind Chimes', 'Low Singing Bowl',
    'Medium Singing Bowl', 'Old Clock Chimes', 'Quiet Singing Bowl', 'Thin Singing Bowl', 'Tibetan Bells',
    'Tibetan Singing Bowl', 'Wind Chimes', 'Wooden Wind Chimes', 'Zen Alarm'],
  'Meditation': ['Breathe With Light Exhale', 'Breathe With Light Inhale', 'Breathe With Light Pause',
    'Breathing With Light Count', 'Breathing With Light No Count', 'Eternal Space', 'Ethnic Atmosphere',
    'Meditation Background', 'Meditative Flute'],
  'Alarms': ['Alarm Beep', 'Alarm Ring', 'Alarm Signal'],
  'Heartbeats': ['Heartbeat 75', 'Heartbeat 90', 'Heartbeat 105', 'Heartbeat Blood Pumping', 'Mom Heartbeat'],
  'Fireplace': ['Fireplace', 'Fireplace (2020)']
};

const LIGHT_PRESETS = [
  { name: 'Warm White', mode: 'white' },
  { name: 'Soft Pink', r: 255, g: 120, b: 160 },
  { name: 'Lavender', r: 180, g: 130, b: 255 },
  { name: 'Sky Blue', r: 100, g: 180, b: 255 },
  { name: 'Seafoam', r: 100, g: 220, b: 180 },
  { name: 'Bedtime Pink', r: 255, g: 77, b: 140 },
  { name: 'Lilac', r: 200, g: 160, b: 255 },
  { name: 'Mint', r: 150, g: 255, b: 200 },
];

const DISPLAY_LABELS = { 'Clock': 'Time', 'Pac-Man': 'Dot eater', 'Zzz': 'Sleepy', 'Text': 'Still text', 'Ticker': 'Moving text', 'Talk': 'Talking face', 'Equalizer': 'Bouncing bars', 'Custom': 'Your own' };
const FACES = {
  'Time and words': ['Clock', 'Ticker', 'Text'],
  'Quiet pictures': ['Zzz', 'Moon', 'Twinkle', 'Bunny', 'Sunrise', 'Rain', 'Waves', 'Fish', 'Heartbeat'],
  'Lively pictures': ['Talk', 'Peekaboo', 'Snake', 'Pac-Man', 'Fireworks', 'Dance', 'Equalizer', 'Custom'],
};
const NEEDS_WORDS = ['Ticker', 'Text', 'Talk', 'Custom'];      // faces that show something one has to write or that follow a voice
const EFFECT_LABELS = { 'None': 'Steady', 'Audio Reactive': 'Moves with sound', 'Beat': 'Pulses with music' };

function lampLight() {
  const l = get('light-light');
  return { on: !!l && l.state === 'ON', level: l && l.brightness !== undefined ? l.brightness : 0, colour: l ? l.color : WARM_WHITE, white: !!l && l.isWhite, effect: (l && l.effect) || 'None' };
}
// The Hatch reports a colour with its brightest part at full, so two colours are compared that way.
function sameColour(a, b) {
  const full = c => { const m = Math.max(c.r, c.g, c.b, 1); return [c.r, c.g, c.b].map(v => v * 255 / m); };
  const x = full(a), y = full(b);
  return x.every((v, i) => Math.abs(v - y[i]) < 8);
}
const lightCss = l => l.white ? '#ffecd2' : `rgb(${l.r},${l.g},${l.b})`;
const isPreset = p => { const l = lampLight(); return l.on && (p.mode ? l.white : !l.white && sameColour(p, l.colour)); };
// The clock is off: it is night or a nap, and somebody may be asleep beside it.
const dark = () => !!state['switch-clock_display'] && !isOn('switch-clock_display');
// In a dark room the light comes on softly, however bright it was last.
function lightOn(more, patch) {
  const l = lampLight(), soft = !l.on && dark(), level = Math.min(l.level || 1, 0.15);
  const q = [more, soft ? `brightness=${Math.max(1, Math.round(level * 255))}&transition=1` : ''].filter(Boolean).join('&');
  return send('light-light', `turn_on${q ? `?${q}` : ''}`, { state: 'ON', ...(soft ? { brightness: level } : {}), ...patch });
}
const lightOff = () => { dropSteps('Brightness'); return send('light-light', 'turn_off', { state: 'OFF' }); };
// While the light is off its slider stands at the left end, so minus does nothing and plus begins very dim.
const setBrightness = percent => lampLight().on || percent > 1 ? send('light-light', `turn_on?brightness=${Math.max(1, Math.round(percent * 2.55))}`, { state: 'ON', brightness: percent / 100 }) : refresh();
const setColour = p => p.mode || p.white ? lightOn('white_value=255', { isWhite: true, color: WARM_WHITE })
  : lightOn(`r=${p.r}&g=${p.g}&b=${p.b}`, { isWhite: false, color: { r: p.r, g: p.g, b: p.b } });

// "loop|Water", "spotify|Title - Artist", "card|path|start|tag", "stream|playing", "idle": the Now Playing text of the
// firmware. The Sound select wins over it, and a loop is the select's alone: the text lags behind while it fades out.
function nowPlaying() {
  const sound = value('select-sound');
  if (sound && sound !== 'Off') return { kind: 'sound', text: sound };
  const raw = String(value('text_sensor-now_playing')), i = raw.indexOf('|');
  if (i < 1 || raw.startsWith('loop|')) return null;
  return { kind: raw.slice(0, i), text: playingText(raw.slice(0, i), raw.slice(i + 1)) };
}
const fading = () => value('select-sound') === 'Off' && String(value('text_sensor-now_playing')).startsWith('loop|');
function playingText(kind, rest) {
  if (kind === 'spotify') return rest || 'Music';
  if (kind !== 'card') return 'Music or a story';
  // "RestMini_Sounds/FiveLittleMonkeys_20210218.mp3" -> "Five Little Monkeys"
  const name = rest.split('|')[0].replace(/^.*\//, '').replace(/\.[^.]*$/, '').replace(/[_ ]\d{8}$/, '').replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2');
  return name.charAt(0).toUpperCase() + name.slice(1);
}
let choice = 0;                   // counts what is chosen, Stop too: a start that still waits for the volume gives way to a later one
async function play(name) {
  starting = null; tried = { name, at: Date.now() }; const mine = ++choice, quiet = await hush();
  if (mine !== choice) return false;
  if (!quiet) { tried = null; refresh(); return false; }  // still at the day's volume: do not start
  return choose('select-sound', name);
}
// What starts from silence at night is not louder than the bedtime volume, whatever the afternoon was.
const nightNow = () => { const bed = minutesOf('time-bedtime'), up = minutesOf('time-wake_time'), t = minutesNow(); return bed !== null && up !== null && (bed > up ? t >= bed || t < up : t >= bed && t < up); };
async function hush() {
  const most = Number(value('number-bedtime_volume', 100));
  if (dark() && nightNow() && !nowPlaying() && Number(value('number-volume', 0)) > most) return setNumber('number-volume', most);
  return true;
}

// Stop stops whatever plays. Firmware without the "Stop Sound" button can stop only its own sounds and card files.
const canStop = np => !!state['button-stop_sound'] || np.kind === 'sound' || np.kind === 'card';
function stopStep(np) {
  const idle = np && np.kind !== 'sound' ? { 'text_sensor-now_playing': { value: 'idle' } } : {};
  if (state['button-stop_sound']) return ['button-stop_sound', 'press', { 'select-sound': { value: 'Off' }, ...idle }];
  if (np && np.kind === 'card') return ['text-card_play', 'set?value=STOP', { 'select-sound': { value: 'Off' }, ...idle }];
  return ['select-sound', 'set?option=Off', { 'select-sound': { value: 'Off' } }];
}
function stopSound() { choice++; tried = null; starting = null; const [id, action, patches] = stopStep(nowPlaying()); return send(id, action, null, patches); }

function clockTime(hhmm) {
  const [h, m] = String(hhmm || '').split(':').map(Number);
  return isNaN(m) ? '' : new Date(2000, 0, 1, h, m).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}
// Whoever picks a face wants to see it, so a dark clock comes on.
const pickFace = f => choose('select-display', f).then(ok => ok && dark() ? send('switch-clock_display', 'turn_on', { state: 'ON' }) : ok);
const phoneTime = () => clockTime(`${new Date().getHours()}:${new Date().getMinutes()}`);
const minutesOf = id => { const [h, m] = String(value(id)).split(':').map(Number); return isNaN(m) ? null : h * 60 + m; };
const minutesNow = () => new Date().getHours() * 60 + new Date().getMinutes();

// --- Time zone ---

// The phone's time zone as the POSIX rule the firmware reads. Browsers give only a name, so the rule is worked out from
// the clock changes of the next years. A zone without a yearly rule gets its present offset.
function phoneTimeZone() {
  const offset = t => new Date(t).getTimezoneOffset();             // minutes west of UTC, as in POSIX
  const hhmm = min => { const m = Math.abs(min); return (min < 0 ? '-' : '') + Math.floor(m / 60) + (m % 60 ? ':' + String(m % 60).padStart(2, '0') : ''); };
  const fixed = m => `<STD>${hhmm(m)}`;
  const year = new Date().getFullYear(), DAY = 864e5, found = { on: [], off: [] };
  for (let y = year; y < year + 7; y++) {
    const end = new Date(y + 1, 0, 1).getTime();
    for (let t = new Date(y, 0, 1).getTime(); t < end; t += DAY) {
      if (offset(t) === offset(t + DAY)) continue;
      let lo = t, hi = t + DAY;
      while (hi - lo > 6e4) { const mid = lo + Math.floor((hi - lo) / 12e4) * 6e4; if (offset(mid) === offset(lo)) lo = mid; else hi = mid; }
      const was = offset(lo), wall = new Date(hi - was * 6e4);     // the moment of the change on the old clock, read with getUTC*
      const day = wall.getUTCDate(), days = new Date(Date.UTC(wall.getUTCFullYear(), wall.getUTCMonth() + 1, 0)).getUTCDate();
      found[offset(hi) < was ? 'on' : 'off'].push({ year: wall.getUTCFullYear(), day, month: wall.getUTCMonth() + 1, week: Math.ceil(day / 7), last: day + 7 > days,
        dow: wall.getUTCDay(), at: wall.getUTCHours() * 60 + wall.getUTCMinutes(), std: Math.max(was, offset(hi)), dst: Math.min(was, offset(hi)) });
    }
  }
  const rule = list => {
    const f = list[0];
    if (list.length < 6 || list.some(c => c.month !== f.month || c.dow !== f.dow || c.at !== f.at)) return null;
    const week = list.every(c => c.last) ? 5 : list.every(c => c.week === f.week) ? f.week : 0;
    return week ? `M${f.month}.${week}.${f.dow}/${hhmm(f.at)}` : null;
  };
  // A change at midnight belongs to the evening before in some zones (Chile: the first Saturday, 24:00).
  const eveBefore = list => list.map(c => { const d = new Date(Date.UTC(2000, 0, 1)); d.setUTCFullYear(c.year, c.month - 1, c.day - 1);
    const day = d.getUTCDate(), days = new Date(Date.UTC(c.year, d.getUTCMonth() + 1, 0)).getUTCDate();
    return { ...c, month: d.getUTCMonth() + 1, week: Math.ceil(day / 7), last: day + 7 > days, dow: d.getUTCDay(), at: c.at + 1440 }; });
  const either = list => rule(list) || (list.length && list.every(c => c.at === 0) ? rule(eveBefore(list)) : null);
  const on = either(found.on), off = either(found.off);
  if (!on || !off) return fixed(offset(Date.now()));
  return `<STD>${hhmm(found.on[0].std)}<DST>${hhmm(found.on[0].dst)},${on},${off}`;
}
let zoneRule = ['', 0];
function phoneZone() { if (Date.now() - zoneRule[1] > 36e5) zoneRule = [phoneTimeZone(), Date.now()]; return zoneRule[0]; }
// '' when the Hatch has this phone's zone, 'never' when nobody has given it one, 'other' when it was given another one.
function zoneQuestion() { const e = get('text-time_zone'); return !e || e.value === phoneZone() ? '' : e.value ? 'other' : 'never'; }
const ZONE_WHY = 'Tap once, even if it is right already.', zoneWish = () => `Set the Hatch's clock to ${phoneTime()}`;
function useThisZone() {
  const first = zoneQuestion() === 'never' && !inTheApp() && matchMedia('(pointer: coarse)').matches;
  setText('text-time_zone', phoneZone()).then(ok => {
    if (ok) say(first ? "Done, the Hatch's clock is set. To find this page again, add it to your phone's home screen." : "Done. The Hatch's clock and schedule now use this phone's time zone.", first ? 12000 : 6000);
  });
}

// ============================================================
//  SCENES
// ============================================================

// Never red or orange (night rule). Bedtime is what the schedule does at bedtime (unhatched.yaml, schedule_bedtime).
// What a scene does not name, it leaves alone: Night Light must not stop the white noise.
const DEFAULT_SCENES = [
  { name: 'Bedtime', volume: 25, sound: 'White Noise', clockDisplay: false, light: { on: true, brightness: 15, r: 255, g: 77, b: 140, effect: 'None' } },
  { name: 'Night Light', light: { on: true, brightness: 5, white: true, effect: 'None' } },
  { name: 'All Off', sound: 'Off', light: { on: false } },
  { name: 'Nap', volume: 20, sound: 'Rain', clockDisplay: false, light: { on: true, brightness: 8, r: 180, g: 130, b: 255, effect: 'None' } },
  { name: 'Wake Up', sound: 'Off', display: 'Clock', clockDisplay: true, fade: 10, light: { on: true, brightness: 60, white: true, effect: 'None' } },
];
const isBuiltIn = name => DEFAULT_SCENES.some(d => d.name === name);
function builtIn(d) {
  if (d.name !== 'Bedtime') return d;      // the schedule's own sound and volume: one bedtime, not two
  const night = state['button-start_bedtime'] && shelf && listNamed(shelf.bedtime), what = night ? { list: { id: night.id, name: listName(night) }, sound: undefined } : { sound: value('select-bedtime_sound') || d.sound };
  return { ...d, ...what, schedule: !!state['button-start_bedtime'], light: { effect: 'None', ...keptLight('text-bedtime_light') }, volume: Number(value('number-bedtime_volume')) || d.volume };
}
function allScenes() {      // the built-in ones first, each in the version the family has saved
  const own = loadScenes();
  return [...DEFAULT_SCENES.map(d => own.find(s => s.name === d.name) || builtIn(d)), ...own.filter(s => !isBuiltIn(s.name))];
}
const fullLight = (l, more) => ({ brightness: 30, r: 255, g: 77, b: 140, effect: 'None', ...l, ...more });

let activeScene = null, sceneAt = 0, startingScene = '', sceneRun = 0;
function lightStep(light, fade) {
  if (!light.on) return ['light-light', `turn_off?transition=${fade}`, { 'light-light': { state: 'OFF' } }];
  const l = fullLight(light), level = Math.max(1, Math.round(l.brightness * 2.55));
  return ['light-light', `turn_on?brightness=${level}&${l.white ? 'white_value=255' : `r=${l.r}&g=${l.g}&b=${l.b}`}&effect=${encodeURIComponent(l.effect || 'None')}&transition=${fade}`,
    { 'light-light': { state: 'ON', brightness: l.brightness / 100, isWhite: !!l.white, color: l.white ? WARM_WHITE : { r: l.r, g: l.g, b: l.b }, effect: l.effect || 'None' } }];
}
// One command after the other. The page shows the whole scene at once, and takes back what did not arrive. A later tap
// wins: another scene ends this one, and Stop or the lamp takes its own part out of it.
async function applyScene(scene) {
  const run = ++sceneRun;
  dropSteps();
  const steps = [], spotify = (nowPlaying() || {}).kind === 'spotify', fade = scene.fade || 3;
  if (scene.sound && scene.sound !== 'Off' && scene.volume !== undefined) steps.push(['number-volume', `set?value=${scene.volume}`, { 'number-volume': { value: String(scene.volume) } }]);
  if (scene.light) steps.push(lightStep(scene.light, fade));
  if (scene.list && scene.volume !== undefined) steps.push(['number-volume', `set?value=${scene.volume}`, { 'number-volume': { value: String(scene.volume) } }]);
  if (scene.sound === 'Off') steps.push(stopStep(nowPlaying()));
  else if (scene.sound) steps.push(['select-sound', `set?option=${encodeURIComponent(scene.sound)}`, { 'select-sound': { value: scene.sound } }]);
  if (scene.display) steps.push(['select-display', `set?option=${encodeURIComponent(scene.display)}`, { 'select-display': { value: scene.display } }]);
  if (scene.clockDisplay !== undefined) steps.push(['switch-clock_display', `turn_${scene.clockDisplay ? 'on' : 'off'}`, { 'switch-clock_display': { state: scene.clockDisplay ? 'ON' : 'OFF' } }]);
  // The Hatch starts its own bedtime itself, with the playlist and the sound that follows it.
  if (scene.schedule) steps.splice(0, steps.length, ['button-start_bedtime', 'press', Object.assign({}, ...steps.map(([, , patches]) => patches))]);
  if (scene.sound || scene.list || scene.schedule) { choice++; starting = null; }      // a scene of light alone leaves a sound that is starting alone
  tried = scene.sound && scene.sound !== 'Off' ? { name: scene.sound, at: Date.now() } : null;
  startingScene = scene.name;
  const done = steps.map(([, , patches]) => expect(patches));
  let why = '', sent = 0, overruled = false;
  for (const [id, action] of steps) {
    if (!done[sent].stands()) overruled = true; else why = await post(id, action);
    if (why || run !== sceneRun) break;
    done[sent++](true);
  }
  done.slice(sent).forEach(end => end(false));
  if (run !== sceneRun) return;
  startingScene = '';
  if (why) { if (online !== false) say(sent ? `Only part of ${scene.name} reached the Hatch. Tap it again.` : why); return; }
  activeScene = scene; sceneAt = overruled ? 0 : Date.now();
  if (scene.list && scene.schedule) { starting = { ...scene.list, at: Date.now() }; readShelf(); }
  else if (scene.list) { if (shelf) playList(scene.list.id, scene.list.name); else say("This Hatch can't start playlists yet. It needs the newest version."); }
  setTimeout(refresh, 2600);
  if (spotify && scene.sound === 'Off' && !state['button-stop_sound']) say('Spotify is still playing. Pause it in the Spotify app.');
  refresh();
}
function whatIsOn() {      // as a scene. Spotify and stories cannot be started again by a scene, so the sound stays out.
  const np = nowPlaying(), l = lampLight(), s = {};
  if (!np || np.kind === 'sound') s.sound = np ? np.text : 'Off';
  const l0 = lists().find(listOn);
  if (l0) s.list = { id: l0.id, name: listName(l0) };
  if (l0 || np && np.kind === 'sound') s.volume = Math.round(Number(value('number-volume', 40)));
  s.light = { on: l.on, brightness: Math.max(1, Math.round(l.level * 100)), white: l.white, r: l.colour.r, g: l.colour.g, b: l.colour.b, effect: l.effect };
  if (state['switch-clock_display']) s.clockDisplay = isOn('switch-clock_display');
  if (s.clockDisplay) s.display = value('select-display', 'Clock');
  return s;
}
function sceneRuns() {      // is the scene that was tapped still what the Hatch does?
  const s = activeScene;
  if (!s) return false;
  if (Date.now() - sceneAt < 2500) return true;
  const l = lampLight(), np = nowPlaying();
  if (s.list && !(starting && starting.id === s.list.id) && !(shelf && shelf.now === s.list.id && np && np.kind === 'spotify')) return false;
  if (s.sound && s.sound !== (np ? np.text : 'Off')) return false;
  if (s.sound && s.sound !== 'Off' && s.volume !== undefined && Math.abs(Number(value('number-volume')) - s.volume) > 2) return false;
  if (s.display && value('select-display') !== s.display) return false;
  if (s.clockDisplay !== undefined && isOn('switch-clock_display') !== s.clockDisplay) return false;
  if (!s.light) return true;
  if (!!s.light.on !== l.on) return false;
  if (!s.light.on) return true;
  const want = fullLight(s.light);
  return Math.abs(want.brightness - l.level * 100) <= 3 && !!want.white === l.white && (want.white || sameColour(want, l.colour));
}
function sceneLine(s) {      // "Water at 25%, light 15%, clock dark"
  const parts = [];
  if (s.list) parts.push(s.volume === undefined ? s.list.name : `${s.list.name} at ${s.volume}%`); else if (s.sound === 'Off') parts.push('sound off'); else if (s.sound) parts.push(s.volume === undefined ? s.sound : `${s.sound} at ${s.volume}%`);
  if (s.light) parts.push(s.light.on ? `light ${fullLight(s.light).brightness}%` : 'light off');
  if (!s.sound && !s.list) parts.push('sound stays as it is');
  if (!s.light) parts.push('light stays as it is');
  if (s.clockDisplay !== undefined) parts.push(s.clockDisplay ? 'clock on' : 'clock dark');
  const text = parts.join(', ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}
// With the clock off, what would light the room asks twice.
const rouses = s => dark() && (s.clockDisplay === true || !!s.light && s.light.on && fullLight(s.light).brightness > 30);
function sceneDot(s) { return s.light && s.light.on ? el('i', { style: { background: lightCss(fullLight(s.light)) } }) : el('i', { class: 'off' }); }

// ============================================================
//  HOME
// ============================================================

// The home screen is built once and then changed in place, so that the light can fade and a slider stays under the finger.
const HOME_COLOURS = ['Bedtime Pink', 'Lavender', 'Sky Blue', 'Seafoam', 'Mint', 'Warm White'].map(n => LIGHT_PRESETS.find(p => p.name === n));
const PLAY_ICON = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="currentColor"><path d="M6 3.5v15L19 11z"/></svg>';
const STOP_ICON = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="currentColor"><rect x="4" y="4" width="14" height="14" rx="3"/></svg>';
const PLUS_ICON = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M11 4v14M4 11h14"/></svg>';

const drawing = d => `<svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const DRAWINGS = {
  gear: '<circle cx="12" cy="12" r="2.6"/><circle cx="12" cy="12" r="6.6"/><path d="M12 5.4V3M12 21v-2.4M5.400 12H3M21 12h-2.400M7.300 7.300L5.600 5.600M18.400 18.400l-1.700-1.700M7.300 16.700l-1.700 1.700M18.400 5.600l-1.700 1.700"/>',
  power: '<path d="M12 3.500v8M7 6.800a7.300 7.300 0 1 0 10 0"/>',
  light: '<path d="M9.200 17.500h5.600M10.200 20.500h3.600M9.200 17.500c0-1.500-.4-2.200-1.300-3.200a5.900 5.900 0 1 1 8.200 0c-.9 1-1.300 1.700-1.300 3.200"/>',
  sound: '<path d="M4 9.500v5h3.500l4.500 4v-13l-4.500 4zM15.500 9.200a4 4 0 0 1 0 5.600M18 6.700a7.500 7.500 0 0 1 0 10.600"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7.500V12l3 2"/>',
  scenes: '<path d="M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4"/>',
  more: '<path stroke-width="3" d="M5.500 12h.01M12 12h.01M18.500 12h.01"/>',
  controls: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  full: '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
};
const PANES = [['light', 'Light'], ['sound', 'Sound'], ['clock', 'Clock'], ['scenes', 'Scenes'], ['more', 'More']];
let pane = 'light';      // which of the quick controls are open over the lamp
function buildHome() {
  const n = el('div', { class: 'home' });
  n.innerHTML = `<header><h1></h1><button class="plain gear">${drawing(DRAWINGS.gear)}</button></header>
    <div class="stage"><div class="lamp"><svg aria-hidden="true" viewBox="-1 3 242 409" preserveAspectRatio="none" fill="${T.shape}"><path d="${BASE_SHAPE}"/><path d="${SHADE}"/></svg><canvas aria-hidden="true"></canvas><button class="tap"></button><button class="clock"></button></div></div>
    <div class="panel"><div class="notice"></div>
    <div class="colours" data-pane="light"></div>
    <div class="level" data-pane="light"><button class="power">${drawing(DRAWINGS.power)}</button><input class="bright" type="range" min="1" max="100" aria-label="Brightness"><output></output></div>
    <div class="sound"><button class="play"></button><button class="plain what"><b></b><span></span></button><button class="view"></button></div>
    <div class="quick" data-pane="sound"></div>
    <div class="level" data-pane="sound"><span class="sign" aria-hidden="true">${drawing(DRAWINGS.sound)}</span><input class="vol" type="range" min="0" max="100" aria-label="Volume"><output></output></div>
    <div class="quick faces" data-pane="clock"></div>
    <div class="level" data-pane="clock"><button class="power">${drawing(DRAWINGS.power)}</button><input class="dim" type="range" min="1" max="100" aria-label="Clock brightness"><output></output></div>
    <div class="scenes" data-pane="scenes"></div>
    <button class="plain night"></button>
    <div class="tiles" data-pane="more"></div>
    <div class="tabs"></div></div>`;
  const q = c => n.querySelector(c), gear = q('.gear'), tap = q('.tap'), clock = q('.clock'), playing = q('.play'), what = q('.what'), scenes = q('.scenes'), notice = q('.notice');
  gear.onclick = () => openScreen('settings');
  q('.power').onclick = once('light', () => lampLight().on ? lightOff() : lightOn());
  clock.onclick = () => { if (front() || !(resting || upright.matches)) openScreen('display'); };      // over the lamp it opens the quick controls: letItRest
  what.onclick = () => { if (!resting) openScreen((nowPlaying() || {}).kind === 'spotify' ? shelf ? 'playlists' : 'music' : 'sounds'); };
  q('.night').onclick = () => openScreen('schedule');
  const lastSound = () => loadRecentSounds()[0] || 'Water';
  playing.onclick = once('play', () => nowPlaying() || starting ? stopSound() : play(lastSound()));
  const more = el('button', { 'aria-label': 'More colors and effects', title: 'More colors and effects', onclick: () => openScreen('light') });
  more.innerHTML = PLUS_ICON;
  const dots = HOME_COLOURS.map(p => el('button', { 'aria-label': p.name, title: p.name, onclick: () => setColour(p) }, el('i', { style: { background: lightCss(p.mode ? { white: true } : p) } })));
  q('.colours').append(...dots, more);
  const view = q('.view'), power = q('.power'), quick = q('.quick'), tiles = q('.tiles'), panes = [...n.querySelectorAll('[data-pane]')];
  const tabs = PANES.map(([id, name]) => { const b = el('button', { 'data-tab': id, 'aria-label': id === 'more' || id === 'scenes' ? name : `${name} controls`, onclick: () => { pane = id; home.update(); } }); b.innerHTML = `${drawing(DRAWINGS[id])}<span>${name}</span>`; return b; });
  q('.tabs').append(...tabs);
  const tile = (name, id) => { const b = el('button', { onclick: () => openScreen(id) }, el('b', null, name), el('span')); tiles.append(b); return b; };
  const tileSchedule = tile('Schedule', 'schedule'), tileTimer = hasTimer() ? tile('Sleep timer', 'timer') : tile('Music', 'music'), tileButtons = tile('Buttons', 'buttons'), tileSettings = tile('Settings', 'settings');
  const about = (b, text) => { b.lastChild.textContent = text; };
  let quickKey = '', quickNames = [], viewShows = null;

  // The lamp on the page follows the finger; the lamp in the room follows when the finger lets go.
  const lamp = turningLamp(q('.lamp'), clock), bright = q('.bright'), vol = q('.vol'), dim = q('.dim'), clockPower = dim.previousElementSibling, faces = q('.faces');
  for (const [slider, by, name] of [[bright, 1, 'Brightness'], [vol, 2, 'Volume'], [dim, 5, 'Clock brightness']]) { const [less, more] = steps(slider, by, name); slider.before(less); slider.after(more); }
  const tell = (slider, text, spoken) => { slider.parentNode.lastElementChild.textContent = text; slider.setAttribute('aria-valuetext', spoken); };
  function showLight(level, on, colour) {
    root.style.setProperty('--glow', on ? 0.3 + 0.7 * level : 0);
    lamp.light(on, level, colour, front() === 'bedLight' || front() !== 'wakeLight' && dark());
    const percent = Math.max(1, Math.round(level * 100));
    tell(bright, on ? `${percent}%` : 'Off', on ? `${percent} percent` : 'Off');
  }
  bright.oninput = () => showLight(Number(bright.value) / 100, true);
  bright.onchange = () => setBrightness(Number(bright.value));
  vol.oninput = () => tell(vol, `${vol.value}%`, `${vol.value} percent`);
  vol.onchange = () => setNumber('number-volume', vol.value);
  dim.oninput = () => tell(dim, `${dim.value}%`, `${dim.value} percent`);
  dim.onchange = () => setNumber('number-clock_brightness', dim.value);
  clockPower.onclick = once('clock', () => { dropSteps('Clock brightness'); const on = !isOn('switch-clock_display'); return send('switch-clock_display', `turn_${on ? 'on' : 'off'}`, { state: on ? 'ON' : 'OFF' }); });

  function subline(np) {
    if (waiting) return 'Checking...';
    if (starting) return 'Starting, this can take half a minute';
    const left = minutesLeft();
    if (!np) return fading() ? 'Fading out...' : left && lampLight().on && isOn('switch-sleep_timer_light') ? `Light off in ${left} min` : resting || upright.matches ? 'Not playing' : 'Not playing. Choose a sound';
    const v = Number(value('number-volume', 40));
    if (left && v >= 1) return `Off in ${left} min`;
    if (np.kind === 'sound' && v >= 1 && isOn('switch-schedule') && !zoneQuestion() && nightNow()) return `Until ${clockTime(value('time-wake_time'))}, volume ${Math.round(v)}%`;
    if (resting) return `Volume ${Math.round(v)}%`;
    if (np.kind === 'spotify') { const l = lists().find(listOn); return l ? `From ${listName(l)}` : 'From Spotify'; }
    if (v < 1) return 'Playing, but the volume is at 0';
    if (np.text === 'Heartbeat' && v < 50) return "Very soft. Turn it up if you can't hear it";
    return upright.matches ? `Volume ${Math.round(v)}%` : 'Choose another sound';
  }
  let sceneKey = '', faceKey = '';
  function update() {
    const plan = planned(), l = plan ? { on: plan.on, level: plan.brightness / 100, colour: plan.white ? WARM_WHITE : plan } : lampLight(), np = nowPlaying(), zone = zoneQuestion(), ready = updateAvailable();
    q('h1').textContent = deviceName || 'Your Hatch';
    gear.classList.toggle('ready', ready);
    gear.setAttribute('aria-label', ready ? 'Settings, update ready' : 'Settings');

    root.style.setProperty('--lamp', `${l.colour.r},${l.colour.g},${l.colour.b}`);
    showLight(l.level, l.on, l.colour);
    bright.value = l.on ? Math.max(1, Math.round(l.level * 100)) : 1;
    power.setAttribute('aria-label', l.on ? 'Turn the light off' : 'Turn the light on'); power.setAttribute('aria-pressed', String(l.on));
    tap.setAttribute('aria-label', resting ? 'Lamp. Show the controls' : 'Lamp. Full screen');
    if (viewShows !== resting) { viewShows = resting; view.innerHTML = resting ? `${drawing(DRAWINGS.controls)}<span>Controls</span>` : `${drawing(DRAWINGS.full)}<span>Full screen</span>`; }
    for (const e of panes) e.classList.toggle('on', e.dataset.pane === pane);
    for (const b of tabs) b.setAttribute('aria-pressed', String(b.dataset.tab === pane));
    tabs[tabs.length - 1].classList.toggle('ready', ready); tileSettings.classList.toggle('ready', ready);
    dots.forEach((b, i) => b.setAttribute('aria-pressed', String(isPreset(HOME_COLOURS[i]))));
    // While the time zones differ the real clock may show another time, so the picture does not pretend to know it.
    const clockOn = plan ? front() === 'wakeLight' : isOn('switch-clock_display'), face = value('select-display', 'Clock'), now = new Date();
    const text = String(value('text-display_text') || ''), art = String(value('text-display_art') || ''), speed = Number(value('number-ticker_speed', 350)), look = value('select-face'), digits = `${String(now.getHours() % 12 || 12).padStart(2)}${String(now.getMinutes()).padStart(2, '0')}`;
    if (!clockOn) lamp.digits('off', () => []);
    else if (face === 'Clock') lamp.digits(zone ? 'dots' : digits, () => [zone ? { ...BLANK, dots: true } : word(digits, true)]);
    else lamp.digits([face, text, speed, art, look, !!np].join('\n'), () => faceFrames(face, text, speed, art, look, !!np));
    clock.setAttribute('aria-label', !clockOn ? 'Clock, off' : face !== 'Clock' ? `Clock, ${DISPLAY_LABELS[face] || face}` : zone ? 'Clock' : `Clock, ${phoneTime()}`);

    const seen = Math.round(Number(value('number-clock_brightness', 50))), dims = !!state['number-clock_brightness'];
    clockPower.setAttribute('aria-label', clockOn ? 'Turn the clock off' : 'Turn the clock on'); clockPower.setAttribute('aria-pressed', String(clockOn));
    dim.value = seen; tell(dim, !clockOn ? 'Off' : dims ? `${seen}%` : 'On', clockOn ? `${seen} percent` : 'Off');
    for (const e of dim.parentNode.querySelectorAll('.dim, .step')) e.style.visibility = dims && clockOn ? '' : 'hidden';      // as on the Clock screen: a clock that is off has no brightness to set
    const offered = (get('select-display') || {}).option || [], offer = [...new Set([face, ...Object.values(FACES).flat()])].filter(f => offered.includes(f) && (f === face || !NEEDS_WORDS.includes(f))).sort((a, b) => (b === 'Clock') - (a === 'Clock'));
    if (faceKey !== offer.join() && (resting || pane !== 'clock' || !faceKey)) {      // their order stays while one is looking at them
      faceKey = offer.join();
      faces.replaceChildren(el('button', { class: 'all', onclick: () => openScreen('display') }, 'All faces'), ...offer.map(f => el('button', { 'data-face': f, onclick: () => pickFace(f) }, DISPLAY_LABELS[f] || f)));
    }
    for (const b of faces.querySelectorAll('[data-face]')) b.setAttribute('aria-pressed', String(clockOn && b.dataset.face === face));

    // On a short screen the sheet would cover the clock that is being changed, so the lamp moves up.
    const stage = q('.stage'), body = q('.lamp'), sheet = q('.panel');
    n.style.setProperty('--lift', upright.matches && !resting && pane === 'clock' && !front() ? Math.max(0, stage.offsetTop + body.offsetTop + body.offsetHeight + 6 - sheet.offsetTop) : 0);

    if (zone !== 'never') { if (notice.firstChild) notice.replaceChildren(); }
    else {
      if (!notice.firstChild) notice.append(el('button', { onclick: useThisZone }, el('b'), el('span', null, ZONE_WHY)));
      notice.querySelector('b').textContent = zoneWish();
    }

    const last = lastSound(), icon = np || starting ? STOP_ICON : PLAY_ICON, busy = !!starting || !!wishes['select-sound'] || !!wishes['text_sensor-now_playing'];
    if (playing.dataset.shows !== String(!!(np || starting))) { playing.innerHTML = icon; playing.dataset.shows = String(!!(np || starting)); }
    playing.style.visibility = np && !canStop(np) ? 'hidden' : '';
    playing.setAttribute('aria-pressed', String(!!(np || starting)));
    playing.setAttribute('aria-label', np || starting ? 'Stop the sound' : `Play ${last}`);
    playing.classList.toggle('busy', busy); playing.toggleAttribute('aria-busy', busy);
    q('.what b').textContent = starting ? starting.name : np ? storyName(np) : last;
    q('.what span').textContent = subline(np);
    const v = Math.round(Number(value('number-volume', 40)));
    vol.value = v; tell(vol, `${v}%`, `${v} percent`);

    const list = allScenes(), key = JSON.stringify(list.map(s => [s.name, s.light]));
    if (key !== sceneKey) {
      sceneKey = key;
      const add = el('button', { class: 'new', 'aria-label': "Save what's on now as a scene", title: "Save what's on now as a scene", onclick: newScene });
      add.innerHTML = PLUS_ICON;
      scenes.replaceChildren(...list.map(s => el('button', { 'data-scene': s.name, onclick: () => { const now = allScenes().find(x => x.name === s.name) || s, key = `scene ${s.name}`; if (rouses(now)) twice(key, () => applyScene(now)); else once(key, () => applyScene(now))(); } }, sceneDot(s), s.name)), add);
    }
    const chosen = startingScene || (sceneRuns() ? activeScene.name : '');
    for (const b of scenes.querySelectorAll('[data-scene]')) {
      b.setAttribute('aria-pressed', String(b.dataset.scene === chosen));
      b.toggleAttribute('aria-busy', b.dataset.scene === startingScene);
      b.lastChild.textContent = asked === `scene ${b.dataset.scene}` ? 'Tap again' : b.dataset.scene;
    }
    const bed = clockTime(value('time-bedtime')), up = clockTime(value('time-wake_time')), night = isOn('switch-schedule') && bed ? ['Bedtime ', el('b', null, bed), ', up at ', el('b', null, up)] : ['Bedtime is off'];
    q('.night').replaceChildren(...night);
    about(tileSchedule, isOn('switch-schedule') && bed ? `${bed} to ${up}` : 'Off');
    about(tileTimer, !hasTimer() ? 'Spotify, memory card' : minutesLeft() ? `Off in ${minutesLeft()} min` : 'Off'); about(tileButtons, 'What they do'); about(tileSettings, ready ? 'Update ready' : 'Wi-Fi, updates');

    // The sounds one is likely to want. Their order stays while one is looking at them.
    const known = (get('select-sound') || {}).option || [];
    if (resting || pane !== 'sound' || !quickNames.length) quickNames = [...new Set([...loadFavSounds(), ...loadRecentSounds(), 'Water', 'White Noise', 'Rain', 'Ocean', 'Heartbeat', 'Brown Noise'])].filter(s => !known.length || known.includes(s)).slice(0, 10);
    const quickLists = lists().slice(0, 4), wantKey = JSON.stringify([quickNames, quickLists.map(l => [l.id, l.name, l.image || coversAsked[l.id]]), hasTimer()]);
    if (wantKey !== quickKey) {
      quickKey = wantKey;
      quick.replaceChildren(el('button', { class: 'all', onclick: () => openScreen('sounds') }, 'All sounds'), ...(hasTimer() ? [el('button', { class: 'all timer', onclick: () => openScreen('timer') })] : []), ...quickLists.map(l => el('button', { class: 'list', 'data-list': l.id, onclick: () => playList(l.id, listName(l)) }, cover(l), listName(l))), ...quickNames.map(s => el('button', { 'data-sound': s, onclick: () => play(s) }, s)));
    }
    const timer = quick.querySelector('.timer');
    if (timer) timer.textContent = minutesLeft() ? `Off in ${minutesLeft()} min` : 'Sleep timer';
    for (const b of quick.querySelectorAll('[data-list]')) { b.setAttribute('aria-pressed', String(listOn({ id: b.dataset.list }))); b.toggleAttribute('aria-busy', !!starting && starting.id === b.dataset.list); }
    for (const b of quick.querySelectorAll('[data-sound]')) b.setAttribute('aria-pressed', String(!!np && np.text === b.dataset.sound));
  }
  return { node: n, update, showLight };
}
// ============================================================
//  PARTS OF A SCREEN
// ============================================================

const IC = {
  back: '<svg viewBox="0 0 16 16" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2L4 8l6 6"/></svg>',
  starOn: '<svg viewBox="0 0 16 16" width="20" height="20" fill="currentColor"><path d="M8 1l2.2 4.5 5 .7-3.6 3.5.9 5L8 12.4 3.5 14.7l.9-5L.8 6.2l5-.7z"/></svg>',
  starOff: '<svg viewBox="0 0 16 16" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"><path d="M8 1l2.2 4.5 5 .7-3.6 3.5.9 5L8 12.4 3.5 14.7l.9-5L.8 6.2l5-.7z"/></svg>',
  phone: '<svg viewBox="0 0 20 20" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="4" y="2" width="9" height="16" rx="2"/><path d="M7.500 15.500h2M15.500 7.500a4 4 0 010 5M17.500 5.500a7 7 0 010 9"/></svg>',
  minus: '<svg viewBox="0 0 20 20" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="10" cy="10" r="7.500"/><path d="M6.800 10h6.400"/></svg>',
  stop: '<svg viewBox="0 0 20 20" width="21" height="21" fill="currentColor"><rect x="4" y="4" width="12" height="12" rx="2.500"/></svg>',
};
function icon(name) { const s = el('span', { 'aria-hidden': 'true', style: { display: 'grid', placeItems: 'center' } }); s.innerHTML = IC[name]; return s; }
const h2 = text => el('h2', null, text), p = (text, cls) => el('p', { class: cls }, text);
const plate = (...rows) => el('div', { class: 'plate' }, ...rows);
const act = (text, onclick, cls = '') => el('button', { class: `act ${cls}`.trim(), onclick }, text);
const keyed = (key, e) => { e.dataset.key = key; return e; };      // a button whose words change is still the same one for the focus
const askTwice = (key, first, again, fn, cls) => keyed(key, act(asked === key ? again : first, () => twice(key, fn), asked === key ? 'again' : cls));
const line = (name, detail, onclick) => el('button', { class: 'line', onclick }, el('span', null, name), el('span', { class: 'end' }, detail ? el('em', null, detail) : null, el('span', { class: 'go' })));
const field = (name, control) => { control.setAttribute('aria-label', name); return el('label', { class: 'line' }, el('span', null, name), control); };
function toggle(name, on, flip) {
  return el('button', { class: 'line', role: 'switch', 'aria-checked': String(!!on), onclick: () => flip(!on) }, el('span', null, name), el('span', { class: 'switch', 'aria-hidden': 'true' }));
}
function toggleFor(name, id, then) {
  return state[id] ? toggle(name, isOn(id), on => send(id, `turn_${on ? 'on' : 'off'}`, { state: on ? 'ON' : 'OFF' }).then(ok => { if (ok && then) then(on); })) : null;
}
function chips(options, chosen, onSelect, labels = {}, cls = 'chips') {
  return el('div', { class: cls }, ...options.map(o => el('button', { 'aria-pressed': String(o === chosen), onclick: () => onSelect(o) }, labels[o] || o)));
}
function slide(name, now, onChange, { min = 0, max = 100, cls, wide, first, onInput, by } = {}) {
  const out = el('output', null, first || `${now}%`);
  const inp = el('input', { type: 'range', min: String(min), max: String(max), value: String(now), class: cls, 'aria-label': name, 'aria-valuetext': first || `${now} percent`,
    oninput: () => { out.textContent = `${inp.value}%`; inp.setAttribute('aria-valuetext', `${inp.value} percent`); if (onInput) onInput(Number(inp.value)); },
    onchange: () => onChange(Number(inp.value)) });
  if (by) { const [less, more] = steps(inp, by, name); return el('div', { class: 'slide stepped' }, el('span', null, name), out, el('div', null, less, inp, more)); }
  return el('label', { class: wide ? 'slide wide' : 'slide' }, el('span', null, name), inp, out);
}
function slideFor(name, id, more) { return state[id] ? slide(name, Math.round(Number(value(id, 0))), v => setNumber(id, v), more) : null; }
function pick(name, now, options, onChange, labels = {}) {
  return field(name, el('select', { onchange: function () { onChange(this.value); } }, ...options.map(o => el('option', { value: o, selected: o === now }, labels[o] || o))));
}
function askText(name, now, placeholder, max, button, onSend) {
  const inp = el('input', { class: 'field', type: 'text', value: now, placeholder, maxlength: String(max), 'aria-label': name, autocomplete: 'off', enterkeyhint: 'done' });
  return el('form', { class: 'ask', onsubmit: e => { e.preventDefault(); inp.blur(); onSend(inp.value); } }, inp, el('button', { class: 'act' }, button));
}
function swatches(chosen, onPick, own, presets = LIGHT_PRESETS) {
  return el('div', { class: 'swatches' }, ...presets.map(c => el('button', { 'aria-pressed': String(chosen(c)), onclick: () => onPick(c) }, el('i', { style: { background: lightCss(c.mode ? { white: true } : c) } }), c.name)), own);
}
// Plus and minus beside a slider, for one thumb in the dark. A tap is one step, holding goes on, and the Hatch gets the value
// when that is over. Like the slider, they do nothing when a finger only scrolls past.
function steps(slider, by, name) {
  let timer = 0, went = false, sending = 0;
  const drop = () => { clearTimeout(sending); stepsDue.delete(slider); };
  const due = () => { drop(); stepsDue.set(slider, drop); sending = setTimeout(() => { drop(); slider.dispatchEvent(new Event('change', { bubbles: true })); refresh(); }, 400); };
  const stop = () => { clearTimeout(timer); timer = 0; if (went) due(); };
  return [-by, by].map(d => {
    const move = () => { const was = slider.value; slider.value = String(Number(was) + d); if (slider.value !== was) slider.dispatchEvent(new Event('input', { bubbles: true })); };
    const go = () => { went = true; move(); timer = setTimeout(go, 110); };
    const b = el('button', { type: 'button', class: 'step', 'aria-label': `${name} ${d < 0 ? 'down' : 'up'}`, onpointerdown: e => { went = false; clearTimeout(timer); if (!e.button) timer = setTimeout(go, 450); },
      onpointerup: stop, onpointercancel: stop, onpointerleave: stop, oncontextmenu: e => e.preventDefault(), onclick: () => { if (!went) { move(); due(); } went = false; } });
    b.innerHTML = drawing(d < 0 ? '<path d="M6 12h12"/>' : '<path d="M12 6v12M6 12h12"/>');
    return b;
  });
}
function ownColour(on, colour, white, onPick) {
  return el('label', { class: on ? 'on' : null },
    el('i', { style: { background: on ? hex(colour) : 'conic-gradient(#ff4d8c,#b482ff,#64b4ff,#64dcb4,#96ffc8,#ff4d8c)' } }), 'Your own',
    el('input', { type: 'color', 'aria-label': 'Pick your own color', value: white ? '#ff4d8c' : hex(colour),
      onchange: function () { const n = parseInt(this.value.slice(1), 16); onPick({ r: n >> 16, g: n >> 8 & 255, b: n & 255 }); } }));
}
const hex = c => '#' + [c.r, c.g, c.b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('');

// ============================================================
//  SETTINGS
// ============================================================

const signalWord = () => { const v = Number(value('sensor-wifi_signal', NaN)); return isNaN(v) ? '' : v > -60 ? 'Strong' : v > -72 ? 'Good' : v > -80 ? 'Weak' : 'Very weak'; };
const inTheApp = () => { try { return window.webkit.messageHandlers.unhatched; } catch { return null; } };
function settingsScreen() {
  const bed = clockTime(value('time-bedtime')), up = clockTime(value('time-wake_time')), own = loadScenes().filter(s => !isBuiltIn(s.name)).length, face = value('select-display', 'Clock'), app = inTheApp();
  return [plate(
    state['switch-schedule'] ? line('Schedule', isOn('switch-schedule') ? `${bed} to ${up}` : 'Off', () => openScreen('schedule')) : null,
    line('Clock', state['switch-clock_display'] && !isOn('switch-clock_display') ? 'Off' : DISPLAY_LABELS[face] || face, () => openScreen('display')),
    line('Scenes', own ? `${own} of your own` : '', () => openScreen('scenes')),
    line('Music', 'Spotify, memory card', () => openScreen('music')),
    line('Wi-Fi', signalWord(), () => openScreen('wifi')),
    line('Buttons', '', () => openScreen('buttons')),
    line('Updates and restart', updateAvailable() ? 'Update ready' : '', () => openScreen('device')),
    app ? line('App settings', '', () => app.postMessage({ type: 'app-settings' })) : null),
  el('div', { style: { marginTop: '12px' } }, plate(toggle('Full screen after 20 seconds', wantsRest(), on => { if (!keep('unhatched_controls', on ? 'hide' : 'stay')) say(CANNOT_KEEP); keepControls = false; refresh(); }))),
  p(wantsRest() ? 'On this phone, the lamp fills the screen when nobody touches the page for 20 seconds. Tap the lamp or "Controls" to get the controls back.' : 'On this phone, the controls stay until you tap "Full screen" or the lamp.')];
}

// ============================================================
//  LIGHT
// ============================================================

function lightScreen() {
  const l = lampLight(), percent = l.on ? Math.max(1, Math.round(l.level * 100)) : 1, matches = LIGHT_PRESETS.some(isPreset), mine = l.on && !matches;
  const own = ownColour(mine, l.colour, l.white, setColour);
  const effects = (get('light-light').effects || Object.keys(EFFECT_LABELS)).filter(e => EFFECT_LABELS[e]);
  return [
    slide('Brightness', percent, setBrightness, { min: 1, by: 1, cls: 'bright', first: l.on ? '' : 'Off', onInput: v => home.showLight(v / 100, true) }),
    swatches(isPreset, setColour, own),
    timerLine(),
    h2('Effect'),
    chips(effects, l.effect, e => lightOn(`effect=${encodeURIComponent(e)}`, { effect: e }), EFFECT_LABELS),
    l.effect === 'Audio Reactive' ? p('Works while the clock is on. For the sounds in Basics it also picks the color.') : null,
    l.effect === 'Beat' ? p('Works while the clock is on.') : null,
    ...(l.effect === 'Audio Reactive' ? [slideFor('Softness', 'number-reactive_smoothing')] : []),
    ...(l.effect === 'Audio Reactive' || l.effect === 'Beat' ? [slideFor('How much', 'number-reactive_depth')] : []),
    ...(l.effect === 'Beat' ? [slideFor('How often', 'number-beat_sensitivity'),
      state['number-beat_decay'] ? slide('How long', Math.round((Number(value('number-beat_decay', 150)) - 40) / 5.6), v => setNumber('number-beat_decay', Math.round(40 + v * 5.6))) : null] : []),
  ];
}

// ============================================================
//  CLOCK
// ============================================================

function clockScreen() {
  const face = value('select-display', 'Clock'), known = (get('select-display') || {}).option || Object.values(FACES).flat(), has = !!state['switch-clock_display'], text = String(value('text-display_text'));
  const out = [toggleFor('Clock', 'switch-clock_display'), has && !isOn('switch-clock_display') ? null : slideFor('Brightness', 'number-clock_brightness', { min: 1, by: 5 })];
  if (has && !isOn('switch-clock_display')) out.push(p("The clock is off. Pick a face to turn it on. While it is off, light effects hold still and messages don't show."));
  for (const [title, faces] of Object.entries(FACES)) {
    const here = faces.filter(f => known.includes(f) && (f !== 'Custom' || face === 'Custom'));
    if (!here.length) continue;
    out.push(h2(title), chips(here, dark() ? '' : face, pickFace, DISPLAY_LABELS));
    if (!here.includes(face)) continue;
    if (face === 'Ticker') out.push(askText('Moving text', text, 'Text to show', 60, 'Show', v => setText('text-display_text', v)),
      state['number-ticker_speed'] ? slide('Speed', Math.round((1000 - Number(value('number-ticker_speed', 350))) / 9), v => setNumber('number-ticker_speed', 1000 - v * 9)) : null);
    if (face === 'Text') out.push(askText('Still text', text.slice(0, 4), 'Up to 4 letters', 4, 'Show', v => setText('text-display_text', v)));
    if (face === 'Talk' && state['select-face']) out.push(p('Expression', 'strong'), chips((get('select-face').option || []), value('select-face'), f => choose('select-face', f), { Talk: 'Follows the voice' }));
    if (face !== 'Clock') out.push(p('After a restart the Hatch shows the time again.'));
  }
  if (state['text-display_message']) out.push(h2('Show a message once'), askText('Message', '', 'Up to 40 letters', 40, 'Show', v => { if (v.trim()) setText('text-display_message', v); }));
  return out;
}

// ============================================================
//  TIMER
// ============================================================

// It runs on the Hatch, which counts the minutes down in the same number the page sets.
const hasTimer = () => !!state['number-sleep_timer'];
const minutesLeft = () => hasTimer() ? Math.round(Number(value('number-sleep_timer', 0))) || 0 : 0;
const timerLine = () => hasTimer() ? line('Sleep timer', minutesLeft() ? `Off in ${minutesLeft()} min` : 'Off', () => openScreen('timer')) : null;
const TIMES = { 10: '10 min', 20: '20 min', 30: '30 min', 45: '45 min', 60: '1 hour', 90: '1\u00bd hours', 120: '2 hours', 180: '3 hours' };
function timerScreen() {
  const left = minutesLeft(), sound = !!nowPlaying() || !!starting, light = lampLight().on && isOn('switch-sleep_timer_light');
  const what = sound && light ? 'The sound and the light go off' : sound ? 'The sound goes off' : light ? 'The light goes off' : '';
  return [
    p(left ? what ? `${what} in ${left === 1 ? 'a minute' : `${left} minutes`}.` : 'There is nothing to turn off yet. Start a sound within two minutes, or the timer ends.' : what ? `${what} after` : lampLight().on ? 'Start a sound first, or turn on "Turn the light off, too".' : 'Start a sound or the light, then set the timer here.', 'strong'),
    chips(Object.keys(TIMES), '', m => setNumber('number-sleep_timer', m).then(ok => { if (ok) speak(`Off in ${TIMES[m]}.`); }), TIMES),
    left ? el('div', { class: 'acts' }, act('Stop the timer', () => setNumber('number-sleep_timer', 0).then(ok => { if (ok) speak('The timer is off.'); }))) : null,
    el('div', { style: { marginTop: '20px' } }, toggleFor('Turn the light off, too', 'switch-sleep_timer_light')),
    p('The Hatch counts by itself, so you can put the phone away. The timer ends early when everything is off, and when bedtime, a nap or wake-up time starts.'),
  ];
}

// ============================================================
//  SCHEDULE
// ============================================================

// The schedule's lights as the Hatch keeps them: "15 ff4d8c", "30 white", "off 15 ff4d8c" (hatch_evening.h).
const USUAL_LIGHTS = { 'text-bedtime_light': '15 ff4d8c', 'text-wake_light': '30 white' };
const WAKE_COLOURS = [...LIGHT_PRESETS, { name: 'Green', r: 60, g: 255, b: 80 }];      // the "you may get up" light
function keptLight(id) {
  const read = text => /^(off )?(\d{1,3}) (white|[0-9a-f]{6})$/i.exec(String(text)), [, off, percent, c] = read(value(id)) || read(USUAL_LIGHTS[id]), n = parseInt(c, 16);
  return { on: !off, brightness: Math.min(100, Math.max(1, Number(percent))), ...(c === 'white' ? { white: true } : { r: n >> 16, g: n >> 8 & 255, b: n & 255 }) };
}
const keepLight = (id, l) => setText(id, `${l.on ? '' : 'off '}${l.brightness} ${l.white ? 'white' : hex(l).slice(1)}`);
const presetOf = l => WAKE_COLOURS.find(c => c.mode ? l.white : !l.white && sameColour(c, l));
const softly = l => l.brightness <= 20 ? 'dim ' : l.brightness <= 40 ? 'soft ' : '';
const shade = l => { const c = presetOf(l); return c && (c.mode ? 'white' : c.name.replace('Bedtime ', '').toLowerCase()); };
const bedLight = () => keptLight('text-bedtime_light'), wakeLight = () => ({ ...keptLight('text-wake_light'), on: isOn('switch-morning_light') });
const planned = () => front() === 'bedLight' ? bedLight() : front() === 'wakeLight' ? wakeLight() : null;      // the lamp on the page shows the light that is being chosen
const bedWords = l => !l.on ? 'the light goes off' : shade(l) ? `the light turns ${softly(l)}${shade(l)}` : 'the light turns the color you chose';
const wakeWords = l => !l.on ? 'the light goes off' : shade(l) ? `a ${softly(l)}${shade(l)} light comes up` : 'a light in the color you chose comes up';
const lightDetail = l => l.on ? `${(presetOf(l) || { name: 'Your own' }).name}, ${l.brightness}%` : 'No light';

let endShow = null;      // ends what "Show it for a moment" shows
async function showForAMoment(l) {      // on the real lamp, then back to what was there, unless somebody changes the light meanwhile
  if (endShow) { endShow(); return; }
  const before = whatIsOn().light, [id, action, patches] = lightStep(l, 1);
  let end;
  const ends = new Promise(r => { endShow = end = () => r(); });
  const ok = await send(id, action, null, patches);
  // A phone that is locked or a page that is closed takes it back at once: later it may not get to it, and the light would stay.
  const left = () => { if (document.visibilityState === 'hidden') end(); };
  // No answer is not "not arrived": the light may be on all the same, so it goes back in any case.
  setTimeout(end, 6000); document.addEventListener('visibilitychange', left); addEventListener('pagehide', end); left(); await ends;
  document.removeEventListener('visibilitychange', left); removeEventListener('pagehide', end);
  endShow = null;
  const now = lampLight();
  if (now.on && Math.abs(now.level * 100 - l.brightness) <= 3 && (l.white ? now.white : !now.white && sameColour(l, now.colour))) { const back = lightStep(before, 1); send(back[0], back[1], null, back[2], { keepalive: true }); }
  refresh();
}
function scheduleLightScreen(id) {
  const wake = id === 'text-wake_light', now = () => wake ? wakeLight() : bedLight(), l = now();
  // Always added to what is chosen by then: the brightness of plus and minus follows a moment later than a color tapped after it.
  const set = more => { const n = now(); keepLight(id, { ...n, on: wake || n.on, ...more }); };
  const pick = c => set(c.mode ? { white: true } : { white: false, r: c.r, g: c.g, b: c.b });
  return [
    wake ? toggleFor('Light at wake-up', 'switch-morning_light') : toggle('Light at bedtime', l.on, on => set({ on })),
    ...(l.on ? [
      slide('Brightness', l.brightness, v => set({ brightness: v }), { min: 1, by: 1, onInput: v => home.showLight(v / 100, true) }),
      swatches(c => presetOf(l) === c, pick, ownColour(!presetOf(l), l.white ? WARM_WHITE : l, l.white, pick), wake ? WAKE_COLOURS : LIGHT_PRESETS),
      el('div', { class: 'acts' }, endShow || !dark() || l.brightness <= 20 ? keyed('show', act(endShow ? 'Stop showing it' : 'Show it for a moment', () => showForAMoment(l))) : askTwice('show', 'Show it for a moment', 'Tap again, it is bright', () => showForAMoment(l))),
    ] : []),
    p(wake ? l.on ? 'It comes up over a minute and stays on until you turn it off.' : 'At wake-up time the light goes off.' : l.on ? 'It comes on at bedtime and stays on through the night.' : 'At bedtime the light goes off, and the room stays dark.'),
  ];
}

// Slide through the day and see what the Hatch will do. Only a picture: it changes nothing.
let lookAt = null;
function dayPicture() {
  const bed = minutesOf('time-bedtime'), up = minutesOf('time-wake_time');
  if (bed === null || up === null) return [];
  const on = isOn('switch-schedule'), dusk = bedLight(), dawn = wakeLight(), glow = lightCss(dusk), night = shelf && listNamed(shelf.bedtime), own = value('select-bedtime_sound') || 'the sound', sound = night ? listName(night) : own, all = night ? `${sound}, then ${own},` : sound, vol = value('number-bedtime_volume');
  const say = m => clockTime(`${Math.floor(m / 60)}:${m % 60}`);
  const picture = el('div', { class: 'day' }), words = el('p', { class: 'words' });
  function draw(t) {
    const asleep = on && (bed > up ? t >= bed || t < up : t >= bed && t < up);
    const phase = t < 330 || t >= 1230 ? 3 : t < 420 ? 0 : t < 1020 ? 1 : t < 1140 ? 0 : 2;
    const [sky, far, near] = [['#7fa3c9', '#6f9682', '#4b7a62'], ['#6fb0da', '#74ab88', '#488a67'], ['#46508f', '#3f5a7a', '#2c4460'], ['#1a2350', '#22365a', '#182844']][phase];
    const arc = q => q < 0 || q > 1 ? [195, 900] : [30 + 330 * q, 190 - 130 * Math.sin(Math.PI * q)];
    const sun = arc((t - 330) / 810), moon = arc(((t - 1170 + 1440) % 1440) / 720);
    picture.innerHTML = `<svg viewBox="0 0 390 250" preserveAspectRatio="xMidYMax slice" role="img" aria-label="The Hatch at ${say(t)}"><defs><radialGradient id="d-halo"><stop offset="0" stop-color="${glow}"/><stop offset=".45" stop-color="${glow}" stop-opacity=".6"/><stop offset="1" stop-color="${glow}" stop-opacity="0"/></radialGradient></defs>
      <rect class="sky" width="390" height="250" fill="${sky}"/>${phase > 1 ? '<g fill="#fff" opacity=".7"><circle cx="48" cy="46" r="1.8"/><circle cx="96" cy="90" r="1.4"/><circle cx="150" cy="32" r="1.6"/><circle cx="262" cy="52" r="1.8"/><circle cx="318" cy="98" r="1.4"/><circle cx="352" cy="36" r="1.8"/></g>' : ''}
      <circle cx="${sun[0]}" cy="${sun[1]}" r="20" fill="#ffe9a8"/><circle cx="${moon[0]}" cy="${moon[1]}" r="16" fill="#f4f1ff"/>
      <path class="sky" d="M0 178C70 142 132 150 196 172S330 200 390 162V250H0Z" fill="${far}"/><path class="sky" d="M0 216C80 194 150 200 210 206S330 216 390 198V250H0Z" fill="${near}"/>
      ${asleep && dusk.on ? '<ellipse cx="195" cy="150" rx="150" ry="130" fill="url(#d-halo)" opacity=".75"/>' : ''}
      <g transform="translate(155 86) scale(.333)"><path d="${BASE_SHAPE}" fill="#e6e2e4"/><path d="${SHADE}" fill="${asleep && dusk.on ? `color-mix(in srgb, ${glow} 80%, #c9c6d2)` : phase > 1 ? '#c9c6d2' : '#fffdfa'}"/>
      ${asleep ? '' : `<g transform="translate(120 369.5) scale(1.02)" fill="none" stroke="#7b7682" stroke-width="4.500" stroke-linecap="round">${clockDigits(say(t).replace(/[^\d:]/g, ''))}</g>`}</g></svg>`;
    const what = !on ? 'The schedule is off: nothing starts or stops by itself.'
      : t >= bed && t < bed + 10 ? `Bedtime: ${bedWords(dusk)}, the clock goes dark and ${sound} starts${vol === '' ? '' : ` at ${Math.round(Number(vol))}%`}.`
      : t >= up && t < up + 10 ? dawn.on ? `Good morning: the sound goes off, ${wakeWords(dawn)} and the clock comes back.` : 'Good morning: the sound and the light go off and the clock comes back.'
      : asleep ? `${!dusk.on ? 'No light, only' : shade(dusk) ? `${(softly(dusk) + shade(dusk)).replace(/^./, c => c.toUpperCase())} light and` : 'Light in your color and'} ${all} until ${say(up)}, unless you change something.` : `Nothing happens by itself until ${say(bed)}.`;
    words.replaceChildren(el('b', { style: { fontWeight: '600' } }, `${say(t)}. `), what);
    return `${say(t)}. ${what}`;
  }
  const at = lookAt === null ? minutesNow() - minutesNow() % 5 : lookAt, spoken = draw(at);
  return [picture, words, el('input', { type: 'range', min: '0', max: '1435', step: '5', value: String(at), 'aria-label': 'Slide through the day', 'aria-valuetext': spoken,
    oninput: function () { lookAt = Number(this.value); this.setAttribute('aria-valuetext', draw(lookAt)); } }),
    lookAt === null ? p('Slide to look ahead. This changes nothing.') : null];
}
// It runs only at its exact minute, so a bedtime that has passed starts tomorrow.
function tellSchedule(turnedOn) {
  const bed = minutesOf('time-bedtime'), up = minutesOf('time-wake_time'), t = minutesNow(), at = clockTime(value('time-bedtime'));
  if (bed > up && t < up) say(`The next bedtime is at ${at}. For the rest of this night, go back to the lamp and tap Bedtime under Scenes.`);
  else if (t >= bed && (bed > up || t < up)) say(`It's past ${at}, so this starts tomorrow. For tonight, go back to the lamp and tap Bedtime under Scenes.`);
  else if (turnedOn) say(`The schedule is on now: ${at} to ${clockTime(value('time-wake_time'))}, every day.`);
}
// An iPhone's wheels report every stop on the way, and the field stays in use as long as they are open. So the Hatch gets
// a time that stands for a moment, the picture follows at once, and the page says what it means when the field is left.
function timeField(name, id, moved) {
  if (!state[id]) return null;
  let timer = null, turnedOn = null;
  const tell = () => { if (turnedOn === null || document.activeElement === inp) return; tellSchedule(turnedOn); turnedOn = null; };
  const now = () => String(value(id)).slice(0, 5);
  const inp = el('input', { type: 'time', value: now(), required: true, onchange: () => { clearTimeout(timer); timer = setTimeout(set, 600); }, onblur: () => { if (timer) { clearTimeout(timer); set(); } else setTimeout(tell, 0); } });
  const set = () => {
    timer = null;
    const v = inp.value.slice(0, 5);
    if (!/^\d\d:\d\d$/.test(v) || v === now()) { tell(); return; }
    send(id, `set?value=${v}:00`, { value: `${v}:00` }).then(async ok => {
      if (ok && moved) turnedOn = await moved() || turnedOn;
      const top = (inp.closest('.day-plan') || {}).firstElementChild;
      if (document.activeElement === inp && top) { top.replaceWith(scheduleTop()); shown = ''; }
      tell();
    });
  };
  return field(name, inp);
}
async function bedtimeMoved() {      // a time that does nothing would look lost, so this turns the schedule on; true if it did
  const off = !!state['switch-schedule'] && !isOn('switch-schedule');
  return off && !await send('switch-schedule', 'turn_on', { state: 'ON' }) ? null : off;
}
function scheduleTop() {
  return el('div', { class: 'day-top' },
    toggleFor('Run this schedule every day', 'switch-schedule', on => { if (on) tellSchedule(false); }),
    zoneQuestion() ? el('button', { class: 'line zone', onclick: useThisZone }, el('span', null,
      zoneQuestion() === 'other' ? 'This phone is in another time zone' : zoneWish(),
      el('em', { style: { display: 'block', textAlign: 'left' } }, zoneQuestion() === 'other' ? 'Traveling? Leave it. Did the Hatch move? Tap to set its clock.' : ZONE_WHY))) : null,
    ...dayPicture());
}
function scheduleScreen() {
  const sounds = (get('select-bedtime_sound') || {}).option, night = shelf && listNamed(shelf.bedtime);
  return [
    el('div', { class: 'day-plan' },
      scheduleTop(),
      plate(timeField('Bedtime', 'time-bedtime', bedtimeMoved), timeField('Wake-up time', 'time-wake_time'), state['text-bedtime_light'] ? line('Light at bedtime', lightDetail(bedLight()), () => openScreen('bedLight')) : null,
        state['text-wake_light'] ? line('Light at wake-up', lightDetail(wakeLight()), () => openScreen('wakeLight')) : toggleFor('Soft light at wake-up', 'switch-morning_light'),
        sounds ? pickSound('Bedtime sound', night ? `list:${night.id}` : value('select-bedtime_sound'), sounds, v => {
          if (v.startsWith('list:')) shelfSay('bedtime', { id: v.slice(5), minutes: shelf.minutes });
          else { if (night) shelfSay('bedtime', { id: '', minutes: shelf.minutes }); choose('select-bedtime_sound', v); }
        }) : null,
        night ? pick('It plays for', String(shelf.minutes), [...new Set(['15', '30', '45', '60', '90', '0', String(shelf.minutes)])], v => shelfSay('bedtime', { id: night.id, minutes: v }), Object.fromEntries([['0', 'The whole playlist'], ...[15, 30, 45, 60, 90, shelf.minutes].filter(Boolean).map(m => [String(m), `${m} minutes`])])) : null,
        night && sounds ? pick('Then', value('select-bedtime_sound'), sounds, v => choose('select-bedtime_sound', v)) : null,
        slideFor('Bedtime volume', 'number-bedtime_volume', { min: 1, by: 2 }))),
    p((night ? `At bedtime ${bedWords(bedLight())}, the clock goes dark and ${listName(night)} plays${shelf.minutes ? ` for ${shelf.minutes} minutes` : ''}. ${shelf.minutes ? 'The story or song that is on may finish, then your sound takes over.' : 'When it is over, your sound takes over.'} If Spotify can't be reached, your sound starts instead. At wake-up time `
      : `At bedtime ${bedWords(bedLight())}, the clock goes dark and your sound starts. At wake-up time `) +
      (isOn('switch-morning_light') ? `your sound goes off, ${wakeWords(wakeLight())} over a minute` + ' and the clock comes back. The light stays on until you turn it off.' : 'the light and your sound go off and the clock comes back.') +
      (state['number-bedtime_volume'] ? '' : ' It plays at the volume the Hatch is set to then.')),
    ...(state['switch-story_light'] ? [el('div', { style: { marginTop: '20px' } }, toggleFor('Story light', 'switch-story_light')),
      p('While a story from the memory card plays, the light gently follows the voice. The light has to be on, and it never gets brighter than you set it.'),
      slideFor('How much', 'number-story_light_depth', { max: 60 })] : []),
  ];
}

// ============================================================
//  PLAYLISTS
// ============================================================

// Spotify playlists the Hatch starts by itself, without the Spotify app. The Hatch keeps the list, so every phone shows the same.
let shelf = null;                 // what the Hatch said: { login, state, now, bedtime, minutes, max, lists }; false: firmware without it
let account = null;               // all playlists of the account: { known, lists }
let starting = null;              // the list that was tapped, until it plays or fails: { id, name, at }
let shelfTimer = null, coversAsked = {};
const lists = () => (shelf && shelf.lists) || [];
const listNamed = id => lists().find(l => l.id === id);
// "Hatch: Bedtime Stories" shows by itself because of its first word, which says nothing here.
const listName = l => l.name.replace(/^hatch\s*[:\-]?\s*/i, '').trim() || l.name;
const appName = () => spotifyName || deviceName || 'the Hatch';

function readShelf() {
  clearTimeout(shelfTimer);
  if (shelf === false || !known() || !state['text_sensor-spotify_connect']) return Promise.resolve();
  return ask('playlists').then(r => r.json()).then(shelfSays).catch(x => { if (x.message === '404') { shelf = false; refresh(); } });
}
function shelfSays(d) {
  const had = JSON.stringify(shelf);
  shelf = d;
  if (starting) {
    const over = why => { say(why, 9000); starting = null; };
    if (d.now === starting.id && !d.state) starting = null;
    else if (d.state === 'no-login') over(`The Hatch isn't signed in to Spotify yet. Open the Spotify app, play anything, tap the speaker icon and pick "${appName()}". After that, playlists start from here.`);
    else if (d.state === 'no-answer' || Date.now() - starting.at > 90000) over("Spotify isn't answering the Hatch. Try again, or pick one of the Hatch's own sounds.");
    else if (d.state === 'empty') over(`Spotify won't let the Hatch play ${starting.name}. It may be deleted, or private in another account.`);
  }
  if (starting) shelfTimer = setTimeout(readShelf, 1500);
  if (JSON.stringify(d) !== had || !starting) refresh();
}
async function shelfDo(what, args = {}) {      // '' when it arrived, else what to tell the user
  try {
    const r = await ask('playlists', { method: 'POST', headers: { 'X-Hatch': '1', 'Content-Type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ do: what, ...args }).toString() });
    shelfSays(await r.json());
    return '';
  } catch (x) {
    return x.message === '409' ? `The Hatch has room for ${shelf.max} playlists. Remove one first.` : x.message === NO_ANSWER ? "The Hatch isn't answering. Try again in a moment." : "The Hatch didn't get that. Try again.";
  }
}
async function playList(id, name) {
  if (value('text_sensor-spotify_connect') === 'starting') { say('The Hatch has just started. Playlists work about a minute and a half after it was plugged in.'); return 'starting'; }
  const mine = ++choice;
  starting = { id, name, at: Date.now() };
  speak(`Starting ${name}. This can take half a minute.`);
  refresh();
  const quiet = await hush();
  if (mine !== choice) return '';
  if (!quiet) { starting = null; refresh(); return 'volume'; }
  const why = await shelfDo('play', { id });
  if (why) { starting = null; if (online !== false) say(why); refresh(); }
  return why;
}
const shelfSay = async (what, args) => { const why = await shelfDo(what, args); if (why) say(why); return !why; };

// "https://open.spotify.com/playlist/<id>?si=...", with a language in it or not, or "spotify:playlist:<id>"
const listId = text => (String(text).match(/playlist[/:]([0-9A-Za-z]{22})(?![0-9A-Za-z])/) || [])[1];
const coverIn = url => (String(url || '').match(/\/(?:image|\d+)\/([0-9a-f]{40})/) || [])[1] || '';
// Spotify tells anybody the name and the cover of a public playlist. The phone asks, not the Hatch.
const lookUp = id => fetch(`https://open.spotify.com/oembed?url=${encodeURIComponent(`https://open.spotify.com/playlist/${id}`)}`).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); });
async function addByLink(text) {
  const id = listId(text);
  if (!id) { say(/spotify/.test(text) ? "That isn't a link to a playlist. In the Spotify app, open the playlist, tap the three dots, then Share and Copy link." : 'Paste the link of a Spotify playlist.', 9000); return; }
  if (listNamed(id)) { say(`${listName(listNamed(id))} is here already.`); return; }
  let name = 'Playlist', image = '';
  const mine = account && account.lists.find(l => l.id === id);
  if (mine) ({ name, image } = mine);
  else try { const d = await lookUp(id); name = d.title || name; image = coverIn(d.thumbnail_url); } catch { /* private, or the phone is not online: the Hatch knows it when it is signed in */ }
  if (await shelfSay('add', { id, name, image })) say(`${name} is on the Hatch now.`);
}
function cover(l) {
  const note = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 17.500V6l9-2v11.500"/><circle cx="6.700" cy="17.500" r="2.300"/><circle cx="15.700" cy="15.500" r="2.300"/></svg>';
  let turn = 0;
  for (const c of l.id) turn = (turn * 31 + c.charCodeAt(0)) % 360;
  const box = el('span', { class: 'cover', 'aria-hidden': 'true', style: { background: `linear-gradient(145deg, hsl(${turn} 38% 46%), hsl(${(turn + 50) % 360} 42% 24%))` } });
  box.innerHTML = note;
  const image = l.image || coversAsked[l.id];
  if (image) box.append(el('img', { src: `https://i.scdn.co/image/${image}`, alt: '', loading: 'lazy', onerror: function () { this.remove(); } }));
  else if (coversAsked[l.id] === undefined) {      // lists without a cover of their own show the first album's
    coversAsked[l.id] = '';
    lookUp(l.id).then(d => { if ((coversAsked[l.id] = coverIn(d.thumbnail_url))) { shown = ''; refresh(); } }, () => {});
  }
  return box;
}
const storyName = np => np.kind === 'spotify' && lists().some(listOn) ? np.text.replace(/ - (?:(?! - ).)*$/, '') : np.text;      // of a playlist: the story, without who tells it
const listOn = l => !!shelf && shelf.now === l.id && (nowPlaying() || {}).kind === 'spotify';
function listRow(l, more) {
  const on = listOn(l), busy = !!starting && starting.id === l.id;
  return el('div', { class: on ? 'row list on' : 'row list' }, el('button', { 'aria-pressed': String(on), 'aria-busy': String(busy), onclick: () => { stopPreview(); playList(l.id, listName(l)); } }, cover(l), el('span', { class: 'name' }, listName(l), busy ? el('em', null, 'Starting...') : null)), more);
}
function playlistsScreen() {
  askSpotifyName();
  const all = lists(), now = all.find(listOn), left = l => el('button', { 'data-key': `off ${l.id}`, 'aria-label': asked === `off ${l.id}` ? `Tap again to remove ${listName(l)}` : `Remove ${listName(l)}`, onclick: () => twice(`off ${l.id}`, () => shelfSay('remove', { id: l.id })) }, asked === `off ${l.id}` ? el('em', null, 'Tap again') : icon('minus'));
  const signedIn = shelf && shelf.login, link = el('input', { class: 'field', type: 'url', value: '', placeholder: 'Playlist link', maxlength: '300', 'aria-label': 'Playlist link', autocomplete: 'off', enterkeyhint: 'done' });
  return [
    ...(signedIn ? [] : [h2('Sign the Hatch in to Spotify'), p(`Turn the volume down first. On this Wi-Fi, open the Spotify app, play anything, tap the speaker icon and pick "${appName()}". You do this once. After that, playlists start from this page, even after a power cut. You need Spotify Premium.`)]),
    all.length ? el('div', null, ...all.map(l => listRow(l, l.auto ? null : left(l)))) : signedIn ? p('No playlists yet. Add one, and it plays from here like the other sounds.') : null,
    now ? el('div', { class: 'acts' }, act('Previous', () => shelfSay('back')), act('Next', () => shelfSay('next'))) : null,
    h2('Add a playlist'),
    el('form', { class: 'ask', onsubmit: e => { e.preventDefault(); const text = link.value; link.value = ''; link.blur(); addByLink(text); } }, link, el('button', { class: 'act' }, 'Add')),
    p('In the Spotify app, open the playlist, tap the three dots, then Share and Copy link.'),
    signedIn ? line('Choose from your Spotify', '', () => { account = null; openScreen('account'); }) : null,
    signedIn ? p('Playlists whose name starts with "Hatch" are added for you, for example "Hatch: Bedtime Stories". Made or renamed one? Open "Choose from your Spotify" once, and this list follows.') : null,
    signedIn ? el('div', { class: 'acts', style: { marginTop: '24px' } }, askTwice('forget', 'Sign the Hatch out of Spotify', 'Tap again to sign out', () => shelfSay('forget'))) : null,
  ];
}
let accountSearch = '', accountTimer = null;
function readAccount(tries = 0) {      // the Hatch signs in first when it has to, which takes some seconds
  clearTimeout(accountTimer);
  if (front() !== 'account') return;
  (tries ? Promise.resolve('') : shelfDo('refresh')).then(() => ask('playlists?all=1')).then(r => r.json()).then(d => {
    account = { ...d, late: tries > 14 };
    refresh();
    if (tries < 15 && !(d.known && tries > 3)) accountTimer = setTimeout(() => readAccount(tries + 1), 2000);
  }, () => { account = { known: false, lists: [], late: true }; refresh(); });
}
function accountScreen() {
  if (!account || !account.known) {
    if (!account) { account = { known: false, lists: [] }; setTimeout(readAccount, 0); }
    return account.late ? [p("Spotify didn't tell the Hatch your playlists. Add one by its link instead."), el('div', { class: 'acts' }, act('Try again', () => { account = null; refresh(); }))] : [p('Asking Spotify for your playlists...')];
  }
  const rows = () => {
    const wanted = accountSearch.trim().toLowerCase(), hits = account.lists.filter(l => l.name.toLowerCase().includes(wanted));
    return hits.length ? hits.map(l => {
      const have = listNamed(l.id);
      return el('div', { class: 'row list' }, el('button', { role: 'switch', 'aria-checked': String(!!have), disabled: !!(have && have.auto), onclick: () => shelfSay(have ? 'remove' : 'add', { id: l.id, name: l.name, image: l.image }) }, cover(have || l), el('span', { class: 'name' }, l.name, have && have.auto ? el('em', null, 'Here because of its name') : null), el('span', { class: 'switch', 'aria-hidden': 'true' })));
    }) : [p(wanted ? 'No playlist with that name.' : 'There are no playlists in your Spotify.')];
  };
  const found = el('div', null, ...rows());
  return [el('input', { class: 'find', type: 'search', value: accountSearch, placeholder: 'Search your playlists', 'aria-label': 'Search your playlists', autocomplete: 'off', enterkeyhint: 'search', oninput: function () { accountSearch = this.value; found.replaceChildren(...rows()); } }), found];
}
// A choice of sound that may also be a playlist: value 'list:<id>'
function pickSound(name, now, sounds, onChange) {
  const labels = {};
  for (const l of lists()) labels[`list:${l.id}`] = `Playlist: ${listName(l)}`;
  if (now && now.startsWith('list:') && !labels[now]) labels[now] = 'A playlist that is gone';
  const first = sounds.filter(s => s === LEAVE || s === 'Off'), rest = sounds.filter(s => !first.includes(s));
  return pick(name, now, [...first, ...Object.keys(labels), ...rest], onChange, labels);
}

// ============================================================
//  SOUNDS
// ============================================================

let soundSearch = '', soundGroup = '', soundRecent = null, tryHere = false;
let previewTimer = null, previewingSound = null, previewAudio = null;
const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
function stopPreview() {
  clearTimeout(previewTimer);
  if (previewAudio) { previewAudio.pause(); previewAudio.removeAttribute('src'); previewAudio.load(); }      // load() ends the download, too
  previewAudio = null; previewingSound = null;
}
// Plays eight seconds on the phone, not on the Hatch. A phone lets a page play only what starts right in the tap, so the
// player starts with silence and gets the sound as soon as the Hatch has said where it is.
function previewSound(name) {
  const again = previewingSound === name;
  stopPreview(); refresh();
  if (again) return;
  previewingSound = name;
  const audio = previewAudio = new Audio(SILENCE);
  audio.play().catch(() => {});
  const failed = () => { if (previewAudio !== audio) return; stopPreview(); refresh(); say("This one can't play on your phone. Tap its name to hear it on the Hatch."); };
  ask(`sound-path?name=${encodeURIComponent(name)}`).then(r => r.json()).then(d => {
    if (previewAudio !== audio) return;
    if (!d.path) { failed(); return; }
    audio.src = `${BASE}/card-file?path=${encodeURIComponent(d.path)}`;
    audio.volume = 0.4;
    audio.play().catch(failed);
    previewTimer = setTimeout(failed, 20000);      // it has not begun by then
    audio.onplaying = () => { audio.onplaying = null; if (previewAudio !== audio) return; clearTimeout(previewTimer); previewTimer = setTimeout(() => { if (previewAudio === audio) { stopPreview(); refresh(); } }, 8000); };
  }).catch(failed);
}
function soundsScreen() {
  const cur = value('select-sound', 'Off'), options = (get('select-sound') || {}).option || [], only = names => names.filter(n => options.includes(n));
  const groups = {}, favs = only(loadFavSounds()), recent = only(soundRecent = soundRecent || loadRecentSounds());      // in the order they had when the screen was opened
  if (favs.length) groups.Favorites = favs;
  if (lists().length) groups.Playlists = lists();
  if (recent.length > 1) groups['Recently played'] = recent;
  for (const [title, names] of Object.entries(SOUND_CATEGORIES)) if (only(names).length) groups[title] = only(names);
  if (!groups[soundGroup]) soundGroup = lists().some(listOn) ? 'Playlists' : groups.Favorites ? 'Favorites' : Object.keys(SOUND_CATEGORIES).find(g => (groups[g] || []).includes(cur)) || (groups.Basics ? 'Basics' : Object.keys(groups)[0] || '');
  const canTry = n => !!state['button-stop_sound'] || !SOUND_CATEGORIES.Basics.includes(n);      // older firmware does not know where the twelve are

  function row(name) {
    const on = name === cur, fav = loadFavSounds().includes(name), here = previewingSound === name;
    const star = el('button', { 'aria-label': fav ? `Remove ${name} from favorites` : `Add ${name} to favorites`, onclick: () => { toggleFav(name); refresh(); } }, icon(fav ? 'starOn' : 'starOff'));
    const phone = tryHere && canTry(name) ? el('button', { 'aria-label': here ? `Stop ${name} on this phone` : `Listen to ${name} on this phone`, onclick: () => previewSound(name) }, icon(here ? 'stop' : 'phone')) : null;
    return el('div', { class: on ? 'row on' : 'row' }, el('button', { 'aria-pressed': String(on), onclick: () => { stopPreview(); play(name); } }, name), phone, star);
  }
  function list() {
    const wanted = soundSearch.trim().toLowerCase();
    if (!wanted) return [chips(Object.keys(groups), soundGroup, g => { soundGroup = g; refresh(); }, {}, 'chips one'), el('div', null, ...(groups[soundGroup] || []).map(x => soundGroup === 'Playlists' ? listRow(x) : row(x)), soundGroup === 'Playlists' ? line('Add or remove playlists', '', () => openScreen('playlists')) : null)];
    const hits = [...lists().filter(l => l.name.toLowerCase().includes(wanted)).map(l => listRow(l)), ...options.filter(n => n !== 'Off' && n.toLowerCase().includes(wanted)).map(row)];
    return hits.length ? hits : [p('No sound with that name.')];
  }
  const found = el('div', null, ...list());
  return [
    slideFor('Volume', 'number-volume', { by: 2 }),
    timerLine(),
    shelf ? lists().length ? null : line('Playlists', 'Add one', () => openScreen('playlists')) : state['text_sensor-spotify_connect'] ? line('Music from Spotify', '', () => openScreen('music')) : null,
    el('input', { class: 'find', type: 'search', value: soundSearch, placeholder: 'Search sounds', 'aria-label': 'Search sounds', autocomplete: 'off', enterkeyhint: 'search',
      oninput: function () { soundSearch = this.value; found.replaceChildren(...list()); } }),      // typing redraws the list only, so the keyboard stays
    found,
    el('div', { style: { marginTop: '20px' } }, toggle('Try sounds on this phone', tryHere, on => { tryHere = on; if (!on) stopPreview(); refresh(); })),
    tryHere ? p("Tap the phone icon. It plays for a few seconds, so check your phone's volume.") : null,
  ];
}

// ============================================================
//  SCENES
// ============================================================

let editing = null;      // { scene, from: the name of the saved or built-in scene it came from, saved, title }
function editScene(s) {
  const saved = loadScenes().some(x => x.name === s.name);
  editing = { scene: { ...JSON.parse(JSON.stringify({ ...s, schedule: undefined })), light: s.light ? fullLight(s.light) : null }, from: s.name, saved, title: 'Edit scene' };
  openScreen('sceneEdit');
}
function newScene() {
  const names = allScenes().map(s => s.name);
  let name = 'My scene';
  for (let i = 2; names.includes(name); i++) name = `My scene ${i}`;
  editing = { scene: { name, ...whatIsOn() }, from: '', saved: false, title: 'New scene' };
  openScreen('sceneEdit');
}
function scenesScreen() {
  const row = s => el('button', { class: 'line scene', onclick: () => editScene(s) }, sceneDot(s), el('span', null, el('b', null, s.name), el('small', null, sceneLine(s))), el('span', { class: 'go' }));
  const all = allScenes(), own = all.filter(s => !isBuiltIn(s.name));
  return [
    p("Tap a scene to edit it. Changes stay on this phone, in the browser or app you're using now."),
    plate(...all.filter(s => isBuiltIn(s.name)).map(row)),
    ...(own.length ? [h2('Your scenes'), plate(...own.map(row))] : []),
    el('div', { class: 'acts' }, act("Save what's on now as a scene", newScene)),
  ];
}
const LEAVE = 'Leave as it is';
function sceneEditScreen() {
  const { scene: sc, from, saved } = editing, light = sc.light || fullLight(null, { on: false });
  const setLight = more => { sc.light = fullLight(sc.light, more); refresh(); };
  const clock = sc.clockDisplay === undefined ? LEAVE : sc.clockDisplay ? 'On' : 'Off';
  const faces = Object.values(FACES).flat().filter(f => f !== 'Custom' || sc.display === 'Custom');
  function save() {
    const name = sc.name.trim(), own = loadScenes(), taken = name !== from && allScenes().some(s => s.name === name);
    if (!name) { say('Give the scene a name first.'); return; }
    const write = () => {
      const entry = JSON.parse(JSON.stringify({ ...sc, name })), at = own.findIndex(s => s.name === (saved ? from : name));
      const rest = own.filter((s, i) => i === at || s.name !== name);
      const place = rest.findIndex(s => s === own[at]);
      if (place >= 0) rest[place] = entry; else rest.push(entry);
      if (saveScenes(rest)) closeScreen(); else say(CANNOT_KEEP);
    };
    if (taken) twice(`replace ${name}`, write); else write();
  }
  const tryIt = () => applyScene({ ...sc, name: sc.name.trim() || 'this scene' });
  const name = el('input', { class: 'field', type: 'text', value: sc.name, maxlength: '30', 'aria-label': 'Name of the scene', autocomplete: 'off', oninput: function () { sc.name = this.value; } });
  const changed = saved && isBuiltIn(from), remove = () => { saveScenes(loadScenes().filter(s => s.name !== from)); if (activeScene && activeScene.name === from) activeScene = null; closeScreen(); };
  return [
    h2('Name'), name,
    h2('Light'), chips([LEAVE, 'On', 'Off'], sc.light ? light.on ? 'On' : 'Off' : LEAVE, v => { if (v === LEAVE) { sc.light = null; refresh(); } else setLight({ on: v === 'On' }); }),
    light.on ? el('div', { style: { marginTop: '8px' } }, plate(slide('Brightness', light.brightness, v => setLight({ brightness: v }), { min: 1, by: 1 }))) : null,
    light.on ? el('div', { style: { marginTop: '8px' } }, swatches(c => c.mode ? !!light.white : !light.white && sameColour(c, light), c => setLight(c.mode ? { white: true } : { white: false, r: c.r, g: c.g, b: c.b }))) : null,
    h2('Sound'), plate(pickSound('Sound', sc.list ? `list:${sc.list.id}` : sc.sound || LEAVE, [LEAVE, ...((get('select-sound') || {}).option || ['Off'])], v => {
        delete sc.list; delete sc.sound;
        if (v.startsWith('list:')) sc.list = { id: v.slice(5), name: listName(listNamed(v.slice(5)) || { name: 'Playlist' }) }; else if (v !== LEAVE) sc.sound = v;
        if (v === LEAVE) delete sc.volume; else if (v !== 'Off' && sc.volume === undefined) sc.volume = 25;
        refresh();
      }),
      sc.list || sc.sound && sc.sound !== 'Off' ? slide('Volume', sc.volume === undefined ? 25 : sc.volume, v => { sc.volume = v; refresh(); }, { by: 2 }) : null),
    h2('Clock'), chips([LEAVE, 'On', 'Off'], clock, v => { if (v === LEAVE) delete sc.clockDisplay; else sc.clockDisplay = v === 'On'; if (v !== 'On') delete sc.display; refresh(); }),
    clock === 'On' ? el('div', { style: { marginTop: '8px' } }, plate(pick('Clock face', sc.display || LEAVE, [LEAVE, ...faces], v => { if (v === LEAVE) delete sc.display; else sc.display = v; refresh(); }, DISPLAY_LABELS))) : null,
    el('div', { class: 'acts' }, keyed('save', act(asked === `replace ${sc.name.trim()}` ? `Tap again to replace ${sc.name.trim()}` : 'Save', save, 'main')), rouses(sc) ? askTwice('try', 'Try it', 'Tap again, it is bright', tryIt) : keyed('try', act('Try it', tryIt))),
    p('"Try it" runs the scene on the Hatch now.'),
    saved ? el('div', { class: 'acts', style: { marginTop: '24px' } }, changed ? askTwice('undo', 'Bring back the original', 'Tap again to bring it back', remove) : askTwice('delete', 'Delete scene', 'Tap again to delete', remove)) : null,
  ];
}

// ============================================================
//  SPOTIFY AND THE MEMORY CARD
// ============================================================

// The name in the app's device list is the receiver's own (`spotify_name`), not always the Hatch's: ask it.
let spotifyName = null;
function askSpotifyName() {
  if (spotifyName !== null) return;
  spotifyName = '';
  ask('spotify_info?action=getInfo').then(r => r.json()).then(d => { spotifyName = d.remoteName || ''; refresh(); }, () => { spotifyName = null; });
}
function spotifyPart() {
  askSpotifyName();
  const status = value('text_sensor-spotify_connect'), np = nowPlaying(), name = spotifyName || deviceName || 'the Hatch', url = value('text-spotify_url');
  const [title, text] = {
    'starting': ['Getting ready', 'It takes about a minute and a half after you plug the Hatch in.'],
    'ready': ['Ready', `Turn the volume down first. On this Wi-Fi, open Spotify, start a song, tap the speaker icon and pick "${name}". You need Spotify Premium.`],
    'connected': ['Connected', 'Press play in the Spotify app.'],
    'playing': ['Playing', state['button-stop_sound'] ? 'Choose music in the Spotify app, or start a playlist here. It pauses when you tap Stop, pick a sound or bedtime starts. At wake-up time only a bedtime playlist stops.'
      : 'Pause, skip and choose music in the Spotify app. Picking a sound here pauses it.'],
    'off-after-crash': ['Turned off', 'Spotify ran into trouble, so the Hatch keeps it off. Everything else works. To get it back, restart the Hatch in Settings, under "Updates and restart".'],
  }[status] || (state['text_sensor-spotify_connect'] ? ['Not ready yet', "The Hatch hasn't said yet whether Spotify is ready."] : ['Not available', "This Hatch can't play Spotify."]);
  return [h2('Spotify'), p(title, 'strong'), np && np.kind === 'spotify' ? p(np.text, 'strong') : null, p(text),
    shelf ? line('Playlists', lists().length ? String(lists().length) : 'Add one', () => openScreen('playlists')) : null,
    // The older way, a stream from a computer at home: shown only where an address has been set up.
    ...(url ? [h2('Music from your own computer'), askText('Web address of the music', url, 'Web address of the music', 120, 'Save', v => setText('text-spotify_url', v)), act('Play this music', () => send('button-play_spotify', 'press'))] : [])];
}

function cardStatus(raw) {
  let m;
  if (!raw || raw === 'idle') return '';
  if (raw === 'fetching index') return 'Looking for new files...';
  if ((m = raw.match(/^syncing (\d+)\/(\d+)/))) return `Copying file ${m[1]} of ${m[2]}...`;
  if ((m = raw.match(/^done with .*?: ?(\d+)\/(\d+)/))) return `${m[1]} of ${m[2]} files are on the card. Try again for the rest.`;
  if ((m = raw.match(/^done: ?(\d+)\/(\d+)/))) return m[1] === m[2] ? `All ${m[2]} files are on the card.` : `${m[1]} of ${m[2]} files are on the card. Try again for the rest.`;
  if ((m = raw.match(/^stopped: ?(\d+)\/(\d+)/))) return `Stopped. ${m[1]} of ${m[2]} files are on the card.`;
  if (raw.startsWith('error: no index')) return 'No files to copy were found. Is Home Assistant on?';
  if (raw.startsWith('error: SD')) return "The Hatch can't find its memory card.";
  return raw;
}
let folder = null;      // the folder of the memory card that is open: { path, files, loading, error }
function openFolder(path) {
  const mine = folder = { path, files: null, loading: true, error: '' };
  refresh();
  ask(`card-list?path=${encodeURIComponent(path)}`).then(r => r.json()).then(files => {
    mine.files = files.filter(f => !f.name.startsWith('.') && f.name !== 'System Volume Information' && (path || f.type === 'dir'));      // the Hatch plays only what is in a folder
  }).catch(x => { mine.error = x.message === '503' ? "The Hatch can't find its memory card. Its own sounds won't play without it." : "The Hatch didn't get that. Try again."; })
    .then(() => { mine.loading = false; refresh(); });
}
function playFile(path) { cardAskedAt = Date.now(); send('text-card_play', `set?value=${encodeURIComponent(path.replace(/^Playtime\//, ''))}`); }
function cardPart() {
  const f = folder, sync = cardStatus(value('text_sensor-card_sync_status')), out = [h2('Memory card'), p('The Hatch keeps its sounds on a small card inside. Tap a name to play it once on the Hatch.')];
  if (!f || f.error) out.push(f ? p(f.error, 'strong') : null, act('Look at the files', () => openFolder('')));
  else if (f.loading) out.push(p('Reading the card...'));
  else out.push(plate(
    f.path ? line(`Back to ${f.path.includes('/') ? f.path.split('/').slice(-2)[0].replace(/_/g, ' ') : 'all folders'}`, '', () => openFolder(f.path.replace(/\/?[^/]*$/, ''))) : null,
    ...f.files.map(x => { const path = f.path ? `${f.path}/${x.name}` : x.name; return x.type === 'dir' ? line(x.name, '', () => openFolder(path)) : el('button', { class: 'line', onclick: () => playFile(path) }, el('span', { style: { overflowWrap: 'anywhere' } }, x.name)); }),
    f.files.length ? null : el('div', { class: 'line', style: { cursor: 'default' } }, f.path ? 'This folder is empty.' : 'The Hatch sees no files on its memory card. The card may be loose.')));
  if (state['button-card_sync']) out.push(el('details', null, el('summary', null, 'If you use Home Assistant'), sync ? p(sync) : null, act('Copy new files from Home Assistant', () => send('button-card_sync', 'press'))));
  return out;
}

// ============================================================
//  BUTTONS, WI-FI
// ============================================================

// What each option of the firmware's selects does (unhatched.yaml, BUTTON ACTIONS), in words.
const ACTIONS = { 'Nothing': 'Nothing', 'Light On/Off': 'Light on or off', 'Night Light': 'Night light on or off', 'Next Color': 'Next color', 'Next Sound': 'Next sound', 'Pause/Resume': 'Pause or resume',
  'Bedtime Sound On/Off': 'Sound on or off', 'Start Bedtime': 'Start bedtime', 'Wake Up': 'Start wake-up', 'Everything Off': 'All off', 'Clock On/Off': 'Clock on or off', 'Toot': 'A silly noise' };
const MORE_ON = {      // what the words above leave open; shown for the ones in use
  'Night Light': 'Night light is warm white at 30%, and at 5% while the clock is off. If the light is on, it goes off.',
  'Next Sound': "Next sound goes to the next of the Hatch's own sounds, or to the next song of a playlist. If nothing plays, it does nothing.",
  'Pause/Resume': "After a pause, the Hatch's own sound comes back. Spotify goes on from the Spotify app.",
  'Bedtime Sound On/Off': 'Sound on or off stops whatever plays. If nothing plays, it starts your bedtime sound at your bedtime volume.',
  'Start Bedtime': 'Start bedtime does what the schedule does at bedtime, right away.',
  'Wake Up': 'Start wake-up does what the schedule does at wake-up time, right away: the sound stops and the clock comes back. It works while the clock is off, too.',
  'Everything Off': 'All off stops the sound and turns the light off.',
  'Toot': 'The silly noise needs Home Assistant, and plays only while the clock is on.',
};
const QUIETS = ['Next Sound', 'Pause/Resume', 'Bedtime Sound On/Off', 'Start Bedtime', 'Wake Up', 'Everything Off'];      // these change or stop what is playing
function buttonsScreen() {
  const RING = [['Tap', 'ring_tap'], ['Double tap', 'ring_double_tap'], ['Triple tap', 'ring_triple_tap'], ['Hold for a second', 'ring_hold']], OTHERS = [['Night light', 'nightlight_button'], ['Two arrows', 'connect_button']];
  const does = ([name, id]) => { const e = `select-${id}_action`; return state[e] ? pick(name, value(e), get(e).option || [], v => choose(e, v), ACTIONS) : null; };
  if (state['select-ring_tap_action']) {
    const chosen = id => value(`select-${id}_action`), used = new Set([...RING, ...OTHERS].map(([, id]) => chosen(id))), atNight = isOn('switch-ring_at_night'), locked = isOn('switch-child_lock');
    const reach = [...RING, ...OTHERS].filter(([, id]) => QUIETS.includes(chosen(id)) && (atNight || id === 'ring_tap' || !id.startsWith('ring') || chosen(id) === 'Wake Up')).map(([name]) => name);      // hatch_evening.h, ring_works
    return [...(state['switch-child_lock'] ? [plate(toggleFor('Lock the buttons', 'switch-child_lock')),
      p(locked ? 'The ring and the buttons on the Hatch do nothing now. This page still works. Without a phone: hold Volume \u2212 and Brightness \u2212 together for five seconds to unlock.' : 'For small hands: while this is on, the ring and the buttons on the Hatch do nothing. This page still works.')] : []),
      h2('The ring on top'), plate(...RING.map(does), toggleFor('All of these at night, too', 'switch-ring_at_night')),
      p(`${atNight ? 'The ring does all of this while the clock is off, too.' : 'While the clock is off, only a single tap works, and what turns the clock on again.'} ${reach.length ? `A small hand can change or stop the sound at night with: ${reach.join(', ')}.` : 'That way nobody stops the sound by accident at night.'}`),
      h2('Buttons'), plate(...OTHERS.map(does)),
      ...Object.entries(MORE_ON).filter(([a]) => used.has(a)).map(([, words]) => p(words)),
      p('The volume and brightness buttons do what is printed on them, at night too.')];
  }
  return [el('dl', null, ...[
    ['Tap the ring on top', 'Turns the light on or off.'],
    ['Tap the ring twice', "Skips to the next sound, if one of the Hatch's own sounds is playing."],
    ['Tap the ring three times', 'Changes the light to the next color.'],
    ['Hold the ring for a second', "Stops what is playing. Hold it again and the Hatch's own sound comes back."],
    ['Volume + and \u2212', 'One step louder or quieter for each press.'],
    ['Brightness + and \u2212', 'One step brighter or dimmer for each press. + also turns the light on, \u2212 turns it off at the end.'],
    ['Night light', 'Turns the light off if it is on. If it is off: warm white, fairly dim.'],
    ['Two arrows', 'By day, a silly noise from Home Assistant, if you use it.'],
  ].map(([what, does]) => el('div', null, el('dt', null, what), el('dd', null, does)))),
  p('While the clock is off, the ring only turns the light on or off. That way nobody stops the sound by accident at night.')];
}
function wifiScreen() {
  const word = signalWord();
  return [
    h2('Connection'), p(word ? `Signal: ${word.toLowerCase()}` : 'Signal: not measured yet', 'strong'), p(`Address of this page: ${location.host}`),
    h2('Use another Wi-Fi'),
    p('When the Hatch hasn\'t found its Wi-Fi for a minute and a half, it makes its own, with no password. Its name is this Hatch\'s, like hatch-rest-1a2b3c. Join it on your phone and stay on it, even if the phone says there is no internet. A page opens: pick your Wi-Fi and type its password.'),
    p('The Hatch needs a 2.4 GHz network. It can\'t use 5 GHz. If you still see the Hatch\'s network after two minutes, the password was wrong or the Wi-Fi is 5 GHz only. Join it and try again. If its network doesn\'t come up at all, unplug the Hatch and plug it in again.'),
    p('As long as the old Wi-Fi is there, the Hatch stays on it. Without Wi-Fi the sounds, the light, the buttons and the schedule keep working. Only this page, Spotify and updates need it. After a power cut the Hatch needs the internet once to set its clock. Until then it shows ---- and the schedule waits.'),
  ];
}

// ============================================================
//  UPDATES AND RESTART
// ============================================================

const UPDATE_LIMIT_MS = 5 * 60 * 1000;      // a download takes about half a minute, a restart less than one
const update = { started: 0, want: '', installing: false, away: false, message: '' };      // an install this page has asked for
const updateAvailable = () => value('update-firmware') !== '' && get('update-firmware').state === 'UPDATE AVAILABLE';
const installed = () => String(value('text_sensor-firmware_version') || (get('update-firmware') || {}).current_version || '');
function installUpdate() {
  Object.assign(update, { started: Date.now(), want: String(value('update-firmware')), installing: false, away: false, message: '' });
  send('update-firmware', 'install').then(ok => { if (!ok) { update.started = 0; followUpdate(); refresh(); } });
}
function updateEnded(message) { Object.assign(update, { started: 0, message }); if (front() !== 'device') say(message, 12000); refresh(); }
const updateFailed = () => updateEnded(`The update didn't go through. The Hatch still runs version ${installed()}. Try again.`);
// The Hatch has no "failed" state, so the outcome is read from what it reports: the version that was asked for, or
// "available" again after "installing". The page on the phone is still the old one, so it is loaded again once.
function followUpdate() {
  const now = (state['update-firmware'] || {}).state;
  // One that this page did not start, or whose answer was lost, is followed all the same.
  if (!update.started && now === 'INSTALLING' && installed() !== String(value('update-firmware'))) Object.assign(update, { started: Date.now(), want: String(value('update-firmware')), away: false, message: '' });
  if (!update.started) return;
  if (now === 'INSTALLING') update.installing = true;
  if (installed() === update.want) {
    updateEnded(`Updated to version ${update.want}. Keep the Hatch plugged in for two more minutes, or it may go back to the old version.`);
    try { sessionStorage.setItem('unhatched_updated', update.message); location.reload(); } catch { /* the message is on the screen anyway */ }
  } else if (update.installing && now === 'UPDATE AVAILABLE' && online) {
    // After a restart the version may be reported a moment later than this.
    const { started } = update;
    setTimeout(() => { if (update.started === started && (state['update-firmware'] || {}).state === 'UPDATE AVAILABLE' && installed() !== update.want) updateFailed(); }, update.away ? 3000 : 300);
  } else if (Date.now() - update.started > UPDATE_LIMIT_MS) {
    if (online) updateFailed(); else updateEnded("The Hatch hasn't come back yet. Give it two more minutes. If it stays away, unplug it, count to ten and plug it in again.");
  }
}
function whyRestarted(raw) {
  const why = /^power-?on/i.test(raw) ? 'it was plugged in' : /^(reboot request|software)/i.test(raw) ? 'it was asked to' : /exception|panic|watchdog/i.test(raw) ? 'something went wrong, please tell us' : /brownout/i.test(raw) ? 'the power dipped' : '';
  return why ? `${why} (${raw})` : raw || 'not known';
}
function deviceScreen() {
  const fw = get('update-firmware'), version = installed(), busy = !!update.started || (fw && fw.state === 'INSTALLING');
  const num = (id, div, unit) => { const v = Number(value(id, NaN)); return isNaN(v) ? 'not known' : `${Math.round(v / div)} ${unit}`; };
  const secs = Number(value('sensor-uptime', NaN)), on = isNaN(secs) ? 'not known' : secs < 3600 ? `${Math.floor(secs / 60)} min` : `${Math.floor(secs / 3600)} h ${Math.floor((secs % 3600) / 60)} min`;
  const asleep = nowPlaying() || (state['switch-clock_display'] && !isOn('switch-clock_display'));
  let body;
  if (busy) body = [p('Installing. The light breathes blue and the clock counts up. Keep the Hatch plugged in. This page comes back by itself.', 'strong')];
  else if (!fw) body = [p('Updates for this Hatch come from the person who installed its software.')];
  else if (updateAvailable()) body = [p(`Version ${fw.value} is ready.`, 'strong'), fw.summary ? p(fw.summary) : null,
    asleep ? askTwice('install', 'Install it now', 'Tap again to install. The sound stops.', installUpdate, 'main') : act('Install it now', installUpdate, 'main'),
    el('p', { style: { marginTop: '10px' } }, 'It takes a minute or two. The light breathes blue and the clock lights up, even at night. The sound stops and comes back after the restart. Best when nobody is asleep next to it.')];
  else if (fw.state === 'NO UPDATE') body = [p('No newer version. The Hatch looks once a day.')];
  else body = [p('No answer about updates yet. The Hatch looks soon after it starts and then once a day, and it needs the internet for that. To look again now, restart it.')];
  return [
    h2('Software'), version ? p(`Installed: ${version}`, 'strong') : null, update.message ? p(update.message, 'strong') : null, ...body,
    ...(busy ? [] : [h2('Restart'), p("The sound stops and the Hatch is away for about half a minute. Its own sound comes back by itself, a story or Spotify doesn't."),
      askTwice('restart', 'Restart the Hatch', 'Tap again to restart', () => { send('button-restart', 'press').then(ok => { if (ok) restartingTill = Date.now() + 90000; }); })]),
    el('details', null, el('summary', null, 'Details for getting help'),
      ...[['On for', on], ['Why it last restarted', whyRestarted(String(value('text_sensor-reset_reason')))], ['Wi-Fi signal', num('sensor-wifi_signal', 1, 'dBm')],
        ['Free memory', num('sensor-heap_free', 1024, 'KB')], ['Free extra memory', num('sensor-psram_free', 1024, 'KB')]].map(([k, v]) => p(`${k}: ${v}`))),
  ];
}

// ============================================================
//  AT REST
// ============================================================

// The first screen is the lamp, what plays, Stop, and one button. "Controls" or a touch on the lamp opens the quick controls,
// those of the light, or of the clock if that is what was touched;
// the same button, now "Full screen", or a touch on the lamp puts them away. Touching the lamp never switches anything.
// Upright they are a sheet over the lamp's foot, and the lamp stays where it is; sideways they stand beside it.
// Left alone they go by themselves, but not for whoever came by keyboard or VoiceOver: things that vanish are lost for them.
const REST_MS = 20000;
const upright = matchMedia('(orientation: portrait), (max-width: 559.98px)');      // as in themeCSS
const lively = () => !matchMedia('(prefers-reduced-motion: reduce)').matches && !!document.body.animate;
let resting = false, restTimer = null, keepControls = false, leaving = null;
const wantsRest = () => kept('unhatched_controls') !== 'stay';
const mayRest = () => wantsRest() && !keepControls && !front() && online === true && !waiting && !note && !userIsBusy() && zoneQuestion() !== 'never';
const homePart = c => home.node.querySelector(c);
// How far down the sheet has to go until only its first row is left at the bottom.
const sheetWay = () => Math.max(0, homePart('.panel').getBoundingClientRect().bottom - homePart('.sound').getBoundingClientRect().bottom);

function setRest(rest) {
  if (rest === resting) return;
  const move = lively(), parts = ['.lamp', '.sound'].map(homePart), were = parts.map(e => e.getBoundingClientRect());
  resting = rest;
  if (rest) scrollTo(0, 0);
  updateUI();
  root.dataset.rest = rest || !move ? '' : 'arriving';
  if (!move) return;
  if (upright.matches && !rest) homePart('.panel').animate([{ transform: `translateY(${sheetWay()}px)` }, { transform: 'none' }], { duration: 320, easing: 'cubic-bezier(.2, .8, .2, 1)' });
  parts.slice(0, upright.matches ? 1 : 2).forEach((e, i) => {      // from where they were to where they are now
    const was = were[i], is = e.getBoundingClientRect(), size = i ? 1 : was.height / is.height;
    e.animate([{ transformOrigin: '0 0', transform: `translate(${was.x - is.x}px, ${was.y - is.y}px) scale(${size})` }, { transformOrigin: '0 0', transform: 'none' }], { duration: rest ? 700 : 450, easing: 'cubic-bezier(.3, 0, .15, 1)' });
  });
}
function stay() {      // a touch while the controls are going
  if (!leaving) return;
  clearTimeout(leaving.timer); if (leaving.slide) leaving.slide.cancel();
  leaving = null; root.dataset.rest = '';
}
function touched() {
  stay(); clearTimeout(restTimer);
  restTimer = setTimeout(goToRest, REST_MS);
}
function goToRest() {      // by itself
  if (resting || front()) return;
  if (mayRest()) fullScreen(); else restTimer = setTimeout(goToRest, 2000);
}
function fullScreen() {
  if (resting || leaving || front() || !home) return;
  clearTimeout(restTimer);
  const panel = homePart('.panel'), move = lively(), from = panel.style.transform || 'none', way = sheetWay();
  root.dataset.rest = 'leaving'; panel.style.transform = '';
  leaving = { slide: move && upright.matches ? panel.animate([{ transform: from }, { transform: `translateY(${way}px)` }], { duration: 220, easing: 'ease-in', fill: 'forwards' }) : null };
  leaving.timer = setTimeout(() => { stay(); setRest(true); }, move ? 220 : 0);
}
function wakeUp() { touched(); setRest(false); }

function letItRest() {
  for (const t of ['pointerdown', 'pointerup', 'keydown', 'input', 'wheel', 'scroll']) addEventListener(t, touched, { capture: true, passive: true });
  addEventListener('pointermove', e => { if (e.pointerType === 'mouse' && !leaving) touched(); }, { passive: true });
  addEventListener('keydown', e => { if (e.key === 'Tab') keepControls = true; }, true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !front()) fullScreen(); });
  root.addEventListener('click', e => {
    const on = c => e.target.closest(c);
    if (!e.detail) keepControls = true;      // no finger and no mouse: VoiceOver or a key
    if (front() && on('.tap')) { toLamp(); return; }      // as on the first screen: the lamp puts away what is open
    if (front() || !home || on('.play')) return;
    if (resting) {      // the part of the lamp that was touched opens its own controls
      pane = on('.clock') ? 'clock' : on('.tap') ? 'light' : on('.what') ? 'sound' : pane;
      wakeUp();
      if (on('.clock') && !upright.matches) openScreen('display');
    } else if (on('.clock') && upright.matches && pane !== 'clock') { pane = 'clock'; home.update(); }
    else if (on('.view') || (on('.stage') && (upright.matches || !on('.clock')))) fullScreen();
  });

  // The sheet comes with a swipe up and goes down under the finger. Sliders keep their fingers to themselves.
  let from = null;
  root.addEventListener('touchstart', e => {
    const t = e.touches[0];
    from = !front() && home && upright.matches && e.touches.length === 1 && !e.target.closest('input') ? { x: t.clientX, y: t.clientY, at: e.timeStamp, down: 0, sheet: !!e.target.closest('.panel') } : null;
  }, { passive: true });
  root.addEventListener('touchmove', e => {
    if (!from) return;
    const right = e.touches[0].clientX - from.x, down = e.touches[0].clientY - from.y;
    if (!from.moves) { if (Math.hypot(right, down) < 10) return; if (Math.abs(right) > Math.abs(down)) { from = null; return; } from.moves = true; }
    from.down = down;
    if (resting) { if (down < -24) { from = null; wakeUp(); } } else if (from.sheet) homePart('.panel').style.transform = `translateY(${Math.min(sheetWay(), Math.max(0, down))}px)`;
  }, { passive: true });
  const lift = e => {
    if (!from) return;
    const { down, at } = from, panel = homePart('.panel'), was = panel.style.transform; from = null;
    if (!resting && e.type === 'touchend' && down > 24 && (down > 70 || down / (e.timeStamp - at) > 0.4)) { fullScreen(); return; }
    panel.style.transform = '';
    if (was && lively()) panel.animate([{ transform: was }, { transform: 'none' }], { duration: 200, easing: 'ease-out' });
  };
  root.addEventListener('touchend', lift); root.addEventListener('touchcancel', lift);
  touched();
}

// ============================================================
//  THE OPEN SCREEN
// ============================================================

const SCREENS = {
  settings: ['Settings', settingsScreen],
  light: ['Light', lightScreen],
  display: ['Clock', clockScreen],
  sounds: ['Sounds', soundsScreen],
  schedule: ['Schedule', scheduleScreen],
  bedLight: ['Light at bedtime', () => scheduleLightScreen('text-bedtime_light')],
  wakeLight: ['Light at wake-up', () => scheduleLightScreen('text-wake_light')],
  timer: ['Sleep timer', timerScreen],
  scenes: ['Scenes', scenesScreen],
  sceneEdit: ['', sceneEditScreen],
  playlists: ['Playlists', playlistsScreen],
  account: ['Your Spotify', accountScreen],
  music: ['Music', () => [...spotifyPart(), ...cardPart()]],
  wifi: ['Wi-Fi', wifiScreen],
  buttons: ['Buttons', buttonsScreen],
  device: ['Updates and restart', deviceScreen],
};
const LAMP_TOO = ['light', 'display', 'bedLight', 'wakeLight'];      // upright, the lamp stays above the controls on these

let screens = [];                 // the open screens, the one in front last: { id, came: where on the page before it the user was }
let page = null, shown = '';      // the screen in front and its HTML, to leave it alone when nothing on it has changed
const front = () => (screens[screens.length - 1] || {}).id;
const titleOf = id => id === 'sceneEdit' ? editing.title : SCREENS[id][0];

function buildPage(id) {
  const np = nowPlaying(), back = el('button', { 'aria-label': 'Back', onclick: closeScreen }, icon('back')), full = el('button', { class: 'full', 'aria-label': 'Full screen', title: 'Full screen', onclick: e => { e.stopPropagation(); toLamp(); } });
  full.innerHTML = drawing(DRAWINGS.full);
  return el('div', { class: 'page' },
    el('div', { class: 'bar' }, back, el('h1', { tabindex: '-1' }, titleOf(id)), id === 'sceneEdit' ? null : full),      // an unsaved scene is not left by accident
    el('div', { class: 'body' }, ...SCREENS[id][1]()),
    np ? el('div', { class: 'playing' },
      el('button', { 'aria-label': `Playing: ${storyName(np)}. Choose another sound`, onclick: () => openScreen(np.kind === 'spotify' ? shelf ? 'playlists' : 'music' : 'sounds') }, storyName(np)),
      canStop(np) ? el('button', { onclick: once('play', stopSound) }, 'Stop') : null) : null);
}

// A screen is replaced as a whole. What the user had there comes along: the focus, unsent words, the strips and the folds.
const nameOf = e => e.dataset.key || e.getAttribute('aria-label') || (e.firstElementChild || e).textContent.trim();
const placeOf = e => e && e.isConnected && root.contains(e) ? { e, tag: e.tagName, name: nameOf(e) } : null;
function find(place) {
  if (!place) return null;
  const same = place.e.isConnected ? place.e : page && [...page.querySelectorAll(place.tag)].find(e => nameOf(e) === place.name);
  return same && same.offsetParent !== null ? same : null;
}
function remember(old) {
  const at = document.activeElement;
  return { focus: old.contains(at) ? placeOf(at) : null, strips: [...old.querySelectorAll('.one')].map(s => s.scrollLeft),
    open: [...old.querySelectorAll('details[open]')].map(nameOf), words: [...old.querySelectorAll('input.field')].filter(i => i.value !== i.defaultValue).map(i => [nameOf(i), i.value]) };
}
function putBack(now, had) {
  [...now.querySelectorAll('.one')].forEach((s, i) => { s.scrollLeft = had.strips[i] || 0; });
  for (const d of now.querySelectorAll('details')) d.open = had.open.includes(nameOf(d));
  for (const i of now.querySelectorAll('input.field')) { const w = had.words.find(([n]) => n === nameOf(i)); if (w) i.value = w[1]; }
  const f = find(had.focus) || (had.focus && now.querySelector('h1')); if (f) f.focus({ preventScroll: true });      // what had the focus may be gone
}
function showPage() {
  const id = front();
  if (!id) { if (page) page.remove(); page = null; shown = ''; return; }
  const next = buildPage(id), html = next.outerHTML;
  if (page && html === shown) return;
  const had = page && page.dataset.id === id ? remember(page) : null;
  if (page) page.replaceWith(next); else root.insertBefore(next, sayBox);
  page = next; shown = html;
  page.dataset.id = id;
  if (had) putBack(page, had);
}

// Every open screen is an entry in the browser's history, so the phone's own way back closes it.
const marked = () => { try { return (history.state || {}).screens || []; } catch { return []; } };
function arrive(came) {      // a screen has been opened or closed
  asked = ''; stopPreview(); tryHere = false; stay(); resting = false; if (endShow) endShow();
  if (front() !== 'schedule') lookAt = null;
  if (!screens.some(s => s.id === 'sceneEdit')) editing = null;
  if (page) { page.remove(); page = null; shown = ''; }
  updateUI();
  scrollTo(0, came ? came.y : 0);
  const to = came ? find(came.place) : page && page.querySelector('h1');
  if (to) to.focus({ preventScroll: true });
}
function openScreen(id) {
  if (front() === id) return;
  if (id === 'sounds') { soundSearch = ''; soundGroup = ''; soundRecent = null; }
  screens.push({ id, came: { y: scrollY, place: placeOf(lastTapped) } });
  try { history.pushState({ screens: screens.map(s => s.id) }, ''); } catch { /* a page that may not */ }
  arrive();
}
function closeScreen() {
  if (!screens.length) return;
  const { came } = screens.pop(), steps = marked().length > screens.length;
  arrive(came || { y: 0 });
  if (steps) history.back();
}
function toLamp() {      // from any screen straight to the full-screen lamp
  if (!screens.length || front() === 'sceneEdit') return;
  const steps = marked().length;
  screens = []; arrive({ y: 0 }); setRest(true);
  if (steps) history.go(-steps);
}
function historyMoved() {
  const want = marked().filter(id => SCREENS[id] && (id !== 'sceneEdit' || editing));
  if (want.join() === screens.map(s => s.id).join()) return;
  const left = screens[want.length];
  screens = want.map((id, i) => screens[i] && screens[i].id === id ? screens[i] : { id });
  arrive(left ? left.came || { y: 0 } : null);
}

// ============================================================
//  PUTTING IT TOGETHER
// ============================================================

let connecting = null;
function updateUI() {
  if (!root) return;
  if (!known()) {
    connecting.firstChild.textContent = Date.now() - startedAt < 10000 ? 'Connecting to your Hatch...' : UNREACHABLE;
    return;
  }
  if (!home) { home = buildHome(); connecting.replaceWith(home.node); resting = mayRest(); if (update.message && front() !== 'device') say(update.message, 12000); }
  const id = front();
  root.className = [id ? 'inner' : 'at-home', LAMP_TOO.includes(id) && 'lamp-too', planned() && 'planned', !id && resting && 'at-rest', online === false && 'offline', waiting && online !== false && 'waiting'].filter(Boolean).join(' ');
  home.update();
  showPage();
  const name = deviceName || 'Your Hatch', title = id ? `${titleOf(id)}, ${name}` : name;
  if (document.title !== title) document.title = title;
  showNote();
}

function inject() {
  guardSliders();
  document.documentElement.lang = 'en';
  let vp = document.querySelector('meta[name="viewport"]');
  if (!vp) document.head.appendChild(vp = el('meta', { name: 'viewport' }));
  vp.content = 'width=device-width, initial-scale=1, viewport-fit=cover';
  const style = el('style', { id: 'hatch-theme-css' });
  style.textContent = themeCSS();
  document.head.appendChild(style);

  connecting = el('div', { class: 'connecting' }, el('p', { role: 'status' }, 'Connecting to your Hatch...'));
  sayBox = el('div', { id: 'hatch-say', role: 'status' });
  speakBox = el('div', { id: 'hatch-speak', role: 'status' });
  root = el('main', { id: 'hatch-setup' }, el('div', { class: 'room' }, el('div', { class: 'wall' })), connecting, sayBox, speakBox);
  const espApp = document.querySelector('esp-app');
  if (espApp) espApp.parentElement.insertBefore(root, espApp); else document.body.prepend(root);

  try {
    history.scrollRestoration = 'manual';
    update.message = sessionStorage.getItem('unhatched_updated') || '';      // the page was loaded again after an update
    sessionStorage.removeItem('unhatched_updated');
  } catch { /* a page without storage */ }
  const open = marked(), lostEdit = open.indexOf('sceneEdit');      // an unsaved scene does not outlive the page
  screens = (lostEdit < 0 ? open : open.slice(0, lostEdit)).filter(id => SCREENS[id]).map(id => ({ id }));
  addEventListener('popstate', historyMoved);
  if (lostEdit >= 0) history.go(lostEdit - open.length);
  watchTheUser();
  letItRest();
  listen();
  setInterval(checkStream, 5000);      // also moves the clock on the picture
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', inject);
else inject();
