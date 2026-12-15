# -*- coding: utf-8 -*-

# PATH: tests/unit/test_validate.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验阶段单元测试（合成数据，不读取真实患者数据）。

"""
    覆盖：
        - request list 文件名/首列/必需列/中文/重复路径/缺失泵列；
        - CGM CSV 表头、5 分钟节奏、非单调、空值；
        - Parquet 生成；
        - SQLite 六列索引。
"""

from __future__ import annotations

import csv
import logging
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from cgmlib.core.errors import FileProcessError
from cgmlib.core.quality import QcCollector
from cgmlib.validate import rules as R
from cgmlib.validate.config import load_config
from cgmlib.validate.data_check import check_cgm_csv
from cgmlib.validate.pipeline import run_validation
from cgmlib.validate.request_list import (
    normalize_file_relative_path,
    normalize_request_time,
    validate_request_list,
)

HEADER = [
    "patient_id", "admission_time", "discharge_time",
    "pump_start_time", "pump_end_time", "file_relative_path",
]


# 写 CSV（UTF-8-SIG）
def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


# 写 5 分钟 CGM CSV
def write_cgm(
    path: Path,
    *,
    count: int = 8,
    interval_minutes: int = 5,
    first: datetime | None = None,
) -> None:
    start = first or datetime(2025, 1, 1, 0, 0, 0)
    rows = [
        [
            (start + timedelta(minutes=interval_minutes * index)).strftime("%Y-%m-%d %H:%M:%S"),
            f"{6.0 + index * 0.1:.1f}",
        ]
        for index in range(count)
    ]
    write_csv(path, ["timestamp", "value"], rows)


class ValidateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.config_path = self.root / "validate.yaml"

    def tearDown(self) -> None:
        self.temp.cleanup()

    # 在 data_root 中创建 request list 与配置；返回配置对象
    def _make_config(self, request_name: str = "RL_TEST.csv", header: list[str] | None = None, rows: list[list[object]] | None = None):
        header = header or HEADER
        rows = rows or []
        request_path = self.data_root / "02_requests" / request_name
        write_csv(request_path, header, rows)
        self.config_path.write_text(
            "\n".join(
                [
                    f'data_root: "{self.data_root.as_posix()}"',
                    f'request_list_path: "02_requests/{request_name}"',
                    'output_root: "02_requests/_validated"',
                    "request_list:",
                    '  filename_prefix: "RL_"',
                    "cgm_csv:",
                    '  header: ["timestamp", "value"]',
                    "  cadence_seconds: 300",
                    "  cadence_tolerance_seconds: 3",
                    "  min_rows: 5",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return load_config(self.config_path)

    # 构造 logger 与 QC
    def _logger_qc(self):
        logger = logging.getLogger("test.validate")
        logger.addHandler(logging.NullHandler())
        logger.setLevel(logging.INFO)
        qc = QcCollector(self.root / "qc" / "qc_records.jsonl")
        return logger, qc

    def test_request_time_normalization(self) -> None:
        self.assertEqual(normalize_request_time("2025/1/2 3:04:05"), "2025-01-02 03:04:05")
        self.assertEqual(normalize_request_time("2025-01-02 03:04"), "2025-01-02 03:04:00")
        self.assertEqual(normalize_request_time("2025-01-02"), "2025-01-02 12:00:00")
        self.assertIsNone(normalize_request_time("not-a-time"))

    def test_path_traversal_and_absolute_rejected(self) -> None:
        config = self._make_config()
        for value in ("../x.csv", "/abs/x.csv", "C:/x.csv", "01_database/a.txt"):
            normalized, reason = normalize_file_relative_path(value, config)
            self.assertIsNone(normalized)
            self.assertIsNotNone(reason)

    def test_valid_row_generates_parquet_and_six_column_index(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "batch01" / "A_CLEANED.csv"
        write_cgm(cgm)
        config = self._make_config(
            rows=[["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "", "", "01_database/B/batch01/A_CLEANED.csv"]]
        )
        logger, qc = self._logger_qc()
        result = run_validation(config, logger, qc)
        self.assertEqual(result.counts["index_rows"], 1)
        self.assertIsNotNone(result.index_path)
        self.assertTrue(result.outcomes[0].cgm is not None)
        parquet = self.data_root / result.outcomes[0].p_file_relative_path
        self.assertTrue(parquet.is_file())
        self.assertEqual(parquet.parent, config.parquet_root)

        import sqlite3
        conn = sqlite3.connect(result.index_path)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(cgm_index)")]
        rows = conn.execute("SELECT * FROM cgm_index").fetchall()
        conn.close()
        self.assertEqual(columns, list(R.INDEX_COLUMNS) if hasattr(R, "INDEX_COLUMNS") else [
            "patient_id", "admission_time", "discharge_time",
            "pump_start_time", "pump_end_time", "p_file_relative_path",
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "P0001")

    def test_bad_filename_prefix_is_fatal(self) -> None:
        config = self._make_config(request_name="BAD_TEST.csv", rows=[])
        logger, qc = self._logger_qc()
        with self.assertRaises(FileProcessError) as context:
            validate_request_list(config, logger, qc)
        self.assertEqual(context.exception.status_code, R.RL_FILENAME_PREFIX_INVALID)

    def test_first_column_must_patient_id(self) -> None:
        config = self._make_config(
            header=["id", "admission_time", "discharge_time", "file_relative_path"],
            rows=[["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "x.csv"]],
        )
        logger, qc = self._logger_qc()
        with self.assertRaises(FileProcessError) as context:
            validate_request_list(config, logger, qc)
        self.assertEqual(context.exception.status_code, R.RL_HEADER_FIRST_COLUMN)

    def test_chinese_content_warning(self) -> None:
        config = self._make_config(
            rows=[["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "", "", "中文路径.csv"]]
        )
        logger, qc = self._logger_qc()
        rows = validate_request_list(config, logger, qc)
        self.assertEqual(len(rows), 1)
        statuses = {record["status"] for record in qc.records if record.get("stage") == "request_list"}
        self.assertIn(R.RL_CONTENT_CHINESE, statuses)

    def test_missing_required_column_skips_rows(self) -> None:
        config = self._make_config(
            header=["patient_id", "admission_time", "discharge_time"],
            rows=[["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00"]],
        )
        logger, qc = self._logger_qc()
        rows = validate_request_list(config, logger, qc)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0].usable)
        self.assertEqual(rows[0].status, R.RL_ROW_MISSING_FIELD)

    def test_duplicate_file_path_keeps_first(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "A_CLEANED.csv"
        write_cgm(cgm)
        config = self._make_config(
            rows=[
                ["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "", "", "01_database/B/A_CLEANED.csv"],
                ["P0002", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "", "", "01_database/B/A_CLEANED.csv"],
            ]
        )
        logger, qc = self._logger_qc()
        rows = validate_request_list(config, logger, qc)
        self.assertTrue(rows[0].usable)
        self.assertEqual(rows[1].status, R.RL_ROW_DUPLICATE_FILE_PATH)
        self.assertFalse(rows[1].usable)

    def test_bad_interval_invalidates_file(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "BAD_CLEANED.csv"
        # 第 3 个点间隔 10 分钟，超出 ±3 秒
        rows = []
        start = datetime(2025, 1, 1, 0, 0, 0)
        for index in range(6):
            minutes = 5 * index if index < 2 else 5 * index + 5
            rows.append([(start + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S"), "6.0"])
        write_csv(cgm, ["timestamp", "value"], rows)
        config = self._make_config()
        result = check_cgm_csv(cgm, config)
        self.assertFalse(result.valid)
        self.assertTrue(result.retainable)
        self.assertEqual(result.status, R.CG_BAD_INTERVAL)

    def test_bad_header_invalidates_file(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "H_CLEANED.csv"
        write_csv(cgm, ["time", "v"], [["2025-01-01 00:00:00", "6.0"]])
        config = self._make_config()
        result = check_cgm_csv(cgm, config)
        self.assertFalse(result.valid)
        self.assertEqual(result.status, R.CG_HEADER_INVALID)

    def test_empty_value_invalidates_file(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "E_CLEANED.csv"
        rows = [
            ["2025-01-01 00:00:00", "6.0"],
            ["2025-01-01 00:05:00", ""],
            ["2025-01-01 00:10:00", "6.2"],
            ["2025-01-01 00:15:00", "6.3"],
            ["2025-01-01 00:20:00", "6.4"],
        ]
        write_csv(cgm, ["timestamp", "value"], rows)
        config = self._make_config()
        result = check_cgm_csv(cgm, config)
        self.assertFalse(result.valid)
        self.assertFalse(result.retainable)
        self.assertGreater(result.empty_values, 0)

    def test_missing_pump_columns_is_warning_and_index_blank(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "A_CLEANED.csv"
        write_cgm(cgm)
        config = self._make_config(
            header=["patient_id", "admission_time", "discharge_time", "file_relative_path"],
            rows=[["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "01_database/B/A_CLEANED.csv"]],
        )
        logger, qc = self._logger_qc()
        result = run_validation(config, logger, qc)
        self.assertEqual(result.counts["index_rows"], 1)
        import sqlite3
        conn = sqlite3.connect(result.index_path)
        row = conn.execute("SELECT pump_start_time, pump_end_time FROM cgm_index").fetchone()
        conn.close()
        self.assertEqual(row, ("", ""))

    def test_pump_time_order_is_blanked_but_record_kept(self) -> None:
        cgm = self.data_root / "01_database" / "B" / "A_CLEANED.csv"
        write_cgm(cgm)
        config = self._make_config(
            rows=[
                [
                    "P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00",
                    "2025-01-01 00:30:00", "2025-01-01 00:10:00",
                    "01_database/B/A_CLEANED.csv",
                ]
            ]
        )
        logger, qc = self._logger_qc()
        rows = validate_request_list(config, logger, qc)
        self.assertTrue(rows[0].usable)
        self.assertEqual(rows[0].status, R.RL_ROW_PUMP_TIME_ORDER_BLANKED)
        self.assertEqual(rows[0].severity, R.SEVERITY_ERROR)
        self.assertEqual(rows[0].pump_start_time, "")
        self.assertEqual(rows[0].pump_end_time, "")

        result = run_validation(config, logger, qc)
        self.assertEqual(result.counts["index_rows"], 1)
        self.assertEqual(result.counts["errors"], 1)
        import sqlite3
        conn = sqlite3.connect(result.index_path)
        row = conn.execute("SELECT pump_start_time, pump_end_time FROM cgm_index").fetchone()
        conn.close()
        self.assertEqual(row, ("", ""))

    def test_overfull_cleaned_five_minute_slot_is_error05_fallback(self) -> None:
        # clean 5min 兜底：首个 5min 槽内 6 个不同时间戳（50s 间隔）→ ERROR05 语义硬错误
        overfull = self.data_root / "01_database" / "B" / "OVER_CLEANED.csv"
        start = datetime(2025, 1, 1, 0, 0, 0)
        rows = [
            [(start + timedelta(seconds=50 * index)).strftime("%Y-%m-%d %H:%M:%S"), "6.0"]
            for index in range(6)
        ]
        write_csv(overfull, ["timestamp", "value"], rows)
        config = self._make_config(
            rows=[
                ["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00",
                 "", "", "01_database/B/A_CLEANED.csv"],
                ["P0002", "2025-01-01 00:00:00", "2025-01-01 01:00:00",
                 "", "", "01_database/B/OVER_CLEANED.csv"],
            ]
        )
        good = self.data_root / "01_database" / "B" / "A_CLEANED.csv"
        write_cgm(good)

        result = check_cgm_csv(overfull, config)
        self.assertFalse(result.valid)
        self.assertFalse(result.retainable)
        self.assertEqual(result.status, R.CG_OVERFULL_SLOT)
        self.assertEqual(result.hard_errors, 1)
        self.assertIn("ERROR05", result.message)
        self.assertIn("过满槽", result.message)

        # 同槽恰好 5 个不同时间戳不触发过满槽；仍按软错误保留
        exactly_five = self.data_root / "01_database" / "B" / "FIVE_CLEANED.csv"
        offsets = [0, 60, 120, 180, 240, 300]
        write_csv(
            exactly_five,
            ["timestamp", "value"],
            [
                [(start + timedelta(seconds=offset)).strftime("%Y-%m-%d %H:%M:%S"), "6.0"]
                for offset in offsets
            ],
        )
        five = check_cgm_csv(exactly_five, config)
        self.assertTrue(five.retainable)
        self.assertEqual(five.status, R.CG_BAD_INTERVAL)

        # 批次中一个过满槽文件被跳过，其余文件正常入索引；errors 计 1
        logger, qc = self._logger_qc()
        outcome = run_validation(config, logger, qc)
        self.assertEqual(outcome.counts["index_rows"], 1)
        self.assertEqual(outcome.counts["errors"], 1)
        self.assertEqual(outcome.outcomes[1].status, R.CG_OVERFULL_SLOT)
        self.assertEqual(outcome.outcomes[1].severity, R.SEVERITY_ERROR)
        self.assertIsNone(outcome.outcomes[1].p_file_relative_path)


if __name__ == "__main__":
    unittest.main()
