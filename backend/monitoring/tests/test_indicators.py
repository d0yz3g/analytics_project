import math
import os
from pathlib import Path

import pytest

import json

from backend.monitoring import Company, run_monitoring
from backend.monitoring.registry import KEYS, REGISTRY

from .helpers import check_indicator

KZT = Company(currency="KZT", opening_balance=1000.0, opening_balance_date="2024-01-01")


def ind(res, key, period):
    return next((r for r in res.indicators if r["key"] == key and r["period"] == period), None)


def small_data():
    sales = [
        {"date": "2024-01-05", "product": "Латте", "quantity": 2, "amount": 200, "customer": "К1", "channel": "Центр"},
        {"date": "2024-01-06", "product": "Чай", "quantity": 1, "amount": 100, "customer": "К2", "channel": "Мега"},
        {"date": "2024-01-07", "product": "Латте", "quantity": -1, "amount": -100, "customer": "К1", "channel": "Центр"},
        {"date": "2024-02-03", "product": "Латте", "quantity": 3, "amount": 300, "customer": "К1", "channel": "Центр"},
        {"date": "2024-02-04", "product": "Чай", "quantity": 1, "amount": 100, "customer": "К3", "channel": "Мега"},
        {"date": "2024-05-10", "product": "Чай", "quantity": 1, "amount": 50, "customer": "К3", "channel": "Мега"},
    ]
    money = [
        {"date": "2024-01-10", "amount": 200, "direction": "in", "category": "Выручка", "cost_class": "revenue"},
        {"date": "2024-01-11", "amount": 80, "direction": "out", "category": "Закупка", "counterparty": "П1", "cost_class": "cogs"},
        {"date": "2024-01-12", "amount": 20, "direction": "out", "category": "Закупка", "counterparty": "П2", "cost_class": "cogs"},
        {"date": "2024-01-25", "amount": 50, "direction": "out", "category": "Аренда", "cost_class": "opex"},
        {"date": "2024-02-10", "amount": 400, "direction": "in", "category": "Выручка", "cost_class": "revenue"},
        {"date": "2024-02-11", "amount": 100, "direction": "out", "category": "Закупка", "counterparty": "П1", "cost_class": "cogs"},
        {"date": "2024-02-25", "amount": 50, "direction": "out", "category": "Аренда", "cost_class": "opex"},
        {"date": "2024-02-26", "amount": 500, "direction": "out", "category": "Кредит", "cost_class": "financing"},
        {"date": "2024-05-31", "amount": 50, "direction": "in", "category": "Выручка", "cost_class": "revenue"},
    ]
    return sales, money


def test_finance_core_exact():
    s, m = small_data()
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert ind(res, "revenue", "2024-01")["value"] == 200.0          # возврат вычтен
    assert ind(res, "sales_count", "2024-01")["value"] == 3.0         # order_id нет: строки, включая возврат
    assert res.data_quality["sales_count_source"] == "rows"
    assert math.isclose(ind(res, "avg_check", "2024-01")["value"], 66.6667)
    assert ind(res, "cogs", "2024-01")["value"] == 100.0
    assert ind(res, "opex", "2024-01")["value"] == 50.0
    assert ind(res, "profit", "2024-01")["value"] == 50.0
    assert ind(res, "gross_margin_pct", "2024-01")["value"] == 50.0
    assert ind(res, "cost_to_revenue_pct", "2024-01")["value"] == 75.0
    # financing входит в движение денег, но не в прибыль
    assert ind(res, "profit", "2024-02")["value"] == 400 - 100 - 50
    assert ind(res, "net_cash_flow", "2024-02")["value"] == 400 - 650
    assert ind(res, "cash_balance", "2024-01")["value"] == 1000 + 200 - 150
    assert ind(res, "cash_balance", "2024-02")["value"] == 1050 - 250
    # месяцы без строк внутри диапазона дают нули, а не пропуск
    assert ind(res, "revenue", "2024-03")["value"] == 0.0
    assert ind(res, "cash_balance", "2024-03")["value"] == 800.0


