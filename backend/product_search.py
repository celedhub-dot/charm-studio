"""Products & SKUs search: every word in any order, short forms and spelling slips, best match first.

    "clutch green combo" -> "Green Clutch, passport cover, sunglass cover,& Keychain Combo"
    "kc" -> keychain, "pp cover" -> passport cover, "keychian" -> keychain, "wallets" -> wallet

Rule: each word must be found somewhere in the row (SKU, product ID, title, product names or item types); a word
found nowhere in the catalogue is matched to its closest catalogue word (a spelling slip), never dropped.
"""
import re
from difflib import get_close_matches
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# short forms the team types -> the catalogue's word
ALIASES = {
    "kc": "keychain", "keyring": "keychain", "kring": "keychain", "pp": "passport", "ppc": "passport",
    "sg": "sunglasses", "sunglass": "sunglasses", "goggle": "sunglasses", "goggles": "sunglasses",
    "bottel": "bottle", "botle": "bottle", "dairy": "diary", "diery": "diary", "walet": "wallet", "purce": "purse",
    "brclt": "bracelet", "braclet": "bracelet", "clutches": "clutch", "fk": "flipkart", "ms": "meesho",
}
FIELDS = ("sku", "product_id", "products_fixed", "items", "title")  # where words are looked for, most telling first


def tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").casefold())


def _join_key(text: str) -> str:
    """'key chain' and 'key-chain' read as 'keychain'."""
    return re.sub(r"\bkey\s*-?\s*chains?\b", "keychain", (text or "").casefold())


def haystack(row: Dict[str, Any]) -> Dict[str, str]:
    return {f: _join_key(str(row.get(f) or "")) for f in FIELDS + ("items_fixed", "reads_as", "marketplace", "shop")}


def vocabulary(rows: Iterable[Dict[str, Any]]) -> Set[str]:
    out: Set[str] = set()
    for r in rows:
        for v in haystack(r).values():
            out.update(t for t in tokens(v) if len(t) >= 3 and not t.isdigit())
    return out


def word_groups(q: str, vocab: Set[str]) -> List[List[str]]:
    """Each typed word with the forms it may take: [['kc', 'keychain'], ['green']]. A row must hold one form of each."""
    groups: List[List[str]] = []
    for w in tokens(_join_key(q)):
        forms = [w]
        if w in ALIASES:
            forms.append(ALIASES[w])
        if len(w) > 3 and w.endswith("s"):
            forms.append(w[:-1])  # wallets -> wallet
        known = any(f in v for f in forms for v in vocab) if not w.isdigit() else True
        if not w.isdigit() and len(w) >= 4:
            # keychian -> keychain: a slip finds the real word too, even when one SKU carries the same slip
            forms += get_close_matches(w, vocab, n=3, cutoff=0.85 if known else 0.78)
        groups.append(list(dict.fromkeys(forms)))
    return groups


def score(row: Dict[str, Any], groups: Sequence[Sequence[str]], q: str) -> Optional[int]:
    """None when a word isn't in the row; else a rank: exact SKU, SKU start, all in SKU, product names, then title."""
    hay = haystack(row)
    every = " ".join(hay.values())
    if not all(any(f in every for f in g) for g in groups):
        return None
    sku, query = hay["sku"].strip(), _join_key(q).strip()
    s = 0
    if query and sku == query or query and hay["product_id"].strip() == query:
        s += 1000
    elif query and sku.startswith(query):
        s += 600
    for field, weight in (("sku", 60), ("products_fixed", 30), ("items", 20), ("title", 10)):
        s += weight * sum(any(f in hay[field] for f in g) for g in groups)
    s += 5 * sum(g[0] in tokens(every) for g in groups)  # a whole typed word beats a part of a longer word
    return s


def matches(row: Dict[str, Any], groups: Sequence[Sequence[str]]) -> bool:
    return not groups or score(row, groups, "") is not None


def search(rows: List[Dict[str, Any]], q: str, vocab: Optional[Set[str]] = None) -> Tuple[List[Dict[str, Any]], List[List[str]]]:
    """Rows holding every word, best first (ties: active, then most recently updated); and the word groups."""
    groups = word_groups(q, vocab if vocab is not None else vocabulary(rows))
    if not groups:
        return rows, []
    hits = []
    for r in rows:
        s = score(r, groups, q)
        if s is not None:
            hits.append((s, r))
    hits.sort(key=lambda x: (-x[0], not x[1].get("active", True), -(x[1].get("_ts") or 0)))
    return [r for _, r in hits], groups
