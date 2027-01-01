"""python3 -m spark_home            open http://localhost:8335
python3 -m spark_home --demo     a made-up home, nothing needed
python3 -m spark_home --lan      also usable from your phone and other screens at home, with a key
python3 -m spark_home.mcp        let an AI on this computer use the running app, see README
python3 -m spark_home --find     list the Tapo and Kasa devices on your network, then stop"""
import argparse
import os
import sys
from pathlib import Path

from . import web
from .config import ConfigError
from .hub import Home
from .safe import DeviceError


def build(home):
    site = web.App("Spark Home", Path(__file__).resolve().parent / "web")
    site.home = home
    for method, path, fn in (("GET", "home", home.view), ("GET", "events", home.events), ("GET", "picture", home.picture), ("GET", "setup", home.setup),
                             ("POST", "command", home.command), ("POST", "layout", home.arrange), ("POST", "setup/find", home.find), ("POST", "setup/add", home.add),
                             ("POST", "setup/change", home.change), ("POST", "setup/sign-in", home.sign_in),
                             ("POST", "setup/modes", home.choose), ("POST", "setup/infrared", home.infrared), ("POST", "mode", home.mode), ("POST", "assist", home.assist.command)):
        site.route(method, "/api/" + path, fn)
    return site


def list_devices(home):
    a = home.adapters["lan_kasa"]
    if a.missing():
        raise SystemExit("This search needs one package. Install it with:  " + a.missing())
    print("Looking for Tapo and Kasa devices...", flush=True)
    try:
        found = a.find(home.conf)
    except DeviceError as e:
        raise SystemExit(str(e)) from None
    for d in found:
        print("  %-28s %-6s %-28s %s" % (d["name"], d.get("kind", ""), d["where"], d.get("note", "")))
    print("%d found. Add them on the Setup page." % len(found) if found else "None answered. Is this computer on the same network as they are?")


def main(argv=None):
    if sys.version_info < (3, 9):
        raise SystemExit("Spark Home needs Python 3.9 or newer")
    p = web.add_arguments(argparse.ArgumentParser(prog="python3 -m spark_home", description="Your home on one page, from your own computer."), 8335)
    p.add_argument("--demo", action="store_true", help="a made-up home to try; your own settings are not touched")
    p.add_argument("--find", action="store_true", help="list the Tapo and Kasa devices on your network, then stop")
    p.add_argument("--folder", default=os.environ.get("SPARK_OS_FOLDER") or "~/.spark-os", help="where home.yaml and layout.json live (default ~/.spark-os)")
    args = p.parse_args(argv)
    folder = Path(args.folder).expanduser()
    try:
        home = Home(folder, args.demo)
    except ConfigError as e:
        raise SystemExit("There is a mistake in home.yaml. %s" % e) from None
    except OSError as e:
        raise SystemExit("Can't use %s (%s). Pick another folder with --folder" % (e.filename or folder, e.strerror or e)) from None
    if args.find:
        home.stop()
        return list_devices(home)
    srv = web.start(build(home), args, folder)
    if args.demo:
        print("This is the made-up demo home. Leave out --demo to set up your own.", flush=True)
    home.begin()
    try:
        web.serve(srv)
    finally:
        home.stop()


if __name__ == "__main__":
    main()
