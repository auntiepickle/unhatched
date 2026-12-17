// Unhatched - device control UI injected into ESPHome web_server v3.

const BASE = location.origin;
let evtSource = null;
const state = {};
let tab = 'home';
let overlayStack = [];
let homePanel = null;
let root = null;
let activeScene = null;
let sceneSaveMode = false;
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
function apiPost(path) { return api(path, { method: 'POST' }); }

function listenSSE() {
  if (evtSource) evtSource.close();
  evtSource = new EventSource(`${BASE}/events`);
  evtSource.addEventListener('state', e => {
    const d = JSON.parse(e.data);
    const prev = state[d.id];
    state[d.id] = d;
    if (d.id && d.id.includes('sound') && d.value && d.value !== 'Off' && (!prev || prev.value !== d.value)) {
      addRecentSound(d.value);
    }
    updateUI();
  });
  evtSource.onerror = () => { setTimeout(listenSSE, 3000); };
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

// --- Design tokens ---
const THEMES = {
  dark: {
    name: 'Midnight', dark: true,
    bg: '#0d1b2a', surface: '#1b2838', surface2: '#243447',
    border: '#2d4055', text: '#e8e4df', dim: '#7a8fa3',
    accent: '#e8a44a', accentDim: '#e8a44a33', coral: '#d47355',
    ok: '#5ab97a', err: '#c94444',
    r: '14px', shadow: '0 2px 8px #00000030'
  },
  pastel: {
    name: 'Pastel', dark: false,
    bg: '#f5efe8', surface: '#ffffff', surface2: '#f0e9e0',
    border: '#e0d4c6', text: '#3a3230', dim: '#9e8e7e',
    accent: '#6aab96', accentDim: '#6aab9625', coral: '#e08860',
    ok: '#6aab80', err: '#d06060',
    r: '14px', shadow: '0 2px 12px #00000012'
  }
};
let currentTheme = localStorage.getItem('unhatched_theme') || 'dark';
const T = Object.assign({}, THEMES[currentTheme] || THEMES.dark);
function setTheme(id) {
  currentTheme = id;
  localStorage.setItem('unhatched_theme', id);
  Object.assign(T, THEMES[id] || THEMES.dark);
  const s = document.getElementById('hatch-theme-css');
  if (s) s.textContent = themeCSS();
  updateUI();
}
function themeCSS() {
  return `
    body { background: ${T.bg} !important; color-scheme: ${T.dark ? 'dark' : 'light'}; touch-action: pan-x pan-y; }
    #hatch-setup { padding-top: env(safe-area-inset-top); padding-left: env(safe-area-inset-left); padding-right: env(safe-area-inset-right); }
    #hatch-setup * { box-sizing: border-box; }
    #hatch-setup input[type=range]::-webkit-slider-thumb { cursor: pointer; }
    #hatch-setup button { transition: opacity 0.15s, transform 0.1s; }
    #hatch-setup button:hover { opacity: 0.9; }
    #hatch-setup button:active { transform: scale(0.97); }
    #hatch-setup select:focus, #hatch-setup input:focus { border-color: ${T.accent} !important; outline: none; }
    @keyframes eq { from { height: 3px; } to { height: 14px; } }
    #hatch-setup ::-webkit-scrollbar { width: 4px; height: 4px; }
    #hatch-setup ::-webkit-scrollbar-track { background: transparent; }
    #hatch-setup ::-webkit-scrollbar-thumb { background: ${T.border}; border-radius: 2px; }
    #hatch-setup input[type=color] { -webkit-appearance: none; padding: 0; }
    #hatch-setup input[type=color]::-webkit-color-swatch-wrapper { padding: 2px; }
    #hatch-setup input[type=color]::-webkit-color-swatch { border: 1px solid ${T.border}; border-radius: 6px; }
  `;
}
let previewTimer = null;
let previewingSound = null;
let previewAudio = null;
function previewSound(name) {
  if (previewTimer) { clearTimeout(previewTimer); previewTimer = null; }
  if (previewAudio) { previewAudio.pause(); previewAudio.src = ''; previewAudio = null; }
  if (previewingSound === name) {
    previewingSound = null;
    updateUI();
    return;
  }
  previewingSound = name;
  updateUI();
  fetch(`${BASE}/sound-path?name=${encodeURIComponent(name)}`).then(r => r.json()).then(d => {
    if (d.path && previewingSound === name) {
      previewAudio = new Audio(`${BASE}/card-file?path=${encodeURIComponent(d.path)}`);
      previewAudio.volume = 0.4;
      previewAudio.play().catch(() => {});
      previewTimer = setTimeout(() => {
        if (previewAudio) { previewAudio.pause(); previewAudio.src = ''; previewAudio = null; }
        previewingSound = null; previewTimer = null;
        updateUI();
      }, 8000);
    }
  }).catch(() => {
    previewingSound = null;
    updateUI();
  });
}

// --- Components ---
function card(...children) {
  return el('div', { style: {
    background: T.surface, borderRadius: T.r, padding: '18px',
    marginBottom: '14px', border: `1px solid ${T.border}`, boxShadow: T.shadow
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
  const track = el('div', { style: {
    width: w + 'px', height: h + 'px', borderRadius: (h/2) + 'px', cursor: 'pointer',
    background: isOn ? T.accent : T.surface2, transition: 'background 0.2s',
    position: 'relative', flexShrink: '0'
  }},
    el('div', { style: {
      width: dot + 'px', height: dot + 'px', borderRadius: '50%', background: '#fff',
      position: 'absolute', top: '2px',
      left: isOn ? (w - dot - 2) + 'px' : '2px',
      transition: 'left 0.2s', boxShadow: '0 1px 3px #00000040'
    }})
  );
  track.onclick = () => onChange(!isOn);
  if (!lbl) return track;
  return el('div', { style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }},
    el('span', { style: { color: T.text, fontSize: '14px', fontWeight: '500' }}, lbl), track
  );
}

function chipBar(options, selected, onSelect) {
  return el('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }},
    ...options.map(o => el('button', {
      onclick: () => onSelect(o),
      style: {
        background: o === selected ? T.accent : T.surface2,
        color: o === selected ? T.bg : T.text,
        border: `1px solid ${o === selected ? T.accent : T.border}`,
        borderRadius: '10px', padding: '10px 16px', cursor: 'pointer',
        fontSize: '13px', fontWeight: o === selected ? '700' : '400',
        minHeight: '44px'
      }
    }, o))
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
    inp, btn('Set', () => onSet(inp.value), T.accent, { padding: '8px 14px', fontSize: '12px', minHeight: '36px' })
  );
}

function selectInput(value, options, onChange) {
  return el('select', {
    style: {
      background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px',
      padding: '8px 12px', color: T.text, fontSize: '14px', width: '100%', colorScheme: T.dark ? 'dark' : 'light'
    },
    onchange: function() { onChange(this.value); }
  }, ...options.map(o =>
    el('option', o === value ? { value: o, selected: '' } : { value: o }, o)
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
  'Rest Sounds': ['Water', 'White Noise', 'Ocean', 'Rain', 'Wind', 'Crickets', 'Heartbeat', 'Dryer', 'Birds', 'Brahms', 'Twinkle', 'Rock-a-bye'],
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
  { name: 'Peach', r: 255, g: 180, b: 140 },
  { name: 'Lilac', r: 200, g: 160, b: 255 },
  { name: 'Mint', r: 150, g: 255, b: 200 },
];

const DISPLAY_MODES = ['Clock', 'Bunny', 'Ticker', 'Text', 'Talk', 'Custom', 'Zzz', 'Twinkle', 'Moon',
  'Sunrise', 'Rain', 'Waves', 'Fish', 'Heartbeat', 'Snake', 'Peekaboo', 'Pac-Man', 'Fireworks', 'Dance', 'Equalizer'];

const DEFAULT_SCENES = [
  { name: 'Bedtime', volume: 25, sound: 'White Noise', display: 'Moon', clockDisplay: true,
    light: { on: true, brightness: 15, r: 255, g: 160, b: 60, effect: 'None' } },
  { name: 'Naptime', volume: 20, sound: 'Rain', display: 'Zzz', clockDisplay: false,
    light: { on: true, brightness: 8, r: 255, g: 120, b: 50, effect: 'None' } },
  { name: 'Wake Up', volume: 0, sound: 'Off', display: 'Sunrise', clockDisplay: true,
    light: { on: true, brightness: 80, r: 255, g: 230, b: 180, effect: 'None' } },
  { name: 'Night Light', volume: 0, sound: 'Off', display: 'Clock', clockDisplay: true,
    light: { on: true, brightness: 5, r: 255, g: 180, b: 80, effect: 'None' } },
  { name: 'All Off', volume: 0, sound: 'Off', display: 'Clock', clockDisplay: true,
    light: { on: false } },
];

const SOUND_PACKS = {
  'Bedtime Stories': {
    desc: 'Free stories from the original sound library',
    folder: 'Restore_Sounds',
    sounds: [
      'The Storybook of Science', 'The Story of My Life', 'Rizals Own Story',
      'Adventures of Pinocchio', 'Alices Adventures in Wonderland', 'Andersens Fairy Tales',
      'The Jungle Book', 'Peter Pan', 'The Velveteen Rabbit', 'Aesops Fables',
      'The Wind in the Willows', 'Black Beauty', 'The Secret Garden',
      'A Christmas Carol', 'The Happy Prince', 'Grimms Fairy Tales',
      'The Little Prince', 'Winnie the Pooh', 'The Tale of Peter Rabbit',
      'Thumbelina'
    ]
  }
};

// --- Navigation ---
function openOverlay(id, backLabel) {
  overlayStack.push({ id, backLabel: backLabel || 'Back' });
  window.scrollTo(0, 0);
  updateUI();
}
function closeOverlay() {
  if (overlayStack.length) overlayStack.pop();
  window.scrollTo(0, 0);
  updateUI();
}

// ============================================================
//  DEVICE SVG
// ============================================================

function deviceSVG() {
  const light = findEntity('light', 'light');
  const isOn = light && light.state === 'ON';
  const cr = isOn && light.color ? light.color.r : 200;
  const cg = isOn && light.color ? light.color.g : 200;
  const cb = isOn && light.color ? light.color.b : 200;
  const brightness = isOn && light.brightness !== undefined ? light.brightness : 0;
  const lc = isOn ? `rgb(${cr},${cg},${cb})` : '#e8e0da';
  const glowAlpha = isOn ? (0.15 + brightness * 0.55).toFixed(2) : '0';
  const bodyAlpha = isOn ? (0.08 + brightness * 0.35).toFixed(2) : '0';

  const display = findEntity('select', 'display');
  const clockDisp = findEntity('switch', 'clock_display');
  const displayOn = clockDisp && clockDisp.state === 'ON';
  const displayMode = display ? display.value : '';

  const sound = findEntity('select', 'sound');
  const isPlaying = sound && sound.value !== 'Off';

  let clockText = '';
  if (displayOn && displayMode === 'Clock') {
    const now = new Date();
    clockText = `${now.getHours()}:${String(now.getMinutes()).padStart(2, '0')}`;
  }

  const W = 220, H = 300;
  const cx = 110;
  const domeTop = 18;
  const bodyBot = 218, baseBot = 270;
  const bW = 78, tW = 65;
  const glowR = isOn ? 0.2 + brightness * 0.4 : 0;
  const svg = `
  <svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" style="width:100%;max-width:170px">
    <defs>
      <radialGradient id="glow" cx="50%" cy="45%" r="50%">
        <stop offset="0%" stop-color="${lc}" stop-opacity="${(glowR * 0.7).toFixed(2)}"/>
        <stop offset="40%" stop-color="${lc}" stop-opacity="${(glowR * 0.35).toFixed(2)}"/>
        <stop offset="100%" stop-color="${lc}" stop-opacity="0"/>
      </radialGradient>
      <filter id="glowBlur"><feGaussianBlur stdDeviation="8"/></filter>
      <linearGradient id="bodyG" x1="0.2" y1="0" x2="0.8" y2="1">
        <stop offset="0%" stop-color="#f8f4f0"/>
        <stop offset="50%" stop-color="#f2ece6"/>
        <stop offset="100%" stop-color="#ece5de"/>
      </linearGradient>
      <linearGradient id="baseG" x1="0.3" y1="0" x2="0.7" y2="1">
        <stop offset="0%" stop-color="#eee9e5"/>
        <stop offset="100%" stop-color="#e3ddd8"/>
      </linearGradient>
      <linearGradient id="bodyLit" x1="0.15" y1="0" x2="0.85" y2="1">
        <stop offset="0%" stop-color="${lc}" stop-opacity="${(bodyAlpha * 0.9).toFixed(2)}"/>
        <stop offset="35%" stop-color="${lc}" stop-opacity="${(bodyAlpha * 1.3).toFixed(2)}"/>
        <stop offset="100%" stop-color="${lc}" stop-opacity="${(bodyAlpha * 0.6).toFixed(2)}"/>
      </linearGradient>
      <clipPath id="bodyClip">
        <path d="M${cx - tW},${domeTop + 10}
                 L${cx - bW},${bodyBot}
                 L${cx + bW},${bodyBot}
                 L${cx + tW},${domeTop + 10} Z"/>
      </clipPath>
    </defs>
    <ellipse cx="${cx}" cy="130" rx="90" ry="85" fill="url(#glow)" filter="url(#glowBlur)" style="pointer-events:none"/>
    <ellipse cx="${cx}" cy="${baseBot + 4}" rx="68" ry="5" fill="#2a1e220c"/>
    <path d="M${cx - tW},${domeTop + 10}
             A${tW} 10 0 0 1 ${cx + tW},${domeTop + 10}
             C${cx + tW + 1},${domeTop + 50} ${cx + bW - 1},${bodyBot - 40} ${cx + bW},${bodyBot}
             L${cx - bW},${bodyBot}
             C${cx - bW + 1},${bodyBot - 40} ${cx - tW - 1},${domeTop + 50} ${cx - tW},${domeTop + 10} Z"
      fill="url(#bodyG)" stroke="#d6cec8" stroke-width="0.6" style="cursor:pointer" class="body-tap"/>
    ${isOn ? `<path d="M${cx - tW},${domeTop + 10}
             A${tW} 10 0 0 1 ${cx + tW},${domeTop + 10}
             C${cx + tW + 1},${domeTop + 50} ${cx + bW - 1},${bodyBot - 40} ${cx + bW},${bodyBot}
             L${cx - bW},${bodyBot}
             C${cx - bW + 1},${bodyBot - 40} ${cx - tW - 1},${domeTop + 50} ${cx - tW},${domeTop + 10} Z"
      fill="url(#bodyLit)" style="pointer-events:none"/>` : ''}
    <ellipse cx="${cx - 24}" cy="130" rx="10" ry="70" fill="#fff" opacity="0.04"
      clip-path="url(#bodyClip)" style="pointer-events:none"/>
    <line x1="${cx - bW}" y1="${bodyBot}" x2="${cx + bW}" y2="${bodyBot}" stroke="#cfc7c1" stroke-width="0.7"/>
    <path d="M${cx - bW},${bodyBot}
             L${cx - bW},${baseBot - 14}
             Q${cx - bW},${baseBot} ${cx - bW + 14},${baseBot}
             L${cx + bW - 14},${baseBot}
             Q${cx + bW},${baseBot} ${cx + bW},${baseBot - 14}
             L${cx + bW},${bodyBot} Z"
      fill="url(#baseG)" stroke="#d6cec8" stroke-width="0.6" style="cursor:pointer" class="display-area"/>
    <rect x="${cx - 27}" y="${bodyBot + 13}" width="54" height="26" rx="3.5"
      fill="${displayOn ? '#1a1a20' : '#d8d2cc'}" stroke="${displayOn ? '#0e0e12' : '#c8c2bb'}" stroke-width="0.5" style="cursor:pointer" class="display-area"/>
    ${displayOn ? `<rect x="${cx - 26}" y="${bodyBot + 14}" width="52" height="24" rx="3"
      fill="#0c0c10" style="pointer-events:none"/>` : ''}
    ${displayOn ? (() => {
      const dY = bodyBot + 18;
      const sW = 8, sHalf = 6, sGap = 1.5, t = 1.1, tp = 0.6;
      const on = '#40e8b0', off = '#182028';
      const CHAR = { '0':0x3F,'1':0x06,'2':0x5B,'3':0x4F,'4':0x66,'5':0x6D,'6':0x7D,'7':0x07,'8':0x7F,'9':0x6F,' ':0 };
      function hSeg(x, y, w) {
        return `<polygon points="${x+tp},${y} ${x+w-tp},${y} ${x+w},${y+t/2} ${x+w-tp},${y+t} ${x+tp},${y+t} ${x},${y+t/2}"/>`;
      }
      function vSeg(x, y, h) {
        return `<polygon points="${x+t/2},${y} ${x+t},${y+tp} ${x+t},${y+h-tp} ${x+t/2},${y+h} ${x},${y+h-tp} ${x},${y+tp}"/>`;
      }
      function seg7(dx, dy, code) {
        const w = sW, h = sHalf, s = [];
        const segs = [
          () => hSeg(dx+1, dy, w-2),
          () => vSeg(dx+w-t, dy+1, h-1),
          () => vSeg(dx+w-t, dy+h+1, h-1),
          () => hSeg(dx+1, dy+h*2, w-2),
          () => vSeg(dx, dy+h+1, h-1),
          () => vSeg(dx, dy+1, h-1),
          () => hSeg(dx+1, dy+h-t/2, w-2),
        ];
        for (let i = 0; i < 7; i++) {
          const lit = code & (1 << i);
          s.push(`<g fill="${lit ? on : off}" opacity="${lit ? 1 : 0.08}">${segs[i]()}</g>`);
        }
        return s.join('');
      }
      const totalW = 4 * (sW + sGap) + 3;
      const startX = cx - totalW / 2;
      function renderFrame(codes, colon) {
        let o = '';
        for (let i = 0; i < 4; i++)
          o += seg7(startX + i * (sW + sGap) + (i >= 2 ? 3 : 0), dY, codes[i]);
        const colonX = startX + 2 * (sW + sGap) + 0.5;
        o += `<circle cx="${colonX}" cy="${dY + 3.5}" r="1.1" fill="${colon ? on : off}" opacity="${colon ? 1 : 0.08}"/>`;
        o += `<circle cx="${colonX}" cy="${dY + 8.5}" r="1.1" fill="${colon ? on : off}" opacity="${colon ? 1 : 0.08}"/>`;
        return o;
      }
      function animFrames(frameList, dur) {
        const n = frameList.length, fd = dur / n;
        return frameList.map((codes, fi) => {
          const vals = frameList.map((_, j) => j === fi ? '1' : '0').join(';');
          return `<g opacity="0"><animate attributeName="opacity" values="${vals}" dur="${dur}s" repeatCount="indefinite"/>${renderFrame(codes, false)}</g>`;
        }).join('');
      }
      let out = `<filter id="segGlow"><feGaussianBlur stdDeviation="1" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
      out += `<g filter="url(#segGlow)" style="pointer-events:none">`;
      if (displayMode === 'Clock') {
        const digits = clockText.replace(':','');
        const codes = [];
        for (let i = 0; i < 4; i++) codes.push(CHAR[digits[i]] !== undefined ? CHAR[digits[i]] : 0);
        out += renderFrame(codes, true);
      } else {
        const L = [0x08, 0x48, 0x49, 0x5C, 0x7C, 0x7F];
        const modeAnims = {
          Equalizer: () => animFrames([
            [L[4], L[1], L[3], L[2]], [L[2], L[5], L[1], L[4]],
            [L[5], L[3], L[4], L[0]], [L[1], L[4], L[5], L[3]],
            [L[3], L[0], L[2], L[5]], [L[4], L[2], L[0], L[1]],
          ], 1.8),
          Moon: () => animFrames([
            [0x39, 0x00, 0x00, 0x0F], [0x39, 0x00, 0x00, 0x0F],
            [0x39, 0x00, 0x00, 0x0F], [0x18, 0x00, 0x00, 0x06],
            [0x39, 0x00, 0x00, 0x0F], [0x39, 0x00, 0x00, 0x0F],
          ], 4.0),
          Zzz: () => animFrames([
            [0x5B, 0x5B, 0x5B, 0x00], [0x00, 0x5B, 0x5B, 0x5B],
            [0x5B, 0x00, 0x5B, 0x5B], [0x5B, 0x5B, 0x00, 0x5B],
          ], 2.4),
          Heartbeat: () => animFrames([
            [0x00, 0x00, 0x00, 0x00], [0x00, 0x40, 0x40, 0x00],
            [0x40, 0x7F, 0x7F, 0x40], [0x00, 0x40, 0x40, 0x00],
            [0x00, 0x00, 0x00, 0x00], [0x00, 0x00, 0x00, 0x00],
          ], 1.5),
          Twinkle: () => animFrames([
            [0x06, 0x00, 0x30, 0x00], [0x00, 0x09, 0x00, 0x06],
            [0x30, 0x00, 0x06, 0x09], [0x00, 0x30, 0x00, 0x48],
            [0x09, 0x00, 0x48, 0x00], [0x00, 0x06, 0x00, 0x30],
          ], 2.0),
          Sunrise: () => animFrames([
            [0x00, 0x08, 0x08, 0x00], [0x00, 0x1C, 0x1C, 0x00],
            [0x08, 0x3E, 0x3E, 0x08], [0x08, 0x7F, 0x7F, 0x08],
            [0x1C, 0x7F, 0x7F, 0x1C], [0x3E, 0x7F, 0x7F, 0x3E],
            [0x1C, 0x7F, 0x7F, 0x1C], [0x08, 0x7F, 0x7F, 0x08],
          ], 3.0),
          Rain: () => animFrames([
            [0x01, 0x01, 0x01, 0x01], [0x22, 0x22, 0x22, 0x22],
            [0x40, 0x40, 0x40, 0x40], [0x14, 0x14, 0x14, 0x14],
            [0x08, 0x08, 0x08, 0x08],
          ], 1.0),
          Waves: () => animFrames([
            [0x01, 0x40, 0x08, 0x40], [0x40, 0x08, 0x40, 0x01],
            [0x08, 0x40, 0x01, 0x40], [0x40, 0x01, 0x40, 0x08],
          ], 1.6),
          Bunny: () => animFrames([
            [0x30, 0x5C, 0x5C, 0x30], [0x30, 0x5C, 0x5C, 0x30],
            [0x30, 0x58, 0x58, 0x30], [0x30, 0x5C, 0x5C, 0x30],
            [0x30, 0x5C, 0x5C, 0x30], [0x30, 0x5C, 0x5C, 0x30],
            [0x06, 0x5C, 0x5C, 0x06], [0x30, 0x5C, 0x5C, 0x30],
          ], 3.0),
          Fish: () => animFrames([
            [0x00, 0x63, 0x5C, 0x48], [0x63, 0x5C, 0x48, 0x00],
            [0x5C, 0x48, 0x00, 0x63], [0x48, 0x00, 0x63, 0x5C],
          ], 2.0),
          Snake: () => animFrames([
            [0x01, 0x00, 0x00, 0x00], [0x21, 0x00, 0x00, 0x00],
            [0x61, 0x00, 0x00, 0x00], [0x60, 0x01, 0x00, 0x00],
            [0x40, 0x21, 0x00, 0x00], [0x00, 0x61, 0x00, 0x00],
            [0x00, 0x60, 0x01, 0x00], [0x00, 0x40, 0x21, 0x00],
            [0x00, 0x00, 0x61, 0x00], [0x00, 0x00, 0x60, 0x01],
            [0x00, 0x00, 0x40, 0x21], [0x00, 0x00, 0x00, 0x61],
            [0x00, 0x00, 0x00, 0x48], [0x00, 0x00, 0x00, 0x08],
            [0x00, 0x00, 0x08, 0x0C], [0x00, 0x08, 0x0C, 0x04],
            [0x08, 0x0C, 0x04, 0x00], [0x0C, 0x04, 0x00, 0x00],
            [0x04, 0x00, 0x00, 0x01], [0x02, 0x00, 0x00, 0x21],
          ], 3.0),
          Dance: () => animFrames([
            [0x00, 0x76, 0x38, 0x00], [0x00, 0x76, 0x0E, 0x00],
            [0x00, 0x76, 0x38, 0x00], [0x00, 0x76, 0x0E, 0x00],
          ], 1.2),
          Fireworks: () => animFrames([
            [0x00, 0x40, 0x00, 0x00], [0x00, 0x49, 0x00, 0x00],
            [0x40, 0x7F, 0x40, 0x00], [0x49, 0x36, 0x49, 0x00],
            [0x36, 0x00, 0x36, 0x40], [0x00, 0x00, 0x00, 0x49],
            [0x00, 0x00, 0x40, 0x7F], [0x00, 0x00, 0x49, 0x36],
            [0x00, 0x00, 0x36, 0x00], [0x00, 0x00, 0x00, 0x00],
          ], 2.5),
          Peekaboo: () => animFrames([
            [0x00, 0x00, 0x00, 0x00], [0x00, 0x08, 0x08, 0x00],
            [0x00, 0x1C, 0x1C, 0x00], [0x00, 0x3E, 0x3E, 0x00],
            [0x00, 0x7F, 0x7F, 0x00], [0x00, 0x3E, 0x3E, 0x00],
            [0x00, 0x1C, 0x1C, 0x00], [0x00, 0x08, 0x08, 0x00],
          ], 2.0),
        };
        const fn = modeAnims[displayMode];
        if (fn) {
          out += fn();
        } else {
          const F = { A:0x77,B:0x7C,C:0x39,D:0x5E,E:0x79,F:0x71,G:0x3D,H:0x76,I:0x30,J:0x1E,
            K:0x75,L:0x38,M:0x15,N:0x54,O:0x3F,P:0x73,Q:0x6B,R:0x50,S:0x6D,T:0x78,
            U:0x3E,V:0x1C,W:0x2A,X:0x76,Y:0x6E,Z:0x5B };
          const txt = displayMode.substring(0, 4).toUpperCase();
          const codes = [0,0,0,0];
          for (let i = 0; i < 4 && i < txt.length; i++) codes[i] = F[txt[i]] || CHAR[txt[i]] || 0;
          out += renderFrame(codes, false);
        }
      }
      out += `</g>`;
      return out;
    })() : ''}
    <circle cx="${cx}" cy="${baseBot - 2}" r="8" fill="transparent" style="cursor:pointer" class="toot-zone"/>
    ${isPlaying ? `
    <g style="pointer-events:none">
      <path d="M${cx + bW + 6} 140 Q${cx + bW + 18} 128 ${cx + bW + 6} 114" fill="none" stroke="${T.accent}" stroke-width="1.5" opacity="0.4">
        <animate attributeName="opacity" values="0.4;0.08;0.4" dur="1.8s" repeatCount="indefinite"/>
      </path>
      <path d="M${cx + bW + 10} 146 Q${cx + bW + 26} 128 ${cx + bW + 10} 108" fill="none" stroke="${T.accent}" stroke-width="1.2" opacity="0.2">
        <animate attributeName="opacity" values="0.2;0.03;0.2" dur="1.8s" begin="0.3s" repeatCount="indefinite"/>
      </path>
    </g>` : ''}
  </svg>`;

  const container = el('div', { style: { position: 'relative', margin: '0 auto', maxWidth: '170px' }});
  container.innerHTML = svg;

  setTimeout(() => {
    container.querySelectorAll('.body-tap').forEach(e => {
      e.addEventListener('click', () => { homePanel = homePanel === 'light' ? null : 'light'; updateUI(); });
    });
    container.querySelectorAll('.display-area').forEach(e => {
      e.addEventListener('click', () => { homePanel = homePanel === 'display' ? null : 'display'; updateUI(); });
    });
    container.querySelectorAll('.toot-zone').forEach(e => {
      e.addEventListener('click', (ev) => {
        ev.stopPropagation();
        apiPost('button/toot/press').catch(() => {});
        const pop = document.createElement('div');
        pop.textContent = 'toot!';
        Object.assign(pop.style, {
          position: 'absolute', left: '50%', bottom: '0',
          transform: 'translateX(-50%)', padding: '4px 12px',
          background: T.accent, color: T.bg, borderRadius: '8px',
          fontSize: '13px', fontWeight: '700', pointerEvents: 'none',
          opacity: '1', transition: 'opacity 0.6s, transform 0.6s'
        });
        container.appendChild(pop);
        requestAnimationFrame(() => { pop.style.opacity = '0'; pop.style.transform = 'translateX(-50%) translateY(-20px)'; });
        setTimeout(() => pop.remove(), 700);
      });
    });
  }, 0);

  return container;
}

// ============================================================
//  HOME TAB
// ============================================================

function homeLightPanel() {
  const light = findEntity('light', 'light');
  const isOn = light && light.state === 'ON';
  const brightness = isOn && light.brightness !== undefined ? Math.round(light.brightness * 100) : 50;

  return card(
    toggle('Light', isOn, on => apiPost(`light/light/turn_${on ? 'on' : 'off'}`)),
    isOn ? slider('Brightness', brightness, 0, 100, '%', v => apiPost(`light/light/turn_on?brightness=${Math.round(v * 2.55)}`)) : null,
    isOn ? el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '6px', marginTop: '4px' }},
      ...LIGHT_PRESETS.map(p => {
        const bg = p.mode === 'white' ? '#fff5e6' : `rgb(${p.r},${p.g},${p.b})`;
        return el('button', {
          onclick: () => p.mode === 'white' ? apiPost('light/light/turn_on?white=255') : apiPost(`light/light/turn_on?r=${p.r}&g=${p.g}&b=${p.b}`),
          style: { background: bg, border: `2px solid ${T.border}`, borderRadius: '10px', padding: '10px 2px', cursor: 'pointer', fontSize: '10px', fontWeight: '600', color: p.mode === 'white' || (p.r + p.g + p.b > 500) ? '#1b2838' : '#fff', textAlign: 'center', minHeight: '44px' }
        }, p.name);
      })
    ) : null,
    isOn ? el('button', {
      onclick: () => openOverlay('light', 'Home'),
      style: { background: 'none', border: 'none', cursor: 'pointer', color: T.accent, fontSize: '12px', fontWeight: '600', padding: '0', marginTop: '8px', minHeight: '44px' }
    }, el('span', { style: { display: 'inline-flex', alignItems: 'center', gap: '4px' }}, el('span', null, 'Effects & more'), icon('chev'))) : null
  );
}

function homeDisplayPanel() {
  const display = findEntity('select', 'display');
  const clockDisp = findEntity('switch', 'clock_display');
  const displayOn = clockDisp && clockDisp.state === 'ON';
  const currentMode = display ? display.value : 'Clock';
  const quickModes = ['Clock', 'Bunny', 'Moon', 'Zzz', 'Sunrise', 'Twinkle', 'Waves', 'Equalizer'];

  return card(
    clockDisp ? toggle('Clock Display', displayOn, on => apiPost(`switch/clock_display/turn_${on ? 'on' : 'off'}`)) : null,
    displayOn ? el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px', marginBottom: '10px' }},
      ...quickModes.map(m => el('button', {
        onclick: () => apiPost(`select/display/set?option=${encodeURIComponent(m)}`),
        style: {
          background: m === currentMode ? T.accent : T.surface2, color: m === currentMode ? T.bg : T.text,
          border: `1px solid ${m === currentMode ? T.accent : T.border}`,
          borderRadius: '10px', padding: '10px 4px', cursor: 'pointer',
          fontSize: '12px', fontWeight: m === currentMode ? '700' : '400',
          textAlign: 'center', minHeight: '44px'
        }
      }, m))
    ) : null,
    el('button', {
      onclick: () => openOverlay('display', 'Home'),
      style: { background: 'none', border: 'none', cursor: 'pointer', color: T.accent, fontSize: '12px', fontWeight: '600', padding: '0', minHeight: '44px' }
    }, el('span', { style: { display: 'inline-flex', alignItems: 'center', gap: '4px' }}, el('span', null, 'All modes'), icon('chev')))
  );
}

function homeTab() {
  const vol = findEntity('number', 'volume');
  const light = findEntity('light', 'light');
  const isLightOn = light && light.state === 'ON';
  const brightness = isLightOn && light.brightness !== undefined ? Math.round(light.brightness * 100) : 0;
  const volVal = vol ? Number(vol.value) : 40;

  return el('div', null,
    el('div', { style: { padding: '8px 0', textAlign: 'center' }}, deviceSVG()),

    card(slider(null, volVal, 0, 100, '%', v => apiPost(`number/volume/set?value=${v}`), true)),

    el('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', marginBottom: '12px' }},
      el('button', {
        onclick: () => { homePanel = homePanel === 'light' ? null : 'light'; updateUI(); },
        style: {
          background: homePanel === 'light' ? T.accent : T.surface, borderRadius: T.r, padding: '14px',
          border: `1px solid ${homePanel === 'light' ? T.accent : T.border}`, boxShadow: T.shadow,
          cursor: 'pointer', textAlign: 'left', display: 'block', width: '100%'
        }
      },
        el('div', { style: { fontSize: '11px', color: homePanel === 'light' ? T.bg + 'cc' : T.dim, marginBottom: '2px' }}, 'Light'),
        el('div', { style: { fontSize: '15px', fontWeight: '700', color: homePanel === 'light' ? T.bg : (isLightOn ? T.accent : T.text) }},
          isLightOn ? `${brightness}%` : 'Off')
      ),
      (() => {
        const clockDisp = findEntity('switch', 'clock_display');
        const displayOn = clockDisp && clockDisp.state === 'ON';
        const display = findEntity('select', 'display');
        const mode = display ? display.value : 'Clock';
        return el('button', {
          onclick: () => { homePanel = homePanel === 'display' ? null : 'display'; updateUI(); },
          style: {
            background: homePanel === 'display' ? T.accent : T.surface, borderRadius: T.r, padding: '14px',
            border: `1px solid ${homePanel === 'display' ? T.accent : T.border}`, boxShadow: T.shadow,
            cursor: 'pointer', textAlign: 'left', display: 'block', width: '100%'
          }
        },
          el('div', { style: { fontSize: '11px', color: homePanel === 'display' ? T.bg + 'cc' : T.dim, marginBottom: '2px' }}, 'Display'),
          el('div', { style: { fontSize: '15px', fontWeight: '700', color: homePanel === 'display' ? T.bg : (displayOn ? T.accent : T.text) }},
            displayOn ? mode : 'Off')
        );
      })()
    ),

    homePanel === 'light' ? homeLightPanel() : null,
    homePanel === 'display' ? homeDisplayPanel() : null,

    (() => {
      const custom = loadScenes();
      const customNames = new Set(custom.map(s => s.name));
      const merged = [...DEFAULT_SCENES.filter(d => !customNames.has(d.name)), ...custom];
      const drifted = sceneDrifted();
      const wrap = el('div', { style: { marginBottom: '12px' }});

      const chips = el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))', gap: '8px' }},
        ...merged.map(s => {
          const isActive = activeScene && activeScene.name === s.name;
          const lc = s.light && s.light.on ? `rgb(${s.light.r || 255},${s.light.g || 200},${s.light.b || 150})` : T.surface2;
          return el('button', {
            onclick: () => isActive ? openSceneEditor(s, 'Home') : applyScene(s),
            style: {
              background: isActive ? T.accentDim : T.surface, color: T.text,
              border: `2px solid ${isActive ? T.accent : T.border}`, borderRadius: '12px',
              padding: '10px 6px 8px', cursor: 'pointer', fontSize: '11px', fontWeight: '600',
              display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '6px',
              textAlign: 'center'
            }
          },
            el('div', { style: {
              width: '36px', height: '36px', borderRadius: '50%',
              background: lc, border: `2px solid ${isActive ? T.accent : T.border}`,
              boxShadow: s.light && s.light.on ? `0 0 8px ${lc}` : 'none'
            }}),
            el('span', { style: { lineHeight: '1.2' }}, s.name)
          );
        })
      );
      wrap.appendChild(chips);

      if (drifted && !sceneSaveMode) {
        const bar = el('div', { style: {
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          marginTop: '8px', padding: '8px 12px',
          background: T.surface2, borderRadius: T.r, border: `1px solid ${T.border}`
        }},
          el('span', { style: { fontSize: '12px', color: T.dim }},
            `Edited from ${activeScene.name}`),
          el('div', { style: { display: 'flex', gap: '6px' }},
            btn('Save', () => {
              saveSceneFromCurrent(activeScene.name);
            }, T.accent, { color: T.bg, fontSize: '11px', padding: '8px 14px', minHeight: '36px' }),
            btn('Save as...', () => { sceneSaveMode = true; updateUI(); },
              T.surface, { color: T.text, fontSize: '11px', padding: '5px 12px', border: `1px solid ${T.border}` })
          )
        );
        wrap.appendChild(bar);
      } else if (drifted && sceneSaveMode) {
        const inp = el('input', { type: 'text', value: activeScene.name + ' (copy)', style: {
          flex: '1', background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px',
          padding: '7px 12px', fontSize: '13px', color: T.text, fontFamily: 'inherit', marginRight: '6px'
        }});
        const bar = el('div', { style: {
          display: 'flex', alignItems: 'center',
          marginTop: '8px', padding: '8px 12px',
          background: T.surface2, borderRadius: T.r, border: `1px solid ${T.border}`
        }},
          inp,
          btn('Save', () => {
            const name = inp.value.trim();
            if (name) { sceneSaveMode = false; saveSceneFromCurrent(name); }
          }, T.accent, { color: T.bg, fontSize: '11px', padding: '8px 14px', minHeight: '36px' }),
          btn('Cancel', () => { sceneSaveMode = false; updateUI(); },
            'transparent', { color: T.dim, fontSize: '11px', padding: '5px 8px' })
        );
        wrap.appendChild(bar);
        setTimeout(() => { inp.focus(); inp.select(); }, 0);
      } else {
        sceneSaveMode = false;
      }

      return wrap;
    })()
  );
}

// ============================================================
//  SOUNDS TAB
// ============================================================

function soundsTab() {
  const sound = findEntity('select', 'sound');
  const vol = findEntity('number', 'volume');
  const cur = sound ? sound.value : 'Off';
  const volVal = vol ? Number(vol.value) : 40;
  if (!window._soundCatOpen) window._soundCatOpen = {};

  const recents = loadRecentSounds();
  const availRecents = sound && sound.option ? recents.filter(s => sound.option.includes(s)) : [];

  const els = [];

  if (availRecents.length) {
    els.push(el('div', { style: { marginBottom: '12px' }},
      el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '6px' }}, 'Recently Played'),
      el('div', { style: { display: 'flex', gap: '8px', overflowX: 'auto', paddingBottom: '4px' }},
        ...availRecents.map(s => el('button', {
          onclick: () => apiPost(`select/sound/set?option=${encodeURIComponent(s)}`),
          style: {
            background: s === cur ? T.accent : T.surface2, color: s === cur ? T.bg : T.text,
            border: `1px solid ${s === cur ? T.accent : T.border}`, borderRadius: '10px',
            padding: '10px 16px', cursor: 'pointer', fontSize: '12px', fontWeight: s === cur ? '700' : '400',
            whiteSpace: 'nowrap', flexShrink: '0', minHeight: '44px'
          }
        }, s))
      )
    ));
  }

  const favs = loadFavSounds();
  const availFavs = favs.filter(s => sound && sound.option && sound.option.includes(s));
  if (availFavs.length) {
    els.push(el('div', { style: { marginBottom: '12px' }},
      el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '6px' }}, 'Favorites'),
      el('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' }},
        ...availFavs.map(s => el('button', {
          onclick: () => apiPost(`select/sound/set?option=${encodeURIComponent(s)}`),
          style: {
            background: s === cur ? T.accent : T.surface2, color: s === cur ? T.bg : T.text,
            border: `1px solid ${s === cur ? T.accent : T.border}`, borderRadius: '10px',
            padding: '10px 16px', cursor: 'pointer', fontSize: '12px', fontWeight: s === cur ? '700' : '400',
            minHeight: '44px'
          }
        }, s))
      )
    ));
  }

  els.push(card(slider('Volume', volVal, 0, 100, '%', v => apiPost(`number/volume/set?value=${v}`))));

  const searchWrap = el('div', { style: { position: 'relative', marginBottom: '12px' }});
  const searchIcon = document.createElement('div');
  searchIcon.style.cssText = `position:absolute;left:12px;top:50%;transform:translateY(-50%);pointer-events:none;color:${T.dim};line-height:0`;
  searchIcon.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/></svg>';
  searchWrap.appendChild(searchIcon);
  const searchInp = el('input', {
    type: 'text', value: soundSearch, placeholder: 'Search sounds...',
    style: {
      width: '100%', boxSizing: 'border-box', background: T.surface,
      border: `1px solid ${T.border}`, borderRadius: '12px',
      padding: '10px 14px 10px 36px', fontSize: '14px', color: T.text, fontFamily: 'inherit'
    },
    oninput: function() { soundSearch = this.value; updateUI(); }
  });
  searchWrap.appendChild(searchInp);
  els.push(searchWrap);

  if (soundSearch) {
    setTimeout(() => {
      const inp = root && root.querySelector('input[placeholder="Search sounds..."]');
      if (inp) { inp.focus(); inp.selectionStart = inp.selectionEnd = soundSearch.length; }
    }, 0);
  }

  els.push(el('div', { style: { marginBottom: '8px' }},
    el('button', {
      onclick: () => apiPost('select/sound/set?option=Off'),
      style: {
        background: cur === 'Off' ? T.dim : T.surface2, color: cur === 'Off' ? T.bg : T.text,
        border: `1px solid ${cur === 'Off' ? T.dim : T.border}`, borderRadius: '10px',
        padding: '10px 16px', cursor: 'pointer', fontSize: '12px', fontWeight: '600', minHeight: '44px'
      }
    }, 'Off')
  ));

  if (cur === 'Off' && !availRecents.length && !soundSearch) {
    els.push(el('div', { style: { textAlign: 'center', padding: '24px 16px', margin: '8px 0' }},
      icon('note', { opacity: '0.3', marginBottom: '8px' }),
      el('div', { style: { fontSize: '14px', color: T.dim, marginBottom: '4px' }}, 'No sound playing'),
      el('div', { style: { fontSize: '12px', color: T.dim, opacity: '0.7' }}, 'Pick a sound below')
    ));
  }

  if (sound && sound.option) {
    const filter = soundSearch.toLowerCase();
    Object.entries(SOUND_CATEGORIES).forEach(([catName, sounds]) => {
      const available = sounds.filter(s => sound.option.includes(s));
      if (!available.length) return;

      const filtered = filter ? available.filter(s => s.toLowerCase().includes(filter)) : available;
      if (filter && !filtered.length) return;

      const isOpen = !!window._soundCatOpen[catName] || !!filter;
      const hasActive = available.includes(cur);

      els.push(el('div', { style: { marginBottom: '2px' }},
        el('button', {
          onclick: () => { window._soundCatOpen[catName] = !isOpen; updateUI(); },
          style: {
            display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%',
            padding: '12px 0', background: 'none', border: 'none', cursor: 'pointer',
            borderBottom: isOpen ? 'none' : `1px solid ${T.border}`, minHeight: '48px'
          }
        },
          el('span', { style: { fontSize: '12px', fontWeight: '700', color: hasActive ? T.accent : T.dim, textTransform: 'uppercase', letterSpacing: '0.04em' }},
            catName + (hasActive && !filter ? ` \xb7 ${cur}` : '')),
          icon(isOpen ? 'chevUp' : 'chevDown', { color: T.dim })
        ),
        isOpen ? el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: '8px', paddingBottom: '12px', borderBottom: `1px solid ${T.border}` }},
          ...(filter ? filtered : available).map(s => {
            const isFav = favs.includes(s);
            const isPreviewing = previewingSound === s;
            const active = s === cur;
            const tile = el('div', {
              style: {
                background: active ? T.accent : T.surface2,
                border: `1px solid ${active ? T.accent : T.border}`,
                borderRadius: '10px', overflow: 'hidden', display: 'flex', flexDirection: 'column'
              }
            },
              el('button', {
                onclick: () => { if (previewTimer) { clearTimeout(previewTimer); previewTimer = null; previewingSound = null; previewPrevSound = null; } apiPost(`select/sound/set?option=${encodeURIComponent(s)}`); },
                style: {
                  background: 'none', color: active ? (T.dark ? T.bg : '#fff') : T.text,
                  border: 'none', padding: '8px 6px 4px', cursor: 'pointer',
                  fontSize: '12px', fontWeight: active ? '700' : '400',
                  textAlign: 'center', flex: '1', minHeight: '32px', lineHeight: '1.2'
                }
              }, s),
              el('div', { style: { display: 'flex', justifyContent: 'space-between', padding: '0 6px 5px' }},
                el('button', {
                  onclick: (e) => { e.stopPropagation(); previewSound(s); },
                  title: isPreviewing ? 'Stop preview' : 'Preview 5s',
                  style: {
                    width: '20px', height: '20px', borderRadius: '50%',
                    background: isPreviewing ? T.coral : 'transparent', border: 'none',
                    cursor: 'pointer', fontSize: '8px', lineHeight: '20px', textAlign: 'center',
                    color: isPreviewing ? '#fff' : (active ? (T.dark ? T.bg+'99' : '#fff9') : T.dim), padding: '0'
                  }
                }, icon(isPreviewing ? 'stop' : 'play')),
                el('button', {
                  onclick: (e) => { e.stopPropagation(); toggleFav(s); updateUI(); },
                  style: {
                    width: '20px', height: '20px', borderRadius: '50%',
                    background: 'none', border: 'none',
                    cursor: 'pointer', lineHeight: '0', display: 'flex', alignItems: 'center', justifyContent: 'center',
                    color: isFav ? (active ? (T.dark ? T.bg : '#fff') : T.accent) : (active ? (T.dark ? T.bg+'99' : '#fff9') : T.dim), padding: '0'
                  }
                }, icon(isFav ? 'starOn' : 'starOff'))
              )
            );
            return tile;
          })
        ) : null
      ));
    });
  }

  const packEls = Object.entries(SOUND_PACKS).map(([name, pack]) => {
    const isOpen = !!window._soundPackOpen?.[name];
    const avail = sound?.option ? pack.sounds.filter(s => sound.option.includes(s)) : [];
    const installed = avail.length > 0;
    return card(
      el('button', {
        onclick: () => { if (!window._soundPackOpen) window._soundPackOpen = {}; window._soundPackOpen[name] = !isOpen; updateUI(); },
        style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', padding: '0', background: 'none', border: 'none', cursor: 'pointer' }
      },
        el('div', null,
          el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text }}, name),
          el('div', { style: { fontSize: '12px', color: T.dim, marginTop: '2px' }}, pack.desc)
        ),
        el('span', { style: { fontSize: '11px', color: installed ? T.ok : T.dim, fontWeight: '600', whiteSpace: 'nowrap', marginLeft: '12px' }},
          installed ? `${avail.length} available` : 'Not installed')
      ),
      isOpen ? el('div', { style: { marginTop: '10px' }},
        installed ? el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: '8px' }},
          ...avail.map(s => el('button', {
            onclick: () => apiPost(`select/sound/set?option=${encodeURIComponent(s)}`),
            style: {
              background: s === cur ? T.accent : T.surface2, color: s === cur ? T.bg : T.text,
              border: `1px solid ${s === cur ? T.accent : T.border}`,
              borderRadius: '10px', padding: '10px 8px', cursor: 'pointer', fontSize: '12px',
              textAlign: 'center', minHeight: '44px'
            }
          }, s))
        ) : el('div', { style: { fontSize: '12px', color: T.dim }},
          `${pack.sounds.length} stories from ${pack.folder}/. Add the converted audio files to the SD card to enable this pack.`)
      ) : null
    );
  });

  if (packEls.length) {
    els.push(el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, margin: '20px 0 8px' }}, 'Sound Packs'));
    els.push(...packEls);
  }

  return el('div', null, ...els);
}

// ============================================================
//  SCHEDULE TAB
// ============================================================

function scheduleTab() {
  return scheduleSettings();
}

// ============================================================
//  SETTINGS TAB
// ============================================================

function settingsTab() {
  const toddlerLock = findEntity('switch', 'toddler_lock');
  const lockOn = toddlerLock && toddlerLock.state === 'ON';

  const rows = [
    { id: 'scenes', label: 'Scenes', desc: () => { const s = loadScenes(); return s.length ? `${s.length} saved` : '5 defaults'; }},
    { id: 'music', label: 'Music', desc: () => '' },
    { id: 'wifi', label: 'WiFi', desc: () => { const w = findEntity('text_sensor', 'wifi_ssid'); return w ? w.value : ''; }},
    { id: 'buttons', label: 'Buttons', desc: () => lockOn ? 'Locked' : '' },
    { id: 'device', label: 'Device', desc: () => '' },
    { id: 'theme', label: 'Theme', desc: () => (THEMES[currentTheme] || THEMES.dark).name },
  ];

  return el('div', null,
    toddlerLock ? card(
      toggle('Toddler Lock', lockOn, on => apiPost(`switch/toddler_lock/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '12px', color: T.dim }},
        lockOn ? 'Touch ring, volume, and brightness buttons disabled.' : 'All buttons active.')
    ) : null,

    el('div', { style: { background: T.surface, borderRadius: '14px', border: `1px solid ${T.border}`, overflow: 'hidden' }},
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

function captureCurrentState() {
  const vol = findEntity('number', 'volume');
  const sound = findEntity('select', 'sound');
  const light = findEntity('light', 'light');
  const display = findEntity('select', 'display');
  const clockDisp = findEntity('switch', 'clock_display');
  return {
    volume: vol ? Number(vol.value) : 40,
    sound: sound ? sound.value : 'Off',
    light: light ? { on: light.state === 'ON', brightness: light.brightness !== undefined ? Math.round(light.brightness * 100) : 50, r: light.color ? light.color.r : 255, g: light.color ? light.color.g : 255, b: light.color ? light.color.b : 255, effect: light.effect || 'None' } : null,
    display: display ? display.value : 'Clock',
    clockDisplay: clockDisp ? clockDisp.state === 'ON' : true
  };
}

function applyScene(scene) {
  activeScene = scene;
  sceneAppliedAt = Date.now();
  setTimeout(updateUI, 2100);
  if (scene.volume !== undefined) apiPost(`number/volume/set?value=${scene.volume}`);
  if (scene.sound) apiPost(`select/sound/set?option=${encodeURIComponent(scene.sound)}`);
  if (scene.display) apiPost(`select/display/set?option=${encodeURIComponent(scene.display)}`);
  if (scene.clockDisplay !== undefined) apiPost(`switch/clock_display/turn_${scene.clockDisplay ? 'on' : 'off'}`);
  if (scene.light) {
    if (!scene.light.on) { apiPost('light/light/turn_off'); }
    else {
      apiPost(`light/light/turn_on?brightness=${Math.round(scene.light.brightness * 2.55)}&r=${scene.light.r}&g=${scene.light.g}&b=${scene.light.b}`);
      if (scene.light.effect && scene.light.effect !== 'None') apiPost(`light/light/turn_on?effect=${encodeURIComponent(scene.light.effect)}`);
    }
  }
  updateUI();
}

function sceneDrifted() {
  if (!activeScene) return false;
  if (Date.now() - sceneAppliedAt < 2000) return false;
  const cur = captureCurrentState();
  const sc = activeScene;
  if (sc.volume !== undefined && Math.abs(cur.volume - sc.volume) > 2) return true;
  if (sc.sound && cur.sound !== sc.sound) return true;
  if (sc.display && cur.display !== sc.display) return true;
  if (sc.clockDisplay !== undefined && cur.clockDisplay !== sc.clockDisplay) return true;
  if (sc.light) {
    const cl = cur.light;
    if (!cl) return true;
    if (sc.light.on !== cl.on) return true;
    if (sc.light.on && cl.on) {
      if (Math.abs((sc.light.brightness || 50) - cl.brightness) > 3) return true;
      if (Math.abs((sc.light.r || 255) - cl.r) > 10) return true;
      if (Math.abs((sc.light.g || 255) - cl.g) > 10) return true;
      if (Math.abs((sc.light.b || 255) - cl.b) > 10) return true;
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

  function chipPicker(options, current, onChange) {
    return el('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '8px' }},
      ...options.map(o => el('button', {
        onclick: () => { onChange(o); updateUI(); },
        style: {
          background: o === current ? T.accent : T.surface2, color: o === current ? T.bg : T.text,
          border: `1px solid ${o === current ? T.accent : T.border}`, borderRadius: '10px',
          padding: '8px 14px', cursor: 'pointer', fontSize: '12px', fontWeight: o === current ? '700' : '400',
          minHeight: '38px'
        }
      }, o))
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

      field('Sound', chipPicker(
        ['Off', ...soundOpts.filter(o => o !== 'Off').slice(0, 15)],
        sc.sound || 'Off',
        v => { sc.sound = v; }
      )),

      field('Volume', slider(null, sc.volume || 0, 0, 100, '%', v => { sc.volume = v; })),

      field('Display', chipPicker(
        DISPLAY_MODES.slice(0, 10),
        sc.display || 'Clock',
        v => { sc.display = v; }
      )),

      field('Clock Display', el('div', { style: { display: 'flex', gap: '8px' }},
        ...['On', 'Off'].map(v => el('button', {
          onclick: () => { sc.clockDisplay = v === 'On'; updateUI(); },
          style: {
            background: (sc.clockDisplay ? 'On' : 'Off') === v ? T.accent : T.surface2,
            color: (sc.clockDisplay ? 'On' : 'Off') === v ? T.bg : T.text,
            border: `1px solid ${(sc.clockDisplay ? 'On' : 'Off') === v ? T.accent : T.border}`,
            borderRadius: '20px', padding: '5px 14px', cursor: 'pointer', fontSize: '12px', fontWeight: '600'
          }
        }, v))
      ))
    ),

    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Light'),
      el('div', { style: { display: 'flex', gap: '8px', marginBottom: '12px' }},
        ...['On', 'Off'].map(v => el('button', {
          onclick: () => {
            if (!sc.light) sc.light = { on: true, brightness: 50, r: 255, g: 200, b: 150, effect: 'None' };
            sc.light.on = v === 'On';
            updateUI();
          },
          style: {
            background: (sc.light && sc.light.on ? 'On' : 'Off') === v ? T.accent : T.surface2,
            color: (sc.light && sc.light.on ? 'On' : 'Off') === v ? T.bg : T.text,
            border: `1px solid ${(sc.light && sc.light.on ? 'On' : 'Off') === v ? T.accent : T.border}`,
            borderRadius: '20px', padding: '5px 14px', cursor: 'pointer', fontSize: '12px', fontWeight: '600'
          }
        }, v))
      ),
      sc.light && sc.light.on ? el('div', null,
        field('Brightness', slider(null, sc.light.brightness || 50, 1, 100, '%', v => { sc.light.brightness = v; })),
        field('Color', el('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '6px' }},
          ...LIGHT_PRESETS.filter(p => !p.mode).map(p => {
            const bg = `rgb(${p.r},${p.g},${p.b})`;
            const isSel = sc.light.r === p.r && sc.light.g === p.g && sc.light.b === p.b;
            return el('button', {
              onclick: () => { sc.light.r = p.r; sc.light.g = p.g; sc.light.b = p.b; updateUI(); },
              style: {
                width: '32px', height: '32px', borderRadius: '50%', background: bg, cursor: 'pointer',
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
    const desc = [s.sound !== 'Off' ? s.sound : null, s.light && s.light.on ? `Light ${s.light.brightness}%` : null, s.volume !== undefined ? `Vol ${s.volume}%` : null].filter(Boolean).join(' \xb7 ');
    return el('div', { style: {
      display: 'flex', alignItems: 'center', gap: '10px', padding: '12px',
      background: T.surface2, borderRadius: '12px', marginBottom: '8px'
    }},
      el('div', { style: { flex: '1', minWidth: '0', cursor: 'pointer' }, onclick: () => openSceneEditor(s, 'Scenes') },
        el('div', { style: { fontWeight: '700', fontSize: '14px', color: T.text, marginBottom: '2px' }},
          s.name, isDefault ? el('span', { style: { fontSize: '10px', color: T.dim, fontWeight: '400', marginLeft: '6px' }}, 'default') : null),
        el('div', { style: { fontSize: '11px', color: T.dim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}, desc)
      ),
      btn('Edit', () => openSceneEditor(s, 'Scenes'), T.surface, { padding: '6px 14px', fontSize: '11px', color: T.text, border: `1px solid ${T.border}` })
    );
  }

  return el('div', null,
    card(
      el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '8px' }}, 'Default Scenes'),
      ...DEFAULT_SCENES.map(s => {
        const override = custom.find(c => c.name === s.name);
        return sceneRow(override || s, !override);
      }),
      custom.filter(s => !DEFAULT_SCENES.some(d => d.name === s.name)).length ? el('div', { style: { fontSize: '12px', fontWeight: '700', color: T.dim, marginBottom: '8px', marginTop: '12px' }}, 'Custom Scenes') : null,
      ...custom.filter(s => !DEFAULT_SCENES.some(d => d.name === s.name)).map(s => sceneRow(s, false))
    ),
    el('div', { style: { textAlign: 'center', paddingTop: '4px' }},
      btn('New scene from current', () => {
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
    el('div', { style: { padding: '8px 0', textAlign: 'center' }}, deviceSVG()),
    card(
      toggle('Light', isOn, on => apiPost(`light/light/turn_${on ? 'on' : 'off'}`)),
      isOn ? slider('Brightness', brightness, 0, 100, '%', v => apiPost(`light/light/turn_on?brightness=${Math.round(v * 2.55)}`)) : null
    ),
    isOn ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Color'),
      el('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px', marginBottom: '12px' }},
        ...LIGHT_PRESETS.map(p => {
          const bg = p.mode === 'white' ? 'linear-gradient(135deg, #fff5e6, #ffe8cc)' : `rgb(${p.r},${p.g},${p.b})`;
          return el('button', {
            onclick: () => p.mode === 'white' ? apiPost('light/light/turn_on?white=255') : apiPost(`light/light/turn_on?r=${p.r}&g=${p.g}&b=${p.b}`),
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
      chipBar(['None', 'Audio Reactive', 'Beat'], effect, e => apiPost(`light/light/turn_on?effect=${encodeURIComponent(e)}`)),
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
          if (dc) parts.push(slider('Decay', Number(dc.value), 40, 600, 'ms', v => apiPost(`number/beat_decay/set?value=${v}`)));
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
    el('div', { style: { padding: '8px 0', textAlign: 'center' }}, deviceSVG()),
    clockDisp ? card(toggle('Clock Display', clockDisp.state === 'ON', on => apiPost(`switch/clock_display/turn_${on ? 'on' : 'off'}`))) : null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Display Mode'),
      chipBar(DISPLAY_MODES, currentMode, m => apiPost(`select/display/set?option=${encodeURIComponent(m)}`))
    ),
    face ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Face'),
      chipBar(['Talk', 'Surprised', 'Happy', 'Wink'], face.value, f => apiPost(`select/face/set?option=${encodeURIComponent(f)}`))
    ) : null,
    currentMode === 'Ticker' && displayText ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Ticker Text'),
      textInput(displayText.value, 'Scroll message...', v => apiPost(`text/display_text/set?value=${encodeURIComponent(v)}`)),
      (() => { const sp = findEntity('number', 'ticker_speed'); return sp ? slider('Speed', Number(sp.value), 100, 1000, 'ms', v => apiPost(`number/ticker_speed/set?value=${v}`)) : null; })()
    ) : null,
    displayMsg ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Flash Message'),
      textInput('', 'Show on display...', v => apiPost(`text/display_message/set?value=${encodeURIComponent(v)}`))
    ) : null
  );
}

function scheduleSettings() {
  const scheduleOn = findEntity('switch', 'schedule');
  const bedtime = findEntity('datetime', 'bedtime');
  const wakeTime = findEntity('datetime', 'wake_time');
  const bedtimeSound = findEntity('select', 'bedtime_sound');
  const storyLight = findEntity('switch', 'story_light');

  function timeStr(val) {
    if (!val) return '--:--';
    const h = Math.floor(val / 3600), m = Math.floor((val % 3600) / 60);
    return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}`;
  }

  return el('div', null,
    scheduleOn ? card(
      toggle('Schedule', scheduleOn.state === 'ON', on => apiPost(`switch/schedule/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '12px', color: T.dim, marginTop: '4px' }}, 'Bedtime dims light and plays sound. Wake restores the clock.')
    ) : null,
    bedtime ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Bedtime'),
      el('input', {
        type: 'time', value: timeStr(bedtime.value),
        style: { background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', padding: '8px 12px', color: T.text, fontSize: '14px', fontFamily: 'inherit', colorScheme: T.dark ? 'dark' : 'light' },
        onchange: function() { const [h, m] = this.value.split(':').map(Number); apiPost(`datetime/bedtime/set?value=${h}:${m}:0`); }
      })
    ) : null,
    wakeTime ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Wake Time'),
      el('input', {
        type: 'time', value: timeStr(wakeTime.value),
        style: { background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', padding: '8px 12px', color: T.text, fontSize: '14px', fontFamily: 'inherit', colorScheme: T.dark ? 'dark' : 'light' },
        onchange: function() { const [h, m] = this.value.split(':').map(Number); apiPost(`datetime/wake_time/set?value=${h}:${m}:0`); }
      })
    ) : null,
    bedtimeSound && bedtimeSound.option ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Bedtime Sound'),
      selectInput(bedtimeSound.value, bedtimeSound.option, v => apiPost(`select/bedtime_sound/set?option=${encodeURIComponent(v)}`))
    ) : null,
    storyLight ? card(
      toggle('Story Light', storyLight.state === 'ON', on => apiPost(`switch/story_light/turn_${on ? 'on' : 'off'}`)),
      (() => { const d = findEntity('number', 'story_light_depth'); return d ? slider('Depth', Number(d.value), 0, 60, '%', v => apiPost(`number/story_light_depth/set?value=${v}`)) : null; })()
    ) : null
  );
}

function spotifySettings() {
  const url = findEntity('text', 'spotify_url');
  const urlVal = url ? url.value : '';
  const hasUrl = urlVal && urlVal.length > 0;

  return card(
    el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Spotify'),
    hasUrl ? el('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', marginBottom: '12px' }},
      el('button', {
        onclick: () => apiPost('button/play_spotify/press'),
        style: { width: '44px', height: '44px', borderRadius: '50%', background: '#1db954', border: 'none', cursor: 'pointer', color: '#fff', fontSize: '16px', flexShrink: '0' }
      }, icon('play', { transform: 'scale(2)' })),
      el('button', {
        onclick: () => apiPost('media_player/speaker/stop'),
        style: { width: '36px', height: '36px', borderRadius: '50%', background: T.surface2, border: `1px solid ${T.border}`, cursor: 'pointer', color: T.dim, fontSize: '11px', flexShrink: '0' }
      }, 'Stop'),
      el('div', { style: { fontSize: '12px', color: T.ok, fontWeight: '600' }}, 'Bridge connected')
    ) : null,
    el('div', { style: { fontSize: '12px', color: T.dim, marginBottom: '8px' }}, 'Bridge URL'),
    textInput(urlVal, 'http://192.168.1.x:8097/spotify.mp3', v => apiPost(`text/spotify_url/set?value=${encodeURIComponent(v)}`)),
    !hasUrl ? el('div', { style: { fontSize: '12px', color: T.dim, lineHeight: '1.5' }},
      'The device plays audio from an HTTP stream. Run the Spotify bridge on a computer on your network, then enter its URL.') : null
  );
}

let cardFiles = null;
let cardFilesLoading = false;
let cardBrowsePath = '';

function loadCardFiles(path) {
  cardFilesLoading = true;
  cardBrowsePath = path || '';
  updateUI();
  fetch(`${BASE}/card-list?path=${encodeURIComponent(cardBrowsePath)}`).then(r => r.json()).then(files => {
    cardFiles = files;
    cardFilesLoading = false;
    updateUI();
  }).catch(() => {
    cardFiles = null;
    cardFilesLoading = false;
    updateUI();
  });
}

function mediaSettings() {
  const cardPlay = findEntity('text', 'card_play');
  const cardAck = findEntity('text_sensor', 'card_ack');
  const syncStatus = findEntity('text_sensor', 'card_sync_status');
  const nowPlaying = findEntity('text_sensor', 'now_playing');
  const isPlaying = nowPlaying && nowPlaying.value;

  return el('div', null,
    isPlaying ? card(
      el('div', { style: { display: 'flex', alignItems: 'center', gap: '10px' }},
        el('div', { style: { flex: '1' }},
          el('div', { style: { fontSize: '11px', color: T.dim }}, 'Now Playing'),
          el('div', { style: { fontSize: '14px', fontWeight: '600', color: T.text }}, nowPlaying.value)
        ),
        btn('Stop', () => apiPost('text/card_play/set?value=STOP'), T.coral, { padding: '6px 14px', fontSize: '12px' })
      )
    ) : null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'SD Card'),
      el('div', { style: { display: 'flex', gap: '8px', marginBottom: '10px' }},
        btn('Browse Files', () => loadCardFiles(''), T.accent),
        btn('Sync from HA', () => apiPost('button/card_sync/press'), T.surface2)
      ),
      syncStatus && syncStatus.value ? el('div', { style: { fontSize: '12px', color: T.dim, marginBottom: '8px' }}, syncStatus.value) : null,
      el('div', { style: { fontSize: '12px', color: T.dim }}, 'Formats: WAV, MP3, FLAC, Opus')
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
      cardFiles.length === 0 ? el('div', { style: { fontSize: '13px', color: T.dim, padding: '8px 0' }}, 'Empty folder') : null,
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
              padding: '4px', flexShrink: '0'
            }
          }, icon('play'))
        );
      })
    ) : null
  );
}

