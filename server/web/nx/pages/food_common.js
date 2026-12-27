// Meals: shared store (Log, My meals, Insights) and common dialogs.
import { html, signal, computed, effect, batch, useState, useEffect, ls, todayKey, addDays, dateOf, cap, n0, n1, n2, short, localInput,
  getJson, authFetch, authJson, send, invalidate, version, appConfig, getToken, readNdjson, notify, fail, later, ask,
  Dialog, Sheet, IconBtn, Icon, Kv, t, tn, mealLabel, unitLabel } from "../lib.js";

export const MACROS = ["calories", "protein", "carbs", "fat", "fiber"];
export const LABEL = { calories: t("Calorie"), protein: t("Proteine"), carbs: t("Carboidrati"), fat: t("Grassi"), fiber: t("Fibre") };
// one-letter column headers
export const LETTER = { calories: "kcal", protein: t("P"), carbs: t("C"), fat: t("G"), fiber: t("F") };
export const UNIT = { calories: "kcal", protein: "g", carbs: "g", fat: "g", fiber: "g" };
export const MEAL_TYPES = ["colazione", "spuntino mattina", "pranzo", "spuntino pomeriggio", "cena", "spuntino sera"];
export const fmtK = (k, v) => (k === "calories" ? n0(v) : n1(v));
// default goals for an average adult (EU reference intakes, EFSA fiber): they apply where the user set no value
export const DEFAULT_GOALS = { calories: 2000, protein: 50, carbs: 260, fat: 70, fiber: 25 };

// ---------- nutrients beyond the macros: declared values, and AI estimates kept apart (server/app/food/estimates.py) ----------
// [key, unit, label]; the first three are on nearly every label
export const NUTRIENTS = [["salt", "g", t("Sale")], ["sugars", "g", t("Zuccheri")], ["saturated_fat", "g", t("Grassi saturi")],
  ["calcium", "mg", t("Calcio")], ["iron", "mg", t("Ferro")], ["magnesium", "mg", t("Magnesio")], ["potassium", "mg", t("Potassio")], ["phosphorus", "mg", t("Fosforo")], ["zinc", "mg", t("Zinco")],
  ["selenium", "µg", t("Selenio")], ["iodine", "µg", t("Iodio")], ["copper", "mg", t("Rame")], ["manganese", "mg", t("Manganese")], ["vitamin_a", "µg", t("Vitamina A")], ["vitamin_b1", "mg", t("Vitamina B1")],
  ["vitamin_b2", "mg", t("Vitamina B2")], ["vitamin_b3", "mg", t("Vitamina B3")], ["vitamin_b5", "mg", t("Vitamina B5")], ["vitamin_b6", "mg", t("Vitamina B6")], ["vitamin_b9", "µg", t("Folati (B9)")],
  ["vitamin_b12", "µg", t("Vitamina B12")], ["vitamin_c", "mg", t("Vitamina C")], ["vitamin_d", "µg", t("Vitamina D")], ["vitamin_e", "mg", t("Vitamina E")], ["vitamin_k", "µg", t("Vitamina K")]];
const NUT = Object.fromEntries(NUTRIENTS.map(([k, unit, label]) => [k, { unit, label }]));
export const nutLabel = (k) => NUT[k].label;
export const nutFmt = (k, v) => `${v && v < 1 ? n2(v) : v < 100 ? n1(v) : n0(v)} ${NUT[k].unit}`;
export function saltOf(items) {
  const foods = items.filter((i) => i.kind === "food"), has = items.filter((i) => i.base_nutrients?.salt != null), est = foods.filter((i) => i.base_nutrients?.salt == null && i.est_nutrients?.salt != null);
  const sum = (list, k) => list.reduce((s, i) => s + (i[k].salt * (i.amount_g || 0)) / 100, 0);
  return { total: sum(has, "base_nutrients"), estimated: sum(est, "est_nutrients"), known: has.length + est.length, foods: foods.length };
}
// inputs per 100 g; value = { salt: 1.2, ... }, empty = not declared
export function NutrientFields({ value, onChange }) {
  const field = ([k, unit, label]) => html`<label class="small muted">${label} (${unit})<input class="field numin" style="width:100%" id="nut-${k}" type="number" min="0" step="any" value=${value[k] ?? ""}
    onInput=${(e) => onChange({ ...value, [k]: e.target.value === "" ? null : Number(e.target.value) })} /></label>`;
  return html`<div class="f5">${NUTRIENTS.slice(0, 3).map(field)}</div>
    <details class="nut-more"><summary>${t("Vitamine e minerali")}</summary><div class="f5">${NUTRIENTS.slice(3).map(field)}</div></details>`;
}
// what the label declares and what the AI estimated, per 100 g and for the logged amount
function NutrientTable({ it }) {
  const rows = NUTRIENTS.map(([k, , label]) => { const v = it.base_nutrients?.[k]; return [k, label, v ?? it.est_nutrients?.[k], v == null]; }).filter(([, , v]) => v != null), guessed = rows.some(([, , , est]) => est);
  if (!rows.length) return html`<p class="note">${t("Per questo alimento non è dichiarato nessun altro valore.")}</p>`;
  return html`<table class="nut-table"><thead><tr><th></th><th class="n">${t("per 100 g")}</th><th class="n">${n0(it.amount_g)} g</th></tr></thead>
    <tbody>${rows.map(([k, label, v, est]) => html`<tr class=${est ? "guess" : ""}><td>${label}${est ? html` <span class="tag est">${t("stimato")}</span>` : ""}</td><td class="n">${nutFmt(k, v)}</td><td class="n">${nutFmt(k, (v * it.amount_g) / 100)}</td></tr>`)}</tbody></table>
    <p class="note">${/^\d{8,14}$/.test(it.ref_id || "") ? t("Fonte: etichetta, da Open Food Facts.") : it.source === "db" ? t("Fonte: tabelle USDA.") : ""} ${guessed ? t("I valori «stimato» sono stime dell'IA: se hai l'etichetta, correggili.") : t("Quello che manca non è dichiarato.")}</p>`;
}

