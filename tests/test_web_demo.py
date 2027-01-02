"""The browser demo: it builds from today's files, and its JavaScript gives the same answers as the real demo server, order for order.

The real server runs as it is, over HTTP, with its own threads. Only the clock is ours: time stands still while it answers, and moves from one
waiting thread to the next, so both sides do everything at the same moment."""
import argparse
import hashlib
import http.client
import http.server
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/web_demo")]
from spark_home import __main__ as main, assist, config, hub, layout, modes, web
from spark_home.adapters import base, demo

try:
    import build
except ImportError:                                        # needs Pillow
    build = None

NODE, T0, ZONE = shutil.which("node"), 1799000000.0, "America/Los_Angeles"        # Saturday, January 2, 2027, 10:13 PM there
RUN = """
const fs = require("fs"), vm = require("vm"), [, , app, asks, out] = process.argv, src = fs.readFileSync(app, "utf8"), all = [];
(async () => {
  for (const list of JSON.parse(fs.readFileSync(asks))) {
    let now = %s, seed = 488;
    class Clock extends Date { constructor(...a) { a.length ? super(...a) : super(now * 1000); } static now() { return now * 1000; } }
    const box = {Date: Clock, dice: () => (seed = seed * 48271 %% 2147483647) / 2147483647}, got = [];
    vm.runInNewContext("Math.random = dice;" + src.slice(0, src.indexOf("'use strict';")) + "\\nthis.DEMO = DEMO;", box);
    for (const [at, path, body] of list) { now = at; const r = await box.DEMO.ask(path, body ? {body: JSON.stringify(body)} : {}); got.push([r.status, await r.json()]); }
    all.push(got);
  }
  fs.writeFileSync(out, JSON.stringify(all));
})();
""" % T0


# ---- a clock in our hands, for the real server's own threads ----
class Clock:
    def __init__(self):
        self.now, self.turn, self.threads, self.busy = T0, threading.Condition(), [], 0
        self.names = types.SimpleNamespace(Thread=lambda target, args=(), daemon=None: Thread(self, target, args), Event=lambda: Event(self), RLock=threading.RLock, Lock=threading.Lock, Condition=threading.Condition)
        self.time = types.SimpleNamespace(time=lambda: self.now, sleep=lambda s: None)

    def until(self, to):
        """Let every thread that is due run, one at a time, in the order of their times."""
        while True:
            ready = [(self.now if t.event.flag else t.at, n, t) for n, t in enumerate(self.threads) if t.event.flag or t.at <= to]
            if not ready:
                break
            at, _, t = min(ready)
            self.now = max(self.now, at)
            t.go()
        self.now = to


class Thread:
    def __init__(self, clock, target, args):
        self.clock, self.real, self.may, self.parked = clock, threading.Thread(target=self.whole, args=(target, args), daemon=True), threading.Lock(), threading.Lock()
        self.may.acquire()
        self.parked.acquire()

    def whole(self, target, args):
        target(*args)
        self.clock.threads.remove(self)
        self.parked.release()

    def start(self):
        self.clock.threads.append(self)
        self.real.start()
        self.parked.acquire()

    def go(self):
        self.may.release()
        self.parked.acquire()


class Event:
    def __init__(self, clock):
        self.clock, self.flag = clock, False

    def set(self):
        self.flag = True

    def clear(self):
        self.flag = False

    def is_set(self):
        return self.flag

    def wait(self, seconds):
        if not self.flag:
            me = next(t for t in self.clock.threads if t.real is threading.current_thread())
            me.event, me.at = self, self.clock.now + seconds
            me.parked.release()
            me.may.acquire()
        return self.flag


class Dice:
    """The same made-up infrared codes on both sides."""
    seed = 488

    def randrange(self, low, high):
        self.seed = self.seed * 48271 % 2147483647
        return low + int(self.seed / 2147483647 * (high - low))


