"""Offline contract of the upstream ROCTUP v1.10.0 rule editor; no DB or transport."""
from dataclasses import dataclass, replace
import json
import re

MAX_BYTES = 1_048_576
MAX_EXACT = 4096
MAX_REGEX = 128
MAX_PATTERN = 512
MAX_DESCRIPTION = 256
CATEGORY = re.compile(r"[A-Z][A-Z0-9_]{0,23}\Z")
DEFAULT_CONNECTION_LABEL = "Отключено"
UPSTREAM_KEYS = (
    "version", "rules", "regex_rules", "aggressive_mode", "confirmation_mode"
)


class ValidationError(ValueError):
    """Messages identify a field/row, never include the supplied field value."""


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError("Повторяющийся ключ в файле правил.")
        result[key] = value
    return result


def _unexpected_constant(_):
    raise ValidationError("Числовая константа недопустима в JSON.")


def _bounded_int(value):
    if len(value) > 20:
        raise ValidationError("Число в файле правил слишком длинное.")
    return int(value)


def _parse(raw):
    if not isinstance(raw, (bytes, str)):
        raise ValidationError("Нужен JSON UTF-8.")
    try:
        if len(raw) > MAX_BYTES:
            raise ValidationError("Файл правил превышает 1 МиБ.")
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8-sig")
        elif len(raw.encode("utf-8")) > MAX_BYTES:
            raise ValidationError("Файл правил превышает 1 МиБ.")
        return json.loads(raw.removeprefix("\ufeff"), object_pairs_hook=_unique_pairs,
                          parse_constant=_unexpected_constant, parse_int=_bounded_int)
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        raise ValidationError("Не удалось прочитать файл правил как JSON UTF-8.") from None


def _record(record, required, optional=(), location="Профиль"):
    if (type(record) is not dict or not set(required) <= record.keys()
            or record.keys() - set(required) - set(optional)):
        raise ValidationError(f"{location}: неполный или неизвестный набор полей.")
    return record


def _bool(value, field):
    if type(value) is not bool:
        raise ValidationError(f"{field}: ожидается логическое значение.")
    return value


def _str(value, field, limit, *, allow_empty=False):
    if (type(value) is not str or len(value) > limit or
            (not allow_empty and (not value or value.isspace()))):
        raise ValidationError(f"{field}: недопустимая длина или тип.")
    if any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValidationError(f"{field}: недопустимый символ.")
    return value


def _category(value, field, *, allow_empty=False):
    value = _str(value, field, 24, allow_empty=allow_empty)
    if value or not allow_empty:
        if not CATEGORY.fullmatch(value):
            raise ValidationError(f"{field}: неверная категория токена.")
    return value


def _list(value, size, where):
    if type(value) is not list or len(value) > size:
        raise ValidationError(f"{where}: ожидается массив до {size} строк.")
    return value


def _version(data, version):
    if type(data["version"]) is not int or data["version"] != version:
        raise ValidationError("Версия файла правил не поддерживается.")


@dataclass(frozen=True)
class FieldRule:
    source_path: str
    action: str
    match_kind: str
    use_for_dictionary: bool
    token_category: str

    def wire(self):
        return dict(self.__dict__)


@dataclass(frozen=True)
class RegexRule:
    enabled: bool
    pattern: str
    category: str
    description: str

    def wire(self):
        return dict(self.__dict__)


def _fields(value):
    out, seen = [], set()
    for number, item in enumerate(_list(value, MAX_EXACT, "Правила"), 1):
        where = f"Правило {number}"
        r = _record(item, ("source_path", "action", "match_kind", "use_for_dictionary",
                           "token_category"), location=where)
        path = _str(r["source_path"], where, 256)
        parts = path.split(".")
        if not (3 <= len(parts) <= 4 and all(part.isidentifier() for part in parts)):
            raise ValidationError(f"{where}: ожидается путь к полю метаданных.")
        if path.casefold() in seen:
            raise ValidationError(f"{where}: путь к полю повторяется.")
        seen.add(path.casefold())
        if r["match_kind"] != "exact_source" or r["action"] not in ("anonymize", "keep"):
            raise ValidationError(f"{where}: неизвестный тип правила.")
        out.append(FieldRule(path, r["action"], r["match_kind"],
                             _bool(r["use_for_dictionary"], where),
                             _category(r["token_category"], where, allow_empty=True)))
    return tuple(out)


def _regex(value):
    out = []
    for number, item in enumerate(_list(value, MAX_REGEX, "Регулярные выражения"), 1):
        where = f"Regex {number}"
        r = _record(item, ("enabled", "pattern", "category", "description"), location=where)
        pattern = _str(r["pattern"], where, MAX_PATTERN)
        category = _category(r["category"], where)
        # Preserve duplicate regex patterns with separate upstream descriptions and row IDs.
        # Compile for syntax only. Never run expressions against any strings.
        # This is not a replacement for validation with upstream's RegexHelper engine.
        try:
            re.compile(pattern)
        except (re.error, OverflowError, RecursionError):
            raise ValidationError(f"{where}: не удалось разобрать выражение.") from None
        out.append(RegexRule(_bool(r["enabled"], where), pattern, category,
                             _str(r["description"], where, MAX_DESCRIPTION, allow_empty=True)))
    return tuple(out)


