# -*- coding: utf-8 -*-

# PATH: preprocess/src/pipeline.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 单文件处理流水线。

"""
    单文件流水线：读取 → 解析 → 全 0 检查 → 节奏 → 归一化 → 写出 → 结构化结果。
    文件级错误转换为 FileOutcome，不中断批次。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import NamedTuple

from . import constants as C
from .cadence import detect_cadence
from .config import PreprocessConfig
from .errors import FileProcessError
from .inventory import cleaned_output_path
from .models import BuiltSeries, CadenceResult, FileOutcome, ParsedSeries
from .normalize import build_five_minute_series, build_one_minute_normalized
from .phase import detect_phase
from .readers import read_raw_table
from .timebase import count_valid_rows, parse_series
from .writer import write_cleaned_csv


class FileTask(NamedTuple):
    """一个待处理文件的完整任务描述（可被 ProcessPool 序列化）。"""

    source_path: str        # 源文件绝对路径
    batch_root: str         # 批次根目录（计算相对路径/输出镜像用）
    batch_subdir: str       # 批次相对子目录（输出镜像的第一层）
    cleaned_root: str       # 清洗输出根目录
    config: PreprocessConfig


# 组装 FileOutcome 的公共辅助：统一填默认值，避免多处重复构造
def _make_outcome(
    relative_path: str,
    status: str,
    *,
    style: str = "",
    rows_total: int = 0,
    rows_valid: int = 0,
    rows_output: int = 0,
    discarded: bool = False,
    message: str = "",
    output_relative: str | None = None,
    phase_index: int | None = None,
    concentration: float | None = None,
    clock_reconstructed: bool = False,
    clock_anomalies: int = 0,
    multi_value_blocks: int = 0,
    trimmed_leading: int = 0,
    trimmed_trailing: int = 0,
    duration_ms: int = 0,
) -> FileOutcome:
    return FileOutcome(
        relative_path=relative_path,
        status=status,
        style=style,
        rows_total=rows_total,
        rows_valid=rows_valid,
        rows_output=rows_output,
        discarded=discarded,
        message=message,
        output_relative=output_relative,
        phase_index=phase_index,
        concentration=concentration,
        clock_reconstructed=clock_reconstructed,
        clock_anomalies=clock_anomalies,
        multi_value_blocks=multi_value_blocks,
        trimmed_leading=trimmed_leading,
        trimmed_trailing=trimmed_trailing,
        duration_ms=duration_ms,
    )


# 将中位间隔格式化为可读文本（None 表示样本不足）
def _format_interval(value: float | None) -> str:
    return "NA" if value is None else f"{value:g}"


# 根据归一化结果生成一行可读的处理说明（写日志用）
def _describe_series(
    series: BuiltSeries, cadence: CadenceResult, phase_concentration: float | None
) -> str:
    parts = [f"节奏={cadence.cadence}（中位间隔 {_format_interval(cadence.median_interval_s)}s）"]
    if series.style != "5MIN_DIRECT":
        concentration = "NA" if phase_concentration is None else f"{phase_concentration:.3f}"
        parts.append(f"风格={series.style}；相位={series.phase_index}（集中度={concentration}）")
    parts.append(f"裁剪首/尾={series.trimmed_leading}/{series.trimmed_trailing}")
    parts.append(f"多值块={series.multi_value_blocks}")
    if series.clock_reconstructed:
        parts.append(
            f"时钟跳变={series.clock_anomalies} 处，已名义重建"
            f"（原始/名义最大偏差={series.clock_max_offset_s:.1f}s）"
        )
    elif series.clock_anomalies:
        parts.append(f"时间异常={series.clock_anomalies} 处（未重建，保留原始时间戳）")
    return "；".join(parts)


# 处理单个原始文件：所有文件级错误都转换为带状态码的 FileOutcome，绝不中断批次
def process_file(task: FileTask) -> FileOutcome:
    started = time.perf_counter()
    source_path = Path(task.source_path)
    batch_root = Path(task.batch_root)
    cleaned_root = Path(task.cleaned_root)
    relative_path = source_path.relative_to(batch_root).as_posix()
    parsed: ParsedSeries | None = None
    rows_total = 0
    rows_valid = 0
    phase_concentration: float | None = None
    try:
        # 1) 读取原始文件（只读）并识别表头
        raw = read_raw_table(source_path)
        if raw.is_auxiliary:
            # 映射表/患者表等非 CGM 文件：跳过但不视为错误
            return _make_outcome(
                relative_path,
                C.STATUS_SKIPPED_NON_CGM,
                message=f"跳过非 CGM 文件（{raw.note}）",
                duration_ms=int((time.perf_counter() - started) * 1000),
            )

        # 2) 解析时间与数值，统计有效行（时间可解析且数值可解析，0 也算有效）
        parsed = parse_series(raw.rows)
        rows_total = len(raw.rows)
        rows_valid = count_valid_rows(parsed)
        if rows_valid < task.config.valid_row_min:
            raise FileProcessError(
                C.STATUS_DISCARDED_TOO_FEW,
                f"有效数据行 {rows_valid} 行，低于下限 {task.config.valid_row_min} 行",
            )
        # 2.5) 全 0 文件判定（SPEC 4）：整份文件没有任何 >0 的血糖读数时直接丢弃。
        #      0 值代表"设备在线但无有效读数"，若全文件都是 0 则没有可分析内容。
        if not any(value is not None and value > 0 for value in parsed.values):
            raise FileProcessError(
                C.STATUS_DISCARDED_ALL_ZERO,
                "文件血糖值全为 0（没有任何正读数），按规则丢弃",
            )

        # 3) 节奏判定：5 分钟直通 / 1 分钟归一化 / 其它丢弃
        cadence = detect_cadence(parsed.timestamps)
        if cadence.cadence == "5MIN":
            series = build_five_minute_series(parsed, task.config.valid_row_min)
            status = C.STATUS_5MIN_KEPT
        elif cadence.cadence == "1MIN":
            # 相位判定失败会抛 FileProcessError（文件级丢弃），由下方统一处理
            phase = detect_phase(parsed.values, task.config.phase_min_concentration)
            phase_concentration = phase.concentration
            series = build_one_minute_normalized(
                parsed,
                phase,
                clock_policy=task.config.clock_policy,
                multi_value_max_ratio=task.config.multi_value_max_ratio,
                multi_value_policy=task.config.multi_value_policy,
            )
            status = C.STATUS_1MIN_SPIKE if phase.style == "SPIKE" else C.STATUS_1MIN_HOLD
        else:
            raise FileProcessError(
                C.STATUS_DISCARDED_CADENCE,
                f"无法识别采样节奏：中位间隔 {_format_interval(cadence.median_interval_s)} 秒"
                f"（样本 {cadence.sample_count} 个），既不是 5 分钟也不是 1 分钟",
            )

        # 4) 写出 CSV：输出路径严格镜像输入目录结构
        output_path = cleaned_output_path(cleaned_root, task.batch_subdir, source_path, batch_root)
        rows_output = write_cleaned_csv(
            output_path, series, task.config.output_header, task.config.value_decimals
        )
        description = _describe_series(series, cadence, phase_concentration)
        return _make_outcome(
            relative_path,
            status,
            style=series.style,
            rows_total=rows_total,
            rows_valid=rows_valid,
            rows_output=rows_output,
            message=description,
            output_relative=output_path.relative_to(cleaned_root).as_posix(),
            phase_index=series.phase_index,
            concentration=phase_concentration,
            clock_reconstructed=series.clock_reconstructed,
            clock_anomalies=series.clock_anomalies,
            multi_value_blocks=series.multi_value_blocks,
            trimmed_leading=series.trimmed_leading,
            trimmed_trailing=series.trimmed_trailing,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except FileProcessError as exc:
        # 文件级错误：记录原因与已读取的行数信息后继续下一文件
        return _make_outcome(
            relative_path,
            exc.status_code,
            rows_total=rows_total,
            rows_valid=rows_valid,
            discarded=True,
            message=exc.message,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 - 单文件任何未预期异常都不能拖垮批次
        return _make_outcome(
            relative_path,
            C.STATUS_DISCARDED_UNEXPECTED,
            rows_total=rows_total,
            rows_valid=rows_valid,
            discarded=True,
            message=f"未预期异常 {type(exc).__name__}: {exc}",
            duration_ms=int((time.perf_counter() - started) * 1000),
        )


# ProcessPool 的顶层入口：只拆参数，不做业务（保证可 pickle、可并行）
def run_file_task(task: FileTask) -> FileOutcome:
    return process_file(task)
