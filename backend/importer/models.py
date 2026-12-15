"""Модели данных импорта по контрактам v1.2.2.

Наружу (to_dict) выходят только контрактные объекты: SaleRow, MoneyRow, ColumnMapping, UploadReport,
UploadPreview. Всё, что контракт не выражает (кодировка, разделитель, режим двух столбцов «Приход/Расход»,
цена × количество и т. п.), живёт во внутреннем MappingPlan и в служебных атрибутах, которые в to_dict
не попадают.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

from .contract import MAPPING_FIELDS, MAX_SHEET, MAX_TEXT, api_code

Kind = Literal["sales", "money"]
Severity = Literal["error", "warning", "info"]
Status = Literal["processing", "done", "failed", "needs_mapping"]

SALE_FIELDS = ("date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id")
MONEY_FIELDS = ("date", "amount", "direction", "category", "counterparty")


def _drop_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ------------------------------------------------------------------ строки

@dataclass(frozen=True)
class SaleRow:
    date: dt.date
    product: str
    quantity: float
    amount: float
    customer: str | None = None
    channel: str | None = None
    unit_cost: float | None = None
    order_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """SaleRow по sale_row.schema.json: необязательные поля без значения не выводятся."""
        return _drop_none({"date": self.date.isoformat(), "product": self.product, "quantity": self.quantity,
                           "amount": self.amount, "customer": self.customer, "channel": self.channel,
                           "unit_cost": self.unit_cost, "order_id": self.order_id})


@dataclass(frozen=True)
class MoneyRow:
    date: dt.date
    amount: float  # > 0, знак задаёт direction
    direction: Literal["in", "out"]
    category: str
    counterparty: str | None = None
    cost_class: str = "opex"

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({"date": self.date.isoformat(), "amount": self.amount, "direction": self.direction,
                           "category": self.category, "counterparty": self.counterparty, "cost_class": self.cost_class})


@dataclass(frozen=True)
class DedupKey:
    """Ключ строки по R11: row_hash (sha256) и dup_idx (номер совпадения внутри файла, с 0)."""
    row_hash: bytes
    dup_idx: int

    @property
    def hex(self) -> str:
        return self.row_hash.hex()


# ------------------------------------------------------------------ отчёт

@dataclass
class Issue:
    """Элемент UploadReport.issues: {code, severity, column|null, count, example_rows, message_ru}."""
    code: str
    severity: Severity
    column: str | None
    count: int
    example_rows: list[int]
    message_ru: str

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity, "column": self.column, "count": self.count,
                "example_rows": list(self.example_rows), "message_ru": self.message_ru}


# ------------------------------------------------------------------ сопоставление

class MappingInvalid(ValueError):
    """ColumnMapping не соответствует контракту или файлу. API отвечает ApiError mapping_invalid."""

    def __init__(self, problems: list[str]):
        super().__init__(problems[0] if problems else "Сопоставление столбцов некорректно.")
        self.problems = problems
        self.code = "mapping_invalid"
        self.message_ru = str(self)


_FMT_ORDER = re.compile(r"%([dmyYbB])")


def order_from_format(fmt: str | None) -> str | None:
    """Порядок «dmy» / «mdy» / «ymd» по формату strptime."""
    if not fmt:
        return None
    seq = []
    for c in _FMT_ORDER.findall(fmt):
        k = {"d": "d", "m": "m", "b": "m", "B": "m", "y": "y", "Y": "y"}[c]
        if k not in seq:
            seq.append(k)
    s = "".join(seq)
    return s if s in ("dmy", "mdy", "ymd") else None


def mapping_problems(kind: str, m: Mapping[str, Any], *, direction_from_sign: bool = False,
                     direction_values: Any = None) -> list[str]:
    """Проверка mapping по R21 (v1.2.3): обязательные поля, способ направления, один столбец — одно поле."""
    p: list[str] = []
    allowed = MAPPING_FIELDS[kind]
    for f, col in m.items():
        if f not in allowed:
            p.append(f"Поле «{f}» не входит в сопоставление {kind}.")
        elif not isinstance(col, str) or not (1 <= len(col) <= MAX_TEXT):
            p.append(f"Имя столбца для поля «{f}» должно быть строкой от 1 до {MAX_TEXT} знаков.")
    used: dict[str, str] = {}
    for f, col in m.items():
        if isinstance(col, str) and col in used:
            p.append(f"Столбец «{col}» выбран сразу для двух полей: «{used[col]}» и «{f}».")
        elif isinstance(col, str):
            used[col] = f
    for f in ("date", "product") if kind == "sales" else ("date",):
        if not m.get(f):
            p.append(f"Не выбран столбец для обязательного поля «{f}».")
    if kind == "sales":
        if not m.get("amount") and not m.get("unit_price"):
            p.append("Выберите столбец суммы (amount) или цены за единицу (unit_price).")
        if direction_from_sign or direction_values:
            p.append("direction_from_sign и direction_values применимы только к деньгам (kind = money).")
        return p
    has = {f for f in ("amount", "direction", "amount_in", "amount_out") if m.get(f)}
    if direction_from_sign:
        if has != {"amount"}:
            p.append("При направлении по знаку суммы выбирается только столбец amount (без direction, amount_in, amount_out).")
        if direction_values:
            p.append("direction_values не задаётся при направлении по знаку суммы.")
    elif has == {"amount", "direction"}:
        pass
    elif has == {"amount_in", "amount_out"}:
        if direction_values:
            p.append("direction_values не задаётся при двух столбцах «Приход» и «Расход».")
    else:
        p.append("Задайте ровно один способ направления платежа: сумма и столбец направления, два столбца «Приход» и «Расход» "
                 "или сумма со знаком (direction_from_sign).")
    return p


@dataclass
class ColumnMapping:
    """ColumnMapping по column_mapping.schema.json v1.2.3: {kind, mapping, sheet?, header_row?, date_format?,
    decimal_separator?, direction_values?, direction_from_sign?}. mapping: поле контракта -> имя столбца файла (R21)."""
    kind: Kind
    mapping: dict[str, str]
    sheet: str | None = None
    header_row: int | None = None
    date_format: str | None = None
    decimal_separator: str | None = None
    direction_values: dict[str, list[str]] | None = None
    direction_from_sign: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"kind": self.kind, "mapping": dict(self.mapping)}
        if self.sheet:
            d["sheet"] = self.sheet[:MAX_SHEET]
        if self.header_row:
            d["header_row"] = int(self.header_row)
        if self.date_format:
            d["date_format"] = self.date_format
        if self.decimal_separator:
            d["decimal_separator"] = self.decimal_separator
        if self.direction_values and self.direction_values.get("in") and self.direction_values.get("out"):
            d["direction_values"] = {"in": list(self.direction_values["in"]), "out": list(self.direction_values["out"])}
        if self.kind == "money" and self.direction_from_sign:
            d["direction_from_sign"] = True
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "ColumnMapping":
        """Строгий разбор по схеме и R21; при нарушении MappingInvalid с перечнем проблем по-русски."""
        p: list[str] = []
        if not isinstance(d, Mapping):
            raise MappingInvalid(["Сопоставление должно быть объектом."])
        extra = set(d) - {"kind", "mapping", "sheet", "header_row", "date_format", "decimal_separator", "direction_values",
                          "direction_from_sign"}
        if extra:
            p.append("Лишние поля в сопоставлении: " + ", ".join(sorted(map(str, extra))) + ".")
        kind = d.get("kind")
        if kind not in ("sales", "money"):
            raise MappingInvalid(p + ["Не указан тип данных (kind = sales или money)."])
        m = d.get("mapping")
        if not isinstance(m, Mapping):
            raise MappingInvalid(p + ["Нет объекта mapping (поле контракта → столбец файла)."])
        sheet = d.get("sheet")
        if sheet is not None and not (isinstance(sheet, str) and 1 <= len(sheet) <= MAX_SHEET):
            p.append("Имя листа должно быть строкой от 1 до 100 знаков.")
        hr = d.get("header_row")
        if hr is not None and not (isinstance(hr, int) and not isinstance(hr, bool) and hr >= 1):
            p.append("Номер строки заголовка (header_row) должен быть целым числом от 1.")
        fmt = d.get("date_format")
        if fmt is not None:
            if not (isinstance(fmt, str) and 2 <= len(fmt) <= 30) or order_from_format(fmt) is None:
                p.append("Формат даты (date_format) должен быть форматом strptime с днём, месяцем и годом, например %d.%m.%Y.")
        dec = d.get("decimal_separator")
        if dec is not None and dec not in (".", ","):
            p.append("Десятичный разделитель должен быть «.» или «,».")
        dv = d.get("direction_values")
        if dv is not None:
            ok = isinstance(dv, Mapping) and set(dv) == {"in", "out"} and all(
                isinstance(dv[k], list) and dv[k] and all(isinstance(x, str) and 1 <= len(x) <= 100 for x in dv[k])
                for k in ("in", "out"))
            if not ok:
                p.append("direction_values должен быть объектом {in: [...], out: [...]} с непустыми списками строк.")
        sign = d.get("direction_from_sign")
        if sign is not None and not isinstance(sign, bool):
            p.append("direction_from_sign должен быть true или false.")
        if kind == "sales" and "direction_from_sign" in d:
            p.append("direction_from_sign применим только к деньгам (kind = money).")
        p += mapping_problems(kind, m, direction_from_sign=sign is True, direction_values=dv)
        if p:
            raise MappingInvalid(p)
        return cls(kind=kind, mapping={k: str(v) for k, v in m.items()}, sheet=sheet, header_row=hr,
                   date_format=fmt, decimal_separator=dec,
                   direction_values={"in": list(dv["in"]), "out": list(dv["out"])} if dv else None,
                   direction_from_sign=sign if kind == "money" else None)


@dataclass
class MappingPlan:
    """Внутреннее сопоставление импорта. С v1.2.3 выражает то же, что контрактный ColumnMapping (R21);
    value_map["direction"]: значение файла -> in/out (из direction_values)."""
    kind: Kind
    columns: dict[str, str]
    value_map: dict[str, dict[str, str]] = field(default_factory=dict)
    date_order: str | None = None   # "dmy" | "mdy" | "ymd"
    date_format: str | None = None  # strptime, если задан
    decimal: str | None = None      # "," | "."
    sheet: str | None = None
    header_row: int | None = None
    direction_from_sign: bool = False

    @classmethod
    def from_contract(cls, cm: ColumnMapping) -> "MappingPlan":
        vm: dict[str, dict[str, str]] = {}
        if cm.direction_values:
            vm["direction"] = {**{v: "in" for v in cm.direction_values["in"]}, **{v: "out" for v in cm.direction_values["out"]}}
        return cls(kind=cm.kind, columns=dict(cm.mapping), value_map=vm, date_order=order_from_format(cm.date_format),
                   date_format=cm.date_format, decimal=cm.decimal_separator, sheet=cm.sheet, header_row=cm.header_row,
                   direction_from_sign=bool(cm.direction_from_sign))

    def contract_gaps(self) -> list[str]:
        """Почему план нельзя записать как ColumnMapping (пусто = можно)."""
        return mapping_problems(self.kind, self.columns, direction_from_sign=self.direction_from_sign and "direction" not in self.columns,
                                direction_values=None)

    def to_contract(self) -> ColumnMapping | None:
        if self.contract_gaps():
            return None
        order = MAPPING_FIELDS[self.kind]
        m = {f: self.columns[f][:MAX_TEXT] for f in order if f in self.columns}
        sign = self.kind == "money" and self.direction_from_sign and "direction" not in m and "amount_in" not in m
        dv = None
        if self.kind == "money" and "direction" in m:
            vals = self.value_map.get("direction") or {}
            ins = [k[:100] for k, v in vals.items() if v == "in"]
            outs = [k[:100] for k, v in vals.items() if v == "out"]
            if ins and outs:
                dv = {"in": ins, "out": outs}
        return ColumnMapping(kind=self.kind, mapping=m, sheet=self.sheet, header_row=self.header_row,
                             date_format=self.date_format, decimal_separator=self.decimal, direction_values=dv,
                             direction_from_sign=True if sign else None)


@dataclass
class FieldSuggestion:
    field: str
    column: str | None
    confidence: float  # 0..1
    level: Literal["high", "medium", "low", "none"]
    required: bool
    reason_ru: str = ""


@dataclass
class MappingSuggestion:
    """Подробности автосопоставления для интерфейса (вне контракта; наружу идёт UploadPreview.suggested_mapping)."""
    kind: Kind | None
    kind_candidates: dict[str, float]
    plan: MappingPlan | None
    fields: list[FieldSuggestion]
    unmapped_columns: list[str]
    unknown_direction_values: list[str]
    missing_required: list[str]
    needs_confirmation: bool

    @property
    def mapping(self) -> ColumnMapping | None:
        return self.plan.to_contract() if self.plan else None


@dataclass
class UploadReport:
    """UploadReport по upload_report.schema.json v1.2.3 (kind = null только при needs_mapping и failed). Служебные поля (encoding, delimiter, sheet, header_row,
    blank_rows, notes) остаются внутри модуля и в to_dict() не выводятся."""
    filename: str
    kind: Kind | None
    status: Status
    upload_id: str | None = None
    column_mapping: ColumnMapping | None = None
    rows_total: int = 0
    rows_loaded: int = 0
    rows_dropped: int = 0
    issues: list[Issue] = field(default_factory=list)
    period_from: str | None = None
    period_to: str | None = None
    error_message_ru: str | None = None
    created_at: str = field(default_factory=utc_now)
    finished_at: str | None = None
    summary_ru: str = ""
    exact_duplicate_rows: int = 0
    unmapped_categories: list[dict[str, Any]] = field(default_factory=list)
    # служебное
    encoding: str | None = None
    delimiter: str | None = None
    sheet: str | None = None
    header_row: int | None = None
    blank_rows: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    def issue(self, code: str) -> Issue | None:
        return next((i for i in self.issues if i.code == code), None)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "upload_id": self.upload_id, "kind": self.kind, "filename": (self.filename or "file")[:255],
            "status": self.status,
            "column_mapping": self.column_mapping.to_dict() if self.column_mapping else None,
            "rows_total": self.rows_total, "rows_loaded": self.rows_loaded, "rows_dropped": self.rows_dropped,
            "issues": [i.to_dict() for i in self.issues], "period_from": self.period_from, "period_to": self.period_to,
            "error_message_ru": self.error_message_ru[:500] if self.error_message_ru else None,
            "created_at": self.created_at, "finished_at": self.finished_at,
        }
        if self.summary_ru:
            d["summary_ru"] = self.summary_ru[:1000]
        if self.status != "needs_mapping":
            d["exact_duplicate_rows"] = self.exact_duplicate_rows
        if self.kind == "money" and self.status == "done":
            d["unmapped_categories"] = [_drop_none(dict(u)) for u in self.unmapped_categories]
        return d


@dataclass
class UploadPreview:
    """UploadPreview по upload_preview.schema.json + служебные подробности для интерфейса (вне to_dict)."""
    sheets: list[str]
    sheet: str | None
    columns: list[str]
    sample_rows: list[list[str | None]]
    rows_estimate: int
    suggested_mapping: ColumnMapping | None
    # служебное
    filename: str = ""
    kind: Kind | None = None
    suggestion: MappingSuggestion | None = None
    notes: list[str] = field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None
    header_row: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"sheets": [s[:MAX_SHEET] for s in self.sheets], "sheet": self.sheet[:MAX_SHEET] if self.sheet else None,
                "columns": [c[:MAX_TEXT] for c in self.columns], "sample_rows": [list(r) for r in self.sample_rows[:10]],
                "rows_estimate": self.rows_estimate,
                "suggested_mapping": self.suggested_mapping.to_dict() if self.suggested_mapping else None}


@dataclass
class ImportResult:
    """Выход import_file: чистые строки + отчёт. sale_keys и money_keys идут параллельно строкам."""
    report: UploadReport
    sales: list[SaleRow] = field(default_factory=list)
    money: list[MoneyRow] = field(default_factory=list)
    sale_keys: list[DedupKey] = field(default_factory=list)
    money_keys: list[DedupKey] = field(default_factory=list)
    suggestion: MappingSuggestion | None = None  # при status="needs_mapping"
    plan: MappingPlan | None = None              # сопоставление, по которому шёл импорт
    error_code: str | None = None                # код ApiError, если файл не прочитан

    @property
    def status(self) -> Status:
        return self.report.status

    @property
    def rows(self) -> list[SaleRow] | list[MoneyRow]:
        return self.sales if self.report.kind == "sales" else self.money

    @property
    def keys(self) -> list[DedupKey]:
        return self.sale_keys if self.report.kind == "sales" else self.money_keys


class ImporterError(Exception):
    """Файл невозможно прочитать. code — внутренний код reader.py, api_code — код ApiError."""

    def __init__(self, code: str, message_ru: str):
        super().__init__(message_ru)
        self.code = code
        self.message_ru = message_ru

    @property
    def api_code(self) -> str:
        return api_code(self.code)

