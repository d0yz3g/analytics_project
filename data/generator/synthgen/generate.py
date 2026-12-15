"""Сборка всех наборов и ground_truth.json.

Запуск:  python -m synthgen.generate --out ../sets [--seed 2026] [--contracts ../../contracts]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
import uuid
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from .businesses import BUSINESSES, START, END
from .engine import RngFactory, assign_order_ids, to_money_rows, to_sale_rows
from .reference import METRIC_ASSUMPTIONS, bases, load_metric_definitions, member_deltas, monthly

GENERATOR_VERSION = "1.1.3"
CONTRACT_VERSION = "1.2.4"
DEFAULT_TZ = "Asia/Almaty"
NS = uuid.UUID("6f1c2b1e-4d1a-4c33-9a57-000000000c04")

RU_SALES = {"date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма",
            "customer": "Покупатель", "channel": "Канал продаж", "unit_cost": "Себестоимость за единицу",
            "order_id": "Номер заказа"}
RU_MONEY = {"date": "Дата", "amount": "Сумма", "direction": "Направление", "category": "Статья",
            "counterparty": "Контрагент"}
RU_DIRECTION = {"in": "Поступление", "out": "Списание"}
SHEET = {"sales": "Продажи", "money": "Деньги"}

INDICATOR_FOR = {"sales_drop": "revenue", "profit_drop": "profit", "cash_gap": "cash_balance",
                 "cost_growth": "opex"}
SUPPORTING = ["revenue", "units_sold", "sales_count", "avg_check", "cogs", "gross_margin_pct", "opex",
              "profit", "cost_to_revenue_pct", "cash_in", "cash_out", "cash_balance", "months_of_cash"]


def company_id(set_id: str) -> str:
    return str(uuid.uuid5(NS, set_id))


def _r(x, nd=2):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return round(float(x), nd)


def build_one(set_id: str, seed: int, order_ids: bool = True):
    """order_ids=False строит наборы без номеров заказов (для теста: номер не меняет остальные значения)."""
    meta, build = BUSINESSES[set_id]
    rngs = RngFactory(seed + zlib.crc32(set_id.encode()) % 100_000)
    s0, m0 = build(rngs, False)
    s1, m1 = build(rngs, True)
    if order_ids and meta.get("orders") is not None:   # отдельный поток «order_id»: другие потоки не сдвигаются
        s0 = assign_order_ids(s0, rngs("order_id"), meta["orders"])
        s1 = assign_order_ids(s1, rngs("order_id"), meta["orders"])
    clean_sales, clean_money = to_sale_rows(s0), to_money_rows(m0)
    sales, money = to_sale_rows(s1), to_money_rows(m1)

    opening = meta["company"]["opening_balance"]
    if opening is None:  # калибровка: «чистый» остаток в целевом месяце = N месяцев расходов
        t = meta["cash_target"]
        mc = monthly(clean_sales, clean_money, meta["category_map"], 0.0)
        out3 = mc.loc[:t["month"], "cash_out"].tail(3).mean()
        need_target = t["months_of_out"] * out3 - mc.loc[t["month"], "cash_balance"]
        need_min = t["min_months_of_out"] * mc["cash_out"].mean() - mc["cash_balance"].min()
        opening = float(np.ceil(max(need_target, need_min, 0.0) / 100_000) * 100_000)
    return meta, clean_sales, clean_money, sales, money, opening


def problem_truth(meta, cid, sales, money, clean_sales, clean_money, ma, mc, opening):
    out = []
    supplier = {}
    for p in meta["problems"]:
        ptype = p["problem_type"]
        metric = p["headline_metric"]
        period = p["period"]
        if ptype == "cash_gap" and period is None:
            neg = ma.index[ma["cash_balance"] < 0]
            if len(neg) == 0:
                raise AssertionError(f"{p['problem_id']}: остаток не ушёл в минус, проблема не внесена")
            period = neg[0]
        baselines = p["baselines"]
        if baselines == "auto":
            pp = pd.Period(period, "M")
            baselines = [(str(pp - 12), "same_period_last_year"), (str(pp - 1), "prev_period")]
        dim = p["where"]["dimension"]
        member = p["where"]["member"]
        checks = []
        for base, kind in baselines:
            va, vb = ma.loc[period, metric], ma.loc[base, metric]
            ca, cb = mc.loc[period, metric], mc.loc[base, metric]
            md = member_deltas(sales, money, ptype, dim, period, base, supplier, meta["category_map"])
            top = [{"dimension": dim, "member": k, "contribution_abs": _r(r["contribution_abs"]),
                    "share_pct": _r(r["share_pct"]), "value": _r(r["value"]),
                    "baseline_value": _r(r["baseline_value"])} for k, r in md.head(3).iterrows()]
            rank = list(md.index).index(member) + 1 if member in md.index else None
            checks.append({
                "baseline_period": base, "baseline_kind": kind,
                "headline": {"metric": metric, "value": _r(va), "baseline_value": _r(vb),
                             "change_abs": _r(va - vb), "change_pct": _r((va - vb) / abs(vb) * 100) if vb else None},
                "headline_without_problem": {"value": _r(ca), "baseline_value": _r(cb), "change_abs": _r(ca - cb),
                                             "change_pct": _r((ca - cb) / abs(cb) * 100) if cb else None},
                "top_hot_spots": top,
                "injected_member_rank": rank,
                "injected_member_is_top1": rank == 1,
            })
        # эффект внесения в сам период
        eff = ma.loc[period, metric] - mc.loc[period, metric]
        start_m = pd.Timestamp(p["start"]).strftime("%Y-%m")
        hist = mc.loc[:start_m].iloc[:-1]
        if ptype == "cash_gap":
            noise = hist["net_cash_flow"].std()
            snr = {"basis": "эффект / σ месячного чистого потока без проблемы",
                   "noise_sd": _r(noise), "effect_abs": _r(eff), "z": _r(abs(eff) / noise)}
        else:
            yoy = (hist[metric] - hist[metric].shift(12)).dropna()
            noise = yoy.std()
            snr = {"basis": "|эффект| / σ годовых разностей показателя (t - (t-12)) в истории до проблемы",
                   "noise_sd": _r(noise), "effect_abs": _r(eff),
                   "effect_pct": _r(eff / abs(mc.loc[period, metric]) * 100), "z": _r(abs(eff) / noise)}
        snr["difficulty"] = "easy" if snr["z"] >= 3 else ("medium" if snr["z"] >= 1.5 else "hard")
        prim = checks[0]
        support = {k: {"period": _r(ma.loc[period, k], 4), "baseline": _r(ma.loc[prim["baseline_period"], k], 4)}
                   for k in SUPPORTING}
        out.append({
            "problem_id": p["problem_id"], "set_id": meta["id"], "company_id": cid,
            "problem_type": ptype, "description_ru": p["description_ru"],
            "injected": {"mechanism": p["mechanism"], "start": p["start"], "end": p["end"],
                         "where": p["where"], "magnitude": p["magnitude"]},
            "period": period,
            "primary_baseline": {"baseline_period": prim["baseline_period"], "baseline_kind": prim["baseline_kind"]},
            "expected": {
                "anomaly": {"indicator_key": INDICATOR_FOR[ptype], "period": period,
                            "direction": "up" if ptype == "cost_growth" else "down"},
                "dominant_factor": p["expected_factor"],
                "acceptable_factors": p["acceptable_factors"],
                "hot_spot": {"dimension": dim, "member": member},
            },
            "checks": checks,
            "injected_effect_in_period": {"metric": metric, "actual": _r(ma.loc[period, metric]),
                                          "without_problem": _r(mc.loc[period, metric]), "effect_abs": _r(eff)},
            "signal_to_noise": snr,
            "supporting_metrics": support,
        })
    return out


def write_upload(meta, sales: pd.DataFrame, money: pd.DataFrame, folder: Path):
    up = meta["upload"]
    folder.mkdir(parents=True, exist_ok=True)
    files = []

    def chunks(df):
        d = pd.to_datetime(df["date"])
        if up["split"] == "year":
            for y in sorted(d.dt.year.unique()):
                yield str(y), df[d.dt.year == y]
        elif up["split"] == "half_year":
            h = d.dt.year.astype(str) + "_H" + np.where(d.dt.month <= 6, "1", "2")
            for k in sorted(h.unique()):
                yield k, df[h == k]
        else:
            yield "all", df

    for kind, df in (("sales", sales), ("money", money.drop(columns=["cost_class"], errors="ignore"))):
        for key, part in chunks(df):
            part = part.copy()
            if up["headers"] == "ru":
                if kind == "money":
                    part["direction"] = part["direction"].map(RU_DIRECTION)
                part = part.rename(columns=RU_SALES if kind == "sales" else RU_MONEY)
            # cost_class в файлах загрузки нет: его ставит импорт по таблице категорий
            name = f"{kind}_{key}.{up['format']}"
            path = folder / name
            if up["format"] == "csv":
                part.to_csv(path, index=False, encoding="utf-8")
            else:
                dcol = "Дата" if up["headers"] == "ru" else "date"
                part[dcol] = pd.to_datetime(part[dcol])
                with pd.ExcelWriter(path, engine="openpyxl", datetime_format="DD.MM.YYYY") as w:
                    part.to_excel(w, index=False, sheet_name=SHEET[kind])
            files.append({"file": f"upload/{name}", "kind": kind, "rows": int(len(part))})
    mapping = None
    if up["headers"] == "ru":
        # ColumnMapping v1.2.4: один файл на вид загрузки (kind), ключ — поле контракта, значение — заголовок.
        # Даты в XLSX записаны ячейками «дата», числа — числовыми ячейками, поэтому date_format и
        # decimal_separator не задаются (они нужны для текстовых значений).
        mapping = {}
        for kind, ru in (("sales", RU_SALES), ("money", RU_MONEY)):
            cols = sales.columns if kind == "sales" else [c for c in money.columns if c != "cost_class"]
            cm = {"kind": kind, "mapping": {k: v for k, v in ru.items() if k in cols}, "header_row": 1}
            if up["format"] == "xlsx":
                cm["sheet"] = SHEET[kind]
            if kind == "money":
                cm["direction_values"] = {d: [RU_DIRECTION[d]] for d in ("in", "out")}
            mapping[kind] = cm
            (folder / f"column_mapping_{kind}.json").write_text(json.dumps(cm, ensure_ascii=False, indent=2), "utf-8")
    return files, mapping


def write_dirty_case(sales: pd.DataFrame, folder: Path, seed: int):
    """Грязная выгрузка для проверки импорта: известные дефекты и ожидаемый итог."""
    rng = np.random.default_rng(seed)
    base = sales[sales["date"].str.startswith("2026-09")].reset_index(drop=True).copy()
    n = len(base)
    idx = rng.permutation(n)
    drop_sets = {"empty_product": idx[0:5], "invalid_date": idx[5:8], "non_numeric_quantity": idx[8:12],
                 "empty_amount": idx[12:15]}
    fix_sets = {"spaces_around_text": idx[15:30], "thousands_separator_in_amount": idx[30:60]}
    dup_src = idx[60:65]

    def fmt_num(x):
        return "" if pd.isna(x) else f"{x:.2f}".replace(".", ",")

    rows = []
    for i, r in base.iterrows():
        d = pd.Timestamp(r["date"]).strftime("%d.%m.%Y")
        prod, qty, amt = r["product"], fmt_num(r["quantity"]), fmt_num(r["amount"])
        if i in drop_sets["empty_product"]:
            prod = ""
        if i in drop_sets["invalid_date"]:
            d = "31.09.2026"
        if i in drop_sets["non_numeric_quantity"]:
            qty = "две"
        if i in drop_sets["empty_amount"]:
            amt = ""
        if i in fix_sets["spaces_around_text"]:
            prod = f"  {prod} "
        if i in fix_sets["thousands_separator_in_amount"] and amt:
            whole, frac = amt.split(",")
            amt = f"{int(whole):,}".replace(",", " ") + "," + frac
        rows.append([d, prod, qty, amt, "", r["channel"], fmt_num(r["unit_cost"])])
    for i in dup_src:  # точные дубли строк внутри файла: по контракту допустимы (dup_idx)
        rows.append(list(rows[i]))
    header = ["Дата", "Товар", "Кол-во", "Сумма, ₸", "Клиент", "Канал", "Себестоимость ед."]
    folder.mkdir(parents=True, exist_ok=True)
    lines = [";".join(header)]
    for k, r in enumerate(rows):
        lines.append(";".join(r))
        if k in (100, 400):
            lines.append("")  # пустые строки: не считаются строками данных [допущение]
    (folder / "sales_2026-09_dirty.csv").write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")

    n_drop = sum(len(v) for v in drop_sets.values())
    total = len(rows)
    kept = base.drop(index=np.concatenate(list(drop_sets.values())))
    dups = base.loc[dup_src]
    loaded = pd.concat([kept, dups])
    return {
        "case_id": "coffee_dirty_sales_2026_09",
        "file": "coffee/dirty/sales_2026-09_dirty.csv",
        "kind": "sales",
        "format": {"encoding": "UTF-8 с BOM", "delimiter": ";", "decimal": ",", "date_format": "DD.MM.YYYY",
                   "thousands_separator": "неразрывный пробел (U+00A0)", "headers": header},
        "column_mapping": {"Дата": "date", "Товар": "product", "Кол-во": "quantity", "Сумма, ₸": "amount",
                           "Клиент": "customer", "Канал": "channel", "Себестоимость ед.": "unit_cost"},
        "expected": {"rows_total": total, "rows_dropped": n_drop, "rows_loaded": total - n_drop,
                     "dropped_by_reason": {k: len(v) for k, v in drop_sets.items()},
                     "fixed_by_reason": {k: len(v) for k, v in fix_sets.items()},
                     "exact_duplicates_inside_file": len(dup_src),
                     "loaded_amount_sum": _r(loaded["amount"].sum()),
                     "loaded_quantity_sum": _r(loaded["quantity"].sum()),
                     "period_from": "2026-09", "period_to": "2026-09"},
        "rules_ru": [
            "Строка без товара, с несуществующей датой, нечисловым количеством или пустой суммой отбрасывается и попадает в issues.",
            "Пробелы по краям текста обрезаются, разделитель тысяч и десятичная запятая распознаются: такие строки загружаются.",
            "Точные дубли внутри одного файла сохраняются (dup_idx = 0, 1, ...).",
            "Пустые строки файла не считаются строками данных [допущение].",
            "Повторная загрузка того же файла не увеличивает число строк в базе (FR-11).",
        ],
    }


def main(out: Path, seed: int, contracts: Path | None = None):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    truth = {"generator_version": GENERATOR_VERSION, "contract_version": CONTRACT_VERSION, "seed": seed,
             "date_range": {"from": START, "to": END},
             "metric_definitions_source": "contracts/registries/indicator_registry.json (formula_ru), контракты v1.2.4",
             "metric_definitions": load_metric_definitions(contracts),
             "metric_assumptions": METRIC_ASSUMPTIONS,
             "sets": [], "problems": [], "normal_events": [], "importer_cases": []}
    for set_id in BUSINESSES:
        meta, cs, cm, s, m, opening = build_one(set_id, seed)
        cid = company_id(set_id)
        d = out / set_id
        (d / "canonical").mkdir(parents=True)
        (d / "reference").mkdir()
        cls = {(a, b): c for a, b, c in meta["category_map"]}
        m_canon = m.assign(cost_class=[cls[(a, b)] for a, b in zip(m["direction"], m["category"])])
        s.to_csv(d / "canonical/sales.csv", index=False, encoding="utf-8")
        m_canon.to_csv(d / "canonical/money.csv", index=False, encoding="utf-8")
        company = dict(meta["company"], company_id=cid, opening_balance=opening)
        company.setdefault("timezone", DEFAULT_TZ)
        (d / "company.json").write_text(json.dumps(company, ensure_ascii=False, indent=2), "utf-8")
        profile = {"company_id": cid, "name": company["name"], "industry": company["industry"],
                   "currency": company["currency"], "answers": meta["profile"], "card_text": meta["card_text"],
                   "card_source": "user", "version": 1, "updated_at": "2026-11-19T00:00:00+05:00",
                   "is_complete": len(meta["profile"]) == 9}
        (d / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), "utf-8")
        cmap = [{"direction": a, "category": b, "cost_class": c} for a, b, c in meta["category_map"]]
        (d / "category_map.json").write_text(json.dumps(cmap, ensure_ascii=False, indent=2), "utf-8")
        ma = monthly(s, m, meta["category_map"], opening)
        mc = monthly(cs, cm, meta["category_map"], opening)
        ma.to_csv(d / "reference/monthly_actual.csv")
        mc.to_csv(d / "reference/monthly_without_problems.csv")
        files, mapping = write_upload(meta, s, m_canon, d / "upload")
        probs = problem_truth(meta, cid, s, m, cs, cm, ma, mc, opening)
        truth["problems"] += probs
        truth["normal_events"] += [dict(e, set_id=set_id) for e in meta["normal_events"]]
        truth["sets"].append({
            "set_id": set_id, "title_ru": meta["title_ru"], "company_id": cid, "industry": company["industry"],
            "currency": company["currency"], "opening_balance": opening,
            "profile_answers": meta["profile"],
            "files": {"company": f"{set_id}/company.json", "profile": f"{set_id}/profile.json",
                      "category_map": f"{set_id}/category_map.json",
                      "canonical_sales": f"{set_id}/canonical/sales.csv",
                      "canonical_money": f"{set_id}/canonical/money.csv",
                      "upload": [dict(f, file=f"{set_id}/{f['file']}") for f in files],
                      # ColumnMapping по видам загрузки: {kind: путь}; None — файлы в заголовках контракта
                      "column_mapping": ({k: f"{set_id}/upload/column_mapping_{k}.json" for k in mapping}
                                         if mapping else None),
                      "monthly_actual": f"{set_id}/reference/monthly_actual.csv",
                      "monthly_without_problems": f"{set_id}/reference/monthly_without_problems.csv"},
            "upload_format": meta["upload"],
            "rows": {"sales": int(len(s)), "money": int(len(m))},
            "has_unit_cost": bool(s["unit_cost"].notna().any()),
            "has_customer": bool(s["customer"].notna().any()),
            "has_order_id": "order_id" in s.columns,
            "bases_r18": bases(s),
            "orders": dataclasses.asdict(meta["orders"]) if meta.get("orders") is not None else None,
            "problem_ids": [p["problem_id"] for p in probs],
        })
        if set_id == "coffee":
            truth["importer_cases"].append(write_dirty_case(s, d / "dirty", seed))
        print(f"{set_id}: sales={len(s)} money={len(m)} opening={opening:,.0f}")
    (out / "ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), "utf-8")
    return truth


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "sets")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--contracts", type=Path, default=None,
                    help="папка contracts (по умолчанию <репозиторий>/contracts)")
    a = ap.parse_args()
    main(a.out, a.seed, a.contracts)
