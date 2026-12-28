import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";
import {
  MagnifyingGlass,
  PaperPlaneRight,
  ArrowLeft,
  Check,
  Checks,
  WarningCircle,
  Robot,
  User,
  DeviceMobile,
  ArrowsClockwise,
  FloppyDisk,
  ChatsTeardrop,
  Clock,
  Copy,
  Trash,
  Package,
  Plus,
  FileText,
  SealCheck,
  Paperclip,
  X,
  Info,
  Archive,
  PushPin,
  BellSlash,
  UsersThree,
  Pause,
  Play,
  PencilSimple,
  Star,
  NotePencil,
  ClipboardText,
} from "@phosphor-icons/react";
import {
  getConversations,
  getThread,
  sendInboxMessage,
  sendInboxMedia,
  readOrdersAgain,
  editPending,
  dropPending,
  deleteChat,
  deleteChats,
  deleteMessages,
  getUnread,
  updateOrder,
  deleteOrder,
  createOrder,
  bulkOrders,
  chatNumbers,
  setBotPaused,
  updateStaffInquiry,
  confirmExtraCharms,
  errorMessage,
} from "../lib/api";
import { Input, Label, Textarea, Badge, Spinner, RowsSkeleton } from "../components/ui/primitives";
import { SimpleSelect, ConfirmDialog } from "../components/ui/overlays";
import { Button } from "../components/ui/button";
import { EmptyState, SourceBadge } from "../components/common";
import { cn, timeAgo } from "../lib/utils";
import TemplateDialog from "../components/TemplateDialog";
import MessageMedia, { fmtSize } from "../components/MessageMedia";
import MediaViewer, { isViewable } from "../components/MediaViewer";
import RereadButton from "../components/RereadButton";
import ContactInfo, { Avatar, fmtPhone } from "../components/ContactInfo";
import ChatMenu from "../components/ChatMenu";
import ImportantNoteDialog from "../components/ImportantNoteDialog";
import TeamComposer from "../components/TeamComposer";
import { useSession } from "../lib/session";

const ORDER_FIELDS = ["order_id", "product_name", "caption", "colour", "charm", "quantity", "notes", "buyer_name"];
const fmtTime = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const fmtDay = (iso) => new Date(iso).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
const dayStart = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
// Like a phone chat app: "14:05" today, "Yesterday", the weekday this week, then the date.
function listTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const days = Math.round((dayStart(new Date()) - dayStart(d)) / 86400000);
  if (days <= 0) return fmtTime(iso);
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString([], { weekday: "long" });
  return d.toLocaleDateString([], { day: "2-digit", month: "2-digit", year: "2-digit" });
}
// Web links in messages open in a new tab (as text only: never rendered as HTML).
function linkify(text) {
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
function dayLabel(iso) {
  const days = Math.round((dayStart(new Date()) - dayStart(new Date(iso))) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return fmtDay(iso);
}

function hoursLeft(iso) {
  if (!iso) return 0;
  return Math.max(0, (new Date(iso).getTime() - Date.now()) / 3600000);
}

const CHATS_STEP = 60; // chats loaded at a time
const CHATS_MAX = 1000; // the server's limit

/** Chats already on screen that match what is being typed, shown until the server's full search answers. */
function quickMatches(chats, typed) {
  const text = typed.toLowerCase();
  const digits = typed.replace(/\D/g, "");
  return chats.filter(
    (c) =>
      `${c.name || ""}\n${c.last_preview || ""}\n${c.customer_phone}`.toLowerCase().includes(text) ||
      (digits.length >= 4 && c.customer_phone.includes(digits))
  );
}

/** The tick circle shown on chats and messages while choosing several to delete. */
function Tick({ on }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 transition-colors",
        on ? "border-[#1DAA61] bg-[#1DAA61] text-white" : "border-[#8696A0] bg-white"
      )}
    >
      {on && <Check size={12} weight="bold" />}
    </span>
  );
}

/** The bar at the top of the list or bottom of a chat while choosing: "3 selected · Select all · Delete · Cancel". */
function SelectBar({ count, total, onAll, onDelete, onCancel, testId, what }) {
  return (
    <div className="flex items-center gap-2 border-b border-line bg-[#F0F2F5] px-3 py-2 text-[13px]" data-testid={testId}>
      <button type="button" onClick={onCancel} className="rounded p-1 text-[#54656F] hover:bg-black/5" aria-label="Stop selecting" title="Cancel">
        <X size={18} />
      </button>
      <span className="flex-1 font-medium text-[#111b21]">{count} selected</span>
      {onAll && total > 0 && (
        <button type="button" onClick={onAll} className="rounded px-2 py-1 font-medium text-forest hover:bg-forest-50" data-testid={`${testId}-all`}>
          {count === total ? "Select none" : `Select all ${total}`}
        </button>
      )}
      <Button size="sm" variant="destructive" disabled={!count} onClick={onDelete} data-testid={`${testId}-delete`}>
        <Trash size={15} /> Delete {what}
      </Button>
    </div>
  );
}

