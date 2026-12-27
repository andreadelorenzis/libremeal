// Shared library of the new frontend: API, formats, global state and components.
import { h, render } from "preact";
import { useState, useEffect, useRef, useMemo, useCallback } from "preact/hooks";
import { signal, computed, effect, batch } from "@preact/signals";
import htm from "htm";
import { t, tn, lang, locale, setLang, mealLabel, unitLabel } from "./i18n.js";

export const html = htm.bind(h);
export { h, render, useState, useEffect, useRef, useMemo, useCallback, signal, computed, effect, batch };
// with @preact/signals a component subscribes by itself to the signals it reads; useSig stays for readability
export const useSig = (read) => read();
export { t, tn, lang, locale, setLang, mealLabel, unitLabel };

export const ls = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) {} },
  json(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (_) { return d; } },
};
export const ss = {
  get(k, d) { try { return sessionStorage.getItem(k) ?? d; } catch (_) { return d; } },
  set(k, v) { try { sessionStorage.setItem(k, v); } catch (_) {} },
};

// ---------- dates and formats ----------
const pad = (x) => String(x).padStart(2, "0");
export const keyOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const todayKey = () => keyOf(new Date());
export const dateOf = (k) => new Date(`${k.slice(0, 10)}T12:00`);
export const addDays = (k, n) => { const d = dateOf(k); d.setDate(d.getDate() + n); return keyOf(d); };
export const addMonths = (k, n) => { const d = dateOf(k.slice(0, 7) + "-01"); d.setMonth(d.getMonth() + n); return keyOf(d); };
export const weekStart = (k) => addDays(k, -((dateOf(k).getDay() + 6) % 7));
export const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
export const n0 = (v) => (v == null || !isFinite(v) ? "–" : Math.round(v).toLocaleString(locale));
export const n1 = (v) => (v == null || !isFinite(v) ? "–" : (Math.round(v * 10) / 10).toLocaleString(locale));
export const n2 = (v) => (v == null || !isFinite(v) ? "–" : v.toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
export const F = {
  long: new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long" }),
  full: new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long", year: "numeric" }),
  wd: new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric", month: "short" }),
  wdDay: new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric" }),
  short: new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }),
  shortY: new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" }),
  month: new Intl.DateTimeFormat(locale, { month: "short" }),
  monthY: new Intl.DateTimeFormat(locale, { month: "short", year: "2-digit" }),
  monthLong: new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" }),
  time: new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" }),
};
export const short = (k) => F.short.format(dateOf(k));
const tx = t;
export const dayName = (k) => { const t = todayKey(); return k === t ? tx("Oggi") : k === addDays(t, -1) ? tx("Ieri") : cap(F.long.format(dateOf(k))); };
export const clock = (iso) => (iso ? iso.slice(11, 16) : "–");      // "2026-11-21T08:10:00+01:00" → "08:10"
export function dur(s) {
  if (s == null || !isFinite(s)) return "–";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}