def test_changes_prev_and_yoy():
    s, m = small_data()
    s.append({"date": "2025-01-15", "product": "Чай", "quantity": 1, "amount": 300})
    res = run_monitoring(s, m, KZT, with_forecast=False)
    feb = ind(res, "revenue", "2024-02")
    assert feb["prev_value"] == 200.0 and feb["change_abs"] == 200.0 and feb["change_pct"] == 100.0
    jan25 = ind(res, "revenue", "2025-01")
    assert jan25["yoy_value"] == 200.0 and jan25["yoy_change_pct"] == 50.0
    mar = ind(res, "revenue", "2024-03")
    assert mar["prev_value"] == 400.0 and mar["change_pct"] == -100.0
    apr = ind(res, "revenue", "2024-04")
    assert apr["prev_value"] == 0.0 and apr["change_pct"] is None   # деление на ноль не выдаём


def test_shares_and_customers():
    s, m = small_data()
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert ind(res, "top_product_share_pct", "2024-02")["value"] == 75.0
    assert ind(res, "top_channel_share_pct", "2024-02")["value"] == 75.0
    assert ind(res, "top_supplier_share_pct", "2024-01")["value"] == 80.0
    assert ind(res, "active_customers", "2024-01")["value"] == 2.0
    assert ind(res, "new_customers", "2024-01") is None              # нет истории
    assert ind(res, "new_customers", "2024-02")["value"] == 1.0      # К3
    assert ind(res, "repeat_customer_share_pct", "2024-02")["value"] == 50.0
    # К1 последний раз купил в 2024-02 -> ушёл в 2024-05; К2 (2024-01) -> ушёл в 2024-04
    assert ind(res, "churned_customers", "2024-04")["value"] == 1.0
    assert ind(res, "churned_customers", "2024-05")["value"] == 1.0
    assert ind(res, "churned_customers", "2024-03") is None


def test_no_opening_balance_and_no_customers():
    s, m = small_data()
    for r in s:
        r.pop("customer")
    res = run_monitoring(s, m, {"currency": "KZT"}, with_forecast=False)
    keys = {r["key"] for r in res.indicators}
    assert "cash_balance" not in keys and "months_of_cash" not in keys
    assert "active_customers" not in keys
    assert any("Начальный остаток" in n for n in res.data_quality["notes"])


def test_all_records_follow_contract():
    s, m = small_data()
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.indicators
    for r in res.indicators:
        check_indicator(r)


def test_default_cost_class_and_category_map():
    s, m = small_data()
    for r in m:
        r.pop("cost_class")
    cmap = {("out", "Закупка"): "cogs", ("out", "Кредит"): "financing"}
    res = run_monitoring(s, m, KZT, category_map=cmap, with_forecast=False)
    assert ind(res, "cogs", "2024-01")["value"] == 100.0
    assert ind(res, "opex", "2024-01")["value"] == 50.0               # Аренда -> opex по умолчанию
    assert res.data_quality["money_rows_default_class"] == 5   # 3 прихода «Выручка» + 2 «Аренда»


def test_invalid_rows_dropped_and_counted():
    s, m = small_data()
    s.append({"date": "31.01.2024", "product": "X", "quantity": 1, "amount": 10})
    m.append({"date": "2024-01-02", "amount": -5, "direction": "out", "category": "X", "cost_class": "opex"})
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["sales_rows_used"] == res.data_quality["sales_rows_in"] - 1
    assert res.data_quality["money_rows_used"] == res.data_quality["money_rows_in"] - 1


def test_partial_last_month_excluded_from_analysis():
    s, m = small_data()
    s.append({"date": "2024-06-03", "product": "Чай", "quantity": 1, "amount": 10})
    m = [r for r in m if r["date"] != "2024-05-31"]
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.periods[-1] == "2024-06" and res.complete_periods[-1] == "2024-05"
    assert ind(res, "revenue", "2024-06")["value"] == 10.0


def test_fixed_cost_share_detects_fixed_rent():
    from .helpers import monthly_series, rows_from_monthly
    periods, rev = monthly_series(n=14, season=0.3, noise=0.05)
    s, m = rows_from_monthly(periods, rev, costs=rev * 0.4, rent=[500.0] * 14)
    res = run_monitoring(s, m, KZT, with_forecast=False)
    v = ind(res, "fixed_cost_share_pct", periods[-1])["value"]
    expected = 500 / (500 + 1.0 + rev[-1] * 0.4) * 100  # «Банк» в последнем месяце разовый, не постоянный
    assert abs(v - expected) < 1.0


# ---------- формулы решения автора (cogs, tax, profit) ----------

