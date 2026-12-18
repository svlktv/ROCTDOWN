"""Private ordinary Win64 EPF with a single embedded metadata-only MCP server."""

from argparse import ArgumentParser
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import re
import struct
import tempfile
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from v8unpack.v8unpack import build, extract

from build import ROUTINES
from build_embedded_candidate import attach_template, replace_once
from build_native_probe import get, save, component_sha, _DLL_HASH, _TEMPLATE, _TEMPLATE_TYPE
from source.field import add_field_label, add_string_field
from source.layout import local, wire, write_source
from upstream_parity import CALL, getcore, graph, mask, reach, verify, wire as wire_methods

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
PROTOTYPE = HERE/"prototypes/standalone"
NAME = "MCPToolkitOrdinaryStandalone"
MODE = "ROCTDOWN_Standalone_Ordinary_QA.epf"
QUICK_MODE = "ROCTDOWN_Ordinary_QuickStart_QA.epf"
OPTIONS = dict(processes=1, options={"auto_include":False})
LOCAL_FIELDS = (
    ("ПортСервера","Порт","Port",14),
    ("СостояниеСервера","Состояние","Status",62),
    ("ТокенСервера","Сеансовый Bearer-токен","Session bearer token",110),
    ("АдресДляMCP","Адрес для MCP-клиента","MCP client endpoint",158),
)
TLS_FIELDS = (
    ("АдресПривязки","Локальный IPv4 сетевого интерфейса","Local interface IPv4",206),
    ("ИмяСервера","DNS-имя из TLS-сертификата","DNS name in TLS certificate",254),
    ("ЦепочкаPEM","Файл цепочки TLS-сертификатов (PEM)","TLS certificate chain (PEM)",302),
    ("КлючPEM","Файл закрытого TLS-ключа (PEM)","TLS private key (PEM)",350),
)


def relabel(raw, title):
    raw[2][1][2] = wire(local(title))


QUICK_FIELDS = (
    ("СостояниеСервера","Состояние","Status",14),
    ("АдресДляMCP","Адрес для MCP-клиента","MCP client endpoint",62),
    ("АдресПривязки","Сетевой интерфейс","Network interface",114),
    ("ПортСервера","Порт","Port",114),
    ("СостояниеЗаписиMCP","Разрешить запись","Allow writes",164),
    ("ИмяСервера","DNS-имя из TLS-сертификата","DNS name in TLS certificate",423),
    ("ЦепочкаPEM","Файл цепочки TLS-сертификатов (PEM)","TLS certificate chain (PEM)",476),
    ("КлючPEM","Файл закрытого TLS-ключа (PEM)","TLS private key (PEM)",529),
)


