import pytest

from backend.importer import ColumnMapping, ImporterError, MappingInvalid, MappingPlan, analyze_file, import_file, suggest_mapping, validate_mapping
from backend.importer.reader import read_table
from . import fixtures as fx


def sug(data, name="a.csv", kind=None):
    return suggest_mapping(read_table(data, name), kind)


def test_contract_headers_sales_all_high():
    s = sug(fx.sales_contract_csv(fx.sales_rows(50)))
    assert s.kind == "sales" and not s.missing_required and not s.needs_confirmation
    assert s.plan.columns == {f: f for f in fx.CONTRACT_SALES}
    assert s.mapping.to_dict()["mapping"] == {f: f for f in fx.CONTRACT_SALES} and s.mapping.date_format == "%Y-%m-%d"
    assert all(f.level == "high" for f in s.fields if f.column)


def test_russian_headers_sales_xlsx():
    s = sug(fx.sales_ru_xlsx(fx.sales_rows(50)), "a.xlsx")
    assert s.kind == "sales"
    assert s.mapping.mapping == dict(zip(fx.CONTRACT_SALES, fx.RU_SALES)) and s.mapping.date_format is None  # даты Excel


def test_money_ru_csv_and_direction_value_map():
    s = sug(fx.money_ru_csv(fx.money_rows(80)))
    assert s.kind == "money" and not s.missing_required
    assert s.mapping.mapping == {"date": "Дата", "amount": "Сумма", "direction": "Тип операции", "category": "Статья", "counterparty": "Контрагент"}
    assert s.mapping.direction_values == {"in": ["Приход"], "out": ["Расход"]}
    assert s.mapping.date_format == "%d.%m.%Y" and s.mapping.to_dict()["direction_values"] == {"in": ["Приход"], "out": ["Расход"]}
    assert s.unknown_direction_values == []


def test_unknown_direction_values_reported_for_confirmation():
    body = [["05.01.2024", "100", "Приход", "Выручка", ""], ["06.01.2024", "50", "Перевод между счетами", "Прочее", ""]]
    s = sug(fx.to_csv_bytes(fx.RU_MONEY, body, delimiter=";"))
    assert s.unknown_direction_values == ["Перевод между счетами"] and s.needs_confirmation


def test_header_with_typos_and_noise():
    data = fx.to_csv_bytes(["Дата продажи", "Наименование товара", "Колво", "Сумма, тг", "Покупатель"],
                           [["05.01.2024", "Латте", "2", "2400", "Иван"]] * 3, delimiter=";")
    s = sug(data, kind="sales")
    assert s.plan.columns["date"] == "Дата продажи" and s.plan.columns["product"] == "Наименование товара"
    assert s.plan.columns["quantity"] == "Колво" and s.plan.columns["amount"] == "Сумма, тг"
    assert s.plan.columns["customer"] == "Покупатель"
    typo = fx.to_csv_bytes(["Дата", "Товар", "Колличество", "Сумма"], [["05.01.2024", "Латте", "2", "2400"]] * 3, delimiter=";")
    assert sug(typo, kind="sales").plan.columns["quantity"] == "Колличество"


def test_date_found_by_content_when_header_unknown():
    data = fx.to_csv_bytes(["Когда", "Товар", "Сумма"], [["05.01.2024", "Латте", "2400"], ["06.01.2024", "Чай", "600"]] * 3, delimiter=";")
    s = sug(data, kind="sales")
    assert s.plan.columns["date"] == "Когда"
    assert next(f for f in s.fields if f.field == "date").level == "low" and s.needs_confirmation


def test_numeric_header_is_not_taken_for_text_field():
    data = fx.to_csv_bytes(["Дата", "Товар", "Сумма", "Клиент"], [["05.01.2024", "Латте", "2400", "12345"]] * 40, delimiter=";")
    s = sug(data, kind="sales")
    cust = next(f for f in s.fields if f.field == "customer")
    assert cust.column == "Клиент"  # числовой ID клиента допустим, но с пониженной уверенностью
    assert cust.confidence < 1


def test_missing_required_reported():
    s = sug("Что-то;Другое\nа;б\nв;г\n".encode(), kind="sales")
    assert set(s.missing_required) >= {"date", "product", "amount"} and s.needs_confirmation


