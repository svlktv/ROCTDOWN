"""Adds ordinary forms to a v8unpack source tree; no network or data operations.
Uses the fork's MIT-attributed form record helpers. See ordinary-form/NOTICE.
"""
from copy import deepcopy
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

PAGE = "Основная"
ANON = "ФормаПодтверждениеАнонимизации"
REVIEW = "ФормаПодтверждения"
CHOICES = [("КнопкаОтклонить", "Отклонить", "Отклонить"),
           ("КнопкаРазрешить", "Разрешить", "Разрешить")]
# field name, property, caption, field rectangle
SPECS = {
    ANON: ("Подтверждение анонимизации", [
        ("ПолеТекстЗапроса", "ТекстЗапроса", "Запрос", [12,26,628,70]),
        ("ПолеОригинал", "ОригиналТекст", "Исходные данные", [12,99,315,285]),
        ("ПолеАнонимизированный", "АнонимизированныйТекст", "Анонимизированные данные", [325,99,628,285])]),
    REVIEW: ("Подтверждение опасной операции", [
        ("ПолеОпасныеСлова", "ОпасныеСлова", "Найденные опасные ключевые слова:", [12,53,628,88]),
        ("ПолеКод", "Код", "Код для выполнения:", [12,119,628,285])]),
}
def q(text):
    return '"' + text.replace('"','""') + '"'
def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
def write(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
def renamed(e, old, new):
    node = next(n for n in e['tree'] if n['name']==old)
    node['name'] = new
    d=e['data'].pop(f'{PAGE}/{old}')
    d['raw'][4][1]=q(new)
    e['data'][f'{PAGE}/{new}']=d
    return d['raw']
def build_controls(template, fields, buttons, warning=None):
    from source.field import add_field_label, add_string_field
    from source.layout import local, wire
    e=deepcopy(template)
    button0=next(r for r in e['tree'] if r['type']=='Button')
    br=deepcopy(e['data'][PAGE+'/'+button0['name']]['raw'])
    e['data']={k:v for k,v in e['data'].items() if k in [PAGE,'-pages-']}
    e['tree']=[]; e['props']=e['props'][:1]
    controls=[]
    for i,(name,caption,action) in enumerate(buttons,2):
        r=deepcopy(br); r[1]=str(i); r[2][1][2]=wire(local(caption))
        r[2][2][1][2][1]=q(action); r[4][1]=q(name)
        r[3][1:5]= ['12','304','158','331'] if i==2 else ['176','304','405','331']
        e['tree'].append(dict(name=name,type="Button",page=PAGE))
        e['data'][PAGE+'/'+name]=dict(id=str(i),ver="27",page=PAGE,raw=r)
    for i,(name,prop,caption,rect) in enumerate(fields):
        eid,pid,lid=str(4+i),str(2+i),str(10+i)
        add_string_field(e,PAGE,eid,pid,prop,rect[1])
        add_field_label(e,PAGE,prop,lid,caption,caption,rect[1]-19)
        e['data'][PAGE+'/'+prop+'Label']['raw'][3][1:5]=[str(n) for n in (rect[0],rect[1]-19,rect[2],rect[1]-2)]
        if warning and i==0:
            tmp=deepcopy(e['data'][PAGE+'/'+prop+'Label'])
            tmp['id']='14'; tmp['raw'][1]='14'; tmp['raw'][2][1][2]=wire(local(warning))
            tmp['raw'][3][1:5]=['12','7','628','31']; tmp['raw'][4][1]=q("ДекорацияПредупреждение")
            e['tree'].append(dict(name="ДекорацияПредупреждение",type="Label",page=PAGE))
            e['data'][PAGE+'/ДекорацияПредупреждение']=tmp
        raw=renamed(e,prop+'Field',name); raw[3][1:5]=list(map(str,rect))
        controls.append([eid,["1",[pid]]])
    return e, controls
def make_form(tree, original, form_id, name, title, fields, buttons, module, warning=None):
    from source.layout import local, wire
    folder=tree/'Form'/name; folder.mkdir(exist_ok=True)
    f=load(original/'Form.json'); old=f['name']
    # Layout, common dimensions and serialized binding map for ordinary 0–27.
    lay=f['form'][0][0]; lay[1][1][0]=wire(local(title))
    lay[1][3:5]=['640','342']; lay[1][11:13]=['640','342']
    els,bindings=build_controls(load(original/'Form.elem.json'),fields,buttons,warning)
    lay[2][1]=str(2+len(bindings)); lay[2][3]=[str(len(bindings)),*bindings]
    f['name']=name; f['name2']={'ru':title}
    record=f['header'][0][1][1][1][1]; record[1][2]=form_id
    record[2]=q(name); record[3]=['1',q('ru'),q(title)]
    write(folder/'Form.json',f); write(folder/'Form.id.json',{'uuid':form_id})
    write(folder/'Form.elem.json',els)
    (folder/'Form.obj.bsl').write_text(module,encoding='utf-8')
def install(tree):
    """Call after main ordinary form layout is written, before EPF packaging."""
    root=tree/'ExternalDataProcessor.json'; meta=load(root)
    original=tree/'Form'/'ОсновнаяФорма'
    h=meta['header'][0][3][1]
    refs=h[5]; copies=meta['copyinfo'][0][1]
    if len(refs)<3 or refs[0]!="d5b0e5ed-256d-401c-9c36-f630cafd8a62":
        raise ValueError('Unrecognized form list; not altering source tree')
    for name,(title,fields) in SPECS.items():
        fid=str(uuid5(NAMESPACE_URL,'https://github.com/svlktv/ROCTDOWN/ordinary-review/'+name))
        if fid in refs or (tree/'Form'/name).exists():raise ValueError('duplicate dialog')
        warning='Код содержит потенциально опасные операции!' if name==REVIEW else None
        make_form(tree,original,fid,name,title,fields,CHOICES,(Path(__file__).parent/(name+'.bsl')).read_text(),warning)
        refs.append(fid); refs[1]=str(int(refs[1])+1)
        copies.append([fid,fid,'1',[refs[0],q(name)]]); copies[0]=str(int(copies[0])+1)
    write(root,meta)
