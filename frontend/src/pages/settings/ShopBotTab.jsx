import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { FloppyDisk, ArrowCounterClockwise, ChatCircleText, CheckCircle, Prohibit, CaretRight, Palette } from "@phosphor-icons/react";
import { getItemColours, getSettings, saveColoursOut, saveSettings, errorMessage } from "../../lib/api";
import { useSession } from "../../lib/session";
import { Label, Textarea, Spinner } from "../../components/ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "../../components/ui/overlays";
import { cn } from "../../lib/utils";
import { Button } from "../../components/ui/button";
import SettingsCard from "./SettingsCard";
import LearningCard from "./LearningCard";

const BOT_FIELDS = [
  {
    key: "greeting",
    label: "Reply to Hi / Hello",
    help: "Sent when a message is only a greeting (Hi, Hello, Namaste, Good morning...). {platform} becomes Meesho or Flipkart for that WhatsApp number. Leave it empty for the default wording.",
    rows: 3,
  },
  { key: "ask_order_id", label: "1. Order ID question", help: "Sent when a customer first messages you with something other than a greeting, or types start / restart." },
  { key: "ask_product_name", label: "2. Name to print", help: "" },
  { key: "ask_charm", label: "3. Charm choice", help: "" },
  { key: "ask_notes", label: "4. Notes", help: "Customers can reply none, no, skip or - to leave notes empty." },
  { key: "thank_you", label: "5. Thank-you message", help: "Sent once all four answers are in.", rows: 6 },
  {
    key: "knowledge",
    label: "Shop facts for the bot",
    help: "The bot answers customer questions only from these facts (e.g. both-side printing, delivery time, fonts, return policy). If something isn't here, it says your team will confirm. Leave out prices if you don't want the bot to quote them.",
    rows: 6,
  },
];
const PLACEHOLDERS = ["{shop_name}", "{order_id}", "{name}", "{charm}", "{colour}", "{quantity}", "{extra}", "{notes}"];

function fill(text, values) {
  return Object.entries(values).reduce((t, [k, v]) => t.split(`{${k}}`).join(v), text || "");
}

const SHOP_NAMES = ["CELED HUB", "Meestuff"];
const numbers = (text) => (text || "").match(/\d+/g)?.map(Number) || [];

