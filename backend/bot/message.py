"""One message of a customer while the bot answers it, with what is known about the chat. bot/reply.py hands it from step to step."""
from dataclasses import dataclass, field
from typing import Any, Dict, List

from core import db
from order_ids import detect_ids
from ai import ai_ready
from bot.words import SKIP_WORDS, _acknowledgment, _dispatch_notice
from bot.details import DETAIL_KEYS
from bot.which_order import S_CODE_RE
from bot.ask_ai import recent_chat


@dataclass
class Message:
    cfg: Dict[str, Any]  # our number it came to
    customer: str
    text: str  # as it came (several quick messages are one text)
    biz: str  # our number's name

    # the chat (read_chat)
    conv: Any = None  # the order being collected: its step and fields
    history: List[Dict[str, Any]] = field(default_factory=list)
    last_outbound: Any = None  # our newest message
    cleaned: str = ""  # the text, without an S- code
    lowered: str = ""
    s_code: bool = False  # an S- code came in place of the Order ID
    photo_only: bool = False
    courtesy: bool = False  # nothing but "ok", "thanks"...
    collecting: bool = False  # an order's details are being collected
    language: str = ""
    known: Any = None  # the customer's newest saved order

    # the order this message is about (bot/collect.py)
    conv_id: str = ""  # the Order ID that is being collected
    waiting_orders: List[Any] = field(default_factory=list)  # orders that are here already, without their details
    is_new: bool = False
    fields: Dict[str, str] = field(default_factory=dict)  # the details so far
    ids: List[str] = field(default_factory=list)  # the Order IDs in this message
    said: str = ""  # the customer's own words, without the notes on a screenshot
    choice_only: bool = False  # the message only picks a set: never read it as a name or charm
    labelled: Dict[str, str] = field(default_factory=dict)  # details read without AI
    understood: Any = None  # details the AI read (None: no AI)
    answer: str = ""  # the AI's answer to a question in the message

    @property
    def has_outbound(self) -> bool:
        return self.last_outbound is not None


async def read_chat(msg: Message) -> bool:
    msg.conv = await db().fetchrow(
        "SELECT step, fields FROM wa_conversations WHERE business_number_id = $1 AND customer_phone = $2", msg.biz, msg.customer)
    cleaned = msg.text.strip()
    msg.s_code = bool(S_CODE_RE.search(cleaned)) and not detect_ids(S_CODE_RE.sub(" ", cleaned))
    msg.cleaned = cleaned = S_CODE_RE.sub(" ", cleaned).strip() if msg.s_code else cleaned
    msg.photo_only = bool(cleaned) and all(line.strip() == "[photo]" for line in cleaned.splitlines() if line.strip())
    msg.lowered = cleaned.lower().strip(" !.")
    msg.history = await recent_chat(msg.biz, msg.customer)
    msg.courtesy = bool(cleaned) and all(_acknowledgment.fullmatch(line.strip()) for line in cleaned.splitlines() if line.strip())
    msg.last_outbound = next((m for m in reversed(msg.history) if m["direction"] == "out"), None)
    msg.collecting = bool(msg.conv and any((msg.conv["fields"] or {}).get(k) for k in ("order_id", *DETAIL_KEYS)))
    return False


async def closing_word(msg: Message) -> bool:
    last = msg.last_outbound
    if msg.courtesy and (not msg.has_outbound or not ai_ready() or _dispatch_notice.fullmatch(" ".join(last["body"].split()))):
        return True
    # Right after the bot's own last message (e.g. its thank-you) with no order being collected, a short closing
    # reply ("ok", "thanks", "none", "no") ends the conversation: stay silent, no AI call. Replies to staff still
    # go through the context check below, since "no" may answer a staff question.
    return (msg.courtesy or msg.lowered in SKIP_WORDS) and msg.conv is None and msg.has_outbound and last["source"] == "bot"