export const pace = (s) => (s == null || !isFinite(s) ? "–" : dur(s));
// minutes rounded before dividing: 119.6 min = 2 h 00, not 1 h 60
export const hmin = (min) => { if (min == null || !isFinite(min)) return "–"; const m = Math.round(min); return `${Math.floor(m / 60)} h ${pad(m % 60)}`; };
export const hmS = (s) => { const m = Math.round((s || 0) / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${pad(m % 60)}`; };
export const km = (m) => (m == null ? "–" : (m / 1000).toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
export const localInput = (d = new Date()) => `${keyOf(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

// ---------- notifications, saving and undoable actions ----------
export const sync = signal({ state: "idle", text: "" });
export const toast = signal(null);
let syncTimer;
export function syncState(state, text) {
  clearTimeout(syncTimer);
  sync.value = { state, text };
  if (state === "saved") syncTimer = setTimeout(() => { sync.value = { state: "idle", text: "" }; }, 4000);
}
export const notify = (text, bad = false) => { toast.value = { text, bad, key: Date.now() }; };
export const fail = (what, e) => notify(`${what}: ${e?.message || e}`, true);
// detail of an API error: text, or the FastAPI list with the invalid fields
const detailOf = (d, fallback) => (typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => `${(x.loc || []).slice(1).join(".")}: ${x.msg}`).join("; ") : d ? JSON.stringify(d) : fallback);

// Undoable deletion: removes from the page right away, sends the request after 5 seconds; «undo» stops it.
const pending = new Set();
export function later(text, { apply, revert, commit }) {
  apply();
  const job = { done: false };
  const run = async () => {
    if (job.done) return;
    job.done = true; pending.delete(job);
    syncState("saving", t("salvataggio…"));
    try { await commit(); syncState("saved", t("✓ salvato")); invalidate(); }
    catch (e) { revert(); syncState("error", t("non salvato")); fail(t("Non riuscito"), e); }
  };
  job.timer = setTimeout(run, 5000);
  job.run = run;
  pending.add(job);
  toast.value = { text, key: Date.now(), undo: () => { if (job.done) return; job.done = true; clearTimeout(job.timer); pending.delete(job); revert(); toast.value = null; } };
}
// closing the page, pending deletions are sent right away
addEventListener("pagehide", () => { for (const j of [...pending]) { clearTimeout(j.timer); j.run(); } });

// ---------- API ----------
// version grows after every write: open pages reload the data without «Caricamento…»
export const version = signal(0);
// /api/config too: a new AI key or model turns the analysis on
export const invalidate = () => { configPromise = null; inflight.clear(); version.value++; };

// several components asking for the same address at the same time (e.g. several cards of a page) make a single request
const inflight = new Map();
export function getJson(path) {
  if (inflight.has(path)) return inflight.get(path);
  const p = (async () => {
    const token = getToken();
    let r = await fetch(path, token ? { headers: { Authorization: `Bearer ${token}` } } : {});
    if (r.status === 401 && path !== "/api/config") r = await authFetch(path);      // away from home: asks for the token
    if (!r.ok) { let d = `${r.status}`; try { d = detailOf((await r.json()).detail, d); } catch (_) {} throw new Error(d); }
    return r.json();
  })().finally(() => setTimeout(() => inflight.delete(path), 300));
  inflight.set(path, p);
  return p;
}

// token for requests from outside the home network, saved in the browser. /api/login also leaves a cookie, for what
// cannot send a header (product photos, CSV export)
const TOKEN_KEY = "lmToken";
export const getToken = () => ls.get(TOKEN_KEY, "");
export const setToken = (t) => ls.set(TOKEN_KEY, t || null);
export const tokenAsk = signal(null);           // { wrong, resolve } while the dialog is open
let tokenPromise = null;
const askToken = (wrong) => (tokenPromise ||= new Promise((resolve) => { tokenAsk.value = { wrong, resolve }; }).finally(() => { tokenPromise = null; tokenAsk.value = null; }));
async function login(token) {
  const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) });
  if (r.ok || r.status === 401) return r.ok;
  let d = `${r.status}`; try { d = detailOf((await r.json()).detail, d); } catch (_) {}
  throw new Error(d);
}
let signing = null;
/** Asks for the token until it is right (or the dialog is closed: ""). One dialog for all the waiting requests. */
const signIn = () => (signing ||= (async () => {
  for (let wrong = false; ; wrong = true) {
    const token = await askToken(wrong);
    if (!token) return "";
    if (await login(token)) { setToken(token); configPromise = null; inflight.clear(); setTimeout(invalidate); return token; }
  }
})().finally(() => { signing = null; }));
/** Before the first page: away from home, signs in. A browser that has the token but not the cookie (saved by an older
 *  version, or expired) gets it back without asking. */
export async function enter() {
  const c = await appConfig();
  if (c.token_required === false || c.offline) return;
  const token = getToken();
  try {
    if (token && await login(token)) { configPromise = null; inflight.clear(); return; }
    setToken("");
    await signIn();
  } catch (e) { fail(t("Accesso non riuscito"), e); }
}
export const signOut = () => { setToken(""); return fetch("/api/logout", { method: "POST" }).catch(() => {}); };
let configPromise = null;
export const appConfig = () => (configPromise ||= getJson("/api/config").catch(() => ({ token_required: true, offline: true })));
let tokenForced = false;

