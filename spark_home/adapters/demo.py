"""A made-up home, so you can try everything without owning anything. The lights remember, the room warms up, the print moves along.
Every picture is a computer-made 3D render; no real place."""
import threading
import time
from pathlib import Path

from ..safe import DeviceError
from .base import Adapter, BadCommand

SCENES = ("living", "shop", "porch", "drive", "yard", "kitchen", "printer")
PICTURES = Path(__file__).resolve().parents[1] / "demo"
FACES = ["sun", "earth", "moon", "blackhole", "nebula", "plasma", "eye", "zodiac", "world", "hub"]
WHITE, COLOR = {"kelvin": [2700, 6500]}, {"kelvin": [2500, 6500], "color": True}
PTZ = {"zoom": [1, 4], "window": 1.5}                      # the workshop picture is wider than the camera sees
JOB, MINUTES, LAYERS, FAST = "Twisted Planter", 220, 412, 10     # the demo print runs ten times faster than life


def _d(name, room, kind, **more):
    return {"name": name, "room": room, "adapter": "demo", "kind": kind, **more}


HOME = {"home": "Demo Home", "devices": [
    _d("Floor Lamp", "Living Room", "light", color=True, start={"on": True, "brightness": 72, "rgb": "#ff9a3c"}),
    _d("Ceiling Light", "Living Room", "light", start={"on": False, "brightness": 60, "kelvin": 3000}),
    _d("Thermostat", "Living Room", "climate"),
    _d("TV", "Living Room", "remote", buttons=["Power", "Mute", "Input", "Vol +", "Vol -", "Home"]),
    _d("Living Room Cam", "Living Room", "camera", picture="living"),
    _d("Desk Lamp", "Desk", "light", color=True, start={"on": True, "brightness": 85, "kelvin": 4300}),
    _d("Monitor Glow", "Desk", "light", color=True, start={"on": True, "brightness": 40, "rgb": "#3f7bff"}),
    _d("Desk Fan", "Desk", "plug", watts=23.5, start={"on": False}),
    _d("Glass Orb", "Desk", "orb"),
    _d("Bench Light", "Workshop", "light", start={"on": True, "brightness": 100, "kelvin": 5000}),
    _d("Soldering Station", "Workshop", "plug", watts=61.0, start={"on": False}),
    _d("Air Conditioner", "Workshop", "remote", buttons=["Power", "Cooler", "Warmer", "Fan"]),
    _d("3D Printer", "Workshop", "printer", picture="printer"),
    _d("Workshop Cam", "Workshop", "camera", picture="shop", ptz=True),
    _d("Porch Light", "Front Porch", "light", start={"on": True, "brightness": 55, "kelvin": 2700}),
    _d("String Lights", "Front Porch", "plug", watts=9.8, start={"on": True}),
    _d("Front Door Cam", "Front Porch", "camera", picture="porch"),
    _d("Driveway Cam", "Outside", "camera", picture="drive"),
    _d("Back Yard Cam", "Outside", "camera", picture="yard"),
    _d("Kitchen Cam", "Kitchen", "camera", picture="kitchen"),
]}
MORE = [_d("Hallway Lamp", "Hallway", "light", color=True), _d("Coffee Maker", "Kitchen", "plug", watts=900.0)]       # what Setup "finds"


