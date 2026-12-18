"""Build and independently extract the synthetic UI fixture; not a production EPF."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib, json, os, sys, tempfile
from dialogs import ANON, REVIEW, SPECS, CHOICES, PAGE, make_form, install, load, write
def main(layout_root,output):
    from v8unpack.v8unpack import build,extract
    sys.path.insert(0,str(layout_root))
    from source.layout import write_source
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        tree=write_source(tmp/'gen')
        install(tree)
        mainform=tree/'Form'/'ОсновнаяФорма'
        main_id=load(mainform/'Form.id.json')['uuid']
        fixture=(Path(__file__).parent/'Fixture.bsl').read_text()
        make_form(tree,mainform,main_id,'ОсновнаяФорма','ROCTDOWN · демонстрация двух подтверждений',
                  [('Итог','РезультатПроверки','Результат (только для демонстрации)',[12,85,628,120])],
                  [('ОткрытьСравнение','Сравнение данных','ПримерАнонимизации'),('ОткрытьОперацию','Проверка операции','ПримерОперации')],fixture)
        output=output.resolve(); output.parent.mkdir(exist_ok=True,parents=True)
        opts=dict(processes=1,options={"auto_include":False})
        build(str(tree),str(output),**opts)
        verify=tmp/'decoded'; extract(str(output),str(verify),**opts)
        paths=list(verify.glob('Form/*/Form.json'))
        assert {p.parent.name for p in paths}=={ANON,REVIEW,'ОсновнаяФорма'}
        assert not list(verify.glob('**/ObjectModule.bsl')) and not list(verify.glob('**/*.bin'))
        info=load(verify/'ExternalDataProcessor.json')
        form_ids=set()
        for p in paths:
            n=p.parent.name
            f=load(p)
            fid=load(p.with_name('Form.id.json'))['uuid']
            form_ids.add(fid)
            assert f['Тип формы']=='0' and f['header'][0][1][1][1][1][2]=='"'+n+'"'
            content=p.with_name('Form.obj.bsl').read_text(encoding="utf-8-sig").strip()
            source=fixture if n=='ОсновнаяФорма' else (Path(__file__).parent/(n+'.bsl')).read_text()
            assert content==source.strip()
            if n not in SPECS:continue
            e=load(p.with_name('Form.elem.json')); fields=SPECS[n][1]
            assert len(e['tree'])==2+2*len(fields)+(1 if n==REVIEW else 0)
            b=f['form'][0][0][2][3]
            assert b==[str(len(fields)),*[[str(4+i),['1',[str(2+i)]]] for i in range(len(fields))]]
            for name,prop,*_ in fields:
                assert any(x['name']==name and x['type']=='Field' for x in e['tree'])
                assert e['data'][PAGE+'/'+name]['prop']==prop
                assert 'ЭлементыФормы.'+name+'.ТолькоПросмотр = Истина;' in content
            for btn,_,handler in CHOICES:
                r=e['data'][PAGE+'/'+btn]['raw']
                assert r[2][2][1][2][1]=='"'+handler+'"'
            assert 'Закрыть(Разрешено)' in content
        refs=info['header'][0][3][1][5]
        assert refs[1]=='3' and set(refs[2:])==form_ids
        print("PASS 3 ordinary form identities, owner registrations, 2+3 field bindings, 4 distinct button bindings, read-only initialization, exact module round-trip; no 1C runtime")
        print(f"{output.name} {output.stat().st_size} B SHA256 {hashlib.sha256(output.read_bytes()).hexdigest()}")
if __name__=='__main__':
    a=ArgumentParser(); a.add_argument('--layout-root',type=Path,required=True); a.add_argument('output',type=Path)
    opt=a.parse_args();main(opt.layout_root,opt.output)
