"""A WhatsApp message is never lost to a crash or restart and never handled twice; wrong passwords are limited even when
the caller fakes its address. Made-up numbers.

    cd backend
    .venv/Scripts/python.exe tests/test_message_safety.py
"""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_msg_safety"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "600", "META_APP_SECRET": "made-up-secret", "RENDER": "true", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed, sent = 0, []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


class Resp:
    status_code = 200

    def json(self):
        return {"messages": [{"id": "wamid.T" + secrets.token_hex(6)}]}


async def fake_post(cfg, path, body):
    sent.append(str((body.get("text") or {}).get("body") or (body.get("interactive") or {}).get("body", {}).get("text") or body.get("type")))
    return Resp()





async def no_worker():
    """The test takes up the waiting notifications itself."""

server.wa_post, server.webhook_worker = fake_post, no_worker
SHOP = "Test Shop Meesho"
CFG = {"id": "n1", "logical_id": SHOP, "label": SHOP, "provider": "meta", "phone_id": "1", "token": "x", "active": True, "bot_mode": "ask"}


def payload(*texts, phone="919000000901", start=0):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "1"},
        "messages": [{"id": f"wamid.S{start + n}", "from": phone, "timestamp": "1798000000", "type": "text", "text": {"body": t}}
                     for n, t in enumerate(texts)]}}]}]}


try:
    with TestClient(server.app) as c:
        run = c.portal.call
        one = lambda q, *a: run(server.db().fetchval, q, *a)  # noqa: E731
        server.WA_NUMBERS["1"] = CFG

        def post(body, secret="made-up-secret"):
            raw = json.dumps(body).encode()
            sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            return c.post("/api/wa/webhook", content=raw, headers={"X-Hub-Signature-256": sig}).status_code

        print("Messages")
        waiting = "SELECT count(*) FROM wa_inbox"
        saved = "SELECT count(*) FROM wa_messages WHERE direction='in'"
        check(post(payload("hello")) == 200 and one(saved) == 1 and one(waiting) == 0, "a normal message is saved and the safety copy cleared")
        check(post(payload("hello")) == 200 and one(saved) == 1 and one("SELECT unread FROM wa_contacts") == 1 and one(waiting) == 0,
              "WhatsApp sending it twice changes nothing")
        check(post(payload("x", start=50), secret="wrong") == 403 and one(waiting) == 0, "an unsigned notification is not kept")

        real = server.record_message

        async def broken(*a, **k):
            if a[4] == "second":
                raise RuntimeError("the database went away")
            return await real(*a, **k)

        server.record_message = broken
        check(post(payload("first", "second", "third", start=10)) == 200 and one(saved) == 3 and one(waiting) == 1,
              "one failing message doesn't stop the others and is kept")
        server.record_message = real
        check(run(server.run_due_webhooks) == 0, "it isn't tried again before its time")
        run(server.db().execute, "UPDATE wa_inbox SET next_at = now()")
        check(run(server.run_due_webhooks) == 1 and one(saved) == 4 and one("SELECT unread FROM wa_contacts") == 4 and one(waiting) == 0,
              "tried again: only the missing one is added")

        # the server stops after telling WhatsApp "received": nothing processed yet
        run(server.save_webhook, "", payload("sent during a restart", phone="919000000902", start=20))
        # ... or halfway: the message is claimed, not handled
        run(server.save_webhook, "", payload("halfway", phone="919000000903", start=30))
        run(server.db().execute, "INSERT INTO wa_events (message_id, received_at, done) VALUES ('wamid.S30', now(), false)")
        run(server.db().execute, "UPDATE wa_inbox SET next_at = now()")
        check(run(server.run_due_webhooks) == 2 and one(saved) == 6 and one(waiting) == 0, "both are taken up after the restart")
        check(one("SELECT count(*) FROM wa_contacts WHERE bot_due_at IS NOT NULL") == 3, "and the bot will answer them")
        check(not sent, "nothing was sent twice")

        server.record_message = broken
        post(payload("second", phone="919000000904", start=40))
        for _ in range(8):
            run(server.db().execute, "UPDATE wa_inbox SET next_at = now() WHERE next_at IS NOT NULL")
            run(server.run_due_webhooks)
        server.record_message = real
        check(one("SELECT attempts FROM wa_inbox WHERE next_at IS NULL") == 6, "after 6 tries it stops and stays for a person to see")

        print("Login")
        login = lambda ip, pw="wrong-pass", fwd="": c.post("/api/auth/login", json={"password": pw}, headers={  # noqa: E731
            "cf-connecting-ip": ip, "x-forwarded-for": fwd or ip}).status_code
        check(login("203.0.113.9", "legacy-pass-123") == 200, "the right password works")
        got = [login("198.51.100.7", fwd=f"10.0.0.{n}, 198.51.100.7") for n in range(12)]
        check(got[:10] == [401] * 10 and got[10:] == [429] * 2, "a faked address no longer resets the limit", got)
        for n in range(40):
            run(server.db().execute, "INSERT INTO login_events (ip, method, success) VALUES ($1, 'password', false)", f"192.0.2.{n}")
        check(login("198.51.100.99") == 429, "many addresses together are stopped too")
        check(login("203.0.113.9", "legacy-pass-123") == 200, "an address that logged in before is never locked out by them")
        import login_guard
        from starlette.requests import Request
        call = Request({"type": "http", "client": None, "headers": [(b"x-real-ip", b"198.51.100.5"), (b"cf-connecting-ip", b"203.0.113.1"),
                                                                    (b"x-forwarded-for", b"10.9.9.9, 192.0.2.77")]})
        host = {k: os.environ.pop(k, None) for k in ("RENDER", "RAILWAY_ENVIRONMENT_ID")}
        check(login_guard.client_ip(call) == "192.0.2.77", "on an unknown host only the nearest proxy's address counts")
        for key, want in (("RENDER", "203.0.113.1"), ("RAILWAY_ENVIRONMENT_ID", "198.51.100.5")):
            os.environ[key] = "made-up"
            check(login_guard.client_ip(call) == want, f"{key}: the address that the host itself sets counts")
            del os.environ[key]
        os.environ.update({k: v for k, v in host.items() if v is not None})
        print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
