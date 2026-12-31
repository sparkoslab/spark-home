'use strict';
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const ICON = {
  light: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3Z', plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0ZM12 17v4', climate: 'M14 14.5V5a2 2 0 0 0-4 0v9.5a4 4 0 1 0 4 0ZM12 9v8',
  remote: 'M8 3h8v18H8ZM12 7h.01M11 12h2M11 15h2', orb: 'M12 3a8 8 0 1 0 0 16 8 8 0 0 0 0-16ZM7 21h10M8 9c1-2 2.5-3 4.5-3', printer: 'M4 4h16v16H4ZM4 8h16M10 8v3l2 2 2-2V8M8 17h8', camera: 'M3 7h11v10H3ZM14 11l7-3v8l-7-3',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1', x: 'M6 6l12 12M18 6 6 18', dim: 'M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z',
  power: 'M12 3v8M7 6.5a7.5 7.5 0 1 0 10 0', mute: 'M4 9h4l5-4v14l-5-4H4ZM17 10l4 4M21 10l-4 4', 'vol +': 'M4 9h4l5-4v14l-5-4H4ZM19 9v6M16 12h6', 'vol -': 'M4 9h4l5-4v14l-5-4H4ZM16 12h6', input: 'M4 5h16v14H4ZM4 12h9M10 9l3 3-3 3', home: 'M4 11l8-7 8 7M6 10v10h12V10',
  grid: 'M4 4h7v7H4ZM13 4h7v7h-7ZM4 13h7v7H4ZM13 13h7v7h-7Z', one: 'M4 5h16v14H4Z', more: 'M6 12h.01M12 12h.01M18 12h.01', left: 'M15 5l-7 7 7 7', right: 'M9 5l7 7-7 7', plus: 'M12 6v12M6 12h12', minus: 'M6 12h12', flag: 'M6 21V4h11l-2.5 4L17 12H6',
  cooler: 'M12 3v18M4 7.5l16 9M20 7.5l-16 9', warmer: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6 19 19M5 19l1.4-1.4M17.6 6.4 19 5', fan: 'M12 12c-1-4 0-8 3-8s3 5-3 8c4-1 8 0 8 3s-5 3-8-3c1 4 0 8-3 8s-3-5 3-8c-4 1-8 0-8-3s5-3 8 3', dot: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z' };
const icon = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[n] || ICON.dot}"/></svg>`;
const FACE = { blackhole: 'Black Hole', plasma: 'Plasma', sun: 'Living Sun', moon: 'Moon', zodiac: 'Night Sky', eye: 'The Eye', nebula: 'Nebula', earth: 'Earth', world: 'Globe', hub: 'Home Hub', sphere: 'Showreel' };
const SPRITE = ['blackhole', 'plasma', 'sun', 'moon', 'zodiac', 'eye', 'nebula', 'earth', 'world', 'hub'];
const SWATCH = ['#ff3b30', '#ff9a3c', '#ffd60a', '#34e27a', '#3f7bff', '#9b5cff', '#ff5cc8'];
const title = s => s[0].toUpperCase() + s.slice(1);
const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };

let H = null, tab = store.get('spark-home-tab') || '', arranging = false, panes = null, S = null, found = null, searching = '', keys = 1, white = {};
const held = new Set();                                      // sliders under a finger: news from the server must not move them

// ---- talking to the server ----
async function ask(path, body) {
  const r = await fetch('api/' + path, body ? { method: 'POST', headers: { 'X-Spark': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
}
const readable = e => e instanceof TypeError ? "Can't reach Spark Home on your computer" : e.message;
let hush;
function toast(t) { const el = $('#toast'); el.textContent = title(t); el.classList.add('on'); clearTimeout(hush); hush = setTimeout(() => el.classList.remove('on'), 4000); }
const line = {};                                             // one command at a time per control; while it runs only the newest value waits
async function tell(id, what, value) {
  const key = id + what, d = dev(id);
  if (d) { guess(d, what, value); draw(); }
  if (line[key]) { line[key].next = [value]; return; }
  line[key] = {};
  try {
    for (let v = [value]; v; v = line[key].next) {
      line[key].next = null;
      const r = await ask('command', { id, do: what, value: v[0] });
      if (!line[key].next && dev(id)) dev(id).state = r.state;
    }
  } catch (e) { toast(`${d ? d.name + ': ' : ''}${readable(e)}`); try { H = await ask('home'); } catch { } }
  delete line[key];
  draw();
}
function guess(d, what, v) {                                 // show it at once; the server's answer replaces this
  const s = d.state;
  if (what === 'power') s.on = v; else if (what === 'press') s.last = v; else if (what === 'sleep') s.asleep = v; else if (what === 'look') Object.assign(s, v); else if (what === 'gimbal') { if (v === 'home' && s.home) [s.pan, s.tilt, s.zoom] = s.home; } else s[what] = v;
  if (['brightness', 'kelvin', 'color'].includes(what)) s.on = true;
  if (what === 'color') { s.rgb = v; s.kelvin = null; } if (what === 'kelvin') s.rgb = null;
}
const lost = is => { $('#lost').hidden = !is; document.body.classList.toggle('lost', is); };
function listen() {
  const es = new EventSource('api/events');
  es.onmessage = e => { const n = JSON.parse(e.data); lost(false); if (!Object.keys(line).length) H = n; else H = { ...n, devices: n.devices.map(d => Object.keys(line).some(k => k.startsWith(d.id)) ? dev(d.id) || d : d) }; draw(); };
  es.onerror = () => { lost(true); if (es.readyState === 2) setTimeout(listen, 3000); };
}
const dev = id => H && H.devices.find(d => d.id === id);

// ---- drawing: build the page as text, then change only what differs, so focus, sliders and pictures stay put ----
function morph(a, b) {
  if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName || a.dataset?.k !== b.dataset?.k) { a.replaceWith(b); return; }
  if (a.nodeType !== 1) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  if (held.has(a.dataset.s)) return;
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name) && !(name === 'src' && a.dataset.cam) && !(name === 'open' && a.nodeName === 'DETAILS')) a.removeAttribute(name);
  for (const { name, value } of b.attributes) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  if (a.nodeName === 'INPUT') { if (a.type === 'range') { a.value = b.getAttribute('value'); } return; }
  const x = [...a.childNodes], y = [...b.childNodes];
  y.forEach((n, i) => x[i] ? morph(x[i], n) : a.append(n));
  x.slice(y.length).forEach(n => n.remove());
}
function put(el, html) { const t = el.cloneNode(false); t.innerHTML = html; morph(el, t); }

