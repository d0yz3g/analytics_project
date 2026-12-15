"""Фасад языковой модели: generate(LlmTextRequest) → LlmTextResult.

Порядок:
  1. Проверка запроса по contracts/llm_text_request.schema.json.
  2. Охрана приватности: в промпте нет ни одного настоящего названия из таблицы псевдонимов
     и названия компании. Нарушение — запрос не отправляется, шаблон.
  3. Кэш по хешу промпта.
  4. Провайдер: таймаут, один повтор при сбое связи/429/5xx, затем запасной провайдер (если задан).
  5. Проверки ответа: пустой, не русский, чужая письменность, настоящее название, выдуманное
     юрлицо, неизвестный псевдоним, длина, сверка чисел verify_text (общий режим) с facts.
  6. Раскрытие псевдонимов локально, повторная проверка длины.
  7. Проверка результата по contracts/llm_text_result.schema.json.
Любой сбой → шаблонный текст, used_fallback = true. numbers_verified наружу всегда true (R14).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Iterable

from backend.reporting.verify import verify_text

from . import contracts_io, prompts
from .builders import factsheet
from .cache import cache_key, make_cache
from .config import LlmConfig
from .providers import Provider, ProviderError, Transport, make_provider, urllib_transport
from .pseudonyms import PseudonymTable

log = logging.getLogger("backend.llm")

LIMITS = {"report": 800, "card": 800, "triz": 600}
_CYR = re.compile(r"[А-Яа-яЁё]")
_FOREIGN = re.compile(r"[぀-ヿ㐀-鿿가-힯؀-ۿ]")
_LEGAL_FORM = re.compile(r"(?<![А-Яа-яЁёA-Za-z])(ТОО|ИП|ООО|АО|ПАО|ЗАО|LLP|LLC|Ltd)\s*[«\"“]")
_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_UP = re.compile(r"(вырос|выросл|увеличил|прибавил|подрос)", re.IGNORECASE)
_DOWN = re.compile(r"(сниз|упал|уменьшил|сократил|просел|меньше|потерял)", re.IGNORECASE)
_LEAD = re.compile(r"^(?:ответ|текст|вывод|карточка|идея)\s*:\s*", re.IGNORECASE)


_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+")


def name_stems(name: str) -> list[str]:
    """Основы слов названия компании: для слова длиннее 4 букв — первые max(5, длина − 3) букв
    в нижнем регистре («Медиаполе» → «медиап», «Кофейня» → «кофей», «Сладкий» → «сладк»).
    Ловит склонённые формы: «Сладкого дня» находится по «сладк». Слова до 4 букв («день») не
    проверяются: слишком много совпадений с обычными словами."""
    out = []
    for w in _WORD.findall(name or ""):
        if len(w) > 4:
            out.append(w[: max(5, len(w) - 3)].lower())
    return out


def stem_hits(text: str, names: Iterable[str]) -> int:
    """Сколько основ названий встречается в тексте с начала слова (без учёта регистра)."""
    low = text.lower()
    n = 0
    for name in names:
        for st in name_stems(name):
            if re.search(r"(?<![a-zа-яё])" + re.escape(st), low):
                n += 1
    return n


@dataclass
class Outcome:
    """Подробный итог (для журнала и ручного прогона). Наружу — только .result."""
    result: dict
    reason: str                       # ok | disabled | bad_request | privacy_guard | no_provider | provider_error | …
    provider: str | None = None
    model: str | None = None
    cached: bool = False
    raw: str | None = None            # ответ модели (с псевдонимами)
    detail: list[str] = field(default_factory=list)
    prompt: tuple[str, str] | None = None

    @property
    def used_fallback(self) -> bool:
        return self.result["used_fallback"]


def clean(raw: str) -> str:
    s = (raw or "").strip()
    s = _FENCE.sub("", s).strip()
    s = re.sub(r"(\*\*|__|^#+\s*)", "", s, flags=re.M)
    s = _LEAD.sub("", s.strip())
    s = re.sub(r"^\s*[-•*]\s+", "", s, flags=re.M)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) >= 2 and s[0] in "\"“" and s[-1] in "\"”":
        s = s[1:-1].strip()
    return s


def _contains_word(text: str, name: str) -> bool:
    return re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", text) is not None


class LlmFacade:
    def __init__(self, config: LlmConfig | None = None, *, provider: Provider | None = None,
                 fallback_provider: Provider | None = None, transport: Transport = urllib_transport, cache=None):
        self.cfg = config or LlmConfig.from_env()
        if provider is None and not self.cfg.disabled:
            provider = make_provider(self.cfg.provider, self.cfg, transport)
            if fallback_provider is None and self.cfg.fallback_provider:
                fallback_provider = make_provider(self.cfg.fallback_provider, self.cfg, transport)
        self.providers = [p for p in (provider, fallback_provider) if p is not None]
        self.cache = cache if cache is not None else make_cache(self.cfg.cache)

    # ------------------------------------------------------------------ публичный интерфейс
    def generate(self, request: dict, fallback_text: str, **kw) -> dict:
        """LlmTextRequest → LlmTextResult (словарь по контракту)."""
        return self.generate_detailed(request, fallback_text, **kw).result

    def generate_detailed(self, request: dict, fallback_text: str, **kw) -> Outcome:
        """Как generate, но с подробностями. Никогда не бросает исключений: любая ошибка — шаблон."""
        try:
            return self._generate(request, fallback_text, **kw)
        except Exception as e:      # noqa: BLE001 — фасад обязан вернуть текст
            log.exception("llm: внутренняя ошибка фасада")
            return Outcome(_result(fallback_text, True), "internal_error", detail=[type(e).__name__])

    def _generate(self, request: dict, fallback_text: str, *, table: PseudonymTable | None = None,
                  forbidden: Iterable[str] = (), max_len: int | None = None,
                  extra_glossary: dict[str, str] | None = None) -> Outcome:
        """fallback_text — шаблонный текст части-владельца; table — псевдонимы этого запроса;
        forbidden — строки, которые не должны уйти наружу (название компании)."""
        table = table or PseudonymTable()
        limit = min(max_len or LIMITS.get(request.get("task"), 800), LIMITS.get(request.get("task"), 800))

        def fb(reason: str, *detail: str, **extra) -> Outcome:
            log.info("llm fallback: %s %s", reason, "; ".join(detail)[:300])
            return Outcome(_result(fallback_text, True), reason, detail=list(detail), **extra)

        if self.cfg.disabled:
            return fb("disabled")
        errs = contracts_io.errors("llm_text_request", request)
        if errs:
            return fb("bad_request", *errs[:5])

        system, user = prompts.build(request, limit, extra_glossary)
        prompt = system + "\n" + user
        forbidden = [f for f in forbidden if f]
        leaks = [n for n in list(table.real_names()) + forbidden if n in prompt]
        if leaks:
            # имена в журнал не пишем
            return fb("privacy_guard", f"в промпте найдено настоящих названий: {len(leaks)}", prompt=None)
        # основы слов названия компании ищутся в переменной части промпта (facts и карточка):
        # постоянные тексты промпта пишет Ч19, и совпадение с ними не утечка («Компания …»)
        dynamic = json.dumps(request["facts"], ensure_ascii=False) + "\n" + (request.get("profile_card") or "")
        hits = stem_hits(dynamic, forbidden)
        if hits:
            return fb("privacy_guard", f"в промпте найдено основ названия компании: {hits}", prompt=None)
        if not self.providers:
            return fb("no_provider", prompt=(system, user))

        fs = factsheet(request["facts"], request["facts"].get("currency", "KZT"))
        last_err = "нет ответа"
        for prov in self.providers:
            key = cache_key(prompts.PROMPT_VERSION, prov.name, prov.model, system, user)
            raw = self.cache.get(key)
            cached = raw is not None
            if raw is None:
                try:
                    raw = self._call(prov, system, user)
                except ProviderError as e:
                    last_err = f"{prov.name}: {e.kind}: {e}"
                    continue
                except Exception as e:  # noqa: BLE001 — ошибка в коде провайдера = сбой провайдера
                    last_err = f"{prov.name}: {type(e).__name__}"
                    continue
            text, problems = self._check(raw, fs, table, limit, request)
            meta = dict(provider=prov.name, model=prov.model, cached=cached, raw=raw, prompt=(system, user))
            if problems:
                return fb(problems[0].split(":")[0], *problems, **meta)
            if not cached:
                self.cache.put(key, raw)
            res = _result(text, False)
            if contracts_io.errors("llm_text_result", res):
                return fb("bad_result", **meta)
            return Outcome(res, "ok", **meta)
        return fb("provider_error", last_err, prompt=(system, user))

    # ------------------------------------------------------------------ внутреннее
    def _call(self, prov: Provider, system: str, user: str) -> str:
        attempts = 1 + max(0, self.cfg.retries)
        err: ProviderError | None = None
        for _ in range(attempts):
            try:
                return prov.complete(system, user, self.cfg.timeout)
            except ProviderError as e:
                err = e
                if not e.retryable:
                    break
        assert err is not None
        raise err

    @staticmethod
    def _check(raw: str, fs, table: PseudonymTable, limit: int, request: dict | None = None) -> tuple[str, list[str]]:
        text = clean(raw)
        if not text:
            return "", ["empty: пустой ответ"]
        if not _CYR.search(text):
            return "", ["not_russian: в ответе нет русского текста"]
        if _FOREIGN.search(text):
            return "", ["foreign_script: в ответе чужая письменность"]
        if any(_contains_word(text, n) for n in table.real_names()):
            return "", ["real_name: в ответе настоящее название (утечка или выдумка)"]
        if _LEGAL_FORM.search(text):
            return "", ["invented_name: в ответе название юрлица, которого нет в фактах"]
        if len(text) > limit:
            return "", [f"too_long: {len(text)} > {limit} знаков"]
        v = verify_text(text, fs, "llm")
        if not v.ok:
            return "", ["unverified_number: " + ", ".join(f"«{u.token}» ({u.context})" for u in v.unverified[:5])]
        sign = _sign_problem(text, request or {})
        if sign:
            return "", [sign]
        restored, unknown = table.restore(text)
        if unknown:
            return "", ["unknown_alias: " + ", ".join(unknown[:5])]
        if len(restored) > limit:
            return "", [f"too_long: после подстановки названий {len(restored)} > {limit} знаков"]
        return restored, []


def _sign_problem(text: str, request: dict) -> str | None:
    """Сверка чисел идёт по модулю (знак — словами). Для вывода отчёта проверяем направление
    в первом предложении: при change_abs < 0 нельзя «выросла» без «снизилась», и наоборот."""
    if request.get("task") != "report":
        return None
    ch = request.get("facts", {}).get("change_abs")
    if not isinstance(ch, (int, float)) or ch == 0:
        return None
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    up, down = bool(_UP.search(first)), bool(_DOWN.search(first))
    if ch < 0 and up and not down:
        return "wrong_direction: показатель снизился, а в тексте — рост"
    if ch > 0 and down and not up:
        return "wrong_direction: показатель вырос, а в тексте — снижение"
    return None


def _result(text: str, used_fallback: bool) -> dict:
    return {"text_ru": text, "used_fallback": used_fallback, "numbers_verified": True}


_default: LlmFacade | None = None


def default_facade() -> LlmFacade:
    global _default
    if _default is None:
        _default = LlmFacade()
    return _default


def generate(request: dict, fallback_text: str, **kw) -> dict:
    """Единая точка: generate(LlmTextRequest, шаблон) → LlmTextResult."""
    return default_facade().generate(request, fallback_text, **kw)
