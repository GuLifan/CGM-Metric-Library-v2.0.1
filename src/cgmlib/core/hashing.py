# -*- coding: utf-8 -*-

# PATH: src/cgmlib/core/hashing.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-10 LIFANGU
# INTRODUCTION: 文件哈希与输入输出指纹计算。

"""
    哈希工具：计算单文件或目录树的 SHA-256，供 manifest 与交付校验使用。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_CHUNK_SIZE = 1024 * 1024


# 计算单个文件的 SHA-256（分块读取，支持大文件）
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


# 计算目录树的哈希表：相对路径(POSIX) -> SHA-256；可按后缀过滤
def hash_tree(root: Path, suffixes: frozenset[str] | None = None) -> dict[str, str]:
    result: dict[str, str] = {}
    if not root.is_dir():
        return result
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if suffixes is not None and path.suffix.lower() not in suffixes:
            continue
        result[path.relative_to(root).as_posix()] = sha256_file(path)
    return result
