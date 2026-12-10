# -*- coding: utf-8 -*-

# PATH: tests/integration/test_preprocess.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 预处理板块端到端测试（合成数据，不读取真实患者数据）。

"""
    预处理板块集成测试：
        1) 在临时数据根中生成合成 CGM 文件（5 分钟、1 分钟 SPIKE/HOLD、全 0、过短、映射表）；
        2) 调用 scripts/start_preprocess.py 运行整个板块；
        3) 校验输出文件、CSV 格式、日志状态、QC/manifest/checksums，以及源文件未被修改。

    运行：python -m unittest discover -s tests -p "test_*.py" -v
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook

REPO_ROOT = Path(__file__).resolve().parents[2]
TIME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
VALUE_PATTERN = re.compile(r"^-?\d+\.\d$")


# 生成 CSV 文件（header + rows）
def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


# 生成 xlsx 文件（表头 + 数据行）
def write_xlsx(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    workbook.save(path)


# 生成 5 分钟时间戳序列
def five_min_times(count: int) -> list[datetime]:
    start = datetime(2025, 1, 1, 0, 0, 0)
    return [start + timedelta(minutes=5 * index) for index in range(count)]


# 生成 1 分钟时间戳序列
def one_min_times(count: int) -> list[datetime]:
    start = datetime(2025, 1, 1, 0, 0, 0)
    return [start + timedelta(minutes=index) for index in range(count)]


# 构造测试用数据根与配置文件；返回 config_path（max_workers 可覆盖并行数）
def build_fixtures(data_root: Path, max_workers: int = 1) -> Path:
    batch_dir = data_root / "00_original" / "BATCH_A"
    batch_dir.mkdir(parents=True, exist_ok=True)

    # 1) 5 分钟 CSV（t/v 表头）
    rows = [[time.strftime("%Y-%m-%d %H:%M:%S"), f"{6.0 + index * 0.1:.1f}"]
            for index, time in enumerate(five_min_times(12))]
    write_csv(batch_dir / "five_tv.csv", ["t", "v"], rows)

    # 2) 5 分钟 xlsx（中文表头）
    write_xlsx(
        batch_dir / "five_cn.xlsx",
        ["日期时间(时分秒)", "血糖值"],
        [[time.strftime("%Y-%m-%d %H:%M:%S"), 5.0 + index * 0.2]
         for index, time in enumerate(five_min_times(12))],
    )

    # 3) 1 分钟 SPIKE：每 5 行只有第 5 行有读数（相位 4）
    spike_rows = []
    for index, time in enumerate(one_min_times(60)):
        value = round(6.0 + (index // 5) * 0.1, 1) if index % 5 == 4 else 0
        spike_rows.append([time.strftime("%Y-%m-%d %H:%M:%S"), value])
    write_xlsx(batch_dir / "one_min_spike.xlsx", ["t", "v"], spike_rows)

    # 4) 1 分钟 HOLD：每个报告值重复 5 行（变化发生在相位 0）
    hold_rows = []
    for index, time in enumerate(one_min_times(60)):
        value = round(7.0 + (index // 5) * 0.1, 1)
        hold_rows.append([time.strftime("%Y-%m-%d %H:%M:%S"), value])
    write_xlsx(batch_dir / "one_min_hold.xlsx", ["t", "v"], hold_rows)

    # 5) 全 0 文件：应被 DISCARDED_ALL_ZERO_GLUCOSE
    write_csv(
        batch_dir / "all_zero.csv",
        ["t", "v"],
        [[time.strftime("%Y-%m-%d %H:%M:%S"), 0] for time in five_min_times(20)],
    )

    # 6) 有效行不足：应被 DISCARDED_TOO_FEW_VALID_ROWS
    write_csv(
        batch_dir / "short.csv",
        ["t", "v"],
        [[time.strftime("%Y-%m-%d %H:%M:%S"), 6.1] for time in five_min_times(3)],
    )

    # 7) 非 CGM 映射表：应被 SKIPPED_NON_CGM
    write_csv(batch_dir / "mapping.csv", ["住院号", "序号"], [["P0001", 1], ["P0002", 2]])

    config_path = data_root / "preprocess_test.yaml"
    config_path.write_text(
        "\n".join(
            [
                f'data_root: "{data_root.as_posix()}"',
                'input_root: "00_original"',
                'output_root: "01_database"',
                "batches:",
                "  - name: BATCH_A",
                "    subdir: BATCH_A",
                "    output_subdir: BATCH_A/batch01",
                '    description: "合成数据测试批次"',
                "    expected_cadence_seconds: 300",
                "valid_row_min: 5",
                'output_header: ["timestamp", "value"]',
                "value_decimals: 1",
                "phase_min_concentration: 0.95",
                "multi_value_max_ratio: 0.01",
                'multi_value_policy: "discard"',
                'clock_policy: "reconstruct"',
                "max_workers: " + str(max_workers),
                'log_level: "INFO"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return config_path


# 计算目录下所有文件的 SHA-256（用于验证源文件未被修改）
def hash_tree(root: Path) -> dict[str, str]:
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


class PreprocessIntegrationTest(unittest.TestCase):
    """预处理板块端到端测试。"""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="cgmlib_preprocess_")
        self.data_root = Path(self.temp_dir.name)
        self.config_path = build_fixtures(self.data_root)
        self.input_root = self.data_root / "00_original"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # 运行启动脚本并返回 CompletedProcess（可指定配置文件）
    def run_script(self, *extra_args: str, config: Path | None = None) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env.pop("CML_DATA_ROOT", None)
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "start_preprocess.py"),
             "--config", str(config or self.config_path), *extra_args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )

    # 主流程：源文件不变、输出/日志/QC/manifest 全部符合契约
    def test_preprocess_end_to_end(self) -> None:
        before = hash_tree(self.input_root)
        result = self.run_script()
        self.assertEqual(result.returncode, 0, msg=f"stdout={result.stdout}\nstderr={result.stderr}")
        self.assertEqual(hash_tree(self.input_root), before, "源文件不应被修改")

        output_dir = self.data_root / "01_database" / "BATCH_A" / "batch01"
        expected = {"five_tv_CLEANED.csv", "five_cn_CLEANED.csv",
                    "one_min_spike_CLEANED.csv", "one_min_hold_CLEANED.csv"}
        produced = {path.name for path in output_dir.glob("*_CLEANED.csv")}
        self.assertEqual(produced, expected)

        # CSV 契约：表头、时间格式、数值 1 位小数
        with (output_dir / "five_tv_CLEANED.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0], ["timestamp", "value"])
        self.assertEqual(len(rows) - 1, 12)
        for time_text, value_text in rows[1:]:
            self.assertRegex(time_text, TIME_PATTERN)
            self.assertRegex(value_text, VALUE_PATTERN)

        # 任务目录：日志 / QC / manifest / checksums
        job_dirs = list((self.data_root / "01_database" / "_meta").glob("preprocess_*"))
        self.assertEqual(len(job_dirs), 1)
        job_dir = job_dirs[0]
        log_files = list((job_dir / "logs").glob("*.log"))
        self.assertEqual(len(log_files), 1)
        log_text = log_files[0].read_text(encoding="utf-8")
        for status in ("5MIN_KEPT", "1MIN_SPIKE_NORMALIZED", "1MIN_HOLD_NORMALIZED",
                       "DISCARDED_ALL_ZERO_GLUCOSE", "DISCARDED_TOO_FEW_VALID_ROWS", "SKIPPED_NON_CGM"):
            self.assertIn(status, log_text)

        qc_path = job_dir / "qc" / "qc_records.jsonl"
        self.assertTrue(qc_path.is_file())
        qc_records = [json.loads(line) for line in qc_path.read_text(encoding="utf-8").splitlines() if line]
        self.assertTrue(any(item.get("record_type") == "batch_summary" for item in qc_records))
        self.assertTrue((job_dir / "qc" / "qc_summary.json").is_file())

        manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["stage"], "preprocess")
        self.assertEqual(len(manifest["output_hashes"]), 4)
        self.assertTrue((job_dir / "checksums.sha256").is_file())

    # dry-run：只检查配置与文件数量，不写任何输出
    def test_dry_run_writes_nothing(self) -> None:
        result = self.run_script("--dry-run")
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertFalse((self.data_root / "01_database").exists())

    # 并行模式（2 个进程）结果应与串行一致
    def test_parallel_run(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cgmlib_preprocess_par_") as temp:
            root = Path(temp)
            config = build_fixtures(root, max_workers=2)
            result = self.run_script(config=config)
            self.assertEqual(result.returncode, 0, msg=f"stdout={result.stdout}\nstderr={result.stderr}")
            output_dir = root / "01_database" / "BATCH_A" / "batch01"
            produced = {path.name for path in output_dir.glob("*_CLEANED.csv")}
            self.assertEqual(
                produced,
                {"five_tv_CLEANED.csv", "five_cn_CLEANED.csv",
                 "one_min_spike_CLEANED.csv", "one_min_hold_CLEANED.csv"},
            )


if __name__ == "__main__":
    unittest.main()
