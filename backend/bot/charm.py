"""Charms in a chat: which one was meant, the chart picture, charms that are out of stock, and extra pens."""
import re
from typing import Any, Dict, List, Tuple

import charms
from core import DEFAULT_SETTINGS, EXTRA_PEN_PRICE, SETTINGS, db, log
from whatsapp import _cache_media, send_payload, wa_upload
from pieces import (
    CHARM_CHART, EXTRA_PEN_NAME_ASK, EXTRA_PEN_NOTE, merge_extra_pens, name_parts, off_chart, pen_names, piece_charms,
    resolve_charm_text, split_charms,
)
from bot.words import CHARM_CHART_NOTE
from bot.language import localize_reply


CHARM_HELP_RE = re.compile(
    r"charm.{0,40}(?:option|list|kaun|konsa|kon sa|which|show|photo|pic|chart|dikha|bhej|kya hai|kya h\b|what|mean|matlab|design)"
    r"|(?:option|list|show|dikha|bhej|photo|pic|chart|what is|kya hai|matlab).{0,30}charm", re.I)


_CHARM_GIVEN_RE = re.compile(r"charm\D{0,25}?(?<!\d)(\d{1,2})(?!\d)|(?<!\d)(\d{1,2})(?!\d)\s*(?:no\.?\s*)?charm", re.I)


def charm_given(text: str) -> bool:
    """'Charm design 20', 'charm no 5', '12 charm': the customer is choosing a charm, not asking to see the options."""
    return any(int(m.group(1) or m.group(2)) in charms.CHARMS for m in _CHARM_GIVEN_RE.finditer(text or ""))


CHARM_DOUBT_RE = re.compile(
    r"charm.{0,40}(?:wrong|galat|not|nahi|nhi|nahin|doubt|sure|which one|kaun|kya|kaisa|different|alag|change|badal)"
    r"|(?:wrong|galat|different|alag|change|badal|not this|ye nahi).{0,30}charm", re.I)


def charms_out() -> List[int]:
    """Charm numbers that are out of stock (Settings > Bot messages)."""
    value = (SETTINGS.get("bot") or DEFAULT_SETTINGS["bot"]).get("charms_out", "")
    return [n for n in dict.fromkeys(int(x) for x in re.findall(r"\d+", value)) if n in charms.CHARMS]


def out_in(charm: str) -> List[int]:
    """The out-of-stock numbers in a charm as it's saved, e.g. "9 (Doctor symbol) | 44 (Bow)" -> [9]."""
    used = [int(x) for x in re.findall(r"(?<!\d)(\d{1,2}) \(", charm or "")]
    return [n for n in dict.fromkeys(used) if n in charms_out()]


def charm_out_note(nums: List[int], names: List[str]) -> str:
    which = ", ".join(charms.label(n) for n in nums)
    return (f"Charm {which} {'is' if len(nums) == 1 else 'are'} not available right now. Please send another charm number"
            + (f" for: {', '.join(names)}." if names else " from the chart."))


def without_out(charm: str, before: str = "") -> Tuple[str, List[int]]:
    """A bulk order's charms without the out-of-stock ones (that piece keeps its charm from `before`, else "-"), and
    the places that need another charm."""
    parts, kept, places = charm.split(" | "), before.split(" | "), []
    for i, part in enumerate(parts):
        if out_in(part):
            places.append(i)
            parts[i] = kept[i] if len(kept) == len(parts) and not out_in(kept[i]) else "-"
    return " | ".join(parts), places


_OPEN = re.compile(r"(?:(?<=\s)|^)-(?=\s*(?:,|\||$))")  # a place in a list of charms that still needs one


def add_to_kept(fields: Dict[str, str], keep: str, value: str) -> str:
    """The customer's new charm put into the charms they already chose (keep has "-" where one was out of stock)."""
    if "|" in value or ":" in value:
        if not fields.get("_items"):
            return piece_charms(fields.get("product_name") or "", value, keep)
        new = {}
        for seg in value.split("|"):
            label, sep, rest = seg.partition(":")
            if not sep:
                return value
            new[label.strip().casefold()] = f"{label.strip()}: {rest.strip()}"
        old = [seg.strip() for seg in keep.split("|")]
        merged = [new.pop(seg.partition(":")[0].strip().casefold(), seg) for seg in old]
        return " | ".join(merged + list(new.values()))
    given, places = split_charms(value), len(_OPEN.findall(keep))
    if len(given) not in (1, places):
        return value  # a whole new list
    it = iter(given if len(given) == places else given * places)
    return _OPEN.sub(lambda _m: next(it), keep)


def apply_charm(fields: Dict[str, str]) -> None:
    """Make the charm the chart's "52 (Om)", and ask again for charms that are out of stock (keeping the others)."""
    keep, value = fields.get("_charm_keep") or "", (fields.get("charm") or "").strip()
    if fields.get("_set_staff"):
        return  # staff confirm the set: per-item charms ("Wallet: 47") stay exactly as the customer gave them
    if value and keep:
        fields["charm"] = add_to_kept(fields, keep, value)
    _resolve_charm(fields)
    if fields.get("_charm_pick"):  # "crown" = 2, 3 or 4: offer only those in stock
        left = [n for n in fields["_charm_pick"].split(",") if int(n) not in charms_out()]
        if len(left) == 1:
            fields["charm"] = fields["_charm_ok"] = charms.label(int(left[0]))
            fields.pop("_charm_pick")
        elif left:
            fields["_charm_pick"] = ",".join(left)
    if not fields.get("charm"):
        return
    for k in ("_charm_out", "_charm_out_for", "_charm_keep"):
        fields.pop(k, None)
    nums = out_in(fields["charm"])
    if not nums:
        return
    fields["_charm_out"] = ",".join(map(str, nums))
    kept = fields.pop("charm")
    fields.pop("_charm_ok", None)
    for n in nums:
        kept = kept.replace(charms.label(n), "-")
    parts, people = kept.split(" | "), name_parts(fields.get("product_name") or "")
    if len(_OPEN.sub("", kept).strip(" ,|")) or len(parts) > 1:
        fields["_charm_keep"] = kept
    if fields.get("_items"):  # a combo: "Passport cover: 46 (Red heart), -"
        who = [x.partition(":")[0].strip() for x in parts if ":" in x and _OPEN.search(x)]
    else:
        who = [n for n, x in zip(people, parts) if _OPEN.search(x)] if len(people) == len(parts) > 1 else []
    if who:
        fields["_charm_out_for"] = " | ".join(who)


