"""Replay the exact upstream native parser and Python anonymizer on synthetic inputs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from onec_mcp_toolkit_proxy.anonymizer.anonymizer import Anonymizer


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
NATIVE = REPO / "native_components/QueryLineageAnalyzer"
PERSON = "Ульян Тестов Синтетический"


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.bin = Path(temp.name) / "query-lineage-replay"
        parts = ("tokenizer", "parser", "lineage_resolver", "schema_enricher", "json_utils")
        subprocess.run(
            [os.environ.get("CXX", "c++"), "-std=c++17", "-O2",
             "-I", str(NATIVE/"src"), "-I", str(NATIVE/"include"),
             str(HERE/"replay.cpp"),
             *(str(NATIVE/"src"/(part+".cpp")) for part in parts),
             "-o", str(cls.bin)],
            check=True,
            timeout=100,
        )

    def enrich(self, query, *names):
        schema = {"columns": [{"name": name, "types": ["String"]} for name in names]}
        result = subprocess.run(
            [str(self.bin)], input=json.dumps({"query": query, "schema": schema}, ensure_ascii=False),
            text=True, encoding="utf-8", capture_output=True, check=True, timeout=5,
        )
        enriched = json.loads(result.stdout)
        self.assertEqual(list(names), [column["name"] for column in enriched["columns"]])
        return enriched

    def test_select_through_alias_masks_based_on_origin(self):
        query = """
            ВЫБРАТЬ Люди.ФИО КАК НейтральнаяКолонка
            ИЗ Справочник.ФизическиеЛица КАК Люди
        """
        enriched = self.enrich(query, "НейтральнаяКолонка")
        self.assertEqual(enriched["columns"][0]["sources"], ["Справочник.ФизическиеЛица.ФИО"])
        source = {"success": True, "data": [{"НейтральнаяКолонка": PERSON}], "schema": enriched}
        redacted = Anonymizer(radical_mode=False).anonymize_response(source, "execute_query")
        self.assertNotEqual(redacted["data"][0]["НейтральнаяКолонка"], PERSON)
        self.assertNotIn(PERSON, json.dumps(redacted, ensure_ascii=False))

    def test_join_keeps_each_source_separate(self):
        query = """
            ВЫБРАТЬ Люди.ФИО КАК Кто, Продажи.Номер КАК Какой
            ИЗ Справочник.ФизическиеЛица КАК Люди
                ЛЕВОЕ СОЕДИНЕНИЕ Документ.Продажа КАК Продажи
                ПО Люди.Ссылка = Продажи.Покупатель
        """
        enriched = self.enrich(query, "Кто", "Какой")
        self.assertEqual(enriched["columns"][0]["sources"], ["Справочник.ФизическиеЛица.ФИО"])
        self.assertEqual(enriched["columns"][1]["sources"], ["Документ.Продажа.Номер"])

    def test_nested_alias_conserves_origin(self):
        query = """
            ВЫБРАТЬ Свод.Данные КАК Итог
            ИЗ (ВЫБРАТЬ Р.ФИО КАК Данные ИЗ Справочник.ФизическиеЛица КАК Р) КАК Свод
        """
        enriched = self.enrich(query, "Итог")
        self.assertEqual(enriched["columns"][0]["sources"], ["Справочник.ФизическиеЛица.ФИО"])

    def test_unknown_ambiguous_stays_unknown(self):
        query = """
            ВЫБРАТЬ ФИО КАК Кто
            ИЗ Справочник.ФизическиеЛица КАК Люди
                ЛЕВОЕ СОЕДИНЕНИЕ Справочник.Сотрудники КАК Работа
                ПО Люди.Ссылка = Работа.Физлицо
        """
        enriched = self.enrich(query, "Кто")
        self.assertNotIn("sources", enriched["columns"][0])

    def test_constants_have_no_misleading_origin(self):
        enriched = self.enrich("ВЫБРАТЬ 1 КАК Проверка", "Проверка")
        self.assertNotIn("sources", enriched["columns"][0])


if __name__ == "__main__":
    unittest.main()
