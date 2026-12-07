// LibreMeal demo: the real app (the same files as server/web) with a fake server in the browser.
// - the clock is frozen to the day the data was recorded (scripts/demo/record.py), so "today" has meals;
// - GET requests are answered from data.json; saving, editing and deleting change it in memory;
// - "Analyze" replays analysis.json: a real run of the pipeline (database searches, numbers) recorded with
//   scripts/demo/analysis.py, so the steps and values are the ones the app really produces.
// Nothing leaves the browser and everything resets on reload.
(() => {
  const FROZEN = new Date(2026, 11, 7, 13, 40).getTime();     // local time, wherever the visitor is
  const TZ = "+01:00";                                         // the recorded data's timezone (Europe/Rome, December)
  const QUERY = "pizza margherita last night, oats with a banana and milk this morning";
  const NO_AI = "Voice and photos need a real AI model: install LibreMeal to try them.";
  const realFetch = window.fetch.bind(window);

  // ---- frozen clock: the time still moves, starting from FROZEN ----
  const RealDate = Date;
  const offset = FROZEN - RealDate.now();
  class DemoDate extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(RealDate.now() + offset); }
    static now() { return RealDate.now() + offset; }
  }
  window.Date = DemoDate;

  // the bar starts with a sentence ready to analyze; the language picked in Settings survives the reload it causes
  try {
    localStorage.setItem("foodText", QUERY);
    localStorage.removeItem("lmToken");
  } catch (_) {}

  const ready = Promise.all([realFetch("data.json").then((r) => r.json()), realFetch("analysis.json").then((r) => r.json())]);
  let db = null, run = null, analysis = null, nextId = 100000;

  const MACROS = ["calories", "protein", "carbs", "fat", "fiber"];
  const TYPICAL = { colazione: "08:00", "spuntino mattina": "10:30", pranzo: "13:00", "spuntino pomeriggio": "17:15", cena: "21:00", "spuntino sera": "22:30" };
  const r2 = (x) => Math.round(x * 100) / 100, r1 = (x) => Math.round(x * 10) / 10;
  const today = () => { const d = new DemoDate(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

  const calc = (it) => { for (const m of MACROS) it[m] = r2(((it[`base_${m}_100g`] || 0) * (it.amount_g || 0)) / 100); return it; };
  const item = ({ g_per_unit, ...src }) => calc({ ...src, id: nextId++ });
  const totals = (items) => Object.fromEntries(MACROS.map((m) => [m, r1(items.reduce((a, i) => a + (i[m] || 0), 0))]));
  const meals = () => db["/api/meals?limit=400"].meals;

  function refreshDay(date) {
    const ms = meals().filter((m) => m.local_time.slice(0, 10) === date);
    const items = ms.flatMap((m) => m.items), tot = totals(items);
    const supplements = items.filter((i) => i.kind === "supplement")
      .map((i) => ({ name: i.name, unit: i.unit, amount: i.amount, catalog_id: Number(String(i.ref_id || "").split(":")[1]) || null }));
    const daily = db["/api/meals/daily?days=90"].days.find((d) => d.date === date);
    if (daily) Object.assign(daily, { meals: ms.length, ...tot, supplements });
    const goals = db["/api/food/goals?days=7"], g = goals.days?.find((d) => d.date === date);
    if (g) Object.assign(g, { meals: ms.length, ...tot, percent: Object.fromEntries(MACROS.map((m) => [m, goals.targets[m] ? Math.round((100 * tot[m]) / goals.targets[m]) : 0])) });
    if (date === today()) db["/api/food/catalog"].taken_today = supplements.map((s) => s.catalog_id).filter(Boolean);
  }

  // saves like the server: a meal of the same type on the same day gets the new items
  function logMeal({ day, time, eaten_at, meal_type, raw_text, items }) {
    const local = (eaten_at || `${day || today()}T${time || TYPICAL[meal_type] || "13:00"}`).slice(0, 16);
    const date = local.slice(0, 10), list = meals();
    let meal = list.find((m) => m.local_time.slice(0, 10) === date && m.meal_type === meal_type), created = false;
    if (meal) {
      meal.items.push(...items.map(item));
      if (raw_text) meal.raw_text = [meal.raw_text, raw_text].filter(Boolean).join(" + ");
    } else {
      const lt = `${local}:00${TZ}`;
      meal = { id: nextId++, eaten_at: new RealDate(lt).toISOString().replace(".000Z", "Z"), local_time: lt, meal_type, raw_text: raw_text || "", source: "dashboard", items: items.map(item) };
      list.push(meal);
      list.sort((a, b) => b.local_time.localeCompare(a.local_time));
      created = true;
    }
    meal.totals = totals(meal.items);
    refreshDay(date);
    return { meal, created };
  }

  function findItem(id) {
    for (const m of meals()) { const i = m.items.findIndex((x) => x.id === id); if (i >= 0) return { m, i }; }
    return null;
  }
  function dropEmpty(m) {
    const list = meals();
    if (!m.items.length) list.splice(list.indexOf(m), 1); else m.totals = totals(m.items);
    refreshDay(m.local_time.slice(0, 10));
  }

  // the recorded analysis, replayed at its real pace
  function analysisState(after = 0) {
    const a = analysis;
    if (!a) return null;
    const secs = (RealDate.now() - a.started) / 1000;
    const steps = run.steps.filter((s) => s.t <= secs);
    const done = a.status === "running" && secs >= run.result.t + 0.3;
    if (done) a.status = "done";
    return { id: a.id, status: a.status, query: a.query, steps: steps.slice(after), n_steps: steps.length,
      result: a.status === "done" ? structuredClone(run.result) : null, draft: a.draft || null, error: null, created_at: new RealDate(a.started).toISOString() };
  }

  function search(q) {
    const key = `/api/food/search?q=${encodeURIComponent(q.trim().toLowerCase())}`;
    if (db[key]) return db[key];
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const results = Object.entries(db).filter(([k]) => k.startsWith("/api/food/search?q=")).flatMap(([, v]) => v.results)
      .filter((r, i, all) => all.findIndex((x) => x.id === r.id) === i)
      .filter((r) => words.some((w) => `${r.name} ${r.brand || ""}`.toLowerCase().includes(w)));
    return { results };
  }

  function answer(method, path, query, body) {
    const p = path, full = p + (query ? `?${query}` : "");
    let m;
    if (method === "GET") {
      if (p === "/api/food/analyses/current") return { analysis: analysis && ["running", "done"].includes(analysis.status) ? analysisState() : null };
      if ((m = p.match(/^\/api\/food\/analyses\/(\d+)$/))) return analysisState(Number(new URLSearchParams(query).get("after")) || 0);
      if (p === "/api/food/search") return search(new URLSearchParams(query).get("q") || "");
      if (p === "/api/config") return { ...db[p], language: sessionStorage.getItem("demoLang") || db[p].language };
      if (db[full] !== undefined) return db[full];
      const same = Object.keys(db).find((k) => k.split("?")[0] === p);
      if (same) return db[same];
      return [404, { detail: "Not available in the demo" }];
    }
    // writes
    if (p === "/api/food/analyses" && method === "POST") {
      analysis = { id: nextId++, query: body.query, status: "running", started: RealDate.now(), draft: null };
      if (body.query.trim().toLowerCase() !== run.query.toLowerCase()) {
        // only the prepared sentence has a recorded analysis: say so instead of pretending
        analysis.status = "error";
        return { ...analysisState(), status: "error", error: "The demo has one prepared analysis: use the sentence that was in the bar (install LibreMeal for your own)." };
      }
      return analysisState();
    }
    if ((m = p.match(/^\/api\/food\/analyses\/(\d+)\/draft$/))) { if (analysis) analysis.draft = body.draft; return analysisState(); }
    if ((m = p.match(/^\/api\/food\/analyses\/(\d+)\/close$/))) { if (analysis) analysis.status = "closed"; return { ok: true }; }
    if (p === "/api/meals" && method === "POST") return logMeal(body).meal;
    if ((m = p.match(/^\/api\/meals\/(\d+)$/))) {
      const meal = meals().find((x) => x.id === Number(m[1]));
      if (!meal) return [404, { detail: "Meal not found" }];
      if (method === "DELETE") { meal.items = []; dropEmpty(meal); return 204; }
      const was = meal.local_time.slice(0, 10);
      if (body.meal_type) meal.meal_type = body.meal_type;
      if (body.eaten_at) { meal.local_time = `${body.eaten_at.slice(0, 16)}:00${TZ}`; meal.eaten_at = new RealDate(meal.local_time).toISOString().replace(".000Z", "Z"); }
      meals().sort((a, b) => b.local_time.localeCompare(a.local_time));
      refreshDay(was); refreshDay(meal.local_time.slice(0, 10));
      return meal;
    }
    if ((m = p.match(/^\/api\/meals\/(\d+)\/items$/))) {
      const meal = meals().find((x) => x.id === Number(m[1]));
      meal.items.push(...body.items.map(item)); dropEmpty(meal);
      return meal;
    }
    if ((m = p.match(/^\/api\/meal-items\/(\d+)$/))) {
      const f = findItem(Number(m[1]));
      if (!f) return [404, { detail: "Item not found" }];
      const it = f.m.items[f.i];
      if (method === "DELETE") { f.m.items.splice(f.i, 1); dropEmpty(f.m); return 204; }
      const ratio = it.amount ? (it.amount_g || 0) / it.amount : 1;
      Object.assign(it, body);
      if (body.amount !== undefined && body.amount_g === undefined) it.amount_g = r2(body.amount * ratio);
      calc(it);
      dropEmpty(f.m);
      return it;
    }
    if ((m = p.match(/^\/api\/meal-items\/(\d+)\/move$/))) {
      const f = findItem(Number(m[1])), to = meals().find((x) => x.id === body.meal_id);
      if (f && to) { const [it] = f.m.items.splice(f.i, 1); to.items.push(it); dropEmpty(f.m); dropEmpty(to); }
      return { ok: true };
    }
    if ((m = p.match(/^\/api\/food\/catalog\/(\d+)\/apply$/))) {
      const c = db["/api/food/catalog"].items.find((x) => x.id === Number(m[1]));
      const amount = body.amount || c.default_amount || 100, unit = c.default_unit || "g";
      const grams = unit === "g" || unit === "ml" ? amount : unit === "mg" ? amount / 1000 : 0;
      return logMeal({ ...body, meal_type: body.meal_type, items: [{ kind: c.kind, source: "catalog", ref_id: `catalog:${c.id}`, name: c.name, brand: "", amount, unit, amount_g: grams,
        estimated_amount: false, food_group: c.food_group || "", ...Object.fromEntries(MACROS.map((k) => [`base_${k}_100g`, c[`${k}_100g`] || 0])) }] });
    }
    if ((m = p.match(/^\/api\/food\/saved\/(\d+)\/apply$/))) {
      const s = db["/api/food/saved"].meals.find((x) => x.id === Number(m[1])), k = body.factor || 1;
      return logMeal({ ...body, meal_type: body.meal_type || s.meal_type, raw_text: s.name,
        items: s.items.map(({ id, ...i }) => ({ ...i, amount: r2(i.amount * k), amount_g: r2(i.amount_g * k) })) });
    }
    if (p === "/api/language") { sessionStorage.setItem("demoLang", body.language); return { language: body.language }; }
    if (p === "/api/food/transcribe" || p === "/api/food/photo") return [400, { detail: NO_AI }];
    if (p === "/api/food/goals" && method === "PUT") { Object.assign(db["/api/food/goals?days=7"].goals, body); return db["/api/food/goals?days=7"]; }
    if (p === "/api/profile" && method === "PUT") { Object.assign(db["/api/profile"], body); return db["/api/profile"]; }
    if (p === "/api/ai-models" && method === "PUT") { Object.assign(db["/api/ai-models"], body); return db["/api/ai-models"]; }
    return { ok: true };
  }

  window.fetch = async (input, opts = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (!url.pathname.startsWith("/api/") && !url.pathname.includes("/api/")) return realFetch(input, opts);
    const [data, rec] = await ready;
    if (!db) { db = data; run = rec; }
    const path = url.pathname.slice(url.pathname.indexOf("/api/"));
    const method = (opts.method || "GET").toUpperCase();
    let body = null;
    if (typeof opts.body === "string") { try { body = JSON.parse(opts.body); } catch (_) {} }
    await new Promise((r) => setTimeout(r, method === "GET" ? 60 : 120));          // a server is never instant
    let out = answer(method, path, url.search.slice(1), body || {});
    let status = 200;
    if (out === 204) return new Response(null, { status: 204 });
    if (Array.isArray(out) && typeof out[0] === "number") [status, out] = out;
    return new Response(JSON.stringify(structuredClone(out)), { status, headers: { "Content-Type": "application/json" } });
  };
})();
