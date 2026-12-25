// Barcode scanner: live camera where the browser allows it (HTTPS or localhost), otherwise a photo of the barcode.
// Codes are read on the device: BarcodeDetector where the browser has it, zxing-wasm (vendor/) everywhere else.
import { html, useState, useEffect, useRef, authJson, n0, Dialog, Icon, IconBtn, t } from "./lib.js";

const NATIVE = ["ean_13", "ean_8", "upc_a", "upc_e"];
const EVERY_MS = 120;           // pause between two reads of the camera
const PHOTO_MAX = 2000;         // px: a barcode in a phone photo stays readable, and the decoder stays fast

export const canScanLive = () => !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia);

// ---------- codes ----------
/** UPC-E (8 digits) expanded to the 12-digit UPC-A, like upce_to_upca in server/app/food/barcodes.py. */
export function upceToUpca(code) {
  const c = code.length === 7 ? `0${code}` : code, d = c.slice(1, 7), last = d[5];
  const body = "012".includes(last) ? `${d.slice(0, 2)}${last}0000${d.slice(2, 5)}`
    : last === "3" ? `${d.slice(0, 3)}00000${d.slice(3, 5)}`
    : last === "4" ? `${d.slice(0, 4)}00000${d[4]}`
    : `${d.slice(0, 5)}0000${last}`;
  return c[0] + body + (c[7] || "");
}
/** The last digit of EAN and UPC codes checks the others: a misread code fails here. */
export function validCheckDigit(code) {
  const d = [...code].map(Number), check = d.pop();
  return (10 - (d.reverse().reduce((s, x, i) => s + x * (i % 2 ? 1 : 3), 0) % 10)) % 10 === check;
}
/** A code as the food database stores it (UPC-A with a leading 0, 13 digits), or null if it is not a product code. */
export function productCode(format, raw) {
  let c = String(raw || "").replace(/\D/g, "");
  if (/upc.?e/i.test(format) && c.length <= 8) c = upceToUpca(c);
  if (![8, 12, 13].includes(c.length) || !validCheckDigit(c)) return null;
  return c.length === 12 ? `0${c}` : c;
}

// ---------- decoders ----------
async function nativeDecoder() {
  if (!("BarcodeDetector" in window)) return null;
  try {
    const has = await window.BarcodeDetector.getSupportedFormats();
    if (!NATIVE.every((f) => has.includes(f))) return null;
    const d = new window.BarcodeDetector({ formats: NATIVE });
    return async (canvas) => (await d.detect(canvas)).map((r) => productCode(r.format, r.rawValue));
  } catch (_) { return null; }
}
async function wasmDecoder() {
  const z = await import("./vendor/zxing.js");
  const wasm = new URL("./vendor/zxing_reader.wasm", import.meta.url).href;
  await z.prepareZXingModule({ overrides: { locateFile: (path, prefix) => (path.endsWith(".wasm") ? wasm : prefix + path) }, fireImmediately: true });
  return async (canvas) => (await z.readBarcodes(canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height),
    { formats: ["EAN13", "EAN8", "UPCA", "UPCE"], maxNumberOfSymbols: 4 })).map((r) => productCode(r.format, r.text));
}
let decoder = null;
async function decode(canvas) {
  decoder ||= nativeDecoder().then((d) => d || wasmDecoder());
  let codes;
  try { codes = await (await decoder)(canvas); }
  catch (_) {                                     // e.g. BarcodeDetector present but without its Play Services module
    decoder = wasmDecoder();
    try { codes = await (await decoder)(canvas); } catch (e) { decoder = null; throw e; }
  }
  return [...new Set(codes.filter(Boolean))];
}
function toCanvas(canvas, source, w, h, max = Infinity) {
  const k = Math.min(1, max / Math.max(w, h));
  canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
  canvas.getContext("2d", { willReadFrequently: true }).drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas;
}

// ---------- dialog ----------
const nameOf = (r) => [r.name, r.brand].filter(Boolean).join(" · ");

