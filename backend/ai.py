"""AI: the one way to ask Claude (or Ollama) something, reading its answers, and OCR of a picture.

AI_PROVIDER=anthropic (default): Claude via the Anthropic API.
AI_PROVIDER=ollama: Ollama's Anthropic-compatible /v1/messages endpoint, either
  Ollama Cloud (OLLAMA_BASE_URL=https://ollama.com, needs OLLAMA_API_KEY) or a
  local/self-hosted server (e.g. http://localhost:11434, no key needed).
Both go through the Anthropic SDK; only the base URL, auth and model change."""
import json
import os
import re
from typing import Any, Dict, List, Optional

import httpx
from anthropic import AsyncAnthropic
from fastapi import HTTPException

from core import ORDER_FIELDS, SETTINGS
from order_ids import norm_id, parse_order_date


AI_PROVIDER = os.environ.get("AI_PROVIDER", "anthropic").strip().lower() or "anthropic"
if AI_PROVIDER not in ("anthropic", "ollama"):
    raise RuntimeError(f"AI_PROVIDER must be 'anthropic' or 'ollama', got '{AI_PROVIDER}'")

ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "").strip() or "claude-haiku-5-5"  # the WhatsApp bots
# WhatsApp Extract (bulk chats, corrections, several orders per chat) is worth a stronger model; the bots
# read short chats all day, where the cheaper ANTHROPIC_MODEL (e.g. claude-haiku-5-5) is enough.
ANTHROPIC_EXTRACT_MODEL = os.environ.get("ANTHROPIC_EXTRACT_MODEL", "").strip() or "claude-haiku-5-5"
OLLAMA_BASE_URL = (os.environ.get("OLLAMA_BASE_URL", "").strip() or "https://ollama.com").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "").strip()
AI_MODEL = OLLAMA_MODEL if AI_PROVIDER == "ollama" else ANTHROPIC_MODEL
EXTRACT_MODEL = OLLAMA_MODEL if AI_PROVIDER == "ollama" else ANTHROPIC_EXTRACT_MODEL
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Optional thinking effort for WhatsApp Extract (e.g. "high" makes a cheap Haiku think harder); blank = model default.
EXTRACT_EFFORT = os.environ.get("ANTHROPIC_EXTRACT_EFFORT", "").strip().lower() or "medium"
if EXTRACT_EFFORT and EXTRACT_EFFORT not in EFFORTS:
    raise RuntimeError(f"ANTHROPIC_EXTRACT_EFFORT must be one of {', '.join(EFFORTS)}, got '{EXTRACT_EFFORT}'")
AI_USAGE: List[Dict[str, Any]] = []  # recent calls' token usage (model, input, output); handy for cost checks
# Models that support server-side refusal fallbacks ("fallbacks": "default"). Others (e.g. the cheaper
# claude-haiku-5-5, a good fit for reading order details) are called without it.
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1"}

_ai_client: Optional[AsyncAnthropic] = None

EXTRACT_SYSTEM = (
    "You extract customised-charm orders from WhatsApp chat text. Return ONLY a JSON array of "
    "objects with keys order_id, product_name (name to print on product), colour, charm (as written, e.g. a charm number), quantity, notes, order_date (the date "
    "the order was placed on Meesho/Flipkart as YYYY-MM-DD, only if the chat states it; relative dates like "
    "'yesterday' use the 'Today' line). Use empty strings for unknown fields. No prose."
)

BOT_EXTRACT_SYSTEM = (
    "You extract order details from a single WhatsApp message sent by a customer ordering a "
    "customised charm. Return ONLY a JSON object with keys order_id, product_name (name to print "
    "on product), colour, charm, quantity, notes, order_date (when the order was placed on Meesho/Flipkart, YYYY-MM-DD, only if "
    "stated; relative dates use the 'Today' line). Use empty strings for anything not stated. No prose."
)


