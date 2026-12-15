"""Соответствие импорта контрактам v1.2.2: схемы, закрытые реестры, R9, R11, order_id."""
from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import json
import random
from pathlib import Path

import pytest

from backend.importer import (FILE_LEVEL_CODES, ISSUE_SEVERITY, ColumnMapping, MappingPlan, analyze_file, import_file,
                              money_key_parts, row_hash, sale_key_parts)
from backend.importer import contract
from backend.importer.report import IssueLog, UnknownIssueCode
from . import fixtures as fx
from .schemas import check, check_preview, check_result, contracts_dir, enums_json

TODAY = dt.date(2026, 11, 19)
PKG = Path(__file__).resolve().parents[1]


def imp(data, name="a.csv", **kw):
    kw.setdefault("auto_confirm", True)
    kw.setdefault("today", TODAY)
    return import_file(data, name, **kw)


# ================================================================ 1. реестры совпадают с enums.json

def test_issue_registry_matches_enums_json():
    e = enums_json()
    assert list(ISSUE_SEVERITY) == e["upload_issue_codes"]
    assert ISSUE_SEVERITY == e["upload_issue_default_severity"]
    assert FILE_LEVEL_CODES == set(e["upload_issue_file_level"]) == {
        "too_many_dropped", "month_gaps", "currency_mismatch", "blank_rows",
        "quantity_defaulted", "amount_computed", "category_defaulted", "direction_from_sign", "direction_from_columns"}
    assert len(e["upload_issue_file_level"]) == 9
    f = e["column_mapping_fields"]
    assert set(contract.MAPPING_FIELDS["sales"]) == set(f["sales"]["required"]) | {x for g in f["sales"]["one_of_required"] for x in g} | set(f["sales"]["optional"])
    assert set(contract.MAPPING_FIELDS["money"]) == set(f["money"]["required"]) | {x for g in f["money"]["one_of_required"] for x in g if "=" not in x} | set(f["money"]["optional"])
    assert set(contract.API_ERROR_CODES) == set(e["api_error_codes"])
    assert set(contract.READER_TO_API.values()) <= set(e["api_error_codes"])
    assert set(contract.CURRENCIES) == set(e["currencies"])
    schema = json.loads((contracts_dir() / "upload_report.schema.json").read_text(encoding="utf-8"))
    assert schema["$defs"]["issue"]["properties"]["code"]["enum"] == e["upload_issue_codes"]


