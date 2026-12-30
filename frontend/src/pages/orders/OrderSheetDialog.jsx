import { useEffect, useState } from "react";
import { toast } from "sonner";
import { FilePdf } from "@phosphor-icons/react";
import { downloadOrderSheet, errorMessage } from "../../lib/api";
import { Input, Label, Spinner } from "../../components/ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import { DateModeButtons, EMPTY_FILTERS, dateRange, dayStart, toInput } from "./dates";

export default function OrderSheetDialog({ open, onClose, initial }) {
  const today = dayStart(new Date());
  const [f, setF] = useState(EMPTY_FILTERS);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) setF({ ...EMPTY_FILTERS, date: "today", ...(initial || {}) });
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => setF({ ...f, [k]: typeof e === "string" ? e : e.target.value });

  const download = async () => {
    const range = dateRange(f.date, f.from, f.to);
    if (range?.error) return toast.error(range.error);
    if (!range && !f.phone.trim() && !f.orderId.trim()) return toast.error("Choose a date, a phone number or an order ID");
    const bits = [range?.title, f.phone.trim() && `phone ${f.phone.trim()}`, f.orderId.trim() && `order ${f.orderId.trim()}`].filter(Boolean);
    setBusy(true);
    try {
      await downloadOrderSheet(range?.start || null, range?.end || null, bits.join(" · "), { phone: f.phone, order_id: f.orderId });
      onClose();
    } catch (e) {
      let msg = errorMessage(e);
      if (e?.response?.data instanceof Blob) {
        try {
          msg = JSON.parse(await e.response.data.text()).detail || msg;
        } catch {
          /* keep default */
        }
      }
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Order sheet PDF</DialogTitle>
          <DialogDescription>
            A printable table of the matching orders: date and time, order ID, name, colour, charm, quantity, notes and phone. Filter by date, phone number,
            order ID, or any mix.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label>Date</Label>
          <DateModeButtons value={f.date} onChange={set("date")} testPrefix="sheet-mode" />
        </div>
        {f.date === "custom" && (
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="sheet-from">From</Label>
              <Input id="sheet-from" type="date" data-testid="sheet-from-input" value={f.from} max={toInput(today)} onChange={set("from")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sheet-to">To (optional)</Label>
              <Input id="sheet-to" type="date" data-testid="sheet-to-input" value={f.to} max={toInput(today)} onChange={set("to")} />
            </div>
            <p className="col-span-2 text-xs text-muted">One date for a single day, or a range of up to 3 months.</p>
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="sheet-phone">Phone (optional)</Label>
            <Input id="sheet-phone" data-testid="sheet-phone-input" inputMode="numeric" placeholder="e.g. 98765 43210" value={f.phone} onChange={set("phone")} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sheet-order">Order ID (optional)</Label>
            <Input id="sheet-order" data-testid="sheet-order-input" placeholder="e.g. 123456789012_1" value={f.orderId} onChange={set("orderId")} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} data-testid="sheet-cancel-btn">
            Cancel
          </Button>
          <Button onClick={download} disabled={busy} data-testid="sheet-download-btn">
            {busy ? <Spinner /> : <FilePdf size={16} />} Download PDF
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
