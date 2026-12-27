// Meals → Plan: the week's meals, written by an assistant with one MCP call (approved here) or by hand from My meals, and the
// shopping list with estimated prices (server/app/food/plan.py). No AI is called from these pages.
import { html, signal, useState, useEffect, dateOf, addDays, todayKey, short, cap, n0, n1, n2, useApi, send, notify, fail, ask,
  PageHead, Panel, Seg, Meter, Dialog, IconBtn, Wait, F, t, tn, mealLabel } from "../lib.js";
import { MACROS, LABEL, MEAL_TYPES, qty, loadFood, FoodOverlays } from "./food_common.js";
import { TABS } from "./food.js";

const DEF_PROMPT = t("Prepara il piano alimentare della prossima settimana in LibreMeal: rispetta i miei obiettivi e i miei gusti, con cibi economici a parità di nutrizione.");
const sel = signal(null);                     // selected day; its week is the one shown
const cur = () => sel.value || todayKey();
const monday = (d) => addDays(d, -((dateOf(d).getDay() + 6) % 7));
const wd = (d) => cap(F.wd.format(dateOf(d)).split(/[ ,]/)[0]);
export const money = (v, c) => `${n2(v)} ${c}`;
const weight = (g) => (g >= 1000 ? `${n1(g / 1000)} kg` : `${n0(g)} g`);

function WeekNav({ start, children }) {
  const move = (n) => { const d = addDays(start, 7 * n); sel.value = d === monday(todayKey()) ? null : d; };
  return html`<div class="nut-nav"><button class="btn sm" onClick=${() => move(-1)} aria-label=${t("Settimana prima")}>‹</button><b>${short(start)} – ${short(addDays(start, 6))}</b>
    <button class="btn sm" onClick=${() => move(1)} aria-label=${t("Settimana dopo")}>›</button><span style="flex:1"></span>${children}</div>`;
}
const cost = (x, c) => (x.priced ? `${x.priced < x.foods ? "≥ " : "≈ "}${money(x.cost, c)}` : "");

// the clipboard API needs HTTPS: on plain HTTP in the home network the old way still works
async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const a = document.createElement("textarea"); a.value = text; a.style.cssText = "position:fixed;opacity:0"; document.body.append(a); a.select();
  const ok = document.execCommand("copy"); a.remove();
  if (!ok) throw new Error(t("il browser non lo permette"));
}

