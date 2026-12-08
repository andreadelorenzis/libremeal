<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/hero-dark.png">
  <img alt="LibreMeal: log meals by typing, talking or snapping a photo. Self-hosted, open source." src="docs/brand/hero-light.png" width="100%">
</picture>

<p>
  <a href="https://github.com/andreadelorenzis/libremeal/releases"><img alt="Release" src="https://img.shields.io/github/v/release/andreadelorenzis/libremeal?style=flat-square&color=2f9e44&include_prereleases"></a>
  <a href="https://github.com/andreadelorenzis/libremeal/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/andreadelorenzis/libremeal/ci.yml?style=flat-square&label=tests"></a>
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-2f9e44?style=flat-square"></a>
  <a href="https://github.com/andreadelorenzis/libremeal/pkgs/container/libremeal"><img alt="Docker image" src="https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2f9e44?style=flat-square&logo=docker&logoColor=white"></a>
  <a href="https://github.com/andreadelorenzis/libremeal/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/andreadelorenzis/libremeal?style=flat-square&color=2f9e44"></a>
</p>

**[Website](https://libremeal.org/)** ·
**[Install](#quick-start)** ·
**[Self-hosting guide](docs/self-hosting.md)** ·
**[Features](#features)** ·
**[Changelog](CHANGELOG.md)** ·
**[Roadmap](#roadmap)**

</div>

---

## Why

Counting calories works, but the apps that do it well want a subscription, keep your diary on their servers,
and make you search and weigh every ingredient by hand. **LibreMeal** runs on your own computer, Raspberry Pi or
server. You write *"pizza last night, oats with a banana this morning"* and it gives you two meals with their
calories and macros, matched against **3.16 million foods**. You check them and press save.

It started as the Meals section of [Health Tracker](https://github.com/andreadelorenzis/health_tracker),
my personal health dashboard. It was the part other people asked about, so now it is its own app.

<p align="center">
  <img src="docs/screenshots/demo.gif" alt="Typing a sentence with two meals: LibreMeal splits it, searches each food in the database and shows both meals with calories and macros, ready to save" width="100%">
</p>

## Features

**Logging that doesn't get in the way**
- **Text, voice or photo.** Describe one meal or a whole day in one sentence. Dictate it, or take a photo and get foods with estimated grams that you check before the analysis.
- **Several meals at once.** "Yesterday" and "for lunch" are understood; each meal gets its type, day and time.
- **Review before saving.** Every item shows where its numbers come from: the database, your own foods, or an AI estimate when nothing matches.
- **One-tap logging** for saved meals, usual foods and supplements with a fixed dose.

**A food database that lives on your disk**
- **3.16 million foods** from Open Food Facts (branded products, barcodes, plenty of European brands) and USDA FoodData Central.
- **Hybrid search** (multilingual embeddings plus full text) in 0.2–0.4 s, fully offline. Downloaded once on first start.
- **Your foods first.** Items in your personal catalog win over the database, with your own per-100 g values.

**Insights**
- **Weekly diet score**: half diet quality (inspired by HEI-2020, AHEI-2010 and DQI-I), half adherence to your goal (cut, maintain, bulk or just eat well).
- **Trends**: 7/30-day averages against goals, calories by meal type, most frequent foods, supplement consistency.
- **Weekly report** written by the AI every Monday, from your numbers only.

**AI your way**
- **Gemini** works out of the box, and its free tier is enough for daily use.
- **Claude** with an API key, or with your **Claude Pro/Max subscription** through Claude Code.
- **Local models** (Ollama, LM Studio, any OpenAI-compatible server) and a local Whisper server for voice. Then nothing leaves your network.
- One model for everything and a separate one for photos, chosen in Settings.

**Yours**
- **Self-hosted, no account, no telemetry.** One Docker container and one SQLite file.
- **English and Italian**, interface and AI answers. More languages welcome.
- **Daily backups** with one-click restore. **Installable** on your phone as a web app.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/insights-dark.png" alt="Insights: diet score, calories per day, trends, most frequent foods"></td>
    <td width="50%"><img src="docs/screenshots/my-meals.png" alt="My meals: saved meals, usual foods and supplements logged with one tap"></td>
  </tr>
  <tr>
    <td align="center"><sub>Insights</sub></td>
    <td align="center"><sub>My meals</sub></td>
  </tr>
</table>

## Quick start

You need [Docker](https://docs.docker.com/get-docker/). Then one command:

**Linux / macOS / Raspberry Pi**
```bash
curl -fsSL https://libremeal.org/install.sh | bash
```

**Windows** (PowerShell)
```powershell
irm https://libremeal.org/install.ps1 | iex
```

The script creates a `libremeal` folder in your home, generates an access token, asks for an optional
[Gemini key](https://aistudio.google.com/apikey), starts the container and prints the address
(`http://localhost:8080` unless the port is taken). The food database (about 1.2 GB) downloads in the background
on first start. **To update, run the same command again**: your settings and data are kept.

Using it from your phone, backups, every setting and troubleshooting: the
**[self-hosting guide](docs/self-hosting.md)** (also [on the website](https://libremeal.org/self-hosting/)).

<details>
<summary><b>Docker Compose or docker run, by hand</b></summary>

```bash
mkdir libremeal && cd libremeal
curl -fsSLO https://raw.githubusercontent.com/andreadelorenzis/libremeal/main/docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/andreadelorenzis/libremeal/main/.env.example -o .env
# edit .env: APP_TOKEN (a long random string), TZ, GEMINI_API_KEY
docker compose up -d
```

Or as a single command:

```bash
docker run -d --name libremeal -p 8080:8000 \
  -e APP_TOKEN=change-me -e TZ=Europe/London -e GEMINI_API_KEY=your-key \
  -v libremeal-data:/data -v libremeal-foods:/food-db -e FOOD_DB_PATH=/food-db/foods.db \
  --restart unless-stopped ghcr.io/andreadelorenzis/libremeal:latest
```
</details>

<details>
<summary><b>Configuration (.env)</b></summary>

| Variable | Default | What it does |
|---|---|---|
| `APP_TOKEN` | generated | Token for changes from outside your home network (or everywhere with `NO_TOKEN_ON_LAN=false`). The app asks for it once and remembers it. |
| `TZ` | `UTC` | Your timezone (IANA name): days, weeks and meal times use it. |
| `HOST_PORT` | `8080` | Port on your machine. |
| `DEFAULT_LANGUAGE` | `en` | `en` or `it`, until you pick one in Settings. |
| `GEMINI_API_KEY` | – | Google AI Studio key: meal analysis, photos, voice and the weekly report. |
| `ANTHROPIC_API_KEY` | – | Claude through the API. |
| `INSTALL_CLAUDE_CODE`, `CLAUDE_CODE_OAUTH_TOKEN` | `false`, – | Claude through your subscription ([details](docs/models.md#claude-with-your-subscription)). |
| `MODEL_ID` | first available | Model to use until you choose one in Settings. Custom models go in `data/models.json` ([docs](docs/models.md)). |
| `TRANSCRIBE_BASE_URL` | – | OpenAI-compatible transcription server (e.g. faster-whisper) instead of Gemini for voice notes. |
| `NO_TOKEN_ON_LAN` | `true` | No token from your home network. Set `false` if the port is reachable from the internet or behind a reverse proxy/tunnel. |
| `WEEKLY_REPORT_AUTO`, `FOOD_GROUPS_AUTO`, `BACKUP_AUTO` | `true` | Background jobs: Monday report, food group classification, daily backup. |
| `AUTO_DOWNLOAD`, `FOOD_DB_URL` | `true`, official release | Download of the food database on first start. |

</details>

### Coming from Health Tracker?

`scripts/import_health_tracker.py` copies meals, your foods and supplements, saved meals, past analyses,
reports, goals and weight history into a fresh LibreMeal, then compares the daily totals of the two databases.
Usage is at the top of the script.

## How it works

```
 "pizza last night,          ┌────────────┐   search_food_db    ┌──────────────────────┐
  oats and a banana    ───▶  │  AI model  │ ─────────────────▶  │ your foods            │
  this morning"              │ (split +   │ ◀─────────────────  │ + 3.16M foods (local) │
  text · voice · photo       │  match)    │   best matches      └──────────────────────┘
                             └─────┬──────┘
                                   │ ids + grams
                                   ▼
                    the server recomputes kcal and macros from
                    the per-100 g data → you review → saved
```

1. The model splits the text into meals and resolves "yesterday" or "for lunch".
2. For each food it searches your catalog and the local database, then picks the best match and estimates grams for pieces and spoons.
3. The server checks every id against the database and **recomputes the numbers itself**, so the model can't invent nutrition values. When a food really isn't anywhere, the AI estimate is labelled as such.

**Privacy**: meal texts, photos and voice notes go to the AI provider you choose; everything else stays on your machine. With a local model and a local transcription server, nothing leaves your network.

## Roadmap

| When (dates are guesses) | What |
|---|---|
| ✅ Dec 2026 | v0.1: standalone app, installers, English and Italian, import from Health Tracker |
| ✅ Dec 2026 | v0.2: diary export to CSV, better meal analysis, no token on the home network |
| Jan 2027 | Barcodes: type one ([#16](https://github.com/andreadelorenzis/libremeal/issues/16)), scan it with the camera ([#25](https://github.com/andreadelorenzis/libremeal/issues/25)), read it from meal photos ([#19](https://github.com/andreadelorenzis/libremeal/issues/19)) · Import from MyFitnessPal ([#26](https://github.com/andreadelorenzis/libremeal/issues/26)) · Weight log and progress charts ([#27](https://github.com/andreadelorenzis/libremeal/issues/27)) · Product images ([#21](https://github.com/andreadelorenzis/libremeal/issues/21)) · Using it away from home, with HTTPS ([#22](https://github.com/andreadelorenzis/libremeal/issues/22)) |
| Jan–Feb 2027 | Water ([#28](https://github.com/andreadelorenzis/libremeal/issues/28)) · Activity and calories burned ([#29](https://github.com/andreadelorenzis/libremeal/issues/29)) · Intermittent fasting ([#30](https://github.com/andreadelorenzis/libremeal/issues/30)) · Net carbs for keto and low-carb ([#31](https://github.com/andreadelorenzis/libremeal/issues/31)) · Sugars, saturated fat, salt and micronutrients ([#32](https://github.com/andreadelorenzis/libremeal/issues/32)) |
| Feb–Mar 2027 | Recipes and meal prep ([#33](https://github.com/andreadelorenzis/libremeal/issues/33)) · Meal plans and shopping lists ([#34](https://github.com/andreadelorenzis/libremeal/issues/34)) · Diet preferences ([#35](https://github.com/andreadelorenzis/libremeal/issues/35)) · Several people on one server ([#36](https://github.com/andreadelorenzis/libremeal/issues/36)) |
| Early 2027 | Android app: everything on the phone, no server ([#2](https://github.com/andreadelorenzis/libremeal/issues/2)) · Health Connect ([#3](https://github.com/andreadelorenzis/libremeal/issues/3)) · Apple Health, Garmin and Fitbit ([#37](https://github.com/andreadelorenzis/libremeal/issues/37)) |
| 2027 | More languages ([#17](https://github.com/andreadelorenzis/libremeal/issues/17)) |
| Others | Better for US users: home-cooked foods and US units ([#20](https://github.com/andreadelorenzis/libremeal/issues/20)) · MCP server ([#23](https://github.com/andreadelorenzis/libremeal/issues/23)) · REST API docs ([#24](https://github.com/andreadelorenzis/libremeal/issues/24)) |

Ideas and votes: [issues](https://github.com/andreadelorenzis/libremeal/issues).

## Contributing

Bug reports, translations and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run it
locally, the tests and the translation files. Look for issues labelled
[good first issue](https://github.com/andreadelorenzis/libremeal/labels/good%20first%20issue).

### How it's built

Python (FastAPI, SQLModel, SQLite) and a build-free frontend (Preact + htm, served as plain files). Food search uses
fastembed with a multilingual MiniLM model and SQLite FTS5. I write it with heavy help from
[Claude Code](https://claude.com/claude-code): I decide what to build, review the changes and test them on my own
diary every day. The tests run on every push.

## License

Code: [GNU AGPL v3](LICENSE). If you run a modified version for other people, share your changes.

Food data: [Open Food Facts](https://world.openfoodfacts.org) under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/) (© Open Food Facts contributors; the
derived database is ODbL too) and [USDA FoodData Central](https://fdc.nal.usda.gov) (public domain).
Fonts: IBM Plex (SIL OFL).

<div align="center">

[![Star History Chart](https://api.star-history.com/svg?repos=andreadelorenzis/libremeal&type=Date)](https://star-history.com/#andreadelorenzis/libremeal&Date)

</div>
