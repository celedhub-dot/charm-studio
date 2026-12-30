import { Plus } from "@phosphor-icons/react";
import { Card, CardContent, CardHeader, CardTitle, Input, Label, Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";

/** The card for typing in one order by hand. */
export default function NewOrder({ form, setForm, saving, onSubmit }) {
  const field = (key, label, props = {}) => (
    <div className="space-y-1.5">
      <Label htmlFor={`order-${key}`}>{label}</Label>
      <Input
        id={`order-${key}`}
        data-testid={`order-form-${key}`}
        value={form[key]}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        {...props}
      />
    </div>
  );

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>New order</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="grid gap-4 md:grid-cols-2 lg:grid-cols-4" data-testid="order-form">
          {field("order_id", "Order ID", { placeholder: "e.g. 123456789012_1", className: "font-mono" })}
          {field("product_name", "Name on product", { placeholder: "e.g. Aarav" })}
          {field("colour", "Colour", { placeholder: "e.g. Black" })}
          {field("charm", "Charm", { placeholder: "e.g. Heart, or 5" })}
          {field("quantity", "Quantity", { placeholder: "e.g. 1", inputMode: "numeric" })}
          {field("notes", "Notes", { placeholder: "Optional" })}
          {field("buyer_name", "Customer name", { placeholder: "Optional, for searching" })}
          <div className="md:col-span-2 lg:col-span-4">
            <Button type="submit" disabled={saving} data-testid="order-form-submit-btn">
              {saving ? <Spinner /> : <Plus size={16} />} Save order
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
