"""Opt-in install_server(tree): adds an ordinary, non-activating headless-profile form.
Inputs v8unpack 1.2.13 and exact public managed-form inventory.
Standalone build wraps the four-form QA, leaves all other decoded records untouched.
"""
import argparse, hashlib, json, re, shutil, subprocess, sys, tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

HERE=Path(__file__).resolve().parent
NAME="ФормаУправленияСервером"
MAIN="ОсновнаяФорма"
ID=str(uuid5(NAMESPACE_URL,"https://github.com/svlktv/ROCTDOWN/ordinary-review/"+NAME))
BASE="20496dc613241361fa91db7437f5f0a3e7b2d3a0"
BASE_HASH="7d4122f76ca5e6b87a29b450c5a5811efec5393e433bcc0a52193b83f1341852"
FOUR_HASH="c9657c625fffd3df39d87afb842a1b7fc6e1208f8657fbc51e7f0b307ab7198f"
STAMP=637134336000000000
FORM_CLASS="d5b0e5ed-256d-401c-9c36-f630cafd8a62"
OPTS=dict(processes=1,options={"auto_include":False})
TITLE="ROCTDOWN · MCP на сервере 1С · QA"
# Human-readable captions; each native control retains the original XML name.
LABELS=dict(zip(
"""КнопкаЗапустить КнопкаОстановить КнопкаСохранить КнопкаЗагрузить КнопкаПодготовить
ПолеРежимПодключения ПолеАдресПрокси ПолеКаналПрокси КнопкаСгенерироватьКанал НадписьНастройкиПрокси ПолеАдресПривязки РазделительАдресаПорта ПолеПортСервера КнопкаОбновитьАдресаСервера ПолеТокенСервера КнопкаСгенерироватьТокен
ПолеФорматОтвета ПолеДобавлятьИнформациюОБазе ПолеРежимПодключенияКомпонент ПолеПараллельноеВыполнение
ПолеИнструментExecuteQuery ПолеИнструментGetEventLog ПолеИнструментFindReferences ПолеИнструментExecuteCode ПолеИнструментGetObjectByLink ПолеИнструментGetAccessRights ПолеИнструментGetMetadata ПолеИнструментGetLinkOfObject ПолеИнструментGetBslSyntaxHelp
ПолеРазрешитьЗапись ПолеРазрешитьПривилегированный
ПолеАнонимизация ПолеАгрессивнаяАнонимизация ПолеДеанонимизацияЧерезAPI ПолеСводкаАнонимизации ПолеСравнениеАнонимизации КнопкаКопироватьПравила
ПолеЗапускатьПоРасписанию КнопкаНастроитьРасписание ПолеПредставлениеРасписания ПолеСтатусСервера КнопкаОбновить ПолеЖурналСобытий КнопкаОчиститьЖурнал""".split(),
"""Запустить · нужна проверка БСП|Остановить · нужна проверка БСП|Сохранить черновик|Перечитать профиль|Проверить компоненты · недоступно
|Транспорт|Адрес HTTPS-прокси|Канал|Новый учебный канал|Параметры внешнего прокси|Адрес привязки|Параметры привязки|Порт|Адреса сервера · недоступно|Токен · не отображается|Новый токен · недоступно
|Формат ответа|Сведения о базе|Подключение компонент|Параллельное выполнение
|Чтение запросом|Журнал регистрации|Поиск ссылок|Выполнение BSL|Объект по ссылке|Права доступа|Метаданные|Ссылка на объект|Справка BSL
|Запись в базу|Привилегированный режим
|Анонимизация|Агрессивный режим|Деанонимизация по API|Сводка правил|Сравнение с клиентом|Копировать учебные правила
|Запуск по расписанию|Учебное расписание…|Представление расписания|Состояние сервера|Обновить состояние|Журнал событий|Очистить видимый журнал""".replace("\n","").split("|")))
OVERRIDE={"КнопкаЗапустить":"ОФСообщитьНедоступность","КнопкаОстановить":"ОФСообщитьНедоступность",
 "КнопкаПодготовить":"ОФСообщитьНедоступность","КнопкаОбновитьАдресаСервера":"ОФСообщитьНедоступность",
 "КнопкаСгенерироватьТокен":"ОФСообщитьНедоступность","КнопкаСохранить":"ОФКнопкаСохранить",
 "КнопкаЗагрузить":"ОФКнопкаПеречитать","КнопкаОбновить":"ОФКнопкаОбновить"}
