# backend/triz — ТРИЗ-гипотезы по колесу баланса (Часть Ч18)

По снимку `WheelSnapshot` (Ч17) код находит противоречия между осями колеса и предлагает приёмы
из 40 приёмов Альтшуллера. Выход — список `TrizHypothesis` (контракт v1.2.5,
`contracts/triz_hypothesis.schema.json`, правило R8). Гипотеза — предположение, а не причина.

```python
from backend.triz import build_hypotheses, build_for_history

hyps = build_hypotheses(snapshot, history=company_snapshots)  # [] — противоречий нет (API: 200 [])
by_snapshot = build_for_history(company_snapshots)            # {snapshot_id: [TrizHypothesis]}
```

`history` — полные снимки той же компании; нужен для пар с условием (сейчас p_relations_vs_cost).
Без него такие пары не срабатывают.

**Тексты для языковой модели.** При склейке системы запрос LlmTextRequest(task = "triz") собирает функция Ч19
`backend.llm.triz_idea.triz_request`. Функция `backend.triz.llm_request(h, snapshot, profile_card=None, history=...)`
оставлена как эталон набора facts от Ч18 и для тестов; при `profile_card = None` карточка передаётся пустой строкой.

| Файл | Назначение |
|---|---|
| triz_pairs.json | библиотека пар (предложение для `contracts/registries/triz_pairs.json`, запрос к Ч3) |
| principles.py | 40 приёмов: номер → name_ru [проверить по изданию] |
| library.py | загрузка и проверка библиотеки, хеш правил |
| service.py | отбор противоречий, сборка гипотез |
| texts.py | шаблонные тексты, формат чисел как у драйверов колеса |
| llm_facts.py | facts для LlmTextRequest(task = "triz") |

Правила отбора:

1. Ось участвует, только если у неё есть score (`source = none` пропускается).
2. Пара `[сильная, слабая]` срабатывает: сильная ≥ 7,0, слабая ≤ 4,5, разрыв ≥ 3,0 (пороги в `defaults`,
   у пары можно переопределить). Если у пары есть `condition`, показатель драйвера оси должен вырасти к тому же
   месяцу прошлого года не меньше чем на `min_increase`: p_relations_vs_cost («дорогие постоянные расходы»)
   срабатывает только при росте доли постоянных расходов (fixed_cost_share) на 3 п. п. и больше. В предварительном
   колесе и без снимка прошлого года такая пара не срабатывает.
3. Сила = разрыв баллов. Порядок: разрыв ↓, балл слабой оси ↑, порядок пары в библиотеке.
4. Одна гипотеза на слабую ось, не больше 3 на снимок.
5. `confidence = medium`: полный снимок, обе оси по данным (`data` или `both`), разрыв ≥ 4,0; иначе `low`.
   Предварительный снимок — всегда `low`.
6. `id` = uuid5(snapshot_id, pair_code, хеш библиотеки); `created_at` = created_at снимка (можно передать явно).
   Одинаковый вход даёт побайтно одинаковый выход; порядок осей во входе не влияет.

Тексты: шаблоны библиотеки без чисел, кроме шкалы «из 10»; подставляются баллы двух осей и текст первого
драйвера слабой оси с `effect = down` (тексты драйверов — шаблоны Ч17, без названий клиентов и товаров).
`llm_used_fallback = true`, `llm_numbers_verified = true`, пока Ч19 не подключён.

Библиотека ищется так: аргумент → `TRIZ_PAIRS` → `contracts/registries/triz_pairs.json` → копия в модуле.

Тесты: `python -m pytest backend/triz/tests -q` (из корня). Пути: `TRIZ_CONTRACTS` (по умолчанию `contracts/`),
`WHEEL_RESULTS` (по умолчанию `experiments/wheel/results/`, папки компаний с `snapshots.json` и `preliminary.json`).

Прогон: `python3 -m experiments.triz.run_wheel --wheel experiments/wheel/results --out experiments/triz/results`.

## Источники

Список приёмов и их деловое прочтение (выходные данные сверены 2026-12-12, страницы — [проверить]):

1. Альтшуллер Г. С. Найти идею. Введение в теорию решения изобретательских задач. — Новосибирск: Наука, 1986. —
   Приложение: основные приёмы устранения технических противоречий (список 40 приёмов). [проверить: страницы]
2. Mann D., Domb E. 40 Inventive (Business) Principles with Examples // The TRIZ Journal. — 1999. — September.
   URL: https://the-trizjournal.com/40-inventive-business-principles-examples/
3. Souchkov V. 40 Inventive Principles with Examples: Business and Management Systems and Applications. —
   ICG Training & Consulting, 2007–2022. URL: https://wumm-project.github.io/Texts/BusinessPrinciples-en.pdf
4. Zhang J., Chai K.-H., Tan K.-C. 40 Inventive Principles with Applications in Service Operations Management //
   The TRIZ Journal. — 2003. — December.
   URL: https://the-trizjournal.com/40-inventive-principles-applications-service-operations-management/

В `triz_pairs.json` те же источники лежат в `sources` (S1–S4), а `basis_ru` каждой пары указывает, откуда пара и на
какие источники опираются приёмы. Привязки пар к приёмам учебные и требуют подтверждения экспертом (ТЗ v3, FR-25).