function warmth(k) {
  const p = [[2500, 255, 176, 98], [3500, 255, 214, 165], [4500, 255, 241, 224], [6500, 214, 230, 255]];
  let i = 1; while (i < 3 && k > p[i][0]) i++;
  const [a, b] = [p[i - 1], p[i]], t = Math.min(1, Math.max(0, (k - a[0]) / (b[0] - a[0])));
  return '#' + [1, 2, 3].map(n => Math.round(a[n] + (b[n] - a[n]) * t).toString(16).padStart(2, '0')).join('');
}
const glow = s => s.rgb || (s.kelvin ? warmth(s.kelvin) : '#ffd9a8');
function hue(hex) {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255), m = Math.max(r, g, b), d = m - Math.min(r, g, b);
  return d ? Math.round(60 * (m === r ? ((g - b) / d + 6) % 6 : m === g ? (b - r) / d + 2 : (r - g) / d + 4)) : 0;
}
function fromHue(h) { const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (1 - Math.max(0, Math.min(k, 4 - k, 1)))).toString(16).padStart(2, '0'); }; return '#' + f(5) + f(3) + f(1); }
const span = m => m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
const toneName = k => k < 3000 ? 'Warm white' : k < 4200 ? 'Soft white' : k < 5500 ? 'Bright white' : 'Daylight';

function says(d) {
  const s = d.state;
  if (!s.online) return s.error ? title(s.error) : 'Connecting';
  switch (d.kind) {
    case 'light': return !s.on ? 'Off' : [s.brightness ? s.brightness + '%' : 'On', s.rgb ? 'Color' : s.kelvin ? toneName(s.kelvin) : ''].filter(Boolean).join(' · ');
    case 'plug': return (s.on ? 'On' : 'Off') + (s.on && s.watts != null ? ` · ${s.watts} W` : '');
    case 'climate': return s.temp == null ? title(s.mode || 'On') : `${Math.round(s.temp)}° now · ${title(s.mode || 'on')}`;
    case 'remote': return s.last ? `Sent ${s.last}` : 'One-way remote';
    case 'orb': return s.dim ? 'Dimmed' : s.face ? FACE[s.face] || title(s.face) : 'Choose a face';
    case 'printer': return s.percent != null ? `${s.percent}% · ${span(s.minutes || 0)} left` : s.stage || 'Ready';
    default: return s.asleep ? 'Asleep' : 'Live';
  }
}
const toggle = d => `<button class="toggle" role="switch" aria-checked="${!!d.state.on}" aria-label="${esc(d.name)}" data-do="power" data-id="${d.id}"></button>`;
const bub = d => d.kind === 'orb' ? `<span class="mini">${face(d.state.face)}</span>` : `<span class="bub">${icon(d.kind)}</span>`;
const head = (d, right = '') => `<div class="head">${bub(d)}<div class="grow"><h3 class="ell">${esc(d.name)}</h3><p class="${d.state.online ? 'ell' : 'why'}">${esc(says(d))}</p></div>${right}</div>`;
const range = (d, what, v, lo, hi, cls, label, shown) => `<label class="sl"><span>${label}<b class="num">${shown}</b></span><input type="range" class="${cls}" min="${lo}" max="${hi}" value="${v}" style="--p:${(v - lo) / (hi - lo)}" data-s="${d.id}-${what}" data-slide="${what}" data-id="${d.id}" aria-label="${esc(d.name)} ${label.toLowerCase()}"></label>`;
const face = f => SPRITE.includes(f) ? `<i class="face pic" style="--x:${SPRITE.indexOf(f) % 5 * 25}%;--y:${SPRITE.indexOf(f) > 4 ? 100 : 0}%"></i>` : '<i class="face"></i>';
// a camera whose picture is the whole scene: the page shows the part it looks at. pan and tilt count from the middle, 100 is the edge
const scale = d => (d.can.ptz.window || 1) * (d.state.zoom || 1);
const aim = d => d.can.ptz?.window ? ` style="transform:translate(${(-d.state.pan * scale(d) / 2).toFixed(2)}%,${(-d.state.tilt * scale(d) / 2).toFixed(2)}%) scale(${scale(d).toFixed(3)})"` : '';
const view = d => { const s = d.state, bad = d.kind === 'camera' && !s.online && s.error, live = s.online && !s.asleep;
  return `<img data-cam="${d.id}" alt="${esc(d.name)}"${s.asleep ? ' hidden' : ''}${aim(d)}>${bad || s.asleep ? `<em class="${s.asleep ? 'zz' : ''}">${s.asleep ? icon('dim') + 'Asleep' : esc(title(s.error))}</em>` : ''}<span class="cap"><i class="dot ${live ? 'live' : ''}"></i><b class="ell">${esc(d.name)}</b></span>${live && s.rec ? '<span class="rec"><i></i>REC</span>' : ''}`; };
const cam = d => `<button class="cam" data-big="${d.id}" data-k="cam-${d.id}" aria-label="${esc(d.name)}, larger">${view(d)}</button>`;

