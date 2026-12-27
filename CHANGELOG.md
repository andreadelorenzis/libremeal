# Changelog

All notable changes to LibreMeal. Versions follow [semantic versioning](https://semver.org).

## [Unreleased]

- **Salt, sugars, saturated fat, vitamins and minerals**: Insights → Nutrients shows them by day, week and month against the daily reference, with the foods that give the most. Salt is also in the Log, every day. The values are the declared ones (labels from Open Food Facts, USDA tables for plain foods), and each total says how many foods have them. Meals already logged are filled in (#32).
- What the label does not declare is estimated by the AI in every meal analysis, as already happens for the calories of foods not in the database, and by assistants through MCP. Estimates are kept apart and shown in another color after the declared values, which they never replace. Foods logged by hand or by barcode, without the AI, have only declared values.
- The analysis no longer drops a food that the database does not have: it estimates its values and marks them as estimated.
- The food panel has a ✕ that stays in view, and leaves room above to close it with a tap.
- A food's sheet shows its nutrients, and you can type the ones on the label; "+ Kitchen salt" logs the salt added while cooking.
- The nutrients come from a small separate download: the food database is not downloaded again.
- **Meal plan**: the new Plan page has the week's meals with each day's totals against your goals, salt and cost. Ask Claude (or any MCP client) for it: with one request it writes the whole week, which you see and approve in the app; or add your saved meals by hand. "Log as planned" puts a meal in the diary with one tap (#34).
- **Shopping list** from the plan, by section, with estimated prices. The prices you correct are remembered and used for the next plans. `CURRENCY` in `.env` changes the €.
- MCP: `check_meal_plan`, `save_meal_plan`, `get_meal_plan`, `food_prices`, `nutrient_totals`, `foods_to_estimate`, `save_nutrient_estimates`, and nutrients in `search_food`. The CSV export has a column for each.

## [0.4.0] - 2026-12-26

- **Security**: outside the home network the token is now needed to read the diary too, not only to change it (before, anyone who could reach the port or a tunnel could read it). Requests through a reverse proxy or a tunnel no longer count as coming from home, even with `NO_TOKEN_ON_LAN=true`. Asked once per device; scripts that read from outside must send `Authorization: Bearer` (#22).
- After 10 different wrong tokens an address waits 15 minutes; the example token `change-me` is refused from outside.
- Self-hosting guide: LibreMeal away from home with Tailscale, Cloudflare Tunnel or Caddy, all with HTTPS.
- Voice notes are transcribed by the model when it is set up (Gemini or a transcription server), instead of the browser's own recognition, which often got foods and amounts wrong.
- **Android app**: everything on the phone, no server. Signed APK on every release, with 278,000 foods inside; Europe and World can be downloaded in Settings, AI keys are entered in the app. How to install it: [Android guide](https://libremeal.org/android/) (#2).
- The Android app can connect to your LibreMeal server (0.4.0 or later) and use its diary; the phone's own is kept aside and comes back when you disconnect.
- All the data exported and imported as one file, to move it between a phone and a server.
- Scan barcodes with the phone camera: several products in a row, straight to the review step. The codes are read on the device, with no AI. The live camera needs HTTPS or `localhost`; on plain HTTP the same button takes a photo of the barcode (#25).

## [0.3.0] - 2026-12-08

- Settings shows the running version at the bottom, with a link to its release notes.
- Claude with your subscription works with the published image: `INSTALL_CLAUDE_CODE=true` in `.env` and a restart, and the container installs Claude Code from Anthropic at start (no local build).

## [0.2.0] - 2026-12-07

- Export the meal diary as CSV from Settings (one row per food or supplement, oldest first, opens in Excel with accents intact). Thanks @ryzetv7505 (#18).
- Meal analysis: grams of pasta, rice, grains and legumes are read as dry weight, with the sauce as its own food ("pasta al pomodoro 80 g" was logged as a ready meal); for foods without a brand, the plain version.
- Weekly report: section headings in the user's language and dates in words.
- The version shown by the app comes from the release tag (0.1.1 still said 0.1.0).
- No token needed on the home network by default (`NO_TOKEN_ON_LAN=true`, also with a plain `docker run`); the guide explains when to turn it off.
- When Gemini hits its request limit (common on the free tier), the analysis says so and shows how long it waits, instead of looking stuck.
- Tested: fresh install with `install.sh` on Linux x86 and arm64, in CI every week.
- Self-hosting guide: on Docker Desktop (Windows, macOS) every request looks like it comes from the home network, so `NO_TOKEN_ON_LAN` must be `false` if the port is reachable from outside.

## [0.1.1] - 2026-12-07

- Fixed: without an AI key, the food search in the saved meals form found nothing (it is local and needs only the food database).
- Fixed: on 320 px wide phones the pages were wider than the screen and cut on the right.
- The installers take the Gemini key from `GEMINI_API_KEY` and skip the question when there is no terminal.

## [0.1.0] - 2026-12-07

First release as a standalone app, extracted from the Meals section of
[Health Tracker](https://github.com/andreadelorenzis/health_tracker).

- Meals from text, voice or a photo (camera or gallery, the choice remembered), several meals in one sentence, reviewed before saving.
- Local food database: 3.16 million foods from Open Food Facts and USDA FoodData Central, hybrid search.
- Your foods and supplements, saved meals, one-tap logging.
- Insights: weekly diet score, averages against goals, trends, most frequent foods, supplement consistency.
- Weekly nutrition report written by the AI in a single call.
- AI models: Gemini, Claude (API or subscription through Claude Code), OpenAI-compatible servers; a separate model for photos.
- English and Italian, for the interface and the AI's answers.
- Weight as a single field in Settings, with a daily history for the score.
- One-command installers for Linux, macOS and Windows; multi-arch Docker image (amd64, arm64).
- `scripts/import_health_tracker.py` to move your data from Health Tracker.
- Website with a live demo in the browser, and a [self-hosting guide](docs/self-hosting.md).
