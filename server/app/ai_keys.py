"""AI keys entered in the Android app (ON_DEVICE), where there is no .env file: Gemini, Claude, or an OpenAI-compatible
server (OpenAI, Ollama on the home network...).

They are kept in data/ai_keys.json, readable only by the app and left out of Android's backup and of the exported file.
The API never gives a key back, only its last characters.
"""
import json
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import config
from .deps import require_dashboard
from .i18n import tr

FIELDS = ("gemini", "anthropic", "custom_url", "custom_model", "custom_key")


def _path():
    return config.DATA_DIR / "ai_keys.json"


def read() -> dict:
    if not config.ON_DEVICE:
        return {}
    try:
        saved = json.loads(_path().read_text(encoding="utf-8"))
        return {k: str(saved[k]) for k in FIELDS if saved.get(k)}
    except (OSError, ValueError, AttributeError):
        return {}


def apply():
    """The keys where the providers look for them."""
    if not config.ON_DEVICE:
        return
    keys = read()
    config.GEMINI_API_KEY = keys.get("gemini", "")
    os.environ["ANTHROPIC_API_KEY"] = keys.get("anthropic", "")


def save(changes: dict):
    keys = {**read(), **{k: v.strip() for k, v in changes.items() if v is not None}}
    keys = {k: v for k, v in keys.items() if v}
    if url := keys.get("custom_url"):
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, tr("The address must start with http:// or https://",
                                        "L'indirizzo deve iniziare con http:// o https://"))
        keys["custom_url"] = url.rstrip("/")
    tmp = _path().with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(keys, f)
    os.replace(tmp, _path())
    apply()


def state() -> dict:
    keys = read()
    def hint(k):
        return f"••••{keys[k][-4:]}" if len(keys.get(k, "")) > 8 else ("••••" if keys.get(k) else "")
    return {"gemini": hint("gemini"), "anthropic": hint("anthropic"), "custom_key": hint("custom_key"),
            "custom_url": keys.get("custom_url", ""), "custom_model": keys.get("custom_model", "")}


class KeysIn(BaseModel):
    """Only the fields sent change; an empty string removes that key."""
    gemini: str | None = Field(None, max_length=400)
    anthropic: str | None = Field(None, max_length=400)
    custom_url: str | None = Field(None, max_length=400)
    custom_model: str | None = Field(None, max_length=200)
    custom_key: str | None = Field(None, max_length=400)


def _on_device():
    if not config.ON_DEVICE:
        raise HTTPException(404, "Only in the Android app: on a server the keys are in the .env file")


router = APIRouter(prefix="/api/ai-keys", dependencies=[Depends(_on_device), Depends(require_dashboard)])


@router.get("")
def get_keys():
    return state()


@router.put("")
def put_keys(payload: KeysIn):
    save(payload.model_dump())
    return state()