const CARD = {
  light(d) {
    const s = d.state, c = d.can, both = c.kelvin && c.color, w = white[d.id] ?? !s.rgb;
    return head(d, toggle(d)) + (c.brightness ? range(d, 'brightness', s.brightness || 1, ...c.brightness, '', 'Brightness', (s.brightness || 0) + '%') : '') + '<div class="more" style="display:grid;gap:14px">' +
      (both ? `<div class="seg"><button data-white="1" data-id="${d.id}" aria-pressed="${w}">White</button><button data-white="" data-id="${d.id}" aria-pressed="${!w}">Color</button></div>` : '') +
      (c.kelvin && (w || !both) ? range(d, 'kelvin', s.kelvin || c.kelvin[0], ...c.kelvin, 'warm', 'Warm to cool', s.kelvin ? s.kelvin + ' K' : '') : '') +
      (c.color && (!w || !both) ? range(d, 'hue', s.rgb ? hue(s.rgb) : 0, 0, 359, 'hue', 'Color', '') + `<div class="sw">${SWATCH.map(x => `<button style="--s:${x}" data-do="color" data-v="${x}" data-id="${d.id}" aria-label="${x}" aria-pressed="${s.rgb === x}"></button>`).join('')}</div>` : '') + '</div>';
  },
  plug: d => head(d, toggle(d)),
  climate(d) {
    const s = d.state, [lo, hi] = d.can.target || [50, 90], t = s.target ?? lo, off = s.mode === 'off', R = 84, L = 2 * Math.PI * R * .75, at = v => Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
    const arc = (len, color, w) => `<circle cx="100" cy="100" r="${R}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-dasharray="${len} 999" transform="rotate(135 100 100)"/>`;
    const a = (135 + 270 * at(s.temp ?? t)) * Math.PI / 180, tone = s.mode === 'cool' ? '#5cc8ff' : s.mode === 'heat' ? '#ff9a4a' : '#7dffc0';
    return head(d) + `<div class="dial"><svg viewBox="0 0 200 172">${arc(L, 'rgba(205,238,255,.1)', 11)}${off ? '' : arc(Math.max(1, L * at(t)), tone, 11)}<circle cx="${100 + R * Math.cos(a)}" cy="${100 + R * Math.sin(a)}" r="4" fill="#fff"/></svg><div><b class="num">${off ? 'Off' : t + '°'}</b><small>${s.temp == null ? '' : `${s.temp.toFixed(1)}°F inside`}</small></div></div>
      <div class="knobs"><button class="round" data-step="-1" data-id="${d.id}" aria-label="Cooler" ${t <= lo ? 'disabled' : ''}>−</button><button class="round" data-step="1" data-id="${d.id}" aria-label="Warmer" ${t >= hi ? 'disabled' : ''}>+</button></div>` +
      (d.can.modes ? `<div class="seg">${d.can.modes.map(m => `<button data-do="mode" data-v="${esc(m)}" data-id="${d.id}" aria-pressed="${s.mode === m}">${esc(title(m))}</button>`).join('')}</div>` : '');
  },
  remote: d => head(d) + `<div class="keys">${d.can.buttons.map(b => `<button data-do="press" data-v="${esc(b)}" data-id="${d.id}">${icon(b.toLowerCase())}${esc(b)}</button>`).join('')}</div>`,
  orb: d => head(d, `<button class="round ${d.state.dim ? 'primary' : ''}" data-do="dim" data-id="${d.id}" aria-pressed="${!!d.state.dim}" aria-label="Dim ${esc(d.name)}">${icon('dim')}</button>`) + `<div class="ball ${d.state.dim ? 'dim' : ''}">${face(d.state.face)}</div>
    <div class="faces" data-k="faces">${d.can.faces.map(f => `<button data-do="face" data-v="${esc(f)}" data-id="${d.id}" aria-pressed="${d.state.face === f}">${face(f)}${esc(FACE[f] || title(f))}</button>`).join('')}</div>`,
  printer(d) {
    const s = d.state;
    return head(d) + cam(d) + (s.percent == null ? '' : `<div class="more" style="display:grid;gap:9px"><div class="pct"><b class="num">${esc(s.percent)}%</b><span class="ell">${esc(s.job)}</span></div><div class="track"><i style="width:${+s.percent || 0}%"></i></div></div>`) +
      `<div class="facts more">${[s.layer != null && s.layers ? `Layer ${s.layer} of ${s.layers}` : '', s.nozzle != null ? `Nozzle ${s.nozzle}°F` : '', s.bed != null ? `Bed ${s.bed}°F` : ''].filter(Boolean).map(x => `<span>${esc(x)}</span>`).join('')}</div>`;
  },
  camera: d => cam(d),
};
const body = d => (CARD[d.kind] || head)(d);
const cls = d => `${d.kind} ${d.state.on ? 'on' : ''} ${d.state.online ? '' : 'off-line'}`;
const look = d => d.kind === 'light' ? `--c:${glow(d.state)};` : '';
const row = d => `<div class="line ${d.state.on ? 'on' : ''} ${d.state.online ? '' : 'off-line'}" style="${look(d)}">${bub(d)}<div class="grow"><b class="ell">${esc(d.name)}</b><small class="ell">${esc(says(d))}</small></div>${d.can.power ? toggle(d) : ''}</div>`;

const switches = () => H.devices.filter(d => d.can.power);
const PANE = {
  device: p => { const d = dev(p.ref); return d ? [d.name, `<div class="in ${cls(d)}" style="${look(d)}">${body(d)}</div>`] : ['Removed device', '<div class="in"><p class="dim">This device was removed from your home.</p></div>']; },
  room: p => [p.ref, `<div class="in"><h2>${esc(p.ref)}</h2><div class="lines">${H.devices.filter(d => d.room === p.ref && d.kind !== 'camera').map(row).join('') || '<p class="dim">Nothing in this room.</p>'}</div></div>`],
  lights: () => { const l = switches(), n = l.filter(d => d.state.on).length; return ['Lights and plugs', `<div class="in"><div class="row"><h2 class="grow">${n ? n + ' on' : 'All off'}</h2><button data-off ${n ? '' : 'disabled'}>All off</button></div><div class="lines">${l.map(row).join('')}</div></div>`]; },
  cameras: () => ['Cameras', `<div class="in"><div class="cams">${H.devices.filter(d => d.kind === 'camera').map(cam).join('') || '<p class="dim">No cameras yet.</p>'}</div></div>`],
  clock: () => { const [t, ap] = new Date().toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).split(/\s/); return ['Clock', `<div class="in clock"><b class="num">${t}<small>${ap}</small></b><p class="dim">${new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })}</p></div>`]; },
};
const now = () => panes || H.panes;

