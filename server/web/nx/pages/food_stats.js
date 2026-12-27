// Meals → Analysis: score, averages against goal, trend, meal type, most frequent, supplements, AI report.
import { html, signal, useState, useEffect, ls, n0, n1, n2, short, addDays, todayKey, dateOf, keyOf, useApi, go, fail, send, notify, PageHead, Panel, Seg, Spark, Bars, Line, HBars, Wait, Loading, IconBtn, Dialog, usePage, F, t, tn, mealLabel } from "../lib.js";
import { MACROS, LABEL, UNIT, MEAL_TYPES, fmtK, qty, daily, goals, loadFood } from "./food_common.js";
import { TABS, day } from "./food.js";
import { Report } from "../report.js";

const period = signal(ls.get("foodStatsPeriod", "week"));
const macro = signal(ls.get("foodStatsMacro", "calories"));
const topBy = signal(ls.get("foodStatsTop", "food"));
const GOAL_LABEL = { healthy: t("dieta sana"), cut: t("dimagrire"), maintain: t("mantenere il peso"), bulk: t("mettere su massa") };
const scoreColor = (v) => (v == null ? "var(--muted)" : v >= 75 ? "var(--ok)" : v >= 50 ? "var(--warn)" : "var(--danger)");
const TYPE_COLOR = { colazione: "var(--t-colazione)", "spuntino mattina": "var(--t-sp-mattina)", pranzo: "var(--t-pranzo)", "spuntino pomeriggio": "var(--t-spuntino)", cena: "var(--t-cena)", "spuntino sera": "var(--t-sp-sera)", altro: "var(--muted)" };

function ScorePanel() {
  const r = useApi("/api/food/score?weeks=12");
  const [sel, setSel] = useState(null);
  if (!r.data) return html`<${Panel} title=${t("Punteggio dell'alimentazione")}><div class="empty">${r.error ? r.error.message : t("Caricamento…")}</div><//>`;
  const d = r.data, scored = d.weeks.filter((w) => w.total != null);
  if (!scored.length) return html`<${Panel} title=${t("Punteggio dell'alimentazione")}><div class="empty">${t("Serve almeno una settimana con {n} giorni registrati.", { n: d.min_days })}</div><//>`;
  const w = d.weeks.find((x) => x.week_start === (sel || scored[scored.length - 1].week_start));
  const comps = (list) => list.map((c) => html`<div class="comp"><span>${c.label}</span><span class="track"><span style="width:${(c.score / c.max) * 100}%;background:${scoreColor((c.score / c.max) * 100)}"></span></span>
    <span class="v">${n1(c.score)}<span class="muted">/${c.max}</span></span><span class="d">${c.key === "macro" ? c.target : `${n1(c.value)} ${c.unit} · ${t("obiettivo")} ${c.target}`}</span></div>`);
  return html`<${Panel} title=${t("Punteggio dell'alimentazione")} right=${html`<select class="field" style="margin-left:auto" value=${w.week_start} onChange=${(e) => setSel(e.target.value)} aria-label=${t("Settimana")}>
      ${[...scored].reverse().map((x) => html`<option value=${x.week_start}>${t("settimana del {d}", { d: x.label })}${x.current ? ` (${t("in corso")})` : ""}</option>`)}</select>`}>
    <div class="score-top">
      <div class="score-big" style="color:${scoreColor(w.total)}">${w.total}<small>/100</small></div>
      <div class="score-subs"><div>${t("Alimentazione sana")}<b style="color:${scoreColor(w.health?.score)}">${w.health?.score ?? "–"}</b></div>
        <div>${t("Obiettivo")}: ${GOAL_LABEL[d.goal] || d.goal}<b style="color:${scoreColor(w.goal?.score)}">${w.goal?.score ?? "–"}</b></div>
        <div class="muted small">${tn(w.logged_days, "{n} giorno registrato", "{n} giorni registrati")} · ${t("voto = metà sano + metà obiettivo")}</div></div>
      <div class="spark-wrap"><${Spark} data=${d.weeks.map((x) => ({ key: x.week_start, v: x.total, label: x.label }))} selected=${w.week_start} onPick=${(k) => d.weeks.find((x) => x.week_start === k)?.total != null && setSel(k)} height=${86} unit="/100" /></div>
    </div>
    <details class="more"><summary>${t("Dettaglio dei punti")}</summary><div class="pad" style="display:grid;grid-template-columns:minmax(0,1fr);gap:12px">
      ${w.health && html`<div><div class="lab-up">${t("Alimentazione sana · 10 componenti, quantità per 1000 kcal")}</div>${comps(w.health.components)}</div>`}
      ${w.goal && html`<div><div class="lab-up">${t("Obiettivo")} · ${GOAL_LABEL[d.goal] || d.goal}</div>${comps(w.goal.components || [])}${w.goal.note && html`<p class="note">${w.goal.note}</p>`}</div>`}
      <p class="note">${t("Criteri dall'Healthy Eating Index 2020, dall'AHEI-2010 e dal DQI-I; proteine e andamento del peso secondo le raccomandazioni per lo sport (ISSN, Helms 2014, Morton 2018, Iraki 2019). Contano solo grammi per gruppo alimentare e valori nutrizionali. Tipo di obiettivo e calorie si impostano negli obiettivi, nel Registro.")}</p>
    </div></details><//>`;
}

