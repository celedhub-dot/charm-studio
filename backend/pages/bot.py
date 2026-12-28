"""The WhatsApp Bot page: trying a screenshot or a message, and what the bot learned."""
import asyncio
import re
import time
from typing import Dict, Optional

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from core import WA_ALL, WA_GRAPH_VERSION, active_numbers, db, log, row_dict
from logins import api
from order_ids import norm_id, shop_today
from ai import BOT_EXTRACT_SYSTEM, _clean_row, claude_text, ocr_text, parse_json_any
from whatsapp import all_verify_tokens, fetch_media, is_group_chat, is_saved_contact, public_base_url, send_wa
from bot.learning import refresh_learned, scan_learning
from bot.screenshots import SCREENSHOT_NOTE, haiku_screenshot, ocr_health, ocr_order, save_extracted_order


class TestSendIn(BaseModel):
    logical_id: str
    to: str
    text: str


@api.post("/screenshots/test")
async def screenshots_test(limit: int = 12, compare: bool = False):
    """Owner only: run the free OCR on recent customer photos, optionally checked against Haiku. Replies to nobody.
    When both readers agree on the order ID, it's saved to that customer (order ID only; nothing is overwritten)."""
    limit = max(1, min(limit, 20))
    status = await ocr_health()
    rows = await db().fetch(
        "SELECT id, number_label, customer_phone, media_id, created_at FROM wa_messages WHERE direction='in' AND kind='image' "
        "AND media_id<>'' AND media_id NOT LIKE 'team:%' AND created_at > now() - interval '29 days' "
        "ORDER BY created_at DESC LIMIT $1", limit)
    sem = asyncio.Semaphore(3)

    async def one(r):
        async with sem:
            out = {"message_id": r["id"], "number": r["number_label"], "phone": r["customer_phone"],
                   "at": r["created_at"].isoformat(), "ocr": None, "ocr_note": "", "haiku": None, "seconds": 0.0}
            cfg = next((c for c in WA_ALL if c["logical_id"] == r["number_label"] and c["token"]), None)
            if not cfg:
                out["ocr_note"] = "number not in Settings"
                return out
            try:
                data, mime = await fetch_media(cfg, r["media_id"])
            except HTTPException as e:
                out["ocr_note"] = f"photo not available: {e.detail}"
                return out
            t = time.time()
            text = await ocr_text(data) if status == "running" else ""
            out["seconds"] = round(time.time() - t, 1)
            found = ocr_order(text)
            out["ocr"] = found
            out["ocr_note"] = ("found the order ID" if found else "read text, but no order ID" if text.strip()
                               else "no text back" if status == "running" else f"OCR {status}")
            out["saved"] = ""
            if compare:
                out["haiku"] = await haiku_screenshot(data, mime)
                oid = (found or {}).get("order_id", "")
                if oid and out["haiku"] and out["haiku"].get("order_id") and norm_id(oid) == norm_id(out["haiku"]["order_id"]):
                    had = await db().fetchval(
                        "SELECT 1 FROM orders WHERE regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$1 AND customer_phone=$2",
                        norm_id(oid), r["customer_phone"])
                    if had:
                        out["saved"] = "already saved"
                    elif is_group_chat(r["customer_phone"]) or await is_saved_contact(r["customer_phone"]):
                        out["saved"] = "not saved (group or saved contact)"
                    else:
                        await save_extracted_order(r["number_label"], r["customer_phone"], {"order_id": oid, "source": "screenshot"})
                        out["saved"] = "saved to customer data"
                    await db().execute("UPDATE wa_messages SET ai_note=$2 WHERE id=$1 AND ai_note=''", r["id"],
                                       f"{SCREENSHOT_NOTE}: Order ID {oid}" + (f" | Product: {found['product']}" if found.get("product") else "")
                                       + " | read by free OCR, checked by Haiku")
            return out

    results = await asyncio.gather(*(one(r) for r in rows))
    return {"ocr_status": status, "photos": len(results), "results": results}


class LearningPatch(BaseModel):
    status: Optional[str] = Field(None, pattern="^(new|approved|ignored|done)$")
    question: Optional[str] = Field(None, max_length=600)
    answer: Optional[str] = Field(None, max_length=1200)