def test_kind_detection_and_ambiguity():
    assert sug(fx.money_contract_csv(fx.money_rows(30))).kind == "money"
    assert sug(fx.sales_contract_csv(fx.sales_rows(30))).kind == "sales"
    unknown = sug("Колонка1;Колонка2\n1;2\n3;4\n".encode())
    assert unknown.kind is None and unknown.mapping is None


def test_signed_amount_without_direction_column():
    data = fx.to_csv_bytes(["Дата", "Сумма", "Статья"], [["05.01.2024", "-500", "Аренда"], ["06.01.2024", "900", "Выручка"]], delimiter=";")
    s = sug(data, kind="money")
    assert s.plan.direction_from_sign and "direction" not in s.missing_required and s.needs_confirmation
    assert s.mapping.direction_from_sign is True and "direction" not in s.mapping.mapping  # v1.2.3, R21
    res = import_file(data, "a.csv", kind="money", auto_confirm=True)
    assert [(r.direction, r.amount) for r in res.money] == [("out", 500.0), ("in", 900.0)]
    res2 = import_file(data, "a.csv", mapping=s.mapping.to_dict())  # то же через контрактный ColumnMapping
    assert [(r.direction, r.amount) for r in res2.money] == [("out", 500.0), ("in", 900.0)]
    d = res2.report.to_dict()["column_mapping"]
    assert d["direction_from_sign"] is True and set(d["mapping"]) <= {"date", "amount", "category", "counterparty"} and d["mapping"]["amount"] == "Сумма"
    assert res2.report.issue("direction_from_sign").count == 2 and res2.report.issue("direction_from_sign").column is None


def test_direction_missing_when_all_amounts_positive():
    data = fx.to_csv_bytes(["Дата", "Сумма"], [["05.01.2024", "500"], ["06.01.2024", "900"]], delimiter=";")
    assert "direction" in sug(data, kind="money").missing_required


def test_separate_in_out_columns():
    data = fx.to_csv_bytes(["Дата", "Приход", "Расход", "Статья"],
                           [["05.01.2024", "1000", "", "Выручка"], ["06.01.2024", "", "300,5", "Аренда"], ["07.01.2024", "", "", "Пусто"],
                            ["08.01.2024", "10", "20", "Оба"]], delimiter=";")
    res = import_file(data, "a.csv", kind="money", auto_confirm=True)
    assert [(r.direction, r.amount) for r in res.money] == [("in", 1000.0), ("out", 300.5)]
    codes = {i.code for i in res.report.issues}
    assert {"no_amount", "both_directions", "direction_from_columns"} <= codes
    assert res.report.rows_loaded + res.report.rows_dropped == res.report.rows_total == 4
    cm = res.report.to_dict()["column_mapping"]  # v1.2.3: два столбца «Приход/Расход» выражаются в ColumnMapping
    assert cm["mapping"]["amount_in"] == "Приход" and cm["mapping"]["amount_out"] == "Расход" and "amount" not in cm["mapping"]
    again = import_file(data, "a.csv", mapping=cm)
    assert [(r.direction, r.amount) for r in again.money] == [(r.direction, r.amount) for r in res.money]


def test_sales_without_quantity_and_with_price_only():
    data = fx.to_csv_bytes(["Дата", "Услуга", "Сумма"], [["05.01.2024", "Сайт", "100000"], ["06.01.2024", "Логотип", "50000"]], delimiter=";")
    res = import_file(data, "a.csv", kind="sales", auto_confirm=True)
    assert [r.quantity for r in res.sales] == [1.0, 1.0]
    assert any(i.code == "quantity_defaulted" for i in res.report.issues)
    data2 = fx.to_csv_bytes(["Дата", "Товар", "Количество", "Цена"], [["05.01.2024", "Латте", "3", "1 200,50"]], delimiter=";")
    res2 = import_file(data2, "a.csv", kind="sales", auto_confirm=True)
    assert res2.sales[0].amount == 3601.5 and any(i.code == "amount_computed" for i in res2.report.issues)


def test_validate_mapping_problems_in_russian():
    t = read_table(fx.sales_contract_csv(fx.sales_rows(5)), "a.csv")
    m = MappingPlan(kind="sales", columns={"date": "нет такого", "product": "product", "amount": "product"})
    problems = validate_mapping(m, t)
    assert any("нет такого" in p for p in problems) and any("сразу для двух полей" in p for p in problems)
    ok = MappingPlan(kind="sales", columns={"date": "DATE", "product": "product", "amount": "amount"})
    assert validate_mapping(ok, t) == [] and ok.columns["date"] == "date"  # регистр исправлен


