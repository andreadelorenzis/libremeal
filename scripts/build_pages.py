"""Site pages written in Markdown: docs/self-hosting.md -> site/self-hosting/index.html, docs/privacy.md ->
site/privacy/index.html, with the landing page's header, footer and style. The docs stay readable on GitHub too.

    pip install markdown
    python scripts/build_pages.py            # run after editing those files, and commit the result
    python scripts/build_pages.py --check    # exit 1 if a page is out of date (CI)
"""
import argparse
import html
import re
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/andreadelorenzis/libremeal"
# doc -> (site folder, page title, description)
PAGES = {
    "self-hosting.md": ("self-hosting", "Self-hosting guide",
                        "Install LibreMeal with Docker on Linux, macOS, Windows or a Raspberry Pi: update, backups, "
                        "configuration and troubleshooting."),
    "android.md": ("android", "Android app",
                   "Install LibreMeal on an Android phone, with no server: download the APK, set it up, update it and "
                   "keep a copy of your data."),
    "privacy.md": ("privacy", "Privacy", "What LibreMeal and its website collect: nothing. What goes to the AI provider you choose."),
    "api.md": ("api", "API", "LibreMeal's REST API and MCP server: authentication, stable endpoints and examples."),
}

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} · LibreMeal</title>
  <meta name="description" content="{desc}">
  <meta name="theme-color" content="#12171d">
  <link rel="icon" href="../icon.svg" type="image/svg+xml">
  <link rel="canonical" href="https://libremeal.org/{folder}/">
  <meta property="og:title" content="{title} · LibreMeal">
  <meta property="og:description" content="{desc}">
  <meta property="og:image" content="https://libremeal.org/assets/brand/social-preview.png">
  <link rel="stylesheet" href="../style.css">
</head>
<body>
<!-- generated from docs/{doc} by scripts/build_pages.py: edit the Markdown, not this file -->
<a class="skip" href="#main">Skip to content</a>
<header class="nav">
  <a class="logo" href="../" aria-label="LibreMeal home"><img src="../icon.svg" alt="" width="28" height="28"> <span>Libre<b>Meal</b></span></a>
  <nav aria-label="Sections">
    <a href="../#demo">Demo</a>
    <a href="../#get">Install</a>
    <a class="gh" href="{repo}">GitHub</a>
  </nav>
</header>
<main id="main" class="doc">
<p class="back"><a href="../">← LibreMeal</a></p>
{body}
<p class="back"><a href="{repo}/edit/main/docs/{doc}">Improve this page on GitHub</a></p>
</main>
<footer>
  <p><img src="../icon.svg" alt="" width="18" height="18"> Libre<b class="mk">Meal</b> · <a href="{repo}/blob/main/LICENSE">AGPL-3.0</a>
    · <a href="../self-hosting/">Self-hosting guide</a> · <a href="../android/">Android app</a> · <a href="../privacy/">Privacy</a></p>
</footer>
</body>
</html>
"""


def fix_links(body: str) -> str:
    """Links between docs work on GitHub; on the site they point to the site pages or back to GitHub."""
    def repl(m):
        target, anchor = m.group(1), m.group(2) or ""
        name = Path(target).name
        if name in PAGES:
            return f'href="../{PAGES[name][0]}/{anchor}"'
        return f'href="{REPO}/blob/main/docs/{target}{anchor}"'
    return re.sub(r'href="(?!https?:|mailto:|#)([^"#]+\.md)(#[^"]*)?"', repl, body)


def render(doc: str) -> str:
    folder, title, desc = PAGES[doc]
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"],
                           extension_configs={"toc": {"toc_depth": "2-2"}})
    body = fix_links(md.convert((ROOT / "docs" / doc).read_text(encoding="utf-8")))
    if body.count("<h2") >= 5:          # a contents box after the intro, for long pages
        first_h2 = body.index("<h2")
        toc = re.sub(r'^<div class="toc">\s*|\s*</div>\s*$', "", md.toc)      # keep only its <ul>
        body = body[:first_h2] + f'<nav class="toc" aria-label="Contents">{toc}</nav>\n' + body[first_h2:]
    return TEMPLATE.format(title=html.escape(title), desc=html.escape(desc), folder=folder, doc=doc, repo=REPO, body=body)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    for doc, (folder, *_) in PAGES.items():
        out = ROOT / "site" / folder / "index.html"
        page = render(doc)
        if args.check:
            if not out.exists() or out.read_text(encoding="utf-8") != page:
                stale.append(str(out.relative_to(ROOT)))
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8", newline="\n")
        print(f"  {out.relative_to(ROOT)}")
    if stale:
        sys.exit("out of date (run python scripts/build_pages.py): " + ", ".join(stale))


if __name__ == "__main__":
    main()
