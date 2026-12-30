import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Package, Truck } from "@phosphor-icons/react";
import { errorMessage, getPacketCounts, getPendingPackets, removePacket, scanPacket } from "../lib/api";
import { cn } from "../lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, RowsSkeleton } from "./ui/primitives";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "./ui/overlays";
import { Button } from "./ui/button";
import { DayChart, dayName, DayTable, Legend, MARKET, num, SHOP, SHOP_STYLE, ShopGraph } from "./DayChart";
import ProductPhoto from "./ProductPhoto";

// Owner (29 Dec 2026): packets dispatched, and return / RTO, for each shop on each marketplace. A label whose packet was not
// scanned as dispatched is "Pending for dispatch", on the day its label was made.
export const SPOTS = [["celed", "meesho"], ["celed", "flipkart"], ["meestuffs", "meesho"], ["meestuffs", "flipkart"]].map(([shop, market]) => ({ shop, market }));
const SENT = [{ key: "sent", name: "Dispatched", color: "#1a7f56", ink: "#fff" }];
const BACK = [
  { key: "rto", name: "RTO", color: "#6d4bd0", ink: "#fff" },
  { key: "return", name: "Return", color: "#e0569a", ink: "#1F2A1B" },
  { key: "back", name: "Came back, RTO or return not known", color: "#a8a698", ink: "#1F2A1B" },
];
const spotName = ({ shop, market }) => [SHOP[shop], MARKET[market]].filter(Boolean).join(" · ");
const shortDay = (iso, today) => (iso === today ? "Today" : dayName(iso, { day: "numeric", month: "short" }));

/** The numbers of the last 7 days. They are read again every minute while the page is in front, and after `again()`. */
export function usePackets() {
  const [counts, setCounts] = useState(null);
  const [failed, setFailed] = useState(false);
  const again = useCallback(() => getPacketCounts().then((d) => { setCounts(d); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => {
    again();
    const look = () => !document.hidden && again();
    const t = setInterval(look, 60000);
    document.addEventListener("visibilitychange", look);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", look); };
  }, [again]);
  return { counts, failed, again };
}

function PendingRow({ label, onDone }) {
  const [busy, setBusy] = useState(false);
  const mark = async (kind) => {
    setBusy(true);
    try {
      const done = await scanPacket({ code: label.code || label.key, kind });
      onDone();
      toast.success(kind === "sent" ? "Marked as dispatched" : "Taken off the pending list", {
        action: { label: "Undo", onClick: () => removePacket(done.scanned, "out").then(onDone).catch((e) => toast.error(errorMessage(e))) },
      });
    } catch (e) {
      toast.error(errorMessage(e, "This packet couldn't be marked"));
      setBusy(false);
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-xl border border-line p-3 text-sm" data-testid={`pending-${label.code || label.key}`}>
      <ProductPhoto file={label.photo} sku={label.sku} />
      <div className="min-w-0 flex-1 basis-48">
        <div className="truncate font-semibold text-ink">{label.buyer || label.order_id || label.code}</div>
        <div className="break-all font-mono text-xs text-muted">{[label.order_id, label.code].filter(Boolean).join(" · ")}</div>
        <div className="text-xs text-ink">{[label.sku, `${label.qty} ${label.qty === 1 ? "piece" : "pieces"}`].filter(Boolean).join(" · ")}</div>
        <div className="text-xs text-muted">{spotName({ shop: label.shop, market: label.channel })} · Label made {dayName(label.day, { day: "numeric", month: "short" })}</div>
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => mark("sent")}>Dispatched</Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => mark("cancelled")} title="The order was cancelled, or its label was made twice">Not going out</Button>
      </div>
    </li>
  );
}

function PendingDialog({ filter, onClose, onChanged }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const turn = useRef(0);
  const load = useCallback((offset = 0, limit = 50) => {
    const mine = ++turn.current;
    return getPendingPackets({ ...filter, offset, limit })
      .then((d) => { if (mine === turn.current) { setData((old) => (offset && old ? { total: d.total, labels: [...old.labels, ...d.labels] } : d)); setError(""); } })
      .catch((e) => mine === turn.current && setError(errorMessage(e, "Couldn't read the pending labels")));
  }, [filter]);
  useEffect(() => { load(); }, [load]);
  const changed = () => { load(0, Math.min(100, Math.max(50, data?.labels.length || 0))); onChanged(); };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-3xl content-start overflow-y-auto" data-testid="pending-dialog">
        <DialogHeader>
          <DialogTitle>Pending for dispatch: {[spotName(filter) || "all shops", filter.day && dayName(filter.day, { day: "numeric", month: "short" })].filter(Boolean).join(", ")}</DialogTitle>
          <DialogDescription>{data ? `${num(data.total)} labels` : "Reading the labels"} whose packet was not scanned as dispatched, the oldest first.</DialogDescription>
        </DialogHeader>
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : !data ? <RowsSkeleton rows={4} height="h-20" />
          : !data.labels.length ? <p className="py-6 text-center text-sm text-muted">Nothing is pending here.</p>
            : <ul className="grid gap-2">{data.labels.map((l) => <PendingRow key={`${l.key}|${l.code}`} label={l} onDone={changed} />)}</ul>}
        {data && data.labels.length < data.total && <Button variant="outline" onClick={() => load(data.labels.length)}>Show more ({num(data.total - data.labels.length)} left)</Button>}
      </DialogContent>
    </Dialog>
  );
}

