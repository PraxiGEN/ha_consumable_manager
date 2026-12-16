"""Store 类持久化通用基建：per-hass 实例、锁、缓存与日期时间序列化。"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

_DATE_KEY = "__date__"
_DATETIME_KEY = "__datetime__"


class JsonStoreBox:
    """单 storage key 的通用封装；按 hass config 路径分键隔离多实例。"""

    def __init__(self, storage_key: str, version: int) -> None:
        self.storage_key = storage_key
        self.version = version
        self._stores: dict[str, Store] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._caches: dict[str, Any] = {}
        self._primed: set[str] = set()

    def cache_key(self, hass: HomeAssistant) -> str:
        """缓存分键：config 路径（含 Store key），多 hass 实例互不串味。"""
        return str(hass.config.path(self.storage_key))

    def lock(self, hass: HomeAssistant) -> asyncio.Lock:
        """取得（或惰性创建）当前 hass 的写锁。"""
        key = self.cache_key(hass)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def store(self, hass: HomeAssistant) -> Store:
        """取得（或惰性创建）当前 hass 的 Store 实例。"""
        key = self.cache_key(hass)
        st = self._stores.get(key)
        if st is None:
            st = Store(hass, self.version, self.storage_key)
            self._stores[key] = st
        return st

    def cache_get(self, hass: HomeAssistant) -> Any | None:
        """当前 hass 的缓存（未加载返回 None）。"""
        return self._caches.get(self.cache_key(hass))

    def cache_set(self, hass: HomeAssistant, data: Any) -> None:
        """写入当前 hass 的缓存。"""
        self._caches[self.cache_key(hass)] = data

    def mark_primed(self, hass: HomeAssistant) -> None:
        """标记当前 hass 已完成异步预热。"""
        self._primed.add(self.cache_key(hass))

    def is_primed(self, hass: HomeAssistant) -> bool:
        """当前 hass 是否已完成异步预热。"""
        return self.cache_key(hass) in self._primed

    def reset_cache(self, hass: HomeAssistant) -> None:
        """清空当前 hass 的缓存、预热标记与 Store 实例（重载 / 测试用）。"""
        key = self.cache_key(hass)
        self._caches.pop(key, None)
        self._primed.discard(key)
        self._stores.pop(key, None)


def encode_dates(value: Any) -> Any:
    """日期时间转可序列化标记。"""
    if isinstance(value, datetime):
        return {_DATETIME_KEY: value.isoformat()}
    if isinstance(value, date):
        return {_DATE_KEY: value.isoformat()}
    return value


def decode_dates(value: Any) -> Any:
    """标记还原为日期时间；非法值返回 None。"""
    if isinstance(value, dict):
        for key, factory in (
            (_DATETIME_KEY, datetime.fromisoformat),
            (_DATE_KEY, date.fromisoformat),
        ):
            if key in value:
                try:
                    return factory(str(value[key]))
                except (ValueError, TypeError):
                    return None
    return value


def unwrap_payload(raw: object) -> object:
    """Store 包装格式（``{"version":..,"data":..}``）或裸 dict 归一化。"""
    if isinstance(raw, dict) and "data" in raw:
        return raw["data"]
    return raw