def get_ai() -> AsyncAnthropic:
    global _ai_client
    if _ai_client is not None:
        return _ai_client
    if AI_PROVIDER == "ollama":
        if not OLLAMA_MODEL:
            raise HTTPException(500, "OLLAMA_MODEL is not set (e.g. a model name listed on ollama.com)")
        key = os.environ.get("OLLAMA_API_KEY", "").strip()
        if not key and "ollama.com" in OLLAMA_BASE_URL:
            raise HTTPException(500, "OLLAMA_API_KEY is not set")
        _ai_client = AsyncAnthropic(
            base_url=OLLAMA_BASE_URL,
            # Ollama wants "Authorization: Bearer <key>". Passing an explicit credential also stops
            # the SDK from picking up ANTHROPIC_API_KEY, so that key is never sent to Ollama.
            auth_token=key or "ollama",
            default_headers={"anthropic-version": "2023-06-01"},
        )
    else:
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not key:
            raise HTTPException(500, "ANTHROPIC_API_KEY is not set")
        _ai_client = AsyncAnthropic(api_key=key)
    return _ai_client


def _response_text(resp: Any) -> str:
    return "".join(getattr(b, "text", "") or "" for b in resp.content if getattr(b, "type", "") == "text")


async def claude_text(
    system: str, user: str, max_tokens: int = 16000, effort: Optional[str] = None, model: Optional[str] = None
) -> str:
    """Send one system+user prompt to the configured AI provider and return the reply text."""
    client = get_ai()
    model = model or AI_MODEL
    if AI_PROVIDER == "ollama":
        # Plain Messages call: Ollama does not support Anthropic-only extras (fallbacks, effort).
        resp = await client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return _response_text(resp)

    # Sent via extra_body so the call works regardless of which SDK release exposes these as named params.
    extra: Dict[str, Any] = {}
    betas: List[str] = []
    if effort and not model.startswith("claude-haiku-4"):
        extra["output_config"] = {"effort": effort}
    if model in FALLBACK_MODELS:
        # If the model declines, the API retries on a suitable fallback model server-side.
        extra["fallbacks"] = "default"
        betas.append("server-side-fallback-2026-07-01")
    resp = await client.beta.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        betas=betas,
        extra_body=extra,
    )
    usage = getattr(resp, "usage", None)
    if usage is not None:
        AI_USAGE.append({"model": model, "input": getattr(usage, "input_tokens", 0) or 0,
                         "output": getattr(usage, "output_tokens", 0) or 0})
        del AI_USAGE[:-200]
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to process this text")
    return _response_text(resp)


def _strip_fences(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _clean_row(row: Any) -> Optional[Dict[str, str]]:
    if not isinstance(row, dict):
        return None
    flat = lambda v: " | ".join(str(x).strip() for x in v if str(x).strip()) if isinstance(v, list) else str(v or "").strip()  # noqa: E731
    out = {f: flat(row.get(f)) for f in ORDER_FIELDS}
    if not any(out.values()):
        return None
    d = parse_order_date(row.get("order_date"))
    if d:
        out["order_date"] = d.isoformat()
    return out


def parse_json_any(text: str) -> Any:
    t = _strip_fences(text)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("[", "]"), ("{", "}")):
        s, e = t.find(open_c), t.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(t[s : e + 1])
            except json.JSONDecodeError:
                continue
    return None


def whole_answer(text: str) -> str:
    """The AI's answer as it came. An answer that was cut off half way is an error, never read as if it were all."""
    t = _strip_fences(text)
    if ("[" in t or "{" in t) and (parse_json_any(t) is None or t.startswith("[") and "]" not in t[t.rfind("}"):]):
        raise RuntimeError("The AI's answer was cut off")
    return text


def parse_orders(text: str) -> List[Dict[str, str]]:
    data = parse_json_any(text)
    if isinstance(data, dict):
        data = data.get("orders", [data])
    if not isinstance(data, list):
        return []
    return _one_per_order([r for r in (_clean_row(x) for x in data) if r])