/** The button at the top of the page: tick the charms that are out of stock on the chart. */
function CharmsOut() {
  const { settings, setSettings } = useSession();
  const chart = settings?.charm_chart || [];
  const saved = numbers(settings?.bot?.charms_out);
  const [open, setOpen] = useState(false);
  const [out, setOut] = useState([]);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(false);
  const toggle = (n) => setOut((list) => (list.includes(n) ? list.filter((x) => x !== n) : [...list, n]));

  // read again each time: somebody else may have changed the list or the bot's wording since this page was opened
  const show = async () => {
    setLoading(true);
    try {
      const now = await getSettings();
      setSettings(now);
      setOut(numbers(now.bot?.charms_out));
      setOpen(true);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const save = async () => {
    setSaving(true);
    try {
      setSettings(await saveSettings("bot", { ...settings.bot, charms_out: out.join(", ") }));
      toast.success(out.length ? `${out.length} charm${out.length === 1 ? "" : "s"} marked out of stock` : "Every charm is in stock");
      setOpen(false);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={show}
        disabled={loading}
        className="flex w-full items-center gap-4 rounded-2xl bg-terracotta px-5 py-4 text-left text-white shadow-card transition hover:brightness-95 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-terracotta"
        data-testid="charms-out-open"
      >
        <Prohibit size={30} weight="duotone" className="shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block font-heading text-lg font-bold">Charms out of stock</span>
          <span className="block text-sm" data-testid="charms-out-now">
            {saved.length ? `Now: ${saved.map((n) => `${n} (${chart.find((c) => c.id === n)?.name || "?"})`).join(", ")}` : "Every charm is in stock"}
          </span>
        </span>
        {loading ? <Spinner /> : <CaretRight size={22} weight="bold" className="shrink-0" />}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>Charms out of stock</DialogTitle>
            <DialogDescription>Tap each charm that is not available. The bot won't take it and asks the customer for another number.</DialogDescription>
          </DialogHeader>
          <div className="grid max-h-[55vh] grid-cols-2 gap-2 overflow-y-auto p-1 sm:grid-cols-4">
            {chart.map(({ id, name }) => {
              const off = out.includes(id);
              return (
                <button
                  key={id}
                  type="button"
                  aria-pressed={off}
                  onClick={() => toggle(id)}
                  className={cn(
                    "flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition",
                    off ? "border-danger bg-red-50 font-semibold text-danger" : "border-line bg-white text-ink hover:border-forest/40"
                  )}
                  data-testid={`charm-out-${id}`}
                >
                  <span className="w-6 shrink-0 font-mono">{id}</span>
                  <span className={cn("min-w-0 break-words", off && "line-through")}>{name}</span>
                </button>
              );
            })}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOut([])} disabled={!out.length || saving}>All in stock</Button>
            <Button type="button" onClick={save} disabled={saving} data-testid="charms-out-save">
              {saving ? <Spinner /> : <FloppyDisk size={16} />} Save ({out.length} out of stock)
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

const selectClass = "h-11 w-full rounded-lg border border-line bg-white px-3 text-sm";
const outOf = (data) => Object.fromEntries((data?.items || []).filter((i) => i.out?.length).map((i) => [i.name, i.out]));

/** The second button: pick the main category and the item, then tick its colours that are out of stock. */
function ColoursOut() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState("");
  const [open, setOpen] = useState(false);
  const [out, setOut] = useState({});
  const [category, setCategory] = useState("");
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(false);
  const load = () => {
    setFailed("");
    return getItemColours().then((d) => {
      setData(d);
      return d;
    }).catch((err) => setFailed(errorMessage(err)));
  };
  useEffect(() => {
    load();
  }, []);

  const items = (data?.items || []).filter((i) => i.colours.length);
  const categories = [...new Set(items.map((i) => i.category || "Other"))];
  const inCategory = items.filter((i) => (i.category || "Other") === category);
  const item = inCategory.find((i) => i.name === name);
  const ticked = out[name] || [];
  const list = (map) => Object.entries(map).filter(([, c]) => c.length);
  const total = list(out).reduce((n, [, c]) => n + c.length, 0);
  const saved = list(outOf(data));
  const toggle = (c) => setOut({ ...out, [name]: ticked.includes(c) ? ticked.filter((x) => x !== c) : [...ticked, c] });
  const pick = (i) => {
    setCategory(i?.category || "Other");
    setName(i?.name || "");
  };

  const save = async () => {
    setSaving(true);
    try {
      setData(await saveColoursOut(Object.fromEntries(list(out))));
      toast.success(total ? `${total} colour${total === 1 ? "" : "s"} marked out of stock` : "Every colour is in stock");
      setOpen(false);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={async () => {
          setLoading(true);
          const now = await load(); // as it is saved now
          setLoading(false);
          if (!now) return;
          setOut(outOf(now));
          setCategory("");
          setName("");
          setOpen(true);
        }}
        disabled={loading}
        className="flex w-full items-center gap-4 rounded-2xl bg-forest px-5 py-4 text-left text-white shadow-card transition hover:brightness-95 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-forest"
        data-testid="colours-out-open"
      >
        <Palette size={30} weight="duotone" className="shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block font-heading text-lg font-bold">Colours out of stock</span>
          <span className="block text-sm" data-testid="colours-out-now">
            {failed ? `${failed} Tap to try again.` : !data ? "Loading..." : saved.length ? `Now: ${saved.map(([n, c]) => `${n} (${c.join(", ")})`).join(", ")}` : "Every colour is in stock"}
          </span>
        </span>
        {loading ? <Spinner /> : <CaretRight size={22} weight="bold" className="shrink-0" />}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Colours out of stock</DialogTitle>
            <DialogDescription>Choose the item, then tap each colour that is not available. Its label then says Check Colour in red. The bot asks the customer for another colour when no item of that category has it left.</DialogDescription>
          </DialogHeader>
          <div className="max-h-[55vh] space-y-4 overflow-y-auto p-1">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="colours-out-category">Main category</Label>
                <select
                  id="colours-out-category"
                  className={selectClass}
                  value={category}
                  onChange={(e) => {
                    const only = items.filter((i) => (i.category || "Other") === e.target.value);
                    setCategory(e.target.value);
                    setName(only.length === 1 ? only[0].name : "");
                  }}
                  data-testid="colours-out-category"
                >
                  <option value="">Choose a category</option>
                  {categories.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="colours-out-item">Item name</Label>
                <select id="colours-out-item" className={selectClass} value={name} disabled={!category} onChange={(e) => setName(e.target.value)} data-testid="colours-out-item">
                  <option value="">{category ? "Choose an item" : "Choose a category first"}</option>
                  {inCategory.map((i) => (
                    <option key={i.name} value={i.name}>
                      {i.name + (out[i.name]?.length ? ` (${out[i.name].length} out of stock)` : "")}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {item && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {item.colours.map((c) => {
                  const off = ticked.includes(c);
                  return (
                    <button
                      key={c}
                      type="button"
                      aria-pressed={off}
                      onClick={() => toggle(c)}
                      className={cn(
                        "rounded-lg border px-3 py-2 text-left text-sm transition",
                        off ? "border-danger bg-red-50 font-semibold text-danger line-through" : "border-line bg-white text-ink hover:border-forest/40"
                      )}
                      data-testid={`colour-out-${c}`}
                    >
                      {c}
                    </button>
                  );
                })}
              </div>
            )}
            {list(out).length > 0 && (
              <div className="space-y-1.5">
                <p className="text-sm font-semibold text-ink">Out of stock now</p>
                {list(out).map(([n, c]) => (
                  <button key={n} type="button" onClick={() => pick(items.find((i) => i.name === n))} className="block w-full rounded-lg bg-cream px-3 py-2 text-left text-sm hover:bg-forest-50">
                    <b>{n}</b>: {c.join(", ")}
                  </button>
                ))}
              </div>
            )}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOut({})} disabled={!total || saving}>All in stock</Button>
            <Button type="button" onClick={save} disabled={saving} data-testid="colours-out-save">
              {saving ? <Spinner /> : <FloppyDisk size={16} />} Save ({total} out of stock)
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function ShopCard() {
  const { settings, setSettings } = useSession();
  const [shopName, setShopName] = useState(settings?.shop?.shop_name || "");
  const [saving, setSaving] = useState(false);
  useEffect(() => setShopName(settings?.shop?.shop_name || ""), [settings?.shop?.shop_name]);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      setSettings(await saveSettings("shop", { shop_name: shopName }));
      toast.success("Shop name saved");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save}>
      <SettingsCard
        title="Shop profile"
        description="Shown under the logo in the sidebar. Use {shop_name} in bot messages to include it."
        testId="shop-card"
        footer={
          <Button type="submit" disabled={saving || shopName.trim() === (settings?.shop?.shop_name || "")} data-testid="shop-save-btn">
            {saving ? <Spinner /> : <FloppyDisk size={16} />} Save
          </Button>
        }
      >
        <div className="max-w-md space-y-1.5">
          <Label id="shop-name-label">Shop name</Label>
          <div role="radiogroup" aria-labelledby="shop-name-label" className="grid grid-cols-2 gap-3">
            {SHOP_NAMES.map((name) => (
              <button
                key={name}
                type="button"
                role="radio"
                aria-checked={shopName === name}
                onClick={() => setShopName(name)}
                className={cn(
                  "flex items-center justify-between gap-2 rounded-xl border-2 px-4 py-3 text-left font-semibold transition",
                  shopName === name ? "border-forest bg-forest-50 text-forest" : "border-line bg-white text-ink hover:border-forest/40"
                )}
                data-testid={`shop-name-${name}`}
              >
                {name} {shopName === name && <CheckCircle size={20} weight="fill" />}
              </button>
            ))}
          </div>
          {shopName && !SHOP_NAMES.includes(shopName) && <p className="text-xs text-muted">Saved now: {shopName}. Pick one of the two and save.</p>}
        </div>
      </SettingsCard>
    </form>
  );
}

function BotCard() {
  const { settings, setSettings } = useSession();
  const defaults = settings?.defaults?.bot || {};
  const [form, setForm] = useState(settings?.bot || {});
  const [saving, setSaving] = useState(false);
  // saving the charms above refreshes the settings: wording being typed here is kept
  const loaded = useRef(settings?.bot || {});
  useEffect(() => {
    const next = settings?.bot || {};
    const before = loaded.current;
    loaded.current = next;
    setForm((f) => Object.fromEntries(Object.keys(next).map((k) => [k, (f[k] ?? "") !== (before[k] ?? "") ? f[k] : next[k]])));
  }, [settings?.bot]);

  const dirty = BOT_FIELDS.some(({ key }) => (form[key] || "") !== (settings?.bot?.[key] || ""));
  const preview = useMemo(
    () =>
      fill(form.thank_you, {
        shop_name: settings?.shop?.shop_name || "Your shop",
        order_id: "123456789012_1",
        name: "Aarav",
        charm: "Heart",
        colour: "Black",
        quantity: "2",
        extra: "\nColour: Black\nQuantity: 2", // {extra}: colour and quantity lines, only when the customer gave them
        notes: "Gift wrap",
      }),
    [form.thank_you, settings?.shop?.shop_name]
  );

  const save = async (e) => {
    e.preventDefault();
    const empty = BOT_FIELDS.find(({ key }) => !["knowledge", "greeting"].includes(key) && !(form[key] || "").trim());
    if (empty) return toast.error(`"${empty.label}" can't be empty`);
    setSaving(true);
    try {
      setSettings(await saveSettings("bot", Object.fromEntries(BOT_FIELDS.map(({ key }) => [key, form[key] ?? ""]))));
      toast.success("Bot messages saved. The bot uses them from the next message.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save}>
      <SettingsCard
        title="Bot messages"
        description="What the WhatsApp bot says, in order. Write in English, Hindi, Hinglish or anything else; every customer gets the same text."
        testId="bot-card"
        footer={
          <Button type="submit" disabled={saving || !dirty} data-testid="bot-save-btn">
            {saving ? <Spinner /> : <FloppyDisk size={16} />} Save messages
          </Button>
        }
      >
        <div className="grid gap-5 lg:grid-cols-[1fr_280px]">
          <div className="grid gap-4">
            {BOT_FIELDS.map(({ key, label, help, rows }) => (
              <div key={key} className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor={`bot-${key}`}>{label}</Label>
                  {defaults[key] && form[key] !== defaults[key] && (
                    <button type="button" className="inline-flex items-center gap-1 text-xs font-medium text-forest hover:underline" onClick={() => setForm({ ...form, [key]: defaults[key] })} data-testid={`bot-reset-${key}`}>
                      <ArrowCounterClockwise size={12} /> Default
                    </button>
                  )}
                </div>
                <Textarea
                  id={`bot-${key}`}
                  data-testid={`bot-${key}-input`}
                  rows={rows || 2}
                  className="min-h-0"
                  maxLength={key === "knowledge" ? 3000 : key === "thank_you" ? 1500 : 1000}
                  value={form[key] || ""}
                  onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                />
                {help && <p className="text-xs text-muted">{help}</p>}
              </div>
            ))}
            <p className="text-xs text-muted">
              Placeholders for the thank-you message:{" "}
              {PLACEHOLDERS.map((p) => (
                <code key={p} className="mr-1 rounded bg-sand px-1 py-0.5 font-mono text-[11px] text-ink">
                  {p}
                </code>
              ))}
            </p>
          </div>
          <div>
            <div className="sticky top-6 rounded-2xl bg-[#E7DFD3] p-3" data-testid="bot-preview">
              <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-muted">
                <ChatCircleText size={14} /> Thank-you preview
              </div>
              <div className="whitespace-pre-wrap rounded-xl rounded-tl-sm bg-white px-3 py-2 text-sm text-ink shadow-card">{preview}</div>
            </div>
          </div>
        </div>
      </SettingsCard>
    </form>
  );
}

export default function ShopBotTab() {
  const { me } = useSession();
  return (
    <div className="grid gap-6">
      <CharmsOut />
      <ColoursOut />
      <ShopCard />
      <BotCard />
      {me?.role !== "employee" && <LearningCard />}
    </div>
  );
}
