"""Every adapter against pretend devices. Nothing here touches a real one."""
import socket
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from spark_home import safe
from spark_home.adapters import all_adapters, lan_kasa
from spark_home.adapters.base import BadCommand, clean
from spark_home.adapters.demo import HOME, Demo
from spark_home.adapters.lan_kasa import Kasa
from spark_home.adapters.local_http import LocalHttp
from spark_home.config import check
from spark_home.hub import Home

from .pretend import JPEG, KasaDevice, Web


def until(test, fn, secs=12):
    end = time.time() + secs
    while not fn():
        test.assertLess(time.time(), end, "waited too long")
        time.sleep(0.02)


def begin(test, cls, devices, **options):
    conf = check({"devices": [{"adapter": cls.NAME, **d} for d in devices], **options}, all_adapters())
    a = cls(conf["devices"], conf, lambda: None)
    a.start()
    test.addCleanup(a.stop)
    return a


class Commands(unittest.TestCase):
    def test_checks(self):
        can = {"power": True, "brightness": [1, 100], "color": True, "modes": ["off"]}
        self.assertEqual(clean(can, "brightness", 49.6), 50)
        self.assertEqual(clean(can, "color", "#FF8800"), "#ff8800")
        for action, value in (("power", 1), ("power", "on"), ("brightness", 0), ("brightness", 101), ("brightness", True), ("brightness", float("nan")), ("brightness", "5"), ("color", "red"),
                              ("color", "#ff88001"), ("kelvin", 3000), ("mode", "heat"), ("mode", ["off"]), ("explode", 1), (None, None), (["power"], True), ("press", "x")):
            with self.assertRaises(BadCommand, msg=str((action, value))):
                clean(can, action, value)


class DemoHome(unittest.TestCase):
    def test_everything_works(self):
        a = begin(self, Demo, HOME["devices"])
        for i, d in a.devices.items():
            can = a.can(i)
            if can.get("picture"):
                self.assertEqual(a.picture(i)[:2], b"\xff\xd8")
            for action, value in (("power", True), ("brightness", 30), ("kelvin", 4000), ("color", "#00ff00"), ("target", 75), ("mode", "cool"), ("face", "moon"), ("dim", True), ("press", "Power"), ("press", "Input"), ("volume", 44), ("mute", True), ("sleep", True)):
                try:
                    value = clean(can, action, value)
                except BadCommand:
                    continue
                a.command(i, action, value)
                s = a.state(i)
                self.assertEqual({"power": s.get("on"), "color": s.get("rgb"), "press": s.get("last"), "sleep": s.get("asleep")}.get(action, s.get(action)), value, (i, action))
        self.assertEqual({a.kind(i) for i in a.devices}, {"light", "plug", "climate", "remote", "orb", "printer", "camera", "ac", "tv", "speaker", "mic", "smoke"})

    def test_the_room_warms_up(self):
        a = begin(self, Demo, [d for d in HOME["devices"] if d["kind"] == "climate"])
        self.assertEqual(a.state("thermostat")["temp"], 68.0)
        until(self, lambda: a.state("thermostat")["temp"] > 68.0)

    def test_white_or_color(self):
        a = begin(self, Demo, HOME["devices"])
        a.command("desk-lamp", "color", "#ff0000")
        self.assertIsNone(a.state("desk-lamp")["kelvin"])
        a.command("desk-lamp", "kelvin", 5000)
        self.assertIsNone(a.state("desk-lamp")["rgb"])