# ---- what gets asked ----
HOME = ("api/home", None)
DEVICES = {config.slug(d["name"]): d for d in demo.HOME["devices"]}
of_kind = lambda *k: [i for i, d in DEVICES.items() if d["kind"] in k]                                      # noqa: E731
tell = lambda id, do, value=None: ("api/command", {"id": id, "do": do, "value": value})                      # noqa: E731
mode = lambda name, on: ("api/mode", {"name": name, "on": on})                                               # noqa: E731
ring = lambda do, **more: ("api/assist", {"do": do, **more})                                                 # noqa: E731
RIGHT = {"light": [("power", (True, False)), ("brightness", (1, 2, 50, 99, 100, 33.5, 34.5)), ("kelvin", (2500, 2700, 3000, 4301, 6500)), ("color", ("#FF8800", "#3f7bff", "#00ff00"))],
         "plug": [("power", (True, False))], "mic": [("power", (True, False))], "climate": [("target", (50, 64, 71, 90)), ("mode", ("off", "heat", "cool", "auto"))],
         "ac": [("power", (True, False)), ("target", (60, 71, 86)), ("mode", ("cool", "fan", "heat")), ("fix", ({"on": True}, {"on": False}, {"target": 65}, {"on": True, "target": 80, "mode": "fan"}))],
         "tv": [("power", (True, False)), ("press", ("Input", "Vol +", "Mute")), ("fix", ({"on": True}, {"on": False}))], "remote": [("press", ("Power", "Faster", "Light"))],
         "speaker": [("volume", (0, 1, 55, 100)), ("mute", (True, False)), ("sync", (True, False))], "orb": [("face", demo.FACES), ("dim", (True, False))], "smoke": [], "printer": [],
         "camera": [("sleep", (True, False))]}
TURN = [("look", v) for v in ({"pan": 20, "tilt": -12.345, "zoom": 2}, {"pan": -100}, {"tilt": 100}, {"zoom": 4}, {"zoom": 1}, {"pan": 3.125, "tilt": -3.375, "zoom": 1.5}, {"pan": 66.666, "zoom": 2.718})] + [("gimbal", "home"), ("gimbal", "set home"), ("gimbal", "home")]
WRONG = [(a, v) for a in ("power", "brightness", "kelvin", "color", "target", "mode", "volume", "mute", "sync", "sleep", "dim", "face", "press", "look", "gimbal", "fix", "toString", "", None)
         for v in (None, True, 0, 101, -1, "", "x", "#12345", [], {}, {"on": 1}, {"pan": 200}, {"zoom": 9}, {"pan": True}, {"pan": 1, "roll": 2}, {"target": 200}, {"mode": "dry"})]


def steps(*asks, wait=.5, each=True):
    """After every order the whole house is asked for, so a change nobody mentioned shows up too."""
    t, out = 0.0, []
    for a in asks:
        if isinstance(a, (int, float)):
            t += a
            continue
        t += wait
        out.append((t, *a))
        if each and a[1] is not None:
            out.append((t + .125, *HOME))
    return out


def any_order(rnd, ids):
    i = rnd.choice(ids)
    options = RIGHT[DEVICES[i]["kind"]] + ([("look", [v for a, v in TURN if a == "look"]), ("gimbal", ("home", "set home"))] if DEVICES[i].get("ptz") else [])
    if not options:
        return "api/picture?id=" + i, None
    do, values = rnd.choice(options)
    return tell(i, do, rnd.choice(values))


