# backend/importer — импорт данных (Часть Ч6), контракты v1.2.3

Файл xlsx/csv → чистые `SaleRow` / `MoneyRow` + `UploadReport` по `/contracts`. Файлы не сохраняются, сеть не используется.

```python
from backend.importer import analyze_file, import_file, ImporterError, MappingInvalid

preview = analyze_file(content, "sales.xlsx")            # UploadPreview; нечитаемый файл -> ImporterError (.api_code)
body = preview.to_dict()                                 # проходит upload_preview.schema.json
res = import_file(content, "sales.xlsx", mapping=body["suggested_mapping"],   # ColumnMapping (dict или объект)
                  category_map=..., currency="KZT")      # неверный mapping -> MappingInvalid (mapping_invalid)
res.status                  # "done" | "failed" | "needs_mapping"
res.sales / res.money       # строки; .to_dict() без пустых необязательных полей
res.sale_keys / res.money_keys   # (row_hash, dup_idx) по R11, параллельно строкам
res.report.to_dict()        # UploadReport по upload_report.schema.json
res.error_code              # код ApiError, если файл не прочитан
```
ColumnMapping по R21: продажи — date, product и amount или unit_price (quantity необязательно); деньги — date и ровно один
способ направления: amount + direction (direction_values), amount_in + amount_out или amount + `direction_from_sign: true`;
category необязательна; currency — только для проверки currency_mismatch (модуль сам столбец валюты не ищет).
`import_file` без `mapping` возвращает `needs_mapping` (upload_id = null, rows_loaded = 0; kind = null, если тип не определён). `auto_confirm=True` принимает
предложенное сопоставление сразу (тесты, командная строка). `upload_id` и `created_at` можно передать из слоя API.

| Файл | Назначение |
|---|---|
| contract.py | копия закрытых реестров enums.json (коды проблем, серьёзность, коды уровня файла, коды ApiError) |
| models.py | SaleRow, MoneyRow, ColumnMapping, UploadReport, UploadPreview, Issue; внутренний MappingPlan |
| reader.py | кодировки, разделители, листы xlsx, поиск заголовка, защита от больших файлов |
| parsing.py | числа, даты, текст |
| mapping.py, vocab.py | автосопоставление по заголовку и содержимому (в том числе order_id), формат даты |
| pipeline.py | analyze_file, import_file, проверки |
| quality.py, report.py, text.py | ключ строки R11, выбросы, пропуски месяцев, журнал проблем, русские сообщения |
| categories.py | category_map → cost_class |
| cli.py | `python -m backend.importer <файл | папка набора | data/>` |

Тесты: `python -m pytest backend/importer/tests -q` (нужны `jsonschema`, `referencing` и каталог `/contracts` в корне репозитория
или `CONTRACTS_DIR`). Реальные наборы Ч4: `data/sets/<id>/upload|canonical`, `category_map.json` и `data/sets/ground_truth.json`
в `<репозиторий>/data` или `CH4_DATA_DIR`; сумма файлов набора сравнивается с canonical. Без данных тесты `test_real_data.py` падают; `CH6_ALLOW_NO_DATA=1` переводит их в пропуск.
