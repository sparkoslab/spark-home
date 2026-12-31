"""Three ways to talk to a smart plug on your own network without its maker's cloud. Kasa and Tapo plugs with older firmware go through
python-kasa, in adapters/lan_kasa.py. These are the others:

    Esphome     any plug that runs ESPHome with its web page on, over plain HTTP
    Matter      any Matter plug you paired with a local Matter server (python-matter-server or matter.js server), over its WebSocket
    Tpap        Tapo and Kasa plugs whose newest firmware only speaks TPAP and that were set up with Matter, so they have no account

Each has read() -> {"on": bool, maybe "watts"} and switch(on). They raise DeviceError in words a person can read."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import threading
import time
import urllib.parse

from . import safe
from .safe import DeviceError

ANSWER = 5                                                   # seconds a plug gets to answer


class Refused(DeviceError):
    """It said no. Asking again would make it worse, so nobody does until the settings change or the app restarts."""


# ---- ESPHome ----
class Esphome:
    def __init__(self, d, **how):
        self.url, self.name, self.power, self.how = d["url"].rstrip("/"), d.get("switch") or "Relay", d.get("power"), {"timeout": ANSWER, **how}

    def path(self, kind, name):
        return "%s/%s/%s" % (self.url, kind, urllib.parse.quote(str(name), safe=""))

    def read(self):
        on = safe.ask_json(self.path("switch", self.name), **self.how).get("value")
        if not isinstance(on, bool):
            raise DeviceError("it has no switch called %s" % self.name)
        out = {"on": on}
        if self.power:
            w = safe.ask_json(self.path("sensor", self.power), **self.how).get("value")
            out["watts"] = round(float(w), 1) if isinstance(w, (int, float)) else None
        return out

    def switch(self, on):
        safe.ask(self.path("switch", self.name) + ("/turn_on" if on else "/turn_off"), method="POST", form="", **self.how)
        time.sleep(0.15)                                     # it answers first and switches a moment later


# ---- Matter ----
class Socket:
    """The small part of WebSocket (RFC 6455) this needs: one text message out, text messages in."""

    def __init__(self, url, allow_internet=False):
        u, port = safe.split("http" + url[2:] if url.startswith("ws") else url)
        self.s = None
        try:
            self.s = safe.connect(u.hostname, port, ANSWER, allow_internet)
            key = base64.b64encode(os.urandom(16)).decode()
            self.s.sendall(("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
                            % (u.path or "/ws", "[%s]" % u.hostname if ":" in u.hostname else u.hostname, port, key)).encode())
            self.f = self.s.makefile("rb")
            first, accept = self.f.readline(1000), ""
            for line in iter(lambda: self.f.readline(8000), b"\r\n"):
                if not line:
                    break
                k, _, v = line.decode("latin-1").partition(":")
                accept = v.strip() if k.lower() == "sec-websocket-accept" else accept
            if b" 101 " not in first or accept != base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode():
                raise DeviceError("that address is not a Matter server")
        except OSError as e:
            self.close()
            raise DeviceError("can't reach the Matter server (%s)" % (e.strerror or "no answer")) from None
        except DeviceError:
            self.close()
            raise

    def frame(self, op, data):
        n, mask = len(data), os.urandom(4)
        size = bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n)
        self.s.sendall(bytes([0x80 | op]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def exactly(self, n):
        out = self.f.read(n)
        if len(out) < n:
            raise DeviceError("the Matter server hung up")
        return out

    def message(self):
        out = b""
        while True:
            a, b = self.exactly(2)
            n = b & 127
            n = struct.unpack(">H", self.exactly(2))[0] if n == 126 else struct.unpack(">Q", self.exactly(8))[0] if n == 127 else n
            if b & 128 or n + len(out) > safe.BIGGEST:
                raise DeviceError("the Matter server answered strangely")
            data, op = self.exactly(n), a & 15
            if op == 8:
                raise DeviceError("the Matter server hung up")
            if op == 9:
                self.frame(10, data)
            elif op < 3:
                out += data
                if a & 128:
                    return out

    def close(self):
        if self.s:
            self.s.close()


def matter(url, command, allow_internet=False, **args):
    """One question to the Matter server. It greets first and may send news in between; only the answer with our number counts."""
    s = Socket(url, allow_internet)
    try:
        s.frame(1, json.dumps({"message_id": "spark", "command": command, "args": args}).encode())
        end = time.time() + ANSWER * 2
        while time.time() < end:
            j = json.loads(s.message())
            if isinstance(j, dict) and j.get("message_id") == "spark":
                if j.get("error_code") is not None:
                    raise DeviceError("the Matter server says: %s" % str(j.get("details") or "error %s" % j["error_code"])[:120])
                return j.get("result")
        raise DeviceError("no answer from the Matter server")
    except ValueError:
        raise DeviceError("the Matter server answered strangely") from None
    except OSError:
        raise DeviceError("no answer. Is it plugged in?") from None
    finally:
        s.close()


class Matter:
    ON_OFF = 6                                               # the number of the On/Off cluster in the Matter standard

    def __init__(self, d, allow_internet=False, **_):
        self.url, self.node, self.end, self.net = d["url"], d["node"], d.get("endpoint", 1), allow_internet

    def read(self):
        where = "%d/%d/0" % (self.end, self.ON_OFF)
        got = matter(self.url, "read_attribute", self.net, node_id=self.node, attribute_path=where)
        on = got.get(where) if isinstance(got, dict) else got
        if not isinstance(on, bool):
            raise DeviceError("that Matter device has no on/off switch at endpoint %d" % self.end)
        return {"on": on}

    def switch(self, on):
        matter(self.url, "device_command", self.net, node_id=self.node, endpoint_id=self.end, cluster_id=self.ON_OFF, command_name="On" if on else "Off", payload={})


# ---- TPAP: SPAKE2+ on P-256 to agree on a key, then AES-128-CCM ----
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
A, B = P - 3, 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296, 0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
M_POINT, N_POINT = "02886e2f97ace46e55ba9dd7242579f2993b64e16ef3dcab95afd497333d8fa12f", "03d8bbd6c639c62937b04d997f38c3770719c629d7014d49a24b4f98baa1292b49"       # from RFC 9383
SEED = b"GqY5o136oa4i6VprTlMW2DpVXxmfW8"                     # the same in every plug: what an account-less plug mixes with its hardware address
LOST = (-2402, -2101, -40420, -40421, -40401)                # its codes for "I forgot who you are"
QUIET = 30                                                   # seconds between two sign-ins. Many quick ones lock the plug


def add(p, q):
    if p is None or q is None:
        return p or q
    if p[0] == q[0] and (p[1] + q[1]) % P == 0:
        return None
    k = ((3 * p[0] * p[0] + A) * pow(2 * p[1], P - 2, P) if p == q else (q[1] - p[1]) * pow(q[0] - p[0], P - 2, P)) % P
    x = (k * k - p[0] - q[0]) % P
    return x, (k * (p[0] - x) - p[1]) % P


def mul(k, p):
    k, out = k % N, None
    while k:
        out = add(out, p) if k & 1 else out
        p, k = add(p, p), k >> 1
    return out


def point(b):
    if len(b) == 65 and b[0] == 4:
        x, y = int.from_bytes(b[1:33], "big"), int.from_bytes(b[33:], "big")
    elif len(b) == 33 and b[0] in (2, 3):
        x = int.from_bytes(b[1:], "big")
        y = pow((x ** 3 + A * x + B) % P, (P + 1) // 4, P)
        y = P - y if y & 1 != b[0] & 1 else y
    else:
        raise ValueError("not a point")
    if x >= P or y >= P or (y * y - (x ** 3 + A * x + B)) % P:
        raise ValueError("not on the curve")
    return x, y


def packed(p):
    return b"\x04" + p[0].to_bytes(32, "big") + p[1].to_bytes(32, "big")


def hkdf(key, salt, info, n):
    prk, out, t = hmac.new(salt, key, hashlib.sha256).digest(), b"", b""
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([len(out) // 32 + 1]), hashlib.sha256).digest()
        out += t
    return out[:n]


def passcode(mac):
    m = bytes.fromhex(mac)
    return hkdf(SEED + m[3:] + m[:3], b"tp-kdf-salt-default-passcode", b"tp-kdf-info-default-passcode", 32).hex().upper()


def shaped(secret, how):
    """The plug says in which shape it wants the passcode. Only shapes seen on real plugs: a wrong guess costs one of its few tries."""
    if not how:
        return secret
    kind, p = str(how.get("type")).lower(), how.get("params") or {}
    if kind == "password_shadow" and str(p.get("passwd_id")) == "2":
        return hashlib.sha1(secret.encode()).hexdigest()
    if kind == "password_sha_with_salt":
        return hashlib.sha256((("admin" if str(p.get("sha_name")) == "0" else "user") + base64.b64decode(p.get("sha_salt", "")).decode() + secret).encode()).hexdigest()
    raise Refused("it wants a sign-in this app doesn't know")


def halves(secret, salt, rounds):
    k = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, rounds, 80)
    return int.from_bytes(k[:40], "big") % N, int.from_bytes(k[40:], "big") % N


def agreed(w0, ours, theirs, z, v, hello):
    """The keys both sides reach: (our proof, their proof, the shared key)."""
    parts = (hashlib.sha256(b"PAKE V1" + hello).digest(), b"", b"", packed(point(bytes.fromhex(M_POINT))), packed(point(bytes.fromhex(N_POINT))), packed(ours), packed(theirs), packed(z), packed(v), w0.to_bytes(32, "big"))
    k = hashlib.sha256(b"".join(len(x).to_bytes(8, "little") + x for x in parts)).digest()
    c = hkdf(k, b"\0" * 32, b"ConfirmationKeys", 64)
    return hmac.new(c[:32], packed(theirs), hashlib.sha256).digest(), hmac.new(c[32:], packed(ours), hashlib.sha256).digest(), hkdf(k, b"\0" * 32, b"SharedKey", 32)


def spake(secret, salt, rounds, hello, theirs, x=None):
    """Our side of SPAKE2+. Returns (our share, our proof, the proof to expect, the shared key)."""
    w0, w1 = halves(secret, salt, rounds)
    x = x or secrets.randbelow(N - 1) + 1
    ours, y = add(mul(x, G), mul(w0, point(bytes.fromhex(M_POINT)))), point(theirs)
    back = mul(w0, point(bytes.fromhex(N_POINT)))
    d = add(y, (back[0], P - back[1]))
    if d is None:
        raise ValueError("a useless share")
    return (packed(ours),) + agreed(w0, ours, y, mul(x, d), mul(w1, d), hello)


class Session:
    """One sign-in. The key comes from the plug's own hardware address, never from an account, and nothing leaves your network."""

    def __init__(self, tpap):
        self.t = tpap
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESCCM
        except ImportError:
            raise Refused("needs one package: python3 -m pip install cryptography") from None
        who = plain(self.login(sub_method="discover").get("mac"))      # free: is this address still the same plug?
        if who != tpap.mac:
            raise DeviceError("another device has this address now. Search again in Setup")
        tpap.last = time.time()                              # from here on it is a real sign-in
        hello = secrets.token_bytes(32)
        r = self.login(sub_method="pake_register", username=hashlib.md5(b"admin").hexdigest(), user_random=b64(hello), cipher_suites=[1], encryption=["aes_128_ccm"], passcode_type="default_userpw")
        rounds = int(r.get("iterations") or 10000)
        if int(r.get("cipher_suites", 1)) != 1 or (r.get("encryption") or "aes_128_ccm") != "aes_128_ccm" or not 1 <= rounds <= 100_000:
            raise Refused("it wants a kind of encryption this app doesn't know")
        share, proof, expect, key = spake(shaped(passcode(tpap.mac), r.get("extra_crypt")), base64.b64decode(r["dev_salt"]), rounds, hello + base64.b64decode(r["dev_random"]), base64.b64decode(r["dev_share"]))
        try:
            r = self.login(sub_method="pake_share", user_share=b64(share), user_confirm=b64(proof))
        except DeviceError as e:
            if "error" in str(e):                            # a "no", not a bad line
                raise Refused("it refused the sign-in. A plug that is tied to a TP-Link account doesn't work this way") from None
            raise
        if not hmac.compare_digest(base64.b64decode(r.get("dev_confirm", "")), expect):
            raise Refused("it couldn't prove that it is your plug")
        self.url, self.seq = "http://%s/stok=%s/ds" % (tpap.at, urllib.parse.quote(str(r.get("sessionId") or r["stok"]), safe="")), int(r["start_seq"])
        self.aes, self.nonce = AESCCM(hkdf(key, b"tp-kdf-salt-aes128-key", b"tp-kdf-info-aes128-key", 16), tag_length=16), hkdf(key, b"tp-kdf-salt-aes128-iv", b"tp-kdf-info-aes128-iv", 12)[:8]

    def login(self, **params):
        j = safe.ask_json("http://%s/" % self.t.at, method="POST", body={"method": "login", "params": params}, **self.t.how)
        if j.get("error_code", 0):
            told = j.get("error_info") or (j.get("result") or {}).get("error_info") or {}
            if isinstance(told, dict) and set(told) & {"failedAttempts", "remainAttempts", "lockedMinute"}:
                raise Refused("it refused the sign-in and counts the tries, so this app stops here. Restart it to try once more")
            raise DeviceError("it answered with error %s" % j["error_code"])
        return j.get("result") or {}

    def ask(self, method, **params):
        body = {"method": method, "request_time_milis": int(time.time() * 1000), "terminal_uuid": b64(hashlib.md5(b"spark-home").digest()), **({"params": params} if params else {})}
        n, self.seq = struct.pack(">I", self.seq), self.seq + 1
        out = safe.ask(self.url, method="POST", body=n + self.aes.encrypt(self.nonce + n, json.dumps(body).encode(), None), headers={"Content-Type": "application/octet-stream"}, **self.t.how)[1]
        try:
            j = json.loads(out if out[:1] == b"{" else self.aes.decrypt(self.nonce + out[:4], out[4:], None))
        except Exception:                                    # cryptography's own "this was not for you", or half an answer
            raise Lost("it answered strangely") from None
        if j.get("error_code", 0):
            raise (Lost if j["error_code"] in LOST or out[:1] == b"{" else DeviceError)("it answered with error %s" % j["error_code"])
        return j.get("result") or {}


