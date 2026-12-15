"""Русское форматирование чисел и разбор чисел из текста.

Форматирование и разбор живут в одном модуле, чтобы проверка текста (verify.py)
понимала ровно те формы, которые выдаёт генератор, и формы, которые может выдать
языковая модель в Ч19: «2 223 866», «−16,2 %», «2,2 млн», «13,7 млн ₸».
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

NBSP = " "          # неразрывный пробел: разряды и «число %», «число ₸»
MINUS = "−"         # знак минус

CURRENCY_SIGN = {"KZT": "₸", "RUB": "₽", "USD": "$", "EUR": "€"}
MULT = {"тыс.": 1e3, "тыс": 1e3, "млн": 1e6, "млрд": 1e9}
MULT_INT = {"тыс.": 10**3, "тыс": 10**3, "млн": 10**6, "млрд": 10**9}


def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return NBSP.join(out)


def round_half_up(x: float, quantum: Decimal) -> Decimal:
    """Округление модуля x до кратного quantum, ROUND_HALF_UP от десятичной записи числа
    (как R11): 7 861 964,5 → 7 861 965; 2,25 млн → 2,3 млн. Генератор и строгая сверка
    округляют одной этой функцией."""
    d = Decimal(repr(abs(float(x))))
    return (d / quantum).quantize(Decimal(1), rounding=ROUND_HALF_UP) * quantum


def number(x: float, decimals: int = 0, signed: bool = False, scale: int = 1) -> str:
    """Число с разрядами и запятой. signed: «+» или «−» всегда; иначе знак только у отрицательных.
    scale: показать x / scale (1000 для «тыс.», 10**6 для «млн»); деление — в десятичной арифметике."""
    if x is None or not math.isfinite(x):
        raise ValueError("нечисловое значение")
    q = Decimal(scale) * Decimal(10) ** -decimals
    r = round_half_up(x, q) / Decimal(scale)
    s = f"{r:.{decimals}f}"
    ip, _, fp = s.partition(".")
    body = _group(ip) + ("," + fp if fp else "")
    is_zero = float(s) == 0.0
    if is_zero:
        return body
    if x < 0:
        return MINUS + body
    return ("+" + body) if signed else body


def money(x: float, currency: str | None = "KZT", signed: bool = False, absolute: bool = False) -> str:
    """Полная сумма в целых единицах валюты: «2 223 866 ₸»."""
    v = abs(x) if absolute else x
    s = number(v, 0, signed=signed and not absolute)
    sign = CURRENCY_SIGN.get(currency or "", currency or "")
    return f"{s}{NBSP}{sign}" if sign else s


def money_short(x: float, currency: str | None = "KZT", absolute: bool = False, signed: bool = False) -> str:
    """Короткая сумма для главного вывода: «2,2 млн ₸», «840 тыс. ₸», «12 500 ₸».
    Округление до одного знака после запятой в тысячах или миллионах."""
    v = abs(x) if absolute else x
    a = abs(v)
    if a >= 1e9:
        s, unit = number(v, 1, signed and not absolute, scale=10**9), "млрд"
    elif a >= 1e6:
        s, unit = number(v, 1, signed and not absolute, scale=10**6), "млн"
    elif a >= 1e4:
        s, unit = number(v, 0, signed and not absolute, scale=10**3), "тыс."
    else:
        s, unit = number(v, 0, signed and not absolute), ""
    sign = CURRENCY_SIGN.get(currency or "", currency or "")
    parts = [s] + ([unit] if unit else []) + ([sign] if sign else [])
    return NBSP.join(parts)


def pct(x: float, signed: bool = False, absolute: bool = False, decimals: int = 1) -> str:
    """Процент с одним знаком: «16,2 %», со знаком «−16,2 %»."""
    v = abs(x) if absolute else x
    return f"{number(v, decimals, signed=signed and not absolute)}{NBSP}%"


# ---------------------------------------------------------------- разбор
_SP = r"[   ]"
NUM_RE = re.compile(
    r"(?<![\w.,×\-−])"                                # не середина слова или числа
    r"(?P<sign>[-−+])?"
    r"(?P<int>\d{1,3}(?:" + _SP + r"\d{3})+|\d+)"
    r"(?:[,.](?P<frac>\d+))?"
    r"(?:" + _SP + r"?(?P<mult>тыс\.?|млн|млрд)(?![а-яё]))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NumberToken:
    text: str
    value: float          # с учётом множителя, без знака
    signed_value: float
    tolerance: float      # половина последнего показанного разряда
    start: int
    end: int
    quantum: Decimal = Decimal(1)   # последний показанный разряд с учётом множителя: «2,2 млн» → 100 000


def parse_numbers(text: str) -> list[NumberToken]:
    """Все числа в тексте. Точка как десятичный разделитель тоже понимается
    (для текста языковой модели). Знак сохраняется в signed_value, но сверка
    идёт по модулю: в тексте знак обычно передаётся словами «снизилась», «выросла»."""
    out = []
    for m in NUM_RE.finditer(text):
        ip = re.sub(_SP, "", m.group("int"))
        frac = m.group("frac") or ""
        mult_s = (m.group("mult") or "").lower()
        mult = MULT.get(mult_s, MULT.get(mult_s.rstrip("."), 1.0)) if mult_s else 1.0
        base = float(ip + ("." + frac if frac else ""))
        v = base * mult
        tol = 0.5 * (10 ** -len(frac)) * mult
        sign = -1.0 if m.group("sign") in ("-", "−") else 1.0
        q = Decimal(10) ** -len(frac) * Decimal(MULT_INT.get(mult_s, MULT_INT.get(mult_s.rstrip("."), 1)) if mult_s else 1)
        out.append(NumberToken(m.group(0), v, sign * v, tol, m.start(), m.end(), q))
    return out
