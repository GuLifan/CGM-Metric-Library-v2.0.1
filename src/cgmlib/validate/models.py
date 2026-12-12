# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/models.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验与数据转换阶段的数据模型。

"""
    本阶段跨模块传递的数据模型：
        - RequestRow：request list 的一行（含规范化字段与行级判定）；
        - CgmCheckResult：单个 CGM CSV 的检查结果与可写 Parquet 的数据；
        - RowOutcome：request 行 + CGM 检查 + Parquet 路径的最终结果。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class RequestRow:
    """request list 的一行；usable=True 才进入 CGM 文件检查。"""

    row_number: int
    patient_id: str = ""
    admission_time: str = ""      # 已归一化为 YYYY-MM-DD HH:MM:SS
    discharge_time: str = ""      # 已归一化为 YYYY-MM-DD HH:MM:SS
    pump_start_time: str = ""     # 空字符串表示无泵数据
    pump_end_time: str = ""
    file_relative_path: str = ""  # POSIX 相对路径（相对 data_root）
    source_path: Path | None = None
    status: str = ""
    severity: str = ""
    message: str = ""
    usable: bool = False


@dataclass
class CgmCheckResult:
    """单个 CGM CSV 的检查结果；valid=True 才允许写 Parquet。"""

    status: str
    valid: bool
    message: str
    retainable: bool = False
    hard_errors: int = 0
    soft_errors: int = 0
    rows_total: int = 0
    rows_valid: int = 0
    blank_lines: int = 0
    field_count_errors: int = 0
    empty_values: int = 0
    invalid_timestamps: int = 0
    invalid_values: int = 0
    illegal_chars: int = 0
    non_monotonic: int = 0
    bad_intervals: int = 0
    interval_min_s: float | None = None
    interval_max_s: float | None = None
    first_timestamp: str = ""
    last_timestamp: str = ""
    examples: list[str] = field(default_factory=list)
    timestamps: tuple[datetime, ...] = ()
    values: tuple[float, ...] = ()


@dataclass
class RowOutcome:
    """request 行的最终处理结果。"""

    request: RequestRow
    cgm: CgmCheckResult | None
    p_file_relative_path: str | None
    status: str
    severity: str
    message: str
    usable: bool = False
