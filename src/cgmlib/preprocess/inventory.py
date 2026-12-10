# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/inventory.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 文件发现、忽略规则与输出路径镜像。

"""
    文件发现、忽略规则与输出路径镜像。
    忽略 Office 临时文件、历史 _CLEANED 输出与不支持的文件类型。
"""

from __future__ import annotations

from pathlib import Path

from . import constants as C


# 判断文件是否应被忽略（Office 临时文件 / 历史输出）；返回忽略原因或空串
def ignore_reason(path: Path) -> str:
    name = path.name
    if name.startswith(C.OFFICE_TEMP_PREFIX):
        return "Office 临时文件"
    if name.lower().endswith(C.CLEANED_SUFFIX.lower()):
        return "历史清洗输出（防二次处理）"
    if path.suffix.lower() not in C.SUPPORTED_SUFFIXES:
        return f"不支持的文件类型 {path.suffix}"
    return ""


# 递归列出批次目录下的待处理文件；按相对路径排序保证每次运行顺序一致
def iter_source_files(batch_root: Path) -> list[Path]:
    files: list[Path] = []
    for path in batch_root.rglob("*"):
        if not path.is_file():
            continue
        if ignore_reason(path):
            continue
        files.append(path)
    # 稳定排序：大小写不敏感 + 相对路径，保证输出日志顺序可复现
    return sorted(files, key=lambda p: p.relative_to(batch_root).as_posix().lower())


# 计算源文件相对批次根目录的相对路径（用于日志与镜像输出）
def relative_to_batch(batch_root: Path, source_file: Path) -> Path:
    return source_file.relative_to(batch_root)


# 生成清洗后的文件名：原名去扩展名 → "-" 换 "_" → 追加 _CLEANED.csv
def cleaned_file_name(source_file: Path) -> str:
    stem = source_file.stem.replace("-", "_")
    return f"{stem}{C.CLEANED_SUFFIX}"


# 生成清洗输出路径：CLEANED_FILES_PATH / 批次子目录 / 原相对目录 / 新文件名
def cleaned_output_path(cleaned_root: Path, batch_subdir: str, source_file: Path, batch_root: Path) -> Path:
    relative = relative_to_batch(batch_root, source_file)
    return cleaned_root / batch_subdir / relative.parent / cleaned_file_name(source_file)