function buttonSettings() {
  const toddlerLock = findEntity('switch', 'toddler_lock');
  const lockOn = toddlerLock && toddlerLock.state === 'ON';

  const buttons = [
    { name: 'Touch Ring', pin: 'GPIO33', stock: 'Tap: cycle favorites / Hold 3s: turn off', locked: true,
      note: 'Capacitive touch (SGL8022K). Disabled by Toddler Lock.' },
    { name: 'Nightlight', pin: 'OUT6', stock: 'Fixed warm yellow light', locked: false,
      note: 'Always active, even with Toddler Lock on.' },
    { name: 'Volume Up', pin: 'OUT4', stock: 'Increase volume', locked: true, note: null },
    { name: 'Volume Down', pin: 'OUT7', stock: 'Decrease volume', locked: true, note: null },
    { name: 'Brightness Up', pin: 'OUT5', stock: 'Increase light brightness', locked: true, note: null },
    { name: 'Brightness Down', pin: 'OUT8', stock: 'Decrease light brightness', locked: true, note: null },
    { name: 'Connect', pin: 'GPIO36', stock: 'Hold 2s: Bluetooth pairing', locked: false,
      note: 'Hold 10s at power-up: recovery reset.' },
  ];

  return el('div', null,
    toddlerLock ? card(
      toggle('Toddler Lock', lockOn, on => apiPost(`switch/toddler_lock/turn_${on ? 'on' : 'off'}`)),
      el('div', { style: { fontSize: '12px', color: T.dim }},
        lockOn ? 'Touch ring, volume, and brightness buttons disabled. Nightlight stays active.'
               : 'All buttons active.')
    ) : null,

    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Button Layout'),
      ...buttons.map(b => el('div', { style: {
        padding: '10px 0', borderBottom: `1px solid ${T.border}`, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start'
      }},
        el('div', null,
          el('div', { style: { fontSize: '13px', fontWeight: '600', color: T.text }},
            b.name, lockOn && b.locked ? el('span', { style: { fontSize: '10px', color: T.err, marginLeft: '6px' }}, 'LOCKED') : null),
          el('div', { style: { fontSize: '12px', color: T.dim, marginTop: '2px' }}, b.stock),
          b.note ? el('div', { style: { fontSize: '11px', color: T.dim, fontStyle: 'italic', marginTop: '2px' }}, b.note) : null
        ),
        el('div', { style: { fontSize: '10px', color: T.dim, fontFamily: 'monospace', flexShrink: '0', marginLeft: '10px', marginTop: '2px' }}, b.pin)
      ))
    ),

    card(
      el('div', { style: { fontSize: '12px', color: T.dim, lineHeight: '1.5' }},
        'Custom button bindings can be configured via the ESPHome YAML. ',
        'The defaults match the stock device behavior.')
    )
  );
}

