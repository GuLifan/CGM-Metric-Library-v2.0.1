# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/models.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 三个板块共用的通用数据模型。

"""
    三个板块共用的通用模型：板块名常量与任务描述；业务数据结构放在各板块 models.py。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

STAGE_PREPROCESS = "preprocess"
STAGE_VALIDATE_MATCH = "validate_match"
STAGE_COMPUTE = "compute"


@dataclass(frozen=True)
class JobDescriptor:
    """一次任务（预处理 job 或计算 run）的基础描述。"""

    stage: str
    job_id: str
    data_root: Path
    config_path: Path
