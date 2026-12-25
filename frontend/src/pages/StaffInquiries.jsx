import { useCallback, useEffect, useState } from "react";
import { RowsSkeleton } from "../components/ui/primitives";
import { Link, createSearchParams } from "react-router";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { clearTeamInquiries, confirmInquiryPayment, errorMessage, getMediaBlob, getStaffInquiries, updateStaffInquiry } from "../lib/api";
import { formatDate } from "../lib/utils";

const STATUSES = { open: "Open", in_progress: "In progress", resolved: "Resolved" };
const REASONS = {
  additional_quantity: "Additional quantity", custom_order: "Custom order", logo: "Logo request",
  add_on: "Add-on request", human_request: "Requested team", payment: "Payment issue",
  cancellation_refund: "Cancellation or refund", order_problem: "Damaged, wrong or missing item",
  urgent_delivery: "Urgent delivery", packing_change: "Change after packing", photo: "Photo before dispatch",
  complaint: "Complaint or repeated misunderstanding", manual: "Flagged by team",
};
// Owner (19 Dec 2026): the Query form's 8 topics; queries found in typed chat are put under the same topics
const TOPICS = {
  all: "All", change: "Change my order", delivery: "Delivery", photo: "Photo before dispatch", gift: "Gift",
  problem: "Problem with item", cancel: "Cancel or return", bulk: "Bulk / logo / custom", other: "Something else",
  payment: "Payment confirmation",
};
// Owner (19 Dec 2026): extras and gift wrap wait for the payment screenshot; the team confirms it here
const waitsForPayment = (item) => item.inquiry_topic === "payment" || (item.inquiry_topic === "gift" && item.inquiry_option === "wrap");

