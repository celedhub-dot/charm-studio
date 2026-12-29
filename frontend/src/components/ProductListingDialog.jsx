import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { FloppyDisk, PencilSimple } from "@phosphor-icons/react";
import { getItemColours, getProductNames, getListings, saveListing, errorMessage } from "../lib/api";
import { NewItemFields } from "./NewItemForm";
import { ColourList, ItemColourDialog } from "./ItemColours";
import { Input, Label, Spinner } from "./ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter, SimpleSelect } from "./ui/overlays";
import { Button } from "./ui/button";

const KINDS = [
  { value: "1", label: "Single product" },
  ...[2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => ({ value: String(n), label: `Combo of ${n} items` })),
  { value: "new", label: "New item (not in the list)" },
];
const MARKETS = [
  { value: "meesho", label: "Meesho" },
  { value: "flipkart", label: "Flipkart" },
  { value: "amazon", label: "Amazon" },
];
const EMPTY = { sku: "", marketplace: "meesho", shop: "", title: "", product_id: "" };

// Add a new SKU, or change what an existing SKU holds, by the shop's product names (MK Wallet, 3 Fold Clutch...).
// The label box prints these names with each product's own name and charm.
// `initial` ({sku, marketplace, title}) opens it filled in, e.g. for an SKU found on a label; `onSaved` runs after a save.
export default function ProductListingDialog({ open, onOpenChange, initial = null, onSaved, colours: given = null, onColours }) {
  const [names, setNames] = useState([]);
  const [shops, setShops] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [kind, setKind] = useState("1");
  const [picks, setPicks] = useState([""]);
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editItem, setEditItem] = useState(null);
  const [loaded, setLoaded] = useState(null); // items with their colours, when the page doesn't have them already
  const colours = loaded || given;
  const setColours = (d) => {
    setLoaded(d);
    onColours?.(d);
  };
  const itemOf = (name) => colours?.items.find((i) => i.name === name);

  const loadNames = () =>
    getProductNames()
      .then((d) => setNames(d.names))
      .catch((e) => toast.error(errorMessage(e)));

  useEffect(() => {
    if (!open) return;
    const start = { ...EMPTY, ...(initial || {}) };
    setForm(start);
    setKind("1");
    setPicks([""]);
    setFound(null);
    loadNames();
    setLoaded(null);
    if (!given) getItemColours().then(setLoaded).catch((e) => toast.error(errorMessage(e)));
    if (start.sku) lookUp(start.sku, start.marketplace, start.title);
    getListings("")
      .then((d) => setShops(d.shops || []))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const nameOptions = useMemo(() => names.map((n) => ({ value: n.name, label: `${n.name}${n.engraved ? "" : " (no name)"}` })), [names]);
  const shopNames = useMemo(() => [...new Set(shops.filter((s) => s.marketplace === form.marketplace).map((s) => s.shop))], [shops, form.marketplace]);

  const setCount = (v) => {
    setKind(v);
    if (v !== "new") {
      const n = Number(v);
      setPicks((p) => Array.from({ length: n }, (_, i) => p[i] || ""));
    }
  };

  // an SKU that is already saved: show what it holds now and fill the form
  const lookUp = async (skuArg, marketArg, titleArg = "") => {
    const sku = (typeof skuArg === "string" ? skuArg : form.sku).trim();
    // opened for one marketplace's SKU, such as one of a label: it stays that marketplace's, also when the SKU box is left again
    const asked = !initial?.marketplace ? "" : typeof skuArg === "string" ? marketArg : form.marketplace;
    const market = asked || form.marketplace;
    if (!sku) return;
    try {
      const d = await getListings(sku);
      const own = d.listings.filter((l) => l.sku.toLowerCase() === sku.toLowerCase());
      const hit = own.find((l) => l.marketplace === market) || own[0];
      const elsewhere = Boolean(hit && asked && hit.marketplace !== asked); // only its products are taken over: this one is saved on its own
      setFound(hit && !elsewhere ? hit : null);
      if (elsewhere) setForm((f) => ({ ...f, shop: f.shop || hit.shop }));
      else if (hit) setForm({ sku: hit.sku, marketplace: hit.marketplace, shop: hit.shop, title: titleArg && !hit.title ? titleArg : "", product_id: hit.product_id });
      if (hit) {
        const list = [];
        (hit.products_fixed || "").split(",").map((s) => s.trim()).filter(Boolean).forEach((p) => {
          const m = p.match(/^(\d{1,2})\s+(.+)$/);
          const [n, name] = m ? [Number(m[1]), m[2]] : [1, p];
          for (let i = 0; i < n; i++) list.push(name);
        });
        if (list.length) {
          setKind(String(Math.min(list.length, 10)));
          setPicks(list.slice(0, 10));
        }
      }
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const addedItem = async (d) => {
    await loadNames();
    getItemColours().then(setColours).catch(() => {});
    setKind("1");
    setPicks([d.name]);
  };

  const save = async () => {
    if (!form.sku.trim() || !form.shop.trim()) return toast.error("Fill in the SKU and the shop.");
    if (picks.some((p) => !p)) return toast.error("Choose a product for every item.");
    const counts = [];
    picks.forEach((p) => {
      const have = counts.find((c) => c.name === p);
      if (have) have.count += 1;
      else counts.push({ name: p, count: 1 });
    });
    setBusy(true);
    try {
      const d = await saveListing({ ...form, products: counts });
      toast.success(`${d.sku} saved: ${d.products_fixed}`);
      onSaved?.(d);
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl" data-testid="listing-dialog">
        <DialogHeader>
          <DialogTitle>New SKU / product</DialogTitle>
          <DialogDescription>Say what the SKU holds by product name. Labels print each product with its own name and charm.</DialogDescription>
        </DialogHeader>
        <div className="grid max-h-[65vh] gap-4 overflow-y-auto py-2 pr-1">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="listing-sku">SKU</Label>
              <Input id="listing-sku" data-testid="listing-sku" value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })} onBlur={() => lookUp()} />
            </div>
            <div className="space-y-1.5">
              <Label>Marketplace</Label>
              <SimpleSelect value={form.marketplace} onValueChange={(v) => setForm({ ...form, marketplace: v, product_id: found?.marketplace === v ? found.product_id : "" })} options={MARKETS} testId="listing-market" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="listing-shop">Shop</Label>
              <Input id="listing-shop" list="listing-shops" data-testid="listing-shop" value={form.shop} onChange={(e) => setForm({ ...form, shop: e.target.value })} />
              <datalist id="listing-shops">
                {shopNames.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="listing-title">Title / description (optional)</Label>
              <Input id="listing-title" data-testid="listing-title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </div>
          </div>
          {found && found.marketplace === form.marketplace && (
            <p className="rounded-lg bg-forest-50 px-3 py-2 text-xs text-forest" data-testid="listing-found">
              Already saved: {found.products_fixed || found.reads_as || "nothing set"}. Saving changes it.
            </p>
          )}
          <div className="space-y-1.5">
            <Label>What it is</Label>
            <SimpleSelect value={kind} onValueChange={setCount} options={KINDS} testId="listing-kind" />
          </div>
          {kind === "new" ? (
            <NewItemFields compact onAdded={addedItem} colours={colours} onColours={setColours} />
          ) : (
            <div className="grid gap-2">
              {picks.map((p, i) => (
                <div key={i} className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="w-14 shrink-0 text-xs text-muted">Item {i + 1}</span>
                  <SimpleSelect
                    value={p}
                    onValueChange={(v) => setPicks(picks.map((x, k) => (k === i ? v : x)))}
                    options={nameOptions}
                    placeholder="Choose product"
                    testId={`listing-item-${i}`}
                  />
                </div>
                {itemOf(p) && (
                  <div className="flex items-start gap-2 pl-16 text-xs" data-testid={`listing-colours-${i}`}>
                    <span className="flex-1">
                      {itemOf(p).category && <span className="font-medium">{itemOf(p).category} · </span>}
                      Colours: <ColourList item={itemOf(p)} />
                    </span>
                    <Button type="button" size="sm" variant="ghost" onClick={() => setEditItem(itemOf(p))} data-testid={`listing-colours-edit-${i}`}>
                      <PencilSimple size={12} /> Colours
                    </Button>
                  </div>
                )}
                </div>
              ))}
            </div>
          )}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="button" onClick={save} disabled={busy || kind === "new"} data-testid="listing-save">
            {busy ? <Spinner /> : <FloppyDisk size={16} />} Save SKU
          </Button>
        </DialogFooter>
        <ItemColourDialog item={editItem} data={colours} onClose={() => setEditItem(null)} onData={setColours} />
      </DialogContent>
    </Dialog>
  );
}