class Demo(Adapter):
    NAME, LABEL = "demo", "Demo device"

    def __init__(self, *a):
        super().__init__(*a)
        self.born = time.time()
        for i, d in self.devices.items():
            self.states[i] = {"online": True, "error": "", **self.first(d), **(d.get("start") or {})}
            if d["kind"] == "camera":
                self.states[i].update(rec=True, **({"pan": 0, "tilt": 0, "zoom": 1, "asleep": False, "home": [0, 0, 1]} if d.get("ptz") else {}))
            self.settle(i)

    @staticmethod
    def first(d):
        return {"light": {"on": False, "brightness": 80, "kelvin": 3000, "rgb": None}, "plug": {"on": False},
                "climate": {"temp": 68.0, "target": 70, "mode": "heat"}, "remote": {"last": None}, "orb": {"face": "sun", "dim": False},
                "printer": {"stage": "Printing", "job": JOB, "layers": LAYERS, "nozzle": 428, "bed": 131}}.get(d["kind"], {})

    def settle(self, i):
        """The numbers that follow from the switches."""
        d, s = self.devices[i], self.states[i]
        if d["kind"] == "light" and s.get("rgb") and "kelvin" not in (d.get("start") or {}) and s["kelvin"] == 3000:
            s["kelvin"] = None                               # a light shows a color or a white, never both
        if d["kind"] == "plug":
            s["watts"] = d.get("watts", 10.0) if s["on"] else 0.0
        if d["kind"] == "printer":
            done = (0.31 + (time.time() - self.born) * FAST / 60 / MINUTES) % 1
            s.update(percent=int(done * 100), layer=int(done * LAYERS), minutes=round((1 - done) * MINUTES))

    def start(self):
        threading.Thread(target=self.live, daemon=True).start()

    def live(self):
        while not self.stopped.wait(1):
            with self.lock:
                before = repr(self.states)
                for i, d in self.devices.items():
                    s = self.states[i]
                    self.settle(i)
                    if d["kind"] == "climate":               # a room moves a tenth of a degree at a time
                        gap = s["target"] - s["temp"]
                        if s["mode"] == "heat" and gap > 0 or s["mode"] == "cool" and gap < 0 or s["mode"] == "auto" and gap:
                            s["temp"] = round(s["temp"] + (0.1 if gap > 0 else -0.1), 1)
                news = repr(self.states) != before
            if news:
                self.changed()

    def can(self, i):
        d = self.devices[i]
        return {"light": {"power": True, "brightness": [1, 100], **(COLOR if d.get("color") else WHITE)}, "plug": {"power": True},
                "climate": {"target": [50, 90], "modes": ["off", "heat", "cool", "auto"]}, "remote": {"buttons": d.get("buttons", ["Power"])},
                "orb": {"faces": FACES, "dim": True}}.get(d["kind"], {"picture": True, **({"ptz": PTZ} if d.get("ptz") else {})})

    def command(self, i, action, value):
        with self.lock:
            s = self.states[i]
            if action == "power":
                s["on"] = value
            elif action == "brightness":
                s.update(on=True, brightness=value)
            elif action == "kelvin":
                s.update(on=True, kelvin=value, rgb=None)
            elif action == "color":
                s.update(on=True, rgb=value, kelvin=None)
            elif action == "press":
                s["last"] = value
            elif action == "sleep":
                s.update(asleep=value, rec=not value)
            elif action in ("look", "gimbal"):
                self.turn(s, action, value)
            else:
                s[action] = value
            self.settle(i)
        self.changed()

    @staticmethod
    def turn(s, action, value):
        if s["asleep"]:
            raise BadCommand("it is asleep, wake it first")
        if value == "set home":
            s["home"] = [s["pan"], s["tilt"], s["zoom"]]
            return
        s.update(value if action == "look" else zip(("pan", "tilt", "zoom"), s["home"]))
        reach = 100 * (1 - 1 / PTZ["window"] / s["zoom"])    # it can't look past the edge of the picture
        s.update({k: round(max(-reach, min(reach, s[k])), 2) for k in ("pan", "tilt")})

    def picture(self, i):
        name = self.devices[i].get("picture")
        if name not in SCENES:
            raise DeviceError("no picture")
        if self.state(i).get("asleep"):
            raise DeviceError("this camera is asleep")
        return (PICTURES / (name + ".jpg")).read_bytes()

    @classmethod
    def wrong(cls, d):
        return "" if cls.first({"kind": d.get("kind")}) or d.get("kind") == "camera" else "kind is light, plug, climate, remote, orb, printer or camera"

    @classmethod
    def find(cls, options, address=""):
        time.sleep(0.8)                                      # a real search takes a moment too
        have = {d["name"] for d in options.get("devices", [])}
        return [dict(d, where="made up") for d in MORE if d["name"] not in have]