def generate_layout(root, tls, forms=False, quick=False):
    folder=root/"Form/ОсновнаяФорма"
    elements=get(folder/"Form.elem.json")
    form=get(folder/"Form.json")
    page=elements["tree"][0]["page"]
    button=deepcopy(elements["data"][f"{page}/Подключение"])
    elements["tree"]=[]
    elements["props"]=elements["props"][:1]
    elements["data"]={k:elements["data"][k] for k in (page,"-pages-")}

    def add_button(i, name, title, action, rect):
        record=deepcopy(button)
        raw=record["raw"]
        record["id"]=raw[1]=str(i)
        relabel(raw,title)
        raw[2][2][1][2][1]=f'"{action}"'
        raw[3][1:5]=[str(x) for x in rect]
        raw[4][1]=f'"{name}"'
        elements["tree"].append({"name":name,"type":"Button","page":page})
        elements["data"][f"{page}/{name}"]=record

    y=406 if tls else 213
    add_button(2,"Подключение","Запустить","УправлениеАвтономнымMCP",(24,y,194,y+33))
    add_button(3,"Копирование","Копировать","КопироватьАвтономныйMCP",(405,180,526,204))
    if tls:
        add_button(4,"Сохранение","Сохранить","СохранитьАвтономныеНастройкиMCP",(201,y,323,y+33))
    if forms:
        add_button(5,"ЛокальныеПравила","Локальные правила (черновик)","ОткрытьЛокальныеПравилаMCP",(330,y,526,y+33))
    if quick:
        elements["tree"].clear()
        # Retain form and page internals; substitute only the main panel layout.
        elements["data"]={k:elements["data"][k] for k in (page,"-pages-")}
        y=578
        add_button(2,"Подключение","Запустить","УправлениеАвтономнымMCP",(24,218,137,250))
        add_button(3,"Копирование","Копировать","КопироватьАвтономныйMCP",(405,84,526,108))
        add_button(4,"Сохранение","Сохранить HTTPS","СохранитьАвтономныеНастройкиMCP",(24,y,175,y+30))
        add_button(6,"СетевойРежим","Удалённый HTTPS","СменитьРежимАвтономногоMCP",(348,218,526,250))
        add_button(7,"КопированиеКонфигурации","Скопировать конфиг","КопироватьКонфигАвтономногоMCP",(145,218,340,250))
        add_button(8,"ОчиститьЖурнал","Очистить журнал","ОчиститьЖурналСеансаMCP",(385,388,526,414))
        if forms:
            add_button(5,"ЛокальныеПравила","Локальные правила (черновик)","ОткрытьЛокальныеПравилаMCP",(331,y,526,y+32))
    fields=QUICK_FIELDS if quick else LOCAL_FIELDS+(TLS_FIELDS if tls else ())
    bindings=[str(len(fields))]
    for i,(name,ru,en,top) in enumerate(fields):
        field,prop,label=str(10+i),str(2+i),str(30+i)
        add_string_field(elements,page,field,prop,name,top+22)
        add_field_label(elements,page,name,label,ru,en,top)
        for suffix in ("Label","Field"):
            elements["data"][f"{page}/{name}{suffix}"]["raw"][3][3]="390" if name=="АдресДляMCP" else "526"
        if quick and name in {"ПортСервера","АдресПривязки"}:
            left,right=(405,526) if name=="ПортСервера" else (24,390)
            for suffix in ("Label","Field"):
                pos=elements["data"][f"{page}/{name}{suffix}"]["raw"][3]
                pos[1],pos[3]=str(left),str(right)
        elif name=="ПортСервера":
            elements["data"][f"{page}/{name}Field"]["raw"][3][3]="180"
        bindings.append([field,["1",[prop]]])
    geom=form["form"][0][0]
    geom[1][1][0]=wire(local("ROCTDOWN · встроенный MCP"))
    geom[1][4]=geom[1][12]=str(y+53)
    geom[2][1]=str(len(fields)+2)
    geom[2][3]=bindings
    if quick:
        import sys
        sys.path.insert(0,str(HERE/"prototypes/anonymization-editor"))
        from static_grid import add_grid
        from build_ordinary_editor import grid_prop
        grid_prop(elements,"ЖурналСеансаMCP",len(fields)+2)
        add_grid(elements,form,"ТаблицаЖурналаMCP","ЖурналСеансаMCP",(24,266,526,381))
        elements=wire(elements)
    save(folder/"Form.json",form); save(folder/"Form.elem.json",elements)
    return folder, fields