// ---------- values of an item ----------
export const gPerUnit = (it) => (it.amount ? it.amount_g / it.amount : 0);
export const gramsFor = (it, amount) => (it.unit === "g" ? amount : it.unit === "mg" ? amount / 1000 : amount * (it.g_per_unit ?? gPerUnit(it)));
export const itemVal = (it, k) => ((it[`base_${k}_100g`] || 0) * (it.amount_g || 0)) / 100;
export const itemVals = (it) => Object.fromEntries(MACROS.map((k) => [k, itemVal(it, k)]));
export const sumVals = (items) => Object.fromEntries(MACROS.map((k) => [k, items.reduce((a, it) => a + itemVal(it, k), 0)]));
export const qty = (amount, unit) => `${n1(amount)} ${unitLabel(unit)}`;
export const qtyLabel = (i) => `${qty(i.amount, i.unit)}${i.unit !== "g" && i.amount_g && i.kind !== "supplement" ? ` (≈${n0(i.amount_g)} g)` : ""}`;
export const guessMealType = (d = new Date()) => { const h = d.getHours() + d.getMinutes() / 60; return h < 5 ? "spuntino sera" : h < 10 ? "colazione" : h < 12 ? "spuntino mattina" : h < 15 ? "pranzo" : h < 19 ? "spuntino pomeriggio" : h < 22 ? "cena" : "spuntino sera"; };
export const mealDay = (m) => m.local_time.slice(0, 10);
export const mealTime = (m) => m.local_time.slice(11, 16);

// AI analysis result → item to save
export function draftItem(f) {
  const amount = Number(f.amount) || 0, amountG = Number(f.amount_g) || 0;
  return { kind: f.kind === "supplement" ? "supplement" : "food", source: f.source || "db", ref_id: f.ref_id ?? null,
    name: f.name || "?", brand: f.brand || null, amount, unit: f.unit || "g", amount_g: amountG,
    estimated_amount: !!f.estimated_amount, food_group: f.food_group || "", g_per_unit: amount ? amountG / amount : 0, est_nutrients: f.est_nutrients || null,
    ...Object.fromEntries(MACROS.map((m) => [`base_${m}_100g`, Number(f[`base_${m}_100g`]) || 0])) };
}
// grams of a catalog unit: g/ml/mg from the name, the others from the notes («1 capsula ≈ 1 g»)
export function unitGrams(unit, notes) {
  const u = (unit || "g").trim().toLowerCase();
  if (u === "g" || u === "ml") return 1;
  if (u === "mg") return 0.001;
  if (u === "mcg" || u === "µg" || u === "microgrammi") return 0.000001;
  const m = /1\s*[^\d≈=]*?(?:≈|=|~)\s*(\d+(?:[.,]\d+)?)\s*(mg|g)\b/i.exec(notes || "");
  if (!m) return 0;
  const v = Number(m[1].replace(",", "."));
  return m[2].toLowerCase() === "mg" ? v / 1000 : v;
}
// search result (catalog or DB) → item
export function rowToItem(r) {
  const isCat = r.source === "catalog", unit = isCat ? r.default_unit || "g" : "g";
  const amount = isCat && r.default_amount ? r.default_amount : unit === "g" ? 100 : 1, gpu = unitGrams(unit, r.notes);
  return { kind: r.kind === "supplement" ? "supplement" : "food", source: r.source || "db", ref_id: r.id ?? null, name: r.name, brand: r.brand || null,
    amount, unit, amount_g: amount * gpu, estimated_amount: false, g_per_unit: gpu, food_group: r.food_group || "",
    ...Object.fromEntries(MACROS.map((m) => [`base_${m}_100g`, Number(r[`${m}_100g`]) || 0])) };
}
// item not found in the database: calories and macros estimated by the AI
export const aiTag = (it) => (it.source === "ai" ? html`<span class="tag est" title=${t("Alimento non trovato nel database né nel catalogo: calorie e macro stimati dall'IA")}>${t("stimato")}</span>` : "");
export const setAmount = (it, amount) => { const a = Math.max(0, amount); const g = gramsFor(it, a); return { ...it, amount: a, amount_g: g, estimated_amount: it.unit === "g" ? false : it.estimated_amount }; };
export const cleanItem = ({ g_per_unit, id, calories, protein, carbs, fat, fiber, ...it }) => it;

