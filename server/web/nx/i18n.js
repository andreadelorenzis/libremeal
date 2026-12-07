// Translations. The Italian text in the code is the key; EN holds the English one (see en.js).
// t("Pasto salvato") -> "Meal saved" in English; t("{n} pasti", { n: 3 }) fills in the variables.
// The language is chosen in Settings and saved on the server; the copy in the browser draws the right language at once.
import { EN } from "./en.js";

const KEY = "lmLang";
const browser = () => ((navigator.language || "").toLowerCase().startsWith("it") ? "it" : "en");
let saved = null;
try { saved = localStorage.getItem(KEY); } catch (_) {}
export const lang = saved === "it" || saved === "en" ? saved : browser();
export const locale = lang === "it" ? "it-IT" : "en-GB";
document.documentElement.lang = lang;

const fill = (s, vars) => (vars ? s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m)) : s);
export function t(it, vars) {
  return fill(lang === "it" ? it : EN[it] ?? it, vars);
}
// singular or plural: tn(n, "{n} pasto", "{n} pasti")
export const tn = (n, one, many, vars) => t(n === 1 ? one : many, { n, ...vars });

// the server's language wins: if it differs from the one drawn, remember it and redraw
export function setLang(code, reload = true) {
  if (code !== "it" && code !== "en") return;
  try { localStorage.setItem(KEY, code); } catch (_) {}
  if (reload && code !== lang) location.reload();
}

// values saved in Italian in the database (meal types, units), shown in the current language
const MEAL_EN = { colazione: "breakfast", "spuntino mattina": "morning snack", pranzo: "lunch", "spuntino pomeriggio": "afternoon snack",
  cena: "dinner", "spuntino sera": "evening snack", pasto: "meal" };
export const mealLabel = (x) => (lang === "it" ? x || "pasto" : MEAL_EN[x || "pasto"] || x);
const UNIT_EN = { pz: "pc", capsula: "capsule", capsule: "capsules", compressa: "tablet", compresse: "tablets", fetta: "slice", fette: "slices",
  cucchiaio: "tbsp", cucchiai: "tbsp", cucchiaino: "tsp", cucchiaini: "tsp", bicchiere: "glass", tazza: "cup", porzione: "serving", bustina: "sachet", UI: "IU" };
export const unitLabel = (u) => (lang === "it" ? u : UNIT_EN[u] || u);