def tls_module(bsl):
    bsl=replace_once(bsl,'        АдресДляMCP = "http://127.0.0.1:" + Формат(Порт, "ЧГ=0") + "/mcp";','''        Адрес = ПроверитьСетевойАдресАвтономногоMCP(Порт);
        АдресДляMCP = "https://" + Адрес.Authority + "/mcp";''')
    bsl=replace_once(bsl,'    ЭлементыФормы.ПортСервераField.Доступность = Не Активен;', '''    ЭлементыФормы.ПортСервераField.Доступность = Не Активен;
    ЭлементыФормы.АдресПривязкиField.Доступность = Не Активен;
    ЭлементыФормы.ИмяСервераField.Доступность = Не Активен;
    ЭлементыФормы.ЦепочкаPEMField.Доступность = Не Активен;
    ЭлементыФормы.КлючPEMField.Доступность = Не Активен;
    ЭлементыФормы.Сохранение.Доступность = Не Активен;''')
    bsl=replace_once(bsl,'        ПроверитьСеансовыйТокенMCP(Секрет);','''        ПроверитьСеансовыйТокенMCP(Секрет);
        Параметры = ПроверитьСетевойАдресАвтономногоMCP(Порт);
        Сертификат = СокрЛП(ЦепочкаPEM);
        Ключ = СокрЛП(КлючPEM);
        ПроверитьФайлPEMОбычнойMCP(Сертификат);
        ПроверитьФайлPEMОбычнойMCP(Ключ);
        Если НРег(Сертификат) = НРег(Ключ) Тогда ВызватьИсключение "Цепочка и закрытый ключ должны быть отдельными файлами."; КонецЕсли;''')
    bsl=replace_once(bsl,'''        ЗапуститьВстроенныйMCP(Порт, Секрет);
        АктивныйАдресMCP = "http://" + ВстроенныйХостMCP + "/mcp";''','''        ЗапуститьHTTPSАвтономныйMCP(Порт, Секрет, Параметры, Сертификат, Ключ);
        АктивныйАдресMCP = "https://" + ВстроенныйХостMCP + "/mcp";''')
    bsl=replace_once(bsl,'    ПортСервера = "6003";','''    ПортСервера = "6443";
    АдресПривязки = "";
    ИмяСервера = "";
    ЦепочкаPEM = "";
    КлючPEM = "";
    ЗагрузитьАвтономныеНастройкиMCP();
    ЭлементыФормы.АдресПривязкиField.УстановитьДействие("ПриИзменении", Новый Действие("ИзменилисьПоляАвтономногоMCP"));
    ЭлементыФормы.ИмяСервераField.УстановитьДействие("ПриИзменении", Новый Действие("ИзменилисьПоляАвтономногоMCP"));''')
    bsl=replace_once(bsl,'Проверьте порт и доступность NativeAPI.',
         'Проверьте порт, привязку, имя, PEM-файлы и доступность TLS NativeAPI.')
    return bsl+"\n\n"+(PROTOTYPE/"StandaloneTLS.bsl").read_text(encoding="utf-8")


