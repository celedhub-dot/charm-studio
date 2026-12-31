import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { FloppyDisk, ArrowCounterClockwise, Plus, Trash, ArrowUp, ArrowDown, RocketLaunch, ArrowSquareOut } from "@phosphor-icons/react";
import { getBotRule, saveBotRule, publishOrderForm, errorMessage, getGiftQr, uploadGiftQr, deleteGiftQr } from "../../lib/api";
import { Input, Label, Textarea, Spinner, Switch, Badge } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import SettingsCard from "./SettingsCard";

const NUMS = [0, 1, 2, 3];
const blankCategory = { title: "", description: "", items: "", names: 1, charms: 0, extras: "none", colour: false, colours: "", remarks: "" };

function move(list, i, by) {
  const j = i + by;
  if (j < 0 || j >= list.length) return list;
  const next = [...list];
  [next[i], next[j]] = [next[j], next[i]];
  return next;
}

// Owner (19 Dec 2026): the payment QR the bot sends when a customer accepts gift wrap (Rs 40)
function GiftQrCard() {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => getGiftQr().then((blob) => setUrl(URL.createObjectURL(blob))).catch(() => setUrl(""));
  useEffect(() => { load(); }, []);
  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      await uploadGiftQr(file);
      toast.success("QR code saved");
      load();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't save the QR code"));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    setBusy(true);
    try {
      await deleteGiftQr();
      setUrl("");
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't remove the QR code"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard title="Gift wrap payment QR" testId="bot-rule-gift-qr"
      description="Gift wrap is Rs 40. When a customer says yes, the bot sends this QR code and asks for the payment screenshot. The label then says: GIFT WRAP Rs 40 - check payment screenshot in chat.">
      <div className="flex flex-wrap items-center gap-4">
        {url ? <img src={url} alt="Gift wrap payment QR code" className="h-40 w-auto rounded-lg border border-line" /> :
          <p className="text-sm text-muted">No QR code yet. Without one, the bot says the team will share the payment details.</p>}
        <div className="flex flex-wrap gap-2">
          <label className="inline-flex cursor-pointer items-center rounded-lg border border-line bg-white px-3 py-2 text-sm font-medium">
            {url ? "Change QR code" : "Upload QR code"}
            <input type="file" accept="image/jpeg,image/png" className="sr-only" disabled={busy}
              onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          {url && <Button type="button" variant="ghost" disabled={busy} onClick={remove}>Remove</Button>}
        </div>
      </div>
    </SettingsCard>
  );
}

function RowTools({ i, count, onMove, onRemove, label }) {
  return (
    <div className="flex items-center gap-1">
      <Button type="button" size="icon" variant="ghost" aria-label={`Move ${label} up`} disabled={i === 0} onClick={() => onMove(i, -1)}>
        <ArrowUp size={16} />
      </Button>
      <Button type="button" size="icon" variant="ghost" aria-label={`Move ${label} down`} disabled={i === count - 1} onClick={() => onMove(i, 1)}>
        <ArrowDown size={16} />
      </Button>
      <Button type="button" size="icon" variant="ghost" aria-label={`Remove ${label}`} onClick={() => onRemove(i)}>
        <Trash size={16} />
      </Button>
    </div>
  );
}

