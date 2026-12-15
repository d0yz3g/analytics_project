# Запрос Ч18 → Ч3: реестр ТРИЗ-пар (контракты v1.2.5 → v1.2.6)

Ломает ли совместимость: нет (добавление реестра и уточнение R8).

| № | Изменение | Файлы |
|---|---|---|
| 1 | Новый реестр `registries/triz_pairs.json` (v1.1), владелец triz. Содержимое — `backend/triz/triz_pairs.json` из пакета Ч18 без изменений | registries/triz_pairs.json, README.md (таблица «Состав») |
| 2 | R8 уточнить: «pair_code есть в registries/triz_pairs.json; axes совпадают с items[].axes той же пары и в том же порядке (сильная ось, слабая ось); номера приёмов не повторяются и входят в items[].principles. Если у пары задано condition, гипотеза выдаётся только при росте показателя драйвера оси к тому же месяцу прошлого года не меньше min_increase» | RULES.md |
| 3 | Тест реестра и согласованности примера TrizHypothesis (код ниже) | tests/test_contracts.py |
| 4 | Не блокирует: в schema.sql `llm_used_fallback` и `llm_numbers_verified` допускают NULL, а в JSON-схеме они обязательные boolean. Оставить или добавить NOT NULL — на усмотрение Ч3 | schema.sql |

Формат реестра:

```json
{
  "version": "1.1", "owner": "triz", "description_ru": "...",
  "defaults": {"strong_min": 7.0, "weak_max": 4.5, "gap_min": 3.0, "medium_gap_min": 4.0, "max_per_snapshot": 3},
  "sources": [{"id": "S1", "ref_ru": "Альтшуллер Г. С. Найти идею ..."}, "... S2–S4"],
  "items": [{
    "code": "p_relations_vs_cost",
    "axes": ["customer_relationships", "cost_structure"],
    "title_ru": "...", "contradiction_ru": "... ({strong_score} из 10) ... ({weak_score} из 10) ...",
    "principles": [15, 2, 16],
    "idea_ru": "...", "check_ru": "...", "basis_ru": "... Приёмы: S1 ...; S2, S3 ...",
    "condition": {"axis": "cost_structure", "metric": "fixed_cost_share", "compare": "same_period_last_year",
                  "min_increase": 3.0, "text_ru": "Доля постоянных расходов выросла с {base_value} до {value} % ..."}
  }]
}
```

`condition` необязательное; `metric` — поле metric драйвера из registries/drivers.json на той же оси.
Код пары из примера контракта (`p_value_vs_cost`) сохранён. Названия приёмов в реестре не дублируются:
их даёт справочник модуля triz.

Предлагаемый тест (в стиле test_contracts.py):

```python
TRIZ = json.load(open(ROOT + '/registries/triz_pairs.json', encoding='utf-8'))
BLOCKS = set(SCHEMAS['common']['$defs']['block']['enum'])

def test_triz_pairs_registry():
    bad, codes = [], set()
    src = {s['id'] for s in TRIZ.get('sources', [])}
    for it in TRIZ['items']:
        c = it['code']
        if not re.match(r'^p_[a-z0-9_]+$', c) or c in codes: bad.append(c + ': код')
        codes.add(c)
        a = it['axes']
        if len(a) != 2 or a[0] == a[1] or not set(a) <= BLOCKS: bad.append(c + ': оси')
        p = it['principles']
        if not 1 <= len(p) <= 5 or len(set(p)) != len(p) or not all(1 <= n <= 40 for n in p): bad.append(c + ': приёмы')
        cond = it.get('condition')
        if cond is not None:
            drv = [d for d in DRIVERS.values() if d['block'] == cond['axis'] and d['metric'] == cond['metric']]
            if cond['axis'] not in a or not drv: bad.append(c + ': condition не согласовано с осями и drivers.json')
        if not set(re.findall(r'\bS\d+\b', it.get('basis_ru', ''))) <= src: bad.append(c + ': неизвестный источник')
    ex = json.load(open(ROOT + '/examples/triz_hypothesis.example.json', encoding='utf-8'))
    pair = next((i for i in TRIZ['items'] if i['code'] == ex['pair_code']), None)
    if pair is None or pair['axes'] != ex['axes']: bad.append('пример TrizHypothesis не согласован с реестром')
    return bad
```
