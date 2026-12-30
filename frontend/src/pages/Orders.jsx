import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { useSession } from "../lib/session";
import { toast } from "sonner";
import { DownloadSimple, FilePdf, MagnifyingGlass, Package, Trash } from "@phosphor-icons/react";
import { bulkOrders, confirmExtraCharms, createOrder, deleteAllOrders, deleteOrder, errorMessage, exportOrdersCsv, getOrders, updateOrder } from "../lib/api";
import { PageHeader, EmptyState } from "../components/common";
import { Card, CardContent, CardHeader, CardTitle, Input, Table, THead, TBody, TH, Spinner, RowsSkeleton } from "../components/ui/primitives";
import { ConfirmDialog } from "../components/ui/overlays";
import { Button } from "../components/ui/button";
import { emptyOrder } from "../lib/utils";
import TemplateDialog from "../components/TemplateDialog";
import { EMPTY_FILTERS, dateRange } from "./orders/dates";
import OrderFilters from "./orders/OrderFilters";
import { EditRow, OrderRow } from "./orders/OrderRow";
import OrderSheetDialog from "./orders/OrderSheetDialog";
import NewOrder from "./orders/NewOrder";
import { ImportButton, ImportDialog } from "./orders/ImportCsv";

const PAGE = 100; // orders loaded and drawn at a time

