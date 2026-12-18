"""ROCTDOWN opt-in TLS ingress for one ordinary worker channel.

Run only as python -m onec_mcp_toolkit_proxy.remote_ordinary.
Direct TLS termination in uvicorn; does not trust forwarding headers.
The original upstream server and REST routes are not reachable. Legacy MCP SSE may use its authenticated message route.
"""
import asyncio
from dataclasses import dataclass
import ipaddress
import re
import secrets
import ssl
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from starlette.responses import JSONResponse

from .private_files import require_private_file

TOKEN = re.compile(rb"[A-Za-z0-9._~+/-]{32,160}")
HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
CHANNEL = re.compile(r"ordinary-[A-Za-z0-9_-]{1,55}",re.ASCII)
METHODS = {
    "/mcp": {"GET", "POST", "DELETE"},
    "/mcp/message": {"POST"},
    "/1c/ordinary/capabilities": {"GET"},
    "/1c/host/register": {"POST"},
    "/1c/host/poll": {"GET"},
    "/1c/host/release": {"POST"},
    "/1c/result": {"POST"},
}
MAX_BODY = 256 * 1024
BODY_SECONDS = 8

def _token_file(name):
    p=require_private_file(name)
    with p.open("rb") as f: value=f.read(164).rstrip(b"\r\n")
    if not TOKEN.fullmatch(value): raise ValueError("Invalid bearer credential format.")
    return value

@dataclass(frozen=True)
class IngressConfig:
    cert: str
    key: str
    bind: str
    port: int
    origin: str
    authority: bytes
    channel: str
    worker_token: bytes
    mcp_token: bytes

    @classmethod
    def load(cls, env):
        def required(name):
            value=env.get("ROCTDOWN_"+name,"")
            if not value: raise ValueError("Set ROCTDOWN_"+name)
            return value
        certificate=required("HTTPS_CERT")
        key=required("HTTPS_KEY")
        if not Path(certificate).is_file() or not Path(key).is_file():
            raise ValueError("TLS certificate and key are required.")
        require_private_file(key)
        bind=ipaddress.ip_address(env.get("ROCTDOWN_HTTPS_BIND","127.0.0.1"))
        if bind.version!=4 or bind.is_unspecified or bind.is_multicast:
            raise ValueError("Set one concrete IPv4 listener (not all interfaces).")
        port=int(env.get("ROCTDOWN_HTTPS_PORT","6443"))
        if not 1024<=port<=65535: raise ValueError("Invalid TLS listener port.")
        origin=required("REMOTE_ORIGIN")
        if not origin.isascii() or any(ord(x)<33 or ord(x)>126 for x in origin):
            raise ValueError("Specify a canonical HTTPS origin.")
        u=urlsplit(origin)
        if u.scheme!="https" or u.path or u.query or u.fragment or u.username or u.password:
            raise ValueError("Specify HTTPS origin only, without path, login, query or fragment.")
        host=u.hostname
        if host is None: raise ValueError("HTTPS origin has no host.")
        try: ip=ipaddress.ip_address(host)
        except ValueError: ip=None
        if ip is not None:
            if ip.version!=4 or not ip.is_loopback or not bind.is_loopback:
                raise ValueError("An external deployment requires its DNS name.")
        elif not HOSTNAME.fullmatch(host) or len(host)>253:
            raise ValueError("An external deployment requires its DNS name.")
        external_port=u.port or 443
        authority=host+(":"+str(external_port) if external_port!=443 else "")
        if origin!="https://"+authority: raise ValueError("Use a canonical lower-case HTTPS origin.")
        channel=required("REMOTE_CHANNEL")
        if not CHANNEL.fullmatch(channel): raise ValueError("Use one explicit ordinary-* channel.")
        worker=_token_file(required("REMOTE_HOST_TOKEN_FILE"))
        mcp=_token_file(required("REMOTE_MCP_TOKEN_FILE"))
        if secrets.compare_digest(worker,mcp): raise ValueError("Worker and MCP credentials must differ.")
        return cls(certificate,key,str(bind),port,origin,authority.encode("ascii"),channel,worker,mcp)

