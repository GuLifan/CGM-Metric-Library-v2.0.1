# -*- coding: utf-8 -*-

# PATH: preprocess/src/batch_runner.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 批次编排：调度、逐文件日志与批次汇总。

"""
    批次编排：发现文件、并行/串行调度、逐文件写日志、输出批次汇总。
    worker 只处理文件并返回结构化结果，日志统一由父进程写，保证顺序可复现。
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import constants as C
from .config import BatchConfig, PreprocessConfig
from .inventory import iter_source_files
from .log_setup import close_logger, create_batch_logger, log_run_header
from .models import BatchSummary, FileOutcome
from .pipeline import FileTask, run_file_task

# 这些状态属于"读取/格式/未预期错误"，日志用 ERROR；其余丢弃用 WARNING
_ERROR_LEVEL_STATUSES = frozenset(
    {
        C.STATUS_DISCARDED_READ,
        C.STATUS_DISCARDED_HEADER,
        C.STATUS_DISCARDED_EMPTY,
        C.STATUS_DISCARDED_UNEXPECTED,
    }
)


# 按文件结果状态选择日志级别并输出（逐文件一行，含相对路径与处理说明）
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


# 运行单个批次：发现文件 → 调度 → 逐文件写日志 → 汇总；返回批次汇总
def run_batch(config: PreprocessConfig, batch: BatchConfig, run_stamp: str) -> BatchSummary:
    batch_root = config.untreated_files_path / batch.subdir
    logger, log_path = create_batch_logger(batch.name, config.preprocess_logs_path, run_stamp)
    started = time.perf_counter()
    outcomes: list[FileOutcome] = []
    try:
        log_run_header(logger, config, batch, run_stamp)
        files = iter_source_files(batch_root)
        logger.info("批次文件总数: %d（输入目录：%s）", len(files), batch_root)
        if not files:
            logger.warning("该批次目录下没有可处理的 CGM 文件")
        tasks = [
            FileTask(
                source_path=str(source_path),
                batch_root=str(batch_root),
                batch_subdir=batch.subdir,
                cleaned_root=str(config.cleaned_files_path),
                config=config,
            )
            for source_path in files
        ]
        # 并行：默认按 CPU 数开进程；进程池创建失败或文件过少时串行执行
        if config.max_workers > 1 and len(tasks) > 1:
            logger.info("并行处理：%d 个进程，%d 个文件", config.max_workers, len(tasks))
            with ProcessPoolExecutor(max_workers=config.max_workers) as pool:
                for outcome in pool.map(run_file_task, tasks, chunksize=4):
                    outcomes.append(outcome)
                    _log_outcome(logger, outcome)
        else:
            logger.info("串行处理：%d 个文件", len(tasks))
            for task in tasks:
                outcome = run_file_task(task)
                outcomes.append(outcome)
                _log_outcome(logger, outcome)
    except Exception as exc:  # noqa: BLE001 - 批次级异常必须记录后向上抛出
        logger.error("批次 %s 运行失败：%s: %s", batch.name, type(exc).__name__, exc)
        raise
    finally:
        duration = time.perf_counter() - started
        # 汇总统计：成功/丢弃/跳过与行数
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


# 依次运行 yaml 中声明的全部批次，返回每批汇总
def run_all_batches(config: PreprocessConfig, run_stamp: str) -> list[BatchSummary]:
    summaries: list[BatchSummary] = []
    for batch in config.batches:
        summaries.append(run_batch(config, batch, run_stamp))
    return summaries
