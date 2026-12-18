"""Build a test-only ordinary external data processor for an offline profile editor."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from uuid import NAMESPACE_URL, uuid5

from v8unpack.v8unpack import build, extract

from rule_profile import combine_public_defaults, read_profile
from static_grid import add_grid

HERE = Path(__file__).resolve().parent
BASE = "390920d5c1a7f6fbac766a9f2544221172fc7f13"
PROCESSOR_NAME = "ROCTDOWNAnonymizationQA"
TABLE_GUID = "acf6192e-81ca-46ef-93a6-5a6968b78663"
TABLES = {
    "ТаблицаДеревоПравил": ("ТочныеСтрокиMCP", (24, 108, 815, 325)),
    "ТаблицаRegexПравил": ("СтрокиRegexMCP", (24, 371, 815, 531)),
}
BUTTONS = [
    ("ПоискПравила", "Найти поля", "ИскатьПравилоMCP", (664, 64, 815, 87)),
    ("СменитьРешение", "Сменить решение", "СменитьРешениеТочногоПравилаMCP", (24, 332, 217, 363)),
    ("ПереключитьRegex", "Вкл. / выкл. Regex", "ПереключитьRegexПравилоMCP", (229, 332, 422, 363)),
    ("АгрессивныйРежим", "Агрессивная: выкл.", "ПереключитьАгрессивныйРежимMCP", (24, 544, 217, 575)),
    ("ПодтверждениеРежима", "Подтверждение: выкл.", "ПереключитьПодтверждениеMCP", (229, 544, 422, 575)),
    ("КнопкаЗагрузитьПоУмолчанию", "Правила по умолчанию", "ПравилаПоУмолчаниюMCP", (434, 544, 620, 575)),
    ("ОтменитьЧерновик", "Отменить правки", "СброситьПрофильАнонимизацииMCP", (24, 587, 217, 618)),
    ("КнопкаСохранить", "Сохранить локально", "СохранитьПрофильАнонимизацииMCP", (434, 587, 620, 618)),
]
LABELS = [
    ("СтатусПрофиля", "Статус локальной анонимизации", 12, 791),
    ("ПоискТочногоПравила", "Фильтр по имени метаданных", 43, 628),
]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def public_profile(repo):
    pins = {
        "НастройкиТочнойАнонимизацииПоУмолчанию": "121880c9885cec1960b30c62fed836a636a69c84c2be7ea9b618aa2b71eb1907",
        "НастройкиRegexПоУмолчанию": "d3b1f190dcdec66b1c82cf4ae34c6ca06f0e635804b852963a4e943b4db6c5aa",
    }
    def source(name):
        p = repo / f"1c/MCPToolkit/MCPToolkit/Templates/{name}/Ext/Template.txt"
        raw = p.read_bytes()
        if hashlib.sha256(raw.replace(b"\r\n",b"\n")).hexdigest() != pins[name]:
            raise ValueError(f"{name}: upstream public template changed")
        return raw

    profile = combine_public_defaults(source("НастройкиТочнойАнонимизацииПоУмолчанию"),
                                      source("НастройкиRegexПоУмолчанию"))
    assert (len(profile.fields), len(profile.regex)) == (779, 21)
    payload = json.dumps(profile.wire(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    assert read_profile(payload) == profile
    return payload


def default_code(payload):
    chunks = [payload[i:i + 420] for i in range(0, len(payload), 420)]
    parts = ['    Текст = "";']
    parts += ['    Текст = Текст + "' + c.replace('"', '""') + '";' for c in chunks]
    return "\n".join(["Функция ПубличныеПравилаMCP()", *parts, "    Возврат Текст;", "КонецФункции"])


def extract_literal(bsl):
    lines = re.findall(r'(?m)^    Текст = Текст \+ "(.*)";$', bsl)
    return "".join(x.replace('""', '"') for x in lines)


def grid_prop(elem, name, ident):
    value_type = ['"Pattern"', ['"#"', TABLE_GUID]]
    elem["props"].append({
        "name": name, "id": str(ident),
        "raw": [[str(ident)], "0", "0", "1", f'"{name}"', value_type],
    })


def main(repo, output, keep_decoded=None):
    repo = repo.resolve()
    # Use the reviewed existing ordinary-form scaffolding (no managed code copied).
    sys.path.insert(0, str(repo / "ordinary-form"))
    from source.layout import local, wire, write, write_source
    from source.field import add_field_label, add_string_field

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tree = write_source(tmp / "src")
        folder = tree / "Form/ОсновнаяФорма"
        form_path = folder / "Form.json"
        elem_path = folder / "Form.elem.json"
        form = read(form_path)
        elem = read(elem_path)
        layout = form["form"][0][0]
        layout[1][1][0] = wire(local("ROCTDOWN · Правила анонимизации (тест)"))
        layout[1][3:5] = ["840", "644"]
        layout[1][11:13] = ["840", "644"]
        layout[2][3] = ["0"]
        page = elem["tree"][0]["page"]
        old_button = deepcopy(elem["data"][f"{page}/Подключение"])
        elem["data"] = {k: v for k, v in elem["data"].items() if k in (page, "-pages-")}
        elem["tree"] = []
        elem["props"] = elem["props"][:1]

        for ident, (name, title, action, rect) in enumerate(BUTTONS, 2):
            record = deepcopy(old_button)
            raw = record["raw"]
            record["id"] = str(ident)
            raw[1] = str(ident)
            raw[2][1][2] = wire(local(title))
            raw[2][2][1][2][1] = f'"{action}"'
            raw[3][1:5] = [str(x) for x in rect]
            raw[4][1] = f'"{name}"'
            elem["data"][f"{page}/{name}"] = record
            elem["tree"].append({"name": name, "type": "Button", "page": page})

        next_element = 2 + len(BUTTONS)
        for j, (name, label, top, width) in enumerate(LABELS):
            field_id, label_id, prop_id = str(next_element + 2*j), str(next_element + 2*j + 1), str(j+2)
            add_string_field(elem, page, field_id, prop_id, name, top+18 if j == 0 else top+21)
            add_field_label(elem, page, name, label_id, label, label, top)
            for suffix in ("Label", "Field"):
                elem["data"][f"{page}/{name}{suffix}"]["raw"][3][3] = str(24+width)
            layout[2][3].append([field_id, ["1", [prop_id]]])
            layout[2][3][0] = str(len(layout[2][3])-1)

        for i, (name, (prop_name, rect)) in enumerate(TABLES.items(), 4):
            grid_prop(elem, prop_name, i)
            add_grid(elem, form, name, prop_name, rect)

        write(form_path, form)
        write(elem_path, elem)
        owner_path = tree / "ExternalDataProcessor.json"
        owner = read(owner_path)
        owner["name"] = PROCESSOR_NAME
        owner["header"][0][3][1][1][3][1][2] = f'"{PROCESSOR_NAME}"'
        owner["copyinfo"][0][1][2][-1][-1] = f'"{PROCESSOR_NAME}"'
        write(owner_path, owner)

        # Allow side-by-side installation: re-key the five inherited ordinary-form identifiers.
        ids = {}
        for i in range(5):
            old = str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/1c-mcp-toolkit/ordinary/" + str(i)))
            ids[old] = str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/ROCTDOWN/ordinary-anon-editor/" + str(i)))
        for descriptor in tree.rglob("*.json"):
            original = descriptor.read_text(encoding="utf-8-sig")
            updated = original
            for old, new in ids.items():
                updated = updated.replace(old, new)
            if updated != original:
                descriptor.write_text(updated, encoding="utf-8")

        payload = public_profile(repo)
        edit_bsl = (HERE / "AnonymizationOrdinary.bsl").read_text(encoding="utf-8-sig")
        bsl = (edit_bsl + "\n\n" + default_code(payload)
               + '\n\nПодключитьОбработчикОжидания("ИнициализацияПрофиляMCP", 0.1, Истина);\n')
        (folder / "Form.obj.bsl").write_text(bsl, encoding="utf-8")
        artifact = tmp / "anonymization.epf"
        opts = dict(processes=1, options={"auto_include": False})
        build(str(tree), str(artifact), **opts)
        verify = keep_decoded if keep_decoded else tmp / "verify"
        if verify.exists():
            raise ValueError(f"Decode target already exists: {verify}")
        extract(str(artifact), str(verify), **opts)
        form_file = verify / "Form/ОсновнаяФорма/Form.json"
        assert read(form_file)["Тип формы"] == "0"
        assert read(form_file)["form"] == read(form_path)["form"], "Ordinary table bindings changed"
        decoded_elements = read(form_file.with_name("Form.elem.json"))
        source_elements = read(elem_path)
        assert decoded_elements["tree"] == source_elements["tree"], "Ordinary visual tree changed"
        assert decoded_elements["props"] == source_elements["props"], "Ordinary property declarations changed"
        for node in source_elements["tree"]:
            key = f'{node["page"]}/{node["name"]}'
            got, want = decoded_elements["data"][key], source_elements["data"][key]
            assert got["raw"] == want["raw"], f"Ordinary descriptor changed: {key}"
            assert got.get("prop") == want.get("prop"), f"Ordinary field binding changed: {key}"
        assert read(verify / "ExternalDataProcessor.json")["name"] == PROCESSOR_NAME
        code = form_file.with_name("Form.obj.bsl").read_text(encoding="utf-8-sig")
        assert code.strip() == bsl.strip()
        assert extract_literal(code) == payload
        safe = ["HTTPСоединение", "Выполнить(", "НачатьТранзакцию", "УстановитьПривилегированныйРежим",
                "ПодключитьВнешнююКомпоненту", "ОписаниеОшибки()", "Сообщить("]
        assert not any(token in code for token in safe)
        output.write_bytes(artifact.read_bytes())
        print(f"PASS two ordinary tables, {len(BUTTONS)} bound buttons, 779/21 public rules. SHA-256 "
              + hashlib.sha256(output.read_bytes()).hexdigest())
        print("Not executed inside 1C/UPP; no transport or live data.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--decoded", type=Path)
    a = p.parse_args()
    main(a.repo, a.output, a.decoded)
