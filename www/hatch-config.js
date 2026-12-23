// Unhatched - device control UI injected into ESPHome web_server v3.

const BASE = location.origin;
let evtSource = null;
const state = {};
let overlayStack = [];
let root = null;
let activeScene = null;
let sceneAppliedAt = 0;
let editingScene = null;
let soundSearch = '';

function loadScenes() { try { return JSON.parse(localStorage.getItem('unhatched_scenes') || '[]'); } catch { return []; } }
function saveScenes(s) { localStorage.setItem('unhatched_scenes', JSON.stringify(s)); }
function loadRecentSounds() { try { return JSON.parse(localStorage.getItem('unhatched_recents') || '[]'); } catch { return []; } }
function addRecentSound(name) {
  if (name === 'Off') return;
  const r = loadRecentSounds().filter(s => s !== name);
  r.unshift(name);
  localStorage.setItem('unhatched_recents', JSON.stringify(r.slice(0, 8)));
}
function loadFavSounds() { try { return JSON.parse(localStorage.getItem('unhatched_favs') || '[]'); } catch { return []; } }
function toggleFav(name) {
  const f = loadFavSounds();
  const i = f.indexOf(name);
  if (i >= 0) f.splice(i, 1); else f.push(name);
  localStorage.setItem('unhatched_favs', JSON.stringify(f));
}

function api(path, opts) {
  return fetch(`${BASE}/${path}`, opts).then(r => {
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r;
  });
}
// The rest of this file names an entity by its object id ("select/bedtime_sound/set?option=..."). The web server
// accepts only the exact entity name ("select/Bedtime Sound/set"), which every state event carries as `name_id`.
// This is the one place that translates, and the one place that tells the user when a command did not arrive.
function devicePath(path) {
  const q = path.indexOf('?');
  const [domain, oid, action] = (q < 0 ? path : path.slice(0, q)).split('/');
  const e = state[`${domain}-${oid}`];
  if (!e || !e.name_id) return null;
  const name = e.name_id.slice(e.name_id.indexOf('/') + 1);
  return `${domain}/${encodeURIComponent(name)}/${action}${q < 0 ? '' : path.slice(q)}`;
}
function apiPost(path) {
  const p = devicePath(path);
  if (!p) { showToast('This Hatch does not have that control.'); return Promise.resolve(false); }
  return api(p, { method: 'POST' }).then(() => true, () => {
    showToast('That did not reach the Hatch. Try again.');
    return false;
  });
}

let toastTimer = null;
function showToast(text) {
  let t = document.getElementById('hatch-toast');
  if (!t) {
    t = el('div', { id: 'hatch-toast', role: 'status' });
    document.body.appendChild(t);
  }
  Object.assign(t.style, {
    position: 'fixed', left: '16px', right: '16px', bottom: '92px', zIndex: '1000', margin: '0 auto',
    maxWidth: '420px', padding: '12px 16px', borderRadius: '10px', textAlign: 'center', fontSize: '14px',
    background: T.text, color: T.bg, boxShadow: T.shadow, display: 'block'
  });
  t.textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.style.display = 'none'; }, 4000);
}

// Later events carry only what changed (no option list, no installed version), so they are merged into what is known.
// The device's own units are turned into the page's here, once: brightness 0..255 becomes 0..1, and the white
// channel, which comes without r/g/b, gets the colour the lamp shows.
const WARM_WHITE = { r: 255, g: 236, b: 210 };
function readEntity(prev, d) {
  const e = Object.assign({}, prev, d);
  if (e.id.startsWith('light-')) {
    if (d.brightness !== undefined) e.brightness = d.brightness / 255;
    e.isWhite = e.color_mode === 'white';
    if (e.isWhite || !e.color || e.color.r === undefined) e.color = Object.assign({}, WARM_WHITE);
  }
  return e;
}

// Events redraw the page at most once per 40 ms, and not while the user types, picks a time or drags a slider: the
// redraw replaces every element, so it would take the field away. It is made up for as soon as they are done.
let refreshTimer = null, refreshPending = false, dragging = false;
function userIsBusy() {
  const a = document.activeElement;
  return dragging || !!(a && root && root.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName) && a.type !== 'range');
}
function refresh() {
  if (refreshTimer) return;
  refreshTimer = setTimeout(() => {
    refreshTimer = null;
    refreshPending = userIsBusy();
    if (!refreshPending) updateUI();
  }, 40);
}
function watchTheUser() {
  document.addEventListener('pointerdown', e => { dragging = e.target.type === 'range'; });
  const released = () => { dragging = false; if (refreshPending) refresh(); };
  ['pointerup', 'pointercancel', 'focusout'].forEach(t => document.addEventListener(t, () => setTimeout(released, 0)));
  document.addEventListener('change', e => { if (e.target.tagName === 'SELECT' || e.target.type === 'color') e.target.blur(); });
}

let deviceName = '';
const update = { started: 0, wentAway: false, message: '' };   // an install this page has asked for
let online = null;        // null: nothing heard yet, true: events arrive, false: the connection is down
let reconnectTimer = null;
function setOnline(v) {
  if (online === v) return;
  online = v;
  refresh();
}
function listenSSE() {
  if (evtSource) evtSource.close();
  evtSource = new EventSource(`${BASE}/events`);
  evtSource.addEventListener('state', e => {
    const d = JSON.parse(e.data);
    const prev = state[d.id];
    state[d.id] = readEntity(prev, d);
    // Only the Sound select counts as "played", and only a change seen by this page (not the first full report).
    if (d.id === 'select-sound' && prev && d.value && d.value !== 'Off' && prev.value !== d.value) addRecentSound(d.value);
    online = true;
    refresh();
  });
  evtSource.addEventListener('ping', e => {   // the first one carries the device's name
    try { const t = JSON.parse(e.data).title; if (t && t !== deviceName) { deviceName = t; refresh(); } } catch { /* later pings are empty */ }
  });
  evtSource.onopen = () => setOnline(true);
  evtSource.onerror = () => {
    evtSource.close();
    if (update.started) update.wentAway = true;
    setOnline(false);
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(listenSSE, 3000);
  };
}

// --- DOM helpers ---
function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  if (attrs) Object.entries(attrs).forEach(([k, v]) => {
    if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  });
  children.forEach(c => {
    if (typeof c === 'string') e.appendChild(document.createTextNode(c));
    else if (c) e.appendChild(c);
  });
  return e;
}

function entityId(domain, nameFragment) {
  const keys = Object.keys(state);
  const frag = nameFragment.toLowerCase();
  const exact = `${domain}-${frag}`;
  if (keys.includes(exact)) return exact;
  return keys.find(k => k.startsWith(`${domain}-`) && k.toLowerCase().includes(frag));
}
function findEntity(domain, nameFragment) {
  const key = entityId(domain, nameFragment);
  return key ? state[key] : null;
}

// --- Design tokens: a dark room, lit by the lamp. No amber or red: the page is used next to a sleeping child. ---
const T = {
  dark: true, bg: '#16141b', surface: '#221f29', surface2: '#2f2b38', border: '#403a4b',
  text: '#f3eef6', dim: '#b9b1c1', accent: '#f3eef6', accentDim: '#f3eef622', coral: '#ffc3d6',
  ok: '#a5e5c6', err: '#ffb3c4', r: '20px', shadow: 'none'
};
function themeCSS() {
  return `
    body { margin: 0; background: ${T.bg} !important; color-scheme: dark; touch-action: manipulation; }
    esp-app { display: none; }
    #hatch-setup { position: relative; max-width: 480px; min-height: 100vh; margin: 0 auto; color: ${T.text}; font-size: 16px; line-height: 1.4;
      font-family: ui-rounded, "Hanken Grotesk", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
    #hatch-setup * { box-sizing: border-box; }
    #hatch-setup button, #hatch-setup input, #hatch-setup select { font-family: inherit; }
    #hatch-setup button { transition: transform .1s; }
    #hatch-setup button:active { transform: scale(.97); }
    #hatch-setup :focus-visible { outline: 2px solid ${T.text}; outline-offset: 2px; }
    #hatch-setup input[type=range] { accent-color: ${T.text}; height: 44px; margin: 0; min-width: 0; border-radius: 12px; }
    #hatch-setup input[type=color] { -webkit-appearance: none; padding: 0; }
    @keyframes eq { from { height: 3px; } to { height: 14px; } }

    .home { --lamp: 255,77,140; --glow: 0; --inside: 0; position: relative; display: flex; flex-direction: column; min-height: 100vh; padding: 0 20px 20px; }
    .home .room { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden; }
    .home .wall { position: absolute; left: -30%; right: -30%; top: -12%; height: 92%; opacity: var(--glow); transition: opacity .6s;
      background: radial-gradient(closest-side, rgba(var(--lamp),.6), rgba(var(--lamp),.22) 48%, rgba(var(--lamp),0)); }
    .home header { display: flex; align-items: center; justify-content: space-between; padding-top: 10px; }
    .home h1 { margin: 0; font-size: 22px; font-weight: 600; }
    .home .plain { background: none; border: 0; color: inherit; cursor: pointer; padding: 0; min-height: 44px; font-size: 16px; }
    .home .gear { width: 44px; margin-right: -10px; display: grid; place-items: center; }
    .home .stage { position: relative; flex: 1 1 auto; min-height: 220px; max-height: 430px; display: flex; justify-content: center; }
    .home .lamp { height: 100%; aspect-ratio: 240 / 412; max-width: 100%; position: absolute; top: 0; bottom: 0; }
    .home .lamp svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
    .home .lamp .tap { position: absolute; left: 0; right: 0; top: 1%; height: 78%; background: none; border: 0; border-radius: 28px; cursor: pointer; }
    .home .lamp .clock { position: absolute; left: 24%; right: 24%; top: 82%; height: 14%; background: none; border: 0; border-radius: 10px; cursor: pointer; }
    .home .in { opacity: var(--inside); transition: opacity .6s; }
    .home .tint { stop-color: rgb(var(--lamp)); }
    .home .pool { opacity: var(--glow); transition: opacity .6s; }
    .home .colours { display: flex; justify-content: space-between; margin: 6px -8px 0; }
    .home .colours button { width: 44px; height: 44px; background: none; border: 0; padding: 0; display: grid; place-items: center; cursor: pointer; color: ${T.text}; }
    .home .colours i { display: block; width: 26px; height: 26px; border-radius: 50%; }
    .home .colours [aria-pressed=true] i { width: 30px; height: 30px; box-shadow: 0 0 0 3px ${T.bg}, 0 0 0 5px ${T.text}; }
    .home label { display: flex; align-items: center; gap: 14px; }
    .home label span:first-child { width: 62px; font-weight: 500; }
    .home label input { flex: 1; }
    .home label output { width: 42px; text-align: right; font-variant-numeric: tabular-nums; }
    .home .sound { display: flex; align-items: center; gap: 14px; margin-top: 10px; }
    .home .play { flex: none; width: 58px; height: 58px; border: 0; border-radius: 50%; background: ${T.text}; color: ${T.bg}; display: grid; place-items: center; cursor: pointer; }
    .home .what { flex: 1; min-width: 0; text-align: left; }
    .home .what b { display: block; font-size: 21px; font-weight: 600; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .home .what span { color: ${T.dim}; font-size: 15px; }
    .home .scenes { display: flex; gap: 8px; overflow-x: auto; margin: 12px -20px 0; padding: 0 20px 4px; scrollbar-width: none; }
    .home .scenes button { flex: 1 0 auto; min-height: 54px; padding: 0 16px; border: 0; border-radius: 18px; background: #ffffff1a; color: ${T.text}; font-size: 15px; font-weight: 600; cursor: pointer; }
    .home .scenes [aria-pressed=true] { background: ${T.text}; color: ${T.bg}; }
    .home .night { width: 100%; text-align: center; color: ${T.dim}; font-size: 15px; margin-top: 6px; }
    .home .night b { color: ${T.text}; font-weight: 600; }
    .day .sky { transition: fill .4s; }
    @media (prefers-reduced-motion: reduce) { #hatch-setup *, .day .sky { transition: none !important; animation: none !important; } }
  `;
}
let previewTimer = null;
let previewingSound = null;
let previewAudio = null;
function stopPreview() {
  clearTimeout(previewTimer);
  if (previewAudio) { previewAudio.pause(); previewAudio.src = ''; }
  previewTimer = null; previewAudio = null; previewingSound = null;
}
// Plays eight seconds on the phone, not on the Hatch.
function previewSound(name) {
  const again = previewingSound === name;
  stopPreview();
  if (again) { updateUI(); return; }
  previewingSound = name;
  updateUI();
  const failed = () => {
    if (previewingSound !== name) return;
    stopPreview(); updateUI(); showToast('No preview for this sound. Tap its name to play it on the Hatch.');
  };
  fetch(`${BASE}/sound-path?name=${encodeURIComponent(name)}`).then(r => r.json()).then(d => {
    if (previewingSound !== name) return;
    if (!d.path) { failed(); return; }
    previewAudio = new Audio(`${BASE}/card-file?path=${encodeURIComponent(d.path)}`);
    previewAudio.volume = 0.4;
    previewAudio.play().catch(failed);
    previewTimer = setTimeout(() => { stopPreview(); updateUI(); }, 8000);
  }).catch(failed);
}

