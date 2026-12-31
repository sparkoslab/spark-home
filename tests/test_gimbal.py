"""Cameras that turn, and the REC badge: what is accepted, how far it goes, and that it never claims a recording nobody makes."""
import unittest

from spark_home import safe
from spark_home.adapters.base import BadCommand, clean
from spark_home.adapters.demo import HOME, PTZ, Demo
from spark_home.adapters.local_http import LocalHttp

from .pretend import JPEG, Web
from .test_adapters import begin, until

CAM = "workshop-cam"


class Gimbal(unittest.TestCase):
    def setUp(self):
        self.a = begin(self, Demo, HOME["devices"])

    def do(self, action, value):
        self.a.command(CAM, action, clean(self.a.can(CAM), action, value))
        return self.a.state(CAM)

    def test_checks(self):
        can = self.a.can(CAM)
        self.assertEqual(clean(can, "look", {"pan": 12.3456}), {"pan": 12.35})
        for action, value in (("look", None), ("look", {}), ("look", []), ("look", {"pan": 101}), ("look", {"tilt": -101}), ("look", {"zoom": 0.5}), ("look", {"zoom": 4.1}), ("look", {"pan": True}),
                              ("look", {"pan": "5"}), ("look", {"pan": float("nan")}), ("look", {"pan": 1, "asleep": False}), ("gimbal", "spin"), ("gimbal", ["home"]), ("sleep", 1), ("sleep", None)):
            with self.assertRaises(BadCommand, msg=str((action, value))):
                clean(can, action, value)
        for action, value in (("look", {"pan": 1}), ("gimbal", "home"), ("sleep", True)):
            with self.assertRaises(BadCommand, msg="a camera that doesn't turn"):
                clean(self.a.can("living-room-cam"), action, value)

    def test_it_stops_at_the_edge(self):
        for zoom in (1, 2, 4):
            s = self.do("look", {"pan": 100, "tilt": -100, "zoom": zoom})
            self.assertAlmostEqual(s["pan"], 100 * (1 - 1 / PTZ["window"] / zoom), delta=0.01)
            self.assertEqual(s["tilt"], -s["pan"])
        self.assertLess(self.do("look", {"zoom": 1})["pan"], 34)       # zooming out brings it back inside

    def test_home_and_sleep(self):
        self.do("look", {"pan": 20, "tilt": 10, "zoom": 2})
        self.do("gimbal", "set home")
        self.do("look", {"pan": -30, "zoom": 3})
        s = self.do("gimbal", "home")
        self.assertEqual((s["pan"], s["tilt"], s["zoom"]), (20, 10, 2))
        s = self.do("sleep", True)
        self.assertEqual((s["asleep"], s["rec"]), (True, False))
        with self.assertRaisesRegex(safe.DeviceError, "asleep"):
            self.a.picture(CAM)
        with self.assertRaisesRegex(BadCommand, "asleep"):
            self.do("look", {"pan": 0})
        self.assertTrue(self.do("sleep", False)["rec"])
        self.assertEqual(self.a.picture(CAM)[:2], b"\xff\xd8")


class Recording(unittest.TestCase):
    def rec(self, config):
        w = Web(self, {("GET", "/api/config"): config, ("GET", "/api/yard/latest.jpg"): JPEG})
        a = begin(self, LocalHttp, [{"name": "Yard", "type": "camera", "url": w.url, "camera": "yard"}])
        until(self, lambda: "rec" in a.state("yard"))
        self.assertTrue(a.state("yard")["online"])
        return a.state("yard")["rec"]

    def test_only_when_frigate_records(self):
        self.assertTrue(self.rec({"cameras": {"yard": {"record": {"enabled": True}}}}))
        for config in ({"cameras": {"yard": {"record": {"enabled": False}}}}, {"cameras": {"yard": {}}}, {"cameras": {}}, {}, []):
            self.assertFalse(self.rec(config), config)

    def test_a_plain_camera_says_nothing(self):
        w = Web(self, {("GET", "/cam.jpg"): JPEG})
        a = begin(self, LocalHttp, [{"name": "Yard", "type": "camera", "url": w.url + "/cam.jpg"}])
        until(self, lambda: a.state("yard")["online"])
        self.assertNotIn("rec", a.state("yard"))


if __name__ == "__main__":
    unittest.main()
