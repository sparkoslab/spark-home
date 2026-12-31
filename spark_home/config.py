"""home.yaml: reading, checking and writing it. No package needed.

This reads the plain part of YAML that a settings file uses: names, values, lists and comments, indented with spaces. Anything fancier
gets an error with the line number instead of a guess. What it writes is ordinary YAML that any other YAML reader understands."""
import json
import os
import re
import shutil
from pathlib import Path

TOP = """# Spark Home settings. The app writes this file when you use Setup, and you can edit it by hand while the app is stopped.
# Comments you add yourself are lost the next time the app saves. The version before that is always in home.yaml.bak.
"""


class ConfigError(Exception):
    pass


# ---- reading ----
def uncomment(s):
    quote, i = "", 0
    while i < len(s):
        c = s[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'" and (i == 0 or s[i - 1] in " :-[{,"):
            quote = c
        elif c == "#" and (i == 0 or s[i - 1] == " "):
            return s[:i]
        i += 1
    return s


def scalar(s, n):
    if s[0] in '"[{':
        try:
            return json.loads(s)
        except ValueError:
            raise ConfigError("line %d: can't read %s" % (n, s)) from None
    if s[0] == "'":
        if len(s) < 2 or s[-1] != "'":
            raise ConfigError("line %d: a quote is missing" % n)
        return s[1:-1].replace("''", "'")
    if s[0] in "|>&*!%@`" or s.startswith(("- ", "? ")):
        raise ConfigError("line %d: put this value in quotes" % n)
    if s in ("true", "false", "null", "~"):
        return {"true": True, "false": False}.get(s)
    if re.fullmatch(r"-?(0|[1-9]\d*)", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


PAIR = re.compile(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s"'\-\[{#][^:]*?|-[^\s:][^:]*?)\s*:(?:\s+(.*))?$""")


def parse(text):
    lines = []
    for n, raw in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        s = uncomment(raw).rstrip()
        if not s.strip() or s == "---":
            continue
        lead = s[:len(s) - len(s.lstrip())]
        if "\t" in lead:
            raise ConfigError("line %d: indent with spaces, not tabs" % n)
        lines.append((len(lead), s.strip(), n))
    if not lines:
        return {}
    value, rest = block(lines, 0, lines[0][0])
    if rest < len(lines):
        raise ConfigError("line %d: the indentation doesn't line up" % lines[rest][2])
    return value


def block(lines, i, indent):
    """The list or the group of names that starts at line i. Returns it and the first line after it."""
    if lines[i][1] == "-" or lines[i][1].startswith("- "):
        out = []
        while i < len(lines) and lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")):
            _, s, n = lines[i]
            item = s[1:].strip()
            if not item:
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    value, i = block(lines, i + 1, lines[i + 1][0])
                else:
                    value, i = None, i + 1
            elif item[0] not in "[{" and PAIR.match(item):     # "- name: x": a group whose first line shares the dash's line
                inner = indent + len(s) - len(item)
                lines[i] = (inner, item, n)
                value, i = block(lines, i, inner)
            else:
                value, i = scalar(item, n), i + 1
            out.append(value)
        return out, i
    out = {}
    while i < len(lines) and lines[i][0] == indent:
        _, s, n = lines[i]
        m = PAIR.match(s)
        if not m:
            raise ConfigError('line %d: expected "name: value"' % n)
        key = m.group(1) if m.group(1)[0] not in "\"'" else scalar(m.group(1), n)
        if key in out:
            raise ConfigError('line %d: "%s" is there twice' % (n, key))
        if m.group(2):
            out[key], i = scalar(m.group(2).strip(), n), i + 1
            continue
        i += 1
        deeper = i < len(lines) and (lines[i][0] > indent or lines[i][0] == indent and lines[i][1].startswith("- "))
        if deeper:
            out[key], i = block(lines, i, lines[i][0])
        else:
            out[key] = None
    return out, i


# ---- writing ----
def dump(value, indent=0):
    pad, out = "  " * indent, []
    name = lambda k: k if re.fullmatch(r"[A-Za-z_]\w*", k) and k.lower() not in ("true", "false", "null", "yes", "no", "on", "off", "y", "n") else quote(k)      # noqa: E731
    pairs = value.items() if isinstance(value, dict) else [(None, v) for v in value]
    for k, v in pairs:
        head = pad + ("- " if k is None else name(k) + ":")
        if isinstance(v, (dict, list)) and v:
            inner = dump(v, indent + 1)
            out.append(head + inner[len(pad) + 2:] if k is None else head + "\n" + inner)
        else:
            out.append(head + (" " if k is not None else "") + (quote(v) if isinstance(v, str) else json.dumps(v)) + "\n")
    return "".join(out)


def quote(s):
    """JSON's quoting is also YAML's, as long as the few characters YAML doesn't allow are escaped."""
    return re.sub("[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff\ud800-\udfff]", lambda m: "\\u%04x" % ord(m.group()), json.dumps(s, ensure_ascii=False))


def write(path, text):
    """All or nothing, readable only by you. The file before this one is kept as .bak."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    os.replace(new, path)


# ---- the settings themselves ----
def slug(name, used=()):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "device"
    out, n = base, 2
    while out in used:
        out, n = "%s-%d" % (base, n), n + 1
    return out


def check(c, adapters):
    """The settings, tidied. Raises ConfigError in words that say which entry is wrong."""
    if not isinstance(c, dict):
        raise ConfigError("home.yaml should look like home.example.yaml")
    devices = c.get("devices") or []
    if not isinstance(devices, list):
        raise ConfigError("devices: should be a list, one entry per device, each starting with a dash")
    if not isinstance(c.get("kasa") or {}, dict):
        raise ConfigError("kasa: should hold username and password")
    seen, out = set(), []
    for i, d in enumerate(devices, 1):
        if not isinstance(d, dict) or not isinstance(d.get("name"), str) or not d["name"].strip():
            raise ConfigError("device %d needs a name (in quotes if it is a number)" % i)
        name = d["name"].strip()
        d = {**d, "id": d.get("id") or slug(name, seen), "name": name, "room": str(d.get("room") or "Home").strip() or "Home"}
        if not isinstance(d["id"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", d["id"]):
            raise ConfigError('"%s": id is only small letters, digits and dashes' % name)
        if d["id"] in seen:
            raise ConfigError('two devices have the id "%s"' % d["id"])
        seen.add(d["id"])
        if d.get("adapter") not in adapters:
            raise ConfigError('"%s": adapter is one of %s' % (name, ", ".join(sorted(adapters))))
        why = adapters[d["adapter"]].wrong(d)
        if why:
            raise ConfigError('"%s": %s' % (name, why))
        out.append(d)
    from .modes import wrong                                 # here, not on top: modes.py needs write() from this file
    why = wrong(c.get("modes") or {}, out)
    if why:
        raise ConfigError(why)
    return {**c, "home": str(c.get("home") or "Home"), "devices": out}


def load(path, adapters):
    try:
        return check(parse(Path(path).read_text(encoding="utf-8")), adapters)
    except UnicodeDecodeError:
        raise ConfigError("%s is not a text file" % path) from None


def save(path, c):
    write(path, TOP + dump({k: v for k, v in c.items() if v not in (None, {}, [])}))
