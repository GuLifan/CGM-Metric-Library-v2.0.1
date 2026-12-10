# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/timebase.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 时间/数值解析、格式化与设备时钟异常检测。

"""
    时间/数值解析、输出格式化、有效行统计与设备时钟异常检测。
    所有时间统一为本地 naive datetime（北京墙钟，无时区后缀）。
"""

from __future__ import annotations

import math
from datetime import datetime

from . import constants as C
from .models import ClockReport, ParsedSeries


# 解析单个时间值：支持 datetime 对象、常见时间字符串；无法解析返回 None
def parse_timestamp(value: object) -> datetime | None:
    # calamine 对真正的日期时间单元格可能直接返回 datetime 对象
    if isinstance(value, datetime):
        return value
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # 旧表数据存在 "2024/6/28 15:05" 这类斜杠格式，统一替换后再按标准格式解析
    normalized = text.replace("/", "-")
    for fmt in C.TIME_FORMATS:
        try:
            return datetime.strptime(normalized, fmt)
        except ValueError:
            continue
    return None


# 解析单个血糖数值：支持 int/float 与数字字符串；空、NaN、inf 均视为不可解析
def parse_value(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        if value is None:
            return None
        text = str(value).strip().replace(" ", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    if not math.isfinite(number):
        return None
    return number


# 逐行解析两列原始数据；返回与源行数等长的序列（不可解析处为 None）
def parse_series(rows: tuple[tuple[object, object], ...]) -> ParsedSeries:
    timestamps: list[datetime | None] = []
    values: list[float | None] = []
    for raw_time, raw_value in rows:
        timestamps.append(parse_timestamp(raw_time))
        values.append(parse_value(raw_value))
    return ParsedSeries(tuple(timestamps), tuple(values))


# 统计有效数据行：时间可解析且数值可解析（0 也算有效行，见 SPEC 4）
def count_valid_rows(parsed: ParsedSeries) -> int:
    return sum(
        1
        for timestamp, value in zip(parsed.timestamps, parsed.values)
        if timestamp is not None and value is not None
    )


# 按 SPEC 3.3 输出时间字符串：YYYY-MM-DD HH:MM:SS
def format_timestamp(value: datetime) -> str:
    return value.strftime(C.OUTPUT_TIME_FORMAT)


# 按 SPEC 3.3 输出数值字符串：固定 1 位小数（可通过 yaml 调整小数位数）
def format_value(value: float, decimals: int = C.DEFAULT_VALUE_DECIMALS) -> str:
    return f"{value:.{decimals}f}"


# 检测时间轴异常：回退、间隔突变、秒值变化；返回统计供日志与重建判断
def detect_clock_anomalies(timestamps: tuple[datetime | None, ...], expected_interval_s: float) -> ClockReport:
    negative_steps = 0
    irregular_steps = 0
    seconds_changes = 0
    plausible_diffs: list[float] = []
    previous: datetime | None = None
    for current in timestamps:
        if current is None:
            # 不可解析行不参与相邻间隔统计（它们会被当作无效行丢弃）
            continue
        if previous is not None:
            diff = (current - previous).total_seconds()
            if diff < 0:
                negative_steps += 1
            elif abs(diff - expected_interval_s) > C.CLOCK_STEP_TOLERANCE_S:
                irregular_steps += 1
            # 秒值变化说明设备时钟被调整过；与间隔异常一起作为"时钟跳变"证据
            if current.second != previous.second:
                seconds_changes += 1
            if C.PLAUSIBLE_INTERVAL_RANGE[0] <= diff <= C.PLAUSIBLE_INTERVAL_RANGE[1] and diff != 0:
                plausible_diffs.append(diff)
        previous = current
    median_interval = None
    if plausible_diffs:
        ordered = sorted(plausible_diffs)
        middle = len(ordered) // 2
        median_interval = (
            ordered[middle]
            if len(ordered) % 2 == 1
            else (ordered[middle - 1] + ordered[middle]) / 2.0
        )
    has_anomaly = negative_steps > 0 or irregular_steps > 0 or seconds_changes > 0
    return ClockReport(
        negative_steps=negative_steps,
        irregular_steps=irregular_steps,
        seconds_changes=seconds_changes,
        median_interval_s=median_interval,
        has_anomaly=has_anomaly,
    )
