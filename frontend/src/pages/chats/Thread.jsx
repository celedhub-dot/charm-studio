import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChatsTeardrop } from "@phosphor-icons/react";
import { deleteChat, deleteMessages, errorMessage, getThread, sendInboxMedia, sendInboxMessage, setBotPaused } from "../../lib/api";
import { Spinner } from "../../components/ui/primitives";
import { ConfirmDialog } from "../../components/ui/overlays";
import { EmptyState } from "../../components/common";
import { cn } from "../../lib/utils";
import TemplateDialog from "../../components/TemplateDialog";
import ContactInfo, { fmtPhone } from "../../components/ContactInfo";
import TeamComposer from "../../components/TeamComposer";
import { useSession } from "../../lib/session";
import MessageList from "./MessageList";
import OrdersPanel from "./OrdersPanel";
import ReplyForm from "./ReplyForm";
import { SelectBar } from "./select";
import ThreadHeader from "./ThreadHeader";

/** One open chat, with the customer's orders or their contact info next to it. */
export default function Thread({ sel, onBack, onSent, onDeleted }) {
  const [thread, setThread] = useState(null);
  const { me } = useSession();
  const [text, setText] = useState("");
  const [file, setFile] = useState(null); // attachment waiting to be sent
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
  const lateReply = !contact.window_open && !!number.late_reply; // typed replies go out as the late-reply template
  const group = contact.customer_phone?.startsWith("g-");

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
        <ThreadHeader
          thread={thread}
          group={group}
          owner={owner}
          onBack={onBack}
          panel={panel}
          setPanel={setPanel}
          pausing={pausing}
          toggleBot={toggleBot}
          pickedMsgs={pickedMsgs}
          setPickedMsgs={setPickedMsgs}
        />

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
          <ReplyForm
            contact={contact}
            number={number}
            lateReply={lateReply}
            text={text}
            setText={setText}
            file={file}
            setFile={setFile}
            sending={sending}
            send={send}
            setTplFor={setTplFor}
          />
        )}
      </div>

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
