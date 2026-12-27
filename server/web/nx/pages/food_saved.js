// Meals → My meals: saved meals, catalog foods and supplements, one-tap logging.
import { html, useState, useEffect, n0, n1, cap, send, authFetch, notify, fail, later, PageHead, Panel, Seg, Dialog, IconBtn, Loading, usePage, go, t, mealLabel, unitLabel } from "../lib.js";
import { MACROS, LABEL, LETTER, MEAL_TYPES, fmtK, NutrientFields, sumVals, qty, cleanItem, draftItem, catalog, loadFood, logDialog, logAndReport, logCatalog, AddItems, ItemsTable, FoodOverlays } from "./food_common.js";
import { useApi } from "../lib.js";
import { TABS } from "./food.js";

const SUB = [["meals", t("Pasti salvati")], ["foods", t("Alimenti")], ["supplements", t("Integratori")]];
const HEAD = (keys) => keys.map((k) => html`<th class="n">${LETTER[k]}</th>`);

function SavedEditor({ initial, onClose }) {
  const [ed, setEd] = useState(() => ({ name: initial?.name || "", meal_type: initial?.meal_type || "", items: (initial?.items || []).map(draftItem) }));
  const save = async () => {
    if (!ed.name.trim()) { notify(t("Dai un nome al pasto"), true); return; }
    if (!ed.items.length) { notify(t("Aggiungi almeno un alimento"), true); return; }
    const body = { name: ed.name.trim(), meal_type: ed.meal_type || null, items: ed.items.map(cleanItem) };
    try { if (initial) await send("PATCH", `/api/food/saved/${initial.id}`, body); else await send("POST", "/api/food/saved", body); notify(t("«{name}» salvato", { name: body.name })); onClose(); }
    catch (e) { fail(t("Salvataggio non riuscito"), e); }
  };
  return html`<div class="draft" style="margin:12px">
    <b>${initial ? t("Modifica «{name}»", { name: initial.name }) : t("Nuovo pasto salvato")}</b>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><input class="field" style="flex:1;min-width:200px" placeholder=${t("Nome (es. Colazione solita)")} maxlength="120" value=${ed.name} onInput=${(e) => setEd({ ...ed, name: e.target.value })} autoFocus />
      <select class="field" value=${ed.meal_type} onChange=${(e) => setEd({ ...ed, meal_type: e.target.value })}><option value="">${t("(nessun tipo)")}</option>${MEAL_TYPES.map((x) => html`<option value=${x}>${mealLabel(x)}</option>`)}</select></div>
    ${ed.items.length ? html`<${ItemsTable} items=${ed.items} onChange=${(items) => setEd({ ...ed, items })} macros=${["calories", "protein", "carbs", "fat"]} />`
      : html`<p class="note">${t("Aggiungi gli alimenti qui sotto: cercali uno alla volta o descrivili con una frase.")}</p>`}
    <${AddItems} onAdd=${(items) => setEd((x) => ({ ...x, items: [...x.items, ...items] }))} />
    <div class="actions"><button type="button" class="btn" onClick=${onClose}>${t("Annulla")}</button><button type="button" class="btn primary" onClick=${save}>${t("Salva")}</button></div></div>`;
}