class OnMyNetwork(unittest.TestCase):
    def test_camera(self):
        w = Web(self, {("GET", "/api/front_door/latest.jpg"): JPEG, ("GET", "/still"): JPEG, ("GET", "/page"): {"no": "picture"}})
        a = begin(self, LocalHttp, [{"name": "Door", "type": "camera", "url": w.url, "camera": "front_door"}, {"name": "Yard", "type": "camera", "url": w.url + "/still"},
                                    {"name": "Bad", "type": "camera", "url": w.url + "/page"}])
        self.assertEqual((a.picture("door"), a.picture("yard")), (JPEG, JPEG))
        until(self, lambda: a.state("door")["online"] and a.state("yard")["online"] and a.state("bad")["error"])
        self.assertIn("doesn't give a still picture", a.state("bad")["error"])
        n = len(w.seen)
        for _ in range(5):
            a.picture("yard")
        self.assertLessEqual(len(w.seen), n + 1)             # many pages, one request

    def test_printer(self):
        now = {"online": True, "state": "printing", "stage": "", "job": "Cube", "percent": 40, "minutes": 61, "layer": 2, "layers": 5, "temps": {"nozzle": [220.0, 220], "bed": [55, 55]}, "camera": True}
        w = Web(self, {("GET", "/api/status"): lambda _: now, ("GET", "/api/camera.jpg"): JPEG})
        a = begin(self, LocalHttp, [{"name": "P", "type": "printer", "url": w.url, "key": "abc"}])
        until(self, lambda: a.state("p")["online"])
        s = a.state("p")
        self.assertEqual((s["stage"], s["job"], s["percent"], s["minutes"], s["nozzle"], s["bed"]), ("Printing", "Cube", 40, 61, 428, 131))
        self.assertEqual(w.seen[0][3]["Cookie"], "key=abc")
        self.assertEqual(a.picture("p"), JPEG)
        with self.assertRaisesRegex(safe.DeviceError, "can't reach the printer"):
            a.printer({"online": False})

    def test_orb(self):
        n = [1]
        w = Web(self, {("POST", "/push"): lambda _: {"sent_to": n[0]}})
        a = begin(self, LocalHttp, [{"name": "Orb", "type": "orb", "url": w.url, "key": "k" * 32, "rooms": ["office"]}])
        a.command("orb", "face", "moon")
        a.command("orb", "dim", True)
        self.assertEqual([x[2] for x in w.seen], [{"t": "cfg", "face": "moon", "rooms": ["office"]}, {"t": "sleep", "on": True, "rooms": ["office"]}])
        self.assertEqual(w.seen[0][3]["Authorization"], "Bearer " + "k" * 32)
        self.assertEqual((a.state("orb")["face"], a.state("orb")["dim"]), ("moon", True))
        n[0] = 0
        with self.assertRaisesRegex(safe.DeviceError, "no orb is connected"):
            a.command("orb", "face", "sun")
        self.assertEqual(a.state("orb")["face"], "moon")

    def test_buttons(self):
        w = Web(self, {("POST", "/power"): {}, ("POST", "/broken"): 500})
        a = begin(self, LocalHttp, [{"name": "TV", "type": "buttons", "buttons": {"Power": w.url + "/power", "Mute": w.url + "/broken"}}])
        self.assertEqual((a.kind("tv"), a.can("tv")), ("remote", {"buttons": ["Power", "Mute"]}))
        a.command("tv", "press", "Power")
        self.assertEqual((w.seen[0][:3], a.state("tv")["last"]), (("POST", "/power", {"button": "Power"}), "Power"))
        with self.assertRaisesRegex(safe.DeviceError, "error 500"):
            a.command("tv", "press", "Mute")

    def test_bridge(self):
        now = {"temp": 67.5, "target": 70, "mode": "heat", "secret": "x", "on": "maybe", "rgb": "red;}"}
        w = Web(self, {("GET", "/t"): lambda _: now, ("POST", "/t"): lambda b: now.update({b["action"]: b["value"]}) or now})
        a = begin(self, LocalHttp, [{"name": "T", "type": "bridge", "kind": "climate", "url": w.url + "/t"}])
        until(self, lambda: a.state("t")["online"])
        a.command("t", "target", 74)
        self.assertEqual(a.state("t"), {"online": True, "error": "", "temp": 67.5, "target": 74, "mode": "heat"})

    def test_a_microphone_and_the_ear(self):
        mic = {"on": True}
        w = Web(self, {("GET", "/mic"): lambda _: mic, ("POST", "/mic"): lambda b: mic.update(on=b["value"]) or mic, ("GET", "/ear"): {"listening": True, "alarm": False}})
        a = begin(self, LocalHttp, [{"name": "Mic", "type": "bridge", "kind": "mic", "url": w.url + "/mic"}, {"name": "Ear", "type": "bridge", "kind": "smoke", "url": w.url + "/ear"}])
        until(self, lambda: a.state("mic")["online"] and a.state("ear")["online"])
        a.command("mic", "power", False)
        self.assertEqual((a.state("mic")["on"], a.state("ear")["listening"], a.can("ear")), (False, True, {}))      # nothing to switch off

    def test_a_camera_with_an_off_address(self):
        w = Web(self, {("GET", "/x.jpg"): JPEG, ("POST", "/off"): {}, ("POST", "/on"): {}})
        a = begin(self, LocalHttp, [{"name": "Cam", "type": "camera", "url": w.url + "/x.jpg", "off": w.url + "/off", "on": w.url + "/on"}])
        self.assertTrue(a.can("cam")["sleep"])
        a.command("cam", "sleep", True)
        n = len(w.seen)
        with self.assertRaisesRegex(safe.DeviceError, "off"):
            a.picture("cam")
        self.assertEqual(len(w.seen), n)                     # not even asked
        a.command("cam", "sleep", False)
        self.assertEqual(a.picture("cam"), JPEG)

    def test_the_example_bridge(self):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        p = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[1] / "examples" / "bridge_thermostat.py"), str(port)], stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        url = "http://127.0.0.1:%d/thermostat" % port

        def up():
            try:
                return safe.ask(url)
            except safe.DeviceError:
                return None
        until(self, up)
        a = begin(self, LocalHttp, [{"name": "T", "type": "bridge", "kind": "climate", "url": url}])
        a.command("t", "target", 74)
        a.command("t", "mode", "cool")
        self.assertEqual((a.state("t")["target"], a.state("t")["mode"], a.state("t")["temp"]), (74, "cool", 68.5))

    def test_internet_is_refused(self):
        a = begin(self, LocalHttp, [{"name": "X", "type": "buttons", "buttons": {"Go": "http://8.8.8.8/x"}}])
        with mock.patch("socket.create_connection") as call, self.assertRaisesRegex(safe.NotLocal, "not on your home network"):
            a.command("x", "press", "Go")
        call.assert_not_called()

    def test_looking_at_one_address(self):
        w = Web(self, {("GET", "/api/config"): {"cameras": {"front_door": {}, "old": {"enabled": False}}}})
        got = LocalHttp.find({}, "127.0.0.1:%d" % w.port)
        self.assertEqual([(g["name"], g["camera"]) for g in got if g["url"] == w.url], [("Front Door", "front_door")])
        w = Web(self, {("GET", "/api/status"): {"online": True, "camera": True}})
        self.assertIn("printer", [g["type"] for g in LocalHttp.find({}, w.url) if g["url"] == w.url])
        with self.assertRaises(safe.NotLocal):
            LocalHttp.find({}, "8.8.8.8")


