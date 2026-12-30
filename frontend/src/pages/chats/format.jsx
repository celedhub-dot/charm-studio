/** How a chat writes its times, days and web links. */
export const fmtTime = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
export const fmtDay = (iso) => new Date(iso).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
const dayStart = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
// Like a phone chat app: "14:05" today, "Yesterday", the weekday this week, then the date.
export function listTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const days = Math.round((dayStart(new Date()) - dayStart(d)) / 86400000);
  if (days <= 0) return fmtTime(iso);
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString([], { weekday: "long" });
  return d.toLocaleDateString([], { day: "2-digit", month: "2-digit", year: "2-digit" });
}
// Web links in messages open in a new tab (as text only: never rendered as HTML).
export function linkify(text) {
  return text.split(/(\bhttps?:\/\/[^\s<>"')]+)/gi).map((part, i) =>
    i % 2 ? (
      <a key={i} href={part} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-[#027EB5] hover:underline">
        {part}
      </a>
    ) : (
      part
    )
  );
}
export function dayLabel(iso) {
  const days = Math.round((dayStart(new Date()) - dayStart(new Date(iso))) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return fmtDay(iso);
}

export function hoursLeft(iso) {
  if (!iso) return 0;
  return Math.max(0, (new Date(iso).getTime() - Date.now()) / 3600000);
}
