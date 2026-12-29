"""Packets that left and came back (owner, 29 Dec 2026): dispatched, and return / RTO, for each shop on each marketplace, and the
labels whose packet was not scanned out yet ("Pending for dispatch"). A packet is scanned on the Scan to Chat page, or in the
CELED Business OS, which sends its scans here. One that is scanned in both counts once."""
import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

from core import db
from label_record import label_details, load_photos
from order_ids import shop_today

WAYS = {"sent": "out", "cancelled": "out", "rto": "back", "return": "back", "back": "back"}
DAYS = 7
SHOPS = ("celed", "meestuffs", "unknown")
MARKETS = ("flipkart", "meesho", "amazon", "unknown")
NUMBERS = ("labels", "pending", "sent", "rto", "return", "back")

# the label of a packet, when it is in the Label Database
_LABEL = ("LEFT JOIN LATERAL (SELECT * FROM label_record l WHERE l.code = p.code OR l.order_key = p.code "
          "ORDER BY (l.code = p.code) DESC, l.last_seen DESC LIMIT 1) r ON true ")
# one row for each packet that a label was uploaded for since $1. open: it was not scanned out, and labels count from $2 on.
# A page on which neither an order ID nor a barcode number could be read can't be scanned, so it isn't here.
_UPLOADED = """
WITH packet AS (
  SELECT DISTINCT ON (COALESCE(NULLIF(code, ''), order_key)) COALESCE(NULLIF(code, ''), order_key) AS id, order_key, code, channel, shop, first_seen,
         (first_seen AT TIME ZONE 'Asia/Kolkata')::date AS day
  FROM label_record WHERE first_seen >= ($1::date::timestamp AT TIME ZONE 'Asia/Kolkata') AND order_key NOT LIKE 'page:%'
  ORDER BY 1, first_seen),
open AS (SELECT packet.*, day >= $2::date AND NOT EXISTS (
  SELECT 1 FROM packet_scans s WHERE s.way = 'out' AND s.code IN (packet.id, packet.order_key)) AS pending FROM packet)
"""


def _spot(channel: str, shop: str) -> tuple:
    return (shop if shop in SHOPS else "unknown", channel if channel in MARKETS else "unknown")


async def _start() -> Optional[date]:
    """The day of the first packet scanned out. Labels from before can't be compared with anything."""
    return await db().fetchval("SELECT min(day) FROM packet_scans WHERE kind = 'sent'")


async def counts() -> Dict[str, Any]:
    today = shop_today()
    since, start = today - timedelta(days=DAYS - 1), await _start()
    days = {since + timedelta(days=n): {s: {m: dict.fromkeys(NUMBERS, 0) for m in MARKETS} for s in SHOPS} for n in range(DAYS)}
    for r in await db().fetch(_UPLOADED + "SELECT day, channel, shop, count(*) AS n, count(*) FILTER (WHERE pending) AS open FROM open GROUP BY 1, 2, 3",
                              since, start or date.max):
        shop, market = _spot(r["channel"], r["shop"])
        if r["day"] in days:
            days[r["day"]][shop][market]["labels"] += r["n"]
            days[r["day"]][shop][market]["pending"] += r["open"]
    for r in await db().fetch("SELECT p.day, p.kind, COALESCE(NULLIF(r.channel, ''), p.channel) AS channel, COALESCE(NULLIF(r.shop, ''), p.shop) AS shop, "
                              f"count(*) AS n FROM packet_scans p {_LABEL}WHERE p.day >= $1 AND p.kind <> 'cancelled' GROUP BY 1, 2, 3, 4", since):
        shop, market = _spot(r["channel"], r["shop"])
        if r["day"] in days:
            days[r["day"]][shop][market][r["kind"]] += r["n"]
    return {"start": start.isoformat() if start else "", "today": today.isoformat(),
            "days": [{"date": d.isoformat(), "shop_markets": v} for d, v in days.items()]}


def _slim(label: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in label.items() if k not in ("address", "city", "state", "pincode", "file")}


