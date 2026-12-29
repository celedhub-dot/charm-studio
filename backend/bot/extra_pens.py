"""Extra pens (Rs 40 each): when a customer really asks for one, how many are on the order, and what they are told.
The AI may read "extra pen" in "diary aur pen" or in "no extra pen": the customer's own words decide."""
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core import EXTRA_PEN_PRICE, db
from pieces import EXTRA_PEN_NAME_ASK, EXTRA_PEN_NOTE, KEEP, _PAID, merge_extra_pens, name_parts, pen_names, whole
from bot.language import localize_reply

NO_EXTRA_PEN = "Okay, no extra pen will be added, and there is nothing to pay for it."

_NUM_WORDS = {"one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3, "four": 4, "char": 4, "five": 5, "paanch": 5}
_NUM = r"(\d{1,2}|" + "|".join(_NUM_WORDS) + ")"
_WANT = (r"\b(?:want|need|add(?:ing)?|include|send|order|buy|give|get|take|like|chah?[iye]\w*|chaiy?e|lena|leni|bhej\w*|dena|dijiye|"
         r"de\s*do|dedo|kar\s*d\w+|krd\w+)\b")
_ITEM = r"(?:wallet|purse|clutch|diar(?:y|ies)|dairy|da[iy]ri|key\s*chain|cover|bracelet|kada|card|holder|charm|no\.?|number|name|naam)"
# "2 more pens", "ek aur pen chahiye", "2 pens extra". "aur" is also "and": "charm 31 aur pen pe naam", "wallet 1 aur pen 1" are none
_COUNTED = re.compile(rf"\b{_NUM}\s+(?:(more|extra|additional|another)\s+pens?\b|(aur)\s+pens?\b(?!\s*(?:\d|pe|par|per|pr|ka|ke|ki|mein|me|name|naam)\b))"
                      rf"|\b{_NUM}\s+pens?\s+(?:extra|more|aur\s+(?:bhi\s+)?(?={_WANT}))", re.I)
_ONE = re.compile(rf"\b(?:more|extra|additional|another)\s+pens?\b|\bpens?\s+extra\b|\bpens?\s+aur\s+(?:bhi\s+)?(?={_WANT})"
                  rf"|^\W*(?:mujhe\s+|muje\s+|hame\s+|humko\s+)?aur\s+pens?\s+(?:bhi\s+)?(?={_WANT})", re.I | re.M)
# "add 2 pens", "I want a pen with my order", "pen bhi chahiye": only when the AI reads an extra pen there too
_PLAIN = re.compile(rf"\b(?:add|include|want|need|buy|like)\s+(?:to\s+(?:add|buy|order|get)\s+)?(?:an?\s+)?(?:{_NUM}\s+)?pens?\b(?!\s*(?:name|naam|pe|par|per|pr|ka|ke|ki)\b)"
                    rf"|\b(?:{_NUM}\s+)?pens?\s+(?:bhi\s+|also\s+)?(?={_WANT})", re.I)
# a question or a complaint, not a request
_NOT_ASKED = re.compile(r"\b(?:is|are)\s+there\b|\b(?:will|do|did)\s+i\s+(?:get|ask|order)\b|\bmil(?:eg|t)\w+|\bfree\b|\bmatlab\b|\bmtlb\b|\bmean\w*\b"
                        r"|\bwh?y\b|\bk[iy]u\w*\b|\bkyo\w*\b|\balready\b|\bcharg\w+|\bpaid\b|\bpayment\s+(?:done|kar\s*d|ho\s*g|kiya)", re.I)
_PRICE = re.compile(r"\b(?:kitn\w+|price|cost|rate|how\s+much|paisa|paise)\b", re.I)
_REFUSED = re.compile(
    r"\b(?:no|not|don'?t|dont|without|never|didn'?t)\s+(?:\w+\s+){0,3}?(?:extra|more|additional|another)\s+pens?\b"
    r"|\b(?:extra|more|another|aur)\s+pens?\b[^.\n]{0,20}\b(?:nahi|nahin|nhi|nai|mat|mt|not\s+(?:need|want|requir)\w*|no\s+need|cancel\w*|remove|hata\w*)\b"
    r"|\b(?:cancel|remove|delete|hata\w*)\b[^.\n]{0,20}\b(?:extra|more)\s+pens?\b|\bpens?\s+(?:nahi|nahin|nhi|nai)\s+chah?\w*", re.I)
_REMEMBER = re.compile(r"\bforget\b|\bbh[uo]+l\w*", re.I)  # "don't forget the extra pen"


def refused_pens(text: str) -> bool:
    """"No extra pen", "extra pen nahi chahiye"."""
    return bool(_REFUSED.search(text or "")) and not _REMEMBER.search(text or "")


def pens_asked(text: str, read: str = "") -> Tuple[int, bool]:
    """(how many extra pens the customer asks for in their own words, "more": on top of those noted). read: what the AI
    read as extra pens; it only helps to count and to understand "add 2 pens"."""
    got = len(pen_names(read))
    for line in re.split(r"[\n?!]|(?<!\d)\.(?!\d)", text or ""):
        if refused_pens(line) or _NOT_ASKED.search(line):
            continue
        m = _COUNTED.search(line)
        if m:
            number = m.group(1) or m.group(4)
            n = int(number) if number.isdigit() else _NUM_WORDS[number.lower()]
            before, wants = line[:m.start()], re.search(_WANT, line, re.I)
            if _PRICE.search(before) and not wants or n > 20:
                continue
            if m.group(3) and (n > 10 or re.search(rf"\b{_ITEM}\W*$", before, re.I)):
                continue
            return n, bool(m.group(3)) or (m.group(2) or "").lower() in ("more", "another")
        m = _ONE.search(line)
        if m and (re.search(_WANT, line, re.I) or got and "another" not in m.group(0).lower()) and not _PRICE.search(line[:m.start()]) \
                and not ("another" in m.group(0).lower() and re.search(r"\b(?:one|ek|1|first|1st)\s+pen\b", line[:m.start()], re.I)):
            return max(1, got), not re.search(r"extra|additional", m.group(0), re.I)
        m = _PLAIN.search(line) if got else None
        if m:
            number = m.group(1) or m.group(2) or ""
            n = int(number) if number.isdigit() else _NUM_WORDS.get(number.lower(), 0)
            return min(n, got) if n else got, False
    return 0, False


def extra_pens_said(text: str) -> str:
    """'add 2 more pens' -> '- | -' (one '-' per extra pen whose name isn't given yet); '' when no extra pen is asked."""
    return " | ".join(["-"] * pens_asked(text)[0])


def _less(names: List[str], taken: Iterable[str]) -> List[str]:
    """The names without those there already (each once)."""
    left = [x.casefold() for x in taken]
    out = []
    for x in names:
        if x.casefold() in left:
            left.remove(x.casefold())
        else:
            out.append(x)
    return out


_OFFER = re.compile(r"\bpens?\b.*(?:₹|\brs\.?)\s*40\b|(?:₹|\brs\.?)\s*40\b.*\bpens?\b", re.I | re.S)


def settle_pens(saved: str, read: str, text: str, history: Iterable[Dict[str, Any]] = ()) -> Tuple[Optional[str], List[str]]:
    """(the order's extra pens after this message, None when nothing changes; the names the AI took for extra pens that
    are for the pens already ordered). saved: the extra pens noted and not paid; read: the AI's extra pens."""
    have, got = pen_names(saved), pen_names(read)
    if refused_pens(text):
        return ("" if have else None), []
    named, (n, more) = [x for x in got if x != "-"], pens_asked(text, read)
    earlier = [m for m in history if (m.get("body") or "").strip() and m["body"].strip() not in (text or "")]
    if not n and got and not have and not re.search(r"\bpens?\b", text or "", re.I):
        last = next((m for m in reversed(earlier) if m["direction"] == "out"), None)
        n = len(got) if last and _OFFER.search(last["body"]) else 0  # the shop offered an extra pen; this is the answer
    if n:
        if more and have and any(m["direction"] == "in" and pens_asked(m["body"]) == (n, more) for m in earlier):
            more = False  # asked again in the same words: not one more
        total = len(have) + n if more else max(len(have), n)
    else:
        total = len(have)
    out, new = have + ["-"] * (total - len(have)), _less(named, have)
    if not new and "-" in out:
        new = named  # "Asha" for the second pen too
    for i, x in enumerate(out):
        if x == "-" and new:
            out[i] = new.pop(0)
    if n and new and len(out) == len(new) == len(named):
        out, new = new, []  # the same pens with other names
    now = whole(" | ".join(out), KEEP["extra_pens"])
    return (now if n or out != have else None), new  # asked again: the price is told again, the pens stay the same


def with_pen_names(current: str, given: str, pens: List[str], several: bool) -> str:
    """Names for the pens already ordered join the names given: never lost, never charged, never over another name.
    several: the order is a combo, so the name says it is the pen's."""
    known = {re.sub(r"^\s*pen\s*:\s*", "", x, flags=re.I).casefold() for v in (current, given) for x in name_parts(v)}
    new = [x for x in pens if x.casefold() not in known]
    if not new:
        return given
    tagged = several or bool(re.match(r"\s*[A-Za-z][A-Za-z ]{1,20}:\s", given or current or ""))
    return " | ".join(([given] if given else [] if tagged else name_parts(current)) + [f"Pen: {x}" if tagged else x for x in new])


def pens_split(order: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """(the extra pens already paid, those still to pay). A paid pen beside a new one is written "Ravi (paid for extra)"."""
    pens = pen_names(order.get("extra_pens") or "")
    if order.get("extra_paid"):
        return pens, []
    return [x for x in pens if x.endswith(_PAID)], [x for x in pens if not x.endswith(_PAID)]


def pens_kept(order: Dict[str, Any], waiting: bool) -> str:
    """The order's extra pens while another extra waits for payment: those already paid stay marked, never charged again."""
    paid, due = pens_split(order)
    return " | ".join([x if x.endswith(_PAID) else x + _PAID for x in paid] + due) if waiting else order.get("extra_pens") or ""


async def set_extra_pens(order: Dict[str, Any], due: str) -> None:
    """Write the extra pens still to pay on the order; the paid ones stay paid."""
    if not due and order.get("extra_paid"):
        return
    pens = " | ".join(filter(None, (pens_kept({**order, "extra_pens": " | ".join(pens_split(order)[0])}, True), due)))
    paid = bool(pens) and not due and not order.get("extra_names") and not order.get("extra_charms")  # only paid pens are left
    await db().execute("UPDATE orders SET extra_pens=$2, extra_paid=$3 WHERE id=$1", order["id"], pens, paid)
    order["extra_pens"], order["extra_paid"] = pens, paid


async def extra_pens_text(due: str, language: str) -> str:
    n = len(pen_names(due))
    text = EXTRA_PEN_NOTE.format(price=EXTRA_PEN_PRICE, total=EXTRA_PEN_PRICE * n)
    if "-" in pen_names(due):
        text += "\n" + EXTRA_PEN_NAME_ASK
    return await localize_reply(text, language)


async def save_extra_pens(order: Dict[str, Any], new: str, language: str, all_of_them: bool = False) -> str:
    """Rule: extra pens are Rs 40 each, added after staff confirm the payment. Saves them on the order (waiting for
    payment) and returns the message for the customer: the price, and a request for any name not given yet.
    all_of_them: new is the whole list still to pay, not only what this message adds."""
    due = new if all_of_them else merge_extra_pens(" | ".join(pens_split(order)[1]), new)
    await set_extra_pens(order, due)
    return await extra_pens_text(due, language)
