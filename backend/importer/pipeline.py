"""Главные функции модуля (контракты v1.2.3).

analyze_file(content, filename) -> UploadPreview: столбцы, первые строки, предложенный ColumnMapping.
import_file(content, filename, mapping=ColumnMapping) -> ImportResult: чистые SaleRow/MoneyRow, ключи R11
и UploadReport по upload_report.schema.json.
"""
from __future__ import annotations

import datetime as dt
import uuid
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping

from . import categories as cat
from .contract import MAX_ORDER_ID, MAX_TEXT
from .mapping import direction_lookup, suggest_mapping, validate_mapping
from .models import (ColumnMapping, ImporterError, ImportResult, Kind, MappingInvalid, MappingPlan, MappingSuggestion,
                     MoneyRow, SaleRow, UploadPreview, UploadReport, utc_now)
from .parsing import (MIN_DATE, ParseError, clean_text, detect_date_order, detect_decimal_style, is_blank,
                      parse_date, parse_number)
from .quality import (assign_dup_idx, canonical_spelling, currency_code, log_outliers, missing_months,
                      money_key_parts, price_outliers, row_hash, sale_key_parts)
from .reader import RawTable, read_table
from .report import IssueLog
from .text import DROP_REASONS, plural, rows_word
from .vocab import TOTAL_RE, norm_header

MAX_DROP_SHARE = 0.5
Q2, Q3 = Decimal("0.01"), Decimal("0.001")
DEFAULT_CATEGORY = "Без категории"
PREVIEW_ROWS = 10


def _q(x: Decimal, step: Decimal) -> float:
    v = float(x.quantize(step, rounding=ROUND_HALF_UP))
    return 0.0 if v == 0 else v  # без «-0.0»


def _text(v: Any, limit: int = MAX_TEXT) -> str | None:
    s = clean_text(v)
    return None if s is None else s[:limit].rstrip()


def _cell_str(v: Any) -> str | None:
    if is_blank(v):
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat(sep=" ")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _read(content: bytes, filename: str, plan: MappingPlan | None = None) -> RawTable:
    return read_table(content, filename, sheet=plan.sheet if plan else None, header_row=plan.header_row if plan else None)


# ================================================================ analyze_file

def analyze_file(content: bytes, filename: str, *, kind: Kind | None = None, sheet: str | None = None,
                 header_row: int | None = None) -> UploadPreview:
    """POST /uploads/preview: прочитать файл и предложить сопоставление. Ничего не сохраняет.

    Нечитаемый файл -> ImporterError (api_code: file_too_large, unsupported_file_type, file_unreadable,
    mapping_invalid для несуществующего листа или строки заголовка).
    """
    table = read_table(content, filename, sheet=sheet, header_row=header_row)
    sug = suggest_mapping(table, kind)
    return UploadPreview(
        sheets=list(table.sheets), sheet=table.sheet, columns=list(table.header),
        sample_rows=[[_cell_str(c) for c in r] for r in table.rows[:PREVIEW_ROWS]], rows_estimate=len(table.rows),
        suggested_mapping=sug.mapping, filename=filename, kind=sug.kind, suggestion=sug, notes=list(table.notes),
        encoding=table.encoding, delimiter=table.delimiter, header_row=table.header_row)


# ================================================================ import_file

