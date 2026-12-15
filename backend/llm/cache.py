"""Кэш ответов модели по хешу запроса.

Ключ — sha256 от версии промпта, провайдера, модели и полного текста промпта (system + user).
В промпте только псевдонимы, поэтому в кэше нет настоящих названий. Хранится сырой ответ модели;
сверка чисел и раскрытие псевдонимов выполняются заново при каждом попадании.
Кладётся только ответ, который прошёл все проверки.
"""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from pathlib import Path


def cache_key(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


class MemoryCache:
    def __init__(self, max_items: int = 512):
        self.max_items = max_items
        self._d: OrderedDict[str, str] = OrderedDict()

    def get(self, key: str) -> str | None:
        v = self._d.get(key)
        if v is not None:
            self._d.move_to_end(key)
        return v

    def put(self, key: str, value: str) -> None:
        self._d[key] = value
        self._d.move_to_end(key)
        while len(self._d) > self.max_items:
            self._d.popitem(last=False)


class DiskCache:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get(self, key: str) -> str | None:
        p = self._path(key)
        try:
            return json.loads(p.read_text(encoding="utf-8"))["raw"]
        except (OSError, ValueError, KeyError):
            return None

    def put(self, key: str, value: str) -> None:
        tmp = self._path(key).with_suffix(".tmp")
        tmp.write_text(json.dumps({"raw": value}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._path(key))


class NoCache:
    def get(self, key: str) -> str | None:
        return None

    def put(self, key: str, value: str) -> None:
        pass


def make_cache(setting: str):
    s = (setting or "memory").strip()
    if s.lower() == "off":
        return NoCache()
    if s.lower() == "memory":
        return MemoryCache()
    return DiskCache(s)
