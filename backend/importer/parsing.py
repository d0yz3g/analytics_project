"""Разбор значений ячеек: текст, числа, даты. Чистые функции, без побочных эффектов."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from .vocab import EMPTY_TOKENS

MIN_DATE = dt.date(2000, 1, 1)
MAX_ABS = Decimal("1000000000000000")  # 1e15: NUMERIC(18,2) с запасом
EXCEL_EPOCH = dt.date(1899, 12, 30)

_ZW = dict.fromkeys(map(ord, "​‌‍﻿⁠­"), None)
_SPACES = dict.fromkeys(map(ord, "        　\t\r\n"), " ")


class ParseError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- текст

_PLAIN = re.compile(r"[ -~]*")  # печатный ASCII
_SIMPLE_NUM = re.compile(r"-?\d{1,15}(?:\.\d+)?")


def clean_text(v: Any) -> str | None:
    """Обрезает пробелы (включая неразрывные), схлопывает повторы; пустые маркеры -> None."""
    if v is None:
        return None
    if type(v) is str and _PLAIN.fullmatch(v) and v == v.strip() and "  " not in v and not v.startswith("'"):
        return None if v.casefold() in EMPTY_TOKENS else v
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = unicodedata.normalize("NFC", str(v)).translate(_ZW).translate(_SPACES)
    s = " ".join(s.split())
    if s.startswith("'") and len(s) > 1:  # апостроф Excel перед «текстовым» значением
        s = s[1:].strip()
    return None if s.casefold() in EMPTY_TOKENS else s


def is_blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.translate(_ZW).translate(_SPACES).strip())


# ---------------------------------------------------------------- числа

_CUR_TOKENS = r"(?:kzt|rub|usd|eur|тенге|тг|руб(?:лей|ля|\.)?|р\.|₸|₽|\$|€|£)"
_CUR_LEAD = re.compile(rf"^\s*{_CUR_TOKENS}\s*", re.I)
_CUR_TAIL = re.compile(rf"\s*{_CUR_TOKENS}\s*$", re.I)
_MINUS = "-−–‒"
_NUM_BODY = re.compile(r"^(?:\d[\d.,]*|[.,]\d+)$")
_SCI = re.compile(r"^\d+(?:[.,]\d+)?[eE][+-]?\d+$")


def _to_decimal_from_native(v: Any) -> Decimal:
    if isinstance(v, bool):
        raise ParseError("bad_number")
    if isinstance(v, int):
        d = Decimal(v)
    elif isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            raise ParseError("bad_number")
        d = Decimal(repr(v))
    elif isinstance(v, Decimal):
        d = v
    else:
        raise ParseError("bad_number")
    return d


def parse_number(v: Any, decimal_hint: str | None = None) -> tuple[Decimal | None, bool]:
    """Число из ячейки. Возвращает (значение | None если пусто, неоднозначно ли).

    Понимает: пробелы и неразрывные пробелы как разделители тысяч, десятичную запятую и точку,
    «1.234,56» и «1,234.56», минус в скобках, хвостовой минус, валюты («тг», «₸», «$»).
    Строка «1,234» неоднозначна (1.234 или 1234): решает decimal_hint (определяется по столбцу),
    без подсказки принимается десятичный разделитель и ставится флаг неоднозначности.
    """
    if v is None:
        return None, False
    if type(v) is str and _SIMPLE_NUM.fullmatch(v):
        return Decimal(v), False
    if not isinstance(v, str):
        if isinstance(v, (dt.datetime, dt.date, dt.time)):
            raise ParseError("bad_number")
        d = _to_decimal_from_native(v)
        if abs(d) >= MAX_ABS:
            raise ParseError("huge_number")
        return d, False
    s = clean_text(v)
    if s is None:
        return None, False
    s = s.replace(" ", "").replace("'", "").replace("_", "")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    s = _CUR_LEAD.sub("", s)
    s = _CUR_TAIL.sub("", s)
    if s and s[0] in _MINUS:
        neg, s = not neg, s[1:]
    elif s and s[-1] in _MINUS:
        neg, s = not neg, s[:-1]
    if s.startswith("+"):
        s = s[1:]
    s = _CUR_LEAD.sub("", s)
    if _SCI.match(s):
        try:
            d = Decimal(s.replace(",", "."))
        except InvalidOperation:
            raise ParseError("bad_number")
        if abs(d) >= MAX_ABS:
            raise ParseError("huge_number")
        return (-d if neg else d), False
    if not _NUM_BODY.match(s):
        raise ParseError("bad_number")
    ambiguous = False
    has_dot, has_com = "." in s, "," in s
    if has_dot and has_com:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        if s.count(dec) > 1:
            raise ParseError("bad_number")
        s = s.replace(thou, "").replace(dec, ".")
    elif has_dot or has_com:
        sep = "." if has_dot else ","
        if s.count(sep) > 1:  # «1,234,567»: разделитель тысяч
            parts = s.split(sep)
            if not all(len(p) == 3 for p in parts[1:]) or not (1 <= len(parts[0]) <= 3):
                raise ParseError("bad_number")
            s = "".join(parts)
        else:
            head, tail = s.split(sep)
            if len(tail) == 3 and head not in ("", "0"):
                if decimal_hint == sep:
                    s = head + "." + tail
                elif decimal_hint is not None:
                    s = head + tail
                else:
                    ambiguous = True
                    s = head + "." + tail
            else:
                s = (head or "0") + "." + tail
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ParseError("bad_number")
    if abs(d) >= MAX_ABS:
        raise ParseError("huge_number")
    return (-d if neg else d), ambiguous


def detect_decimal_style(values: Iterable[Any]) -> str | None:
    """По значениям столбца: какой разделитель десятичный ("," или "."), либо None, если неясно."""
    ev_comma = ev_dot = 0
    for v in values:
        if not isinstance(v, str):
            continue
        s = v.translate(_SPACES).replace(" ", "")
        s = _CUR_TAIL.sub("", _CUR_LEAD.sub("", s)).strip("()-" + _MINUS + "+")
        if not _NUM_BODY.match(s):
            continue
        hd, hc = "." in s, "," in s
        if hd and hc:
            if s.rfind(",") > s.rfind("."):
                ev_comma += 1
            else:
                ev_dot += 1
        elif hc:
            if s.count(",") > 1:
                ev_dot += 1  # запятая как тысячи -> десятичная точка
            else:
                tail = s.split(",")[1]
                if len(tail) != 3 or s.startswith(("0,", ",")):
                    ev_comma += 1
        elif hd:
            if s.count(".") > 1:
                ev_comma += 1
            else:
                tail = s.split(".")[1]
                if len(tail) != 3 or s.startswith(("0.", ".")):
                    ev_dot += 1
    if ev_comma > ev_dot:
        return ","
    if ev_dot > ev_comma:
        return "."
    return None


# ---------------------------------------------------------------- даты

_ISO = re.compile(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:[T\s,].*)?$")
_NUMERIC = re.compile(r"^(\d{1,2})[-./](\d{1,2})[-./](\d{4}|\d{2})(?:[T\s,].*)?$")
_COMPACT = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_SERIAL = re.compile(r"^\d{5}(?:\.\d+)?$")
_RU_MONTHS = {"янв": 1, "фев": 2, "мар": 3, "апр": 4, "мая": 5, "май": 5, "июн": 6, "июл": 7, "авг": 8,
              "сен": 9, "окт": 10, "ноя": 11, "дек": 12}
_RU_DATE = re.compile(r"^(\d{1,2})\s+([а-яё]+)\.?\s+(\d{4})\s*(?:г\.?|года)?$", re.I)
_TRAIL_G = re.compile(r"\s*г(?:ода|\.)?$", re.I)


def _mk(y: int, m: int, d: int) -> dt.date:
    if y < 100:
        y += 2000
    try:
        return dt.date(y, m, d)
    except ValueError:
        raise ParseError("bad_date")


def _from_serial(x: float) -> dt.date:
    if not (20000 <= x <= 80000):
        raise ParseError("bad_date")
    return EXCEL_EPOCH + dt.timedelta(days=int(x))


def detect_date_order(values: Iterable[Any]) -> tuple[str | None, int]:
    """Порядок «дд.мм» или «мм.дд» по значениям столбца.

    Возвращает (порядок | None, число неоднозначных значений). "mixed" означает, что в столбце
    встречаются оба порядка: тогда каждая ячейка разбирается по собственным признакам.
    """
    dmy = mdy = amb = 0
    for v in values:
        if not isinstance(v, str):
            continue
        m = _NUMERIC.match(v.strip())
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b <= 12:
            dmy += 1
        elif b > 12 and a <= 12:
            mdy += 1
        elif a != b:
            amb += 1
    if dmy and mdy:
        return "mixed", amb
    if dmy:
        return "dmy", amb
    if mdy:
        return "mdy", amb
    return None, amb


def parse_date(v: Any, order: str | None = None) -> dt.date | None:
    """Дата из ячейки; None для пустой. order: "dmy" | "mdy" | "mixed" | None; без подсказки смотрим на саму ячейку, неоднозначные читаются как дд.мм.гггг."""
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, bool) or isinstance(v, dt.time):
        raise ParseError("bad_date")
    if isinstance(v, (int, float, Decimal)):
        return _from_serial(float(v))
    if type(v) is str and len(v) == 10 and v[4] == "-" and v[7] == "-" and v.isascii():
        try:
            return dt.date(int(v[:4]), int(v[5:7]), int(v[8:]))
        except ValueError:
            raise ParseError("bad_date")
    s = clean_text(v)
    if s is None:
        return None
    s = _TRAIL_G.sub("", s).strip()
    m = _ISO.match(s)
    if m:
        return _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _NUMERIC.match(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if order == "mdy":
            return _mk(y, a, b)
        if order == "dmy":
            return _mk(y, b, a)
        # None или mixed: по признакам самой ячейки, неоднозначные как дд.мм
        return _mk(y, a, b) if (b > 12 and a <= 12) else _mk(y, b, a)
    m = _COMPACT.match(s)
    if m:
        return _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if _SERIAL.match(s):
        return _from_serial(float(s))
    m = _RU_DATE.match(s)
    if m:
        mon = _RU_MONTHS.get(m.group(2).casefold()[:3])
        if mon:
            return _mk(int(m.group(3)), mon, int(m.group(1)))
    raise ParseError("bad_date")
