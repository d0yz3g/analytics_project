import datetime as dt
import json
import random

import pytest

from backend.importer import import_file, load_category_map_csv, normalize_category_map
from backend.importer.categories import CategoryMapError
from backend.importer.models import MappingInvalid
from . import fixtures as fx

TODAY = dt.date(2026, 11, 19)


def imp(data, name="a.csv", **kw):
    kw.setdefault("auto_confirm", True)
    kw.setdefault("today", TODAY)
    return import_file(data, name, **kw)


def codes(res):
    return {i.code for i in res.report.issues}


def invariant(res):
    r = res.report
    assert r.rows_loaded + r.rows_dropped <= r.rows_total
    if r.status == "done":
        assert r.rows_loaded + r.rows_dropped == r.rows_total
        assert len(res.rows) == r.rows_loaded == len(res.keys)
    json.dumps(r.to_dict(), ensure_ascii=False)  # отчёт всегда сериализуется


# ---------------------------------------------------------------- чистые файлы

def test_clean_sales_csv_roundtrip_exact():
    rows = fx.sales_rows(300)
    res = imp(fx.sales_contract_csv(rows))
    assert res.status == "done"
    assert res.report.rows_total == res.report.rows_loaded == 300 and res.report.rows_dropped == 0
    assert [(s.date, s.product, s.quantity, s.amount, s.customer, s.channel, s.unit_cost) for s in res.sales] == \
           [(r["date"], r["product"], float(r["quantity"]), r["amount"], r["customer"], r["channel"], r["unit_cost"]) for r in rows]
    assert (res.report.period_from, res.report.period_to) == ("2024-01", "2024-06")
    assert not res.report.errors and "300 из 300" in res.report.summary_ru
    invariant(res)


def test_clean_sales_xlsx_with_titles_totals_and_excel_dates():
    rows = fx.sales_rows(120)
    res = imp(fx.sales_ru_xlsx(rows, title_rows=2, totals=True), "a.xlsx")
    assert res.status == "done" and res.report.rows_loaded == 120 and res.report.rows_dropped == 1
    assert "total_row" in codes(res) and res.report.issue("total_row").severity == "error"
    assert sum(s.amount for s in res.sales) == pytest.approx(sum(r["amount"] for r in rows))
    invariant(res)


def test_money_ds3_style_semicolon_bom_decimal_comma():
    rows = fx.money_rows(200)
    res = imp(fx.money_ru_csv(rows))
    assert res.status == "done" and res.report.encoding == "utf-8-sig" and res.report.delimiter == ";"
    assert len(res.money) == 200
    assert sum(m.amount for m in res.money if m.direction == "in") == pytest.approx(sum(r["amount"] for r in rows if r["direction"] == "in"))
    assert {m.direction for m in res.money} == {"in", "out"} and all(m.amount > 0 for m in res.money)
    invariant(res)


@pytest.mark.parametrize("enc", ["cp1251", "cp866", "utf-8"])
@pytest.mark.parametrize("date_fmt", ["%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%y"])
def test_money_formats_matrix(enc, date_fmt):
    rows = fx.money_rows(60, n_months=12)
    res = imp(fx.money_ru_csv(rows, encoding=enc, date_fmt=date_fmt, delimiter=";"))
    assert res.status == "done" and [m.date for m in res.money] == [r["date"] for r in rows]


# ---------------------------------------------------------------- «грязный» набор (по Ч4, раздел 3)

def test_dirty_sales_matches_expected_counts():
    d = fx.dirty_sales_csv()
    res = imp(d.content)
    r = res.report
    assert (r.rows_total, r.rows_loaded, r.rows_dropped) == (d.total, d.loaded, d.dropped) == (1000, 987, 13)
    assert res.status == "done"
    by = {i.code: i.count for i in r.issues if i.severity == "error"}
    assert by == {"bad_date": 2, "empty_product": 2, "bad_amount": 2, "bad_quantity": 1,
                  "empty_date": 1, "empty_amount": 1, "empty_quantity": 1,
                  "date_out_of_range": 1, "zero_row": 1, "total_row": 1}
    # десятичная запятая и пробелы в числах нормализованы, значения совпадают с исходными
    assert [s.amount for s in res.sales] == [row["amount"] for row in d.clean_rows]
    assert d.comma_rows == 10
    # у каждой отброшенной строки есть номер строки файла (заголовок — строка 1)
    for i in r.issues:
        if i.severity == "error":
            assert i.example_rows and all(x > 1 for x in i.example_rows) and len(i.example_rows) <= 5
    invariant(res)


