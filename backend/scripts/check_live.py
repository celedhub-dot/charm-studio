"""Is the live server really working? Used by GitHub right after an update; exits 1 when it isn't, and the update is undone.

    python scripts/check_live.py https://server.example [version it must be running; left out when backend/ did not change]
"""
import json
import sys
import time
import urllib.error
import urllib.request

WAIT_MIN = 15  # Railway builds a new version in 2-5 minutes and keeps the old one running until the new one answers


def call(url: str, method: str = "GET", body: bytes = None):
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json", "User-Agent": "live-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001 (restarting, no network)
        return 0, str(e).encode()


def health(base: str) -> dict:
    status, body = call(f"{base}/api/health")
    try:
        return json.loads(body) if status == 200 else {}
    except ValueError:
        return {}


def main() -> int:
    base, version = sys.argv[1].rstrip("/"), (sys.argv[2] if len(sys.argv) > 2 else "")
    end = time.time() + WAIT_MIN * 60
    while version and health(base).get("version") != version[:12]:
        if time.time() > end:
            print(f"The new version did not start within {WAIT_MIN} minutes.")
            return 1
        time.sleep(10)
    bad = []
    for i in range(6):  # half a minute: a version that starts and then falls over is caught too
        if not health(base).get("ok"):
            bad.append(f"health check {i + 1}")
        time.sleep(5)
    for what, want, got in (
        ("orders are closed without a login", 401, call(f"{base}/api/orders?limit=1")[0]),
        ("a wrong login is refused", 401, call(f"{base}/api/auth/login", "POST", b'{"email":"nobody@example.test","password":"wrong"}')[0]),
        ("a WhatsApp notification without a signature is refused", 403, call(f"{base}/api/wa/webhook", "POST", b'{"entry":[]}')[0]),
    ):
        print(f"{'ok ' if got == want else 'BAD'} {what}: {got}")
        if got != want:
            bad.append(what)
    print("The live server works." if not bad else "NOT working: " + "; ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
