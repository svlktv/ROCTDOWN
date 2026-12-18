import sys, unittest
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
F=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(F))
import upstream_parity as provenance
from build import CORE,CORE_SHA,ROUTINES,module
from build_embedded_candidate import compose
from metadata_fields_acceptance import endpoint


class Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core=provenance.getcore(F.parent)
        cls.form=provenance.parse(module().encode())
        cls.both=provenance.parse(compose()[0].encode())
        cls.sources=(F/"source/MetadataFields.bsl").read_text()

    def test_upstream_pin_closure_and_exact_source_in_both_forms(self):
        self.assertEqual(provenance.filehash(CORE.read_bytes()),CORE_SHA)
        roots="""ДобавитьСовпаденияАтрибутов ПопыткаТипизированногоПоля ПодготовитьНаборТипов СортироватьВекторТипов КраткаяСтрокаИСчётчикиТипов СтраницаТипов НормализоватьИПроверитьНастройкиТипов""".split()
        dependencies=provenance.reach(provenance.graph(self.core),roots)
        self.assertTrue(dependencies<={r.casefold() for r in ROUTINES})
        for d in dependencies:
            self.assertEqual(self.form[d].src,self.core[d].src)
            self.assertEqual(self.both[d].src,self.core[d].src)

    def test_upstream_pagination_and_typed_elements_not_reimplementations(self):
        cases=[
            ("ПолучитьМетаданныеПоАтрибуту","\tТаблицаСортировки =","\t// extension-контракт","СтраницаПолейMCP"),
            ("ПолучитьДетальныеМетаданныеЭлемента","\tИнформацияОбЭлементе =","\t// Для табличных частей","КарточкаПоляMCP")]
        for n,start,end,d in cases:
            source=self.core[n.casefold()].src
            fragment=source[source.index(start):source.index(end)].rstrip()
            self.assertIn(fragment,self.form[d.casefold()].src)
            self.assertIn(fragment,self.both[d.casefold()].src)
        self.assertIn('Смещение + Возвращено', self.form["страницаполейmcp"].src)
    def test_current_user_rights_before_matches_and_old_root_projection(self):
        d=lambda n:self.form[n.casefold()].src
        self.assertIn('ПривилегированныйРежим()', d('ЧтениеМетаданныхMCP'))
        self.assertIn('ПравоДоступа("Чтение", Элемент)', d('ЧтениеМетаданныхMCP'))
        safe=d('РазрешенныеПоляMCP')
        self.assertLess(safe.index('ЧтениеМетаданныхMCP'),safe.index('ДобавитьСовпаденияАтрибутов'))
        self.assertLess(safe.index('НайтиПолеMCP'),safe.index('Совпадения.Добавить'))
        find=d('НайтиПолеMCP')
        for s in ('Корень','Владелец','Поле'): self.assertIn('ЧтениеМетаданныхMCP('+s+')',find)
        self.assertIn('ЧтениеМетаданныхMCP(Поле)',d('МетаданныеОбычнойФормы'))
        self.assertNotRegex(provenance.mask(self.sources),r'(?i)\b(?:Вычислить|Выполнить|УстановитьПривилегированныйРежим|ПолучитьОбъект)\s*\(|\bНовый\s+Запрос\b')
    def test_movements_reuses_original_section_and_register_item_methods(self):
        for r in ("СекцияЗапрошена", "СекцияИзКоллекцииПолноеИмяСиноним"):
            d=r.casefold()
            self.assertEqual(self.form[d].src,self.core[d].src)
            self.assertEqual(self.both[d].src,self.core[d].src)
        root=self.form["метаданныеобычнойформы"].src
        self.assertIn('Если Вид.Ключ = "Документ" Тогда',root)
        self.assertIn('Описание.Вставить("movements", СекцияИзКоллекцииПолноеИмяСиноним(Регистры));',root)
        self.assertIn('Добавить("movements")',compose()[0])

    def test_movements_register_existence_and_rights_precede_projection(self):
        f=self.form["доступныесвязидвиженийmcp"].src
        self.assertLess(f.index("ЧтениеМетаданныхMCP(ДокументМД)"), f.index("ДокументМД.Движения"))
        self.assertLess(f.index("КореньДляПоляMCP(Части)"), f.index("Доступные.Добавить"))
        self.assertNotRegex(provenance.mask(f),r"(?i)\b(?:Вычислить|Выполнить|ПолучитьОбъект|УстановитьПривилегированныйРежим)\s*\(")
        self.assertEqual(sum(f.count('"'+v+'"') for v in ("РегистрСведений","РегистрНакопления","РегистрБухгалтерии","РегистрРасчета")),4)

    def test_wire_paths_and_schemas(self):
        joint=compose()[0]
        self.assertIn('Возврат МетаданныеОбычнойФормы(П)',joint)
        self.assertIn('ПолезныеДанные = МетаданныеОбычнойФормы(Аргументы)',joint)
        for arg in ('attribute_mask','types_limit','types_offset','meta_type'):
            self.assertIn('Свойства.Вставить("'+arg+'"',joint)

class Acceptance(IsolatedAsyncioTestCase):
    def test_test_target_refuses_nonlocal_urls_tokens_and_redirect_candidates(self):
        self.assertEqual(endpoint('http://127.0.0.1:3080/mcp'),'embedded')
        self.assertEqual(endpoint('http://127.0.0.1:3080/mcp?channel=ordinary-upp'),'ordinary-proxy')
        for u in ['http://remote.test/mcp','http://127.0.0.1:3080/mcp?channel=prod','http://foo@127.0.0.1:3080/mcp','http://127.0.0.1:3080/mcp?token=oops']:
            with self.assertRaises(ValueError): endpoint(u)
