"""The order and query forms at Meta: published again when the items, charms or colours change.
What stands on them is in order_form.py and query_form.py."""
import asyncio
import base64
import hashlib
import os
from typing import Any, Dict, List, Optional

import httpx

import order_form
import query_form
from core import BOT_RULE, WA_ALL, db, log, save_setting
from whatsapp import graph_call
from pieces import CHARM_CHART


# Rule (BOT Rule sheet, Master Prompt): the WhatsApp order form. The app keeps one form per WhatsApp Business Account
# in Meta: a draft is made (and remade when the form changes) on its own; it goes live only after staff publish it
# (app_settings "order_form": {"publish": true}). {"off": true} stops sending it. Typed details always still work.
ORDER_FORMS: Dict[str, Dict[str, Any]] = {}  # number label -> {"draft_id", "draft_status", "errors", "live_id", ...}
ORDER_FORM_STATE: Dict[str, Any] = {}
QUERY_FORMS: Dict[str, Dict[str, Any]] = {}  # number label -> the Query form in Meta (same shape)


async def _sync_one_form(cfg: Dict[str, Any], f: Dict[str, Any], text: str, version: str, publish: bool,
                         name: str = order_form.FLOW_NAME, keys: Optional[List[str]] = None) -> Dict[str, Any]:
    f = dict(f)
    keys = list(order_form.ALL_KEYS if keys is None else keys)
    if not f.get("draft_id") or (f.get("draft_version") != version and f.get("draft_status") != "DRAFT"):
        r = await graph_call(cfg, "POST", f"{cfg['waba_id']}/flows",
                             json={"name": f"{name} {version[:6]}", "categories": ["OTHER"]})
        if r.status_code >= 300:
            f["error"] = r.text[:500]
            return f
        f.update(draft_id=r.json().get("id", ""), draft_status="DRAFT", draft_version="", errors=[])
    if f.get("draft_status") == "DRAFT" and f.get("draft_version") != version:
        r = await graph_call(cfg, "POST", f"{f['draft_id']}/assets", data={"name": "flow.json", "asset_type": "FLOW_JSON"},
                             files={"file": ("flow.json", text.encode("utf-8"), "application/json")})
        if r.status_code >= 300:
            f["error"] = r.text[:500]
            return f
        f["errors"] = r.json().get("validation_errors") or []
        f["draft_version"] = version
    r = await graph_call(cfg, "GET", f["draft_id"], params={"fields": "status,validation_errors,preview.invalidate(false)"})
    if r.status_code < 300:
        info = r.json()
        f["draft_status"] = info.get("status") or f.get("draft_status")
        f["errors"] = info.get("validation_errors") or []
        if f["draft_status"] == "PUBLISHED" and f.get("live_id") != f["draft_id"]:  # published in Meta's own pages
            old = f.get("live_id")
            if old:
                await graph_call(cfg, "POST", f"{old}/deprecate")
            f["live_id"] = f["draft_id"]
            f["live_keys"] = keys
        f["preview"] = ((info.get("preview") or {}).get("preview_url")) or f.get("preview", "")
    if publish and f.get("draft_status") == "DRAFT" and not f.get("errors"):
        r = await graph_call(cfg, "POST", f"{f['draft_id']}/publish")
        if r.status_code < 300:
            old = f.get("live_id")
            if old and old != f["draft_id"]:
                await graph_call(cfg, "POST", f"{old}/deprecate")
            f.update(live_id=f["draft_id"], draft_status="PUBLISHED", live_keys=keys)
        else:
            f["error"] = r.text[:500]
            return f
    if f.get("live_id") and f.get("live_id") == f.get("draft_id") and f.get("draft_version") == version:
        f["live_keys"] = keys  # what the live form takes, kept for when a newer draft waits
    f.pop("error", None)
    return f


async def sync_order_forms() -> None:
    state = await db().fetchval("SELECT value FROM app_settings WHERE key='order_form'") or {}
    state = dict(state) if isinstance(state, dict) else {}
    numbers = dict(state.get("numbers") or {})
    text = order_form.flow_text(BOT_RULE["categories"], charm_chart_b64())
    version = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    by_waba: Dict[str, Dict[str, Any]] = {}
    for cfg in WA_ALL:
        if cfg["provider"] != "meta" or not cfg.get("token") or not cfg.get("waba_id") or not cfg.get("active"):
            continue
        if cfg["waba_id"] not in by_waba:  # numbers in one account share its form
            try:
                by_waba[cfg["waba_id"]] = await _sync_one_form(cfg, numbers.get(cfg["logical_id"]) or {}, text, version,
                                                               bool(state.get("publish")))
            except (httpx.HTTPError, ValueError) as exc:
                by_waba[cfg["waba_id"]] = {**(numbers.get(cfg["logical_id"]) or {}), "error": str(exc)[:300]}
        numbers[cfg["logical_id"]] = by_waba[cfg["waba_id"]]
    state["numbers"] = numbers
    if state.get("publish") and numbers and all(n.get("live_id") and n.get("live_id") == n.get("draft_id") for n in numbers.values()):
        state["publish"] = False  # published once: a later draft waits for the next Publish
    await save_setting("order_form", state)
    ORDER_FORM_STATE.clear()
    ORDER_FORM_STATE.update(state)
    ORDER_FORMS.clear()
    ORDER_FORMS.update(numbers)
    await sync_query_forms()