def _literal_codes() -> list[tuple[str, int, str]]:
    """Все коды-литералы в вызовах log.add / add_text / _drop / _amount_like в исходниках модуля."""
    found = []
    for p in sorted(PKG.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            name = node.func.attr
            args = node.args
            if name in ("add", "add_text", "_drop") and args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
                found.append((p.name, node.lineno, args[0].value))
            if name == "add" and args and isinstance(args[0], ast.JoinedStr):  # f"outlier_{f}"
                found.append((p.name, node.lineno, "<f-string>"))
            if name == "_amount_like":
                for a in args[3:5]:
                    if isinstance(a, ast.Constant):
                        found.append((p.name, node.lineno, a.value))
    return found


def test_every_issue_code_literal_in_source_is_in_enums():
    codes = _literal_codes()
    assert len(codes) > 40, "не нашлись вызовы log.add: тест устарел"
    bad = [(f, ln, c) for f, ln, c in codes if c != "<f-string>" and c not in enums_json()["upload_issue_codes"]]
    assert not bad, f"коды вне enums.json: {bad}"
    assert not any(c.startswith("drop_") for _, _, c in codes)
    from backend.importer.text import DROP_REASONS
    assert set(DROP_REASONS) <= contract.ROW_DROP_CODES


def test_issue_log_rejects_unknown_codes_and_forces_file_level_column():
    log = IssueLog()
    for bad in ("drop_bad_date", "file_note", "bad_mapping", "kind_mismatch", "bad_input"):
        with pytest.raises(UnknownIssueCode):
            log.add(bad, "x")
    log.add("month_gaps", "нет месяцев", column="Дата", count=2)
    log.add("bad_date", "{n}", column="Дата", row=7)
    built = {i.code: i for i in log.build()}
    assert built["month_gaps"].column is None and built["month_gaps"].severity == "warning"
    assert built["bad_date"].severity == "error" and built["bad_date"].example_rows == [7]


def _battery():
    """Набор импортов, затрагивающий почти все ветки проверок."""
    out = []
    d1, d2 = fx.dirty_sales_csv(), fx.dirty_money_csv()
    out += [("dirty_sales.csv", d1.content, {}), ("dirty_money.csv", d2.content, {})]
    out.append(("ru.xlsx", fx.sales_ru_xlsx(fx.sales_rows(200, 3), title_rows=2, totals=True), {}))
    out.append(("money.csv", fx.money_ru_csv(fx.money_rows(200, 4)), {"category_map": {"out": {"Налоги": "tax"}}}))
    gaps = [r for r in fx.sales_rows(200, 5, n_months=6) if r["date"].month != 3]
    out.append(("gaps.csv", fx.sales_contract_csv(gaps), {}))
    body = [["05.01.2024", "1 000", "", "Выручка", "KZT"], ["06.01.2024", "", "300,5", "Аренда", "USD"],
            ["07.01.2024", "", "", "Пусто", "KZT"], ["08.01.2024", "10", "20", "Оба", "KZT"]] * 3
    out.append(("dual.csv", fx.to_csv_bytes(["Дата", "Приход", "Расход", "Статья", "Валюта"], body, delimiter=";"),
                {"kind": "money", "currency": "KZT"}))
    body = [["03.04.2024", "Латте", "2", "2400"], ["05.06.2024", "Чай", "-1", "-600"], ["07.06.2024", "Чай", "0", "600"],
            ["07.06.2024", "Чай", "1", "0"], ["08.06.2024", "Чай", "1", "1,234"], ["", "", "", ""],
            ["08.06.2024", "Чай", "1", "-5"], ["2099-01-01", "Чай", "1", "5"]]
    out.append(("misc.csv", fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], body, delimiter=";"), {}))
    out.append(("svc.csv", fx.to_csv_bytes(["Дата", "Услуга", "Сумма"], [["05.01.2024", "Сайт", "100000"]] * 3, delimiter=";"), {"kind": "sales"}))
    out.append(("sign.csv", fx.to_csv_bytes(["Дата", "Сумма"], [["05.01.2024", "-500"], ["06.01.2024", "900"]], delimiter=";"), {"kind": "money"}))
    out.append(("bad.csv", fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], [["x", "Чай", "1", "5"]] * 5 + [["05.01.2024", "Чай", "1", "5"]], delimiter=";"), {}))
    return out


def test_every_runtime_issue_code_is_in_enums(monkeypatch):
    seen: set[str] = set()
    orig = IssueLog.add

    def spy(self, code, *a, **kw):
        seen.add(code)
        return orig(self, code, *a, **kw)

    monkeypatch.setattr(IssueLog, "add", spy)
    for name, data, kw in _battery():
        res = imp(data, name, **kw)
        check_result(res)
    assert seen <= set(enums_json()["upload_issue_codes"])
    assert len(seen) >= 25, sorted(seen)  # батарея действительно проходит по проверкам


# ================================================================ 2. схемы

@pytest.mark.parametrize("idx", range(len(_battery())), ids=[b[0] for b in _battery()])
def test_upload_report_and_rows_pass_schemas(idx):
    name, data, kw = _battery()[idx]
    res = imp(data, name, **kw)
    check_result(res)
    if res.report.kind == "sales":
        assert "unmapped_categories" not in res.report.to_dict()


def test_failed_reports_pass_schema():
    too_many = imp(fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма"], [["x", "Чай", "1", "5"]] * 5 + [["05.01.2024", "Чай", "1", "5"]],
                                   delimiter=";"))
    assert too_many.status == "failed"
    d = too_many.report.to_dict()
    tm = next(i for i in d["issues"] if i["code"] == "too_many_dropped")
    assert tm["column"] is None and tm["count"] == 5 and d["rows_loaded"] == 0 and d["error_message_ru"]
    check_result(too_many)
    for data, name in [(b"", "a.csv"), (b"%PDF", "a.pdf"), (b"PK\x03\x04xx", "a.xlsx")]:
        res = import_file(data, name)
        check_result(res)


