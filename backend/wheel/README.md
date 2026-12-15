# backend/wheel — колесо баланса бизнеса (Часть Ч17)

Девять осей шаблона Остервальдера, шкала 0..10 (0 — критический риск), снимок `WheelSnapshot`
(контракт v1.2.3, `contracts/wheel_snapshot.schema.json`) за каждый полный месяц и предварительное колесо по анкете.

Импорт (запуск из корня репозитория):

```python
from backend.wheel import build_preliminary, company_data, build_full, build_history

pre = build_preliminary(profile)                        # kind=preliminary, period=None
cd = company_data(sales_rows, money_rows, company, category_map)   # один раз на компанию
snap = build_full(cd, profile, "2026-09")               # kind=full за месяц
history = build_history(sales_rows, money_rows, company, profile, category_map)  # все полные месяцы
```

`profile` — BusinessProfile (нужны `company_id`, `version`, `answers`); `company` — Company
(`opening_balance` и `opening_balance_date` нужны для запаса денег). `created_at` можно передать явно:
при одинаковом входе результат совпадает побайтно, `snapshot_id` = uuid5 от компании, вида, периода,
версии профиля и хеша правил.

| Файл | Назначение |
|---|---|
| rules.yaml | правила: показатели, пороги «плохо → хорошо», веса, признаки анкеты, расхождения, подписи ответов |
| rules.py | загрузка и проверка правил, условия по ответам, коды драйверов |
| metrics.py | значения показателей за месяц: таблица Ч7 + величины по строкам (канал, поставщик, оплата, клиенты за 12 мес.) |
| scoring.py | нормализация, балл оси, источник, драйверы, расхождения, сборка снимка |
| service.py | build_preliminary, build_full, build_history |
| drivers_registry.py | сверка `contracts/registries/drivers.json` с rules.yaml; предложение реестра для Ч3 |

Правила источника (решение автора 2026-12-04, R6, R7): данные и анкета не смешиваются.
Есть данные и признак анкеты → `both`, `score = data_score`, `mismatch` при расхождении;
только данные → `data`; только анкета → `profile`; ничего → `none` (`score = null`, драйверов нет).
`key_activities` по анкете не оценивается. Предварительное колесо: только `profile` или `none`.

Зависимость: `backend.monitoring` (Ч7) — `prepare_sales`, `prepare_money`, `monthly_table`,
`complete_periods`. Модуль мониторинга не меняется.

Тесты: `python -m pytest backend/wheel/tests -q`. Пути: `contracts/` (схемы, `WHEEL_CONTRACTS`)
и `data/sets/` (наборы Ч4, `WHEEL_CH4_DATA`); без них соответствующие тесты пропускаются.

Прогон на наборах Ч4: `python3 -m experiments.wheel.run_ch4 --data data/sets --out experiments/wheel/results`.

Реестр драйверов живёт только в контрактах (`contracts/registries/drivers.json`, закрытый реестр v1.2.3).
Сверка: `python3 -m backend.wheel.drivers_registry --contracts contracts`; после правки правил —
`--propose файл.json` и запрос к Ч3.

v1.2.3: у драйвера есть `metric` (id показателя; null у признака анкеты) и `value` (число, стоящее в
`text_ru` вместо {value}, округление половины вверх до 0,1). При `source = none` заполняется
`none_reason_ru` («По данным: …. По анкете: ….»), иначе null.