def _resolve_charm(fields: Dict[str, str]) -> None:
    """A charm name/number from the chart becomes '52 (Om)'; a name that fits several charms asks which number."""
    value = (fields.get("charm") or "").strip()
    if value and not fields.get("_items"):
        value = fields["charm"] = piece_charms(fields.get("product_name") or "", value)  # one charm per name
    if not value or fields.get("_charm_ok") == value:
        return
    if "|" in value or ":" in value and fields.get("_items") or len(split_charms(value)) > 1:  # several charms, or a charm per combo item
        resolved = resolve_charm_text(value)
        if resolved is None:
            fields.pop("charm", None)  # a number off the chart: ask again
            return
        text, options = resolved
        if options:
            fields.pop("charm", None)
            fields["_charm_pick"] = ",".join(str(n) for n in options)
            return
        fields["charm"] = fields["_charm_ok"] = text
        fields.pop("_charm_pick", None)
        return
    if off_chart(value):
        fields.pop("charm", None)  # e.g. "2721": not on the chart, ask again
        return
    picked, options = charms.resolve(value)
    if picked:
        fields["charm"] = picked
        fields["_charm_ok"] = picked
        fields.pop("_charm_pick", None)
    elif options:
        fields.pop("charm", None)  # e.g. "crown": ask 2, 3 or 4
        fields["_charm_pick"] = ",".join(str(n) for n in options)
    else:
        fields["_charm_ok"] = value  # a custom request ("aiims logo", a name): kept as written


def chart_for_ai() -> str:
    out = charms_out()
    return charms.chart_text() + (f" (out of stock now, never offer these: {', '.join(map(str, out))})" if out else "")


async def send_charm_chart(cfg: Dict[str, Any], customer: str, caption: str) -> bool:
    head = CHARM_CHART_NOTE + (f"\nNot available right now: {', '.join(map(charms.label, charms_out()))}." if charms_out() else "")
    caption = f"{head}\n\n{caption}" if caption else head
    if len(caption) > 1024 or not CHARM_CHART.is_file():
        return False
    try:
        data = CHARM_CHART.read_bytes()
        media_id = await wa_upload(cfg, data, "image/jpeg", CHARM_CHART.name)
        _cache_media(media_id, data, "image/jpeg")
        response = await send_payload(
            cfg, customer, {"messaging_product": "whatsapp", "to": customer, "type": "image",
                            "image": {"id": media_id, "caption": caption}},
            kind="image", text=caption, source="bot",
            media={"media_id": media_id, "media_mime": "image/jpeg", "media_name": CHARM_CHART.name},
        )
        if response.is_success:
            await db().execute("UPDATE wa_contacts SET charm_chart_sent_at = now() WHERE number_label=$1 AND customer_phone=$2",
                               cfg["logical_id"], customer)
        return response.is_success
    except Exception as exc:  # noqa: BLE001  (never block the reply: fall back to text)
        log.warning("Could not send the charm chart: %s", type(exc).__name__)
    return False


_NUM_WORDS = {"one": 1, "ek": 1, "a": 1, "an": 1, "two": 2, "do": 2, "three": 3, "teen": 3, "four": 4, "char": 4, "five": 5, "paanch": 5}
EXTRA_PEN_RE = re.compile(r"\b(\d{1,2}|one|two|three|four|five|ek|do|teen|char|paanch|an?)?\s*(?:more|extra|additional|aur|another)\s+pens?\b"
                          r"|\bpens?\s+(?:extra|aur)\b", re.I)


def extra_pens_said(text: str) -> str:
    """'add 2 more pens' -> '- | -' (one '-' per extra pen whose name isn't given yet); '' when no extra pen is asked."""
    m = EXTRA_PEN_RE.search(text or "")
    if not m:
        return ""
    word = (m.group(1) or "").lower() if m.lastindex else ""
    n = int(word) if word.isdigit() else _NUM_WORDS.get(word, 1)
    return " | ".join(["-"] * max(1, min(n, 20)))


async def save_extra_pens(order: Dict[str, Any], new: str, language: str) -> str:
    """Rule: extra pens are Rs 40 each, added after staff confirm the payment. Saves them on the order (waiting for
    payment) and returns the message for the customer: the price, and a request for any name not given yet."""
    pens = merge_extra_pens(order.get("extra_pens") or "", new)
    await db().execute("UPDATE orders SET extra_pens=$2, extra_paid=false WHERE id=$1", order["id"], pens)
    order["extra_pens"] = pens
    n = len(pen_names(pens))
    text = EXTRA_PEN_NOTE.format(price=EXTRA_PEN_PRICE, total=EXTRA_PEN_PRICE * n)
    if "-" in pen_names(pens):
        text += "\n" + EXTRA_PEN_NAME_ASK
    return await localize_reply(text, language)
