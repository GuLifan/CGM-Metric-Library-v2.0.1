# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/convert.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法 CGM cleaned CSV 转 Parquet（原子写、目录镜像）。

"""
    CGM CSV → Parquet：
        - 只接收已通过 data_check 的合法序列；
        - 输出目录镜像源文件相对 data_root 的路径，仅扩展名改为 .parquet；
        - 统一 schema：timestamp(timestamp[us]) + value(float64)；
        - 先写 .tmp 再原子替换，失败不留下半成品。
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .config import ValidateConfig

PARQUET_SCHEMA = pa.schema(
    [
        pa.field("timestamp", pa.timestamp("us")),
        pa.field("value", pa.float64()),
    ]
)


# 源相对路径 → 扁平 Parquet 路径。
# 默认使用源文件 stem；若未来出现重名，追加 patient_id，再冲突则追加短 hash。
def parquet_target_for(
    relative_csv: str,
    patient_id: str,
    config: ValidateConfig,
    used_names: set[str],
) -> Path:
    stem = Path(relative_csv).stem
    filename = f"{stem}.parquet"
    if filename.lower() in used_names:
        filename = f"{stem}__{patient_id}.parquet"
    if filename.lower() in used_names:
        digest = hashlib.sha1(relative_csv.encode("utf-8")).hexdigest()[:8]
        filename = f"{stem}__{patient_id}__{digest}.parquet"
    used_names.add(filename.lower())
    return config.parquet_root / filename


# 写出 Parquet；返回实际目标路径
def write_parquet(
    timestamps: tuple[datetime, ...],
    values: tuple[float, ...],
    target_path: Path,
    config: ValidateConfig,
) -> Path:
    if target_path.exists() and not config.overwrite_parquet:
        return target_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target_path.with_name(target_path.name + ".tmp")
    temp_path.unlink(missing_ok=True)
    compression = None if config.parquet_compression == "none" else config.parquet_compression
    try:
        table = pa.table(
            {
                "timestamp": pa.array(timestamps, type=pa.timestamp("us")),
                "value": pa.array(values, type=pa.float64()),
            },
            schema=PARQUET_SCHEMA,
        )
        pq.write_table(table, temp_path, compression=compression)
        written = pq.read_metadata(temp_path).num_rows
        if written != len(timestamps):
            raise OSError(f"Parquet 行数校验失败：{written} != {len(timestamps)}")
        os.replace(temp_path, target_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return target_path
