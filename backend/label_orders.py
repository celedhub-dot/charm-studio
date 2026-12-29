"""Orders by label (owner, 26 and 29 Dec 2026): every label uploaded in Label Studio is one order, Real or Fake.
- Real: the product needs no name and no charm, or a name or charm was given (saved in the app, or printed on the label).
- Fake: the product needs a name or a charm and neither was given. Split into COD and Prepaid, as printed on the label.
The day is the day the label was first uploaded (Indian time). No database access here."""
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import customers

IST = timezone(timedelta(hours=5, minutes=30))
SHOPS = {"celed": "CELED HUB", "meestuffs": "Meestuffs", "": "Shop not known"}
MARKETS = ("flipkart", "meesho", "amazon")
PAYMENTS = ("cod", "prepaid", "")  # "": the label was made before 26 Dec 2026, when this wasn't saved yet
OLD_AFTER = 2  # days: the parcel of an older label has most likely left

_FK_PAY = re.compile(r"\bOD\d{12,}\s+(COD|PRE-?PAID)\b", re.I)
_PREPAID = re.compile(r"^\s*pre-?paid\s*:|do not collect cash", re.I | re.M)
_COD = re.compile(r"^\s*cod\s*:|check the payable amount|cash on delivery", re.I | re.M)
_SELLER = re.compile(r"(?:sold by\s*:?|return to\s*:?)\s*([^\n]*(?:\n[^\n]*)?)", re.I)


def payment_of(text: str) -> str:
    """'cod' or 'prepaid' as printed on a Flipkart or Meesho label, '' when it doesn't say."""
    m = _FK_PAY.search(text or "")
    if m:
        return "cod" if m.group(1).upper() == "COD" else "prepaid"
    return "prepaid" if _PREPAID.search(text or "") else "cod" if _COD.search(text or "") else ""


def shop_of(text: str) -> str:
    """The seller printed on the label: CELED HUB, or Meestuffs (sells on Flipkart as Abhita Enterprises)."""
    for m in _SELLER.finditer(text or ""):
        said = m.group(1).lower()
        if "celed" in said:
            return "celed"
        if "meestuff" in said or "abhita" in said:
            return "meestuffs"
    return ""


def market_of(marketplace: str, order_id: str) -> str:
    if marketplace in MARKETS:
        return marketplace
    if re.fullmatch(r"\d{3}-\d{7}-\d{7}", order_id or ""):
        return "amazon"
    return "flipkart" if (order_id or "").upper().startswith("OD") else "meesho"


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


class Saved:
    """The saved orders, found by a label's order ID as Label Studio does: the same ID, or (Meesho) a cut-off one."""

    def __init__(self, orders: Iterable[Dict[str, Any]]):
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.cut: Dict[str, Dict[str, Any]] = {}
        for o in orders:
            base = customers.base_order(o.get("order_id") or "")
            digits = _digits(base)
            key = digits if len(digits) >= 12 else base
            for index, k in ((self.by_id, key), (self.cut, digits if len(digits) >= 8 else "")):
                if k and (k not in index or (customers.has_details(o) and not customers.has_details(index[k]))):
                    index[k] = o

    def find(self, order_id: str, market: str) -> Optional[Dict[str, Any]]:
        base = customers.base_order(order_id)
        digits = _digits(base)
        hit = self.by_id.get(digits if len(digits) >= 12 else base)
        if hit or market != "meesho":
            return hit
        return next((self.cut[digits[:n]] for n in range(len(digits) - 1, 7, -1) if digits[:n] in self.cut), None)


def _shop_of_channel(channel: str) -> str:
    c = (channel or "").lower()
    return "celed" if c.startswith("celed") else "meestuffs" if c.startswith("meestuff") else ""


