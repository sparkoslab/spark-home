"""Infrared codes: reading them, turning them into on and off times, sending them, and learning new ones from an old remote.

The sender is any ESP32 infrared blaster that runs ESPHome with its own small web page switched on (examples/esphome-ir-blaster.yaml).
Everything goes straight to that box over your own network. A code is written in one of these ways:

    nec 0x04 0x08                 the most common kind. Two bytes, or the full 16 bits of each like 0xEF00 0xFC03
    pronto 0000 006D 0022 ...     what most code lists on the internet use, and what Learn gives you
    raw 38000 9000 -4500 560 ...  the carrier, then microseconds on, off (with a minus), on, off ...
    button Power                  a button you made yourself on the ESPHome box
    http://192.168.1.50/x         any other address on your network, opened with POST"""
import base64
import re
import struct
import time
import urllib.parse

from . import safe
from .safe import DeviceError

NEC = ((9000, -4500), (560, -560), (560, -1690))             # start, a zero, a one: microseconds
PRONTO_TICK = 0.241246                                       # microseconds per unit of a Pronto code's frequency word
LONGEST = 1024 * 4                                           # bytes the blaster accepts in one request, as set in our example (ESPHome's own default is 1024)
LEARN = 15                                                   # seconds Learn waits for a button


class CodeError(ValueError):
    """This is not an infrared code."""


def number(s):
    try:
        return int(s, 0)
    except ValueError:
        raise CodeError("%s is not a number" % s) from None


def nec(address, command):
    for v in (address, command):
        if not 0 <= v <= 0xFFFF:
            raise CodeError("a NEC code is two numbers from 0 to 0xFFFF")
    full = lambda v: v | (~v & 0xFF) << 8 if v <= 0xFF else v      # noqa: E731    one byte travels with its opposite
    out = list(NEC[0])
    for v in (full(address), full(command)):
        for bit in range(16):                                # the lowest bit first
            out += NEC[1 + (v >> bit & 1)]
    return 38000, out + [560]


def pronto(words):
    try:
        w = [int(x, 16) for x in words]
    except ValueError:
        raise CodeError("a Pronto code is only four-digit hex words") from None
    if len(w) < 6 or w[0] != 0 or not w[1] or len(w) != 4 + 2 * (w[2] + w[3]) or not all(w[4:]):
        raise CodeError("this Pronto code is not complete")
    tick = w[1] * PRONTO_TICK
    body = w[4:4 + 2 * w[2]] or w[4:]                        # the part sent once, or the repeating part when there is no other
    return round(1e6 / tick), [round(x * tick) * (-1 if i % 2 else 1) for i, x in enumerate(body)]


def times(code):
    """(carrier in Hz, [microseconds on, -microseconds off, ...])"""
    kind, *rest = code.replace(",", " ").split() or [""]
    if kind == "nec" and len(rest) == 2:
        return nec(*map(number, rest))
    if kind == "pronto":
        return pronto(rest)
    if kind == "raw" and len(rest) >= 2:
        carrier, *out = map(number, rest)
        if not 10_000 <= carrier <= 500_000 or any((t > 0) != (i % 2 == 0) or not t for i, t in enumerate(out)):
            raise CodeError("raw is the carrier, then times that take turns: on, -off, on, -off")
        return carrier, out
    raise CodeError("a code starts with nec, pronto, raw, button or http://")


def check(code):
    """Raises CodeError or DeviceError when this can't be sent. Touches nothing."""
    if not isinstance(code, str) or not code.strip():
        raise CodeError("the code is empty")
    code = code.strip()
    if code.startswith(("http://", "https://")):
        safe.split(code)
    elif not re.match(r"button\s+\S", code):
        if len(form(code)) > LONGEST:
            raise CodeError("this code is too long for one request. Make it a button on the blaster instead")
    return code


def form(code):
    carrier, t = times(code)
    data = base64.urlsafe_b64encode(struct.pack("<%di" % len(t), *t)).decode().rstrip("=")
    return urllib.parse.urlencode({"carrier_frequency": carrier, "data": data})


def path(kind, name, action=""):
    return "/%s/%s%s" % (kind, urllib.parse.quote(name.strip(), safe=""), "/" + action if action else "")


def send(blaster, code, sender="IR", **how):
    """Sends it once. Never again by itself: a second Power would undo the first."""
    code = check(code)
    if code.startswith("http"):
        return safe.ask(code, method="POST", **how)
    if not blaster:
        raise DeviceError("needs blaster, the address of your infrared blaster")
    base = blaster.rstrip("/")
    if code.startswith("button"):
        return safe.ask(base + path("button", code[6:], "press"), method="POST", form="", **how)
    return safe.ask(base + path("infrared", sender, "transmit"), method="POST", form=form(code), **how)


def learn(blaster, sensor="IR Learned", wait=LEARN, **how):
    """Waits for the next button somebody presses at the blaster and returns its code. The example firmware counts every press, so the
    same button twice is still news."""
    url = blaster.rstrip("/") + path("text_sensor", sensor)
    heard = lambda: str(safe.ask_json(url, **how).get("value") or "")      # noqa: E731
    before, end = heard(), time.time() + wait
    while time.time() < end:
        time.sleep(0.3)
        now = heard()
        if now and now != before:
            code = "pronto " + re.sub(r"^\d+ (?=[0-9A-Fa-f]{4} )", "", now).strip()
            try:
                times(code)
            except CodeError:                                # half a code, or sunlight: keep listening
                before = now
                continue
            return code
    raise DeviceError("no button heard. Hold the remote a hand's width from the blaster and press once")
