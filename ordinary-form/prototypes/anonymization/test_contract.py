import json
import os
from pathlib import Path
import subprocess
import unittest
from dataclasses import replace

from rule_profile import (
    EditorState, MAX_BYTES, MAX_PATTERN, ValidationError, combine_public_defaults,
    read_profile,
)

FIXTURE = Path(__file__).with_name("synthetic-profile.json")
ROOT = ("1c/MCPToolkit/MCPToolkit")
EDITOR = ROOT + "/Forms/ФормаНастройкиТочнойАнонимизации/Ext/Form/Module.bsl"
RELEASE_SOURCE = "390920d5c1a7f6fbac766a9f2544221172fc7f13"
EXACT = ROOT + "/Templates/НастройкиТочнойАнонимизацииПоУмолчанию/Ext/Template.txt"
REGEX = ROOT + "/Templates/НастройкиRegexПоУмолчанию/Ext/Template.txt"


class OfflineEditorTests(unittest.TestCase):
    def setUp(self):
        self.raw = FIXTURE.read_bytes()
        self.profile = read_profile(self.raw)
        self.editor = EditorState(self.profile, self.profile)

    def test_roundtrip_exact_public_layout(self):
        self.assertEqual(json.loads(self.raw), json.loads(self.profile.json_preview()))
        self.assertEqual(self.profile, read_profile(self.profile.json_preview().encode()))

    def test_filtered_edit_keeps_other_rows_and_only_touches_draft_until_apply(self):
        self.assertEqual(len(self.profile.field_view("демонстрация", "anonymize")), 1)
        draft = self.editor.edit_field_action("справочник.демонстрация.имя", "keep")
        self.assertEqual(len(draft.draft.field_view()), 3)
        self.assertEqual(len(draft.draft.field_view("демонстрация", "anonymize")), 0)
        self.assertNotEqual(draft.saved, draft.draft)
        self.assertEqual(draft.status()["profile_source"], "Черновик")
        applied = draft.apply_local()
        self.assertEqual(applied.saved, applied.draft)
        self.assertEqual(len(applied.saved.field_view()), 3)
        self.assertEqual(draft.discard(), self.editor)

    def test_offline_status_never_claims_anonymization_is_active(self):
        for state in [self.editor, replace(self.editor, locked=True)]:
            s = state.status()
            self.assertIn("не меняет прокси", s["privacy"])
            self.assertNotIn("raw", s)
            self.assertNotIn("Демонстрация", json.dumps(s, ensure_ascii=False))
            self.assertNotIn("Лизинг", json.dumps(s, ensure_ascii=False))

    def test_connected_state_locks_settings(self):
        locked = replace(self.editor, locked=True)
        for action in (lambda: locked.load_draft(self.raw),
                       lambda: locked.edit_field_action("Справочник.Демонстрация.Имя", "keep"),
                       lambda: locked.set_modes(aggressive=False, confirmation=False),
                       lambda: locked.apply_local(), lambda: locked.discard(),
                       lambda: locked.restore_defaults(b"", b""),
                       lambda: locked.put_regex_rule(None, enabled=False, pattern="sample",
                                                     category="STR", description=""),
                       lambda: locked.remove_regex_rule(0)):
            with self.assertRaises(ValidationError):
                action()

    def test_edit_regex_and_modes(self):
        draft = self.editor.put_regex_rule(0, enabled=False, pattern=r"ABC-[0-9]{2}",
                                          category="STR", description="Проверка")
        draft = draft.put_regex_rule(None, enabled=True, pattern="TEST",
                                     category="STR", description="")
        self.assertEqual(len(draft.draft.regex), 2)
        self.assertTrue(draft.saved.regex[0].enabled)
        self.assertFalse(draft.draft.regex[0].enabled)
        self.assertEqual(len(draft.remove_regex_rule(0).draft.regex), 1)
        changed = draft.set_modes(aggressive=False, confirmation=True).apply_local()
        self.assertFalse(changed.saved.aggressive)
        self.assertTrue(changed.saved.confirmation)

    def test_invalid_load_or_edit_is_atomic(self):
        state = self.editor.edit_field_action("Справочник.Демонстрация.Имя", "keep")
        for bad in (b"{", b'{"version":2,"version":2,"rules":[]}',
                    b'{"version":2,"rules":[],"aggressive_mode":1}',
                    b'{"version":2,"rules":[],"confirmation_mode":NaN}',
                    b'{"version":2,"rules":[],"mappings":[]}',
                    b'{"version":2,"rules":[],"connection_url":"localhost"}',
                    b'{"version":true,"rules":[]}',
                    b'{"version":200000000000000000000000,"rules":[]}',
                    b"\xFF", b" " * (MAX_BYTES + 1)):
            with self.subTest(sample=bad[:50]), self.assertRaises(ValidationError):
                state.load_draft(bad)
        self.assertEqual(state.saved, self.editor.saved)
        self.assertEqual(state.draft.fields[1].action, "keep")

    def test_duplicate_paths_and_invalid_fields_rejected_without_echo(self):
        payload = self.profile.wire()
        payload["rules"].append(dict(payload["rules"][0],
                                     source_path="справочник.Демонстрация.Код"))
        with self.assertRaisesRegex(ValidationError, "повторяется"):
            self.editor.load_draft(json.dumps(payload))
        for bad in ["личное значение", "A.B.ссылка\n", "НедопустимыйПуть", "Справочник.*.Поле"]:
            payload = self.profile.wire()
            payload["rules"][0]["source_path"] = bad
            with self.assertRaises(ValidationError) as raised:
                self.editor.load_draft(json.dumps(payload))
            self.assertNotIn(bad, str(raised.exception))

    def test_invalid_regex_not_matched_against_customer_data(self):
        for pattern in [r"([", "z" * (MAX_PATTERN + 1), "line\nbreak"]:
            with self.assertRaises(ValidationError):
                self.editor.put_regex_rule(None, enabled=True, pattern=pattern,
                                           category="STR", description="")
        self.assertEqual(len(self.editor.draft.regex), 1)


class PinnedSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (repo := os.environ.get("ROCTDOWN_REPO")):
            raise unittest.SkipTest("Set ROCTDOWN_REPO to a read-only checkout with 390920d5.")

        def source(path):
            return subprocess.check_output(
                ["git", "-C", repo, "show", f"{RELEASE_SOURCE}:{path}"]
            )

        cls.original_exact = source(EXACT)
        cls.original_regex = source(REGEX)
        cls.original_editor = source(EDITOR).decode("utf-8-sig")

    def test_origins_of_keys_and_serialization(self):
        text = self.original_editor
        self.assertIn('"source_path, action, match_kind, use_for_dictionary, token_category"', text)
        self.assertIn('Новый Структура("version, rules", 2, МассивПравил)', text)
        self.assertIn('Новый Структура("enabled, pattern, category, description"', text)
        for key in ["regex_rules", "aggressive_mode", "confirmation_mode"]:
            self.assertIn('ОсновнаяСтруктура.Вставить("' + key + '",', text)
        self.assertIn("Возврат ЗаписатьJSON2(ОсновнаяСтруктура);", text)
        bridge = Path(__file__).with_name("SerializeProfile.bsl").read_text(encoding="utf-8")
        for keys in (
            "source_path, action, match_kind, use_for_dictionary, token_category",
            "enabled, pattern, category, description",
            "version, rules",
            "regex_rules",
            "aggressive_mode",
            "confirmation_mode",
        ):
            self.assertIn('"' + keys + '"', text)
            self.assertIn('"' + keys + '"', bridge)
        self.assertIn("ОбъектОбработки.ЗаписатьJSON2(ОсновнаяСтруктура)", bridge)
        for excluded in ("HTTPСоединение", "ХранилищеОбщихНастроек", "Выполнить(",
                         "Вычислить(", "ПолучитьОбъект("):
            self.assertNotIn(excluded, bridge)

    def test_shipped_exact_and_regex_defaults_load_and_roundtrip_without_loss(self):
        exact = json.loads(self.original_exact.decode("utf-8-sig"))
        regex = json.loads(self.original_regex.decode("utf-8-sig"))
        draft = combine_public_defaults(self.original_exact, self.original_regex)
        wire = json.loads(draft.json_preview())
        self.assertEqual(len(wire["rules"]), 779)
        self.assertEqual(len(wire["regex_rules"]), 21)
        self.assertEqual(wire["rules"], exact["rules"])
        self.assertEqual(wire["regex_rules"], regex["rules"])
        self.assertEqual(len({(r.pattern, r.category) for r in draft.regex}), 19)
        self.assertEqual(draft, read_profile(draft.json_preview()))
        self.assertEqual(sum(r.action == "keep" for r in draft.fields), 5)

    def test_restore_defaults_is_not_auto_applied(self):
        synthetic = read_profile(FIXTURE.read_bytes())
        state = EditorState(synthetic, synthetic).restore_defaults(
            self.original_exact, self.original_regex)
        self.assertEqual(state.saved, synthetic)
        self.assertEqual(len(state.draft.fields), 779)
        self.assertEqual(len(state.apply_local().saved.regex), 21)


if __name__ == "__main__":
    unittest.main()
