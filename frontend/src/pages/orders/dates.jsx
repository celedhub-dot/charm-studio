/** The Orders screen's filters by date: today, yesterday or picked dates. */
export const dayStart = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
export const toInput = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const fromInput = (v) => {
  const [y, m, d] = v.split("-").map(Number);
  return new Date(y, m - 1, d);
};
export const niceDay = (d) => d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });

export const EMPTY_FILTERS = { date: "any", from: "", to: "", phone: "", orderId: "" };
const DATE_MODES = [
  ["any", "Any date"],
  ["today", "Today"],
  ["yesterday", "Yesterday"],
  ["custom", "Pick dates"],
];

/** {start, end, title} for a date filter; null for "any"; {error} when the picked dates are incomplete. */
export function dateRange(mode, from, to) {
  const today = dayStart(new Date());
  let first;
  let last;
  if (mode === "any") return null;
  if (mode === "today") first = last = today;
  else if (mode === "yesterday") first = last = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  else {
    if (!from) return { error: "Pick a date" };
    first = fromInput(from);
    last = to ? fromInput(to) : first; // one date = that whole day
    if (last < first) return { error: "The end date is before the start date" };
  }
  const end = new Date(last.getFullYear(), last.getMonth(), last.getDate() + 1);
  const title = first.getTime() === last.getTime() ? niceDay(first) : `${niceDay(first)} to ${niceDay(last)}`;
  return { start: first, end, title };
}

export function DateModeButtons({ value, onChange, testPrefix, allowAny = true }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {DATE_MODES.filter(([v]) => allowAny || v !== "any").map(([v, l]) => (
        <button
          key={v}
          type="button"
          data-testid={`${testPrefix}-${v}`}
          onClick={() => onChange(v)}
          className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors ${
            value === v ? "border-forest bg-forest-50 text-forest" : "border-line text-muted hover:border-forest/40"
          }`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}
