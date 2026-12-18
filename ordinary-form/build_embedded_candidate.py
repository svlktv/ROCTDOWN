"""Experimental, not a release: ordinary form with a genuine Windows-x64 NativeAPI backend."""
from argparse import ArgumentParser
import hashlib
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5

from v8unpack.container_reader import extract as extract_container
from v8unpack.MetaDataObject.Template import Template
from v8unpack.v8unpack import build, extract

from build import module
from build_native_probe import (get, save, sha, component_sha, UPSTREAM, UPSTREAM_HASH,
                                _DLL_HASH, _TEMPLATE, _TEMPLATE_TYPE)
from source.layout import local, wire, write_source
from upstream_parity import getcore, wire as wire_methods, verify

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
NAME = "MCPToolkitOrdinaryEmbedded"
FORM_DECLARATIONS = "Перем ВстроенныйТранспортMCP, ВстроенныйКонтекстMCP, ВстроенныйТокенMCP, ВстроенныйХостMCP, NativeMode;\n"
NATIVE_ACTIONS = '''
Процедура СменитьТранспортMCP(Кнопка)
    Если ЗначениеЗаполнено(Лизинг) Или ВстроенныйКонтекстMCP <> Неопределено Тогда Возврат; КонецЕсли;
    NativeMode = Не NativeMode;
    Кнопка.Заголовок = ?(NativeMode, "Встроенный сервер", "Python-прокси");
    ЭлементыФормы.КаналMCPField.Доступность = Не NativeMode;
    ЭлементыФормы.РежимИнструментов.Доступность = Не NativeMode;
    ЭлементыФормы.ПроверкаПрокси.Доступность = Не NativeMode;
    ЭлементыФормы.Сохранение.Доступность = Не NativeMode;
    ЭлементыФормы.Подключение.Заголовок = ?(NativeMode, "Запустить сервер", "Подключить");
    ЭлементыФормы.РежимИнструментов.Заголовок = "Режим: только метаданные";
    РежимЗапросов = Ложь;
    ИзмененыРеквизитыMCP(Неопределено);
КонецПроцедуры

Процедура ИзменитьСостояниеВстроенногоMCP(Подключено)
    ЭлементыФормы.ПортПроксиField.Доступность = Не Подключено;
    ЭлементыФормы.Транспорт.Доступность = Не Подключено;
    ЭлементыФормы.Подключение.Заголовок = ?(Подключено, "Остановить сервер", "Запустить сервер");
    ЭтаФорма.Заголовок = ?(Подключено, "ROCTDOWN · встроенный сервер", "ROCTDOWN · встроенный сервер остановлен");
КонецПроцедуры

Процедура ЗапускИзФормыВстроенногоMCP()
    Если ВстроенныйКонтекстMCP <> Неопределено Тогда
        ОстановитьВстроенныйMCP();
        ИзменитьСостояниеВстроенногоMCP(Ложь);
        Возврат;
    КонецЕсли;
    Попытка
        СеансовыйТокен = "";
        Согласие = ВвестиСтроку(СеансовыйТокен, "Отдельный bearer-токен только для этого сеанса. Не используйте свой пароль.", 160);
        Если Не Согласие Тогда Возврат; КонецЕсли;
        Параметры = ПроверенныеНастройки(ПортПрокси, "ordinary-native");
        ЗапуститьВстроенныйMCP(Число(Параметры.Порт), СеансовыйТокен);
        ЭтаФорма.УстановитьДействие("ПриЗакрытии", Новый Действие("ЗакрытиеФормыMCP"));
        ИзменитьСостояниеВстроенногоMCP(Истина);
        Сообщить("ROCTDOWN: локальный встроенный сервер запущен. Для MCP используйте Bearer в заголовке, не в URL.");
    Исключение
        Сообщить("Ошибка встроенного сервера: " + ОписаниеОшибки());
        ОстановитьВстроенныйMCP();
        ИзменитьСостояниеВстроенногоMCP(Ложь);
    КонецПопытки;
КонецПроцедуры
'''


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"review expected form adapter anchor: {old}")
    return text.replace(old, new)


