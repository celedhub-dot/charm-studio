"""Settings: the shop and its picture, the bot's wording and rule, the order form, AI, label and template choices, and the system status."""
import asyncio
import base64
import hashlib
import re
import time
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import Body, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import bot_rule
import charms
import watch
from core import (
    ACCOUNT, BOT_RULE, BRAND, DEFAULT_SETTINGS, FRONTEND_URL, LABEL_GROUPS, RESEND_API_KEY, RESEND_FROM,
    RESET_PASSWORD, SETTINGS, WA_ALL, WA_GRAPH_VERSION, active_numbers, apply_bot_rule, db, load_settings, log,
    save_setting,
)
from logins import api, employee_permissions, permitted, public
from ai import AI_MODEL, AI_PROVIDER, EFFORTS, EXTRACT_CHOICES, ai_ready, extract_default
from whatsapp import D360_BASE, _api_error, all_verify_tokens, public_base_url
from form_sync import ORDER_FORM_STATE, sync_order_forms_safe


# ---------------------------------------------------------------------------
# Brand: the WhatsApp Business profile picture set in Meta, used as the app's logo and favicon
# ---------------------------------------------------------------------------
BRAND_REFRESH_S = 6 * 3600  # check Meta for a new picture this often
BRAND_RETRY_S = 10 * 60  # after a failed check, wait this long before trying again

_brand_lock = asyncio.Lock()


async def fetch_profile_picture() -> Optional[tuple]:
    """(bytes, mime) of the profile picture of the first number that has one, or None."""
    for cfg in sorted(active_numbers(), key=lambda c: c.get("provider") != "meta"):
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                if cfg.get("provider") == "360dialog":
                    info = await client.get(f"{D360_BASE}/whatsapp_business_profile",
                                            params={"fields": "profile_picture_url"}, headers={"D360-API-KEY": cfg["token"]})
                else:
                    info = await client.get(
                        f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['phone_id']}/whatsapp_business_profile",
                        params={"fields": "profile_picture_url"}, headers={"Authorization": f"Bearer {cfg['token']}"},
                    )
                if info.status_code >= 300:
                    log.warning("Profile picture lookup failed for %s: %s", cfg["label"], _api_error(info))
                    continue
                body = info.json()
                rows = body.get("data") if isinstance(body, dict) else None
                url = ((rows or [{}])[0] if isinstance(rows, list) else body).get("profile_picture_url") or ""
                if not url:
                    continue
                img = await client.get(url)
                mime = img.headers.get("content-type", "").split(";")[0].strip()
                if img.status_code < 300 and mime.startswith("image/") and 0 < len(img.content) <= 5 * 1024 * 1024:
                    return img.content, mime
        except (httpx.HTTPError, ValueError, AttributeError):
            log.warning("Profile picture lookup failed for %s", cfg.get("label"), exc_info=True)
    return None


async def current_brand() -> Dict[str, Any]:
    """The cached picture, refreshed from Meta every few hours; kept in the database for restarts."""
    async with _brand_lock:
        if not BRAND["loaded"]:
            BRAND["loaded"] = True
            saved = await db().fetchval("SELECT value FROM app_settings WHERE key = 'brand_logo'")
            if isinstance(saved, dict) and saved.get("b64"):
                BRAND.update(data=base64.b64decode(saved["b64"]), mime=saved.get("mime") or "image/jpeg", at=float(saved.get("at") or 0))
        now = time.time()
        if now - BRAND["at"] > BRAND_REFRESH_S and now - BRAND["tried"] > BRAND_RETRY_S:
            BRAND["tried"] = now
            got = await fetch_profile_picture()
            if got:
                data, mime = got
                if data != BRAND["data"]:
                    BRAND.update(data=data, mime=mime, at=now)
                    await save_setting("brand_logo", {"b64": base64.b64encode(data).decode(), "mime": mime, "at": now})
                else:
                    BRAND["at"] = now  # unchanged: keep the same version so browsers keep their copy
    return BRAND