// --- Components ---
function card(...children) {
  return el('div', { style: {
    background: T.surface, borderRadius: T.r, padding: '18px', marginBottom: '14px'
  }}, ...children);
}

function btn(text, onClick, color, style) {
  const bg = color || T.accent;
  const fg = (bg === T.accent || bg === T.coral) ? (T.dark ? T.bg : '#fff') : T.text;
  return el('button', {
    onclick: onClick,
    style: Object.assign({
      background: bg, color: fg, border: 'none',
      borderRadius: '10px', padding: '12px 20px', cursor: 'pointer',
      fontWeight: '700', fontSize: '13px', whiteSpace: 'nowrap',
      minHeight: '44px'
    }, style || {})
  }, text);
}

function slider(lbl, value, min, max, unit, onChange, big) {
  const valSpan = el('span', { style: {
    color: T.text, minWidth: big ? '48px' : '36px', textAlign: 'right',
    fontSize: big ? '16px' : '13px', fontWeight: big ? '700' : '400'
  }}, `${Math.round(value || 0)}${unit || ''}`);
  const inp = el('input', {
    type: 'range', min: String(min), max: String(max),
    value: String(value || min),
    style: { flex: '1', accentColor: T.accent, height: big ? '6px' : '4px' },
    oninput: () => { valSpan.textContent = `${inp.value}${unit || ''}`; },
    onchange: () => onChange(Number(inp.value))
  });
  return el('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', marginBottom: '8px' }},
    lbl ? el('label', { style: { color: T.dim, fontSize: '13px', minWidth: '70px' }}, lbl) : null,
    inp, valSpan
  );
}

function toggle(lbl, isOn, onChange) {
  const w = 44, h = 24, dot = 20;
  const track = el('span', { style: {
    width: w + 'px', height: h + 'px', borderRadius: (h/2) + 'px',
    background: isOn ? T.accent : T.border, transition: 'background 0.2s',
    position: 'relative', flexShrink: '0', display: 'block'
  }},
    el('span', { style: {
      width: dot + 'px', height: dot + 'px', borderRadius: '50%', background: '#fff', display: 'block',
      position: 'absolute', top: '2px', left: isOn ? (w - dot - 2) + 'px' : '2px',
      transition: 'left 0.2s', boxShadow: '0 1px 3px #00000040'
    }})
  );
  return el('button', { role: 'switch', 'aria-checked': isOn ? 'true' : 'false', onclick: () => onChange(!isOn), style: {
    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', width: '100%', minHeight: '44px',
    padding: '0', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left', fontFamily: 'inherit'
  }},
    el('span', { style: { color: T.text, fontSize: '14px', fontWeight: '500' }}, lbl || ''), track
  );
}

function chipBar(options, selected, onSelect, labels) {
  return el('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }},
    ...options.map(o => el('button', {
      onclick: () => onSelect(o),
      style: {
        background: o === selected ? T.accent : T.surface2,
        color: o === selected ? (T.dark ? T.bg : '#fff') : T.text,
        border: `1px solid ${o === selected ? T.accent : T.border}`,
        borderRadius: '10px', padding: '10px 16px', cursor: 'pointer',
        fontSize: '13px', fontWeight: o === selected ? '700' : '400',
        minHeight: '44px'
      }
    }, (labels && labels[o]) || o))
  );
}

function textInput(value, placeholder, onSet) {
  const inp = el('input', {
    type: 'text', value: value || '', placeholder: placeholder || '',
    style: {
      flex: '1', background: T.surface2, border: `1px solid ${T.border}`,
      borderRadius: '10px', padding: '8px 12px', color: T.text,
      fontSize: '14px', outline: 'none', fontFamily: 'inherit'
    }
  });
  return el('div', { style: { display: 'flex', gap: '8px', marginBottom: '8px' }},
    inp, btn('Set', () => onSet(inp.value), T.accent, { padding: '8px 14px', fontSize: '13px' })
  );
}

function selectInput(value, options, onChange, labels) {
  return el('select', {
    style: {
      background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', minHeight: '44px',
      padding: '8px 12px', color: T.text, fontSize: '16px', width: '100%', colorScheme: T.dark ? 'dark' : 'light'
    },
    onchange: function() { onChange(this.value); }
  }, ...options.map(o =>
    el('option', o === value ? { value: o, selected: '' } : { value: o }, (labels && labels[o]) || o)
  ));
}

const IC = {
  back: '<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2L4 8l6 6"/></svg>',
  play: '<svg viewBox="0 0 12 12" width="8" height="8" fill="currentColor"><path d="M2.5 1L10.5 6L2.5 11Z"/></svg>',
  stop: '<svg viewBox="0 0 12 12" width="8" height="8" fill="currentColor"><rect x="2" y="2" width="8" height="8" rx="1"/></svg>',
  starOn: '<svg viewBox="0 0 16 16" width="11" height="11" fill="currentColor"><path d="M8 1l2.2 4.5 5 .7-3.6 3.5.9 5L8 12.4 3.5 14.7l.9-5L.8 6.2l5-.7z"/></svg>',
  starOff: '<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 1l2.2 4.5 5 .7-3.6 3.5.9 5L8 12.4 3.5 14.7l.9-5L.8 6.2l5-.7z"/></svg>',
  chev: '<svg viewBox="0 0 8 12" width="6" height="10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 1l5 5-5 5"/></svg>',
  chevUp: '<svg viewBox="0 0 12 8" width="10" height="6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 7l5-5 5 5"/></svg>',
  chevDown: '<svg viewBox="0 0 12 8" width="10" height="6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 1l5 5 5-5"/></svg>',
  check: '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5l3.5 3.5 6.5-7"/></svg>',
  note: '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
  folder: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z"/></svg>',
};
function icon(name, style) {
  const s = document.createElement('span');
  s.style.display = 'inline-flex';
  s.style.alignItems = 'center';
  s.style.justifyContent = 'center';
  s.style.lineHeight = '0';
  if (style) Object.assign(s.style, style);
  s.innerHTML = IC[name] || '';
  return s;
}

function backBtn(label, onclick) {
  const b = el('button', {
    onclick,
    style: { background: 'none', border: 'none', cursor: 'pointer', color: T.accent, fontSize: '14px', fontWeight: '600', padding: '0 0 16px', minHeight: '44px', display: 'flex', alignItems: 'center', gap: '4px' }
  });
  b.appendChild(icon('back'));
  b.appendChild(document.createTextNode(' ' + label));
  return b;
}

