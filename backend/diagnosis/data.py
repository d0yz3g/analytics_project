"""Подготовка входа диагностики и месячные агрегаты.

Вход: очищенные SaleRow и MoneyRow (контракты v1.2, MoneyRow с cost_class) и Company.
Защитная проверка строк переиспользует backend.monitoring.prepare (чужой модуль не меняется).

Месячные агрегаты считаются по формулам реестра (contracts/registries/indicator_registry.json,
formula_ru), общим с мониторингом (R18):
  cogs — источник выбирает backend.monitoring.prepare.choose_cogs_source (unit_cost у ≥ 95 %
         строк → Σ quantity·unit_cost, иначе MoneyRow out с cost_class = cogs);
  sales_count — choose_sales_count_source и sales_count_by_period Ч7 (R18): по order_id, если он
         заполнен у ≥ 95 % строк продаж компании, иначе число строк;
  active_customers — NaN во всех месяцах, если customer пуст во всех строках компании (как Ч7, эталон Ч4);
  profit = revenue − cogs − opex − tax; cash_balance = opening_balance + нарастающий итог;
  months_of_cash = max(остаток, 0) / среднее за 3 месяца выплат классов cogs, opex, tax.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

import numpy as np
import pandas as pd

from backend.monitoring.prepare import (Company, DataQuality, choose_cogs_source, choose_sales_count_source,
                                        complete_periods, period_range, prepare_money, prepare_sales,
                                        sales_count_by_period, shift_period)


def count_sales(df: pd.DataFrame, source: str) -> float:
    """Число продаж в наборе строк одного месяца по R18 — тот же счёт, что sales_count_by_period Ч7
    (различные непустые order_id + строки без order_id; при source = "rows" — число строк)."""
    if len(df) == 0:
        return 0.0
    tmp = df.assign(period="_")
    if "order_id" not in tmp:
        tmp = tmp.assign(order_id=None)
    return float(sales_count_by_period(tmp, ["_"], source).iloc[0])


@dataclass
class DiagnosisData:
    sales: pd.DataFrame
    money: pd.DataFrame
    company: Company
    monthly: pd.DataFrame
    periods: list[str]
    complete: list[str]
    cogs_source: str                 # "unit_cost" | "money" (R18, choose_cogs_source Ч7)
    sales_count_source: str          # "order_id" | "rows" (R18)
    rows_used: int
    rows_dropped: int
    notes: list[str] = field(default_factory=list)

    def has(self, period: str) -> bool:
        return period in self.monthly.index


def _monthly(sales: pd.DataFrame, money: pd.DataFrame, company: Company, periods: list[str],
             cogs_source: str, sales_count_source: str = "rows") -> pd.DataFrame:
    t = pd.DataFrame(index=pd.Index(periods, name="period"))
    g = sales.groupby("period")
    t["revenue"] = g["amount"].sum().reindex(periods, fill_value=0.0)
    t["units_sold"] = g["quantity"].sum().reindex(periods, fill_value=0.0)
    t["sales_count"] = sales_count_by_period(sales, periods, sales_count_source)
    t["avg_check"] = t["revenue"] / t["sales_count"].where(t["sales_count"] > 0)
    cust = sales[sales["customer"].notna() & (sales["amount"] > 0)]
    # как у Ч7 и в эталоне Ч4: если customer пуст во всех строках компании, показатель не рассчитывается
    t["active_customers"] = (cust.groupby("period")["customer"].nunique().reindex(periods, fill_value=0).astype(float)
                             if len(cust) else pd.Series(np.nan, index=periods, dtype=float))
    t["cogs_sales"] = (sales["quantity"] * sales["unit_cost"]).groupby(sales["period"]).sum().reindex(periods, fill_value=0.0)

    def flow(direction, classes=None):
        m = money[money["direction"] == direction]
        if classes is not None:
            m = m[m["cost_class"].isin(classes)]
        return m.groupby("period")["amount"].sum().reindex(periods, fill_value=0.0)

    t["cash_in"] = flow("in")
    t["cash_out"] = flow("out")
    t["net_cash_flow"] = t["cash_in"] - t["cash_out"]
    t["cogs_money"] = flow("out", ["cogs"])
    t["opex"] = flow("out", ["opex"])
    t["tax"] = flow("out", ["tax"])
    t["capex"] = flow("out", ["capex"])
    t["financing_out"] = flow("out", ["financing"])
    t["cogs"] = t["cogs_sales"] if cogs_source == "unit_cost" else t["cogs_money"]
    t["gross_profit"] = t["revenue"] - t["cogs"]
    t["gross_margin_pct"] = t["gross_profit"] / t["revenue"].where(t["revenue"] > 0) * 100
    t["profit"] = t["revenue"] - t["cogs"] - t["opex"] - t["tax"]
    t["oper_out"] = t["cash_out"] - t["capex"] - t["financing_out"]
    if company.opening_balance is not None:
        d0 = pd.Timestamp(company.opening_balance_date) if company.opening_balance_date else None
        m = money if d0 is None else money[money["date"] >= d0]
        sign = np.where(m["direction"] == "in", 1.0, -1.0)
        net = pd.Series(m["amount"].to_numpy() * sign).groupby(m["period"].to_numpy()).sum()
        t["cash_balance"] = company.opening_balance + net.reindex(periods, fill_value=0.0).cumsum()
        # при отрицательном остатке запас = 0 (решение автора 2026-12-04, formula_ru)
        t["months_of_cash"] = t["cash_balance"].clip(lower=0) / t["oper_out"].rolling(3, min_periods=1).mean().where(lambda s: s > 0)
    else:
        t["cash_balance"] = np.nan
        t["months_of_cash"] = np.nan
    return t.astype(float)


def prepare_data(sales_rows, money_rows, company: Company | Mapping[str, Any],
                 category_map: Mapping[tuple[str, str], str] | None = None) -> DiagnosisData:
    """Готовит данные один раз; затем diagnose() можно вызывать много раз."""
    if not isinstance(company, Company):
        company = Company.from_dict(company)
    dq = DataQuality()
    sales = prepare_sales(sales_rows, dq)
    money = prepare_money(money_rows, dq, category_map)
    months = sorted(set(sales["period"]) | set(money["period"]))
    periods = period_range(months[0], months[-1]) if months else []
    notes = list(dq.notes)
    cogs_source = choose_cogs_source(sales)      # общий выбор с мониторингом (R18)
    uc_share = float(sales["unit_cost"].notna().mean()) if len(sales) else 0.0
    if 0 < uc_share and cogs_source == "money":
        notes.append(f"unit_cost заполнен у {uc_share * 100:.0f} % строк продаж: себестоимость "
                     f"взята из платежей класса cogs")
    sc_source = choose_sales_count_source(sales)
    oid_share = float(sales["order_id"].notna().mean()) if len(sales) else 0.0
    if 0 < oid_share and sc_source == "rows":
        notes.append(f"Номер чека (order_id) заполнен у {oid_share * 100:.0f} % строк продаж: число продаж "
                     f"считается по строкам")
    monthly = _monthly(sales, money, company, periods, cogs_source, sc_source) if periods else pd.DataFrame()
    full = complete_periods(sales, money, periods) if periods else []
    used = dq.sales_rows_used + dq.money_rows_used
    dropped = (dq.sales_rows_in - dq.sales_rows_used) + (dq.money_rows_in - dq.money_rows_used)
    return DiagnosisData(sales=sales, money=money, company=company, monthly=monthly, periods=periods,
                         complete=full, cogs_source=cogs_source, sales_count_source=sc_source, rows_used=used,
                         rows_dropped=dropped, notes=notes)


__all__ = ["DiagnosisData", "prepare_data", "shift_period", "period_range", "choose_sales_count_source",
           "count_sales", "sales_count_by_period"]
