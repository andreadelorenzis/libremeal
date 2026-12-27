// Settings: appearance and language, profile (weight, goals), AI models, access, backups, food groups, food database.
import { html, signal, useState, useEffect, useRef, F, n0, useApi, authFetch, authJson, appConfig, send, invalidate, notify, fail, ask, getToken, setToken, signOut,
  aiModel, theme, photoSource, lang, setLang, t, PageHead, Panel, Seg, Dialog, IconBtn } from "../lib.js";

const Row = ({ title, hint, children }) => html`<div class="set-row"><span>${title}${hint && html`<small>${hint}</small>`}</span>${children}</div>`;

function Look() {
  const saveLang = async (code) => {
    try { await send("PUT", "/api/language", { language: code }, { refresh: false }); setLang(code); }
    catch (e) { fail(t("Lingua non salvata"), e); }
  };
  return html`<${Panel} title=${t("Aspetto e lingua")}><div class="pad set-rows">
    <${Row} title=${t("Tema")} hint=${t("«Sistema» segue l'impostazione del dispositivo.")}><${Seg} value=${theme.value} onChange=${(v) => (theme.value = v)} label=${t("Tema")} options=${[["system", t("Sistema")], ["light", t("Chiaro")], ["dark", t("Scuro")]]} /><//>
    <${Row} title=${t("Lingua")} hint=${t("Dell'interfaccia e delle risposte dell'IA: nomi degli alimenti, descrizioni delle foto, report settimanali.")}>
      <${Seg} value=${lang} onChange=${saveLang} label=${t("Lingua")} options=${[["en", "English"], ["it", "Italiano"]]} /><//>
    <${Row} title=${t("Foto del pasto")} hint=${t("Cosa apre il pulsante della foto nella barra.")}>
      <${Seg} value=${photoSource.value} onChange=${(v) => (photoSource.value = v)} label=${t("Foto del pasto")} options=${[["ask", t("Chiedi")], ["camera", t("Fotocamera")], ["gallery", t("Galleria")]]} /><//>
  </div><//>`;
}

function Profile() {
  const r = useApi("/api/profile");
  const [val, setVal] = useState(null);
  const cur = val ?? (r.data?.weight_kg != null ? String(r.data.weight_kg) : "");
  const save = async () => {
    const v = cur.trim() === "" ? null : Number(cur.replace(",", "."));
    if (v != null && !(v >= 25 && v <= 400)) { notify(t("Peso non valido"), true); return; }
    try { await send("PUT", "/api/profile", { weight_kg: v }); setVal(null); notify(v == null ? t("Peso rimosso") : t("Peso aggiornato")); }
    catch (e) { fail(t("Peso non salvato"), e); }
  };
  return html`<${Panel} title=${t("Profilo")}><div class="pad set-rows">
    <${Row} title=${t("Peso")} hint=${t("Per le proteine in g/kg e per l'andamento del peso nel punteggio. Aggiornalo quando ti pesi.")}>
      <span class="qty"><input class="field numin" style="border-color:var(--rule)" type="number" step="0.1" min="25" max="400" placeholder="–" value=${cur} onInput=${(e) => setVal(e.target.value)}
        onChange=${save} onKeyDown=${(e) => e.key === "Enter" && e.target.blur()} aria-label=${t("Peso")} /> <span class="u">kg</span></span><//>
    <${Row} title=${t("Obiettivi nutrizionali")} hint=${t("Calorie, proteine, carboidrati, grassi e fibre.")}><a class="btn sm" href="#/">${t("Apri nel Registro")}</a><//>
  </div><//>`;
}

