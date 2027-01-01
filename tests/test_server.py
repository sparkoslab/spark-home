"""The whole server over HTTP: controls, the live feed, setup, the dashboard file, the locks, and the port."""
import argparse
import contextlib
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from spark_home import web
from spark_home.__main__ import build, main
from spark_home.adapters.lan_kasa import Kasa
from spark_home.hub import Home

from .pretend import JPEG, Web

ROOT = Path(__file__).resolve().parents[1]


def start(test, demo=True, lan=False, folder=None):
    if not folder:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        folder = tmp.name
    home = Home(Path(folder), demo)
    site = build(home)
    srv = web.start(site, argparse.Namespace(port=0, lan=lan, demo=False, host_name=[]), folder)
    home.begin()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    test.addCleanup(srv.server_close)
    test.addCleanup(srv.shutdown)
    test.addCleanup(home.stop)
    test.port, test.home, test.site = srv.server_address[1], home, site
    return srv


class Case(unittest.TestCase):
    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            c.request(method, path, json.dumps(body) if body is not None else None, {k.replace("_", "-"): v for k, v in headers.items()})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def post(self, path, body, code=200):
        got, out = self.ask("POST", "/api/" + path, body, X_Spark="1")
        self.assertEqual(got, code, out)
        return json.loads(out)

    def view(self):
        return json.loads(self.ask("GET", "/api/home")[1])


class Controls(Case):
    def test_commands(self):
        start(self)
        self.assertEqual(self.post("command", {"id": "floor-lamp", "do": "brightness", "value": 33})["state"]["brightness"], 33)
        self.assertEqual({d["id"]: d for d in self.view()["devices"]}["floor-lamp"]["state"]["brightness"], 33)
        for body, code in (({}, 404), ({"id": "nope", "do": "power", "value": True}, 404), ({"id": ["x"]}, 404), ({"id": "floor-lamp"}, 400), ({"id": "floor-lamp", "do": "target", "value": 70}, 400),
                           ({"id": "floor-lamp", "do": "brightness", "value": 1e999}, 400), ({"id": "floor-lamp", "do": ["power"], "value": True}, 400), ({"id": "front-door-cam", "do": "power", "value": True}, 400)):
            self.assertIn("error", self.post("command", body, code), body)

    def test_pictures(self):
        start(self)
        self.assertEqual(self.ask("GET", "/api/picture?id=front-door-cam")[1][:2], b"\xff\xd8")
        self.assertEqual(self.ask("GET", "/api/picture?id=floor-lamp")[0], 503)
        self.assertEqual(self.ask("GET", "/api/picture")[0], 404)

    def test_live_feed(self):
        start(self)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        self.addCleanup(c.close)
        c.request("GET", "/api/events")
        r = c.getresponse()
        self.assertTrue(json.loads(r.readline()[6:])["demo"])
        self.post("command", {"id": "desk-fan", "do": "power", "value": True})
        end = time.time() + 10
        while time.time() < end:
            line = r.readline()
            if line.startswith(b"data: ") and [d for d in json.loads(line[6:])["devices"] if d["id"] == "desk-fan"][0]["state"]["on"]:
                return
        self.fail("the change never arrived")


class Dashboard(Case):
    def test_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            start(self, folder=folder)
            first = self.view()["panes"]
            self.assertGreater(len(first), 4)
            mine = [{"id": "z", "type": "room", "ref": "Desk", "w": 3, "h": 2}]
            self.post("layout", {"panes": mine})
            start(self, folder=folder)                       # as after a restart
            self.assertEqual(self.view()["panes"], mine)
            self.post("layout", {"panes": [{"id": "z", "type": "room", "ref": "Desk", "w": 99, "h": 2}]}, 400)
            self.assertEqual(self.view()["panes"], mine)
            self.assertEqual(self.post("layout", {"panes": None})["panes"], first)


