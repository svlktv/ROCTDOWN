"""Observe the installed ROCTDOWN TLS gateway + a separately opened ordinary 1C test session."""
import argparse
import asyncio
from getpass import getpass
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from smoke_platform import data, prompt


async def run(origin, channel, output, ca):
    endpoint = origin + "/mcp?channel=" + channel
    done = []
    step = "mcp_bearer_required"
    evidence = dict(transport="external-https", agent="user-run", passed=done, failed=None)
    try:
        verify = ssl.create_default_context(cafile=str(ca) if ca else None)
        async with httpx.AsyncClient(base_url=origin, trust_env=False, verify=verify, timeout=15) as guest:
            assert (await guest.get("/mcp?channel="+channel)).status_code == 401
        done.append(step)
        step = "correct_client_key"
        client_key = await asyncio.to_thread(getpass, "Введите отдельный Bearer для клиента MCP (не токен 1С): ")
        assert re.fullmatch(r"[a-zA-Z0-9._~+/-]{32,160}",client_key)
        headers = {"Authorization":"Bearer "+client_key}
        async with httpx.AsyncClient(base_url=origin,trust_env=False,verify=verify,headers=headers,timeout=30) as http:
            assert (await http.get("/1c/ordinary/capabilities?channel="+channel)).status_code == 401
            async with streamable_http_client(endpoint,http_client=http) as (recv,send,_):
                async with ClientSession(recv,send) as sess:
                    await sess.initialize()
                    async def names():
                        return {t.name for t in (await sess.list_tools()).tools}
                    assert await names()==set(), "Disconnect any old test host before this check"
                    done.append(step)
                    step = "remote_thick_client_metadata"
                    await prompt("На отдельном рабочем ПК откройте только тестовую УПП 1.3 в обычном толстом клиенте Win64. "
                                 "Выберите «Python-прокси» и «Удалённый HTTPS». Укажите внешний HTTPS-адрес, "
                                 "тот же канал и отдельный токен 1С. Проверьте прокси и подключитесь в режиме метаданных. "
                                 "Проверьте, что копируемый MCP URL не содержит токена.")
                    assert await names()=={"get_metadata"}
                    result=data(await asyncio.wait_for(sess.call_tool("get_metadata",{}),25))
                    assert isinstance(result,list) and any(x.get("Тип")=="Документ" for x in result)
                    done.append(step)
                    step = "remote_query_consent"
                    await prompt("В форме отключитесь, переключитесь на запросы, снова введите отдельный токен 1С "
                                 "и подключитесь, подтвердив чтение только синтетического теста. "
                                 "Если на сервере это не разрешено, тест остановите, не отключая анонимизацию.")
                    assert await names()=={"get_metadata","execute_query"}
                    result=data(await asyncio.wait_for(sess.call_tool("execute_query",{"query":"ВЫБРАТЬ 1 КАК Проверка"}),25))
                    assert result==[{"Проверка":1}]
                    done.append(step)
                    step = "remote_close_releases_lease"
                    await prompt("Закройте обычную форму крестиком, оставив 1С запущенной.")
                    assert await names()==set()
                    done.append(step)
    except (Exception, KeyboardInterrupt) as exc:
        evidence["failed"]=step
        evidence["error_type"]=type(exc).__name__
    finally:
        output.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"{'FAIL' if evidence['failed'] else 'PASS'}: {output.name} (нет токена/адресов базы/результатов)")
    if evidence["failed"]: raise SystemExit(1)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--origin",required=True)
    p.add_argument("--channel",required=True)
    p.add_argument("--report",required=True,type=Path)
    p.add_argument("--ca",type=Path,help="trusted CA certificate for a dedicated private test; never disables verification")
    a=p.parse_args()
    o=urlsplit(a.origin)
    if (o.scheme!="https" or not o.hostname or o.username or o.password or o.path or o.fragment or o.query
            or o.port==443 or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?",o.netloc)):
        p.error("Use a canonical HTTPS origin only, e.g. https://mcp.example.org:6443 (omit :443)")
    if not re.fullmatch(r"ordinary-[A-Za-z0-9_-]{1,55}",a.channel) or a.report.exists():
        p.error("use an ordinary-* channel and a new report")
    asyncio.run(run(a.origin,a.channel,a.report,a.ca))
