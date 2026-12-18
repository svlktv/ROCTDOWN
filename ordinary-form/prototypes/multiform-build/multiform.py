"""Packaging QA for the ordinary main plus four ordinary helper forms.

An explicit editor action lives in the owning build. This layer only packages and
checks the four helpers; it adds no transport, permission or tool dispatch.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid5

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = "20496dc613241361fa91db7437f5f0a3e7b2d3a0"
MAIN = "ОсновнаяФорма"
EDITOR = "ФормаНастройкиТочнойАнонимизации"
EDITOR_ID = str(uuid5(NAMESPACE_URL, "https://github.com/svlktv/ROCTDOWN/ordinary-review/" + EDITOR))
FORM_CLASS = "d5b0e5ed-256d-401c-9c36-f630cafd8a62"
REVIEW_NAMES = {"ФормаПодтверждения", "ФормаПодтверждениеАнонимизации"}
SERVER_FORM = "ФормаУправленияСервером"
HELPERS = REVIEW_NAMES | {EDITOR, SERVER_FORM}
OWNER = "MCPToolkitOrdinaryEmbedded"
OUTPUT_NAME = "ROCTDOWN_Multiform_Packaging_QA.epf"
OPTIONS = dict(processes=1, options={"auto_include":False})
# Container creation/modification fields only. Fixed documented timestamp (2020-01-01 UTC).
STAMP = 637134336000000000

def demand(condition, explanation):
    if not condition:
        raise ValueError(explanation)

def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def bsl(path):
    return path.read_text(encoding="utf-8-sig").replace("\r\n","\n").strip()

def q(text):
    return '"' + text.replace('"','""') + '"'

def git(repo, *args):
    return subprocess.check_output(["git","-C",str(repo),*args]).decode().strip()

def files_hash(tree):
    return {
        p.relative_to(tree).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(tree.rglob("*")) if p.is_file()
    }

def owner_parts(meta):
    body = meta["header"][0][3][1]
    obj = body[1]
    refs = body[5]
    copies = meta["copyinfo"][0][1]
    demand(refs[0] == FORM_CLASS, "Unexpected form class")
    demand(int(refs[1]) == len(refs)-2 and len(refs[2:]) == len(set(refs[2:])), "Duplicate or missing form list entries")
    demand(int(copies[0]) == len(copies)-1, "Broken copy table")
    demand(obj[4] in refs[2:], "Default form not registered")
    return obj, refs, copies

def add_editor(root, editor):
    """Transplant only the reviewed ordinary form, NOT its standalone processor.
    Validate format and private config namespace before adding it. No main action.
    """
    meta_path=root/"ExternalDataProcessor.json"
    meta = load(meta_path)
    base_obj, refs, copies = owner_parts(meta)
    editor_meta=load(editor/"ExternalDataProcessor.json")
    old_obj, editor_refs, _=owner_parts(editor_meta)
    demand(editor_meta["name"]=="ROCTDOWNAnonymizationQA" and editor_refs[1]=="1"
           and set(p.name for p in (editor/"Form").iterdir())=={MAIN}, "Wrong editor fixture")
    demand(not (root/"Form"/EDITOR).exists() and EDITOR_ID not in refs, "Editor already exists")
    e = editor/"Form"/MAIN
    f = load(e/"Form.json"); elements = load(e/"Form.elem.json")
    src_code = bsl(e/"Form.obj.bsl")
    demand(f["Тип формы"]=="0" and load(e/"Form.id.json")["uuid"]==old_obj[4], "Editor is not the expected ordinary form")
    demand(src_code.count('ХранилищеОбщихНастроек.Сохранить("ROCTDOWN.Anonymization.QA", "Profile.v2",')==1
           and src_code.count('ХранилищеОбщихНастроек.Загрузить("ROCTDOWN.Anonymization.QA", "Profile.v2")')==1
           and src_code.count("ХранилищеОбщихНастроек.")==2, "Editor storage scope changed")
    demand(not re.search(r'(?i)HTTPСоединение|ПодключитьВнешнююКомпоненту|Выполнить\s*\(|Вычислить\s*\(|УстановитьПривилегированныйРежим',src_code), "Editor has transport, execution or privilege path")
    node = f["header"][0][1][1][1][1]
    node[1][2]=EDITOR_ID
    title="Правила анонимизации · локальный профиль (QA)"
    # The source record may be split (v8unpack's literal 'в отдельном файле')
    # after decoding. Keep the re-bound identifiers discrete, never replace across all JSON.
    node[2:4]=[q(EDITOR),["1",q("ru"),q(title)]]
    f["name"]=EDITOR
    f["name2"]={"ru":title}
    f["form"][0][0][1][1][0]=["1","1",[q("ru"),q(title)]]
    prop=elements["props"][0]
    demand(prop["name"]=="ОбработкаОбъект" and prop["raw"][5]==['"Pattern"',['"#"',old_obj[1]]],
           "Editor object property or inherited type changed")
    prop["raw"][5][1][1]=base_obj[1]
    dest=root/"Form"/EDITOR
    dest.mkdir()
    save(dest/"Form.json",f)
    save(dest/"Form.id.json",{"uuid":EDITOR_ID})
    save(dest/"Form.elem.json",elements)
    shutil.copyfile(e/"Form.obj.bsl",dest/"Form.obj.bsl")
    refs.append(EDITOR_ID)
    refs[1]=str(len(refs)-2)
    copies.append([EDITOR_ID,EDITOR_ID,"1",[FORM_CLASS,q(EDITOR)]])
    copies[0]=str(len(copies)-1)
    save(meta_path,meta)

def add_forms(root, editor):
    """Integration point after generating the existing main and NativeAPI template."""
    from dialogs import install
    install(root)
    add_editor(root,editor)
    from server_ordinary import install_server
    install_server(root)

def normal_form(path):
    form=load(path)
    rec=form["header"][0][1][1][1][1]
    rec[1][2]=load(path.with_name("Form.id.json"))["uuid"]
    return form

def normal_elements(path):
    elem=load(path)
    # Generator output uses string "27" while decoded extractions use integer 27.
    for d in elem["data"].values():
        if isinstance(d,dict) and "ver" in d:
            d["ver"]=int(d["ver"])
    return elem

def check_roundtrip(expected, actual, original, *, expected_owner=OWNER):
    base_meta=load(original/"ExternalDataProcessor.json")
    meta=load(actual/"ExternalDataProcessor.json")
    demand(base_meta["name"]==meta["name"]==expected_owner, "Existing processing identity changed")
    base_obj, base_refs, base_copies=owner_parts(base_meta)
    obj, refs, copies=owner_parts(meta)
    demand(obj==base_obj and refs[2:3]==base_refs[2:] and copies[1:len(base_copies)]==base_copies[1:], "Changed default form, owner, or previous copy records")
    demand(meta==load(expected/"ExternalDataProcessor.json"), "Owner table did not round-trip")
    demand(set(files_hash(actual)) == set(files_hash(expected)), "Missing or unexpected decoded file")
    demand(set(d.name for d in (actual/"Form").iterdir())==HELPERS | {MAIN}, "Wrong forms set")
    demand(files_hash(actual/"Template")==files_hash(original/"Template"), "Original NativeAPI assets differ")
    demand(files_hash(actual/"Form"/MAIN)==files_hash(original/"Form"/MAIN), "Main form differed; packaging cannot change entry/runtime")
    seen=set()
    counts={}
    for folder in sorted((actual/"Form").iterdir()):
        name=folder.name
        target=expected/"Form"/name
        obj_id=load(folder/"Form.id.json")["uuid"]
        UUID(obj_id)
        demand(obj_id not in seen and obj_id in refs[2:], f"{name}: duplicate or unregistered UUID")
        seen.add(obj_id)
        demand([obj_id,obj_id,"1",[FORM_CLASS,q(name)]] in copies, f"{name}: no copy-info mapping")
        form=normal_form(folder/"Form.json")
        demand(form==normal_form(target/"Form.json") and form["Тип формы"]=="0"
               and form["name"]==name, f"{name}: changed form record or layout/bindings")
        elem=normal_elements(folder/"Form.elem.json")
        demand(elem==normal_elements(target/"Form.elem.json"), f"{name}: changed decoded control record")
        demand(elem["props"][0]["raw"][5]==['"Pattern"',['"#"',obj[1]]], f"{name}: invalid owner type")
        code=bsl(folder/"Form.obj.bsl")
        demand(code==bsl(target/"Form.obj.bsl"), f"{name}: BSL bytes changed beyond BOM/newlines")
        handlers=set(re.findall(r"(?im)^[ \t]*(?:Асинх +)?Процедура +(\w+)\s*\(",code))
        buttons=[n for n in elem["tree"] if n["type"]=="Button"]
        for n in buttons:
            handler=elem["data"][f"{n['page']}/{n['name']}"]["raw"][2][2][1][2][1]
            demand(handler.strip('"') in handlers, f"{name}: no such button handler {handler}")
        bindings=form["form"][0][0][2][3]
        props={p["id"]:p["name"] for p in elem["props"]}
        ids={e["id"]:e for e in elem["data"].values() if isinstance(e,dict) and "id" in e}
        demand(int(bindings[0])==len(bindings)-1, f"{name}: invalid attribute bindings count")
        for i,binding in bindings[1:]:
            demand(ids[i].get("prop")==props[binding[1][0]], f"{name}: wrong attribute binding {i}")
        tables=[n for n in elem["tree"] if n["type"]=="Table"]
        counts[name]={"uuid":obj_id,"buttons":len(buttons),"tables":len(tables),"bound_attributes":len(bindings)-1}
        if name==MAIN:
            # Main may invoke the local draft editor only; both confirmation
            # forms are packaged without a live command-dispatch callsite.
            known_launch = f'ОбработкаОбъект.ПолучитьФорму("{EDITOR}", ЭтаФорма, Новый УникальныйИдентификатор)'
            has_editor = EDITOR in code
            acceptable = not has_editor or (code.count(known_launch)==1
                and code.count(EDITOR)==1 and "Процедура ОткрытьЛокальныеПравилаMCP(" in code)
            demand(obj_id==obj[4] and acceptable and not any(h in code for h in REVIEW_NAMES | {SERVER_FORM}),
                   "Helper activation was wired into production module")
        if name==EDITOR:
            demand(len(buttons)==8 and len(tables)==2, "Editor is not the complete reviewed slice")
            demand("ИнициализацияПрофиляMCP() Экспорт" in code, "Missing single-shot editor init")
        if name in REVIEW_NAMES:
            demand(len(buttons)==2 and "Закрыть(Разрешено)" in code, "Dialog lost explicit decision")
        if name==SERVER_FORM:
            demand(len(buttons)==32 and len(bindings)-1==10, "Server profile source controls missing")
            demand(all(method not in code for method in ("ОФПровайдер.ЗапуститьСерверMCP",
                "ОФПровайдер.ОстановитьСерверMCP","ОФПровайдер.СохранитьНастройки")),
                "Ordinary server profile is read-only in this QA artifact")
    demand(seen==set(refs[2:]), "Owner lists a missing or foreign form")
    return counts

def compose(output, profile_repo):
    demand(git(REPO,"rev-parse","HEAD")==BASE, "This packaging candidate is reviewed only against 20496dc")
    # Refuse to use local edits to runtime files. Patches are restricted to new harness/form sources.
    subprocess.run(["git","-C",str(REPO),"diff","--quiet","HEAD","--",
                    "ordinary-form/source","ordinary-form/build.py",
                    "ordinary-form/remote_client_build.py","ordinary-form/prototypes/embedded","1c","build"],check=True)
    validate_output(output)
    from v8unpack.v8unpack import extract
    from build_embedded_candidate import main as base_build
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        base=tmp/"base.epf"
        base_build(base,remote=True)
        reference=tmp/"reference"; versioned=tmp/"published_source"
        extract(str(base),str(reference),**OPTIONS)
        extract(str(REPO/"build/ROCTDOWN_Ordinary_Remote_Test_x64.epf"),str(versioned),**OPTIONS)
        demand(files_hash(reference)==files_hash(versioned), "Rebuild differs from the exact 20496dc checked-in EPF source")
        pack_checked_forms(reference,profile_repo,output)

def validate_output(output, *, expected_name=OUTPUT_NAME):
    demand(output.name==expected_name and not output.resolve().is_relative_to(REPO.resolve()),
           f"Output must be outside checkout and named {expected_name}")
    demand(not output.exists(), "Refusing to overwrite an existing artifact")


def pack_checked_forms(reference, profile_repo, output, *, expected_owner=OWNER, expected_name=OUTPUT_NAME):
    """Add helper forms ONLY after the owning builder has verified its baseline."""
    validate_output(output,expected_name=expected_name)
    sys.path[0:0] = [str(REPO/"ordinary-form"),str(REPO/"ordinary-form/review-dialogs"),
                     str(REPO/"ordinary-form/prototypes/anonymization-editor"),
                     str(REPO/"ordinary-form/prototypes/server-ordinary")]
    from v8unpack.v8unpack import build,extract
    from v8unpack import v8unpack
    from build_ordinary_editor import main as editor_build
    demand(v8unpack.__version__=="1.2.13", "Expected pinned v8unpack 1.2.13")
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        editor=tmp/"editor"; editor_build(profile_repo,tmp/"editor.epf",editor)
        tree=tmp/"tree"
        shutil.copytree(reference,tree)
        add_forms(tree,editor)
        artifact=tmp/"pass-1"/OUTPUT_NAME
        artifact2=tmp/"pass-2"/OUTPUT_NAME
        # Pin container timestamps and derive only autogenerated version markers
        # from input bytes; processing, type and form IDs are not touched.
        # v8unpack writes fresh uuid4 values into these markers otherwise.
        from v8unpack.MetaObject import MetaObject
        input_digest=sha256(json.dumps(files_hash(tree),sort_keys=True).encode()).hexdigest()
        def encode_versions(cls, file_list):
            unique=sorted(file_list)
            demand(len(unique)==len(set(unique)), "Duplicate entry in versions manifest")
            names=[""]+unique
            return [["1",str(len(names)),*[v for name in names
                     for v in (q(name),str(uuid5(NAMESPACE_URL,"roctdown-packaging-qa:"+input_digest+":"+name)))]]]
        with patch("v8unpack.container_doc.epoch2int",lambda _:STAMP), \
             patch.object(MetaObject,"encode_versions",classmethod(encode_versions)):
            build(str(tree),str(artifact),**OPTIONS)
            build(str(tree),str(artifact2),**OPTIONS)
        data=artifact.read_bytes()
        demand(data==artifact2.read_bytes(), "Two independent deterministic packing passes differed")
        actual=tmp/"actual"; extract(str(artifact),str(actual),**OPTIONS)
        result=check_roundtrip(tree,actual,reference,expected_owner=expected_owner)
        output.parent.mkdir(exist_ok=True,parents=True)
        with output.open("xb") as f: f.write(data)
        # ZIP users have no .git; report the flavor without attributing it to a fake commit.
        try:
            revision = subprocess.check_output(["git","-C",str(REPO),"rev-parse","HEAD"],stderr=subprocess.DEVNULL).decode().strip()
        except (OSError,subprocess.CalledProcessError):
            revision = "source archive (use pinned download commit)"
        print(json.dumps({"base":revision,"sha256":sha256(data).hexdigest(),"size":len(data),
                          "baseline_main_module_sha256":sha256((reference/"Form"/MAIN/"Form.obj.bsl").read_bytes()).hexdigest(),
                          "bit_identical_pack_passes":2,"original_main_and_native_template":"unchanged",
                          "runtime_verified":False,"forms":result},ensure_ascii=False,indent=2))

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--profile-repo",type=Path,required=True,help="Repository containing the editor's pinned public-defaults commit 390920d5")
    p.add_argument("output",type=Path)
    a=p.parse_args()
    compose(a.output.resolve(),a.profile_repo.resolve())
