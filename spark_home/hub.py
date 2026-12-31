"""The home: what is in home.yaml, one adapter per make of device, and one picture of it all for every open page."""
import json
import threading
from pathlib import Path

from . import __version__, config, ir, layout, safe
from .adapters import all_adapters
from .adapters.base import BadCommand, clean
from .adapters.demo import HOME, heard
from .assist import Assist
from .modes import NAMES, Modes
from .safe import DeviceError
from .web import Error

ASIDE = ("where", "note", "asks", "id")                      # what a search adds for the page and home.yaml doesn't need


class Home:
    def __init__(self, folder, demo=False):
        self.demo, self.folder = demo, Path(folder) / "demo" if demo else Path(folder)
        self.file, self.layout_file = self.folder / "home.yaml", self.folder / "layout.json"
        self.adapters, self.running = all_adapters(), {}
        self.news, self.rev, self.saving = threading.Condition(), 0, threading.Lock()
        if self.file.exists():
            conf = config.load(self.file, self.adapters)
        else:
            conf = config.check(HOME if demo else {}, self.adapters)
        self.live = False
        self.use(conf)
        self.panes = layout.load(self.layout_file)
        self.modes, self.assist = Modes(self), Assist(self.folder / "assist.db", self.changed, demo)

    def begin(self):
        """Start talking to the devices. Not before the port is ours, so a second copy never touches them."""
        self.live = True
        for a in self.running.values():
            a.start()
        self.modes.begin()
        self.assist.begin()

    def changed(self):
        with self.news:
            self.rev += 1
            self.news.notify_all()

    def use(self, conf):
        """Switch to these settings: stop the adapters that run, start the ones that are needed."""
        old, self.conf, new = self.running, conf, {}
        for a in old.values():
            a.stop()
        for name in {d["adapter"] for d in conf["devices"]}:
            new[name] = self.adapters[name]([d for d in conf["devices"] if d["adapter"] == name], conf, self.changed)
            new[name].folder = self.folder
            if self.live:
                new[name].start()
        self.running = new
        self.changed()

    def stop(self):
        self.modes.stop()
        self.assist.stop()
        for a in self.running.values():
            a.stop()

    def of(self, id):
        for a in list(self.running.values()):
            if isinstance(id, str) and id in a.devices:
                return a
        raise Error(404, "no such device")

    # ---- what the page shows ----
    def view(self, _=None):
        devices, running = [], self.running
        for d in self.conf["devices"]:
            a = running.get(d["adapter"])
            if a and d["id"] in a.devices:
                devices.append({"id": d["id"], "name": d["name"], "room": d["room"], "kind": a.kind(d["id"]), "can": a.can(d["id"]), "state": a.state(d["id"]), **({"plug": d["plug"]} if d.get("plug") else {})})
        return {"app": __version__, "rev": self.rev, "demo": self.demo, "home": self.conf["home"], "rooms": list(dict.fromkeys(d["room"] for d in devices)),
                "devices": devices, "panes": self.panes if self.panes is not None else layout.default(devices), "arranged": self.panes is not None,
                "modes": self.modes.view(), "assist": self.assist.view()}

    def events(self, r):
        """The same view again each time something changes, for as long as the page is open."""
        h = r.handler
        h.close_connection = True
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.common()
        h.end_headers()
        sent = -1
        while True:
            with self.news:
                new = self.news.wait_for(lambda: self.rev != sent, 15)       # a sign of life every 15 s, so a dead page is noticed
                sent = self.rev
            h.wfile.write(b"data: " + json.dumps(self.view()).encode() + b"\n\n" if new else b": still here\n\n")
            h.wfile.flush()

    # ---- controls ----
    def command(self, r):
        a, id, action = self.of(r.body.get("id")), r.body.get("id"), r.body.get("do")
        try:
            value = clean(a.can(id), action, r.body.get("value"))
            if self.modes.private() and (action, value) in (("sleep", False), ("power", True)) and id in dict(self.modes.plan("privacy")):
                raise BadCommand("privacy mode is on, end it first")
            a.command(id, action, value)
        except BadCommand as e:
            raise Error(400, str(e)) from None
        except DeviceError as e:
            raise Error(502, str(e)) from None
        return {"id": id, "state": a.state(id)}

    def picture(self, r):
        id = r.arg("id")
        a = self.of(id)
        if self.modes.private() and a.kind(id) == "camera":
            raise Error(503, "privacy mode is on")
        try:
            got = a.picture(id)
        except DeviceError as e:
            raise Error(503, str(e)) from None
        return got, "image/png" if got[:4] == b"\x89PNG" else "image/jpeg"

    def mode(self, r):
        name, on = r.body.get("name"), r.body.get("on")
        if name not in NAMES or not isinstance(on, bool):
            raise Error(400, "which mode, on or off?")
        try:
            failed = self.modes.start(name) if on else self.modes.end(name)
        except BadCommand as e:
            raise Error(400, str(e)) from None
        return {"failed": failed, "modes": self.modes.view()}

    def arrange(self, r):
        try:
            panes = None if r.body.get("panes") is None else layout.clean(r.body["panes"])
        except ValueError as e:
            raise Error(400, str(e)) from None
        with self.saving:
            layout.save(self.layout_file, panes)
            self.panes = panes
        self.changed()
        return {"panes": self.view()["panes"]}

    # ---- setup ----
    def setup(self, _=None):
        k = self.conf.get("kasa") or {}
        return {"file": str(self.file).replace(str(Path.home()), "~", 1), "saved": self.file.exists(), "kasa_sign_in": bool(k.get("username") and k.get("password")),
                "adapters": {n: {"label": a.LABEL, "missing": a.missing()} for n, a in self.adapters.items() if (n == "demo") == self.demo}}

    def find(self, r):
        name, address = r.body.get("adapter"), r.body.get("address") or ""
        if name not in self.adapters and name != "address" or not isinstance(address, str):
            raise Error(400, "search for what?")
        try:
            many = [a for a in self.adapters.values() if a.BY_ADDRESS] if name == "address" else [self.adapters[name]]
            found = [f for a in many for f in a.find(self.conf, address.strip())]
        except DeviceError as e:
            raise Error(502, str(e)) from None
        same = lambda a, b: a.get("adapter") == b.get("adapter") and any(a.get(k) and [a.get(x) for x in ks] == [b.get(x) for x in ks]                  # noqa: E731
                                                                         for k, ks in (("mac", ("mac",)), ("host", ("host",)), ("url", ("url", "camera", "client", "node", "endpoint", "switch"))))
        return {"found": [{**f, "added": any(same(f, d) for d in self.conf["devices"])} for f in found]}

    def save(self, conf):
        """Check first, then write, then switch over. A mistake changes nothing."""
        try:
            conf = config.check(conf, self.adapters)
        except config.ConfigError as e:
            raise Error(400, str(e)) from None
        config.save(self.file, conf)
        self.use(conf)

    def add(self, r):
        new = r.body.get("devices")
        if not isinstance(new, list) or not new or not all(isinstance(d, dict) and isinstance(d.get("name"), str) for d in new):
            raise Error(400, "add which device?")
        with self.saving:
            used, out = {d["id"] for d in self.conf["devices"]}, []
            for d in new:
                id = config.slug(d["name"], used)
                used.add(id)
                out.append({"id": id, **{k: v for k, v in d.items() if k not in ASIDE + ("added",) and v not in (None, "")}})
            self.save({**self.conf, "devices": self.conf["devices"] + out})
        return {"added": [d["id"] for d in out], **self.setup()}

    def change(self, r):
        """A new name or room, or remove: true. The file before the change stays as home.yaml.bak."""
        self.of(r.body.get("id"))
        with self.saving:
            devices, modes = [], self.conf.get("modes") or {}
            for d in self.conf["devices"]:
                if d["id"] == r.body["id"]:
                    modes = {m: {k: [d["id"] if x == d["name"] else x for x in v if r.body.get("remove") is not True or x not in (d["id"], d["name"])] if isinstance(v, list) else v
                                 for k, v in (c or {}).items()} for m, c in modes.items()}      # a mode must not ask for a device that is gone or has a new name
                    if r.body.get("remove") is True:
                        continue
                    d = {**d, **{k: r.body[k] for k in ("name", "room") if isinstance(r.body.get(k), str) and r.body[k].strip()},
                         **({"plug": r.body["plug"]} if isinstance(r.body.get("plug"), str) else {})}
                devices.append(d)
            self.save({**self.conf, "devices": devices, "modes": modes})
        return self.setup()

    def choose(self, r):
        """What a mode works on: {"theater": {"room": "Den"}, "fire": {"cut": ["heater"]}, "away": {"plugs": []}}, any of them."""
        new = r.body.get("modes")
        if not isinstance(new, dict) or not all(isinstance(v, dict) for v in new.values()):
            raise Error(400, "choose what?")
        with self.saving:
            now = self.conf.get("modes") or {}
            self.save({**self.conf, "modes": {**now, **{k: {**(now.get(k) or {}), **v} for k, v in new.items()}}})
        return self.setup()

    # ---- infrared: learn a button, try a code ----
    def infrared(self, r):
        blaster, code, what = r.body.get("blaster") or "", r.body.get("code"), r.body.get("do")
        if not isinstance(blaster, str) or what not in ("learn", "try"):
            raise Error(400, "learn or try?")
        if self.demo:
            return {"code": heard()} if what == "learn" else {}
        how = {"allow_internet": self.conf.get("allow_internet") is True}
        try:
            if what == "learn":
                safe.split(blaster)
                return {"code": ir.learn(blaster, **how)}
            ir.send(blaster, code, **how)
            return {}
        except ir.CodeError as e:
            raise Error(400, str(e)) from None
        except DeviceError as e:
            raise Error(502, str(e)) from None

    def sign_in(self, r):
        user, password = r.body.get("username"), r.body.get("password")
        if not all(isinstance(x, str) and x for x in (user, password)):
            raise Error(400, "both fields, please")
        with self.saving:
            self.save({**self.conf, "kasa": {"username": user, "password": password}})
        return self.setup()
