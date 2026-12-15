# -*- coding: utf-8 -*-

# PATH: tests/integration/test_compute_window.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: window 层集成测试：合成 SQLite 六列索引 + Parquet，验证锚点与切片。

"""
    合成数据集成测试：
        - 构造六列 cgm_index（一条有泵、一条无泵）；
        - 构造对应 Parquet（timestamp/value）；
        - 验证 SQLite/Parquet 只读一次、锚点正确、窗口切片正确、泵缺失跳过。
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from cgmlib.compute.window.anchors import load_index_records, load_window_context
from cgmlib.compute.window.planner import (
    SKIP_MISSING_PUMP,
    plan_daily_windows,
    plan_windows,
)
from cgmlib.compute.window.slicer import selected_arrays, slice_windows
from cgmlib.compute.window.spec import default_daily_specs, default_window_specs

BASE = datetime(2025, 1, 1, 0, 0, 0)


# 写一个 5 分钟 Parquet（timestamp/value）
def write_parquet(path: Path, timestamps: list[datetime], values: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "timestamp": pa.array(timestamps, type=pa.timestamp("us")),
            "value": pa.array(values, type=pa.float64()),
        }
    )
    pq.write_table(table, path)


# 写六列 SQLite 索引
def write_index(path: Path, rows: list[tuple[str, str, str, str, str, str]]) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            """
            CREATE TABLE cgm_index (
                patient_id TEXT NOT NULL,
                admission_time TEXT NOT NULL,
                discharge_time TEXT NOT NULL,
                pump_start_time TEXT,
                pump_end_time TEXT,
                p_file_relative_path TEXT NOT NULL
            )
            """
        )
        connection.executemany("INSERT INTO cgm_index VALUES (?,?,?,?,?,?)", rows)
        connection.commit()
    finally:
        connection.close()


class WindowIntegrationTest(unittest.TestCase):
    def test_index_parquet_context_plan_and_slice(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data_root = root / "data"
            data_root.mkdir()
            run_dir = data_root / "02_requests" / "X" / "_validated" / "RL_TEST"
            timestamps = [BASE + timedelta(minutes=5 * index) for index in range(49)]
            values = [6.0 + index * 0.1 for index in range(49)]
            p1 = "02_requests/X/_validated/RL_TEST/parquet/P1_CLEANED.parquet"
            p2 = "02_requests/X/_validated/RL_TEST/parquet/P2_CLEANED.parquet"
            write_parquet(data_root / p1, timestamps, values)
            write_parquet(data_root / p2, timestamps, values)
            write_index(
                run_dir / "index.sqlite",
                [
                    (
                        "P0001", "2024-12-31 20:00:00", "2025-01-01 03:00:00",
                        "2025-01-01 00:10:00", "2025-01-01 02:10:00", p1,
                    ),
                    (
                        "P0002", "2024-12-31 20:00:00", "2025-01-01 03:00:00",
                        "", "", p2,
                    ),
                ],
            )
            records = load_index_records(run_dir / "index.sqlite")
            self.assertEqual(len(records), 2)

            specs = default_window_specs()
            # 第一条：有泵
            anchors, series = load_window_context(data_root, records[0])
            self.assertEqual(anchors.cgm_first, BASE)
            self.assertEqual(anchors.cgm_last, BASE + timedelta(hours=4))
            self.assertEqual(anchors.cgm_record_end, BASE + timedelta(hours=4, minutes=5))
            self.assertEqual(anchors.cgm_last, series.last_timestamp)
            self.assertEqual(anchors.pump_start, BASE + timedelta(minutes=10))
            bounds = plan_windows(specs, anchors)
            slices = slice_windows(series, bounds)
            by_id = {item.window_id: item for item in slices}
            self.assertEqual(by_id["DAY_ALL"].n_points, 49)
            # DAY01_03: [0,72h) 包含全部 49 点（最后 4h）
            self.assertEqual(by_id["DAY01_03"].n_points, 49)
            # PRE_DISCHARGE_1D: [D-24h, D)，D=03:00；0..4h 中只包含 00:00..02:55（36 点），03:00 归出院后
            self.assertEqual(by_id["PRE_DISCHARGE_1D"].n_points, 36)
            # PUMP: [00:10, 02:10) 不含 02:10 → 分钟 10..125 共 24 点
            self.assertEqual(by_id["PUMP"].n_points, 24)
            pump_ts, _ = selected_arrays(series, by_id["PUMP"].selection)
            self.assertEqual(pump_ts[0], BASE + timedelta(minutes=10))
            self.assertEqual(pump_ts[-1], BASE + timedelta(minutes=125))
            # Full7 PUMP_D1 = [00:10, 次日 00:10)：包含 00:10..04:00 共 47 点；PUMP_D3 无数据
            self.assertEqual(by_id["PUMP_D1"].n_points, 47)
            pump_d1_ts, _ = selected_arrays(series, by_id["PUMP_D1"].selection)
            self.assertEqual(pump_d1_ts[0], BASE + timedelta(minutes=10))
            self.assertEqual(by_id["PUMP_D3"].n_points, 0)

            # Daily 窗口族：CGM 14 天；出院后至少 7 天；D1 从 03:00 开始
            daily_bounds = plan_daily_windows(default_daily_specs(), anchors)
            daily_slices = {item.window_id: item for item in slice_windows(series, daily_bounds)}
            self.assertEqual(len(daily_bounds), 21)
            self.assertEqual(daily_slices["CGM_DAY_01"].n_points, 49)
            self.assertEqual(daily_slices["CGM_DAY_02"].n_points, 0)
            self.assertEqual(daily_slices["POST_DISCHARGE_DAY_01"].n_points, 13)
            self.assertEqual(daily_slices["POST_DISCHARGE_DAY_02"].n_points, 0)

            # 第二条：无泵，PUMP/PUMP_D1/PUMP_D3 跳过
            anchors2, series2 = load_window_context(data_root, records[1])
            self.assertIsNone(anchors2.pump_start)
            self.assertIsNone(anchors2.pump_end)
            bounds2 = plan_windows(specs, anchors2)
            by_id2 = {item.spec.window_id: item for item in bounds2}
            self.assertTrue(by_id2["PUMP"].skipped)
            self.assertEqual(by_id2["PUMP"].skip_reason, SKIP_MISSING_PUMP)
            self.assertTrue(by_id2["PUMP_D1"].skipped)
            self.assertTrue(by_id2["PUMP_D3"].skipped)
            slices2 = slice_windows(series2, bounds2)
            self.assertEqual(next(x for x in slices2 if x.window_id == "PUMP").n_points, 0)


if __name__ == "__main__":
    unittest.main()