def tales():
    rnd = random.Random(488)
    touch = [x for x in DEVICES if RIGHT[DEVICES[x]["kind"]] or DEVICES[x].get("ptz")]
    byhand = {"theater": [tell("floor-lamp", "brightness", 44), tell("tv", "power", False)], "music": [tell("desk-lamp", "color", "#00ff00"), tell("desk-speaker", "mute", True), tell("bench-light", "power", False)],
              "privacy": [tell("living-room-cam", "sleep", False), tell("living-room-mic", "power", True), tell("lab-gimbal", "look", {"pan": 9})], "away": [tell("porch-light", "power", True), tell("window-ac", "power", True), tell("window-ac", "target", 70)],
              "fire": [tell("desk-fan", "power", True), tell("monitor-glow", "power", False), tell("floor-lamp", "color", "#3f7bff")]}
    pictures = [("api/picture?id=" + i, None) for i in [*DEVICES, "nobody", "constructor", ""]]
    timers = [ring("timer", seconds=s, label=x) for s, x in ((1, "Tea"), (3, "Egg"), (400, "Pasta"), (2.5, "  Rice "))]
    setup = ("api/setup", None)
    add = lambda *d: ("api/setup/add", {"devices": list(d)})                                                # noqa: E731
    change = lambda id, **m: ("api/setup/change", {"id": id, **m})                                          # noqa: E731
    choose = lambda **m: ("api/setup/modes", {"modes": m})                                                  # noqa: E731
    found = [dict(d, where="made up", added=False) for d in demo.MORE]
    ac = {"name": "Bedroom AC", "room": "Bedroom", "adapter": "demo", "kind": "ac", "start": {"on": False, "target": 70, "mode": "fan"}}
    pane = lambda id, **m: {"id": id, "type": "clock", "ref": "", "w": 1, "h": 1, **m}                      # noqa: E731
    layouts = [("api/layout", {"panes": p}) for p in (layout.default([{"kind": "light", "id": "floor-lamp"}]), [pane("a", w=4, h=6), pane("b", type="device", ref="tv")], [], None, "x", 7, [pane("a"), pane("a")], [pane("a", w=5)], [pane("a", h=7)],
               [pane("a", w=0)], [pane("a", w=1.5)], [pane("a", w=True)], [pane("a", type="nope")], [pane("a", ref=None)], [pane(3)], [{"id": "z", "type": "room", "w": 2, "h": 2}], [None], {"panes": 1})]
    out = {
        "nobody touches anything for two hours": [(float(t), *HOME) for t in range(1, 7200, 9)],
        "every device, everything it can do": steps(*[tell(i, do, v) for i, d in DEVICES.items() for do, values in RIGHT[d["kind"]] for v in values], *[tell("lab-gimbal", *x) for x in TURN], *[tell("window-ac", *x) for x in (("power", True), ("target", 70), ("mode", "heat"), ("target", 87))]),
        "every device, everything it can't": steps(*[tell(i, *w) for i in [of_kind(k)[0] for k in RIGHT] + ["lab-gimbal"] for w in WRONG], *[("api/command", b) for b in ({}, {"id": None}, {"id": 5, "do": "power"}, {"id": "nobody", "do": "power", "value": True}, {"id": "constructor", "do": "power", "value": True})], wait=.25, each=False) + [(4000.0, *HOME)],
        "the thermostat, all the way up and down": steps(tell("thermostat", "target", 75), *[x for _ in range(20) for x in (4, HOME)], tell("thermostat", "mode", "cool"), 5, HOME, tell("thermostat", "target", 66), *[x for _ in range(30) for x in (4, HOME)], tell("thermostat", "mode", "auto"), tell("thermostat", "target", 80), *[x for _ in range(50) for x in (4, HOME)], tell("thermostat", "mode", "off"), 30, HOME),
        "every picture, open, private, asleep": steps(*pictures, mode("privacy", True), *pictures, mode("privacy", False), *pictures, tell("lab-gimbal", "sleep", True), *pictures, 30, *pictures),
        "modes that don't exist, and ending what isn't on": steps(*[("api/mode", b) for b in ({}, {"name": "party", "on": True}, {"name": "fire"}, {"name": "fire", "on": 1}, {"name": "toString", "on": True}, {"name": None, "on": True})], *[mode(m, False) for m in modes.NAMES], *[mode(m, True) for m in modes.NAMES for _ in "ab"], ("api/nothing", None), ("api/nothing", {"a": 1}), ("api/command", None)),
        "timers, alarms, the bell": steps(*timers, 2, HOME, 2, HOME, *[x for _ in range(25) for x in (.25, HOME)], ring("stop", id=2), ring("snooze", id=3), ring("stop", id=4), ring("stop", id=99), ring("snooze", id=99), ring("remove", id=99), ring("remove", id=5), *[x for _ in range(70) for x in (9, HOME)],
            *[ring("alarm", **a) for a in ({"at": "22:30"}, {"at": "6:5", "days": [6, 0, 6], "label": "Early"}, {"at": "23:59", "days": [], "label": ""}, {"at": "00:00", "days": [5, 6]}, {"at": "24:00"}, {"at": "12:60"}, {"at": "noon"}, {"at": None}, {}, {"at": "7:00", "days": [7]}, {"at": "7:00", "days": "0"}, {"at": "7:00", "days": [True]}, {"at": "7:00", "label": 5}, {"at": "7:00", "label": "x" * 201})],
            *[ring("switch", id=i, on=v) for i in (1, 2, 3, 4) for v in (False, True, 1, None)], *[x for _ in range(160) for x in (29, HOME)], ring("snooze", id=2), *[x for _ in range(40) for x in (29, HOME)],
            *[ring("timer", seconds=s) for s in (0, .5, -1, None, True, "5", 366 * 86400, 366 * 86400 + 1, 1)], ring("timer", seconds=5, label=7), ring("timer", seconds=5, label="   "), ring("nope"), ring(None), ring("toString"), ("api/assist", {"x": 1})),
        "alarms through a whole weekend": steps(ring("alarm", at="07:30", days=[5, 6], label="Weekend"), ring("alarm", at="08:00", label="Once"), ring("timer", seconds=200000, label="Long"), *[x for _ in range(60 * 4) for x in (899.5, HOME)]),
        "a lamp, a camera and a plug taken away while modes are on": steps(tell("desk-fan", "power", True), mode("fire", True), 1, change("desk-lamp", remove=True), 2, HOME, change("desk-fan", remove=True), mode("fire", False), mode("privacy", True), change("yard", remove=True), change("back-yard-cam", remove=True), 25, HOME, mode("privacy", False), mode("theater", True), change("floor-lamp", remove=True), mode("away", True), mode("away", False)),
        "the shopping list": steps(*[ring("add", text=t) for t in ("Milk", "milk", " MILK ", "oat MILK", "Straße", "STRASSE", "ÉCLAIRS", "éclairs", "", "   ", "\u3000", "x" * 200, "x" * 201, "\U0001f95b" * 200, 5, None, "<b>eggs</b>")], ring("add"), *[ring("tick", id=i, done=d) for i in (1, 2, 4, 5, 6, 77, None, "1") for d in (True, False, 1, None)], ring("tick", id=1, done=True), ring("clear"), ring("add", text="Dish soap"), ring("tick", id=2, done=True), ring("clear"), ring("clear")),
        "Lab Dash": steps(*layouts, *layouts[::-1]),
        "Setup": steps(setup, ("api/setup/find", {"adapter": "demo", "address": None}), ("api/setup/find", {"adapter": "demo", "address": 5}), ("api/setup/find", {"adapter": "nobody"}), ("api/setup/find", {}), tell("desk-fan", "power", True), add(*found), setup, ("api/setup/find", {"adapter": "demo"}),
            add(ac), tell("bedroom-ac", "power", True), tell("bedroom-ac", "target", 65), tell("bedroom-ac", "mode", "fan"), add({**ac, "name": "Bedroom AC"}), add({**ac, "name": "  Spaced  Out! ", "room": "  "}), add({**ac, "name": "!!!"}), add({**ac, "name": "  "}), add({**ac, "kind": "toaster"}), add({**ac, "kind": "toString"}), add({"adapter": "demo", "name": "x"}), add(), add("x"), add({"name": 5}), ("api/setup/add", {}), ("api/setup/add", {"devices": "x"}),
            add({"name": "Den TV", "room": "Den", "adapter": "demo", "kind": "tv", "buttons": ["Input", "Netflix"]}, {"name": "Den TV", "room": "Den", "adapter": "demo", "kind": "remote", "buttons": []}), tell("den-tv", "press", "Netflix"), tell("den-tv", "press", "Mute"), tell("den-tv-2", "press", "Power"), *[("api/setup/infrared", b) for b in ({"do": "learn", "blaster": ""}, {"do": "learn"}, {"do": "try", "code": "nec 1 2"}, {"do": "sing"}, {"do": "learn", "blaster": 5}, {})],
            change("desk-fan", name="Big Fan", room="Den"), mode("fire", True), 1.25, HOME, mode("fire", False), change("soldering-station", remove=True), change("den-tv", name="  "), change("den-tv", room=5, name="Cinema"), change("nobody", name="x"), change("desk-lamp", remove=1), change("desk-lamp", remove=True), change("living-room-cam", plug="string-lights"), change("smoke-ear", plug="big-fan"), change("smoke-ear", plug="desk-fan"), choose(away={"plugs": ["desk-fan", "string-lights", "coffee-maker"]}, fire={"cut": ["desk-fan", "Coffee Maker"]}), tell("desk-fan", "power", True), tell("coffee-maker", "power", True), mode("away", True), mode("away", False), mode("fire", True), mode("fire", False),
            choose(theater={"room": "Desk"}), mode("theater", True), mode("theater", False), choose(theater={"room": "Den"}), mode("theater", True), change("den-tv", room="Attic"), choose(theater={"room": "Nowhere"}), mode("theater", False), *[("api/setup/modes", b) for b in ({}, {"modes": []}, {"modes": {"fire": []}}, {"modes": {"party": {}}}, {"modes": {"fire": {"burn": 1}}}, {"modes": {"fire": {"cut": "x"}}}, {"modes": {"fire": {"cut": ["nobody"]}}}, {"modes": {"theater": {"room": 3}}}, {"modes": {"music": {}}})],
            mode("privacy", True), add({**ac, "name": "Third"}), *[x for _ in range(12) for x in (4, HOME)], change("front-door-cam", remove=True), mode("privacy", False), mode("music", True), change("desk-speaker", remove=True), mode("music", False), setup),
        "a house with everything taken out of it": steps(*[x for n, i in enumerate(DEVICES) for x in (change(i, remove=True), *([mode(m, on) for m in modes.NAMES for on in (True, False)] if n % 4 == 3 or n > 23 else ()))], setup, ("api/setup/find", {"adapter": "demo"}), add(*found)),
    }
    for m in modes.NAMES:
        out["%s, on and off, by hand in between" % m] = steps(mode(m, True), 1, HOME, mode(m, False), HOME, mode(m, True), *byhand[m], 1, HOME, 25, HOME, mode(m, False), 1, HOME, mode(m, True), *[x for _ in range(40) for x in (.125, HOME)], tell("string-lights", "power", False), mode(m, True), mode(m, False), 6, HOME)
        for other in modes.NAMES:
            if other != m:
                out["%s, then %s" % (m, other)] = steps(tell("desk-fan", "power", True), tell("soldering-station", "power", True), mode(m, True), .875, *byhand[m][:1], mode(other, True), 1.5, *byhand[other][:1], HOME, mode(m, False), .25, HOME, mode(other, False), HOME, 21, HOME)
    for n in range(12):
        asks = []
        for _ in range(170):
            x = rnd.random()
            asks += [rnd.choice([0, 0, .125, .375, 1, 2.5, 7, 21])] + [mode(rnd.choice(modes.NAMES), rnd.random() < .6) if x < .22 else ring(rnd.choice(["stop", "snooze", "remove", "switch"]), id=rnd.randint(1, 5), on=rnd.random() < .5) if x < .27 else ring("timer", seconds=rnd.randint(1, 40)) if x < .31
                     else change(rnd.choice(["desk-lamp", "desk-fan", "floor-lamp", "lab-gimbal"]), name=rnd.choice(["Lamp", "Fan", "Thing"])) if x < .33 else any_order(rnd, touch)]
        out["mashing buttons %d" % n] = steps(*asks)
    return out


