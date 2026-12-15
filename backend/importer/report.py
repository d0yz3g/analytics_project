"""Накопитель проблем импорта: группирует по (код, столбец), хранит до 5 номеров строк, пишет сообщения по-русски.

Код проверяется по закрытому реестру (contract.ISSUE_SEVERITY = enums.json -> upload_issue_codes); серьёзность
берётся из upload_issue_default_severity, у кодов уровня файла column = null.
"""
from __future__ import annotations

from typing import Any

from .contract import FILE_LEVEL_CODES, ISSUE_SEVERITY
from .models import Issue
from .text import rows_word

MAX_EXAMPLES = 5
_ORDER = {"error": 0, "warning": 1, "info": 2}


class UnknownIssueCode(ValueError):
    pass


class IssueLog:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str | None], dict[str, Any]] = {}

    def add(self, code: str, template: str, *, column: str | None = None, row: int | None = None,
            count: int = 1, **fmt: Any) -> None:
        """code — только из enums.json -> upload_issue_codes; row — номер строки файла (с 1)."""
        if code not in ISSUE_SEVERITY:
            raise UnknownIssueCode(f"Код проблемы «{code}» не входит в enums.json -> upload_issue_codes")
        if code in FILE_LEVEL_CODES:
            column = None
        key = (code, column)
        it = self._items.get(key)
        if it is None:
            it = self._items[key] = {"template": template, "fmt": fmt, "count": 0, "rows": []}
        it["count"] += count
        it["fmt"].update(fmt)
        if row is not None and row >= 1 and row not in it["rows"] and len(it["rows"]) < MAX_EXAMPLES:
            it["rows"].append(int(row))

    def add_text(self, code: str, text: str, **kw: Any) -> None:
        """Как add, но текст готовый (фигурные скобки в нём не шаблон)."""
        self.add(code, text.replace("{", "{{").replace("}", "}}"), **kw)

    def count(self, code: str) -> int:
        return sum(i["count"] for (c, _), i in self._items.items() if c == code)

    def codes(self) -> set[str]:
        return {c for c, _ in self._items}

    def build(self) -> list[Issue]:
        out: list[Issue] = []
        for (code, col), it in self._items.items():
            n = it["count"]
            if n < 1:
                continue
            msg = it["template"].format(n=rows_word(n), count=n, col=col or "", **it["fmt"])
            out.append(Issue(code=code, severity=ISSUE_SEVERITY[code], column=col, count=n,
                             example_rows=sorted(it["rows"]), message_ru=msg[:500]))
        out.sort(key=lambda i: (_ORDER[i.severity], -i.count))
        return out