// ---------- one planned meal: foods, how to prepare it, log as planned ----------
export async function logPlanned(m) {
  try { await send("POST", `/api/plan/meals/${m.id}/log`, {}); notify(t("{name} registrato", { name: m.name })); } catch (e) { fail(t("Registrazione non riuscita"), e); }
}
function PlannedMeal({ m, day, currency, frozen }) {
  const [edit, setEdit] = useState(null);     // grams being changed, by position
  const save = async () => {
    const items = m.items.map(({ key, ...i }, n) => { const g = Number(edit[n]); return { ...i, amount: i.amount_g ? Math.round((i.amount * g / i.amount_g) * 100) / 100 : g, amount_g: g }; }).filter((i) => i.amount_g > 0);
    if (!items.length) return;
    try { await send("PUT", "/api/plan/meals", { day, meal_type: m.meal_type, name: m.name, notes: m.notes, items }); setEdit(null); } catch (e) { fail(t("Non salvato"), e); }
  };
  const remove = async () => { if (await ask({ title: t("Togliere «{name}» dal piano?", { name: m.name }), ok: t("Togli") })) { try { await send("DELETE", `/api/plan/meals/${m.id}`); } catch (e) { fail(t("Non tolto"), e); } } };
  return html`<section class="panel plan-meal ${m.logged ? "done" : ""}">
    <div class="plan-top"><div><small class="muted">${cap(mealLabel(m.meal_type))}</small><b>${m.name}</b></div><span class="mono">${n0(m.totals.calories)} kcal${m.totals.priced ? html`<small class="muted">${cost(m.totals, currency)}</small>` : ""}</span></div>
    <ul>${m.items.map((i, n) => html`<li key=${n}><span>${i.name}</span>${edit ? html`<span class="mono"><input class="field numin" type="number" min="0" step="any" value=${edit[n]} aria-label=${i.name} onInput=${(e) => setEdit({ ...edit, [n]: e.target.value })} /> g</span>` : html`<span class="mono muted">${qty(i.amount, i.unit)}</span>`}</li>`)}</ul>
    ${m.notes && html`<p class="note">${m.notes}</p>`}
    ${!frozen && html`<div class="actions">${m.logged ? html`<span class="ok-text">✓ ${t("nel Registro")}</span>` : edit ? html`<button class="btn sm" onClick=${() => setEdit(null)}>${t("Annulla")}</button><button class="btn sm primary" onClick=${save}>${t("Salva")}</button>`
      : html`<${IconBtn} icon="trash" kind="danger" tip=${t("Togli dal piano")} onClick=${remove} /><${IconBtn} icon="edit" tip=${t("Cambia i grammi")} onClick=${() => setEdit(Object.fromEntries(m.items.map((i, n) => [n, i.amount_g])))} />
        ${day <= todayKey() && html`<button class="btn sm primary" onClick=${() => logPlanned(m)}>${t("Registra così")}</button>`}`}</div>`}</section>`;
}
function AddMeal({ day, taken, onClose }) {
  const r = useApi("/api/food/saved"), list = r.data?.meals || [];
  const [f, setF] = useState({ meal_type: MEAL_TYPES.find((x) => !x.startsWith("spuntino") && !taken.includes(x)) || "pranzo", id: "" });
  const pick = list.find((m) => String(m.id) === f.id) || list[0];
  const save = async () => {
    if (!pick) return;
    try { await send("PUT", "/api/plan/meals", { day, meal_type: f.meal_type, name: pick.name, items: pick.items.map(({ id, saved_meal_id, ...i }) => i) }); onClose(); } catch (e) { fail(t("Non salvato"), e); }
  };
  return html`<${Dialog} title=${t("Aggiungi al piano di {day}", { day: F.long.format(dateOf(day)) })} onClose=${onClose} onSubmit=${save}>
    <label>${t("Pasto")} <select class="field" id="pl-type" value=${f.meal_type} onChange=${(e) => setF({ ...f, meal_type: e.target.value })}>${MEAL_TYPES.map((x) => html`<option value=${x}>${mealLabel(x)}${taken.includes(x) ? ` (${t("sostituisce")})` : ""}</option>`)}</select></label>
    ${r.data && !list.length ? html`<p class="note">${t("Non hai ancora pasti salvati: salvane uno dal Registro con la stella, poi lo trovi qui.")}</p>`
      : html`<label>${t("Dai miei pasti")} <select class="field" id="pl-meal" value=${f.id || String(pick?.id || "")} onChange=${(e) => setF({ ...f, id: e.target.value })}>${list.map((m) => html`<option value=${m.id}>${m.name}</option>`)}</select></label>`}
    <div class="actions"><button type="button" class="btn" onClick=${onClose}>${t("Annulla")}</button><button class="btn primary" disabled=${!pick}>${t("Aggiungi")}</button></div><//>`;
}

