"""Message templates of Meta: reading them, filling their blanks and sending them, also for a late reply."""
import re
import time
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field

from core import ORDER_SELECT, SETTINGS, WA_GRAPH_VERSION, db
from whatsapp import D360_BASE, _api_error, send_payload
from chat_store import _thread


TEMPLATE_CACHE: Dict[str, tuple] = {}  # number id -> (fetched_at, templates)

TEMPLATE_TTL = 300
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
OK_BUTTONS = {"QUICK_REPLY", "PHONE_NUMBER", "URL"}


def _placeholders(text: str) -> List[str]:
    seen: List[str] = []
    for m in PLACEHOLDER_RE.finditer(text or ""):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def normalize_template(t: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a Meta/360dialog template to what Custom Label needs, and say whether it can be sent from here."""
    comps = [c for c in (t.get("components") or []) if isinstance(c, dict)]

    def comp(kind: str) -> Dict[str, Any]:
        return next((c for c in comps if str(c.get("type", "")).upper() == kind), {})

    header, body, footer, buttons = comp("HEADER"), comp("BODY"), comp("FOOTER"), comp("BUTTONS")
    header_format = str(header.get("format") or "TEXT").upper() if header else ""
    header_text = str(header.get("text") or "") if header_format == "TEXT" else ""
    problems: List[str] = []
    if header and header_format != "TEXT":
        problems.append(f"it has a {header_format.lower()} header (only text headers can be sent from Custom Label)")
    button_texts: List[str] = []
    for b in buttons.get("buttons") or []:
        btype = str(b.get("type", "")).upper()
        if btype not in OK_BUTTONS:
            problems.append(f"it has a {btype.lower().replace('_', ' ')} button")
        elif btype == "URL" and "{{" in str(b.get("url", "")):
            problems.append("its link button has a variable")
        button_texts.append(str(b.get("text") or ""))
    status = str(t.get("status") or "").upper()
    body_text = str(body.get("text") or "")
    hp, bp = _placeholders(header_text), _placeholders(body_text)
    named = str(t.get("parameter_format") or "").upper() == "NAMED" or any(not p.isdigit() for p in hp + bp)
    if not named:
        hp, bp = sorted(hp, key=int), sorted(bp, key=int)
    if status != "APPROVED":
        problems.insert(0, f"Meta hasn't approved it ({status.lower() or 'unknown status'})")
    return {
        "name": str(t.get("name") or ""),
        "language": str(t.get("language") or ""),
        "status": status,
        "category": str(t.get("category") or "").upper(),
        "header": header_text,
        "body": body_text,
        "footer": str(footer.get("text") or "") if footer else "",
        "buttons": button_texts,
        "header_params": hp,
        "body_params": bp,
        "named": named,
        "sendable": not problems,
        "problem": "; ".join(problems),
    }


async def fetch_templates(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Load the number's templates from its provider (raw, un-normalized)."""
    d360 = cfg.get("provider") == "360dialog"
    if not d360 and not cfg.get("waba_id"):
        raise HTTPException(
            400,
            "To use templates with a Meta number, add its WhatsApp Business Account ID in "
            "Settings → WhatsApp numbers → Edit.",
        )
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            if d360:
                resp = await client.get(
                    f"{D360_BASE}/v1/configs/templates", params={"limit": 250}, headers={"D360-API-KEY": cfg["token"] or ""}
                )
            else:
                resp = await client.get(
                    f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['waba_id']}/message_templates",
                    params={"limit": 250},
                    headers={"Authorization": f"Bearer {cfg['token']}"},
                )
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach WhatsApp to load the templates. Try again.")
    if resp.status_code >= 300:
        raise HTTPException(502, f"WhatsApp didn't return the templates: {_api_error(resp)}")
    try:
        data = resp.json()
    except ValueError:
        data = {}
    items = (data.get("waba_templates") if d360 else data.get("data")) if isinstance(data, dict) else None
    return [t for t in (items or []) if isinstance(t, dict)]


async def number_templates(cfg: Dict[str, Any], refresh: bool = False) -> List[Dict[str, Any]]:
    cached = TEMPLATE_CACHE.get(cfg["id"])
    if cached and not refresh and time.time() - cached[0] < TEMPLATE_TTL:
        return cached[1]
    templates = [normalize_template(t) for t in await fetch_templates(cfg)]
    templates = [t for t in templates if t["name"]]
    templates.sort(key=lambda t: (not t["sendable"], t["name"], t["language"]))
    TEMPLATE_CACHE[cfg["id"]] = (time.time(), templates)
    return templates


def render_template_text(text: str, names: List[str], values: List[str]) -> str:
    lookup = dict(zip(names, values))
    return PLACEHOLDER_RE.sub(lambda m: lookup.get(m.group(1), m.group(0)), text or "")


def clean_param(value: str) -> str:
    # WhatsApp rejects variables with new lines, tabs or runs of spaces
    return " ".join(str(value or "").split())[:1024]


