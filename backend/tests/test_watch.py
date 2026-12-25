"""Speed figures and double-send protection (watch.py). No database needed."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402
from fastapi import FastAPI, HTTPException, Request  # noqa: E402

import watch  # noqa: E402

app = FastAPI()
done = []


@app.post("/api/inbox/send")
async def send(request: Request):
    body = await request.json()
    await asyncio.sleep(0.2)
    done.append(body["text"])
    if body["text"] == "refused":
        raise HTTPException(400, "no")
    if body["text"] == "crash":
        raise RuntimeError("boom")
    return {"n": len(done)}


@app.get("/api/orders/{oid}")
async def order(oid: str):
    return {"id": oid}


app.add_middleware(watch.Watch)
passed = 0


def check(cond, label, extra=""):
    global passed
    assert cond, f"FAILED: {label} {extra}"
    passed += 1
    print("  ok ", label)


async def main():
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        def post(text, key=None, login="a"):
            return c.post("/api/inbox/send", json={"text": text}, headers={"Authorization": login, **({"Idempotency-Key": key} if key else {})})
        a, b = await asyncio.gather(post("hi", "k1"), post("hi", "k1"))
        check(done == ["hi"] and a.json() == b.json() == {"n": 1}, "a double click sends once; both get the same answer", (done, a.text, b.text))
        check((await post("hi", "k1")).json() == {"n": 1} and len(done) == 1, "'try again' later: not sent twice")
        await post("hi", "k2")
        check(len(done) == 2, "the same words sent again on purpose (a new key) are sent")
        await post("hi", "k1", login="b")
        check(len(done) == 3, "another login never gets someone else's answer")
        await post("hi"), await post("hi")
        check(len(done) == 5, "without a key nothing changes")
        for text, status in (("refused", 400), ("crash", 500)):
            n = len(done)
            r1, r2 = await post(text, text), await post(text, text)
            check(r1.status_code == r2.status_code == status and len(done) == n + 2, f"{text}: the next try is a real one", (r1.status_code, r2.status_code))
        watch._repeats[next(iter(watch._repeats))]["at"] -= watch.REPEAT_S + 1
        n = len(watch._repeats)
        await post("x", "k9")
        check(len(watch._repeats) == n, "old ones are forgotten")
        await c.get("/api/orders/9876543210")
        s = watch.speed()
        check("GET /orders/{oid}" in watch._times and "9876543210" not in str(watch._times), "no phone or ID is kept, only the kind of request")
        check(s["slowest"][0]["what"] == "POST /inbox/send" and s["p95"] >= s["usual"] >= 0 and s["failures"] == 2, "usual and p95 per kind, failures counted", s)
        check(watch.speed(time.time() + watch.DAY + 60)["count"] == 0, "only the last day counts")


asyncio.run(main())
print(f"\n{passed} checks passed")