function SummaryPanel({ s }) {
  const span = s.span_days === 7 ? t("7 giorni") : t("30 giorni");
  return html`<${Panel} title=${html`${t("Ultimi {span}", { span })} <small>(${tn(s.logged_days, "{n} giorno registrato", "{n} giorni registrati")})</small>`}>
    ${s.logged_days ? html`<div class="scroll"><table>
      <thead><tr><th></th><th class="n">${t("Media/giorno")}</th><th class="n">${t("Obiettivo")}</th><th class="n">%</th><th class="n">${t("vs prima")}</th></tr></thead>
      <tbody>${s.rows.map((r) => { const ok = r.target_pct == null ? null : r.key === "calories" ? Math.abs(r.target_pct - 100) <= 10 : r.target_pct >= 90; return html`<tr>
        <td>${LABEL[r.key]}</td><td class="n"><b>${fmtK(r.key, r.avg)}</b> <span class="muted">${UNIT[r.key]}</span></td><td class="n muted">${r.target ? fmtK(r.key, r.target) : "–"}</td>
        <td class="n" style="color:${ok == null ? "var(--muted)" : ok ? "var(--ok)" : "var(--warn)"}">${r.target_pct != null ? `${r.target_pct}%` : "–"}</td>
        <td class="n ${r.delta_pct == null || Math.abs(r.delta_pct) < 5 ? "muted" : ""}">${r.delta_pct == null ? "–" : `${r.delta_pct > 0 ? "+" : ""}${r.delta_pct}%`}${r.previous != null ? html` <small class="muted">(${fmtK(r.key, r.previous)})</small>` : ""}</td></tr>`; })}</tbody></table></div>`
      : html`<div class="empty">${t("Nessun pasto registrato negli ultimi {span}.", { span })}</div>`}
    <div class="hintline">${t("Medie sui giorni registrati: un giorno senza pasti segnati non conta come digiuno.")}</div><//>`;
}

