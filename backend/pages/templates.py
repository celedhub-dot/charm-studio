"""Message templates in Chats: the only way to message a customer outside the 24-hour window."""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core import ORDER_SELECT, SETTINGS, db, row_dict
from logins import api
from chat_store import _thread, clean_recipient, sending_number
from templates import TemplateSendIn, clean_param, deliver_template, number_templates


@api.get("/inbox/templates")
async def inbox_templates(number: str, refresh: bool = False):
    cfg = sending_number(number)
    return {"templates": await number_templates(cfg, refresh), "settings": SETTINGS.get("templates", {})}


@api.post("/inbox/send-template")
async def inbox_send_template(payload: TemplateSendIn):
    cfg = sending_number(payload.number_label)
    to = clean_recipient(payload.to)

    def find(templates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return next((t for t in templates if t["name"] == payload.name and t["language"] == payload.language), None)

    tpl = find(await number_templates(cfg)) or find(await number_templates(cfg, refresh=True))
    if not tpl:
        raise HTTPException(404, f"Template '{payload.name}' ({payload.language}) wasn't found on {cfg['label']}.")
    if not tpl["sendable"]:
        raise HTTPException(400, f"'{tpl['name']}' can't be sent from Custom Label: {tpl['problem']}.")
    header_vals = [clean_param(v) for v in payload.header_params]
    body_vals = [clean_param(v) for v in payload.body_params]
    if len(header_vals) != len(tpl["header_params"]) or len(body_vals) != len(tpl["body_params"]):
        raise HTTPException(400, "The template changed. Reload it and fill in the blanks again.")
    missing = [n for n, v in zip(tpl["header_params"] + tpl["body_params"], header_vals + body_vals) if not v]
    if missing:
        raise HTTPException(400, "Fill in every blank: " + ", ".join("{{%s}}" % n for n in missing))

    await deliver_template(cfg, to, tpl, header_vals, body_vals)
    order = None
    if payload.order_id:
        row = await db().fetchrow(f"UPDATE orders SET confirmed_at = now() WHERE id = $1 RETURNING {ORDER_SELECT}", payload.order_id)
        order = row_dict(row)
    return {**await _thread(cfg["logical_id"], to), "order": order}