function dashboard() {
  const list = now().map(p => {
    const [name, html] = PANE[p.type](p);
    return `<section class="pane glass" data-k="${p.id}" data-pane="${p.id}" data-name="${esc(name)}" style="--w:${p.w};--h:${p.h}" ${arranging ? `tabindex="0" aria-label="${esc(name)}, ${p.w} wide, ${p.h} high"` : ''}>${html}${arranging ? `<button class="tool x round" data-drop="${p.id}" aria-label="Take ${esc(name)} off">${icon('x')}</button><button class="tool size" data-size="${p.id}" aria-label="Resize ${esc(name)}" tabindex="-1"></button><span class="dims num">${p.w} × ${p.h}</span>` : ''}</section>`;
  }).join('');
  return (arranging ? `<div class="bar glass" data-k="bar"><p class="grow dim">Drag a pane to move it, drag its corner to resize it.<span class="hot"> Keys: arrows move, Shift + arrows resize, Delete takes it off.</span></p><button data-more>Add a pane</button><button data-start>Start over</button><button class="primary" data-done>Done</button></div>` : '') +
    (list ? `<div class="wall ${arranging ? 'arranging' : ''}" data-k="wall">${list}</div>` : '<section class="glass bar" data-k="none"><p class="grow">Nothing on the dashboard. Press Arrange to add a pane.</p></section>');
}
// ---- Home: every room on one page, a small tile per device ----
const more = d => `<button class="open" data-open="${d.id}" aria-label="${esc(d.name)}, more">`;
const TILE = {
  climate: d => { const s = d.state, [lo, hi] = d.can.target || [50, 90], t = s.target ?? lo; return `<div class="big"><b class="num">${s.mode === 'off' ? 'Off' : t + '°'}</b><span class="step"><button class="round" data-step="-1" data-id="${d.id}" aria-label="Cooler" ${t <= lo ? 'disabled' : ''}>${icon('minus')}</button><button class="round" data-step="1" data-id="${d.id}" aria-label="Warmer" ${t >= hi ? 'disabled' : ''}>${icon('plus')}</button></span></div>`; },
  remote: d => `<div class="quick">${d.can.buttons.slice(0, 5).map(b => `<button class="round" data-do="press" data-v="${esc(b)}" data-id="${d.id}" aria-label="${esc(d.name)} ${esc(b)}">${ICON[b.toLowerCase()] ? icon(b.toLowerCase()) : esc(b.slice(0, 2))}</button>`).join('')}</div>`,
  printer: d => d.state.percent == null ? '' : `<div class="track"><i style="width:${+d.state.percent || 0}%"></i></div>`,
  light: d => d.can.brightness ? `<input type="range" min="${d.can.brightness[0]}" max="${d.can.brightness[1]}" value="${d.state.brightness || 1}" style="--p:${((d.state.brightness || 1) - d.can.brightness[0]) / (d.can.brightness[1] - d.can.brightness[0])}" data-s="${d.id}-brightness" data-slide="brightness" data-id="${d.id}" aria-label="${esc(d.name)} brightness">` : '',
};
const tile = d => `<article class="ht glass ${cls(d)}" data-k="h-${d.id}" style="${look(d)}"><div class="t">${bub(d)}${d.can.power ? toggle(d) : ''}</div>${more(d)}<b class="ell">${esc(d.name)}</b><small class="${d.state.online ? 'ell' : 'why'}">${esc(says(d))}</small></button>${(TILE[d.kind] || (() => ''))(d)}</article>`;
function homePage() {
  const all = switches(), n = all.filter(d => d.state.on).length;
  return `<div class="page" data-k="home"><div class="bar glass" data-k="sumbar"><h2 class="grow">${n ? `${n} of ${all.length} on` : all.length ? 'Everything is off' : 'Home'}</h2>${all.length ? `<button data-off ${n ? '' : 'disabled'}>All off</button>` : ''}</div><div class="rooms">
    ${H.rooms.map(r => [r, H.devices.filter(d => d.room === r && d.kind !== 'camera')]).filter(x => x[1].length).map(([r, l]) => `<section data-k="hr-${esc(r)}"><h2 class="h">${esc(r)}</h2><div class="tiles">${l.map(tile).join('')}</div></section>`).join('')}</div></div>`;
}

// ---- Cams and Orbs ----
let wide = store.get('spark-home-cams') === 'one';
const cameras = () => H.devices.filter(d => d.kind === 'camera'), orbs = () => H.devices.filter(d => d.kind === 'orb');
function camsPage() {
  const l = cameras(), up = l.filter(d => d.state.online && !d.state.asleep).length;
  return `<div class="page" data-k="cams"><div class="bar glass"><h2 class="grow">${up === l.length ? 'All' : up + ' of ' + l.length} live</h2><div class="seg" role="group" aria-label="Size"><button data-wide="" aria-pressed="${!wide}" aria-label="Small pictures">${icon('grid')}</button><button data-wide="1" aria-pressed="${wide}" aria-label="Large pictures">${icon('one')}</button></div></div>
    <div class="camgrid ${wide ? 'one' : ''}">${l.map(cam).join('')}</div></div>`;
}
const orbView = d => { const f = d.can.faces, at = Math.max(0, f.indexOf(d.state.face)), to = n => f[(at + n + f.length) % f.length], s = d.state;
  return `<section class="orbview" data-k="o-${d.id}"><h2>${esc(d.name)}</h2><p class="${s.online ? 'dim' : 'why'}">${esc(d.room)}${s.online ? '' : ' · ' + esc(says(d))}</p>
    <div class="orbrow"><button class="bare" data-do="face" data-v="${esc(to(-1))}" data-id="${d.id}" aria-label="Previous face">${icon('left')}</button>
      <div class="glassorb ${s.dim ? 'dim' : ''}" data-face="${esc(s.face || '')}">${face(s.face)}${s.face === 'hub' && !s.dim ? '' : `<span>${esc(s.dim ? 'Dimmed' : s.face ? FACE[s.face] || title(s.face) : 'Choose a face')}</span>`}</div>
      <button class="bare" data-do="face" data-v="${esc(to(1))}" data-id="${d.id}" aria-label="Next face">${icon('right')}</button></div>
    <button class="${s.dim ? 'primary' : ''}" data-do="dim" data-id="${d.id}" aria-pressed="${!!s.dim}">${icon('dim')}${s.dim ? 'Wake' : 'Dim'}</button>
    <div class="faces wrap">${f.map(x => `<button data-do="face" data-v="${esc(x)}" data-id="${d.id}" aria-pressed="${s.face === x}">${face(x)}${esc(FACE[x] || title(x))}</button>`).join('')}</div></section>`; };
const VIEWS = [['', 'Lab Dash', 'grid', () => true, dashboard], ['*home', 'Home', 'home', () => H.devices.some(d => d.kind !== 'camera'), homePage], ['*cams', 'Cams', 'camera', () => cameras().length, camsPage],
  ['*orbs', 'Orbs', 'orb', () => orbs().length, () => `<div class="orbs" data-k="orbs">${orbs().map(orbView).join('')}</div>`]];
const room = r => `<div class="room" data-k="room-${esc(r)}">${H.devices.filter(d => d.room === r).map(d => `<article class="glass ${cls(d)}" data-k="${d.id}" style="${look(d)}">${body(d)}</article>`).join('')}</div>`;