class NoPackage(unittest.TestCase):
    def test_without_python_kasa(self):
        with mock.patch.object(lan_kasa, "kasa", None):
            a = begin(self, Kasa, [{"name": "Lamp", "host": "192.168.1.50", "kind": "light"}])
            self.assertIn("isn't installed", a.state("lamp")["error"])
            self.assertEqual(a.kind("lamp"), "light")
            self.assertIn("pip install python-kasa", Kasa.missing())
            for act in (lambda: a.command("lamp", "power", True), lambda: Kasa.find({})):
                with self.assertRaisesRegex(safe.DeviceError, "isn't installed"):
                    act()


def fake_kasa(dev, tries):
    """Stands in for the python-kasa package: just the parts the adapter uses."""
    class E(Exception):
        pass
    ex = types.SimpleNamespace(AuthenticationError=type("A", (E,), {}), UnsupportedDeviceError=type("U", (E,), {}), TimeoutError=type("T", (E,), {}))

    class Discover:
        @staticmethod
        async def discover_single(host, **kw):
            tries.append((host, kw))
            return dev

    return types.SimpleNamespace(exceptions=ex, Discover=Discover, Module=types.SimpleNamespace(Light="Light", Energy="Energy"), Credentials=lambda u, p: (u, p))


class FakeLight:
    def __init__(self):
        self.brightness, self.color_temp, self.hsv = 50, 3000, (0, 0, 50)

    def has_feature(self, f):
        return True

    def get_feature(self, f):
        return types.SimpleNamespace(minimum_value=2500, maximum_value=6500)

    async def set_brightness(self, v):
        self.brightness = v

    async def set_color_temp(self, v):
        self.color_temp = v

    async def set_hsv(self, h, s, v):
        self.hsv, self.color_temp = (h, s, v), 0


