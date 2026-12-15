"""Сборка карточки бизнеса (до 800 знаков) из ответов анкеты.

Шаблон детерминированный: одинаковые ответы дают побуквенно одинаковый текст.
Фраза строится на каждый вопрос отдельно; «Затрудняюсь ответить» и ещё не
заданные вопросы в карточку не попадают (факты не выдумываются).

Два варианта:
  * build_card_text(..., include_name=True)  — для владельца, как в примере ТЗ;
  * card_for_llm(...)                        — без названия компании, для внешней
    языковой модели (Паспорт, раздел 4).
"""
from __future__ import annotations

import re
from typing import Any, Mapping

CARD_MAX_LEN = 800

CURRENCY_RU = {"KZT": "тенге", "RUB": "рубли", "USD": "доллары", "EUR": "евро"}

# Фразы подобраны без внутренних «и», чтобы перечисления читались однозначно.
_PHRASES: dict[str, dict[str, str]] = {
    "q02_value_drivers": {
        "price": "цену",
        "quality": "качество",
        "speed": "скорость",
        "uniqueness": "уникальность",
        "custom": "индивидуальный заказ",
        "service": "сервис",
    },
    "q03_channels": {
        "offline": "свою точку",
        "site": "свой сайт",
        "marketplace": "маркетплейсы",
        "social": "соцсети",
        "partners": "партнёров",
        "direct": "личные продажи",
    },
    "q05_revenue_model": {
        "sale": "продаже товаров",
        "fees": "оплате услуг",
        "subscription": "подписке",
        "rent": "аренде",
        "commission": "комиссии",
        "ads": "рекламе",
    },
    "q06_key_resources": {
        "staff": "персонал",
        "equipment": "оборудование",
        "stock": "товарные запасы",
        "brand_tech": "нематериальные активы",
        "capital": "оборотные деньги",
    },
    "q09_top_costs": {
        "purchase": "закупка товара или сырья",
        "payroll": "зарплата",
        "rent": "аренда",
        "marketing": "маркетинг",
        "logistics": "логистика",
        "taxes_other": "налоги и прочее",
    },
}

_SINGLE: dict[str, dict[str, str]] = {
    "q01_customer_type": {
        "b2c": "Клиенты: частные лица.",
        "b2b": "Клиенты: компании.",
        "both": "Клиенты: частные лица и компании.",
    },
    "q04_relationship": {
        "one_time": "Покупки в основном разовые.",
        "repeat": "Покупки повторные.",
        "contract": "Клиенты покупают по подписке или договору.",
    },
    "q07_core_activity": {
        "production": "Основное занятие: производство.",
        "trade": "Основное занятие: торговля.",
        "services": "Основное занятие: оказание услуг.",
        "platform": "Основное занятие: платформа или посредничество.",
    },
    "q08_supplier_dependency": {
        "none": "Не зависит от поставщиков.",
        "several": "Зависит от нескольких ключевых поставщиков.",
        "one": "Зависит от одного ключевого поставщика.",
    },
}

_MULTI_TEMPLATE: dict[str, str] = {
    "q02_value_drivers": "Выбирают за {}.",
    "q03_channels": "Продаёт через {}.",
    "q05_revenue_model": "Зарабатывает на {}.",
    "q06_key_resources": "Критично для работы: {}.",
    "q09_top_costs": "Самые большие расходы: {}.",
}

_SENTENCE_ORDER = (
    "q01_customer_type",
    "q02_value_drivers",
    "q03_channels",
    "q04_relationship",
    "q05_revenue_model",
    "q07_core_activity",
    "q06_key_resources",
    "q08_supplier_dependency",
    "q09_top_costs",
)


def join_ru(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " и " + items[-1]


def _header(name: str | None, industry: str, currency: str) -> str:
    cur = CURRENCY_RU[currency]
    if name:
        return f"Компания «{name}» ({industry}, {cur})."
    return f"Компания ({industry}, {cur})."


def _sentence(key: str, value: Any) -> str | None:
    if value is None:
        return None
    if key in _SINGLE:
        return _SINGLE[key][value]
    phrases = _PHRASES[key]
    # коды идут в каноническом порядке уже после нормализации; на всякий случай
    # упорядочиваем по порядку фраз
    ordered = [phrases[c] for c in phrases if c in set(value)]
    return _MULTI_TEMPLATE[key].format(join_ru(ordered))


def _assemble(header: str, answers: Mapping[str, Any]) -> str:
    parts = [header]
    for key in _SENTENCE_ORDER:
        if key in answers:
            s = _sentence(key, answers[key])
            if s:
                parts.append(s)
    # страховка: при нарушении лимита отбрасываем последние предложения, шапку не трогаем
    while len(parts) > 1 and len(" ".join(parts)) > CARD_MAX_LEN:
        parts.pop()
    return " ".join(parts)


def build_card_text(
    answers: Mapping[str, Any],
    name: str,
    industry: str,
    currency: str,
    include_name: bool = True,
) -> str:
    """Карточка бизнеса. Ответы должны быть уже нормализованы (normalize_answers)."""
    return _assemble(_header(name if include_name else None, industry, currency), answers)


def card_for_llm(answers: Mapping[str, Any], industry: str, currency: str) -> str:
    """Карточка без названия компании для внешней языковой модели."""
    return _assemble(_header(None, industry, currency), answers)


def strip_company_name(text: str, name: str) -> str:
    """Убирает название из текста, правленного владельцем вручную.

    Заменяет точные вхождения названия (в кавычках и без) на слово «компания».
    Склонённые формы названия не ловятся — см. открытые вопросы в выходном пакете.
    """
    if not name:
        return text
    pattern = re.compile(
        r"(?:компания\s+)?(?:[«\"']\s*)?" + re.escape(name) + r"(?:\s*[»\"'])?", re.IGNORECASE
    )

    def repl(m: re.Match) -> str:
        at_sentence_start = m.start() == 0 or text[: m.start()].rstrip().endswith((".", "!", "?"))
        return "Компания" if at_sentence_start else "компания"

    return pattern.sub(repl, text)
