"""Подбор гипотез по фактам сценария.

Правило гипотезы срабатывает только по данным (каждая гипотеза имеет хотя бы один довод
из чисел). Профиль не создаёт гипотез, а поднимает уверенность на один уровень, если среди
profile_codes гипотезы есть код, поднятый правилами Ч5 для этого типа проблемы.
Уверенность по данным: сила 1 → low, 2 → medium, 3 → high. Порядок: уверенность, сила,
порядок в библиотеке (от частной причины к общей), поднятие профилем. Система не утверждает причину.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from .contract import contracts_dir
from .profile_ctx import CHANNEL_KEYWORDS, LEVEL, ProfileContext, classify
from .scenarios import ScenarioResult


def lib_path() -> Path:
    """Реестр гипотез ведёт diagnosis в contracts/registries/hypotheses.json (паспорт, раздел 8);
    локальной копии в модуле нет."""
    return contracts_dir() / "registries" / "hypotheses.json"

CONF = {1: "low", 2: "medium", 3: "high"}
MAX_HYPOTHESES = 6
CHANNEL_CODE = {"partners": "partner_orders_drop", "marketplace": "marketplace_rules_change",
                "site": "site_traffic_drop", "social": "ad_reach_decline", "offline": "footfall_drop",
                "direct": "sales_staff_change"}
COST_CODE = {"logistics": "logistics_cost_growth", "payroll": "payroll_growth", "rent": "rent_increase",
             "marketing": "marketing_cost_growth", "purchase": "purchase_price_growth",
             "taxes_other": "tax_burden_change"}


@lru_cache(maxsize=1)
def library() -> dict[str, dict]:
    data = json.loads(lib_path().read_text(encoding="utf-8"))
    return {h["code"]: h for h in data["hypotheses"]}


def money(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return "н/д"
    return f"{x:,.0f}".replace(",", " ")


def pct(x: float | None, signed: bool = True) -> str:
    if x is None or not math.isfinite(x):
        return "н/д"
    s = f"{x:+.1f}" if signed else f"{x:.1f}"
    return s.replace(".", ",") + " %"


MEMBER = "{member}"
MEMBER_MAX = 300   # как Diagnosis.hot_spots[].member; шаблон без цифр короче 300 знаков, итог ≤ 1000


def render_text(code: str, member: str | None) -> str:
    """Diagnosis.hypotheses[].text_ru: text_ru реестра после подстановки {member} (единственная подстановка;
    стоит только в text_ru). Гипотеза с {member} в шаблоне всегда получает участника от своего правила."""
    tpl = library()[code]["text_ru"]
    if MEMBER in tpl:
        if not member:
            raise ValueError(f"{code}: шаблон требует {{member}}, участник не передан")
        return tpl.replace(MEMBER, str(member)[:MEMBER_MAX])
    return tpl


def _share(part: float, total: float) -> float:
    return part / total * 100 if total else 0.0


class _Collector:
    def __init__(self, pt: str):
        self.pt = pt
        self.items: list[dict] = []

    def add(self, code: str, strength: int, evidence: list[str], member: str | None = None,
            profile_codes: list[str] | None = None):
        full = f"h_{self.pt}_{code}"
        lib = library()[full]
        self.items.append({"code": full, "strength": strength, "evidence": [e for e in evidence if e],
                           "member": member, "profile_codes": profile_codes or lib["profile_codes"],
                           "order": list(library()).index(full)})


def _seasonal(c: _Collector, r: ScenarioResult):
    if r.status != "expected_change" or r.expectation is None:
        return
    e = r.expectation
    exp_pct = (e.expected - e.base) / abs(e.base) * 100 if e.base else None
    act_pct = (e.actual - e.base) / abs(e.base) * 100 if e.base else None
    c.add("seasonality", 3, [f"Ожидаемое изменение по истории ({e.method}): {pct(exp_pct)}, фактическое: {pct(act_pct)}",
                             f"Отклонение от ожидания: {pct(e.dev_pct)} при обычном разбросе ±{pct((e.sigma or 0) * 100 if e.scale == 'log' else None, False)}"
                             if e.scale == "log" else f"Отклонение от ожидания: {money(e.dev_abs)}"])


def _top(r: ScenarioResult, dim: str):
    lst = r.all_deltas.get(dim) or []
    return lst[0] if lst else None


def sales_rules(c: _Collector, r: ScenarioResult):
    f = r.facts
    drop = f["delta"]
    if drop >= 0:
        return
    _seasonal(c, r)
    ch = _top(r, "channel")
    if (ch and ch.contribution < 0 and ch.worse_share_pct >= 50 and ch.base > 0 and ch.contribution / ch.base <= -0.2
            and ch.lift >= 0.2):
        kind = classify(ch.member, CHANNEL_KEYWORDS)
        codes = [CHANNEL_CODE[kind]] if kind in CHANNEL_CODE else []
        c.add("channel_drop", 3 if ch.worse_share_pct >= 70 else 2,
              [f"Выручка канала «{ch.member}»: {money(ch.base)} → {money(ch.value)} ({pct(ch.contribution / ch.base * 100)})",
               f"Доля канала в падении: {pct(ch.worse_share_pct, False)}, доля канала в выручке базы: {pct(ch.base / f['R0'] * 100, False)}"],
              ch.member, codes)
    vol_share = _share(f["volume"], drop)
    if vol_share >= 60 and (f["units_pct"] or 0) <= -5:
        c.add("demand_volume", 3 if vol_share >= 85 else 2,
              [f"Продано единиц: {money(f['Q0'])} → {money(f['Q1'])} ({pct(f['units_pct'])})",
               f"Вклад объёма в падение выручки: {pct(vol_share, False)}"])
    if (f["price_pct"] or 0) >= 3 and (f["units_pct"] or 0) <= -5:
        c.add("price_increase_before_drop", 3 if f["price_pct"] >= 8 else 2,
              [f"Цены за единицу при той же структуре: {pct(f['price_pct'])}",
               f"Продано единиц: {pct(f['units_pct'])}"])
    if (f["price_pct"] or 0) <= -3:
        c.add("price_cut", 2, [f"Цены за единицу при той же структуре: {pct(f['price_pct'])}",
                               f"Вклад цены в изменение выручки: {money(f['price'])}"])
    mix_share = _share(f["mix"], drop)
    pb, pp = f["premium_share_b"], f["premium_share_p"]
    if mix_share >= 50 and pb is not None and pp is not None and pb - pp >= 5:
        c.add("premium_shift", 3 if mix_share >= 80 else 2,
              [f"Вклад структуры продаж в падение: {pct(mix_share, False)}",
               f"Доля дорогих товаров в выручке: {pct(pb, False)} → {pct(pp, False)}",
               f"Число продаж: {money(f['N0'])} → {money(f['N1'])} ({pct(f['checks_pct'])})"])
    pr = _top(r, "product")
    if (pr and pr.contribution < 0 and pr.worse_share_pct >= 40 and pr.base > 0 and pr.contribution / pr.base <= -0.3
            and pr.lift >= 0.15):
        c.add("product_drop", 2, [f"Выручка товара «{pr.member}»: {money(pr.base)} → {money(pr.value)} ({pct(pr.contribution / pr.base * 100)})",
                                  f"Доля товара в падении: {pct(pr.worse_share_pct, False)}"], pr.member)
    for a in f["absent_products"][:1]:
        c.add("product_absent", 3 if a["share_pct"] >= 10 else 2,
              [f"Товар «{a['product']}» продавался 3 месяца подряд, в периоде продаж нет",
               f"Выручка товара в базе: {money(a['base'])} ({pct(a['share_pct'], False)} выручки)"], a["product"])
    cu = f["customers"]
    if cu.get("available"):
        for k in cu["key_lost"][:1]:
            c.add("key_customer_loss", 3, [f"Клиент «{k['customer']}» купил в базе на {money(k['base'])} "
                                           f"({pct(k['share_pct'], False)} выручки), в периоде покупок нет"], k["customer"])
        act = _share(cu["active_p"] - cu["active_b"], cu["active_b"]) if cu["active_b"] else 0
        if cu["regular_lost_revenue"] >= 0.25 * abs(drop) or act <= -15:
            c.add("customer_churn", 2, [f"Постоянных клиентов без покупок в периоде: {cu['regular_lost_count']}, "
                                        f"их обычная выручка в месяц: {money(cu['regular_lost_revenue'])}",
                                        f"Активных клиентов: {cu['active_b']} → {cu['active_p']} ({pct(act)})"])
        if cu["new_prev_avg"] >= 5 and cu["new_p"] <= 0.7 * cu["new_prev_avg"]:
            c.add("low_new_customer_flow", 2 if cu["new_p"] <= 0.5 * cu["new_prev_avg"] else 1,
                  [f"Новых клиентов: {cu['new_p']} против {cu['new_prev_avg']:.1f} в среднем за 3 месяца".replace(".", ",")])


def profit_rules(c: _Collector, r: ScenarioResult):
    f = r.facts
    drop = f["delta"]
    if drop >= 0:
        return
    _seasonal(c, r)
    gm = (f"Валовая маржа: {pct(f['gm0'], False)} → {pct(f['gm1'], False)}"
          if f["gm0"] is not None and f["gm1"] is not None else None)
    if f["uc_effect"] is not None and f["uc_effect"] > 0 and _share(f["uc_effect"], -drop) >= 30:
        prods = ", ".join(f"«{x['product']}» {pct(x['change_pct'])}" for x in f["uc_products"][:4])
        c.add("purchase_price_growth", 3 if _share(f["uc_effect"], -drop) >= 60 else 2,
              [f"Рост себестоимости единицы уменьшил прибыль на {money(f['uc_effect'])} "
               f"({pct(_share(f['uc_effect'], -drop), False)} снижения)", gm,
               f"Себестоимость единицы выросла: {prods}" if prods else None])
    elif f["uc_effect"] is None and f["gm0"] is not None and f["gm1"] is not None and f["gm0"] - f["gm1"] >= 2:
        c.add("purchase_price_growth", 2, [gm, f"Себестоимость: {money(f['C0'])} → {money(f['C1'])}"])
    ts = f["top_supplier"]
    exp_c = f["C0"] * (f["R1"] / f["R0"]) if f["R0"] else f["C0"]
    if ts and ts["worse_share_pct"] >= 50 and f["C1"] > exp_c:
        c.add("supplier_price", 3,
              [f"Оплаты поставщику «{ts['member']}»: {money(ts['baseline_value'])} → {money(ts['value'])} "
               f"({money(ts['contribution_abs'])})",
               f"Доля поставщика в росте закупок: {pct(ts['worse_share_pct'], False)}",
               f"Выручка: {pct((f['R1'] / f['R0'] - 1) * 100 if f['R0'] else None)}, себестоимость: "
               f"{pct((f['C1'] / f['C0'] - 1) * 100 if f['C0'] else None)}"], ts["member"])
    if _share(f["dR"], drop) >= 50:
        c.add("revenue_decline", 2, [f"Выручка: {money(f['R0'])} → {money(f['R1'])}; "
                                     f"вклад в снижение прибыли {pct(_share(f['dR'], drop), False)}"])
    o = -f["dO"]          # v1.2: налоги — отдельный фактор tax (гипотеза tax_growth)
    if _share(o, drop) >= 50:
        tc = f["top_category"]
        c.add("opex_growth", 2, [f"Операционные расходы: {money(f['O0'])} → {money(f['O1'])}",
                                 f"Больше всего выросла статья «{tc['member']}»: {money(tc['contribution_abs'])}" if tc and tc["contribution_abs"] > 0 else None])
    if f["R1"] and f["price_effect"] <= -0.03 * f["R1"]:
        c.add("price_cut", 2, [f"Цены продажи при той же структуре уменьшили выручку на {money(-f['price_effect'])}"])
    if f["dT"] > 0 and _share(-f["dT"], drop) >= 30:
        c.add("tax_growth", 1, [f"Налоги: {money(f['T0'])} → {money(f['T1'])}"])


def cash_rules(c: _Collector, r: ScenarioResult):
    f = r.facts
    dev = f["dev"]
    if r.status == "no_deterioration":
        return
    _seasonal(c, r)
    neg = -dev if dev < 0 else 0.0
    rec = f["receivables"]
    if rec and rec["top"]["shortfall"] > 0 and (rec["top"]["shortfall"] >= 0.5 * f["oper_out_avg"]
                                                or (neg and rec["shortfall_total"] >= 0.3 * neg)):
        t = rec["top"]
        c.add("receivables_delay", 3 if t["share_pct"] >= 50 else 2,
              [f"Клиенту «{t['customer']}» за {len(rec['window'])} мес. продано на {money(t['billed'])}, "
               f"оплачено {money(t['paid'])}; при обычной доле оплаты {pct(t['usual_ratio'] * 100, False)} "
               f"ожидалось {money(t['expected_paid'])}",
               f"Недополучено от клиента: {money(t['shortfall'])} ({pct(t['share_pct'], False)} всех недоплат)"],
              t["customer"])
    if neg:
        s_in, s_out, s_lg = _share(-f["d_in"], neg), _share(-f["d_out"], neg), _share(-f["d_lg"], neg)
        sales_ch = (f["salesW"] / f["salesR"] - 1) * 100 if f["salesR"] else None
        in_ch = (f["inW"] / f["inR"] - 1) * 100 if f["inR"] else None
        if s_in >= 50 and (sales_ch is None or sales_ch > -5):
            c.add("inflow_lag", 2, [f"Поступления: {money(f['inR'])} → {money(f['inW'])} ({pct(in_ch)}), "
                                    f"продажи: {money(f['salesR'])} → {money(f['salesW'])} ({pct(sales_ch)})",
                                    f"Вклад поступлений в ухудшение потока: {pct(s_in, False)}"])
        if s_in >= 50 and sales_ch is not None and sales_ch <= -10:
            c.add("sales_decline", 2, [f"Продажи: {money(f['salesR'])} → {money(f['salesW'])} ({pct(sales_ch)})"])
        if s_lg >= 30:
            parts = []
            if f["capexW"]:
                parts.append(f"вложения (capex) {money(f['capexW'])} против {money(f['capexR'])}")
            if f["finW"]:
                parts.append(f"кредиты и выплаты собственнику {money(f['finW'])} против {money(f['finR'])}")
            c.add("large_payments", 3 if s_lg >= 50 else 2,
                  [f"Крупные и разовые платежи: {money(f['lgR'])} → {money(f['lgW'])} ({pct(s_lg, False)} ухудшения)",
                   ("В том числе " + "; ".join(parts)) if parts else None])
        if s_out >= 40:
            c.add("outflow_growth", 2, [f"Обычные выплаты: {money(f['regR'])} → {money(f['regW'])}, "
                                        f"при изменении продаж {pct(sales_ch)}"])
        if f["has_unit_cost"] and f["cogs_salesW"] > 0 and f["cogs_salesR"] > 0:
            rw, rr = f["cogs_payW"] / f["cogs_salesW"], f["cogs_payR"] / f["cogs_salesR"]
            extra = f["cogs_payW"] - f["cogs_salesW"] * rr
            if rw - rr >= 0.1 and extra >= 0.2 * neg:
                c.add("supplier_prepayment", 2, [f"Оплачено закупок {money(f['cogs_payW'])} при себестоимости продаж "
                                                 f"{money(f['cogs_salesW'])} (обычно {pct(rr * 100, False)}, сейчас {pct(rw * 100, False)})"])


def cost_rules(c: _Collector, r: ScenarioResult):
    f = r.facts
    growth = f["delta"]
    if growth <= 0:
        return
    _seasonal(c, r)
    own = growth - f["rev_part"]
    used_spike = False
    cats = r.all_deltas.get("category") or []
    for m in [x for x in cats if x.contribution > 0][:2]:
        if m.worse_share_pct < 25 or m.base <= 0 or m.contribution / m.base < 0.15:
            continue
        code = COST_CODE.get(f["category_codes"].get(m.member))
        if code is None:
            if used_spike:
                continue
            code, used_spike = "category_spike", True
        beta = f["beta"].get(m.member, 0.0)
        c.add(code, 3 if m.worse_share_pct >= 50 else 2,
              [f"Статья «{m.member}»: {money(m.base)} → {money(m.value)} ({pct(m.contribution / m.base * 100)})",
               f"Выручка за то же время: {pct(f['rev_growth_pct'])}; связь статьи с выручкой по истории β = {beta:.2f}".replace(".", ",", 1),
               f"Доля статьи в росте сверх объёма продаж: {pct(m.worse_share_pct, False)}"], m.member)
    cps = r.all_deltas.get("counterparty") or []
    if cps and cps[0].contribution > 0 and cps[0].worse_share_pct >= 50:
        m = cps[0]
        c.add("supplier_tariff", 2, [f"Платежи контрагенту «{m.member}»: {money(m.base)} → {money(m.value)}",
                                     f"Доля в росте сверх объёма продаж: {pct(m.worse_share_pct, False)}"], m.member)
    nc = [x for x in f["new_categories"] if x["amount"] >= 0.2 * growth]
    if nc:
        c.add("new_expense", 2, [f"Статья «{nc[0]['category']}» появилась впервые за 6 месяцев: {money(nc[0]['amount'])}"],
              nc[0]["category"])
    if f["rev_part"] > 0 and _share(f["rev_part"], growth) >= 50:
        c.add("volume_growth", 2, [f"Выручка: {pct(f['rev_growth_pct'])}; рост переменных расходов вслед за ней: {money(f['rev_part'])}"])


RULES = {"sales_drop": sales_rules, "profit_drop": profit_rules, "cash_gap": cash_rules, "cost_growth": cost_rules}


def build_hypotheses(r: ScenarioResult, ctx: ProfileContext) -> list[dict]:
    c = _Collector(r.problem_type)
    RULES[r.problem_type](c, r)
    lib = library()
    out = []
    for it in c.items:
        if not it["evidence"]:
            continue
        boost = ctx.boost(r.problem_type, it["profile_codes"])
        conf = min(3, it["strength"] + (1 if boost else 0))
        text = render_text(it["code"], it["member"])
        ev = list(it["evidence"])
        if boost:
            ev.append(f"Анкета: для такого профиля бизнеса эта причина проверяется в первую очередь (приоритет {boost})")
        out.append({"code": it["code"], "text_ru": text, "evidence": [e[:500] for e in ev],
                    "confidence": CONF[conf],
                    "_sort": (-conf, -it["strength"], it["order"], -(LEVEL[boost] if boost else 0)),
                    "_boost": boost, "_strength": it["strength"], "_member": it["member"]})
    out.sort(key=lambda h: h["_sort"])
    return out[:MAX_HYPOTHESES]
