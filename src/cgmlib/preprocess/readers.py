# -*- coding: utf-8 -*-

# PATH: src/cgmlib/preprocess/readers.py
# VERSION: CGM Metric Library v2.0.1
# LAST UPDATED: 2026-12-08 LIFANGU
# INTRODUCTION: 原始文件读取与表头识别。

"""
    原始 xlsx/xls/csv 读取与表头识别（t/v、中文表头、空白双列、无表头）。
    依赖：openpyxl、python-calamine（优先，缺失时回退 openpyxl）。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from . import constants as C
from ..core.errors import FileProcessError
from .models import RawTable
from .timebase import parse_timestamp, parse_value

# python-calamine 属可选加速依赖：缺失或读取失败时自动回退 openpyxl
try:
    from python_calamine import CalamineWorkbook  # type: ignore[import-untyped]

    _HAS_CALAMINE = True
except ImportError:  # pragma: no cover - 正常安装环境不会走到
    _HAS_CALAMINE = False


# 把单元格统一转成去空白的字符串，供表头比较使用
def _cell_text(cell: object) -> str:
    if cell is None:
        return ""
    return str(cell).strip()


# 表头归一化：小写、去空格/全角空格，兼容 T/V 与 "日期时间(时分秒)" 等写法
def _normalize_header(cell: object) -> str:
    text = _cell_text(cell).lower()
    return text.replace(" ", "").replace("\u3000", "")


# 判断一行是否所有单元格都为空（用于剔除尾部空行）
def _row_is_empty(row: list[object]) -> bool:
    return all(_cell_text(cell) == "" for cell in row)


# 递归剔除首尾整行为空的行（Excel 尾部常残留空行；空表头行会被后续"无表头"逻辑兼容）
def _trim_empty_rows(rows: list[list[object]]) -> list[list[object]]:
    while rows and _row_is_empty(rows[0]):
        rows.pop(0)
    while rows and _row_is_empty(rows[-1]):
        rows.pop()
    return rows


# 从二维行中按给定列号取出"时间列、数值列"，不足两列时补 None
def _select_two_columns(rows: list[list[object]], time_index: int, value_index: int) -> list[tuple[object, object]]:
    selected: list[tuple[object, object]] = []
    for row in rows:
        time_cell = row[time_index] if time_index < len(row) else None
        value_cell = row[value_index] if value_index < len(row) else None
        selected.append((time_cell, value_cell))
    return selected


# 识别表头与数据：返回（表头单元格文本, 数据行, 是否辅助文件, 备注）
def _resolve_header(rows: list[list[object]]) -> tuple[tuple[str, ...], list[tuple[object, object]], bool, str]:
    first_row = rows[0]
    raw_cells = [_cell_text(cell) for cell in first_row]
    normalized = [_normalize_header(cell) for cell in first_row]

    # 非 CGM 文件特征：映射表/患者表等（例如 MatchingRelationship*.csv 的中文表头）
    auxiliary_hit = any(cell in C.AUXILIARY_HEADER_ALIASES for cell in normalized)
    time_index = next(
        (index for index, cell in enumerate(normalized) if cell in C.TIME_HEADER_ALIASES), None
    )
    value_index = next(
        (index for index, cell in enumerate(normalized) if cell in C.VALUE_HEADER_ALIASES), None
    )
    if auxiliary_hit and (time_index is None or value_index is None):
        return tuple(raw_cells), [], True, f"识别为非 CGM 文件（表头：{raw_cells[:6]}）"

    # 情况 1：标准表头（允许表头不在前两列，例如带状态列的文件）
    if time_index is not None and value_index is not None and time_index != value_index:
        data = _select_two_columns(rows[1:], time_index, value_index)
        return tuple(raw_cells), data, False, "标准表头"

    # 情况 2：空白表头（旧 241130 模板）：首行全空，数据从第二行开始
    if all(_cell_text(cell) == "" for cell in first_row):
        data = _select_two_columns(rows[1:], 0, 1)
        return tuple(raw_cells), data, False, "空白表头，按无表头模板处理"

    # 情况 3：无表头（首行直接是数据）：时间与数值都可解析则整表都是数据
    if len(first_row) >= 2 and parse_timestamp(first_row[0]) is not None and parse_value(first_row[1]) is not None:
        data = _select_two_columns(rows, 0, 1)
        return tuple(raw_cells), data, False, "无表头（首行即数据）"

    # 其它情况：无法可靠识别，按文件级错误处理（丢弃并记日志）
    raise FileProcessError(
        C.STATUS_DISCARDED_HEADER,
        f"无法识别的表头：{raw_cells[:4]}；已知支持 t/v、日期时间(时分秒)/血糖值、空白双列、无表头",
    )


# 使用 python-calamine 读取 xlsx/xls；返回二维行列表
def _read_with_calamine(path: Path) -> list[list[object]]:
    workbook = CalamineWorkbook.from_path(str(path))
    sheet = workbook.get_sheet_by_index(0)
    rows = sheet.to_python()
    # calamine 返回 list[list[Any]]；统一转成可变 list 供后续裁剪
    return [list(row) for row in rows]


# 使用 openpyxl 读取 xlsx；返回二维行列表（xls 不支持，交给上层报错）
def _read_with_openpyxl(path: Path) -> list[list[object]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        return [list(row) for row in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()


# 读取 Excel 文件（优先 calamine，失败回退 openpyxl）
def _read_excel(path: Path) -> tuple[list[list[object]], str]:
    if _HAS_CALAMINE:
        try:
            return _read_with_calamine(path), "xlsx-calamine"
        except Exception:
            # 读取失败不立即报错：可能是格式兼容问题，尝试 openpyxl 兜底
            pass
    try:
        return _read_with_openpyxl(path), "xlsx-openpyxl"
    except Exception as exc:
        raise FileProcessError(C.STATUS_DISCARDED_READ, f"Excel 读取失败：{exc}") from exc


# 读取 CSV（依次尝试 utf-8-sig / gb18030 / utf-8，自动探测分隔符）
def _read_csv(path: Path) -> tuple[list[list[object]], str]:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise FileProcessError(C.STATUS_DISCARDED_READ, f"CSV 读取失败：{exc}") from exc
    text: str | None = None
    for encoding in C.CSV_ENCODINGS:
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise FileProcessError(C.STATUS_DISCARDED_READ, "CSV 编码无法识别（尝试 utf-8-sig/gb18030/utf-8）")
    # 用前 8192 字符探测分隔符；失败则按逗号处理（本数据均为逗号）
    delimiter = ","
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",\t;").delimiter
    except csv.Error:
        pass
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    return [list(row) for row in reader], "csv"


# 读取任意受支持文件，完成表头识别并返回 RawTable（源文件只读）
def read_raw_table(path: Path) -> RawTable:
    suffix = path.suffix.lower()
    try:
        if suffix in (".xlsx", ".xls"):
            rows, source_format = _read_excel(path)
        elif suffix == ".csv":
            rows, source_format = _read_csv(path)
        else:
            raise FileProcessError(C.STATUS_DISCARDED_READ, f"不支持的文件扩展名：{suffix}")
    except FileProcessError:
        raise
    except Exception as exc:
        raise FileProcessError(C.STATUS_DISCARDED_READ, f"读取文件失败：{exc}") from exc

    # 去掉尾部/首部整行空行；空文件或只有空行时结束
    rows = _trim_empty_rows(rows)
    if not rows:
        raise FileProcessError(C.STATUS_DISCARDED_EMPTY, "文件为空（没有可读取的行）")

    header, data_rows, is_auxiliary, note = _resolve_header(rows)
    if is_auxiliary:
        return RawTable(source_format, header, tuple(), True, note)
    if not data_rows:
        raise FileProcessError(C.STATUS_DISCARDED_EMPTY, "文件只有表头，没有数据行")
    return RawTable(source_format, header, tuple(data_rows), False, note)
