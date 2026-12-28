import { useSearchParams } from "react-router";
import { AddressBook, Tag } from "@phosphor-icons/react";
import CustomerDatabase from "./CustomerDatabase";
import LabelDatabase from "./LabelDatabase";
import { cn } from "../lib/utils";

const TABS = [["customers", "Customer database", AddressBook], ["labels", "Label database", Tag]];

export default function Database() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "labels" ? "labels" : "customers";
  return (
    <div>
      <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-muted">Database</p>
      <div className="mb-6 inline-flex gap-1 rounded-xl bg-sand p-1" role="tablist">
        {TABS.map(([id, name, Icon]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setParams(id === "labels" ? { tab: id } : {}, { replace: true })}
            className={cn("inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium", tab === id ? "bg-white text-forest shadow-card" : "text-muted hover:text-ink")}
            data-testid={`database-${id}`}>
            <Icon size={16} /> {name}
          </button>
        ))}
      </div>
      {tab === "labels" ? <LabelDatabase /> : <CustomerDatabase />}
    </div>
  );
}
