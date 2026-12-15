import datetime as dt
from decimal import Decimal

import pytest

from backend.importer.parsing import (ParseError, clean_text, detect_date_order, detect_decimal_style, parse_date,
                                      parse_number)


@pytest.mark.parametrize("raw,expected", [
    ("1234", "1234"), ("1 234,56", "1234.56"), ("1 234,56", "1234.56"), ("1 234,56", "1234.56"),
    ("1.234,56", "1234.56"), ("1,234.56", "1234.56"), ("1,234,567", "1234567"), ("1.234.567", "1234567"),
    ("(1 200,50)", "-1200.50"), ("100-", "-100"), ("−5,5", "-5.5"), ("-5.5", "-5.5"), ("+7", "7"),
    ("12 500 тг", "12500"), ("₸ 1 000", "1000"), ("$1,234.50", "1234.50"), ("1 000 руб.", "1000"),
    ("0,125", "0.125"), (".5", "0.5"), ("1e3", "1E+3"), (1234, "1234"), (12.5, "12.5"), (Decimal("3.1"), "3.1"),
])
def test_numbers_ok(raw, expected):
    val, _ = parse_number(raw)
    assert val == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "  ", "-", "—", "н/д", "N/A", "#Н/Д", None])
def test_numbers_empty(raw):
    assert parse_number(raw) == (None, False)


@pytest.mark.parametrize("raw", ["abc", "12,5%", "1,2,3,4", "12-34", "1.2.3", "сто", "∞", "True", True,
                                 float("nan"), float("inf"), dt.date(2024, 1, 1)])
def test_numbers_bad(raw):
    with pytest.raises(ParseError):
        parse_number(raw)


def test_number_too_big():
    with pytest.raises(ParseError) as e:
        parse_number("9" * 17)
    assert e.value.code == "huge_number"


def test_ambiguous_thousands():
    assert parse_number("1,234") == (Decimal("1.234"), True)
    assert parse_number("1,234", decimal_hint=".") == (Decimal("1234"), False)
    assert parse_number("1,234", decimal_hint=",") == (Decimal("1.234"), False)
    assert parse_number("0,125")[1] is False  # ведущий ноль: точно дробь


def test_decimal_style_detection():
    assert detect_decimal_style(["1,5", "2,25", "1 000,00"]) == ","
    assert detect_decimal_style(["1.5", "2.25", "1,000.00"]) == "."
    assert detect_decimal_style(["1,234", "5,678"]) is None
    assert detect_decimal_style(["1,234,567", "2,000"]) == "."
    assert detect_decimal_style([1, 2.5]) is None


@pytest.mark.parametrize("raw,expected", [
    ("2024-01-05", (2024, 1, 5)), ("05.01.2024", (2024, 1, 5)), ("5/1/24", (2024, 1, 5)), ("05-01-2024", (2024, 1, 5)),
    ("2024/01/05", (2024, 1, 5)), ("2024-01-05 12:30:00", (2024, 1, 5)), ("2024-01-05T12:30:00", (2024, 1, 5)),
    ("20240105", (2024, 1, 5)), ("45292", (2024, 1, 1)), (45292, (2024, 1, 1)), (45292.75, (2024, 1, 1)),
    ("5 января 2024 г.", (2024, 1, 5)), ("15 мая 2024", (2024, 5, 15)), ("13.01.2024", (2024, 1, 13)),
    (dt.datetime(2024, 1, 5, 23, 59), (2024, 1, 5)), (dt.date(2024, 1, 5), (2024, 1, 5)), ("29.02.2024", (2024, 2, 29)),
])
def test_dates_ok(raw, expected):
    assert parse_date(raw) == dt.date(*expected)


@pytest.mark.parametrize("raw", ["31.02.2024", "32.01.2024", "вчера", "2024-13-01", "abc", "12", True, "00.00.0000", "1/1"])
def test_dates_bad(raw):
    with pytest.raises(ParseError):
        parse_date(raw)


def test_dates_empty():
    assert parse_date(None) is None and parse_date("  ") is None and parse_date("-") is None


def test_date_order_hint():
    assert parse_date("03.04.2024", "dmy") == dt.date(2024, 4, 3)
    assert parse_date("03.04.2024", "mdy") == dt.date(2024, 3, 4)
    assert parse_date("03.04.2024") == dt.date(2024, 4, 3)  # по умолчанию день.месяц
    assert parse_date("01/13/2024") == dt.date(2024, 1, 13)  # по самой ячейке видно, что месяц первый


def test_detect_order():
    assert detect_date_order(["13.01.2024", "05.01.2024"]) == ("dmy", 1)
    assert detect_date_order(["01/13/2024", "05/01/2024"]) == ("mdy", 1)
    assert detect_date_order(["13.01.2024", "01/13/2024"])[0] == "mixed"
    assert detect_date_order(["03.04.2024"]) == (None, 1)
    assert detect_date_order(["2024-01-05"]) == (None, 0)


def test_clean_text():
    assert clean_text("  Латте   большой\t") == "Латте большой"
    assert clean_text("​Чай﻿") == "Чай"
    assert clean_text("'0123") == "0123"
    assert clean_text(5.0) == "5"
    for empty in (None, "", "   ", "-", "N/A", "null", "#Н/Д"):
        assert clean_text(empty) is None
