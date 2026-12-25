# Self-hosting LibreMeal

LibreMeal runs as one Docker container on your computer, a home server or a Raspberry Pi. Your diary is a single
SQLite file in a folder you own. This guide covers installing, updating, backups, configuration and the most common
problems.

## What you need

- **Docker**: [Docker Desktop](https://docs.docker.com/get-docker/) on Windows and macOS, Docker Engine with the
  Compose plugin on Linux.
- **About 3 GB of free disk**: the food database takes 1.9 GB, the app image about 1 GB.
- **A computer that stays on**, if you want to log meals from your phone during the day. Any 64-bit machine works:
  PCs, Macs (Intel and Apple Silicon), servers, Raspberry Pi 4/5 with a 64-bit OS.
- **An AI model** for the analysis: a free [Gemini API key](https://aistudio.google.com/apikey) is enough for daily
  use. Other options are in [AI models](models.md).

## Install

One command. It creates a `libremeal` folder in your home, generates an access token, asks for an optional Gemini key,
picks a free port, starts the container and prints the address.

**Linux, macOS, Raspberry Pi**

```bash
curl -fsSL https://libremeal.org/install.sh | bash
```

**Windows** (PowerShell)

```powershell
irm https://libremeal.org/install.ps1 | iex
```

Then open the address it prints (`http://localhost:8080` unless the port was taken). On your home network that's
all: no account, no password. The install also generates an **access token** (`APP_TOKEN` in `libremeal/.env`),
asked only for changes coming from outside your home network; see [Security](#security).

On first start the food database (1.2 GB) downloads in the background. Until it is ready you can browse the app;
the AI analysis turns on by itself when the download finishes (progress in **Settings**).

To install somewhere else, set `LIBREMEAL_DIR` first, e.g. `LIBREMEAL_DIR=/srv/libremeal bash install.sh`.

### By hand, with Docker Compose

```bash
mkdir libremeal && cd libremeal
curl -fsSLO https://raw.githubusercontent.com/andreadelorenzis/libremeal/main/docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/andreadelorenzis/libremeal/main/.env.example -o .env
# edit .env: APP_TOKEN (a long random string), TZ, GEMINI_API_KEY
docker compose up -d
```

### With a single docker run

```bash
docker run -d --name libremeal -p 8080:8000 \
  -e APP_TOKEN=change-me -e TZ=Europe/London -e GEMINI_API_KEY=your-key \
  -v libremeal-data:/data -v libremeal-foods:/food-db -e FOOD_DB_PATH=/food-db/foods.db \
  --restart unless-stopped ghcr.io/andreadelorenzis/libremeal:latest
```

## Use it from your phone

- **On your home Wi-Fi**: open `http://<your computer's IP>:8080` on the phone (find the IP in your network
  settings, e.g. `192.168.1.20`). In the browser menu choose **Add to Home screen**: LibreMeal then opens like an app.
- **Away from home**: use a VPN to your home network such as [Tailscale](https://tailscale.com) or WireGuard, and
  open the same address through it. Do not expose the port directly to the internet.
- **Scanning barcodes**: browsers allow the live camera only over HTTPS (or on `localhost`). On the plain `http://`
  address of your home network, the scan button takes a photo of the barcode instead.

From your home network the app asks for no token. Through a VPN like Tailscale it may ask for it once (the VPN
addresses are not "home" addresses): it is `APP_TOKEN` in `libremeal/.env`.

## Security

LibreMeal is meant to stay at home, so by default (`NO_TOKEN_ON_LAN=true`) anyone on your home network can open it
and change your diary, like a shared printer. Requests from anywhere else need the token.

Set `NO_TOKEN_ON_LAN=false` in `.env` (then `docker compose up -d`) to ask for the token everywhere, and **always** if:

- the port is reachable from the internet (router port forwarding), or
- LibreMeal sits behind a reverse proxy or tunnel (Caddy, nginx, Traefik, Cloudflare Tunnel...): there every request
  reaches the container from the proxy, so it looks like it comes from your network.

**On Docker Desktop (Windows and macOS)** the container sees every request as coming from Docker's own internal
address, wherever it really comes from: this PC, your phone, or the internet. So with the default setting, a port
reachable from outside would ask nobody for the token. If anything outside your home can reach the port, set
`NO_TOKEN_ON_LAN=false`, with no exceptions. On Linux, Docker usually keeps the real address of outside clients.

## Update

Run the install command again: it downloads the new image and restarts the container. Your `.env` and your data are
kept. By hand:

```bash
cd ~/libremeal
docker compose pull && docker compose up -d
```

Release notes are in the [changelog](https://github.com/andreadelorenzis/libremeal/blob/main/CHANGELOG.md).

## Backups

- **Automatic**: every night LibreMeal saves a copy of your database in `libremeal/data/backups/`. It keeps the last
  7 days and one per week for 4 weeks.
- **From the app**: **Settings → Database backups** makes a backup now, downloads one, or restores one. Before restoring, the
  current state is saved as a "before restore" backup, so a restore can be undone.
- **On another disk**: set `BACKUP_DIR` in `.env` to a folder mounted in the container (for example a USB disk or a
  NAS share added under `volumes:` in `docker-compose.yml`). Create an empty file named `LIBREMEAL_BACKUPS` in that
  folder: it tells LibreMeal the disk is really mounted, so it never fills the main disk by mistake.

Everything that matters is in `libremeal/data/`: copying that folder is a complete backup. The food database is not
personal data and downloads again if lost.

## Configuration

All settings live in `libremeal/.env`. After a change, run `docker compose up -d` in the folder to apply it.

| Variable | Default | What it does |
|---|---|---|
| `APP_TOKEN` | generated | Token for changes from outside your home network (or everywhere with `NO_TOKEN_ON_LAN=false`). The app asks for it once and remembers it. |
| `TZ` | `UTC` | Your timezone (IANA name, e.g. `Europe/Rome`): days, weeks and meal times use it. |
| `HOST_PORT` | `8080` | Port on your machine. |
| `DEFAULT_LANGUAGE` | `en` | `en` or `it`, until you pick one in Settings. |
| `NO_TOKEN_ON_LAN` | `true` | No token from your home network. `false` behind a reverse proxy or with the port open to the internet ([Security](#security)). |
| `GEMINI_API_KEY` | – | Google AI Studio key: meal analysis, photos, voice and the weekly report. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model to use. |
| `ANTHROPIC_API_KEY` | – | Claude through the API. |
| `INSTALL_CLAUDE_CODE`, `CLAUDE_CODE_OAUTH_TOKEN` | `false`, – | Claude through your Pro/Max subscription ([details](models.md#claude-with-your-subscription)). |
| `MODEL_ID` | first available | Model to use until you choose one in Settings. Your own models go in `data/models.json` ([docs](models.md)). |
| `TRANSCRIBE_BASE_URL`, `TRANSCRIBE_MODEL`, `TRANSCRIBE_API_KEY` | – | An OpenAI-compatible transcription server (e.g. faster-whisper) instead of Gemini for voice notes. |
| `WEEKLY_REPORT_AUTO` | `true` | The AI report every Monday. |
| `FOOD_GROUPS_AUTO` | `true` | Classifies your foods into food groups for the diet score. |
| `BACKUP_AUTO`, `BACKUP_DIR` | `true`, – | The nightly backup and where it goes. |
| `AUTO_DOWNLOAD`, `FOOD_DB_URL`, `FOOD_DB_SHA256` | `true`, official release | Download of the food database on first start. |

## Coming from Health Tracker

`scripts/import_health_tracker.py` in the repository copies meals, your foods and supplements, saved meals, past
analyses, reports, goals and weight history from a Health Tracker database into a fresh LibreMeal, then compares the
daily totals of the two. Instructions are at the top of the script.

## Troubleshooting

**"Docker is not running"**: start Docker Desktop (Windows, macOS) or `sudo systemctl start docker` (Linux), then
run the install command again.

**The page does not open**: check the container with `docker compose ps` in the `libremeal` folder, and the logs with
`docker compose logs -f`. If another program uses the port, change `HOST_PORT` in `.env` and run
`docker compose up -d`.

**"Meal analysis not set up"**: set `GEMINI_API_KEY` (or another model) in `.env`, run `docker compose up -d`, and
check **Settings → AI models**: every model shows why it is not available.

**The food database does not download**: **Settings** shows the status and the error. It retries at
every restart (`docker compose restart`). Behind a proxy or without internet, download `foods.db.gz` from the
[releases](https://github.com/andreadelorenzis/libremeal/releases) by hand and set `FOOD_DB_URL` to a local web server.

**Slow searches on Windows or macOS**: keep the food database in the Docker volume as in the provided
`docker-compose.yml`; a folder shared from Windows or macOS is much slower.

**I lost the token**: it is `APP_TOKEN` in `libremeal/.env`. Change it there and run `docker compose up -d` to set a
new one.

## Uninstall

```bash
cd ~/libremeal
docker compose down -v      # stops LibreMeal and deletes the food database volume
```

Then delete the `libremeal` folder. **Its `data/` folder is your diary**: keep a copy if you may come back.

## Help

Questions go to [GitHub Discussions](https://github.com/andreadelorenzis/libremeal/discussions), bugs to
[issues](https://github.com/andreadelorenzis/libremeal/issues).