def _uc_data(n_sales=20, n_with_uc=20):
    """Один месяц: 20 продаж по 100 (qty 2), unit_cost 30 у n_with_uc строк; платежи:
    закупка 500 у двух поставщиков, аренда 300, налог 100, capex 1000, дивиденды 200."""
    sales = [{"date": "2024-01-10", "product": "A", "quantity": 2, "amount": 100.0,
              "unit_cost": 30.0 if i < n_with_uc else None} for i in range(n_sales)]
    money = [
        {"date": "2024-01-05", "amount": 2000.0, "direction": "in", "category": "Выручка", "cost_class": "revenue"},
        {"date": "2024-01-06", "amount": 400.0, "direction": "out", "category": "Закупка", "counterparty": "П1", "cost_class": "cogs"},
        {"date": "2024-01-07", "amount": 100.0, "direction": "out", "category": "Закупка", "counterparty": "П2", "cost_class": "cogs"},
        {"date": "2024-01-08", "amount": 300.0, "direction": "out", "category": "Аренда", "cost_class": "opex"},
        {"date": "2024-01-09", "amount": 100.0, "direction": "out", "category": "Налоги", "cost_class": "tax"},
        {"date": "2024-01-10", "amount": 1000.0, "direction": "out", "category": "Оборудование", "cost_class": "capex"},
        {"date": "2024-01-31", "amount": 200.0, "direction": "out", "category": "Дивиденды", "cost_class": "financing"},
    ]
    return sales, money


def test_cogs_from_unit_cost_with_full_coverage():
    s, m = _uc_data()
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["cogs_source"] == "unit_cost"
    assert ind(res, "cogs", "2024-01")["value"] == 20 * 2 * 30.0           # 1200, а не платежи 500
    assert ind(res, "gross_profit", "2024-01")["value"] == 2000 - 1200
    assert ind(res, "gross_margin_pct", "2024-01")["value"] == 40.0
    assert ind(res, "cogs_share_pct", "2024-01")["value"] == 60.0
    # profit = revenue − cogs − opex − tax; capex и financing не входят
    assert ind(res, "profit", "2024-01")["value"] == 2000 - 1200 - 300 - 100
    assert ind(res, "profit_margin_pct", "2024-01")["value"] == 20.0
    assert ind(res, "cost_to_revenue_pct", "2024-01")["value"] == 80.0     # (1200 + 300 + 100) / 2000
    assert ind(res, "tax", "2024-01")["value"] == 100.0                  # tax — 29-й ключ реестра
    assert any("unit_cost" in n for n in res.data_quality["notes"])


def test_cogs_source_threshold_95_percent():
    s, m = _uc_data(n_sales=20, n_with_uc=19)                              # ровно 95 %: unit_cost
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["cogs_source"] == "unit_cost"
    assert ind(res, "cogs", "2024-01")["value"] == 19 * 2 * 30.0           # строка без unit_cost не входит
    s, m = _uc_data(n_sales=20, n_with_uc=18)                              # 90 %: платежи
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["cogs_source"] == "money"
    assert ind(res, "cogs", "2024-01")["value"] == 500.0
    assert ind(res, "profit", "2024-01")["value"] == 2000 - 500 - 300 - 100
    assert any("платежи" in n for n in res.data_quality["notes"])


def test_cogs_source_is_chosen_once_per_company():
    """Месяц без unit_cost не переключает источник, если в целом покрытие >= 95 %."""
    s, m = _uc_data(n_sales=40, n_with_uc=40)
    s.append({"date": "2024-02-10", "product": "A", "quantity": 1, "amount": 100.0})
    m.append({"date": "2024-02-28", "amount": 70.0, "direction": "out", "category": "Закупка",
              "counterparty": "П1", "cost_class": "cogs"})
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["cogs_source"] == "unit_cost"
    assert ind(res, "cogs", "2024-02")["value"] == 0.0                     # не 70 из платежей


def test_supplier_share_is_from_payments_not_cogs_of_sales():
    s, m = _uc_data()
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert ind(res, "top_supplier_share_pct", "2024-01")["value"] == 80.0  # 400 / 500 платежей cogs


