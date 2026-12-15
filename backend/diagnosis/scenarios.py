"""Четыре сценария диагностики. Каждый возвращает ScenarioResult: заголовок, разложение,
горячие точки, ожидание с учётом сезонности, статус и словарь фактов для гипотез.

Формулы (Δ = период − база):
sales_drop  Δвыручки = объём + цена + структура:
            объём = (Q₁ − Q₀)·P̄₀, P̄₀ = R₀/Q₀;  цена (factor avg_check) = Σ q₁ᵢ(p₁ᵢ − p₀ᵢ)
            по товарам, проданным в обоих месяцах;  структура (mix) = остаток.
profit_drop Δприбыли = Δвыручки − Δсебестоимости − Δopex − Δналогов (факторы revenue, cogs, opex, tax; R4).
cash_gap    заголовок: остаток денег; разложение: изменение чистого потока окна W против окна
            базы: притоки + обычные оттоки + крупные и разовые платежи (capex, financing,
            превышение статьи над 2×медианой за 12 мес).  W = (база, период]; при базе
            «прошлый месяц» сравниваются два месяца.
cost_growth Δopex = выручка + рост статей: часть «выручка» = Σ βᵢ·базаᵢ·(R₁/R₀ − 1),
            βᵢ — эластичность статьи к выручке по истории (0 для постоянных статей).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import DiagnosisConfig
from .data import DiagnosisData, count_sales, shift_period
from .hotspots import MemberDelta, coverage, member_deltas, order_dimensions, pick
from .profile_ctx import BASE_DIMENSIONS, COST_KEYWORDS, ProfileContext, classify
from .seasonal import MAD_K, Expectation, fit, series_fit

WORSE_UP = {"sales_drop": False, "profit_drop": False, "cash_gap": False, "cost_growth": True}
# R17: что означает contribution_abs горячей точки (тип проблемы, разрез) -> measure.
# profit_drop: товары, клиенты и каналы считаются по валовой прибыли, статьи и поставщики — по выплатам.
HOT_SPOT_MEASURE: dict[tuple[str, str], str] = {
    **{("sales_drop", d): "revenue" for d in ("product", "customer", "channel", "category", "counterparty")},
    ("profit_drop", "product"): "gross_profit", ("profit_drop", "customer"): "gross_profit",
    ("profit_drop", "channel"): "gross_profit",
    ("profit_drop", "category"): "cost", ("profit_drop", "counterparty"): "cost",
    ("cash_gap", "customer"): "unpaid", ("cash_gap", "counterparty"): "inflow", ("cash_gap", "category"): "cost",
    ("cost_growth", "category"): "cost", ("cost_growth", "counterparty"): "cost",
}


def measure_for(problem_type: str, dimension: str) -> str:
    try:
        return HOT_SPOT_MEASURE[(problem_type, dimension)]
    except KeyError:
        raise ValueError(f"R17: для {problem_type} разрез {dimension} не предусмотрен") from None


@dataclass
class ScenarioResult:
    problem_type: str
    metric: str
    base: float
    actual: float
    decomposition: list[dict]
    hot_spots: list[MemberDelta]
    expectation: Expectation | None
    flat_expectation: Expectation | None
    status: str = "not_significant"
    severity: str | None = None
    facts: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    all_deltas: dict[str, list[MemberDelta]] = field(default_factory=dict)

    @property
    def change_abs(self) -> float:
        return self.actual - self.base

    @property
    def change_pct(self) -> float | None:
        return None if self.base == 0 else (self.actual - self.base) / abs(self.base) * 100


# ----------------------------------------------------------------- общие помощники
def _pct(a: float, b: float) -> float | None:
    return None if not b else (a - b) / abs(b) * 100


def _decomp(items: list[tuple[str, float]], total: float) -> list[dict]:
    """R4 (в): contribution_pct = contribution_abs / decomposition_target × 100 по округлённым числам,
    как их видит потребитель; при decomposition_target = 0 — null."""
    t = round(total, 2)
    return [{"factor": f, "contribution_abs": round(v, 2),
             "contribution_pct": None if not t else round(round(v, 2) / t * 100, 2)} for f, v in items]


def _member_adjust(df: pd.DataFrame, key: str, value: str, p: str, b: str, kind: str,
                   total_factor: float, cfg: DiagnosisConfig) -> dict[str, float]:
    """Ожидаемое «нормальное» изменение участника: база × (коэффициент − 1).
    Коэффициент участника — тот же переход год назад (для prev_period), иначе общий."""
    if not cfg.use_seasonality:
        return {}
    d = df[[key, value, "period"]].copy()
    d[key] = d[key].fillna("(не указан)")
    base = d[d["period"] == b].groupby(key)[value].sum()
    out = {}
    if kind == "prev_period":
        lp = d[d["period"] == shift_period(p, -12)].groupby(key)[value].sum()
        lb = d[d["period"] == shift_period(b, -12)].groupby(key)[value].sum()
        tot_b = base.abs().sum()
        for m, v in base.items():
            a, c = lp.get(m), lb.get(m)
            if a is not None and c is not None and a > 0 and c > 0 and abs(v) >= 0.01 * tot_b:
                r = min(max(a / c, cfg.member_ratio_clip[0]), cfg.member_ratio_clip[1])
            else:
                r = total_factor
            out[m] = v * (r - 1)
    else:
        for m, v in base.items():
            out[m] = v * (total_factor - 1)
    return out


def _total_factor(e: Expectation | None) -> float:
    if e is None or e.scale != "log" or not e.base or e.base <= 0:
        return 1.0
    return e.expected / e.base


def _assess(res: ScenarioResult, data: DiagnosisData, b: str, cfg: DiagnosisConfig,
            materiality_ok) -> None:
    worse_up = WORSE_UP[res.problem_type]
    sign = 1 if worse_up else -1
    if res.change_abs * sign <= 0:
        res.status = "no_deterioration"
        return
    e, f = res.expectation, res.flat_expectation

    if e is None or e.z is None:
        res.status = "insufficient_history"   # σ не оценить: вердикта нет, разложение и точки есть
        return
    zf, mf = (1.0, 1.0) if e.seasonal_reference else (cfg.first_year_z_factor, cfg.first_year_mat_factor)

    def sig(x: Expectation | None):
        if x is None or x.z is None:
            return False
        return x.z * sign >= cfg.z_threshold * zf and materiality_ok(x, mf)

    s_main = sig(e)
    if s_main:
        res.status = "confirmed"
        z = abs(e.z) if e.z is not None else None
        res.severity = "high" if z is None or z >= 5 else ("medium" if z >= 4 else "low")
        return
    if e is not None and not e.is_flat and sig(f):
        res.status = "expected_change"
        return
    res.status = "not_significant"


def _rel_materiality(cfg, pct: float | None = None):
    thr = cfg.materiality_pct if pct is None else pct

    def ok(x: Expectation, k: float) -> bool:
        p = x.dev_pct
        return p is not None and abs(p) >= thr * k
    return ok


def _hot(res: ScenarioResult, deltas: dict[str, list[MemberDelta]], worse_up, cfg, total: float,
         priority: set[str] | None = None) -> None:
    res.all_deltas = deltas
    wu = {d: (worse_up(d) if callable(worse_up) else worse_up) for d in deltas}
    res.hot_spots, scores = order_dimensions(deltas, wu, total, cfg.top_k_per_dimension, priority,
                                             BASE_DIMENSIONS[res.problem_type])
    res.facts.setdefault("dimension_scores", {d: round(v, 4) for d, v in scores.items()})


def _dims(data_df: pd.DataFrame, dims: list[str], weight: str, cfg, notes: list[str],
          allowed: tuple[str, ...]) -> list[str]:
    out = []
    for d in dims:
        if d not in allowed:
            continue
        if coverage(data_df, d, weight) < cfg.min_dimension_coverage:
            notes.append(f"Разрез «{d}» не построен: поле заполнено меньше чем у "
                         f"{cfg.min_dimension_coverage * 100:.0f} % суммы")
            continue
        out.append(d)
    return out


# ----------------------------------------------------------------- клиенты
def first_purchase(data: DiagnosisData) -> pd.Series:
    """Месяц первой покупки клиента (кешируется в data)."""
    fp = getattr(data, "_first_purchase", None)
    if fp is None:
        s = data.sales[data.sales["customer"].notna() & (data.sales["amount"] > 0)]
        fp = s.sort_values("period").drop_duplicates("customer").set_index("customer")["period"]
        data._first_purchase = fp
    return fp


def customer_facts(data: DiagnosisData, p: str, b: str, cfg: DiagnosisConfig) -> dict:
    sales = data.sales
    s = sales[sales["customer"].notna() & (sales["amount"] > 0)]
    if s.empty:
        return {"available": False}
    prev = [shift_period(p, -k) for k in range(1, cfg.regular_months + 1)]
    win = s[s["period"].isin(prev + [p, b])]
    rev = win.groupby(["customer", "period"])["amount"].sum()
    by_c = rev.unstack(fill_value=0.0)
    for c in prev + [p, b]:
        if c not in by_c.columns:
            by_c[c] = 0.0
    hits = (by_c[prev] > 0).sum(axis=1)
    in_p = by_c[p] > 0
    regular_lost = by_c[(hits >= cfg.regular_min_hits) & ~in_p]
    base_tot = by_c[b].sum()
    lost_b = by_c[(by_c[b] > 0) & ~in_p]
    key_lost = lost_b[lost_b[b] / base_tot * 100 >= cfg.key_customer_share_pct] if base_tot > 0 else lost_b.iloc[0:0]
    first = first_purchase(data)
    first = first[first.isin(prev + [p])]
    new_p = int((first == p).sum())
    new_prev = [int((first == q).sum()) for q in prev]
    active_p, active_b = int(in_p.sum()), int((by_c[b] > 0).sum())
    return {
        "available": True,
        "active_p": active_p, "active_b": active_b,
        "regular_lost_count": int(len(regular_lost)),
        "regular_lost_revenue": float(regular_lost[prev].mean(axis=1).sum()),
        "lost_in_base_count": int(len(lost_b)), "lost_in_base_revenue": float(lost_b[b].sum()),
        "key_lost": [{"customer": str(c), "base": float(v), "share_pct": float(v / base_tot * 100)}
                     for c, v in key_lost[b].sort_values(ascending=False).items()],
        "new_p": new_p, "new_prev_avg": float(np.mean(new_prev)) if new_prev else 0.0,
    }


# ----------------------------------------------------------------- sales_drop
def run_sales_drop(data: DiagnosisData, p: str, b: str, kind: str, ctx: ProfileContext,
                   cfg: DiagnosisConfig) -> ScenarioResult:
    m = data.monthly
    s = data.sales
    sp, sb = s[s["period"] == p], s[s["period"] == b]
    R1, R0 = float(sp["amount"].sum()), float(sb["amount"].sum())
    Q1, Q0 = float(sp["quantity"].sum()), float(sb["quantity"].sum())
    g1 = sp.groupby("product")[["amount", "quantity"]].sum()
    g0 = sb.groupby("product")[["amount", "quantity"]].sum()
    t = g1.join(g0, how="outer", lsuffix="1", rsuffix="0").fillna(0.0)
    ok0 = (t["quantity0"] > 0) & (t["amount0"] > 0)
    ok1 = (t["quantity1"] > 0) & (t["amount1"] > 0)
    t["p0"] = np.where(ok0, t["amount0"] / t["quantity0"].where(ok0, 1), np.nan)
    t["p1"] = np.where(ok1, t["amount1"] / t["quantity1"].where(ok1, 1), np.nan)
    both = ok0 & ok1
    price = float((t.loc[both, "quantity1"] * (t.loc[both, "p1"] - t.loc[both, "p0"])).sum())
    P0 = R0 / Q0 if Q0 > 0 else 0.0
    volume = (Q1 - Q0) * P0
    delta = R1 - R0
    mix = delta - volume - price
    res = ScenarioResult("sales_drop", "revenue", R0, R1,
                         _decomp([("volume", volume), ("avg_check", price), ("mix", mix)], delta),
                         [], None, None)
    ft = series_fit(m["revenue"], p, b, kind, "auto", cfg.use_seasonality, cfg.min_residuals, cfg.min_sigma_rel)
    res.expectation, res.flat_expectation = ft if ft else (None, None)
    _assess(res, data, b, cfg, _rel_materiality(cfg))

    # цена и «премиальность»: доля дорогих товаров (цена выше взвешенной медианы базы)
    r1_bp = float((t.loc[ok0, "quantity1"] * t.loc[ok0, "p0"]).sum())
    prem_share_b = prem_share_p = None
    if ok0.sum() >= 3:
        tb = t[ok0].sort_values("p0")
        cum = tb["amount0"].cumsum() / tb["amount0"].sum()
        med_price = float(tb["p0"][cum >= 0.5].iloc[0])
        prem = tb.index[tb["p0"] > med_price]
        prem_share_b = float(t.loc[prem, "amount0"].sum() / R0 * 100) if R0 else None
        prem_share_p = float((t.loc[prem, "quantity1"] * t.loc[prem, "p0"]).sum() / r1_bp * 100) if r1_bp else None
    # пропавшие товары: продавались каждый из 3 месяцев до периода, в периоде нет продаж
    prev3 = [shift_period(p, -k) for k in (1, 2, 3)]
    pp = s[s["period"].isin(prev3)].groupby(["product", "period"])["amount"].sum().unstack(fill_value=0)
    absent = []
    if len(pp.columns) == 3:
        reg = pp[(pp > 0).all(axis=1)].index
        for prod in reg:
            a1 = float(t["amount1"].get(prod, 0.0))
            a0 = float(t["amount0"].get(prod, 0.0))
            if a1 <= 0 and R0 and a0 / R0 >= 0.02:
                absent.append({"product": str(prod), "base": a0, "share_pct": a0 / R0 * 100})

    dims = _dims(pd.concat([sp, sb]), ctx.dimensions("sales_drop"), "amount", cfg, res.notes,
                 ("product", "channel", "customer"))
    tf = _total_factor(res.expectation)
    deltas = {d: member_deltas(s, d, "amount", p, b, d, False,
                               _member_adjust(s, d, "amount", p, b, kind, tf, cfg)) for d in dims}
    res.facts = {}
    _hot(res, deltas, False, cfg, delta)
    cust = customer_facts(data, p, b, cfg) if "customer" in dims else {"available": False}
    N1, N0 = count_sales(sp, data.sales_count_source), count_sales(sb, data.sales_count_source)   # R18
    res.facts.update({
        "R1": R1, "R0": R0, "Q1": Q1, "Q0": Q0, "N1": N1, "N0": N0, "sales_count_source": data.sales_count_source,
        "AC1": R1 / N1 if N1 else None, "AC0": R0 / N0 if N0 else None,
        "volume": volume, "price": price, "mix": mix, "delta": delta,
        "price_pct": price / r1_bp * 100 if r1_bp else None,
        "units_pct": _pct(Q1, Q0), "checks_pct": _pct(N1, N0),
        "premium_share_b": prem_share_b, "premium_share_p": prem_share_p,
        "absent_products": absent, "customers": cust,
    })
    return res


# ----------------------------------------------------------------- profit_drop
def run_profit_drop(data: DiagnosisData, p: str, b: str, kind: str, ctx: ProfileContext,
                    cfg: DiagnosisConfig) -> ScenarioResult:
    m = data.monthly
    r = lambda k, q: float(m.loc[q, k])
    dR, dC = r("revenue", p) - r("revenue", b), r("cogs", p) - r("cogs", b)
    dO, dT = r("opex", p) - r("opex", b), r("tax", p) - r("tax", b)
    P1, P0 = r("profit", p), r("profit", b)
    res = ScenarioResult("profit_drop", "profit", P0, P1,
                         _decomp([("revenue", dR), ("cogs", -dC), ("opex", -dO), ("tax", -dT)], P1 - P0), [], None, None)
    ft = series_fit(m["profit"], p, b, kind, "diff", cfg.use_seasonality, cfg.min_residuals, cfg.min_sigma_rel)
    res.expectation, res.flat_expectation = ft if ft else (None, None)
    rev_b = r("revenue", b)

    def mat(x: Expectation, k: float) -> bool:
        dev = abs(x.dev_abs)
        return (dev >= cfg.profit_materiality_rev_pct / 100 * abs(rev_b) * k
                and dev >= cfg.materiality_pct / 100 * max(abs(x.expected), 1e-9) * k)
    _assess(res, data, b, cfg, mat)

    s = data.sales.copy()
    uc = data.cogs_source == "unit_cost"
    s["gp"] = s["amount"] - s["quantity"] * s["unit_cost"].fillna(0) if uc else s["amount"]
    sp, sb = s[s["period"] == p], s[s["period"] == b]
    uc_effect, uc_products = None, []
    if uc:
        g1 = sp.groupby("product").agg(q=("quantity", "sum"), c=("unit_cost", lambda x: 0), )
        c1 = (sp["quantity"] * sp["unit_cost"]).groupby(sp["product"]).sum()
        c0 = (sb["quantity"] * sb["unit_cost"]).groupby(sb["product"]).sum()
        q1, q0 = sp.groupby("product")["quantity"].sum(), sb.groupby("product")["quantity"].sum()
        both = q1.index.intersection(q0.index)
        both = [x for x in both if q1[x] > 0 and q0[x] > 0]
        u1 = c1[both] / q1[both]
        u0 = c0[both] / q0[both]
        eff = q1[both] * (u1 - u0)
        uc_effect = float(eff.sum())
        ch = ((u1 / u0 - 1) * 100).sort_values(ascending=False)
        uc_products = [{"product": str(k), "change_pct": float(v), "effect": float(eff[k])}
                       for k, v in ch.items() if v >= 3.0][:10]
    # цена за единицу при той же структуре
    q1, q0 = sp.groupby("product")["quantity"].sum(), sb.groupby("product")["quantity"].sum()
    a1, a0 = sp.groupby("product")["amount"].sum(), sb.groupby("product")["amount"].sum()
    both = [x for x in q1.index.intersection(q0.index) if q1[x] > 0 and q0[x] > 0 and a0[x] > 0]
    price = float((q1[both] * (a1[both] / q1[both] - a0[both] / q0[both])).sum()) if both else 0.0

    mo = data.money
    cats = mo[(mo["direction"] == "out") & mo["cost_class"].isin(["opex", "tax"] + ([] if uc else ["cogs"]))]
    sup = mo[(mo["direction"] == "out") & (mo["cost_class"] == "cogs")]
    if sup.empty:
        sup = mo[(mo["direction"] == "out") & (mo["cost_class"] == "opex")]
    dims = []
    for d in ctx.dimensions("profit_drop"):
        if d == "product":
            dims += _dims(pd.concat([sp, sb]), [d], "amount", cfg, res.notes, ("product",))
        elif d in ("customer", "channel"):
            dims += _dims(pd.concat([sp, sb]), [d], "amount", cfg, res.notes, ("customer", "channel"))
        elif d == "category" and not cats.empty:
            dims.append(d)
        elif d == "counterparty":
            dims += _dims(sup[sup["period"].isin([p, b])], [d], "amount", cfg, res.notes, ("counterparty",))
    fr = series_fit(m["revenue"], p, b, kind, "auto", cfg.use_seasonality, cfg.min_residuals, cfg.min_sigma_rel)
    tf_rev = _total_factor(fr[0] if fr else None)
    deltas = {}
    for d in dims:
        if d in ("product", "customer", "channel"):
            deltas[d] = member_deltas(s, d, "gp", p, b, d, False, _member_adjust(s, d, "gp", p, b, kind, tf_rev, cfg))
        elif d == "category":
            deltas[d] = member_deltas(cats, "category", "amount", p, b, d, True,
                                      _member_adjust(cats, "category", "amount", p, b, kind, tf_rev, cfg))
        else:
            deltas[d] = member_deltas(sup, "counterparty", "amount", p, b, d, True,
                                      _member_adjust(sup, "counterparty", "amount", p, b, kind, tf_rev, cfg))
    # для прибыли ухудшение разных разрезов направлено по-разному
    res.facts = {}
    _hot(res, deltas, lambda d: d in ("category", "counterparty"), cfg, P1 - P0)
    gm = lambda q: m.loc[q, "gross_margin_pct"]
    sup_growth = deltas.get("counterparty", [])
    res.facts.update({
        "dR": dR, "dC": dC, "dO": dO, "dT": dT, "delta": P1 - P0, "R0": rev_b, "R1": r("revenue", p),
        "C0": r("cogs", b), "C1": r("cogs", p), "O0": r("opex", b), "O1": r("opex", p),
        "T0": r("tax", b), "T1": r("tax", p),
        "gm0": float(gm(b)) if pd.notna(gm(b)) else None, "gm1": float(gm(p)) if pd.notna(gm(p)) else None,
        "uc_effect": uc_effect, "uc_products": uc_products, "price_effect": price,
        "cogs_source": data.cogs_source,
        "top_supplier": sup_growth[0].to_dict() if sup_growth and sup_growth[0].contribution > 0 else None,
        "supplier_growth_total": float(sum(x.contribution for x in sup_growth)),
        "top_category": (deltas.get("category") or [None])[0].to_dict() if deltas.get("category") else None,
    })
    return res


# ----------------------------------------------------------------- cash_gap
def _large_payments(data: DiagnosisData, cfg: DiagnosisConfig) -> pd.Series:
    key = (cfg.large_payment_factor, cfg.large_payment_history)
    cache = data.__dict__.setdefault("_large_cache", {})
    if key not in cache:
        cache[key] = _large_payments_calc(data, cfg)
    return cache[key]


def _large_payments_calc(data: DiagnosisData, cfg: DiagnosisConfig) -> pd.Series:
    """Крупные и разовые платежи по месяцам: capex + financing (out) + превышение
    месячной суммы статьи над factor × медианой за 12 прошлых месяцев; новая или редкая
    статья (меньше 6 месяцев с платежами) целиком, если она больше 25 % средних выплат."""
    m = data.monthly
    periods = list(m.index)
    mo = data.money
    out = mo[(mo["direction"] == "out") & mo["cost_class"].isin(["cogs", "opex", "tax"])]
    wide = out.pivot_table(index="period", columns="category", values="amount", aggfunc="sum")
    wide = wide.reindex(periods).fillna(0.0)
    avg_out = m["oper_out"].rolling(12, min_periods=1).mean().shift(1)
    excess = pd.Series(0.0, index=periods)
    H = cfg.large_payment_history
    for i in range(6, len(periods)):
        hist = wide.iloc[max(0, i - H):i]
        med = hist.where(hist > 0).median()
        nz = (hist > 0).sum()
        e = 0.0
        for c, v in wide.iloc[i].items():
            if v <= 0:
                continue
            if nz.get(c, 0) >= 6 and med.get(c, 0) > 0:
                e += max(0.0, v - cfg.large_payment_factor * med[c])
            elif pd.notna(avg_out.iloc[i]) and v > 0.25 * avg_out.iloc[i]:
                e += v
        excess.iloc[i] = e
    return m["capex"] + m["financing_out"] + excess


@dataclass
class _CashWindows:
    W: list[str]
    R: list[str]
    inW: float
    inR: float
    regW: float
    regR: float
    lgW: float
    lgR: float
    k: float

    @property
    def activity(self) -> float:   # изменение чистого потока, если бы всё росло вместе с продажами
        return (self.inR - self.regR) * (self.k - 1)

    @property
    def net_W(self) -> float:
        return self.inW - self.regW - self.lgW

    @property
    def net_R(self) -> float:
        return self.inR - self.regR - self.lgR

    @property
    def expected_W(self) -> float:
        return self.net_R + self.activity


def _cash_windows(m: pd.DataFrame, large: pd.Series, p: str, b: str, L: int, use_activity: bool,
                  k_clip=(0.67, 1.5)) -> _CashWindows | None:
    W = [shift_period(p, -k) for k in range(L - 1, -1, -1)]
    R = [shift_period(b, -k) for k in range(L - 1, -1, -1)]
    if any(q not in m.index for q in W + R):
        return None
    S = lambda col, win: float(m.loc[win, col].sum())
    lgW, lgR = float(large.loc[W].sum()), float(large.loc[R].sum())
    k = 1.0
    if use_activity:
        Ls = max(L, 3)   # продажи сравниваются минимум за 3 месяца: месячные счета шумные [допущение]
        Ws = [shift_period(p, -k_) for k_ in range(Ls)]
        Rs = [shift_period(b, -k_) for k_ in range(Ls)]
        if all(q in m.index for q in Ws + Rs):
            sw, sr = S("revenue", Ws), S("revenue", Rs)
            if sr > 0 and sw > 0:
                k = min(max(sw / sr, k_clip[0]), k_clip[1])
    return _CashWindows(W, R, S("cash_in", W), S("cash_in", R), S("cash_out", W) - lgW,
                        S("cash_out", R) - lgR, lgW, lgR, k)


def run_cash_gap(data: DiagnosisData, p: str, b: str, kind: str, ctx: ProfileContext,
                 cfg: DiagnosisConfig) -> ScenarioResult:
    m = data.monthly
    periods = list(m.index)
    has_bal = m["cash_balance"].notna().any()
    metric = "cash_balance" if has_bal else "net_cash_flow"
    L = 1 if kind == "prev_period" else 12
    large = _large_payments(data, cfg)
    use_act = cfg.use_seasonality
    cw = _cash_windows(m, large, p, b, L, use_act)
    if cw is None:   # мало истории для окна в 12 месяцев
        L = 1
        cw = _cash_windows(m, large, p, b, 1, use_act)
    d_in = cw.inW - cw.inR * cw.k
    d_out = -(cw.regW - cw.regR * cw.k)
    d_lg = -(cw.lgW - cw.lgR)
    dev = d_in + d_out + d_lg          # = net_W − expected_W
    res = ScenarioResult("cash_gap", metric, float(m.loc[b, metric]), float(m.loc[p, metric]),
                         _decomp([("inflow", d_in), ("outflow", d_out), ("large_payments", d_lg)], dev),
                         [], None, None)

    lag = 1 if kind == "prev_period" else 12
    cache: dict[str, _CashWindows | None] = {}

    def win(t: str) -> _CashWindows | None:
        if t not in cache:
            cache[t] = _cash_windows(m, large, t, shift_period(t, -lag), L, use_act)
        return cache[t]
    # Окна по 12 месяцев у соседних периодов делят 11 месяцев: тренд (drift) по ним поглощает
    # затяжной разрыв и прячет проблему. Для L = 12 ожидание — только базовое (прошлогоднее окно × k,
    # метод activity:none), поэтому assessment.expected.dev_abs = decomposition_target. Для L = 1 окна
    # не пересекаются, сезонная поправка остаётся.
    trend_ok = cfg.use_seasonality and L == 1
    ft = fit(periods, lambda t: (win(t).net_W if win(t) else None),
             lambda t: (win(t).expected_W if win(t) else None), p, kind, "diff", trend_ok,
             cfg.min_residuals, 0.0, cw.net_R, "activity:" if use_act else "")
    res.expectation, res.flat_expectation = ft
    oper_avg = float(m["oper_out"].loc[[q for q in periods if q <= p]][-3:].mean())
    bal_p = float(m.loc[p, "cash_balance"]) if has_bal else None
    moc = float(m.loc[p, "months_of_cash"]) if has_bal and pd.notna(m.loc[p, "months_of_cash"]) else None

    zf = 1.0 if res.expectation.seasonal_reference else cfg.first_year_z_factor

    def sig(x: Expectation) -> bool:
        worse = x.actual - x.expected
        if worse >= 0 or x.z is None:
            return False
        return -x.z >= cfg.z_threshold * zf and abs(worse) >= cfg.materiality_pct / 100 * oper_avg * L
    low_runway = moc is not None and moc < cfg.cash_runway_months
    if bal_p is not None and bal_p < 0:
        res.status, res.severity = "confirmed", "high"
    elif res.change_abs >= 0 and dev >= 0:
        res.status = "no_deterioration"
    elif res.expectation.z is None:
        res.status = "insufficient_history"
    elif (low_runway or not has_bal) and sig(res.expectation):
        res.status = "confirmed"
        res.severity = "medium" if res.expectation.z is not None and -res.expectation.z >= 4 else "low"
    elif (low_runway or not has_bal) and not res.expectation.is_flat and sig(res.flat_expectation):
        res.status = "expected_change"
    else:
        res.status = "not_significant"

    mo = data.money
    inflow = mo[mo["direction"] == "in"]
    outflow = mo[mo["direction"] == "out"]
    dims = ctx.dimensions("cash_gap")
    deltas: dict[str, list[MemberDelta]] = {}
    if "counterparty" in dims:
        if coverage(inflow[inflow["period"].isin(cw.W + cw.R)], "counterparty", "amount") >= cfg.min_dimension_coverage:
            adj = None
            if use_act:   # ожидаемое изменение плательщика: база × (k − 1)
                base_c = inflow[inflow["period"].isin(cw.R)].groupby(inflow["counterparty"].fillna("(не указан)"))["amount"].sum()
                adj = {c: v * (cw.k - 1) for c, v in base_c.items()}
            deltas["counterparty"] = member_deltas(inflow, "counterparty", "amount", p, b, "counterparty",
                                                   False, adj, cw.W, cw.R)
        else:
            res.notes.append("Разрез «counterparty» по поступлениям не построен: плательщик указан "
                             "меньше чем у половины суммы")
    if "category" in dims:
        base_o = outflow[outflow["period"].isin(cw.R)].groupby("category")["amount"].sum()
        adj = {c: v * (cw.k - 1) for c, v in base_o.items()} if use_act else None
        deltas["category"] = member_deltas(outflow, "category", "amount", p, b, "category", True, adj, cw.W, cw.R)
    recv = receivables(data, p, cfg) if "customer" in dims else None
    if recv is not None:
        if recv["matched_share"] >= 0.3:
            deltas["customer"] = recv["deltas"]
        else:
            recv = None
            res.notes.append("Разрез «customer» (дебиторка) не построен: имена клиентов в продажах и "
                             "плательщиков в деньгах совпадают меньше чем у 30 % поступлений")
    res.facts = {}
    _hot(res, deltas, lambda d: d == "category", cfg, dev)
    S = lambda col, win: float(m.loc[win, col].sum())
    res.facts.update({
        "W": cw.W, "Wr": cw.R, "L": L, "k": cw.k, "activity": cw.activity,
        "inW": cw.inW, "inR": cw.inR, "regW": cw.regW, "regR": cw.regR, "lgW": cw.lgW, "lgR": cw.lgR,
        "d_in": d_in, "d_out": d_out, "d_lg": d_lg, "dev": dev, "net_W": cw.net_W, "net_R": cw.net_R,
        "balance_p": bal_p, "balance_b": res.base if has_bal else None, "months_of_cash": moc,
        "oper_out_avg": oper_avg, "salesW": S("revenue", cw.W), "salesR": S("revenue", cw.R),
        "capexW": S("capex", cw.W), "capexR": S("capex", cw.R),
        "finW": S("financing_out", cw.W), "finR": S("financing_out", cw.R),
        "cogs_payW": S("cogs_money", cw.W), "cogs_payR": S("cogs_money", cw.R),
        "cogs_salesW": S("cogs_sales", cw.W), "cogs_salesR": S("cogs_sales", cw.R),
        "has_unit_cost": data.cogs_source == "unit_cost",
        "neg_months": [q for q in periods if q <= p and has_bal and m.loc[q, "cash_balance"] < 0][-6:],
        "receivables": None if recv is None else {k: v for k, v in recv.items() if k != "deltas"},
    })
    return res


def receivables(data: DiagnosisData, p: str, cfg: DiagnosisConfig) -> dict | None:
    """Недополученные оплаты по клиентам за последние L месяцев: ожидаемая оплата =
    выставлено за L × привычная доля оплаты за 12 месяцев до окна (не больше 1).
    Имя клиента в продажах сопоставляется с плательщиком в деньгах по точному совпадению."""
    s = data.sales[data.sales["customer"].notna()]
    if s.empty:
        return None
    L, H = cfg.receivables_lookback, cfg.receivables_history
    win = [shift_period(p, -k) for k in range(L)]
    hist = [shift_period(p, -k) for k in range(L, L + H)]
    mo = data.money
    inflow = mo[(mo["direction"] == "in") & mo["counterparty"].notna()]
    matched = inflow[inflow["counterparty"].isin(set(s["customer"]))]
    tot_in = float(mo[(mo["direction"] == "in") & mo["period"].isin(win + hist)]["amount"].sum())
    m_in = float(matched[matched["period"].isin(win + hist)]["amount"].sum())
    share = m_in / tot_in if tot_in > 0 else 0.0
    billed_w = s[s["period"].isin(win)].groupby("customer")["amount"].sum()
    billed_h = s[s["period"].isin(hist)].groupby("customer")["amount"].sum()
    paid_w = matched[matched["period"].isin(win)].groupby("counterparty")["amount"].sum()
    paid_h = matched[matched["period"].isin(hist)].groupby("counterparty")["amount"].sum()
    rows = []
    for c in billed_w.index.union(paid_w.index):
        bw, pw = float(billed_w.get(c, 0.0)), float(paid_w.get(c, 0.0))
        bh, ph = float(billed_h.get(c, 0.0)), float(paid_h.get(c, 0.0))
        ratio = min(ph / bh, 1.0) if bh > 0 else 1.0
        rows.append((c, pw, bw * ratio, bw, ratio))
    if not rows:
        return None
    total = sum(r[1] - r[2] for r in rows)
    worse_tot = sum(max(0.0, r[2] - r[1]) for r in rows)
    bsum = sum(abs(r[2]) for r in rows) or 1.0
    deltas = []
    for c, pw, ep, bw, ratio in sorted(rows, key=lambda r: r[1] - r[2]):
        contrib = pw - ep
        wshare = max(0.0, -contrib) / worse_tot * 100 if worse_tot > 0 else 0.0
        deltas.append(MemberDelta("customer", str(c), pw, ep, contrib,
                                  contrib / total * 100 if total else 0.0, contrib,
                                  (wshare - abs(ep) / bsum * 100) / 100, wshare))
    top = deltas[0]
    by = {r[0]: r for r in rows}
    return {"deltas": deltas, "matched_share": share, "window": win, "shortfall_total": worse_tot,
            "top": {"customer": top.member, "shortfall": -top.contribution, "billed": by[top.member][3],
                    "expected_paid": top.base, "paid": top.value, "share_pct": top.worse_share_pct,
                    "usual_ratio": by[top.member][4]}}


# ----------------------------------------------------------------- cost_growth
def elasticities(data: DiagnosisData, b: str, cfg: DiagnosisConfig) -> dict[str, float]:
    """β статьи opex к выручке по истории до базы включительно (24 мес): постоянная статья
    (CV <= 0,10 или CV <= 0,30 и |r| < 0,5) → 0; иначе наклон нормированной статьи по
    нормированной выручке, ограниченный [0; 1] [допущение]."""
    m = data.monthly
    mo = data.money
    op = mo[(mo["direction"] == "out") & (mo["cost_class"] == "opex")]
    hist = [q for q in m.index if q <= b][-cfg.elasticity_history:]
    wide = op.pivot_table(index="period", columns="category", values="amount", aggfunc="sum")
    wide = wide.reindex(hist).fillna(0.0)
    rev = m.loc[hist, "revenue"].astype(float)
    if len(hist) < 6 or rev.mean() <= 0:
        return {c: 0.0 for c in wide.columns}
    rn = rev / rev.mean()
    var = float(((rn - rn.mean()) ** 2).sum())
    out = {}
    for c in wide.columns:
        sc = wide[c]
        mean = sc.mean()
        if mean <= 0:
            out[c] = 0.0
            continue
        cv = sc.std(ddof=1) / mean
        corr = sc.corr(rev) if sc.std() > 0 and rev.std() > 0 else 0.0
        corr = 0.0 if corr is None or not math.isfinite(corr) else corr
        if cv <= cfg.fixed_cv_strict or (cv <= cfg.fixed_cv_loose and abs(corr) < cfg.fixed_corr):
            out[c] = 0.0
            continue
        cn = sc / mean
        beta = float(((rn - rn.mean()) * (cn - cn.mean())).sum() / var) if var > 0 else 0.0
        out[c] = min(max(beta, 0.0), 1.0)
    return out


def _opex_expected(wide: pd.DataFrame, rev: pd.Series, beta: dict[str, float], t: str, tb: str,
                   use_activity: bool) -> tuple[float, float, float] | None:
    """(факт, база, ожидание) opex для пары месяцев: ожидание = база + Σ βᵢ·базаᵢ·(Rₜ/R_b − 1)."""
    if t not in wide.index or tb not in wide.index:
        return None
    base_row = wide.loc[tb]
    O1, O0 = float(wide.loc[t].sum()), float(base_row.sum())
    if not use_activity or rev.get(tb, 0) <= 0:
        return O1, O0, O0
    g = rev[t] / rev[tb] - 1
    exp = O0 + float(sum(beta.get(c, 0.0) * v for c, v in base_row.items())) * g
    return O1, O0, exp


def run_cost_growth(data: DiagnosisData, p: str, b: str, kind: str, ctx: ProfileContext,
                    cfg: DiagnosisConfig) -> ScenarioResult:
    m = data.monthly
    mo = data.money
    op = mo[(mo["direction"] == "out") & (mo["cost_class"] == "opex")]
    periods = list(m.index)
    wide = op.pivot_table(index="period", columns="category", values="amount", aggfunc="sum").reindex(periods).fillna(0.0)
    rev = m["revenue"].astype(float)
    O1, O0 = float(m.loc[p, "opex"]), float(m.loc[b, "opex"])
    R1, R0 = float(rev[p]), float(rev[b])
    beta = elasticities(data, b, cfg)
    g = (R1 / R0 - 1) if R0 > 0 else 0.0
    base_cat = wide.loc[b]
    rev_part = {c: beta.get(c, 0.0) * v * g for c, v in base_cat.items() if v}
    rev_total = float(sum(rev_part.values()))
    delta = O1 - O0
    res = ScenarioResult("cost_growth", "opex", O0, O1,
                         _decomp([("category_growth", delta - rev_total), ("revenue", rev_total)], delta),
                         [], None, None)
    lag = 1 if kind == "prev_period" else 12

    act = cfg.use_seasonality

    def base_exp(t: str):
        x = _opex_expected(wide, rev, beta, t, shift_period(t, -lag), act)
        return None if x is None else x[2]
    ft = fit(periods, lambda t: float(wide.loc[t].sum()) if t in wide.index else None, base_exp, p, kind, "log",
             cfg.use_seasonality, cfg.min_residuals, cfg.min_sigma_rel, O0, "activity:" if act else "")
    res.expectation, res.flat_expectation = ft
    _assess(res, data, b, cfg, _rel_materiality(cfg, cfg.cost_materiality_pct))

    adj = dict(rev_part) if cfg.use_seasonality else {}
    deltas = {"category": member_deltas(op, "category", "amount", p, b, "category", True, adj)}
    if "counterparty" in ctx.dimensions("cost_growth"):
        sub = op[op["period"].isin([p, b])]
        if coverage(sub, "counterparty", "amount") >= cfg.min_dimension_coverage:
            cp_base = op[op["period"] == b].groupby(op["counterparty"].fillna("(не указан)"))["amount"].sum()
            # поправка контрагента: доля статьи пропорционально (через β статьи) [допущение]
            sub_b = op[op["period"] == b].assign(cp=lambda x: x["counterparty"].fillna("(не указан)"))
            cp_adj = sub_b.groupby("cp").apply(
                lambda x: float(sum(beta.get(c, 0.0) * v for c, v in x.groupby("category")["amount"].sum().items()) * g),
                include_groups=False).to_dict() if cfg.use_seasonality else None
            deltas["counterparty"] = member_deltas(op, "counterparty", "amount", p, b, "counterparty", True, cp_adj)
        else:
            res.notes.append("Разрез «counterparty» по расходам не построен: контрагент указан меньше чем "
                             "у половины суммы")
    pri_codes = set(ctx.cost_priority())
    cats_all = set(op["category"].dropna())
    priority = {c for c in cats_all if classify(c, COST_KEYWORDS) in pri_codes}
    res.facts = {}
    _hot(res, deltas, True, cfg, delta - rev_total if abs(delta - rev_total) > 0 else delta, priority)
    prev6 = set(op[op["period"].isin([shift_period(p, -k) for k in range(1, 7)])]["category"])
    new_cats = [c for c in op[op["period"] == p]["category"].unique() if c not in prev6]
    res.facts.update({
        "O1": O1, "O0": O0, "R1": R1, "R0": R0, "delta": delta, "rev_part": rev_total,
        "rev_growth_pct": g * 100, "beta": beta, "priority_categories": sorted(priority),
        "new_categories": [{"category": c, "amount": float(wide.loc[p, c])} for c in new_cats],
        "category_deltas": [x.to_dict() for x in deltas["category"][:10]],
        "counterparty_deltas": [x.to_dict() for x in deltas.get("counterparty", [])[:5]],
        "category_codes": {c: classify(c, COST_KEYWORDS) for c in cats_all},
    })
    return res


RUNNERS = {"sales_drop": run_sales_drop, "profit_drop": run_profit_drop,
           "cash_gap": run_cash_gap, "cost_growth": run_cost_growth}
