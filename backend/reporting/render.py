"""Текстовое представление отчёта (Markdown) для просмотра и копирования в Word.
Это не вёрстка: порядок блоков и заголовки, без стилей. Вёрстку делает фронтенд."""
from __future__ import annotations

from . import numfmt

KIND_RU = {"bar": "столбцы", "waterfall": "каскад", "bar_horizontal": "горизонтальные столбцы"}


def to_markdown(report: dict, with_charts: bool = True) -> str:
    L: list[str] = [f"# {report['title_ru']}", ""]
    for s in report["sections"]:
        if s["id"] == "conclusion":
            L += [f"## {s['title_ru']}", ""] + [p["text_ru"] for p in s["paragraphs"]] + [""]
            if report.get("status"):
                L += [f"**Статус:** {report['status']['label_ru']}", ""]
            if report.get("key_numbers"):
                L += ["## Цифры", "", "| Показатель | Значение |", "|---|---|"]
                L += [f"| {k['label_ru']} | {k['display_ru']} |" for k in report["key_numbers"]]
                L += [""]
            continue
        if s["id"] == "data":
            continue
        L += [f"## {s['title_ru']}", ""]
        paras = s["paragraphs"]
        if s["kind"] in ("breakdown",) and len(paras) > 1:
            L += [paras[0]["text_ru"], ""] + [f"- {p['text_ru']}" for p in paras[1:]] + [""]
        elif s["kind"] == "hot_spots":
            L += [f"- {p['text_ru']}" for p in paras] + [""]
        else:
            L += [p["text_ru"] for p in paras] + [""]
    if report["hypotheses"]:
        L += ["## Возможные причины (гипотезы)", "",
              "Это предположения по данным, а не установленные причины.", ""]
        for h in report["hypotheses"]:
            L += [f"### {h['title_ru']}", "", h["text_ru"], "",
                  f"Уверенность: {h['confidence_ru']} — {h['confidence_hint_ru']}.", "", "Доводы из данных:"]
            L += [f"- {e}" for e in h["evidence_ru"]] + [""]
    if report["checks"]:
        L += ["## Что проверить", ""] + [f"- {c['text_ru']}" for c in report["checks"]] + [""]
    if with_charts and report["charts"]:
        L += ["## Графики (данные для фронтенда)", ""]
        for ch in report["charts"]:
            vals = "; ".join(f"{p['label_ru']}: {numfmt.money(p['value'], ch.get('currency'))}" for p in ch["points"])
            L += [f"- {ch['title_ru']} ({KIND_RU.get(ch['kind'], ch['kind'])}): {vals}"]
        L += [""]
    data = next((s for s in report["sections"] if s["id"] == "data"), None)
    if data:
        L += ["## О данных", ""] + [f"- {p['text_ru']}" for p in data["paragraphs"]] + [""]
    if report.get("glossary"):
        L += ["## Термины", ""] + [f"- {g}" for g in report["glossary"]] + [""]
    L += [f"_{report['disclaimer_ru']}_", ""]
    return "\n".join(L)
