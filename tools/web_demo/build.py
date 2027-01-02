#!/usr/bin/env python3
"""Builds the demo that runs in a browser with no server: https://sparkoslab.github.io/demo/home/

  python3 tools/web_demo/build.py OUT_FOLDER      (needs Pillow)

It is never edited by hand. The page is this repo's own spark_home/web/ folder with the changes listed in PATCH below, its house and its
numbers come from spark_home/, and demo.js stands in for the server. If the app changes so much that a patch no longer fits, the build stops
and says so.
"""
import html
import json
import shutil
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = ROOT / "spark_home"
sys.path.insert(0, str(ROOT))
from spark_home import __version__, assist, config, layout, modes  # noqa: E402
from spark_home.adapters import demo  # noqa: E402
from spark_home.adapters.base import KINDS  # noqa: E402

REPO, SITE, URL = "https://github.com/sparkoslab/spark-home", "https://sparkoslab.github.io/", "https://sparkoslab.github.io/demo/home/"
SAY = "Made-up house. It runs only in your browser."
TITLE = "Smart Home Dashboard Demo: No Cloud, No Account"
ABOUT = "Try a smart home dashboard in your browser: lights, window AC, cameras, house modes, timers. A made-up house, with nothing to install and no account."
WIDTH = {"shop": 1600}                                       # pixels. The workshop camera turns and zooms, so its picture is larger
RED = "#ff2a1a"                                              # the color of Fire mode, written inside modes.py


def facts():
    """Everything demo.js needs to know, read from the code it stands in for."""
    shapes = {"light": {}, "light+color": {"color": True}, "camera+ptz": {"ptz": True}, "printer+ptz": {"ptz": True}, **{k: {} for k in KINDS}}
    a = demo.Demo([{"id": k, "name": k, "room": "Home", "kind": k.split("+")[0], **more} for k, more in shapes.items()], {}, lambda: None)
    assert '"%s"' % RED in Path(modes.__file__).read_text(encoding="utf-8"), "the color of Fire mode has changed: look at RED"
    assert modes.KEYS == {"power": "on", "brightness": "brightness", "kelvin": "kelvin", "color": "rgb", "mute": "mute", "sleep": "asleep", "sync": "group"}, "modes.py has changed: look at demo.js"
    config.check(demo.HOME, {"demo": demo.Demo})
    return {"VERSION": __version__, "HOME": demo.HOME, "MORE": demo.MORE, "KINDS": KINDS, "LABEL": demo.Demo.LABEL, "PICTURES": demo.SCENES, "WINDOW": demo.PTZ["window"], "MINUTES": demo.MINUTES, "LAYERS": demo.LAYERS, "FAST": demo.FAST,
            "first": {k: v for k, v in ((k, demo.Demo.first({"kind": k})) for k in KINDS) if v}, "can": {k: a.can(k) for k in shapes},
            "NAMES": modes.NAMES, "SCENES": modes.SCENES, "KEYS": modes.KEYS, "GLOW": modes.GLOW, "WARM": modes.WARM, "PARTY": modes.PARTY, "AGAIN": modes.AGAIN, "BEAT": modes.BEAT, "RED": RED,
            "CHOICES": {m: {k: "list" if t is list else "name" for k, t in c.items()} for m, c in modes.CHOICES.items()},
            "RINGS": assist.RINGS, "LATE": assist.LATE, "LIST": assist.DEMO, "COLUMNS": layout.COLUMNS, "TALLEST": layout.TALLEST, "TYPES": layout.TYPES, "FILE": "~/.spark-os/demo/home.yaml"}