function SavedMeals() {
  const r = useApi("/api/food/saved");
  const [editing, setEditing] = useState(null);      // null, "new" or id
  const [hidden, setHidden] = useState([]);           // deleted, waiting for confirmation
  const list = (r.data?.meals || []).filter((m) => !hidden.includes(m.id));
  const { part, pager } = usePage(list, 15, [t("‹ Precedenti"), t("Successivi ›")]);
  const current = editing && editing !== "new" ? list.find((m) => m.id === editing) : null;
  const log = async (m) => {
    const where = await logDialog({ title: t("Registra «{name}»", { name: m.name }), mealType: m.meal_type, factor: true, items: m.items });
    if (where) { try { await logAndReport(`/api/food/saved/${m.id}/apply`, where, m.name); } catch (e) { fail(t("Registrazione non riuscita"), e); } }
  };
  const del = (m) => later(t("«{name}» eliminato", { name: m.name }), { apply: () => setHidden((h) => [...h, m.id]), revert: () => setHidden((h) => h.filter((x) => x !== m.id)), commit: () => authFetch(`/api/food/saved/${m.id}`, { method: "DELETE" }) });
  return html`<${Panel} title=${t("Pasti salvati")} right=${html`<span class="right">${list.length}</span><button class="btn primary sm" disabled=${!!editing} onClick=${() => setEditing("new")}>+ ${t("Aggiungi")}</button>`}>
    ${editing && html`<${SavedEditor} key=${editing} initial=${current} onClose=${() => setEditing(null)} />`}
    ${!r.data ? html`<div class="empty">${t("Caricamento…")}</div>` : list.length ? html`<div class="scroll"><table class="wide">
      <thead><tr><th>${t("Pasto")}</th><th>${t("Tipo")}</th>${HEAD(MACROS)}<th class="n">${t("Usato")}</th><th></th></tr></thead>
      <tbody>${part.map((m) => html`<tr class="hov" key=${m.id}>
        <td class="name"><b>${m.name}</b><span class="saved-items">${m.items.map((i) => `${i.name} ${qty(i.amount, i.unit)}`).join(" · ")}</span></td>
        <td>${m.meal_type ? mealLabel(m.meal_type) : html`<span class="muted">–</span>`}</td>${MACROS.map((k) => html`<td class="n">${fmtK(k, m.totals[k])}</td>`)}<td class="n">${m.use_count || 0}×</td>
        <td class="acts"><${IconBtn} icon="log" kind="go" tip=${t("Registra")} onClick=${() => log(m)} /><${IconBtn} icon="edit" tip=${t("Modifica")} onClick=${() => setEditing(m.id)} />
          <${IconBtn} icon="trash" kind="danger" tip=${t("Elimina")} onClick=${() => del(m)} /></td></tr>`)}</tbody></table></div>${pager}`
      : html`<div class="empty">${t("Nessun pasto salvato. Creane uno con + Aggiungi, oppure salva un pasto del Registro con la stella.")}</div>`}<//>`;
}

function CatalogDialog({ kind, item, onClose }) {
  const supp = kind === "supplement";
  const [f, setF] = useState(() => ({ name: item?.name || "", aliases: item?.aliases || "", default_unit: item?.default_unit || (supp ? "capsule" : "g"), default_amount: item?.default_amount || "", notes: item?.notes || "",
    nutrients_100g: item?.nutrients_100g || null, ...Object.fromEntries(MACROS.map((m) => [`${m}_100g`, item?.[`${m}_100g`] || ""])) }));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    const data = { ...f, kind, default_amount: Number(f.default_amount) || 0, ...Object.fromEntries(MACROS.map((m) => [`${m}_100g`, Number(f[`${m}_100g`]) || 0])) };
    try { if (item) await send("PATCH", `/api/food/catalog/${item.id}`, data); else await send("POST", "/api/food/catalog", data); notify(t("{name} salvato", { name: data.name })); onClose(); }
    catch (e) { fail(t("Non salvato"), e); }
  };
  return html`<${Dialog} wide title=${item ? t("Modifica «{name}»", { name: item.name }) : supp ? t("Nuovo integratore") : t("Nuovo alimento")} onClose=${onClose} onSubmit=${save}>
    <label>${t("Nome")} <input class="field" required maxlength="200" value=${f.name} onInput=${set("name")} placeholder=${supp ? t("es. Omega 3") : t("es. Pane integrale del forno")} autoFocus /></label>
    <label>${t("Alias")} <input class="field" value=${f.aliases} onInput=${set("aliases")} placeholder=${t("altri nomi, separati da virgola")} /></label>
    <div class="f2"><label>${t("Unità")} <input class="field" required value=${f.default_unit} onInput=${set("default_unit")} placeholder=${t("g, mg, capsule, UI…")} /></label>
      <label>${supp ? t("Dose fissa") : t("Porzione abituale")} <input class="field" type="number" step="any" min="0" value=${f.default_amount} onInput=${set("default_amount")} placeholder=${supp ? t("es. 2") : t("es. 50")} /></label></div>
    <div><div class="lab-up">${t("Valori per 100 g")}</div><div class="f5">${MACROS.map((m) => html`<label>${LABEL[m]}<input class="field numin" style="width:100%" type="number" step="any" min="0" value=${f[`${m}_100g`]} onInput=${set(`${m}_100g`)} /></label>`)}</div>
      ${!supp && html`<details class="nut-more"><summary>${t("Sale, zuccheri e vitamine")}</summary>${item?.ref_id && !f.nutrients_100g && html`<p class="note">${t("Vuoti: valgono quelli del prodotto nel database.")}</p>`}
        <${NutrientFields} value=${f.nutrients_100g || {}} onChange=${(v) => setF({ ...f, nutrients_100g: Object.values(v).some((x) => x != null) ? v : null })} /></details>`}</div>
    <label>${t("Note")} <input class="field" value=${f.notes} onInput=${set("notes")} placeholder=${t("conversioni, es. 1 capsula ≈ 1 g")} /></label>
    <p class="note">${supp ? t("Nome, unità e dose restano fissi: ogni registrazione usa la stessa dose. Per le capsule scrivi nelle note quanto pesa una unità («1 capsula ≈ 1 g»).") : t("L'IA dei pasti cerca qui prima che nel database. Nelle note «1 pz ≈ 118 g» fa capire quanto pesa un pezzo.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${onClose}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`;
}