def test_months_of_cash_uses_cash_out_without_capex_financing_and_zero_when_negative():
    s, m = _uc_data()
    co = Company(currency="KZT", opening_balance=0.0, opening_balance_date="2024-01-01")
    res = run_monitoring(s, m, co, with_forecast=False)
    bal = ind(res, "cash_balance", "2024-01")["value"]
    assert bal == 2000 - 2100 and ind(res, "months_of_cash", "2024-01")["value"] == 0.0
    co = Company(currency="KZT", opening_balance=900.0, opening_balance_date="2024-01-01")
    res = run_monitoring(s, m, co, with_forecast=False)
    assert math.isclose(ind(res, "months_of_cash", "2024-01")["value"], 800 / 900, abs_tol=1e-4)  # 800 / (500+300+100)


def test_shared_rules_used_by_diagnosis():
    """Ч8 не держит своих порогов: choose_cogs_source — та же функция Ч7, а выбор счёта продаж
    даёт тот же результат, что prepare.choose_sales_count_source, на одних и тех же данных (R18)."""
    try:
        from backend.diagnosis import data
    except ImportError as e:
        pytest.skip(f"backend.diagnosis.data не импортируется: {e}")
    from backend.monitoring import prepare
    assert data.choose_cogs_source is prepare.choose_cogs_source
    for with_id, expected in ((20, "order_id"), (19, "order_id"), (18, "rows"), (0, "rows")):
        s, _ = _orders_data(with_id=with_id)
        sales = prepare.prepare_sales(s, prepare.DataQuality())
        assert prepare.choose_sales_count_source(sales) == expected
        assert data.choose_sales_count_source(sales) == expected


# ---------- R18: число продаж ----------

def _orders_data(with_id: int, n: int = 20):
    """n строк в 2024-01; первые with_id строк — по 2 строки на чек (чеки A0, A0, A1, A1, …)."""
    sales = [{"date": "2024-01-10", "product": f"P{i}", "quantity": 1, "amount": 50.0,
              "order_id": f"A{i // 2}" if i < with_id else None} for i in range(n)]
    money = [{"date": "2024-01-31", "amount": 1.0, "direction": "out", "category": "Банк", "cost_class": "opex"}]
    return sales, money


def test_sales_count_by_order_id_when_95_percent_filled():
    s, m = _orders_data(with_id=19)                     # 95 %: 10 чеков + 1 строка без order_id
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["sales_count_source"] == "order_id"
    assert res.data_quality["order_id_coverage"] == 0.95
    assert ind(res, "sales_count", "2024-01")["value"] == 11.0
    assert math.isclose(ind(res, "avg_check", "2024-01")["value"], 1000 / 11, abs_tol=1e-4)


def test_sales_count_by_rows_below_95_percent():
    s, m = _orders_data(with_id=18)                     # 90 %: считаем строки
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert res.data_quality["sales_count_source"] == "rows"
    assert ind(res, "sales_count", "2024-01")["value"] == 20.0
    assert ind(res, "avg_check", "2024-01")["value"] == 50.0


def test_order_id_distinct_per_month_and_public_functions():
    from backend.monitoring import (DataQuality, choose_sales_count_source, prepare_sales,
                                    sales_count_by_period)
    rows = [{"date": "2024-01-10", "product": "A", "quantity": 1, "amount": 10, "order_id": "X1"},
            {"date": "2024-01-11", "product": "B", "quantity": 1, "amount": 10, "order_id": " X1 "},
            {"date": "2024-02-02", "product": "A", "quantity": -1, "amount": -10, "order_id": "X1"}]
    sales = prepare_sales(rows, DataQuality())
    assert choose_sales_count_source(sales) == "order_id"
    cnt = sales_count_by_period(sales, ["2024-01", "2024-02", "2024-03"])
    assert cnt.tolist() == [1.0, 1.0, 0.0]               # чек считается в каждом месяце, где он встречается
    assert sales_count_by_period(sales, ["2024-01"], "rows").tolist() == [2.0]


def test_period_complete_flag():
    s, m = small_data()
    s.append({"date": "2024-06-03", "product": "Чай", "quantity": 1, "amount": 10})
    m = [r for r in m if r["date"] != "2024-05-31"]
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert ind(res, "revenue", "2024-06")["period_complete"] is False
    assert ind(res, "revenue", "2024-06")["prev_value"] is not None      # сравнения выдаются (R1)
    assert all(r["period_complete"] for r in res.indicators if r["period"] < "2024-06")


