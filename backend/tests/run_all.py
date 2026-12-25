"""Run every test file, a few at a time, each in its own throwaway schema. Used by GitHub before anything goes live.

    python tests/run_all.py            # all but the ones that call the paid AI
    python tests/run_all.py labels     # only the named ones
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PAID = {"ai_live", "bot_live"}  # real AI calls: run by hand


def run(name: str) -> bool:
    started = time.time()
    try:
        p = subprocess.run([sys.executable, str(TESTS / f"test_{name}.py")], cwd=TESTS.parent, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=1200, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        ok, out = p.returncode == 0, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        ok, out = False, f"{(e.stdout or b'')[-3000:]!r}\nstopped after 20 minutes"
    print(f"{'ok    ' if ok else 'FAILED'} {name} ({time.time() - started:.0f}s)", flush=True)
    if not ok:
        print("\n".join("      " + x[:400] for x in out.splitlines() if "HTTP Request" not in x)[-3500:], flush=True)
    return ok


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(p.stem[5:] for p in TESTS.glob("test_*.py") if p.stem[5:] not in PAID)
    with ThreadPoolExecutor(int(os.environ.get("TEST_WORKERS", "4"))) as pool:
        results = dict(zip(names, pool.map(run, names)))
    bad = [n for n, ok in results.items() if not ok]
    print(f"\n{len(names) - len(bad)} of {len(names)} test files passed" + (f"; failed: {', '.join(bad)}" if bad else ""))
    sys.exit(1 if bad else 0)
