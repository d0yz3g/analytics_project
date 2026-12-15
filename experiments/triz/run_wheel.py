"""Прогон Ч18 на снимках Ч17: python3 -m experiments.triz.run_wheel --wheel experiments/wheel/results --out experiments/triz/results
Пишет <компания>/hypotheses.json ({snapshot_id: [...]}) и summary.md / summary.json."""
import argparse
import collections
import glob
import json
import os

from backend.triz import build_for_history, build_hypotheses, load_library

LABEL = {"agency": "агентство", "coffee": "кофейня", "cosmetics": "косметика", "mebel": "мебель", "stroymat": "опт (стройматериалы)"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wheel", default="experiments/wheel/results")
    ap.add_argument("--out", default="experiments/triz/results")
    a = ap.parse_args()
    lib = load_library()
    summary = {"library_version": lib.version, "rules_hash": lib.rules_hash, "companies": {}}
    lines = ["# Ч18: ТРИЗ-гипотезы на снимках Ч17", "",
             f"Библиотека v{lib.version}, хеш {lib.rules_hash}, пар: {len(lib.pairs)}.", "",
             "**Свойство тестовых наборов Ч4.** В 2024 году у всех пяти компаний запас денег 0,3–1 месяца расходов: "
             "начальный остаток в наборах мал. Поэтому во второй половине 2024 года срабатывает пара p_revenue_vs_cash "
             "(«продажи идут, а денег нет»). Правило верное, данные не меняются (решение координатора 2026-12-12); "
             "эти гипотезы — следствие наборов, а не заложенных проблем.", "",
             "**Условие пары p_relations_vs_cost** (с библиотеки v1.1): срабатывает только при росте доли постоянных "
             "расходов к тому же месяцу прошлого года не меньше чем на 3 п. п.", ""]
    for d in sorted(glob.glob(os.path.join(a.wheel, "*", ""))):
        name = os.path.basename(os.path.dirname(d))
        snaps = json.load(open(d + "snapshots.json", encoding="utf-8"))
        pre = json.load(open(d + "preliminary.json", encoding="utf-8"))
        res = build_for_history(snaps, lib)
        res[pre["snapshot_id"]] = build_hypotheses(pre, lib)
        os.makedirs(os.path.join(a.out, name), exist_ok=True)
        json.dump(res, open(os.path.join(a.out, name, "hypotheses.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        cnt = collections.Counter(h["pair_code"] for s in snaps for h in res[s["snapshot_id"]])
        conf = collections.Counter(h["confidence"] for s in snaps for h in res[s["snapshot_id"]])
        empty = sum(1 for s in snaps if not res[s["snapshot_id"]])
        last = snaps[-1]
        last6 = [(s["period"], [h["pair_code"] for h in res[s["snapshot_id"]]]) for s in snaps[-6:]]
        summary["companies"][name] = {
            "snapshots": len(snaps), "hypotheses": sum(cnt.values()), "empty_snapshots": empty,
            "by_pair": dict(cnt.most_common()), "by_confidence": dict(conf),
            "preliminary": [h["pair_code"] for h in res[pre["snapshot_id"]]],
            "last_period": last["period"], "last": [h["pair_code"] for h in res[last["snapshot_id"]]],
        }
        lines += [f"## {LABEL.get(name, name)} ({name})", "",
                  f"Снимков {len(snaps)}, гипотез {sum(cnt.values())}, снимков без гипотез {empty}; "
                  f"medium {conf.get('medium', 0)}, low {conf.get('low', 0)}.", "",
                  "| Пара | Гипотез |", "|---|---|"] + [f"| {k} | {v} |" for k, v in cnt.most_common()] + [
                  "", "Предварительное колесо: " + (", ".join(summary["companies"][name]["preliminary"]) or "нет гипотез"), "",
                  "Последние 6 месяцев:", ""] + [f"- {p}: {', '.join(c) or '—'}" for p, c in last6] + [""]
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
