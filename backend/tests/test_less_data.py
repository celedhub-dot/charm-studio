"""The server sends little: compressed answers, empty ones when nothing changed (less_data.py), and few questions to the
database while nothing waits (the worker of bot/incoming.py). No database needed.

    python tests/test_less_data.py
"""
import asyncio
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("AUTH_SECRET", "x" * 40)
os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import JSONResponse, Response, StreamingResponse  # noqa: E402
from starlette.middleware.cors import CORSMiddleware  # noqa: E402

from less_data import LessData  # noqa: E402
from bot import incoming, reading  # noqa: E402

app, chats, sent = FastAPI(), [{"name": f"Customer {i}", "last_preview": "नमस्ते hello"} for i in range(300)], []
ORIGIN = "https://shop.example"


@app.get("/list")
async def chat_list():
    return chats


@app.get("/none")
async def none():
    return []


@app.get("/secret")
async def secret():
    return JSONResponse({"key": "k" * 900}, headers={"Cache-Control": "no-store"})


@app.get("/photo")
async def photo():
    return Response(b"\xff\xd8" + b"1" * 5000, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/pieces")
async def pieces():
    return StreamingResponse((b"line\n" * 200 for _ in range(3)), media_type="text/csv")


@app.get("/missing")
async def missing():
    raise HTTPException(404, "no" * 600)


@app.post("/save")
async def save():
    return chats


app.add_middleware(LessData)
app.add_middleware(CORSMiddleware, allow_origins=[ORIGIN], allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Rows"])


async def outside(scope, receive, send):
    """What really leaves the server."""
    async def counting(message):
        sent.append(len(message.get("body", b"")))
        await send(message)
    await app(scope, receive, counting)


passed = 0


def check(cond, label, extra=""):
    global passed
    assert cond, f"FAILED: {label} {extra}"
    passed += 1
    print("  ok ", label)


async def answers():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=outside), base_url="http://t", headers={"Origin": ORIGIN}) as c:
        async def ask(path, how="GET", **headers):
            sent.clear()
            r = await c.request(how, path, headers=headers)
            return r, sum(sent)
        plain, whole = await ask("/list", **{"Accept-Encoding": "identity"})
        packed, small = await ask("/list")
        check(plain.json() == packed.json() == chats and "content-encoding" not in plain.headers, "the same chats, packed or not")
        check(packed.headers["content-encoding"] == "gzip" and small * 7 < whole and int(packed.headers["content-length"]) == small,
              f"packed: {whole} letters go out as {small}")
        check("Accept-Encoding" in packed.headers["vary"] and "Origin" in packed.headers["vary"], "both reasons why answers differ are named")
        mark = packed.headers["etag"]
        check(packed.headers["cache-control"] == "private, no-cache" and mark == plain.headers["etag"], "the browser keeps it, and asks every time")
        same, nothing = await ask("/list", **{"If-None-Match": mark})
        check(same.status_code == 304 and nothing == 0 and same.headers["etag"] == mark, "nothing changed: an empty answer")
        check(same.headers["access-control-allow-origin"] == ORIGIN and "content-length" not in same.headers, "which the app's own pages may read")
        chats[0]["last_preview"] = "new message"
        new, much = await ask("/list", **{"If-None-Match": mark})
        check(new.status_code == 200 and new.json()[0]["last_preview"] == "new message" and much, "a new message: the new list goes out")
        r, _ = await ask("/list", **{"If-None-Match": f'"other", {new.headers["etag"]}'})
        check(r.status_code == 304, "one of several marks fits")
        r, _ = await ask("/save", "POST", **{"If-None-Match": new.headers["etag"]})
        check(r.status_code == 200 and r.json() == chats and "etag" not in r.headers and r.headers["content-encoding"] == "gzip", "saving: always a full answer, packed")
        r, _ = await ask("/none")
        again, _ = await ask("/none", **{"If-None-Match": r.headers["etag"]})
        check(r.json() == [] and "content-encoding" not in r.headers and again.status_code == 304, "a tiny answer isn't packed")
        r, _ = await ask("/secret")
        check(r.headers["cache-control"] == "no-store" and "etag" not in r.headers, "what must not be kept stays so")
        r, n = await ask("/photo")
        check(n == 5002 and "content-encoding" not in r.headers and "etag" not in r.headers and "86400" in r.headers["cache-control"], "photos go out as they are")
        r, _ = await ask("/pieces")
        check(r.text == "line\n" * 600 and "content-encoding" not in r.headers, "a file sent in pieces is complete")
        r, _ = await ask("/missing")
        check(r.status_code == 404 and r.json()["detail"].startswith("nono") and "etag" not in r.headers, "an error stays an error")
        chats.extend({"name": f"More {i}", "last_preview": os.urandom(40).hex()} for i in range(3000))
        r, n = await ask("/list")
        check(r.json() == chats and n < 260_000, "a very big list, packed beside the other work")


async def worker():
    """Time runs 50 times faster here."""
    due, asked, ran = {"at": None}, [], []

    async def next_due():
        asked.append(time.monotonic())
        return None if due["at"] is None else due["at"] - time.monotonic()

    async def replies():
        ran.append(time.monotonic())
        due["at"] = None

    async def reads():
        if due.pop("broken", None):
            raise RuntimeError("the database is away")
    real = {k: getattr(incoming, k) for k in ("next_due", "run_due_bot_replies", "run_due_reads", "READ_POLL_S", "LOOK_S")}
    for k, v in {"next_due": next_due, "run_due_bot_replies": replies, "run_due_reads": reads, "READ_POLL_S": 0.02, "LOOK_S": 0.6}.items():
        setattr(incoming, k, v)

    def message(wait=0.2):
        due["at"] = time.monotonic() + wait
        reading.look_in(wait)
    task = asyncio.create_task(incoming.read_worker())
    try:
        await asyncio.sleep(1.5)
        check(2 <= len(asked) <= 4 and not ran, f"nothing waits: {len(asked)} questions in the time of 75 rounds")
        asked.clear()
        message()
        at = due["at"]
        await asyncio.sleep(0.4)
        check(len(ran) == 1 and 0 <= ran[0] - at < 0.1 and len(asked) <= 4, "a message: answered when its time has come, not later", (ran, at, len(asked)))
        ran.clear()
        message()
        await asyncio.sleep(0.12)
        message()  # the customer goes on writing: the wait starts again
        at = due["at"]
        await asyncio.sleep(0.4)
        check(len(ran) == 1 and 0 <= ran[0] - at < 0.1, "the customer writes on: the reply waits for the last message", (ran, at))
        ran.clear()
        due.update(at=time.monotonic(), broken=True)
        reading.look_in(0)
        await asyncio.sleep(0.3)
        check(len(ran) == 1, "an error: tried again at the next round")
        ran.clear()
        due["at"] = time.monotonic()  # left by the server before a restart: nobody told this one
        await asyncio.sleep(0.8)
        check(len(ran) == 1, "what it wasn't told is found at the next look")
    finally:
        task.cancel()
        for k, v in real.items():
            setattr(incoming, k, v)
    check(incoming.LOOK_S <= 15 and incoming.READ_POLL_S <= 2, "in the app: a look every 15 seconds, and 2 seconds at most after its time")


asyncio.run(answers())
asyncio.run(worker())
print(f"\n{passed} checks OK")
