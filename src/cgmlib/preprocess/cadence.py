# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/cadence.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 采样节奏判定：5 分钟 / 1 分钟 / 其它。

"""
    采样节奏判定：相邻时间差中位数约 300 秒为 5 分钟、约 60 秒为 1 分钟，其它丢弃。
    判定结果决定文件走“直接保留”还是“1 分钟归一化”。
"""

from __future__ import annotations

from . import constants as C
from .models import CadenceResult


# 计算"可信相邻间隔"中位数并判定节奏；样本太少时判定为 OTHER
def detect_cadence(timestamps: tuple[object, ...]) -> CadenceResult:
    diffs: list[float] = []
    previous = None
    for current in timestamps:
        if current is None:
            continue
        if previous is not None:
            diff = (current - previous).total_seconds()
            # 只统计合理范围内的正向间隔：时钟回退/极端跳变不应影响节奏判断
            if diff > 0 and C.PLAUSIBLE_INTERVAL_RANGE[0] <= diff <= C.PLAUSIBLE_INTERVAL_RANGE[1]:
                diffs.append(diff)
        previous = current
    if len(diffs) < 3:
        return CadenceResult(cadence="OTHER", median_interval_s=None, sample_count=len(diffs))
    ordered = sorted(diffs)
    middle = len(ordered) // 2
    median = (
        ordered[middle]
        if len(ordered) % 2 == 1
        else (ordered[middle - 1] + ordered[middle]) / 2.0
    )
    if abs(median - C.FIVE_MINUTE_SECONDS) <= C.CADENCE_TOLERANCE_S:
        cadence = "5MIN"
    elif abs(median - C.ONE_MINUTE_SECONDS) <= C.CADENCE_TOLERANCE_S:
        cadence = "1MIN"
    else:
        cadence = "OTHER"
    return CadenceResult(cadence=cadence, median_interval_s=median, sample_count=len(diffs))
