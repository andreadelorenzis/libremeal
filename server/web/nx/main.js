// App startup: for each address finds the page in ROUTES and draws it with Preact in #nx-app.
import { html, render, signal, Icon, Toast, TokenDialog, AskDialog, appConfig, enter, setLang, ss, t } from "./lib.js";

const ROUTES = [
  { re: /^\/(?:food)?$/, load: () => import("./pages/food.js"), comp: "MealLog" },
  { re: /^\/food\/saved(?:\/(meals|foods|supplements))?$/, load: () => import("./pages/food_saved.js"), comp: "Saved" },
  { re: /^\/food\/plan$/, load: () => import("./pages/food_plan.js"), comp: "Plan" },
  { re: /^\/food\/plan\/shopping$/, load: () => import("./pages/food_plan.js"), comp: "Shopping" },
  { re: /^\/food\/stats\/nutrients$/, load: () => import("./pages/food_nutrients.js"), comp: "Nutrients" },
  { re: /^\/food\/stats$/, load: () => import("./pages/food_stats.js"), comp: "Stats" },
  { re: /^\/settings$/, load: () => import("./pages/settings.js"), comp: "Settings", section: "settings" },
];

const page = signal(null);          // { Comp, params, query, path, section }
let seq = 0;

const NotFound = () => html`<div class="empty" style="padding:48px 16px">${t("Pagina non trovata.")} <a href="#/">${t("Torna al Registro")}</a></div>`;

function match(path) {
  for (const r of ROUTES) { const m = r.re.exec(path); if (m) return { r, m }; }
  return null;
}

// scroll position for each history entry: going back resumes where you were
const scrollPos = {};
let scrollId = null;
addEventListener("scroll", () => { if (scrollId) scrollPos[scrollId] = scrollY; }, { passive: true });
function restoreScroll() {
  let id = history.state?.nx;
  const back = !!id;
  if (!id) { id = `n${Date.now()}${++seq}`; history.replaceState({ nx: id }, ""); }
  scrollId = id;
  const y = back ? scrollPos[id] || 0 : 0;
  scrollTo(0, y);
  if (y) [60, 250, 600, 1200].forEach((ms) => setTimeout(() => { if (scrollId === id && Math.abs(scrollY - y) > 4 && document.body.scrollHeight > y) scrollTo(0, y); }, ms));
}

async function show() {
  const my = ++seq;
  const h = location.hash || "#/";
  const [path, query = ""] = h.slice(1).split("?");
  const hit = match(path || "/");
  if (!hit) {
    page.value = { Comp: NotFound, params: null, query: new URLSearchParams(query), path, section: null };
    restoreScroll();
    return;
  }
  let mod;
  try { mod = await hit.r.load(); }
  catch (e) {                                 // server gone: the reload shows the browser's error, or the Android app's page
    if (Date.now() - ss.get("reloaded", 0) < 10000) throw e;
    ss.set("reloaded", Date.now()); location.reload(); return;
  }
  if (my !== seq) return;
  const section = hit.r.section || "food";
  document.documentElement.dataset.section = "food";      // one accent color (green) for the whole app
  page.value = { Comp: mod[hit.r.comp], params: hit.m, query: new URLSearchParams(query), path, section };
  restoreScroll();
}

function Topbar() {
  const p = page.value;
  return html`<header class="topbar"><a class="brand" href="#/"><img src="icon.svg" alt="" width="22" height="22" /> <span>Libre<b>Meal</b></span></a>
    <div class="nav" role="navigation"></div>
    <a class="gear ${p?.section === "settings" ? "on" : ""}" href="#/settings" title=${t("Impostazioni")} aria-label=${t("Impostazioni")}><${Icon} name="gear" size=${19} /></a></header>`;
}

function App() {
  const p = page.value;
  return html`<${Topbar} /><main class="shell">${p && html`<${p.Comp} params=${p.params} query=${p.query} path=${p.path} key=${p.path} />`}</main>
    <${Toast} /><${TokenDialog} /><${AskDialog} />`;
}

// the server's language wins over the one guessed from the browser (reloads once if they differ)
appConfig().then((c) => c?.language && setLang(c.language));
render(html`<${App} />`, document.getElementById("nx-app"));
enter().finally(() => { addEventListener("hashchange", show); show(); });
