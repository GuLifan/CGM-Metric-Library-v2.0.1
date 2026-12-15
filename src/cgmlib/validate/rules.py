# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/rules.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验状态码、严重级别、正则与规则默认值。

"""
    合法性校验与数据转换阶段的统一规则：
        - request list 结构/行级状态码；
        - CGM CSV 文件级状态码；
        - 严重级别与默认阈值。

    修改状态码或阈值前，请同步更新 code_guide.md 与配置说明。
"""

from __future__ import annotations

import re

VERSION = "2.0.1"
REVISER = "LIFANGU"
REVISION_DATE = "2026-12-12"

# ---------------------------------------------------------------------------
# 严重级别
# ---------------------------------------------------------------------------
SEVERITY_INFO = "INFO"
SEVERITY_WARNING = "WARNING"
SEVERITY_ERROR = "ERROR"

# ---------------------------------------------------------------------------
# request list 结构性状态
# ---------------------------------------------------------------------------
RL_FILE_NOT_FOUND = "RL_FILE_NOT_FOUND"
RL_FILE_NOT_CSV = "RL_FILE_NOT_CSV"
RL_PATH_OUTSIDE_DATA_ROOT = "RL_PATH_OUTSIDE_DATA_ROOT"
RL_FILENAME_PREFIX_INVALID = "RL_FILENAME_PREFIX_INVALID"
RL_FILENAME_CHINESE = "RL_FILENAME_CHINESE"
RL_CONTENT_CHINESE = "RL_CONTENT_CHINESE"
RL_ENCODING_INVALID = "RL_ENCODING_INVALID"
RL_HEADER_EMPTY = "RL_HEADER_EMPTY"
RL_HEADER_FIRST_COLUMN = "RL_HEADER_FIRST_COLUMN"
RL_REQUIRED_COLUMNS_MISSING = "RL_REQUIRED_COLUMNS_MISSING"
RL_PUMP_COLUMNS_MISSING = "RL_PUMP_COLUMNS_MISSING"
RL_HEADER_DUPLICATE = "RL_HEADER_DUPLICATE"

# ---------------------------------------------------------------------------
# request list 行级状态
# ---------------------------------------------------------------------------
RL_ROW_BLANK = "RL_ROW_BLANK"
RL_ROW_TOO_FEW_FIELDS = "RL_ROW_TOO_FEW_FIELDS"
RL_ROW_TOO_MANY_FIELDS = "RL_ROW_TOO_MANY_FIELDS"
RL_ROW_MISSING_FIELD = "RL_ROW_MISSING_FIELD"
RL_ROW_INVALID_PATIENT_ID = "RL_ROW_INVALID_PATIENT_ID"
RL_ROW_ILLEGAL_CHAR = "RL_ROW_ILLEGAL_CHAR"
RL_ROW_INJECTION_RISK = "RL_ROW_INJECTION_RISK"
RL_ROW_INVALID_TIME = "RL_ROW_INVALID_TIME"
RL_ROW_TIME_ORDER = "RL_ROW_TIME_ORDER"
RL_ROW_PUMP_TIME_ORDER_BLANKED = "RL_ROW_PUMP_TIME_ORDER_BLANKED"
RL_ROW_INVALID_PATH = "RL_ROW_INVALID_PATH"
RL_ROW_DUPLICATE_FILE_PATH = "RL_ROW_DUPLICATE_FILE_PATH"
RL_ROW_USABLE = "RL_ROW_USABLE"

# ---------------------------------------------------------------------------
# CGM 文件级状态
# ---------------------------------------------------------------------------
CG_OK = "CG_OK"
CG_FILE_NOT_FOUND = "CG_FILE_NOT_FOUND"
CG_READ_ERROR = "CG_READ_ERROR"
CG_ENCODING_INVALID = "CG_ENCODING_INVALID"
CG_EMPTY = "CG_EMPTY"
CG_HEADER_INVALID = "CG_HEADER_INVALID"
CG_TOO_FEW_ROWS = "CG_TOO_FEW_ROWS"
CG_ROW_FIELD_COUNT = "CG_ROW_FIELD_COUNT"
CG_BLANK_LINE = "CG_BLANK_LINE"
CG_EMPTY_VALUE = "CG_EMPTY_VALUE"
CG_TIMESTAMP_INVALID = "CG_TIMESTAMP_INVALID"
CG_VALUE_INVALID = "CG_VALUE_INVALID"
CG_ILLEGAL_CHAR = "CG_ILLEGAL_CHAR"
CG_NON_MONOTONIC = "CG_NON_MONOTONIC"
CG_BAD_INTERVAL = "CG_BAD_INTERVAL"
# clean 5min 兜底：5 分钟槽内 >5 个不同时间戳；对应 CML2.0.0 的 ERROR05（1min 过满槽）
CG_OVERFULL_SLOT = "CG_OVERFULL_SLOT"
CG_CONVERT_FAILED = "CG_CONVERT_FAILED"

# 软错误：仍可安全转 Parquet / 入索引，但必须报 ERROR 并写专门 QC
SOFT_CGM_STATUSES: frozenset[str] = frozenset({CG_BAD_INTERVAL, CG_NON_MONOTONIC})

# ---------------------------------------------------------------------------
# 其他
# ---------------------------------------------------------------------------
PARQUET_WRITE_FAILED = "PARQUET_WRITE_FAILED"
NO_USABLE_ROWS = "NO_USABLE_ROWS"

# ---------------------------------------------------------------------------
# 默认规则
# ---------------------------------------------------------------------------
DEFAULT_REQUEST_PREFIX = "RL_"
DEFAULT_REQUIRED_COLUMNS: tuple[str, ...] = (
    "patient_id",
    "admission_time",
    "discharge_time",
    "file_relative_path",
)
DEFAULT_PUMP_COLUMNS: tuple[str, ...] = ("pump_start_time", "pump_end_time")
DEFAULT_TIME_COLUMNS: tuple[str, ...] = (
    "admission_time",
    "discharge_time",
    "pump_start_time",
    "pump_end_time",
)
DEFAULT_ALLOWED_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-8", "gb18030")
DEFAULT_CGM_HEADER: tuple[str, str] = ("timestamp", "value")
DEFAULT_CADENCE_SECONDS = 300
DEFAULT_CADENCE_TOLERANCE_SECONDS = 3
DEFAULT_MIN_ROWS = 5
DEFAULT_PARQUET_COMPRESSION = "snappy"

# ---------------------------------------------------------------------------
# 正则
# ---------------------------------------------------------------------------
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
# 控制字符（不含制表符、换行；request list/CGM 字段内均不应出现）
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# 单字段控制字符：额外禁止制表符/换行/回车（防止字段内换行、表格注入）
FIELD_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
# 住院号/编号：字母或数字开头，允许 . _ -
PATIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
# request list 时间：支持 / 或 -、空格或 T、可选时分秒
REQUEST_TIME_RE = re.compile(
    r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$"
)
# CGM cleaned CSV 时间：严格 5 分钟清洗输出格式
CGM_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
# 数值：整数/小数，禁止 nan/inf 文本
CGM_VALUE_RE = re.compile(r"^-?(?:\d+(?:\.\d+)?|\.\d+)$")
# Windows/路径保留字符；路径不允许绝对、URL、盘符或通配
PATH_ILLEGAL_RE = re.compile(r'[<>:"|?*]')
# 公式注入常见起始字符（= + - @）；request list 字段中不允许
INJECTION_PREFIXES = ("=", "+", "-", "@")
