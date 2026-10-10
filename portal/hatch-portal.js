/*
 * Hatch Studio: a Home Assistant custom panel (panel_custom) for the nursery Hatch
 * (Hatch Rest 2nd gen running ESPHome, node name "nursery-hatch").
 *
 * One self-contained ES module: no build step, no external imports. Plain Web Component with shadow DOM.
 * The element <hatch-portal> receives HA's panel properties: hass, narrow, route, panel.
 *
 * Rendering: the page skeleton is built once (and rebuilt only when the set of Hatch entities changes).
 * On each hass update, only the bindings whose entity state objects changed are re-run.
 *
 * Data: everything is fetched from same-origin /local/hatch/... URLs. Since 2.2.2 the panel never streams to the Hatch
 * (card-only): playback goes through HA scripts (hatch_play_song, hatch_play_item, hatch_toot).
 */

const VERSION = '2.2.2';
const HATCH = '/local/hatch';
const PREFIX = 'nursery_hatch_';

// Logical key -> [domain(s), object_id suffix after "nursery_hatch_"].
const ENTITIES = {
  speaker: ['media_player', 'speaker'],
  light: ['light', 'light'],
  display: ['select', 'display'],
  sound: ['select', 'sound'],
  face: ['select', 'face'],
  displayText: ['text', 'display_text'],
  displayMessage: ['text', 'display_message'],
  displayArt: ['text', 'display_art'],
  cardPlay: ['text', 'card_play'],
  beatSensitivity: ['number', 'beat_sensitivity'],
  beatDecay: ['number', 'beat_decay'],
  reactiveDepth: ['number', 'reactive_depth'],
  reactiveSmoothing: ['number', 'reactive_smoothing'],
  tickerSpeed: ['number', 'ticker_speed'],
  clock: ['switch', 'clock_display'],
  cardSync: ['button', 'card_sync'],
  cardSyncStop: ['button', 'card_sync_stop'],
  cardStatus: [['sensor', 'text_sensor', 'text'], 'card_sync_status'],
  sdPlaying: ['binary_sensor', 'sd_sound_playing'],
  wifi: ['sensor', 'wifi_signal'],
  heap: ['sensor', 'heap_free'],
  loop: ['sensor', 'loop_time'],
  uptime: ['sensor', 'uptime'],
  reset: [['sensor', 'text_sensor'], 'reset_reason'],
  gesture: ['event', 'gesture'],
};

// HA-side helpers (exact ids). Controls only appear when they exist.
const HELPERS = {
  playtime: 'input_boolean.playtime_mode',
  roomTheme: 'input_boolean.room_theme',
  grandparents: 'input_boolean.grandparents_mode',
  sleep: 'input_boolean.nursery_sleep_mode',
  stop: 'script.hatch_stop',
  toot: 'script.hatch_toot',
  prev: 'script.hatch_previous',
  next: 'script.hatch_next',              // v2.2: Playtime /skip, else HA's Theme Songs (next song)
  playSong: 'script.hatch_play_song',
  playSongs: 'script.hatch_play_songs',
  playItem: 'script.hatch_play_item',     // v2.2.2: speech items, card first (HA: packages/hatch_portal.yaml)
  setEffect: 'script.hatch_set_effect',
  nowPlaying: 'input_text.nursery_hatch_now_playing',   // "<file>|<start ts>" set by HA's song/story/item scripts
  song: 'input_select.nursery_hatch_song',
};

// ---- v2: library editing + scenes. Service/script names are pending HA's confirmation: change them here only. ----
const OVERRIDES_URL = `${HATCH}/overrides.json`;          // {"items": {"<path>": {enabled, colour_rgb, effect}}, "updated": "..."}
const SVC_SET = ['script', 'hatch_portal_set'];          // data: {path, field, value}
const SVC_RESET = ['script', 'hatch_portal_reset'];      // data: {path}
// Override key for an item (HA contract): "themes/<file>" for songs, "show/<path>" for speech items, i.e. the path
// relative to /local/hatch. On read, the show-relative form and, for songs, the bare file name are tolerated too.
// Both scripts answer {ok, message} (called with return_response); HA may store a different colour (no red/orange).
const OV_PATH = (it) => it.file;
const SCENES = [
  { key: 'sceneCleanup', entity: 'script.hatch_scene_cleanup', label: 'Clean Up', icon: 'sparkle' },
  { key: 'sceneDressed', entity: 'script.hatch_scene_dressed', label: 'Get Dressed', icon: 'shirt' },
];
const EDIT_EFFECTS = ['Beat', 'Audio Reactive', 'None'];
const WARM_SWATCH = '#ffd9a8';
for (const sc of SCENES) HELPERS[sc.key] = sc.entity;
if (SVC_SET[0] === 'script') HELPERS.portalSet = `script.${SVC_SET[1]}`;
if (SVC_RESET[0] === 'script') HELPERS.portalReset = `script.${SVC_RESET[1]}`;
HELPERS.overridesSensor = 'sensor.hatch_overrides';     // optional: HA mirrors overrides.json here (attribute "items")

// Nursery palette (no red or orange). rgb in 0..1, as in the themes manifest.
const PALETTE = [
  { name: 'Pink', rgb: [1, 0.3, 0.55] },
  { name: 'Lavender', rgb: [0.6, 0.35, 1] },
  { name: 'Blue', rgb: [0, 0.25, 1] },
  { name: 'Teal', rgb: [0, 0.8, 0.7] },
  { name: 'Mint', rgb: [0.3, 1, 0.4] },
  { name: 'Warm white', white: true, swatch: '#ffd9a8' },
];

const TOOTS = ['braap', 'deflate', 'flutter', 'rising', 'rumble', 'squeaky', 'squeaky_long', 'tiny',
  'trumpet_long', 'short', 'pffff', 'squeak', 'long'];

const CATS = [
  { id: 'all', label: 'All' },
  { id: 'songs', label: 'Songs' },
  { id: 'jokes', label: 'Jokes', subs: [['kk-duet', 'Knock-knock'], ['kk-call', 'Call & answer'], ['princess', 'Princess'], ['riddles', 'Riddles']] },
  { id: 'facts', label: 'Facts' },
  { id: 'phonics', label: 'Phonics', subs: [['letter', 'Letters'], ['blend', 'Words'], ['rhyme', 'Rhymes']] },
  { id: 'chipmunks', label: 'Chipmunks' },
  { id: 'extras', label: 'More', subs: [['silly', 'Silly lines'], ['tags', 'Song tags'], ['dubs', 'Dubs'], ['scenes', 'Scene clips']] },
  { id: 'toots', label: 'Toots' },
];
const SUB_LABEL = { 'kk-duet': 'Two voices', 'kk-call': 'Call & answer', princess: 'Princess', riddles: 'Riddle',
  letter: 'Letter', blend: 'Word', rhyme: 'Rhyme', silly: 'Silly', tags: 'Song tag', dubs: 'Dub', scenes: 'Scene', other: '' };

// The stock firmware's 7-segment ASCII font (index = charCode - 32). Bits: a=0x01 b=0x02 c=0x04 d=0x08
// e=0x10 f=0x20 g=0x40 (dp 0x80, dropped by the firmware). Same table as hatch_osd.h.
const FONT = [
  0x00, 0x86, 0x22, 0x7e, 0x6d, 0xd2, 0x46, 0x20, 0x29, 0x0b, 0x21, 0x70, 0x10, 0x40, 0x80, 0x52,
  0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f, 0x09, 0x0d, 0x61, 0x48, 0x43, 0xd3,
  0x5f, 0x77, 0x7c, 0x39, 0x5e, 0x79, 0x71, 0x3d, 0x76, 0x30, 0x1e, 0x75, 0x38, 0x15, 0x37, 0x3f,
  0x73, 0x6b, 0x33, 0x6d, 0x78, 0x3e, 0x3e, 0x2a, 0x76, 0x6e, 0x5b, 0x39, 0x64, 0x0f, 0x23, 0x08,
  0x02, 0x5f, 0x7c, 0x58, 0x5e, 0x7b, 0x71, 0x6f, 0x74, 0x10, 0x0c, 0x75, 0x30, 0x14, 0x54, 0x5c,
  0x73, 0x67, 0x50, 0x6d, 0x78, 0x1c, 0x1c, 0x14, 0x76, 0x6e, 0x5b, 0x46, 0x30, 0x70, 0x01, 0x00];

