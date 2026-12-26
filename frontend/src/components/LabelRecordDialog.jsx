import { useEffect, useState } from "react";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "./ui/overlays";
import { Input, RowsSkeleton } from "./ui/primitives";
import ProductPhoto from "./ProductPhoto";
import { errorMessage, getLabelRecord } from "../lib/api";

const PAGE = 50;
const MARKET = { meesho: "Meesho", flipkart: "Flipkart", amazon: "Amazon" };
const SHOP = { celed: "CELED HUB", meestuffs: "Meestuffs" };
const dayOf = (d) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const PAY = { cod: "COD", prepaid: "Prepaid" };

/** The uploaded labels of one SKU, or of all SKUs (of = {}), newest first. */
export default function LabelRecordDialog({ of, onClose }) {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    const t = setTimeout(() => { setQ(typed.trim()); setOffset(0); }, 350);
    return () => clearTimeout(t);
  }, [typed]);
  useEffect(() => {
    const stop = new AbortController();
    getLabelRecord({ q, sku: of.sku || "", channel: of.channel || "", limit: PAGE, offset }, stop.signal)
      .then((d) => { setData(d); setError(""); })
      .catch((e) => !stop.signal.aborted && setError(errorMessage(e, "Couldn't read the labels")));
    return () => stop.abort();
  }, [q, offset, of.sku, of.channel]);

  const head = "px-2.5 py-2 text-left text-[11px] font-semibold uppercase tracking-wide text-muted";
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-6xl overflow-y-auto" data-testid="label-record">
        <DialogHeader>
          <DialogTitle>{of.sku ? `Labels of ${of.sku}` : "All uploaded labels"}</DialogTitle>
          <DialogDescription>
            {data ? `${data.found.toLocaleString("en-IN")} labels` : "Reading the labels"}. Every PDF uploaded in Label Studio is recorded here by itself.
          </DialogDescription>
        </DialogHeader>
        <div className="flex items-center gap-3">
          {of.sku && <ProductPhoto file={of.photo} sku={of.sku} />}
          <div className="relative flex-1">
            <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input value={typed} onChange={(e) => setTyped(e.target.value)} className="pl-9" aria-label="Search labels"
              placeholder="Barcode number, order ID, SKU, customer or name" data-testid="label-record-search" />
          </div>
        </div>
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : !data ? <RowsSkeleton rows={6} /> : !data.labels.length ? (
          <p className="py-4 text-sm text-muted">No label fits this search.</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-[13px]">
              <thead className="bg-cream/60"><tr>
                {!of.sku && <th className={head}>Photo</th>}
                {["Barcode number", "Order ID", ...(of.sku ? [] : ["SKU"]), "Customisation", "Customer", "Shop", "Uploaded"].map((h) => <th key={h} className={head}>{h}</th>)}
              </tr></thead>
              <tbody>
                {data.labels.map((l) => (
                  <tr key={`${l.order_id}-${l.code}-${l.day}`} className="border-t border-line align-top">
                    {!of.sku && <td className="px-2.5 py-2"><ProductPhoto file={l.photo} sku={l.sku} /></td>}
                    <td className="px-2.5 py-2 font-mono text-xs">{l.code || <span className="font-sans text-muted">Not known</span>}</td>
                    <td className="px-2.5 py-2 font-mono text-xs">{l.order_id || "-"}</td>
                    {!of.sku && <td className="max-w-[170px] break-words px-2.5 py-2 text-xs font-medium">{l.sku || "-"}</td>}
                    <td className="max-w-[220px] px-2.5 py-2">{l.custom || <span className="text-muted">None</span>}{l.qty > 1 && <div className="text-xs text-muted">{l.qty} pieces</div>}</td>
                    <td className="max-w-[260px] px-2.5 py-2"><div className="font-medium">{l.buyer || "-"}</div><div className="text-xs text-muted">{l.address || [l.city, l.state, l.pincode].filter(Boolean).join(", ")}</div></td>
                    <td className="px-2.5 py-2 text-xs">{MARKET[l.channel] || "Other"}<div className="text-muted">{[SHOP[l.shop], PAY[l.pay]].filter(Boolean).join(", ")}</div></td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-xs">{dayOf(l.day)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.found > PAGE && (
          <div className="flex items-center gap-3 text-sm">
            <Button size="sm" variant="outline" disabled={!offset} onClick={() => setOffset(offset - PAGE)}>Previous</Button>
            <span>Page {offset / PAGE + 1} of {Math.ceil(data.found / PAGE).toLocaleString("en-IN")}</span>
            <Button size="sm" variant="outline" disabled={offset + PAGE >= data.found} onClick={() => setOffset(offset + PAGE)}>Next</Button>
          </div>
        )}
        {data?.labels.some((l) => !l.code) && <p className="text-xs text-muted">"Not known": this label was uploaded before barcode numbers were kept. Upload its PDF again to fill it in.</p>}
      </DialogContent>
    </Dialog>
  );
}