// ---------- store ----------
export const meals = signal(null);      // latest meals (with items)
export const daily = signal(null);      // totals per day, 90 days
export const catalog = signal(null);    // { items, taken_today }
export const goalsData = signal(null);  // /api/food/goals
export const cfg = signal(null);
let loaded = false, loading = null;
export async function loadFood() {
  loading ||= Promise.all([getJson("/api/meals?limit=400"), getJson("/api/meals/daily?days=90"), getJson("/api/food/catalog"), getJson("/api/food/goals?days=7"), appConfig()])
    .then(([m, d, c, g, k]) => { batch(() => { meals.value = m.meals; daily.value = d.days; catalog.value = c; goalsData.value = g; cfg.value = k; }); loaded = true; })
    .finally(() => { loading = null; });
  return loading;
}
// after every write (from another page or device) the data reloads, if it was already read
let lastV = version.peek();
effect(() => { const v = version.value; if (v !== lastV) { lastV = v; if (loaded) loadFood().catch(() => {}); } });

// goals arrive complete from the server: unset macros share the kcal left over (insights.fill_targets)
export const GOAL_TYPES = { healthy: t("Dieta sana (default)"), cut: t("Dimagrire"), maintain: t("Mantenere il peso"), bulk: t("Mettere su massa") };
export const goals = computed(() => {
  const gd = goalsData.value, tg = gd?.targets || {}, defs = gd?.defaults || {};
  const kcal = tg.calories || DEFAULT_GOALS.calories, r = kcal / DEFAULT_GOALS.calories;
  const out = {}, isDef = {};
  for (const k of MACROS) { out[k] = tg[k] || (k === "calories" ? kcal : Math.round(DEFAULT_GOALS[k] * r)); isDef[k] = gd?.defaults ? !!defs[k] : !tg[k]; }
  return { ...out, isDef, allDef: MACROS.every((k) => isDef[k]), type: gd?.goals?.goal || "healthy" };
});
export const supplements = computed(() => (catalog.value?.items || []).filter((c) => c.kind === "supplement"));
export const foods = computed(() => (catalog.value?.items || []).filter((c) => c.kind !== "supplement"));
// item already in the catalog: logged from the catalog, or with the same name and type
export const inCatalog = (i) => (catalog.value?.items || []).some((c) => i.ref_id === `catalog:${c.id}` || (c.kind === i.kind && c.name.trim().toLowerCase() === i.name.trim().toLowerCase()));