def test_needs_mapping_report_passes_schema():
    for data, name in [(fx.sales_contract_csv(fx.sales_rows(20)), "a.csv"), ("Колонка1;Колонка2\n1;2\n".encode(), "money.csv")]:
        res = import_file(data, name)
        assert res.status == "needs_mapping"
        d = res.report.to_dict()
        assert d["upload_id"] is None and d["rows_loaded"] == 0 and d["finished_at"] is None
        assert set(d) <= {"upload_id", "kind", "filename", "status", "column_mapping", "rows_total", "rows_loaded", "rows_dropped",
                          "issues", "period_from", "period_to", "error_message_ru", "created_at", "finished_at", "summary_ru"}
        check_result(res)


def test_report_has_no_internal_fields():
    res = imp(fx.money_ru_csv(fx.money_rows(50)))
    d = res.report.to_dict()
    for f in ("encoding", "delimiter", "sheet", "header_row", "blank_rows", "notes"):
        assert f not in d
    assert res.report.encoding == "utf-8-sig" and res.report.delimiter == ";"  # внутри модуля остались
    for u in d["unmapped_categories"]:
        assert set(u) <= {"direction", "category", "rows", "suggested_cost_class"}


def test_upload_preview_passes_schema():
    cases = [(fx.sales_ru_xlsx(fx.sales_rows(30), title_rows=2), "a.xlsx"), (fx.money_ru_csv(fx.money_rows(30)), "m.csv"),
             (fx.sales_contract_csv(fx.sales_rows(30)), "s.csv"), ("Колонка1;Колонка2\n1;2\n".encode(), "x.csv"),
             (fx.to_csv_bytes(["Дата", "Приход", "Расход"], [["05.01.2024", "1", ""]]), "d.csv")]
    for data, name in cases:
        p = analyze_file(data, name)
        check_preview(p)
    p = analyze_file(cases[0][0], "a.xlsx")
    assert p.to_dict()["suggested_mapping"]["header_row"] == 3 and p.sheet == "Продажи"
    assert all(isinstance(c, (str, type(None))) for r in p.sample_rows for c in r)


def test_column_mapping_roundtrip_through_import():
    """suggested_mapping из предпросмотра -> import_file -> UploadReport.column_mapping: тот же ColumnMapping."""
    for data, name in [(fx.money_ru_csv(fx.money_rows(60)), "m.csv"), (fx.sales_ru_xlsx(fx.sales_rows(60)), "s.xlsx"),
                       (fx.sales_contract_csv(fx.sales_rows(60)), "c.csv")]:
        cm = analyze_file(data, name).to_dict()["suggested_mapping"]
        check("column_mapping", cm)
        res = import_file(data, name, mapping=cm, today=TODAY)
        assert res.status == "done"
        assert res.report.to_dict()["column_mapping"] == cm
        check_result(res)


def test_contract_example_column_mapping_is_accepted():
    ex = json.loads((contracts_dir() / "examples" / "column_mapping.example.json").read_text(encoding="utf-8"))
    cm = ColumnMapping.from_dict(ex)
    assert cm.to_dict() == ex
    plan = MappingPlan.from_contract(cm)
    assert plan.header_row == 3 and plan.date_order == "dmy" and plan.decimal == "," and plan.value_map["direction"]["Расход"] == "out"


def test_optional_fields_omitted_in_rows():
    body = [["2024-01-05", "Латте", "1", "1200", "", "", "", ""]]
    res = imp(fx.to_csv_bytes(["date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id"], body))
    d = res.sales[0].to_dict()
    assert d == {"date": "2024-01-05", "product": "Латте", "quantity": 1.0, "amount": 1200.0}
    check("sale_row", d)
    m = imp(fx.to_csv_bytes(fx.CONTRACT_MONEY, [["2024-01-05", "100", "in", "Выручка", ""]])).money[0].to_dict()
    assert "counterparty" not in m and m["cost_class"] == "revenue"
    check("money_row", m)