IMMUTABLE={"ПолеРазрешитьЗапись","ПолеРазрешитьПривилегированный","ПолеИнструментExecuteCode",
           "ПолеДеанонимизацияЧерезAPI","ПолеДобавлятьИнформациюОБазе"}
INPUT={"ПолеАдресПрокси","ПолеКаналПрокси","ПолеАдресПривязки","ПолеПортСервера"}
COLUMNS=[
"""ПолеРежимПодключения НадписьНастройкиПрокси ПолеАдресПрокси ПолеКаналПрокси КнопкаСгенерироватьКанал
РазделительАдресаПорта ПолеАдресПривязки ПолеПортСервера КнопкаОбновитьАдресаСервера
ПолеТокенСервера КнопкаСгенерироватьТокен ПолеФорматОтвета ПолеРежимПодключенияКомпонент
ПолеПараллельноеВыполнение ПолеДобавлятьИнформациюОБазе""".split(),
"""ПолеИнструментGetMetadata ПолеИнструментExecuteQuery ПолеИнструментGetEventLog ПолеИнструментFindReferences
ПолеИнструментGetObjectByLink ПолеИнструментGetLinkOfObject ПолеИнструментGetAccessRights ПолеИнструментGetBslSyntaxHelp
ПолеИнструментExecuteCode ПолеРазрешитьЗапись ПолеРазрешитьПривилегированный ПолеАнонимизация
ПолеАгрессивнаяАнонимизация ПолеДеанонимизацияЧерезAPI ПолеСводкаАнонимизации ПолеСравнениеАнонимизации КнопкаКопироватьПравила""".split(),
"""ПолеСтатусСервера КнопкаОбновить КнопкаЗагрузить КнопкаСохранить КнопкаПодготовить КнопкаЗапустить КнопкаОстановить
ПолеЗапускатьПоРасписанию КнопкаНастроитьРасписание ПолеПредставлениеРасписания КнопкаОчиститьЖурнал""".split()
]
TOGGLES={"CheckBoxField","RadioButtonField"}

def check(c,msg):
    if not c: raise ValueError(msg)
def read(p): return json.loads(p.read_text(encoding="utf-8-sig"))
def w(p,o): p.write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding="utf-8")
def s(p): return p.read_text(encoding="utf-8-sig").strip()
def q(t): return '"'+t.replace('"','""')+'"'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def hashes(root): return {str(p.relative_to(root)):sha(p) for p in root.rglob("*") if p.is_file()}
def findcode(code):
    return set(re.findall(r"(?mi)^(?:Процедура|Функция)\s+(ОФ\w+)\(",code))
def strip_bodies(text, names):
    for name in names:
        text,n=re.subn(r"(?ms)^Процедура "+name+r"\(.*?^КонецПроцедуры\n?", "", text)
        check(n==1,"missing reviewed writer "+name)
    return text

