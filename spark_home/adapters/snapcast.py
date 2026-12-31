"""Speakers in several rooms that play the same thing at the same moment, with Snapcast (github.com/badaix/snapcast) on your own network.

    url: "http://192.168.1.50:1780"     the Snapcast server
    client: "Kitchen"                   the speaker's name or id there"""
import threading

from .. import safe
from ..safe import DeviceError
from .base import Adapter

LOOK = 5


def rpc(url, method, params=None, **how):
    j = safe.ask_json(url.rstrip("/") + "/jsonrpc", method="POST", body={"id": 1, "jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}, **how)
    if "error" in j:
        raise DeviceError("Snapcast says: %s" % str((j["error"] or {}).get("message"))[:120])
    return j.get("result") or {}


def speakers(url, **how):
    """[(client, group, is its stream playing)] of everything the server knows."""
    server = rpc(url, "Server.GetStatus", **how).get("server") or {}
    plays = {s.get("id"): s.get("status") == "playing" for s in server.get("streams") or []}
    return [(c, g, plays.get(g.get("stream_id"), False)) for g in server.get("groups") or [] for c in g.get("clients") or []]


def called(c):
    return (c.get("config") or {}).get("name") or (c.get("host") or {}).get("name") or c.get("id")


class Snapcast(Adapter):
    NAME, LABEL, BY_ADDRESS = "snapcast", "Speaker", True

    def __init__(self, *a):
        super().__init__(*a)
        self.how = {"allow_internet": self.options.get("allow_internet") is True}

    def start(self):
        for url in {d["url"] for d in self.devices.values()}:
            threading.Thread(target=self.watch, args=(url,), daemon=True).start()

    def kind(self, i):
        return "speaker"

    def can(self, i):
        return {"volume": [0, 100], "mute": True, "sync": True}

    def mine(self, url):
        return [i for i, d in self.devices.items() if d["url"] == url]

    def look(self, url):
        """Shows what the server says and returns {our id: (client, group)}."""
        all, out = speakers(url, **self.how), {}
        for i in self.mine(url):
            want = str(self.devices[i]["client"])
            hit = next((x for x in all if want in (x[0].get("id"), called(x[0]))), None)
            if not hit or not hit[0].get("connected"):
                self.set(i, online=False, error="that speaker is not connected to Snapcast")
                continue
            c, g, plays = hit
            v = c["config"]["volume"]
            self.set(i, online=True, error="", volume=round(v["percent"]), mute=bool(v["muted"] or g.get("muted")), group=g["id"], playing=plays)
            out[i] = (c, g)
        return out

    def watch(self, url):
        while True:
            try:
                self.look(url)
            except DeviceError as e:
                for i in self.mine(url):
                    self.set(i, online=False, error=str(e))
            except Exception as e:                           # an answer in a new shape must not end this thread
                for i in self.mine(url):
                    self.set(i, online=False, error="it sent an answer this app doesn't understand (%s)" % type(e).__name__)
            if self.stopped.wait(LOOK):
                return

    def command(self, i, action, value):
        url = self.devices[i]["url"]
        now = self.look(url)
        if i not in now:
            raise DeviceError(self.state(i)["error"])
        c, g = now[i]
        if action == "sync":
            if value:                                        # everybody of ours joins this speaker's group; who is in it already stays
                rpc(url, "Group.SetClients", {"id": g["id"], "clients": list(dict.fromkeys([x["id"] for x in g["clients"]] + [x[0]["id"] for x in now.values()]))}, **self.how)
        else:
            v = {"percent": c["config"]["volume"]["percent"], "muted": c["config"]["volume"]["muted"], **({"percent": value} if action == "volume" else {"muted": value})}
            rpc(url, "Client.SetVolume", {"id": c["id"], "volume": v}, **self.how)
            if action == "mute" and not value and g.get("muted"):
                rpc(url, "Group.SetMute", {"id": g["id"], "mute": False}, **self.how)
        self.look(url)

    @classmethod
    def wrong(cls, d):
        if not d.get("client"):
            return "needs client, the speaker's name in Snapcast"
        try:
            safe.split(d.get("url"))
        except DeviceError as e:
            return str(e)
        return ""

    @classmethod
    def find(cls, options, address=""):
        if not address:
            return []
        u, _ = safe.split(address if "://" in address else "http://" + address)
        base = "http://%s:%d" % ("[%s]" % u.hostname if ":" in u.hostname else u.hostname, u.port or 1780)
        try:
            found = speakers(base, timeout=2)
        except DeviceError:
            return []
        return [{"name": str(called(c)), "adapter": "snapcast", "kind": "speaker", "url": base, "client": c["id"], "where": "Snapcast at " + base} for c, _, _ in found if c.get("connected")]
