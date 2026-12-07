"""Brand images, rendered from HTML with the installed Chrome (Playwright): app icons, README hero, social preview.

    python scripts/brand.py            # needs docs/screenshots (scripts/screenshots.py, on demo data)

Writes server/web/icon-*.png (PWA and Apple touch icons), docs/brand/hero-{dark,light}.png (README header)
and docs/brand/social-preview.png (1280x640: GitHub Settings -> Social preview, and og:image of the site).
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
BRAND, SHOTS, WEB = ROOT / "docs" / "brand", ROOT / "docs" / "screenshots", ROOT / "server" / "web"
FONTS = (WEB / "nx" / "fonts").as_uri()
MARK = (BRAND / "mark.svg").read_text(encoding="utf-8")
ICON = (BRAND / "icon.svg").read_text(encoding="utf-8")

BASE_CSS = f"""
@font-face {{ font-family: Plex; font-weight: 400; src: url({FONTS}/IBMPlexSans-400-latin.woff2); }}
@font-face {{ font-family: Plex; font-weight: 600; src: url({FONTS}/IBMPlexSans-600-latin.woff2); }}
@font-face {{ font-family: PlexMono; font-weight: 500; src: url({FONTS}/IBMPlexMono-500-latin.woff2); }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; }}
body {{ font-family: Plex, sans-serif; -webkit-font-smoothing: antialiased; }}
"""

THEMES = {
    "dark": {"bg": "radial-gradient(1200px 600px at 85% 20%, #1f3b28 0%, #12171d 55%, #0d1115 100%)",
             "ink": "#f1f5f2", "muted": "#9aa7a0", "chip": "rgba(140,233,154,.12)", "chipInk": "#8ce99a",
             "frame": "#1b2129", "shot": "log-dark.png", "border": "rgba(255,255,255,.08)"},
    "light": {"bg": "radial-gradient(1200px 600px at 85% 20%, #d3f9d8 0%, #f4f7f5 55%, #eef1ef 100%)",
              "ink": "#111816", "muted": "#56635c", "chip": "rgba(47,158,68,.12)", "chipInk": "#2b8a3e",
              "frame": "#ffffff", "shot": "log.png", "border": "rgba(0,0,0,.08)"},
}


def banner(theme: str, w: int, h: int, tagline_size: int) -> str:
    t = THEMES[theme]
    shot = (SHOTS / t["shot"]).as_uri()
    return f"""<!doctype html><html><head><style>{BASE_CSS}
body {{ width: {w}px; height: {h}px; overflow: hidden; background: {t['bg']}; color: {t['ink']}; position: relative; }}
.left {{ position: absolute; left: {w * 0.06}px; top: 50%; transform: translateY(-50%); width: {w * 0.42}px; }}
.brand {{ display: flex; align-items: center; gap: {h * 0.03}px; }}
.brand svg {{ width: {h * 0.15}px; height: {h * 0.15}px; }}
.name {{ font-size: {h * 0.11}px; font-weight: 600; letter-spacing: -.02em; }}
.name b {{ font-weight: 600; color: {t['chipInk']}; }}
.tag {{ font-size: {tagline_size}px; line-height: 1.3; margin: {h * 0.05}px 0 {h * 0.045}px; font-weight: 600; letter-spacing: -.01em; }}
.tag em {{ font-style: normal; color: {t['chipInk']}; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 10px; }}
.chip {{ font: 500 {h * 0.026}px PlexMono, monospace; padding: 7px 12px; border-radius: 999px; background: {t['chip']}; color: {t['chipInk']}; }}
.frame {{ position: absolute; left: {w * 0.52}px; top: {h * 0.13}px; width: {w * 0.62}px; border-radius: 14px; overflow: hidden;
  background: {t['frame']}; box-shadow: 0 30px 80px rgba(0,0,0,.35), 0 0 0 1px {t['border']}; }}
.bar {{ height: {h * 0.045}px; display: flex; gap: 7px; align-items: center; padding-left: 14px; border-bottom: 1px solid {t['border']}; }}
.bar i {{ width: 10px; height: 10px; border-radius: 50%; background: {t['border']}; }}
.frame img {{ display: block; width: 100%; }}
</style></head><body>
<div class="left">
  <div class="brand">{MARK}<span class="name">Libre<b>Meal</b></span></div>
  <div class="tag">Log meals by <em>typing</em>, <em>talking</em> or <em>snapping a photo</em>.<br>Self-hosted. Open source.</div>
  <div class="chips"><span class="chip">3.16M foods</span><span class="chip">your AI, your keys</span><span class="chip">docker</span></div>
</div>
<div class="frame"><div class="bar"><i></i><i></i><i></i></div><img src="{shot}"></div>
</body></html>"""


def icon_page(size: int, maskable: bool) -> str:
    if maskable:   # full-bleed background, mark inside the 80% safe zone
        body = f"<div style='width:{size}px;height:{size}px;background:#12171d;display:grid;place-items:center'>" \
               f"<div style='width:{size * 0.62}px;height:{size * 0.62}px'>{MARK}</div></div>"
    else:
        body = f"<div style='width:{size}px;height:{size}px'>{ICON}</div>"
    return f"<!doctype html><html><head><style>{BASE_CSS} svg{{width:100%;height:100%;display:block}} body{{background:transparent}}</style></head><body>{body}</body></html>"


def render(browser, html: str, w: int, h: int, out: Path, scale: int = 1, transparent: bool = False):
    page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
    tmp = BRAND / "_render.html"          # a file page, so it can load the local fonts and screenshots
    tmp.write_text(html, encoding="utf-8")
    page.goto(tmp.as_uri(), wait_until="networkidle")
    tmp.unlink()
    page.wait_for_timeout(300)
    page.screenshot(path=str(out), omit_background=transparent)
    page.close()
    print(f"  {out.relative_to(ROOT)}")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--allow-file-access-from-files"])
        for size, name, maskable in ((192, "icon-192.png", False), (512, "icon-512.png", False),
                                     (180, "apple-touch-icon.png", False), (512, "icon-maskable-512.png", True)):
            render(browser, icon_page(size, maskable), size, size, WEB / name, transparent=not maskable)
        for theme in ("dark", "light"):
            render(browser, banner(theme, 1600, 640, 34), 1600, 640, BRAND / f"hero-{theme}.png", scale=2)
        render(browser, banner("dark", 1280, 640, 30), 1280, 640, BRAND / "social-preview.png")
        browser.close()


if __name__ == "__main__":
    main()
