"""Smart plugs that need no maker's app and no cloud (spark_home/plugs.py):

    type: esphome   url, and switch: the name of its switch. power: the name of its watts sensor, if it has one
    type: matter    url of your own Matter server, like ws://192.168.1.50:5580/ws, and node: the plug's number there
    type: tpap      host and mac, for Tapo and Kasa plugs with the newest firmware that were set up with Matter"""
import threading

from .. import plugs, safe
from ..safe import DeviceError
from .base import Adapter

LOOK = 5                                                     # seconds between two looks, so a press on the plug itself shows up here soon
SLOWEST = 60


class LanPlug(Adapter):
    NAME, LABEL, BY_ADDRESS = "lan_plug", "Smart plug", True

    def __init__(self, *a):
        super().__init__(*a)
        self.links = {i: plugs.TYPES[d["type"]](d, allow_internet=self.options.get("allow_internet") is True) for i, d in self.devices.items()}
        self.turn = {i: threading.Lock() for i in self.devices}

    def start(self):
        for i in self.devices:
            threading.Thread(target=self.watch, args=(i,), daemon=True).start()

    def kind(self, i):
        return "plug"

    def can(self, i):
        return {"power": True}

    def look(self, i):
        self.set(i, online=True, error="", **self.links[i].read())

    def watch(self, i):
        wait = LOOK
        while True:
            try:
                with self.turn[i]:
                    self.look(i)
                wait = LOOK
            except plugs.Refused as e:
                return self.set(i, online=False, error=str(e))
            except DeviceError as e:
                self.set(i, online=False, error=str(e))
                wait = min(wait * 2, SLOWEST)
            except Exception as e:                           # an answer in a new shape must not end this thread
                self.set(i, online=False, error="it sent an answer this app doesn't understand (%s)" % type(e).__name__)
            if self.stopped.wait(wait):
                return

    def command(self, i, action, value):
        try:
            with self.turn[i]:
                self.links[i].switch(value)
                self.look(i)
        except DeviceError as e:
            self.set(i, online=False, error=str(e))
            raise
        if self.state(i)["on"] != value:                     # it took the order and did nothing
            raise DeviceError("it was told to switch %s, but it is still %s" % (("on", "off") if value else ("off", "on")))

    # ---- Setup ----
    @classmethod
    def wrong(cls, d):
        if d.get("type") not in plugs.TYPES:
            return "type is one of " + ", ".join(plugs.TYPES)
        if d["type"] == "tpap":
            if not isinstance(d.get("host"), str) or not d["host"].strip() or len(plugs.plain(d.get("mac"))) != 12:
                return "needs host and mac, both are in your network's list of devices"
            return ""
        if d["type"] == "matter" and (type(d.get("node")) is not int or type(d.get("endpoint", 1)) is not int):
            return "needs node, the plug's number in your Matter server"
        try:
            url = str(d.get("url") or "")
            safe.split("http" + url[2:] if d["type"] == "matter" and url.startswith("ws") else url)
        except DeviceError as e:
            return str(e)
        return ""

    @classmethod
    def find(cls, options, address=""):
        """At one address you typed: a Matter server's plugs, or an ESPHome plug whose switch is called Relay or Switch."""
        if not address:
            return []
        u, port = safe.split(address if "://" in address else "http://" + address)
        safe.look_up(u.hostname)
        host, out = "[%s]" % u.hostname if ":" in u.hostname else u.hostname, []
        for p in dict.fromkeys((u.port, 80, 5580)):
            if not p or p == 80 and port not in (80, 5580):
                continue
            base = "http://%s:%d" % (host, p)
            try:
                for n in plugs.matter(base.replace("http", "ws", 1) + "/ws", "get_nodes") or []:
                    out += cls.node(n, base.replace("http", "ws", 1) + "/ws")
                continue
            except DeviceError as e:
                if "can't reach" in str(e):
                    continue
            for name in ("Relay", "Switch"):
                try:
                    plugs.Esphome({"url": base, "switch": name}).read()
                    out.append({"name": "Smart Plug", "adapter": "lan_plug", "type": "esphome", "kind": "plug", "url": base, "switch": name, "where": "ESPHome at " + base})
                    break
                except DeviceError:
                    pass
        return out

    @staticmethod
    def node(n, url):
        a, out = n.get("attributes") or {}, []
        for end in sorted(int(k.split("/")[0]) for k in a if k.endswith("/6/0")):
            types = [t.get("0", t.get("deviceType")) for t in a.get("%d/29/0" % end) or [] if isinstance(t, dict)]
            if any(t in (0x010A, 0x010B) for t in types):    # On/Off Plug-in Unit, Dimmable Plug-in Unit
                out.append({"name": str(a.get("0/40/5") or a.get("0/40/3") or "Matter plug"), "adapter": "lan_plug", "type": "matter", "kind": "plug", "url": url, "node": n["node_id"], "endpoint": end,
                            "where": "Matter, number %d" % n["node_id"]})
        return out
