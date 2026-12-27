"""Direct order price: the lowest price the team may quote a customer who buys straight from the shop and pays online.

Lowest price = cost of the items (with packing) + the least profit per piece + extra charms/names + shipping by weight.
The costs and the profit live only in the database, put in by the owner. Never write them in this file, and never give
them to the bot or to staff: the code is public.
"""
import io
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional

# Rule (owner, 27 Dec 2026): shipping by the parcel's total weight. Above 1 kg the team types the charge.
WEIGHTS = {"500": ("Below 500 g", 100), "700": ("500 to 700 g", 200), "1000": ("Above 700 g, up to 1 kg", 300), "more": ("Above 1 kg", None)}


SEVERAL = re.compile(r"combo|couple|\bduo\b|(?:pack|set)[\s_-]*of", re.I)


def looks_short(sku: str, parts: Dict[str, float]) -> bool:
    """The SKU's name says combo or pack, but the sheet has one item in it: its cost is probably too low."""
    return sum(parts.values()) <= 1 and bool(SEVERAL.search(sku))


def _number(value: Any) -> Optional[float]:
    """A cell as a number of 0 or more, else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None
    return n if math.isfinite(n) and n >= 0 else None


def parse_costs(data: bytes) -> Dict[str, Any]:
    """The shop's costing sheet: a row starting "SKU" with the item names, the unit prices in the row below, then one row
    per SKU with how many of each item it holds and its packing cost. ValueError says what is wrong with the file."""
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    text = lambda v: " ".join(str(v if v is not None else "").split())  # noqa: E731
    top = next((i for i, r in enumerate(rows[:10]) if r and text(r[0]).casefold() == "sku"), None)
    if top is None or top + 1 >= len(rows):
        raise ValueError("Couldn't find the row that starts with SKU. Upload the costing sheet as it is.")
    names, prices = [text(v) for v in rows[top]], rows[top + 1]
    packing_at = next((i for i, n in enumerate(names) if n.casefold().startswith("packing")), None)
    items, at = [], {}
    for i, name in enumerate(names[1:], 1):
        if name.casefold().startswith(("total", "packing", "listed")):
            continue
        cost, name = _number(prices[i] if i < len(prices) else None), " / ".join(x.strip() for x in name.split("/") if x.strip())
        if name and cost:
            if name.casefold() in {x["name"].casefold() for x in items}:
                raise ValueError(f"The item {name} is in the sheet twice.")
            items.append({"name": name, "cost": cost})
            at[i] = name
    if not items:
        raise ValueError("No unit prices found in the row under the item names.")
    skus: Dict[str, Dict[str, Any]] = {}
    skipped = 0
    for r in rows[top + 2:]:
        sku = text(r[0]) if r else ""
        if not sku:
            continue
        parts = {}
        for i, name in at.items():
            n = _number(r[i]) if i < len(r) else None
            if n:
                parts[name] = n
        if not parts:
            skipped += 1  # nothing filled in: its cost isn't known
            continue
        skus[sku] = {"sku": sku, "parts": parts, "packing": _number(r[packing_at]) if packing_at is not None and packing_at < len(r) else None}
    single = Counter(s["packing"] for s in skus.values() if s["packing"] is not None and sum(s["parts"].values()) == 1)
    return {"items": items, "skus": list(skus.values()), "skipped": skipped, "packing": single.most_common(1)[0][0] if single else 0.0}


def quote(lines: List[Dict[str, Any]], rules: Dict[str, float], *, extras: int, extra_price: int, shipping: int,
          market: Optional[float] = None) -> Dict[str, Any]:
    """lines: [{"cost", "packing", "quantity"}] of one piece each. rules: min_profit (each piece), gst (percent of the cost).
    "public" is for everyone; "private" shows the cost and is only for the owner."""
    pieces = sum(ln["quantity"] for ln in lines)
    cost = sum(ln["cost"] * ln["quantity"] for ln in lines)
    packing = sum(ln["packing"] * ln["quantity"] for ln in lines)
    gst = cost * rules["gst"] / 100
    spent = cost + packing + gst
    items = math.ceil(round(spent + rules["min_profit"] * pieces, 2))
    lowest = items + extras * extra_price + shipping
    public = {"pieces": pieces, "items": items, "extras": extras * extra_price, "shipping": shipping, "lowest": lowest,
              "market": market, "up_to": None, "market_below": False}
    if market is not None:
        public["market_below"] = market < lowest
        public["up_to"] = None if market < lowest else math.floor(market)
    private = {"cost": round(cost, 2), "packing": round(packing, 2), "gst": round(gst, 2), "profit": round(items - spent, 2),
               "profit_at_market": None if market is None else round(market - spent - shipping - extras * extra_price, 2)}
    return {"public": public, "private": private}