@dataclass(frozen=True)
class RuleProfile:
    fields: tuple[FieldRule, ...] = ()
    regex: tuple[RegexRule, ...] = ()
    aggressive: bool = False
    confirmation: bool = False

    def wire(self):
        # Exact upstream Form Module export layout, not the database storage layout.
        return dict(version=2, rules=[r.wire() for r in self.fields],
                    regex_rules=[r.wire() for r in self.regex], aggressive_mode=self.aggressive,
                    confirmation_mode=self.confirmation)

    def json_preview(self):
        """Serializes the offline settings profile, not 1C rows, mappings or payloads."""
        wire = self.wire()
        validate_wire(wire)
        body = json.dumps(wire, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if len(body.encode("utf-8")) > MAX_BYTES:
            raise ValidationError("Готовый профиль превышает 1 МиБ.")
        return body

    def field_view(self, query="", decision=None):
        """Filter only a view of metadata names; does not drop hidden rules on save."""
        q = query.strip().casefold()
        return tuple(r for r in self.fields if q in r.source_path.casefold()
                     and (decision is None or decision == r.action))

    def edit_field_action(self, path, action):
        match = [r for r in self.fields if r.source_path.casefold() == path.casefold()]
        if len(match) != 1:
            raise ValidationError("Не удалось однозначно определить строку.")
        data = self.wire()
        row = dict(match[0].wire(), action=action)
        data["rules"] = [row if x["source_path"] == match[0].source_path else x
                         for x in data["rules"]]
        return validate_wire(data)


def validate_wire(data):
    data = _record(data, ("version", "rules"), UPSTREAM_KEYS[2:])
    _version(data, 2)
    return RuleProfile(_fields(data["rules"]), _regex(data.get("regex_rules", [])),
                       _bool(data.get("aggressive_mode", False), "aggressive_mode"),
                       _bool(data.get("confirmation_mode", False), "confirmation_mode"))


def read_profile(raw):
    return validate_wire(_parse(raw))


def combine_public_defaults(exact_rule_template, regex_rule_template):
    exact = read_profile(exact_rule_template)
    regex = _record(_parse(regex_rule_template), ("version", "rules"), location="Regex")
    _version(regex, 1)
    return replace(exact, regex=_regex(regex["rules"]))


@dataclass(frozen=True)
class EditorState:
    """Staged settings are local-only; changing them cannot affect a running session."""
    saved: RuleProfile
    draft: RuleProfile
    locked: bool = False

    def _assert_local(self):
        if self.locked:
            raise ValidationError("Сначала отключитесь, чтобы редактировать профиль.")

    def load_draft(self, raw):
        self._assert_local()
        return replace(self, draft=read_profile(raw))

    def edit_field_action(self, path, action):
        self._assert_local()
        return replace(self, draft=self.draft.edit_field_action(path, action))

    def set_modes(self, *, aggressive, confirmation):
        self._assert_local()
        return replace(self, draft=replace(self.draft,
                       aggressive=_bool(aggressive, "aggressive_mode"),
                       confirmation=_bool(confirmation, "confirmation_mode")))

    def put_regex_rule(self, index, **fields):
        """Pass index=None to add a draft row, or an existing zero-based index to replace."""
        self._assert_local()
        data = self.draft.wire()
        rules = data["regex_rules"]
        if index is None:
            rules.append(fields)
        elif type(index) is int and 0 <= index < len(rules):
            rules[index] = fields
        else:
            raise ValidationError("Строка Regex не найдена.")
        return replace(self, draft=validate_wire(data))

    def remove_regex_rule(self, index):
        self._assert_local()
        data = self.draft.wire()
        rules = data["regex_rules"]
        if type(index) is not int or not 0 <= index < len(rules):
            raise ValidationError("Строка Regex не найдена.")
        del rules[index]
        return replace(self, draft=validate_wire(data))

    def discard(self):
        self._assert_local()
        return replace(self, draft=self.saved)

    def restore_defaults(self, public_exact_template, public_regex_template):
        self._assert_local()
        return replace(self, draft=combine_public_defaults(public_exact_template,
                                                          public_regex_template))

    def apply_local(self):
        self._assert_local()
        # Validate before commit; a rejected draft cannot mutate saved settings.
        checked = validate_wire(self.draft.wire())
        checked.json_preview()  # Also enforce the serialized limit before committing.
        return replace(self, saved=checked, draft=checked)

    def status(self):
        return {
            "label": "Редактирование недоступно" if self.locked else DEFAULT_CONNECTION_LABEL,
            "profile_source": "Черновик" if self.draft != self.saved else "Локальный профиль",
            "field_rules": len(self.draft.fields),
            "regex_rules": len(self.draft.regex),
            "privacy": "Применение не подтверждено; профиль не меняет прокси.",
        }
