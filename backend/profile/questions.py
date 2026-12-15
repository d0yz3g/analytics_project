"""Финальные тексты девяти вопросов анкеты «Профиль бизнеса» (Приложение А v3).

Коды ответов и ключи берутся из Паспорта проекта, раздел 7. Здесь же канонический
порядок вариантов: он используется при нормализации ответов и сборке карточки,
чтобы одинаковый набор ответов всегда давал одинаковый результат.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TOTAL_QUESTIONS = 9
UNSURE_LABEL_RU = "Затрудняюсь ответить"

# Порядок блоков шаблона Остервальдера (как в WheelSnapshot из Паспорта, раздел 6).
BLOCKS: tuple[str, ...] = (
    "customer_segments",
    "value_propositions",
    "channels",
    "customer_relationships",
    "revenue_streams",
    "key_resources",
    "key_activities",
    "key_partners",
    "cost_structure",
)


@dataclass(frozen=True)
class Option:
    code: str
    label_ru: str


@dataclass(frozen=True)
class Question:
    number: int
    key: str
    block: str
    block_ru: str
    text_ru: str
    help_ru: str
    kind: Literal["single", "multi"]
    max_select: int
    options: tuple[Option, ...]

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(o.code for o in self.options)

    @property
    def hint_ru(self) -> str:
        if self.kind == "single":
            return "Выберите один вариант"
        if self.max_select >= len(self.options):
            return "Можно выбрать несколько вариантов"
        return f"Можно выбрать до {self.max_select} вариантов"

    def to_public_dict(self) -> dict:
        """Описание вопроса для интерфейса (сам интерфейс в эту часть не входит)."""
        return {
            "number": self.number,
            "key": self.key,
            "block": self.block,
            "block_ru": self.block_ru,
            "text_ru": self.text_ru,
            "help_ru": self.help_ru,
            "hint_ru": self.hint_ru,
            "kind": self.kind,
            "max_select": self.max_select,
            "options": [{"code": o.code, "label_ru": o.label_ru} for o in self.options],
            "unsure_label_ru": UNSURE_LABEL_RU,
        }


def _opts(*pairs: tuple[str, str]) -> tuple[Option, ...]:
    return tuple(Option(code, label) for code, label in pairs)


QUESTIONS: tuple[Question, ...] = (
    Question(
        1, "q01_customer_type", "customer_segments", "Потребительские сегменты",
        "Кто ваши клиенты?",
        "Выберите, кто чаще всего у вас покупает.",
        "single", 1,
        _opts(("b2c", "Частные лица"), ("b2b", "Компании"), ("both", "И те и другие")),
    ),
    Question(
        2, "q02_value_drivers", "value_propositions", "Ценностные предложения",
        "Почему клиенты выбирают вас?",
        "Отметьте главные причины, по которым вас выбирают.",
        "multi", 3,
        _opts(
            ("price", "Цена"),
            ("quality", "Качество"),
            ("speed", "Скорость и удобство"),
            ("uniqueness", "Уникальность или бренд"),
            ("custom", "Индивидуальный заказ"),
            ("service", "Сервис и поддержка"),
        ),
    ),
    Question(
        3, "q03_channels", "channels", "Каналы сбыта",
        "Где клиенты вас находят и покупают?",
        "Отметьте все места, где клиенты вас находят и покупают.",
        "multi", 6,
        _opts(
            ("offline", "Своя точка"),
            ("site", "Свой сайт"),
            ("marketplace", "Маркетплейсы"),
            ("social", "Соцсети и мессенджеры"),
            ("partners", "Через партнёров и дилеров"),
            ("direct", "Личные продажи"),
        ),
    ),
    Question(
        4, "q04_relationship", "customer_relationships", "Взаимоотношения с клиентами",
        "Как клиенты покупают?",
        "Выберите, как покупает большинство ваших клиентов.",
        "single", 1,
        _opts(
            ("one_time", "Чаще разово"),
            ("repeat", "Регулярно повторяют покупки"),
            ("contract", "По подписке или договору"),
        ),
    ),
    Question(
        5, "q05_revenue_model", "revenue_streams", "Потоки поступления доходов",
        "Как вы зарабатываете?",
        "Отметьте всё, за что клиенты платят вам деньги.",
        "multi", 6,
        _opts(
            ("sale", "Продажа товаров"),
            ("fees", "Оплата услуг"),
            ("subscription", "Подписка"),
            ("rent", "Аренда"),
            ("commission", "Комиссия или посредничество"),
            ("ads", "Реклама"),
        ),
    ),
    Question(
        6, "q06_key_resources", "key_resources", "Ключевые ресурсы",
        "Что критично для работы?",
        "Отметьте то, без чего бизнес быстро остановится.",
        "multi", 3,
        _opts(
            ("staff", "Персонал"),
            ("equipment", "Оборудование и помещения"),
            ("stock", "Товарные запасы"),
            ("brand_tech", "Бренд, технологии, права"),
            ("capital", "Оборотные деньги"),
        ),
    ),
    Question(
        7, "q07_core_activity", "key_activities", "Ключевые виды деятельности",
        "Чем вы в основном занимаетесь?",
        "Выберите основное занятие, а не всё, что вы делаете.",
        "single", 1,
        _opts(
            ("production", "Производство"),
            ("trade", "Торговля"),
            ("services", "Оказание услуг"),
            ("platform", "Платформа или посредничество"),
        ),
    ),
    Question(
        8, "q08_supplier_dependency", "key_partners", "Ключевые партнёры",
        "Зависите ли вы от поставщиков?",
        "Подумайте, насколько сложно быстро заменить ваших поставщиков.",
        "single", 1,
        _opts(
            ("none", "Не зависим"),
            ("several", "От нескольких ключевых"),
            ("one", "От одного ключевого"),
        ),
    ),
    Question(
        9, "q09_top_costs", "cost_structure", "Структура издержек",
        "Какие расходы самые большие?",
        "Отметьте статьи, на которые уходит больше всего денег.",
        "multi", 3,
        _opts(
            ("purchase", "Закупка товара или сырья"),
            ("payroll", "Зарплата"),
            ("rent", "Аренда"),
            ("marketing", "Маркетинг"),
            ("logistics", "Логистика"),
            ("taxes_other", "Налоги и прочее"),
        ),
    ),
)

QUESTIONS_BY_KEY: dict[str, Question] = {q.key: q for q in QUESTIONS}
QUESTIONS_BY_NUMBER: dict[int, Question] = {q.number: q for q in QUESTIONS}
ANSWER_KEYS: tuple[str, ...] = tuple(q.key for q in QUESTIONS)

assert len(QUESTIONS) == TOTAL_QUESTIONS
assert tuple(q.block for q in QUESTIONS) == BLOCKS


def questions_as_dicts() -> list[dict]:
    return [q.to_public_dict() for q in QUESTIONS]