def real(asks, tmp):
    """The demo server, started the way python3 -m spark_home --demo starts it. In a process of its own, so several stories run at once."""
    os.environ["TZ"] = ZONE
    time.tzset()
    clock, files = Clock(), {hashlib.sha256(f.read_bytes()).digest(): f.stem for f in demo.PICTURES.glob("*.jpg")}
    folder = Path(tempfile.mkdtemp(dir=tmp)) / ".spark-os"
    with ExitStack() as on:
        for m in (base, demo, modes, assist):
            on.enter_context(mock.patch.object(m, "threading", clock.names))
        for m in (demo, modes, assist):
            on.enter_context(mock.patch.object(m, "time", clock.time))
        on.enter_context(mock.patch.object(demo, "random", Dice()))
        on.enter_context(mock.patch.object(os, "fsync", lambda f: None))
        on.enter_context(mock.patch.object(hub.Path, "home", lambda: folder.parent))
        on.enter_context(mock.patch("builtins.print"))
        on.enter_context(mock.patch.object(http.server.BaseHTTPRequestHandler, "disable_nagle_algorithm", True))      # or every answer waits 40 ms
        home = hub.Home(folder, demo=True)
        srv = web.start(main.build(home), argparse.Namespace(port=0, lan=False, host_name=[], demo=True), folder)
        home.begin()
        threading.Thread(target=srv.serve_forever, args=(.01,), daemon=True).start()
        line, got = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20), []
        try:
            for at, path, body in asks:
                clock.until(at)
                line.request("GET" if body is None else "POST", "/" + path, None if body is None else json.dumps(body), {"X-Spark": "1"})
                r = line.getresponse()
                data = r.read()
                got.append([r.status, {"picture": files[hashlib.sha256(data).digest()]} if r.headers["Content-Type"].startswith("image/") else json.loads(data)])
                clock.until(at)
                if r.status != 200:
                    line.close()                         # the server hangs up after a no
        finally:
            line.close()
            srv.shutdown()
            srv.server_close()
            home.stop()
            clock.until(clock.now)
    return got


