"""Шаблонные тексты гипотез. Числа берутся только из снимка; формат как у драйверов колеса
(запятая, без «,0», минус U+2212, округление половины вверх до 0,1)."""
from decimal import Decimal, ROUND_HALF_UP


def fmt(x) -> str:
    q = Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if q == 0:
        q = Decimal("0.0")
    s = format(q, "f")
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(".", ",").replace("-", "−")


def weak_driver(axis: dict):
    """Первый драйвер слабой оси, тянущий балл вниз (порядок драйверов задаёт wheel)."""
    return next((d for d in axis.get("drivers", []) if d.get("effect") == "down"), None)


def contradiction(pair, strong: dict, weak: dict, cond=None) -> str:
    t = pair.contradiction_ru.format(strong_score=fmt(strong["score"]), weak_score=fmt(weak["score"]))
    if cond and cond.get("met"):
        t += " " + pair.condition.text_ru.format(value=fmt(cond["value"]), base_value=fmt(cond["base_value"]))
    d = weak_driver(weak)
    if d:
        txt = d["text_ru"].rstrip(".")
        t += " Признак слабой оси: " + txt[:1].lower() + txt[1:] + "."
    return t


def idea(pair) -> str:
    return pair.idea_ru + " Это предположение, его нужно проверить."


def check(pair) -> str:
    return pair.check_ru
