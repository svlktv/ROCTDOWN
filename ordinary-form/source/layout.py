"""Ordinary form serializer; based on MRDK80/v8unpack-agent @ 0a255cb8 (MIT).
See NOTICE and LICENSE.form-layout. No vendor application or database needed to build.
"""
from copy import deepcopy
import json
from argparse import ArgumentParser
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from source.field import add_field_label, add_string_field


def wire(value):
    if isinstance(value, dict):
        return {key: wire(item) for key, item in value.items()}
    if isinstance(value, list):
        return [wire(item) for item in value]
    return str(value) if type(value) is int else value


def quoted(value):
    return '"' + value.replace('"', '""') + '"'


def local(value, language="ru"):
    return [1, 1, [quoted(language), quoted(value)]]


def appearance(kind):
    color = [3, 4, [0]]
    return [
        [
            16,
            1,
            color,
            color,
            [7, 3, 0, 1, 100],
            0,
            color,
            color,
            color,
            [3, 3, [-7]],
            [3, 3, [-21]],
            [3, 0, [0], 0, 0, 0, "48312c09-257f-4b29-b280-284dd89efc1e"],
            [1, 0],
            0,
            0,
            100,
            kind,
            0,
        ],
    ]


def picture():
    return [4, 0, [0], '""', -1, -1, 1, 0, '""']


def decoration(show):
    return [8, show, picture(), picture(), picture(), 100, 2 if not show else 0, 0, 0]


