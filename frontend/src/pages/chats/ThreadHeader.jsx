import { toast } from "sonner";
import { ArrowLeft, Checks, Clock, Info, Package, Pause, Play, WarningCircle } from "@phosphor-icons/react";
import { errorMessage, updateStaffInquiry } from "../../lib/api";
import { Badge } from "../../components/ui/primitives";
import { cn } from "../../lib/utils";
import { Avatar, fmtPhone } from "../../components/ContactInfo";
import { hoursLeft } from "./format";

/** The bar above an open chat: who it is, how long we can still reply, and its buttons. */
export default function ThreadHeader({ thread, group, owner, onBack, panel, setPanel, pausing, toggleBot, pickedMsgs, setPickedMsgs }) {
  const { contact, messages, number } = thread;
  const left = hoursLeft(contact.window_closes_at);
  return (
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
  );
}
