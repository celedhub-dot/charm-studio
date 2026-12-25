import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { FileXls, UploadSimple, Warning } from "@phosphor-icons/react";
import { api, errorMessage, downloadBlob, filenameFromDisposition } from "../lib/api";
import { Button } from "../components/ui/button";
import { RowsSkeleton, Spinner } from "../components/ui/primitives";
import { useSession } from "../lib/session";
import { PageHeader } from "../components/common";

const PAGE = 100;
const TABS = [["", "All", "all"], ["normal", "Normal (1–5)", "normal"], ["bulk", "Bulk (6+)", "bulk"], ["suspicious", "Suspicious", "suspicious"]];
const REGIONS = ["North", "South", "East", "West", "Central", "North East", "Unknown"];

export default function CustomerDatabase() {
  const [filters, setFilters] = useState({ q: "", tab: "", region: "", state: "" });
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [reload, setReload] = useState(0);
  const fileRef = useRef(null);
  const { me } = useSession();
  const canExport = me?.role !== "employee" || me.permissions?.includes("exports");
  const canUpload = me?.role !== "employee" || me.permissions?.includes("create");

  const params = () => ({
    q: filters.q, region: filters.region, state: filters.state,
    category: ["normal", "bulk"].includes(filters.tab) ? filters.tab : "",
    suspicious: filters.tab === "suspicious" ? "yes" : "",
  });
  function change(key, value) { setOffset(0); setFilters(old => ({ ...old, [key]: value })); }

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await api.get("/customers", { params: { ...params(), limit: PAGE, offset }, signal: controller.signal });
        setResult(res.data); setError("");
      } catch (e) {
        if (!controller.signal.aborted) setError(errorMessage(e));
      }
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [filters, offset, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  const download = async () => {
    setBusy("export");
    try {
      const res = await api.get("/customers/export.xlsx", { params: params(), responseType: "blob" });
      downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "customer-database.xlsx"));
      toast.success("Excel ready: customers shown, Normal, Bulk, Suspicious and one sheet per region");
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); }
  };
  const upload = async (file) => {
    if (!file) return;
    setBusy("upload");
    try {
      const form = new FormData();
      form.append("file", file);
      const { data } = await api.post("/customers/returns", form);
      toast.success(`${data.saved} returned orders saved (${data.returns} returns, ${data.rto} RTO); ${data.on_labels} of them are on uploaded labels`);
      setReload(n => n + 1);
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); if (fileRef.current) fileRef.current.value = ""; }
  };

  const input = "block mt-1 w-full rounded-lg border border-line bg-white p-2";
  const counts = result?.counts || {};
  return <main>
    <PageHeader
      title="Customer Database"
      subtitle="Customers from the shipping labels (name, address, state) with their WhatsApp phone. Normal, Bulk and Suspicious."
      actions={<>
        {canUpload && <>
          <input ref={fileRef} type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={e => upload(e.target.files?.[0])} />
          <Button variant="outline" onClick={() => fileRef.current?.click()} disabled={!!busy}
            title="Upload the Flipkart / Meesho returns or RTO report. Returns are the proof for the suspicious rule.">
            {busy === "upload" ? <Spinner /> : <UploadSimple size={18} />} Upload returns / RTO report
          </Button>
        </>}
        {canExport && <Button variant="outline" onClick={download} disabled={!!busy}
          title="Excel file: the customers shown, plus sheets for Normal, Bulk, Suspicious and each region">
          {busy === "export" ? <Spinner /> : <FileXls size={18} />} Download Excel
        </Button>}
      </>}
    />
    <div className="mb-4 flex flex-wrap gap-2">
      {TABS.map(([key, label, count]) => <button key={key} onClick={() => change("tab", key)}
        className={"rounded-full border px-4 py-1.5 text-sm " + (filters.tab === key
          ? (key === "suspicious" ? "border-red-700 bg-red-700 text-white" : "border-forest bg-forest text-white")
          : "border-line bg-white")}>
        {label}{counts[count] != null ? ` (${counts[count].toLocaleString()})` : ""}
      </button>)}
    </div>
    <div className="mb-4 grid gap-3 rounded-xl border border-line bg-white p-4 sm:grid-cols-3">
      <label>Search<input className={input} value={filters.q} placeholder="Name, phone, order ID, city" onChange={e => change("q", e.target.value)} /></label>
      <label>Region<select className={input} value={filters.region} onChange={e => change("region", e.target.value)}>
        <option value="">All regions</option>
        {REGIONS.map(r => <option key={r} value={r}>{r}{result?.regions?.[r] ? ` (${result.regions[r]})` : ""}</option>)}
      </select></label>
      <label>State<select className={input} value={filters.state} onChange={e => change("state", e.target.value)}>
        <option value="">All states</option>
        {(result?.states || []).map(s => <option key={s} value={s}>{s}</option>)}
      </select></label>
    </div>
    {result && !result.returns_on_file && <p className="mb-3 text-sm text-muted">
      No returns / RTO report uploaded yet, so nobody is marked for returns. Customers are marked only with proof.</p>}
    {error ? <p role="alert">{error}</p> : !result ? <RowsSkeleton rows={10} /> : <>
      <div className="overflow-x-auto rounded-xl border border-line bg-white">
        <table className="w-full table-auto text-left text-[13px]"><thead className="bg-cream/60"><tr>
          {["Customer", "Address", "State / Region", "Type", "Orders", "Returns / RTO", "Suspicious"].map(h =>
            <th key={h} className="px-2.5 py-2 text-[11px] font-semibold uppercase tracking-wide text-muted">{h}</th>)}
        </tr></thead><tbody>{result.customers.map(c => <tr key={c.key} className={"border-t border-line align-top" + (c.suspicious ? " bg-red-50" : "")}>
          <td className="max-w-[190px] px-2.5 py-2">
            <div className={"font-medium " + (c.suspicious ? "text-red-700" : "")}>{c.name || "—"}</div>
            <div className="font-mono text-xs text-muted">{c.phone ? `+${c.phone}` : "No WhatsApp number"}</div>
            {c.source === "whatsapp" && <div className="text-[11px] text-muted">From WhatsApp only</div>}
          </td>
          <td className="max-w-[280px] px-2.5 py-2 text-xs">{c.address || <span className="text-muted">No address yet</span>}</td>
          <td className="px-2.5 py-2 text-xs">{c.state || "—"}{c.pincode && ` ${c.pincode}`}<div className="text-muted">{c.region || "Unknown"}</div></td>
          <td className="px-2.5 py-2">{c.category === "bulk"
            ? <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">Bulk</span>
            : <span className="rounded-full bg-cream px-2 py-0.5 text-xs">Normal</span>}</td>
          <td className="px-2.5 py-2 text-xs"><div>{c.orders} orders · {c.pieces} pcs</div>
            <div className="max-w-[170px] truncate font-mono text-[11px] text-muted" title={c.order_ids.join(", ")}>{c.order_ids.join(", ")}</div></td>
          <td className="px-2.5 py-2 text-xs tabular-nums">{c.returns} / {c.rto}</td>
          <td className="max-w-[300px] px-2.5 py-2 text-xs">{c.suspicious
            ? <div className="font-bold text-red-700"><Warning size={14} className="mr-1 inline" />{c.reasons.join("; ")}</div>
            : <span className="text-muted">No</span>}</td>
        </tr>)}</tbody></table>
        {!result.customers.length && <p className="p-4">No matching customers.</p>}
      </div>
      <div className="mt-3 flex items-center gap-4">
        <button disabled={!offset} onClick={() => setOffset(offset - PAGE)}>Previous</button>
        <span>Page {offset / PAGE + 1} of {Math.max(1, Math.ceil(result.total / PAGE))} · {result.total.toLocaleString()} customers</span>
        <button disabled={offset + PAGE >= result.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
      </div>
    </>}
  </main>;
}
