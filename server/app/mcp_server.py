"""MCP server: an AI assistant (Claude Desktop, Claude Code, any MCP client) reads the diary and proposes changes.

- Streamable HTTP on /mcp, stateless (every request stands alone), protected by APP_TOKEN as a Bearer token. The
  home-network exception of NO_TOKEN_ON_LAN does not apply here: an MCP client always sends the token.
- Read tools answer at once; write tools only create proposals (proposals.py), which the user approves or rejects
  in the app. The MCP never writes to the diary by itself.
- Tools in mcp_tools.py.
"""
import json
import secrets
from contextlib import asynccontextmanager

import anyio
from fastapi.encoders import jsonable_encoder
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from sqlmodel import Session

from . import config, proposals
from .db import get_engine
from .errors import ServiceError
from .mcp_tools import TOOLS, ToolError

MAX_RESULT_CHARS = 60_000
PROPOSAL_NOTE = "\n\nCreates a PROPOSAL only: the user approves or rejects it in LibreMeal; nothing is logged until then."


def instructions() -> str:
    return ("LibreMeal: the user's food diary (meals, foods, supplements, water, weight and nutrition goals). "
            f"Amounts in grams, ml and kcal; days and times are local ({config.LOCAL_TZ}). Answer in the user's "
            "language. Write tools never change the diary: they create a proposal that the user approves or rejects "
            "in LibreMeal's Log page. After creating one, tell the user to approve it there; do not say it is logged. "
            "To log a meal described in words prefer log_meal_text (LibreMeal's own analysis); use search_food and "
            "log_foods for exact products.")


async def _list_tools(_ctx, _params) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[
        types.Tool(name=t.name, description=t.description + (PROPOSAL_NOTE if t.kind == "write" else ""),
                   input_schema=t.schema(),
                   annotations=types.ToolAnnotations(read_only_hint=t.kind == "read", destructive_hint=False))
        for t in TOOLS.values()])


def _call(name: str, arguments: dict) -> tuple[str, bool]:
    """Runs a tool in its own DB session. Returns (JSON text, is_error)."""
    tool = TOOLS.get(name)
    if tool is None:
        return f"Unknown tool '{name}'", True
    try:
        with Session(get_engine()) as session:
            result = proposals.create(session, name, arguments) if tool.kind == "write" \
                else tool.run(session, tool.validate(arguments))
            text = json.dumps(jsonable_encoder(result), ensure_ascii=False)
    except (ToolError, ServiceError) as e:
        return getattr(e, "detail", None) or str(e), True
    except Exception as e:  # a bug in a tool must not bring the server down
        print(f"[mcp] error in {name}: {e!r}", flush=True)
        return f"Internal error of the tool: {e}", True
    if len(text) > MAX_RESULT_CHARS:
        return "Result too long: narrow the date range. Start:\n" + text[:MAX_RESULT_CHARS], False
    return text, False


async def _call_tool(_ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    text, is_error = await anyio.to_thread.run_sync(_call, params.name, params.arguments or {})
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=is_error)


async def _reply(send, status: int, detail: str):
    body = json.dumps({"detail": detail}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class McpEndpoint:
    """ASGI app on /mcp: checks the token and hands the request to the SDK session manager."""

    def __init__(self):
        self.manager: StreamableHTTPSessionManager | None = None

    @asynccontextmanager
    async def lifespan(self):
        import os
        server = Server("libremeal", version=os.environ.get("APP_VERSION", "dev"), instructions=instructions(),
                        on_list_tools=_list_tools, on_call_tool=_call_tool)
        # the SDK's DNS rebinding protection would reject LAN host names: the token protects the endpoint
        self.manager = StreamableHTTPSessionManager(
            app=server, json_response=True, stateless=True,
            security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False))
        async with self.manager.run():
            try:
                yield
            finally:
                self.manager = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        if not config.APP_TOKEN:
            return await _reply(send, 503, "APP_TOKEN is not set on the server")
        auth = dict(scope.get("headers") or []).get(b"authorization", b"")
        if not secrets.compare_digest(auth, f"Bearer {config.APP_TOKEN}".encode()):
            return await _reply(send, 401, "Invalid token")
        if self.manager is None:
            return await _reply(send, 503, "MCP server not started")
        await self.manager.handle_request(scope, receive, send)


endpoint = McpEndpoint()
