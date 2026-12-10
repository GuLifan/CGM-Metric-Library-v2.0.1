# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/manifest.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: manifest 读写工具。

"""
    以 JSON 形式读写任务/运行 manifest（UTF-8、可读缩进、原子写入）。
"""

from __future__ import annotations

import json
from pathlib import Path

from .io import atomic_write_text


# 写出 manifest JSON（UTF-8、中文不转义、缩进 2）
def write_json(path: Path, payload: dict) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    return atomic_write_text(path, text)


# 读取 manifest JSON
def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