class FakeDevice:
    def __init__(self, fail=None):
        self.is_on, self.mac, self.fail, self.gone, self.updates = False, "02:00:00:00:00:01", fail, 0, 0
        self.modules = {"Light": FakeLight(), "Energy": types.SimpleNamespace(current_consumption=7.25)}

    async def update(self):
        self.updates += 1
        if self.fail:
            raise self.fail

    async def turn_on(self):
        self.is_on = True

    async def turn_off(self):
        self.is_on = False

    async def disconnect(self):
        self.gone += 1


class KasaRules(unittest.TestCase):
    """The adapter's own rules, with a stand-in for python-kasa."""

    def begin(self, dev, **device):
        self.tries = []
        fake = fake_kasa(dev, self.tries)
        patch = mock.patch.object(lan_kasa, "kasa", fake)
        patch.start()
        self.addCleanup(patch.stop)
        return fake, lambda **o: begin(self, Kasa, [{"name": "Lamp", "host": "127.0.0.1", **device}], **o)

    def test_light(self):
        _, go = self.begin(FakeDevice())
        a = go(kasa={"username": "u", "password": "p"})
        until(self, lambda: a.state("lamp")["online"])
        self.assertEqual(self.tries[0][1]["credentials"], ("u", "p"))
        self.assertEqual((a.kind("lamp"), a.can("lamp")), ("light", {"power": True, "brightness": [1, 100], "kelvin": [2500, 6500], "color": True}))
        a.command("lamp", "color", "#00ff00")
        s = a.state("lamp")
        self.assertEqual((s["on"], s["rgb"], s["kelvin"], s["watts"]), (True, "#00ff00", None, 7.2))
        a.command("lamp", "kelvin", 4000)
        a.command("lamp", "brightness", 20)
        s = a.state("lamp")
        self.assertEqual((s["rgb"], s["kelvin"], s["brightness"]), (None, 4000, 20))
        a.command("lamp", "power", False)
        self.assertFalse(a.state("lamp")["on"])

    def test_wrong_sign_in_is_tried_once(self):
        dev = FakeDevice()
        fake, go = self.begin(dev)
        dev.fail = fake.exceptions.AuthenticationError()
        a = go()
        until(self, lambda: a.state("lamp")["error"])
        self.assertIn("sign-in", a.state("lamp")["error"])
        for _ in range(3):
            with self.assertRaisesRegex(safe.DeviceError, "sign-in"):
                a.command("lamp", "power", True)
        self.assertEqual((dev.updates, dev.is_on), (1, False))

    def test_another_device_took_the_address(self):
        dev = FakeDevice()
        _, go = self.begin(dev, mac="02:00:00:00:00:99")
        a = go()
        with self.assertRaisesRegex(safe.DeviceError, "another device"):
            a.command("lamp", "power", True)
        self.assertFalse(dev.is_on)

    def test_never_the_internet(self):
        _, go = self.begin(FakeDevice(), host="8.8.8.8")
        a = go(allow_internet=True)
        until(self, lambda: a.state("lamp")["error"])
        self.assertEqual(self.tries, [])