def _schema_sql() -> Path | None:
    env = os.environ.get("MONITORING_SCHEMA_SQL")
    root = Path(__file__).resolve().parents[3]
    for p in ([Path(env)] if env else []) + [root / "schema.sql", root / "contracts" / "schema.sql", root / "docs" / "schema.sql"]:
        if p.exists():
            return p
    return None


def _contracts() -> Path:
    root = Path(__file__).resolve().parents[3]
    return Path(os.environ.get("MONITORING_CONTRACTS", root / "contracts"))


def test_registry_has_29_keys_in_contract_enum():
    assert len(REGISTRY) == 29 and len(set(KEYS)) == 29 and "tax" in KEYS
    p = _contracts() / "common.schema.json"
    if p.exists():
        enum = json.loads(p.read_text(encoding="utf-8"))["$defs"]["indicator_key"]["enum"]
        assert list(enum) == list(KEYS)


def test_registry_matches_json():
    """Реестр модуля — это содержимое файла контракта (все шесть полей, тот же порядок)."""
    p = _contracts() / "registries" / "indicator_registry.json"
    if not p.exists():
        pytest.skip("нет registries/indicator_registry.json (MONITORING_CONTRACTS)")
    items = json.loads(p.read_text(encoding="utf-8"))["items"]
    fields = ("key", "module", "name_ru", "unit", "better", "formula_ru")
    assert [tuple(i[f] for f in fields) for i in items] == [tuple(d) for d in REGISTRY]


def test_no_own_copy_of_registry_texts():
    """Своей копии formula_ru, name_ru и better в коде модуля нет: ни один текст формулы или названия
    из файла реестра не встречается в исходниках backend/monitoring (кроме тестов), а registry.py
    не содержит литералов better и не создаёт IndicatorDef вручную."""
    from backend.monitoring import registry
    src_dir = Path(registry.__file__).resolve().parent
    sources = {f.name: f.read_text(encoding="utf-8") for f in src_dir.glob("*.py")}
    for d in REGISTRY:
        hits = [n for n, t in sources.items() if d.formula_ru in t]          # формула — любое вхождение
        hits += [n for n, t in sources.items()                              # название — как литерал целиком
                 if f'"{d.name_ru}"' in t or f"'{d.name_ru}'" in t]
        assert not hits, (d.key, hits)
    reg = sources["registry.py"]
    assert "IndicatorDef(" not in reg.replace("class IndicatorDef(", "").replace("IndicatorDef(**", "")
    assert "'up'" not in reg and '"up"' not in reg and "'down'" not in reg and '"down"' not in reg


def test_registry_is_read_from_file(tmp_path):
    """Изменение файла реестра сразу видно модулю: формулы берутся из контракта, а не из кода."""
    from backend.monitoring.registry import load_registry, registry_version
    src = _contracts() / "registries" / "indicator_registry.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    data["items"][0]["formula_ru"] = "ПРОВЕРКА ЧТЕНИЯ ФАЙЛА"
    data["items"][0]["better"] = None
    p = tmp_path / "indicator_registry.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    loaded = load_registry(str(p))
    assert loaded[0].formula_ru == "ПРОВЕРКА ЧТЕНИЯ ФАЙЛА" and loaded[0].better is None
    assert [d.key for d in loaded] == list(KEYS)
    assert registry_version(str(src)) == data.get("version")


def test_registry_missing_file_has_clear_error(tmp_path):
    from backend.monitoring.registry import load_registry
    with pytest.raises(FileNotFoundError, match="MONITORING_CONTRACTS"):
        load_registry(str(tmp_path / "нет.json"))


def test_own_key_lists_are_in_registry():
    from backend.monitoring.registry import ANOMALY_KEYS, FORECAST_KEYS, SIGNED_KEYS
    assert set(ANOMALY_KEYS) | set(FORECAST_KEYS) | SIGNED_KEYS <= set(KEYS)
    assert "tax" not in ANOMALY_KEYS and "tax" not in FORECAST_KEYS     # решение автора


def _sql_str(tok: str) -> str | None:
    tok = tok.strip()
    if tok.upper() == "NULL":
        return None
    assert tok[0] == tok[-1] == "'", tok
    return tok[1:-1].replace("''", "'")