def test_dirty_money_matches_expected_counts():
    d = fx.dirty_money_csv()
    res = imp(d.content)
    r = res.report
    assert (r.rows_total, r.rows_loaded, r.rows_dropped) == (600, 595, 5)
    assert {"bad_date", "bad_amount", "amount_not_positive", "unknown_direction"} <= codes(res)
    assert r.issue("amount_not_positive").count == 2
    assert r.issue("unknown_direction").column == "Тип операции" and len(r.issue("unknown_direction").example_rows) == 1
    invariant(res)


def test_messages_are_russian_and_use_correct_plurals():
    res = imp(fx.dirty_sales_csv().content)
    msgs = {i.code: i.message_ru for i in res.report.issues}
    assert msgs["bad_date"] == "Отброшено 2 строки: не удалось распознать дату в столбце «date»."
    assert msgs["empty_date"].startswith("Отброшено 1 строка:")
    assert "Загружено 987 из 1000 строк, отброшено 13." in res.report.summary_ru


# ---------------------------------------------------------------- дубликаты и ключи

def test_exact_duplicates_inside_file_are_kept_with_dup_idx():
    one = {"date": dt.date(2024, 1, 5), "product": "Латте", "quantity": 1, "amount": 1200.0, "customer": None, "channel": "Касса", "unit_cost": 480.0}
    rows = [one, one, one, {**one, "amount": 999.0}]
    res = imp(fx.sales_contract_csv(rows))
    assert len(res.sales) == 4 and [k.dup_idx for k in res.sale_keys] == [0, 1, 2, 0]
    assert res.report.exact_duplicate_rows == 2 and "exact_duplicates" in codes(res)
    assert len({(k.row_hash, k.dup_idx) for k in res.sale_keys}) == 4


def test_reupload_gives_identical_keys_and_hash_ignores_case_and_spaces():
    rows = fx.sales_rows(100)
    a = imp(fx.sales_contract_csv(rows))
    b = imp(fx.sales_contract_csv(rows, delimiter=";", encoding="cp1251"))
    assert [(k.row_hash, k.dup_idx) for k in a.sale_keys] == [(k.row_hash, k.dup_idx) for k in b.sale_keys]
    shouty = [{**r, "product": "  " + r["product"].upper() + " "} for r in rows]
    c = imp(fx.sales_contract_csv(shouty))
    assert [k.row_hash for k in a.sale_keys] == [k.row_hash for k in c.sale_keys]
    assert len(a.sale_keys[0].row_hash) == 32 and len(a.sale_keys[0].hex) == 64


def test_spelling_variants_are_merged():
    rows = fx.sales_rows(30)
    for i in range(0, 30, 3):
        rows[i] = {**rows[i], "product": "латте"}
        rows[i + 1] = {**rows[i + 1], "product": "Латте"}
    res = imp(fx.sales_contract_csv(rows))
    names = {s.product for s in res.sales if s.product.casefold() == "латте"}
    assert len(names) == 1 and "merged_spellings" in codes(res)


# ---------------------------------------------------------------- возвраты, знаки, нули

def test_returns_are_kept_negative_and_reported():
    rows = fx.sales_rows(40)
    rows += [{**rows[0], "quantity": -1, "amount": -rows[0]["amount"]}]
    res = imp(fx.sales_contract_csv(rows))
    assert res.sales[-1].quantity < 0 and res.sales[-1].amount < 0 and "returns" in codes(res)
    assert "sign_mismatch" not in codes(res)


def test_mixed_signs_warned_but_loaded():
    rows = fx.sales_rows(20) + [{**fx.sales_rows(1)[0], "quantity": 2, "amount": -500.0}]
    res = imp(fx.sales_contract_csv(rows))
    assert "sign_mismatch" in codes(res) and res.report.rows_loaded == 21


# ---------------------------------------------------------------- даты

def test_future_dates_dropped_unless_allowed():
    rows = fx.sales_rows(20) + [{**fx.sales_rows(1)[0], "date": dt.date(2027, 5, 1)}]
    data = fx.sales_contract_csv(rows)
    assert imp(data).report.rows_dropped == 1 and "date_future" in codes(imp(data))
    assert imp(data, allow_future=True).report.rows_dropped == 0


def test_ambiguous_date_order_warns_and_can_be_forced():
    body = [["03.04.2024", "Латте", 1, 100], ["05.06.2024", "Чай", 1, 50]]
    data = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body, delimiter=";")
    res = imp(data)
    assert [s.date for s in res.sales] == [dt.date(2024, 4, 3), dt.date(2024, 6, 5)] and "ambiguous_date_order" in codes(res)
    forced = import_file(data, "a.csv", mapping={"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма"}, "date_format": "%m.%d.%Y"}, today=TODAY)
    assert forced.sales[0].date == dt.date(2024, 3, 4) and "ambiguous_date_order" not in codes(forced)


