import { Input, Label } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { DateModeButtons } from "./dates";

/** The filters above the table: date, phone number and Order ID. */
export default function OrderFilters({ filters, setFilter, range, filtered, onClear }) {
  return (
    <div className="grid gap-3 border-b border-line px-5 pb-4" data-testid="orders-filters">
      <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
        <div className="space-y-1.5">
          <Label>Date</Label>
          <DateModeButtons value={filters.date} onChange={setFilter("date")} testPrefix="filter-date" />
        </div>
        {filters.date === "custom" && (
          <div className="flex items-end gap-2">
            <div className="space-y-1.5">
              <Label htmlFor="filter-from">From</Label>
              <Input id="filter-from" type="date" className="h-9" data-testid="filter-from-input" value={filters.from} onChange={setFilter("from")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="filter-to">To (optional)</Label>
              <Input id="filter-to" type="date" className="h-9" data-testid="filter-to-input" value={filters.to} onChange={setFilter("to")} />
            </div>
          </div>
        )}
        <div className="space-y-1.5">
          <Label htmlFor="filter-phone">Phone</Label>
          <Input id="filter-phone" className="h-9 w-44" inputMode="numeric" placeholder="e.g. 98765 43210" data-testid="filter-phone-input" value={filters.phone} onChange={setFilter("phone")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="filter-order">Order ID</Label>
          <Input id="filter-order" className="h-9 w-48" placeholder="e.g. 123456789012_1" data-testid="filter-order-input" value={filters.orderId} onChange={setFilter("orderId")} />
        </div>
        {filtered && (
          <Button
            variant="ghost"
            size="sm"
            onClick={onClear}
            data-testid="filters-clear-btn"
          >
            Clear filters
          </Button>
        )}
      </div>
      {range?.error && <p className="text-xs text-muted">{range.error} to filter by date.</p>}
    </div>
  );
}