def checked_bsl(widgets, fixture=False):
    mode=[x for x in widgets if x["kind"] in TOGGLES]
    a=s(HERE/"OrdinaryServerController.bsl")
    # Headless writers omitted in this packaging QA profile. Only original read APIs remain.
    a=strip_bodies(a,["ОФПроверитьПрофиль","ОФСохранитьСервер","ОФЗапуститьСервер","ОФОстановитьСервер"])
    a=a.replace("СсылкаРегистрации, ПроверенЗапуск = Ложь","СсылкаРегистрации")
    a=a.replace("    ОФЗапускПроверен = ПроверенЗапуск;","    ОФЗапускПроверен = Ложь;")
    a=a.replace("    Если ОФРегистрация <> Неопределено Тогда", "    Если ОФУчебный = Истина Тогда ВызватьИсключение \"Учебная форма не читает регистрацию.\"; КонецЕсли;\n    Если ОФРегистрация <> Неопределено Тогда",1)
    a=a.replace("Текущее.token, Текущее.settings", '\"\", Текущее.settings')
    a=a.replace("        ОФПоток = Порция.stream_id; ОФПозиция = Порция.cursor;", "        ОФПоток = Порция.stream_id; ОФПозиция = Порция.cursor;\n        ОФУстановитьКнопки();",1)
    b=s(HERE/"ServerFormBindings.bsl")
    b=b.replace("ПортСервера = Профиль.port;",'ПортСервера = Формат(Профиль.port, "ЧГ=0");')
    b=b.replace("ТокенСервера = Профиль.token;",'ТокенСервера = "Не отображается";')
    b=b.replace('ПортСервера, АдресПривязки, ТокенСервера, Настройки', 'Число(ПортСервера), АдресПривязки, "", Настройки')
    b=b.replace('    СводкаАнонимизации = "Точных правил: " + Строка(ОФТочныеПравила.Количество()) + "; Regex: " + Строка(ОФРегексПравила.Количество());','    ОФОбновитьСводку();\n    ОФУстановитьКнопки();')
    b=b.replace('    ПредставлениеРасписания = ?', '    Если ОФУчебный = Истина И ТипЗнч(ОФРедактируемоеРасписание) = Тип("Структура") Тогда\n        ПредставлениеРасписания = "Учебное · ежедневно " + ОФРедактируемоеРасписание.time;\n    Иначе\n    ПредставлениеРасписания = ?')
    b=b.replace('    ОФОбновитьСводку();','    КонецЕсли;\n    ОФОбновитьСводку();',1)
    ui=s(HERE/"ServerUI.bsl")
    parts=[]
    calls=["Процедура ОФУстановитьКнопки()",
           "    Учебная = ОФУчебный = Истина;",
           "    Чтение = ОФРегистрация <> Неопределено;"]
    declared=[]
    for c in mode:
        attr=c["attribute"];name=c["name"];id="ОФИзменить"+name
        declared.append(attr)
        if c["kind"]=="CheckBoxField": expr='?('+attr+', "да", "нет")'; swap='Не '+attr
        elif attr=="РежимПодключения": expr='?('+attr+' = 0, "прокси", "встроенный")';swap='?(РежимПодключения = 0, 1, 0)'
        elif attr=="ФорматОтвета": expr='?('+attr+' = 0, "JSON", "TOON")';swap='?(ФорматОтвета = 0, 1, 0)'
        else: expr='?('+attr+' = "isolated", "изолированно", "неизолированно")';swap='?(РежимПодключенияКомпонент = "isolated", "not_isolated", "isolated")'
        calls.append(f'    ЭлементыФормы.{name}.Заголовок = {q(LABELS[name]+": ")} + {expr};')
        calls.append(f'    ЭлементыФормы.{name}.Доступность = '+("Ложь;" if name in IMMUTABLE else "Учебная;"))
        if name in IMMUTABLE: swap=attr
        parts.append(f'Процедура {id}(Кнопка)\n    Если ОФУчебный <> Истина Тогда Возврат; КонецЕсли;\n    {attr} = {swap};\n    ОФУстановитьКнопки();\nКонецПроцедуры')
    for c in widgets:
        name=c["name"]
        if c["kind"]=="Button":
            st="Ложь" if (OVERRIDE.get(name)=="ОФСообщитьНедоступность") else "Учебная"
            if name in {"КнопкаЗагрузить","КнопкаОбновить","КнопкаОчиститьЖурнал"}:st="Учебная Или Чтение"
            if name=="КнопкаНастроитьРасписание":st="Учебная И ЗапускатьПоРасписанию"
            calls.append(f'    ЭлементыФормы.{name}.Доступность = {st};')
        if c["kind"]=="InputField":
            calls.append(f'    ЭлементыФормы.{name}.ТолькоПросмотр = '+("Не Учебная;" if name in INPUT else "Истина;"))
    calls.append("КонецПроцедуры")
    header="Перем "+", ".join(declared)+";"
    # Move all module variable declarations ahead of any procedures (BSL syntax).
    all_code="\n\n".join([header,a,b,ui,*parts,"\n".join(calls)])
    declarations=re.findall(r"(?mi)^Перем [^\n]+;",all_code)
    all_code="\n".join(declarations)+"\n\n"+re.sub(r"(?mi)^Перем [^\n]+;\n?", "",all_code)
    all_code+="\n\n"
    for attr in declared:
        init=('0' if attr=="ФорматОтвета" else ('1' if attr=="РежимПодключения" else ('"isolated"' if attr=="РежимПодключенияКомпонент" else "Ложь")))
        all_code+=f"{attr} = {init};\n"
    all_code+='СтатусСервера = "Не открыта проверенная регистрация.";\nОФУчебный = Ложь;\nОФУстановитьКнопки();\n'
    if fixture: all_code+='ОФПодготовитьУчебныйПросмотр();\n'
    # Installed module strictly read-only vis-à-vis infobase, no start/stop/network/eval.
    check(not re.search(r"\.(?:ЗапуститьСерверMCP|ОстановитьСерверMCP|СохранитьНастройкиФормыСервераMCP|Записать)\(|(?:Выполнить|Вычислить|УстановитьПривилегированныйРежим|НачатьТранзакцию)\(|HTTPСоединение",all_code), "unsafe route")
    return all_code

