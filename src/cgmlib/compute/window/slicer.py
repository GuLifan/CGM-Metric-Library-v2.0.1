# -*- coding: utf-8 -*-

# PATH: src/cgmlib/compute/window/slicer.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: 按窗口边界选择 CGM 数据行；单调快速二分，非单调线性扫描。

"""
    窗口切片：
        - 有限窗口左闭右开 [start, end)；
        - CGM_FULL 按 [首个有效正血糖时刻, T_last+5min) 范围选中全部行（select_all=False）；
        - 单调递增文件用 bisect 快速定位连续区间；
        - 非单调文件（如软错误）用线性扫描，保证不误选/不漏选；
        - 只返回行索引，不在窗口层复制时间/值数组；
        - 空窗口返回空 WindowSelection，不做丢弃或补点；覆盖/QC 留给后续层。
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import datetime

from .models import CgmSeries, WindowBounds, WindowSelection, WindowSlice


# 判断单个时间戳是否落在窗口内
def _contains(bounds: WindowBounds, moment: datetime) -> bool:
    if bounds.start is not None and moment < bounds.start:
        return False
    if bounds.end is not None:
        if bounds.end_inclusive:
            if moment > bounds.end:
                return False
        elif moment >= bounds.end:
            return False
    return True


# 按窗口边界选择行索引
def select_window(series: CgmSeries, bounds: WindowBounds) -> WindowSelection:
    if bounds.skipped or len(series) == 0:
        return WindowSelection()
    if bounds.select_all:
        return WindowSelection(start_index=0, end_index=len(series))
    if series.is_strictly_increasing:
        timestamps = series.timestamps
        start_index = 0 if bounds.start is None else bisect_left(timestamps, bounds.start)
        if bounds.end is None:
            end_index = len(timestamps)
        elif bounds.end_inclusive:
            end_index = bisect_right(timestamps, bounds.end)
        else:
            end_index = bisect_left(timestamps, bounds.end)
        end_index = max(start_index, min(end_index, len(timestamps)))
        return WindowSelection(start_index=start_index, end_index=end_index)
    indices = tuple(
        index for index, moment in enumerate(series.timestamps) if _contains(bounds, moment)
    )
    return WindowSelection(indices=indices)


# 对一组窗口边界批量切片
def slice_windows(series: CgmSeries, bounds_list: list[WindowBounds]) -> list[WindowSlice]:
    return [
        WindowSlice(
            spec=bounds.spec,
            bounds=bounds,
            selection=select_window(series, bounds),
        )
        for bounds in bounds_list
    ]


# 取出当前窗口选中的时间与值（供指标计算使用）
def selected_arrays(
    series: CgmSeries, selection: WindowSelection
) -> tuple[tuple[datetime, ...], tuple[float, ...]]:
    if selection.indices is not None:
        timestamps = tuple(series.timestamps[index] for index in selection.indices)
        values = tuple(series.values[index] for index in selection.indices)
        return timestamps, values
    start = selection.start_index
    end = selection.end_index
    return series.timestamps[start:end], series.values[start:end]
