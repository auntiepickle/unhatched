// Self-hosted configuration UI for the Hatch Rest, injected into the ESPHome web_server v3 page.
// Adds a "Setup" panel with grouped controls: Spotify, Sound, Light, Schedule.

const BASE = location.origin;
let evtSource = null;
const state = {};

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
    state[d.id] = d;
    updateUI();
  });
  evtSource.onerror = () => {
    setTimeout(listenSSE, 3000);
  };
}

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

// Prefer an exact object_id match (`<domain>-<fragment>`) over a substring
// match, so e.g. "sound" binds to the Sound select, not Bedtime Sound.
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

// --- UI Components ---

function statusDot(online) {
  return el('span', { style: {
    display: 'inline-block', width: '8px', height: '8px', borderRadius: '50%',
    background: online ? '#4ade80' : '#ef4444', marginRight: '6px'
  }});
}

function card(title, ...children) {
  return el('div', { style: {
    background: '#1e1e2e', borderRadius: '12px', padding: '20px',
    marginBottom: '16px', border: '1px solid #313244'
  }},
    el('h3', { style: {
      margin: '0 0 12px', fontSize: '14px', fontWeight: '600',
      color: '#cdd6f4', letterSpacing: '0.03em'
    }}, title),
    ...children
  );
}

function inputRow(label, value, placeholder, onSet) {
  const inp = el('input', {
    type: 'text', value: value || '', placeholder: placeholder || '',
    style: {
      flex: '1', background: '#313244', border: '1px solid #45475a',
      borderRadius: '8px', padding: '8px 12px', color: '#cdd6f4',
      fontSize: '14px', outline: 'none', fontFamily: 'inherit'
    }
  });
  const btn = el('button', {
    onclick: () => onSet(inp.value),
    style: {
      background: '#89b4fa', color: '#1e1e2e', border: 'none',
      borderRadius: '8px', padding: '8px 16px', cursor: 'pointer',
      fontWeight: '600', fontSize: '13px', whiteSpace: 'nowrap'
    }
  }, 'Set');
  return el('div', { style: {
    display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '8px'
  }},
    el('label', { style: { color: '#a6adc8', fontSize: '13px', minWidth: '80px' }}, label),
    inp, btn
  );
}

function actionBtn(label, icon, onClick, color) {
  return el('button', {
    onclick: onClick,
    style: {
      background: color || '#89b4fa', color: '#1e1e2e', border: 'none',
      borderRadius: '8px', padding: '10px 20px', cursor: 'pointer',
      fontWeight: '600', fontSize: '14px', display: 'inline-flex',
      alignItems: 'center', gap: '6px'
    }
  }, icon ? `${icon} ${label}` : label);
}

function slider(label, value, min, max, unit, onChange) {
  const valSpan = el('span', { style: { color: '#cdd6f4', minWidth: '40px', textAlign: 'right', fontSize: '14px' }},
    `${Math.round(value || 0)}${unit || ''}`);
  const inp = el('input', {
    type: 'range', min: String(min), max: String(max),
    value: String(value || min),
    style: { flex: '1', accentColor: '#89b4fa' },
    oninput: () => {
      valSpan.textContent = `${inp.value}${unit || ''}`;
    },
    onchange: () => onChange(Number(inp.value))
  });
  return el('div', { style: {
    display: 'flex', gap: '10px', alignItems: 'center', marginBottom: '8px'
  }},
    el('label', { style: { color: '#a6adc8', fontSize: '13px', minWidth: '80px' }}, label),
    inp, valSpan
  );
}

function toggle(label, isOn, onChange) {
  const track = el('div', { style: {
    width: '40px', height: '22px', borderRadius: '11px', cursor: 'pointer',
    background: isOn ? '#89b4fa' : '#45475a', transition: 'background 0.2s',
    position: 'relative'
  }},
    el('div', { style: {
      width: '18px', height: '18px', borderRadius: '50%', background: '#cdd6f4',
      position: 'absolute', top: '2px',
      left: isOn ? '20px' : '2px', transition: 'left 0.2s'
    }})
  );
  track.onclick = () => onChange(!isOn);
  return el('div', { style: {
    display: 'flex', gap: '10px', alignItems: 'center', marginBottom: '8px',
    justifyContent: 'space-between'
  }},
    el('label', { style: { color: '#a6adc8', fontSize: '13px' }}, label),
    track
  );
}

// --- Sections ---

function spotifySection() {
  const url = findEntity('text', 'spotify_url');
  const urlVal = url ? url.value : '';
  return card('Spotify Connect',
    el('p', { style: { color: '#6c7086', fontSize: '13px', margin: '0 0 12px' }},
      'Stream Spotify to this device. Run a Spotify bridge on your network, then set its URL here.'),
    inputRow('Bridge URL', urlVal, 'http://192.168.1.100:8097/spotify.mp3', v => {
      apiPost(`text/spotify_url/set?value=${encodeURIComponent(v)}`);
    }),
    el('div', { style: { display: 'flex', gap: '8px', marginTop: '8px' }},
      actionBtn('Play Spotify', '▶', () => apiPost('button/play_spotify/press'), '#1db954'),
      actionBtn('Stop', '■', () => apiPost('media_player/speaker/stop'), '#f38ba8')
    )
  );
}