const modelOpt = (m) => html`<option value=${m.id} disabled=${!m.available}>${m.label || m.id}${m.available ? "" : ` — ${m.problem}`}</option>`;
function Prefs() {
  const r = useApi("/api/prefs");
  const save = async (k, v) => { try { await send("PUT", "/api/prefs", { [k]: v }); notify(t("Impostazione salvata")); } catch (e) { fail(t("Impostazione non salvata"), e); } };
  if (!r.data) return null;
  return html`<${Panel} title=${t("Alimenti e acqua")}><div class="pad set-rows">
    <${Row} title=${t("Foto dei prodotti da Open Food Facts")} hint=${t("In I miei alimenti: il server scarica una volta la foto del prodotto dal suo codice a barre e la tiene. Open Food Facts vede solo il codice. Spento: nessuna richiesta.")}>
      <${Seg} value=${r.data.product_images ? "on" : "off"} onChange=${(v) => save("product_images", v === "on")} label=${t("Foto dei prodotti")} options=${[["on", t("Sì")], ["off", t("No")]]} /><//>
    <${Row} title=${t("Obiettivo d'acqua")} hint=${t("Al giorno. Riferimenti EFSA: 2 L per le donne, 2,5 L per gli uomini, da bevande e cibo insieme.")}>
      <span class="qty"><input class="field numin" style="border-color:var(--rule)" type="number" step="250" min="250" max="10000" value=${r.data.water_goal_ml}
        onChange=${(e) => { const v = Math.round(Number(e.target.value)); if (v >= 250 && v <= 10000) save("water_goal_ml", v); }} aria-label=${t("Obiettivo d'acqua")} /> <span class="u">ml</span></span><//>
  </div><//>`;
}

function Models() {
  const [ai, setAi] = useState(null);
  const loadAi = () => authJson("/api/ai-models").then(setAi);
  useEffect(() => { if (getToken()) loadAi().catch(() => {}); }, []);
  const saveAi = async (k, v) => { try { const out = await send("PUT", "/api/ai-models", { [k]: v }, { refresh: false }); setAi(out); if (k === "model") aiModel.value = v; invalidate(); notify(t("Modello aggiornato")); } catch (e) { fail(t("Modello non salvato"), e); } };
  const load = html`<button class="btn sm" onClick=${() => loadAi().catch((e) => fail(t("Modelli non caricati"), e))}>${t("Carica i modelli")}</button>`;
  return html`<${Panel} title=${t("Modelli IA")}><div class="pad set-rows">
    <${Row} title=${t("Modello")} hint=${t("Per l'analisi dei pasti, i report settimanali, i gruppi alimentari e le fibre.")}>
      ${ai ? html`<select class="field" value=${ai.model} onChange=${(e) => saveAi("model", e.target.value)}>${ai.models.map(modelOpt)}</select>` : load}<//>
    <${Row} title=${t("Modello per le foto dei pasti")} hint=${t("Descrive la foto in testo (alimenti e grammi stimati); poi l'analisi prosegue con il modello sopra. Solo modelli che leggono le immagini: Gemini o Claude con abbonamento.")}>
      ${ai ? html`<select class="field" value=${ai.photo_model} onChange=${(e) => saveAi("photo_model", e.target.value)}>${ai.photo_models.map(modelOpt)}</select>` : load}<//>
    ${onDevice() ? html`<${Keys} onSaved=${() => { loadAi().catch(() => {}); invalidate(); }} />` : html`<p class="note">${t("Chiavi e modelli si configurano nel file .env (GEMINI_API_KEY, ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN) o in data/models.json. Testi, foto e audio dei pasti vengono inviati al provider scelto.")}</p>`}
  </div><//>`;
}

