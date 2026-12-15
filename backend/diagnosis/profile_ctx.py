"""Влияние профиля на диагностику (читает правила Ч5 через backend.profile.resolve_impact).

Профиль только добавляет: базовые разрезы остаются, правила включают дополнительные,
поднимают приоритет гипотез и статей расходов. Сезонность из анкеты не берётся (решение
паспорта): она определяется по данным в seasonal.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from backend.profile import resolve_impact

BASE_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "sales_drop": ("product", "channel"),
    "profit_drop": ("product", "category"),
    "cash_gap": ("counterparty", "category"),
    "cost_growth": ("category",),
}
LEVEL = {"low": 1, "medium": 2, "high": 3}

# Сопоставление свободных названий с кодами анкеты по ключевым словам [допущение].
# Нужно только для подбора гипотез; порядок важен (первое совпадение).
CHANNEL_KEYWORDS: list[tuple[str, str]] = [
    ("marketplace", r"маркетплейс|kaspi|каспи|wildberries|ozon|озон|lamoda"),
    ("site", r"сайт|интернет-магазин|онлайн-магазин|site|web"),
    ("social", r"instagram|инстаграм|соцсет|telegram|телеграм|whatsapp|tiktok|vk|вконтакте"),
    ("partners", r"агрегатор|партн[её]р|дилер|агент|glovo|wolt|яндекс"),
    ("direct", r"прям|менеджер|договор|тендер|b2b"),
    ("offline", r"зал|магазин|шоурум|навынос|офлайн|точк|касс|салон|склад"),
]
COST_KEYWORDS: list[tuple[str, str]] = [
    ("marketing", r"реклам|маркетинг|продвиж|smm|таргет|контекст"),
    ("logistics", r"логист|достав|транспорт|перевоз|топлив|грузо"),
    ("payroll", r"зарплат|фот|оплата труда|преми|персонал|подрядчик"),
    ("rent", r"аренд"),
    ("taxes_other", r"налог|взнос|пошлин"),
    ("purchase", r"закуп|сырь|материал|товар|фурнитур"),
]


def classify(name: str | None, table: list[tuple[str, str]]) -> str | None:
    if not name:
        return None
    low = name.lower()
    for code, pat in table:
        if re.search(pat, low):
            return code
    return None


@dataclass
class ProfileContext:
    used: bool
    answers: dict[str, Any] = field(default_factory=dict)
    impact: dict[str, Any] = field(default_factory=dict)

    def dimensions(self, problem_type: str) -> list[str]:
        dims = list(BASE_DIMENSIONS[problem_type])
        if self.used:
            for d in self.impact.get("enabled_dimensions", {}).get(problem_type, []):
                if d not in dims:
                    dims.append(d)
        return dims

    def profile_dimensions(self, problem_type: str) -> list[str]:
        base = set(BASE_DIMENSIONS[problem_type])
        return [d for d in self.dimensions(problem_type) if d not in base]

    def boost(self, problem_type: str, codes) -> str | None:
        """Наибольший уровень поднятия среди кодов гипотез Ч5 (или None)."""
        if not self.used:
            return None
        best = None
        for b in self.impact.get("hypothesis_boosts", []):
            if b["problem_type"] == problem_type and b["hypothesis_code"] in codes:
                if best is None or LEVEL[b["boost"]] > LEVEL[best]:
                    best = b["boost"]
        return best

    def cost_priority(self) -> list[str]:
        return list(self.impact.get("cost_priority_top", [])) if self.used else []

    def answer(self, key: str):
        return self.answers.get(key) if self.used else None


def build_context(answers: Mapping[str, Any] | None, use_profile: bool = True) -> ProfileContext:
    if not answers or not use_profile:
        return ProfileContext(used=False)
    return ProfileContext(used=True, answers=dict(answers), impact=resolve_impact(dict(answers)))