/* ---------- Conversation list ---------- */
// Sits at the end of the list and asks for more chats just before you scroll to it.
function LoadMore({ onMore }) {
  const ref = useRef(null);
  const more = useRef(onMore);
  more.current = onMore;
  useEffect(() => {
    const el = ref.current;
    const seen = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && more.current(), {
      root: el.closest("[data-testid=chats-list]"),
      rootMargin: "0px 0px 800px 0px",
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return <div ref={ref} className="h-px" data-testid="chats-load-more" />;
}

function ConversationList({
  items, loading, selected, onSelect, query, setQuery, numbers, number, setNumber,
  archivedView, setArchivedView, archivedInfo, onChatChanged, onChatDeleted, limit, onMore, onTop, loadingMore, unreadOnly, setUnreadOnly,
  picked, onPick, section, searching,
}) {
  const important = section === "important";
  const [noteFor, setNoteFor] = useState(null); // the Important chat whose note is being written
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2 border-b border-line p-3">
        <div className="relative">
          <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <Input
            data-testid="chats-search-input"
            placeholder="Phone, name, order ID or message"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="pl-9"
          />
          {searching && query.trim() && (
            <span className="absolute right-2 top-1/2 flex -translate-y-1/2 items-center gap-1 bg-white pl-1 text-xs text-muted" role="status" data-testid="chats-searching">
              <Spinner className="h-3 w-3" /> Searching…
            </span>
          )}
        </div>
        {numbers.length > 1 && (
          <SimpleSelect
            value={number || "all"}
            onValueChange={(v) => setNumber(v === "all" ? "" : v)}
            options={[{ value: "all", label: "All numbers" }, ...numbers.map((n) => ({ value: n.label, label: n.label }))]}
            testId="chats-number-filter"
          />
        )}
        <div className="flex gap-1.5" role="group" aria-label="Show">
          {[[false, "All"], [true, `Unread (${(archivedInfo.shown || 0).toLocaleString()})`]].map(([value, label]) => (
            <button
              key={String(value)}
              type="button"
              aria-pressed={unreadOnly === value}
              title={value ? "Only chats with unread messages. The number is the total of unread messages." : "All chats"}
              onClick={() => setUnreadOnly(value)}
              data-testid={value ? "chats-filter-unread" : "chats-filter-all"}
              className={cn(
                "rounded-full border px-3 py-1 text-[13px] font-medium transition-colors",
                unreadOnly === value ? "border-forest bg-forest text-white" : "border-line bg-white text-muted hover:bg-forest-50"
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto" data-testid="chats-list" onScroll={(e) => e.currentTarget.scrollTop <= 0 && onTop()}>
        {archivedView ? (
          <button
            type="button"
            onClick={() => setArchivedView(false)}
            className="flex w-full items-center gap-4 border-b border-[#E9EDEF] px-4 py-3 text-left text-[15px] font-medium text-[#111b21] hover:bg-[#F5F6F6]"
            data-testid="archived-back"
          >
            <ArrowLeft size={18} className="text-[#54656F]" /> Archived
          </button>
        ) : (
          !query &&
          !section &&
          archivedInfo.archived > 0 && (
            <button
              type="button"
              onClick={() => setArchivedView(true)}
              className="flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-[#F5F6F6]"
              data-testid="archived-row"
            >
              <span className="grid w-[46px] place-items-center">
                <Archive size={20} className="text-[#1DAA61]" />
              </span>
              <span className="flex-1 text-[15px] text-[#111b21]">Archived</span>
              <span className={cn("text-[12px]", archivedInfo.archived_unread ? "font-medium text-[#1DAA61]" : "text-muted")}>
                {archivedInfo.archived_unread || archivedInfo.archived}
              </span>
            </button>
          )
        )}
        {(loading || searching) && items.length === 0 ? (
          <RowsSkeleton rows={9} height="h-16" className="p-3" />
        ) : items.length === 0 ? (
          <p className="p-6 text-center text-sm text-muted">
            {query ? "No chats match your search." : unreadOnly ? "No unread messages." : archivedView ? "No archived chats." : important ? "No important chats yet. Open Chats, click the 3 dots on a chat and choose Move to Important." : section === "booking" ? "No orders waiting to be booked. Open Chats, click the 3 dots on a chat and choose Move to Required Order Booking." : "No chats yet."}
          </p>
        ) : (
          items.map((c) => {
            const active = selected && selected.label === c.number_label && selected.phone === c.customer_phone;
            const key = `${c.number_label}|${c.customer_phone}`;
            const on = picked?.has(key);
            const open = () => (picked ? onPick(c) : onSelect({ label: c.number_label, phone: c.customer_phone }));
            return (
              <div
                key={key}
                role={picked ? "checkbox" : "button"}
                aria-checked={picked ? !!on : undefined}
                tabIndex={0}
                data-testid={`chat-item-${c.customer_phone}`}
                onClick={open}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && e.target === e.currentTarget && open()}
                className={cn("group flex w-full cursor-pointer items-center gap-3 pl-3 text-left transition-colors",
                  on ? "bg-[#E7F8EE]" : active ? "bg-[#F0F2F5]" : "hover:bg-[#F5F6F6]")}
              >
                {picked && <Tick on={on} />}
                <Avatar name={c.name} phone={c.customer_phone} size={46} />
                <div className="min-w-0 flex-1 border-b border-[#E9EDEF] py-3 pr-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-[15px] text-[#111b21]">{c.name || fmtPhone(c.customer_phone)}</span>
                    <span className={cn("shrink-0 text-[11px]", c.unread > 0 ? "font-medium text-[#1DAA61]" : "text-muted")}>{listTime(c.last_message_at)}</span>
                  </div>
                  {c.name && <div className="truncate font-mono text-[11px] text-muted">{fmtPhone(c.customer_phone)}</div>}
                  <div className="mt-0.5 flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-[13px] text-[#667781]">{c.last_preview}</span>
                    {c.customer_phone?.startsWith("g-") && (
                      <span className="shrink-0 rounded bg-[#E9EDEF] px-1.5 py-0.5 text-[10px] font-medium text-[#54656F]" title="Group: team chat inside the app; the bot never reads or replies" aria-label="Group">
                        Group
                      </span>
                    )}
                    {c.saved_contact && (
                      <span className="shrink-0 rounded bg-[#E9EDEF] px-1.5 py-0.5 text-[10px] font-medium text-[#54656F]" title="Saved contact: the bot doesn't reply or read" aria-label="Saved contact">
                        Saved
                      </span>
                    )}
                    {c.bulk && (
                      <span className="shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800" title={c.bulk} aria-label={`Bulk: ${c.bulk}`} data-testid={`bulk-${c.customer_phone}`}>
                        Bulk
                      </span>
                    )}
                    {c.muted && <BellSlash size={15} className="shrink-0 text-[#8696A0]" aria-label="Muted" />}
                    {!important && c.important_at && (
                      <Star size={15} weight="fill" className="shrink-0 text-[#E0A100]" aria-label={c.important_note ? `Important: ${c.important_note}` : "Important"} data-testid="important-star" />
                    )}
                    {section !== "booking" && c.booking_at && (
                      <ClipboardText size={15} weight="fill" className="shrink-0 text-[#E0A100]" aria-label="Required Order Booking" data-testid="booking-mark" />
                    )}
                    {section && c.archived && <Archive size={15} className="shrink-0 text-[#8696A0]" aria-label="Archived" />}
                    {!section && c.pinned_at && !c.archived && <PushPin size={15} weight="fill" className="shrink-0 text-[#8696A0]" aria-label="Pinned" />}
                    {c.team_unread > 0 && (
                      <span className="grid h-5 min-w-5 place-items-center rounded-full bg-[#7C4DBA] px-1.5 text-[11px] font-semibold text-white" title="New team messages" data-testid="team-unread">
                        {c.team_unread}
                      </span>
                    )}
                    {c.unread > 0 && (
                      <span
                        className={cn(
                          "grid h-5 min-w-5 place-items-center rounded-full px-1.5 text-[11px] font-semibold text-white",
                          c.muted ? "bg-[#C2C7CA]" : "bg-[#25D366]"
                        )}
                      >
                        {c.unread}
                      </span>
                    )}
                    {!picked && (
                      <ChatMenu
                        chat={c}
                        onChanged={onChatChanged}
                        onDeleted={() => onChatDeleted(c)}
                        onMarkedUnread={active ? () => onSelect(null) : undefined}
                      />
                    )}
                  </div>
                  {important && !picked && (
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setNoteFor(c); }}
                      className={cn("mt-1 flex w-full items-start gap-1.5 rounded-md px-2 py-1 text-left text-[12px]",
                        c.important_note ? "bg-[#FFF6DB] text-[#5C4400] hover:bg-[#FFEFC0]" : "text-muted hover:bg-black/5")}
                      data-testid={`important-note-${c.customer_phone}`}
                    >
                      <NotePencil size={14} className="mt-0.5 shrink-0" />
                      <span className="min-w-0 whitespace-pre-wrap break-words">{c.important_note || "Add a note"}</span>
                    </button>
                  )}
                  <div className="mt-1 flex flex-wrap gap-1">
                    {numbers.length > 1 && <Badge variant="outline">{c.number_label}</Badge>}
                    {c.order_count > 0 && (
                      <Badge>
                        <Package size={10} /> {c.order_count} order{c.order_count > 1 ? "s" : ""}
                      </Badge>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
        {noteFor && (
          <ImportantNoteDialog chat={noteFor} who={noteFor.name || fmtPhone(noteFor.customer_phone)} onClose={() => setNoteFor(null)} onSaved={onChatChanged} />
        )}
        {!searching && items.length >= limit && limit < CHATS_MAX && <LoadMore key={limit} onMore={onMore} />}
        {items.length > 0 && items.length < limit && loadingMore && (
          <div className="flex justify-center py-4 text-muted" data-testid="chats-loading-more">
            <Spinner />
          </div>
        )}
        {items.length >= CHATS_MAX && (
          <p className="p-4 text-center text-xs text-muted">Showing the newest {CHATS_MAX.toLocaleString()} chats. Search to find older ones.</p>
        )}
      </div>
    </div>
  );
}

/* ---------- Messages ---------- */
const SOURCE_META = {
  bot: { label: "Bot", icon: Robot },
  staff: { label: "Team", icon: User },
  phone_app: { label: "Phone app", icon: DeviceMobile },
  team: { label: "Team", icon: UsersThree },
};

function StatusTick({ m }) {
  if (m.status === "failed")
    return (
      <span title={m.error || "Not delivered"} className="text-danger">
        <WarningCircle size={13} weight="fill" />
      </span>
    );
  if (m.status === "read") return <Checks size={16} weight="bold" className="text-[#53BDEB]" />;
  if (m.status === "delivered") return <Checks size={16} weight="bold" className="text-[#8696A0]" />;
  return <Check size={15} weight="bold" className="text-[#8696A0]" />;
}

// Messages from the same side (and same sender) within a few minutes are grouped: only the first gets a tail.
const sameGroup = (a, b) =>
  a && b && a.direction === b.direction && a.source === b.source && (a.sender || "") === (b.sender || "") &&
  fmtDay(a.created_at) === fmtDay(b.created_at) &&
  new Date(b.created_at) - new Date(a.created_at) < 5 * 60 * 1000;

function MessageList({ messages, namePrefix, contactName, picked, onPick }) {
  const endRef = useRef(null);
  const [viewing, setViewing] = useState(null); // message id open in the picture viewer
  const lastId = messages.length ? messages[messages.length - 1].id : null;
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lastId]);

  let lastDay = "";
  return (
    <div className="px-[4%] py-3 sm:px-[6%]">
      {messages.map((m, i) => {
        const day = fmtDay(m.created_at);
        const showDay = day !== lastDay;
        lastDay = day;
        const out = m.direction === "out";
        const src = SOURCE_META[m.source];
        const first = !sameGroup(messages[i - 1], m);
        return (
          <div key={m.id} className={first ? "mt-3" : "mt-0.5"}>
            {showDay && (
              <div className="my-3 flex justify-center">
                <span className="rounded-lg bg-white px-3 py-1 text-[12.5px] text-[#54656F] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]">{dayLabel(m.created_at)}</span>
              </div>
            )}
            <div
              className={cn("flex items-center gap-2", out ? "justify-end pr-2" : "justify-start pl-2", picked && "-mx-2 cursor-pointer rounded px-2 py-0.5",
                picked?.has(m.id) && "bg-[#1DAA61]/15")}
              data-testid={`msg-${m.id}`}
              role={picked ? "checkbox" : undefined}
              aria-checked={picked ? picked.has(m.id) : undefined}
              // while choosing, a tap anywhere on the message ticks it (never opens a photo or a link)
              onClickCapture={picked ? (e) => { e.preventDefault(); e.stopPropagation(); onPick(m.id); } : undefined}
            >
              {picked && <span className={out ? "mr-auto" : ""}><Tick on={picked.has(m.id)} /></span>}
              <div
                className={cn(
                  "bubble max-w-[85%] sm:max-w-[65%]",
                  out ? "bubble-out" : "bubble-in",
                  first && "bubble-tail",
                  m.status === "failed" && "ring-1 ring-danger/40"
                )}
              >
                {!out && m.sender && first && (
                  <div className="mb-0.5 text-[12px] font-medium text-[#A2481F]" data-testid="msg-sender">
                    {m.sender_name || `+${m.sender}`}
                  </div>
                )}
                {out && src && first && (
                  <div className="mb-0.5 flex items-center gap-1 text-[12px] font-medium text-[#1F7A4D]">
                    <src.icon size={12} /> {m.source === "team" ? `Team · ${m.sender || ""}` : src.label}
                  </div>
                )}
                {m.media_id ? (
                  <div className={m.body && m.body !== m.media_name ? "mb-1" : ""}>
                    <MessageMedia m={m} namePrefix={namePrefix} onOpen={isViewable(m) ? (x) => setViewing(x.id) : undefined} />
                    {!m.customer_phone?.startsWith("g-") && <RereadButton m={m} />}
                  </div>
                ) : (
                  !["text", "template"].includes(m.kind) && <div className="mb-0.5 text-[11px] font-medium uppercase text-muted">[{m.kind}]</div>
                )}
                {m.kind === "template" && <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">Template</div>}
                {m.ai_note?.startsWith("📷") && (
                  <div className="mb-1 rounded bg-black/5 px-1.5 py-1 text-[11.5px] text-[#1F7A4D]" data-testid="msg-ai-note" title="Read by the bot from this screenshot">
                    {m.ai_note.replace("📷 ", "")}
                  </div>
                )}
                {(!m.media_id || (m.body && m.body !== m.media_name)) ? (
                  <div className="whitespace-pre-wrap break-words">
                    {m.body ? linkify(m.body) : m.media_id || m.kind === "text" ? "" : "(no text)"}
                    {/* the time sits at the end of the last line, like a phone chat app */}
                    <span className="relative top-[5px] float-right ml-3 inline-flex items-center gap-0.5 whitespace-nowrap text-[11px] leading-none text-[#667781]">
                      {fmtTime(m.created_at)}
                      {out && <StatusTick m={m} />}
                    </span>
                  </div>
                ) : (
                  <div className="mt-1 flex items-center justify-end gap-0.5 text-[11px] leading-none text-[#667781]">
                    {fmtTime(m.created_at)}
                    {out && <StatusTick m={m} />}
                  </div>
                )}
                {m.status === "failed" && m.error && <div className="mt-1 text-[11px] text-danger">{m.error}</div>}
              </div>
            </div>
          </div>
        );
      })}
      <div ref={endRef} />
      {viewing && (
        <MediaViewer
          items={messages.filter(isViewable)}
          startId={viewing}
          contactName={contactName}
          namePrefix={namePrefix}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

/* ---------- Orders panel ---------- */
const isBlankOrder = (o) => ORDER_FIELDS.every((k) => !(o[k] || "").trim());
const comboItemName = (order) => order.notes?.match(/(?:^|;\s*)Item:\s*([^;]+)/i)?.[1].trim() || "";

const COMBO_LABEL = /^\s*(wallet|purse|clutch|passport cover|(leather |metal )?key ?chain|(metal |glitter )?pen|diary|bottle|bracelet|kada|chain|rakhi|belt|card holder|luggage tag|sunglasses cover|item)\b[^|]*:/i;
const splitList = (v) => (v || "").split(/\s*[|\n]\s*/).map((x) => x.trim());

/** A bulk order (several names under one Order ID): one line per piece with its own name and charm, in label order.
 *  Saved as "A | B" and "11 (Camera) | 44 (Bow)". Returns null when the order isn't one. */
const SIDES = /^\s*front\s*(?:side)?\s*[:-]\s*(.*?)\s*[,;]\s*back\s*(?:side)?\s*[:-]\s*(.*?)\s*$/i; // "Front: A, Back: B"
function bulkPieces(form) {
  const names = splitList(form.product_name);
  const sided = names.some((n) => SIDES.test(n));
  if ((names.length < 2 && !sided) || names.some((n) => COMBO_LABEL.test(n))) return null;
  if (sided && !form.charm) return { names, charms: null, sides: names.map((n) => (n.match(SIDES) || [n, n, ""]).slice(1, 3)) };
  const charms = splitList(form.charm);
  if (charms.length !== names.length && form.charm) return { names, charms: null }; // one charm for all pieces
  return { names, charms: names.map((_, i) => (charms[i] === "-" ? "" : charms[i] || "")) };
}

function BulkPieces({ id, pieces, onChange }) {
  const { names, charms, sides } = pieces;
  const put = (n, c) => onChange({ product_name: n.join(" | "), ...(c && { charm: c.some((x) => x.trim()) ? c.map((x) => x || "-").join(" | ") : "" }) });
  const set = (list, i, v) => list.map((x, k) => (k === i ? v.replace(/[|\n]/g, " ") : x));
  return (
    <div className="space-y-1" data-testid={`order-pieces-${id}`}>
      <Label className="text-[10px]">Pieces ({names.length}): label 1 gets the first line, label 2 the second…</Label>
      {sides && <p className="text-[11px] text-muted">Front and back of each piece. Use " / " for a new line on one side.</p>}
      {sides && sides.map((two, i) => (
        // eslint-disable-next-line react/no-array-index-key
        <div key={i} className="flex items-center gap-1">
          <span className="w-5 shrink-0 text-right text-[11px] tabular-nums text-muted">{i + 1}</span>
          {["Front", "Back"].map((side, k) => (
            <Input key={side} aria-label={`${side} of piece ${i + 1}`} placeholder={side} value={two[k]} title={two[k]}
              onChange={(e) => {
                const next = sides.map((x, at) => (at === i ? x.map((y, q) => (q === k ? e.target.value.replace(/[|\n]/g, " ") : y)) : x));
                onChange({ product_name: next.map(([f, b]) => `Front: ${f}, Back: ${b}`).join(" | ") });
              }}
              className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-${side.toLowerCase()}-${id}-${i + 1}`} />
          ))}
        </div>
      ))}
      {!sides && names.map((name, i) => (
        // eslint-disable-next-line react/no-array-index-key
        <div key={i} className="flex items-center gap-1">
          <span className="w-5 shrink-0 text-right text-[11px] tabular-nums text-muted">{i + 1}</span>
          <Input aria-label={`Name of piece ${i + 1}`} placeholder="Name" value={name} onChange={(e) => put(set(names, i, e.target.value), charms)}
            className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-name-${id}-${i + 1}`} />
          {charms && (
            <Input aria-label={`Charm of piece ${i + 1}`} placeholder="Charm" value={charms[i]} onChange={(e) => put(names, set(charms, i, e.target.value))}
              className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-charm-${id}-${i + 1}`} />
          )}
        </div>
      ))}
    </div>
  );
}

const PENDING_SHOW = [["product_name", "Name on product"], ["charm", "Charm"], ["colour", "Colour"],
  ["quantity", "Quantity"], ["notes", "Notes"], ["order_date", "Order date"]];

function PendingEditor({ order, index, contact, canEdit, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ order_id: "", ...order });
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      const fields = Object.fromEntries(["product_name", "charm", "colour", "quantity", "notes"].map((k) => [k, (form[k] || "").trim()]));
      if ((form.order_id || "").trim()) {  // with an Order ID it is a real order: save it, then drop the pending entry
        await createOrder({ ...fields, order_id: form.order_id.trim(), customer_phone: contact.customer_phone,
          channel: contact.number_label, source: "manual" });
        await dropPending(contact.number_label, contact.customer_phone, index);
        toast.success("Saved as an order");
      } else {
        await editPending(contact.number_label, contact.customer_phone, index, fields);
        toast.success("Details saved (still waiting for the Order ID)");
      }
      setEditing(false);
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };
  if (!editing) {
    return (
      <div className="border-t border-line pt-2 text-xs" data-testid={`pending-${index}`}>
        <dl>
          {PENDING_SHOW.filter(([field]) => order[field]).map(([field, label]) => (
            <div key={field} className="flex flex-wrap gap-x-2">
              <dt className="text-muted">{label}</dt><dd className="break-words">{order[field]}</dd>
            </div>
          ))}
        </dl>
        {canEdit && (
          <button type="button" className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-forest hover:underline"
            onClick={() => { setForm({ order_id: "", ...order }); setEditing(true); }} data-testid={`pending-edit-${index}`}>
            <PencilSimple size={12} /> Edit
          </button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-2 border-t border-line pt-2" data-testid={`pending-form-${index}`}>
      {[["order_id", "Order ID (fill it to save this as an order)", "font-mono"], ["product_name", "Name on product", ""],
        ["charm", "Charm", ""], ["colour", "Colour", ""], ["quantity", "Quantity", ""], ["notes", "Notes", ""]].map(([k, l, cls]) => (
        <div key={k} className="space-y-1">
          <Label className="text-[10px]">{l}</Label>
          <Input data-testid={`pending-${index}-${k}`} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
            className={cn("h-8 text-sm", cls)} />
        </div>
      ))}
      <div className="flex gap-2">
        <Button size="sm" onClick={save} disabled={saving} data-testid={`pending-save-${index}`}>{saving ? <Spinner /> : null} Save</Button>
        <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
      </div>
    </div>
  );
}

function OrderEditor({ order, onSaved, onConfirm, onRemove, comboItem }) {
  const [askRemove, setAskRemove] = useState(false);
  const [form, setForm] = useState(order);
  const [saving, setSaving] = useState(false);
  const synced = useRef(order); // the server values the form was last filled from
  const dirty = ORDER_FIELDS.some((k) => (form[k] || "") !== (order[k] || ""));
  // The thread refreshes every few seconds with fresh objects. Take the server's new values (e.g. the bot just
  // saved the name) unless someone has typed in this card since it was last filled; only the fields they typed
  // in are kept.
  const serverKey = ORDER_FIELDS.map((k) => order[k] || "").join("\u0000");
  const lastKey = useRef(serverKey);
  useEffect(() => {
    if (serverKey === lastKey.current) return;
    lastKey.current = serverKey;
    const typed = ORDER_FIELDS.filter((k) => (form[k] || "") !== (synced.current[k] || ""));
    setForm({ ...order, ...Object.fromEntries(typed.map((k) => [k, form[k]])) });
    synced.current = order;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverKey]);

  const pieces = bulkPieces(form);
  const save = async () => {
    setSaving(true);
    try {
      await updateOrder(order.id, {
        order_id: form.order_id,
        product_name: form.product_name,
        colour: form.colour || "",
        charm: form.charm,
        quantity: form.quantity || "",
        notes: form.notes,
        caption: form.caption || "",
        buyer_name: form.buyer_name || "",
      });
      toast.success("Order saved");
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2 rounded-xl border border-line bg-white p-3" data-testid={`order-card-${order.id}`}>
      {comboItem && <div className="text-sm font-semibold text-ink">{comboItem}</div>}
      <div className="flex items-center justify-between gap-2">
        <SourceBadge source={order.source} />
        <button
          type="button"
          className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-forest"
          onClick={() => {
            navigator.clipboard?.writeText(form.order_id || "");
            toast.success("Order ID copied");
          }}
          data-testid={`order-copy-${order.id}`}
        >
          <Copy size={12} /> Copy ID
        </button>
        {onRemove && (askRemove ? (
          <span className="inline-flex items-center gap-1 text-[11px]">
            Remove?
            <button type="button" className="rounded bg-danger px-1.5 py-0.5 font-semibold text-white" onClick={() => onRemove(order)} data-testid={`order-remove-yes-${order.id}`}>Yes</button>
            <button type="button" className="rounded border border-line px-1.5 py-0.5" onClick={() => setAskRemove(false)}>No</button>
          </span>
        ) : (
          <button
            type="button"
            className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-danger"
            onClick={() => (isBlankOrder(order) ? onRemove(order) : setAskRemove(true))}
            title={isBlankOrder(order) ? "Remove this empty entry" : "Remove this order"}
            data-testid={`order-remove-${order.id}`}
          >
            <Trash size={12} /> Remove
          </button>
        ))}
      </div>
      {[
        ["order_id", "Order ID", "font-mono"],
        ["product_name", "Name on product", ""],
        ["caption", "Caption (passport cover)", ""],
        ["colour", "Colour", ""],
        ["charm", "Charm", ""],
        ["quantity", "Quantity", ""],
        ["notes", "Notes", ""],
        ["buyer_name", "Customer name (on the order)", ""],
      ].filter(([k]) => !((pieces?.charms || pieces?.sides) && k === "charm" && !order.extra_charms && !order.extra_names)).map(([k, l, cls]) => (
        k === "product_name" && pieces ? (
          <BulkPieces key={k} id={order.id} pieces={pieces} onChange={(v) => setForm({ ...form, ...v })} />
        ) :
        <div key={k} className="space-y-1">
          <Label className="text-[10px]">{k === "charm" && pieces ? "Charm (the same for all pieces)" : l}</Label>
          {k === "caption" ? (
            <textarea
              data-testid={`order-${order.id}-caption`}
              rows={2}
              placeholder="One line each, up to 4"
              value={form.caption || ""}
              onChange={(e) => setForm({ ...form, caption: e.target.value })}
              className="w-full rounded-md border border-line px-2 py-1 text-sm"
            />
          ) : (
            <Input
              data-testid={`order-${order.id}-${k}`}
              value={form[k] || ""}
              onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              className={cn("h-8 text-sm", cls)}
            />
          )}
          {k === "charm" && (order.extra_charms || order.extra_names || (order.extra_pens && !order.extra_paid)) && (
            <div className="rounded-md bg-amber-50 px-2 py-1.5 text-[11px] text-amber-800" data-testid={`order-extra-${order.id}`}>
              + extra {[order.extra_names && `Name: ${order.extra_names}`, order.extra_charms && `Charm: ${order.extra_charms}`, order.extra_pens && !order.extra_paid && `Pen: ${order.extra_pens}`].filter(Boolean).join(" · ")} · waiting for the payment (₹20 a name or charm, ₹40 a pen)
              <div className="mt-1 flex gap-1">
                <button type="button" className="rounded bg-forest px-1.5 py-0.5 font-semibold text-white"
                  onClick={async () => { try { await confirmExtraCharms(order.id, true); toast.success("Payment confirmed: the label shows the extra as paid"); onSaved(); } catch (e) { toast.error(errorMessage(e)); } }}
                  data-testid={`order-extra-confirm-${order.id}`}>Payment confirmed</button>
                <button type="button" className="rounded border border-amber-300 px-1.5 py-0.5"
                  onClick={async () => { try { await confirmExtraCharms(order.id, false); toast.success("Extra dropped"); onSaved(); } catch (e) { toast.error(errorMessage(e)); } }}
                  data-testid={`order-extra-drop-${order.id}`}>Drop</button>
              </div>
            </div>
          )}
        </div>
      ))}
      {dirty && (
        <Button size="sm" className="w-full" disabled={saving} onClick={save} data-testid={`order-save-${order.id}`}>
          {saving ? <Spinner /> : <FloppyDisk size={14} />} Save changes
        </Button>
      )}
      {onConfirm && (
        <div className="flex items-center justify-between gap-2 border-t border-line pt-2">
          <span className="text-[11px] text-muted" data-testid={`order-confirmed-${order.id}`}>
            {order.confirmed_at ? (
              <span className="inline-flex items-center gap-1 text-forest">
                <SealCheck size={13} weight="fill" /> Confirmed {timeAgo(order.confirmed_at)}
              </span>
            ) : (
              "Not confirmed yet"
            )}
          </span>
          <Button size="sm" variant="outline" disabled={dirty} title={dirty ? "Save your changes first" : ""} onClick={() => onConfirm(order)} data-testid={`order-confirm-${order.id}`}>
            <PaperPlaneRight size={13} /> {order.confirmed_at ? "Send again" : "Send confirmation"}
          </Button>
        </div>
      )}
    </div>
  );
}

const COMBO_TYPES = ["Wallet", "Purse", "Clutch", "Passport cover", "Leather keychain", "Metal keychain",
  "Luggage tag", "Sunglasses cover", "Card holder", "Pen", "Metal pen", "Glitter pen", "Diary", "Bottle", "Bracelet", "Kada",
  "Neck chain", "Rakhi", "Other"];
const EMPTY_COMBO_ITEM = { item: "", product_name: "", charm: "", colour: "", quantity: "", caption: "", notes: "" };

function ComboOrderForm({ contact, orders, onSaved, onClose }) {
  const [orderId, setOrderId] = useState("");
  const [items, setItems] = useState([EMPTY_COMBO_ITEM, EMPTY_COMBO_ITEM]);
  const [saving, setSaving] = useState(false);
  const patchItem = (index, field, value) => setItems((rows) =>
    rows.map((row, i) => i === index ? { ...row, [field]: value } : row));

  const save = async () => {
    const id = orderId.trim();
    if (!id || items.some((item) => !item.item)) {
      toast.error("Enter an order ID and select every item type.");
      return;
    }
    if (orders.some((order) => order.channel === contact.number_label &&
        order.order_id?.trim().toUpperCase() === id.toUpperCase())) {
      toast.error("This order ID is already saved in this chat.");
      return;
    }
    setSaving(true);
    try {
      await bulkOrders(items.map(({ item, notes, ...fields }) => ({
        ...fields, order_id: id, source: "manual", customer_phone: contact.customer_phone,
        channel: contact.number_label, notes: [`Item: ${item}`, notes.trim()].filter(Boolean).join("; "),
      })));
      toast.success("Combo order saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't save the combo order"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-line bg-white p-3">
      <h3 className="text-sm font-semibold">New combo order</h3>
      <label className="block space-y-1 text-xs">
        <span>Order ID</span>
        <Input value={orderId} onChange={(event) => setOrderId(event.target.value)} disabled={saving} />
      </label>
      {items.map((item, index) => (
        <fieldset key={index} disabled={saving} className="space-y-2 rounded-md border border-line p-2">
          <legend className="px-1 text-xs font-medium">Item {index + 1}</legend>
          <label className="block space-y-1 text-xs">
            <span>Product type</span>
            <select value={item.item} onChange={(event) => patchItem(index, "item", event.target.value)}
              className="w-full rounded-md border border-line bg-white p-2 text-sm">
              <option value="">Select product type</option>
              {COMBO_TYPES.map((type) => <option key={type}>{type}</option>)}
            </select>
          </label>
          {[["product_name", "Name on product"], ["charm", "Charm"], ["colour", "Colour"],
            ["quantity", "Quantity"], ...(item.item === "Passport cover" ? [["caption", "Caption"]] : []),
            ["notes", "Notes"]].map(([field, label]) => (
            <label key={field} className="block space-y-1 text-xs">
              <span>{label}</span>
              {field === "caption"
                ? <textarea className="w-full rounded-md border border-line p-2" value={item[field]}
                  onChange={(event) => patchItem(index, field, event.target.value)} />
                : <Input value={item[field]} onChange={(event) => patchItem(index, field, event.target.value)} />}
            </label>
          ))}
          {items.length > 2 && <Button size="sm" variant="ghost"
            onClick={() => setItems((rows) => rows.filter((_, i) => i !== index))}>Remove item</Button>}
        </fieldset>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={saving}
          onClick={() => setItems((rows) => [...rows, EMPTY_COMBO_ITEM])}>Add item</Button>
        <Button size="sm" disabled={saving} onClick={save}>{saving ? "Saving…" : "Save combo"}</Button>
        <Button size="sm" variant="ghost" disabled={saving} onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}

function OrdersPanel({ thread, onChanged, onConfirm, onClose }) {
  const [reading, setReading] = useState(false);
  const [adding, setAdding] = useState(false);
  const [creatingCombo, setCreatingCombo] = useState(false);
  const { contact, orders } = thread;
  const pendingOrders = Array.isArray(thread.pending_orders) ? thread.pending_orders : [];
  const { me } = useSession();
  const owner = me?.role !== "employee"; // removing orders is for the owner
  const canCreate = owner || me.permissions?.includes("create");
  const blanks = orders.filter(isBlankOrder);
  const grouped = new Map();
  for (const order of orders) {
    const id = order.order_id?.trim();
    const key = id && comboItemName(order) ? JSON.stringify([order.channel, id.toUpperCase()]) : order.id;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(order);
  }

  const remove = async (o, quiet = false) => {
    try {
      await deleteOrder(o.id);
      if (!quiet) toast.success(isBlankOrder(o) ? "Empty entry removed" : "Order removed");
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const removeBlanks = async () => {
    for (const o of blanks) await remove(o, true);
    toast.success(`Removed ${blanks.length} empty entr${blanks.length === 1 ? "y" : "ies"}`);
  };

  const readAgain = async () => {
    setReading(true);
    try {
      const res = await readOrdersAgain(contact.number_label, contact.customer_phone);
      if (res.saved_contact) toast.info("This is a saved contact: the bot doesn't read their chats.");
      else if (res.orders.length)
        toast.success(`Found ${res.orders.length} order${res.orders.length > 1 ? "s" : ""} in the last ${res.days || 14} days of messages` +
          (res.saved_total ? ` · ${res.saved_total} saved for this customer` : ""));
      else toast.info(res.ai_ready ? "No order details found in the recent messages" : "No order ID found. (AI isn't set up, so only order IDs are detected.)");
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setReading(false);
    }
  };

  const addBlank = async () => {
    setAdding(true);
    try {
      await createOrder({ customer_phone: contact.customer_phone, source: "manual", channel: contact.number_label });
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-[59px] shrink-0 items-center justify-between gap-2 border-b border-line bg-[#F0F2F5] px-3">
        <div className="flex items-center gap-2">
          {onClose && (
            <button type="button" onClick={onClose} className="rounded-full p-1.5 text-muted hover:bg-black/5" aria-label="Close order details" data-testid="orders-close">
              <X size={18} />
            </button>
          )}
          <div className="text-[15px] font-medium text-ink">Order details</div>
        </div>
        <div className="flex gap-1">
          {owner && blanks.length > 0 && (
            <Button size="sm" variant="ghost" className="text-danger" onClick={removeBlanks} title="Remove every empty order entry in this chat" data-testid="orders-remove-blanks-btn">
              <Trash size={14} /> {blanks.length} empty
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={readAgain} disabled={reading} title="Read the chat again" data-testid="orders-read-again-btn">
            {reading ? <Spinner /> : <ArrowsClockwise size={14} />} Read chat
          </Button>
          <Button size="sm" variant="ghost" onClick={addBlank} disabled={adding} title="Add an order by hand" data-testid="orders-add-btn">
            <Plus size={14} />
          </Button>
        </div>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {canCreate && (creatingCombo
          ? <ComboOrderForm contact={contact} orders={orders} onSaved={onChanged} onClose={() => setCreatingCombo(false)} />
          : <Button size="sm" variant="outline" onClick={() => setCreatingCombo(true)}><Plus size={14} /> Add combo order</Button>)}
        {!!pendingOrders.length && (
          <section className="space-y-2 rounded-xl border border-line bg-white p-3">
            <h3 className="text-sm font-semibold">Pending order ID</h3>
            {pendingOrders.map((order, index) => (
              <PendingEditor key={`${index}-${JSON.stringify(order)}`} order={order} index={index} contact={contact}
                canEdit={owner} onSaved={onChanged} />
            ))}
          </section>
        )}
        {orders.length === 0 ? (
          <p className="text-xs text-muted">
            No order saved for this customer yet. The bot saves one automatically when the customer sends an order ID. You can also click{" "}
            <b>Read chat</b> or <b>+</b>.
          </p>
        ) : (
          [...grouped].map(([key, rows]) => {
            const editors = rows.map((order) => <OrderEditor key={order.id} order={order}
              comboItem={comboItemName(order)} onSaved={onChanged}
              onConfirm={thread.number.can_send ? onConfirm : null} onRemove={owner ? remove : null} />);
            if (rows.length === 1) return editors[0];
            return <section key={key} className="space-y-2 rounded-xl border border-line bg-[#F0F2F5] p-2">
              <div className="px-1">
                <h3 className="text-sm font-semibold">Combo order</h3>
                <p className="text-xs text-muted">{rows[0].order_id} · {rows.length} items</p>
              </div>
              {editors}
            </section>;
          })
        )}
        <Link to="/labels" className="block text-center text-xs font-medium text-forest hover:underline">
          Stamp these on labels in Label Studio →
        </Link>
      </div>
    </div>
  );
}

/* ---------- Thread ---------- */
export function Thread({ sel, onBack, onSent, onDeleted }) {
  const [thread, setThread] = useState(null);
  const { me } = useSession();
  const [text, setText] = useState("");
  const [file, setFile] = useState(null); // attachment waiting to be sent
  const [filePreview, setFilePreview] = useState("");
  const fileInput = useRef(null);

  useEffect(() => {
    if (!file || !file.type.startsWith("image/")) return setFilePreview("");
    const url = URL.createObjectURL(file);
    setFilePreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const [sending, setSending] = useState(false);
  const [pausing, setPausing] = useState(false);
  const [panel, setPanel] = useState(null); // null (orders on wide screens) | "orders" | "info"
  const [tplFor, setTplFor] = useState(null); // { order, confirmation } while the template dialog is open
  const [pickedMsgs, setPickedMsgs] = useState(null); // null, or a Set of message ids while choosing (owner only)
  const [askDeleteMsgs, setAskDeleteMsgs] = useState(false);

  const load = useCallback(async () => {
    try {
      setThread(await getThread(sel.label, sel.phone));
    } catch (e) {
      if (e?.response?.status === 404) setThread(false);
    }
  }, [sel.label, sel.phone]);

  useEffect(() => {
    setThread(null);
    setText("");
    setFile(null);
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [load]);

  if (thread === null)
    return (
      <div className="grid h-full place-items-center text-muted">
        <Spinner />
      </div>
    );
  if (thread === false)
    return <EmptyState icon={ChatsTeardrop} title="Chat not found" text="This customer hasn't messaged that number yet." />;

  const { contact, messages, number } = thread;
  const owner = me?.role !== "employee";
  const pickMsg = (id) => setPickedMsgs((old) => {
    const next = new Set(old);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  });
  const deletePickedMsgs = async () => {
    try {
      const r = await deleteMessages(sel.label, sel.phone, [...pickedMsgs]);
      toast.success(`${r.deleted} message${r.deleted === 1 ? "" : "s"} deleted. Orders were kept.`);
      setPickedMsgs(null);
      await load();
      onSent(); // the Chats list shows the newest message that's left
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't delete these messages"));
    }
  };
  const left = hoursLeft(contact.window_closes_at);
  const lateReply = !contact.window_open && !!number.late_reply; // typed replies go out as the late-reply template
  const group = contact.customer_phone?.startsWith("g-");
  const canReply = !group && number.can_send && (contact.window_open || lateReply);

  const pickFile = (f) => {
    if (!f) return;
    const limit = f.type.startsWith("image/") ? 5 : 16;
    if (f.size > limit * 1024 * 1024) return toast.error(`That file is ${fmtSize(f.size)}. WhatsApp allows up to ${limit} MB for this type.`);
    setFile(f);
  };

  const toggleBot = async () => {
    const pause = !contact.bot_paused_at;
    setPausing(true);
    try {
      const r = await setBotPaused(contact.number_label, contact.customer_phone, pause);
      setThread((t) => (t ? { ...t, contact: { ...t.contact, ...r } } : t));
      toast.success(pause ? "Bot paused in this chat. It still reads order screenshots." : "Bot resumed in this chat");
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't change the bot for this chat"));
    } finally {
      setPausing(false);
    }
  };

  const removeChat = async () => {
    try {
      const r = await deleteChat(contact.number_label, contact.customer_phone);
      toast.success(`Chat deleted (${r.messages} message${r.messages === 1 ? "" : "s"}). Orders were kept.`);
      onDeleted();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't delete this chat"));
    }
  };

  const send = async (e) => {
    e?.preventDefault();
    const body = text.trim();
    if (!body && !file) return;
    setSending(true);
    try {
      setThread(
        file
          ? await sendInboxMedia(contact.number_label, contact.customer_phone, file, body)
          : await sendInboxMessage(contact.number_label, contact.customer_phone, body)
      );
      setText("");
      setFile(null);
      onSent();
      if (!file && lateReply) toast.success(`Sent as the "${number.late_reply}" template`);
    } catch (err) {
      toast.error(errorMessage(err));
      load();
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="relative flex h-full min-h-0">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-[59px] shrink-0 items-center gap-2 border-b border-line bg-[#F0F2F5] px-3">
          <button className="rounded-full p-1.5 text-[#54656F] hover:bg-black/5 lg:hidden" onClick={onBack} aria-label="Back to chats" data-testid="chat-back-btn">
            <ArrowLeft size={20} />
          </button>
          <button
            type="button"
            className="flex min-w-0 flex-1 items-center gap-3 text-left"
            onClick={() => setPanel((p) => (p === "info" ? null : "info"))}
            title="Contact info"
            data-testid="chat-header-profile"
          >
            <Avatar name={contact.name} phone={contact.customer_phone} size={40} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[16px] text-[#111b21]">{contact.name || fmtPhone(contact.customer_phone)}</div>
              <div className="truncate text-[12.5px] text-[#667781]">
                {contact.name ? `${fmtPhone(contact.customer_phone)} · ` : ""}via {contact.number_label}
                {group && " · team chat (not sent on WhatsApp), the bot stays out"}
                {number.bot_mode && !group && ` · bot: ${number.bot_mode === "read" ? "reads & saves orders" : number.bot_mode === "ask" ? "asks questions" : "off"}`}
                <span className="hidden md:inline"> · click for contact info</span>
              </div>
            </div>
          </button>
          {!group && <Badge
            variant={contact.window_open ? "default" : "neutral"}
            className={cn("hidden shrink-0", panel === "info" ? "2xl:inline-flex" : "sm:inline-flex")}
            data-testid="reply-window-badge"
          >
            <Clock size={11} /> {contact.window_open ? `Reply window ${left >= 1 ? `${Math.floor(left)}h` : `${Math.ceil(left * 60)}m`} left` : "Reply window closed"}
          </Badge>}
          {!group && number.bot_mode && number.bot_mode !== "off" && !contact.saved_contact && (
            <button
              type="button"
              disabled={pausing}
              onClick={toggleBot}
              className={cn(
                "inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold",
                contact.bot_paused_at ? "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100" : "border-line bg-white text-[#54656F] hover:bg-black/5"
              )}
              title={contact.bot_paused_at ? `Bot paused${contact.bot_paused_by ? ` by ${contact.bot_paused_by}` : ""}: click to let the bot reply again` : "Pause the bot in this chat while your team replies"}
              data-testid="bot-pause-btn"
            >
              {contact.bot_paused_at ? <Play size={13} weight="fill" /> : <Pause size={13} weight="fill" />}
              {contact.bot_paused_at ? "Bot paused · Resume" : "Pause bot"}
            </button>
          )}
          {!group && <button
            type="button"
            className="rounded-full p-2 text-[#54656F] hover:bg-black/5"
            title="Flag for team"
            aria-label="Flag for team"
            onClick={async () => {
              try {
                await updateStaffInquiry(contact.number_label, contact.customer_phone, "open");
                toast.success("Chat flagged for team");
              } catch (error) {
                toast.error(errorMessage(error, "Couldn't flag the chat"));
              }
            }}
          ><WarningCircle size={18} /></button>}
          {!group && <button
            type="button"
            className={cn("relative rounded-full p-2 text-[#54656F] hover:bg-black/5", panel === "orders" && "bg-black/5")}
            onClick={() => setPanel((p) => (p === "orders" ? null : "orders"))}
            title="Order details"
            aria-label="Order details"
            data-testid="toggle-orders-btn"
          >
            <Package size={21} />
            {thread.orders.length > 0 && (
              <span className="absolute right-0.5 top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-forest px-1 text-[9px] font-bold text-white">{thread.orders.length}</span>
            )}
          </button>}
          {owner && messages.length > 0 && (
            <button
              type="button"
              className={cn("rounded-full p-2 text-[#54656F] hover:bg-black/5", pickedMsgs && "bg-black/5")}
              onClick={() => setPickedMsgs((p) => (p ? null : new Set()))}
              title="Select messages to delete"
              aria-label="Select messages"
              data-testid="select-messages-btn"
            >
              <Checks size={21} />
            </button>
          )}
          <button
            type="button"
            className={cn("rounded-full p-2 text-[#54656F] hover:bg-black/5", panel === "info" && "bg-black/5")}
            onClick={() => setPanel((p) => (p === "info" ? null : "info"))}
            title="Contact info"
            aria-label="Contact info"
            data-testid="contact-info-btn"
          >
            <Info size={21} />
          </button>
        </div>

        <div className="chat-wallpaper min-h-0 flex-1 overflow-y-auto">
          <MessageList messages={messages} namePrefix={thread.orders[0]?.order_id || ""} contactName={contact.name || fmtPhone(contact.customer_phone)}
            picked={pickedMsgs} onPick={pickMsg} />
        </div>

        <ConfirmDialog
          open={askDeleteMsgs}
          onOpenChange={setAskDeleteMsgs}
          testId="delete-messages"
          title={`Delete ${pickedMsgs?.size || 0} message${pickedMsgs?.size === 1 ? "" : "s"}?`}
          description="They will be removed from Custom Label and the database for everyone on the team, with their photos and files. This can't be undone. Saved orders are kept, and the customer's own WhatsApp is not affected."
          confirmLabel="Delete forever"
          onConfirm={deletePickedMsgs}
        />
        {pickedMsgs ? (
          <SelectBar
            testId="messages-select-bar"
            what={pickedMsgs.size === 1 ? "message" : "messages"}
            count={pickedMsgs.size}
            total={messages.length}
            onAll={() => setPickedMsgs(pickedMsgs.size === messages.length ? new Set() : new Set(messages.map((m) => m.id)))}
            onDelete={() => setAskDeleteMsgs(true)}
            onCancel={() => setPickedMsgs(null)}
          />
        ) : group ? (
          <TeamComposer
            contact={contact}
            canPost={me?.role !== "employee" || (me.permissions || []).includes("team")}
            onPosted={(t) => {
              setThread(t);
              onSent();
            }}
          />
        ) : (
        <form onSubmit={send} className="bg-[#F0F2F5] px-3 py-2.5" data-testid="reply-form">
          {!number.can_send ? (
            <p className="text-xs text-muted" data-testid="cannot-send-note">
              {number.exists
                ? "This number is paused or not set up for sending. Check Settings → WhatsApp numbers."
                : `Chat history only: ${number.label} isn't connected to WhatsApp yet, so you can read this chat but not reply here.`}
            </p>
          ) : lateReply ? (
            <div className="flex flex-wrap items-center justify-between gap-2" data-testid="late-reply-note">
              <p className="text-xs text-muted">
                The 24-hour window has closed, so your reply will be sent as the <b>{number.late_reply}</b> template (small Meta fee), with the
                customer's name and order filled in. Photos and files need an open window.
              </p>
              <Button size="sm" variant="outline" onClick={() => setTplFor({ order: null, confirmation: false })} type="button" data-testid="open-template-btn">
                <FileText size={14} /> Other template
              </Button>
            </div>
          ) : !contact.window_open ? (
            <div className="flex flex-wrap items-center justify-between gap-2" data-testid="window-closed-note">
              <p className="text-xs text-muted">
                Typed replies only work within 24 hours of the customer's last message. Send an approved template, or set one up for late
                replies: open Send template, set a blank to "Your message" and tick "Use for replies after 24 hours".
              </p>
              <Button size="sm" onClick={() => setTplFor({ order: null, confirmation: false })} type="button" data-testid="open-template-btn">
                <FileText size={14} /> Send template
              </Button>
            </div>
          ) : null}
          {file && (
            <div className="mb-2 flex items-center gap-3 rounded-lg border border-line bg-cream/60 p-2" data-testid="attachment-chip">
              {filePreview ? (
                <img src={filePreview} alt="" className="h-12 w-12 rounded object-cover" />
              ) : (
                <FileText size={28} className="text-forest" />
              )}
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{file.name}</div>
                <div className="text-xs text-muted">
                  {fmtSize(file.size)} · {file.type.startsWith("audio/") ? "voice notes and audio can't have a caption" : "the text box is the caption"}
                </div>
              </div>
              <button type="button" className="rounded-md p-1 text-muted hover:bg-sand" onClick={() => setFile(null)} aria-label="Remove attachment" data-testid="attachment-remove">
                <X size={16} />
              </button>
            </div>
          )}
          <div className="mt-1 flex items-end gap-2">
            <input
              ref={fileInput}
              type="file"
              className="hidden"
              accept="image/jpeg,image/png,video/mp4,video/3gpp,audio/aac,audio/mp4,audio/mpeg,audio/amr,audio/ogg,application/pdf,text/plain,.doc,.docx,.xls,.xlsx,.ppt,.pptx"
              onChange={(e) => {
                pickFile(e.target.files?.[0]);
                e.target.value = "";
              }}
              data-testid="attach-input"
            />
            {canReply && !lateReply && (
              <button type="button" className="mb-1 rounded-full p-2 text-[#54656F] hover:bg-black/5" onClick={() => fileInput.current?.click()} title="Attach a photo or file" aria-label="Attach a photo or file" data-testid="attach-btn">
                <Paperclip size={22} />
              </button>
            )}
            <Textarea
              data-testid="reply-input"
              rows={1}
              onPaste={(e) => {
                const f = [...(e.clipboardData?.files || [])][0];
                if (f && canReply) {
                  e.preventDefault();
                  pickFile(f);
                }
              }}
              placeholder={
                canReply
                  ? file
                    ? "Add a caption (optional)…"
                    : lateReply
                      ? `Type a reply… (sent as the "${number.late_reply}" template)`
                      : "Type a reply… (Enter to send, Shift+Enter for a new line)"
                  : "Replies are disabled for this chat"
              }
              disabled={!canReply || sending}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              className="max-h-40 min-h-[42px] resize-none rounded-lg border-0 bg-white px-3 py-2.5 text-[15px] shadow-none focus-visible:ring-1"
            />
            {canReply && (
              <button
                type="button"
                className="mb-1 rounded-full p-2 text-[#54656F] hover:bg-black/5"
                onClick={() => setTplFor({ order: null, confirmation: false })}
                title="Send a template"
                aria-label="Send a template"
                data-testid="template-btn"
              >
                <FileText size={22} />
              </button>
            )}
            <button
              type="submit"
              disabled={!canReply || sending || (!text.trim() && !file)}
              className="grid h-[42px] w-[42px] shrink-0 place-items-center rounded-full bg-forest text-white transition-opacity hover:opacity-90 disabled:opacity-40"
              data-testid="reply-send-btn"
              aria-label="Send"
            >
              {sending ? <Spinner /> : <PaperPlaneRight size={20} weight="fill" />}
            </button>
          </div>
        </form>
        )}
      </div>

      {/* Orders: side panel on wide screens, toggle on smaller ones */}
      {/* Orders or contact info: a side panel on wide screens, sliding over the chat on smaller ones */}
      <aside
        className={cn(
          "absolute inset-y-0 right-0 z-20 w-full shrink-0 border-l border-line bg-cream sm:w-96 xl:static xl:z-auto",
          panel === "info" ? "xl:w-[400px]" : "xl:w-80",
          panel ? "block" : "hidden xl:block"
        )}
      >
        {panel === "info" || group ? (
          <ContactInfo
            thread={thread}
            onClose={() => setPanel(null)}
            onShowOrders={() => setPanel("orders")}
            onTemplate={() => setTplFor({ order: null, confirmation: false })}
            onDelete={owner ? removeChat : null}
          />
        ) : (
          <OrdersPanel
            thread={thread}
            onChanged={load}
            onConfirm={(o) => setTplFor({ order: o, confirmation: true })}
            onClose={panel === "orders" ? () => setPanel(null) : null}
          />
        )}
      </aside>

      <TemplateDialog
        open={!!tplFor}
        onClose={() => setTplFor(null)}
        numberLabel={contact.number_label}
        phone={contact.customer_phone}
        contactName={contact.name}
        orders={thread.orders}
        order={tplFor?.order || null}
        confirmation={!!tplFor?.confirmation}
        message={text}
        onSent={(res) => {
          if (res?.contact && res.contact.number_label === contact.number_label) {
            setThread(res);
            setText(""); // the typed text may have gone out as the template's message
          } else load();
          onSent();
        }}
      />
    </div>
  );
}

/* ---------- Page ---------- */
const TITLES = { important: "Important Chat/Order", booking: "Required Order Booking" };
const MARKS = { important: "important_at", booking: "booking_at" };
/** The Chats page, and with `section` the "Important Chat/Order" or "Required Order Booking" page: only the chats the team marked. */
export default function Chats({ section = "" }) {
  const [params, setParams] = useSearchParams();
  const [loaded, setItems] = useState([]); // what the server last sent
  const [loadedFor, setLoadedFor] = useState(""); // the search it was for
  const [unsearched, setUnsearched] = useState([]); // the list as it was before searching
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [number, setNumber] = useState("");
  const typed = query.trim();
  const searching = typed !== loadedFor;
  const items = useMemo(() => {
    if (!searching) return loaded;
    const here = unsearched.filter((c) => !number || c.number_label === number);
    return typed ? quickMatches(here, typed) : here;
  }, [searching, loaded, unsearched, typed, number]);
  const changeLists = (change) => {
    setItems(change);
    setUnsearched(change);
  };
  const [numbers, setNumbers] = useState([]);
  const [archivedView, setArchivedView] = useState(false);
  const [archivedInfo, setArchivedInfo] = useState({ archived: 0, archived_unread: 0 });
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [limit, setLimit] = useState(CHATS_STEP);
  const [loadingMore, setLoadingMore] = useState(false);
  useEffect(() => setLimit(CHATS_STEP), [query, number, archivedView, unreadOnly]);
  const sel = useMemo(() => (params.get("phone") && params.get("number") ? { label: params.get("number"), phone: params.get("phone") } : null), [params]);

  const openChat = useRef(null);
  openChat.current = sel;
  const running = useRef(null); // the request on its way: only the newest may update the list, older ones are dropped
  const load = useCallback(async () => {
    running.current?.abort();
    const request = (running.current = new AbortController());
    try {
      const list = await getConversations(typed, number, archivedView, limit, unreadOnly, section, request.signal);
      if (request.signal.aborted) return;
      setLoadedFor(typed);
      if (!typed) setUnsearched(list);
      setItems((old) => {
        // Unread filter: the chat you're reading stays in the list until you open another one
        const open = (x) => openChat.current && x.number_label === openChat.current.label && x.customer_phone === openChat.current.phone;
        const at = unreadOnly && !list.some(open) ? old.findIndex(open) : -1;
        return at < 0 ? list : [...list.slice(0, at), { ...old[at], unread: 0, team_unread: 0 }, ...list.slice(at)];
      });
      setLoadingMore(false);
    } catch (e) {
      /* keep the last list while polling */
    } finally {
      if (!request.signal.aborted) {
        running.current = null;
        setLoading(false);
      }
    }
  }, [typed, number, archivedView, limit, unreadOnly, section]);

  // The unread counts load on their own: the list never waits for them
  const countsFor = useRef(""); // the filters now chosen: a late answer for other ones is dropped
  const counting = useRef(0);
  const loadCounts = useCallback(async () => {
    const filters = (countsFor.current = `${number}|${archivedView}|${section}`);
    counting.current++;
    try {
      const counts = await getUnread(number, archivedView, section);
      if (filters === countsFor.current) setArchivedInfo(counts);
    } catch (e) {
      /* keep the last counts while polling */
    } finally {
      counting.current--;
    }
  }, [number, archivedView, section]);
  const refresh = () => {
    load();
    loadCounts();
  };

  useEffect(() => {
    const t = setTimeout(load, 250);
    // a long list or a search is heavier to fetch: refresh it less often; never cut off one still on its way
    const i = setInterval(() => running.current || load(), typed || limit > 300 ? 15000 : 5000);
    return () => {
      clearTimeout(t);
      clearInterval(i);
      running.current?.abort();
      running.current = null;
    };
  }, [load, limit, typed]);

  useEffect(() => {
    loadCounts();
    const i = setInterval(() => counting.current || loadCounts(), 5000);
    return () => clearInterval(i);
  }, [loadCounts]);

  useEffect(() => {
    chatNumbers()
      .then((list) => setNumbers(list))
      .catch(() => {});
  }, []);

  const select = (s) => setParams(s ? { number: s.label, phone: s.phone } : {}, { replace: false });
  const sameChat = (a, b) => a.number_label === b.number_label && a.customer_phone === b.customer_phone;
  const chatChanged = (updated) => {
    // show the change straight away (a chat archived/unarchived leaves this list), then refresh from the server
    const pinned = (x) => (!section && x.pinned_at && !x.archived ? 1 : 0);
    const pinOrder = (a, b) => (section ? 0 : (b.pinned_at || "").localeCompare(a.pinned_at || ""));
    changeLists((list) =>
      list
        .map((x) => (sameChat(x, updated) ? { ...x, ...updated } : x))
        .filter((x) => (section ? !!x[MARKS[section]] : query.trim() || !!x.archived === archivedView))
        .sort((a, b) => pinned(b) - pinned(a) || pinOrder(a, b) || b.last_message_at.localeCompare(a.last_message_at))
    );
    refresh();
  };
  const chatDeleted = (c) => {
    changeLists((list) => list.filter((x) => !sameChat(x, c)));
    if (sel && sel.label === c.number_label && sel.phone === c.customer_phone) select(null);
    refresh();
  };

  // Owner only: choose several chats and delete them together
  const { me } = useSession();
  const owner = me?.role !== "employee";
  const [picked, setPicked] = useState(null); // null, or a Set of "number|phone" while choosing
  const [askDelete, setAskDelete] = useState(false);
  const keyOf = (c) => `${c.number_label}|${c.customer_phone}`;
  const pick = (c) => setPicked((old) => {
    const next = new Set(old);
    next.has(keyOf(c)) ? next.delete(keyOf(c)) : next.add(keyOf(c));
    return next;
  });
  const deletePicked = async () => {
    const chats = items.filter((c) => picked.has(keyOf(c))).map((c) => ({ label: c.number_label, phone: c.customer_phone }));
    try {
      const r = await deleteChats(chats);
      toast.success(`${r.deleted} chat${r.deleted === 1 ? "" : "s"} deleted (${r.messages} message${r.messages === 1 ? "" : "s"}). Orders were kept.`);
      changeLists((list) => list.filter((c) => !picked.has(keyOf(c))));
      if (sel && picked.has(`${sel.label}|${sel.phone}`)) select(null);
      setPicked(null);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't delete these chats"));
    }
  };

  return (
    <div className="-mx-4 -my-6 sm:-mx-6 lg:-mx-10 lg:-my-10">
      <div className="flex h-[calc(100vh-57px)] min-h-[480px] overflow-hidden border-line bg-white lg:h-screen">
        <div className={cn("w-full shrink-0 border-r border-line lg:w-80", sel ? "hidden lg:block" : "block")}>
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <h1 className="font-heading text-lg font-extrabold">{TITLES[section] || "Chats"}</h1>
            <div className="flex items-center gap-3">
              {!section && numbers.every((n) => n.history) && (
                <Link to="/settings?tab=whatsapp" className="text-xs font-medium text-forest hover:underline">
                  Add a number
                </Link>
              )}
              {owner && !section && !picked && items.length > 0 && (
                <button type="button" onClick={() => setPicked(new Set())} className="text-xs font-medium text-forest hover:underline" data-testid="chats-select"
                  title="Choose several chats to delete">
                  Select
                </button>
              )}
            </div>
          </div>
          {picked && (
            <SelectBar
              testId="chats-select-bar"
              what={picked.size === 1 ? "chat" : "chats"}
              count={picked.size}
              total={items.length}
              onAll={() => setPicked(picked.size === items.length ? new Set() : new Set(items.map(keyOf)))}
              onDelete={() => setAskDelete(true)}
              onCancel={() => setPicked(null)}
            />
          )}
          <ConfirmDialog
            open={askDelete}
            onOpenChange={setAskDelete}
            testId="delete-chats"
            title={`Delete ${picked?.size || 0} chat${picked?.size === 1 ? "" : "s"} permanently?`}
            description="All their messages, photos and files will be removed from Custom Label and the database for everyone on the team, and the chats disappear from your list. They cannot be recovered. Saved orders are kept, and the customers' own WhatsApp is not affected. If a customer messages again, a new chat starts."
            confirmLabel="Delete forever"
            onConfirm={deletePicked}
          />
          <div className={picked ? "h-[calc(100%-101px)]" : "h-[calc(100%-53px)]"}>
            <ConversationList
              items={items}
              searching={searching}
              loading={loading}
              selected={sel}
              onSelect={select}
              query={query}
              setQuery={setQuery}
              numbers={numbers}
              number={number}
              setNumber={setNumber}
              archivedView={archivedView}
              setArchivedView={(v) => {
                setLoading(true);
                changeLists([]);
                setArchivedView(v);
              }}
              archivedInfo={archivedInfo}
              onChatChanged={chatChanged}
              onChatDeleted={chatDeleted}
              unreadOnly={unreadOnly}
              setUnreadOnly={(v) => {
                setLoading(true);
                changeLists([]);
                setUnreadOnly(v);
              }}
              limit={limit}
              loadingMore={loadingMore}
              onMore={() => {
                setLoadingMore(true);
                setLimit((n) => Math.min(CHATS_MAX, n + 2 * CHATS_STEP));
              }}
              onTop={() => setLimit(CHATS_STEP)} // back at the top: refresh only the newest chats again
              picked={picked}
              onPick={pick}
              section={section}
            />
          </div>
        </div>
        <div className={cn("min-w-0 flex-1", sel ? "block" : "hidden lg:block")}>
          {sel ? (
            <Thread key={`${sel.label}|${sel.phone}`} sel={sel} onBack={() => select(null)} onSent={refresh} onDeleted={() => {
                select(null);
                refresh();
              }} />
          ) : (
            <div className="grid h-full place-items-center p-6">
              <EmptyState
                icon={ChatsTeardrop}
                title="Pick a chat"
                text="Search by phone, customer name, order ID or anything they wrote. The bot shows the order details it read next to each chat."
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
