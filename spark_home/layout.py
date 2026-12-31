"""The dashboard: which panes are on it, in which order, how big. Kept in layout.json next to home.yaml."""
import json

from .config import write

COLUMNS, TALLEST = 4, 6                                      # the grid the page draws; six rows fill a 4K wall screen
TYPES = ("device", "room", "lights", "cameras", "clock", "modes", "assist")


def default(devices):
    """A first arrangement: the modes, then with one device of each kind a full 4 x 4 block."""
    first = {}
    for d in devices:
        first.setdefault(d["kind"], d["id"])
    one = lambda kind: [("device", first[kind], 1, 2)] if kind in first else []       # noqa: E731
    out = ([("modes", "", 4, 1)] if first else []) + [("clock", "", 1, 1)] + one("climate")
    if "camera" in first:
        out.append(("cameras", "", 2, 2))
    if "light" in first or "plug" in first:
        out.append(("lights", "", 1, 3))
    out += one("printer") + one("orb") + (one("ac") or one("tv") or one("remote"))
    return [{"id": "p%d" % n, "type": t, "ref": r, "w": w, "h": h} for n, (t, r, w, h) in enumerate(out, 1)]


def clean(panes):
    """Panes from the page or from the file, or ValueError."""
    if not isinstance(panes, list):
        raise ValueError("panes should be a list")
    out, seen = [], set()
    for p in panes:
        if not isinstance(p, dict) or p.get("type") not in TYPES or not isinstance(p.get("ref", ""), str) or not isinstance(p.get("id"), str) or p["id"] in seen:
            raise ValueError("that is not a pane")
        if any(type(p.get(k)) is not int or not 1 <= p[k] <= top for k, top in (("w", COLUMNS), ("h", TALLEST))):
            raise ValueError("a pane is 1 to %d wide and 1 to %d high" % (COLUMNS, TALLEST))
        seen.add(p["id"])
        out.append({"id": p["id"], "type": p["type"], "ref": p.get("ref", ""), "w": p["w"], "h": p["h"]})
    return out


def load(path):
    try:
        return clean(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):                            # none yet, or damaged: the page starts from the default
        return None


def save(path, panes):
    write(path, json.dumps(panes, indent=1) + "\n")
