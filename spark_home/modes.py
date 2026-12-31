"""House modes: one tap for many devices, and one tap back.

    theater   one room: lamps go down to a warm glow, every other light goes out, TV and receiver come on
    music     lamps take colors, other lights go down, every speaker joins one group and plays in step. Volumes stay where you left them
    away      lights, TV and air conditioner off, plus the plugs you chose
    privacy   cameras and microphones off, checked again until each one is. The smoke alarm ear always stays on
    fire      cuts the plugs you chose, then every light swells between full and low, once a second at most, until you end it

Theater, music and away replace each other. Privacy and fire are on top of them and of each other. Ending a mode puts back what it
changed, except what somebody changed by hand in the meantime. Plugs cut by fire stay off: a person has to look first.

What is on is kept in modes.json, so privacy survives a restart. Your choices are under modes: in home.yaml."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .adapters.base import BadCommand, clean
from .config import write
from .safe import DeviceError

NAMES = ("theater", "music", "privacy", "away", "fire")
SCENES = ("theater", "music", "away")
CHOICES = {"theater": {"room": str}, "music": {}, "privacy": {}, "away": {"plugs": list}, "fire": {"cut": list}}
GLOW, WARM = 10, "#ff8a3c"                                   # percent and color of a lamp in theater
PARTY = ("#7a3cff", "#ff3c9e", "#1fb6ff", "#ff7a2a")
AGAIN = 20                                                   # seconds between two checks that privacy really holds
BEAT = 1.0                                                   # seconds per swell. Faster flashing can harm people with photosensitive epilepsy
KEYS = {"power": "on", "brightness": "brightness", "kelvin": "kelvin", "color": "rgb", "mute": "mute", "sleep": "asleep", "sync": "group"}


def wrong(modes, devices):
    """What is wrong with modes: in home.yaml, or ""."""
    if not isinstance(modes, dict):
        return "modes: holds one group per mode"
    known = {x for d in devices for x in (d["id"], d["name"])}
    for name, m in modes.items():
        if name not in NAMES or not isinstance(m or {}, dict):
            return "modes: is one of " + ", ".join(NAMES)
        for k, v in (m or {}).items():
            kind = CHOICES[name].get(k)
            if not kind or not isinstance(v, kind):
                return "modes: %s doesn't know %s" % (name, k) if not kind else "modes: %s: %s should be a %s" % (name, k, "list" if kind is list else "name")
            for x in v if kind is list else ():
                if x not in known:
                    return 'modes: %s: there is no device "%s"' % (name, x)
    return ""


class Modes:
    def __init__(self, home):
        self.home, self.file = home, home.folder / "modes.json"
        self.turn, self.fire_turn, self.work = threading.RLock(), threading.RLock(), ThreadPoolExecutor(16, "mode")
        self.stopped, self.wake, self.checked = threading.Event(), threading.Event(), False
        try:
            if home.demo:                                    # the made-up devices start fresh each time, so the modes do too
                raise ValueError
            on = json.loads(self.file.read_text(encoding="utf-8"))["on"]
            self.on = {k: {"before": {}, "after": {}, "failed": [], **v} for k, v in on.items() if k in NAMES}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.on = {}

    def begin(self):
        threading.Thread(target=self.hold, daemon=True).start()
        threading.Thread(target=self.swell, daemon=True).start()

    def stop(self):
        self.stopped.set()
        self.wake.set()

    def save(self):
        write(self.file, json.dumps({"on": self.on}))

    # ---- the devices ----
    def all(self, *kinds):
        """[(id, kind, can, state, settings)] of everything, or of these kinds."""
        out = []
        for d in self.home.conf["devices"]:
            a = self.home.running.get(d["adapter"])
            if a and d["id"] in a.devices and (not kinds or a.kind(d["id"]) in kinds):
                out.append((d["id"], a.kind(d["id"]), a.can(d["id"]), a.state(d["id"]), d))
        return out

    def choice(self, mode, key):
        """Ids of the devices somebody chose, by id or by name."""
        names = {d["name"]: d["id"] for d in self.home.conf["devices"]}
        ids = set(names.values())
        return [x if x in ids else names[x] for x in ((self.home.conf.get("modes") or {}).get(mode) or {}).get(key) or [] if x in ids or x in names]

    def keep(self):
        """Plugs that feed a smoke alarm ear. No mode and no "all off" touches them."""
        ears = [str(d["plug"]) for i, k, c, s, d in self.all("smoke") if d.get("plug")]
        return {d["id"] for d in self.home.conf["devices"] if d["id"] in ears or d["name"] in ears}

    def feeds(self, d):
        """The id of the plug a camera hangs on, as plug: says in its settings."""
        return next((x["id"] for x in self.home.conf["devices"] if d.get("plug") and d["plug"] in (x["id"], x["name"])), None)

    def room(self):
        chosen = ((self.home.conf.get("modes") or {}).get("theater") or {}).get("room")
        rooms = [d["room"] for i, k, c, s, d in self.all("tv", "light")]
        return chosen if chosen in rooms else next((d["room"] for i, k, c, s, d in self.all("tv")), rooms[0] if rooms else None)

    # ---- the plans: [(id, [(action, value), ...])] ----
    def plan(self, mode):
        out = []
        if mode == "theater":
            for i, k, can, s, d in self.all("light", "tv"):
                if d["room"] != self.room():
                    continue
                if k == "tv":
                    out += [(i, [("power", True)])] if can.get("power") else []
                elif can.get("color"):
                    out.append((i, [("color", WARM), ("brightness", GLOW)]))
                else:
                    out.append((i, [("power", False)]))
        elif mode == "music":
            for n, (i, k, can, s, d) in enumerate(self.all("light")):
                if can.get("color"):
                    out.append((i, [("color", PARTY[n % len(PARTY)]), ("brightness", 55)]))
                elif can.get("brightness") and s.get("on"):
                    out.append((i, [("brightness", 25)]))
            for n, (i, k, can, s, d) in enumerate(self.all("speaker")):
                out.append((i, [("mute", False)] + ([("sync", True)] if n == 0 else [])))
        elif mode == "away":
            out = [(i, [("power", False)]) for i, k, can, s, d in self.all("light", "tv", "ac") if can.get("power")] + [(i, [("power", False)]) for i in self.choice("away", "plugs")]
        elif mode == "privacy":
            for i, k, can, s, d in self.all("camera", "mic"):
                if k == "mic":
                    out.append((i, [("power", False)]))
                elif can.get("sleep") or can.get("ptz"):
                    out.append((i, [("sleep", True)]))
                elif self.feeds(d):
                    out.append((self.feeds(d), [("power", False)]))
        elif mode == "fire":
            out = [(i, [("power", False)]) for i in self.choice("fire", "cut")]
        keep = self.keep()
        return [(i, steps) for i, steps in dict(out).items() if i not in keep]

    def ready(self, mode):
        """"" when this mode has something to do, or why it doesn't."""
        if mode in self.on:
            return ""
        if mode == "theater":
            return "" if self.room() else "needs a light or a TV"
        if mode == "music":
            return "" if self.all("speaker") or any(c.get("color") or c.get("brightness") for i, k, c, s, d in self.all("light")) else "needs a light or a speaker"
        if mode == "privacy":
            return "" if self.all("camera", "mic") else "needs a camera or a microphone"
        if mode == "fire":
            return "" if self.all("light") or self.choice("fire", "cut") else "needs a light, or a plug to cut"
        return "" if self.all("light", "tv", "ac") or self.choice("away", "plugs") else "needs a light, a TV or an air conditioner"

    # ---- doing it ----
    def tell(self, i, steps):
        """All steps of one device, in order. Returns the error, or None."""
        try:
            a = self.home.of(i)
            for action, value in steps:
                a.command(i, action, clean(a.can(i), action, value))
        except (BadCommand, DeviceError) as e:
            return str(e)
        except Exception as e:                               # one odd device must not stop the others
            return "%s: %s" % (type(e).__name__, e)
        return None

    def run(self, plan):
        """Every device at once. Returns [{"id", "name", "error"}] of those that didn't."""
        names = {d["id"]: d["name"] for d in self.home.conf["devices"]}
        jobs = [(i, self.work.submit(self.tell, i, steps)) for i, steps in plan]
        return [{"id": i, "name": names.get(i, i), "error": j.result()} for i, j in jobs if j.result()]

    def parts(self, i, steps):
        """The pieces of a device's state that these steps change."""
        try:
            s = self.home.of(i).state(i)
        except Exception:                                    # it was removed meanwhile
            return {}
        keys = {KEYS[a] for a, _ in steps if a in KEYS}
        keys |= {"on", "brightness", "kelvin", "rgb"} & set(s) if keys & {"brightness", "kelvin", "rgb"} else set()
        return {k: s.get(k) for k in keys - {"group"}}

    @staticmethod
    def back(old):
        """The steps that put this state back."""
        out = [("color", old["rgb"])] if old.get("rgb") else [("kelvin", old["kelvin"])] if old.get("kelvin") else []
        out += [("brightness", old["brightness"])] if old.get("brightness") else []
        out += [("mute", old["mute"])] if isinstance(old.get("mute"), bool) else []
        out += [("sleep", old["asleep"])] if isinstance(old.get("asleep"), bool) else []
        if isinstance(old.get("on"), bool) and not (out and old["on"]):      # setting a brightness switches a lamp on already
            out.append(("power", old["on"]))
        return out

    def start(self, mode, by=""):
        why = self.ready(mode)
        if why:
            raise BadCommand("%s %s" % (mode, why))
        if mode == "fire":
            with self.fire_turn:
                if "fire" in self.on:
                    return self.on["fire"]["failed"]
                lights = {i: self.parts(i, [("brightness", 1)]) for i, k, c, s, d in self.all("light")}
                mine = self.on["fire"] = {"since": time.time(), "before": lights, "after": {}, "failed": [], "cut": self.choice("fire", "cut")}
                self.save()
            self.wake.set()                                  # the lights start now; a plug that is slow to answer holds up nobody
            self.home.changed()
            mine["failed"] = self.run(self.plan("fire"))
            self.home.changed()
            return mine["failed"]
        with self.turn:
            if mode in self.on:
                return self.on[mode]["failed"]
            if mode in SCENES and "fire" in self.on:
                raise BadCommand("fire mode is on, end it first")
            plan, before = self.plan(mode), {}
            for old in [m for m in SCENES if m in self.on] if mode in SCENES else []:      # from one scene to the next: remember what was before both
                gone = self.on.pop(old)
                before = {i: b for i, b in gone["before"].items() if self.parts(i, self.back(b)) == gone["after"].get(i)}
                mine = {i for i, _ in plan}
                self.run([(i, self.back(b)) for i, b in before.items() if i not in mine])
            before = {i: before.get(i) or self.parts(i, steps) for i, steps in plan}
            self.on[mode] = {"since": time.time(), "before": before, "after": {}, "failed": []}
            self.save()                                      # first the promise, then the work: a crash in between must not forget privacy
            self.home.changed()
            self.on[mode]["failed"] = self.run(plan)
            self.on[mode]["after"] = {i: self.parts(i, self.back(before[i])) for i, _ in plan}
            self.save()
            self.home.changed()
            return self.on[mode]["failed"]

    def end(self, mode):
        with self.fire_turn if mode == "fire" else self.turn:
            was = self.on.pop(mode, None)
            if not was:
                return []
            self.save()
            self.home.changed()
            if mode == "fire":
                failed = self.run([(i, self.back(b)) for i, b in was["before"].items()])
            else:
                failed = self.run([(i, self.back(b)) for i, b in was["before"].items() if b and (i in {f["id"] for f in was["failed"]} or self.parts(i, self.back(b)) == was["after"].get(i))])
            self.home.changed()
            return failed

    # ---- in the background ----
    def hold(self):
        """Privacy is a promise: whatever is still on, or came back on, is told again."""
        while not self.stopped.wait(AGAIN if self.checked else 3):
            self.check()
            self.checked = True

    def check(self):
        with self.turn:
            m = self.on.get("privacy")
            if not m:
                return
            loose = [(i, steps) for i, steps in self.plan("privacy") if self.parts(i, steps) != {KEYS[a]: v for a, v in steps}]
            failed = self.run(loose)
            if failed != m["failed"]:
                m["failed"] = failed
                self.home.changed()

    def swell(self):
        while not self.stopped.is_set():
            if "fire" not in self.on:
                self.wake.wait(5)
                self.wake.clear()
                continue
            for bright in (100, 30):                         # never dark: you have to find your way out
                if "fire" not in self.on or self.stopped.is_set():
                    break
                t = time.time()
                plan = [(i, ([("color", "#ff2a1a")] if c.get("color") else []) + ([("brightness", bright)] if c.get("brightness") else [("power", True)])) for i, k, c, s, d in self.all("light")]
                with self.fire_turn:
                    if "fire" in self.on:
                        self.run(plan)
                self.stopped.wait(max(0.05, BEAT / 2 - (time.time() - t)))

    # ---- what the page shows ----
    def private(self):
        return "privacy" in self.on

    def view(self):
        out = [{"name": n, "on": n in self.on, "ready": not self.ready(n), "why": self.ready(n), "failed": self.on.get(n, {}).get("failed", [])} for n in NAMES]
        facts = {}
        cams, feeds = self.all("camera"), {i: s for i, k, c, s, d in self.all("plug")}
        off = [d["name"] for i, k, c, s, d in cams if s.get("asleep") or self.feeds(d) and not feeds.get(self.feeds(d), {}).get("on", True)]
        facts["cameras"], facts["off"] = len(cams), len(off)
        facts["hidden"] = [d["name"] for i, k, c, s, d in cams if d["name"] not in off]      # only this app looks away; the camera itself is still on
        mics = self.all("mic")
        facts["mics"], facts["mics_off"] = len(mics), len([1 for m in mics if m[3].get("on") is False and m[3].get("online")])
        facts["ears"] = [{"name": d["name"], "listening": bool(s.get("online") and s.get("listening")), "alarm": bool(s.get("alarm"))} for i, k, c, s, d in self.all("smoke")]
        facts["cut"] = len([i for i in self.on.get("fire", {}).get("cut", []) if not feeds.get(i, {}).get("on", True)])
        return {"list": out, "facts": facts, "room": self.room(), "chosen": {"away": self.choice("away", "plugs"), "fire": self.choice("fire", "cut")}, "keep": sorted(self.keep())}