// immediate local edit of an item (the page updates right away), then the server
export function patchItemLocal(id, fn) {
  meals.value = meals.value.map((m) => (m.items.some((i) => i.id === id) ? withTotals({ ...m, items: m.items.map((i) => (i.id === id ? fn(i) : i)) }) : m));
}
const withTotals = (m) => ({ ...m, totals: sumVals(m.items) });
export async function saveItem(it, body) {
  try { await send("PATCH", `/api/meal-items/${it.id}`, body); } catch (e) { fail(t("Modifica non salvata"), e); invalidate(); }
}
// moves an item to another meal: right away in the page, then the server (if the source meal is left empty it disappears)
export async function moveItem(itemId, mealId) {
  const old = meals.value, it = old.flatMap((m) => m.items).find((i) => i.id === itemId);
  if (!it) return;
  meals.value = old.map((m) => (m.id === mealId ? withTotals({ ...m, items: [...m.items, it] }) : m.items.some((i) => i.id === itemId) ? withTotals({ ...m, items: m.items.filter((i) => i.id !== itemId) }) : m)).filter((m) => m.items.length);
  try { await send("POST", `/api/meal-items/${itemId}/move`, { meal_id: mealId }); }
  catch (e) { meals.value = old; fail(t("Non spostato"), e); }
}
export function removeItem(it) {
  const old = meals.value;
  later(t("{name} rimosso", { name: it.name }), {
    apply: () => { meals.value = old.map((m) => withTotals({ ...m, items: m.items.filter((i) => i.id !== it.id) })).filter((m) => m.items.length); },
    revert: () => { meals.value = old; },
    commit: () => authFetch(`/api/meal-items/${it.id}`, { method: "DELETE" }),
  });
}
export function removeMeal(m) {
  const old = meals.value;
  later(t("{meal} delle {time} eliminato", { meal: cap(mealLabel(m.meal_type)), time: mealTime(m) }), {
    apply: () => { meals.value = old.filter((x) => x.id !== m.id); },
    revert: () => { meals.value = old; },
    commit: () => authFetch(`/api/meals/${m.id}`, { method: "DELETE" }),
  });
}
// logging from catalog, saved meal or history item: the server merges into that day's meal of the same type
export async function logAndReport(path, body, what) {
  const out = await send("POST", path, body);
  const at = out.meal.local_time || out.meal.eaten_at;
  notify(`${what}: ${out.created ? t("nuovo pasto") : t("aggiunto al pasto")} ${mealLabel(out.meal.meal_type)}, ${short(at.slice(0, 10))} ${at.slice(11, 16)}`);
  return out;
}

// ---------- «where to log» dialog ----------
export const logState = signal(null);
// opens the dialog and resolves with { day, meal_type, time, amount | factor } or null
export const logDialog = (opts) => new Promise((resolve) => { logState.value = { ...opts, resolve }; });
export function LogDialog() {
  const s = logState.value;
  const [f, setF] = useState(null);
  useEffect(() => { setF(s ? { meal_type: s.mealType || guessMealType(), day: s.day || todayKey(), time: "", amount: s.amount ?? "", factor: 1 } : null); }, [s]);
  if (!s || !f) return null;
  const close = (v) => { logState.value = null; s.resolve(v); };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = () => { const b = { day: f.day || null, meal_type: f.meal_type, time: f.time || null }; if (s.amount !== undefined) b.amount = Number(f.amount) || null; if (s.factor) b.factor = Number(f.factor) || 1; close(b); };
  return html`<${Dialog} title=${s.title} onClose=${() => close(null)} onSubmit=${submit}>
    <label>${t("Pasto")} <select class="field" id="lg-type" value=${f.meal_type} onChange=${set("meal_type")}>${MEAL_TYPES.map((x) => html`<option value=${x}>${mealLabel(x)}</option>`)}</select></label>
    <div class="f2"><label>${t("Giorno")} <input class="field" id="lg-day" type="date" value=${f.day} onChange=${set("day")} required /></label>
      <label>${t("Ora")} <input class="field" id="lg-time" type="time" value=${f.time} onChange=${set("time")} /></label></div>
    <p class="note">${t("Senza ora: l'orario tipico del pasto. Se quel giorno c'è già un pasto dello stesso tipo, si aggiunge a quello.")}</p>
    ${s.amount !== undefined && html`<label>${t("Quantità")} <span style="display:flex;gap:6px;align-items:center"><input class="field numin" id="lg-amt" type="number" min="0" step="any" value=${f.amount} onInput=${set("amount")} required style="width:120px" /> <span class="mono">${unitLabel(s.unit || "")}</span></span></label>`}
    ${s.factor && html`<label>${t("Porzione")} <select class="field" id="lg-factor" value=${f.factor} onChange=${set("factor")}>
      ${[[0.5, t("metà")], [1, t("normale")], [1.5, t("una volta e mezza")], [2, t("doppia")]].map(([v, l]) => html`<option value=${v}>${l}</option>`)}</select></label>
      ${s.items && html`<p class="note">${s.items.map((i) => `${i.name} ${qty(i.amount * f.factor, i.unit)}`).join(" · ")}</p>`}`}
    <div class="actions"><button type="button" class="btn" onClick=${() => close(null)}>${t("Annulla")}</button><button class="btn primary">${t("Registra")}</button></div><//>`;
}
export async function logCatalog(c, day) {
  const where = await logDialog({ title: t("Registra {name}", { name: c.name }), amount: c.default_amount || (c.default_unit === "g" ? 100 : ""), unit: c.default_unit, day });
  if (!where) return;
  try { await logAndReport(`/api/food/catalog/${c.id}/apply`, where, c.name); } catch (e) { fail(t("Registrazione non riuscita"), e); }
}