export async function authFetch(path, opts = {}, retry = true) {
  const needed = tokenForced || (await appConfig()).token_required !== false;
  let token = getToken();
  if (needed && !token) {
    token = await signIn();
    if (!token) throw new Error(t("Token mancante"));
  }
  const headers = { ...(opts.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const r = await fetch(path, { ...opts, headers });
  if (r.status === 401) {
    if (getToken() === token) setToken("");        // not if another request has already asked for a new one
    tokenForced = true;
    if (retry) return authFetch(path, opts, false);
  }
  if (!r.ok) { let d = `${r.status}`; try { d = detailOf((await r.json()).detail, d); } catch (_) {} throw new Error(d); }
  return r;
}
export const authJson = async (path) => (await authFetch(path)).json();
// JSON write with saving status; invalidate=false when the page updates by itself
export async function send(method, path, body, { refresh = true } = {}) {
  syncState("saving", t("salvataggio…"));
  try {
    const r = await authFetch(path, { method, headers: body !== undefined ? { "Content-Type": "application/json" } : {}, body: body !== undefined ? JSON.stringify(body) : undefined });
    const out = r.status === 204 ? null : await r.json().catch(() => null);
    syncState("saved", t("✓ salvato"));
    if (refresh) invalidate();
    return out;
  } catch (e) { syncState("error", t("non salvato")); throw e; }
}
// reads an NDJSON response (one JSON line per event) as it arrives
export async function readNdjson(response, handle) {
  const reader = response.body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (line) handle(JSON.parse(line)); }
  }
}

// data of one or more addresses; they reload by themselves after every write (version), keeping the old ones meanwhile
// keep: while the address changes (e.g. a chart's period) keeps the old data instead of showing «Caricamento…»
export function useApi(paths, { auth = false, keep = false } = {}) {
  const list = Array.isArray(paths) ? paths : [paths];
  const key = list.join("|"), v = version.value;
  const [st, setSt] = useState({ data: null, error: null, key: null });
  useEffect(() => {
    let alive = true;
    if (list.some((p) => !p)) return;
    Promise.all(list.map((p) => (auth ? authJson(p) : getJson(p))))
      .then((d) => alive && setSt({ data: Array.isArray(paths) ? d : d[0], error: null, key }))
      .catch((e) => alive && setSt((s) => ({ ...s, error: e, key })));
    return () => { alive = false; };
  }, [key, v]);
  const fresh = st.key === key;
  return { data: fresh || keep ? st.data : null, error: fresh ? st.error : null, loading: !fresh };
}


// ---------- theme, navigation, AI model ----------
// AI model chosen in Settings (server-side)
export const aiModel = signal("");
export const theme = signal(ls.get("nxTheme", "system"));
effect(() => { ls.set("nxTheme", theme.value); const r = document.documentElement; if (theme.value === "system") delete r.dataset.theme; else r.dataset.theme = theme.value; });
export const go = (hash) => { location.hash = hash; };
// what the photo button opens: ask every time, or the choice remembered (camera | gallery)
export const photoSource = signal(ls.get("photoSource", "ask"));
effect(() => ls.set("photoSource", photoSource.value === "ask" ? null : photoSource.value));

// ---------- icons (Lucide-style paths, ISC) ----------
const ICONS = {
  log: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8M12 8v8"/>',
  edit: '<path d="M21.17 6.81a1 1 0 0 0-3.99-3.99L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/><path d="m15 5 4 4"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  mic: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3"/>',
  barcode: '<path d="M3 5v14M8 5v14M12 5v14M17 5v14M21 5v14"/>',
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
  star: '<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/>',
  left: '<path d="m15 18-6-6 6-6"/>', right: '<path d="m9 18 6-6-6-6"/>',
  up: '<path d="m18 15-6-6-6 6"/>', down: '<path d="m6 9 6 6 6-6"/>',
  restore: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
  spark: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 3v4M17 5h4"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  dumbbell: '<path d="M14.4 14.4 9.6 9.6"/><path d="M18.66 21.51a2 2 0 1 1-2.83-2.83l-1.77 1.77a2 2 0 1 1-2.83-2.83l6.37-6.37a2 2 0 1 1 2.83 2.83l-1.77 1.77a2 2 0 1 1 2.83 2.83z"/><path d="m21.5 21.5-1.4-1.4M3.9 3.9 2.5 2.5"/><path d="M6.4 12.77a2 2 0 1 1-2.83-2.83l1.77-1.77a2 2 0 1 1-2.83-2.83l2.83-2.83a2 2 0 1 1 2.83 2.83l1.77-1.77a2 2 0 1 1 2.83 2.83z"/>',
  play: '<path d="M7 4v16l13-8z"/>', plus: '<path d="M12 5v14M5 12h14"/>', check: '<path d="M20 6 9 17l-5-5"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M9 2h6"/>',
  swap: '<path d="M16 3l4 4-4 4M20 7H4M8 21l-4-4 4-4M4 17h16"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  archive: '<rect x="2" y="3" width="20" height="5" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8M10 12h4"/>',
  link: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
};
export const Icon = ({ name, size = 16 }) => html`<svg width=${size} height=${size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" dangerouslySetInnerHTML=${{ __html: ICONS[name] || "" }}></svg>`;
export const IconBtn = ({ icon, tip, onClick, kind = "", type = "button", disabled = false }) => html`<button type=${type} class="ib ${kind}" data-tip=${tip} aria-label=${tip} disabled=${disabled} onClick=${onClick}><${Icon} name=${icon} /></button>`;

