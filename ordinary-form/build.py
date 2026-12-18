"""Build and independently unpack the ordinary EPF. Run from any directory."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
import tempfile

from v8unpack.v8unpack import build, extract
from source.layout import write_source

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CORE = REPO / "1c/MCPToolkit/MCPToolkit/Ext/ObjectModule.bsl"
CORE_SHA = "2cd671325e347f64dfae1b3d01bcba78b714c05f0dd715566c846072d4727f94"
# Exact reviewed read-only serialization and query routines from ROCTUP v1.10.0.
# Deliberately do not embed upstream remote code/session control, UI automation,
# hosted HTTP listeners, or the managed form's dispatch table in the ordinary EPF.
ROUTINES = """
ВыполнитьЗапрос ОбъектИнформационнойБазыПоОписанию МенеджерОбъектаПоСсылке
СтрокаСоответствуетISO8601ДатаВремя СформироватьСхемуРезультата
ПолучитьСтроковоеПредставлениеТипаДляСхемы СтроковоеПредставлениеТипа
РазделитьСтрокуПоРазделителю ЭтоСсылка УдалитьДублиИСортировать
БезопасноеЗначениеДляПередачи ПолноеИмяМетаданныхЕслиВозможно ОписаниеОбъектаПоСсылке
ПолучитьСтроковоеПредставлениеОписанияТипов СоединитьМассив ПредставлениеОдногоТипа
СтроковоеПредставлениеПрикладногоТипа
ДобавитьСовпаденияАтрибутов ПрошелФильтрПоМаске
СекцияЗапрошена СекцияИзКоллекцииПолноеИмяСиноним
НормализоватьИПроверитьНастройкиТипов НормализоватьЗначениеНастройкиТипов
ПопыткаТипизированногоПоля ПодготовитьНаборТипов СортироватьВекторТипов КраткаяСтрокаИСчётчикиТипов СтраницаТипов
""".split()

def module():
    raw = CORE.read_bytes()
    if hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != CORE_SHA:
        raise ValueError("Upstream core changed; re-review selected routines before building.")
    defs = {m[2].casefold(): m[0] for m in re.finditer(
        r"(?ims)^(Функция|Процедура)\s+(\w+)\s*\(.*?^Конец(?:Функции|Процедуры)\b",
        raw.decode("utf-8-sig").replace("\r\n", "\n"))}
    return (HERE / "source/Form.bsl").read_text(encoding="utf-8") + "\n\n" + (HERE / "source/MetadataFields.bsl").read_text(encoding="utf-8") + "\n\n" + "\n\n".join(defs[n.casefold()] for n in ROUTINES) + "\n\nЗагрузитьНастройки();\nИнициализацияПолейMCP();\n"

def main(output):
    with tempfile.TemporaryDirectory() as td:
        tree = write_source(Path(td) / "gen")
        bsl = module()
        (tree / "Form/ОсновнаяФорма/Form.obj.bsl").write_text(bsl, encoding="utf-8")
        options = dict(processes=1, options={"auto_include": False})
        output.parent.mkdir(parents=True, exist_ok=True)
        generated = Path(td)/"candidate.epf"
        build(str(tree), str(generated), **options)
        verify = Path(td) / "readback"
        extract(str(generated), str(verify), **options)
        forms = list(verify.rglob("Form.json"))
        if len(forms) != 1 or json.loads(forms[0].read_text(encoding="utf-8-sig"))["Тип формы"] != "0":
            raise ValueError("Not exactly one ordinary form")
        content = forms[0].with_name("Form.obj.bsl").read_text(encoding="utf-8-sig")
        if content.strip() != bsl.strip():
            raise ValueError("Module changed in round trip")
        elems = json.loads(forms[0].with_name("Form.elem.json").read_text(encoding="utf-8-sig"))
        expected_actions = {"Подключение": "ПереключитьПодключение", "ПроверкаПрокси": "ПроверитьПрокси",
                            "Сохранение": "СохранитьНастройки", "РежимИнструментов": "СменитьРежим",
                            "Копирование": "КопироватьMCP"}
        for node in elems["tree"]:
            if node["type"] == "Button":
                raw = elems["data"][f"{node['page']}/{node['name']}"]["raw"]
                if raw[2][2][1][2][1] != f'"{expected_actions.pop(node["name"])}"':
                    raise ValueError("Button/action mismatch")
        if expected_actions:
            raise ValueError("Buttons missing")
        layout = json.loads(forms[0].read_text(encoding="utf-8-sig"))["form"][0][0]
        if layout[2][3] != ["4", *[[str(i), ["1", [str(i-1)]]] for i in range(3, 7)]]:
            raise ValueError("Editable properties are not bound")
        by_id = {p["id"]: p["name"] for p in elems["props"]}
        if [by_id.get(str(i)) for i in range(2, 6)] != ["ПортПрокси", "КаналMCP", "АдресПрокси", "АдресКлиентаMCP"]:
            raise ValueError("Expected port, channel and both URL properties")
        owner = json.loads((verify/"ExternalDataProcessor.json").read_text(encoding="utf-8-sig"))
        if owner["name"] != "MCPToolkitOrdinary":
            raise ValueError("Wrong processor identity")
        data = generated.read_bytes()
        output.write_bytes(data)
        print(f"Validated ordinary form, button binding and BSL ({len(content.splitlines())} lines). "
              f"{output}: {len(data)} bytes, SHA-256 {hashlib.sha256(data).hexdigest()}")

if __name__ == "__main__":
    args = ArgumentParser()
    args.add_argument("output", nargs="?", type=Path, default=REPO/"build/MCP_Toolkit_Ordinary.epf")
    main(args.parse_args().output)
