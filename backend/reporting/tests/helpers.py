"""Проверка следа: путь из trace ведёт к тому же значению во входе (Diagnosis)."""
from __future__ import annotations

import re

from backend.reporting.facts import FactSheet
from backend.reporting.numfmt import parse_numbers

_STEP = re.compile(r"([a-z_]+)(?:\[(\d+)\])?")


def resolve(source: str, diagnosis: dict, fs: FactSheet):
    """source: «diagnosis.a.b[0].c», «…#k» — k-е число строки, «…*100» — перевод в проценты."""
    path, _, k = source.partition("#")
    scale = 1.0
    if path.endswith("*100"):
        path, scale = path[:-4], 100.0
    node = {"diagnosis": diagnosis}
    for part in path.split("."):
        m = _STEP.fullmatch(part)
        node = node[m.group(1)]
        if m.group(2) is not None:
            node = node[int(m.group(2))]
    if k:
        toks = parse_numbers(fs.mask(node))
        return toks[int(k) - 1].signed_value
    if path in ("diagnosis.period", "diagnosis.baseline_period"):
        return float(node[:4])
    return float(node) * scale
