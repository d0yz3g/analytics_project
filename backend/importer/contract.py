"""Закрытые реестры контрактов v1.2.3, которые использует импорт.

Копия значений из /contracts/registries/enums.json (upload_issue_codes, upload_issue_default_severity,
upload_issue_file_level, api_error_codes, column_mapping_fields). Модуль не читает /contracts во время работы, чтобы не зависеть
от раскладки репозитория; совпадение с enums.json проверяет tests/test_contract_v12.py.
"""
from __future__ import annotations

# code -> severity по умолчанию (enums.json -> upload_issue_default_severity), порядок как в enums.json
ISSUE_SEVERITY: dict[str, str] = {
    "empty_date": "error", "bad_date": "error", "date_future": "error", "date_out_of_range": "error",
    "empty_product": "error", "empty_quantity": "error", "bad_quantity": "error", "zero_quantity": "error",
    "empty_amount": "error", "bad_amount": "error", "amount_not_positive": "error", "both_directions": "error",
    "unknown_direction": "error", "empty_direction": "error", "total_row": "error", "zero_row": "error",
    "huge_number": "error", "no_amount": "error",
    "blank_rows": "warning", "empty_optional": "warning", "exact_duplicates": "warning",
    "unmapped_categories": "warning", "outlier_quantity": "warning", "outlier_amount": "warning",
    "outlier_price": "warning", "ambiguous_date_order": "warning", "ambiguous_number": "warning",
    "amount_computed": "warning", "bad_unit_cost": "warning", "category_defaulted": "warning",
    "currency_mismatch": "warning", "direction_from_columns": "warning", "direction_from_sign": "warning",
    "merged_spellings": "warning", "mixed_date_format": "warning", "month_gaps": "warning",
    "quantity_defaulted": "warning", "returns": "warning", "sign_mismatch": "warning", "zero_amount": "warning",
    "too_many_dropped": "error", "duplicate_existing": "info",
}
ISSUE_CODES: tuple[str, ...] = tuple(ISSUE_SEVERITY)

# Коды уровня файла (enums.json -> upload_issue_file_level, R9 v1.2.3): column = null, example_rows может быть пустым.
FILE_LEVEL_CODES: frozenset[str] = frozenset({
    "too_many_dropped", "month_gaps", "currency_mismatch", "blank_rows",
    "quantity_defaulted", "amount_computed", "category_defaulted", "direction_from_sign", "direction_from_columns"})
# Коды сопоставления (R9 v1.2.3): count = число загруженных строк
MAPPING_LEVEL_CODES: frozenset[str] = frozenset({
    "quantity_defaulted", "amount_computed", "category_defaulted", "direction_from_sign", "direction_from_columns"})

# Строка отброшена (severity error, кроме too_many_dropped, который относится к файлу).
ROW_DROP_CODES: frozenset[str] = frozenset(c for c, s in ISSUE_SEVERITY.items() if s == "error") - {"too_many_dropped"}

API_ERROR_CODES: tuple[str, ...] = (
    "validation_error", "unauthorized", "not_found", "conflict", "email_taken", "company_exists",
    "profile_incomplete", "not_enough_data", "file_too_large", "unsupported_file_type", "file_unreadable",
    "mapping_invalid", "currency_locked", "internal_error",
)

# Внутренние коды чтения файла (reader.py) -> код ошибки API (ApiError.error.code).
READER_TO_API: dict[str, str] = {
    "file_too_big": "file_too_large", "xlsx_too_big": "file_too_large", "too_many_rows": "file_too_large",
    "xls_unsupported": "unsupported_file_type", "format_unsupported": "unsupported_file_type",
    "no_sheet": "mapping_invalid", "bad_header_row": "mapping_invalid",
    "not_text": "file_unreadable", "bad_encoding": "file_unreadable", "bad_csv": "file_unreadable",
    "bad_xlsx": "file_unreadable", "empty_file": "file_unreadable", "no_data_rows": "file_unreadable",
}


def api_code(internal: str) -> str:
    if internal in API_ERROR_CODES:
        return internal
    return READER_TO_API.get(internal, "file_unreadable")


# Поля ColumnMapping.mapping по контракту v1.2.3 (column_mapping.schema.json, enums.json -> column_mapping_fields, R21).
# Порядок полей в каждом виде задаёт порядок ключей при выводе.
MAPPING_FIELDS = {
    "sales": ("date", "product", "quantity", "amount", "unit_price", "customer", "channel", "unit_cost", "order_id", "currency"),
    "money": ("date", "amount", "direction", "amount_in", "amount_out", "category", "counterparty", "currency"),
}
CURRENCIES = ("KZT", "RUB", "USD", "EUR")

# Ограничения длины строк контрактов
MAX_TEXT = 300       # product, customer, channel, category, counterparty, имя столбца
MAX_ORDER_ID = 100   # SaleRow.order_id
MAX_SHEET = 100
