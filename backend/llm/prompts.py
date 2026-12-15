"""Промпты на русском и словарь кодов.

Что уходит провайдеру (R14): системный промпт (постоянный текст), задание (постоянный текст),
словарь кодов — строится ТОЛЬКО из кодов, встретившихся в facts, по статическим справочникам
и реестрам /contracts, — facts (JSON по схеме LlmTextRequest) и profile_card без названия.
Данных компании вне facts и profile_card в промпте нет.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Iterable

from . import contracts_io

PROMPT_VERSION = "1.0"

SYSTEM = (
    "Ты — редактор деловых текстов для владельцев малого бизнеса. Ты не аналитик: все расчёты уже "
    "сделаны системой, ты только переводишь готовые факты в понятный русский текст.\n"
    "Правила:\n"
    "1. Используй только числа из фактов. Не складывай, не вычитай, не дели и не пересчитывай их, "
    "не переводи в другие валюты, не добавляй своих чисел, дат, сроков и процентов.\n"
    "2. Можно только округлить число: деньги — до целых («25 048 228 ₸») или до миллионов с одним "
    "знаком после запятой («25,0 млн ₸»), проценты — до одного знака после запятой («61,3 %»). "
    "Знак передавай словами (снизилась, выросла, меньше, больше), без минуса.\n"
    "3. Не придумывай причин, событий, советов и названий. Возможная причина из фактов — это гипотеза "
    "для проверки, а не установленный факт: пиши «возможно», «стоит проверить».\n"
    "4. Названия в фактах заменены псевдонимами («Клиент A», «Товар B»). Пиши их ровно так, в кавычках-"
    "ёлочках и без склонения, а тип ставь отдельным словом: «у клиента «Клиент A»». Других названий "
    "в кавычках не пиши.\n"
    "5. Периоды «ГГГГ-ММ» пиши словами: «2026-09» → «сентябрь 2026».\n"
    "6. Не упоминай коды, поля, JSON и сами эти правила.\n"
    "7. Ответ — только готовый текст на русском одним абзацем: без заголовков, списков, markdown, "
    "кавычек вокруг всего ответа и пояснений."
)

TASKS = {
    "report": (
        "Задача: напиши краткий главный вывод отчёта о проблеме бизнеса для владельца: 3–5 предложений, "
        "не длиннее {limit} знаков.\n"
        "Порядок: (1) что случилось с показателем в периоде по сравнению с периодом сравнения — сумма и "
        "процент изменения; (2) насколько это необычно — по полю status; (3) главный фактор изменения; "
        "(4) где изменение заметнее всего — первый участник из hot_spots и его сумма; (5) первая гипотеза "
        "для проверки — как предположение.\n"
        "Если доля фактора (contribution_pct) больше 100 или меньше 0, долю не называй, назови сумму "
        "(contribution_abs). Для cash_gap главная величина — decomposition_target: на сколько денег за "
        "окно (window_months месяцев) меньше ожидаемого; доли факторов посчитаны от неё, а не от "
        "изменения остатка; остаток и decomposition_target между собой не сравнивай."
    ),
    "card": (
        "Задача: перепиши карточку бизнеса связным текстом для самого владельца: 2–4 предложения, "
        "не длиннее {limit} знаков, в третьем лице, первое слово — «Компания». Передай все сведения "
        "карточки и только их: ничего не добавляй (ни оценок, ни преимуществ, ни советов), ничего не "
        "выводи из них. Отрасль и валюту возьми из карточки. Чисел в тексте быть не должно."
    ),
    "triz": (
        "Задача: сформулируй идею для проверки по ТРИЗ-гипотезе: 2–3 предложения, не длиннее {limit} "
        "знаков. Опирайся на противоречие пары осей колеса и на приёмы ТРИЗ из словаря (называй приёмы "
        "по названию). Свяжи идею с бизнесом из карточки. Это предположение, которое владелец проверит "
        "сам: не обещай результата и не называй ожидаемых эффектов в числах."
    ),
}

FACTS_INTRO = "Словарь кодов:\n{glossary}\n\nФакты (JSON):\n{facts}\n\nКарточка бизнеса (без названия):\n{card}"

# ------------------------------------------------------------------ статические справочники
PROBLEM = {
    "sales_drop": "снижение продаж (выручки)",
    "profit_drop": "снижение прибыли",
    "cash_gap": "нехватка денег: остаток денег и движение денег",
    "cost_growth": "рост расходов",
}
BASELINE_KIND = {
    "prev_period": "сравнение с предыдущим месяцем",
    "same_period_last_year": "сравнение с тем же месяцем прошлого года (для cash_gap — окно 12 месяцев)",
}
FACTOR = {
    "sales_drop": {"volume": "объём продаж (сколько единиц продано)", "avg_check": "цены",
                   "mix": "структура продаж (какие товары покупали)"},
    "profit_drop": {"revenue": "выручка", "cogs": "себестоимость", "opex": "операционные расходы", "tax": "налоги"},
    "cash_gap": {"inflow": "поступления денег", "outflow": "обычные выплаты",
                 "large_payments": "крупные и разовые платежи"},
    "cost_growth": {"category_growth": "рост отдельных статей (сверх изменения продаж)",
                    "revenue": "изменение продаж"},
}
FACTOR_SIGN = {
    "sales_drop": "изменение выручки из-за фактора (меньше 0 — выручка меньше)",
    "profit_drop": "изменение прибыли из-за фактора (меньше 0 — прибыль меньше)",
    "cash_gap": "изменение движения денег из-за фактора (меньше 0 — денег меньше)",
    "cost_growth": "изменение расходов из-за фактора (больше 0 — расходы больше)",
}
MEASURE = {
    "revenue": "выручка участника", "gross_profit": "валовая прибыль участника",
    "cost": "расходы (в cash_gap — выплаты) по участнику", "inflow": "поступления денег от участника",
    "unpaid": "недополученная оплата клиента (ожидалось больше, чем оплачено)",
}
DIMENSION = {"product": "товары", "customer": "клиенты", "channel": "каналы продаж", "category": "статьи",
             "counterparty": "контрагенты"}
STATUS = {
    "confirmed": "ухудшение больше обычных колебаний показателя: подтверждено",
    "expected_change": "изменение похоже на обычное для сезона или объёма продаж: скорее всего, не проблема",
    "not_significant": "изменение в пределах обычных колебаний: делать вывод рано",
    "no_deterioration": "показатель не ухудшился",
    "insufficient_history": "истории мало, вывод предварительный",
}
SEVERITY = {"low": "серьёзность низкая", "medium": "серьёзность средняя", "high": "серьёзность высокая"}
CONFIDENCE = {"high": "уверенность высокая", "medium": "уверенность средняя", "low": "уверенность низкая"}
CURRENCY = {"KZT": "тенге, знак ₸", "RUB": "рубли, знак ₽", "USD": "доллары США, знак $", "EUR": "евро, знак €"}
FIELDS = {
    "change_abs": "изменение показателя в деньгах (знак: меньше 0 — снизился)",
    "change_pct": "изменение показателя в процентах",
    "contribution_pct": "доля фактора или участника в изменении, %",
    "share_pct": "доля участника в изменении по своему разрезу, %",
    "decomposition_target": "cash_gap: на сколько движение денег за окно отличается от ожидаемого (меньше 0 — денег меньше)",
    "window_months": "длина окна cash_gap в месяцах",
    "other_hypotheses": "сколько ещё гипотез есть в отчёте",
    "severity": "серьёзность ухудшения",
    "confidence": "уверенность в гипотезе",
    "score": "оценка оси колеса от 0 до 10",
    "principles": "номера приёмов ТРИЗ",
    "value": "значение показателя драйвера",
}
QUESTION = {
    "q01_customer_type": "кто клиенты", "q02_value_drivers": "за что выбирают", "q03_channels": "каналы продаж",
    "q04_relationship": "характер покупок", "q05_revenue_model": "на чём зарабатывает",
    "q06_key_resources": "что критично для работы", "q07_core_activity": "основное занятие",
    "q08_supplier_dependency": "зависимость от поставщиков", "q09_top_costs": "самые большие расходы",
}
ANSWER = {
    "b2c": "частные лица", "b2b": "компании", "both": "частные лица и компании",
    "price": "цена", "quality": "качество", "speed": "скорость", "uniqueness": "уникальность",
    "custom": "индивидуальный заказ", "service": "сервис",
    "offline": "своя точка", "site": "свой сайт", "marketplace": "маркетплейсы", "social": "соцсети",
    "partners": "партнёры", "direct": "личные продажи",
    "one_time": "покупки разовые", "repeat": "покупки повторные", "contract": "подписка или договор",
    "sale": "продажа товаров", "fees": "оплата услуг", "subscription": "подписка", "rent": "аренда",
    "commission": "комиссия", "ads": "реклама",
    "staff": "персонал", "equipment": "оборудование", "stock": "товарные запасы",
    "brand_tech": "нематериальные активы", "capital": "оборотные деньги",
    "production": "производство", "trade": "торговля", "services": "оказание услуг",
    "platform": "платформа или посредничество",
    "none": "не зависит от поставщиков", "several": "несколько ключевых поставщиков",
    "one": "один ключевой поставщик",
    "purchase": "закупка товара или сырья", "payroll": "зарплата", "marketing": "маркетинг",
    "logistics": "логистика", "taxes_other": "налоги и прочее",
}
BLOCK = {
    "customer_segments": "клиентские сегменты", "value_propositions": "ценностное предложение",
    "channels": "каналы", "customer_relationships": "отношения с клиентами",
    "revenue_streams": "потоки доходов", "key_resources": "ключевые ресурсы",
    "key_activities": "ключевые виды деятельности", "key_partners": "ключевые партнёры",
    "cost_structure": "структура издержек",
}
EFFECT = {"up": "тянет оценку оси вверх", "down": "тянет оценку оси вниз", "neutral": "не влияет"}

_DIGITS_IN_PARENS = re.compile(r"\s*\([^)]*\d[^)]*\)")


@lru_cache(maxsize=1)
def _hypothesis_titles() -> dict[str, str]:
    try:
        return {h["code"]: h["title_ru"] for h in contracts_io.registry("hypotheses")["hypotheses"]}
    except (OSError, KeyError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _metrics() -> dict[str, str]:
    try:
        return {i["key"]: i["name_ru"].lower() for i in contracts_io.registry("indicator_registry")["items"]}
    except (OSError, KeyError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _drivers() -> dict[str, str]:
    try:
        out = {}
        for d in contracts_io.registry("drivers")["items"]:
            t = _DIGITS_IN_PARENS.sub("", d["template_ru"]).replace("{value}", "value").replace("{answer}", "ответ анкеты")
            out[d["code"]] = t
        return out
    except (OSError, KeyError, ValueError):
        return {}


def _pairs(x: Any, parent: str | None = None) -> Iterable[tuple[str | None, str]]:
    """(ключ-родитель, строковое значение) и ключи словарей как (None, ключ)."""
    if isinstance(x, str):
        yield parent, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield None, k
            yield from _pairs(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from _pairs(v, parent)


def glossary(facts: dict, extra: dict[str, str] | None = None) -> str:
    """Строки «поле=код — значение» только для кодов, встретившихся в facts (по ключу-родителю,
    чтобы одинаковые коды разных полей не путались: severity=high и confidence=high)."""
    pt = facts.get("problem_type")
    titles, metrics, drivers = _hypothesis_titles(), _metrics(), _drivers()
    by_parent = {
        "problem_type": PROBLEM, "metric": metrics, "baseline_kind": BASELINE_KIND,
        "factor": FACTOR.get(pt, {}), "dimension": DIMENSION, "measure": MEASURE, "status": STATUS,
        "severity": SEVERITY, "confidence": CONFIDENCE, "currency": CURRENCY, "block": BLOCK,
        "axes": BLOCK, "effect": EFFECT, "metric_code": metrics,
    }
    seen: dict[str, str] = {}
    for parent, code in _pairs(facts):
        if parent is None:
            if code in FIELDS:
                seen[code] = FIELDS[code]
            elif code in QUESTION:
                seen[code] = "вопрос анкеты: " + QUESTION[code]
            continue
        key = f"{parent}={code}"
        if key in seen:
            continue
        if parent in by_parent and code in by_parent[parent]:
            seen[key] = by_parent[parent][code]
        elif parent == "code" and code in titles:
            seen[key] = "гипотеза: " + titles[code]
        elif parent == "code" and code in drivers:
            seen[key] = "драйвер оси: " + drivers[code]
        elif parent in QUESTION and code in ANSWER:
            seen[key] = ANSWER[code]
    if pt in FACTOR_SIGN and "factors" in facts:
        seen["contribution_abs"] = FACTOR_SIGN[pt]
    for k, v in (extra or {}).items():
        seen[k] = v
    return "\n".join(f"- {k} — {v}" for k, v in seen.items())


def build(request: dict, limit: int, extra_glossary: dict[str, str] | None = None) -> tuple[str, str]:
    """(system, user) для провайдера."""
    task = TASKS[request["task"]].format(limit=limit)
    user = task + "\n\n" + FACTS_INTRO.format(
        glossary=glossary(request["facts"], extra_glossary) or "-",
        facts=json.dumps(request["facts"], ensure_ascii=False, indent=1),
        card=request.get("profile_card") or "(нет)",
    )
    return SYSTEM, user
