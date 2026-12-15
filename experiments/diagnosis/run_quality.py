"""Прогон качества диагностики на наборах Ч4.

python3 -m experiments.diagnosis.run_quality --data data --out experiments/diagnosis/results

Найдено (сценарий нашёл внесённую проблему) = одновременно:
  1) статус «confirmed» (ухудшение значимо с учётом сезонности);
  2) доминирующий фактор разложения входит в expected.acceptable_factors;
  3) эталонная горячая точка (dimension, member) — первая в своём разрезе.
Дополнительно: место эталонной точки в общем списке hot_spots и попадание ожидаемой
гипотезы в первые 1 и 3 (ожидаемая гипотеза задана автором Ч8 по описанию проблемы [допущение]).

Ложное срабатывание = статус «confirmed» на месяце без внесённой проблемы: все месяцы
набора от 2025-01 до месяца перед началом его проблемы × 4 сценария × 2 базы.
Отдельно — «нормальные события» Ч4 (сезонность, capex, кредит, премия), месяц события и следующий.
Абляции: без профиля, без сезонности. Чувствительность: порог z = 2,0 / 2,5 / 3,0.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from backend.diagnosis import DiagnosisConfig, diagnose, rule_errors, schema_errors
from backend.monitoring.prepare import period_range, shift_period
from experiments.diagnosis.ch4_sets import load_ground_truth, prepared

PROBLEM_TYPES = ("sales_drop", "profit_drop", "cash_gap", "cost_growth")
KINDS = ("prev_period", "same_period_last_year")
EXPECTED_HYP = {  # [допущение] по описанию проблемы в ground_truth.json
    "coffee_sales_drop_delivery": ["h_sales_drop_channel_drop"],
    "stroymat_profit_drop_supplier_price": ["h_profit_drop_supplier_price", "h_profit_drop_purchase_price_growth"],
    "agency_cash_gap_client_nonpayment": ["h_cash_gap_receivables_delay"],
    "mebel_cost_growth_logistics": ["h_cost_growth_logistics_cost_growth", "h_cost_growth_supplier_tariff"],
    "cosmetics_sales_drop_premium_mix": ["h_sales_drop_premium_shift"],
}
NORMAL_EVENT_TYPES = {
    "summer_cold_drinks": ["sales_drop"], "price_revision": ["sales_drop"],
    "winter_low_season": ["sales_drop", "profit_drop"], "capex_loader": ["cost_growth", "cash_gap", "profit_drop"],
    "bonus_december": ["cost_growth", "profit_drop", "cash_gap"], "capex_cnc": ["cost_growth", "cash_gap", "profit_drop"],
    "loan": ["cash_gap", "cost_growth"], "december_peak": ["sales_drop", "profit_drop"],
    "march_8": ["sales_drop", "profit_drop"], "sunscreen_summer": ["sales_drop"],
}
VARIANTS = {"full": dict(use_profile=True, seasonality=True),
            "no_profile": dict(use_profile=False, seasonality=True),
            "no_seasonality": dict(use_profile=True, seasonality=False)}


def dominant(dec: list[dict], headline_change: float, problem_type: str) -> str | None:
    """Фактор с наибольшим вкладом в сторону изменения (для cash_gap — в сторону ухудшения)."""
    if not dec:
        return None
    total = sum(d["contribution_abs"] for d in dec) if problem_type == "cash_gap" else headline_change
    sign = 1 if total >= 0 else -1
    return max(dec, key=lambda d: d["contribution_abs"] * sign)["factor"]


def run_one(data_dir, set_id, pt, period, kind, variant, cfg):
    data, ans, pv = prepared(data_dir, set_id)
    v = VARIANTS[variant]
    c = cfg if v["seasonality"] else replace(cfg, use_seasonality=False)
    return diagnose(data, pt, period, kind, ans, pv, use_profile=v["use_profile"], config=c,
                    diagnosis_id="00000000-0000-4000-8000-000000000000", created_at="2026-11-23T00:00:00Z")


def eval_positive(data_dir, pr, check, variant, cfg) -> dict:
    r = run_one(data_dir, pr["set_id"], pr["problem_type"], pr["period"], check["baseline_kind"], variant, cfg)
    d = r.diagnosis
    exp = pr["expected"]
    dom = dominant(d["decomposition"], d["headline"]["change_abs"], pr["problem_type"])
    hs = d["hot_spots"]
    tgt = (exp["hot_spot"]["dimension"], exp["hot_spot"]["member"])
    in_dim = [h for h in hs if h["dimension"] == tgt[0]]
    overall = next((i + 1 for i, h in enumerate(hs) if (h["dimension"], h["member"]) == tgt), None)
    member_rank = next((i + 1 for i, h in enumerate(hs) if h["member"] == tgt[1]), None)
    codes = [h["code"] for h in d["hypotheses"]]
    eh = EXPECTED_HYP.get(pr["problem_id"], [])
    hyp_rank = next((i + 1 for i, c in enumerate(codes) if c in eh), None)
    ok_status = r.assessment["status"] == "confirmed"
    ok_factor = dom in exp["acceptable_factors"]
    ok_spot = bool(in_dim) and in_dim[0]["member"] == tgt[1]
    gt_head = check["headline"]
    return {
        "problem_id": pr["problem_id"], "problem_type": pr["problem_type"], "variant": variant,
        "baseline_kind": check["baseline_kind"], "primary": check["baseline_kind"] == pr["primary_baseline"]["baseline_kind"],
        "status": r.assessment["status"], "z": (r.assessment["expected"] or {}).get("z"),
        "dominant_factor": dom, "factor_ok": ok_factor, "hot_spot_top1_in_dimension": ok_spot,
        "hot_spot_overall_rank": overall, "member_overall_rank": member_rank, "dimension_built": bool(r.diagnosis["hot_spots"]) and tgt[0] in r.assessment["dimensions_used"],
        "hypothesis_rank": hyp_rank, "hypotheses": codes,
        "found": ok_status and ok_factor and ok_spot,
        "headline_matches_gt": abs(d["headline"]["change_abs"] - gt_head["change_abs"]) < 0.05,
        "schema_errors": schema_errors(d), "rule_errors": rule_errors(d),
    }


def negative_periods(gt, set_id) -> list[str]:
    starts = [p["injected"]["start"][:7] for p in gt["problems"] if p["set_id"] == set_id]
    last = shift_period(min(starts), -1)
    return period_range("2025-01", last)


def eval_negatives(data_dir, gt, variant, cfg) -> dict:
    rows = []
    for s in gt["sets"]:
        for p in negative_periods(gt, s["set_id"]):
            for pt in PROBLEM_TYPES:
                for kind in KINDS:
                    r = run_one(data_dir, s["set_id"], pt, p, kind, variant, cfg)
                    rows.append({"set_id": s["set_id"], "period": p, "problem_type": pt, "baseline_kind": kind,
                                 "status": r.assessment["status"], "z": (r.assessment["expected"] or {}).get("z"),
                                 "schema_ok": not schema_errors(r.diagnosis), "rules_ok": not rule_errors(r.diagnosis)})
    return summarize_neg(rows)


def summarize_neg(rows) -> dict:
    n = len(rows)
    fa = [x for x in rows if x["status"] == "confirmed"]
    by_type = {}
    for pt in PROBLEM_TYPES:
        sub = [x for x in rows if x["problem_type"] == pt]
        by_type[pt] = {"runs": len(sub), "false_alarms": sum(x["status"] == "confirmed" for x in sub),
                       "rate": round(sum(x["status"] == "confirmed" for x in sub) / len(sub), 4) if sub else None}
    by_status = {}
    for x in rows:
        by_status[x["status"]] = by_status.get(x["status"], 0) + 1
    return {"runs": n, "false_alarms": len(fa), "false_alarm_rate": round(len(fa) / n, 4) if n else None,
            "by_problem_type": by_type, "by_status": by_status,
            "schema_failures": sum(not x["schema_ok"] for x in rows), "rule_failures": sum(not x["rules_ok"] for x in rows),
            "false_alarm_list": fa}


def eval_normal_events(data_dir, gt, variant, cfg) -> dict:
    rows = []
    for ev in gt["normal_events"]:
        if not ev["period"]:
            continue
        sid = ev["set_id"]
        starts = [p["injected"]["start"][:7] for p in gt["problems"] if p["set_id"] == sid]
        for p in (ev["period"], shift_period(ev["period"], 1)):
            if p >= min(starts):
                continue
            for pt in NORMAL_EVENT_TYPES.get(ev["code"], PROBLEM_TYPES):
                for kind in KINDS:
                    r = run_one(data_dir, sid, pt, p, kind, variant, cfg)
                    rows.append({"event": ev["code"], "set_id": sid, "period": p, "problem_type": pt,
                                 "baseline_kind": kind, "status": r.assessment["status"],
                                 "z": (r.assessment["expected"] or {}).get("z"),
                                 "raw_change_pct": r.diagnosis["headline"]["change_pct"]})
    fa = [x for x in rows if x["status"] == "confirmed"]
    return {"runs": len(rows), "false_alarms": len(fa), "false_alarm_rate": round(len(fa) / len(rows), 4) if rows else None,
            "explained_as_expected": sum(x["status"] == "expected_change" for x in rows), "rows": rows}


def summarize_pos(rows) -> dict:
    prim = [x for x in rows if x["primary"]]
    f = lambda xs, k: round(sum(bool(x[k]) for x in xs) / len(xs), 4) if xs else None
    return {"checks": len(rows), "primary_checks": len(prim),
            "recall_primary": f(prim, "found"), "recall_all_baselines": f(rows, "found"),
            "status_confirmed_primary": round(sum(x["status"] == "confirmed" for x in prim) / len(prim), 4) if prim else None,
            "factor_ok_primary": f(prim, "factor_ok"), "hot_spot_top1_primary": f(prim, "hot_spot_top1_in_dimension"),
            "hot_spot_overall_top1_primary": round(sum(x["hot_spot_overall_rank"] == 1 for x in prim) / len(prim), 4) if prim else None,
            "member_overall_top1_primary": round(sum(x["member_overall_rank"] == 1 for x in prim) / len(prim), 4) if prim else None,
            "hypothesis_top1_primary": round(sum(x["hypothesis_rank"] == 1 for x in prim) / len(prim), 4) if prim else None,
            "hypothesis_top3_primary": round(sum((x["hypothesis_rank"] or 99) <= 3 for x in prim) / len(prim), 4) if prim else None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="experiments/diagnosis/results")
    ap.add_argument("--quick", action="store_true", help="без чувствительности к порогу")
    a = ap.parse_args(argv)
    data_dir = str(Path(a.data))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    gt = load_ground_truth(data_dir)
    cfg = DiagnosisConfig()
    report = {"config": cfg.__dict__, "variants": {}}
    for variant in VARIANTS:
        pos = [eval_positive(data_dir, pr, ch, variant, cfg) for pr in gt["problems"] for ch in pr["checks"]]
        neg = eval_negatives(data_dir, gt, variant, cfg)
        nev = eval_normal_events(data_dir, gt, variant, cfg)
        report["variants"][variant] = {"positives": pos, "positives_summary": summarize_pos(pos),
                                       "negatives": {k: v for k, v in neg.items()}, "normal_events": nev}
        print(variant, summarize_pos(pos), "FA", neg["false_alarms"], "/", neg["runs"],
              "events FA", nev["false_alarms"], "/", nev["runs"])
    if not a.quick:
        sens = []
        for z in (2.0, 2.5, 3.0):
            c = replace(cfg, z_threshold=z)
            pos = [eval_positive(data_dir, pr, ch, "full", c) for pr in gt["problems"] for ch in pr["checks"]]
            neg = eval_negatives(data_dir, gt, "full", c)
            sens.append({"z_threshold": z, **summarize_pos(pos), "false_alarm_rate": neg["false_alarm_rate"],
                         "false_alarms": neg["false_alarms"], "runs": neg["runs"]})
            print("z", z, sens[-1]["recall_primary"], sens[-1]["false_alarm_rate"])
        report["sensitivity"] = sens
    # примеры контрактов по каждой проблеме (основная база, полный вариант)
    ex = out / "examples"
    ex.mkdir(exist_ok=True)
    for pr in gt["problems"]:
        data, ans, pv = prepared(data_dir, pr["set_id"])
        r = diagnose(data, pr["problem_type"], pr["period"], pr["primary_baseline"]["baseline_kind"], ans, pv,
                     diagnosis_id="00000000-0000-4000-8000-000000000001", created_at="2026-11-23T00:00:00Z")
        # полный внутренний результат (контракт + внутренняя оценка + факты для Ч9)
        (ex / f"{pr['problem_id']}.json").write_text(json.dumps({**r.to_dict(), "facts": r.facts}, ensure_ascii=False, indent=2), encoding="utf-8")
        # чистый контракт Diagnosis v1.2.2 в формате contracts/examples (для Ч3)
        (ex / f"diagnosis.{pr['problem_id']}.example.json").write_text(
            json.dumps(r.diagnosis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "quality.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (out / "quality_summary.md").write_text(render_md(report), encoding="utf-8")
    return report


def render_md(rep) -> str:
    L = ["# Качество диагностики на наборах Ч4", ""]
    L += ["| Вариант | Найдено (осн. база) | Найдено (обе базы) | Статус | Фактор | Точка top-1 в разрезе | Точка top-1 в списке | Участник top-1 в списке | Гипотеза top-1 | top-3 | Ложные срабатывания | Нормальные события |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for v, r in rep["variants"].items():
        s, n, e = r["positives_summary"], r["negatives"], r["normal_events"]
        L.append(f"| {v} | {s['recall_primary']} | {s['recall_all_baselines']} | {s['status_confirmed_primary']} | {s['factor_ok_primary']} | "
                 f"{s['hot_spot_top1_primary']} | {s['hot_spot_overall_top1_primary']} | {s['member_overall_top1_primary']} | {s['hypothesis_top1_primary']} | {s['hypothesis_top3_primary']} | "
                 f"{n['false_alarms']}/{n['runs']} ({n['false_alarm_rate']}) | {e['false_alarms']}/{e['runs']} |")
    L += ["", "## Внесённые проблемы (вариант full)", "",
          "| Проблема | База | Статус | z | Фактор | Точка в разрезе | Место в списке | Гипотеза | Найдено |", "|---|---|---|---|---|---|---|---|---|"]
    for x in rep["variants"]["full"]["positives"]:
        z = "—" if x["z"] is None else f"{x['z']:.2f}"
        L.append(f"| {x['problem_id']} | {x['baseline_kind']}{' (осн.)' if x['primary'] else ''} | {x['status']} | {z} | {x['dominant_factor']} "
                 f"| {'да' if x['hot_spot_top1_in_dimension'] else 'нет'} | {x['hot_spot_overall_rank']} | {x['hypothesis_rank']} | {'да' if x['found'] else 'нет'} |")
    L += ["", "## Ложные срабатывания по сценариям (full)", "", "| Сценарий | Запусков | Ложных | Доля |", "|---|---|---|---|"]
    for pt, t in rep["variants"]["full"]["negatives"]["by_problem_type"].items():
        L.append(f"| {pt} | {t['runs']} | {t['false_alarms']} | {t['rate']} |")
    fa = rep["variants"]["full"]["negatives"]["false_alarm_list"]
    if fa:
        L += ["", "Ложные срабатывания (full): " + "; ".join(f"{x['set_id']} {x['period']} {x['problem_type']} {x['baseline_kind']}" for x in fa)]
    if "sensitivity" in rep:
        L += ["", "## Чувствительность к порогу z (full)", "", "| z | Найдено (осн.) | Найдено (обе) | Ложные |", "|---|---|---|---|"]
        for s in rep["sensitivity"]:
            L.append(f"| {s['z_threshold']} | {s['recall_primary']} | {s['recall_all_baselines']} | {s['false_alarms']}/{s['runs']} ({s['false_alarm_rate']}) |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