@api.get("/bot-learning")
async def bot_learning_list():
    """Owner only: suggested answers, open questions, order corrections and the approved answers."""
    rows = await db().fetch("SELECT id, kind, question, answer, example, times, status, updated_at FROM bot_learning "
                            "WHERE status IN ('new','approved') ORDER BY times DESC, updated_at DESC LIMIT 500")
    out = {"answers": [], "questions": [], "corrections": [], "approved": []}
    for r in rows:
        item = {**dict(r), "updated_at": r["updated_at"].isoformat()}
        bucket = "approved" if r["status"] == "approved" else {"answer": "answers", "question": "questions", "correction": "corrections"}[r["kind"]]
        out[bucket].append(item)
    return out


@api.patch("/bot-learning/{item_id}")
async def bot_learning_update(item_id: str, patch: LearningPatch):
    """Owner only: approve (an open question needs an answer first), edit, ignore or mark a correction seen."""
    row = await db().fetchrow("SELECT kind, answer FROM bot_learning WHERE id=$1", item_id)
    if not row:
        raise HTTPException(404, "Not found")
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in patch.model_dump().items() if v is not None}
    kind = row["kind"]
    if changes.get("status") == "approved":
        if kind == "correction":
            raise HTTPException(400, "Corrections are only marked as seen.")
        if not (changes.get("answer") or row["answer"]).strip():
            raise HTTPException(400, "Write the answer first.")
        kind = "answer"  # an open question with its answer becomes an approved answer
    cols = {**changes, "kind": kind}
    sets = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    await db().execute(f"UPDATE bot_learning SET {sets}, updated_at = now() WHERE id = $1", item_id, *cols.values())
    await refresh_learned()
    return {"ok": True}


@api.post("/bot-learning/scan")
async def bot_learning_scan(days: int = 7):
    """Owner only: look through the last days' chats now (the app also does it every night)."""
    return await scan_learning(max(1, min(days, 30)))


async def ai_extract_message(text: str) -> Dict[str, str]:
    try:
        raw = await claude_text(BOT_EXTRACT_SYSTEM, f"Today: {shop_today().isoformat()}\n\n{text}", max_tokens=2000, effort="medium")
    except Exception:  # noqa: BLE001
        log.exception("Bot AI extraction failed")
        return {}
    data = parse_json_any(raw)
    if isinstance(data, list):
        data = data[0] if data else {}
    row = _clean_row(data) or {}
    return {k: v for k, v in row.items() if v}


@api.get("/wa/status")
async def wa_status(request: Request):
    async with db().acquire() as conn:
        active = await conn.fetchval("SELECT count(*) FROM wa_conversations")
        wa_orders = await conn.fetchval("SELECT count(*) FROM orders WHERE source = 'whatsapp'")
    return {
        "configured": bool(active_numbers()),
        "verify_token_set": bool(all_verify_tokens()),
        "numbers_count": len(active_numbers()),
        "numbers_saved": len(WA_ALL),
        "callback_url": f"{public_base_url(request)}/api/wa/webhook",
        "active_conversations": active,
        "whatsapp_orders": wa_orders,
        "graph_version": WA_GRAPH_VERSION,
    }


@api.get("/wa/conversations")
async def wa_conversations():
    rows = await db().fetch(
        "SELECT business_number_id, customer_phone, step, fields, started_at, updated_at "
        "FROM wa_conversations ORDER BY updated_at DESC LIMIT 50"
    )
    return [row_dict(r) for r in rows]


@api.post("/wa/test-send")
async def wa_test_send(payload: TestSendIn):
    cfg = next((c for c in active_numbers() if c["logical_id"] == payload.logical_id), None)
    if not cfg:
        raise HTTPException(404, f"'{payload.logical_id}' isn't an active WhatsApp number.")
    to = re.sub(r"[^\d]", "", payload.to)
    if not to or not payload.text.strip():
        raise HTTPException(400, "Recipient and text are required")
    try:
        resp = await send_wa(cfg, to, payload.text, source="staff")
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach WhatsApp API: {e}")
    try:
        meta = resp.json()
    except ValueError:
        meta = {"raw": resp.text}
    if resp.status_code >= 300:
        msg = (meta.get("error") or {}).get("message") if isinstance(meta, dict) else None
        raise HTTPException(502, msg or f"WhatsApp API error {resp.status_code}")
    return {"ok": True, "response": meta}
