import { useEffect, useState } from "react";
import { useLocation, useNavigate, createSearchParams } from "react-router";
import { Package, Star, X } from "@phosphor-icons/react";
import { getChatAlerts } from "../lib/api";
import { cn, formatDate } from "../lib/utils";

// Owner (20 Dec 2026): a new message on an Important chat, or one about a bulk order, pops up at the side of every
// page. It stays until it is opened or closed, or somebody reads the chat.
const STORE = "chat-alerts-closed";
const SHOWN = 3;
const readClosed = () => {
  try {
    const ids = JSON.parse(localStorage.getItem(STORE) || "[]");
    return Array.isArray(ids) ? ids : [];
  } catch {
    return [];
  }
};

export default function ChatAlerts() {
  const [alerts, setAlerts] = useState([]);
  const [closed, setClosed] = useState(readClosed);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    let alive = true;
    const load = () => getChatAlerts().then((rows) => alive && setAlerts(rows)).catch(() => {});
    load();
    const timer = setInterval(load, 10000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  const close = (ids) => {
    const next = [...new Set([...readClosed(), ...ids])].slice(-300);
    setClosed(next);
    try {
      localStorage.setItem(STORE, JSON.stringify(next));
    } catch { /* private window: closed until the page is reloaded */ }
  };
  const open = (a) => {
    close([a.id]);
    navigate(`/chats?${createSearchParams({ number: a.number_label, phone: a.customer_phone })}`);
  };

  const here = new URLSearchParams(location.search);
  const onScreen = (a) => location.pathname === "/chats" && here.get("phone") === a.customer_phone && here.get("number") === a.number_label;
  const waiting = alerts.filter((a) => !closed.includes(a.id) && !onScreen(a));
  if (!waiting.length) return null;

  return (
    <div className="fixed right-4 top-20 z-50 w-80 max-w-[calc(100vw-2rem)] space-y-2" role="region" aria-label="New chat alerts"
      aria-live="polite" data-testid="chat-alerts">
      {waiting.slice(0, SHOWN).map((a) => {
        const Icon = a.bulk ? Package : Star;
        return (
          <div key={a.id} data-testid="chat-alert"
            className={cn("rounded-xl border border-l-4 border-line bg-white p-3 shadow-lift animate-in slide-in-from-right",
              a.bulk ? "border-l-terracotta" : "border-l-forest")}>
            <div className="flex items-center gap-2">
              <Icon size={18} weight="fill" className={a.bulk ? "text-terracotta" : "text-forest"} />
              <span className="flex-1 text-xs font-bold uppercase tracking-wide text-ink">
                {a.bulk ? (a.important ? "Bulk order · Important" : "Bulk order") : "Important Chat/Order"}
              </span>
              <button type="button" onClick={() => close([a.id])} aria-label="Close this alert"
                className="rounded-lg p-1 text-muted hover:bg-sand hover:text-ink"><X size={16} /></button>
            </div>
            <button type="button" onClick={() => open(a)} className="mt-1 block w-full text-left">
              <span className="block truncate text-sm font-semibold text-ink">{a.name || `+${a.customer_phone}`}</span>
              <span className="line-clamp-3 break-words text-sm text-ink">{a.text}</span>
              <span className="mt-1 block text-xs text-muted">{a.number_label} · {formatDate(a.at)}</span>
              <span className="mt-2 inline-block rounded-lg bg-forest px-3 py-1.5 text-xs font-semibold text-white">Open chat</span>
            </button>
          </div>
        );
      })}
      {waiting.length > 1 && (
        <div className="flex items-center justify-between rounded-xl border border-line bg-white px-3 py-2 text-xs shadow-lift">
          <span className="text-muted">{waiting.length > SHOWN ? `${waiting.length - SHOWN} more waiting` : `${waiting.length} alerts`}</span>
          <button type="button" className="font-semibold text-forest hover:underline"
            onClick={() => close(waiting.map((a) => a.id))}>Close all</button>
        </div>
      )}
    </div>
  );
}