def build_form(root, folder, widget_source, *, fixture=False):
    from source.layout import local, wire
    from source.field import add_field_label, add_string_field
    original=root/"Form"/MAIN
    f=read(original/"Form.json"); e=read(original/"Form.elem.json")
    page=e["tree"][0]["page"]
    button=deepcopy(next(r["raw"] for r in e["data"].values() if isinstance(r,dict) and r.get("raw",[None])[0]=="6ff79819-710e-4145-97cd-1618da79e3e2"))
    e["data"]={k:v for k,v in e["data"].items() if k in (page,"-pages-")}
    e["tree"]=[]; e["props"]=e["props"][:1]
    incoming=read(widget_source)["widgets"]
    ref={a["name"]:a for a in incoming}
    order=[x for c in COLUMNS for x in c]+["ПолеЖурналСобытий"]
    check(len(order)==len(ref)==44 and set(order)==set(ref)==set(LABELS),"upstream widget coverage mismatch")
    bindings=[]
    def record(name,typ,raw,i):
        e["tree"].append(dict(name=name,type=typ,page=page))
        e["data"][f"{page}/{name}"]=dict(id=str(i),ver=27,page=page,raw=raw)
    def rect(raw,x1,y1,x2,y2):
        raw[3][1:5]=list(map(str,(x1,y1,x2,y2)))
    def label(name,caption,x1,y1,x2,y2,temp,i):
        d=e["data"][f"{page}/{temp}"]
        raw=deepcopy(d["raw"]); raw[1]=str(i);raw[4][1]=q(name)
        raw[2][1][2]=wire(local(caption))
        rect(raw,x1,y1,x2,y2); record(name,"Label",raw,i)
    next_id=2
    # Field helper requires a button as basis; keep the first real button first in tree.
    def place_button(name,action,x,y,title):
        nonlocal next_id
        raw=deepcopy(button);raw[1]=str(next_id);raw[4][1]=q(name)
        raw[2][1][2]=wire(local(title));raw[2][2][1][2][1]=q(action)
        rect(raw,x,y,x+275,y+23);record(name,"Button",raw,next_id);next_id+=1
    place_button("КнопкаОбновить","ОФКнопкаОбновить",596,55,LABELS["КнопкаОбновить"])
    def field(name,attribute,caption,x,y,width=275):
        nonlocal next_id
        eid,lid=str(next_id),str(next_id+1);next_id+=2
        pid=str(2+len(bindings))
        add_string_field(e,page,eid,pid,attribute,y+15);add_field_label(e,page,attribute,lid,caption,caption,y)
        internal=attribute+"Field"; item=e["data"].pop(f"{page}/{internal}")
        item["raw"][4][1]=q(name)
        next(n for n in e["tree"] if n["name"]==internal)["name"]=name
        e["data"][f"{page}/{name}"]=item
        rect(item["raw"],x,y+16,x+width,y+35)
        rect(e["data"][f"{page}/{attribute}Label"]["raw"],x,y,x+width,y+15)
        bindings.append([eid,["1",[pid]]])
    pending_labels=[]
    for col,group in enumerate(COLUMNS):
        x=14+291*col; y=16
        for name in group:
            data=ref[name]; typ=data["kind"]
            if name=="КнопкаОбновить":
                y=85
                continue
            if typ=="InputField":
                field(name,data["attribute"],LABELS[name],x,y)
                y+=40
            elif typ=="LabelDecoration":
                pending_labels.append((name,LABELS[name],x,y,x+275,y+19)); y+=21
            else:
                action=("ОФИзменить"+name if typ in TOGGLES else OVERRIDE.get(name,data["binding"]))
                place_button(name,action,x,y,LABELS[name])
                y+=27
        check(y<562,(col,y))
    field("ПолеЖурналСобытий","ЖурналСобытий",LABELS["ПолеЖурналСобытий"],14,528,857)
    for name,title,x,y,x2,y2 in pending_labels:
        label(name,title,x,y,x2,y2,"СтатусСервераLabel",next_id);next_id+=1
    lay=f["form"][0][0]
    lay[1][1][0]=wire(local(TITLE))
    lay[1][3:5]=["890","575"];lay[1][11:13]=["890","575"]
    lay[2][1]=str(len(bindings)+2);lay[2][3]=[str(len(bindings)),*bindings]
    if fixture: fid=read(original/"Form.id.json")["uuid"]; new_name=MAIN
    else: fid=ID; new_name=NAME
    f["name"]=new_name;f["name2"]={"ru":TITLE}
    nr=f["header"][0][1][1][1][1]
    nr[1][2]=fid;nr[2]=q(new_name);nr[3]=["1",q("ru"),q(TITLE)]
    folder.mkdir(exist_ok=True)
    w(folder/"Form.id.json",{"uuid":fid});w(folder/"Form.json",f);w(folder/"Form.elem.json",e)
    (folder/"Form.obj.bsl").write_text(checked_bsl(incoming,fixture)+"\n",encoding="utf-8")

