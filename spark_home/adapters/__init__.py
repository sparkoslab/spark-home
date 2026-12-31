"""Every file in this folder that holds an Adapter class is found here by itself. To add a kind of device, add a file: docs/ADAPTERS.md."""
import importlib
import pkgutil

from .base import Adapter


def all_adapters():
    out = {}
    for m in pkgutil.iter_modules(__path__):
        for x in vars(importlib.import_module("%s.%s" % (__name__, m.name))).values():
            if isinstance(x, type) and issubclass(x, Adapter) and x.NAME:
                out[x.NAME] = x
    return out