let wifiScanResults = null;
let wifiScanning = false;
let wifiSaving = false;
let wifiSaveMsg = '';

function wifiScan() {
  wifiScanning = true;
  wifiScanResults = null;
  updateUI();
  fetch('/wifiscan').then(r => r.json()).then(nets => {
    const seen = new Set();
    wifiScanResults = nets.filter(n => n.ssid && !seen.has(n.ssid) && seen.add(n.ssid))
      .sort((a, b) => b.rssi - a.rssi);
    wifiScanning = false;
    updateUI();
  }).catch(() => {
    wifiScanResults = [];
    wifiScanning = false;
    updateUI();
  });
}

function wifiSave(ssid, password) {
  wifiSaving = true;
  wifiSaveMsg = '';
  updateUI();
  const body = new URLSearchParams({ ssid, password });
  fetch('/wifisave', { method: 'POST', body }).then(r => {
    wifiSaving = false;
    wifiSaveMsg = r.ok ? 'Saved. Device will reconnect...' : 'Failed to save.';
    updateUI();
  }).catch(() => {
    wifiSaving = false;
    wifiSaveMsg = 'Could not reach device.';
    updateUI();
  });
}

function wifiSettings() {
  const ssid = findEntity('text_sensor', 'wifi_ssid');
  const ip = findEntity('text_sensor', 'ip_address');
  const signal = findEntity('sensor', 'wifi_signal');
  const signalPct = findEntity('sensor', 'wifi_signal_pct');

  const sigVal = signal ? Number(signal.value) : null;
  const sigPct = signalPct ? Number(signalPct.value) : null;
  const sigColor = sigVal === null ? T.dim : sigVal > -50 ? T.ok : sigVal > -70 ? '#c0a030' : T.err;

  function stat(title, value, color) {
    return el('div', { style: { padding: '10px', background: T.surface2, borderRadius: '10px' }},
      el('div', { style: { fontSize: '11px', color: T.dim }}, title),
      el('div', { style: { fontSize: '14px', fontWeight: '600', color: color || T.text }}, value)
    );
  }

  function signalBars(rssi) {
    const bars = rssi > -50 ? 4 : rssi > -60 ? 3 : rssi > -70 ? 2 : 1;
    return el('span', { style: { display: 'inline-flex', gap: '1px', alignItems: 'flex-end', height: '12px', marginRight: '6px' }},
      ...[1,2,3,4].map(i => el('span', { style: {
        width: '3px', height: `${i * 3}px`, borderRadius: '1px',
        background: i <= bars ? T.accent : T.border
      }}))
    );
  }

  let newSsid = '';
  let newPass = '';

  const wrapper = el('div', null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Current Connection'),
      el('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }},
        stat('Network', ssid ? ssid.value : 'Not connected', ssid && ssid.value ? T.text : T.err),
        stat('Signal', sigPct !== null ? `${sigPct}%` : (sigVal !== null ? `${sigVal} dBm` : '...'), sigColor),
        stat('IP Address', ip ? ip.value : '...'),
        stat('RSSI', sigVal !== null ? `${sigVal} dBm` : '...')
      )
    ),

    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Connect to Network'),
      el('div', { style: { marginBottom: '10px' }},
        el('div', { style: { fontSize: '12px', color: T.dim, marginBottom: '4px' }}, 'SSID'),
        el('input', {
          type: 'text', placeholder: 'Network name',
          id: 'wifi-ssid-input',
          style: { width: '100%', background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', padding: '10px 12px', color: T.text, fontSize: '14px', fontFamily: 'inherit', colorScheme: T.dark ? 'dark' : 'light' }
        })
      ),
      el('div', { style: { marginBottom: '12px' }},
        el('div', { style: { fontSize: '12px', color: T.dim, marginBottom: '4px' }}, 'Password'),
        el('input', {
          type: 'password', placeholder: 'Password',
          id: 'wifi-pass-input',
          style: { width: '100%', background: T.surface2, border: `1px solid ${T.border}`, borderRadius: '10px', padding: '10px 12px', color: T.text, fontSize: '14px', fontFamily: 'inherit', colorScheme: T.dark ? 'dark' : 'light' }
        })
      ),
      el('div', { style: { display: 'flex', gap: '8px' }},
        btn('Connect', () => {
          const s = document.getElementById('wifi-ssid-input');
          const p = document.getElementById('wifi-pass-input');
          if (s && s.value) wifiSave(s.value, p ? p.value : '');
        }, T.accent),
        btn('Scan', () => wifiScan(), T.surface2)
      ),
      wifiSaving ? el('div', { style: { fontSize: '12px', color: T.dim, marginTop: '8px' }}, 'Connecting...') : null,
      wifiSaveMsg ? el('div', { style: { fontSize: '12px', color: wifiSaveMsg.startsWith('Saved') ? T.ok : T.err, marginTop: '8px' }}, wifiSaveMsg) : null
    ),

    wifiScanning ? card(
      el('div', { style: { fontSize: '13px', color: T.dim, textAlign: 'center', padding: '12px' }}, 'Scanning...')
    ) : null,

    wifiScanResults && wifiScanResults.length > 0 ? card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '10px' }}, 'Available Networks'),
      ...wifiScanResults.map(net =>
        el('button', {
          onclick: () => {
            const inp = document.getElementById('wifi-ssid-input');
            if (inp) { inp.value = net.ssid; inp.focus(); }
          },
          style: {
            display: 'flex', alignItems: 'center', width: '100%', padding: '10px',
            background: 'none', border: 'none', borderBottom: `1px solid ${T.border}`,
            cursor: 'pointer', textAlign: 'left', color: T.text, fontSize: '14px', fontFamily: 'inherit'
          }
        },
          signalBars(net.rssi),
          el('span', { style: { flex: '1' }}, net.ssid),
          net.secure !== false ? icon('check', { color: T.dim, opacity: '0.4' }) : null
        )
      )
    ) : null,

    wifiScanResults && wifiScanResults.length === 0 ? card(
      el('div', { style: { fontSize: '13px', color: T.dim, textAlign: 'center', padding: '12px' }}, 'No networks found. Scan is only available when connected to the device hotspot.')
    ) : null,

    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '8px' }}, 'Other Methods'),
      el('div', { style: { fontSize: '12px', color: T.dim, lineHeight: '1.6' }},
        el('strong', null, 'Improv BLE'), ' - Use the ',
        el('a', { href: 'https://www.improv-wifi.com/', target: '_blank', style: { color: T.accent }}, 'Improv WiFi'),
        ' app. The device broadcasts as "Unhatched" over Bluetooth when WiFi is not connected.'),
      el('div', { style: { fontSize: '12px', color: T.dim, lineHeight: '1.6', marginTop: '10px' }},
        el('strong', null, 'Recovery Mode'), ' - Hold the Connect button for 10s at power-up. ',
        'The device creates a hotspot "unhatched-fallback" to configure a new network.')
    )
  );

  return wrapper;
}

