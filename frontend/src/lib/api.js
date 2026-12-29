import axios from "axios";
import { getToken, setToken, signalLogout, getDevice, setDevice, getUnlock, setUnlock } from "./auth";

export const BASE = (process.env.REACT_APP_BACKEND_URL || "").replace(/\/+$/, "");

export const api = axios.create({ baseURL: `${BASE}/api` });

export const getStaffInquiries = (status, offset, filters = {}) =>
  api.get("/inbox/staff-inquiries", { params: { status, offset, ...filters } }).then((res) => res.data);
export const clearTeamInquiries = (chats) =>
  api.post("/inbox/staff-inquiries/clear", { chats }).then((res) => res.data);
export const getGiftQr = () => api.get("/settings/gift-qr", { responseType: "blob" }).then((res) => res.data);
export const uploadGiftQr = (file) => {
  const form = new FormData();
  form.append("file", file);
  return api.post("/settings/gift-qr", form).then((res) => res.data);
};
export const deleteGiftQr = () => api.delete("/settings/gift-qr").then((res) => res.data);
export const updateStaffInquiry = (label, phone, status) =>
  api.patch(`/inbox/staff-inquiries/${encodeURIComponent(label)}/${encodeURIComponent(phone)}`, { status });

// How long to wait for an answer before saying so. Files, PDFs, exports and AI reading really take long.
const LONG_WORK = /\/(pdf|extract|screenshots|bot-learning)\b|export|import|sheet\.pdf|publish|read-orders|reread|returns/;
const timeLimit = (config) =>
  config.responseType === "blob" || config.data instanceof FormData || LONG_WORK.test(config.url || "") ? 5 * 60 * 1000 : 60 * 1000;

