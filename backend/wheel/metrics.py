"""Показатели для осей колеса по месяцам.

Источник: таблица показателей мониторинга Ч7 (backend.monitoring, формулы реестра
contracts/registries/indicator_registry.json) и очищенные строки SaleRow и MoneyRow.
Модуль ничего не меняет в мониторинге и не пересчитывает реестровые показатели по-своему:
уровни берутся из таблицы Ч7, а по строкам считаются только величины, которых в реестре нет
(провал канала, доля выручки, пришедшая деньгами, зависимость от поставщика, клиенты за 12 месяцев).

Все значения детерминированы: группировки сортируются, порядок строк входа не влияет на результат.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

from backend.monitoring import Company, DataQuality, monthly_table, prepare_money, prepare_sales
from backend.monitoring.prepare import complete_periods

# id показателя колеса → (ключ реестра Ч7, способ: level3 = среднее за окно, last = значение месяца)
TABLE_METRICS: dict[str, tuple[str, str]] = {
    "top_customer_share": ("top_customer_share_pct", "level3"),
    "top3_customer_share": ("top3_customer_share_pct", "level3"),
    "top_product_share": ("top_product_share_pct", "level3"),
    "top_channel_share": ("top_channel_share_pct", "level3"),
    "repeat_customer_share": ("repeat_customer_share_pct", "level3"),
    "profit_margin": ("profit_margin_pct", "level3"),
    "fixed_cost_share": ("fixed_cost_share_pct", "level3"),
    "top_supplier_share": ("top_supplier_share_pct", "level3"),
    "revenue_volatility": ("revenue_volatility_pct", "last"),
    "months_of_cash": ("months_of_cash", "last"),
}
CUSTOMER_METRICS = {"top_customer_share", "top3_customer_share", "repeat_customer_share",
                    "active_customers_12m_yoy"}
CHANNEL_METRICS = {"top_channel_share", "channel_shock"}
SUPPLIER_METRICS = {"supplier_dependency", "supplier_payments_vs_revenue", "top_supplier_share"}

ALL_METRICS = (
    "top_customer_share", "top3_customer_share", "avg_check_yoy", "top_product_share",
    "top_channel_share", "channel_shock", "repeat_customer_share", "active_customers_12m_yoy",
    "revenue_yoy", "collection_ratio", "revenue_volatility", "months_of_cash", "months_of_cash_yoy",
    "cogs_share_yoy", "supplier_dependency", "supplier_payments_vs_revenue", "top_supplier_share",
    "cogs_payments_to_revenue", "profit_margin", "cost_to_revenue_yoy", "fixed_cost_share",
)


def _f(x: Any) -> float | None:
    """NaN, inf и None → None; иначе float."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _pct_change(cur: float | None, base: float | None) -> float | None:
    if cur is None or base is None or base <= 0:
        return None
    return (cur / base - 1.0) * 100.0


@dataclass
class CompanyData:
    """Подготовленные данные компании: таблица Ч7 и сводки по строкам."""
    table: pd.DataFrame
    periods: list[str]
    complete: list[str]
    rev_by_channel: pd.DataFrame          # period × channel, выручка
    revenue_inflow: pd.Series             # period → Σ MoneyRow in класса revenue
    cogs_pay: pd.DataFrame                # period × counterparty, платежи класса cogs
    cogs_pay_total: pd.Series             # period → Σ платежей класса cogs (с пустым контрагентом тоже)
    cust_month: pd.DataFrame              # строки (period, customer) с выручкой > 0
    channel_coverage: float               # доля выручки (> 0) со заполненным channel, %
    customer_coverage: float              # доля выручки (> 0) со заполненным customer, %
    counterparty_coverage: float          # доля платежей cogs со заполненным контрагентом, %
    inflow_coverage: float                # Σ поступлений revenue / Σ выручки за всю историю, %
    data_quality: dict