// the Android app has no .env file: the keys are entered here (server/app/ai_keys.py) and never come back in full
const config = signal(null);
const onDevice = () => !!config.value?.on_device;
function Keys({ onSaved }) {
  const [k, setK] = useState(null), [edit, setEdit] = useState(null), [val, setVal] = useState({});
  useEffect(() => { authJson("/api/ai-keys").then(setK).catch((e) => fail(t("Chiavi non caricate"), e)); }, []);
  const save = async (body) => {
    try { setK(await send("PUT", "/api/ai-keys", body, { refresh: false })); setEdit(null); notify(t("Chiavi aggiornate")); onSaved(); }
    catch (e) { fail(t("Chiave non salvata"), e); }
  };
  const open = (what) => { setVal(what === "custom" ? { custom_url: k.custom_url, custom_model: k.custom_model } : {}); setEdit(what); };
  if (!k) return null;
  const row = (what, title, hint, cur, clear) => html`<${Row} title=${title} hint=${hint}><span style="display:flex;gap:8px;align-items:center"><span class="mono muted">${cur || t("non impostata")}</span>
    <button class="btn sm" id=${`key-${what}`} onClick=${() => open(what)}>${cur ? t("Cambia") : t("Imposta")}</button>
    ${cur && html`<${IconBtn} icon="x" kind="danger" tip=${t("Togli")} onClick=${() => save(clear)} />`}</span><//>`;
  const input = (name, label, props) => html`<label>${label} <input class="field" name=${name} value=${val[name] || ""} onInput=${(e) => setVal({ ...val, [name]: e.target.value })} autocomplete="off" autocapitalize="off" spellcheck=${false} ...${props} /></label>`;
  const title = { gemini: t("Chiave Gemini"), anthropic: t("Chiave Claude"), custom: t("Altro server") }[edit];
  return html`
    ${row("gemini", t("Chiave Gemini"), t("Gratis su aistudio.google.com. Serve anche per foto e note vocali."), k.gemini, { gemini: "" })}
    ${row("anthropic", t("Chiave Claude"), t("Da console.anthropic.com."), k.anthropic, { anthropic: "" })}
    ${row("custom", t("Altro server"), t("OpenAI, Ollama sulla rete di casa o un altro server compatibile."), k.custom_model, { custom_url: "", custom_model: "", custom_key: "" })}
    <p class="note">${t("Le chiavi restano sul telefono, fuori dai backup e dall'export. Testi, foto e audio dei pasti vengono inviati al provider scelto.")}</p>
    ${edit && html`<${Dialog} title=${title} onClose=${() => setEdit(null)} onSubmit=${() => save(val)}>
      ${edit === "custom" ? html`${input("custom_url", t("Indirizzo"), { type: "url", required: true, placeholder: "http://192.168.1.20:11434/v1" })}
        ${input("custom_model", t("Modello"), { required: true, placeholder: "qwen3:8b" })}${input("custom_key", t("Chiave (facoltativa)"), { type: "password" })}`
        : input(edit, t("Chiave"), { type: "password", required: true, autoFocus: true })}
      <div class="actions"><button type="button" class="btn" onClick=${() => setEdit(null)}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`}`;
}

// Android app: the diary on the phone, or the one of a LibreMeal server (server/app/connection.py). Switching reloads
// everything, because the pages come from the server too.
function Connection() {
  const app = config.value.app, server = app.mode === "server";
  const [dlg, setDlg] = useState(false), [list, setList] = useState(app.servers), [url, setUrl] = useState(app.url || app.servers[0]?.url || ""), [tok, setTok] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const restart = () => { setToken(""); history.replaceState(null, "", "/"); location.reload(); };
  const connect = async () => {
    setBusy(true); setErr("");
    // token left empty: the one remembered for this address, if any
    try { await send("PUT", "/api/app/connection", { url, token: tok.trim() || null }, { refresh: false }); restart(); }
    catch (e) { setErr(e.message); setBusy(false); }
  };
  const known = list.find((x) => x.url === url);
  const pick = (u) => { setUrl(u); setTok(""); setErr(""); };
  const forget = async () => {
    try { const s = await send("DELETE", `/api/app/servers?url=${encodeURIComponent(url)}`, undefined, { refresh: false }); setList(s.servers); pick(s.servers[0]?.url || ""); }
    catch (e) { setErr(e.message); }
  };
  const phone = async () => {
    if (!(await ask({ title: t("Usare il diario su questo telefono?"), ok: t("Usa il telefono"), text: t("Ritrovi il diario che c'era sul telefono, senza i pasti registrati sul server. Quelli restano sul server, e puoi ricollegarti quando vuoi.") }))) return;
    try { await send("DELETE", "/api/app/connection", undefined, { refresh: false }); restart(); } catch (e) { fail(t("Non riuscito"), e); }
  };
  return html`<${Panel} title=${t("Dove sta il diario")}><div class="pad set-rows" id="connection">
    <${Row} title=${server ? t("Sul tuo server") : t("Su questo telefono")} hint=${server ? app.url : t("Hai LibreMeal su un computer o un server? Collegalo, e l'app usa quel diario.")}>
      <span style="display:flex;gap:8px"><button class=${`btn sm ${server ? "" : "primary"}`} onClick=${() => { setErr(""); setDlg(true); }}>${server ? t("Cambia") : t("Collega un server")}</button>
      ${server && html`<button class="btn sm" onClick=${phone}>${t("Usa il telefono")}</button>`}</span><//>
    ${server && html`<p class="note">${t("Pasti, chiavi IA e impostazioni sono quelli del server: deve essere acceso e raggiungibile. Il diario del telefono è rimasto da parte.")}</p>`}
  </div>
  ${dlg && html`<${Dialog} title=${t("Collega un server")} onClose=${() => setDlg(false)} onSubmit=${connect}>
    ${list.length > 0 && html`<label>${t("Server già usati")} <span style="display:flex;gap:8px;align-items:center"><select class="field" id="servers" style="flex:1;min-width:0" value=${known ? url : ""} onChange=${(e) => pick(e.target.value)}>
      ${list.map((x) => html`<option value=${x.url} selected=${x.url === url}>${x.url}</option>`)}<option value="" selected=${!known}>${t("Nuovo server…")}</option></select>
      ${known && url !== app.url && html`<${IconBtn} icon="x" kind="danger" tip=${t("Togli dall'elenco")} onClick=${forget} />`}</span></label>`}
    <label>${t("Indirizzo")} <input class="field" name="url" value=${url} onInput=${(e) => setUrl(e.target.value)} required placeholder="http://192.168.1.20:8080" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck=${false} autoFocus /></label>
    <label>${t("Token (facoltativo)")} <input class="field" name="token" type="password" value=${tok} onInput=${(e) => setTok(e.target.value)} placeholder=${known?.has_token ? "••••••••" : ""} autocomplete="off" /></label>
    <p class="note">${t("È APP_TOKEN nel file .env del server. Sulla rete di casa di solito non serve; fuori casa sì.")}</p>
    ${!server && html`<p class="note">${t("Il diario di questo telefono non si perde e non si unisce a quello del server: resta da parte, e lo ritrovi tornando qui. Per portarlo sul server usa prima Esporta, poi Importa quando sei collegato: sostituisce i dati del server.")}</p>`}
    ${err && html`<p class="note" role="alert" style="color:var(--danger)">${err}</p>`}
    <div class="actions"><button type="button" class="btn" onClick=${() => setDlg(false)}>${t("Annulla")}</button><button class="btn primary" disabled=${busy}>${busy ? t("Collegamento…") : t("Collega")}</button></div><//>`}<//>`;
}

