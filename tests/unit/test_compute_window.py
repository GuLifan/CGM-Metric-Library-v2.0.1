# -*- coding: utf-8 -*-

# PATH: tests/unit/test_compute_window.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-15 LIFANGU
# INTRODUCTION: window 层单元测试：MODE 解析、边界、切片、非单调与泵缺失。

"""
    覆盖：
        - 默认 18 个静态窗口 ID、6 个 MODE、2 个 Daily 窗口族；
        - 配置解析与非法配置校验；
        - 各 MODE 的边界（左闭右开、CGM_FULL 记录范围、无界窗口、泵 D1/D3）；
        - 单调/非单调序列切片；
        - 泵缺失跳过只记 INFO（无 WARNING/ERROR）；
        - 空窗口返回 0 点；
        - 首个有效正血糖锚点、T_last+5min 记录末界、Daily 展开。
"""

from __future__ import annotations

import logging
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from cgmlib.compute.window.anchors import build_anchors
from cgmlib.compute.window.models import (
    Anchors,
    CgmSeries,
    IndexRecord,
    WindowDataError,
    WindowSpec,
)
from cgmlib.compute.window.planner import (
    SKIP_INVALID_PUMP_RANGE,
    SKIP_MISSING_PUMP,
    plan_daily_windows,
    plan_windows,
    resolve_bounds,
)
from cgmlib.compute.window.slicer import select_window, selected_arrays, slice_windows
from cgmlib.compute.window.spec import (
    WindowMode,
    default_daily_specs,
    default_window_specs,
    load_daily_specs,
    load_window_specs,
    parse_daily_specs,
    parse_window_specs,
)
from cgmlib.core.errors import ConfigError

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = datetime(2025, 1, 1, 0, 0, 0)


# 构造等间隔序列（分钟）
def make_series(minutes: list[int], values: list[float] | None = None) -> CgmSeries:
    timestamps = tuple(BASE + timedelta(minutes=minute) for minute in minutes)
    if values is None:
        values = [float(index) for index in range(len(minutes))]
    increasing = all(
        timestamps[index] < timestamps[index + 1] for index in range(len(timestamps) - 1)
    )
    return CgmSeries(timestamps=timestamps, values=tuple(values), is_strictly_increasing=increasing)


# 构造锚点
def make_anchors(
    *,
    cgm_first: datetime | None = None,
    cgm_last: datetime | None = None,
    cgm_record_end: datetime | None = None,
    admission: datetime | None = None,
    discharge: datetime | None = None,
    pump_start: datetime | None = None,
    pump_end: datetime | None = None,
) -> Anchors:
    last = cgm_last or BASE + timedelta(hours=24)
    return Anchors(
        patient_id="P0001",
        p_file_relative_path="parquet/P0001.parquet",
        cgm_first=cgm_first or BASE,
        cgm_last=last,
        cgm_record_end=cgm_record_end or (last + timedelta(minutes=5)),
        admission=admission or BASE,
        discharge=discharge or BASE + timedelta(hours=12),
        pump_start=pump_start,
        pump_end=pump_end,
    )