def import_file(content: bytes, filename: str, *, kind: Kind | None = None,
                mapping: ColumnMapping | Mapping[str, Any] | None = None, plan: MappingPlan | None = None,
                auto_confirm: bool = False, category_map: Any = None, currency: str | None = None,
                today: dt.date | None = None, allow_future: bool = False, max_drop_share: float = MAX_DROP_SHARE,
                upload_id: str | None = None, created_at: str | None = None) -> ImportResult:
    """Файл -> чистые строки и UploadReport.

    mapping: подтверждённый ColumnMapping (объект или словарь по column_mapping.schema.json). Наличие mapping
    и есть подтверждение. Без mapping при auto_confirm=False возвращается status = needs_mapping (запись не
    создаётся: upload_id = null, rows_loaded = 0). auto_confirm=True принимает предложенное сопоставление
    (тесты, командная строка). plan — внутреннее сопоставление шире контракта (две колонки «Приход/Расход»,
    цена × количество); только для вызовов внутри бэкенда.

    Исключения: MappingInvalid (ApiError mapping_invalid), CategoryMapError (validation_error).
    Нечитаемый файл -> status = failed, error_message_ru, ImportResult.error_code = код ApiError.
    """
    today = today or dt.date.today()
    created_at = created_at or utc_now()
    cmap = cat.normalize_category_map(category_map)
    if mapping is not None:
        cm = mapping if isinstance(mapping, ColumnMapping) else ColumnMapping.from_dict(mapping)
        if kind and cm.kind != kind:
            raise MappingInvalid([f"Файл загружается как «{kind}», а сопоставление относится к «{cm.kind}»."])
        plan = MappingPlan.from_contract(cm)
    elif plan is not None and kind and plan.kind != kind:
        raise MappingInvalid([f"Файл загружается как «{kind}», а сопоставление относится к «{plan.kind}»."])
    rep_kind: Kind | None = (plan.kind if plan else None) or kind  # не угадываем по имени файла (v1.2.3)
    try:
        table = _read(content, filename, plan)
    except ImporterError as e:
        if e.api_code == "mapping_invalid" and plan is not None:
            raise MappingInvalid([e.message_ru]) from e
        rep = UploadReport(filename=filename, kind=rep_kind, status="failed", upload_id=upload_id or str(uuid.uuid4()),
                           column_mapping=plan.to_contract() if plan else None, error_message_ru=e.message_ru,
                           summary_ru=e.message_ru, created_at=created_at, finished_at=utc_now())
        return ImportResult(report=rep, plan=plan, error_code=e.api_code)

    if plan is None:
        sug = suggest_mapping(table, kind)
        if sug.kind is None or sug.missing_required or sug.plan is None or not auto_confirm:
            return _needs_mapping(filename, table, sug, kind or sug.kind, created_at)
        plan = sug.plan
    problems = validate_mapping(plan, table)
    if problems:
        raise MappingInvalid(problems)
    return _Run(filename, table, plan, cmap, currency, today, allow_future, max_drop_share,
                upload_id or str(uuid.uuid4()), created_at).execute()


def _needs_mapping(filename: str, table: RawTable, sug: MappingSuggestion, kind: Kind | None, created_at: str) -> ImportResult:
    msg = ("Проверьте и подтвердите сопоставление столбцов." if sug.kind and not sug.missing_required
           else "Не удалось сопоставить столбцы автоматически: выберите их вручную.")
    rep = UploadReport(filename=filename, kind=kind, status="needs_mapping", upload_id=None,
                       column_mapping=sug.mapping, rows_total=len(table.rows), rows_loaded=0, rows_dropped=0,
                       summary_ru=msg, created_at=created_at, finished_at=None, encoding=table.encoding,
                       delimiter=table.delimiter, sheet=table.sheet, header_row=table.header_row,
                       blank_rows=table.blank_rows, notes=list(table.notes))
    return ImportResult(report=rep, suggestion=sug, plan=sug.plan)


