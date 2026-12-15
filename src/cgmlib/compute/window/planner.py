# -*- coding: utf-8 -*-

# PATH: src/cgmlib/compute/window/planner.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: 按 MODE 把窗口定义解析为具体时间边界。

"""
    窗口边界解析：
        - CGM_FIRST_RANGE：[首个有效正血糖时刻 + start, 首个有效正血糖时刻 + end)
        - CGM_FULL       ：[首个有效正血糖时刻, T_last + 5min)，按时间范围选中全部行
        - DISCHARGE_RANGE：[出院 + start, 出院 + end)，任一端可为 None（无界）
        - HOSPITAL       ：[入院, 出院)
        - PUMP           ：[泵开始, 泵结束)；泵缺失/区间无效时 skipped=True
        - PUMP_START_RANGE：[泵开始 + start, 泵开始 + end)；Full7 D1/D3
        - Daily 系列     ：CGM_DAY 固定 14 天；POST_DISCHARGE_DAY 至少 7 天到记录末

    泵缺失属于正常情况：只记录 INFO 级日志并跳过该窗口，不报 WARNING/ERROR。
    覆盖/空窗口规则归 QC 层（docs/07_qc_inventory.md §6）；本模块不做覆盖判断或丢弃。
"""

from __future__ import annotations

import logging
import math
from dataclasses import replace
from datetime import datetime, timedelta

from .models import Anchors, DailySeriesSpec, WindowBounds, WindowSpec
from .spec import WindowMode

# 跳过原因（供后续 compute 主流程与日志使用）
SKIP_MISSING_PUMP = "MISSING_PUMP"
SKIP_INVALID_PUMP_RANGE = "INVALID_PUMP_RANGE"


# 由小时偏移计算时间；None 表示无界
def _shift(base: datetime, hours: float | None) -> datetime | None:
    if hours is None:
        return None
    return base + timedelta(hours=hours)


# 解析单个窗口的边界
def resolve_bounds(spec: WindowSpec, anchors: Anchors) -> WindowBounds:
    mode = WindowMode(spec.mode)
    if mode is WindowMode.CGM_FIRST_RANGE:
        assert spec.start_offset_hours is not None and spec.end_offset_hours is not None
        start = _shift(anchors.cgm_first, spec.start_offset_hours)
        end = _shift(anchors.cgm_first, spec.end_offset_hours)
        assert start is not None and end is not None
        return WindowBounds(
            spec=spec,
            start=start,
            end=end,
            end_inclusive=False,
            requested_hours=spec.end_offset_hours - spec.start_offset_hours,
        )
    if mode is WindowMode.CGM_FULL:
        # 记录范围 = [首个有效正血糖时刻, 最后一行 + 5min)；按时间筛选全部数据行
        return WindowBounds(
            spec=spec,
            start=anchors.cgm_first,
            end=anchors.cgm_record_end,
            end_inclusive=False,
            select_all=False,
        )
    if mode is WindowMode.DISCHARGE_RANGE:
        start = _shift(anchors.discharge, spec.start_offset_hours)
        end = _shift(anchors.discharge, spec.end_offset_hours)
        requested = None
        if spec.start_offset_hours is not None and spec.end_offset_hours is not None:
            requested = spec.end_offset_hours - spec.start_offset_hours
        return WindowBounds(
            spec=spec,
            start=start,
            end=end,
            end_inclusive=False,
            requested_hours=requested,
        )
    if mode is WindowMode.HOSPITAL:
        return WindowBounds(
            spec=spec,
            start=anchors.admission,
            end=anchors.discharge,
            end_inclusive=False,
            requested_hours=(anchors.discharge - anchors.admission).total_seconds() / 3600.0,
        )
    if mode is WindowMode.PUMP:
        if anchors.pump_start is None or anchors.pump_end is None:
            return WindowBounds(
                spec=spec,
                start=None,
                end=None,
                skipped=True,
                skip_reason=SKIP_MISSING_PUMP,
            )
        if anchors.pump_start >= anchors.pump_end:
            return WindowBounds(
                spec=spec,
                start=None,
                end=None,
                skipped=True,
                skip_reason=SKIP_INVALID_PUMP_RANGE,
            )
        return WindowBounds(
            spec=spec,
            start=anchors.pump_start,
            end=anchors.pump_end,
            end_inclusive=False,
            requested_hours=(
                anchors.pump_end - anchors.pump_start
            ).total_seconds() / 3600.0,
        )
    if mode is WindowMode.PUMP_START_RANGE:
        assert spec.start_offset_hours is not None and spec.end_offset_hours is not None
        # Full7 D1/D3：只依赖泵开始；泵停止缺失不阻断，停止≤开始按泵异常跳过
        if anchors.pump_start is None:
            return WindowBounds(
                spec=spec,
                start=None,
                end=None,
                skipped=True,
                skip_reason=SKIP_MISSING_PUMP,
            )
        if anchors.pump_end is not None and anchors.pump_end <= anchors.pump_start:
            return WindowBounds(
                spec=spec,
                start=None,
                end=None,
                skipped=True,
                skip_reason=SKIP_INVALID_PUMP_RANGE,
            )
        start = _shift(anchors.pump_start, spec.start_offset_hours)
        end = _shift(anchors.pump_start, spec.end_offset_hours)
        assert start is not None and end is not None
        return WindowBounds(
            spec=spec,
            start=start,
            end=end,
            end_inclusive=False,
            requested_hours=spec.end_offset_hours - spec.start_offset_hours,
        )
    raise ValueError(f"不支持的窗口 MODE：{mode}")