function draw() {
  if (!H) return;
  const on = switches().filter(d => d.state.on).length, down = H.devices.filter(d => !d.state.online && d.state.error).length;
  if (!H.devices.length && tab !== '*setup' && !arranging) { tab = '*setup'; openSetup(); }
  if (tab && tab !== '*setup' && !H.rooms.includes(tab) && !VIEWS.some(v => v[0] === tab && v[3]())) tab = '';
  $('#home').textContent = H.home; document.title = H.home; $('#demo').hidden = !H.demo;
  $('#sum').textContent = !H.devices.length ? 'No devices yet' : `${on ? on + ' on' : 'Everything is off'}${down ? ` · ${down} not answering` : ''}`;
  $('#tabs').hidden = $('#roomtabs').hidden = !H.devices.length;
  put($('#tabs'), VIEWS.filter(v => v[3]()).map(([t, name, ic]) => `<button role="tab" data-tab="${t}" aria-selected="${tab === t}">${icon(ic)}${name}</button>`).join(''));
  put($('#roomtabs'), H.rooms.map(r => `<button data-tab="${esc(r)}" aria-pressed="${tab === r}">${esc(r)}</button>`).join(''));
  $('#arrange').hidden = tab !== '' || arranging; $('#setup').innerHTML ||= icon('gear'); $('#setup').classList.toggle('primary', tab === '*setup');
  put($('#rooms'), H.rooms.map(r => `<option value="${esc(r)}"></option>`).join(''));
  if (drag) return;                                          // the pane under the finger stays where it is
  const page = VIEWS.find(v => v[0] === tab);
  put($('#main'), page ? page[4]() : tab === '*setup' ? setupPage() : room(tab));
  sheet();
  pictures();
}
function go(t) { tab = t; arranging = false; panes = null; if (t !== '*setup') store.set('spark-home-tab', t); $('#main').replaceChildren(); draw(); scrollTo(0, 0); }

// ---- camera pictures: a new one about every second, only for what can be seen ----
const shots = {};
async function pictures() {
  for (const id of new Set([...document.querySelectorAll('img[data-cam]')].map(x => x.dataset.cam))) {
    const all = [...document.querySelectorAll(`img[data-cam="${CSS.escape(id)}"]`)], shot = shots[id] ||= { at: 0 };
    if (dev(id)?.state.asleep) { shot.url = null; all.forEach(x => x.removeAttribute('src')); continue; }
    if (shot.url) all.forEach(x => { if (x.getAttribute('src') !== shot.url) x.src = shot.url; });
    if (shot.busy || document.hidden || Date.now() - shot.at < 950 || !all.some(x => { const b = x.getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; })) continue;
    shot.busy = true;
    fetch('api/picture?id=' + encodeURIComponent(id)).then(async r => {
      if (!r.ok) return;
      const old = shot.url; shot.url = URL.createObjectURL(await r.blob());
      document.querySelectorAll(`img[data-cam="${CSS.escape(id)}"]`).forEach(x => x.src = shot.url);
      if (old) setTimeout(() => URL.revokeObjectURL(old), 2000);
    }).catch(() => { }).finally(() => { shot.at = Date.now(); shot.busy = false; });
  }
}
setInterval(pictures, 500);
setInterval(() => { if (tab === '') draw(); }, 5000);          // the clock

