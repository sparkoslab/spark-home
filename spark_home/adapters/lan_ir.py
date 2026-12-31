"""Air conditioners, TVs and receivers that only know their own remote, through an infrared blaster on your network (spark_home/ir.py).

    type: ac        codes: Power (or On and Off), Warmer, Cooler, and Cool, Fan, Heat ... or one Mode button that steps through modes:
    type: tv        codes: Power (or On and Off) and any other buttons. Also right for a receiver or a sound bar
    type: remote    just buttons

Infrared is one way. What the page shows is what was sent last, kept in infrared.json so a restart doesn't forget it. When somebody used
the old remote, "fix" sets it right without sending anything."""
import json
import threading
import time

from .. import ir, safe
from ..config import write
from ..safe import DeviceError
from .base import Adapter

MODES = ("cool", "fan", "heat", "dry", "auto")
GAP = 0.3                                                    # seconds between two presses. Most remotes repeat about every 0.11 s, so this reads as separate presses
TURNS = {}                                                   # one press at a time per blaster, or two codes would mix in the air


class LanIr(Adapter):
    NAME, LABEL = "lan_ir", "Infrared"

    def __init__(self, *a):
        super().__init__(*a)
        for i, d in self.devices.items():
            self.states[i] = {"online": True, "error": "", **({"on": False} if self.power(d) else {}),
                              **({"target": 72, "mode": self.modes(d)[0] if self.modes(d) else "cool"} if d["type"] == "ac" else {"last": None}), **(d.get("start") or {})}

    def start(self):
        try:
            kept = json.loads((self.folder / "infrared.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            kept = {}
        for i in self.devices:
            if isinstance(kept.get(i), dict):
                self.set(i, **{k: v for k, v in kept[i].items() if k in self.states[i]})

    def remember(self, i, **new):
        self.set(i, online=True, error="", **new)
        if self.folder:
            with self.lock:
                write(self.folder / "infrared.json", json.dumps({n: {k: s[k] for k in ("on", "target", "mode") if k in s} for n, s in self.states.items()}))

    # ---- what the codes make possible ----
    @staticmethod
    def power(d):
        c = d["codes"]
        return "Power" in c or "On" in c and "Off" in c

    @staticmethod
    def modes(d):
        c = {k.lower() for k in d["codes"]}
        return list(d.get("modes") or []) if "mode" in c else [m for m in MODES if m in c]

    def kind(self, i):
        return self.devices[i]["type"]

    def can(self, i):
        d = self.devices[i]
        if d["type"] == "ac":
            return {"power": True, "fix": True, **({"target": d.get("range") or [60, 86]} if {"Warmer", "Cooler"} <= set(d["codes"]) else {}), **({"modes": self.modes(d)} if self.modes(d) else {})}
        power = self.power(d) and d["type"] == "tv"
        return {**({"power": True, "fix": True} if power else {}), "buttons": [b for b in d["codes"] if not (power and b in ("Power", "On", "Off"))]}

    # ---- sending ----
    def press(self, i, name):
        d = self.devices[i]
        code = next(v for k, v in d["codes"].items() if k.lower() == name.lower())
        with TURNS.setdefault(d.get("blaster"), threading.Lock()):
            ir.send(d.get("blaster"), code, d.get("sender", "IR"), allow_internet=self.options.get("allow_internet") is True)
            time.sleep(GAP)

    def command(self, i, action, value):
        d, s = self.devices[i], self.state(i)
        try:
            if action == "fix":
                return self.remember(i, **value)
            if action == "power":
                if "On" in d["codes"] and "Off" in d["codes"]:
                    self.press(i, "On" if value else "Off")  # says what it means, so it is safe to send again
                elif value != s["on"]:
                    self.press(i, "Power")
                return self.remember(i, on=value)
            if action in ("target", "mode") and not s["on"]:
                raise DeviceError("it is off, turn it on first")
            if action == "target":
                while s["target"] != value:                  # one press, one degree, and each one is remembered as it goes out
                    up = value > s["target"]
                    self.press(i, "Warmer" if up else "Cooler")
                    s["target"] += 1 if up else -1
                    self.remember(i, target=s["target"])
                return None
            if action == "mode":
                steps = self.modes(d)
                if any(k.lower() == value for k in d["codes"]):
                    self.press(i, value)
                else:
                    for _ in range((steps.index(value) - steps.index(s["mode"])) % len(steps)):
                        self.press(i, "Mode")
                return self.remember(i, mode=value)
            self.press(i, value)
            self.remember(i, last=value)
        except DeviceError as e:
            self.set(i, error=str(e))
            raise

    # ---- Setup ----
    @classmethod
    def wrong(cls, d):
        if d.get("type") not in ("ac", "tv", "remote"):
            return "type is one of ac, tv, remote"
        codes = d.get("codes")
        if not isinstance(codes, dict) or not codes:
            return "codes: is a list of pairs, a button and its code"
        for name, code in codes.items():
            try:
                ir.check(code)
            except (ir.CodeError, DeviceError) as e:
                return "%s: %s" % (name, e)
        if d.get("blaster"):
            try:
                safe.split(d["blaster"])
            except DeviceError as e:
                return "blaster " + str(e)
        elif any(not c.strip().startswith("http") for c in codes.values()):
            return "needs blaster, the address of your infrared blaster"
        if d["type"] == "ac":
            r = d.get("range", [60, 86])
            if not cls.power(d):
                return "an air conditioner needs a Power code, or On and Off"
            if not (isinstance(r, list) and len(r) == 2 and all(type(x) is int for x in r) and r[0] < r[1]):
                return "range is the lowest and highest temperature, like [60, 86]"
            if "mode" in {k.lower() for k in codes} and not (isinstance(d.get("modes"), list) and d["modes"] and all(m in MODES for m in d["modes"])):
                return "a Mode button needs modes, the order it steps through, like [cool, fan, heat]"
        s = d.get("start") or {}
        if not isinstance(s, dict) or not set(s) <= {"on", "target", "mode"} or not isinstance(s.get("on", False), bool) or type(s.get("target", 1)) is not int or s.get("mode", "cool") not in MODES:
            return "start is what it shows now, like {on: false, target: 72, mode: cool}, one per line"
        return ""
