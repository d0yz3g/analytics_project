"""Прогон колеса на наборах Ч4.

    python3 -m experiments.wheel.run_ch4 --data data/sets --out experiments/wheel/results

Пишет для каждого набора: preliminary.json, snapshots.json (все полные месяцы), scores_table.csv
(месяц × ось), metrics_table.csv (сырые значения показателей); общий итог checks.json и summary.md.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from backend.wheel import BLOCKS, build_full, build_preliminary, company_data, load_rules

from .ch4 import (NORMAL_EVENT_MAX_DROP, SET_IDS, before_period, check_problem, load_ground_truth, load_set,
                  max_axis_drop, prev_month, event_periods, EVENT_AXES, problem_start)

FIXED_TS = "2026-12-04T00:00:00Z"


def run(data: Path, out: Path) -> dict:
    rules = load_rules()
    gt = load_ground_truth(data)
    out.mkdir(parents=True, exist_ok=True)
    result = {"rules_version": rules["version"], "rules_hash": rules["_hash"], "problems": [], "normal_events": [],
              "sets": {}}
    for sid in SET_IDS:
        s = load_set(data, sid)
        cd = company_data(s["sales"], s["money"], s["company"], s["category_map"])
        snaps, mrows = {}, []
        for p in cd.complete:
            snap, met = build_full(cd, s["profile"], p, rules, FIXED_TS, with_metrics=True)
            snaps[p] = snap
            mrows.append({"period": p, **met})
        d = out / sid
        d.mkdir(exist_ok=True)
        (d / "preliminary.json").write_text(json.dumps(build_preliminary(s["profile"], rules, FIXED_TS),
                                                       ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "snapshots.json").write_text(json.dumps(list(snaps.values()), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
        pd.DataFrame([{"period": p, **{a["block"]: a["score"] for a in sn["axes"]}} for p, sn in snaps.items()]) \
            .to_csv(d / "scores_table.csv", index=False)
        pd.DataFrame(mrows).to_csv(d / "metrics_table.csv", index=False, float_format="%.4f")
        result["sets"][sid] = {"periods": len(snaps), "coverage": {
            "customer_pct": round(cd.customer_coverage, 1), "channel_pct": round(cd.channel_coverage, 1),
            "counterparty_pct": round(cd.counterparty_coverage, 1), "inflow_pct": round(cd.inflow_coverage, 1)},
            "sources_last": {a["block"]: a["source"] for a in snaps[cd.complete[-1]]["axes"]},
            "mismatches_last": {a["block"]: a["mismatch"] for a in snaps[cd.complete[-1]]["axes"] if a["mismatch"]}}
        for pr in [p for p in gt["problems"] if p["set_id"] == sid]:
            chk = check_problem(pr, snaps[pr["period"]], snaps[before_period(pr)])
            chk["scores"] = {a["block"]: a["score"] for a in snaps[pr["period"]]["axes"]}
            chk["scores_before"] = {a["block"]: a["score"] for a in snaps[before_period(pr)]["axes"]}
            result["problems"].append(chk)
        for ev in [e for e in gt["normal_events"] if e["set_id"] == sid]:
            months, reason = event_periods(ev, s)
            if ev["period"] is None:  # месяцы из данных: только до начала внесённой проблемы
                st = problem_start(gt, sid)
                months = [p for p in months if st is None or p < st]
            months = [p for p in months if p in snaps and prev_month(p) in snaps]
            axes = EVENT_AXES.get(ev["code"])
            if not months:
                result["normal_events"].append({"code": ev["code"], "set_id": sid, "period": ev["period"],
                                                "checked": False, "reason": reason or "нет снимков"})
                continue
            for p in months:
                blk, drop = max_axis_drop(snaps[p], snaps[prev_month(p)], axes)
                ablk, adrop = max_axis_drop(snaps[p], snaps[prev_month(p)])
                result["normal_events"].append({"code": ev["code"], "set_id": sid, "period": p, "checked": True,
                                                "axes": axes or "all", "max_drop_axis": blk,
                                                "max_drop": round(drop, 2), "all_axes_max_drop_axis": ablk,
                                                "all_axes_max_drop": round(adrop, 2),
                                                "passed": drop <= NORMAL_EVENT_MAX_DROP})
    (out / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.md").write_text(summary_md(result), encoding="utf-8")
    return result


def summary_md(r: dict) -> str:
    L = [f"# Колесо баланса на наборах Ч4 (правила {r['rules_version']}, {r['rules_hash']})", "",
         "## Внесённые проблемы", "",
         "| Набор | Проблема | Месяц | Ожидаемая/допустимые | Две самые низкие | Два наибольших падения | Итог |",
         "|---|---|---|---|---|---|---|"]
    for c in r["problems"]:
        low = ", ".join(f"{b} {c['scores'][b]}" for b in c["lowest2"])
        dr = ", ".join(f"{b} −{d:.1f}" for b, d in c["drops2"])
        L.append(f"| {c['problem_id'].split('_')[0]} | {c['problem_id']} | {c['period']} (до: {c['before']}) | "
                 f"{' / '.join(c['targets'])} | {low} | {dr} | {'да' if c['passed'] else 'НЕТ'} |")
    L += ["", f"## Нормальные события (порог падения {NORMAL_EVENT_MAX_DROP} балла)", "",
          "| Набор | Событие | Месяц | Проверяемые оси | Наибольшее падение | Итог | Справочно: по всем осям |",
          "|---|---|---|---|---|---|---|"]
    for e in r["normal_events"]:
        if e["checked"]:
            ax = "все" if e["axes"] == "all" else ", ".join(e["axes"])
            L.append(f"| {e['set_id']} | {e['code']} | {e['period']} | {ax} | {e['max_drop_axis'] or '—'} "
                     f"{e['max_drop']} | {'да' if e['passed'] else 'НЕТ'} | {e['all_axes_max_drop_axis'] or '—'} "
                     f"{e['all_axes_max_drop']} |")
        else:
            L.append(f"| {e['set_id']} | {e['code']} | — | — | не проверялось: {e['reason']} | — | — |")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/sets")
    ap.add_argument("--out", default="experiments/wheel/results")
    a = ap.parse_args()
    r = run(Path(a.data), Path(a.out))
    print(summary_md(r))


if __name__ == "__main__":
    main()
