import { useEffect, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import {
  Package,
  WhatsappLogo,
  ArrowRight,
  ChatsCircle,
  Tag,
  Robot,
  PencilSimple,
  Plus,
} from "@phosphor-icons/react";
import { getOrders, getStats, getLabelOrderCounts, errorMessage } from "../lib/api";
import { useSession } from "../lib/session";
import { PageHeader, SourceBadge, EmptyState } from "../components/common";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/primitives";
import { Button } from "../components/ui/button";
import { cn, timeAgo } from "../lib/utils";
import ProductListingDialog from "../components/ProductListingDialog";
import LabelOrderCard from "../components/LabelOrderCard";
import LabelOrders, { BigTitle } from "../components/LabelOrders";
import { PacketGraphs, PendingStrip, usePackets } from "../components/Packets";

const ACTIONS = [
  { to: "/orders", label: "Add an order", text: "Record a customisation by hand", icon: PencilSimple, id: "orders" },
  { to: "/extract", label: "Extract from chat", text: "Let AI read your WhatsApp chats", icon: ChatsCircle, id: "extract" },
  { to: "/labels", label: "Stamp labels", text: "Add details to your label PDF", icon: Tag, id: "labels" },
  { to: "/bot", label: "WhatsApp bot", text: "Collect details automatically", icon: Robot, id: "bot" },
];

const SOURCE_NAMES = { manual: "added by hand", ai: "AI", csv: "CSV file", screenshot: "from screenshots", pending: "details still to come" };

// Orders saved from chats: the total, WhatsApp and the other sources, each opening its orders.
function ChatOrders({ title, bySource, added, open, testId }) {
  const all = Object.entries(bySource || {});
  const sum = (list) => list.reduce((a, [, n]) => a + n, 0);
  const others = all.filter(([k, n]) => k !== "whatsapp" && n > 0);
  const part = (name, n, source, style, hint, id, Icon) => {
    const css = cn("block rounded-xl border p-3", style);
    const inside = (
      <>
        <span className="flex items-center gap-1.5 text-xs font-semibold"><Icon size={16} weight="duotone" /> {name}</span>
        <span className="mt-0.5 block font-heading text-2xl font-extrabold tabular-nums text-ink">{bySource ? n.toLocaleString("en-IN") : "–"}</span>
        <span className="block min-h-4 text-xs text-muted">{hint}</span>
      </>
    );
    return open && n ? <Link to={`/orders?${new URLSearchParams({ source, ...(added ? { added } : {}) })}`} className={cn(css, "hover-lift")} data-testid={id}>{inside}</Link>
      : <div className={css} data-testid={id}>{inside}</div>;
  };
  const total = <span className="font-heading text-3xl font-extrabold tabular-nums text-ink">{bySource ? sum(all).toLocaleString("en-IN") : "–"}</span>;
  return (
    <Card data-testid={testId}>
      <CardHeader className="flex-row items-baseline justify-between">
        <BigTitle today={!!added}>{title}</BigTitle>
        {open && sum(all) ? <Link to={added ? `/orders?added=${added}` : "/orders"} className="rounded-md px-1.5 underline decoration-dotted decoration-1 underline-offset-4 hover:bg-sand">{total}</Link> : total}
      </CardHeader>
      <CardContent className="grid grid-cols-2 gap-3">
        {part("WhatsApp", bySource?.whatsapp || 0, "whatsapp", "border-emerald-200 bg-emerald-50 text-emerald-800", "Details complete", `${testId}-whatsapp`, WhatsappLogo)}
        {part("Other sources", sum(others), "other", "border-amber-200 bg-amber-50 text-amber-900",
          others.map(([k, n]) => `${n} ${SOURCE_NAMES[k] || k}`).join(", "), `${testId}-other`, Package)}
      </CardContent>
    </Card>
  );
}

export default function Dashboard() {
  const { me } = useSession();
  const owner = me?.role !== "employee";
  const viewOrders = owner || me.permissions.includes("orders");
  const canAddSku = owner || me.permissions.includes("create");
  const [skuOpen, setSkuOpen] = useState(false);
  const [stats, setStats] = useState(null);
  const [labels, setLabels] = useState(null); // orders by label
  const [labelsFailed, setLabelsFailed] = useState(false);
  const [recent, setRecent] = useState([]);
  const [loading, setLoading] = useState(true);
  const packets = usePackets();

  useEffect(() => {
    Promise.all([getStats(), viewOrders ? getOrders({ limit: 8 }) : { list: [] }])
      .then(([s, o]) => {
        setStats(s);
        setRecent(o.list.slice(0, 8));
      })
      .catch((e) => toast.error(errorMessage(e, "Could not load dashboard")))
      .finally(() => setLoading(false));
  }, [viewOrders]);

  useEffect(() => {
    getLabelOrderCounts().then(setLabels).catch(() => setLabelsFailed(true));
  }, []);

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="A quick look at your customised-charm orders."
        actions={
          canAddSku && (
            <Button onClick={() => setSkuOpen(true)} data-testid="dashboard-new-sku-btn">
              <Plus size={16} /> New SKU / product
            </Button>
          )
        }
      />
      <ProductListingDialog open={skuOpen} onOpenChange={setSkuOpen} />

      <PendingStrip {...packets} className="mb-8" />

      <h2 className="font-heading text-xl font-extrabold text-ink">Orders by chat</h2>
      <p className="mb-4 text-sm text-muted">Orders saved from WhatsApp chats and from other sources.{viewOrders && " Click any number to see its orders."}</p>
      <div className="grid gap-4 xl:grid-cols-2">
        <ChatOrders title="Total orders" bySource={stats?.by_source} open={viewOrders} testId="stat-total" />
        <ChatOrders title="Today's orders" bySource={stats?.today_by_source} added="today" open={viewOrders} testId="stat-today" />
      </div>
      {labels ? <LabelOrders counts={labels} /> : labelsFailed ? (
        <p className="mt-8 text-sm text-muted">Orders by label could not be loaded. Open the Dashboard again in a minute.</p>
      ) : <div className="mt-8 h-64 animate-pulse rounded-2xl bg-sand" />}
      <PacketGraphs counts={packets.counts} />

      <div className="mt-8 grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>Recent orders</CardTitle>
            <Button asChild variant="link" size="sm" data-testid="dashboard-view-all-btn">
              <Link to="/orders">
                View all <ArrowRight size={14} />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-2">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="h-12 animate-pulse rounded-xl bg-sand" />
                ))}
              </div>
            ) : recent.length === 0 ? (
              <EmptyState icon={Package} title="No orders yet" text="Add one manually or extract them from a WhatsApp chat." />
            ) : (
              <ul className="divide-y divide-line">
                {recent.map((o) => (
                  <li key={o.id} className="flex items-center justify-between gap-3 py-3" data-testid={`recent-order-${o.id}`}>
                    <div className="min-w-0">
                      <div className="truncate font-mono text-sm text-ink">{o.order_id || "—"}</div>
                      <div className="truncate text-xs text-muted">
                        {[o.product_name, o.charm].filter(Boolean).join(" · ") || "No details"}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <SourceBadge source={o.source} />
                      <span className="hidden text-xs text-muted sm:inline">{timeAgo(o.created_at)}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div className="grid content-start gap-3 lg:col-span-2">
          {ACTIONS.map(({ to, label, text, icon: Icon, id }) => (
            <Link
              key={to}
              to={to}
              data-testid={`quick-action-${id}`}
              className="hover-lift group flex items-center gap-4 rounded-2xl border border-line bg-white p-4 shadow-card"
            >
              <span className="grid h-11 w-11 place-items-center rounded-xl bg-forest-50 text-forest transition-colors group-hover:bg-forest group-hover:text-white">
                <Icon size={20} />
              </span>
              <span className="flex-1">
                <span className="block font-heading text-sm font-bold text-ink">{label}</span>
                <span className="block text-xs text-muted">{text}</span>
              </span>
              <ArrowRight size={16} className="text-muted transition-transform group-hover:translate-x-1 group-hover:text-terracotta" />
            </Link>
          ))}
        </div>
      </div>
      {owner && (
        <div className="mt-8">
          <LabelOrderCard />
        </div>
      )}
    </div>
  );
}
