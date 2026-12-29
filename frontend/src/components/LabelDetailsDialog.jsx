import { useEffect, useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "./ui/overlays";
import { RowsSkeleton } from "./ui/primitives";
import { MARKET, SHOP } from "./DayChart";
import ProductPhoto from "./ProductPhoto";
import { errorMessage, getFullLabel } from "../lib/api";

const PAY = { cod: "COD", prepaid: "Prepaid" };
const day = (d) => d && new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

/** All that is on one label: its details, what each barcode and square code reads, and the whole printed text. */
export default function LabelDetailsDialog({ label, onClose }) {
  const [full, setFull] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let on = true;
    getFullLabel(label).then((d) => on && setFull(d)).catch((e) => on && setError(errorMessage(e, "Couldn't read this label")));
    return () => { on = false; };
  }, [label]);
  const place = [label.address, label.city, label.state, label.pincode].filter((x, i, all) => x && !all.slice(0, i).some((y) => y?.toLowerCase().includes(x.toLowerCase()))).join(", ");
  const rows = [
    ["Order ID", label.order_id], ["Barcode number", label.code], ["Platform", MARKET[label.channel]], ["Shop", SHOP[label.shop]], ["Payment", PAY[label.pay]],
    ["Order date", day(label.order_day)], ["SKU", label.sku], ["Product", label.title], ["Quantity", label.qty], ["Customisation", label.custom],
    ["Customer", label.buyer], ["Address", place], ...Object.entries(full?.details || {}), ["Uploaded", day(label.day)], ["PDF file", label.file],
  ].filter(([, v]) => v);
  const title = "mb-2 font-heading text-base font-bold text-ink";
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-4xl content-start overflow-y-auto" data-testid="label-details">
        <DialogHeader>
          <DialogTitle>All details of this label</DialogTitle>
          <DialogDescription>{label.order_id || label.code}</DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        {full && !full.saved && (
          <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            This label was uploaded before all details were saved. Upload its PDF once more in Label Studio and the rest fills in by itself.
          </p>
        )}
        <div className="flex gap-4">
          <ProductPhoto file={label.photo} sku={label.sku} />
          <dl className="grid min-w-0 flex-1 gap-x-6 text-sm sm:grid-cols-2">
            {rows.map(([name, value]) => (
              <div key={name} className="min-w-0 border-b border-line py-1.5"><dt className="text-xs text-muted">{name}</dt><dd className="break-words text-ink">{value}</dd></div>
            ))}
          </dl>
        </div>
        {!full && !error && <RowsSkeleton rows={3} />}
        {full?.codes.length > 0 && (
          <section>
            <h3 className={title}>Barcodes and square codes</h3>
            <ul className="grid gap-1.5">{full.codes.map((c) => <li key={c} className="break-all rounded-lg border border-line bg-cream px-3 py-2 font-mono text-xs">{c}</li>)}</ul>
          </section>
        )}
        {full?.picture && <section><h3 className={title}>The label</h3><img src={full.picture} alt="The label as it was printed" className="w-full max-w-lg rounded-xl border border-line" /></section>}
        {full?.text && <section><h3 className={title}>Everything printed on it</h3><pre className="whitespace-pre-wrap break-words rounded-xl border border-line bg-cream p-3 font-sans text-xs text-ink">{full.text}</pre></section>}
      </DialogContent>
    </Dialog>
  );
}
