"""Desktop smoke on an installed, licensed or training 1C platform; no live data."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
def stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def data(reply):
    value = reply.structuredContent
    if value is None:
        value = json.loads(reply.content[0].text)
    if set(value) == {"result"}:
        value = value["result"]
    assert not reply.isError and value.get("success"), str(value)[:500]
    return value["data"]


async def prompt(line):
    await asyncio.to_thread(input, line + "\nДо выполнения не жмите Enter. После выполнения: ")


async def run(one, epf, report):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    channel = "ordinary-smoke-" + uuid4().hex[:8]
    env = dict(os.environ, ANONYMIZATION_ENABLED="true", ANONYMIZATION_TOOLS="execute_query",
               ANONYMIZATION_DICTIONARY_ENABLED="false", ANONYMIZATION_NER_ENABLED="false",
               ANONYMIZATION_RADICAL_MODE="true", LOG_LEVEL="warning", RESPONSE_FORMAT="json", PORT=str(port))
    common = ["/DisableStartupMessages", "/DisableStartupDialogs", "/L", "ru"]
    proof = dict(epf_sha256=hashlib.sha256(epf.read_bytes()).hexdigest(), platform_path=str(one),
                 base="temporary-file-empty", observed=[])
    with tempfile.TemporaryDirectory(prefix="roctdown-smoke-") as directory:
        work = Path(directory)
        ib = work / "fresh"
        # CREATEINFOBASE receives a new random temporary directory, never a user connection string.
        created = subprocess.run([str(one), "CREATEINFOBASE", f'File="{ib}";', *common, "/Out", str(work/"create.log")],
                                 timeout=90, check=False)
        if created.returncode != 0 or not (ib / "1Cv8.1CD").is_file():
            raise SystemExit("1C did not create an empty file infobase; check the specified installed executable.")
        options = [str(one), "ENTERPRISE", "/F", str(ib), "/RunModeOrdinaryApplication", "/Execute", str(epf), *common]
        with (work / "proxy.log").open("w+") as log:
            proxy = subprocess.Popen([sys.executable, "-m", "onec_mcp_toolkit_proxy.ordinary"],
                                     env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            used = []
            try:
                base = f"http://127.0.0.1:{port}"
                async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=30) as http:
                    for _ in range(100):
                        try:
                            c = await http.get("/1c/ordinary/capabilities")
                            if c.is_success: break
                        except httpx.ConnectError:
                            pass
                        if proxy.poll() is not None: raise RuntimeError("Proxy exited before readiness")
                        await asyncio.sleep(.1)
                    else: raise RuntimeError("Proxy did not become ready")
                    endpoint = base + "/mcp?channel=" + channel
                    async with streamable_http_client(endpoint, http_client=http) as (recv, send, _):
                        async with ClientSession(recv, send) as sess:
                            await sess.initialize()
                            async def names():
                                return {t.name for t in (await sess.list_tools()).tools}
                            assert await names() == set(), "The unconnected proxy exposed tools"
                            client = subprocess.Popen([*options, "/Out", str(work/"first.log")])
                            used.append(client)
                            await prompt(f"Убедитесь, что открылась обычная форма. Порт {port}, канал {channel}. "
                                         "Нажмите «Проверить прокси» (ожидается доступен), затем «Сохранить», но не подключайтесь. "
                                         "Проверьте оба адреса. Нажмите «Копировать MCP» и вставьте в пустое локальное текстовое окно: "
                                         f"должно получиться ровно {endpoint}.")
                            assert await names() == set(), "Checking settings unexpectedly made a lease"
                            await prompt("Нажмите «Подключить», оставив режим «Только метаданные».")
                            assert await names() == {"get_metadata"}, "Metadata-only tool list mismatch"
                            m = data(await sess.call_tool("get_metadata", {}))
                            assert isinstance(m, list) and any(x.get("Тип") == "Документ" for x in m)
                            proof["observed"].append("metadata via real form, empty temporary file base")
                            await prompt("Закройте окно EPF крестиком, оставив клиент 1С, если он ещё открыт.")
                            assert await names() == set(), "Closing the ordinary form did not release its lease"
                            proof["observed"].append("lease released by closing the ordinary form")
                            stop(client)
                            restored = subprocess.Popen([*options, "/Out", str(work/"second.log")])
                            used.append(restored)
                            await prompt(f"Убедитесь, что после повторного запуска сами восстановились порт {port} и канал {channel}, "
                                         "но не согласие на запросы. Не изменяя их, переключите режим и подключитесь. Выберите «Да».")
                            assert await names() == {"get_metadata","execute_query"}, "saved connection or opt-in did not take effect"
                            q = data(await sess.call_tool("execute_query", {"query":"ВЫБРАТЬ 1 КАК Проверка"}))
                            assert q == [{"Проверка":1}], f"Unexpected constant result: {q!r}"
                            proof["observed"].append("saved port/channel used after restart; confirmed read query via real form")
                            await prompt("Отключитесь кнопкой «Отключить».")
                            assert await names() == set(), "UI disconnect did not release lease"
                            proof["observed"].append("lease released by button")
            finally:
                for child in used: stop(child)
                stop(proxy)
    report.write_text(json.dumps(proof, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"PASS: {report}; synthetic file mode only, not UPP or RLS.")


async def verify_upp(epf, report):
    """Observe the manually opened isolated UPP copy, without operating on it."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    channel = "ordinary-upp-" + uuid4().hex[:8]
    env = dict(os.environ, ANONYMIZATION_ENABLED="true", ANONYMIZATION_TOOLS="execute_query",
               ANONYMIZATION_DICTIONARY_ENABLED="false", ANONYMIZATION_NER_ENABLED="false",
               ANONYMIZATION_RADICAL_MODE="true", LOG_LEVEL="warning", RESPONSE_FORMAT="json", PORT=str(port))
    proof = dict(epf_sha256=hashlib.sha256(epf.read_bytes()).hexdigest(),
                 base="isolated-test-UPP-1.3-operator-selected", passed=[], failed=None)
    step = "proxy_start"
    with tempfile.TemporaryFile() as output:
        proxy = subprocess.Popen([sys.executable, "-m", "onec_mcp_toolkit_proxy.ordinary"],
                                 env=env, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)
        try:
            base = f"http://127.0.0.1:{port}"
            endpoint = base + "/mcp?channel=" + channel
            async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=30) as http:
                for _ in range(100):
                    try:
                        caps = await http.get("/1c/ordinary/capabilities")
                        if caps.is_success: break
                    except httpx.ConnectError:
                        pass
                    if proxy.poll() is not None: raise RuntimeError("Proxy exited")
                    await asyncio.sleep(.1)
                else: raise RuntimeError("Proxy not ready")
                assert caps.json().get("ordinary_query_anonymization") is True
                proof["passed"].append(step)
                async with streamable_http_client(endpoint, http_client=http) as (recv, send, _):
                    async with ClientSession(recv, send) as sess:
                        await sess.initialize()
                        async def names():
                            return {t.name for t in (await sess.list_tools()).tools}
                        step = "check_no_connection"
                        assert await names() == set()
                        await prompt(f"Откройте {epf.name} через «Файл → Открыть» ТОЛЬКО в отдельной тестовой УПП 1.3 "
                                     f"в обычном толстом клиенте. Порт {port}; канал {channel}. "
                                     "«Сохранить», «Проверить прокси». Проверьте копирование MCP-адреса, но пока не подключайтесь. "
                                     f"В буфере должен быть {endpoint}.")
                        assert await names() == set()
                        proof["passed"].append(step)
                        proof["passed"].append("display_and_clipboard_operator_confirmed")
                        step = "metadata_only"
                        await prompt("Нажмите «Подключить», не меняя режим «Только метаданные».")
                        assert await names() == {"get_metadata"}
                        rows = data(await sess.call_tool("get_metadata", {}))
                        assert isinstance(rows,list) and any(x.get("Тип") == "Документ" for x in rows)
                        proof["passed"].append(step)
                        step = "prospective_consent_cancel"
                        await prompt("Отключитесь; смените режим на запросы, нажмите «Подключить» и выберите «Нет».")
                        assert await names() == set()
                        proof["passed"].append(step)
                        step = "read_query"
                        await prompt("Нажмите «Подключить» повторно, подтвердите «Да».")
                        assert await names() == {"get_metadata","execute_query"}
                        assert data(await sess.call_tool("execute_query", {"query":"ВЫБРАТЬ 1 КАК Проверка"})) == [{"Проверка":1}]
                        proof["passed"].append(step)
                        step = "explicit_disconnect"
                        await prompt("Нажмите «Отключить».")
                        assert await names() == set()
                        proof["passed"].append(step)
                        step = "reopen_persistence_and_close_release"
                        await prompt("Закройте и повторно откройте обработку. Сверьте сохранённые порт и канал; режим снова только метаданные. "
                                     "Не изменяя сохранённых полей, нажмите «Подключить».")
                        assert await names() == {"get_metadata"}
                        await prompt("Закройте форму крестиком, не нажимая «Отключить».")
                        assert await names() == set()
                        proof["passed"].append(step)
        except (Exception, KeyboardInterrupt) as exc:
            proof["failed"] = step  # do not leak raw tool output, local paths or database paths
            proof["error_type"] = type(exc).__name__
        finally:
            stop(proxy)
            report.write_text(json.dumps(proof, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"{'FAIL' if proof['failed'] else 'PASS'}: {report.name} (без данных базы и учётных реквизитов)")
    if proof["failed"]: raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--platform", type=Path, help="existing full path to 1cv8 or 1cv8t")
    mode.add_argument("--upp-test-copy", action="store_true", help="operator manually opens an isolated UPP copy")
    p.add_argument("--epf", type=Path, default=ROOT/"build/MCP_Toolkit_Ordinary.epf")
    p.add_argument("--report", type=Path, required=True, help="new report file, refuses overwrites")
    a = p.parse_args()
    if a.platform and not a.platform.is_file(): p.error("specified 1C executable is not installed")
    if not a.epf.is_file(): p.error("EPF is missing")
    if a.report.exists(): p.error("report must be a new file")
    if a.upp_test_copy:
        asyncio.run(verify_upp(a.epf.resolve(), a.report.resolve()))
    else:
        asyncio.run(run(a.platform.resolve(), a.epf.resolve(), a.report.resolve()))
