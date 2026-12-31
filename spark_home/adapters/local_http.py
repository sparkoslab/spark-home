"""Anything on your own network that answers at a web address:

    type: camera    a still picture (url), or a Frigate camera (url of Frigate + camera: its name there)
    type: printer   the Spark Printer app
    type: orb       the example server of Spark Orb V1
    type: buttons   one address per button, opened with POST: infrared blasters, webhooks, your own scripts
    type: bridge    your own small program for a light, plug, thermostat, microphone or smoke alarm ear (docs/ADAPTERS.md)

A camera can have off: and on:, two addresses that really switch it off and on, or plug:, the smart plug it hangs on. Privacy mode uses them.

Internet addresses are refused on every single request, see safe.py."""
import json
import re
import threading
import time
import urllib.parse

from .. import safe
from ..safe import DeviceError
from .base import Adapter

LOOK = 5                                                     # seconds between two looks at a printer or bridge
LOOK_CAMERA = 30                                             # a camera nobody watches is only asked whether it is still there
FRESH = 0.5                                                  # several open pages share one picture this long
FACES = ["sphere", "sun", "earth", "moon", "blackhole", "nebula", "plasma", "eye", "zodiac", "world", "hub", "sky", "globe", "music", "album", "movie", "timers"]
BRIDGE = {"light": {"power": True, "brightness": [1, 100]}, "plug": {"power": True}, "climate": {"target": [50, 90], "modes": ["off", "heat", "cool", "auto"]}, "mic": {"power": True}, "smoke": {}}
NEEDS = {"camera": "url", "printer": "url", "orb": "url", "bridge": "url", "buttons": "buttons"}
STATE = {"on": bool, "brightness": (int, float), "kelvin": (int, float), "rgb": str, "watts": (int, float), "temp": (int, float), "target": (int, float), "mode": str, "listening": bool, "alarm": bool}


def is_jpeg(b):
    return b[:2] == b"\xff\xd8" or b[:4] == b"\x89PNG"


