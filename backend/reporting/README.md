# backend/reporting — выводы и отчёт (Часть Ч9), контракты v1.2.5

Отчёт из результата диагностики Ч8 простым языком. Базовый и запасной режим — шаблоны;
языковая модель подключается в Ч19 и проверяется той же функцией `verify_text`.

```python
from backend.reporting import build_report, to_markdown, apply_to_diagnosis
rep = build_report(res.diagnosis, currency="KZT", profile_card=card_text)   # только контракт Diagnosis
rep.data                 # Report, schema_version "1.0" (contracts/report.schema.json)
rep.verification.ok      # каждое число текста сверено с фактом
to_markdown(rep.data)    # текст для просмотра и копирования (не вёрстка)
apply_to_diagnosis(res.diagnosis, rep)   # копия Diagnosis: summary_ru, llm_used_fallback=True, llm_numbers_verified
```

Работа только по контракту Diagnosis v1.2.2:
- оценка значимости — `Diagnosis.assessment` (при `null` нет блока «Насколько это необычно» и графика «было / стало»);
  внутренний результат Ч8 (`res.assessment`: status_ru, hypotheses_detail, dimension_scores…) не читается;
- текст статуса — по `assessment.status`; разрезы анкеты — `assessment.profile_dimensions`, `profile_version = null` — анкета не учитывалась;
- смысл суммы по разрезу — `hot_spots[].measure` (revenue — выручка, gross_profit — валовая прибыль, cost — расходы,
  в cash_gap — выплаты, inflow — поступления, unpaid — недополученная оплата); value и baseline_value подписаны
  по описанию схемы v1.2.4: «в июле 2026 — …, в августе 2026 — …», для cash_gap с окном 12 месяцев «годом раньше …,
  за последние двенадцать месяцев …», для unpaid «ожидалась оплата …, фактически оплачено …»;
- cash_gap: главная величина — `decomposition_target` («за месяц / за двенадцать месяцев денег меньше ожидаемого на …»),
  доли факторов — от неё (R4 v1.2.4); `expected` и `dev_abs` не выводятся (при окне 1 месяц dev_abs ≠ decomposition_target);
- method = none: «Ожидался уровень прошлого месяца — около …» (при same_period_last_year — того же месяца прошлого года);
- «обычный разброс ±… %» — только при `assessment.expected.scale = "log"` (при `diff` — в деньгах, для cash_gap не выводится);
- тексты гипотез (title_ru, text_ru, check_ru) — из `contracts/registries/hypotheses.json`; доводы — `hypotheses[].evidence`.

Отладка: `build_report(diag, assessment={...})` подменяет `Diagnosis.assessment` в копии входа
(`assessment=None` — отчёт без оценки). Подменённый вход проверяется схемой так же.

Вход проверяется по `contracts/diagnosis.schema.json`, выход — по `contracts/report.schema.json`
(`ReportConfig.validate_input`, `validate_output`); ошибка — `ReportError`. Каталог контрактов:
`REPORTING_CONTRACTS`, иначе `DIAGNOSIS_CONTRACTS`, иначе `contracts/` в корне репозитория.

| Файл | Назначение |
|---|---|
| contracts.py | схемы и реестр гипотез из /contracts (валидатор со ссылками на common.schema.json) |
| numfmt.py | русское форматирование («2 223 866 ₸», «2,2 млн ₸», «−16,2 %»), округление ROUND_HALF_UP от десятичной записи (`round_half_up`), разбор чисел из текста |
| facts.py | реестр фактов (число + путь во входе) и сборщик абзацев `Para`: числа только через факты |
| verify.py | сверка чисел текста с фактами: строгий режим (шаблоны) и общий (текст LLM) |
| vocab.py | названия показателей, факторов (в т. ч. tax — «налоги»), разрезов, measure, статусов, месяцев; без чисел |
| phrases.json | общие шаги проверки по типу проблемы и статусу; без чисел |
| builder.py | сборка отчёта: главный вывод, статус, цифры, разложение, горячие точки, гипотезы, что проверить, графики |
| render.py | Markdown-представление |

Защита от выдумок, три уровня:
1. Шаблоны, словари и реестр гипотез не содержат цифр (тест).
2. Число вставляется только через `Para.money/pct/num/year(fact_id)` — у каждого числа есть след
   `trace[] = {fact_id, source: "diagnosis.hot_spots[0].contribution_abs", value, displays, used_in}`.
   Пути: `diagnosis.…`, оценка — `diagnosis.assessment.…`; `…#k` — k-е число готовой строки Ч8;
   `diagnosis.assessment.expected.sigma*100` — σ шкалы log в процентах.
3. После сборки весь текст разбирается заново. Строгий режим (шаблоны): число абзаца должно в точности
   равняться факту, объявленному этим абзацем, округлённому ROUND_HALF_UP до показанного разряда
   (7 861 964,5 → только «7 861 965»), и каждый объявленный факт обязан в абзаце показаться (ловит подмену
   числа другим верным числом, например год базы → год периода). Иначе `ReportError`.
   Общий режим (`verify_text` без `exact`, текст LLM в Ч19): допуск — половина последнего разряда включительно.

Фикстуры `tests/fixtures/<пример>.json` — копии `contracts/examples/diagnosis.<пример>.example.json`
(выход Ч8; R5: тексты гипотез = реестр). При новом выпуске реестра гипотез их нужно заменить.

Тесты: `python -m pytest backend/reporting/tests -q` (приёмка на выходе Ч8 ищет
`experiments/diagnosis/results/examples`, путь можно задать `REPORTING_CH8_EXAMPLES`).
Примеры и опыт с искажениями: `python3 -m experiments.reporting.run_examples` → `experiments/reporting/results/`
(summary.md: сверка по примерам, искажения всех чисел всех абзацев, список не пойманных).
Запрос к Ч8 по формулировкам гипотез: `experiments/reporting/hypotheses_request_ch8.md` и `.json`.