function Access() {
  const [dlg, setDlg] = useState(false), [tok, setTok] = useState(""), cur = getToken();
  return html`<${Panel} title=${t("Accesso")}><div class="pad set-rows">
    <${Row} title=${t("Token del server")} hint=${t("Serve da fuori casa, per leggere e modificare i dati. Resta salvato solo in questo browser.")}>
      <span style="display:flex;gap:8px;align-items:center"><span class="mono muted">${cur ? `••••••••${cur.slice(-4)}` : t("non impostato")}</span><button class="btn sm" onClick=${() => setDlg(true)}>${cur ? t("Cambia") : t("Imposta")}</button>
        ${cur && html`<button class="btn sm" onClick=${() => { signOut(); notify(t("Token dimenticato su questo browser")); setTok(" "); setTok(""); }}>${t("Dimentica")}</button>`}</span><//>
  </div>
  ${dlg && html`<${Dialog} title=${t("Token del server")} onClose=${() => setDlg(false)} onSubmit=${() => { setToken(tok.trim()); setDlg(false); setTok(""); notify(t("Token salvato in questo browser")); }}>
    <label>${t("Token")} <input class="field" type="password" value=${tok} onInput=${(e) => setTok(e.target.value)} required autocomplete="off" autoFocus /></label>
    <p class="note">${t("È il valore di APP_TOKEN nel file .env del server.")}</p>
    <div class="actions"><button type="button" class="btn" onClick=${() => setDlg(false)}>${t("Annulla")}</button><button class="btn primary">${t("Salva")}</button></div><//>`}<//>`;
}

