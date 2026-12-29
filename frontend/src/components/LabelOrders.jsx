import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { ChatsCircle, HandPalm, CheckCircle, Eye, Question } from "@phosphor-icons/react";
import { getLabelOrders, errorMessage } from "../lib/api";
import { cn } from "../lib/utils";
import { Card, CardContent, CardHeader, CardTitle, CardDescription, Badge, RowsSkeleton } from "./ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "./ui/overlays";
import { Button } from "./ui/button";

// Owner (26 and 29 Dec 2026): every uploaded label is one order, also when its finished PDF was never downloaded.
// Real: details given, or none needed. Fake: a name or charm is needed and none came.
const REAL = "#2a78d6";
const FAKE = "#e0662f";
const COD = "#d92d20"; // Fake COD is red everywhere (owner, 26 Dec 2026)
const PREPAID = "#f0a020";
const UNKNOWN = "#a8a698";
const MARKET = { flipkart: "Flipkart", meesho: "Meesho", amazon: "Amazon" };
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

// "TOTAL label orders" / "TODAY'S label orders": the first word big, each in its own colour.
export function BigTitle({ children, today }) {
  const [first, ...rest] = String(children).split(" ");
  return (
    <h3 className="font-heading text-lg font-bold text-ink">
      <span className={cn("mr-1 text-3xl font-black uppercase tracking-tight", today ? "text-terracotta" : "text-forest")}>{first}</span> {rest.join(" ")}
    </h3>
  );
}

