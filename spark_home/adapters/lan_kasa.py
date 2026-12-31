"""TP-Link Tapo and Kasa bulbs, plugs and switches, spoken to directly over your own network with the python-kasa package.

- The package is optional. Without it this file still loads, and the page shows the command that installs it.
- Newer devices ask for the sign-in from the maker's phone app, even locally. It comes from home.yaml and is only used to talk to
  addresses on your own network.
- After a refused sign-in a device is left alone until the settings change. Some devices lock themselves after repeated tries.
- When home.yaml holds the device's hardware address (Setup fills it in), a different device that took over the same network address is
  never switched by mistake."""
import asyncio
import colorsys
import concurrent.futures
import threading

from ..safe import DeviceError, look_up
from .base import Adapter

try:
    import kasa
except ImportError:
    kasa = None

LOOK = 5                                                     # seconds between two looks, so a wall switch shows up here soon
SLOWEST = 60                                                 # seconds between tries for a device that is unplugged
ANSWER = 5                                                   # seconds a device gets to answer; python-kasa's own default


def plain(mac):
    return "".join(c for c in str(mac or "").upper() if c in "0123456789ABCDEF")


class SignIn(DeviceError):
    """Trying again with the same sign-in would only make it worse."""


def words(e):
    if isinstance(e, DeviceError):
        return e
    if isinstance(e, kasa.exceptions.AuthenticationError):
        return SignIn("it wants the sign-in from the Tapo or Kasa app. Add it in Setup")
    if isinstance(e, kasa.exceptions.UnsupportedDeviceError):
        return SignIn("this model or its firmware isn't supported by python-kasa yet")
    if isinstance(e, (kasa.exceptions.TimeoutError, asyncio.TimeoutError, OSError)):
        return DeviceError("no answer. Is it plugged in?")
    return DeviceError("it answered strangely (%s)" % type(e).__name__)


def sign_in(options):
    k = options.get("kasa") or {}
    return kasa.Credentials(str(k["username"]), str(k["password"])) if k.get("username") and k.get("password") else None


class Link:
    """One device: its connection, and a lock so two commands never talk over each other."""

    def __init__(self, conf):
        self.conf, self.dev, self.turn, self.wake = conf, None, asyncio.Lock(), asyncio.Event()
        self.quit = False                                    # refused sign-in: hands off