const TAG = { "before-restore": () => t("prima del ripristino"), imported: () => t("importato") };
function Backups() {
  const r = useApi("/api/backups", { auth: true });
  const [busy, setBusy] = useState(false), [restore, setRestore] = useState(null), [word, setWord] = useState(""), [fresh, setFresh] = useState(null), [working, setWorking] = useState(false);
  const W = t("RIPRISTINA");
  const fmt = (iso) => `${F.shortY.format(new Date(iso))} ${F.time.format(new Date(iso))}`;
  const when = (b) => (b.created ? fmt(b.created) : b.name);
  const label = (b) => { const tag = b.name.replace(/^libremeal-\d{8}-\d{6}-?|\.db$/g, ""); return TAG[tag]?.() || tag.replace(/-/g, " "); };
  const now = async () => { setBusy(true); try { const made = await send("POST", "/api/backups", undefined); setFresh(made.name); notify(t("Backup creato ({mb} MB)", { mb: (made.size / 1048576).toFixed(1) })); } catch (e) { fail(t("Backup non riuscito"), e); } finally { setBusy(false); } };
  const doRestore = async () => {
    const b = restore; setRestore(null); setWord(""); setWorking(true);
    try { const out = await send("POST", `/api/backups/${encodeURIComponent(b.name)}/restore`, undefined); setFresh(out.safety_backup); setWorking(false);
      await ask({ title: t("Backup ripristinato"), cancel: false, text: t("I dati sono tornati com'erano il {when}. Lo stato di prima è salvato nel backup evidenziato («prima del ripristino»): se hai sbagliato, ripristina quello.", { when: when(b) }) });
    } catch (e) { setWorking(false); fail(t("Ripristino non riuscito, i dati non sono stati toccati"), e); }
  };
  const file = useRef();
  const importFile = async (e) => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f || !(await ask({ title: t("Importare questo file?"), ok: t("Importa"), text: t("I dati di adesso vengono sostituiti da quelli di {name}. Prima ne resta una copia qui sotto («prima del ripristino»).", { name: f.name }) }))) return;
    setWorking(true);
    try { const fd = new FormData(); fd.append("file", f); await authFetch("/api/backups/import", { method: "POST", body: fd }); notify(t("Dati importati")); invalidate(); }
    catch (err) { fail(t("Import non riuscito, i dati non sono stati toccati"), err); }
    finally { setWorking(false); }
  };
  const move = html`<div class="pad set-rows"><${Row} title=${t("Tutti i dati in un file")} hint=${t("Per tenerne una copia o spostarli su un altro telefono o server. Non si apre con altre app: si rilegge con Importa. Le chiavi IA non ci sono.")}>
    <span style="display:flex;gap:6px"><a class="btn sm" id="export" href="/api/backups/export" download>${t("Esporta")}</a><button class="btn sm" onClick=${() => file.current?.click()}>${t("Importa")}</button></span>
    <input type="file" ref=${file} id="import" hidden onChange=${importFile} /><//></div>`;
  return html`<${Panel} title=${t("Backup del database")} right=${html`<span style="margin-left:auto;display:flex;gap:6px"><a class="btn sm" href="/api/meals/export.csv" download="libremeal-meals.csv">${t("Esporta diario CSV")}</a><button class="btn sm" disabled=${busy || !r.data} onClick=${now}>${busy ? t("Backup in corso…") : t("Backup adesso")}</button></span>`}>
    ${r.error ? html`<div class="empty">${r.error.message}</div>` : !r.data ? html`<div class="empty">${t("Caricamento…")}</div>` : html`
      ${onDevice() && move}
      <p class="note" style="padding:10px 12px 0">${onDevice() ? t("Qui sotto le copie fatte con «Backup adesso», che restano sul telefono. Android salva i dati anche nel backup del tuo account Google, se è attivo.") : t("Ogni giorno a mezzanotte, o appena il server si riaccende, una copia in {dir}: uno al giorno per 7 giorni, uno a settimana per 4 settimane e l'ultimo «prima del ripristino».", { dir: r.data.dir })}</p>
      ${r.data.warning && html`<p class="note" style="padding:6px 12px 0">${r.data.warning}</p>`}
      ${r.data.backups.length ? html`<table><tbody>${r.data.backups.map((b) => html`<tr class="hov ${b.name === fresh ? "sel" : ""}"><td class="mono">${when(b)}</td>
        <td class="muted small">${label(b)}${b.restore && html`<br />${t("ripristino del {when}", { when: fmt(b.restore.restored_at) })}`}</td><td class="n mono">${(b.size / 1048576).toFixed(1)} MB</td>
        <td class="acts"><${IconBtn} icon="restore" tip=${t("Ripristina")} onClick=${() => setRestore(b)} /></td></tr>`)}</tbody></table>` : html`<div class="empty">${t("Ancora nessun backup.")}</div>`}`}
    ${working && html`<div class="scrim"><div class="dialog"><b>${t("Ripristino in corso… non chiudere la pagina")}</b></div></div>`}
    ${restore && html`<${Dialog} title=${t("Ripristinare questo backup?")} onClose=${() => { setRestore(null); setWord(""); }} onSubmit=${() => word === W && doRestore()}>
      <p class="note" style="font-size:.88rem">${t("Tutti i dati tornano com'erano il {when}: quello registrato dopo sparisce. Prima del ripristino il server salva una copia dello stato attuale, per poter tornare indietro.", { when: when(restore) })}</p>
      <label>${t("Per confermare scrivi")} <code>${W}</code><input class="field" value=${word} onInput=${(e) => setWord(e.target.value.trim())} autocomplete="off" autoFocus /></label>
      <p class="note">${word === W ? t("✓ Pulsante sbloccato") : word && !W.startsWith(word.toUpperCase()) ? t("Il testo non corrisponde") : word && word !== word.toUpperCase() ? t("Scrivilo in maiuscolo") : ""}</p>
      <div class="actions"><button type="button" class="btn" onClick=${() => { setRestore(null); setWord(""); }}>${t("Annulla")}</button><button class="btn danger" disabled=${word !== W}>${t("Ripristina")}</button></div><//>`}<//>`;
}

