# Adding a kind of device

There are two ways. A **bridge** is easier: any language, nothing to change here. An **adapter** is a Python file inside Spark Home.

## A bridge

A bridge is a small program of yours that answers at one web address on your network.

| Spark Home sends | Your program answers |
|---|---|
| `GET` every 5 seconds | the state as JSON |
| `POST {"action": "target", "value": 72}` | does it, then answers with the new state |

The state, by kind. Leave out what you don't know.

| `kind` | State | Actions |
|---|---|---|
| `light` | `on`, `brightness` 1 to 100, `kelvin`, `rgb` as `"#ff8800"` | `power` true/false, `brightness`, `kelvin`, `color` |
| `plug` | `on`, `watts` | `power` |
| `climate` | `temp` and `target` in °F, `mode` | `target`, `mode` |
| `mic` | `on` | `power` |
| `smoke` | `listening`, `alarm` | none. No mode ever switches it off |

A light starts with on/off and brightness, a thermostat with 50 to 90 °F and off, heat, cool, auto. Say so if yours is different:

```yaml
  - name: "Shelf Light"
    room: "Office"
    adapter: local_http
    type: bridge
    kind: light
    url: "http://127.0.0.1:8090/shelf"
    can:
      power: true
      color: true
      brightness:
        - 1
        - 100
      kelvin:
        - 2700
        - 6500
```

With a `key:` in the entry, every request carries `Authorization: Bearer <key>`. [examples/bridge_thermostat.py](../examples/bridge_thermostat.py) is a complete bridge.

### Cameras and Privacy mode

A camera entry may say how it is really switched off: `off:` and `on:`, two addresses on your network that get a `POST`, or `plug:`, the id of the smart plug it hangs on. Without either, Privacy mode can only hide its picture, and the page says so. A `smoke` device may also have a `plug:`, which no mode and no "All off" will touch.

## Infrared codes

In `codes:` of a `lan_ir` device, and in the boxes on the Setup page:

| Written like | Is |
|---|---|
| `nec 0x04 0x08` | the most common kind, two bytes or the full 16 bits of each |
| `pronto 0000 006D 0022 ...` | what code lists on the internet use, and what Learn gives you |
| `raw 38000 9000 -4500 560 ...` | the carrier in Hz, then microseconds on, -off, on, -off |
| `button Power` | a button you made yourself on the ESPHome box |
| `http://192.168.1.50/x` | any other address on your network, opened with `POST` |

An `ac` needs `Power` (or `On` and `Off`), and can have `Warmer`, `Cooler` and one button per mode. If the remote has a single `Mode` button that steps through them, add `modes:` with the order. A `tv` and a `remote` can have any buttons.

## An adapter

Put one file in `spark_home/adapters/`. It is found by itself; `adapter: my_lamp` in `home.yaml` then uses it.

```python
from ..safe import DeviceError, ask_json
from .base import Adapter


class MyLamp(Adapter):
    NAME, LABEL = "my_lamp", "My lamp"

    def start(self):                          # don't block: start a thread for anything slow
        for id, device in self.devices.items():
            self.set(id, **self.read(device))

    def read(self, device):
        try:
            return {"online": True, "error": "", "on": ask_json(device["url"])["on"]}
        except DeviceError as e:
            return {"online": False, "error": str(e)}

    def kind(self, id):
        return "light"

    def can(self, id):
        return {"power": True}

    def command(self, id, action, value):     # already checked against can()
        ask_json(self.devices[id]["url"], method="POST", body={"on": value})
        self.set(id, on=value)

    @classmethod
    def wrong(cls, device):
        return "" if device.get("url") else "needs url"
```

### A camera that turns

A camera's `can()` may add `"ptz": {"zoom": [1, 4]}`. The page then lets people drag and pinch in the large picture and shows Home, Set Home and Sleep. Your `command()` gets:

| Action | Value |
|---|---|
| `look` | any of `pan` and `tilt` from -100 to 100, and `zoom` in your range. Many a second during a drag, so return quickly |
| `gimbal` | `"home"` or `"set home"` |
| `sleep` | true or false |

Keep `pan`, `tilt`, `zoom` and `asleep` in the state. Set `rec` to true only while something really records: the page shows REC for it.

---

`set()` tells every open page. The kinds and what each can do are listed at the top of [base.py](../spark_home/adapters/base.py). Use `ask` and `ask_json` from `safe.py` for web requests: they refuse internet addresses.