def _one_per_order(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """One answer with an object for each piece of an order: "Asha" and "Ravi" with the same Order ID are "Asha | Ravi",
    each with its charm."""
    out: List[Dict[str, str]] = []
    for r in rows:
        first = next((x for x in out if r.get("order_id") and norm_id(x["order_id"]) == norm_id(r["order_id"])), None)
        name = r.get("product_name") or ""
        if first is None or not name or not first.get("product_name") or name in first["product_name"].split(" | "):
            out.append(r)
            continue
        if first.get("charm") or r.get("charm"):
            had = (first.get("charm") or "-").split(" | ")
            had += ["-"] * (len(first["product_name"].split(" | ")) - len(had))
            first["charm"] = " | ".join(had + [r.get("charm") or "-"])
        first["product_name"] += f" | {name}"
    return out


def chunk_text(text: str, size: int = 15000) -> List[str]:
    chunks, cur, cur_len = [], [], 0
    for line in text.splitlines(keepends=True):
        if cur and cur_len + len(line) > size:
            chunks.append("".join(cur))
            cur, cur_len = [], 0
        cur.append(line)
        cur_len += len(line)
    if cur:
        chunks.append("".join(cur))
    return [c for c in chunks if c.strip()]


def dedupe_orders(rows: List[Dict[str, str]]):
    merged: List[Dict[str, str]] = []
    index: Dict[str, int] = {}
    dupes = 0
    for r in rows:
        key = norm_id(r.get("order_id", ""))
        if key and key in index:
            dupes += 1
            target = merged[index[key]]
            for f in ORDER_FIELDS + ("order_date",):
                if not target.get(f) and r.get(f):
                    target[f] = r[f]
            continue
        if key:
            index[key] = len(merged)
        merged.append(dict(r))
    return merged, dupes


EXTRACT_CHOICES = {
    "claude-haiku-5-5": {"label": "Claude Haiku 5.5", "hint": "Cheapest. Good for clear chats; raise the effort for messy ones."},
    "claude-sonnet-5-5": {"label": "Claude Sonnet 5.5", "hint": "Most accurate on corrections and several orders in one chat. About 20x Haiku's price."},
}


def extract_default() -> tuple:
    """The team-wide WhatsApp Extract default: the owner's saved choice, else the server's setting."""
    saved = SETTINGS.get("ai") or {}
    model = saved.get("extract_model") or ""
    if model not in EXTRACT_CHOICES:
        return EXTRACT_MODEL, EXTRACT_EFFORT
    effort = saved.get("extract_effort") or ""
    return model, (effort if effort in EFFORTS else None)


def extract_settings(model: Optional[str], effort: Optional[str]) -> tuple:
    """The (model, effort) to use for one extraction, from the page's choice or the team default."""
    if AI_PROVIDER == "ollama":
        return EXTRACT_MODEL, None
    def_model, def_effort = extract_default()
    model = (model or "").strip() or def_model
    if model not in EXTRACT_CHOICES and model != EXTRACT_MODEL:
        raise HTTPException(400, f"Unknown model '{model}'. Choose one of: {', '.join(EXTRACT_CHOICES)}.")
    effort = (effort or "").strip().lower() or None
    if effort and effort not in EFFORTS:
        raise HTTPException(400, f"Effort must be one of: {', '.join(EFFORTS)}.")
    if effort is None and model == def_model:
        effort = def_effort  # "Default" effort follows the team default for that model
    return model, effort


OCR_URL = os.environ.get("OCR_URL", "").strip().rstrip("/")  # the free OCR service (its own Render web service)
OCR_KEY = os.environ.get("OCR_KEY", "").strip()
OCR_WAIT_S = float(os.environ.get("OCR_WAIT_SECONDS", "20"))  # the free service is slow; past this the AI reads the photo


async def ocr_text(data: bytes) -> str:
    """Text from the free OCR service; empty if it isn't set up, is asleep or fails (then Haiku reads it)."""
    if not OCR_URL or not OCR_KEY:
        return ""
    try:
        async with httpx.AsyncClient(timeout=OCR_WAIT_S) as client:
            r = await client.post(f"{OCR_URL}/ocr", content=data,
                                  headers={"X-OCR-Key": OCR_KEY, "Content-Type": "application/octet-stream"})
        if r.status_code == 200:
            return str(r.json().get("text") or "")
    except (httpx.HTTPError, ValueError):
        pass
    return ""


def ai_ready() -> bool:
    if AI_PROVIDER == "ollama":
        return bool(OLLAMA_MODEL) and (bool(os.environ.get("OLLAMA_API_KEY", "").strip()) or "ollama.com" not in OLLAMA_BASE_URL)
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