def write(path, data):
    path.write_text(
        json.dumps(wire(data), ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_source(output: Path) -> Path:
    output.mkdir(exist_ok=False)
    root = output / "source"
    form_name, name, page = "ОсновнаяФорма", "MCPToolkitOrdinary", "Основная"
    form_path = root / "Form" / form_name
    form_path.mkdir(parents=True)
    file_id, owner_id, type_id, type_ref, form_id = (str(uuid5(NAMESPACE_URL, 'https://github.com/svlktv/1c-mcp-toolkit/ordinary/' + str(i))) for i in range(5))
    zero = "00000000-0000-0000-0000-000000000000"
    processor = "c3831ec8-d8d5-4f93-8a22-f9bfae07327f"
    forms = "d5b0e5ed-256d-401c-9c36-f630cafd8a62"
    owner_record = [3, [1, 0, owner_id], quoted(name), [0], '""', 0, 0, zero, 0]
    owner = [4, type_id, type_ref, [0, owner_record], form_id, '""', zero]
    write(
        root / "ExternalDataProcessor.json",
        {
            "root": True,
            "file_uuid": file_id,
            "uuid": owner_id,
            "name": name,
            "name2": {},
            "comment": "",
            "obj_version": "803",
            "form1": None,
            "v8unpack": "1.2.13",
            "version": [[[216, 0, [80327, 0]]]],
            "header": [
                [
                    1,
                    [file_id],
                    1,
                    [
                        processor,
                        [
                            1,
                            owner,
                            4,
                            ["2bcef0d1-0981-11d6-b9b8-0050bae0a95d", 0],
                            ["3daea016-69b7-4ed4-9453-127911372fe6", 0],
                            [forms, 1, form_id],
                            ["ec6bb5e5-b7a8-4d75-bec9-658107a699cf", 0],
                        ],
                    ],
                ]
            ],
            "copyinfo": [
                [
                    4,
                    [
                        2,
                        [form_id, form_id, 1, [forms, quoted(form_name)]],
                        [owner_id, owner_id, 1, [processor, quoted(name)]],
                    ],
                    [1, [type_id, owner_id, 0]],
                    [0],
                    [0, 0],
                    [0],
                ]
            ],
        },
    )
    write(form_path / "Form.id.json", {"uuid": form_id})
    ref = "1708fdaa-cbce-4289-b373-07a5a74bee91"
    form_record = [
        3,
        [1, 0, form_id],
        quoted(form_name),
        [1, '"ru"', quoted(form_name)],
        '""',
        0,
        0,
        zero,
        0,
    ]
    header = [
        [
            1,
            [
                1,
                [
                    0,
                    [13, form_record, 0, 0, [2, ['"#"', ref, 1], ['"#"', ref, 2]]],
                    [0],
                ],
            ],
            0,
        ]
    ]
    panel_appearance = appearance(0)
    panel_appearance.extend(
        [
            26,
            0,
            0,
            0,
            0,
            0,
            0,
            decoration(1),
            0,
            1,
            [1],
            1,
            1,
            0,
            "в отдельном файле",
            0,
            4294967295,
            5,
            64,
            0,
            [3, 4, [0]],
            0,
            0,
            57,
            0,
            0,
        ]
    )
    panel = [
        "09ccdc77-ea1a-4a6d-ab1c-3435eada2433",
        [1, panel_appearance, [0]],
        ["Дочерние элементы отдельно"],
    ]
    layout = [
        27,
        [
            18,
            [local("ROCTDOWN · обычная форма"), 3, 3],
            panel,
            550,
            348,
            1,
            0,
            1,
            4,
            4,
            13,
            550,
            348,
            96,
        ],
        [[1], 2, ["Дочерние элементы отдельно"], [0]],
        ["59d6c227-97d3-46f6-84a0-584c5a2807e1", 1, [2, 0, [0, 0], [0], 1]],
        [0],
        1,
        4,
        1,
        0,
        0,
        0,
        [0],
        [0],
        [8, 0, picture(), picture(), picture(), 100, 0, 0, 0],
        1,
        2,
        0,
        0,
        1,
        1,
    ]
    write(
        form_path / "Form.json",
        {
            "name": form_name,
            "name2": {"ru": form_name},
            "comment": "",
            "header": header,
            "Тип формы": "0",
            "form": [[layout]],
            "code_encoding_obj": "utf-8-sig",
            "code_info_obj": 1,
            "Версия элементов формы": "0-27",
            "obj_version": "13",
        },
    )
    button_name = "Подключение"
    action = [
        1,
        [
            0,
            "e1692cc2-605b-4535-84dd-28440238746c",
            [
                3,
                '"ПереключитьПодключение"',
                [
                    1,
                    '""',
                    [1, 0],
                    [1, 0],
                    [1, 0],
                    [3, 0, [0], '""', -1, -1, 1, 0],
                    [0, 0, 0],
                ],
            ],
        ],
    ]
    button_style = appearance(2) + [
        14,
        local("Подключить"),
        1,
        1,
        0,
        0,
        0,
        picture(),
        [0, 0, 0],
        0,
        0,
        0,
        0,
        0,
        2,
    ]

    def anchor(target, side, offset):
        return [0, [2, target, side, offset], [2, -1, 6, 0]]

    position = [
        8,
        24,
        288,
        178,
        320,
        1,
        anchor(-1, 6, 0),
        anchor(-1, 6, 0),
        anchor(-1, 6, 0),
        anchor(-1, 6, 0),
        anchor(-1, 6, 0),
        anchor(-1, 6, 0),
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        2,
        3,
        1,
        1,
    ]
    button = [
        "6ff79819-710e-4145-97cd-1618da79e3e2",
        2,
        [1, button_style, action],
        position,
        [14, quoted(button_name), 4294967295, 0, 0, 0],
        [0],
    ]
    page_entry = {
        "ver": 27,
        "page_format_version": "5",
        "raw": [
            5,
            local(page),
            decoration(0),
            -1,
            1,
            1,
            quoted(page),
            1,
            [3, 4, [0]],
            [3, 4, [0]],
            [7, 3, 0, 1, 100],
        ],
        "info": [
            [2, 8, 1, 1, 1, 0, 0, 0, 0],
            [2, 33, 0, 1, 2, 0, 0, 0, 0],
            [2, 392, 1, 1, 3, 0, 0, 8, 0],
            [2, 259, 0, 1, 4, 0, 0, 33, 0],
        ],
    }
    prop = {
        "name": "ОбработкаОбъект",
        "id": "1",
        "raw": [[1], 0, 0, 1, '"ОбработкаОбъект"', ['"Pattern"', ['"#"', type_id]]],
    }
    elements = {
        "params": [],
        "props": [prop],
        "commands": [],
        "tree": [{"name": button_name, "type": "Button", "page": page}],
        "data": {
            page: page_entry,
            "-pages-": [page],
            f"{page}/{button_name}": {"id": "2", "ver": 27, "page": page, "raw": button},
        },
    }
    for i, (prop_name, ru, en, top) in enumerate((
        ("ПортПрокси", "Порт локального прокси (127.0.0.1)", "Local proxy port (127.0.0.1)", 12),
        ("КаналMCP", "Канал MCP (ordinary-…)", "MCP channel (ordinary-…)", 58),
        ("АдресПрокси", "Адрес для 1С · Python-прокси", "1C → Python proxy", 154),
        ("АдресКлиентаMCP", "Адрес для MCP-клиента · Streamable HTTP", "MCP endpoint · Streamable HTTP", 199),
    )):
        field_id, prop_id, label_id = str(3+i), str(2+i), str(7+i)
        # Native v0–27 form placement: element ID -> property ID.
        add_string_field(elements, page, field_id, prop_id, prop_name, top+22)
        add_field_label(elements, page, prop_name, label_id, ru, en, top)
        for suffix in ("Field", "Label"):
            elements["data"][f"{page}/{prop_name}{suffix}"]["raw"][3][3] = 526 if i != 3 else 380
    layout[2][1] = "6"
    layout[2][3] = ["4", *[[str(i), ["1", [str(i-1)]]] for i in range(3, 7)]]
    for num, name, title, action_name, rect in (
        (11, "РежимИнструментов", "Режим: только метаданные", "СменитьРежим", [24, 112, 526, 142]),
        (12, "ПроверкаПрокси", "Проверить прокси", "ПроверитьПрокси", [191, 288, 352, 320]),
        (13, "Сохранение", "Сохранить", "СохранитьНастройки", [365, 288, 526, 320]),
        (14, "Копирование", "Копировать MCP", "КопироватьMCP", [394, 219, 526, 247]),
    ):
        raw = deepcopy(button)
        raw[1] = num
        raw[2][1][2] = local(title)
        raw[2][2][1][2][1] = quoted(action_name)
        raw[3][1:5] = rect
        raw[4][1] = quoted(name)
        elements["tree"].append({"name": name, "type": "Button", "page": page})
        elements["data"][f"{page}/{name}"] = {"id": str(num), "ver": 27, "page": page, "raw": raw}
    # Rewrite Form.json with property binding map as well as the elements file.
    from_json = json.loads((form_path / "Form.json").read_text(encoding="utf-8"))
    from_json["form"] = [[layout]]
    write(form_path / "Form.json", from_json)
    write(form_path / "Form.elem.json", elements)
    return root
