"""Gemini adapter (google-genai), with manual function calling: the loop decides when to run the tools."""
import base64
import re
import time
import uuid

from .. import waiting
from ..types import Msg, ProviderError, ToolCall, ToolSpec, Turn


def _b64(b: bytes | None) -> str | None:
    return base64.b64encode(b).decode() if b else None


def _unb64(s: str | None) -> bytes | None:
    return base64.b64decode(s) if s else None


# waits after a 429 before giving up (about two minutes in all); the answer's retryDelay wins when present
RATE_LIMIT_WAITS = (5, 10, 20, 30, 30, 30)


def _retry_delay(e) -> float | None:
    """Seconds suggested by Gemini in the 429 answer (RetryInfo.retryDelay, e.g. "37s"), at most a minute."""
    m = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", str(getattr(e, "details", "") or e))
    return min(float(m.group(1)), 60) if m else None


class GeminiProvider:
    schema_with_tools = True

    def __init__(self, model: str, api_key: str, temperature: float = 0.2, **_):
        from google import genai
        from google.genai import types
        self.model = model
        self.temperature = temperature
        # server errors: retried quietly by the SDK. The request limit (429) is retried in complete(), where the
        # wait can be shown to the user (the free tier allows a few requests per minute)
        retry = types.HttpRetryOptions(attempts=4, initial_delay=2, max_delay=15, exp_base=2,
                                       http_status_codes=[500, 502, 503, 504])
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(retry_options=retry))

    # ---------- neutral format -> Gemini ----------

    def _contents(self, messages: list[Msg]):
        from google.genai import types
        contents = []
        for m in messages:
            if m.role == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=m.text)]))
            elif m.role == "assistant":
                parts = []
                if m.text:
                    parts.append(types.Part(text=m.text, thought_signature=_unb64(m.meta.get("thought_signature"))))
                for c in m.tool_calls:
                    # Gemini 3 wants the thought_signature of the calls back, otherwise it errors
                    parts.append(types.Part(
                        function_call=types.FunctionCall(name=c.name, args=c.args, id=c.meta.get("gemini_id")),
                        thought_signature=_unb64(c.meta.get("thought_signature"))))
                if parts:
                    contents.append(types.Content(role="model", parts=parts))
            elif m.role == "tool":
                result = m.result if isinstance(m.result, dict) else {"result": m.result}
                part = types.Part(function_response=types.FunctionResponse(
                    name=m.name, response=result, id=m.meta.get("gemini_id")))
                # consecutive tool responses must be grouped in a single "user" turn
                if contents and contents[-1].role == "user" and contents[-1].parts[0].function_response:
                    contents[-1].parts.append(part)
                else:
                    contents.append(types.Content(role="user", parts=[part]))
        return contents

    def complete(self, system: str, messages: list[Msg], tools: list[ToolSpec], schema: dict | None = None) -> Turn:
        from google.genai import errors, types
        config = types.GenerateContentConfig(
            response_mime_type="application/json" if schema else None,
            response_json_schema=schema,
            system_instruction=system,
            temperature=self.temperature,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                for t in tools])] if tools else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents = self._contents(messages)
        for wait in (*RATE_LIMIT_WAITS, None):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                break
            except errors.APIError as e:
                if e.code != 429 or wait is None:
                    raise ProviderError(f"Gemini: {e.message or e}", status=e.code) from e
                wait = _retry_delay(e) or wait
                waiting.notify(wait)
                time.sleep(wait)

        turn = Turn()
        cand = (resp.candidates or [None])[0]
        parts = (cand.content.parts if cand and cand.content and cand.content.parts else [])
        texts = []
        for p in parts:
            if p.function_call:
                fc = p.function_call
                meta = {"thought_signature": _b64(p.thought_signature)}
                if fc.id:
                    meta["gemini_id"] = fc.id
                turn.tool_calls.append(ToolCall(id=fc.id or uuid.uuid4().hex[:12], name=fc.name,
                                                args=dict(fc.args or {}), meta=meta))
            elif p.text and not p.thought:
                texts.append(p.text)
                if p.thought_signature and "thought_signature" not in turn.meta:
                    turn.meta["thought_signature"] = _b64(p.thought_signature)
        turn.text = "".join(texts).strip()
        if not parts and cand is not None and cand.finish_reason:
            turn.meta["finish_reason"] = str(cand.finish_reason)
        if u := resp.usage_metadata:
            turn.usage = {"input": u.prompt_token_count or 0, "output": u.candidates_token_count or 0}
        return turn
