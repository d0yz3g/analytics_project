"""Строительные блоки генератора синтетических данных (Часть Ч4).

Принцип воспроизводимости: каждый источник случайности получает собственный
генератор, выведенный из (seed, имя потока). Поэтому внесение проблемы
(отдельный поток "inject:*") не сдвигает остальные случайные числа, и «чистый»
прогон без проблем отличается от прогона с проблемами только в зоне внесения.
Это даёт точный контрфактический эталон: эффект = факт - чистый вариант.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SALE_COLS = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost"]
MONEY_COLS = ["date", "amount", "direction", "category", "counterparty"]


# ---------------------------------------------------------------- случайность
class RngFactory:
    def __init__(self, seed: int):
        self.seed = int(seed)

    def __call__(self, name: str) -> np.random.Generator:
        return np.random.default_rng([self.seed, zlib.crc32(name.encode("utf-8"))])


# ---------------------------------------------------------------- календарь
def calendar(start: str, end: str) -> pd.DatetimeIndex:
    return pd.date_range(start, end, freq="D")


def trend_factor(days: pd.DatetimeIndex, annual: float) -> np.ndarray:
    t = (days - days[0]).days.to_numpy() / 365.25
    return (1.0 + annual) ** t


def price_index(days: pd.DatetimeIndex, pct: float, month: int = 1) -> np.ndarray:
    """Ступенчатая индексация цен: +pct в 1-й день указанного месяца каждого года после старта."""
    revs = [pd.Timestamp(year=y, month=month, day=1) for y in range(days[0].year, days[-1].year + 1)]
    steps = sum((days >= r).astype(int) for r in revs if r > days[0])
    return (1.0 + pct) ** np.asarray(steps)


def month_noise(rng: np.random.Generator, days: pd.DatetimeIndex, sd: float) -> np.ndarray:
    months = days.to_period("M")
    uniq = months.unique()
    f = dict(zip(uniq, np.exp(rng.normal(0.0, sd, len(uniq)) - sd * sd / 2)))
    return np.array([f[m] for m in months])


def season_vec(days: pd.DatetimeIndex, profile: list[float]) -> np.ndarray:
    return np.asarray(profile, dtype=float)[days.month.to_numpy() - 1]


def dow_vec(days: pd.DatetimeIndex, dow: list[float]) -> np.ndarray:
    return np.asarray(dow, dtype=float)[days.dayofweek.to_numpy()]


# ---------------------------------------------------------------- продажи
@dataclass
class Product:
    name: str
    price: float                 # цена в первый год, в валюте компании
    cost_ratio: float | None     # себестоимость / цена; None = unit_cost не выгружается
    weight: float                # pos: единиц в день; orders: относительная частота
    season: str = "flat"
    supplier: str | None = None
    qty_mean: float = 1.0        # среднее количество в заказе (orders)
    qty_step: float = 1.0        # шаг количества (0.5 для м³)


def pos_daily_sales(rng, days, products: list[Product], channels: dict[str, float],
                    seasons: dict[str, list[float]], base_factor: np.ndarray,
                    pidx: np.ndarray) -> pd.DataFrame:
    """Кассовая выгрузка: строка = день × товар × канал (без клиента)."""
    frames = []
    for p in products:
        sv = season_vec(days, seasons[p.season])
        for ch, share in channels.items():
            lam = p.weight * share * sv * base_factor
            q = rng.poisson(lam)
            m = q > 0
            price = np.round(p.price * pidx[m], 0)
            df = pd.DataFrame({
                "date": days[m], "product": p.name, "quantity": q[m].astype(float),
                "price": price, "customer": None, "channel": ch,
                "unit_cost": np.round(price * p.cost_ratio, 2) if p.cost_ratio else np.nan,
            })
            frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    return finalize_sales(out)


@dataclass
class Segment:
    kind: str                         # "named" | "anon" | "none"
    share: float                      # доля заказов
    names: list[str] = field(default_factory=list)
    weights: list[float] = field(default_factory=list)
    channels: dict[str, float] = field(default_factory=dict)
    fixed_channel: dict[str, str] = field(default_factory=dict)  # для named
    prefix: str = "К-"
    repeat_prob: float = 0.3
    qty_mult: float = 1.0


def order_sales(rng, days, products: list[Product], segments: list[Segment],
                orders_per_day: float, seasons: dict[str, list[float]],
                base_factor: np.ndarray, pidx: np.ndarray) -> pd.DataFrame:
    """Заказы: строка = один заказ (один товар, количество, клиент, канал)."""
    lam = orders_per_day * base_factor
    n = rng.poisson(lam)
    day_idx = np.repeat(np.arange(len(days)), n)
    N = len(day_idx)
    month0 = days.month.to_numpy()[day_idx] - 1

    # товар: вес × сезонность товара в месяце заказа
    W = np.array([[p.weight * seasons[p.season][m] for p in products] for m in range(12)])
    cum = np.cumsum(W / W.sum(axis=1, keepdims=True), axis=1)
    u = rng.random(N)
    pi = np.minimum((u[:, None] > cum[month0]).sum(axis=1), len(products) - 1)

    # сегмент
    seg_cum = np.cumsum([s.share for s in segments]) / sum(s.share for s in segments)
    si = np.minimum((rng.random(N)[:, None] > seg_cum).sum(axis=1), len(segments) - 1)

    u_pick, u_rep, u_ch = rng.random(N), rng.random(N), rng.random(N)
    qty_lam = np.array([products[i].qty_mean for i in pi])
    qty_draw = rng.poisson(np.maximum(qty_lam * np.array([segments[s].qty_mult for s in si]) - 1, 0))

    customers = np.empty(N, dtype=object)
    channels = np.empty(N, dtype=object)
    anon_pool: dict[int, list[str]] = {}
    anon_counter: dict[int, int] = {}
    for k in range(N):
        s = segments[si[k]]
        if s.kind == "named":
            c = np.cumsum(s.weights) / sum(s.weights)
            name = s.names[min(int((u_pick[k] > c).sum()), len(s.names) - 1)]
            customers[k] = name
            channels[k] = s.fixed_channel.get(name) or _pick(s.channels, u_ch[k])
        elif s.kind == "anon":
            pool = anon_pool.setdefault(si[k], [])
            if pool and u_rep[k] < s.repeat_prob:
                customers[k] = pool[int(u_pick[k] * len(pool))]
            else:
                anon_counter[si[k]] = anon_counter.get(si[k], 0) + 1
                cid = f"{s.prefix}{anon_counter[si[k]]:06d}"
                pool.append(cid)
                customers[k] = cid
            channels[k] = _pick(s.channels, u_ch[k])
        else:
            customers[k] = None
            channels[k] = _pick(s.channels, u_ch[k])

    steps = np.array([products[i].qty_step for i in pi])
    qty = (1 + qty_draw) * steps
    price = np.round(np.array([products[i].price for i in pi]) * pidx[day_idx], 0)
    cr = np.array([products[i].cost_ratio if products[i].cost_ratio else np.nan for i in pi])
    df = pd.DataFrame({
        "date": days[day_idx], "product": [products[i].name for i in pi],
        "quantity": qty.astype(float), "price": price, "customer": customers,
        "channel": channels, "unit_cost": np.round(price * cr, 2),
    })
    return finalize_sales(df)


def _pick(shares: dict[str, float], u: float) -> str:
    keys = list(shares)
    c = np.cumsum([shares[k] for k in keys]) / sum(shares.values())
    return keys[min(int((u > c).sum()), len(keys) - 1)]


def finalize_sales(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["amount"] = np.round(df["quantity"] * df["price"], 2)
    df = df.sort_values(["date", "product", "channel"], kind="stable").reset_index(drop=True)
    return df


def to_sale_rows(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["amount"] = np.round(out["quantity"] * out["price"], 2)
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    cols = SALE_COLS + (["order_id"] if "order_id" in out.columns else [])
    return out[cols].reset_index(drop=True)


# ---------------------------------------------------------------- номера заказов (v1.1)
@dataclass
class OrderSpec:
    """Как строки продаж собираются в заказы (SaleRow.order_id, R18).

    Строки не меняются: номер только группирует уже построенные строки.
    Заказ = одна дата, один канал, один клиент (или «без клиента»).
    join_customer / join_anon: вероятность, что очередная строка такой группы
    попадает в текущий заказ, а не открывает новый.
    missing: доля строк канала без номера (учитываются как отдельная продажа).
    """
    prefix: dict[str, str]              # канал -> приставка номера; ключ "*" для остальных
    join_customer: float = 0.0
    join_anon: float = 0.0
    return_prefix: str = "ВЗ-"
    missing: dict[str, float] = field(default_factory=dict)
    start_no: int = 1
    width: int = 7


def assign_order_ids(df: pd.DataFrame, rng: np.random.Generator, spec: OrderSpec) -> pd.DataFrame:
    """Добавляет столбец order_id. Случайные числа берутся из своего потока (rng),
    по одному набору на строку в порядке строк, поэтому строки до начала проблемы
    получают одинаковые номера в вариантах «с проблемой» и «без»."""
    n = len(df)
    u_shuf, u_join, u_miss = rng.random(n), rng.random(n), rng.random(n)
    dates = pd.to_datetime(df["date"]).to_numpy()
    chan = df["channel"].astype(object).where(df["channel"].notna(), "").to_numpy()
    cust = df["customer"].astype(object).where(df["customer"].notna(), None).to_numpy()
    is_ret = (df["quantity"].to_numpy() < 0)
    miss = np.array([u_miss[i] < spec.missing.get(chan[i], 0.0) for i in range(n)], dtype=bool)

    ckey = np.array(["" if c is None else str(c) for c in cust], dtype=object)
    order = np.lexsort((u_shuf, ckey, chan, dates))
    group = np.full(n, -1, dtype=np.int64)
    g = -1
    prev = None
    prev_ret = False
    for i in order:
        if miss[i]:
            continue
        key = (dates[i], chan[i], ckey[i])
        p = spec.join_customer if cust[i] is not None else spec.join_anon
        if key != prev or is_ret[i] or prev_ret or not (u_join[i] < p):
            g += 1
        group[i] = g
        prev, prev_ret = key, bool(is_ret[i])

    # номера идут по возрастанию первой строки заказа (строки уже отсортированы по дате)
    first_pos = {}
    for pos in range(n):
        if group[pos] >= 0 and group[pos] not in first_pos:
            first_pos[group[pos]] = pos
    rank = {gid: k for k, gid in enumerate(sorted(first_pos, key=first_pos.get))}
    ids = np.empty(n, dtype=object)
    for pos in range(n):
        gid = group[pos]
        if gid < 0:
            ids[pos] = None
            continue
        fp = first_pos[gid]
        pre = spec.return_prefix if is_ret[fp] else spec.prefix.get(chan[fp], spec.prefix["*"])
        ids[pos] = f"{pre}{spec.start_no + rank[gid]:0{spec.width}d}"
    out = df.copy()
    out["order_id"] = ids
    return out


# ---------------------------------------------------------------- внесение проблем
def thin(df: pd.DataFrame, mask: np.ndarray, keep: float, rng, step_col: str | None = None) -> pd.DataFrame:
    """Биномиальное прореживание количества в зоне mask (падение объёма)."""
    df = df.copy()
    q = df.loc[mask, "quantity"].to_numpy()
    if step_col is None:
        newq = rng.binomial(np.round(q).astype(int), keep).astype(float)
    else:
        st = df.loc[mask, step_col].to_numpy()
        newq = rng.binomial(np.round(q / st).astype(int), keep) * st
    df.loc[mask, "quantity"] = newq
    df = df[df["quantity"] != 0].reset_index(drop=True)
    return finalize_sales(df)


def boost(df: pd.DataFrame, mask: np.ndarray, extra: float, rng) -> pd.DataFrame:
    """Рост количества в зоне mask: q + Poisson(q*extra)."""
    df = df.copy()
    q = df.loc[mask, "quantity"].to_numpy()
    df.loc[mask, "quantity"] = q + rng.poisson(q * extra)
    return finalize_sales(df)


def drop_orders(df: pd.DataFrame, mask: np.ndarray, keep: float, rng) -> pd.DataFrame:
    u = rng.random(int(mask.sum()))
    drop_idx = df.index[mask][u >= keep]
    return finalize_sales(df.drop(index=drop_idx).reset_index(drop=True))


def scale_unit_cost(df: pd.DataFrame, mask: np.ndarray, factor: float) -> pd.DataFrame:
    df = df.copy()
    df.loc[mask, "unit_cost"] = np.round(df.loc[mask, "unit_cost"] * factor, 2)
    return df


def scale_money(df: pd.DataFrame, mask: np.ndarray, factor: float) -> pd.DataFrame:
    df = df.copy()
    df.loc[mask, "amount"] = np.round(df.loc[mask, "amount"] * factor, 2)
    return df


# ---------------------------------------------------------------- деньги
def _money(date, amount, direction, category, counterparty) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime(date), "amount": np.round(np.asarray(amount, float), 2),
                         "direction": direction, "category": category, "counterparty": counterparty})


def daily_cash_inflow(sales: pd.DataFrame, mask: np.ndarray, category: str) -> pd.DataFrame:
    g = sales[mask].groupby("date")["amount"].sum()
    g = g[g > 0]
    return _money(g.index, g.values, "in", category, None)


def delayed_payments(sales: pd.DataFrame, mask: np.ndarray, delays: dict[str, int], rng,
                     end: pd.Timestamp, category: str, noise_days: int = 5,
                     extra_delay=None) -> pd.DataFrame:
    """Оплата от клиентов с отсрочкой: дата = дата продажи + отсрочка клиента + шум."""
    s = sales[mask]
    noise = rng.integers(-noise_days, noise_days + 1, len(s))  # тянется всегда, для воспроизводимости
    base = np.array([delays.get(c, 0) for c in s["customer"]])
    extra = np.zeros(len(s), int) if extra_delay is None else extra_delay(s)
    pay = s["date"].to_numpy() + pd.to_timedelta(np.maximum(base + noise, 0) + extra, unit="D")
    df = pd.DataFrame({"date": pay, "cp": s["customer"].to_numpy(), "amount": s["amount"].to_numpy()})
    df = df[df["date"] <= end]
    g = df.groupby(["date", "cp"])["amount"].sum().reset_index()
    g = g[g["amount"] > 0]
    return _money(g["date"], g["amount"], "in", category, g["cp"].to_numpy())


def platform_payouts(sales: pd.DataFrame, mask: np.ndarray, platform: str, every_days: int,
                     lag_days: int, commission: float, end: pd.Timestamp,
                     cat_in: str, cat_fee: str, first_payout: str) -> pd.DataFrame:
    """Выплаты площадки: продажи накапливаются до даты выплаты, комиссия отдельной строкой."""
    s = sales[mask]
    fp = pd.Timestamp(first_payout)
    k = np.ceil(((s["date"] - fp).dt.days.to_numpy() + 1) / every_days).clip(min=0)
    payout_date = fp + pd.to_timedelta(k * every_days + lag_days, unit="D")
    df = pd.DataFrame({"date": payout_date, "amount": s["amount"].to_numpy()})
    g = df.groupby("date")["amount"].sum()
    g = g[(g > 0) & (g.index <= end)]
    inn = _money(g.index, g.values, "in", cat_in, platform)
    fee = _money(g.index, g.values * commission, "out", cat_fee, platform)
    return pd.concat([inn, fee], ignore_index=True)


def weekly_purchases(sales: pd.DataFrame, products: list[Product], rng, category: str,
                     noise_sd: float = 0.03) -> pd.DataFrame:
    """Закупки у поставщиков раз в неделю (понедельник) на себестоимость продаж недели."""
    sup = {p.name: p.supplier for p in products if p.supplier}
    s = sales[(sales["quantity"] > 0) & sales["product"].isin(sup)].copy()
    s["supplier"] = s["product"].map(sup)
    s["cost"] = s["quantity"] * s["unit_cost"]
    # неделя с понедельника, но не раньше 1-го числа месяца: закупка не «перетекает» в прошлый месяц
    monday = s["date"] - pd.to_timedelta(s["date"].dt.dayofweek, unit="D")
    s["week"] = monday.where(monday.dt.month == s["date"].dt.month, s["date"].dt.to_period("M").dt.start_time)
    g = s.groupby(["week", "supplier"])["cost"].sum().reset_index().sort_values(["week", "supplier"])
    g["cost"] *= np.exp(rng.normal(0, noise_sd, len(g)))
    return _money(g["week"], g["cost"], "out", category, g["supplier"].to_numpy())


def fixed_monthly(days, rng, category: str, counterparty, amount: float, dom: int = 5,
                  annual_growth: float = 0.0, noise_sd: float = 0.0, splits=(1.0,),
                  split_days=None, direction: str = "out") -> pd.DataFrame:
    months = pd.period_range(days[0], days[-1], freq="M")
    rows = []
    noise = np.exp(rng.normal(0, noise_sd, len(months))) if noise_sd else np.ones(len(months))
    for i, m in enumerate(months):
        years = (m.year - months[0].year) + (m.month - months[0].month) / 12
        base = amount * (1 + annual_growth) ** np.floor(years) * noise[i]
        sd = split_days or (dom,)
        for share, d in zip(splits, sd):
            dt = pd.Timestamp(year=m.year, month=m.month, day=min(d, m.days_in_month))
            if days[0] <= dt <= days[-1]:
                rows.append((dt, base * share))
    df = pd.DataFrame(rows, columns=["date", "amount"])
    return _money(df["date"], df["amount"], direction, category, counterparty)


def pct_of_sales_weekly(sales: pd.DataFrame, mask: np.ndarray, pct: float, rng, category: str,
                        counterparty, end: pd.Timestamp, noise_sd: float = 0.05) -> pd.DataFrame:
    s = sales[mask]
    wk = s["date"] - pd.to_timedelta(s["date"].dt.dayofweek, unit="D") + pd.Timedelta(days=4)
    g = s.groupby(wk)["amount"].sum()
    vals = g.values * pct * np.exp(rng.normal(0, noise_sd, len(g)))
    keep = (g.index <= end) & (vals > 0)
    return _money(g.index[keep], vals[keep], "out", category, counterparty)


def quarterly_tax(sales: pd.DataFrame, pct: float, end: pd.Timestamp, category: str,
                  counterparty="Налоговый орган", pay_day: int = 25) -> pd.DataFrame:
    q = sales.groupby(sales["date"].dt.to_period("Q"))["amount"].sum()
    rows = []
    for per, rev in q.items():
        m = (per.end_time + pd.Timedelta(days=1)).to_period("M")
        dt = pd.Timestamp(year=m.year, month=m.month, day=pay_day)
        if dt <= end:
            rows.append((dt, rev * pct))
    df = pd.DataFrame(rows, columns=["date", "amount"])
    return _money(df["date"], df["amount"], "out", category, counterparty)


def one_off(date: str, amount: float, direction: str, category: str, counterparty=None) -> pd.DataFrame:
    return _money([date], [amount], direction, category, counterparty)


def to_money_rows(frames: list[pd.DataFrame]) -> pd.DataFrame:
    df = pd.concat(frames, ignore_index=True)
    df = df[df["amount"] > 0].copy()
    df["amount"] = df["amount"].round(2)
    df = df.sort_values(["date", "direction", "category", "counterparty"], kind="stable",
                        na_position="first").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    return df[MONEY_COLS]