// --- Data ---
const SOUND_CATEGORIES = {
  'Basics': ['Water', 'White Noise', 'Ocean', 'Rain', 'Wind', 'Crickets', 'Heartbeat', 'Dryer', 'Birds', 'Brahms', 'Twinkle', 'Rock-a-bye'],
  'Noise': ['Brown Noise', 'Brown Noise 2', 'Pink Noise', 'Pink Noise 2', 'Pink Noise 2 (2021)', 'Soft White Noise', 'White Noise (2019)'],
  'Nature': ['Beach', 'Beach Ambience', 'Calm Ocean', 'Calm Sea', 'Campfire', 'Campfire Lake 2', 'Cascading Waterfalls',
    'Crashing Ocean Waves', 'Forest Ambience', 'Forest Lake', 'Forest Lake (2022)', 'Forest Rain', 'Forest Song',
    'Forest Waterfall', 'Frozen Rain', 'Lazy River', 'Mid Distance Waves', 'Mighty River', 'Morning River',
    'Mountain Alps', 'Mountain Stream', 'Mountain Waterfall', 'Raging Sea', 'River Creek', 'Sea Waves', 'Sea Wind',
    'Small Waterfall', 'Sunny Beach', 'Swamp', 'Water Seawaves', 'Wide River', 'Wild River'],
  'Rain': ['Heavy Rain', 'Light Rain', 'Rain Canvas', 'Rain Car', 'Rain Lake', 'Rain Leaves', 'Rain On Metal Roof',
    'Rain Roof', 'Rainstorm', 'Spring Rain', 'Steady Rain', 'Tropical Rain', 'Urban Rain'],
  'Wind & Storm': ['Arctic Wind', 'Blizzard', 'Isolated Thunder', 'Sand Storm', 'Snowstorm', 'Thunderstorm',
    'Thunderstorm Wind', 'Wind City Park', 'Wind Tent'],
  'Birds & Night': ['Birds Chirping', 'Birds City Park', 'Cartoon Bird', 'Morning Birds', 'Owl', 'Sparrows Tweeting',
    'Summer Night', 'Summer Night 2', 'Village Birds', 'Warm Winter Night', 'Woodland Birds', 'Night Tranquility'],
  'Machines': ['AC Fan', 'Airplane', 'Airplane Cabin', 'Crowd', 'Dishwasher', 'Fan', 'Fan Noise', 'Hair Dryer',
    'Hair Dryer 2', 'Highway', 'Industrial Vacuum Cleaner', 'Inside Train', 'Loud Fan Noise', 'Shower',
    'Vacuum', 'Vacuum Cleaner', 'Washer', 'Water Sprinkler'],
  'Music & Bells': ['Bamboo Wind Chimes', 'Bells', 'Big Singing Bowl', 'Big Singing Bowl (2020)', 'Chinese Bell',
    'Chimes A', 'Chimes B', 'Forged Singing Bowl', 'Large Bamboo Wind Chimes', 'Low Singing Bowl',
    'Medium Singing Bowl', 'Old Clock Chimes', 'Quiet Singing Bowl', 'Thin Singing Bowl', 'Tibetan Bells',
    'Tibetan Singing Bowl', 'Wind Chimes', 'Wooden Wind Chimes', 'Zen Alarm'],
  'Meditation': ['Breathe With Light Exhale', 'Breathe With Light Inhale', 'Breathe With Light Pause',
    'Breathing With Light Count', 'Breathing With Light No Count', 'Eternal Space', 'Ethnic Atmosphere',
    'Meditation Background', 'Meditative Flute'],
  'Alarms': ['Alarm Beep', 'Alarm Ring', 'Alarm Signal'],
  'Heartbeat': ['Heartbeat 75', 'Heartbeat 90', 'Heartbeat 105', 'Heartbeat Blood Pumping', 'Mom Heartbeat'],
  'Fire': ['Fireplace', 'Fireplace (2020)'],
  'Bedtime Stories': ['The Storybook of Science', 'The Story of My Life', 'Rizals Own Story',
    'Adventures of Pinocchio', 'Alices Adventures in Wonderland', 'Andersens Fairy Tales',
    'The Jungle Book', 'Peter Pan', 'The Velveteen Rabbit', 'Aesops Fables',
    'The Wind in the Willows', 'Black Beauty', 'The Secret Garden',
    'A Christmas Carol', 'The Happy Prince', 'Grimms Fairy Tales',
    'The Little Prince', 'Winnie the Pooh', 'The Tale of Peter Rabbit', 'Thumbelina']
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

const DISPLAY_MODES = ['Clock', 'Bunny', 'Ticker', 'Text', 'Talk', 'Custom', 'Zzz', 'Twinkle', 'Moon',
  'Sunrise', 'Rain', 'Waves', 'Fish', 'Heartbeat', 'Snake', 'Peekaboo', 'Pac-Man', 'Fireworks', 'Dance', 'Equalizer'];
const DISPLAY_LABELS = { 'Pac-Man': 'Dot Eater', 'Zzz': 'Sleepy', 'Text': 'Still text', 'Ticker': 'Moving text' };
const EFFECT_LABELS = { 'None': 'Steady', 'Audio Reactive': 'Moves with sound', 'Beat': 'Pulses with music' };

// Never red or orange (night rule). "Bedtime" is what the schedule does at bedtime (unhatched.yaml, schedule_bedtime).
// A scene without a sound leaves the volume alone: with volume 0 the next sound would be silent.
const DEFAULT_SCENES = [
  { name: 'Bedtime', volume: 25, sound: 'White Noise', clockDisplay: false,
    light: { on: true, brightness: 15, r: 255, g: 77, b: 140, effect: 'None' } },
  { name: 'Nap', volume: 20, sound: 'Rain', clockDisplay: false,
    light: { on: true, brightness: 8, r: 180, g: 130, b: 255, effect: 'None' } },
  { name: 'Wake Up', sound: 'Off', display: 'Clock', clockDisplay: true,
    light: { on: true, brightness: 60, white: true, effect: 'None' } },
  { name: 'Night Light', sound: 'Off',
    light: { on: true, brightness: 5, white: true, effect: 'None' } },
  { name: 'All Off', sound: 'Off', light: { on: false } },
];

// --- Navigation ---
function openOverlay(id, backLabel) {
  if (overlayStack.length && overlayStack[overlayStack.length - 1].id === id) return;
  if (id === 'sounds') soundSearch = '';
  overlayStack.push({ id });
  window.scrollTo(0, 0);
  updateUI();
}
function closeOverlay() {
  if (overlayStack.length) overlayStack.pop();
  window.scrollTo(0, 0);
  updateUI();
}

// ============================================================
//  TIME ZONE
// ============================================================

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
function timeZoneCard() {
  const tz = state['text-time_zone'];
  if (!tz) return null;
  const mine = phoneTimeZone();
  if (tz.value === mine) return null;
  return card(
    el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '6px' }}, 'Is the clock right?'),
    el('div', { style: { fontSize: '13px', color: T.dim, lineHeight: '1.5', marginBottom: '10px' }},
      'The Hatch may be set to another time zone than this phone. The clock and the bedtime follow it.'),
    btn("Use this phone's time zone", () => apiPost(`text/time_zone/set?value=${encodeURIComponent(mine)}`)));
}

// ============================================================
//  HOME: the lamp
// ============================================================

// Built once and then changed in place, so that the light can fade and a slider stays under the finger. The lamp is drawn
// here; pictures of it (body, glow, floor) can take the place of this drawing without touching the rest.
// Measured on photographs of the real one (true height 100: 48 wide at the shoulder, 64 at the seam, which lies at 79; foot
// 48.5) and drawn as seen from about nine degrees above: flat top with the speaker's grille, one unbroken outline, the
// seam the front half of an ellipse. No clock window: the digits are white light through the plastic of the base.
const SHADE = 'M-1.4 317.8C1.1 291.3 3.8 268.5 5.3 245.8L29.0 35.3C29.5 22.0 35.0 12.2 55.0 7.2C82 4.4 102 4 120 4S178 6.0 185.0 7.2C205.0 12.2 210.5 22.0 211.0 35.3L234.7 245.8C236.2 268.5 238.9 291.3 241.4 317.8A121.4 19.0 0 0 1 -1.4 317.8Z';
const BASE_SHAPE = 'M-1.4 317.8A121.4 19.0 0 0 0 241.4 317.8C241.7 336.8 241.2 348.2 239.6 361.4C236.9 386.1 218.0 401.7 190 406.9C168 410.7 144 411.7 120 411.7C96 411.7 72 410.7 50 406.9C22.0 401.7 3.1 386.1 0.4 361.4C-1.2 348.2 -1.7 336.8 -1.4 317.8Z';
const SEAM = 'M-1.4 317.8A121.4 19.0 0 0 0 241.4 317.8';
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
const LAMP_SVG = `<svg aria-hidden="true" viewBox="0 0 240 412"><defs>
  <linearGradient id="l-shade" x1="0" x2="1"><stop offset="0" stop-color="#8f8a93"/><stop offset=".1" stop-color="#aaa5ad"/><stop offset=".4" stop-color="#c9c4cb"/><stop offset=".85" stop-color="#aba6ae"/><stop offset="1" stop-color="#86818a"/></linearGradient>
  <linearGradient id="l-base" x1="0" x2="1"><stop offset="0" stop-color="#8a858e"/><stop offset=".12" stop-color="#a9a4ac"/><stop offset=".42" stop-color="#c0bbc2"/><stop offset=".86" stop-color="#a39ea6"/><stop offset="1" stop-color="#7d7881"/></linearGradient>
  <linearGradient id="l-under" x1="0" y1="0" x2="0" y2="1"><stop offset=".6" stop-opacity="0"/><stop offset="1" stop-opacity=".42"/></linearGradient>
  <linearGradient id="l-in" x1="0" x2="1"><stop class="tint" offset="0" stop-opacity=".82"/><stop class="tint" offset=".14"/><stop class="tint" offset=".86"/><stop class="tint" offset="1" stop-opacity=".82"/></linearGradient>
  <linearGradient id="l-hot" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".12"/><stop offset=".45" stop-color="#fff" stop-opacity=".22"/><stop offset=".8" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="#fff" stop-opacity=".5"/></linearGradient>
  <linearGradient id="l-spill" x1="0" y1="0" x2="0" y2="1"><stop class="tint" offset="0" stop-opacity=".5"/><stop class="tint" offset=".4" stop-opacity=".12"/><stop class="tint" offset="1" stop-opacity="0"/></linearGradient>
  <linearGradient id="l-mesh" x1="0" x2="1"><stop offset="0" stop-color="#8b8890"/><stop offset=".35" stop-color="#d0cdd3"/><stop offset=".6" stop-color="#b0adb5"/><stop offset="1" stop-color="#7f7c84"/></linearGradient>
  <radialGradient id="l-pool"><stop class="tint" offset="0" stop-opacity=".55"/><stop class="tint" offset="1" stop-opacity="0"/></radialGradient>
  <filter id="l-soft" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="5"/></filter><filter id="l-glow" x="-30%" y="-60%" width="160%" height="220%"><feGaussianBlur stdDeviation="2.200"/></filter></defs>
  <ellipse class="pool" cx="120" cy="396" rx="230" ry="42" fill="url(#l-pool)"/><ellipse cx="120" cy="401" rx="98" ry="9" opacity=".75" filter="url(#l-soft)"/>
  <path d="${BASE_SHAPE}" fill="url(#l-base)"/><path d="${BASE_SHAPE}" fill="url(#l-under)"/><path class="in" d="${BASE_SHAPE}" fill="url(#l-spill)"/>
  <path d="${SHADE}" fill="url(#l-shade)"/><path class="in" d="${SHADE}" fill="url(#l-in)"/><path class="in" d="${SHADE}" fill="url(#l-hot)"/>
  <path d="${SEAM}" fill="none" stroke="#000" stroke-opacity=".2" stroke-width="1.200"/>
  <ellipse cx="120" cy="18.2" rx="77.2" ry="12.0" fill="none" stroke="#000" stroke-opacity=".12" stroke-width=".800"/>
  <ellipse cx="120" cy="18.2" rx="70.2" ry="11.0" fill="#4a474f"/><ellipse cx="120" cy="18.2" rx="66.7" ry="10.4" fill="url(#l-mesh)"/>
  <g fill="none" stroke="#000" stroke-opacity=".22" stroke-width=".700">${[60, 52, 44, 36, 28, 20, 12].map(r => `<ellipse cx="120" cy="18.2" rx="${r}" ry="${(r * 0.156).toFixed(2)}"/>`).join('')}</g>
  <g class="digits" transform="translate(120 369.5) scale(1.02)" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"><g opacity=".7" filter="url(#l-glow)"></g><g></g></g></svg>`;
const HOME_COLOURS = ['Bedtime Pink', 'Lavender', 'Sky Blue', 'Seafoam', 'Mint', 'Warm White'].map(n => LIGHT_PRESETS.find(p => p.name === n));
const PLAY_ICON = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="currentColor"><path d="M6 3.5v15L19 11z"/></svg>';
const PAUSE_ICON = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="currentColor"><rect x="4" y="3" width="5" height="16" rx="1.5"/><rect x="13" y="3" width="5" height="16" rx="1.5"/></svg>';
let home = null;