async def sync_query_forms() -> None:
    """Owner (19 Dec 2026): the Query form, kept in Meta like the order form (app_settings "query_form"); it goes
    live only on Publish ({"publish": true})."""
    state = await db().fetchval("SELECT value FROM app_settings WHERE key='query_form'") or {}
    state = dict(state) if isinstance(state, dict) else {}
    numbers = dict(state.get("numbers") or {})
    text = query_form.flow_text()
    version = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    by_waba: Dict[str, Dict[str, Any]] = {}
    for cfg in WA_ALL:
        if cfg["provider"] != "meta" or not cfg.get("token") or not cfg.get("waba_id") or not cfg.get("active"):
            continue
        if cfg["waba_id"] not in by_waba:
            try:
                by_waba[cfg["waba_id"]] = await _sync_one_form(cfg, numbers.get(cfg["logical_id"]) or {}, text, version,
                                                               bool(state.get("publish")), query_form.FLOW_NAME, ["order_id"])
            except (httpx.HTTPError, ValueError) as exc:
                by_waba[cfg["waba_id"]] = {**(numbers.get(cfg["logical_id"]) or {}), "error": str(exc)[:300]}
        numbers[cfg["logical_id"]] = by_waba[cfg["waba_id"]]
    state["numbers"] = numbers
    if state.get("publish") and numbers and all(n.get("live_id") and n.get("live_id") == n.get("draft_id") for n in numbers.values()):
        state["publish"] = False
    await save_setting("query_form", state)
    QUERY_FORMS.clear()
    QUERY_FORMS.update(numbers)


async def sync_order_forms_safe() -> None:
    if os.environ.get("DB_SCHEMA", "").strip() not in ("", "public"):
        return  # test and dev schemas never touch the shop's Meta account
    try:
        await sync_order_forms()
    except Exception:  # noqa: BLE001
        log.exception("Could not sync the WhatsApp order form")


async def order_form_worker() -> None:
    if os.environ.get("DB_SCHEMA", "").strip() not in ("", "public"):
        return  # test and dev schemas never touch the shop's Meta account
    await asyncio.sleep(30)
    while True:
        try:
            await sync_order_forms()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Could not sync the WhatsApp order form")
        await asyncio.sleep(1800)


def order_form_id(cfg: Dict[str, Any]) -> str:
    if ORDER_FORM_STATE.get("off") or not BOT_RULE.get("form_on", True) or cfg.get("provider", "meta") != "meta":
        return ""
    return (ORDER_FORMS.get(cfg.get("logical_id", "")) or {}).get("live_id", "")


def charm_chart_b64() -> str:
    """The charm chart picture for the form (shown above the charm boxes)."""
    try:
        return base64.b64encode(CHARM_CHART.read_bytes()).decode("ascii") if CHARM_CHART.is_file() else ""
    except OSError:
        return ""


# The keys the form before the Colour box (18 Dec 2026) declares: an older published form without saved live_keys
PRE_COLOUR_KEYS = [k for k in order_form.ALL_KEYS if not k.endswith("_colour")]


def form_data(cfg: Dict[str, Any], order_id: str, product_name: str, charm: str) -> Dict[str, str]:
    """The form's starting data: every key the LIVE form declares (Meta's form breaks on its 2nd screen when one is
    missing), with the Order ID and anything typed filled in. A newer draft waiting to be published doesn't change
    what the live form takes."""
    f = ORDER_FORMS.get(cfg.get("logical_id", "")) or {}
    keys = order_form.ALL_KEYS if form_is_current(f) else (f.get("live_keys") or PRE_COLOUR_KEYS)
    full = order_form.prefill(order_id, product_name, charm)
    return {k: full.get(k, "") for k in keys}


def form_is_current(f: Dict[str, Any]) -> bool:
    """The live form is the one this code builds (same version)."""
    text = order_form.flow_text(BOT_RULE["categories"], charm_chart_b64())
    return bool(f.get("live_id") and f.get("live_id") == f.get("draft_id")
                and f.get("draft_version") == hashlib.sha256(text.encode("utf-8")).hexdigest()[:16])


def query_form_id(cfg: Dict[str, Any]) -> str:
    if cfg.get("provider", "meta") != "meta":
        return ""
    return (QUERY_FORMS.get(cfg.get("logical_id", "")) or {}).get("live_id", "")