# ---------- what is different from the app ----------
PICTURES = """    const seen = !document.hidden && all.some(x => { const b = x.getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; });
    shot.url ||= seen ? DEMO.photo(id, () => { draw(); pictures(); }) : null;
    if (shot.url) all.forEach(x => { if (x.getAttribute('src') !== shot.url) x.src = shot.url; });
  }
}
"""
PATCH = {   # file -> (old text, new text, how many times) or (first words, last words, new text): everything from the first up to the last
    "app.js": [
        ("await fetch('api/' + path,", "await DEMO.ask('api/' + path,", 1), ("new EventSource('api/events')", "DEMO.events()", 1),
        ("const store = {", "\nlet skew = 0", "const kept = {}, store = { get: k => kept[k] ?? null, set: (k, v) => { kept[k] = v; } };      // only until the next refresh\n"),
        ("    if (shot.url) all.forEach(x =>", "setInterval(pictures, 500);", PICTURES),
        ("bad = d.kind === 'camera' && !s.online && s.error,", "bad = DEMO.lost(d.id),", 1), (": esc(title(s.error))}</em>`", ": \"The picture didn't load. Trying again.\"}</em>`", 1),
        ("$('#home').textContent = H.home; document.title = H.home; ", "", 1),
        # nobody may take the pretend fire for a real one
        ("'This calls nobody. Get out, then call for help'", "'Pretend: there is no fire. This calls nobody. In a real fire, get out, then call for help'", 1),
        # what needs real devices says so
        ("In the demo this finds two made-up devices. With your own home it searches your network.", "This page can't look around your home. Here, Search finds two made-up devices. The installed app asks the real ones on your own network.", 1),
        ("An infrared blaster on your network learns the old remote and stands in for it. No cloud and no maker's app.", "This page can't hear or send infrared: here, Learn makes up a code. The installed app needs an infrared blaster, a small box on your network that learns the old remote and stands in for it.", 1),
        ("'Press it on the remote now'", "'Making one up'", 1), ("toast(`Sent ${x.try}`)", "toast(`${x.try}: nothing was sent, this is a demo`)", 1),
        ("Nothing is sent. Infrared can't answer, so this page shows what it sent last.", "Infrared can't answer, so the app shows what it sent last.", 1),
        ("The bell rings here, so keep this page open somewhere at home.", "The bell rings only while this page is open. Nothing is saved: a refresh starts the house over.", 1),
        ("<h2>Welcome. Let's find your devices.</h2>", "<code>python3 -m spark_home --demo</code></p>", "<h2>You removed everything</h2><p class=\"dim\">Refresh the page to get the made-up house back."),
        ("<code>python3 -m spark_home --demo</code></p>", "</p>", 1),
        ("<p class=\"dim\">Settings file: <code>", "</div>`;\n}\nasync function find", "<p class=\"dim\">This page saves nothing. The installed app keeps your settings in a file on your own computer that you can read and edit.</p>"),
        ("  const real = a.demo ? '' :", "  const names = [...IRKEYS", "  const real = '';\n"),
        ("${a.demo ? '' : '<label style=\"flex-basis:60%\">Address of the blaster<input name=\"blaster\" placeholder=\"http://192.168.1.50\" autocapitalize=\"off\" autocomplete=\"off\" required></label>'}", "", 1)],
    "index.html": [
        ("<head>\n", "</head>", "HEAD"), ("<body>\n", '<body>\n<div class="demobar" role="note">%s</div>\n' % SAY, 1), ('<img src="icon.png"', '<img src="icon.webp"', 1),
        ('<main id="main"></main>\n', 'NOSCRIPT<main id="main"></main>\nAFTER', 1)],
}
AFTER = f"""<footer class="after">
  <section><h2>What you are looking at</h2><p>The real app's page on a made-up house. Tap Theater, then tap it again and everything goes back. Turn the Lab Gimbal under Cams, or press Arrange on Lab Dash.</p><p>The camera pictures are 3D renders, and no real camera is connected.</p></section>
  <section><h2>What is not proven yet</h2><p>Nobody has tried this app with a real bulb, plug, speaker or infrared blaster yet, on a real phone, or on Windows. It was tested with pretend devices and a running Frigate camera server. It is no fire alarm: keep your real smoke alarms.</p></section>
  <section><h2>Use it with your own house</h2><p>Free. It needs a computer at home that stays on, with Python 3.9 or newer. Your phone opens it over your own Wi-Fi. If you like it, a star on GitHub helps other people find it.</p><a class="btn primary" href="{REPO}#use-your-own-devices" target="_blank" rel="noopener">How to install it</a></section>
  <p class="small">This page stores nothing and sends nothing. A refresh starts the house over. Not made by or connected with TP-Link, Bambu Lab or Frigate. <a href="/">Spark OS Lab</a> · <a href="LICENSE.txt">Free for personal use</a> · <a href="/licensing/">Commercial license</a>, and the Night Sky face is <a href="{REPO}#license" target="_blank" rel="noopener">CC BY-SA 4.0</a></p>
</footer>
"""
NOSCRIPT = '<noscript><p class="glass">The demo needs JavaScript. <a href="%s">The app\'s page on GitHub</a> has pictures of every screen.</p></noscript>\n' % REPO


def patched(name):
    s = (APP / "web" / name).read_text(encoding="utf-8")
    for a, b, c in PATCH[name]:
        if isinstance(c, int):
            assert s.count(a) == c, "%s has changed. Expected %d of: %s" % (name, c, a[:90])
            s = s.replace(a, b)
        else:
            i = s.find(a)
            j = s.find(b, i)
            assert s.count(a) == 1 and j > i, "%s has changed. Can't find: %s ... %s" % (name, a[:60], b[:60])
            s = s[:i] + c + s[j:]
    return s