def compose():
    base = module()
    base = base.replace("Адрес для 1С · Python-прокси", "Адрес для 1С")
    after_module = "\n\nЗагрузитьНастройки();\nИнициализацияПолейMCP();\n"
    if not base.endswith(after_module):
        raise ValueError("review ordinary form startup")
    base = base[:-len(after_module)]
    fld = "Процедура ИзмененыРеквизитыMCP(Поле) Экспорт\n"
    base = replace_once(base, fld, fld+'''    Если NativeMode Тогда
        Попытка
            Параметры = ПроверенныеНастройки(ПортПрокси, "ordinary-native");
            АдресПрокси = "Встроенный NativeAPI (без Python)";
            АдресКлиентаMCP = БазовыйАдресПрокси(Параметры) + "/mcp";
            ЭлементыФормы.Копирование.Доступность = Истина;
        Исключение
            АдресПрокси = "";
            АдресКлиентаMCP = "";
            ЭлементыФормы.Копирование.Доступность = Ложь;
        КонецПопытки;
        Возврат;
    КонецЕсли;
''')
    connect = "Процедура ПереключитьПодключение(Кнопка)\n"
    base = replace_once(base, connect, connect+'''    Если NativeMode Тогда
        ЗапускИзФормыВстроенногоMCP();
        Возврат;
    КонецЕсли;
''')
    close = "Процедура ЗакрытиеФормыMCP() Экспорт\n"
    base = replace_once(base, close, close+"    ОстановитьВстроенныйMCP();\n")
    state = "Процедура ИзменитьСостояниеФормы(Подключено)\n"
    base = replace_once(base, state, state+"    ЭлементыФормы.Транспорт.Доступность = Не Подключено;\n")
    backend = (HERE / "prototypes/embedded/EmbeddedBackend.bsl").read_text(encoding="utf-8").replace(
        "ИзменитьСостояниеФормы(Ложь);", "ИзменитьСостояниеВстроенногоMCP(Ложь);")
    core = getcore(REPO)
    methods = wire_methods(core)
    wire_code = "\n\n".join(record.src for key, record in core.items() if key in methods)
    bsl = FORM_DECLARATIONS+base+"\n\n"+NATIVE_ACTIONS+"\n\n"+backend+"\n\n"+wire_code+"\n\nNativeMode = Ложь;\n"+after_module
    return bsl, core, methods


