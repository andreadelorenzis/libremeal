// Meals → Analysis → Nutrients: salt, sugars, saturated fat, vitamins and minerals of a day, week or month.
// Declared values, then AI estimates in another color (server/app/food/estimates.py). Where some foods have neither, the total
// is a minimum and it says so.
import { html, signal, useEffect, ls, short, addDays, todayKey, dateOf, keyOf, useApi, send, notify, fail, n0, PageHead, Panel, Seg, Bars, HBars, Meter, Track, Wait, F, t, tn } from "../lib.js";
import { NUTRIENTS, nutLabel, nutFmt, loadFood, logDialog, FoodOverlays } from "./food_common.js";
import { TABS } from "./food.js";
import { StatsTabs } from "./food_stats.js";

const period = signal(ls.get("nutPeriod", "week"));
const day = signal(null);                       // a day of the period; null = the current one
const picked = signal("salt");

const shiftPeriod = (d, per, dir) => {
  if (per !== "month") return addDays(d, dir * (per === "week" ? 7 : 1));
  const x = dateOf(d); x.setDate(1); x.setMonth(x.getMonth() + dir); return keyOf(x);
};
const sum = (r) => (r.average ?? 0) + (r.estimated_average ?? 0);
const colorOf = (r, v) => (r.limit && v > r.reference ? "var(--warn)" : "var(--accent)");
const without = (r, foods) => foods - r.known - r.guessed;
// with too many foods without the value a bar would show how little is known, not how little was eaten
const barOk = (r, foods) => (r.known + r.guessed > 0) && without(r, foods) <= foods * 0.1;
const atLeast = (r, foods, text) => (without(r, foods) > 0 ? t("almeno {v}", { v: text }) : r.estimated ? `≈ ${text}` : text);

async function addSalt() {
  const where = await logDialog({ title: t("Sale da cucina"), amount: 2, unit: "g" });
  if (!where) return;
  try { await send("POST", "/api/food/kitchen-salt", where); notify(t("Sale registrato")); } catch (e) { fail(t("Registrazione non riuscita"), e); }
}

const Legend = () => html`<p class="note"><span class="nut-key"><i></i>${t("dichiarato")}</span><span class="nut-key"><i class="est"></i>${t("stimato dall'IA")}</span></p>`;

