// Meals → Analysis → Nutrients: salt, sugars, saturated fat, vitamins and minerals of a day, week or month.
// Only declared values (server/app/food/nutrients.py): where some foods have none, the total is a minimum and it says so.
import { html, signal, useEffect, ls, short, addDays, todayKey, dateOf, keyOf, useApi, send, notify, fail, n0, PageHead, Panel, Seg, Bars, HBars, Meter, Wait, F, t, tn } from "../lib.js";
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
const colorOf = (r, v) => (r.limit && v > r.reference ? "var(--warn)" : "var(--accent)");
const atLeast = (r, foods, text) => (r.known < foods ? t("almeno {v}", { v: text }) : text);

async function addSalt() {
  const where = await logDialog({ title: t("Sale da cucina"), amount: 2, unit: "g" });
  if (!where) return;
  try { await send("POST", "/api/food/kitchen-salt", where); notify(t("Sale registrato")); } catch (e) { fail(t("Registrazione non riuscita"), e); }
}

function Detail({ d, r }) {
  const per = d.period, days = d.rows.find((x) => x.key === r.key).days, n = days.length, missing = d.foods - r.known;
  const fmt = (v) => nutFmt(r.key, v), date = (i) => addDays(d.from, i);
  const labels = days.map((_, i) => (per === "week" ? F.wd.format(dateOf(date(i))).split(/[ ,]/)[0] : String(dateOf(date(i)).getDate())));
  const rows = [...r.sources.map((s, i) => ({ label: s.name, value: s.amount, color: i < 3 ? colorOf(r, r.average ?? 0) : "var(--muted)" })),
    ...(r.others ? [{ label: tn(r.others.foods, "un altro alimento", "altri {n} alimenti"), value: r.others.amount, color: "var(--muted)" }] : [])];
  return html`<${Panel} title=${nutLabel(r.key)} right=${r.key === "salt" && html`<button class="btn sm" id="add-salt" style="margin-left:auto" onClick=${addSalt}>+ ${t("Sale da cucina")}</button>`}>
    ${r.total == null ? html`<div class="empty">${t("Nessun alimento di questo periodo dichiara questo valore.")}</div>` : html`<div class="pad nut-top">
      <div><div class="nut-big">${r.known < d.foods && html`<small>${t("almeno {v}", { v: "" })}</small>`}${fmt(r.total)}<small> ${r.limit ? t("su {max} {period}", { max: fmt(r.reference * (n || 1)), period: per === "week" ? t("a settimana") : per === "month" ? t("al mese") : t("al giorno") }) : ""}</small></div>
        ${per !== "day" && html`<p class="muted">${t("In media {v} al giorno, riferimento {ref}.", { v: fmt(r.average), ref: fmt(r.reference) })}${r.limit ? ` ${r.days_over ? tn(r.days_over, "Superato in un giorno su {tot}.", "Superato in {n} giorni su {tot}.", { tot: d.logged_days }) : t("Mai superato.")}` : ""}</p>
          <${Bars} labels=${labels} series=${[{ label: nutLabel(r.key), color: "var(--accent)", values: days.map((v) => v || 0) }]} colors=${days.map((v) => colorOf(r, v || 0))} goal=${r.reference} height=${170} left=${50}
            every=${per === "month" ? 5 : 1} fmt=${fmt} />
          <p class="note">${r.key === "salt" ? t("Tratteggio: il limite OMS, 5 g al giorno.") : r.limit ? t("Tratteggio: il massimo di riferimento UE per un adulto.") : t("Tratteggio: il valore di riferimento UE per un adulto.")}</p>`}
        ${per === "day" && html`<div style="margin-left:-8px"><${Meter} label="" cols="0 1fr auto" value=${r.total} max=${r.reference} color=${colorOf(r, r.total)} text=${t("riferimento {ref}", { ref: fmt(r.reference) })} /></div>`}</div>
      <div><div class="lab-up">${t("Da dove arriva")}</div><${HBars} rows=${rows} fmt=${fmt} />
        <p class="note nut-cover"><b>${t("Dichiarato per {k} alimenti su {n}.", { k: r.known, n: d.foods })}</b>${missing > 0 ? ` ${t("Gli altri non hanno il dato e non vengono stimati: il totale vero è almeno questo.")}` : ""}${r.key === "salt" ? ` ${t("Il sale che aggiungi cucinando va registrato a parte.")}` : ""}</p></div></div>`}<//>`;
}
function List({ d, title, hint, rows }) {
  return html`<${Panel} title=${title}><div class="pad nut-list"><p class="note">${hint}</p>
    ${rows.map((r) => html`<button class="nut-row ${picked.value === r.key ? "on" : ""}" key=${r.key} data-nut=${r.key} aria-pressed=${picked.value === r.key} onClick=${() => { picked.value = r.key; document.getElementById("nut-detail")?.scrollIntoView({ block: "nearest" }); }}>
      <span>${nutLabel(r.key)}</span><span class="mono v">${r.average == null ? html`<span class="muted">–</span>` : html`${atLeast(r, d.foods, nutFmt(r.key, r.average))} <span class="muted">/ ${nutFmt(r.key, r.reference)}</span>`}</span>
      <span class="track"><span style="width:${Math.min(100, ((r.average || 0) / r.reference) * 100)}%;background:${colorOf(r, r.average || 0)}"></span></span><small class="muted">${t("{k} su {n}", { k: r.known, n: d.foods })}</small></button>`)}</div><//>`;
}

