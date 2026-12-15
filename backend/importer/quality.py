"""Проверки качества по уже разобранным строкам: выбросы, пропуски месяцев, одинаковые строки."""
from __future__ import annotations

import hashlib
import math
import re
import statistics
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Sequence

from .models import DedupKey
from .parsing import clean_text


def norm_key_text(s: str | None) -> str:
    """Текст для ключа строки по R11: обрезать края, повторы пробельных символов -> один пробел, casefold."""
    return re.sub(r"\s+", " ", str(s).strip()).casefold() if s is not None else ""


def norm_key_num(x: float | Decimal | None, digits: int) -> str:
    """Число для ключа по R11: ROUND_HALF_UP от десятичной записи, «-0.00» -> «0.00»; нет значения -> ""."""
    if x is None:
        return ""
    q = Decimal(str(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if q == 0:
        q = abs(q)
    return f"{q:.{digits}f}"


def row_hash(parts: Sequence[str]) -> bytes:
    """sha256 (UTF-8) от полей, склеенных \x1f (R11)."""
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()


def sale_key_parts(date: str, product: str, quantity, amount, customer, channel, unit_cost, order_id) -> list[str]:
    """Порядок R11 для продаж: date, product, quantity, amount, customer, channel, unit_cost, order_id."""
    return [date, norm_key_text(product), norm_key_num(quantity, 3), norm_key_num(amount, 2), norm_key_text(customer),
            norm_key_text(channel), norm_key_num(unit_cost, 2), norm_key_text(order_id)]


def money_key_parts(date: str, amount, direction: str, category: str, counterparty) -> list[str]:
    """Порядок R11 для денег: date, amount, direction, category, counterparty (cost_class не входит)."""
    return [date, norm_key_num(amount, 2), norm_key_text(direction), norm_key_text(category), norm_key_text(counterparty)]


def assign_dup_idx(hashes: Iterable[bytes]) -> list[DedupKey]:
    seen: Counter[bytes] = Counter()
    keys = []
    for h in hashes:
        keys.append(DedupKey(h, seen[h]))
        seen[h] += 1
    return keys


def log_outliers(values: Sequence[float], *, min_n: int = 30, high_ratio: float = 10.0, low_ratio: float = 100.0,
                 z_high: float = 6.0, z_low: float = 8.0) -> list[int]:
    """Индексы выбросов по порядку величины, несимметрично.

    Работает по логарифму модуля, нули пропускаются. Слишком большое значение («лишний ноль»)
    отмечается, если оно в high_ratio раз выше медианы и дальше z_high робастных отклонений;
    слишком малое строже (low_ratio, z_low): мелкие платежи рядом с крупными нормальны.
    Широкий естественный разброс (опт) выбросами не считается: его задаёт само отклонение.
    """
    idx = [i for i, v in enumerate(values) if v]
    if len(idx) < min_n:
        return []
    logs = [math.log10(abs(values[i])) for i in idx]
    med = statistics.median(logs)
    sigma = 1.4826 * statistics.median(abs(x - med) for x in logs)
    up = max(math.log10(high_ratio), z_high * sigma)
    down = max(math.log10(low_ratio), z_low * sigma)
    return [i for i, x in zip(idx, logs) if (x - med) > up or (med - x) > down]


def price_outliers(products: Sequence[str], prices: Sequence[float | None], *, min_rows: int = 8,
                   ratio: float = 10.0) -> list[int]:
    """Индексы строк, где цена за единицу отличается от медианы по товару более чем в ratio раз."""
    by: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for i, (p, pr) in enumerate(zip(products, prices)):
        if pr and pr > 0:
            by[norm_key_text(p)].append((i, pr))
    out = []
    for items in by.values():
        if len(items) < min_rows:
            continue
        med = statistics.median(pr for _, pr in items)
        out.extend(i for i, pr in items if pr > med * ratio or pr < med / ratio)
    return sorted(out)


def missing_months(months: Iterable[str]) -> list[str]:
    """Месяцы между первым и последним, в которых нет ни одной строки."""
    present = sorted(set(months))
    if len(present) < 2:
        return []
    y, m = map(int, present[0].split("-"))
    y2, m2 = map(int, present[-1].split("-"))
    have = set(present)
    out = []
    while (y, m) < (y2, m2):
        key = f"{y:04d}-{m:02d}"
        if key not in have:
            out.append(key)
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def canonical_spelling(values: Sequence[str | None]) -> tuple[list[str | None], int]:
    """Приводит варианты одного названия (регистр, пробелы) к самому частому написанию.

    Возвращает (новые значения, сколько различных названий объединено).
    """
    groups: dict[str, Counter[str]] = defaultdict(Counter)
    for v in values:
        if v is not None:
            groups[norm_key_text(v)][v] += 1
    best = {k: c.most_common(1)[0][0] for k, c in groups.items()}
    merged = sum(len(c) - 1 for c in groups.values() if len(c) > 1)
    return [None if v is None else best[norm_key_text(v)] for v in values], merged


CURRENCY_ALIASES = {"kzt": "KZT", "тг": "KZT", "тенге": "KZT", "₸": "KZT", "rub": "RUB", "руб": "RUB", "₽": "RUB",
                    "рубль": "RUB", "рублей": "RUB", "usd": "USD", "$": "USD", "доллар": "USD", "eur": "EUR",
                    "€": "EUR", "евро": "EUR"}


def currency_code(v: object) -> str | None:
    s = clean_text(v)
    if s is None:
        return None
    return CURRENCY_ALIASES.get(s.casefold().rstrip("."))