const ICON = {
  play: '<path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.2-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/>',
  pause: '<rect x="6" y="5" width="4" height="14" rx="1.2"/><rect x="14" y="5" width="4" height="14" rx="1.2"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2.5"/>',
  next: '<rect x="16.4" y="5.5" width="2.6" height="13" rx="1"/><path d="M5 6.4v11.2a1 1 0 0 0 1.55.83l8.4-5.6a1 1 0 0 0 0-1.66l-8.4-5.6A1 1 0 0 0 5 6.4z"/>',
  prev: '<rect x="5" y="5.5" width="2.6" height="13" rx="1"/><path d="M19 6.4v11.2a1 1 0 0 1-1.55.83l-8.4-5.6a1 1 0 0 1 0-1.66l8.4-5.6A1 1 0 0 1 19 6.4z"/>',
  moon: '<path d="M20 14.6A8.4 8.4 0 0 1 9.4 4a8.4 8.4 0 1 0 10.6 10.6z"/>',
  menu: '<path d="M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z"/>',
  speaker: '<path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/>',
  sd: '<path d="M9 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6zm1 2v3.5h1.6V4zm3 0v3.5h1.6V4zm3 0v3.5h1.6V4z"/>',
  search: '<path d="M10 3a7 7 0 0 1 5.6 11.2l4.6 4.6-1.4 1.4-4.6-4.6A7 7 0 1 1 10 3zm0 2a5 5 0 1 0 0 10 5 5 0 0 0 0-10z"/>',
  bulb: '<path d="M12 2a7 7 0 0 0-4 12.7V17a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-2.3A7 7 0 0 0 12 2zM9 20h6v.5a1.5 1.5 0 0 1-1.5 1.5h-3A1.5 1.5 0 0 1 9 20.5z"/>',
  cloud: '<path d="M7 18a5 5 0 0 1-.6-10A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
  edit: '<path d="M3 17.25V21h3.75L17.8 9.94l-3.75-3.75zM20.7 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75z"/>',
  sparkle: '<path d="M11 2l2.1 6.4L19.5 10.5l-6.4 2.1L11 19l-2.1-6.4L2.5 10.5l6.4-2.1zM19 14l1 2.9 3 1.1-3 1-1 3-1-3-3-1 3-1.1z"/>',
  shirt: '<path d="M8.5 3L3 6l2 4.2 2-1V21h10V9.2l2 1L21 6l-5.5-3a3.5 3.5 0 0 1-7 0z"/>',
  headphones: '<path d="M12 3a9 9 0 0 0-9 9v6a3 3 0 0 0 3 3h1a1 1 0 0 0 1-1v-6a1 1 0 0 0-1-1H5v-1a7 7 0 0 1 14 0v1h-2a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h1a3 3 0 0 0 3-3v-6a9 9 0 0 0-9-9z"/>',
};
const svg = (name, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICON[name]}</svg>`;

// ---------- small helpers ----------
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const isOn = (s) => !!s && s.state === 'on';
const usable = (s) => !!s && s.state !== 'unavailable' && s.state !== 'unknown';
const pretty = (s) => String(s).replace(/\.[a-z0-9]+$/i, '').replace(/_/g, ' ').replace(/\s+/g, ' ').trim().replace(/^./, (c) => c.toUpperCase());
const cleanSpeech = (t) => String(t).replace(/\[([^\]]+)\]\(\/[^)]*\/\)/g, '$1');   // strip Kokoro [word](/ipa/) overrides
const fmtDur = (s) => { if (!(s > 0)) return ''; s = Math.round(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const toCardPath = (p) => p.replace(/\.(flac|mp3|wav)$/i, '.wav');
const rgbCss = (rgb) => `rgb(${rgb.map((v) => Math.round(clamp(v, 0, 1) * 255)).join(',')})`;
// Effective song look / show membership after overrides.json.
const isWhite = (c) => !!c && !Array.isArray(c) && c.white === true;
const effColour = (it) => { const o = it.ov || {}; if (o.white === true || isWhite(o.colour_rgb)) return { white: true }; return Array.isArray(o.colour_rgb) ? o.colour_rgb : it.colour; };
const effEffect = (it) => (it.ov && typeof it.ov.effect === 'string' ? it.ov.effect : it.effect);
const isEnabled = (it) => !(it.ov && it.ov.enabled === false);
const isEdited = (it) => !!it.ov && ['enabled', 'colour_rgb', 'effect', 'white'].some((k) => k in it.ov);
const colourCss = (c) => (isWhite(c) ? WARM_SWATCH : Array.isArray(c) ? rgbCss(c) : 'var(--hs-soft)');
const presetIndex = (c) => (isWhite(c) ? PALETTE.findIndex((p) => p.white)
  : Array.isArray(c) ? PALETTE.findIndex((p) => p.rgb && p.rgb.every((v, j) => Math.abs(v - c[j]) < 0.02)) : -1);

function fmtUptime(sec) {
  if (!(sec >= 0)) return '';
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}
function ago(ts) {
  const t = Date.parse(ts); if (!t) return '';
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

// ---------- 7-segment display ----------
const glyph = (ch) => { const c = ch.charCodeAt(0); return c >= 32 && c < 128 ? FONT[c - 32] & 0x7f : 0; };
function centred(t, upper) {          // <= 4 chars, centred like the firmware's Text mode / OSD
  t = upper ? t.toUpperCase() : t;
  t = t.slice(0, 4);
  const b = [0, 0, 0, 0], off = (4 - t.length) >> 1;
  for (let k = 0; k < t.length; k++) b[off + k] = glyph(t[k]);
  return b;
}
function window4(t, off) { const b = [0, 0, 0, 0]; for (let k = 0; k < 4; k++) b[k] = t[off + k] ? glyph(t[off + k]) : 0; return b; }

function parseArt(src) {             // "[!]DDDDDDDD[:]/ms;..." exactly like the firmware (max 40 frames, 60..5000 ms)
  const frames = []; if (!src) return frames;
  let s = String(src); if (s[0] === '!') s = s.slice(1);
  for (const f of s.split(';')) {
    if (frames.length >= 40) break;
    if (f.length < 10) continue;
    const d = []; let ok = true;
    for (let k = 0; k < 4; k++) { const hx = f.substr(k * 2, 2); if (!/^[0-9a-fA-F]{2}$/.test(hx)) ok = false; d.push(parseInt(hx, 16) & 0x7f); }
    let q = 8; const colon = f[q] === ':'; if (colon) q++;
    if (!ok || f[q] !== '/') continue;
    const ms = parseInt(f.slice(q + 1), 10);
    frames.push({ d, colon, ms: clamp(isNaN(ms) ? 60 : ms, 60, 5000) });
  }
  return frames;
}

function seg7Svg() {
  const t = 4.2;
  const H = (x1, x2, y) => `${x1},${y} ${x1 + t},${y - t} ${x2 - t},${y - t} ${x2},${y} ${x2 - t},${y + t} ${x1 + t},${y + t}`;
  const V = (x, y1, y2) => `${x},${y1} ${x + t},${y1 + t} ${x + t},${y2 - t} ${x},${y2} ${x - t},${y2 - t} ${x - t},${y1 + t}`;
  const segs = [H(11, 45, 6), V(48, 9, 48), V(48, 52, 91), H(11, 45, 94), V(8, 52, 91), V(8, 9, 48), H(11, 45, 50)];
  let out = '';
  const X = [0, 62, 140, 202];   // digit offsets; the colon sits between digits 2 and 3 (HH:MM)
  X.forEach((x, i) => {
    out += `<g transform="translate(${x} 0) skewX(-6)">`;
    segs.forEach((p, j) => { out += `<polygon data-d="${i}" data-s="${j}" points="${p}"/>`; });
    out += '</g>';
  });
  out += '<circle class="col" cx="131" cy="32" r="4.6"/><circle class="col" cx="127" cy="68" r="4.6"/>';
  return `<svg class="seg7" viewBox="-10 -6 274 112" role="img" aria-label="4-digit display preview">${out}</svg>`;
}

class Seg7 {
  constructor(host) {
    host.innerHTML = seg7Svg();
    this.svg = host.firstElementChild;
    this.segs = [0, 1, 2, 3].map((d) => [...this.svg.querySelectorAll(`polygon[data-d="${d}"]`)]);
    this.cols = [...this.svg.querySelectorAll('.col')];
    this.last = '';
  }
  set(bytes, colon = false) {
    const key = bytes.join(',') + (colon ? ':' : '');
    if (key === this.last) return;
    this.last = key;
    bytes.forEach((b, d) => this.segs[d].forEach((p, s) => p.classList.toggle('on', !!(b & (1 << s)))));
    this.cols.forEach((c) => c.classList.toggle('on', !!colon));
  }
}

// ---------- styles ----------
const STYLE = `
:host {
  --hs-bg: var(--primary-background-color, #f5f4fa);
  --hs-card: var(--card-background-color, var(--ha-card-background, #ffffff));
  --hs-text: var(--primary-text-color, #2a2738);
  --hs-muted: var(--secondary-text-color, #6e6880);
  --hs-accent: var(--primary-color, #7c6fd6);
  --hs-on-accent: var(--text-primary-color, #ffffff);
  --hs-divider: var(--divider-color, rgba(0,0,0,.12));
  --hs-soft: rgba(124,111,214,.12);
  --hs-softer: rgba(124,111,214,.06);
  --hs-stop: var(--error-color, #d9534f);
  --hs-warn: var(--warning-color, #e0a030);
  --hs-ok: var(--success-color, #43a047);
  --hs-night: #4b4a8c;
  --hs-radius: 20px;
  display: block; height: 100%; overflow-y: auto; -webkit-overflow-scrolling: touch;
  background: var(--hs-bg); color: var(--hs-text);
  font-family: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, Roboto, system-ui, -apple-system, "Segoe UI", sans-serif));
  -webkit-tap-highlight-color: transparent;
}
@supports (color: color-mix(in srgb, red 50%, blue)) {
  :host {
    --hs-soft: color-mix(in srgb, var(--hs-accent) 13%, var(--hs-card));
    --hs-softer: color-mix(in srgb, var(--hs-accent) 6%, var(--hs-card));
  }
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button, input, select, textarea { font: inherit; color: inherit; }
.ic { width: 20px; height: 20px; fill: currentColor; flex: none; }

header { position: sticky; top: 0; z-index: 5; background: var(--app-header-background-color, var(--hs-bg));
  color: var(--app-header-text-color, var(--hs-text)); border-bottom: 1px solid var(--hs-divider); }
.bar { display: flex; align-items: center; gap: 8px; padding: 8px 12px 4px; min-height: 52px; max-width: 760px; margin: 0 auto; }
.bar h1 { font-size: 20px; font-weight: 500; margin: 0; flex: 1; display: flex; align-items: center; gap: 8px; white-space: nowrap; }
.bar h1 .ic { width: 22px; height: 22px; color: var(--hs-accent); }
.iconbtn { background: none; border: 0; padding: 8px; border-radius: 50%; cursor: pointer; display: inline-flex; color: inherit; }
.pill { font-size: 12px; padding: 3px 10px; border-radius: 999px; background: var(--hs-soft); white-space: nowrap; }
.pill.off { background: rgba(217,83,79,.15); color: var(--hs-stop); }
.health { display: flex; gap: 6px; overflow-x: auto; padding: 0 12px 8px; max-width: 760px; margin: 0 auto; scrollbar-width: none; }
.health::-webkit-scrollbar { display: none; }
.hchip { font-size: 12px; white-space: nowrap; padding: 3px 9px; border-radius: 999px; background: var(--hs-softer);
  color: var(--hs-muted); border: 1px solid var(--hs-divider); }
.hchip b { color: var(--hs-text); font-weight: 500; }
.hchip.warn { border-color: var(--hs-warn); }
.hchip.warn b { color: var(--hs-warn); }
nav.tabs { display: flex; gap: 4px; padding: 0 8px; max-width: 760px; margin: 0 auto; }
nav.tabs button { flex: 1; background: none; border: 0; padding: 10px 4px 9px; cursor: pointer; font-size: 14px; font-weight: 500;
  color: var(--hs-muted); border-bottom: 3px solid transparent; }
nav.tabs button.sel { color: var(--hs-accent); border-bottom-color: var(--hs-accent); }

main { max-width: 760px; margin: 0 auto; padding: 12px 12px 32px; }
section.tab { display: grid; gap: 12px; min-width: 0; }
.card { background: var(--hs-card); border-radius: var(--hs-radius); padding: 16px;
  box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0,0,0,.06)); border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--hs-divider)); }
.card h2 { font-size: 15px; font-weight: 500; margin: 0 0 12px; display: flex; align-items: center; gap: 8px; color: var(--hs-muted); letter-spacing: .02em; }
.card h2 .ic { width: 18px; height: 18px; }
.muted { color: var(--hs-muted); font-size: 13px; }
.row2 { display: flex; align-items: center; gap: 10px; }
.grow { flex: 1; min-width: 0; }

.banner { margin-bottom: 12px; display: flex; gap: 12px; align-items: center; border-radius: var(--hs-radius); padding: 14px 16px;
  background: var(--hs-night); color: #f1efff; }
.banner .ic { width: 28px; height: 28px; color: #ffe8a8; }
.banner b { display: block; font-size: 16px; }
.banner span { font-size: 13px; opacity: .9; }

.now { font-size: 18px; font-weight: 500; margin: 0 0 2px; overflow-wrap: anywhere; }
.stop { width: 100%; margin: 14px 0 6px; padding: 16px; border-radius: 18px; border: 0; cursor: pointer;
  background: var(--hs-stop); color: #fff; font-size: 18px; font-weight: 600; display: flex; gap: 10px; justify-content: center; align-items: center; }
.stop .ic { width: 24px; height: 24px; }
.stop:active { transform: scale(.98); }

.field { display: grid; gap: 6px; margin-top: 12px; }
.field > label, .lbl { font-size: 13px; color: var(--hs-muted); display: flex; justify-content: space-between; gap: 8px; }
.lbl b { color: var(--hs-text); font-weight: 500; font-variant-numeric: tabular-nums; }
input[type=range] { width: 100%; accent-color: var(--hs-accent); height: 32px; margin: 0; touch-action: pan-y; }
select, input[type=text], input[type=search], textarea { width: 100%; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--hs-divider);
  background: var(--hs-softer); min-height: 44px; }
textarea { min-height: 72px; font-family: ui-monospace, monospace; font-size: 12px; }
select:focus, input:focus, textarea:focus { outline: 2px solid var(--hs-accent); outline-offset: -1px; }
.inline { display: flex; gap: 8px; }
.inline > input { flex: 1; min-width: 0; }

.btn { border: 0; border-radius: 12px; padding: 10px 14px; min-height: 44px; cursor: pointer; font-weight: 500;
  background: var(--hs-soft); color: var(--hs-text); display: inline-flex; align-items: center; justify-content: center; gap: 6px; white-space: nowrap; }
.btn.primary { background: var(--hs-accent); color: var(--hs-on-accent); }
.btn.small { min-height: 34px; padding: 6px 10px; font-size: 13px; border-radius: 10px; }
.btn:disabled, .chip:disabled, .sw:disabled, select:disabled, input:disabled, textarea:disabled, .switch input:disabled + span { opacity: .4; cursor: not-allowed; }
.btn .ic { width: 18px; height: 18px; }
.btns { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
.btns .btn { flex: 1; }

.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chips.scroll { flex-wrap: nowrap; overflow-x: auto; padding-bottom: 2px; scrollbar-width: none; }
.chips.scroll::-webkit-scrollbar { display: none; }
.chip { border: 1px solid var(--hs-divider); background: var(--hs-card); border-radius: 999px; padding: 7px 13px; cursor: pointer;
  font-size: 13px; min-height: 36px; white-space: nowrap; }
.chip.sel { background: var(--hs-accent); color: var(--hs-on-accent); border-color: var(--hs-accent); }
.chip .n { opacity: .65; font-size: 11px; margin-left: 4px; }

.swatches { display: flex; gap: 10px; flex-wrap: wrap; }
.sw { width: 44px; height: 44px; border-radius: 50%; border: 3px solid var(--hs-card); cursor: pointer; padding: 0;
  box-shadow: 0 0 0 1px var(--hs-divider); }
.sw.sel { box-shadow: 0 0 0 3px var(--hs-accent); }

.switchrow { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-top: 1px solid var(--hs-divider); }
.switchrow:first-of-type { border-top: 0; }
.switchrow .t { font-weight: 500; }
.switch { position: relative; width: 50px; height: 30px; flex: none; }
.switch input { position: absolute; opacity: 0; inset: 0; margin: 0; cursor: pointer; z-index: 1; }
.switch span { position: absolute; inset: 0; border-radius: 999px; background: var(--hs-divider); transition: background .2s; }
.switch span::after { content: ""; position: absolute; top: 3px; left: 3px; width: 24px; height: 24px; border-radius: 50%;
  background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.3); transition: transform .2s; }
.switch input:checked + span { background: var(--hs-accent); }
.switch input:checked + span::after { transform: translateX(20px); }

.disp { background: #15141c; border-radius: 16px; padding: 10px 14px; display: flex; justify-content: center; }
.seg7 { width: 100%; max-width: 280px; height: auto; display: block; }
.seg7 polygon, .seg7 circle { fill: rgba(255,255,255,.055); transition: fill .06s; }
.seg7 .on { fill: #fff3df; filter: drop-shadow(0 0 3px rgba(255,236,200,.75)); }
.dispcap { font-size: 12px; color: var(--hs-muted); text-align: center; margin-top: 4px; }

/* Library */
#lib { display: grid; gap: 10px; min-width: 0; }
.search { position: relative; }
.search .ic { position: absolute; left: 12px; top: 12px; color: var(--hs-muted); }
.search input { padding-left: 40px; }
.songs { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 8px; }
.song { background: var(--hs-card); border: 1px solid var(--hs-divider); border-radius: 18px; display: flex; align-items: center; gap: 10px; padding: 10px; }
.song .swatch { width: 38px; height: 38px; border-radius: 50%; flex: none; background: var(--sw);
  box-shadow: 0 0 14px -2px var(--sw), inset 0 2px 4px rgba(255,255,255,.35); }
.song .body { flex: 1; min-width: 0; }
.song .t { font-weight: 500; font-size: 14px; line-height: 1.25; overflow-wrap: anywhere; }
.song .acts { display: flex; gap: 6px; align-items: center; flex: none; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: var(--hs-muted); align-items: center; }
.legend span { display: inline-flex; align-items: center; gap: 4px; }
.legend .ic { width: 16px; height: 16px; }
.item, .song { flex-wrap: wrap; }
.item.off .meta, .item.off > .pv, .item.off > .hb, .song.off .body, .song.off .swatch { opacity: .45; }
.badge.offb { background: rgba(128,128,128,.22); color: var(--hs-muted); text-transform: uppercase; letter-spacing: .05em; font-weight: 600; }
.badge.ed { background: none; color: var(--hs-accent); padding: 2px 0; }
.eb { width: 32px; height: 40px; border: 0; background: none; color: var(--hs-muted); cursor: pointer; display: inline-flex;
  align-items: center; justify-content: center; border-radius: 10px; flex: none; padding: 0; }
.eb .ic { width: 18px; height: 18px; }
.eb.sel { color: var(--hs-accent); background: var(--hs-soft); }
.edit { flex-basis: 100%; display: grid; gap: 8px; padding: 10px 2px 2px; margin-top: 2px; border-top: 1px dashed var(--hs-divider); }
.erow { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 13px; color: var(--hs-muted); flex-wrap: wrap; }
.erow select { width: auto; min-height: 36px; padding: 6px 10px; }
.erow.end { justify-content: flex-end; }
.swatches.sm { gap: 6px; }
.swatches.sm .sw { width: 32px; height: 32px; border-width: 2px; }
.link { background: none; border: 0; color: var(--hs-accent); cursor: pointer; padding: 6px 0; font-size: 13px; text-decoration: underline; }
.scenes { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.scene { min-height: 92px; border: 0; border-radius: 18px; cursor: pointer; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 6px; font-size: 17px; font-weight: 600; color: var(--hs-text); background: var(--sc, var(--hs-soft)); }
.scene .ic { width: 30px; height: 30px; }
.scene:active { transform: scale(.98); }
.scene:disabled { opacity: .4; cursor: not-allowed; }
.scene.c0 { --sc: rgba(76,213,154,.22); }
.scene.c1 { --sc: rgba(153,89,255,.20); }
@supports (color: color-mix(in srgb, red 50%, blue)) {
  .scene.c0 { --sc: color-mix(in srgb, #4cd59a 24%, var(--hs-card)); }
  .scene.c1 { --sc: color-mix(in srgb, #9959ff 20%, var(--hs-card)); }
}
.badges { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; align-items: center; }
.badge { font-size: 11px; padding: 2px 7px; border-radius: 999px; background: var(--hs-soft); color: var(--hs-text); }
.badge.dur { background: none; color: var(--hs-muted); padding-left: 0; }
.list { display: grid; gap: 1px; background: var(--hs-divider); border-radius: 18px; overflow: hidden; border: 1px solid var(--hs-divider); }
.item { display: flex; align-items: center; gap: 10px; padding: 10px 10px 10px 8px; background: var(--hs-card); }
.item .meta { flex: 1; min-width: 0; }
.item .t { font-size: 14px; font-weight: 500; line-height: 1.3; overflow-wrap: anywhere; }
.item .s { font-size: 12px; color: var(--hs-muted); line-height: 1.35; margin-top: 2px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.pv { width: 40px; height: 40px; border-radius: 50%; border: 0; background: var(--hs-soft); color: var(--hs-accent); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center; flex: none; }
.pv.playing { background: var(--hs-accent); color: var(--hs-on-accent); }
.pv.sm { width: 34px; height: 34px; }
.pv.sm .ic { width: 18px; height: 18px; }
.hb { width: 44px; height: 44px; border-radius: 50%; border: 0; padding: 0; flex: none; cursor: pointer; display: inline-flex;
  align-items: center; justify-content: center; background: var(--hs-accent); color: var(--hs-on-accent); }
.hb.on { background: var(--hs-stop); color: #fff; }
.hb:disabled { opacity: .4; cursor: not-allowed; }
.hb:active { transform: scale(.95); }
.empty { padding: 24px 12px; text-align: center; color: var(--hs-muted); font-size: 14px; }
.note { font-size: 12px; color: var(--hs-muted); margin-top: 8px; }

.player { position: sticky; bottom: 12px; margin-top: 12px; z-index: 8;
  background: var(--hs-card); border: 1px solid var(--hs-divider); border-radius: 18px; padding: 8px 10px; display: flex; align-items: center; gap: 10px;
  box-shadow: 0 6px 24px rgba(0,0,0,.18); }
.player .meta { flex: 1; min-width: 0; }
.player .t { font-size: 13px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.player .prog { height: 4px; border-radius: 2px; background: var(--hs-divider); margin-top: 6px; overflow: hidden; }
.player .prog i { display: block; height: 100%; width: 0; background: var(--hs-accent); }

.progress { height: 10px; border-radius: 5px; background: var(--hs-divider); overflow: hidden; margin-top: 10px; }
.progress i { display: block; height: 100%; background: var(--hs-accent); width: 0; transition: width .4s; }
.big { font-size: 28px; font-weight: 500; font-variant-numeric: tabular-nums; }
.kv { display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; font-size: 13px; margin-top: 10px; }
.kv dt { color: var(--hs-muted); }
.kv dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }

.toast { position: fixed; left: 50%; bottom: 84px; transform: translate(-50%, 20px); opacity: 0; pointer-events: none; z-index: 9;
  background: #2b2a33; color: #fff; padding: 10px 16px; border-radius: 12px; font-size: 14px; transition: opacity .2s, transform .2s;
  max-width: calc(100% - 32px); text-align: center; }
.toast.show { opacity: 1; transform: translate(-50%, 0); }
.toast.err { background: var(--hs-stop); }
.foot { text-align: center; font-size: 11px; color: var(--hs-muted); margin-top: 8px; }
@media (min-width: 600px) { .two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: start; } }
`;

// ---------- the element ----------
class HatchPortal extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._ids = {};
    this._sig = '';
    this._keyCount = -1;
    this._binds = [];
    this._last = new Map();
    this._night = null;
    this._tab = 'now';
    try { this._tab = localStorage.getItem('hatch-portal-tab') || 'now'; } catch (e) { /* storage blocked */ }
    this._lib = null;          // { items, errors, cardSet, cardStats }
    this._libLoading = false;
    this._cat = 'all';
    this._sub = null;
    this._query = '';
    this._players = [];
    this._audio = null;
    this._previewI = -1;
    this._lastSent = null;
    this._editI = -1;          // library item whose editor is open
    this._pending = [];        // optimistic override writes not yet seen in overrides.json
    this._previewMode = null;  // Display tab: 'Text' | 'Ticker' | null (= follow the device)
    this._hold = new WeakMap(); // slider -> hold-until (ms) so incoming states don't yank it while dragging
    // Delegated listeners on the shadow root: attached once, survive rebuilds.
    const root = this.shadowRoot;
    root.addEventListener('click', (e) => this._onClick(e));
    root.addEventListener('change', (e) => this._onChange(e));
    root.addEventListener('input', (e) => this._onInput(e));
    root.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.matches('input[data-enter]')) { e.preventDefault(); root.querySelector(`[data-act="${e.target.dataset.enter}"]`)?.click(); }
    });
    root.addEventListener('pointerdown', (e) => { if (e.target.matches('input[type=range]')) this._hold.set(e.target, Infinity); });
    root.addEventListener('pointerup', (e) => { if (e.target.matches('input[type=range]')) this._hold.set(e.target, Date.now() + 1500); });

  }

  // --- HA panel properties ---
  set hass(h) { this._hass = h; this._sync(); }
  get hass() { return this._hass; }
  set narrow(v) { this._narrow = !!v; const b = this.shadowRoot.querySelector('[data-act="menu"]'); if (b) b.hidden = !this._narrow; }
  get narrow() { return this._narrow; }
  set route(r) { this._route = r; }
  get route() { return this._route; }
  set panel(p) { this._panel = p; }
  get panel() { return this._panel; }

  connectedCallback() {
    this._connected = true;
    this._sync();
    if (!this._timer) this._timer = setInterval(() => this._tick(), 60);
  }
  disconnectedCallback() {
    this._connected = false;
    clearInterval(this._timer); this._timer = null;
    this._stopPreview();
  }

  // --- state plumbing ---
  _st(key) { const id = this._ids[key]; return id ? this._hass.states[id] : undefined; }
  _has(key) { return !!this._ids[key]; }

  _resolve() {
    const states = this._hass.states, keys = Object.keys(states);
    const ids = {};
    for (const [key, [doms, suffix]] of Object.entries(ENTITIES)) {
      const ds = [].concat(doms);
      let hit = ds.map((d) => `${d}.${PREFIX}${suffix}`).find((id) => states[id]);
      if (!hit) {   // tolerate HA's "_2" de-duplication suffix
        const re = new RegExp(`^(${ds.join('|')})\\.${PREFIX}${suffix}_\\d+$`);
        hit = keys.find((k) => re.test(k));
      }
      if (hit) ids[key] = hit;
    }
    for (const [key, id] of Object.entries(HELPERS)) if (states[id]) ids[key] = id;
    this._extra = keys.filter((k) => k.slice(k.indexOf('.') + 1).startsWith(PREFIX) && !Object.values(ids).includes(k));
    return ids;
  }

  _sync() {
    if (!this._connected || !this._hass) return;
    const n = Object.keys(this._hass.states).length;
    if (n !== this._keyCount || !this._built) {
      this._keyCount = n;
      const ids = this._resolve();
      const sig = JSON.stringify(ids);
      if (sig !== this._sig || !this._built) { this._ids = ids; this._sig = sig; this._build(); }
    }
    this._update(false);
    if (!this._lib && !this._libLoading) this._loadLibrary();
  }

  _bind(keys, fn) {
    const ids = [].concat(keys).map((k) => this._ids[k]).filter(Boolean);
    if (ids.length) this._binds.push({ ids, fn });
  }

  _update(force) {
    const states = this._hass.states;
    const night = isOn(this._st('grandparents')) || isOn(this._st('sleep'));
    if (night !== this._night) { this._night = night; force = true; this._applyNight(); }
    for (const b of this._binds) {
      if (force || b.ids.some((id) => states[id] !== this._last.get(id))) {
        try { b.fn(); } catch (e) { console.error('hatch-portal: update failed', e); }
      }
    }
    for (const b of this._binds) for (const id of b.ids) this._last.set(id, states[id]);
  }

  _applyNight(root = this.shadowRoot) {
    const night = !!this._night;
    root.querySelectorAll('[data-guard]').forEach((el) => { el.disabled = night; });
    const banner = this.shadowRoot.getElementById('night');
    if (banner && root === this.shadowRoot) {
      banner.hidden = !night;
      const why = [isOn(this._st('grandparents')) && 'Grandparents mode', isOn(this._st('sleep')) && 'Sleep mode'].filter(Boolean).join(' and ');
      banner.querySelector('span').textContent = `${why} is on. Sounds, scenes, light and display changes are paused here; Stop and library edits still work.`;
    }
  }

  // --- services ---
  _call(domain, service, data = {}, ok) {
    return Promise.resolve()
      .then(() => this._hass.callService(domain, service, data))
      .then(() => { if (ok) this._toast(ok); })
      .catch((e) => { this._toast(`Failed: ${domain}.${service}: ${e?.message || e?.error || e}`, true); throw e; });
  }
  _scriptFields(key) {
    const id = this._ids[key]; if (!id) return null;
    return this._hass.services?.script?.[id.split('.')[1]]?.fields || {};
  }
  _guardBlocked() {
    if (this._night) { this._toast('Night mode is on: paused', true); return true; }
    return false;
  }
  _toast(msg, err = false) {
    const t = this.shadowRoot.getElementById('toast'); if (!t) return;
    t.textContent = msg; t.classList.toggle('err', err); t.classList.add('show');
    clearTimeout(this._toastT); this._toastT = setTimeout(() => t.classList.remove('show'), err ? 4000 : 1800);
  }

  // --- build ---
  _build() {
    this._built = true;
    this._binds = []; this._last = new Map(); this._players = []; this._night = null;
    const has = (k) => this._has(k);
    const tabs = [['now', 'Now'], ['library', 'Library'], ['display', 'Display'], ['card', 'Card']];
    if (!tabs.some(([t]) => t === this._tab)) this._tab = 'now';

    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
<header>
  <div class="bar">
    <button class="iconbtn" data-act="menu" aria-label="Menu" ${this._narrow ? '' : 'hidden'}>${svg('menu')}</button>
    <h1>${svg('moon')}Hatch Studio</h1>
    <span class="pill${has('speaker') || has('light') ? '' : ' off'}" id="online">${has('speaker') || has('light') ? '…' : 'not found'}</span>
  </div>
  <div class="health" id="health"></div>
  <nav class="tabs">${tabs.map(([t, l]) => `<button data-act="tab" data-tab="${t}" class="${t === this._tab ? 'sel' : ''}">${l}</button>`).join('')}</nav>
</header>
<main>
  <div class="banner" id="night" hidden>${svg('moon')}<div><b>Night mode</b><span></span></div></div>
  <section class="tab" data-tab="now" ${this._tab === 'now' ? '' : 'hidden'}>${this._htmlNow()}</section>
  <section class="tab" data-tab="library" ${this._tab === 'library' ? '' : 'hidden'}>${this._htmlLibraryShell()}</section>
  <section class="tab" data-tab="display" ${this._tab === 'display' ? '' : 'hidden'}>${this._htmlDisplay()}</section>
  <section class="tab" data-tab="card" ${this._tab === 'card' ? '' : 'hidden'}>${this._htmlCard()}</section>
  <div class="player" id="player" hidden>
    <button class="pv playing" data-act="preview-stop" aria-label="Stop preview">${svg('pause')}</button>
    <div class="meta"><div class="t" id="pl-t"></div><div class="prog"><i id="pl-p"></i></div></div>
    <span class="muted">on this phone</span>
  </div>
  <div class="foot">Hatch Studio ${VERSION}${has('speaker') || has('light') ? '' : ' · no nursery_hatch entities found'}</div>
</main>
<div class="toast" id="toast" role="status"></div>`;

    this._setupBinds();
    this._setupDisplays();
    if (this._lib) this._renderLibrary();
    this._renderCardLibrary();
  }

  _htmlNow() {
    const has = (k) => this._has(k);
    let h = '';
    // Now playing
    h += `<div class="card">
      <h2>${svg('speaker')}Now playing</h2>
      <div class="now" id="now-t">…</div><div class="muted" id="now-s"></div>
      <button class="stop" data-act="stop">${svg('stop')}Stop</button>
      ${has('speaker') ? `<div class="field"><div class="lbl">Volume <b id="vol-v"></b></div>
        <input type="range" min="0" max="100" step="1" data-act="volume" id="vol" aria-label="Volume"></div>` : ''}
      ${has('sound') ? `<div class="field"><label for="sound">Night sound (from the card)</label>
        <select id="sound" data-act="sound" data-guard="audio"></select></div>` : ''}
      ${has('toot') || has('prev') || has('next') ? `<div class="btns">${has('prev') ? `<button class="btn" data-act="prev-track" data-guard="audio" aria-label="Previous track">${svg('prev')}Previous</button>` : ''}${has('next') ? `<button class="btn" data-act="next" data-guard="audio" aria-label="Next track">${svg('next')}Next</button>` : ''}${has('toot') ? `<button class="btn" data-act="toot" data-guard="audio">${svg('cloud')}Toot!</button>` : ''}</div>` : ''}
      <div class="note" id="gesture"></div>
    </div>`;
    // Scenes (HA scripts; play audio, so locked at night)
    const scenes = SCENES.filter((sc) => has(sc.key));
    if (scenes.length) {
      h += `<div class="card"><h2>${svg('sparkle')}Scenes</h2><div class="scenes">${scenes.map((sc, i) =>
        `<button class="scene c${i % 2}" data-act="scene" data-key="${sc.key}" data-guard="audio">${svg(sc.icon)}<span>${esc(sc.label)}</span></button>`).join('')}</div></div>`;
    }
    // Light
    if (has('light')) {
      h += `<div class="card">
        <h2>${svg('bulb')}Light</h2>
        <div class="row2"><div class="grow"><div class="now" id="light-t">…</div></div>
          <label class="switch"><input type="checkbox" id="light-sw" data-act="light-toggle" aria-label="Light on/off"><span></span></label></div>
        <div class="field"><div class="lbl">Brightness <b id="bri-v"></b></div>
          <input type="range" min="1" max="100" step="1" id="bri" data-act="brightness" data-guard="light" aria-label="Brightness"></div>
        <div class="field"><div class="lbl">Colour</div><div class="swatches">${PALETTE.map((p, i) =>
          `<button class="sw" data-act="colour" data-i="${i}" data-guard="light" title="${p.name}" aria-label="${p.name}" style="background:${p.white ? p.swatch : rgbCss(p.rgb)}"></button>`).join('')}</div></div>
        <div class="field"><div class="lbl">Effect</div><div class="chips" id="effects"></div></div>
      </div>`;
    }
    // Display quick controls
    if (has('display') || has('displayMessage')) {
      h += `<div class="card"><h2>${svg('moon')}Display</h2>
        <div class="disp" id="now-disp"></div><div class="dispcap" id="now-disp-cap"></div>
        ${has('display') ? `<div class="field"><label for="dmode">Display mode</label><select id="dmode" data-act="display-select" data-guard="display"></select></div>` : ''}
        ${has('displayMessage') ? `<div class="field"><label for="msg">Say on display</label><div class="inline">
          <input type="text" id="msg" maxlength="40" placeholder="e.g. HI BEA" data-enter="msg-send" data-guard="display" autocomplete="off">
          <button class="btn primary" data-act="msg-send" data-guard="display">Send</button></div></div>` : ''}
      </div>`;
    }
    // Modes
    const modes = [['playtime', 'Playtime', 'Songs, jokes and phonics show'], ['roomTheme', 'Room Theme', 'Nursery lights follow the song colour'],
      ['grandparents', 'Grandparents', 'Locks the Hatch down for the night']].filter(([k]) => has(k));
    if (modes.length || has('sleep')) {
      h += `<div class="card"><h2>Modes</h2>${modes.map(([k, t, d]) => `<div class="switchrow"><div class="grow"><div class="t">${t}</div><div class="muted">${d}</div></div>
        <label class="switch"><input type="checkbox" id="mode-${k}" data-act="mode" data-key="${k}" aria-label="${t}"><span></span></label></div>`).join('')}
        ${has('sleep') ? `<div class="switchrow"><div class="grow"><div class="t">Sleep mode</div><div class="muted">Set by the bedtime routine</div></div><span class="pill" id="sleep-v"></span></div>` : ''}
      </div>`;
    }
    return h;
  }

  _htmlLibraryShell() {
    return `<div class="search">${svg('search')}<input type="search" id="q" placeholder="Search songs, jokes, letters…" autocomplete="off" aria-label="Search"></div>
      <div class="chips scroll" id="cats"></div>
      <div class="chips scroll" id="subs" hidden></div>
      <div id="lib"><div class="empty">Loading the library…</div></div>`;
  }

  _htmlDisplay() {
    const has = (k) => this._has(k);
    let h = '';
    if (has('display')) h += `<div class="card"><h2>Display mode</h2><div class="chips" id="dchips"></div>
      ${has('clock') ? `<div class="switchrow" style="margin-top:10px;border-top:1px solid var(--hs-divider)"><div class="grow"><div class="t">Display on</div><div class="muted">Off keeps the display dark (night)</div></div>
        <label class="switch"><input type="checkbox" id="clock-sw" data-act="clock" aria-label="Display on"><span></span></label></div>` : ''}</div>`;
    if (has('displayText')) h += `<div class="card"><h2>Display text</h2>
      <div class="disp" id="txt-disp"></div>
      <div class="chips" style="justify-content:center;margin-top:8px" id="pmode">
        <button class="chip" data-act="pmode" data-v="Text">Text (still)</button><button class="chip" data-act="pmode" data-v="Ticker">Ticker (scroll)</button></div>
      <div class="field"><div class="inline"><input type="text" id="dtext" maxlength="60" data-enter="dtext-save" autocomplete="off" aria-label="Display text">
        <button class="btn primary" data-act="dtext-save" data-guard="display">Save</button></div>
        <div class="muted">Text mode shows the first 4 characters; Ticker scrolls it all. Letters the display can't draw show blank.</div></div></div>`;
    if (has('face')) h += `<div class="card"><h2>Talk face</h2><div class="chips" id="faces"></div></div>`;
    const nums = [['beatSensitivity', 'Beat sensitivity'], ['beatDecay', 'Beat decay'], ['reactiveDepth', 'Reactive depth'],
      ['reactiveSmoothing', 'Reactive smoothing'], ['tickerSpeed', 'Ticker speed']].filter(([k]) => has(k));
    if (nums.length) h += `<div class="card"><h2>Light effects &amp; ticker</h2>${nums.map(([k, l]) => `<div class="field">
      <div class="lbl">${l} <b id="num-${k}-v"></b></div><input type="range" id="num-${k}" data-act="num" data-key="${k}" aria-label="${l}"></div>`).join('')}
      <div class="note">Beat: sensitivity = how easily a hit counts, decay = how fast the flash falls back. Audio Reactive: depth and smoothing.</div></div>`;
    if (has('displayArt')) h += `<div class="card"><h2>Custom animation</h2><div class="disp" id="art-disp"></div><div class="dispcap" id="art-cap"></div>
      <details style="margin-top:10px"><summary class="muted">Edit frames</summary><div class="field">
        <textarea id="art" maxlength="255" spellcheck="false" aria-label="Display art"></textarea>
        <div class="muted">Frames separated by ";": 4 digit bytes in hex (bit 0 = segment a … bit 6 = g), optional ":" for the colon, then "/ms". A leading "!" steps on the beat.</div>
        <div class="btns"><button class="btn small" data-act="art-preview">Preview</button><button class="btn small primary" data-act="art-save" data-guard="display">Save</button></div></div></details></div>`;
    if (!h) h = '<div class="card empty">No display entities found.</div>';
    return h;
  }

  _htmlCard() {
    const has = (k) => this._has(k);
    let h = `<div class="card"><h2>${svg('sd')}Card library</h2>`;
    if (has('cardStatus')) h += `<div class="big" id="card-n">…</div><div class="muted" id="card-s"></div><div class="progress"><i id="card-p"></i></div>`;
    else h += '<div class="muted">Card Sync Status sensor not found.</div>';
    if (has('cardSync') || has('cardSyncStop')) h += `<div class="btns">
      ${has('cardSync') ? '<button class="btn primary" data-act="card-sync" data-guard="card">Sync card</button>' : ''}
      ${has('cardSyncStop') ? '<button class="btn" data-act="card-sync-stop">Stop sync</button>' : ''}</div>
      <div class="note">Sync copies the Playtime library to /Playtime/ on the card (CRC-checked, only while idle). Not at night.</div>`;
    h += `<dl class="kv" id="card-kv"></dl></div>`;
    return h;
  }

  // --- bindings ---
  _setupBinds() {
    const $ = (id) => this.shadowRoot.getElementById(id);

    // header: online + health strip
    this._bind(['speaker', 'light', 'wifi', 'heap', 'loop', 'uptime', 'reset'], () => {
      const ref = this._st('speaker') || this._st('light');
      const on = usable(ref) || (ref && ref.state === 'unknown');
      const p = $('online'); p.textContent = !ref ? 'not found' : on ? 'online' : 'offline'; p.classList.toggle('off', !on);
      const chips = [];
      const w = this._st('wifi'); if (usable(w)) { const v = +w.state; chips.push([`Wi-Fi <b>${Math.round(v)} dBm</b>`, v < -75]); }
      const hp = this._st('heap'); if (usable(hp)) { const u = hp.attributes.unit_of_measurement || 'B'; const kb = u === 'B' ? +hp.state / 1024 : u === 'kB' || u === 'KB' ? +hp.state : +hp.state / 1024; chips.push([`Heap <b>${Math.round(kb)} KB</b>`, kb < 120]); }
      const lp = this._st('loop'); if (usable(lp)) chips.push([`Loop <b>${Math.round(+lp.state)} ms</b>`, +lp.state > 30]);
      const up = this._st('uptime'); if (usable(up)) {
        const sec = isNaN(+up.state) ? (Date.now() - Date.parse(up.state)) / 1000 : +up.state * ({ min: 60, h: 3600, d: 86400 }[up.attributes.unit_of_measurement] || 1);
        chips.push([`Up <b>${fmtUptime(sec)}</b>`, false]);
      }
      const rr = this._st('reset'); if (usable(rr)) chips.push([`Reset <b>${esc(rr.state)}</b>`, false]);
      $('health').innerHTML = chips.map(([t, warn]) => `<span class="hchip${warn ? ' warn' : ''}">${t}</span>`).join('');
      $('health').hidden = !chips.length;
    });

    // Now playing
    this._bind(['speaker', 'sdPlaying', 'sound', 'cardPlay'], () => this._renderNow());
    this._bind(['speaker', 'sdPlaying', 'sound', 'cardPlay', 'nowPlaying'], () => this._syncHatchButtons());
    if (this._has('speaker')) this._bind('speaker', () => {
      const s = this._st('speaker'), el = $('vol');
      const v = s?.attributes.volume_level;
      $('vol-v').textContent = v != null ? `${Math.round(v * 100)}%` : '—';
      if (v != null && !this._held(el)) el.value = Math.round(v * 100);
    });
    if (this._has('sound')) this._bind('sound', () => this._fillSelect($('sound'), this._st('sound')));
    if (this._has('gesture')) this._bind('gesture', () => {
      const g = this._st('gesture');
      $('gesture').textContent = usable(g) && g.attributes.event_type ? `Last gesture: ${String(g.attributes.event_type).replace(/_/g, ' ')}, ${ago(g.state)}` : '';
    });

    // Light
    if (this._has('light')) this._bind('light', () => {
      const s = this._st('light'), on = isOn(s), a = s?.attributes || {};
      const pct = a.brightness != null ? Math.round(a.brightness / 2.55) : null;
      $('light-sw').checked = on;
      $('light-sw').disabled = !!this._night && !on;   // at night it can only be switched off
      const bri = $('bri'); if (pct != null && !this._held(bri)) bri.value = pct;
      $('bri-v').textContent = on && pct != null ? `${pct}%` : '—';
      let name = 'Off';
      const sel = on ? this._matchPreset(a) : -1;
      if (on) name = sel >= 0 ? PALETTE[sel].name : a.rgb_color ? `rgb(${a.rgb_color.join(', ')})` : 'On';
      if (on && a.effect && a.effect !== 'None') name += ` · ${a.effect}`;
      if (!usable(s)) name = s ? 'Unavailable' : 'Not found';
      $('light-t').textContent = name;
      this.shadowRoot.querySelectorAll('.sw[data-act="colour"]').forEach((b, i) => b.classList.toggle('sel', i === sel));
      const list = a.effect_list || ['None', 'Audio Reactive', 'Beat'];
      const cur = on ? (a.effect || 'None') : null;
      const wrap = $('effects');
      const sig = list.join('|');
      if (wrap.dataset.sig !== sig) {
        wrap.dataset.sig = sig;
        wrap.innerHTML = list.map((e) => `<button class="chip" data-act="effect" data-v="${esc(e)}" data-guard="light">${esc(e)}</button>`).join('');
        this._applyNight(wrap);
      }
      wrap.querySelectorAll('.chip').forEach((c) => c.classList.toggle('sel', c.dataset.v === cur));
    });

    // Display
    if (this._has('display')) this._bind('display', () => {
      const s = this._st('display');
      if ($('dmode')) this._fillSelect($('dmode'), s);
      const w = $('dchips');
      if (w) {
        const opts = s?.attributes.options || [];
        const sig = opts.join('|');
        if (w.dataset.sig !== sig) { w.dataset.sig = sig; w.innerHTML = opts.map((o) => `<button class="chip" data-act="display" data-v="${esc(o)}" data-guard="display">${esc(o)}</button>`).join(''); this._applyNight(w); }
        w.querySelectorAll('.chip').forEach((c) => c.classList.toggle('sel', c.dataset.v === s?.state));
      }
      this._syncPreviewModeChips();
    });
    if (this._has('clock')) this._bind('clock', () => {
      const on = isOn(this._st('clock')), el = $('clock-sw');
      if (el) { el.checked = on; el.disabled = !!this._night && !on; }
    });
    if (this._has('displayText')) this._bind('displayText', () => {
      const s = this._st('displayText'), el = $('dtext');
      if (s?.attributes.max) el.maxLength = s.attributes.max;
      if (this.shadowRoot.activeElement !== el && !el.dataset.dirty) el.value = usable(s) ? s.state : '';
    });
    if (this._has('displayMessage')) this._bind('displayMessage', () => {
      const s = this._st('displayMessage'), el = $('msg');
      if (el && s?.attributes.max) el.maxLength = s.attributes.max;
    });
    if (this._has('displayArt')) this._bind('displayArt', () => {
      const s = this._st('displayArt'), el = $('art');
      if (this.shadowRoot.activeElement !== el && !el.dataset.dirty) { el.value = usable(s) ? s.state : ''; this._artSrc = el.value; }
      const n = parseArt(this._artSrc).length;
      $('art-cap').textContent = `${n} frame${n === 1 ? '' : 's'}${String(this._artSrc || '').startsWith('!') ? ', steps on the beat' : ''} · shown in Display mode "Custom"`;
    });
    if (this._has('face')) this._bind('face', () => {
      const s = this._st('face'), w = $('faces'), opts = s?.attributes.options || [];
      const sig = opts.join('|');
      if (w.dataset.sig !== sig) { w.dataset.sig = sig; w.innerHTML = opts.map((o) => `<button class="chip" data-act="face" data-v="${esc(o)}" data-guard="display">${esc(o)}</button>`).join(''); this._applyNight(w); }
      w.querySelectorAll('.chip').forEach((c) => c.classList.toggle('sel', c.dataset.v === s?.state));
    });
    for (const k of ['beatSensitivity', 'beatDecay', 'reactiveDepth', 'reactiveSmoothing', 'tickerSpeed']) {
      if (!this._has(k)) continue;
      this._bind(k, () => {
        const s = this._st(k), el = $(`num-${k}`), a = s?.attributes || {};
        el.min = a.min ?? 0; el.max = a.max ?? 100; el.step = a.step ?? 1;
        if (usable(s) && !this._held(el)) el.value = +s.state;
        $(`num-${k}-v`).textContent = usable(s) ? `${+(+el.value).toFixed(2)}${a.unit_of_measurement ? ' ' + a.unit_of_measurement : ''}` : '—';
      });
    }

    // Modes
    for (const k of ['playtime', 'roomTheme', 'grandparents']) {
      if (!this._has(k)) continue;
      this._bind(k, () => {
        const on = isOn(this._st(k)), el = $(`mode-${k}`);
        el.checked = on;
        el.disabled = k !== 'grandparents' && !!this._night && !on;   // at night: only switching off
      });
    }
    if (this._has('sleep')) this._bind('sleep', () => { const on = isOn(this._st('sleep')); $('sleep-v').textContent = on ? 'On' : 'Off'; });

    // Overrides via HA's sensor (when present): every state change re-merges and re-renders the library.
    if (this._has('overridesSensor')) this._bind('overridesSensor', () => {
      const items = this._ovSensorItems(); if (!items) return;
      this._ovFetched = items; this._applyOverrides();
      if (this._lib) this._renderLibrary();
    });
    // Card
    if (this._has('cardStatus')) this._bind(['cardStatus', 'sdPlaying', 'cardPlay'], () => this._renderCardStatus());
  }

  _held(el) { const t = this._hold.get(el); return t != null && Date.now() < t; }

  _fillSelect(sel, s) {
    if (!sel) return;
    const opts = s?.attributes.options || [];
    const sig = opts.join('|');
    if (sel.dataset.sig !== sig) { sel.dataset.sig = sig; sel.innerHTML = opts.map((o) => `<option value="${esc(o)}">${esc(o)}</option>`).join(''); }
    if (this.shadowRoot.activeElement !== sel && s) sel.value = s.state;
  }

  _matchPreset(a) {
    if (a.color_mode === 'white') return PALETTE.findIndex((p) => p.white);
    const rgb = a.rgb_color; if (!rgb) return -1;
    let best = -1, bd = 1e9;
    PALETTE.forEach((p, i) => {
      if (p.white) return;
      // compare normalised colours (HA scales rgb_color to full brightness)
      const mx = Math.max(...p.rgb) || 1, q = p.rgb.map((v) => (v / mx) * 255);
      const d = q.reduce((s, v, j) => s + (v - rgb[j]) ** 2, 0);
      if (d < bd) { bd = d; best = i; }
    });
    return bd < 40 * 40 * 3 ? best : -1;
  }

  _renderNow() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const mp = this._st('speaker'), sd = this._st('sdPlaying'), snd = this._st('sound'), cp = this._st('cardPlay');
    let t = 'Quiet', s = '';
    const streaming = mp && ['playing', 'announcing', 'buffering', 'on'].includes(mp.state);
    if (streaming) {
      const recent = this._lastSent && Date.now() - this._lastSent.at < 20 * 60 * 1000;
      t = mp.attributes.media_title || (recent ? this._lastSent.title : 'Audio from Home Assistant');
      s = 'Streaming to the Hatch';
    } else if (isOn(sd)) {
      if (snd && snd.state && snd.state !== 'Off') { t = snd.state; s = 'Night sound, looping from the card'; }
      else {
        const path = cp && cp.state && cp.state !== 'STOP' ? cp.state.split('@')[0] : '';
        t = this._titleForCardPath(path) || 'Card library';
        s = 'Playing from the card';
      }
    } else if (mp && !usable(mp)) { t = 'Hatch offline'; s = 'The speaker is unavailable'; }
    else if (mp) s = mp.state === 'idle' ? 'Nothing playing' : mp.state;
    $('now-t').textContent = t;
    $('now-s').textContent = s;
  }

  _titleForCardPath(path) {
    if (!path || !this._lib) return '';
    const it = this._lib.items.find((i) => i.card === path);
    return it ? it.title : pretty(path.split('/').pop());
  }

  _renderCardStatus() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const s = this._st('cardStatus');
    const txt = usable(s) ? s.state : '';
    let m = /(\d+)\s*\/\s*(\d+)\s*on card/i.exec(txt);
    const sync = /syncing\s+(\d+)\s*\/\s*(\d+)/i.exec(txt);
    if (sync) { $('card-n').textContent = `Syncing ${sync[1]} of ${sync[2]}`; $('card-p').style.width = `${(100 * sync[1]) / Math.max(1, +sync[2])}%`; }
    else if (m) { $('card-n').textContent = `${m[1]} of ${m[2]} on card`; $('card-p').style.width = `${(100 * m[1]) / Math.max(1, +m[2])}%`; }
    else { $('card-n').textContent = txt ? 'Card' : 'Unknown'; $('card-p').style.width = '0'; }
    $('card-s').textContent = txt ? `Status: ${txt}` : 'No status yet (press Sync once after a reboot).';
    this._renderCardLibrary();
  }

  _renderCardLibrary() {
    const kv = this.shadowRoot.getElementById('card-kv'); if (!kv) return;
    const rows = [];
    const sd = this._st('sdPlaying'); if (sd) rows.push(['Card playing', isOn(sd) ? 'Yes' : 'No']);
    const cp = this._st('cardPlay'); if (usable(cp) && cp.state) rows.push(['Last card request', cp.state]);
    const snd = this._st('sound'); if (usable(snd)) rows.push(['Night sound', snd.state]);
    if (this._lib?.cardStats) {
      const st = this._lib.cardStats;
      rows.push(['Library index', `${st.files} files, ${(st.bytes / 1048576).toFixed(0)} MB`]);
      for (const [dir, n] of Object.entries(st.dirs)) rows.push([`  ${dir}/`, String(n)]);
    } else if (this._lib) rows.push(['Library index', 'card/index.txt not available']);
    kv.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('');
  }

  // --- 7-segment previews ---
  _setupDisplays() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const add = (host, frame) => { if (host) this._players.push({ host, seg: new Seg7(host), frame }); };
    this._msgT0 = performance.now();
    const nowTs = {}, txtTs = {};
    add($('now-disp'), (now) => {
      const msg = $('msg')?.value || '';
      const cap = $('now-disp-cap');
      if (msg) { cap.textContent = 'Preview of your message'; return this._osdFrame(msg, now - this._msgT0); }
      if (this._has('clock') && !isOn(this._st('clock'))) { cap.textContent = 'Display is off'; return [[0, 0, 0, 0], false]; }
      const mode = this._st('display')?.state || 'Clock';
      if (mode === 'Clock') {
        const d = new Date(); const h = d.getHours() % 12 || 12;
        cap.textContent = 'Clock';
        return [[...`${String(h).padStart(2, ' ')}${String(d.getMinutes()).padStart(2, '0')}`].map(glyph), true];
      }
      if (mode === 'Text' || mode === 'Ticker') { cap.textContent = `${mode}: display text`; return this._textFrame(mode, this._st('displayText')?.state, now, nowTs); }
      if (mode === 'Custom') { cap.textContent = 'Custom animation'; return this._artFrame(now); }
      cap.textContent = `${mode} animation (not previewed)`;
      return this._osdFrame(mode, (now - this._msgT0) % 4000);
    });
    add($('txt-disp'), (now) => this._textFrame(this._previewMode || (this._st('display')?.state === 'Ticker' ? 'Ticker' : 'Text'), $('dtext')?.value, now, txtTs));
    add($('art-disp'), (now) => this._artFrame(now));
  }
  _osdFrame(text, el) {     // the firmware's on-screen message: upper case, <= 4 still/centred, longer scrolls once
    const t = text.toUpperCase();
    if (t.length <= 4) return [centred(t, true), false];
    const STEP = 280, total = 600 + (t.length - 4) * STEP + 1500 + 500;
    const e = el % total;
    if (e > total - 500) return [[0, 0, 0, 0], false];
    return [window4(t, Math.min(t.length - 4, e < 600 ? 0 : Math.floor((e - 600) / STEP))), false];
  }
  _textFrame(mode, text, now, ts) {      // ts: per-preview ticker state {txt, t0}
    text = text || '';
    if (mode !== 'Ticker') return [centred(text, false), false];
    const s = '    ' + text;
    const speed = clamp(+(this._st('tickerSpeed')?.state) || 350, 50, 5000);
    if (s !== ts.txt) { ts.txt = s; ts.t0 = now; }
    const idx = Math.floor((now - ts.t0) / speed) % s.length;
    const b = [0, 1, 2, 3].map((k) => glyph(s[(idx + k) % s.length]));
    return [b, false];
  }
  _artFrame(now) {
    if (this._artParsedSrc !== this._artSrc) { this._artParsedSrc = this._artSrc; this._artFrames = parseArt(this._artSrc); this._artT0 = now; }
    const fr = this._artFrames; if (!fr || !fr.length) return [[0, 0, 0, 0], false];
    const total = fr.reduce((s, f) => s + f.ms, 0);
    let e = (now - this._artT0) % total;
    for (const f of fr) { if (e < f.ms) return [f.d, f.colon]; e -= f.ms; }
    return [fr[0].d, fr[0].colon];
  }
  _tick() {
    if (!this._players.length) return;
    const now = performance.now();
    for (const p of this._players) {
      if (!p.host.isConnected || !p.host.getClientRects().length) continue;   // hidden tab: skip
      try { const [b, c] = p.frame(now); p.seg.set(b, c); } catch (e) { /* keep ticking */ }
    }
  }
  _syncPreviewModeChips() {
    const w = this.shadowRoot.getElementById('pmode'); if (!w) return;
    const cur = this._previewMode || (this._st('display')?.state === 'Ticker' ? 'Ticker' : 'Text');
    w.querySelectorAll('.chip').forEach((c) => c.classList.toggle('sel', c.dataset.v === cur));
  }

  // --- library ---
  async _loadLibrary() {
    this._libLoading = true;
    const get = async (p, text) => {
      const r = await fetch(p, { cache: 'no-cache', credentials: 'same-origin' });
      if (!r.ok) throw new Error(`${r.status} ${p}`);
      return text ? r.text() : r.json();
    };
    const [themes, show, learn, cues, jokes, card] = await Promise.allSettled([
      get(`${HATCH}/themes/manifest.json`), get(`${HATCH}/show/show_manifest.json`), get(`${HATCH}/show/learn/index.json`),
      get(`${HATCH}/show/cues.json`), get(`${HATCH}/show/jokes.json`), get(`${HATCH}/card/index.txt`, true)]);
    const val = (r) => (r.status === 'fulfilled' ? r.value : null);
    const errors = [];
    if (!val(themes)) errors.push('themes/manifest.json');
    if (!val(show)) errors.push('show/show_manifest.json');
    if (!val(learn)) errors.push('show/learn/index.json');
    if (!val(card)) errors.push('card/index.txt');
    try { this._lib = buildLibrary({ themes: val(themes), show: val(show), learn: val(learn), cues: val(cues), jokes: val(jokes), card: val(card) }); }
    catch (e) { console.error('hatch-portal: library', e); this._lib = { items: [], cardSet: new Set(), cardStats: null }; errors.push(String(e.message || e)); }
    this._lib.errors = errors;
    await this._loadOverrides(false);
    this._libLoading = false;
    if (this._built) { this._renderLibrary(); this._renderCardLibrary(); this._renderNow(); }
  }

  // --- overrides (v2) ---
  // Source of truth: HA. sensor.hatch_overrides (attribute "items") when it exists, else /local/hatch/overrides.json
  // (fetched with a cache-busting query). A write shows at once as a "pending" change layered over that source.
  // It is dropped when the source shows the value, or, once HA has answered ok, as soon as the stored entry for
  // that path changes at all (HA may store something else, e.g. pink instead of red), or after a timeout.
  _ovSensorItems() {
    const it = this._st('overridesSensor')?.attributes?.items;
    return it && typeof it === 'object' && !Array.isArray(it) ? it : null;
  }
  async _loadOverrides(render = true) {
    let items = this._ovSensorItems();
    if (!items) {
      let data = null;
      try {
        const r = await fetch(`${OVERRIDES_URL}?t=${Date.now()}`, { cache: 'no-store', credentials: 'same-origin' });
        if (r.ok) data = await r.json();
      } catch (e) { /* missing or invalid = no overrides */ }
      items = data && data.items && typeof data.items === 'object' && !Array.isArray(data.items) ? data.items : {};
      this._ovUpdated = data && data.updated;
    }
    this._ovFetched = items;
    this._applyOverrides();
    if (render && this._built) this._renderLibrary();
  }
  _applyOverrides() {
    const now = Date.now(), fetched = this._ovFetched || {};
    const J = (v) => JSON.stringify(v === undefined ? null : v);
    this._pending = (this._pending || []).filter((p) => {
      if (p.until <= now) return false;
      const cur = fetched[p.path];
      if (p.reset ? !cur : cur && J(cur[p.field]) === J(p.value)) return false;   // source shows it
      if (p.committed && J(cur) !== p.before) return false;                        // HA stored something (maybe different)
      return true;
    });
    const merged = {};
    for (const [k, v] of Object.entries(fetched)) if (v && typeof v === 'object') merged[k] = { ...v };
    for (const p of this._pending) {
      if (p.reset) delete merged[p.path];
      else merged[p.path] = { ...(merged[p.path] || {}), [p.field]: p.value };
    }
    this._ov = merged;
    if (!this._lib) return;
    for (const it of this._lib.items) {
      const keys = [OV_PATH(it), it.file.replace(/^show\//, '')];
      if (it.cat === 'songs') keys.push(it.file.split('/').pop());
      const k = keys.find((x) => merged[x]);
      it.ov = k ? merged[k] : null;
    }
  }
  _refetchOverrides() {
    if (this._ovSensorItems()) return;            // the sensor's state updates drive re-renders
    (this._ovTimers || []).forEach(clearTimeout);
    this._ovTimers = [0, 800, 2500, 6000].map((ms) => setTimeout(() => this._loadOverrides(true), ms));
  }
  _canEdit(it) {
    if (!this._has('portalSet') && SVC_SET[0] === 'script') return false;
    return ['songs', 'jokes', 'facts', 'chipmunks', 'phonics'].includes(it.cat) || (it.cat === 'extras' && ['silly', 'tags'].includes(it.sub));
  }
  // Service call that returns the service response (HA's {ok, message}). callWS is used when available because
  // older frontends silently ignore callService's returnResponse argument.
  async _callResp(domain, service, data) {
    const h = this._hass;
    const res = typeof h.callWS === 'function'
      ? await h.callWS({ type: 'call_service', domain, service, service_data: data, return_response: true })
      : await h.callService(domain, service, data, undefined, false, true);
    return res && typeof res === 'object' && 'response' in res ? res.response : undefined;
  }
  async _ovSend(pend, domain, service, data, okMsg) {
    const path = pend.path;
    pend.before = JSON.stringify((this._ovFetched || {})[path] ?? null);
    pend.until = Date.now() + 15000;
    this._pending.push(pend);
    this._applyOverrides(); this._renderLibrary();
    let resp, err;
    try { resp = await this._callResp(domain, service, data); } catch (e) { err = e?.message || e?.error || String(e); }
    if (!err && resp && resp.ok === false) err = resp.message || 'Home Assistant refused the change';
    if (err) {
      this._pending = this._pending.filter((p) => p !== pend);
      this._applyOverrides(); this._renderLibrary();
      this._toast(`Not saved: ${err}`, true);
      return false;
    }
    pend.committed = true;
    pend.until = Date.now() + 7000;
    this._toast(resp && resp.message && !/^ok\b/i.test(String(resp.message).trim()) ? resp.message : okMsg);
    this._applyOverrides(); this._renderLibrary();
    this._refetchOverrides();
    return true;
  }
  _ovWrite(i, field, value) {
    const it = this._lib?.items[i]; if (!it) return;
    const path = OV_PATH(it);
    this._pending = this._pending.filter((p) => !(p.path === path && (p.reset || p.field === field)));
    return this._ovSend({ path, field, value }, SVC_SET[0], SVC_SET[1], { path, field, value }, 'Saved');
  }
  _ovReset(i) {
    const it = this._lib?.items[i]; if (!it) return;
    const path = OV_PATH(it);
    this._pending = this._pending.filter((p) => p.path !== path);
    return this._ovSend({ path, reset: true }, SVC_RESET[0], SVC_RESET[1], { path }, 'Reset to default');
  }
  _editorHtml(it) {
    const en = isEnabled(it);
    let h = `<div class="edit">
      <div class="erow"><span>In the show</span><span class="switch"><input type="checkbox" data-act="ov-enabled" data-i="${it.i}"${en ? ' checked' : ''} aria-label="${esc(it.title)} in the show"><span></span></span></div>`;
    if (it.cat === 'songs') {
      const sel = presetIndex(effColour(it)), fx = effEffect(it) || 'None';
      h += `<div class="erow"><span>Colour</span><div class="swatches sm">${PALETTE.map((p, j) => p.white ? '' :
        `<button class="sw esw${j === sel ? ' sel' : ''}" data-act="ov-colour" data-i="${it.i}" data-c="${j}" title="${p.name}" aria-label="${p.name}" style="background:${p.white ? WARM_SWATCH : rgbCss(p.rgb)}"></button>`).join('')}</div></div>
        <div class="erow"><span>Effect</span><select data-act="ov-effect" data-i="${it.i}" aria-label="Effect">${EDIT_EFFECTS.map((e) =>
          `<option value="${esc(e)}"${e === fx ? ' selected' : ''}>${esc(e)}</option>`).join('')}</select></div>`;
    }
    const canReset = SVC_RESET[0] !== 'script' || this._has('portalReset');
    h += `<div class="erow end">${isEdited(it) && canReset ? `<button class="link" data-act="ov-reset" data-i="${it.i}">Reset to default</button>` : '<span>Default settings</span>'}</div></div>`;
    return h;
  }

  _renderLibrary() {
    const root = this.shadowRoot, lib = this._lib;
    const cats = root.getElementById('cats'), subs = root.getElementById('subs'), out = root.getElementById('lib');
    if (!cats || !lib) return;
    const q = this._query.trim().toLowerCase();
    const words = q.split(/\s+/).filter(Boolean);
    const match = (it) => words.every((w) => it.search.includes(w));
    const pool = lib.items.filter(match);
    const count = (c) => (c === 'all' ? pool.length : pool.filter((i) => i.cat === c).length);
    cats.innerHTML = CATS.map((c) => `<button class="chip${c.id === this._cat ? ' sel' : ''}" data-act="cat" data-v="${c.id}">${c.label}<span class="n">${count(c.id)}</span></button>`).join('');
    const cat = CATS.find((c) => c.id === this._cat) || CATS[0];
    subs.hidden = !cat.subs;
    if (cat.subs) subs.innerHTML = [[null, 'All'], ...cat.subs].map(([v, l]) => `<button class="chip${v === this._sub ? ' sel' : ''}" data-act="sub" data-v="${v ?? ''}">${l}</button>`).join('');
    let items = pool.filter((i) => cat.id === 'all' || i.cat === cat.id);
    if (cat.subs && this._sub) items = items.filter((i) => i.sub === this._sub);

    const night = !!this._night;
    const g = night ? ' disabled' : '';
    let h = '';
    if (lib.errors?.length) h += `<div class="note">Not available: ${lib.errors.map(esc).join(', ')}. Ask HA to mirror it under /local/hatch/.</div>`;
    if (cat.id === 'toots' && this._has('toot')) h += `<div class="card" style="padding:12px"><div class="row2"><div class="grow muted">Toot! stops what's playing, toots, then carries on.</div><button class="btn primary" data-act="toot" data-guard="audio"${g}>${svg('cloud')}Toot!</button></div></div>`;
    const songs = items.filter((i) => i.cat === 'songs'), rest = items.filter((i) => i.cat !== 'songs');
    if (songs.length || rest.length) h += `<div class="legend"><span>${svg('play')}Play on Hatch</span><span>·</span><span>${svg('headphones')}Preview on this phone</span></div>`;
    if (songs.length) {
      h += `<div class="songs">${songs.map((it) => { const fx = effEffect(it); return `<div class="song${isEnabled(it) ? '' : ' off'}" style="--sw:${colourCss(effColour(it))}">
        <div class="swatch"></div>
        <div class="body"><div class="t">${esc(it.title)}</div><div class="badges">${isEnabled(it) ? '' : '<span class="badge offb">off</span>'}${fx ? `<span class="badge">${esc(fx)}</span>` : ''}<span class="badge dur">${fmtDur(it.dur)}</span>${isEdited(it) ? '<span class="badge ed">• edited</span>' : ''}</div></div>
        <div class="acts">${this._hatchBtn(it, g)}${this._previewBtn(it)}${this._editBtn(it)}</div>
        ${this._editI === it.i && this._canEdit(it) ? this._editorHtml(it) : ''}</div>`; }).join('')}</div>`;
    }
    if (rest.length) {
      const shown = rest.slice(0, 400);
      h += `<div class="list">${shown.map((it) => `<div class="item${isEnabled(it) ? '' : ' off'}">
        ${this._hatchBtn(it, g)}
        <div class="meta"><div class="t">${esc(it.title)}</div><div class="s">${[isEnabled(it) ? '' : '<span class="badge offb">off</span>', isEdited(it) ? '<span class="badge ed">• edited</span>' : '', SUB_LABEL[it.sub] && !this._sub ? `<span class="badge">${esc(SUB_LABEL[it.sub])}</span>` : '', it.dur ? fmtDur(it.dur) : '', esc(it.sub2 || '')].filter(Boolean).join(' ')}</div></div>
        ${this._previewBtn(it)}${this._editBtn(it)}
        ${this._editI === it.i && this._canEdit(it) ? this._editorHtml(it) : ''}</div>`).join('')}</div>`;
    }
    if (!songs.length && !rest.length) h += `<div class="empty">${lib.items.length ? 'Nothing matches.' : 'The library is empty.'}</div>`;
    out.innerHTML = h;
    this._syncHatchButtons();
  }

  // --- v2.2.2 library row buttons: main = play on the Hatch (stop while that item plays there), small = phone preview ---
  _hatchBtn(it, g) {
    return `<button class="hb" data-act="hatch" data-i="${it.i}" data-guard="audio"${g} aria-label="Play ${esc(it.title)} on the Hatch" title="Play on the Hatch">${svg('play')}</button>`;
  }
  _previewBtn(it) {
    const on = this._previewI === it.i;
    return `<button class="pv sm${on ? ' playing' : ''}" data-act="preview" data-i="${it.i}" aria-label="Preview on this phone" title="Preview on this phone">${svg(on ? 'pause' : 'headphones')}</button>`;
  }
  _hatchOffline() {
    return ['speaker', 'sound'].some((k) => this._st(k)?.state === 'unavailable');
  }
  // What the Hatch is playing right now, as a set of library paths (null = nothing playing). now_playing holds
  // "<file>|ts" (themes/x.flac, stories/..., or hatch_play_item's card path / stream file); card_play holds the last card
  // request and only counts while the card plays and no loop sound is selected (it keeps its value after the end).
  _hatchNow() {
    const sd = isOn(this._st('sdPlaying')), mp = this._st('speaker');
    const streaming = !!mp && ['playing', 'buffering', 'announcing'].includes(mp.state);
    if (!sd && !streaming) return null;
    const keys = new Set();
    const np = this._st('nowPlaying'); if (usable(np) && np.state) { const f = np.state.split('|')[0]; if (f) keys.add(f); }
    const snd = this._st('sound'), loop = usable(snd) && snd.state !== 'Off';
    const cp = this._st('cardPlay');
    if (sd && !loop && usable(cp) && cp.state && cp.state !== 'STOP') keys.add(cp.state.split('@')[0]);
    return keys;
  }
  _isOnHatch(it, keys) { return !!keys && !!it && (keys.has(it.file) || keys.has(it.card)); }
  _syncHatchButtons() {
    const lib = this._lib; if (!lib) return;
    const keys = this._hatchNow(), off = this._hatchOffline(), night = !!this._night;
    this.shadowRoot.querySelectorAll('.hb[data-act="hatch"]').forEach((b) => {
      const it = lib.items[+b.dataset.i]; if (!it) return;
      const on = this._isOnHatch(it, keys);
      if (b.dataset.on !== String(on)) { b.dataset.on = String(on); b.classList.toggle('on', on); b.innerHTML = svg(on ? 'stop' : 'play'); }
      b.disabled = off || (night && !on);          // a playing item can always be stopped; offline = nothing to send to
      b.title = off ? 'Hatch offline' : on ? 'Stop on the Hatch' : it.cat === 'toots' ? 'Toot on the Hatch (stops, toots, carries on)' : 'Play on the Hatch';
      b.setAttribute('aria-label', `${off ? 'Hatch offline' : on ? 'Stop' : 'Play on the Hatch'}: ${it.title}`);
    });
  }

  _editBtn(it) {
    if (!this._canEdit(it)) return '';
    const open = this._editI === it.i;
    return `<button class="eb${open ? ' sel' : ''}" data-act="edit" data-i="${it.i}" aria-expanded="${open}" aria-label="Edit ${esc(it.title)}" title="Edit">${svg('edit')}</button>`;
  }
  _setPreviewIcon(i, playing) {
    this.shadowRoot.querySelectorAll(`.pv[data-act="preview"][data-i="${i}"]`).forEach((b) => { b.classList.toggle('playing', playing); b.innerHTML = svg(playing ? 'pause' : 'headphones'); });
  }
  _preview(i) {
    const it = this._lib?.items[i]; if (!it) return;
    if (!this._audio) {
      this._audio = new Audio();
      this._audio.preload = 'none';
      this._audio.addEventListener('timeupdate', () => {
        const a = this._audio, p = this.shadowRoot.getElementById('pl-p');
        if (p && a.duration) p.style.width = `${(100 * a.currentTime) / a.duration}%`;
      });
      this._audio.addEventListener('ended', () => this._stopPreview());
      this._audio.addEventListener('error', () => { if (this._previewI >= 0) { this._toast("Couldn't load the preview", true); this._stopPreview(); } });
    }
    if (this._previewI === i) { this._stopPreview(); return; }
    if (this._previewI >= 0) this._setPreviewIcon(this._previewI, false);
    this._previewI = i;
    this._audio.src = it.url;
    this._audio.play().catch((e) => { if (e?.name !== 'AbortError') { this._toast("This browser can't play the preview", true); this._stopPreview(); } });
    this._setPreviewIcon(i, true);
    const pl = this.shadowRoot.getElementById('player');
    pl.hidden = false;
    this.shadowRoot.getElementById('pl-t').textContent = it.title;
    this.shadowRoot.getElementById('pl-p').style.width = '0';
  }
  _stopPreview() {
    if (this._audio) { this._audio.pause(); }
    if (this._previewI >= 0) this._setPreviewIcon(this._previewI, false);
    this._previewI = -1;
    const pl = this.shadowRoot.getElementById('player'); if (pl) pl.hidden = true;
  }

  async _playOnHatch(i) {
    const it = this._lib?.items[i]; if (!it || this._guardBlocked()) return;
    if (this._hatchOffline()) { this._toast('Hatch offline', true); return; }
    // v2.2.2: the Hatch is card-only. The panel never streams (no media_player.play_media): songs go through HA's
    // song script, toots through script.hatch_toot, everything else through script.hatch_play_item (card first; HA owns
    // the guards, the take-over and the daytime-only stream fallback).
    if (it.cat === 'songs') {
      if (!this._ids.playSong) { this._toast('script.hatch_play_song not found', true); return; }
      if (!isEnabled(it)) { this._toast(`${it.title} is switched off in Hatch Studio (Edit: In the show)`, true); return; }
      const f = this._scriptFields('playSong');
      const key = (f && ['file', 'song', 'title', 'name', 'track'].find((k) => k in f)) || 'file';
      this._lastSent = { title: it.title, at: Date.now() };
      try {
        // hatch_play_song is mode: single, so a second song was silently dropped while one ran: end the running
        // song / Play-all run first. script.turn_on returns at once (a direct script call waits for the whole song).
        const running = ['playSong', 'playSongs'].map((k) => this._ids[k]).filter((id) => id && isOn(this._hass.states[id]));
        if (running.length) await this._call('script', 'turn_off', { entity_id: running });
        await this._call('script', 'turn_on', { entity_id: this._ids.playSong,
          variables: { [key]: key === 'file' ? it.file.split('/').pop() : it.title } }, `Starting ${it.title} on the Hatch`);
      } catch (e) { /* toasted */ }
      return;
    }
    if (it.cat === 'toots') {
      if (!this._ids.toot) { this._toast('script.hatch_toot not found', true); return; }
      const data = { source: 'button' };
      const f = this._scriptFields('toot');
      if (f && 'name' in f) data.name = it.file.split('/').pop().replace(/\.[a-z0-9]+$/i, '');   // e.g. toot_braap
      await this._call('script', this._ids.toot.split('.')[1], data, 'Toot!').catch(() => {});
      return;
    }
    if (this._ids.playItem) {
      this._lastSent = { title: it.title, at: Date.now() };
      await this._call('script', 'turn_on', { entity_id: this._ids.playItem, variables: { path: it.card, file: it.file } },
        `Starting ${it.title} on the Hatch`).catch(() => {});
    } else if (this._ids.cardPlay && it.onCard) {
      this._playFromCard(i);             // until HA has script.hatch_play_item: straight from the card, never streamed
    } else {
      this._toast(`${it.title} is not on the SD card (run Sync on the Card tab)`, true);
      return;
    }
    // Songs carry a look: if the light is on, match its colour and effect (HA's song script would do this itself).
    const col = it.cat === 'songs' ? effColour(it) : null;
    if (col && isOn(this._st('light')) && this._matchSongLight) {
      const data = { entity_id: this._ids.light };
      if (isWhite(col)) data.white = this._st('light').attributes.brightness || 102;
      else data.rgb_color = col.map((v) => Math.round(clamp(v, 0, 1) * 255));
      const fx = effEffect(it); if (fx) data.effect = fx;
      this._call('light', 'turn_on', data).catch(() => {});
    }
  }
  _playFromCard(i) {
    const it = this._lib?.items[i]; if (!it || this._guardBlocked() || !this._ids.cardPlay) return;
    this._lastSent = { title: it.title, at: Date.now() };
    this._call('text', 'set_value', { entity_id: this._ids.cardPlay, value: it.card }, `Playing ${it.title} on the Hatch (from the card)`).catch(() => {});
  }

  // --- events ---
  _onClick(e) {
    const el = e.target.closest('[data-act]'); if (!el || el.disabled) return;
    const act = el.dataset.act, $ = (id) => this.shadowRoot.getElementById(id);
    if (el.matches('input, select, textarea')) return;   // handled in change/input
    switch (act) {
      case 'menu': this.dispatchEvent(new Event('hass-toggle-menu', { bubbles: true, composed: true })); break;
      case 'tab': {
        this._tab = el.dataset.tab;
        try { localStorage.setItem('hatch-portal-tab', this._tab); } catch (err) { /* ignore */ }
        this.shadowRoot.querySelectorAll('nav.tabs button').forEach((b) => b.classList.toggle('sel', b === el));
        this.shadowRoot.querySelectorAll('section.tab').forEach((s) => { s.hidden = s.dataset.tab !== this._tab; });
        this.scrollTop = 0;
        break;
      }
      case 'stop': this._stop(); break;
      case 'toot': if (!this._guardBlocked()) this._call('script', this._ids.toot.split('.')[1], {}, 'Toot!').catch(() => {}); break;
      case 'prev-track': if (!this._guardBlocked()) this._call('script', this._ids.prev.split('.')[1], {}, 'Previous').catch(() => {}); break;
      case 'next': if (!this._guardBlocked()) this._call('script', this._ids.next.split('.')[1], {}, 'Next').catch(() => {}); break;
      case 'colour': {
        if (this._guardBlocked()) break;
        const p = PALETTE[+el.dataset.i], s = this._st('light'), id = this._ids.light;
        const data = { entity_id: id };
        if (p.white) {
          const modes = s?.attributes.supported_color_modes || [];
          if (modes.includes('white')) data.white = isOn(s) && s.attributes.brightness ? s.attributes.brightness : 102;
          else if (modes.includes('rgbw')) data.rgbw_color = [0, 0, 0, 255];
          else if (modes.includes('color_temp')) data.color_temp_kelvin = 2700;
          else data.rgb_color = [255, 200, 140];
        } else data.rgb_color = p.rgb.map((v) => Math.round(v * 255));
        this._call('light', 'turn_on', data, p.name).catch(() => {});
        break;
      }
      case 'effect': if (!this._guardBlocked()) this._setEffect(el.dataset.v); break;
      case 'display': if (!this._guardBlocked()) this._call('select', 'select_option', { entity_id: this._ids.display, option: el.dataset.v }).catch(() => {}); break;
      case 'face': if (this._guardBlocked()) break; this._call('select', 'select_option', { entity_id: this._ids.face, option: el.dataset.v }).catch(() => {}); break;
      case 'msg-send': {
        if (this._guardBlocked()) break;
        const inp = $('msg'), v = inp.value.trim(); if (!v) break;
        this._call('text', 'set_value', { entity_id: this._ids.displayMessage, value: v }, 'Sent to the display')
          .then(() => { inp.value = ''; }).catch(() => {});
        break;
      }
      case 'dtext-save': {
        if (this._guardBlocked()) break;
        const inp = $('dtext');
        this._call('text', 'set_value', { entity_id: this._ids.displayText, value: inp.value }, 'Display text saved')
          .then(() => { delete inp.dataset.dirty; }).catch(() => {});
        break;
      }
      case 'pmode': this._previewMode = el.dataset.v; this._syncPreviewModeChips(); break;
      case 'art-preview': this._artSrc = $('art').value; break;
      case 'art-save': {
        if (this._guardBlocked()) break;
        const inp = $('art'); this._artSrc = inp.value;
        this._call('text', 'set_value', { entity_id: this._ids.displayArt, value: inp.value }, 'Animation saved')
          .then(() => { delete inp.dataset.dirty; }).catch(() => {});
        break;
      }
      case 'card-sync': if (!this._guardBlocked()) this._call('button', 'press', { entity_id: this._ids.cardSync }, 'Card sync started').catch(() => {}); break;
      case 'card-sync-stop': this._call('button', 'press', { entity_id: this._ids.cardSyncStop }, 'Stopping card sync').catch(() => {}); break;
      case 'cat': this._cat = el.dataset.v; this._sub = null; this._renderLibrary(); break;
      case 'sub': this._sub = el.dataset.v || null; this._renderLibrary(); break;
      case 'preview': this._preview(+el.dataset.i); break;
      case 'preview-stop': this._stopPreview(); break;
      case 'hatch': {
        const it = this._lib?.items[+el.dataset.i]; if (!it) break;
        if (this._isOnHatch(it, this._hatchNow())) { this._stop(); break; }   // script.hatch_stop
        this._playOnHatch(+el.dataset.i);
        break;
      }
      case 'scene': {
        if (this._guardBlocked()) break;
        const sc = SCENES.find((x) => x.key === el.dataset.key); if (!sc || !this._ids[sc.key]) break;
        const hr = new Date().getHours();
        if (hr < 7 || hr >= 19) { this._toast('Scenes run 07:00-19:00 only', true); break; }
        this._call('script', this._ids[sc.key].split('.')[1], {}, `${sc.label}!`).catch(() => {});
        break;
      }
      case 'edit': this._editI = this._editI === +el.dataset.i ? -1 : +el.dataset.i; this._renderLibrary(); break;
      case 'ov-colour': { const p = PALETTE[+el.dataset.c]; if (p && p.rgb) this._ovWrite(+el.dataset.i, 'colour_rgb', p.rgb.slice()); break; }
      case 'ov-reset': this._ovReset(+el.dataset.i); break;
      default: break;
    }
  }

  _onChange(e) {
    const el = e.target, act = el.dataset?.act; if (!act) return;
    const v = el.value;
    switch (act) {
      case 'volume':
        this._hold.set(el, Date.now() + 1500);
        this._call('media_player', 'volume_set', { entity_id: this._ids.speaker, volume_level: clamp(+v / 100, 0, 1) }).catch(() => {});
        break;
      case 'sound':
        if (this._guardBlocked()) { this._fillSelect(el, this._st('sound')); break; }
        this._call('select', 'select_option', { entity_id: this._ids.sound, option: v }, v === 'Off' ? 'Night sound off' : `Night sound: ${v}`).catch(() => {});
        break;
      case 'brightness':
        this._hold.set(el, Date.now() + 1500);
        if (this._guardBlocked()) break;
        this._call('light', 'turn_on', { entity_id: this._ids.light, brightness_pct: clamp(+v, 1, 100) }).catch(() => {});
        break;
      case 'light-toggle':
        if (el.checked && this._guardBlocked()) { el.checked = false; break; }
        this._call('light', el.checked ? 'turn_on' : 'turn_off', { entity_id: this._ids.light }).catch(() => {});
        break;
      case 'clock':
        if (el.checked && this._guardBlocked()) { el.checked = false; break; }
        this._call('switch', el.checked ? 'turn_on' : 'turn_off', { entity_id: this._ids.clock }).catch(() => {});
        break;
      case 'display-select':
        if (this._guardBlocked()) { this._fillSelect(el, this._st('display')); break; }
        this._call('select', 'select_option', { entity_id: this._ids.display, option: v }).catch(() => {});
        break;
      case 'mode': {
        const k = el.dataset.key;
        if (el.checked && k !== 'grandparents' && this._guardBlocked()) { el.checked = false; break; }
        this._call('input_boolean', el.checked ? 'turn_on' : 'turn_off', { entity_id: this._ids[k] }).catch(() => { el.checked = !el.checked; });
        break;
      }
      case 'ov-enabled': this._ovWrite(+el.dataset.i, 'enabled', !!el.checked); break;
      case 'ov-effect': this._ovWrite(+el.dataset.i, 'effect', v); break;
      case 'num': {
        this._hold.set(el, Date.now() + 1500);
        this._call('number', 'set_value', { entity_id: this._ids[el.dataset.key], value: +v }).catch(() => {});
        break;
      }
      default: break;
    }
  }

  _onInput(e) {
    const el = e.target, $ = (id) => this.shadowRoot.getElementById(id);
    if (el.id === 'q') { this._query = el.value; clearTimeout(this._qT); this._qT = setTimeout(() => this._renderLibrary(), 120); return; }
    if (el.id === 'msg') { this._msgT0 = performance.now(); return; }
    if (el.id === 'dtext' || el.id === 'art') { el.dataset.dirty = '1'; return; }
    if (el.id === 'vol') { this._hold.set(el, Infinity); $('vol-v').textContent = `${el.value}%`; return; }
    if (el.id === 'bri') { this._hold.set(el, Infinity); $('bri-v').textContent = `${el.value}%`; return; }
    if (el.dataset.act === 'num') {
      this._hold.set(el, Infinity);
      const a = this._st(el.dataset.key)?.attributes || {};
      $(`num-${el.dataset.key}-v`).textContent = `${+(+el.value).toFixed(2)}${a.unit_of_measurement ? ' ' + a.unit_of_measurement : ''}`;
    }
  }

  async _setEffect(effect) {
    const id = this._ids.light; if (!id) return;
    const f = this._scriptFields('setEffect');
    if (f && 'effect' in f) { this._call('script', this._ids.setEffect.split('.')[1], { effect }, `Effect: ${effect}`).catch(() => {}); return; }
    try {
      // The Hatch can drop an effect sent together with turn-on from off: turn on first, then set it.
      if (!isOn(this._st('light'))) { await this._call('light', 'turn_on', { entity_id: id }); await sleep(1000); }
      await this._call('light', 'turn_on', { entity_id: id, effect }, `Effect: ${effect}`);
    } catch (e) { /* toasted */ }
  }

  _stop() {
    this._stopPreview();
    this._lastSent = null;
    if (this._ids.stop) { this._call('script', this._ids.stop.split('.')[1], {}, 'Stopped').catch(() => {}); return; }
    // No HA stop script: stop the stream, the card loop and any card library playback directly.
    const jobs = [];
    if (this._ids.speaker) jobs.push(this._hass.callService('media_player', 'media_stop', { entity_id: this._ids.speaker }));
    if (this._ids.sound) jobs.push(this._hass.callService('select', 'select_option', { entity_id: this._ids.sound, option: 'Off' }));
    if (this._ids.cardPlay) jobs.push(this._hass.callService('text', 'set_value', { entity_id: this._ids.cardPlay, value: 'STOP' }));
    Promise.allSettled(jobs).then((r) => this._toast(r.some((x) => x.status === 'rejected') ? 'Stop: some calls failed' : 'Stopped', r.some((x) => x.status === 'rejected')));
  }
}

HatchPortal.prototype._matchSongLight = true;

// ---------- library model ----------
function buildLibrary({ themes, show, learn, jokes, card }) {
  const items = [];
  const cardLines = card ? card.split(/\r?\n/).map((l) => l.split('\t')).filter((p) => p[0]) : [];
  const cardSet = new Set(cardLines.map((p) => p[0].trim()));
  let cardStats = null;
  if (card) {
    const dirs = {}; let bytes = 0;
    for (const p of cardLines) { const d = p[0].split('/')[0]; dirs[d] = (dirs[d] || 0) + 1; bytes += +p[1] || 0; }
    cardStats = { files: cardLines.length, bytes, dirs };
  }
  const add = (it) => {
    it.i = items.length;
    it.url = `${HATCH}/${it.file.split('/').map(encodeURIComponent).join('/')}`;
    it.onCard = !!it.card && cardSet.has(it.card);
    it.search = [it.title, it.sub2, it.cat, SUB_LABEL[it.sub], it.effect, it.file].filter(Boolean).join(' ').toLowerCase();
    items.push(it);
  };

  // Songs
  for (const s of themes?.items || []) {
    if (!s.file) continue;
    add({ cat: 'songs', title: s.title || pretty(s.file), file: `themes/${s.file}`, dur: s.duration_seconds, colour: s.colour_rgb,
      effect: s.effect, card: `themes/${toCardPath(s.file)}` });
  }

  // Speech content: show_manifest (or, failing that, the card index with .wav -> .flac)
  let paths = (show?.files || []).map((f) => f.path).filter(Boolean);
  if (!paths.length && cardLines.length) {
    paths = cardLines.map((p) => p[0]).filter((p) => !/^(themes|sfx)\//.test(p)).map((p) => p.replace(/\.wav$/i, '.flac'));
  }
  const set = new Set(paths);
  paths = paths.filter((p) => /\.(flac|mp3|wav|ogg)$/i.test(p) && !(/\.mp3$/i.test(p) && set.has(p.replace(/\.mp3$/i, '.flac'))));
  const learnBy = {};
  for (const l of learn?.items || []) if (l.file) learnBy[l.file] = l;
  const jokeBy = {};
  for (const j of [...(jokes?.knock_knock || []), ...(jokes?.qa || [])]) if (j.id) jokeBy[j.id] = j;
  const n = (p) => { const m = /(\d+)\.[a-z0-9]+$/i.exec(p); return m ? String(+m[1]) : ''; };

  for (const p of paths) {
    const base = p.split('/').pop(), stem = base.replace(/\.[a-z0-9]+$/i, '');
    const it = { file: `show/${p}`, card: toCardPath(p) };
    const joke = jokeBy[stem];
    const lines = joke ? joke.segments.filter((s) => s.text).map((s) => cleanSpeech(s.text)) : [];
    const punch = joke ? joke.segments.find((s) => s.text && (s.cue === 'punch' || s.cue === 'answer')) : null;
    if (/^jokes\/(call|duet)\//.test(p) || /(^|\/)(call|duet)\/kk_/.test(p)) {
      it.cat = 'jokes'; it.sub = p.includes('/call/') ? 'kk-call' : 'kk-duet';
      it.title = lines[3] ? `Knock knock: ${lines[3]}` : `Knock-knock ${n(p)}`;
      it.sub2 = lines.length ? lines.join(' · ') : '';
    } else if (/(^|\/)qa\/pr_/.test(p)) {
      it.cat = 'jokes'; it.sub = 'princess'; it.title = lines[0] || `Princess joke ${n(p)}`; it.sub2 = lines.slice(1).join(' ');
    } else if (/(^|\/)qa\/rd_/.test(p)) {
      it.cat = 'jokes'; it.sub = 'riddles'; it.title = lines[0] || `Riddle ${n(p)}`; it.sub2 = lines.slice(1).join(' ');
    } else if (/(^|\/)qa\/cm_/.test(p)) {
      it.cat = 'chipmunks'; it.sub = 'chipmunk'; it.title = punch ? cleanSpeech(punch.text) : `Pip & Dot ${n(p)}`; it.sub2 = lines.join(' · ');
    } else if (/(^|\/)qa\/fa_/.test(p)) {
      it.cat = 'facts'; it.sub = 'fact'; it.title = punch ? cleanSpeech(punch.text) : lines[1] || `Animal fact ${n(p)}`;
    } else if (p.startsWith('learn/')) {
      const l = learnBy[p] || {};
      it.cat = 'phonics'; it.sub = l.type || (stem.startsWith('letter_') ? 'letter' : stem.startsWith('blend_') ? 'blend' : stem.startsWith('rhyme_') ? 'rhyme' : 'other');
      it.title = l.display ? `${l.display}${l.word && l.word.toUpperCase() !== String(l.display).toUpperCase() ? ` · ${l.word}` : ''}` : pretty(stem);
      it.sub2 = l.script ? cleanSpeech(l.script) : ''; it.dur = l.duration;
    } else if (p.startsWith('tags/')) {
      it.cat = 'extras'; it.sub = 'tags'; it.title = `${pretty(stem.replace(/_\d+$/, ''))} tag ${n(p)}`;
    } else if (p.startsWith('dubs/')) {
      it.cat = 'extras'; it.sub = 'dubs'; it.title = pretty(stem);
    } else if (p.startsWith('scenes/')) {     // audio for the Clean Up / Get Dressed scenes (played by HA's scene scripts)
      const m = /^(cleanup|dressed)_(.+)$/.exec(stem);
      it.cat = 'extras'; it.sub = 'scenes';
      it.title = m ? `${m[1] === 'cleanup' ? 'Clean Up' : 'Get Dressed'}: ${pretty(m[2]).toLowerCase().replace(/ 0*(\d+)$/, ' $1')}` : pretty(stem);
    } else if (p.startsWith('tts/')) {
      it.cat = 'extras'; it.sub = 'silly'; it.title = /^silly_\d+$/.test(stem) ? `Silly line ${n(p)}` : pretty(stem);
    } else {
      it.cat = 'extras'; it.sub = 'other'; it.title = pretty(stem);
    }
    add(it);
  }

  // Toots (no directory listing on /local: known names plus any sfx/toot_* in the card index)
  const toots = new Set(TOOTS);
  for (const p of cardSet) { const m = /^sfx\/toot_(.+)\.wav$/i.exec(p); if (m) toots.add(m[1]); }
  for (const t of toots) add({ cat: 'toots', sub: 'toot', title: pretty(t), file: `sfx/toot_${t}.flac`, card: `sfx/toot_${t}.wav` });

  return { items, cardSet, cardStats };
}

if (!customElements.get('hatch-portal')) customElements.define('hatch-portal', HatchPortal);
export { HatchPortal, buildLibrary, parseArt, FONT };
