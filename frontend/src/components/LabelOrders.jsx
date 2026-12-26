import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { ChatsCircle, HandPalm, CheckCircle, Eye, Question } from "@phosphor-icons/react";
import { getLabelOrders, errorMessage } from "../lib/api";
import { cn } from "../lib/utils";
import { Card, CardContent, CardHeader, CardTitle, CardDescription, Badge, RowsSkeleton } from "./ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "./ui/overlays";
import { Button } from "./ui/button";

// Owner (26 Dec 2026): every label is one order. Real: details given, or none needed. Fake: a name or charm is needed and none came.
const REAL = "#2a78d6";
const FAKE = "#e0662f";
const MARKET = { flipkart: "Flipkart", meesho: "Meesho" };
const SHOP = { celed: "CELED HUB", meestuffs: "Meestuffs", unknown: "Shop not known" };
const PAY = { cod: "COD", prepaid: "Prepaid", unknown: "COD / Prepaid not known" };
const SHOP_STYLE = { celed: "border-forest-200 bg-forest-50 text-forest", meestuffs: "border-violet-200 bg-violet-50 text-violet-800", unknown: "border-line bg-sand text-muted" };
const num = (n) => (n || 0).toLocaleString("en-IN");
const dayName = (iso, opts) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", opts);
const percent = (n, of) => (of ? `${Math.round((n / of) * 100)}%` : "");

// One number that opens its orders.
function Count({ n, filter, onOpen, className, label, testId }) {
  if (!onOpen || !n) return <span className={cn("px-1.5 tabular-nums", !n && "text-muted", className)}>{num(n)}</span>;
  return (
    <button type="button" onClick={() => onOpen(filter)} aria-label={`${label}: ${num(n)} orders, open the list`} data-testid={testId}
      className={cn("rounded-md px-1.5 py-0.5 tabular-nums underline decoration-dotted underline-offset-4 transition-colors hover:bg-sand focus-visible:outline focus-visible:outline-2 focus-visible:outline-forest", className)}>
      {num(n)}
    </button>
  );
}

const Dot = ({ color }) => <span aria-hidden className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color }} />;

