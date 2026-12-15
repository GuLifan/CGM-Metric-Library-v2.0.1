# -*- coding: utf-8 -*-

# PATH: src/cgmlib/compute/window/spec.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: 时间窗口 MODE 定义、默认窗口与 YAML 配置解析校验。

"""
    核心计算 window 层的 MODE 与配置解析。

    MODE 归类原则（按锚点与区间语义，而不是每个窗口一个 MODE）：
        - CGM_FIRST_RANGE：[CGM 第一行 + start_offset, CGM 第一行 + end_offset)
        - CGM_FULL       ：[CGM 第一行, CGM 最后一行]（实际选中文件全部行）
        - DISCHARGE_RANGE：[出院 + start_offset, 出院 + end_offset)，任一端可为空
        - HOSPITAL       ：[入院, 出院)
        - PUMP           ：[泵开始, 泵结束)；泵字段缺失则跳过该例

    默认窗口 ID（2026-12-15 用户确认）：
        DAY01_03, DAY01_05, DAY01_07, DAY01_14,
        DAY06_11, DAY07_14, DAY09_14,
        DAY_ALL,
        PRE_DISCHARGE_3D, PRE_DISCHARGE_1D, PRE_DISCHARGE_ALL,
        HOSPITALIZATION,
        POST_DISCHARGE_3D, POST_DISCHARGE_7D, POST_DISCHARGE_ALL,
        PUMP
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from ...core import config as core_config
from ...core.errors import ConfigError
from .models import DailySeriesSpec, WindowSpec


class WindowMode(str, Enum):
    """window 的计算原理 MODE。"""

    CGM_FIRST_RANGE = "CGM_FIRST_RANGE"
    CGM_FULL = "CGM_FULL"
    DISCHARGE_RANGE = "DISCHARGE_RANGE"
    HOSPITAL = "HOSPITAL"
    PUMP = "PUMP"
    PUMP_START_RANGE = "PUMP_START_RANGE"


# 默认窗口定义：(id, mode, start_offset_hours, end_offset_hours, description)
_DEFAULT_WINDOW_DEFINITIONS: tuple[tuple[str, WindowMode, float | None, float | None, str], ...] = (
    ("DAY01_03", WindowMode.CGM_FIRST_RANGE, 0, 72, "CGM 第一行起 0-72h"),
    ("DAY01_05", WindowMode.CGM_FIRST_RANGE, 0, 120, "CGM 第一行起 0-120h（5 天）"),
    ("DAY01_07", WindowMode.CGM_FIRST_RANGE, 0, 168, "CGM 第一行起 0-168h（7 天）"),
    ("DAY01_14", WindowMode.CGM_FIRST_RANGE, 0, 336, "CGM 第一行起 0-336h（14 天）"),
    ("DAY06_11", WindowMode.CGM_FIRST_RANGE, 96, 264, "CGM 第一行起 96-264h（DAY06-11）"),
    ("DAY07_14", WindowMode.CGM_FIRST_RANGE, 144, 336, "CGM 第一行起 144-336h（DAY07-14）"),
    ("DAY09_14", WindowMode.CGM_FIRST_RANGE, 192, 336, "CGM 第一行起 192-336h（DAY09-14）"),
    ("DAY_ALL", WindowMode.CGM_FULL, None, None, "CGM 第一行至最后一行，全部数据"),
    ("PRE_DISCHARGE_3D", WindowMode.DISCHARGE_RANGE, -72, 0, "出院前 72h"),
    ("PRE_DISCHARGE_1D", WindowMode.DISCHARGE_RANGE, -24, 0, "出院前 24h"),
    ("PRE_DISCHARGE_ALL", WindowMode.DISCHARGE_RANGE, None, 0, "出院前全部时间"),
    ("HOSPITALIZATION", WindowMode.HOSPITAL, None, None, "住院期间 [入院, 出院)"),
    ("POST_DISCHARGE_3D", WindowMode.DISCHARGE_RANGE, 0, 72, "出院后 72h"),
    ("POST_DISCHARGE_7D", WindowMode.DISCHARGE_RANGE, 0, 168, "出院后 168h（7 天）"),
    ("POST_DISCHARGE_ALL", WindowMode.DISCHARGE_RANGE, 0, None, "出院后全部时间"),
    ("PUMP", WindowMode.PUMP, None, None, "泵时间期间 [泵开始, 泵结束)"),
    ("PUMP_D1", WindowMode.PUMP_START_RANGE, 0, 24, "泵开始后 0-24h（Full7 D1）"),
    ("PUMP_D3", WindowMode.PUMP_START_RANGE, 48, 72, "泵开始后 48-72h（Full7 D3）"),
)

# 默认 Daily 窗口族定义：(id, anchor, start_offset_h, day_h, count, min_count, extend, description)
_DEFAULT_DAILY_DEFINITIONS: tuple[
    tuple[str, str, float, float, int | None, int, bool, str], ...
] = (
    ("CGM_DAY", "cgm_first", 0.0, 24.0, 14, 14, False, "CGM 起点起 14 个 24h 日"),
    (
        "POST_DISCHARGE_DAY",
        "discharge",
        0.0,
        24.0,
        None,
        7,
        True,
        "出院起每日 24h，至少 7 天并延续到记录末",
    ),
)


# 构造默认 WindowSpec 元组（通过统一校验，确保默认值合法）
def default_window_specs() -> tuple[WindowSpec, ...]:
    return tuple(
        WindowSpec(
            window_id=window_id,
            mode=mode.value,
            start_offset_hours=start,
            end_offset_hours=end,
            description=description,
        )
        for window_id, mode, start, end, description in _DEFAULT_WINDOW_DEFINITIONS
    )


# 读取单个偏移参数；bool 是 int 子类，需先排除
def _parse_offset(value: Any, key: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"配置项 {key} 必须是数字或 null，当前值为：{value!r}")
    return float(value)


# 解析并校验窗口列表；返回按配置顺序排列的 WindowSpec
def parse_window_specs(raw_windows: Any, where: str = "windows") -> tuple[WindowSpec, ...]:
    if not isinstance(raw_windows, list) or not raw_windows:
        raise ConfigError(f"配置项 {where} 必须是非空列表")
    specs: list[WindowSpec] = []
    seen_ids: set[str] = set()
    allowed_keys = {"id", "mode", "start_offset_hours", "end_offset_hours", "description"}
    for index, item in enumerate(raw_windows):
        prefix = f"{where}[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(f"配置项 {prefix} 必须是映射")
        unknown = sorted(set(item) - allowed_keys)
        if unknown:
            raise ConfigError(f"配置项 {prefix} 含未知字段：{unknown}")
        window_id = core_config.as_non_empty_str(
            core_config.require_key(item, "id", f"{prefix}."), f"{prefix}.id"
        )
        if not window_id.replace("_", "").replace("-", "").isalnum():
            raise ConfigError(f"配置项 {prefix}.id 只能包含字母、数字、下划线和连字符：{window_id!r}")
        if window_id in seen_ids:
            raise ConfigError(f"窗口 ID 重复：{window_id}")
        seen_ids.add(window_id)

        mode_raw = core_config.as_non_empty_str(
            core_config.require_key(item, "mode", f"{prefix}."), f"{prefix}.mode"
        )
        try:
            mode = WindowMode(mode_raw.strip().upper())
        except ValueError as exc:
            supported = [member.value for member in WindowMode]
            raise ConfigError(f"配置项 {prefix}.mode 非法：{mode_raw!r}；支持：{supported}") from exc

        start = _parse_offset(item.get("start_offset_hours"), f"{prefix}.start_offset_hours")
        end = _parse_offset(item.get("end_offset_hours"), f"{prefix}.end_offset_hours")
        description = item.get("description", "")
        if not isinstance(description, str):
            raise ConfigError(f"配置项 {prefix}.description 必须是字符串")

        if mode is WindowMode.CGM_FIRST_RANGE:
            if start is None or end is None:
                raise ConfigError(f"{prefix}（CGM_FIRST_RANGE）必须同时提供 start/end_offset_hours")
            if start < 0:
                raise ConfigError(f"{prefix}（CGM_FIRST_RANGE）start_offset_hours 不能为负")
            if end <= start:
                raise ConfigError(f"{prefix}（CGM_FIRST_RANGE）end_offset_hours 必须大于 start")
        elif mode in (WindowMode.PUMP_START_RANGE,):
            if start is None or end is None:
                raise ConfigError(f"{prefix}（{mode.value}）必须同时提供 start/end_offset_hours")
            if start < 0:
                raise ConfigError(f"{prefix}（{mode.value}）start_offset_hours 不能为负")
            if end <= start:
                raise ConfigError(f"{prefix}（{mode.value}）end_offset_hours 必须大于 start")
        elif mode is WindowMode.DISCHARGE_RANGE:
            if start is None and end is None:
                raise ConfigError(f"{prefix}（DISCHARGE_RANGE）不能两端都为空")
            if start is not None and end is not None and end <= start:
                raise ConfigError(f"{prefix}（DISCHARGE_RANGE）end_offset_hours 必须大于 start")
        else:
            if start is not None or end is not None:
                raise ConfigError(f"{prefix}（{mode.value}）不接受偏移参数")
        specs.append(
            WindowSpec(
                window_id=window_id,
                mode=mode.value,
                start_offset_hours=start,
                end_offset_hours=end,
                description=description,
            )
        )
    return tuple(specs)


# 从 compute.yaml 读取 windows 配置
def load_window_specs(config_path: Path) -> tuple[WindowSpec, ...]:
    raw = core_config.load_yaml(Path(config_path))
    if "windows" not in raw:
        raise ConfigError(f"配置文件缺少 windows 段：{config_path}")
    return parse_window_specs(raw["windows"])


# 构造默认 Daily 窗口族
def default_daily_specs() -> tuple[DailySeriesSpec, ...]:
    return tuple(
        DailySeriesSpec(
            series_id=series_id,
            anchor=anchor,
            start_offset_hours=start,
            day_hours=day_hours,
            count=count,
            min_count=min_count,
            extend_to_record_end=extend,
            description=description,
        )
        for series_id, anchor, start, day_hours, count, min_count, extend, description
        in _DEFAULT_DAILY_DEFINITIONS
    )


# 解析并校验 Daily 窗口族配置
def parse_daily_specs(raw_daily: Any, where: str = "daily_windows") -> tuple[DailySeriesSpec, ...]:
    if not isinstance(raw_daily, list) or not raw_daily:
        raise ConfigError(f"配置项 {where} 必须是非空列表")
    allowed_keys = {
        "id", "anchor", "start_offset_hours", "day_hours",
        "count", "min_count", "extend_to_record_end", "description",
    }
    specs: list[DailySeriesSpec] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_daily):
        prefix = f"{where}[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(f"配置项 {prefix} 必须是映射")
        unknown = sorted(set(item) - allowed_keys)
        if unknown:
            raise ConfigError(f"配置项 {prefix} 含未知字段：{unknown}")
        series_id = core_config.as_non_empty_str(
            core_config.require_key(item, "id", f"{prefix}."), f"{prefix}.id"
        )
        if not series_id.replace("_", "").replace("-", "").isalnum():
            raise ConfigError(f"配置项 {prefix}.id 只能包含字母、数字、下划线和连字符")
        if series_id in seen:
            raise ConfigError(f"Daily 系列 ID 重复：{series_id}")
        seen.add(series_id)
        anchor = core_config.as_non_empty_str(
            core_config.require_key(item, "anchor", f"{prefix}."), f"{prefix}.anchor"
        ).strip().lower()
        if anchor not in ("cgm_first", "discharge"):
            raise ConfigError(f"配置项 {prefix}.anchor 只能是 cgm_first 或 discharge：{anchor!r}")
        start = _parse_offset(item.get("start_offset_hours", 0), f"{prefix}.start_offset_hours")
        assert start is not None
        if start < 0:
            raise ConfigError(f"配置项 {prefix}.start_offset_hours 不能为负")
        day_hours = _parse_offset(item.get("day_hours", 24), f"{prefix}.day_hours")
        assert day_hours is not None
        if day_hours <= 0:
            raise ConfigError(f"配置项 {prefix}.day_hours 必须大于 0")
        count_raw = item.get("count")
        if count_raw is None:
            count = None
        elif isinstance(count_raw, bool) or not isinstance(count_raw, int) or count_raw <= 0:
            raise ConfigError(f"配置项 {prefix}.count 必须是正整数或 null")
        else:
            count = count_raw
        min_count = core_config.as_int(item.get("min_count", 7), f"{prefix}.min_count", minimum=1)
        extend = item.get("extend_to_record_end", count is None)
        if not isinstance(extend, bool):
            raise ConfigError(f"配置项 {prefix}.extend_to_record_end 必须是布尔值")
        description = item.get("description", "")
        if not isinstance(description, str):
            raise ConfigError(f"配置项 {prefix}.description 必须是字符串")
        specs.append(
            DailySeriesSpec(
                series_id=series_id,
                anchor=anchor,
                start_offset_hours=start,
                day_hours=day_hours,
                count=count,
                min_count=min_count,
                extend_to_record_end=extend,
                description=description,
            )
        )
    return tuple(specs)


# 从 compute.yaml 读取 daily_windows 配置
def load_daily_specs(config_path: Path) -> tuple[DailySeriesSpec, ...]:
    raw = core_config.load_yaml(Path(config_path))
    if "daily_windows" not in raw:
        raise ConfigError(f"配置文件缺少 daily_windows 段：{config_path}")
    return parse_daily_specs(raw["daily_windows"])
