"""The names in an order: the pieces they are for, front and back, and which words are not part of a name."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import catalogue as cat


_FRONT_BACK = re.compile(r"^\s*front\s*(?:side)?\s*[:\-]\s*(.*?)\s*[,;|]\s*back\s*(?:side)?\s*[:\-]\s*(.*?)\s*$", re.I | re.S)
_ONE_OTHER = re.compile(r"^\s*(.*?)\s*\(one side\)\s*[,;|]\s*(.*?)\s*\((?:other|second|back) side\)\s*$", re.I | re.S)


def front_back(name: str) -> Optional[Tuple[str, str]]:
    """The two sides of one piece: "Front: SP Living / 8150975380, Back: Ground Floor". " / " is a new line on that side."""
    m = _FRONT_BACK.match(name or "") or _ONE_OTHER.match(name or "")
    if not m or re.search(r"\bback\s*(?:side)?\s*[:\-]", m.group(1) + "|" + m.group(2), re.I):
        return None  # more than one piece
    return m.group(1), m.group(2)


class PieceName(str):
    """A piece's name (Master Prompt): .extra holds names given beyond the one the piece takes (Rs 20 each, printed
    "(extra)" until staff confirm the payment) and .back a metal keychain's back side (free). A box of pencils: .box says
    how many pencils each of its names is on, .size how many it holds, .fits whether the customer's numbers make a full box."""
    extra: List[str] = []
    back: str = ""
    box: List[Tuple[str, int]] = []
    size: int = 0
    fits: bool = True

    def __new__(cls, name: str, extra: Iterable[str] = (), back: str = "", box: Iterable[Tuple[str, int]] = (),
                size: int = 0, fits: bool = True) -> "PieceName":
        s = super().__new__(cls, name)
        s.extra, s.back, s.box, s.size, s.fits = [x for x in extra if x], back, list(box), size, fits
        return s


def caption_cover(order: Dict[str, Any]) -> bool:
    """A Caption passport cover: the label's SKU is one (fit_rows); without a known SKU, caption lines saved or the
    customer's word (form or chat)."""
    if "_caption" in order:
        return order["_caption"]
    return bool((order.get("caption") or "").strip()) or bool(re.search(r"caption\s+passport", order.get("notes") or "", re.I))


def items_of(order: Dict[str, Any]) -> List[str]:
    """Every item an order row is for: "Item: Keychain; Item: Passport cover" -> both (each once). A row fitted to a
    label (label_fit.fit_rows) says its item itself: "plain item", "rose" and "card" can't be read back from words."""
    if order.get("_item"):
        return [order["_item"]]
    found: List[str] = []
    for tag in re.findall(r"Item:\s*([^;]+)", order.get("notes") or ""):
        found += [i for i in cat.items_in(tag) if i not in found]
    return found


def same_item(a: str, b: str) -> bool:
    """Listings say "keychain" where an order says "metal keychain" (and pens the same way)."""
    kind = lambda i: "keychain" if "keychain" in i else "pen" if i.endswith("pen") else i  # noqa: E731
    return kind(a) == kind(b)


# says whose or which piece a name is for, never engraved: "Man: Ustak | Woman: Roshu", "Brown: Asma"
_WHOSE_RX = re.compile(r"^\s*(?:men|man|women|woman|male|female|boy|girl|gents?|lad(?:y|ies)|his|her|him|husband|wife|"
                       r"black|brown|tan|blue|navy|green|pink|red|white|grey|gray|maroon|beige|other|"
                       r"(?:book|diary|piece|item|set|wallet|purse|passport(?: cover)?|pen)\s*\d*)\s*:\s*", re.I)


def one_two_sided(name: str) -> bool:
    """One piece's two sides ("Front: A | Back: B"), not a list holding such pieces ("Front: A, Back: B | Ravi")."""
    return bool(front_back(name)) and not any(front_back(x) for x in (name or "").split("|") if "|" in name)


def piece_names(order: Dict[str, Any]) -> List[str]:
    if one_two_sided(order.get("product_name") or ""):
        return [order["product_name"].strip()]  # "Front: A | Back: B": one piece
    return [x.strip() for x in re.split(r"[|\n]", order.get("product_name") or "") if x.strip()]


def item_names(names: List[str]) -> List[Tuple[List[str], str]]:
    """Names written with their item: "Wallet: Asha", "Asha, wallet" or "Asha (wallet)" -> ([wallet], "Asha")."""
    out = []
    for text in names:
        m = re.match(r"\s*([A-Za-z &]{2,30}?)\s*:\s*(.+)$", text, re.S)
        if m and cat.items_in(m.group(1)):
            out.append((cat.items_in(m.group(1)), m.group(2).strip()))
            continue
        m = re.match(r"(.+?)\s*(?:,|-|\()\s*(?:on |for )?([A-Za-z]+(?: [A-Za-z]+)?)\s*\)?\s*$", text, re.S)
        kinds = cat.items_in(m.group(2)) if m else []
        if kinds == ["rakhi"] and not re.search(r"\b(?:on|for)\s+rakhi", text, re.I):
            kinds = []  # "Raj - Rakhi": two people
        if kinds:
            out.append((kinds, m.group(1).strip()))
    return out


def _key(name: str) -> str:
    both = front_back(name)
    return " ".join(re.findall(r"[^\W_]+", (both[0] if both else name).casefold())) or name.strip()


def _same_name(a: str, b: str) -> bool:
    """"Asha", "asha" and "Asha Rao" saved in different rows are one person's name, written again."""
    x, y = _key(a).split(), _key(b).split()
    return bool(x and y) and (x == y or set(x) <= set(y) or set(y) <= set(x))
