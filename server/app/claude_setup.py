"""Claude Code installed when the container starts, with INSTALL_CLAUDE_CODE=true in .env (the "Claude
(subscription)" models). The published image does not carry it: it is Anthropic's program, not ours to
redistribute, and about 200 MB that most users never need.

It runs Anthropic's own install script (https://claude.ai/install.sh), which downloads it into the container
(~/.local). A restart keeps it; a new container (after an update) downloads it again. While it installs, the
models say so in Settings; if it fails, the reason is shown and it retries at the next start.
"""
import os
import shutil
import subprocess
import threading

from .i18n import tr

INSTALL_CMD = "set -o pipefail; curl -fsSL https://claude.ai/install.sh | bash"
TIMEOUT = 600
_state = {"status": "off", "error": ""}          # off | installing | ready | failed


def enabled() -> bool:
    return os.environ.get("INSTALL_CLAUDE_CODE", "").strip().lower() in ("1", "true", "yes", "on")


def problem() -> str | None:
    """Why Claude Code is missing, when that is not just INSTALL_CLAUDE_CODE left off."""
    if _state["status"] == "installing":
        return tr("Claude Code is being installed (about a minute after the start): try again shortly",
                  "Claude Code è in installazione (circa un minuto dopo l'avvio): riprova tra poco")
    if _state["status"] == "failed":
        return tr(f"Claude Code installation failed: {_state['error']}. It retries at the next restart",
                  f"installazione di Claude Code non riuscita: {_state['error']}. Si riprova al prossimo riavvio")
    return None


def _install():
    try:
        r = subprocess.run(["bash", "-c", INSTALL_CMD], capture_output=True, text=True, timeout=TIMEOUT)
        if r.returncode != 0 or not shutil.which("claude"):
            lines = (r.stderr or r.stdout or "").strip().splitlines()
            raise RuntimeError(lines[-1] if lines else f"exit code {r.returncode}")
        _state.update(status="ready", error="")
        print("[claude] Claude Code installed")
    except Exception as e:                       # no network, timeout, unsupported platform...
        _state.update(status="failed", error=str(e)[:300])
        print(f"[claude] Claude Code not installed: {e}")


def start():
    """At startup: installs Claude Code in the background if it is asked for and missing."""
    if not enabled() or shutil.which("claude"):
        return
    _state.update(status="installing", error="")
    print("[claude] installing Claude Code (INSTALL_CLAUDE_CODE=true)…")
    threading.Thread(target=_install, daemon=True).start()
