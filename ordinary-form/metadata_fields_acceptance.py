"""Read-only local TCP acceptance, driven by the tester on an isolated UPP using an
already-open ordinary EPF. No OS/1C processes started, credentials saved or record
values queried. Report deliberately does not include metadata names or MCP body.
"""
import argparse, asyncio, getpass, json, re
from urllib.parse import urlsplit, parse_qsl


def endpoint(s):
    u=urlsplit(s)
    if (u.scheme!="http" or u.hostname!="127.0.0.1" or not u.port or u.username is not None
            or u.password is not None or u.fragment or u.path!="/mcp"):
        raise ValueError("use the EXACT local 127.0.0.1 /mcp endpoint of the test copy")
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    if q and (len(q)!=1 or q[0][0]!="channel" or not re.fullmatch(r"ordinary-[A-Za-z0-9_-]{1,55}",q[0][1])):
        raise ValueError("unexpected channel")
    return "embedded" if not q else "ordinary-proxy"


def unpack(reply):
    body=reply.structuredContent
    if body is None:
        if len(reply.content)!=1: raise AssertionError("not a single tool result")
        body=json.loads(reply.content[0].text)
    if isinstance(body,dict) and set(body)=={"result"}: body=body["result"]
    if not isinstance(body,dict) or not isinstance(body.get("success"),bool):
        raise AssertionError("missing upstream success envelope")
    return body


async def verify(session, root, mask, denied):
    if len(root.split("."))!=2 or len(denied.split(".")) not in (4,6) or not mask.strip():
        raise ValueError("need a root, a matching nonempty mask, and a known forbidden full field path")
    tools={t.name for t in (await session.list_tools()).tools}
    assert "get_metadata" in tools
    async def call(**kw):
        return unpack(await session.call_tool("get_metadata",kw))
    first=await call(filter=root,attribute_mask=mask,limit=1,offset=0)
    assert first["success"] and first["count"]>=1 and first["returned"]==1 and first["next_offset"]==1
    assert first["has_more"]==(first["count"]>1) and first["truncated"]==first["has_more"]
    assert len(first["data"])==1 and set(first["data"][0])=={"ПолноеИмя","Синоним"}
    path=first["data"][0]["ПолноеИмя"]
    assert path.casefold().startswith(root.casefold()+".") and path.casefold()!=denied.casefold()
    field=await call(filter=path,types_limit=1,types_offset=0)
    assert field["success"] and field["data"]["ПолноеИмя"]==path
    t=field["data"]["types"]
    assert 0<=t["returned"]<=1 and t["next_offset"]==t["returned"] and len(t["items"])==t["returned"]
    beyond=await call(filter=root,attribute_mask=mask,limit=1,offset=first["count"])
    assert beyond["success"] and beyond["data"]==[] and not beyond["has_more"] and beyond["next_offset"]==first["count"]
    hidden=await call(filter=denied)
    missing=await call(filter=root+".Реквизит.НесуществующееПолеROCTDOWN")
    assert not hidden["success"] and not missing["success"] and hidden["error"]==missing["error"]
    print("PASS: tool listed; rights-trimmed search; typed field round-trip; terminal page; hidden indistinguishable from missing.")


async def verify_movements(session, document, allowed, denied):
    if (not document.startswith("Документ.") or any(s.count(".")!=1 for s in (document,allowed,denied))
            or any(not s.startswith("Регистр") for s in (allowed,denied)) or allowed.casefold()==denied.casefold()):
        raise ValueError("use an exact document and two different register names")
    async def call(**kw):
        return unpack(await session.call_tool("get_metadata",kw))
    doc=await call(filter=document,sections=["movements"])
    assert doc["success"] and doc["data"]["ТипОбъектаМетаданных"]=="Документ"
    moves=doc["data"]["movements"]
    assert all(set(m)=={"ПолноеИмя","Синоним"} for m in moves)
    paths={m["ПолноеИмя"].casefold() for m in moves}
    assert allowed.casefold() in paths and denied.casefold() not in paths
    regular=await call(filter=document)
    assert regular["success"] and "movements" not in regular["data"]
    allowed_card=await call(filter=allowed)
    denied_card=await call(filter=denied)
    assert allowed_card["success"] and not denied_card["success"]
    assert allowed_card["data"]["ПолноеИмя"].casefold()==allowed.casefold()
    print("PASS: movements lists readable register metadata; normal detail unchanged; restricted register omitted.")


async def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",required=True); p.add_argument("--root",required=True)
    p.add_argument("--mask",required=True); p.add_argument("--denied-field",required=True)
    p.add_argument("--movements",nargs=3,metavar=("DOCUMENT","ALLOWED_REGISTER","DENIED_REGISTER"))
    args=p.parse_args()
    mode=endpoint(args.url)
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    token=getpass.getpass("Ephemeral loopback test Bearer: ") if mode=="embedded" else ""
    if mode=="embedded" and re.fullmatch(r"[a-zA-Z0-9_-]{32,160}",token) is None:
        raise ValueError("invalid test bearer")
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,headers={"Authorization":"Bearer "+token} if token else {},timeout=40) as c:
        async with streamable_http_client(args.url,http_client=c) as (recv,send,_):
            async with ClientSession(recv,send) as s:
                await s.initialize(); await verify(s,args.root,args.mask,args.denied_field)
                if args.movements: await verify_movements(s,*args.movements)

if __name__=="__main__":
    if not __debug__: raise SystemExit("test requires assertions (no -O)")
    asyncio.run(main())
