// Meals → Log.
import { html, signal, effect, useState, useEffect, useRef, ls, todayKey, addDays, dateOf, cap, n0, n1, short, dayName, F, localInput,
  authFetch, authJson, send, invalidate, appConfig, getToken, notify, fail, ask, useApi,
  PageHead, Panel, Seg, Ring, Meter, Spark, Loading, IconBtn, Icon, Dialog, photoSource, t, tn, locale, mealLabel, unitLabel } from "../lib.js";
import { MACROS, LABEL, LETTER, aiTag, GOAL_TYPES, MEAL_TYPES, fmtK, itemVal, itemVals, sumVals, qtyLabel, setAmount, cleanItem, draftItem, mealDay, mealTime, guessMealType, rowToItem,
  meals, daily, catalog, goalsData, goals, cfg, supplements, foods, loadFood, patchItemLocal, saveItem, removeItem, removeMeal,
  logCatalog, goalsOpen, mealEdit, editingItem, Steps, ItemsTable, FoodOverlays, moveItem, saltOf } from "./food_common.js";
import { PlannedToday } from "./food_plan.js";
import { Scanner } from "../scan.js";
import Sortable from "sortablejs";

export const TABS = [["#/food", t("Registro")], ["#/food/plan", t("Piano")], ["#/food/saved", t("I miei pasti")], ["#/food/stats", t("Analisi")]];
const MAX_CHIPS = 8;
export const day = signal(todayKey());
const view = signal(ls.get("foodView", "timeline"));