# 规划一条索引记录的全部窗口；泵缺失/无效只记 INFO 并跳过
def plan_windows(
    specs: tuple[WindowSpec, ...],
    anchors: Anchors,
    logger: logging.Logger | None = None,
) -> list[WindowBounds]:
    bounds_list: list[WindowBounds] = []
    for spec in specs:
        bounds = resolve_bounds(spec, anchors)
        if bounds.skipped and logger is not None:
            if bounds.skip_reason == SKIP_MISSING_PUMP:
                logger.info(
                    "%s 窗口 %s 缺少泵时间，跳过（p_file=%s）",
                    anchors.patient_id,
                    spec.window_id,
                    anchors.p_file_relative_path,
                )
            elif bounds.skip_reason == SKIP_INVALID_PUMP_RANGE:
                logger.info(
                    "%s 窗口 %s 泵时间区间无效，跳过（p_file=%s）",
                    anchors.patient_id,
                    spec.window_id,
                    anchors.p_file_relative_path,
                )
        bounds_list.append(bounds)
    return bounds_list


# 计算 Daily 系列的天数；固定 count 优先，否则按记录末界动态扩展
def _daily_count(spec: DailySeriesSpec, anchors: Anchors) -> int:
    if spec.count is not None:
        return spec.count
    if spec.extend_to_record_end:
        anchor = anchors.cgm_first if spec.anchor == "cgm_first" else anchors.discharge
        day_seconds = spec.day_hours * 3600.0
        span = max(0.0, (anchors.cgm_record_end - anchor).total_seconds())
        needed = math.ceil(span / day_seconds) if span > 0 else 0
        return max(spec.min_count, needed)
    return spec.min_count


# 展开一个 Daily 系列为逐日 WindowBounds；不在这里做覆盖/QC
def expand_daily_series(spec: DailySeriesSpec, anchors: Anchors) -> list[WindowBounds]:
    anchor_value = anchors.cgm_first if spec.anchor == "cgm_first" else anchors.discharge
    count = _daily_count(spec, anchors)
    mode = (
        WindowMode.CGM_FIRST_RANGE.value
        if spec.anchor == "cgm_first"
        else WindowMode.DISCHARGE_RANGE.value
    )
    result: list[WindowBounds] = []
    for day_index in range(1, count + 1):
        start_offset = spec.start_offset_hours + (day_index - 1) * spec.day_hours
        end_offset = start_offset + spec.day_hours
        generated = WindowSpec(
            window_id=f"{spec.series_id}_{day_index:02d}",
            mode=mode,
            start_offset_hours=start_offset,
            end_offset_hours=end_offset,
            description=f"{spec.description} D{day_index}",
        )
        bounds = resolve_bounds(generated, anchors)
        result.append(
            replace(
                bounds,
                family_id=spec.series_id,
                parent_window_id=spec.series_id,
                day_index=day_index,
            )
        )
    return result


# 规划全部 Daily 系列（CGM_DAY、POST_DISCHARGE_DAY 等）
def plan_daily_windows(
    daily_specs: tuple[DailySeriesSpec, ...], anchors: Anchors
) -> list[WindowBounds]:
    result: list[WindowBounds] = []
    for spec in daily_specs:
        result.extend(expand_daily_series(spec, anchors))
    return result
