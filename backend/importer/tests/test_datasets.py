"""Проверка «любой файл из наборов даёт чистые строки или понятный отчёт».

1. Синтетические копии форм ds1-ds5 из выходного пакета Ч4 (раздел 2.2): всегда выполняются.
2. Реальные файлы наборов Ч4 — в test_real_data.py (без данных тесты падают, а не пропускаются).
"""
from __future__ import annotations

import datetime as dt

import pytest

from backend.importer import analyze_file, import_file
from . import fixtures as fx

TODAY = dt.date(2026, 11, 19)


# ---------------------------------------------------------------- 1. формы ds1-ds5

def _shape_ds1():  # заголовки контракта, UTF-8
    s, m = fx.sales_rows(400, 11), fx.money_rows(300, 12)
    return [("sales.csv", fx.sales_contract_csv(s), s), ("money.csv", fx.money_contract_csv(m), m)]


def _shape_ds3():  # sales.xlsx с русскими заголовками и датами Excel; money.csv: «;», utf-8-sig, дд.мм.гггг, запятая, Приход/Расход
    s, m = fx.sales_rows(400, 13), fx.money_rows(300, 14)
    return [("sales.xlsx", fx.sales_ru_xlsx(s), s), ("money.csv", fx.money_ru_csv(m), m)]


def _shape_ds4():  # услуги: без количества, USD, крупные суммы
    s = [{**r, "quantity": 1, "amount": r["amount"] * 100} for r in fx.sales_rows(120, 15)]
    body = [[r["date"].isoformat(), r["product"], r["amount"], r["customer"] or ""] for r in s]
    return [("sales.csv", fx.to_csv_bytes(["date", "product", "amount", "customer"], body), s),
            ("money.csv", fx.money_contract_csv(fx.money_rows(100, 16)), fx.money_rows(100, 16))]


@pytest.mark.parametrize("shape", [_shape_ds1, _shape_ds3, _shape_ds4], ids=["ds1", "ds3", "ds4"])
def test_synthetic_dataset_shapes_import_cleanly(shape):
    for name, data, truth in shape():
        res = import_file(data, name, auto_confirm=True, today=TODAY)
        assert res.status == "done" and not res.report.errors, (name, res.report.summary_ru)
        assert res.report.rows_dropped == 0 and res.report.rows_loaded == len(truth)
        assert sum(r.amount for r in res.rows) == pytest.approx(sum(t["amount"] for t in truth))
        if name.startswith("sales"):  # помесячные суммы продаж совпадают с исходными
            got, want = {}, {}
            for r in res.rows:
                got[r.date.strftime("%Y-%m")] = got.get(r.date.strftime("%Y-%m"), 0) + r.amount
            for t in truth:
                want[t["date"].strftime("%Y-%m")] = want.get(t["date"].strftime("%Y-%m"), 0) + t["amount"]
            assert got == pytest.approx(want)


def test_ds3_flow_analyze_then_confirm_with_meta_style_mapping():
    """Как в Ч4: сопоставление и value_map приходят из meta.json и подтверждаются без изменений."""
    data = fx.money_ru_csv(fx.money_rows(100, 21))
    a = analyze_file(data, "money.csv")
    assert a.suggestion.kind == "money" and a.suggested_mapping.direction_values == {"in": ["Приход"], "out": ["Расход"]}
    cm = {"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма", "direction": "Тип операции", "category": "Статья", "counterparty": "Контрагент"},
          "direction_values": {"in": ["Приход"], "out": ["Расход"]}}
    res = import_file(data, "money.csv", mapping=cm, today=TODAY)
    assert res.status == "done" and res.report.rows_loaded == 100
    assert res.report.to_dict()["column_mapping"]["mapping"] == cm["mapping"]


# Реальные наборы Ч4 (data/sets/<id>/upload, canonical, ground_truth.json): test_real_data.py
