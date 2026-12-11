import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { MagnifyingGlass, PencilSimple, Plus, X } from "@phosphor-icons/react";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Spinner, Table, THead, TBody, TR, TH, TD } from "../components/ui/primitives";
import ProductListingDialog from "../components/ProductListingDialog";
import NewItemDialog from "../components/NewItemForm";
import { dismissNewSku, errorMessage, getListings, getNewSkus } from "../lib/api";
import { formatDate } from "../lib/utils";

const PAGE = 100;
const MARKET = { meesho: "Meesho", flipkart: "Flipkart" };

// Products & SKUs: SKUs found on labels that aren't in the product list yet, and every saved SKU, editable.
export default function Products() {
  const [fresh, setFresh] = useState(null);
  const [listings, setListings] = useState(null);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState({ open: false, initial: null });
  const [itemOpen, setItemOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadFresh = useCallback(() => getNewSkus().then(setFresh).catch((e) => toast.error(errorMessage(e))), []);
  const loadListings = useCallback(
    (offset = 0) =>
      getListings(search, PAGE, offset)
        .then((d) => {
          setListings((old) => (offset ? [...(old || []), ...d.listings] : d.listings));
          setTotal(d.total ?? d.listings.length);
        })
        .catch((e) => toast.error(errorMessage(e))),
    [search],
  );

  useEffect(() => {
    loadFresh();
  }, [loadFresh]);
  useEffect(() => {
    loadListings(0);
  }, [loadListings]);

  const open = (initial) => setDialog({ open: true, initial });
  const saved = () => {
    loadFresh();
    loadListings(0);
  };
  const dismiss = async (row) => {
    setBusy(true);
    try {
      await dismissNewSku(row.marketplace, row.sku);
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
          <p className="text-sm text-muted">Say what each SKU holds, so labels print every product with its own name and charm.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => setItemOpen(true)} data-testid="products-new-item">
            <Plus size={16} /> New Item
          </Button>
          <Button onClick={() => open(null)} data-testid="products-new-sku">
            <Plus size={16} /> New SKU
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>New from labels {fresh?.length ? `(${fresh.length})` : ""}</CardTitle>
          <CardDescription>SKUs printed on downloaded labels that aren't in the product list yet, or whose products couldn't be read. Add them here.</CardDescription>
        </CardHeader>
        <CardContent>
          {fresh === null ? (
            <Spinner />
          ) : !fresh.length ? (
            <p className="text-sm text-muted" data-testid="new-skus-empty">Nothing new. Every SKU on your labels is in the list.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table data-testid="new-skus-table">
                <THead>
                  <TR>
                    <TH>SKU</TH>
                    <TH>Marketplace</TH>
                    <TH>Product on the label</TH>
                    <TH>Labels</TH>
                    <TH>Last seen</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {fresh.map((r) => (
                    <TR key={`${r.marketplace}-${r.sku}`}>
                      <TD className="font-medium">{r.sku}</TD>
                      <TD>{MARKET[r.marketplace] || r.marketplace}</TD>
                      <TD className="max-w-md text-xs text-muted">{r.title || "-"}</TD>
                      <TD>{r.seen}</TD>
                      <TD className="whitespace-nowrap text-xs">{formatDate(r.last_seen)}</TD>
                      <TD className="whitespace-nowrap text-right">
                        <Button size="sm" onClick={() => open({ sku: r.sku, marketplace: r.marketplace, title: r.title })} data-testid={`new-sku-add-${r.sku}`}>
                          <Plus size={14} /> Add products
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

      <Card>
        <CardHeader>
          <CardTitle>All SKUs {listings ? `(${total})` : ""}</CardTitle>
          <CardDescription>Every saved SKU. Click Edit to change what it holds.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form
            className="flex max-w-md gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(q.trim());
            }}
          >
            <Input placeholder="Search SKU, title or product" value={q} onChange={(e) => setQ(e.target.value)} data-testid="products-search" />
            <Button type="submit" variant="outline">
              <MagnifyingGlass size={16} /> Search
            </Button>
          </form>
          {listings === null ? (
            <Spinner />
          ) : !listings.length ? (
            <p className="text-sm text-muted">No SKUs found.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table data-testid="skus-table">
                <THead>
                  <TR>
                    <TH>SKU</TH>
                    <TH>Marketplace</TH>
                    <TH>Shop</TH>
                    <TH>Holds</TH>
                    <TH>Title</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {listings.map((l) => (
                    <TR key={`${l.shop}-${l.marketplace}-${l.product_id}`}>
                      <TD className="font-medium">{l.sku || "-"}</TD>
                      <TD>{MARKET[l.marketplace] || l.marketplace}</TD>
                      <TD>{l.shop}</TD>
                      <TD className="text-xs">
                        {l.products_fixed || <span className="text-muted">{l.reads_as ? `reads as: ${l.reads_as}` : "not set"}</span>}
                      </TD>
                      <TD className="max-w-sm truncate text-xs text-muted" title={l.title}>{l.title}</TD>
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

      <ProductListingDialog open={dialog.open} initial={dialog.initial} onOpenChange={(v) => setDialog((d) => ({ ...d, open: v }))} onSaved={saved} />
      <NewItemDialog open={itemOpen} onOpenChange={setItemOpen} />
    </div>
  );
}
