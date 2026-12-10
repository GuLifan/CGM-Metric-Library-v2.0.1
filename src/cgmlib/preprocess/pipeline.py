# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/pipeline.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 预处理板块：单文件流水线与批次编排。

"""
    预处理板块：单文件流水线（读取→解析→全 0 检查→节奏→归一化→写出）与批次编排。
    文件级错误转换为 FileOutcome，不中断批次。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import NamedTuple
from concurrent.futures import ProcessPoolExecutor

from . import constants as C
from .cadence import detect_cadence
from .config import BatchConfig, PreprocessConfig
from ..core.errors import FileProcessError
from ..core.logging import close_logger, create_batch_logger
from ..core.quality import QcCollector
from ..core.run import JobWorkspace
from .inventory import cleaned_output_path, iter_source_files
from .models import BatchSummary, BuiltSeries, CadenceResult, FileOutcome, ParsedSeries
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
# =============================================================================
# 批次编排（由旧 batch_runner.py 迁移合并）
# =============================================================================
# 这些状态属于"读取/格式/未预期错误"，日志用 ERROR；其余丢弃用 WARNING
_ERROR_LEVEL_STATUSES = frozenset(
    {
        C.STATUS_DISCARDED_READ,
        C.STATUS_DISCARDED_HEADER,
        C.STATUS_DISCARDED_EMPTY,
        C.STATUS_DISCARDED_UNEXPECTED,
    }
)


# 写运行头信息：路径、批次来源与规则参数
def _log_run_header(
    logger: logging.Logger, config: PreprocessConfig, batch: BatchConfig, job: JobWorkspace
) -> None:
    logger.info("=" * 78)
    logger.info("CGM 数据预处理运行开始")
    logger.info("运行时间戳      : %s", job.run_stamp)
    logger.info("程序版本        : CGM Metric Library v%s", C.VERSION)
    logger.info("配置文件        : %s", config.config_path)
    logger.info("数据根目录      : %s", config.data_root)
    logger.info("输入根目录      : %s", config.input_root)
    logger.info("输出根目录      : %s", config.output_root)
    logger.info("任务目录        : %s", job.job_dir)
    logger.info("-" * 78)
    logger.info("当前批次        : %s", batch.name)
    logger.info("批次输入子目录  : %s", batch.subdir)
    logger.info("批次输出子目录  : %s", batch.output_subdir)
    logger.info("批次来源说明    : %s", batch.description or "（未填写）")
    if batch.expected_cadence_seconds:
        logger.info("预期采样节奏    : %s 秒", batch.expected_cadence_seconds)
    logger.info(
        "规则参数        : 有效行下限=%s；相位集中度=%s；多值块比例=%s；"
        "多值策略=%s；时钟策略=%s；数值小数位=%s；并行数=%s",
        config.valid_row_min,
        config.phase_min_concentration,
        config.multi_value_max_ratio,
        config.multi_value_policy,
        config.clock_policy,
        config.value_decimals,
        config.max_workers,
    )
    logger.info("-" * 78)


# 按文件结果状态选择日志级别并输出（逐文件一行）
def _log_outcome(logger: logging.Logger, outcome: FileOutcome) -> None:
    text = f"{outcome.status:<28} | {outcome.relative_path}"
    if outcome.rows_total:
        text += (
            f" | 行数 {outcome.rows_total}"
            f"（有效 {outcome.rows_valid} → 输出 {outcome.rows_output}）"
        )
    if outcome.message:
        text += f" | {outcome.message}"
    if outcome.duration_ms:
        text += f" | {outcome.duration_ms} ms"
    if outcome.status in _ERROR_LEVEL_STATUSES:
        logger.error(text)
    elif outcome.discarded or outcome.status == C.STATUS_SKIPPED_NON_CGM:
        logger.warning(text)
    else:
        logger.info(text)


# 运行单个批次：发现文件 → 调度 → 写日志与 QC → 汇总
def run_batch(
    config: PreprocessConfig,
    batch: BatchConfig,
    job: JobWorkspace,
    qc: QcCollector,
) -> BatchSummary:
    batch_root = config.batch_input_dir(batch)
    cleaned_root = config.batch_output_dir(batch)
    logger, log_path = create_batch_logger(batch.name, job.logs_dir, job.run_stamp)
    started = time.perf_counter()
    outcomes: list[FileOutcome] = []
    try:
        _log_run_header(logger, config, batch, job)
        files = iter_source_files(batch_root)
        logger.info("批次文件总数: %d（输入目录：%s）", len(files), batch_root)
        if not files:
            logger.warning("该批次目录下没有可处理的 CGM 文件")
        tasks = [
            FileTask(
                source_path=str(source_path),
                batch_root=str(batch_root),
                batch_subdir="",  # cleaned_root 已定位到批次输出目录，无需再拼一层
                cleaned_root=str(cleaned_root),
                config=config,
            )
            for source_path in files
        ]
        # 并行：默认按 CPU 数开进程；文件过少时串行执行
        if config.max_workers > 1 and len(tasks) > 1:
            logger.info("并行处理：%d 个进程，%d 个文件", config.max_workers, len(tasks))
            with ProcessPoolExecutor(max_workers=config.max_workers) as pool:
                for outcome in pool.map(run_file_task, tasks, chunksize=4):
                    outcomes.append(outcome)
                    _log_outcome(logger, outcome)
                    qc.emit(
                        "preprocess",
                        {
                            "record_type": "file",
                            "batch": batch.name,
                            "file": outcome.relative_path,
                            "status": outcome.status,
                            "rows_total": outcome.rows_total,
                            "rows_valid": outcome.rows_valid,
                            "rows_output": outcome.rows_output,
                            "discarded": outcome.discarded,
                            "message": outcome.message,
                        },
                    )
        else:
            logger.info("串行处理：%d 个文件", len(tasks))
            for task in tasks:
                outcome = run_file_task(task)
                outcomes.append(outcome)
                _log_outcome(logger, outcome)
                qc.emit(
                    "preprocess",
                    {
                        "record_type": "file",
                        "batch": batch.name,
                        "file": outcome.relative_path,
                        "status": outcome.status,
                        "rows_total": outcome.rows_total,
                        "rows_valid": outcome.rows_valid,
                        "rows_output": outcome.rows_output,
                        "discarded": outcome.discarded,
                        "message": outcome.message,
                    },
                )
    except Exception as exc:  # noqa: BLE001 - 批次级异常必须记录后向上抛出
        logger.error("批次 %s 运行失败：%s: %s", batch.name, type(exc).__name__, exc)
        raise
    finally:
        duration = time.perf_counter() - started
        files_output = sum(1 for item in outcomes if item.status in C.SUCCESS_STATUSES)
        files_discarded = sum(1 for item in outcomes if item.status in C.DISCARDED_STATUSES)
        files_skipped = sum(1 for item in outcomes if item.status == C.STATUS_SKIPPED_NON_CGM)
        rows_input = sum(item.rows_total for item in outcomes)
        rows_output = sum(item.rows_output for item in outcomes)
        logger.info("-" * 78)
        logger.info(
            "批次汇总 | %s | 文件 %d（输出 %d / 丢弃 %d / 跳过 %d）| 输入行 %d → 输出行 %d"
            " | 耗时 %.1f s",
            batch.name,
            len(outcomes),
            files_output,
            files_discarded,
            files_skipped,
            rows_input,
            rows_output,
            duration,
        )
        logger.info("批次日志文件: %s", log_path)
        logger.info("=" * 78)
        qc.emit(
            "preprocess",
            {
                "record_type": "batch_summary",
                "batch": batch.name,
                "files_total": len(outcomes),
                "files_output": files_output,
                "files_discarded": files_discarded,
                "files_skipped": files_skipped,
                "rows_input": rows_input,
                "rows_output": rows_output,
                "duration_s": round(duration, 3),
            },
        )
        close_logger(logger)
    return BatchSummary(
        batch_name=batch.name,
        files_total=len(outcomes),
        files_output=files_output,
        files_discarded=files_discarded,
        files_skipped=files_skipped,
        rows_input=rows_input,
        rows_output=rows_output,
        log_path=str(log_path),
        duration_s=duration,
    )


# 预处理板块对外入口：依次运行配置中的全部批次，返回每个批次的汇总
def run_preprocess(
    config: PreprocessConfig, job: JobWorkspace, qc: QcCollector
) -> list[BatchSummary]:
    summaries: list[BatchSummary] = []
    for batch in config.batches:
        summaries.append(run_batch(config, batch, job, qc))
    return summaries