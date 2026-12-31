"""The one door every web request to a device goes through. It only opens onto your own network.

The name is looked up once, every address it has is checked, and the connection goes to the address that was checked, so a name can't
point home during the check and somewhere else a moment later. Redirects are never followed."""
import base64
import http.client
import ipaddress
import json
import socket
import ssl
import urllib.parse

SHARED = ipaddress.ip_network("100.64.0.0/10")               # addresses of private overlay networks (WireGuard-style VPNs)
BIGGEST = 16_000_000                                        # bytes. A live video address never ends; this is where we stop reading


class DeviceError(Exception):
    """Something the person should read: the device is off, refused, or answered strangely."""


class NotLocal(DeviceError):
    pass


def is_local(address):
    a = ipaddress.ip_address(address.split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a
    if a.is_unspecified or a.is_multicast:
        return False
    return a.is_private or a.is_loopback or a.is_link_local or (a.version == 4 and a in SHARED)


def look_up(host, port=0, allow_internet=False):
    """The addresses to connect to. Raises NotLocal when any address behind this name is on the internet."""
    try:
        found = [a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise DeviceError("can't find %s on your network" % host) from None
    if not allow_internet and not all(is_local(a) for a in found):
        raise NotLocal("%s is not on your home network, so Spark Home won't talk to it" % host)
    return list(dict.fromkeys(found))


def connect(host, port, timeout, allow_internet=False):
    """A connection to the first checked address that answers. "localhost" is often two addresses, and most programs listen on one."""
    error = None
    for address in look_up(host, port, allow_internet):
        try:
            return socket.create_connection((address, port), timeout=timeout)
        except OSError as e:
            error = e
    raise error


def split(url):
    try:
        u = urllib.parse.urlsplit(url if isinstance(url, str) else "")
        port = u.port
    except ValueError:
        u, port = None, None
    if not u or u.scheme not in ("http", "https") or not u.hostname or any(c <= " " for c in url):
        raise DeviceError("needs an address like http://192.168.1.50:5000")
    return u, port or (443 if u.scheme == "https" else 80)


def ask(url, method="GET", body=None, form=None, headers=None, timeout=6, allow_internet=False, self_signed=False):
    """One request. body is sent as JSON, form as a web form, both may be bytes. Returns (content type, bytes). Anything but a 2xx answer
    is a DeviceError."""
    u, port = split(url)
    head = {"Connection": "close", **(headers or {})}
    if u.username is not None:
        pair = "%s:%s" % (urllib.parse.unquote(u.username), urllib.parse.unquote(u.password or ""))
        head["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        head.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = form.encode()
        head["Content-Type"] = "application/x-www-form-urlencoded"
    conn = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
    try:
        sock = connect(u.hostname, port, timeout, allow_internet)
        conn.sock = sock                                     # closed with the connection from here on
        if u.scheme == "https":
            tls = ssl.create_default_context()
            if self_signed:
                tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
            conn.sock = tls.wrap_socket(sock, server_hostname=u.hostname)
        conn.request(method, (u.path or "/") + ("?" + u.query if u.query else ""), data, head)
        r = conn.getresponse()
        out = r.read(BIGGEST)
        if not 200 <= r.status < 300:
            raise DeviceError({401: "it wants a key or password", 403: "it refused the key or password", 404: "it has nothing at that address"}.get(r.status, "it answered with error %d" % r.status))
        return r.headers.get("Content-Type", ""), out
    except ssl.SSLCertVerificationError:
        raise DeviceError("its certificate is self-made; add self_signed: true if you trust it") from None
    except (TimeoutError, socket.timeout):
        raise DeviceError("no answer") from None
    except (OSError, http.client.HTTPException) as e:
        raise DeviceError("can't reach it (%s)" % (getattr(e, "strerror", None) or type(e).__name__)) from None
    finally:
        conn.close()


def ask_json(url, **kw):
    try:
        out = json.loads(ask(url, **kw)[1] or b"{}")
    except ValueError:
        out = None
    if not isinstance(out, dict):
        raise DeviceError("it answered, but not with the JSON this app expects")
    return out
