"""The pages Home, Cams, Orbs and Lab Dash in a hidden browser, on a desktop and on a 390 x 844 phone. Skipped without playwright, like test_page."""
import re
import unittest

from . import test_page                                      # the module, not the class: unittest would run its tests a second time from here
from .test_page import sync_playwright
from .test_server import ROOT

SIZES = {"desktop": {}, "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}}
VIEWS = ("", "*home", "*cams", "*orbs", "*assist")
# what sticks out of the page sideways, and which buttons are too small for a finger or lie under another part
WIDE = "[document.documentElement.scrollWidth, innerWidth]"
SMALL = """[...document.querySelectorAll('#main button, #top button')].filter(b => { const r = b.getBoundingClientRect(); return r.width && (r.width < 30 || r.height < 30); }).map(b => b.outerHTML.slice(0, 90))"""


@unittest.skipUnless(sync_playwright, "playwright is not installed")
class Glass(unittest.TestCase):
    setUpClass, tearDownClass = classmethod(test_page.Page.setUpClass.__func__), classmethod(test_page.Page.tearDownClass.__func__)
    open, state, until, clean = test_page.Page.open, test_page.Page.state, test_page.Page.until, test_page.Page.clean

    def cam(self):
        return self.state("lab-gimbal")

    def test_every_page_fits(self):
        for name, size in SIZES.items():
            p = self.page = self.open(**size)
            for view in VIEWS:
                with self.subTest(size=name, view=view):
                    p.click("#tabs [data-tab='%s']" % view)
                    p.wait_for_timeout(150)
                    self.assertEqual(p.locator("#tabs [aria-selected=true]").count(), 1)
                    wide, room = p.evaluate(WIDE)
                    self.assertLessEqual(wide, room)
                    self.assertEqual(p.evaluate(SMALL), [])
            bar = p.locator("#tabs").bounding_box()
            if name == "phone":                              # under the thumb, and whole
                self.assertGreater(bar["y"], 700)
                self.assertLessEqual(bar["y"] + bar["height"], 844)
                p.click("#tabs [data-tab='*home']")
                p.evaluate("scrollTo(0, 1e6)")
                p.wait_for_timeout(100)
                last = p.locator(".ht").last.bounding_box()
                self.assertLessEqual(last["y"] + last["height"], bar["y"], "the bar hides the last tile")
            else:
                self.assertLess(bar["y"], 60)
            self.clean()

    def test_black_canvas(self):
        p = self.page = self.open()
        for part in ("html", "body", "#top"):
            self.assertEqual(p.evaluate("(s => { const c = getComputedStyle(document.querySelector(s)); return [c.backgroundColor, c.backgroundImage]; })('%s')" % part), ["rgb(0, 0, 0)", "none"], part)
        self.assertTrue(p.evaluate("document.querySelector('.brand img').naturalWidth >= 256"))

    def test_home(self):
        p = self.page = self.open()
        p.click("[data-tab='*home']")
        self.assertEqual(p.locator(".ht").count(), len([d for d in self.home.view()["devices"] if d["kind"] != "camera"]))
        p.click(".ht [aria-label='Desk Fan'][role=switch]")
        self.until(lambda: self.state("desk-fan")["on"], "switch")
        p.fill(".ht [data-s=porch-light-brightness]", "20")
        self.until(lambda: self.state("porch-light")["brightness"] == 20, "slider")
        p.click(".ht.climate [data-step='1']")
        self.until(lambda: self.state("thermostat")["target"] == 71, "warmer")
        p.click(".ht [aria-label='TV Input']")
        self.until(lambda: self.state("tv")["last"] == "Input", "remote")
        p.click("[data-open=floor-lamp]")
        p.click("dialog [data-v='#34e27a']")
        self.until(lambda: self.state("floor-lamp")["rgb"] == "#34e27a", "color in the window")
        p.wait_for_selector("dialog [data-v='#34e27a'][aria-pressed=true]")      # the window follows the device
        p.click("[data-close]")
        p.click("[data-open=glass-orb]")
        p.wait_for_selector(".glassorb")
        p.click("[data-tab='*home']")
        p.click("[data-off]")
        self.until(lambda: not any(d["state"]["on"] for d in self.home.view()["devices"] if d["kind"] in ("light", "plug")), "all off")
        self.clean()

    def test_modes_on_both_sizes(self):
        """One tap for a mode, on the Home page and on Lab Dash; a bar says what Privacy did and that the smoke ear stays on."""
        for name, size in SIZES.items():
            p = self.page = self.open(**size)
            p.click("#tabs [data-tab='*home']")
            p.click("#main [data-mode=theater]")
            p.wait_for_selector("[data-mode=theater][aria-pressed=true]")
            p.wait_for_selector(".ht.tv.on >> text=Receiver")
            self.until(lambda: self.state("floor-lamp")["brightness"] == 10 and self.state("tv")["on"], "theater")
            self.assertEqual(p.locator(".strip").count(), 0, "a mode you can see needs no bar")
            p.click("#main [data-mode=privacy]")
            bar = p.locator(".strip")
            bar.wait_for()
            self.until(lambda: "Smoke Ear stays on" in bar.inner_text() and "6 cameras off" in bar.inner_text() and "1 mic off" in bar.inner_text(), "the bar")
            for view in VIEWS:
                p.click("#tabs [data-tab='%s']" % view)
                self.assertTrue(bar.is_visible(), view)
                self.assertLessEqual(*p.evaluate(WIDE))
            p.click("#tabs [data-tab='*cams']")
            self.assertEqual((p.locator(".camgrid em >> text=Off for privacy").count(), p.locator(".camgrid img[src]:not([hidden])").count(), p.locator(".camgrid .dot.live").count()), (6, 0, 0), name)
            p.click("[data-big=lab-gimbal]")
            self.assertTrue(p.locator("dialog [data-sleep]").is_disabled())
            p.click("[data-close]")
            p.click("#tabs [data-tab='']")
            p.click(".strip button")                         # End
            self.until(lambda: not self.state("kitchen-cam")["asleep"] and p.locator(".strip").count() == 0, "ended")
            p.click("#main [data-mode=theater]")
            self.until(lambda: self.state("floor-lamp")["brightness"] == 72 and not self.state("tv")["on"], "back to how it was")
            self.assertEqual([m for m in self.bad if "503" not in m], [])       # a picture asked for in the moment privacy started is refused, as it should be
            self.assertEqual(self.away, [])

    def test_fire_bar(self):
        p = self.page = self.open(**SIZES["phone"])
        p.tap("#main [data-mode=fire]")
        p.wait_for_selector(".strip.hot >> text=This calls nobody")
        p.tap(".strip.hot button")
        self.until(lambda: not self.home.modes.on, "ended")
        self.home.of("smoke-ear").set("smoke-ear", alarm=True)
        p.wait_for_selector(".strip.hot >> text=Hears a smoke alarm")
        self.clean()

    def test_window_ac(self):
        for size in SIZES.values():
            p = self.page = self.open(**size)
            p.click("#tabs [data-tab='*home']")
            self.assertTrue(p.locator(".ht.ac [data-step='-1']").is_disabled())
            p.click(".ht [aria-label='Window AC'][role=switch]")
            p.click(".ht.ac [data-step='-1']")
            p.click(".ht.ac [data-step='-1']")
            p.wait_for_selector(".ht.ac >> text=70°")
            p.click(".ht.ac [data-v=fan]")
            self.until(lambda: (self.state("window-ac")["on"], self.state("window-ac")["target"], self.state("window-ac")["mode"]) == (True, 70, "fan"), "AC")
            p.click("[data-open=window-ac]")
            p.click("dialog summary")
            p.click("dialog [data-fix='1']")
            p.click("dialog [data-fix=off]")
            self.until(lambda: (self.state("window-ac")["on"], self.state("window-ac")["target"]) == (False, 71), "set right by hand")
            self.assertTrue(p.locator("dialog details").get_attribute("open") is not None, "it stays open while you use it")
            p.click("[data-close]")
            p.fill(".ht [data-s=living-room-speaker-volume]", "12")
            p.click("[data-mute=living-room-speaker]")
            self.until(lambda: (self.state("living-room-speaker")["volume"], self.state("living-room-speaker")["mute"]) == (12, True), "speaker")
            self.clean()

    def test_assist(self):
        for size in SIZES.values():
            p = self.page = self.open(**size)
            book = lambda: self.home.assist.view()           # noqa: E731
            p.click("#tabs [data-tab='*assist']")
            p.fill("[data-form=timer] [name=minutes]", "0.02")
            p.fill("[data-form=timer] [name=label]", "<b>Eggs</b>")
            p.click("[data-form=timer] .primary")
            p.wait_for_selector(".strip >> text=<b>Eggs</b>")
            p.click("[data-snooze]")
            p.wait_for_selector(".strip", state="detached")
            p.wait_for_selector(".line >> text=8:5")
            p.click(".line [aria-label='Remove <b>Eggs</b>']")
            p.click("[data-timer='10']")
            self.until(lambda: [c["label"] for c in book()["clock"]] == ["Timer", "Wake up"], "timers")
            p.fill("[data-form=alarm] [name=at]", "07:30")
            p.click("[data-day='5']")
            p.wait_for_timeout(1200)                         # news arrives; what was typed must stay
            p.click("[data-form=alarm] .primary")
            self.until(lambda: ("07:30", "5") in [(c["at"], c["days"]) for c in book()["clock"]], "alarm")
            p.wait_for_selector("text=Alarm · Sat")
            p.fill("[data-form=list] input", "Bread")
            p.keyboard.press("Enter")
            p.click("[data-tick][aria-label=Bread]")
            self.until(lambda: {x["text"]: x["done"] for x in book()["list"]}.get("Bread") == 1, "ticked")
            p.click("[data-unlist]")
            self.until(lambda: len(book()["list"]) == 3, "cleared")
            self.clean()

    def test_setup_infrared_and_modes(self):
        p = self.page = self.open(**SIZES["phone"])
        p.tap("#setup")
        p.tap("[data-irtype=tv]")
        p.fill("[data-form=infra] [name=name]", "Den TV")
        p.fill("[data-form=infra] [name=room]", "Den")
        p.tap("[data-learn=Power]")
        p.wait_for_selector("[data-code=Power][placeholder='Press it on the remote now']")
        self.until(lambda: p.input_value("[data-code=Power]").startswith("nec "), "learned")
        p.fill("[data-code='Input']", "nec 0x04 0x0B")
        p.tap("[data-try=Input]")
        p.wait_for_selector("#toast.on >> text=Sent Input")
        self.assertLessEqual(*p.evaluate(WIDE))
        self.assertEqual(p.evaluate(SMALL), [])
        p.tap("[data-form=infra] button.primary:not([type=button])")
        self.until(lambda: self.home.conf["devices"][-1]["name"] == "Den TV", "saved")
        self.assertEqual((self.home.of("den-tv").kind("den-tv"), self.home.of("den-tv").can("den-tv")["buttons"]), ("tv", ["Input"]))
        p.tap("[data-theater=Den]")
        self.until(lambda: self.home.modes.room() == "Den", "theater room")
        p.tap("[data-pickplug=string-lights][data-in='fire.cut']")
        self.until(lambda: self.home.modes.choice("fire", "cut") == ["soldering-station", "desk-fan", "string-lights"], "fire plugs")
        self.clean()

    def test_cams(self):
        p = self.page = self.open()
        p.click("[data-tab='*cams']")
        self.until(lambda: p.evaluate("[...document.querySelectorAll('.camgrid img')].filter(x => x.naturalWidth >= 960).length") == 6, "six pictures")
        self.assertEqual([p.locator(".camgrid " + s).count() for s in (".cam", ".dot.live", ".rec")], [6, 6, 6])
        small = p.locator(".camgrid .cam").first.bounding_box()["width"]
        p.click("[data-wide='1']")
        self.assertGreater(p.locator(".camgrid .cam").first.bounding_box()["width"], small * 2)
        p.reload()                                           # the size is remembered
        p.wait_for_selector(".camgrid.one")
        self.home.of("front-door-cam").set("front-door-cam", rec=False)
        self.until(lambda: p.locator(".camgrid .rec").count() == 5, "REC only where something records")
        self.home.of("front-door-cam").set("front-door-cam", online=False, error="no answer")
        self.until(lambda: p.locator(".camgrid .dot.live").count() == 5, "no live dot on a camera that is gone")
        self.clean()

    def test_no_live_dot_when_the_server_is_gone(self):
        p = self.page = self.open()
        p.click("[data-tab='*cams']")
        p.wait_for_selector(".dot.live")
        p.evaluate("lost(true)")
        self.assertEqual(p.evaluate("[getComputedStyle(document.querySelector('.rec')).display, getComputedStyle(document.querySelector('.dot.live')).boxShadow]"), ["none", "none"])

    def test_gimbal_with_the_mouse(self):
        p = self.page = self.open()
        p.click("[data-tab='*cams']")
        p.click("[data-big=lab-gimbal]")
        stage = p.locator("[data-stage]")
        b = stage.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        p.mouse.move(x, y)
        p.mouse.down()
        p.mouse.move(x - 120, y - 30, steps=8)               # the picture goes left, so the camera looks right
        p.mouse.up()
        want = 120 / b["width"] / 1.5 * 200
        self.until(lambda: abs(self.cam()["pan"] - want) < 1.5 and self.cam()["tilt"] > 0, "drag")
        p.mouse.move(x + 200, y)                             # the button is up: nothing turns any more
        p.wait_for_timeout(150)
        self.assertLess(abs(self.cam()["pan"] - want), 1.5)
        p.mouse.wheel(0, -300)
        self.until(lambda: self.cam()["zoom"] > 1.8, "wheel")
        p.click("text=Set Home")
        self.until(lambda: self.cam()["home"][2] == self.cam()["zoom"], "set home")
        kept = self.cam()["home"]
        stage.focus()
        p.keyboard.press("ArrowLeft")
        p.keyboard.press("-")
        self.until(lambda: self.cam()["zoom"] < kept[2], "keys")
        p.click("[data-v=home]")
        self.until(lambda: [self.cam()[k] for k in ("pan", "tilt", "zoom")] == kept, "home")
        self.assertAlmostEqual(p.evaluate("turn(dev('lab-gimbal'), 100, 0, 1), dev('lab-gimbal').state.pan"), 33.33, delta=.01)      # the page stops at the edge by itself, before the server says so
        for _ in range(9):
            p.mouse.move(x, y)
            p.mouse.down()
            p.mouse.move(x + 400, y + 200, steps=3)
            p.mouse.up()
        p.wait_for_timeout(400)                              # pushed into the corner: no black edge may show
        img, box = p.locator("[data-stage] img").bounding_box(), stage.bounding_box()
        self.assertLessEqual(img["x"], box["x"] + 1)
        self.assertLessEqual(img["y"], box["y"] + 1)
        self.clean()

    def test_gimbal_asleep(self):
        p = self.page = self.open()
        p.click("[data-tab='*cams']")
        p.click("[data-big=lab-gimbal]")
        p.wait_for_selector("[data-stage] img[src]")
        p.click("[data-sleep]")
        self.until(lambda: self.cam()["asleep"], "asleep")
        p.wait_for_selector("[data-stage] em")
        self.assertEqual(p.locator("[data-stage] .rec, [data-stage] .dot.live, [data-stage] img[src]:not([hidden])").count(), 0)
        self.assertTrue(p.locator("[data-v=home]").is_disabled())
        b = p.locator("[data-stage]").bounding_box()
        p.mouse.move(b["x"] + 200, b["y"] + 100)
        p.mouse.down()
        p.mouse.move(b["x"] + 80, b["y"] + 100, steps=4)
        p.mouse.up()
        p.wait_for_timeout(150)
        self.assertEqual(self.cam()["pan"], 0)
        self.assertEqual(p.locator("#toast.on").count(), 0, "the page doesn't even ask")
        p.click("[data-sleep]")
        p.wait_for_selector("[data-stage] img[src]:not([hidden])")
        self.assertFalse(self.cam()["asleep"])

    def test_gimbal_pinch(self):
        p = self.page = self.open(**SIZES["phone"])
        p.tap("[data-tab='*cams']")
        p.tap("[data-big=lab-gimbal]")
        b = p.locator("[data-stage]").bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        finger = p.context.new_cdp_session(p)
        send = lambda kind, *at: finger.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": a, "y": y, "id": i} for i, a in enumerate(at)]})      # noqa: E731
        send("touchStart", x - 40)
        send("touchStart", x - 40, x + 40)
        for i in range(1, 7):
            send("touchMove", x - 40 - 7 * i, x + 40 + 7 * i)
        send("touchEnd")
        self.until(lambda: 1.9 <= self.cam()["zoom"] <= 2.2, "pinch")
        self.assertLess(abs(self.cam()["pan"]), 2)
        self.assertLessEqual(p.evaluate("[document.documentElement.scrollWidth, visualViewport.scale]")[0], 390)
        dialog = p.locator("dialog").bounding_box()
        self.assertTrue(dialog["x"] >= 0 and dialog["x"] + dialog["width"] <= 390 and dialog["y"] >= 0 and dialog["y"] + dialog["height"] <= 844, dialog)
        self.clean()

    def test_orbs(self):
        for size in SIZES.values():
            p = self.page = self.open(**size)
            p.click("[data-tab='*orbs']")
            orb, text = p.locator(".glassorb").bounding_box(), p.locator(".glassorb span").bounding_box()
            self.assertAlmostEqual(orb["width"], orb["height"], delta=1)
            self.assertTrue(orb["y"] < text["y"] and text["y"] + text["height"] < orb["y"] + orb["height"], "the name floats inside the orb")
            for part in (".glassorb", ".glassorb span", ".orbview", ".orbview .faces button"):       # nothing behind it: no circle, no pill, no box
                self.assertEqual(p.evaluate("(s => { const c = getComputedStyle(document.querySelector(s)); return [c.backgroundColor, c.backgroundImage, c.boxShadow]; })('%s')" % part), ["rgba(0, 0, 0, 0)", "none", "none"], part)
            p.click("[aria-label='Next face']")
            self.until(lambda: self.state("glass-orb")["face"] == "earth", "next")
            p.click(".faces [data-v=hub]")
            self.until(lambda: self.state("glass-orb")["face"] == "hub", "chosen")
            self.until(lambda: p.locator(".glassorb span").count() == 0, "the Home Hub face has its own words")
            p.click("[data-do=dim]")
            p.wait_for_selector("text=Dimmed")
            self.assertTrue(self.state("glass-orb")["dim"])
            self.clean()

    def test_resize_by_touch(self):
        p = self.page = self.open(**SIZES["phone"])
        p.tap("#arrange")
        corner = p.locator("[data-name=Clock] .size").bounding_box()
        x, y = corner["x"] + 25, corner["y"] + 25
        finger = p.context.new_cdp_session(p)
        send = lambda kind, *at: finger.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": a} for a in at]})      # noqa: E731
        send("touchStart", y)
        for i in range(1, 9):
            send("touchMove", y + 23 * i)
        self.assertEqual(p.inner_text("[data-name=Clock] .dims"), "1 × 2")
        send("touchEnd")
        self.until(lambda: [q["h"] for q in self.home.view()["panes"] if q["type"] == "clock"] == [2], "resized")
        self.clean()

    def test_a_home_without_cameras_or_orbs(self):
        p = self.page = self.open()
        with self.home.saving:
            self.home.save({**self.home.conf, "devices": [d for d in self.home.conf["devices"] if d["kind"] == "light"], "modes": {}})
        self.until(lambda: p.locator("#tabs button").count() == 3, "only the pages that have something on them")


class Files(unittest.TestCase):
    def test_nothing_private_and_nothing_from_elsewhere(self):
        """The page's own files: no address outside this computer, no address on a home network but the documented example."""
        for f in sorted((ROOT / "spark_home").rglob("*")):
            if f.suffix not in (".py", ".js", ".css", ".html", ".svg"):
                continue
            s = f.read_text(encoding="utf-8")
            with self.subTest(file=f.name):
                self.assertEqual(set(re.findall(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b", s)) - {"192.168.1.50"}, set())
                self.assertEqual(re.findall(r"/(?:Users|home)/\w+/", s), [])
                if f.suffix in (".css", ".html"):
                    self.assertEqual(re.findall(r"https?://", s), [])

    def test_pictures_are_clean(self):
        """No notes, places or cameras hidden in the pictures."""
        for f in [*(ROOT / "spark_home").rglob("*.jpg"), *(ROOT / "spark_home").rglob("*.png"), *(ROOT / "docs").glob("*.jpg")]:
            raw = f.read_bytes()
            for tag in (b"Exif\0", b"http://ns.adobe", b"tEXt", b"iTXt", b"eXIf"):
                self.assertNotIn(tag, raw, f.name)


if __name__ == "__main__":
    unittest.main()
