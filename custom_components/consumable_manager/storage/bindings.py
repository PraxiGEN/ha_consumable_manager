"""实体↔耗材 绑定映射（独立 Store，`.storage/consumable_manager.bindings`）。"""
from __future__ import annotations

import json
from pathlib import Path

from homeassistant.core import HomeAssistant

from ..const import LOGGER
from .base import JsonStoreBox, unwrap_payload

STORAGE_KEY = "consumable_manager.bindings"
STORAGE_VERSION = 1

_BOX = JsonStoreBox(STORAGE_KEY, STORAGE_VERSION)

def _parse_raw(raw: object) -> dict[str, str]:
    """把 Store 包装格式或裸 dict 归一化为绑定映射。"""
    payload = unwrap_payload(raw)
    if isinstance(payload, dict):
        return {str(k): str(v) for k, v in payload.items() if v}
    return {}


def _read_raw_sync(hass: HomeAssistant) -> dict[str, str]:
    """同步读取 ``.storage`` 下的绑定文件（兼容 Store 的包装格式）。"""
    path = Path(_BOX.store(hass).path)
    if not path.is_file():
        return {}
    try:
        return _parse_raw(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as err:
        LOGGER.warning("读取绑定文件失败，视为空：%s", err)
        return {}


def _cache_get(hass: HomeAssistant) -> dict[str, str]:
    """取得（或惰性加载）当前 hass 的绑定缓存。"""
    cached = _BOX.cache_get(hass)
    if cached is None:
        cached = _read_raw_sync(hass)
        _BOX.cache_set(hass, cached)
    return cached


def get_binding(hass: HomeAssistant, entity_id: str) -> str | None:
    """同步读取某实体的绑定耗材 id（带按 config 路径的进程内缓存）。"""
    return _cache_get(hass).get(entity_id)


def get_all_bindings(hass: HomeAssistant) -> dict[str, str]:
    """同步读取全部绑定（带缓存）。"""
    return _cache_get(hass)


async def async_load_bindings(hass: HomeAssistant) -> dict[str, str]:
    """异步经 Store 重载并刷新缓存，返回当前全部绑定。"""
    raw = await _BOX.store(hass).async_load()
    data = _parse_raw(raw)
    _BOX.cache_set(hass, data)
    _BOX.mark_primed(hass)
    return data


async def async_prime(hass: HomeAssistant) -> None:
    """异步预热绑定缓存（每个 hass 仅一次）。"""
    if _BOX.is_primed(hass):
        return
    await async_load_bindings(hass)


def is_primed(hass: HomeAssistant) -> bool:
    """当前 hass 的绑定缓存是否已完成异步预热。"""
    return _BOX.is_primed(hass)


async def _async_current(hass: HomeAssistant) -> dict[str, str]:
    """取当前全部绑定（已预热走内存，否则异步加载；全程不阻塞事件循环）。"""
    cached = _BOX.cache_get(hass)
    if _BOX.is_primed(hass) and cached is not None:
        return cached
    return await async_load_bindings(hass)


async def async_set_binding(
    hass: HomeAssistant, entity_id: str, consumable_id: str
) -> None:
    """建立/更新一条实体↔耗材绑定（经 Store 原子持久化，锁内读-改-写）。"""
    async with _BOX.lock(hass):
        data = dict(await _async_current(hass))
        data[entity_id] = consumable_id
        _BOX.cache_set(hass, data)
        await _BOX.store(hass).async_save(data)


async def async_remove_binding(hass: HomeAssistant, entity_id: str) -> bool:
    """删除一条绑定；返回是否真的删除了（锁内读-改-写）。"""
    async with _BOX.lock(hass):
        data = dict(await _async_current(hass))
        if entity_id in data:
            del data[entity_id]
            _BOX.cache_set(hass, data)
            await _BOX.store(hass).async_save(data)
            return True
        return False