@public.get("/brand")
async def brand_info():
    """Whether there's a logo, and a version for cache-busting (changes when the picture changes)."""
    b = await current_brand()
    has = bool(b["data"])
    return {"has_logo": has, "version": hashlib.sha1(b["data"]).hexdigest()[:12] if has else ""}


@public.get("/brand/logo")
async def brand_logo():
    b = await current_brand()
    if not b["data"]:
        raise HTTPException(404, "No WhatsApp profile picture found.")
    return Response(content=b["data"], media_type=b["mime"], headers={"Cache-Control": "public, max-age=86400"})


@api.post("/brand/refresh")
async def brand_refresh():
    """Check Meta for the profile picture now (e.g. right after changing it)."""
    BRAND["at"] = BRAND["tried"] = 0.0
    return await brand_info()


class ShopSettingsIn(BaseModel):
    shop_name: str = Field("", max_length=60)


class BotSettingsIn(BaseModel):
    ask_order_id: str = Field(..., min_length=1, max_length=1000)
    ask_product_name: str = Field(..., min_length=1, max_length=1000)
    ask_charm: str = Field(..., min_length=1, max_length=1000)
    ask_notes: str = Field(..., min_length=1, max_length=1000)
    thank_you: str = Field(..., min_length=1, max_length=1500)
    knowledge: str = Field("", max_length=3000)  # shop facts the bot may use to answer questions
    charms_out: Optional[str] = Field(None, max_length=200)  # None: an older page that doesn't know this setting, keep it
    greeting: Optional[str] = Field(None, max_length=1000)  # None: an older page, keep it; "" = the default wording


class LabelSettingsIn(BaseModel):
    position: Literal["bottom-right", "bottom-left", "top-right", "top-left"] = "bottom-right"
    font_size: float = Field(8, ge=5, le=14)
    skip_unmatched: bool = False


def order_form_status() -> Dict[str, Any]:
    """The form in Meta for each number: draft / live, Meta's check results, the preview link."""
    out = []
    for label, f in (ORDER_FORM_STATE.get("numbers") or {}).items():
        out.append({"number": label, "status": f.get("draft_status") or "", "live": bool(f.get("live_id")),
                    "errors": [e.get("message") if isinstance(e, dict) else str(e) for e in (f.get("errors") or [])][:10]
                    if isinstance(f.get("errors"), list) else [str(f.get("errors"))],
                    "problem": (f.get("error") or "")[:300], "preview": f.get("preview") or ""})
    return {"numbers": out, "publish": bool(ORDER_FORM_STATE.get("publish")), "off": bool(ORDER_FORM_STATE.get("off"))}


@api.get("/settings/bot-rule")
async def get_bot_rule():
    """Settings > Bot setting: the BOT Rule (part of the Master Prompt), its defaults and the order form's state."""
    return {"rule": BOT_RULE, "defaults": bot_rule.DEFAULT, "extras": bot_rule.EXTRAS, "follow": bot_rule.FOLLOW_CHOICES, "form": order_form_status()}


@api.put("/settings/bot-rule")
async def save_bot_rule(payload: Dict[str, Any] = Body(...)):
    try:
        rule = bot_rule.clean(payload.get("rule") if isinstance(payload.get("rule"), dict) else payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    await save_setting("bot_rule", rule)
    apply_bot_rule(rule)
    asyncio.create_task(sync_order_forms_safe())  # a changed list of categories makes a new draft form in Meta
    return {"rule": BOT_RULE, "defaults": bot_rule.DEFAULT, "extras": bot_rule.EXTRAS, "follow": bot_rule.FOLLOW_CHOICES, "form": order_form_status()}


@api.get("/settings/gift-qr")
async def get_gift_qr():
    """Settings > Bot setting: the payment QR the bot sends for gift wrap (Rs 40)."""
    qr = await db().fetchval("SELECT value FROM app_settings WHERE key='gift_qr'") or {}
    if not isinstance(qr, dict) or not qr.get("data"):
        raise HTTPException(404, "No QR code uploaded yet.")
    return Response(base64.b64decode(qr["data"]), media_type=qr.get("mime") or "image/jpeg")


@api.post("/settings/gift-qr")
async def upload_gift_qr(file: UploadFile = File(...)):
    data = await file.read()
    mime = file.content_type if file.content_type in ("image/jpeg", "image/png") else ""
    if not mime or not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "Please upload a JPG or PNG picture under 5 MB.")
    await save_setting("gift_qr", {"data": base64.b64encode(data).decode("ascii"), "mime": mime})
    return {"ok": True}


