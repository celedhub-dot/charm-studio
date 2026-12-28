"""The whole app as one thing, for the tests: `server.x` finds x in whichever file of the app it lives in, and
`server.x = fake` replaces it in every file that uses it, so no test has to know where a piece is kept.

    from whole_app import server
"""
import os
import re
import sys

import core
import server as start

HERE = os.path.dirname(os.path.abspath(start.__file__))
ALSO = {"order_ids.py"}  # the app's own files that need nothing from core.py


def parts():
    """server.py, core.py and every loaded file of the app (here or in a folder like pages/) that stands on core.py. The other
    files (charms.py, catalogue.py, ...) hold rules on their own: tests use those directly."""
    for m in list(sys.modules.values()):
        f = os.path.abspath(getattr(m, "__file__", None) or os.sep)
        folder = os.path.dirname(f)
        if m in (start, core):
            yield m
        elif f.endswith(".py") and (folder == HERE or os.path.dirname(folder) == HERE and os.path.basename(folder) != "tests"):
            with open(f, encoding="utf-8") as text:
                if os.path.basename(f) in ALSO or re.search(r"^(from core import|import core\b)", text.read(), re.M):
                    yield m


class Whole:
    def __init__(self):
        object.__setattr__(self, "_all", list(parts()))

    @property
    def __dict__(self):  # unittest.mock looks here to know what it must put back
        return {name: value for m in self._all for name, value in vars(m).items()}

    def __getattr__(self, name):
        found = [vars(m)[name] for m in self._all if name in vars(m)]
        if not found:
            raise AttributeError(f"no file of the app has {name}")
        if any(x is not found[0] for x in found) and not name.startswith("__"):
            raise AttributeError(f"{name} is not the same in {[m.__name__ for m in self._all if name in vars(m)]}")
        return found[0]

    def __setattr__(self, name, value):
        users = [m for m in self._all if name in vars(m)]
        if not users:
            raise AttributeError(f"no file of the app has {name}")
        for m in users:
            setattr(m, name, value)


server = Whole()