// Never sent twice: a message or order gets a key. When no answer came (internet gone, time limit) and the same thing is
// sent again, it goes with the same key, and the server then answers without doing it a second time.
const ONCE = /^\/(inbox\/send|inbox\/send-media|inbox\/send-template|orders|orders\/bulk|team\/[^/]+\/[^/]+\/(post|file))$/;
const unanswered = new Map(); // what was sent -> its key
const contentOf = (config) => {
  const { data } = config;
  const fields = data instanceof FormData
    ? [...data.entries()].map(([k, v]) => [k, v instanceof File ? [v.name, v.size, v.lastModified] : v])
    : data;
  return `${config.url} ${JSON.stringify(fields)}`;
};
const newKey = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`;

// Attach the login token to every request.
api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  const unlock = getUnlock();
  if (unlock) config.headers["X-Unlock"] = unlock.token;
  if (!config.timeout) config.timeout = timeLimit(config);
  if (config.method === "post" && ONCE.test(config.url || "")) {
    config.once = contentOf(config);
    if (!unanswered.has(config.once)) unanswered.set(config.once, newKey());
    config.headers["Idempotency-Key"] = unanswered.get(config.once);
  }
  return config;
});

// An expired or invalid token sends the user back to the login screen.
api.interceptors.response.use(
  (res) => {
    unanswered.delete(res.config.once);
    return res;
  },
  (err) => {
    if (err?.response) unanswered.delete(err.config?.once); // the server said no: the next try is a new one
    const url = err?.config?.url || "";
    const isPublicAuth = ["/auth/login", "/auth/code", "/auth/forgot", "/auth/reset", "/auth/config"].some((p) => url.includes(p));
    if (err?.response?.status === 401 && !isPublicAuth) signalLogout();
    if (err?.response?.status === 423) setUnlock(null); // the 15 minutes are over: the settings ask the code again
    return Promise.reject(err);
  }
);

export function errorMessage(err, fallback = "Something went wrong") {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(", ");
  if (err?.code === "ECONNABORTED" || err?.code === "ETIMEDOUT") return "The server is taking too long. Check your internet, then try again.";
  if (err?.code === "ERR_NETWORK") return "The server stopped answering. It may be restarting. Wait a minute, then try again.";
  return err?.message || fallback;
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function filenameFromDisposition(header, fallback) {
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header || ""); // names with non-English letters
  if (utf8) {
    try {
      return decodeURIComponent(utf8[1]);
    } catch {
      /* fall back to the plain name */
    }
  }
  const m = /filename="?([^";]+)"?/i.exec(header || "");
  return m ? m[1] : fallback;
}

// Auth (every call that returns a new token stores it)
const keepToken = (r) => {
  if (r.data?.token) setToken(r.data.token);
  if (r.data?.unlock) setUnlock(r.data.unlock, r.data.unlock_seconds);
  return r.data;
};
export const getAuthConfig = () => api.get("/auth/config").then((r) => r.data);
export const login = (email, password) => api.post("/auth/login", { email, password, device: getDevice(email) }).then(keepToken);
const keepDevice = (email) => (data) => {
  if (data.device && email) setDevice(email, data.device);
  return data;
};
export const loginCode = (ticket, code, trust, email) => api.post("/auth/code", { ticket, code, trust }).then(keepToken).then(keepDevice(email));
export const startTwoStep = (password) => api.post("/two-step/start", { password }).then((r) => r.data);
export const confirmTwoStep = (code, trust, email) => api.post("/two-step/confirm", { code, trust }).then(keepToken).then(keepDevice(email));
export const unlockSettings = (code) => api.post("/two-step/unlock", { code }).then(keepToken);
export const newBackupCodes = () => api.post("/two-step/backup-codes").then((r) => r.data.backup_codes);
export const getMe = () => api.get("/auth/me").then((r) => r.data);
export const forgotPassword = (email) => api.post("/auth/forgot", { email }).then((r) => r.data);
export const resetPassword = (token, password) => api.post("/auth/reset", { token, password }).then((r) => r.data);

// Account
export const setupAccount = (data) => api.post("/account/setup", data).then(keepToken);
export const changePassword = (currentPassword, newPassword) =>
  api.post("/account/password", { current_password: currentPassword, new_password: newPassword }).then(keepToken);
export const getAccount = () => api.get("/account").then((r) => r.data);
export const updateProfile = (data) => api.put("/account/profile", data).then((r) => r.data);
export const updateSessionLength = (days) => api.put("/account/session", { session_days: days }).then((r) => r.data);
export const logoutOtherDevices = () => api.post("/account/logout-others").then(keepToken);
export const getLoginHistory = () => api.get("/account/logins").then((r) => r.data);

// Settings
export const getSettings = () => api.get("/settings").then((r) => r.data);
export const saveSettings = (section, data) => api.put(`/settings/${section}`, data).then((r) => r.data);
export const getBotRule = () => api.get("/settings/bot-rule").then((r) => r.data);
export const saveBotRule = (rule) => api.put("/settings/bot-rule", { rule }).then((r) => r.data);
export const publishOrderForm = () => api.post("/settings/order-form/publish").then((r) => r.data);
export const getSystemStatus = () => api.get("/system/status").then((r) => r.data);

// Orders
// filters: a search string, or { q, phone, order_id, start, end } (start/end are Date objects); empty values are skipped
const orderParams = (f = {}) => {
  const p = typeof f === "string" ? { q: f } : { ...f };
  if (p.start instanceof Date) p.start = p.start.toISOString();
  if (p.end instanceof Date) p.end = p.end.toISOString();
  if ((p.start || p.end) && p.tz === undefined) p.tz = -new Date().getTimezoneOffset(); // so order dates line up with this day
  return Object.fromEntries(Object.entries(p).filter(([, v]) => v !== undefined && v !== null && String(v).trim() !== ""));
};
export const exportOrdersCsv = async (filters) => {
  const res = await api.get("/orders/export.csv", { params: orderParams(filters), responseType: "blob" });
  downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "charm_orders.csv"));
};
// One page of orders and how many match in all: getOrders({ q, limit, offset }) -> { list, total }
export const getOrders = (filters) =>
  api.get("/orders", { params: orderParams(filters) }).then((r) => ({ list: r.data, total: Number(r.headers["x-total"] ?? r.data.length) }));
export const createOrder = (data) => api.post("/orders", data).then((r) => r.data);
export const updateOrder = (id, data) => api.patch(`/orders/${id}`, data).then((r) => r.data);
export const deleteOrder = (id) => api.delete(`/orders/${id}`).then((r) => r.data);
export const deleteAllOrders = () => api.delete("/orders").then((r) => r.data);
export const bulkOrders = (orders) => api.post("/orders/bulk", { orders }).then((r) => r.data);
// Dashboard > Orders by label: the numbers, and the orders behind one of them ({ day, shop, market, kind, pay, limit, offset })
export const getLabelOrderCounts = () => api.get("/label-orders/counts").then((r) => r.data);
export const getLabelOrders = (filter) => api.get("/label-orders", { params: filter }).then((r) => r.data);
export const getStats = () => api.get("/stats").then((r) => r.data);

// AI
export const getExtractOptions = () => api.get("/extract/options").then((r) => r.data);
// Owner only: the WhatsApp Extract model/effort everyone gets by default ("" = server setting)
export const saveAiDefaults = (extract_model, extract_effort) =>
  api.put("/settings/ai", { extract_model, extract_effort }).then((r) => r.data);
// ai = { model, effort }; empty strings mean "use the server's default"
export const extractText = (text, ai = {}) =>
  api.post("/extract", { text, model: ai.model || null, effort: ai.effort || null }).then((r) => r.data);
export const extractFile = (file, ai = {}) => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("model", ai.model || "");
  fd.append("effort", ai.effort || "");
  return api.post("/extract/bulk-file", fd, { timeout: 15 * 60 * 1000 }).then((r) => r.data);
};

// PDF
export const analyzePdf = (file, model = "", effort = "medium") => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("model", model);
  fd.append("effort", effort);
  return api.post("/pdf/analyze", fd).then((r) => r.data);
};
// How many labels of an upload were saved in the Business OS.
export const getProductPhoto = (file) => api.get(`/catalogue/photo/${encodeURIComponent(file)}`, { responseType: "blob" }).then((r) => r.data);
export const getPacketCounts = () => api.get("/packets/counts").then((r) => r.data);
export const getPackets = () => api.get("/packets").then((r) => r.data.packets);
export const getPendingPackets = (params) => api.get("/packets/pending", { params }).then((r) => r.data);
export const scanPacket = (packet) => api.post("/packets", packet).then((r) => r.data);
export const removePacket = (code, way) => api.delete("/packets", { params: { code, way } });
export const getFullLabel = (label) => api.get("/label-record/full", { params: { key: label.key, code: label.code } }).then((r) => r.data);
export const getLabelRecord = (params, signal) => api.get("/label-record", { params, signal }).then((r) => r.data);
export const getSavedLabels = (id) => api.get(`/pdf/saved/${id}`).then((r) => r.data);
// One label page as it will print (PNG blob). details: order fields, {not_found, id}, or null for no box.
export const previewLabel = (file, page, { position }, details, signal) => {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("page", String(page));
  fd.append("position", position);
  if (details) fd.append("details", JSON.stringify(details));
  // a busy server can refuse a request for a moment: try again before showing an error
  const send = (left) =>
    api.post("/pdf/preview", fd, { responseType: "blob", signal }).then(
      (r) => r.data,
      async (e) => {
        const busy = !e.response || [429, 502, 503].includes(e.response.status);
        if (!left || signal?.aborted || !busy) throw e;
        await new Promise((ok) => setTimeout(ok, 2000));
        if (signal?.aborted) throw e;
        return send(left - 1);
      }
    );
  return send(3);
};
export const engravingTxtFromFilled = (file) => {
  const fd = new FormData();
  fd.append("file", file);
  return api.post("/pdf/engraving-txt", fd, { responseType: "blob" });
};
export const confirmExtraCharms = (id, confirm) => api.post(`/orders/${id}/extra-charms`, { confirm }).then((r) => r.data);
export const annotatePdf = (file, { position, skipUnmatched, overrides, engravingList = true, output = "pdf" }) => {
  const fd = new FormData();
  fd.append("output", output);
  fd.append("engraving_list", engravingList ? "true" : "false");
  fd.append("file", file);
  fd.append("position", position);
  fd.append("skip_unmatched", skipUnmatched ? "true" : "false");
  fd.append("overrides", JSON.stringify(overrides || {}));
  return api.post("/pdf/annotate", fd, { responseType: "blob" });
};

// WhatsApp
export const waStatus = () => api.get("/wa/status").then((r) => r.data);
export const waNumbers = () => api.get("/wa/numbers").then((r) => r.data);
// the connected numbers, then names that only have imported chats (no number connected yet)
export const chatNumbers = async () => {
  const [list, history] = await Promise.all([waNumbers(), api.get("/inbox/history-labels").then((r) => r.data, () => [])]);
  return [...(list || []), ...history.map((label) => ({ label, history: true }))];
};
export const addWaNumber = (data) => api.post("/wa/numbers", data).then((r) => r.data);
export const updateWaNumber = (id, data) => api.patch(`/wa/numbers/${id}`, data).then((r) => r.data);
export const deleteWaNumber = (id) => api.delete(`/wa/numbers/${id}`).then((r) => r.data);
export const checkWaNumber = (id) => api.post(`/wa/numbers/${id}/check`).then((r) => r.data);
export const waConversations = () => api.get("/wa/conversations").then((r) => r.data);

// Chats (team inbox). section: "important" or "booking" for only the chats on that page
const threadPath = (label, phone) => `/inbox/conversations/${encodeURIComponent(label)}/${encodeURIComponent(phone)}`;
export const getConversations = (q, number, archived = false, limit = undefined, unread = false, section = "", signal = undefined) =>
  api
    .get("/inbox/conversations", { signal, params: { q: q || undefined, number: number || undefined, archived: archived || undefined, limit, unread: unread || undefined, ...(section && { [section]: true }) } })
    .then((r) => r.data);
export const getThread = (label, phone) => api.get(threadPath(label, phone)).then((r) => r.data);
export const deleteChat = (label, phone) => api.delete(threadPath(label, phone)).then((r) => r.data);
// { pinned, muted, archived, unread, important, booking }: any of them, true/false; important_note: text for the team
export const setChatState = (label, phone, state) => api.patch(threadPath(label, phone), state).then((r) => r.data);
export const rereadImage = (id) => api.post(`/inbox/messages/${encodeURIComponent(id)}/reread`).then((r) => r.data);
export const setBotPaused =(label, phone, paused) => api.post(`${threadPath(label, phone)}/bot-pause`, { paused }).then((r) => r.data);
export const clearChat = (label, phone) => api.post(`${threadPath(label, phone)}/clear`).then((r) => r.data);
// Owner only: what the bot could learn from chats (suggested answers, open questions, order corrections)
export const getLearning = () => api.get("/bot-learning").then((r) => r.data);
export const updateLearning = (id, patch) => api.patch(`/bot-learning/${encodeURIComponent(id)}`, patch).then((r) => r.data);
export const scanLearning = (days = 7) => api.post("/bot-learning/scan", null, { params: { days }, timeout: 5 * 60 * 1000 }).then((r) => r.data);
// Owner only: delete several chats ([{ label, phone }]) or chosen messages of one chat, from Custom Label only
export const deleteChats = (chats) => api.post("/inbox/conversations/delete", { chats }).then((r) => r.data);
export const deleteMessages = (label, phone, ids) => api.post("/inbox/messages/delete", { label, phone, ids }).then((r) => r.data);
// Saved contacts: the bot never replies to them or reads their chats
export const getSavedContacts = () => api.get("/saved-contacts").then((r) => r.data);
export const addSavedContact = (phone, name) => api.post("/saved-contacts", { phone, name }).then((r) => r.data);
export const removeSavedContact = (phone) => api.delete(`/saved-contacts/${encodeURIComponent(phone)}`).then((r) => r.data);
// Screenshot reader test: free OCR (and optionally Haiku) on recent customer photos; saves nothing
export const testScreenshots = (limit, compare) =>
  api.post("/screenshots/test", null, { params: { limit, compare }, timeout: 5 * 60 * 1000 }).then((r) => r.data);
// Catalogue: Meesho/Flipkart export files -> product names and types (no prices or stock)
export const getCatalogue = () => api.get("/catalogue").then((r) => r.data);
export const importCatalogue = (shop, file) => {
  const form = new FormData();
  form.append("shop", shop);
  form.append("file", file);
  return api.post("/catalogue/import", form).then((r) => r.data);
};
export const importSavedContacts = (file) => {
  const form = new FormData();
  form.append("file", file);
  return api.post("/saved-contacts/import", form).then((r) => r.data);
};
// WhatsApp-style export: .txt, or .zip with the photos/voice notes/files when media is true
export const exportChat = async (label, phone, media) => {
  const res = await api.get(`${threadPath(label, phone)}/export`, {
    params: { media: media || undefined, tz: -new Date().getTimezoneOffset() },
    responseType: "blob",
  });
  downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], media ? "WhatsApp Chat.zip" : "WhatsApp Chat.txt"));
};
export const readOrdersAgain = (label, phone) => api.post(`${threadPath(label, phone)}/read-orders`).then((r) => r.data);
export const editPending = (label, phone, index, data) => api.put(`${threadPath(label, phone)}/pending/${index}`, data).then((r) => r.data);
export const dropPending = (label, phone, index) => api.delete(`${threadPath(label, phone)}/pending/${index}`).then((r) => r.data);
export const sendInboxMessage = (numberLabel, to, text) =>
  api.post("/inbox/send", { number_label: numberLabel, to, text }).then((r) => r.data);
// number / archived: what "shown" (the Unread filter's count) covers
export const getUnread = (number, archived, section) =>
  api.get("/inbox/unread", { params: { number: number || undefined, archived: archived || undefined, ...(section && { [section]: true }) } }).then((r) => r.data);
// Side popup: unread messages on Important chats and about bulk orders
export const getChatAlerts = () => api.get("/inbox/alerts").then((r) => r.data);
export const getTemplates = (number, refresh = false) =>
  api.get("/inbox/templates", { params: { number, refresh: refresh || undefined } }).then((r) => r.data);
export const sendTemplate = (data) => api.post("/inbox/send-template", data).then((r) => r.data);
// Team Inquiry Chat > Payment: payment received (confirm) or not paid (the extras are dropped)
export const confirmInquiryPayment = (label, phone, confirm) =>
  api.post(`/inbox/staff-inquiries/${encodeURIComponent(label)}/${encodeURIComponent(phone)}/payment`, { confirm }).then((res) => res.data);
export const getMediaBlob = (messageId) =>
  api.get(`/inbox/media/${encodeURIComponent(messageId)}`, { responseType: "blob" }).then((r) => r.data);
// Team chat inside group chats (stays in Custom Label, never sent on WhatsApp)
const groupPath = (label, phone) => `/team/${encodeURIComponent(label)}/${encodeURIComponent(phone)}`;
export const teamPost = (label, phone, text) => api.post(`${groupPath(label, phone)}/post`, { text }).then((r) => r.data);
export const teamFile = (label, phone, file, caption) => {
  const form = new FormData();
  form.append("caption", caption || "");
  form.append("file", file);
  return api.post(`${groupPath(label, phone)}/file`, form).then((r) => r.data);
};
export const sendInboxMedia = (numberLabel, to, file, caption) => {
  const form = new FormData();
  form.append("number_label", numberLabel);
  form.append("to", to);
  form.append("caption", caption || "");
  form.append("file", file);
  return api.post("/inbox/send-media", form).then((r) => r.data);
};

// Order sheet PDF for a period (start/end are Date objects in the user's local time)
// start/end: Date objects or null (no date filter); extra: { phone, order_id }
export const downloadOrderSheet = async (start, end, title, extra = {}) => {
  const res = await api.get("/orders/sheet.pdf", {
    params: orderParams({ start, end, phone: extra.phone, order_id: extra.order_id, tz: -new Date().getTimezoneOffset(), title }),
    responseType: "blob",
  });
  downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "order_sheet.pdf"));
};
export const waTestSend = (data) => api.post("/wa/test-send", data).then((r) => r.data);

// Product names (MK Wallet, Imported Wallet, 3 Fold Clutch...) and what each listing holds
export const getProductNames = () => api.get("/catalogue/product-names").then((r) => r.data);
export const addProductName = (name, item) => api.post("/catalogue/product-names", { name, item }).then((r) => r.data);
export const getItemColours = () => api.get("/catalogue/item-colours").then((r) => r.data);
export const saveColoursOut = (out) => api.put("/catalogue/colours-out", { out }).then((r) => r.data);
export const saveItemColours = (item) => api.put("/catalogue/item-colours", item).then((r) => r.data);
export const addMainCategory = (category) => api.post("/catalogue/categories", category).then((r) => r.data);
export const addItem = (item) => api.post("/catalogue/items", item).then((r) => r.data);
export const getListings = (q = "", limit = 50, offset = 0, filters = {}) =>
  api.get("/catalogue/listings", { params: { q, limit, offset, ...filters } }).then((r) => r.data);
export const getNewSkus = (q = "", marketplace = "") => api.get("/catalogue/new-skus", { params: { q, marketplace } }).then((r) => r.data);
// Direct Order Price; the costs are only for the owner
export const getPriceItems = () => api.get("/direct-price/items").then((r) => r.data);
export const getPriceSkus = (q) => api.get("/direct-price/skus", { params: { q } }).then((r) => r.data.skus);
export const quoteDirectPrice = (data) => api.post("/direct-price/quote", data).then((r) => r.data);
export const getPriceCosts = () => api.get("/direct-price/costs").then((r) => r.data);
export const savePriceCosts = (data) => api.put("/direct-price/costs", data).then((r) => r.data);
export const importPriceCosts = (file) => {
  const form = new FormData();
  form.append("file", file);
  return api.post("/direct-price/import", form).then((r) => r.data);
};
export const getNewSkuCount = () => api.get("/catalogue/new-skus/count").then((r) => r.data.count);
// Products & SKUs: the exchange with the CELED Business OS, and the button that does it at once.
export const getOsSync = () => api.get("/business-os/sync").then((r) => r.data);
export const syncOsNow = () => api.post("/business-os/sync", null, { timeout: 90000 }).then((r) => r.data);
export const dismissNewSku = (marketplace, sku) => api.post("/catalogue/new-skus/dismiss", { marketplace, sku }).then((r) => r.data);
export const saveListing = (data) => api.put("/catalogue/listing", data).then((r) => r.data);
