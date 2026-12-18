import re
import unittest

from build_standalone_candidate import compose, QUICK_FIELDS
from upstream_parity import parse


class QuickStart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src, _, _ = compose(True, True, True)
        cls.func = {k: v.src for k, v in parse(cls.src.encode()).items()}

    def routine(self, name):
        return self.func[name.casefold()]

    def test_local_starts_on_loopback_only(self):
        src = self.routine("ЗапуститьВстроенныйMCP")
        self.assertIn('StartQueued(Порт, "127.0.0.1")', src)
        self.assertIn('StartQueued(0, "127.0.0.1")', src)
        self.assertIn('Порт <> 6003', src)
        self.assertIn('ФактическийПорт = ВстроенныйТранспортMCP.Port;', src)
        self.assertIn('Формат(ФактическийПорт, "ЧГ=0")', src)
        self.assertEqual(self.src.count(".StartQueued("), 2)
        self.assertIn('ПортСервера = ЛокальныйПортMCP;', self.routine("НастроитьАвтономныйMCP"))
        self.assertNotIn('.StartQueued(', self.routine("ОткрытиеБыстрогоЗапускаMCP"))

    def test_explicit_network_TLS_remains_with_real_UI_and_no_http_fallback(self):
        ui = self.routine("УправлениеАвтономнымMCP")
        self.assertIn('Если НастройкаHTTPSMCP Тогда', ui)
        self.assertLess(ui.index('ПроверитьСетевойАдресАвтономногоMCP'), ui.index('ЗапуститьHTTPSАвтономныйMCP('))
        tls = self.routine("ЗапуститьHTTPSАвтономныйMCP")
        self.assertIn('StartQueuedTLS(Порт, Параметры.Интерфейс, Параметры.Authority, Сертификат, ЗакрытыйКлюч, Секрет)', tls)
        self.assertLess(tls.index('StartQueuedTLS'), tls.index('ОбработкаHTTPSMCP = Истина'))
        self.assertNotIn('StartQueued(', tls)
        fieldset = {k[0] for k in QUICK_FIELDS}
        self.assertTrue({"АдресПривязки","ПортСервера","СостояниеЗаписиMCP"} <= fieldset)
        addresses = self.routine("ЗаполнитьИнтерфейсыMCP")
        self.assertIn("ПолучитьЛокальныеАдреса()", addresses)
        self.assertIn('Интерфейс.address = "0.0.0.0"', addresses)
        self.assertIn('СписокАдресов.Добавить("127.0.0.1"', addresses)

    def test_session_secret_bearer_copy_and_clear(self):
        src = self.routine("ЧастьСеансовогоТокенаMCP")
        self.assertIn('Новый УникальныйИдентификатор()', src)
        self.assertIn('Сред(Идентификатор, 15, 1) <> "4"', src)
        self.assertIn('Найти("89ab", Сред(Идентификатор, 20, 1))', src)
        private = self.routine("КопироватьКонфигАвтономногоMCP")
        self.assertIn('"Bearer " + СеансовыйКонфигТокенMCP', private)
        self.assertIn('"type,url,headers"', private)
        self.assertNotIn("СеансовыйКонфигТокенMCP", self.routine("СохранитьАвтономныеНастройкиMCP"))
        self.assertIn('СеансовыйКонфигТокенMCP = "";', self.routine("ОстановитьВстроенныйMCP"))
        self.assertNotIn("СеансовыйКонфигТокенMCP", self.routine("КопироватьАвтономныйMCP"))
        authorize = self.routine("ОбработатьВстроенныйВызовMCP")
        self.assertLess(authorize.index('Получить("origin")'), authorize.index("ТокенЗапросаРазрешен"))
        self.assertLess(authorize.index("ТокенЗапросаРазрешен"), authorize.index("МетаданныеОбычнойФормы("))
        self.assertEqual(self.src.count('Если Не ОбработкаHTTPSMCP Тогда'), 1)

    def test_journal_only_finite_fixed_actions_and_no_write_claim(self):
        ui = self.routine("ДобавитьСобытиеЖурналаMCP")
        self.assertIn('ЖурналСеансаMCP.Количество() >= 200', ui)
        self.assertNotRegex(ui.casefold(), r"токен|данные\.body|headers|описаниеошибки")
        actions = re.findall(r'ДобавитьСобытиеЖурналаMCP\(([^\n]+)', self.src)
        calls = [x for x in actions if not x.startswith("ДействиеMCP")]
        self.assertEqual(len(calls), 7)
        self.assertTrue(all(re.match(r'"|\?\(',c) for c in calls))
        self.assertIn("Чтение метаданных", self.routine("ОбработатьВстроенныйВызовMCP"))
        self.assertIn('СостояниеЗаписиMCP = "Нет · доступны только метаданные";', self.src)
        self.assertNotRegex(self.src, r"(?i)execute_code|execute_query|УстановитьПривилегированныйРежим\(")


if __name__ == "__main__":
    unittest.main()