function lampLight() {
  const l = state['light-light'];
  return { on: !!l && l.state === 'ON', level: l && l.brightness !== undefined ? l.brightness : 0, colour: l ? l.color : WARM_WHITE, white: !!l && l.isWhite };
}
function presetPath(p) { return `light/light/turn_on?${p.mode === 'white' ? 'white_value=255' : `r=${p.r}&g=${p.g}&b=${p.b}`}`; }
function clockTime(hhmm) {
  const [h, m] = String(hhmm || '').split(':').map(Number);
  return isNaN(m) ? '' : new Date(2000, 0, 1, h, m).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

function buildHome() {
  const n = el('main', { class: 'home' });
  n.innerHTML = `<div class="room"><div class="wall"></div></div>
    <header><h1></h1><button class="plain gear" aria-label="Settings"><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg></button></header>
    <div class="notice"></div>
    <div class="stage"><div class="lamp">${LAMP_SVG}<button class="tap"></button><button class="clock" aria-label="Clock"></button></div></div>
    <div class="colours"></div>
    <label><span>Light</span><input class="bright" type="range" min="1" max="100"><output></output></label>
    <div class="sound"><button class="play"></button><button class="plain what"><b></b><span></span></button></div>
    <label><span>Volume</span><input class="vol" type="range" min="0" max="100"><output></output></label>
    <div class="scenes"></div>
    <button class="plain night"></button>`;
  const q = c => n.querySelector(c);
  q('.gear').onclick = () => openOverlay('settings');
  q('.tap').onclick = () => apiPost(`light/light/turn_${lampLight().on ? 'off' : 'on'}`);
  q('.clock').onclick = () => openOverlay('display');
  q('.what').onclick = () => { const np = nowPlaying(); openOverlay(np && np.kind === 'spotify' ? 'music' : 'sounds'); };
  q('.night').onclick = () => openOverlay('schedule');
  HOME_COLOURS.forEach(p => {
    const b = el('button', { 'aria-label': p.name, title: p.name, onclick: () => apiPost(presetPath(p)) }, el('i', { style: { background: lightCss(p.mode ? { white: true } : p) }}));
    q('.colours').appendChild(b);
  });
  q('.colours').appendChild(el('button', { 'aria-label': 'More colours and effects', title: 'More colours and effects', onclick: () => openOverlay('light') },
    el('span', { style: { fontSize: '28px', fontWeight: '300', lineHeight: '1' }}, '+')));
  // The lamp on the page follows the finger; the lamp in the room follows when the finger lets go.
  const bright = q('.bright'), vol = q('.vol');
  bright.oninput = () => showLight(Number(bright.value) / 100, true);
  bright.onchange = () => apiPost(`light/light/turn_on?brightness=${Math.max(1, Math.round(bright.value * 2.55))}`);
  vol.oninput = () => { vol.nextElementSibling.textContent = `${vol.value}%`; };
  vol.onchange = () => apiPost(`number/volume/set?value=${vol.value}`);

  function showLight(level, on) {
    n.style.setProperty('--glow', on ? 0.3 + 0.7 * level : 0);
    n.style.setProperty('--inside', on ? 0.45 + 0.55 * level : 0);
    bright.nextElementSibling.textContent = on ? `${Math.max(1, Math.round(level * 100))}%` : 'Off';
  }
  function update() {
    const l = lampLight(), np = nowPlaying(), sound = state['select-sound'];
    q('h1').textContent = deviceName || 'Your Hatch';
    const tz = timeZoneCard(); q('.notice').replaceChildren(...(tz ? [tz] : []));
    n.style.setProperty('--lamp', `${l.colour.r},${l.colour.g},${l.colour.b}`);
    if (!(dragging && document.activeElement === bright)) {
      showLight(l.level, l.on);
      bright.value = Math.max(1, Math.round(l.level * 100));
    }
    q('.tap').setAttribute('aria-label', l.on ? 'Turn the light off' : 'Turn the light on');
    [...q('.colours').children].forEach((b, i) => {
      const p = HOME_COLOURS[i];
      if (p) b.setAttribute('aria-pressed', String(l.on && (p.mode ? l.white : !l.white && ['r', 'g', 'b'].every(c => Math.abs(p[c] - l.colour[c]) < 6))));
    });
    const clockOn = (state['switch-clock_display'] || {}).state === 'ON', face = (state['select-display'] || {}).value;
    const now = new Date();
    const digits = !clockOn ? '' : clockDigits(face === 'Clock' ? `${now.getHours() % 12 || 12}:${String(now.getMinutes()).padStart(2, '0')}` : '...');
    if (q('.digits').dataset.now !== digits) { q('.digits').dataset.now = digits; [...q('.digits').children].forEach(g => { g.innerHTML = digits; }); }

    const last = loadRecentSounds()[0] || 'Water', spotify = np && np.kind === 'spotify';
    q('.play').innerHTML = np ? PAUSE_ICON : PLAY_ICON;
    q('.play').style.visibility = spotify ? 'hidden' : 'visible';
    q('.play').setAttribute('aria-label', np ? 'Stop the sound' : `Play ${last}`);
    q('.play').onclick = () => apiPost(!np ? `select/sound/set?option=${encodeURIComponent(last)}` : np.kind === 'sound' ? 'select/sound/set?option=Off' : 'text/card_play/set?value=STOP');
    q('.what b').textContent = np ? np.text : last;
    q('.what span').textContent = spotify ? 'from Spotify' : np ? 'Choose another sound' : 'Not playing. Choose a sound';
    const v = state['number-volume'];
    if (v && !(dragging && document.activeElement === vol)) { vol.value = v.value; vol.nextElementSibling.textContent = `${Math.round(Number(v.value))}%`; }

    const own = loadScenes(), names = new Set(own.map(x => x.name)), chosen = activeScene && !sceneDrifted() ? activeScene.name : '';
    q('.scenes').replaceChildren(...[...DEFAULT_SCENES.filter(d => !names.has(d.name)), ...own].map(x =>
      el('button', { 'aria-pressed': String(x.name === chosen), onclick: () => applyScene(x) }, x.name)));
    const on = (state['switch-schedule'] || {}).state === 'ON', bed = clockTime((state['time-bedtime'] || {}).value), up = clockTime((state['time-wake_time'] || {}).value);
    q('.night').replaceChildren(...(on && bed ? ['Bedtime ', el('b', null, bed), ', up at ', el('b', null, up)] : ['Set a bedtime']).map(x => typeof x === 'string' ? document.createTextNode(x) : x));
  }
  return { node: n, update };
}

// ============================================================
//  SOUNDS TAB
// ============================================================

function soundsTab() {
  const sound = findEntity('select', 'sound');
  const vol = findEntity('number', 'volume');
  const cur = sound ? sound.value : 'Off';
  const options = (sound && sound.option) || [];
  const onAccent = T.dark ? T.bg : '#fff';
  if (!window._soundCatOpen) window._soundCatOpen = {};
  const play = name => apiPost(`select/sound/set?option=${encodeURIComponent(name)}`);

  function chip(name) {
    const active = name === cur;
    return el('button', { onclick: () => play(name), style: {
      background: active ? T.accent : T.surface2, color: active ? onAccent : T.text,
      border: `1px solid ${active ? T.accent : T.border}`, borderRadius: '10px', padding: '10px 16px', cursor: 'pointer',
      fontSize: '13px', fontWeight: active ? '700' : '400', whiteSpace: 'nowrap', flexShrink: '0', minHeight: '44px'
    }}, name);
  }
  function chipRow(title, names) {
    const known = names.filter(n => options.includes(n));
    if (!known.length) return null;
    return el('div', { style: { marginBottom: '12px' }},
      el('div', { style: { fontSize: '13px', fontWeight: '700', color: T.dim, marginBottom: '6px' }}, title),
      el('div', { style: { display: 'flex', gap: '8px', overflowX: 'auto', paddingBottom: '4px' }}, ...known.map(chip)));
  }
  function smallButton(name, label, color, onclick) {
    const b = el('button', { onclick, title: label, 'aria-label': label, style: {
      width: '44px', height: '44px', background: 'none', border: 'none', cursor: 'pointer', color, padding: '0',
      display: 'flex', alignItems: 'center', justifyContent: 'center'
    }}, icon(name, { transform: 'scale(1.3)' }));
    return b;
  }
  function tile(name) {
    const active = name === cur, fav = loadFavSounds().includes(name), previewing = previewingSound === name;
    return el('div', { style: {
      background: active ? T.accent : T.surface2, border: `1px solid ${active ? T.accent : T.border}`,
      borderRadius: '10px', overflow: 'hidden', display: 'flex', flexDirection: 'column'
    }},
      el('button', { onclick: () => { stopPreview(); play(name); }, style: {
        background: 'none', color: active ? onAccent : T.text, border: 'none', padding: '10px 6px 2px', cursor: 'pointer',
        fontSize: '13px', fontWeight: active ? '700' : '400', textAlign: 'center', flex: '1', minHeight: '44px', lineHeight: '1.2'
      }}, name),
      el('div', { style: { display: 'flex', justifyContent: 'space-between' }},
        smallButton(previewing ? 'stop' : 'play', previewing ? `Stop ${name} on this phone` : `Listen to ${name} on this phone`,
          active ? onAccent : (previewing ? T.accent : T.dim), () => previewSound(name)),
        smallButton(fav ? 'starOn' : 'starOff', fav ? `Remove ${name} from favourites` : `Add ${name} to favourites`,
          active ? onAccent : (fav ? T.accent : T.dim), () => { toggleFav(name); updateUI(); })));
  }
  function list() {
    const filter = soundSearch.trim().toLowerCase();
    const groups = Object.entries(SOUND_CATEGORIES).map(([title, names]) => {
      const available = names.filter(n => options.includes(n));
      const shown = filter ? available.filter(n => n.toLowerCase().includes(filter)) : available;
      if (!shown.length) return null;
      const open = !!window._soundCatOpen[title] || !!filter, hasActive = available.includes(cur);
      return el('div', { style: { marginBottom: '2px', borderBottom: `1px solid ${T.border}` }},
        el('button', { 'aria-expanded': open ? 'true' : 'false',
          onclick: () => { window._soundCatOpen[title] = !open; updateUI(); },
          style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', padding: '12px 0',
            background: 'none', border: 'none', cursor: 'pointer', minHeight: '48px', fontFamily: 'inherit' }},
          el('span', { style: { fontSize: '14px', fontWeight: '700', color: hasActive ? T.accent : T.text }},
            title + (hasActive && !filter ? `: ${cur}` : '')),
          icon(open ? 'chevUp' : 'chevDown', { color: T.dim })),
        open ? el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(104px, 1fr))', gap: '8px', paddingBottom: '12px' }},
          ...shown.map(tile)) : null);
    }).filter(Boolean);
    if (!groups.length && filter) return [el('div', { style: { fontSize: '14px', color: T.dim, padding: '12px 0' }}, 'No sound with that name.')];
    return groups;
  }

  const listHost = el('div', null, ...list());
  return el('div', null,
    card(slider('Volume', vol ? Number(vol.value) : 40, 0, 100, '%', v => apiPost(`number/volume/set?value=${v}`))),
    cur !== 'Off' ? el('div', { style: { marginBottom: '12px' }}, btn('Turn the sound off', () => play('Off'), T.surface2)) : null,
    chipRow('Favourites', loadFavSounds()),
    chipRow('Recently played', loadRecentSounds()),
    el('input', {   // typing redraws the list only, so the keyboard stays open
      type: 'search', value: soundSearch, placeholder: 'Search sounds', 'aria-label': 'Search sounds',
      style: { width: '100%', background: T.surface, border: `1px solid ${T.border}`, borderRadius: '12px', marginBottom: '8px',
        padding: '12px 14px', fontSize: '16px', color: T.text, fontFamily: 'inherit' },
      oninput: function() { soundSearch = this.value; listHost.replaceChildren(...list()); }
    }),
    listHost);
}

