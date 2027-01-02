# Spark Home

[![License: free for personal use](https://img.shields.io/badge/license-PolyForm_Noncommercial_1.0.0-blue)](LICENSE) [![Commercial use: paid license](https://img.shields.io/badge/commercial_use-paid_license-orange)](COMMERCIAL_LICENSE.md)

Every light, plug, camera, speaker and old remote in your house in one app, on your own computer.

No account with us. It talks only to your devices: internet addresses are refused, unless you allow them yourself.

**[Try it in your browser](https://sparkoslab.github.io/demo/home/)**, nothing to install: a made-up house. Dim the lamps, set the window AC, tap Theater and tap it again, turn a camera.

![Spark Home, the demo home](docs/dashboard.jpg)

## Try it in three commands

You need Python 3.9 or newer, and git. Nothing else, and no devices.

```bash
git clone https://github.com/sparkoslab/spark-home
cd spark-home
python3 -m spark_home --demo
```

Open <http://localhost:8335>. The home is made up: its lights remember, the room warms up, the print moves along. If that port is taken, add `--port 18335`.

> **Tried:** the demo, on a Mac (Python 3.9) and in a bare Linux container (Python 3.14), clicked through in Chromium and in WebKit, the engine Safari uses. **Not proven yet:** a real bulb, plug, speaker or infrared blaster, a real phone, Windows.

## What it does

- **Lab Dash:** a dashboard you arrange. Press Arrange, drag panes to move them, drag a corner to resize them. It is kept on your computer
- **Home:** every room on one page, a tile per device: switches, dimmers, colors, warm to cool white, air conditioners, TVs, speakers, a 3D printer
- **House modes:** Theater, Music, Privacy, Away and Fire. One tap on, one tap back to how it was
- **Old remotes:** a dumb window AC or TV gets power, temperature, mode and volume on the page. An infrared blaster learns the buttons in Setup
- **Cams:** every camera on one page. A green dot means the picture is live, REC means Frigate is set to record it. The demo's Lab Gimbal turns: drag to look around, pinch to zoom, set its home position, put it to sleep
- **Orbs:** your Glass Orb and its faces
- **Assist:** timers, alarms and a shopping list, in a small file on your computer
- **Your own AI:** a local [MCP server](#let-an-ai-use-it), if you want one
- **Rooms:** a button for each, with everything in it
- **Every screen together:** a change on the phone shows on the wall screen at once
- **Setup in the page:** it finds devices, you name them and pick a room

| Home | Cams |
|---|---|
| ![Every room on one page](docs/home.jpg) | ![Six cameras](docs/cams.jpg) |
| **A camera that turns** | **Orbs** |
| ![Looking around with a camera](docs/gimbal.jpg) | ![The Glass Orb](docs/orbs.jpg) |
| **Arranging Lab Dash** | **One room** |
| ![Arranging the dashboard](docs/arrange.jpg) | ![A room](docs/room.jpg) |
| **Privacy Mode** | **Timers, alarms and the list** |
| ![Cameras and the microphone off, the smoke ear on](docs/privacy.jpg) | ![Assist](docs/assist.jpg) |

<img src="docs/phone.jpg" alt="Spark Home on a phone-sized screen: Theater, the window AC, Privacy Mode and the camera that turns">

## House modes

| Mode | What one tap does |
|---|---|
| Theater | One room: color lamps go down to a warm 10%, other lights go out, TV and receiver come on |
| Music | Every speaker plays in step, lamps take colors. Volumes stay where you left them |
| Privacy | Every camera and microphone off, checked again every 20 seconds. **The smoke alarm ear stays on** |
| Away | Lights, TV and AC off, plus the plugs you choose |
| Fire | Cuts the plugs you choose, then every light swells red, once a second. **It calls nobody.** You start it; it never starts by itself |

Tap again and everything goes back, except what you changed by hand meanwhile. Plugs cut by Fire stay off until you switch them on yourself.

Privacy can only switch off what can be switched off: a camera that sleeps, one with an `off:` address, or one on a smart plug you name in Setup. Any other camera is only hidden on this page, and the bar at the top says so.

## Use your own devices

Start it without `--demo` and the page takes you to Setup:

```bash
python3 -m spark_home
```

| Device | How |
|---|---|
| Tapo and Kasa bulbs, plugs, switches | One free package, below. Then **Search my network** |
| [Frigate](https://frigate.video) cameras | Type the address of Frigate, like `192.168.1.50:5000`. It has to be the port without a password |
| Any camera with a still-picture address | Type the address |
| Bambu Lab printer | Through [Spark Printer](https://github.com/sparkoslab/spark-printer): progress and picture |
| Glass Orb | Through the server of [Spark Orb V1](https://github.com/sparkoslab/spark-orb-v1): face and dim |
| Window AC, TV, receiver, anything infrared | An ESP32 infrared blaster with [this ESPHome file](examples/esphome-ir-blaster.yaml). Setup learns the buttons: press Learn, press the old remote. NEC, Pronto and raw codes work too |
| Smart plugs with ESPHome | Type the address. Its web page has to be on (`web_server:`) |
| Matter plugs | Through your own local Matter server. Type its address |
| Tapo and Kasa plugs with the newest firmware (TPAP) that were set up with Matter | Same search, and `pip install cryptography`. No account |
| Speakers | [Snapcast](https://github.com/badaix/snapcast). Type the address of its server |
| Microphone, smoke alarm ear | A [bridge](docs/ADAPTERS.md) to the program that listens. Spark Home shows and switches it, it does no listening itself |
| Thermostat, or something else | A small program of your own, a [bridge](docs/ADAPTERS.md). There is no ready-made thermostat support |

For Tapo and Kasa, install [python-kasa](https://github.com/python-kasa/python-kasa) in its own corner and start Spark Home from there:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install python-kasa
.venv/bin/python -m spark_home
```

On Windows it is `.venv\Scripts\python`. Newer devices also ask for the sign-in from the maker's phone app, even though everything stays local. Setup has a place for it. `--find` lists what answers on your network and stops.

Everything you set up lands in `~/.spark-os/home.yaml`, a file you can read and edit: [home.example.yaml](home.example.yaml).

**On your phone or a wall screen:** start it with `--lan`. It prints an address with a key in it; open that once on each device. Never open it to the internet.

## Let an AI use it

`python3 -m spark_home.mcp` is a small [MCP](https://modelcontextprotocol.io) server over stdio. It lets an AI program on this computer see the home and switch lights, plugs, AC, TV, speakers, house modes, timers and the list. Start Spark Home, then add this to your AI program's settings:

```json
{"mcpServers": {"spark-home": {"command": "python3", "args": ["-m", "spark_home.mcp"], "cwd": "/path/to/spark-home"}}}
```

It gets the same checks as a tap on the page, and never camera pictures, addresses or passwords. What it does see (names, rooms, what is on, your list) goes wherever that AI runs. With a local model it stays home.

## Privacy and safety

- The page and the server talk to your devices and to nothing else. No fonts, scripts or statistics from elsewhere.
- Every request to a device is checked first, and internet addresses are refused. If you really need one, add `allow_internet: true` to `home.yaml` by hand. Tapo and Kasa devices are never reached over the internet.
- Your passwords and keys are in `home.yaml` in plain text, readable only by your user (on Windows: whoever can open your folder). The page never gets to see them.
- With `--lan` the key crosses your home network unencrypted. Use it on a network you trust.
- A Tapo or Kasa device that refuses the sign-in is not tried again until you change something, so it doesn't lock itself.

## What it can't do

- No schedules, automations or voice. It is no fire alarm: keep your real smoke alarms.
- Timers and alarms ring in the browser, so a page has to be open somewhere, touched once so it may make sound.
- Infrared goes one way. The page shows what it sent, not what the AC did. If somebody used the old remote, set it right on the page.
- Remotes and orbs always look reachable until you press something.
- A power strip switches as a whole.
- Cameras are a still picture about once a second. No sound and no recordings. For alerts use [Spark Cams](https://github.com/sparkoslab/spark-security-cams).
- The printer can be watched, not controlled.
- Turning a camera works in the demo and with an [adapter you write](docs/ADAPTERS.md#a-camera-that-turns). No real gimbal is supported out of the box.

## How far it is tested

| | State |
|---|---|
| Demo home, all pages, Setup | Tested in a real browser engine (Chromium), desktop and phone size (390 x 844) |
| Camera that turns | Demo only, with mouse, keys and a simulated two-finger pinch |
| Frigate | Pictures tested with a running Frigate and six cameras. The REC badge only with a pretend Frigate |
| Spark Printer | Tested with that app's own demo printer. Not with a live print |
| Spark Orb V1 server | Tested with the real server and a program in place of the orb |
| Tapo and Kasa | The real python-kasa package against a **pretend** older bulb and plug. **Not tried on a real bulb or plug**, nor with the newer sign-in |
| Infrared, ESPHome and Matter plugs, Snapcast, bridges | Pretend devices only, written after the official docs and source. **No real blaster, plug or speaker tried with this app yet**, and the ESPHome file has not been compiled |
| Tapo and Kasa plugs with TPAP | A pretend plug that does the real encryption. Not tried on a real one with this app |
| House modes, Assist, MCP | Demo home and pretend devices |
| Browser demo | The same page with the made-up house in JavaScript. Its answers are compared with this server's, one by one, and it was clicked through in Chromium, Firefox and WebKit |
| Linux | The demo, in a bare container |
| A real phone, Safari itself, Windows | Not tried yet |

```bash
python3 -m unittest
python3 tools/web_demo/build.py out/     # rebuild the browser demo (needs Pillow)
```

The browser tests need `playwright` with its Chromium, and the Kasa ones need `python-kasa`. Without them they are skipped. `tests/test_web_demo.py` gives the browser demo and the real server the same long list of taps and compares every answer. It needs Node and Pillow.

## Add a kind of device

One file in `spark_home/adapters/`, or a small program in any language: [docs/ADAPTERS.md](docs/ADAPTERS.md).

## Part of Spark OS

It works alone, and with the other [Spark OS Lab](https://sparkoslab.github.io) apps: `spark-os install home`.

| | |
|---|---|
| **Start here** | [Spark OS](https://github.com/sparkoslab/spark-os): one command and one page for everything below |
| **Home** | [Home](https://github.com/sparkoslab/spark-home) lights, plugs, climate · [Cams](https://github.com/sparkoslab/spark-security-cams) every camera on one page · [Eye](https://github.com/sparkoslab/sparks-eye) weather, earthquakes and aircraft on one map · [VPN](https://github.com/sparkoslab/spark-vpn) a private way into your home |
| **AI** | [Voice](https://github.com/sparkoslab/spark-voice) talk to your own model · [Cortex](https://github.com/sparkoslab/spark-cortex) one memory for every model · [Room](https://github.com/sparkoslab/spark-room) agents that settle objections before they act · [Switch](https://github.com/sparkoslab/spark-switch) one address for all your models |
| **Every day** | [Orders](https://github.com/sparkoslab/spark-orders) deliveries from your own mailbox · [GPS](https://github.com/sparkoslab/spark-gps) maps and directions that work offline · [Auto](https://github.com/sparkoslab/spark-auto) your car in 3D · [Stream](https://github.com/sparkoslab/spark-stream) your own films and music · [Remote](https://github.com/sparkoslab/spark-remote) your phone as a trackpad |
| **3D printing** | [Printer](https://github.com/sparkoslab/spark-printer) watch and steer a Bambu Lab printer · [Glow](https://github.com/sparkoslab/spark-gridfinity-glow) drawers that light up · [Labels](https://github.com/sparkoslab/spark-labels) two-color drawer labels · [AMS Stacker](https://github.com/sparkoslab/spark-ams-stacker) two AMS units over a P2S |
| **Build it** | [Glass Orb V1](https://github.com/sparkoslab/spark-orb-v1) a glass orb for your desk · [Dual Rack](https://github.com/sparkoslab/spark-dual-rack) a tower for two small AI computers |

Found it useful? A star helps other people find it. Something broken? [Open an issue](https://github.com/sparkoslab/spark-home/issues), and leave your keys and addresses out of it.

**Building a full homelab dashboard?** See the [Spark Glass UI & Homelab Ops Starter Kit](https://sparkoslab.github.io/kits/#glass-ops), all [Spark OS Lab Field Guides & Kits](https://sparkoslab.github.io/kits/), and our [zero-support desk & homelab 3D print packs](https://sparkoslab.github.io/prints/).

## License

**Free for personal use**: your home, your home lab, learning and hobby projects, under the [PolyForm Noncommercial License 1.0.0](LICENSE). **If you use it to make money, you need a paid license**: [what counts, and how to get one](COMMERCIAL_LICENSE.md) ([sparkoslab.github.io/licensing](https://sparkoslab.github.io/licensing/)).

Everything up to commit [`8023f5a`](https://github.com/sparkoslab/spark-home/tree/8023f5a) came out under MIT, and those copies stay MIT.

The demo pictures are 3D renders. The orb faces come from the Spark Orb V1 firmware; the Night Sky one is drawn from the HYG star database and Stellarium's constellation figures, both [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), and that picture is under the same license. Not made by or connected with TP-Link, Bambu Lab or Frigate.
