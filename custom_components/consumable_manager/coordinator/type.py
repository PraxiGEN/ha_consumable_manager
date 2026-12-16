"""耗材类型条目的协调器（ConsumableTypeCoordinator）。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any, Callable, Literal

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.dt import as_local

from ..const import (
    CONF_ADDED_AT,
    CONF_BINDING_GROUPS,
    CONF_ENTITY_REGEX,
    CONF_GROUP_ID,
    CONF_GROUP_KIND,
    CONF_GROUP_NAME,
    CONF_LAST_REPLACED,
    CONF_LIFESPAN,
    CONF_LIFESPAN_UNIT,
    CONF_SOURCE_ENTITIES,
    CONF_THRESHOLD,
    CONF_THRESHOLD_OPERATOR,
    CONF_THRESHOLD_TYPE,
    CONF_THRESHOLD_UNIT,
    DEFAULT_THRESHOLD,
    DEFAULT_THRESHOLD_TYPE,
    DEFAULT_THRESHOLD_UNIT,
    GROUP_KIND_CUSTOM,
    NOTIFY_STYLE_VALUE,
    NOTIFY_TEXT_CONSUMABLES,
    NOTIFY_TEXT_DESC_AREA,
    NOTIFY_TEXT_DESC_DEVICE,
    NOTIFY_TEXT_DESC_ENTITY,
    NOTIFY_TEXT_DESC_SPECS,
    NOTIFY_TEXT_LAST_REPLACED,
    NOTIFY_TEXT_REPLACE_NEEDED,
    NOTIFY_TEXT_UNKNOWN,
    OPERATOR_LESS_THAN,
    REPLACE_CONFIRM_RATIO,
    REPLACE_CONFIRM_WINDOW,
    REPLACE_HISTORY_MAX,
    REPLACE_SOURCE_AUTO,
    REPLACE_SOURCE_MANUAL,
    REPLACE_STABLE_WINDOW,
    STATE_OK,
    STATE_REPLACE_NEEDED,
    THRESHOLD_DEFAULT_OPERATOR,
    THRESHOLD_TYPE_LIFETIME_PERCENT,
    THRESHOLD_TYPE_REMAINING_TIME,
    THRESHOLD_TYPE_USED_TIME,
    TIME_UNIT_TO_HOURS,
    TIME_UOM_TO_HOURS,
    TODO_KIND_REPLACE,
    TODO_STATUS_COMPLETED,
    TODO_STATUS_NEEDS_ACTION,
    UNIT_DAYS,
    custom_consumable_entity_id,
    resolve_unit,
)

from ..storage import bindings, history
from ..library import Library, TypeMeta
from .base import (
    BaseCoordinator, TriggeredSet, _to_float, evaluate_threshold,
)
from .stability import (
    CLASS_FULL_BAND,
    CLASS_MISSING,
    CLASS_TRIGGERED,
    CLASS_UNAVAILABLE,
    CLASS_UNKNOWN,
    CLASS_VALID,
    StabilityTracker,
)
from .stock import find_stock_coordinator

class ConsumableTypeCoordinator(BaseCoordinator):
    """耗材类型条目协调器：绑定实体 + 阈值提醒。"""
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        labels: dict[str, str] | None = None,
        type_meta: TypeMeta | None = None,
        library: Library | None = None,
    ) -> None:
        super().__init__(hass, entry, labels)
        # 该条目类型的库元数据（自定义类型不在库中时为 None）
        self._type_meta = type_meta
        # 合并库实例（内置 + 用户），用于待办描述展示耗材信息
        self._library = library
        # 刷新期自动重新加载合并库（仅由 build_coordinator 启用，见该函数）
        self._auto_reload_library = False
        self._stability = StabilityTracker()
        self._confirm_window = REPLACE_CONFIRM_WINDOW
        self._stable_window = REPLACE_STABLE_WINDOW
        self._replace_history: list[dict[str, Any]] = []
        self._history_dirty = False

    def update_library(self, library: Library) -> None:
        """更新合并库引用（写库服务后调用，待办/通知立即用最新库匹配耗材）。"""
        self._library = library

    @property
    def cons_type(self) -> str:
        """耗材类型（电池 / 滤芯 / …）。"""
        return self.entry_type

    @property
    def type_icon(self) -> str:
        """该耗材类型的图标（来自库类型元数据）；自定义 / 缺失时回退通用图标。"""
        if self._type_meta is not None and self._type_meta.icon:
            return self._type_meta.icon
        if self._library is not None:
            icon = self._library.type_icon(self.cons_type)
            if icon:
                return icon
        return "mdi:package-variant"

    @property
    def entity_signature(self) -> tuple[str, ...]:
        """按分组生成实体键"""
        groups = self.groups
        if not groups:
            return ()
        return tuple(
            f"replace_status:{g.get(CONF_GROUP_ID, i)}"
            for i, g in enumerate(groups)
        ) + tuple(
            (
                f"group_entity_data:{g.get(CONF_GROUP_ID, i)}"
                if not self._group_is_custom(g)
                else f"custom_consumable_data:{g.get(CONF_GROUP_ID, i)}"
            )
            for i, g in enumerate(groups)
        )

    @property
    def groups(self) -> list[dict[str, Any]]:
        """本条目绑定分组列表（每个分组 = 一组源实体 + 可选阈值覆盖）。"""
        stored = self._entry.options.get(CONF_BINDING_GROUPS)
        if stored:
            return [dict(g) for g in stored]
        flat = list(self._entry.options.get(CONF_SOURCE_ENTITIES, []))
        if flat:
            return [
                {
                    CONF_GROUP_ID: "default",
                    CONF_GROUP_NAME: self.title or "default",
                    CONF_SOURCE_ENTITIES: flat,
                }
            ]
        return []

    @property
    def source_snapshots(self) -> list[dict[str, Any]]:
        """全部分组的源实体快照并集（待办/订阅/通知/摘要统一读这份；含正则动态成员）。"""
        result: list[dict[str, Any]] = []
        for group in self.groups:
            manual = {
                s["entity_id"]: s
                for s in group.get(CONF_SOURCE_ENTITIES, [])
                if s.get("entity_id")
            }
            for eid in self._group_live_entities(group):
                if eid in manual:
                    result.append(manual[eid])
                else:
                    result.append(self._entity_snapshot(eid))
        return result

    def _entity_snapshot(self, entity_id: str) -> dict[str, Any]:
        """现场构建单个实体的最小快照（正则动态命中实体用；不依赖 config_flow）。 """
        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)
        reg_entry = None
        reg_get = getattr(ent_reg, "async_get", None)
        if callable(reg_get):
            reg_entry = reg_get(entity_id)
        device = None
        if reg_entry and getattr(reg_entry, "device_id", None):
            dev_get = getattr(dev_reg, "async_get", None)
            if callable(dev_get):
                device = dev_get(reg_entry.device_id)
        return {
            "entity_id": entity_id,
            "device_name": getattr(device, "name", None),
        }

    def _regex_match_entities(self, pattern: str) -> list[str]:
        """按正则规则运行时匹配当前实体注册表中的实体 ID。"""
        pattern = (pattern or "").strip()
        if not pattern:
            return []
        try:
            compiled = re.compile(pattern)
        except re.error:
            return []
        ent_reg = er.async_get(self.hass)
        entities = getattr(ent_reg, "entities", None) or {}
        return [
            entity_id
            for entity_id, entry in entities.items()
            if (
                not getattr(entry, "disabled_by", None)
                and entity_id.startswith("sensor.")
                and compiled.search(entity_id)
            )
        ]

    def _group_live_entities(self, group: dict[str, Any]) -> list[str]:
        """分组的 live 成员 = 手动固定快照 ∪ 正则规则运行时匹配（去重保序）。"""
        if self._group_is_custom(group):
            return [self._custom_entity_id(group)]
        manual = [
            s["entity_id"]
            for s in group.get(CONF_SOURCE_ENTITIES, [])
            if s.get("entity_id")
        ]
        regex = self._regex_match_entities(group.get(CONF_ENTITY_REGEX, ""))
        return sorted(set(manual) | set(regex))

    def _group_manual_entities(self, group: dict[str, Any]) -> list[str]:
        """分组内手动固定实体（不含正则动态匹配）。"""
        return [
            s["entity_id"]
            for s in group.get(CONF_SOURCE_ENTITIES, [])
            if s.get("entity_id")
        ]

    def _group_entities(self, group: dict[str, Any]) -> list[str]:
        """分组内实体（live：手动固定 ∪ 正则动态匹配；群组递归展开为叶子）。"""
        return self._group_live_entities(group)

    def _group_resolved(self, group: dict[str, Any]) -> list[str]:
        """分组内实体（群组递归展开为叶子）。"""
        return self._expand_groups(self._group_entities(group))

    @property
    def source_entities(self) -> list[str]:
        return [
            snapshot["entity_id"]
            for snapshot in self.source_snapshots
            if snapshot.get("entity_id")
        ]

    def _declared_member_ids(self) -> list[str] | None:
        """配置声明成员：固定实体、自定义合成实体、正则规则（不含运行时命中）。"""
        declared: list[str] = []
        for group in self.groups:
            if self._group_is_custom(group):
                declared.append(self._custom_entity_id(group))
            else:
                declared.extend(self._group_manual_entities(group))
            pattern = str(group.get(CONF_ENTITY_REGEX, "") or "").strip()
            if pattern:
                declared.append(f"regex:{pattern}")
        return declared

    def _group_invalid_entities(
        self, group: dict[str, Any]
    ) -> tuple[list[str], list[str]]:
        """分组内未知 / 不可用成员（按 resolved 叶子实体判定）。"""
        unknown: list[str] = []
        unavailable: list[str] = []
        for entity_id in self._group_resolved(group):
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (None, "unknown"):
                unknown.append(entity_id)
            elif state.state == "unavailable":
                unavailable.append(entity_id)
        return unknown, unavailable

    def group_has_valid_readings(self, group: dict[str, Any]) -> bool:
        """分组是否有有效读数（全无 / 全失效返回 False）。"""
        if self._group_is_custom(group):
            return self.custom_remaining_in_unit(group) is not None
        return any(
            value is not None
            for value in self._read_values(self._group_resolved(group))
        )

    def _expand_groups(self,
        entity_ids: list[str],
        seen: set[str] | None = None,
    ) -> list[str]:
        """递归展开群组成员（防循环去重保序；每次重解析 = 动态跟随）。"""
        seen = seen or set()
        result: list[str] = []
        for entity_id in entity_ids:
            if entity_id in seen:
                continue
            seen.add(entity_id)
            state = self.hass.states.get(entity_id)
            members: list[str] | None = None
            if state is not None:
                attr = state.attributes.get("entity_id")
                is_group = entity_id.startswith("group.") or (
                    isinstance(attr, (list, tuple))
                    and bool(attr)
                    and all(
                        isinstance(m, str) and "." in m for m in attr
                    )
                )
                if is_group and isinstance(attr, (list, tuple)):
                    members = list(attr)
            if members:
                result.extend(self._expand_groups(members, seen))
            else:
                result.append(entity_id)
        return result

    def resolved_source_entities(self) -> list[str]:
        """解析后的实际实体 ID 列表（群组已层层展开为叶子实体）。"""
        if self._resolved_entities is None:
            self._resolved_entities = self._expand_groups(self.source_entities)
        return list(self._resolved_entities)

    def _read_values(
        self, entity_ids: list[str], threshold_type: str | None = None
    ) -> list[float | None]:
        """读取指定实体的实时值（缺失 / 不可用返回 None）。"""
        convert = (threshold_type or self.threshold_type) in (
            THRESHOLD_TYPE_REMAINING_TIME, THRESHOLD_TYPE_USED_TIME
        )
        values: list[float | None] = []
        for entity_id in entity_ids:
            state = self.hass.states.get(entity_id)
            if state is None or state.state in ("unknown", "unavailable", None):
                values.append(None)
                continue
            raw = _to_float(state.state)
            if raw is None:
                values.append(None)
                continue
            if convert:
                uom = state.attributes.get("unit_of_measurement")
                factor = TIME_UOM_TO_HOURS.get(str(uom)) if uom else None
                if factor is not None:
                    raw = raw * factor
            values.append(raw)
        return values

    def bound_values(self) -> list[float | None]:
        """全部分组展开后实体的实时值并集（待办/通知显示用）。"""
        return self._read_values(self.resolved_source_entities())

    def triggered_entities(self) -> list[str]:
        """当前越过阈值的实际实体。对外统一读单一事实源；未刷新 fallback。"""
        if (
            self._current_triggered is not None
            and self._current_triggered.kind == "replace"
        ):
            return list(self._current_triggered.members)
        return self._eval_triggered_entities()

    def triggered_values(self) -> list[float | None]:
        """越过阈值的实体对应值（与 triggered_entities 同序）。"""
        resolved_ids = list(self.resolved_source_entities())
        all_values = self.bound_values()
        id_to_value = dict(zip(resolved_ids, all_values))
        triggered = self.triggered_entities()
        return [id_to_value.get(eid) for eid in triggered]

    # ---- 阈值（兜底链：options → 类型元数据 → 通用兜底值）----
    @property
    def threshold_type(self) -> str:
        value = self._entry.options.get(CONF_THRESHOLD_TYPE)
        if value:
            return value
        if self._type_meta is not None:
            return self._type_meta.default_threshold_type
        return DEFAULT_THRESHOLD_TYPE

    @property
    def threshold(self) -> float | None:
        value = self._entry.options.get(CONF_THRESHOLD)
        if value is not None:
            return _to_float(value)
        if self._type_meta is not None:
            return self._type_meta.default_threshold
        return DEFAULT_THRESHOLD

    @property
    def threshold_unit(self) -> str:
        value = self._entry.options.get(CONF_THRESHOLD_UNIT)
        if value:
            return value
        if self._type_meta is not None:
            return self._type_meta.default_threshold_unit
        return DEFAULT_THRESHOLD_UNIT

    @property
    def threshold_operator(self) -> str:
        return self._entry.options.get(
            CONF_THRESHOLD_OPERATOR,
            THRESHOLD_DEFAULT_OPERATOR.get(
                self.threshold_type, OPERATOR_LESS_THAN
            ),
        )

    @property
    def _trigger_kind(self) -> Literal["replace", "low_stock"]:
        return "replace"

    def _group_threshold(
        self, group: dict[str, Any]
    ) -> tuple[str, float | None, str, str]:
        """分组阈值：分组覆盖优先，否则回退条目级（再回退类型/通用在属性里）。"""
        override = group.get(CONF_THRESHOLD)
        if override is not None:
            return (
                group.get(CONF_THRESHOLD_TYPE) or self.threshold_type,
                _to_float(override),
                group.get(CONF_THRESHOLD_UNIT) or self.threshold_unit,
                group.get(CONF_THRESHOLD_OPERATOR) or self.threshold_operator,
            )
        return (
            self.threshold_type,
            self.threshold,
            self.threshold_unit,
            self.threshold_operator,
        )

    def _compute_triggered(self) -> TriggeredSet:
        """更换触发集合评估：评估阶段唯一入口。"""
        self._resolved_entities = self._expand_groups(self.source_entities)
        return TriggeredSet(
            kind="replace",
            members=tuple(self._eval_triggered_entities()),
        )

    def _eval_triggered_entities(self) -> list[str]:
        """触发实体评估（评估阶段唯一调用；下游只读 _current_triggered）。"""
        triggered: list[str] = []
        for group in self.groups:
            g_resolved = self._group_resolved(group)
            ttype, tval, tunit, top = self._group_threshold(group)
            if self._group_is_custom(group):
                value = self.custom_remaining_in_unit(group)
                if value is not None and ttype in (
                    THRESHOLD_TYPE_REMAINING_TIME, THRESHOLD_TYPE_USED_TIME
                ):
                    value = value * TIME_UNIT_TO_HOURS.get(
                        group.get(CONF_LIFESPAN_UNIT, UNIT_DAYS), 24.0
                    )
                if evaluate_threshold(ttype, tval, top, [value], tunit):
                    triggered.extend(g_resolved)
                continue
            for entity_id, value in zip(
                g_resolved, self._read_values(g_resolved, ttype)
            ):
                if evaluate_threshold(ttype, tval, top, [value], tunit):
                    triggered.append(entity_id)
        return triggered

    @property
    def replace_status(self) -> str:
        """更换状态：直接从 TriggeredSet 取整体状态。"""
        if self._current_triggered is None:
            return (
                STATE_REPLACE_NEEDED
                if self._eval_triggered_entities()
                else STATE_OK
            )
        if self._current_triggered.kind == "replace":
            return self._current_triggered.overall_state()
        return (
            STATE_REPLACE_NEEDED
            if self._eval_triggered_entities()
            else STATE_OK
        )

    @property
    def last_replaced(self) -> str | None:
        return self._entry.options.get(CONF_LAST_REPLACED)

    # ---- 自定义耗材实体分组（无绑定实体，按 added_at + lifespan 倒计时）----
    def _group_is_custom(self, group: dict[str, Any]) -> bool:
        """该分组是否为自定义耗材实体（自建数据，不绑定实体）。"""
        return group.get(CONF_GROUP_KIND) == GROUP_KIND_CUSTOM

    def group_by_id(self, group_id: str) -> dict[str, Any] | None:
        """按 id 取当前生效的分组配置（实时读 options）。"""
        for group in self.groups:
            if group.get(CONF_GROUP_ID, "default") == group_id:
                return group
        return None

    def _custom_entity_id(self, group: dict[str, Any]) -> str:
        """自定义分组合成数据实体（倒计时传感器）的 entity_id。"""
        return custom_consumable_entity_id(
            self.entry_id, group.get(CONF_GROUP_ID, ""))

    def _custom_added_at(self, group: dict[str, Any]) -> datetime | None:
        """解析添加/更换时间（ISO 日期或日期时间），无/非法返回 None。"""
        raw = group.get(CONF_ADDED_AT)
        if not raw:
            return None
        try:
            added = datetime.fromisoformat(str(raw))
        except ValueError:
            return None
        if isinstance(added, date) and not isinstance(added, datetime):
            added = datetime(added.year, added.month, added.day)
        if added.tzinfo is None:
            added = as_local(added)
        return added

    def custom_elapsed_hours(self, group: dict[str, Any]) -> float | None:
        """已使用时长（小时）；未配置 added_at 返回 None。"""
        added = self._custom_added_at(group)
        if added is None:
            return None
        now = datetime.now(timezone.utc)
        return (now - added).total_seconds() / 3600.0

    def custom_remaining_in_unit(self, group: dict[str, Any]) -> float | None:
        """倒计时剩余时间（按寿命单位：天/小时/分钟）。"""
        added = self._custom_added_at(group)
        lifespan = _to_float(group.get(CONF_LIFESPAN))
        unit = group.get(CONF_LIFESPAN_UNIT, UNIT_DAYS)

        if added is None or lifespan is None or lifespan <= 0:
            return None
        factor = TIME_UNIT_TO_HOURS.get(unit, 24.0)
        deadline = added + timedelta(hours=lifespan * factor)
        now = datetime.now(timezone.utc)
        remaining_hours = (deadline - now).total_seconds() / 3600.0
        return remaining_hours / factor

    def group_status(self, group: dict[str, Any]) -> str:
        """分组更换状态：分组内任一实体触发即「需要更换」（含自定义合成实体）。"""
        g_resolved = set(self._group_resolved(group))
        if (
            self._current_triggered is not None
            and self._current_triggered.kind == "replace"
        ):
            triggered = set(self._current_triggered.members)
        else:
            triggered = set(self._eval_triggered_entities())
        return (
            STATE_REPLACE_NEEDED
            if g_resolved & triggered
            else STATE_OK
        )

    def group_attributes(self, group: dict[str, Any]) -> dict[str, Any]:
        """分组诊断实体属性：名称/阈值/实体/触发列表。"""
        if self._group_is_custom(group):
            ttype, tval, tunit, top = self._group_threshold(group)
            remaining = self.custom_remaining_in_unit(group)
            elapsed = self.custom_elapsed_hours(group)
            # 已用时长 / 剩余均换算到寿命单位，便于对照
            factor = TIME_UNIT_TO_HOURS.get(
                group.get(CONF_LIFESPAN_UNIT, UNIT_DAYS), 24.0)
            elapsed_in_unit = (elapsed / factor) if elapsed is not None else None
            # 绑定耗材：走 bindings Store 层（key = 合成数据实体 id），与实体组一致
            names, _specs = self._entity_consumables(self._custom_entity_id(group))
            return {
                "group": group.get(CONF_GROUP_NAME),
                "custom_consumable_entity": True,
                "consumable_type": self.cons_type,
                "binding_consumable": names,
                "added_at": group.get(CONF_ADDED_AT),
                "lifespan": _to_float(group.get(CONF_LIFESPAN)),
                "lifespan_unit": group.get(CONF_LIFESPAN_UNIT, UNIT_DAYS),
                "remaining": remaining,
                "elapsed": elapsed_in_unit,
                "threshold_type": ttype,
                "threshold": tval,
                "threshold_unit": tunit,
                "threshold_operator": top,
                "last_replaced": self.last_replaced,
            }
        g_resolved = set(self._group_resolved(group))
        ttype, tval, tunit, top = self._group_threshold(group)
        manual = self._group_manual_entities(group)
        regex = self._regex_match_entities(group.get(CONF_ENTITY_REGEX, ""))
        unknown, unavailable = self._group_invalid_entities(group)
        return {
            "group": group.get(CONF_GROUP_NAME),
            "consumable_type": self.cons_type,
            "threshold_type": ttype,
            "threshold": tval,
            "threshold_unit": tunit,
            "threshold_operator": top,
            "source_entities": self._group_entities(group),
            "manual_entities": manual,
            "regex_matched": regex,
            "unknown_entities": unknown,
            "unavailable_entities": unavailable,
            "triggered_entities": [
                e for e in self.triggered_entities() if e in g_resolved
            ],
            "last_replaced": self.last_replaced,
        }

    def group_unavailable(self, group: dict[str, Any]) -> bool:
        """分组内是否存在 unavailable 成员（unavailable 优先于 unknown）。"""
        return bool(self._group_invalid_entities(group)[1])

    def group_unknown(self, group: dict[str, Any]) -> bool:
        """分组内是否存在 unknown 成员（不可用场景由 group_unavailable 优先呈现）。"""
        return bool(self._group_invalid_entities(group)[0])

    def group_min_value(self, group: dict[str, Any]) -> float | None:
        """分组最小值；任一成员失效即失效（fail-closed，对齐 HA 聚合惯例）。"""
        unknown, unavailable = self._group_invalid_entities(group)
        if unavailable or unknown:
            return None
        values = [
            v
            for v in self._read_values(self._group_resolved(group))
            if v is not None
        ]
        return min(values) if values else None

    def group_member_data(self, group: dict[str, Any]) -> dict[str, Any]:
        """分组成员明细（分正常 / 已触发两类），供分组数据传感器暴露给自动化。"""
        g_resolved = self._group_resolved(group)
        ttype, tval, tunit, top = self._group_threshold(group)
        triggered = set(self.triggered_entities())
        manual = self._group_manual_entities(group)
        regex = self._regex_match_entities(group.get(CONF_ENTITY_REGEX, ""))
        unknown, unavailable = self._group_invalid_entities(group)
        snapshots = {
            snap["entity_id"]: snap
            for snap in self.source_snapshots
            if snap.get("entity_id")
        }
        normal: list[dict[str, Any]] = []
        triggered_list: list[dict[str, Any]] = []
        for entity_id in g_resolved:
            snapshot = snapshots.get(entity_id, {})
            # 实体已绑定具体耗材 → 解析耗材显示名（悬空/未绑定 → None）
            cid = bindings.get_binding(self.hass, entity_id)
            consumable_name = None
            if cid and self._library is not None:
                c = self._library.get(cid)
                if c is not None:
                    consumable_name = c.display_name(self.hass.config.language)
            state = self.hass.states.get(entity_id)
            state_name = state.attributes.get("friendly_name") if state else None
            display = (
                state_name
                or snapshot.get("device_name")
                or entity_id
            )
            raw = self._read_values([entity_id], ttype)[0]
            entry_d = {
                "entity_id": entity_id,
                "name": display,
                "value": raw,
                "unit": tunit,
                "consumable": consumable_name,
            }
            if entity_id in triggered:
                triggered_list.append(entry_d)
            else:
                normal.append(entry_d)
        return {
            "group": group.get(CONF_GROUP_NAME),
            "consumable_type": self.cons_type,
            "threshold_type": ttype,
            "threshold": tval,
            "threshold_unit": tunit,
            "threshold_operator": top,
            "source_entities": self._group_entities(group),
            "manual_entities": manual,
            "regex_matched": regex,
            "unknown_entities": unknown,
            "unavailable_entities": unavailable,
            "normal_entities": normal,
            "triggered_entities": triggered_list,
            "last_replaced": self.last_replaced,
        }

    def status_attributes(self) -> dict[str, Any]:
        return {
            "consumable_type": self.cons_type,
            "threshold_type": self.threshold_type,
            "threshold": self.threshold,
            "threshold_unit": self.threshold_unit,
            "threshold_operator": self.threshold_operator,
            "source_entities": self.source_entities,
            "triggered_entities": self.triggered_entities(),
            "last_replaced": self.last_replaced,
        }

    # ---- 写入 ----
    def _last_replaced_label(self) -> str | None:
        """「上次更换时间」可读文案（本地时区），无记录返回 None。"""
        raw = self.last_replaced
        if not raw:
            return None
        try:
            local = as_local(datetime.fromisoformat(raw))
        except ValueError:
            return raw
        return self._md_kv(
            NOTIFY_TEXT_LAST_REPLACED,
            local.strftime("%Y-%m-%d %H:%M"),
        )

    def _entity_area(self, entity_id: str) -> str | None:
        """实体所属区域名（实体 → 设备 → 区域注册表），无则 None。"""
        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)
        ent = ent_reg.async_get(entity_id)
        if ent is None or not getattr(ent, "device_id", None):
            return None
        device = dev_reg.async_get(ent.device_id)
        if device is None or not getattr(device, "area_id", None):
            return None
        area = ar.async_get(self.hass).async_get_area(device.area_id)
        return getattr(area, "name", None) or None

    def _entity_consumables(self, entity_id: str) -> tuple[str | None, str | None]:
        """实体绑定的具体耗材（取自独立绑定层 entity_id↔consumable_id）。"""
        if self._library is None:
            return None, None
        cid = bindings.get_binding(self.hass, entity_id)
        if not cid:
            return None, None
        consumable = self._library.get(cid)
        if consumable is None:
            # 引用的耗材已从库中移除（如用户库条目被删）→ 视为未知，不报错
            return None, None
        locale = self.hass.config.language
        # unit 存 locale 无关键，按当前语言翻译后拼接（旧字面量原样返回）
        unit = resolve_unit(consumable.unit, self._labels) or ""
        names = f"{consumable.display_name(locale)}（{unit}）"
        specs = (
            json.dumps(consumable.meta, ensure_ascii=False)
            if consumable.meta else None
        )
        return names, specs

    def _replace_summary(self, entity_id: str) -> str:
        """更换待办标题：设备名称 + 「请更换耗材。」（通用话术，按语言）。"""
        snapshots = {
            snap["entity_id"]: snap
            for snap in self.source_snapshots
            if snap.get("entity_id")
        }
        snapshot = snapshots.get(entity_id, {})
        state = self.hass.states.get(entity_id)
        state_name = state.attributes.get("friendly_name") if state else None

        display = (
            state_name
            or snapshot.get("device_name")
            or entity_id
        )
        return f"{display} {self.notify_text(NOTIFY_TEXT_REPLACE_NEEDED)}"

    def _replace_description(self, entity_id: str | None = None) -> str | None:
        """更换待办描述（单实体）：区域/设备/实体/耗材/规格；未绑定耗材显示"""
        parts: list[str] = []
        snapshots = {
            snap["entity_id"]: snap
            for snap in self.source_snapshots
            if snap.get("entity_id")
        }
        for eid in ([entity_id] if entity_id else self.triggered_entities()):
            lines: list[str] = []
            if area := self._entity_area(eid):
                lines.append(self._md_kv(NOTIFY_TEXT_DESC_AREA, area))
            state = self.hass.states.get(eid)
            state_name = state.attributes.get("friendly_name") if state else None

            snapshot = snapshots.get(eid) or {"entity_id": eid}
            display = state_name or snapshot.get("device_name")
            if display:
                lines.append(self._md_kv(NOTIFY_TEXT_DESC_DEVICE, display))
            lines.append(self._md_kv(NOTIFY_TEXT_DESC_ENTITY, eid))
            cons_names, specs = self._entity_consumables(eid)
            if cons_names:
                lines.append(self._md_kv(NOTIFY_TEXT_CONSUMABLES, cons_names))
            else:
                lines.append(
                    self._md_kv(
                        NOTIFY_TEXT_CONSUMABLES,
                        self.notify_text(NOTIFY_TEXT_UNKNOWN),
                    )
                )
            if specs:
                # 规格用 Markdown 行内代码展示（已省略名称前缀），多条用分号分隔
                lines.append(
                    self._md_kv(NOTIFY_TEXT_DESC_SPECS, f"`{specs}`")
                )
            parts.append("\n".join(lines))
        if not parts:

            matched: list[str] = []
            seen: set[str] = set()
            for snap in self.source_snapshots:
                names, _specs = self._entity_consumables(
                    snap.get("entity_id", "")
                )
                if names and names not in seen:
                    matched.append(names)
                    seen.add(names)
            if matched:
                label = self._md_kv(
                    NOTIFY_TEXT_CONSUMABLES, "、".join(matched))
            else:
                label = self._md_kv(
                    NOTIFY_TEXT_CONSUMABLES,
                    self.notify_text(NOTIFY_TEXT_UNKNOWN),
                )
            parts.append(label)
        if last := self._last_replaced_label():
            parts.append(last)
        return "\n\n".join(parts) if parts else None

    def _reset_group_added_at(self, options: dict[str, Any],
            entity_id: str) -> None:
        """勾选更换后重置对应自定义分组的计时起点（added_at = now）。"""
        groups = options.get(CONF_BINDING_GROUPS)
        if not groups:
            return
        changed = False
        new_groups: list[dict[str, Any]] = []
        for g in groups:
            ng = dict(g)
            if self._group_is_custom(g) and self._custom_entity_id(g) == entity_id:
                ng[CONF_ADDED_AT] = datetime.now(timezone.utc).isoformat()
                changed = True
            new_groups.append(ng)
        if changed:
            options[CONF_BINDING_GROUPS] = new_groups

    def _replacement_confirmed(self, entity_id: str) -> bool:
        """当前读数是否处于满值带（候选判定；持续时长由候选状态管理）。"""
        for group in self.groups:
            if entity_id not in self._group_resolved(group):
                continue
            # 自定义倒计时：计时起点只由勾选 / 标记更换驱动，读数不构成更换证据
            if self._group_is_custom(group):
                return False
            ttype, tval, tunit, _op = self._group_threshold(group)
            value = self._read_values([entity_id], ttype)[0]
            if value is None or tval is None:
                return False
            if ttype == THRESHOLD_TYPE_LIFETIME_PERCENT:
                return value >= REPLACE_CONFIRM_RATIO * 100
            if ttype == THRESHOLD_TYPE_USED_TIME:
                # 本次读数已换算为小时，阈值同口径换算后再取 5% 带
                threshold_hours = tval * TIME_UOM_TO_HOURS.get(tunit, 1.0)
                return value <= (1 - REPLACE_CONFIRM_RATIO) * threshold_hours
            return False
        return False

    @callback
    def async_mark_replaced(
        self,
        uid: str | None = None,
        source: str = REPLACE_SOURCE_MANUAL,
    ) -> None:
        """标记已更换：记录时间与历史、完成待办，并按实体绑定耗材扣减库存。"""
        options = self.options
        now = datetime.now(timezone.utc)
        prev_iso = options.get(CONF_LAST_REPLACED)
        options[CONF_LAST_REPLACED] = now.isoformat()
        prefix = self._auto_uid(TODO_KIND_REPLACE)
        entity_id: str | None = None
        if uid and uid.startswith(prefix + "_"):
            entity_id = uid[len(prefix) + 1:]
        if uid:
            self._complete_todo(uid)
            if uid in self._todos and entity_id:
                self._reset_group_added_at(options, entity_id)
        else:
            for other in list(self._todos):
                if other == prefix or other.startswith(prefix + "_"):
                    self._complete_todo(other)
        self._write_options(options)
        if uid and entity_id and uid in self._todos:
            self._todos[uid]["description"] = self._replace_description(entity_id)
            self._mark_todos_dirty()
        if entity_id:
            self._stability.forget(entity_id)
        elif not uid:
            self._stability.clear()
        delta = 0
        consumable_id = None
        if entity_id and (stock := find_stock_coordinator(self.hass)) is not None:
            consumable_id = bindings.get_binding(self.hass, entity_id)
            if (
                consumable_id
                and self._library is not None
                and self._library.get(consumable_id) is not None
            ):
                items = stock.items_for_consumable(self.cons_type, consumable_id)
                for item_id in items:
                    stock.async_add_quantity(item_id, -1)
                delta = -len(items)
        self._record_replace_history(
            now, entity_id, consumable_id, prev_iso, delta, source
        )

    @callback
    def _record_replace_history(
        self,
        now: datetime,
        entity_id: str | None,
        consumable_id: str | None,
        prev_iso: str | None,
        stock_delta: int,
        source: str,
    ) -> None:
        """追加一条更换记录（环形上限内，落盘走脏标记）。"""
        prev: datetime | None = None
        if prev_iso:
            try:
                prev = datetime.fromisoformat(prev_iso)
            except ValueError:
                prev = None
        self._replace_history.append({
            "time": now,
            "entity_id": entity_id,
            "consumable": consumable_id,
            "prev_time": prev,
            "interval_hours": (
                round((now - prev).total_seconds() / 3600, 2) if prev else None
            ),
            "stock_delta": stock_delta,
            "source": source,
        })
        del self._replace_history[:-REPLACE_HISTORY_MAX]
        self._history_dirty = True

    async def async_load_history(self) -> None:
        """首次刷新前恢复更换历史。"""
        self._replace_history = await history.async_load_entry(
            self.hass, self.entry_id
        )

    async def async_save_history(self) -> None:
        """内存副本标记落盘；失败保留脏标记供下次重试。"""
        if not self._history_dirty:
            return
        snapshot = list(self._replace_history)
        self._history_dirty = False
        if not await history.async_save_entry(
            self.hass, self.entry_id, snapshot
        ):
            self._history_dirty = True

    def replace_history_recent(self, limit: int = 5) -> list[dict[str, Any]]:
        """最近更换记录（最新在前；datetime 转 ISO 供属性与服务直接使用）。"""
        return [
            {
                key: (
                    value.isoformat() if isinstance(value, datetime) else value
                )
                for key, value in record.items()
            }
            for record in reversed(self._replace_history[-limit:])
        ]

    @callback
    def async_on_todo_completed(
        self, uid: str, old_status: str | None, new_status: str
    ) -> None:
        """勾选「更换」待办 = 已更换（仅自动更换待办、needs_action→completed 跳变触发）。"""
        prefix = self._auto_uid(TODO_KIND_REPLACE)
        if uid != prefix and not uid.startswith(prefix + "_"):
            return
        if new_status != TODO_STATUS_COMPLETED:
            return
        if old_status == TODO_STATUS_COMPLETED:
            return
        self.async_mark_replaced(uid)

    # ---- 待办同步 ----
    @callback
    def _sync_todos(self,
        newly_triggered: tuple[str, ...],
        newly_resolved: tuple[str, ...],
    ) -> None:
        """触发补建、满值带持续确认、显式解绑清理。"""
        _ = newly_resolved
        replace_prefix = self._auto_uid(TODO_KIND_REPLACE) + "_"
        triggered_now = (
            set(self._current_triggered.members)
            if self._current_triggered is not None
            else set()
        )
        old_triggered = (
            set(self._prev_triggered.members)
            if self._prev_triggered is not None else set()
        )
        now = datetime.now(timezone.utc)
        for entity_id in sorted(triggered_now):
            self._stability.update(entity_id, CLASS_TRIGGERED, now)
            uid = self._auto_uid(TODO_KIND_REPLACE, entity_id)
            existing = self._todos.get(uid)
            if existing is None or (
                existing["status"] == TODO_STATUS_COMPLETED
                and self._baseline_established
                and entity_id in newly_triggered
                and entity_id not in old_triggered
            ):
                self._upsert_auto_todo(
                    uid,
                    self._replace_summary(entity_id),
                    TODO_STATUS_NEEDS_ACTION,
                    self._replace_description(entity_id),
                )
        for uid, todo in list(self._todos.items()):
            if not uid.startswith(replace_prefix):
                continue
            if todo["status"] != TODO_STATUS_NEEDS_ACTION:
                continue
            entity_id = uid[len(replace_prefix):]
            if entity_id in triggered_now:
                continue
            if not self._replacement_confirmed(entity_id):
                self._stability.update(
                    entity_id, self._invalid_classification(entity_id), now
                )
                continue
            self._stability.update(entity_id, CLASS_FULL_BAND, now)
            duration = self._stability.duration_in(
                entity_id, CLASS_FULL_BAND, now
            )
            unstable = self._stability.seconds_since_unstable(entity_id, now)
            if duration is None or duration < self._confirm_window.total_seconds():
                continue
            if unstable is None or unstable < self._stable_window.total_seconds():
                continue
            self.async_mark_replaced(uid, source=REPLACE_SOURCE_AUTO)
        self._cleanup_removed_members()

    @callback
    def _invalid_classification(self, entity_id: str) -> str:
        """无效读数的细分分类（missing / unavailable / unknown / valid）。"""
        state = self.hass.states.get(entity_id)
        if state is None:
            return CLASS_MISSING
        if state.state == "unavailable":
            return CLASS_UNAVAILABLE
        if state.state == "unknown":
            return CLASS_UNKNOWN
        return CLASS_VALID

    @callback
    def _cleanup_removed_members(self) -> None:
        before = set(self._todos)
        super()._cleanup_removed_members()
        prefix = self._auto_uid(TODO_KIND_REPLACE) + "_"
        for uid in before - set(self._todos):
            if not uid.startswith(prefix):
                continue
            self._stability.forget(uid[len(prefix):])

    # ---- 通知（基于触发集合差集，不再读 alert_status 单 bit）----
    @callback
    def subscribe(self) -> Callable[[], None] | None:
        """订阅绑定实体状态变化，即时刷新（手动改值即时检测跳变通知）。"""
        custom_ids = {
            self._custom_entity_id(g)
            for g in self.groups if self._group_is_custom(g)
        }
        entities = [
            e for e in (
                set(self.source_entities)
                | set(self.resolved_source_entities())
            ) if e not in custom_ids
        ]
        if not entities:
            return None
        return async_track_state_change_event(
            self.hass, entities, self._on_state_change
        )

    @callback
    def _on_state_change(self, event: Any) -> None:
        """绑定实体状态变化 → 请求刷新（触发差集管线：评估 → diff → 待办/通知）。"""
        # entry.async_create_task：任务随条目卸载自动取消
        self.config_entry.async_create_task(
            self.hass, self.async_request_refresh()
        )

    def triggered_pairs(self) -> list[tuple[str, str, str]]:
        """越过阈值实体的 (显示名, 状态值, 单位)；显示名取快照或实体名。"""
        snapshots = {
            snap["entity_id"]: snap
            for snap in self.source_snapshots
            if snap.get("entity_id")
        }
        pairs: list[tuple[str, str, str]] = []
        for entity_id, value in zip(
            self.triggered_entities(), self.triggered_values()
        ):
            snapshot = snapshots.get(entity_id, {})
            state = self.hass.states.get(entity_id)
            state_name = state.attributes.get("friendly_name") if state else None
            # friendly_name 优先（用户自定义实体名），其次设备名，最后实体 id
            display = (
                state_name
                or snapshot.get("device_name")
                or entity_id
            )
            value_text = _to_float(value) if value is not None else None
            value_str = f"{value_text:g}" if value_text is not None else "-"
            pairs.append((display, value_str, self.threshold_unit or ""))
        return pairs

    def alert_text(self, style: str) -> str:
        """按样式生成消息文案（多设备逐行）。"""
        lines: list[str] = []
        for display, value, unit in self.triggered_pairs():
            if style == NOTIFY_STYLE_VALUE:
                lines.append(f"{display} {value}{unit}")
            else:
                lines.append(
                    f"{display} {self.notify_text(NOTIFY_TEXT_REPLACE_NEEDED)}"
                )
        return "\n".join(lines) or self.title
