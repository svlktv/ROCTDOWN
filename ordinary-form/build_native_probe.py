"""Generate a separate Windows x64 ordinary-form NativeAPI ABI probe."""
from argparse import ArgumentParser
from base64 import b64decode
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5

from v8unpack.container_reader import extract as extract_container
from v8unpack.MetaDataObject.Template import Template
from v8unpack.v8unpack import build, extract

from source.layout import write_source

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
UPSTREAM = REPO / "build/MCP_Toolkit.epf"
UPSTREAM_HASH = "03fd32f3d5bd556c98f30ee789f69ebdfbce8327205eb060af94d6752cd2ca18"
_DLL_HASH = "7b9ce42d278acdbcbf52db2080c641bd60ab2213376ac05c4fecbb521da9c680"
_TEMPLATE = "f1a2b3c4-d5e6-4f78-9a0b-c1d2e3f4a5b6"
_TEMPLATE_TYPE = "3daea016-69b7-4ed4-9453-127911372fe6"

def get(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def component_sha(tree):
    template = tree / "Template/MCPHttpTransport"
    bin_file = template / "Template.bin"
    if bin_file.is_file():
        return sha(bin_file)
    raw = (template/"Template.c1b64").read_text(encoding="utf-8-sig")
    b64 = raw.split("#base64:",1)[1].split("}",1)[0]
    return hashlib.sha256(b64decode(b64)).hexdigest()

def main(output):
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        if sha(UPSTREAM) != UPSTREAM_HASH:
            raise ValueError("Reviewed managed EPF changed; re-audit the component before packaging")
        extract_container(str(UPSTREAM), str(tmp / "upstream"), True, False)
        tree = write_source(tmp / "generated")
        Template.decode(str(tmp / "upstream" / "0"), _TEMPLATE, str(tree), "Template",
                        {"obj_version": "803", "auto_include": False})
        assert component_sha(tree) == _DLL_HASH, "Component ABI binary changed"
        owner_path = tree/"ExternalDataProcessor.json"
        owner = get(owner_path)
        form_path = tree / "Form/ОсновнаяФорма/Form.json"
        form = get(form_path)
        elem_path = form_path.with_name("Form.elem.json")
        elem = get(elem_path)
        (button,) = [t for t in elem["tree"] if t["name"] == "Подключение"]
        key = f'{button["page"]}/{button["name"]}'
        button_properties = elem["data"][key]
        button_properties["raw"][2][1][2] = ["1", "1", ['"ru"', '"Запустить проверку NativeAPI"']]
        button_properties["raw"][3][1:5] = ["24","28","360","64"]
        elem["tree"] = [button]
        elem["props"] = elem["props"][:1]
        elem["data"] = {k:v for k,v in elem["data"].items() if k in (key, button["page"], "-pages-")}
        form["form"][0][0][2][1:4] = ["2", ["Дочерние элементы отдельно"], ["0"]]
        form["form"][0][0][1][1][0] = ["1","1",['"ru"','"ROCTDOWN · проверка NativeAPI"']]
        save(elem_path, elem)
        save(form_path, form)
        old_name = owner["name"]
        new_name = "MCPToolkitNativeProbe"
        owner["name"] = new_name
        layout = owner["header"][0][3][1]
        layout[1][3][1][2] = f'"{new_name}"'
        layout[4] = [_TEMPLATE_TYPE, "1", _TEMPLATE]
        copyinfo = owner["copyinfo"][0][1]
        copyinfo[0] = "3"
        copyinfo.append([_TEMPLATE, _TEMPLATE, "1", [_TEMPLATE_TYPE, '"MCPHttpTransport"']])
        save(owner_path, owner)
        assert old_name != new_name
        # The probe can be opened beside the ordinary proxy recipe. Do not reuse its GUIDs.
        for file in tree.rglob("*.json"):
            original = file.read_text(encoding="utf-8-sig")
            updated = original
            import re
            for match in set(re.findall(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", original)):
                if any(match == str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/1c-mcp-toolkit/ordinary/" + str(i))) for i in range(5)):
                    updated = updated.replace(match, str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/ROCTDOWN/ordinary-native-probe/" + match)))
            if updated != original:
                file.write_text(updated, encoding="utf-8")
        bsl = (HERE / "prototypes/embedded/Probe.bsl").read_bytes()
        form_path.with_name("Form.obj.bsl").write_bytes(bsl)
        artifact = tmp / "probe.epf"
        build(str(tree), str(artifact), processes=1, options={"auto_include":False})
        verify = tmp / "verify"
        extract(str(artifact), str(verify), processes=1, options={"auto_include":False})
        assert component_sha(verify) == _DLL_HASH
        forms = list(verify.rglob("Form.json"))
        assert len(forms) == 1 and get(forms[0])["Тип формы"] == "0"
        assert forms[0].with_name("Form.obj.bsl").read_bytes().decode("utf-8-sig").strip() == bsl.decode().strip()
        assert get(verify/"ExternalDataProcessor.json")["name"] == new_name
        output.write_bytes(artifact.read_bytes())
        print(f"PASS: ordinary probe + exact upstream Windows x64 NativeAPI transport {output} ({sha(output)})")
        print("NOT RUN inside 1C; no application data exposed by this probe.")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    main(p.parse_args().output)
