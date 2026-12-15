# -*- coding: utf-8 -*-

# PATH: src/cgmlib/compute/window/models.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: 时间窗口数据模型：锚点、窗口定义、窗口边界、选中结果。

"""
    核心计算 window 层的数据模型：
        - IndexRecord：SQLite 六列索引的一行；
        - CgmSeries：一个 Parquet 文件的时间/值序列（只读一次）；
        - Anchors：由 SQLite 与 CGM 首个有效正血糖/末行解析出的时间锚点；
        - WindowSpec：配置中的窗口定义（MODE + 偏移参数）；
        - WindowBounds：某患者某窗口解析后的时间边界；
        - WindowSelection / WindowSlice：窗口选中的行索引结果；
        - DailySeriesSpec：Daily 窗口族（CGM_DAY / POST_DISCHARGE_DAY）定义。

    边界约定（2026-12-15 裁定）：
        - 有限窗口为左闭右开 [start, end)；
        - CGM 锚点 = 首个有效正血糖时刻；记录末界 = 最后一行 + 5min（旧末组支持终点）；
        - CGM_FULL = [首个有效正血糖时刻, 记录末界)，按时间范围选中全部行；
        - 无界窗口单侧开放：(-∞, end) 或 [start, +∞)；
        - 覆盖/部分覆盖等 QC 不在 window 层实现，见 QC 规则文档。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

# 旧 CML2.0.0 末组支持终点：最后一行时间戳 + 5 分钟（5 分钟设备一槽）
RECORD_SLOT_SUPPORT = timedelta(minutes=5)


class WindowDataError(Exception):
    """window 层输入数据错误（索引/Parquet/锚点不可用）。"""


@dataclass(frozen=True)
class IndexRecord:
    """SQLite cgm_index 的一行（只使用六列业务字段）。"""

    patient_id: str
    admission_time: str
    discharge_time: str
    pump_start_time: str
    pump_end_time: str
    p_file_relative_path: str


@dataclass(frozen=True)
class CgmSeries:
    """一个 CGM Parquet 的时间与值序列；每个文件只加载一次。"""

    timestamps: tuple[datetime, ...]
    values: tuple[float, ...]
    is_strictly_increasing: bool

    @property
    def first_timestamp(self) -> datetime:
        """文件第一行时间戳（保留原始顺序语义）。"""
        return self.timestamps[0]

    @property
    def last_timestamp(self) -> datetime:
        """文件最后一行时间戳。"""
        return self.timestamps[-1]

    @property
    def first_valid_positive_timestamp(self) -> datetime | None:
        """首个有效正血糖（value>0 且有限）的时间戳；没有则返回 None。"""
        for moment, value in zip(self.timestamps, self.values, strict=True):
            if math.isfinite(value) and value > 0:
                return moment
        return None

    @property
    def record_end_exclusive(self) -> datetime:
        """记录末界：最后一行时间戳 + 5 分钟（旧末组支持终点）。"""
        return self.last_timestamp + RECORD_SLOT_SUPPORT

    def __len__(self) -> int:
        return len(self.timestamps)


@dataclass(frozen=True)
class Anchors:
    """一个索引行的全部时间锚点。"""

    patient_id: str
    p_file_relative_path: str
    cgm_first: datetime        # 首个有效正血糖时间（不是首行时间）
    cgm_last: datetime         # 文件最后一行时间
    cgm_record_end: datetime   # 最后一行 + 5min（旧末组支持终点）
    admission: datetime
    discharge: datetime
    pump_start: datetime | None
    pump_end: datetime | None


@dataclass(frozen=True)
class WindowSpec:
    """一个窗口的配置定义；具体时长/偏移只由配置决定。"""

    window_id: str
    mode: str
    start_offset_hours: float | None = None
    end_offset_hours: float | None = None
    description: str = ""


@dataclass(frozen=True)
class WindowBounds:
    """某条索引记录某窗口解析后的时间边界与状态。"""

    spec: WindowSpec
    start: datetime | None
    end: datetime | None
    end_inclusive: bool = False
    select_all: bool = False
    requested_hours: float | None = None
    skipped: bool = False
    skip_reason: str = ""
    # Daily 系列元数据（静态窗口为空）
    family_id: str = ""
    parent_window_id: str = ""
    day_index: int | None = None


@dataclass(frozen=True)
class DailySeriesSpec:
    """Daily 窗口族定义（固定或动态 24h 序列）。"""

    series_id: str
    anchor: str                     # cgm_first / discharge
    start_offset_hours: float = 0.0
    day_hours: float = 24.0
    count: int | None = None        # 固定天数；None 时按 min_count + 记录末界动态
    min_count: int = 7
    extend_to_record_end: bool = False
    description: str = ""


@dataclass(frozen=True)
class WindowSelection:
    """窗口选中的行；单调序列用连续区间，非单调序列用离散索引。"""

    start_index: int = 0
    end_index: int = 0
    indices: tuple[int, ...] | None = None

    @property
    def is_empty(self) -> bool:
        return self.count == 0

    @property
    def count(self) -> int:
        if self.indices is not None:
            return len(self.indices)
        return max(0, self.end_index - self.start_index)

    def iter_indices(self):
        if self.indices is not None:
            yield from self.indices
        else:
            yield from range(self.start_index, self.end_index)


@dataclass(frozen=True)
class WindowSlice:
    """某条索引记录某窗口的最终切片结果。"""

    spec: WindowSpec
    bounds: WindowBounds
    selection: WindowSelection

    @property
    def window_id(self) -> str:
        return self.spec.window_id

    @property
    def n_points(self) -> int:
        return self.selection.count