// ============================================================
//  SCHEDULE TAB
// ============================================================


// ============================================================
//  SETTINGS TAB
// ============================================================

function settingsTab() {
  const toddlerLock = findEntity('switch', 'toddler_lock');
  const lockOn = toddlerLock && toddlerLock.state === 'ON';

  const rows = [
    { id: 'scenes', label: 'Scenes', desc: () => { const s = loadScenes(); return s.length ? `${s.length} saved on this phone` : ''; }},
    { id: 'music', label: 'Spotify and memory card', desc: () => '' },
    { id: 'wifi', label: 'Wi-Fi', desc: () => signalWord() },
    { id: 'buttons', label: 'Buttons', desc: () => lockOn ? 'Locked' : '' },
    { id: 'device', label: 'Updates and device', desc: () => updateAvailable() ? 'Update ready' : '' },
  ];

  return el('div', null,
    toddlerLock ? card(
      toggle('Toddler Lock', lockOn, on => apiPost(`switch/toddler_lock/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '12px', color: T.dim }},
        lockOn ? 'Touch ring, volume, and brightness buttons disabled.' : 'All buttons active.')
    ) : null,

    el('div', { style: { background: T.surface, borderRadius: T.r, overflow: 'hidden' }},
      ...rows.map((row, i) => el('button', {
        onclick: () => openOverlay(row.id, 'Settings'),
        style: {
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%',
          padding: '15px 16px', background: 'transparent', border: 'none',
          borderBottom: i < rows.length - 1 ? `1px solid ${T.border}` : 'none',
          cursor: 'pointer', textAlign: 'left'
        }
      },
        el('span', { style: { fontSize: '15px', fontWeight: '600', color: T.text }}, row.label),
        el('span', { style: { display: 'flex', alignItems: 'center', gap: '8px' }},
          el('span', { style: { fontSize: '13px', color: T.dim }}, row.desc()),
          icon('chev', { color: T.dim })
        )
      ))
    )
  );
}

// ============================================================
//  SCENE FUNCTIONS
// ============================================================

function lightCss(l) { return l.white ? '#ffecd2' : `rgb(${l.r},${l.g},${l.b})`; }
function lightPath(l) {
  if (!l.on) return 'light/light/turn_off';
  const colour = l.white ? 'white_value=255' : `r=${l.r}&g=${l.g}&b=${l.b}`;
  return `light/light/turn_on?brightness=${Math.max(1, Math.round(l.brightness * 2.55))}&${colour}&effect=${encodeURIComponent(l.effect || 'None')}`;
}
function captureCurrentState() {
  const vol = findEntity('number', 'volume');
  const sound = findEntity('select', 'sound');
  const light = findEntity('light', 'light');
  const display = findEntity('select', 'display');
  const clockDisp = findEntity('switch', 'clock_display');
  return {
    volume: vol ? Number(vol.value) : 40,
    sound: sound ? sound.value : 'Off',
    light: light ? { on: light.state === 'ON', brightness: Math.round((light.brightness || 0) * 100), white: !!light.isWhite,
      r: light.color.r, g: light.color.g, b: light.color.b, effect: light.effect || 'None' } : null,
    display: display ? display.value : 'Clock',
    clockDisplay: clockDisp ? clockDisp.state === 'ON' : true
  };
}

// One command after the other, and the scene counts as chosen only when all of them arrived.
async function applyScene(scene) {
  const steps = [];
  if (scene.sound && scene.sound !== 'Off' && scene.volume !== undefined) steps.push(`number/volume/set?value=${scene.volume}`);
  if (scene.light) steps.push(lightPath(scene.light));
  if (scene.sound) steps.push(`select/sound/set?option=${encodeURIComponent(scene.sound)}`);
  if (scene.display) steps.push(`select/display/set?option=${encodeURIComponent(scene.display)}`);
  if (scene.clockDisplay !== undefined) steps.push(`switch/clock_display/turn_${scene.clockDisplay ? 'on' : 'off'}`);
  for (const step of steps) if (!await apiPost(step)) return;
  activeScene = scene;
  sceneAppliedAt = Date.now();
  setTimeout(refresh, 2100);
  updateUI();
}

function sceneDrifted() {
  if (!activeScene) return false;
  if (Date.now() - sceneAppliedAt < 2000) return false;
  const cur = captureCurrentState();
  const sc = activeScene;
  if (sc.volume !== undefined && sc.sound !== 'Off' && Math.abs(cur.volume - sc.volume) > 2) return true;
  if (sc.sound && cur.sound !== sc.sound) return true;
  if (sc.display && cur.display !== sc.display) return true;
  if (sc.clockDisplay !== undefined && cur.clockDisplay !== sc.clockDisplay) return true;
  if (sc.light) {
    const cl = cur.light;
    if (!cl) return true;
    if (sc.light.on !== cl.on) return true;
    if (sc.light.on && cl.on) {
      if (Math.abs((sc.light.brightness || 50) - cl.brightness) > 3) return true;
      if (!!sc.light.white !== !!cl.white) return true;
      if (!sc.light.white && ['r', 'g', 'b'].some(c => Math.abs(sc.light[c] - cl[c]) > 10)) return true;
    }
  }
  return false;
}

function saveSceneFromCurrent(name) {
  const cur = captureCurrentState();
  cur.name = name;
  const scenes = loadScenes();
  const existing = scenes.findIndex(s => s.name === name);
  if (existing >= 0) scenes[existing] = cur;
  else scenes.push(cur);
  saveScenes(scenes);
  activeScene = cur;
  updateUI();
}

function openSceneEditor(scene, backLabel) {
  editingScene = JSON.parse(JSON.stringify(scene));
  editingScene._srcName = scene.name;
  editingScene._isDefault = DEFAULT_SCENES.some(d => d.name === scene.name) && !loadScenes().some(s => s.name === scene.name);
  openOverlay('sceneEdit', backLabel || 'Back');
}

function sceneEditView() {
  if (!editingScene) return el('div', null, el('div', { style: { color: T.dim }}, 'No scene selected'));
  const sc = editingScene;
  const sound = findEntity('select', 'sound');
  const soundOpts = sound && sound.option ? sound.option : ['Off'];

  function field(label, content) {
    return el('div', { style: { marginBottom: '14px' }},
      el('div', { style: { fontSize: '11px', color: T.dim, marginBottom: '4px' }}, label),
      content
    );
  }

  const nameInp = el('input', { type: 'text', value: sc.name, style: {
    width: '100%', boxSizing: 'border-box', background: T.surface2, border: `1px solid ${T.border}`,
    borderRadius: '10px', padding: '10px 12px', fontSize: '15px', fontWeight: '600', color: T.text, fontFamily: 'inherit'
  }});
  nameInp.addEventListener('input', () => { sc.name = nameInp.value; });

  return el('div', null,
    el('div', { style: { fontSize: '16px', fontWeight: '700', color: T.text, marginBottom: '16px' }}, 'Edit Scene'),

    card(
      field('Name', nameInp),

      field('Sound', selectInput(sc.sound || 'Off', soundOpts, v => { sc.sound = v; })),

      field('Volume', slider(null, sc.volume || 0, 0, 100, '%', v => { sc.volume = v; })),

      field('Clock face', selectInput(sc.display || 'Clock', DISPLAY_MODES, v => { sc.display = v; }, DISPLAY_LABELS)),

      field('Clock', el('div', { style: { display: 'flex', gap: '8px' }},
        ...['On', 'Off'].map(v => el('button', {
          onclick: () => { sc.clockDisplay = v === 'On'; updateUI(); },
          style: {
            background: (sc.clockDisplay ? 'On' : 'Off') === v ? T.accent : T.surface2,
            color: (sc.clockDisplay ? 'On' : 'Off') === v ? T.bg : T.text,
            border: `1px solid ${(sc.clockDisplay ? 'On' : 'Off') === v ? T.accent : T.border}`,
            borderRadius: '22px', padding: '5px 22px', cursor: 'pointer', fontSize: '14px', fontWeight: '600', minHeight: '44px'
          }
        }, v))
      ))
    ),

    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Light'),
      el('div', { style: { display: 'flex', gap: '8px', marginBottom: '12px' }},
        ...['On', 'Off'].map(v => el('button', {
          onclick: () => {
            if (!sc.light) sc.light = { on: true, brightness: 30, r: 255, g: 77, b: 140, effect: 'None' };
            sc.light.on = v === 'On';
            updateUI();
          },
          style: {
            background: (sc.light && sc.light.on ? 'On' : 'Off') === v ? T.accent : T.surface2,
            color: (sc.light && sc.light.on ? 'On' : 'Off') === v ? T.bg : T.text,
            border: `1px solid ${(sc.light && sc.light.on ? 'On' : 'Off') === v ? T.accent : T.border}`,
            borderRadius: '22px', padding: '5px 22px', cursor: 'pointer', fontSize: '14px', fontWeight: '600', minHeight: '44px'
          }
        }, v))
      ),
      sc.light && sc.light.on ? el('div', null,
        field('Brightness', slider(null, sc.light.brightness || 50, 1, 100, '%', v => { sc.light.brightness = v; })),
        field('Color', el('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '6px' }},
          ...LIGHT_PRESETS.map(p => {
            const white = p.mode === 'white', bg = lightCss(white ? { white } : p);
            const isSel = white ? !!sc.light.white : !sc.light.white && sc.light.r === p.r && sc.light.g === p.g && sc.light.b === p.b;
            return el('button', {
              title: p.name, 'aria-label': p.name,
              onclick: () => { sc.light.white = white; if (!white) { sc.light.r = p.r; sc.light.g = p.g; sc.light.b = p.b; } updateUI(); },
              style: {
                width: '44px', height: '44px', borderRadius: '50%', background: bg, cursor: 'pointer',
                border: isSel ? '3px solid ' + T.text : '2px solid ' + T.border
              }
            });
          })
        ))
      ) : null
    ),

    el('div', { style: { display: 'flex', gap: '8px', marginBottom: '12px' }},
      btn('Save', () => {
        const name = sc.name.trim();
        if (!name) return;
        const scenes = loadScenes();
        const entry = { name, volume: sc.volume, sound: sc.sound, display: sc.display, clockDisplay: sc.clockDisplay, light: sc.light };
        const existing = scenes.findIndex(s => s.name === sc._srcName);
        if (existing >= 0) { scenes[existing] = entry; }
        else scenes.push(entry);
        saveScenes(scenes);
        activeScene = entry;
        editingScene = null;
        closeOverlay();
      }, T.accent, { flex: '1', padding: '12px', fontSize: '14px', fontWeight: '700' }),

      btn('Apply', () => {
        applyScene(sc);
        editingScene = null;
        closeOverlay();
      }, T.surface, { flex: '1', padding: '12px', fontSize: '14px', fontWeight: '700', color: T.text, border: `1px solid ${T.border}` })
    ),

    !sc._isDefault ? el('div', { style: { textAlign: 'center' }},
      el('button', {
        onclick: () => {
          const scenes = loadScenes();
          const idx = scenes.findIndex(s => s.name === sc._srcName);
          if (idx >= 0) { scenes.splice(idx, 1); saveScenes(scenes); }
          if (activeScene && activeScene.name === sc._srcName) { activeScene = null; }
          editingScene = null;
          closeOverlay();
        },
        style: { background: 'none', border: 'none', cursor: 'pointer', color: T.err, fontSize: '13px', padding: '8px 16px' }
      }, 'Delete scene')
    ) : null
  );
}

function scenesSettings() {
  const custom = loadScenes();
  const customNames = new Set(custom.map(s => s.name));

  function sceneRow(s, isDefault) {
    const desc = [s.sound !== 'Off' ? s.sound : null, s.light && s.light.on ? `Light ${s.light.brightness}%` : null, s.sound !== 'Off' && s.volume !== undefined ? `Volume ${s.volume}%` : null].filter(Boolean).join(', ');
    return el('div', { style: {
      display: 'flex', alignItems: 'center', gap: '10px', padding: '12px',
      background: T.surface2, borderRadius: '12px', marginBottom: '8px'
    }},
      el('div', { style: { flex: '1', minWidth: '0', cursor: 'pointer' }, onclick: () => openSceneEditor(s, 'Scenes') },
        el('div', { style: { fontWeight: '700', fontSize: '14px', color: T.text, marginBottom: '2px' }},
          s.name),
        el('div', { style: { fontSize: '11px', color: T.dim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}, desc)
      ),
      btn('Edit', () => openSceneEditor(s, 'Scenes'), T.surface, { padding: '6px 14px', fontSize: '11px', color: T.text, border: `1px solid ${T.border}` })
    );
  }

  return el('div', null,
    card(
      el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '8px' }}, 'Tap a scene to change it. Changes are saved on this phone only.'),
      ...DEFAULT_SCENES.map(s => {
        const override = custom.find(c => c.name === s.name);
        return sceneRow(override || s, !override);
      }),
      custom.filter(s => !DEFAULT_SCENES.some(d => d.name === s.name)).length ? el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '8px', marginTop: '12px' }}, 'Your scenes') : null,
      ...custom.filter(s => !DEFAULT_SCENES.some(d => d.name === s.name)).map(s => sceneRow(s, false))
    ),
    el('div', { style: { textAlign: 'center', paddingTop: '4px' }},
      btn("Save what's on now as a scene", () => {
        const sc = { name: 'New Scene', ...captureCurrentState() };
        openSceneEditor(sc, 'Scenes');
      }, T.surface, { color: T.text, border: `1px solid ${T.border}`, fontSize: '13px', padding: '10px 20px' })
    )
  );
}

// ============================================================
//  DETAIL PAGES (used by overlays)
// ============================================================

function lightSettings() {
  const light = findEntity('light', 'light');
  const isOn = light && light.state === 'ON';
  const brightness = isOn && light.brightness !== undefined ? Math.round(light.brightness * 100) : 50;
  const r = light && light.color ? light.color.r : 255;
  const g = light && light.color ? light.color.g : 255;
  const b = light && light.color ? light.color.b : 255;
  const effect = light && light.effect ? light.effect : 'None';

  return el('div', null,
    card(
      toggle('Light', isOn, on => apiPost(`light/light/turn_${on ? 'on' : 'off'}`)),
      isOn ? slider('Brightness', brightness, 0, 100, '%', v => apiPost(`light/light/turn_on?brightness=${Math.max(1, Math.round(v * 2.55))}`)) : null
    ),
    isOn ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Colour'),
      el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px', marginBottom: '12px' }},
        ...LIGHT_PRESETS.map(p => {
          const bg = p.mode === 'white' ? 'linear-gradient(135deg, #fff5e6, #ffe8cc)' : `rgb(${p.r},${p.g},${p.b})`;
          return el('button', {
            onclick: () => apiPost(`light/light/turn_on?${p.mode === 'white' ? 'white_value=255' : `r=${p.r}&g=${p.g}&b=${p.b}`}`),
            style: {
              background: bg, border: `2px solid ${T.border}`, borderRadius: '12px', padding: '10px 4px',
              cursor: 'pointer', fontSize: '11px', fontWeight: '600',
              color: p.mode === 'white' || (p.r + p.g + p.b > 500) ? '#1b2838' : '#fff', textAlign: 'center', minHeight: '44px'
            }
          }, p.name);
        })
      ),
      el('div', { style: { display: 'flex', gap: '10px', alignItems: 'center' }},
        el('input', {
          type: 'color',
          value: `#${(r < 16 ? '0' : '') + r.toString(16)}${(g < 16 ? '0' : '') + g.toString(16)}${(b < 16 ? '0' : '') + b.toString(16)}`,
          style: { width: '40px', height: '32px', border: 'none', borderRadius: '8px', cursor: 'pointer', background: 'transparent' },
          onchange: function() { const cr = parseInt(this.value.slice(1,3),16), cg = parseInt(this.value.slice(3,5),16), cb = parseInt(this.value.slice(5,7),16); apiPost(`light/light/turn_on?r=${cr}&g=${cg}&b=${cb}`); }
        }),
        el('span', { style: { fontSize: '12px', color: T.dim }}, 'Custom')
      )
    ) : null,
    isOn ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Effect'),
      chipBar(['None', 'Audio Reactive', 'Beat'], effect, e => apiPost(`light/light/turn_on?effect=${encodeURIComponent(e)}`), EFFECT_LABELS),
      (effect === 'Audio Reactive' || effect === 'Beat') ? (() => {
        const parts = [];
        const sm = findEntity('number', 'reactive_smoothing');
        const dp = findEntity('number', 'reactive_depth');
        if (sm) parts.push(slider('Smoothing', Number(sm.value), 0, 100, '', v => apiPost(`number/reactive_smoothing/set?value=${v}`)));
        if (dp) parts.push(slider('Depth', Number(dp.value), 0, 100, '', v => apiPost(`number/reactive_depth/set?value=${v}`)));
        if (effect === 'Beat') {
          const se = findEntity('number', 'beat_sensitivity');
          const dc = findEntity('number', 'beat_decay');
          if (se) parts.push(slider('Sensitivity', Number(se.value), 0, 100, '', v => apiPost(`number/beat_sensitivity/set?value=${v}`)));
          if (dc) parts.push(slider('Fade', Number(dc.value), 40, 600, 'ms', v => apiPost(`number/beat_decay/set?value=${v}`)));
        }
        return el('div', { style: { marginTop: '4px' }}, ...parts);
      })() : null
    ) : null
  );
}

