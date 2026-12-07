"""Screenshots (PNG) of every page, for the README and the landing page. Run it against a server filled with
scripts/seed_demo.py, never against your real data.

Needs Playwright (pip install playwright; it drives the installed Chrome, no browser download):
    python scripts/screenshots.py http://127.0.0.1:8096 <APP_TOKEN> --out docs/screenshots
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

DESKTOP = {"width": 1440, "height": 960}
MOBILE = {"width": 390, "height": 844}

# file name, hash route, full page?
PAGES = [
    ("log", "#/", False),
    ("insights", "#/food/stats", True),
    ("my-meals", "#/food/saved", False),
    ("my-foods", "#/food/saved/supplements", False),
    ("settings", "#/settings", True),
]
DARK = ("log", "insights")
MOBILE_PAGES = [("mobile-log", "#/"), ("mobile-my-meals", "#/food/saved"), ("mobile-insights", "#/food/stats")]


def settle(page, ms: int = 900):
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(ms)


def shoot(page, base: str, route: str, path: Path, full: bool):
    page.goto(f"{base}/{route}")
    settle(page)
    page.screenshot(path=str(path), full_page=full)
    print(f"  {path.name}")


def context(browser, token: str, **kw):
    ctx = browser.new_context(**kw)
    ctx.add_init_script(f"localStorage.setItem('lmToken', {token!r});")
    return ctx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("token")
    ap.add_argument("--out", type=Path, default=Path("docs/screenshots"))
    args = ap.parse_args()
    base = args.base.rstrip("/")
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for scheme in ("light", "dark"):
            ctx = context(browser, args.token, viewport=DESKTOP, color_scheme=scheme, device_scale_factor=2)
            page = ctx.new_page()
            for name, route, full in PAGES:
                if scheme == "dark" and name not in DARK:
                    continue
                shoot(page, base, route, args.out / f"{name}{'' if scheme == 'light' else '-dark'}.png", full)
            ctx.close()
        for scheme in ("light", "dark"):
            ctx = context(browser, args.token, viewport=MOBILE, device_scale_factor=3, is_mobile=True, has_touch=True,
                          color_scheme=scheme)
            page = ctx.new_page()
            for name, route in MOBILE_PAGES:
                shoot(page, base, route, args.out / f"{name}{'' if scheme == 'light' else '-dark'}.png", False)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
