#!/usr/bin/env python3
"""Run the real ordinary Python proxy through TLS, using only two distinct test-IP clients.
No deployment/1C executable/production infobase. Only generated localhost test certificates.
"""
import asyncio, json, os, secrets, shutil, socket, ssl, subprocess, sys, tempfile
from pathlib import Path
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.client.sse import sse_client

LISTENER="127.0.0.2"
MCP_CLIENT="127.0.0.3"
WORKER="127.0.0.4"
CHANNEL="ordinary-https-fixture"
Q="?channel="+CHANNEL
CAP="/1c/ordinary/capabilities"+Q
POLL="/1c/host/poll"+Q+"&timeout=0"

def untrusted_context(cert=None):
    ctx=ssl.create_default_context(cafile=str(cert) if cert else None)
    if not ctx.check_hostname or ctx.verify_mode!=ssl.CERT_REQUIRED: raise RuntimeError("Bad fixture TLS context")
    return ctx

def auth(token):
    return {"Authorization":"Bearer "+token}

def stop(p):
    p.terminate()
    try: p.wait(timeout=3)
    except subprocess.TimeoutExpired: p.kill();p.wait(timeout=3)

async def checks(origin, cert, wt, mt, child):
    def config(source, token=None):
        return dict(base_url=origin,headers=auth(token) if token else {},timeout=8,trust_env=False,
                    transport=httpx.AsyncHTTPTransport(verify=untrusted_context(cert),local_address=source))
    async with httpx.AsyncClient(**config(WORKER,wt)) as worker, httpx.AsyncClient(**config(MCP_CLIENT,mt)) as mcp, httpx.AsyncClient(**config(MCP_CLIENT)) as anon:
        for i in range(120):
            try:
                caps=await worker.get(CAP)
                break
            except httpx.ConnectError:
                if child.poll() is not None: raise RuntimeError("Fixture TLS server did not start")
                await asyncio.sleep(.075)
        else: raise RuntimeError("Fixture TLS not ready")
        assert caps.status_code==200 and caps.json()["ordinary_remote_ingress"]==1, caps.status_code
        tls=caps.extensions["network_stream"].get_extra_info("ssl_object")
        assert tls.version() in ("TLSv1.2","TLSv1.3")
        assert caps.extensions["network_stream"].get_extra_info("client_addr")[0]==WORKER
        async with httpx.AsyncClient(base_url=origin,verify=untrusted_context(),trust_env=False,timeout=4) as wrong_ca:
            try: await wrong_ca.get(CAP)
            except httpx.ConnectError as e: assert "CERTIFICATE_VERIFY_FAILED" in str(e)
            else: raise AssertionError("Certificate not verified")
        assert (await anon.get(CAP)).status_code==401
        assert (await mcp.get(CAP)).status_code==401
        assert (await worker.post("/mcp"+Q,json={})).status_code==401
        assert (await anon.post("/mcp"+Q,json={})).status_code==401
        assert (await worker.get(CAP,headers={"Host":"wrong.example"})).status_code==403
        assert (await worker.get(CAP,headers={"Origin":"https://evil.example"})).status_code==403
        assert (await worker.get(CAP+"&channel="+CHANNEL)).status_code==400
        assert (await worker.get("/1c/ordinary/capabilities?channel=ordinary-no")).status_code==400
        assert (await worker.get(CAP+"&token=ignored-test-value")).status_code==400
        assert (await worker.get("/1c/status"+Q)).status_code==404
        assert (await mcp.post("/api/execute_code"+Q,json={})).status_code==404
        assert (await worker.get("/1c/host/register"+Q)).status_code==405
        register="/1c/host/register"+Q
        assert (await worker.post(register,content=b"0"*(256*1024+1))).status_code==413
        async def oversized():
            for _ in range(9): yield b"0"*32768
        assert (await worker.post(register,content=oversized())).status_code==413
        body=dict(version=1,finalization_owner="proxy",base="synthetic",registration="fixture",
                  user="",instance=str(uuid4()),epoch=str(uuid4()),ordinary_profile="read-only-v1",tools=["get_metadata"])
        assert (await mcp.post(register,json=body)).status_code==401
        forbidden={**body,"tools":["get_metadata","execute_code"]}
        assert (await worker.post(register,json=forbidden)).status_code==400
        endpoint=origin+"/mcp"+Q
        async with streamable_http_client(endpoint,http_client=mcp) as (recv,send,_):
            async with ClientSession(recv,send) as session:
                await session.initialize()
                async def names(): return {t.name for t in (await session.list_tools()).tools}
                assert await names()==set()
                r=await worker.post(register,json=body)
                assert r.status_code==200, r.status_code
                lease={"X-MCP-Host-Lease":r.json()["lease"]}
                assert await names()=={"get_metadata"}
                pending=asyncio.create_task(session.call_tool("get_metadata",{}))
                try:
                    for _ in range(100):
                        got=await worker.get(POLL,headers=lease)
                        if got.status_code==200: break
                        assert got.status_code==204,got.status_code
                        await asyncio.sleep(.025)
                    else: raise AssertionError("Tool request did not reach synthetic worker.")
                    command=got.json()
                    assert command["tool"]=="get_metadata"
                    assert got.extensions["network_stream"].get_extra_info("client_addr")[0]==WORKER
                    reply=dict(id=command["id"],success=True,data=[{"Тип":"Документ","Количество":7}])
                    assert (await mcp.post("/1c/result"+Q,headers=lease,json=reply)).status_code==401
                    assert (await worker.post("/1c/result"+Q,json=reply)).status_code==409
                    assert (await worker.post("/1c/result"+Q,headers=lease,json=reply)).status_code==200
                    response=await asyncio.wait_for(pending,6)
                    wrapper=response.structuredContent or json.loads(response.content[0].text)
                    value=wrapper.get("result",wrapper)
                    assert not response.isError and value["data"]==reply["data"]
                finally:
                    if not pending.done(): pending.cancel(); await asyncio.gather(pending,return_exceptions=True)
                probe=await mcp.get(CAP)
                assert probe.extensions["network_stream"].get_extra_info("client_addr")[0]==MCP_CLIENT
                assert (await worker.post("/1c/host/release"+Q,headers=lease,json={})).status_code==200
                assert (await worker.get(POLL,headers=lease)).status_code==409
                assert await names()==set()
        # Legacy SSE follows the same authenticated channel, still no REST or write tools.
        def legacy_factory(**kw):
            return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(
                verify=untrusted_context(cert),local_address=MCP_CLIENT),trust_env=False,**kw)
        started=await worker.post(register,json=body)
        assert started.status_code==200, started.status_code
        legacy_lease={"X-MCP-Host-Lease":started.json()["lease"]}
        session_ids=[]
        async with sse_client(origin+"/mcp"+Q, headers=auth(mt), httpx_client_factory=legacy_factory,
                              on_session_created=session_ids.append) as (recv, send):
            async with ClientSession(recv,send) as legacy:
                await legacy.initialize()
                assert {t.name for t in (await legacy.list_tools()).tools}=={"get_metadata"}
                assert len(session_ids)==1
                msg="/mcp/message"+Q+"&session_id="+session_ids[0]
                assert (await worker.post(msg,json={})).status_code==401
                assert (await anon.post(msg,json={})).status_code==401
                assert (await mcp.post("/mcp/message?channel=ordinary-other&session_id="+session_ids[0],json={})).status_code==400
        assert (await worker.post("/1c/host/release"+Q,headers=legacy_lease,json={})).status_code==200
        print(json.dumps({"result":"PASS","TLS":tls.version(),"listener":"172.30.93.2" if WORKER.startswith("172.") else LISTENER,
                          "MCP_client":MCP_CLIENT,"worker":WORKER,"network":"private Docker bridge, server and tester in distinct containers" if WORKER.startswith("172.") else "same-host distinct socket addresses",
                          "controls":"auth role separation, certificate trust, host/origin/channel validation, no REST, body limit",
                          "rpc":"Streamable HTTP + authenticated legacy SSE; list/register/metadata/release", "worker_kind":"synthetic, no 1C or database"}))