def test_zero_quantity_with_amount_dropped_and_negative_unit_cost_cleared():
    body = [["2024-01-05", "Чай", "0", "600", "10"], ["2024-01-06", "Чай", "1", "600", "-5"], ["2024-01-07", "Чай", "1", "600", "200"]]
    res = imp(fx.to_csv_bytes(["date", "product", "quantity", "amount", "unit_cost"], body))
    assert res.report.issue("zero_quantity").count == 1 and res.report.issue("zero_quantity").example_rows == [2]
    assert [s.unit_cost for s in res.sales] == [None, 200.0] and res.report.issue("bad_unit_cost").count == 1
    check_result(res)


@pytest.mark.parametrize("seed", range(15))
def test_fuzz_outputs_always_pass_schemas(seed):
    rnd = random.Random(seed)
    junk = ["", " ", "—", "н/д", "1e999", "12,5", "-3", "0", "abc", "31.02.2024", "2024-13-01", "Итого", "x" * 400, "(100)", "1 000,5"]
    rows = []
    for r in fx.sales_rows(60, seed):
        row = [r["date"].isoformat(), r["product"], r["quantity"], r["amount"], r["customer"] or "", r["channel"], r["unit_cost"], f"ЧЕК-{rnd.randint(1, 40)}"]
        for j in range(len(row)):
            if rnd.random() < 0.08:
                row[j] = rnd.choice(junk)
        rows.append(row)
    res = imp(fx.to_csv_bytes(fx.CONTRACT_SALES + ["order_id"], rows))
    check_result(res)


# ================================================================ 3. row_hash по R11

def _vectors():
    return json.loads((contracts_dir() / "tests" / "row_hash_vectors.json").read_text(encoding="utf-8"))["vectors"]


def _parts(row, kind):
    g = row.get
    if kind == "sales":
        return sale_key_parts(g("date"), g("product"), g("quantity"), g("amount"), g("customer"), g("channel"), g("unit_cost"), g("order_id"))
    return money_key_parts(g("date"), g("amount"), g("direction"), g("category"), g("counterparty"))


@pytest.mark.parametrize("i", range(6))
def test_row_hash_vectors(i):
    v = _vectors()[i]
    parts = _parts(v["row"], v["kind"])
    assert "\x1f".join(parts) == v["payload"]
    assert row_hash(parts).hex() == v["row_hash_hex"]