def test_month_first_file_detected_by_evidence():
    body = [["01/13/2024", "Латте", 1, 100], ["02/05/2024", "Чай", 1, 50]]
    res = imp(fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body))
    assert [s.date for s in res.sales] == [dt.date(2024, 1, 13), dt.date(2024, 2, 5)]


def test_missing_month_reported():
    rows = [r for r in fx.sales_rows(200, n_months=6) if r["date"].month != 3]
    res = imp(fx.sales_contract_csv(rows))
    gap = next(i for i in res.report.issues if i.code == "month_gaps")
    assert "2024-03" in gap.message_ru


# ---------------------------------------------------------------- числа

def test_ambiguous_thousands_number_warned_and_hint_applied():
    body = [["2024-01-05", "Латте", 1, "1,234"], ["2024-01-06", "Чай", 1, "600"]]
    data = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body, delimiter=";")
    res = imp(data)
    assert res.sales[0].amount == 1.23 and "ambiguous_number" in codes(res)
    cols = {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма"}
    forced = import_file(data, "a.csv", mapping={"kind": "sales", "mapping": cols, "decimal_separator": "."}, today=TODAY)
    assert forced.sales[0].amount == 1234.0 and "ambiguous_number" not in codes(forced)
    forced2 = import_file(data, "a.csv", mapping={"kind": "sales", "mapping": cols, "decimal_separator": ","}, today=TODAY)
    assert forced2.sales[0].amount == 1.23 and "ambiguous_number" not in codes(forced2)


def test_thousands_sep_with_dot_decimal_column():
    body = [["2024-01-05", "Латте", 1, "1,234.50"], ["2024-01-06", "Чай", 2, "1,200"], ["2024-01-07", "Чай", 1, "600.5"]]
    res = imp(fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body))
    assert [s.amount for s in res.sales] == [1234.5, 1200.0, 600.5] and "ambiguous_number" not in codes(res)


def test_bad_optional_unit_cost_is_blanked_not_dropped():
    body = [["2024-01-05", "Латте", 1, 100, "", "", "много"], ["2024-01-06", "Чай", 1, 50, "", "", "20"]]
    res = imp(fx.to_csv_bytes(fx.CONTRACT_SALES, body))
    assert [s.unit_cost for s in res.sales] == [None, 20.0] and "bad_unit_cost" in codes(res) and res.report.rows_dropped == 0


# ---------------------------------------------------------------- выбросы

def test_outliers_flagged_not_dropped():
    rows = fx.sales_rows(200)
    rows[50] = {**rows[50], "amount": rows[50]["amount"] * 1000}
    res = imp(fx.sales_contract_csv(rows))
    assert res.report.rows_loaded == 200
    assert {"outlier_amount", "outlier_price"} <= codes(res)


def test_wide_natural_spread_is_not_an_outlier():
    rnd = random.Random(3)
    rows = [{**fx.sales_rows(1)[0], "amount": round(10 ** rnd.uniform(3, 7), 2), "quantity": 1, "product": f"Товар {i % 40}"} for i in range(300)]
    assert "outlier_amount" not in codes(imp(fx.sales_contract_csv(rows)))


# ---------------------------------------------------------------- деньги: классы и категории

def test_cost_class_defaults_and_category_map():
    rows = fx.money_rows(120)
    cmap = {"out": {"Закупка сырья": "cogs", "Налоги": "tax", "Кредит: погашение": "financing"}, "in": {"Прочие доходы": "other_income"}}
    res = imp(fx.money_contract_csv(rows), category_map=cmap)
    cls = {(m.direction, m.category): m.cost_class for m in res.money}
    assert cls[("out", "Закупка сырья")] == "cogs" and cls[("out", "Налоги")] == "tax"
    assert cls[("out", "Зарплата")] == "opex" and cls[("in", "Выручка")] == "revenue" and cls[("in", "Прочие доходы")] == "other_income"
    un = {(u["direction"], u["category"]): u for u in res.report.unmapped_categories}
    assert set(un) == {("out", "Зарплата"), ("out", "Аренда"), ("out", "Маркетинг"), ("in", "Выручка")}
    assert un[("out", "Зарплата")] == {"direction": "out", "category": "Зарплата", "rows": un[("out", "Зарплата")]["rows"]}
    assert res.report.issue("unmapped_categories").severity == "warning"


