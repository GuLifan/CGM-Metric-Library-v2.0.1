# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/constants.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 全局常量、状态码、表头别名与规则阈值。

"""
    全局常量、状态码、表头别名与规则默认阈值。
    修改阈值或状态码前，请同步更新 code_guide.md 与相关说明。
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 版本与修订信息（与每个文件头、README、SPEC 保持一致）
# ---------------------------------------------------------------------------
VERSION = "2.0.1"
REVISER = "LIFANGU"
REVISION_DATE = "2026-12-08"

# ---------------------------------------------------------------------------
# 输出契约
# ---------------------------------------------------------------------------
# 输出 CSV 固定表头（SPEC 3.3）
OUTPUT_HEADER: tuple[str, str] = ("timestamp", "value")
# 时间输出格式（SPEC 3.3 示例：2025-03-28 22:25:37）
OUTPUT_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
# 数值默认保留 1 位小数（SPEC 3.3 示例：17.0）
DEFAULT_VALUE_DECIMALS = 1

# ---------------------------------------------------------------------------
# 表头别名（全部转小写并去掉首尾空白后比较）
# ---------------------------------------------------------------------------
# 时间列可能出现的表头：t / timestamp / 日期时间(时分秒) 等
TIME_HEADER_ALIASES: frozenset[str] = frozenset(
    {
        "t",
        "time",
        "timestamp",
        "日期时间",
        "日期时间(时分秒)",
        "日期时间（时分秒）",
        "时间",
    }
)
# 数值列可能出现的表头：v / value / glucose / 血糖值 等
VALUE_HEADER_ALIASES: frozenset[str] = frozenset(
    {"v", "value", "glucose", "血糖值", "血糖"}
)
# 非 CGM 文件（映射表、患者表等）的典型表头；出现即跳过并记 SKIPPED_NON_CGM
AUXILIARY_HEADER_ALIASES: frozenset[str] = frozenset(
    {"住院号", "序号", "探头编号", "一次性探头编号", "领取日期", "手机号", "电话号码", "患者科室"}
)

# ---------------------------------------------------------------------------
# 时间解析
# ---------------------------------------------------------------------------
# 支持的时间字符串格式；解析时统一把 "/" 换成 "-" 后再尝试
TIME_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
)
# CSV 读取时依次尝试的编码（旧设备导出存在 BOM/GB18030）
CSV_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "gb18030", "utf-8")

# ---------------------------------------------------------------------------
# 规则默认值（yaml 高级参数未填写时使用）
# ---------------------------------------------------------------------------
DEFAULT_VALID_ROW_MIN = 5                # 有效数据行下限，低于该值丢弃文件
DEFAULT_PHASE_MIN_CONCENTRATION = 0.95   # 1 分钟文件报告相位最小集中度
DEFAULT_MULTI_VALUE_MAX_RATIO = 0.01     # 多值块比例上限
DEFAULT_MULTI_VALUE_POLICY = "discard"   # discard：超阈值丢弃文件；keep：保留并告警
DEFAULT_CLOCK_POLICY = "reconstruct"     # reconstruct：名义时间轴重建；keep_raw：保留原始时间戳
DEFAULT_MAX_WORKERS = 8                  # 默认并行进程数；0 表示按 CPU 自动

# ---------------------------------------------------------------------------
# 节奏判定
# ---------------------------------------------------------------------------
FIVE_MINUTE_SECONDS = 300.0   # 5 分钟设备报告间隔
ONE_MINUTE_SECONDS = 60.0     # 1 分钟导出行间隔
CADENCE_TOLERANCE_S = 2.0     # 中位间隔允许的偏差（秒）
# 计算中位间隔时，只统计落在该范围内的相邻时间差（排除时钟跳变造成的极端值）
PLAUSIBLE_INTERVAL_RANGE: tuple[float, float] = (-600.0, 600.0)
# 是否视为时钟异常：相邻间隔偏离标称值的阈值（秒）
CLOCK_STEP_TOLERANCE_S = 30.0

# ---------------------------------------------------------------------------
# 文件级状态码（日志、汇总、测试统一引用）
# ---------------------------------------------------------------------------
STATUS_5MIN_KEPT = "5MIN_KEPT"                               # 5 分钟文件直接保留
STATUS_1MIN_SPIKE = "1MIN_SPIKE_NORMALIZED"                  # 1 分钟 SPIKE 归一化
STATUS_1MIN_HOLD = "1MIN_HOLD_NORMALIZED"                    # 1 分钟 HOLD 归一化
STATUS_SKIPPED_NON_CGM = "SKIPPED_NON_CGM"                   # 非 CGM 文件跳过
STATUS_DISCARDED_TOO_FEW = "DISCARDED_TOO_FEW_VALID_ROWS"    # 有效行不足
STATUS_DISCARDED_EMPTY = "DISCARDED_EMPTY"                   # 空文件/只有表头
STATUS_DISCARDED_HEADER = "DISCARDED_UNKNOWN_HEADER"         # 表头无法识别
STATUS_DISCARDED_READ = "DISCARDED_READ_ERROR"               # 文件读取失败
STATUS_DISCARDED_CADENCE = "DISCARDED_CADENCE_OTHER"         # 非 5/1 分钟
STATUS_DISCARDED_ALL_ZERO = "DISCARDED_ALL_ZERO_GLUCOSE"     # 血糖值全为 0（无正读数）
STATUS_DISCARDED_NO_GLUCOSE = "DISCARDED_NO_VALID_GLUCOSE"   # 无任何可解析血糖值
STATUS_DISCARDED_PHASE = "DISCARDED_PHASE_AMBIGUOUS"         # 相位集中度不足
STATUS_DISCARDED_MULTI = "DISCARDED_MULTI_VALUE_BLOCKS"      # 多值块超阈值
STATUS_DISCARDED_UNEXPECTED = "DISCARDED_UNEXPECTED_ERROR"   # 未预期异常

# 认为"已成功产出文件"的状态集合（用于汇总统计）
SUCCESS_STATUSES: frozenset[str] = frozenset(
    {STATUS_5MIN_KEPT, STATUS_1MIN_SPIKE, STATUS_1MIN_HOLD}
)
# 认为"丢弃/失败"的状态集合（用于汇总统计）
DISCARDED_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_DISCARDED_TOO_FEW,
        STATUS_DISCARDED_EMPTY,
        STATUS_DISCARDED_HEADER,
        STATUS_DISCARDED_READ,
        STATUS_DISCARDED_CADENCE,
        STATUS_DISCARDED_ALL_ZERO,
        STATUS_DISCARDED_NO_GLUCOSE,
        STATUS_DISCARDED_PHASE,
        STATUS_DISCARDED_MULTI,
        STATUS_DISCARDED_UNEXPECTED,
    }
)

# ---------------------------------------------------------------------------
# 文件发现
# ---------------------------------------------------------------------------
SUPPORTED_SUFFIXES: frozenset[str] = frozenset({".xlsx", ".xls", ".csv"})
# 输出文件后缀（用于识别并跳过历史输出，防止二次处理）
CLEANED_SUFFIX = "_CLEANED.csv"
# Office 打开文件时的临时文件前缀
OFFICE_TEMP_PREFIX = "~$"
