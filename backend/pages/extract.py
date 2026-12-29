"""WhatsApp Extract: orders read by AI from a pasted chat or an uploaded file."""
import asyncio
from typing import Dict, List, Optional

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from core import log
from logins import api, employee_permissions
from order_ids import shop_today
from ai import (
    AI_PROVIDER, EFFORTS, EXTRACT_CHOICES, EXTRACT_MODEL, EXTRACT_SYSTEM, ai_ready, chunk_text, claude_text,
    dedupe_orders, extract_default, extract_settings, parse_orders,
)


class ExtractIn(BaseModel):
    text: str
    model: Optional[str] = None  # "" / None = the server's ANTHROPIC_EXTRACT_MODEL
    effort: Optional[str] = None  # "" / None = default for the chosen model


@api.get("/extract/options")
async def extract_options():
    models = [] if AI_PROVIDER == "ollama" else [{"id": k, **v} for k, v in EXTRACT_CHOICES.items()]
    if AI_PROVIDER != "ollama" and EXTRACT_MODEL not in EXTRACT_CHOICES:
        models.append({"id": EXTRACT_MODEL, "label": EXTRACT_MODEL, "hint": "Set on the server."})
    return {
        "provider": AI_PROVIDER,
        "ready": ai_ready(),
        "default": dict(zip(("model", "effort"), (lambda d: (d[0], d[1] or ""))(extract_default()))),
        "can_set_default": employee_permissions.get() is None,  # only the owner sets the team default
        "models": models,
        "efforts": list(EFFORTS),
    }


@api.post("/extract")
async def extract(payload: ExtractIn):
    if not payload.text.strip():
        raise HTTPException(400, "Text is empty")
    model, effort = extract_settings(payload.model, payload.effort)
    try:
        raw = await claude_text(EXTRACT_SYSTEM, f"Today: {shop_today().isoformat()}\n\n{payload.text}", model=model, effort=effort)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("Extraction failed")
        raise HTTPException(502, f"AI extraction failed: {e}")
    return {"orders": parse_orders(raw), "model": model, "effort": effort or ""}


@api.post("/extract/bulk-file")
async def extract_bulk_file(file: UploadFile = File(...), model: str = Form(""), effort: str = Form("")):
    model, effort = extract_settings(model, effort)
    content = (await file.read()).decode("utf-8", errors="ignore")
    chunks = chunk_text(content)
    if not chunks:
        raise HTTPException(400, "File is empty")
    sem = asyncio.Semaphore(3)

    async def run(chunk: str) -> List[Dict[str, str]]:
        async with sem:
            return parse_orders(await claude_text(EXTRACT_SYSTEM, f"Today: {shop_today().isoformat()}\n\n{chunk}", model=model, effort=effort))

    try:
        results = await asyncio.gather(*(run(c) for c in chunks))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("Bulk extraction failed")
        raise HTTPException(502, f"AI extraction failed: {e}")
    all_rows = [r for res in results for r in res]
    orders, dupes = dedupe_orders(all_rows)
    return {"orders": orders, "chunks_processed": len(chunks), "duplicates_removed": dupes, "model": model, "effort": effort or ""}