class _Run:
    def __init__(self, filename, table: RawTable, m: MappingPlan, cmap, currency, today, allow_future, max_drop_share,
                 upload_id, created_at):
        self.filename, self.t, self.m, self.cmap = filename, table, m, cmap
        self.currency, self.today, self.allow_future, self.max_drop = currency, today, allow_future, max_drop_share
        self.upload_id, self.created_at = upload_id, created_at
        self.log = IssueLog()
        self.idx = {h: j for j, h in enumerate(table.header)}
        self.ci = {f: self.idx[h] for f, h in m.columns.items()}
        self.dropped = 0

    # ------------------------------------------------------------ подготовка столбцов
    def _col(self, f: str) -> list[Any]:
        j = self.ci.get(f)
        return [] if j is None else [r[j] for r in self.t.rows]

    def _prepare(self) -> None:
        self.dec: dict[str, str | None] = {}
        for f in ("quantity", "amount", "unit_cost", "unit_price", "amount_in", "amount_out"):
            if f in self.ci:
                self.dec[f] = self.m.decimal or detect_decimal_style(self._col(f))
        self.order = None
        if "date" in self.ci:
            vals = self._col("date")
            if self.m.date_order in ("dmy", "mdy", "ymd"):
                self.order = self.m.date_order if self.m.date_order != "ymd" else None
            else:
                self.order, amb = detect_date_order(vals)
                col = self.m.columns["date"]
                if self.order == "mixed":
                    self.log.add("mixed_date_format",
                                 "В столбце «{col}» встречаются даты в разных форматах (дд.мм и мм.дд). "
                                 "Каждая дата разобрана по своим признакам; проверьте результат.", column=col, count=1)
                elif self.order is None and amb:
                    self.log.add("ambiguous_date_order",
                                 "Порядок даты в столбце «{col}» не удалось определить однозначно (например, 03.04.2024): "
                                 "принят формат день.месяц.год. Если это не так, укажите формат даты при подтверждении.",
                                 column=col, count=amb)
        self.dir_lookup = direction_lookup(self.m.value_map.get("direction"))

    def _drop(self, code: str, rownum: int, field: str | None = None) -> None:
        self.dropped += 1
        col = self.m.columns.get(field) if field else None
        if code == "unknown_direction":
            col = self.m.columns.get("direction")
        reason = DROP_REASONS[code].replace("{col}", col or "")
        self.log.add(code, "Отброшено {n}: " + reason.replace("{", "{{").replace("}", "}}") + ".", column=col, row=rownum)

    def _num(self, raw: Any, f: str):
        return parse_number(raw, self.dec.get(f))

    def _check_ambiguous(self, amb: bool, f: str, rownum: int) -> None:
        if amb:
            self.log.add("ambiguous_number",
                         "В столбце «{col}» {n} с числами вида 1,234, которые можно прочесть и как 1.234, и как 1234. "
                         "Принято 1.234 (десятичная запятая). Если это не так, укажите десятичный разделитель при подтверждении.",
                         column=self.m.columns[f], row=rownum)

    # ------------------------------------------------------------ дата
    def _parse_date(self, raw: Any):
        if self.m.date_format and isinstance(raw, str) and raw.strip():
            try:
                return dt.datetime.strptime(raw.strip(), self.m.date_format).date()
            except ValueError:
                pass  # не по формату: разбираем общим способом
        return parse_date(raw, self.order)

    def _date(self, raw: Any, rownum: int):
        try:
            d = self._parse_date(raw)
        except ParseError:
            self._drop("bad_date", rownum, "date")
            return False
        if d is None:
            self._drop("empty_date", rownum, "date")
            return False
        if d < MIN_DATE:
            self._drop("date_out_of_range", rownum, "date")
            return False
        if d > self.today + dt.timedelta(days=1) and not self.allow_future:
            self._drop("date_future", rownum, "date")
            return False
        return d

    def _is_total(self, row: list[Any]) -> bool:
        if not any(isinstance(c, str) and TOTAL_RE.match(c) for c in row):
            return False
        dj = self.ci.get("date")
        raw = row[dj] if dj is not None else None
        try:
            return self._parse_date(raw) is None
        except ParseError:
            return True

    def _amount_like(self, row, rn, f: str, empty_code: str, bad_code: str):
        """(значение | None если строка отброшена)."""
        try:
            v, amb = self._num(row[self.ci[f]], f)
        except ParseError as e:
            self._drop("huge_number" if e.code == "huge_number" else bad_code, rn, f)
            return None
        if v is None:
            self._drop(empty_code, rn, f)
            return None
        self._check_ambiguous(amb, f, rn)
        return v

    # ------------------------------------------------------------ продажи
    def _sales(self):
        recs: list[dict[str, Any]] = []
        c = self.ci
        self.long_order_ids: list[int] = []
        for row, rn in zip(self.t.rows, self.t.row_numbers):
            if self._is_total(row):
                self._drop("total_row", rn)
                continue
            d = self._date(row[c["date"]], rn)
            if d is False:
                continue
            product = _text(row[c["product"]])
            if product is None:
                self._drop("empty_product", rn, "product")
                continue
            if "quantity" in c:
                q = self._amount_like(row, rn, "quantity", "empty_quantity", "bad_quantity")
                if q is None:
                    continue
            else:
                q = Decimal(1)
            computed = False
            if "amount" in c and not ("unit_price" in c and is_blank(row[c["amount"]])):
                a = self._amount_like(row, rn, "amount", "empty_amount", "bad_amount")
                if a is None:
                    continue
            else:  # R21: сумма не сопоставлена или пуста -> цена × количество
                pr = self._amount_like(row, rn, "unit_price", "empty_amount", "bad_amount")
                if pr is None:
                    continue
                a, computed = pr * q, True
            qq, aa = _q(q, Q3), _q(a, Q2)
            if qq == 0 and aa == 0:
                self._drop("zero_row", rn)
                continue
            if qq == 0:
                self._drop("zero_quantity", rn, "quantity")
                continue
            uc = None
            if "unit_cost" in c:
                col = self.m.columns["unit_cost"]
                try:
                    u, amb = self._num(row[c["unit_cost"]], "unit_cost")
                    self._check_ambiguous(amb, "unit_cost", rn)
                    if u is not None and u < 0:
                        raise ParseError("bad_unit_cost")
                    uc = None if u is None else _q(u, Q2)
                except ParseError:
                    self.log.add("bad_unit_cost",
                                 "В столбце «{col}» {n} с нечисловой или отрицательной себестоимостью: значение оставлено пустым, строки загружены.",
                                 column=col, row=rn)
            oid = None
            if "order_id" in c:
                oid = clean_text(row[c["order_id"]])
                if oid is not None and len(oid) > MAX_ORDER_ID:
                    self.long_order_ids.append(rn)
                    oid = None
            recs.append({"rn": rn, "date": d, "product": product, "quantity": qq, "amount": aa,
                         "customer": _text(row[c["customer"]]) if "customer" in c else None,
                         "channel": _text(row[c["channel"]]) if "channel" in c else None, "unit_cost": uc,
                         "order_id": oid, "cur": row[c["currency"]] if "currency" in c else None, "computed": computed})
        return recs

    # ------------------------------------------------------------ деньги
    def _money(self):
        recs: list[dict[str, Any]] = []
        c = self.ci
        dual = "amount_in" in c and "amount_out" in c and "amount" not in c
        for row, rn in zip(self.t.rows, self.t.row_numbers):
            if self._is_total(row):
                self._drop("total_row", rn)
                continue
            d = self._date(row[c["date"]], rn)
            if d is False:
                continue
            if dual:
                vals, bad = {}, False
                for f in ("amount_in", "amount_out"):
                    try:
                        v, amb = self._num(row[c[f]], f)
                    except ParseError as e:
                        self._drop("huge_number" if e.code == "huge_number" else "bad_amount", rn, f)
                        bad = True
                        break
                    self._check_ambiguous(amb, f, rn)
                    vals[f] = None if v is None or v == 0 else v
                if bad:
                    continue
                vin, vout = vals["amount_in"], vals["amount_out"]
                if vin is None and vout is None:
                    self._drop("no_amount", rn)
                    continue
                if vin is not None and vout is not None:
                    self._drop("both_directions", rn)
                    continue
                direction, amount = ("in", abs(vin)) if vin is not None else ("out", abs(vout))
            else:
                a = self._amount_like(row, rn, "amount", "empty_amount", "bad_amount")
                if a is None:
                    continue
                if self.m.direction_from_sign and "direction" not in c:
                    if _q(a, Q2) == 0:
                        self._drop("amount_not_positive", rn, "amount")
                        continue
                    direction, amount = ("in", a) if a > 0 else ("out", -a)
                else:
                    raw_dir = row[c["direction"]]
                    ds = None if is_blank(raw_dir) else " ".join(str(raw_dir).split())
                    if ds is None:
                        self._drop("empty_direction", rn, "direction")
                        continue
                    direction = self.dir_lookup.get(norm_header(ds) or ds)
                    if direction is None:
                        self._drop("unknown_direction", rn, "direction")
                        continue
                    if a <= 0:
                        self._drop("amount_not_positive", rn, "amount")
                        continue
                    amount = a
            if _q(amount, Q2) <= 0:
                self._drop("amount_not_positive", rn, "amount")
                continue
            category = _text(row[c["category"]]) if "category" in c else None
            recs.append({"rn": rn, "date": d, "amount": _q(amount, Q2), "direction": direction, "category": category,
                         "counterparty": _text(row[c["counterparty"]]) if "counterparty" in c else None,
                         "cur": row[c["currency"]] if "currency" in c else None})
        return recs

    # ------------------------------------------------------------ общий ход
    def _report(self, **kw) -> UploadReport:
        return UploadReport(filename=self.filename, kind=self.m.kind, upload_id=self.upload_id,
                            column_mapping=self.m.to_contract(), rows_total=len(self.t.rows), created_at=self.created_at,
                            encoding=self.t.encoding, delimiter=self.t.delimiter, sheet=self.t.sheet,
                            header_row=self.t.header_row, blank_rows=self.t.blank_rows, notes=list(self.t.notes), **kw)

    def execute(self) -> ImportResult:
        kind = self.m.kind
        self._prepare()
        recs = self._sales() if kind == "sales" else self._money()
        total = len(self.t.rows)
        loaded, dropped = len(recs), self.dropped
        assert loaded + dropped == total, (loaded, dropped, total)
        if self.t.blank_rows:
            self.log.add("blank_rows", "Пустых строк в файле пропущено: {count}. Они не считаются строками данных.",
                         count=self.t.blank_rows)
        totals = self.log.count("total_row")  # строки «Итого» не считаются ошибками файла
        data_rows = total - totals
        share = (dropped - totals) / data_rows if data_rows else 0
        if loaded == 0 or share > self.max_drop:
            if loaded == 0:
                msg = "Не осталось ни одной корректной строки: данные не загружены. Проверьте сопоставление столбцов и форматы значений."
            else:
                msg = (f"Отброшено {dropped} из {total} строк ({share:.0%}): это слишком много, данные не загружены. "
                       "Скорее всего выбраны не те столбцы или в файле другой формат дат или чисел.")
            self.log.add_text("too_many_dropped", msg, count=dropped)
            rep = self._report(status="failed", rows_loaded=0, rows_dropped=dropped, issues=self.log.build(),
                               error_message_ru=msg, summary_ru=msg, finished_at=utc_now())
            return ImportResult(report=rep, plan=self.m)
        rep = self._report(status="done", rows_loaded=loaded, rows_dropped=dropped)
        self._quality(kind, recs)
        rows, keys = self._finish(kind, recs, rep)
        rep.issues = self.log.build()
        months = sorted({r["date"].strftime("%Y-%m") for r in recs})
        rep.period_from, rep.period_to = months[0], months[-1]
        warn = sum(1 for i in rep.issues if i.severity == "warning")
        rep.summary_ru = (f"Загружено {loaded} из {total} {plural(total, 'строки', 'строк', 'строк')}"
                          f"{f', отброшено {dropped}' if dropped else ''}. Период: {months[0]} — {months[-1]}."
                          f"{f' Предупреждений: {warn}.' if warn else ''}")
        rep.finished_at = utc_now()
        res = ImportResult(report=rep, plan=self.m)
        if kind == "sales":
            res.sales, res.sale_keys = rows, keys
        else:
            res.money, res.money_keys = rows, keys
        return res

    # ------------------------------------------------------------ качество
    def _quality(self, kind: str, recs: list[dict]) -> None:
        log, cols = self.log, self.m.columns
        n_all = len(recs)
        # приведение написаний
        for f in (("product", "customer", "channel") if kind == "sales" else ("category", "counterparty")):
            if f not in cols:
                continue
            old = [r[f] for r in recs]
            new, merged = canonical_spelling(old)
            if merged:
                changed = 0
                for r, v in zip(recs, new):
                    if r[f] != v:
                        changed += 1
                        log.add("merged_spellings", "В столбце «{col}» одинаковые названия были написаны по-разному "
                                "(регистр, пробелы): объединено вариантов {k}, исправлено {n}.", column=cols[f], row=r["rn"],
                                count=1, k=merged)
                        r[f] = v
        # пустые необязательные поля
        for f in ("customer", "channel", "unit_cost", "order_id", "counterparty", "category"):
            if f in cols:
                empty = [r for r in recs if r.get(f) is None]
                tmpl = "В столбце «{col}» пустых значений: {count} ({pct}%)."
                if f == "order_id" and getattr(self, "long_order_ids", None):
                    tmpl += f" Из них длиннее {MAX_ORDER_ID} знаков (номер не сохранён): {len(self.long_order_ids)}."
                for r in empty:
                    log.add("empty_optional", tmpl, column=cols[f], row=r["rn"], pct=round(100 * len(empty) / n_all))
        if kind == "sales" and "quantity" not in cols:
            log.add("quantity_defaulted", "Столбец количества не выбран: у {n} принято количество 1 (для услуг это нормально).",
                    count=n_all)
        n_comp = sum(1 for r in recs if r.get("computed"))
        if kind == "sales" and n_comp:
            log.add("amount_computed", ("Столбец суммы не выбран" if "amount" not in cols else "Сумма не заполнена")
                    + ": у {n} сумма посчитана как количество × цена за единицу.", count=n_comp)
        if kind == "money" and "category" not in cols:
            log.add("category_defaulted",
                    f"Столбец категории не выбран: {{n}} получили категорию «{DEFAULT_CATEGORY}». "
                    "Без категорий анализ расходов будет неточным.", count=n_all)
        if kind == "money" and self.m.direction_from_sign and "direction" not in cols:
            log.add("direction_from_sign", "Направление платежа определено по знаку суммы (минус — расход): {n}.", count=n_all)
        if kind == "money" and "amount_in" in cols and "amount_out" in cols and "amount" not in cols:
            log.add("direction_from_columns", "Направление платежа определено по тому, в каком столбце стоит сумма: «{a}» или «{b}» ({n}).",
                    count=n_all, a=cols["amount_in"], b=cols["amount_out"])
        # знаки в продажах
        if kind == "sales":
            for r in recs:
                if (r["quantity"] > 0 and r["amount"] < 0) or (r["quantity"] < 0 and r["amount"] > 0):
                    log.add("sign_mismatch", "{n} с разными знаками количества и суммы (например, количество плюс, сумма минус). "
                            "Строки загружены как есть, проверьте.", row=r["rn"])
                if r["quantity"] < 0 and r["amount"] < 0:
                    log.add("returns", "Возвратов (отрицательные количество и сумма): {count}. Они вычитаются из выручки.", row=r["rn"])
                if r["amount"] == 0:
                    log.add("zero_amount", "Продаж с нулевой суммой: {count}.", column=cols.get("amount"), row=r["rn"])
        # выбросы
        if kind == "sales":
            groups = {"amount": [r["amount"] for r in recs], "quantity": [r["quantity"] for r in recs]}
            for f, vals in groups.items():
                if f in cols:
                    for i in log_outliers(vals):
                        log.add(f"outlier_{f}",
                                "Необычно большое или малое значение в столбце «{col}»: {n}. Строки загружены, но проверьте, нет ли опечатки (лишний ноль и т. п.).",
                                column=cols[f], row=recs[i]["rn"])
            prices = [(r["amount"] / r["quantity"]) if r["quantity"] else None for r in recs]
            for i in price_outliers([r["product"] for r in recs], prices):
                log.add("outlier_price", "Цена за единицу сильно отличается от обычной для этого товара: {n}. Строки загружены, проверьте.",
                        row=recs[i]["rn"])
        else:
            for d in ("in", "out"):
                sub = [r for r in recs if r["direction"] == d]
                for i in log_outliers([r["amount"] for r in sub]):
                    log.add("outlier_amount", "Необычно большая или малая сумма платежа: {n}. Строки загружены, но проверьте, нет ли опечатки.",
                            column=cols.get("amount"), row=sub[i]["rn"])
        # пропущенные месяцы
        gaps = missing_months(r["date"].strftime("%Y-%m") for r in recs)
        if gaps:
            shown = ", ".join(gaps[:6]) + (f" и ещё {len(gaps) - 6}" if len(gaps) > 6 else "")
            log.add_text("month_gaps", f"В файле нет данных за {'месяц' if len(gaps) == 1 else 'месяцы'}: {shown}. "
                         "Показатели за эти периоды будут нулевыми или пропущены.", count=len(gaps))
        # валюта
        if "currency" in cols and self.currency:
            for r in recs:
                cc = currency_code(r["cur"])
                if cc and cc != self.currency:
                    log.add("currency_mismatch",
                            f"В столбце «{cols['currency'].replace('{', '{{').replace('}', '}}')}» {{n}} в валюте, отличной от валюты "
                            f"компании ({self.currency}). Суммы не пересчитываются: приведите файл к одной валюте.", row=r["rn"])

    # ------------------------------------------------------------ строки и ключи
    def _finish(self, kind: str, recs: list[dict], rep: UploadReport):
        if kind == "sales":
            rows = [SaleRow(date=r["date"], product=r["product"], quantity=r["quantity"], amount=r["amount"],
                            customer=r["customer"], channel=r["channel"], unit_cost=r["unit_cost"], order_id=r["order_id"])
                    for r in recs]
            hashes = [row_hash(sale_key_parts(s.date.isoformat(), s.product, s.quantity, s.amount, s.customer, s.channel,
                                              s.unit_cost, s.order_id)) for s in rows]
        else:
            rows, unmapped = [], Counter()
            unmapped_rows: list[int] = []
            for r in recs:
                category = r["category"] or DEFAULT_CATEGORY
                cl, found = cat.resolve(r["direction"], category, self.cmap)
                if not found:
                    unmapped[(r["direction"], category)] += 1
                    unmapped_rows.append(r["rn"])
                rows.append(MoneyRow(date=r["date"], amount=r["amount"], direction=r["direction"], category=category,
                                     counterparty=r["counterparty"], cost_class=cl))
            hashes = [row_hash(money_key_parts(m.date.isoformat(), m.amount, m.direction, m.category, m.counterparty))
                      for m in rows]
            rep.unmapped_categories = []
            for (d, c), n in unmapped.most_common():
                item: dict[str, Any] = {"direction": d, "category": c, "rows": n}
                hint = cat.hint_for(d, c)
                if hint and cat.class_ok(d, hint):
                    item["suggested_cost_class"] = hint
                rep.unmapped_categories.append(item)
            if unmapped:
                k = len(unmapped)
                col = self.m.columns.get("category")
                tmpl = (f"Категорий без заданного класса: {k} ({{n}}). Приходы отнесены к «revenue», расходы к «opex». "
                        "Если среди них есть себестоимость, налоги или кредиты, задайте класс категории, иначе прибыль будет посчитана неточно.")
                for rn in unmapped_rows:
                    self.log.add("unmapped_categories", tmpl, column=col, row=rn)
        keys = assign_dup_idx(hashes)
        dups = [r["rn"] for r, k in zip(recs, keys) if k.dup_idx > 0]
        rep.exact_duplicate_rows = len(dups)
        for rn in dups:
            self.log.add("exact_duplicates",
                         "{n} полностью совпадают с другими строками файла. Они сохранены (одинаковые продажи бывают), "
                         "но если это двойной ввод, удалите повторы в файле и загрузите его снова.", row=rn)
        return rows, keys