def test_from_dict_is_strict_contract_format():
    cm = ColumnMapping.from_dict({"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма", "direction": "Тип", "category": "Статья"},
                                  "header_row": 3, "date_format": "%d.%m.%Y", "decimal_separator": ",",
                                  "direction_values": {"in": ["Приход"], "out": ["Расход"]}})
    plan = MappingPlan.from_contract(cm)
    assert plan.value_map["direction"] == {"Приход": "in", "Расход": "out"} and plan.date_order == "dmy" and plan.decimal == ","
    assert plan.to_contract().to_dict() == cm.to_dict()
    for bad in ({"date": "Дата"},                                              # нет kind и mapping
                {"kind": "sales", "mapping": {"date": "Дата"}},               # нет обязательных полей
                {"kind": "sales", "columns": {"date": "Дата"}},               # старый вид v1.0
                {"kind": "sales", "mapping": {"date": "a", "product": "b", "quantity": "c", "amount": "d"}, "confirmed": True},
                {"kind": "sales", "mapping": {"date": "a", "product": "b", "quantity": "c"}},             # нет ни amount, ни unit_price
                {"kind": "sales", "mapping": {"date": "a", "product": "b", "amount": "c", "unit_cost": "c"}},  # один столбец на два поля
                {"kind": "sales", "mapping": {"date": "a", "product": "b", "amount": "c"}, "direction_from_sign": True},
                {"kind": "money", "mapping": {"date": "a", "amount": "b"}},                                     # нет способа направления
                {"kind": "money", "mapping": {"date": "a", "amount": "b", "direction": "b"}},                   # приём v1.2.2 больше не используется
                {"kind": "money", "mapping": {"date": "a", "amount": "b", "direction": "c"}, "direction_from_sign": True},
                {"kind": "money", "mapping": {"date": "a", "amount": "b", "amount_in": "c", "amount_out": "d", "direction": "e"}},
                {"kind": "money", "mapping": {"date": "a", "amount_in": "c", "amount_out": "d"}, "direction_values": {"in": ["x"], "out": ["y"]}},
                {"kind": "money", "mapping": {"date": "a", "amount": "b"}, "direction_from_sign": "yes"},
                {"kind": "money", "mapping": {"date": "a", "amount": "b", "direction": "c", "category": "d"}, "date_format": "dmy"},
                {"kind": "money", "mapping": {"date": "a", "amount": "b", "direction": "c", "category": "d"}, "direction_values": {"in": []}}):
        with pytest.raises(MappingInvalid):
            ColumnMapping.from_dict(bad)


def test_analyze_file_ok_and_failed():
    a = analyze_file(fx.sales_ru_xlsx(fx.sales_rows(30)), "a.xlsx")
    assert a.columns == fx.RU_SALES and len(a.sample_rows) == 10 and a.rows_estimate == 30
    assert a.sheets == ["Продажи"] and a.sheet == "Продажи" and a.suggestion.kind == "sales"
    assert a.sample_rows[0][0] == fx.sales_rows(30)[0]["date"].isoformat()  # дата Excel -> строка ISO
    assert a.to_dict()["suggested_mapping"]["mapping"]["date"] == "Дата"
    with pytest.raises(ImporterError) as e:
        analyze_file(b"\x00\x01\x02" * 100, "a.csv")
    assert e.value.api_code == "file_unreadable"


def test_import_requires_confirmation():
    data = fx.sales_contract_csv(fx.sales_rows(10))
    res = import_file(data, "a.csv")
    assert res.status == "needs_mapping" and res.sales == [] and res.suggestion.kind == "sales"
    d = res.report.to_dict()
    assert d["upload_id"] is None and d["rows_loaded"] == 0 and d["finished_at"] is None and d["column_mapping"]
    m = res.suggestion.mapping
    assert import_file(data, "a.csv", mapping=m).status == "done"
    assert import_file(data, "a.csv", mapping=m.to_dict()).status == "done"  # словарь из интерфейса


def test_wrong_confirmed_mapping_raises_mapping_invalid():
    data = fx.sales_contract_csv(fx.sales_rows(10))
    with pytest.raises(MappingInvalid) as e:
        import_file(data, "a.csv", mapping={"kind": "sales", "mapping": {"date": "date", "product": "ХХХ", "quantity": "quantity", "amount": "amount"}})
    assert any("ХХХ" in p for p in e.value.problems) and e.value.code == "mapping_invalid"