function PaymentProof({ messageId }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let live = true;
    let made = "";
    getMediaBlob(messageId).then((blob) => {
      made = URL.createObjectURL(blob);
      if (live) setUrl(made); else URL.revokeObjectURL(made);
    }).catch(() => {});
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [messageId]);
  if (!url) return <p className="text-xs text-muted">Loading payment screenshot…</p>;
  return (
    <a href={url} target="_blank" rel="noreferrer" className="inline-block">
      <img src={url} alt="Payment screenshot" className="max-h-64 rounded-md border border-line" />
    </a>
  );
}
const PAGE_SIZE = 200;
const key = (item) => JSON.stringify([item.number_label, item.customer_phone]);
const day = (offset) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export default function StaffInquiries() {
  const [status, setStatus] = useState("open");
  const [offset, setOffset] = useState(0);
  const [from, setFrom] = useState(() => day(-2)); // Owner: opens on the last 3 days
  const [to, setTo] = useState(() => day(0));
  const [topic, setTopic] = useState("all");
  const [items, setItems] = useState(null);
  const [picked, setPicked] = useState(() => new Set());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const rows = await getStaffInquiries(status, offset, { date_from: from || undefined, date_to: to || undefined, topic });
        if (!current) return;
        if (!rows.length && offset) {
          setOffset(Math.max(0, offset - PAGE_SIZE));
          return;
        }
        setItems(rows);
        setPicked((old) => new Set([...old].filter((k) => rows.some((r) => key(r) === k))));
        setError("");
      } catch (err) {
        if (current) setError(errorMessage(err, "Couldn't load team inquiries"));
      }
    };
    load();
    const timer = setInterval(load, 15000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [status, offset, from, to, topic, revision]);

  const reset = (fn) => {
    setItems(null);
    setOffset(0);
    setPicked(new Set());
    fn();
  };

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

  const payment = async (item, confirm) => {
    setBusy(true);
    try {
      await confirmInquiryPayment(item.number_label, item.customer_phone, confirm);
      toast.success(confirm ? "Payment confirmed: the extras are added and the customer is told" : "Marked not paid: the extras are removed");
      refresh();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't update the payment"));
      refresh();
    } finally {
      setBusy(false);
    }
  };

  const shown = (items || []).slice(0, PAGE_SIZE);
  const allPicked = shown.length > 0 && shown.every((item) => picked.has(key(item)));
  const toggle = (item) => setPicked((old) => {
    const next = new Set(old);
    if (next.has(key(item))) next.delete(key(item));
    else next.add(key(item));
    return next;
  });

  const clear = async () => {
    const chats = shown.filter((item) => picked.has(key(item)))
      .map((item) => ({ number_label: item.number_label, customer_phone: item.customer_phone }));
    if (!chats.length) return;
    setBusy(true);
    try {
      const { cleared } = await clearTeamInquiries(chats);
      toast.success(`Cleared ${cleared} ${cleared === 1 ? "chat" : "chats"}`);
      setPicked(new Set());
      refresh();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't clear the chats"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="mx-auto max-w-5xl space-y-5 p-4 sm:p-8">
      <h1 className="text-2xl font-semibold text-ink">Team Inquiry Chat</h1>
      <div className="flex flex-wrap items-end gap-3" aria-label="Dates">
        <label className="text-sm text-muted">From
          <input type="date" className="mt-1 block rounded-md border border-line px-2 py-1 text-ink" value={from}
            max={to || undefined} onChange={(e) => reset(() => setFrom(e.target.value))} />
        </label>
        <label className="text-sm text-muted">To
          <input type="date" className="mt-1 block rounded-md border border-line px-2 py-1 text-ink" value={to}
            min={from || undefined} onChange={(e) => reset(() => setTo(e.target.value))} />
        </label>
        <Button variant="ghost" size="sm" onClick={() => reset(() => { setFrom(day(-2)); setTo(day(0)); })}>Last 3 days</Button>
      </div>
      <div className="flex flex-wrap gap-2" aria-label="Topic">
        {Object.entries(TOPICS).map(([value, label]) => (
          <Button key={value} size="sm" variant={topic === value ? "default" : "outline"} aria-pressed={topic === value}
            onClick={() => topic !== value && reset(() => setTopic(value))}>{label}</Button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" aria-label="Inquiry status">
        {Object.entries(STATUSES).map(([value, label]) => (
          <Button key={value} variant={status === value ? "default" : "outline"}
            aria-pressed={status === value} onClick={() => status !== value && reset(() => setStatus(value))}>{label}</Button>
        ))}
      </div>
      {status !== "resolved" && !!shown.length && <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-white p-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={allPicked}
            onChange={() => setPicked(allPicked ? new Set() : new Set(shown.map(key)))} />
          Select all ({shown.length})
        </label>
        <Button size="sm" disabled={busy || !picked.size} onClick={clear}>
          Clear {picked.size ? `${picked.size} ` : ""}selected
        </Button>
        <span className="text-xs text-muted">Cleared chats are marked Resolved and their notes leave the labels.</span>
      </div>}
      {error ? <p role="alert" className="text-sm text-red-700">{error}</p> :
        items === null ? <RowsSkeleton rows={5} height="h-28" /> :
        !items.length ? <p className="text-sm text-muted">No {STATUSES[status].toLowerCase()} inquiries for these dates.</p> :
        <ul className="space-y-2">
          {shown.map((item) => (
            <li key={key(item)} className="space-y-3 rounded-xl border border-line bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-start gap-3">
                  {status !== "resolved" && <input type="checkbox" className="mt-1.5" aria-label="Select this chat"
                    checked={picked.has(key(item))} onChange={() => toggle(item)} />}
                  <div>
                    <Link className="font-semibold text-forest underline-offset-2 hover:underline"
                      to={`/chats?${createSearchParams({ number: item.number_label, phone: item.customer_phone })}`}>
                      {item.name || `+${item.customer_phone}`}
                    </Link>
                    <p className="text-sm text-muted">
                      {item.number_label} · {TOPICS[item.inquiry_topic] || REASONS[item.inquiry_reason] || "Query"}
                      {item.inquiry_need_by ? ` · Needed by ${item.inquiry_need_by}` : ""}
                      {item.inquiry_photos ? (waitsForPayment(item) ? " · Payment screenshot received" : " · Photos in chat") : ""}
                    </p>
                  </div>
                </div>
                <time dateTime={item.inquiry_updated_at} className="text-xs text-muted">{formatDate(item.inquiry_updated_at)}</time>
              </div>
              {item.inquiry_order_id && <p className="text-sm">Order {item.inquiry_order_id}</p>}
              {item.inquiry_message && <p className="whitespace-pre-wrap break-words text-sm">{item.inquiry_message}</p>}
              {waitsForPayment(item) && (item.inquiry_proof ? <PaymentProof messageId={item.inquiry_proof} /> :
                <p className="text-sm text-amber-700">Waiting for the payment screenshot</p>)}
              {status !== "resolved" && waitsForPayment(item) && <div className="flex flex-wrap gap-2">
                <Button size="sm" disabled={busy} onClick={() => payment(item, true)}>Payment received</Button>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => payment(item, false)}>Not paid</Button>
              </div>}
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
