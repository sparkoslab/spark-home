"""home.yaml: what is read, what is refused and in which words, and that writing never loses anything."""
import os
import tempfile
import unittest
from pathlib import Path

from spark_home import config, layout
from spark_home.adapters import all_adapters
from spark_home.adapters.demo import HOME

try:
    import yaml
except ImportError:
    yaml = None

A = all_adapters()
ODD = {"home": "Bob's \"place\": #1 - ünï 日本 \u2028 \x85 \\ end", "n": 3, "f": 2.5, "yes": True, "nothing": None, "text": "true", "digits": "0123", "date": "2026-12-31",
       "devices": [{"name": "- x: y", "buttons": {"Vol +": "http://192.168.1.50/a?b=c#d", "on": "é", "1": "one"}, "deep": {"list": [1, "2", False]}}, {"name": "b", "empty": ""}]}


class Reading(unittest.TestCase):
    def test_example(self):
        c = config.load(Path(__file__).resolve().parents[1] / "home.example.yaml", A)
        self.assertEqual([d["id"] for d in c["devices"]], ["floor-lamp", "front-door", "garage", "3d-printer", "glass-orb", "window-ac", "tv", "fan", "heater-plug", "desk-plug", "kitchen-speaker", "smoke-ear", "thermostat"])
        self.assertEqual(c["devices"][6]["codes"]["Vol +"], "nec 0x04 0x02")
        self.assertEqual(c["home"], "My Home")

    def test_by_hand(self):
        got = config.parse("\ufeff---\na: 1 # note\nb: 'it''s'\nlist:\n- x\n-\n  k: v\n- k: v # c\n  j: \"a # b\"\nu: http://h:80/#x\nz:\nm:\n    deep: ~\n")
        self.assertEqual(got, {"a": 1, "b": "it's", "list": ["x", {"k": "v"}, {"k": "v", "j": "a # b"}], "u": "http://h:80/#x", "z": None, "m": {"deep": None}})
        self.assertEqual(config.parse("# only a comment\n\n"), {})

    def test_mistakes_name_the_line(self):
        for text, line in (("a: 1\n\tb: 2", 2), ("a: 1\n   b: 2", 2), ("a: 1\na: 2", 2), ("a: |\n  x", 1), ("a: \"x", 1), ("hello", 1), ("a: [x, y]", 1), ("a: 'x", 1), ("a:\n    b: 1\n  c: 2", 3), ("a: &x 1", 1)):
            with self.assertRaisesRegex(config.ConfigError, "line %d:" % line, msg=text):
                config.check(config.parse(text), A)

    def test_wrong_entries(self):
        ok = {"name": "L", "adapter": "lan_kasa", "host": "192.168.1.50"}
        for bad, words in (({"name": ""}, "needs a name"), ({**ok, "adapter": "magic"}, "adapter is one of"), ({**ok, "host": 5}, "needs host"), ({**ok, "id": "../x"}, "id is only"),
                           ({"name": "C", "adapter": "local_http", "type": "camera"}, "needs url"), ({"name": "C", "adapter": "local_http", "type": "camera", "url": "ftp://x"}, "needs an address like"),
                           ({"name": "C", "adapter": "local_http", "type": "camera", "url": "http://h:99999/"}, "needs an address like"), ({"name": "C", "adapter": "local_http", "type": "tv"}, "type is one of"),
                           ({"name": "C", "adapter": "local_http", "type": "bridge", "url": "http://h", "kind": "rocket"}, "kind is one of"),
                           ({"name": "C", "adapter": "local_http", "type": "bridge", "url": "http://h", "kind": "light", "can": {"brightness": [5, 1]}}, "can: is written"),
                           ({"name": "C", "adapter": "local_http", "type": "camera", "url": "http://h", "key": "a\r\nX: y"}, "the key has"), ({"name": "D", "adapter": "demo", "kind": "x"}, "kind is one of light")):
            with self.assertRaisesRegex(config.ConfigError, words, msg=str(bad)):
                config.check({"devices": [bad]}, A)
        with self.assertRaisesRegex(config.ConfigError, "two devices"):
            config.check({"devices": [{**ok, "id": "l"}, {**ok, "id": "l"}]}, A)
        for bad in ([], {"devices": "x"}, {"kasa": "me", "devices": []}):
            with self.assertRaises(config.ConfigError):
                config.check(bad, A)
        self.assertEqual([d["id"] for d in config.check({"devices": [ok, dict(ok)]}, A)["devices"]], ["l", "l-2"])


class Writing(unittest.TestCase):
    def test_round_trip(self):
        for c in (ODD, HOME):
            self.assertEqual(config.parse(config.dump(c)), c)

    @unittest.skipUnless(yaml, "PyYAML is not installed")
    def test_other_yaml_readers_agree(self):
        for c in (ODD, HOME):
            self.assertEqual(yaml.safe_load(config.dump(c)), c)
        text = (Path(__file__).resolve().parents[1] / "home.example.yaml").read_text()
        self.assertEqual(yaml.safe_load(text), config.parse(text))

    def test_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "new" / "home.yaml"
            config.save(f, {"home": "One", "devices": []})
            config.save(f, {"home": "Two", "devices": []})
            self.assertEqual(config.load(f, A)["home"], "Two")
            self.assertIn("One", f.with_name("home.yaml.bak").read_text())
            if os.name == "posix":
                self.assertEqual({p.stat().st_mode & 0o777 for p in f.parent.iterdir()}, {0o600})
            self.assertEqual(sorted(p.name for p in f.parent.iterdir()), ["home.yaml", "home.yaml.bak"])


class Panes(unittest.TestCase):
    def test_checks(self):
        good = {"id": "a", "type": "clock", "ref": "", "w": 1, "h": 1}
        self.assertEqual(layout.clean([good]), [good])
        for bad in ("x", [1], [good, good], [{**good, "w": 5}], [{**good, "h": 0}], [{**good, "w": True}], [{**good, "type": "x"}], [{**good, "ref": 3}]):
            with self.assertRaises(ValueError):
                layout.clean(bad)

    def test_damaged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "layout.json"
            self.assertIsNone(layout.load(f))
            f.write_text("{oops")
            self.assertIsNone(layout.load(f))
            layout.save(f, [{"id": "a", "type": "clock", "ref": "", "w": 1, "h": 1}])
            self.assertEqual(len(layout.load(f)), 1)


if __name__ == "__main__":
    unittest.main()
