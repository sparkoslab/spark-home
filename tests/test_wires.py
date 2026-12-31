"""Infrared, plugs without a maker's app, and speakers in step: against pretend boxes that answer like the real ones. Nothing here touches a real device."""
import base64
import json
import struct
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from spark_home import config, ir, plugs, safe
from spark_home.adapters import all_adapters, lan_ir, lan_plug
from spark_home.adapters.lan_ir import LanIr
from spark_home.adapters.lan_plug import LanPlug
from spark_home.adapters.snapcast import Snapcast

from .pretend import MatterServer, TpapPlug, Web
from .test_adapters import begin, until

try:
    import cryptography
except ImportError:
    cryptography = None

PRONTO = "pronto 0000 006D 0002 0000 0157 00AC 0015 0040"
AC = {"name": "AC", "type": "ac", "codes": {"Power": "nec 0x10 0x01", "Cooler": "nec 0x10 0x02", "Warmer": "nec 0x10 0x03", "Cool": "nec 0x10 0x04", "Heat": "nec 0x10 0x06"}}


def heard(w):
    """The NEC command bytes the pretend blaster sent into the room, in order."""
    out = []
    for method, path, body, _ in w.seen:
        if path.endswith("/transmit"):
            f = dict(urllib.parse.parse_qsl(body))
            raw = base64.urlsafe_b64decode(f["data"] + "=" * (-len(f["data"]) % 4))
            t = struct.unpack("<%di" % (len(raw) // 4), raw)
            bits = [int(-x > 1000) for x in t[3:67:2]]
            out.append(sum(b << i for i, b in enumerate(bits[16:24])))
    return out


class Codes(unittest.TestCase):
    def test_nec(self):
        carrier, t = ir.times("nec 0x04 0x08")
        self.assertEqual((carrier, len(t), t[:2], t[-1]), (38000, 67, [9000, -4500], 560))
        bits = "".join("1" if -x > 1000 else "0" for x in t[3:67:2])
        self.assertEqual(bits, "00100000" "11011111" "00010000" "11101111")      # lowest bit first, each byte followed by its opposite
        self.assertEqual(ir.times("nec 0xFB04 0xF708"), ir.times("nec 4 8"))

    def test_pronto_and_raw(self):
        carrier, t = ir.times(PRONTO)
        self.assertEqual((round(carrier / 1000), len(t), [x > 0 for x in t]), (38, 4, [True, False, True, False]))
        self.assertAlmostEqual(t[0], 9000, delta=60)
        self.assertEqual(ir.times("raw 38000 9000, -4500, 560"), (38000, [9000, -4500, 560]))

    def test_what_the_blaster_gets(self):
        f = dict(urllib.parse.parse_qsl(ir.form("raw 38000 9000 -4500 560")))
        self.assertEqual((f["carrier_frequency"], struct.unpack("<3i", base64.urlsafe_b64decode(f["data"] + "=="[: -len(f["data"]) % 4]))), ("38000", (9000, -4500, 560)))

    def test_mistakes(self):
        for bad in ("", "nec 4", "nec x y", "nec 0x10000 1", "pronto 0000 006D 0002 0000 0157", "pronto zz", "raw 38000 -5 5", "raw 5 5", "hello", "raw 38000 " + "9 -9 " * 2000, None, 7):
            with self.assertRaises(ir.CodeError, msg=str(bad)[:40]):
                ir.check(bad)
        with self.assertRaises(safe.DeviceError):
            ir.check("http://")

    def test_learn(self):
        now = ["3 0000 006D 0002 0000 0157 00AC 0015 0040"]
        w = Web(self, {("GET", "/text_sensor/IR%20Learned"): lambda _: {"id": "x", "value": now[0]}})
        threading.Timer(0.5, now.__setitem__, (0, "4 0000 006D 0002")).start()       # noise first
        threading.Timer(1.0, now.__setitem__, (0, "5 0000 006D 0002 0000 0157 00AC 0015 0040")).start()      # the same button again is news too
        self.assertEqual(ir.learn(w.url, wait=5), PRONTO)
        with self.assertRaisesRegex(safe.DeviceError, "no button heard"):
            ir.learn(w.url, wait=0.4)


@mock.patch.object(lan_ir, "GAP", 0)
class OldRemotes(unittest.TestCase):
    def box(self, *devices, folder=None, answer=None):
        w = Web(self, {("POST", "/infrared/IR/transmit"): answer or {}, ("POST", "/button/Turbo%20Mode/press"): {}})
        conf = config.check({"devices": [{"adapter": "lan_ir", "blaster": w.url, **d} for d in devices]}, all_adapters())
        a = LanIr(conf["devices"], conf, lambda: None)
        a.folder = folder
        a.start()
        return w, a

    def test_window_ac(self):
        w, a = self.box({**AC, "start": {"on": False, "target": 72, "mode": "cool"}})
        self.assertEqual(a.can("ac"), {"power": True, "fix": True, "target": [60, 86], "modes": ["cool", "heat"]})
        with self.assertRaisesRegex(safe.DeviceError, "turn it on first"):
            a.command("ac", "target", 70)
        a.command("ac", "power", True)
        a.command("ac", "power", True)                       # it is on already: a second Power would switch it off
        a.command("ac", "target", 69)
        a.command("ac", "target", 70)
        a.command("ac", "mode", "heat")
        self.assertEqual(heard(w), [1, 2, 2, 2, 3, 6])
        self.assertEqual({k: a.state("ac")[k] for k in ("on", "target", "mode")}, {"on": True, "target": 70, "mode": "heat"})
        a.command("ac", "fix", {"on": False, "target": 75})
        self.assertEqual((len(heard(w)), a.state("ac")["on"], a.state("ac")["target"]), (6, False, 75))      # set right without sending

    def test_one_mode_button(self):
        w, a = self.box({"name": "AC", "type": "ac", "codes": {"On": "nec 1 1", "Off": "nec 1 2", "Mode": "nec 1 3"}, "modes": ["cool", "dry", "fan"]})
        a.command("ac", "power", True)
        a.command("ac", "power", True)                       # On means on, so it may be sent again
        a.command("ac", "mode", "fan")
        a.command("ac", "mode", "cool")
        self.assertEqual(heard(w), [1, 1, 3, 3, 3])

    def test_a_blaster_that_fails_midway(self):
        n = [0]

        def answer(_):
            n[0] += 1
            return 500 if n[0] == 3 else {}
        w, a = self.box({**AC, "start": {"on": True, "target": 72}}, answer=answer)
        with self.assertRaises(safe.DeviceError):
            a.command("ac", "target", 68)
        self.assertEqual(a.state("ac")["target"], 70)        # what really went out, not what was asked

    def test_tv(self):
        w, a = self.box({"name": "TV", "type": "tv", "codes": {"Power": "nec 4 8", "Input": "nec 4 11", "Turbo": "button Turbo Mode"}})
        self.assertEqual((a.kind("tv"), a.can("tv")), ("tv", {"power": True, "fix": True, "buttons": ["Input", "Turbo"]}))
        a.command("tv", "power", True)
        a.command("tv", "press", "Input")
        a.command("tv", "press", "Turbo")
        self.assertEqual((heard(w), w.seen[-1][1], a.state("tv")["last"]), ([8, 11], "/button/Turbo%20Mode/press", "Turbo"))

    def test_remembered(self):
        with TemporaryDirectory() as tmp:
            _, a = self.box(AC, folder=Path(tmp))
            a.command("ac", "power", True)
            a.command("ac", "target", 70)
            _, b = self.box(AC, folder=Path(tmp))
            self.assertEqual((b.state("ac")["on"], b.state("ac")["target"]), (True, 70))

    def test_mistakes_in_the_file(self):
        ok = {"adapter": "lan_ir", "blaster": "http://192.168.1.50", **AC}
        for bad, words in (({**ok, "type": "x"}, "type is one of"), ({**ok, "codes": {}}, "codes:"), ({**ok, "codes": {"Power": "nec 1"}}, "Power: "), ({**ok, "blaster": ""}, "needs blaster"),
                           ({**ok, "codes": {"Cool": "nec 1 1"}}, "needs a Power"), ({**ok, "range": [80, 60]}, "range"), ({**ok, "codes": {"Power": "nec 1 1", "Mode": "nec 1 2"}}, "needs modes"), ({**ok, "start": {"on": "yes"}}, "start is")):
            with self.assertRaisesRegex(config.ConfigError, words, msg=str(bad)):
                config.check({"devices": [bad]}, all_adapters())


@mock.patch.object(lan_plug, "LOOK", 0.2)
class Plugs(unittest.TestCase):
    def test_esphome(self):
        on = [False]
        w = Web(self, {("GET", "/switch/Relay"): lambda _: {"value": on[0], "state": "ON" if on[0] else "OFF"}, ("GET", "/sensor/Power"): {"value": 7.26, "state": "7.3 W"},
                       ("POST", "/switch/Relay/turn_on"): lambda _: on.__setitem__(0, True) or {}, ("POST", "/switch/Relay/turn_off"): {}})      # turn_off is broken
        a = begin(self, LanPlug, [{"name": "Heater", "type": "esphome", "url": w.url, "power": "Power"}])
        until(self, lambda: a.state("heater")["online"])
        a.command("heater", "power", True)
        self.assertEqual((a.state("heater")["on"], a.state("heater")["watts"]), (True, 7.3))
        with self.assertRaisesRegex(safe.DeviceError, "still on"):
            a.command("heater", "power", False)
        on[0] = False                                        # somebody pressed the button on the plug
        until(self, lambda: not a.state("heater")["on"])
        self.assertEqual([g["switch"] for g in LanPlug.find({}, w.url) if g["type"] == "esphome"], ["Relay"])

    def test_matter(self):
        m = MatterServer(self)
        a = begin(self, LanPlug, [{"name": "Lamp", "type": "matter", "url": m.url, "node": 4}, {"name": "Gone", "type": "matter", "url": m.url, "node": 9}])
        until(self, lambda: a.state("lamp")["online"] and a.state("gone")["error"])
        a.command("lamp", "power", True)
        self.assertEqual((m.orders, a.state("lamp")["on"]), ([{"node_id": 4, "endpoint_id": 1, "cluster_id": 6, "command_name": "On", "payload": {}}], True))
        self.assertIn("Node 9 does not exist", a.state("gone")["error"])
        found, = LanPlug.find({}, m.url.replace("ws", "http", 1).replace("/ws", ""))
        self.assertEqual((found["name"], found["node"], found["endpoint"]), ("Bedroom Plug", 4, 1))      # the light at endpoint 2 is not a plug
        w = Web(self, {})
        with self.assertRaisesRegex(safe.DeviceError, "not a Matter server"):
            plugs.matter(w.url.replace("http", "ws", 1) + "/ws", "get_nodes")

    def test_the_curve(self):
        """Known answers for P-256 and HKDF, from the standards."""
        self.assertEqual(plugs.mul(2, plugs.G)[0], 0x7cf27b188d034f7e8a52380304b51ac3c08969e277f21b35a60b48fc47669978)
        self.assertIsNone(plugs.mul(plugs.N, plugs.G))
        self.assertEqual(plugs.hkdf(b"\x0b" * 22, bytes(range(13)), bytes(range(0xf0, 0xfa)), 42).hex(), "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865")
        for p in (plugs.M_POINT, plugs.N_POINT):
            self.assertEqual(plugs.point(plugs.packed(plugs.point(bytes.fromhex(p)))), plugs.point(bytes.fromhex(p)))
        with self.assertRaises(ValueError):
            plugs.point(b"\x04" + bytes(64))

    @unittest.skipUnless(cryptography, "cryptography is not installed")
    def test_tpap(self):
        p = TpapPlug(self)
        a = begin(self, LanPlug, [{"name": "Fan", "type": "tpap", "host": "127.0.0.1", "port": p.port, "mac": "02:00:00:00:00:01"}])
        until(self, lambda: a.state("fan")["online"])
        a.command("fan", "power", True)
        self.assertEqual((p.on, a.state("fan")["on"], p.tries), (True, True, 1))      # one sign-in for everything

    @unittest.skipUnless(cryptography, "cryptography is not installed")
    def test_tpap_refused_once_is_never_asked_again(self):
        p = TpapPlug(self, secret="another secret")
        a = begin(self, LanPlug, [{"name": "Fan", "type": "tpap", "host": "127.0.0.1", "port": p.port, "mac": "02:00:00:00:00:01"}])
        until(self, lambda: a.state("fan")["error"])
        for _ in range(3):
            with self.assertRaisesRegex(safe.DeviceError, "refused the sign-in"):
                a.command("fan", "power", True)
        self.assertEqual((p.tries, p.proofs, p.on), (1, 1, False))

    @unittest.skipUnless(cryptography, "cryptography is not installed")
    def test_tpap_another_plug_took_the_address(self):
        p = TpapPlug(self, mac="02-00-00-00-00-99")
        with self.assertRaisesRegex(safe.DeviceError, "another device"):
            plugs.Tpap({"host": "127.0.0.1", "port": p.port, "mac": "02:00:00:00:00:01"}).read()
        self.assertEqual(p.tries, 0)

    def test_never_the_internet(self):
        for cls, d in ((plugs.Esphome, {"url": "http://8.8.8.8"}), (plugs.Matter, {"url": "ws://8.8.8.8/ws", "node": 1}), (plugs.Tpap, {"host": "8.8.8.8", "mac": "020000000001"})):
            with mock.patch("socket.create_connection") as call, self.assertRaises(safe.DeviceError, msg=cls.__name__):
                cls(d).read()
            call.assert_not_called()


class Speakers(unittest.TestCase):
    def test_snapcast(self):
        room = lambda i, name, on=True: {"id": i, "connected": on, "config": {"name": name, "volume": {"percent": 40, "muted": False}}, "host": {"name": "pi"}}      # noqa: E731
        groups = [{"id": "g1", "muted": False, "stream_id": "s", "clients": [room("a", "Kitchen"), room("z", "Guest")]}, {"id": "g2", "muted": False, "stream_id": "s", "clients": [room("b", "")]}, {"id": "g3", "stream_id": "s", "clients": [room("c", "Attic", False)]}]
        orders = []

        def rpc(b):
            if b["method"] == "Server.GetStatus":
                return {"result": {"server": {"groups": groups, "streams": [{"id": "s", "status": "playing"}]}}}
            orders.append((b["method"], b["params"]))
            if b["method"] == "Client.SetVolume":
                next(c for g in groups for c in g["clients"] if c["id"] == b["params"]["id"])["config"]["volume"] = b["params"]["volume"]
            return {"result": {}}
        w = Web(self, {("POST", "/jsonrpc"): rpc})
        a = begin(self, Snapcast, [{"name": "Kitchen", "url": w.url, "client": "Kitchen"}, {"name": "Hall", "url": w.url, "client": "b"}, {"name": "Attic", "url": w.url, "client": "Attic"}])
        until(self, lambda: a.state("kitchen")["online"] and a.state("attic")["error"])
        self.assertEqual({k: a.state("kitchen")[k] for k in ("volume", "mute", "playing")}, {"volume": 40, "mute": False, "playing": True})
        a.command("kitchen", "volume", 25)
        a.command("hall", "mute", True)
        a.command("kitchen", "sync", True)
        self.assertEqual(orders, [("Client.SetVolume", {"id": "a", "volume": {"percent": 25, "muted": False}}), ("Client.SetVolume", {"id": "b", "volume": {"percent": 40, "muted": True}}),
                                  ("Group.SetClients", {"id": "g1", "clients": ["a", "z", "b"]})])
        with self.assertRaisesRegex(safe.DeviceError, "not connected"):
            a.command("attic", "volume", 5)
        self.assertEqual([f["client"] for f in Snapcast.find({}, w.url)], ["a", "z", "b"])


if __name__ == "__main__":
    unittest.main()