// ---------- analysis: runs on the server, here it is read at intervals and resumed on reload ----------
// the bar's text (typed, dictated or described from a photo) is kept on the device until the meal is saved
const text = signal(ls.get("foodText", ""));
effect(() => ls.set("foodText", text.value.trim() ? text.value : null));
const an = signal(null);        // { status: running|done|error, steps, draft, error }
const job = { id: null, n: 0, gen: 0, saveTimer: null };
function draftFromResult(a) {
  if (a.draft) return a.draft;
  const ms = a.result.meals.map((m) => ({ meal_type: m.meal_type, eaten_at: m.eaten_at, text: m.text, items: m.foods.map(draftItem) }))
    .sort((x, y) => String(x.eaten_at || "").localeCompare(String(y.eaten_at || "")));
  return { text: a.query, meals: ms };
}
function showAnalysis(a, gen) {
  if (gen !== job.gen) return;
  const cur = an.value || { steps: [] };
  const steps = [...cur.steps, ...a.steps];
  job.n = a.n_steps;
  if (a.status === "running") { an.value = { ...cur, status: "running", steps }; setTimeout(() => poll(gen), 800); }
  else if (a.status === "done") {
    const draft = cur.draft && cur.job === a.id ? cur.draft : draftFromResult(a);
    const n = draft.meals.reduce((x, m) => x + m.items.length, 0);
    if (!steps.some((s) => s.done)) steps.push({ icon: "✅", text: draft.meals.length > 1 ? t("Fatto: {m} pasti, {n} alimenti da controllare qui sotto", { m: draft.meals.length, n }) : t("Fatto: {n} alimenti da controllare qui sotto", { n }), t: a.result?.t, done: true });
    an.value = { status: "done", steps, draft, job: a.id };
  } else if (a.status === "error") { an.value = { status: "error", steps: [...steps, { icon: "❌", text: a.error || t("Analisi non riuscita"), level: "error" }] }; closeAnalysis(false); }
}
async function poll(gen) {
  if (gen !== job.gen || !job.id) return;
  try { showAnalysis(await authJson(`/api/food/analyses/${job.id}?after=${job.n}`), gen); }
  catch (_) { if (gen === job.gen) setTimeout(() => poll(gen), 3000); }
}
async function resume() {
  const c = await appConfig();
  if (c.token_required !== false && !getToken()) return;        // do not ask for the token just to open the page
  let a = null;
  try { a = (await authJson("/api/food/analyses/current")).analysis; } catch (_) { return; }
  if (!a || job.id === a.id) return;
  job.id = a.id; job.n = 0;
  const gen = ++job.gen;
  text.value = a.query; an.value = { steps: [] };
  showAnalysis(a, gen);
}
// a barcode typed in the bar (8-14 digits, spaces allowed) opens that product, without the AI
const barcodeOf = (s) => { const c = s.replace(/[\s-]/g, ""); return /^\d{8,14}$/.test(c) ? c : null; };
// products found by barcode → a draft with one meal, grams to check (the serving size if the product has one)
function productDraft(rows) {
  const items = rows.map((r) => { const it = rowToItem(r), g = r.serving_size_g > 0 ? Math.round(r.serving_size_g) : 100; return setAmount(it, g); });
  return { text: "", meals: [{ meal_type: guessMealType(), eaten_at: localInput(), text: "", items }] };
}
// products from the scanner: added to the meal being reviewed, if there is one, otherwise a new draft
function addProducts(rows) {
  if (!rows.length) return;
  const step = { icon: "🏷️", text: t("Trovato: {name}. Controlla i grammi e salva.", { name: rows.map((r) => [r.name, r.brand].filter(Boolean).join(" · ")).join(", ") }), done: true };
  const a = an.value;
  if (a?.status === "done" && a.draft?.meals.length) {
    editDraft((d) => d.meals[d.meals.length - 1].items.push(...productDraft(rows).meals[0].items));
    an.value = { ...an.value, steps: [...a.steps, step] };
    return;
  }
  closeAnalysis(false);
  an.value = { status: "done", steps: [step], draft: productDraft(rows) };
}
async function byBarcode(code) {
  closeAnalysis(false);
  const gen = ++job.gen;
  an.value = { status: "running", steps: [{ icon: "🏷️", text: t("Cerco il codice a barre {code}…", { code }) }] };
  try {
    const r = await authJson(`/api/food/foods/${code}`);
    if (gen !== job.gen) return;
    an.value = { status: "done", steps: [{ icon: "🏷️", text: t("Trovato: {name}. Controlla i grammi e salva.", { name: [r.name, r.brand].filter(Boolean).join(" · ") }), done: true }], draft: productDraft([r]) };
  } catch (e) {
    if (gen === job.gen) an.value = { status: "error", steps: [{ icon: "❌", text: /^404|Nessun prodotto|No product/.test(e.message) ? t("Nessun prodotto con questo codice a barre nel DB alimenti") : e.message, level: "error" }] };
  }
}
async function analyze() {
  const q = text.value.trim();
  const code = barcodeOf(q);
  if (code) return byBarcode(code);
  if (q.length < 3) return;
  const gen = ++job.gen;
  an.value = { status: "running", steps: [{ icon: "⏳", text: t("Invio al server…") }] };
  try {
    const a = await (await authFetch("/api/food/analyses", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: q }) })).json();
    if (gen !== job.gen) return;
    job.id = a.id; job.n = 0;
    showAnalysis(a, gen);
  } catch (e) { an.value = { status: "error", steps: [...an.value.steps, { icon: "❌", text: e.message, level: "error" }] }; }
}
function closeAnalysis(clear = true) {
  clearTimeout(job.saveTimer);
  const id = job.id;
  job.id = null; job.gen++;
  if (id) authFetch(`/api/food/analyses/${id}/close`, { method: "POST" }).catch(() => {});
  if (clear) an.value = null;
}
function editDraft(fn) {
  const a = an.value, draft = structuredClone(a.draft);
  fn(draft);
  draft.meals = draft.meals.filter((m, i) => m.items.length || draft.meals.length === 1);
  an.value = { ...a, draft };
  if (!job.id) return;
  clearTimeout(job.saveTimer);
  const id = job.id;
  job.saveTimer = setTimeout(() => authFetch(`/api/food/analyses/${id}/draft`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ draft }) }).catch(() => {}), 500);
}
async function saveDraft() {
  const todo = an.value.draft.meals.filter((m) => m.items.length), done = [];
  try {
    for (const m of todo) {
      // water recognized in the text is saved as water, not as a food of the meal
      for (const w of m.items.filter((i) => i.kind === "water")) await send("POST", "/api/water", { ml: Math.round(w.amount), at: m.eaten_at || null }, { refresh: false });
      const items = m.items.filter((i) => i.kind !== "water");
      if (items.length) await send("POST", "/api/meals", { eaten_at: m.eaten_at, meal_type: m.meal_type, raw_text: m.text, items: items.map(cleanItem) }, { refresh: false });
      done.push(m);
    }
    closeAnalysis(); text.value = ""; invalidate();
    notify(done.length > 1 ? t("{n} pasti salvati", { n: done.length }) : t("Pasto salvato"));
    const d = todo[0]?.eaten_at?.slice(0, 10); if (d) day.value = d;
  } catch (e) {
    editDraft((d) => { d.meals = d.meals.filter((m) => !done.some((x) => x.eaten_at === m.eaten_at && x.meal_type === m.meal_type)); });
    fail(done.length ? t("{n} pasti salvati, gli altri no", { n: done.length }) : t("Salvataggio non riuscito"), e);
  }
}