/** "Pending for dispatch" on top of the Dashboard and of Scan to Chat (slim): a number for each shop on each marketplace, and its days. */
export function PendingStrip({ counts, failed, again, slim, className }) {
  const [filter, setFilter] = useState(null);
  if (!counts) return failed ? <p className={cn("text-sm text-muted", className)}>"Pending for dispatch" could not be loaded. It is tried again in a minute.</p> : slim ? null : <div className={cn("h-32 animate-pulse rounded-2xl bg-sand", className)} />;
  const of = (d, { shop, market }) => d.shop_markets[shop][market].pending;
  const days = [...counts.days].reverse();
  const every = days.reduce((a, d) => a + Object.values(d.shop_markets).reduce((b, m) => b + Object.values(m).reduce((c, x) => c + x.pending, 0), 0), 0);
  const sums = SPOTS.map((s) => days.reduce((a, d) => a + of(d, s), 0));
  const others = every - sums.reduce((a, b) => a + b, 0);
  const chip = "rounded-md border border-red-200 bg-white px-1.5 py-0.5 text-xs font-semibold tabular-nums text-red-800 hover:bg-red-100";
  const tiles = SPOTS.map((spot, i) => {
    const n = sums[i], late = days.filter((d) => of(d, spot) > 0);
    return (
      <div key={spotName(spot)} data-testid={`pending-${spot.shop}-${spot.market}`}
        className={cn("min-w-0 overflow-hidden rounded-xl border", n ? "border-red-200 bg-red-50" : "border-line bg-white")}>
        <div className={cn("truncate border-b px-2.5 py-1 text-xs font-bold", SHOP_STYLE[spot.shop])}>{spotName(spot)}</div>
        <div className={cn("flex flex-wrap items-center gap-x-2 gap-y-1 px-2.5", slim ? "py-1.5" : "py-2.5")}>
          {!counts.start ? <span className={cn("font-heading font-extrabold text-muted", slim ? "text-xl" : "text-3xl")}>–</span> : n ? (
            <button type="button" onClick={() => setFilter(spot)} aria-label={`${spotName(spot)}: ${n} pending for dispatch, open the list`}
              className={cn("font-heading font-extrabold tabular-nums text-red-700 underline decoration-dotted decoration-1 underline-offset-4", slim ? "text-xl" : "text-3xl")}>{num(n)}</button>
          ) : <span className={cn("font-heading font-extrabold text-emerald-700", slim ? "text-xl" : "text-3xl")}>0</span>}
          {late.map((d) => (
            <button key={d.date} type="button" onClick={() => setFilter({ ...spot, day: d.date })} className={chip}
              title={`Labels of ${dayName(d.date, { weekday: "long", day: "numeric", month: "short" })} not dispatched yet`}>{shortDay(d.date, counts.today)}: {num(of(d, spot))}</button>
          ))}
          {counts.start && !n && <span className="text-xs text-emerald-800">All dispatched</span>}
        </div>
      </div>
    );
  });
  const say = !counts.start ? <>Starts with the first packet: choose <b>Dispatched</b> on the Scan to Chat page and scan every packet that leaves.</>
    : <>Labels of the last 7 days whose packet was not scanned as dispatched{counts.start > counts.days[0].date && `, counted from ${dayName(counts.start, { day: "numeric", month: "short" })}`}.</>;
  const rest = others > 0 && <button type="button" onClick={() => setFilter({})} className="text-left text-xs text-red-800 underline underline-offset-2">And {num(others)} from Amazon or without a shop name</button>;
  const dialog = filter && <PendingDialog filter={filter} onClose={() => setFilter(null)} onChanged={again} />;
  if (slim) {
    return (
      <section className={cn("border-b border-line bg-white px-3 py-2", className)} aria-label="Pending for dispatch" data-testid="pending-strip">
        <div className="mb-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h2 className="font-heading text-sm font-extrabold text-ink">Pending for dispatch</h2>
          <span className={cn("text-xs text-muted", counts.start && "hidden sm:inline")}>{say}</span>{rest}
        </div>
        <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">{tiles}</div>
        {dialog}
      </section>
    );
  }
  return (
    <Card className={className} data-testid="pending-strip">
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Truck size={22} weight="duotone" /> Pending for dispatch</CardTitle>
        <CardDescription>{say}{counts.start && " Click a number to see its labels."}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{tiles}</div>
        {rest}
      </CardContent>
      {dialog}
    </Card>
  );
}