@unittest.skipUnless(build, "needs Pillow")
class WebDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = build.build(Path(cls.tmp.name) / "home")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def both(self, asks):
        tmp = Path(self.tmp.name)
        asks = [[(T0 + t, path, body) for t, path, body in a] for a in asks]
        (tmp / "asks.json").write_text(json.dumps(asks))
        (tmp / "run.js").write_text(RUN)
        page = subprocess.Popen([NODE, str(tmp / "run.js"), str(self.out / "app.js"), str(tmp / "asks.json"), str(tmp / "got.json")], env={**os.environ, "TZ": ZONE})
        with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
            wanted = list(pool.map(real, asks, [str(tmp)] * len(asks)))
        self.assertEqual(page.wait(120), 0)
        return asks, wanted, json.loads((tmp / "got.json").read_text())

    @unittest.skipUnless(NODE and hasattr(time, "tzset"), "needs node, on a Mac or Linux")
    def test_same_answers_as_the_server(self):
        stories = tales()
        asks, wanted, got = self.both(stories.values())
        n, orders, different, codes, seen, started = 0, 0, [], {}, set(), {m: [0, 0] for m in modes.NAMES}
        for name, a, want, have in zip(stories, asks, wanted, got):
            self.assertEqual(len(want), len(have))
            for ask, w, g in zip(a, want, have):
                n += 1
                orders += ask[2] is not None
                codes[w[0]] = codes.get(w[0], 0) + 1
                seen.update([w[1].get("error")] + [f["error"] for f in w[1].get("failed", [])])
                if ask[1] == "api/mode" and w[0] == 200:
                    started[ask[2]["name"]][0 if ask[2]["on"] else 1] += 1
                if w != g:
                    different.append("%s, %.3f s in: %s\n  server %s\n  page   %s" % (name, ask[0] - T0, ask[1:], *(json.dumps(x)[:3000] for x in (w, g))))
        if os.environ.get("TELL"):
            print("\n\n".join(different[:int(os.environ["TELL"])]), codes, started)
        self.assertEqual(len(different), 0, "%d of %d answers differ. The first: %s" % (len(different), n, different[:1]))
        self.assertEqual(set(codes), {200, 400, 404, 502, 503})
        self.assertLessEqual({"no such device", "it is asleep, wake it first", "it is off, turn it on first", "privacy mode is on, end it first", "fire mode is on, end it first", "Error: no such device", "that one is gone already", "theater needs a light or a TV"}, seen)
        self.assertTrue(all(min(x) > 20 for x in started.values()), started)
        print("%d answers compared, %d of them orders, all the same" % (n, orders), end=" ", flush=True)

    @unittest.skipUnless(NODE and hasattr(time, "tzset"), "needs node, on a Mac or Linux")
    def test_after_a_long_sleep(self):
        """A page that slept for hours skips most of them. Only the count of changes may differ then, and the page never looks at it."""
        asks, wanted, got = self.both([steps(tell("thermostat", "target", 80), mode(m, True), ring("timer", seconds=900), ring("timer", seconds=20000, label="Roast"), 20050, HOME, 9 * 3600, HOME, tell("tv", "power", True), mode(m, False), HOME) for m in modes.NAMES])
        for a, want, have in zip(asks, wanted, got):
            self.assertEqual(len(want), len(have))
            for ask, w, g in zip(a, want, have):
                self.assertEqual({**w[1], "rev": 0}, {**g[1], "rev": 0}, ask)

    def test_what_it_promises(self):
        page, app, css = ((self.out / f).read_text(encoding="utf-8") for f in ("index.html", "app.js", "style.css"))
        self.assertIn(build.SAY, page)
        self.assertIn("connect-src 'none'", page)
        self.assertIn("This calls nobody", app)
        self.assertIn("Nobody has tried this app with a real bulb", page)
        self.assertIn("It is no fire alarm", page)
        self.assertNotRegex(page + app + css, r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
        self.assertEqual(set(re.findall(r'(?:src|href)="(https?://[^"#]+)', page)), {build.URL, build.REPO})
        self.assertEqual(modes.BEAT, 1.0)
        self.assertEqual({f.stem for f in (self.out / "cams").iterdir()}, set(demo.SCENES))
        self.assertLess(sum(f.stat().st_size for f in self.out.rglob("*") if f.is_file()), 1_000_000)


if __name__ == "__main__":
    unittest.main()
