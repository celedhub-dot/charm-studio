"""What every part of the app stands on: the settings from the environment, the database, the shop's settings and WhatsApp
numbers held in memory (one process), and the typo-tolerant search."""
import asyncio
import json
import logging
import os
import re
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import asyncpg
import pymupdf as fitz
from dotenv import load_dotenv
from fastapi import HTTPException

import bot_rule
import box_names
import catalogue as cat
import employees
from security import SecretBox


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("charm_studio")

DATABASE_URL = os.environ["DATABASE_URL"]
ORDER_FIELDS = ("order_id", "product_name", "colour", "charm", "quantity", "notes")
ORDER_COLUMNS = (
    "id, order_id, product_name, charm, notes, source, channel, created_at, customer_phone, order_date, colour, quantity, "
    "caption, extra_charms, buyer_name"
)
ORDER_SELECT = ORDER_COLUMNS + ", confirmed_at, extra_names, extra_paid, extra_pens"  # confirmed_at is set by sending a template, never inserted
SOURCES = ("manual", "ai", "csv", "whatsapp", "screenshot", "pending")  # screenshot / pending: order ID known (photo / typed), details still to come
PARTIAL_SOURCES = ("screenshot", "pending")

SCHEMA_SQL = (ROOT_DIR / "schema.sql").read_text(encoding="utf-8")

