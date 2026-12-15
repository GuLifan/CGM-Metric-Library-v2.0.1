# -*- coding: utf-8 -*-

# PATH: src/cgmlib/compute/window/anchors.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: 从 SQLite 六列索引与 Parquet 读取窗口锚点与 CGM 序列。

"""
    输入读取与锚点构造：
        - SQLite 只读取六列业务字段（不改索引结构）；
        - 每个 p_file_relative_path 对应的 Parquet 只加载一次；
        - T_first / T_last 取该 CGM 文件第一行 / 最后一行时间戳（用户约定）；
        - 入院、出院、泵开始、泵结束取 SQLite 字段（标准化 ISO 字符串）。

    本模块不修改任何文件，不缓存全局状态，便于后续按文件并行。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as pq

from .models import Anchors, CgmSeries, IndexRecord, WindowDataError

INDEX_COLUMNS = (
    "patient_id",
    "admission_time",
    "discharge_time",
    "pump_start_time",
    "pump_end_time",
    "p_file_relative_path",
)
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


# 读取 SQLite 索引中的全部六列记录
def load_index_records(index_path: Path) -> list[IndexRecord]:
    path = Path(index_path)
    if not path.is_file():
        raise WindowDataError(f"SQLite 索引不存在：{path}")
    try:
        connection = sqlite3.connect(path)
        try:
            cursor = connection.execute(
                f"SELECT {','.join(INDEX_COLUMNS)} FROM cgm_index"
            )
            rows = cursor.fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise WindowDataError(f"读取 SQLite 索引失败：{path}；{exc}") from exc
    return [
        IndexRecord(
            patient_id=str(row[0]),
            admission_time=str(row[1]),
            discharge_time=str(row[2]),
            pump_start_time=str(row[3] or ""),
            pump_end_time=str(row[4] or ""),
            p_file_relative_path=str(row[5]),
        )
        for row in rows
    ]


# 解析 SQLite 中的标准时间字符串
def parse_sqlite_time(value: str, field_name: str) -> datetime:
    text = (value or "").strip()
    if not text:
        raise WindowDataError(f"{field_name} 为空")
    try:
        return datetime.strptime(text, TIME_FORMAT)
    except ValueError as exc:
        raise WindowDataError(f"{field_name} 不是合法时间：{value!r}") from exc


# 加载一个 CGM Parquet 文件的时间与值序列；每个文件只读一次
def load_cgm_series(data_root: Path, p_file_relative_path: str) -> CgmSeries:
    root = Path(data_root).resolve()
    candidate = (root / p_file_relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise WindowDataError(f"Parquet 路径越出 data_root：{p_file_relative_path}")
    if not candidate.is_file():
        raise WindowDataError(f"Parquet 文件不存在：{candidate}")
    try:
        table = pq.read_table(candidate, columns=["timestamp", "value"])
    except Exception as exc:  # noqa: BLE001 - pyarrow 错误类型较多，统一转换
        raise WindowDataError(f"读取 Parquet 失败：{candidate}；{exc}") from exc
    if table.column_names != ["timestamp", "value"]:
        raise WindowDataError(f"Parquet 列不符合预期：{candidate}；{table.column_names}")
    timestamps = table.column("timestamp").to_pylist()
    values = table.column("value").to_pylist()
    if not timestamps or len(timestamps) != len(values):
        raise WindowDataError(f"Parquet 为空或列长度不一致：{candidate}")
    if any(not isinstance(moment, datetime) for moment in timestamps):
        raise WindowDataError(f"Parquet timestamp 存在空值/非时间值：{candidate}")
    if any(value is None for value in values):
        raise WindowDataError(f"Parquet value 存在空值：{candidate}")
    typed_timestamps = tuple(timestamps)  # type: ignore[arg-type]
    typed_values = tuple(float(value) for value in values)
    increasing = all(
        typed_timestamps[index] < typed_timestamps[index + 1]
        for index in range(len(typed_timestamps) - 1)
    )
    return CgmSeries(
        timestamps=typed_timestamps,
        values=typed_values,
        is_strictly_increasing=increasing,
    )


# 由 SQLite 记录与 CGM 序列构造时间锚点
def build_anchors(record: IndexRecord, series: CgmSeries) -> Anchors:
    admission = parse_sqlite_time(record.admission_time, "admission_time")
    discharge = parse_sqlite_time(record.discharge_time, "discharge_time")
    if admission > discharge:
        raise WindowDataError(
            f"{record.patient_id} admission_time 晚于 discharge_time"
        )
    first_positive = series.first_valid_positive_timestamp
    if first_positive is None:
        raise WindowDataError(
            f"{record.patient_id} CGM 没有有效正血糖读数，无法构造首个有效正血糖锚点"
        )
    pump_start = None
    pump_end = None
    # 泵两端独立解析：缺少停止时间不阻断 PUMP_D1/D3（只用泵开始），但 PUMP 整段需要两端
    if record.pump_start_time.strip():
        pump_start = parse_sqlite_time(record.pump_start_time, "pump_start_time")
    if record.pump_end_time.strip():
        pump_end = parse_sqlite_time(record.pump_end_time, "pump_end_time")
    return Anchors(
        patient_id=record.patient_id,
        p_file_relative_path=record.p_file_relative_path,
        cgm_first=first_positive,
        cgm_last=series.last_timestamp,
        cgm_record_end=series.record_end_exclusive,
        admission=admission,
        discharge=discharge,
        pump_start=pump_start,
        pump_end=pump_end,
    )


# 读取一条索引对应的完整窗口上下文（锚点 + 序列）
def load_window_context(
    data_root: Path, record: IndexRecord
) -> tuple[Anchors, CgmSeries]:
    series = load_cgm_series(data_root, record.p_file_relative_path)
    anchors = build_anchors(record, series)
    return anchors, series