function Groups() {
  const r = useApi("/api/food/groups");
  const st = r.data?.status;
  useEffect(() => { if (st?.running) { const id = setTimeout(invalidate, 3000); return () => clearTimeout(id); } }, [st?.running, st?.done]);
  const run = async () => { try { const out = await send("POST", "/api/food/groups/backfill"); notify(out.started ? t("Classificazione avviata") : t("Già in corso")); } catch (e) { fail(t("Non avviata"), e); } };
  return html`<${Panel} title=${t("Gruppi alimentari")} right=${html`<button class="btn sm" style="margin-left:auto" disabled=${!r.data || st?.running} onClick=${run}>${st?.running ? `${t("In corso…")} ${st.done}/${st.todo}` : t("Classifica adesso")}</button>`}>
    <div class="pad"><p class="note">${t("Ogni alimento dei pasti ha un gruppo (frutta, verdura, cereali integrali, carne rossa…) per il punteggio e le analisi. L'IA lo assegna analizzando il pasto; quelli senza gruppo si classificano all'avvio del server o da qui.")}</p>
      ${r.data && html`<p style="margin:8px 0 0">${r.data.missing ? t("{n} alimenti senza gruppo.", { n: r.data.missing }) : t("✓ Tutti gli alimenti hanno un gruppo.")}${st?.error && html` <span style="color:var(--danger)">${t("Ultimo tentativo non riuscito:")} ${st.error}</span>`}</p>`}</div><//>`;
}

// the food database downloaded on first start: status only, no automatic warning
const DL_TEXT = { ready: "pronto", not_configured: "download non configurato", idle: "in attesa del riavvio", waiting: "in coda", verifying: "verifica del checksum…", installing: "installazione…" };
const mb = (b) => `${(b / 1048576).toFixed(0)} MB`;
function dlText(d) {
  if (d.status === "downloading") return d.total ? t("download {pct}% ({done} di {total})", { pct: Math.floor((100 * d.done) / d.total), done: mb(d.done), total: mb(d.total) }) : t("download {done}", { done: mb(d.done || 0) });
  if (d.status === "error") return t("non riuscito: {error}. Si riprova al prossimo riavvio.", { error: d.error });
  return DL_TEXT[d.status] ? t(DL_TEXT[d.status]) : d.status;
}
function Downloads() {
  const r = useApi("/api/config");
  const list = r.data?.downloads || [];
  const busy = list.some((d) => !["ready", "not_configured", "error", "idle"].includes(d.status));
  useEffect(() => { if (busy) { const id = setTimeout(invalidate, 2000); return () => clearTimeout(id); } }, [busy, r.data]);
  return html`<${Panel} title=${t("Database alimenti")}><div class="pad set-rows">
    ${list.map((d) => html`<${Row} title=${d.name === "nutrients_db" ? t("Sale, zuccheri e vitamine") : t("Alimenti")} hint=${d.name === "nutrients_db" ? t("I valori dichiarati oltre ai macro, per gli stessi alimenti.") : t("3,16 milioni di alimenti da Open Food Facts e USDA, per la ricerca e l'analisi dei pasti.")}><span class="muted small">${dlText(d)}</span><//>`)}
    <p class="note">${t("Si scarica da solo al primo avvio del server, se manca (indirizzo in FOOD_DB_URL nel file .env).")}</p>
  </div><//>`;
}

