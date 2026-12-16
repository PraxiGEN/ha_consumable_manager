"""读数稳定性跟踪器：每实体读数分类与持续时间的单一事实源，只记录不决策。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

# 读数分类（分类变化 = 不稳定）
CLASS_FULL_BAND: str = "full_band"          # 满值带（更换证据候选）
CLASS_VALID: str = "valid"                  # 有效读数（非满值、未触发）
CLASS_TRIGGERED: str = "triggered"          # 越过阈值
CLASS_UNKNOWN: str = "unknown"              # 状态 unknown
CLASS_UNAVAILABLE: str = "unavailable"      # 状态 unavailable
CLASS_MISSING: str = "missing"              # 实体不存在


@dataclass
class EntityStability:
    """单实体的当前分类与时间戳。"""

    classification: str
    since: datetime        # 当前分类起始时间
    last_unstable: datetime  # 最近一次分类变化时间


class StabilityTracker:
    """每实体读数分类跟踪；分类变化即刷新起始与不稳定时间。"""

    def __init__(self) -> None:
        self._entries: dict[str, EntityStability] = {}

    def update(self, entity_id: str, classification: str, now: datetime) -> None:
        """记录实体当前分类；分类未变时不刷新时间戳。"""
        entry = self._entries.get(entity_id)
        if entry is None or entry.classification != classification:
            self._entries[entity_id] = EntityStability(classification, now, now)

    def forget(self, entity_id: str) -> None:
        """实体移出跟踪（更换确认、声明成员清理）。"""
        self._entries.pop(entity_id, None)

    def clear(self) -> None:
        """清空全部跟踪（批量确认）。"""
        self._entries.clear()

    def classification(self, entity_id: str) -> str | None:
        """实体当前分类（未跟踪返回 None）。"""
        entry = self._entries.get(entity_id)
        return entry.classification if entry else None

    def duration_in(self, entity_id: str, classification: str, now: datetime) -> float | None:
        """当前连续处于指定分类的秒数（分类不符返回 None）。"""
        entry = self._entries.get(entity_id)
        if entry is None or entry.classification != classification:
            return None
        return max(0.0, (now - entry.since).total_seconds())

    def seconds_since_unstable(self, entity_id: str, now: datetime) -> float | None:
        """距最近一次分类变化的秒数（未跟踪返回 None）。"""
        entry = self._entries.get(entity_id)
        if entry is None:
            return None
        return max(0.0, (now - entry.last_unstable).total_seconds())
