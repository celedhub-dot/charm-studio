"""Customer database: who ordered (name and address from the shipping labels, phone from WhatsApp), where they
live (state and region), Normal or Bulk, and the suspicious-customer rules. No database access here.

Rules (owner, 16 Dec 2026):
- Bulk (owner, 25 Dec 2026): a customer whose orders add up to 5 pieces or more, in one order or over several orders
  and days, or who writes about a bulk order in the chat (said_bulk). Everyone else is Normal.
- Suspicious, matched by name and address only (both must be on the labels):
  1. no customisation details found on orders in 3 or more separate label uploads (several orders in one upload
     count once), counting only products that need a name or a charm (a product without engraving needs no details);
  2. 3 or more orders that came back as a return or RTO, from an uploaded marketplace returns report.
  Without that proof a customer is never marked, and nothing is written on the label.
"""
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

BULK_FROM = 5
_BULK_SAID = re.compile(r"\bbulk\b|\bwholesale\b|\bcorporate\b|\bthok\b|थोक|बल्क", re.I)
_PIECES_SAID = re.compile(r"\b(\d{1,5})\s*(?:pcs?|pieces?|piece|units?|nos)\b", re.I)
SUSPICIOUS_AFTER = 3

STATES = {
    "AN": "Andaman and Nicobar Islands", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh", "AS": "Assam", "BR": "Bihar",
    "CH": "Chandigarh", "CT": "Chhattisgarh", "CG": "Chhattisgarh", "DN": "Dadra and Nagar Haveli and Daman and Diu",
    "DD": "Dadra and Nagar Haveli and Daman and Diu", "DL": "Delhi", "GA": "Goa", "GJ": "Gujarat", "HR": "Haryana",
    "HP": "Himachal Pradesh", "JK": "Jammu and Kashmir", "JH": "Jharkhand", "KA": "Karnataka", "KL": "Kerala",
    "LA": "Ladakh", "LD": "Lakshadweep", "MP": "Madhya Pradesh", "MH": "Maharashtra", "MN": "Manipur", "ML": "Meghalaya",
    "MZ": "Mizoram", "NL": "Nagaland", "OR": "Odisha", "OD": "Odisha", "PY": "Puducherry", "PB": "Punjab",
    "RJ": "Rajasthan", "SK": "Sikkim", "TN": "Tamil Nadu", "TG": "Telangana", "TS": "Telangana", "TR": "Tripura",
    "UP": "Uttar Pradesh", "UT": "Uttarakhand", "UK": "Uttarakhand", "WB": "West Bengal",
}
_REGION_OF = {
    "North": ["Chandigarh", "Delhi", "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Ladakh", "Punjab",
              "Rajasthan", "Uttar Pradesh", "Uttarakhand"],
    "South": ["Andhra Pradesh", "Karnataka", "Kerala", "Lakshadweep", "Puducherry", "Tamil Nadu", "Telangana",
              "Andaman and Nicobar Islands"],
    "East": ["Bihar", "Jharkhand", "Odisha", "West Bengal"],
    "West": ["Dadra and Nagar Haveli and Daman and Diu", "Goa", "Gujarat", "Maharashtra"],
    "Central": ["Chhattisgarh", "Madhya Pradesh"],
    "North East": ["Arunachal Pradesh", "Assam", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Sikkim", "Tripura"],
}
REGION = {s: r for r, states in _REGION_OF.items() for s in states}
REGIONS = list(_REGION_OF)
_STATE_NAMES = sorted(set(STATES.values()) | {"Orissa", "Pondicherry", "Uttaranchal", "Jammu & Kashmir", "New Delhi"},
                      key=len, reverse=True)
_ALIAS = {"Orissa": "Odisha", "Pondicherry": "Puducherry", "Uttaranchal": "Uttarakhand",
          "Jammu & Kashmir": "Jammu and Kashmir", "New Delhi": "Delhi"}


def region_of(state: str) -> str:
    return REGION.get(state or "", "")


def _state_in(text: str) -> str:
    low = (text or "").lower()
    for s in _STATE_NAMES:
        if re.search(r"\b" + re.escape(s.lower()) + r"\b", low):
            return _ALIAS.get(s, s)
    return ""


def label_address(text: str) -> Dict[str, str]:
    """{name, address, city, state, pincode} of the delivery address on a Flipkart or Meesho label ('' if unclear)."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    name, body = "", []
    at = next((i for i, ln in enumerate(lines) if re.match(r"(?i)^shipping\s*/\s*customer address", ln)), None)
    if at is not None:  # Flipkart: "Name: X," then the address until "Not for resale."
        for ln in lines[at + 1: at + 12]:
            if re.match(r"(?i)^(not for resale|printed at)", ln):
                break
            if not name and re.match(r"(?i)^name\s*:", ln):
                name = re.sub(r"(?i)^name\s*:\s*", "", ln).strip(" ,")
            elif ln:
                body.append(ln)
    else:
        at = next((i for i, ln in enumerate(lines) if re.match(r"(?i)^customer address\b", ln)), None)
        if at is not None:  # Meesho: the name, then the address until "If undelivered, return to"
            for ln in lines[at + 1: at + 12]:
                if re.match(r"(?i)^(if undelivered|return to|prepaid|cod\b)", ln):
                    break
                if not name and ln:
                    name = ln.strip(" ,")
                elif ln:
                    body.append(ln)
    address = re.sub(r"\s+", " ", " ".join(body)).strip(" ,")
    address = re.sub(r"\s*,\s*", ", ", re.sub(r"(?:\+?91[\s-]?)?\b\d{10}\b", "", address)).strip(" ,")  # never a phone
    pin = re.findall(r"\b(\d{6})\b", address)
    code = re.search(r"\bIN[\s-]*-?\s*([A-Z]{2,4})\s*$", address)  # "IN-WB", "IN- AP", "IN AP", "IN-DNDD"
    state = STATES.get(code.group(1)[:2] if code and code.group(1) not in STATES else (code.group(1) if code else ""), "")
    state = state or _state_in(address)
    city = ""
    last = body[-1] if body else ""
    m = re.match(r"^(.*?)\s*-\s*\d{6}", last)  # Flipkart "Kolkata - 700001, IN-WB"
    if m:
        city = m.group(1)
    else:  # Meesho "Bangalore South, Karnataka, 560103"
        parts = [p.strip() for p in last.split(",") if p.strip()]
        city = parts[0] if len(parts) >= 3 else ""
    city = re.sub(r"(?i)\b(district|subdistrict)\b", "", city).strip(" ,-")
    return {"name": name[:80], "address": address[:400], "city": city[:80], "state": state,
            "pincode": pin[-1] if pin else ""}


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def customer_key(name: str, address: str) -> str:
    """Same customer = same name and same address (spaces, case and punctuation don't count)."""
    n, a = _norm(name), _norm(address)
    return f"{n}|{a}" if n and a else ""


def base_order(order_id: str) -> str:
    """One purchase: Meesho's sub-orders (_1, _2) and Flipkart's OD prefix don't make separate orders."""
    s = re.sub(r"[^A-Za-z0-9_]", "", (order_id or "").upper().replace("-", "_"))
    return re.sub(r"_\d{1,2}$", "", re.sub(r"^OD(?=\d)", "", s))


def return_kind(value: str) -> str:
    """'rto' for a courier return / RTO / undelivered, else 'return'."""
    return "rto" if re.search(r"rto|courier|undeliver|return to origin|lost in transit", value or "", re.I) else "return"


def parse_returns(rows: List[List[str]]) -> List[Dict[str, str]]:
    """A Flipkart or Meesho returns / RTO report (rows of cells, first row the headers) -> [{order_id, kind, reason,
    date}]. Raises ValueError when no order ID column is found."""
    if not rows:
        raise ValueError("The file is empty.")
    head_at = next((i for i, r in enumerate(rows[:10]) if any(re.fullmatch(r"(?i)(sub\s*order\s*(no|number|id)?|order\s*id|suborder\s*(no|number|id)?)", c or "") for c in r)), None)
    if head_at is None:
        raise ValueError("No 'Order ID' or 'Sub Order No' column found. Upload the returns / RTO report as downloaded.")
    heads = [(c or "").strip().lower() for c in rows[head_at]]

    def col(*names: str) -> Optional[int]:
        for n in names:
            for i, h in enumerate(heads):
                if re.fullmatch(n, h):
                    return i
        return None

    oid = col(r"sub\s*order\s*(no|number|id)?", r"suborder\s*(no|number|id)?", r"order\s*id")
    kind = col(r"return\s*type", r"type\s*of\s*return", r"type", r"return\s*category")
    reason = col(r"return\s*reason", r"reason", r"return\s*sub-reason")
    when = col(r"return\s*requested\s*date", r"return\s*created\s*date", r"return\s*date", r"dispatch\s*date", r"created\s*date")
    out, seen = [], set()
    for r in rows[head_at + 1:]:
        cell = lambda i: (r[i] if i is not None and i < len(r) else "") or ""  # noqa: E731
        order_id = cell(oid).strip()
        if not re.search(r"\d{6,}", order_id) or order_id in seen:
            continue
        seen.add(order_id)
        out.append({"order_id": order_id, "kind": return_kind(cell(kind) or cell(reason)),
                    "reason": cell(reason)[:200], "date": cell(when)[:40]})
    return out


def said_bulk(text: str) -> bool:
    """The customer writes about a bulk order: "bulk", "wholesale", "corporate", "thok", or 5 pieces and more ("50 pcs").
    A reseller asking to join, or "03 pcs", is not a bulk order."""
    return bool(_BULK_SAID.search(text or "")) or any(int(n) >= BULK_FROM for n in _PIECES_SAID.findall(text or ""))


def build(labels: Iterable[Dict[str, Any]], orders: Iterable[Dict[str, Any]], returns: Iterable[Dict[str, Any]],
          bulk_phones: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """The customer list. labels: rows of uploaded_labels(); orders: saved orders (WhatsApp details); returns:
    customer_returns rows; bulk_phones: phones of the chats that count as bulk. Each customer: name, phone, address, city, state, region, category, orders, pieces,
    suspicious (bool) and reasons."""
    orders = list(orders)
    details: Dict[str, Dict[str, Any]] = {}  # base order -> the saved order with its details
    for o in orders:
        b = base_order(o.get("order_id") or "")
        if b and (b not in details or (o.get("product_name") or o.get("charm"))):
            details[b] = o
    back: Dict[str, Dict[str, Any]] = {}
    for r in returns:
        back.setdefault(base_order(r.get("order_id") or ""), r)

    people: Dict[str, Dict[str, Any]] = {}
    for lab in labels:
        key = customer_key(lab.get("buyer_name"), lab.get("address")) or f"order|{base_order(lab.get('order_id'))}"
        p = people.setdefault(key, {"key": key, "name": lab.get("buyer_name") or "", "phone": "", "address": lab.get("address") or "",
                                    "city": lab.get("city") or "", "state": lab.get("state") or "", "pincode": lab.get("pincode") or "",
                                    "marketplaces": set(), "orders": {}, "last": None, "source": "label"})
        b = base_order(lab.get("order_id"))
        o = p["orders"].setdefault(b, {"order_id": lab.get("order_id") or b, "pieces": 0, "needs": False, "products": set()})
        o["pieces"] += int(lab.get("qty") or 1)
        # missing details are proof only on a label that was made; one that was only uploaded counts as an order (and its return)
        o["needs"] = o["needs"] or bool(lab.get("needs_custom") and lab.get("made", True))
        if lab.get("product"):
            o["products"].add(lab["product"])
        if lab.get("made", True):
            o.setdefault("uploads", set()).add(lab.get("batch") or b)
        p["marketplaces"].add(lab.get("marketplace") or "")
        seen = lab.get("last_seen")
        p["last"] = seen if p["last"] is None or (seen and seen > p["last"]) else p["last"]
        saved = details.get(b)
        if saved and not p["phone"]:
            p["phone"] = saved.get("customer_phone") or ""

    # customers known only from WhatsApp (name and phone, no label yet): no address, never suspicious
    on_labels = {b for p in people.values() for b in p["orders"]}
    by_phone: Dict[str, Dict[str, Any]] = {}
    for o in orders:
        phone = (o.get("customer_phone") or "").strip()
        b = base_order(o.get("order_id") or "")
        if not phone or b in on_labels:
            continue
        p = by_phone.setdefault(phone, {"key": f"phone|{phone}", "name": o.get("buyer_name") or "", "phone": phone, "address": "",
                                        "city": "", "state": "", "pincode": "", "marketplaces": set(), "orders": {},
                                        "last": None, "source": "whatsapp"})
        p["name"] = p["name"] or o.get("buyer_name") or ""
        q = o.get("quantity") or ""
        pieces = int(q) if str(q).strip().isdigit() else 1
        if b:
            p["orders"].setdefault(b, {"order_id": o.get("order_id"), "pieces": 0, "needs": False, "products": set()})["pieces"] += pieces
        if o.get("channel"):
            p["marketplaces"].add(o["channel"])
        made = o.get("created_at")
        p["last"] = made if p["last"] is None or (made and made > p["last"]) else p["last"]
    people.update(by_phone)

    out, bulk_phones = [], set(bulk_phones)
    for p in people.values():
        bulk = sum(o["pieces"] for o in p["orders"].values()) >= BULK_FROM or p["phone"] in bulk_phones
        reasons: List[str] = []
        matched = not p["key"].startswith(("order|", "phone|"))  # name and address both known
        if matched:
            bare = [b for b, o in p["orders"].items() if o["needs"] and not has_details(details.get(b))]
            uploads = {u for b in bare for u in p["orders"][b].get("uploads", ())}
            if len(uploads) >= SUSPICIOUS_AFTER:
                reasons.append(f"No customisation details in {len(uploads)} separate label uploads ({len(bare)} orders that need a "
                               f"name/charm: {', '.join(p['orders'][b]['order_id'] for b in bare[:6])})")
            came_back = [b for b in p["orders"] if b in back]
            if len(came_back) >= SUSPICIOUS_AFTER:
                kinds = [back[b]["kind"] for b in came_back]
                reasons.append(f"{kinds.count('return')} returns and {kinds.count('rto')} RTO on {len(came_back)} orders "
                               f"({', '.join(p['orders'][b]['order_id'] for b in came_back[:6])})")
        out.append({
            "key": p["key"], "name": p["name"], "phone": p["phone"], "address": p["address"], "city": p["city"],
            "state": p["state"], "pincode": p["pincode"], "region": region_of(p["state"]),
            "category": "bulk" if bulk else "normal", "orders": len(p["orders"]),
            "pieces": sum(o["pieces"] for o in p["orders"].values()),
            "order_ids": [o["order_id"] for o in p["orders"].values()],
            "returns": sum(1 for b in p["orders"] if back.get(b, {}).get("kind") == "return"),
            "rto": sum(1 for b in p["orders"] if back.get(b, {}).get("kind") == "rto"),
            "marketplaces": sorted(m for m in p["marketplaces"] if m), "source": p["source"],
            "last_order": p["last"].isoformat() if hasattr(p["last"], "isoformat") else (p["last"] or ""),
            "suspicious": bool(reasons), "reasons": reasons,
        })
    out.sort(key=lambda c: c["last_order"], reverse=True)
    out.sort(key=lambda c: not c["suspicious"])
    return out


def has_details(order: Optional[Dict[str, Any]]) -> bool:
    return bool(order and ((order.get("product_name") or "").strip() or (order.get("charm") or "").strip()))


def label_warning(customer: Optional[Dict[str, Any]]) -> str:
    """The red bold line printed on the label of a suspicious customer's order, or ''."""
    if not customer or not customer.get("suspicious"):
        return ""
    return "SUSPICIOUS CUSTOMER: " + "; ".join(customer["reasons"])


def label_needs(title: str, items_in, needs) -> Optional[bool]:
    """Does this label's product need a name or charm? None when the product is unknown (no proof either way)."""
    if not title or not items_in(title):
        return None
    n = needs(title)
    return bool(n["name"] or n["charm"])


def match_on_label(people: List[Dict[str, Any]], name: str, address: str) -> Optional[Dict[str, Any]]:
    key = customer_key(name, address)
    return next((p for p in people if key and p["key"] == key), None)


def columns() -> List[Tuple[str, str]]:
    return [("name", "Customer name"), ("phone", "Phone (WhatsApp)"), ("address", "Address"), ("city", "City"),
            ("state", "State"), ("pincode", "Pincode"), ("region", "Region"), ("category", "Category"),
            ("orders", "Orders"), ("pieces", "Pieces"), ("returns", "Returns"), ("rto", "RTO"),
            ("suspicious", "Suspicious"), ("reasons", "Reason"), ("order_ids", "Order IDs"),
            ("marketplaces", "Marketplace"), ("last_order", "Last order")]