export function Nutrients() {
  useEffect(() => { loadFood().catch(() => {}); }, []);
  const per = period.value, cur = day.value || todayKey();
  const r = useApi(`/api/food/stats/nutrients?period=${per}&date=${cur}`, { keep: true });
  const d = r.data, last = d && d.to >= todayKey();
  const span = d && (per === "day" ? F.long.format(dateOf(d.from)) : `${short(d.from)} – ${short(d.to)}`);
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/stats" sub=${t("Sale, zuccheri, vitamine e minerali scritti in etichetta o nelle tabelle USDA. Quello che manca non viene stimato.")} />
    <${StatsTabs} current="nutrients" />
    <div class="nut-nav"><button class="btn sm" onClick=${() => (day.value = shiftPeriod(cur, per, -1))} aria-label=${t("Periodo prima")}>‹</button><b>${span || "…"}</b>
      <button class="btn sm" disabled=${last} onClick=${() => { const x = shiftPeriod(cur, per, 1); day.value = x > todayKey() ? null : x; }} aria-label=${t("Periodo dopo")}>›</button><span style="flex:1"></span>
      <${Seg} value=${per} label=${t("Periodo")} onChange=${(v) => { period.value = v; ls.set("nutPeriod", v); }} options=${[["day", t("Giorno")], ["week", t("Settimana")], ["month", t("Mese")]]} /></div>
    <${Wait} r=${r}>${(d) => (!d.foods ? html`<div class="panel empty">${t("Nessun alimento registrato in questo periodo.")}</div>` : html`
      ${!d.ready && html`<div class="panel pad">${t("I valori nutrizionali aggiuntivi non sono ancora sul server: compaiono da soli quando il download è finito (Impostazioni).")}</div>`}
      <div id="nut-detail"><${Detail} d=${d} r=${d.rows.find((x) => x.key === picked.value)} /></div>
      <${List} d=${d} title=${t("Dall'etichetta")} hint=${t("Media al giorno, e quanti alimenti hanno il dato. Tocca una voce per il dettaglio.")} rows=${d.rows.filter((x) => x.label)} />
        <${List} d=${d} title=${t("Vitamine e minerali")} hint=${t("Poche etichette li dichiarano: con dati mancanti il totale è un minimo.")} rows=${d.rows.filter((x) => !x.label)} />`)}<//>
    <${FoodOverlays} />`;
}