// ---- setup ----
async function openSetup() { try { S = await ask('setup'); } catch (e) { toast(readable(e)); } draw(); }
function setupPage() {
  if (!S) return '<p class="dim">One moment</p>';
  const a = S.adapters, kasa = a.lan_kasa, busy = n => searching === n ? '<i class="spin"></i>Searching' : n === 'local_http' ? 'Look there' : 'Search my network';
  const hello = H.devices.length ? '' : `<section class="glass" data-k="hello"><h2>Welcome. Let's find your devices.</h2><p class="dim">Nothing leaves your home: the search only asks devices on your own network. To look around first, start it with <code>python3 -m spark_home --demo</code></p></section>`;
  const demo = a.demo ? `<section class="glass" data-k="demo"><h2>1. Find devices</h2><p class="dim">In the demo this finds two made-up devices. With your own home it searches your network.</p><div><button class="primary" data-find="demo" ${searching ? 'disabled' : ''}>${searching ? busy('demo') : 'Search'}</button></div></section>` : '';
  const real = a.demo ? '' : `<section class="glass" data-k="kasa"><h2>Tapo and Kasa lights and plugs</h2>${kasa.missing ? `<p>This needs one free package. Stop Spark Home, run this, and start it again:</p><p><code>${esc(kasa.missing)}</code></p>` :
    `<div><button class="primary" data-find="lan_kasa" ${searching ? 'disabled' : ''}>${busy('lan_kasa')}</button></div>
      <details><summary>${S.kasa_sign_in ? 'A sign-in is saved. Change it' : 'Newer devices need the sign-in from their phone app'}</summary><form data-form="sign" style="margin-top:12px"><label>Email<input name="username" autocomplete="off" required></label><label>Password<input name="password" type="password" autocomplete="off" required></label><button>Save</button></form>
      <p class="dim" style="margin-top:10px">Kept in the settings file on the computer that runs Spark Home, and used only with devices on your network.${['localhost', '127.0.0.1'].includes(location.hostname) ? '' : ' You are on another device right now, so it crosses your home network unencrypted. Safer: type it on that computer.'}</p></details>`}</section>
    <section class="glass" data-k="http"><h2>Cameras, 3D printer, Glass Orb</h2><p class="dim">Type the address of the computer that runs Frigate, Spark Printer or your orb server.</p><form data-form="look"><label>Address<input name="address" placeholder="192.168.1.50" autocapitalize="off" autocomplete="off" required></label><button class="primary" ${searching ? 'disabled' : ''}>${busy('local_http')}</button></form>
      <details><summary>A camera with its own picture address</summary><form data-form="camera" style="margin-top:12px"><label>Name<input name="name" required></label><label>Room<input name="room" list="rooms" required></label><label style="flex-basis:100%">Still-picture address<input name="url" placeholder="http://192.168.1.50/snapshot.jpg" autocapitalize="off" autocomplete="off" required></label><button>Add camera</button></form></details></section>
    <section class="glass" data-k="button"><h2>A remote</h2><p class="dim">For infrared blasters and your own scripts: each button opens an address on your network.</p><form data-form="button"><label>Remote<input name="name" placeholder="TV" required></label><label>Room<input name="room" list="rooms" required></label>${Array.from({ length: keys }, (_, i) => `<label data-k="l${i}">Button<input name="label" placeholder="${i ? 'Mute' : 'Power'}" required></label><label data-k="u${i}" style="flex-basis:60%">Address<input name="url" placeholder="http://192.168.1.50:8080/tv/${i ? 'mute' : 'power'}" autocapitalize="off" autocomplete="off" required></label>`).join('')}<button type="button" data-key-more>Another button</button><button class="primary">Add remote</button></form></section>`;
  const fresh = found && found.filter(f => !f.added);
  const list = !found ? '' : `<section class="glass" data-k="found"><h2>${a.demo ? '2. ' : ''}Name them and pick a room</h2>${found.length ? '' : '<p>Nothing answered. Is it switched on, and on the same network as this computer?</p>'}
    ${found.map((f, i) => `<div class="found" data-k="f${i}-${esc(f.where)}"><div class="line"><input type="checkbox" class="check" data-pick="${i}" aria-label="Add ${esc(f.name)}" ${f.added || f.note ? '' : 'checked'} ${f.added || !f.adapter ? 'disabled' : ''}><span class="bub">${icon(f.kind)}</span><div class="grow"><b>${esc(f.name)}</b><small>${esc(f.added ? 'Already in your home' : f.where)}</small></div></div>${f.note ? `<p class="why">${esc(title(f.note))}</p>` : ''}
      ${f.added || !f.adapter ? '' : `<div class="form"><label>Name<input data-name="${i}" value="${esc(f.name)}"></label><label>Room<input data-room="${i}" list="rooms" value="${esc(f.room || '')}" placeholder="Living Room"></label>${f.type === 'printer' || f.asks === 'key' ? `<label>Key${f.type === 'printer' ? ', if it has one' : ' (push_key in hub.json)'}<input data-key="${i}" autocomplete="off"></label>` : ''}</div>`}</div>`).join('')}
    ${fresh.some(f => f.adapter) ? `<div><button class="primary" data-add>Add to my home</button></div>` : ''}</section>`;
  const mine = H.devices.length ? `<section class="glass" data-k="mine"><h2>Your devices</h2><div class="lines">${H.devices.map(d => `<div class="line ${d.state.on ? 'on' : ''}" data-k="m-${d.id}" style="${look(d)}"><span class="bub">${icon(d.kind)}</span><div class="grow"><b class="ell">${esc(d.name)}</b><small class="${d.state.error ? 'why' : ''}">${esc(d.room)}${d.state.error ? ' · ' + esc(title(d.state.error)) : ''}</small></div><button data-edit="${d.id}">Edit</button></div>`).join('')}</div></section>` : '';
  return `<div class="setup" data-k="setup">${hello}${demo}${real}${list}${mine}<p class="dim">Settings file: <code>${esc(S.file)}</code>${S.saved ? '' : ' (written when you add the first device)'}</p></div>`;
}
async function find(adapter, address) {
  searching = adapter; found = null; draw();
  try { found = (await ask('setup/find', { adapter, address })).found; } catch (e) { toast(readable(e)); }
  searching = ''; draw();
  $('[data-k=found]')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
async function save(path, body, done) {
  try { S = await ask('setup/' + path, body); if (done) toast(done); H = await ask('home'); draw(); return true; } catch (e) { toast(readable(e)); return false; }
}

// ---- a small window ----
const box = $('#box');
function show(html, big) { box.className = 'glass float ' + (big ? 'big' : ''); box.innerHTML = html; box.showModal(); pictures(); }
// a device in the small window stays live: draw() fills it again with every news
const sheet = () => { const el = box.open && $('[data-live]', box), d = el && dev(el.dataset.live); if (d) put(el, el.dataset.type === 'cam' ? viewer(d) : body(d)); };
const openSheet = (d, type) => show(`<div class="row" style="margin-bottom:12px"><h2 class="grow">${esc(type ? d.name : d.room)}</h2>${closer}</div><div class="sheet ${type ? '' : cls(d)}" data-live="${d.id}" data-type="${type || ''}" style="${look(d)}">${type ? viewer(d) : body(d)}</div>`, type);
function viewer(d) {
  const p = d.can.ptz, s = d.state, off = s.asleep ? 'disabled' : '';
  return `<div class="cam ${p ? 'ptz' : ''}" ${p ? `data-stage="${d.id}" tabindex="0" role="group" aria-label="${esc(d.name)}. Drag to look around, pinch to zoom. Keys: arrows, plus, minus, Home"` : ''}>${view(d)}</div>` + (!p ? '' : `<div class="gimbal"><button data-do="gimbal" data-v="home" data-id="${d.id}" ${off}>${icon('home')}Home</button><button data-do="gimbal" data-v="set home" data-id="${d.id}" ${off}>${icon('flag')}Set Home</button>
    <span class="zoom"><button class="round" data-zoom="-1" data-id="${d.id}" aria-label="Zoom out" ${off || (s.zoom <= p.zoom[0] ? 'disabled' : '')}>${icon('minus')}</button><b class="num">${(+s.zoom || 1).toFixed(1)}×</b><button class="round" data-zoom="1" data-id="${d.id}" aria-label="Zoom in" ${off || (s.zoom >= p.zoom[1] ? 'disabled' : '')}>${icon('plus')}</button></span>
    <button class="${s.asleep ? 'primary' : ''}" data-sleep="${d.id}" aria-pressed="${!!s.asleep}">${icon('dim')}${s.asleep ? 'Wake' : 'Sleep'}</button></div><p class="dim hint">${s.asleep ? 'Asleep: no picture is taken.' : 'Drag to look around. Pinch or scroll to zoom.'}</p>`);
}
function turn(d, pan, tilt, zoom) {
  if (d.state.asleep) return;
  const [lo, hi] = d.can.ptz.zoom, keep = (v, m) => Math.round(Math.max(-m, Math.min(m, v)) * 100) / 100;
  zoom = Math.round(Math.max(lo, Math.min(hi, zoom)) * 100) / 100;
  const reach = d.can.ptz.window ? 100 * (1 - 1 / d.can.ptz.window / zoom) : 100;
  tell(d.id, 'look', { pan: keep(pan, reach), tilt: keep(tilt, reach), zoom });
}
// one finger or the mouse turns the camera, two fingers zoom
const touch = new Map();
let grip = null;
function hold() { const p = [...touch.values()], d = grip && dev(grip.id); if (!d) return; const [a, b] = p; grip = { ...grip, x: b ? (a.x + b.x) / 2 : a?.x, y: b ? (a.y + b.y) / 2 : a?.y, far: b && Math.hypot(a.x - b.x, a.y - b.y), pan: d.state.pan, tilt: d.state.tilt, zoom: d.state.zoom }; }
box.addEventListener('pointerdown', e => { const el = e.target.closest('[data-stage]'); if (!el || e.button) return; e.preventDefault(); el.focus({ preventScroll: true }); el.setPointerCapture(e.pointerId); touch.set(e.pointerId, { x: e.clientX, y: e.clientY }); grip = { id: el.dataset.stage, el }; el.classList.add('held'); hold(); });
box.addEventListener('pointermove', e => {
  if (!touch.has(e.pointerId) || !grip) return;
  touch.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const d = dev(grip.id), [a, b] = [...touch.values()], r = grip.el.getBoundingClientRect(), x = b ? (a.x + b.x) / 2 : a.x, y = b ? (a.y + b.y) / 2 : a.y;
  const zoom = b && grip.far ? grip.zoom * Math.hypot(a.x - b.x, a.y - b.y) / grip.far : grip.zoom, s = (d.can.ptz.window || 1) * Math.min(d.can.ptz.zoom[1], Math.max(d.can.ptz.zoom[0], zoom));
  turn(d, grip.pan - (x - grip.x) / r.width / s * 200, grip.tilt - (y - grip.y) / r.height / s * 200, zoom);
});
const letGo = e => { if (!touch.delete(e.pointerId)) return; if (touch.size) return hold(); grip?.el.classList.remove('held'); grip = null; };
box.addEventListener('pointerup', letGo); box.addEventListener('pointercancel', letGo);
box.addEventListener('close', () => { touch.clear(); grip = null; });
box.addEventListener('wheel', e => { const el = e.target.closest('[data-stage]'), d = el && dev(el.dataset.stage); if (!d) return; e.preventDefault(); turn(d, d.state.pan, d.state.tilt, d.state.zoom * Math.exp(-e.deltaY / 400)); }, { passive: false });
box.addEventListener('keydown', e => {
  const d = e.target.matches('[data-stage]') && dev(e.target.dataset.stage); if (!d) return;
  const go = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key], z = { '+': 1.25, '=': 1.25, '-': .8 }[e.key], s = d.state;
  if (go) turn(d, s.pan + go[0] * 8, s.tilt + go[1] * 8, s.zoom); else if (z) turn(d, s.pan, s.tilt, s.zoom * z); else if (e.key === 'Home' && !s.asleep) tell(d.id, 'gimbal', 'home'); else return;
  e.preventDefault();
});
box.addEventListener('click', e => { if (e.target === box) box.close(); });
const closer = `<button class="round" data-close aria-label="Close">${icon('x')}</button>`;
function morePanes() {
  const has = (t, r = '') => now().some(p => p.type === t && p.ref === r), opt = (t, r, name, ic) => has(t, r) ? '' : `<button data-new="${t}" data-ref="${esc(r)}">${icon(ic)}${esc(name)}</button>`;
  const list = opt('clock', '', 'Clock', 'dot') + opt('lights', '', 'Lights and plugs', 'light') + opt('cameras', '', 'All cameras', 'camera') + H.rooms.map(r => opt('room', r, r + ' (whole room)', 'home')).join('') + H.devices.map(d => opt('device', d.id, d.name, d.kind)).join('');
  show(`<div class="row" style="margin-bottom:14px"><h2 class="grow">Add a pane</h2>${closer}</div><div class="lines">${list || '<p class="dim">Everything is on the dashboard already.</p>'}</div>`);
}

