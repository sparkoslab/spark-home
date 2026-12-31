#!/usr/bin/env python3
"""A bridge: a small program that lets Spark Home control something it doesn't know. This one is a thermostat that only pretends.
Replace the two marked places with whatever talks to your own device.

    python3 examples/bridge_thermostat.py

and in ~/.spark-os/home.yaml:

  - name: "Thermostat"
    room: "Hallway"
    adapter: local_http
    type: bridge
    kind: climate
    url: "http://127.0.0.1:8090/thermostat"
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

now = {"temp": 68.5, "target": 70, "mode": "heat"}


class Bridge(BaseHTTPRequestHandler):
    def do_GET(self):                                        # Spark Home asks every 5 seconds
        # HERE: read the real numbers from your device into now
        out = json.dumps(now).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):                                       # {"action": "target", "value": 72}
        order = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        # HERE: tell your device
        if order["action"] in now:
            now[order["action"]] = order["value"]
        self.do_GET()                                        # answer with the new state


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8090), Bridge).serve_forever()
