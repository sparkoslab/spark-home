"""python3 -m spark_home.mcp      lets an AI on this computer use the running Spark Home, over MCP (stdio)

It has no devices of its own: it asks the app at http://localhost:8335, with the same checks a tap on the page gets. Camera pictures,
addresses, codes and sign-ins are never handed to the AI. What it does get, names, rooms, what is on and your lists, goes wherever that
AI runs: with a cloud model that is their computer, with a local one it stays home."""
import argparse
import http.client
import json
import os
import sys
import urllib.parse
from pathlib import Path

from . import __version__
from .web import COOKIE

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
DEVICE = {**STR, "description": "The device's name or id, from home_status"}


def tool(name, text, must=(), **props):
    return {"name": name, "description": text, "inputSchema": {"type": "object", "properties": props, "required": list(must), "additionalProperties": False}}


TOOLS = [
    tool("home_status", "Everything at home right now: rooms, devices and their state, house modes, timers, alarms and the shopping list. Look here first for the names. One-way infrared devices show what was sent last, not a measurement."),
    tool("set_light", "Switch a light, dim it, or change its color or white. Setting a brightness or color also switches it on.", ["device"], device=DEVICE, on=BOOL, brightness={**INT, "description": "Percent, 1 to 100"},
         color={**STR, "description": "Like #ff8800"}, kelvin={**INT, "description": "White: about 2700 is warm, 6500 is daylight"}),
    tool("set_plug", "Switch a smart plug on or off.", ["device", "on"], device=DEVICE, on=BOOL),
    tool("set_climate", "An air conditioner or a thermostat: power, target temperature in Fahrenheit, mode.", ["device"], device=DEVICE, on={**BOOL, "description": "Air conditioners only. A thermostat uses mode off"}, target=INT, mode={**STR, "description": "Such as cool, heat, fan, off. home_status lists what this device knows"}),
    tool("set_tv", "Switch a TV or receiver on or off, or press one of its remote's buttons.", ["device"], device=DEVICE, on=BOOL, button={**STR, "description": "One of the buttons home_status lists for it"}),
    tool("set_speaker", "Volume or mute of one speaker.", ["device"], device=DEVICE, volume={**INT, "description": "Percent, 0 to 100"}, mute=BOOL),
    tool("set_mode", "Start or end a house mode: theater, music, privacy (cameras and microphones off, the smoke alarm ear stays on), away, or fire (cuts the chosen plugs and flashes every light; only in a real emergency or when the person asks for it). Fire calls nobody.",
         ["mode", "on"], mode={**STR, "enum": ["theater", "music", "privacy", "away", "fire"]}, on=BOOL),
    tool("set_timer", "Start a timer. It rings on the open Spark Home page.", ["minutes"], minutes={"type": "number"}, label=STR),
    tool("set_alarm", "Set an alarm on the wall clock of the computer that runs Spark Home.", ["at"], at={**STR, "description": "24-hour time like 06:45"}, days={"type": "array", "items": INT, "description": "0 is Monday, 6 is Sunday. Leave out for the next time only"}, label=STR),
    tool("remove_timer_or_alarm", "Take away a timer or an alarm, by its id from home_status.", ["id"], id=INT),
    tool("shopping_list", "Add things to the shopping list, or tick things off.", [], add={"type": "array", "items": STR}, done={"type": "array", "items": STR}),
]


class Problem(Exception):
    """Something the AI should read and can act on."""


