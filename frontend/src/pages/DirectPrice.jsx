import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Calculator, Copy, FloppyDisk, Plus, Trash, UploadSimple, Warning } from "@phosphor-icons/react";
import { PageHeader } from "../components/common";
import SettingsLock from "../components/SettingsLock";
import SettingsCard from "./settings/SettingsCard";
import { Alert, Input, Label, RowsSkeleton, Spinner } from "../components/ui/primitives";
import { Button } from "../components/ui/button";
import { useSession } from "../lib/session";
import { errorMessage, getPriceCosts, getPriceItems, getPriceSkus, importPriceCosts, quoteDirectPrice, savePriceCosts } from "../lib/api";

const rs = (n) => `₹${Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const selectClass = "h-10 w-full rounded-lg border border-line bg-white px-2 text-sm";
const newLine = () => ({ key: Math.random(), kind: "item", name: "", quantity: "1" });
const whole = (v) => /^\d+$/.test(v);

/** A SKU, picked from the costing sheet's list while typing. */
function SkuBox({ value, onPick }) {
  const [text, setText] = useState(value);
  const [found, setFound] = useState([]);
  useEffect(() => {
    if (text === value || text.trim().length < 2) {
      setFound([]);
      return undefined;
    }
    let live = true;
    const wait = setTimeout(() => getPriceSkus(text).then((s) => live && setFound(s)).catch((e) => toast.error(errorMessage(e))), 300);
    return () => {
      live = false;
      clearTimeout(wait);
    };
  }, [text, value]);
  return (
    <div className="relative">
      <Input value={text} placeholder="Type a part of the SKU" aria-label="SKU" data-testid="price-sku"
        onChange={(e) => {
          setText(e.target.value);
          if (value) onPick("");
        }} />
      {found.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded-lg border border-line bg-white shadow-card" data-testid="price-sku-list">
          {found.map((s) => (
            <li key={s}>
              <button type="button" className="w-full break-all px-3 py-2 text-left text-sm hover:bg-sand"
                onClick={() => {
                  setText(s);
                  setFound([]);
                  onPick(s);
                }}>
                {s}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Row({ label, value, strong }) {
  return (
    <div className={`flex justify-between gap-4 py-1.5 text-sm ${strong ? "border-t border-line pt-3 font-heading text-lg font-extrabold text-ink" : "text-muted"}`}>
      <span>{label}</span>
      <span className={strong ? "" : "text-ink"}>{value}</span>
    </div>
  );
}

function Result({ r, lines }) {
  const [typed, setTyped] = useState(String(r.lowest));
  const low = !whole(typed) || Number(typed) < r.lowest;
  const message = [
    "Direct order (online payment only, COD not available)",
    ...lines.map((l) => `${l.kind === "item" ? l.name.split(" / ")[0] : l.name} x ${l.quantity}`),
    ...(r.extras > 0 ? [`Extra charms / names: ${rs(r.extras)}`] : []),
    `Total: ${rs(typed)} (shipping ${rs(r.shipping)} included)`,
  ].join("\n");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message);
      toast.success("Message copied");
    } catch {
      toast.error("Couldn't copy. Select the text and copy it.");
    }
  };
  return (
    <div data-testid="price-result">
      <Row label={`Items (${r.pieces} ${r.pieces === 1 ? "piece" : "pieces"})`} value={rs(r.items)} />
      {r.extras > 0 && <Row label="Extra charms / names" value={rs(r.extras)} />}
      <Row label="Shipping" value={rs(r.shipping)} />
      <Row label="Lowest price" value={<span data-testid="price-lowest">{rs(r.lowest)}</span>} strong />
      {r.up_to !== null && (
        <Alert className="mt-3" data-testid="price-room">
          The market price is {rs(r.market)}. You can quote from {rs(r.lowest)} up to {rs(r.up_to)}.
        </Alert>
      )}
      {r.market_below && (
        <Alert variant="warning" className="mt-3" data-testid="price-market-below">
          The market price ({rs(r.market)}) is lower than our lowest price. It is better to order on Meesho or Flipkart. Don't quote below {rs(r.lowest)}.
        </Alert>
      )}
      {r.owner && (
        <div className="mt-3 rounded-xl border border-line bg-cream/60 px-4 py-2" data-testid="price-owner">
          <p className="pt-1 text-xs font-medium text-muted">Only you see this part</p>
          <Row label="Product cost" value={rs(r.owner.cost)} />
          <Row label="Packing" value={rs(r.owner.packing)} />
          {r.owner.gst > 0 && <Row label="GST" value={rs(r.owner.gst)} />}
          <Row label="Profit at the lowest price" value={rs(r.owner.profit)} />
          {r.owner.profit_at_market !== null && <Row label="Profit at the market price" value={rs(r.owner.profit_at_market)} />}
        </div>
      )}
      <div className="mt-4 space-y-1.5">
        <Label htmlFor="price-quote">Price you will quote (total)</Label>
        <div className="flex gap-2">
          <Input id="price-quote" inputMode="numeric" value={typed} onChange={(e) => setTyped(e.target.value.trim())} data-testid="price-quote" />
          <Button onClick={copy} disabled={low} data-testid="price-copy"><Copy size={16} /> Copy message</Button>
        </div>
        {low && <p className="text-sm text-red-700" data-testid="price-too-low">Not below the lowest price, {rs(r.lowest)}.</p>}
      </div>
      {!low && <pre className="mt-3 whitespace-pre-wrap rounded-xl bg-sand/60 p-3 font-sans text-sm text-ink">{message}</pre>}
    </div>
  );
}

/** Owner only: the costing sheet, the profit, packing and GST. */
function Costs({ onSaved }) {
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");
  const file = useRef(null);
  const show = (d) => setForm({ ...d, min_profit: d.min_profit === null ? "" : String(d.min_profit), packing: String(d.packing), gst: String(d.gst),
    items: d.items.map((i) => ({ ...i, cost: String(i.cost) })) });
  useEffect(() => {
    getPriceCosts().then(show).catch((e) => toast.error(errorMessage(e)));
  }, []);
  if (!form) return <RowsSkeleton rows={3} />;

  const run = async (what, work, done) => {
    setBusy(what);
    try {
      toast.success(done(await work()));
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const upload = (f) => f && run("file", async () => {
    const r = await importPriceCosts(f);
    show(await getPriceCosts());
    return r;
  }, (r) => `${r.items} items and ${r.skus} SKUs saved${r.skipped ? `. ${r.skipped} SKUs have no items filled in and were left out` : ""}`);
  const save = (e) => {
    e.preventDefault();
    run("save", async () => show(await savePriceCosts({ min_profit: Number(form.min_profit), packing: Number(form.packing), gst: Number(form.gst),
      items: form.items.map((i) => ({ name: i.name, cost: Number(i.cost) })) })), () => "Saved");
  };
  const box = (key, label) => (
    <div className="space-y-1.5">
      <Label htmlFor={`cost-${key}`}>{label}</Label>
      <Input id={`cost-${key}`} type="number" min="0" step="any" required value={form[key]} data-testid={`cost-${key}`}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </div>
  );
  return (
    <SettingsCard testId="price-costs" title="Costs and profit (only you)"
      description="Upload your costing sheet (.xlsx), then set the profit. Staff, the developer login and the bot never see these numbers.">
      <input ref={file} type="file" className="hidden" accept=".xlsx" data-testid="cost-file"
        onChange={(e) => {
          upload(e.target.files?.[0]);
          e.target.value = "";
        }} />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Button variant="outline" onClick={() => file.current?.click()} disabled={!!busy} data-testid="cost-upload">
          {busy === "file" ? <Spinner /> : <UploadSimple size={16} />} Upload costing sheet
        </Button>
        <span className="text-sm text-muted">{form.items.length ? `${form.items.length} items and ${form.skus} SKUs saved. A new upload replaces them.` : "Nothing uploaded yet."}</span>
      </div>
      {form.short.length > 0 && (
        <details className="mb-5 rounded-xl border border-terracotta/30 bg-terracotta-50 p-4 text-sm text-terracotta-700" data-testid="cost-short">
          <summary className="cursor-pointer font-medium">{form.short.length} SKUs are named combo or pack, but your sheet has only 1 item in them. They aren't priced until you correct the sheet and upload it again.</summary>
          <p className="mt-2 max-h-60 overflow-auto whitespace-pre-line break-all">{form.short.join("\n")}</p>
        </details>
      )}
      <form onSubmit={save} className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-3">
          {box("min_profit", "Least profit per piece (₹)")}
          {box("packing", "Usual packing per piece (₹)")}
          {box("gst", "GST on cost (%), 0 = none")}
        </div>
        {form.items.length > 0 && (
          <details>
            <summary className="cursor-pointer text-sm font-medium text-ink">Cost of each item</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {form.items.map((it, n) => (
                <label key={it.name} className="flex items-center justify-between gap-3 text-sm">
                  <span>{it.name}</span>
                  <Input type="number" min="0.01" step="any" required className="w-24" value={it.cost}
                    onChange={(e) => setForm({ ...form, items: form.items.map((x, i) => (i === n ? { ...x, cost: e.target.value } : x)) })} />
                </label>
              ))}
            </div>
          </details>
        )}
        <Button type="submit" disabled={!!busy} data-testid="cost-save">{busy === "save" ? <Spinner /> : <FloppyDisk size={16} />} Save</Button>
      </form>
    </SettingsCard>
  );
}

// Direct Order Price: for a customer without an Order ID who pays the shop online.
export default function DirectPrice() {
  const { me } = useSession();
  const [data, setData] = useState(null);
  const [lines, setLines] = useState(() => [newLine()]);
  const [extras, setExtras] = useState("0");
  const [weight, setWeight] = useState("");
  const [shipping, setShipping] = useState("");
  const [market, setMarket] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => getPriceItems().then(setData).catch((e) => toast.error(errorMessage(e))), []);
  useEffect(() => {
    load();
  }, [load]);

  const pieces = lines.reduce((n, l) => n + (whole(l.quantity) ? Number(l.quantity) : 0), 0);
  const change = (work) => (v) => {
    setResult(null); // a changed box: the old price no longer counts
    work(v);
  };
  const setLine = (key, patch) => change(() => setLines((all) => all.map((l) => (l.key === key ? { ...l, ...patch } : l))))();
  const complete = weight && lines.every((l) => l.name && whole(l.quantity) && Number(l.quantity) > 0) && whole(extras) && (weight !== "more" || whole(shipping));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const sent = lines.map((l) => ({ kind: l.kind, name: l.name, quantity: Number(l.quantity) }));
      const r = await quoteDirectPrice({ lines: sent, extras: Number(extras), weight,
        shipping: weight === "more" ? Number(shipping) : null, market: market ? Number(market) : null });
      setResult({ r, lines: sent, id: Date.now() });
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageHeader title="Direct Order Price" subtitle="For a customer without an Order ID who pays us online. COD is not available. Pick the items and the parcel weight to see the lowest price you can quote." />
      {!data ? <RowsSkeleton rows={4} /> : (
        <div className="space-y-6">
          {!data.ready ? (
            <Alert variant="warning" data-testid="price-not-ready">
              {me?.role === "owner" ? "Upload the costing sheet and save the profit below first." : "The owner hasn't set the costs and the profit yet."}
            </Alert>
          ) : (
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <SettingsCard title="Order">
                <form onSubmit={submit} className="space-y-4">
                  {lines.map((l) => (
                    <div key={l.key} className="grid grid-cols-[1fr_auto] gap-2 rounded-xl border border-line p-3" data-testid="price-line">
                      <div className="col-span-2 flex gap-4 text-sm">
                        {[["item", "Item"], ["sku", "SKU / combo"]].map(([id, label]) => (
                          <label key={id} className="flex items-center gap-1.5">
                            <input type="radio" name={`kind-${l.key}`} checked={l.kind === id} onChange={() => setLine(l.key, { kind: id, name: "" })} /> {label}
                          </label>
                        ))}
                        {lines.length > 1 && (
                          <button type="button" className="ml-auto text-muted hover:text-ink" aria-label="Remove this item"
                            onClick={() => change(() => setLines((all) => all.filter((x) => x.key !== l.key)))()}><Trash size={16} /></button>
                        )}
                      </div>
                      {l.kind === "item" ? (
                        <select className={selectClass} aria-label="Item" value={l.name} onChange={(e) => setLine(l.key, { name: e.target.value })} data-testid="price-item">
                          <option value="">Choose an item</option>
                          {data.items.map((n) => <option key={n}>{n}</option>)}
                        </select>
                      ) : <SkuBox value={l.name} onPick={(name) => setLine(l.key, { name })} />}
                      <Input className="w-20" inputMode="numeric" aria-label="Quantity" value={l.quantity} onChange={(e) => setLine(l.key, { quantity: e.target.value.trim() })} data-testid="price-quantity" />
                    </div>
                  ))}
                  <Button type="button" variant="outline" size="sm" onClick={() => change(() => setLines((all) => [...all, newLine()]))()} disabled={lines.length >= 30} data-testid="price-add"><Plus size={14} /> Add another item</Button>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="price-weight">Total parcel weight</Label>
                      <select id="price-weight" className={selectClass} value={weight} onChange={(e) => change(setWeight)(e.target.value)} data-testid="price-weight">
                        <option value="">Choose</option>
                        {data.weights.map((w) => <option key={w.id} value={w.id}>{w.label}{w.charge ? ` (${rs(w.charge)})` : " (type the charge)"}</option>)}
                      </select>
                    </div>
                    {weight === "more" && (
                      <div className="space-y-1.5">
                        <Label htmlFor="price-shipping">Shipping charge (₹)</Label>
                        <Input id="price-shipping" inputMode="numeric" value={shipping} onChange={(e) => change(setShipping)(e.target.value.trim())} data-testid="price-shipping" />
                      </div>
                    )}
                    <div className="space-y-1.5">
                      <Label htmlFor="price-extras">Extra charms / names (₹{data.extra_price} each)</Label>
                      <Input id="price-extras" inputMode="numeric" value={extras} onChange={(e) => change(setExtras)(e.target.value.trim())} data-testid="price-extras" />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="price-market">Total market price (optional)</Label>
                      <Input id="price-market" type="number" min="1" step="any" value={market} onChange={(e) => change(setMarket)(e.target.value)} data-testid="price-market" />
                    </div>
                  </div>
                  <p className="text-xs text-muted">Market price: the total the customer would pay on Meesho or Flipkart for the same items, after the online payment discount.</p>
                  {pieces > 2 && weight === "500" && (
                    <p className="flex items-start gap-2 text-sm text-amber-800" data-testid="price-weight-check"><Warning size={18} className="shrink-0" /> {pieces} pieces: check that the parcel is really below 500 g.</p>
                  )}
                  <Button type="submit" disabled={busy || !complete} data-testid="price-calculate">{busy ? <Spinner /> : <Calculator size={16} />} Show the price</Button>
                </form>
              </SettingsCard>
              <SettingsCard title="Price">
                {result ? <Result key={result.id} r={result.r} lines={result.lines} /> : <p className="text-sm text-muted">Fill in the order, then press "Show the price".</p>}
              </SettingsCard>
            </div>
          )}
          {me?.role === "owner" && <SettingsLock><Costs onSaved={() => { setResult(null); load(); }} /></SettingsLock>}
        </div>
      )}
    </div>
  );
}
