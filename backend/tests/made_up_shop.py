"""A made-up shop for the tests of rare cases: its own throwaway schema, and WhatsApp and the AI faked, so nothing is sent
and nothing is billed. Made-up numbers, names and Order IDs only.

    shop = Shop("bot_corners")
    with shop as c:                       # c: a client that calls the app
        said = shop.say("919000000801", "Hi")
        shop.orders("919000000801")
"""
import asyncio
import json
import os
import secrets
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

LABEL = "Shop Meesho"
ENV = {"AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "", "WA_NUMBERS": "",
       "BOT_REPLY_WAIT_SECONDS": "0", "READ_DEBOUNCE_SECONDS": "9999", "NAME_READ_START_SECONDS": "9999", "ANTHROPIC_API_KEY": "",
       "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "PUBLIC_BASE_URL": "https://api.example.test", "META_APP_SECRET": ""}


class Shop:
    def __init__(self, name: str, internet=None, **env):
        """internet: answers the app's own calls to WhatsApp, Meta, the mail service... (request -> (status, body)); the
        app's real senders run then. Without it the senders are faked."""
        self.schema = f"charm_test_{name}"
        os.environ.update({"DB_SCHEMA": self.schema, **ENV, **env})
        self.passed, self.failed, self.sent, self.n = 0, [], [], 0
        self.turn, self.reason, self.question, self.read = {"action": "silent"}, "none", "", []
        self.refuse = None  # what WhatsApp answers instead of "sent": (status, body)
        asyncio.run(self.sql(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
        from whole_app import server
        self.server = server
        self.real_ai = server.claude_text
        server.claude_text, server.localize_reply, server.ai_ready = self._ai, self._same, lambda: True
        self.internet, self.calls = internet, []
        self.real_client = httpx.AsyncClient
        if internet:
            httpx.AsyncClient = self._client
        else:
            server.wa_post, server.wa_upload = self._wa_post, self._upload

    def _client(self, **kw):
        def answer(request):
            self.calls.append(request)
            got = self.internet(request)
            if isinstance(got, Exception):
                raise got
            status, body = got
            return httpx.Response(status, **({"json": body} if isinstance(body, (dict, list)) else {"content": body}))
        return self.real_client(transport=httpx.MockTransport(answer), **kw)

    async def sql(self, query, *args):
        conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
        try:
            if query.startswith("DROP"):
                return await conn.execute(query)
            await conn.execute(f'SET search_path TO "{self.schema}"')
            return await (conn.fetch(query, *args) if query.startswith("SELECT") else conn.execute(query, *args))
        finally:
            await conn.close()

    async def _wa_post(self, cfg, path, payload):
        self.sent.append(payload)
        status, body = self.refuse or (200, {"messages": [{"id": "wamid." + secrets.token_hex(8)}]})
        return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x.test"))

    async def _ai(self, system, prompt, *_, **__):
        s = self.server
        if system == s.INQUIRY_PROMPT:
            return json.dumps({"reason": self.reason, "question": self.question})
        if system == s.BOT_TURN_SYSTEM:
            if isinstance(self.turn, Exception):
                raise self.turn
            return json.dumps(self.turn)
        if system == s.CHAT_EXTRACT_SYSTEM:
            if isinstance(self.read, Exception):
                raise self.read
            return json.dumps(self.read)
        return "{}"

    async def _upload(self, *_, **__):
        return "media-1"

    async def _same(self, text, language, *_, **__):
        return text

    def __enter__(self):
        from fastapi.testclient import TestClient
        self.client = TestClient(self.server.app).__enter__()
        self.run = self.client.portal.call
        self.server.WA_ALL[:] = [{"logical_id": LABEL, "token": "x", "active": True, "bot_mode": "ask", "staff_inquiries": True}]
        self.cfg = self.server.WA_ALL[0]
        return self.client

    def __exit__(self, *problem):
        try:
            self.client.__exit__(*problem)
        finally:
            httpx.AsyncClient = self.real_client
            asyncio.run(self.sql(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
        if problem[0] is None:
            if self.failed:
                raise AssertionError(f"{len(self.failed)} of {self.passed + len(self.failed)} checks FAILED: " + "; ".join(self.failed))
            print(f"\n{self.passed} checks passed")

    def check(self, cond, label, extra=""):
        """A failed check doesn't stop the others: they are all named at the end."""
        if cond:
            self.passed += 1
            print(f"  ok  {label}")
        else:
            self.failed.append(label)
            print(f"  FAILED: {label} {extra}")

    @contextmanager
    def part(self, title):
        """One part of a test. If it stops half way, the next parts still run."""
        print(title)
        try:
            yield
        except Exception:  # noqa: BLE001
            traceback.print_exc(file=sys.stdout)
            self.failed.append(f"'{title}' stopped half way")

    @contextmanager
    def instead(self, **fakes):
        """Other versions of some of the app's functions or settings, for a moment."""
        real = {k: getattr(self.server, k) for k in fakes}
        for k, v in fakes.items():
            setattr(self.server, k, v)
        try:
            yield
        finally:
            for k, v in real.items():
                setattr(self.server, k, v)

    @contextmanager
    def out_of_stock(self, numbers):
        bot = self.server.SETTINGS.get("bot")
        self.server.SETTINGS["bot"] = {**(bot or self.server.DEFAULT_SETTINGS["bot"]), "charms_out": numbers}
        try:
            yield
        finally:
            self.server.SETTINGS["bot"] = bot

    @contextmanager
    def live_form(self):
        """The number has a published order form."""
        self.server.ORDER_FORMS[LABEL] = {"live_id": "form-1"}
        try:
            yield
        finally:
            self.server.ORDER_FORMS.pop(LABEL, None)

    def owner(self):
        """Set up the owner's account; returns their login."""
        c = self.client
        first = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        return c.post("/api/account/setup", headers={"Authorization": f"Bearer {first}"},
                      json={"name": "Owner", "email": "owner@x.test", "password": "mango-river-42"}).json()["token"]

    def db(self, method, query, *args):
        async def go():
            return await getattr(self.server.db(), method)(query, *args)
        return self.run(go)

    def say(self, phone, text, note="", turn=None, reason="none", question="", read=(), ai=True):
        """The customer writes; returns all the bot said back. `turn` is what the AI makes of the message."""
        s = self.server
        self.turn, self.reason, self.question = turn or {"action": "silent"}, reason, question
        self.read = read if isinstance(read, Exception) else list(read)
        s.ai_ready = lambda: ai
        self.sent.clear()
        self.n += 1
        wid = f"in{self.n}"

        async def go():
            await s.record_message(LABEL, phone, "in", "image" if note else "text", text, wid, "received", "customer")
            if note:
                await s.db().execute("UPDATE wa_messages SET ai_note=$1 WHERE wa_message_id=$2", note, wid)
            await s.handle_bot_message(self.cfg, phone, "\n".join(x for x in (text, note) if x))
        self.run(go)
        return self.said()

    def said(self):
        out = []
        for p in self.sent:
            kind = p.get("type")
            if kind == "text":
                out.append(p["text"]["body"])
            elif kind == "interactive":
                i = p["interactive"]
                cta = (i.get("action") or {}).get("parameters", {}).get("flow_cta", "")
                out.append(f"[{i.get('type')}{' ' + cta if cta else ''}] {(i.get('body') or {}).get('text', '')}")
            else:
                out.append(f"[{kind}] {(p.get(kind) or {}).get('caption', '')}")
        return "\n".join(out)

    def save(self, phone, oid, **more):
        """An order as the bot saves it."""
        return self.run(self.server.insert_order, {"order_id": oid, "source": "whatsapp", "channel": LABEL, "customer_phone": phone, **more})

    def shot(self, phone, oid, **more):
        """An order known from its screenshot only."""
        self.run(self.server.save_extracted_order, LABEL, phone, {"order_id": oid, "source": "screenshot", **more})

    def orders(self, phone):
        rows = self.db("fetch", "SELECT * FROM orders WHERE customer_phone=$1 ORDER BY created_at, id", phone)
        return [dict(r) for r in rows]

    def order(self, phone, oid):
        return next((o for o in self.orders(phone) if o["order_id"] == oid), None)

    def draft(self, phone):
        return self.db("fetchval", "SELECT fields FROM wa_conversations WHERE customer_phone=$1", phone)
