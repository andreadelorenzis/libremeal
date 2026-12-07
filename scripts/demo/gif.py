"""Records the README GIF (docs/screenshots/demo.gif) from the landing page demo: the prepared sentence typed,
the analysis replayed, the draft and the save. Example data only, no AI calls. Needs the site served locally
(site/dev, port 8099) and ffmpeg.

    python scripts/demo/gif.py                      # writes docs/screenshots/demo.gif (and demo.mp4 next to it, not committed)
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8099/demo/"
W, H = 1100, 820


def smooth_to(pg, y, ms):
    pg.evaluate("""([y, ms]) => new Promise(r => { const s = scrollY, t0 = performance.now();
        const f = t => { const k = Math.min(1, (t - t0) / ms), e = k < .5 ? 2*k*k : 1 - (-2*k + 2)**2 / 2;
          scrollTo(0, s + (y - s) * e); k < 1 ? requestAnimationFrame(f) : r(); }; requestAnimationFrame(f); })""", [y, ms])


OUT = Path(tempfile.mkdtemp())
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    ctx = b.new_context(viewport={"width": W, "height": H}, color_scheme="dark", device_scale_factor=1,
                        record_video_dir=str(OUT), record_video_size={"width": W, "height": H})
    pg = ctx.new_page()
    pg.goto(URL); pg.wait_for_load_state("networkidle")
    pg.add_style_tag(content=".demo-bar{display:none!important}")
    pg.wait_for_timeout(1200)
    box = pg.locator("#meal-text")
    sentence = box.input_value()
    pg.evaluate("document.querySelectorAll('textarea,input').forEach(e => e.spellcheck = false)")
    box.fill(""); pg.wait_for_timeout(700)
    box.click(); box.type(sentence, delay=40)
    pg.wait_for_timeout(500)
    pg.get_by_role("button", name="Analyze").click()
    save = pg.locator(".draft .actions .btn.primary")
    save.wait_for(state="visible", timeout=60000)
    pg.wait_for_timeout(1300)
    tables_y = pg.evaluate("document.querySelector('.draft select').getBoundingClientRect().top + scrollY - 80")
    smooth_to(pg, tables_y, 1400); pg.wait_for_timeout(2600)
    end_y = pg.evaluate("(() => { const r = document.querySelector('.draft .actions').getBoundingClientRect(); return r.bottom + scrollY - innerHeight + 40; })()")
    smooth_to(pg, max(end_y, tables_y), 900); pg.wait_for_timeout(900)
    save.hover(); pg.wait_for_timeout(300); save.click()
    pg.wait_for_timeout(900)
    smooth_to(pg, 0, 700)
    pg.wait_for_timeout(3000)
    ctx.close(); b.close()

video = next(OUT.glob("*.webm"))
gif = ROOT / "docs" / "screenshots" / "demo.gif"
palette = "fps=8,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=48:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "0.8", "-i", str(video), "-vf", palette, str(gif)], check=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "0.8", "-i", str(video), "-c:v", "libx264", "-crf", "22",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(gif.with_suffix(".mp4"))], check=True)
print(gif, f"{gif.stat().st_size / 1e6:.1f} MB")
