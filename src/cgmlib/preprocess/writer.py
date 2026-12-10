# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/writer.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 清洗结果 CSV 原子写出。

"""
    清洗结果 CSV 原子写出：表头 timestamp,value；时间/数值格式固定；
    先写 .tmp 再原子替换，失败不残留半成品。
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

from .models import BuiltSeries
from .timebase import format_timestamp, format_value


# 写出清洗后的 CSV；返回实际写出的数据行数（不含表头）
def write_cleaned_csv(
    output_path: Path,
    series: BuiltSeries,
    header: tuple[str, str],
    value_decimals: int,
) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_name(output_path.name + ".tmp")
    written = 0
    try:
        with temp_path.open("w", encoding="utf-8", newline="") as handle:
            csv_writer = csv.writer(handle, lineterminator="\n")
            csv_writer.writerow(header)
            for timestamp, value in zip(series.timestamps, series.values):
                timestamp_text = format_timestamp(timestamp)
                # 报告行数值缺失时输出空字段（不得用 0 代替）；本数据集预期不会出现
                value_text = "" if value is None else format_value(value, value_decimals)
                csv_writer.writerow([timestamp_text, value_text])
                written += 1
        # 原子替换：只有完整写出后才出现在目标路径，避免中断留下截断文件
        os.replace(temp_path, output_path)
    except Exception:
        # 任何异常都清理临时文件，再把异常交给上层记录（不吞异常）
        temp_path.unlink(missing_ok=True)
        raise
    return written