let updateChannel = localStorage.getItem('unhatched_channel') || 'stable';
let updateInstalling = false;

function deviceSettings() {
  const wifi = findEntity('sensor', 'wifi_signal');
  const uptime = findEntity('sensor', 'uptime');
  const heap = findEntity('sensor', 'heap_free');
  const psram = findEntity('sensor', 'psram_free');
  const fw = findEntity('update', 'firmware');
  const uptimeStr = uptime ? (() => { const s = Number(uptime.value); return s < 3600 ? `${Math.floor(s/60)}m` : `${Math.floor(s/3600)}h ${Math.floor((s%3600)/60)}m`; })() : '...';

  function stat(title, value) {
    return el('div', { style: { padding: '10px', background: T.surface2, borderRadius: '10px' }},
      el('div', { style: { fontSize: '11px', color: T.dim }}, title),
      el('div', { style: { fontSize: '14px', fontWeight: '600', color: T.text }}, value)
    );
  }

  const hasUpdate = fw && fw.latest_version && fw.current_version && fw.latest_version !== fw.current_version;

  return el('div', null,
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'Firmware'),
      el('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', marginBottom: '12px' }},
        stat('Installed', fw && fw.current_version ? fw.current_version : '...'),
        stat('Latest', fw && fw.latest_version ? fw.latest_version : '...')
      ),
      hasUpdate ? el('div', { style: { padding: '10px', background: T.accentDim, borderRadius: '10px', marginBottom: '12px' }},
        el('div', { style: { fontSize: '13px', fontWeight: '600', color: T.accent, marginBottom: '6px' }}, 'Update Available'),
        fw.release_summary ? el('div', { style: { fontSize: '12px', color: T.text, marginBottom: '8px', lineHeight: '1.5' }}, fw.release_summary) : null,
        updateInstalling
          ? el('div', { style: { fontSize: '12px', color: T.dim }}, 'Installing... The device will restart when done.')
          : btn('Install Update', () => { updateInstalling = true; updateUI(); apiPost('update/firmware/install'); }, T.accent)
      ) : el('div', { style: { fontSize: '12px', color: T.ok, marginBottom: '12px' }}, 'Up to date'),
      el('div', { style: { fontSize: '12px', color: T.dim, marginBottom: '6px' }}, 'Update Channel'),
      el('div', { style: { display: 'flex', gap: '8px', marginBottom: '8px' }},
        ...['stable', 'beta', 'dev'].map(ch =>
          btn(ch.charAt(0).toUpperCase() + ch.slice(1), () => {
            updateChannel = ch;
            localStorage.setItem('unhatched_channel', ch);
            updateUI();
          }, updateChannel === ch ? T.accent : T.surface2, { fontSize: '12px', padding: '6px 14px' })
        )
      ),
      el('div', { style: { fontSize: '11px', color: T.dim, lineHeight: '1.5' }},
        updateChannel === 'stable' ? 'Release builds, tested and recommended.' :
        updateChannel === 'beta' ? 'Pre-release builds with new features. May have rough edges.' :
        'Development builds. Expect breakage.'),
      el('div', { style: { marginTop: '12px' }},
        btn('Check for Updates', () => { apiPost('button/restart/press'); }, T.surface2, { fontSize: '12px', padding: '6px 14px' }),
        el('div', { style: { fontSize: '10px', color: T.dim, marginTop: '4px' }}, 'Restarts the device to check for updates.'))
    ),
    card(
      el('div', { style: { fontSize: '14px', fontWeight: '700', color: T.text, marginBottom: '12px' }}, 'System'),
      el('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', marginBottom: '12px' }},
        stat('WiFi', wifi ? `${wifi.value} dBm` : '...'),
        stat('Uptime', uptimeStr),
        stat('Heap', heap ? `${Math.round(Number(heap.value)/1024)} KB` : '...'),
        stat('PSRAM', psram ? `${Math.round(Number(psram.value)/1024)} KB` : '...')
      ),
      btn('Restart Device', () => apiPost('button/restart/press'), T.coral)
    )
  );
}