def _sql_rows(text: str) -> list[tuple]:
    """Строки VALUES оператора INSERT INTO indicator_registry с учётом кавычек ('' внутри строки)."""
    text = text[text.index("INSERT INTO indicator_registry"):]
    head, body = text.split("VALUES", 1)
    rows, cur, depth, in_q, i = [], [], 0, False, 0
    tok = ""
    while i < len(body):
        c = body[i]
        if in_q:
            if c == "'" and body[i + 1:i + 2] == "'":
                tok += "''"; i += 2; continue
            tok += c
            if c == "'":
                in_q = False
        elif c == "'":
            in_q = True; tok += c
        elif c == "(":
            depth += 1; tok = ""; cur = []
        elif c == "," and depth == 1:
            cur.append(tok); tok = ""
        elif c == ")":
            cur.append(tok); rows.append(tuple(_sql_str(t) for t in cur)); depth -= 1; tok = ""
        elif c == ";" and depth == 0:
            break
        elif depth == 1:
            tok += c
        i += 1
    cols = [c.strip() for c in head[head.index("(") + 1:head.index(")")].split(",")]
    return cols, rows


def test_registry_matches_schema_sql():
    path = _schema_sql()
    if path is None:
        pytest.skip("schema.sql не найден (MONITORING_SCHEMA_SQL)")
    cols, rows = _sql_rows(path.read_text(encoding="utf-8"))
    assert cols == ["key", "module", "name_ru", "unit", "better", "formula_ru"]
    assert rows == [tuple(d) for d in REGISTRY]


# ---------- краевые случаи формул реестра v1.2.3 ----------

def _sale(date, amount, product="A", customer=None, channel=None, qty=1):
    return {"date": date, "product": product, "quantity": qty if amount >= 0 else -abs(qty),
            "amount": amount, "customer": customer, "channel": channel}


def _out(date, amount, cost_class="opex", category="Расход", counterparty=None):
    r = {"date": date, "amount": amount, "direction": "out", "category": category, "cost_class": cost_class}
    if counterparty is not None:
        r["counterparty"] = counterparty
    return r


def _in(date, amount):
    return {"date": date, "amount": amount, "direction": "in", "category": "Выручка", "cost_class": "revenue"}


def test_months_of_cash_first_two_months_use_available_months():
    """Среднее cash_out без capex и financing — за 3 месяца, в первые 2 месяца — по имеющимся."""
    sales = [_sale(f"2024-0{m}-05", 100) for m in (1, 2, 3, 4)]
    money = [_out("2024-01-10", 100), _out("2024-02-10", 300, "cogs"), _out("2024-03-10", 200, "tax"),
             _out("2024-04-10", 400), _out("2024-02-15", 5000, "capex"), _out("2024-03-15", 700, "financing"),
             _in("2024-01-20", 10_000)]
    co = Company(currency="KZT", opening_balance=0.0, opening_balance_date="2024-01-01")
    res = run_monitoring(sales, money, co, with_forecast=False)
    bal = {p: ind(res, "cash_balance", p)["value"] for p in ("2024-01", "2024-02", "2024-03", "2024-04")}
    assert bal == {"2024-01": 9900.0, "2024-02": 4600.0, "2024-03": 3700.0, "2024-04": 3300.0}
    exp = {"2024-01": 9900 / 100,                       # один месяц
           "2024-02": 4600 / ((100 + 300) / 2),         # два месяца; capex не входит
           "2024-03": 3700 / ((100 + 300 + 200) / 3),   # три месяца; financing не входит
           "2024-04": 3300 / ((300 + 200 + 400) / 3)}   # скользящее окно
    for p, v in exp.items():
        assert math.isclose(ind(res, "months_of_cash", p)["value"], round(v, 4), abs_tol=1e-4), p


def test_months_of_cash_zero_when_negative_and_absent_when_no_operating_out():
    sales = [_sale("2024-01-05", 100), _sale("2024-02-05", 100)]
    co = Company(currency="KZT", opening_balance=100.0, opening_balance_date="2024-01-01")
    # январь: только capex — операционных расходов нет, среднее 0 → не рассчитывается
    # февраль: остаток уходит в минус → 0
    money = [_out("2024-01-10", 50, "capex"), _out("2024-02-10", 500)]
    res = run_monitoring(sales, money, co, with_forecast=False)
    assert ind(res, "months_of_cash", "2024-01") is None
    assert ind(res, "cash_balance", "2024-02")["value"] == -450.0
    assert ind(res, "months_of_cash", "2024-02")["value"] == 0.0


