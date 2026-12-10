# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/run.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 任务目录与配置快照管理。

"""
    任务目录管理：一次预处理 job 或一次计算 run 使用一个自包含目录，
    内含 configs/（配置快照）、logs/、qc/ 等子目录，便于整体复制与归档。
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from .io import ensure_dir


@dataclass(frozen=True)
class JobWorkspace:
    """一次任务的工作目录集合（创建后不再改变）。"""

    job_id: str
    run_stamp: str
    job_dir: Path
    configs_dir: Path
    logs_dir: Path
    qc_dir: Path

    # 在指定父目录下创建 job 目录及标准子目录
    @classmethod
    def create(cls, parent_dir: Path, prefix: str, run_stamp: str) -> "JobWorkspace":
        job_id = f"{prefix}_{run_stamp}"
        job_dir = ensure_dir(Path(parent_dir) / job_id)
        return cls(
            job_id=job_id,
            run_stamp=run_stamp,
            job_dir=job_dir,
            configs_dir=ensure_dir(job_dir / "configs"),
            logs_dir=ensure_dir(job_dir / "logs"),
            qc_dir=ensure_dir(job_dir / "qc"),
        )

    # 复制一份配置文件快照到 configs/（记录本次实际使用的配置，便于追溯）
    def snapshot_config(self, config_path: Path, name: str = "preprocess.yaml") -> Path:
        target = self.configs_dir / name
        shutil.copyfile(config_path, target)
        return target
