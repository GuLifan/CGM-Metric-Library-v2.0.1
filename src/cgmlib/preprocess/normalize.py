# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/normalize.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 5 分钟直通与 1 分钟→5 分钟报告序列归一化。

"""
    5 分钟直通与 1 分钟→5 分钟报告序列归一化（含名义时间轴重建）。
    核心不变量：不平均、不插值、0 保留为 0.0。
"""

from __future__ import annotations

from datetime import timedelta

from . import constants as C
from ..core.errors import FileProcessError
from .models import BuiltSeries, ParsedSeries, PhaseResult
from .timebase import detect_clock_anomalies


# 5 分钟文件直接保留：剔除时间或数值不可解析的行，其余原样输出
def build_five_minute_series(parsed: ParsedSeries, valid_row_min: int) -> BuiltSeries:
    timestamps = []
    values = []
    for timestamp, value in zip(parsed.timestamps, parsed.values):
        # 只有时间和数值都解析成功的行才输出；不可解析行在日志中体现为"有效行减少"
        if timestamp is None or value is None:
            continue
        timestamps.append(timestamp)
        values.append(value)
    if len(timestamps) < valid_row_min:
        raise FileProcessError(
            C.STATUS_DISCARDED_TOO_FEW,
            f"有效数据行只有 {len(timestamps)} 行，低于下限 {valid_row_min} 行",
        )
    clock_report = detect_clock_anomalies(tuple(timestamps), C.FIVE_MINUTE_SECONDS)
    anomaly_count = (
        clock_report.negative_steps + clock_report.irregular_steps + clock_report.seconds_changes
    )
    return BuiltSeries(
        timestamps=tuple(timestamps),
        values=tuple(values),
        style="5MIN_DIRECT",
        phase_index=None,
        trimmed_leading=0,
        trimmed_trailing=0,
        multi_value_blocks=0,
        clock_reconstructed=False,
        clock_max_offset_s=0.0,
        clock_anomalies=anomaly_count,
    )


# 统计 1 分钟文件里"块内出现多个不同正读数"的报告行数量（正常应为 0）
def _count_multi_value_blocks(values: tuple[float | None, ...], report_indices: list[int]) -> int:
    multi_count = 0
    total = len(values)
    for report_index in report_indices:
        block_values = {
            round(values[index], 6)
            for index in range(report_index, min(report_index + 5, total))
            if values[index] is not None and values[index] > 0
        }
        if len(block_values) > 1:
            multi_count += 1
    return multi_count


# 1 分钟文件归一化：按行索引相位提取报告行，必要时重建名义时间轴
def build_one_minute_normalized(
    parsed: ParsedSeries,
    phase: PhaseResult,
    *,
    clock_policy: str,
    multi_value_max_ratio: float,
    multi_value_policy: str,
) -> BuiltSeries:
    values = parsed.values
    timestamps = parsed.timestamps
    total = len(values)
    # 报告行：行索引满足 i % 5 == phase 的行（探头每 5 行报告一次）
    report_indices = list(range(phase.phase_index, total, 5))
    if not report_indices:
        raise FileProcessError(
            C.STATUS_DISCARDED_TOO_FEW, "报告相位超出文件范围，无法提取任何报告行"
        )

    # 多值块检查：正常 SPIKE/HOLD 导出每块只有一个不同正读数；
    # 出现多个说明可能不是 5 分钟报告导出（例如真 1 分钟数据）或相位判断有误。
    multi_blocks = _count_multi_value_blocks(values, report_indices)
    multi_ratio = multi_blocks / len(report_indices)
    if multi_ratio > multi_value_max_ratio:
        if multi_value_policy == "discard":
            raise FileProcessError(
                C.STATUS_DISCARDED_MULTI,
                f"块内多值比例 {multi_ratio:.4f} 超过阈值 {multi_value_max_ratio}，按策略丢弃",
            )
        # keep 策略：保留报告行，但由上层把 WARN 写入日志

    # 首尾残缺块裁剪：相位之前的预热/残缺行、最后一个报告行之后的行都不输出
    trimmed_leading = phase.phase_index
    trimmed_trailing = total - 1 - report_indices[-1]

    raw_report_timestamps = [timestamps[index] for index in report_indices]
    report_values = [values[index] for index in report_indices]

    # 报告行时间戳理论上可解析（相位由正读数/变化行得出），但仍做保护
    if any(timestamp is None for timestamp in raw_report_timestamps):
        raise FileProcessError(
            C.STATUS_DISCARDED_READ, "报告行存在不可解析的时间戳，无法生成输出时间轴"
        )
    raw_timestamps = [timestamp for timestamp in raw_report_timestamps if timestamp is not None]

    # 时钟异常检测：用整份 1 分钟序列（60 s 标称）判断设备时钟是否被调整
    clock_report = detect_clock_anomalies(timestamps, C.ONE_MINUTE_SECONDS)
    anomaly_count = (
        clock_report.negative_steps + clock_report.irregular_steps + clock_report.seconds_changes
    )
    clock_reconstructed = False
    clock_max_offset = 0.0
    if clock_report.has_anomaly and clock_policy == "reconstruct":
        # 名义时间轴：首个报告时刻 + k × 300 s，消除设备时钟回退/跳变造成的不单调
        first = raw_timestamps[0]
        nominal = [first + timedelta(seconds=300 * offset) for offset in range(len(raw_timestamps))]
        offsets = [
            abs((raw - nominal_value).total_seconds())
            for raw, nominal_value in zip(raw_timestamps, nominal)
        ]
        clock_max_offset = max(offsets) if offsets else 0.0
        output_timestamps = nominal
        clock_reconstructed = True
    else:
        # 未检测到异常或策略为 keep_raw：保留报告行原始时间戳
        output_timestamps = raw_timestamps

    return BuiltSeries(
        timestamps=tuple(output_timestamps),
        values=tuple(report_values),
        style=phase.style,
        phase_index=phase.phase_index,
        trimmed_leading=trimmed_leading,
        trimmed_trailing=trimmed_trailing,
        multi_value_blocks=multi_blocks,
        clock_reconstructed=clock_reconstructed,
        clock_max_offset_s=clock_max_offset,
        clock_anomalies=anomaly_count,
    )