export default function Orders() {
  const { me } = useSession();
  const owner = me?.role !== "employee";
  const can = key => owner || me.permissions.includes(key);
  const [orders, setOrders] = useState([]);
  const [total, setTotal] = useState(0); // how many match in all; `orders` holds the pages loaded so far
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [params, setParams] = useSearchParams(); // opened from a number on the Dashboard: ?source=whatsapp|other & added=today
  const source = params.get("source") || "";
  const added = params.get("added") || "";
  const setFilter = (k) => (e) => setFilters((cur) => ({ ...cur, [k]: typeof e === "string" ? e : e.target.value }));
  const range = dateRange(filters.date, filters.from, filters.to);
  const filtered = !!(query.trim() || filters.phone.trim() || filters.orderId.trim() || range || source || added);
  const [form, setForm] = useState(emptyOrder());
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editDraft, setEditDraft] = useState(emptyOrder());
  const [importRows, setImportRows] = useState(null);
  const [importing, setImporting] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [confirmFor, setConfirmFor] = useState(null); // order being confirmed on WhatsApp

  const exportCsv = async () => {
    setExporting(true);
    try {
      await exportOrdersCsv(filtered && !range?.error ? { q: query, phone: filters.phone, order_id: filters.orderId, start: range?.start, end: range?.end, source, added } : undefined);
    } catch (err) {
      toast.error(errorMessage(err, "Could not export CSV"));
    } finally {
      setExporting(false);
    }
  };

  const latest = useRef(0); // only the newest search may update the table (slow older replies are dropped)
  const load = useCallback(async (f) => {
    const ticket = ++latest.current;
    setLoading(true);
    try {
      const res = await getOrders({ ...f, limit: PAGE });
      if (ticket === latest.current) {
        setOrders(res.list);
        setTotal(res.total);
      }
    } catch (e) {
      if (ticket === latest.current) toast.error(errorMessage(e, "Could not load orders"));
    } finally {
      if (ticket === latest.current) setLoading(false);
    }
  }, []);

  const search = { q: query, phone: filters.phone, order_id: filters.orderId, start: range?.start, end: range?.end, source, added };
  const loadMore = async () => {
    const ticket = latest.current;
    setLoadingMore(true);
    try {
      const res = await getOrders({ ...search, limit: PAGE, offset: orders.length });
      if (ticket !== latest.current) return; // the search changed meanwhile
      setOrders((cur) => [...cur, ...res.list.filter((o) => !cur.some((x) => x.id === o.id))]);
      setTotal(res.total);
    } catch (e) {
      toast.error(errorMessage(e, "Could not load more orders"));
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    if (range?.error) return undefined; // waiting for a date to be picked
    const t = setTimeout(() => load(search), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, filters, source, added, load]);

  const submit = async (e) => {
    e.preventDefault();
    if (!form.order_id.trim()) return toast.error("Order ID is required");
    setSaving(true);
    try {
      const created = await createOrder({ ...form, source: "manual" });
      setOrders((o) => [created, ...o]);
      setTotal((n) => n + 1);
      setForm(emptyOrder());
      toast.success("Order saved");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const startEdit = (o) => {
    setEditingId(o.id);
    setEditDraft({ order_id: o.order_id, product_name: o.product_name, colour: o.colour || "", charm: o.charm, quantity: o.quantity || "", notes: o.notes, caption: o.caption || "", buyer_name: o.buyer_name || "" });
  };

  const extraCharms = async (o, confirm) => {
    try {
      const updated = await confirmExtraCharms(o.id, confirm);
      setOrders((list) => list.map((x) => (x.id === updated.id ? updated : x)));
      toast.success(confirm ? "Payment confirmed: the label shows the extra as paid" : "Extra dropped");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const saveEdit = async () => {
    try {
      const updated = await updateOrder(editingId, editDraft);
      setOrders((list) => list.map((o) => (o.id === updated.id ? updated : o)));
      setEditingId(null);
      toast.success("Order updated");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const remove = async (id) => {
    try {
      await deleteOrder(id);
      setOrders((list) => list.filter((o) => o.id !== id));
      setTotal((n) => Math.max(0, n - 1));
      toast.success("Order deleted");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const removeAll = async () => {
    try {
      const res = await deleteAllOrders();
      setOrders([]);
      setTotal(0);
      toast.success(`Deleted ${res.deleted} orders`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const clearFilters = () => {
    setFilters(EMPTY_FILTERS);
    setParams({}, { replace: true });
    setQuery("");
  };

  const confirmImport = async () => {
    setImporting(true);
    try {
      const res = await bulkOrders(importRows.map((r) => ({ ...r, source: "csv" })));
      toast.success(`Imported ${res.inserted} orders`);
      setImportRows(null);
      load(search);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setImporting(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Orders"
        subtitle="Every customisation you have recorded, ready to stamp onto labels."
        actions={
          <>
            <Button disabled={!can("exports")} variant="outline" data-testid="order-sheet-btn" onClick={() => setSheetOpen(true)}>
              <FilePdf size={16} /> Order sheet PDF
            </Button>
            <Button variant="outline" data-testid="export-csv-btn" onClick={exportCsv} disabled={exporting || !can("exports")}>
              {exporting ? <Spinner /> : <DownloadSimple size={16} />} Export CSV
            </Button>
            <ImportButton disabled={!can("create")} onRows={setImportRows} />
            {owner && <ConfirmDialog
              testId="delete-all"
              title="Delete all orders?"
              description="This permanently removes every order. It cannot be undone. Export a CSV first if you need a backup."
              confirmLabel="Delete all"
              onConfirm={removeAll}
              trigger={
                <Button variant="outline" data-testid="delete-all-btn" className="text-danger hover:border-danger/40 hover:bg-danger/5">
                  <Trash size={16} /> Delete all
                </Button>
              }
            />}
          </>
        }
      />

      {can("create") && <NewOrder form={form} setForm={setForm} saving={saving} onSubmit={submit} />}

      <Card>
        <CardHeader className="gap-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle>
            {filtered ? "Matching orders" : "All orders"} <span className="ml-1 text-sm font-medium text-muted">({total})</span>
            {(source || added) && (
              <span className="ml-2 rounded-full bg-forest-50 px-2.5 py-1 text-xs font-semibold text-forest" data-testid="orders-from-dashboard">
                {[{ whatsapp: "From WhatsApp", other: "From other sources" }[source], added === "today" && "Added today"].filter(Boolean).join(" · ")}
              </span>
            )}
          </CardTitle>
          <div className="relative w-full sm:w-72">
            <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input
              data-testid="orders-search-input"
              placeholder="Search customer, ID, name, charm, phone"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-9"
            />
          </div>
        </CardHeader>
        <OrderFilters filters={filters} setFilter={setFilter} range={range} filtered={filtered} onClear={clearFilters} />
        <CardContent className="px-0 pb-2">
          {loading && orders.length === 0 ? (
            <RowsSkeleton rows={10} className="px-5 pb-3" />
          ) : orders.length === 0 ? (
            <div className="px-5 pb-3">
              <EmptyState
                icon={Package}
                title={filtered ? "No matches" : "No orders yet"}
                text={filtered ? "Try a different date, phone number or order ID." : "Use the form above to add your first order."}
              />
            </div>
          ) : (
            <Table>
              <THead>
                <tr>
                  <TH className="pl-5">Order ID</TH>
                  <TH>Name</TH>
                  <TH>Colour</TH>
                  <TH>Charm</TH>
                  <TH>Qty</TH>
                  <TH>Notes</TH>
                  <TH>Customer</TH>
                  <TH>Source</TH>
                  <TH>Order date</TH>
                  <TH className="pr-5 text-right">Actions</TH>
                </tr>
              </THead>
              <TBody>
                {orders.map((o) =>
                  editingId === o.id ? (
                    <EditRow key={o.id} order={o} draft={editDraft} setDraft={setEditDraft} onSave={saveEdit} onCancel={() => setEditingId(null)} />
                  ) : (
                    <OrderRow key={o.id} order={o} owner={owner} can={can} onEdit={startEdit} onExtra={extraCharms} onConfirm={setConfirmFor} onDelete={remove} />
                  )
                )}
              </TBody>
            </Table>
          )}
          {total > orders.length && (
            <div className="flex flex-wrap items-center justify-center gap-3 border-t border-line p-4 text-sm text-muted">
              Showing {orders.length} of {total}. Search and filters look through all of them.
              <Button size="sm" variant="outline" onClick={loadMore} disabled={loadingMore} data-testid="orders-show-more">
                {loadingMore && <Spinner />} Show {Math.min(PAGE, total - orders.length)} more
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <OrderSheetDialog
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        initial={filtered && !range?.error ? { ...filters } : null}
      />

      <TemplateDialog
        open={!!confirmFor}
        onClose={() => setConfirmFor(null)}
        numberLabel={confirmFor?.channel || ""}
        phone={confirmFor?.customer_phone || ""}
        order={confirmFor}
        confirmation
        onSent={(res) => {
          if (res?.order) setOrders((list) => list.map((x) => (x.id === res.order.id ? res.order : x)));
        }}
      />

      <ImportDialog rows={importRows} setRows={setImportRows} importing={importing} onImport={confirmImport} />
    </div>
  );
}
