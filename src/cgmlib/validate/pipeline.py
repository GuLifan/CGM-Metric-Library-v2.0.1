# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/pipeline.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验阶段编排：request list → CGM 检查 → Parquet → SQLite。

"""
    合法性校验阶段编排：
        1) 校验 request list 结构与行字段；
        2) 对结构合法的行检查 CGM CSV；
        3) 通过检查的文件转 Parquet；
        4) 汇总有效记录生成六列 SQLite 索引。

    行级/文件级问题均转换为 RowOutcome，不中断其他行；
    结构性致命问题由 request_list 抛 FileProcessError，入口脚本返回退出码 2。
"""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..core.errors import FileProcessError
from ..core.io import ensure_dir
from ..core.quality import QcCollector
from . import rules as R
from .config import ValidateConfig
from .convert import parquet_target_for, write_parquet
from .data_check import check_cgm_csv
from .index import build_index
from .models import RequestRow, RowOutcome
from .request_list import validate_request_list


@dataclass
class ValidationRunResult:
    """一次合法性校验运行的完整结果。"""

    rows: list[RequestRow]
    outcomes: list[RowOutcome]
    index_path: Path | None
    counts: dict[str, int] = field(default_factory=dict)
    duration_s: float = 0.0


# 发出 request 行 QC
def _emit_row_qc(qc: QcCollector, outcome: RowOutcome) -> None:
    request = outcome.request
    qc.emit(
        "request_row",
        {
            "row_number": request.row_number,
            "patient_id": request.patient_id,
            "file_relative_path": request.file_relative_path,
            "request_status": request.status,
            "request_message": request.message,
            "status": outcome.status,
            "severity": outcome.severity,
            "message": outcome.message,
        },
    )


# 发出 CGM 文件 QC
def _emit_cgm_qc(qc: QcCollector, outcome: RowOutcome) -> None:
    result = outcome.cgm
    if result is None:
        return
    qc.emit(
        "cgm_file",
        {
            "row_number": outcome.request.row_number,
            "file_relative_path": outcome.request.file_relative_path,
            "status": result.status,
            "valid": result.valid,
            "retainable": result.retainable,
            "hard_errors": result.hard_errors,
            "soft_errors": result.soft_errors,
            "message": result.message,
            "rows_total": result.rows_total,
            "rows_valid": result.rows_valid,
            "blank_lines": result.blank_lines,
            "field_count_errors": result.field_count_errors,
            "empty_values": result.empty_values,
            "invalid_timestamps": result.invalid_timestamps,
            "invalid_values": result.invalid_values,
            "illegal_chars": result.illegal_chars,
            "non_monotonic": result.non_monotonic,
            "bad_intervals": result.bad_intervals,
            "interval_min_s": result.interval_min_s,
            "interval_max_s": result.interval_max_s,
            "examples": result.examples,
        },
    )