function TrendPanel({ tr }) {
  const k = macro.value, per = period.value;
  return html`<${Panel} title=${t("Andamento")} right=${html`<div style="margin-left:auto"><${Seg} tiny value=${k} onChange=${(v) => { macro.value = v; ls.set("foodStatsMacro", v); }} label=${t("Valore")} options=${MACROS.map((m) => [m, m === "calories" ? "kcal" : LABEL[m]])} /></div>`}>
    <div class="chart-pad"><div class="muted small" style="margin-bottom:6px">${LABEL[k]}: ${per === "week" ? t("media al giorno per settimana") : t("media al giorno per mese")}${tr.targets[k] ? `, ${t("tratteggio = obiettivo")}` : ""}</div>
      <${Spark} data=${tr.periods.map((p) => ({ key: p.start, v: p[k], label: p.label }))} goal=${tr.targets[k]} height=${170} fmt=${(v) => fmtK(k, v)} unit=" ${UNIT[k]}" min0=${false} /></div><//>`;
}
function TypesPanel({ tr }) {
  const types = Object.keys(TYPE_COLOR).filter((ty) => tr.periods.some((p) => p.by_type[ty]));
  return html`<${Panel} title=${t("Calorie per tipo di pasto")}><div class="chart-pad">
    <${Bars} labels=${tr.periods.map((p) => p.label)} series=${types.map((ty) => ({ label: mealLabel(ty), color: TYPE_COLOR[ty], values: tr.periods.map((p) => p.by_type[ty] || 0) }))} height=${190} every=${2} unit=" kcal" />
    <div class="legend">${types.map((ty) => html`<span><i style="background:${TYPE_COLOR[ty]}"></i>${mealLabel(ty)}</span>`)}<span>· ${t("media giornaliera")}</span></div></div><//>`;
}
function TopPanel() {
  const by = topBy.value, r = useApi(`/api/food/stats/top?by=${by}&days=90`, { keep: true });
  const rows = (r.data?.rows || []).map((x) => ({ label: x.name, value: x.count, hint: by === "food" ? `${n0(x.grams)} g` : `${n0(x.kcal)} kcal${x.saved ? ` · ${t("salvato")}` : ""}` }));
  return html`<${Panel} title=${html`${t("Più frequenti")} <small>(${t("90 giorni")})</small>`} right=${html`<div style="margin-left:auto"><${Seg} tiny value=${by} onChange=${(v) => { topBy.value = v; ls.set("foodStatsTop", v); }} options=${[["food", t("Alimenti")], ["meal", t("Pasti")]]} /></div>`}>
    <div class="chart-pad">${rows.length ? html`<${HBars} rows=${rows} fmt=${(v) => `${v}×`} />` : html`<div class="empty">${r.data ? (by === "meal" ? t("Nessun pasto ripetuto almeno due volte.") : t("Nessun alimento registrato.")) : t("Caricamento…")}</div>`}</div><//>`;
}
function SuppCalendar() {
  const r = useApi("/api/food/stats/supplements?days=56");
  if (!r.data) return null;
  const s = r.data;
  if (!s.rows.length) return html`<${Panel} title=${t("Integratori")}><div class="empty">${t("Nessun integratore registrato nelle ultime {n} settimane.", { n: s.days / 7 })}</div><//>`;
  const days = Array.from({ length: s.days }, (_, i) => addDays(s.to, i - s.days + 1));
  return html`<${Panel} title=${html`${t("Integratori")} <small>(${t("ultime {n} settimane", { n: s.days / 7 })})</small>`}><div class="pad cal">
    ${s.rows.map((x) => { const set = new Set(x.days); return html`<div class="cal-row"><div class="nm"><b>${x.name}</b><small>${x.adherence_pct}% · ${tn(x.taken, "{n} giorno", "{n} giorni")} · ${qty(x.avg_amount, x.unit)}</small></div>
      <div class="cells" style="grid-template-columns:repeat(${s.days},minmax(0,1fr))">${days.map((d) => html`<i class=${set.has(d) ? "on" : d < x.since ? "pre" : ""} title="${short(d)}${set.has(d) ? `: ${t("preso")}` : ""}"></i>`)}</div></div>`; })}
    <p class="note">${t("Ogni quadratino è un giorno, oggi è a destra. La costanza conta i giorni dal primo in cui compare nel periodo.")}</p></div><//>`;
}