SHARE_KEYS = ("top_product_share_pct", "top_channel_share_pct", "top_customer_share_pct", "top3_customer_share_pct")


def test_shares_not_computed_when_revenue_not_positive():
    sales = [_sale("2024-01-05", 300, "A", "К1", "Опт"), _sale("2024-01-06", 100, "B", "К2", "Сайт"),
             _sale("2024-02-05", 100, "A", "К1", "Опт"), _sale("2024-02-06", -100, "B", "К2", "Сайт"),  # revenue = 0
             _sale("2024-03-05", 50, "A", "К1", "Опт"), _sale("2024-03-06", -80, "B", "К2", "Сайт")]   # revenue < 0
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "revenue", "2024-02")["value"] == 0.0 and ind(res, "revenue", "2024-03")["value"] == -30.0
    for k in SHARE_KEYS:
        assert ind(res, k, "2024-02") is None and ind(res, k, "2024-03") is None, k
    assert ind(res, "top_product_share_pct", "2024-01")["value"] == 75.0
    assert ind(res, "top3_customer_share_pct", "2024-01")["value"] == 100.0
    assert ind(res, "cogs_share_pct", "2024-02") is None


def test_top_member_negative_net_is_clipped_to_zero():
    """Выручка участника берётся не меньше 0: возвраты одного товара не уменьшают долю другого."""
    sales = [_sale("2024-01-05", 200, "A", "К1"), _sale("2024-01-06", -50, "B", "К2"),
             _sale("2024-01-07", 50, "C", "К3")]                                           # revenue = 200
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "top_product_share_pct", "2024-01")["value"] == 100.0                 # 200 / 200
    assert ind(res, "top3_customer_share_pct", "2024-01")["value"] == 125.0               # (200 + 50 + 0) / 200


def test_revenue_volatility_not_computed_when_mean_not_positive():
    sales = [_sale(f"2024-{m:02d}-05", 100) for m in range(1, 7)] + \
            [_sale(f"2024-{m:02d}-06", -100) for m in range(1, 7)] + [_sale("2024-06-07", -10)]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "revenue", "2024-05")["value"] == 0.0
    assert all(ind(res, "revenue_volatility_pct", f"2024-{m:02d}") is None for m in range(1, 7))


def test_revenue_volatility_window_needs_six_months():
    sales = [_sale(f"2024-{m:02d}-05", 100 + 10 * m) for m in range(1, 8)]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "revenue_volatility_pct", "2024-05") is None
    vals = [110.0, 120.0, 130.0, 140.0, 150.0, 160.0]
    m = sum(vals) / 6
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / 5)
    assert math.isclose(ind(res, "revenue_volatility_pct", "2024-06")["value"], round(sd / m * 100, 4), abs_tol=1e-4)


CUSTOMER_KEYS = ("active_customers", "new_customers", "churned_customers", "repeat_customer_share_pct",
                 "top_customer_share_pct", "top3_customer_share_pct")


def test_customer_metrics_absent_when_customer_empty_in_whole_company():
    sales = [_sale(f"2024-{m:02d}-05", 100, channel="Опт") for m in range(1, 7)]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    issued = {r["key"] for r in res.indicators}
    assert issued.isdisjoint(CUSTOMER_KEYS)
    assert {"revenue", "sales_count", "top_product_share_pct", "top_channel_share_pct"} <= issued
    assert any("customer" in n for n in res.data_quality["notes"])


def test_customer_metrics_present_when_customer_filled_only_partly():
    """Правило «не рассчитывается» — про всю компанию: месяц без клиентов даёт active_customers = 0."""
    sales = [_sale("2024-01-05", 100, customer="К1"), _sale("2024-02-05", 100), _sale("2024-03-05", 100, customer="К1")]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "active_customers", "2024-02")["value"] == 0.0
    assert ind(res, "active_customers", "2024-03")["value"] == 1.0
    assert ind(res, "repeat_customer_share_pct", "2024-03")["value"] == 100.0
    assert ind(res, "new_customers", "2024-01") is None                    # первый месяц данных