// ---------- dictation: a recording transcribed by the model (understands foods, brands and grams much better), or the
// browser's own recognition when the server has nothing to transcribe with ----------
const rec = signal(false);
let recognition = null, recorder = null;
function useVoice(fileRef) {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const canRecord = window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.MediaRecorder;
  const append = (s) => { text.value = [text.value.trim(), s.trim()].filter(Boolean).join(" "); };
  const addStep = (s) => { an.value = { ...(an.value || { steps: [] }), steps: [...(an.value?.steps || []), s] }; };
  async function transcribe(f) {
    addStep({ icon: "🎙️", text: t("Trascrivo l'audio ({kb} KB)…", { kb: Math.round(f.size / 1024) }) });
    try {
      const fd = new FormData(); fd.append("file", f);
      const { text: tt } = await (await authFetch("/api/food/transcribe", { method: "POST", body: fd })).json();
      append(tt || "");
      addStep({ icon: "📝", text: tt ? t("Trascritto: controlla il testo e premi Analizza") : t("Nessun testo riconosciuto") });
    } catch (e) { addStep({ icon: "❌", text: `${t("Trascrizione")}: ${e.message}`, level: "error" }); }
  }
  async function record() {
    if (recorder) { recorder.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (_) { fileRef.current?.click(); return; }
    const mime = ["audio/ogg;codecs=opus", "audio/mp4", "audio/webm;codecs=opus", "audio/webm"].find((m) => MediaRecorder.isTypeSupported(m));
    const r = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined), chunks = [];
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    r.onstop = () => { stream.getTracks().forEach((tr) => tr.stop()); recorder = null; rec.value = false;
      const type = (r.mimeType || mime || "audio/webm").split(";")[0]; if (chunks.length) transcribe(new File(chunks, `meal.${type.split("/")[1]}`, { type })); };
    recorder = r; r.start(); rec.value = true; notify(t("Registro: tocca di nuovo il microfono per fermare"));
  }
  const toggle = () => {
    if (recorder) { recorder.stop(); return; }
    if (canRecord && cfg.value?.transcribe) { record(); return; }
    if (!(SR && window.isSecureContext)) { canRecord ? record() : fileRef.current?.click(); return; }
    if (recognition) { recognition.stop(); return; }
    const base = text.value.trim();
    recognition = new SR(); recognition.lang = locale === "it-IT" ? "it-IT" : (navigator.language || "en-US"); recognition.interimResults = true;
    recognition.onresult = (e) => { const s = Array.from(e.results).map((x) => x[0].transcript).join(" "); text.value = [base, s.trim()].filter(Boolean).join(" "); };
    recognition.onerror = (e) => { if (e.error === "not-allowed") fileRef.current?.click(); else if (["network", "service-not-allowed", "language-not-supported"].includes(e.error) && canRecord) record(); };
    recognition.onend = () => { recognition = null; rec.value = false; };
    rec.value = true; recognition.start();
  };
  return { toggle, onFile: (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) transcribe(f); } };
}

// ---------- photo: the photo model of Settings (Gemini or Claude) describes the meal, the text goes in the bar to be checked and analyzed ----------
const photoBusy = signal(false);
// phone photos are several MB: shrunk to at most 1600 px as JPEG before upload
async function shrink(f, max = 1600) {
  try {
    const img = await createImageBitmap(f);
    const k = Math.min(1, max / Math.max(img.width, img.height));
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    const b = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
    return b ? new File([b], "meal.jpg", { type: "image/jpeg" }) : f;
  } catch (_) { return f; }                  // format the browser cannot decode (e.g. HEIC): sent as it is
}
async function describePhoto(f) {
  const addStep = (s) => { an.value = { ...(an.value || { steps: [] }), steps: [...(an.value?.steps || []), s] }; };
  photoBusy.value = true;
  addStep({ icon: "📷", text: t("Guardo la foto…") });
  try {
    const img = await shrink(f), note = text.value.trim();
    const fd = new FormData(); fd.append("file", img); fd.append("note", note);
    const { text: tt, barcodes = [], products = [] } = await (await authFetch("/api/food/photo", { method: "POST", body: fd })).json();
    for (const b of barcodes) addStep(b.found ? { icon: "🏷️", text: t("Codice a barre {code}: {name}", { code: b.code, name: [b.name, b.brand].filter(Boolean).join(" · ") }) }
      : { icon: "🏷️", text: t("Il codice a barre {code} non è nel DB alimenti", { code: b.code }), level: "warn" });
    if (tt) text.value = tt;
    if (!tt && products.length) {               // no photo model: the products read from the barcodes go straight to the review
      an.value = { status: "done", steps: [...an.value.steps, { icon: "✅", text: t("Controlla i grammi e salva."), done: true }], draft: productDraft(products) };
      return;
    }
    addStep({ icon: "📝", text: tt ? t("Descritto: controlla alimenti e grammi, poi premi Analizza") : t("Nella foto non ho riconosciuto cibo") });
  } catch (e) { addStep({ icon: "❌", text: `${t("Foto")}: ${e.message}`, level: "error" }); }
  finally { photoBusy.value = false; }
}

const scanning = signal(false);
// camera or gallery: asked the first time (and on a long press), then remembered if the user wants
const photoPick = signal(false);
function PhotoChoice({ onPick }) {
  const [remember, setRemember] = useState(true);
  const close = () => (photoPick.value = false);
  const pick = (src) => { close(); if (remember) photoSource.value = src; onPick(src); };
  return html`<${Dialog} title=${t("Foto del pasto")} onClose=${close}>
    <div class="photo-pick">
      <button type="button" class="btn" id="pick-camera" onClick=${() => pick("camera")}><${Icon} name="camera" /> ${t("Fotocamera")}</button>
      <button type="button" class="btn" id="pick-gallery" onClick=${() => pick("gallery")}><${Icon} name="image" /> ${t("Galleria")}</button>
    </div>
    <label class="check"><input type="checkbox" checked=${remember} onChange=${(e) => setRemember(e.target.checked)} /> ${t("Ricorda la scelta")}</label>
    <p class="note">${t("Puoi cambiarla in Impostazioni, o tenendo premuto il pulsante della foto.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${close}>${t("Annulla")}</button></div><//>`;
}

