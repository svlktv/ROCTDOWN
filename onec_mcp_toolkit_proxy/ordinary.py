"""Loopback HTTP boundary for ordinary applications; no legacy / REST tools."""
import os
import re
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.applications import Starlette

from .channel_middleware import ChannelMiddleware
from .host_api import ORDINARY_CHANNEL, ordinary_capabilities, poll_host, register_ordinary_host, release_host
from .server import health_check, lifespan, receive_result, streamable_app

# Rely on the loopback binding as a local transport fence, not user authentication.
LOCAL_HOST = re.compile(rb"127\.0\.0\.1(?::[0-9]{1,5})?")
ROUTES_REQUIRING_CHANNEL = frozenset({
    "/1c/host/register", "/1c/host/poll", "/1c/host/release", "/1c/result", "/mcp",
})


async def capabilities(request: Request) -> JSONResponse:
    return JSONResponse(ordinary_capabilities())


async def leased_result(request: Request) -> JSONResponse:
    if not request.headers.get("X-MCP-Host-Lease"):
        return JSONResponse({"error": "Valid ordinary lease required"}, status_code=409)
    return await receive_result(request)


_transport = ChannelMiddleware(Starlette(routes=[
    Route("/health", health_check, methods=["GET"]),
    Route("/1c/ordinary/capabilities", capabilities, methods=["GET"]),
    Route("/1c/host/register", register_ordinary_host, methods=["POST"]),
    Route("/1c/host/poll", poll_host, methods=["GET"]),
    Route("/1c/host/release", release_host, methods=["POST"]),
    Route("/1c/result", leased_result, methods=["POST"]),
    Route("/mcp", streamable_app, methods=["POST", "GET", "DELETE"]),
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
