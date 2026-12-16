"""待办事项持久化（独立 Store，`.storage/consumable_manager.todos`）。"""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import LOGGER
from .base import JsonStoreBox, decode_dates, encode_dates, unwrap_payload

STORAGE_KEY = "consumable_manager.todos"
STORAGE_VERSION = 1

_BOX = JsonStoreBox(STORAGE_KEY, STORAGE_VERSION)

def _parse(raw: object) -> dict[str, dict[str, Any]]:
    """Store 包装格式或裸 dict 归一化；损坏项整条丢弃。"""
    payload = unwrap_payload(raw)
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
                        key: decode_dates(field) for key, field in item.items()
                    }
            entry["todos"] = restored
        result[str(entry_id)] = entry
    return result


async def async_load_entry(
    hass: HomeAssistant, entry_id: str
) -> dict[str, Any]:
    """读取条目待办；存储损坏时警告并降级为空。"""
    cached = _BOX.cache_get(hass)
    if cached is None:
        try:
            cached = _parse(await _BOX.store(hass).async_load())
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("读取待办存储失败，按空数据降级：%s", err)
            cached = {}
        _BOX.cache_set(hass, cached)
    entry = cached.get(entry_id)
    return dict(entry) if isinstance(entry, dict) else {}


def _encode_payload(
    data: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """整包编码为可 JSON 序列化形态（缓存保持解码态）。"""
    payload: dict[str, dict[str, Any]] = {}
    for entry_id, entry in data.items():
        if not isinstance(entry, dict):
            continue
        todos = entry.get("todos")
        payload[entry_id] = {
            "todos": {
                uid: {
                    field: encode_dates(value) for field, value in item.items()
                }
                for uid, item in todos.items()
            }
            if isinstance(todos, dict) else None,
            "declared": entry.get("declared"),
        }
    return payload


async def async_save_entry(
    hass: HomeAssistant,
    entry_id: str,
    todos: dict[str, dict[str, Any]],
    declared: list[str] | None,
) -> bool:
    """锁内读-改-写回条目待办；失败返回 False 供调用方重试。"""
    async with _BOX.lock(hass):
        data = dict(_BOX.cache_get(hass) or {})
        current = dict(data.get(entry_id) or {})
        current["todos"] = {uid: dict(item) for uid, item in todos.items()}
        current["declared"] = list(declared) if declared is not None else None
        data[entry_id] = current
        try:
            await _BOX.store(hass).async_save(_encode_payload(data))
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("保存待办存储失败：%s", err)
            return False
        _BOX.cache_set(hass, data)
        return True