def install_server(root):
    root=Path(root); p=root/"ExternalDataProcessor.json"; owner=read(p)
    body=owner["header"][0][3][1]; refs=body[5]; copies=owner["copyinfo"][0][1]
    f=root/"Form"/NAME
    check(refs[0]==FORM_CLASS and int(refs[1])==len(refs)-2 and int(copies[0])==len(copies)-1,"unexpected owner")
    check(ID not in refs and not f.exists(),"server form already installed")
    build_form(root,f,HERE/"server-fields.json")
    refs.append(ID);refs[1]=str(len(refs)-2)
    copies.append([ID,ID,"1",[FORM_CLASS,q(NAME)]]); copies[0]=str(len(copies)-1)
    w(p,owner)

def build_repro(tree,dst):
    from v8unpack.v8unpack import build
    from v8unpack.MetaObject import MetaObject
    frozen=hashlib.sha256(json.dumps(hashes(tree),sort_keys=True).encode()).hexdigest()
    def versions(cls,files):
        names=["",*sorted(files)]
        check(len(names)==len(set(names)),"duplicate version entries")
        return [["1",str(len(names)),*[v for name in names for v in (q(name),str(uuid5(NAMESPACE_URL,"roctdown-server-qa:"+frozen+":"+name)))]]]
    with patch("v8unpack.container_doc.epoch2int",lambda _:STAMP),patch.object(MetaObject,"encode_versions",classmethod(versions)):
        build(str(tree),str(dst),**OPTS)

def verify(expected, actual, folder_name):
    t=expected/"Form"/folder_name;a=actual/"Form"/folder_name
    source=read(t/"Form.id.json"); got=read(a/"Form.id.json")
    check(source==got,"changed form id")
    f=read(a/"Form.json")
    expected_form=read(t/"Form.json")
    for item in (f,expected_form): item["header"][0][1][1][1][1][1][2]=got["uuid"]
    check(f==expected_form and f["Тип формы"]=="0","not exact ordinary form")
    el=read(a/"Form.elem.json");ex=read(t/"Form.elem.json")
    for x in (el,ex):
        for d in x["data"].values():
            if isinstance(d,dict) and "ver" in d: d["ver"]=int(d["ver"])
    check(el==ex and s(a/"Form.obj.bsl")==s(t/"Form.obj.bsl"),"fields, actions or bytes changed")
    handlers=findcode(s(a/"Form.obj.bsl"))
    attrs={p["id"]:p["name"] for p in el["props"]}
    controls={n["name"]:n for n in el["tree"]}
    ids={b["id"]:b for b in el["data"].values() if isinstance(b,dict) and "id" in b}
    records=read(HERE/"server-fields.json")["widgets"]
    check(len(ids)==len(controls),"duplicate ordinary records")
    for rec in records:
        n=controls[rec["name"]]
        d=el["data"][n["page"]+"/"+n["name"]]
        if n["type"]=="Button":
            check(d["raw"][2][2][1][2][1].strip('"') in handlers,"missing action")
        if rec["kind"]=="InputField":
            check(d["prop"]==rec["attribute"],"wrong attribute")
    bm=f["form"][0][0][2][3]
    check(int(bm[0])==len(bm)-1==10 and all(ids[i]["prop"]==attrs[b[1][0]] for i,b in bm[1:]),"wrong binding")
    return {"ordinary":True,"buttons":sum(n["type"]=="Button" for n in controls.values()),"upstream_controls":len(records),"bound_fields":len(bm)-1}

