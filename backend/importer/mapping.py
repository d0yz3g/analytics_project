"""Автосопоставление столбцов файла с полями контракта.

Предложение строится по заголовку (точное совпадение, вхождение слов, опечатки) и по содержимому
столбца (дата ли это, число ли, мало ли различных значений). Пользователь подтверждает или правит
результат; без подтверждения (confirmed=False) импорт строки не создаёт.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re
from dataclasses import dataclass
from typing import Any

from .models import FieldSuggestion, Kind, MappingPlan, MappingSuggestion, mapping_problems, order_from_format
from .parsing import ParseError, clean_text, is_blank, parse_date, parse_number
from .reader import RawTable
from .vocab import (ALL_FIELDS, FIELD_LABEL_RU, IN_NORM, MONEY_FIELDS, OUT_NORM, REQUIRED, SALES_FIELDS,
                    SYNONYMS, norm_header)

SAMPLE = 1500
HIGH, MEDIUM = 0.9, 0.65
NUMERIC_FIELDS = {"quantity", "amount", "unit_cost", "unit_price", "amount_in", "amount_out"}
TEXT_FIELDS = {"product", "customer", "channel", "category", "counterparty"}
# номер чека/заказа: «ЧЕК-00125», «INV/2024/17», «№ 125», «536365», «C536379»
ID_RE = re.compile(r"^[#№]?\s*[A-Za-zА-Яа-яЁё]{0,10}[\s\-_/.#№]{0,2}\d[\dA-Za-zА-Яа-яЁё\-_/.]*$")
ID_LETTERS_RE = re.compile(r"[A-Za-zА-Яа-яЁё#№]")
# заголовки, похожие на идентификатор, но не номер чека
NOT_ORDER_RE = re.compile(r"артикул|sku|код товара|штрих|barcode|ean|stock ?code|stockcode|инн|бин|телефон|phone|клиент|customer|покупател")
FIELD_ORDER = {"sales": SALES_FIELDS, "money": MONEY_FIELDS}


@dataclass
class ColStats:
    n: int
    pct_date: float
    pct_num: float
    pct_neg: float
    uniq: int
    values: list[Any]
    pct_id: float = 0.0       # доля значений вида номера документа
    pct_id_letters: float = 0.0  # из них с буквенной приставкой (не просто число)


def _sample(col: list[Any]) -> list[Any]:
    vals = [v for v in col if not is_blank(v)]
    if len(vals) > SAMPLE:
        step = len(vals) / SAMPLE
        vals = [vals[int(i * step)] for i in range(SAMPLE)]
    return vals


def column_stats(col: list[Any]) -> ColStats:
    vals = _sample(col)
    if not vals:
        return ColStats(0, 0, 0, 0, 0, [])
    d = n = neg = 0
    for v in vals:
        try:
            if parse_date(v) is not None and not (isinstance(v, (int, float)) and not isinstance(v, bool) and v < 20000):
                d += 1
        except ParseError:
            pass
        try:
            x, _ = parse_number(v)
            if x is not None:
                n += 1
                neg += x < 0
        except ParseError:
            pass
    texts = [clean_text(v) for v in vals]
    uniq = len(set(texts))
    ids = [t for t in texts if t and len(t) <= 100 and ID_RE.match(t)]
    letters = sum(1 for t in ids if ID_LETTERS_RE.search(t))
    k = len(vals)
    return ColStats(k, d / k, n / k, neg / k, uniq, vals, len(ids) / k, letters / k)


def _header_match(header: str, field: str, kind: str) -> float:
    h = norm_header(header)
    if not h:
        return 0.0
    if field == "order_id" and NOT_ORDER_RE.search(h):
        return 0.0
    syn = SYNONYMS.get((kind, field), set())
    if h in syn:
        return 1.0
    words = set(h.split())
    best = 0.0
    for s in syn:
        sw = s.split()
        if all(w in words for w in sw):
            best = max(best, 0.75 if len(sw) == 1 else 0.85)
    if best:
        return best
    ratio = max((difflib.SequenceMatcher(None, h, s).ratio() for s in syn), default=0.0)
    return 0.7 * ratio if ratio >= 0.82 else 0.0


def _content_factor(field: str, st: ColStats) -> float:
    if st.n == 0:
        return 0.2
    if field == "date":
        return 1.0 if st.pct_date >= 0.8 else 0.3
    if field in NUMERIC_FIELDS:
        return 1.0 if st.pct_num >= 0.8 else 0.3
    if field in TEXT_FIELDS:
        return 0.5 if st.pct_num > 0.9 else 1.0
    if field == "order_id":
        # номер чека: похож на идентификатор, не дата, значения повторяются не чаще нескольких строк на чек
        return 1.0 if st.pct_id >= 0.9 and st.pct_date < 0.5 else 0.4
    if field == "direction":
        return 1.0 if st.uniq <= 12 and st.pct_num < 0.5 else 0.4
    return 1.0


def _assign(table: RawTable, kind: Kind, stats: list[ColStats]) -> dict[str, tuple[int, float]]:
    cands = []
    for field in FIELD_ORDER[kind]:
        for j, h in enumerate(table.header):
            hm = _header_match(h, field, kind)
            if hm > 0:
                cands.append((hm * _content_factor(field, stats[j]), hm, field, j))
    cands.sort(key=lambda t: (-t[0], -t[1], FIELD_ORDER[kind].index(t[2])))
    got: dict[str, tuple[int, float]] = {}
    used: set[int] = set()
    for score, hm, field, j in cands:
        if field in got or j in used or score < 0.3:
            continue
        got[field] = (j, score)
        used.add(j)
    if "date" not in got:  # по содержимому: единственный явный столбец дат
        pool = [(stats[j].pct_date, j) for j in range(len(table.header)) if j not in used and stats[j].pct_date >= 0.9
                and stats[j].pct_num < 0.9]
        if len(pool) == 1:
            got["date"] = (pool[0][1], 0.5)
    if kind == "sales" and "order_id" not in got:  # по содержимому: «ЧЕК-001», «INV-17» и т. п.
        pool = [j for j in range(len(table.header)) if j not in used and not NOT_ORDER_RE.search(norm_header(table.header[j]))
                and stats[j].n >= 20 and stats[j].pct_id_letters >= 0.95 and stats[j].pct_date < 0.1
                and stats[j].uniq / stats[j].n >= 0.3]
        if len(pool) == 1:
            got["order_id"] = (pool[0], 0.6)
    return got


def _kind_score(got: dict[str, tuple[int, float]], kind: str) -> float:
    req = REQUIRED[kind]
    score = sum(got[f][1] for f in got if f in FIELD_ORDER[kind])
    distinctive = {"sales": ("product", "quantity", "unit_price", "customer", "channel", "unit_cost", "order_id"),
                   "money": ("direction", "category", "counterparty", "amount_in", "amount_out")}[kind]
    score += sum(got[f][1] for f in distinctive if f in got)
    if not all(f in got for f in req):
        score *= 0.5
    return score


def direction_values(table: RawTable, col: int) -> list[str]:
    seen: dict[str, None] = {}
    for r in table.rows:
        v = None if is_blank(r[col]) else " ".join(str(r[col]).split())
        if v is not None:
            seen.setdefault(v, None)
            if len(seen) > 200:
                break
    return list(seen)


def direction_lookup(value_map: dict[str, str] | None) -> dict[str, str]:
    lk = {k: "in" for k in IN_NORM}
    lk.update({k: "out" for k in OUT_NORM})
    for k, v in (value_map or {}).items():
        if v in ("in", "out"):
            lk[norm_header(k) or k.strip()] = v
    return lk


def _level(score: float) -> str:
    return "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"


def suggest_mapping(table: RawTable, kind: Kind | None = None) -> MappingSuggestion:
    """Предложить сопоставление. Если kind не задан, тип данных (sales/money) определяется по столбцам."""
    cols_data = list(zip(*table.rows)) if table.rows else []
    stats = [column_stats(list(c)) for c in cols_data] or [ColStats(0, 0, 0, 0, 0, []) for _ in table.header]
    assigns = {k: _assign(table, k, stats) for k in ("sales", "money")}
    ks = {k: round(_kind_score(assigns[k], k), 3) for k in assigns}
    if kind is None:
        hi, lo = sorted(ks.values(), reverse=True)
        top = max(ks, key=ks.get)
        chosen: Kind | None = top if hi > 0 and (hi - lo) >= 0.4 else None
    else:
        chosen = kind
    if chosen is None:
        return MappingSuggestion(kind=None, kind_candidates=ks, plan=None, fields=[],
                                 unmapped_columns=list(table.header), unknown_direction_values=[],
                                 missing_required=[], needs_confirmation=True)
    got = assigns[chosen]
    fields: list[FieldSuggestion] = []
    required = set(REQUIRED[chosen])
    for f in FIELD_ORDER[chosen]:
        if f in got:
            j, sc = got[f]
            fields.append(FieldSuggestion(f, table.header[j], round(sc, 2), _level(sc), f in required,
                                          "по названию столбца" if sc >= 0.5 and _header_match(table.header[j], f, chosen) > 0
                                          else "по содержимому столбца"))
        else:
            fields.append(FieldSuggestion(f, None, 0.0, "none", f in required))
    if chosen == "money":  # R21: ровно один способ направления
        if "direction" in got and "amount" in got:
            got.pop("amount_in", None), got.pop("amount_out", None)
        elif "amount_in" in got and "amount_out" in got:
            got.pop("amount", None), got.pop("direction", None)
        else:
            got.pop("amount_in", None), got.pop("amount_out", None)
        fields = [fs if fs.field in got or fs.column is None else FieldSuggestion(fs.field, None, 0.0, "none", fs.required)
                  for fs in fields]
    columns = {f: table.header[got[f][0]] for f in got}
    mapping = MappingPlan(kind=chosen, columns=columns, sheet=table.sheet, header_row=table.header_row)
    if "date" in got:
        mapping.date_format = guess_date_format(stats[got["date"][0]].values)
        mapping.date_order = order_from_format(mapping.date_format)
    missing: list[str] = []
    unknown: list[str] = []
    if chosen == "sales":
        for f in ("date", "product"):
            if f not in got:
                missing.append(f)
        if "amount" not in got and "unit_price" not in got:
            missing.append("amount")
    else:
        if "date" not in got:
            missing.append("date")
        dual = "amount_in" in got and "amount_out" in got
        if "amount" not in got and not dual:
            missing.append("amount")
        if "direction" in got:
            vals = direction_values(table, got["direction"][0])
            lk = direction_lookup(None)
            mapping.value_map["direction"] = {v: lk[norm_header(v) or v.strip()] for v in vals if (norm_header(v) or v.strip()) in lk}
            unknown = [v for v in vals if (norm_header(v) or v.strip()) not in lk]
        elif dual:
            pass
        elif "amount" in got and stats[got["amount"][0]].pct_neg > 0:
            mapping.direction_from_sign = True
        elif "amount" in got:
            missing.append("direction")
    mapped_cols = set(columns.values())
    unmapped = [h for h in table.header if h not in mapped_cols]
    weak = any(fs.column and fs.level != "high" for fs in fields)
    needs = bool(missing or unknown or weak or mapping.direction_from_sign)
    return MappingSuggestion(kind=chosen, kind_candidates=ks, plan=mapping, fields=fields, unmapped_columns=unmapped,
                             unknown_direction_values=unknown, missing_required=missing, needs_confirmation=needs)


def validate_mapping(mapping: MappingPlan, table: RawTable) -> list[str]:
    """Проверка подтверждённого сопоставления. Возвращает список проблем по-русски (пусто = годится)."""
    problems: list[str] = []
    header_set = set(table.header)
    folded = {h.casefold(): h for h in table.header}
    for f, h in list(mapping.columns.items()):
        if f not in ALL_FIELDS:
            problems.append(f"Неизвестное поле «{f}» в сопоставлении.")
        elif h not in header_set:
            if h.casefold() in folded:  # регистр не совпал
                mapping.columns[f] = folded[h.casefold()]
            else:
                problems.append(f"Столбца «{h}» нет в файле (поле «{FIELD_LABEL_RU.get(f, f)}»).")
    used: dict[str, str] = {}
    for f, h in mapping.columns.items():
        if h in used:
            problems.append(f"Столбец «{h}» указан сразу для двух полей: «{FIELD_LABEL_RU.get(used[h], used[h])}» и «{FIELD_LABEL_RU.get(f, f)}».")
        used[h] = f
    # R21: обязательные поля и ровно один способ направления (повтор столбца уже проверен выше)
    problems += [x for x in mapping_problems(mapping.kind, mapping.columns, direction_from_sign=mapping.direction_from_sign)
                 if "сразу для двух полей" not in x and x not in problems]
    if mapping.date_order not in (None, "dmy", "mdy", "ymd"):
        problems.append("Порядок даты должен быть «dmy», «mdy» или «ymd».")
    if mapping.decimal not in (None, ",", "."):
        problems.append("Десятичный разделитель должен быть «,» или «.».")
    return problems


DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y.%m.%d", "%Y/%m/%d",
                "%d/%m/%y", "%m/%d/%y")


def guess_date_format(values: list[Any], min_share: float = 0.98) -> str | None:
    """Формат strptime для ColumnMapping.date_format, если строки-даты однозначно ему подчиняются.

    Даты Excel (datetime) формата не имеют: тогда None (= «определить автоматически»). Если подходят два
    формата (например, все дни ≤ 12: %d.%m.%Y и %m.%d.%Y), тоже None: порядок решит импорт с предупреждением.
    """
    strs = [v.strip() for v in values if isinstance(v, str) and v.strip()]
    if not strs or len(strs) < 0.9 * len(values):
        return None
    cands = list(DATE_FORMATS)
    for f in DATE_FORMATS:  # варианты с переставленными днём и месяцем: при совпадении обоих порядок неоднозначен
        sw = f.replace("%d", "\0").replace("%m", "%d").replace("\0", "%m")
        if sw not in cands:
            cands.append(sw)
    hits = []
    for fmt in cands:
        ok = 0
        for v in strs:
            try:
                dt.datetime.strptime(v, fmt)
                ok += 1
            except ValueError:
                pass
        if ok >= min_share * len(strs):
            hits.append(fmt)
    return hits[0] if len(hits) == 1 else None