/** onDone(products) with the products found, onType() to write the name instead, onClose() to leave without adding. */
export function Scanner({ onDone, onType, onClose }) {
  const [found, setFound] = useState([]);         // [{ code, state: loading|ok|missing|error, row, error }]
  const [live, setLive] = useState(canScanLive() ? "starting" : "insecure");   // starting | on | insecure | denied | error
  const [note, setNote] = useState("");
  const video = useRef(), file = useRef(), seen = useRef(new Set());

  const update = (code, patch) => setFound((l) => l.map((x) => (x.code === code ? { ...x, ...patch } : x)));
  async function add(code) {
    if (seen.current.has(code)) return;
    seen.current.add(code);
    setNote("");
    navigator.vibrate?.(60);
    setFound((l) => [{ code, state: "loading" }, ...l]);
    try {
      const r = await authJson(`/api/food/foods/${code}`);
      update(code, { state: "ok", row: r });
    } catch (e) {
      update(code, /^404|Nessun prodotto|No product/.test(e.message) ? { state: "missing" } : { state: "error", error: e.message });
    }
  }
  const drop = (code) => { seen.current.delete(code); setFound((l) => l.filter((x) => x.code !== code)); };

  useEffect(() => {
    if (!canScanLive()) return;
    let alive = true, stream = null, last = [];
    const canvas = document.createElement("canvas");
    async function loop() {
      if (!alive) return;
      const v = video.current;
      if (v && v.readyState >= 2 && v.videoWidth) {
        try {
          const codes = await decode(toCanvas(canvas, v, v.videoWidth, v.videoHeight, 1280));
          if (!alive) return;
          codes.filter((c) => last.includes(c)).forEach(add);         // the same code twice in a row: not a misread
          last = codes;
        } catch (e) { if (alive) { setLive("error"); setNote(e.message); } stop(); return; }
      }
      setTimeout(loop, EVERY_MS);
    }
    const stop = () => { stream?.getTracks().forEach((x) => x.stop()); stream = null; };
    navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } })
      .then(async (s) => {
        stream = s;
        if (!alive) return stop();
        video.current.srcObject = s;
        await video.current.play().catch(() => {});
        setLive("on");
        loop();
      })
      .catch((e) => { if (alive) setLive(e.name === "NotAllowedError" ? "denied" : "error"); });
    return () => { alive = false; stop(); };
  }, []);

  async function onPhoto(e) {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    setNote(t("Leggo il codice…"));
    try {
      const img = await createImageBitmap(f);
      const codes = await decode(toCanvas(document.createElement("canvas"), img, img.width, img.height, PHOTO_MAX));
      setNote(codes.length ? "" : t("Nella foto non c'è un codice a barre leggibile: avvicinati e tienilo a fuoco."));
      codes.forEach(add);
    } catch (err) { setNote(`${t("Foto")}: ${err.message}`); }
  }

  const ok = found.filter((x) => x.state === "ok").map((x) => x.row), missing = found.some((x) => x.state === "missing");
  const problem = { insecure: t("La fotocamera dal vivo funziona solo in HTTPS o su localhost. Qui puoi fotografare il codice a barre."),
    denied: t("Il permesso per la fotocamera è negato: attivalo nelle impostazioni del browser, oppure fotografa il codice a barre."),
    error: t("La fotocamera non è disponibile. Puoi fotografare il codice a barre.") }[live];
  return html`<${Dialog} title=${t("Scansiona codici a barre")} onClose=${onClose} onSubmit=${() => ok.length && onDone(ok)}>
    ${problem ? html`<p class="notice" id="scan-problem">${problem}</p>`
      : html`<div class="scan-view"><video ref=${video} muted playsinline></video><i aria-hidden="true"></i></div>
        <p class="note">${live === "on" ? t("Inquadra il codice. Puoi scansionare più prodotti di seguito.") : t("Avvio la fotocamera…")}</p>`}
    <input type="file" ref=${file} id="scan-photo" accept="image/*" capture="environment" hidden onChange=${onPhoto} />
    ${problem && html`<button type="button" class="btn" onClick=${() => file.current?.click()}><${Icon} name="camera" /> ${t("Fotografa il codice")}</button>`}
    ${note && html`<p class="note" role="status">${note}</p>`}
    ${found.length > 0 && html`<ul class="scan-list" aria-live="polite">${found.map((x) => html`<li key=${x.code} class=${x.state}>
      <span class="grow">${x.state === "ok" ? nameOf(x.row) : x.state === "loading" ? t("Cerco il codice a barre {code}…", { code: x.code })
        : x.state === "missing" ? t("Il codice a barre {code} non è nel DB alimenti", { code: x.code }) : x.error}</span>
      ${x.state === "ok" && html`<span class="mono muted">${n0(x.row.calories_100g)} kcal/100 g</span>`}
      <${IconBtn} icon="x" kind="danger" tip=${t("Togli")} onClick=${() => drop(x.code)} /></li>`)}</ul>`}
    ${missing && html`<p class="note">${t("Per un prodotto che manca, scrivi il nome o fotografa il piatto: ci pensa l'analisi.")}</p>`}
    <div class="actions"><button type="button" class="btn" onClick=${onClose}>${t("Annulla")}</button>
      ${missing && html`<button type="button" class="btn" id="scan-type" onClick=${() => onType(ok)}>${t("Scrivi il nome")}</button>`}
      <button class="btn primary" id="scan-done" disabled=${!ok.length}>${ok.length > 1 ? t("Aggiungi {n} prodotti", { n: ok.length }) : t("Aggiungi")}</button></div><//>`;
}
