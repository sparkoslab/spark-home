/* Stands in for the server, so the same page runs with none. build.py puts the data above this file and the app's own script below it.
   It is spark_home/ function for function: the made-up devices, the house modes, the timers, Lab Dash, Setup, and their background threads.
   Everything lives in memory: nothing is stored, nothing is sent, and a refresh starts the house over. tests/test_web_demo.py gives this and
   the real server the same orders at the same moments and compares every answer. */
const DEMO = (() => {
  const D = DEMO_DATA, clock = () => Date.now() / 1000, own = Object.hasOwn, copy = x => JSON.parse(JSON.stringify(x)), isDict = x => !!x && typeof x === 'object' && !Array.isArray(x), isBool = x => typeof x === 'boolean';
  const say = (code, text, kind) => { throw Object.assign(new Error(text), { code, kind }); }, bad = text => say(400, text), deviceError = text => say(502, text, 'device'), refuse = (code, text) => say(code, text, 'web');
  const even = x => { const n = Math.floor(x), d = x - n; return d < .5 ? n : d > .5 ? n + 1 : n + Math.abs(n % 2); };                                  // Python's round(x)
  const round = (x, n) => { const p = 10 ** n; return Number.isInteger(x * 8) && Math.abs(x * p % 1) === .5 ? even(x * p) / p : +x.toFixed(n); };        // Python's round(x, n)
  const same = (a, b) => JSON.stringify(a && Object.entries(a).sort()) === JSON.stringify(b && Object.entries(b).sort()), empty = o => !o || !Object.keys(o).length;
  const SPACE = '[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]+', strip = s => s.replace(new RegExp(`^${SPACE}|${SPACE}$`, 'g'), '');      // Python's strip()
  const fold = s => s.toUpperCase().toLowerCase();

  /* ---- the clock and the threads: each thread is a generator that says how long it waits, and what may wake it sooner ---- */
  let T = clock(), threads = [], rev = 0;
  const changed = () => { rev++; };
  function step(t) { const r = t.go.next(); if (r.done) threads = threads.filter(x => x !== t); else { t.at = T + r.value.wait; t.ev = r.value.ev; } }
  function thread(go) { const t = { go }; threads.push(t); step(t); return t; }
  function run(to) {
    if (to < T) threads.forEach(t => { t.at += to - T; });                                                                                            // somebody set the computer's clock back
    if (to - T > 3600) { const skip = Math.floor((to - T - 900) / 60) * 60; T += skip; threads.forEach(t => { t.at += skip; }); }                   // the computer slept for hours: the last quarter is enough
    for (;;) {
      let next = null, when = 0;
      for (const t of threads) { const at = t.ev?.on ? T : t.at; if (at <= to && (!next || at < when)) { next = t; when = at; } }
      if (!next) break;
      T = Math.max(T, when); step(next);
    }
    T = to;
  }

  /* ---- adapters/demo.py: the made-up devices ---- */
  let conf, states, born, living;
  const device = id => conf.devices.find(d => d.id === id);
  const of = id => { if (typeof id !== 'string' || !own(states, id)) refuse(404, 'no such device'); return device(id); };
  const can = d => { const c = copy(D.can[d.kind + (d.kind === 'light' && d.color ? '+color' : d.ptz && ['camera', 'printer'].includes(d.kind) ? '+ptz' : '')]); if (own(d, 'buttons') && c.buttons) c.buttons = d.buttons; return c; };
  function settle(d) {
    const s = states[d.id];
    if (d.kind === 'light' && s.rgb && !own(d.start || {}, 'kelvin') && s.kelvin === 3000) s.kelvin = null;
    if (d.kind === 'plug') s.watts = s.on ? d.watts ?? 10 : 0;
    if (d.kind === 'printer') { let done = (.31 + (T - born) * D.FAST / 60 / D.MINUTES) % 1; if (done < 0) done++; Object.assign(s, { percent: Math.floor(done * 100), layer: Math.floor(done * D.LAYERS), minutes: even((1 - done) * D.MINUTES) }); }
  }
  function use(c) {
    conf = c; states = {}; born = T;
    for (const d of conf.devices) {
      const s = states[d.id] = { online: true, error: '', ...copy(D.first[d.kind] || {}), ...(d.kind === 'speaker' ? { group: d.name } : {}), ...copy(d.start || {}) };
      if (d.kind === 'camera') Object.assign(s, { rec: true, ...(d.ptz ? { pan: 0, tilt: 0, zoom: 1, home: [0, 0, 1] } : {}), asleep: false });
      settle(d);
    }
    threads = threads.filter(t => t !== living);
    living = conf.devices.length ? thread(live()) : null;
    changed();
  }
  function* live() {
    for (;;) {
      yield { wait: 1 };
      const before = JSON.stringify(states);
      for (const d of conf.devices) {
        const s = states[d.id]; settle(d);
        if (d.kind !== 'climate') continue;
        const gap = s.target - s.temp;
        if (s.mode === 'heat' && gap > 0 || s.mode === 'cool' && gap < 0 || s.mode === 'auto' && gap) s.temp = round(s.temp + (gap > 0 ? .1 : -.1), 1);
      }
      if (JSON.stringify(states) !== before) changed();
    }
  }
  function turn(s, action, value) {
    if (s.asleep) bad('it is asleep, wake it first');
    if (value === 'set home') { s.home = [s.pan, s.tilt, s.zoom]; return; }
    if (action === 'look') Object.assign(s, value); else [s.pan, s.tilt, s.zoom] = s.home;
    const reach = 100 * (1 - 1 / D.WINDOW / s.zoom);
    for (const k of ['pan', 'tilt']) s[k] = round(Math.max(-reach, Math.min(reach, s[k])), 2);
  }
  function order(d, action, value) {
    const s = states[d.id];
    if (action === 'power') s.on = value;
    else if (action === 'brightness') Object.assign(s, { on: true, brightness: value });
    else if (action === 'kelvin') Object.assign(s, { on: true, kelvin: value, rgb: null });
    else if (action === 'color') Object.assign(s, { on: true, rgb: value, kelvin: null });
    else if (action === 'press') s.last = value;
    else if ((action === 'target' || action === 'mode') && d.kind === 'ac' && !s.on) deviceError('it is off, turn it on first');
    else if (action === 'fix') Object.assign(s, value);
    else if (action === 'sync') { if (value) for (const x of conf.devices) if (x.kind === 'speaker') states[x.id].group = s.group; }
    else if (action === 'sleep') Object.assign(s, { asleep: value, rec: !value });
    else if (action === 'look' || action === 'gimbal') turn(s, action, value);
    else s[action] = value;
    settle(d); changed();
  }

  /* ---- adapters/base.py: the one check every order passes ---- */
  const number = (v, lo, hi) => typeof v === 'number' && lo <= v && v <= hi;
  function clean(c, action, value) {
    if (action === 'fix' && c.fix) {
      if (!isDict(value) || empty(value) || !Object.keys(value).every(k => ['on', 'target', 'mode'].includes(k))) bad('fix what?');
      return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, clean(c, k === 'on' ? 'power' : k, v)]));
    }
    if (action === 'look' && c.ptz) {
      if (!isDict(value) || empty(value) || !Object.keys(value).every(k => ['pan', 'tilt', 'zoom'].includes(k))) bad('look where?');
      for (const [k, v] of Object.entries(value)) { const [lo, hi] = k === 'zoom' ? c.ptz.zoom : [-100, 100]; if (!number(v, lo, hi)) bad(`${k} goes from ${lo} to ${hi}`); }
      return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, round(v, 2)]));
    }
    if (action === 'gimbal' && c.ptz) { if (value !== 'home' && value !== 'set home') bad('choose one of: home, set home'); return value; }
    if (['power', 'dim', 'mute', 'sync'].includes(action) && c[action] || action === 'sleep' && (c.sleep || c.ptz)) { if (!isBool(value)) bad('on or off?'); return value; }
    if (['brightness', 'kelvin', 'target', 'volume'].includes(action) && c[action]) {
      const [lo, hi] = c[action];
      if (!number(value, lo, hi)) bad(`${{ kelvin: 'color temperature', target: 'the temperature' }[action] || action} goes from ${lo} to ${hi}`);
      return even(value);
    }
    if (action === 'color' && c.color) { if (typeof value !== 'string' || !/^#[0-9a-fA-F]{6}$/.test(value)) bad('a color looks like #ff8800'); return value.toLowerCase(); }
    for (const [one, many] of [['mode', 'modes'], ['face', 'faces'], ['press', 'buttons']]) if (action === one && c[many]?.length) { if (!c[many].includes(value)) bad('choose one of: ' + c[many].join(', ')); return value; }
    return bad("this device can't do that");
  }

  /* ---- config.py: names, ids, and what Setup may save ---- */
  function slug(name, used) { const base = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'device'; let out = base, n = 2; while (used.has(out)) out = `${base}-${n++}`; return out; }
  function check(c) {
    const seen = new Set(), devices = (c.devices || []).map((d, i) => {
      if (!isDict(d) || typeof d.name !== 'string' || !strip(d.name)) refuse(400, `device ${i + 1} needs a name (in quotes if it is a number)`);
      const name = strip(d.name); d = { ...d, id: d.id || slug(name, seen), name, room: strip(String(d.room || 'Home')) || 'Home' };
      if (typeof d.id !== 'string' || !/^[a-z0-9][a-z0-9-]*$/.test(d.id)) refuse(400, `"${name}": id is only small letters, digits and dashes`);
      if (seen.has(d.id)) refuse(400, `two devices have the id "${d.id}"`);
      seen.add(d.id);
      if (d.adapter !== 'demo') refuse(400, 'this page only has made-up devices');
      if (!own(D.first, String(d.kind)) && d.kind !== 'camera') refuse(400, `"${name}": kind is one of ${D.KINDS.join(', ')}`);
      return d;
    }), known = new Set(devices.flatMap(d => [d.id, d.name]));
    for (const [name, m] of Object.entries(c.modes || {})) {
      if (!own(D.CHOICES, name)) refuse(400, 'modes: is one of ' + D.NAMES.join(', '));
      for (const [k, v] of Object.entries(m || {})) {
        const kind = own(D.CHOICES[name], k) && D.CHOICES[name][k];
        if (!kind) refuse(400, `modes: ${name} doesn't know ${k}`);
        if (kind === 'list' ? !Array.isArray(v) : typeof v !== 'string') refuse(400, `modes: ${name}: ${k} should be a ${kind}`);
        if (kind === 'list') for (const x of v) if (!known.has(x)) refuse(400, `modes: ${name}: there is no device "${x}"`);
      }
    }
    return { ...c, home: String(c.home || 'Home'), devices };
  }

  /* ---- modes.py: one tap for many devices, and one tap back ---- */
  const on = {}, wake = { on: false }, KEY = D.KEYS;
  const all = (...kinds) => conf.devices.filter(d => !kinds.length || kinds.includes(d.kind));
  function choice(mode, key) { const names = Object.fromEntries(conf.devices.map(d => [d.name, d.id])), ids = new Set(Object.values(names)); return ((conf.modes || {})[mode]?.[key] || []).filter(x => ids.has(x) || own(names, x)).map(x => ids.has(x) ? x : names[x]); }
  const keep = () => { const ears = all('smoke').filter(d => d.plug).map(d => String(d.plug)); return new Set(conf.devices.filter(d => ears.includes(d.id) || ears.includes(d.name)).map(d => d.id)); };
  const feeds = d => d.plug ? conf.devices.find(x => d.plug === x.id || d.plug === x.name)?.id : undefined;
  function theater() { const chosen = (conf.modes || {}).theater?.room, rooms = all('tv', 'light').map(d => d.room); return rooms.includes(chosen) ? chosen : all('tv')[0]?.room ?? rooms[0] ?? null; }
  function plan(mode) {
    const out = new Map(), off = [['power', false]];
    if (mode === 'theater') {
      for (const d of all('light', 'tv')) if (d.room === theater()) { const c = can(d); if (d.kind === 'tv') { if (c.power) out.set(d.id, [['power', true]]); } else out.set(d.id, c.color ? [['color', D.WARM], ['brightness', D.GLOW]] : off); }
    } else if (mode === 'music') {
      all('light').forEach((d, n) => { const c = can(d); if (c.color) out.set(d.id, [['color', D.PARTY[n % D.PARTY.length]], ['brightness', 55]]); else if (c.brightness && states[d.id].on) out.set(d.id, [['brightness', 25]]); });
      all('speaker').forEach((d, n) => out.set(d.id, [['mute', false], ...(n ? [] : [['sync', true]])]));
    } else if (mode === 'away') { for (const d of all('light', 'tv', 'ac')) if (can(d).power) out.set(d.id, off); for (const i of choice('away', 'plugs')) out.set(i, off); }
    else if (mode === 'privacy') for (const d of all('camera', 'mic')) out.set(d.id, d.kind === 'mic' ? off : [['sleep', true]]);
    else if (mode === 'fire') for (const i of choice('fire', 'cut')) out.set(i, off);
    const not = keep();
    return [...out].filter(([i]) => !not.has(i));
  }
  function ready(mode) {
    if (on[mode]) return '';
    if (mode === 'theater') return theater() ? '' : 'needs a light or a TV';
    if (mode === 'music') return all('speaker').length || all('light').length ? '' : 'needs a light or a speaker';
    if (mode === 'privacy') return all('camera', 'mic').length ? '' : 'needs a camera or a microphone';
    if (mode === 'fire') return all('light').length || choice('fire', 'cut').length ? '' : 'needs a light, or a plug to cut';
    return all('light', 'tv', 'ac').length || choice('away', 'plugs').length ? '' : 'needs a light, a TV or an air conditioner';
  }
  function tell(i, steps) { try { const d = of(i); for (const [action, value] of steps) order(d, action, clean(can(d), action, value)); } catch (e) { if (!e.code) throw e; return e.kind === 'web' ? 'Error: ' + e.message : e.message; } }
  const carry = list => list.map(([id, steps]) => ({ id, name: device(id)?.name ?? id, error: tell(id, steps) })).filter(x => x.error);
  function parts(i, steps) {
    if (!own(states, i)) return {};
    const s = states[i], keys = new Set(steps.filter(x => own(KEY, x[0])).map(x => KEY[x[0]]));
    if (['brightness', 'kelvin', 'rgb'].some(k => keys.has(k))) for (const k of ['on', 'brightness', 'kelvin', 'rgb']) if (own(s, k)) keys.add(k);
    keys.delete('group');
    return Object.fromEntries([...keys].map(k => [k, s[k] ?? null]));
  }
  function back(old) {
    const out = old.rgb ? [['color', old.rgb]] : old.kelvin ? [['kelvin', old.kelvin]] : [];
    if (old.brightness) out.push(['brightness', old.brightness]);
    if (isBool(old.mute)) out.push(['mute', old.mute]);
    if (isBool(old.asleep)) out.push(['sleep', old.asleep]);
    if (isBool(old.on) && !(out.length && old.on)) out.push(['power', old.on]);
    return out;
  }
  function begin(mode) {
    const why = ready(mode); if (why) bad(`${mode} ${why}`);
    if (on[mode]) return on[mode].failed;
    if (mode === 'fire') {
      const mine = on.fire = { before: Object.fromEntries(all('light').map(d => [d.id, parts(d.id, [['brightness', 1]])])), after: {}, failed: [], cut: choice('fire', 'cut') };
      wake.on = true; changed(); mine.failed = carry(plan('fire')); changed();
      return mine.failed;
    }
    if (D.SCENES.includes(mode) && on.fire) bad('fire mode is on, end it first');
    const todo = plan(mode), mine = new Set(todo.map(x => x[0])); let before = {};
    if (D.SCENES.includes(mode)) for (const old of D.SCENES.filter(m => on[m])) {
      const gone = on[old]; delete on[old];
      before = Object.fromEntries(Object.entries(gone.before).filter(([i, b]) => same(parts(i, back(b)), gone.after[i])));
      carry(Object.entries(before).filter(([i]) => !mine.has(i)).map(([i, b]) => [i, back(b)]));
    }
    before = Object.fromEntries(todo.map(([i, steps]) => [i, empty(before[i]) ? parts(i, steps) : before[i]]));
    const now = on[mode] = { before, after: {}, failed: [] };
    changed(); now.failed = carry(todo); now.after = Object.fromEntries(todo.map(([i]) => [i, parts(i, back(before[i]))])); changed();
    return now.failed;
  }
  function end(mode) {
    const was = on[mode]; if (!was) return [];
    delete on[mode]; changed();
    const failed = carry(Object.entries(was.before).filter(([i, b]) => mode === 'fire' || !empty(b) && (was.failed.some(f => f.id === i) || same(parts(i, back(b)), was.after[i]))).map(([i, b]) => [i, back(b)]));
    changed();
    return failed;
  }
  function* hold() {
    for (let wait = 3; ; wait = D.AGAIN) {
      yield { wait };
      if (!on.privacy) continue;
      const failed = carry(plan('privacy').filter(([i, steps]) => !same(parts(i, steps), Object.fromEntries(steps.map(([a, v]) => [KEY[a], v])))));
      if (JSON.stringify(failed) !== JSON.stringify(on.privacy.failed)) { on.privacy.failed = failed; changed(); }
    }
  }
  function* swell() {
    for (;;) {
      if (!on.fire) { if (!wake.on) yield { wait: 5, ev: wake }; wake.on = false; continue; }
      for (const bright of [100, 30]) {
        if (!on.fire) break;
        carry(all('light').map(d => { const c = can(d); return [d.id, [...(c.color ? [['color', D.RED]] : []), c.brightness ? ['brightness', bright] : ['power', true]]]; }));
        yield { wait: D.BEAT / 2 };
      }
    }
  }
  function modesView() {
    const cams = all('camera'), fed = d => { const f = feeds(d), s = f && states[f]; return !!f && !(device(f).kind === 'plug' ? s.on ?? true : true); }, off = cams.filter(d => states[d.id].asleep || fed(d)).map(d => d.name), mics = all('mic');
    return { list: D.NAMES.map(n => ({ name: n, on: !!on[n], ready: !ready(n), why: ready(n), failed: on[n]?.failed || [] })),
      facts: { cameras: cams.length, off: off.length, hidden: cams.map(d => d.name).filter(n => !off.includes(n)), mics: mics.length, mics_off: mics.filter(d => states[d.id].on === false).length,
        ears: all('smoke').map(d => ({ name: d.name, listening: !!states[d.id].listening, alarm: !!states[d.id].alarm })), cut: (on.fire?.cut || []).filter(i => device(i)?.kind === 'plug' && !states[i].on).length },
      room: theater(), chosen: { away: choice('away', 'plugs'), fire: choice('fire', 'cut') }, keep: [...keep()].sort() };
  }

  /* ---- assist.py: timers, alarms and the shopping list ---- */
  const poke = { on: false }, DAY = 86400; let bells = [], list = D.LIST.map(([text, done], i) => ({ id: i + 1, text, done }));
  const fresh = rows => rows.reduce((m, r) => Math.max(m, r.id), 0) + 1;
  function nextTime(at, days) {
    const [h, m] = at.split(':').map(Number), d = new Date(T * 1000);
    for (let n = 0; n < 8; n++) { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, h, m), t = x.getTime() / 1000; if (t > T && (!days || days.includes((x.getDay() + 6) % 7))) return t; }
    return null;
  }
  function over(r, missed) { if (r.kind === 'timer' && !missed) bells = bells.filter(x => x !== r); else Object.assign(r, { ringing: null, due: r.days ? nextTime(r.at, r.days) : null, missed }); }
  function look() {
    let news = false;
    for (const r of [...bells]) {
      if (r.ringing && T - r.ringing > D.RINGS[r.kind]) over(r, 1);
      else if (!r.ringing && r.due && r.due <= T) { if (T - r.due > D.LATE) over(r, 1); else Object.assign(r, { ringing: T, missed: 0 }); }
      else continue;
      news = true;
    }
    if (news) changed();
  }
  function* bell() { for (;;) { look(); const due = bells.filter(r => r.due !== null && r.ringing === null).map(r => r.due); if (!poke.on) yield { wait: bells.some(r => r.ringing !== null) ? 1 : Math.max(.05, Math.min(30, (due.length ? Math.min(...due) : 1e12) - T)), ev: poke }; poke.on = false; } }
  const assistView = () => ({ now: T, clock: bells.map(r => ({ id: r.id, kind: r.kind, label: r.label, due: r.due, at: r.at, days: r.days, ringing: +(r.ringing !== null), missed: r.missed })).sort((a, b) => (a.kind < b.kind) - (a.kind > b.kind) || (a.due === null) - (b.due === null) || a.due - b.due || a.id - b.id),
    list: list.map(x => ({ ...x })).sort((a, b) => a.done - b.done || a.id - b.id) });
  function words(b, key, other = '') { const v = own(b, key) ? b[key] : other; if (typeof v !== 'string' || [...v].length > 200 || !(strip(v) || other)) refuse(400, 'that needs a few words'); return strip(v) || other; }
  const one = (b, rows = bells) => (Number.isInteger(b.id) && rows.find(r => r.id === b.id)) || refuse(404, 'that one is gone already');
  const ASSIST = {
    timer(b) { const s = b.seconds; if (!number(s, 1, 366 * DAY)) refuse(400, 'how long should the timer run?'); const label = words(b, 'label', 'Timer'); bells.push({ id: fresh(bells), kind: 'timer', label, due: T + s, at: null, days: '', ringing: null, missed: 0 }); },
    alarm(b) {
      const m = typeof b.at === 'string' && /^(2[0-3]|[01]\d|\d):([0-5]\d|\d)$/.exec(b.at), given = b.days || [];
      if (!m) refuse(400, 'when should it ring? Like 06:45');
      if (!Array.isArray(given) || !given.every(d => Number.isInteger(d) && d >= 0 && d <= 6)) refuse(400, 'days go from 0, Monday, to 6, Sunday');
      const at = m[1].padStart(2, '0') + ':' + m[2].padStart(2, '0'), days = [...new Set(given)].sort().join(''), label = words(b, 'label', 'Alarm');
      bells.push({ id: fresh(bells), kind: 'alarm', label, due: nextTime(at, days), at, days, ringing: null, missed: 0 });
    },
    stop(b) { const r = one(b); if (r.ringing) over(r, 0); },
    snooze(b) { const r = one(b); if (r.ringing) Object.assign(r, { ringing: null, due: T + 540 }); },
    remove(b) { const r = one(b); bells = bells.filter(x => x !== r); },
    switch(b) { const r = one(b); if (r.kind !== 'alarm' || !isBool(b.on)) refuse(400, 'on or off?'); Object.assign(r, { ringing: null, missed: 0, due: b.on ? nextTime(r.at, r.days) : null }); },
    add(b) { const text = words(b, 'text'), old = list.find(x => fold(x.text) === fold(text)); if (old) old.done = 0; else list.push({ id: fresh(list), text, done: 0 }); },
    tick(b) { if (!isBool(b.done)) refuse(400, 'done or not?'); one(b, list).done = +b.done; },
    clear() { list = list.filter(x => !x.done); },
  };

  /* ---- layout.py: Lab Dash ---- */
  let panes = null, saved = false;
  function firstPanes(devices) {
    const first = {}; for (const d of devices) first[d.kind] ??= d.id;
    const a = k => first[k] ? [['device', first[k], 1, 2]] : [], out = [...(devices.length ? [['modes', '', 4, 1]] : []), ['clock', '', 1, 1], ...a('climate')];
    if (first.camera) out.push(['cameras', '', 2, 2]);
    if (first.light || first.plug) out.push(['lights', '', 1, 3]);
    out.push(...a('printer'), ...a('orb'), ...(first.ac ? a('ac') : first.tv ? a('tv') : a('remote')));
    return out.map(([type, ref, w, h], n) => ({ id: 'p' + (n + 1), type, ref, w, h }));
  }
  function cleanPanes(given) {
    if (!Array.isArray(given)) refuse(400, 'panes should be a list');
    const seen = new Set();
    return given.map(p => {
      if (!isDict(p) || !D.TYPES.includes(p.type) || own(p, 'ref') && typeof p.ref !== 'string' || typeof p.id !== 'string' || seen.has(p.id)) refuse(400, 'that is not a pane');
      if (![['w', D.COLUMNS], ['h', D.TALLEST]].every(([k, top]) => Number.isInteger(p[k]) && p[k] >= 1 && p[k] <= top)) refuse(400, `a pane is 1 to ${D.COLUMNS} wide and 1 to ${D.TALLEST} high`);
      seen.add(p.id);
      return { id: p.id, type: p.type, ref: p.ref ?? '', w: p.w, h: p.h };
    });
  }

  /* ---- hub.py: what the page asks for ---- */
  function view() {
    const devices = conf.devices.map(d => ({ id: d.id, name: d.name, room: d.room, kind: d.kind, can: can(d), state: { ...states[d.id] }, ...(d.plug ? { plug: d.plug } : {}) }));
    return { app: D.VERSION, rev, demo: true, home: conf.home, rooms: [...new Set(devices.map(d => d.room))], devices, panes: panes ?? firstPanes(devices), arranged: panes !== null, modes: modesView(), assist: assistView() };
  }
  const setup = () => ({ file: D.FILE, saved, kasa_sign_in: false, adapters: { demo: { label: D.LABEL, missing: '' } } });
  const save = c => { use(check(c)); saved = true; };
  const hex = () => '0x' + (1 + Math.floor(Math.random() * 254)).toString(16).toUpperCase().padStart(2, '0');
  function picture(id) { const d = of(id); if (on.privacy && d.kind === 'camera') refuse(503, 'privacy mode is on'); if (!D.PICTURES.includes(d.picture)) refuse(503, 'no picture'); if (states[id].asleep) refuse(503, 'this camera is asleep'); return d.picture; }
  const ROUTE = {
    'GET home': view, 'GET setup': setup, 'GET picture': (_, id) => ({ picture: picture(id) }),
    'POST command'(b) {
      const d = of(b.id), value = clean(can(d), b.do, b.value);
      if (on.privacy && (b.do === 'sleep' && value === false || b.do === 'power' && value === true) && plan('privacy').some(x => x[0] === b.id)) bad('privacy mode is on, end it first');
      order(d, b.do, value);
      return { id: b.id, state: { ...states[b.id] } };
    },
    'POST mode'(b) { if (!D.NAMES.includes(b.name) || !isBool(b.on)) refuse(400, 'which mode, on or off?'); const failed = b.on ? begin(b.name) : end(b.name); return { failed, modes: modesView() }; },
    'POST assist'(b) { if (typeof b.do !== 'string' || !own(ASSIST, b.do)) refuse(400, 'do what?'); ASSIST[b.do](b); poke.on = true; changed(); return assistView(); },
    'POST layout'(b) { panes = (b.panes ?? null) === null ? null : cleanPanes(b.panes); changed(); return { panes: view().panes }; },
    'POST setup/find'(b) { if (b.adapter !== 'demo' || typeof (b.address || '') !== 'string') refuse(400, 'search for what?'); const have = new Set(conf.devices.map(d => d.name)); return { found: D.MORE.filter(d => !have.has(d.name)).map(d => ({ ...d, where: 'made up', added: false })) }; },
    'POST setup/add'(b) {
      if (!Array.isArray(b.devices) || !b.devices.length || !b.devices.every(d => isDict(d) && typeof d.name === 'string')) refuse(400, 'add which device?');
      const used = new Set(conf.devices.map(d => d.id)), out = b.devices.map(d => { const id = slug(d.name, used); used.add(id); return { id, ...Object.fromEntries(Object.entries(d).filter(([k, v]) => !['where', 'note', 'asks', 'id', 'added'].includes(k) && v !== null && v !== '')) }; });
      save({ ...conf, devices: [...conf.devices, ...out] });
      return { added: out.map(d => d.id), ...setup() };
    },
    'POST setup/change'(b) {
      const old = of(b.id), gone = b.remove === true, text = k => typeof b[k] === 'string' && strip(b[k]) ? { [k]: b[k] } : {};
      const modes = Object.fromEntries(Object.entries(conf.modes || {}).map(([m, c]) => [m, Object.fromEntries(Object.entries(c || {}).map(([k, v]) => [k, Array.isArray(v) ? v.filter(x => !gone || x !== old.id && x !== old.name).map(x => x === old.name ? old.id : x) : v]))]));
      save({ ...conf, devices: conf.devices.flatMap(d => d !== old ? [d] : gone ? [] : [{ ...d, ...text('name'), ...text('room'), ...(typeof b.plug === 'string' ? { plug: b.plug } : {}) }]), modes });
      return setup();
    },
    'POST setup/modes'(b) { if (!isDict(b.modes) || !Object.values(b.modes).every(isDict)) refuse(400, 'choose what?'); const now = conf.modes || {}; save({ ...conf, modes: { ...now, ...Object.fromEntries(Object.entries(b.modes).map(([k, v]) => [k, { ...(own(now, k) ? now[k] : {}), ...v }])) } }); return setup(); },
    'POST setup/infrared'(b) { if (typeof (b.blaster || '') !== 'string' || !['learn', 'try'].includes(b.do)) refuse(400, 'learn or try?'); return b.do === 'learn' ? { code: `nec ${hex()} ${hex()}` } : {}; },
  };
  const page = typeof document !== 'undefined', rest = ms => page && new Promise(ok => { setTimeout(ok, ms); });
  async function ask(path, o = {}) {
    const [, name, id] = /^api\/([^?]*)(?:\?id=(.*))?$/.exec(path), key = (o.body ? 'POST ' : 'GET ') + name, body = o.body && JSON.parse(o.body);
    if (name === 'setup/find') await rest(800); else if (name === 'setup/infrared' && body.do === 'learn') await rest(1600);                          // the app's own demo takes its time here too
    let code = 200, out;
    run(clock());
    try { out = own(ROUTE, key) ? ROUTE[key](body, id && decodeURIComponent(id)) : refuse(404, 'not found'); } catch (e) { if (!e.code) throw e; code = e.code; out = { error: e.message }; }
    out = copy(out); run(T); pump();
    return { ok: code === 200, status: code, json: async () => out };
  }

  /* ---- only in a browser: the news the server would push, and the pictures ---- */
  let es = null, sent = -1, timer = 0, soon = 0;
  function pump() {
    if (!page) return;
    clearTimeout(timer); timer = setTimeout(() => { run(clock()); pump(); }, Math.max(20, Math.min(1000, (Math.min(...threads.map(t => t.at)) - clock()) * 1000)));
    if (es && rev !== sent && !soon) soon = setTimeout(() => { soon = 0; sent = rev; es.onmessage({ data: JSON.stringify(view()) }); }, 0);
  }
  const files = new Map();
  function photo(id, then) {                                                                                                                         // the address of a picture once it has arrived, else null
    const name = device(id)?.picture; if (!name) return null;
    const f = `cams/${name}.webp`;
    if (!files.has(f)) { const i = new Image(); files.set(f, 'coming'); i.onload = () => { files.set(f, 'here'); then(); }; i.onerror = () => { files.set(f, 'lost'); then(); setTimeout(() => { if (files.get(f) === 'lost') files.delete(f); }, 4000); }; i.src = f; }
    return files.get(f) === 'here' ? f : null;
  }
  const lost = id => files.get(`cams/${device(id)?.picture}.webp`) === 'lost';

  use(check(copy(D.HOME))); threads = []; living = null;
  bells.push({ id: 1, kind: 'alarm', label: 'Wake up', due: nextTime('06:45', '01234'), at: '06:45', days: '01234', ringing: null, missed: 0 });
  living = thread(live()); thread(hold()); thread(swell()); thread(bell());
  return { ask, photo, lost, events: () => { es = {}; sent = -1; pump(); return es; } };
})();
