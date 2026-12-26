// Stores the login token. localStorage can throw (private mode, blocked storage),
// so every access is guarded; in that case the token just lives for this tab.
const KEY = "charm_studio_token";
let memoryToken = null;

export function getToken() {
  try {
    return localStorage.getItem(KEY) || memoryToken;
  } catch {
    return memoryToken;
  }
}

export function setToken(token) {
  memoryToken = token;
  try {
    localStorage.setItem(KEY, token);
  } catch {
    /* memory only */
  }
}

export function clearToken() {
  memoryToken = null;
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* nothing stored */
  }
}

export const LOGOUT_EVENT = "charm-studio:logout";

export function signalLogout() {
  clearToken();
  setUnlock(null);
  window.dispatchEvent(new Event(LOGOUT_EVENT));
}

function read(store, key) {
  try {
    return JSON.parse(window[store].getItem(key) || "null");
  } catch {
    return null;
  }
}
function write(store, key, value) {
  try {
    if (value === null) window[store].removeItem(key);
    else window[store].setItem(key, JSON.stringify(value));
  } catch {
    /* storage blocked: the code is asked more often */
  }
}

// Trusted devices: this browser's key per login email, so the code is skipped for 30 days. Kept when logging out.
const DEVICES = "charm_studio_devices";
export const getDevice = (email) => (read("localStorage", DEVICES) || {})[email.trim().toLowerCase()] || "";
export const setDevice = (email, key) => write("localStorage", DEVICES, { ...(read("localStorage", DEVICES) || {}), [email.trim().toLowerCase()]: key });

// The sensitive settings stay open for 15 minutes after a code (this browser tab only).
const UNLOCK = "charm_studio_unlock";
export const UNLOCK_EVENT = "charm-studio:unlock";
let memoryUnlock = null;
export function getUnlock() {
  const u = memoryUnlock || read("sessionStorage", UNLOCK);
  return u && u.until > Date.now() ? u : null;
}
export function setUnlock(token, seconds) {
  memoryUnlock = token ? { token, until: Date.now() + (seconds - 5) * 1000 } : null;
  write("sessionStorage", UNLOCK, memoryUnlock);
  window.dispatchEvent(new Event(UNLOCK_EVENT));
}
