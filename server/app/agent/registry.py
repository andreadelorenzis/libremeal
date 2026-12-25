"""Registry of the AI models the app can use (meal analysis, photos, weekly report).

The list is in `data/models.json` (optional; without the file: Gemini and Claude, with the keys from .env).
Keys never go in the JSON: each entry gives the NAME of the environment variable that holds it.

    [{"id": "gemini", "label": "Gemini", "provider": "gemini", "model": "gemini-3.5-flash-lite",
      "api_key_env": "GEMINI_API_KEY", "options": {"temperature": 0}}]

- provider: key of PROVIDERS below
- provider "anthropic" (Claude): key in ANTHROPIC_API_KEY, unless api_key_env says otherwise
- base_url: required for "openai_compat" (Ollama, LM Studio, DeepSeek, OpenAI...); there the key is optional
- provider "claude_code": Claude through Claude Code (`claude -p`) with the Claude subscription, no API key;
  model is an alias ("opus", "sonnet") or a full name, options may hold {"effort": "low"}
"""
import json
import os
from dataclasses import dataclass, field
from typing import Callable

from .. import config
from ..i18n import tr
from .types import ProviderError


def _gemini(entry: "ModelEntry", api_key: str):
    from .providers.gemini import GeminiProvider
    return GeminiProvider(model=entry.model, api_key=api_key, **entry.options)


def _openai_compat(entry: "ModelEntry", api_key: str):
    from .providers.openai_compat import OpenAICompatProvider
    return OpenAICompatProvider(model=entry.model, base_url=entry.base_url, api_key=api_key, **entry.options)


def _anthropic(entry: "ModelEntry", api_key: str):
    from .providers.anthropic import AnthropicProvider
    return AnthropicProvider(model=entry.model, api_key=api_key, base_url=entry.base_url, **entry.options)


def _claude_code(entry: "ModelEntry", api_key: str):
    from .providers.claude_code import ClaudeCodeProvider
    return ClaudeCodeProvider(model=entry.model, **entry.options)


# provider -> factory(entry, api_key). To add one: a module in providers/ and a line here.
PROVIDERS: dict[str, Callable] = {"gemini": _gemini, "openai_compat": _openai_compat, "anthropic": _anthropic,
                                  "claude_code": _claude_code}


CUSTOM = "custom"           # the OpenAI-compatible server entered in the Android app (ai_keys.py)


@dataclass
class ModelEntry:
    id: str
    label: str
    provider: str
    model: str
    api_key_env: str | None = None
    base_url: str | None = None
    allow_write: bool = True                      # accepted for agent_models.json files of Health Tracker, unused
    tool_set: str = "full"
    options: dict = field(default_factory=dict)   # e.g. {"temperature": 0.2}

    def api_key(self) -> str:
        key = os.environ.get(self.api_key_env, "") if self.api_key_env else ""
        if self.id == CUSTOM and config.ON_DEVICE:
            from .. import ai_keys
            key = ai_keys.read().get("custom_key", "")
        if not key and self.provider == "gemini":
            key = config.GEMINI_API_KEY
        if not key and self.provider == "anthropic":
            key = os.environ.get("ANTHROPIC_API_KEY", "")
        return key

    def problem(self) -> str | None:
        """Why the model cannot be used, or None."""
        if self.provider not in PROVIDERS:
            return tr(f"provider '{self.provider}' not supported", f"provider '{self.provider}' non supportato")
        if self.provider == "openai_compat" and not self.base_url:
            return tr("base_url missing (e.g. http://host.docker.internal:11434/v1)", "manca base_url (es. http://host.docker.internal:11434/v1)")
        if config.ON_DEVICE and self.provider in ("gemini", "anthropic") and not self.api_key():
            return tr("add its key in Settings", "aggiungi la chiave in Impostazioni")
        if self.api_key_env and not self.api_key():
            return tr(f"{self.api_key_env} missing in the .env file", f"manca {self.api_key_env} nel file .env")
        if self.provider == "gemini" and not self.api_key():
            return tr("GEMINI_API_KEY missing in the .env file", "manca GEMINI_API_KEY nel file .env")
        if self.provider == "anthropic" and not self.api_key():
            return tr("ANTHROPIC_API_KEY missing in the .env file", "manca ANTHROPIC_API_KEY nel file .env")
        if self.provider == "claude_code":
            from .providers.claude_code import auth_problem
            return auth_problem()
        return None

    def public(self) -> dict:
        return {"id": self.id, "label": self.label, "provider": self.provider, "model": self.model,
                "available": self.problem() is None, "problem": self.problem()}


def _default() -> list[ModelEntry]:
    out = _all_default()
    if config.ON_DEVICE:                          # no Claude Code on a phone; the user's own server, if there is one
        from .. import ai_keys
        out = [m for m in out if m.provider != "claude_code"]
        keys = ai_keys.read()
        if keys.get("custom_url") and keys.get("custom_model"):
            out.append(ModelEntry(id=CUSTOM, label=keys["custom_model"], provider="openai_compat",
                                  model=keys["custom_model"], base_url=keys["custom_url"]))
    return out


def _all_default() -> list[ModelEntry]:
    return [ModelEntry(id="gemini", label=f"Gemini ({config.GEMINI_MODEL})", provider="gemini",
                       model=config.GEMINI_MODEL, options={"temperature": 0.0}),
            ModelEntry(id="claude-sonnet", label="Claude Sonnet 5.5", provider="anthropic", model="claude-sonnet-5-5"),
            ModelEntry(id="claude-haiku", label="Claude Haiku 5.5", provider="anthropic", model="claude-haiku-5-5"),
            ModelEntry(id="claude-code-sonnet", label="Claude Sonnet (subscription)", provider="claude_code",
                       model="sonnet"),
            ModelEntry(id="claude-code-haiku", label="Claude Haiku (subscription)", provider="claude_code",
                       model="haiku")]


def load_models() -> list[ModelEntry]:
    path = config.MODELS_FILE
    if not path.exists():
        return _default()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [ModelEntry(**e) for e in raw]
    except (ValueError, TypeError) as e:
        print(f"[models] {path} is not valid ({e}): using the defaults")
        return _default()


_cache: dict[tuple, object] = {}


def get_provider(entry: ModelEntry):
    if problem := entry.problem():
        raise ProviderError(f"{entry.label}: {problem}")
    key = (entry.id, entry.provider, entry.model, entry.base_url, entry.api_key(), json.dumps(entry.options))
    if key not in _cache:
        _cache[key] = PROVIDERS[entry.provider](entry, entry.api_key())
    return _cache[key]
