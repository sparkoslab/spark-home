"""What an adapter is: the piece that knows how to talk to one make of device.

The rest of the app only sees these methods. State is a small dict per device, and "can" says which controls the page should draw:

    light     power, brightness [low, high], kelvin [low, high], color
    plug      power                                   state may add watts
    climate   target [low, high] in F, modes [...]    state adds temp
    ac        power, target, modes, fix               an air conditioner that can't answer: state is what was sent last
    tv        power, buttons, fix                     the same for a TV or a receiver
    remote    buttons ["Power", ...]                  one way: nothing comes back
    speaker   volume [low, high], mute, sync          state adds group, playing. sync puts every speaker of this adapter in one group
    mic       power                                   a microphone that listens for your voice
    smoke     nothing                                 listens for the smoke alarm's beep. state: listening, alarm. No mode ever switches it off
    orb       faces [...], dim
    printer   picture                                 state: job, percent, minutes, layer, layers, nozzle, bed, stage
    camera    picture, sleep                          state: rec, true only while something really records; asleep
              ptz {zoom [low, high]}                  look, gimbal, sleep; state: pan, tilt, zoom, asleep. "window" in ptz means the
                                                      picture is the whole scene and the page shows the part the camera looks at
"""
import math
import re
import threading

from ..safe import DeviceError

KINDS = ("light", "plug", "climate", "ac", "tv", "remote", "speaker", "mic", "smoke", "orb", "printer", "camera")


class BadCommand(ValueError):
    """A command this device doesn't have, or a value outside its range."""


class Adapter:
    NAME = ""                                                # the word used in home.yaml
    LABEL = ""                                               # what a person calls it
    BY_ADDRESS = False                                       # True: find() can look at an address a person typed
    folder = None                                            # the settings folder, set before start(), for an adapter that must remember something

    def __init__(self, devices, options, changed):
        """devices: this adapter's entries from home.yaml. options: the whole file. changed(): call it whenever a state is new."""
        self.devices = {d["id"]: d for d in devices}
        self.options, self.changed = options, changed
        self.states = {i: {"online": False, "error": ""} for i in self.devices}
        self.lock, self.stopped = threading.RLock(), threading.Event()

    # ---- fill these in ----
    def start(self):
        """Begin watching the devices, in the background."""

    def stop(self):
        self.stopped.set()

    def kind(self, id):
        return self.devices[id].get("kind", "plug")

    def can(self, id):
        return {}

    def command(self, id, action, value):
        """Do it, and only return once the device took it. Raise DeviceError if it didn't."""
        raise BadCommand("this can't be controlled")

    def picture(self, id):
        raise DeviceError("no picture")

    @classmethod
    def wrong(cls, device):
        """What is wrong with this home.yaml entry, or "". Runs without touching the device."""
        return ""

    @classmethod
    def missing(cls):
        """What has to be installed first, as a command to type, or ""."""
        return ""

    @classmethod
    def find(cls, options, address=""):
        """Devices that are out there, as home.yaml entries. An entry with a "note" can't be used yet and the note says why."""
        return []

    # ---- ready to use ----
    def state(self, id):
        with self.lock:
            return dict(self.states[id])

    def set(self, id, **new):
        with self.lock:
            old = self.states[id]
            if all(k in old and old[k] == v for k, v in new.items()):
                return
            old.update(new)
        self.changed()


def whole(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise BadCommand("%s goes from %d to %d" % (what, low, high))
    return round(value)


def look(can, value):
    """Where a gimbal points: pan and tilt from -100 to 100, zoom in the camera's own range. Any of the three."""
    if not isinstance(value, dict) or not value or not set(value) <= {"pan", "tilt", "zoom"}:
        raise BadCommand("look where?")
    for k, v in value.items():
        low, high = can["ptz"]["zoom"] if k == "zoom" else (-100, 100)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:       # NaN fails this too
            raise BadCommand("%s goes from %d to %d" % (k, low, high))
    return {k: round(v, 2) for k, v in value.items()}


def fix(can, value):
    """What a device that can't answer shows right now, told by a person. Nothing is sent."""
    if not isinstance(value, dict) or not value or not set(value) <= {"on", "target", "mode"}:
        raise BadCommand("fix what?")
    return {k: clean(can, {"on": "power"}.get(k, k), v) for k, v in value.items()}


def clean(can, action, value):
    """The one check every command passes, whatever sent it. Returns the tidied value."""
    if action == "fix" and can.get("fix"):
        return fix(can, value)
    if action == "look" and can.get("ptz"):
        return look(can, value)
    if action == "gimbal" and can.get("ptz"):
        if value not in ("home", "set home"):
            raise BadCommand("choose one of: home, set home")
        return value
    if action in ("power", "dim", "mute", "sync") and can.get(action) or action == "sleep" and (can.get("sleep") or can.get("ptz")):
        if not isinstance(value, bool):
            raise BadCommand("on or off?")
        return value
    if action in ("brightness", "kelvin", "target", "volume") and can.get(action):
        return whole(value, *can[action], {"kelvin": "color temperature", "target": "the temperature"}.get(action, action))
    if action == "color" and can.get("color"):
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise BadCommand("a color looks like #ff8800")
        return value.lower()
    for one, many in (("mode", "modes"), ("face", "faces"), ("press", "buttons")):
        if action == one and can.get(many):
            if value not in can[many]:
                raise BadCommand("choose one of: " + ", ".join(can[many]))
            return value
    raise BadCommand("this device can't do that")
