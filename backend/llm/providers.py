"""Провайдеры языковой модели: Groq, Gemini, Ollama. Только stdlib (urllib).

У каждого один метод complete(system, user, timeout) → str. Ошибки связи, таймаут,
429 и 5xx — ProviderError(retryable=True); прочие ответы 4xx — retryable=False.
Транспорт подменяется в тестах (параметр transport), сеть в тестах не нужна.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Protocol

from .config import LlmConfig

# transport(url, headers, body_bytes, timeout) -> (status, response_bytes)
Transport = Callable[[str, dict, bytes, float], tuple[int, bytes]]

MAX_OUTPUT_TOKENS = 1024


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool, kind: str = "error"):
        super().__init__(message)
        self.retryable = retryable
        self.kind = kind          # timeout | network | rate_limit | server | client | bad_response


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, user: str, timeout: float) -> str: ...


def urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""
    except (socket.timeout, TimeoutError) as e:
        raise ProviderError(f"таймаут: {e}", retryable=True, kind="timeout") from e
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
            raise ProviderError(f"таймаут: {e}", retryable=True, kind="timeout") from e
        raise ProviderError(f"сеть: {e}", retryable=True, kind="network") from e
    except OSError as e:
        raise ProviderError(f"сеть: {e}", retryable=True, kind="network") from e


def _check_status(status: int, data: bytes, who: str) -> None:
    if status == 200:
        return
    snippet = data[:300].decode("utf-8", "replace")
    if status == 429:
        raise ProviderError(f"{who}: 429 лимит запросов", retryable=True, kind="rate_limit")
    if status >= 500:
        raise ProviderError(f"{who}: {status} {snippet}", retryable=True, kind="server")
    raise ProviderError(f"{who}: {status} {snippet}", retryable=False, kind="client")


def _json(data: bytes, who: str) -> dict:
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProviderError(f"{who}: ответ не JSON", retryable=False, kind="bad_response") from e


@dataclass
class GroqProvider:
    api_key: str
    model: str
    temperature: float = 0.2
    transport: Transport = urllib_transport
    name: str = "groq"
    url: str = "https://api.groq.com/openai/v1/chat/completions"

    def complete(self, system: str, user: str, timeout: float) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.temperature,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
        }
        if self.model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"     # рассуждения модели не нужны: она только формулирует
        status, data = self.transport(
            self.url, {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout)
        _check_status(status, data, "groq")
        try:
            return _json(data, "groq")["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError("groq: неожиданный формат ответа", retryable=False, kind="bad_response") from e


@dataclass
class GeminiProvider:
    api_key: str
    model: str
    temperature: float = 0.2
    transport: Transport = urllib_transport
    name: str = "gemini"
    base: str = "https://generativelanguage.googleapis.com/v1beta/models"

    def complete(self, system: str, user: str, timeout: float) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": MAX_OUTPUT_TOKENS},
        }
        status, data = self.transport(
            f"{self.base}/{self.model}:generateContent",
            {"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout)
        _check_status(status, data, "gemini")
        try:
            parts = _json(data, "gemini")["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError("gemini: неожиданный формат ответа (возможно, ответ заблокирован)",
                                retryable=False, kind="bad_response") from e


@dataclass
class OllamaProvider:
    host: str
    model: str
    temperature: float = 0.2
    transport: Transport = urllib_transport
    name: str = "ollama"

    def complete(self, system: str, user: str, timeout: float) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": self.temperature, "num_predict": MAX_OUTPUT_TOKENS},
        }
        status, data = self.transport(f"{self.host}/api/chat", {"Content-Type": "application/json"},
                                      json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout)
        _check_status(status, data, "ollama")
        try:
            return _json(data, "ollama")["message"]["content"] or ""
        except (KeyError, TypeError) as e:
            raise ProviderError("ollama: неожиданный формат ответа", retryable=False, kind="bad_response") from e


def make_provider(name: str | None, cfg: LlmConfig, transport: Transport = urllib_transport) -> Provider | None:
    """Провайдер по имени; None — если имя none или нет ключа."""
    if name == "groq" and cfg.groq_api_key:
        return GroqProvider(cfg.groq_api_key, cfg.models["groq"], cfg.temperature, transport)
    if name == "gemini" and cfg.gemini_api_key:
        return GeminiProvider(cfg.gemini_api_key, cfg.models["gemini"], cfg.temperature, transport)
    if name == "ollama":
        return OllamaProvider(cfg.ollama_host, cfg.models["ollama"], cfg.temperature, transport)
    return None