// ---------- goals ----------
export const goalsOpen = signal(false);
export function GoalsDialog() {
  const open = goalsOpen.value;
  const [f, setF] = useState({});
  useEffect(() => { if (open) setF({ goal: "healthy", ...(goalsData.value?.goals || {}) }); }, [open]);
  if (!open) return null;
  const g = goals.value, w = goalsData.value?.weight_kg;
  const close = () => (goalsOpen.value = false);
  const num = (k, label, step, ph) => html`<label>${label}<input class="field" id="g-${k}" type="number" step=${step} value=${f[k] ?? ""} placeholder=${ph}
    onInput=${(e) => setF({ ...f, [k]: e.target.value === "" ? null : Number(e.target.value) })} /></label>`;
  const save = async () => {
    const body = { goal: f.goal || "healthy" };
    for (const k of ["target_rate_pct", "calories", "protein_g_per_kg", "protein_g", "carbs_g", "fat_g", "fiber_g"]) if (f[k] != null && f[k] !== "") body[k] = Number(f[k]);
    try { await send("PUT", "/api/food/goals", body); close(); notify(t("Obiettivi aggiornati")); } catch (e) { fail(t("Obiettivi non salvati"), e); }
  };
  return html`<${Dialog} title=${t("Obiettivi nutrizionali")} onClose=${close} onSubmit=${save}>
    <label>${t("Obiettivo")} <select class="field" id="g-goal" value=${f.goal || "healthy"} onChange=${(e) => setF({ ...f, goal: e.target.value })}>
      ${Object.entries(GOAL_TYPES).map(([k, l]) => html`<option value=${k}>${l}</option>`)}</select></label>
    ${num("target_rate_pct", t("Variazione di peso voluta, % del peso a settimana (vuoto = tipica)"), 0.05, t("es. −0,5"))}
    ${num("calories", t("Calorie al giorno (kcal)"), 50, t("predefinito {n}", { n: DEFAULT_GOALS.calories }))}
    <div class="f2">${num("protein_g_per_kg", w ? t("Proteine g/kg (peso {w} kg)", { w: n1(w) }) : t("Proteine g/kg (imposta il peso in Impostazioni)"), 0.1, t("es. 1,8"))}${num("protein_g", t("…oppure g fissi"), 5, `${g.protein}`)}</div>
    <div class="f2">${num("carbs_g", t("Carboidrati (g)"), 5, `${g.carbs}`)}${num("fat_g", t("Grassi (g)"), 5, `${g.fat}`)}</div>
    ${num("fiber_g", t("Fibre (g)"), 1, `${g.fiber}`)}
    <p class="note">${t("Senza niente di impostato valgono i valori della dieta sana per un adulto medio (riferimenti UE: 2000 kcal, proteine 50 g, carboidrati 260 g, grassi 70 g, fibre 25 g). Se imposti le calorie o alcuni macro, quelli lasciati vuoti si dividono le kcal che avanzano, così proteine, carboidrati e grassi sommano sempre alle calorie. Se indichi i g/kg, valgono quelli. Con «Dieta sana» il punteggio non conta le calorie predefinite, che non sono il tuo fabbisogno.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${() => setF({ goal: f.goal || "healthy" })}>${t("Svuota i campi")}</button><span style="flex:1"></span>
      <button type="button" class="btn" onClick=${close}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`;
}

