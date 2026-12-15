# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/data_check.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 单个 CGM 已清洗 CSV 的合法性与五分钟节奏检查。

"""
    单个 CGM cleaned CSV 检查：
        - 文件存在、可读、编码合法；
        - 表头严格为 timestamp,value；
        - 每行恰好两个非空字段，无空行/空值/控制字符/非 ASCII；
        - 时间严格为 YYYY-MM-DD HH:MM:SS，严格递增；
        - 相邻时间间隔为 cadence_seconds ± tolerance（默认 300±3 秒）；
        - 有效行数不少于 min_rows。

    只要发现任何硬错误或不在 ±3 秒容差内的间隔，整份文件判为无效：
    不写 Parquet、不进入 SQLite 索引；具体计数写入 QC 与日志。
"""

from __future__ import annotations

import csv
import io
import math
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from . import rules as R
from .config import ValidateConfig
from .models import CgmCheckResult


# 按配置编码尝试解码 CGM CSV
def _decode_file(path: Path, encodings: tuple[str, ...]) -> tuple[str | None, str | None]:
    raw = path.read_bytes()
    for encoding in encodings:
        try:
            return raw.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return None, None


# 控制字符/非 ASCII 检查（CGM 的 timestamp/value 都应为 ASCII）
def _has_illegal_chars(text: str) -> bool:
    return bool(R.CONTROL_RE.search(text)) or any(ord(char) > 127 for char in text)


# 生成错误示例文本；最多保留 5 条，避免 QC 膨胀
def _add_example(examples: list[str], text: str) -> None:
    if len(examples) < 5:
        examples.append(text[:160])