function PacketCard({ title, text, days, parts, note, total, testId, ...chart }) {
  const of = ({ shop, market }) => (d) => { const c = d.shop_markets[shop][market]; return { ...c, total: total(c) }; };
  const highest = (shop) => Math.max(1, ...SPOTS.filter((s) => s.shop === shop).flatMap((s) => days.map((d) => of(s)(d).total)));
  const week = (get, k) => days.reduce((a, d) => a + get(d)[k], 0);
  const left = days.reduce((a, d) => a + Object.entries(d.shop_markets).reduce((b, [shop, m]) => b + Object.entries(m).reduce((c, [market, x]) =>
    c + (SPOTS.some((s) => s.shop === shop && s.market === market) ? 0 : total(x)), 0), 0), 0);
  return (
    <Card data-testid={testId}>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div><CardTitle>{title}</CardTitle><CardDescription>{text}</CardDescription></div>
        {parts.length > 1 && <Legend parts={parts} />}
      </CardHeader>
      <CardContent className="grid gap-4 lg:grid-cols-2">
        {SPOTS.map((spot) => {
          const get = of(spot);
          return (
            <ShopGraph key={spotName(spot)} {...spot}>
              <DayChart days={days} of={get} name={`${title}: ${spotName(spot)}`} height={250} most={highest(spot.shop)} parts={parts} note={note((k) => week(get, k))}
                testId={`${testId}-${spot.shop}-${spot.market}`} {...chart} />
              <DayTable days={days} of={get} parts={[...parts, ...(chart.columns || [])]} />
            </ShopGraph>
          );
        })}
        {left > 0 && <p className="text-xs text-muted lg:col-span-2">Not in these graphs: {num(left)} from Amazon, or without a shop name.</p>}
      </CardContent>
    </Card>
  );
}

/** Packets dispatched, and packets that came back, each day of the last 7 days. */
export function PacketGraphs({ counts }) {
  if (!counts) return null;
  const back = BACK.filter((p) => p.key !== "back" || counts.days.some((d) => SPOTS.some((s) => d.shop_markets[s.shop][s.market].back > 0)));
  return (
    <section className="mt-8 space-y-4" data-testid="packets">
      <div>
        <h2 className="flex items-center gap-2 font-heading text-xl font-extrabold text-ink"><Package size={24} weight="duotone" /> Packets</h2>
        <p className="text-sm text-muted">Every packet scanned as Dispatched, RTO or Return on the Scan to Chat page. A packet scanned twice counts once.</p>
      </div>
      <PacketCard title="Packets dispatched each day, last 7 days" days={counts.days} parts={SENT} total={(c) => c.sent} testId="packets-sent"
        text="The bar: packets scanned out that day. In red: labels of that day whose packet still waits."
        note={(week) => `${num(week("sent"))} dispatched in 7 days, ${num(week("labels"))} labels, ${num(week("pending"))} pending`}
        under={(c) => c.pending > 0 && `Pending ${num(c.pending)}`} underInk="#b42318" columns={[{ key: "labels", name: "Labels" }, { key: "pending", name: "Pending" }]}
        more={(c) => [["Labels made this day", c.labels], ["Pending for dispatch", c.pending]]} />
      <PacketCard title="Packets Return / RTO each day, last 7 days" days={counts.days} parts={back} total={(c) => c.rto + c.return + c.back} testId="packets-back"
        text="Packets that came back, on the day they were scanned."
        note={(week) => `${num(week("total"))} came back in 7 days: ${num(week("rto"))} RTO, ${num(week("return"))} return`} />
    </section>
  );
}
