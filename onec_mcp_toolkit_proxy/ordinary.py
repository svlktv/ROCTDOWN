"""Loopback HTTP boundary for ordinary applications; no legacy / REST tools."""
import os
import re
from urllib.parse import parse_qs
from uuid import UUID

from mcp import types as mcp_types
from pydantic import ValidationError

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.applications import Starlette

from .channel_middleware import ChannelMiddleware
from .channel_registry import channel_registry
from .host_api import ORDINARY_CHANNEL, ordinary_capabilities, poll_host, register_ordinary_host, release_host
from .server import (LegacySseMessageApp, _extract_headers, _is_streamable_get, _wants_sse,
                     health_check, legacy_sse_asgi, lifespan, receive_result, streamable_app)

# Rely on the loopback binding as a local transport fence, not user authentication.
LOCAL_HOST = re.compile(rb"127\.0\.0\.1(?::[0-9]{1,5})?")
ROUTES_REQUIRING_CHANNEL = frozenset({
    "/1c/host/register", "/1c/host/poll", "/1c/host/release", "/1c/result", "/mcp", "/mcp/message",
})


async def capabilities(request: Request) -> JSONResponse:
    return JSONResponse(ordinary_capabilities())


async def leased_result(request: Request) -> JSONResponse:
    if not request.headers.get("X-MCP-Host-Lease"):
        return JSONResponse({"error": "Valid ordinary lease required"}, status_code=409)
    return await receive_result(request)


class OrdinaryMcp:
    async def __call__(self, scope, receive, send):
        # Reuse the original SSE transport, without its optional raw-request logger.
        headers = _extract_headers(scope)
        if scope["method"] == "GET" and _wants_sse(headers) and not _is_streamable_get(headers):
            await legacy_sse_asgi(scope, receive, send)
        else:
            await streamable_app(scope, receive, send)


class OrdinarySseMessage:
    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        ids = request.query_params.getlist("session_id")
        try:
            if len(ids) != 1 or len(ids[0]) != 32:
                raise ValueError()
            session = UUID(hex=ids[0]).hex
        except ValueError:
            await JSONResponse({"error":"Invalid SSE session"}, status_code=400)(scope, receive, send)
            return
        if not channel_registry.has_session(session) or channel_registry.get_channel(session) != scope["channel"]:
            await JSONResponse({"error":"No session for this channel"}, status_code=404)(scope, receive, send)
            return
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 16384:
                await JSONResponse({"error":"Request too large"}, status_code=413)(scope, receive, send)
                return
            raw.extend(part)
        try:
            # The stock error logger includes the invalid body. Reject it without logging.
            mcp_types.JSONRPCMessage.model_validate_json(bytes(raw))
        except ValidationError:
            await JSONResponse({"error":"Invalid JSON-RPC"}, status_code=400)(scope, receive, send)
            return
        body = bytes(raw)
        sent = False
        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type":"http.request","body":body,"more_body":False}
        await LegacySseMessageApp()(scope,replay,send)


_transport = ChannelMiddleware(Starlette(routes=[
    Route("/health", health_check, methods=["GET"]),
    Route("/1c/ordinary/capabilities", capabilities, methods=["GET"]),
    Route("/1c/host/register", register_ordinary_host, methods=["POST"]),
    Route("/1c/host/poll", poll_host, methods=["GET"]),
    Route("/1c/host/release", release_host, methods=["POST"]),
    Route("/1c/result", leased_result, methods=["POST"]),
    Route("/mcp", OrdinaryMcp(), methods=["POST", "GET", "DELETE"]),
    Route("/mcp/message", OrdinarySseMessage(), methods=["POST"]),
], lifespan=lifespan))


async def app(scope, receive, send):
    if scope["type"] == "http":
        headers = scope.get("headers", [])
        hosts = [v for k, v in headers if k == b"host"]
        if len(hosts) != 1 or LOCAL_HOST.fullmatch(hosts[0]) is None or any(k == b"origin" for k, _ in headers):
            await JSONResponse({"error": "Use a native MCP client on 127.0.0.1"}, status_code=403)(scope, receive, send)
            return
        if scope["path"] in ROUTES_REQUIRING_CHANNEL:
            query = parse_qs(scope.get("query_string", b"").decode("ascii", "replace"), keep_blank_values=True)
            values = query.get("channel", [])
            if len(values) != 1 or not ORDINARY_CHANNEL.fullmatch(values[0]):
                await JSONResponse({"error": "Expected a unique ordinary-* channel"}, status_code=400)(scope, receive, send)
                return
        scope["roctdown_ordinary"] = True
    await _transport(scope, receive, send)


def main():
    import uvicorn
    uvicorn.run("onec_mcp_toolkit_proxy.ordinary:app", host="127.0.0.1",
                port=int(os.environ.get("PORT", "6003")), log_level="warning",
                access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