def compose(tls, forms=False, quick=False):
    bsl=(PROTOTYPE/"Standalone.bsl").read_text(encoding="utf-8")
    if quick:
        if not tls:
            raise ValueError("QuickStart must carry the verified TLS-enabled DLL and preserve remote HTTPS")
        from upstream_parity import parse
        checks=parse(bsl.encode())
        notes=(PROTOTYPE/"QuickStart.bsl").read_text(encoding="utf-8")
        bsl=notes+"\n\n"+"\n\n".join(checks[key].src for key in
            ("проверитьпортавтономногоmcp","проверитьсеансовыйтокенmcp"))
        bsl+="\n\n"+(PROTOTYPE/"StandaloneTLS.bsl").read_text(encoding="utf-8")
    elif tls:
        bsl=tls_module(bsl)
    if forms:
        anchor="    Активен = ВстроенныйКонтекстMCP <> Неопределено Или НеПодтвержденаОстановкаMCP;"
        if quick:
            extra="\n    ЭлементыФормы.ЛокальныеПравила.Видимость = НастройкаHTTPSMCP;"
        else:
            extra=""
        bsl=replace_once(bsl,anchor,anchor+extra+"\n    ЭлементыФормы.ЛокальныеПравила.Доступность = Не Активен;")
        bsl+="\n\n"+(PROTOTYPE/"OpenLocalEditor.bsl").read_text(encoding="utf-8")
    backend=(HERE/"prototypes/embedded/EmbeddedBackend.bsl").read_text(encoding="utf-8")
    backend=backend.replace("MCPToolkitOrdinaryEmbedded",NAME).replace("ROCTDOWNNative","ROCTDOWNNativeStandalone")
    backend=replace_once(backend,"            ИзменитьСостояниеФормы(Ложь);","            ОбновитьСостояниеАвтономногоMCP();")
    backend=replace_once(backend,"        Результат = ПодготовитьРезультатInitialize(Разбор.ТелоJSON);",'''        Результат = ПодготовитьРезультатInitialize(Разбор.ТелоJSON);
        Результат.serverInfo.name = "ROCTDOWN";
        Результат.serverInfo.version = "0.2.0";''')
    backend=replace_once(backend,'''    Если ВстроенныйКонтекстMCP = Неопределено Тогда Возврат; КонецЕсли;
    Для Номер = 1 По 4 Цикл''','''    Если ВстроенныйКонтекстMCP = Неопределено Тогда Возврат; КонецЕсли;
    Попытка
        Если Не ВстроенныйТранспортMCP.IsRunning Тогда
            ВызватьИсключение "Слушатель остановился.";
        КонецЕсли;
    Исключение
        ОстановитьВстроенныйMCP();
        ОбновитьСостояниеАвтономногоMCP();
        Сообщить("ROCTDOWN: встроенный сервер перестал отвечать. Проверьте состояние и запустите его снова.");
        Возврат;
    КонецПопытки;
    Для Номер = 1 По 4 Цикл''')
    start=backend.index("Процедура ОстановитьВстроенныйMCP()")
    end=backend.index("Процедура ОпросВстроенногоMCP()",start)
    backend=backend[:start]+'''Процедура ОстановитьВстроенныйMCP()
    ВстроенныйКонтекстMCP = Неопределено;
    ВстроенныйТокенMCP = "";
    ОбработкаHTTPSMCP = Ложь;
    НеПодтвержденаОстановкаMCP = Ложь;
    Попытка ОтключитьОбработчикОжидания("ОпросВстроенногоMCP"); Исключение КонецПопытки;
    Если ВстроенныйТранспортMCP <> Неопределено Тогда
        Попытка
            Если ВстроенныйТранспортMCP.IsRunning Тогда
                Остановлен = ВстроенныйТранспортMCP.Stop();
                Если Не Остановлен Или ВстроенныйТранспортMCP.IsRunning Тогда
                    ВызватьИсключение "Остановка не подтверждена.";
                КонецЕсли;
            КонецЕсли;
        Исключение
            // Do not display 'stopped' or suppress the ability to retry.
            НеПодтвержденаОстановкаMCP = Истина;
            Сообщить("ROCTDOWN: не удалось подтвердить остановку. Ответы отключены. Повторите остановку или завершите тестовый сеанс.");
            Возврат;
        КонецПопытки;
        ВстроенныйТранспортMCP = Неопределено;
    КонецЕсли;
КонецПроцедуры

'''+backend[end:]
    if quick:
        tls_load_start=bsl.index("    КомпонентаДоступна = ПодключитьВнешнююКомпоненту(",bsl.index("Процедура ЗапуститьHTTPSАвтономныйMCP"))
        tls_load_end=bsl.index("    ВстроенныйТранспортMCP.RequestTimeout",tls_load_start)
        bsl=bsl[:tls_load_start]+"    ВстроенныйТранспортMCP = ПолучитьКомпонентуАвтономногоMCP();\n"+bsl[tls_load_end:]
        load_start=backend.index("        КомпонентаДоступна = ПодключитьВнешнююКомпоненту(")
        load_end=backend.index("        ВстроенныйТранспортMCP.RequestTimeout",load_start)
        backend=backend[:load_start]+"        ВстроенныйТранспортMCP = ПолучитьКомпонентуАвтономногоMCP();\n"+backend[load_end:]
        backend=replace_once(backend,'''        Если Не ВстроенныйТранспортMCP.StartQueued(Порт, "127.0.0.1") Тогда
            ВызватьИсключение "Не удалось открыть встроенный сервер. Проверьте порт.";
        КонецЕсли;''','''        Если Не ВстроенныйТранспортMCP.StartQueued(Порт, "127.0.0.1") Тогда
            Если Порт <> 6003 Или Не ВстроенныйТранспортMCP.StartQueued(0, "127.0.0.1") Тогда
                ВызватьИсключение "Не удалось открыть локальный сервер.";
            КонецЕсли;
        КонецЕсли;
        ФактическийПорт = ВстроенныйТранспортMCP.Port;
        Если ФактическийПорт < 1 Или ФактическийПорт > 65535 Или Не ВстроенныйТранспортMCP.IsRunning Тогда
            ВызватьИсключение "Не подтверждён локальный порт.";
        КонецЕсли;''')
        backend=replace_once(backend,'ВстроенныйХостMCP = "127.0.0.1:" + Формат(Порт, "ЧГ=0");',
            'ВстроенныйХостMCP = "127.0.0.1:" + Формат(ФактическийПорт, "ЧГ=0");')
        backend=replace_once(backend,'Процедура ОстановитьВстроенныйMCP()\n    ВстроенныйКонтекстMCP = Неопределено;',
            'Процедура ОстановитьВстроенныйMCP()\n    СеансовыйКонфигТокенMCP = "";\n    ВстроенныйКонтекстMCP = Неопределено;')
        first=backend.index('    Если Данные.method = "GET" И Данные.path = "/health" Тогда')
        last=backend.index('    Если Данные.path <> "/mcp"',first)
        backend=backend[:first]+'''    // Native TLS performs its own mandatory authentication before admission.
    // The local path keeps the original BSL bearer check and rejects other owners/origins.
    Если Не ОбработкаHTTPSMCP Тогда
        Если ПустаяСтрока(ВстроенныйТокенMCP) Или Не ТокенЗапросаРазрешен(Данные, ВстроенныйТокенMCP) Тогда
            ОтветВстроенногоMCP(Данные, 401, "{""error"":""Unauthorized""}", "", Истина);
            Возврат;
        КонецЕсли;
    КонецЕсли;
'''+backend[last:]
        backend=replace_once(backend,'            ОтветВстроенногоMCP(Данные, 204);',
            '            ОтветВстроенногоMCP(Данные, 204);\n            ДобавитьСобытиеЖурналаMCP("Отключение MCP-клиента", "Готово");')
        backend=replace_once(backend,'        Результат.serverInfo.version = "0.2.0";',
            '        Результат.serverInfo.version = "0.2.2";\n        ДобавитьСобытиеЖурналаMCP("Подключение MCP-клиента", "Готово");')
        backend=replace_once(backend,'        Результат = Новый Структура("tools", Инструменты);',
            '        Результат = Новый Структура("tools", Инструменты);\n        ДобавитьСобытиеЖурналаMCP("Список инструментов", "Готово");')
        backend=replace_once(backend,'        Результат = Новый Структура("content,isError", Содержимое, Не ПолезныеДанные.success);',
            '        Результат = Новый Структура("content,isError", Содержимое, Не ПолезныеДанные.success);\n'
            '        ДобавитьСобытиеЖурналаMCP("Чтение метаданных", ?(ПолезныеДанные.success, "Готово", "Отклонено"));')
    elif tls:
        # Remote production-shaped candidate contains no callable plaintext listener.
        start=backend.index("Процедура ЗапуститьВстроенныйMCP(")
        end=backend.index("Процедура ОстановитьВстроенныйMCP()")
        backend=backend[:start]+backend[end:]
        start=backend.index('    Если Данные.method = "GET" И Данные.path = "/health" Тогда')
        end=backend.index('    Если Данные.path <> "/mcp"',start)
        backend=backend[:start]+'''    Если Не ОбработкаHTTPSMCP Тогда
        ОтветВстроенногоMCP(Данные, 403);
        Возврат;
    КонецЕсли;
'''+backend[end:]
    metadata=(HERE/"source/Form.bsl").read_text(encoding="utf-8").split("Функция КоллекцииОбъектовMCP()",1)[1]
    metadata="Функция КоллекцииОбъектовMCP()"+metadata+"\n\n"+(HERE/"source/MetadataFields.bsl").read_text(encoding="utf-8")
    core=getcore(REPO)
    allowed={name.casefold() for name in ROUTINES} | wire_methods(core)
    common=reach(graph(core),set(name.casefold() for name in CALL.findall(mask(metadata+"\n"+backend)))&core.keys()) | wire_methods(core)
    if not common <= allowed or "выполнитьзапрос" in common:
        raise ValueError(f"Unexpected standalone metadata dependency {sorted(common-allowed)}")
    exact="\n\n".join(record.src for key,record in core.items() if key in common)
    return bsl+"\n\n"+backend+"\n\n"+metadata+"\n\n"+exact+"\n\nНастроитьАвтономныйMCP();\n",core,common