// ---------- components ----------
export function PageHead({ title, tabs = [], current, sub, right }) {
  const s = sync.value;
  return html`<div class="page-head"><h1>${title}</h1>
      ${tabs.length > 0 && html`<nav class="tabs">${tabs.map(([href, label]) => html`<a href=${href} class=${href === current ? "on" : ""}>${label}</a>`)}</nav>`}
      <span class="sync ${s.state}" aria-live="polite">${s.text}</span>${right}</div>
    ${sub && html`<p class="page-sub">${sub}</p>`}`;
}
export const Panel = ({ title, right, children, cls = "", pad = false }) => html`<section class="panel ${cls}">
  ${title != null && html`<div class="panel-h"><span class="ttl">${title}</span>${right}</div>`}
  ${pad ? html`<div class="pad">${children}</div>` : children}</section>`;
export const Seg = ({ value, options, onChange, tiny = false, label }) => html`<div class="seg ${tiny ? "tiny" : ""}" role="group" aria-label=${label || t("Scelta")}>
  ${options.map(([k, l]) => html`<button type="button" aria-pressed=${value === k} onClick=${() => onChange(k)}>${l}</button>`)}</div>`;
export const Loading = ({ text = t("Caricamento…") }) => html`<div class="panel empty">${text}</div>`;
export const ErrorBox = ({ error }) => html`<div class="panel empty">${t("Errore nel caricamento:")} ${error?.message || String(error)}</div>`;
// common loading state: { data, error } → content, «Caricamento…» or error
export const Wait = ({ r, children }) => (r.data ? children(r.data) : r.error ? html`<${ErrorBox} error=${r.error} />` : html`<${Loading} />`);
export const Kv = ({ items, wide = false, style = "" }) => html`<div class="kv ${wide ? "kv-wide" : ""}" style=${style}>${items.filter(Boolean).map(([k, v]) => html`<div><span>${k}</span><b class="mono">${v}</b></div>`)}</div>`;

export function Ring({ value, max, size = 120, stroke = 10, label, sub, color = "var(--accent)" }) {
  const r = (size - stroke) / 2 - 2, c = 2 * Math.PI * r, p = max ? Math.max(0, Math.min(1, (value || 0) / max)) : 0;
  return html`<svg class="ring" viewBox="0 0 ${size} ${size}" width=${size} height=${size} role="img" aria-label=${`${label} ${sub || ""}`}>
    <circle cx=${size / 2} cy=${size / 2} r=${r} fill="none" stroke="var(--rule-soft)" stroke-width=${stroke} />
    <circle cx=${size / 2} cy=${size / 2} r=${r} fill="none" stroke=${color} stroke-width=${stroke} stroke-linecap="round" stroke-dasharray="${c * p} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})" />
    <text class="num" x=${size / 2} y=${size / 2 + 2} text-anchor="middle">${label}</text>
    ${sub && html`<text class="of" x=${size / 2} y=${size / 2 + 18} text-anchor="middle">${sub}</text>`}</svg>`;
}
// filled bar; `extra` goes after `value` in another color (AI estimates after declared values). With `over`, beyond max the
// bar shows the whole amount and a notch marks max, so both parts stay visible
export function Track({ value, extra = 0, max, color = "var(--accent)", over = false }) {
  const all = (value || 0) + (extra || 0), notch = over && max && all > max * 1.01 ? (max / all) * 100 : null;
  if (notch) max = all;
  const w = max ? Math.max(0, Math.min(100, ((value || 0) / max) * 100)) : 0, x = max ? Math.max(0, Math.min(100 - w, ((extra || 0) / max) * 100)) : 0;
  return html`<span class="track ${x ? "two" : ""} ${notch ? "notch" : ""}" style=${notch ? `--notch:${notch}%` : ""}><span style="width:${w}%;background:${color}"></span>${x > 0 && html`<span class="est" style="width:${x}%"></span>`}</span>`;
}
export const Meter = ({ label, value, extra, max, over, text, color = "var(--accent)", cols }) => html`<div class="meter" style=${cols ? `grid-template-columns:${cols}` : ""}>
  <span class="lab">${label}</span><${Track} value=${value} extra=${extra} max=${max} over=${over} color=${color} />
  <span class="v">${text}</span></div>`;

