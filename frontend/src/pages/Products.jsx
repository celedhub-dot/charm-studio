import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { MagnifyingGlass, PencilSimple, Plus, Tag, X } from "@phosphor-icons/react";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Input, RowsSkeleton, Table, THead, TBody, TR, TH, TD } from "../components/ui/primitives";
import ProductListingDialog from "../components/ProductListingDialog";
import NewItemDialog from "../components/NewItemForm";
import ItemColours from "../components/ItemColours";
import ProductPhoto from "../components/ProductPhoto";
import LabelRecordDialog from "../components/LabelRecordDialog";
import OsSync from "../components/OsSync";
import { useSession } from "../lib/session";
import { dismissNewSku, errorMessage, getItemColours, getListings, getNewSkus } from "../lib/api";
import { formatDate } from "../lib/utils";

const PAGE = 100;
const MARKET = { meesho: "Meesho", flipkart: "Flipkart", amazon: "Amazon" };
const NO_FILTERS = { marketplace: "", shop: "", status: "", contents: "" };
const selectClass = "h-10 rounded-lg border border-line bg-white px-2 text-sm";

/** The text with every searched word (and the forms it was matched as) highlighted. */
function Mark({ text, terms }) {
  const value = text || "";
  // search words are letters and digits only (the server splits on everything else), so they are safe in a pattern
  const words = terms.filter((t) => /^[a-z0-9]+$/i.test(t));
  if (!words.length || !value) return value;
  const rx = new RegExp(`(${words.join("|")})`, "gi");
  return value.split(rx).map((part, i) =>
    i % 2 ? (
      <mark key={i} className="rounded bg-amber-100 px-0.5 text-ink">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

// Products & SKUs: SKUs found on labels that aren't in the product list yet, and every saved SKU, editable.
export default function Products() {
  const [fresh, setFresh] = useState(null);
  const [listings, setListings] = useState(null);
  const [labelsOf, setLabelsOf] = useState(null); // the SKU whose labels are shown; {} = all labels
  const { me } = useSession();
  const canLabels = me?.role !== "employee" || (me.permissions.includes("labels") && me.permissions.includes("customers")); // they show customers
  const canSync = me?.role !== "employee" || me.permissions.includes("create");
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState(NO_FILTERS);
  const [terms, setTerms] = useState([]); // [[typed word, forms it matched as...], ...]
  const [shops, setShops] = useState([]);
  const [dialog, setDialog] = useState({ open: false, initial: null });
  const [itemOpen, setItemOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [colours, setColours] = useState(null); // every item with its main category and colours
  const loadColours = useCallback(() => getItemColours().then(setColours).catch((e) => toast.error(errorMessage(e))), []);
  useEffect(() => {
    loadColours();
  }, [loadColours]);

  const loadFresh = useCallback(
    () => getNewSkus(search, filters.marketplace).then(setFresh).catch((e) => toast.error(errorMessage(e))),
    [search, filters.marketplace],
  );
  const loadListings = useCallback(
    (offset = 0) =>
      getListings(search, PAGE, offset, filters)
        .then((d) => {
          setListings((old) => (offset ? [...(old || []), ...d.listings] : d.listings));
          setTotal(d.total ?? d.listings.length);
          setTerms(d.terms || []);
          setShops([...new Set((d.shops || []).map((x) => x.shop))]);
        })
        .catch((e) => toast.error(errorMessage(e))),
    [search, filters],
  );

  // search as you type: a short pause after the last key
  useEffect(() => {
    const t = setTimeout(() => setSearch(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const marks = useMemo(() => [...new Set(terms.flat().filter((t) => t.length > 1))].sort((a, b) => b.length - a.length), [terms]);
  const alsoAs = terms.filter((g) => g.length > 1).map((g) => `${g[0]} → ${g.slice(1).join(", ")}`);
  const filtered = search || Object.values(filters).some(Boolean);
  const setFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value }));

  useEffect(() => {
    loadFresh();
  }, [loadFresh]);
  useEffect(() => {
    loadListings(0);
  }, [loadListings]);

  const open = (initial) => setDialog({ open: true, initial });
  const saved = () => {
    window.dispatchEvent(new Event("skus-changed"));
    loadColours();
    loadFresh();
    loadListings(0);
  };
  const dismiss = async (row) => {
    setBusy(true);
    try {
      await dismissNewSku(row.marketplace, row.sku);
      window.dispatchEvent(new Event("skus-changed"));
      loadFresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6" data-testid="products-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl text-ink">Products & SKUs</h1>
          <p className="text-sm text-muted">Say what each SKU holds, so labels print every product with its own name, charm and colour.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canLabels && (
            <Button variant="outline" onClick={() => setLabelsOf({})} data-testid="products-all-labels">
              <Tag size={16} /> All labels
            </Button>
          )}
          <Button variant="outline" onClick={() => setItemOpen(true)} data-testid="products-new-item">
            <Plus size={16} /> New Item
          </Button>
          <Button onClick={() => open(null)} data-testid="products-new-sku">
            <Plus size={16} /> New SKU
          </Button>
        </div>
      </div>

      <ItemColours data={colours} onData={setColours} />

      <div className="space-y-2 rounded-xl border border-line bg-white p-4" data-testid="products-search-bar">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[16rem] flex-1">
            <MagnifyingGlass size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input
              className="pl-9"
              placeholder="Search SKU, product ID, title, product or item (any order, e.g. clutch green combo)"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              data-testid="products-search"
            />
          </div>
          <select className={selectClass} value={filters.marketplace} onChange={(e) => setFilter("marketplace", e.target.value)} data-testid="filter-marketplace">
            <option value="">All marketplaces</option>
            <option value="meesho">Meesho</option>
            <option value="flipkart">Flipkart</option>
            <option value="amazon">Amazon</option>
          </select>
          <select className={selectClass} value={filters.shop} onChange={(e) => setFilter("shop", e.target.value)} data-testid="filter-shop">
            <option value="">All shops</option>
            {shops.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <select className={selectClass} value={filters.status} onChange={(e) => setFilter("status", e.target.value)} data-testid="filter-status">
            <option value="">Active and inactive</option>
            <option value="active">Active only</option>
            <option value="inactive">Inactive only</option>
          </select>
          <select className={selectClass} value={filters.contents} onChange={(e) => setFilter("contents", e.target.value)} data-testid="filter-contents">
            <option value="">Contents set or not</option>
            <option value="set">Contents set</option>
            <option value="unset">Not set yet</option>
          </select>
          {(q || filtered) && (
            <Button
              variant="ghost"
              onClick={() => {
                setQ("");
                setSearch("");
                setFilters(NO_FILTERS);
              }}
              data-testid="products-clear"
            >
              <X size={14} /> Clear
            </Button>
          )}
        </div>
        {alsoAs.length > 0 && (
          <p className="text-xs text-muted" data-testid="products-also">
            Also matching: {alsoAs.join(" · ")}
          </p>
        )}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>New SKUs: fill in the details {fresh?.length ? `(${fresh.length})` : ""}</CardTitle>
          <CardDescription>SKUs from the Business OS or from uploaded labels that aren't filled yet, also those that need no name or charm. Say what each one holds, and it moves to All SKUs.</CardDescription>
        </CardHeader>
        <CardContent>
          {fresh === null ? (
            <RowsSkeleton rows={3} />
          ) : !fresh.length ? (
            <p className="text-sm text-muted" data-testid="new-skus-empty">
              {search || filters.marketplace ? "No new SKUs match this search." : "Nothing new. Every SKU has its details."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <Table data-testid="new-skus-table">
                <THead>
                  <TR>
                    <TH>Photo</TH>
                    <TH>SKU</TH>
                    <TH>Marketplace</TH>
                    <TH>Title</TH>
                    <TH>Found in</TH>
                    <TH>Last seen</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {fresh.map((r) => (
                    <TR key={`${r.marketplace}-${r.sku}`}>
                      <TD><ProductPhoto file={r.photo} sku={r.sku} /></TD>
                      <TD className="font-medium">
                        <Mark text={r.sku} terms={marks} />
                      </TD>
                      <TD>{MARKET[r.marketplace] || "Not known"}</TD>
                      <TD className="max-w-md text-xs text-muted">{r.title ? <Mark text={r.title} terms={marks} /> : "-"}</TD>
                      <TD className="text-xs">{r.source === "bos" ? "Business OS" : `${r.seen} ${r.seen === 1 ? "label" : "labels"}`}</TD>
                      <TD className="whitespace-nowrap text-xs">{formatDate(r.last_seen)}</TD>
                      <TD className="whitespace-nowrap text-right">
                        <Button size="sm" onClick={() => open({ sku: r.sku, marketplace: r.marketplace, title: r.title })} data-testid={`new-sku-add-${r.sku}`}>
                          <Plus size={14} /> Fill in details
                        </Button>
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => dismiss(r)} title="Remove from this list" data-testid={`new-sku-dismiss-${r.sku}`}>
                          <X size={14} />
                        </Button>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <OsSync canSync={canSync} onSynced={saved} />

      <Card>
        <CardHeader>
          <CardTitle>
            {filtered ? "Matching SKUs" : "All SKUs"} {listings ? `(${total})` : ""}
          </CardTitle>
          <CardDescription>
            {filtered ? "Best match first: exact SKU, then SKU, product names and title." : "Every saved SKU. Click Edit to change what it holds."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {listings === null ? (
            <RowsSkeleton rows={8} />
          ) : !listings.length ? (
            <p className="text-sm text-muted" data-testid="skus-empty">No SKUs match. Try fewer words or clear the filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table data-testid="skus-table">
                <THead>
                  <TR>
                    <TH>Photo</TH>
                    <TH>SKU</TH>
                    <TH>Marketplace</TH>
                    <TH>Shop</TH>
                    <TH>Holds</TH>
                    {canLabels && <TH>Labels</TH>}
                    <TH>Title</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {listings.map((l) => (
                    <TR key={`${l.shop}-${l.marketplace}-${l.product_id}`}>
                      <TD><ProductPhoto file={l.photo} sku={l.sku || l.title} /></TD>
                      <TD className="font-medium">
                        {l.sku ? <Mark text={l.sku} terms={marks} /> : "-"}
                        {!l.active && <span className="ml-1 text-xs text-muted">(inactive)</span>}
                      </TD>
                      <TD>{MARKET[l.marketplace] || l.marketplace}</TD>
                      <TD>{l.shop}</TD>
                      <TD className="text-xs">
                        {l.products_fixed ? (
                          <Mark text={l.products_fixed} terms={marks} />
                        ) : (
                          <span className="text-muted">{l.reads_as ? <>reads as: <Mark text={l.reads_as} terms={marks} /></> : "not set"}</span>
                        )}
                      </TD>
                      {canLabels && (
                        <TD>
                          {l.labels ? (
                            <Button size="sm" variant="outline" onClick={() => setLabelsOf({ sku: l.sku, channel: l.marketplace, photo: l.photo })} data-testid={`sku-labels-${l.sku}`}>
                              <Tag size={14} /> {l.labels.toLocaleString("en-IN")}
                            </Button>
                          ) : (
                            <span className="text-xs text-muted">None</span>
                          )}
                        </TD>
                      )}
                      <TD className="max-w-sm truncate text-xs text-muted" title={`${l.title}${l.product_id ? ` (ID ${l.product_id})` : ""}`}>
                        <Mark text={l.title} terms={marks} />
                      </TD>
                      <TD className="text-right">
                        <Button size="sm" variant="outline" disabled={!l.sku} onClick={() => open({ sku: l.sku, marketplace: l.marketplace })} data-testid={`sku-edit-${l.sku}`}>
                          <PencilSimple size={14} /> Edit
                        </Button>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          )}
          {listings && listings.length < total && (
            <Button variant="outline" onClick={() => loadListings(listings.length)} data-testid="products-more">
              Show more ({total - listings.length} left)
            </Button>
          )}
        </CardContent>
      </Card>

      <ProductListingDialog colours={colours} onColours={setColours} open={dialog.open} initial={dialog.initial} onOpenChange={(v) => setDialog((d) => ({ ...d, open: v }))} onSaved={saved} />
      {labelsOf && <LabelRecordDialog of={labelsOf} onClose={() => setLabelsOf(null)} />}
      <NewItemDialog open={itemOpen} onOpenChange={setItemOpen} colours={colours} onColours={setColours} onAdded={loadColours} />
    </div>
  );
}