class TemplateSendIn(BaseModel):
    number_label: str
    to: str
    name: str = Field(..., min_length=1, max_length=512)
    language: str = Field(..., min_length=1, max_length=20)
    header_params: List[str] = Field(default_factory=list, max_length=10)
    body_params: List[str] = Field(default_factory=list, max_length=60)
    order_id: Optional[str] = None  # Custom Label order to mark as confirmed


async def deliver_template(cfg: Dict[str, Any], to: str, tpl: Dict[str, Any], header_vals: List[str], body_vals: List[str],
                           source: str = "staff") -> None:
    """Send a filled-in template and record it in the chat. Raises HTTPException(502) if WhatsApp refuses it."""

    def params(names: List[str], values: List[str]) -> List[Dict[str, str]]:
        return [{"type": "text", "text": v, **({"parameter_name": n} if tpl["named"] else {})} for n, v in zip(names, values)]

    components = []
    if header_vals:
        components.append({"type": "header", "parameters": params(tpl["header_params"], header_vals)})
    if body_vals:
        components.append({"type": "body", "parameters": params(tpl["body_params"], body_vals)})
    template: Dict[str, Any] = {"name": tpl["name"], "language": {"code": tpl["language"]}}
    if components:
        template["components"] = components
    text = render_template_text(tpl["body"], tpl["body_params"], body_vals)
    if tpl["header"]:
        text = render_template_text(tpl["header"], tpl["header_params"], header_vals) + "\n\n" + text
    if tpl["footer"]:
        text += "\n\n" + tpl["footer"]
    try:
        resp = await send_payload(
            cfg, to, {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                      "type": "template", "template": template},
            kind="template", text=text, source=source,
        )
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach WhatsApp: {e}")
    if resp.status_code >= 300:
        raise HTTPException(502, f"WhatsApp didn't accept the template: {_api_error(resp)}")


# Values a template blank can be filled with: "{field}" tokens, or fixed text.
TEMPLATE_FIELDS = ("customer_name", "order_id", "product_name", "colour", "charm", "quantity", "notes", "shop_name", "phone", "message")
FIELD_LABELS = {"customer_name": "customer name", "order_id": "order ID", "product_name": "name on product",
                "colour": "colour", "charm": "charm", "quantity": "quantity", "notes": "notes", "shop_name": "shop name", "phone": "phone", "message": "message"}


async def send_late_reply(cfg: Dict[str, Any], to: str, text: str) -> Dict[str, Any]:
    """After the 24-hour window, send a typed reply through the chosen template (the text fills its message blank)."""
    t = SETTINGS.get("templates", {})
    ref = t["late_reply"]
    mapping = t["maps"][f"{ref['name']}|{ref['language']}"]

    def find(templates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return next((x for x in templates if x["name"] == ref["name"] and x["language"] == ref["language"]), None)

    tpl = find(await number_templates(cfg)) or find(await number_templates(cfg, refresh=True))
    if not tpl or not tpl["sendable"]:
        raise HTTPException(409, f"The late-reply template '{ref['name']}' isn't approved on {cfg['label']}. "
                                 "Check it in WhatsApp Manager, or choose another one with Send template.")
    contact = await db().fetchrow("SELECT name FROM wa_contacts WHERE number_label = $1 AND customer_phone = $2", cfg["logical_id"], to)
    order = await db().fetchrow(
        f"SELECT {ORDER_SELECT} FROM orders WHERE customer_phone = $1 ORDER BY created_at DESC LIMIT 1", to
    )
    ctx = {
        "customer_name": (contact["name"] if contact else "") or "there",  # "Hi there," when WhatsApp gave no name
        "order_id": order["order_id"] if order else "",
        "product_name": order["product_name"] if order else "",
        "colour": order["colour"] if order else "",
        "charm": order["charm"] if order else "",
        "quantity": order["quantity"] if order else "",
        "notes": order["notes"] if order else "",
        "shop_name": SETTINGS.get("shop", {}).get("shop_name", ""),
        "phone": f"+{to}",
        "message": text,
    }

    def fill(tokens: List[str], names: List[str]) -> List[str]:
        if len(tokens) != len(names):
            raise HTTPException(409, f"The late-reply template '{tpl['name']}' changed. Open Send template, pick it and save the blanks again.")
        out = []
        for token in tokens:
            m = re.fullmatch(r"\{([a-z_]+)\}", token or "")
            value = ctx.get(m.group(1), "") if m and m.group(1) in TEMPLATE_FIELDS else (token or "")
            value = clean_param(value)
            if not value:
                what = FIELD_LABELS.get(m.group(1), m.group(1)) if m else "a fixed text"
                raise HTTPException(409, f"This customer has no {what} saved, which the late-reply template needs. "
                                         "Add it to their order, or use Send template and type it in.")
            out.append(value)
        return out

    header_vals = fill(mapping.get("header") or [], tpl["header_params"])
    body_vals = fill(mapping.get("body") or [], tpl["body_params"])
    await deliver_template(cfg, to, tpl, header_vals, body_vals)
    return {**await _thread(cfg["logical_id"], to), "sent_as_template": tpl["name"]}