function ShopTable({ shop, day, unknown, onOpen }) {
  const cells = [["real", { kind: "real" }], ["fake", { kind: "fake" }], ["cod", { kind: "fake", pay: "cod" }], ["prepaid", { kind: "fake", pay: "prepaid" }]];
  if (unknown) cells.push(["unknown", { kind: "fake", pay: "unknown" }]);
  const row = (name, data, market) => (
    <tr key={name} className={cn("border-t border-line", !market && "font-semibold")}>
      <th scope="row" className="py-2 pl-3 pr-2 text-left font-medium text-ink">{name}</th>
      {cells.map(([k, f]) => (
        <td key={k} className={cn("px-1 py-2 text-right", (k === "cod") && "border-l border-line")}>
          <Count n={data[k]} filter={{ day, shop: shop.key, ...(market ? { market } : {}), ...f }} onOpen={onOpen}
            label={`${shop.name} ${name} ${f.kind} ${f.pay ? PAY[f.pay] : ""}`} testId={`label-${day || "total"}-${shop.key}-${market || "all"}-${k}`} />
        </td>
      ))}
    </tr>
  );
  return (
    <div className="overflow-hidden rounded-xl border border-line">
      <div className={cn("flex items-center justify-between border-b px-3 py-2 text-sm font-bold", SHOP_STYLE[shop.key])}>
        <span>{shop.name}</span>
        <Count n={shop.total} filter={{ day, shop: shop.key }} onOpen={onOpen} label={`${shop.name} all`} />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs text-muted">
              <th className="py-2 pl-3 text-left font-medium"><span className="sr-only">Marketplace</span></th>
              <th className="px-2 text-right font-medium"><span className="inline-flex items-center gap-1"><Dot color={REAL} />Real</span></th>
              <th className="px-2 text-right font-medium"><span className="inline-flex items-center gap-1"><Dot color={FAKE} />Fake</span></th>
              <th className="border-l border-line px-2 text-right font-medium">COD</th>
              <th className="px-2 text-right font-medium">Prepaid</th>
              {unknown && <th className="px-2 text-right font-medium">Not known</th>}
            </tr>
          </thead>
          <tbody>
            {Object.keys(MARKET).map((m) => row(MARKET[m], shop.markets[m], m))}
            {row("Total", shop, "")}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Panel({ title, data, day, onOpen, note }) {
  const id = day || "total";
  const tile = (key, name, n, filter, style, hint) => {
    const inside = (
      <>
        <span className="block text-xs font-semibold">{name}</span>
        <span className="mt-0.5 block font-heading text-2xl font-extrabold tabular-nums text-ink">{num(n)}</span>
        <span className="block min-h-4 text-xs text-muted">{hint}</span>
      </>
    );
    const css = cn("rounded-xl border p-3 text-left", style);
    return onOpen && n ? (
      <button key={key} type="button" onClick={() => onOpen({ day, ...filter })} data-testid={`label-${id}-${key}`} className={cn(css, "hover-lift")}>{inside}</button>
    ) : <div key={key} data-testid={`label-${id}-${key}`} className={css}>{inside}</div>;
  };
  return (
    <Card data-testid={`label-panel-${id}`}>
      <CardHeader className="flex-row items-baseline justify-between">
        <CardTitle>{title}</CardTitle>
        <span className="font-heading text-3xl font-extrabold text-ink"><Count n={data.total} filter={{ day }} onOpen={onOpen} label={title} /></span>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {tile("real", "Real orders", data.real, { kind: "real" }, "border-blue-200 bg-blue-50 text-blue-800", percent(data.real, data.total))}
          {tile("fake", "Fake orders", data.fake, { kind: "fake" }, "border-orange-200 bg-orange-50 text-orange-800", percent(data.fake, data.total))}
          {tile("cod", "Fake: COD", data.cod, { kind: "fake", pay: "cod" }, "border-red-200 bg-red-50 text-red-800", "Payment not received")}
          {tile("prepaid", "Fake: Prepaid", data.prepaid, { kind: "fake", pay: "prepaid" }, "border-emerald-200 bg-emerald-50 text-emerald-800", "Already paid")}
        </div>
        {data.unknown > 0 && (
          <p className="rounded-xl border border-line bg-cream px-3 py-2 text-xs text-muted" data-testid={`label-${id}-unknown`}>
            COD or Prepaid is not known for <Count n={data.unknown} filter={{ day, kind: "fake", pay: "unknown" }} onOpen={onOpen} label="Not known" className="font-semibold text-ink" /> fake
            orders: their labels were made before this was saved. Upload their PDF in <Link to="/labels" className="text-forest underline">Label Studio</Link> once and it fills in.
          </p>
        )}
        <div className="grid gap-3">
          {data.shops.map((s) => <ShopTable key={s.key} shop={s} day={day} unknown={data.unknown > 0} onOpen={onOpen} />)}
        </div>
        {note && <p className="text-xs text-muted">{note}</p>}
      </CardContent>
    </Card>
  );
}

// Real and fake label orders of each day, one small chart per marketplace, on the same scale.
function Trend({ days, onOpen }) {
  const [at, setAt] = useState(null); // { market, i }
  const most = Math.max(1, ...days.flatMap((d) => Object.keys(MARKET).map((m) => d[m].total)));
  const step = [5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000].find((s) => most / s <= 4) || Math.ceil(most / 4);
  const top = Math.ceil(most / step) * step;
  const W = 460, H = 210, L = 34, B = 34, T = 18, slot = (W - L) / days.length, bar = 24;
  const y = (v) => T + (H - T - B) * (1 - v / top);
  const chart = (market) => (
    <figure key={market} className="min-w-0" data-testid={`trend-${market}`}>
      <figcaption className="mb-1 text-sm font-bold text-ink">
        {MARKET[market]} <span className="font-normal text-muted">{num(days.reduce((a, d) => a + d[market].real, 0))} real, {num(days.reduce((a, d) => a + d[market].fake, 0))} fake in 7 days</span>
      </figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="group" aria-label={`${MARKET[market]}: real and fake label orders of the last 7 days`}>
          {Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step).map((v) => (
            <g key={v}>
              <line x1={L} x2={W} y1={y(v)} y2={y(v)} stroke={v ? "#EDE9E0" : "#B9B4A7"} />
              <text x={L - 6} y={y(v) + 3.5} textAnchor="end" fontSize="10" fill="#6B6F63">{num(v)}</text>
            </g>
          ))}
          {days.map((d, i) => {
            const c = d[market], x = L + slot * i + (slot - bar) / 2, on = at?.market === market && at.i === i;
            const cap = (from, to, color) => { // rounded top, flat bottom
              const a = y(to), h = y(from) - a, r = Math.min(4, h);
              return <path d={`M${x},${a + h}V${a + r}Q${x},${a} ${x + r},${a}H${x + bar - r}Q${x + bar},${a} ${x + bar},${a + r}V${a + h}Z`} fill={color} />;
            };
            const tell = `${dayName(d.date, { weekday: "long", day: "numeric", month: "short" })}: ${c.real} real, ${c.fake} fake`;
            const open = onOpen && c.total ? () => onOpen({ day: d.date, market }) : undefined;
            return (
              <g key={d.date} tabIndex={0} role={open ? "button" : "img"} aria-label={tell} onClick={open} style={{ cursor: open ? "pointer" : "default", outline: "none" }}
                onKeyDown={(e) => open && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open())}
                onMouseEnter={() => setAt({ market, i })} onMouseLeave={() => setAt(null)} onFocus={() => setAt({ market, i })} onBlur={() => setAt(null)}>
                <rect x={L + slot * i} y={T - 14} width={slot} height={H - T} fill={on ? "#F7F5F0" : "transparent"} />
                {c.real > 0 && (c.fake ? <rect x={x} width={bar} y={y(c.real)} height={y(0) - y(c.real)} fill={REAL} /> : cap(0, c.real, REAL))}
                {c.fake > 0 && cap(c.real, c.total, FAKE)}
                {c.real > 0 && c.fake > 0 && <rect x={x} width={bar} y={y(c.real) - 1} height={2} fill="#fff" />}
                <text x={x + bar / 2} y={y(c.total) - 5} textAnchor="middle" fontSize="11" fontWeight="600" fill="#1F2A1B">{c.total ? num(c.total) : ""}</text>
                <text x={x + bar / 2} y={H - 18} textAnchor="middle" fontSize="11" fill="#1F2A1B">{dayName(d.date, { weekday: "short" })}</text>
                <text x={x + bar / 2} y={H - 5} textAnchor="middle" fontSize="10" fill="#6B6F63">{dayName(d.date, { day: "numeric", month: "short" })}</text>
              </g>
            );
          })}
        </svg>
        {at?.market === market && (
          <div className="pointer-events-none absolute -top-2 z-10 rounded-lg border border-line bg-white px-3 py-2 text-xs shadow-lift"
            style={at.i < days.length / 2 ? { left: `${((L + slot * (at.i + 1)) / W) * 100}%` } : { right: `${((W - L - slot * at.i) / W) * 100}%` }}>
            <div className="font-semibold text-ink">{dayName(days[at.i].date, { weekday: "short", day: "numeric", month: "short" })}</div>
            <div className="flex items-center gap-1.5"><Dot color={REAL} /><b className="tabular-nums">{num(days[at.i][market].real)}</b> real</div>
            <div className="flex items-center gap-1.5"><Dot color={FAKE} /><b className="tabular-nums">{num(days[at.i][market].fake)}</b> fake {percent(days[at.i][market].fake, days[at.i][market].total)}</div>
          </div>
        )}
      </div>
    </figure>
  );
  return (
    <Card data-testid="label-trend">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Last 7 days, day by day</CardTitle>
          <CardDescription>Label orders by the day the label was made.</CardDescription>
        </div>
        <div className="flex gap-4 text-xs text-ink">
          <span className="inline-flex items-center gap-1.5"><Dot color={REAL} />Real</span>
          <span className="inline-flex items-center gap-1.5"><Dot color={FAKE} />Fake</span>
        </div>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-2">
        {Object.keys(MARKET).map(chart)}
        <details className="text-sm lg:col-span-2">
          <summary className="cursor-pointer text-forest">Show as a table</summary>
          <div className="overflow-x-auto">
            <table className="mt-2 w-full text-right tabular-nums">
              <thead className="text-xs text-muted">
                <tr><th className="py-1 text-left font-medium">Day</th><th className="font-medium">Flipkart real</th><th className="font-medium">Flipkart fake</th><th className="font-medium">Meesho real</th><th className="font-medium">Meesho fake</th></tr>
              </thead>
              <tbody>
                {days.map((d) => (
                  <tr key={d.date} className="border-t border-line">
                    <th scope="row" className="py-1.5 text-left font-medium">{dayName(d.date, { weekday: "short", day: "numeric", month: "short" })}</th>
                    <td>{d.flipkart.real}</td><td>{d.flipkart.fake}</td><td>{d.meesho.real}</td><td>{d.meesho.fake}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </CardContent>
    </Card>
  );
}

const LEVEL = {
  stop: { icon: HandPalm, style: "border-red-200 bg-red-50 text-red-900", name: "Hold" },
  ask: { icon: Question, style: "border-amber-200 bg-amber-50 text-amber-900", name: "Ask first" },
  watch: { icon: Eye, style: "border-line bg-cream text-ink", name: "Watch" },
  ok: { icon: CheckCircle, style: "border-emerald-200 bg-emerald-50 text-emerald-900", name: "Fine" },
};

function OrderRow({ o }) {
  const { icon: Icon, style, name } = LEVEL[o.level] || LEVEL.ask;
  const place = o.address || [o.city, o.state, o.pincode].filter(Boolean).join(", ");
  return (
    <li className="grid gap-3 rounded-xl border border-line p-3 text-sm md:grid-cols-3" data-testid={`label-order-${o.order_id}`}>
      <div className="min-w-0">
        <div className="break-all font-mono font-semibold text-ink">{o.order_id}</div>
        <div className="mt-1 flex flex-wrap gap-1.5">
          <Badge variant={o.real ? "default" : "accent"}>{o.real ? "Real" : "Fake"}</Badge>
          <Badge variant={o.payment === "cod" ? "danger" : "neutral"}>{o.payment ? PAY[o.payment] : "Payment not known"}</Badge>
        </div>
        <div className="mt-1 text-xs text-muted">{SHOP[o.shop]} · {MARKET[o.market]} · Label {o.day && dayName(o.day, { day: "numeric", month: "short" })}</div>
        <div className="mt-1 text-ink">{o.product || o.sku || "Product not read from the label"} <span className="text-muted">× {o.qty}</span></div>
        {(o.name || o.charm) && <div className="mt-0.5 text-xs text-muted">{[o.name && `Name: ${o.name}`, o.charm && `Charm: ${o.charm}`].filter(Boolean).join(" · ")}</div>}
      </div>
      <div className="min-w-0">
        <div className="font-semibold text-ink">{o.buyer}</div>
        <div className="text-xs text-muted">{place}</div>
        <div className="mt-1 text-ink">{o.phone ? `+${o.phone}` : <span className="text-xs text-muted">No phone number on record</span>}</div>
        {o.chat && (
          <Link className="mt-1 inline-flex items-center gap-1 text-forest underline" to={"/chats?" + new URLSearchParams({ phone: o.chat.phone, number: o.chat.number })}>
            <ChatsCircle size={15} /> Open chat
          </Link>
        )}
      </div>
      <div className={cn("flex gap-2 self-start rounded-lg border p-2.5 text-xs leading-relaxed", style)}>
        <Icon size={18} weight="duotone" className="shrink-0" />
        <span><b>{name}.</b> {o.action}</span>
      </div>
    </li>
  );
}

function OrdersDialog({ filter, setFilter }) {
  const [data, setData] = useState(null);
  const [more, setMore] = useState(false);
  const turn = useRef(0);
  const load = (offset) => {
    const mine = offset ? turn.current : ++turn.current;
    return getLabelOrders({ ...filter, offset, limit: 50 })
      .then((d) => mine === turn.current && setData((old) => (offset && old ? { total: d.total, orders: [...old.orders, ...d.orders] } : d)))
      .catch((e) => mine === turn.current && toast.error(errorMessage(e, "Could not load these orders")));
  };
  useEffect(() => {
    if (!filter) return;
    setData(null);
    load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);
  if (!filter) return null;
  const when = filter.day === "today" ? "Today" : filter.day ? dayName(filter.day, { day: "numeric", month: "short" }) : "All days";
  const title = [when, SHOP[filter.shop], MARKET[filter.market]].filter(Boolean).join(" · ");
  const chips = [["All", {}], ["Real", { kind: "real" }], ["Fake", { kind: "fake" }], ["Fake: COD", { kind: "fake", pay: "cod" }], ["Fake: Prepaid", { kind: "fake", pay: "prepaid" }]];
  if (filter.pay === "unknown") chips.push(["Fake: not known", { kind: "fake", pay: "unknown" }]);
  const { kind, pay, ...rest } = filter;
  return (
    <Dialog open onOpenChange={(open) => !open && setFilter(null)}>
      <DialogContent className="max-w-5xl content-start" data-testid="label-orders-dialog">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{data ? `${num(data.total)} label orders, newest first.` : "Loading…"} Each has the customer, the product and a suggestion for what to do.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-2">
          {chips.map(([name, f]) => {
            const on = (kind || "") === (f.kind || "") && (pay || "") === (f.pay || "");
            return (
              <button key={name} type="button" aria-pressed={on} onClick={() => setFilter({ ...rest, ...f })}
                className={cn("rounded-full border px-3 py-1 text-xs font-semibold", on ? "border-forest bg-forest text-white" : "border-line bg-white text-ink hover:bg-sand")}>
                {name}
              </button>
            );
          })}
        </div>
        {!data ? <RowsSkeleton rows={4} height="h-24" /> : data.orders.length === 0 ? <p className="py-8 text-center text-sm text-muted">No orders here.</p> : (
          <ul className="grid gap-2">{data.orders.map((o) => <OrderRow key={o.order_id} o={o} />)}</ul>
        )}
        {data && data.orders.length < data.total && (
          <Button variant="outline" disabled={more} onClick={() => { setMore(true); load(data.orders.length).finally(() => setMore(false)); }} data-testid="label-orders-more">
            {more ? "Loading…" : `Show more (${num(data.total - data.orders.length)} left)`}
          </Button>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function LabelOrders({ counts }) {
  const [filter, setFilter] = useState(null);
  const onOpen = counts.can_list ? setFilter : undefined;
  return (
    <section className="mt-8 space-y-4" data-testid="label-orders">
      <div>
        <h2 className="font-heading text-xl font-extrabold text-ink">Orders by label</h2>
        <p className="text-sm text-muted">
          <b className="text-ink">Real:</b> a name or charm is given, or the product needs none. <b className="text-ink">Fake:</b> a name or charm is needed and none is given.
          {onOpen && " Click any number to see its orders."}
        </p>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Total label orders" data={counts.total} day="" onOpen={onOpen}
          note={counts.since && `Counts every label saved since ${dayName(counts.since, { day: "numeric", month: "short", year: "numeric" })}.`} />
        <Panel title="Today's label orders" data={counts.today} day="today" onOpen={onOpen} />
      </div>
      <Trend days={counts.days} onOpen={onOpen} />
      <OrdersDialog filter={filter} setFilter={setFilter} />
    </section>
  );
}