// tooltip box inside an SVG chart: lines of text, kept inside the edges
export function SvgTip({ x, y, lines, W }) {
  const w = Math.max(...lines.map((l) => l.length)) * 6.8 + 16, h = lines.length * 14 + 8;
  const tx = Math.min(W - w - 2, Math.max(2, x - w / 2)), ty = Math.max(2, y - h - 8);
  return html`<g class="svgtip" transform="translate(${tx},${ty})" pointer-events="none"><rect width=${w} height=${h} rx="4" fill="var(--ink)" />
    ${lines.map((l, i) => html`<text x="8" y=${15 + i * 14} class=${i === 0 ? "tip tip-h" : "tip"}>${l}</text>`)}</g>`;
}

// real width of the container: charts draw in real pixels, without distortion and filling the panel
export function useWidth(def) {
  const ref = useRef(), [w, setW] = useState(def);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => { const v = Math.round(e.contentRect.width); if (v > 0) setW(v); });
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

// area + line; data = [{ key, v, label }]
export function Spark({ data, goal, selected, onPick, height = 100, fmt = n0, unit = "", min0 = true }) {
  const [ref, W] = useWidth(300);
  const [hov, setHov] = useState(null);
  if (!data.length) return html`<div class="empty">${t("Nessun dato.")}</div>`;
  const H = height, base = H - 14;
  const vals = data.map((d) => d.v).filter((v) => v != null);
  if (!vals.length) return html`<div class="empty">${t("Nessun dato.")}</div>`;
  const hi = Math.max(...vals, goal || 0) * 1.08 || 1, lo = min0 ? 0 : Math.min(...vals) * 0.96;
  const step = W / Math.max(1, data.length - 1);
  const y = (v) => base - ((v - lo) / (hi - lo || 1)) * (base - 8);
  const pts = data.map((d, i) => (d.v == null ? null : `${i * step},${y(d.v)}`)).filter(Boolean).join(" ");
  const firstI = data.findIndex((d) => d.v != null), lastI = data.length - 1 - [...data].reverse().findIndex((d) => d.v != null);
  const si = data.findIndex((d) => d.key === selected);
  return html`<div ref=${ref} class="chart-box"><svg class="spark" viewBox="-4 0 ${W + 8} ${H}" style="height:${H}px" role="img">
    ${goal && html`<line x1="0" x2=${W} y1=${y(goal)} y2=${y(goal)} stroke="var(--muted)" stroke-dasharray="2 3" stroke-width=".8" />`}
    <polygon points="${firstI * step},${base} ${pts} ${lastI * step},${base}" fill="var(--accent-soft)" />
    <polyline points=${pts} fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-linejoin="round" />
    ${si >= 0 && data[si].v != null && html`<line x1=${si * step} x2=${si * step} y1="4" y2=${base} stroke="var(--rule)" /><circle cx=${si * step} cy=${y(data[si].v)} r="3.5" fill="var(--accent)" />`}
    ${hov != null && data[hov].v != null && html`<line x1=${hov * step} x2=${hov * step} y1="4" y2=${base} stroke="var(--muted)" stroke-width=".6" /><circle cx=${hov * step} cy=${y(data[hov].v)} r="3" fill="var(--accent)" />`}
    ${data.map((d, i) => html`<rect class=${onPick ? "hit" : ""} x=${i * step - step / 2} y="0" width=${step} height=${base} fill="transparent" onClick=${onPick ? () => onPick(d.key) : null}
      onMouseEnter=${() => setHov(i)} onMouseLeave=${() => setHov((h) => (h === i ? null : h))} />`)}
    <text x="0" y=${H - 2}>${data[0]?.label}</text><text x=${W} y=${H - 2} text-anchor="end">${data[data.length - 1]?.label}</text>
    ${hov != null && html`<${SvgTip} x=${hov * step} y=${data[hov].v == null ? base : y(data[hov].v)} W=${W} lines=${[data[hov].label, `${data[hov].v == null ? "–" : fmt(data[hov].v)}${unit}`]} />`}</svg></div>`;
}