function foodDbNotice(c) {
  const d = (c.downloads || []).find((x) => x.name === "foods_db");
  if (d && d.status !== "ready") {
    if (["waiting", "downloading", "verifying", "installing"].includes(d.status)) return t("Il DB alimenti si sta scaricando (avanzamento in Impostazioni): l'analisi IA si attiva appena è pronto.");
    if (d.status === "error") return t("Download del DB alimenti non riuscito: {err}. Si riprova al prossimo riavvio del server.", { err: d.error });
    return t("Manca il DB alimenti: imposta FOOD_DB_URL nel file .env (si scarica al primo avvio) e riavvia il container.");
  }
  if (c.on_device) return html`${t("Per descrivere i pasti a parole o con una foto serve una chiave IA, gratis con Gemini. Intanto puoi cercare e salvare gli alimenti in I miei pasti.")} <a href="#/settings">${t("Aggiungila in Impostazioni")}</a>${c.app && html`. ${t("Hai già un server LibreMeal?")} <a href="#/settings">${t("Collegalo")}</a>`}`;
  return html`${t("Analisi IA non configurata: scegli un modello disponibile in Impostazioni, oppure imposta GEMINI_API_KEY nel file .env e riavvia il container.")} <a href="#/settings">${t("Impostazioni")}</a>`;
}

