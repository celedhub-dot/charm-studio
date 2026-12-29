"""Direct order price (owner, 27 Dec 2026): the team picks the items and the weight and sees the lowest price to quote.
The costs and the profit are the owner's: no other login and never the bot gets them."""
import asyncio
from typing import Any, Dict, List, Literal, Optional

from fastapi import Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

import direct_price
from core import EXTRA_CHARM_PRICE, db
from logins import api, require_session


class PriceLine(BaseModel):
    kind: Literal["item", "sku"]
    name: str = Field(..., min_length=1, max_length=200)
    quantity: int = Field(1, ge=1, le=5000)


class PriceIn(BaseModel):
    lines: List[PriceLine] = Field(..., min_length=1, max_length=30)
    extras: int = Field(0, ge=0, le=5000)  # extra charms and names
    weight: Literal["500", "700", "1000", "more"]
    shipping: Optional[int] = Field(None, ge=0, le=100000)  # typed by the team, only above 1 kg
    market: Optional[float] = Field(None, gt=0, le=10000000, allow_inf_nan=False)  # the same items on the marketplace, paid online


class PriceItemIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    cost: float = Field(..., gt=0, le=100000, allow_inf_nan=False)


class PriceRulesIn(BaseModel):
    min_profit: float = Field(..., ge=0, le=100000, allow_inf_nan=False)
    packing: float = Field(..., ge=0, le=100000, allow_inf_nan=False)
    gst: float = Field(0, ge=0, le=100, allow_inf_nan=False)
    items: List[PriceItemIn] = Field(default_factory=list, max_length=200)


async def price_rules() -> Dict[str, Any]:
    row = await db().fetchrow("SELECT min_profit, packing, gst FROM price_rules WHERE id=1")
    return dict(row) if row else {"min_profit": None, "packing": 0.0, "gst": 0.0}


@api.get("/direct-price/items")
async def direct_price_items():
    """The items to pick from, without their costs."""
    names = [r["name"] for r in await db().fetch("SELECT name FROM price_items ORDER BY position, name")]
    return {"ready": bool(names) and (await price_rules())["min_profit"] is not None, "items": names, "extra_price": EXTRA_CHARM_PRICE,
            "weights": [{"id": k, "label": t, "charge": c} for k, (t, c) in direct_price.WEIGHTS.items()]}


@api.get("/direct-price/skus")
async def direct_price_skus(q: str = ""):
    q = q.strip()[:100]
    if len(q) < 2:
        return {"skus": []}
    rows = await db().fetch("SELECT sku FROM price_skus WHERE position(lower($1) IN lower(sku)) > 0 "
                            "ORDER BY lower(sku) <> lower($1), length(sku), sku LIMIT 20", q)
    return {"skus": [r["sku"] for r in rows]}


@api.post("/direct-price/quote")
async def direct_price_quote(payload: PriceIn, claims: Dict[str, Any] = Depends(require_session)):
    rules = await price_rules()
    if rules["min_profit"] is None:
        raise HTTPException(409, "The owner hasn't set the costs and the profit yet.")
    costs = {r["name"]: r["cost"] for r in await db().fetch("SELECT name, cost FROM price_items")}
    skus = {r["sku"]: r for r in await db().fetch("SELECT sku, parts, packing FROM price_skus WHERE sku = ANY($1::text[])",
                                                  [ln.name for ln in payload.lines if ln.kind == "sku"])}
    lines = []
    for ln in payload.lines:
        if ln.kind == "item":
            if ln.name not in costs:
                raise HTTPException(400, f"No cost is saved for {ln.name}. Ask the owner.")
            cost, packing = costs[ln.name], rules["packing"]
        else:
            row = skus.get(ln.name)
            parts = row["parts"] if row else {}
            if not parts or any(p not in costs for p in parts):
                raise HTTPException(400, f"No cost is saved for the SKU {ln.name}. Ask the owner.")
            if direct_price.looks_short(ln.name, parts):
                raise HTTPException(400, f"{ln.name} looks like a combo, but the costing sheet has only 1 item in it. Pick its items one by one.")
            cost, packing = sum(costs[p] * n for p, n in parts.items()), rules["packing"] if row["packing"] is None else row["packing"]
        lines.append({"cost": cost, "packing": packing, "quantity": ln.quantity})
    charge = direct_price.WEIGHTS[payload.weight][1]
    if charge is None:
        if payload.shipping is None:
            raise HTTPException(400, "Above 1 kg: type the shipping charge.")
        charge = payload.shipping
    got = direct_price.quote(lines, rules, extras=payload.extras, extra_price=EXTRA_CHARM_PRICE, shipping=charge, market=payload.market)
    return {**got["public"], **({"owner": got["private"]} if claims["sub"] == "owner" else {})}


@api.get("/direct-price/costs")
async def direct_price_costs():
    """Owner only: the costs and the profit."""
    skus = await db().fetch("SELECT sku, parts FROM price_skus ORDER BY sku")
    return {**await price_rules(), "skus": len(skus), "short": [r["sku"] for r in skus if direct_price.looks_short(r["sku"], r["parts"])],
            "items": [dict(r) for r in await db().fetch("SELECT name, cost FROM price_items ORDER BY position, name")]}


@api.put("/direct-price/costs")
async def save_direct_price_costs(payload: PriceRulesIn):
    async with db().acquire() as conn, conn.transaction():
        await conn.execute("INSERT INTO price_rules (id, min_profit, packing, gst) VALUES (1,$1,$2,$3) ON CONFLICT (id) DO UPDATE SET "
                           "min_profit=EXCLUDED.min_profit, packing=EXCLUDED.packing, gst=EXCLUDED.gst, updated_at=now()",
                           payload.min_profit, payload.packing, payload.gst)
        await conn.executemany("UPDATE price_items SET cost=$2 WHERE name=$1", [(i.name, i.cost) for i in payload.items])
    return await direct_price_costs()


@api.post("/direct-price/import")
async def import_direct_price_costs(file: UploadFile = File(...)):
    """Owner only: the costing sheet (.xlsx). It replaces every item and SKU cost; the profit and GST stay."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "That file is too big (over 5 MB).")
    try:
        got = await asyncio.to_thread(direct_price.parse_costs, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Couldn't read this file. Upload the costing sheet as .xlsx.")
    async with db().acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM price_skus")
        await conn.execute("DELETE FROM price_items")
        await conn.executemany("INSERT INTO price_items (name, cost, position) VALUES ($1,$2,$3)",
                               [(x["name"], x["cost"], i) for i, x in enumerate(got["items"])])
        await conn.executemany("INSERT INTO price_skus (sku, parts, packing) VALUES ($1,$2::jsonb,$3)",
                               [(s["sku"], s["parts"], s["packing"]) for s in got["skus"]])
        await conn.execute("INSERT INTO price_rules (id, packing) VALUES (1,$1) ON CONFLICT (id) DO UPDATE SET packing=EXCLUDED.packing, updated_at=now()",
                           got["packing"])
    return {"items": len(got["items"]), "skus": len(got["skus"]), "skipped": got["skipped"]}
