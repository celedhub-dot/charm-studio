import { useEffect, useRef, useState } from "react";
import { Archive, ArrowLeft, BellSlash, ClipboardText, MagnifyingGlass, NotePencil, Package, PushPin, Star } from "@phosphor-icons/react";
import { Badge, Input, RowsSkeleton, Spinner } from "../../components/ui/primitives";
import { SimpleSelect } from "../../components/ui/overlays";
import { cn } from "../../lib/utils";
import { Avatar, fmtPhone } from "../../components/ContactInfo";
import ChatMenu from "../../components/ChatMenu";
import ImportantNoteDialog from "../../components/ImportantNoteDialog";
import { listTime } from "./format";
import { Tick } from "./select";

export const CHATS_MAX = 1000; // the server's limit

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

export default function ConversationList({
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