def prepare_company_data(sales_rows, money_rows, company: Company | Mapping[str, Any],
                         category_map: Mapping[tuple[str, str], str] | None = None) -> CompanyData:
    if not isinstance(company, Company):
        company = Company.from_dict(company)
    dq = DataQuality()
    sales = prepare_sales(sales_rows, dq)
    money = prepare_money(money_rows, dq, category_map)
    table = monthly_table(sales, money, company, dq)
    periods = list(table.index)
    complete = complete_periods(sales, money, periods)

    pos = sales[sales["amount"] > 0]
    total_pos = float(pos["amount"].sum())
    channel_cov = float(pos.loc[pos["channel"].notna(), "amount"].sum()) / total_pos * 100 if total_pos > 0 else 0.0
    customer_cov = float(pos.loc[pos["customer"].notna(), "amount"].sum()) / total_pos * 100 if total_pos > 0 else 0.0

    rev_by_channel = (sales[sales["channel"].notna()]
                      .pivot_table(index="period", columns="channel", values="amount", aggfunc="sum", fill_value=0.0)
                      .reindex(periods, fill_value=0.0).sort_index(axis=1))

    inflow = money[(money["direction"] == "in") & (money["cost_class"] == "revenue")]
    revenue_inflow = inflow.groupby("period")["amount"].sum().reindex(periods, fill_value=0.0)
    total_rev = float(table["revenue"].clip(lower=0).sum())
    inflow_cov = float(revenue_inflow.sum()) / total_rev * 100 if total_rev > 0 else 0.0

    cogs = money[(money["direction"] == "out") & (money["cost_class"] == "cogs")]
    cogs_pay_total = cogs.groupby("period")["amount"].sum().reindex(periods, fill_value=0.0)
    cogs_named = cogs[cogs["counterparty"].notna()]
    cp_cov = float(cogs_named["amount"].sum()) / float(cogs["amount"].sum()) * 100 if len(cogs) else 0.0
    cogs_pay = (cogs_named.pivot_table(index="period", columns="counterparty", values="amount",
                                       aggfunc="sum", fill_value=0.0)
                .reindex(periods, fill_value=0.0).sort_index(axis=1))

    cust_month = (pos[pos["customer"].notna()][["period", "customer"]]
                  .drop_duplicates().sort_values(["period", "customer"]).reset_index(drop=True))

    return CompanyData(table=table, periods=periods, complete=complete, rev_by_channel=rev_by_channel,
                       revenue_inflow=revenue_inflow, cogs_pay=cogs_pay, cogs_pay_total=cogs_pay_total,
                       cust_month=cust_month, channel_coverage=channel_cov, customer_coverage=customer_cov,
                       counterparty_coverage=cp_cov, inflow_coverage=inflow_cov, data_quality=dq.to_dict())


