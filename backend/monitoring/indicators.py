"""Показатели по месяцам (контракт Indicator v1.2.4).

monthly_table() возвращает таблицу «период × ключ реестра» (29 ключей); NaN означает
«не вычисляется» (например, нет начального остатка или нет поля customer).
to_indicator_records() превращает её в записи Indicator: показатель без значения не выдаётся
(в БД value NOT NULL); period_complete = false у неполного последнего месяца (R1).

Формулы — registries/indicator_registry.json, поле formula_ru (общие для мониторинга и
диагностики, R18). Коротко:
  revenue = Σ amount продаж (возвраты вычитаются);
  cogs = Σ quantity·unit_cost по SaleRow, если unit_cost заполнен у >= 95 % строк продаж
         компании, иначе Σ MoneyRow out с cost_class = cogs (choose_cogs_source);
  opex, tax = Σ MoneyRow out с cost_class = opex / tax; tax — 29-й ключ реестра;
  profit = revenue − cogs − opex − tax (capex и financing не входят);
  gross_profit = revenue − cogs; cost_to_revenue_pct = (cogs + opex + tax) / revenue · 100;
  net_cash_flow = приходы − расходы; cash_balance = opening_balance + нарастающий итог;
  months_of_cash = max(остаток, 0) / среднее за 3 месяца (cash_out без capex и financing);
  top_supplier_share_pct = крупнейший поставщик / платежи класса cogs;
  sales_count = различные order_id за месяц + строки без order_id, если order_id заполнен
         у >= 95 % строк компании, иначе число строк (choose_sales_count_source);
  avg_check = revenue / sales_count.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .prepare import (Company, DataQuality, choose_cogs_source, choose_sales_count_source, period_range,
                      sales_count_by_period, shift_period)
from .registry import BY_KEY, KEYS

FIXED_WINDOW = 12          # окно для определения постоянных статей, месяцев
FIXED_MIN_MONTHS = 6
FIXED_CV_STRICT = 0.10     # статья с CV <= 0.10 постоянная при любой связи с выручкой
FIXED_CV_LOOSE = 0.30      # или CV <= 0.30 и |корреляция с выручкой| < 0.5
FIXED_CORR = 0.5
CHURN_GAP = 3              # клиент «ушёл», если 3 месяца подряд без покупок
VOL_WINDOW, VOL_MIN = 12, 6


def _div(a: pd.Series, b: pd.Series, scale: float = 1.0) -> pd.Series:
    b = b.astype(float)
    return (a.astype(float) / b.where(b > 0)) * scale


def _top_share(df: pd.DataFrame, member: str, periods: list[str], total: pd.Series, n: int = 1) -> pd.Series:
    sub = df[df[member].notna()]
    if sub.empty:
        return pd.Series(np.nan, index=periods)
    g = sub.groupby(["period", member])["amount"].sum()
    top = g.groupby(level=0).apply(lambda s: s.nlargest(n).clip(lower=0).sum())
    top = top.reindex(periods)  # период без размеченных строк = NaN
    return _div(top, total, 100.0)


def _customer_metrics(sales: pd.DataFrame, periods: list[str], revenue: pd.Series) -> dict[str, pd.Series]:
    nan = pd.Series(np.nan, index=periods)
    keys = ("active_customers", "new_customers", "churned_customers", "repeat_customer_share_pct",
            "top_customer_share_pct", "top3_customer_share_pct")
    pos = sales[sales["customer"].notna() & (sales["amount"] > 0)]
    if pos.empty:
        return {k: nan.copy() for k in keys}
    pidx = {p: i for i, p in enumerate(periods)}
    pos = pos.assign(pi=pos["period"].map(pidx))
    cm = pos[["customer", "pi"]].drop_duplicates().sort_values(["customer", "pi"])
    first = cm.groupby("customer")["pi"].min()
    active = cm.groupby("pi")["customer"].nunique().reindex(range(len(periods)), fill_value=0)
    new = first.value_counts().reindex(range(len(periods)), fill_value=0)
    cm = cm.assign(first=cm["customer"].map(first))
    repeat = cm[cm["pi"] > cm["first"]].groupby("pi")["customer"].nunique().reindex(range(len(periods)), fill_value=0)
    # уход: последняя покупка в месяце p, следующей нет до p + CHURN_GAP включительно -> ушёл в p + CHURN_GAP
    cm["next"] = cm.groupby("customer")["pi"].shift(-1)
    gone = cm[(cm["next"].isna()) | (cm["next"] - cm["pi"] > CHURN_GAP)]
    churn = (gone["pi"] + CHURN_GAP).value_counts().reindex(range(len(periods)), fill_value=0)

    out = {
        "active_customers": pd.Series(active.values, index=periods, dtype=float),
        "new_customers": pd.Series(new.values, index=periods, dtype=float),
        "churned_customers": pd.Series(churn.values, index=periods, dtype=float),
    }
    act = out["active_customers"]
    out["repeat_customer_share_pct"] = pd.Series(repeat.values, index=periods, dtype=float) / act.where(act > 0) * 100
    # первый месяц данных: истории нет, «новые» и «повторные» не определены
    out["new_customers"].iloc[0] = np.nan
    out["repeat_customer_share_pct"].iloc[0] = np.nan
    out["churned_customers"].iloc[:CHURN_GAP] = np.nan
    out["top_customer_share_pct"] = _top_share(sales, "customer", periods, revenue, 1)
    out["top3_customer_share_pct"] = _top_share(sales, "customer", periods, revenue, 3)
    return out


def _fixed_cost_share(money: pd.DataFrame, periods: list[str], revenue: pd.Series) -> pd.Series:
    """Постоянные статьи определяются по данным [допущение]: статья класса cogs/opex
    постоянная, если её помесячная сумма почти не меняется (CV <= 0.10) или меняется умеренно
    (CV <= 0.30) и слабо связана с выручкой (|r| < 0.5). Окно: 12 месяцев до периода включительно."""
    costs = money[(money["direction"] == "out") & money["cost_class"].isin(["cogs", "opex"])]
    res = pd.Series(np.nan, index=periods)
    if costs.empty:
        return res
    wide = costs.pivot_table(index="period", columns="category", values="amount", aggfunc="sum")
    wide = wide.reindex(periods).fillna(0.0)
    for i, p in enumerate(periods):
        lo = max(0, i - FIXED_WINDOW + 1)
        if i - lo + 1 < FIXED_MIN_MONTHS:
            continue
        w = wide.iloc[lo:i + 1]
        r = revenue.iloc[lo:i + 1].astype(float)
        total = w.iloc[-1].sum()
        if total <= 0:
            continue
        fixed = 0.0
        for cat in w.columns:
            s = w[cat]
            mean = s.mean()
            if mean <= 0:
                continue
            cv = s.std(ddof=1) / mean
            corr = s.corr(r) if s.std() > 0 and r.std() > 0 else 0.0
            corr = 0.0 if corr is None or math.isnan(corr) else corr
            if cv <= FIXED_CV_STRICT or (cv <= FIXED_CV_LOOSE and abs(corr) < FIXED_CORR):
                fixed += s.iloc[-1]
        res.iloc[i] = fixed / total * 100
    return res


def monthly_table(sales: pd.DataFrame, money: pd.DataFrame, company: Company,
                  dq: DataQuality | None = None) -> pd.DataFrame:
    dq = dq or DataQuality()
    months = sorted(set(sales["period"]) | set(money["period"]))
    cols = list(KEYS)
    if not months:
        return pd.DataFrame(columns=cols)
    periods = period_range(months[0], months[-1])
    t = pd.DataFrame(index=pd.Index(periods, name="period"), columns=cols, dtype=float)
    has_sales, has_money = len(sales) > 0, len(money) > 0
    cogs_source = choose_cogs_source(sales, dq)
    count_source = choose_sales_count_source(sales, dq) if has_sales else None

    if has_sales:
        g = sales.groupby("period")
        revenue = g["amount"].sum().reindex(periods, fill_value=0.0)
        t["revenue"] = revenue
        t["units_sold"] = g["quantity"].sum().reindex(periods, fill_value=0.0)
        t["sales_count"] = sales_count_by_period(sales, periods, count_source)
        t["avg_check"] = _div(t["revenue"], t["sales_count"])
        t["top_product_share_pct"] = _top_share(sales, "product", periods, revenue)
        t["top_channel_share_pct"] = _top_share(sales, "channel", periods, revenue)
        for k, v in _customer_metrics(sales, periods, revenue).items():
            t[k] = v
        if sales["customer"].isna().all():
            dq.notes.append("Поле customer пустое: показатели клиентов не вычисляются")
        roll = t["revenue"].rolling(VOL_WINDOW, min_periods=VOL_MIN)
        t["revenue_volatility_pct"] = _div(roll.std(ddof=1), roll.mean(), 100.0)
        if cogs_source == "unit_cost":
            # строки без unit_cost (< 5 %) в сумму не входят
            t["cogs"] = (sales["quantity"] * sales["unit_cost"]).groupby(sales["period"]).sum() \
                .reindex(periods, fill_value=0.0)
    else:
        dq.notes.append("Нет строк продаж: выручка и показатели продаж не вычисляются")

    if has_money:
        def flow(direction, classes=None):
            m = money[money["direction"] == direction]
            if classes is not None:
                m = m[m["cost_class"].isin(classes)]
            return m.groupby("period")["amount"].sum().reindex(periods, fill_value=0.0)

        t["cash_in"] = flow("in")
        t["cash_out"] = flow("out")
        t["net_cash_flow"] = t["cash_in"] - t["cash_out"]
        cogs_paid = flow("out", ["cogs"])
        if cogs_source == "money":
            t["cogs"] = cogs_paid
        t["opex"] = flow("out", ["opex"])
        t["tax"] = flow("out", ["tax"])
        oper_out = cogs_paid + t["opex"] + t["tax"]   # = cash_out − capex − financing
        sup = money[(money["direction"] == "out") & (money["cost_class"] == "cogs")]
        t["top_supplier_share_pct"] = _top_share(sup, "counterparty", periods, cogs_paid)
        if has_sales:
            t["profit"] = t["revenue"] - t["cogs"] - t["opex"] - t["tax"]
            t["profit_margin_pct"] = _div(t["profit"], t["revenue"], 100.0)
            t["cost_to_revenue_pct"] = _div(t["cogs"] + t["opex"] + t["tax"], t["revenue"], 100.0)
            t["fixed_cost_share_pct"] = _fixed_cost_share(money, periods, t["revenue"])
        if company.opening_balance is not None and company.opening_balance_date:
            d0 = pd.Timestamp(company.opening_balance_date)
            after = money[money["date"] >= d0]
            before = len(money) - len(after)
            if before:
                dq.notes.append(f"Денежные строки до даты начального остатка не входят в остаток: {before}")
            sign = np.where(after["direction"] == "in", 1.0, -1.0)
            net = pd.Series(after["amount"].values * sign).groupby(after["period"].values).sum()
            net = net.reindex(periods, fill_value=0.0)
            bal = company.opening_balance + net.cumsum()
            bal[pd.Index(periods) < d0.strftime("%Y-%m")] = np.nan
            t["cash_balance"] = bal
            avg_out = oper_out.rolling(3, min_periods=1).mean()
            # при отрицательном остатке запас = 0 (решение автора)
            t["months_of_cash"] = _div(bal.clip(lower=0), avg_out)
        else:
            dq.notes.append("Начальный остаток не задан: остаток денег и запас в месяцах не вычисляются")
    else:
        dq.notes.append("Нет денежных строк: расходы, прибыль и движение денег не вычисляются")

    if has_sales and t["cogs"].notna().any():
        t["gross_profit"] = t["revenue"] - t["cogs"]
        t["gross_margin_pct"] = _div(t["gross_profit"], t["revenue"], 100.0)
        t["cogs_share_pct"] = _div(t["cogs"], t["revenue"], 100.0)
    return t.astype(float)


def _r(x) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), 4)


def to_indicator_records(table: pd.DataFrame, complete: list[str] | None = None) -> list[dict]:
    """Записи контракта Indicator v1.2.4. complete — полные месяцы (prepare.complete_periods);
    None — все месяцы полные. У неполного месяца value и сравнения выдаются, period_complete = false (R1)."""
    out: list[dict] = []
    periods = list(table.index)
    full = set(periods if complete is None else complete)
    pos = {p: i for i, p in enumerate(periods)}
    for key in KEYS:
        if key not in table.columns:
            continue
        col = table[key]
        for p in periods:
            v = _r(col.loc[p])
            if v is None:
                continue
            rec = {"key": key, "period": p, "value": v}
            for prefix, lag in (("prev", 1), ("yoy", 12)):
                q = shift_period(p, -lag)
                base = _r(col.loc[q]) if q in pos else None
                if prefix == "prev":
                    rec["prev_value"] = base
                    rec["change_abs"] = None if base is None else _r(v - base)
                    rec["change_pct"] = None if base in (None, 0.0) else _r((v - base) / abs(base) * 100)
                else:
                    rec["yoy_value"] = base
                    rec["yoy_change_pct"] = None if base in (None, 0.0) else _r((v - base) / abs(base) * 100)
            rec["period_complete"] = p in full
            out.append(rec)
    return out


def unit_of(key: str) -> str:
    return BY_KEY[key].unit
