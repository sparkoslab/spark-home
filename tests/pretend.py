"""Pretend devices for the tests: small servers on this computer that answer like the real thing."""
import base64
import hashlib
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
                body = json.loads(body or b"null") if "json" in self.headers.get("Content-Type", "json") else body.decode("latin-1")
                seen.append((self.command, self.path, body, dict(self.headers)))
                got = answers.get((self.command, self.path), 404)
                got = got(body) if callable(got) else got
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


class MatterServer:
    """A local Matter server with one plug: greets first, sends news in between, then answers. Checks that the client masks its frames."""

    def __init__(self, test, on=False):
        self.on, self.orders, self.srv = on, [], socket.create_server(("127.0.0.1", 0))
        self.url = "ws://127.0.0.1:%d/ws" % self.srv.getsockname()[1]
        test.addCleanup(self.srv.close)
        threading.Thread(target=self.take, daemon=True).start()

    def take(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.talk, args=(c,), daemon=True).start()

    @staticmethod
    def out(c, j):
        b = json.dumps(j).encode()
        c.sendall(b"\x81" + (bytes([len(b)]) if len(b) < 126 else b"\x7e" + struct.pack(">H", len(b))) + b)

    def talk(self, c):
        with c, c.makefile("rb") as f:
            head = {}
            f.readline()
            for line in iter(f.readline, b"\r\n"):
                if not line:
                    return
                k, _, v = line.decode().partition(":")
                head[k.lower()] = v.strip()
            proof = base64.b64encode(hashlib.sha1((head["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % proof).encode())
            self.out(c, {"fabric_id": 1, "schema_version": 11})
            a, b = f.read(2)
            assert a == 0x81 and b & 128, "one masked text frame"
            n = struct.unpack(">H", f.read(2))[0] if b & 127 == 126 else b & 127
            mask, data = f.read(4), f.read(n)
            j = json.loads(bytes(x ^ mask[i % 4] for i, x in enumerate(data)))
            c.sendall(b"\x89\x02hi")                          # a ping, which wants a pong
            self.out(c, {"event": "attribute_updated", "data": [4, "1/6/0", self.on]})
            self.out(c, {"message_id": j["message_id"], **self.answer(j["command"], j["args"])})
            f.read(1)

    def answer(self, command, args):
        if args.get("node_id", 4) != 4:
            return {"error_code": 5, "details": "Node 9 does not exist"}
        if command == "get_nodes":
            return {"result": [{"node_id": 4, "attributes": {"0/40/5": "Bedroom Plug", "0/29/0": [{"0": 22, "1": 1}], "1/29/0": [{"0": 0x010A, "1": 1}], "1/6/0": self.on, "2/6/0": False, "2/29/0": [{"0": 0x0100}]}}]}
        if command == "read_attribute":
            return {"result": {args["attribute_path"]: self.on}}
        self.orders.append(args)
        self.on = args["command_name"] == "On"
        return {"result": None}


class TpapPlug:
    """A plug that only speaks TPAP: the device's side of SPAKE2+ and AES-128-CCM."""

    def __init__(self, test, mac="02-00-00-00-00-01", secret=None):
        from cryptography.hazmat.primitives.ciphers.aead import AESCCM
        from spark_home import plugs as t
        self.t, self.ccm, self.mac, self.on, self.tries, self.proofs = t, AESCCM, mac, False, 0, 0
        self.secret = secret or t.shaped(t.passcode(t.plain(mac)), None)
        self.answers = {("POST", "/"): self.login}
        self.web = Web(test, self.answers)
        self.port = self.web.port

    def login(self, body):
        t, p, b = self.t, body["params"], base64.b64decode
        ok = lambda r: {"error_code": 0, "result": r}      # noqa: E731
        if p["sub_method"] == "discover":
            return ok({"mac": self.mac, "tpap": {"pake": [0]}})
        M, N_ = (t.point(bytes.fromhex(x)) for x in (t.M_POINT, t.N_POINT))
        if p["sub_method"] == "pake_register":
            self.tries += 1
            salt, rnd, self.y = bytes(range(16)), bytes(32), 0x1234567890ABCDEF
            self.w0, w1 = t.halves(self.secret, salt, 1000)
            self.L, self.hello = t.mul(w1, t.G), b(p["user_random"]) + rnd
            self.share = t.add(t.mul(self.y, t.G), t.mul(self.w0, N_))
            return ok({"iterations": 1000, "cipher_suites": 1, "encryption": "aes_128_ccm", "dev_salt": t.b64(salt), "dev_random": t.b64(rnd), "dev_share": t.b64(t.packed(self.share))})
        X, back = t.point(b(p["user_share"])), t.mul(self.w0, M)
        d = t.add(X, (back[0], t.P - back[1]))
        ours, theirs, key = t.agreed(self.w0, X, self.share, t.mul(self.y, d), t.mul(self.y, self.L), self.hello)
        self.proofs += 1
        if b(p["user_confirm"]) != ours:
            return {"error_code": -2202, "error_info": {"failedAttempts": 1, "remainAttempts": 14}}
        self.aes, self.nonce = self.ccm(t.hkdf(key, b"tp-kdf-salt-aes128-key", b"tp-kdf-info-aes128-key", 16)), t.hkdf(key, b"tp-kdf-salt-aes128-iv", b"tp-kdf-info-aes128-iv", 12)[:8]
        self.answers[("POST", "/stok=abc/ds")] = self.order
        return ok({"dev_confirm": t.b64(theirs), "stok": "abc", "start_seq": 7})

    def order(self, raw):
        raw = raw.encode("latin-1")
        j = json.loads(self.aes.decrypt(self.nonce + raw[:4], raw[4:], None))
        if j["method"] == "set_device_info":
            self.on = j["params"]["device_on"]
        return raw[:4] + self.aes.encrypt(self.nonce + raw[:4], json.dumps({"error_code": 0, "result": {"device_on": self.on}}).encode(), None)
