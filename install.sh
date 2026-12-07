#!/usr/bin/env bash
# LibreMeal installer for Linux and macOS. Docker is the only requirement.
#
#   curl -fsSL https://andreadelorenzis.github.io/libremeal/install.sh | bash
#
# Creates ~/libremeal (or $LIBREMEAL_DIR) with docker-compose.yml and .env, generates the access token, asks for
# an optional Gemini key, picks a free port, starts the container and prints the address.
# Run it again to update: your .env and data are kept.
set -euo pipefail

DIR="${LIBREMEAL_DIR:-$HOME/libremeal}"
RAW="${LIBREMEAL_RAW:-https://raw.githubusercontent.com/andreadelorenzis/libremeal/main}"
GREEN=$'\033[32m'; BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; RESET=$'\033[0m'
[ -t 1 ] || { GREEN=""; BOLD=""; DIM=""; RED=""; RESET=""; }

say()  { printf '%s\n' "$*"; }
step() { printf '%s==>%s %s\n' "$GREEN" "$RESET" "$*"; }
die()  { printf '%sError:%s %s\n' "$RED" "$RESET" "$*" >&2; exit 1; }
# questions read from the terminal even when the script comes from a pipe (curl | bash)
ask()  { local answer=""; if [ -r /dev/tty ]; then read -r -p "$1" answer < /dev/tty || true; fi; printf '%s' "$answer"; }

say "${BOLD}LibreMeal${RESET} ${DIM}— self-hosted food tracker${RESET}"
say ""

# 1. Docker
command -v docker >/dev/null 2>&1 || die "Docker is not installed.
  Linux: https://docs.docker.com/engine/install/   macOS: https://docs.docker.com/desktop/setup/install/mac-install/
  Then run this command again."
docker info >/dev/null 2>&1 || die "Docker is installed but not running (or needs sudo).
  Start Docker Desktop, or on Linux: sudo systemctl start docker, and add yourself to the docker group:
  sudo usermod -aG docker \$USER (then log out and in again)."
if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then COMPOSE="docker-compose"
else die "Docker Compose is missing: https://docs.docker.com/compose/install/"; fi

# 2. folder and files
step "Installing in $DIR"
mkdir -p "$DIR/data"
cd "$DIR"
fetch() { curl -fsSL "$RAW/$1" -o "$2" || die "could not download $RAW/$1"; }
fetch docker-compose.yml docker-compose.yml

random_token() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 24
  else LC_ALL=C tr -dc 'a-f0-9' < /dev/urandom | head -c 48; fi
}
detect_tz() {
  local tz=""
  if [ -n "${TZ:-}" ]; then tz="$TZ"
  elif command -v timedatectl >/dev/null 2>&1; then tz="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
  fi
  if [ -z "$tz" ] && [ -f /etc/timezone ]; then tz="$(cat /etc/timezone)"; fi
  if [ -z "$tz" ] && [ -L /etc/localtime ]; then tz="$(readlink /etc/localtime | sed 's#.*/zoneinfo/##')"; fi
  printf '%s' "${tz:-UTC}"
}
port_free() { ! (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
set_env() {  # set_env KEY VALUE: replaces the line KEY=... in .env
  local tmp; tmp="$(mktemp)"
  awk -v k="$1" -v v="$2" 'BEGIN{FS=OFS="="} $1==k{print k "=" v; next} {print}' .env > "$tmp" && mv "$tmp" .env
}

if [ -f .env ]; then
  step "Keeping your settings in .env"
  PORT="$(grep -E '^HOST_PORT=' .env | cut -d= -f2)"; PORT="${PORT:-8080}"
else
  fetch .env.example .env
  TOKEN="$(random_token)"
  set_env APP_TOKEN "$TOKEN"
  set_env TZ "$(detect_tz)"
  PORT=8080
  while ! port_free "$PORT"; do PORT=$((PORT + 1)); done
  set_env HOST_PORT "$PORT"
  case "${LANG:-}" in it*) set_env DEFAULT_LANGUAGE it ;; esac
  # the key: from GEMINI_API_KEY (unattended installs), else asked on the terminal
  KEY="${GEMINI_API_KEY:-}"
  if [ -z "$KEY" ]; then
    say ""
    say "LibreMeal analyzes meals with an AI model. Gemini has a free tier:"
    say "  get a key at ${BOLD}https://aistudio.google.com/apikey${RESET} (or press Enter and add it later in $DIR/.env)"
    KEY="$(ask "Gemini API key: ")"
    say ""
  fi
  [ -n "$KEY" ] && set_env GEMINI_API_KEY "$KEY"
fi

# 3. start
step "Downloading the image"
$COMPOSE pull
step "Starting LibreMeal"
$COMPOSE up -d

step "Waiting for the server"
for _ in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    TOKEN="$(grep -E '^APP_TOKEN=' .env | cut -d= -f2)"
    say ""
    say "${GREEN}${BOLD}LibreMeal is running.${RESET}"
    say "  Open:   ${BOLD}http://localhost:$PORT${RESET}"
    say "  Token:  ${BOLD}$TOKEN${RESET}  ${DIM}(not needed on your home network; see NO_TOKEN_ON_LAN in .env)${RESET}"
    say ""
    say "${DIM}The food database (about 1.2 GB) downloads in the background on first start: AI analysis turns on when it is ready.${RESET}"
    say "${DIM}Settings: $DIR/.env  ·  Update: run this command again  ·  Logs: cd $DIR && $COMPOSE logs -f${RESET}"
    exit 0
  fi
  sleep 2
done
die "the server did not answer within 3 minutes. Check the logs: cd $DIR && $COMPOSE logs"