function soundSection() {
  const vol = findEntity('number', 'volume');
  const sound = findEntity('select', 'sound');
  const volVal = vol ? Number(vol.value) : 40;
  return card('Sound',
    slider('Volume', volVal, 0, 100, '%', v => {
      apiPost(`number/volume/set?value=${v}`);
    }),
    sound ? el('div', { style: { marginTop: '4px' }},
      el('label', { style: { color: '#a6adc8', fontSize: '13px', display: 'block', marginBottom: '4px' }}, 'Sound'),
      el('select', {
        style: {
          background: '#313244', border: '1px solid #45475a', borderRadius: '8px',
          padding: '8px 12px', color: '#cdd6f4', fontSize: '14px', width: '100%'
        },
        onchange: function() { apiPost(`select/sound/set?option=${encodeURIComponent(this.value)}`); }
      }, ...(sound.option || []).map(o =>
        el('option', o === sound.value ? { value: o, selected: '' } : { value: o }, o)
      ))
    ) : null
  );
}

function lightSection() {
  const light = findEntity('light', 'light');
  const isOn = light && light.state === 'ON';
  return card('Night Light',
    toggle('Light', isOn, on => {
      apiPost(`light/light/turn_${on ? 'on' : 'off'}`);
    }),
    isOn ? el('div', null,
      light.brightness !== undefined ? slider('Brightness', Math.round(light.brightness * 100), 0, 100, '%', v => {
        apiPost(`light/light/turn_on?brightness=${v}`);
      }) : null
    ) : null
  );
}

function scheduleSection() {
  const clockDisp = findEntity('switch', 'clock_display');
  const schedule = findEntity('switch', 'schedule');
  const storyLight = findEntity('switch', 'story_light');
  return card('Schedule & Display',
    clockDisp ? toggle('Clock Display', clockDisp.state === 'ON', on => {
      apiPost(`switch/clock_display/turn_${on ? 'on' : 'off'}`);
    }) : null,
    schedule ? toggle('Schedule', schedule.state === 'ON', on => {
      apiPost(`switch/schedule/turn_${on ? 'on' : 'off'}`);
    }) : null,
    storyLight ? toggle('Story Light', storyLight.state === 'ON', on => {
      apiPost(`switch/story_light/turn_${on ? 'on' : 'off'}`);
    }) : null
  );
}

function statusSection() {
  const wifi = findEntity('sensor', 'wifi_signal');
  const uptime = findEntity('sensor', 'uptime');
  const ip = findEntity('text_sensor', 'ip_address');
  return card('Device',
    el('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }},
      el('div', null,
        el('div', { style: { color: '#6c7086', fontSize: '11px' }}, 'WiFi Signal'),
        el('div', { style: { color: '#cdd6f4', fontSize: '14px' }}, wifi ? `${wifi.value} dBm` : '...')
      ),
      el('div', null,
        el('div', { style: { color: '#6c7086', fontSize: '11px' }}, 'IP Address'),
        el('div', { style: { color: '#cdd6f4', fontSize: '14px' }}, ip ? ip.value : '...')
      ),
      el('div', null,
        el('div', { style: { color: '#6c7086', fontSize: '11px' }}, 'Uptime'),
        el('div', { style: { color: '#cdd6f4', fontSize: '14px' }}, uptime ? `${Math.round(Number(uptime.value) / 60)}m` : '...')
      )
    ),
    el('div', { style: { marginTop: '12px' }},
      actionBtn('Restart', '↻', () => apiPost('button/restart/press'), '#f9e2af')
    )
  );
}

// --- Main ---

let root = null;

function render() {
  const container = el('div', { id: 'hatch-setup', style: {
    maxWidth: '480px', margin: '0 auto', padding: '16px',
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
  }},
    el('div', { style: { textAlign: 'center', marginBottom: '20px' }},
      statusDot(evtSource && evtSource.readyState === EventSource.OPEN),
      el('span', { style: { color: '#cdd6f4', fontSize: '15px', fontWeight: '600' }}, 'Hatch Setup')
    ),
    spotifySection(),
    soundSection(),
    lightSection(),
    scheduleSection(),
    statusSection()
  );
  return container;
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
  const style = document.createElement('style');
  style.textContent = `
    #hatch-setup input[type=range]::-webkit-slider-thumb { cursor: pointer; }
    #hatch-setup button:hover { opacity: 0.85; }
    #hatch-setup select:focus, #hatch-setup input:focus { border-color: #89b4fa; }
    body { background: #11111b !important; }
  `;
  document.head.appendChild(style);

  root = render();
  const espApp = document.querySelector('esp-app');
  if (espApp) {
    espApp.parentElement.insertBefore(root, espApp);
  } else {
    document.body.prepend(root);
  }

  listenSSE();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => setTimeout(inject, 500));
} else {
  setTimeout(inject, 500);
}