// ---- arranging ----
let drag = null, last = 0;
const copy = () => now().map(p => ({ ...p }));
async function keep() { try { await ask('layout', { panes }); } catch (e) { toast(readable(e)); } }
const columns = () => getComputedStyle($('.wall')).gridTemplateColumns.split(' ').length;
document.addEventListener('pointerdown', e => {
  const el = arranging && e.button === 0 && e.target.closest('.pane');
  if (!el || e.target.closest('.x')) return;
  e.preventDefault(); el.focus({ preventScroll: true });
  const size = e.target.closest('.size'), p = panes.find(p => p.id === el.dataset.pane), wall = $('.wall').getBoundingClientRect(), n = columns();
  drag = { p, el, size, x: e.clientX, y: e.clientY, w: Math.min(p.w, n), h: p.h, cw: (wall.width + 14) / n, ch: 186, n };
});
document.addEventListener('pointermove', e => {
  if (!drag) return;
  const { p, el } = drag;
  if (drag.size) {
    const top = n => Math.max(1, n);
    p.w = Math.min(drag.n, top(drag.w + Math.round((e.clientX - drag.x) / drag.cw))); p.h = Math.min(6, top(drag.h + Math.round((e.clientY - drag.y) / drag.ch)));
    el.style.setProperty('--w', p.w); el.style.setProperty('--h', p.h); $('.dims', el).textContent = `${p.w} × ${p.h}`;
    return;
  }
  if (!drag.ghost) {
    if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
    drag.ghost = Object.assign(document.createElement('div'), { className: 'ghost', textContent: el.dataset.name }); document.body.append(drag.ghost); el.classList.add('moving');
  }
  drag.ghost.style.left = e.clientX + 'px'; drag.ghost.style.top = e.clientY + 'px';
  if (e.clientY < 90) scrollBy(0, -14); else if (e.clientY > innerHeight - 60) scrollBy(0, 14);
  const over = document.elementFromPoint(e.clientX, e.clientY)?.closest('.pane');
  if (!over || over === el || Date.now() - last < 160) return;         // a short rest, or two panes of different size would trade places nonstop
  last = Date.now();
  const from = panes.indexOf(p), to = panes.findIndex(q => q.id === over.dataset.pane);
  panes.splice(from, 1); panes.splice(to, 0, p);
  over[from < to ? 'after' : 'before'](el);
});
function drop() { if (!drag) return; const d = drag; drag = null; d.ghost?.remove(); d.el.classList.remove('moving'); if (d.ghost || d.size) keep(); draw(); }
document.addEventListener('pointerup', drop); document.addEventListener('pointercancel', drop);
document.addEventListener('keydown', e => {
  const el = arranging && document.activeElement?.closest('.pane'), step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
  if (!el || box.open || !(step || e.key === 'Delete' || e.key === 'Backspace')) return;
  e.preventDefault();
  const i = panes.findIndex(p => p.id === el.dataset.pane), p = panes[i];
  if (!step) panes.splice(i, 1);
  else if (e.shiftKey) { const k = e.key === 'ArrowLeft' || e.key === 'ArrowRight' ? 'w' : 'h'; p[k] = Math.min(k === 'w' ? 4 : 6, Math.max(1, p[k] + step)); }
  else if (panes[i + step]) { panes.splice(i, 1); panes.splice(i + step, 0, p); }
  keep(); draw(); $(`[data-pane="${p.id}"]`)?.focus();
});

