"""Ручной прогон на реальном провайдере: 5 отчётов Ч9 и 5 карточек Ч5.

    export GROQ_API_KEY=...            # или GEMINI_API_KEY=..., или LLM_PROVIDER=ollama
    python -m backend.llm.manual_run                     # провайдер по LLM_PROVIDER (auto)
    python -m backend.llm.manual_run --provider gemini
    python -m backend.llm.manual_run --dry-run           # без сети: только промпты (что уходит наружу)

Результат: experiments/llm/results/manual_run_<провайдер>_<дата>.md и .json —
тексты модели (до и после раскрытия псевдонимов), причина отказа и итог: сколько прошли сверку.
Кэш в прогоне выключен, чтобы каждый ответ был настоящим. Между запросами пауза (--pause),
чтобы не упереться в лимит запросов в минуту бесплатного тарифа.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .config import LlmConfig
from .facade import LlmFacade
from .integrations import propose_card_detailed, report_summary_detailed

FIX = Path(__file__).parent / "tests" / "fixtures"
REPORTS = ["agency_cash_gap_client_nonpayment", "coffee_sales_drop_delivery", "cosmetics_sales_drop_premium_mix",
           "mebel_cost_growth_logistics", "stroymat_profit_drop_supplier_price"]


def _load(rel: str):
    return json.loads((FIX / rel).read_text(encoding="utf-8"))


def run(provider: str | None, out_dir: Path, pause: float, dry_run: bool) -> dict:
    env = dict(os.environ)
    if provider:
        env["LLM_PROVIDER"] = provider
    cfg = replace(LlmConfig.from_env(env), cache="off")
    if dry_run:
        cfg = replace(cfg, provider="none", fallback_provider=None)
    fac = LlmFacade(cfg)
    name = "dry-run" if dry_run else (fac.providers[0].name if fac.providers else "none")
    model = fac.providers[0].model if fac.providers else None
    cards = {c["id"]: c for c in _load("cards.json")}
    rows = []

    for i, rep_name in enumerate(REPORTS):
        card = cards[rep_name.split("_")[0]]
        t0 = time.monotonic()
        out = report_summary_detailed(_load(f"diagnoses/{rep_name}.json"), _load(f"reports/{rep_name}.report.json"),
                                      profile=card, facade=fac)
        rows.append(_row("report", rep_name, out, time.monotonic() - t0,
                         _load(f"reports/{rep_name}.report.json")["summary_ru"]))
        if pause and not dry_run and fac.providers:
            time.sleep(pause)

    for c in cards.values():
        t0 = time.monotonic()
        prop, out = propose_card_detailed(c["answers"], c["name"], c["industry"], c["currency"], facade=fac)
        r = _row("card", c["id"], out, time.monotonic() - t0, None)
        r["final"] = prop["card_text"]
        r["card_source"] = prop["card_source"]
        rows.append(r)
        if pause and not dry_run and fac.providers:
            time.sleep(pause)

    passed = {k: sum(1 for r in rows if r["task"] == k and r["reason"] == "ok") for k in ("report", "card")}
    summary = {"provider": name, "model": model, "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
               "passed": passed, "total": {"report": len(REPORTS), "card": len(cards)}, "rows": rows}
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"manual_run_{name}_{datetime.now().strftime('%Y%m%d_%H%M')}"
    (out_dir / f"{stem}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / f"{stem}.md").write_text(_markdown(summary, dry_run), encoding="utf-8")
    print(f"Провайдер: {name} ({model}). Отчёты: прошли сверку {passed['report']} из {len(REPORTS)}; "
          f"карточки: {passed['card']} из {len(cards)}.")
    print(f"Файлы: {out_dir / (stem + '.md')}, {out_dir / (stem + '.json')}")
    return summary


def _row(task, ident, out, seconds, template):
    return {"task": task, "id": ident, "reason": out.reason, "detail": out.detail, "used_fallback": out.used_fallback,
            "provider": out.provider, "model": out.model, "seconds": round(seconds, 2),
            "raw_with_pseudonyms": out.raw, "final": out.result["text_ru"], "template": template,
            "prompt_user": out.prompt[1] if out.prompt else None, "prompt_system": out.prompt[0] if out.prompt else None}


def _markdown(s: dict, dry_run: bool) -> str:
    L = [f"# Ч19, ручной прогон: {s['provider']} ({s['model']}), {s['date']}", ""]
    if dry_run:
        L += ["Режим --dry-run: провайдер не вызывался, ниже — промпты (ровно то, что ушло бы наружу).", ""]
    L += [f"Отчёты: прошли сверку **{s['passed']['report']} из {s['total']['report']}**. "
          f"Карточки: **{s['passed']['card']} из {s['total']['card']}**.", ""]
    L += ["| Задача | Пример | Итог | Причина | Секунды |", "|---|---|---|---|---|"]
    for r in s["rows"]:
        L.append(f"| {r['task']} | {r['id']} | {'модель' if r['reason'] == 'ok' else 'шаблон'} | {r['reason']} | {r['seconds']} |")
    for r in s["rows"]:
        L += ["", f"## {r['task']}: {r['id']} — {r['reason']}", ""]
        if r["detail"]:
            L += ["Подробности: " + "; ".join(r["detail"]), ""]
        if r["raw_with_pseudonyms"] is not None:
            L += ["Ответ модели (с псевдонимами):", "", "> " + r["raw_with_pseudonyms"].replace("\n", "\n> "), ""]
        L += ["Итоговый текст:", "", "> " + r["final"].replace("\n", "\n> "), ""]
        if dry_run and r["prompt_user"]:
            L += ["<details><summary>Промпт</summary>", "", "```", r["prompt_system"], "", r["prompt_user"], "```",
                  "</details>", ""]
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", choices=["groq", "gemini", "ollama"])
    ap.add_argument("--out", default="experiments/llm/results")
    ap.add_argument("--pause", type=float, default=7.0, help="пауза между запросами, с (лимит 10 запросов в минуту)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    run(a.provider, Path(a.out), a.pause, a.dry_run)


if __name__ == "__main__":
    main()