function Detail({ d, r }) {
  const per = d.period, n = r.days.length, missing = without(r, d.foods), total = (r.total ?? 0) + (r.estimated ?? 0), known = r.total != null || r.estimated != null;
  const fmt = (v) => nutFmt(r.key, v), date = (i) => addDays(d.from, i), both = r.days.map((v, i) => (v || 0) + (r.estimated_days[i] || 0));
  const labels = r.days.map((_, i) => (per === "week" ? F.wd.format(dateOf(date(i))).split(/[ ,]/)[0] : String(dateOf(date(i)).getDate())));
  const rows = [...r.sources.map((s, i) => ({ label: s.name, value: s.amount, extra: s.estimated, color: i < 3 ? colorOf(r, sum(r)) : "var(--muted)" })),
    ...(r.others ? [{ label: tn(r.others.foods, "un altro alimento", "altri {n} alimenti"), value: r.others.amount, extra: r.others.estimated, color: "var(--muted)" }] : [])];
  return html`<${Panel} title=${nutLabel(r.key)} right=${r.key === "salt" && html`<button class="btn sm" id="add-salt" style="margin-left:auto" onClick=${addSalt}>+ ${t("Sale da cucina")}</button>`}>
    ${!known ? html`<div class="empty">${t("Nessun alimento di questo periodo dichiara questo valore.")}</div>` : html`<div class="pad nut-top">
      <div><div class="nut-big">${missing > 0 && html`<small>${t("almeno {v}", { v: "" })}</small>`}${fmt(total)}<small> ${r.limit ? t("su {max} {period}", { max: fmt(r.reference * (n || 1)), period: per === "week" ? t("a settimana") : per === "month" ? t("al mese") : t("al giorno") }) : ""}</small></div>
        ${r.estimated > 0 && html`<p class="muted">${t("{a} dichiarati e {b} stimati dall'IA.", { a: fmt(r.total ?? 0), b: fmt(r.estimated) })}</p>`}
        ${per !== "day" && html`<p class="muted">${t("In media {v} al giorno, riferimento {ref}.", { v: fmt(sum(r)), ref: fmt(r.reference) })}${r.limit ? ` ${r.days_over ? tn(r.days_over, "Superato in un giorno su {tot}.", "Superato in {n} giorni su {tot}.", { tot: d.logged_days }) : t("Mai superato.")}` : ""}</p>
          <${Bars} labels=${labels} series=${[{ label: t("dichiarato"), color: "var(--accent)", values: r.days.map((v) => v || 0) }, ...(r.estimated > 0 ? [{ label: t("stimato"), color: "var(--est)", values: r.estimated_days.map((v) => v || 0) }] : [])]} colors=${both.map((v) => colorOf(r, v))} goal=${r.reference} height=${170} left=${50}
            every=${per === "month" ? 5 : 1} fmt=${fmt} />
          <p class="note">${r.key === "salt" ? t("Tratteggio: il limite OMS, 5 g al giorno.") : r.limit ? t("Tratteggio: il massimo di riferimento UE per un adulto.") : t("Tratteggio: il valore di riferimento UE per un adulto.")}</p>`}
        ${per === "day" && barOk(r, d.foods) && html`<div style="margin-left:-8px"><${Meter} label="" cols="0 1fr auto" value=${r.total} extra=${r.estimated} over max=${r.reference} color=${colorOf(r, total)} text=${t("riferimento {ref}", { ref: fmt(r.reference) })} /></div>`}
        ${r.estimated > 0 && html`<${Legend} />`}</div>
      <div><div class="lab-up">${t("Da dove arriva")}</div><${HBars} rows=${rows} fmt=${fmt} />
        <p class="note nut-cover"><b>${t("Dichiarato per {k} alimenti su {n}.", { k: r.known, n: d.foods })}</b>${r.guessed > 0 ? ` ${t("Stimato dall'IA per {n}.", { n: r.guessed })}` : ""}${missing > 0 ? ` ${t("Per {n} non c'è nessun valore: il totale vero è almeno questo.", { n: missing })}` : ""}${r.key === "salt" ? ` ${t("Il sale che aggiungi cucinando va registrato a parte.")}` : ""}</p></div></div>`}<//>`;
}
function List({ d, title, hint, rows }) {
  return html`<${Panel} title=${title}><div class="pad nut-list"><p class="note">${hint}</p>
    ${rows.map((r) => html`<button class="nut-row ${picked.value === r.key ? "on" : ""}" key=${r.key} data-nut=${r.key} aria-pressed=${picked.value === r.key} onClick=${() => { picked.value = r.key; document.getElementById("nut-detail")?.scrollIntoView({ block: "nearest" }); }}>
      <span>${nutLabel(r.key)}</span><span class="mono v">${r.known + r.guessed === 0 ? html`<span class="muted">–</span>` : html`${atLeast(r, d.foods, nutFmt(r.key, sum(r)))} <span class="muted">/ ${nutFmt(r.key, r.reference)}</span>`}</span>
      ${barOk(r, d.foods) ? html`<${Track} value=${r.average} extra=${r.estimated_average} over max=${r.reference} color=${colorOf(r, sum(r))} /><small class="muted">${r.estimated_average > 0 ? t("{v} stimati", { v: nutFmt(r.key, r.estimated_average) }) : t("{k} su {n}", { k: r.known, n: d.foods })}</small>`
        : html`<small class="muted none">${t("dato presente in {k} alimenti su {n}", { k: r.known + r.guessed, n: d.foods })}</small>`}</button>`)}</div><//>`;
}
export function Nutrients() {
  useEffect(() => { loadFood().catch(() => {}); }, []);
  const per = period.value, cur = day.value || todayKey();
  const r = useApi(`/api/food/stats/nutrients?period=${per}&date=${cur}`, { keep: true });
  const d = r.data, last = d && d.to >= todayKey();
  const span = d && (per === "day" ? F.long.format(dateOf(d.from)) : `${short(d.from)} – ${short(d.to)}`);
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/stats" sub=${t("Sale, zuccheri, vitamine e minerali scritti in etichetta o nelle tabelle USDA. Le stime dell'IA hanno un altro colore.")} />
    <${StatsTabs} current="nutrients" />
    <div class="nut-nav"><button class="btn sm" onClick=${() => (day.value = shiftPeriod(cur, per, -1))} aria-label=${t("Periodo prima")}>‹</button><b>${span || "…"}</b>
      <button class="btn sm" disabled=${last} onClick=${() => { const x = shiftPeriod(cur, per, 1); day.value = x > todayKey() ? null : x; }} aria-label=${t("Periodo dopo")}>›</button><span style="flex:1"></span>
      <${Seg} value=${per} label=${t("Periodo")} onChange=${(v) => { period.value = v; ls.set("nutPeriod", v); }} options=${[["day", t("Giorno")], ["week", t("Settimana")], ["month", t("Mese")]]} /></div>
    <${Wait} r=${r}>${(d) => (!d.foods ? html`<div class="panel empty">${t("Nessun alimento registrato in questo periodo.")}</div>` : html`
      ${!d.ready && html`<div class="panel pad">${t("I valori nutrizionali aggiuntivi non sono ancora sul server: compaiono da soli quando il download è finito (Impostazioni).")}</div>`}
      <div id="nut-detail"><${Detail} d=${d} r=${d.rows.find((x) => x.key === picked.value)} /></div>
      <${List} d=${d} title=${t("Dall'etichetta")} hint=${t("Media al giorno. Tocca una voce per il dettaglio.")} rows=${d.rows.filter((x) => x.label)} />
        <${List} d=${d} title=${t("Vitamine e minerali")} hint=${t("Poche etichette li dichiarano: la barra compare quando quasi tutti gli alimenti hanno un valore, dichiarato o stimato. La tacca segna il riferimento, quando lo superi.")} rows=${d.rows.filter((x) => !x.label)} />`)}<//>
    <${FoodOverlays} />`;
}
