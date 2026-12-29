import { useState } from "react";
import { cn } from "../lib/utils";

// The graphs of the Dashboard: one column for each of the last 7 days, and the same numbers as a table.
export const MARKET = { flipkart: "Flipkart", meesho: "Meesho", amazon: "Amazon" };
export const SHOP = { celed: "CELED HUB", meestuffs: "Meestuffs", unknown: "Shop not known" };
export const SHOP_STYLE = { celed: "border-forest-200 bg-forest-50 text-forest", meestuffs: "border-violet-200 bg-violet-50 text-violet-800", unknown: "border-line bg-sand text-muted" };
export const num = (n) => (n || 0).toLocaleString("en-IN");
export const dayName = (iso, opts) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", opts);

export const Dot = ({ color }) => <span aria-hidden className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color }} />;

// One column a day, every part with its number in the bar (beside it when the part is too thin). A bar of one part has it on top only.
// `of` gives a day's counts; `filter` opens the orders of what the graph shows; `most` sets the same scale for graphs side by side.
// `under`: a second line on top of a bar; `more`: more lines, [name, number], in the box that opens on the bar.
export function DayChart({ days, of, name, parts, height, note, filter, most, onOpen, testId, under = () => "", underInk = "#1F2A1B", more = () => [] }) {
  const [at, setAt] = useState(null);
  const step = [5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000].find((s) => most / s <= 4) || Math.ceil(most / 4);
  const top = Math.ceil(most / step) * step;
  const W = 460, H = height, L = 30, B = 34, T = 32, slot = (W - L - 6) / days.length, bar = 34;
  const y = (v) => T + (H - T - B) * (1 - v / top);
  return (
    <figure className="min-w-0" data-testid={testId}>
      <figcaption className="mb-2 text-sm text-muted">{note}</figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="group" aria-label={`${name}, last 7 days`}>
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
            const open = onOpen && c.total ? (part) => onOpen({ day: d.date, ...filter, ...part }) : undefined;
            const tell = `${dayName(d.date, { weekday: "long", day: "numeric", month: "short" })}: ${[...parts.map((p) => [p.name, c[p.key]]), ...more(c)].map(([n, v]) => `${v} ${n}`).join(", ")}`;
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
                  if (!inside && parts.length > 1) beside = Math.min(mid, beside - 11);
                  return (
                    <g key={p.key} onClick={open ? (e) => { e.stopPropagation(); open(p.filter); } : undefined}>
                      <path d={`M${x},${from}V${a + rad}Q${x},${a} ${x + rad},${a}H${x + bar - rad}Q${x + bar},${a} ${x + bar},${a + rad}V${from}Z`} fill={p.color} />
                      {k > 0 && <rect x={x} width={bar} y={from - 1} height={2} fill="#fff" />}
                      {parts.length > 1 && (
                        <text x={inside ? x + bar / 2 : x + bar + 2} y={(inside ? mid : beside) + 4} textAnchor={inside ? "middle" : "start"}
                          fontSize={inside ? 12 : 10} fontWeight="700" fill={inside ? p.ink : "#1F2A1B"}>{num(c[p.key])}</text>
                      )}
                    </g>
                  );
                })}
                {(c.total > 0 || under(c)) && (
                  <text x={x + bar / 2} y={Math.min(y(c.total), beside - 1) - 19} textAnchor="middle" fontSize="11" fontWeight="700" fill="#1F2A1B">
                    {num(c.total)}{under(c) && <tspan x={x + bar / 2} dy="13" fill={underInk}>{under(c)}</tspan>}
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
            {more(of(days[at])).map(([n, v]) => <div key={n}><b className="tabular-nums">{num(v)}</b> {n}</div>)}
          </div>
        )}
      </div>
    </figure>
  );
}

export function Legend({ parts }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-semibold text-ink">
      {parts.map((p) => <span key={p.key} className="inline-flex items-center gap-1.5"><Dot color={p.color} />{p.name}</span>)}
    </div>
  );
}

// The same numbers as a table.
export function DayTable({ days, of, parts }) {
  return (
    <details className="min-w-0 text-sm">
      <summary className="cursor-pointer text-forest">Show as a table</summary>
      <div className="overflow-x-auto">
        <table className="mt-2 w-full text-right tabular-nums">
          <thead className="text-xs text-muted">
            <tr><th className="py-1 text-left font-medium">Day</th>{parts.map((p) => <th key={p.key} className="px-2 font-medium">{p.name}</th>)}</tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date} className="border-t border-line">
                <th scope="row" className="whitespace-nowrap py-1.5 text-left font-medium">{dayName(d.date, { weekday: "short", day: "numeric", month: "short" })}</th>
                {parts.map((p) => <td key={p.key} className="px-2">{num(of(d)[p.key])}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

// One graph in its frame, named by its shop and marketplace in large letters.
export function ShopGraph({ shop, market, children }) {
  return (
    <div className="min-w-0 overflow-hidden rounded-xl border border-line">
      <h4 className={cn("border-b px-3 py-2 font-heading text-lg font-extrabold", SHOP_STYLE[shop])}>{SHOP[shop]} · {MARKET[market]}</h4>
      <div className="grid gap-3 p-3">{children}</div>
    </div>
  );
}