// ---------- adding foods: search in the catalog/DB or a sentence analyzed by the AI ----------
export function AddItems({ onAdd }) {
  const [q, setQ] = useState(""), [results, setResults] = useState([]), [steps, setSteps] = useState(null), [busy, setBusy] = useState(false);
  const search = async () => {
    const s = q.trim(); if (s.length < 2) return;
    setBusy(true);
    try { const r = await authJson(`/api/food/search?q=${encodeURIComponent(s)}`); setResults(r.results.slice(0, 10)); if (!r.results.length) notify(t("Nessun risultato")); }
    catch (e) { fail(t("Ricerca non riuscita"), e); } finally { setBusy(false); }
  };
  const phrase = async () => {
    const text = q.trim(); if (text.length < 3) return;
    setBusy(true); setSteps([]);
    let found = null, failed = null;
    try {
      const r = await authFetch("/api/food/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: text }) });
      await readNdjson(r, (ev) => { if (ev.type === "step") setSteps((x) => [...(x || []), ev]); else if (ev.type === "error") failed = ev.detail; else if (ev.type === "result") found = ev.foods; });
    } catch (e) { failed = e.message; }
    setBusy(false);
    if (found?.length) { onAdd(found.map(draftItem)); setSteps(null); setQ(""); }
    else setSteps((x) => [...(x || []), { icon: "❌", text: failed || t("Nessun alimento riconosciuto"), level: "error" }]);
  };
  return html`<div style="display:grid;grid-template-columns:minmax(0,1fr);gap:8px">
    <div style="display:flex;gap:8px;flex-wrap:wrap"><input class="field" style="flex:1;min-width:200px" value=${q} onInput=${(e) => setQ(e.target.value)}
        onKeyDown=${(e) => { if (e.key === "Enter") { e.preventDefault(); search(); } }} placeholder=${t("Cerca un alimento (es. yogurt greco) o scrivi una frase con le quantità")} aria-label=${t("Cerca")} />
      <button type="button" class="btn" disabled=${busy} onClick=${search}>${t("Cerca")}</button>
      <button type="button" class="btn" disabled=${busy || !cfg.value?.food_enabled} onClick=${phrase} title=${t("Descrivi gli alimenti con una frase: l'IA li trova e calcola le quantità")}>✨ ${t("Frase")}</button></div>
    ${steps && html`<${Steps} steps=${steps} running=${busy} />`}
    ${results.length > 0 && html`<div class="results">${results.map((r) => html`<button type="button" onClick=${() => { onAdd([rowToItem(r)]); setResults([]); setQ(""); }}>
      <b>${r.name}</b>${r.brand ? ` · ${r.brand}` : ""} <small>${r.source === "catalog" ? `${t("i miei alimenti")} · ` : ""}${n0(r.calories_100g)} kcal/100 g · ${t("P")} ${n1(r.protein_100g)}</small></button>`)}</div>`}
  </div>`;
}
export const Steps = ({ steps, running }) => html`<div class="log ${running ? "running" : ""}">${steps.map((s) => html`<div class=${s.level === "error" ? "err" : ""}><span class="t">${s.t != null ? `+${Number(s.t).toFixed(1)}s ` : ""}</span>${s.icon || ""} ${s.text}</div>`)}</div>`;

// editable table of items (analysis draft, saved meal, new items of a meal)
export function ItemsTable({ items, onChange, macros = MACROS }) {
  const tot = sumVals(items);
  // on phones the rows become small cards (app.css, table.items-t): name, amount, then the values on one line
  return html`<div class="scroll"><table class="wide items-t">
    <thead><tr><th>${t("Alimento")}</th><th class="n">${t("Quantità")}</th>${macros.map((k) => html`<th class="n">${LETTER[k]}</th>`)}<th></th></tr></thead>
    <tbody>${items.map((it, i) => html`<tr key=${i}>
      <td class="name">${it.name}${it.brand ? html` <span class="muted">· ${it.brand}</span>` : ""}${it.kind === "supplement" ? html`<span class="tag">${t("integr.")}</span>` : ""}${it.kind === "water" ? html`<span class="tag" title=${t("Salvata come acqua, non come alimento")}>${t("acqua")}</span>` : ""}${it.source === "catalog" ? html`<span class="tag acc">${t("i miei")}</span>` : ""}${aiTag(it)}</td>
      <td class="n qty"><input class="field numin" type="number" min="0" step="any" value=${it.amount} onChange=${(e) => onChange(items.map((x, j) => (j === i ? setAmount(x, Number(e.target.value) || 0) : x)))} aria-label=${t("Quantità di {name}", { name: it.name })} />
        <span class="muted mono"> ${unitLabel(it.unit)}</span>${it.unit !== "g" && it.unit !== "ml" && it.kind !== "supplement" && it.amount_g ? html` <small class="muted">≈${n0(it.amount_g)} g</small>` : ""}</td>
      ${macros.map((k) => html`<td class="n m" data-l=${LETTER[k]}>${fmtK(k, itemVal(it, k))}</td>`)}
      <td class="x"><${IconBtn} icon="x" kind="danger" tip=${t("Togli")} onClick=${() => onChange(items.filter((_, j) => j !== i))} /></td></tr>`)}</tbody>
    ${items.length > 0 && html`<tbody><tr class="total"><td class="name">${t("Totale")}</td><td class="qty"></td>${macros.map((k) => html`<td class="n m" data-l=${LETTER[k]}>${fmtK(k, tot[k])}</td>`)}<td class="x"></td></tr></tbody>`}
  </table></div>`;
}

// ---------- editing a meal: type, day and time, new items ----------
export const mealEdit = signal(null);
export function MealDialog() {
  const m = mealEdit.value;
  const [f, setF] = useState(null);
  useEffect(() => { setF(m ? { meal_type: m.meal_type || "", at: m.local_time.slice(0, 16), added: [] } : null); }, [m]);
  if (!m || !f) return null;
  const close = () => (mealEdit.value = null);
  const save = async () => {
    try {
      await send("PATCH", `/api/meals/${m.id}`, { eaten_at: f.at, meal_type: f.meal_type || null }, { refresh: !f.added.length });
      if (f.added.length) await send("POST", `/api/meals/${m.id}/items`, { items: f.added.map(cleanItem) });
      close(); notify(t("Pasto aggiornato"));
    } catch (e) { fail(t("Pasto non salvato"), e); }
  };
  return html`<${Dialog} wide title=${t("Modifica {meal}", { meal: mealLabel(m.meal_type) })} onClose=${close} onSubmit=${save}>
    <div class="f2"><label>${t("Pasto")} <select class="field" id="me-type" value=${f.meal_type} onChange=${(e) => setF({ ...f, meal_type: e.target.value })}><option value="">${t("(nessuno)")}</option>${MEAL_TYPES.map((x) => html`<option value=${x}>${mealLabel(x)}</option>`)}</select></label>
      <label>${t("Giorno e ora")} <input class="field" id="me-at" type="datetime-local" value=${f.at} onChange=${(e) => e.target.value && setF({ ...f, at: e.target.value })} required /></label></div>
    <div><div class="lab-up">${t("Aggiungi alimenti")}</div><${AddItems} onAdd=${(items) => setF((x) => ({ ...x, added: [...x.added, ...items] }))} /></div>
    ${f.added.length > 0 && html`<${ItemsTable} items=${f.added} onChange=${(added) => setF({ ...f, added })} />`}
    <p class="note">${t("Quantità, nome e valori di un alimento già nel pasto si cambiano toccandolo.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${close}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`;
}

// ---------- food panel: amount, name, values per 100 g and actions ----------
export const editingItem = signal(null);    // id of the open item
export function ItemSheet() {
  const id = editingItem.value;
  const all = meals.value || [];
  const it = id && all.flatMap((m) => m.items).find((i) => i.id === id);
  const [name, setName] = useState(""), [per, setPer] = useState(null), [openPer, setOpenPer] = useState(false), [openNut, setOpenNut] = useState(false), [nut, setNut] = useState(null);
  useEffect(() => { if (it) { setName(it.name); setPer(Object.fromEntries(MACROS.map((k) => [k, it[`base_${k}_100g`]]))); setOpenPer(false); setOpenNut(false); setNut(null); } }, [id]);
  if (!it || !per) return null;
  const close = () => (editingItem.value = null);
  const v = itemVals(it), max = it.unit === "pz" ? Math.max(6, it.amount * 2) : it.unit === "mg" ? Math.max(1000, it.amount * 2) : Math.max(300, it.amount * 2);
  const stepOf = it.unit === "pz" ? 0.5 : it.unit === "mg" ? 50 : it.amount >= 100 ? 10 : 5;
  const setAmt = (a) => { a = Math.max(0, Math.round(a * 10) / 10); patchItemLocal(it.id, (x) => setAmount(x, a)); clearTimeout(ItemSheet.t); ItemSheet.t = setTimeout(() => saveItem(it, { amount: a }), 500); };
  const saveName = () => { const n = name.trim(); if (n && n !== it.name) { patchItemLocal(it.id, (x) => ({ ...x, name: n })); saveItem(it, { name: n }); } };
  const savePer = () => { const body = Object.fromEntries(MACROS.map((k) => [`base_${k}_100g`, Number(per[k]) || 0])); patchItemLocal(it.id, (x) => ({ ...x, ...body })); saveItem(it, body); notify(t("Valori per 100 g aggiornati")); };
  const saveNut = () => { const v = Object.fromEntries(Object.entries(nut).filter(([, x]) => x != null)); patchItemLocal(it.id, (x) => ({ ...x, base_nutrients: v })); saveItem(it, { base_nutrients: v }); setNut(null); notify(t("Valori per 100 g aggiornati")); };
  // the logging form takes the place of the panel
  const logAgain = async () => { const x = it; close(); const where = await logDialog({ title: t("Registra {name}", { name: x.name }), amount: x.amount, unit: x.unit }); if (where) { try { await logAndReport(`/api/meals/items/${x.id}/log`, where, x.name); } catch (e) { fail(t("Registrazione non riuscita"), e); } } };
  // saves to the catalog with its current name; the panel stays open and the button becomes highlighted
  const toCatalog = async () => {
    try { await send("POST", `/api/meals/items/${it.id}/to-catalog`, { name: it.name }); notify(it.kind === "supplement" ? t("{name} tra i miei integratori", { name: it.name }) : t("{name} tra i miei alimenti", { name: it.name })); } catch (e) { fail(t("Non aggiunto"), e); }
  };
  return html`<${Sheet} key=${it.id} label=${t("Modifica {meal}", { meal: it.name })} onClose=${close} head=${html`<input class="sheet-name" id="sh-name" value=${name} onInput=${(e) => setName(e.target.value)} onBlur=${saveName} onKeyDown=${(e) => e.key === "Enter" && e.target.blur()} aria-label=${t("Nome")} />
      ${it.brand && html`<div class="muted small">${it.brand}</div>`}`}>
      <div class="amount"><button onClick=${() => setAmt(it.amount - stepOf)} aria-label=${t("Meno")}>−</button><span class="n">${n1(it.amount)}<small> ${unitLabel(it.unit)}</small></span>
        <button onClick=${() => setAmt(it.amount + stepOf)} aria-label=${t("Più")}>+</button></div>
      ${it.unit !== "g" && it.kind !== "supplement" && it.amount_g ? html`<div class="muted small" style="text-align:center">≈ ${n0(it.amount_g)} g</div>` : ""}
      <input id="sh-range" type="range" min="0" max=${max} step=${stepOf} value=${it.amount} onInput=${(e) => setAmt(Number(e.target.value))} aria-label=${t("Quantità")} />
      ${it.kind !== "supplement" && html`<div class="g5">${MACROS.map((k) => html`<div><b>${fmtK(k, v[k])}</b>${k === "calories" ? "kcal" : LABEL[k]}</div>`)}</div>`}
      ${it.kind !== "supplement" && html`<button class="linkbtn" onClick=${() => setOpenPer(!openPer)}>${openPer ? "▴" : "▾"} ${t("Valori per 100 g")}</button>
        ${openPer && html`<div class="f5">${MACROS.map((k) => html`<label class="small muted">${LABEL[k]}<input class="field numin" style="width:100%" type="number" min="0" step="any" value=${per[k] ?? ""} onInput=${(e) => setPer({ ...per, [k]: e.target.value })} /></label>`)}</div>
          <div class="actions"><button class="btn sm" onClick=${savePer}>${t("Salva i valori")}</button></div>`}
        <button class="linkbtn" id="sh-nut" style="display:block" onClick=${() => { setOpenNut(!openNut); setNut(null); }}>${openNut ? "▴" : "▾"} ${t("Sale, zuccheri e vitamine")}</button>
        ${openNut && (nut ? html`<p class="note">${t("Copia i valori per 100 g dall'etichetta. Lascia vuoto quello che non c'è scritto.")}</p><${NutrientFields} value=${nut} onChange=${setNut} />
            <div class="actions"><button class="btn sm" onClick=${() => setNut(null)}>${t("Annulla")}</button><button class="btn sm primary" id="nut-save" onClick=${saveNut}>${t("Salva i valori")}</button></div>`
          : html`<${NutrientTable} it=${it} /><div class="actions"><button class="btn sm" id="nut-edit" onClick=${() => setNut({ ...(it.base_nutrients || {}) })}>${t("Correggi dall'etichetta")}</button></div>`)}`}
      <div class="sheet-acts">
        <button class="btn sm" onClick=${logAgain}><${Icon} name="log" size=${14} /> ${t("Registra di nuovo")}</button>
        ${inCatalog(it) ? html`<button class="btn sm on" disabled><${Icon} name="star" size=${14} /> ${it.kind === "supplement" ? t("Nei miei integratori") : t("Nei miei alimenti")}</button>`
          : html`<button class="btn sm" onClick=${toCatalog}><${Icon} name="star" size=${14} /> ${it.kind === "supplement" ? t("Ai miei integratori") : t("Ai miei alimenti")}</button>`}
        <span style="flex:1"></span>
        <button class="btn sm" style="color:var(--danger)" onClick=${() => { removeItem(it); close(); }}>${t("Rimuovi")}</button>
        <button class="btn sm primary" onClick=${close}>${t("Fatto")}</button></div>
    <//>`;
}

// Meals dialogs mounted in every page that uses them
export const FoodOverlays = () => html`<${LogDialog} /><${GoalsDialog} /><${MealDialog} /><${ItemSheet} />`;
