import { useCallback, useEffect, useState } from "react";
import { Link, createSearchParams } from "react-router";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { errorMessage, getStaffInquiries, updateStaffInquiry } from "../lib/api";
import { formatDate } from "../lib/utils";

const STATUSES = { open: "Open", in_progress: "In progress", resolved: "Resolved" };
const REASONS = {
  additional_quantity: "Additional quantity", custom_order: "Custom order", logo: "Logo request",
  add_on: "Add-on request", human_request: "Requested staff", payment: "Payment issue",
  cancellation_refund: "Cancellation or refund", order_problem: "Damaged, wrong or missing item",
  urgent_delivery: "Urgent delivery", packing_change: "Change after packing",
  complaint: "Complaint or repeated misunderstanding", manual: "Flagged by staff",
};
const PAGE_SIZE = 50;

export default function StaffInquiries() {
  const [status, setStatus] = useState("open");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const rows = await getStaffInquiries(status, offset);
        if (!current) return;
        if (!rows.length && offset) {
          setOffset(Math.max(0, offset - PAGE_SIZE));
          return;
        }
        setItems(rows);
        setError("");
      } catch (err) {
        if (current) setError(errorMessage(err, "Couldn't load staff inquiries"));
      }
    };
    load();
    const timer = setInterval(load, 15000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [status, offset, revision]);

  const move = async (item, next) => {
    setBusy(true);
    try {
      await updateStaffInquiry(item.number_label, item.customer_phone, next);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't update the inquiry"));
      refresh();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="mx-auto max-w-5xl space-y-5 p-4 sm:p-8">
      <h1 className="text-2xl font-semibold text-ink">Staff inquiry chats</h1>
      <div className="flex flex-wrap gap-2" aria-label="Inquiry status">
        {Object.entries(STATUSES).map(([value, label]) => (
          <Button key={value} variant={status === value ? "default" : "outline"}
            aria-pressed={status === value} onClick={() => {
              if (status === value) return;
              setItems(null);
              setOffset(0);
              setStatus(value);
            }}>{label}</Button>
        ))}
      </div>
      {error ? <p role="alert" className="text-sm text-red-700">{error}</p> :
        items === null ? <p className="text-sm text-muted">Loading inquiries…</p> :
        !items.length ? <p className="text-sm text-muted">No {STATUSES[status].toLowerCase()} inquiries.</p> :
        <ul className="space-y-2">
          {items.slice(0, PAGE_SIZE).map((item) => (
            <li key={JSON.stringify([item.number_label, item.customer_phone])}
              className="space-y-3 rounded-xl border border-line bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <Link className="font-semibold text-forest underline-offset-2 hover:underline"
                    to={`/chats?${createSearchParams({ number: item.number_label, phone: item.customer_phone })}`}>
                    {item.name || `+${item.customer_phone}`}
                  </Link>
                  <p className="text-sm text-muted">{item.number_label} · {REASONS[item.inquiry_reason]}</p>
                </div>
                <time dateTime={item.inquiry_updated_at} className="text-xs text-muted">{formatDate(item.inquiry_updated_at)}</time>
              </div>
              {item.inquiry_order_id && <p className="text-sm">Order {item.inquiry_order_id}</p>}
              {item.inquiry_message && <p className="whitespace-pre-wrap break-words text-sm">{item.inquiry_message}</p>}
              {status !== "resolved" && <div className="flex flex-wrap gap-2">
                {status === "open" && <Button size="sm" variant="outline" disabled={busy}
                  onClick={() => move(item, "in_progress")}>Mark in progress</Button>}
                <Button size="sm" variant="outline" disabled={busy} onClick={() => move(item, "resolved")}>Resolve</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => move(item, "dismissed")}>Dismiss flag</Button>
              </div>}
            </li>
          ))}
        </ul>}
      {!!items?.length && (offset > 0 || items.length > PAGE_SIZE) && <div className="flex gap-2">
        <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</Button>
        <Button variant="outline" disabled={items.length <= PAGE_SIZE} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</Button>
      </div>}
    </section>
  );
}
