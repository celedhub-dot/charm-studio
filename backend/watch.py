"""How fast every request is answered (kept in memory for the last day), and no double sends when the same request arrives
twice (a double click, or "try again" after the internet dropped)."""
import asyncio
import hashlib
import logging
import time
from collections import deque
from typing import Any, Dict, List

log = logging.getLogger("charm_studio.requests")
SLOW_S = 2.0  # slower than this gets a line in Render's log
DAY = 24 * 3600
KEEP = 400  # newest requests kept per kind
REPEAT_S = 15 * 60  # how long a sent request is remembered
MAX_ANSWER = 200_000

_times: Dict[str, deque] = {}
_repeats: Dict[str, Dict[str, Any]] = {}


def note(kind: str, seconds: float, failed: bool) -> None:
    _times.setdefault(kind, deque(maxlen=KEEP)).append((time.time(), seconds, failed))


def _p(values: List[float], part: float) -> float:
    return round(sorted(values)[min(len(values) - 1, int(len(values) * part))], 2)


def speed(now: float = None) -> Dict[str, Any]:
    """The last day: half of the requests are faster than `usual`, 95 of 100 are faster than `p95`."""
    since = (now or time.time()) - DAY
    rows, everything, failures = [], [], 0
    for kind, items in list(_times.items()):
        seen = [(s, bad) for at, s, bad in items if at >= since]
        if not seen:
            continue
        seconds = [s for s, _ in seen]
        everything += seconds
        failures += sum(bad for _, bad in seen)
        rows.append({"what": kind, "count": len(seen), "usual": _p(seconds, 0.5), "p95": _p(seconds, 0.95)})
    rows.sort(key=lambda r: -r["p95"])
    return {"count": len(everything), "failures": failures, "usual": _p(everything, 0.5) if everything else None,
            "p95": _p(everything, 0.95) if everything else None, "slowest": [r for r in rows if r["count"] >= 5][:6]}


class Watch:
    """Innermost layer around the app."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        key = headers.get(b"idempotency-key", b"") if scope["method"] == "POST" else b""
        if not key:
            return await self._timed(scope, receive, send)
        # the login is part of it: nobody gets the answer to somebody else's request
        key = hashlib.sha256(b"\n".join((headers.get(b"authorization", b""), scope["path"].encode(), key))).hexdigest()
        now = time.time()
        for old in [k for k, v in _repeats.items() if now - v["at"] > REPEAT_S]:
            del _repeats[old]
        while key in _repeats:  # it came before: wait for the first one's answer and give the same
            first = _repeats[key]
            await first["done"].wait()
            if first["answer"]:
                for message in first["answer"]:
                    await send(message)
                return
        mine = _repeats[key] = {"at": now, "done": asyncio.Event(), "answer": None}
        answer: List[Dict[str, Any]] = []

        async def keeping(message):
            answer.append(message)
            await send(message)
        good = False
        try:
            await self._timed(scope, receive, keeping)
            good = bool(answer) and answer[0].get("status", 500) < 400 and sum(len(m.get("body", b"")) for m in answer) <= MAX_ANSWER
        finally:
            if good:
                mine["answer"] = answer
            else:  # it didn't work: the next try is a real one
                _repeats.pop(key, None)
            mine["done"].set()

    async def _timed(self, scope, receive, send):
        started, status = time.perf_counter(), 500

        async def seeing(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
        try:
            await self.app(scope, receive, seeing)
        finally:
            seconds = time.perf_counter() - started
            route = getattr(scope.get("route"), "path", "")  # "/api/orders/{oid}": never the phone or ID itself
            if route and scope["method"] != "OPTIONS":
                note(f"{scope['method']} {route.removeprefix('/api')}", seconds, status >= 500)
                if seconds >= SLOW_S or status >= 500:
                    log.warning("%s %s %s: %s in %.1fs", "FAILED" if status >= 500 else "SLOW", scope["method"], route, status, seconds)
