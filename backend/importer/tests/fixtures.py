"""Генераторы тестовых файлов: чистые и «грязные» продажи и деньги в csv и xlsx.

Формы файлов повторяют описание наборов Ч4 (раздел 2.2): заголовки контракта в UTF-8; русские
заголовки и даты Excel в xlsx; «;», utf-8-sig, дд.мм.гггг, десятичная запятая, «Приход/Расход».
Сами файлы наборов Ч4 в рабочую среду не попали, поэтому проверяется форма, а не их содержимое.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import random
from dataclasses import dataclass, field
from typing import Any

import openpyxl

PRODUCTS = [("Латте", 1.0, 1200), ("Капучино", 1.0, 1100), ("Эспрессо", 1.0, 800), ("Чай чёрный", 1.0, 600),
            ("Круассан", 1.0, 900), ("Чизкейк", 1.0, 1500), ("Кофе в зёрнах 1 кг", 1.0, 9500)]
CUSTOMERS = ["Клиент A", "Клиент B", "Клиент C", None, None]
CHANNELS = ["Касса", "Сайт", "Доставка"]
CATEGORIES_OUT = ["Закупка сырья", "Зарплата", "Аренда", "Маркетинг", "Налоги", "Кредит: погашение"]
CATEGORIES_IN = ["Выручка", "Прочие доходы"]


def months(start=(2024, 1), n=6):
    y, m = start
    for _ in range(n):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def sales_rows(n: int = 300, seed: int = 1, start=(2024, 1), n_months: int = 6) -> list[dict[str, Any]]:
    rnd = random.Random(seed)
    ms = list(months(start, n_months))
    rows = []
    for i in range(n):
        y, m = ms[i % len(ms)]
        d = dt.date(y, m, rnd.randint(1, 28))
        p, _, price = rnd.choice(PRODUCTS)
        q = rnd.randint(1, 4)
        rows.append({"date": d, "product": p, "quantity": q, "amount": float(price * q), "customer": rnd.choice(CUSTOMERS),
                     "channel": rnd.choice(CHANNELS), "unit_cost": float(round(price * 0.4))})
    rows.sort(key=lambda r: r["date"])
    return rows


def money_rows(n: int = 200, seed: int = 2, start=(2024, 1), n_months: int = 6) -> list[dict[str, Any]]:
    rnd = random.Random(seed)
    ms = list(months(start, n_months))
    rows = []
    for i in range(n):
        y, m = ms[i % len(ms)]
        d = dt.date(y, m, rnd.randint(1, 28))
        out = rnd.random() < 0.6
        cat = rnd.choice(CATEGORIES_OUT if out else CATEGORIES_IN)
        amt = round(rnd.uniform(5_000, 900_000), 2)
        rows.append({"date": d, "amount": amt, "direction": "out" if out else "in", "category": cat,
                     "counterparty": rnd.choice(["ТОО Ромашка", "ИП Иванов", None])})
    rows.sort(key=lambda r: r["date"])
    return rows


# ------------------------------------------------------------------ запись

def fmt_num(x: float, decimal: str = ".", thousands: str = "") -> str:
    s = f"{x:,.2f}".replace(",", "\x00")
    s = s.replace(".", decimal).replace("\x00", thousands)
    if s.endswith(decimal + "00") and decimal == ".":
        s = s[:-3]
    return s


def to_csv_bytes(header: list[str], rows: list[list[Any]], *, delimiter=",", encoding="utf-8", eol="\r\n",
                 prefix: str = "") -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator=eol)
    w.writerow(header)
    w.writerows(rows)
    return (prefix + buf.getvalue()).encode(encoding)


def to_xlsx_bytes(sheets: dict[str, list[list[Any]]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


CONTRACT_SALES = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost"]
CONTRACT_MONEY = ["date", "amount", "direction", "category", "counterparty"]
RU_SALES = ["Дата", "Товар", "Количество", "Сумма", "Клиент", "Канал", "Себестоимость единицы"]
RU_MONEY = ["Дата", "Сумма", "Тип операции", "Статья", "Контрагент"]


def sales_contract_csv(rows, **kw) -> bytes:
    body = [[r["date"].isoformat(), r["product"], r["quantity"], r["amount"], r["customer"] or "", r["channel"] or "", r["unit_cost"]] for r in rows]
    return to_csv_bytes(CONTRACT_SALES, body, **kw)


def sales_ru_xlsx(rows, *, title_rows: int = 0, totals: bool = False, sheet="Продажи") -> bytes:
    body: list[list[Any]] = [[None] for _ in range(title_rows)]
    if title_rows:
        body[0] = ["Отчёт о продажах за период"]
    body.append(RU_SALES)
    for r in rows:
        body.append([dt.datetime.combine(r["date"], dt.time()), r["product"], r["quantity"], r["amount"], r["customer"], r["channel"], r["unit_cost"]])
    if totals:
        body.append(["Итого", None, sum(r["quantity"] for r in rows), sum(r["amount"] for r in rows), None, None, None])
    return to_xlsx_bytes({sheet: body})


def money_ru_csv(rows, *, delimiter=";", encoding="utf-8-sig", date_fmt="%d.%m.%Y", decimal=",", ru_dir=True) -> bytes:
    d = {"in": "Приход", "out": "Расход"} if ru_dir else {"in": "in", "out": "out"}
    body = [[r["date"].strftime(date_fmt), fmt_num(r["amount"], decimal, " "), d[r["direction"]], r["category"], r["counterparty"] or ""] for r in rows]
    return to_csv_bytes(RU_MONEY, body, delimiter=delimiter, encoding=encoding)


def money_contract_csv(rows, **kw) -> bytes:
    body = [[r["date"].isoformat(), r["amount"], r["direction"], r["category"], r["counterparty"] or ""] for r in rows]
    return to_csv_bytes(CONTRACT_MONEY, body, **kw)


# ------------------------------------------------------------------ «грязный» набор
@dataclass
class Dirty:
    content: bytes
    total: int
    loaded: int
    dropped: int
    comma_rows: int = 0
    exact_dups: int = 0
    drops_by_code: dict[str, int] = field(default_factory=dict)
    clean_rows: list[dict] = field(default_factory=list)


def dirty_sales_csv(seed: int = 7) -> Dirty:
    """1000 строк: 13 к отбрасыванию, 10 с десятичной запятой и пробелами в числах (нормализуются)."""
    rows = sales_rows(987, seed)
    body = []
    comma = 0
    for i, r in enumerate(rows):
        amount = str(r["amount"])
        if i % 37 == 5 and comma < 10 and r["amount"] >= 1000:
            amount = fmt_num(r["amount"], ",", " ")  # «1 200,00»: пробел-тысячи и запятая, значение то же
            comma += 1
        body.append([r["date"].isoformat(), r["product"], r["quantity"], amount, r["customer"] or "", r["channel"], r["unit_cost"]])
        rows[i] = r
    bad = [["31.31.2024", "Латте", 1, 100, "", "Касса", 40], ["вчера", "Латте", 1, 100, "", "Касса", 40],
           ["2024-02-10", "", 1, 100, "", "Касса", 40], ["2024-02-10", "   ", 1, 100, "", "Касса", 40],
           ["2024-02-11", "Латте", 1, "сто", "", "Касса", 40], ["2024-02-11", "Латте", 1, "н/д#", "", "Касса", 40],
           ["2024-02-12", "Латте", "много", 100, "", "Касса", 40], ["", "Латте", 1, 100, "", "Касса", 40],
           ["2024-02-12", "Латте", 1, "", "", "Касса", 40], ["2024-02-13", "Латте", "", 100, "", "Касса", 40],
           ["1850-01-01", "Латте", 1, 100, "", "Касса", 40], ["2024-02-14", "Чай", 0, 0, "", "Касса", 40],
           ["Итого", "", "", 123456, "", "", ""]]
    for k, b in enumerate(bad):
        body.insert(37 + k * 70, b)
    content = to_csv_bytes(CONTRACT_SALES, body)
    return Dirty(content=content, total=len(body), loaded=987, dropped=13, comma_rows=comma, clean_rows=rows)


def dirty_money_csv(seed: int = 9) -> Dirty:
    """600 строк: 5 к отбрасыванию (дата, сумма, нулевая и отрицательная сумма, направление)."""
    rows = money_rows(595, seed)
    body = [[r["date"].strftime("%d.%m.%Y"), fmt_num(r["amount"], ",", " "), {"in": "Приход", "out": "Расход"}[r["direction"]],
             r["category"], r["counterparty"] or ""] for r in rows]
    bad = [["32.01.2024", "100,00", "Приход", "Выручка", ""], ["05.01.2024", "сумма", "Расход", "Аренда", ""],
           ["05.01.2024", "0", "Расход", "Аренда", ""], ["05.01.2024", "-500,00", "Расход", "Аренда", ""],
           ["05.01.2024", "100,00", "Перевод", "Аренда", ""]]
    for k, b in enumerate(bad):
        body.insert(20 + k * 100, b)
    return Dirty(content=to_csv_bytes(RU_MONEY, body, delimiter=";", encoding="utf-8-sig"), total=len(body), loaded=595,
                 dropped=5, clean_rows=rows)