function displaySettings() {
  const display = findEntity('select', 'display');
  const face = findEntity('select', 'face');
  const clockDisp = findEntity('switch', 'clock_display');
  const displayText = findEntity('text', 'display_text');
  const displayMsg = findEntity('text', 'display_message');
  const currentMode = display ? display.value : 'Clock';

  return el('div', null,
    clockDisp ? card(toggle('Clock on', clockDisp.state === 'ON', on => apiPost(`switch/clock_display/turn_${on ? 'on' : 'off'}`))) : null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Clock face'),
      chipBar(DISPLAY_MODES, currentMode, m => apiPost(`select/display/set?option=${encodeURIComponent(m)}`), DISPLAY_LABELS)
    ),
    face && currentMode === 'Talk' ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Face'),
      chipBar(['Talk', 'Surprised', 'Happy', 'Wink'], face.value, f => apiPost(`select/face/set?option=${encodeURIComponent(f)}`))
    ) : null,
    currentMode === 'Ticker' && displayText ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Moving text'),
      textInput(displayText.value, 'Text to show', v => apiPost(`text/display_text/set?value=${encodeURIComponent(v)}`)),
      (() => { const sp = findEntity('number', 'ticker_speed'); return sp ? slider('Speed', Number(sp.value), 100, 1000, 'ms', v => apiPost(`number/ticker_speed/set?value=${v}`)) : null; })()
    ) : null,
    displayMsg ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Show a message once'),
      textInput('', 'Message', v => apiPost(`text/display_message/set?value=${encodeURIComponent(v)}`))
    ) : null
  );
}

// Slide through the day and see what the Hatch will do. Only a picture: it changes nothing.
let lookAt = null;
function dayPicture() {
  const minutes = oid => { const [h, m] = String((state[`time-${oid}`] || {}).value || '').split(':').map(Number); return isNaN(m) ? null : h * 60 + m; };
  const bed = minutes('bedtime'), up = minutes('wake_time');
  if (bed === null || up === null) return null;
  const on = (state['switch-schedule'] || {}).state === 'ON', sound = (state['select-bedtime_sound'] || {}).value || 'the sound';
  const say = m => clockTime(`${Math.floor(m / 60)}:${m % 60}`);
  const now = () => { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); };
  const picture = el('div', { class: 'day', style: { borderRadius: '20px', overflow: 'hidden', lineHeight: '0' }}), words = el('p', { style: { margin: '12px 0 0', minHeight: '66px', lineHeight: '1.4' }});
  function draw(t) {
    const night = on && (bed > up ? t >= bed || t < up : t >= bed && t < up);
    const phase = t < 330 || t >= 1230 ? 3 : t < 420 ? 0 : t < 1020 ? 1 : t < 1140 ? 0 : 2;
    const [sky, far, near] = [['#7fa3c9', '#6f9682', '#4b7a62'], ['#6fb0da', '#74ab88', '#488a67'], ['#46508f', '#3f5a7a', '#2c4460'], ['#1a2350', '#22365a', '#182844']][phase];
    const arc = p => p < 0 || p > 1 ? [195, 900] : [30 + 330 * p, 190 - 130 * Math.sin(Math.PI * p)];
    const sun = arc((t - 330) / 810), moon = arc(((t - 1170 + 1440) % 1440) / 720);
    picture.innerHTML = `<svg viewBox="0 0 390 250" width="100%" role="img" aria-label="The Hatch at ${say(t)}"><defs><radialGradient id="d-halo"><stop offset="0" stop-color="#ff4d8c"/><stop offset=".45" stop-color="#ff4d8c" stop-opacity=".6"/><stop offset="1" stop-color="#ff4d8c" stop-opacity="0"/></radialGradient></defs>
      <rect class="sky" width="390" height="250" fill="${sky}"/>${phase > 1 ? '<g fill="#fff" opacity=".7"><circle cx="48" cy="46" r="1.8"/><circle cx="96" cy="90" r="1.4"/><circle cx="150" cy="32" r="1.6"/><circle cx="262" cy="52" r="1.8"/><circle cx="318" cy="98" r="1.4"/><circle cx="352" cy="36" r="1.8"/></g>' : ''}
      <circle cx="${sun[0]}" cy="${sun[1]}" r="20" fill="#ffe9a8"/><circle cx="${moon[0]}" cy="${moon[1]}" r="16" fill="#f4f1ff"/>
      <path class="sky" d="M0 178C70 142 132 150 196 172S330 200 390 162V250H0Z" fill="${far}"/><path class="sky" d="M0 216C80 194 150 200 210 206S330 216 390 198V250H0Z" fill="${near}"/>
      ${night ? '<ellipse cx="195" cy="150" rx="150" ry="130" fill="url(#d-halo)" opacity=".75"/>' : ''}
      <g transform="translate(155 86) scale(.333)"><path d="${BASE_SHAPE}" fill="#e6e2e4"/><path d="${SHADE}" fill="${night ? '#f27aa6' : phase > 1 ? '#c9c6d2' : '#fffdfa'}"/>
      ${night ? '' : `<g transform="translate(120 369.5) scale(1.02)" fill="none" stroke="#7b7682" stroke-width="4.500" stroke-linecap="round">${clockDigits(say(t).replace(/[^\d:]/g, ''))}</g>`}</g></svg>`;
    words.replaceChildren(el('b', { style: { fontWeight: '600' }}, say(t) + '. '), document.createTextNode(
      !on ? 'The schedule is off, so nothing happens by itself.'
      : t >= bed && t < bed + 10 ? `Bedtime: the light turns dim pink, the clock goes dark and ${sound} starts.`
      : t >= up && t < up + 10 ? 'Good morning: the sound and the light go off and the clock comes back.'
      : night ? `Dim pink light and ${sound} until ${say(up)}.` : `Nothing happens by itself until ${say(bed)}.`));
  }
  draw(lookAt === null ? now() : lookAt);
  return card(picture, words, el('input', { type: 'range', min: '0', max: '1435', step: '5', value: String(lookAt === null ? now() : lookAt), 'aria-label': 'Slide through the day',
    style: { width: '100%' }, oninput: function() { lookAt = Number(this.value); draw(lookAt); } }));
}