function Proposal({ p }) {
  const [busy, setBusy] = useState(false);
  const decide = async (approve) => {
    setBusy(true);
    try { const out = await send("POST", `/api/proposals/${p.id}`, { approve }); if (out.status === "failed") fail(t("Proposta non applicata"), out.result?.error || ""); else notify(approve ? t("Piano approvato") : t("Proposta rifiutata")); }
    catch (e) { fail(t("Decisione non salvata"), e); }
    setBusy(false);
  };
  return html`<div class="panel nut-ask plan-prop"><div><b>${t("L'assistente propone questo piano")}</b><p class="note">${t("Guardalo giorno per giorno: finché non lo approvi non cambia niente.")}</p></div>
    <button class="btn sm" id="plan-no" disabled=${busy} onClick=${() => decide(false)}>${t("Rifiuta")}</button><button class="btn sm primary" id="plan-yes" disabled=${busy} onClick=${() => decide(true)}>${t("Approva il piano")}</button></div>`;
}
function Empty() {
  const copy = () => copyText(DEF_PROMPT).then(() => notify(t("Copiato")), (e) => fail(t("Non copiato"), e));
  return html`<div class="panel nut-ask"><div><b>${t("Nessun pasto in questa settimana")}</b><p class="note">${t("Chiedi il piano a Claude, collegato via MCP: con una sola richiesta prepara tutta la settimana e la trovi qui da approvare. Oppure aggiungi i tuoi pasti salvati, giorno per giorno.")}</p>
    <p class="plan-ask">«${DEF_PROMPT}»</p></div><button class="btn sm" onClick=${copy}>${t("Copia la richiesta")}</button></div>`;
}

