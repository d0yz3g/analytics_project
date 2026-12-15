"""Сопоставление категорий денежных строк классам (cost_class) по category_map (Ч3, изменение №3)."""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Mapping

from .parsing import clean_text
from .reader import decode_bytes, detect_delimiter
from .vocab import norm_header

IN_CLASSES = ("revenue", "other_income", "financing")
OUT_CLASSES = ("cogs", "opex", "tax", "capex", "financing")
DEFAULT_CLASS = {"in": "revenue", "out": "opex"}  # [допущение Ч3]

CategoryKey = tuple[str, str]  # (direction, категория в нижнем регистре)

# Подсказки для владельца по словам в названии. Никогда не применяются автоматически.
_HINTS: list[tuple[str, re.Pattern, str]] = [
    ("out", re.compile(r"налог|ндс|ипн|пеня|штраф"), "tax"),
    ("out", re.compile(r"закуп|сырь|товар|материал|ингредиент|упаков|комплектующ|себестоим"), "cogs"),
    ("out", re.compile(r"кредит|займ|заём|дивиденд|лизинг|погашение"), "financing"),
    ("out", re.compile(r"оборудован|капитал|основн\w+ средств|ремонт помещ|покупка техники"), "capex"),
    ("in", re.compile(r"кредит|займ|заём|взнос|инвестиц"), "financing"),
    ("in", re.compile(r"процент|возврат|прочие доходы|субсид|аренда сдан"), "other_income"),
]


class CategoryMapError(ValueError):
    pass


def class_ok(direction: str, cost_class: str) -> bool:
    return cost_class in (IN_CLASSES if direction == "in" else OUT_CLASSES)


def key_of(direction: str, category: str) -> CategoryKey:
    return direction, " ".join(category.split()).casefold()


def normalize_category_map(obj: Any) -> dict[CategoryKey, str]:
    """Принимает: {(direction, category): class}, {"in": {cat: class}, "out": {...}} или список записей
    [{"direction", "category", "cost_class"}]. Проверяет соответствие направления и класса."""
    out: dict[CategoryKey, str] = {}
    if obj is None:
        return out
    entries: list[tuple[str, str, str]] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, tuple):
                entries.append((k[0], k[1], v))
            elif k in ("in", "out") and isinstance(v, Mapping):
                entries.extend((k, c, cl) for c, cl in v.items())
            else:
                raise CategoryMapError(f"Непонятная запись category_map: {k!r}")
    else:
        for e in obj:
            entries.append((e["direction"], e["category"], e["cost_class"]))
    for d, c, cl in entries:
        if d not in ("in", "out"):
            raise CategoryMapError(f"Направление «{d}» должно быть in или out.")
        if not class_ok(d, cl):
            raise CategoryMapError(f"Класс «{cl}» не подходит направлению «{d}».")
        out[key_of(d, c)] = cl
    return out


def load_category_map_csv(data: bytes) -> dict[CategoryKey, str]:
    """Читает category_map.csv: столбцы direction, category, cost_class (или русские названия)."""
    text, _ = decode_bytes(data)
    delim = detect_delimiter(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        return {}
    names = {norm_header(h): i for i, h in enumerate(rows[0])}
    def col(*opts):
        for o in opts:
            if norm_header(o) in names:
                return names[norm_header(o)]
        raise CategoryMapError("В category_map нет столбца: " + opts[0])
    di, ci, ki = col("direction", "направление"), col("category", "категория"), col("cost_class", "класс", "класс расходов")
    entries = [{"direction": (clean_text(r[di]) or "").casefold(), "category": clean_text(r[ci]) or "",
                "cost_class": (clean_text(r[ki]) or "").casefold()} for r in rows[1:] if r and any(r)]
    for e in entries:
        e["direction"] = {"приход": "in", "расход": "out"}.get(e["direction"], e["direction"])
    return normalize_category_map(entries)


def resolve(direction: str, category: str, cmap: dict[CategoryKey, str]) -> tuple[str, bool]:
    """(класс, найдено ли в таблице)."""
    cl = cmap.get(key_of(direction, category))
    return (cl, True) if cl else (DEFAULT_CLASS[direction], False)


def hint_for(direction: str, category: str) -> str | None:
    low = category.casefold()
    for d, rx, cl in _HINTS:
        if d == direction and rx.search(low):
            return cl
    return None
