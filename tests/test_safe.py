"""Internet addresses are refused, whatever they are dressed up as."""
import socket
import unittest
from unittest import mock

from spark_home import safe

from .pretend import Web


def names(*addresses):
    return mock.patch("socket.getaddrinfo", lambda *a, **k: [(socket.AF_INET6 if ":" in x else socket.AF_INET, 1, 6, "", (x, 0)) for x in addresses])


class Local(unittest.TestCase):
    def test_addresses(self):
        for a in ("192.168.1.50", "127.0.0.1", "169.254.7.7", "::1", "fe80::1%en0", "fd12::1", "::ffff:192.168.1.50"):
            self.assertTrue(safe.is_local(a), a)
        for a in ("8.8.8.8", "1.1.1.1", "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808", "0.0.0.0", "::", "224.0.0.1", "100.128.0.1", "172.32.0.1"):
            self.assertFalse(safe.is_local(a), a)

    def test_every_address_of_a_name_counts(self):
        with names("192.168.1.50", "8.8.8.8"), self.assertRaises(safe.NotLocal):
            safe.look_up("two-faced.example")
        with names("8.8.8.8"):
            self.assertEqual(safe.look_up("x.example", allow_internet=True), ["8.8.8.8"])

    def test_nothing_is_sent_outside(self):
        with names("8.8.8.8"), mock.patch("socket.create_connection") as call:
            with self.assertRaises(safe.NotLocal):
                safe.ask("http://cloud.example/")
            call.assert_not_called()

    def test_goes_to_the_address_that_was_checked(self):
        with names("192.168.1.50"), mock.patch("socket.create_connection", side_effect=OSError) as call:
            with self.assertRaises(safe.DeviceError):
                safe.ask("http://lamp.example:81/")
            self.assertEqual(call.call_args[0][0], ("192.168.1.50", 81))

    def test_localhost_with_two_addresses(self):
        """A Mac answers "localhost" with ::1 first; a device program that listens on 127.0.0.1 only must still be found."""
        w = Web(self, {("GET", "/ok"): {"a": 1}})
        url, real, dialed = w.url.replace("127.0.0.1", "localhost") + "/ok", socket.getaddrinfo, []

        def look(host, port, *a, **k):
            if host != "localhost":
                dialed.append(host)                          # create_connection looks up the bare address it was given
                return real(host, port, *a, **k)
            return [(socket.AF_INET6, 1, 6, "", ("::1", port, 0, 0)), (socket.AF_INET, 1, 6, "", ("127.0.0.1", port))]
        with mock.patch("socket.getaddrinfo", look):
            self.assertEqual(safe.ask_json(url), {"a": 1})
        self.assertEqual(dialed, ["::1", "127.0.0.1"])
        self.assertEqual(safe.ask_json(url), {"a": 1})        # and with this computer's own answer

    def test_no_address_answers(self):
        with names("::1", "127.0.0.1"), mock.patch("socket.create_connection", side_effect=ConnectionRefusedError(61, "Connection refused")) as call:
            with self.assertRaisesRegex(safe.DeviceError, "can't reach it"):
                safe.ask("http://localhost:81/")
            self.assertEqual(call.call_count, 2)
        with names("::1", "8.8.8.8"), mock.patch("socket.create_connection") as call, self.assertRaises(safe.NotLocal):
            safe.ask("http://two-faced.example/")
        call.assert_not_called()

    def test_bad_addresses(self):
        for u in ("", None, "file:///etc/passwd", "http://", "192.168.1.50", "http://h:x/", "http://h/a b", "http://h/\r\nX: y"):
            with self.assertRaises(safe.DeviceError, msg=repr(u)):
                safe.ask(u)


class Asking(unittest.TestCase):
    def test_answers(self):
        w = Web(self, {("GET", "/ok"): {"a": 1}, ("GET", "/moved"): 302, ("GET", "/list"): [1], ("GET", "/key"): 401})
        self.assertEqual(safe.ask_json(w.url + "/ok"), {"a": 1})
        for path, words in (("/moved", "error 302"), ("/list", "not with the JSON"), ("/key", "wants a key"), ("/none", "nothing at that address")):
            with self.assertRaisesRegex(safe.DeviceError, words):
                safe.ask_json(w.url + path)
        self.assertEqual(len(w.seen), 5)                     # the redirect was not followed
        safe.ask(w.url.replace("//", "//me:p%40ss@") + "/ok")
        self.assertEqual(w.seen[-1][3]["Authorization"], "Basic bWU6cEBzcw==")


if __name__ == "__main__":
    unittest.main()