// ---- taps ----
document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return;
  const x = b.dataset, d = x.id && dev(x.id);
  if ('tab' in x) return go(x.tab);
  if (b.id === 'setup') { if (tab === '*setup' && H?.devices.length) return go(store.get('spark-home-tab') || ''); found = null; go('*setup'); return openSetup(); }
  if (b.id === 'arrange') { arranging = true; panes = copy(); return draw(); }
  if (x.do === 'power') return tell(x.id, 'power', !d.state.on);
  if (x.do === 'dim') return tell(x.id, 'dim', !d.state.dim);
  if (x.do) return tell(x.id, x.do, x.v);
  if (x.step) return tell(x.id, 'target', (d.state.target ?? d.can.target[0]) + +x.step);
  if ('white' in x) { white[x.id] = !!x.white; return draw(); }
  if ('off' in x) return switches().filter(d => d.state.on).forEach(d => tell(d.id, 'power', false));
  if (x.big && !arranging) return openSheet(dev(x.big), 'cam');
  if (x.open) return dev(x.open).kind === 'orb' ? go('*orbs') : openSheet(dev(x.open));
  if (x.sleep) return tell(x.sleep, 'sleep', !dev(x.sleep).state.asleep);
  if (x.zoom) return turn(d, d.state.pan, d.state.tilt, d.state.zoom * (x.zoom > 0 ? 1.5 : 1 / 1.5));
  if ('wide' in x) { wide = !!x.wide; store.set('spark-home-cams', wide ? 'one' : ''); return draw(); }
  if ('close' in x) return box.close();
  if ('done' in x) { arranging = false; panes = null; return draw(); }
  if ('more' in x) return morePanes();
  if ('start' in x) { try { const r = await ask('layout', { panes: null }); H.panes = r.panes; panes = null; panes = copy(); } catch (err) { toast(readable(err)); } return draw(); }
  if (x.drop) { panes = panes.filter(p => p.id !== x.drop); keep(); return draw(); }
  if (x.new) {
    const kind = dev(x.ref)?.kind, big = x.new === 'cameras' ? [2, 2] : x.new === 'clock' || kind === 'plug' ? [1, 1] : [1, 2];
    panes.push({ id: 'p' + Date.now().toString(36), type: x.new, ref: x.ref, w: big[0], h: big[1] }); box.close(); keep(); draw();
    return $('.wall').lastElementChild.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  if (x.find) return find(x.find);
  if ('keyMore' in x) { keys++; return draw(); }
  if ('add' in x) {
    const at = (k, i) => $(`[data-${k}="${i}"]`)?.value.trim();
    const pick = found.map((f, i) => [f, i]).filter(([, i]) => $(`[data-pick="${i}"]`)?.checked);
    if (!pick.length) return toast('Tick at least one device');
    const bare = pick.find(([, i]) => !at('name', i) || !at('room', i));
    if (bare) { $(`[data-${at('name', bare[1]) ? 'room' : 'name'}="${bare[1]}"]`).focus(); return toast('Give it a name and a room'); }
    const devices = pick.map(([f, i]) => { const { where, note, asks, added, ...keep } = f; return { ...keep, name: at('name', i), room: at('room', i), ...(at('key', i) ? { key: at('key', i) } : {}) }; });
    if (await save('add', { devices }, `Added ${devices.length === 1 ? devices[0].name : devices.length + ' devices'}`)) { found = null; draw(); }
    return;
  }
  if (x.edit) {
    const v = dev(x.edit);
    return show(`<form data-form="edit" data-id="${v.id}"><div class="row" style="width:100%"><h2 class="grow">${esc(v.name)}</h2>${closer.replace('<button', '<button type="button"')}</div><label>Name<input name="name" value="${esc(v.name)}" required></label><label>Room<input name="room" list="rooms" value="${esc(v.room)}" required></label><div class="row" style="width:100%"><button class="primary">Save</button><span class="grow"></span><button type="button" class="danger" data-gone="${v.id}">Remove from my home</button></div></form>`);
  }
  if (x.gone) { if (await save('change', { id: x.gone, remove: true }, 'Removed')) box.close(); }
});
document.addEventListener('submit', async e => {
  e.preventDefault();
  const f = e.target, v = Object.fromEntries([...new FormData(f)].map(([k, x]) => [k, x.trim()]));
  switch (f.dataset.form) {
    case 'look': return find('local_http', v.address);
    case 'sign': if (await save('sign-in', v, 'Saved. Search again to use it')) f.reset(); return;
    case 'camera': if (await save('add', { devices: [{ adapter: 'local_http', type: 'camera', ...v }] }, `Added ${v.name}`)) f.reset(); return;
    case 'button': {
      const all = k => new FormData(f).getAll(k).map(x => x.trim()), urls = all('url'), buttons = Object.fromEntries(all('label').map((l, i) => [l, urls[i]]));
      if (await save('add', { devices: [{ adapter: 'local_http', type: 'buttons', name: v.name, room: v.room, buttons }] }, `Added ${v.name}`)) { keys = 1; f.reset(); draw(); }
      return;
    }
    case 'edit': if (await save('change', { id: f.dataset.id, ...v }, 'Saved')) box.close();
  }
});
const sliding = e => { const x = e.target.dataset; return x.slide ? [e.target, x.id, x.slide === 'hue' ? 'color' : x.slide, x.slide === 'hue' ? fromHue(+e.target.value) : +e.target.value] : null; };
document.addEventListener('input', e => { const s = sliding(e); if (!s) return; const el = s[0]; held.add(el.dataset.s); el.style.setProperty('--p', (el.value - el.min) / (el.max - el.min)); tell(...s.slice(1)); });
document.addEventListener('change', e => { const s = sliding(e); if (!s) return; held.delete(s[0].dataset.s); tell(...s.slice(1)); });
listen();