pool: Optional[asyncpg.Pool] = None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def row_dict(row: Optional[asyncpg.Record]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {k: iso(v) for k, v in dict(row).items()}


async def _init_conn(conn: asyncpg.Connection):
    for typ in ("json", "jsonb"):
        await conn.set_type_codec(typ, encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    # Remembered questions are still planned for the words actually searched, so searches keep using their indexes.
    await conn.execute("SET plan_cache_mode = force_custom_plan")


async def _keep_conn(conn: asyncpg.Connection):
    """After each use of a connection. The library rolls back anything unfinished itself; its extra clean-up question
    (locks, cursors, LISTEN: none used here) cost a whole trip to the database, which is in another country."""


def db_remembers(url: str) -> bool:
    """Whether the database can remember prepared questions (one trip each instead of two). Supabase's session pooler
    and a direct connection (port 5432) can; its transaction pooler (6543) can't."""
    return bool(re.search(r":5432(?:/|$)", url)) and "pgbouncer=true" not in url


def db() -> asyncpg.Pool:
    if pool is None:
        raise HTTPException(503, "Database not ready")
    return pool


async def open_database() -> None:
    """At the start: connect, and add the tables and columns that are missing."""
    global pool, TRGM_SCHEMA
    # Optional DB_SCHEMA puts all tables in a separate Postgres schema, e.g. a throwaway
    # "charm_test" schema for local testing against the same database as production.
    schema = os.environ.get("DB_SCHEMA", "").strip()
    if schema and not re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", schema):
        raise RuntimeError("DB_SCHEMA must be lowercase letters, digits or underscores.")
    if schema:
        conn = await asyncpg.connect(DATABASE_URL, statement_cache_size=0)
        await conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        await conn.close()
    # Every trip to the database takes about 0.1 s (it is far from the server), so a question should take one, not three.
    pool = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=2,
        max_size=int(os.environ.get("DB_POOL_SIZE", "5")),
        max_inactive_connection_lifetime=1800,  # opening a new connection takes over a second
        statement_cache_size=200 if db_remembers(DATABASE_URL) else 0,
        init=_init_conn,
        reset=_keep_conn,
        command_timeout=60,
        server_settings={"search_path": schema} if schema else None,
    )
    async with pool.acquire() as conn:
        if schema:
            assert await conn.fetchval("SELECT current_schema()") == schema, "search_path not applied"
        await conn.execute(SCHEMA_SQL)
        # where pg_trgm lives (public on Supabase); typo-tolerant search is off without it
        TRGM_SCHEMA = await conn.fetchval(
            "SELECT n.nspname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE p.proname = 'strict_word_similarity' ORDER BY n.nspname = 'public' DESC LIMIT 1") or ""
        await conn.execute("INSERT INTO employee_access (username, permissions) VALUES ($1,$2) ON CONFLICT DO NOTHING",
                           employees.USERNAME, list(employees.PERMISSIONS))


async def close_database() -> None:
    await pool.close()


# ---------------------------------------------------------------------------
# Configuration from the environment
# ---------------------------------------------------------------------------
WA_GRAPH_VERSION = os.environ.get("WA_GRAPH_VERSION", "v20.0")
WA_VERIFY_TOKEN = os.environ.get("WA_VERIFY_TOKEN", "").strip()
META_APP_SECRET = os.environ.get("META_APP_SECRET", "").strip()


def _env_secret(name: str, min_len: int) -> str:
    """Read a secret env var, ignoring unset, too-short or unedited "<placeholder>" values."""
    value = os.environ.get(name, "")
    return value if len(value) >= min_len and not value.startswith("<") else ""


AUTH_SECRET = _env_secret("AUTH_SECRET", 32)
LEGACY_ADMIN_PASSWORD = _env_secret("ADMIN_PASSWORD", 8)  # only used for the very first login
RESET_PASSWORD = _env_secret("RESET_PASSWORD", 8)  # emergency way back in; remove after use
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
_reset_sender_address = parseaddr(os.environ.get("RESEND_FROM", "").strip() or "onboarding@resend.dev")[1]
RESEND_FROM = f"Custom Label <{_reset_sender_address}>"
FRONTEND_URL = os.environ.get("FRONTEND_URL", "").strip().rstrip("/")
CORS_ORIGINS = [
    o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()
]
# Optional, e.g. https://charm-studio-[a-z0-9]+-you\.vercel\.app to also allow Vercel preview deployments
CORS_ORIGIN_REGEX = os.environ.get("CORS_ORIGIN_REGEX", "").strip() or None

if not AUTH_SECRET:
    log.error("AUTH_SECRET is missing or shorter than 32 characters: login and saved WhatsApp tokens won't work.")

# Encrypts secrets stored in the database (WhatsApp tokens). Derived from AUTH_SECRET.
secret_box = SecretBox(AUTH_SECRET or "auth-secret-not-set", "charm-studio:secrets")


def env_wa_numbers() -> List[Dict[str, str]]:
    """Numbers configured the old way (WA_NUMBERS + WA_<ID>_*). Imported into the database once."""
    found = []
    for logical_id in [x.strip() for x in os.environ.get("WA_NUMBERS", "").split(",") if x.strip()]:
        key = logical_id.upper()
        phone_id = os.environ.get(f"WA_{key}_PHONE_ID", "").strip()
        token = os.environ.get(f"WA_{key}_TOKEN", "").strip()
        if phone_id and token and not phone_id.startswith("<") and not token.startswith("<"):
            found.append(
                {
                    "label": logical_id,
                    "phone_id": phone_id,
                    "token": token,
                    "display": os.environ.get(f"WA_{key}_DISPLAY", "").strip(),
                    "verify": os.environ.get(f"WA_{key}_VERIFY", "").strip(),
                }
            )
    return found


ACCOUNT: Dict[str, Any] = {}
SETTINGS: Dict[str, Dict[str, Any]] = {}
WA_ALL: List[Dict[str, Any]] = []  # every saved number; "token" is None if it can't be decrypted
WA_NUMBERS: Dict[str, Dict[str, Any]] = {}  # phone_id -> config, active Meta numbers with a readable token


def active_numbers() -> List[Dict[str, Any]]:
    """Active numbers of any provider whose token can be read."""
    return [c for c in WA_ALL if c["active"] and c["token"]]


DEFAULT_SETTINGS: Dict[str, Dict[str, Any]] = {
    "ai": {"extract_model": "", "extract_effort": ""},  # WhatsApp Extract default for everyone ("" = server setting)
    "shop": {"shop_name": ""},
    "bot": {
        "knowledge": "",
        "ask_order_id": "Hi! Please send a screenshot of your {platform} order details page. It shows your Order ID and product.",
        # the reply to a message that is only "Hi" / "Hello" ({platform}: the chat's number, Meesho or Flipkart)
        "greeting": "Hi! 😊 Please place your order on {platform} and share your Order ID, the name to print and the charm number (if applicable).",
        "ask_product_name": "What name should we print on the product?",
        "ask_charm": "Which charm would you like?",
        "charms_out": "9, 20",  # charm numbers that are out of stock: the bot asks for another one
        "ask_notes": "Any notes? Reply 'none' to skip.",
        "thank_you": (
            "Thank you! Your order details are saved.\n\n"
            "Order ID: {order_id}\nName: {name}\nCharm: {charm}{extra}\nNotes: {notes}"
        ),
    },
    "labels": {"position": "bottom-right", "font_size": 8, "skip_unmatched": False},
    # the order labels come out in when "Sort labels" is on: by courier, then by the first name's start, then set size
    "label_order": {"enabled": True, "couriers": ["Xpressbees", "Valmo", "Shadowfax", "Delhivery", "Ekart"],
                    "groups": ["az", "numeric", "misc", "blank"],
                    "sizes": {"az": list(range(1, 11)), "numeric": list(range(1, 11)), "misc": list(range(1, 11))}},
    # confirmation: the template behind "Send confirmation"; maps: "name|language" -> what fills each blank
    # late_reply: the template typed replies go out as once the 24-hour window has closed
    "templates": {"confirmation": {"name": "", "language": ""}, "late_reply": {"name": "", "language": ""}, "maps": {}},
}


DEVELOPER: Dict[str, Any] = {}  # the developer's login ({} until the owner adds one)
TWO_STEP: Dict[str, Dict[str, Any]] = {}  # who -> their row in two_step


async def load_account() -> None:
    row = await db().fetchrow("SELECT * FROM account WHERE id = 1")
    ACCOUNT.clear()
    ACCOUNT.update(dict(row))
    row = await db().fetchrow("SELECT * FROM developer_access WHERE id = 1")
    DEVELOPER.clear()
    DEVELOPER.update(dict(row) if row else {})
    rows = await db().fetch("SELECT * FROM two_step")
    TWO_STEP.clear()
    TWO_STEP.update({r["who"]: dict(r) for r in rows})


async def update_developer(**fields: Any) -> None:
    cols = list(fields)  # column names come from our own code, never from requests
    sets = "".join(f"{c} = ${i + 1}, " for i, c in enumerate(cols))
    row = await db().fetchrow(f"UPDATE developer_access SET {sets}version = version + 1 WHERE id = 1 RETURNING *",
                              *[fields[c] for c in cols])
    DEVELOPER.clear()
    DEVELOPER.update(dict(row) if row else {})


async def save_two_step(who: str, **fields: Any) -> None:
    cols = list(fields)
    await db().execute("INSERT INTO two_step (who) VALUES ($1) ON CONFLICT DO NOTHING", who)
    sets = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    row = await db().fetchrow(f"UPDATE two_step SET {sets} WHERE who = $1 RETURNING *", who, *[fields[c] for c in cols])
    TWO_STEP[who] = dict(row)


def two_step_on(who: str) -> bool:
    return bool((TWO_STEP.get(who) or {}).get("confirmed_at"))


async def update_account(**fields: Any) -> None:
    cols = list(fields)  # column names come from our own code, never from requests
    sets = ", ".join(f"{c} = ${i + 1}" for i, c in enumerate(cols))
    row = await db().fetchrow(
        f"UPDATE account SET {sets}, updated_at = now() WHERE id = 1 RETURNING *", *[fields[c] for c in cols]
    )
    ACCOUNT.clear()
    ACCOUNT.update(dict(row))


BOT_RULE: Dict[str, Any] = {}
RULE_CHARMS: Dict[str, int] = {}  # charms included per item type, from the BOT Rule's categories


COLOURS_OUT: Dict[str, List[str]] = {}  # {item name: colours out of stock} (Settings > Charm, Colour & Bot)
PRODUCT_EXTRA: List[Tuple[str, str]] = []  # product names staff added (name, item type)


def know_names() -> None:
    """Items and main categories the team added are understood by their name (a form's "Fridge magnet"): a category
    is the item type of the first item listed in it."""
    cat.KNOWN_NAMES.clear()
    cat.KNOWN_NAMES.update({n.lower(): i for n, i in PRODUCT_EXTRA if i in cat.NEEDS})
    for c in BOT_RULE.get("categories") or []:
        kinds = [k for n in (c.get("items") or "").split(",") for k in cat.items_in(n.strip())]
        if kinds and not cat.items_in(c["title"]):
            cat.KNOWN_NAMES[c["title"].lower()] = kinds[0]


def apply_bot_rule(rule: Dict[str, Any]) -> None:
    """Rule (BOT Rule sheet, Settings > Bot setting): which items take no extra name/charm and how many charms each
    includes; the form and the menu read BOT_RULE directly."""
    BOT_RULE.clear()
    BOT_RULE.update(bot_rule.clean(rule))
    know_names()
    no_extra, included = bot_rule.item_rules(BOT_RULE, cat.items_in)
    cat.NO_EXTRA.clear()
    cat.NO_EXTRA.update(no_extra)
    RULE_CHARMS.clear()
    RULE_CHARMS.update(included)
    box_names.PIECES.clear()
    box_names.PIECES.update(bot_rule.box_sizes(BOT_RULE, cat.items_in))


apply_bot_rule({})


async def load_settings() -> None:
    rows = await db().fetch("SELECT key, value FROM app_settings")
    stored = {r["key"]: r["value"] for r in rows}
    try:
        apply_bot_rule(stored.get("bot_rule") if isinstance(stored.get("bot_rule"), dict) else {})
    except ValueError:
        log.exception("The saved BOT Rule is not valid: using the default")
        apply_bot_rule({})
    COLOURS_OUT.clear()
    if isinstance(stored.get("colours_out"), dict):
        COLOURS_OUT.update(stored["colours_out"])
    SETTINGS.clear()
    for section, defaults in DEFAULT_SETTINGS.items():
        saved = stored.get(section) if isinstance(stored.get(section), dict) else {}
        SETTINGS[section] = {**defaults, **{k: v for k, v in saved.items() if k in defaults}}


async def save_setting(key: str, value: Dict[str, Any]) -> None:
    await db().execute(
        "INSERT INTO app_settings (key, value, updated_at) VALUES ($1, $2, now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        key,
        value,
    )


def _decrypt_or_none(value: str) -> Optional[str]:
    try:
        return secret_box.decrypt(value)
    except ValueError:
        return None


async def load_wa_numbers() -> None:
    rows = await db().fetch("SELECT * FROM wa_numbers ORDER BY created_at")
    WA_ALL.clear()
    WA_NUMBERS.clear()
    for r in rows:
        token = _decrypt_or_none(r["token_enc"])
        verify = (_decrypt_or_none(r["verify_token_enc"]) or "") if r["verify_token_enc"] else ""
        cfg = {
            "id": r["id"],
            "label": r["label"],
            "logical_id": r["label"],  # used as conversation key and order "channel"
            "phone_id": r["phone_id"],
            "display": r["display"],
            "token": token,
            "token_last4": r["token_last4"],
            "verify": verify,
            "active": r["active"],
            "created_at": iso(r["created_at"]),
            "provider": r["provider"] or "meta",
            "bot_mode": r["bot_mode"] or "ask",
            "staff_inquiries": r["staff_inquiries"] if r["staff_inquiries"] is not None else r["phone_id"] == "1428412433696404",
            "webhook_key": r["webhook_key"] or "",
            "waba_id": r["waba_id"] or "",
        }
        WA_ALL.append(cfg)
        if r["active"] and token and cfg["provider"] == "meta":
            WA_NUMBERS[r["phone_id"]] = cfg  # Meta webhooks are routed by phone_number_id
    if any(c["token"] is None for c in WA_ALL):
        log.warning("Some saved WhatsApp tokens can't be decrypted (was AUTH_SECRET changed?). Re-enter them in Settings.")
    BRAND["at"] = BRAND["tried"] = 0.0  # numbers/tokens changed: look for the profile picture again on the next request


async def import_env_wa_numbers() -> None:
    """Copy numbers from the old WA_* env vars into the database, once."""
    if await db().fetchval("SELECT 1 FROM app_settings WHERE key = 'wa_env_imported'"):
        return
    imported = 0
    for n in env_wa_numbers():
        res = await db().execute(
            "INSERT INTO wa_numbers (id, label, display, phone_id, token_enc, token_last4, verify_token_enc) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT DO NOTHING",
            str(uuid.uuid4()),
            n["label"],
            n["display"],
            n["phone_id"],
            secret_box.encrypt(n["token"]),
            n["token"][-4:],
            secret_box.encrypt(n["verify"]) if n["verify"] else "",
        )
        imported += res.endswith(" 1")
    await save_setting("wa_env_imported", {"at": now_utc().isoformat(), "count": imported})
    if imported:
        log.info("Imported %d WhatsApp number(s) from environment variables into Settings.", imported)


chat_platform = ContextVar("chat_platform", default="")  # "Meesho" / "Flipkart" for the number the bot is answering on
chat_catalogue_shop = ContextVar("chat_catalogue_shop", default="")
# Rule (BOT Rule sheet): the number has a live order form, so the chat follows the BOT Rule (start menu for every new
# chat, the Order ID only (no screenshot request or example picture), the form after every Order ID)
chat_rule_mode = ContextVar("chat_rule_mode", default=False)
# lines the customer has had already: the bot doesn't send them again while it answers messages that arrived late (bot/late.py)
said_before = ContextVar("said_before", default=frozenset())


def platform_of(label: str) -> str:
    """'Meestuffs Meesho' -> 'Meesho', 'Meestuffs Flipkart' -> 'Flipkart'; other numbers mention both."""
    low = (label or "").lower()
    if "meesho" in low and "flipkart" not in low:
        return "Meesho"
    if "flipkart" in low and "meesho" not in low:
        return "Flipkart"
    return ""


_BOTH_PLATFORMS = re.compile(r"\b(?:Meesho\s*(?:or|/|and|&)\s*Flipkart|Flipkart\s*(?:or|/|and|&)\s*Meesho)\b", re.I)


def platform_line() -> str:
    p = chat_platform.get()
    return (f"This chat is on the shop's {p} number: mention only {p} (its app, order page, Order ID), never "
            "another marketplace.\n") if p else ""


def one_platform(text: str) -> str:
    """On the Meesho number only Meesho is mentioned, on the Flipkart number only Flipkart."""
    p = chat_platform.get()
    return _BOTH_PLATFORMS.sub(p, text) if p and text else text


BRAND: Dict[str, Any] = {"data": None, "mime": "", "at": 0.0, "tried": 0.0, "loaded": False}


def _like(text: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


FUZZY_MIN = 0.4  # strict word similarity (pg_trgm) for a name with a typo: "abhisek" finds "Abhishek", "anurg" finds "Anurag"


TRGM_SCHEMA = ""  # set at startup


def fuzzy_text(q: Optional[str]) -> List[str]:
    """The words of a search to match with typos allowed (3+ letters each, 4+ letters in all); [] for IDs, phones
    and other mostly-digit searches, which stay exact. Every word must match: "ravi test" doesn't find "Priya Test"."""
    if not TRGM_SCHEMA:
        return []
    text = " ".join((q or "").split()).lower()[:60]
    letters = sum(ch.isalpha() for ch in text)
    if letters < 4 or letters < 2 * sum(ch.isdigit() for ch in text):
        return []
    return [w for w in re.findall(r"[^\W\d_]{3,}", text)][:5]


def fuzzy_score(ref: str, cols: List[str]) -> str:
    """SQL for how close the search words ($ref, a text[]) are to these columns (0..1): the weakest word's best column."""
    fn = f'"{TRGM_SCHEMA}".strict_word_similarity'
    best = "GREATEST(" + ", ".join(f"{fn}(w, lower(coalesce({c}, '')))" for c in cols) + ")"
    return f"(SELECT coalesce(min({best}), 0) FROM unnest({ref}::text[]) AS w)"


# Rule (Master Prompt + shop): what extras cost. The team shares the payment details and adds the extra after staff
# confirm the payment.
EXTRA_NAME_PRICE, EXTRA_CHARM_PRICE, EXTRA_PEN_PRICE = 20, 20, 40


def one_line(value: Any) -> str:
    return " ".join(str(value or "").split())


async def breathe() -> None:
    """Between the pages of a PDF: time to answer the app, WhatsApp and health checks (one turn isn't enough for a request).
    Also drops what the PDF library keeps of the pages and photos already done: 200 MB for a day's labels, on a 512 MB server."""
    fitz.TOOLS.store_shrink(100)
    await asyncio.sleep(0.01)


LABEL_GROUPS = ("az", "numeric", "misc", "blank")