function themeSettings() {
  return el('div', null,
    ...Object.entries(THEMES).map(([id, theme]) => {
      const active = currentTheme === id;
      const preview = [theme.bg, theme.surface, theme.accent, theme.coral, theme.ok];
      return card(
        el('button', {
          onclick: () => setTheme(id),
          style: {
            display: 'flex', alignItems: 'center', gap: '14px', width: '100%',
            padding: '0', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left'
          }
        },
          el('div', { style: { display: 'flex', gap: '3px', flexShrink: '0' }},
            ...preview.map(c => el('div', { style: {
              width: '18px', height: '32px', borderRadius: '4px', background: c,
              border: `1px solid ${theme.dark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.1)'}`
            }}))
          ),
          el('div', null,
            el('div', { style: { fontSize: '15px', fontWeight: '600', color: T.text }}, theme.name),
            el('div', { style: { fontSize: '12px', color: T.dim, marginTop: '2px' }}, theme.dark ? 'Dark' : 'Light')
          ),
          active ? el('div', { style: { marginLeft: 'auto', color: T.accent, lineHeight: '0' } }, icon('check')) : null
        )
      );
    })
  );
}

// ============================================================
//  OVERLAY VIEW
// ============================================================

function overlayView() {
  const cur = overlayStack[overlayStack.length - 1];
  if (!cur) return null;

  const pages = {
    light: lightSettings,
    display: displaySettings,
    sceneEdit: sceneEditView,
    scenes: scenesSettings,
    music: () => el('div', null, spotifySettings(), mediaSettings()),
    wifi: wifiSettings,
    device: deviceSettings,
    buttons: buttonSettings,
    theme: themeSettings,
  };

  const fn = pages[cur.id];
  if (!fn) return null;

  return el('div', null,
    backBtn(cur.backLabel, closeOverlay),
    fn()
  );
}

