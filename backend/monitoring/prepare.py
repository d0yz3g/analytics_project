"""Приведение входа к виду, с которым работает мониторинг.

Вход мониторинга: очищенные строки SaleRow и MoneyRow (контракты v1.2.4) и Company.
Импорт (чужая часть) уже проверил файлы; здесь только защитная проверка, без «починки»:
строка, нарушающая контракт, отбрасывается и попадает в счётчик data_quality.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

SALE_COLS = ("date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id")
MONEY_COLS = ("date", "amount", "direction", "category", "counterparty", "cost_class")
IN_CLASSES = frozenset({"revenue", "other_income", "financing"})
OUT_CLASSES = frozenset({"cogs", "opex", "tax", "capex", "financing"})
DEFAULT_CLASS = {"in": "revenue", "out": "opex"}  # правило контракта v1.0, изменение №3
# Источник себестоимости (решение автора, общее для Ч7 и Ч8, backend/diagnosis/data.py):
# Σ quantity·unit_cost по SaleRow, если unit_cost заполнен у >= 95 % строк продаж компании,
# иначе Σ MoneyRow out с cost_class = cogs. Выбирается один раз на компанию, не по месяцам.
UC_COVERAGE = 0.95
# Способ счёта продаж (R18, решение автора от 2026-12-04, общее для Ч7 и Ч8): число различных
# order_id за месяц плюс строки без order_id, если order_id заполнен у >= 95 % строк продаж
# компании; иначе число строк SaleRow за месяц (возвраты включены). Выбирается один раз на компанию.
ORDER_ID_COVERAGE = 0.95


@dataclass(frozen=True)
class Company:
    """Часть контракта Company, нужная мониторингу."""
    currency: str
    opening_balance: float | None = None
    opening_balance_date: str | None = None  # YYYY-MM-DD
    company_id: str | None = None

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Company":
        ob = d.get("opening_balance")
        return cls(currency=str(d.get("currency", "")),
                   opening_balance=None if ob is None else float(ob),
                   opening_balance_date=d.get("opening_balance_date"),
                   company_id=d.get("company_id"))


@dataclass
class DataQuality:
    sales_rows_in: int = 0
    sales_rows_used: int = 0
    money_rows_in: int = 0
    money_rows_used: int = 0
    money_rows_default_class: int = 0
    cogs_source: str | None = None      # "unit_cost" | "money"
    unit_cost_coverage: float | None = None
    sales_count_source: str | None = None   # "order_id" | "rows"
    order_id_coverage: float | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"sales_rows_in": self.sales_rows_in, "sales_rows_used": self.sales_rows_used,
                "money_rows_in": self.money_rows_in, "money_rows_used": self.money_rows_used,
                "money_rows_default_class": self.money_rows_default_class,
                "cogs_source": self.cogs_source, "unit_cost_coverage": self.unit_cost_coverage,
                "sales_count_source": self.sales_count_source, "order_id_coverage": self.order_id_coverage,
                "notes": list(self.notes)}


def _frame(rows: pd.DataFrame | Iterable[Mapping[str, Any]] | None, cols: tuple[str, ...]) -> pd.DataFrame:
    if rows is None:
        df = pd.DataFrame(columns=list(cols))
    elif isinstance(rows, pd.DataFrame):
        df = rows.copy()
    else:
        df = pd.DataFrame(list(rows))
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df[list(cols)]


def _clean_text(s: pd.Series) -> pd.Series:
    s = s.astype("object").where(s.notna(), None)
    s = s.map(lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v).strip())
    return s.map(lambda v: None if v == "" else v)


def prepare_sales(rows, dq: DataQuality) -> pd.DataFrame:
    df = _frame(rows, SALE_COLS)
    dq.sales_rows_in = len(df)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    for c in ("quantity", "amount", "unit_cost"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("product", "customer", "channel", "order_id"):
        df[c] = _clean_text(df[c])
    ok = df["date"].notna() & df["amount"].notna() & df["quantity"].notna() & df["product"].notna()
    dropped = int((~ok).sum())
    if dropped:
        dq.notes.append(f"Отброшено строк продаж, не соответствующих контракту SaleRow: {dropped}")
    df = df[ok].copy()
    df["period"] = df["date"].dt.strftime("%Y-%m")
    dq.sales_rows_used = len(df)
    return df.reset_index(drop=True)


def prepare_money(rows, dq: DataQuality, category_map: Mapping[tuple[str, str], str] | None = None) -> pd.DataFrame:
    df = _frame(rows, MONEY_COLS)
    dq.money_rows_in = len(df)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    for c in ("direction", "category", "counterparty", "cost_class"):
        df[c] = _clean_text(df[c])
    ok = (df["date"].notna() & df["amount"].notna() & (df["amount"] > 0)
          & df["direction"].isin(["in", "out"]) & df["category"].notna())
    dropped = int((~ok).sum())
    if dropped:
        dq.notes.append(f"Отброшено денежных строк, не соответствующих контракту MoneyRow: {dropped}")
    df = df[ok].copy()
    # cost_class ставит импорт; если его нет, применяем category_map, затем значения по умолчанию
    missing = df["cost_class"].isna()
    if category_map and missing.any():
        mapped = [category_map.get((d, c)) for d, c in zip(df.loc[missing, "direction"], df.loc[missing, "category"])]
        df.loc[missing, "cost_class"] = mapped
        missing = df["cost_class"].isna()
    if missing.any():
        df.loc[missing, "cost_class"] = df.loc[missing, "direction"].map(DEFAULT_CLASS)
        dq.money_rows_default_class = int(missing.sum())
        dq.notes.append(f"Класс по умолчанию (in→revenue, out→opex) назначен строкам: {int(missing.sum())}")
    valid_cls = ((df["direction"] == "in") & df["cost_class"].isin(IN_CLASSES)) | \
                ((df["direction"] == "out") & df["cost_class"].isin(OUT_CLASSES))
    bad = int((~valid_cls).sum())
    if bad:
        dq.notes.append(f"Отброшено денежных строк с недопустимым cost_class: {bad}")
        df = df[valid_cls].copy()
    df["period"] = df["date"].dt.strftime("%Y-%m")
    dq.money_rows_used = len(df)
    return df.reset_index(drop=True)


def choose_cogs_source(sales: pd.DataFrame, dq: DataQuality | None = None) -> str:
    """Один источник себестоимости на компанию: "unit_cost" или "money".
    Доля считается по всем принятым строкам продаж (возвраты включены), как в Ч8."""
    share = float(sales["unit_cost"].notna().mean()) if len(sales) else 0.0
    source = "unit_cost" if share >= UC_COVERAGE else "money"
    if dq is not None:
        dq.cogs_source = source
        dq.unit_cost_coverage = round(share, 4)
        if source == "unit_cost":
            dq.notes.append(f"Себестоимость (cogs): Σ quantity·unit_cost по продажам; unit_cost заполнен "
                            f"у {share * 100:.1f} % строк (порог {UC_COVERAGE * 100:.0f} %)")
        else:
            dq.notes.append(f"Себестоимость (cogs): платежи MoneyRow out с cost_class = cogs; unit_cost "
                            f"заполнен у {share * 100:.1f} % строк продаж (порог {UC_COVERAGE * 100:.0f} %)")
    return source


def choose_sales_count_source(sales: pd.DataFrame, dq: DataQuality | None = None) -> str:
    """Один способ счёта продаж на компанию (R18): "order_id" или "rows".
    Доля заполненного order_id считается по всем принятым строкам продаж (возвраты включены).
    Публичная функция: Ч8 импортирует её вместе с choose_cogs_source и sales_count_by_period."""
    col = sales["order_id"] if "order_id" in sales.columns else pd.Series(dtype=object)
    share = float(col.notna().mean()) if len(sales) else 0.0
    source = "order_id" if share >= ORDER_ID_COVERAGE else "rows"
    if dq is not None:
        dq.sales_count_source = source
        dq.order_id_coverage = round(share, 4)
        if source == "order_id":
            dq.notes.append(f"Число продаж (sales_count): различные order_id за месяц плюс строки без order_id; "
                            f"order_id заполнен у {share * 100:.1f} % строк (порог {ORDER_ID_COVERAGE * 100:.0f} %)")
        else:
            dq.notes.append(f"Число продаж (sales_count): число строк продаж за месяц; order_id заполнен "
                            f"у {share * 100:.1f} % строк (порог {ORDER_ID_COVERAGE * 100:.0f} %)")
    return source


def sales_count_by_period(sales: pd.DataFrame, periods: list[str], source: str | None = None) -> pd.Series:
    """sales_count по месяцам по R18. source: результат choose_sales_count_source (None — выбрать здесь).
    sales должен быть результатом prepare_sales (столбцы period и order_id).
    При "order_id": число различных непустых order_id за месяц + число строк без order_id
    (такая строка считается отдельной продажей). Месяц без строк даёт 0."""
    source = source or choose_sales_count_source(sales)
    g = sales.groupby("period")
    if source == "order_id":
        distinct = g["order_id"].nunique()            # nunique не считает пустые
        no_id = sales["order_id"].isna().groupby(sales["period"]).sum()
        cnt = distinct.add(no_id, fill_value=0)
    elif source == "rows":
        cnt = g.size()
    else:
        raise ValueError(f"неизвестный способ счёта продаж: {source}")
    return cnt.reindex(periods, fill_value=0).astype(float)


# ---------- периоды ----------

def period_range(first: str, last: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(first, last, freq="M")]


def shift_period(period: str, months: int) -> str:
    return (pd.Period(period, freq="M") + months).strftime("%Y-%m")


def complete_periods(sales: pd.DataFrame, money: pd.DataFrame, periods: list[str],
                     tolerance_days: int = 2) -> list[str]:
    """Последний месяц считается неполным, если данные обрываются раньше его конца
    больше чем на tolerance_days дней [допущение]. Неполный месяц не участвует в
    поиске аномалий и обучении прогноза, но показатели по нему считаются."""
    if not periods:
        return []
    dates = pd.concat([sales["date"], money["date"]]) if len(money) else sales["date"]
    if dates.empty:
        return periods
    last = dates.max()
    y, m = int(periods[-1][:4]), int(periods[-1][5:7])
    month_end = pd.Timestamp(y, m, calendar.monthrange(y, m)[1])
    if (month_end - last).days > tolerance_days:
        return periods[:-1]
    return periods
