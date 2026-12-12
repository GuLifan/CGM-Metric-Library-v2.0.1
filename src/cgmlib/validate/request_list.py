# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/request_list.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: request list 读取、结构校验与逐行字段合法性校验。

"""
    request list 校验规则：
        1) 文件必须存在；路径不在 data_root 下只记 WARNING；
        2) 文件名必须以 RL_ 开头（否则 ERROR 终止）；
        3) 文件名/内容包含中文只记 WARNING；
        4) 第一列必须是 patient_id（否则 ERROR 终止）；
        5) 必须包含 patient_id/admission_time/discharge_time/file_relative_path；
           缺少必需列或字段为空：WARNING 并跳过该行；
        6) pump_start_time / pump_end_time 可选；缺列时提醒，值允许为空；
        7) 检查控制字符、路径穿越、绝对路径、公式注入等；
        8) 同一 file_relative_path 重复：ERROR，保留首行并跳过后续行。
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import datetime
from pathlib import Path, PurePosixPath

from ..core.errors import FileProcessError
from ..core.quality import QcCollector
from . import rules as R
from .config import ValidateConfig
from .models import RequestRow


# 判断文本是否包含中文字符
def contains_cjk(text: str) -> bool:
    return bool(R.CJK_RE.search(text))


# 按配置的编码列表解码文件；全部失败返回 None
def decode_bytes(raw: bytes, encodings: tuple[str, ...]) -> tuple[str | None, str | None]:
    for encoding in encodings:
        try:
            return raw.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return None, None


# 把 request list 时间归一化为 YYYY-MM-DD HH:MM:SS；无法解析返回 None
def normalize_request_time(value: str) -> str | None:
    match = R.REQUEST_TIME_RE.fullmatch((value or "").strip())
    if not match:
        return None
    year, month, day, hour, minute, second = match.groups()
    try:
        if hour is None:
            # 只有日期：沿用既有规则补 12:00:00
            moment = datetime(int(year), int(month), int(day), 12, 0, 0)
        else:
            moment = datetime(
                int(year), int(month), int(day),
                int(hour), int(minute or 0), int(second or 0),
            )
    except ValueError:
        return None
    return moment.strftime("%Y-%m-%d %H:%M:%S")


# 校验并规范化 file_relative_path；返回 (相对路径, 错误原因)
def normalize_file_relative_path(
    value: str, config: ValidateConfig
) -> tuple[str | None, str | None]:
    text = (value or "").strip()
    if not text:
        return None, "file_relative_path 为空"
    if R.CONTROL_RE.search(text):
        return None, "file_relative_path 含控制字符"
    text = text.replace("\\", "/")
    if "://" in text or text.startswith("//"):
        return None, "file_relative_path 不能是 URL/网络路径"
    path = PurePosixPath(text)
    if path.is_absolute():
        return None, "file_relative_path 不能是绝对路径"
    if ".." in path.parts:
        return None, "file_relative_path 不能包含 '..'"
    if R.PATH_ILLEGAL_RE.search(text):
        return None, "file_relative_path 含非法字符"
    if path.suffix.lower() != ".csv":
        return None, "file_relative_path 必须指向 .csv 文件"
    normalized = path.as_posix()
    candidate = (config.data_root / normalized).resolve()
    if not candidate.is_relative_to(config.data_root):
        return None, "file_relative_path 越出 data_root"
    return normalized, None


# 字段是否含控制字符（含字段内换行/制表符）
def _has_control_chars(value: str) -> bool:
    return bool(R.FIELD_CONTROL_RE.search(value))


# 字段是否像 Excel/CSV 公式注入
def _has_injection_prefix(value: str) -> bool:
    stripped = value.lstrip()
    return bool(stripped) and stripped[0] in R.INJECTION_PREFIXES


# 校验一行；返回已填充的 RequestRow（无论是否 usable）
def _validate_row(
    row_number: int,
    values: dict[str, str],
    config: ValidateConfig,
    seen_paths: set[str],
    logger: logging.Logger,
) -> RequestRow:
    row = RequestRow(row_number=row_number)
    missing = [column for column in config.required_columns if not values.get(column, "").strip()]
    if missing:
        row.status = R.RL_ROW_MISSING_FIELD
        row.severity = R.SEVERITY_WARNING
        row.message = f"必需字段为空：{', '.join(missing)}"
        return row

    # 控制字符 / 注入检查（对整行所有出现字段）
    for column, value in values.items():
        if _has_control_chars(value):
            row.status = R.RL_ROW_ILLEGAL_CHAR
            row.severity = R.SEVERITY_WARNING
            row.message = f"字段 {column} 含控制字符"
            return row
        if _has_injection_prefix(value):
            row.status = R.RL_ROW_INJECTION_RISK
            row.severity = R.SEVERITY_WARNING
            row.message = f"字段 {column} 以公式注入字符开头"
            return row

    patient_id = values.get("patient_id", "").strip()
    if not R.PATIENT_ID_RE.fullmatch(patient_id):
        row.status = R.RL_ROW_INVALID_PATIENT_ID
        row.severity = R.SEVERITY_WARNING
        row.message = "patient_id 不符合编号格式（字母/数字开头，允许 . _ -）"
        return row
    row.patient_id = patient_id

    admission = normalize_request_time(values.get("admission_time", ""))
    discharge = normalize_request_time(values.get("discharge_time", ""))
    if admission is None or discharge is None:
        row.status = R.RL_ROW_INVALID_TIME
        row.severity = R.SEVERITY_WARNING
        row.message = "admission_time 或 discharge_time 不是可解析时间"
        return row
    if admission > discharge:
        row.status = R.RL_ROW_TIME_ORDER
        row.severity = R.SEVERITY_WARNING
        row.message = "admission_time 晚于 discharge_time"
        return row
    row.admission_time = admission
    row.discharge_time = discharge

    # 先规范化路径，保证后续泵时间顺序错误时报告中仍能看到文件路径
    relative_path, path_error = normalize_file_relative_path(
        values.get("file_relative_path", ""), config
    )
    if path_error is not None or relative_path is None:
        row.status = R.RL_ROW_INVALID_PATH
        row.severity = R.SEVERITY_WARNING
        row.message = path_error or "file_relative_path 非法"
        return row
    row.file_relative_path = relative_path
    row.source_path = (config.data_root / relative_path).resolve()

    pump_start_raw = values.get("pump_start_time", "").strip()
    pump_end_raw = values.get("pump_end_time", "").strip()
    pump_start = normalize_request_time(pump_start_raw) if pump_start_raw else ""
    pump_end = normalize_request_time(pump_end_raw) if pump_end_raw else ""
    if (pump_start_raw and pump_start is None) or (pump_end_raw and pump_end is None):
        row.status = R.RL_ROW_INVALID_TIME
        row.severity = R.SEVERITY_WARNING
        row.message = "pump_start_time 或 pump_end_time 不是可解析时间"
        return row
    row.pump_start_time = pump_start
    row.pump_end_time = pump_end
    pump_order_message = ""
    if pump_start and pump_end and pump_start > pump_end:
        # 泵时间倒置：保留 CGM 记录，泵时间置空；ERROR 级记录原因
        pump_order_message = (
            f"pump_start_time={pump_start} 晚于 pump_end_time={pump_end}；"
            "已置空泵时间，保留 CGM 记录（计算时跳过泵相关窗口）"
        )
        logger.error("request 行 %d %s", row_number, pump_order_message)
        row.pump_start_time = ""
        row.pump_end_time = ""

    if relative_path in seen_paths:
        row.status = R.RL_ROW_DUPLICATE_FILE_PATH
        row.severity = R.SEVERITY_ERROR
        row.message = "同一 file_relative_path 已在前一行出现；保留首行并跳过本行"
        return row
    seen_paths.add(relative_path)

    if pump_order_message:
        row.status = R.RL_ROW_PUMP_TIME_ORDER_BLANKED
        row.severity = R.SEVERITY_ERROR
        row.message = pump_order_message
    else:
        row.status = R.RL_ROW_USABLE
        row.severity = R.SEVERITY_INFO
    row.usable = True
    return row


# 读取并校验 request list；结构性致命问题抛 FileProcessError
def validate_request_list(
    config: ValidateConfig,
    logger: logging.Logger,
    qc: QcCollector,
) -> list[RequestRow]:
    path = config.request_list_path
    if not path.is_file():
        raise FileProcessError(R.RL_FILE_NOT_FOUND, f"request list 文件不存在：{path}")

    if not path.is_relative_to(config.data_root):
        message = f"request list 不在 data_root 内：{path}"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_PATH_OUTSIDE_DATA_ROOT, "severity": R.SEVERITY_WARNING, "message": message})
    if path.suffix.lower() != ".csv":
        message = f"request list 扩展名不是 .csv：{path.name}"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_FILE_NOT_CSV, "severity": R.SEVERITY_WARNING, "message": message})
    if not path.name.startswith(config.request_prefix):
        raise FileProcessError(
            R.RL_FILENAME_PREFIX_INVALID,
            f"request list 文件名必须以 {config.request_prefix!r} 开头：{path.name}",
        )
    if contains_cjk(path.name):
        message = f"request list 文件名包含中文字符：{path.name}"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_FILENAME_CHINESE, "severity": R.SEVERITY_WARNING, "message": message})

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise FileProcessError(R.RL_FILE_NOT_FOUND, f"request list 读取失败：{path}；{exc}") from exc
    text, encoding = decode_bytes(raw_bytes, config.allowed_encodings)
    if text is None or encoding is None:
        raise FileProcessError(
            R.RL_ENCODING_INVALID,
            f"request list 无法用 {config.allowed_encodings} 解码：{path}",
        )
    if contains_cjk(text):
        message = "request list 内容包含中文字符"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_CONTENT_CHINESE, "severity": R.SEVERITY_WARNING, "message": message})
    if R.CONTROL_RE.search(text):
        message = "request list 内容含控制字符"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_ROW_ILLEGAL_CHAR, "severity": R.SEVERITY_WARNING, "message": message})

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        raw_header = next(reader)
    except StopIteration:
        raise FileProcessError(R.RL_HEADER_EMPTY, "request list 为空或没有表头")
    header = [cell.strip().lstrip("\ufeff") for cell in raw_header]
    if not header:
        raise FileProcessError(R.RL_HEADER_EMPTY, "request list 表头为空")
    if header[0] != "patient_id":
        raise FileProcessError(
            R.RL_HEADER_FIRST_COLUMN,
            f"request list 第一列必须是 patient_id，当前为：{header[0]!r}",
        )
    if len(header) != len(set(header)):
        duplicate_headers = sorted({name for name in header if header.count(name) > 1})
        message = f"request list 表头存在重复列：{duplicate_headers}"
        logger.warning(message)
        qc.emit("request_list", {"status": R.RL_HEADER_DUPLICATE, "severity": R.SEVERITY_WARNING, "message": message})

    missing_required = [
        column for column in config.required_columns if column not in header
    ]
    if missing_required:
        message = f"request list 缺少必需列：{missing_required}；相关行将跳过"
        logger.warning(message)
        qc.emit(
            "request_list",
            {"status": R.RL_REQUIRED_COLUMNS_MISSING, "severity": R.SEVERITY_WARNING, "message": message},
        )
    missing_pump = [column for column in config.pump_columns if column not in header]
    if missing_pump:
        message = (
            f"request list 缺少泵列：{missing_pump}；如需胰岛素泵相关窗口计算，请补充 "
            f"{list(config.pump_columns)}（值可以为空）"
        )
        logger.warning(message)
        qc.emit(
            "request_list",
            {"status": R.RL_PUMP_COLUMNS_MISSING, "severity": R.SEVERITY_WARNING, "message": message},
        )

    rows: list[RequestRow] = []
    seen_paths: set[str] = set()
    for row_number, raw_row in enumerate(reader, start=2):
        if not raw_row or all(not str(cell).strip() for cell in raw_row):
            row = RequestRow(
                row_number=row_number,
                status=R.RL_ROW_BLANK,
                severity=R.SEVERITY_WARNING,
                message="空行",
            )
            rows.append(row)
            continue
        if len(raw_row) > len(header):
            row = RequestRow(
                row_number=row_number,
                status=R.RL_ROW_TOO_MANY_FIELDS,
                severity=R.SEVERITY_WARNING,
                message="行字段数多于表头列数",
            )
            rows.append(row)
            continue
        values = {
            name: (raw_row[index].strip() if index < len(raw_row) else "")
            for index, name in enumerate(header)
        }
        rows.append(_validate_row(row_number, values, config, seen_paths, logger))

    logger.info(
        "request list 读取完成：编码=%s，表头=%s 列，数据行=%d，可用行=%d",
        encoding, len(header), len(rows), sum(1 for row in rows if row.usable),
    )
    return rows
