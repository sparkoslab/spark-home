"""The real page in a hidden browser. Needs `pip install playwright` and `playwright install chromium`; skipped without them."""
import tempfile
import time
import unittest

from .pretend import JPEG, Web
from .test_server import start

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "playwright is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(args=["--mute-audio"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, demo=True, folder=None, **kw):
        start(self, demo=demo, folder=folder)
        url, bad, away = self.url, self.bad, self.away = "http://localhost:%d" % self.port, [], []      # an older page that is still open keeps its own
        ctx = self.browser.new_context(**{"viewport": {"width": 1440, "height": 900}, **kw})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.on("pageerror", lambda e: bad.append(str(e)))
        page.on("console", lambda m: bad.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: away.append(r.url) if r.url.startswith("http") and not r.url.startswith(url) else None)
        page.goto(self.url)
        page.wait_for_selector(".pane, [data-k=setup]")
        return page

    def state(self, id):
        return self.home.of(id).state(id)

    def until(self, fn, what="", secs=10):
        end = time.time() + secs
        while not fn():
            self.assertLess(time.time(), end, "waited too long: " + what)
            self.page.wait_for_timeout(40)

    def clean(self):
        self.assertEqual((self.bad, self.away), ([], []))

    def test_controls(self):
        p = self.page = self.open()
        p.click("[data-tab='Living Room']")
        p.click("[aria-label='Floor Lamp'][role=switch]")
        self.until(lambda: not self.state("floor-lamp")["on"], "off")
        p.fill("[data-s=floor-lamp-brightness]", "25")
        self.until(lambda: self.state("floor-lamp")["on"] and self.state("floor-lamp")["brightness"] == 25, "slider")
        p.click("[data-id=floor-lamp][data-v='#34e27a']")
        self.until(lambda: self.state("floor-lamp")["rgb"] == "#34e27a", "color")
        p.click("[data-id=floor-lamp][data-white='1']")
        p.fill("[data-s=floor-lamp-kelvin]", "5000")
        self.until(lambda: self.state("floor-lamp")["kelvin"] == 5000 and self.state("floor-lamp")["rgb"] is None, "white")
        p.click("[data-id=tv][data-v=Mute]")
        self.until(lambda: self.state("tv")["last"] == "Mute", "TV button")
        p.click("[data-tab=Hallway]")
        for _ in range(4):
            p.click("[data-step='1']")                       # quicker than the answers come back
        self.until(lambda: self.state("thermostat")["target"] == 74, "thermostat")
        p.click("[data-id=thermostat][data-v=cool]")
        self.until(lambda: self.state("thermostat")["mode"] == "cool", "mode")
        p.click("[data-tab=Workshop]")
        p.click("[data-id=ceiling-fan][data-v=Faster]")
        p.wait_for_selector("text=Sent Faster")
        p.click("[data-tab=Desk]")
        p.click("[data-id=glass-orb][data-v=earth]")
        p.click("[data-id=glass-orb][data-do=dim]")
        self.until(lambda: (self.state("glass-orb")["face"], self.state("glass-orb")["dim"]) == ("earth", True), "orb")
        p.click("[data-tab='Front Porch']")
        self.until(lambda: p.evaluate("document.querySelector('[data-cam=front-door-cam]').naturalWidth") == 960, "picture")
        p.click(".cam")
        p.wait_for_selector("dialog[open] img[src]")
        self.clean()

    def test_real_drag_of_a_slider(self):
        p = self.page = self.open()
        p.click("[data-tab='Living Room']")
        b = p.locator("[data-s=floor-lamp-brightness]").bounding_box()
        p.mouse.move(b["x"] + b["width"] * .7, b["y"] + 20)
        p.mouse.down()
        for i in range(30):                                  # long enough for news from the server to arrive in the middle
            p.mouse.move(b["x"] + b["width"] * (.7 - i * .02), b["y"] + 20)
            p.wait_for_timeout(50)
        p.mouse.up()
        self.until(lambda: 8 <= self.state("floor-lamp")["brightness"] <= 16, "drag end")
        p.wait_for_timeout(300)
        self.assertEqual(int(p.input_value("[data-s=floor-lamp-brightness]")), self.state("floor-lamp")["brightness"])
        self.clean()

    def test_two_screens(self):
        p = self.page = self.open()
        q = p.context.new_page()
        q.goto(self.url)
        q.wait_for_selector("[aria-label='Desk Fan'][aria-checked=false]")
        p.click("[aria-label='Desk Fan'][role=switch]")
        q.wait_for_selector("[aria-label='Desk Fan'][aria-checked=true]", timeout=3000)

    def test_arrange(self):
        with tempfile.TemporaryDirectory() as folder:
            p = self.page = self.open(folder=folder)
            order = lambda: [x["ref"] or x["type"] for x in self.home.view()["panes"]]      # noqa: E731
            size = lambda: [(x["w"], x["h"]) for x in self.home.view()["panes"] if x["type"] == "clock"][0]      # noqa: E731
            self.assertEqual(order()[:2], ["modes", "clock"])
            p.click("#arrange")
            a, b = p.locator("[data-name=Clock]").bounding_box(), p.locator("[data-name='Window AC']").bounding_box()
            p.mouse.move(a["x"] + 60, a["y"] + 60)
            p.mouse.down()
            p.mouse.move(b["x"] + 80, b["y"] + 80, steps=12)
            p.wait_for_timeout(200)
            p.mouse.move(b["x"] + 84, b["y"] + 84)
            p.mouse.up()
            self.until(lambda: self.home.panes and order()[1] != "clock", "moved")
            p.locator("[data-name=Clock] .size").scroll_into_view_if_needed()
            c = p.locator("[data-name=Clock] .size").bounding_box()
            p.mouse.move(c["x"] + 30, c["y"] + 30)
            p.mouse.down()
            p.mouse.move(c["x"] + 30, c["y"] + 215, steps=6)
            p.mouse.up()
            self.until(lambda: size() == (1, 2), "resized")
            p.focus("[data-name=Clock]")
            p.keyboard.press("Shift+ArrowUp")
            self.until(lambda: size() == (1, 1), "keyboard size")
            was = order()
            p.keyboard.press("ArrowLeft")
            self.until(lambda: order().index("clock") == was.index("clock") - 1, "keyboard move")
            p.click("[data-name='Window AC'] .x")
            self.until(lambda: "window-ac" not in order(), "taken off")
            p.click("[data-more]")
            p.click("dialog [data-ref=Workshop]")
            self.until(lambda: order()[-1] == "Workshop", "added")
            p.click("[data-done]")
            kept = order()
            p.click("[data-name=Workshop] [aria-label='Soldering Station']")      # controls work again
            self.until(lambda: self.state("soldering-station")["on"], "control in a pane")
            self.clean()
            q = self.page = self.open(folder=folder)
            self.assertEqual(order(), kept)
            q.click("#arrange")
            q.click("[data-start]")
            self.until(lambda: order()[1] == "clock" and "window-ac" in order(), "start over")
            self.clean()

    def test_setup_demo(self):
        p = self.page = self.open()
        p.click("#setup")
        p.click("[data-find=demo]")
        p.fill("[data-room='0']", "Upstairs")
        p.uncheck("[data-pick='1']")
        p.wait_for_timeout(1500)                             # news keeps arriving; what was typed must stay
        p.click("[data-add]")
        p.wait_for_selector("[data-tab=Upstairs]")
        self.assertEqual([d["name"] for d in self.home.conf["devices"]][-1], "Hallway Lamp")
        p.click("[data-edit=tv]")
        p.fill("dialog [name=name]", "Big <b>TV</b>")
        p.click("dialog .primary")
        p.wait_for_selector("text=Big <b>TV</b>")
        p.click("[data-edit=tv]")
        p.click("dialog .danger")
        self.until(lambda: "tv" not in [d["id"] for d in self.home.conf["devices"]], "removed")
        self.clean()

    def test_setup_own_home(self):
        w = Web(self, {("GET", "/cam.jpg"): JPEG, ("POST", "/power"): {}, ("POST", "/mute"): {}, ("GET", "/api/config"): {"cameras": {"back_yard": {}}}, ("GET", "/api/back_yard/latest.jpg"): JPEG})
        p = self.page = self.open(demo=False)
        p.wait_for_selector("text=Let's find your devices")
        p.click("[data-k=button] [data-key-more]")
        p.fill("[data-form=button] [name=name]", "TV")
        p.fill("[data-form=button] [name=room]", "Den")
        for i, k in enumerate(("Power", "Mute")):
            p.locator("[data-form=button] [name=label]").nth(i).fill(k)
            p.locator("[data-form=button] [name=url]").nth(i).fill(w.url + "/" + k.lower())
        p.click("[data-form=button] .primary")
        p.wait_for_selector("[data-tab=Den]")
        p.fill("[data-form=look] input", "127.0.0.1:%d" % w.port)
        p.click("[data-form=look] button")
        p.wait_for_selector("[data-name]", timeout=20000)
        mine = p.locator(".found", has_text=str(w.port)).locator("[data-pick]").get_attribute("data-pick")
        for box in p.locator("[data-pick]").all():
            box.set_checked(box.get_attribute("data-pick") == mine)
        p.fill("[data-room='%s']" % mine, "Den")
        p.click("[data-add]")
        self.until(lambda: len(self.home.conf["devices"]) == 2, "camera added")
        p.click("[data-tab=Den]")
        p.click("[data-v=Mute]")
        self.until(lambda: ("POST", "/mute") in [x[:2] for x in w.seen], "button pressed")
        self.assertEqual((self.home.conf["devices"][1]["camera"], self.away), ("back_yard", []))

    def test_phone(self):
        p = self.page = self.open(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        for tab in ("", "Living Room", "Hallway", "Desk", "Workshop", "Front Porch", "*assist"):
            p.tap("[data-tab='%s']" % tab)
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 390, tab)
        p.tap("#setup")
        p.wait_for_selector("[data-find=demo]")
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 390)
        self.clean()

    def test_when_the_server_goes_away(self):
        p = self.page = self.open()
        p.route("**/api/command", lambda r: r.abort())
        p.click("[aria-label='Desk Fan'][role=switch]")
        p.wait_for_selector("#toast.on")
        self.assertIn("Can't reach", p.inner_text("#toast"))
        self.until(lambda: p.get_attribute("[aria-label='Desk Fan']", "aria-checked") == "false", "switch goes back")


if __name__ == "__main__":
    unittest.main()
