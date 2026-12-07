// LibreMeal landing page: the self-typing hero demo, install tabs, copy buttons, GitHub stars, reveal on scroll.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  document.documentElement.classList.add("js");

  // ---- hero demo -------------------------------------------------------------------------------------------------
  // The same foods and numbers as the live demo's recorded analysis (site/demo/analysis.json).
  const SENTENCE = "pizza margherita last night, oats with a banana and milk this morning";
  const MEALS = [
    { type: "Dinner", when: "yesterday · 21:00", color: "var(--protein)",
      items: [["Pizza margherita", "330 g"]], kcal: 706, p: 32, c: 102, f: 18 },
    { type: "Breakfast", when: "today · 08:00", color: "var(--carbs)",
      items: [["Oat flakes", "50 g"], ["Banana", "1 · 120 g"], ["Semi-skimmed milk", "200 ml"]], kcal: 389, p: 15, c: 68, f: 7 },
  ];
  const STEPS = ["2 meals found: dinner yesterday, breakfast today", "Searching 3.16M foods on this machine",
                 "Matched 4 foods, grams estimated", "Nutrition computed from per-100 g data"];

  const demo = $(".demo");
  const typed = $("[data-typed]"), steps = $("[data-steps]"), meals = $("[data-meals]"), analyze = $("[data-analyze]");

  const esc = (s) => s.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[ch]);

  function mealCard(m) {
    const el = document.createElement("article");
    el.className = "meal";
    const tot = m.p * 4 + m.c * 4 + m.f * 9;
    el.innerHTML = `
      <div class="meal-head"><span class="dot" style="background:${m.color}"></span>
        <span class="meal-type">${m.type}</span><span class="meal-when">${m.when}</span>
        <span class="meal-kcal"><span data-kcal="${m.kcal}">0</span><small>kcal</small></span></div>
      <ul class="items">${m.items.map(([n, g]) => `<li>${esc(n)} <span class="src">DB</span><span class="g">${g}</span></li>`).join("")}</ul>
      <div class="macros" aria-hidden="true"><i class="p" data-w="${(m.p * 4 / tot) * 100}"></i><i class="c" data-w="${(m.c * 4 / tot) * 100}"></i><i class="f" data-w="${(m.f * 9 / tot) * 100}"></i></div>
      <div class="legend"><span class="p">P ${m.p} g</span><span class="c">C ${m.c} g</span><span class="f">F ${m.f} g</span></div>`;
    return el;
  }

  function countUp(el, to, ms = 900) {
    if (reduced) { el.textContent = to; return; }
    const t0 = performance.now();
    const tick = (t) => {
      const k = Math.min(1, (t - t0) / ms);
      el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function showMeal(m) {
    const el = mealCard(m);
    meals.append(el);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      $$(".macros i", el).forEach((i) => (i.style.width = i.dataset.w + "%"));
      countUp($("[data-kcal]", el), m.kcal);
    }));
  }

  function showTotal() {
    const el = document.createElement("div");
    el.className = "total";
    const k = MEALS.reduce((a, m) => a + m.kcal, 0);
    el.innerHTML = `<span>Review, then save</span><b>${k.toLocaleString("en")} kcal</b>`;
    meals.append(el);
  }

  function reset() {
    typed.textContent = ""; steps.innerHTML = ""; meals.innerHTML = ""; analyze.classList.remove("on");
  }

  function finalState() {           // what reduced motion sees: the finished demo, no movement
    typed.textContent = SENTENCE;
    STEPS.forEach((s) => { const li = document.createElement("li"); li.textContent = s; steps.append(li); });
    MEALS.forEach(showMeal);
    showTotal();
  }

  let visible = true;
  new IntersectionObserver(([e]) => (visible = e.isIntersecting)).observe(demo);
  const whenVisible = async () => { while (!visible || document.hidden) await sleep(400); };

  async function loop() {
    for (;;) {
      reset();
      demo.classList.remove("fade");
      await sleep(700);
      for (const ch of SENTENCE) {
        await whenVisible();
        typed.textContent += ch;
        await sleep(ch === "," ? 260 : 32 + Math.random() * 45);
      }
      await sleep(450);
      analyze.classList.add("on");
      await sleep(350);
      for (const s of STEPS) {
        const li = document.createElement("li");
        li.textContent = s;
        steps.append(li);
        await sleep(520);
      }
      for (const m of MEALS) { showMeal(m); await sleep(650); }
      showTotal();
      await sleep(5200);
      await whenVisible();
      demo.classList.add("fade");
      await sleep(600);
    }
  }

  if (reduced) finalState(); else loop();

  // ---- live demo: the iframe is created on click, so the landing page stays light ----
  const phone = $("[data-phone]");
  $("[data-play]")?.addEventListener("click", () => {
    if (innerWidth < 480) { location.href = "demo/"; return; }     // a phone inside a phone is too small: full screen
    phone.classList.add("loading");
    const frame = document.createElement("iframe");
    frame.src = "demo/";
    frame.title = "LibreMeal live demo";
    frame.style.opacity = "0";                                          // hidden behind the poster until it has loaded
    frame.addEventListener("load", () => {
      $$(".poster, .play", phone).forEach((el) => { el.hidden = true; });   // never move the iframe: that reloads it
      frame.style.opacity = "";
      phone.classList.remove("loading");
      frame.focus();
    }, { once: true });
    $(".phone-screen", phone).prepend(frame);
  });

  // ---- install tabs ----------------------------------------------------------------------------------------------
  const tabs = $$('[role="tab"]');
  function select(tab) {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
    });
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => select(t));
    t.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      select(next); next.focus();
    });
  });
  if (/Win/i.test(navigator.userAgentData?.platform || navigator.platform || "")) select($("#tab-win"));

  // ---- copy buttons ----------------------------------------------------------------------------------------------
  $$("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    const text = $("code", b.parentElement).textContent;
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
    catch { getSelection().selectAllChildren($("code", b.parentElement)); b.textContent = "Ctrl+C"; }
    b.classList.add("done");
    setTimeout(() => { b.textContent = "Copy"; b.classList.remove("done"); }, 1800);
  }));

  // ---- GitHub stars (shown once the API answers with at least one) ----------------------------------------------
  fetch("https://api.github.com/repos/andreadelorenzis/libremeal")
    .then((r) => (r.ok ? r.json() : null))
    .then((repo) => {
      if (!repo || !(repo.stargazers_count > 0)) return;      // no "★ 0" on a brand new repo
      const n = repo.stargazers_count;
      const label = n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : String(n);
      $$("[data-stars]").forEach((s) => { s.textContent = label; s.hidden = false; });
    })
    .catch(() => {});

  // ---- reveal sections on scroll ---------------------------------------------------------------------------------
  if (!reduced && "IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("seen"); io.unobserve(e.target); }
    }), { threshold: 0.12 });
    $$("main > section:not(.hero)").forEach((s) => { s.classList.add("reveal"); io.observe(s); });
  }
})();
