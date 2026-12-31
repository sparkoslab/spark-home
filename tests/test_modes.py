"""House modes, timers and lists, and the MCP server. In the demo home and against pretend devices."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from spark_home import assist, modes
from spark_home.adapters.base import Adapter
from spark_home.assist import Assist, next_time
from spark_home.hub import Home

from .pretend import Web
from .test_adapters import until
from .test_server import ROOT, Case, start


class Modes(Case):
    def s(self, id):
        return self.home.of(id).state(id)

    def mode(self, name, on=True, code=200):
        return self.post("mode", {"name": name, "on": on}, code)

    def test_theater_and_back(self):
        start(self)
        self.post("command", {"id": "ceiling-light", "do": "power", "value": True})
        before = {i: self.s(i) for i in ("floor-lamp", "ceiling-light", "tv", "receiver", "desk-lamp")}
        self.assertEqual(self.mode("theater")["failed"], [])
        self.assertEqual([(self.s("floor-lamp")["brightness"], self.s("floor-lamp")["rgb"]), self.s("ceiling-light")["on"], self.s("tv")["on"], self.s("receiver")["on"]], [(modes.GLOW, modes.WARM), False, True, True])
        self.assertEqual(self.s("desk-lamp"), before["desk-lamp"])       # another room
        self.mode("theater", False)
        self.assertEqual({i: self.s(i) for i in before}, before)

    def test_what_a_hand_changed_stays(self):
        start(self)
        self.mode("theater")
        self.post("command", {"id": "floor-lamp", "do": "brightness", "value": 44})
        self.mode("theater", False)
        self.assertEqual((self.s("floor-lamp")["brightness"], self.s("tv")["on"]), (44, False))

    def test_music_then_theater(self):
        start(self)
        was = self.s("floor-lamp")
        loud = [self.s(i)["volume"] for i in ("living-room-speaker", "desk-speaker", "workshop-speaker")]
        self.mode("music")
        self.assertEqual(len({self.s(i)["group"] for i in ("living-room-speaker", "desk-speaker", "workshop-speaker")}), 1)
        self.assertEqual([self.s(i)["volume"] for i in ("living-room-speaker", "desk-speaker", "workshop-speaker")], loud)
        self.mode("theater")
        self.assertEqual([m["name"] for m in self.view()["modes"]["list"] if m["on"]], ["theater"])
        self.assertEqual(self.s("bench-light")["brightness"], 100)       # music dimmed it, theater doesn't need it
        self.mode("theater", False)
        self.assertEqual(self.s("floor-lamp"), was)          # what was before both

    def test_privacy_keeps_the_ear(self):
        start(self)
        self.assertEqual(self.mode("privacy")["failed"], [])
        v = self.view()
        f = v["modes"]["facts"]
        self.assertEqual((f["cameras"], f["off"], f["hidden"], f["mics"], f["mics_off"]), (6, 6, [], 1, 1))
        self.assertEqual(f["ears"], [{"name": "Smoke Ear", "listening": True, "alarm": False}])
        self.assertEqual(self.ask("GET", "/api/picture?id=kitchen-cam")[0], 503)
        self.assertIn("privacy", self.post("command", {"id": "kitchen-cam", "do": "sleep", "value": False}, 400)["error"])
        self.assertIn("privacy", self.post("command", {"id": "living-room-mic", "do": "power", "value": True}, 400)["error"])
        self.home.of("kitchen-cam").command("kitchen-cam", "sleep", False)       # it came back by itself: told again
        self.home.modes.check()
        self.assertTrue(self.s("kitchen-cam")["asleep"])
        self.mode("privacy", False)
        self.assertEqual((self.s("kitchen-cam")["asleep"], self.s("living-room-mic")["on"]), (False, True))
        self.assertEqual(self.ask("GET", "/api/picture?id=kitchen-cam")[0], 200)

    def test_privacy_is_honest_and_survives_a_restart(self):
        on = [True]
        plug = {("GET", "/switch/Relay"): lambda _: {"value": on[0]}, ("POST", "/switch/Relay/turn_off"): lambda _: on.__setitem__(0, False) or {}, ("POST", "/switch/Relay/turn_on"): lambda _: on.__setitem__(0, True) or {}}
        w, ear = Web(self, plug), Web(self, {("GET", "/ear"): {"listening": True, "alarm": False}, **plug})
        cam = {"adapter": "local_http", "type": "camera", "url": w.url + "/x.jpg"}
        with tempfile.TemporaryDirectory() as folder:
            start(self, demo=False, folder=folder)
            self.post("setup/add", {"devices": [{"name": "Yard", **cam}, {"name": "Hall", "plug": "cam-plug", **cam}, {"name": "Cam Plug", "adapter": "lan_plug", "type": "esphome", "url": w.url},
                                                {"name": "Ear Plug", "adapter": "lan_plug", "type": "esphome", "url": ear.url}, {"name": "Ear", "adapter": "local_http", "type": "bridge", "kind": "smoke", "url": ear.url + "/ear", "plug": "Ear Plug"}]})
            until(self, lambda: self.s("ear").get("listening") and self.s("cam-plug").get("on"))
            self.post("setup/modes", {"modes": {"away": {"plugs": ["ear-plug", "cam-plug"]}, "fire": {"cut": ["ear-plug"]}}})
            until(self, lambda: self.s("ear").get("listening") and self.s("cam-plug").get("on"))
            for m in ("privacy", "away", "fire"):            # none of them may take the ear's power
                self.assertNotIn("ear-plug", dict(self.home.modes.plan(m)), m)
            self.mode("privacy")
            f = self.view()["modes"]["facts"]
            self.assertEqual((on[0], f["off"], f["hidden"], f["ears"][0]["listening"]), (False, 1, ["Yard"], True))
            start(self, demo=False, folder=folder)
            self.assertTrue([m for m in self.view()["modes"]["list"] if m["name"] == "privacy"][0]["on"])
            self.assertEqual(self.ask("GET", "/api/picture?id=yard")[0], 503)
            self.mode("privacy", False)
            self.assertTrue(on[0])

    def test_fire(self):
        start(self)
        self.post("command", {"id": "soldering-station", "do": "power", "value": True})
        lamp, seen = self.s("floor-lamp"), set()
        self.assertEqual(self.mode("fire")["failed"], [])
        self.assertFalse(self.s("soldering-station")["on"])
        end = time.time() + 1.6
        changes, last = 0, None
        while time.time() < end:
            now = self.s("floor-lamp")["brightness"]
            changes += now != last
            last = now
            seen.add(now)
            time.sleep(0.01)
        self.assertLessEqual({30, 100}, seen)
        self.assertLessEqual(changes, 6)                     # never quicker than one flash a second
        self.assertIn("fire mode is on", self.mode("theater", code=400)["error"])
        self.mode("fire", False)
        time.sleep(0.7)
        self.assertEqual((self.s("floor-lamp"), self.s("soldering-station")["on"]), (lamp, False))

    def test_away(self):
        start(self)
        self.mode("privacy")
        self.mode("away")
        d = self.view()["devices"]
        self.assertEqual([x["id"] for x in d if x["kind"] in ("light", "tv", "ac") and x["state"]["on"]], [])
        self.assertTrue(self.s("string-lights")["on"])       # nobody chose this plug
        self.assertEqual([m["name"] for m in self.view()["modes"]["list"] if m["on"]], ["privacy", "away"])

    def test_one_that_fails_is_named(self):
        start(self)
        fails = mock.patch.object(type(self.home.of("tv")), "command", autospec=True, side_effect=lambda a, i, *_: (_ for _ in ()).throw(KeyError("x")) if i == "tv" else None)
        with fails:
            self.assertEqual([f["name"] for f in self.mode("theater")["failed"]], ["TV"])

    def test_choices(self):
        start(self)
        self.post("setup/modes", {"modes": {"theater": {"room": "Desk"}, "fire": {"cut": ["desk-fan"]}}})
        self.assertEqual((self.view()["modes"]["room"], self.view()["modes"]["chosen"]["fire"]), ("Desk", ["desk-fan"]))
        for bad in ({"fire": {"cut": ["nope"]}}, {"party": {}}, {"fire": {"cut": "desk-fan"}}, {"theater": {"lights": 3}}, [], {"fire": 5}):
            self.post("setup/modes", {"modes": bad}, 400)
        self.post("setup/change", {"id": "desk-fan", "remove": True})
        self.assertEqual(self.view()["modes"]["chosen"]["fire"], [])
        self.mode("party", code=400)
        self.post("mode", {"name": "theater", "on": 1}, 400)

    def test_nothing_to_do(self):
        start(self, demo=False)
        for m in modes.NAMES:
            self.assertIn("needs a", self.mode(m, code=400)["error"])


class Notes(unittest.TestCase):
    def book(self, folder, **kw):
        a = Assist(Path(folder) / "assist.db", lambda: None, **kw)
        self.addCleanup(a.stop)
        return a, lambda **b: a.command(mock.Mock(body=b))

    def test_timer_rings_and_stops(self):
        with tempfile.TemporaryDirectory() as f:
            a, do = self.book(f)
            a.begin()
            do(do="timer", seconds=1, label="Tea")
            until(self, lambda: a.view()["clock"][0]["ringing"])
            id = a.view()["clock"][0]["id"]
            do(do="snooze", id=id)
            self.assertAlmostEqual(a.view()["clock"][0]["due"], time.time() + 540, delta=2)
            a.look(time.time() + 545)
            self.assertTrue(a.view()["clock"][0]["ringing"])
            self.assertEqual(do(do="stop", id=id)["clock"], [])

    def test_alarms(self):
        noon = time.mktime((2026, 12, 31, 12, 0, 0, 0, 0, -1))           # a Thursday
        at = lambda t: time.strftime("%a %H:%M", time.localtime(t))      # noqa: E731
        self.assertEqual([at(next_time(*x, noon)) for x in (("06:45", ""), ("13:00", ""), ("06:45", "01234"), ("06:45", "5"), ("12:00", "3"))], ["Fri 06:45", "Thu 13:00", "Fri 06:45", "Sat 06:45", "Thu 12:00"])
        with tempfile.TemporaryDirectory() as f:
            a, do = self.book(f)
            id = do(do="alarm", at="06:45", days=[0, 1, 2, 3, 4, 5, 6])["clock"][0]["id"]
            due = a.view()["clock"][0]["due"]
            a.look(due + 1)
            self.assertTrue(a.view()["clock"][0]["ringing"])
            a.look(due + 2 + assist.RINGS["alarm"])          # nobody came
            c = a.view()["clock"][0]
            self.assertEqual((bool(c["ringing"]), c["missed"], c["due"] > due), (False, 1, True))
            self.assertIsNone(do(do="switch", id=id, on=False)["clock"][0]["due"])

    def test_the_app_was_off(self):
        with tempfile.TemporaryDirectory() as f:
            a, do = self.book(f)
            do(do="timer", seconds=60, label="Eggs")
            do(do="add", text="Milk")
            b, _ = self.book(f)
            b.look(time.time() + 120)
            self.assertEqual((bool(b.view()["clock"][0]["ringing"]), b.view()["list"][0]["text"]), (True, "Milk"))
            do(do="timer", seconds=60, label="Rice")
            b.look(time.time() + 7200)                       # far too late to ring
            self.assertEqual([(c["label"], bool(c["ringing"]), c["missed"]) for c in b.view()["clock"] if c["label"] == "Rice"], [("Rice", False, 1)])

    def test_list_and_mistakes(self):
        with tempfile.TemporaryDirectory() as f:
            a, do = self.book(f)
            id = do(do="add", text=" Milk ")["list"][0]["id"]
            do(do="tick", id=id, done=True)
            self.assertEqual([(x["text"], x["done"]) for x in do(do="add", text="milk")["list"]], [("Milk", 0)])
            do(do="tick", id=id, done=True)
            self.assertEqual(do(do="clear")["list"], [])
            for bad in ({}, {"do": "x"}, {"do": ["add"]}, {"do": "add", "text": " "}, {"do": "add", "text": "x" * 201}, {"do": "timer", "seconds": 0}, {"do": "timer", "seconds": True}, {"do": "timer", "seconds": float("nan")},
                        {"do": "alarm", "at": "25:00"}, {"do": "alarm", "at": "06:45", "days": [7]}, {"do": "stop", "id": 99}, {"do": "tick", "id": "1; drop", "done": True}):
                with self.assertRaises(assist.Error, msg=str(bad)):
                    do(**bad)


class Mcp(Case):
    def talk(self, *messages, folder=None):
        r = subprocess.run([sys.executable, "-m", "spark_home.mcp", "--url", "http://localhost:%d" % self.port, "--folder", folder or "/nowhere"], cwd=ROOT, input="".join(m if isinstance(m, str) else json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return [json.loads(line) for line in r.stdout.splitlines()]

    def call(self, *calls, **kw):
        out = self.talk(*[{"id": n, "method": "tools/call", "params": {"name": name, "arguments": a}} for n, (name, a) in enumerate(calls)], **kw)
        return [(o["result"]["content"][0]["text"] if o["result"]["isError"] else json.loads(o["result"]["content"][0]["text"])) for o in out]

    def test_handshake(self):
        start(self)
        a, b, c, d, e = self.talk({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}, {"id": "p", "method": "ping"}, {"id": 3, "method": "nope"}, "{oops\n")
        self.assertEqual((a["result"]["protocolVersion"], a["result"]["serverInfo"]["name"], len(b["result"]["tools"]), c["id"], d["error"]["code"], e["error"]["code"]), ("2025-06-18", "spark-home", 11, "p", -32601, -32700))
        for t in b["result"]["tools"]:
            self.assertLessEqual(set(t["inputSchema"]["required"]), set(t["inputSchema"]["properties"]))

    def test_everything(self):
        start(self)
        out = self.call(("home_status", {}), ("set_light", {"device": "Floor Lamp", "brightness": 33, "color": "#ff8800"}), ("set_plug", {"device": "desk-fan", "on": True}), ("set_climate", {"device": "Window AC", "on": True, "target": 70, "mode": "cool"}),
                        ("set_tv", {"device": "TV", "on": True, "button": "Input"}), ("set_speaker", {"device": "Desk Speaker", "volume": 12}), ("set_mode", {"mode": "privacy", "on": True}), ("set_timer", {"minutes": 5, "label": "Pasta"}),
                        ("set_alarm", {"at": "07:10", "days": [5, 6]}), ("shopping_list", {"add": ["Bread"], "done": ["oat milk"]}))
        s = {d["id"]: d["state"] for d in self.view()["devices"]}
        self.assertEqual((s["floor-lamp"]["brightness"], s["floor-lamp"]["rgb"], s["desk-fan"]["on"], s["window-ac"]["on"], s["window-ac"]["target"], s["tv"]["on"], s["tv"]["last"], s["desk-speaker"]["volume"]), (33, "#ff8800", True, True, 70, True, "Input", 12))
        self.assertEqual((out[6]["on"], out[6]["facts"]["off"], out[6]["facts"]["ears"][0]["listening"]), (["privacy"], 6, True))
        self.assertEqual({x["text"]: x["done"] for x in out[9]}, {"Oat milk": 1, "Coffee filters": 0, "AA batteries": 0, "Dish soap": 1, "Bread": 0})
        self.assertEqual([c["label"] for c in out[8]], ["Pasta", "Wake up", "Alarm"] if out[8][1]["label"] == "Wake up" else ["Pasta", "Alarm", "Wake up"])
        timer = [c["id"] for c in out[7] if c["label"] == "Pasta"][0]
        self.assertNotIn("Pasta", str(self.call(("remove_timer_or_alarm", {"id": timer}))[0]))

    def test_mistakes_read_well(self):
        start(self)
        got = self.call(("set_light", {"device": "Moon"}), ("set_light", {"device": "TV", "on": True}), ("set_light", {"device": "Floor Lamp", "brightness": 500}), ("set_plug", {"device": "Desk Fan"}), ("set_plug", {"device": "Desk Fan", "on": True, "force": 1}), ("open_door", {}))
        for text, words in zip(got, ("There is no Moon here. There is: Floor Lamp", "There is no TV here", "100", "on is missing", "Unknown: force", "no tool called")):
            self.assertIn(words, text)

    def test_nothing_secret_and_not_running(self):
        start(self, demo=False)
        self.post("setup/add", {"devices": [{"name": "Orb", "adapter": "local_http", "type": "orb", "url": "http://127.0.0.1:9", "key": "orbsecret"},
                                            {"name": "TV", "adapter": "lan_ir", "type": "tv", "blaster": "http://127.0.0.1:9", "codes": {"Power": "nec 0x44 0x08"}}]})
        text = json.dumps(self.call(("home_status", {})))
        for secret in ("orbsecret", "127.0.0.1", "0x44"):
            self.assertNotIn(secret, text)
        self.port = 9
        self.assertIn("isn't running", self.call(("home_status", {}))[0])

    def test_with_a_key(self):
        with tempfile.TemporaryDirectory() as folder:
            start(self, lan=True, folder=folder)
            self.assertIn("key", self.call(("home_status", {}))[0])
            self.assertEqual(self.call(("home_status", {}), folder=folder)[0]["home"], "Demo Home")


if __name__ == "__main__":
    unittest.main()
