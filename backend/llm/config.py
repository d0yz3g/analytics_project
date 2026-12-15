"""Настройки фасада языковой модели из переменных окружения.

| Переменная | По умолчанию | Смысл |
|---|---|---|
| LLM_PROVIDER | auto | groq, gemini, ollama, none; auto — первый, у кого есть ключ (groq → gemini), иначе none |
| LLM_PROVIDER_FALLBACK | (пусто) | второй провайдер, если основной не ответил (ошибка сети, 429, 5xx) |
| GROQ_API_KEY / GROQ_MODEL | — / openai/gpt-oss-120b | ключ и модель Groq |
| GEMINI_API_KEY / GEMINI_MODEL | — / gemini-flash-latest | ключ и модель Gemini |
| OLLAMA_HOST / OLLAMA_MODEL | http://localhost:11434 / qwen2.5:7b-instruct | адрес и модель Ollama |
| LLM_TIMEOUT | 20 | таймаут одного запроса, секунды |
| LLM_RETRIES | 1 | повторов при сбое связи, 429 или 5xx (не при плохом тексте) |
| LLM_TEMPERATURE | 0.2 | температура |
| LLM_CACHE | memory | memory, off или путь к каталогу (кэш на диске) |
| LLM_DISABLED | 0 | 1 — всегда шаблон (аварийный выключатель) |

Названия моделей у провайдеров меняются: значения по умолчанию [проверить] перед запуском.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-flash-latest",
    "ollama": "qwen2.5:7b-instruct",
}
PROVIDERS = ("groq", "gemini", "ollama", "none")


@dataclass
class LlmConfig:
    provider: str = "none"
    fallback_provider: str | None = None
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    ollama_host: str = "http://localhost:11434"
    models: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    timeout: float = 20.0
    retries: int = 1
    temperature: float = 0.2
    cache: str = "memory"
    disabled: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "LlmConfig":
        e = os.environ if env is None else env
        groq_key = e.get("GROQ_API_KEY") or None
        gemini_key = e.get("GEMINI_API_KEY") or None
        prov = (e.get("LLM_PROVIDER") or "auto").strip().lower()
        if prov == "auto":
            prov = "groq" if groq_key else "gemini" if gemini_key else "none"
        if prov not in PROVIDERS:
            prov = "none"
        fb = (e.get("LLM_PROVIDER_FALLBACK") or "").strip().lower() or None
        if fb not in PROVIDERS or fb == prov or fb == "none":
            fb = None
        models = dict(DEFAULT_MODELS)
        for p in ("groq", "gemini", "ollama"):
            v = e.get(f"{p.upper()}_MODEL")
            if v:
                models[p] = v.strip()
        return cls(
            provider=prov,
            fallback_provider=fb,
            groq_api_key=groq_key,
            gemini_api_key=gemini_key,
            ollama_host=(e.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/"),
            models=models,
            timeout=_float(e.get("LLM_TIMEOUT"), 20.0),
            retries=max(0, int(_float(e.get("LLM_RETRIES"), 1))),
            temperature=_float(e.get("LLM_TEMPERATURE"), 0.2),
            cache=(e.get("LLM_CACHE") or "memory").strip(),
            disabled=(e.get("LLM_DISABLED") or "0").strip() in ("1", "true", "yes"),
        )


def _float(v: str | None, default: float) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default