def compute_metrics(cd: CompanyData, period: str, params: Mapping[str, Any]) -> dict[str, float | None]:
    """Значения всех показателей колеса за месяц period. None = не рассчитывается."""
    if period not in cd.periods:
        raise ValueError(f"Период {period} вне данных компании")
    t = cd.table
    i = cd.periods.index(period)
    w = int(params["level_window_months"])
    lag = int(params["yoy_lag_months"])
    cov_min = float(params["coverage_min_pct"])
    win = cd.periods[max(0, i - w + 1): i + 1]

    def col(key: str, p: str) -> float | None:
        return _f(t.at[p, key]) if key in t.columns else None

    out: dict[str, float | None] = {k: None for k in ALL_METRICS}

    for mid, (key, how) in TABLE_METRICS.items():
        if key not in t.columns:
            continue
        if how == "last":
            out[mid] = col(key, period)
        else:
            s = pd.to_numeric(t.loc[win, key], errors="coerce").dropna()
            out[mid] = _f(s.mean()) if len(s) else None

    # Динамика год к году: окно из yoy_window_months месяцев против тех же месяцев прошлого года;
    # доли считаются как отношение сумм за окно (а не среднее месячных долей).
    yw = int(params.get("yoy_window_months", 1))
    has_yoy = i - lag - yw + 1 >= 0
    cur_w = cd.periods[i - yw + 1: i + 1] if i - yw + 1 >= 0 else None
    prev_w = cd.periods[i - lag - yw + 1: i - lag + 1] if has_yoy else None

    def wsum(key: str, ps: list[str]) -> float | None:
        if key not in t.columns:
            return None
        s_ = pd.to_numeric(t.loc[ps, key], errors="coerce")
        return _f(s_.sum()) if s_.notna().all() else None

    def ratio(num: str | tuple, den: str, ps: list[str]) -> float | None:
        nums = num if isinstance(num, tuple) else (num,)
        vals = [wsum(k, ps) for k in nums]
        d = wsum(den, ps)
        if any(v is None for v in vals) or d is None or d <= 0:
            return None
        return sum(vals) / d

    rev_growth = None
    if has_yoy:
        rev_growth = _pct_change(wsum("revenue", cur_w), wsum("revenue", prev_w))
        out["revenue_yoy"] = rev_growth
        out["avg_check_yoy"] = _pct_change(ratio("revenue", "sales_count", cur_w),
                                           ratio("revenue", "sales_count", prev_w))
        a, b = ratio("cogs", "revenue", cur_w), ratio("cogs", "revenue", prev_w)
        out["cogs_share_yoy"] = (a - b) * 100 if a is not None and b is not None else None
        cost_keys = ("cogs", "opex", "tax") if "tax" in t.columns else ("cogs", "opex")
        a, b = ratio(cost_keys, "revenue", cur_w), ratio(cost_keys, "revenue", prev_w)
        out["cost_to_revenue_yoy"] = (a - b) * 100 if a is not None and b is not None else None
        a, b = col("months_of_cash", period), col("months_of_cash", cd.periods[i - lag])
        out["months_of_cash_yoy"] = a - b if a is not None and b is not None else None

    # Провал канала: худшая годовая динамика канала с долей ≥ 10 % год назад минус динамика всей выручки.
    if has_yoy and rev_growth is not None and len(cd.rev_by_channel.columns):
        base = cd.rev_by_channel.loc[prev_w].sum()
        cur = cd.rev_by_channel.loc[cur_w].sum()
        base_total = float(base.clip(lower=0).sum())
        if base_total > 0:
            big = [c for c in base.index if base[c] / base_total >= 0.10]
            changes = [_pct_change(float(cur[c]), float(base[c])) for c in big]
            changes = [c for c in changes if c is not None]
            if changes:
                out["channel_shock"] = min(changes) - rev_growth

    # Доля выручки, пришедшая деньгами (поступления класса revenue / выручка), за окно.
    rev_win = float(t.loc[win, "revenue"].sum())
    if rev_win > 0 and cd.inflow_coverage >= cov_min:
        out["collection_ratio"] = float(cd.revenue_inflow.loc[win].sum()) / rev_win * 100

    # Поставщики: только платежи класса cogs; крупнейший — по сумме за окно.
    cogs_win = float(cd.cogs_pay_total.loc[win].sum())
    if rev_win > 0 and cogs_win > 0:
        out["cogs_payments_to_revenue"] = cogs_win / rev_win * 100
    if cogs_win > 0 and len(cd.cogs_pay.columns) and rev_win > 0:
        per = cd.cogs_pay.loc[win].sum()
        top = sorted(per.index, key=lambda c: (-per[c], c))[0]
        out["supplier_dependency"] = float(per[top]) / rev_win * 100
        gw = int(params.get("supplier_growth_window_months", w))
        if i - lag - gw + 1 >= 0:
            g_cur = cd.periods[i - gw + 1: i + 1]
            g_prev = cd.periods[i - lag - gw + 1: i - lag + 1]
            g_pay = _pct_change(float(cd.cogs_pay.loc[g_cur, top].sum()), float(cd.cogs_pay.loc[g_prev, top].sum()))
            g_rev = _pct_change(float(t.loc[g_cur, "revenue"].sum()), float(t.loc[g_prev, "revenue"].sum()))
            if g_pay is not None and g_rev is not None:
                out["supplier_payments_vs_revenue"] = g_pay - g_rev

    # Клиенты за 12 месяцев против предыдущих 12 (нужно ≥ 24 месяцев истории).
    hist = int(params["active_customers_min_history_months"])
    if i + 1 >= hist and len(cd.cust_month):
        cur_p = set(cd.periods[i - 11: i + 1])
        prev_p = set(cd.periods[i - 23: i - 11])
        n_cur = cd.cust_month.loc[cd.cust_month["period"].isin(cur_p), "customer"].nunique()
        n_prev = cd.cust_month.loc[cd.cust_month["period"].isin(prev_p), "customer"].nunique()
        out["active_customers_12m_yoy"] = _pct_change(float(n_cur), float(n_prev))

    # Покрытие полей: без него показатель не считается.
    if cd.customer_coverage < cov_min:
        for m in CUSTOMER_METRICS:
            out[m] = None
    if cd.channel_coverage < cov_min:
        for m in CHANNEL_METRICS:
            out[m] = None
    if cd.counterparty_coverage < cov_min:
        for m in SUPPLIER_METRICS:
            out[m] = None

    return {k: (_f(v) if v is not None else None) for k, v in out.items()}


