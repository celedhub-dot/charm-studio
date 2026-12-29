import { useEffect, useState } from "react";
import { toast } from "sonner";
import { FileCsv } from "@phosphor-icons/react";
import { api, downloadBlob, errorMessage, filenameFromDisposition, getLabelRecord } from "../lib/api";
import { Button } from "../components/ui/button";
import { RowsSkeleton, Spinner } from "../components/ui/primitives";
import { PageHeader } from "../components/common";
import ProductPhoto from "../components/ProductPhoto";
import LabelDetailsDialog from "../components/LabelDetailsDialog";
import { useSession } from "../lib/session";

const PAGE = 50;
const MARKET = { flipkart: "Flipkart", meesho: "Meesho", amazon: "Amazon" };
const SHOP = { celed: "CELED HUB", meestuffs: "Meestuffs" };
const PAY = { cod: "COD", prepaid: "Prepaid" };
const EMPTY = { q: "", channel: "", shop: "", pay: "", start: "", end: "" };
const dayOf = (d) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const placeOf = (l) => [l.city, l.state, l.pincode].filter((x) => x && !l.address.toLowerCase().includes(x.toLowerCase())).join(", ");

/** Every label uploaded in Label Studio, with all it says and the photo of its SKU. "All details" opens everything on one label. */
export default function LabelDatabase() {
  const [filters, setFilters] = useState(EMPTY);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState(null); // the label whose details are open
  const { me } = useSession();
  const canExport = me?.role !== "employee" || me.permissions?.includes("exports");
  const change = (key, value) => { setOffset(0); setFilters((old) => ({ ...old, [key]: value })); };

  useEffect(() => {
    const stop = new AbortController();
    const timer = setTimeout(() => getLabelRecord({ ...filters, q: filters.q.trim(), limit: PAGE, offset }, stop.signal)
      .then((d) => { setData(d); setError(""); })
      .catch((e) => !stop.signal.aborted && setError(errorMessage(e, "Couldn't read the labels"))), 300);
    return () => { clearTimeout(timer); stop.abort(); };
  }, [filters, offset]);

  const download = async () => {
    setBusy(true);
    try {
      const res = await api.get("/label-record/export.csv", { params: { ...filters, q: filters.q.trim() }, responseType: "blob" });
      downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "label-database.csv"));
      toast.success("CSV ready: all the labels that match the filters");
    } catch (e) { toast.error(errorMessage(e, "Couldn't make the CSV")); } finally { setBusy(false); }
  };

  const input = "mt-1 block w-full rounded-lg border border-line bg-white p-2";
  const choice = (key, name, options) => (
    <label>{name}<select className={input} value={filters[key]} onChange={(e) => change(key, e.target.value)}>
      <option value="">All</option>
      {Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select></label>
  );
  const cell = "px-2.5 py-2";
  return (
    <main>
      <PageHeader title="Label database"
        subtitle={data ? `${data.total.toLocaleString("en-IN")} labels, ${data.today.toLocaleString("en-IN")} uploaded today. Every PDF uploaded in Label Studio is recorded by itself.` : "Every PDF uploaded in Label Studio is recorded by itself."}
        actions={canExport && (
          <Button variant="outline" onClick={download} disabled={busy || !data?.found} data-testid="labels-csv" title="All the labels that match the filters, not only this page">
            {busy ? <Spinner /> : <FileCsv size={18} />} Download CSV
          </Button>
        )} />
      <div className="mb-4 grid gap-3 rounded-xl border border-line bg-white p-4 text-sm sm:grid-cols-2 lg:grid-cols-7">
        <label className="sm:col-span-2">Search<input className={input} value={filters.q} onChange={(e) => change("q", e.target.value)} data-testid="labels-search"
          placeholder="Anything on the label: barcode, order ID, SKU, name, invoice" /></label>
        {choice("channel", "Platform", MARKET)}
        {choice("shop", "Shop", SHOP)}
        {choice("pay", "Payment", PAY)}
        <label>Uploaded from<input type="date" className={input} value={filters.start} max={filters.end || undefined} onChange={(e) => change("start", e.target.value)} /></label>
        <label>Uploaded to<input type="date" className={input} value={filters.end} min={filters.start || undefined} onChange={(e) => change("end", e.target.value)} /></label>
      </div>
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : !data ? <RowsSkeleton rows={8} /> : <>
        <div className="overflow-x-auto rounded-xl border border-line bg-white">
          <table className="w-full text-left text-[13px]" data-testid="labels-table">
            <thead className="bg-cream/60"><tr>
              {["Photo", "SKU", "Barcode number", "Order ID", "Order date", "Platform", "Customer and address", "Customisation", "Uploaded", "Details"].map((h) =>
                <th key={h} className="px-2.5 py-2 text-[11px] font-semibold uppercase tracking-wide text-muted">{h}</th>)}
            </tr></thead>
            <tbody>{data.labels.map((l) => (
              <tr key={`${l.order_id}-${l.code}-${l.day}-${l.sku}`} className="border-t border-line align-top">
                <td className={cell}><ProductPhoto file={l.photo} sku={l.sku} /></td>
                <td className={`${cell} min-w-[150px] max-w-[210px] break-words`}><div className="text-xs font-semibold">{l.sku || "-"}</div>
                  <div className="line-clamp-2 text-xs text-muted" title={l.title}>{l.title}</div>
                  <div className="text-xs">{l.qty} {l.qty === 1 ? "piece" : "pieces"}</div></td>
                <td className={`${cell} font-mono text-xs`}>{l.code || <span className="font-sans text-muted">Not known</span>}</td>
                <td className={`${cell} font-mono text-xs`}>{l.order_id || "-"}</td>
                <td className={`${cell} whitespace-nowrap text-xs`}>{l.order_day ? dayOf(l.order_day) : <span className="text-muted">Not on label</span>}</td>
                <td className={`${cell} text-xs`}>{MARKET[l.channel] || "Other"}<div className="text-muted">{SHOP[l.shop]}</div><div className="text-muted">{PAY[l.pay]}</div></td>
                <td className={`${cell} min-w-[200px] max-w-[300px]`}><div className="font-medium">{l.buyer || "-"}</div>
                  <div className="text-xs text-muted">{[l.address, placeOf(l)].filter(Boolean).join(", ")}</div></td>
                <td className={`${cell} max-w-[200px] text-xs`}>{l.custom || <span className="text-muted">None</span>}</td>
                <td className={`${cell} whitespace-nowrap text-xs`}>{dayOf(l.day)}</td>
                <td className={cell}><Button size="sm" variant="outline" className="whitespace-nowrap" onClick={() => setShown(l)} data-testid="label-all">All details</Button></td>
              </tr>
            ))}</tbody>
          </table>
          {!data.labels.length && <p className="p-4 text-sm text-muted">No label fits these filters.</p>}
        </div>
        <div className="mt-3 flex items-center gap-4 text-sm">
          <Button size="sm" variant="outline" disabled={!offset} onClick={() => setOffset(offset - PAGE)}>Previous</Button>
          <span>Page {offset / PAGE + 1} of {Math.max(1, Math.ceil(data.found / PAGE)).toLocaleString("en-IN")} · {data.found.toLocaleString("en-IN")} labels</span>
          <Button size="sm" variant="outline" disabled={offset + PAGE >= data.found} onClick={() => setOffset(offset + PAGE)}>Next</Button>
        </div>
        {data.nocode > 0 && <p className="mt-3 text-xs text-muted">"Not known": {data.nocode.toLocaleString("en-IN")} labels were uploaded before barcode numbers were kept. Upload a PDF again to fill them in.</p>}
      </>}
      {shown && <LabelDetailsDialog label={shown} onClose={() => setShown(null)} />}
    </main>
  );
}