@api.delete("/settings/gift-qr")
async def delete_gift_qr():
    await db().execute("DELETE FROM app_settings WHERE key='gift_qr'")
    return {"ok": True}


@api.post("/settings/order-form/publish")
async def publish_order_form():
    """Owner or permitted staff: publish the draft form so the bot starts sending it (Meta: published forms can't be
    edited; a later change makes a new draft that is published the same way)."""
    state = dict(ORDER_FORM_STATE)
    state["publish"], state["off"] = True, False
    await save_setting("order_form", state)
    q_state = await db().fetchval("SELECT value FROM app_settings WHERE key='query_form'") or {}
    await save_setting("query_form", {**(q_state if isinstance(q_state, dict) else {}), "publish": True})  # the Query form too
    ORDER_FORM_STATE.update(state)
    await sync_order_forms_safe()
    state = dict(ORDER_FORM_STATE)
    state["publish"] = False  # publish once: a later draft waits for the next click
    await save_setting("order_form", state)
    ORDER_FORM_STATE.update(state)
    form = order_form_status()
    if not form["numbers"] or not all(n["live"] and n["status"] == "PUBLISHED" for n in form["numbers"]):
        why = next((n["problem"] or "; ".join(n["errors"]) for n in form["numbers"] if n["problem"] or n["errors"]), "")
        log.warning("Order form publish did not go live: %s", form)
        raise HTTPException(502, f"Meta didn't make the form live{': ' + why if why else ''}. Please try again in a minute.")
    return {"form": form}


@api.get("/settings")
async def get_settings():
    return visible_settings()


# What a staff login gets of the settings, and the page of Settings it needs ("": every login)
STAFF_SETTINGS = {"shop": "", "labels": "", "label_order": "", "bot": "set-shop", "templates": "set-templates"}


def visible_settings() -> Dict[str, Any]:
    """The settings this login works with, and the charm chart's numbers and names for the out-of-stock picker. Staff get
    the part of a page once the owner switches it on: without it the page is empty and can't save."""
    chart = [{"id": n, "name": c[0]} for n, c in sorted(charms.CHARMS.items())]
    if employee_permissions.get() is None:
        return {**SETTINGS, "defaults": DEFAULT_SETTINGS, "charm_chart": chart}
    seen = {key: SETTINGS.get(key, {}) for key, page in STAFF_SETTINGS.items() if not page or permitted(f"show:{page}")}
    return {**seen, "defaults": {"bot": DEFAULT_SETTINGS["bot"]}, "charm_chart": chart} if "bot" in seen else seen


async def _save_section(section: str, value: Dict[str, Any]):
    await save_setting(section, value)
    await load_settings()
    return visible_settings()


@api.put("/settings/shop")
async def save_shop_settings(payload: ShopSettingsIn):
    return await _save_section("shop", {"shop_name": " ".join(payload.shop_name.split())})


@api.put("/settings/bot")
async def save_bot_settings(payload: BotSettingsIn):
    value = {k: v.strip() for k, v in payload.model_dump().items() if v is not None}
    if "charms_out" in value:
        nums = [int(x) for x in re.findall(r"\d+", value["charms_out"])]
        wrong = [n for n in nums if n not in charms.CHARMS]
        if wrong:
            raise HTTPException(400, f"Charm {wrong[0]} isn't on the chart (1 to {len(charms.CHARMS)}).")
        value["charms_out"] = ", ".join(str(n) for n in sorted(set(nums)))
    else:
        value["charms_out"] = (SETTINGS.get("bot") or {}).get("charms_out", "")
    if "greeting" not in value:
        value["greeting"] = (SETTINGS.get("bot") or {}).get("greeting", "")
    return await _save_section("bot", value)