// vertical bars, stacked too; series = [{ label, color, values }]
export function Bars({ labels, series, height = 200, goal, fmt = n0, unit = "", every = 1, highlightLast = false, onPick, selected, tickFmt, colors, left = 0 }) {
  const [ref, W] = useWidth(600);
  const [hov, setHov] = useState(null);
  const H = height, base = H - 18, top = 10;
  const totals = labels.map((_, i) => series.reduce((s, se) => s + (se.values[i] || 0), 0));
  const hi = Math.max(...totals, goal || 0) * 1.08 || 1;
  const bw = (W - left) / Math.max(1, labels.length), y = (v) => base - (v / hi) * (base - top);
  const step = 10 ** Math.floor(Math.log10(hi / 1.08 || 1));
  const ticks = [...new Set([0, hi / 2 / 1.08, hi / 1.08].map((v) => Math.round((v / step) * 2) / 2 * step))];
  return html`<div ref=${ref} class="chart-box"><svg class="bars" viewBox="0 0 ${W} ${H}" style="height:${H}px" role="img">
    ${H >= 100 && ticks.map((t) => html`<line x1="0" x2=${W} y1=${y(t)} y2=${y(t)} stroke="var(--rule-soft)" /><text x="2" y=${y(t) - 3}>${(tickFmt || fmt)(t)}</text>`)}
    ${goal && html`<line x1="0" x2=${W} y1=${y(goal)} y2=${y(goal)} stroke="var(--muted)" stroke-dasharray="3 4" />`}
    ${selected != null && selected >= 0 && html`<rect x=${left + selected * bw + 1} y=${top - 6} width=${bw - 2} height=${base - top + 6} rx="3" fill="var(--accent-soft)" />`}
    ${labels.map((l, i) => { let acc = 0; return html`<g class=${onPick ? "hit" : ""} onClick=${onPick ? () => onPick(i) : null} onMouseEnter=${() => setHov(i)} onMouseLeave=${() => setHov((h) => (h === i ? null : h))}>
      <rect x=${left + i * bw} y="0" width=${bw} height=${base} fill=${hov === i ? "color-mix(in srgb, var(--ink) 6%, transparent)" : "transparent"} />
      ${series.map((se, si) => { const v = se.values[i] || 0; const y1 = y(acc + v), hh = y(acc) - y1; acc += v;
        const fill = colors && si === 0 ? colors[i] : highlightLast && series.length === 1 ? (i === labels.length - 1 ? se.color : `color-mix(in srgb, ${se.color} 50%, var(--rule))`) : se.color;
        return hh > 0 && html`<rect x=${left + i * bw + bw * 0.18} y=${y1} width=${bw * 0.64} height=${hh} rx=${si === series.length - 1 ? 3 : 0} fill=${fill} />`; })}
      ${i % every === 0 && html`<text x=${left + (i === 0 && bw < 40 ? 0 : i * bw + bw / 2)} y=${H - 4} text-anchor=${i === 0 && bw < 40 ? "start" : "middle"}>${l}</text>`}</g>`; })}
    ${hov != null && html`<${SvgTip} x=${left + hov * bw + bw / 2} y=${y(totals[hov])} W=${W} lines=${[labels[hov] || "", ...(series.length === 1 ? [`${fmt(series[0].values[hov] || 0)}${unit}`]
      : [...series.filter((se) => se.values[hov]).map((se) => `${se.label}: ${fmt(se.values[hov])}${unit}`), `${t("totale")} ${fmt(totals[hov])}${unit}`])]} />`}</svg></div>`;
}

