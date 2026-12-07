# Contributing to LibreMeal

Thanks for your interest! Bug reports, translations, ideas and pull requests are all welcome.

## Running it locally

You need Python 3.12+ (3.13 recommended).

```bash
git clone https://github.com/andreadelorenzis/libremeal && cd libremeal
python -m venv .venv
.venv/bin/pip install -r server/requirements-dev.txt          # Windows: .venv\Scripts\pip
cd server
APP_TOKEN=dev TZ=Europe/London ../.venv/bin/python -m uvicorn app.main:app --reload --port 8080
```

Open http://localhost:8080. Data goes to `data/` at the repository root. Without the food database the AI analysis
is off: set `FOOD_DB_URL`/`AUTO_DOWNLOAD` (about 1.2 GB) or point `FOOD_DB_PATH` to an existing `foods.db`.

For realistic data (never use your own diary for screenshots):

```bash
python scripts/seed_demo.py http://localhost:8080 dev --lang en
```

The frontend has no build step: edit the files in `server/web/` and reload the page.

## Tests

```bash
cd server && ../.venv/bin/python -m pytest -q
python scripts/i18n_check.py        # every interface string has an English translation
```

Both run on every push and pull request.

## Translations

- **Interface**: the Italian text in the code is the key, `server/web/nx/en.js` holds English. To add a language,
  add a dictionary like `en.js`, register it in `server/web/nx/i18n.js` and `server/app/i18n.py`, and open a pull
  request. `scripts/i18n_check.py` lists missing keys.
- **Server messages**: `tr("English", "Italiano")` in `server/app`.
- **AI answers**: prompts are in English and say which language to answer in, so a new language needs no prompt changes.

## Landing page and demo

`site/` is the website, published on GitHub Pages by `.github/workflows/pages.yml`. To preview it with the
screenshots, fonts and the live demo in place:

```bash
docker compose -f site/dev/compose.yml up -d      # http://localhost:8099, changes show up on reload
```

The demo (`site/demo`) is the real app from `server/web` with `mock.js` answering its requests in the browser. Its
data comes from a server filled with `scripts/seed_demo.py`: `scripts/demo/record.py` records the pages' answers
and `scripts/demo/analysis.py` records the analysis that **Analyze** replays.

The self-hosting guide and the privacy page are written in Markdown (`docs/self-hosting.md`, `docs/privacy.md`).
After editing them, run `python scripts/build_pages.py` (needs `pip install markdown`) to update `site/self-hosting/`
and `site/privacy/`; the Pages workflow rebuilds them anyway.

## Pull requests

- Keep them focused: one change per pull request, with a test when it fixes a bug.
- Commit messages: one line, `feat(scope): ...`, `fix(scope): ...`, `docs: ...`.
- By contributing you agree that your code is released under the AGPL-3.0.
