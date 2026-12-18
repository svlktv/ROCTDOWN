"""Integration with a real ephemeral ROCTUP proxy and official MCP client.
Only the thick-client/1C engine is simulated. Never opens a real infobase.
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.client.sse import sse_client

ROOT = Path(__file__).resolve().parents[2]

class Integration(unittest.IsolatedAsyncioTestCase):
    async def proxy(self, anon, ordinary=True):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, ANONYMIZATION_ENABLED=str(anon).lower(), ANONYMIZATION_TOOLS="execute_query",
                   ANONYMIZATION_RADICAL_MODE="true", ANONYMIZATION_DICTIONARY_ENABLED="false",
                   ANONYMIZATION_NER_ENABLED="false", RESPONSE_FORMAT="json", LOG_LEVEL="warning")
        self.log = tempfile.TemporaryFile()
        self.addCleanup(self.log.close)
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", f"onec_mcp_toolkit_proxy.{'ordinary' if ordinary else 'server'}:app",
                         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"], cwd=ROOT,
                         env=env, stdout=self.log, stderr=subprocess.STDOUT)
        def stop():
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=2)
        self.addCleanup(stop)
        self.base = f"http://127.0.0.1:{port}"
        self.client = httpx.AsyncClient(base_url=self.base, timeout=5, trust_env=False)
        self.addAsyncCleanup(self.client.aclose)
        for _ in range(125):
            if proc.poll() is not None:
                self.log.seek(0)
                self.fail(self.log.read().decode(errors="replace")[-2000:])
            try:
                await self.client.get("/health")
                return
            except httpx.ConnectError:
                await asyncio.sleep(.08)
        self.fail("proxy startup timeout")

    @staticmethod
    def body(tools):
        return dict(version=1, finalization_owner="proxy", base="test", registration="ordinary-form-v1",
                    user="", instance=str(uuid4()), epoch=str(uuid4()), tools=tools, ordinary_profile="read-only-v1")
    async def register(self, tools, channel="ordinary-upp-settings"):
        return await self.client.post(f"/1c/host/register?channel={channel}", json=self.body(tools))
    async def test_policy_without_anonymization(self):
        await self.proxy(False)
        for tools in ([], ["execute_query"], ["get_metadata","execute_query"], ["get_metadata","execute_code"]):
            self.assertEqual((await self.register(tools)).status_code, 400, tools)
        self.assertEqual((await self.register(["get_metadata"], "other")).status_code, 400)
        async with streamable_http_client(self.base + "/mcp?channel=ordinary-upp-settings", http_client=self.client) as (recv, send, _):
            async with ClientSession(recv, send) as session:
                await session.initialize()
                self.assertEqual((await session.list_tools()).tools, [])
        r = await self.register(["get_metadata"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["ordinary_query_anonymization"])
        capabilities = await self.client.get("/1c/ordinary/capabilities")
        self.assertEqual(capabilities.status_code, 200)
        self.assertFalse(capabilities.json()["ordinary_query_anonymization"])
        self.assertEqual((await self.client.get("/1c/ordinary/capabilities", headers={"Host":"not-loopback.test"})).status_code, 403)
        self.assertEqual((await self.client.get("/1c/ordinary/capabilities", headers={"Origin":"http://not-loopback.test"})).status_code, 403)
        self.assertEqual((await self.client.get("/1c/poll?channel=ordinary-upp-settings")).status_code,404)
        self.assertEqual((await self.client.post("/api/execute_query?channel=ordinary-upp-settings",json={})).status_code,404)
        self.assertEqual((await self.client.post("/1c/host/register?channel=ordinary-upp-settings&channel=ordinary-other",json=self.body(["get_metadata"]))).status_code,400)
        compat = self.body(["get_metadata"]); compat.pop("ordinary_profile")
        self.assertEqual((await self.client.post("/1c/host/register?channel=ordinary-other",json=compat)).status_code,400)
        async with streamable_http_client(self.base + "/mcp?channel=ordinary-upp-settings", http_client=self.client) as (recv, send, _):
            async with ClientSession(recv, send) as session:
                await session.initialize()
                self.assertEqual({t.name for t in (await session.list_tools()).tools}, {"get_metadata"})

    async def test_legacy_sse_uses_same_read_only_channel_and_closes(self):
        await self.proxy(False)
        other = await self.register(["get_metadata"], "ordinary-other")
        self.assertEqual(other.status_code, 200, other.text)
        r = await self.register(["get_metadata"])
        self.assertEqual(r.status_code, 200, r.text)
        auth = {"X-MCP-Host-Lease":r.json()["lease"]}
        session_ids = []
        url = self.base + "/mcp?channel=ordinary-upp-settings"
        def client_factory(**kw):
            return httpx.AsyncClient(trust_env=False,**kw)
        async with sse_client(url, httpx_client_factory=client_factory, on_session_created=session_ids.append) as (recv, send):
            async with ClientSession(recv, send) as session:
                await session.initialize()
                self.assertEqual({t.name for t in (await session.list_tools()).tools}, {"get_metadata"})
                self.assertEqual(len(session_ids),1)
                query = "/mcp/message?session_id="+session_ids[0]
                self.assertEqual((await self.client.post(query+"&channel=ordinary-other",json={})).status_code,404)
                self.assertEqual((await self.client.post(query+"&channel=ordinary-upp-settings",content=b"x"*16385)).status_code,413)
                self.assertEqual((await self.client.post(query+"&channel=ordinary-upp-settings",content=b"not json")).status_code,400)
                call = asyncio.create_task(session.call_tool("get_metadata",{}))
                try:
                    for _ in range(50):
                        cmd = await self.client.get("/1c/host/poll?channel=ordinary-upp-settings&timeout=0",headers=auth)
                        if cmd.status_code == 200:
                            break
                        self.assertEqual(cmd.status_code,204)
                        await asyncio.sleep(.02)
                    else:
                        self.fail("SSE command never reached ordinary tool host")
                    self.assertEqual(cmd.json()["tool"],"get_metadata")
                    ok = await self.client.post("/1c/result?channel=ordinary-upp-settings",headers=auth,
                        json={"id":cmd.json()["id"],"success":True,"data":[{"Тип":"Документ","Количество":2}]})
                    self.assertEqual(ok.status_code,200)
                    self.assertFalse((await asyncio.wait_for(call,4)).isError)
                finally:
                    if not call.done():
                        call.cancel()
                        await asyncio.gather(call,return_exceptions=True)
        for _ in range(25):
            resp=await self.client.post(query+"&channel=ordinary-upp-settings",json={})
            if resp.status_code==404: break
            await asyncio.sleep(.02)
        self.assertEqual(resp.status_code,404)

    async def test_upstream_registration_unmodified(self):
        await self.proxy(False, ordinary=False)
        # Unmodified upstream server-host registration is not forced into the ordinary profile.
        compat = self.body(["get_metadata"]); compat.pop("ordinary_profile")
        old = await self.client.post("/1c/host/register?channel=managed-test", json=compat)
        self.assertEqual(old.status_code, 200)
        self.assertNotIn("ordinary_query_anonymization", old.json())


    async def test_mcp_metadata_query_redaction_and_fencing(self):
        await self.proxy(True)
        profile = self.body(["get_metadata","execute_query"])
        ch = "?channel=ordinary-upp-settings"
        route = "/1c/host/register" + ch
        r = await self.client.post(route,json=profile)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["ordinary_query_anonymization"])
        duplicate = await self.client.post(route,json=profile)
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertEqual(duplicate.json()["lease"],r.json()["lease"])
        second = await self.register(["get_metadata","execute_query"])
        self.assertEqual(second.status_code, 409)
        other = await self.register(["get_metadata"], "ordinary-other")
        self.assertEqual(other.status_code, 200, other.text)
        foreign = {"X-MCP-Host-Lease":other.json()["lease"]}
        auth = {"X-MCP-Host-Lease":r.json()["lease"]}
        bad = {"X-MCP-Host-Lease":"not-owner"}
        poll = "/1c/host/poll" + ch + "&timeout=0"
        self.assertEqual((await self.client.get(poll, headers=foreign)).status_code, 409)
        self.assertEqual((await self.client.get("/1c/host/poll?channel=ordinary-other&timeout=0", headers=auth)).status_code, 409)
        self.assertEqual((await self.client.get(poll, headers=bad)).status_code, 409)
        self.assertEqual((await self.client.get(poll, headers=auth)).status_code, 204)
        async with streamable_http_client(self.base + "/mcp" + ch, http_client=self.client) as (recv, send, _):
            async with ClientSession(recv, send) as session:
                await session.initialize()
                self.assertEqual({t.name for t in (await session.list_tools()).tools}, {"get_metadata","execute_query"})
                async def exchange(tool, args, data, **envelope):
                    call = asyncio.create_task(session.call_tool(tool, args))
                    try:
                        for _ in range(100):
                            p = await self.client.get(poll, headers=auth)
                            if p.status_code == 200: break
                            self.assertEqual(p.status_code, 204)
                            await asyncio.sleep(.02)
                        else: self.fail("no command for " + tool)
                        cmd = p.json(); self.assertEqual(cmd["tool"], tool); self.assertGreater(cmd["remaining_ms"],0)
                        if tool == "execute_query":
                            self.assertEqual(cmd["params"]["query"], args["query"])
                        if tool=="get_metadata":
                            for k, v in args.items():
                                self.assertEqual(cmd["params"][k],v)
                        payload = dict(id=cmd["id"], success=True, data=data, **envelope)
                        self.assertEqual((await self.client.post("/1c/result"+ch, json=payload)).status_code, 409)
                        self.assertEqual((await self.client.post("/1c/result"+ch, headers=bad, json=payload)).status_code, 409)
                        self.assertEqual((await self.client.post("/1c/result?channel=ordinary-other", headers=foreign, json=payload)).status_code, 409)
                        ok = await self.client.post("/1c/result"+ch, headers=auth, json=payload)
                        self.assertEqual(ok.status_code, 200, ok.text)
                        reply = await asyncio.wait_for(call, 6)
                        self.assertFalse(reply.isError, reply)
                        resp = reply.structuredContent
                        if resp is None: resp = json.loads(reply.content[0].text)
                        if isinstance(resp,dict) and set(resp) == {"result"}: resp = resp["result"]
                        self.assertTrue(resp.get("success"), resp)
                        return resp
                    finally:
                        if not call.done():
                            call.cancel()
                            await asyncio.gather(call, return_exceptions=True)
                m = await exchange("get_metadata", {}, [{"Тип":"Документ","Количество":2}])
                self.assertIn("Документ", json.dumps(m,ensure_ascii=False))
                # Real MCP session/queue/finalization, synthetic host reply (not a 1C/UPP run).
                field_path="Документ.Тест.ТабличнаяЧасть.Товары.Реквизит.Количество"
                fields=await exchange("get_metadata", {"attribute_mask":"кол","filter":"Документ.Тест","offset":0,"limit":1},
                    [{"ПолноеИмя":field_path,"Синоним":"Количество"}], offset=0,limit=1,count=1,returned=1,truncated=False,has_more=False,next_offset=1)
                self.assertEqual(fields["next_offset"],1)
                self.assertEqual(fields["data"][0]["ПолноеИмя"],field_path)
                card=await exchange("get_metadata", {"filter":field_path,"types_limit":1,"types_offset":0},
                    {"ПолноеИмя":field_path,"Имя":"Количество","Тип":"Число","types":{"count":1,"items":["Число"],"limit":1,"offset":0,"returned":1,"has_more":False,"truncated":False,"next_offset":1}})
                self.assertEqual(card["data"]["types"]["items"],["Число"])
                register="РегистрНакопления.ТестовыйОстаток"
                doc=await exchange("get_metadata", {"filter":"Документ.Тест","sections":["movements"]},
                    {"ПолноеИмя":"Документ.Тест","ТипОбъектаМетаданных":"Документ",
                     "movements":[{"ПолноеИмя":register,"Синоним":"Тестовый остаток"}]})
                self.assertEqual(doc["data"]["movements"][0]["ПолноеИмя"],register)
                follow=await exchange("get_metadata", {"filter":register}, {"ПолноеИмя":register})
                self.assertEqual(follow["data"]["ПолноеИмя"],register)
                q = await exchange("execute_query", {"query":"ВЫБРАТЬ 1 КАК Число"},
                                   [{"Число":1, "Телефон":"+7 999 123-45-67"}])
                self.assertIn("1",json.dumps(q))
                self.assertNotIn("999 123-45-67",json.dumps(q))
        self.assertEqual((await self.client.post("/1c/host/release"+ch, headers=auth, json={})).status_code,200)
        self.assertEqual((await self.client.get(poll,headers=auth)).status_code,409)

if __name__ == "__main__": unittest.main()
