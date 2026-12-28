import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";
import { ChatsTeardrop } from "@phosphor-icons/react";
import { chatNumbers, deleteChats, errorMessage, getConversations, getUnread } from "../lib/api";
import { ConfirmDialog } from "../components/ui/overlays";
import { EmptyState } from "../components/common";
import { cn } from "../lib/utils";
import { useSession } from "../lib/session";
import ConversationList, { CHATS_MAX } from "./chats/ConversationList";
import { SelectBar } from "./chats/select";
import Thread from "./chats/Thread";

const CHATS_STEP = 60; // chats loaded at a time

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