// calories day by day; click on a day = opens it in the Log
const kcalPeriod = signal(Number(ls.get("kcalPeriod", 30)));
function KcalChart() {
  useEffect(() => { if (!daily.value) loadFood().catch((e) => fail(t("Pasti non caricati"), e)); }, []);
  const per = kcalPeriod.value, g = goals.value, days = daily.value, today = todayKey();
  if (!days) return html`<${Panel} title=${t("Calorie per giorno")}><${Loading} /><//>`;
  const list = days.slice(-per).map((x) => ({ key: x.date, v: x.calories, label: x.date === today ? t("oggi") : short(x.date) }));
  const logged = list.filter((x) => x.v > 0), avg = logged.length ? logged.reduce((s, x) => s + x.v, 0) / logged.length : null;
  return html`<${Panel} title=${t("Calorie per giorno")} right=${html`<span class="right">${avg != null ? t("media {n} kcal", { n: n0(avg) }) : ""}</span><${Seg} tiny value=${per} onChange=${(v) => { kcalPeriod.value = v; ls.set("kcalPeriod", String(v)); }} label=${t("Periodo")} options=${[[14, t("14 gg")], [30, t("30 gg")], [90, t("90 gg")]]} />`}>
    <div class="chart-pad"><${Spark} data=${list} goal=${g.calories} height=${150} onPick=${(d) => { day.value = d; go("#/food"); }} unit=" kcal" />
      <div class="muted" style="font-size:.75rem;margin-top:4px">${t("Tratteggio: obiettivo. Media sui giorni registrati. Clic su un giorno per aprirlo nel Registro.")}</div></div><//>`;
}

// ---------- water ----------
function WaterPanel() {
  const r = useApi("/api/water/daily?days=30");
  if (!r.data) return null;
  const w = r.data, today = todayKey();
  if (!w.days_logged) return null;                 // nothing logged: no panel
  return html`<${Panel} title=${html`${t("Acqua")} <small>(${t("30 giorni")})</small>`} right=${html`<span class="right">${t("media {n} ml", { n: n0(w.average_ml) })} · ${t("{a} di {b} giorni all'obiettivo", { a: w.days_at_goal, b: w.days_logged })}</span>`}>
    <div class="chart-pad"><${Bars} labels=${w.days.map((x) => (x.date === today ? t("oggi") : short(x.date)))} series=${[{ label: t("Acqua"), color: "var(--water, #3b82f6)", values: w.days.map((x) => x.ml) }]} goal=${w.goal_ml} height=${130} every=${5} unit=" ml" />
      <div class="muted" style="font-size:.75rem;margin-top:4px">${t("Tratteggio: obiettivo. Media sui giorni con acqua registrata.")}</div></div><//>`;
}