class App:
    def __init__(self, url, folder):
        self.u, self.folder = urllib.parse.urlsplit(url), folder

    def ask(self, path, body=None):
        head = {"X-Spark": "1", "Content-Type": "application/json"}
        key = Path(self.folder) / "key"
        if key.exists():                                     # there only after a start with --lan
            head["Cookie"] = "%s=%s" % (COOKIE, key.read_text().strip())
        kind = http.client.HTTPSConnection if self.u.scheme == "https" else http.client.HTTPConnection
        c = kind(self.u.hostname, self.u.port, timeout=60)
        try:
            c.request("POST" if body is not None else "GET", "/api/" + path, None if body is None else json.dumps(body), head)
            r = c.getresponse()
            out = json.loads(r.read())
        except (OSError, ValueError, http.client.HTTPException):
            raise Problem("Spark Home isn't running at %s. Start it with: python3 -m spark_home" % self.u.geturl()) from None
        finally:
            c.close()
        if r.status != 200:
            raise Problem(out.get("error") or "error %d" % r.status)
        return out

    # ---- the tools ----
    def status(self):
        h = self.ask("home")
        hide = ("home", "group", "playing", "error")
        mode = lambda m: {"mode": m["name"], "on": m["on"], **({"cannot_start": m["why"]} if m["why"] else {}), **({"did_not_work": m["failed"]} if m["failed"] else {})}      # noqa: E731
        return {"home": h["home"], "made_up_demo_home": h["demo"], "modes": [mode(m) for m in h["modes"]["list"]], "privacy_facts": {k: h["modes"]["facts"][k] for k in ("cameras", "off", "hidden", "mics", "mics_off", "ears")},
                "devices": [{"id": d["id"], "name": d["name"], "room": d["room"], "kind": d["kind"], **{k: v for k, v in d["can"].items() if k in ("buttons", "modes", "target")},
                             "state": {k: v for k, v in d["state"].items() if k not in hide and v is not None}, **({"problem": d["state"]["error"]} if d["state"].get("error") else {})} for d in h["devices"]],
                "timers_and_alarms": h["assist"]["clock"], "shopping_list": h["assist"]["list"]}

    def device(self, name, *kinds):
        all = [d for d in self.ask("home")["devices"] if d["kind"] in kinds]
        want = str(name).strip().casefold()
        hit = [d for d in all if want in (d["id"], d["name"].casefold())]
        if len(hit) != 1:
            raise Problem(("Two devices are called %s, use the id. " if hit else "There is no %s here. ") % name + "There is: " + ", ".join("%s (%s)" % (d["name"], d["id"]) for d in all))
        return hit[0]

    def tell(self, d, orders):
        orders = [(k, v) for k, v in orders if v is not None]
        if not orders:
            raise Problem("Nothing to change was given.")
        for k, v in orders:
            state = self.ask("command", {"id": d["id"], "do": k, "value": v})["state"]
        return {"device": d["name"], "state": state}

    def call(self, name, a):
        known = next((t for t in TOOLS if t["name"] == name), None)
        if not known:
            raise Problem("There is no tool called %s." % name)
        s = known["inputSchema"]
        for k in s["required"]:
            if a.get(k) is None:
                raise Problem("%s is missing." % k)
        odd = set(a) - set(s["properties"])
        if odd:
            raise Problem("Unknown: " + ", ".join(sorted(odd)))
        if name == "home_status":
            return self.status()
        if name == "set_light":
            d = self.device(a["device"], "light")
            off = a.get("on") is False
            return self.tell(d, [("color", a.get("color")), ("kelvin", a.get("kelvin")), ("brightness", a.get("brightness")), ("power", a.get("on") if off or not {"color", "kelvin", "brightness"} & set(a) else None)])
        if name == "set_plug":
            return self.tell(self.device(a["device"], "plug"), [("power", a["on"])])
        if name == "set_climate":
            d, on = self.device(a["device"], "ac", "climate"), a.get("on")
            return self.tell(d, [("power", on)] if on is False else [("power", on), ("mode", a.get("mode")), ("target", a.get("target"))])
        if name == "set_tv":
            return self.tell(self.device(a["device"], "tv", "remote"), [("power", a.get("on")), ("press", a.get("button"))])
        if name == "set_speaker":
            return self.tell(self.device(a["device"], "speaker"), [("volume", a.get("volume")), ("mute", a.get("mute"))])
        if name == "set_mode":
            out = self.ask("mode", {"name": a["mode"], "on": a["on"]})
            return {"on": [m["name"] for m in out["modes"]["list"] if m["on"]], "did_not_work": out["failed"], "facts": out["modes"]["facts"]}
        if name == "set_timer":
            if isinstance(a["minutes"], bool) or not isinstance(a["minutes"], (int, float)):
                raise Problem("minutes is a number.")
            return self.ask("assist", {"do": "timer", "seconds": a["minutes"] * 60, **({"label": a["label"]} if a.get("label") else {})})["clock"]
        if name == "set_alarm":
            return self.ask("assist", {"do": "alarm", "at": a["at"], "days": a.get("days") or [], **({"label": a["label"]} if a.get("label") else {})})["clock"]
        if name == "remove_timer_or_alarm":
            return self.ask("assist", {"do": "remove", "id": a["id"]})["clock"]
        out = self.ask("home")["assist"]["list"]
        for x in a.get("add") or []:
            out = self.ask("assist", {"do": "add", "text": x})["list"]
        for x in a.get("done") or []:
            hit = [r for r in out if r["text"].casefold() == str(x).strip().casefold()]
            if not hit:
                raise Problem("%s is not on the list." % x)
            out = self.ask("assist", {"do": "tick", "id": hit[0]["id"], "done": True})["list"]
        return out


def answer(app, m):
    """One JSON-RPC message in, one out, or None when nobody waits for an answer."""
    id, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if "id" not in m or method is None:
        return None
    ok = lambda r: {"jsonrpc": "2.0", "id": id, "result": r}      # noqa: E731
    if method == "initialize":
        want = p.get("protocolVersion")
        return ok({"protocolVersion": want if want in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}}, "serverInfo": {"name": "spark-home", "version": __version__}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        a = p.get("arguments") or {}
        try:
            text, bad = json.dumps(app.call(p.get("name"), a if isinstance(a, dict) else {}), ensure_ascii=False), False
        except Problem as e:
            text, bad = str(e), True
        return ok({"content": [{"type": "text", "text": text}], "isError": bad})
    return {"jsonrpc": "2.0", "id": id, "error": {"code": -32601, "message": "unknown method"}}


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m spark_home.mcp", description="Lets an AI on this computer use the running Spark Home (MCP over stdio).")
    p.add_argument("--url", default="http://localhost:8335", help="where Spark Home runs (default http://localhost:8335)")
    p.add_argument("--folder", default=os.environ.get("SPARK_OS_FOLDER") or "~/.spark-os", help="the settings folder; the key is read from there when Spark Home runs with --lan")
    args = p.parse_args(argv)
    app = App(args.url, Path(args.folder).expanduser())
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        try:
            m = json.loads(line)
            out = answer(app, m) if isinstance(m, dict) else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "one message per line"}}
        except ValueError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}
        if out:
            sys.stdout.buffer.write(json.dumps(out).encode() + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
