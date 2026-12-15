# backend/llm — фасад языковой модели (Часть Ч19), контракты v1.2.5

Модель только формулирует текст по готовой структуре и ничего не считает. Наружу уходят только
`facts` по схеме `LlmTextRequest` и `profile_card` без названия компании (R14). Каждое число ответа
сверяется с `facts` функцией `verify_text` из `backend/reporting/verify.py` (общий режим). При любом
сбое возвращается шаблон части-владельца: `used_fallback = true`, `numbers_verified = true`.

```python
from backend.llm import propose_card, report_summary, apply_llm_to_diagnosis, triz_idea

card = propose_card(answers, name, industry, currency)          # CardProposal {card_text, card_source}
res  = report_summary(diagnosis, rep.data, profile=business_profile)   # LlmTextResult
diag = apply_llm_to_diagnosis(diagnosis, res)                    # summary_ru, llm_used_fallback, llm_numbers_verified
hyp  = triz_idea(triz_hypothesis, snapshot=wheel_snapshot, profile=business_profile)

from backend.llm import generate                                  # общий вход: LlmTextRequest + шаблон → LlmTextResult
generate(request, fallback_text, table=pseudonyms)
```

Решения координатора от 12.12.2026 (версия 1.1):

- **Report Ч9 остаётся шаблонным.** Текст модели попадает только в `Diagnosis.summary_ru` через
  `apply_llm_to_diagnosis`; интерфейс показывает его отдельным блоком «подготовлено ИИ».
  `apply_llm_to_report` — **необязательная**, при склейке не используется (оставлена для опытов).
- **Наружу только `card_for_llm`.** `report_summary` и `triz_idea` принимают `profile`
  (BusinessProfile: `name`, `industry`, `currency`, `answers`) и сами собирают `card_for_llm` из кодов
  ответов. `card_text` и `card_source` профиля не читаются, карточка владельца (`card_source = user`)
  наружу не уходит. Параметров `profile_card` и `company_name` больше нет: название берётся из `profile.name`.
- **Охрана приватности:** точное вхождение настоящих названий и названия компании во весь промпт плюс
  поиск по основе названия компании: для каждого слова длиннее 4 букв — первые max(5, длина − 3)
  букв без учёта регистра, с начала слова. Основы ищутся в переменной части промпта (facts и карточка),
  постоянные тексты Ч19 не проверяются. Найдено — запрос не уходит, шаблон.
- **Причина отказа только в журнале** (`logging`, логгер `backend.llm`, уровень INFO, без настоящих
  названий). Наружу — только поля контракта. Функции `*_detailed` возвращают `Outcome` с причиной:
  они для тестов и `manual_run`, склейка вызывает функции без `_detailed`.

## Настройка (переменные окружения)

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `groq`, `gemini`, `ollama`, `none`; `auto` — groq при `GROQ_API_KEY`, иначе gemini при `GEMINI_API_KEY`, иначе `none` |
| `LLM_PROVIDER_FALLBACK` | — | второй провайдер, если основной не ответил |
| `GROQ_API_KEY`, `GROQ_MODEL` | —, `openai/gpt-oss-120b` | Groq (OpenAI-совместимый API) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | —, `gemini-flash-latest` | Gemini API (Google AI Studio) |
| `OLLAMA_HOST`, `OLLAMA_MODEL` | `http://localhost:11434`, `qwen2.5:7b-instruct` | локальная модель |
| `LLM_TIMEOUT` | `20` | таймаут одного запроса, с |
| `LLM_RETRIES` | `1` | повторов при таймауте, сбое сети, 429, 5xx |
| `LLM_TEMPERATURE` | `0.2` | |
| `LLM_CACHE` | `memory` | `memory`, `off` или путь к каталогу |
| `LLM_DISABLED` | `0` | `1` — всегда шаблон |

Без ключа, при `none`, при ошибке — шаблон. Названия моделей по умолчанию [проверить] в консоли провайдера.

## Как устроено

| Файл | Назначение |
|---|---|
| `config.py` | настройки из окружения |
| `providers.py` | Groq, Gemini, Ollama через `urllib`; ошибки → `ProviderError(retryable, kind)` |
| `pseudonyms.py` | «ТОО «Альфа»» ↔ «Клиент A»; обратная подстановка терпит склонение и кириллические А/В/С… |
| `builders.py` | `LlmTextRequest` для report, card, triz; реестр фактов для сверки (`factsheet`) |
| `prompts.py` | системный промпт, задания, словарь кодов (только коды из facts) |
| `facade.py` | `LlmFacade.generate`: схема → охрана приватности → кэш → провайдер → проверки → раскрытие |
| `cache.py` | кэш по sha256 промпта; хранится только ответ, прошедший проверки |
| `integrations.py` | точки подключения Ч5, Ч9, Ч18 |
| `contracts_io.py` | схемы и реестры из `/contracts` (`LLM_CONTRACTS` или `CONTRACTS_DIR`) |
| `manual_run.py` | ручной прогон: 5 отчётов и 5 карточек на реальном провайдере |

Проверки ответа (первая сработавшая — причина отказа, `Outcome.reason`):
`empty`, `not_russian`, `foreign_script`, `real_name` (настоящее название в ответе),
`invented_name` (ТОО/ИП/ООО «…»), `too_long`, `unverified_number` (число не совпало ни с одним
фактом с допуском половины последнего разряда), `wrong_direction` (вывод отчёта: «выросла» при
снижении и наоборот), `unknown_alias`, `too_long` после подстановки названий. До вызова:
`disabled`, `bad_request`, `privacy_guard`, `no_provider`; после: `provider_error`, `bad_result`,
`internal_error`.

Лимиты длины: вывод отчёта 800, карточка 800 (минус место под название), идея ТРИЗ 600.

## Тесты

```bash
python -m pytest backend/llm/tests -q
TRIZ_RESULTS=experiments/triz/results python -m pytest backend/llm/tests/test_triz_results.py -q   # гипотезы Ч18
python -m backend.llm.manual_run --dry-run          # промпты без сети
GROQ_API_KEY=... python -m backend.llm.manual_run   # реальный прогон → experiments/llm/results/
```

Нужны `jsonschema`, `referencing`, `pytest`, а также `backend/reporting` (`facts.py`, `verify.py`,
`numfmt.py`) и `backend/profile/card.py`.
