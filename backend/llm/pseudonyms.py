"""Псевдонимы: «ТОО «Альфа Ритейл Групп»» → «Клиент A» перед отправкой, обратно — локально.

Приставки берутся из contracts/registries/enums.json (pseudonym_prefixes) и соответствуют
разрезам hot_spots: customer → Клиент, product → Товар, counterparty → Контрагент,
category → Категория, channel → Канал. Буквы: A…Z, затем AA…ZZ, AAA… (схема: [A-Z]{1,3}).
Одно и то же название в разных разрезах получает разные псевдонимы (Клиент A и Контрагент A):
связь между разрезами модели не сообщается.

Обратная подстановка терпит склонение приставки («у Клиента A», «Категорией B») и кавычки
вокруг псевдонима; результат — «настоящее название» в ёлочках. Неизвестный псевдоним
(модель выдумала «Клиент Z») — ошибка: фасад подставит шаблон.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PREFIX_BY_DIMENSION = {
    "customer": "Клиент",
    "product": "Товар",
    "counterparty": "Контрагент",
    "category": "Категория",
    "channel": "Канал",
}
_STEMS = {"Клиент": "Клиент", "Товар": "Товар", "Контрагент": "Контрагент", "Категория": "Категори", "Канал": "Канал"}
ALIAS_RE = re.compile(
    r"(?:«\s*)?(?P<stem>Клиент|Товар|Контрагент|Категори|Канал)(?P<end>[а-яё]{0,3})\s+(?P<letters>[A-ZАВЕКМНОРСТХ]{1,3})(?![A-Za-zА-Яа-яЁё0-9])(?:\s*»)?"
)
_STEM_TO_PREFIX = {v: k for k, v in _STEMS.items()}
# модели иногда пишут кириллические буквы, похожие на латинские: «Клиент А»
_LOOKALIKE = str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX")


def letters(n: int) -> str:
    """0 → A, 25 → Z, 26 → AA, 701 → ZZ, 702 → AAA."""
    for width in (1, 2, 3):
        if n < 26 ** width:
            s = ""
            for _ in range(width):
                s = chr(ord("A") + n % 26) + s
                n //= 26
            return s
        n -= 26 ** width
    raise ValueError("слишком много псевдонимов одного вида (больше 18 278)")


@dataclass
class PseudonymTable:
    by_real: dict[tuple[str, str], str] = field(default_factory=dict)   # (приставка, название) → псевдоним
    by_alias: dict[str, str] = field(default_factory=dict)              # псевдоним → название
    counters: dict[str, int] = field(default_factory=dict)

    def alias(self, dimension: str, real: str) -> str:
        prefix = PREFIX_BY_DIMENSION[dimension]
        key = (prefix, real)
        if key not in self.by_real:
            n = self.counters.get(prefix, 0)
            self.counters[prefix] = n + 1
            a = f"{prefix} {letters(n)}"
            self.by_real[key] = a
            self.by_alias[a] = real
        return self.by_real[key]

    def real_names(self) -> list[str]:
        return sorted({r for _, r in self.by_real}, key=len, reverse=True)

    def restore(self, text: str) -> tuple[str, list[str]]:
        """Псевдонимы → «настоящие названия». Возвращает (текст, неизвестные псевдонимы)."""
        unknown: list[str] = []

        def repl(m: re.Match) -> str:
            a = f"{_STEM_TO_PREFIX[m.group('stem')]} {m.group('letters').translate(_LOOKALIKE)}"
            if a not in self.by_alias:
                unknown.append(m.group(0).strip())
                return m.group(0)
            return f"«{self.by_alias[a]}»"

        return ALIAS_RE.sub(repl, text), unknown

    def aliases_in(self, text: str) -> list[str]:
        return [f"{_STEM_TO_PREFIX[m.group('stem')]} {m.group('letters').translate(_LOOKALIKE)}"
                for m in ALIAS_RE.finditer(text)]
