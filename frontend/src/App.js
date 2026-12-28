import { lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router";
import { Toaster } from "sonner";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import AccountSetup from "./pages/AccountSetup";
import ResetPassword from "./pages/ResetPassword";
import CodeStep from "./components/CodeStep";
import PhoneSetup from "./components/PhoneSetup";
import AuthShell from "./components/AuthShell";
import { Spinner } from "./components/ui/primitives";
import { Button } from "./components/ui/button";
import { getMe, getSettings } from "./lib/api";
import { getToken, clearToken, signalLogout, LOGOUT_EVENT } from "./lib/auth";
import { SessionContext } from "./lib/session";
import { withWakeUp } from "./lib/wake";
import { pageLoader } from "./lib/pages";

// Each page is its own small file, fetched when needed; the rest are fetched quietly once the first page is up.
const loaders = {
  Dashboard: pageLoader(() => import("./pages/Dashboard")),
  Chats: pageLoader(() => import("./pages/Chats")),
  Orders: pageLoader(() => import("./pages/Orders")),
  LabelStudio: pageLoader(() => import("./pages/LabelStudio")),
  StaffInquiries: pageLoader(() => import("./pages/StaffInquiries")),
  CustomerData: pageLoader(() => import("./pages/CustomerData")),
  Database: pageLoader(() => import("./pages/Database")),
  ScanChat: pageLoader(() => import("./pages/ScanChat")),
  Products: pageLoader(() => import("./pages/Products")),
  DirectPrice: pageLoader(() => import("./pages/DirectPrice")),
  WhatsAppExtract: pageLoader(() => import("./pages/WhatsAppExtract")),
  WhatsAppBot: pageLoader(() => import("./pages/WhatsAppBot")),
  Settings: pageLoader(() => import("./pages/Settings")),
};
const Dashboard = lazy(loaders.Dashboard);
const Chats = lazy(loaders.Chats);
const Orders = lazy(loaders.Orders);
const LabelStudio = lazy(loaders.LabelStudio);
const StaffInquiries = lazy(loaders.StaffInquiries);
const CustomerData = lazy(loaders.CustomerData);
const Database = lazy(loaders.Database);
const ScanChat = lazy(loaders.ScanChat);
const Products = lazy(loaders.Products);
const DirectPrice = lazy(loaders.DirectPrice);
const WhatsAppExtract = lazy(loaders.WhatsAppExtract);
const WhatsAppBot = lazy(loaders.WhatsAppBot);
const Settings = lazy(loaders.Settings);

// state: "checking" (verifying a saved token) | "unreachable" (no answer; the login is kept) | "out" | "code" (password right, phone code next) | "enroll" (connect a phone first) | "setup" | "password" | "in"
function useAuth() {
  const [state, setState] = useState(() => (getToken() ? "checking" : "out"));
  const [me, setMe] = useState(null);
  const [notice, setNotice] = useState("");
  const [waking, setWaking] = useState(false);
  const [codeFor, setCodeFor] = useState(null); // { ticket, email } while the phone code is asked

  const loadMe = useCallback(async () => {
    try {
      const data = await withWakeUp(getMe, setWaking);
      setMe(data);
      setState(data.scope === "full" ? "in" : data.scope);
    } catch (err) {
      // 401 is handled by the axios interceptor (fires LOGOUT_EVENT).
      if (err?.response?.status === 503) setNotice(err.response.data?.detail || "Login is not set up on the server.");
      // No answer: keep the saved login. A page that is already open stays open.
      if (!err?.response) return setState((prev) => (prev === "in" ? prev : "unreachable"));
      setState("out");
    }
  }, []);

  useEffect(() => {
    if (state === "checking") loadMe();
  }, [state, loadMe]);

  const manualLogout = useRef(false); // "Log out" clicked: no "session ended" notice

  useEffect(() => {
    const onLogout = () => {
      const manual = manualLogout.current;
      manualLogout.current = false;
      setState((prev) => {
        if (prev === "in" && !manual) setNotice("Your session ended. Please log in again.");
        return "out";
      });
      setMe(null);
    };
    window.addEventListener(LOGOUT_EVENT, onLogout);
    return () => window.removeEventListener(LOGOUT_EVENT, onLogout);
  }, []);

  const loggedIn = useCallback((res) => {
    setNotice("");
    if (res?.step === "code") {
      clearToken();
      setCodeFor({ ticket: res.ticket, email: res.email });
      return setState("code");
    }
    setCodeFor(null);
    setState("checking");
  }, []);

  const backToLogin = useCallback((why) => {
    setCodeFor(null);
    setNotice(why || "");
    setState("out");
  }, []);

  const logout = useCallback(() => {
    setNotice("");
    manualLogout.current = true;
    signalLogout();
  }, []);

  return { state, me, notice, waking, codeFor, loadMe, loggedIn, backToLogin, logout };
}

function AppRoutes() {
  const location = useLocation();
  const { state, me, notice, waking, codeFor, loadMe, loggedIn, backToLogin, logout } = useAuth();
  const [settings, setSettings] = useState(null);

  useEffect(() => {
    if (state === "in") getSettings().then(setSettings).catch(() => {});
    else setSettings(null);
    if (state !== "in") return undefined;
    const later = setTimeout(() => Object.values(loaders).forEach((load) => load(true)), 4000);
    return () => clearTimeout(later);
  }, [state]);

  const session = useMemo(() => ({ me, settings, refreshMe: loadMe, setSettings, logout }), [me, settings, loadMe, logout]);

  // The reset link from the email works whether or not you're logged in.
  if (location.pathname === "/reset-password") return <ResetPassword />;

  if (state === "checking") {
    return (
      <div className="grid min-h-screen place-items-center bg-cream px-6 text-forest">
        <div className="flex flex-col items-center gap-3 text-center" role="status">
          <Spinner className="h-6 w-6" />
          {waking && <p className="text-sm text-muted" data-testid="waking-message">Waking up the server… this can take up to a minute.</p>}
        </div>
      </div>
    );
  }
  if (state === "unreachable") {
    return (
      <div className="grid min-h-screen place-items-center bg-cream px-6">
        <div className="flex flex-col items-center gap-4 text-center" data-testid="unreachable">
          <p className="text-sm text-muted">Can't reach the server. Check your internet connection and try again.</p>
          <Button onClick={() => loggedIn()} data-testid="retry-server-btn">Try again</Button>
        </div>
      </div>
    );
  }
  if (state === "out") return <Login onLoggedIn={loggedIn} notice={notice} />;
  if (state === "code") return <CodeStep {...codeFor} onDone={loggedIn} onBack={backToLogin} />;
  if (state === "enroll") {
    return (
      <AuthShell subtitle="Connect your phone to finish logging in" footer={<button type="button" onClick={logout} className="hover:text-ink">Log out</button>}>
        <PhoneSetup email={me?.email} onDone={() => loggedIn()} />
      </AuthShell>
    );
  }
  if (state === "setup" || state === "password") return <AccountSetup mode={state} me={me} onDone={loggedIn} onLogout={logout} />;

  return (
    <SessionContext.Provider value={session}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="chats" element={<Chats key="chats" />} />
          <Route path="important" element={<Chats key="important" section="important" />} />
          <Route path="order-booking" element={<Chats key="booking" section="booking" />} />
          <Route path="scan" element={<ScanChat />} />
          <Route path="staff-inquiries" element={<StaffInquiries />} />
          <Route path="customer-data" element={<CustomerData />} />
          <Route path="database" element={<Database />} />
          <Route path="customer-database" element={<Navigate to="/database" replace />} />
          <Route path="orders" element={<Orders />} />
          <Route path="extract" element={<WhatsAppExtract />} />
          <Route path="labels" element={<LabelStudio />} />
          <Route path="products" element={<Products />} />
          <Route path="direct-price" element={<DirectPrice />} />
          <Route path="bot" element={<WhatsAppBot />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </SessionContext.Provider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
      <Toaster
        position="top-right"
        toastOptions={{
          style: { fontFamily: "'IBM Plex Sans', sans-serif", borderRadius: 12, border: "1px solid #E3DED3" },
        }}
      />
    </BrowserRouter>
  );
}
