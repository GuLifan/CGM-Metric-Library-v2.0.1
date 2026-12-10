# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/models.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 跨模块传递的不可变数据类。

"""
    跨模块传递的不可变数据类：原始表、解析序列、时钟统计、节奏、相位、
    输出序列、单文件结果与批次汇总。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class RawTable:
    """读取器输出：两条原始列 + 来源格式 + 是否非 CGM 文件。"""

    source_format: str                  # 'xlsx-calamine' / 'xlsx-openpyxl' / 'csv'
    header: tuple[str, ...]             # 识别到的表头（用于日志）
    rows: tuple[tuple[object, object], ...]  # 仅保留前两列（时间列、数值列）
    is_auxiliary: bool = False          # True 表示映射表/患者表等非 CGM 文件
    note: str = ""                      # 表头识别备注（写日志）


@dataclass(frozen=True)
class ParsedSeries:
    """逐行解析结果；长度与源数据行数一致，不可解析处为 None。"""

    timestamps: tuple[datetime | None, ...]
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class ClockReport:
    """时间轴异常统计（用于日志与是否重建名义时间轴的判断）。"""

    negative_steps: int       # 相邻时间戳回退的次数
    irregular_steps: int      # 相邻间隔偏离标称间隔超过阈值的次数
    seconds_changes: int      # 相邻时间戳秒值变化的次数
    median_interval_s: float | None  # 可信相邻间隔的中位数（秒）
    has_anomaly: bool         # 任一异常为真


@dataclass(frozen=True)
class CadenceResult:
    """采样节奏判定结果。"""

    cadence: str              # '5MIN' / '1MIN' / 'OTHER'
    median_interval_s: float | None
    sample_count: int         # 参与中位计算的相邻间隔数


@dataclass(frozen=True)
class PhaseResult:
    """1 分钟导出的风格与报告相位。"""

    style: str                # 'SPIKE' / 'HOLD'
    phase_index: int          # 报告行的 row_index % 5
    concentration: float      # 相位集中度（0~1）
    positives: int            # 正读数行数（SPIKE 证据）
    changes: int              # 值变化行数（HOLD 证据）
    zero_fraction: float      # 零值占可解析值的比例


@dataclass(frozen=True)
class BuiltSeries:
    """最终写出的序列（直通或归一化后的 5 分钟报告序列）。"""

    timestamps: tuple[datetime, ...]
    values: tuple[float | None, ...]
    style: str                    # '5MIN_DIRECT' / 'SPIKE' / 'HOLD'
    phase_index: int | None
    trimmed_leading: int          # 首部裁剪行数
    trimmed_trailing: int         # 尾部裁剪行数
    multi_value_blocks: int       # 多值块数量
    clock_reconstructed: bool     # 是否使用了名义时间轴
    clock_max_offset_s: float     # 原始与名义时间戳的最大偏差（秒）
    clock_anomalies: int          # 时钟异常计数


@dataclass(frozen=True)
class FileOutcome:
    """单文件处理结果；父进程据此写日志并汇总。"""

    relative_path: str            # 相对批次根目录的源文件路径（用于日志）
    status: str                   # constants.STATUS_* 状态码
    style: str                    # 展示用类型：5MIN_DIRECT / SPIKE / HOLD / ''
    rows_total: int               # 源数据行数（不含表头）
    rows_valid: int               # 有效数据行数
    rows_output: int              # 实际写出行数
    discarded: bool               # 是否被丢弃/失败
    message: str                  # 原因或备注
    output_relative: str | None   # 写出文件相对路径（无输出为 None）
    phase_index: int | None = None
    concentration: float | None = None
    clock_reconstructed: bool = False
    clock_anomalies: int = 0
    multi_value_blocks: int = 0
    trimmed_leading: int = 0
    trimmed_trailing: int = 0
    duration_ms: int = 0


@dataclass(frozen=True)
class BatchSummary:
    """单批次运行汇总。"""

    batch_name: str
    files_total: int
    files_output: int
    files_discarded: int
    files_skipped: int
    rows_input: int
    rows_output: int
    log_path: str
    duration_s: float
