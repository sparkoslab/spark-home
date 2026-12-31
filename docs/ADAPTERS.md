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

`set()` tells every open page. The kinds and what each can do are listed at the top of [base.py](../spark_home/adapters/base.py). Use `ask` and `ask_json` from `safe.py` for web requests: they refuse internet addresses.
