"""Примеры отчётов на результатах Ч8 и проверка защиты от выдумок.

    python3 -m experiments.reporting.run_examples --inp experiments/diagnosis/results/examples \
        (или --inp contracts/examples — те же Diagnosis в выпуске Ч3) \
        --out experiments/reporting/results

Вход — Diagnosis из выхода Ч8 (файлы diagnosis.<пример>.example.json). Для каждого
примера: отчёт JSON (проверен по contracts/report.schema.json), текст Markdown, сверка чисел. Затем опыт с искажениями:
каждое число каждого абзаца портится (последний разряд +1 и −1, значение ×1,1), в каждый абзац
добавляется лишнее число, и считается, сколько искажений поймала строгая проверка.
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reporting import build_report, contract_errors, to_markdown, verify_report  # noqa: E402
from backend.reporting.numfmt import NBSP, number, parse_numbers  # noqa: E402

TS = "2026-11-23T00:00:00Z"


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def _paragraphs(rep: dict):
    for si, s in enumerate(rep["sections"]):
        for pi, p in enumerate(s["paragraphs"]):
            yield si, pi, p


def perturb(text: str, tok, how: str, rng: random.Random) -> str:
    if how == "added":
        return text + f" Дополнительно: {rng.randint(11, 999)}{NBSP}%."
    raw = tok.text
    if how in ("last_digit", "last_digit_minus"):
        idx = max(i for i, ch in enumerate(raw) if ch.isdigit())
        d = (int(raw[idx]) + (1 if how == "last_digit" else -1)) % 10
        new = raw[:idx] + str(d) + raw[idx + 1:]
    elif how == "x1.1":
        frac = raw.split(",")[1] if "," in raw else ""
        dec = len("".join(ch for ch in frac if ch.isdigit()))
        unit = "".join(ch for ch in raw if ch.isalpha() or ch == ".")
        val = tok.value * 1.1 / {"тыс.": 1e3, "млн": 1e6, "млрд": 1e9}.get(unit, 1.0)
        new = number(val, dec) + ((NBSP + unit) if unit else "")
    return text[:tok.start] + new + text[tok.end:]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default=str(ROOT / "experiments/diagnosis/results/examples"))
    ap.add_argument("--out", default=str(ROOT / "experiments/reporting/results"))
    a = ap.parse_args(argv)
    inp, out = Path(a.inp), Path(a.out)
    (out / "examples").mkdir(parents=True, exist_ok=True)
    rng = random.Random(9)
    rows, pert = [], {"last_digit": [0, 0], "last_digit_minus": [0, 0], "x1.1": [0, 0], "added": [0, 0]}
    misses = []
    for f in sorted(inp.glob("diagnosis.*.example.json")):
        name = f.name[len("diagnosis."):-len(".example.json")]
        d = json.loads(f.read_text(encoding="utf-8"))
        rep = build_report(d, created_at=TS)
        schema_errors = contract_errors("report", rep.data)
        (out / "examples" / f"{name}.report.json").write_text(
            json.dumps(rep.data, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "examples" / f"{name}.md").write_text(to_markdown(rep.data), encoding="utf-8")
        no_assessment = build_report(d, assessment=None, created_at=TS)
        v = rep.data["verification"]
        sources = {"diagnosis": 0, "diagnosis.assessment": 0}
        for t in rep.data["trace"]:
            sources["diagnosis.assessment" if t["source"].startswith("diagnosis.assessment.") else "diagnosis"] += 1
        rows.append((name, d["problem_type"], v["numbers_total"], v["numbers_verified"],
                     len(rep.data["trace"]), sources["diagnosis"], sources["diagnosis.assessment"],
                     no_assessment.data["verification"]["numbers_verified"],
                     "да" if not schema_errors else "; ".join(schema_errors), v["ok"]))
        # искажения
        for si, pi, p in _paragraphs(rep.data):
            toks = parse_numbers(rep.facts.mask(p["text_ru"]))
            masked = rep.facts.mask(p["text_ru"])
            for how in pert:
                if how == "added":
                    variants = [None]
                else:
                    variants = list(toks)          # каждое число абзаца
                for tok in variants:
                    bad = copy.deepcopy(rep.data)
                    base_text = masked if how != "added" else p["text_ru"]
                    new = perturb(base_text, tok, how, rng)
                    if how != "added" and masked != p["text_ru"]:
                        # вернуть названия на место: заменяем заглушки по порядку
                        names = [n for n in sorted(rep.facts.literals, key=len, reverse=True) if n in p["text_ru"]]
                        order = sorted(names, key=lambda n: p["text_ru"].index(n))
                        for n in order:
                            new = new.replace("⟦название⟧", n, 1)
                    if new == p["text_ru"]:
                        continue                   # искажение ничего не изменило (×1,1 у нуля)
                    bad["sections"][si]["paragraphs"][pi]["text_ru"] = new
                    caught = not verify_report(bad, rep.facts, strict=True).ok
                    pert[how][0] += 1
                    pert[how][1] += int(caught)
                    if not caught:
                        a0 = tok.start if tok else len(base_text)
                        misses.append({"example": name, "paragraph": p["id"], "kind": how,
                                       "token": tok.text if tok else "", "context": new[max(0, a0 - 50):a0 + 40]})
    L = ["# Ч9: примеры отчётов и проверка чисел", "",
         f"Вход: {_rel(inp)}/diagnosis.*.example.json (Diagnosis, выход Ч8). Схема: contracts/report.schema.json (schema_version 1.0).", "",
         "| Пример | Тип | Чисел в тексте | Сверено | Фактов в trace | из Diagnosis (без assessment) | из Diagnosis.assessment | assessment = null: сверено | Схема Report | verification.ok |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append("| " + " | ".join(str(x) for x in r) + " |")
    L += ["", "## Искажения чисел (строгая проверка)", "", "| Искажение | Попыток | Поймано | Доля |", "|---|---|---|---|"]
    names = {"last_digit": "последний разряд +1", "last_digit_minus": "последний разряд −1",
             "x1.1": "значение ×1,1", "added": "добавленное число"}
    for k, (n, c) in pert.items():
        L.append(f"| {names[k]} | {n} | {c} | {c / n * 100:.1f} % |".replace(".", ",", 1) if n else f"| {names[k]} | 0 | 0 | — |")
    tot_n = sum(n for n, _ in pert.values())
    tot_c = sum(c for _, c in pert.values())
    L.append(f"| всего | {tot_n} | {tot_c} | {tot_c / tot_n * 100:.1f} % |".replace(".", ",", 1))
    L += ["", "Округление: ROUND_HALF_UP от десятичной записи; строгая проверка принимает только такое округление "
          "(7 861 964,5 → «7 861 965»); каждый факт, объявленный абзацем, обязан в нём показаться. "
          "Искажаются все числа всех абзацев разделов; добавленное число — по одному на абзац (random.Random(9)).", "",
          "### Не пойманные искажения", ""]
    if misses:
        L += ["| Пример | Абзац | Искажение | Число | Где |", "|---|---|---|---|---|"]
        for m in misses:
            ctx = m["context"].replace("|", "/").replace("\n", " ")
            L.append(f"| {m['example']} | {m['paragraph']} | {names[m['kind']]} | {m['token']} | …{ctx}… |")
    else:
        L.append("Нет.")
    (out / "summary.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({"examples": rows, "perturbations": pert, "misses": misses}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
