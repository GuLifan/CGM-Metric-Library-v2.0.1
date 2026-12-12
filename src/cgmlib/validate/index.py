# -*- coding: utf-8 -*-

# PATH: src/cgmlib/validate/index.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 生成只含六个业务列的 SQLite 计算索引。

"""
    生成 SQLite 计算索引：
        - 表 cgm_index 只包含六列：
            patient_id,
            admission_time,
            discharge_time,
            pump_start_time,
            pump_end_time,
            p_file_relative_path
        - 时间统一为 YYYY-MM-DD HH:MM:SS（pump 可为空字符串）；
        - p_file_relative_path 相对 data_root，指向已生成的 Parquet；
        - 仅写入通过 request 行校验 + CGM 文件校验 + Parquet 转换成功的记录。
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from ..core.errors import FileProcessError
from . import rules as R
from .config import ValidateConfig
from .models import RowOutcome

TABLE_NAME = "cgm_index"
INDEX_COLUMNS: tuple[str, ...] = (
    "patient_id",
    "admission_time",
    "discharge_time",
    "pump_start_time",
    "pump_end_time",
    "p_file_relative_path",
)


# 创建/覆盖 SQLite 索引；返回索引路径
def build_index(outcomes: list[RowOutcome], config: ValidateConfig) -> Path:
    records = [
        outcome
        for outcome in outcomes
        if outcome.usable
        and outcome.p_file_relative_path
        and outcome.request.usable
    ]
    if not records:
        raise FileProcessError(R.NO_USABLE_ROWS, "没有任何通过校验并可写入索引的记录")

    config.index_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = config.index_path.with_name(config.index_path.name + ".tmp")
    temp_path.unlink(missing_ok=True)
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(temp_path)
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.execute(
            f"""
            CREATE TABLE {TABLE_NAME} (
                patient_id TEXT NOT NULL,
                admission_time TEXT NOT NULL,
                discharge_time TEXT NOT NULL,
                pump_start_time TEXT,
                pump_end_time TEXT,
                p_file_relative_path TEXT NOT NULL
            )
            """
        )
        placeholders = ",".join("?" for _ in INDEX_COLUMNS)
        connection.executemany(
            f"INSERT INTO {TABLE_NAME} ({','.join(INDEX_COLUMNS)}) VALUES ({placeholders})",
            [
                (
                    outcome.request.patient_id,
                    outcome.request.admission_time,
                    outcome.request.discharge_time,
                    outcome.request.pump_start_time,
                    outcome.request.pump_end_time,
                    outcome.p_file_relative_path,
                )
                for outcome in records
            ],
        )
        connection.execute(f"CREATE INDEX idx_patient_id ON {TABLE_NAME}(patient_id)")
        connection.execute(f"CREATE INDEX idx_p_file ON {TABLE_NAME}(p_file_relative_path)")
        connection.commit()
        check = connection.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise OSError(f"SQLite integrity_check 失败：{check}")
        connection.close()
        connection = None
        os.replace(temp_path, config.index_path)
    except FileProcessError:
        raise
    except Exception as exc:
        if connection is not None:
            connection.close()
        temp_path.unlink(missing_ok=True)
        raise FileProcessError(R.NO_USABLE_ROWS, f"SQLite 索引生成失败：{exc}") from exc
    return config.index_path
