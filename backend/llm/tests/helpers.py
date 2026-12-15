"""Общие заготовки тестов Ч19: поддельный провайдер и «хорошие» ответы без сети."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.llm.config import LlmConfig
from backend.llm.facade import LlmFacade
from backend.llm.providers import ProviderError

FIX = Path(__file__).parent / "fixtures"
NAMES = ["agency_cash_gap_client_nonpayment", "coffee_sales_drop_delivery", "cosmetics_sales_drop_premium_mix",
         "mebel_cost_growth_logistics", "stroymat_profit_drop_supplier_price"]
MONTH_PREP = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре",
              "ноябре", "декабре"]


def load(rel: str):
    return json.loads((FIX / rel).read_text(encoding="utf-8"))


def diagnosis(name: str) -> dict:
    return load(f"diagnoses/{name}.json")


def report(name: str) -> dict:
    return load(f"reports/{name}.report.json")


def cards() -> list[dict]:
    return load("cards.json")


def facts_from_prompt(user: str) -> dict:
    """Извлекает JSON фактов из промпта (так же, как его видит модель)."""
    m = re.search(r"Факты \(JSON\):\n(\{.*?\n\})\n", user, flags=re.S)
    return json.loads(m.group(1))


def mln(v: float) -> str:
    return f"{abs(v) / 1e6:.1f}".replace(".", ",") + " млн ₸"


def pct(v: float) -> str:
    return f"{abs(v):.1f}".replace(".", ",") + " %"


def good_report_text(f: dict) -> str:
    """Текст, который написала бы аккуратная модель: только числа фактов, псевдонимы в ёлочках."""
    y, mth = f["period"].split("-")
    word = "снизился" if f["change_abs"] < 0 else "вырос"
    parts = [f"В {MONTH_PREP[int(mth) - 1]} {y} показатель {word} на {mln(f['change_abs'])} ({pct(f['change_pct'])})."]
    if f.get("status") == "confirmed":
        parts.append("Это больше обычных колебаний, ухудшение подтверждено.")
    top = max(f["factors"], key=lambda x: x.get("contribution_pct") or 0)
    if 0 < (top.get("contribution_pct") or 0) <= 100:
        parts.append(f"Главный фактор даёт {pct(top['contribution_pct'])} изменения.")
    else:
        parts.append(f"Главный фактор изменил показатель на {mln(top['contribution_abs'])}.")
    if f.get("hot_spots"):
        s = f["hot_spots"][0]
        parts.append(f"Сильнее всего изменение заметно у «{s['member']}»: {mln(s['contribution_abs'])}.")
    parts.append("Возможную причину стоит проверить в первую очередь.")
    return " ".join(parts)


GOOD_CARD = ("Компания работает с частными лицами и продаёт через собственные каналы. Клиенты возвращаются "
             "за повторными покупками, а основные расходы приходятся на закупку и зарплату.")
GOOD_TRIZ = ("Можно попробовать приём «Вынесение»: передать подрядчику часть работ, которая сильнее всего "
             "нагружает издержки, и сравнить маржу до и после.")


class FakeProvider:
    """Поддельный провайдер. script — список ответов по порядку: строка, функция(user) → строка,
    или исключение ProviderError."""

    name = "fake"
    model = "fake-1"

    def __init__(self, *script):
        self.script = list(script)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, timeout: float) -> str:
        self.calls.append((system, user))
        item = self.script[min(len(self.calls), len(self.script)) - 1] if self.script else ""
        if isinstance(item, Exception):
            raise item
        return item(user) if callable(item) else item


def smart_good(user: str) -> str:
    if "главный вывод отчёта" in user:
        return good_report_text(facts_from_prompt(user))
    if "карточку бизнеса" in user:
        return GOOD_CARD
    return GOOD_TRIZ


def timeout_error() -> ProviderError:
    return ProviderError("таймаут", retryable=True, kind="timeout")


@pytest.fixture
def cfg() -> LlmConfig:
    return LlmConfig(provider="none", timeout=1.0, retries=1, cache="memory")


def facade_with(*script, cfg: LlmConfig | None = None, fallback=None) -> tuple[LlmFacade, FakeProvider]:
    p = FakeProvider(*script)
    c = cfg or LlmConfig(provider="none", timeout=1.0, retries=1, cache="memory")
    return LlmFacade(c, provider=p, fallback_provider=fallback), p