def build(labels: Iterable[Dict[str, Any]], orders: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per label order, newest first. Labels saved before the seller was: one PDF is one seller's, so its shop is
    the shop the PDF's customers chatted with."""
    saved, rows = Saved(orders), []
    chats: Dict[str, Counter] = defaultdict(Counter)
    for lab in labels:
        code = lab.get("code") or ""  # no order ID could be read: its barcode number tells the marketplace, or nothing does
        market = lab.get("marketplace") or ("flipkart" if code.startswith("FM") else "") if code else market_of(
            lab.get("marketplace") or "", lab.get("order_id") or "")
        order = saved.find(lab.get("order_id") or "", market)
        given = customers.has_details(order)
        shop = _shop_of_channel((order or {}).get("channel") or "")
        if shop:
            chats[lab.get("batch") or ""][shop] += 1
        made = lab.get("first_seen")
        rows.append({
            "order_id": lab.get("order_id") or "", "code": code, "market": market, "shop": lab.get("shop") or "", "batch": lab.get("batch") or "",
            "payment": lab.get("payment") or "", "real": lab.get("needs_custom") is False or given or bool(lab.get("has_details")),
            "given": given or bool(lab.get("has_details")), "at": made, "day": made.astimezone(IST).date() if made else None,
            "buyer": lab.get("buyer_name") or "", "address": lab.get("address") or "", "city": lab.get("city") or "",
            "state": lab.get("state") or "", "pincode": lab.get("pincode") or "", "sku": lab.get("sku") or "",
            "product": lab.get("product") or "", "qty": int(lab.get("qty") or 1), "order": order,
        })
    for r in rows:
        if not r["shop"] and chats.get(r["batch"]):
            r["shop"] = chats[r["batch"]].most_common(1)[0][0]
    rows.sort(key=lambda r: r["at"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return rows


def _count(rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    c = Counter("real" if r["real"] else f"fake_{r['payment'] or 'unknown'}" for r in rows)
    fake = c["fake_cod"] + c["fake_prepaid"] + c["fake_unknown"]
    return {"total": c["real"] + fake, "real": c["real"], "fake": fake, "cod": c["fake_cod"], "prepaid": c["fake_prepaid"],
            "unknown": c["fake_unknown"]}


def _tree(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    shops = []
    for key, name in SHOPS.items():
        own = [r for r in rows if r["shop"] == key]
        if own or key:
            shops.append({"key": key or "unknown", "name": name, **_count(own),
                          "markets": {m: _count(r for r in own if r["market"] == m) for m in MARKETS}})
    return {**_count(rows), "shops": shops}


def summary(rows: List[Dict[str, Any]], today: date, days: int = 7) -> Dict[str, Any]:
    trend = []
    for n in range(days - 1, -1, -1):
        d = today - timedelta(days=n)
        own = [r for r in rows if r["day"] == d]
        trend.append({"date": d.isoformat(), **{m: _count(r for r in own if r["market"] == m) for m in MARKETS},
                      "shops": {k or "unknown": _count(r for r in own if r["shop"] == k) for k in SHOPS},
                      "shop_markets": {k or "unknown": {m: _count(r for r in own if r["shop"] == k and r["market"] == m) for m in MARKETS}
                                       for k in SHOPS}})  # a graph for each shop on each marketplace
    week = {m: {r["shop"] for r in rows if r["market"] == m and r["day"] and timedelta(0) <= today - r["day"] < timedelta(days=days)}
            for m in MARKETS}  # whose orders the graphs show
    first = min((r["day"] for r in rows if r["day"]), default=None)
    return {"total": _tree(rows), "today": _tree([r for r in rows if r["day"] == today]), "days": trend,
            "days_shops": {m: [k or "unknown" for k in SHOPS if k in week[m]] for m in MARKETS},
            "since": first.isoformat() if first else ""}


def pick(rows: List[Dict[str, Any]], today: date, day: str = "", shop: str = "", market: str = "", kind: str = "",
         pay: str = "") -> List[Dict[str, Any]]:
    want = today if day == "today" else date.fromisoformat(day) if day else None
    return [r for r in rows if (want is None or r["day"] == want) and (not shop or (r["shop"] or "unknown") == shop)
            and (not market or r["market"] == market) and (not kind or r["real"] == (kind == "real"))
            and (not pay or (r["payment"] or "unknown") == pay)]


def advice(row: Dict[str, Any], today: date, needs: Dict[str, Any], person: Optional[Dict[str, Any]], back: str,
           chat: bool, blank_before: int) -> Tuple[str, str]:
    """(level, what to do) for a label order. level: stop, ask, watch, ok. blank_before: this customer's other label
    orders without details (same name and address)."""
    if row["real"]:
        return ("ok", "Details are given. Pack as the label says.") if row["given"] else ("ok", "This product needs no name or charm. Pack it.")
    want = " and ".join(x for x in ("name" if needs.get("name") else "", "charm" if needs.get("charm") else "") if x) or "name"
    site = {"flipkart": "Flipkart", "meesho": "Meesho", "amazon": "Amazon"}.get(row["market"], "marketplace's")
    cod = row["payment"] != "prepaid"
    if back:
        return "watch", f"This order already came back ({'RTO' if back == 'rto' else 'return'}). Check the parcel is received."
    returns = (person or {}).get("returns", 0) + (person or {}).get("rto", 0)
    risk = ""
    if (person or {}).get("suspicious"):
        risk = "Suspicious customer"
    elif returns:
        risk = f"This customer has {returns} earlier return{'s' if returns > 1 else ''} / RTO"
    elif blank_before:
        risk = f"{blank_before} more order{'s' if blank_before > 1 else ''} of this customer without details"
    if row["day"] and (today - row["day"]).days >= OLD_AFTER:
        return "watch", (f"{risk}. " if risk else "") + (
            f"The label is {(today - row['day']).days} days old, so the parcel has most likely left. "
            + (f"Track it on {site} and watch for an RTO." if cod else "If the customer writes, offer help in the chat."))
    how = (f"Open the chat and ask for the {want}" if chat else
           f"No WhatsApp chat found. Contact the customer from the {site} seller panel with this Order ID and ask for the {want}")
    if risk and cod:
        return "stop", f"{risk}. Hold the parcel. {how}, and send it only after the customer confirms the COD order."
    if cod:
        return "ask", f"{how}, and ask the customer to confirm the COD order before you send it."
    return "ask", (f"{risk}. " if risk else "") + f"Already paid. {how} before you pack it."
