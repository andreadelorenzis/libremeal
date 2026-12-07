"""Records the data of the landing page demo: every API answer the app reads, taken from a server filled with
scripts/seed_demo.py (never your own data). The demo (site/demo) replays them with a fake fetch, in the browser.

    python scripts/demo/record.py http://127.0.0.1:8096 <APP_TOKEN>      # writes site/demo/data.json

Record on the day the demo's clock is frozen to (FROZEN in site/demo/mock.js), right after seeding.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ROUTES = ["#/", "#/food/saved", "#/food/saved/meals", "#/food/saved/foods", "#/food/saved/supplements", "#/food/stats", "#/settings"]
# answers behind buttons and dialogs that browsing alone does not open
EXTRA = ["/api/food/stats/top?by=meal&days=90", "/api/food/stats/trends?period=month&n=12",
         "/api/food/stats/summary?period=month", "/api/food/analyses/current"]
SEARCHES = ["pizza margherita", "oat flakes", "banana", "semi-skimmed milk", "greek yogurt", "apple", "pasta", "rice", "chicken breast", "egg"]
SKIP = ("/api/backups",)            # file names of the demo machine: the demo shows an empty list


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("token")
    ap.add_argument("--out", type=Path, default=ROOT / "site" / "demo" / "data.json")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    data: dict[str, object] = {}

    def keep(resp):
        u = urlsplit(resp.url)
        if not u.path.startswith("/api/") or resp.request.method != "GET" or not resp.ok or u.path.startswith(SKIP):
            return
        try:
            data[u.path + (f"?{u.query}" if u.query else "")] = resp.json()
        except Exception:
            pass

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
        ctx.add_init_script(f"localStorage.setItem('lmToken', {args.token!r});")
        page = ctx.new_page()
        page.on("response", keep)
        for route in ROUTES:
            page.goto(f"{base}/{route}")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(600)
        for path in EXTRA + [f"/api/food/search?q={q.replace(' ', '%20')}" for q in SEARCHES]:
            page.evaluate("""async ([p, t]) => { await fetch(p, { headers: { Authorization: `Bearer ${t}` } }); }""", [path, args.token])
        page.wait_for_timeout(500)
        browser.close()

    data["/api/backups"] = {"backups": [], "dir": "/data/backups"}
    cfg = data.get("/api/config")
    if isinstance(cfg, dict):
        cfg["token_required"] = False                     # nothing to protect in the demo
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(data)} answers, {args.out.stat().st_size // 1024} KB -> {args.out.relative_to(ROOT)}")
    for k in sorted(data):
        print("  ", k)


if __name__ == "__main__":
    main()