# 捕获日志记录
class ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class WindowTest(unittest.TestCase):
    def test_default_specs_cover_18_ids(self) -> None:
        specs = default_window_specs()
        ids = [spec.window_id for spec in specs]
        self.assertEqual(
            ids,
            [
                "DAY01_03", "DAY01_05", "DAY01_07", "DAY01_14",
                "DAY06_11", "DAY07_14", "DAY09_14",
                "DAY_ALL",
                "PRE_DISCHARGE_3D", "PRE_DISCHARGE_1D", "PRE_DISCHARGE_ALL",
                "HOSPITALIZATION",
                "POST_DISCHARGE_3D", "POST_DISCHARGE_7D", "POST_DISCHARGE_ALL",
                "PUMP", "PUMP_D1", "PUMP_D3",
            ],
        )
        by_id = {spec.window_id: spec for spec in specs}
        self.assertEqual(by_id["DAY06_11"].mode, WindowMode.CGM_FIRST_RANGE.value)
        self.assertEqual(
            (by_id["DAY06_11"].start_offset_hours, by_id["DAY06_11"].end_offset_hours),
            (96, 264),
        )
        self.assertEqual(
            (by_id["DAY07_14"].start_offset_hours, by_id["DAY07_14"].end_offset_hours),
            (144, 336),
        )
        self.assertEqual(
            (by_id["DAY09_14"].start_offset_hours, by_id["DAY09_14"].end_offset_hours),
            (192, 336),
        )
        self.assertEqual(by_id["DAY_ALL"].mode, WindowMode.CGM_FULL.value)
        self.assertEqual(by_id["HOSPITALIZATION"].mode, WindowMode.HOSPITAL.value)
        self.assertEqual(by_id["PUMP"].mode, WindowMode.PUMP.value)
        self.assertEqual(by_id["PUMP_D1"].mode, WindowMode.PUMP_START_RANGE.value)
        self.assertEqual(
            (by_id["PUMP_D1"].start_offset_hours, by_id["PUMP_D1"].end_offset_hours),
            (0, 24),
        )
        self.assertEqual(
            (by_id["PUMP_D3"].start_offset_hours, by_id["PUMP_D3"].end_offset_hours),
            (48, 72),
        )
        self.assertIsNone(by_id["PRE_DISCHARGE_ALL"].start_offset_hours)
        self.assertEqual(by_id["PRE_DISCHARGE_ALL"].end_offset_hours, 0)
        self.assertEqual(by_id["POST_DISCHARGE_ALL"].start_offset_hours, 0)
        self.assertIsNone(by_id["POST_DISCHARGE_ALL"].end_offset_hours)

    def test_compute_config_windows_and_daily_match_defaults(self) -> None:
        specs = load_window_specs(REPO_ROOT / "configs" / "compute.yaml")
        self.assertEqual(len(specs), 18)
        self.assertEqual([spec.window_id for spec in specs], [s.window_id for s in default_window_specs()])
        daily = load_daily_specs(REPO_ROOT / "configs" / "compute.yaml")
        self.assertEqual([spec.series_id for spec in daily], [s.series_id for s in default_daily_specs()])
        self.assertEqual(daily[0].count, 14)
        self.assertIsNone(daily[1].count)
        self.assertTrue(daily[1].extend_to_record_end)

    def test_parse_invalid_specs(self) -> None:
        bad_lists = [
            [],
            [{"id": "A", "mode": "UNKNOWN"}],
            [{"id": "A", "mode": "CGM_FIRST_RANGE", "start_offset_hours": 0}],
            [{"id": "A", "mode": "CGM_FIRST_RANGE", "start_offset_hours": -1, "end_offset_hours": 72}],
            [{"id": "A", "mode": "CGM_FIRST_RANGE", "start_offset_hours": 10, "end_offset_hours": 10}],
            [{"id": "A", "mode": "CGM_FULL", "start_offset_hours": 0}],
            [{"id": "A", "mode": "DISCHARGE_RANGE"}],
            [{"id": "A", "mode": "PUMP_START_RANGE", "start_offset_hours": 0}],
            [{"id": "A", "mode": "PUMP_START_RANGE", "start_offset_hours": 48, "end_offset_hours": 48}],
            [
                {"id": "A", "mode": "HOSPITAL"},
                {"id": "A", "mode": "PUMP"},
            ],
        ]
        for windows in bad_lists:
            with self.subTest(windows=windows):
                with self.assertRaises(ConfigError):
                    parse_window_specs(windows)

    def test_parse_invalid_daily_specs(self) -> None:
        bad_lists = [
            [],
            [{"id": "CGM_DAY", "anchor": "unknown"}],
            [{"id": "CGM_DAY", "anchor": "cgm_first", "count": 0}],
            [{"id": "CGM_DAY", "anchor": "cgm_first", "day_hours": 0}],
            [{"id": "CGM_DAY", "anchor": "cgm_first", "start_offset_hours": -1}],
            [{"id": "CGM_DAY", "anchor": "cgm_first", "unknown": 1}],
            [
                {"id": "CGM_DAY", "anchor": "cgm_first", "count": 14},
                {"id": "CGM_DAY", "anchor": "cgm_first", "count": 14},
            ],
        ]
        for daily in bad_lists:
            with self.subTest(daily=daily):
                with self.assertRaises(ConfigError):
                    parse_daily_specs(daily)

    def test_cgm_first_range_and_discharge_bounds(self) -> None:
        specs = {spec.window_id: spec for spec in default_window_specs()}
        anchors = make_anchors(
            cgm_first=BASE,
            cgm_last=BASE + timedelta(hours=500),
            admission=BASE + timedelta(hours=2),
            discharge=BASE + timedelta(hours=100),
            pump_start=BASE + timedelta(hours=5),
            pump_end=BASE + timedelta(hours=7),
        )
        b = resolve_bounds(specs["DAY01_03"], anchors)
        self.assertEqual((b.start, b.end), (BASE, BASE + timedelta(hours=72)))
        self.assertFalse(b.end_inclusive)
        b = resolve_bounds(specs["DAY06_11"], anchors)
        self.assertEqual((b.start, b.end), (BASE + timedelta(hours=96), BASE + timedelta(hours=264)))
        b = resolve_bounds(specs["DAY_ALL"], anchors)
        self.assertEqual((b.start, b.end), (anchors.cgm_first, anchors.cgm_record_end))
        self.assertFalse(b.select_all)
        self.assertFalse(b.end_inclusive)
        b = resolve_bounds(specs["PRE_DISCHARGE_3D"], anchors)
        self.assertEqual((b.start, b.end), (anchors.discharge - timedelta(hours=72), anchors.discharge))
        b = resolve_bounds(specs["PRE_DISCHARGE_ALL"], anchors)
        self.assertIsNone(b.start)
        self.assertEqual(b.end, anchors.discharge)
        b = resolve_bounds(specs["POST_DISCHARGE_7D"], anchors)
        self.assertEqual((b.start, b.end), (anchors.discharge, anchors.discharge + timedelta(hours=168)))
        b = resolve_bounds(specs["POST_DISCHARGE_ALL"], anchors)
        self.assertEqual(b.start, anchors.discharge)
        self.assertIsNone(b.end)
        b = resolve_bounds(specs["HOSPITALIZATION"], anchors)
        self.assertEqual((b.start, b.end), (anchors.admission, anchors.discharge))
        b = resolve_bounds(specs["PUMP"], anchors)
        self.assertEqual((b.start, b.end), (anchors.pump_start, anchors.pump_end))
        self.assertFalse(b.skipped)

    def test_pump_d1_d3_bounds_and_skip(self) -> None:
        specs = {spec.window_id: spec for spec in default_window_specs()}
        anchors = make_anchors(
            pump_start=BASE + timedelta(hours=10),
            pump_end=BASE + timedelta(hours=13),
        )
        d1 = resolve_bounds(specs["PUMP_D1"], anchors)
        d3 = resolve_bounds(specs["PUMP_D3"], anchors)
        self.assertEqual(
            (d1.start, d1.end),
            (BASE + timedelta(hours=10), BASE + timedelta(hours=34)),
        )
        self.assertEqual(
            (d3.start, d3.end),
            (BASE + timedelta(hours=58), BASE + timedelta(hours=82)),
        )
        # 泵停止早于泵开始/缺失：D1/D3 与 PUMP 一样只跳过，不报错
        bad = make_anchors(
            pump_start=BASE + timedelta(hours=10),
            pump_end=BASE + timedelta(hours=10),
        )
        self.assertTrue(resolve_bounds(specs["PUMP_D1"], bad).skipped)
        # 只有泵开始、缺停止：D1/D3 仍可计算，PUMP 整段跳过
        missing_stop = make_anchors(pump_start=BASE + timedelta(hours=10))
        self.assertFalse(resolve_bounds(specs["PUMP_D1"], missing_stop).skipped)
        self.assertTrue(resolve_bounds(specs["PUMP"], missing_stop).skipped)

    def test_daily_family_expansion_and_record_end(self) -> None:
        discharge = BASE + timedelta(hours=12)
        # T_last = discharge + 7d - 5min → record_end = discharge + 7d，不额外生成 Day8
        anchors = make_anchors(
            cgm_first=BASE,
            cgm_last=discharge + timedelta(days=7) - timedelta(minutes=5),
            discharge=discharge,
        )
        self.assertEqual(anchors.cgm_record_end, discharge + timedelta(days=7))
        daily = plan_daily_windows(default_daily_specs(), anchors)
        by_id = {item.spec.window_id: item for item in daily}
        self.assertEqual(len([k for k in by_id if k.startswith("CGM_DAY_")]), 14)
        self.assertEqual(len([k for k in by_id if k.startswith("POST_DISCHARGE_DAY_")]), 7)
        self.assertEqual(
            (by_id["CGM_DAY_01"].start, by_id["CGM_DAY_01"].end),
            (BASE, BASE + timedelta(days=1)),
        )
        self.assertEqual(
            (by_id["CGM_DAY_14"].start, by_id["CGM_DAY_14"].end),
            (BASE + timedelta(days=13), BASE + timedelta(days=14)),
        )
        self.assertEqual(
            (by_id["POST_DISCHARGE_DAY_01"].start, by_id["POST_DISCHARGE_DAY_01"].end),
            (discharge, discharge + timedelta(days=1)),
        )
        self.assertEqual(
            (by_id["POST_DISCHARGE_DAY_07"].start, by_id["POST_DISCHARGE_DAY_07"].end),
            (discharge + timedelta(days=6), discharge + timedelta(days=7)),
        )
        self.assertEqual(by_id["CGM_DAY_01"].day_index, 1)
        self.assertEqual(by_id["CGM_DAY_01"].family_id, "CGM_DAY")
        self.assertEqual(by_id["POST_DISCHARGE_DAY_07"].parent_window_id, "POST_DISCHARGE_DAY")

        # T_last 恰在 7d 边界：record_end = D+7d+5min → 生成 Day8（旧“末槽支持”语义）
        boundary = make_anchors(
            cgm_first=BASE,
            cgm_last=discharge + timedelta(days=7),
            discharge=discharge,
        )
        days = plan_daily_windows(default_daily_specs(), boundary)
        post_ids = [item.spec.window_id for item in days if item.spec.window_id.startswith("POST")]
        self.assertEqual(len(post_ids), 8)
        self.assertEqual(post_ids[-1], "POST_DISCHARGE_DAY_08")

        # 记录在出院前结束：仍保留 7 天（无数据日由指标层判覆盖，不在 window 层丢行）
        before = make_anchors(
            cgm_first=BASE,
            cgm_last=BASE + timedelta(hours=1),
            discharge=discharge,
        )
        before_days = plan_daily_windows(default_daily_specs(), before)
        self.assertEqual(
            len([item for item in before_days if item.spec.window_id.startswith("POST")]),
            7,
        )

    def test_slicer_boundaries_sorted(self) -> None:
        # 0,5,...,300 分钟；测试 0-30 分钟左闭右开
        series = make_series(list(range(0, 301, 5)))
        spec = WindowSpec(window_id="W", mode="DISCHARGE_RANGE", start_offset_hours=-5, end_offset_hours=0)
        anchors = make_anchors(discharge=BASE + timedelta(minutes=30))
        bounds = resolve_bounds(spec, anchors)
        selection = select_window(series, bounds)
        timestamps, values = selected_arrays(series, selection)
        self.assertEqual(timestamps[0], BASE)
        self.assertEqual(timestamps[-1], BASE + timedelta(minutes=25))
        self.assertNotIn(BASE + timedelta(minutes=30), timestamps)
        self.assertEqual(len(timestamps), 6)
        self.assertEqual(values, tuple(float(i) for i in range(6)))

    def test_cgm_full_selects_all_rows_even_nonmonotonic(self) -> None:
        # 非单调：先 10 分钟，再回退到 5 分钟
        series = make_series([0, 10, 5, 15], values=[1.0, 2.0, 3.0, 4.0])
        self.assertFalse(series.is_strictly_increasing)
        spec = WindowSpec(window_id="DAY_ALL", mode="CGM_FULL")
        bounds = resolve_bounds(spec, make_anchors(cgm_first=series.first_timestamp, cgm_last=series.last_timestamp))
        selection = select_window(series, bounds)
        self.assertEqual(selection.count, 4)
        timestamps, values = selected_arrays(series, selection)
        self.assertEqual(timestamps, series.timestamps)
        self.assertEqual(values, (1.0, 2.0, 3.0, 4.0))

    def test_nonmonotonic_window_uses_linear_scan(self) -> None:
        series = make_series([0, 10, 5, 20, 15, 30])
        spec = WindowSpec(window_id="W", mode="CGM_FIRST_RANGE", start_offset_hours=0, end_offset_hours=0.5)
        bounds = resolve_bounds(spec, make_anchors(cgm_first=BASE))
        selection = select_window(series, bounds)
        self.assertEqual(selection.indices, (0, 1, 2, 3, 4))
        self.assertEqual(selection.count, 5)

    def test_day06_11_and_unbounded_preselection(self) -> None:
        series = make_series([0, 3600, 5760, 6000, 15840, 16000])  # 分钟：0,60,96,100,264,266.7
        specs = {spec.window_id: spec for spec in default_window_specs()}
        anchors = make_anchors(cgm_first=BASE, cgm_last=BASE + timedelta(minutes=16000), discharge=BASE + timedelta(minutes=6000))
        b = resolve_bounds(specs["DAY06_11"], anchors)
        ts, _ = selected_arrays(series, select_window(series, b))
        self.assertEqual(ts[0], BASE + timedelta(hours=96))
        self.assertEqual(ts[-1], BASE + timedelta(hours=100))
        b = resolve_bounds(specs["PRE_DISCHARGE_ALL"], anchors)
        ts, _ = selected_arrays(series, select_window(series, b))
        self.assertEqual(ts, (BASE, BASE + timedelta(hours=60), BASE + timedelta(hours=96)))

    def test_empty_window_and_zero_points(self) -> None:
        series = make_series([0, 5, 10])
        spec = WindowSpec(window_id="W", mode="DISCHARGE_RANGE", start_offset_hours=-1, end_offset_hours=0)
        anchors = make_anchors(discharge=BASE - timedelta(hours=2))
        bounds = resolve_bounds(spec, anchors)
        selection = select_window(series, bounds)
        self.assertEqual(selection.count, 0)
        self.assertTrue(selection.is_empty)
        timestamps, values = selected_arrays(series, selection)
        self.assertEqual((timestamps, values), ((), ()))

    def test_pump_missing_and_invalid_are_skipped_with_info_only(self) -> None:
        specs = default_window_specs()
        missing = make_anchors()
        logger = logging.getLogger("test.compute.window.pump")
        logger.setLevel(logging.INFO)
        handler = ListHandler()
        logger.addHandler(handler)
        try:
            bounds_list = plan_windows(specs, missing, logger=logger)
            pump_bounds = next(b for b in bounds_list if b.spec.window_id == "PUMP")
            self.assertTrue(pump_bounds.skipped)
            self.assertEqual(pump_bounds.skip_reason, SKIP_MISSING_PUMP)
            # PUMP、PUMP_D1、PUMP_D3 各记一条 INFO；不产生 WARNING/ERROR
            self.assertEqual(len(handler.records), 3)
            self.assertTrue(all(record.levelno == logging.INFO for record in handler.records))
            self.assertTrue(
                all("WARNING" not in record.getMessage() for record in handler.records)
            )
        finally:
            logger.removeHandler(handler)

        bad = make_anchors(
            pump_start=BASE + timedelta(hours=5),
            pump_end=BASE + timedelta(hours=5),
        )
        b = resolve_bounds(next(s for s in specs if s.window_id == "PUMP"), bad)
        self.assertTrue(b.skipped)
        self.assertEqual(b.skip_reason, SKIP_INVALID_PUMP_RANGE)
        self.assertIsNone(b.start)
        self.assertIsNone(b.end)

    def test_slice_windows_batch(self) -> None:
        series = make_series(list(range(0, 121, 5)))
        specs = default_window_specs()
        anchors = make_anchors(cgm_first=BASE, cgm_last=BASE + timedelta(hours=2), discharge=BASE + timedelta(hours=1))
        bounds = plan_windows(specs, anchors)
        slices = slice_windows(series, bounds)
        self.assertEqual(len(slices), len(specs))
        by_id = {item.window_id: item for item in slices}
        self.assertEqual(by_id["DAY_ALL"].n_points, 25)
        self.assertEqual(by_id["PRE_DISCHARGE_1D"].n_points, 12)  # [0,60min) 不含 60min
        self.assertEqual(by_id["PUMP"].n_points, 0)


    def test_first_valid_positive_anchor_and_record_end(self) -> None:
        series = make_series(
            [0, 5, 10, 15],
            values=[0.0, -1.0, 5.2, 6.1],
        )
        self.assertEqual(
            series.first_valid_positive_timestamp, BASE + timedelta(minutes=10)
        )
        self.assertEqual(series.record_end_exclusive, BASE + timedelta(minutes=20))

        record = IndexRecord(
            patient_id="P0001",
            admission_time="2025-01-01 00:00:00",
            discharge_time="2025-01-01 12:00:00",
            pump_start_time="2025-01-01 01:00:00",
            pump_end_time="",
            p_file_relative_path="parquet/P0001.parquet",
        )
        anchors = build_anchors(record, series)
        self.assertEqual(anchors.cgm_first, BASE + timedelta(minutes=10))
        self.assertEqual(anchors.cgm_last, BASE + timedelta(minutes=15))
        self.assertEqual(anchors.cgm_record_end, BASE + timedelta(minutes=20))
        # 缺泵停止：D1/D3 可用，PUMP 整段跳过
        self.assertEqual(anchors.pump_start, BASE + timedelta(hours=1))
        self.assertIsNone(anchors.pump_end)
        specs = {spec.window_id: spec for spec in default_window_specs()}
        self.assertFalse(resolve_bounds(specs["PUMP_D1"], anchors).skipped)
        self.assertTrue(resolve_bounds(specs["PUMP"], anchors).skipped)

        # CGM_FULL 从首个有效正血糖开始（前导 0/负值不进入）
        full = resolve_bounds(specs["DAY_ALL"], anchors)
        selection = select_window(series, full)
        timestamps, _ = selected_arrays(series, selection)
        self.assertEqual(
            timestamps,
            (BASE + timedelta(minutes=10), BASE + timedelta(minutes=15)),
        )

        no_positive = make_series([0, 5], values=[0.0, -0.5])
        with self.assertRaises(WindowDataError):
            build_anchors(record, no_positive)


if __name__ == "__main__":
    unittest.main()
