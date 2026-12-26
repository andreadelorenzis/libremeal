"""The AI model of the app, through the providers of agent/providers.

The model chosen in Settings (ai_models.py), otherwise MODEL_ID: an entry of models.json (Gemini, Claude, or an
OpenAI-compatible server such as Ollama with a local model); without either, the first available model (Gemini
GEMINI_MODEL by default). The answers that must be data come back as JSON following a schema.
"""
import json
import re

import httpx
from pydantic import BaseModel

from .. import config
from ..i18n import current, language_name, tr
from ..agent import registry
from ..agent.types import Msg, ProviderError, ToolSpec, Turn


class ModelUnavailable(RuntimeError):
    """The model cannot serve the request (overload, request limit, server error or unreachable), even after
    the retries: the analysis stops instead of carrying on with fallback steps."""


def entry() -> registry.ModelEntry:
    from .. import ai_models
    models = registry.load_models()
    if model_id := ai_models.model_id() or config.MODEL_ID:
        found = next((m for m in models if m.id == model_id), None)
        if found is not None:
            return found
        return registry.ModelEntry(id=model_id, label=model_id, provider="missing", model="")
    return next((m for m in models if m.problem() is None), models[0])


def problem() -> str | None:
    """Why the meals model cannot be used, or None."""
    e = entry()
    if e.provider == "missing":
        return tr(f"MODEL_ID={e.id} is not in models.json", f"MODEL_ID={e.id} non è in models.json")
    if (p := e.problem()) is not None:
        return tr(f"meal model {e.label}: {p}", f"modello dei pasti {e.label}: {p}")
    return None


def label() -> str:
    e = entry()
    return e.model or e.label


def provider():
    return registry.get_provider(entry())


def schema(model: type[BaseModel]) -> dict:
    from ..agent.schema import clean_schema
    return clean_schema(model.model_json_schema())


def unavailable(e: Exception) -> ModelUnavailable | None:
    """The error translated into ModelUnavailable if the service cannot serve the request, otherwise None."""
    if isinstance(e, ModelUnavailable):
        return e
    if not isinstance(e, ProviderError) or not e.unavailable:
        return None
    name = entry().label
    if e.status is None:
        return ModelUnavailable(tr(f"{name} cannot be reached. Check that the model server is running.",
                                   f"{name} non è raggiungibile. Controlla che il server del modello sia acceso."))
    if e.status == 429:
        return ModelUnavailable(tr(f"Request limit reached for {name}. Try again in a few minutes.",
                                   f"Raggiunto il limite di richieste a {name}. Riprova tra qualche minuto."))
    if e.status in (503, 529):
        return ModelUnavailable(tr(f"{name} is overloaded right now. Try again in a few minutes.",
                                   f"{name} è sovraccarico in questo momento. Riprova tra qualche minuto."))
    return ModelUnavailable(tr(f"{name} is not answering (error {e.status}). Try again later.",
                               f"{name} non risponde (errore {e.status}). Riprova più tardi."))


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_json(text: str) -> dict | None:
    """The JSON object of an answer (also inside ```json fences), or None."""
    text = _FENCE.sub("", (text or "").strip())
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        text = text[start:end + 1]
    try:
        out = json.loads(text)
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def ask_json(prompt: str, out: type[BaseModel], system: str = "") -> dict:
    """One call without tools; the answer as a dict following the schema of `out` ({} if it is not JSON)."""
    turn: Turn = provider().complete(system or "Answer only with the requested JSON.",
                                     [Msg(role="user", text=prompt)], [], schema=schema(out))
    return parse_json(turn.text) or {}


def schema_with_tools() -> bool:
    """True if the provider takes the output schema together with the tools; otherwise the final JSON always comes
    from one more call without tools (Claude Code, OpenAI-compatible servers)."""
    return bool(getattr(provider(), "schema_with_tools", False))


def complete(system: str, messages: list[Msg], tools: list[ToolSpec], out: type[BaseModel] | None = None) -> Turn:
    """A step of a conversation with tools; the schema goes along only if the provider handles it with tools."""
    p = provider()
    sch = schema(out) if out is not None and (not tools or getattr(p, "schema_with_tools", False)) else None
    return p.complete(system, messages, tools, schema=sch)