class Lost(DeviceError):
    """The plug forgot our session. One new sign-in puts it right."""


def b64(b):
    return base64.b64encode(b).decode()


def plain(mac):
    return "".join(c for c in str(mac or "").upper() if c in "0123456789ABCDEF")


class Tpap:
    def __init__(self, d, allow_internet=False, **_):
        self.at, self.mac = "%s:%d" % (d["host"], d["port"]) if d.get("port") else d["host"], plain(d["mac"])
        self.how, self.session, self.last, self.no, self.turn = {"timeout": ANSWER, "allow_internet": allow_internet}, None, 0.0, None, threading.Lock()

    def ask(self, method, **params):
        with self.turn:
            if self.no:
                raise self.no
            for again in (True, False):
                if not self.session:
                    if time.time() - self.last < QUIET:
                        raise DeviceError("no answer yet, trying again in a moment")
                    try:
                        self.session = Session(self)
                    except Refused as e:
                        self.no = e
                        raise
                    except (ValueError, KeyError, TypeError):
                        raise DeviceError("it answered strangely") from None
                try:
                    return self.session.ask(method, **params)
                except Lost:
                    self.session = None
                    if not again:
                        raise

    def read(self):
        on = self.ask("get_device_info").get("device_on")
        if not isinstance(on, bool):
            raise DeviceError("that device has no on/off switch")
        return {"on": on}

    def switch(self, on):
        self.ask("set_device_info", device_on=on)


TYPES = {"esphome": Esphome, "matter": Matter, "tpap": Tpap}