class LocalHttp(Adapter):
    NAME, LABEL, BY_ADDRESS = "local_http", "On my network", True

    def __init__(self, *a):
        super().__init__(*a)
        self.frames, self.busy = {}, {i: threading.Lock() for i in self.devices}

    def start(self):
        for i, d in self.devices.items():
            if d["type"] in ("orb", "buttons"):              # these never report back, so there is nothing to watch
                self.set(i, online=True, **({"face": None, "dim": False} if d["type"] == "orb" else {"last": None}))
            else:
                threading.Thread(target=self.watch, args=(i,), daemon=True).start()

    def watch(self, i):
        d = self.devices[i]
        while True:
            try:
                if d["type"] == "camera" and self.state(i).get("asleep"):
                    pass                                     # it was switched off on purpose, so nobody asks it for a picture
                elif d["type"] == "camera":
                    self.picture(i, LOOK_CAMERA)
                    if d.get("camera"):
                        self.set(i, rec=self.records(i))
                elif d["type"] == "printer":
                    self.set(i, online=True, error="", **self.printer(self.json(i, "/api/status")))
                else:
                    self.bridge(i, self.json(i))
            except DeviceError as e:
                self.set(i, online=False, error=str(e))
            except Exception as e:                           # an answer in a new shape must not end this thread: the page would show old news as live
                self.set(i, online=False, error="it sent an answer this app doesn't understand (%s)" % type(e).__name__)
            if self.stopped.wait(LOOK_CAMERA if d["type"] == "camera" else LOOK):
                return

    # ---- asking ----
    def how(self, i, **kw):
        d = self.devices[i]
        head = {"X-Spark": "1"}
        if d.get("key") and d["type"] in ("orb", "bridge", "buttons"):
            head["Authorization"] = "Bearer " + str(d["key"])
        elif d.get("key"):                                   # the Spark apps take their key as a cookie
            head["Cookie"] = "key=" + str(d["key"])
        return {"headers": head, "allow_internet": self.options.get("allow_internet") is True, "self_signed": d.get("self_signed") is True, **kw}

    def json(self, i, path="", **kw):
        d = self.devices[i]
        return safe.ask_json(d["url"].rstrip("/") + path if path else d["url"], **self.how(i, **kw))

    # ---- what comes back ----
    @staticmethod
    def printer(j):
        f = lambda t: round(t[0] * 9 / 5 + 32) if isinstance(t, list) and t and isinstance(t[0], (int, float)) else None      # noqa: E731
        temps = j.get("temps") or {}
        if not j.get("online", True):
            raise DeviceError("the printer app can't reach the printer")
        busy = j.get("state") in ("printing", "paused", "preparing")
        return {"stage": str(j.get("stage") or j.get("state") or "Connecting").capitalize(), "job": str(j.get("job") or ""), "percent": j.get("percent") if busy else None,
                "minutes": j.get("minutes"), "layer": j.get("layer") if busy else None, "layers": j.get("layers"), "nozzle": f(temps.get("nozzle")), "bed": f(temps.get("bed"))}

    def bridge(self, i, j):
        if "rgb" in j and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(j["rgb"])):
            j = {**j, "rgb": None}
        self.set(i, online=True, error="", **{k: j[k] for k, t in STATE.items() if isinstance(j.get(k), t) and (t is bool or not isinstance(j[k], bool))})

    def records(self, i):
        """Is Frigate set to record this camera? The page only says REC when it is."""
        try:
            return self.json(i, "/api/config")["cameras"][self.devices[i]["camera"]]["record"]["enabled"] is True
        except (DeviceError, KeyError, TypeError):
            return False

    def picture(self, i, fresh=FRESH):
        d = self.devices[i]
        if self.state(i).get("asleep"):
            raise DeviceError("this camera is off")
        with self.busy[i]:
            at, jpeg = self.frames.get(i, (0, b""))
            if time.time() - at < fresh:
                return jpeg
            base = d["url"].rstrip("/")
            url = base + "/api/%s/latest.jpg" % urllib.parse.quote(str(d["camera"]), safe="") if d.get("camera") else base + "/api/camera.jpg" if d["type"] == "printer" else d["url"]
            try:
                jpeg = safe.ask(url, **self.how(i))[1]
                if not is_jpeg(jpeg):
                    raise DeviceError("that address doesn't give a still picture")
            except DeviceError as e:
                if d["type"] == "camera":
                    self.set(i, online=False, error=str(e))
                raise
            self.frames[i] = (time.time(), jpeg)
        if d["type"] == "camera":
            self.set(i, online=True, error="")
        return jpeg

    # ---- called by the app ----
    def kind(self, i):
        d = self.devices[i]
        return {"buttons": "remote", "bridge": d.get("kind")}.get(d["type"], d["type"])

    def can(self, i):
        d = self.devices[i]
        if d["type"] == "bridge":
            return d.get("can") or BRIDGE[d["kind"]]
        return {"orb": {"faces": FACES, "dim": True}, "buttons": {"buttons": list(d.get("buttons") or {})}}.get(d["type"], {"picture": True, **({"sleep": True} if d.get("off") and d.get("on") else {})})

    def command(self, i, action, value):
        d = self.devices[i]
        try:
            if d["type"] == "buttons":
                safe.ask(d["buttons"][value], **self.how(i, method="POST", body={"button": value}))
                return self.set(i, online=True, error="", last=value)
            if d["type"] == "camera":
                safe.ask(d["off" if value else "on"], **self.how(i, method="POST", body={}))
                self.frames.pop(i, None)
                return self.set(i, error="", asleep=value, **({"rec": False} if value else {}))
            if d["type"] == "orb":
                rooms = {"rooms": d["rooms"]} if d.get("rooms") else {}
                body = {"t": "cfg", "face": value, **rooms} if action == "face" else {"t": "sleep", "on": value, **rooms}
                if self.json(i, "/push", method="POST", body=body).get("sent_to") == 0:
                    raise DeviceError("the orb server is up, but no orb is connected to it")
                return self.set(i, online=True, error="", **{action: value})
            self.bridge(i, self.json(i, method="POST", body={"action": action, "value": value}))
        except DeviceError as e:
            self.set(i, error=str(e), **({"online": False} if d["type"] == "bridge" else {}))
            raise

    # ---- Setup ----
    @classmethod
    def wrong(cls, d):
        need = NEEDS.get(d.get("type"))
        if not need:
            return "type is one of " + ", ".join(NEEDS)
        if not d.get(need):
            return "needs " + need
        if need == "buttons" and not isinstance(d["buttons"], dict):
            return "buttons: is a list of pairs, a label and its address"
        if d["type"] == "bridge" and d.get("kind") not in BRIDGE:
            return "kind is one of " + ", ".join(BRIDGE)
        if d["type"] == "bridge" and d.get("can") is not None and not cls.can_ok(d["can"]):
            return "can: is written like this: {power: true, brightness: [1, 100]}, one per line"
        if d.get("key") is not None and re.search(r"[\x00-\x20;\x7f-\U0010ffff]", str(d["key"])):
            return "the key has a character in it that keys don't have"
        try:
            for url in d["buttons"].values() if need == "buttons" else [d["url"]] + [d[k] for k in ("off", "on") if d["type"] == "camera" and d.get(k)]:
                safe.split(url)
        except DeviceError as e:
            return str(e)
        return ""

    @staticmethod
    def can_ok(can):
        pair = lambda v: isinstance(v, list) and len(v) == 2 and all(type(x) in (int, float) for x in v) and v[0] < v[1]      # noqa: E731
        return isinstance(can, dict) and all(v is True if k in ("power", "color") else pair(v) if k in ("brightness", "kelvin", "target") else
                                             k == "modes" and isinstance(v, list) and all(isinstance(x, str) for x in v) for k, v in can.items())

    @classmethod
    def find(cls, options, address=""):
        """Looks at one address you typed, never at the whole network: is Frigate, Spark Printer or an orb server there?"""
        if not address:
            return []
        u, _ = safe.split(address if "://" in address else "http://" + address)
        host = "[%s]" % u.hostname if ":" in u.hostname else u.hostname
        safe.look_up(u.hostname, 0)
        out = []
        for port in dict.fromkeys(p for p in (u.port, 5000, 8331, 9341) if p):
            base = "http://%s:%d" % (host, port)
            entry = {"adapter": "local_http", "url": base, "where": base}
            for path, look in (("/api/config", cls.frigate), ("/api/status", cls.spark_printer), ("/push", None)):
                try:
                    kind, body = safe.ask(base + path, timeout=2)
                except DeviceError as e:
                    if str(e) == "no answer" or "reach" in str(e):
                        break                                # nothing listens on this port
                    continue
                got = look and look(kind, body)
                if got:
                    out += [{**entry, **g} for g in got]
                    break
            else:
                if port == 9341:
                    out.append({**entry, "name": "Glass Orb", "type": "orb", "kind": "orb", "asks": "key"})
        return out

    @staticmethod
    def frigate(kind, body):
        try:
            cams = json.loads(body)["cameras"]
            return [{"name": k.replace("_", " ").title(), "type": "camera", "kind": "camera", "camera": k} for k, c in cams.items() if c.get("enabled", True)]
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    @staticmethod
    def spark_printer(kind, body):
        return [{"name": "3D Printer", "type": "printer", "kind": "printer"}] if b'"camera"' in body and b'"online"' in body else None