def main():
    source=Path(__file__).resolve().parents[2]
    with socket.socket() as s:
        s.bind((LISTENER,0));port=s.getsockname()[1]
    origin=f"https://{LISTENER}:{port}"
    with tempfile.TemporaryDirectory(prefix="roctdown-tls-fixture-") as work:
        d=Path(work)
        module=d/"onec_mcp_toolkit_proxy"
        shutil.copytree(source/"onec_mcp_toolkit_proxy",module,ignore=shutil.ignore_patterns("__pycache__"))
        cert=d/"cert.pem";key=d/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=ROCTDOWN-fixture",
                        "-addext","subjectAltName=IP:"+LISTENER,"-keyout",str(key),"-out",str(cert)],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        wt,mt=(secrets.token_urlsafe(32) for i in range(2))
        wtf=d/"worker";mtf=d/"mcp"
        for p, token in ((wtf,wt),(mtf,mt)):
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w") as f: f.write(token+"\n")
        env=dict(os.environ,ROCTDOWN_HTTPS_BIND=LISTENER,ROCTDOWN_HTTPS_PORT=str(port),
                 ROCTDOWN_HTTPS_CERT=str(cert),ROCTDOWN_HTTPS_KEY=str(key),
                 ROCTDOWN_REMOTE_HOST_TOKEN_FILE=str(wtf),ROCTDOWN_REMOTE_MCP_TOKEN_FILE=str(mtf),
                 ROCTDOWN_REMOTE_ORIGIN=origin,ROCTDOWN_REMOTE_CHANNEL=CHANNEL,
                 ANONYMIZATION_NER_ENABLED="false",ANONYMIZATION_DICTIONARY_ENABLED="false",RESPONSE_FORMAT="json",LOG_LEVEL="WARNING")
        with tempfile.TemporaryFile() as logs:
            p=subprocess.Popen([sys.executable,"-B","-m","onec_mcp_toolkit_proxy.remote_ordinary"],
                               cwd=d,env=env,stdout=logs,stderr=subprocess.STDOUT)
            try: asyncio.run(checks(origin,cert,wt,mt,p))
            except BaseException:
                logs.seek(0)
                print(logs.read().decode(errors="replace")[-1800:],file=sys.stderr)
                raise
            finally: stop(p)
def remote_fixture(origin, fixture_dir):
    """Network namespace tester; authorized synthetic fixture only, no user proxy."""
    global WORKER, MCP_CLIENT
    # Fixed private subnet for the bridge run, not operator inputs or a hostname lookup.
    WORKER=MCP_CLIENT="172.30.93.3"
    if origin!="https://roctdown-fixture.test:6443":
        raise RuntimeError("Only the generated Docker bridge fixture URL is supported.")
    class ContainerProbe:
        @staticmethod
        def poll(): return None
    d=Path(fixture_dir)
    wt=(d/"worker").read_text().strip();mt=(d/"mcp").read_text().strip()
    asyncio.run(checks(origin,d/"cert.pem",wt,mt,ContainerProbe()))

if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--bridge-fixture":
        remote_fixture(sys.argv[2],sys.argv[3])
    else:
        main()