def test_top_channel_absent_in_month_without_channels():
    sales = [_sale("2024-01-05", 300, channel="Опт"), _sale("2024-01-06", 100),
             _sale("2024-02-05", 100), _sale("2024-02-06", 100)]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "top_channel_share_pct", "2024-01")["value"] == 75.0  # строки без channel — в знаменателе
    assert ind(res, "top_channel_share_pct", "2024-02") is None


def test_top_supplier_share_payments_without_counterparty():
    sales = [_sale(f"2024-0{m}-05", 1000) for m in (1, 2, 3)]
    money = [
        # январь: 60 П1 + 30 П2 + 10 без контрагента → 60 / 100
        _out("2024-01-10", 60, "cogs", counterparty="П1"), _out("2024-01-11", 30, "cogs", counterparty="П2"),
        _out("2024-01-12", 10, "cogs"),
        # февраль: только платежи без контрагента → не рассчитывается
        _out("2024-02-10", 50, "cogs"), _out("2024-02-11", 50, "cogs"),
        # март: контрагент есть только у opex — в выбор не входит; cogs без контрагента → не рассчитывается
        _out("2024-03-10", 80, "opex", counterparty="Арендодатель"), _out("2024-03-11", 40, "cogs"),
    ]
    res = run_monitoring(sales, money, KZT, with_forecast=False)
    assert ind(res, "top_supplier_share_pct", "2024-01")["value"] == 60.0
    assert ind(res, "top_supplier_share_pct", "2024-02") is None
    assert ind(res, "top_supplier_share_pct", "2024-03") is None


# ---------- уточнения формул v1.2.4 ----------

def _fixed_cost_data(skip_month: int | None):
    """8 месяцев: аренда 100 (постоянная), закупка = 30 % выручки; в skip_month нет платежей cogs и opex."""
    sales, money = [], []
    for m in range(1, 9):
        rev = 1000 + 150 * (m % 3)
        sales.append(_sale(f"2024-{m:02d}-05", rev))
        if m == skip_month:
            money.append(_out(f"2024-{m:02d}-20", 70, "tax"))            # другие классы не в счёт
            money.append(_out(f"2024-{m:02d}-21", 500, "capex"))
            continue
        money.append(_out(f"2024-{m:02d}-10", 100, "opex", "Аренда"))
        money.append(_out(f"2024-{m:02d}-11", rev * 0.3, "cogs", "Закупка"))
    return sales, money


def test_fixed_cost_share_not_computed_without_cogs_and_opex():
    s, m = _fixed_cost_data(skip_month=7)
    res = run_monitoring(s, m, KZT, with_forecast=False)
    assert ind(res, "fixed_cost_share_pct", "2024-06") is not None       # шестой месяц окна
    assert ind(res, "fixed_cost_share_pct", "2024-07") is None           # нет cogs и opex
    v8 = ind(res, "fixed_cost_share_pct", "2024-08")                     # месяц без платежей = 0 в статье
    assert v8 is not None and 0 <= v8["value"] <= 100


def test_top_customer_choice_ignores_rows_without_customer():
    """Строки без customer в выбор не входят, их выручка остаётся в revenue (знаменателе)."""
    sales = [_sale("2024-01-05", 500),                                   # без клиента: крупнейшая «строка»
             _sale("2024-01-06", 300, customer="К1"), _sale("2024-01-07", 100, customer="К2"),
             _sale("2024-01-08", 60, customer="К3"), _sale("2024-01-09", 40, customer="К4")]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "revenue", "2024-01")["value"] == 1000.0
    assert ind(res, "top_customer_share_pct", "2024-01")["value"] == 30.0     # 300 / 1000, не 500
    assert ind(res, "top3_customer_share_pct", "2024-01")["value"] == 46.0    # (300 + 100 + 60) / 1000


def test_repeat_share_not_computed_with_zero_active_customers():
    sales = [_sale("2024-01-05", 100, customer="К1"),
             _sale("2024-02-05", 100),                                   # клиентов в месяце нет
             _sale("2024-03-05", 100, customer="К1"), _sale("2024-03-06", 50, customer="К2")]
    res = run_monitoring(sales, [_out("2024-01-10", 10)], KZT, with_forecast=False)
    assert ind(res, "active_customers", "2024-02")["value"] == 0.0
    assert ind(res, "repeat_customer_share_pct", "2024-02") is None
    assert ind(res, "repeat_customer_share_pct", "2024-03")["value"] == 50.0