# ---------- voice ----------

TRANSCRIBE_PROMPT = ("Transcribe this audio faithfully, in the language spoken (usually {language}). Someone is "
                     "saying what they ate or drank: expect foods, dishes, brands, amounts and times of day, and when a "
                     "word is unclear prefer the food that sounds like it. Write amounts as digits with their unit "
                     "(\"80 g\", \"2\"). Leave out hesitations, and when the speaker corrects themselves keep the "
                     "correction. Add nothing that was not said. Answer only with the transcribed text, no comments; "
                     "if nobody speaks, answer with an empty text.")


def transcription_problem() -> str | None:
    if config.TRANSCRIBE_BASE_URL or config.GEMINI_API_KEY:
        return None
    if config.ON_DEVICE:
        return tr("voice notes need a Gemini key: add it in Settings",
                  "per le note vocali serve una chiave Gemini: aggiungila in Impostazioni")
    return tr("transcription not set up: set TRANSCRIBE_BASE_URL (e.g. faster-whisper) or GEMINI_API_KEY",
              "trascrizione non configurata: imposta TRANSCRIBE_BASE_URL (es. faster-whisper) o GEMINI_API_KEY")


def transcribe(audio: bytes, mime_type: str) -> str:
    """Voice note -> text: an OpenAI-compatible transcription server if configured, otherwise Gemini."""
    if config.TRANSCRIBE_BASE_URL:
        return _transcribe_openai(audio, mime_type)
    if not config.GEMINI_API_KEY:
        raise ModelUnavailable(transcription_problem())
    return _gemini_media(audio, mime_type, TRANSCRIBE_PROMPT.format(language=language_name()))


def _gemini_media(data: bytes, mime_type: str, prompt: str, gemini: registry.ModelEntry | None = None) -> str:
    """One Gemini call (temperature 0; GEMINI_MODEL unless an entry is given) on an audio or image file plus a
    prompt; the answer text."""
    from google.genai import errors, types

    from ..agent.providers.gemini import GeminiProvider
    gemini = gemini or registry.ModelEntry(id="food-media", label="Gemini", provider="gemini",
                                           model=config.GEMINI_MODEL)
    g = registry.get_provider(gemini)
    assert isinstance(g, GeminiProvider)
    try:
        resp = g.client.models.generate_content(
            model=gemini.model,
            contents=[types.Part.from_bytes(data=data, mime_type=mime_type), prompt],
            config=types.GenerateContentConfig(temperature=0.0))
    except errors.APIError as e:
        err = ProviderError(f"Gemini: {e.message or e}", status=e.code)
        raise (unavailable(err) or err) from e
    return (resp.text or "").strip()


# ---------- photo ----------
# The photo becomes a text description of the meal, which then goes through the usual analysis (DB search and
# nutrition values) with the meals model. The photo model is chosen apart in Settings (Gemini or Claude through
# Claude Code); not chosen: the first Gemini of agent_models.json, or Gemini GEMINI_MODEL.

CLAUDE_IMAGE_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp")


def _default_gemini() -> registry.ModelEntry:
    return registry.ModelEntry(id="food-photo", label=f"Gemini ({config.GEMINI_MODEL})", provider="gemini",
                               model=config.GEMINI_MODEL)


def photo_entries() -> list[registry.ModelEntry]:
    """The models that can describe the photos."""
    from ..ai_models import PHOTO_PROVIDERS
    out = [m for m in registry.load_models() if m.provider in PHOTO_PROVIDERS]
    return out if any(m.provider == "gemini" for m in out) else [_default_gemini(), *out]


def photo_entry(session=None) -> registry.ModelEntry:
    from .. import ai_models
    entries = photo_entries()
    chosen = ai_models.photo_model_id(session)
    return next((m for m in entries if m.id == chosen), None) or \
        next(m for m in entries if m.provider == "gemini")

