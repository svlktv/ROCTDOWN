"""Independent decoded UI/snapshot contract tests; the BSL is not executed here."""
from collections import Counter
import json
import os
from pathlib import Path
import unittest

from build_ordinary_editor import BASE, TABLES, BUTTONS, extract_literal, public_profile
from rule_profile import EditorState, ValidationError, read_profile


class OrdinaryEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        decoded = Path(os.environ["ROCTDOWN_EDITOR_DECODED"]) / "Form/ОсновнаяФорма"
        cls.elem = json.loads((decoded / "Form.elem.json").read_text(encoding="utf-8-sig"))
        cls.form = json.loads((decoded / "Form.json").read_text(encoding="utf-8-sig"))
        cls.code = (decoded / "Form.obj.bsl").read_text(encoding="utf-8-sig")
        cls.profile = read_profile(extract_literal(cls.code))
        cls.repo = Path(os.environ["ROCTDOWN_REPO"])

    def test_exact_published_defaults_not_synthetic(self):
        self.assertEqual(read_profile(public_profile(self.repo)), self.profile)
        self.assertEqual(len(self.profile.fields), 779)
        self.assertEqual(len(self.profile.regex), 21)
        self.assertEqual(sum(r.action == "keep" for r in self.profile.fields), 5)
        self.assertEqual(len({(r.pattern, r.category) for r in self.profile.regex}), 19)

    def test_actual_tables_are_bound_in_ordinary_form(self):
        self.assertEqual(self.form["Тип формы"], "0")
        self.assertEqual(Counter(x["type"] for x in self.elem["tree"]),
                         dict(Button=8, Field=2, Label=2, Table=2))
        binding = dict(self.form["form"][0][0][2][3][1:])
        props = {x["name"]: x["id"] for x in self.elem["props"]}
        for name, (prop, _) in TABLES.items():
            raw = self.elem["data"]["Основная/" + name]
            self.assertEqual(raw["prop"], prop)
            self.assertEqual(binding[raw["id"]], ["1", [props[prop]]])
            self.assertIn(f"ЭлементыФормы.{name}.СоздатьКолонки()", self.code)

    def test_buttons_bound_to_declared_bsl_and_no_transport(self):
        for name, _, action, _ in BUTTONS:
            button = self.elem["data"]["Основная/" + name]["raw"]
            self.assertEqual(button[2][2][1][2][1], '"' + action + '"')
            self.assertIn(f"Процедура {action}(Кнопка)", self.code)
        for keyword in ["HTTPСоединение", "Выполнить(", "НачатьТранзакцию", "Сообщить(",
                        "ПодключитьВнешнююКомпоненту", "ОписаниеОшибки()"]:
            self.assertNotIn(keyword, self.code)
        self.assertIn('ХранилищеОбщихНастроек.Сохранить("ROCTDOWN.Anonymization.QA"', self.code)
        self.assertNotIn('ХранилищеОбщихНастроек.Сохранить("MCPToolkit"', self.code)

    def test_modify_and_validate_selected_rule_without_losing_other_rows(self):
        state = EditorState(self.profile, self.profile)
        one = self.profile.fields[5]
        visibility = state.draft.field_view(one.source_path)
        self.assertEqual(len(visibility), 1)
        update = state.edit_field_action(one.source_path, "keep")
        self.assertEqual(len(update.apply_local().saved.fields), 779)
        self.assertEqual(state, update.discard())
        with self.assertRaises(ValidationError):
            state.load_draft('{"rules":[],"version":900}')


if __name__ == "__main__":
    unittest.main()