function scheduleSettings() {
  const scheduleOn = findEntity('switch', 'schedule');
  const bedtimeSound = findEntity('select', 'bedtime_sound');
  const storyLight = findEntity('switch', 'story_light');
  const depth = findEntity('number', 'story_light_depth');
  const isOn = scheduleOn && scheduleOn.state === 'ON';
  const heading = text => el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, text);

  function timeCard(title, oid) {
    const t = state[`time-${oid}`];      // "19:30:00"
    if (!t) return null;
    return card(heading(title), el('input', {
      type: 'time', value: String(t.value || '').slice(0, 5), 'aria-label': title,
      style: { background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', padding: '8px 12px', minHeight: '44px',
        color: T.text, fontSize: '16px', fontFamily: 'inherit', colorScheme: T.dark ? 'dark' : 'light' },
      onchange: function() { if (/^\d\d:\d\d/.test(this.value)) apiPost(`time/${oid}/set?value=${this.value.slice(0, 5)}:00`); }
    }));
  }

  return el('div', null,
    timeZoneCard(),
    dayPicture(),
    scheduleOn ? card(
      toggle('Bedtime and wake-up by themselves', isOn, on => apiPost(`switch/schedule/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '4px', lineHeight: '1.5' }},
        'At bedtime the light turns dim pink, the clock goes dark and the bedtime sound starts. At wake-up time the sound and the light go off and the clock comes back.')
    ) : null,
    timeCard('Bedtime', 'bedtime'),
    timeCard('Wake-up time', 'wake_time'),
    bedtimeSound && bedtimeSound.option ? card(heading('Bedtime sound'),
      selectInput(bedtimeSound.value, bedtimeSound.option, v => apiPost(`select/bedtime_sound/set?option=${encodeURIComponent(v)}`))
    ) : null,
    storyLight ? card(
      toggle('Story light', storyLight.state === 'ON', on => apiPost(`switch/story_light/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '13px', color: T.dim, margin: '4px 0 8px' }}, 'While a story plays, the light swells gently with the voice.'),
      depth ? slider('How much', Number(depth.value), 0, 60, '%', v => apiPost(`number/story_light_depth/set?value=${v}`)) : null
    ) : null
  );
}

// The name in the app's device list is the receiver's own (`spotify_name`), not always the device's: ask it.
let spotifyName = null;
function askSpotifyName() {
  if (spotifyName !== null) return;
  spotifyName = '';
  fetch(`${BASE}/spotify_info?action=getInfo`).then(r => r.json()).then(d => { spotifyName = d.remoteName || ''; refresh(); }, () => { spotifyName = null; });
}
function spotifySettings() {
  askSpotifyName();
  const st = state['text_sensor-spotify_connect'];
  const url = findEntity('text', 'spotify_url');
  const status = st ? st.value : '';
  const np = nowPlaying();
  const name = spotifyName || deviceName || 'the Hatch';
  const texts = {
    'starting': ['Getting ready', 'This takes about a minute and a half after the Hatch is plugged in.'],
    'ready': ['Ready', `Open Spotify on a phone or computer on this Wi-Fi, start a song, tap the speaker icon and pick "${name}". It needs a Premium account. Check the volume first.`],
    'connected': ['Connected', 'Press play in the Spotify app.'],
    'playing': ['Playing', 'Pause, skip and choose music in the Spotify app.'],
    'off-after-crash': ['Switched off', 'The Hatch restarted after a fault and left Spotify off to be safe. Restart it under "Updates and device" to switch it on again.'],
  };
  const [title, text] = texts[status] || ['Not available', 'This Hatch does not report a Spotify receiver.'];
  return el('div', null,
    card(
      el('div', { style: { display: 'flex', justifyContent: 'space-between', gap: '10px', marginBottom: '8px' }},
        el('span', { style: { fontSize: '14px', fontWeight: '700', color: T.text }}, 'Spotify'),
        el('span', { style: { fontSize: '13px', fontWeight: '600', color: status === 'off-after-crash' ? T.err : T.ok }}, title)),
      np && np.kind === 'spotify' ? el('div', { style: { fontSize: '14px', fontWeight: '600', color: T.text, marginBottom: '6px' }}, np.text) : null,
      el('div', { style: { fontSize: '13px', color: T.dim, lineHeight: '1.5' }}, text)
    ),
    // The older way, a stream from a computer at home: shown only where an address has been set up.
    url && url.value ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Music stream from your own server'),
      textInput(url.value, 'Address of the stream', v => apiPost(`text/spotify_url/set?value=${encodeURIComponent(v)}`)),
      btn('Play the stream', () => apiPost('button/play_spotify/press'), T.surface2)
    ) : null
  );
}

let cardFiles = null;
let cardFilesLoading = false;
let cardBrowsePath = '';

let cardError = '';
function loadCardFiles(path) {
  cardFilesLoading = true;
  cardBrowsePath = path || '';
  cardError = '';
  updateUI();
  fetch(`${BASE}/card-list?path=${encodeURIComponent(cardBrowsePath)}`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(files => {
    cardFiles = files.filter(f => !f.name.startsWith('.') && f.name !== 'System Volume Information');
  }).catch(() => {
    cardFiles = null;
    cardError = 'The memory card could not be read.';
  }).then(() => { cardFilesLoading = false; updateUI(); });
}

function mediaSettings() {
  const syncStatus = findEntity('text_sensor', 'card_sync_status');
  return el('div', null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '6px' }}, 'Memory card'),
      el('div', { style: { fontSize: '13px', color: T.dim, marginBottom: '10px' }}, 'The Hatch keeps its sounds on a small card inside. Tap a file to play it on the Hatch.'),
      btn('Look at the files', () => loadCardFiles(''), T.surface2),
      cardError ? el('div', { style: { fontSize: '13px', color: T.err, marginTop: '8px' }}, cardError) : null,
      syncStatus && syncStatus.value ? el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '10px' }},
        el('div', { style: { marginBottom: '8px' }}, syncStatus.value),
        btn('Copy new files from Home Assistant', () => apiPost('button/card_sync/press'), T.surface2)) : null
    ),
    cardFilesLoading ? card(
      el('div', { style: { textAlign: 'center', padding: '12px', color: T.dim, fontSize: '13px' }}, 'Loading...')
    ) : null,
    cardFiles && !cardFilesLoading ? card(
      cardBrowsePath ? el('button', {
        onclick: () => {
          const parent = cardBrowsePath.replace(/\/[^/]*$/, '');
          loadCardFiles(parent);
        },
        style: { background: 'none', border: 'none', cursor: 'pointer', color: T.accent, fontSize: '13px', fontWeight: '600', padding: '0 0 8px', display: 'flex', alignItems: 'center', gap: '4px' }
      }, icon('back'), ' ' + (cardBrowsePath || '/')) : null,
      cardFiles.length === 0 ? el('div', { style: { fontSize: '13px', color: T.dim, padding: '8px 0' }}, 'Nothing in this folder. If the folder is the first one, the Hatch may not see its card.') : null,
      ...cardFiles.map(f => {
        const isDir = f.type === 'dir';
        const filePath = cardBrowsePath ? cardBrowsePath + '/' + f.name : f.name;
        return el('div', {
          style: {
            display: 'flex', alignItems: 'center', width: '100%', padding: '10px 4px',
            borderBottom: `1px solid ${T.border}`, gap: '8px'
          }
        },
          el('button', {
            onclick: () => {
              if (isDir) loadCardFiles(filePath);
              else apiPost(`text/card_play/set?value=${encodeURIComponent(filePath)}`);
            },
            style: {
              display: 'flex', alignItems: 'center', flex: '1', gap: '8px',
              background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left',
              color: T.text, fontSize: '14px', fontFamily: 'inherit', padding: '0'
            }
          },
            icon(isDir ? 'folder' : 'note', { opacity: '0.5', width: '20px' }),
            el('span', { style: { flex: '1' }}, f.name)
          ),
          isDir ? icon('chev', { color: T.dim }) : el('button', {
            onclick: (e) => {
              e.stopPropagation();
              if (previewAudio) { previewAudio.pause(); previewAudio.src = ''; }
              previewAudio = new Audio(`${BASE}/card-file?path=${encodeURIComponent(filePath)}`);
              previewAudio.volume = 0.4;
              previewAudio.play().catch(() => {});
            },
            style: {
              background: 'none', border: 'none', cursor: 'pointer', color: T.accent,
              width: '44px', height: '44px', padding: '0', flexShrink: '0'
            }
          }, icon('play'))
        );
      })
    ) : null
  );
}

function buttonSettings() {
  const rows = [
    ['Ring on top, one tap', 'Light on or off'],
    ['Ring on top, two taps', 'Next sound, while a sound plays'],
    ['Ring on top, three taps', 'Next light colour'],
    ['Ring on top, hold one second', 'Pause, and hold again to go on'],
    ['Volume + and \u2212', 'Louder, quieter'],
    ['Brightness + and \u2212', 'Light brighter, dimmer, then off'],
    ['Night light', 'Warm white light on or off'],
  ];
  return card(
    el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '4px' }}, 'What the buttons do'),
    ...rows.map(([what, does], i) => el('div', { style: { padding: '12px 0', borderBottom: i < rows.length - 1 ? `1px solid ${T.border}` : 'none' }},
      el('div', { style: { fontSize: '14px', fontWeight: '600', color: T.text }}, what),
      el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '2px' }}, does))),
    el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '8px' }}, 'At night, while the clock is dark, only one tap works on the ring.')
  );
}