export function Plan({ query }) {
  useEffect(() => { loadFood().catch(() => {}); if (query?.get("day")) sel.value = query.get("day"); }, []);
  const [adding, setAdding] = useState(false);
  const day = cur(), start = monday(day);
  const r = useApi(`/api/plan?date=${start}`, { keep: true });
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/plan" />
    <${Wait} r=${r}>${(w) => {
      if (w.week !== start) return html`<${WeekNav} start=${start} />`;
      const frozen = !!w.proposal, days = frozen ? w.proposal.days : w.days, d = days.find((x) => x.date === day) || days[0], any = days.some((x) => x.meals.length);
      const types = MEAL_TYPES.filter((ty) => days.some((x) => x.meals.some((m) => m.meal_type === ty)));
      const total = days.reduce((s, x) => ({ cost: s.cost + x.totals.cost, priced: s.priced + x.totals.priced, foods: s.foods + x.totals.foods }), { cost: 0, priced: 0, foods: 0 });
      const copy = async () => { try { const out = await send("POST", "/api/plan/copy", { week: start }); sel.value = out.week; notify(tn(out.copied, "Un pasto copiato", "{n} pasti copiati")); } catch (e) { fail(t("Non copiato"), e); } };
      const tg = w.targets, tt = d.totals;
      return html`<${WeekNav} start=${start}>${any && !frozen && html`<button class="btn sm" onClick=${copy}>${t("Copia nella prossima")}</button><a class="btn sm" href="#/food/plan/shopping">${t("Lista della spesa")}${total.priced ? ` · ${cost(total, w.currency)}` : ""}</a>`}<//>
        ${frozen && html`<${Proposal} p=${w.proposal} />`}
        ${!any && html`<${Empty} />`}
        <div class="plan-days">${days.map((x) => html`<button key=${x.date} class=${x.date === d.date ? "on" : ""} aria-pressed=${x.date === d.date} aria-label=${F.long.format(dateOf(x.date))} onClick=${() => (sel.value = x.date)}><small>${wd(x.date)}</small>${dateOf(x.date).getDate()}<i class=${x.meals.length ? "" : "no"}></i></button>`)}</div>
        ${any && html`<div class="panel plan-grid"><table><thead><tr><th></th>${days.map((x) => html`<th class=${x.date === d.date ? "on" : ""}><button onClick=${() => (sel.value = x.date)}>${wd(x.date)} ${dateOf(x.date).getDate()}</button></th>`)}</tr></thead>
          <tbody>${types.map((ty) => html`<tr key=${ty}><th>${cap(mealLabel(ty))}</th>${days.map((x) => { const m = x.meals.find((y) => y.meal_type === ty); return html`<td class=${x.date === d.date ? "on" : ""} onClick=${() => (sel.value = x.date)}>${m && html`${m.name}<small>${m.logged ? "✓ " : ""}${n0(m.totals.calories)} kcal</small>`}</td>`; })}</tr>`)}
            <tr class="sum"><th>${t("Totale")}</th>${days.map((x) => html`<td class=${x.date === d.date ? "on" : ""}>${x.meals.length ? html`${n0(x.totals.calories)} kcal<small>${n0(x.totals.protein)} g ${t("prot.")}</small>` : ""}</td>`)}</tr></tbody></table></div>`}
        <div class="cols"><div class="stack"><h2 class="plan-h">${cap(F.long.format(dateOf(d.date)))}</h2>
            ${d.meals.map((m) => html`<${PlannedMeal} key=${`${d.date}${m.meal_type}${m.id}`} m=${m} day=${d.date} currency=${w.currency} frozen=${frozen} />`)}
            ${!d.meals.length && html`<p class="muted">${t("Niente in programma.")}</p>`}
            ${!frozen && html`<div><button class="btn sm" id="plan-add" onClick=${() => setAdding(true)}>+ ${t("Aggiungi un pasto")}</button></div>`}</div>
          <aside class="side first">${d.meals.length > 0 && html`<${Panel} title=${t("Rispetto agli obiettivi")}><div class="meters">
              ${MACROS.map((k) => html`<${Meter} label=${LABEL[k]} value=${tt[k]} max=${tg[k]} color=${k === "calories" ? "var(--accent)" : `var(--m-${k})`} text=${html`<b>${n0(tt[k])}</b> / ${n0(tg[k])} ${k === "calories" ? "kcal" : "g"}`} />`)}
              ${tt.salt_known > 0 && html`<${Meter} label=${t("Sale")} value=${tt.salt} max=${5} color=${tt.salt > 5 ? "var(--warn)" : "var(--accent)"} text=${html`${tt.salt_known < tt.foods ? "≥ " : ""}<b>${n1(tt.salt)}</b> / 5 g`} />`}</div>
              ${tt.priced > 0 && html`<div class="foot"><span>${t("Costo del giorno")}</span><b class="mono">${cost(tt, w.currency)}</b></div>`}<//>`}</aside></div>
        ${adding && html`<${AddMeal} day=${d.date} taken=${d.meals.map((m) => m.meal_type)} onClose=${() => setAdding(false)} />`}`;
    }}<//><${FoodOverlays} />`;
}

// ---------- shopping list ----------
const SECTION = { produce: t("Frutta e verdura"), meat_fish: t("Carne e pesce"), dairy_eggs: t("Latticini e uova"), legumes: t("Legumi"), grains: t("Pane, pasta e cereali"), other: t("Dispensa e altro") };
const amountOf = (x) => (x.pieces ? `${n1(x.pieces)} ${t("pz")}` : weight(x.grams));
export function Shopping() {
  const start = monday(cur()), thisWeek = start === monday(todayKey());
  const [left, setLeft] = useState(thisWeek), first = thisWeek && left ? `&first=${todayKey()}` : "";
  const [now, setNow] = useState({});         // ticks answer at once, then the server confirms
  const r = useApi(`/api/plan/shopping?date=${start}${first}`, { keep: true });
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/plan" />
    <${WeekNav} start=${start}><a class="btn sm" href="#/food/plan">← ${t("Piano")}</a><//>
    <${Wait} r=${r}>${(s) => {
      const items = s.items.map((x) => ({ ...x, checked: now[s.week + x.key] ?? x.checked })), todo = items.filter((x) => !x.checked), sum = (l) => l.reduce((a, x) => a + (x.cost || 0), 0);
      const tick = async (x) => { const v = !x.checked; setNow((o) => ({ ...o, [s.week + x.key]: v })); try { await send("PUT", "/api/plan/shopping", { week: s.week, key: x.key, checked: v }); } catch (e) { setNow((o) => ({ ...o, [s.week + x.key]: !v })); fail(t("Non salvato"), e); } };
      const price = async (x) => {
        const v = await ask({ title: x.name, text: t("Quanto lo paghi al kg (o al litro), in {c}? Il tuo prezzo vale anche per i prossimi piani.", { c: s.currency }), input: true, value: x.per_kg ? n2(x.per_kg) : "", ok: t("Salva") });
        if (!v) return;
        const per_kg = Number(v.replace(",", "."));
        if (!(per_kg > 0)) return fail(t("Prezzo non valido"), v);
        try { await send("PUT", "/api/plan/prices", { key: x.key, name: x.name, per_kg }); } catch (e) { fail(t("Non salvato"), e); }
      };
      const text = s.sections.map((k) => [SECTION[k], todo.filter((x) => x.section === k)]).filter(([, l]) => l.length).map(([k, l]) => `${k}\n${l.map((x) => `- ${x.name}, ${amountOf(x)}`).join("\n")}`).join("\n\n");
      const share = async () => { try { if (navigator.share) await navigator.share({ text }); else { await copyText(text); notify(t("Lista copiata")); } } catch (e) { if (e.name !== "AbortError") fail(t("Non copiata"), e); } };
      return html`<div class="shop"><div class="shop-h"><h2 class="plan-h">${t("Lista della spesa")}</h2>${todo.length > 0 && html`<button class="btn sm" onClick=${share}>${navigator.share ? t("Condividi") : t("Copia")}</button>`}</div>
        ${thisWeek && html`<${Seg} value=${left ? "left" : "all"} label=${t("Giorni")} onChange=${(v) => setLeft(v === "left")} options=${[["left", t("Da oggi in poi")], ["all", t("Tutta la settimana")]]} />`}
        ${!items.length ? html`<div class="panel empty">${t("Niente da comprare: il piano di questi giorni è vuoto.")}</div>` : html`
        <div class="panel shop-sum"><span>${todo.length ? tn(todo.length, "Una cosa da prendere", "{n} cose da prendere") : t("Hai preso tutto")}</span><b class="mono">${s.items.some((x) => x.cost != null) ? `≈ ${money(sum(todo), s.currency)}` : ""}</b></div>
        ${s.sections.map((k) => [k, items.filter((x) => x.section === k)]).filter(([, l]) => l.length).map(([k, l]) => html`<section class="panel shop-sec" key=${k}><div class="shop-t"><b>${SECTION[k]}</b><span class="mono muted">${sum(l) ? money(sum(l), s.currency) : ""}</span></div>
          ${l.map((x) => html`<div class="shop-row ${x.checked ? "got" : ""}" key=${x.key}><label><input type="checkbox" checked=${x.checked} onChange=${() => tick(x)} /><span>${x.name}</span><span class="mono">${amountOf(x)}</span></label>
            <button class="linkbtn mono ${x.price_source === "user" ? "" : "guess"}" onClick=${() => price(x)} title=${t("Correggi il prezzo")} aria-label=${t("Prezzo di {name}", { name: x.name })}>${x.cost == null ? t("prezzo?") : money(x.cost, s.currency)}</button></div>`)}</section>`)}
        <p class="note">${t("Prezzi per la quantità usata nel piano: alla cassa paghi la confezione intera. In grigio quelli stimati: tocca un prezzo per scrivere il tuo.")}</p>`}</div>`;
    }}<//><${FoodOverlays} />`;
}

// ---------- in the Log: what is planned for the day shown ----------
export function PlannedToday({ day }) {
  const r = useApi(`/api/plan?date=${day}`, { keep: true }), list = (r.data?.days.find((x) => x.date === day)?.meals || []).filter((m) => !m.logged);
  if (!list.length || day > todayKey()) return null;
  return html`<${Panel} title=${t("Dal piano")} right=${html`<a class="right" href="#/food/plan">${t("Vedi il piano")} →</a>`}>${list.map((m) => html`<div class="proposal" key=${m.id}><div><small class="muted">${cap(mealLabel(m.meal_type))}</small><div><b>${m.name}</b> <span class="mono muted">${n0(m.totals.calories)} kcal</span></div>
    <span class="muted small">${m.items.map((i) => `${i.name} ${qty(i.amount, i.unit)}`).join(" · ")}</span></div><div class="actions"><button class="btn sm primary" onClick=${() => logPlanned(m)}>${t("Registra così")}</button></div></div>`)}<//>`;
}