// ============================================================
//  NOW-PLAYING BAR + TAB BAR
// ============================================================

function nowPlayingBar() {
  const sound = findEntity('select', 'sound');
  const cur = sound ? sound.value : 'Off';
  if (cur === 'Off') return null;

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
    onclick: () => { overlayStack = []; tab = 'sounds'; homePanel = null; updateUI(); }
  },
    el('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', minWidth: '0', flex: '1' }},
      eqBar,
      el('span', { style: { fontSize: '13px', fontWeight: '600', color: T.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}, cur)
    ),
    el('button', {
      onclick: (e) => { e.stopPropagation(); apiPost('select/sound/set?option=Off'); },
      style: { background: T.border, border: 'none', borderRadius: '8px', padding: '6px 14px', cursor: 'pointer', color: T.text, fontSize: '12px', fontWeight: '600', flexShrink: '0', minHeight: '32px' }
    }, 'Stop')
  );
}

function tabBar() {
  const icons = {
    home: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12l9-9 9 9"/><path d="M5 10v10a1 1 0 001 1h3v-6h6v6h3a1 1 0 001-1V10"/></svg>',
    sounds: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
    schedule: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>',
    settings: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z"/></svg>'
  };

  const tabs = [
    { id: 'home', label: 'Home' },
    { id: 'sounds', label: 'Sounds' },
    { id: 'schedule', label: 'Schedule' },
    { id: 'settings', label: 'Settings' },
  ];

  const bar = el('div', { style: {
    display: 'flex', background: T.surface,
    borderTop: `1px solid ${T.border}`,
    padding: '4px 0 calc(8px + env(safe-area-inset-bottom))'
  }});

  tabs.forEach(t => {
    const active = !overlayStack.length && tab === t.id;
    const b = document.createElement('button');
    Object.assign(b.style, {
      flex: '1', display: 'flex', flexDirection: 'column', alignItems: 'center',
      gap: '2px', padding: '6px 0', background: 'none', border: 'none',
      cursor: 'pointer', color: active ? T.accent : T.dim,
      fontSize: '11px', fontWeight: active ? '700' : '500',
      fontFamily: 'inherit'
    });
    const iconWrap = document.createElement('div');
    iconWrap.style.lineHeight = '0';
    iconWrap.innerHTML = icons[t.id];
    b.appendChild(iconWrap);
    b.appendChild(document.createTextNode(t.label));
    if (active) {
      const dot = document.createElement('div');
      Object.assign(dot.style, {
        width: '4px', height: '4px', borderRadius: '50%',
        background: T.accent, marginTop: '2px'
      });
      b.appendChild(dot);
    }
    b.addEventListener('click', () => {
      overlayStack = [];
      tab = t.id;
      homePanel = null;
      soundSearch = '';
      sceneSaveMode = false;
      window.scrollTo(0, 0);
      updateUI();
    });
    bar.appendChild(b);
  });

  return bar;
}

