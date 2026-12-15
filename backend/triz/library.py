"""Загрузка и проверка библиотеки ТРИЗ-пар (registries/triz_pairs.json).

Порядок поиска файла: аргумент path → переменная TRIZ_PAIRS → contracts/registries/triz_pairs.json
(после принятия запроса Ч3) → копия-предложение рядом с модулем (backend/triz/triz_pairs.json).
"""
import hashlib
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from .principles import PRINCIPLES_RU

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(HERE, "triz_pairs.json")
CONTRACTS_COPY = os.path.join("contracts", "registries", "triz_pairs.json")

BLOCKS = (
    "customer_segments", "value_propositions", "channels", "customer_relationships",
    "revenue_streams", "key_resources", "key_activities", "key_partners", "cost_structure",
)
CODE_RE = re.compile(r"^p_[a-z0-9_]+$")
PLACEHOLDERS = {"strong_score", "weak_score"}
TEXT_FIELDS = ("contradiction_ru", "idea_ru", "check_ru")
SCALE_TEXT = "из 10"  # шкала колеса; в facts передаётся как scale_max = 10


@dataclass(frozen=True)
class Pair:
    code: str
    strong_axis: str
    weak_axis: str
    strong_min: float
    weak_max: float
    gap_min: float
    title_ru: str
    contradiction_ru: str
    principles: tuple
    idea_ru: str
    check_ru: str
    order: int
    condition: object = None  # Condition или None


@dataclass(frozen=True)
class Condition:
    """Условие на показатель драйвера оси: рост к тому же месяцу прошлого года ≥ min_increase."""
    axis: str
    metric: str
    compare: str
    min_increase: float
    text_ru: str


COMPARES = {"same_period_last_year"}
COND_PLACEHOLDERS = {"value", "base_value"}


@dataclass(frozen=True)
class Library:
    version: str
    pairs: tuple
    medium_gap_min: float
    max_per_snapshot: int
    rules_hash: str
    path: str

    def codes(self):
        return {p.code for p in self.pairs}


def resolve_path(path=None):
    for cand in (path, os.environ.get("TRIZ_PAIRS"), CONTRACTS_COPY):
        if cand and os.path.exists(cand):
            return cand
    return BUNDLED


def validate(doc):
    """Список ошибок библиотеки (пустой — всё в порядке)."""
    bad = []
    d = doc.get("defaults", {})
    for k in ("strong_min", "weak_max", "gap_min", "medium_gap_min", "max_per_snapshot"):
        if k not in d:
            bad.append(f"defaults.{k}: нет")
    seen = set()
    for i, it in enumerate(doc.get("items", [])):
        c = it.get("code", "")
        if not CODE_RE.match(c):
            bad.append(f"{c}: код не по шаблону ^p_[a-z0-9_]+$")
        if c in seen:
            bad.append(f"{c}: код повторяется")
        seen.add(c)
        ax = it.get("axes", [])
        if len(ax) != 2 or ax[0] == ax[1] or any(a not in BLOCKS for a in ax):
            bad.append(f"{c}: axes должны быть двумя разными осями колеса")
        pr = it.get("principles", [])
        if not 1 <= len(pr) <= 5:
            bad.append(f"{c}: приёмов должно быть 1–5")
        if len(set(pr)) != len(pr):
            bad.append(f"{c}: номера приёмов повторяются")
        if any(n not in PRINCIPLES_RU for n in pr):
            bad.append(f"{c}: номер приёма вне 1..40")
        for f in TEXT_FIELDS:
            t = it.get(f, "")
            if not t:
                bad.append(f"{c}: пусто {f}")
            if set(re.findall(r"\{(\w+)\}", t)) - PLACEHOLDERS:
                bad.append(f"{c}: {f} содержит неизвестную подстановку")
            if re.search(r"\d", re.sub(r"\{\w+\}", "", t).replace(SCALE_TEXT, "")):
                bad.append(f"{c}: {f} содержит число вне подстановок")
        cond = it.get("condition")
        if cond is not None:
            if cond.get("axis") not in ax:
                bad.append(f"{c}: condition.axis должна быть одной из осей пары")
            if not re.match(r"^[a-z][a-z0-9_]{1,60}$", str(cond.get("metric", ""))):
                bad.append(f"{c}: condition.metric")
            if cond.get("compare") not in COMPARES:
                bad.append(f"{c}: condition.compare")
            if not isinstance(cond.get("min_increase"), (int, float)):
                bad.append(f"{c}: condition.min_increase")
            t = cond.get("text_ru", "")
            if set(re.findall(r"\{(\w+)\}", t)) - COND_PLACEHOLDERS or re.search(r"\d", re.sub(r"\{\w+\}", "", t)):
                bad.append(f"{c}: condition.text_ru: только {{value}} и {{base_value}}, без своих чисел")
    return bad


@lru_cache(maxsize=8)
def _load(path):
    raw = open(path, "rb").read()
    doc = json.loads(raw.decode("utf-8"))
    bad = validate(doc)
    if bad:
        raise ValueError("triz_pairs.json: " + "; ".join(bad))
    d = doc["defaults"]
    pairs = []
    for i, it in enumerate(doc["items"]):
        pairs.append(Pair(
            code=it["code"], strong_axis=it["axes"][0], weak_axis=it["axes"][1],
            strong_min=float(it.get("strong_min", d["strong_min"])),
            weak_max=float(it.get("weak_max", d["weak_max"])),
            gap_min=float(it.get("gap_min", d["gap_min"])),
            title_ru=it["title_ru"], contradiction_ru=it["contradiction_ru"],
            principles=tuple(it["principles"]), idea_ru=it["idea_ru"], check_ru=it["check_ru"], order=i,
            condition=Condition(**it["condition"]) if it.get("condition") else None,
        ))
    canon = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return Library(
        version=doc["version"], pairs=tuple(pairs), medium_gap_min=float(d["medium_gap_min"]),
        max_per_snapshot=int(d["max_per_snapshot"]), rules_hash=hashlib.sha256(canon).hexdigest()[:16], path=path,
    )


def load_library(path=None) -> Library:
    return _load(os.path.abspath(resolve_path(path)))
