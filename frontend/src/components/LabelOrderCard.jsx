import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowCounterClockwise, FloppyDisk } from "@phosphor-icons/react";
import { saveSettings, errorMessage } from "../lib/api";
import { useSession } from "../lib/session";
import { Card, CardContent, CardHeader, CardTitle, CardDescription, Label, Switch, Spinner } from "./ui/primitives";
import { SimpleSelect } from "./ui/overlays";
import { Button } from "./ui/button";

const GROUP_NAMES = { az: "A-Z names", numeric: "Numbers", misc: "Misc / photos / logos", blank: "Blank labels" };
const SIZES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
const sizeName = (n) => (n === 1 ? "Single order" : `Combo ${n}`);
const DEFAULT = {
  enabled: true,
  couriers: ["Xpressbees", "Valmo", "Shadowfax", "Delhivery", "Ekart"],
  groups: ["az", "numeric", "misc", "blank"],
  sizes: { az: SIZES, numeric: SIZES, misc: SIZES },
};

const PLACES = ["1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th"];

// One dropdown per place: picking something already in the list swaps the two places.
function OrderList({ items, label, onChange, testId }) {
  const pick = (i, value) => {
    const out = [...items];
    const j = out.indexOf(value);
    [out[i], out[j]] = [out[j], out[i]];
    onChange(out);
  };
  return (
    <ol className="grid gap-1.5" data-testid={testId}>
      {items.map((it, i) => (
        <li key={i} className="flex items-center gap-2">
          <span className="w-9 shrink-0 text-xs text-muted">{PLACES[i]}</span>
          <SimpleSelect value={it} onValueChange={(v) => pick(i, v)} options={items.map((x) => ({ value: x, label: label(x) }))} testId={`${testId}-${i}`} />
        </li>
      ))}
    </ol>
  );
}

// The order labels come out in after stamping: courier first, then names A-Z / numbers / misc / blank, then set size.
export default function LabelOrderCard() {
  const { settings, setSettings } = useSession();
  const saved = { ...DEFAULT, ...(settings?.label_order || {}) };
  const [form, setForm] = useState(saved);
  const [saving, setSaving] = useState(false);
  useEffect(() => setForm({ ...DEFAULT, ...(settings?.label_order || {}) }), [settings?.label_order]);

  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const setSizes = (g, first) => setForm({ ...form, sizes: { ...form.sizes, [g]: [Number(first), ...SIZES.filter((n) => n !== Number(first))] } });

  const save = async () => {
    setSaving(true);
    try {
      setSettings(await saveSettings("label-order", form));
      toast.success("Label order saved");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card data-testid="label-order-card">
      <CardHeader className="flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>Label download order</CardTitle>
          <CardDescription>Stamped labels come out in this order: courier, then name group, then single orders and combos. Default: Xpressbees, Valmo, Shadowfax, Delhivery, Ekart; A-Z, Numbers, Misc / photos, Blank; single orders first.</CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <Switch checked={!!form.enabled} onCheckedChange={(v) => setForm({ ...form, enabled: v })} data-testid="label-order-switch" />
          <span className="text-sm text-muted">{form.enabled ? "On" : "Off"}</span>
        </div>
      </CardHeader>
      <CardContent className="grid gap-5 md:grid-cols-3">
        <div className="space-y-1.5">
          <Label>1. Courier partner</Label>
          <OrderList items={form.couriers} label={(c) => c} onChange={(couriers) => setForm({ ...form, couriers })} testId="label-order-couriers" />
        </div>
        <div className="space-y-1.5">
          <Label>2. Name group</Label>
          <OrderList items={form.groups} label={(g) => GROUP_NAMES[g]} onChange={(groups) => setForm({ ...form, groups })} testId="label-order-groups" />
        </div>
        <div className="space-y-3">
          <Label>3. Inside each group, start with</Label>
          {["az", "numeric", "misc"].map((g) => (
            <div key={g} className="space-y-1">
              <span className="text-xs text-muted">{GROUP_NAMES[g]}</span>
              <SimpleSelect
                value={String((form.sizes?.[g] || SIZES)[0])}
                onValueChange={(v) => setSizes(g, v)}
                options={SIZES.map((n) => ({ value: String(n), label: `${sizeName(n)}, then the rest` }))}
                testId={`label-order-size-${g}`}
              />
            </div>
          ))}
          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <Button type="button" variant="outline" onClick={() => setForm(DEFAULT)} disabled={JSON.stringify(form) === JSON.stringify(DEFAULT)} data-testid="label-order-reset">
              <ArrowCounterClockwise size={16} /> Reset to default
            </Button>
            <Button type="button" onClick={save} disabled={saving || !dirty} data-testid="label-order-save">
              {saving ? <Spinner /> : <FloppyDisk size={16} />} Save order
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