// Android app: the tiers of the food database (server/app/food/tiers.py)
const TIER = { base: () => t("Base"), europe: () => t("Europa"), world: () => t("Mondo") };
const TIER_HINT = { base: () => t("Alimenti generici e prodotti più comuni. È già nell'app."), europe: () => t("Aggiunge i prodotti venduti in Europa."), world: () => t("Tutti i prodotti, da ogni paese.") };
const TIER_BUSY = ["waiting", "downloading", "verifying", "installing"];
function Tiers() {
  const [d, setD] = useState(null);
  const load = () => authJson("/api/food/db").then(setD).catch((e) => fail(t("DB alimenti non caricato"), e));
  const busy = d?.tiers.some((x) => TIER_BUSY.includes(x.status));
  useEffect(() => { load(); }, []);
  useEffect(() => { if (busy) { const id = setTimeout(load, 1000); return () => clearTimeout(id); } }, [d]);
  const act = async (method, path) => { try { setD(await send(method, path, undefined, { refresh: false })); } catch (e) { fail(t("Non riuscito"), e); } };
  const remove = async (x) => { if (await ask({ title: t("Eliminare questo DB alimenti?"), ok: t("Elimina"), text: t("Si liberano {size}. I pasti salvati restano, e puoi riscaricarlo quando vuoi.", { size: mb(x.db_bytes) }) })) act("DELETE", `/api/food/db/${x.tier}`); };
  if (!d) return html`<${Panel} title=${t("Database alimenti")}><div class="empty">${t("Caricamento…")}</div><//>`;
  return html`<${Panel} title=${t("Database alimenti")}><div class="pad set-rows" id="tiers">
    ${d.tiers.map((x) => { const running = TIER_BUSY.includes(x.status), size = x.installed ? t("{n} alimenti, {size} sul telefono", { n: n0(x.foods), size: mb(x.db_bytes) }) : t("{n} alimenti, {down} da scaricare, {size} sul telefono", { n: n0(x.foods), down: mb(x.download_bytes), size: mb(x.db_bytes) });
      return html`<${Row} key=${x.tier} title=${TIER[x.tier]()} hint=${`${TIER_HINT[x.tier]()} ${size}.`}><span style="display:flex;gap:8px;align-items:center" data-tier=${x.tier}>
        ${x.tier === d.active && html`<span class="tag">${t("in uso")}</span>`}
        ${running ? html`<span class="muted small" role="status">${dlText(x)}</span><button class="btn sm" onClick=${() => act("DELETE", `/api/food/db/${x.tier}`)}>${t("Annulla")}</button>`
          : x.installed ? x.removable && html`<button class="btn sm" onClick=${() => remove(x)}>${t("Elimina")}</button>`
          : html`<button class="btn sm" disabled=${busy} onClick=${() => act("POST", `/api/food/db/${x.tier}/download`)}>${x.partial_bytes ? t("Riprendi") : t("Scarica")}</button>`}</span><//>
        ${x.status === "error" && html`<p class="note" style="color:var(--danger)">${x.error}</p>`}`; })}
    <p class="note">${t("Puoi cambiare quando vuoi: i pasti e i tuoi alimenti restano. Tieni aperta l'app durante il download; se si interrompe, riprende da dove era.")}</p>
  </div><//>`;
}

// the running version, useful when reporting a problem; release builds link to their notes
function Version() {
  const v = useApi("/api/config").data?.version;
  if (!v) return null;
  const notes = v === "dev" ? "https://github.com/andreadelorenzis/libremeal/blob/main/CHANGELOG.md" : `https://github.com/andreadelorenzis/libremeal/releases/tag/v${v}`;
  return html`<p class="muted small" style="text-align:center;margin:18px 0 4px">LibreMeal ${v} · <a href=${notes} target="_blank" rel="noopener">${t("Novità")}</a></p>`;
}

export function Settings() {
  useEffect(() => { appConfig().then((c) => (config.value = c)); }, []);
  if (!config.value) return html`<${PageHead} title=${t("Impostazioni")} />`;
  return html`<${PageHead} title=${t("Impostazioni")} />
    <div class="grid2"><div class="stack">${config.value.app && html`<${Connection} />`}<${Look} /><${Profile} /><${Prefs} /><${onDevice() ? Tiers : Downloads} /></div><div class="stack"><${Models} />${!config.value.app && html`<${Access} />`}<${Backups} /><${Groups} /></div></div>
    <${Version} />`;
}