// line on a numeric axis, with colored bands, area and hover readout; series = [{ points: [[x, y]], color }]
export function Line({ series, height = 180, xFmt = n0, yFmt = n0, unit = "", reverse = false, bands = [], area = false, yMin, yMax }) {
  const [hover, setHover] = useState(null);
  const [ref, W] = useWidth(600);
  const all = series.flatMap((s) => s.points).filter((p) => p[1] != null && isFinite(p[1]));
  if (all.length < 2) return html`<div class="empty">${t("Dati insufficienti.")}</div>`;
  const H = height, L = 40, R = 8, top = 8, base = H - 18;
  const x0 = Math.min(...all.map((p) => p[0])), x1 = Math.max(...all.map((p) => p[0]));
  let lo = yMin ?? Math.min(...all.map((p) => p[1])), hi = yMax ?? Math.max(...all.map((p) => p[1]));
  if (yMin == null || yMax == null) { const padY = (hi - lo) * 0.08 || 1; if (yMin == null) lo -= padY; if (yMax == null) hi += padY; }
  const x = (v) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const y = (v) => { const f = (v - lo) / (hi - lo || 1); return reverse ? top + f * (base - top) : base - f * (base - top); };
  const path = (pts) => pts.filter((p) => p[1] != null).map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const yt = [lo + (hi - lo) * 0.15, (lo + hi) / 2, hi - (hi - lo) * 0.15];
  const xt = Array.from({ length: 5 }, (_, i) => x0 + ((x1 - x0) * i) / 4);
  const first = series[0].points.filter((p) => p[1] != null);
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect(), vx = x0 + ((((e.clientX - r.left) / r.width) * W - L) / (W - L - R)) * (x1 - x0);
    let best = 0;
    for (let i = 1; i < first.length; i++) if (Math.abs(first[i][0] - vx) < Math.abs(first[best][0] - vx)) best = i;
    setHover(first[best]);
  };
  return html`<div ref=${ref} class="chart-box"><svg class="bars line" viewBox="0 0 ${W} ${H}" style="height:${H}px" role="img" onMouseMove=${move} onMouseLeave=${() => setHover(null)}>
    ${bands.map((b) => { const ya = y(Math.max(lo, Math.min(hi, b.from))), yb = y(Math.max(lo, Math.min(hi, b.to))); return html`<rect x=${L} y=${Math.min(ya, yb)} width=${W - L - R} height=${Math.abs(yb - ya)} fill=${b.color} opacity=".13" />`; })}
    ${yt.map((t) => html`<line x1=${L} x2=${W - R} y1=${y(t)} y2=${y(t)} stroke="var(--rule-soft)" /><text x=${L - 4} y=${y(t) + 3} text-anchor="end">${yFmt(t)}</text>`)}
    ${xt.map((t, i) => html`<text x=${x(t)} y=${H - 4} text-anchor=${i === 0 ? "start" : i === 4 ? "end" : "middle"}>${xFmt(t)}</text>`)}
    ${series.map((s) => { const pts = s.points.filter((p) => p[1] != null); if (s.dots) return pts.map((p) => html`<circle cx=${x(p[0])} cy=${y(p[1])} r="2.6" fill=${s.color} />`); return pts.length > 1 && html`${area && html`<path d="${path(pts)}L${x(pts[pts.length - 1][0])},${base}L${x(pts[0][0])},${base}Z" fill=${s.color} opacity=".12" />`}
      <path d=${path(pts)} fill="none" stroke=${s.color} stroke-width="1.5" stroke-linejoin="round" />`; })}
    ${hover && html`<line x1=${x(hover[0])} x2=${x(hover[0])} y1=${top} y2=${base} stroke="var(--muted)" stroke-width=".8" />
      <circle cx=${x(hover[0])} cy=${y(hover[1])} r="3.5" fill=${series[0].color} />
      <g transform="translate(${Math.min(W - R - 130, Math.max(L, x(hover[0]) - 65))},${top})"><rect width="130" height="18" rx="3" fill="var(--ink)" />
        <text x="65" y="12.5" text-anchor="middle" class="tip">${xFmt(hover[0])} · ${yFmt(hover[1])}${unit}</text></g>`}</svg></div>`;
}

export const HBars = ({ rows, fmt = n0, color = "var(--accent)" }) => { const hi = Math.max(...rows.map((r) => r.value + (r.extra || 0))) || 1; return html`<div class="hbars">
  ${rows.map((r) => html`<div class="hbar"><span class="lab" title=${r.label}>${r.label}</span><${Track} value=${r.value} extra=${r.extra} max=${hi} color=${r.color || color} /><span class="v">${fmt(r.value + (r.extra || 0))}${r.hint ? html` <small>${r.hint}</small>` : ""}</span></div>`)}</div>`; };

