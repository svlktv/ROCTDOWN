"""One interactive Windows procedure for both real transports on an isolated UPP 1.3."""
from argparse import ArgumentParser
import asyncio
from getpass import getpass
import json
from pathlib import Path
import platform
import re
import socket
import subprocess
import sys
import tempfile
from uuid import uuid4

import httpx
from mcp import ClientSession, McpError
from mcp.client.streamable_http import streamable_http_client

from smoke_platform import data, prompt, verify_upp, stop, ROOT


def port_free():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


async def ahealth(client):
    """Health endpoint must be unreachable after stop; an HTTP 4xx is still alive."""
    for _ in range(25):
        try:
            await client.get("/health")
        except httpx.ConnectError:
            return True
        except httpx.TimeoutException:
            pass
        await asyncio.sleep(.2)
    return False


async def native(epf, report):
    proof = json.loads(report.read_text(encoding="utf-8"))
    port = port_free()
    base = f"http://127.0.0.1:{port}"
    endpoint = base + "/mcp"
    step = "native_start_no_python"
    try:
        # The proxy smoke already stopped its child. No Python proxy is started here.
        token = await asyncio.to_thread(getpass, "Введите отдельный случайный тестовый Bearer (32–160 ASCII-символов). Не используйте пароль: ")
        if re.fullmatch(r"[a-zA-Z0-9_-]{32,160}",token) is None:
            raise ValueError("Invalid ephemeral token")
        await prompt(f"Убедитесь: толстый клиент 1С именно x64, база тестовая. Откройте {epf.name} снова. "
                     f"Переключите с «Python-прокси» на «Встроенный сервер», укажите порт {port}; "
                     "запустите сервер и введите тот же тестовый Bearer. В адресе MCP нет канала и токена.")
        async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=16) as unauth:
            health = await unauth.get("/health")
            assert health.is_success and health.json().get("mode") == "ordinary-native"
            proof["passed"].append(step)
            step = "native_bearer_required"
            assert (await unauth.get("/mcp")).status_code == 401
            assert (await unauth.get("/mcp", headers={"Authorization":"Bearer wrong-test-value"})).status_code == 401
            proof["passed"].append(step)
            step = "native_e2e_metadata"
            async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=16, headers={"Authorization":"Bearer "+token}) as native_client:
                async with streamable_http_client(endpoint, http_client=native_client) as (recv, send, _):
                    async with ClientSession(recv, send) as sess:
                        await sess.initialize()
                        assert {t.name for t in (await sess.list_tools()).tools} == {"get_metadata"}
                        rows = data(await sess.call_tool("get_metadata", {}))
                        assert isinstance(rows,list) and any(x.get("Тип") == "Документ" for x in rows)
                        proof["passed"].append(step)
                        step = "native_query_disabled"
                        try:
                            reply = await sess.call_tool("execute_query", {"query":"ВЫБРАТЬ 1 КАК Проверка"})
                        except McpError:
                            pass
                        else:
                            assert reply.isError
                        proof["passed"].append(step)
            step = "native_explicit_stop"
            await prompt("Нажмите «Остановить сервер».")
            assert await ahealth(unauth)
            proof["passed"].append(step)
            step = "native_restart"
            await prompt("Запустите сервер снова на том же порту. Повторно введите свой тестовый Bearer.")
            assert (await unauth.get("/health")).json().get("mode") == "ordinary-native"
            proof["passed"].append(step)
            step = "native_close_releases_listener"
            await prompt("Закройте форму крестиком, не нажимая «Остановить сервер».")
            assert await ahealth(unauth)
            proof["passed"].append(step)
        step = "user_selected_proxy_fallback"
        # Start a new service only after the native listener is proven closed.
        port = port_free()
        channel = "ordinary-fallback-" + uuid4().hex[:8]
        import os
        env = dict(os.environ, ANONYMIZATION_ENABLED="true", ANONYMIZATION_TOOLS="execute_query",
                   ANONYMIZATION_DICTIONARY_ENABLED="false", ANONYMIZATION_NER_ENABLED="false",
                   ANONYMIZATION_RADICAL_MODE="true", LOG_LEVEL="warning", RESPONSE_FORMAT="json", PORT=str(port))
        with tempfile.TemporaryFile() as logs:
            child = subprocess.Popen([sys.executable,"-m","onec_mcp_toolkit_proxy.ordinary"],
                                     env=env,cwd=ROOT,stdout=logs,stderr=subprocess.STDOUT)
            try:
                fallback = f"http://127.0.0.1:{port}"
                await prompt(f"Снова откройте ту же EPF, оставьте «Python-прокси», введите порт {port} и канал {channel}, "
                             "нажмите «Подключить». Режим после открытия должен быть «Только метаданные».")
                async with httpx.AsyncClient(base_url=fallback,trust_env=False,timeout=16) as hc:
                    async with streamable_http_client(fallback+"/mcp?channel="+channel,http_client=hc) as (recv,send,_):
                        async with ClientSession(recv,send) as sess:
                            await sess.initialize()
                            assert {t.name for t in (await sess.list_tools()).tools} == {"get_metadata"}
                            data(await sess.call_tool("get_metadata", {}))
                            await prompt("Отключите обработку и закройте её.")
                            assert (await sess.list_tools()).tools == []
                proof["passed"].append(step)
            finally:
                stop(child)
    except (Exception, KeyboardInterrupt) as exc:
        proof["failed"] = step
        proof["error_type"] = type(exc).__name__
    finally:
        report.write_text(json.dumps(proof,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"{'FAIL' if proof['failed'] else 'PASS'}: {report.name} (нет токена/адресов базы/результатов)")
    if proof["failed"]: raise SystemExit(1)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--epf",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    a=p.parse_args()
    if not a.epf.is_file() or a.report.exists(): p.error("EPF must exist; report must be a new file")
    if platform.system()!="Windows" or platform.machine().lower() not in ("amd64","x86_64"):
        p.error("This test package embeds the Windows x64 transport (requires the x64 1C client too)")
    asyncio.run(verify_upp(a.epf.resolve(),a.report.resolve()))
    asyncio.run(native(a.epf.resolve(),a.report.resolve()))
