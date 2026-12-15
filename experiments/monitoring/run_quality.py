"""Прогон мониторинга на наборах Ч4 (data/sets/<id>/) и метрики качества для диплома.

Запуск (из корня репозитория):
    python3 -m experiments.monitoring.run_quality --data data --out experiments/monitoring/results

Что считается:
 1. Показатели против reference/monthly_actual.csv (допуск 0,01). Сверяются выданные записи
    Indicator по всем 29 ключам реестра (пустая ячейка эталона = показатель не выдан, и наоборот)
    и разбивка денег по классам (in_*, out_*).
 2. Отклонения по ground_truth.json:
    * problems: найдено ли отклонение в месяце проблемы по ожидаемому показателю и в нужную
      сторону; что ещё сработало в этом месяце; первое срабатывание после начала проблемы;
    * ложные срабатывания до начала проблемы (доля от числа проверок «показатель × месяц»);
    * normal_events: что сработало в месяце нормального события.
    Абляция: тот же детектор без сезонного предсказателя (use_seasonal=False) и без правила
    малого объёма (low_volume_sales=None). Отклонения делятся по better реестра (R20) на тревоги,
    «лучше ожидаемого» и нейтральные — только для отчёта, детектор от better не зависит.
 3. Прогноз: MAE выбранного метода и всех методов против наивной модели на скользящем начале
    прогноза; отдельно на «чистом» отрезке до начала проблемы.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.monitoring import AnomalyConfig, ForecastConfig, run_monitoring  # noqa: E402
from backend.monitoring.anomalies import detect  # noqa: E402
from backend.monitoring.registry import BY_KEY, KEYS  # noqa: E402
from backend.monitoring.forecast import forecast_series, to_forecast_contract  # noqa: E402
from experiments.monitoring.ch4_loader import available_sets, load_ground_truth, load_set  # noqa: E402

TOL = 0.01
CASH_KEYS = frozenset({"cash_in", "cash_out", "net_cash_flow", "cash_balance"})
# События, суть которых — движение денег: срабатывание по денежным показателям верно отражает факт
CASH_EVENTS = frozenset({"capex_loader", "capex_cnc", "loan"})


# ---------- 1. сверка с эталоном ----------

def flow_breakdown(money: pd.DataFrame) -> pd.DataFrame:
    m = money.assign(period=pd.to_datetime(money["date"]).dt.strftime("%Y-%m"),
                     col=money["direction"] + "_" + money["cost_class"])
    return m.pivot_table(index="period", columns="col", values="amount", aggfunc="sum", fill_value=0.0)


def issued_table(indicators: list[dict], periods: list[str]) -> pd.DataFrame:
    """Таблица «месяц × ключ» из выданных записей Indicator; не выданный показатель = NaN."""
    df = pd.DataFrame(indicators)
    t = df.pivot(index="period", columns="key", values="value") if len(df) else pd.DataFrame()
    return t.reindex(index=periods, columns=list(KEYS)).astype(float)


def compare_reference(issued: pd.DataFrame, ref: pd.DataFrame | None, money: pd.DataFrame) -> dict:
    if ref is None:
        return {"available": False}
    ref = ref.set_index(ref["period"].astype(str).str[:7]).drop(columns="period")
    mine = issued.join(flow_breakdown(money), how="left")
    out = {"available": True, "tolerance": TOL, "keys": {}, "not_compared": [],
           "registry_keys_missing_in_reference": [k for k in KEYS if k not in ref.columns]}
    for key in ref.columns:
        if key not in mine.columns:
            if key.startswith(("in_", "out_")):  # класса нет в данных: эталон должен быть нулевым
                mine[key] = 0.0
            else:
                out["not_compared"].append(key)
                continue
        r = pd.to_numeric(ref[key], errors="coerce")
        m = mine[key].reindex(r.index)
        both = r.notna() & m.notna()
        diff = (m[both] - r[both]).abs()
        over = diff[diff > TOL]
        missing = r.notna() & m.isna()       # в эталоне есть, мониторинг не выдал
        extra = r.isna() & m.notna()         # в эталоне пусто, мониторинг выдал
        rec = {"periods": int(both.sum()), "empty_both": int((r.isna() & m.isna()).sum()),
               "max_abs_diff": float(diff.max()) if len(diff) else 0.0,
               "over_tolerance": {p: {"monitoring": float(m[p]), "reference": float(r[p])} for p in over.index},
               "missing_in_monitoring": sorted(missing.index[missing]),
               "extra_in_monitoring": sorted(extra.index[extra]),
               "pass": bool(len(over) == 0 and not missing.any() and not extra.any())}
        out["keys"][key] = rec
    out["registry_keys_compared"] = sum(k in out["keys"] for k in KEYS)
    out["all_pass"] = all(v["pass"] for v in out["keys"].values()) and not out["not_compared"]
    out["failed_keys"] = [k for k, v in out["keys"].items() if not v["pass"]]
    return out


# ---------- 2. отклонения ----------

def r20_kind(a: dict) -> str:
    """R20: alarm — против хорошего направления, better — «лучше ожидаемого», neutral — better = null."""
    b = BY_KEY[a["indicator_key"]].better
    return "neutral" if b is None else ("better" if a["direction"] == b else "alarm")


def _brief(a: dict) -> dict:
    d = {k: a.get(k) for k in ("indicator_key", "period", "direction", "severity", "actual",
                               "expected", "expected_low", "expected_high")}
    d["r20"] = r20_kind(a)
    return d


def _by(xs: list[dict], field) -> dict:
    out: dict = {}
    for a in xs:
        k = field(a)
        out[k] = out.get(k, 0) + 1
    return out


def _z(details: list[dict], key: str, period: str):
    d = next((d for d in details if d["indicator_key"] == key and d["period"] == period), None)
    if d is None:
        return None
    return {"z": None if d["z"] is None else round(float(d["z"]), 2),
            "materiality": None if d["materiality"] is None else round(float(d["materiality"]), 4),
            "method": d["method"], "expected": None if d["expected"] is None else round(float(d["expected"]), 2)}


def eval_problem(pr: dict, anoms: list[dict], details: list[dict]) -> dict:
    exp = pr["expected"]["anomaly"]
    start = pr["injected"]["start"][:7]
    period = pr["period"]
    key, direction = exp["indicator_key"], exp["direction"]
    in_month = [a for a in anoms if a["period"] == period]
    exact = next((a for a in in_month if a["indicator_key"] == key and a["direction"] == direction), None)
    same_key = [a for a in anoms if a["indicator_key"] == key and a["direction"] == direction and a["period"] >= start]
    first = min(same_key, key=lambda a: a["period"]) if same_key else None
    return {
        "problem_id": pr["problem_id"], "problem_type": pr["problem_type"],
        "start_month": start, "period": period, "expected": exp,
        "difficulty": pr.get("signal_to_noise", {}).get("difficulty"),
        "gt_z": pr.get("signal_to_noise", {}).get("z"),
        "found_exact": exact is not None,
        "found_severity": exact["severity"] if exact else None,
        "detector_on_expected_key": _z(details, key, period),
        "any_anomaly_in_period": bool(in_month),
        "anomalies_in_period": [_brief(a) for a in in_month],
        "first_detection_on_key": first["period"] if first else None,
        "between_start_and_period": [_brief(a) for a in anoms if start <= a["period"] < period],
    }


def eval_set_anomalies(anoms, details, problems: list[dict], events: list[dict]) -> dict:
    start = min((p["injected"]["start"][:7] for p in problems), default=None)
    event_periods = {e["period"] for e in events if e.get("period")}
    before = [a for a in anoms if start is None or a["period"] < start]
    tests_before = [d for d in details if start is None or d["period"] < start]
    ev = []
    for e in events:
        if not e.get("period"):
            ev.append({"code": e["code"], "period": None, "flagged": [], "false": None,
                       "note": "событие не привязано к месяцу; входит в общий счёт ложных срабатываний"})
            continue
        fl = [a for a in anoms if a["period"] == e["period"]]
        false = [a for a in fl if not (e["code"] in CASH_EVENTS and a["indicator_key"] in CASH_KEYS)]
        ev.append({"code": e["code"], "period": e["period"], "text_ru": e.get("text_ru"),
                   "flagged": [_brief(a) for a in fl], "false": len(false),
                   "cash_movement_flags": len(fl) - len(false)})
    return {
        "problems": [eval_problem(p, anoms, details) for p in problems],
        "first_problem_start": start,
        "anomalies_total": len(anoms),
        "false_alarms_before_start": len(before),
        "false_alarms_before_start_in_event_months": sum(a["period"] in event_periods for a in before),
        "tests_before_start": len(tests_before),
        "false_alarm_rate": len(before) / len(tests_before) if tests_before else None,
        "false_alarms_by_severity": _by(before, lambda a: a["severity"]),
        "false_alarms_by_r20": _by(before, r20_kind),
        "false_alarms_medium_high": sum(a["severity"] != "low" for a in before),
        "false_alarms": [_brief(a) for a in before],
        "normal_events": ev,
    }


# ---------- 3. прогноз ----------

def eval_forecasts(table: pd.DataFrame, full: list[str], start: str | None) -> dict:
    res = {"full": {}, "clean": {}}
    cfg = ForecastConfig()
    for key in cfg.keys:
        if key not in table.columns:
            continue
        s = table.loc[full, key].dropna()
        for label, ser in (("full", s), ("clean", s[s.index < start] if start else s)):
            fc = forecast_series(key, list(ser.index), ser.to_numpy(), cfg) if len(ser) else None
            if fc:
                rec = to_forecast_contract(fc, cfg)
                res[label][key] = {"method": fc["method"], "beats_naive": fc["beats_naive"],
                                   "contract_backtest": rec.get("backtest") if rec else None,
                                   "rel_mae_naive": fc["backtest"][fc["method"]].get("rel_mae_naive"),
                                   "backtest": fc["backtest"], "train_to": fc["train_to"]}
    return res


# ---------- прогон ----------

def run(data_dir: Path, out_dir: Path, only: list[str] | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    gt = load_ground_truth(data_dir)
    report = {"data_dir": str(data_dir), "generator_version": gt.get("generator_version"),
              "contract_version": gt.get("contract_version"), "sets": {}}
    for sid in available_sets(data_dir):
        if only and sid not in only:
            continue
        d = load_set(data_dir, sid)
        problems = [p for p in gt.get("problems", []) if p["set_id"] == sid]
        events = [e for e in gt.get("normal_events", []) if e["set_id"] == sid]
        res = run_monitoring(d["sales"], d["money"], d["company"], category_map=d["category_map"])
        abl, abl_det = detect(res.table, res.complete_periods, AnomalyConfig(use_seasonal=False))
        nolv, nolv_det = detect(res.table, res.complete_periods, AnomalyConfig(low_volume_sales=None))
        an = eval_set_anomalies(res.anomalies, res.anomaly_details, problems, events)
        an_ab = eval_set_anomalies(abl, abl_det, problems, events)
        an_nolv = eval_set_anomalies(nolv, nolv_det, problems, events)
        fc = eval_forecasts(res.table, res.complete_periods, an["first_problem_start"])
        so = out_dir / sid
        so.mkdir(exist_ok=True)
        res.table.round(4).to_csv(so / "indicators_table.csv")
        (so / "indicators.json").write_text(json.dumps(res.indicators, ensure_ascii=False), encoding="utf-8")
        pd.DataFrame(res.anomalies).to_csv(so / "anomalies.csv", index=False)
        pd.DataFrame(res.anomaly_details).to_csv(so / "anomaly_details.csv", index=False)
        pd.DataFrame(res.indicators).to_csv(so / "indicators_issued.csv", index=False)
        (so / "forecasts.json").write_text(json.dumps(res.forecasts, ensure_ascii=False, indent=1), encoding="utf-8")
        (so / "forecast_details.json").write_text(json.dumps(res.forecast_details, ensure_ascii=False, indent=1),
                                                  encoding="utf-8")
        report["sets"][sid] = {
            "rows": {"sales": len(d["sales"]), "money": len(d["money"])},
            "periods": [res.periods[0], res.periods[-1]] if res.periods else None,
            "complete_periods_to": res.complete_periods[-1] if res.complete_periods else None,
            "data_quality": res.data_quality,
            "indicators_count": len(res.indicators),
            "reference": compare_reference(issued_table(res.indicators, res.periods), d["reference"], d["money"]),
            "period_complete_false": sorted({r["period"] for r in res.indicators if not r["period_complete"]}),
            "low_volume": res.low_volume,
            "anomalies": an, "anomalies_no_seasonal": an_ab, "anomalies_no_low_volume_cap": an_nolv,
            "anomaly_list": res.anomalies,
            "forecast": fc,
        }
    report["summary"] = summarize(report)
    (out_dir / "quality.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=float),
                                          encoding="utf-8")
    (out_dir / "quality_summary.md").write_text(to_markdown(report), encoding="utf-8")
    return report


def summarize(report: dict) -> dict:
    S = report["sets"]

    def agg(part):
        probs = [p for v in S.values() for p in v[part]["problems"]]
        fa = sum(v[part]["false_alarms_before_start"] for v in S.values())
        tests = sum(v[part]["tests_before_start"] for v in S.values())
        ev = [e for v in S.values() for e in v[part]["normal_events"] if e["period"]]
        return {"problems": len(probs), "found_exact": sum(p["found_exact"] for p in probs),
                "any_in_period": sum(p["any_anomaly_in_period"] for p in probs),
                "false_alarms_before_start": fa, "tests_before_start": tests,
                "false_alarms_medium_high": sum(v[part]["false_alarms_medium_high"] for v in S.values()),
                "false_alarm_rate": fa / tests if tests else None,
                "normal_events_with_period": len(ev),
                "normal_events_with_false_flags": sum(e["false"] > 0 for e in ev),
                "normal_event_false_flags": sum(e["false"] for e in ev)}

    rel, beats = {}, {}
    for v in S.values():
        for part in ("full", "clean"):
            for f in v["forecast"][part].values():
                beats.setdefault(part, []).append(bool(f["beats_naive"]))
                if f["rel_mae_naive"] is not None:
                    rel.setdefault(part, {}).setdefault("selected", []).append(f["rel_mae_naive"])
                for m, bt in f["backtest"].items():
                    if bt.get("rel_mae_naive") is not None:
                        rel.setdefault(part, {}).setdefault(m, []).append(bt["rel_mae_naive"])
    return {
        "reference_all_pass": all(v["reference"].get("all_pass", False) for v in S.values()),
        "reference_failed": {k: v["reference"]["failed_keys"] for k, v in S.items() if v["reference"]["failed_keys"]},
        "anomalies_seasonal": agg("anomalies"), "anomalies_no_seasonal": agg("anomalies_no_seasonal"),
        "anomalies_no_low_volume_cap": agg("anomalies_no_low_volume_cap"),
        "low_volume_sets": [k for k, v in S.items() if v["low_volume"].get("applies")],
        "forecast_median_rel_mae_naive": {part: {m: float(np.median(x)) for m, x in d.items()} for part, d in rel.items()},
        "forecast_series": {part: len(x) for part, x in beats.items()},
        "forecast_share_beats_naive": {part: sum(x) / len(x) if x else None for part, x in beats.items()},
    }


def _f(x, nd=3):
    if x is None:
        return "—"
    if isinstance(x, bool):
        return "да" if x else "нет"
    return f"{x:.{nd}f}" if isinstance(x, float) else str(x)


def to_markdown(r: dict) -> str:
    s = r["summary"]
    L = ["# Мониторинг (Ч7): качество на наборах Ч4", "",
         f"Данные: `{r['data_dir']}`, генератор {r['generator_version']}, контракты {r['contract_version']}.", ""]
    L += ["## 1. Показатели против reference/monthly_actual.csv (допуск 0,01; пустая ячейка = не выдан)", "",
          "| Набор | Источник cogs | Счёт продаж | Ключей реестра сверено | Ячеек «пусто = пусто» | Макс. расхождение | Неполный месяц | Итог |",
          "|---|---|---|---|---|---|---|---|"]
    for sid, v in r["sets"].items():
        ref = v["reference"]
        dq = v["data_quality"]
        mx = max((k["max_abs_diff"] for k in ref["keys"].values()), default=0.0)
        empty = sum(k["empty_both"] for kk, k in ref["keys"].items() if kk in BY_KEY)
        status = "сходится" if ref["all_pass"] else "расхождение: " + ", ".join(ref["failed_keys"] + ref["not_compared"])
        L.append(f"| {sid} | {dq['cogs_source']} ({_f(dq['unit_cost_coverage'], 4)}) | "
                 f"{dq['sales_count_source']} ({_f(dq['order_id_coverage'], 4)}) | {ref['registry_keys_compared']}/29 | "
                 f"{empty} | {mx:.4f} | {', '.join(v['period_complete_false']) or '—'} | {status} |")
    L += ["", "## 2. Отклонения", "", "### 2.1 Внесённые проблемы", "",
          "| Набор | Проблема | Начало | Месяц | Ожидается | Найдено (уровень) | z детектора | Другие срабатывания в месяце | Без сезонности |",
          "|---|---|---|---|---|---|---|---|---|"]
    for sid, v in r["sets"].items():
        for p, pb in zip(v["anomalies"]["problems"], v["anomalies_no_seasonal"]["problems"]):
            e = p["expected"]
            z = p["detector_on_expected_key"]
            others = [f"{a['indicator_key']} {a['direction']}" for a in p["anomalies_in_period"]
                      if not (a["indicator_key"] == e["indicator_key"] and a["direction"] == e["direction"])]
            found = f"да ({p['found_severity']})" if p["found_exact"] else "нет"
            L.append(f"| {sid} | {p['problem_type']} | {p['start_month']} | {p['period']} | "
                     f"{e['indicator_key']} {e['direction']} | {found} | "
                     f"{_f(z['z'], 2) if z and z['z'] is not None else ('правило' if z else '—')} | "
                     f"{', '.join(others) or '—'} | {'да' if pb['found_exact'] else 'нет'} |")
    L += ["", "### 2.2 Ложные срабатывания до начала проблемы", "",
          "R20: тревога — против хорошего направления реестра, «лучше» — по нему, нейтр. — better = null.", "",
          "| Набор | До месяца | Срабатываний / проверок | Доля | low / medium / high | тревога / лучше / нейтр. | В месяцы нормальных событий | Без сезонности | Без правила малого объёма: low / medium / high |",
          "|---|---|---|---|---|---|---|---|---|"]

    def sev(x):
        b = x["false_alarms_by_severity"]
        return f"{b.get('low', 0)} / {b.get('medium', 0)} / {b.get('high', 0)}"
    for sid, v in r["sets"].items():
        a, b, c = v["anomalies"], v["anomalies_no_seasonal"], v["anomalies_no_low_volume_cap"]
        rk = a["false_alarms_by_r20"]
        L.append(f"| {sid} | {a['first_problem_start']} | {a['false_alarms_before_start']}/{a['tests_before_start']} | "
                 f"{_f(a['false_alarm_rate'], 4)} | {sev(a)} | {rk.get('alarm', 0)} / {rk.get('better', 0)} / "
                 f"{rk.get('neutral', 0)} | {a['false_alarms_before_start_in_event_months']} | "
                 f"{b['false_alarms_before_start']}/{b['tests_before_start']} | {sev(c)} |")
    lv = {sid: v["low_volume"] for sid, v in r["sets"].items()}
    L += ["", "Правило малого объёма (среднее sales_count за 12 полных месяцев < 30 → severity не выше low): " +
          "; ".join(f"{sid} {_f(x.get('mean_sales_count'), 1)}{' — действует' if x.get('applies') else ''}"
                    for sid, x in lv.items()) + "."]
    L += ["", "### 2.3 Нормальные события", "",
          "| Набор | Событие | Месяц | Сработало | Ложных |", "|---|---|---|---|---|"]
    for sid, v in r["sets"].items():
        for e in v["anomalies"]["normal_events"]:
            fl = ", ".join(f"{a['indicator_key']} {a['direction']} ({a['severity']})" for a in e["flagged"]) or "—"
            L.append(f"| {sid} | {e['code']} | {e['period'] or 'без месяца'} | {fl} | {_f(e['false'])} |")
    sa, sb = s["anomalies_seasonal"], s["anomalies_no_seasonal"]
    sc = s["anomalies_no_low_volume_cap"]
    for name, x in (("С сезонным предсказателем", sa), ("Без сезонного предсказателя", sb),
                    ("Без правила малого объёма", sc)):
        L += ["", f"{name}: проблем найдено точно {x['found_exact']} из {x['problems']} "
              f"(есть срабатывание в месяце проблемы: {x['any_in_period']}); ложных до начала проблем "
              f"{x['false_alarms_before_start']} из {x['tests_before_start']} проверок "
              f"(доля {_f(x['false_alarm_rate'], 4)}; уровня medium и high {x['false_alarms_medium_high']}); нормальных событий с ложным срабатыванием "
              f"{x['normal_events_with_false_flags']} из {x['normal_events_with_period']}."]
    L += ["", "## 3. Прогноз: MAE / MAE наивной модели (медиана по рядам; < 1 — лучше наивной)", "",
          "| Метод | Весь ряд | До начала проблемы |", "|---|---|---|"]
    med = s["forecast_median_rel_mae_naive"]
    order = ["selected"] + sorted(m for m in set(med.get("full", {})) | set(med.get("clean", {})) if m != "selected")
    for m in order:
        L.append(f"| {'выбранный метод' if m == 'selected' else m} | {_f(med.get('full', {}).get(m))} | "
                 f"{_f(med.get('clean', {}).get(m))} |")
    sh, n = s["forecast_share_beats_naive"], s["forecast_series"]
    L += ["", f"Доля рядов, где выбранный метод лучше наивного: весь ряд {_f(sh.get('full'))} "
          f"(рядов {n.get('full')}), до начала проблемы {_f(sh.get('clean'))} (рядов {n.get('clean')}).", "",
          "### Выбранные методы (весь ряд; method и backtest — как в контракте Forecast)", "",
          "| Набор | Показатель | method | MAE | MAE наивной | sMAPE | beats_naive |",
          "|---|---|---|---|---|---|---|"]
    for sid, v in r["sets"].items():
        for key, f in v["forecast"]["full"].items():
            bt = f.get("contract_backtest") or {}
            L.append(f"| {sid} | {key} | {f['method']} | {_f(bt.get('mae'), 2)} | {_f(bt.get('mae_naive'), 2)} | "
                     f"{_f(bt.get('smape'), 2)} | {_f(f['beats_naive'])} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="папка data/ пакета Ч4 (внутри sets/)")
    ap.add_argument("--out", default=str(ROOT / "experiments" / "monitoring" / "results"))
    ap.add_argument("--sets", nargs="*", default=None)
    a = ap.parse_args()
    rep = run(Path(a.data), Path(a.out), a.sets)
    print(json.dumps(rep["summary"], ensure_ascii=False, indent=1))