PHOTO_PROMPT = """Look at the photo of a meal and describe it in {language} the way a person would type it to log it,
on a single line: each food with its estimated amount in grams (ml for drinks, pieces for fruit, eggs and the
like), separated by commas. Example: "120 g pasta with tomato sauce, 20 g parmesan, 1 apple".
- Estimate realistic portions from the size of the plate and cutlery.
- If packages or labels are visible, write brand and product (e.g. "125 g Fage 0% greek yogurt").
- List visible toppings (oil, sauce, grated cheese) separately only if they are obvious.
- Answer only with the description, no comments. If there is no food in the photo, answer with an empty line.
{note}"""

PHOTO_NOTE = """
The user wrote this note: "{text}". The amounts, names and details it gives win over your estimates;
if it points to a part of what is visible (e.g. "half", "a third"), estimate the whole first and then apply the
fraction; keep at the start of the line, word for word, any time or meal words (e.g. "last night", "for lunch").
Return the full description, which replaces the note."""


def photo_problem() -> str | None:
    e = photo_entry()
    if (p := e.problem()) is not None:
        return tr(f"photo model {e.label}: {p}", f"modello delle foto {e.label}: {p}")
    return None


PHOTO_BARCODES = """
These products were identified by barcode: {products}. Do not identify them again: only estimate how much of each is
in the photo (if a whole package, its usual portion), keep their code in square brackets right after the name, e.g.
"{example} 170 g", and describe the other foods as usual."""


def describe_photo(image: bytes, mime_type: str, note: str = "", products: list[dict] | None = None) -> str:
    """Meal photo (plus an optional note of the user, and the products already found by barcode) -> a text
    description of the meal."""
    if (p := photo_problem()) is not None:
        raise ModelUnavailable(p)
    note = note.strip()
    extra = PHOTO_NOTE.format(text=note) if note else ""
    if products:
        names = [" ".join(x for x in (r.get("brand"), r["name"]) if x) + f" [{r['id']}]" for r in products]
        extra += PHOTO_BARCODES.format(products="; ".join(names), example=names[0])
    prompt = PHOTO_PROMPT.format(language=language_name(), note=extra)
    e = photo_entry()
    if e.provider == "claude_code":
        if mime_type not in CLAUDE_IMAGE_TYPES:
            raise ValueError(tr(f"format {mime_type} not supported by Claude (JPEG, PNG, GIF or WebP)",
                                 f"formato {mime_type} non supportato da Claude (JPEG, PNG, GIF o WebP)"))
        try:
            text = registry.get_provider(e).describe_image(image, mime_type, prompt)
        except ProviderError as err:
            raise (unavailable(err) or err) from err
    else:
        text = _gemini_media(image, mime_type, prompt, e)
    return " ".join(text.split())


_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav",
        "audio/x-wav": "wav", "audio/aac": "aac"}


def _transcribe_openai(audio: bytes, mime_type: str, transport: httpx.BaseTransport | None = None) -> str:
    url = config.TRANSCRIBE_BASE_URL.rstrip("/") + "/audio/transcriptions"
    ext = _EXT.get((mime_type or "").split(";")[0].strip(), "webm")
    headers = {"Authorization": f"Bearer {config.TRANSCRIBE_API_KEY}"} if config.TRANSCRIBE_API_KEY else {}
    try:
        with httpx.Client(timeout=120, transport=transport, headers=headers) as c:
            resp = c.post(url, files={"file": (f"audio.{ext}", audio, mime_type or "application/octet-stream")},
                          data={"model": config.TRANSCRIBE_MODEL, "language": current(), "response_format": "json"})
    except httpx.HTTPError as e:
        raise ModelUnavailable(tr(f"Transcription server not reachable at {url} ({e})",
                                  f"Server di trascrizione non raggiungibile su {url} ({e})")) from e
    if resp.status_code >= 400:
        raise ModelUnavailable(tr(f"Transcription failed (error {resp.status_code}): {resp.text[:200]}",
                                  f"Trascrizione non riuscita (errore {resp.status_code}): {resp.text[:200]}"))
    try:
        return (resp.json().get("text") or "").strip()
    except ValueError:
        return resp.text.strip()
