"""Часть Ч6: импорт данных (контракты v1.2.2). Файл xlsx/csv -> чистые SaleRow и MoneyRow + UploadReport.

Два шага загрузки:
    preview = analyze_file(content, filename)                    # UploadPreview, suggested_mapping
    result  = import_file(content, filename, mapping=ColumnMapping)  # подтверждённое сопоставление

Наружу через to_dict() выходят только объекты контрактов. Пакет не обращается к сети и не пишет файлы.
"""
from .categories import CategoryMapError, load_category_map_csv, normalize_category_map
from .contract import FILE_LEVEL_CODES, ISSUE_CODES, ISSUE_SEVERITY
from .mapping import suggest_mapping, validate_mapping
from .models import (ColumnMapping, DedupKey, FieldSuggestion, ImporterError, ImportResult, Issue, MappingInvalid,
                     MappingPlan, MappingSuggestion, MoneyRow, SaleRow, UploadPreview, UploadReport)
from .pipeline import analyze_file, import_file
from .quality import money_key_parts, row_hash, sale_key_parts

__all__ = [
    "CategoryMapError", "ColumnMapping", "DedupKey", "FILE_LEVEL_CODES", "FieldSuggestion", "ISSUE_CODES",
    "ISSUE_SEVERITY", "ImportResult", "ImporterError", "Issue", "MappingInvalid", "MappingPlan", "MappingSuggestion",
    "MoneyRow", "SaleRow", "UploadPreview", "UploadReport", "analyze_file", "import_file", "load_category_map_csv",
    "money_key_parts", "normalize_category_map", "row_hash", "sale_key_parts", "suggest_mapping", "validate_mapping",
]