async def pending(day: Optional[date], shop: str, market: str, limit: int, offset: int) -> Dict[str, Any]:
    """The labels behind a Pending number, the oldest first."""
    await load_photos()
    start = await _start()
    args: List[Any] = [day or shop_today() - timedelta(days=DAYS - 1), start or date.max]
    where = "WHERE pending"
    for value, cond in ((day, "day = ${}::date"), (shop, "COALESCE(NULLIF(shop, ''), 'unknown') = ${}"), (market, "COALESCE(NULLIF(channel, ''), 'unknown') = ${}")):
        if value:
            args.append(value)
            where += " AND " + cond.format(len(args))
    total = await db().fetchval(f"{_UPLOADED}SELECT count(*) FROM open {where}", *args)
    rows = await db().fetch(f"{_UPLOADED}SELECT r.* FROM (SELECT * FROM open {where} ORDER BY first_seen, id LIMIT {limit} OFFSET {offset}) o "
                            "JOIN label_record r ON r.order_key = o.order_key AND r.code = o.code ORDER BY r.first_seen, o.id", *args)
    return {"total": total, "labels": [_slim(x) for x in await label_details(rows)]}


async def packet_rows(code: str = "") -> List[Dict[str, Any]]:
    """The packets scanned today, the last one first, or one packet."""
    await load_photos()
    rows = await db().fetch("SELECT p.code AS scanned, p.way, p.kind, p.channel AS p_channel, p.shop AS p_shop, p.day AS p_day, p.at AS p_at, r.* "
                            f"FROM packet_scans p {_LABEL}WHERE " + ("p.code = $1" if code else "p.day = $1") + " ORDER BY p.at DESC LIMIT 300", code or shop_today())
    labels = iter(await label_details([r for r in rows if r["order_key"] is not None]))
    out = []
    for r in rows:
        label = _slim(next(labels)) if r["order_key"] is not None else None
        out.append({"scanned": r["scanned"], "way": r["way"], "kind": r["kind"], "day": r["p_day"].isoformat(), "at": r["p_at"].isoformat(), "label": label,
                    "channel": (label or {}).get("channel") or r["p_channel"], "shop": (label or {}).get("shop") or r["p_shop"]})
    return out


async def take_packets(found: Iterable[Any]) -> int:
    """Scans of the CELED Business OS: [code, kind, marketplace, day]. What was scanned here stays as it is, only a label marked here
    as cancelled counts as sent when its packet left all the same."""
    found, rows, today = list(found), {}, shop_today()
    said = [str(x[0] or "").strip().upper() for x in found]
    own: Dict[str, str] = {}  # the OS may name a packet by its order ID, this app by its barcode number
    for r in await db().fetch("SELECT order_key, code FROM label_record WHERE order_key = ANY($1::text[])", said):
        own[r["order_key"]] = r["code"] or own.get(r["order_key"]) or r["order_key"]
    for code, kind, channel, day in found:
        code = re.sub(r"\s", "", str(code or "")).upper()
        code = own.get(code, code)
        try:
            when = date.fromisoformat(str(day)[:10])
        except ValueError:
            continue
        if kind in WAYS and kind != "cancelled" and re.fullmatch(r"[A-Z0-9_./-]{5,60}", code) and when <= today:
            rows[(code, WAYS[kind])] = (code, WAYS[kind], kind, channel if channel in MARKETS[:3] else "", when)
    if rows:
        await db().executemany(
            "INSERT INTO packet_scans (code, way, kind, channel, day, at, who) VALUES ($1, $2, $3, $4, $5::date, ($5::date + time '12:00') AT TIME ZONE 'Asia/Kolkata', 'os') "
            "ON CONFLICT (code, way) DO UPDATE SET kind = EXCLUDED.kind, day = EXCLUDED.day, who = 'os' "
            "WHERE packet_scans.kind = 'cancelled' OR (packet_scans.who = 'os' AND packet_scans.kind <> EXCLUDED.kind)", list(rows.values()))
    return len(rows)
