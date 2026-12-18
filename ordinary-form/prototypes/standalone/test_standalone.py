"""Static and container boundary checks; does not execute BSL or load Windows DLL."""
from pathlib import Path
import tempfile
import unittest

from build_standalone_candidate import (
    compose, generate_layout, native_binary, replace_native_payload, write_source,
)
from build_native_probe import Template, UPSTREAM, extract_container, _TEMPLATE, component_sha
from upstream_parity import parse, verify


class Standalone(unittest.TestCase):
    def test_https_is_only_network_configuration(self):
        code,core,required=compose(True)
        self.assertIn("StartQueuedTLS(Порт, Параметры.Интерфейс, Параметры.Authority, Сертификат, ЗакрытыйКлюч, Секрет)",code)
        self.assertNotIn(".StartQueued(",code)
        self.assertNotIn("http://",code)
        self.assertNotIn("HTTPСоединение",code)
        self.assertNotIn("ЗапуститьВстроенныйMCP(",code)
        self.assertNotIn("tools/list",code[:code.index("Процедура ОбработатьВстроенныйВызовMCP")])
        self.assertIn('"get_metadata"',code)
        self.assertNotIn('"execute_query"',code)
        self.assertNotIn('"execute_code"',code)
        self.assertTrue(all(v=="exact" for v in verify(core,code.encode(),required).values()))

    def test_https_gate_only_after_start_and_disabled_on_stop(self):
        code,_,_=compose(True)
        routines=parse(code.encode())
        start=routines["запуститьhttpsавтономныйmcp"].src
        stop=routines["остановитьвстроенныйmcp"].src
        run=routines["обработатьвстроенныйвызовmcp"].src
        self.assertLess(start.index("Если Не ВстроенныйТранспортMCP.StartQueuedTLS"),
                        start.index("ОбработкаHTTPSMCP = Истина;"))
        self.assertIn("ОбработкаHTTPSMCP = Ложь;",stop)
        self.assertNotIn('Данные.headers.Получить("authorization")',code)
        self.assertLess(run.index("Если Не ОбработкаHTTPSMCP"),run.index('Если Разбор.Метод = "initialize"'))
        self.assertEqual(code.count("ХранилищеОбщихНастроек."),2)
        save=routines["сохранитьавтономныенастройкиmcp"].src
        load=routines["загрузитьавтономныенастройкиmcp"].src
        for text in (save,load):
            for field in ("ТокенСервера","ЦепочкаPEM","КлючPEM","ЗапуститьHTTPSАвтономныйMCP"):
                self.assertNotIn(field,text)
        self.assertIn('ЭлементыФормы.ТокенСервераField.РежимПароля = Истина;',code)
        secret=routines["управлениеавтономнымmcp"].src
        self.assertLess(secret.index('ТокенСервера = "";'),secret.index('ЗапуститьHTTPSАвтономныйMCP('))
        self.assertNotIn("ОписаниеОшибки()",secret[secret.index("ЗапуститьHTTPSАвтономныйMCP("):])

    def test_failed_native_stop_clears_authority_and_does_not_claim_success(self):
        code,_,_=compose(True)
        routines=parse(code.encode())
        stop=routines["остановитьвстроенныйmcp"].src
        click=routines["управлениеавтономнымmcp"].src
        state=routines["обновитьсостояниеавтономногоmcp"].src
        self.assertLess(stop.index("ОбработкаHTTPSMCP = Ложь;"),stop.index(".Stop();"))
        self.assertLess(stop.index("НеПодтвержденаОстановкаMCP = Истина;"),
                        stop.index("ВстроенныйТранспортMCP = Неопределено;"))
        self.assertIn("Или НеПодтвержденаОстановкаMCP Тогда",click)
        self.assertIn("Остановка не подтверждена. Ответы отключены.",state)

    def test_multiform_main_wires_only_the_disconnected_editor(self):
        code,_,_=compose(True,forms=True)
        sections=parse(code.encode())
        editor=sections["открытьлокальныеправилаmcp"].src
        self.assertLess(editor.index("НеПодтвержденаОстановкаMCP"),editor.index("ПолучитьФорму("))
        self.assertIn('ПолучитьФорму("ФормаНастройкиТочнойАнонимизации"',editor)
        self.assertNotIn("ФормаПодтверждения",code)
        self.assertNotIn("ФормаУправленияСервером",code)

    def test_local_internal_variant_does_not_render_remote_fields(self):
        bsl,_,_=compose(False)
        self.assertIn('StartQueued(Порт, "127.0.0.1")',bsl)
        self.assertNotIn("StartQueuedTLS(",bsl)
        self.assertIn('ТокенЗапросаРазрешен(Данные, ВстроенныйТокенMCP)',bsl)
        self.assertNotIn("ИмяСервера",bsl)

    def test_ordinary_form_controls_bind_to_unique_props_and_handlers(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            for tls in (False,True):
                tree=write_source(Path(d)/str(tls))
                folder,fields=generate_layout(tree,tls)
                ly=json.loads((folder/"Form.json").read_text())
                elems=json.loads((folder/"Form.elem.json").read_text())
                by_id={m["id"]:m for m in elems["data"].values() if isinstance(m,dict) and "id" in m}
                props={m["id"]:m["name"] for m in elems["props"]}
                bindings=ly["form"][0][0][2][3]
                self.assertEqual(ly["Тип формы"],"0")
                self.assertEqual(int(bindings[0]),8 if tls else 4)
                self.assertEqual(len(by_id),len(elems["tree"]))
                self.assertEqual([by_id[i]["prop"] for i,_ in bindings[1:]],[x[0] for x in fields])
                self.assertTrue(all(by_id[i]["prop"]==props[binding[1][0]] for i,binding in bindings[1:]))
                self.assertTrue(all("Прокси" not in name and "Канал" not in name for name in props.values()))
                code,_,_=compose(tls)
                handlers={routine.name for routine in parse(code.encode()).values()}
                for node in elems["tree"]:
                    if node["type"]=="Button":
                        action=elems["data"][f"{node['page']}/{node['name']}"]["raw"][2][2][1][2][1].strip('"')
                        self.assertIn(action,handlers)

    def test_stock_win64_dll_cannot_be_substituted_for_tls_component(self):
        import base64
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)
            tree=write_source(tmp/"working")
            extract_container(str(UPSTREAM),str(tmp/"up"),True,False)
            Template.decode(str(tmp/"up"/"0"),_TEMPLATE,str(tree),"Template",
                            {"obj_version":"803","auto_include":False})
            payload=(tree/"Template/MCPHttpTransport/Template.c1b64").read_text(encoding="utf-8-sig")
            dll=tmp/"MCPHttpTransport.dll"
            dll.write_bytes(base64.b64decode(payload.split("#base64:",1)[1].split("}",1)[0]))
            original_sha=component_sha(tree)
            replace_native_payload(tree,dll.read_bytes())
            self.assertEqual(component_sha(tree),original_sha)
            with self.assertRaisesRegex(ValueError,"TLS DLL hash mismatch"):
                native_binary(dll,"f"*64)
            with self.assertRaisesRegex(ValueError,"Missing embedded TLS NativeAPI markers"):
                native_binary(dll,component_sha(tree))


if __name__=="__main__":
    unittest.main()