def test_unmapped_hints_are_suggestions_only():
    res = imp(fx.money_contract_csv(fx.money_rows(120)))
    un = {u["category"]: u for u in res.report.unmapped_categories}
    assert un["Налоги"]["suggested_cost_class"] == "tax" and un["Закупка сырья"]["suggested_cost_class"] == "cogs"
    assert all(m.cost_class in ("opex", "revenue") for m in res.money)  # без таблицы ничего не применяется


def test_category_map_validation_and_csv_loader():
    with pytest.raises(CategoryMapError):
        normalize_category_map({"in": {"Выручка": "cogs"}})
    with pytest.raises(CategoryMapError):
        normalize_category_map({"up": {"X": "opex"}})
    csv_bytes = "direction,category,cost_class\nout, Закупка  сырья ,cogs\nin,Выручка,revenue\n".encode()
    m = load_category_map_csv(csv_bytes)
    assert m[("out", "закупка сырья")] == "cogs"
    with pytest.raises(CategoryMapError, match="tax"):  # API: validation_error
        import_file(fx.money_contract_csv(fx.money_rows(10)), "a.csv", auto_confirm=True, category_map={"in": {"X": "tax"}})


def test_category_matching_ignores_case_and_spaces():
    rows = [{**fx.money_rows(1)[0], "category": "ЗАКУПКА  сырья", "direction": "out"}] * 3
    res = imp(fx.money_contract_csv(rows), category_map={"out": {"закупка сырья": "cogs"}})
    assert {m.cost_class for m in res.money} == {"cogs"}


def test_money_without_category_column_gets_placeholder_and_warning():
    data = fx.to_csv_bytes(["Дата", "Сумма", "Тип"], [["05.01.2024", "100", "Приход"], ["06.01.2024", "50", "Расход"]], delimiter=";")
    res = imp(data)
    assert {m.category for m in res.money} == {"Без категории"} and "category_defaulted" in codes(res)


def test_currency_column_mismatch_warned():
    body = [["2024-01-05", "Латте", 1, 100, "", "", "", "KZT"], ["2024-01-06", "Чай", 1, 50, "", "", "", "USD"]]
    data = fx.to_csv_bytes(fx.CONTRACT_SALES + ["Валюта"], body)
    res = imp(data, currency="KZT")
    assert "currency_mismatch" in codes(res) and res.report.rows_loaded == 2


# ---------------------------------------------------------------- отказы с понятным отчётом

def test_too_many_dropped_fails_with_reason_and_no_rows():
    body = [["не дата", "Латте", 1, 100]] * 8 + [["2024-01-05", "Чай", 1, 50]] * 2
    res = imp(fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body))
    assert res.status == "failed" and res.sales == [] and res.report.rows_loaded == 0
    assert "too_many_dropped" in codes(res) and "80%" in res.report.summary_ru
    invariant(res)


def test_nothing_valid_fails():
    res = imp(fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], [["x", "a", 1, "y"]] * 3))
    assert res.status == "failed" and "ни одной корректной" in res.report.summary_ru


@pytest.mark.parametrize("data,name", [(b"", "a.csv"), (b"\x00\x01\x02" * 50, "a.csv"), (b"PK\x03\x04xx", "a.xlsx"), (b"%PDF", "a.pdf")])
def test_unreadable_files_give_failed_report(data, name):
    res = import_file(data, name, auto_confirm=True)
    assert res.status == "failed" and res.report.error_message_ru and res.rows == [] and res.report.issues == []
    assert res.error_code in ("file_unreadable", "unsupported_file_type")
    d = res.report.to_dict()
    assert d["upload_id"] and d["finished_at"] and d["rows_loaded"] == 0


def test_sheet_name_with_braces_does_not_break_report():
    x = fx.sales_ru_xlsx(fx.sales_rows(5), sheet="Лист {1}")
    res = imp(x, "a.xlsx", kind="sales")
    assert res.status == "done"
    with pytest.raises(MappingInvalid) as e:
        import_file(x, "a.xlsx", mapping={"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма"},
                                          "sheet": "{нет}"}, today=TODAY)
    assert "{нет}" in e.value.message_ru


# ---------------------------------------------------------------- «не падать никогда»