function ShopTable({ shop, day, unknown, onOpen }) {
  const cells = [["real", { kind: "real" }], ["fake", { kind: "fake" }], ["cod", { kind: "fake", pay: "cod" }], ["prepaid", { kind: "fake", pay: "prepaid" }]];
  if (unknown) cells.push(["unknown", { kind: "fake", pay: "unknown" }]);
  const row = (name, data, market) => (
    <tr key={name} className={cn("border-t border-line", !market && "font-semibold")}>
      <th scope="row" className="py-2 pl-3 pr-2 text-left font-medium text-ink">{name}</th>
      {cells.map(([k, f]) => (
        <td key={k} className={cn("px-1 py-2 text-right", (k === "cod") && "border-l border-line")}>
          <Count n={data[k]} filter={{ day, shop: shop.key, ...(market ? { market } : {}), ...f }} onOpen={onOpen} className={k === "cod" && data[k] ? "font-bold text-red-700" : ""}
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
              <th className="border-l border-line px-2 text-right font-bold text-red-700"><span className="inline-flex items-center gap-1"><Dot color={COD} />COD</span></th>
              <th className="px-2 text-right font-medium"><span className="inline-flex items-center gap-1"><Dot color={PREPAID} />Prepaid</span></th>
              {unknown && <th className="px-2 text-right font-medium">Not known</th>}
            </tr>
          </thead>
          <tbody>
            {Object.keys(MARKET).filter((m) => m !== "amazon" || shop.markets[m]?.total > 0).map((m) => row(MARKET[m], shop.markets[m], m))}
            {row("Total", shop, "")}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Panel({ title, data, day, onOpen, note }) {
  const id = day || "total";
  const tile = (key, name, n, filter, style, hint, solid) => {
    const inside = (
      <>
        <span className="block text-xs font-semibold">{name}</span>
        <span className={cn("mt-0.5 block font-heading text-2xl font-extrabold tabular-nums", !solid && "text-ink")}>{num(n)}</span>
        <span className={cn("block min-h-4 text-xs", solid ? "text-white" : "text-muted")}>{hint}</span>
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
        <BigTitle today={!!day}>{title}</BigTitle>
        <span className="font-heading text-3xl font-extrabold text-ink"><Count n={data.total} filter={{ day }} onOpen={onOpen} label={title} /></span>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {tile("real", "Real orders", data.real, { kind: "real" }, "border-blue-200 bg-blue-50 text-blue-800", percent(data.real, data.total))}
          {tile("fake", "Fake orders", data.fake, { kind: "fake" }, "border-orange-200 bg-orange-50 text-orange-800", percent(data.fake, data.total))}
          {tile("cod", "Fake: COD", data.cod, { kind: "fake", pay: "cod" }, "border-red-700 bg-red-600 text-white", "Payment not received", true)}
          {tile("prepaid", "Fake: Prepaid", data.prepaid, { kind: "fake", pay: "prepaid" }, "border-amber-300 bg-amber-50 text-amber-900", "Already paid")}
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

const PARTS = [
  { key: "real", name: "Real", color: REAL, ink: "#fff", filter: { kind: "real" } },
  { key: "cod", name: "Fake COD", color: COD, ink: "#fff", filter: { kind: "fake", pay: "cod" } },
  { key: "prepaid", name: "Fake Prepaid", color: PREPAID, ink: "#1F2A1B", filter: { kind: "fake", pay: "prepaid" } },
  { key: "unknown", name: "Fake, COD / Prepaid not known", color: UNKNOWN, ink: "#1F2A1B", filter: { kind: "fake", pay: "unknown" } },
];

// One shop or marketplace, one column a day, every part with its number in the bar (beside it when the part is too thin).
// `of` gives a day's counts; `filter` opens the orders of what the graph shows; `most` sets the same scale for graphs side by side.
function DayChart({ days, of, name, sub, parts, height, note, filter, most, onOpen, testId }) {
  const [at, setAt] = useState(null);
  const step = [5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000].find((s) => most / s <= 4) || Math.ceil(most / 4);
  const top = Math.ceil(most / step) * step;
  const W = 460, H = height, L = 30, B = 34, T = 32, slot = (W - L - 6) / days.length, bar = 34;
  const y = (v) => T + (H - T - B) * (1 - v / top);
  return (
    <figure className="min-w-0" data-testid={testId}>
      <figcaption className="mb-2 text-ink">
        <span className="font-heading text-lg font-extrabold">{name}</span>
        {sub && <span className="text-sm font-bold text-muted"> ({sub})</span>}
        <span className="block text-sm text-muted">{note}</span>
      </figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="group" aria-label={`${name}${sub ? ` (${sub})` : ""}, last 7 days`}>
          {Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step).map((v) => (
            <g key={v}>
              <line x1={L} x2={W} y1={y(v)} y2={y(v)} stroke={v ? "#EDE9E0" : "#B9B4A7"} />
              <text x={L - 5} y={y(v) + 3.5} textAnchor="end" fontSize="10" fill="#6B6F63">{num(v)}</text>
            </g>
          ))}
          {days.map((d, i) => {
            const c = of(d), x = L + slot * i + (slot - bar) / 2;
            const shown = parts.filter((p) => c[p.key] > 0);
            let sum = 0, beside = Infinity;
            const open = onOpen && c.total ? (more) => onOpen({ day: d.date, ...filter, ...more }) : undefined;
            const tell = `${dayName(d.date, { weekday: "long", day: "numeric", month: "short" })}: ${parts.map((p) => `${c[p.key]} ${p.name}`).join(", ")}`;
            return (
              <g key={d.date} tabIndex={0} role={open ? "button" : "img"} aria-label={tell} onClick={open && (() => open({}))} style={{ cursor: open ? "pointer" : "default", outline: "none" }}
                onKeyDown={(e) => open && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open({}))}
                onMouseEnter={() => setAt(i)} onMouseLeave={() => setAt(null)} onFocus={() => setAt(i)} onBlur={() => setAt(null)}>
                <rect x={L + slot * i} y={0} width={slot} height={H} fill={at === i ? "#F7F5F0" : "transparent"} />
                {shown.map((p, k) => {
                  const from = y(sum);
                  sum += c[p.key];
                  const a = y(sum), h = from - a, last = k === shown.length - 1, rad = last ? Math.min(4, h) : 0, inside = h >= 13;
                  const mid = a + h / 2;
                  if (!inside) beside = Math.min(mid, beside - 11);
                  return (
                    <g key={p.key} onClick={open ? (e) => { e.stopPropagation(); open(p.filter); } : undefined}>
                      <path d={`M${x},${from}V${a + rad}Q${x},${a} ${x + rad},${a}H${x + bar - rad}Q${x + bar},${a} ${x + bar},${a + rad}V${from}Z`} fill={p.color} />
                      {k > 0 && <rect x={x} width={bar} y={from - 1} height={2} fill="#fff" />}
                      <text x={inside ? x + bar / 2 : x + bar + 2} y={(inside ? mid : beside) + 4} textAnchor={inside ? "middle" : "start"}
                        fontSize={inside ? 12 : 10} fontWeight="700" fill={inside ? p.ink : "#1F2A1B"}>{num(c[p.key])}</text>
                    </g>
                  );
                })}
                {c.total > 0 && (
                  <text x={x + bar / 2} y={y(c.total) - 19} textAnchor="middle" fontSize="11" fontWeight="700" fill="#1F2A1B">
                    {num(c.total)}<tspan x={x + bar / 2} dy="13">Fake {num(c.fake)}</tspan>
                  </text>
                )}
                <text x={x + bar / 2} y={H - 18} textAnchor="middle" fontSize="11" fill="#1F2A1B">{dayName(d.date, { weekday: "short" })}</text>
                <text x={x + bar / 2} y={H - 5} textAnchor="middle" fontSize="10" fill="#6B6F63">{dayName(d.date, { day: "numeric", month: "short" })}</text>
              </g>
            );
          })}
        </svg>
        {at !== null && (
          <div className="pointer-events-none absolute -top-2 z-10 whitespace-nowrap rounded-lg border border-line bg-white px-3 py-2 text-xs shadow-lift"
            style={at < days.length / 2 ? { left: `${((L + slot * (at + 1)) / W) * 100}%` } : { right: `${((W - L - slot * at) / W) * 100}%` }}>
            <div className="font-semibold text-ink">{dayName(days[at].date, { weekday: "short", day: "numeric", month: "short" })}</div>
            {parts.filter((p) => p.key !== "unknown" || of(days[at]).unknown > 0).map((p) => (
              <div key={p.key} className="flex items-center gap-1.5"><Dot color={p.color} /><b className="tabular-nums">{num(of(days[at])[p.key])}</b> {p.name}</div>
            ))}
          </div>
        )}
      </div>
    </figure>
  );
}

function Legend({ parts }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-semibold text-ink">
      {parts.map((p) => <span key={p.key} className="inline-flex items-center gap-1.5"><Dot color={p.color} />{p.name}</span>)}
    </div>
  );
}

// The same numbers as a table. columns: [{ name, of }]
function DayTable({ days, columns, parts, wide }) {
  return (
    <details className={wide ? "min-w-0 text-sm lg:col-span-2" : "min-w-0 text-sm"}>
      <summary className="cursor-pointer text-forest">Show as a table</summary>
      <div className="overflow-x-auto">
        <table className="mt-2 w-full text-right tabular-nums">
          <thead className="text-xs text-muted">
            <tr><th className="py-1 text-left font-medium">Day</th>{columns.flatMap((c) => parts.map((p) => <th key={c.name + p.key} className="px-2 font-medium">{[c.name, p.name].filter(Boolean).join(" ")}</th>))}</tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date} className="border-t border-line">
                <th scope="row" className="whitespace-nowrap py-1.5 text-left font-medium">{dayName(d.date, { weekday: "short", day: "numeric", month: "short" })}</th>
                {columns.flatMap((c) => parts.map((p) => <td key={c.name + p.key} className="px-2">{c.of(d)[p.key]}</td>))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

const TREND_TITLE = "Real and Fake each day, last 7 days";
const TREND_TEXT = "On top of each bar: all orders of that day, and how many are fake.";
const TREND_MARKETS = ["flipkart", "meesho"];
const TREND_SHOPS = ["celed", "meestuffs"];

// The last 7 days in real and fake: a graph for each shop (owner, 29 Dec 2026), then one for each marketplace.
function Trend({ days, shops, onOpen }) {
  const week = (of, k) => days.reduce((a, d) => a + (of(d)?.[k] || 0), 0);
  const highest = (ofs) => Math.max(1, ...days.flatMap((d) => ofs.map((of) => of(d).total)));
  const partsOf = (ofs) => PARTS.filter((p) => p.key !== "unknown" || ofs.some((of) => week(of, "unknown") > 0));
  const note = (of) => `${num(week(of, "real"))} real, ${num(week(of, "fake"))} fake (${num(week(of, "cod"))} COD) in 7 days`;
  const names = { celed: "CELED", meestuffs: "Meestuffs", unknown: "shop not known" };
  const whose = (m) => (shops?.[m]?.length ? shops[m] : TREND_SHOPS).map((k) => names[k]).join(" + ");
  const market = Object.fromEntries(TREND_MARKETS.map((m) => [m, (d) => d[m]]));
  const parts = partsOf(Object.values(market));
  const noShop = week((d) => d.shops?.unknown, "total");
  const amazon = week((d) => d.amazon, "total");
  return (
    <>
      {days.every((d) => d.shops) && (
        <div className="grid gap-4 xl:grid-cols-2">
          {TREND_SHOPS.map((shop) => {
            const of = (d) => d.shops[shop];
            const own = partsOf([of]);
            return (
              <Card key={shop} data-testid={`label-trend-${shop}`}>
                <CardHeader className="gap-2">
                  <CardTitle>{SHOP[shop]}: {TREND_TITLE}</CardTitle>
                  <CardDescription>{TREND_TEXT}</CardDescription>
                  <Legend parts={own} />
                </CardHeader>
                <CardContent className="grid gap-4">
                  <DayChart days={days} of={of} name={SHOP[shop]} sub="all marketplaces" height={340} most={highest([of])} filter={{ shop }} onOpen={onOpen}
                    testId={`trend-${shop}`} parts={own} note={note(of)} />
                  <DayTable days={days} columns={[{ name: "", of }]} parts={own} />
                </CardContent>
              </Card>
            );
          })}
          {noShop > 0 && (
            <p className="text-xs text-muted xl:col-span-2" data-testid="trend-no-shop">
              {num(noShop)} orders of these days have no shop name on their label, so they are in neither graph.
            </p>
          )}
        </div>
      )}
      <Card data-testid="label-trend">
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle>Flipkart and Meesho: {TREND_TITLE}</CardTitle>
            <CardDescription>{TREND_TEXT}</CardDescription>
          </div>
          <Legend parts={parts} />
        </CardHeader>
        <CardContent className="grid gap-6 lg:grid-cols-2">
          {TREND_MARKETS.map((m) => (
            <DayChart key={m} days={days} of={market[m]} name={MARKET[m]} sub={whose(m)} height={340} most={highest(Object.values(market))} filter={{ market: m }} onOpen={onOpen}
              testId={`trend-${m}`} parts={parts} note={note(market[m])} />
          ))}
          {amazon > 0 && <p className="text-xs text-muted lg:col-span-2">Amazon had {num(amazon)} {amazon === 1 ? "order" : "orders"} in these 7 days, counted in the numbers and shop graphs above.</p>}
          <DayTable wide days={days} columns={TREND_MARKETS.map((m) => ({ name: MARKET[m], of: market[m] }))} parts={parts} />
        </CardContent>
      </Card>
    </>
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
          <Badge variant={o.payment === "cod" ? "danger" : "neutral"} className={!o.real && o.payment === "cod" ? "bg-red-600 text-white" : ""}>{o.payment ? PAY[o.payment] : "Payment not known"}</Badge>
        </div>
        <div className="mt-1 text-xs text-muted">{SHOP[o.shop]} · {MARKET[o.market] || "Marketplace not known"} · Label {o.day && dayName(o.day, { day: "numeric", month: "short" })}</div>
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
          Every uploaded label is counted, one for each Order ID. <b className="text-ink">Real:</b> a name or charm is given, or the product needs none. <b className="text-ink">Fake:</b> a name or charm is needed and none is given.
          {onOpen && " Click any number to see its orders."}
        </p>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Total label orders" data={counts.total} day="" onOpen={onOpen}
          note={counts.since && `Counts every label uploaded since ${dayName(counts.since, { day: "numeric", month: "short", year: "numeric" })}.`} />
        <Panel title="Today's label orders" data={counts.today} day="today" onOpen={onOpen} />
      </div>
      <Trend days={counts.days} shops={counts.days_shops} onOpen={onOpen} />
      <OrdersDialog filter={filter} setFilter={setFilter} />
    </section>
  );
}