def _ref():
    spec = importlib.util.spec_from_file_location("row_hash_ref", contracts_dir() / "tests" / "row_hash_ref.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_row_hash_equals_reference_on_imported_rows():
    ref = _ref()
    body = []
    for k, r in enumerate(fx.sales_rows(300, 31)):
        body.append([r["date"].isoformat(), "  " + r["product"].upper() + "  ", r["quantity"], r["amount"] + 0.005 * (k % 3),
                     r["customer"] or "", r["channel"], r["unit_cost"], f"Чек  {k // 2}" if k % 5 else ""])
    body.append(["2024-02-02", "Возврат", "-1", "-0.004", "", "", "", "R-1"])  # -0.00 -> 0.00 в ключе
    res = imp(fx.to_csv_bytes(fx.CONTRACT_SALES + ["order_id"], body))
    assert res.status == "done"
    for row, key in zip(res.sales, res.sale_keys):
        assert key.hex == ref.row_hash(row.to_dict(), "sales")
    money = imp(fx.money_ru_csv(fx.money_rows(200, 32)))
    for row, key in zip(money.money, money.money_keys):
        assert key.hex == ref.row_hash(row.to_dict(), "money")
    assert [k.dup_idx for k in money.money_keys] == [d for _, d in ref.dup_indices([m.to_dict() for m in money.money], "money")]


def test_order_id_changes_row_hash():
    base = ["2024-01-05", "Латте", "1", "1200"]
    a = imp(fx.to_csv_bytes(["date", "product", "quantity", "amount", "order_id"], [base + ["Ч-1"], base + ["Ч-2"], base + ["ч-1 "]]))
    assert [k.dup_idx for k in a.sale_keys] == [0, 0, 1]  # «ч-1 » = «Ч-1» после нормализации
    assert a.report.exact_duplicate_rows == 1


# ================================================================ 4. order_id

ORDER_HEADERS = ["Номер чека", "Номер заказа", "Чек", "Заказ", "Накладная", "Документ", "Invoice", "Order", "№ чека", "Order ID", "InvoiceNo"]


@pytest.mark.parametrize("header", ORDER_HEADERS)
def test_order_id_mapped_by_header(header):
    body = [["05.01.2024", "Латте", "2", "2400", f"{1000 + i // 2}"] for i in range(30)]
    data = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма", header], body, delimiter=";")
    p = analyze_file(data, "a.csv")
    assert p.to_dict()["suggested_mapping"]["mapping"].get("order_id") == header
    res = imp(data)
    assert [s.order_id for s in res.sales[:3]] == ["1000", "1000", "1001"]
    check_result(res)


def test_order_id_mapped_by_content_when_header_unknown():
    body = [["05.01.2024", "Латте", "2", "2400", f"ЧК-{100 + i // 2:05d}"] for i in range(40)]
    data = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма", "Основание"], body, delimiter=";")
    sug = analyze_file(data, "a.csv").suggestion
    f = next(x for x in sug.fields if x.field == "order_id")
    assert f.column == "Основание" and f.level != "high" and sug.needs_confirmation  # по содержимому: подтверждает владелец
    assert imp(data).sales[0].order_id == "ЧК-00100"


def test_order_id_not_taken_from_sku_customer_or_dates():
    body = [["05.01.2024", "Латте", "2", "2400", f"SKU-{i % 3}", f"C-{i:04d}", "05.01.2024"] for i in range(40)]
    data = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Сумма", "Артикул", "Код клиента", "Дата документа"], body, delimiter=";")
    assert "order_id" not in analyze_file(data, "a.csv").suggestion.plan.columns
    # «Дата заказа» — дата, а не номер заказа
    data2 = fx.to_csv_bytes(["Дата заказа", "Товар", "Количество", "Сумма"], [["05.01.2024", "Латте", "2", "2400"]] * 5, delimiter=";")
    cols = analyze_file(data2, "a.csv").suggestion.plan.columns
    assert cols["date"] == "Дата заказа" and "order_id" not in cols


def test_order_id_from_excel_numbers_and_long_values():
    rows = [[dt.datetime(2024, 1, 5), "Латте", 1, 1200, 125.0], [dt.datetime(2024, 1, 5), "Чай", 1, 600, "x" * 101],
            [dt.datetime(2024, 1, 6), "Чай", 1, 600, None]]
    data = fx.to_xlsx_bytes({"Л": [["Дата", "Товар", "Количество", "Сумма", "Номер чека"]] + rows})
    res = imp(data, "a.xlsx")
    assert [s.order_id for s in res.sales] == ["125", None, None]
    eo = next(i for i in res.report.issues if i.code == "empty_optional" and i.column == "Номер чека")
    assert eo.count == 2 and "длиннее 100" in eo.message_ru
    check_result(res)


# ================================================================ 5. v1.2.3: R21, kind = null, currency из mapping

R21_FILES = {
    "dual": (["Дата", "Приход", "Расход", "Статья"], [["05.01.2024", "1000", "", "Выручка"], ["06.01.2024", "", "300", "Аренда"]] * 3, "money"),
    "sign": (["Дата", "Сумма", "Статья"], [["05.01.2024", "-500", "Аренда"], ["06.01.2024", "900", "Выручка"]] * 3, "money"),
    "no_category": (["Дата", "Сумма", "Тип операции"], [["05.01.2024", "500", "Расход"], ["06.01.2024", "900", "Приход"]] * 3, "money"),
    "price": (["Дата", "Товар", "Количество", "Цена"], [["05.01.2024", "Чай", "2", "300"], ["06.01.2024", "Кофе", "1", "900"]] * 3, "sales"),
    "no_quantity": (["Дата", "Услуга", "Сумма"], [["05.01.2024", "Сайт", "100000"], ["06.01.2024", "Логотип", "50000"]] * 3, "sales"),
}


@pytest.mark.parametrize("name", list(R21_FILES))
def test_r21_mappings_are_contract_mappings(name):
    head, body, kind = R21_FILES[name]
    data = fx.to_csv_bytes(head, body, delimiter=";")
    p = analyze_file(data, "a.csv", kind=kind)
    check_preview(p)
    cm = p.to_dict()["suggested_mapping"]
    assert cm is not None, f"{name}: suggested_mapping = null"
    res = import_file(data, "a.csv", mapping=cm, today=TODAY)
    assert res.status == "done" and res.report.rows_loaded == 6
    assert res.report.to_dict()["column_mapping"] == cm
    check_result(res)
    code = {"dual": "direction_from_columns", "sign": "direction_from_sign", "no_category": "category_defaulted",
            "price": "amount_computed", "no_quantity": "quantity_defaulted"}[name]
    i = res.report.issue(code)
    assert i and i.column is None and i.count == 6 and i.severity == "warning"


def test_amount_computed_only_for_empty_amount_cells():
    head = ["Дата", "Товар", "Количество", "Сумма", "Цена"]
    body = [["05.01.2024", "Чай", "2", "600", "300"], ["06.01.2024", "Чай", "3", "", "300"], ["07.01.2024", "Чай", "1", "", ""]]
    cm = {"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма", "unit_price": "Цена"}}
    res = import_file(fx.to_csv_bytes(head, body, delimiter=";"), "a.csv", mapping=cm, today=TODAY)
    assert [s.amount for s in res.sales] == [600.0, 900.0]
    assert res.report.issue("amount_computed").count == 1 and res.report.issue("empty_amount").count == 1
    check_result(res)