class Kasa(Adapter):
    NAME, LABEL = "lan_kasa", "Tapo or Kasa"

    def __init__(self, *a):
        super().__init__(*a)
        self.abilities, self.links, self.loop = {}, {}, None
        if kasa is None:
            for s in self.states.values():
                s["error"] = "python-kasa isn't installed. See Setup"

    def start(self):
        if kasa is None:
            return
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        asyncio.set_event_loop(self.loop)
        self.links = {i: Link(d) for i, d in self.devices.items()}       # made here: Python 3.9 ties a lock to the loop it is born on
        for i in self.links:
            self.loop.create_task(self.watch(i))
        self.loop.run_forever()
        for t in asyncio.all_tasks(self.loop):
            t.cancel()
        self.loop.run_until_complete(asyncio.sleep(0))
        for link in self.links.values():
            if link.dev:
                self.loop.run_until_complete(self.hang_up(link))
        self.loop.close()

    def stop(self):
        super().stop()
        if self.loop:
            self.loop.call_soon_threadsafe(self.loop.stop)

    # ---- everything below runs on the adapter's own loop ----
    @staticmethod
    async def hang_up(link):
        dev, link.dev = link.dev, None
        try:
            await dev.disconnect()
        except Exception:                                    # it is going away either way
            pass

    async def connect(self, link):
        if link.dev:
            return link.dev
        d = link.conf
        address = (await asyncio.get_running_loop().run_in_executor(None, look_up, d["host"]))[0]
        dev = await kasa.Discover.discover_single(address, port=d.get("port"), credentials=sign_in(self.options), discovery_timeout=ANSWER, timeout=ANSWER)
        if dev is None:
            raise DeviceError("no answer. Is it plugged in?")
        link.dev = dev
        await dev.update()
        if d.get("mac") and plain(dev.mac) != plain(d["mac"]):
            raise DeviceError("another device has this address now. Search again in Setup")
        return dev

    async def with_device(self, i, work=None):
        link = self.links[i]
        async with link.turn:
            if link.quit:
                raise SignIn(self.states[i]["error"])
            try:
                if link.dev and not work:
                    await link.dev.update()
                dev = await self.connect(link)
                if work:
                    await work(dev)
                    await dev.update()
                self.show(i, dev)
            except Exception as e:
                if link.dev:
                    await self.hang_up(link)
                e = words(e)
                link.quit = isinstance(e, SignIn)
                self.set(i, online=False, error=str(e))
                raise e from None

    async def watch(self, i):
        wait = LOOK
        while True:
            try:
                await self.with_device(i)
                wait = LOOK
            except SignIn:
                return
            except DeviceError:
                wait = min(wait * 2, SLOWEST)
            try:
                await asyncio.wait_for(self.links[i].wake.wait(), wait)
                self.links[i].wake.clear()
            except asyncio.TimeoutError:
                pass

    def show(self, i, dev):
        light, energy = dev.modules.get(kasa.Module.Light), dev.modules.get(kasa.Module.Energy)
        can, new = {"power": True}, {"online": True, "error": "", "on": bool(dev.is_on)}
        if light and light.has_feature("brightness"):
            can["brightness"], new["brightness"] = [1, 100], light.brightness
        if light and light.has_feature("color_temp"):
            f = light.get_feature("color_temp")
            can["kelvin"], new["kelvin"] = [f.minimum_value, f.maximum_value], light.color_temp or None
        if light and light.has_feature("hsv"):
            can["color"], new["rgb"] = True, None
            if not new.get("kelvin"):
                h, s, _ = light.hsv
                new["rgb"] = "#%02x%02x%02x" % tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h / 360, s / 100, 1))
        if energy and energy.current_consumption is not None:
            new["watts"] = round(float(energy.current_consumption), 1)
        self.abilities[i] = ("light" if light else "plug", can)
        self.set(i, **new)

    async def act(self, i, action, value):
        async def work(dev):
            light = dev.modules.get(kasa.Module.Light)
            if action == "power":
                return await (dev.turn_on() if value else dev.turn_off())
            if not dev.is_on:
                await dev.turn_on()
            if action == "brightness":
                await light.set_brightness(value)
            elif action == "kelvin":
                await light.set_color_temp(value)
            else:
                r, g, b = (int(value[n:n + 2], 16) / 255 for n in (1, 3, 5))
                h, s, _ = colorsys.rgb_to_hsv(r, g, b)
                await light.set_hsv(round(h * 360) % 360, round(s * 100), light.brightness)
        await self.with_device(i, work)
        self.links[i].wake.set()

    # ---- called by the app ----
    def kind(self, i):
        return self.abilities.get(i, (self.devices[i].get("kind", "plug"),))[0]

    def can(self, i):
        return self.abilities.get(i, (0, {"power": True}))[1]

    def command(self, i, action, value):
        if kasa is None or not self.loop:
            raise DeviceError(self.states[i]["error"] or "still starting")
        job = asyncio.run_coroutine_threadsafe(self.act(i, action, value), self.loop)
        try:
            job.result(ANSWER * 4)                           # find it, connect, switch, read back: one answer time each
        except (TimeoutError, asyncio.TimeoutError, concurrent.futures.TimeoutError):
            job.cancel()
            raise DeviceError("no answer. Is it plugged in?") from None

    @classmethod
    def wrong(cls, d):
        return "" if isinstance(d.get("host"), str) and d["host"].strip() else 'needs host: its address on your network, like "192.168.1.50"'

    @classmethod
    def missing(cls):
        return "" if kasa else "python3 -m pip install python-kasa"

    @classmethod
    def find(cls, options, address=""):
        if kasa is None:
            raise DeviceError("python-kasa isn't installed yet")
        if address:
            address = look_up(address)[0]

        async def search():
            out, odd = [], []

            async def unsupported(e):
                told = getattr(e, "discovery_result", None) or {}
                told = told.get("result", told) if isinstance(told, dict) else {}
                if "TPAP" in str(told.get("mgt_encrypt_schm")) and told.get("mac") and getattr(e, "host", None):       # adapters/lan_plug.py speaks this one
                    return odd.append({"name": told.get("device_model") or "Tapo or Kasa plug", "adapter": "lan_plug", "type": "tpap", "kind": "plug", "host": e.host, "mac": told["mac"],
                                       "where": "%s at %s" % (told.get("device_model") or "plug", e.host)})
                odd.append({"name": "A Tapo or Kasa device", "where": getattr(e, "host", None) or "", "note": "python-kasa doesn't support this model or its firmware yet"})

            found = await kasa.Discover.discover(credentials=sign_in(options), on_unsupported=unsupported, **({"target": address} if address else {}))
            for host, dev in sorted(found.items()):
                out.append(await cls.describe(host, dev, options))
            return out + odd

        return asyncio.run(search())

    @staticmethod
    async def describe(host, dev, options):
        note = ""
        try:                                                 # one try per search. Older devices need no sign-in
            await dev.update()
        except Exception as e:
            note = str(words(e))
        read = lambda k: getattr(dev, k, None)               # noqa: E731
        got = {}
        for k in ("alias", "model", "mac"):
            try:
                got[k] = read(k)
            except Exception:                                # some models only know their name after signing in
                got[k] = None
        kind = "light" if getattr(read("device_type"), "name", "") in ("Bulb", "LightStrip", "Dimmer") else "plug"
        try:
            await dev.disconnect()
        except Exception:
            pass
        return {"name": got["alias"] or got["model"] or "Tapo or Kasa device", "adapter": "lan_kasa", "kind": kind, "host": host,
                "mac": got["mac"] or "", "where": "%s at %s" % (got["model"] or "device", host), **({"note": note} if note else {})}