function signalWord() {
  const sig = findEntity('sensor', 'wifi_signal');
  const v = sig ? Number(sig.value) : NaN;
  return isNaN(v) ? '' : v > -60 ? 'Strong' : v > -72 ? 'Good' : v > -80 ? 'Weak' : 'Very weak';
}
function wifiSettings() {
  const word = signalWord(), weak = /eak/.test(word);
  const p = text => el('div', { style: { fontSize: '13px', color: T.dim, lineHeight: '1.6', marginBottom: '8px' }}, text);
  return el('div', null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Connection'),
      el('div', { style: { fontSize: '14px', color: weak ? T.err : T.text }}, word ? `Signal: ${word.toLowerCase()}` : 'Signal not known yet'),
      el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '4px' }}, `Address of this page: ${location.host}`)
    ),
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Moving to another Wi-Fi'),
      p('When the Hatch cannot find its Wi-Fi, it opens a network of its own called "Hatch-Rest Fallback". Join it with your phone; a page opens where you pick the new Wi-Fi and enter its password.'),
      p('It has to be a 2.4 GHz network. If "Hatch-Rest Fallback" comes back after a minute, the password was not right: join it and try again.')
    )
  );
}

const UPDATE_LIMIT_MS = 5 * 60 * 1000;   // a download takes about half a minute, a restart less than one
function updateAvailable() {
  const fw = state['update-firmware'];
  return !!fw && fw.state === 'UPDATE AVAILABLE';
}
function installUpdate() {
  update.started = Date.now(); update.wentAway = false; update.message = '';
  updateUI();
  apiPost('update/firmware/install').then(ok => { if (!ok) { update.started = 0; updateUI(); } });
  setTimeout(refresh, UPDATE_LIMIT_MS + 1000);
}
// The device has no "failed" state, so the outcome is read from what it does: it goes away and comes back.
function followUpdate() {
  if (!update.started) return;
  if (update.wentAway && online) {
    update.started = 0; update.message = 'The Hatch has restarted. Its version is shown above.';
  } else if (Date.now() - update.started > UPDATE_LIMIT_MS) {
    update.started = 0; update.message = 'The update did not finish. The Hatch still has its old version; try again.';
  }
}

function deviceSettings() {
  followUpdate();
  const fw = state['update-firmware'];
  const version = (state['text_sensor-firmware_version'] || {}).value || (fw && fw.current_version) || '';
  const uptime = findEntity('sensor', 'uptime');
  const reset = findEntity('text_sensor', 'reset_reason');
  const num = (name, div, unit) => { const e = findEntity('sensor', name); return e && !isNaN(Number(e.value)) ? `${Math.round(Number(e.value) / div)} ${unit}` : 'not known'; };
  const secs = uptime ? Number(uptime.value) : NaN;
  const since = isNaN(secs) ? 'not known' : secs < 3600 ? `${Math.floor(secs / 60)} min` : `${Math.floor(secs / 3600)} h ${Math.floor((secs % 3600) / 60)} min`;
  const line = (text, color) => el('div', { style: { fontSize: '14px', color: color || T.dim, lineHeight: '1.5', marginBottom: '10px' }}, text);

  let body;
  if (update.started) body = [line('Installing. The light breathes blue and the clock counts up to 100. Do not unplug the Hatch; this page comes back by itself.', T.accent)];
  else if (!fw) body = [line('This Hatch is updated by the person who built its software.')];
  else if (updateAvailable()) body = [
    line(`Version ${fw.value} is ready.`, T.accent),
    fw.summary ? line(fw.summary, T.text) : null,
    btn('Install it now', installUpdate, T.accent),
    el('div', { style: { fontSize: '13px', color: T.dim, marginTop: '8px' }}, 'It takes about a minute. The sound stops, and the Hatch restarts.')];
  else if (fw.state === 'NO UPDATE') body = [line('This is the newest version.', T.ok)];
  else if (fw.state === 'INSTALLING') body = [line('Installing...', T.accent)];
  else body = [line('Could not check for a newer version yet. The Hatch checks after it starts and then once a day; it needs the internet for that.')];

  return el('div', null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '4px' }}, 'Software'),
      version ? line(`Installed: ${version}`, T.text) : null,
      update.message ? line(update.message, T.text) : null,
      ...body
    ),
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Restart'),
      line('The sound stops, and the Hatch is back after about half a minute.'),
      btn(restartAsked ? 'Tap again to restart' : 'Restart the Hatch', () => { if (restartAsked) { restartAsked = false; apiPost('button/restart/press'); } else { restartAsked = true; setTimeout(() => { restartAsked = false; refresh(); }, 6000); } updateUI(); },
        restartAsked ? T.coral : T.surface2)
    ),
    el('details', { style: { color: T.dim, fontSize: '13px', padding: '0 4px', lineHeight: '1.8' }},
      el('summary', { style: { cursor: 'pointer', minHeight: '44px', display: 'flex', alignItems: 'center' }}, 'For troubleshooting'),
      ...[['On since', since], ['Last restart', reset ? reset.value : 'not known'], ['Wi-Fi signal', num('wifi_signal', 1, 'dBm')],
        ['Free memory', num('heap_free', 1024, 'KB')], ['Free extra memory', num('psram_free', 1024, 'KB')]].map(([k, v]) => el('div', null, `${k}: ${v}`)))
  );
}
let restartAsked = false;

// ============================================================
//  OVERLAY VIEW
// ============================================================

function overlayView() {
  const cur = overlayStack[overlayStack.length - 1];
  if (!cur) return null;

  const pages = {
    settings: settingsTab,
    sounds: soundsTab,
    schedule: scheduleSettings,
    light: lightSettings,
    display: displaySettings,
    sceneEdit: sceneEditView,
    scenes: scenesSettings,
    music: () => el('div', null, spotifySettings(), mediaSettings()),
    wifi: wifiSettings,
    device: deviceSettings,
    buttons: buttonSettings,
  };

  const fn = pages[cur.id];
  if (!fn) return null;

  const title = { settings: 'Settings', sounds: 'Sounds', schedule: 'Schedule', light: 'Light', display: 'Clock', scenes: 'Scenes', music: 'Spotify and memory card', wifi: 'Wi-Fi', device: 'Updates and device', buttons: 'Buttons' }[cur.id];
  return el('div', { style: { padding: '10px 16px 0' }},
    backBtn('Back', closeOverlay),
    title ? el('h1', { style: { margin: '0 0 16px', fontSize: '28px', fontWeight: '600', lineHeight: '1.1' }}, title) : null,
    fn()
  );
}

// ============================================================
//  NOW-PLAYING BAR + TAB BAR
// ============================================================

// "loop|Water", "spotify|Title - Artist", "idle": the Now Playing text of the firmware; the Sound select wins.
function nowPlaying() {
  const sound = state['select-sound'];
  if (sound && sound.value && sound.value !== 'Off') return { kind: 'sound', text: sound.value };
  const raw = String((state['text_sensor-now_playing'] || {}).value || ''), i = raw.indexOf('|');
  if (raw.startsWith('loop|')) return null;   // the loop is the Sound select's; the text lags behind while it fades out
  return i > 0 && raw.slice(i + 1) ? { kind: raw.slice(0, i), text: raw.slice(i + 1).replace(/^.*\//, '') } : null;
}
function nowPlayingBar() {
  const np = nowPlaying();
  if (!np) return null;
  const spotify = np.kind === 'spotify';

  const eqBar = document.createElement('div');
  eqBar.style.cssText = 'display:flex;align-items:flex-end;gap:2px;height:14px;flex-shrink:0';
  [0.6, 1, 0.7].forEach((h, i) => {
    const b = document.createElement('div');
    b.style.cssText = `width:3px;border-radius:1px;background:${T.accent};animation:eq ${0.6 + i * 0.2}s ease-in-out infinite alternate`;
    b.style.height = (h * 14) + 'px';
    eqBar.appendChild(b);
  });

  return el('div', {
    style: {
      display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      padding: '10px 16px', background: T.surface2, cursor: 'pointer',
      borderTop: `1px solid ${T.border}`, borderRadius: '12px 12px 0 0',
      backdropFilter: 'blur(8px)'
    },
    onclick: () => openOverlay(spotify ? 'music' : 'sounds')
  },
    el('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', minWidth: '0', flex: '1' }},
      eqBar,
      el('span', { style: { fontSize: '13px', fontWeight: '600', color: T.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}, np.text)
    ),
    spotify ? el('span', { style: { fontSize: '12px', color: T.dim, flexShrink: '0', marginLeft: '10px' }}, 'from Spotify') : el('button', {
      onclick: (e) => { e.stopPropagation(); apiPost(np.kind === 'sound' ? 'select/sound/set?option=Off' : 'text/card_play/set?value=STOP'); },
      style: { background: T.border, border: 'none', borderRadius: '8px', padding: '6px 18px', cursor: 'pointer', color: T.text, fontSize: '14px', fontWeight: '600', flexShrink: '0', minHeight: '44px' }
    }, 'Stop')
  );
}

// ============================================================
//  Render + init
// ============================================================

function statusLine() {
  if (online !== false) return null;
  return el('div', { role: 'status', style: { margin: '10px 16px 0', padding: '12px 14px', borderRadius: '14px', background: T.surface2, fontSize: '15px' }},
    update.started ? 'The Hatch is restarting. This page comes back by itself.' : "Can't reach the Hatch. Trying again...");
}
function updateUI() {
  if (!root) return;
  if (online === null) {
    root.replaceChildren(el('div', { style: { padding: '40vh 16px 0', textAlign: 'center', color: T.dim }}, 'Connecting to your Hatch...'));
    return;
  }
  const line = statusLine();
  if (!overlayStack.length) {
    if (!home) home = buildHome();
    home.update();
    if (root.lastChild !== home.node || root.childNodes.length > 1 || line) root.replaceChildren(...[line, home.node].filter(Boolean));
    return;
  }
  const bar = nowPlayingBar();
  const page = el('div', { style: { paddingBottom: bar ? '96px' : '32px' }}, overlayView());
  if (bar) page.appendChild(el('div', { style: { position: 'fixed', left: '0', right: '0', bottom: '0', zIndex: '100' }}, el('div', { style: { maxWidth: '480px', margin: '0 auto' }}, bar)));
  root.replaceChildren(...[line, page].filter(Boolean));
}

function inject() {
  const vp = document.querySelector('meta[name="viewport"]');
  const vpContent = 'width=device-width, initial-scale=1, viewport-fit=cover';
  if (vp) {
    vp.content = vpContent;
  } else {
    const m = document.createElement('meta');
    m.name = 'viewport';
    m.content = vpContent;
    document.head.appendChild(m);
  }
  const style = document.createElement('style');
  style.id = 'hatch-theme-css';
  style.textContent = themeCSS();
  document.head.appendChild(style);

  root = el('div', { id: 'hatch-setup' });
  updateUI();
  const espApp = document.querySelector('esp-app');
  if (espApp) espApp.parentElement.insertBefore(root, espApp);
  else document.body.prepend(root);

  watchTheUser();
  listenSSE();
  setInterval(refresh, 30000);   // the clock on the picture
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => setTimeout(inject, 500));
} else {
  setTimeout(inject, 500);
}
