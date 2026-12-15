"""Эталонные месячные показатели для ground_truth.

Это НЕ алгоритм анализа (его делают другие части): здесь только счёт по
формулам реестра contracts/registries/indicator_registry.json (поле formula_ru,
контракты v1.2.4), чтобы у каждой проблемы был числовой правильный ответ.
Тексты формул в ground_truth.json берутся из реестра (load_metric_definitions),
поэтому формулы мониторинга, диагностики и эталона одни. Там, где формула
оставляет выбор, принятое толкование записано в METRIC_ASSUMPTIONS.
Пустая ячейка в CSV = показатель не рассчитывается.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

REGISTRY_REL = Path("contracts") / "registries" / "indicator_registry.json"
SHARE_THRESHOLD = 0.95   # R18: доля заполненных строк для unit_cost и order_id

# С контрактов v1.2.4 все толкования Ч4 вошли в formula_ru: допущений по формулам нет.
# Здесь — ссылки на формулу и пояснения к записи эталона (не допущения).
F = "См. formula_ru (реестр v1.2.4)."
METRIC_ASSUMPTIONS = {
    "months_of_cash": F,
    "fixed_cost_share_pct": F,
    "revenue_volatility_pct": F,
    "top_product_share_pct": F,
    "top_channel_share_pct": F,
    "top_customer_share_pct": F,
    "top3_customer_share_pct": F,
    "active_customers": F + " В CSV эталона «не рассчитывается» = пустая ячейка, не 0.",
    "new_customers": F,
    "repeat_customer_share_pct": F + " Активные клиенты месяца — как в active_customers (любая строка, включая возврат).",
    "churned_customers": F + " Счёт эталона: клиент уходит в месяце t, если его последняя покупка (amount > 0) по состоянию на t была в t − 3.",
    "top_supplier_share_pct": F,
    "sales_count": "См. formula_ru и R18: строка без order_id при счёте по order_id — отдельная продажа.",
}

KEYS = ["revenue", "cogs", "gross_profit", "gross_margin_pct", "opex", "tax", "profit", "profit_margin_pct",
        "cost_to_revenue_pct", "fixed_cost_share_pct", "cash_in", "cash_out", "net_cash_flow", "cash_balance",
        "months_of_cash", "revenue_volatility_pct", "units_sold", "sales_count", "avg_check",
        "top_product_share_pct", "top_channel_share_pct", "active_customers", "new_customers",
        "churned_customers", "repeat_customer_share_pct", "top_customer_share_pct", "top3_customer_share_pct",
        "top_supplier_share_pct", "cogs_share_pct"]
CUSTOMER_KEYS = ["active_customers", "new_customers", "churned_customers", "repeat_customer_share_pct",
                 "top_customer_share_pct", "top3_customer_share_pct"]


def registry_path(contracts_root: Path | None = None) -> Path:
    if contracts_root is not None:
        return Path(contracts_root) / "registries" / "indicator_registry.json"
    return Path(__file__).resolve().parents[3] / REGISTRY_REL


def load_metric_definitions(contracts_root: Path | None = None) -> dict:
    reg = json.loads(registry_path(contracts_root).read_text("utf-8"))
    return {it["key"]: it["formula_ru"] for it in reg["items"]}


def _filled_share(s: pd.DataFrame, col: str) -> float:
    if col not in s.columns or len(s) == 0:
        return 0.0
    v = s[col]
    ok = v.notna() & (v.astype(str).str.strip() != "") if v.dtype == object else v.notna()
    return float(ok.mean())


def bases(sales: pd.DataFrame) -> dict:
    """R18: источник себестоимости и способ счёта продаж, один раз на компанию."""
    return {"cogs_basis": "unit_cost" if _filled_share(sales, "unit_cost") >= SHARE_THRESHOLD else "money_cogs",
            "sales_count_basis": "order_id" if _filled_share(sales, "order_id") >= SHARE_THRESHOLD else "rows",
            "unit_cost_filled_share": round(_filled_share(sales, "unit_cost"), 4),
            "order_id_filled_share": round(_filled_share(sales, "order_id"), 4),
            "has_customer": bool(sales["customer"].notna().any())}


def _div(a, b, cond=None):
    a, b = np.asarray(a, float), np.asarray(b, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = a / b
    bad = ~np.isfinite(r)
    if cond is not None:
        bad |= ~np.asarray(cond, bool)
    return np.where(bad, np.nan, r)


def _top_share(s: pd.DataFrame, col: str, periods, revenue: pd.Series, k: int = 1) -> pd.Series:
    x = s[s[col].notna()]
    g = x.groupby(["period", col])["amount"].sum().clip(lower=0)
    top = g.groupby(level=0).apply(lambda v: v.nlargest(k).sum())
    top = top.reindex(periods)
    has = x.groupby("period").size().reindex(periods).fillna(0) > 0
    return pd.Series(_div(top * 100, revenue, (revenue > 0) & has), index=periods)


def _customer_metrics(s: pd.DataFrame, periods: list[str]) -> pd.DataFrame:
    pi = {p: i for i, p in enumerate(periods)}
    c = s[s["customer"].notna()]
    act = c.groupby("period")["customer"].nunique().reindex(periods).fillna(0)
    buys = c[c["amount"] > 0][["period", "customer"]].drop_duplicates()
    buys["i"] = buys["period"].map(pi)
    first = buys.groupby("customer")["i"].min()
    new = first.value_counts().reindex(range(len(periods))).fillna(0).to_numpy(dtype=float, copy=True)
    new[0] = np.nan
    bought = {}
    for cust, i in zip(buys["customer"], buys["i"]):
        bought.setdefault(cust, []).append(i)
    churn = np.zeros(len(periods))
    for lst in bought.values():
        lst = sorted(lst)
        for j, i in enumerate(lst):       # последняя покупка в i, следующая (если есть) позже i+3
            nxt = lst[j + 1] if j + 1 < len(lst) else None
            if i + 3 < len(periods) and (nxt is None or nxt > i + 3):
                churn[i + 3] += 1
    churn[:3] = np.nan
    rep = np.full(len(periods), np.nan)
    act_sets = c.groupby("period")["customer"].apply(set)
    for p, i in pi.items():
        if i == 0 or p not in act_sets.index or not act_sets[p]:
            continue
        a = act_sets[p]
        rep[i] = 100.0 * sum(1 for cu in a if cu in first.index and first[cu] < i) / len(a)
    return pd.DataFrame({"active_customers": act.to_numpy(), "new_customers": new, "churned_customers": churn,
                         "repeat_customer_share_pct": rep}, index=periods)


def _fixed_cost_share(m: pd.DataFrame, periods: list[str], revenue: pd.Series) -> np.ndarray:
    x = m[(m["direction"] == "out") & m["cost_class"].isin(["cogs", "opex"])]
    tab = x.pivot_table(index="period", columns="category", values="amount", aggfunc="sum").reindex(periods).fillna(0.0)
    denom = tab.sum(axis=1).to_numpy()
    out = np.full(len(periods), np.nan)
    rev = revenue.to_numpy(float)
    for t in range(len(periods)):
        lo = max(0, t - 11)
        if t - lo + 1 < 6 or denom[t] <= 0:
            continue
        w = tab.iloc[lo:t + 1]
        rw = rev[lo:t + 1]
        fixed = 0.0
        for cat in tab.columns:
            v = w[cat].to_numpy()
            mu = v.mean()
            if mu <= 0:
                continue
            cv = v.std(ddof=1) / mu
            if cv <= 0.10:
                fixed += tab[cat].iloc[t]
                continue
            if cv <= 0.30:
                if v.std() == 0 or rw.std() == 0:
                    r = 0.0
                else:
                    r = float(np.corrcoef(v, rw)[0, 1])
                if abs(r) < 0.5:
                    fixed += tab[cat].iloc[t]
        out[t] = fixed / denom[t] * 100
    return out


def monthly(sales: pd.DataFrame, money: pd.DataFrame, cat_map: list, opening: float | None) -> pd.DataFrame:
    s = sales.copy()
    s["period"] = pd.to_datetime(s["date"]).dt.strftime("%Y-%m")
    m = money.copy()
    m["period"] = pd.to_datetime(m["date"]).dt.strftime("%Y-%m")
    cls = {(d, c): k for d, c, k in cat_map}
    m["cost_class"] = [cls[(d, c)] for d, c in zip(m["direction"], m["category"])]
    b = bases(s)

    first_p, last_p = min(s["period"].min(), m["period"].min()), max(s["period"].max(), m["period"].max())
    periods = [str(p) for p in pd.period_range(first_p, last_p, freq="M")]

    s["cogs_row"] = s["quantity"] * s["unit_cost"]
    g = s.groupby("period").agg(revenue=("amount", "sum"), units_sold=("quantity", "sum"),
                                rows=("amount", "size"), cogs_sales=("cogs_row", "sum"))
    if b["sales_count_basis"] == "order_id":   # различные order_id + строки без номера (каждая отдельно)
        has = s["order_id"].notna()
        g["sales_count"] = (s[has].groupby("period")["order_id"].nunique().reindex(g.index).fillna(0)
                            + s[~has].groupby("period").size().reindex(g.index).fillna(0))
    else:
        g["sales_count"] = g["rows"]
    g = g.drop(columns="rows")
    piv = m.pivot_table(index="period", columns=["direction", "cost_class"], values="amount",
                        aggfunc="sum", fill_value=0.0)
    piv.columns = [f"{d}_{c}" for d, c in piv.columns]
    df = g.reindex(periods).fillna(0.0).join(piv.reindex(periods).fillna(0.0))
    for col in ["out_cogs", "out_opex", "out_tax", "out_capex", "out_financing", "in_revenue",
                "in_financing", "in_other_income"]:
        if col not in df:
            df[col] = 0.0
    rev = df["revenue"]
    pos = rev > 0
    df["cogs"] = df["cogs_sales"] if b["cogs_basis"] == "unit_cost" else df["out_cogs"]
    df["gross_profit"] = rev - df["cogs"]
    df["gross_margin_pct"] = _div(df["gross_profit"] * 100, rev, pos)
    df["opex"] = df["out_opex"]
    df["tax"] = df["out_tax"]
    df["profit"] = rev - df["cogs"] - df["opex"] - df["tax"]
    df["profit_margin_pct"] = _div(df["profit"] * 100, rev, pos)
    df["cost_to_revenue_pct"] = _div((df["cogs"] + df["opex"] + df["tax"]) * 100, rev, pos)
    df["cogs_share_pct"] = _div(df["cogs"] * 100, rev, pos)
    df["fixed_cost_share_pct"] = _fixed_cost_share(m, periods, rev)

    out_cols = sorted(c for c in df.columns if c.startswith("out_"))
    in_cols = sorted(c for c in df.columns if c.startswith("in_"))
    df["cash_in"] = df[in_cols].sum(axis=1)
    df["cash_out"] = df[out_cols].sum(axis=1)
    df["net_cash_flow"] = df["cash_in"] - df["cash_out"]
    if opening is None:
        df["cash_balance"] = np.nan
        df["months_of_cash"] = np.nan
    else:
        df["cash_balance"] = opening + df["net_cash_flow"].cumsum()
        op_out = (df["out_cogs"] + df["out_opex"] + df["out_tax"]).rolling(3, min_periods=1).mean()
        moc = _div(df["cash_balance"], op_out, op_out != 0)
        df["months_of_cash"] = np.where(df["cash_balance"] < 0, 0.0, moc)

    roll = rev.rolling(12, min_periods=6)
    df["revenue_volatility_pct"] = _div(roll.std(ddof=1) * 100, roll.mean(), roll.mean() > 0)
    df["avg_check"] = _div(rev, df["sales_count"], df["sales_count"] > 0)
    df["top_product_share_pct"] = _top_share(s, "product", periods, rev)
    df["top_channel_share_pct"] = _top_share(s, "channel", periods, rev)

    if b["has_customer"]:
        cm = _customer_metrics(s, periods)
        for k in cm.columns:
            df[k] = cm[k]
        df["top_customer_share_pct"] = _top_share(s, "customer", periods, rev, 1)
        df["top3_customer_share_pct"] = _top_share(s, "customer", periods, rev, 3)
    else:
        for k in CUSTOMER_KEYS:
            df[k] = np.nan

    cg = m[(m["direction"] == "out") & (m["cost_class"] == "cogs")]
    tot = cg.groupby("period")["amount"].sum().reindex(periods)
    named = cg[cg["counterparty"].notna()]
    if len(named):
        top = named.groupby(["period", "counterparty"])["amount"].sum().groupby(level=0).max().reindex(periods)
        df["top_supplier_share_pct"] = _div(top * 100, tot, tot > 0)
    else:
        df["top_supplier_share_pct"] = np.nan

    df.index.name = "period"
    return df[KEYS + in_cols + out_cols].round(4)


def member_deltas(sales: pd.DataFrame, money: pd.DataFrame, problem_type: str, dimension: str,
                  period: str, baseline: str, product_supplier: dict | None = None,
                  cat_map: list | None = None) -> pd.DataFrame:
    """Изменение показателя по участникам разреза между периодом и базой."""
    s = sales.copy()
    s["period"] = pd.to_datetime(s["date"]).dt.strftime("%Y-%m")
    m = money.copy()
    m["period"] = pd.to_datetime(m["date"]).dt.strftime("%Y-%m")
    if cat_map:
        cls = {(d, c): k for d, c, k in cat_map}
        m["cost_class"] = [cls[(d, c)] for d, c in zip(m["direction"], m["category"])]

    if dimension in ("product", "customer", "channel"):
        if problem_type == "profit_drop":
            s["val"] = s["amount"] - s["quantity"] * s["unit_cost"].fillna(0)
        else:
            s["val"] = s["amount"]
        src, key = s, dimension
    else:
        key = dimension
        if problem_type == "cash_gap":
            src = m[m["direction"] == "in"].copy()
        elif problem_type == "profit_drop":
            src = m[(m["direction"] == "out") & (m["cost_class"] == "cogs")].copy()
        else:  # cost_growth: операционные расходы
            src = m[(m["direction"] == "out") & (m["cost_class"] == "opex")].copy()
        src["val"] = src["amount"]
        src[key] = src[key].fillna("(не указан)")
    a = src[src["period"] == period].groupby(key)["val"].sum()
    b = src[src["period"] == baseline].groupby(key)["val"].sum()
    d = pd.DataFrame({"value": a, "baseline_value": b}).fillna(0.0)
    d["contribution_abs"] = d["value"] - d["baseline_value"]
    total = d["contribution_abs"].sum()
    d["share_pct"] = d["contribution_abs"] / total * 100 if total else np.nan
    # «худший» участник: рост для расходов, падение для выручки, прибыли и поступлений
    worse_is_up = problem_type == "cost_growth" or (problem_type == "profit_drop"
                                                     and dimension in ("category", "counterparty"))
    d = d.sort_values("contribution_abs", ascending=not worse_is_up)
    d.attrs["worse_is_up"] = worse_is_up
    return d.round(2)