YOY_METRICS = {"revenue_yoy", "avg_check_yoy", "cogs_share_yoy", "cost_to_revenue_yoy", "months_of_cash_yoy",
               "channel_shock"}
CASH_METRICS = {"months_of_cash", "months_of_cash_yoy"}


def _pct_ru(x: float) -> str:
    return f"{x:.0f} %"


def explain_missing(cd: CompanyData, period: str, params: Mapping[str, Any],
                    values: Mapping[str, float | None]) -> dict[str, str]:
    """Причина по-русски для каждого показателя со значением None (для none_reason_ru).

    Проверки идут от самой понятной владельцу: незаполненное поле, короткая история, нет нужных платежей.
    """
    i = cd.periods.index(period)
    months = i + 1
    lag = int(params["yoy_lag_months"])
    yw = int(params.get("yoy_window_months", 1))
    cov_min = float(params["coverage_min_pct"])
    need_yoy = lag + yw
    hist24 = int(params["active_customers_min_history_months"])
    gw = int(params.get("supplier_growth_window_months", params["level_window_months"]))
    has_cogs = float(cd.cogs_pay_total.sum()) > 0
    has_opening = "months_of_cash" in cd.table.columns and cd.table["months_of_cash"].notna().any()
    out: dict[str, str] = {}
    for m, v in values.items():
        if v is not None:
            continue
        if m in CUSTOMER_METRICS and cd.customer_coverage < cov_min:
            r = (f"поле «клиент» заполнено у {_pct_ru(cd.customer_coverage)} выручки, "
                 f"нужно не меньше {_pct_ru(cov_min)}")
        elif m in CHANNEL_METRICS and cd.channel_coverage < cov_min:
            r = (f"поле «канал» заполнено у {_pct_ru(cd.channel_coverage)} выручки, "
                 f"нужно не меньше {_pct_ru(cov_min)}")
        elif m in SUPPLIER_METRICS | {"cogs_payments_to_revenue"} and not has_cogs:
            r = "в движении денег нет платежей за товар и сырьё (класс «себестоимость»)"
        elif m in SUPPLIER_METRICS and cd.counterparty_coverage < cov_min:
            r = (f"контрагент указан у {_pct_ru(cd.counterparty_coverage)} платежей за товар и сырьё, "
                 f"нужно не меньше {_pct_ru(cov_min)}")
        elif m == "active_customers_12m_yoy" and months < hist24:
            r = f"для сравнения клиентов за 12 месяцев нужно {hist24} месяца истории, есть {months}"
        elif m == "supplier_payments_vs_revenue" and months < lag + gw:
            r = f"для сравнения платежей поставщику с прошлым годом нужно {lag + gw} месяцев истории, есть {months}"
        elif m in YOY_METRICS and months < need_yoy:
            r = f"для сравнения с прошлым годом нужно {need_yoy} месяцев истории, есть {months}"
        elif m in CASH_METRICS and not has_opening:
            r = "не задан начальный остаток денег"
        elif m == "collection_ratio" and cd.inflow_coverage < cov_min:
            r = (f"поступления выручки в движении денег составляют {_pct_ru(cd.inflow_coverage)} продаж, "
                 f"нужно не меньше {_pct_ru(cov_min)}")
        elif m in ("collection_ratio", "cogs_payments_to_revenue", "supplier_dependency"):
            r = "за последние 3 месяца нет выручки или нужных платежей"
        elif m in YOY_METRICS:
            r = "в том же месяце прошлого года показатель равен нулю или не рассчитан"
        else:
            r = "показатель за этот месяц не рассчитан (нет выручки или расходов)"
        out[m] = r
    return out
