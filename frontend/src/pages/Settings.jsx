import { useSearchParams } from "react-router";
import { UserCircle, WhatsappLogo, Storefront, Tag, ShieldCheck, FileText, AddressBook, Package, Robot } from "@phosphor-icons/react";
import { PageHeader } from "../components/common";
import { useSession } from "../lib/session";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "../components/ui/overlays";
import AccountTab from "./settings/AccountTab";
import WhatsAppNumbersTab from "./settings/WhatsAppNumbersTab";
import TemplatesTab from "./settings/TemplatesTab";
import ShopBotTab from "./settings/ShopBotTab";
import BotRuleTab from "./settings/BotRuleTab";
import LabelsTab from "./settings/LabelsTab";
import SecurityTab from "./settings/SecurityTab";
import EmployeeTab from "./settings/EmployeeTab";
import SavedContactsTab from "./settings/SavedContactsTab";
import CatalogueTab from "./settings/CatalogueTab";
import SettingsLock from "../components/SettingsLock";

const TABS = [
  { id: "employee", label: "Employee access", icon: UserCircle, Component: EmployeeTab },
  { id: "account", label: "Account", icon: UserCircle, Component: AccountTab },
  { id: "whatsapp", label: "WhatsApp numbers", icon: WhatsappLogo, Component: WhatsAppNumbersTab },
  { id: "saved", label: "Saved contacts", icon: AddressBook, Component: SavedContactsTab },
  { id: "catalogue", label: "Catalogue", icon: Package, Component: CatalogueTab },
  { id: "templates", label: "Templates", icon: FileText, Component: TemplatesTab },
  { id: "shop", label: "Charm, Colour & Bot", icon: Storefront, Component: ShopBotTab },
  { id: "botrule", label: "Bot setting", icon: Robot, Component: BotRuleTab },
  { id: "labels", label: "Label defaults", icon: Tag, Component: LabelsTab },
  { id: "security", label: "Security", icon: ShieldCheck, Component: SecurityTab },
];

// These ask a fresh code from the phone (the server checks it too)
const LOCKED = new Set(["employee", "account", "whatsapp", "saved", "catalogue", "botrule", "security"]);

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const { me } = useSession();
  // "Account" (own password and phone) is always there; the owner switches the others on or off per login
  const tabs = TABS.filter((t) => t.id === "account" || (!me?.hidden?.includes(`set-${t.id}`)
    && (t.id !== "botrule" || me?.role !== "employee" || me.permissions.includes("bot_rule"))));
  const tab = tabs.some((t) => t.id === params.get("tab")) ? params.get("tab") : tabs.some((t) => t.id === "account") ? "account" : tabs[0]?.id || "account";

  return (
    <div>
      <PageHeader title="Settings" subtitle="Your account, WhatsApp numbers, message templates, bot wording and app preferences." />
      <Tabs
        value={tab}
        onValueChange={(v) => setParams({ tab: v }, { replace: true })}
        orientation="vertical"
        className="flex flex-col gap-4 md:flex-row md:items-start"
      >
        {/* the settings options, one under the other (top to bottom) */}
        <TabsList className="h-auto w-full flex-col items-stretch md:sticky md:top-4 md:w-56 md:shrink-0" data-testid="settings-list">
          {tabs.map(({ id, label, icon: Icon }) => (
            <TabsTrigger key={id} value={id} data-testid={`settings-tab-${id}`} className="justify-start">
              <Icon size={16} /> {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <div className="min-w-0 flex-1">
          {tabs.map(({ id, Component }) => (
            <TabsContent key={id} value={id} className="page-enter mt-0">
              {LOCKED.has(id) ? <SettingsLock><Component /></SettingsLock> : <Component />}
            </TabsContent>
          ))}
        </div>
      </Tabs>
    </div>
  );
}