class AiSettingsIn(BaseModel):
    extract_model: str = Field("", max_length=64)
    extract_effort: str = Field("", max_length=16)


@api.put("/settings/ai")
async def save_ai_settings(payload: AiSettingsIn):
    """Owner only: the WhatsApp Extract model and effort everyone gets by default."""
    model, effort = payload.extract_model.strip(), payload.extract_effort.strip().lower()
    if model and model not in EXTRACT_CHOICES:
        raise HTTPException(400, f"Unknown model '{model}'. Choose one of: {', '.join(EXTRACT_CHOICES)}.")
    if effort and effort not in EFFORTS:
        raise HTTPException(400, f"Effort must be one of: {', '.join(EFFORTS)}.")
    return await _save_section("ai", {"extract_model": model, "extract_effort": effort})


@api.put("/settings/labels")
async def save_label_settings(payload: LabelSettingsIn):
    return await _save_section("labels", payload.model_dump())


class LabelOrderIn(BaseModel):
    enabled: bool = True
    couriers: List[str] = Field(default_factory=list, max_length=20)
    groups: List[Literal["az", "numeric", "misc", "blank"]] = Field(default_factory=lambda: list(LABEL_GROUPS))
    sizes: Dict[str, List[int]] = Field(default_factory=dict)


@api.put("/settings/label-order")
async def save_label_order(payload: LabelOrderIn):
    couriers = [" ".join(c.split())[:40] for c in payload.couriers if c.strip()] or DEFAULT_SETTINGS["label_order"]["couriers"]
    groups = list(dict.fromkeys(payload.groups)) + [g for g in LABEL_GROUPS if g not in payload.groups]
    sizes = {}
    for g in ("az", "numeric", "misc"):
        given = [n for n in payload.sizes.get(g, []) if 1 <= n <= 10]
        sizes[g] = list(dict.fromkeys(given)) + [n for n in range(1, 11) if n not in given]
    return await _save_section("label_order", {"enabled": payload.enabled, "couriers": couriers, "groups": groups, "sizes": sizes})


class TemplateRef(BaseModel):
    name: str = Field("", max_length=512)
    language: str = Field("", max_length=20)


class TemplateMap(BaseModel):
    header: List[str] = Field(default_factory=list, max_length=10)
    body: List[str] = Field(default_factory=list, max_length=60)


class TemplateSettingsIn(BaseModel):
    confirmation: TemplateRef = Field(default_factory=TemplateRef)
    late_reply: TemplateRef = Field(default_factory=TemplateRef)
    maps: Dict[str, TemplateMap] = Field(default_factory=dict, max_length=100)


@api.put("/settings/templates")
async def save_template_settings(payload: TemplateSettingsIn):
    value = payload.model_dump()
    for m in value["maps"].values():
        m["header"] = [str(x)[:300] for x in m["header"]]
        m["body"] = [str(x)[:300] for x in m["body"]]
    return await _save_section("templates", value)


@api.get("/system/status")
async def system_status(request: Request):
    return {
        "backup": await db().fetchval("SELECT value FROM app_settings WHERE key='last_backup'"),
        "speed": watch.speed(),
        "ai": {"provider": AI_PROVIDER, "model": AI_MODEL or "", "extract_model": extract_default()[0] or "", "extract_effort": extract_default()[1] or "", "ready": ai_ready()},
        "email_reset": {
            "configured": bool(RESEND_API_KEY),
            "sender": RESEND_FROM,
            "frontend_url_set": bool(FRONTEND_URL),
            "account_email": ACCOUNT.get("email", ""),
        },
        "reset_override_active": bool(RESET_PASSWORD),
        "whatsapp": {
            "verify_token_set": bool(all_verify_tokens()),
            "callback_url": f"{public_base_url(request)}/api/wa/webhook",
            "saved": len(WA_ALL),
            "active": len(active_numbers()),
            "unreadable_tokens": sum(1 for c in WA_ALL if c["token"] is None),
        },
    }
