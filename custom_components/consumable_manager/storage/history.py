"""更换历史持久化（独立 Store，`.storage/consumable_manager.history`，按条目隔离、环形上限）。"""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import LOGGER, REPLACE_HISTORY_MAX
from .base import JsonStoreBox, decode_dates, encode_dates, unwrap_payload

STORAGE_KEY = "consumable_manager.history"
STORAGE_VERSION = 1

_BOX = JsonStoreBox(STORAGE_KEY, STORAGE_VERSION)

def _parse(raw: object) -> dict[str, list[dict[str, Any]]]:
    """Store 包装格式或裸 dict 归一化；损坏条目整条丢弃。"""
    payload = unwrap_payload(raw)
    if not isinstance(payload, dict):
        return {}
    result: dict[str, list[dict[str, Any]]] = {}
    for entry_id, value in payload.items():
        if not isinstance(value, dict):
            continue
        records = value.get("records")
        if not isinstance(records, list):
            continue
        result[str(entry_id)] = [
            {
                key: decode_dates(field)
                for key, field in record.items()
            }
            for record in records
            if isinstance(record, dict)
        ]
    return result


async def async_load_entry(
    hass: HomeAssistant, entry_id: str
) -> list[dict[str, Any]]:
    """读取条目更换历史；存储损坏时警告并降级为空。"""
    cached = _BOX.cache_get(hass)
    if cached is None:
        try:
            cached = _parse(await _BOX.store(hass).async_load())
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("读取更换历史失败，按空数据降级：%s", err)
            cached = {}
        _BOX.cache_set(hass, cached)
    records = cached.get(entry_id)
    return list(records) if isinstance(records, list) else []


def _encode_payload(
    data: dict[str, list[dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """整包编码为可 JSON 序列化形态（缓存保持解码态）。"""
    payload: dict[str, dict[str, Any]] = {}
    for entry_id, records in data.items():
        if not isinstance(records, list):
            continue
        payload[entry_id] = {
            "records": [
                {field: encode_dates(value) for field, value in record.items()}
                for record in records
                if isinstance(record, dict)
            ]
        }
    return payload


async def async_save_entry(
    hass: HomeAssistant,
    entry_id: str,
    records: list[dict[str, Any]],
) -> bool:
    """锁内写回条目更换历史（环形截断）；失败返回 False 供调用方重试。"""
    async with _BOX.lock(hass):
        data = dict(_BOX.cache_get(hass) or {})
        data[entry_id] = [
            dict(record) for record in records[-REPLACE_HISTORY_MAX:]
        ]
        try:
            await _BOX.store(hass).async_save(_encode_payload(data))
        except (OSError, ValueError, TypeError, HomeAssistantError) as err:
            LOGGER.warning("保存更换历史失败：%s", err)
            return False
        _BOX.cache_set(hass, data)
        return True
