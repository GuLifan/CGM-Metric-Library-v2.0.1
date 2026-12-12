# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/report.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验报告、QC 汇总与 manifest 生成。

"""
    生成本阶段的可审阅产物：
        - reports/validation_report.csv：一行一条 request 记录（含失败原因）；
        - reports/manifest.json：输入、配置、统计、索引哈希；
        - reports/config_snapshot_<run_stamp>.yaml：本次使用的配置快照；
        - qc/*.jsonl/json：由入口脚本用 QcCollector 写出。
"""

from __future__ import annotations

import csv
import json
import os
import shutil
from pathlib import Path

from ..core.hashing import sha256_file
from ..core.io import atomic_write_text
from ..core.manifest import write_json
from . import rules as R
from .config import ValidateConfig
from .pipeline import ValidationRunResult

REPORT_COLUMNS: tuple[str, ...] = (
    "row_number",
    "patient_id",
    "admission_time",
    "discharge_time",
    "pump_start_time",
    "pump_end_time",
    "file_relative_path",
    "p_file_relative_path",
    "request_status",
    "cgm_status",
    "severity",
    "message",
)


# 写“软错误 CGM”专门 QC：24 个文件报 ERROR 但保留，供计算阶段兜底
def write_soft_error_qc(  # noqa: PLR0913 - 报告字段较多，集中构造更清晰
    config: ValidateConfig, result: ValidationRunResult
) -> tuple[Path, Path]:
    soft_outcomes = [
        outcome
        for outcome in result.outcomes
        if outcome.cgm is not None and outcome.cgm.retainable and not outcome.cgm.valid
    ]
    qc_dir = config.qc_dir / "soft_error_cgm"
    qc_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = qc_dir / "soft_error_cgm_qc.jsonl"
    summary_path = qc_dir / "soft_error_cgm_summary.csv"
    records: list[dict[str, object]] = []
    for outcome in soft_outcomes:
        cgm = outcome.cgm
        assert cgm is not None
        records.append(
            {
                "row_number": outcome.request.row_number,
                "patient_id": outcome.request.patient_id,
                "file_relative_path": outcome.request.file_relative_path,
                "p_file_relative_path": outcome.p_file_relative_path,
                "cgm_status": cgm.status,
                "severity": outcome.severity,
                "message": outcome.message,
                "rows_total": cgm.rows_total,
                "rows_valid": cgm.rows_valid,
                "bad_intervals": cgm.bad_intervals,
                "non_monotonic": cgm.non_monotonic,
                "interval_min_s": cgm.interval_min_s,
                "interval_max_s": cgm.interval_max_s,
                "examples": cgm.examples,
            }
        )
    atomic_write_text(
        jsonl_path,
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
    )
    summary_columns = [
        "row_number",
        "patient_id",
        "file_relative_path",
        "p_file_relative_path",
        "cgm_status",
        "severity",
        "message",
        "rows_total",
        "rows_valid",
        "bad_intervals",
        "non_monotonic",
        "interval_min_s",
        "interval_max_s",
        "examples",
    ]
    temp_path = summary_path.with_name(summary_path.name + ".tmp")
    with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_columns)
        writer.writeheader()
        for record in records:
            row = dict(record)
            row["examples"] = " | ".join(row["examples"])
            writer.writerow({column: row.get(column, "") for column in summary_columns})
    os.replace(temp_path, summary_path)
    return jsonl_path, summary_path


# 写请求行校验报告（UTF-8-SIG，Excel 可直接打开）
def write_validation_report(
    config: ValidateConfig, result: ValidationRunResult
) -> Path:
    path = config.reports_dir / "validation_report.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REPORT_COLUMNS)
        writer.writeheader()
        for outcome in result.outcomes:
            request = outcome.request
            writer.writerow(
                {
                    "row_number": request.row_number,
                    "patient_id": request.patient_id,
                    "admission_time": request.admission_time,
                    "discharge_time": request.discharge_time,
                    "pump_start_time": request.pump_start_time,
                    "pump_end_time": request.pump_end_time,
                    "file_relative_path": request.file_relative_path,
                    "p_file_relative_path": outcome.p_file_relative_path or "",
                    "request_status": request.status,
                    "cgm_status": outcome.cgm.status if outcome.cgm else "",
                    "severity": outcome.severity,
                    "message": outcome.message,
                }
            )
    os.replace(temp_path, path)
    return path


# 复制配置快照到 reports/，用于追溯本次实际使用配置
def write_config_snapshot(config: ValidateConfig, run_stamp: str) -> Path:
    target = config.reports_dir / f"config_snapshot_{run_stamp}.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(config.config_path, target)
    return target


# 写 manifest（输入 hash、统计、索引 hash、配置快照）
def write_manifest(
    config: ValidateConfig,
    result: ValidationRunResult,
    *,
    run_stamp: str,
    log_path: Path,
    qc_records: int,
    config_snapshot: Path,
    fatal: bool = False,
    fatal_message: str = "",
) -> Path:
    manifest = {
        "stage": "validate",
        "version": R.VERSION,
        "reviser": R.REVISER,
        "revision_date": R.REVISION_DATE,
        "run_stamp": run_stamp,
        "fatal": fatal,
        "fatal_message": fatal_message,
        "data_root": str(config.data_root),
        "request_list_path": str(config.request_list_path),
        "request_list_sha256": sha256_file(config.request_list_path),
        "request_list_size": config.request_list_path.stat().st_size,
        "run_dir": str(config.run_dir),
        "parquet_root": str(config.parquet_root),
        "index_path": str(config.index_path) if config.index_path.exists() else "",
        "index_sha256": sha256_file(config.index_path) if config.index_path.exists() else "",
        "log_path": str(log_path),
        "config_path": str(config.config_path),
        "config_snapshot": str(config_snapshot),
        "config_sha256": sha256_file(config_snapshot),
        "config": config.snapshot(),
        "counts": result.counts,
        "duration_s": round(result.duration_s, 3),
        "qc_records": qc_records,
        "schema": {
            "parquet": ["timestamp: timestamp[us]", "value: double"],
            "sqlite_table": "cgm_index",
            "sqlite_columns": [
                "patient_id",
                "admission_time",
                "discharge_time",
                "pump_start_time",
                "pump_end_time",
                "p_file_relative_path",
            ],
        },
    }
    path = config.reports_dir / "manifest.json"
    return write_json(path, manifest)


# 写一份人类可读的 QC 汇总
def write_qc_summary(
    config: ValidateConfig,
    result: ValidationRunResult,
    *,
    run_stamp: str,
    fatal: bool = False,
    fatal_message: str = "",
) -> Path:
    payload = {
        "stage": "validate",
        "run_stamp": run_stamp,
        "fatal": fatal,
        "fatal_message": fatal_message,
        "counts": result.counts,
        "duration_s": round(result.duration_s, 3),
    }
    path = config.qc_dir / "qc_summary.json"
    return write_json(path, payload)