function Cmd() {
  const a = an.value, fileRef = useRef(), camRef = useRef(), galRef = useRef(), area = useRef();
  const voice = useVoice(fileRef);
  const openPhoto = (src) => (src === "camera" ? camRef : galRef).current?.click();
  const onPhotoFile = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) describePhoto(f); };
  const enabled = cfg.value?.food_enabled, dbReady = cfg.value?.food_db_ready;
  const canSend = enabled || (dbReady && !!barcodeOf(text.value.trim()));
  useEffect(() => { const k = (e) => { if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); area.current?.focus(); } }; addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  useEffect(() => { resume(); }, []);
  // the height follows the text also when it is not typed (photo, dictation, text restored after a reload)
  useEffect(() => { const el = area.current; if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`; } }, [text.value]);
  return html`<div style="display:grid;grid-template-columns:minmax(0,1fr);gap:8px">
    ${!enabled && cfg.value && html`<div class="notice">${foodDbNotice(cfg.value)}</div>`}
    <form class="cmd" onSubmit=${(e) => { e.preventDefault(); analyze(); }}>
      <span class="key">/</span>
      <textarea ref=${area} id="meal-text" rows="1" value=${text.value} onInput=${(e) => { text.value = e.target.value; e.target.style.height = "auto"; e.target.style.height = `${e.target.scrollHeight}px`; }}
        onKeyDown=${(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); analyze(); } }}
        placeholder=${t("Cosa hai mangiato? Scrivi, detta o fotografa (anche i codici a barre); anche più pasti, es. «ieri sera pizza»")} aria-label=${t("Cosa hai mangiato")}></textarea>
      <button type="button" class="ib ${rec.value ? "rec" : ""}" aria-label=${rec.value ? t("Ferma") : t("Detta il pasto")} onClick=${voice.toggle}><${Icon} name="mic" /></button>
      <input type="file" ref=${fileRef} accept="audio/*" capture hidden onChange=${voice.onFile} />
      <button type="button" class="ib" aria-label=${t("Fotografa il pasto")} disabled=${!(enabled || dbReady) || photoBusy.value || a?.status === "running"}
        onClick=${() => (photoSource.value === "ask" ? (photoPick.value = true) : openPhoto(photoSource.value))}
        onContextMenu=${(e) => { e.preventDefault(); photoPick.value = true; }}><${Icon} name="camera" /></button>
      <button type="button" class="ib" id="scan" aria-label=${t("Scansiona codici a barre")} disabled=${!dbReady || photoBusy.value || a?.status === "running"}
        onClick=${() => (scanning.value = true)}><${Icon} name="barcode" /></button>
      <input type="file" ref=${camRef} accept="image/*" capture="environment" hidden onChange=${onPhotoFile} />
      <input type="file" ref=${galRef} accept="image/*" hidden onChange=${onPhotoFile} />
      <button class="btn primary" disabled=${!canSend || a?.status === "running"}>${barcodeOf(text.value.trim()) ? t("Cerca codice") : t("Analizza")}</button></form>
    ${a && html`<div class="draft"><${Steps} steps=${a.steps} running=${a.status === "running"} />
      ${a.status === "done" && html`<${Draft} draft=${a.draft} />`}
      ${a.status === "error" && html`<div class="actions"><button class="btn sm" onClick=${() => (an.value = null)}>${t("Chiudi")}</button></div>`}</div>`}
    ${photoPick.value && html`<${PhotoChoice} onPick=${openPhoto} />`}
    ${scanning.value && html`<${Scanner} onClose=${() => (scanning.value = false)} onDone=${(rows) => { scanning.value = false; addProducts(rows); }}
      onType=${(rows) => { scanning.value = false; addProducts(rows); area.current?.focus(); }} />`}
  </div>`;
}

function Draft({ draft }) {
  const ms = draft.meals.filter((m) => m.items.length);
  if (!ms.length) return html`<p class="note">${t("Nessun alimento riconosciuto.")}</p><div class="actions"><button class="btn" onClick=${() => closeAnalysis()}>${t("Chiudi")}</button></div>`;
  return html`${draft.meals.map((m, mi) => { const tot = sumVals(m.items); return html`<div class="draft-meal" key=${mi}>
      <div class="draft-head">
        <select class="field" value=${m.meal_type} onChange=${(e) => editDraft((d) => { d.meals[mi].meal_type = e.target.value; })} aria-label=${t("Tipo di pasto")}>${MEAL_TYPES.map((x) => html`<option value=${x}>${mealLabel(x)}</option>`)}</select>
        <input class="field" type="datetime-local" value=${(m.eaten_at || "").slice(0, 16)} onChange=${(e) => e.target.value && editDraft((d) => { d.meals[mi].eaten_at = e.target.value; })} aria-label=${t("Giorno e ora")} required />
        <span class="mono muted">${n0(tot.calories)} kcal</span>
        ${draft.meals.length > 1 && html`<span style="margin-left:auto"><${IconBtn} icon="x" kind="danger" tip=${t("Togli questo pasto")} onClick=${() => editDraft((d) => d.meals.splice(mi, 1))} /></span>`}
      </div>
      <${ItemsTable} items=${m.items} onChange=${(items) => editDraft((d) => { d.meals[mi].items = items; })} /></div>`; })}
    <p class="note">${t("Tipo, giorno e ora li ha dedotti dal testo: correggili qui sopra prima di salvare.")}</p>
    <div class="actions"><button class="btn" onClick=${() => closeAnalysis()}>${t("Annulla")}</button>
      <button class="btn primary" onClick=${saveDraft}>${ms.length > 1 ? t("Salva {n} pasti", { n: ms.length }) : t("Salva pasto")}</button></div>`;
}

// ---------- day ----------
const dayMeals = () => (meals.value || []).filter((m) => mealDay(m) === day.value).sort((a, b) => a.local_time.localeCompare(b.local_time));

function QtyInput({ it }) {
  const set = (a) => { a = Math.max(0, Math.round(a * 10) / 10); patchItemLocal(it.id, (x) => setAmount(x, a)); saveItem(it, { amount: a }); };
  const step = it.unit === "pz" ? 0.5 : it.unit === "mg" ? 50 : it.amount >= 100 ? 10 : 5;
  const onKey = (e) => {
    if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); set(it.amount + (e.key === "ArrowUp" ? 1 : -1) * step * (e.shiftKey ? 5 : 1)); }
    if (e.key === "Enter") e.target.blur();
  };
  return html`<span class="qty"><input inputmode="decimal" value=${n1(it.amount)} onKeyDown=${onKey}
    onChange=${(e) => set(Number(e.target.value.replace(",", ".")) || 0)} aria-label=${t("Quantità di {name}", { name: it.name })} /><span class="u">${unitLabel(it.unit)}</span></span>`;
}
async function saveAs(m) {
  const def = t("{meal} del {day}", { meal: cap(mealLabel(m.meal_type)), day: short(mealDay(m)) });
  const name = await ask({ title: t("Salva tra i miei pasti"), text: t("Lo ritrovi in I miei pasti, pronto da registrare con un tocco."), input: true, value: def, ok: t("Salva") });
  if (name) { try { await send("POST", `/api/meals/${m.id}/save-as`, { name }); notify(t("Salvato tra i miei pasti")); } catch (e) { fail(t("Non salvato"), e); } }
}
const MealTools = ({ m }) => html`<span class="tools">
  <${IconBtn} icon="star" tip=${t("Salva tra i miei pasti")} onClick=${() => saveAs(m)} />
  <${IconBtn} icon="edit" tip=${t("Modifica pasto")} onClick=${() => (mealEdit.value = m)} />
  <${IconBtn} icon="trash" kind="danger" tip=${t("Elimina pasto")} onClick=${() => removeMeal(m)} /></span>`;

// dragging a food onto another meal moves it there. The DOM is handled by Preact: SortableJS only does the gesture,
// then the row goes back where it was and the data changes.
function useMealDrag(ref, draggable, ms) {
  const sig = ms.map((m) => `${m.id}:${m.items.length}`).join(",");
  useEffect(() => {
    if (!ref.current || ms.length < 2) return;
    const list = [...ref.current.querySelectorAll("[data-meal]")].map((el) => Sortable.create(el, {
      group: "meal-items", sort: false, draggable, animation: 150, forceFallback: true, fallbackOnBody: true, fallbackTolerance: 4, delay: 250, delayOnTouchOnly: true,
      filter: "input, .x, .tools", preventOnFilter: false, ghostClass: "item-ghost", chosenClass: "item-chosen",
      onStart(e) { e.item._home = [e.from, e.item.nextSibling]; },
      onEnd(e) {
        const [home, next] = e.item._home, to = Number(e.to.dataset.meal);
        if (e.from === e.to) return;
        home.insertBefore(e.item, next);
        moveItem(Number(e.item.dataset.item), to);
      } }));
    return () => list.forEach((x) => x.destroy());
  }, [sig]);
}

function TableView({ ms, totals, g }) {
  const ref = useRef();
  useMealDrag(ref, "tr.item", ms);
  return html`<div class="scroll" ref=${ref}><table class="wide">
    <thead><tr><th>${t("Alimento")}</th><th class="n">${t("Quantità")}</th>${MACROS.map((k) => html`<th class="n">${LETTER[k]}</th>`)}<th></th></tr></thead>
    ${ms.map((m) => html`<tbody data-meal=${m.id} key=${m.id}>
      <tr class="group"><td><span class="t">${mealTime(m)}</span>${cap(mealLabel(m.meal_type))}</td><td></td>${MACROS.map((k) => html`<td class="n">${fmtK(k, m.totals[k])}</td>`)}
        <td class="acts"><${MealTools} m=${m} /></td></tr>
      ${m.items.map((it) => html`<tr class="item" key=${it.id} data-item=${it.id}>
        <td class="name"><button class="plainbtn" onClick=${() => (editingItem.value = it.id)}>${it.name}</button>${it.kind === "supplement" ? html`<span class="tag">${t("integr.")}</span>` : ""}${it.brand ? html` <span class="muted">· ${it.brand}</span>` : ""}${aiTag(it)}</td>
        <td class="n"><${QtyInput} it=${it} /></td>${MACROS.map((k) => html`<td class="n">${fmtK(k, itemVal(it, k))}</td>`)}
        <td><span class="x"><${IconBtn} icon="x" kind="danger" tip=${t("Rimuovi")} onClick=${() => removeItem(it)} /></span></td></tr>`)}</tbody>`)}
      <tbody><tr class="total"><td>${t("Totale")}</td><td></td>${MACROS.map((k) => html`<td class="n ${totals[k] > g[k] && k !== "fiber" && k !== "protein" ? "over" : ""}">${fmtK(k, totals[k])}</td>`)}<td></td></tr>
      <tr class="goal"><td>${g.allDef ? t("Obiettivo (predefinito)") : t("Obiettivo")}</td><td></td>${MACROS.map((k) => html`<td class="n">${n0(g[k])}</td>`)}<td></td></tr>
    </tbody></table></div>
    <div class="hintline">${t("Clic su una quantità per cambiarla")} · <span class="key">↑</span> <span class="key">↓</span> ${t("a passi, con")} <span class="key">⇧</span> ${t("più grandi")} · ${t("clic sul nome per nome, valori e altre azioni")} · ${t("trascina una riga su un altro pasto per spostarla")} · <span class="key">/</span> ${t("barra in alto")}</div>`;
}
function TimelineView({ ms }) {
  const ref = useRef();
  useMealDrag(ref, ".food", ms);
  // inside .scroll like the table: on a phone, if a meal is wider than the screen, it scrolls horizontally
  return html`<div class="scroll"><div class="timeline" ref=${ref}>${ms.map((m) => { const tot = m.totals, kc = tot.protein * 4 + tot.carbs * 4 + tot.fat * 9 || 1; return html`
    <div class="node" key=${m.id}><span class="time">${mealTime(m)}</span><div class="meal" data-meal=${m.id}>
      <div class="meal-head"><h3>${mealLabel(m.meal_type)}</h3><span class="k"><b>${n0(tot.calories)}</b> kcal</span><${MealTools} m=${m} /></div>
      ${m.raw_text && html`<div class="quote">«${m.raw_text}»</div>`}
      ${m.items.map((it) => html`<button class="food" key=${it.id} data-item=${it.id} onClick=${() => (editingItem.value = it.id)}>
        <span>${it.name}${it.kind === "supplement" ? html`<span class="tag">${t("integr.")}</span>` : ""}${aiTag(it)}</span><span class="q">${qtyLabel(it)}</span>
        <span class="k">${it.kind === "supplement" ? "" : `${n0(itemVal(it, "calories"))} kcal`}</span></button>`)}
      <div class="mini" aria-hidden="true"><span style="flex-grow:${(tot.protein * 4) / kc};background:var(--m-protein)"></span>
        <span style="flex-grow:${(tot.carbs * 4) / kc};background:var(--m-carbs)"></span><span style="flex-grow:${(tot.fat * 9) / kc};background:var(--m-fat)"></span></div>
    </div></div>`; })}</div></div>`;
}
const ViewSwitch = () => html`<div class="seg" role="group" aria-label=${t("Vista")}>
  <button aria-pressed=${view.value === "timeline"} onClick=${() => { view.value = "timeline"; ls.set("foodView", "timeline"); }}><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="3" cy="3" r="2" fill="currentColor"/><circle cx="3" cy="11" r="2" fill="currentColor"/><path d="M3 3v8M7 3h6M7 11h6" stroke="currentColor" stroke-width="1.5"/></svg>${t("Timeline")}</button>
  <button aria-pressed=${view.value === "table"} onClick=${() => { view.value = "table"; ls.set("foodView", "table"); }}><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M1 2.5h12M1 7h12M1 11.5h12M5 1v12" stroke="currentColor" stroke-width="1.5" fill="none"/></svg>${t("Tabella")}</button></div>`;