def native_binary(dll, expected):
    data=dll.read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}",expected) or sha256(data).hexdigest()!=expected:
        raise ValueError("TLS DLL hash mismatch")
    if data[:2]!=b"MZ" or len(data)<256: raise ValueError("Expected Windows PE DLL")
    ptr=struct.unpack_from("<I",data,60)[0]
    if data[ptr:ptr+6]!=b"PE\x00\x00\x64\x86" or len(data)<ptr+24:
        raise ValueError("Expected win64 AMD64 PE")
    if (b"GetClassObject\x00" not in data or b"DestroyObject\x00" not in data
        or not any(marker in data for marker in (b"StartQueuedTLS","StartQueuedTLS".encode("utf-16le")))):
        raise ValueError("Missing embedded TLS NativeAPI markers")
    return data


def replace_native_payload(tree, data):
    """Update payload only, preserving vendor component descriptor and registration."""
    template=tree/"Template/MCPHttpTransport/Template.c1b64"
    if not template.exists(): raise ValueError("Unexpected NativeAPI template serialization")
    raw=template.read_text(encoding="utf-8-sig")
    if raw.count("#base64:")!=1: raise ValueError("Ambiguous NativeAPI body")
    head,tail=raw.split("#base64:",1)
    _,end=tail.split("}",1)
    encoded=b64encode(data).decode("ascii")
    template.write_bytes(("\ufeff"+head+"#base64:"+encoded+"}"+end).encode("utf-8"))
    if component_sha(tree)!=sha256(data).hexdigest(): raise ValueError("NativeAPI payload write failed")


