"""Pretend devices for the tests: small servers on this computer that answer like the real thing."""
import json
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

JPEG = b"\xff\xd8\xff\xe0 pretend picture \xff\xd9"


class Web:
    """answers: {(method, path): value or function(request body) -> value}. bytes = a picture, int = that error code, else JSON."""

    def __init__(self, test, answers):
        self.seen = seen = []

        class H(BaseHTTPRequestHandler):
            def reply(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen.append((self.command, self.path, json.loads(body or b"null"), dict(self.headers)))
                got = answers.get((self.command, self.path), 404)
                got = got(json.loads(body or b"null")) if callable(got) else got
                code, out = (got, b"{}") if isinstance(got, int) else (200, got if isinstance(got, bytes) else json.dumps(got).encode())
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", "http://example.com/")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_GET = do_POST = reply

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        test.addCleanup(srv.server_close)
        test.addCleanup(srv.shutdown)
        self.port = srv.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port


def scramble(data, back=False):
    """The older Kasa devices' own light scrambling of their JSON."""
    key, out = 171, bytearray()
    for b in data:
        out.append(key ^ b)
        key = b if back else out[-1]
    return bytes(out)


class KasaDevice:
    """An older Kasa bulb or plug: the same JSON over UDP (searching) and TCP (everything else), on one port."""

    def __init__(self, test, bulb=True, mac="02:00:00:00:00:01", port=0):
        self.info = {"alias": "Pretend Bulb" if bulb else "Pretend Plug", "model": "KL130(US)" if bulb else "HS103(US)", "mac": mac, "deviceId": "0" * 40, "hwId": "0" * 32, "oemId": "0" * 32,
                     "sw_ver": "1.0", "hw_ver": "1.0", "rssi": -50, "err_code": 0, "feature": "TIM"}
        if bulb:
            self.info.update(mic_type="IOT.SMARTBULB", is_dimmable=1, is_color=1, is_variable_color_temp=1, preferred_state=[], ctrl_protocols={"name": "Linkie", "version": "1.0"},
                             light_state={"on_off": 1, "mode": "normal", "hue": 0, "saturation": 0, "color_temp": 3000, "brightness": 50, "err_code": 0})
        else:
            self.info.update(type="IOT.SMARTPLUGSWITCH", relay_state=0, on_time=0, icon_hash="", dev_name="Smart Plug", active_mode="none", led_off=0, updating=0)
        self.orders = []
        tcp = socket.create_server(("127.0.0.1", port))
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.port = tcp.getsockname()[1]
        udp.bind(("127.0.0.1", self.port))
        for s in (tcp, udp):
            test.addCleanup(s.close)
        threading.Thread(target=self.take, args=(tcp,), daemon=True).start()
        threading.Thread(target=self.found, args=(udp,), daemon=True).start()

    def answer(self, ask):
        out = {}
        for part, calls in ask.items():
            out[part] = {}
            for name, args in calls.items():
                if name == "get_sysinfo":
                    out[part][name] = self.info
                elif name == "set_relay_state":
                    self.orders.append(args)
                    self.info["relay_state"] = args["state"]
                    out[part][name] = {"err_code": 0}
                elif name == "transition_light_state":
                    self.orders.append(args)
                    now = self.info["light_state"]
                    now = {"on_off": 0, "err_code": 0, **now.get("dft_on_state", now), **{k: v for k, v in args.items() if k != "ignore_default"}}
                    if not now["on_off"]:                    # while it is off, a real bulb keeps its settings one level down
                        now = {"on_off": 0, "err_code": 0, "dft_on_state": {k: v for k, v in now.items() if k not in ("on_off", "err_code")}}
                    self.info["light_state"] = now
                    out[part][name] = dict(self.info["light_state"])
                elif name == "get_timezone":
                    out[part][name] = {"index": 0, "err_code": 0}
                elif name == "get_time":
                    out[part][name] = {"year": 2026, "month": 1, "mday": 1, "hour": 0, "min": 0, "sec": 0, "err_code": 0}
                elif name == "get_light_state":
                    out[part][name] = dict(self.info["light_state"])
                else:
                    out[part][name] = {"err_code": -1, "err_msg": "module not support"}
        return scramble(json.dumps(out).encode())

    def found(self, udp):
        while True:
            try:
                data, who = udp.recvfrom(4096)
                udp.sendto(self.answer(json.loads(scramble(data, back=True))), who)
            except ValueError:
                pass
            except OSError:
                return

    def take(self, tcp):
        while True:
            try:
                c, _ = tcp.accept()
            except OSError:
                return
            threading.Thread(target=self.talk, args=(c,), daemon=True).start()

    def talk(self, c):
        with c, c.makefile("rb") as f:
            while True:
                try:
                    n = f.read(4)
                except OSError:
                    return
                if len(n) < 4:
                    return
                out = self.answer(json.loads(scramble(f.read(struct.unpack(">I", n)[0]), back=True)))
                c.sendall(struct.pack(">I", len(out)) + out)
