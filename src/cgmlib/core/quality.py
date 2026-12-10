# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/quality.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: QC 上报与汇总。

"""
    QC 收集器：各阶段通过 emit 写逐条记录到 JSONL，任务结束时写汇总 JSON。
    记录只描述事实（阶段、对象、状态、数值），报告生成由各板块的 qc 代码负责。
"""

from __future__ import annotations

import json
from pathlib import Path

from .io import atomic_write_text, ensure_dir


class QcCollector:
    """一次任务内收集 QC 记录并落盘（JSONL，追加写）。"""

    def __init__(self, jsonl_path: Path) -> None:
        self.jsonl_path = Path(jsonl_path)
        ensure_dir(self.jsonl_path.parent)
        self.records: list[dict] = []

    # 追加一条 QC 记录（同时保留在内存，便于任务结束时写汇总）
    def emit(self, stage: str, record: dict) -> None:
        item = {"stage": stage, **record}
        self.records.append(item)
        with self.jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    # 写出汇总 JSON
    def write_summary(self, summary_path: Path, summary: dict) -> None:
        atomic_write_text(summary_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    # 返回当前已收集的记录数
    def __len__(self) -> int:
        return len(self.records)