def package(output, tls_dll=None, tls_hash=None, profile_repo=None, quick=False):
    expected_name=QUICK_MODE if quick else MODE
    if output.name!=expected_name or output.exists() or output.resolve().is_relative_to(REPO):
        raise ValueError(f"Expected new {expected_name} outside checkout")
    if (tls_dll is None) != (tls_hash is None): raise ValueError("Supply both TLS DLL and verified SHA-256")
    tls=tls_dll is not None
    if quick and not tls:
        raise ValueError("QuickStart QA requires exact TLS DLL: no downgrade of remote mode")
    forms=profile_repo is not None
    data=native_binary(tls_dll,tls_hash) if tls else None
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        tree=write_source(tmp/"working")
        attach_template(tree,tmp)
        owner=tree/"ExternalDataProcessor.json"
        m=get(owner)
        m["name"]=NAME
        m["header"][0][3][1][1][3][1][2]=f'"{NAME}"'
        copies=m["copyinfo"][0][1]
        processor_class="c3831ec8-d8d5-4f93-8a22-f9bfae07327f"
        (registration,)=[c for c in copies[1:] if c[3][0]==processor_class]
        if registration[:2]!=[m["uuid"],m["uuid"]]:
            raise ValueError("Unexpected processor-copy registration")
        registration[3][1]=f'"{NAME}"'
        save(owner,m)
        # Separate owner/form/type/template identities from the combined artifact.
        new_template=str(uuid5(NAMESPACE_URL,"https://github.com/svlktv/ROCTDOWN/ordinary-standalone/MCPHttpTransport"))
        for file in tree.rglob("*.json"):
            old=file.read_text(encoding="utf-8-sig")
            new=old.replace(_TEMPLATE,new_template)
            for i in range(5):
                s=f"https://github.com/svlktv/ROCTDOWN/ordinary-embedded/{i}"
                new=new.replace(str(uuid5(NAMESPACE_URL,s)),str(uuid5(NAMESPACE_URL,s.replace("ordinary-embedded","ordinary-standalone"))))
            if old!=new: file.write_text(new,encoding="utf-8")
        if tls: replace_native_payload(tree,data)
        folder, fields=generate_layout(tree,tls,forms,quick)
        bsl,core,required=compose(tls,forms,quick)
        folder.joinpath("Form.obj.bsl").write_text(bsl,encoding="utf-8")
        result=tmp/"standalone.epf"
        second=tmp/"independent-rebuild.epf"
        from v8unpack.MetaObject import MetaObject
        profile={p.relative_to(tree).as_posix():sha256(p.read_bytes()).hexdigest()
                 for p in sorted(tree.rglob("*")) if p.is_file()}
        input_digest=sha256(json.dumps(profile,sort_keys=True).encode("utf-8")).hexdigest()
        def encode_versions(cls, entries):
            names=[""]+sorted(entries)
            if len(names)!=len(set(names)):
                raise ValueError("Duplicate container entry in ordinary EPF")
            return [["1",str(len(names)),*[v for name in names for v in (
                '"' + name.replace('"','""') + '"',
                str(uuid5(NAMESPACE_URL,"roctdown-ordinary-0.2:"+input_digest+":"+name)))]]]
        with patch("v8unpack.container_doc.epoch2int",lambda _:637134336000000000), \
             patch.object(MetaObject,"encode_versions",classmethod(encode_versions)):
            build(str(tree),str(result),**OPTIONS)
            build(str(tree),str(second),**OPTIONS)
        packaged=result.read_bytes()
        if sha256(packaged).digest()!=sha256(second.read_bytes()).digest():
            raise ValueError("Independent packaging pass differed")
        check=tmp/"readback"; extract(str(result),str(check),**OPTIONS)
        assert component_sha(check)==(tls_hash if tls else _DLL_HASH)
        read_owner=get(check/"ExternalDataProcessor.json")
        assert read_owner["name"]==NAME
        body=read_owner["header"][0][3][1]
        assert body[1][3][1][2]==f'"{NAME}"'
        assert [read_owner["uuid"],read_owner["uuid"],"1",[processor_class,f'"{NAME}"']] in read_owner["copyinfo"][0][1]
        assert body[4]==[_TEMPLATE_TYPE,"1",new_template]
        assert [new_template,new_template,"1",[_TEMPLATE_TYPE,'"MCPHttpTransport"']] in read_owner["copyinfo"][0][1]
        assert get(check/"Template/MCPHttpTransport/Template.id.json")["uuid"]==new_template
        folders=list(check.rglob("Form.json"))
        assert len(folders)==1 and get(folders[0])["Тип формы"]=="0"
        readback=folders[0].with_name("Form.obj.bsl").read_text(encoding="utf-8-sig")
        assert readback.strip()==bsl.strip()
        assert all(v=="exact" for v in verify(core,readback.encode(),required).values())
        elements=get(folders[0].with_name("Form.elem.json"))
        assert [p["name"] for p in elements["props"][1:]]==[f[0] for f in fields]+(["ЖурналСеансаMCP"] if quick else [])
        if quick:
            assert [n["name"] for n in elements["tree"] if n["type"]=="Table"]==["ТаблицаЖурналаMCP"]
        registered={node["name"] for node in elements["tree"] if node["type"]=="Button"}
        expected_buttons={"Подключение","Копирование"}|({"Сохранение"} if tls else set())|({"ЛокальныеПравила"} if forms else set())
        if quick:
            expected_buttons|={"СетевойРежим","КопированиеКонфигурации","ОчиститьЖурнал"}
        assert registered==expected_buttons
        for prohibited in ("HTTPСоединение","execute_query","execute_code","ВыполнитьЗапрос"):
            assert prohibited.casefold() not in readback.casefold()
        if quick:
            assert readback.count(".StartQueued(")==2
            assert 'StartQueued(Порт, "127.0.0.1")' in readback
            assert 'StartQueued(0, "127.0.0.1")' in readback
            assert readback.count(".StartQueuedTLS(")==1
            assert 'ТокенЗапросаРазрешен(Данные, ВстроенныйТокенMCP)' in readback
        elif tls:
            assert "http://" not in readback and ".StartQueued(" not in readback
            assert readback.count(".StartQueuedTLS(")==1
            assert readback.count('ХранилищеОбщихНастроек.')==2
            assert 'Новый Структура("Порт,IPv4,DNS", Порт, Параметры.Интерфейс, НРег(СокрЛП(ИмяСервера)))' in readback
        if forms:
            import sys
            sys.path.insert(0,str(HERE/"prototypes/multiform-build"))
            from multiform import pack_checked_forms
            pack_checked_forms(check,profile_repo,output,expected_owner=NAME,expected_name=expected_name)
            return
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open("xb") as file: file.write(packaged)
        print(f"PASS: ordinary stand-alone EPF, metadata only, TLS DLL packaged={tls}, SHA-256 {sha256(output.read_bytes()).hexdigest()}")
        print("Not executed inside 1C. Packaging and source checks only.")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--tls-dll",type=Path)
    p.add_argument("--tls-sha256")
    p.add_argument("--forms",type=Path,metavar="PROFILE_REPO",help="Include the four existing ordinary helpers and open the local-only editor")
    p.add_argument("--quick-start-qa",action="store_true",help="QA: launch locally without fields; preserve explicit HTTPS configuration")
    a=p.parse_args()
    package(a.output,a.tls_dll,a.tls_sha256,a.forms,a.quick_start_qa)