# 执行合法性校验；返回结果（无任何可用记录时不生成索引）
def run_validation(
    config: ValidateConfig,
    logger: logging.Logger,
    qc: QcCollector,
) -> ValidationRunResult:
    started = time.perf_counter()
    rows = validate_request_list(config, logger, qc)

    # 本轮输出采用扁平 Parquet；覆盖模式下先清理上一轮结果，避免旧嵌套目录残留
    if config.overwrite_parquet:
        if config.parquet_root.exists():
            shutil.rmtree(config.parquet_root)
        ensure_dir(config.parquet_root)
    if config.overwrite_index and config.index_path.exists():
        config.index_path.unlink()
    used_parquet_names: set[str] = set()
    outcomes: list[RowOutcome] = []

    for index, request in enumerate(rows, start=1):
        if not request.usable:
            outcome = RowOutcome(
                request=request,
                cgm=None,
                p_file_relative_path=None,
                status=request.status,
                severity=request.severity,
                message=request.message,
                usable=False,
            )
            outcomes.append(outcome)
            _emit_row_qc(qc, outcome)
            log_method = logger.error if request.severity == R.SEVERITY_ERROR else logger.warning
            log_method(
                "request 行 %d 跳过：%s（%s）",
                request.row_number, outcome.message, outcome.status,
            )
            continue

        assert request.source_path is not None
        cgm = None
        p_file_relative_path = None
        try:
            cgm = check_cgm_csv(request.source_path, config)
        except Exception as exc:  # noqa: BLE001 - 单文件异常不中断整批
            cgm = None
            outcome = RowOutcome(
                request=request,
                cgm=None,
                p_file_relative_path=None,
                status=R.CG_READ_ERROR,
                severity=R.SEVERITY_ERROR,
                message=f"CGM 检查异常：{type(exc).__name__}: {exc}",
                usable=False,
            )
            outcomes.append(outcome)
            _emit_row_qc(qc, outcome)
            logger.error("request 行 %d CGM 检查异常：%s", request.row_number, outcome.message)
            continue

        if not cgm.valid and not cgm.retainable:
            # 过满槽兜底对应 CML2.0.0 ERROR05，按 ERROR 记录；其他硬错误沿用 WARNING
            hard_severity = (
                R.SEVERITY_ERROR
                if cgm.status == R.CG_OVERFULL_SLOT
                else R.SEVERITY_WARNING
            )
            outcome = RowOutcome(
                request=request,
                cgm=cgm,
                p_file_relative_path=None,
                status=cgm.status,
                severity=hard_severity,
                message=cgm.message,
                usable=False,
            )
            outcomes.append(outcome)
            _emit_row_qc(qc, outcome)
            _emit_cgm_qc(qc, outcome)
            logger.warning(
                "request 行 %d CGM 无效：%s；%s",
                request.row_number, request.file_relative_path, cgm.message,
            )
            continue

        target_path = parquet_target_for(
            request.file_relative_path,
            request.patient_id,
            config,
            used_parquet_names,
        )
        try:
            write_parquet(cgm.timestamps, cgm.values, target_path, config)
            p_file_relative_path = target_path.relative_to(config.data_root).as_posix()
        except Exception as exc:  # noqa: BLE001 - 转换失败只影响该行
            outcome = RowOutcome(
                request=request,
                cgm=cgm,
                p_file_relative_path=None,
                status=R.PARQUET_WRITE_FAILED,
                severity=R.SEVERITY_ERROR,
                message=f"Parquet 写出失败：{type(exc).__name__}: {exc}",
                usable=False,
            )
            outcomes.append(outcome)
            _emit_row_qc(qc, outcome)
            _emit_cgm_qc(qc, outcome)
            logger.error("request 行 %d Parquet 写出失败：%s", request.row_number, outcome.message)
            continue

        soft_error = cgm.retainable and not cgm.valid
        if soft_error:
            outcome_status = cgm.status
            outcome_severity = R.SEVERITY_ERROR
            outcome_message = f"CGM 软错误已保留：{cgm.message}"
            if request.message:
                outcome_message += f"；{request.message}"
        else:
            outcome_status = R.CG_OK
            outcome_severity = (
                R.SEVERITY_ERROR if request.severity == R.SEVERITY_ERROR else R.SEVERITY_INFO
            )
            outcome_message = "校验通过并已生成 Parquet" + (
                f"；{request.message}" if request.message else ""
            )
        outcome = RowOutcome(
            request=request,
            cgm=cgm,
            p_file_relative_path=p_file_relative_path,
            status=outcome_status,
            severity=outcome_severity,
            message=outcome_message,
            usable=True,
        )
        outcomes.append(outcome)
        _emit_row_qc(qc, outcome)
        _emit_cgm_qc(qc, outcome)
        qc.emit(
            "parquet",
            {
                "row_number": request.row_number,
                "p_file_relative_path": p_file_relative_path,
                "status": "PARQUET_OK_SOFT_ERROR" if soft_error else "PARQUET_OK",
                "rows": cgm.rows_valid,
            },
        )
        log_method = logger.error if soft_error else logger.info
        log_method(
            "request 行 %d %s：%s → %s（%d 行）",
            request.row_number,
            "CGM 软错误已保留" if soft_error else "通过",
            request.file_relative_path,
            p_file_relative_path,
            cgm.rows_valid,
        )

    usable_outcomes = [outcome for outcome in outcomes if outcome.usable]
    index_path: Path | None = None
    if usable_outcomes:
        index_path = build_index(outcomes, config)
    counts = {
        "request_rows_total": len(rows),
        "request_rows_usable": sum(1 for row in rows if row.usable),
        "request_rows_skipped": sum(1 for row in rows if not row.usable),
        "cgm_files_checked": sum(1 for outcome in outcomes if outcome.cgm is not None),
        "cgm_files_valid": sum(
            1 for outcome in outcomes if outcome.cgm is not None and outcome.cgm.valid
        ),
        "cgm_files_soft_error": sum(
            1
            for outcome in outcomes
            if outcome.cgm is not None and outcome.cgm.retainable and not outcome.cgm.valid
        ),
        "cgm_files_invalid": sum(
            1
            for outcome in outcomes
            if outcome.cgm is not None and not outcome.cgm.valid and not outcome.cgm.retainable
        ),
        "cgm_files_retained": sum(
            1 for outcome in outcomes if outcome.cgm is not None and outcome.cgm.retainable
        ),
        "parquet_written": sum(1 for outcome in outcomes if outcome.p_file_relative_path),
        "index_rows": len(usable_outcomes),
        "warnings": sum(1 for outcome in outcomes if outcome.severity == R.SEVERITY_WARNING),
        "errors": sum(1 for outcome in outcomes if outcome.severity == R.SEVERITY_ERROR),
    }
    duration = time.perf_counter() - started
    logger.info("合法性校验完成：%s，耗时 %.1f 秒", counts, duration)
    return ValidationRunResult(
        rows=rows,
        outcomes=outcomes,
        index_path=index_path,
        counts=counts,
        duration_s=duration,
    )
