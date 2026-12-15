# /contracts: контракты данных v1.2.6

Часть Ч3 проекта «Система мониторинга и анализа бизнес-показателей МСБ». Источник истины для обмена данными между частями.

## Состав

| Что | Где |
| --- | --- |
| JSON Schema (draft 2020-12), 24 файла | `*.schema.json` |
| Реестр показателей (29, с формулами и хорошим направлением) и закрытые перечисления | `registries/indicator_registry.json`, `registries/enums.json` |
| Реестр гипотез диагностики (36, ведёт diagnosis) | `registries/hypotheses.json` |
| Реестр драйверов колеса (27, ведёт wheel) | `registries/drivers.json` |
| Реестр ТРИЗ-пар колеса (10 пар, ведёт triz) | `registries/triz_pairs.json` |
| Допустимые примеры (37), в том числе 5 диагностик Ч8 и отчёт | `examples/` |
| Правила, которые схема не выражает (R1–R22) | `RULES.md` |
| Тесты контрактов, сверка со схемой БД, эталон row_hash | `tests/test_contracts.py`, `tests/row_hash_ref.py`, `tests/row_hash_vectors.json` |
| Схема PostgreSQL, миграции v1.0 → v1.1 → v1.2 → v1.2.3 → v1.2.4 → v1.2.6, ER-диаграмма | `schema.sql`, `migrations/v1_0_to_v1_1.sql`, `migrations/v1_1_to_v1_2.sql`, `migrations/v1_2_2_to_v1_2_3.sql`, `migrations/v1_2_3_to_v1_2_4.sql`, `migrations/v1_2_5_to_v1_2_6.sql`, `er.mmd` |
| Что изменилось | `CHANGELOG.md` |


## Проверка

```bash
pip install jsonschema referencing pytest
python3 tests/test_contracts.py        # или: pytest tests/test_contracts.py
CH5_IMPACT_RULES=../backend/profile/impact_rules.json python3 tests/test_contracts.py   # со сверкой кодов профиля
```

Без `CH5_IMPACT_RULES` тест ищет `../backend/profile/impact_rules.json`; если файла нет, сверка с правилами Ч5 пропускается с пометкой в выводе.

Тест проверяет метасхему, допустимые и заведомо неверные данные, а также совпадение перечислений и ограничений со `schema.sql`. Формат `date-time` не проверяется (нужна библиотека `rfc3339-validator`).

## Как проверять данные в своей части

```python
import json, glob
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

reg = Registry()
for p in glob.glob('contracts/*.schema.json'):
    s = json.load(open(p, encoding='utf-8'))
    reg = reg.with_resource(s['$id'], Resource.from_contents(s, default_specification=DRAFT202012))
schema = json.load(open('contracts/diagnosis.schema.json', encoding='utf-8'))
errors = list(Draft202012Validator(schema, registry=reg, format_checker=FormatChecker()).iter_errors(data))
```

В TypeScript используйте Ajv 2020 (`ajv/dist/2020`) с `ajv-formats` и загрузкой всех схем по `$id`.

## Важно

- Схемы используют `if/then/else`, `contains` и `dependentRequired`. Генераторы типов (Pydantic, TypeScript) эти условия могут не перенести, поэтому на границах частей данные проверяет валидатор схем.
- Правила, которые схема не выражает (суммы разложения, формулы изменений, ключ строки и т. п.), перечислены в `RULES.md` (R1–R22). Их проверяют тесты модуля-владельца.
- Менять контракты можно только через Часть Ч3.