@unittest.skipUnless(lan_kasa.kasa, "python-kasa is not installed")
class RealPackage(unittest.TestCase):
    """The real python-kasa package talking to a pretend older bulb and plug on this computer."""

    def test_bulb(self):
        k = KasaDevice(self)
        a = begin(self, Kasa, [{"name": "Lamp", "host": "127.0.0.1", "port": k.port, "mac": "02-00-00-00-00-01"}])
        until(self, lambda: a.state("lamp")["online"] or a.state("lamp")["error"])
        self.assertEqual(a.state("lamp")["error"], "")
        self.assertEqual((a.kind("lamp"), a.state("lamp")["brightness"], a.state("lamp")["kelvin"]), ("light", 50, 3000))
        a.command("lamp", "brightness", 80)
        self.assertEqual((k.info["light_state"]["brightness"], a.state("lamp")["brightness"]), (80, 80))
        a.command("lamp", "color", "#0000ff")
        self.assertEqual((k.info["light_state"]["hue"], k.info["light_state"]["saturation"], a.state("lamp")["rgb"]), (240, 100, "#0000ff"))
        a.command("lamp", "kelvin", 4000)
        self.assertEqual((k.info["light_state"]["color_temp"], a.state("lamp")["kelvin"], a.state("lamp")["rgb"]), (4000, 4000, None))
        a.command("lamp", "power", False)
        self.assertEqual((k.info["light_state"]["on_off"], a.state("lamp")["on"]), (0, False))
        k.answer({"smartlife.iot.smartbulb.lightingservice": {"transition_light_state": {"on_off": 1}}})        # somebody else switched it on
        until(self, lambda: a.state("lamp")["on"])

    def test_plug(self):
        k = KasaDevice(self, bulb=False)
        a = begin(self, Kasa, [{"name": "Fan", "host": "127.0.0.1", "port": k.port}])
        a.command("fan", "power", True)
        self.assertEqual((k.info["relay_state"], a.state("fan")["on"], a.kind("fan"), a.can("fan")), (1, True, "plug", {"power": True}))

    def test_search(self):
        try:
            KasaDevice(self, port=9999)                      # the port these devices use
        except OSError:
            self.skipTest("port 9999 is taken on this computer")
        d, = Kasa.find({}, "127.0.0.1")
        self.assertEqual({k: d.get(k) for k in ("name", "kind", "host", "mac", "note")}, {"name": "Pretend Bulb", "kind": "light", "host": "127.0.0.1", "mac": "02:00:00:00:00:01", "note": None})
        a = begin(self, Kasa, [d])                           # what Setup would save works as it is
        a.command("pretend-bulb", "power", False)
        self.assertFalse(a.state("pretend-bulb")["on"])

    def test_wrong_mac(self):
        k = KasaDevice(self, bulb=False)
        a = begin(self, Kasa, [{"name": "Fan", "host": "127.0.0.1", "port": k.port, "mac": "02:00:00:00:00:99"}])
        with self.assertRaisesRegex(safe.DeviceError, "another device"):
            a.command("fan", "power", True)
        self.assertEqual(k.orders, [])


class Plugins(unittest.TestCase):
    def test_found_by_itself(self):
        self.assertEqual(set(all_adapters()), {"demo", "lan_kasa", "local_http", "lan_ir", "lan_plug", "snapcast"})

    def test_a_second_copy_never_starts_devices(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Demo, "start") as start:
            h = Home(Path(tmp), demo=True)
            start.assert_not_called()
            h.begin()
            start.assert_called_once()


if __name__ == "__main__":
    unittest.main()