def main(repo,multiform,output,fixture):
    from v8unpack.v8unpack import extract
    sys.path.insert(0,str(repo/"ordinary-form"))
    from source.layout import write_source
    check(sha(multiform)==FOUR_HASH,"unreviewed four-form QA package")
    check(not output.exists() and not output.resolve().is_relative_to(repo.resolve()),"use a new path outside checkout")
    if fixture: check(not fixture.exists() and not fixture.resolve().is_relative_to(repo.resolve()),"use a new fixture path outside checkout")
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        base=tmp/"base.epf";base.write_bytes(subprocess.check_output(["git","-C",str(repo),"show",BASE+":build/ROCTDOWN_Ordinary_Remote_Test_x64.epf"]))
        check(sha(base)==BASE_HASH,"pinned base artifact changed")
        orig=tmp/"orig";four=tmp/"four"
        extract(str(base),str(orig),**OPTS)
        extract(str(multiform),str(four),**OPTS)
        check(hashes(orig/"Form"/MAIN)==hashes(four/"Form"/MAIN) and hashes(orig/"Template")==hashes(four/"Template"),"reference differs from exact 20496dc")
        tree=tmp/"tree";shutil.copytree(four,tree)
        install_server(tree)
        first=tmp/"first.epf";second=tmp/"second.epf"
        build_repro(tree,first);build_repro(tree,second)
        check(sha(first)==sha(second),"reproducible packaging failed")
        actual=tmp/"actual";extract(str(first),str(actual),**OPTS)
        check(len(list((actual/"Form").iterdir()))==5 and hashes(actual/"Template")==hashes(orig/"Template"),"template/forms count changed")
        for prior in (four/"Form").iterdir():check(hashes(prior)==hashes(actual/"Form"/prior.name),"another form changed")
        check(read(tree/"ExternalDataProcessor.json")==read(actual/"ExternalDataProcessor.json"),"owner record changed on roundtrip")
        count=verify(tree,actual,NAME)
        if fixture:
            raw_fixture=write_source(tmp/"fixture")
            empty=tmp/"fixture-shape.epf";build_repro(raw_fixture,empty)
            ft=tmp/"fixture-decoded";extract(str(empty),str(ft),**OPTS)
            fo=ft/"ExternalDataProcessor.json";metadata=read(fo)
            old_name=metadata["name"];new_name="ROCTDOWNServerProfileQA"
            metadata["name"]=new_name;metadata["header"][0][3][1][1][3][1][2]=q(new_name)
            metadata["copyinfo"][0][1][2][-1][-1]=q(new_name);w(fo,metadata)
            build_form(ft,ft/"Form"/MAIN,HERE/"server-fields.json",fixture=True)
            # Unique global identity, no collision with project or ordinary-proxy-only processor.
            for fp in ft.rglob("*.json"):
                contents=fp.read_text()
                for i in range(5):
                    a=str(uuid5(NAMESPACE_URL,"https://github.com/svlktv/1c-mcp-toolkit/ordinary/"+str(i)))
                    contents=contents.replace(a,str(uuid5(NAMESPACE_URL,"https://github.com/svlktv/ROCTDOWN/server-profile-qa/"+str(i))))
                fp.write_text(contents,encoding="utf-8")
            probe=tmp/"fixture.epf";build_repro(ft,probe)
            readprobe=tmp/"readprobe";extract(str(probe),str(readprobe),**OPTS);verify(ft,readprobe,MAIN)
            fixture.write_bytes(probe.read_bytes())
        output.write_bytes(first.read_bytes())
        print(json.dumps({"base":BASE,"output":str(output),"sha256":sha(output),"roundtrip":count,
                          "unchanged":"main + 3 dialogs/editor + template", "fixture":str(fixture),"fixture_sha256":sha(fixture) if fixture else None,
                          "run_1c":False},ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--multiform",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--fixture",type=Path);a=p.parse_args()
    main(a.repo.resolve(),a.multiform.resolve(),a.output.resolve(),a.fixture.resolve() if a.fixture else None)
