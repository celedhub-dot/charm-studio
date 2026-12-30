import { useRef } from "react";
import Papa from "papaparse";
import { toast } from "sonner";
import { UploadSimple } from "@phosphor-icons/react";
import { EditableRows } from "../../components/common";
import { Spinner } from "../../components/ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import { emptyOrder } from "../../lib/utils";

const HEADER_ALIASES = {
  order_id: ["order_id", "orderid", "order id", "order", "id", "sub order no", "suborder", "sub_order_no"],
  product_name: ["product_name", "name", "name on product", "print name", "productname"],
  colour: ["colour", "color", "colours", "colors"],
  charm: ["charm", "charms", "charm number", "charm no"],
  quantity: ["quantity", "qty", "pcs", "pieces"],
  notes: ["notes", "note", "remarks", "comment", "comments"],
};

function mapCsvRow(row) {
  const lower = Object.fromEntries(Object.entries(row).map(([k, v]) => [k.trim().toLowerCase(), v]));
  const out = emptyOrder();
  for (const [field, aliases] of Object.entries(HEADER_ALIASES)) {
    const key = aliases.find((a) => lower[a] !== undefined);
    if (key) out[field] = String(lower[key] ?? "").trim();
  }
  return out;
}

/** Reads a CSV file of orders and hands over its rows. */
export function ImportButton({ disabled, onRows }) {
  const fileRef = useRef(null);

  const onCsvPicked = (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    Papa.parse(file, {
      header: true,
      skipEmptyLines: true,
      complete: (res) => {
        const rows = res.data.map(mapCsvRow).filter((r) => Object.values(r).some(Boolean));
        if (!rows.length) return toast.error("No rows found. Expected columns: order_id, product_name, colour, charm, quantity, notes");
        onRows(rows);
      },
      error: (err) => toast.error(`Could not read CSV: ${err.message}`),
    });
  };

  return (
    <>
      <Button disabled={disabled} variant="outline" data-testid="import-csv-btn" onClick={() => fileRef.current?.click()}>
        <UploadSimple size={16} /> Import CSV
      </Button>
      <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={onCsvPicked} data-testid="import-csv-input" />
    </>
  );
}

/** The rows of a CSV file, to check and correct before they are saved. */
export function ImportDialog({ rows, setRows, importing, onImport }) {
  const onClose = () => setRows(null);

  return (
    <Dialog open={!!rows} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-4xl">
        <DialogHeader>
          <DialogTitle>Import preview</DialogTitle>
          <DialogDescription>
            {rows?.length} rows found. Edit anything that looks off, then import.
          </DialogDescription>
        </DialogHeader>
        {rows && <EditableRows rows={rows} setRows={setRows} testPrefix="import" />}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} data-testid="import-cancel-btn">
            Cancel
          </Button>
          <Button onClick={onImport} disabled={importing || !rows?.length} data-testid="import-confirm-btn">
            {importing ? <Spinner /> : <UploadSimple size={16} />} Import {rows?.length} orders
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
