# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/io.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 文件读写、目录创建与原子写入工具。

"""
    文件读写与原子写入工具：先写临时文件再替换，避免中途失败留下半成品。
"""

from __future__ import annotations

import os
from pathlib import Path


# 确保目录存在并返回该目录
def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


# 原子写入文本：先写同目录临时文件，再替换目标文件
def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> Path:
    ensure_dir(path.parent)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(text, encoding=encoding)
    os.replace(temp_path, path)
    return path