class Setup(Case):
    def test_demo(self):
        start(self)
        found = self.post("setup/find", {"adapter": "demo"})["found"]
        self.assertEqual([f["name"] for f in found], ["Hallway Lamp", "Coffee Maker"])
        self.assertEqual(self.post("setup/add", {"devices": found})["added"], ["hallway-lamp", "coffee-maker"])
        self.assertIn("Hallway", self.view()["rooms"])
        self.assertEqual(self.post("setup/find", {"adapter": "demo"})["found"], [])
        self.assertTrue(self.home.file.exists())

    def test_own_home(self):
        w = Web(self, {("GET", "/cam.jpg"): JPEG})
        with tempfile.TemporaryDirectory() as folder:
            start(self, demo=False, folder=folder)
            self.assertEqual((self.view()["devices"], self.home.file.exists()), ([], False))
            cam = {"name": "Garage", "room": "Garage", "adapter": "local_http", "type": "camera", "url": w.url + "/cam.jpg"}
            self.assertEqual(self.post("setup/add", {"devices": [cam, cam]})["added"], ["garage", "garage-2"])
            self.assertEqual(self.ask("GET", "/api/picture?id=garage")[1], JPEG)
            self.post("setup/change", {"id": "garage-2", "remove": True})
            self.post("setup/change", {"id": "garage", "name": "Big Garage", "room": "Outside"})
            before = self.home.file.read_text()
            self.assertIn("url", self.post("setup/add", {"devices": [{"name": "X", "adapter": "local_http", "type": "camera"}]}, 400)["error"])
            self.post("setup/add", {"devices": []}, 400)
            self.post("setup/change", {"id": "nope", "remove": True}, 404)
            self.assertEqual(self.home.file.read_text(), before)
            start(self, demo=False, folder=folder)
            self.assertEqual([(d["id"], d["name"], d["room"], d["kind"]) for d in self.view()["devices"]], [("garage", "Big Garage", "Outside", "camera")])

    def test_secrets_stay_here(self):
        start(self, demo=False)
        self.assertFalse(json.loads(self.ask("GET", "/api/setup")[1])["kasa_sign_in"])
        self.post("setup/sign-in", {"username": "me@example.com", "password": "hunter2secret"})
        self.post("setup/add", {"devices": [{"name": "Orb", "adapter": "local_http", "type": "orb", "url": "http://127.0.0.1:9", "key": "orbsecret"}]})
        for p in ("home", "setup"):
            out = self.ask("GET", "/api/" + p)[1]
            for secret in (b"hunter2", b"orbsecret", b"example.com", b"127.0.0.1"):
                self.assertNotIn(secret, out)
        if os.name == "posix":
            self.assertEqual(self.home.file.stat().st_mode & 0o777, 0o600)
        self.post("setup/sign-in", {"username": "x"}, 400)


class Locks(Case):
    def test_other_web_pages_cannot_use_it(self):
        start(self)
        order = {"id": "floor-lamp", "do": "power", "value": False}
        self.assertEqual(self.ask("POST", "/api/command", order)[0], 403)
        self.assertEqual(self.ask("POST", "/api/command", order, X_Spark="1", Host="evil.example")[0], 403)
        self.assertTrue(self.view()["devices"][0]["state"]["on"])
        for p in ("/../__main__.py", "/%2e%2e/hub.py", "/..%2fhub.py", "//etc/passwd"):
            self.assertEqual(self.ask("GET", p)[0], 404, p)
        self.assertEqual(self.ask("POST", "/api/command", [1], X_Spark="1")[0], 400)

    def test_key(self):
        start(self, lan=True)
        for p in ("/", "/api/home", "/api/events", "/api/picture?id=front-door-cam", "/app.js"):
            self.assertEqual(self.ask("GET", p)[0], 401, p)
        self.assertEqual(self.ask("GET", "/?k=" + self.site.key)[0], 303)
        self.assertEqual(self.ask("GET", "/api/home", Cookie="spark_home_key=" + self.site.key)[0], 200)


class Starting(unittest.TestCase):
    def run_it(self, *args):
        with tempfile.TemporaryDirectory() as folder:
            return subprocess.run([sys.executable, "-m", "spark_home", "--folder", folder, *args], cwd=ROOT, capture_output=True, text=True, timeout=30)

    def test_busy_port(self):
        for host in ("127.0.0.1", "0.0.0.0"):
            with socket.create_server((host, 0)) as s:
                port = s.getsockname()[1]
                r = self.run_it("--demo", "--port", str(port))
            self.assertEqual(r.returncode, 1)
            self.assertRegex(r.stderr, r"^Port %d is already in use.*spark_home --demo --port \d+\n$" % port)
            self.assertNotIn("Traceback", r.stderr)

    @unittest.skipIf(os.name == "nt" or not os.getuid(), "an administrator can write anywhere")
    def test_a_folder_that_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, 0o500)
            r = subprocess.run([sys.executable, "-m", "spark_home", "--folder", d + "/new", "--port", "0"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout, len(r.stderr.splitlines())), (1, "", 1), r.stderr)
        self.assertIn("--folder", r.stderr)

    def test_impossible_port(self):
        r = self.run_it("--demo", "--port", "99999")
        self.assertEqual((r.returncode, "Traceback" in r.stderr), (1, False), r.stderr)

    def test_find_lists_and_stops(self):
        found = [{"name": "Lamp", "kind": "light", "where": "KL130 at 192.168.1.50", "note": "Needs a sign-in"}]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Kasa, "find", return_value=found), mock.patch.object(Kasa, "missing", return_value=""), contextlib.redirect_stdout(out):
            main(["--find", "--folder", folder])
        self.assertRegex(out.getvalue(), r"Lamp +light +KL130 at 192.168.1.50 +Needs a sign-in\n1 found")

    def test_mistake_in_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "home.yaml").write_text("home: x\ndevices:\n\t- a\n")
            r = subprocess.run([sys.executable, "-m", "spark_home", "--folder", folder, "--port", "1"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stderr), (1, "There is a mistake in home.yaml. line 3: indent with spaces, not tabs\n"))


if __name__ == "__main__":
    unittest.main()
