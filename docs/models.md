# AI models

LibreMeal uses an AI model for four jobs: analyzing meals (splitting the text into meals, matching each food in
the database, estimating grams), describing meal photos, classifying food groups for the score, and writing the
weekly report. Voice notes are transcribed by Gemini or by a transcription server.

In **Settings → AI models** you pick one model for everything and a separate one for meal photos. Without a choice,
`MODEL_ID` from `.env` is used, otherwise the first model in the list that is configured.

## Built-in models

Without a `data/models.json` file the list is:

| Model | Needs |
|---|---|
| Gemini (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`) | `GEMINI_API_KEY`, free tier available at [Google AI Studio](https://aistudio.google.com/apikey) |
| Claude Sonnet 5.5, Claude Haiku 5.5 | `ANTHROPIC_API_KEY` from [console.anthropic.com](https://console.anthropic.com) |
| Claude Sonnet / Haiku (subscription) | `INSTALL_CLAUDE_CODE=true` and `CLAUDE_CODE_OAUTH_TOKEN` (below) |

Only Gemini and Claude through the subscription can describe photos.

With the free Gemini tier, several meals at once can hit the rate limit, and the service is sometimes overloaded:
the analysis then stops with a clear message and can be retried.

## Claude with your subscription

With a Claude Pro or Max subscription you can skip the API key: the server runs
[Claude Code](https://code.claude.com) in headless mode (`claude -p`) as a plain model, with no tools of its own,
no settings and no MCP servers.

1. On a computer where Claude Code is logged in with your account, run `claude setup-token`.
2. In `.env`: `INSTALL_CLAUDE_CODE=true` and the token in `CLAUDE_CODE_OAUTH_TOKEN`. Restart the container
   (`docker compose up -d`).
3. Pick **Claude Sonnet (subscription)** in Settings, for everything and/or for the photos.

Claude Code is not in the published image: it is Anthropic's program, so the container downloads it from Anthropic
with their install script when it starts (about 200 MB, a minute or so; Settings says when it is ready). A restart
keeps it; after an update the new container downloads it again. If you build the image yourself, the build argument
of the same name bakes it in.

Each call starts a Claude Code process, so it takes a couple of seconds longer than the API, and the usage counts
toward your subscription limits. `ANTHROPIC_API_KEY` is never passed to Claude Code, so it does not bill the API.
This is meant for your own server with your own subscription: check Anthropic's usage policy before offering it to
other people.

## Your own list: data/models.json

To add models (local ones, other providers, other versions), create `data/models.json`. It replaces the built-in
list, so include every model you want. Keys never go in the file: each entry names the environment variable that
holds its key.

```json
[
  {"id": "gemini", "label": "Gemini", "provider": "gemini", "model": "gemini-3.5-flash-lite",
   "api_key_env": "GEMINI_API_KEY", "options": {"temperature": 0}},
  {"id": "claude-code-sonnet", "label": "Claude Sonnet (subscription)", "provider": "claude_code", "model": "sonnet"},
  {"id": "qwen", "label": "Qwen3-VL 8B (Ollama)", "provider": "openai_compat", "model": "qwen3-vl:8b",
   "base_url": "http://host.docker.internal:11434/v1", "options": {"timeout": 300}}
]
```

| Field | Meaning |
|---|---|
| `id` | Unique name, used in Settings and in `MODEL_ID`. |
| `label` | Shown in Settings. |
| `provider` | `gemini`, `anthropic`, `openai_compat` or `claude_code`. |
| `model` | The provider's model name. For `claude_code`, an alias (`sonnet`, `haiku`, `opus`) or a full name. |
| `api_key_env` | Environment variable with the key. Defaults: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`; optional for `openai_compat`. |
| `base_url` | Required for `openai_compat`. |
| `options` | Passed to the provider, e.g. `{"temperature": 0}`, `{"timeout": 300}`, `{"effort": "low"}` for Claude Code. |

### Local models

The `openai_compat` provider talks to any OpenAI-compatible server: Ollama, LM Studio, llama.cpp, vLLM, and also
hosted ones like DeepSeek, OpenAI or OpenRouter. From the container the host is `host.docker.internal`; on Linux,
Ollama must listen on all interfaces (`OLLAMA_HOST=0.0.0.0`).

The model must handle tool calls and JSON output. On a 12 GB GPU, `qwen3-vl:8b` is a good start. Try it on your
usual meals before relying on it: small models pick the wrong database match more often.

### Voice notes without Gemini

Set `TRANSCRIBE_BASE_URL` to an OpenAI-compatible transcription server, e.g. [Speaches](https://speaches.ai) running
faster-whisper (`TRANSCRIBE_MODEL=Systran/faster-whisper-small`; `medium` is more accurate). The app's language is
passed as the spoken language.

With a local model and a local transcription server, no meal text, photo or voice note leaves your network.
(Photos still need Gemini or Claude.)
