"""Валидация и нормализация ответов анкеты и полей компании.

Правила ответа (Паспорт, раздел 7):
  * ключ отсутствует  -> вопрос ещё не пройден;
  * значение None     -> «Затрудняюсь ответить» (это полноценный ответ);
  * одиночный выбор   -> строка-код;
  * множественный     -> непустой список уникальных кодов, не длиннее max_select.
После нормализации коды множественного выбора идут в каноническом порядке
вариантов, поэтому набор {a, b} и {b, a} даёт одинаковый профиль.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from .questions import ANSWER_KEYS, QUESTIONS_BY_KEY, Question

CURRENCIES: tuple[str, ...] = ("KZT", "RUB", "USD", "EUR")
# company_id — UUID (common.schema.json#/$defs/uuid).
# Пределы name и industry уже контрактных (200): при 80 и 40 самая длинная
# карточка гарантированно влезает в 800 знаков целиком (test_card.py).
# Расхождение с Company вынесено в запрос на изменение контракта.
NAME_MAX_LEN = 80
INDUSTRY_MAX_LEN = 40


@dataclass(frozen=True)
class Issue:
    code: str
    field: str
    message_ru: str

    def to_dict(self) -> dict:
        return {"code": self.code, "field": self.field, "message_ru": self.message_ru}


class ProfileValidationError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = list(issues)
        text = "; ".join(f"{i.field}: {i.code}" for i in self.issues)
        super().__init__(text or "ошибка валидации")


def validate_answer(question: Question, value: Any) -> list[Issue]:
    key = question.key
    if value is None:
        return []
    if question.kind == "single":
        if not isinstance(value, str):
            return [Issue("bad_type", key, "Ожидается один вариант ответа.")]
        if value not in question.codes:
            return [Issue("unknown_code", key, f"Неизвестный вариант ответа: {value!r}.")]
        return []
    # multi
    if not isinstance(value, (list, tuple)):
        return [Issue("bad_type", key, "Ожидается список вариантов ответа.")]
    if len(value) == 0:
        return [Issue("empty_list", key, "Пустой список: для «Затрудняюсь ответить» передайте null.")]
    issues: list[Issue] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            issues.append(Issue("bad_type", key, "Варианты ответа должны быть строками-кодами."))
            continue
        if item not in question.codes:
            issues.append(Issue("unknown_code", key, f"Неизвестный вариант ответа: {item!r}."))
        elif item in seen:
            issues.append(Issue("duplicate_code", key, f"Вариант выбран дважды: {item!r}."))
        seen.add(item)
    if not issues and len(value) > question.max_select:
        issues.append(
            Issue("too_many", key, f"Можно выбрать не больше {question.max_select} вариантов.")
        )
    return issues


def validate_answers(answers: Mapping[str, Any], require_complete: bool = False) -> list[Issue]:
    if not isinstance(answers, Mapping):
        return [Issue("bad_type", "answers", "Ответы должны быть объектом «ключ: ответ».")]
    issues: list[Issue] = []
    for key in answers:
        if key not in QUESTIONS_BY_KEY:
            issues.append(Issue("unknown_key", str(key), f"Неизвестный вопрос: {key!r}."))
    for key in ANSWER_KEYS:
        if key in answers:
            issues.extend(validate_answer(QUESTIONS_BY_KEY[key], answers[key]))
        elif require_complete:
            issues.append(Issue("missing_answer", key, "Нет ответа на вопрос."))
    return issues


def normalize_answer(question: Question, value: Any) -> Any:
    """Приводит уже валидный ответ к каноническому виду (проверку не делает)."""
    if value is None or question.kind == "single":
        return value
    chosen = set(value)
    return [code for code in question.codes if code in chosen]


def normalize_answers(answers: Mapping[str, Any], require_complete: bool = False) -> dict[str, Any]:
    issues = validate_answers(answers, require_complete=require_complete)
    if issues:
        raise ProfileValidationError(issues)
    return {
        key: normalize_answer(QUESTIONS_BY_KEY[key], answers[key])
        for key in ANSWER_KEYS
        if key in answers
    }


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.split())


def normalize_company_fields(
    company_id: Any, name: Any, industry: Any, currency: Any
) -> tuple[str, str, str, str]:
    issues: list[Issue] = []
    cid = _clean_text(company_id)
    try:
        cid = str(uuid.UUID(cid)) if cid and len(cid) == 36 else None
    except ValueError:
        cid = None
    if not cid:
        issues.append(Issue("bad_company_id", "company_id", "Идентификатор компании должен быть UUID."))
    nm = _clean_text(name)
    if not nm or len(nm) > NAME_MAX_LEN:
        issues.append(Issue("bad_name", "name", f"Название: от 1 до {NAME_MAX_LEN} знаков."))
    ind = _clean_text(industry)
    if not ind or len(ind) > INDUSTRY_MAX_LEN:
        issues.append(Issue("bad_industry", "industry", f"Отрасль: от 1 до {INDUSTRY_MAX_LEN} знаков."))
    if currency not in CURRENCIES:
        issues.append(Issue("bad_currency", "currency", f"Валюта: одна из {', '.join(CURRENCIES)}."))
    if issues:
        raise ProfileValidationError(issues)
    return cid, nm, ind, currency  # type: ignore[return-value]