def attach_template(root, tmp):
    if sha(UPSTREAM) != UPSTREAM_HASH:
        raise ValueError("review upstream NativeAPI binary before packaging")
    extract_container(str(UPSTREAM), str(tmp / "upstream"), True, False)
    Template.decode(str(tmp / "upstream" / "0"), _TEMPLATE, str(root), "Template",
                    {"obj_version":"803", "auto_include":False})
    assert component_sha(root) == _DLL_HASH
    owner_path = root/"ExternalDataProcessor.json"
    owner = get(owner_path)
    owner["name"] = NAME
    body = owner["header"][0][3][1]
    body[1][3][1][2] = '"'+NAME+'"'
    body[4] = [_TEMPLATE_TYPE,"1",_TEMPLATE]
    ci = owner["copyinfo"][0][1]
    ci[0] = "3"
    ci.append([_TEMPLATE,_TEMPLATE,"1",[_TEMPLATE_TYPE,'"MCPHttpTransport"']])
    save(owner_path, owner)
    # No identity collision with ordinary proxy-only or managed EPF.
    for file in root.rglob("*.json"):
        text = file.read_text(encoding="utf-8-sig")
        for i in range(5):
            guid = str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/1c-mcp-toolkit/ordinary/" + str(i)))
            text = text.replace(guid,str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/ROCTDOWN/ordinary-embedded/" + str(i))))
        file.write_text(text,encoding="utf-8")


EDITOR_ACTION = """
Процедура ОткрытьЛокальныеПравилаMCP(Кнопка)
    Если ЗначениеЗаполнено(Лизинг) Или ВстроенныйКонтекстMCP <> Неопределено Тогда
        Сообщить("Сначала отключите соединение. Черновик правил не меняет действующую анонимизацию.");
        Возврат;
    КонецЕсли;
    Попытка
        Редактор = ОбработкаОбъект.ПолучитьФорму("ФормаНастройкиТочнойАнонимизации", ЭтаФорма, Новый УникальныйИдентификатор);
        Редактор.ОткрытьМодально();
    Исключение
        Сообщить("Не удалось открыть локальный редактор правил.");
    КонецПопытки;
КонецПроцедуры
"""

def wire_editor(folder, elements, page, bsl, remote):
    import copy
    form_path = folder / "Form.json"
    layout = get(form_path)
    height = "484" if remote else "395"
    layout["form"][0][0][1][4] = height
    layout["form"][0][0][1][12] = height
    save(form_path,layout)
    editor = copy.deepcopy(elements["data"][f"{page}/Подключение"])
    raw = editor["raw"]
    editor["id"] = raw[1] = "21"
    raw[2][1][2] = wire(local("Локальные правила (черновик)"))
    raw[2][2][1][2][1] = '"ОткрытьЛокальныеПравилаMCP"'
    raw[3][1:5] = ["24","421","526","450"] if remote else ["24","332","526","361"]
    raw[4][1] = '"ЛокальныеПравила"'
    elements["tree"].append({"name":"ЛокальныеПравила","type":"Button","page":page})
    elements["data"][f"{page}/ЛокальныеПравила"] = editor
    # Put the declaration before executable module initialization.
    marker="NativeMode = Ложь;\n"
    pos=bsl.rfind(marker)
    if pos<0: raise ValueError("review ordinary startup anchor before wiring editor")
    return bsl[:pos]+EDITOR_ACTION+"\n"+bsl[pos:]


def main(output, remote=False, profile_repo=None, open_editor=False):
    if open_editor and profile_repo is None:
        raise ValueError("editor button requires actual embedded editor form (--forms)")
    if profile_repo is not None:
        import sys
        sys.path.insert(0,str(HERE/"prototypes/multiform-build"))
        from multiform import pack_checked_forms, validate_output
        validate_output(output)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        root = write_source(tmp/"src")
        attach_template(root,tmp)
        folder = root/"Form/ОсновнаяФорма"
        elem_file = folder/"Form.elem.json"
        elem = get(elem_file)
        page = elem["tree"][0]["page"]
        import copy
        raw = copy.deepcopy(elem["data"][f"{page}/Подключение"]["raw"])
        raw[1] = "15"
        raw[2][1][2] = wire(local("Python-прокси"))
        raw[2][2][1][2][1] = '"СменитьТранспортMCP"'
        raw[3][1:5] = ["359","12","526","46"]
        raw[4][1] = '"Транспорт"'
        pt = elem["data"][f"{page}/ПортПроксиLabel"]["raw"][2][1][2]
        pt[:] = ["1", "2", ['"ru"', '"Локальный порт (127.0.0.1)"'], ['"en"', '"Loopback port (127.0.0.1)"']]
        elem["data"][f"{page}/АдресПроксиLabel"]["raw"][2][1][2] = wire(local("Адрес для 1С"))
        for suffix in ("Label", "Field"):
            elem["data"][f"{page}/ПортПрокси{suffix}"]["raw"][3][3] = "341"
        elem["tree"].append({"name":"Транспорт","type":"Button","page":page})
        elem["data"][f"{page}/Транспорт"] = {"id":"15","ver":27,"page":page,"raw":raw}
        bsl,core,methods = compose()
        if remote:
            from remote_client_build import remote_layout, remote_module
            form_file = folder / "Form.json"
            form_layout = get(form_file)
            remote_layout(form_layout, elem)
            save(form_file, form_layout)
            bsl = remote_module(bsl)
        if open_editor:
            bsl = wire_editor(folder,elem,page,bsl,remote)
        save(elem_file,elem)
        folder.joinpath("Form.obj.bsl").write_text(bsl,encoding="utf-8")
        artifact = tmp/"native.epf"
        opts=dict(processes=1,options={"auto_include":False})
        build(str(root),str(artifact),**opts)
        readback=tmp/"verify"
        extract(str(artifact),str(readback),**opts)
        form = readback/"Form/ОсновнаяФорма/Form.json"
        assert get(form)["Тип формы"]=="0"
        assert get(readback/"ExternalDataProcessor.json")["name"]==NAME
        assert component_sha(readback)==_DLL_HASH
        read_bsl = form.with_name("Form.obj.bsl").read_bytes()
        assert read_bsl.decode("utf-8-sig").strip()==bsl.strip()
        statuses=verify(core,read_bsl,methods)
        assert all(v=="exact" for v in statuses.values()), statuses
        assert get(form.with_name("Form.elem.json"))["data"][f"{page}/Транспорт"]["raw"][2][2][1][2][1]=='"СменитьТранспортMCP"'
        if remote:
            saved = get(form.with_name("Form.elem.json"))
            for prop in ("HTTPSАдресПрокси","ТокенХостаHTTPS"):
                assert any(x["name"]==prop for x in saved["props"]), prop
                assert saved["data"][f"{page}/{prop}Field"]["prop"] == prop
            assert saved["data"][f"{page}/ПрофильПрокси"]["raw"][2][2][1][2][1] == '"УдаленныйПроксиИзменен"'
        if profile_repo is not None:
            pack_checked_forms(readback,profile_repo,output)
            return
        output.write_bytes(artifact.read_bytes())
        print(f"PASS {output}: ordinary form, exact Win64 NativeAPI, {len(statuses)} original JSON-RPC/auth routines, SHA-256 {sha(output)}")
        print("Experimental; no run on 1C/UPP or guarantee of parity.")

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--remote", action="store_true", help="enable explicit authenticated HTTPS workstation preset")
    p.add_argument("--forms",type=Path,metavar="PROFILE_REPO",
                   help="build private packaging QA with unattached helper forms; provide the pinned editor profile source checkout")
    p.add_argument("--open-editor",action="store_true",help="wire just the real local draft editor, not runtime policy activation")
    a=p.parse_args()
    main(a.output,remote=a.remote,profile_repo=a.forms,open_editor=a.open_editor)
