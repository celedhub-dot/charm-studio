import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { ArrowsClockwise, Plus, Trash, X } from "@phosphor-icons/react";
import { createOrder, deleteOrder, errorMessage, readOrdersAgain } from "../../lib/api";
import { Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { useSession } from "../../lib/session";
import ComboOrderForm from "./ComboOrderForm";
import OrderEditor, { isBlankOrder } from "./OrderEditor";
import PendingEditor from "./PendingEditor";

const comboItemName = (order) => order.notes?.match(/(?:^|;\s*)Item:\s*([^;]+)/i)?.[1].trim() || "";

/** The customer's orders, next to the open chat. */
export default function OrdersPanel({ thread, onChanged, onConfirm, onClose }) {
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
