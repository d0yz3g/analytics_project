"""Реестр фактов: единственный источник чисел для текста отчёта.

Каждое число, которое может попасть в текст, регистрируется как факт с путём к месту
во входе (например «diagnosis.hot_spots[0].contribution_abs»). Шаблоны вставляют числа
только через факты (класс Para), поэтому у каждого числа в отчёте есть след (trace).
Числа внутри готовых строк Ч8 (доводы гипотез, заметки о данных) регистрируются
разбором строки: источник «diagnosis.hypotheses[0].evidence[1]#2» — второе число строки.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import numfmt


@dataclass
class Fact:
    fact_id: str
    value: float
    source: str
    kind: str                     # money | pct | count | year | number | text_number
    displays: list[str] = field(default_factory=list)
    used_in: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"fact_id": self.fact_id, "source": self.source, "value": self.value, "kind": self.kind,
                "displays": list(dict.fromkeys(self.displays)), "used_in": list(dict.fromkeys(self.used_in))}


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


class FactSheet:
    def __init__(self, currency: str = "KZT"):
        self.currency = currency
        self.facts: dict[str, Fact] = {}
        self.literals: set[str] = set()

    # ------------------------------------------------------------ регистрация
    def add(self, fact_id: str, value: Any, source: str, kind: str) -> bool:
        v = _num(value)
        if v is None:
            return False
        self.facts[fact_id] = Fact(fact_id, v, source, kind)
        return True

    def add_text_numbers(self, prefix: str, text: str, source: str) -> list[str]:
        ids = []
        for k, tok in enumerate(numfmt.parse_numbers(self.mask(text)), start=1):
            fid = f"{prefix}#{k}"
            self.facts[fid] = Fact(fid, tok.signed_value, f"{source}#{k}", "text_number")
            ids.append(fid)
        return ids

    def add_literal(self, s: str | None) -> None:
        if s and isinstance(s, str) and s.strip():
            self.literals.add(s)

    def has(self, *fact_ids: str) -> bool:
        return all(f in self.facts for f in fact_ids)

    def value(self, fact_id: str) -> float:
        return self.facts[fact_id].value

    def get(self, fact_id: str) -> float | None:
        f = self.facts.get(fact_id)
        return f.value if f else None

    # ------------------------------------------------------------ маска названий
    def mask(self, text: str) -> str:
        """Заменяет известные названия (товары, клиенты, статьи) заглушкой, чтобы цифры
        в названиях («Цемент М500, мешок 50 кг») не считались числами отчёта."""
        for lit in sorted(self.literals, key=len, reverse=True):
            if lit in text:
                text = text.replace(lit, "⟦название⟧")
        return text

    def trace(self) -> list[dict]:
        return [f.to_dict() for f in self.facts.values() if f.used_in]


class Para:
    """Абзац, собираемый из текста и фактов. Числа вставляются только через факты.

        p = Para(fs, "conclusion.0").t("Выручка снизилась на ").money("headline.change_abs", short=True, absolute=True)
    """

    def __init__(self, fs: FactSheet, block_id: str):
        self.fs = fs
        self.block_id = block_id
        self.parts: list[str] = []
        self.fact_ids: list[str] = []

    def t(self, s: str) -> "Para":
        self.parts.append(s)
        return self

    def _use(self, fid: str, shown: str) -> "Para":
        f = self.fs.facts[fid]
        f.displays.append(shown)
        f.used_in.append(self.block_id)
        self.fact_ids.append(fid)
        self.parts.append(shown)
        return self

    def money(self, fid: str, short: bool = False, absolute: bool = False, signed: bool = False) -> "Para":
        v = self.fs.value(fid)
        fn = numfmt.money_short if short else numfmt.money
        return self._use(fid, fn(v, self.fs.currency, absolute=absolute, signed=signed))

    def pct(self, fid: str, absolute: bool = False, signed: bool = False) -> "Para":
        return self._use(fid, numfmt.pct(self.fs.value(fid), absolute=absolute, signed=signed))

    def num(self, fid: str, decimals: int = 0) -> "Para":
        return self._use(fid, numfmt.number(self.fs.value(fid), decimals))

    def year(self, fid: str) -> "Para":
        return self._use(fid, str(int(self.fs.value(fid))))

    def quoted(self, s: str) -> "Para":
        """Название из данных в «ёлочках»; регистрируется как литерал."""
        self.fs.add_literal(s)
        return self.t(f"«{s}»")

    def raw(self, s: str, fact_ids: Iterable[str]) -> "Para":
        """Готовая строка Ч8, числа которой уже зарегистрированы как факты."""
        for fid in fact_ids:
            f = self.fs.facts[fid]
            f.used_in.append(self.block_id)
            self.fact_ids.append(fid)
        self.parts.append(s)
        return self

    @property
    def text(self) -> str:
        return "".join(self.parts)

    def to_dict(self) -> dict:
        return {"id": self.block_id, "text_ru": self.text, "fact_ids": list(dict.fromkeys(self.fact_ids))}
