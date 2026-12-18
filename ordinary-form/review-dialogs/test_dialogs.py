"""Contract checks: upstream source + behavior of our two exact small BSL decision handlers.
The limited interpreter below is NOT the 1C platform; it accepts just their instruction set.
"""
import hashlib, os, re, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from dialogs import ANON,REVIEW,SPECS,CHOICES
D=Path(__file__).parent
FILES={ANON:['160debd39ddc60f78b9fdc51608ca727582754373002481ee9489789ca62a038','3157eefcafaac5cc7a1bfd9500083b7d381c32a2aba2c102bda800f0f643bb2a','5eb05a4d92aecaa032ed4ff8c6de3ceb952a5cc6a16a5a409613dbaee0ba01ca'],REVIEW:['08fae743ea0d8201be734c03c211f69b94a96aa5ef1d70761ff54ebd7282e692','2a041a58993ce2874215ee31e12b6318b04bd98189edc3da0d6f85567a22e772','f5fe196c80bf8ee13700237359da239b80b07c6db1ef93536178a99192d99c93']}
def block(src,name):
    return re.search(r'(?ms)^Процедура '+name+r'\([^\n]*\).*?\n(.*?)^КонецПроцедуры',src)[1]
def script(name):
    return (D/(name+'.bsl')).read_text()
def run_dispatch(code,context):
    """Evaluate the exact decision branches symbolically. Unknown statements fail the test."""
    sections={'Не ПросмотрПодготовлен Или РешениеПринято':lambda c:not c['ready'] or c['done'],
              'ТекущаяДата() >= Истекает':lambda c:c['now']>=c['end']}
    states=[True]; proposed=[]
    for s in map(str.strip,code.splitlines()):
        if not s:continue
        if s.startswith('Если ') and s.endswith(' Тогда'):
            states.append(states[-1] and sections[s[5:-6]](context))
        elif s=='КонецЕсли;':states.pop()
        elif s=='Возврат;':
            if states[-1]:break
        elif s in ('ЗавершитьПросмотр(Истина);','ЗавершитьПросмотр(Ложь);'):
            if states[-1]:proposed.append(s=='ЗавершитьПросмотр(Истина);')
        else: raise AssertionError('Unknown BSL in decision path: '+s)
    return proposed
class Contracts(unittest.TestCase):
    def test_upstream(self):
        r=os.getenv('ROCTDOWN_REPO')
        self.assertIsNotNone(r,'Provide upstream v1.10.0 checkout via ROCTDOWN_REPO')
        src=Path(r)/'1c/MCPToolkit/MCPToolkit/Forms'
        for form in SPECS:
            p=src/form; paths=[p.with_suffix('.xml'),p/'Ext/Form.xml',p/'Ext/Form/Module.bsl']
            self.assertEqual([hashlib.sha256(v.read_bytes().replace(b'\r\n',b'\n')).hexdigest() for v in paths],FILES[form])
            xml=ET.parse(paths[1])
            expected={n.attrib['name'] for n in xml.iter() if n.tag.split('}')[-1] in ('InputField','HTMLDocumentField','Button')}
            self.assertEqual(expected,{v[0] for v in SPECS[form][1]}|{c[0] for c in CHOICES})
            mod=paths[2].read_text(encoding="utf-8-sig")
            self.assertIn('Закрыть(Истина);',block(mod,'Разрешить'))
            self.assertIn('Закрыть(Ложь);',block(mod,'Отклонить'))
    def test_allow_only_after_setup_in_time(self):
        for f in SPECS:
            code=block(script(f),'Разрешить')
            for ready in (False,True):
                for done in (False,True):
                    for now in (9,10,11):
                        with self.subTest(f=f,ready=ready,done=done,now=now):
                            self.assertEqual(run_dispatch(code,dict(ready=ready,done=done,now=now,end=10)),[ready and not done and now<10])
    def test_explicit_reject(self):
        for f in SPECS:
            self.assertEqual(run_dispatch(block(script(f),'Отклонить'),dict()),[False])
    def test_one_shot_clears_display(self):
        for f in SPECS:
            src=script(f); proc=block(src,'ЗавершитьПросмотр')
            ordered=['Если РешениеПринято Тогда Возврат;','РешениеПринято = Истина;','ПросмотрПодготовлен = Ложь;']
            ordered.extend(v[1]+' = "";' for v in SPECS[f][1]); ordered.extend(['Истекает = Неопределено;','Закрыть(Разрешено);'])
            idx=[proc.index(s) for s in ordered]; self.assertEqual(idx,sorted(idx))
            self.assertEqual(src.count('Закрыть('),1)
    def test_setup_fails_closed(self):
        for f in SPECS:
            src=script(f); proc=block(src,'ПодготовитьПросмотр')
            enable=proc.index('ПросмотрПодготовлен = Истина;')
            self.assertLess(proc.index('ПредельноеВремя <= ТекущаяДата()'),enable)
            self.assertLess(proc.index('> 1048576'),enable)
            for _,p,_,_ in SPECS[f][1]:
                a='Значение'+p
                self.assertLess(proc.index('ТипЗнч('+a+') <> Тип("Строка")'),enable)
                self.assertLess(proc.index(p+' = '+a+';'),enable)
            self.assertIn('ЭтаФорма.ТекущийЭлемент = ЭлементыФормы.КнопкаОтклонить;',src)
    def test_no_execution_no_sinks(self):
        for f in SPECS:
            src=script(f).casefold()
            for keyword in ['выполнить(','вычислить(','записьжурналарегистрации','httpсоединение','временноеxранилище','временноехранилище','записатьjson','записатьxml','полеhtmlдокумента','сообщить(','объектметаданных','внешняяобработка.']:
                self.assertNotIn(keyword,src)
    def test_no_implicit_approval_on_window_close(self):
        fixture=(D/'Fixture.bsl').read_text()
        self.assertRegex(fixture,r'Если ТипЗнч\(Ответ\) <> Тип\("Булево"\) Тогда Возврат Ложь;')
        self.assertRegex(fixture,r'Если ТекущаяДата\(\) >= ПредельноеВремя Тогда Возврат Ложь;')
        self.assertEqual(fixture.count('Новый УникальныйИдентификатор'),2)
if __name__=='__main__':unittest.main()
