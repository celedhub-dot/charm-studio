"""The Database page: every customer, the Excel export and the list of returns."""
import io
import re
from typing import Any, Dict, List

from fastapi import File, HTTPException, UploadFile
from fastapi.responses import Response

import catalogue as cat
import customers
from core import db
from logins import api
from order_ids import shop_today
from all_labels import uploaded_labels
from customer_list import _customers, customer_list, shown_customers


def pick_customers(people: List[Dict[str, Any]], q: str = "", category: str = "", suspicious: str = "", region: str = "",
                   state: str = "") -> List[Dict[str, Any]]:
    q = " ".join((q or "").lower().split())
    digits = re.sub(r"\D", "", q)
    out = []
    for p in people:
        if category in ("normal", "bulk") and p["category"] != category:
            continue
        if suspicious == "yes" and not p["suspicious"] or suspicious == "no" and p["suspicious"]:
            continue
        if region and (p["region"] or "Unknown") != region or state and p["state"] != state:
            continue
        if q and not (q in f"{p['name']} {p['address']} {p['city']} {p['state']} {' '.join(p['order_ids'])}".lower()
                      or (len(digits) >= 5 and (digits in p["phone"] or any(digits in re.sub(r"\D", "", x) for x in p["order_ids"])))):
            continue
        out.append(p)
    return out


@api.get("/customers")
async def customer_database(q: str = "", category: str = "", suspicious: str = "", region: str = "", state: str = "",
                            limit: int = 100, offset: int = 0):
    people = await shown_customers()
    picked = pick_customers(people, q, category, suspicious, region, state)
    regions: Dict[str, int] = {}
    for p in people:
        regions[p["region"] or "Unknown"] = regions.get(p["region"] or "Unknown", 0) + 1
    return {
        "total": len(picked),
        "counts": {"all": len(people), "normal": sum(p["category"] == "normal" for p in people),
                   "bulk": sum(p["category"] == "bulk" for p in people), "suspicious": sum(p["suspicious"] for p in people)},
        "regions": regions, "states": sorted({p["state"] for p in people if p["state"]}),
        "returns_on_file": await db().fetchval("SELECT count(*) FROM customer_returns"),
        "customers": picked[max(0, offset): max(0, offset) + max(1, min(limit, 500))],
    }


@api.get("/customers/export.xlsx")
async def export_customer_database(q: str = "", category: str = "", suspicious: str = "", region: str = "", state: str = ""):
    """One Excel file: the customers shown (page filters), then a sheet each for Normal, Bulk, Suspicious and every region."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    people = await customer_list()
    cols = customers.columns()
    sheets = [("Customers", pick_customers(people, q, category, suspicious, region, state)),
              ("Normal (1-4)", [p for p in people if p["category"] == "normal"]),
              ("Bulk (5+)", [p for p in people if p["category"] == "bulk"]),
              ("Suspicious", [p for p in people if p["suspicious"]])]
    sheets += [(f"Region - {r}", sorted([p for p in people if (p["region"] or "Unknown") == r], key=lambda p: (p["state"], p["city"])))
               for r in customers.REGIONS + ["Unknown"]]
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    head_font, head_fill, red = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2D4A22"), Font(bold=True, color="C0392B")
    for title, rows in sheets:
        if not rows and title.startswith("Region"):
            continue
        ws = wb.create_sheet(title[:31])
        ws.append([label for _, label in cols])
        for cell in ws[1]:
            cell.font, cell.fill = head_font, head_fill
        for p in rows:
            vals = []
            for k, _ in cols:
                v = p[k]
                v = ", ".join(v) if isinstance(v, list) and k != "reasons" else "; ".join(v) if isinstance(v, list) else v
                v = ("Yes" if v else "No") if k == "suspicious" else ("Bulk" if v == "bulk" else "Normal") if k == "category" else v
                vals.append(f"+{v}" if k == "phone" and v else v)
            ws.append(vals)
            if p["suspicious"]:
                for cell in ws[ws.max_row]:
                    cell.font = red
        for i, (k, _) in enumerate(cols, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = {"address": 45, "reasons": 50, "order_ids": 30, "name": 22}.get(k, 14)
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.number_format = "@"
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return Response(content=buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="customer-database-{shop_today().isoformat()}.xlsx"'})


@api.post("/customers/returns")
async def upload_customer_returns(file: UploadFile = File(...)):
    """A Flipkart / Meesho returns or RTO report: each order that came back is kept as proof for the suspicious rule."""
    data = await file.read()
    name = (file.filename or "").lower()
    try:
        if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or name.endswith(".xls"):
            rows = cat._rows_xls(data)
        elif data[:2] == b"PK" or name.endswith((".xlsx", ".xlsm")):
            rows = cat._rows_xlsx(data)
        else:
            rows = cat._rows_csv(data)
        found = customers.parse_returns(rows)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Could not read this file. Upload the returns / RTO report as an Excel or CSV file.")
    if found:
        await db().executemany(
            "INSERT INTO customer_returns (order_id, kind, reason, returned, source) VALUES ($1,$2,$3,$4,$5) "
            "ON CONFLICT (order_id) DO UPDATE SET kind=EXCLUDED.kind, reason=EXCLUDED.reason, returned=EXCLUDED.returned",
            [(r["order_id"], r["kind"], r["reason"], r["date"], (file.filename or "")[:120]) for r in found])
    _customers["people"] = None  # the page shows the new returns straight away
    keys = {customers.base_order(r["order_id"]) for r in found}
    on_labels = sum(1 for r in await uploaded_labels() if customers.base_order(r["order_id"]) in keys)
    return {"saved": len(found), "rto": sum(r["kind"] == "rto" for r in found), "returns": sum(r["kind"] == "return" for r in found),
            "on_labels": on_labels}