def head():
    org, site = {"@type": "Organization", "@id": SITE + "#org", "name": "Spark OS Lab", "url": SITE}, {"@type": "WebSite", "@id": SITE + "#website", "name": "Spark OS Lab", "url": SITE, "publisher": {"@id": SITE + "#org"}}
    app = {"@type": "WebApplication", "@id": URL + "#app", "url": URL, "name": "Spark Home browser demo", "description": ABOUT, "image": URL + "card.jpg", "applicationCategory": "LifestyleApplication", "operatingSystem": "Any",
           "browserRequirements": "Needs JavaScript.", "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "sameAs": REPO, "publisher": {"@id": SITE + "#org"}, "isPartOf": {"@id": SITE + "#website"}}
    m = lambda kind, rows: "\n".join('<meta %s="%s" content="%s">' % (kind, k, html.escape(v)) for k, v in rows.items())
    alt = "Spark Home in a browser: lights, a window AC, house modes and cameras of a made-up house"
    return "\n".join(["<head>", '<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
                      # the browser itself holds the page to its promise: pictures, style and script from its own address, and no connection to anything
                      '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'self\'; style-src \'self\' \'unsafe-inline\'; img-src \'self\' data:; connect-src \'none\'; base-uri \'none\'; form-action \'none\'">',
                      "<title>%s</title>" % TITLE, m("name", {"description": ABOUT, "theme-color": "#171203", "referrer": "no-referrer"}), '<link rel="canonical" href="%s">' % URL,
                      m("property", {"og:type": "website", "og:site_name": "Spark OS Lab", "og:url": URL, "og:title": TITLE, "og:description": ABOUT, "og:image": URL + "card.jpg", "og:image:type": "image/jpeg", "og:image:width": "1200", "og:image:height": "630", "og:image:alt": alt}),
                      m("name", {"twitter:card": "summary_large_image", "twitter:site": "@sparkoslab", "twitter:title": TITLE, "twitter:description": ABOUT, "twitter:image": URL + "card.jpg", "twitter:image:alt": alt}),
                      '<link rel="icon" href="icon.svg">', '<link rel="apple-touch-icon" href="icon-180.png">', '<link rel="stylesheet" href="style.css">', '<script src="app.js" defer></script>',
                      '<script type="application/ld+json">\n%s\n</script>' % json.dumps({"@context": "https://schema.org", "@graph": [org, site, app]}, ensure_ascii=False, indent=1), ""])


def build(out):
    out = Path(out)
    if out.exists():
        assert not any(out.iterdir()) or (out / "cams").is_dir(), "%s has other files in it" % out
        shutil.rmtree(out)
    (out / "cams").mkdir(parents=True)

    def picture(src, dst, width, **how):
        i = Image.open(APP / src)
        i.resize((width, round(i.height * width / i.width)), Image.LANCZOS).save(out / dst, **how) if width < i.width else i.save(out / dst, **how)
    for name in demo.SCENES:
        picture("demo/%s.jpg" % name, "cams/%s.webp" % name, WIDTH.get(name, 1200), quality=76, method=6)
    picture("web/faces.jpg", "faces.webp", 1500, quality=72, method=6)
    picture("web/icon.png", "icon.webp", 132, quality=86, method=6)
    picture("web/icon.png", "icon-180.png", 180, optimize=True)
    shutil.copyfile(APP / "web/icon.svg", out / "icon.svg")
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE.txt")                                # .txt, or a browser downloads it instead of showing it
    shutil.copyfile(HERE / "card.jpg", out / "card.jpg")
    note = "/* Made by tools/web_demo/build.py in %s. Don't edit this copy. Free for personal use: PolyForm Noncommercial 1.0.0. */\n" % REPO
    app = "const DEMO_DATA = %s;\n%s%s" % (json.dumps(facts(), ensure_ascii=False, separators=(",", ":")), (HERE / "demo.js").read_text(encoding="utf-8"), patched("app.js"))
    for word in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "sendBeacon", "XMLHttpRequest", "WebSocket", "EventSource", "fetch(", "getUserMedia", "192.168.", "http://"):
        assert word not in app, "the demo must not contain " + word
    (out / "app.js").write_text(note + app, encoding="utf-8")
    css = "".join(f.read_text(encoding="utf-8") for f in (APP / "web/glass.css", APP / "web/home.css", HERE / "demo.css"))
    assert css.count("faces.jpg") == 1, "home.css has changed: where are the orb's faces?"
    (out / "style.css").write_text(note + css.replace("faces.jpg", "faces.webp"), encoding="utf-8")
    page = patched("index.html").replace("HEAD</head>", head() + "</head>", 1).replace("NOSCRIPT", NOSCRIPT, 1).replace("AFTER", AFTER, 1)
    assert page.count('<script src="app.js"></script>\n') == 1, "index.html has changed: where is the script?"
    (out / "index.html").write_text(page.replace('<script src="app.js"></script>\n', ""), encoding="utf-8")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    o = build(sys.argv[1])
    print("built %s: %d files, %d KB" % (o, sum(f.is_file() for f in o.rglob("*")), sum(f.stat().st_size for f in o.rglob("*") if f.is_file()) // 1024))