// pagination for growing lists: const { part, pager } = usePage(list, 15)
export function usePage(list, per, labels = [t("‹ Più recenti"), t("Meno recenti ›")]) {
  const [p, setP] = useState(0);
  const pages = Math.max(1, Math.ceil(list.length / per)), pg = Math.min(p, pages - 1);
  const pager = pages > 1 ? html`<div class="hintline pager"><button class="btn sm" disabled=${pg === 0} onClick=${() => setP(pg - 1)}>${labels[0]}</button>
    <span class="mono">${pg * per + 1}–${Math.min(list.length, pg * per + per)} ${t("di")} ${list.length}</span>
    <button class="btn sm" disabled=${pg >= pages - 1} onClick=${() => setP(pg + 1)}>${labels[1]}</button></div>` : null;
  return { part: list.slice(pg * per, pg * per + per), pager, reset: () => setP(0) };
}

export function Dialog({ title, onClose, onSubmit, children, wide = false }) {
  useEffect(() => { const k = (e) => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  return html`<div class="scrim" onClick=${(e) => e.target === e.currentTarget && onClose()}>
    <form class="dialog ${wide ? "wide" : ""}" onSubmit=${(e) => { e.preventDefault(); onSubmit && onSubmit(e); }}><h3>${title}</h3>${children}</form></div>`;
}
// bottom sheet: title and ✕ stay in view while the content scrolls; closes with ✕, Escape or a tap outside
export function Sheet({ label, head, onClose, cls = "", children }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose(), html = document.documentElement;
    addEventListener("keydown", k); html.classList.add("sheet-open");
    return () => { removeEventListener("keydown", k); html.classList.remove("sheet-open"); };
  }, []);
  return html`<div class="sheet-bg" onClick=${onClose}></div>
    <div class="sheet ${cls}" role="dialog" aria-label=${label}><div class="sheet-head"><div>${head}</div>
      <button type="button" class="sheet-x" onClick=${onClose} aria-label=${t("Chiudi")}>✕</button></div>${children}</div>`;
}
// confirmation or text dialog, opened from code: await ask({ title, text, ok, input })
export const askState = signal(null);
export const ask = (opts) => new Promise((resolve) => { askState.value = { ...opts, resolve }; });
export function AskDialog() {
  const a = askState.value;
  const [v, setV] = useState("");
  useEffect(() => { setV(a?.value || ""); }, [a]);
  if (!a) return null;
  const close = (r) => { askState.value = null; a.resolve(r); };
  return html`<${Dialog} title=${a.title} onClose=${() => close(a.input ? "" : false)} onSubmit=${() => close(a.input ? v.trim() : true)}>
    ${a.text && html`<p class="note" style="font-size:.88rem">${a.text}</p>`}
    ${a.input && html`<input class="field" id="ask-input" value=${v} onInput=${(e) => setV(e.target.value)} placeholder=${a.placeholder || ""} required autoFocus />`}
    <div class="actions">${a.cancel !== false && html`<button type="button" class="btn" onClick=${() => close(a.input ? "" : false)}>${t("Annulla")}</button>`}<button class="btn ${a.danger ? "danger" : "primary"}">${a.ok || "OK"}</button></div><//>`;
}

export function Toast() {
  const t = toast.value;
  useEffect(() => { if (!t) return; const hd = setTimeout(() => { if (toast.value === t) toast.value = null; }, t.undo ? 5000 : t.bad ? 6000 : 3500); return () => clearTimeout(hd); }, [t]);
  return t && html`<div class="toast ${t.bad ? "bad" : ""}" role="status"><span>${t.text}</span>${t.undo && html`<button type="button" onClick=${t.undo}>${tx("annulla")}</button>`}</div>`;
}
export function TokenDialog() {
  const t = tokenAsk.value;
  const [v, setV] = useState("");
  if (!t) return null;
  return html`<${Dialog} title=${tx("Token del server")} onClose=${() => t.resolve("")} onSubmit=${() => t.resolve(v.trim())}>
    <p class="note" style="font-size:.88rem">${t.wrong ? tx("Token non valido, riprova. ") : ""}${tx("È il valore di APP_TOKEN nel file .env (l'installer lo mostra alla fine). Viene ricordato in questo browser.")}</p>
    <input class="field" id="tok-input" type="password" autocomplete="off" value=${v} onInput=${(e) => setV(e.target.value)} required autoFocus />
    <div class="actions"><button type="button" class="btn" onClick=${() => t.resolve("")}>${tx("Annulla")}</button><button class="btn primary">OK</button></div><//>`;
}