def test_fuzz_random_garbage_cells_never_crash_and_invariant_holds():
    rnd = random.Random(42)
    junk = ["", " ", "-", "NaN", "1e999", "9" * 40, "'; DROP TABLE x;--", "=1+1", "\x00", "🙂", "Итого", "#REF!", "(1)", "1,2,3", "31.02.2024",
            "0", "-0", "١٢٣", "٣.٥", "1 2 3", "∞", "2024-99-99", "‮", "a" * 5000]
    for trial in range(30):
        rows = fx.sales_rows(120, seed=trial)
        body = [[r["date"].isoformat(), r["product"], r["quantity"], r["amount"], r["customer"] or "", r["channel"], r["unit_cost"]] for r in rows]
        for _ in range(rnd.randint(1, 40)):
            body[rnd.randrange(len(body))][rnd.randrange(7)] = rnd.choice(junk)
        res = imp(fx.to_csv_bytes(fx.CONTRACT_SALES, body), kind="sales")
        assert res.status in ("done", "failed")
        invariant(res)
    for trial in range(15):
        rows = fx.money_rows(100, seed=trial)
        body = [[r["date"].isoformat(), r["amount"], r["direction"], r["category"], r["counterparty"] or ""] for r in rows]
        for _ in range(rnd.randint(1, 30)):
            body[rnd.randrange(len(body))][rnd.randrange(5)] = rnd.choice(junk)
        res = imp(fx.to_csv_bytes(fx.CONTRACT_MONEY, body), kind="money")
        assert res.status in ("done", "failed")
        invariant(res)
        assert all(m.amount > 0 for m in res.money)


# ---------------------------------------------------------------- прочее

def test_online_retail_style_file_english_headers_price_times_quantity():
    """Открытый датасет из Ч4 (Online Retail): нет столбца суммы, дата вида 12/1/2010 8:26, возвраты с минусом."""
    body = [["536365", "85123A", "WHITE HANGING HEART T-LIGHT HOLDER", 6, "12/1/2010 8:26", "2.55", "17850", "United Kingdom"],
            ["536366", "22633", "HAND WARMER UNION JACK", 6, "12/1/2010 8:28", "1.85", "17850", "United Kingdom"],
            ["C536379", "D", "Discount", -1, "12/1/2010 9:41", "27.5", "14527", "United Kingdom"],
            ["536367", "84879", "ASSORTED COLOUR BIRD ORNAMENT", 32, "12/13/2010 9:00", "1.69", "", "France"]]
    data = fx.to_csv_bytes(["InvoiceNo", "StockCode", "Description", "Quantity", "InvoiceDate", "UnitPrice", "CustomerID", "Country"], body)
    res = imp(data, kind="sales")
    assert res.status == "done" and res.report.rows_dropped == 0
    assert res.sales[0].date == dt.date(2010, 12, 1) and res.sales[3].date == dt.date(2010, 12, 13)  # месяц первым: видно по 12/13
    assert res.sales[0].amount == 15.3 and res.sales[2].amount == -27.5 and res.sales[3].customer is None
    assert "amount_computed" in codes(res) and "returns" in codes(res)
    assert "channel" not in res.plan.columns  # Country не подставляется автоматически [допущение Ч4]
    assert res.plan.columns["order_id"] == "InvoiceNo" and [s.order_id for s in res.sales] == ["536365", "536366", "C536379", "536367"]
    cm = res.report.to_dict()["column_mapping"]  # v1.2.3: цена × количество выражается в ColumnMapping (R21)
    assert cm["mapping"]["unit_price"] == "UnitPrice" and "amount" not in cm["mapping"]
    assert res.report.issue("amount_computed").count == len(res.sales) and res.report.issue("amount_computed").column is None


def test_kind_mismatch_is_reported():
    with pytest.raises(MappingInvalid):
        import_file(fx.money_contract_csv(fx.money_rows(10)), "a.csv", kind="sales",
                    mapping={"kind": "money", "mapping": {"date": "date", "amount": "amount", "direction": "direction", "category": "category"}})


def test_import_writes_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    imp(fx.sales_ru_xlsx(fx.sales_rows(20)), "a.xlsx")
    imp(fx.dirty_sales_csv().content)
    assert list(tmp_path.iterdir()) == []


def test_cli_on_folder(tmp_path, capsys):
    from backend.importer.cli import main
    (tmp_path / "sales.xlsx").write_bytes(fx.sales_ru_xlsx(fx.sales_rows(30)))
    (tmp_path / "money.csv").write_bytes(fx.money_ru_csv(fx.money_rows(30)))
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Загружено 30 из 30 строк" in out
    (tmp_path / "bad.csv").write_bytes(b"\x00\x01" * 50)
    assert main([str(tmp_path / "bad.csv"), "--kind", "sales", "--json"]) == 1