function DayPanel() {
  const ms = dayMeals(), d = day.value, g = goals.value;
  const totals = sumVals(ms.flatMap((m) => m.items)), n = ms.reduce((s, m) => s + m.items.length, 0);
  return html`<${Panel} title=${html`${dayName(d)}${d >= addDays(todayKey(), -1) ? html` <small>${F.long.format(dateOf(d))}</small>` : ""}`}
      right=${html`<span class="right mono">${tn(ms.length, "{n} pasto", "{n} pasti")} · ${tn(n, "{n} alimento", "{n} alimenti")}</span><${ViewSwitch} />`}>
    ${!ms.length ? html`<div class="empty">${t("Nessun pasto registrato in questo giorno.")}<br />${t("Scrivilo nella barra in alto o usa Aggiungi veloce.")}</div>`
      : view.value === "table" ? html`<${TableView} ms=${ms} totals=${totals} g=${g} />` : html`<${TimelineView} ms=${ms} />`}<//>`;
}
function DayCard() {
  const d = day.value, g = goals.value, tot = sumVals(dayMeals().flatMap((m) => m.items)), left = g.calories - tot.calories, today = todayKey();
  const salt = saltOf(dayMeals().flatMap((m) => m.items));
  const title = d === today ? t("Calorie di oggi") : d === addDays(today, -1) ? t("Calorie di ieri") : t("Calorie del {day}", { day: short(d) });
  return html`<section class="panel">
    <div class="daynav"><button class="arrow" onClick=${() => (day.value = addDays(d, -1))} aria-label=${t("Giorno prima")} title=${t("Giorno prima")}>‹</button>
      <span class="d">${dayName(d)}<small>${short(d)}</small></span>
      <button class="arrow" onClick=${() => (day.value = addDays(d, 1))} disabled=${d >= today} aria-label=${t("Giorno dopo")} title=${t("Giorno dopo")}>›</button></div>
    <div class="ring-box"><${Ring} value=${tot.calories} max=${g.calories} label=${n0(tot.calories)} sub="/ ${n0(g.calories)} kcal" color=${tot.calories > g.calories * 1.1 ? "var(--warn)" : "var(--accent)"} />
      <div class="big-side">${title}<b>${left >= 0 ? `−${n0(left)}` : `+${n0(-left)}`} kcal</b><span class="muted small">${left >= 0 ? t("per arrivare all'obiettivo") : t("oltre l'obiettivo")}</span></div></div>
    <div class="meters">${["protein", "carbs", "fat", "fiber"].map((k) => html`<${Meter} label=${LABEL[k]} value=${tot[k]} max=${g[k]} color="var(--m-${k})" text=${html`<b>${n0(tot[k])}</b> / ${n0(g[k])} g`} />`)}
      ${salt.known > 0 && html`<a class="meter-link" href="#/food/stats/nutrients"><${Meter} label=${t("Sale")} value=${salt.total} extra=${salt.estimated} max=${5} color=${salt.total + salt.estimated > 5 ? "var(--warn)" : "var(--accent)"} text=${html`${salt.known < salt.foods ? "≥ " : salt.estimated ? "≈ " : ""}<b>${n1(salt.total + salt.estimated)}</b> / 5 g`} /></a>`}</div>
    <div class="foot"><span>${g.allDef ? `${t("Obiettivi predefiniti")} · ${GOAL_TYPES[g.type] || g.type}` : `${GOAL_TYPES[g.type] || g.type} · ${MACROS.some((k) => g.isDef[k]) ? t("obiettivi personali, gli altri della dieta sana") : t("obiettivi personali")}`}</span>
      <button class="btn sm" onClick=${() => (goalsOpen.value = true)}>${t("Modifica obiettivi")}</button></div></section>`;
}
// ---------- proposals from an AI assistant (MCP): nothing is logged until approved here ----------
function Proposals() {
  const [tick, setTick] = useState(0);
  useEffect(() => { const id = setInterval(() => setTick((x) => x + 1), 20000); return () => clearInterval(id); }, []);
  const r = useApi(`/api/proposals?t=${tick}`, { keep: true }), list = r.data?.proposals || [];
  if (!list.length) return null;
  const decide = async (p, approve) => {
    try {
      const out = await send("POST", `/api/proposals/${p.id}`, { approve });
      if (out.status === "failed") fail(t("Proposta non applicata"), out.result?.error || "");
      else notify(approve ? t("Proposta applicata") : t("Proposta rifiutata"));
    } catch (e) { fail(t("Decisione non salvata"), e); }
  };
  return html`<${Panel} cls="proposals" title=${html`${t("Proposte dell'assistente")} <small>(${list.length})</small>`}>
    <p class="note" style="padding:8px 12px 0">${t("Un assistente IA collegato via MCP propone queste modifiche: non sono ancora registrate.")}</p>
    ${list.map((p) => html`<div class="proposal" key=${p.id}><div><b>${p.title}</b>${p.details.length > 0 && html`<ul>${p.details.map((d) => html`<li>${d}</li>`)}</ul>`}</div>
      <div class="actions">${p.tool === "save_meal_plan" && html`<a class="btn sm" href=${`#/food/plan?day=${p.first_day}`}>${t("Vedi il piano")}</a>`}<button class="btn sm" onClick=${() => decide(p, false)}>${t("Rifiuta")}</button><button class="btn sm primary" onClick=${() => decide(p, true)}>${t("Approva")}</button></div></div>`)}<//>`;
}

// ---------- water: +250 / +500 ml, total of the day against the goal, undo ----------
function WaterCard() {
  const d = day.value, r = useApi(`/api/water?date=${d}`), w = r.data;
  const at = () => (d === todayKey() ? null : `${d}T12:00`);
  const add = async (ml) => { try { await send("POST", "/api/water", { ml, at: at() }); } catch (e) { fail(t("Acqua non salvata"), e); } };
  const undo = async () => { const last = w?.entries[w.entries.length - 1]; if (!last) return; try { await send("DELETE", `/api/water/${last.id}`); notify(t("Tolti {ml} ml", { ml: last.ml })); } catch (e) { fail(t("Non tolto"), e); } };
  return html`<${Panel} title=${t("Acqua")} right=${html`<span class="right mono">${w ? `${n0(w.total_ml)} / ${n0(w.goal_ml)} ml` : ""}</span>`}><div class="pad water">
    <${Meter} label="" cols="0 1fr auto" value=${w?.total_ml || 0} max=${w?.goal_ml || 2000} color="var(--water, #3b82f6)" text=${html`<b>${n1((w?.total_ml || 0) / 1000)}</b> / ${n1((w?.goal_ml || 2000) / 1000)} L`} />
    <div class="water-btns"><button class="btn sm" id="water-250" onClick=${() => add(250)}>+ 250 ml</button><button class="btn sm" id="water-500" onClick=${() => add(500)}>+ 500 ml</button>
      <span style="flex:1"></span><button class="btn sm" disabled=${!w?.entries.length} onClick=${undo} title=${t("Togli l'ultima")}>${t("Annulla")}</button></div>
  </div><//>`;
}
function Quick() {
  const supps = supplements.value, fds = foods.value, d = day.value;
  const taken = new Map();
  for (const m of dayMeals()) for (const i of m.items) if (i.kind === "supplement") { const c = supps.find((s) => i.ref_id === `catalog:${s.id}` || s.name.toLowerCase() === i.name.toLowerCase()); if (c) taken.set(c.id, (taken.get(c.id) || 0) + 1); }
  const chips = (list, isSupp) => html`<div class="chips">
    ${list.slice(0, MAX_CHIPS).map((c) => { const k = isSupp ? taken.get(c.id) : 0; return html`<button class="chip ${k ? "taken" : ""}" onClick=${() => logCatalog(c, d)}
      title=${k ? t("Già preso: registra un'altra dose") : t("Registra {name}", { name: c.name })}>+ ${c.name}${c.default_amount ? html` <span class="d">${n1(c.default_amount)} ${unitLabel(c.default_unit)}</span>` : ""}${k ? html`<span class="ok">✓${k > 1 ? k : ""}</span>` : ""}</button>`; })}
    ${list.length > MAX_CHIPS && html`<a class="chip all" href=${isSupp ? "#/food/saved/supplements" : "#/food/saved/foods"}>${t("Tutti ({n})", { n: list.length })} →</a>`}
    ${!list.length && html`<span class="muted small">${t("Ancora nessuno: aggiungili in")} <a href=${isSupp ? "#/food/saved/supplements" : "#/food/saved/foods"}>${t("I miei pasti")}</a>.</span>`}</div>`;
  return html`<${Panel} title=${t("Aggiungi veloce")} right=${html`<span class="right">${d === todayKey() ? "" : t("su {day}", { day: dayName(d).toLowerCase() })}</span>`}><div class="quick">
    <div><div class="lab-up">${t("Integratori")}</div>${chips(supps, true)}</div><div><div class="lab-up">${t("Alimenti")}</div>${chips(fds, false)}</div></div><//>`;
}

export function MealLog() {
  useEffect(() => { loadFood().catch((e) => fail(t("Pasti non caricati"), e)); }, []);
  if (!meals.value) return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food" /><${Loading} />`;
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food" /><${Proposals} /><${Cmd} /><${PlannedToday} day=${day.value} />
    <div class="cols"><div class="stack"><${DayPanel} /></div><aside class="side first"><${DayCard} /><${WaterCard} /><${Quick} /></aside></div><${FoodOverlays} />`;
}