// ---------- progress: weight with moving average, weekly rate, calories against the target ----------
const wRange = signal(Number(ls.get("weightRange", 91)));
const dayNum = (k) => Math.round(dateOf(k).getTime() / 86400000);
const numDay = (n) => keyOf(new Date(n * 86400000 + 12 * 3600000));
function WeightDialog({ entry, onClose }) {
  const [f, setF] = useState(() => ({ day: entry?.day || todayKey(), value: entry?.value ?? "", waist_cm: entry?.waist_cm ?? "", body_fat_pct: entry?.body_fat_pct ?? "" }));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const num = (v) => (v === "" || v == null ? null : Number(String(v).replace(",", ".")));
  const save = async () => {
    try { await send("PUT", `/api/weight/${f.day}`, { value: num(f.value), waist_cm: num(f.waist_cm), body_fat_pct: num(f.body_fat_pct) }); notify(t("Peso salvato")); onClose(); }
    catch (e) { fail(t("Peso non salvato"), e); }
  };
  return html`<${Dialog} title=${entry ? t("Peso del {day}", { day: short(entry.day) }) : t("Registra il peso")} onClose=${onClose} onSubmit=${save}>
    <div class="f2"><label>${t("Giorno")} <input class="field" id="w-day" type="date" max=${todayKey()} value=${f.day} onChange=${set("day")} required disabled=${!!entry} /></label>
      <label>${t("Peso (kg)")} <input class="field" id="w-kg" type="number" step="0.1" min="25" max="400" value=${f.value} onInput=${set("value")} required autoFocus /></label></div>
    <div class="f2"><label>${t("Vita (cm, facoltativo)")} <input class="field" id="w-waist" type="number" step="0.5" min="30" max="250" value=${f.waist_cm} onInput=${set("waist_cm")} /></label>
      <label>${t("Grasso corporeo (%, facoltativo)")} <input class="field" id="w-bf" type="number" step="0.1" min="2" max="70" value=${f.body_fat_pct} onInput=${set("body_fat_pct")} /></label></div>
    <p class="note">${t("Un valore al giorno: se quel giorno c'è già, lo sostituisce. Pesati alla stessa ora, meglio al mattino.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${onClose}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`;
}
function WeightPanel() {
  const days = wRange.value, r = useApi(`/api/weight?days=${days}`, { keep: true });
  const [dlg, setDlg] = useState(null);
  const h = r.data, list = h ? [...h.entries].reverse() : [];
  const { part, pager } = usePage(list, 8);
  const del = async (e) => { try { await send("DELETE", `/api/weight/${e.day}`); notify(t("Peso del {day} eliminato", { day: short(e.day) })); } catch (err) { fail(t("Non eliminato"), err); } };
  const rate = h?.rate, [lo, hi] = h?.target_range_pct || [null, null];
  const inRange = rate && lo != null && rate.pct_per_week >= lo && rate.pct_per_week <= hi;
  const pct = (v) => `${v > 0 ? "+" : ""}${n2(v)}%`;
  const extra = (k) => h?.entries.some((e) => e[k] != null);
  return html`<${Panel} title=${t("Peso")} right=${html`<${Seg} tiny value=${days} onChange=${(v) => { wRange.value = v; ls.set("weightRange", String(v)); }} label=${t("Periodo")} options=${[[28, t("4 sett.")], [91, t("3 mesi")], [365, t("1 anno")], [0, t("tutto")]]} />
      <button class="btn primary sm" onClick=${() => setDlg({ entry: null })}>+ ${t("Peso")}</button>`}>
    ${!h ? html`<div class="empty">${t("Caricamento…")}</div>` : !h.entries.length ? html`<div class="empty">${t("Nessun peso in questo periodo. Registralo con + Peso.")}</div>` : html`
      <div class="pad weight-top">
        <div><span class="muted small">${t("Ultimo")}</span><b class="mono">${n1(h.latest)} kg</b></div>
        <div><span class="muted small">${t("Media 7 giorni")}</span><b class="mono">${n1(h.entries[h.entries.length - 1].avg)} kg</b></div>
        <div><span class="muted small">${t("Ritmo (4 settimane)")}</span><b class="mono">${rate ? `${rate.kg_per_week > 0 ? "+" : ""}${n2(rate.kg_per_week)} kg` : "–"}</b>
          <small class="muted">${rate ? `${pct(rate.pct_per_week)} ` : ""}${t("a settimana")}${lo != null ? ` · ${t("obiettivo da {a} a {b}", { a: pct(lo), b: pct(hi) })}` : ""}${rate ? ` · ${inRange ? t("nell'intervallo") : t("fuori dall'intervallo")}` : ""}</small></div></div>
      <div class="chart-pad"><${Line} height=${190} unit=" kg" xFmt=${(n) => short(numDay(n))} yFmt=${(v) => n1(v)}
        series=${[{ color: "var(--accent)", points: h.entries.map((e) => [dayNum(e.day), e.avg]) }, { color: "var(--muted)", dots: true, points: h.entries.map((e) => [dayNum(e.day), e.value]) }]} />
        <div class="legend"><span><i style="background:var(--accent)"></i>${t("media mobile 7 giorni")}</span><span><i style="background:var(--muted)"></i>${t("pesate")}</span></div></div>
      ${(extra("waist_cm") || extra("body_fat_pct")) && html`<div class="chart-pad grid2">
        ${extra("waist_cm") && html`<div><div class="lab-up">${t("Vita (cm)")}</div><${Line} height=${110} xFmt=${(n) => short(numDay(n))} yFmt=${(v) => n1(v)} unit=" cm" series=${[{ color: "var(--m-carbs)", points: h.entries.filter((e) => e.waist_cm != null).map((e) => [dayNum(e.day), e.waist_cm]) }]} /></div>`}
        ${extra("body_fat_pct") && html`<div><div class="lab-up">${t("Grasso corporeo (%)")}</div><${Line} height=${110} xFmt=${(n) => short(numDay(n))} yFmt=${(v) => n1(v)} unit="%" series=${[{ color: "var(--m-fat)", points: h.entries.filter((e) => e.body_fat_pct != null).map((e) => [dayNum(e.day), e.body_fat_pct]) }]} /></div>`}</div>`}
      <details class="more"><summary>${t("Pesate ({n})", { n: list.length })}</summary><table><tbody>${part.map((e) => html`<tr class="hov" key=${e.day}>
        <td>${F.wd.format(dateOf(e.day))}</td><td class="n mono"><b>${n1(e.value)}</b> kg</td><td class="n muted small">${[e.waist_cm != null && `${n1(e.waist_cm)} cm`, e.body_fat_pct != null && `${n1(e.body_fat_pct)}%`].filter(Boolean).join(" · ")}</td>
        <td class="acts"><${IconBtn} icon="edit" tip=${t("Modifica")} onClick=${() => setDlg({ entry: e })} /><${IconBtn} icon="trash" kind="danger" tip=${t("Elimina")} onClick=${() => del(e)} /></td></tr>`)}</tbody></table>${pager}</details>`}
    ${dlg && html`<${WeightDialog} entry=${dlg.entry} onClose=${() => setDlg(null)} />`}<//>`;
}
function ProgressPanel() {
  const weeks = { 28: 4, 91: 13, 365: 52, 0: 52 }[wRange.value] || 13, r = useApi(`/api/weight/progress?weeks=${weeks}`, { keep: true });
  if (!r.data) return null;
  const ws = r.data.weeks, label = (w) => short(w.week_start);
  if (!ws.some((w) => w.kcal != null)) return null;
  const trend = ws.filter((w) => w.weight_trend != null);
  return html`<${Panel} title=${t("Calorie e peso, settimana per settimana")}><div class="chart-pad">
    <div class="muted small" style="margin-bottom:6px">${t("Media delle calorie nei giorni registrati, tratteggio = obiettivo")}</div>
    <${Bars} labels=${ws.map(label)} series=${[{ label: "kcal", color: "var(--accent)", values: ws.map((w) => w.kcal || 0) }]} goal=${r.data.target_kcal} height=${150} every=${Math.ceil(ws.length / 8)} unit=" kcal" highlightLast=${true} />
    ${trend.length > 1 && html`<div class="muted small" style="margin:10px 0 6px">${t("Peso (media 7 giorni) a fine settimana")}</div>
      <${Line} height=${110} unit=" kg" xFmt=${(n) => short(numDay(n))} yFmt=${(v) => n1(v)} series=${[{ color: "var(--m-protein)", points: trend.map((w) => [dayNum(w.week_start), w.weight_trend]) }]} />`}
    <p class="note">${t("Se il peso non si muove come vuoi, guarda prima qui: calorie sopra o sotto l'obiettivo, e quanti giorni sono registrati davvero.")}</p></div><//>`;
}