// ============================================================
//  Render + init
// ============================================================

function render() {
  const hasOverlay = overlayStack.length > 0;

  const wrapper = el('div', { id: 'hatch-setup', style: {
    maxWidth: '480px', margin: '0 auto', paddingBottom: '120px',
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
    minHeight: '100vh'
  }},
    el('div', { style: { padding: '12px 12px 8px' }},
      el('div', { style: { fontSize: '15px', fontWeight: '700', color: T.dim, letterSpacing: '0.04em' }}, 'Unhatched')
    ),

    el('div', { style: { padding: '0 12px' }},
      hasOverlay ? overlayView() : (
        tab === 'home' ? homeTab() :
        tab === 'sounds' ? soundsTab() :
        tab === 'schedule' ? scheduleTab() :
        settingsTab()
      )
    )
  );

  const bottomBar = document.createElement('div');
  Object.assign(bottomBar.style, {
    position: 'fixed', bottom: '0', left: '0', right: '0', zIndex: '100',
    boxShadow: '0 -2px 12px #00000040'
  });
  const bottomInner = document.createElement('div');
  Object.assign(bottomInner.style, { maxWidth: '480px', margin: '0 auto' });

  const npBar = nowPlayingBar();
  if (npBar) bottomInner.appendChild(npBar);
  bottomInner.appendChild(tabBar());
  bottomBar.appendChild(bottomInner);
  wrapper.appendChild(bottomBar);

  return wrapper;
}

function updateUI() {
  if (!root) return;
  const parent = root.parentElement;
  if (!parent) return;
  const newRoot = render();
  parent.replaceChild(newRoot, root);
  root = newRoot;
}

function inject() {
  const vp = document.querySelector('meta[name="viewport"]');
  const vpContent = 'width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover';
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

  root = render();
  const espApp = document.querySelector('esp-app');
  if (espApp) espApp.parentElement.insertBefore(root, espApp);
  else document.body.prepend(root);

  listenSSE();
  setInterval(updateUI, 30000);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => setTimeout(inject, 500));
} else {
  setTimeout(inject, 500);
}
