"""The app's files keep their order: each one has its place in the table of ARCHITECTURE.md, and only uses files above it.

    python tests/test_files.py        # no database, no network
"""
import ast
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
text = (BACKEND.parent / "ARCHITECTURE.md").read_text(encoding="utf-8")
part = text[text.index("\n## Backend"):text.index("\n### ", text.index("\n## Backend"))]
FILE = re.compile(r"`([\w/]+)\.py`")
table = [name.replace("/", ".") for row in part.splitlines() if row.startswith("| `") for name in FILE.findall(row.split("|")[1])]
rules = [name for row in part.splitlines() if row.startswith("Files with rules only") for name in FILE.findall(row)]
files = {".".join(f.relative_to(BACKEND).with_suffix("").parts) for folder in ("", "bot/", "pages/") for f in BACKEND.glob(f"{folder}*.py")
         if f.name != "__init__.py"}
bad = []


def check(what: str, wrong) -> None:
    print("ok  " if not wrong else "FAIL", what, *wrong)
    bad.extend(wrong)


def uses(name: str) -> set:
    """The app's own files this one takes something from, wherever the line stands."""
    tree, got = ast.parse((BACKEND / (name.replace(".", "/") + ".py")).read_text(encoding="utf-8")), set()
    for x in ast.walk(tree):
        if isinstance(x, ast.Import):
            got |= {a.name for a in x.names}
        elif isinstance(x, ast.ImportFrom) and x.module:
            got |= {x.module} if x.module in files else {f"{x.module}.{a.name}" for a in x.names}
    return (got & files) - {name}


check("every file is described once", sorted(files ^ set(table + rules)) + sorted(n for n in files if (table + rules).count(n) > 1))
place = {name: i for i, name in enumerate(table)}
check("a file only uses files above it", [f"{n} uses {u}" for n in table if n in files for u in sorted(uses(n)) if u in place and place[u] > place[n]])
check("a file with rules only uses none of the others", [f"{n} uses {u}" for n in rules if n in files for u in sorted(uses(n)) if u in place])
check("bot/ and pages/ look for pictures from ROOT_DIR, not from their own folder",
      [n for n in sorted(files) if "." in n and "__file__" in (BACKEND / (n.replace(".", "/") + ".py")).read_text(encoding="utf-8")])
check("server.py stays small", [] if len((BACKEND / "server.py").read_text(encoding="utf-8").splitlines()) <= 200 else ["over 200 lines: does it belong in a page?"])
sys.exit(1 if bad else 0)