def test_zero_with_direction_from_sign_is_dropped():
    """R21 называет код zero_amount, но MoneyRow.amount > 0: строка отбрасывается кодом amount_not_positive [допущение]."""
    cm = {"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма"}, "direction_from_sign": True}
    data = fx.to_csv_bytes(["Дата", "Сумма"], [["05.01.2024", "-500"], ["06.01.2024", "0"], ["07.01.2024", "900"]], delimiter=";")
    res = import_file(data, "a.csv", mapping=cm, today=TODAY)
    assert [(m.direction, m.amount) for m in res.money] == [("out", 500.0), ("in", 900.0)]
    assert res.report.issue("amount_not_positive").count == 1
    check_result(res)


def test_kind_is_null_when_not_determined():
    res = import_file("Колонка1;Колонка2\n1;2\n".encode(), "money_2024.csv")
    assert res.status == "needs_mapping" and res.report.to_dict()["kind"] is None  # имя файла не угадывается
    check_result(res)
    bad = import_file(b"", "money.csv")
    assert bad.status == "failed" and bad.report.to_dict()["kind"] is None
    check_result(bad)
    assert import_file(b"", "x.csv", kind="money").report.kind == "money"  # переданный тип сохраняется
    assert import_file(fx.sales_contract_csv(fx.sales_rows(10)), "money.csv").report.kind == "sales"  # определён по столбцам


def test_currency_comes_from_mapping_only():
    head = ["Дата", "Товар", "Количество", "Сумма", "Валюта"]
    body = [["05.01.2024", "Чай", "1", "600", "KZT"], ["06.01.2024", "Чай", "1", "600", "USD"]]
    data = fx.to_csv_bytes(head, body, delimiter=";")
    base = {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма"}
    without = import_file(data, "a.csv", mapping={"kind": "sales", "mapping": base}, currency="KZT", today=TODAY)
    assert without.report.issue("currency_mismatch") is None  # столбец не сопоставлен — модуль его не ищет
    with_cur = import_file(data, "a.csv", mapping={"kind": "sales", "mapping": {**base, "currency": "Валюта"}}, currency="KZT", today=TODAY)
    cm = with_cur.report.issue("currency_mismatch")
    assert cm and cm.column is None and cm.count == 1 and cm.example_rows == [3]
    assert "currency" not in with_cur.sales[0].to_dict()
    sug = analyze_file(data, "a.csv").to_dict()["suggested_mapping"]
    assert sug["mapping"]["currency"] == "Валюта"
    check_result(with_cur)
