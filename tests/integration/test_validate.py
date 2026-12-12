# -*- coding: utf-8 -*-

# PATH: tests/integration/test_validate.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-12 LIFANGU
# INTRODUCTION: 合法性校验阶段端到端测试（合成数据，不读取真实患者数据）。

"""
    端到端验证：
        - 通过入口脚本运行合法 request list + CGM CSV；
        - 检查 Parquet、SQLite 六列索引、validation_report、QC、manifest；
        - 检查文件名不以 RL_ 开头时退出码为 2 且不生成索引。
"""

from __future__ import annotations

import csv
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "start_validate.py"
HEADER = [
    "patient_id", "admission_time", "discharge_time",
    "pump_start_time", "pump_end_time", "file_relative_path",
]


# 写 CSV
def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


# 写合法 5 分钟 CGM CSV
def write_cgm(path: Path, count: int = 12) -> None:
    start = datetime(2025, 1, 1, 0, 0, 0)
    rows = [
        [
            (start + timedelta(minutes=5 * index)).strftime("%Y-%m-%d %H:%M:%S"),
            f"{6.0 + index * 0.1:.1f}",
        ]
        for index in range(count)
    ]
    write_csv(path, ["timestamp", "value"], rows)


# 构造数据根与配置；返回配置路径
def build_fixture(root: Path, request_name: str = "RL_TEST.csv") -> Path:
    data_root = root / "data"
    cgm = data_root / "01_database" / "B" / "batch01" / "SAMPLE_CLEANED.csv"
    write_cgm(cgm)
    request_path = data_root / "02_requests" / request_name
    write_csv(
        request_path,
        HEADER,
        [["P0001", "2025-01-01 00:00:00", "2025-01-01 01:00:00", "", "", "01_database/B/batch01/SAMPLE_CLEANED.csv"]],
    )
    config = root / "validate.yaml"
    config.write_text(
        "\n".join(
            [
                f'data_root: "{data_root.as_posix()}"',
                f'request_list_path: "02_requests/{request_name}"',
                'output_root: "02_requests/_validated"',
                "request_list:",
                '  filename_prefix: "RL_"',
                "cgm_csv:",
                '  header: ["timestamp", "value"]',
                "  cadence_seconds: 300",
                "  cadence_tolerance_seconds: 3",
                "  min_rows: 5",
                "parquet:",
                '  compression: "snappy"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return config


class ValidateIntegrationTest(unittest.TestCase):
    def test_valid_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = build_fixture(root)
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--config", str(config)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            data_root = root / "data"
            run_dir = data_root / "02_requests" / "_validated" / "RL_TEST"
            self.assertTrue((run_dir / "index.sqlite").is_file())
            self.assertTrue((run_dir / "reports" / "validation_report.csv").is_file())
            self.assertTrue((run_dir / "reports" / "manifest.json").is_file())
            self.assertTrue((run_dir / "qc" / "qc_records.jsonl").is_file())

            conn = sqlite3.connect(run_dir / "index.sqlite")
            columns = [row[1] for row in conn.execute("PRAGMA table_info(cgm_index)")]
            rows = conn.execute("SELECT * FROM cgm_index").fetchall()
            conn.close()
            self.assertEqual(
                columns,
                [
                    "patient_id", "admission_time", "discharge_time",
                    "pump_start_time", "pump_end_time", "p_file_relative_path",
                ],
            )
            self.assertEqual(len(rows), 1)
            parquet = (root / "data" / rows[0][5]).resolve()
            self.assertTrue(parquet.is_file())
            self.assertEqual(parquet.parent, run_dir / "parquet")

            import pyarrow.parquet as pq
            table = pq.read_table(parquet)
            self.assertEqual(table.num_rows, 12)
            self.assertEqual(table.column_names, ["timestamp", "value"])
            self.assertEqual(table.schema.field("timestamp").type.__str__(), "timestamp[us]")
            self.assertEqual(table.schema.field("value").type.__str__(), "double")

    def test_soft_error_cgm_retained_with_flat_parquet_and_qc(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = build_fixture(root)
            data_root = root / "data"
            cgm = data_root / "01_database" / "B" / "batch01" / "SAMPLE_CLEANED.csv"
            # 制造 1 个 10 分钟间隔的软错误（不是硬错误）
            times = [datetime(2025, 1, 1, 0, 0, 0)]
            for index in range(1, 8):
                minutes = 5 * index if index < 3 else 5 * index + 5
                times.append(datetime(2025, 1, 1, 0, 0, 0) + timedelta(minutes=minutes))
            write_csv(
                cgm,
                ["timestamp", "value"],
                [[moment.strftime("%Y-%m-%d %H:%M:%S"), "6.0"] for moment in times],
            )
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--config", str(config)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            run_dir = data_root / "02_requests" / "_validated" / "RL_TEST"
            conn = sqlite3.connect(run_dir / "index.sqlite")
            rows = conn.execute("SELECT patient_id, p_file_relative_path FROM cgm_index").fetchall()
            conn.close()
            self.assertEqual(len(rows), 1)
            parquet = data_root / rows[0][1]
            self.assertTrue(parquet.is_file())
            self.assertEqual(parquet.parent, run_dir / "parquet")

            with (run_dir / "reports" / "validation_report.csv").open(
                encoding="utf-8-sig", newline=""
            ) as handle:
                report = list(csv.DictReader(handle))
            self.assertEqual(report[0]["severity"], "ERROR")
            self.assertEqual(report[0]["cgm_status"], "CG_BAD_INTERVAL")
            self.assertTrue(report[0]["p_file_relative_path"])

            soft_qc = run_dir / "qc" / "soft_error_cgm" / "soft_error_cgm_summary.csv"
            self.assertTrue(soft_qc.is_file())
            with soft_qc.open(encoding="utf-8-sig", newline="") as handle:
                soft_rows = list(csv.DictReader(handle))
            self.assertEqual(len(soft_rows), 1)
            self.assertEqual(soft_rows[0]["patient_id"], "P0001")

    def test_bad_prefix_exits_2_and_no_index(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = build_fixture(root, request_name="BAD_TEST.csv")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--config", str(config)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
            run_dir = root / "data" / "02_requests" / "_validated" / "BAD_TEST"
            self.assertFalse((run_dir / "index.sqlite").exists())
            self.assertTrue((run_dir / "reports" / "validation_report.csv").is_file())


if __name__ == "__main__":
    unittest.main()