# clean 5min 过满槽兜底检测：按首个时间戳起每 5 分钟分槽，统计不同时间戳数。
# 对应 CML2.0.0 的 1min 过满槽 ERROR05；clean 5min 重建后仍保留该检测。
def find_overfull_slot(
    timestamps: tuple[datetime, ...] | list[datetime],
    *,
    slot_seconds: int = 300,
    max_distinct: int = 5,
) -> dict[str, object] | None:
    unique = sorted(set(timestamps))
    if not unique:
        return None
    origin = unique[0]
    buckets: dict[int, list[datetime]] = {}
    for moment in unique:
        index = int((moment - origin).total_seconds() // slot_seconds)
        buckets.setdefault(index, []).append(moment)
    for index in sorted(buckets):
        inside = buckets[index]
        if len(inside) <= max_distinct:
            continue
        slot_start = origin + timedelta(seconds=slot_seconds * index)
        slot_end = slot_start + timedelta(seconds=slot_seconds)
        gaps = [
            (inside[position + 1] - inside[position]).total_seconds()
            for position in range(len(inside) - 1)
        ]
        intervals = [
            (unique[position + 1] - unique[position]).total_seconds()
            for position in range(len(unique) - 1)
        ]
        return {
            "slot_index": index,
            "slot_start": slot_start,
            "slot_end": slot_end,
            "distinct_count": len(inside),
            "gaps_seconds": gaps,
            "median_interval_s": statistics.median(intervals) if intervals else None,
        }
    return None


# 把过满槽详情格式化为 ERROR05 风格消息
def _format_overfull_slot(overfull: dict[str, object]) -> str:
    gaps = ", ".join(f"{seconds:g}" for seconds in overfull["gaps_seconds"])
    median = overfull["median_interval_s"]
    median_text = "NA" if median is None else f"{median:g}"
    return (
        f"ERROR05 过满槽兜底：cleaned 5min 首个过满槽 {overfull['slot_index']} "
        f"[{overfull['slot_start']:%Y-%m-%d %H:%M:%S}, "
        f"{overfull['slot_end']:%Y-%m-%d %H:%M:%S}) 有 {overfull['distinct_count']} 个不同时间戳，"
        f"槽内相邻间隔（秒）[{gaps}]，文件相邻间隔中位数 {median_text} 秒，请核查设备时钟/导出"
    )


# 检查一个 CGM CSV；返回完整检查结果（包含可写 Parquet 的数据）
def check_cgm_csv(path: Path, config: ValidateConfig) -> CgmCheckResult:
    result = CgmCheckResult(status=R.CG_OK, valid=False, message="")
    if not path.is_file():
        result.status = R.CG_FILE_NOT_FOUND
        result.message = "文件不存在"
        return result
    if path.suffix.lower() != ".csv":
        result.status = R.CG_HEADER_INVALID
        result.message = "文件不是 .csv"
        return result

    text, encoding = _decode_file(path, config.allowed_encodings)
    if text is None or encoding is None:
        result.status = R.CG_ENCODING_INVALID
        result.message = f"无法用 {config.allowed_encodings} 解码"
        return result

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        raw_header = next(reader)
    except StopIteration:
        result.status = R.CG_EMPTY
        result.message = "文件为空"
        return result
    header = tuple(cell.strip().lstrip("\ufeff") for cell in raw_header)
    if header != config.cgm_header:
        result.status = R.CG_HEADER_INVALID
        result.message = f"表头应为 {list(config.cgm_header)}，实际为 {list(header)}"
        return result

    timestamps: list[datetime] = []
    values: list[float] = []
    previous: datetime | None = None
    interval_min: float | None = None
    interval_max: float | None = None

    for row_number, raw_row in enumerate(reader, start=2):
        result.rows_total += 1
        if not raw_row or all(not str(cell).strip() for cell in raw_row):
            result.blank_lines += 1
            _add_example(result.examples, f"第 {row_number} 行：空行")
            continue
        if len(raw_row) != 2:
            result.field_count_errors += 1
            _add_example(result.examples, f"第 {row_number} 行：字段数 {len(raw_row)} != 2")
            continue
        timestamp_text = str(raw_row[0]).strip()
        value_text = str(raw_row[1]).strip()
        if not timestamp_text or not value_text:
            result.empty_values += 1
            _add_example(result.examples, f"第 {row_number} 行：空时间/空值")
            continue
        if _has_illegal_chars(timestamp_text) or _has_illegal_chars(value_text):
            result.illegal_chars += 1
            _add_example(result.examples, f"第 {row_number} 行：非法字符")
            continue
        if not R.CGM_TIMESTAMP_RE.fullmatch(timestamp_text):
            result.invalid_timestamps += 1
            _add_example(result.examples, f"第 {row_number} 行：时间格式错误 {timestamp_text!r}")
            continue
        try:
            timestamp = datetime.strptime(timestamp_text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            result.invalid_timestamps += 1
            _add_example(result.examples, f"第 {row_number} 行：时间非法 {timestamp_text!r}")
            continue
        if not R.CGM_VALUE_RE.fullmatch(value_text):
            result.invalid_values += 1
            _add_example(result.examples, f"第 {row_number} 行：数值格式错误 {value_text!r}")
            continue
        try:
            value = float(value_text)
        except ValueError:
            result.invalid_values += 1
            _add_example(result.examples, f"第 {row_number} 行：数值非法 {value_text!r}")
            continue
        if not math.isfinite(value):
            result.invalid_values += 1
            _add_example(result.examples, f"第 {row_number} 行：数值非有限值")
            continue

        if previous is not None:
            diff = (timestamp - previous).total_seconds()
            interval_min = diff if interval_min is None else min(interval_min, diff)
            interval_max = diff if interval_max is None else max(interval_max, diff)
            if diff <= 0:
                result.non_monotonic += 1
                _add_example(result.examples, f"第 {row_number} 行：时间未严格递增")
            elif abs(diff - config.cadence_seconds) > config.cadence_tolerance_seconds:
                result.bad_intervals += 1
                _add_example(
                    result.examples,
                    f"第 {row_number} 行：间隔 {diff:.0f}s 不在 "
                    f"{config.cadence_seconds}±{config.cadence_tolerance_seconds}s",
                )
        timestamps.append(timestamp)
        values.append(value)
        result.rows_valid += 1
        previous = timestamp

    result.interval_min_s = interval_min
    result.interval_max_s = interval_max
    if timestamps:
        result.first_timestamp = timestamps[0].strftime("%Y-%m-%d %H:%M:%S")
        result.last_timestamp = timestamps[-1].strftime("%Y-%m-%d %H:%M:%S")

    overfull = find_overfull_slot(timestamps)
    hard_errors = (
        result.blank_lines
        + result.field_count_errors
        + result.empty_values
        + result.invalid_timestamps
        + result.invalid_values
        + result.illegal_chars
    )
    soft_errors = result.non_monotonic + result.bad_intervals
    result.hard_errors = hard_errors + (1 if overfull is not None else 0)
    result.soft_errors = soft_errors
    rows_ok = result.rows_valid >= config.min_rows

    pieces = [
        f"有效行 {result.rows_valid}/{result.rows_total}",
        f"空行 {result.blank_lines}",
        f"字段数错误 {result.field_count_errors}",
        f"空值 {result.empty_values}",
        f"时间错误 {result.invalid_timestamps}",
        f"数值错误 {result.invalid_values}",
        f"非法字符 {result.illegal_chars}",
        f"非递增 {result.non_monotonic}",
        f"间隔异常 {result.bad_intervals}",
    ]

    # 只有节奏/顺序软错误、没有硬错误、没有过满槽：保留数据，写专门 QC
    if hard_errors == 0 and rows_ok and overfull is None:
        result.timestamps = tuple(timestamps)
        result.values = tuple(values)
        result.retainable = True
        if soft_errors == 0:
            result.status = R.CG_OK
            result.valid = True
            result.message = f"合法 5 分钟序列：{result.rows_valid} 行"
        else:
            result.status = (
                R.CG_NON_MONOTONIC if result.non_monotonic else R.CG_BAD_INTERVAL
            )
            result.valid = False
            result.message = "软错误（已保留供计算兜底）：" + "；".join(pieces)
        return result

    # 硬错误：不转 Parquet、不入索引
    result.retainable = False
    if overfull is not None and hard_errors == 0 and rows_ok:
        result.status = R.CG_OVERFULL_SLOT
    elif not rows_ok:
        result.status = R.CG_TOO_FEW_ROWS
    elif result.blank_lines:
        result.status = R.CG_BLANK_LINE
    elif result.field_count_errors:
        result.status = R.CG_ROW_FIELD_COUNT
    elif result.empty_values:
        result.status = R.CG_EMPTY_VALUE
    elif result.illegal_chars:
        result.status = R.CG_ILLEGAL_CHAR
    elif result.invalid_timestamps:
        result.status = R.CG_TIMESTAMP_INVALID
    elif result.invalid_values:
        result.status = R.CG_VALUE_INVALID
    elif result.non_monotonic:
        result.status = R.CG_NON_MONOTONIC
    elif result.bad_intervals:
        result.status = R.CG_BAD_INTERVAL
    else:
        result.status = R.CG_TOO_FEW_ROWS
    message = "；".join(pieces)
    if overfull is not None:
        detail = _format_overfull_slot(overfull)
        message = detail if hard_errors == 0 and rows_ok else f"{detail}；{message}"
        _add_example(result.examples, detail)
    result.message = message
    return result