// ---------- a food of My foods: photo, values and actions ----------
const isBarcode = (id) => /^\d{8,14}$/.test(id || "");
// the server keeps a copy of the Open Food Facts photo (or the user's meal photo): the browser never calls Open Food Facts
function ProductImage({ item }) {
  const [img, setImg] = useState(null);           // { url, source } | "none"
  useEffect(() => {
    if (!isBarcode(item.ref_id)) { setImg("none"); return; }
    let url = null, live = true;
    authFetch(`/api/food/images/${item.ref_id}`).then(async (r) => { url = URL.createObjectURL(await r.blob()); if (live) setImg({ url, source: r.headers.get("X-Image-Source") }); })
      .catch(() => live && setImg("none"));
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [item.ref_id]);
  if (!img) return html`<div class="prod-img ph" aria-hidden="true"></div>`;
  if (img === "none") return html`<div class="prod-img ph" aria-hidden="true">${(item.name || "?").trim().charAt(0).toUpperCase()}</div>`;
  return html`<figure class="prod-fig"><img class="prod-img" src=${img.url} alt=${item.name} />
    ${img.source === "off" && html`<figcaption>${t("Foto: contributori di Open Food Facts (CC BY-SA)")}</figcaption>`}</figure>`;
}
function FoodSheet({ item, onClose, onEdit, onDelete }) {
  useEffect(() => { const k = (e) => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  return html`<div class="sheet-bg" onClick=${onClose}></div>
    <div class="sheet prod" role="dialog" aria-label=${item.name}>
      <${ProductImage} item=${item} />
      <h3>${item.name}</h3>
      ${item.brand && html`<div class="muted small">${item.brand}</div>`}
      <div class="muted small">${item.default_amount ? t("Porzione abituale: {q}", { q: qty(item.default_amount, item.default_unit) }) : t("Nessuna porzione abituale")}</div>
      <div class="lab-up" style="margin-top:12px">${t("Valori per 100 g")}</div>
      <div class="g5" style="margin-top:6px">${MACROS.map((k) => html`<div><b>${fmtK(k, item[`${k}_100g`])}</b>${k === "calories" ? "kcal" : LABEL[k]}</div>`)}</div>
      ${item.notes && html`<p class="note">${item.notes}</p>`}
      <div class="sheet-acts">
        <button class="btn sm primary" onClick=${() => { onClose(); logCatalog(item); }}>${t("Registra")}</button>
        <button class="btn sm" onClick=${() => { onClose(); onEdit(); }}>${t("Modifica")}</button>
        ${isBarcode(item.ref_id) && html`<a class="btn sm" href=${`https://world.openfoodfacts.org/product/${item.ref_id}`} target="_blank" rel="noopener">${t("Apri su Open Food Facts")}</a>`}
        <span style="flex:1"></span>
        <button class="btn sm" style="color:var(--danger)" onClick=${() => { onClose(); onDelete(); }}>${t("Elimina")}</button></div>
    </div>`;
}

function CatalogTable({ kind }) {
  const supp = kind === "supplement";
  const [dlg, setDlg] = useState(null), [hidden, setHidden] = useState([]), [open, setOpen] = useState(null);
  const list = (catalog.value?.items || []).filter((c) => (supp ? c.kind === "supplement" : c.kind !== "supplement") && !hidden.includes(c.id));
  const { part, pager } = usePage(list, 15, [t("‹ Precedenti"), t("Successivi ›")]);
  const del = (c) => later(t("{name} eliminato", { name: c.name }), { apply: () => setHidden((h) => [...h, c.id]), revert: () => setHidden((h) => h.filter((x) => x !== c.id)), commit: () => authFetch(`/api/food/catalog/${c.id}`, { method: "DELETE" }) });
  return html`<${Panel} title=${supp ? t("Integratori") : t("Alimenti abituali")} right=${html`<span class="right">${list.length}</span><button class="btn primary sm" onClick=${() => setDlg({ item: null })}>+ ${t("Aggiungi")}</button>`}>
    <p class="note" style="padding:10px 12px 0">${supp ? t("Ogni integratore ha nome, unità e dose fissi: registrandolo (qui o dal Registro) si usa sempre la stessa dose, così le analisi restano coerenti. L'IA dei pasti li cerca per primi.") : t("Alimenti che mangi spesso, con i valori giusti per 100 g: l'IA dei pasti li cerca prima del database, e li registri con un tocco.")}</p>
    ${list.length ? html`<div class="scroll"><table class=${supp ? "" : "wide"}>
      <thead><tr><th>${t("Nome")}</th><th class="n">${supp ? t("Dose") : t("Porzione")}</th>${!supp && HEAD(MACROS)}<th></th></tr></thead>
      <tbody>${part.map((c) => html`<tr class="hov" key=${c.id}>
        <td class="name">${supp ? html`<b>${c.name}</b>` : html`<button class="plainbtn" onClick=${() => setOpen(c)}><b>${c.name}</b></button>${c.brand ? html` <span class="muted">· ${c.brand}</span>` : ""}`}${(c.aliases || c.notes) && html`<span class="sub">${[c.aliases, c.notes].filter(Boolean).join(" · ")}</span>`}</td>
        <td class="n">${c.default_amount ? qty(c.default_amount, c.default_unit) : html`<span class="muted">${unitLabel(c.default_unit)}</span>`}</td>
        ${!supp && MACROS.map((m) => html`<td class="n">${fmtK(m, c[`${m}_100g`])}</td>`)}
        <td class="acts"><${IconBtn} icon="log" kind="go" tip=${t("Registra")} onClick=${() => logCatalog(c)} /><${IconBtn} icon="edit" tip=${t("Modifica")} onClick=${() => setDlg({ item: c })} />
          <${IconBtn} icon="trash" kind="danger" tip=${t("Elimina")} onClick=${() => del(c)} /></td></tr>`)}</tbody></table></div>${pager}
      ${!supp && html`<div class="hintline">${t("Valori per 100 g. La porzione è quella proposta quando registri con un tocco.")} · ${t("clic sul nome per foto, valori e azioni")}</div>`}`
      : html`<div class="empty">${t("Ancora nessuno: aggiungilo con + Aggiungi.")}</div>`}
    ${dlg && html`<${CatalogDialog} kind=${kind} item=${dlg.item} onClose=${() => setDlg(null)} />`}
    ${open && html`<${FoodSheet} item=${open} onClose=${() => setOpen(null)} onEdit=${() => setDlg({ item: open })} onDelete=${() => del(open)} />`}<//>`;
}

export function Saved({ params }) {
  useEffect(() => { loadFood().catch((e) => fail(t("Pasti non caricati"), e)); }, []);
  const tab = SUB.some(([k]) => k === params[1]) ? params[1] : "meals";
  return html`<${PageHead} title=${t("Pasti")} tabs=${TABS} current="#/food/saved" sub=${t("Pasti, alimenti e integratori che ripeti spesso: si registrano con un tocco, senza IA, scegliendo pasto e giorno.")} />
    <div><${Seg} value=${tab} onChange=${(v) => go(`#/food/saved/${v}`)} label=${t("Elenco")} options=${SUB} /></div>
    ${tab === "meals" ? html`<${SavedMeals} />` : !catalog.value ? html`<${Loading} />` : html`<${CatalogTable} kind=${tab === "supplements" ? "supplement" : "food"} key=${tab} />`}
    <${FoodOverlays} />`;
}