function FormStatus({ form, onPublish, publishing }) {
  const numbers = form?.numbers || [];
  return (
    <SettingsCard
      title="WhatsApp order form"
      description="The form customers fill after sharing their Order ID. A change to the categories makes a new draft in Meta; customers get it only after you publish it."
      testId="order-form-card"
      footer={
        <Button type="button" onClick={onPublish} disabled={publishing || !numbers.some((n) => n.status === "DRAFT" && !n.errors.length)} data-testid="order-form-publish">
          {publishing ? <Spinner /> : <RocketLaunch size={16} />} Publish the draft
        </Button>
      }
    >
      {numbers.length === 0 ? (
        <p className="text-sm text-muted">The draft is made in Meta within a few minutes of the app starting. Reopen this page to see it.</p>
      ) : (
        <ul className="space-y-3">
          {numbers.map((n) => (
            <li key={n.number} className="rounded-lg border border-line p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{n.number}</span>
                <Badge variant={n.live ? "default" : "neutral"}>{n.live ? "Live" : "Not live yet"}</Badge>
                {n.status && <Badge variant="outline">{n.status === "DRAFT" ? "New draft waiting" : n.status.toLowerCase()}</Badge>}
                {n.preview && (
                  <a className="inline-flex items-center gap-1 text-forest underline-offset-4 hover:underline" href={n.preview} target="_blank" rel="noreferrer">
                    Preview <ArrowSquareOut size={14} />
                  </a>
                )}
              </div>
              {n.problem && <p className="mt-1 text-danger">Meta: {n.problem}</p>}
              {n.errors.length > 0 && (
                <ul className="mt-1 list-disc pl-5 text-danger">
                  {n.errors.map((e, k) => (
                    <li key={k}>{e}</li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </SettingsCard>
  );
}

export default function BotRuleTab() {
  const [data, setData] = useState(null);
  const [rule, setRule] = useState(null);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);

  useEffect(() => {
    getBotRule()
      .then((d) => {
        setData(d);
        setRule(d.rule);
      })
      .catch((err) => toast.error(errorMessage(err)));
  }, []);

  const changed = useMemo(() => data && rule && JSON.stringify(rule) !== JSON.stringify(data.rule), [data, rule]);
  if (!rule) {
    return (
      <div className="flex items-center gap-2 p-6 text-sm text-muted">
        <Spinner /> Loading the bot setting…
      </div>
    );
  }
  const set = (patch) => setRule((r) => ({ ...r, ...patch }));
  const setList = (key, i, patch) => setRule((r) => ({ ...r, [key]: r[key].map((x, k) => (k === i ? { ...x, ...patch } : x)) }));
  const extras = data?.extras || {};
  const follow = data?.follow || { instagram: "Instagram", facebook: "Facebook", both: "Instagram and Facebook", none: "No button" };

  const save = async () => {
    setSaving(true);
    try {
      const d = await saveBotRule(rule);
      setData(d);
      setRule(d.rule);
      toast.success("Bot setting saved. The bot uses it from now on.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };
  const publish = async () => {
    setPublishing(true);
    try {
      const d = await publishOrderForm();
      setData((old) => ({ ...old, form: d.form }));
      toast.success("Published. The bot sends the new form from now on.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setPublishing(false);
    }
  };

  const saveBar = (
    <>
      <Button type="button" variant="outline" disabled={!changed || saving} onClick={() => setRule(data.rule)}>
        <ArrowCounterClockwise size={16} /> Undo changes
      </Button>
      <Button type="button" onClick={save} disabled={!changed || saving} data-testid="bot-rule-save">
        {saving ? <Spinner /> : <FloppyDisk size={16} />} Save
      </Button>
    </>
  );

  return (
    <div className="space-y-5" data-testid="bot-rule-tab">
      <SettingsCard
        title="BOT Rule"
        description="Part of the Master Prompt. The bot follows this text in its replies. Add, change or remove any point."
        testId="bot-rule-text"
        footer={saveBar}
      >
        <div className="space-y-3">
          {rule.rule_text.map((t, i) => (
            <div key={i} className="flex items-start gap-2">
              <span className="mt-2 w-5 shrink-0 text-right text-sm text-muted">{i + 1}.</span>
              <Textarea rows={3} value={t} aria-label={`Rule point ${i + 1}`} onChange={(e) => set({ rule_text: rule.rule_text.map((x, k) => (k === i ? e.target.value : x)) })} />
              <RowTools i={i} count={rule.rule_text.length} label={`point ${i + 1}`} onMove={(a, b) => set({ rule_text: move(rule.rule_text, a, b) })} onRemove={(a) => set({ rule_text: rule.rule_text.filter((_, k) => k !== a) })} />
            </div>
          ))}
          <Button type="button" variant="outline" size="sm" onClick={() => set({ rule_text: [...rule.rule_text, ""] })}>
            <Plus size={14} /> Add a point
          </Button>
        </div>
      </SettingsCard>

      <SettingsCard
        title="Category list"
        description="What the order form offers and what each item takes. Names and charms are the included ones (0 to 3). The extras column decides the paid extra boxes. Colour in form: Yes shows a Colour box with every colour listed. Colours: one line per item, e.g. “MK Wallet: Black, Blue, Brown”; Label Studio prints the customer's colour when that item comes in it, otherwise “Check Colour”."
        testId="bot-rule-categories"
        footer={saveBar}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1200px] text-sm">
            <thead className="border-b border-line bg-cream/60 text-left text-xs text-muted">
              <tr>
                <th className="px-2 py-2">Category</th>
                <th className="px-2 py-2">Short note</th>
                <th className="px-2 py-2">Item names</th>
                <th className="px-2 py-2">Names</th>
                <th className="px-2 py-2">Charms</th>
                <th className="px-2 py-2" title="Only for an item with 1 name and no charm, such as a box of 10 pencils. 0 = not a box.">Pencils in a box</th>
                <th className="px-2 py-2">Extras</th>
                <th className="px-2 py-2">Colour in form</th>
                <th className="px-2 py-2">Colours per item</th>
                <th className="px-2 py-2">Remarks</th>
                <th className="px-2 py-2" />
              </tr>
            </thead>
            <tbody>
              {rule.categories.map((c, i) => (
                <tr key={i} className="border-b border-line align-top">
                  <td className="px-2 py-2"><Input value={c.title} maxLength={30} aria-label="Category" onChange={(e) => setList("categories", i, { title: e.target.value })} /></td>
                  <td className="px-2 py-2"><Input value={c.description} maxLength={20} aria-label="Short note" onChange={(e) => setList("categories", i, { description: e.target.value })} /></td>
                  <td className="px-2 py-2"><Textarea rows={2} value={c.items} aria-label="Item names" onChange={(e) => setList("categories", i, { items: e.target.value })} /></td>
                  <td className="px-2 py-2">
                    <select className="h-10 rounded-lg border border-line bg-white px-2" value={c.names} aria-label="Names" onChange={(e) => setList("categories", i, { names: Number(e.target.value) })}>
                      {NUMS.map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </td>
                  <td className="px-2 py-2">
                    <select className="h-10 rounded-lg border border-line bg-white px-2" value={c.charms} aria-label="Charms" onChange={(e) => setList("categories", i, { charms: Number(e.target.value) })}>
                      {NUMS.map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </td>
                  <td className="px-2 py-2">
                    {c.names === 1 && !c.charms ? (
                      <Input type="number" min={0} max={100} className="w-20" value={c.pieces || 0} aria-label="Pencils in a box" onChange={(e) => setList("categories", i, { pieces: Number(e.target.value) })} />
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className="px-2 py-2">
                    <select className="h-10 max-w-[13rem] rounded-lg border border-line bg-white px-2" value={c.extras} aria-label="Extras" onChange={(e) => setList("categories", i, { extras: e.target.value })}>
                      {Object.entries(extras).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                  </td>
                  <td className="px-2 py-2">
                    <select className="h-10 rounded-lg border border-line bg-white px-2" value={c.colour ? "yes" : "no"} aria-label="Colour in form" onChange={(e) => setList("categories", i, { colour: e.target.value === "yes" })}>
                      <option value="yes">Yes</option>
                      <option value="no">No</option>
                    </select>
                  </td>
                  <td className="px-2 py-2"><Textarea rows={3} className="min-w-[16rem]" value={c.colours || ""} aria-label="Colours per item" placeholder="MK Wallet: Black, Blue, Brown" onChange={(e) => setList("categories", i, { colours: e.target.value })} /></td>
                  <td className="px-2 py-2"><Textarea rows={2} value={c.remarks} aria-label="Remarks" onChange={(e) => setList("categories", i, { remarks: e.target.value })} /></td>
                  <td className="px-2 py-2">
                    <RowTools i={i} count={rule.categories.length} label={c.title || "category"} onMove={(a, b) => set({ categories: move(rule.categories, a, b) })} onRemove={(a) => set({ categories: rule.categories.filter((_, k) => k !== a) })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Button type="button" variant="outline" size="sm" className="mt-3" disabled={rule.categories.length >= 19} onClick={() => set({ categories: [...rule.categories, { ...blankCategory }] })}>
          <Plus size={14} /> Add a category
        </Button>
      </SettingsCard>

      <SettingsCard
        title="Start menu"
        description="Every new chat starts with this (when the order form is live). {platform} becomes Meesho or Flipkart. New customers see 'Share Order ID'; customers who ordered before see 'Previous order' and 'New order' instead. Share Order ID, Previous order and New order open the form; Other queries opens the query list below."
        testId="bot-rule-menu"
        footer={saveBar}
      >
        <div className="space-y-4">
          <label className="flex items-center gap-3 text-sm">
            <Switch checked={rule.menu_on} onCheckedChange={(v) => set({ menu_on: v })} aria-label="Send the start menu" /> Send the start menu
          </label>
          <div className="space-y-1.5">
            <Label>Message for new customers</Label>
            <Textarea rows={3} value={rule.menu_text} onChange={(e) => set({ menu_text: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>Message for customers who ordered before</Label>
            <Textarea rows={2} value={rule.returning_text} onChange={(e) => set({ returning_text: e.target.value })} />
          </div>
          <div className="max-w-xs space-y-1.5">
            <Label>Menu button</Label>
            <Input value={rule.menu_button} maxLength={20} onChange={(e) => set({ menu_button: e.target.value })} />
          </div>
          <div className="space-y-3">
            {rule.menu.map((m, i) => (
              <div key={i} className="grid gap-2 rounded-lg border border-line p-3 md:grid-cols-[14rem_1fr_auto]">
                <Input value={m.title} maxLength={24} aria-label="Option" onChange={(e) => setList("menu", i, { title: e.target.value })} />
                <Textarea rows={2} value={m.reply} aria-label="Bot's reply" placeholder="The bot's reply" onChange={(e) => setList("menu", i, { reply: e.target.value })} />
                <RowTools i={i} count={rule.menu.length} label={m.title || "option"} onMove={(a, b) => set({ menu: move(rule.menu, a, b) })} onRemove={(a) => set({ menu: rule.menu.filter((_, k) => k !== a) })} />
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" disabled={rule.menu.length >= 10} onClick={() => set({ menu: [...rule.menu, { id: "", title: "", reply: "" }] })}>
              <Plus size={14} /> Add an option
            </Button>
          </div>
        </div>
      </SettingsCard>

      <SettingsCard title="Order form messages" description="What the bot says with the form and after the details are saved." testId="bot-rule-form-text" footer={saveBar}>
        <div className="space-y-4">
          <label className="flex items-center gap-3 text-sm">
            <Switch checked={rule.form_on} onCheckedChange={(v) => set({ form_on: v })} aria-label="Send the order form" /> Send the order form after the Order ID
          </label>
          <div className="space-y-1.5">
            <Label>Message with the form</Label>
            <Textarea rows={2} value={rule.form_text} onChange={(e) => set({ form_text: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>After the details are saved</Label>
            <Textarea rows={2} value={rule.saved_text} onChange={(e) => set({ saved_text: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>With the form after typed details are saved (to check or change)</Label>
            <Textarea rows={2} value={rule.form_saved_text || ""} onChange={(e) => set({ form_saved_text: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>Order ID question (no screenshot request)</Label>
            <Textarea rows={2} value={rule.ask_order_id || ""} onChange={(e) => set({ ask_order_id: e.target.value })} />
          </div>
        </div>
      </SettingsCard>

      <SettingsCard title="Follow buttons" description="Once an order's details are saved, the bot sends the Follow buttons (once per customer), one message for each page, as chosen below." testId="bot-rule-follow" footer={saveBar}>
        <div className="space-y-4">
          <label className="flex items-center gap-3 text-sm">
            <Switch checked={rule.follow_on !== false} onCheckedChange={(v) => set({ follow_on: v })} aria-label="Send the follow buttons" /> Send the follow buttons after an order is saved
          </label>
          <div className="space-y-1.5">
            <Label>Message with the buttons</Label>
            <Textarea rows={2} value={rule.follow_text || ""} onChange={(e) => set({ follow_text: e.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {[["follow_meesho", "Meesho numbers show"], ["follow_flipkart", "Flipkart numbers show"]].map(([key, label]) => (
              <div key={key} className="space-y-1.5">
                <Label>{label}</Label>
                <select className="h-10 w-full rounded-lg border border-line bg-white px-2" value={rule[key] || "both"} aria-label={label} onChange={(e) => set({ [key]: e.target.value })}>
                  {Object.entries(follow).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </div>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label>Instagram link</Label>
            <Input value={rule.instagram_url || ""} placeholder="https://www.instagram.com/celedhub/" onChange={(e) => set({ instagram_url: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>Facebook link</Label>
            <Input value={rule.facebook_url || ""} placeholder="https://www.facebook.com/celedhub" onChange={(e) => set({ facebook_url: e.target.value })} />
          </div>
        </div>
      </SettingsCard>

      <GiftQrCard />

      <SettingsCard
        title="Other queries"
        description="The kinds of query a customer picks after 'Other queries'. Used only while the Query form isn't live: they then type it, and it goes to the team (Team Inquiry Chat)."
        testId="bot-rule-queries"
        footer={saveBar}
      >
        <div className="space-y-3">
          {(rule.queries || []).map((q, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input value={q.title} maxLength={24} aria-label="Query kind" onChange={(e) => setList("queries", i, { title: e.target.value })} />
              <RowTools i={i} count={rule.queries.length} label={q.title || "query"} onMove={(a, b) => set({ queries: move(rule.queries, a, b) })} onRemove={(a) => set({ queries: rule.queries.filter((_, k) => k !== a) })} />
            </div>
          ))}
          <Button type="button" variant="outline" size="sm" disabled={(rule.queries || []).length >= 10} onClick={() => set({ queries: [...(rule.queries || []), { id: "", title: "" }] })}>
            <Plus size={14} /> Add a query kind
          </Button>
          <div className="space-y-1.5">
            <Label>After a kind is picked</Label>
            <Textarea rows={2} value={rule.query_ask || ""} onChange={(e) => set({ query_ask: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>After the query is typed</Label>
            <Textarea rows={2} value={rule.query_done || ""} onChange={(e) => set({ query_done: e.target.value })} />
          </div>
        </div>
      </SettingsCard>

      <SettingsCard
        title="Extra instructions for the bot"
        description="Anything else the bot should know or do, in your own words. The Master Prompt rules still come first."
        testId="bot-rule-instructions"
        footer={saveBar}
      >
        <Textarea rows={6} value={rule.instructions} placeholder="Write instructions for the bot here" onChange={(e) => set({ instructions: e.target.value })} />
      </SettingsCard>

      <FormStatus form={data?.form} onPublish={publish} publishing={publishing} />
    </div>
  );
}