// Analysis has two views: how it goes over time, and the nutrients of a period
export const StatsTabs = ({ current }) => html`<div><${Seg} value=${current} label=${t("Vista")} onChange=${(v) => go(v === "nutrients" ? "#/food/stats/nutrients" : "#/food/stats")} options=${[["trend", t("Andamento")], ["nutrients", t("Nutrienti")]]} /></div>`;

export function Stats() {
  const per = period.value;
  const r = useApi([`/api/food/stats/trends?period=${per}&n=12`, `/api/food/stats/summary?period=${per}`], { keep: true });
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/stats" sub=${t("Come cambia la tua alimentazione nel tempo.")} />
    <${StatsTabs} current="trend" />
    <${ScorePanel} />
    <${KcalChart} />
    <h2 class="sec-title">${t("Progressi")}</h2>
    <div class="grid2"><${WeightPanel} /><${ProgressPanel} /></div>
    <div><${Seg} value=${per} onChange=${(v) => { period.value = v; ls.set("foodStatsPeriod", v); }} label=${t("Periodo")} options=${[["week", t("Settimane")], ["month", t("Mesi")]]} /></div>
    <${Wait} r=${r}>${([tr, s]) => html`<div class="grid2"><${SummaryPanel} s=${s} /><${TrendPanel} tr=${tr} /></div>
      <div class="grid2"><${TypesPanel} tr=${tr} /><${TopPanel} /></div>`}<//>
    <${WaterPanel} /><${SuppCalendar} /><${Report} base="/api/nutrition" title=${t("Report dell'alimentazione")} />`;
}