def application(inner, config):
    async def app(scope, receive, send):
        if scope["type"]=="lifespan":
            return await inner(scope,receive,send)
        if scope["type"]!="http":
            if scope["type"]=="websocket": await send({"type":"websocket.close","code":1008})
            return
        async def reject(status):
            reply=JSONResponse({"error":"Request refused"},status_code=status,
                headers={"Cache-Control":"no-store",**({"WWW-Authenticate":"Bearer"} if status==401 else {})})
            await reply(scope,receive,send)
        if scope.get("scheme")!="https": return await reject(403)
        hs=scope.get("headers",[])
        def vals(key): return [v for k,v in hs if k==key]
        if vals(b"host")!=[config.authority]: return await reject(403)
        # Native MCP/1C supply no Origin. All browser origins (even same origin) are forbidden.
        if vals(b"origin"): return await reject(403)
        path=scope["path"]; raw=scope.get("raw_path")
        if path not in METHODS or raw not in (None,path.encode()): return await reject(404)
        if scope["method"] not in METHODS[path]: return await reject(405)
        auth=vals(b"authorization")
        if len(auth)!=1 or not auth[0].startswith(b"Bearer ") or not TOKEN.fullmatch(auth[0][7:]):
            return await reject(401)
        wanted=config.mcp_token if path in {"/mcp","/mcp/message"} else config.worker_token
        if not secrets.compare_digest(auth[0][7:],wanted): return await reject(401)
        try:
            q=scope.get("query_string",b"").decode("ascii")
            if len(q)>256 or "%" in q or "+" in q: raise ValueError()
            query=parse_qs(q,strict_parsing=True,keep_blank_values=True,max_num_fields=2)
            extras=set(query)-{"channel"}  # No URL-carried token, route selector, dangling query or duplicate fields.
            if query.get("channel")!=[config.channel]:
                raise ValueError()
            if path=="/mcp/message":
                if extras!={"session_id"} or len(query["session_id"])!=1 or not re.fullmatch(r"[a-f0-9]{32}",query["session_id"][0]):
                    raise ValueError()
            elif extras and not (path=="/1c/host/poll" and extras=={"timeout"} and len(query["timeout"])==1):
                raise ValueError()
        except (ValueError,UnicodeDecodeError):
            return await reject(400)
        cl=vals(b"content-length")
        if len(cl)>1 or (cl and (not re.fullmatch(rb"[0-9]{1,9}",cl[0]) or int(cl[0])>MAX_BODY)):
            return await reject(413)
        # Strictly bound all frames actually received, including chunked requests.
        body=bytearray()
        try:
            async with asyncio.timeout(BODY_SECONDS):
                while True:
                    event=await receive()
                    if event["type"]=="http.disconnect": return
                    chunk=event.get("body",b"")
                    if len(chunk)>MAX_BODY-len(body): return await reject(413)
                    body.extend(chunk)
                    if not event.get("more_body"): break
        except TimeoutError:
            return await reject(408)
        # Uvicorn handles framing; do not propagate credentials or arbitrary proxy headers.
        streamed=False
        async def forward_body():
            nonlocal streamed
            if streamed: return await receive()
            streamed=True
            return {"type":"http.request","body":bytes(body),"more_body":False}
        allowed={b"accept",b"content-type",b"mcp-session-id",b"mcp-protocol-version",b"last-event-id",b"x-mcp-host-lease"}
        headers=[(k,v) for k,v in hs if k in allowed]
        headers += [(b"host",b"127.0.0.1"),(b"content-length",str(len(body)).encode())]
        new_scope={**scope,"headers":headers}
        if path=="/1c/ordinary/capabilities":
            import json
            from .host_api import ordinary_capabilities
            # Explicit marker verifies that both TLS and the separate worker bearer were met.
            return await JSONResponse({**ordinary_capabilities(),"ordinary_remote_ingress":1},
                headers={"Cache-Control":"no-store"})(scope,forward_body,send)
        return await inner(new_scope,forward_body,send)
    return app

def main():
    import os
    import uvicorn
    from .ordinary import app
    c=IngressConfig.load(os.environ)
    uvicorn.run(application(app,c),host=c.bind,port=c.port,
        ssl_certfile=c.cert,ssl_keyfile=c.key,ssl_version=ssl.PROTOCOL_TLS_SERVER,
        access_log=False,proxy_headers=False,log_level="warning",http="h11",
        timeout_keep_alive=5,limit_concurrency=32)

if __name__=="__main__": main()
