"""待办事项持久化（独立 Store，按配置条目隔离）。"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import LOGGER

STORAGE_KEY = "consumable_manager.todos"
STORAGE_VERSION = 1

_DATE_KEY = "__date__"
_DATETIME_KEY = "__datetime__"

_STORES: dict[str, Store] = {}
_LOCKS: dict[str, asyncio.Lock] = {}
_CACHE: dict[str, dict[str, dict[str, Any]]] = {}

def _cache_key(hass: HomeAssistant) -> str:
    """按 config 路径分键，避免多实例串味。"""
    return str(hass.config.path(STORAGE_KEY))


def _lock(hass: HomeAssistant) -> asyncio.Lock:
    """取得（或惰性创建）当前 hass 的写锁。"""
    key = _cache_key(hass)
    lock = _LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _LOCKS[key] = lock
    return lock


def _store(hass: HomeAssistant) -> Store:
    """取得（或惰性创建）当前 hass 的 Store 实例。"""
    key = _cache_key(hass)
    st = _STORES.get(key)
    if st is None:
        st = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        _STORES[key] = st
    return st


def _encode(value: Any) -> Any:
    """日期时间转可序列化标记。"""
    if isinstance(value, datetime):
        return {_DATETIME_KEY: value.isoformat()}
    if isinstance(value, date):
        return {_DATE_KEY: value.isoformat()}
    return value


def _decode(value: Any) -> Any:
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


def _parse(raw: object) -> dict[str, dict[str, Any]]:
    """Store 包装格式或裸 dict 归一化；损坏项整条丢弃。"""
    payload = raw.get("data") if isinstance(raw, dict) and "data" in raw else raw
    if not isinstance(payload, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for entry_id, value in payload.items():
        if not isinstance(value, dict):
            continue
        entry = dict(value)
        todos = entry.get("todos")
        if isinstance(todos, dict):
            restored: dict[str, dict[str, Any]] = {}
            for uid, item in todos.items():
                if isinstance(item, dict):
                    restored[str(uid)] = {
                        key: _decode(field) for key, field in item.items()
                    }
            entry["todos"] = restored
        result[str(entry_id)] = entry
    return result


async def async_load_entry(
    hass: HomeAssistant, entry_id: str
) -> dict[str, Any]:
    """读取条目待办；存储损坏时警告并降级为空。"""
    key = _cache_key(hass)
    cached = _CACHE.get(key)
    if cached is None:
        try:
            cached = _parse(await _store(hass).async_load())
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("读取待办存储失败，按空数据降级：%s", err)
            cached = {}
        _CACHE[key] = cached
    entry = cached.get(entry_id)
    return dict(entry) if isinstance(entry, dict) else {}


async def async_save_entry(
    hass: HomeAssistant,
    entry_id: str,
    todos: dict[str, dict[str, Any]],
    declared: list[str] | None,
) -> bool:
    """锁内读-改-写回条目待办；失败返回 False 供调用方重试。"""
    async with _lock(hass):
        key = _cache_key(hass)
        data = dict(_CACHE.get(key) or {})
        current = dict(data.get(entry_id) or {})
        current["todos"] = {
            uid: {field: _encode(value) for field, value in item.items()}
            for uid, item in todos.items()
        }
        current["declared"] = list(declared) if declared is not None else None
        data[entry_id] = current
        try:
            await _store(hass).async_save(data)
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("保存待办存储失败：%s", err)
            return False
        _CACHE[key] = data
        return True
