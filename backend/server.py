"""Custom Label backend.

FastAPI + asyncpg (Supabase Postgres) + PyMuPDF + Anthropic SDK.
All routes are mounted under /api.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

import watch
from less_data import LessData
from core import (
    AUTH_SECRET, CORS_ORIGINS, CORS_ORIGIN_REGEX, RESET_PASSWORD, WA_ALL, active_numbers, close_database, db,
    import_env_wa_numbers, load_account, load_settings, load_wa_numbers, log, open_database,
)
from logins import api, needs_setup, public, session
from products import load_catalogue
from form_sync import order_form_worker
from business_os import label_sync_worker
from label_record import share_worker
from os_exchange import exchange_worker
from bot.learning import learning_worker, refresh_learned
from bot.screenshots import name_worker
from bot.incoming import read_worker, webhook_worker
from pages.orders import clean_saved_order_ids
import pages.account  # noqa: F401  (its actions)
import pages.two_step  # noqa: F401  (its actions)
import pages.staff_logins  # noqa: F401  (its actions)
import pages.password_reset  # noqa: F401  (its actions)
import pages.prices  # noqa: F401  (its actions)
import pages.products  # noqa: F401  (its actions)
import pages.settings  # noqa: F401  (its actions)
import pages.customers  # noqa: F401  (its actions)
import pages.extract  # noqa: F401  (its actions)
import pages.label_record  # noqa: F401  (its actions)
import pages.packets  # noqa: F401  (its actions)
import pages.scan  # noqa: F401  (its actions)
import pages.labels  # noqa: F401  (its actions)
import pages.numbers  # noqa: F401  (its actions)
import pages.templates  # noqa: F401  (its actions)
import pages.media  # noqa: F401  (its actions)
import pages.team  # noqa: F401  (its actions)
import pages.chats  # noqa: F401  (its actions)
import pages.inquiries  # noqa: F401  (its actions)
import pages.customer_data  # noqa: F401  (its actions)
import pages.saved_contacts  # noqa: F401  (its actions)
import pages.chat_export  # noqa: F401  (its actions)
import pages.bot  # noqa: F401  (its actions)
import pages.webhook  # noqa: F401  (its actions)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await open_database()
    await load_account()
    await load_settings()
    await load_catalogue()
    await clean_saved_order_ids()
    if AUTH_SECRET:
        await import_env_wa_numbers()
    await load_wa_numbers()
    log.info(
        "Custom Label ready. Account set up: %s. WhatsApp numbers: %d saved, %d active.",
        not needs_setup(),
        len(WA_ALL),
        len(active_numbers()),
    )
    if RESET_PASSWORD:
        log.warning("RESET_PASSWORD is set. Log in with it, choose a new password, then remove it from the environment.")
    pending = await db().fetchval("SELECT count(*) FROM wa_contacts WHERE read_due_at IS NOT NULL")
    if pending:
        log.info("Catching up on %d chat read(s) that were waiting before the restart.", pending)
    await refresh_learned()
    workers = [asyncio.create_task(read_worker()), asyncio.create_task(name_worker()), asyncio.create_task(learning_worker()),
               asyncio.create_task(order_form_worker()), asyncio.create_task(webhook_worker()), asyncio.create_task(label_sync_worker()),
               asyncio.create_task(share_worker()), asyncio.create_task(exchange_worker())]
    yield
    for worker in workers:
        worker.cancel()
    await asyncio.gather(*workers, return_exceptions=True)
    await close_database()


app = FastAPI(title="Custom Label API", lifespan=lifespan)


@public.get("/")
async def root():
    return {"app": "Custom Label", "ok": True}


@public.get("/health")
async def health():
    await db().fetchval("SELECT 1")
    running = os.environ.get("RENDER_GIT_COMMIT") or os.environ.get("RAILWAY_GIT_COMMIT_SHA") or ""
    return {"ok": True, "version": running[:12]}  # which update is running


app.include_router(public)
app.include_router(session)
app.include_router(api)


class CrashAnswer:
    """A crash still gets an answer that passes through the CORS layer; without it the browser only says "Network Error"."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        started = False

        async def sending(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)
        try:
            await self.app(scope, receive, sending)
        except Exception:
            if scope["type"] != "http" or started:
                raise
            logging.getLogger("uvicorn.error").exception("Request failed: %s %s", scope["method"], scope["path"])
            await JSONResponse({"detail": "Something went wrong on the server. Try again."}, 500)(scope, receive, send)


app.add_middleware(watch.Watch)
app.add_middleware(CrashAnswer)
app.add_middleware(LessData)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Matched-Pages", "X-Not-Found-Pages", "X-Order-Dates-Saved", "X-Detail-Asks", "Content-Disposition", "X-Rows", "X-Total"],
    max_age=7200,  # the browser asks "may I?" again only every 2 hours (each ask is one more trip)
)
