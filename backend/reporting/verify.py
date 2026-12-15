"""Защита от выдумок: каждое число в тексте должно совпасть с фактом из Diagnosis.

Правило сверки. Число из текста (по модулю, с учётом «тыс.», «млн», «млрд») сверяется
с фактом на показанном разряде.
- Строгий режим (текст шаблонов): число должно в точности равняться модулю факта,
  округлённому ROUND_HALF_UP до показанного разряда (numfmt.round_half_up): «2,2 млн»
  подтверждает 2 223 866, «2,3 млн» — нет; 7 861 964,5 подтверждает только «7 861 965».
- Общий режим (текст LLM в Ч19): допуск — половина последнего показанного разряда
  включительно, то есть принимаются оба округления ровно половины.
Знак сверяется словами шаблона, а не здесь [допущение].
Цифры внутри названий из данных не проверяются: названия маскируются заранее.

Функция verify_text пригодна и для текста языковой модели в Ч19: тот же реестр фактов,
та же сверка (LlmTextResult.numbers_verified).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .facts import FactSheet
from .numfmt import parse_numbers, round_half_up

EPS = 1e-6


@dataclass
class Unverified:
    block_id: str
    token: str
    context: str

    def to_dict(self) -> dict:
        return {"block_id": self.block_id, "token": self.token, "context": self.context}


@dataclass
class Verification:
    numbers_total: int = 0
    numbers_verified: int = 0
    unverified: list[Unverified] = field(default_factory=list)
    matched: dict[str, list[str]] = field(default_factory=dict)   # block_id -> fact_ids

    @property
    def ok(self) -> bool:
        return not self.unverified

    def merge(self, other: "Verification") -> None:
        self.numbers_total += other.numbers_total
        self.numbers_verified += other.numbers_verified
        self.unverified.extend(other.unverified)
        for k, v in other.matched.items():
            self.matched.setdefault(k, []).extend(v)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "numbers_total": self.numbers_total, "numbers_verified": self.numbers_verified,
                "unverified": [u.to_dict() for u in self.unverified]}


def match_fact(value: float, tol: float, fs: FactSheet, candidates: list[str] | None = None,
               quantum=None) -> str | None:
    """Ид факта, совпавшего с числом. candidates = None: любой факт реестра (текст LLM);
    иначе только перечисленные (строгий режим шаблонов). quantum задан: точное совпадение
    с округлением ROUND_HALF_UP до этого разряда; иначе допуск tol."""
    order = list(fs.facts) if candidates is None else list(candidates)
    for fid in order:
        f = fs.facts.get(fid)
        if f is None:
            continue
        if quantum is not None:
            if abs(float(round_half_up(f.value, quantum)) - value) <= float(quantum) * 1e-6:
                return fid
        elif abs(abs(f.value) - value) <= tol + EPS:
            return fid
    return None


def verify_text(text: str, fs: FactSheet, block_id: str = "text",
                candidates: list[str] | None = None, exact: bool = False) -> Verification:
    """exact: строгое совпадение с округлением ROUND_HALF_UP (шаблоны); иначе допуск (LLM)."""
    res = Verification()
    masked = fs.mask(text)
    for tok in parse_numbers(masked):
        res.numbers_total += 1
        fid = match_fact(tok.value, tok.tolerance, fs, candidates, tok.quantum if exact else None)
        if fid is None:
            a, b = max(0, tok.start - 30), min(len(masked), tok.end + 30)
            res.unverified.append(Unverified(block_id, tok.text, masked[a:b]))
        else:
            res.numbers_verified += 1
            res.matched.setdefault(block_id, []).append(fid)
    return res


def iter_texts(report: dict):
    """Все тексты отчёта, которые увидит владелец: (block_id, text, объявленные факты)."""
    yield "title", report.get("title_ru", ""), []
    yield "summary", report.get("summary_ru", ""), report.get("summary_fact_ids", [])
    if report.get("status"):
        yield "status", report["status"].get("label_ru", ""), []
    for k in report.get("key_numbers", []):
        yield f"key.{k['id']}", f"{k['label_ru']}: {k['display_ru']}", [k["fact_id"]]
    for s in report.get("sections", []):
        yield f"section.{s['id']}.title", s.get("title_ru", ""), []
        for p in s.get("paragraphs", []):
            yield p["id"], p["text_ru"], p.get("fact_ids", [])
    for i, h in enumerate(report.get("hypotheses", [])):
        yield f"hyp.{i}.title", h["title_ru"], []
        yield f"hyp.{i}.text", h["text_ru"], h.get("fact_ids", [])
        for j, e in enumerate(h.get("evidence_ru", [])):
            yield f"hyp.{i}.ev.{j}", e, h.get("fact_ids", [])
        for j, c in enumerate(h.get("checks_ru", [])):
            yield f"hyp.{i}.check.{j}", c, []
    for i, c in enumerate(report.get("checks", [])):
        yield f"check.{i}", c["text_ru"], c.get("fact_ids", [])
    for ch in report.get("charts", []):
        yield f"chart.{ch['id']}", ch["title_ru"], []
        for pt in ch.get("points", []):
            yield f"chart.{ch['id']}.label", pt["label_ru"], []
    for i, g in enumerate(report.get("glossary", [])):
        yield f"glossary.{i}", g, []
    yield "disclaimer", report.get("disclaimer_ru", ""), []


def _is_composed(block_id: str) -> bool:
    """Тексты, которые генератор собрал сам (Para): вывод, абзацы разделов, ключевые цифры.
    Доводы гипотез — строки Ч8, у них общий список фактов на гипотезу."""
    return block_id == "summary" or block_id.startswith("key.") or not (
        block_id.startswith(("hyp.", "check.", "chart.", "glossary.", "section.")) or
        block_id in ("title", "status", "disclaimer"))


def _declared_shown(text: str, fs: FactSheet, block_id: str, declared: list[str]) -> Verification:
    """Обратная проверка (строгий режим): каждый факт, объявленный абзацем, должен в нём
    показаться. Ловит подмену числа другим верным числом того же абзаца (год 2025 → 2026)."""
    res = Verification()
    toks = parse_numbers(fs.mask(text))
    for fid in dict.fromkeys(declared):
        f = fs.facts.get(fid)
        if f is None:
            res.unverified.append(Unverified(block_id, f"(нет факта {fid})", ""))
            continue
        if not any(match_fact(t.value, t.tolerance, fs, [fid], t.quantum) for t in toks):
            res.unverified.append(Unverified(block_id, f"(не показан {fid})", text[:80]))
    return res


def verify_report(report: dict, fs: FactSheet, strict: bool = True) -> Verification:
    """strict: число абзаца должно совпасть с фактом, который этот абзац объявил
    (плюс годы периодов). Иначе — с любым фактом реестра."""
    total = Verification()
    years = [f for f, x in fs.facts.items() if x.kind == "year"]
    for bid, text, declared in iter_texts(report):
        if text:
            cand = (list(declared) + years) if strict else None
            total.merge(verify_text(text, fs, bid, cand, exact=strict))
            if strict and _is_composed(bid):
                total.merge(_declared_shown(text, fs, bid, declared))
    # точки графиков: число не в тексте, но обязано иметь факт с тем же значением
    for ch in report.get("charts", []):
        for pt in ch.get("points", []):
            total.numbers_total += 1
            f = fs.facts.get(pt.get("fact_id"))
            if f is None or abs(f.value - pt["value"]) > EPS:
                total.unverified.append(Unverified(f"chart.{ch['id']}", str(pt["value"]), pt["label_ru"]))
            else:
                total.numbers_verified += 1
    return total
